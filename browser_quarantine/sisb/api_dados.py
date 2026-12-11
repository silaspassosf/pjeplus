# -*- coding: utf-8 -*-
"""SISB/api_dados.py — Extração de dados (contas/agências, endereços e e-mails)
de ordens de Requisição de Informações do SISBAJUD 100% via API.

Fluxo acionado no bucket `sisb` do PEC pela observação `inff <protocolo>` (ou `inffo`):
  1. GET /v1/ordem?protocolo=<protocolo>&... -> codOrdemJudicial
  2. GET /v1/ordem/judicial/{codOrdemJudicial} -> cabeçalho (processo, protocolo, juízo)
  3. GET /v1/ordem/{codOrdemJudicial}/pessoas-pesquisadas-com-resposta (fallback reus-com-resposta)
  4. PUT /v1/ordem/{codOrdemJudicial}/lida/true
  5. Normaliza, deduplica (regex + similaridade mantendo versão mais completa) e gera HTML
  6. Salva no clipboard e executa `anex_dados` no PJe.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlencode

from browser_quarantine.sisb.api_series import URL_API_BASE, _get_json_api, _resolver_token

logger = logging.getLogger(__name__)

_TIPOS_LOGRADOURO = {
    'R': 'RUA', 'RUA': 'RUA',
    'AV': 'AVENIDA', 'AVE': 'AVENIDA', 'AVN': 'AVENIDA', 'AVENIDA': 'AVENIDA',
    'AL': 'ALAMEDA', 'ALAMEDA': 'ALAMEDA',
    'PC': 'PRACA', 'PCA': 'PRACA', 'PRACA': 'PRACA',
    'LG': 'LARGO', 'LARGO': 'LARGO',
    'EST': 'ESTRADA', 'ESTR': 'ESTRADA', 'ESTRADA': 'ESTRADA',
    'ROD': 'RODOVIA', 'RODOVIA': 'RODOVIA',
    'TV': 'TRAVESSA', 'TRV': 'TRAVESSA', 'TRAVESSA': 'TRAVESSA',
    'PQ': 'PARQUE', 'PRQ': 'PARQUE', 'PARQUE': 'PARQUE',
    'VL': 'VILA', 'VILA': 'VILA',
    'JD': 'JARDIM', 'JDM': 'JARDIM', 'JARDIM': 'JARDIM',
    'COND': 'CONDOMINIO', 'CONDOMINIO': 'CONDOMINIO',
    'LOT': 'LOTEAMENTO', 'LOTEAMENTO': 'LOTEAMENTO',
    'CHAC': 'CHACARA', 'CHACARA': 'CHACARA',
    'VD': 'VIADUTO', 'VIADUTO': 'VIADUTO',
    'PAS': 'PASSAGEM', 'PASSAGEM': 'PASSAGEM',
}

_TITULOS_AUTORIDADE = {
    'DEP': 'DEPUTADO', 'DEPUT': 'DEPUTADO',
    'DR': 'DOUTOR', 'DOUT': 'DOUTOR', 'DRA': 'DOUTORA',
    'PROF': 'PROFESSOR', 'PROFA': 'PROFESSORA',
    'ENG': 'ENGENHEIRO', 'ARQ': 'ARQUITETO',
    'CEL': 'CORONEL', 'COR': 'CORONEL',
    'CAP': 'CAPITAO', 'GEN': 'GENERAL', 'MAJ': 'MAJOR', 'TEN': 'TENENTE', 'SGT': 'SARGENTO',
    'BRIG': 'BRIGADEIRO', 'MAL': 'MARECHAL', 'ALM': 'ALMIRANTE',
    'PRES': 'PRESIDENTE', 'GOV': 'GOVERNADOR', 'VER': 'VEREADOR',
    'SEN': 'SENADOR', 'MIN': 'MINISTRO', 'DES': 'DESEMBARGADOR', 'COM': 'COMENDADOR',
    'STA': 'SANTA', 'STO': 'SANTO', 'SR': 'SENHOR', 'SRA': 'SENHORA',
}

_EMAIL_RE = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
_ESTILO_CORPO = (
    'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;'
    'text-align:justify !important;text-indent:4.5cm;font-family:Arial,sans-serif;"'
)
_ESTILO_RECUO = (
    'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:4.5cm !important;'
    'text-align:justify !important;font-family:Arial,sans-serif;"'
)


def _normalizar(texto: str) -> str:
    s = unicodedata.normalize('NFKD', str(texto or ''))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', s.upper()).strip()


def _formatar_cpf_cnpj(doc: str) -> str:
    d = re.sub(r'\D', '', str(doc or ''))
    if len(d) == 11:
        return f'{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}'
    if len(d) == 14:
        return f'{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}'
    return str(doc or '').strip()


def _extrair_cep(texto: str) -> str | None:
    b = _normalizar(texto)
    m = re.search(r'\b(\d{5})-?(\d{3})\b', b)
    if m:
        return m.group(1) + m.group(2)
    m = re.search(r'\b(\d{8})\b', b)
    if m:
        return m.group(1)
    m = re.search(r'\bCEP[:\s]*(\d{7})\b', b)
    if m:
        return '0' + m.group(1)
    return None


def _extrair_numero_endereco(texto: str) -> str:
    b = _normalizar(texto)
    b = re.sub(r'\b\d{5}-?\d{3}\b|\b\d{8}\b', '', b)
    # Remove complementos numéricos antes de capturar o número principal
    b = re.sub(r'\b(?:APTO?|APARTAMENTO|BLOCO|BL|SALA|SL|CONJ|CONJUNTO|LOJA|LJ|ANDAR|CASA|CS|LOTE|LT|QD|QUADRA|TORRE)\s*[:º°.-]?\s*\d+\w*\b', '', b)
    nums = re.findall(r'\b(\d{1,5})\b', b)
    for n in nums:
        if n.lstrip('0'):
            return n.lstrip('0')
    return '0'


def _normalizar_endereco_chave(texto: str) -> str:
    b = _normalizar(texto)
    b = re.sub(r'[,;:/|()\-]+', ' ', b)
    b = re.sub(r'\b\d{5}-?\d{3}\b|\b\d{8}\b|\b\d{7}\b', '', b)
    b = re.sub(r'\b(?:APTO?|APARTAMENTO|CASA|CS|LOJA|LJ|SALA|SL|CONJ|CONJUNTO|BLOCO|BL|EDIF|EDIFICIO|TORRE|LOTE|LT|QD|QUADRA)\s*\d*\w*\b', '', b)
    b = re.sub(r'\b\d+\w*\s+(?:ANDAR|FUNDOS|FRENTE|LADO|SUBSOLO|TERREO)\b', '', b)
    b = re.sub(r'\b\d{1,5}\b', '', b)
    b = re.sub(r'\b(?:BAIRRO|CENTRO|SAO PAULO|SP|BRASIL|CEP|S/N|SN|SEM NUMERO|NRO|NUM|NUMERO)\b', '', b)
    palavras = []
    for p in b.split():
        p = _TITULOS_AUTORIDADE.get(p, p)
        p = _TIPOS_LOGRADOURO.get(p, p)
        if p in ('DA', 'DE', 'DO', 'DAS', 'DOS', 'EM', 'COM', 'PARA', 'E', 'A', 'O'):
            continue
        palavras.append(p)
    return ' '.join(palavras).strip()


def _endereco_valido(texto: str) -> bool:
    b = _normalizar(texto)
    if not b or b == '-':
        return False
    sem_zeros = re.sub(r'\b0+\b', '', b).replace(' ', '')
    letras = re.sub(r'[\d\s\-,\./:;]', '', b)
    return bool(sem_zeros) and len(letras) >= 3


def _similaridade_endereco(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    # Se um está contido no outro (ex.: faltou bairro no curto), alta similaridade
    if len(a) >= 10 and len(b) >= 10 and (a in b or b in a):
        return 0.92
    return SequenceMatcher(None, a, b).ratio()


def _deduplicar_enderecos(lista_bruta: list[str]) -> list[str]:
    """Deduplica endereços por CEP + logradouro normalizado + número + similaridade (>= 0.82),
    mantendo sempre a versão mais completa (com CEP e maior riqueza de texto).
    """
    registros: list[dict] = []
    for raw in lista_bruta:
        txt = re.sub(r'\s+', ' ', str(raw or '')).strip(' ,;-')
        if not _endereco_valido(txt):
            continue
        cep = _extrair_cep(txt) or ''
        num = _extrair_numero_endereco(txt)
        logr = _normalizar_endereco_chave(txt)
        if not logr:
            continue
        sem_cep = f'{logr}|{num}' if num != '0' else logr
        chave = f'{cep}|{sem_cep}' if cep else sem_cep
        score = (1000 if cep else 0) + len(txt)

        idx_match = None
        for idx, reg in enumerate(registros):
            if reg['chave'] == chave or (sem_cep and reg['sem_cep'] == sem_cep):
                idx_match = idx
                break
            # Mesmo número (ou ambos sem número) e logradouro muito similar
            mesmo_num = (reg['num'] == num) or (reg['num'] == '0' or num == '0')
            if mesmo_num and len(logr) >= 8 and len(reg['logr']) >= 8:
                if _similaridade_endereco(logr, reg['logr']) >= 0.82:
                    idx_match = idx
                    break

        if idx_match is None:
            registros.append({
                'texto': txt, 'chave': chave, 'sem_cep': sem_cep,
                'logr': logr, 'num': num, 'score': score,
            })
        elif score > registros[idx_match]['score']:
            # Substitui pela versão mais completa
            registros[idx_match].update({
                'texto': txt, 'chave': chave, 'sem_cep': sem_cep,
                'logr': logr, 'num': num, 'score': score,
            })

    return [r['texto'] for r in registros]


def _deduplicar_emails(lista_bruta: list[str]) -> list[str]:
    vistos: set[str] = set()
    saida: list[str] = []
    for raw in lista_bruta:
        s = re.sub(r'\s+', ' ', str(raw or '')).strip()
        s = re.sub(r'\s+([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})$', r'@\1', s)
        for m in _EMAIL_RE.findall(s):
            chave = m.lower()
            if chave not in vistos:
                vistos.add(chave)
                saida.append(m.lower())
    return saida


def _formatar_conta_bancaria(banco: str, texto_ag_conta: str) -> str:
    t = re.sub(r'\s+', ' ', str(texto_ag_conta or '')).strip()
    t = re.sub(r'\bAg\.?(?=\s|$|:)', 'Agência', t, flags=re.IGNORECASE)
    return f'{banco} - {t}' if banco else t


def extrair_protocolo_da_observacao(observacao: str) -> str | None:
    """Extrai o número de protocolo SISBAJUD (10-18 dígitos) da observação `inff <protocolo>`."""
    txt = str(observacao or '')
    m = re.search(r'\b(?:inffo|inff|info)\b[^\d]*(\d{10,18})', txt, flags=re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.search(r'\b(\d{12,18})\b', txt)
    return m2.group(1) if m2 else None


def buscar_ordem_por_protocolo_api(protocolo: str, token=None, http_get=None, log=True) -> dict | None:
    """Consulta GET /v1/ordem?protocolo=<protocolo>&... e retorna o item da ordem."""
    proto = re.sub(r'\D', '', str(protocolo or ''))
    if not proto:
        return None
    params = {
        'pageIndex': 0,
        'colunaAtiva': 'protocolo',
        'ordenacaoAsc': 'false',
        'codOrdemJudicial': '',
        'direcaoPaginacao': 1,
        'protocolo': proto,
        'codProcesso': '',
        'codVara': 'null',
        'tipoOrdemInicial': '',
        'tipoSituacao': '',
        'dataInicioProtocolo': '',
        'dataFimProtocolo': '',
        'dataInicioUltimoProtocolo': '',
        'dataFimUltimoProtocolo': '',
        'lida': '',
        'pendente': '',
        'bloqueioSemDesdobramento': '',
        'semRepeticao': '',
        'liquidacaoExtrajudicial': '',
        'codReuExecutado': '',
        'codJuizDestinatario': '',
        'codAssessor': '',
        'codComarca': '',
        'codTribunal': '',
        'codTransferencia': '',
    }
    url = f'{URL_API_BASE}/ordem?{urlencode(params)}'
    dados = _get_json_api(url, token=token, http_get=http_get, log=log)
    if not isinstance(dados, dict):
        return None
    itens = dados.get('content') or dados.get('lista') or []
    if not itens:
        if log:
            logger.info('[SISBAJUD][DADOS] Protocolo %s não encontrado na API /v1/ordem', proto)
        return None
    return itens[0]


def _extrair_strings_enderecos_e_contas(item: dict) -> tuple[list[str], list[str], list[str]]:
    """Extrai (contas, enderecos, emails) de um itemResposta da API SISBAJUD."""
    contas: list[str] = []
    enderecos: list[str] = []
    emails: list[str] = []

    # 1. Agências e contas (array estruturado ou texto formatado)
    ag_list = item.get('agenciasContas')
    if isinstance(ag_list, list) and ag_list:
        for ac in ag_list:
            if isinstance(ac, str):
                if ac.strip() and ac.strip() != '-':
                    contas.append(ac.strip())
            elif isinstance(ac, dict):
                ag = str(ac.get('agencia') or ac.get('numeroAgencia') or '').strip()
                ct = str(ac.get('conta') or ac.get('numeroConta') or '').strip()
                tp = str(ac.get('tipoConta') or ac.get('descricaoTipoConta') or '').strip()
                partes = []
                if ag:
                    partes.append(f'Agência {ag}')
                if ct:
                    partes.append(f'Conta {ct}')
                if tp:
                    partes.append(f'({tp})')
                if partes:
                    contas.append(' '.join(partes))
    else:
        txt_ac = str(item.get('textoAgenciasContas') or '').strip()
        if txt_ac and txt_ac != '-':
            for linha in re.split(r'[\r\n;]+', txt_ac):
                if linha.strip() and linha.strip() != '-':
                    contas.append(linha.strip())

    # 2. Endereços e e-mails (array estruturado ou texto formatado)
    end_list = item.get('enderecos')
    candidatos_end: list[str] = []
    if isinstance(end_list, list) and end_list:
        for e in end_list:
            if isinstance(e, str):
                candidatos_end.append(e)
            elif isinstance(e, dict):
                partes = [
                    str(e.get(k) or '').strip()
                    for k in ('logradouro', 'endereco', 'numero', 'complemento', 'bairro', 'cidade', 'municipio', 'uf', 'cep')
                    if str(e.get(k) or '').strip()
                ]
                if partes:
                    candidatos_end.append(', '.join(partes))
                em = str(e.get('email') or '').strip()
                if em:
                    emails.append(em)
    else:
        txt_end = str(item.get('textoEnderecos') or '').strip()
        if txt_end and txt_end != '-':
            candidatos_end.extend(re.split(r'[\r\n]+', txt_end))

    for cand in candidatos_end:
        c = str(cand or '').strip()
        if not c or c == '-':
            continue
        if '@' in c or _EMAIL_RE.search(c):
            emails.append(c)
        else:
            enderecos.append(c)

    return contas, enderecos, emails


def gerar_html_dados_sisbajud(dados_extraidos: dict) -> str:
    """Monta HTML para o marcador `--` do modelo `dadossisb`:
    Número do processo, Protocolo e dados organizados por parte pesquisada.
    """
    protocolo = dados_extraidos.get('protocolo') or ''
    processo = dados_extraidos.get('processo') or ''
    pessoas = dados_extraidos.get('pessoas') or []

    saida = []
    if processo:
        saida.append(f'<p {_ESTILO_CORPO}>Número do processo: <strong>{processo}</strong></p>')
    if protocolo:
        saida.append(f'<p {_ESTILO_CORPO}>Protocolo: <strong>{protocolo}</strong></p>')
    if saida:
        saida.append(f'<p {_ESTILO_CORPO}>&nbsp;</p>')

    if not pessoas:
        saida.append(f'<p {_ESTILO_CORPO}>Nenhum pesquisado encontrado para o protocolo informado.</p>')
        return '\n'.join(saida)

    for idx, p in enumerate(pessoas, 1):
        nome = p.get('nome') or 'Pesquisado não identificado'
        doc = _formatar_cpf_cnpj(p.get('documento') or '')
        doc_txt = f' - {doc}' if doc else ''
        saida.append(f'<p {_ESTILO_CORPO}><strong>{idx} - {nome}{doc_txt}</strong></p>')

        contas = p.get('contas') or []
        enderecos = p.get('enderecos') or []
        emails = p.get('emails') or []

        if contas:
            saida.append(f'<p {_ESTILO_CORPO}><strong>Dados bancários encontrados:</strong></p>')
            for c in contas:
                saida.append(f'<p {_ESTILO_RECUO}>{c}</p>')

        if enderecos:
            saida.append(f'<p {_ESTILO_CORPO}><strong>Endereços encontrados:</strong></p>')
            for e in enderecos:
                saida.append(f'<p {_ESTILO_RECUO}>{e}</p>')

        if emails:
            saida.append(f'<p {_ESTILO_CORPO}><strong>E-mails encontrados:</strong></p>')
            for em in emails:
                saida.append(f'<p {_ESTILO_RECUO}>{em}</p>')

        if not contas and not enderecos and not emails:
            status_p = p.get('status_resumo') or 'Nenhum dado retornado para este pesquisado.'
            saida.append(f'<p {_ESTILO_CORPO}>{status_p}</p>')

        saida.append(f'<p {_ESTILO_CORPO}>&nbsp;</p>')

    while saida and '&nbsp;' in saida[-1]:
        saida.pop()
    return '\n'.join(saida)


def ler_dados_requisicao_api(protocolo_ou_id: str, token=None, driver=None,
                             marcar_lida=True, http_get=None, log=True) -> dict | None:
    """Consulta uma ordem de Requisição de Informações pelo protocolo (ou codOrdemJudicial)
    e retorna os dados estruturados + HTML pronto para juntada.
    """
    tok = _resolver_token(token=token, driver=driver, log=log)
    if not tok:
        return None

    alvo = re.sub(r'\D', '', str(protocolo_ou_id or ''))
    if not alvo:
        return None

    # Resolve codOrdemJudicial via /v1/ordem?protocolo=...
    item_busca = buscar_ordem_por_protocolo_api(alvo, token=tok, http_get=http_get, log=log)
    cod_ordem = str((item_busca or {}).get('codOrdemJudicial') or '')
    if not cod_ordem:
        # Se já foi passado o codOrdemJudicial diretamente
        cod_ordem = alvo

    oj = _get_json_api(f'{URL_API_BASE}/ordem/judicial/{cod_ordem}', token=tok, http_get=http_get, log=log)
    if not isinstance(oj, dict):
        return None

    pessoas_raw = _get_json_api(
        f'{URL_API_BASE}/ordem/{cod_ordem}/pessoas-pesquisadas-com-resposta',
        token=tok, http_get=http_get, log=log,
    )
    if not isinstance(pessoas_raw, list) or not pessoas_raw:
        pessoas_raw = _get_json_api(
            f'{URL_API_BASE}/ordem/{cod_ordem}/reus-com-resposta',
            token=tok, http_get=http_get, log=log,
        ) or []

    pessoas_out = []
    for p in (pessoas_raw if isinstance(pessoas_raw, list) else []):
        if not isinstance(p, dict):
            continue
        nome = str(p.get('nome') or '').strip()
        doc = str(p.get('cpfCnpj') or '').strip()
        contas_raw: list[str] = []
        contas_vistos: set[str] = set()
        ends_raw: list[str] = []
        emails_raw: list[str] = []
        aguardando = 0

        for inst in (p.get('instituicoes') or []):
            if not isinstance(inst, dict):
                continue
            nome_banco = str(inst.get('nome') or inst.get('nomeInstituicao') or '').strip()
            for it in (inst.get('itensResposta') or []):
                if not isinstance(it, dict):
                    continue
                if 'aguardando' in str(it.get('resultado') or '').lower():
                    aguardando += 1
                cts, ends, ems = _extrair_strings_enderecos_e_contas(it)
                for c in cts:
                    fmt = _formatar_conta_bancaria(nome_banco, c)
                    chave_c = _normalizar(fmt)
                    if chave_c not in contas_vistos:
                        contas_vistos.add(chave_c)
                        contas_raw.append(fmt)
                ends_raw.extend(ends)
                emails_raw.extend(ems)

        pessoas_out.append({
            'nome': nome,
            'documento': doc,
            'contas': contas_raw,
            'enderecos': _deduplicar_enderecos(ends_raw),
            'emails': _deduplicar_emails(emails_raw),
            'status_resumo': (
                f'Aguardando resposta das instituições financeiras ({aguardando} pendente(s)).'
                if aguardando and not contas_raw and not ends_raw and not emails_raw
                else ''
            ),
        })

    if marcar_lida and http_get is None:
        try:
            import requests
            requests.put(
                f'{URL_API_BASE}/ordem/{cod_ordem}/lida/true',
                headers={'Accept': 'application/json', 'Authorization': f'Bearer {tok}'},
                timeout=20,
            )
        except Exception:
            pass

    orgao = oj.get('orgaoCnj') if isinstance(oj.get('orgaoCnj'), dict) else {}
    resultado = {
        'cod_ordem': cod_ordem,
        'protocolo': str(oj.get('protocolo') or alvo),
        'processo': str(oj.get('codProcesso') or ''),
        'vara_juizo': str(oj.get('varaJuizo') or orgao.get('descricao') or ''),
        'situacao': str(oj.get('descricaoSituacao') or ''),
        'pessoas': pessoas_out,
    }
    resultado['html'] = gerar_html_dados_sisbajud(resultado)
    return resultado


def executar_extracao_dados_sisb_api(driver, dados_processo, driver_pje=None,
                                     observacao='', log=True, fechar_driver=True):
    """Entry point do bucket `sisb` no PEC para observação `inff <protocolo>` (ou `inffo`):
      1. Extrai protocolo da observação
      2. Busca dados da ordem 100% via API SISBAJUD
      3. Salva HTML no clipboard e executa `anex_dados(driver_pje)`
    """
    obs = observacao or (dados_processo or {}).get('observacao') or ''
    protocolo = extrair_protocolo_da_observacao(obs)
    if not protocolo:
        return {'status': 'erro', 'erros': [f'Protocolo não encontrado na observação: {obs!r}']}

    dados = ler_dados_requisicao_api(protocolo, driver=driver, marcar_lida=True, log=log)
    if not dados:
        return {'status': 'erro', 'erros': [f'Falha ao consultar dados via API para protocolo {protocolo}']}

    numero = dados.get('processo') or (dados_processo or {}).get('numero_processo') or 'SISBAJUD'
    try:
        from atos.anexos import salvar_conteudo_clipboard
        salvar_conteudo_clipboard(
            conteudo=dados['html'],
            numero_processo=numero,
            tipo_conteudo='sisbajud_dados',
            debug=log,
        )
    except Exception as e:
        if log:
            logger.error('[SISBAJUD][DADOS] Falha ao salvar HTML no clipboard: %s', e)
        return {'status': 'erro', 'erros': [f'clipboard: {e}']}

    if not driver_pje:
        return {'status': 'concluido', 'dados': dados, 'juntada_executada': False}

    from atos.wrappers_anex import anex_dados
    ok_juntada = bool(anex_dados(driver_pje, debug=log, conteudo_dados=dados['html']))
    return {
        'status': 'concluido' if ok_juntada else 'erro',
        'protocolo': dados.get('protocolo'),
        'cod_ordem': dados.get('cod_ordem'),
        'juntada_executada': ok_juntada,
        'erros': [] if ok_juntada else ['anex_dados falhou'],
    }
