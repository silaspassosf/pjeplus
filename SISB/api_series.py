"""SISB/api_series.py — leitura das séries da Teimosinha por API."""

import logging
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
        from SISB.core import carregar_tokens_sisbajud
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
            from SISB.core import carregar_tokens_sisbajud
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
            from SISB.processamento.series_estrategia import _calcular_estrategia_bloqueio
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
    from SISB import helpers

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
                juiz_cpf = str(juizes[0].get('cpf') or '').strip()
                juiz_nome = str(juizes[0].get('nome') or '').strip()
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


def processar_ordem_via_api(driver, dados_processo, driver_pje=None, log=True, fechar_driver=True):
    """Ponto de entrada do fluxo `xs resultado`:
      1) API decide e monta o relatório discriminado
      2) Executa juntada + despacho no PJe *antes* de tratar as ordens
      3) Processa (cancela não-respostas + transfere/desbloqueia + protocola) 100% via API;
         só abre o DOM do SISBAJUD como fallback em caso de falha na API.
    """
    from SISB.core import processar_ordem_sisbajud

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

        resultado = _acoes_pje(series, decisao, numero, driver_pje, log, dados_bloqueios=dados_bloqueios)
        if relatorio_api:
            resultado['relatorio_api'] = relatorio_api

        if resultado.get('juntada_executada'):
            if log:
                logger.info('[SISBAJUD][API] %s: juntada/despacho concluídos — processando ordens 100%% via API', tipo_fluxo)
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
            resultado['processamento'] = processamento
            if isinstance(processamento, dict):
                resultado['series_processadas'] = processamento.get('series_processadas', 0)
                resultado['ordens_processadas'] = processamento.get('ordens_processadas', 0)
                resultado['detalhes'].update(processamento.get('detalhes') or {})
                if processamento.get('status') == 'erro':
                    resultado['status'] = 'erro'
                    resultado['erros'].extend(processamento.get('erros') or [])
        return resultado

    # NEGATIVO: _acoes_pje + limpa (98) Não-Respostas em todas as ordens do processo via API
    resultado = _acoes_pje(series, decisao, numero, driver_pje, log)
    try:
        limpeza = processar_series_via_api(series, decisao, token=token, protocolar=True, incluir_nao_respostas=True, log=log)
        resultado['nao_respostas_canceladas'] = limpeza.get('nao_respostas_canceladas', 0)
    except Exception as e:
        if log:
            logger.info('[SISBAJUD][API] Aviso ao cancelar não-respostas em NEGATIVO: %s', e)
    return resultado
