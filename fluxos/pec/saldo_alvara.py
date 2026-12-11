"""PEC/saldo_alvara.py — Consulta saldo no Alvará Eletrônico (SISCONDJ) e executa
exatamente o fluxo do botão "Saldo" de `pjetools.user.js`, 100% via API em Python.

Fluxo (paridade 1:1 com `Script/alvara/extracao_siscondj.js` + `Script/ui/painel.js`):
1. Consulta `alvaraeletronico.trt2.jus.br`:
   - `POST /portaltrtsp/pages/movimentacao/conta/buscar`
   - `GET  /portaltrtsp/pages/relatorios/extrato/conta/obterSaldo/{idConta}`
   - `GET  /portaltrtsp/pages/relatorios/extrato/conta/obterSaldo/{idConta}/parcelas/{k}/3`
     (de trás para frente até fechar o saldo confirmado)
2. Se **saldo disponível > 0**:
   - Anexa Certidão (`modelo='xsiscon'`, `titulo='Valores disponíveis Siscon'`,
     `substituir_termos={'--': html_saldo}`, `sigilo=False`, sem assinar) via `anexar_documento_api`.
   - Cria comentário GIGS `Lib0` (`observacao='Bruna Liberação'`) via `criar_comentario_api`.
3. Se **sem saldo disponível no SISCONDJ**:
   - Consulta o **SIF** (`GET /sif-financeiro-api/api/listas/contas/{cnj}`) via API do PJe.
   - Se **saldo positivo no SIF**: cria comentário GIGS `'Bruna Liberação SIF'` via
     `criar_comentario_api`, sem anexar documento.
   - Se **sem saldo no SIF**:
     - Elabora Despacho `ato_parcof` (`conclusao_tipo='Despacho'`, `modelo_nome='taparc'`,
       `descricao='Falta parcela ou penhora mensal'`, `intimar=True`, `prazo=11`,
       `marcar_pec=False`, `sigilo=False`) via `ato_judicial_api`.
     - Cria GIGS `1, '', 'xs pec'` via `criar_gigs_api`.
"""
from __future__ import annotations

from datetime import datetime
import json
import logging
import math
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from bs4 import BeautifulSoup
import requests

logger = logging.getLogger(__name__)

HOST_ALVARA = 'https://alvaraeletronico.trt2.jus.br'
URL_BUSCAR = f'{HOST_ALVARA}/portaltrtsp/pages/movimentacao/conta/buscar'
URL_OBTER_SALDO = f'{HOST_ALVARA}/portaltrtsp/pages/relatorios/extrato/conta/obterSaldo'
MAX_PAGINAS_PARCELAS = 60
TOLERANCIA = 0.005

_RE_CNJ = re.compile(r'\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}')
_COOKIES_CACHE_PATH = os.path.join(os.path.expanduser('~'), '.pjeplus', 'alvara_cookies.json')
_SESSAO_ALVARA_CACHE: Optional[requests.Session] = None
_ULTIMO_JSESSIONID_FIREFOX: Optional[str] = None


class SessaoAlvaraExpiradaError(RuntimeError):
    """Sessão do Alvará Eletrônico (alvaraeletronico.trt2.jus.br) expirada ou não autenticada."""


def parse_moeda(texto: Any) -> float:
    """Converte string monetária pt-BR (ex.: 'R$ 1.234,56') em float."""
    if texto is None:
        return 0.0
    if isinstance(texto, (int, float)):
        return float(texto)
    limpo = re.sub(r'[^\d,.-]', '', str(texto)).strip()
    if not limpo:
        return 0.0
    if ',' in limpo and '.' in limpo:
        limpo = limpo.replace('.', '').replace(',', '.')
    elif ',' in limpo:
        limpo = limpo.replace(',', '.')
    try:
        return float(limpo)
    except ValueError:
        return 0.0


def formatar_brl(valor: Any) -> str:
    """Formata float em moeda pt-BR ('R$ 1.234,56')."""
    v = float(valor or 0.0)
    neg = v < 0
    v = abs(v)
    inteiro, frac = f'{v:.2f}'.split('.')
    partes = []
    while len(inteiro) > 3:
        partes.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    partes.append(inteiro)
    fmt = '.'.join(reversed(partes)) + ',' + frac
    return f'-R$ {fmt}' if neg else f'R$ {fmt}'


def _ts_ms() -> int:
    return int(time.time() * 1000)


def _salvar_cookies_alvara_disco(cookies_list: List[Dict[str, Any]]) -> None:
    try:
        os.makedirs(os.path.dirname(_COOKIES_CACHE_PATH), exist_ok=True)
        with open(_COOKIES_CACHE_PATH, 'w', encoding='utf-8') as f:
            json.dump({'salvo_em': datetime.now().isoformat(), 'cookies': cookies_list}, f)
    except Exception as e:
        logger.debug('[PEC][SALDO] Falha ao salvar cache de cookies do Alvará: %s', e)


def _carregar_cookies_alvara_disco() -> List[Dict[str, Any]]:
    try:
        if not os.path.exists(_COOKIES_CACHE_PATH):
            return []
        with open(_COOKIES_CACHE_PATH, 'r', encoding='utf-8') as f:
            dados = json.load(f)
        return dados.get('cookies') or []
    except Exception:
        return []


def _sessao_com_cookies(cookies_list: List[Dict[str, Any]]) -> requests.Session:
    sess = requests.Session()
    sess.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Gecko/20100101 Firefox/135.0',
        'Accept-Language': 'pt-BR,pt;q=0.9',
    })
    for ck in cookies_list:
        nome = ck.get('name')
        val = ck.get('value')
        if nome and val is not None:
            dom = ck.get('domain') or 'alvaraeletronico.trt2.jus.br'
            sess.cookies.set(nome, str(val), domain=dom, path=ck.get('path') or '/')
    return sess


def _extrair_cookies_contexto_pw(driver: Any) -> List[Dict[str, Any]]:
    """Extrai cookies do domínio alvaraeletronico.trt2.jus.br a partir do BrowserContext Playwright."""
    ctx = getattr(driver, 'context', None)
    if ctx is None:
        page = getattr(driver, 'page', None)
        ctx = getattr(page, 'context', None) if page is not None else None
    if ctx is None:
        return []
    try:
        return list(ctx.cookies([HOST_ALVARA]))
    except Exception as e:
        logger.debug('[PEC][SALDO] Falha ao ler cookies do contexto Playwright: %s', e)
        return []


def _autenticar_alvara_via_aba_pw(driver: Any, timeout_ms: int = 60000) -> List[Dict[str, Any]]:
    """Abre aba auxiliar no mesmo BrowserContext Playwright para autenticar no Alvará Eletrônico."""
    ctx = getattr(driver, 'context', None)
    if ctx is None:
        page = getattr(driver, 'page', None)
        ctx = getattr(page, 'context', None) if page is not None else None
    if ctx is None:
        return []

    aba = None
    try:
        aba = ctx.new_page()
        logger.info('[PEC][SALDO] Abrindo Alvará Eletrônico em aba auxiliar para capturar sessão...')
        aba.goto(URL_BUSCAR, wait_until='domcontentloaded', timeout=30000)
        aba.wait_for_selector('#form_movimentacao_conta, #table_contas', timeout=timeout_ms)
        cookies = list(ctx.cookies([HOST_ALVARA]))
        if cookies:
            _salvar_cookies_alvara_disco(cookies)
            logger.info('[PEC][SALDO] Sessão do Alvará Eletrônico capturada (%d cookie(s))', len(cookies))
        return cookies
    except Exception as e:
        logger.warning('[PEC][SALDO] Falha ao autenticar no Alvará Eletrônico via aba auxiliar: %s', e)
        return []
    finally:
        if aba is not None:
            try:
                aba.close()
            except Exception:
                pass


def _extrair_cookies_firefox_ativo() -> List[Dict[str, Any]]:
    """Extrai cookies do domínio alvaraeletronico.trt2.jus.br (incluindo JSESSIONID HttpOnly
    em sessionstore-backups/recovery.jsonlz4) diretamente do perfil ativo do Firefox."""
    try:
        import sys
        tools_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from probe_alvara_sessao import extrair_cookies_firefox, localizar_perfil_firefox

        perfil = localizar_perfil_firefox()
        todos = extrair_cookies_firefox(perfil, incluir_sso=False)
        alvara = [
            c for c in todos
            if 'alvaraeletronico.trt2.jus.br' in (c.get('domain') or '').lower()
        ]
        tem_jsession = any((c.get('name') or '').upper() == 'JSESSIONID' for c in alvara)
        if not tem_jsession:
            return []
        logger.info(
            '[PEC][SALDO] Cookies da sessão ativa do Firefox capturados (%d cookie(s), JSESSIONID presente)',
            len(alvara),
        )
        return alvara
    except Exception as e:
        logger.debug('[PEC][SALDO] Não foi possível ler cookies do Firefox ativo: %s', e)
        return []


def _injetar_cookies_no_contexto_pw(driver: Any, cookies_list: List[Dict[str, Any]]) -> None:
    """Injeta cookies no BrowserContext Playwright (best-effort)."""
    if driver is None or not cookies_list:
        return
    ctx = getattr(driver, 'context', None)
    if ctx is None:
        page = getattr(driver, 'page', None)
        ctx = getattr(page, 'context', None) if page is not None else None
    if ctx is None:
        return
    try:
        ctx.add_cookies(cookies_list)
    except Exception as e:
        logger.debug('[PEC][SALDO] Falha ao injetar cookies no contexto Playwright: %s', e)


def _valor_jsessionid(cookies_list: List[Dict[str, Any]]) -> Optional[str]:
    for c in cookies_list:
        if (c.get('name') or '').upper() == 'JSESSIONID':
            return str(c.get('value') or '')
    return None


def _parsear_entrada_jsessionid(texto: str) -> List[Dict[str, Any]]:
    """Converte entrada manual do terminal (`5226D04...`, `JSESSIONID=...` ou header Cookie) em lista de cookies."""
    bruto = (texto or '').strip()
    if not bruto:
        return []
    if bruto.lower().startswith('cookie:'):
        bruto = bruto.split(':', 1)[1].strip()
    if '=' in bruto:
        cookies: List[Dict[str, Any]] = []
        for parte in bruto.split(';'):
            parte = parte.strip()
            if '=' not in parte:
                continue
            k, v = parte.split('=', 1)
            k, v = k.strip(), v.strip()
            if not k or not v:
                continue
            cookies.append({
                'name': k,
                'value': v,
                'domain': 'alvaraeletronico.trt2.jus.br',
                'path': '/portaltrtsp' if k.upper() == 'JSESSIONID' else '/',
                'httpOnly': k.upper() == 'JSESSIONID',
                'secure': False,
            })
        return cookies
    return [{
        'name': 'JSESSIONID',
        'value': bruto,
        'domain': 'alvaraeletronico.trt2.jus.br',
        'path': '/portaltrtsp',
        'httpOnly': True,
        'secure': False,
    }]


def _solicitar_cookies_terminal() -> List[Dict[str, Any]]:
    """Fallback interativo no terminal quando a captura automática do Firefox falhar.
    Nunca abre aba de login no driver do pw.py."""
    import sys
    if not sys.stdin or not sys.stdin.isatty():
        return []

    print(
        '\n[PEC][SALDO] Sessão ativa do Alvará Eletrônico (alvaraeletronico.trt2.jus.br) '
        'não encontrada ou expirada.'
    )
    print('  - Faça/atualize o login no seu Firefox normal e pressione ENTER para recapturar automaticamente;')
    print('  - OU cole o JSESSIONID (ex.: 5226D04D... ou JSESSIONID=...) e pressione ENTER;')
    print('  - OU digite "n" para pular.')
    try:
        resp = input('[PEC][SALDO] JSESSIONID / ENTER=recapturar / n=pular: ').strip()
    except (EOFError, KeyboardInterrupt):
        return []

    if resp.lower() in ('n', 'nao', 'não', 'pular', 'sair'):
        return []
    if not resp:
        return _extrair_cookies_firefox_ativo()
    return _parsear_entrada_jsessionid(resp)


def obter_sessao_alvara(driver: Any = None, *, forcar_renovacao: bool = False) -> requests.Session:
    """Obtém `requests.Session` autenticada para `alvaraeletronico.trt2.jus.br`.

    Nunca abre aba de login no driver Playwright (`pw.py`):
    1. Captura automática do Firefox ativo (`recovery.jsonlz4` + `cookies.sqlite`);
    2. Variável de ambiente `PJEPLUS_ALVARA_JSESSIONID` (se definida);
    3. Cookies já presentes no contexto Playwright / cache em disco (se não for renovação);
    4. Fallback interativo no terminal (ENTER para recapturar do Firefox ou colar JSESSIONID).
    """
    global _SESSAO_ALVARA_CACHE, _ULTIMO_JSESSIONID_FIREFOX

    if not forcar_renovacao and _SESSAO_ALVARA_CACHE is not None:
        return _SESSAO_ALVARA_CACHE

    # 1) Sessão ativa do Firefox (JSESSIONID HttpOnly via recovery.jsonlz4 + cookies.sqlite)
    cks_ff = _extrair_cookies_firefox_ativo()
    if cks_ff:
        jsid = _valor_jsessionid(cks_ff)
        if not forcar_renovacao or (jsid and jsid != _ULTIMO_JSESSIONID_FIREFOX):
            _ULTIMO_JSESSIONID_FIREFOX = jsid
            _injetar_cookies_no_contexto_pw(driver, cks_ff)
            _salvar_cookies_alvara_disco(cks_ff)
            _SESSAO_ALVARA_CACHE = _sessao_com_cookies(cks_ff)
            return _SESSAO_ALVARA_CACHE

    # 2) Variável de ambiente opcional (pré-informada antes de rodar o fluxo)
    env_jsid = os.environ.get('PJEPLUS_ALVARA_JSESSIONID', '').strip()
    if env_jsid:
        cks_env = _parsear_entrada_jsessionid(env_jsid)
        jsid_env = _valor_jsessionid(cks_env)
        if cks_env and (not forcar_renovacao or jsid_env != _ULTIMO_JSESSIONID_FIREFOX):
            _ULTIMO_JSESSIONID_FIREFOX = jsid_env
            _injetar_cookies_no_contexto_pw(driver, cks_env)
            _salvar_cookies_alvara_disco(cks_env)
            _SESSAO_ALVARA_CACHE = _sessao_com_cookies(cks_env)
            return _SESSAO_ALVARA_CACHE

    if not forcar_renovacao:
        # 3) Cookies já presentes no BrowserContext Playwright
        cks_pw = _extrair_cookies_contexto_pw(driver) if driver is not None else []
        if cks_pw:
            _SESSAO_ALVARA_CACHE = _sessao_com_cookies(cks_pw)
            return _SESSAO_ALVARA_CACHE

        # 4) Cache persistido em disco
        cks_disco = _carregar_cookies_alvara_disco()
        if cks_disco:
            _SESSAO_ALVARA_CACHE = _sessao_com_cookies(cks_disco)
            return _SESSAO_ALVARA_CACHE

    # 5) Fallback interativo no terminal (nunca abre aba de login no driver do pw.py)
    cks_term = _solicitar_cookies_terminal()
    if cks_term:
        _ULTIMO_JSESSIONID_FIREFOX = _valor_jsessionid(cks_term)
        _injetar_cookies_no_contexto_pw(driver, cks_term)
        _salvar_cookies_alvara_disco(cks_term)
        _SESSAO_ALVARA_CACHE = _sessao_com_cookies(cks_term)
        return _SESSAO_ALVARA_CACHE

    raise SessaoAlvaraExpiradaError(
        'Sessão do Alvará Eletrônico indisponível — autentique em alvaraeletronico.trt2.jus.br no Firefox'
    )


def buscar_contas_html(sessao: requests.Session, numero_processo: str, timeout: int = 45) -> str:
    """POST `/portaltrtsp/pages/movimentacao/conta/buscar` e valida retorno do formulário."""
    num = str(numero_processo or '').strip()
    if not num:
        raise ValueError('Número do processo vazio')

    corpo = urlencode({
        'contaSelecionada': '',
        'exibirTJSP': 'false',
        'numeroProcesso': num,
        'idProcesso': '',
        'numeroConta': '',
    })
    resp = sessao.post(
        URL_BUSCAR,
        data=corpo,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f'POST /buscar devolveu HTTP {resp.status_code}')

    html = resp.text or ''
    if 'form_movimentacao_conta' not in html and 'table_contas' not in html:
        raise SessaoAlvaraExpiradaError('Resposta sem formulário de contas — sessão do Alvará expirada')
    return html


def extrair_contas_do_html(html: str) -> List[Dict[str, Any]]:
    """Extrai contas e parcelas do HTML devolvido pelo POST `/buscar` (paridade 1:1 com JS)."""
    soup = BeautifulSoup(html, 'html.parser')
    contas: List[Dict[str, Any]] = []

    for tr in soup.find_all('tr', id=re.compile(r'^linhaConta_\d+')):
        m = re.match(r'linhaConta_(\d+)', tr.get('id') or '')
        if not m:
            continue
        id_conta = m.group(1)
        tds_conta = tr.find_all('td', recursive=False)
        numero_conta = tds_conta[1].get_text(strip=True) if len(tds_conta) > 1 else ''

        td_status = tr.find('td', id=re.compile(r'^td_status'))
        status = td_status.get_text(strip=True) if td_status else ''

        td_dep = tr.find('td', id=re.compile(r'^td_saldo_conta_'))
        depositado_txt = td_dep.get_text(strip=True) if td_dep else ''

        td_disp = tr.find('td', id=re.compile(r'^td_saldo_corrigido_conta_'))
        tem_img = bool(td_disp and td_disp.find('img'))
        disponivel_txt = td_disp.get_text(strip=True) if td_disp else ''

        parcelas: List[Dict[str, Any]] = []
        pat_parc = re.compile(rf'^linhaParcela_{re.escape(id_conta)}_(\d+)')
        for lp in soup.find_all('tr', id=pat_parc):
            mp = pat_parc.match(lp.get('id') or '')
            if not mp:
                continue
            tds = lp.find_all('td')
            if len(tds) < 6:
                continue
            td_p_dep = lp.find('td', id=re.compile(r'^td_saldo_parcela_depositado_'))
            td_p_disp = lp.find('td', id=re.compile(r'^td_saldo_parcela_saldo_'))
            parcelas.append({
                'idParcela': mp.group(1),
                'numero': tds[1].get_text(strip=True),
                'data': tds[2].get_text(strip=True),
                'depositante': tds[3].get_text(strip=True),
                'cpfCnpj': tds[4].get_text(strip=True),
                'depositadoTexto': td_p_dep.get_text(strip=True) if td_p_dep else '',
                'disponivelTexto': td_p_disp.get_text(strip=True) if td_p_disp else '',
                'disponivelValor': 0.0,
            })

        contas.append({
            'idConta': id_conta,
            'numeroConta': numero_conta,
            'status': status,
            'depositadoTexto': depositado_txt,
            'depositadoValor': parse_moeda(depositado_txt),
            'disponivelTexto': disponivel_txt,
            'temValorNoHtml': (not tem_img) and (parse_moeda(disponivel_txt) > 0),
            'parcelas': parcelas,
            'totalDisponivelValor': 0.0,
            'totalDisponivelTexto': formatar_brl(0.0),
            'origemSaldo': 'html',
            'paginasLidas': 0,
        })

    return contas


def saldo_conta_api(sessao: requests.Session, id_conta: str, timeout: int = 30) -> Optional[Dict[str, Any]]:
    """GET `/obterSaldo/{idConta}` — valor disponível da conta em uma única chamada."""
    resp = sessao.get(
        f'{URL_OBTER_SALDO}/{id_conta}?_={_ts_ms()}',
        headers={'X-Requested-With': 'XMLHttpRequest'},
        timeout=timeout,
    )
    if resp.status_code != 200:
        return None
    try:
        dados = resp.json()
    except Exception:
        return None
    if not isinstance(dados, dict) or str(dados.get('codigoRetorno')) != '0':
        return None

    texto = dados.get('valorSaldoCorrigidoFormatado')
    val_raw = dados.get('valorSaldoCorrigido')
    valor = float(val_raw) if isinstance(val_raw, (int, float)) else parse_moeda(texto)
    return {
        'texto': texto or formatar_brl(valor),
        'valor': valor,
        'agendadoTexto': dados.get('valorCapitalAgendadoFormatado') or '',
        'bloqueadoTexto': dados.get('valorCapitalBloqueadoFormatado') or '',
        'depositadoTexto': dados.get('valorDepositoOriginalFormatado') or '',
    }


def uma_pagina_parcelas(sessao: requests.Session, id_conta: str, pagina: int, timeout: int = 30) -> Tuple[List[Dict[str, Any]], bool]:
    """GET `/obterSaldo/{idConta}/parcelas/{pagina}/3` -> `(dados, fim)`."""
    resp = sessao.get(
        f'{URL_OBTER_SALDO}/{id_conta}/parcelas/{pagina}/3?_={_ts_ms()}',
        headers={'X-Requested-With': 'XMLHttpRequest'},
        timeout=timeout,
    )
    if resp.status_code != 200:
        return [], True
    try:
        dados = resp.json()
    except Exception:
        return [], True
    if not dados:
        return [], True
    if isinstance(dados, dict) and 'emptyList' in dados:
        return [], True
    arr = dados if isinstance(dados, list) else [dados]
    return arr, len(arr) == 0


def _casar_parcelas(sessao: requests.Session, conta: Dict[str, Any], total_paginas: int, alvo: float) -> None:
    """Percorre páginas de parcelas de trás para frente até fechar o saldo confirmado."""
    acumulado = 0.0
    paginas_lidas = 0
    parcelas_por_id = {str(p['idParcela']): p for p in conta['parcelas']}

    for k in range(min(total_paginas, MAX_PAGINAS_PARCELAS) - 1, -1, -1):
        if acumulado >= alvo - TOLERANCIA:
            break
        dados, fim = uma_pagina_parcelas(sessao, conta['idConta'], k)
        if fim:
            continue
        paginas_lidas += 1
        for reg in dados:
            if not isinstance(reg, dict):
                continue
            p = parcelas_por_id.get(str(reg.get('idParcela')))
            if not p:
                continue
            texto = reg.get('valorSaldoCorrigidoFormatado')
            if not texto:
                continue
            p['disponivelTexto'] = texto
            p['disponivelValor'] = parse_moeda(texto)
            p['fonte'] = 'api'
            acumulado += p['disponivelValor']

    conta['paginasLidas'] = paginas_lidas
    conta['parcelasFecharam'] = abs(acumulado - alvo) < TOLERANCIA


def consultar_saldos_completos(
    numero_processo: str,
    *,
    driver: Any = None,
    sessao: Optional[requests.Session] = None,
) -> List[Dict[str, Any]]:
    """Consulta contas + saldos + parcelas via API do Alvará Eletrônico (com 1 retry de sessão)."""
    global _SESSAO_ALVARA_CACHE

    sess = sessao or obter_sessao_alvara(driver)
    try:
        html = buscar_contas_html(sess, numero_processo)
    except SessaoAlvaraExpiradaError:
        if sessao is not None:
            raise
        _SESSAO_ALVARA_CACHE = None
        sess = obter_sessao_alvara(driver, forcar_renovacao=True)
        html = buscar_contas_html(sess, numero_processo)

    contas = extrair_contas_do_html(html)
    for conta in contas:
        total_paginas = math.ceil(len(conta['parcelas']) / 3)
        do_html = parse_moeda(conta['disponivelTexto'])
        if conta['temValorNoHtml'] and do_html > 0:
            valor_saldo = do_html
            origem = 'html'
        else:
            api_res = saldo_conta_api(sess, conta['idConta'])
            if api_res is not None:
                valor_saldo = api_res['valor']
                origem = 'api-conta'
            else:
                valor_saldo = 0.0
                origem = 'indisponivel'

        conta['totalDisponivelValor'] = valor_saldo
        conta['totalDisponivelTexto'] = formatar_brl(valor_saldo)
        conta['origemSaldo'] = origem
        conta['totalPaginas'] = total_paginas

        if valor_saldo > 0 and total_paginas > 0:
            _casar_parcelas(sess, conta, total_paginas, valor_saldo)

    return contas


def montar_saida_html(contas: List[Dict[str, Any]], numero_processo: Optional[str] = None) -> Optional[str]:
    """Monta o HTML exatamente no formato de `Script/alvara/extracao_siscondj.js::montarSaidaHtml`."""
    com_saldo = [c for c in contas if float(c.get('totalDisponivelValor') or 0.0) > 0]
    if not com_saldo:
        return None

    data_conf = datetime.now().strftime('%d/%m/%Y')
    p_style = (
        'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;'
        'text-align:justify !important;text-indent:4.5cm;"'
    )
    p_item_style = (
        'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:1cm;'
        'text-align:justify !important;text-indent:4.5cm;"'
    )

    partes = []
    if numero_processo and str(numero_processo).strip():
        partes.append(f'<p {p_style}>Processo: {str(numero_processo).strip()}</p>')
    partes.append(f'<p {p_style}>Data da conferência: {data_conf}</p>')
    for idx, conta in enumerate(com_saldo):
        partes.append(f'<p {p_style}>Conta judicial: {conta["numeroConta"]}</p>')
        partes.append(f'<p {p_style}>Total disponível: {formatar_brl(conta["totalDisponivelValor"])}</p>')

        depositos = [
            p for p in (conta.get('parcelas') or [])
            if float(p.get('disponivelValor') or 0.0) > 0 and p.get('data') and p.get('depositante')
        ]
        if depositos:
            partes.append(f'<p {p_style}>Discriminação de depósitos disponíveis:</p>')
            for dep in depositos:
                partes.append(
                    f'<p {p_item_style}>• {dep["data"]} - {dep["depositante"]} - '
                    f'{formatar_brl(dep["disponivelValor"])}</p>'
                )
        else:
            partes.append(f'<p {p_style}>(Consultar parcelas individuais - expandir detalhes na tela)</p>')

        if idx < len(com_saldo) - 1:
            partes.append(f'<p {p_style}><br data-cke-filler="true"></p>')

    return ''.join(partes)


def _resolver_numero_e_id_processo(driver: Any, numero_processo: Optional[str] = None, id_processo: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Resolve `(numero_processo, id_processo)` via API do PJe ou URL do driver."""
    from atos.api_fluxos import _criar_client, _extrair_id_processo

    pid = _extrair_id_processo(driver, id_processo)
    num = str(numero_processo or '').strip()
    if num:
        m = _RE_CNJ.search(num)
        num = m.group(0) if m else num

    if pid and num:
        return num, pid

    client, _ = _criar_client(driver)
    if not pid and num:
        pid = client.id_processo_por_numero(num)
    if pid and not num:
        dados = client.processo_por_id(pid) or {}
        num = str(dados.get('numero') or dados.get('numeroProcesso') or '').strip()
        if num:
            m = _RE_CNJ.search(num)
            if m:
                num = m.group(0)
    return (num or None), (str(pid) if pid else None)


_CAMPOS_SALDO_SIF = (
    'saldoDisponivel',
    'valorSaldoDisponivel',
    'valorSaldoAtual',
    'saldoAtual',
    'valorSaldoCorrigido',
    'valorSaldo',
    'saldo',
    'valorDisponivel',
    'valorAtualizado',
    'valorLiquido',
    'valor',
)

_CAMPOS_LISTA_CONTAS_SIF = (
    'contas',
    'listaContas',
    'contasJudiciais',
    'depositos',
    'dados',
    'registros',
)


def _extrair_valor_conta_sif(conta: Dict[str, Any]) -> float:
    saldo_obj = conta.get('saldo')
    if isinstance(saldo_obj, dict):
        # Schema real do SIF: {"total": 12451.29, "provisionado": 0.0, "disponivel": 12451.29}
        for subcampo in ('disponivel', 'saldoDisponivel', 'valorDisponivel'):
            if subcampo in saldo_obj and saldo_obj[subcampo] not in (None, ''):
                return max(0.0, parse_moeda(saldo_obj[subcampo]))
        return 0.0

    for campo in _CAMPOS_SALDO_SIF:
        if campo in conta and conta[campo] not in (None, ''):
            val = parse_moeda(conta[campo])
            if val > 0:
                return val
    return 0.0


def _formatar_conta_sif(conta: Dict[str, Any]) -> str:
    cj = conta.get('contaJudicial')
    if isinstance(cj, dict):
        u = cj.get('unidade', '')
        p = cj.get('produto', '')
        c = cj.get('conta', '')
        dv = cj.get('dv', '')
        return f'{u}.{p}.{c}-{dv}'
    return str(conta.get('numeroConta') or conta.get('conta') or cj or '')


def _analisar_resposta_sif(dados: Any) -> Dict[str, Any]:
    """Interpreta resposta JSON de `GET /sif-financeiro-api/api/listas/contas/{cnj}`."""
    itens = dados if isinstance(dados, list) else ([dados] if isinstance(dados, dict) else [])
    contas_com_saldo: List[Dict[str, Any]] = []
    total_disponivel = 0.0

    for item in itens:
        if not isinstance(item, dict):
            continue
        banco_obj = item.get('banco')
        banco_nome = (
            banco_obj.get('nome') if isinstance(banco_obj, dict) else str(banco_obj or '')
        )

        lista_sub: List[Dict[str, Any]] = []
        for chave_lista in _CAMPOS_LISTA_CONTAS_SIF:
            sub = item.get(chave_lista)
            if isinstance(sub, list):
                lista_sub.extend([x for x in sub if isinstance(x, dict)])

        if lista_sub:
            for c in lista_sub:
                val = _extrair_valor_conta_sif(c)
                if val > 0:
                    total_disponivel += val
                    contas_com_saldo.append({
                        'banco': banco_nome,
                        'conta': _formatar_conta_sif(c),
                        'valor': val,
                    })
        else:
            val = _extrair_valor_conta_sif(item)
            if val > 0:
                total_disponivel += val
                contas_com_saldo.append({
                    'banco': banco_nome,
                    'conta': _formatar_conta_sif(item),
                    'valor': val,
                })

    return {
        'ok': True,
        'tem_saldo': total_disponivel > 0,
        'total_disponivel': round(total_disponivel, 2),
        'contas_com_saldo': contas_com_saldo,
        'bruto': dados,
    }


def consultar_saldo_sif_api(
    driver: Any,
    numero_processo: str,
    *,
    timeout: int = 20,
) -> Dict[str, Any]:
    """Consulta saldo no SIF via `GET /sif-financeiro-api/api/listas/contas/{cnj}` (API do PJe)."""
    from atos.api_fluxos import _criar_client

    cnj_digitos = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
    if len(cnj_digitos) != 20:
        logger.warning('[PEC][SALDO][SIF] CNJ inválido para consulta SIF: %r', numero_processo)
        return {'ok': False, 'tem_saldo': False, 'total_disponivel': 0.0, 'contas_com_saldo': [], 'erro': 'cnj_invalido'}

    try:
        client, _ = _criar_client(driver)
        res = client.request_gateway(
            'GET',
            f'/sif-financeiro-api/api/listas/contas/{cnj_digitos}',
            timeout=timeout,
        )
        if not res.get('ok'):
            logger.warning(
                '[PEC][SALDO][SIF] Falha HTTP na consulta SIF (%s): status=%s err=%s',
                numero_processo, res.get('status'), res.get('error'),
            )
            return {'ok': False, 'tem_saldo': False, 'total_disponivel': 0.0, 'contas_com_saldo': [], 'erro': res.get('error')}

        analise = _analisar_resposta_sif(res.get('data'))
        logger.info(
            '[PEC][SALDO][SIF] %s: tem_saldo=%s | total=%s | contas=%d',
            numero_processo,
            analise['tem_saldo'],
            formatar_brl(analise['total_disponivel']),
            len(analise['contas_com_saldo']),
        )
        return analise
    except Exception as e:
        logger.warning('[PEC][SALDO][SIF] Exceção ao consultar SIF para %s: %s', numero_processo, e)
        return {'ok': False, 'tem_saldo': False, 'total_disponivel': 0.0, 'contas_com_saldo': [], 'erro': str(e)}


def executar_saldo_alvara_api(
    driver: Any,
    *,
    numero_processo: Optional[str] = None,
    id_processo: Optional[str] = None,
    sessao_alvara: Optional[requests.Session] = None,
    debug: bool = False,
) -> bool:
    """Executa o fluxo completo do botão `Saldo` de `pjetools.user.js` 100% via API:
    - Saldo > 0 no SISCONDJ: anexa Certidão `xsiscon` ('Valores disponíveis Siscon') + comentário GIGS 'Bruna Liberação' (Lib0).
    - Sem saldo no SISCONDJ -> consulta SIF (`/sif-financeiro-api/api/listas/contas/{cnj}`):
      - Saldo > 0 no SIF: cria comentário GIGS 'Bruna Liberação SIF' (sem anexar).
      - Sem saldo no SIF: elabora Despacho `ato_parcof` (`taparc`, prazo=11) + GIGS `1, '', 'xs pec'`, ambos via API.
    """
    from pje_api.gigs import criar_comentario_api, criar_gigs_api
    from atos.api_fluxos import anexar_documento_api, ato_judicial_api

    num_proc, pid = _resolver_numero_e_id_processo(driver, numero_processo=numero_processo, id_processo=id_processo)
    if not num_proc or not pid:
        logger.error('[PEC][SALDO] Não foi possível resolver processo (num=%s, pid=%s)', num_proc, pid)
        return False

    t0 = time.time()
    contas = consultar_saldos_completos(num_proc, driver=driver, sessao=sessao_alvara)
    html_saldo = montar_saida_html(contas, numero_processo=num_proc)
    ms = int((time.time() - t0) * 1000)

    if html_saldo:
        total_disp = sum(float(c.get('totalDisponivelValor') or 0.0) for c in contas if float(c.get('totalDisponivelValor') or 0.0) > 0)
        logger.info('[PEC][SALDO] %s: SALDO POSITIVO (%s em %d conta(s), %dms) -> Siscon + Lib0 via API',
                    num_proc, formatar_brl(total_disp), len(contas), ms)
        res_doc = anexar_documento_api(
            driver,
            id_processo=pid,
            tipo_doc='Certidão',
            titulo='Valores disponíveis Siscon',
            modelo_nome='xsiscon',
            substituir_termos={'--': html_saldo},
            sigilo=False,
        )
        res_gigs = criar_comentario_api(
            driver,
            'Bruna Liberação',
            visibilidade='LOCAL',
            id_processo=pid,
            log=True,
        )
        ok_doc = bool(res_doc and res_doc.get('ok'))
        ok_gigs = bool(res_gigs and res_gigs.get('ok'))
        if debug or not (ok_doc and ok_gigs):
            logger.info('[PEC][SALDO] Resultado Siscon: doc=%s gigs_lib0=%s', res_doc, res_gigs)
        return ok_doc and ok_gigs

    # Sem saldo no SISCONDJ -> consulta SIF via API
    sif_res = consultar_saldo_sif_api(driver, num_proc)
    if sif_res.get('tem_saldo'):
        logger.info(
            '[PEC][SALDO] %s: SALDO POSITIVO NO SIF (%s em %d conta(s)) -> GIGS "Bruna Liberação SIF" (sem anexar)',
            num_proc,
            formatar_brl(sif_res.get('total_disponivel') or 0.0),
            len(sif_res.get('contas_com_saldo') or []),
        )
        res_gigs_sif = criar_comentario_api(
            driver,
            'Bruna Liberação SIF',
            visibilidade='LOCAL',
            id_processo=pid,
            log=True,
        )
        ok_gigs_sif = bool(res_gigs_sif and res_gigs_sif.get('ok'))
        if debug or not ok_gigs_sif:
            logger.info('[PEC][SALDO] Resultado SIF: %s', res_gigs_sif)
        return ok_gigs_sif

    logger.info('[PEC][SALDO] %s: SEM SALDO SISCONDJ/SIF (%d conta(s), %dms) -> ato_parcof (taparc) + GIGS 1,,xs pec via API',
                num_proc, len(contas), ms)
    res_ato = ato_judicial_api(
        driver,
        id_processo=pid,
        conclusao_tipo='Despacho',
        modelo_nome='taparc',
        descricao='Falta parcela ou penhora mensal',
        sigilo=False,
        intimar=True,
        prazo=11,
        marcar_pec=False,
        assinar=False,
    )
    res_gigs = criar_gigs_api(
        driver,
        1,
        '',
        'xs pec',
        id_processo=pid,
        log=True,
    )
    ok_ato = bool(res_ato and res_ato.get('ok'))
    ok_gigs = bool(res_gigs and res_gigs.get('ok'))
    if debug or not (ok_ato and ok_gigs):
        logger.info('[PEC][SALDO] Resultado sem saldo: ato_parcof=%s gigs=%s', res_ato, res_gigs)
    return ok_ato and ok_gigs


__all__ = [
    'SessaoAlvaraExpiradaError',
    'buscar_contas_html',
    'consultar_saldo_sif_api',
    'consultar_saldos_completos',
    'executar_saldo_alvara_api',
    'extrair_contas_do_html',
    'formatar_brl',
    'montar_saida_html',
    'obter_sessao_alvara',
    'parse_moeda',
]
