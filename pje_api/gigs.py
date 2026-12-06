"""pje_api.gigs — Operações de GIGS (atividades) e Comentários via API REST do PJe.

Estrutura paralela às funções de UI (`Fix.extracao.criar_gigs` e `Fix.extracao.criar_comentario`),
sem remover nem alterar o fluxo atual. Permite migração gradual aceitando tanto `PjeApiClient`
quanto `driver` Playwright (extraindo `id_processo` da URL `/processo/{id}/` quando omitido).

Endpoints cobertos (`/pje-gigs-api/api/...`):
- `GET  /pje-gigs-api/api/atividade/processo/{id}`
- `GET  /pje-gigs-api/api/atividade/processo/{id}/concluida/`
- `GET  /pje-gigs-api/api/atividade/retorna-prazo/{dias}?idOj=...&dataInicio=...`
- `GET  /pje-gigs-api/api/tiposatividades`
- `GET  /pje-gigs-api/api/responsaveis`
- `POST /pje-gigs-api/api/atividade`
- `DELETE /pje-gigs-api/api/atividade/{id}`
- `GET  /pje-gigs-api/api/comentario/processo/{id}`
- `GET  /pje-gigs-api/api/comentario/processo/{id}/arquivados`
- `POST /pje-gigs-api/api/comentario`
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from Fix.log import logger
from Fix.variaveis import PjeApiClient, cliente_para

_RE_ID_PROCESSO_URL = re.compile(r"/processo/(\d+)")


def _resolver_client_e_processo(
    driver_ou_client: Any,
    id_processo: Optional[Any] = None,
) -> Tuple[Optional[PjeApiClient], Optional[str]]:
    """Aceita `PjeApiClient` ou `driver` Playwright e resolve `(client, id_processo)`."""
    if isinstance(driver_ou_client, PjeApiClient):
        client = driver_ou_client
    else:
        client = cliente_para(driver_ou_client)

    pid: Optional[str] = None
    if id_processo is not None and str(id_processo).strip():
        raw = str(id_processo).strip()
        if "-" in raw and client is not None:
            pid = client.id_processo_por_numero(raw)
        else:
            pid = raw
    elif not isinstance(driver_ou_client, PjeApiClient):
        url = ""
        try:
            url = str(getattr(driver_ou_client, "current_url", "") or "")
        except Exception:
            url = ""
        if not url:
            try:
                page = getattr(driver_ou_client, "page", None)
                url = str(getattr(page, "url", "") or "")
            except Exception:
                url = ""
        m = _RE_ID_PROCESSO_URL.search(url)
        if m:
            pid = m.group(1)

    return client, pid


def _parse_gigs_spec(spec: str) -> Dict[str, Optional[str]]:
    """Replica o formato compacto de `criar_gigs`: `'dias/responsavel/observacao'`, `'dias/observacao'` ou `'observacao'`."""
    partes = [p.strip() for p in str(spec or "").split("/")]
    if len(partes) >= 3:
        return {
            "dias_uteis": partes[0] or None,
            "responsavel": partes[1] or None,
            "observacao": "/".join(partes[2:]).strip() or None,
        }
    if len(partes) == 2:
        primeiro, segundo = partes[0], partes[1]
        if primeiro.lstrip("+-").isdigit():
            return {"dias_uteis": primeiro, "responsavel": None, "observacao": segundo or None}
        return {"dias_uteis": None, "responsavel": primeiro or None, "observacao": segundo or None}
    return {"dias_uteis": None, "responsavel": None, "observacao": str(spec).strip() or None}


def _normalizar_texto(texto: Any) -> str:
    s = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower()


def atividade_gigs_esta_vencida(
    atividade: Dict[str, Any],
    *,
    referencia: Optional[date] = None,
) -> bool:
    """Retorna True se a atividade GIGS estiver vencida (e não concluída/cancelada)."""
    if not isinstance(atividade, dict):
        return False
    status = str(atividade.get("statusAtividade") or "").upper()
    if any(s in status for s in ("CONCLU", "CANCELA")):
        return False
    if "VENCID" in status:
        return True
    data_prazo = str(atividade.get("dataPrazo") or "")[:10]
    if len(data_prazo) == 10:
        ref_iso = (referencia or date.today()).isoformat()
        return data_prazo < ref_iso
    return False


def listar_gigs_api(
    driver_ou_client: Any,
    id_processo: Optional[Any] = None,
    *,
    incluir_concluidas: bool = False,
    timeout: int = 15,
) -> Optional[List[Dict[str, Any]]]:
    """Lista atividades GIGS do processo via API (abertas e, opcionalmente, concluídas)."""
    client, pid = _resolver_client_e_processo(driver_ou_client, id_processo)
    if not client or not pid:
        return None
    abertas = client.atividades_gigs(pid)
    if abertas is None:
        return None
    if not incluir_concluidas:
        return abertas
    concluidas = client.atividades_gigs_concluidas(pid, timeout=timeout) or []
    return list(abertas) + list(concluidas)


def criar_gigs_api(
    driver_ou_client: Any,
    dias_uteis: Optional[Any] = None,
    responsavel: Optional[Any] = None,
    observacao: Optional[str] = None,
    *,
    id_processo: Optional[Any] = None,
    id_oj: Optional[int] = None,
    dias_corridos: bool = False,
    tipo_atividade_id: int = 24,
    destaque: bool = False,
    reabrir: bool = False,
    data_prazo_cache: Optional[Dict[Tuple[int, int, str], str]] = None,
    responsaveis_cache: Optional[List[Dict[str, Any]]] = None,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Cria atividade GIGS via API REST com assinatura compatível com `Fix.extracao.criar_gigs`.

    Exemplos:
        criar_gigs_api(driver, "1/SILAS/conferir")
        criar_gigs_api(driver, -1, None, "xs1")
        criar_gigs_api(client, 5, "SILAS", "teimosinha", id_processo=4898747, dias_corridos=True)
    """
    if isinstance(dias_uteis, str) and responsavel is None and observacao is None and "/" in dias_uteis:
        parsed = _parse_gigs_spec(dias_uteis)
        dias_uteis = parsed["dias_uteis"]
        responsavel = parsed["responsavel"]
        observacao = parsed["observacao"]
    elif isinstance(dias_uteis, str) and not dias_uteis.strip().lstrip("+-").isdigit() and responsavel is None and observacao is None:
        observacao = dias_uteis
        dias_uteis = None

    if observacao is None and responsavel is not None:
        observacao = str(responsavel)
        responsavel = None

    client, pid = _resolver_client_e_processo(driver_ou_client, id_processo)
    if not client:
        return {"ok": False, "status": None, "motivo": "client_indisponivel", "error": "PjeApiClient não resolvido", "data": None}
    if not pid:
        return {"ok": False, "status": None, "motivo": "id_processo_indisponivel", "error": "id_processo não informado/detectado", "data": None}

    dias_int: Optional[int] = None
    if dias_uteis is not None and str(dias_uteis).strip() != "":
        try:
            dias_int = int(str(dias_uteis).strip())
        except ValueError:
            return {
                "ok": False,
                "status": None,
                "motivo": "dias_invalido",
                "error": f"Valor de dias inválido: {dias_uteis!r}",
                "data": None,
            }

    res = client.criar_atividade_gigs_api(
        pid,
        observacao or "",
        dias=dias_int,
        id_oj=id_oj,
        tipo_atividade_id=tipo_atividade_id,
        dias_corridos=dias_corridos,
        responsavel=responsavel,
        destaque=destaque,
        reabrir=reabrir,
        data_prazo_cache=data_prazo_cache,
        responsaveis_cache=responsaveis_cache,
        timeout=timeout,
    )
    if log:
        if res.get("ok"):
            logger.info("[GIGS-API] Criada atividade id=%s proc=%s prazo=%s", res.get("id"), pid, res.get("dataPrazo"))
        else:
            logger.warning("[GIGS-API] Falha ao criar atividade proc=%s: %s (%s)", pid, res.get("motivo"), res.get("error"))
    return res


def excluir_gigs_api(
    driver_ou_client: Any,
    id_atividade: Any,
    *,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Exclui uma atividade GIGS pelo ID (`DELETE /pje-gigs-api/api/atividade/{id}`)."""
    client, _ = _resolver_client_e_processo(driver_ou_client)
    if not client:
        return {"ok": False, "status": None, "id": id_atividade, "error": "PjeApiClient não resolvido"}
    res = client.excluir_atividade_gigs(id_atividade, timeout=timeout)
    if log:
        if res.get("ok"):
            logger.info("[GIGS-API] Excluída atividade id=%s (HTTP %s)", res.get("id"), res.get("status"))
        else:
            logger.warning("[GIGS-API] Falha ao excluir atividade id=%s: %s", res.get("id"), res.get("error"))
    return res


def excluir_gigs_vencidos_api(
    driver_ou_client: Any,
    id_processo: Optional[Any] = None,
    *,
    contem: Optional[Union[str, Iterable[str]]] = None,
    apenas_vencidos: bool = True,
    dry_run: bool = False,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Exclui via API atividades GIGS vencidas (ou filtradas por texto na observação)."""
    client, pid = _resolver_client_e_processo(driver_ou_client, id_processo)
    if not client or not pid:
        return {
            "ok": False,
            "motivo": "client_ou_processo_indisponivel",
            "total_encontradas": 0,
            "excluidas": [],
            "falhas": [],
            "dry_run": dry_run,
        }
    filtro_contem = list(contem) if (contem is not None and not isinstance(contem, str)) else contem
    res = client.excluir_atividades_gigs_por_filtro(
        pid,
        contem=filtro_contem,
        apenas_vencidos=apenas_vencidos,
        dry_run=dry_run,
        timeout=timeout,
    )
    if log:
        logger.info(
            "[GIGS-API] Exclusão filtrada proc=%s contem=%r vencidos=%s dry_run=%s -> encontradas=%d excluidas=%d falhas=%d",
            pid, contem, apenas_vencidos, dry_run,
            res.get("total_encontradas", 0), len(res.get("excluidas", [])), len(res.get("falhas", [])),
        )
    return res


def excluir_gigs_teimosinha_vencidos_api(
    driver_ou_client: Any,
    id_processo: Optional[Any] = None,
    *,
    dry_run: bool = False,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Apaga via API atividades GIGS vencidas do processo cuja observação contenha 'teimosinha'."""
    return excluir_gigs_vencidos_api(
        driver_ou_client,
        id_processo=id_processo,
        contem="teimosinha",
        apenas_vencidos=True,
        dry_run=dry_run,
        timeout=timeout,
        log=log,
    )


def listar_comentarios_api(
    driver_ou_client: Any,
    id_processo: Optional[Any] = None,
    *,
    incluir_arquivados: bool = False,
    timeout: int = 15,
) -> Optional[List[Dict[str, Any]]]:
    """Lista comentários GIGS do processo via API (ativos e, opcionalmente, arquivados)."""
    client, pid = _resolver_client_e_processo(driver_ou_client, id_processo)
    if not client or not pid:
        return None
    ativos = client.comentarios_gigs(pid, timeout=timeout)
    if ativos is None:
        return None
    if not incluir_arquivados:
        return ativos
    arquivados = client.comentarios_gigs_arquivados(pid, timeout=timeout) or []
    return list(ativos) + list(arquivados)


def criar_comentario_api(
    driver_ou_client: Any,
    observacao: str,
    visibilidade: str = "LOCAL",
    *,
    id_processo: Optional[Any] = None,
    id_oj: Optional[int] = None,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Cria comentário GIGS via API REST com assinatura compatível com `Fix.extracao.criar_comentario`."""
    client, pid = _resolver_client_e_processo(driver_ou_client, id_processo)
    if not client:
        return {"ok": False, "status": None, "motivo": "client_indisponivel", "error": "PjeApiClient não resolvido", "data": None}
    if not pid:
        return {"ok": False, "status": None, "motivo": "id_processo_indisponivel", "error": "id_processo não informado/detectado", "data": None}

    res = client.criar_comentario_gigs_api(
        pid,
        observacao,
        visibilidade=visibilidade,
        id_oj=id_oj,
        timeout=timeout,
    )
    if log:
        if res.get("ok"):
            logger.info("[GIGS-API] Criado comentário id=%s proc=%s vis=%s", res.get("id"), pid, visibilidade)
        else:
            logger.warning("[GIGS-API] Falha ao criar comentário proc=%s: %s (%s)", pid, res.get("motivo"), res.get("error"))
    return res


def excluir_comentario_api(
    driver_ou_client: Any,
    id_comentario: Any,
    *,
    timeout: int = 15,
    log: bool = True,
) -> Dict[str, Any]:
    """Exclui comentário GIGS pelo ID (`DELETE /pje-gigs-api/api/comentario/{id}`)."""
    client, _ = _resolver_client_e_processo(driver_ou_client)
    if not client:
        return {"ok": False, "status": None, "id": id_comentario, "error": "PjeApiClient não resolvido"}
    res = client.excluir_comentario_gigs(id_comentario, timeout=timeout)
    if log:
        if res.get("ok"):
            logger.info("[GIGS-API] Excluído comentário id=%s (HTTP %s)", res.get("id"), res.get("status"))
        else:
            logger.warning("[GIGS-API] Falha ao excluir comentário id=%s: %s", res.get("id"), res.get("error"))
    return res


__all__ = [
    "atividade_gigs_esta_vencida",
    "criar_comentario_api",
    "criar_gigs_api",
    "excluir_comentario_api",
    "excluir_gigs_api",
    "excluir_gigs_teimosinha_vencidos_api",
    "excluir_gigs_vencidos_api",
    "listar_comentarios_api",
    "listar_gigs_api",
]
