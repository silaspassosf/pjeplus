"""SISB/api_series.py — leitura das séries da Teimosinha por API."""

import logging
import math
import re
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

URL_API = 'https://sisbajud.pdpj.jus.br/v1/serie'
URL_API_BASE = 'https://sisbajud.pdpj.jus.br/v1'
URL_API_V2 = 'https://sisbajud.pdpj.jus.br/v2'
TIPO_SITUACAO_ATIVA = 1
TIPO_SITUACAO_ENCERRADA = 2
TIPOS_SITUACAO_VALIDOS = (TIPO_SITUACAO_ATIVA, TIPO_SITUACAO_ENCERRADA)

DADOS_DEPOSITO_PADRAO = {
    'codigoTipoCredito': 'G',
    'ifPadrao': False,
    'codigoInstituicaoFinanceira': '00001',
    'nomeInstituicaoFinanceira': 'BCO DO BRASIL S.A.',
    'agencia': '5905',
    'tipoDocumento': None,
    'numeroDocumento': None,
    'numeroReferencia': None,
}

_MESES = {
    1: 'JANEIRO', 2: 'FEVEREIRO', 3: 'MARÇO', 4: 'ABRIL', 5: 'MAIO', 6: 'JUNHO',
    7: 'JULHO', 8: 'AGOSTO', 9: 'SETEMBRO', 10: 'OUTUBRO', 11: 'NOVEMBRO', 12: 'DEZEMBRO',
}


def _data_texto(ms):
    """epoch ms -> '10 DE SETEMBRO DE 2026' (mesmo formato que o DOM entrega)."""
    if not ms:
        return ''
    d = datetime.fromtimestamp(ms / 1000.0)
    return '%d DE %s DE %d' % (d.day, _MESES[d.month], d.year)


def _valor_texto(valor):
    """12345.67 -> 'R$ 12.345,67' (mesmo formato que o DOM entrega)."""
    try:
        return 'R$ %s' % format(float(valor), ',.2f').replace(',', 'X').replace('.', ',').replace('X', '.')
    except (TypeError, ValueError):
        return 'R$ 0,00'


def _http_get(url, headers, timeout):
    """GET simples. Isolado para poder ser injetado em teste."""
    import requests
    resp = requests.get(url, headers=headers, timeout=timeout)
    return resp.status_code, resp.text


def _extrair_token_do_driver(driver, log=True):
    """Tenta extrair o JWT sisbajud-token direto do localStorage do driver aberto."""
    if not driver:
        return None
    try:
        from Fix.core import _executar_js
        tok = _executar_js(
            driver,
            "return localStorage.getItem('sisbajud-token') || localStorage.getItem('LS.sisbajud-token') || '';"
        )
        if isinstance(tok, str) and tok.count('.') == 2 and len(tok) > 80:
            if log:
                logger.info('[SISBAJUD][API] Token extraído do localStorage do driver (len=%d)', len(tok))
            return tok
    except Exception as e:
        if log:
            logger.debug('[SISBAJUD][API] Não foi possível ler token do driver: %s', e)
    return None


def _resolver_token(token=None, driver=None, log=True):
    """Retorna Bearer token válido do SISBAJUD (arquivo em disco ou localStorage do driver)."""
    if token:
        return token
    try:
        from browser_quarantine.sisb.core import carregar_tokens_sisbajud
        info = carregar_tokens_sisbajud()
        if info.get('sucesso') and info.get('access_token'):
            return info.get('access_token')
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Falha ao carregar token salvo (%s)', e)

    tok_drv = _extrair_token_do_driver(driver, log=log)
    if tok_drv:
        return tok_drv

    if log:
        logger.info('[SISBAJUD][API] Sem token válido (nem em disco nem no driver)')
    return None


def _get_json_api(url, token=None, timeout=20, http_get=None, log=True, tentativas=3):
    """GET autenticado na API REST do SISBAJUD com retry automático para falhas transitórias."""
    import json
    tok = _resolver_token(token, log=log)
    if not tok:
        return None

    headers = {'Accept': 'application/json', 'Authorization': 'Bearer %s' % tok}
    getter = http_get or _http_get
    ultimo_erro = None

    for tentativa in range(1, max(1, int(tentativas)) + 1):
        try:
            status, texto = getter(url, headers, timeout)
        except Exception as e:
            ultimo_erro = str(e)
            if tentativa < tentativas:
                try:
                    from Fix import espera
                    espera._dormir(1.0 * tentativa)
                except Exception:
                    pass
                continue
            if log:
                logger.info('[SISBAJUD][API] Erro na chamada %s após %d tentativas (%s)', url, tentativas, ultimo_erro)
            return None

        if status == 200:
            try:
                return json.loads(texto)
            except Exception as e:
                if log:
                    logger.info('[SISBAJUD][API] Corpo não-JSON em %s (%s)', url, e)
                return None

        ultimo_erro = 'HTTP %s' % status
        if status in (429, 500, 502, 503, 504) and tentativa < tentativas:
            if log:
                logger.info('[SISBAJUD][API] %s em %s — retry %d/%d', ultimo_erro, url, tentativa, tentativas)
            try:
                from Fix import espera
                espera._dormir(1.5 * tentativa)
            except Exception:
                pass
            continue

        if log:
            logger.info('[SISBAJUD][API] %s em %s', ultimo_erro, url)
        return None

    return None


def ler_detalhes_serie_api(id_serie, token=None, timeout=20, http_get=None, log=True):
    """Consulta GET /v1/serie/{id_serie} e retorna o payload JSON da série (ou None)."""
    sid = ''.join(ch for ch in str(id_serie or '') if ch.isdigit())
    if not sid:
        return None
    url = '%s/serie/%s' % (URL_API_BASE, sid)
    dados = _get_json_api(url, token=token, timeout=timeout, http_get=http_get, log=log)
    if not isinstance(dados, dict):
        return None
    if log:
        ordens_raw = dados.get('ordensJudiciais') or dados.get('ordens') or dados.get('listaOrdens') or []
        logger.info('[SISBAJUD][API] Detalhes série %s carregados (%d ordens no payload)',
                    sid, len(ordens_raw) if isinstance(ordens_raw, list) else 0)
    return dados


def ler_reus_ordem_api(id_ordem, token=None, timeout=20, http_get=None, log=True):
    """Consulta GET /v1/ordem/{id_ordem}/reus-com-resposta e retorna JSON (ou None)."""
    oid = ''.join(ch for ch in str(id_ordem or '') if ch.isdigit())
    if not oid:
        return None
    url = '%s/ordem/%s/reus-com-resposta' % (URL_API_BASE, oid)
    return _get_json_api(url, token=token, timeout=timeout, http_get=http_get, log=log)


def extrair_dados_bloqueios_api(id_ordem, protocolo_ordem=None, token=None,
                                timeout=20, http_get=None, log=True):
    """Converte GET /v1/ordem/{id_ordem}/reus-com-resposta para o contrato de relatório.

    Retorna None se o payload não contiver dados reconhecíveis, permitindo fallback ao DOM.
    """
    bruto = ler_reus_ordem_api(id_ordem, token=token, timeout=timeout, http_get=http_get, log=log)
    if not bruto:
        return None

    lista_reus = bruto if isinstance(bruto, list) else (
        bruto.get('reus') or bruto.get('content') or bruto.get('lista') or []
    )
    if not isinstance(lista_reus, list) or not lista_reus:
        return None

    dados_bloqueios = {'executados': {}, 'total_geral': 0.0}
    numero_protocolo = protocolo_ordem or str(id_ordem or 'N/A')

    for reu in lista_reus:
        if not isinstance(reu, dict):
            continue
        nome = str(
            reu.get('nome') or reu.get('nomeReu') or reu.get('nomePessoa')
            or (reu.get('pessoa') or {}).get('nome') or ''
        ).strip()
        documento = str(
            reu.get('cpfCnpj') or reu.get('documento') or reu.get('numeroDocumento')
            or (reu.get('pessoa') or {}).get('cpfCnpj') or ''
        ).strip()

        # Campo correto na resposta real do SISBAJUD
        valor_raw = (
            reu.get('valorBloqueadoComReiteracoes')
            or reu.get('valorBloqueado')
            or reu.get('valorBloqueioRealizado')
            or reu.get('totalBloqueado')
        )
        try:
            valor_float = float(valor_raw or 0.0)
        except (TypeError, ValueError):
            valor_float = 0.0

        # Detalhes por banco: lista de {'nome': str, 'valor': float}
        bancos_detalhe = []
        bancos_001 = []  # mantido por compatibilidade (bancos com saldo zerado)
        respostas = (
            reu.get('instituicoes') or reu.get('respostas')
            or reu.get('detalhesInstituicoes') or []
        )
        if isinstance(respostas, list):
            soma_respostas = 0.0
            for inst in respostas:
                if not isinstance(inst, dict):
                    continue
                try:
                    v_inst = float(inst.get('valorBloqueado') or inst.get('valorEfetivado') or 0.0)
                except (TypeError, ValueError):
                    v_inst = 0.0
                nome_banco = str(
                    inst.get('nome') or inst.get('nomeInstituicao') or inst.get('instituicao')
                    or (inst.get('banco') or {}).get('nome') or ''
                ).strip()
                if v_inst > 0.0 and nome_banco:
                    bancos_detalhe.append({'nome': nome_banco, 'valor': v_inst})
                soma_respostas += v_inst
                try:
                    saldo = float(
                        inst.get('saldoRemanescenteAtualizado')
                        if inst.get('saldoRemanescenteAtualizado') is not None
                        else (inst.get('saldoRemanescente') or inst.get('saldo') or 0.0)
                    )
                except (TypeError, ValueError):
                    saldo = 0.0
                if (abs(saldo - 0.01) < 0.001 or abs(v_inst - 0.01) < 0.001) and nome_banco:
                    bancos_001.append(nome_banco)
            if valor_float <= 0.0 and soma_respostas > 0.0:
                valor_float = soma_respostas

        if valor_float <= 0.0:
            continue
        if not nome:
            nome = 'Executado nao identificado'

        chave = '%s|%s' % (nome, documento)
        alvo = dados_bloqueios['executados'].setdefault(chave, {
            'nome': nome,
            'documento': documento,
            'protocolos': [],
            'total': 0.0,
            'bancos_001': [],
            'bancos_detalhe': {},  # {nome_banco: valor_total} agregado
        })
        if bancos_001:
            alvo['bancos_001'] = list(set(alvo['bancos_001'] + bancos_001))
        for bd in bancos_detalhe:
            nb = bd['nome']
            alvo['bancos_detalhe'][nb] = alvo['bancos_detalhe'].get(nb, 0.0) + bd['valor']
        alvo['protocolos'].append({
            'numero': numero_protocolo,
            'valor': valor_float,
            'valor_formatado': _valor_texto(valor_float),
            'erro_bloqueio': None,
        })
        alvo['total'] += valor_float
        dados_bloqueios['total_geral'] += valor_float

    if not dados_bloqueios['executados']:
        return None
    if log:
        logger.info('[SISBAJUD][API] Dados bloqueios extraídos via API (ordem %s): R$ %.2f',
                    id_ordem, dados_bloqueios['total_geral'])
    return dados_bloqueios


def construir_dados_bloqueios_via_api(series, token=None, http_get=None, log=True):
    """Percorre todas as séries válidas, consulta reus-com-resposta de cada ordem com bloqueio
    e agrega num único contrato de relatório discriminado por parte+banco.

    Retorna dict com chaves 'executados' e 'total_geral', ou None se nenhum bloqueio encontrado.
    O contrato segue extrair_dados_bloqueios_api, incluindo 'bancos_detalhe' por executado.
    """
    if not series:
        return None

    series_lista = series if isinstance(series, list) else (series or {}).get('series') or []
    if not series_lista:
        return None

    dados_consolidados = {
        'executados': {},
        'ordens_com_bloqueio': [],
        'total_geral': 0.0,
    }

    for serie in series_lista:
        if not isinstance(serie, dict):
            continue
        id_serie = str(serie.get('id_serie') or serie.get('id') or serie.get('idSerie') or '').strip()
        if not id_serie:
            continue

        detalhes = ler_detalhes_serie_api(id_serie, token=token, http_get=http_get, log=log)
        if not isinstance(detalhes, dict):
            continue

        # Chave correta do payload /v1/serie/{id}
        ordens = (
            detalhes.get('ordensJudiciais')
            or detalhes.get('ordens')
            or detalhes.get('listaOrdens')
            or []
        )
        if not isinstance(ordens, list):
            continue

        for ordem in ordens:
            if not isinstance(ordem, dict):
                continue
            # Apenas ordens de bloqueio respondidas
            if not ordem.get('ordemBloqueio'):
                continue
            situacao = str(ordem.get('descricaoSituacao') or '').strip().lower()
            if situacao in ('cancelada', 'rascunho', 'minuta', 'agendada'):
                continue

            id_ordem = str(
                ordem.get('codOrdemJudicial')
                or ordem.get('idOrdemJudicial')
                or ordem.get('id')
                or ''
            ).strip()
            protocolo = str(ordem.get('protocolo') or ordem.get('numeroProtocolo') or id_ordem)
            if not id_ordem:
                continue

            parcial = extrair_dados_bloqueios_api(
                id_ordem,
                protocolo_ordem=protocolo,
                token=token,
                http_get=http_get,
                log=log,
            )
            if not parcial:
                continue

            dados_consolidados['ordens_com_bloqueio'].append({
                'id_serie': id_serie,
                'id_ordem': id_ordem,
                'protocolo': protocolo,
                'valor': parcial.get('total_geral', 0.0),
            })

            # Mescla parcial no consolidado
            for chave, info in parcial['executados'].items():
                alvo = dados_consolidados['executados'].setdefault(chave, {
                    'nome': info['nome'],
                    'documento': info['documento'],
                    'protocolos': [],
                    'total': 0.0,
                    'bancos_001': [],
                    'bancos_detalhe': {},
                })
                alvo['protocolos'].extend(info.get('protocolos') or [])
                alvo['total'] += info.get('total', 0.0)
                novos_001 = info.get('bancos_001') or []
                if novos_001:
                    alvo['bancos_001'] = list(set(alvo['bancos_001'] + novos_001))
                for nb, vb in (info.get('bancos_detalhe') or {}).items():
                    alvo['bancos_detalhe'][nb] = alvo['bancos_detalhe'].get(nb, 0.0) + vb
            dados_consolidados['total_geral'] += parcial.get('total_geral', 0.0)

    if not dados_consolidados['executados']:
        return None
    if log:
        logger.info('[SISBAJUD][API] Consolidado bloqueios: %d parte(s), R$ %.2f total',
                    len(dados_consolidados['executados']), dados_consolidados['total_geral'])
    return dados_consolidados


def _protocolos_minutas_na_resposta(resposta, minutas):
    """Interpreta o retorno da API de protocolo conforme a tela do SISBAJUD."""
    if not isinstance(resposta, list):
        return {}
    ids = {str(info.get('codigo_minuta')): chave for chave, info in minutas.items()
           if isinstance(info, dict) and info.get('salva') and info.get('codigo_minuta')}
    protocolos = {}
    for item in resposta:
        if not isinstance(item, dict) or item.get('varaBacenjudMigrada'):
            continue
        codigo = item.get('codigo') or item.get('idMinuta') or item.get('codOrdemJudicial')
        chave = ids.get(str(codigo or ''))
        protocolo = str(item.get('protocolo') or '').strip()
        if chave and protocolo:
            protocolos[chave] = protocolo
    return protocolos


def _protocolos_minutas_nas_series(numero_processo, minutas, token, http_get=None, log=True):
    """Confirma protocolos por ID da ordem original, sem alterar o SISBAJUD."""
    digitos = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
    if len(digitos) != 20:
        return {}
    series = _get_json_api(
        '%s?codProcesso=%s' % (URL_API, digitos), token=token,
        timeout=10, http_get=http_get, log=log, tentativas=1,
    )
    if not isinstance(series, list):
        return {}
    ids = {str(info.get('codigo_minuta')): chave for chave, info in minutas.items()
           if isinstance(info, dict) and info.get('salva') and info.get('codigo_minuta')}
    protocolos = {}
    for serie in series:
        if not isinstance(serie, dict):
            continue
        ordem = serie.get('ordemOriginal') or {}
        if not isinstance(ordem, dict):
            continue
        chave = ids.get(str(ordem.get('codOrdemJudicial') or ''))
        protocolo = str(ordem.get('protocolo') or '').strip()
        if chave and protocolo:
            protocolos[chave] = protocolo
    return protocolos


def ler_series_api(numero_processo, data_limite=None, timeout=20,
                   token=None, http_get=None, log=True):
    """Lê as séries da Teimosinha por API e devolve o mesmo contrato de `_filtrar_series`."""
    digitos = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
    if len(digitos) < 15:
        if log:
            logger.info('[SISBAJUD][API] Número inválido: %r', numero_processo)
        return None

    if token is None:
        try:
            from browser_quarantine.sisb.core import carregar_tokens_sisbajud
            info = carregar_tokens_sisbajud()
            if not info.get('sucesso'):
                if log:
                    logger.info('[SISBAJUD][API] Sem token válido — usando caminho DOM')
                return None
            token = info.get('access_token')
        except Exception as e:
            if log:
                logger.info('[SISBAJUD][API] Falha ao carregar token (%s) — usando caminho DOM', e)
            return None

    if not token:
        return None

    url = '%s?codProcesso=%s' % (URL_API, digitos)
    headers = {'Accept': 'application/json', 'Authorization': 'Bearer %s' % token}
    getter = http_get or _http_get

    if log:
        logger.info('[SISBAJUD][API] Consultando séries do processo %s (timeout=%ss)',
                    numero_processo, timeout)
    try:
        status, texto = getter(url, headers, timeout)
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Erro na chamada (%s) — usando caminho DOM', e)
        return None

    if status != 200:
        if log:
            logger.info('[SISBAJUD][API] HTTP %s — usando caminho DOM', status)
        return None

    try:
        import json
        bruto = json.loads(texto)
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Corpo não-JSON (%s) — usando caminho DOM', e)
        return None

    if not isinstance(bruto, list):
        if log:
            logger.info('[SISBAJUD][API] Corpo inesperado (%s) — usando caminho DOM', type(bruto).__name__)
        return None

    if log:
        logger.info('[SISBAJUD][API] %d série(s) recebida(s) para %s', len(bruto), digitos)

    validas = []
    for serie in bruto:
        try:
            tipo_situacao = serie.get('tipoSituacaoSerie')
            if tipo_situacao not in TIPOS_SITUACAO_VALIDOS:
                continue

            fim_ms = serie.get('dataLimite')
            if not fim_ms and tipo_situacao == TIPO_SITUACAO_ENCERRADA:
                continue

            data_fim = datetime.fromtimestamp(fim_ms / 1000.0) if fim_ms else None
            if data_fim is not None and isinstance(data_limite, datetime) and data_fim < data_limite:
                continue

            ordem = serie.get('ordemOriginal') or {}
            valor_bloqueado = float(serie.get('valorBloqueioRealizado') or 0)
            valor_bloquear = float(serie.get('valorBloqueioTotal') or 0)

            validas.append({
                'id_serie': str(serie.get('codSerie')),
                'protocolo': str(ordem.get('protocolo') or ''),
                'acao': str(ordem.get('descricaoTipoOrdem') or ''),
                'data_conclusao': data_fim,
                'data_conclusao_text': _data_texto(fim_ms),
                'situacao': 'Ativa' if tipo_situacao == TIPO_SITUACAO_ATIVA else 'Encerrada',
                'valor_bloqueado': valor_bloqueado,
                'valor_bloquear': valor_bloquear,
                'valor_bloqueado_text': _valor_texto(valor_bloqueado),
                'valor_bloquear_text': _valor_texto(valor_bloquear),
                'linha_index': None,
            })
        except Exception as e:
            if log:
                logger.info('[SISBAJUD][API] Série ignorada (%s): %r', e, serie.get('codSerie'))
            continue

    if log:
        logger.info('[SISBAJUD][API] %d série(s) válida(s) de %d', len(validas), len(bruto))
    return validas


LIMITE_IRRISORIO = 100.0
LIMITE_BLOQUEIO = 1000.0      # a partir disto houve ordem relevante (igual ao core.py)


def valor_a_bloquear(series):
    """Referência da comparação: o MAIOR 'a bloquear' entre as séries."""
    valores = [float(s.get('valor_bloquear') or 0) for s in (series or [])]
    return max(valores) if valores else 0.0


def dados_processo_api(series):
    """Monta o `dados_processo` que `_calcular_estrategia_bloqueio` já espera,"""
    return {'divida': {'valor': _valor_texto(valor_a_bloquear(series))}}


def decidir_fluxo(series, log=True):
    """NEGATIVO / DESBLOQUEIO / POSITIVO e, no POSITIVO, a estratégia."""
    total_bloqueado = sum(float(s.get('valor_bloqueado', 0)) for s in (series or []))
    total_bloquear = sum(float(s.get('valor_bloquear', 0)) for s in (series or []))

    if total_bloqueado == 0.0:
        tipo_fluxo = 'NEGATIVO'
    elif total_bloqueado < LIMITE_IRRISORIO and total_bloquear >= LIMITE_BLOQUEIO:
        tipo_fluxo = 'DESBLOQUEIO'
    else:
        tipo_fluxo = 'POSITIVO'

    resultado = {
        'tipo_fluxo': tipo_fluxo,
        'total_bloqueado': total_bloqueado,
        'total_bloquear': total_bloquear,
        'valor_a_bloquear': valor_a_bloquear(series),
        'estrategia': None,
    }

    if tipo_fluxo == 'POSITIVO':
        try:
            from browser_quarantine.sisb.processamento.series_estrategia import _calcular_estrategia_bloqueio
            resultado['estrategia'] = _calcular_estrategia_bloqueio(
                series, dados_processo_api(series), log
            )
        except Exception as e:
            if log:
                logger.info('[SISBAJUD][API] Falha ao calcular estratégia: %s', e)

    return resultado


def _numero_processo(dados_processo):
    numero = (dados_processo or {}).get('numero_processo') or (dados_processo or {}).get('numero')
    if isinstance(numero, list):
        numero = numero[0] if numero else None
    return numero


def _voltar_para_detalhe(driver_pje, aba_detalhe, url_detalhe, log=True):
    """Volta o foco do PJe para /detalhe depois da juntada."""
    try:
        abas = list(getattr(driver_pje, 'window_handles', []) or [])
        if len(abas) > 1:
            from Fix.browser_suporte import forcar_fechamento_abas_extras
            forcar_fechamento_abas_extras(driver_pje, aba_detalhe or abas[0])
            if log:
                logger.info('[SISBAJUD][API] Aba de juntada fechada (%d -> %d abas)',
                            len(abas), len(getattr(driver_pje, 'window_handles', []) or []))

        if '/detalhe' not in (driver_pje.current_url or '') and url_detalhe:
            if log:
                logger.info('[SISBAJUD][API] Aba não está em /detalhe — voltando para: %s', url_detalhe)
            driver_pje.get(url_detalhe)

        if log:
            logger.info('[SISBAJUD][API] Foco na aba /detalhe: %s', driver_pje.current_url)
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Erro ao voltar para a aba /detalhe: %s', e)


def _acoes_pje(series, decisao, numero, driver_pje, log=True, dados_bloqueios=None):
    """Relatório + juntada + despacho no PJe, sem tocar no driver SISBAJUD."""
    from browser_quarantine.sisb import helpers

    tipo_fluxo = decisao['tipo_fluxo']
    resultado = {
        'status': 'pendente',
        'tipo_fluxo': tipo_fluxo,
        'origem': 'api',
        'series_processadas': 0,
        'ordens_processadas': 0,
        'erros': [],
        'detalhes': {'dados_bloqueios': dados_bloqueios} if dados_bloqueios else {},
        'total_bloqueado': decisao.get('total_bloqueado', 0.0),
        'valor_a_bloquear': decisao.get('valor_a_bloquear', 0.0),
    }

    if not driver_pje:
        resultado['status'] = 'erro'
        resultado['erros'].append('driver_pje ausente — não é possível juntar/despachar')
        return resultado

    aba_detalhe = None
    url_detalhe = ''
    try:
        aba_detalhe = driver_pje.current_window_handle
        url_detalhe = driver_pje.current_url or ''
    except Exception:
        pass

    relatorio = helpers._gerar_relatorio_ordem(
        tipo_fluxo, 0, 0, resultado['detalhes'], series, None, log,
        numero_processo=numero, estrategia=decisao.get('estrategia')
    )
    resultado['relatorio_gerado'] = bool(relatorio)
    if not relatorio:
        resultado['status'] = 'erro'
        resultado['erros'].append('relatório não gerado')
        return resultado

    juntada = helpers._executar_juntada_pje(driver_pje, tipo_fluxo, numero, log)
    resultado['juntada_executada'] = bool(juntada)
    if not juntada:
        resultado['status'] = 'erro'
        resultado['erros'].append('juntada no PJe falhou')
        return resultado

    _voltar_para_detalhe(driver_pje, aba_detalhe, url_detalhe, log)

    try:
        from atos.wrappers_ato import ato_meios, ato_bloq
        if tipo_fluxo == 'POSITIVO':
            ato_bloq(driver_pje)
            resultado['ato_executado'] = True
            if log:
                logger.info('[SISBAJUD][API] ato_bloq executado (fluxo POSITIVO)')
            # Fecha aba do despacho e retorna foco para a aba /detalhe antes de criar GIGS
            _voltar_para_detalhe(driver_pje, aba_detalhe, url_detalhe, log)
            try:
                from Fix.extracao import criar_gigs
                criar_gigs(driver_pje, "1/xs pec bloq", log=log)
                if log:
                    logger.info('[SISBAJUD][API] GIGS "1/xs pec bloq" criado')
            except Exception as e_gigs:
                if log:
                    logger.info('[SISBAJUD][API] Erro ao criar GIGS: %s', e_gigs)
        else:
            ato_meios(driver_pje)
            resultado['ato_executado'] = True
            if log:
                logger.info('[SISBAJUD][API] ato_meios executado (fluxo %s)', tipo_fluxo)
            # Fecha aba do despacho e mantém aba /detalhe aberta para o próximo processo
            _voltar_para_detalhe(driver_pje, aba_detalhe, url_detalhe, log)
    except Exception as e:
        resultado['ato_executado'] = False
        resultado['erros'].append('ato_%s: %s' % ('bloq' if tipo_fluxo == 'POSITIVO' else 'meios', e))
        if log:
            logger.info('[SISBAJUD][API] Erro ao executar ato (%s): %s', tipo_fluxo, e)
        _voltar_para_detalhe(driver_pje, aba_detalhe, url_detalhe, log)

    resultado['status'] = 'concluido'
    return resultado


def _gerar_relatorio_api_discriminado(numero, tipo_fluxo, dados_bloqueios, log=True):
    """Gera e loga o relatório discriminado por ordens + parte/bancos a partir da API."""
    if not dados_bloqueios:
        return ''
    eh_desbloqueio = str(tipo_fluxo or '').upper() == 'DESBLOQUEIO'
    linhas = ['', '=' * 60,
              'RELATÓRIO SISBAJUD — %s (%s)' % (numero or '?', tipo_fluxo),
              '=' * 60]

    ordens_bloq = dados_bloqueios.get('ordens_com_bloqueio') or []
    if ordens_bloq:
        linhas.append('Ordens com bloqueio efetivo (%d):' % len(ordens_bloq))
        for od in ordens_bloq:
            linhas.append('  - Protocolo %s (série %s): %s' % (
                od.get('protocolo', '?'), od.get('id_serie', '?'), _valor_texto(od.get('valor', 0.0))
            ))
        linhas.append('')

    total_geral = dados_bloqueios.get('total_geral', 0.0)
    for info in dados_bloqueios.get('executados', {}).values():
        linhas.append('%s (%s):' % (info.get('nome', '?'), info.get('documento', '')))
        for nb, vb in sorted((info.get('bancos_detalhe') or {}).items(), key=lambda kv: (-kv[1], kv[0])):
            linhas.append('  - %-40s %s' % (nb, _valor_texto(vb)))
        linhas.append('  Total da parte: %s' % _valor_texto(info.get('total', 0.0)))
        linhas.append('')

    rotulo_total = 'Total geral desbloqueado' if eh_desbloqueio else 'Total geral bloqueado/transferido'
    linhas.append('%s: %s' % (rotulo_total, _valor_texto(total_geral)))
    linhas.append('=' * 60)
    texto = '\n'.join(linhas)
    if log:
        for linha in linhas:
            logger.info('[SISBAJUD][RELATORIO] %s', linha)
    return texto


def _obter_identidade_e_juiz_api(token, log=True):
    """Retorna (cpf_usuario, senha_usuario, juiz_cpf, juiz_nome) para salvar e protocolar via API."""
    import base64
    import json
    import requests

    cpf_usuario = ''
    try:
        partes = str(token or '').split('.')
        if len(partes) >= 2:
            pad = '=' * (-len(partes[1]) % 4)
            payload_jwt = json.loads(base64.urlsafe_b64decode(partes[1] + pad).decode('utf-8'))
            cpf_usuario = ''.join(ch for ch in str(payload_jwt.get('preferred_username') or payload_jwt.get('cpf') or '') if ch.isdigit())
    except Exception:
        pass

    senha_usuario = ''
    try:
        if log:
            logger.info('[SISBAJUD][API] Obtendo credenciais para consulta de delegação')
        from Fix.sessao import obter_credencial
        if not cpf_usuario:
            cpf_cred = obter_credencial('SISB_CPF', servicos=('sisbajud', 'pjeplus', 'SISB'), aliases=('BP_SISB', 'PJE_USER', 'PJE_CPF'))
            cpf_usuario = ''.join(ch for ch in str(cpf_cred or '') if ch.isdigit())
        senha_usuario = obter_credencial('SISB_SENHA', servicos=('sisbajud', 'pjeplus', 'SISB'), aliases=('BP_PASS', 'PJE_SENHA', 'PJE_PASSWORD')) or ''
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Falha ao ler credenciais para protocolo: %s', e)

    juiz_cpf, juiz_nome = '', ''
    try:
        if log:
            logger.info('[SISBAJUD][API] Consultando delegação de juiz (timeout=20s)')
        headers = {'Accept': 'application/json', 'Authorization': 'Bearer %s' % token}
        r = requests.get(
            '%s/delegacao-protocolizacao/ativa/juiz' % URL_API_BASE,
            params={'cpfAssessor': cpf_usuario},
            headers=headers,
            timeout=20,
        )
        if r.status_code == 200:
            juizes = r.json() or []
            if juizes and isinstance(juizes, list):
                juiz_esc = next(
                    (j for j in juizes if isinstance(j, dict) and 'otavio augusto' in str(j.get('nome') or '').lower()),
                    juizes[0],
                )
                juiz_cpf = str(juiz_esc.get('cpf') or '').strip()
                juiz_nome = str(juiz_esc.get('nome') or '').strip()
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Falha ao consultar delegação de juiz: %s', e)

    return cpf_usuario, senha_usuario, juiz_cpf, juiz_nome


def _formatar_cnj(cod_proc):
    dig = ''.join(ch for ch in str(cod_proc or '') if ch.isdigit())
    if len(dig) == 20:
        return '%s-%s.%s.%s.%s.%s' % (dig[:7], dig[7:9], dig[9:13], dig[13], dig[14:16], dig[16:20])
    return str(cod_proc or '').strip()


def processar_ordem_desdobramento_api(id_ordem, acao_bloqueio='DESBLOQUEAR', token=None,
                                      valor_limite=None, dados_deposito=None,
                                      protocolar=True, marcar_lida=True,
                                      identidade=None, log=True):
    """Processa 1 ordem judicial 100% via API:
      1) Sempre inclui 'Cancelar' para toda instituição com (98) Não-Resposta
      2) Aplica DESBLOQUEAR / TRANSFERIR (ou TRANSFERIR_PARCIAL respeitando valor_limite)
      3) Envia POST /v1/ordem/{id}/desdobramentos (pula se já estiver em Aguardando protocolamento)
      4) Envia PATCH /v2/ordem/{id}/desdobramentos/protocolo (headers cpf + chave)
      5) Envia PUT /v1/ordem/{id}/lida/true
    Retorna dict {'ok': bool, 'id_ordem': str, 'transferido': float, 'desbloqueado': float, 'nao_respostas_canceladas': int, 'erro': str|None}.
    """
    import requests

    oid = ''.join(ch for ch in str(id_ordem or '') if ch.isdigit())
    res = {
        'ok': False,
        'id_ordem': oid,
        'transferido': 0.0,
        'desbloqueado': 0.0,
        'nao_respostas_canceladas': 0,
        'erro': None,
    }
    if not oid:
        res['erro'] = 'id_ordem inválido'
        return res

    tok = _resolver_token(token, log=log)
    if not tok:
        res['erro'] = 'token SISBAJUD indisponível'
        return res

    cpf_u, senha_u, juiz_cpf, juiz_nome = identidade or _obter_identidade_e_juiz_api(tok, log=log)
    if protocolar and (not cpf_u or not senha_u):
        res['erro'] = 'credenciais (CPF/senha) indisponíveis para protocolar'
        return res

    headers = {
        'Accept': 'application/json',
        'Content-Type': 'application/json',
        'Authorization': 'Bearer %s' % tok,
    }

    rj = requests.get('%s/ordem/judicial/%s' % (URL_API_BASE, oid), headers=headers, timeout=20)
    rr = requests.get('%s/ordem/%s/reus-com-resposta' % (URL_API_BASE, oid), headers=headers, timeout=20)
    if rj.status_code != 200 or rr.status_code != 200:
        res['erro'] = 'GET ordem/reus falhou (judicial=%s, reus=%s)' % (rj.status_code, rr.status_code)
        return res

    oj = rj.json() or {}
    reus = rr.json() or []
    if not juiz_cpf:
        juiz_cpf = str(oj.get('codJuiz') or '').strip()
    if not juiz_nome:
        juiz_nome = str(oj.get('nomeJuiz') or '').strip()

    # Verifica se já há desdobramento salvo em "Aguardando protocolamento"
    ja_aguardando = False
    for reu in reus:
        for inst in (reu.get('instituicoes') or []):
            itens = inst.get('itensResposta') or []
            if itens and str(itens[-1].get('resultado') or '').strip() == 'Aguardando protocolamento':
                ja_aguardando = True
                break
        if ja_aguardando:
            break

    if not ja_aguardando:
        desdobramentos = []
        tem_transferencia = False
        restante_limite = float(valor_limite) if valor_limite is not None else None
        acao_up = str(acao_bloqueio or 'DESBLOQUEAR').upper()

        for reu in reus:
            cpf_cnpj = str(reu.get('cpfCnpj') or '').strip()
            for inst in (reu.get('instituicoes') or []):
                itens = inst.get('itensResposta') or []
                if not itens:
                    continue
                ult = itens[-1]
                res_ult = str(ult.get('resultado') or '')
                cod_inst = str(inst.get('codigoSisbacen') or '').strip()
                conta = str(inst.get('conta') or '')
                agencia = str(inst.get('agencia') or '')

                # 1) Regra obrigatória: cancelar toda (98) Não-Resposta
                if '(98)' in res_ult:
                    desdobramentos.append({
                        'cpfCnpj': cpf_cnpj,
                        'codigoInstituicao': cod_inst,
                        'contaInstituicao': conta,
                        'agenciaInstituicao': agencia,
                        'instituicaoResposta': False,
                        'acao': 'Cancelar',
                    })
                    res['nao_respostas_canceladas'] += 1
                    continue

                # Idempotência: se o último item já é desdobramento (transferência/desbloqueio/cancelamento)
                # ou já está protocolado/não enviada, não reenviar
                tipo_ult = str(ult.get('tipoOrdem') or '').strip().lower()
                if tipo_ult and tipo_ult != 'bloqueio de valores':
                    continue
                if res_ult.strip().lower() in ('não enviada', 'nao enviada', 'enviada', 'protocolada'):
                    continue

                # 2) Bloqueio efetivo com saldo remanescente > 0
                saldo_rem = ult.get('saldoRemanescente')
                if saldo_rem is None:
                    saldo_rem = inst.get('saldoRemanescenteAtualizado')
                try:
                    saldo_f = round(float(saldo_rem or 0.0), 2)
                except (TypeError, ValueError):
                    saldo_f = 0.0

                if saldo_f <= 0.0 or '(28)' in res_ult:
                    continue

                if acao_up == 'DESBLOQUEAR':
                    desdobramentos.append({
                        'cpfCnpj': cpf_cnpj,
                        'codigoInstituicao': cod_inst,
                        'contaInstituicao': conta,
                        'agenciaInstituicao': agencia,
                        'instituicaoResposta': True,
                        'acao': 'Desbloquear valor',
                        'valor': saldo_f,
                    })
                    res['desbloqueado'] += saldo_f
                else:
                    # TRANSFERIR ou TRANSFERIR_PARCIAL
                    if restante_limite is None or saldo_f <= restante_limite + 0.001:
                        desdobramentos.append({
                            'cpfCnpj': cpf_cnpj,
                            'codigoInstituicao': cod_inst,
                            'contaInstituicao': conta,
                            'agenciaInstituicao': agencia,
                            'instituicaoResposta': True,
                            'acao': 'Transferir valor',
                            'valor': saldo_f,
                        })
                        tem_transferencia = True
                        res['transferido'] += saldo_f
                        if restante_limite is not None:
                            restante_limite = max(0.0, round(restante_limite - saldo_f, 2))
                    elif restante_limite > 0.0:
                        val_tr = round(restante_limite, 2)
                        desdobramentos.append({
                            'cpfCnpj': cpf_cnpj,
                            'codigoInstituicao': cod_inst,
                            'contaInstituicao': conta,
                            'agenciaInstituicao': agencia,
                            'instituicaoResposta': True,
                            'acao': 'Transferir valor e desbloquear saldo remanescente',
                            'valor': val_tr,
                        })
                        tem_transferencia = True
                        res['transferido'] += val_tr
                        res['desbloqueado'] += round(saldo_f - val_tr, 2)
                        restante_limite = 0.0
                    else:
                        desdobramentos.append({
                            'cpfCnpj': cpf_cnpj,
                            'codigoInstituicao': cod_inst,
                            'contaInstituicao': conta,
                            'agenciaInstituicao': agencia,
                            'instituicaoResposta': True,
                            'acao': 'Desbloquear valor',
                            'valor': saldo_f,
                        })
                        res['desbloqueado'] += saldo_f

        if not desdobramentos:
            if log:
                logger.info('[SISBAJUD][API] Ordem %s sem pendências para desdobrar', oid)
            res['ok'] = True
            return res

        payload = {
            'cpfJuiz': juiz_cpf,
            'nomeJuiz': juiz_nome,
            'hashControleEntidade': oj.get('hashControleEntidade'),
            'codProcessoAlteracao': _formatar_cnj(oj.get('codProcesso')),
            'desdobramentos': desdobramentos,
        }
        if tem_transferencia:
            payload['dadosDepositoOrdemTransferencia'] = dict(dados_deposito or DADOS_DEPOSITO_PADRAO)

        r_post = requests.post(
            '%s/ordem/%s/desdobramentos' % (URL_API_BASE, oid),
            headers=headers,
            json=payload,
            timeout=30,
        )
        if r_post.status_code not in (200, 201, 204):
            res['erro'] = 'POST desdobramentos HTTP %s: %s' % (r_post.status_code, r_post.text[:250])
            if log:
                logger.error('[SISBAJUD][API] Ordem %s: %s', oid, res['erro'])
            return res
        if log:
            logger.info('[SISBAJUD][API] Ordem %s salva via API (%d itens, nao_resp=%d)',
                        oid, len(desdobramentos), res['nao_respostas_canceladas'])
    elif log:
        logger.info('[SISBAJUD][API] Ordem %s já está Aguardando protocolamento — indo direto ao protocolo', oid)

    if protocolar:
        headers_prot = dict(headers)
        headers_prot['cpf'] = cpf_u
        headers_prot['chave'] = senha_u
        r_prot = requests.patch(
            '%s/ordem/%s/desdobramentos/protocolo' % (URL_API_V2, oid),
            headers=headers_prot,
            json={},
            timeout=30,
        )
        if r_prot.status_code not in (200, 201, 204):
            res['erro'] = 'PATCH protocolo HTTP %s: %s' % (r_prot.status_code, r_prot.text[:250])
            if log:
                logger.error('[SISBAJUD][API] Ordem %s: %s', oid, res['erro'])
            return res
        if log:
            logger.info('[SISBAJUD][API] Ordem %s protocolada via API', oid)

    if marcar_lida:
        try:
            requests.put('%s/ordem/%s/lida/true' % (URL_API_BASE, oid), headers=headers, timeout=20)
        except Exception:
            pass

    res['ok'] = True
    return res


def coletar_ordens_nao_resposta_via_api(series, token=None, http_get=None, log=True):
    """Lista todas as ordens (com ou sem bloqueio) das séries que possuem (98) Não-Resposta pendente."""
    if not series:
        return []
    series_lista = series if isinstance(series, list) else (series or {}).get('series') or []
    encontradas = []
    vistos = set()

    for serie in series_lista:
        if not isinstance(serie, dict):
            continue
        id_serie = str(serie.get('id_serie') or serie.get('id') or serie.get('idSerie') or '').strip()
        if not id_serie:
            continue
        detalhes = ler_detalhes_serie_api(id_serie, token=token, http_get=http_get, log=False)
        if not isinstance(detalhes, dict):
            continue
        ordens = detalhes.get('ordensJudiciais') or detalhes.get('ordens') or detalhes.get('listaOrdens') or []
        for ordem in ordens:
            if not isinstance(ordem, dict) or not ordem.get('ordemBloqueio'):
                continue
            oid = str(ordem.get('codOrdemJudicial') or ordem.get('idOrdemJudicial') or ordem.get('id') or '').strip()
            if not oid or oid in vistos:
                continue
            proto = str(ordem.get('protocolo') or ordem.get('numeroProtocolo') or oid)
            qnr = ordem.get('quantidadeNaoRespostas')
            tem_98 = False
            if isinstance(qnr, (int, float)) and qnr > 0:
                tem_98 = True
            elif qnr is None:
                reus = ler_reus_ordem_api(oid, token=token, http_get=http_get, log=False) or []
                for reu in (reus if isinstance(reus, list) else []):
                    for inst in (reu.get('instituicoes') or []):
                        itens = inst.get('itensResposta') or []
                        if itens and '(98)' in str(itens[-1].get('resultado') or ''):
                            tem_98 = True
                            break
                    if tem_98:
                        break
            if tem_98:
                vistos.add(oid)
                encontradas.append({'id_serie': id_serie, 'id_ordem': oid, 'protocolo': proto, 'valor': 0.0})

    if log and encontradas:
        logger.info('[SISBAJUD][API] %d ordem(ns) com (98) Não-Resposta pendente(s) localizada(s)', len(encontradas))
    return encontradas


def processar_series_via_api(series, decisao, token=None, dados_bloqueios=None,
                             protocolar=True, incluir_nao_respostas=True, log=True):
    """Processa todas as ordens com bloqueio E todas as ordens com (98) Não-Resposta 100% via API."""
    tok = _resolver_token(token, log=log)
    if not tok:
        return {'status': 'erro', 'erros': ['token SISBAJUD indisponível'], 'series_processadas': 0, 'ordens_processadas': 0, 'detalhes': {}}

    identidade = _obter_identidade_e_juiz_api(tok, log=log)
    if protocolar and (not identidade[0] or not identidade[1]):
        return {'status': 'erro', 'erros': ['credenciais indisponíveis para protocolar'], 'series_processadas': 0, 'ordens_processadas': 0, 'detalhes': {}}

    tipo_fluxo = (decisao or {}).get('tipo_fluxo', 'DESBLOQUEIO')
    if dados_bloqueios is None and tipo_fluxo != 'NEGATIVO':
        dados_bloqueios = construir_dados_bloqueios_via_api(series, token=tok, log=log)

    ordens_alvo = list((dados_bloqueios or {}).get('ordens_com_bloqueio') or [])
    vistos = {str(o.get('id_ordem')) for o in ordens_alvo if o.get('id_ordem')}

    if incluir_nao_respostas:
        for od_nr in coletar_ordens_nao_resposta_via_api(series, token=tok, log=log):
            oid_nr = str(od_nr.get('id_ordem') or '')
            if oid_nr and oid_nr not in vistos:
                vistos.add(oid_nr)
                ordens_alvo.append(od_nr)

    if not ordens_alvo:
        return {'status': 'concluido', 'erros': [], 'series_processadas': len(series or []), 'ordens_processadas': 0, 'detalhes': {}}

    estrategia = (decisao or {}).get('estrategia') or {}
    usar_parcial = (tipo_fluxo == 'POSITIVO' and estrategia.get('tipo') == 'TRANSFERIR_PARCIAL')
    restante = float(estrategia.get('valor_execucao') or 0.0) if usar_parcial else None

    erros = []
    ordens_ok = 0
    series_ok = set()
    ordens_transferidas = []
    ordens_desbloqueadas = []
    nao_respostas_total = 0

    for item in ordens_alvo:
        oid = item.get('id_ordem')
        proto = item.get('protocolo') or oid
        sid = item.get('id_serie')
        if tipo_fluxo in ('DESBLOQUEIO', 'NEGATIVO'):
            acao = 'DESBLOQUEAR'
            limite = None
        elif usar_parcial:
            if restante is not None and restante > 0.0:
                acao = 'TRANSFERIR_PARCIAL'
                limite = restante
            else:
                acao = 'DESBLOQUEAR'
                limite = None
        else:
            acao = 'TRANSFERIR'
            limite = None

        r_ord = processar_ordem_desdobramento_api(
            oid, acao_bloqueio=acao, token=tok, valor_limite=limite,
            protocolar=protocolar, marcar_lida=True, identidade=identidade, log=log,
        )
        if not r_ord.get('ok'):
            erros.append('Ordem %s (proto %s): %s' % (oid, proto, r_ord.get('erro')))
            continue

        ordens_ok += 1
        nao_respostas_total += int(r_ord.get('nao_respostas_canceladas') or 0)
        if sid:
            series_ok.add(sid)
        if r_ord.get('transferido', 0.0) > 0.0:
            ordens_transferidas.append({'id_ordem': oid, 'protocolo': proto, 'serie': sid, 'valor': r_ord['transferido']})
            if usar_parcial and restante is not None:
                restante = max(0.0, round(restante - r_ord['transferido'], 2))
        if r_ord.get('desbloqueado', 0.0) > 0.0:
            ordens_desbloqueadas.append({'id_ordem': oid, 'protocolo': proto, 'serie': sid, 'valor': r_ord['desbloqueado']})

    return {
        'status': 'concluido' if not erros else 'erro',
        'erros': erros,
        'series_processadas': len(series_ok),
        'ordens_processadas': ordens_ok,
        'nao_respostas_canceladas': nao_respostas_total,
        'detalhes': {
            'ordens_transferidas': ordens_transferidas,
            'ordens_desbloqueadas': ordens_desbloqueadas,
        },
    }


def _http_post(url, headers, payload, timeout):
    import requests
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    return r.status_code, r.text


def _post_json_api(url, token, payload, timeout=30, http_post=None, log=True, tentativas=3):
    import json
    tok = _resolver_token(token, log=log)
    if not tok:
        raise RuntimeError('token SISBAJUD indisponível')
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json', 'Authorization': 'Bearer %s' % tok}
    poster = http_post or _http_post
    ultimo_erro = None
    for tentativa in range(1, max(1, int(tentativas)) + 1):
        try:
            status, texto = poster(url, headers, payload, timeout)
        except Exception as e:
            ultimo_erro = str(e)
            if tentativa < tentativas:
                continue
            raise RuntimeError('POST %s falhou: %s' % (url, ultimo_erro))
        if status in (200, 201, 204):
            try:
                return json.loads(texto) if texto else {}
            except Exception:
                return {'status': status, 'texto': texto}
        ultimo_erro = 'HTTP %s: %s' % (status, (texto or '')[:250])
        if status not in (429, 500, 502, 503, 504) or tentativa >= tentativas:
            raise RuntimeError('POST %s falhou (%s)' % (url, ultimo_erro))
    raise RuntimeError('POST %s falhou (%s)' % (url, ultimo_erro))


def _patch_json_api(url, token, payload, cpf=None, chave=None, timeout=30, log=True):
    import json
    import requests
    tok = _resolver_token(token, log=log)
    if not tok:
        raise RuntimeError('token SISBAJUD indisponível')
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json',
               'Authorization': 'Bearer %s' % tok, 'cpf': cpf or '', 'chave': chave or ''}
    r = requests.patch(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code not in (200, 201, 204):
        raise RuntimeError('PATCH %s falhou (HTTP %s): %s' % (url, r.status_code, (r.text or '')[:250]))
    try:
        return json.loads(r.text) if r.text else {}
    except Exception:
        return {'status': r.status_code, 'texto': r.text}


def _valor_bloqueio_float(valor):
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor or '').strip().replace('R$', '').replace(' ', '')
    if ',' in texto and '.' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif ',' in texto:
        texto = texto.replace(',', '.')
    try:
        return float(texto or 0)
    except Exception:
        return 0.0


def _dados_sem_calculo(dados_processo):
    """Considera o valor sentinela 33,33 inseguro para protocolo automático."""
    dados = dados_processo if isinstance(dados_processo, dict) else {}
    divida = dados.get('divida') if isinstance(dados.get('divida'), dict) else {}
    valor = _valor_bloqueio_float(divida.get('valor'))
    return (str(dados.get('pendencia') or '').strip().lower() == 'sem_calculo'
            or not math.isfinite(valor) or valor <= 0 or valor == 33.33)


def _numero_por_extenso_br(numero):
    unidades = ['zero', 'um', 'dois', 'tres', 'quatro', 'cinco', 'seis', 'sete', 'oito', 'nove',
                'dez', 'onze', 'doze', 'treze', 'quatorze', 'quinze', 'dezesseis', 'dezessete', 'dezoito', 'dezenove']
    dezenas = ['', '', 'vinte', 'trinta', 'quarenta', 'cinquenta', 'sessenta', 'setenta', 'oitenta', 'noventa']
    centenas = ['', 'cem', 'duzentos', 'trezentos', 'quatrocentos', 'quinhentos', 'seiscentos', 'setecentos', 'oitocentos', 'novecentos']

    def ate_999(n):
        if n < 20:
            return unidades[n]
        partes = []
        c, resto = divmod(n, 100)
        if c:
            partes.append('cem' if n == 100 else centenas[c])
        d, u = divmod(resto, 10)
        if d:
            partes.append(dezenas[d])
        if u:
            partes.append(unidades[u])
        return ' e '.join(partes)

    def ate_milhoes(n):
        if n < 1000:
            return ate_999(n)
        partes = []
        milhoes, resto = divmod(n, 1000000)
        milhares, resto = divmod(resto, 1000)
        if milhoes:
            partes.append(('um milhao' if milhoes == 1 else ate_999(milhoes) + ' milhoes'))
        if milhares:
            partes.append(('mil' if milhares == 1 else ate_999(milhares) + ' mil'))
        if resto:
            partes.append(ate_999(resto))
        return ' e '.join(partes)

    if numero == 0:
        return 'zero'
    if numero < 1000000:
        return ate_milhoes(numero)
    bilhoes, resto = divmod(numero, 1000000000)
    partes = [ate_milhoes(bilhoes) + (' bilhao' if bilhoes == 1 else ' bilhoes')]
    if resto:
        partes.append(ate_milhoes(resto))
    return ' e '.join(partes)


def _valor_por_extenso_br(valor):
    total = round(float(valor or 0) * 100)
    reais, centavos = divmod(total, 100)
    texto_reais = _numero_por_extenso_br(reais) + (' real' if reais == 1 else ' reais')
    if centavos:
        texto_cent = _numero_por_extenso_br(centavos) + (' centavo' if centavos == 1 else ' centavos')
        return '(%s e %s)' % (texto_reais, texto_cent)
    return '(%s)' % texto_reais


def _epoch_ms_br(dt):
    return str(int(dt.timestamp() * 1000))


_ORDINAIS_RECLAMADA = {
    'primeira': 1, 'primeiro': 1, '1a': 1, '1o': 1,
    'segunda': 2, 'segundo': 2, '2a': 2, '2o': 2,
    'terceira': 3, 'terceiro': 3, '3a': 3, '3o': 3,
    'quarta': 4, 'quarto': 4, '4a': 4, '4o': 4,
    'quinta': 5, 'quinto': 5, '5a': 5, '5o': 5,
    'sexta': 6, 'sexto': 6, '6a': 6, '6o': 6,
    'setima': 7, 'setimo': 7, '7a': 7, '7o': 7,
    'oitava': 8, 'oitavo': 8, '8a': 8, '8o': 8,
    'nona': 9, 'nono': 9, '9a': 9, '9o': 9,
    'decima': 10, 'decimo': 10, '10a': 10, '10o': 10,
}


def _normalizar_obs_teimosinha(texto):
    import unicodedata
    bruto = str(texto or '').replace('ª', 'a').replace('º', 'o')
    sem_acento = ''.join(
        ch for ch in unicodedata.normalize('NFKD', bruto)
        if not unicodedata.combining(ch)
    )
    return re.sub(r'\s+', ' ', sem_acento.lower()).strip()


def _extrair_indices_reclamadas(trecho):
    indices = []
    tokens = re.findall(r'\b(?:10|[1-9])[ao]?\b|\b(?:primeir|segund|terceir|quart|quint|sext|setim|oitav|non|decim)[ao]s?\b', trecho)
    for tok in tokens:
        base = tok[:-1] if tok.endswith('s') and tok[:-1] in _ORDINAIS_RECLAMADA else tok
        val = _ORDINAIS_RECLAMADA.get(base)
        if val is None and base.isdigit():
            n = int(base)
            if 1 <= n <= 10:
                val = n
        if val is not None and val not in indices:
            indices.append(val)
    return indices


def interpretar_observacao_teimosinha(observacao):
    """Analisa observação GIGS de teimosinha para decidir protocolo e filtro de reclamadas.

    Retorna dict:
      - `regra_direta` (bool): True somente se não há parâmetro extra além de teimosinha/t2 e prazo (30/60).
      - `protocolar` (bool): True apenas quando `regra_direta` é True; caso contrário False (salva + certidão sem assinar).
      - `indices_incluir` (list[int] | None): posições 1-based das reclamadas-alvo (None = todas).
      - `indices_excluir` (list[int]): posições 1-based das reclamadas excluídas.
      - `resto` (str): trecho extra normalizado além da regra direta.
      - `motivo` (str): resumo legível da regra aplicada.
    """
    obs_norm = _normalizar_obs_teimosinha(observacao)
    if not obs_norm:
        return {
            'regra_direta': True, 'protocolar': True,
            'indices_incluir': None, 'indices_excluir': [],
            'resto': '', 'motivo': 'regra_direta',
        }

    # Tudo o que vier antes de teimosinha/t2 (ex.: "SILAS - Teimosinha", "xs - ...") não conta como parâmetro extra.
    m_kw = re.search(r'\b(?:teimosinha|t2)\b', obs_norm)
    resto = obs_norm[m_kw.start():] if m_kw else obs_norm
    # Remove tokens estritamente da regra direta (teimosinha/t2 + prazo 30/60 e suas variações).
    for pad in (
        r'\b(?:xs\s+)?(?:teimosinha|t2)\b',
        r'\b(?:sessenta|trinta|60|30)\s*(?:dias?|d)\b',
        r'\b(?:sessenta|trinta|60|30)\b',
    ):
        resto = re.sub(pad, ' ', resto)
    resto = re.sub(r'[\-_/:().,;+]+', ' ', resto)
    resto = re.sub(r'\b(?:de|da|do|das|dos)\b', ' ', resto)
    resto = re.sub(r'\s+', ' ', resto).strip()

    if not resto:
        return {
            'regra_direta': True, 'protocolar': True,
            'indices_incluir': None, 'indices_excluir': [],
            'resto': '', 'motivo': 'regra_direta',
        }

    # Qualquer texto extra desliga protocolo automático (vai até salvamento + certidão).
    indices_incluir = None
    indices_excluir = []
    alvo_autor = bool(re.search(r'\b(?:autor|autora|reclamante)\b', resto))
    motivo = 'alvo_autor' if alvo_autor else 'parametro_extra_generico'

    eh_exclusao = bool(re.search(
        r'\b(?:menos|exceto|excluir|excluindo|sem|fora|retirar|nao\s+(?:contra|incluir))\b'
        r'|\b(?:falid[ao]s?|falencia|massa\s+falida|recuperacao\s+judicial)\b',
        resto,
    ))
    eh_inclusao = bool(re.search(r'\b(?:apenas|somente|so|contra)\b', resto))

    if alvo_autor:
        motivo = 'alvo_autor'
    elif eh_exclusao:
        indices_excluir = _extrair_indices_reclamadas(resto)
        motivo = f'excluir_reclamadas:{indices_excluir}' if indices_excluir else 'exclusao_sem_indice'
    elif eh_inclusao:
        indices_incluir = _extrair_indices_reclamadas(resto) or None
        motivo = f'apenas_reclamadas:{indices_incluir}' if indices_incluir else 'inclusao_sem_indice'
    else:
        # Ex.: "teimosinha sessenta dias 1 2" -> resto = "1 2" (ou "1 e 2", "1a e 2a reclamadas")
        so_indices = re.sub(
            r'\b(?:10|[1-9])[ao]?\b|\b(?:primeir|segund|terceir|quart|quint|sext|setim|oitav|non|decim)[ao]s?\b'
            r'|\b(?:reclamad[ao]s?|executad[ao]s?|reus?|res?|e|a|as|o|os)\b',
            ' ',
            resto,
        )
        so_indices = re.sub(r'\s+', ' ', so_indices).strip()
        if not so_indices:
            cand = _extrair_indices_reclamadas(resto)
            if cand:
                indices_incluir = cand
                motivo = f'apenas_reclamadas:{indices_incluir}'

    return {
        'regra_direta': False,
        'protocolar': False,
        'alvo_autor': alvo_autor,
        'indices_incluir': indices_incluir,
        'indices_excluir': indices_excluir,
        'resto': resto,
        'motivo': motivo,
    }


def filtrar_reus_teimosinha(reus, regra):
    """Filtra lista de réus (1-based) conforme `interpretar_observacao_teimosinha`."""
    lista = list(reus or [])
    if not regra:
        return lista
    incluir = regra.get('indices_incluir')
    excluir = set(regra.get('indices_excluir') or [])
    if incluir is None and not excluir:
        return lista
    incluir_set = set(incluir) if incluir is not None else None
    filtrados = []
    for idx, reu in enumerate(lista, start=1):
        if incluir_set is not None and idx not in incluir_set:
            continue
        if idx in excluir:
            continue
        filtrados.append(reu)
    return filtrados


def _chave_relacionamento(reu):
    digitos = ''.join(ch for ch in str((reu or {}).get('cpfcnpj') or '') if ch.isdigit())
    if len(digitos) == 14:
        return digitos[:8]
    return digitos


_RE_FALENCIA_RJ = re.compile(
    r'\b(?:falid[ao]s?|falencia|massa\s+falida|recuperacao\s+judicial)\b',
    re.IGNORECASE,
)


def _norm_simples(texto):
    import unicodedata
    s = unicodedata.normalize('NFKD', str(texto or ''))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', s).strip().lower()


def _eh_falencia_ou_rj(reu, dados_api=None):
    """Detecta indício de falência ou recuperação judicial pelo nome da parte ou resposta da API SISBAJUD."""
    nome = _norm_simples((reu or {}).get('nome') or '')
    if nome and _RE_FALENCIA_RJ.search(nome):
        return True
    if isinstance(dados_api, dict):
        for flag in ('recuperacaoJudicial', 'emRecuperacaoJudicial', 'falencia', 'falido', 'massaFalida'):
            if dados_api.get(flag) is True:
                return True
        for campo in ('nomeExecutado', 'situacao', 'descricaoSituacao', 'status', 'mensagem', 'motivo'):
            val = _norm_simples(dados_api.get(campo) or '')
            if val and _RE_FALENCIA_RJ.search(val):
                return True
    return False


def _formatar_lista_nomes_pt(nomes):
    """Formata ['A', 'B', 'C'] -> 'A, B e C'."""
    limpos = [str(n).strip() for n in (nomes or []) if str(n or '').strip()]
    if not limpos:
        return ''
    if len(limpos) == 1:
        return limpos[0]
    return ', '.join(limpos[:-1]) + ' e ' + limpos[-1]


def _montar_certidao_sem_alvos(nomes_falencia, nomes_sem_relacionamento):
    """Monta texto da certidão final (sem protocolo) quando não sobra nenhuma parte para a minuta."""
    fal = [str(n).strip() for n in (nomes_falencia or []) if str(n or '').strip()]
    sr = [str(n).strip() for n in (nomes_sem_relacionamento or []) if str(n or '').strip()]

    trechos = []
    if fal:
        lista_fal = _formatar_lista_nomes_pt(fal)
        if len(fal) == 1:
            trechos.append(f'a empresa {lista_fal} está em falência/recuperação judicial')
        else:
            trechos.append(f'as empresas {lista_fal} estão em falência/recuperação judicial')
    if sr:
        lista_sr = _formatar_lista_nomes_pt(sr)
        if len(sr) == 1:
            trechos.append(f'a parte {lista_sr} não tem relacionamentos bancários ativos')
        else:
            trechos.append(f'as partes {lista_sr} não têm relacionamentos bancários ativos')

    if not trechos:
        return (
            'Em tentativa de criar a minuta no SISBAJUD, não foi possível a conclusão '
            'pois não há partes aptas com relacionamentos bancários ativos.'
        )
    return (
        'Em tentativa de criar a minuta no SISBAJUD, não foi possível a conclusão pois '
        + ' e '.join(trechos)
        + '.'
    )


def _lista_executados_via_api(dados_processo, token, cpf_operador, valor_bloqueio, http_get=None, log=True):
    reus = (dados_processo or {}).get('reu') or []
    valor_txt = '%.2f' % valor_bloqueio
    extenso = _valor_por_extenso_br(valor_bloqueio)
    executados = []
    descartados = []
    for reu in reus[:10]:
        nome_reu = str((reu or {}).get('nome') or '').strip()
        doc_reu = str((reu or {}).get('cpfcnpj') or '').strip()
        if _eh_falencia_ou_rj(reu):
            if log:
                logger.info('[SISBAJUD][API] Reu %s em falência/recuperação judicial — descartado da minuta', nome_reu)
            descartados.append({'nome': nome_reu, 'cpfcnpj': doc_reu, 'motivo': 'falencia_rj'})
            continue
        chave = _chave_relacionamento(reu)
        if not chave:
            continue
        url = '%s/relacionamento/ativo/%s?cpfUsuarioSolicitante=%s' % (URL_API_BASE, chave, cpf_operador)
        dados = _get_json_api(url, token=token, http_get=http_get, log=log)
        if not isinstance(dados, dict):
            descartados.append({'nome': nome_reu, 'cpfcnpj': doc_reu, 'motivo': 'sem_relacionamento'})
            continue
        if _eh_falencia_ou_rj(reu, dados):
            if log:
                logger.info('[SISBAJUD][API] Reu %s em falência/recuperação judicial (API) — descartado da minuta', nome_reu)
            descartados.append({
                'nome': str(dados.get('nomeExecutado') or nome_reu).strip(),
                'cpfcnpj': doc_reu,
                'motivo': 'falencia_rj',
            })
            continue
        contas = dados.get('contas') or []
        if not contas:
            if log:
                logger.info('[SISBAJUD][API] Reu %s sem contas — descartado da minuta', nome_reu)
            descartados.append({
                'nome': str(dados.get('nomeExecutado') or nome_reu).strip(),
                'cpfcnpj': doc_reu,
                'motivo': 'sem_relacionamento',
            })
            continue
        tipo_pessoa = 'CNPJ' if len(''.join(ch for ch in doc_reu if ch.isdigit())) == 14 else 'CPF'
        executados.append({
            'nomeExecutado': dados.get('nomeExecutado') or nome_reu,
            'tipoPessoa': dados.get('tipoPessoa') or tipo_pessoa,
            'quantidadeRelacionamentos': dados.get('quantidadeRelacionamentos') or len(contas),
            'possuiContaUnica': bool(dados.get('possuiContaUnica')),
            'contas': contas,
            'pessoaAtivaOuRegular': bool(dados.get('pessoaAtivaOuRegular', True)),
            'cnpjSucessora': dados.get('cnpjSucessora'),
            'cpfCnpjExecutado': ''.join(ch for ch in doc_reu if ch.isdigit()),
            'cpfCnpjFormatado': doc_reu,
            'quantidadeAlcancados': len(contas),
            'contaSalario': False,
            'valorAplicado': valor_txt,
            'valorAplicadoPorExtenso': extenso,
        })
    return executados, descartados


def _identidade_minuta_api(token, codigo_orgao, http_get=None, log=True):
    import base64
    import json
    cpf_operador = ''
    nome_operador = ''
    try:
        partes = str(token or '').split('.')
        if len(partes) >= 2:
            pad = '=' * (-len(partes[1]) % 4)
            payload_jwt = json.loads(base64.urlsafe_b64decode(partes[1] + pad).decode('utf-8'))
            cpf_operador = ''.join(ch for ch in str(payload_jwt.get('preferred_username') or payload_jwt.get('cpf') or '') if ch.isdigit())
            nome_operador = str(payload_jwt.get('name') or payload_jwt.get('nome') or '').strip()
    except Exception:
        pass

    cpf_usuario_api, _, juiz_cpf, juiz_nome = _obter_identidade_e_juiz_api(token, log=log)
    if not cpf_operador:
        cpf_operador = ''.join(ch for ch in str(cpf_usuario_api or '') if ch.isdigit())
    if not nome_operador and cpf_operador and codigo_orgao:
        usuarios = _get_json_api(
            '%s/usuario-cnj?codigoOrgao=%s&codigosPerfisCNJ=337' % (URL_API_BASE, codigo_orgao),
            token=token, http_get=http_get, log=log,
        ) or []
        for usuario in (usuarios if isinstance(usuarios, list) else []):
            if ''.join(ch for ch in str(usuario.get('cpf') or '') if ch.isdigit()) == cpf_operador:
                nome_operador = str(usuario.get('nome') or '').strip()
                break
    return cpf_operador, nome_operador, juiz_cpf, juiz_nome


def minuta_bloqueio_via_api(driver=None, dados_processo=None, driver_pje=None, log=True,
                            prazo_dias=None, token=None, http_get=None, http_post=None,
                            protocolar=False, observacao=''):
    """Cria as DUAS minutas de bloqueio via API (POST /v1/ordem/minuta), sem juntada no PJe.

    Replica a lógica de `minuta_bloqueio_amanha` (DOM): 1ª minuta imediata e 2ª
    agendada para o próximo dia útil, com repetição até hoje + prazo + 1 dia.
    Termina gerando o relatório consolidado (não executa juntada/GIGS no PJe).
    """
    from datetime import datetime, timedelta

    resultado = {
        'status': 'pendente',
        'minuta_1': None,
        'minuta_2': None,
        'juntada_executada': False,
        'erros': [],
    }

    if dados_processo is None:
        try:
            if driver_pje:
                from Fix.extracao import extrair_dados_processo
                dados_processo = extrair_dados_processo(driver_pje)
            else:
                from browser_quarantine.sisb.core import carregar_dados_processo
                dados_processo = carregar_dados_processo()
        except Exception as e:
            resultado['status'] = 'erro'
            resultado['erros'].append('Erro ao extrair/carregar dados do processo: %s' % e)
            return resultado

    if not dados_processo:
        resultado['status'] = 'erro'
        resultado['erros'].append('Dados do processo inválidos ou insuficientes')
        return resultado

    numero_processo = _numero_processo(dados_processo)
    if not numero_processo:
        resultado['status'] = 'erro'
        resultado['erros'].append('Número do processo não identificado')
        return resultado

    divida = dados_processo.get('divida', {}) if isinstance(dados_processo.get('divida', {}), dict) else {}
    valor_bloqueio = _valor_bloqueio_float(divida.get('valor'))
    if not math.isfinite(valor_bloqueio) or valor_bloqueio <= 0:
        valor_bloqueio = 33.33
    sem_calculo = _dados_sem_calculo(dados_processo)
    if sem_calculo:
        if protocolar:
            logger.warning('[SISBAJUD][API] Sem cálculo ou valor padrão 33,33 — protocolo e assinatura desativados; minuta para conferência')
        protocolar = False
    resultado['protocolar'] = bool(protocolar)
    if sem_calculo:
        resultado['pendencia'] = 'sem_calculo'

    if prazo_dias is None:
        prazo_dias = 30
    if prazo_dias not in (0, 1, 30, 60):
        prazo_dias = 30

    tok = _resolver_token(token, driver=driver, log=log)
    if not tok:
        resultado['status'] = 'erro'
        resultado['erros'].append('token SISBAJUD indisponível')
        return resultado

    sisb = dados_processo.get('sisbajud', {}) if isinstance(dados_processo.get('sisbajud', {}), dict) else {}
    vara_txt = str(sisb.get('vara', '30006') or '30006')
    codigo_orgao = ''.join(ch for ch in vara_txt if ch.isdigit())[:5] or '30006'
    cpf_operador, nome_operador, juiz_cpf, juiz_nome = _identidade_minuta_api(tok, codigo_orgao, http_get=http_get, log=log)
    if not cpf_operador or not juiz_cpf:
        resultado['status'] = 'erro'
        resultado['erros'].append('identidade/juiz SISBAJUD não resolvidos via API')
        return resultado
    if not nome_operador:
        nome_operador = juiz_nome

    tipos_acao = _get_json_api('%s/tipo-acao/' % URL_API_BASE, token=tok, http_get=http_get, log=log) or []
    tipo_acao = 3
    for item in (tipos_acao if isinstance(tipos_acao, list) else []):
        if 'trabalhista' in str(item.get('descricao') or '').lower():
            try:
                tipo_acao = int(item.get('codigo') or tipo_acao)
            except Exception:
                pass
            break

    autor = (dados_processo.get('autor') or [{}])[0] if dados_processo.get('autor') else (dados_processo.get('reu') or [{}])[0]
    cpf_cnpj_autor = ''.join(ch for ch in str(autor.get('cpfcnpj') or '') if ch.isdigit())
    nome_autor = str(autor.get('nome') or '').strip()

    lista_executados, descartados = _lista_executados_via_api(dados_processo, tok, cpf_operador, valor_bloqueio, http_get=http_get, log=log)

    nomes_falencia = []
    nomes_sem_relacionamento = []
    for r_fal in (dados_processo.get('_reus_excluidos_falencia') or []):
        nm = str((r_fal.get('nome') if isinstance(r_fal, dict) else r_fal) or '').strip()
        if nm and nm not in nomes_falencia:
            nomes_falencia.append(nm)
    for d_item in descartados:
        if isinstance(d_item, dict):
            nm = str(d_item.get('nome') or '').strip()
            mot = d_item.get('motivo')
            if not nm:
                continue
            if mot == 'falencia_rj':
                if nm not in nomes_falencia:
                    nomes_falencia.append(nm)
            else:
                if nm not in nomes_sem_relacionamento:
                    nomes_sem_relacionamento.append(nm)

    resultado['falencia_rj'] = nomes_falencia
    resultado['sem_relacionamento'] = nomes_sem_relacionamento

    if not lista_executados:
        certidao_sem_alvos = _montar_certidao_sem_alvos(nomes_falencia, nomes_sem_relacionamento)
        resultado['relatorio_consolidado'] = certidao_sem_alvos
        resultado['sem_alvos'] = True
        resultado['protocolos'] = {}
        if log:
            logger.info('[SISBAJUD][API] Nenhum alvo apto para minuta — gerando certidão sem protocolo: %s', certidao_sem_alvos)
        try:
            from atos.anexos import salvar_conteudo_clipboard
            salvar_conteudo_clipboard(
                conteudo=certidao_sem_alvos,
                numero_processo=numero_processo,
                tipo_conteudo='sisbajud_minuta',
                debug=log,
            )
        except Exception as e_clip:
            if log:
                logger.info('[SISBAJUD][API] Aviso: erro ao salvar certidão sem alvos no clipboard: %s', e_clip)

        if driver_pje:
            try:
                from atos.anexos import anex_sisbconsulta
                if log:
                    logger.info('[SISBAJUD][API] Executando juntada da certidão sem alvos no PJe (modelo xteim)...')
                juntada_ok = anex_sisbconsulta(driver_pje, numero_processo, debug=log, modelo='xteim')
                resultado['juntada_executada'] = bool(juntada_ok)
                if juntada_ok:
                    try:
                        from atos.wrappers_utils import executar_visibilidade_sigilosos_se_necessario
                        resultado['visibilidade_certidao_sigilosa'] = bool(
                            executar_visibilidade_sigilosos_se_necessario(driver_pje, True, debug=log))
                    except Exception:
                        pass
            except Exception as e_junt:
                resultado['erros'].append('Erro na juntada PJE (sem alvos): %s' % e_junt)
                if log:
                    logger.info('[SISBAJUD][API] Erro ao executar juntada sem alvos: %s', e_junt)

        resultado['status'] = 'concluido'
        return resultado

    from browser_quarantine.sisb.processamento.minutas_campos import calcular_data_protocolo, calcular_prazo_gigs_dias_corridos
    offset_m1 = 0
    data_limite_repeticao = _epoch_ms_br(datetime.now() + timedelta(days=(60 if prazo_dias == 60 else 30) + 1))
    gigs_dias, data_protocolo_1 = calcular_prazo_gigs_dias_corridos(prazo_dias, offset_primeiro_protocolo=offset_m1)
    data_protocolo_2 = calcular_data_protocolo(datetime.now(), agendar_offset=offset_m1 + 1)

    docs_exec_set = {''.join(ch for ch in str(ex.get('cpfCnpjExecutado') or '') if ch.isdigit()) for ex in lista_executados}
    if cpf_cnpj_autor and cpf_cnpj_autor in docs_exec_set:
        reus_pool = list(dados_processo.get('_reus_orig') or dados_processo.get('reu') or [])
        rec_subst = next(
            (r for r in reus_pool if ''.join(ch for ch in str((r or {}).get('cpfcnpj') or '') if ch.isdigit()) not in docs_exec_set),
            reus_pool[0] if reus_pool else None,
        )
        if isinstance(rec_subst, dict):
            doc_s = ''.join(ch for ch in str(rec_subst.get('cpfcnpj') or '') if ch.isdigit())
            if doc_s:
                cpf_cnpj_autor = doc_s
                nome_autor = str(rec_subst.get('nome') or '').strip()

    base_payload = {
        'ordemSigilosa': False,
        'cpfUsuarioOperador': cpf_operador,
        'nomeUsuarioOperador': nome_operador,
        'tipoOrdem': 1,
        'nomeTribunal': 'Tribunal Regional do Trabalho da 2ª Região',
        'codProcesso': numero_processo,
        'tipoAcao': tipo_acao,
        'cpfCnpjAutor': cpf_cnpj_autor,
        'nomeAutor': nome_autor,
        'codJuiz': juiz_cpf,
        'nomeJuiz': juiz_nome,
        'codAssessor': cpf_operador,
        'nomeAssessor': nome_operador,
        'codigoOrgaoCnj': codigo_orgao,
        'tipoValorBloqueio': 2,
        'valorBloqueioSolidario': '%.2f' % valor_bloqueio,
        'repeticaoProgramada': True,
        'dataLimiteRepeticao': data_limite_repeticao,
        'listaExecutados': [
            {k: v for k, v in ex.items() if k != 'cpfCnpjFormatado'}
            for ex in lista_executados
        ],
    }

    ordens = [
        ('minuta_1', False, None, data_protocolo_1),
        ('minuta_2', True, _epoch_ms_br(datetime.combine(data_protocolo_2, datetime.min.time())), data_protocolo_2),
    ]
    for chave, agendada, data_programada, data_protocolo in ordens:
        payload = dict(base_payload)
        payload['bloqueioProgramado'] = bool(agendada)
        payload['dataProgramadaEnvio'] = data_programada
        try:
            resposta = _post_json_api('%s/ordem/minuta' % URL_API_BASE, tok, payload, http_post=http_post, log=log)
        except Exception as e:
            resultado['erros'].append('%s: %s' % (chave, e))
            resultado[chave] = {'prazo_dias': prazo_dias, 'salva': False, 'data_protocolo': data_protocolo.strftime('%d/%m/%Y')}
            continue
        resultado[chave] = {
            'prazo_dias': prazo_dias,
            'salva': True,
            'codigo_minuta': resposta.get('codigoMinuta') if isinstance(resposta, dict) else None,
            'hash_controle_entidade': resposta.get('hashControleEntidade') if isinstance(resposta, dict) else None,
            'data_protocolo': data_protocolo.strftime('%d/%m/%Y'),
        }
        if log:
            logger.info('[SISBAJUD][API] %s salva via API (codigo=%s, data_prevista=%s)',
                        chave, resultado[chave].get('codigo_minuta'), data_protocolo.strftime('%d/%m/%Y'))

    if not (resultado.get('minuta_1') or {}).get('salva') and not (resultado.get('minuta_2') or {}).get('salva'):
        resultado['status'] = 'erro'
        return resultado

    protocolos = {}
    if protocolar:
        minutas = {chave: resultado.get(chave) or {} for chave in ('minuta_1', 'minuta_2')}
        itens_protocolo = [
            {'idMinuta': info['codigo_minuta'], 'hashControleEntidade': info.get('hash_controle_entidade')}
            for info in minutas.values()
            if info.get('salva') and info.get('codigo_minuta') and info.get('hash_controle_entidade')
        ]
        if len(itens_protocolo) == len(minutas):
            try:
                cpf_u, senha_u, _, _ = _obter_identidade_e_juiz_api(tok, log=log)
                if not cpf_u or not senha_u:
                    raise RuntimeError('CPF ou senha SISBAJUD indisponível para protocolar')
                resultado['protocolo_resposta'] = _patch_json_api(
                    '%s/ordem/protocolo-resposta' % URL_API_V2, tok, itens_protocolo,
                    cpf=cpf_u, chave=senha_u, log=log,
                )
            except Exception as e_prot:
                resultado['erros'].append('Erro ao solicitar protocolo via API: %s' % e_prot)
                if log:
                    logger.warning('[SISBAJUD][API] Falha ao solicitar protocolo: %s', e_prot)

        # Após protocolar, o identificador deixa de ser minuta e passa a ordem.
        # Mesmo após erro de rede, consulte: o servidor pode ter efetivado o PATCH.
        resposta_protocolo = resultado.get('protocolo_resposta')
        protocolos = _protocolos_minutas_na_resposta(resposta_protocolo, minutas)
        if log:
            logger.info('[SISBAJUD][API] Resposta de protocolamento: tipo=%s itens=%s confirmados=%d/%d',
                        type(resposta_protocolo).__name__,
                        len(resposta_protocolo) if isinstance(resposta_protocolo, list) else 'n/a',
                        len(protocolos), len(minutas))
        if len(protocolos) != len(minutas):
            protocolos.update(_protocolos_minutas_nas_series(
                numero_processo, minutas, tok, http_get=http_get, log=log,
            ))
        for chave, protocolo in protocolos.items():
            minutas[chave]['protocolo'] = protocolo
        resultado['protocolos'] = protocolos
        if len(protocolos) != len(minutas):
            resultado['status'] = 'pendente_conferencia'
            resultado['erros'].append(
                'Protocolo não confirmado para todas as minutas; conferir IDs antes de qualquer repetição.'
            )
            logger.error('[SISBAJUD][API] Protocolos confirmados %s; conferência manual obrigatória; não recriar minutas', protocolos)
            return resultado
        if log:
            logger.info('[SISBAJUD][API] Protocolos das minutas confirmados: %s', protocolos)

    def _fmt_doc_rel(doc_str):
        nums = ''.join(ch for ch in str(doc_str or '') if ch.isdigit())
        if len(nums) == 11:
            return f'{nums[:3]}.{nums[3:6]}.{nums[6:9]}-{nums[9:]}'
        if len(nums) == 14:
            return f'{nums[:2]}.{nums[2:5]}.{nums[5:8]}/{nums[8:12]}-{nums[12:]}'
        return str(doc_str or '').strip()

    def _fmt_brl_rel(val):
        try:
            s = f'{float(val):,.2f}'
            return 'R$ ' + s.replace(',', 'X').replace('.', ',').replace('X', '.')
        except Exception:
            return 'R$ %.2f' % val

    data_limite_txt = datetime.fromtimestamp(int(data_limite_repeticao) / 1000).strftime('%d/%m/%Y')
    valor_exibicao = '(ver planilha mais recente)' if sem_calculo else _fmt_brl_rel(valor_bloqueio)
    protocolo_campo = protocolos.get('minuta_1') or ''
    if protocolos.get('minuta_1') and protocolos.get('minuta_2'):
        protocolo_campo = '%s e %s' % (protocolos['minuta_1'], protocolos['minuta_2'])

    pStyle = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"'
    titulo_relatorio = (
        'Dados da Teimosinha protocolada:'
        if protocolar
        else 'Dados da Teimosinha salva (sem protocolo/assinatura — conferência manual):'
    )
    linhas_html = [
        f'<p {pStyle}><strong>{titulo_relatorio}</strong></p>',
        f'<p {pStyle}>Número do processo: <strong>{numero_processo}</strong></p>',
        f'<p {pStyle}>Protocolo: <strong>{protocolo_campo}</strong></p>',
        f'<p {pStyle}>Data limite da repetição: <strong>{data_limite_txt}</strong></p>',
        f'<p {pStyle}>Valor do bloqueio: <strong>{valor_exibicao}</strong></p>',
        f'<p {pStyle}><strong>Partes alvo do bloqueio:</strong></p>',
    ]
    for ex in lista_executados:
        nome = (ex.get('nomeExecutado') or '').strip()
        doc_fmt = _fmt_doc_rel(ex.get('cpfCnpjFormatado') or ex.get('cpfCnpjExecutado') or '')
        if nome:
            if doc_fmt:
                linhas_html.append(f'<p {pStyle}><strong>{nome} - {doc_fmt}</strong></p>')
            else:
                linhas_html.append(f'<p {pStyle}><strong>{nome}</strong></p>')

    linhas_html.append(f'<p {pStyle}>Notas:</p>')
    linhas_html.append(f'<p {pStyle}>-Por padrão é consultado CNPJ raiz.</p>')
    if nomes_sem_relacionamento:
        linhas_html.append(
            f'<p {pStyle}>-Excluída(s) da ordem por não ter relacionamento bancário: {", ".join(nomes_sem_relacionamento)}</p>'
        )
    if nomes_falencia:
        linhas_html.append(
            f'<p {pStyle}>-Excluída(s) da ordem por falência/recuperação judicial: {", ".join(nomes_falencia)}</p>'
        )

    consolidado = ''.join(linhas_html)
    resultado['relatorio_consolidado'] = consolidado
    resultado['protocolos'] = protocolos
    try:
        from atos.anexos import salvar_conteudo_clipboard
        salvar_conteudo_clipboard(conteudo=consolidado, numero_processo=numero_processo,
                                  tipo_conteudo='sisbajud_minuta', debug=log)
    except Exception as e_clip:
        if log:
            logger.info('[SISBAJUD][API] Aviso: erro ao salvar relatório no clipboard: %s', e_clip)

    if driver_pje:
        try:
            from atos.anexos import anex_sisbconsulta
            if log:
                logger.info('[SISBAJUD][API] Executando juntada da minuta no PJe (modelo xteim)...')
            juntada_ok = anex_sisbconsulta(driver_pje, numero_processo, debug=log, modelo='xteim')
            resultado['juntada_executada'] = bool(juntada_ok)
            if juntada_ok:
                try:
                    from atos.wrappers_utils import executar_visibilidade_sigilosos_se_necessario
                    resultado['visibilidade_certidao_sigilosa'] = bool(
                        executar_visibilidade_sigilosos_se_necessario(driver_pje, True, debug=log))
                except Exception:
                    pass

                pendencia = 'sem_calculo' if sem_calculo else dados_processo.get('pendencia')
                obs_gigs = 'xs resultado CALC' if pendencia in ('calculo_antigo', 'sem_calculo') else 'xs resultado'
                gigs_str = f'{gigs_dias}/{obs_gigs}'
                resultado['gigs_resultado'] = gigs_str
                try:
                    if log:
                        logger.info(
                            '[SISBAJUD][API] Criando GIGS %s (dias corridos; 1º protocolo=%s)...',
                            gigs_str, data_protocolo_1.strftime('%d/%m/%Y'),
                        )
                    ok_gigs = False
                    try:
                        from pje_api.gigs import criar_gigs_api
                        res_gigs_api = criar_gigs_api(
                            driver_pje, int(gigs_dias), '', obs_gigs,
                            id_processo=numero_processo, dias_corridos=True, log=log,
                        )
                        ok_gigs = bool(res_gigs_api and res_gigs_api.get('ok'))
                    except Exception as e_gapi:
                        if log:
                            logger.info('[SISBAJUD][API] criar_gigs_api falhou (%s) — usando fallback criar_gigs', e_gapi)
                    if not ok_gigs:
                        from Fix.extracao import criar_gigs
                        ok_gigs = bool(criar_gigs(driver_pje, gigs_str, log=log, dias_corridos=True))
                    resultado['gigs_criado'] = bool(ok_gigs)
                    if pendencia == 'sem_calculo':
                        try:
                            from Fix.extracao import criar_comentario
                            if log:
                                logger.info('[SISBAJUD][API] Criando comentário "Bruna - Atualizar"...')
                            criar_comentario(driver_pje, 'Bruna - Atualizar', log=log)
                        except Exception as e_com:
                            if log:
                                logger.info('[SISBAJUD][API] Erro ao criar comentário "Bruna - Atualizar": %s', e_com)
                except Exception as e_gigs:
                    resultado['erros'].append('Erro ao criar GIGS %s: %s' % (gigs_str, e_gigs))
                    if log:
                        logger.info('[SISBAJUD][API] Erro ao criar GIGS %s: %s', gigs_str, e_gigs)
        except Exception as e_junt:
            resultado['erros'].append('Erro na juntada PJE (minuta): %s' % e_junt)
            if log:
                logger.info('[SISBAJUD][API] Erro ao executar juntada da minuta: %s', e_junt)

    if log:
        logger.info('[SISBAJUD][API] Relatório consolidado da minuta de bloqueio gerado (protocolar=%s, juntada=%s)',
                    protocolar, resultado.get('juntada_executada'))
    resultado['status'] = 'concluido'
    return resultado


def minuta_requisicao_informacoes_via_api(
    driver=None,
    dados_processo=None,
    driver_pje=None,
    *,
    solicita_endereco=True,
    solicita_saldo=False,
    solicita_saldo_consolidado=True,
    valor_limite_saldo=None,
    solicita_relacao=False,
    solicita_conta_encerrada=False,
    partes=None,
    protocolar=False,
    token=None,
    http_get=None,
    http_post=None,
    log=True,
):
    """Cria minuta de Requisição de Informações (tipoOrdem=2) via API SISBAJUD.

    Padrão Python:
      - Apenas Endereços (`solicita_endereco=True`, saldo/relação=False)
      - Todo o polo passivo (`dados_processo['reu']`, ou `partes` se informado)
      - Vai até apenas o salvamento (`protocolar=False`), sem protocolar/assinar
      - Gera rascunho de relatório HTML formatado linha por linha para juntada no processo.
    """
    resultado = {
        'status': 'sucesso',
        'tipo_ordem': 2,
        'protocolar': bool(protocolar),
        'minuta': None,
        'protocolo': None,
        'juntada_executada': False,
        'relatorio_consolidado': '',
        'erros': [],
    }

    if dados_processo is None:
        try:
            if driver_pje:
                from Fix.extracao import extrair_dados_processo
                dados_processo = extrair_dados_processo(driver_pje)
            else:
                from browser_quarantine.sisb.core import carregar_dados_processo
                dados_processo = carregar_dados_processo()
        except Exception as e:
            resultado['status'] = 'erro'
            resultado['erros'].append('Erro ao extrair/carregar dados do processo: %s' % e)
            return resultado

    if not dados_processo:
        resultado['status'] = 'erro'
        resultado['erros'].append('Dados do processo inválidos ou insuficientes')
        return resultado

    numero_processo = _numero_processo(dados_processo)
    if not numero_processo:
        resultado['status'] = 'erro'
        resultado['erros'].append('Número do processo não identificado')
        return resultado

    tok = _resolver_token(token, driver=driver, log=log)
    if not tok:
        resultado['status'] = 'erro'
        resultado['erros'].append('Token Bearer SISBAJUD indisponível')
        return resultado

    sisb = dados_processo.get('sisbajud', {}) if isinstance(dados_processo.get('sisbajud', {}), dict) else {}
    vara_txt = str(sisb.get('vara', '30006') or '30006')
    codigo_orgao = ''.join(ch for ch in vara_txt if ch.isdigit())[:5] or '30006'
    cpf_operador, nome_operador, juiz_cpf, juiz_nome = _identidade_minuta_api(tok, codigo_orgao, http_get=http_get, log=log)
    _, senha_operador, _, _ = _obter_identidade_e_juiz_api(tok, log=log)
    if not cpf_operador or not juiz_cpf or not juiz_nome or not codigo_orgao:
        resultado['status'] = 'erro'
        resultado['erros'].append(
            'Dados institucionais ausentes (cpf=%s, juiz=%s, orgao=%s)'
            % (bool(cpf_operador), bool(juiz_cpf), bool(codigo_orgao))
        )
        return resultado
    if not nome_operador:
        nome_operador = juiz_nome

    autores = dados_processo.get('autor') or []
    primeiro_autor = autores[0] if isinstance(autores, list) and autores else {}
    nome_autor = str(primeiro_autor.get('nome') or '').strip()
    cpf_cnpj_autor = ''.join(ch for ch in str(primeiro_autor.get('cpfcnpj') or '') if ch.isdigit())

    reus = list(partes) if partes is not None else list(dados_processo.get('reu') or [])
    if not reus:
        resultado['status'] = 'erro'
        resultado['erros'].append('Nenhum réu informado no processo')
        return resultado

    lista_executados, descartados = _obter_relacionamentos_api(reus, cpf_operador, tok, http_get=http_get, log=log)
    resultado['descartados'] = descartados
    nomes_sem_relacionamento = []
    for d in (descartados or []):
        if isinstance(d, dict) and d.get('motivo') == 'sem_relacionamento':
            nm = str(d.get('nome') or '').strip()
            if nm and nm not in nomes_sem_relacionamento:
                nomes_sem_relacionamento.append(nm)
    resultado['sem_relacionamento'] = nomes_sem_relacionamento

    if not lista_executados:
        resultado['status'] = 'erro'
        resultado['erros'].append('Nenhuma parte com relacionamento bancário ativo para requisição de informações')
        return resultado

    pessoas_pesquisadas = []
    for ex in lista_executados:
        doc_limpo = ''.join(ch for ch in str(ex.get('cpfCnpjExecutado') or '') if ch.isdigit())
        tipo_pessoa = 1 if len(doc_limpo) == 11 else 2
        contas_fmt = []
        for c in (ex.get('contas') or []):
            if not isinstance(c, dict):
                continue
            contas_fmt.append({
                'agencia': c.get('agencia'),
                'numeroConta': c.get('numeroConta'),
                'cnpjInstituicaoFinanceira': c.get('cnpjInstituicaoFinanceira'),
                'nomeInstituicaoFinanceira': c.get('nomeInstituicaoFinanceira'),
                'relacionamentoCCS': c.get('relacionamentoCCS'),
                'ativo': c.get('ativo', True),
            })
        pessoas_pesquisadas.append({
            'cpfCnpjPessoaPesquisada': doc_limpo,
            'nomePessoaPesquisada': (ex.get('nomeExecutado') or '').strip(),
            'tipoPessoaPesquisada': tipo_pessoa,
            'contas': contas_fmt,
        })

    docs_pesq_set = {pp['cpfCnpjPessoaPesquisada'] for pp in pessoas_pesquisadas if pp.get('cpfCnpjPessoaPesquisada')}
    if cpf_cnpj_autor and cpf_cnpj_autor in docs_pesq_set:
        reus_pool = list(dados_processo.get('_reus_orig') or dados_processo.get('reu') or [])
        rec_subst = next(
            (r for r in reus_pool if ''.join(ch for ch in str((r or {}).get('cpfcnpj') or '') if ch.isdigit()) not in docs_pesq_set),
            reus_pool[0] if reus_pool else None,
        )
        if isinstance(rec_subst, dict):
            doc_s = ''.join(ch for ch in str(rec_subst.get('cpfcnpj') or '') if ch.isdigit())
            if doc_s:
                cpf_cnpj_autor = doc_s
                nome_autor = str(rec_subst.get('nome') or '').strip()

    tipo_acao = 1
    try:
        tipo_acao = int(dados_processo.get('tipoAcao') or 1)
    except Exception:
        tipo_acao = 1

    payload = {
        'ordemSigilosa': False,
        'cpfUsuarioOperador': cpf_operador,
        'nomeUsuarioOperador': nome_operador,
        'tipoOrdem': 2,
        'nomeTribunal': 'Tribunal Regional do Trabalho da 2ª Região',
        'codProcesso': numero_processo,
        'tipoAcao': tipo_acao,
        'cpfCnpjAutor': cpf_cnpj_autor,
        'nomeAutor': nome_autor,
        'codJuiz': juiz_cpf,
        'nomeJuiz': juiz_nome,
        'codAssessor': cpf_operador,
        'nomeAssessor': nome_operador,
        'codigoOrgaoCnj': codigo_orgao,
        'solicitaEndereco': bool(solicita_endereco),
        'solicitaSaldo': bool(solicita_saldo),
        'solicitaSaldoConsolidado': bool(solicita_saldo and solicita_saldo_consolidado and not valor_limite_saldo),
        'valorLimiteSaldo': str(valor_limite_saldo).strip() if (solicita_saldo and valor_limite_saldo) else None,
        'solicitaRelacao': bool(solicita_relacao),
        'solicitaContaEncerrada': bool(solicita_conta_encerrada),
        'pessoasPesquisadas': pessoas_pesquisadas,
    }

    try:
        resposta = _post_json_api('%s/ordem/minuta' % URL_API_BASE, tok, payload, http_post=http_post, log=log)
    except Exception as e:
        resultado['status'] = 'erro'
        resultado['erros'].append('Erro ao salvar minuta de requisição de informações via API: %s' % e)
        return resultado

    codigo_minuta = resposta.get('codigoMinuta') if isinstance(resposta, dict) else None
    hash_entidade = resposta.get('hashControleEntidade') if isinstance(resposta, dict) else None
    resultado['minuta'] = {
        'salva': True,
        'codigo_minuta': codigo_minuta,
        'hash_controle_entidade': hash_entidade,
    }
    if log:
        logger.info('[SISBAJUD][API] Minuta de Requisição de Informações salva via API (codigo=%s)', codigo_minuta)

    def _extrair_protocolo_resp(obj):
        if not obj:
            return ''
        if isinstance(obj, list):
            for it in obj:
                p = _extrair_protocolo_resp(it)
                if p:
                    return p
            return ''
        if isinstance(obj, dict):
            for campo in ('protocolo', 'numeroProtocolo', 'codigoProtocolo', 'numero_protocolo', 'protocoloOrdem'):
                if obj.get(campo):
                    return str(obj[campo]).strip()
            for sub in ('content', 'resultado'):
                if obj.get(sub):
                    p = _extrair_protocolo_resp(obj[sub])
                    if p:
                        return p
        m_p = re.search(r'\b(20\d{12,20})\b', str(obj))
        return m_p.group(1) if m_p else ''

    protocolo_campo = ''
    if protocolar and codigo_minuta:
        try:
            itens_protocolo = [{'idMinuta': codigo_minuta, 'hashControleEntidade': hash_entidade}]
            resp_prot = _patch_json_api(
                '%s/ordem/protocolo-resposta' % URL_API_V2, tok, itens_protocolo,
                cpf=cpf_operador, chave=senha_operador, log=log,
            )
            resultado['protocolo_resposta'] = resp_prot
            protocolo_campo = _extrair_protocolo_resp(resp_prot)
            if not protocolo_campo:
                detalhe = _get_json_api('%s/ordem/minuta/%s' % (URL_API_BASE, codigo_minuta),
                                        token=tok, http_get=http_get, log=log) or {}
                protocolo_campo = _extrair_protocolo_resp(detalhe)
            if not protocolo_campo:
                cnj_dig = ''.join(ch for ch in str(numero_processo) if ch.isdigit())
                ordens_resp = _get_json_api(
                    '%s/ordem?pageIndex=0&colunaAtiva=dataProtocolo&ordenacaoAsc=false&codProcesso=%s&tipoOrdemInicial=2'
                    % (URL_API_BASE, cnj_dig),
                    token=tok, http_get=http_get, log=log,
                ) or {}
                protocolo_campo = _extrair_protocolo_resp(ordens_resp)
            if protocolo_campo:
                resultado['protocolo'] = protocolo_campo
                resultado['minuta']['protocolo'] = protocolo_campo
        except Exception as e_prot:
            resultado['erros'].append('Erro ao protocolar minuta de requisição via API: %s' % e_prot)
            if log:
                logger.info('[SISBAJUD][API] Erro ao protocolar minuta de requisição: %s', e_prot)

    def _fmt_doc_req(doc_str):
        nums = ''.join(ch for ch in str(doc_str or '') if ch.isdigit())
        if len(nums) == 11:
            return f'{nums[:3]}.{nums[3:6]}.{nums[6:9]}-{nums[9:]}'
        if len(nums) == 14:
            return f'{nums[:2]}.{nums[2:5]}.{nums[5:8]}/{nums[8:12]}-{nums[12:]}'
        return str(doc_str or '').strip()

    itens_req = []
    if solicita_endereco:
        itens_req.append('Endereços')
    if solicita_saldo:
        itens_req.append('Saldo' + (' (consolidado)' if solicita_saldo_consolidado else ''))
    if solicita_relacao:
        itens_req.append('Relação de agências e contas' + (' (com encerradas)' if solicita_conta_encerrada else ''))
    itens_req_txt = ', '.join(itens_req) if itens_req else 'Endereços'

    pStyle = 'class="corpo" style="font-size:12pt;line-height:1.5;margin-left:0 !important;text-align:justify !important;text-indent:4.5cm;"'
    titulo_rel = 'Dados da Requisição de Informações (SISBAJUD):'
    linhas_html = [
        f'<p {pStyle}><strong>{titulo_rel}</strong></p>',
        f'<p {pStyle}>Número do processo: <strong>{numero_processo}</strong></p>',
        f'<p {pStyle}>Protocolo: <strong>{protocolo_campo}</strong></p>',
        f'<p {pStyle}>Informações requisitadas: <strong>{itens_req_txt}</strong></p>',
        f'<p {pStyle}><strong>Partes pesquisadas:</strong></p>',
    ]
    for pp in pessoas_pesquisadas:
        nome = pp.get('nomePessoaPesquisada') or ''
        doc_fmt = _fmt_doc_req(pp.get('cpfCnpjPessoaPesquisada') or '')
        if nome:
            linhas_html.append(
                f'<p {pStyle}><strong>{nome} - {doc_fmt}</strong></p>' if doc_fmt else f'<p {pStyle}><strong>{nome}</strong></p>'
            )
    linhas_html.append(f'<p {pStyle}>Notas:</p>')
    linhas_html.append(f'<p {pStyle}>-Por padrão é consultado CNPJ raiz.</p>')
    if nomes_sem_relacionamento:
        linhas_html.append(
            f'<p {pStyle}>-Excluída(s) da ordem por não ter relacionamento bancário: {", ".join(nomes_sem_relacionamento)}</p>'
        )

    consolidado = ''.join(linhas_html)
    resultado['relatorio_consolidado'] = consolidado
    try:
        from atos.anexos import salvar_conteudo_clipboard
        salvar_conteudo_clipboard(conteudo=consolidado, numero_processo=numero_processo,
                                  tipo_conteudo='sisbajud_requisicao_dados', debug=log)
    except Exception as e_clip:
        if log:
            logger.info('[SISBAJUD][API] Aviso: erro ao salvar relatório de requisição no clipboard: %s', e_clip)

    if driver_pje:
        try:
            from atos.anexos import anex_sisbconsulta
            if log:
                logger.info('[SISBAJUD][API] Executando juntada do rascunho de requisição de informações no PJe...')
            juntada_ok = anex_sisbconsulta(driver_pje, numero_processo, debug=log, modelo='xteim')
            resultado['juntada_executada'] = bool(juntada_ok)
        except Exception as e_junt:
            resultado['erros'].append('Erro na juntada PJE (requisição dados): %s' % e_junt)
            if log:
                logger.info('[SISBAJUD][API] Erro ao executar juntada de requisição: %s', e_junt)

        obs_inff = ('xs inff %s' % protocolo_campo).strip() if protocolo_campo else 'xs inff'
        resultado['gigs_inff'] = '2,,%s' % obs_inff
        try:
            ok_gigs = False
            try:
                from pje_api.gigs import criar_gigs_api
                r_gigs = criar_gigs_api(driver_pje, 2, '', obs_inff, id_processo=numero_processo, log=log)
                ok_gigs = bool(r_gigs and r_gigs.get('ok'))
            except Exception as e_gapi:
                if log:
                    logger.info('[SISBAJUD][API] criar_gigs_api %s falhou (%s) — fallback criar_gigs', obs_inff, e_gapi)
            if not ok_gigs:
                from Fix.extracao import criar_gigs
                ok_gigs = bool(criar_gigs(driver_pje, '2', '', obs_inff, log=log))
            resultado['gigs_criado'] = bool(ok_gigs)
        except Exception as e_gigs:
            resultado['erros'].append('Erro ao criar GIGS 2,,%s: %s' % (obs_inff, e_gigs))
            if log:
                logger.info('[SISBAJUD][API] Erro ao criar GIGS 2,,%s: %s', obs_inff, e_gigs)

    resultado['status'] = 'concluido'
    return resultado


minuta_endereco_via_api = minuta_requisicao_informacoes_via_api


def processar_ordem_via_api(driver, dados_processo, driver_pje=None, log=True, fechar_driver=True):
    """Ponto de entrada do fluxo `xs resultado`:
      1) API decide e monta o relatório discriminado
      2) Processa TODAS as ordens no SISBAJUD (cancela não-respostas + transfere/desbloqueia + protocola)
         100% via API; só abre o DOM do SISBAJUD como fallback em caso de falha na API.
      3) Depois parte para juntada + despacho no PJe (`_acoes_pje`).
    """
    from browser_quarantine.sisb.core import processar_ordem_sisbajud

    numero = _numero_processo(dados_processo)
    data_limite = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)
    token = _resolver_token(driver=driver, log=log)

    series = ler_series_api(numero, data_limite, token=token, log=log)
    if series is None:
        if log:
            logger.info('[SISBAJUD][API] Sem decisão pela API — seguindo caminho DOM atual')
        return processar_ordem_sisbajud(driver, dados_processo, driver_pje, log, fechar_driver)

    decisao = decidir_fluxo(series, log)
    tipo_fluxo = decisao['tipo_fluxo']

    if log:
        logger.info('[SISBAJUD][API] Fluxo decidido pela API: %s | bloqueado R$ %.2f | a bloquear R$ %.2f',
                    tipo_fluxo, decisao.get('total_bloqueado', 0.0), decisao.get('valor_a_bloquear', 0.0))

    if tipo_fluxo in ('POSITIVO', 'DESBLOQUEIO'):
        dados_bloqueios = None
        relatorio_api = ''
        for tentativa_rel in (1, 2):
            try:
                tok_atual = token if tentativa_rel == 1 else (_extrair_token_do_driver(driver, log=log) or token)
                dados_bloqueios = construir_dados_bloqueios_via_api(series, token=tok_atual, log=log)
                if dados_bloqueios:
                    token = tok_atual
                    relatorio_api = _gerar_relatorio_api_discriminado(numero, tipo_fluxo, dados_bloqueios, log=log)
                    if relatorio_api and log:
                        logger.info('[SISBAJUD][API] Relatório via API concluído para %s', numero)
                    break
            except Exception as e:
                if log:
                    logger.info('[SISBAJUD][API] Aviso (tentativa %d): falha ao gerar relatório via API: %s', tentativa_rel, e)

        if tipo_fluxo == 'POSITIVO' and not dados_bloqueios:
            if log:
                logger.info('[SISBAJUD][API] POSITIVO sem detalhes via API após retry — seguindo fluxo DOM completo')
            return processar_ordem_sisbajud(
                driver, dados_processo, driver_pje, log, fechar_driver,
                series_precarregadas=series, decisao_precarregada=decisao,
            )

        # 1) Processar TODAS as ordens no SISBAJUD primeiro (bloqueios + não-respostas)
        if log:
            logger.info('[SISBAJUD][API] %s: processando todas as ordens no SISBAJUD via API antes de juntada/despacho', tipo_fluxo)
        processamento = processar_series_via_api(
            series, decisao, token=token, dados_bloqueios=dados_bloqueios, protocolar=True, log=log,
        )
        if processamento.get('status') != 'concluido':
            if log:
                logger.info('[SISBAJUD][API] Processamento via API incompleto (%s) — fallback DOM SISBAJUD',
                            processamento.get('erros'))
            processamento = processar_ordem_sisbajud(
                driver, dados_processo, driver_pje, log, fechar_driver,
                series_precarregadas=series, decisao_precarregada=decisao,
                pular_acoes_pje=True,
            )

        # 2) Depois partir para juntada + despacho no PJe
        resultado = _acoes_pje(series, decisao, numero, driver_pje, log, dados_bloqueios=dados_bloqueios)
        if relatorio_api:
            resultado['relatorio_api'] = relatorio_api
        resultado['processamento'] = processamento
        if isinstance(processamento, dict):
            resultado['series_processadas'] = processamento.get('series_processadas', 0)
            resultado['ordens_processadas'] = processamento.get('ordens_processadas', 0)
            resultado['detalhes'].update(processamento.get('detalhes') or {})
            if processamento.get('status') == 'erro':
                resultado['status'] = 'erro'
                resultado['erros'].extend(processamento.get('erros') or [])
        return resultado

    # NEGATIVO: primeiro limpa (98) Não-Respostas em todas as ordens no SISBAJUD, depois juntada + despacho no PJe
    nao_resp_canceladas = 0
    try:
        limpeza = processar_series_via_api(series, decisao, token=token, protocolar=True, incluir_nao_respostas=True, log=log)
        nao_resp_canceladas = limpeza.get('nao_respostas_canceladas', 0)
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Aviso ao cancelar não-respostas em NEGATIVO: %s', e)
    resultado = _acoes_pje(series, decisao, numero, driver_pje, log)
    resultado['nao_respostas_canceladas'] = nao_resp_canceladas
    return resultado
