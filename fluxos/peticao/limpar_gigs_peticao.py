"""fluxos/peticao/limpar_gigs_peticao.py — Remove exclusivamente os GIGS criados pelo grupo
`apagar` de Petição (`pet - apagar`) e pelo fallback de `analise` sem filtro reconhecido
(`Analise - sem filtro reconhecido`).

100% API-only via `/pje-gigs-api/api/relatorioatividades/` + `DELETE /pje-gigs-api/api/atividade/{id}`.
Não altera nem remove nenhum outro GIGS.
"""

from __future__ import annotations

import logging
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from utilitarios_processamento import resultado_falha, resultado_ok

logger = logging.getLogger(__name__)

# Observações exatas criadas em:
# - fluxos/peticao/regras_execucao.py (bucket 'apagar', RO, analise) e helpers.py -> "pet - apagar"
# - fluxos/peticao/runtime_pet.py (fallback analise_pet) -> "Analise - sem filtro reconhecido"
OBSERVACOES_ALVO = frozenset({
    "pet - apagar",
    "analise - sem filtro reconhecido",
})

_STATUS_IGNORAR = frozenset({"CONCLUIDA", "CONCLUIDO", "CANCELADA", "CANCELADO", "EXCLUIDA", "EXCLUIDO"})

_CONSULTAS_RELATORIO: Tuple[Tuple[str, Dict[str, str]], ...] = (
    (
        "com_prazo",
        {
            "filtrarAtividadesSemPrazo": "false",
            "filtrarAtividadesSemPrazoConcluidas": "false",
            "ordenacaoCrescente": "true",
            "filtrarPorDestinatario": "false",
            "filtrarPorLocalizacao": "false",
        },
    ),
    (
        "vencidas",
        {
            "filtrarVencidas": "true",
            "ordenacaoCrescente": "true",
            "filtrarPorDestinatario": "false",
            "filtrarPorLocalizacao": "false",
        },
    ),
    (
        "sem_prazo",
        {
            "filtrarAtividadesSemPrazo": "true",
            "filtrarAtividadesSemPrazoConcluidas": "false",
            "ordenacaoCrescente": "true",
            "filtrarPorDestinatario": "false",
            "filtrarPorLocalizacao": "false",
        },
    ),
)


def normalizar_observacao(texto: Any) -> str:
    """Lowercase sem acentos e com espaços colapsados."""
    sem_acento = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(ch for ch in sem_acento if not unicodedata.combining(ch))
    return " ".join(sem_acento.lower().split())


def observacao_eh_alvo(observacao: Any) -> Optional[str]:
    """Retorna a chave canônica alvo se a observação casar EXATAMENTE, senão None."""
    norm = normalizar_observacao(observacao)
    if norm in OBSERVACOES_ALVO:
        return norm
    return None


def _resolver_client(driver_ou_client: Any) -> Optional[Any]:
    if driver_ou_client is None:
        return None
    if hasattr(driver_ou_client, "excluir_atividade_gigs") and hasattr(driver_ou_client, "gateway_get"):
        return driver_ou_client
    try:
        from Fix.variaveis import cliente_para
        client = cliente_para(driver_ou_client)
        if client is not None:
            return client
    except Exception:
        pass
    try:
        from Fix.variaveis import PjeApiClient, session_from_driver
        sess, trt_host = session_from_driver(driver_ou_client)
        return PjeApiClient(sess, trt_host)
    except Exception as e:
        logger.error("[LIMPAR_GIGS_PET] Falha ao preparar PjeApiClient: %s", e)
        return None


def _extrair_id_atividade(item: Dict[str, Any]) -> str:
    val = item.get("id") or item.get("idAtividade")
    return str(val).strip() if val is not None and str(val).strip() else ""


def _extrair_numero_processo(item: Dict[str, Any]) -> str:
    proc = item.get("processo")
    if isinstance(proc, dict):
        return str(proc.get("numero") or proc.get("numeroProcesso") or "").strip()
    return str(item.get("numeroProcesso") or "").strip()


def listar_atividades_alvo(
    client: Any,
    *,
    tamanho_pagina: int = 100,
    limite_paginas: int = 500,
    timeout: int = 60,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], List[str]]:
    """Lista e deduplica todas as atividades GIGS abertas cujas observações são exatamente os alvos."""
    from pje_api import buscar_todas_paginas

    candidatas: List[Dict[str, Any]] = []
    vistos_id: set[str] = set()
    totais_consulta: Dict[str, int] = {}
    erros_consulta: List[str] = []

    for nome_consulta, params_base in _CONSULTAS_RELATORIO:
        res = buscar_todas_paginas(
            client,
            "/pje-gigs-api/api/relatorioatividades/",
            params_base=params_base,
            page_param="pagina",
            size_param="tamanhoPagina",
            pagina_inicial=1,
            tamanho_pagina=tamanho_pagina,
            limite_paginas=limite_paginas,
            timeout=timeout,
        )
        if not res.get("ok"):
            err_msg = (res.get("error") or {}).get("message") or f"HTTP {res.get('status', '?')}"
            logger.warning("[LIMPAR_GIGS_PET] Consulta '%s' falhou: %s", nome_consulta, err_msg)
            erros_consulta.append(f"{nome_consulta}: {err_msg}")
            continue

        dados = res.get("data") or []
        totais_consulta[nome_consulta] = len(dados)
        logger.info("[LIMPAR_GIGS_PET] Consulta '%s': %d atividade(s) lida(s)", nome_consulta, len(dados))

        for item in dados:
            if not isinstance(item, dict):
                continue
            status = normalizar_observacao(item.get("statusAtividade") or "").upper()
            if status in _STATUS_IGNORAR:
                continue

            obs_raw = str(item.get("observacao") or "").strip()
            chave = observacao_eh_alvo(obs_raw)
            if not chave:
                continue

            aid = _extrair_id_atividade(item)
            if not aid or aid in vistos_id:
                continue
            vistos_id.add(aid)

            candidatas.append({
                "id_atividade": aid,
                "chave": chave,
                "observacao": obs_raw,
                "numero_processo": _extrair_numero_processo(item),
                "data_prazo": str(item.get("dataPrazo") or "")[:10],
                "origem": nome_consulta,
            })

    return candidatas, totais_consulta, erros_consulta


def executar_limpar_gigs_peticao(
    driver_ou_client: Any,
    *,
    dry_run: bool = False,
    tamanho_pagina: int = 100,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Apaga exclusivamente atividades GIGS `pet - apagar` e `Analise - sem filtro reconhecido`."""
    client = _resolver_client(driver_ou_client)
    if client is None:
        r = resultado_falha("PjeApiClient indisponivel")
        r["sucesso"] = False
        return r

    candidatas, totais_consulta, erros_consulta = listar_atividades_alvo(
        client,
        tamanho_pagina=tamanho_pagina,
    )
    if not totais_consulta and erros_consulta:
        r = resultado_falha("Falha ao consultar relatorioatividades: " + "; ".join(erros_consulta))
        r["sucesso"] = False
        return r

    por_chave: Dict[str, int] = {k: 0 for k in sorted(OBSERVACOES_ALVO)}
    for c in candidatas:
        por_chave[c["chave"]] = por_chave.get(c["chave"], 0) + 1

    logger.info(
        "[LIMPAR_GIGS_PET] Encontradas %d atividade(s) alvo (pet - apagar=%d, analise sem filtro=%d)%s",
        len(candidatas),
        por_chave.get("pet - apagar", 0),
        por_chave.get("analise - sem filtro reconhecido", 0),
        " [DRY-RUN]" if dry_run else "",
    )

    excluidas = 0
    erros_del = 0
    detalhes_erros: List[str] = []

    for c in candidatas:
        aid = c["id_atividade"]
        proc = c["numero_processo"] or "?"
        obs = c["observacao"]
        prazo = c["data_prazo"] or "sem prazo"

        if dry_run:
            logger.info("[LIMPAR_GIGS_PET][DRY-RUN] Apagaria id=%s | %s | %r | prazo=%s", aid, proc, obs, prazo)
            continue

        r_del = client.excluir_atividade_gigs(aid, timeout=timeout)
        if r_del.get("ok"):
            excluidas += 1
            logger.info("[LIMPAR_GIGS_PET] Apagado id=%s | %s | %r | prazo=%s", aid, proc, obs, prazo)
        else:
            erros_del += 1
            err_msg = r_del.get("error") or f"HTTP {r_del.get('status', '?')}"
            detalhes_erros.append(f"id={aid} ({proc}): {err_msg}")
            logger.warning("[LIMPAR_GIGS_PET] Erro ao apagar id=%s | %s: %s", aid, proc, err_msg)

    res = resultado_ok() if erros_del == 0 else resultado_falha(f"{erros_del} falha(s) ao excluir")
    res.update({
        "sucesso": erros_del == 0,
        "dry_run": dry_run,
        "encontradas": len(candidatas),
        "excluidas": excluidas,
        "erros": erros_del,
        "por_observacao": por_chave,
        "consultas": totais_consulta,
        "erros_consulta": erros_consulta,
        "erros_exclusao": detalhes_erros,
    })
    return res
