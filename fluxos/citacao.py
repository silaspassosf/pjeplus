"""fluxos/citacao.py — Fluxo Citação (pauta do próximo dia útil -> reclamada sem advogado -> carta PEC)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Optional

from Fix import espera
from Fix.abas import fechar_abas_extras
from Fix.log import logger

_PAUTA_ENDPOINT = "/audapi/rest/pje/audpje/pautas"
_ORGAO_JULGADOR_PAUTA = 187
_URL_PROCESSO_DETALHE = "https://pje.trt2.jus.br/pjekz/processo/{}/detalhe"
_PAUTA_MAX_DIAS = 30


def _proximo_dia_util(a_partir_de) -> date:
    from Fix.calendario import proximo_dia_util

    return proximo_dia_util(a_partir_de, inclusive=False)


def _audiencia_cogida(tipo: str) -> bool:
    t = (tipo or "").lower()
    return "julgamento" not in t and "encerramento" not in t


def _pauta_dia_seguinte(client) -> list:
    """Busca a primeira pauta com audiências elegíveis a partir do próximo dia útil."""
    dia = _proximo_dia_util(datetime.now().date())
    for _ in range(_PAUTA_MAX_DIAS):
        dia_iso = dia.strftime("%Y-%m-%d")
        params = {"dataInicio": dia_iso, "dataFim": dia_iso, "orgaoJulgador": _ORGAO_JULGADOR_PAUTA}
        logger.info("[CITACAO] >>> GET %s params=%s", _PAUTA_ENDPOINT, params)
        resp = client.gateway_get(_PAUTA_ENDPOINT, params=params)
        if not resp.get("ok"):
            logger.error("[CITACAO] <<< falha na pauta: %s", resp.get("error"))
            return []
        dados = resp.get("data") or []
        lista = dados if isinstance(dados, list) else (
            dados.get("content") or dados.get("resultado") or dados.get("pautas") or []
        )
        filtradas = [p for p in lista if _audiencia_cogida(p.get("tipoAudiencia"))]
        logger.info("[CITACAO] <<< pauta %s: %d audiencia(s) brutas, %d apos filtro", dia_iso, len(lista), len(filtradas))
        if filtradas:
            return filtradas
        dia = _proximo_dia_util(dia)
    logger.warning("[CITACAO] nenhuma pauta com audiencias em %d dias", _PAUTA_MAX_DIAS)
    return []


def _reclamada_sem_advogado(partes) -> Optional[dict]:
    for pt in (partes or {}).get("PASSIVO") or []:
        if not (pt.get("representantes") or []):
            return pt
    return None


def executar_citacao_fluxo(driver) -> Dict[str, Any]:
    """Executa busca na pauta, filtra reclamada sem advogado e dispara carta (PEC)."""
    from fluxos.pec.carta_execucao import carta
    from pje_api import PjeApiClient, session_from_driver

    sess, trt_host = session_from_driver(driver)
    client = PjeApiClient(sess, trt_host)

    numeros_por_id = {}
    for p in _pauta_dia_seguinte(client):
        if p.get("idProcesso"):
            numeros_por_id.setdefault(p["idProcesso"], p.get("numeroProcesso") or "")
    ids = list(numeros_por_id.keys())
    logger.info("[CITACAO] processos unicos na pauta: %d -> %s", len(ids), ids)

    alvos = []
    for pid in ids:
        endpoint = f"/pje-comum-api/api/processos/id/{pid}/partes"
        resp = client.gateway_get(endpoint)
        if not resp.get("ok"):
            logger.error("[CITACAO] <<< falha (%s) — processo pulado", resp.get("error"))
            continue
        partes = resp.get("data") or {}
        sem_adv = _reclamada_sem_advogado(partes)
        if sem_adv:
            logger.info("[CITACAO] *** RECLAMADA SEM ADVOGADO: %s (doc=%s) ***", sem_adv.get("nome"), sem_adv.get("documento"))
            alvos.append((pid, numeros_por_id.get(pid) or "", sem_adv.get("nome")))

    logger.info("[CITACAO] %d de %d processos com reclamada sem advogado", len(alvos), len(ids))

    sucessos = erros = 0
    for pid, numero, reclamada in alvos:
        try:
            numero_limpo = "".join(filter(str.isdigit, str(numero)))
            url = _URL_PROCESSO_DETALHE.format(numero_limpo if len(numero_limpo) == 20 else pid)
            driver.get(url)
            espera.ate_js(driver, "document.readyState === 'complete'", teto=15)
            if "acesso-negado" in (driver.current_url or "").lower():
                raise RuntimeError(f"acesso negado — {reclamada} ({numero or pid})")
            logger.info("[CITACAO] processo aberto: %s (reclamada: %s)", url, reclamada)
            carta(driver)
            sucessos += 1
        except Exception as exc:
            erros += 1
            logger.error("[CITACAO] erro em %s (%s): %s: %s", reclamada, numero or pid, type(exc).__name__, exc)
        finally:
            try:
                fechar_abas_extras(driver)
            except Exception:
                pass

    logger.info("[CITACAO] total=%d sucesso=%d erro=%d", len(alvos), sucessos, erros)
    return {
        "sucesso": erros == 0,
        "status": "OK" if erros == 0 else "PARCIAL",
        "total": len(alvos),
        "sucesso_count": sucessos,
        "erro": erros,
    }
