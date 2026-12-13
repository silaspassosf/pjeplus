"""Prazo P2B - Gateway (API + Fluxo + Helpers)"""

import io
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from Fix import espera

from .p2b_core import (
    carregar_progresso_p2b, marcar_processo_executado_p2b, normalizar_texto,
    parse_gigs_param, processo_ja_executado_p2b,
)
from .p2b_documentos import _fechar_aba_processo
from .p2b_fluxo_lazy import _lazy_import
from .p2b_fluxo_prescricao import prescreve, analisar_timeline_prescreve_js_puro
from .p2b_documentos import _definir_regras_processamento, _processar_regras_gerais

try:
    from Fix.extracao import extrair_dados_processo
except Exception:
    extrair_dados_processo = None

logger = logging.getLogger(__name__)

from Fix.variaveis import cliente_para, session_from_driver, url_processo_detalhe
from Fix import espera


class SessaoExpiradaError(Exception):
    """Lançada quando a API retorna 401 — sessão expirada."""
    pass


_TIPOS_RELEVANTES = re.compile(r'^(despacho|decis[aã]o|senten[cç]a|conclus[aã]o)', re.IGNORECASE)

_RE_PRAZO_CURTO_2D = re.compile(
    r'\b(0?2\s*(?:\(dois\)\s*)?dias?|dois\s*dias?|48\s*(?:\(quarenta\s+e\s+oito\)\s*)?h(?:oras?|s)?)\b',
    re.IGNORECASE,
)
_RE_EXECUCAO_P2B = re.compile(
    r'sob\s+pena\s+de\s+(?:prosseguimento\s+da\s+)?execu[cç][aã]o',
    re.IGNORECASE,
)


def _eh_despacho_2_dias_execucao(texto: str) -> bool:
    """Verifica se o despacho é o caso específico de prazo curto (2 dias / 48h) com execução."""
    if not texto:
        return False
    from Fix.utils import normalizar_texto
    norm = normalizar_texto(texto)
    tem_prazo = bool(_RE_PRAZO_CURTO_2D.search(norm))
    tem_exec = bool(_RE_EXECUCAO_P2B.search(norm))
    tem_recolhimento = any(k in norm for k in ['recolhimento', 'custas', 'honorarios', 'comprovar', 'pagamento'])
    return tem_prazo and tem_exec and tem_recolhimento


def extrair_documento_relevante(driver: Any) -> Dict[str, Any]:
    """Extrai o primeiro documento relevante via API (/timeline + /documentos/.../conteudo)."""

    m = re.search(r'/processo/(\d+)', driver.current_url)
    if not m:
        return _falha('id_processo não detectado na URL: ' + driver.current_url)
    id_processo = m.group(1)

    sess, host = session_from_driver(driver)
    base = f'https://{host}'

    url_timeline = (
        f'{base}/pje-comum-api/api/processos/id/{id_processo}/timeline'
        '?buscarDocumentos=true&buscarMovimentos=false&somenteDocumentosAssinados=false'
    )
    timeline = None
    ultimo_erro = None
    for tentativa in range(3):
        try:
            r = sess.get(url_timeline, timeout=30)
            if r.status_code == 401:
                return _falha('sessao_expirada_401', sessao_expirada=True)
            r.raise_for_status()
            timeline = r.json()
            break
        except Exception as e:
            ultimo_erro = e
            if tentativa < 2:
                espera.assentar(driver, 3, motivo='retry timeline API')
    if timeline is None:
        return _falha(f'timeline HTTP error: {ultimo_erro}')

    doc = next((i for i in timeline if _TIPOS_RELEVANTES.match((i.get('tipo') or '').strip())), None)
    if not doc:
        tipos = list({i.get('tipo', '?') for i in timeline})
        return _falha(f'nenhum documento relevante na timeline. Tipos: {tipos}')

    id_doc = str(doc.get('id') or doc.get('idDocumento') or '')
    tipo = doc.get('tipo', '')
    titulo = doc.get('titulo', '')

    data_str = doc.get('dataJuntada') or doc.get('dataCadastro') or doc.get('data')
    dias_idade = None
    if data_str:
        try:
            from datetime import datetime, timezone, timedelta
            from fluxos.pec.runtime_pec import _carregar_calendario_dias_uteis

            data_str_clean = data_str.replace('Z', '+00:00')
            dt_doc = datetime.fromisoformat(data_str_clean)
            if dt_doc.tzinfo is None:
                dt_doc = dt_doc.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)

            dias_calendario, intervalo = _carregar_calendario_dias_uteis()
            data_atual = dt_doc.date()
            data_fim = now.date()

            dias_uteis = 0
            while data_atual < data_fim:
                data_atual += timedelta(days=1)
                dentro_intervalo = intervalo and intervalo[0] <= data_atual <= intervalo[1]
                if dias_calendario and dentro_intervalo:
                    if data_atual in dias_calendario:
                        dias_uteis += 1
                else:
                    if data_atual.weekday() < 5:
                        dias_uteis += 1

            dias_idade = dias_uteis
            logger.info(f'[p2b_api] Data documento: {data_str} -> {dt_doc.isoformat()} (Idade: {dias_idade} dias úteis)')
        except Exception as e:
            logger.warning(f'[p2b_api] erro ao calcular data do doc {data_str}: {e}')

    logger.info(f'[p2b_api] doc relevante: tipo={tipo} id={id_doc} data_extraida={data_str} idade_dias={dias_idade}')

    url_conteudo = f'{base}/pje-comum-api/api/processos/id/{id_processo}/documentos/id/{id_doc}/conteudo'
    try:
        r = sess.get(url_conteudo, timeout=60, stream=True)
        r.raise_for_status()
        pdf_bytes = r.content
    except Exception as e:
        if dias_idade is not None and dias_idade <= 5:
            return _falha('decisao_recente_menos_5_dias', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo, decisao_recente=True, data_extraida=data_str, idade_dias=dias_idade)
        return _falha(f'/conteudo download error: {e}', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo)

    texto = ''
    ctype = (r.headers.get('content-type') or '').lower()
    if pdf_bytes and pdf_bytes.startswith(b'%PDF'):
        from fluxos.mandado.apoio_fluxos import _extrair_texto_pdf_bytes
        texto = _extrair_texto_pdf_bytes(pdf_bytes, log=True) or ''
    elif pdf_bytes and ('json' in ctype or pdf_bytes.lstrip().startswith(b'{')):
        import base64
        import html as _html
        try:
            payload = r.json()
        except Exception:
            payload = None
        if isinstance(payload, dict):
            b64_val = (
                payload.get('conteudoBase64')
                or payload.get('arquivo')
                or payload.get('pdf')
                or payload.get('conteudo')
            )
            if isinstance(b64_val, str) and b64_val.strip():
                try:
                    dec = base64.b64decode(b64_val.strip())
                except Exception:
                    dec = b''
                if dec.startswith(b'%PDF'):
                    from fluxos.mandado.apoio_fluxos import _extrair_texto_pdf_bytes
                    texto = _extrair_texto_pdf_bytes(dec, log=True) or ''
                elif dec:
                    try:
                        html_txt = dec.decode('utf-8')
                    except UnicodeDecodeError:
                        html_txt = dec.decode('latin-1', errors='replace')
                    texto = re.sub(r'<[^>]+>', ' ', html_txt)
                    texto = _html.unescape(texto)
                    texto = re.sub(r'\s+', ' ', texto).strip()
            if not texto:
                for k_txt in ('conteudoHtml', 'conteudoTexto', 'texto', 'conteudo'):
                    v_txt = payload.get(k_txt)
                    if isinstance(v_txt, str) and v_txt.strip():
                        texto = re.sub(r'<[^>]+>', ' ', v_txt)
                        texto = _html.unescape(texto)
                        texto = re.sub(r'\s+', ' ', texto).strip()
                        break
    elif pdf_bytes and ('html' in ctype or pdf_bytes.lstrip().startswith(b'<')):
        import html as _html
        try:
            html_txt = pdf_bytes.decode('utf-8')
        except UnicodeDecodeError:
            html_txt = pdf_bytes.decode('latin-1', errors='replace')
        texto = re.sub(r'<[^>]+>', ' ', html_txt)
        texto = _html.unescape(texto)
        texto = re.sub(r'\s+', ' ', texto).strip()
    else:
        if dias_idade is not None and dias_idade <= 5:
            return _falha('decisao_recente_menos_5_dias', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo, decisao_recente=True, data_extraida=data_str, idade_dias=dias_idade)
        return _falha(
            f'/conteudo não é PDF. Content-Type={r.headers.get("content-type")} primeiros bytes={pdf_bytes[:20]!r}',
            id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo,
        )

    if not texto or len(texto) < 20:
        if dias_idade is not None and dias_idade <= 5:
            return _falha('decisao_recente_menos_5_dias', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo, decisao_recente=True, data_extraida=data_str, idade_dias=dias_idade)
        return _falha('PDF sem texto extraível (possivelmente escaneado)', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo)

    logger.info(f'[p2b_api] texto extraído: {len(texto)} chars')

    if dias_idade is not None and dias_idade <= 5:
        if _eh_despacho_2_dias_execucao(texto):
            if dias_idade >= 2:
                logger.info(
                    f'[p2b_api] doc relevante ({tipo}) tem data recente ({dias_idade} dias úteis <= 5), '
                    f'mas é despacho específico com prazo de 2 dias/48h já decorrido — processando.'
                )
            else:
                logger.info(
                    f'[p2b_api] doc relevante ({tipo}) é despacho com prazo de 2 dias/48h, '
                    f'mas data é muito recente ({dias_idade} dias úteis < 2), pulando (<= 5 dias úteis).'
                )
                return _falha('decisao_recente_menos_5_dias', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo, decisao_recente=True, data_extraida=data_str, idade_dias=dias_idade)
        else:
            logger.info(f'[p2b_api] doc relevante ({tipo}) tem data recente ({data_str}), pulando (<= 5 dias úteis).')
            return _falha('decisao_recente_menos_5_dias', id_processo=id_processo, id_documento=id_doc, tipo=tipo, titulo=titulo, decisao_recente=True, data_extraida=data_str, idade_dias=dias_idade)

    return {
        'sucesso': True,
        'conteudo': texto,
        'tipo': tipo,
        'titulo': titulo,
        'id_documento': id_doc,
        'id_processo': id_processo,
        'erro': None,
        'data_extraida': data_str,
        'idade_dias': dias_idade,
    }


def _falha(msg: str, **extra) -> Dict[str, Any]:
    logger.warning(f'[p2b_api] {msg}')
    return {'sucesso': False, 'conteudo': None, 'tipo': None, 'titulo': None, 'id_documento': None, 'id_processo': None, 'erro': msg, **extra}


def processar_processo_por_id_api(driver: Any, id_processo: int, host: str = 'pje.trt2.jus.br') -> Dict[str, Any]:
    """Abre detalhe do processo e tenta localizar+extrair documento relevante."""
    detalhe_url = f'https://{host}/pjekz/processo/{id_processo}/detalhe/'
    logger.info(f'[P2B_API] Abrindo processo id={id_processo} url={detalhe_url}')

    try:
        driver.get(detalhe_url)
    except Exception as e:
        return {'sucesso': False, 'erro': 'nav_failure', 'mensagem': str(e)}

    espera.assentar(driver, 1.5)

    try:
        resultado = extrair_documento_relevante(driver)
    except Exception as e:
        return {'sucesso': False, 'erro': 'extracao_exception', 'mensagem': str(e)}

    if not resultado or not resultado.get('sucesso'):
        return {'sucesso': False, 'erro': 'nenhum_documento_relevante', 'info': resultado}

    return {
        'sucesso': True,
        'metodo': 'api_pdfplumber',
        'conteudo': resultado.get('conteudo'),
        'info': {k: v for k, v in resultado.items() if k not in ('conteudo',)},
        'indice': 0,
    }


GIGS_API_MAX_WORKERS = 20


def _abrir_tarefa_e_tentar_iniciar_execucao(driver: Any, timeout: int = 10) -> bool:
    """Abre a tarefa mais recente usando o helper geral do projeto e clica em 'Iniciar execução' se existir."""
    url_atual = driver.current_url or ''
    if '/tarefa/' not in url_atual:
        try:
            from atos.movimentos_fluxo import abrir_tarefa_por_api

            if not abrir_tarefa_por_api(driver, timeout=timeout):
                return False
        except Exception as e:
            logger.warning('[FLUXO_PZ] inicar_exec: falha ao abrir tarefa via helper geral: %s', e)
            return False

    try:
        from Fix.core import aguardar_renderizacao_nativa, safe_click_no_scroll
        seletor = "button[aria-label='Iniciar execução'], button[aria-label='Iniciar execucao']"
        aguardar_renderizacao_nativa(driver, seletor, modo='aparecer', timeout=min(8, timeout))

        btn = espera.elemento(driver, seletor, teto=min(8, timeout))
        if btn:
            is_disabled = (
                btn.get_attribute('disabled') is not None
                or 'mat-button-disabled' in (btn.get_attribute('class') or '')
                or getattr(btn, 'is_enabled', lambda: True)() is False
            )
            if not is_disabled:
                safe_click_no_scroll(driver, btn)
                try:
                    aguardar_renderizacao_nativa(driver, 'pje-botoes-transicao button', modo='aparecer', timeout=min(6, timeout))
                except Exception:
                    pass
                return True
            else:
                logger.info('[FLUXO_PZ] inicar_exec: botão "Iniciar execução" detectado, porém inativo')
                return False
        return False
    except Exception:
        return False


def _abrir_tarefa(driver: Any, timeout: int = 10) -> bool:
    """Abre a tarefa mais recente na mesma aba, sem clicar em "Iniciar execução"."""
    if '/tarefa/' in (getattr(driver, 'current_url', '') or ''):
        return True
    try:
        from atos.movimentos_fluxo import abrir_tarefa_por_api
        return bool(abrir_tarefa_por_api(driver, timeout=timeout))
    except Exception as e:
        logger.warning('[FLUXO_PZ] inicar_exec: falha ao abrir tarefa: %s', e)
        return False


def obter_fase_processual(driver, caminho_json: str = 'dadosatuais.json', debug: bool = False) -> Optional[str]:
    """Extrai dados do processo via `extrair_dados_processo` (Fix.extracao) e retorna"""
    try:
        if extrair_dados_processo:
            extrair_dados_processo(driver, caminho_json=caminho_json, debug=debug)
    except Exception as e:
        logger.debug(f'[FLUXO_PZ] extrair_dados_processo falhou: {e}')

    p = Path(caminho_json)
    if not p.exists():
        logger.debug(f'[FLUXO_PZ] obter_fase_processual: {caminho_json} não encontrado')
        return None

    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        fase = data.get('labelFaseProcessual')
        if isinstance(fase, str):
            return fase.strip()
        return None
    except Exception as e:
        logger.debug(f'[FLUXO_PZ] Erro ao ler {caminho_json}: {e}')
        return None


MOV_HOMOLOGADA_LIQUIDACAO = 50047

GIGS_OBS_REGISTRAR_OBRIGACAO = 'registrar obrigação'
GIGS_OBS_PJDP_PASSIVO = 'PJDP no polo passivo, verificar'
CREDITO_MOCK = '0,01'
SCRIPTS_DIR = Path(__file__).parent / 'scripts'


def _polo_passivo_tem_pjdp(client, id_processo: str) -> Tuple[bool, str]:
    """Detecta PJDP no polo passivo via API /partes usando o filtro de bianca/triagem."""
    if not client or not id_processo or not hasattr(client, 'partes'):
        return False, ''
    try:
        from fluxos.triagem.regras import (
            _detectar_pjdp_api,
            _detectar_pjdp_cadastro_incorreto,
        )

        partes = client.partes(id_processo) or {}
        if not isinstance(partes, dict):
            return False, ''
        passivos = [p for p in (partes.get('PASSIVO') or []) if isinstance(p, dict)]
        if not passivos:
            return False, ''

        capa_dados = {
            'reclamados': [
                {
                    'nome': (p.get('nome') or p.get('nomeParte') or '').strip(),
                    'pjdp': bool(p.get('procuradoria')),
                }
                for p in passivos
            ]
        }
        tem_pjdp, nome = _detectar_pjdp_api(capa_dados)
        if tem_pjdp:
            return True, nome
        suspeitos = _detectar_pjdp_cadastro_incorreto(capa_dados)
        if suspeitos:
            return True, suspeitos[0]
        return False, ''
    except Exception as e:
        logger.warning('[FLUXO_PZ] inicar_exec: checagem PJDP no polo passivo falhou: %s', e)
        return False, ''


def _tem_homologacao_liquidacao(client, id_processo: str) -> bool:
    """True se a timeline tem o movimento 50047 (Homologada a Liquidação)."""
    itens = client.timeline(id_processo, buscarDocumentos=False, buscarMovimentos=True) or []
    for item in itens:
        try:
            if int(item.get('codEvento') or 0) == MOV_HOMOLOGADA_LIQUIDACAO:
                return True
        except (TypeError, ValueError):
            pass
        if 'homologada a liquidacao' in normalizar_texto(str(item.get('titulo') or '')):
            return True
    return False


def decidir_rota_iniciar_exec(client, id_processo: str) -> Optional[str]:
    """Decide o caminho do `inicar_exec` só com API — sem checar botão."""
    try:
        dados = client.processo_por_id(id_processo) or {}
        fase = str(dados.get('labelFaseProcessual') or dados.get('faseProcessual') or '').lower()

        if 'execu' in fase:
            return 'pesquisas'

        if 'liquid' in fase or 'homolog' in fase:
            if not _tem_homologacao_liquidacao(client, id_processo):
                return 'pesqliq'
            obrigacoes = client.obrigacoes_pagar(id_processo)
            if isinstance(obrigacoes, list) and obrigacoes:
                return 'executar_pesquisas'
            return 'mock_pesquisas'

        logger.info('[FLUXO_PZ] inicar_exec: fase processual nao reconhecida (%r)', fase)
    except Exception as e:
        logger.warning('[FLUXO_PZ] inicar_exec: decisao por API falhou: %s', e)
    return None


def _preencher_credito_mock_js(driver: Any, valor: str, placeholder: str = 'Crédito do demandante') -> bool:
    """Preenche o campo monetário com a estratégia de teclado do `debito.js`."""
    page = getattr(driver, 'page', None)
    if page is None:
        logger.warning('[FLUXO_PZ] credito_mock: driver sem page (motor nao suportado)')
        return False

    try:
        from Fix.scripts import carregar_js
        script = carregar_js('credito_mock.js', SCRIPTS_DIR)
    except Exception as e:
        logger.warning('[FLUXO_PZ] credito_mock: falha ao carregar JS: %s', e)
        return False
    if not script:
        logger.warning('[FLUXO_PZ] credito_mock: JS nao encontrado em %s', SCRIPTS_DIR)
        return False

    try:
        res = page.evaluate(script, {'valor': valor, 'placeholder': placeholder}) or {}
    except Exception as e:
        logger.warning('[FLUXO_PZ] credito_mock: falha ao preencher "%s": %s', placeholder, e)
        return False

    if not res.get('ok'):
        logger.warning('[FLUXO_PZ] credito_mock: %s', res.get('motivo') or 'preenchimento falhou')
        return False
    logger.info('[FLUXO_PZ] credito_mock: "%s" = %s', placeholder, res.get('valor'))
    return True


def registrar_credito_mock_0_01(driver: Any, id_processo: str, ignorar_se_ja_existe: bool = True) -> bool:
    """Registra R$ 0,01 como crédito do demandante (obrigação de pagar)."""
    from urllib.parse import urlparse
    from datetime import datetime
    from Fix.browser_suporte import abrir_url_nova_aba, forcar_fechamento_abas_extras
    from Fix.core import safe_click_no_scroll, preencher_campo

    if ignorar_se_ja_existe and id_processo:
        try:
            client = cliente_para(driver)
            obrigacoes = client.obrigacoes_pagar(str(id_processo))
            if isinstance(obrigacoes, list) and any(
                isinstance(o, dict) and o.get('ativo', True) for o in obrigacoes
            ):
                logger.info(
                    '[FLUXO_PZ] credito_mock: processo %s já possui %d obrigação(ões) ativa(s) — pulando inclusão',
                    id_processo, len(obrigacoes),
                )
                return True
        except Exception as e_chk:
            logger.debug('[FLUXO_PZ] credito_mock: checagem prévia de obrigações falhou (%s) — seguindo', e_chk)

    aba_principal = getattr(driver, 'current_window_handle', None)
    host = urlparse(getattr(driver, 'current_url', '') or '').netloc
    if not host:
        logger.warning('[FLUXO_PZ] credito_mock: host nao detectado na URL atual')
        return False

    url = f'https://{host}/pjekz/obrigacao-pagar/{id_processo}/cadastro'
    if not abrir_url_nova_aba(driver, url):
        logger.warning('[FLUXO_PZ] credito_mock: falha ao abrir %s', url)
        return False

    try:
        # Pode abrir direto em table.t-class (sem obrigações) ou na listagem com botão "Incluir obrigação de pagar"
        espera.ate_aparecer(driver, 'table.t-class, a.mat-mini-fab', teto=15)
        if not espera.elemento(driver, 'tbody tr.tr-class', teto=2):
            btn_inc = espera.elemento(
                driver,
                "//a[contains(@class,'mat-mini-fab') or contains(normalize-space(.), 'Incluir obrigação de pagar')]",
                teto=5,
            )
            if btn_inc:
                safe_click_no_scroll(driver, btn_inc)
                espera.ate_aparecer(driver, 'tbody tr.tr-class', teto=12)

        if not espera.ate_aparecer(driver, 'tbody tr.tr-class', teto=15):
            logger.warning('[FLUXO_PZ] credito_mock: tabela de partes nao apareceu')
            return False

        # Marca exatamente 1 Credor e 1 Devedor (1 clique em cada mat-checkbox, só se ainda desmarcado)
        js_marcar_partes = """() => {
            const rows = Array.from(document.querySelectorAll('tbody tr.tr-class'));
            const getPapel = (tr) => {
                const s = tr.querySelector('.mat-select-min-line, mat-select');
                return s ? s.innerText.trim() : '';
            };
            const res = {};
            for (const papel of ['Credor', 'Devedor']) {
                const candidatas = rows.filter(r => getPapel(r) === papel);
                // Prefere a linha principal (Reclamante/Reclamado) quando houver múltiplas
                const preferida = candidatas.find(r => {
                    const t = (r.innerText || '').toLowerCase();
                    return papel === 'Credor' ? t.includes('reclamante') : t.includes('reclamad');
                }) || candidatas[0];
                if (!preferida) {
                    res[papel] = { ok: false, motivo: 'linha nao encontrada' };
                    continue;
                }
                const cb = preferida.querySelector('input[type="checkbox"]');
                const alvo = preferida.querySelector('label.mat-checkbox-layout')
                    || preferida.querySelector('span.mat-checkbox-inner-container')
                    || preferida.querySelector('mat-checkbox')
                    || cb;
                if (cb && !cb.checked && alvo) {
                    alvo.click();
                }
                res[papel] = { ok: !!(cb && cb.checked) };
            }
            return res;
        }"""
        if hasattr(driver, 'page') and driver.page:
            res_partes = driver.page.evaluate(js_marcar_partes) or {}
            logger.info('[FLUXO_PZ] credito_mock: partes marcadas=%s', res_partes)
            if not (res_partes.get('Credor', {}).get('ok') and res_partes.get('Devedor', {}).get('ok')):
                logger.warning('[FLUXO_PZ] credito_mock: falha ao marcar Credor/Devedor: %s', res_partes)
                return False
        else:
            for papel in ('Credor', 'Devedor'):
                xpath = (
                    "(//tbody//tr[contains(@class,'tr-class')]"
                    f"[.//span[contains(@class,'mat-select-min-line')][normalize-space(.)='{papel}']]"
                    "//label[contains(@class,'mat-checkbox-layout')])[1]"
                )
                alvo = espera.elemento(driver, xpath, teto=5)
                if alvo:
                    safe_click_no_scroll(driver, alvo)
                else:
                    logger.warning('[FLUXO_PZ] credito_mock: checkbox de %s nao encontrado', papel)

        espera.assentar(driver, 0.3, motivo='habilitacao do botao Proximo')
        btn_proximo = espera.elemento(driver, "button[name='proximo']", teto=10)
        if not btn_proximo:
            logger.warning('[FLUXO_PZ] credito_mock: botao Proximo nao encontrado')
            return False
        safe_click_no_scroll(driver, btn_proximo)

        if not espera.ate_aparecer(driver, 'input[data-placeholder="Crédito do demandante"]', teto=20):
            logger.warning('[FLUXO_PZ] credito_mock: formulario de inclusao nao abriu')
            return False

        hoje_str = datetime.now().strftime('%d/%m/%Y')
        if hasattr(driver, 'page') and driver.page:
            try:
                loc_data = driver.page.locator('input[data-placeholder="Data do Cálculo"]').first
                loc_data.fill(hoje_str, timeout=5000)
                loc_data.blur(timeout=2000)
            except Exception:
                preencher_campo(driver, 'input[data-placeholder="Data do Cálculo"]', hoje_str)
        else:
            preencher_campo(driver, 'input[data-placeholder="Data do Cálculo"]', hoje_str)

        if not _preencher_credito_mock_js(driver, CREDITO_MOCK):
            return False

        espera.assentar(driver, 0.3, motivo='habilitacao do botao Salvar obrigacao')
        btn_salvar = espera.elemento(driver, "button[name='salvar']", teto=10)
        if not btn_salvar:
            logger.warning('[FLUXO_PZ] credito_mock: botao Salvar nao encontrado')
            return False
        safe_click_no_scroll(driver, btn_salvar)

        # Aguarda modal "Verificando pagamentos cadastrados" / spinners encerrarem
        espera.ate_sumir(
            driver,
            'mat-dialog-container, mat-progress-spinner, mat-progress-bar',
            teto=20,
        )
        espera.assentar(driver, 1.0, motivo='confirmacao pos-salvar obrigacao')

        # Confirma persistência via API /obrigacoespagar
        try:
            client = cliente_para(driver)
            obrigacoes_pos = client.obrigacoes_pagar(str(id_processo))
            if isinstance(obrigacoes_pos, list) and obrigacoes_pos:
                logger.info(
                    '[FLUXO_PZ] credito_mock: crédito %s confirmado via API (%d obrigação(ões), processo %s)',
                    CREDITO_MOCK, len(obrigacoes_pos), id_processo,
                )
                return True
        except Exception:
            pass

        logger.info('[FLUXO_PZ] credito_mock: crédito %s registrado (processo %s)', CREDITO_MOCK, id_processo)
        return True
    except Exception as e:
        logger.error('[FLUXO_PZ] credito_mock: erro no registro: %s', e)
        return False
    finally:
        if aba_principal:
            forcar_fechamento_abas_extras(driver, aba_principal)


def registrar_credito_mock_p2b(driver: Any) -> bool:
    """Wrapper de ação P2B: extrai id_processo da URL atual e registra obrigação de pagar R$ 0,01."""
    id_processo = None
    try:
        from Fix.core import extrair_id_processo
        id_processo = extrair_id_processo(driver)
    except Exception:
        pass
    if not id_processo:
        m = re.search(r'/processo/(\d+)', str(getattr(driver, 'current_url', '') or ''))
        if m:
            id_processo = m.group(1)
    if not id_processo:
        logger.warning('[FLUXO_PZ] credito_mock_p2b: id_processo não detectado na URL')
        return False
    return registrar_credito_mock_0_01(driver, str(id_processo))


def inicar_exec(driver, texto_normalizado: Optional[str] = None):
    """Helper: cria duas GIGS padrão, decide a rota por API e executa o wrapper."""
    m = _lazy_import()
    criar_gigs = m.get('criar_gigs')
    ato_pesquisas = m.get('ato_pesquisas')
    ato_pesqliq = m.get('ato_pesqliq')
    resultado = (False, False)

    if texto_normalizado:
        logger.debug('[FLUXO_PZ] inicar_exec texto_normalizado comprimento=%d', len(texto_normalizado))

    # 1000925-51 (28/10): a 2a GIGS (xs sigilo) saiu sem prazo e o fluxo seguiu
    # para a minuta com DOM instavel — modelo nao entrou, sigilo e "Intimar?"
    _SEL_TEXTAREA_GIGS = 'textarea[formcontrolname="observacao"]'

    def _fechar_formulario_gigs(rotulo: str) -> bool:
        """Garante que o formulario de atividade e snackbar fecharam antes da proxima GIGS."""
        fechou = False
        try:
            try:
                btn_x = espera.elemento(driver, 'simple-snack-bar button, snack-bar-container button', teto=0.5)
                if btn_x:
                    btn_x.click()
                espera.ate_sumir(driver, 'simple-snack-bar, snack-bar-container', teto=2)
            except Exception:
                pass
            fechou = bool(espera.ate_sumir(driver, _SEL_TEXTAREA_GIGS, teto=6))
            if not fechou:
                fechou = bool(espera.ate_sumir(driver, _SEL_TEXTAREA_GIGS, teto=3))
        except Exception as e:
            logger.warning('[FLUXO_PZ] inicar_exec: erro ao aguardar fechamento do formulario (%s): %s', rotulo, e)
        if not fechou:
            logger.error('[FLUXO_PZ] inicar_exec: formulario de atividade NAO fechou apos %s — proxima GIGS pode gravar no formulario reaproveitado', rotulo)
        return fechou

    id_processo = None
    client = None
    rota = None
    tem_pjdp = False
    nome_pjdp = None
    ok_argos = False
    ok_sigilo = False
    gigs_via_paralelo = False

    try:
        from Fix.core import extrair_id_processo
        id_processo = extrair_id_processo(driver)
        if id_processo:
            client = cliente_para(driver)
    except Exception as e:
        logger.warning('[FLUXO_PZ] inicar_exec: extração id_processo/client falhou (%s)', e)

    # Via paralela 100% API (pool de workers HTTP thread-safe via api/paralelo.py):
    # executa simultaneamente GIGS Argos + GIGS xs sigilo + roteamento + checagem PJDP.
    if id_processo and criar_gigs:
        try:
            from pje_api.paralelo import executar_tarefas_paralelas_api
            from atos.api_fluxos import api_fluxos_habilitada

            if api_fluxos_habilitada():
                d1, r1, o1 = parse_gigs_param('1/Ana Lucia/Argos')
                d2, r2, o2 = parse_gigs_param('1//xs sigilo')
                oj_proc = client.resolver_id_oj_processo(id_processo) if client is not None else None

                res_par = executar_tarefas_paralelas_api(
                    client or driver,
                    {
                        'argos': lambda c: c.criar_atividade_gigs_api(
                            id_processo, o1 or '',
                            dias=int(d1) if d1 is not None and str(d1).strip() != '' else None,
                            id_oj=oj_proc, responsavel=r1,
                        ),
                        'sigilo': lambda c: c.criar_atividade_gigs_api(
                            id_processo, o2 or '',
                            dias=int(d2) if d2 is not None and str(d2).strip() != '' else None,
                            id_oj=oj_proc, responsavel=r2,
                        ),
                        'rota': lambda c: decidir_rota_iniciar_exec(c, id_processo),
                        'pjdp': lambda c: _polo_passivo_tem_pjdp(c, id_processo),
                    },
                    max_workers=4,
                )
                res_a = res_par.get('argos')
                res_s = res_par.get('sigilo')
                rota = res_par.get('rota')
                tem_pjdp, nome_pjdp = res_par.get('pjdp') or (False, None)
                ok_argos = bool(res_a and res_a.get('ok'))
                ok_sigilo = bool(res_s and res_s.get('ok'))
                gigs_via_paralelo = True
                logger.info(
                    '[FLUXO_PZ] inicar_exec [API-PARALELO]: argos=%s sigilo=%s rota=%s pjdp=%s (id=%s)',
                    ok_argos, ok_sigilo, rota, tem_pjdp, id_processo,
                )
        except Exception as e_par:
            logger.warning('[FLUXO_PZ] inicar_exec [API-PARALELO] fallback sequencial (%s)', e_par)

    if criar_gigs and not ok_argos:
        try:
            d, r, o = parse_gigs_param('1/Ana Lucia/Argos')
            ok_argos = criar_gigs(driver, d, r, o)
            if ok_argos:
                logger.info('[FLUXO_PZ] inicar_exec: GIGS Argos criada (%s/%s/%s)', d, r, o)
            else:
                logger.error('[FLUXO_PZ] inicar_exec: criar_gigs Argos retornou False (%s/%s/%s)', d, r, o)
            if not gigs_via_paralelo:
                _fechar_formulario_gigs('GIGS Argos')
        except Exception as e:
            logger.error('[FLUXO_PZ] inicar_exec: falha ao criar GIGS Argos: %s', e)
            _fechar_formulario_gigs('erro em GIGS Argos')

    if criar_gigs and not ok_sigilo:
        try:
            d2, r2, o2 = parse_gigs_param('1//xs sigilo')
            ok_sigilo = criar_gigs(driver, d2, r2, o2)
            if not ok_sigilo:
                logger.warning('[FLUXO_PZ] inicar_exec: 1ª tentativa GIGS xs sigilo retornou False — limpando e retentando')
                _fechar_formulario_gigs('retry GIGS xs sigilo')
                ok_sigilo = criar_gigs(driver, d2, r2, o2)
            if ok_sigilo:
                logger.info('[FLUXO_PZ] inicar_exec: GIGS xs sigilo criada (%s/%s/%s)', d2, r2, o2)
            else:
                logger.error('[FLUXO_PZ] inicar_exec: criar_gigs xs sigilo retornou False apos retry (%s/%s/%s)', d2, r2, o2)
            if not gigs_via_paralelo:
                _fechar_formulario_gigs('GIGS xs sigilo')
        except Exception as e:
            logger.error('[FLUXO_PZ] inicar_exec: falha ao criar GIGS xs sigilo: %s', e)
            _fechar_formulario_gigs('erro em GIGS xs sigilo')

    if rota is None and id_processo and client is not None:
        try:
            rota = decidir_rota_iniciar_exec(client, id_processo)
            logger.info('[FLUXO_PZ] inicar_exec: rota por API=%s (id_processo=%s)', rota, id_processo)
        except Exception as e:
            logger.warning('[FLUXO_PZ] inicar_exec: roteamento por API indisponivel (%s)', e)

    if criar_gigs and id_processo and client is not None:
        if not gigs_via_paralelo:
            tem_pjdp, nome_pjdp = _polo_passivo_tem_pjdp(client, id_processo)
        if tem_pjdp:
            try:
                ok_pjdp = criar_gigs(driver, observacao=GIGS_OBS_PJDP_PASSIVO)
                if ok_pjdp:
                    logger.info(
                        '[FLUXO_PZ] inicar_exec: GIGS PJDP criada (%s | parte=%s)',
                        GIGS_OBS_PJDP_PASSIVO,
                        nome_pjdp,
                    )
                else:
                    logger.error(
                        '[FLUXO_PZ] inicar_exec: criar_gigs PJDP retornou False (%s | parte=%s)',
                        GIGS_OBS_PJDP_PASSIVO,
                        nome_pjdp,
                    )
                if not gigs_via_paralelo:
                    _fechar_formulario_gigs('GIGS PJDP')
            except Exception as e:
                logger.error('[FLUXO_PZ] inicar_exec: falha ao criar GIGS PJDP: %s', e)
                _fechar_formulario_gigs('erro em GIGS PJDP')

    # 3) Argos Poupa Convênios (Art. 131 CNC) + juntada poupa — após GIGS, antes do ato_*
    res_poupa: Dict[str, Any] = {}
    if id_processo and client is not None:
        try:
            from fluxos.prazo.argos_poupa import executar_argos_poupa_p2b

            res_poupa = executar_argos_poupa_p2b(
                driver,
                client=client,
                id_processo=str(id_processo),
                texto_normalizado=texto_normalizado,
            )
            logger.info(
                '[FLUXO_PZ] inicar_exec: argos_poupa concluido (ok=%s | elegiveis=%d | pdfs=%d | excluidos=%s)',
                res_poupa.get('ok'),
                len(res_poupa.get('elegiveis') or []),
                len(res_poupa.get('arquivos_gerados') or []),
                ','.join(res_poupa.get('convenios_excluidos') or []) or 'nenhum',
            )
        except Exception as e:
            logger.error('[FLUXO_PZ] inicar_exec: falha em argos_poupa (seguindo para juntada/ato_*): %s', e)

    arquivos_poupa = res_poupa.get('arquivos_gerados') or []

    def _extrair_caminho_poupa(item: Any) -> Optional[str]:
        if isinstance(item, dict):
            val = item.get('caminho') or item.get('path') or item.get('arquivo')
            return str(val) if isinstance(val, (str, Path)) and str(val).strip() else None
        if isinstance(item, (str, Path)) and str(item).strip():
            return str(item)
        return None

    caminhos_poupa = [c for c in (_extrair_caminho_poupa(a) for a in arquivos_poupa) if c]
    poupa_wrapper = m.get('poupa') if caminhos_poupa else (m.get('poupb') or m.get('poupa'))
    if not caminhos_poupa:
        logger.info('[FLUXO_PZ] inicar_exec: sem PDFs poupa -> usando anex_poupb (sem pesquisas aproveitaveis)')
    if poupa_wrapper:
        try:
            ok_poupa = poupa_wrapper(driver)
            logger.info('[FLUXO_PZ] inicar_exec: juntada poupa concluida (ok=%s)', ok_poupa)
            # Falha na assinatura (ok_poupa False) NAO impede anexar/salvar a juntada.
            if id_processo and client is not None and caminhos_poupa:
                if not ok_poupa:
                    logger.warning('[FLUXO_PZ] inicar_exec: juntada poupa sem confirmacao de assinatura — salvando anexos mesmo assim')
                from fluxos.prazo.argos_poupa import anexar_pdfs_poupa_na_minuta

                res_up = anexar_pdfs_poupa_na_minuta(
                    driver,
                    client=client,
                    id_processo=str(id_processo),
                    arquivos_pdf=caminhos_poupa,
                )
                logger.info(
                    '[FLUXO_PZ] inicar_exec: upload PDFs poupa concluido (ok=%s | atualizados=%d/%d | sigilosos=%d | salvo=%s)',
                    res_up.get('ok'),
                    res_up.get('atualizados', 0),
                    res_up.get('total_arquivos', 0),
                    res_up.get('sigilosos', 0),
                    res_up.get('salvo'),
                )
        except Exception as e:
            logger.error('[FLUXO_PZ] inicar_exec: falha na juntada poupa (seguindo para ato_*): %s', e)

    if rota is None:
        mov_ok = False
        try:
            mov_ok = _abrir_tarefa_e_tentar_iniciar_execucao(driver, timeout=10)
            if mov_ok:
                logger.info('[FLUXO_PZ] inicar_exec: Iniciar execução clicado com sucesso (fallback)')
            else:
                logger.info('[FLUXO_PZ] inicar_exec: Iniciar execução não disponível, roteando por fase (fallback)')
        except Exception as e:
            logger.info('[FLUXO_PZ] inicar_exec: checagem direta de Iniciar execução falhou (%s)', e)

        if mov_ok:
            rota = 'pesquisas'
        else:
            fase_lower = ''
            try:
                fase_lower = (obter_fase_processual(driver) or '').lower()
            except Exception:
                pass
            rota = 'pesqliq' if ('liquid' in fase_lower or 'homolog' in fase_lower) else 'pesquisas'

    if rota == 'pesqliq':
        _abrir_tarefa(driver)
        if ato_pesqliq:
            resultado = ato_pesqliq(driver, sigilo=True, atribuir_visibilidade_autor=True)

        if not id_processo:
            try:
                from Fix.core import extrair_id_processo
                id_processo = extrair_id_processo(driver)
            except Exception:
                pass

        if id_processo:
            logger.info('[FLUXO_PZ] inicar_exec: registrando credito mock 0,01 apos pesqliq (processo %s)', id_processo)
            try:
                registrar_credito_mock_0_01(driver, id_processo)
            except Exception as e:
                logger.error('[FLUXO_PZ] inicar_exec: falha ao registrar credito mock apos pesqliq: %s', e)

        return resultado

    if rota == 'mock_pesquisas' and id_processo:
        if criar_gigs:
            try:
                criar_gigs(driver, observacao=GIGS_OBS_REGISTRAR_OBRIGACAO)
            except Exception as e:
                logger.error('[FLUXO_PZ] inicar_exec: falha ao criar GIGS "%s": %s',
                             GIGS_OBS_REGISTRAR_OBRIGACAO, e)
        mock_ok = registrar_credito_mock_0_01(driver, id_processo)
        if not mock_ok:
            logger.warning('[FLUXO_PZ] inicar_exec: registro de obrigacao (credito_mock) falhou (processo %s)', id_processo)

    iniciou_exec = False
    try:
        if rota in ('executar_pesquisas', 'mock_pesquisas'):
            iniciou_exec = bool(_abrir_tarefa_e_tentar_iniciar_execucao(driver, timeout=10))
            if not iniciou_exec:
                logger.info('[FLUXO_PZ] inicar_exec: botão "Iniciar execução" indisponível (fase permaneceu em Liquidação) — desviando para ato_pesqliq')
        else:
            _abrir_tarefa(driver)
    except Exception as e:
        logger.info('[FLUXO_PZ] inicar_exec: abertura de tarefa falhou (%s) — seguindo para o ato', e)

    if rota in ('executar_pesquisas', 'mock_pesquisas') and not iniciou_exec:
        _abrir_tarefa(driver)
        try:
            if ato_pesqliq:
                resultado = ato_pesqliq(driver, sigilo=True, atribuir_visibilidade_autor=True)
        except Exception as e:
            logger.error('[FLUXO_PZ] inicar_exec: erro ao executar ato_pesqliq (fallback liquidacao): %s', e)
        return resultado

    try:
        if ato_pesquisas:
            resultado = ato_pesquisas(driver, sigilo=True)
    except Exception as e:
        logger.error('[FLUXO_PZ] inicar_exec: erro ao executar ato_pesquisas: %s', e)

    try:
        sucesso, sigilo_ativado = resultado if isinstance(resultado, tuple) else (bool(resultado), False)
    except Exception:
        sucesso, sigilo_ativado = (False, False)

    # aqui para evitar duplicação.

    return resultado


def _texto_indica_arquivo(valor: Any) -> bool:
    """True se texto de fase/tarefa indica processo arquivado (Arquivo / Arquivado / Arquivados / Desarquivar)."""
    if not valor:
        return False
    norm = normalizar_texto(str(valor))
    return (
        'arquiv' in norm
        or 'desarquiv' in norm
    )


def _item_gigs_arquivado(item: Any) -> Tuple[bool, str]:
    """Detecta processo arquivado diretamente no payload GIGS (sem abrir o processo)."""
    if not isinstance(item, dict):
        return False, ''
    proc = item.get('processo') if isinstance(item.get('processo'), dict) else {}
    for campo, origem in (
        (proc.get('faseProcessual'), 'faseProcessual'),
        (proc.get('labelFaseProcessual'), 'labelFaseProcessual'),
        (proc.get('nomeTarefa'), 'nomeTarefa'),
        (item.get('faseProcessual'), 'item.faseProcessual'),
        (item.get('labelFaseProcessual'), 'item.labelFaseProcessual'),
        (item.get('nomeTarefa'), 'item.nomeTarefa'),
    ):
        if _texto_indica_arquivo(campo):
            return True, f'{origem}={campo!r}'
    for id_t in (proc.get('idTarefa'), item.get('idTarefa')):
        try:
            if id_t is not None and int(id_t) == 499:
                return True, 'idTarefa=499 (Arquivo)'
        except (TypeError, ValueError):
            pass
    return False, ''


def processo_esta_arquivado_p2b(driver: Any, id_processo: Optional[str] = None) -> Tuple[bool, str]:
    """Verifica via API (processo + tarefa mais recente) e fallback DOM se o processo está em Arquivo/Arquivados."""
    try:
        if not id_processo:
            m = re.search(r'/processo/(\d+)', str(getattr(driver, 'current_url', '') or ''))
            if m:
                id_processo = m.group(1)
    except Exception:
        id_processo = None

    # 1) API REST do PJe (mais confiável: faseProcessual, labelFaseProcessual e tarefas?maisRecente=true)
    if id_processo:
        try:
            client = _criar_api_client(driver)
            dados = client.processo_por_id(id_processo) or {}
            if isinstance(dados, dict):
                for campo, nome in (
                    (dados.get('faseProcessual'), 'faseProcessual'),
                    (dados.get('labelFaseProcessual'), 'labelFaseProcessual'),
                    (dados.get('nomeTarefa'), 'nomeTarefa'),
                ):
                    if _texto_indica_arquivo(campo):
                        return True, f'API {nome}={campo!r}'
                if dados.get('arquivado') is True:
                    return True, 'API arquivado=True'
            resp_t = client.gateway_get(
                f'/pje-comum-api/api/processos/id/{id_processo}/tarefas',
                params={'maisRecente': 'true'},
                timeout=15,
            )
            if isinstance(resp_t, dict) and resp_t.get('ok'):
                t_data = resp_t.get('data')
                t0 = t_data[0] if isinstance(t_data, list) and t_data else (t_data if isinstance(t_data, dict) else {})
                if isinstance(t0, dict):
                    try:
                        if t0.get('idTarefa') is not None and int(t0.get('idTarefa')) == 499:
                            return True, f"API idTarefa=499 ({t0.get('nomeTarefa') or 'Arquivo'})"
                    except (TypeError, ValueError):
                        pass
                    if _texto_indica_arquivo(t0.get('nomeTarefa')):
                        return True, f"API tarefa={t0.get('nomeTarefa')!r}"
                    if _texto_indica_arquivo(t0.get('nomeRecurso')):
                        return True, f"API recurso={t0.get('nomeRecurso')!r}"
        except Exception as e:
            logger.debug('[FLUXO_PZ] Checagem API de arquivo falhou (fallback DOM): %s', e)

    # 2) Fallback DOM (/detalhe cabeçalho + botão de tarefa)
    try:
        if hasattr(driver, 'page') and driver.page:
            dom_info = driver.page.evaluate(
                """() => {
                    const cab = (document.querySelector('pje-cabecalho-processo') || {}).innerText || '';
                    const btn = (document.querySelector('.texto-tarefa-processo, button[aria-label*="tarefa" i]') || {}).innerText || '';
                    return { cab, btn };
                }"""
            ) or {}
            cab_norm = normalizar_texto(dom_info.get('cab') or '')
            btn_norm = normalizar_texto(dom_info.get('btn') or '')
            if 'fase: arquiv' in cab_norm or 'fase arquiv' in cab_norm:
                return True, 'DOM cabecalho Fase: Arquivado'
            if _texto_indica_arquivo(btn_norm):
                return True, f"DOM tarefa={dom_info.get('btn', '').strip()!r}"
    except Exception:
        pass

    return False, ''


def fluxo_pz(driver: Any) -> None:
    """Processa prazos detalhados em processos abertos."""
    eh_arq, motivo_arq = processo_esta_arquivado_p2b(driver)
    if eh_arq:
        logger.info('[FLUXO_PZ] Processo já em fase/tarefa de arquivo (%s) — não executando nada.', motivo_arq)
        try:
            _fechar_aba_processo(driver)
        except Exception:
            pass
        return True

    resultado = extrair_documento_relevante(driver)
    if not resultado or not resultado.get('sucesso'):
        if (resultado or {}).get('sessao_expirada'):
            raise SessaoExpiradaError('API retornou 401 — sessao expirada')

        if (resultado or {}).get('decisao_recente'):
            tarefa_atual = None
            try:
                from atos.movimentos_fluxo import _tarefa_atual_via_api
                tarefa_atual = _tarefa_atual_via_api(driver)
            except Exception:
                pass
            if tarefa_atual and 'sobrestamento' in tarefa_atual.lower():
                logger.info(f'[FLUXO_PZ] Decisão recente (< 5 dias) mas tarefa atual é "{tarefa_atual}" — nada a fazer.')
                try:
                    _fechar_aba_processo(driver)
                except Exception:
                    pass
                return True
            logger.info('[FLUXO_PZ] Decisão recente (< 5 dias), executando mov_int Aguardando Prazo e pulando.')
            mov_ok = False
            try:
                from atos.movimentos_fluxo import movimentar_inteligente
                mov_ok = movimentar_inteligente(driver, 'Aguardando Prazo')
            except Exception as e:
                logger.error(f'[FLUXO_PZ] Erro ao mover processo para Aguardando Prazo (decisão recente): {e}')

            try:
                _fechar_aba_processo(driver)
            except Exception:
                pass

            return bool(mov_ok)

        logger.info('[FLUXO_PZ] Nenhum documento relevante extraído: %s', (resultado or {}).get('erro'))
        try:
            _fechar_aba_processo(driver)
        except Exception:
            pass
        return False

    texto = resultado.get('conteudo') or ''

    try:
        from Fix.extracao import _extrair_formatar_texto
        texto_formatado = _extrair_formatar_texto(texto)
    except Exception:
        texto_formatado = texto

    texto_normalizado = normalizar_texto(texto_formatado)
    try:
        resultado_regras = _processar_regras_gerais(
            driver, texto_normalizado, 0, contexto_documento=resultado
        )

        if resultado_regras is False:
            logger.warning('[FLUXO_PZ] Regra casou mas ação falhou (retornou False)')
            try:
                _fechar_aba_processo(driver)
            except Exception:
                pass
            return False
    except Exception as e:
        logger.error('[FLUXO_PZ] Erro ao processar regras: %s', e)
        try:
            _fechar_aba_processo(driver)
        except Exception:
            pass
        return False

    try:
        _fechar_aba_processo(driver)
    except Exception:
        pass

    return True


def _criar_api_client(driver):
    """Cria PjeApiClient a partir do driver (import direto de Fix.variaveis)."""
    from Fix.variaveis import PjeApiClient, session_from_driver
    sess, trt_host = session_from_driver(driver)
    return PjeApiClient(sess, trt_host, grau=1)


def _buscar_relatorio_atividades(client, tamanho_pagina: int) -> List[dict]:
    params_base = {
        'filtrarAtividadesSemPrazo': 'false',
        'filtrarAtividadesSemPrazoConcluidas': 'false',
        'ordenacaoCrescente': 'true',
        'filtrarPorDestinatario': 'false',
        'filtrarPorLocalizacao': 'false',
    }

    itens_total: List[dict] = []
    pagina = 1
    limite_paginas = 200

    for _ in range(limite_paginas):
        params = dict(params_base)
        params['pagina'] = pagina
        params['tamanhoPagina'] = tamanho_pagina

        resposta = client.gateway_get('/pje-gigs-api/api/relatorioatividades/', params=params, timeout=20)
        if not resposta.get('ok'):
            erro = (resposta.get('error') or {}).get('message') or 'sem_resposta'
            raise RuntimeError(f"Fluxo API XS1 falhou: {erro}")

        payload = resposta.get('data')
        if isinstance(payload, dict):
            itens = payload.get('resultado') or payload.get('dados') or []
            qtd_paginas = payload.get('qtdPaginas') or payload.get('totalPaginas') or payload.get('totalPages')
            if not isinstance(itens, list):
                itens = []
        elif isinstance(payload, list):
            itens = payload
            qtd_paginas = None
        else:
            itens = []
            qtd_paginas = None

        itens_total.extend(itens)

        if isinstance(qtd_paginas, int):
            if pagina >= qtd_paginas:
                return itens_total
        elif len(itens) < tamanho_pagina:
            return itens_total

        pagina += 1

    raise RuntimeError(f"Fluxo API XS1 falhou: limite de paginas atingido ({limite_paginas})")


def testar_gigs_xs1(driver, tamanho_pagina: int = 100) -> List[dict]:
    """Retorna atividades XS1 via API Core (gateway + paginacao compartilhada)."""
    client = _criar_api_client(driver)
    all_items = _buscar_relatorio_atividades(client, tamanho_pagina=tamanho_pagina)

    xs1 = []
    for item in all_items:
        tipo_obj = item.get('tipoAtividade') or {}
        tipo = tipo_obj.get('descricao') or tipo_obj.get('nome') or ''
        observacao = str(item.get('observacao') or '')
        texto = f"{tipo} {observacao}".lower()
        if 'xs1' in texto:
            xs1.append(item)

    return xs1


def testar_gigs_sem_prazo(driver, tamanho_pagina: int = 100) -> List[dict]:
    """Compatibilidade: wrapper para testar_gigs_xs1."""
    return testar_gigs_xs1(driver, tamanho_pagina=tamanho_pagina)


def processar_gigs_sem_prazo_p2b(driver, tamanho_pagina: int = 100, max_processos: int = 0,
                                 atividades: Optional[List[dict]] = None):
    """Executa o fluxo P2B usando API GIGS sem prazo ('XS1') sobre Fix/motor_fluxo."""
    from Fix.motor_fluxo import FluxoSpec, executar_fluxo_lote, extrair_id_numero
    from utilitarios_processamento import resultado_falha, resultado_ok

    progresso = carregar_progresso_p2b()
    if atividades is None:
        atividades = testar_gigs_xs1(driver, tamanho_pagina=tamanho_pagina)
    total_encontrado = len(atividades)
    if total_encontrado == 0:
        logger.info('[PRAZO_API] Nenhuma atividade XS1 encontrada')
        return {'sucesso': True, 'total': 0, 'processados': 0}

    logger.info('[PRAZO_API] GIGS XS1 encontrados: %d', total_encontrado)
    itens = []
    pulados_arquivo = 0
    for idx, item in enumerate(atividades, start=1):
        if max_processos and idx > max_processos:
            break
        id_processo, numero = extrair_id_numero(item)
        if not id_processo:
            logger.warning('[PRAZO_API] Item %d sem id_processo, pulando (numero=%s)', idx, numero)
            continue
        eh_arq, motivo_arq = _item_gigs_arquivado(item)
        if eh_arq:
            pulados_arquivo += 1
            chave_arq = numero or str(id_processo)
            logger.info(
                '[PRAZO_API] Processo %s já arquivado (%s) — pulando sem executar nada',
                chave_arq, motivo_arq,
            )
            marcar_processo_executado_p2b(chave_arq, progresso)
            continue
        itens.append({'id': id_processo, 'numero': numero, 'chave': numero or str(id_processo)})

    if pulados_arquivo:
        logger.info('[PRAZO_API] %d processo(s) arquivado(s) ignorado(s) antes de abrir', pulados_arquivo)
    if not itens:
        logger.info('[PRAZO_API] Nenhum processo elegível restante após filtrar arquivados')
        return {'sucesso': True, 'total': total_encontrado, 'processados': 0, 'falhas': 0}

    logger.info('[PRAZO_API] Processos a serem executados: %s', [p.get('numero') for p in itens])

    def _executar(drv, item):
        try:
            return resultado_ok() if fluxo_pz(drv) else resultado_falha('fluxo_pz_nao_executou')
        except SessaoExpiradaError as e:
            logger.warning('[PRAZO_API] Sessao expirada (401) em %s: %s', item.get('numero'), e)
            return resultado_falha('sessao_expirada_401', critical=True)

    def _persistir(item, result):
        chave = item.get('chave') or item.get('numero') or str(item.get('id', ''))
        if result.get('ok'):
            if chave:
                marcar_processo_executado_p2b(chave, progresso)
                logger.info('[PRAZO_API] Processo %s processado com sucesso (fluxo_pz)', item.get('numero'))
        else:
            logger.warning(
                '[PRAZO_API] Processo %s NAO concluido (%s) — sera retentado na proxima execucao',
                item.get('numero'), result.get('erro') or 'motivo desconhecido',
            )

    spec = FluxoSpec(
        nome='p2b',
        tag_log='[PRAZO_API]',
        executar=_executar,
        should_skip=lambda it: bool(it.get('chave')) and processo_ja_executado_p2b(it['chave'], progresso),
        persist_result=_persistir,
        seletor_pronto='pje-cabecalho-processo,pje-timeline',
        seletor_pos_load='#botao-menu, i.fa-bars',
        usar_garantir_carregamento=True,
        fechar_abas_ao_final=False,
        on_critical_exception=lambda exc: isinstance(exc, SessaoExpiradaError),
    )
    res = executar_fluxo_lote(driver, itens, spec)
    return {
        'sucesso': res['sucesso'],
        'total': total_encontrado,
        'processados': res['processados'],
        'falhas': res['falhas'],
        'critical_stop': res['critical_stop'],
        'critical_reason': res['critical_reason'],
    }


if __name__ == "__main__":
    logger.info('fluxos.prazo.p2b_gateway: funcoes disponiveis: fluxo_pz, processar_gigs_sem_prazo_p2b, testar_gigs_sem_prazo')

    try:
        from fluxos.prazo.p2b_core import normalizar_texto, gerar_regex_geral

        teste = "TESTE ÁCÊNTÖS"
        resultado = normalizar_texto(teste)
        logger.info('normalizar_texto OK: "%s" -> "%s"', teste, resultado)

    except ImportError as e:
        logger.error("Erro de importacao: %s", e)
