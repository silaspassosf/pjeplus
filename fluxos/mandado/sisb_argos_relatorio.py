"""Mandado/sisb_argos_relatorio.py — Relatório conciso SISBAJUD para o fluxo Argos (Mandado).

Consulta apenas as ordens protocoladas com bloqueio efetivo após a data de expedição
da ordem de pesquisa do processo (`GET /v1/ordem?codProcesso=...` + `/reus-com-resposta`),
sem consultar séries da Teimosinha e sem executar ações extras nas ordens.
"""

from datetime import datetime, timedelta
import base64
import json
import logging
import os
from urllib.parse import urlencode

logger = logging.getLogger(__name__)
_shared_driver_sisb_argos = None


def _extrair_cod_tribunal_jwt(token: str) -> str:
    """Extrai `seq_tribunal_pai` do claim `corporativo` do JWT SISBAJUD."""
    try:
        partes = str(token or '').split('.')
        if len(partes) < 2:
            return ''
        payload_b64 = partes[1] + '=' * (-len(partes[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64))
        corp = claims.get('corporativo') or []
        if isinstance(corp, list) and corp and isinstance(corp[0], dict):
            seq = corp[0].get('seq_tribunal_pai')
            if seq:
                return str(seq)
        elif isinstance(corp, dict) and corp.get('seq_tribunal_pai'):
            return str(corp['seq_tribunal_pai'])
    except Exception:
        pass
    return ''


def _parse_valor_float(valor) -> float:
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return float(valor)
    txt = str(valor).strip().replace('R$', '').replace(' ', '')
    if not txt:
        return 0.0
    if ',' in txt and '.' in txt:
        txt = txt.replace('.', '').replace(',', '.')
    elif ',' in txt:
        txt = txt.replace(',', '.')
    try:
        return float(txt)
    except Exception:
        return 0.0


def _obter_token_sisbajud_com_login(token=None, driver_sisb=None, log=True):
    """Obtém token SISBAJUD válido; se ausente/expirado, inicializa `iniciar_sisbajud` (driver compartilhado)."""
    global _shared_driver_sisb_argos
    from browser_quarantine.sisb.api_series import _resolver_token

    tok = _resolver_token(token=token, driver=driver_sisb or _shared_driver_sisb_argos, log=log)
    if tok:
        return tok

    try:
        from browser_quarantine.sisb.core import iniciar_sisbajud
        if _shared_driver_sisb_argos is None:
            if log:
                logger.info('[MANDADO][SISB_ARGOS] Iniciando driver SISBAJUD para login e captura de token...')
            _shared_driver_sisb_argos = iniciar_sisbajud(driver_pje=None, extrair_dados=False)
        else:
            try:
                _ = getattr(_shared_driver_sisb_argos, 'current_url', None)
            except Exception:
                _shared_driver_sisb_argos = iniciar_sisbajud(driver_pje=None, extrair_dados=False)
        if _shared_driver_sisb_argos:
            return _resolver_token(driver=_shared_driver_sisb_argos, log=log)
    except Exception as e:
        if log:
            logger.warning('[MANDADO][SISB_ARGOS] Falha ao iniciar driver SISBAJUD para token: %s', e)
    return None


def fechar_driver_sisb_argos():
    """Fecha o driver SISBAJUD compartilhado do fluxo Argos, se aberto."""
    global _shared_driver_sisb_argos
    if _shared_driver_sisb_argos is not None:
        try:
            _shared_driver_sisb_argos.quit()
        except Exception:
            pass
        _shared_driver_sisb_argos = None


def _parse_data_sisb(valor):
    """Converte timestamp/ISO/dd-mm-yyyy em datetime naive local."""
    if not valor:
        return None
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None)
    if isinstance(valor, (int, float)):
        ts = float(valor)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts)
        except Exception:
            return None
    txt = str(valor).strip()
    for fmt in (
        '%Y-%m-%dT%H:%M:%S.%f',
        '%Y-%m-%dT%H:%M:%S',
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d',
        '%d/%m/%Y %H:%M:%S',
        '%d/%m/%Y',
    ):
        try:
            return datetime.strptime(txt[:len(fmt) + 3].rstrip('Z'), fmt)
        except Exception:
            continue
    try:
        return datetime.fromisoformat(txt.replace('Z', '+00:00')).replace(tzinfo=None)
    except Exception:
        return None


def _salvar_relatorio_conciso_com_meta(relatorio_conciso, numero_processo):
    """Salva `PEC/sisbajud_conciso_ultimo.txt` e `.meta.json` com o número do processo."""
    try:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        pec_dir = os.path.join(base_dir, 'PEC')
        os.makedirs(pec_dir, exist_ok=True)
        with open(os.path.join(pec_dir, 'sisbajud_conciso_ultimo.txt'), 'w', encoding='utf-8') as f:
            f.write(relatorio_conciso or '')
        dig = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
        with open(os.path.join(pec_dir, 'sisbajud_conciso_ultimo.meta.json'), 'w', encoding='utf-8') as fm:
            json.dump({'numero_processo': dig, 'gerado_em': datetime.now().isoformat()}, fm)
    except Exception as e:
        logger.debug('[MANDADO][SISB_ARGOS] Falha ao gravar relatório conciso/meta: %s', e)


def _extrair_bloqueios_ordem_argos(id_ordem, protocolo_ordem, token, http_get=None):
    """Lê `/v1/ordem/{id}/reus-com-resposta` considerando bloqueios ativos e já transferidos."""
    from browser_quarantine.sisb.api_series import URL_API_BASE, _get_json_api

    reus = _get_json_api(
        f'{URL_API_BASE}/ordem/{id_ordem}/reus-com-resposta',
        token=token,
        http_get=http_get,
        log=False,
    )
    if not isinstance(reus, list):
        return None

    executados = {}
    total_geral = 0.0
    for reu in reus:
        if not isinstance(reu, dict):
            continue
        nome = (reu.get('nome') or '?').strip()
        doc = str(reu.get('cpfCnpj') or '').strip()
        chave = f'{nome}|{doc}'

        bancos_detalhe = {}
        soma_bancos = 0.0
        for inst in (reu.get('instituicoes') or []):
            if not isinstance(inst, dict):
                continue
            nome_banco = (inst.get('nome') or inst.get('codigoSisbacen') or 'Instituição').strip()
            v_bloq = _parse_valor_float(inst.get('valorBloqueado'))
            v_transf = 0.0
            v_desbloq = 0.0
            for it in (inst.get('itensResposta') or []):
                if not isinstance(it, dict):
                    continue
                tipo_ord = str(it.get('tipoOrdem') or '').lower()
                res = str(it.get('resultado') or '').lower()
                falhou = any(k in res for k in ('não cumprida', 'nao cumprida', 'rejeitad', 'cancelad', 'erro', 'sem saldo'))
                if falhou:
                    continue
                if 'transfer' in tipo_ord:
                    v_transf += _parse_valor_float(it.get('valor'))
                elif 'desbloqueio' in tipo_ord:
                    v_desbloq += _parse_valor_float(it.get('valor'))

            if v_transf > 0:
                v_inst = v_transf
            elif v_bloq > 0:
                v_inst = max(0.0, round(v_bloq - v_desbloq, 2))
            else:
                v_inst = 0.0

            if v_inst > 0:
                bancos_detalhe[nome_banco] = round(bancos_detalhe.get(nome_banco, 0.0) + v_inst, 2)
                soma_bancos = round(soma_bancos + v_inst, 2)

        v_reu = soma_bancos
        if v_reu <= 0:
            continue

        executados[chave] = {
            'nome': nome,
            'documento': doc,
            'total': v_reu,
            'bancos_detalhe': bancos_detalhe,
            'protocolos': [{'numero': str(protocolo_ordem or id_ordem), 'valor': v_reu}],
        }
        total_geral += v_reu

    if not executados:
        return None
    return {'executados': executados, 'total_geral': total_geral}


def gerar_relatorio_conciso_argos_api(
    numero_processo,
    data_expedicao_pesquisa=None,
    *,
    token=None,
    driver=None,
    http_get=None,
    log=True,
):
    """Gera o relatório conciso SISBAJUD para o fluxo Argos a partir das ordens protocoladas
    com bloqueio efetivo (`valorBloqueado > 0`) após `data_expedicao_pesquisa`.

    Retorna `(relatorio_conciso: str, dados_bloqueios: dict | None)`.
    """
    from browser_quarantine.sisb.api_series import (
        URL_API_BASE,
        _get_json_api,
    )
    from browser_quarantine.sisb.processamento.relatorios_formatacao import gerar_relatorio_bloqueios_conciso

    digitos = ''.join(ch for ch in str(numero_processo or '') if ch.isdigit())
    if len(digitos) < 15:
        return '', None

    dt_corte = _parse_data_sisb(data_expedicao_pesquisa)
    if dt_corte is None:
        dt_corte = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=60)
    else:
        dt_corte = dt_corte.replace(hour=0, minute=0, second=0, microsecond=0)

    tok = _obter_token_sisbajud_com_login(token=token, driver_sisb=driver, log=log)
    if not tok:
        if log:
            logger.warning('[MANDADO][SISB_ARGOS] Token SISBAJUD indisponível para %s', numero_processo)
        return '', None

    dados_bloqueios = {'executados': {}, 'total_geral': 0.0, 'ordens_com_bloqueio': []}
    ordens_vistas = set()

    try:
        cod_tribunal = _extrair_cod_tribunal_jwt(tok)
        params_dict = {
            'pageIndex': 0,
            'colunaAtiva': 'protocolo',
            'ordenacaoAsc': 'false',
            'codOrdemJudicial': '',
            'direcaoPaginacao': 1,
            'protocolo': '',
            'codProcesso': digitos,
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
            'codTribunal': cod_tribunal,
            'codTransferencia': '',
        }
        params = urlencode(params_dict)
        bruto_ord = _get_json_api(f'{URL_API_BASE}/ordem?{params}', token=tok, http_get=http_get, log=False)
        lista_ord = bruto_ord if isinstance(bruto_ord, list) else (
            (bruto_ord or {}).get('content') or (bruto_ord or {}).get('ordens') or []
        )
        for item in lista_ord:
            if not isinstance(item, dict):
                continue
            oid = item.get('codOrdemJudicial') or item.get('codigo') or item.get('id')
            proto = str(item.get('protocolo') or item.get('numeroProtocolo') or oid or '')
            if not oid or str(oid) in ordens_vistas:
                continue
            if item.get('ordemBloqueio') is False:
                continue
            dt_ord = _parse_data_sisb(
                item.get('dataProtocolo') or item.get('dataUltimoProtocolo')
                or item.get('dataCriacao') or item.get('dataEfetivacao') or item.get('data')
            )
            if dt_ord and dt_ord < dt_corte:
                continue
            det = _extrair_bloqueios_ordem_argos(oid, proto, token=tok, http_get=http_get)
            if not det or not det.get('executados'):
                continue
            val_ord = float(det.get('total_geral') or 0.0)
            if val_ord <= 0:
                continue
            ordens_vistas.add(str(oid))
            dados_bloqueios['ordens_com_bloqueio'].append({
                'id_ordem': oid,
                'id_serie': item.get('codSerie') or item.get('codigoSerie') or 'ordem',
                'protocolo': proto,
                'valor': val_ord,
            })
            for doc, info in det['executados'].items():
                dest = dados_bloqueios['executados'].setdefault(doc, {
                    'nome': info.get('nome', '?'),
                    'documento': info.get('documento', doc),
                    'total': 0.0,
                    'bancos_detalhe': {},
                })
                dest['total'] += float(info.get('total') or 0.0)
                for nb, vb in (info.get('bancos_detalhe') or {}).items():
                    dest['bancos_detalhe'][nb] = dest['bancos_detalhe'].get(nb, 0.0) + float(vb or 0.0)
            dados_bloqueios['total_geral'] += val_ord
    except Exception as e_ord:
        if log:
            logger.warning('[MANDADO][SISB_ARGOS] Erro ao consultar /v1/ordem para %s: %s', numero_processo, e_ord)

    if not dados_bloqueios.get('executados') and float(dados_bloqueios.get('total_geral') or 0.0) <= 0:
        if log:
            logger.info('[MANDADO][SISB_ARGOS] Nenhuma ordem com bloqueio após %s para %s',
                        dt_corte.strftime('%d/%m/%Y'), numero_processo)
        return '', None

    relatorio = gerar_relatorio_bloqueios_conciso(
        dados_bloqueios, log=log, series_validas=None, tipo_fluxo='POSITIVO',
    )
    if relatorio:
        _salvar_relatorio_conciso_com_meta(relatorio, numero_processo)
        if log:
            logger.info('[MANDADO][SISB_ARGOS] Relatório conciso gerado após %s (%d ordem(ns), total=R$ %.2f)',
                        dt_corte.strftime('%d/%m/%Y'), len(dados_bloqueios['ordens_com_bloqueio']),
                        dados_bloqueios.get('total_geral', 0.0))
    return relatorio or '', dados_bloqueios


__all__ = ['gerar_relatorio_conciso_argos_api']
