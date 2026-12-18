"""Prazo - Orquestrador sequencial 100% API (4 etapas antes do P2B)."""
import logging
from typing import Any, Dict, List, Optional, Sequence

from core.resultado_execucao import ResultadoExecucao

logger = logging.getLogger(__name__)


def _criar_gigs_xs1_em_lote_api(
    client,
    processos: Sequence[Any],
    *,
    dias: int = -1,
    observacao: str = "xs1",
    cache_prazo: Optional[Dict[Any, str]] = None,
    tag: str = "[PRAZO]",
) -> Dict[str, Any]:
    """Cria atividade GIGS (`-1//xs1` por padrão) via API para cada processo informado."""
    criadas: List[str] = []
    falhas: List[Dict[str, Any]] = []
    if cache_prazo is None:
        cache_prazo = {}

    for proc in processos:
        try:
            res = client.criar_atividade_gigs_api(
                proc.id_processo,
                observacao,
                dias=dias,
                id_oj=getattr(proc, "id_orgao_julgador", None),
                data_prazo_cache=cache_prazo,
            )
            if res.get("ok"):
                criadas.append(proc.numero_processo)
                logger.info(
                    "%s %s (id=%s): GIGS %s//%s criada via API (id=%s, prazo=%s)",
                    tag,
                    proc.numero_processo,
                    proc.id_processo,
                    dias,
                    observacao,
                    res.get("id"),
                    res.get("dataPrazo"),
                )
            else:
                motivo = res.get("motivo") or res.get("error") or res.get("status")
                logger.warning(
                    "%s %s (id=%s): falha ao criar GIGS %s//%s via API: %s",
                    tag,
                    proc.numero_processo,
                    proc.id_processo,
                    dias,
                    observacao,
                    motivo,
                )
                falhas.append({"numero": proc.numero_processo, "id": proc.id_processo, "motivo": motivo})
        except PermissionError:
            raise
        except Exception as exc:
            logger.error("%s %s (id=%s): exceção ao criar GIGS via API: %s", tag, proc.numero_processo, proc.id_processo, exc)
            falhas.append({"numero": proc.numero_processo, "id": proc.id_processo, "motivo": str(exc)})

    return {"criadas": criadas, "falhas": falhas}


def _movimentar_processos_api(
    client,
    processos: Sequence[Any],
    nome_destino: str,
    *,
    usar_endpoint_lote: bool = True,
    tag: str = "[PRAZO]",
    max_workers: int = 4,
) -> Dict[str, Any]:
    """Movimenta uma lista de processos via API para `nome_destino` com pool paralelo.

    Usa `POST /tarefas/{tid}/movimentacoes` (endpoint nativo da movimentação em lote do PJe)
    com fallback automático para `transitar_tarefa_processo` caso o cliente não exponha o método.
    """
    from pje_api.paralelo import executar_lote_api

    movidos: List[str] = []
    bloqueados: List[str] = []
    falhas: List[Dict[str, Any]] = []
    tem_mov_lote = usar_endpoint_lote and hasattr(client, "movimentar_tarefa_lote_api")

    def _mover_um(worker_client, proc):
        pid = proc.id_processo if hasattr(proc, "id_processo") else int(proc["id"])
        tid = proc.id_tarefa if hasattr(proc, "id_tarefa") else int(proc.get("idTarefa") or 0)
        num = proc.numero_processo if hasattr(proc, "numero_processo") else str(proc.get("numeroProcesso") or pid)
        if not tid:
            return ("falha", {"numero": num, "id": pid, "motivo": "id_tarefa_ausente"})
        try:
            if tem_mov_lote:
                res = worker_client.movimentar_tarefa_lote_api(pid, tid, nome_destino)
                if (
                    not res.get("ok")
                    and res.get("motivo") != "bloqueado_outro_usuario"
                    and hasattr(worker_client, "transitar_tarefa_processo")
                ):
                    logger.warning(
                        "%s %s (id=%s) lote falhou (status=%s erro=%s) — tentando transição direta",
                        tag, num, pid, res.get("status"), str(res.get("error"))[:200],
                    )
                    res = worker_client.transitar_tarefa_processo(
                        pid, tid, nome_destino, verificar_bloqueio=True,
                    )
            else:
                res = worker_client.transitar_tarefa_processo(
                    pid, tid, nome_destino, verificar_bloqueio=True,
                )
            if res.get("ok"):
                logger.info(
                    "%s %s (id=%s) movido via API: %s → %s (%s)",
                    tag, num, pid, tid, res.get("id_tarefa_destino"),
                    res.get("nome_tarefa_destino") or nome_destino,
                )
                return ("movido", num)
            if res.get("motivo") == "bloqueado_outro_usuario":
                logger.warning("%s %s (id=%s) bloqueado por outro usuário — pulado", tag, num, pid)
                return ("bloqueado", num)
            motivo = res.get("motivo") or res.get("error") or res.get("status")
            logger.warning(
                "%s %s (id=%s) falha ao mover para '%s': %s (status=%s erro=%s)",
                tag, num, pid, nome_destino, motivo, res.get("status"), str(res.get("error"))[:200],
            )
            return ("falha", {"numero": num, "id": pid, "motivo": motivo})
        except PermissionError:
            raise
        except Exception as exc:
            logger.error("%s %s (id=%s) exceção ao mover para '%s': %s", tag, num, pid, nome_destino, exc)
            return ("falha", {"numero": num, "id": pid, "motivo": str(exc)})

    resultados = executar_lote_api(client, processos, _mover_um, max_workers=max_workers)
    for tipo_res, payload in resultados:
        if tipo_res == "movido":
            movidos.append(payload)
        elif tipo_res == "bloqueado":
            bloqueados.append(payload)
        else:
            falhas.append(payload)

    return {"movidos": movidos, "bloqueados": bloqueados, "falhas": falhas}


def ciclo1_vencidos_para_analise_api(client, *, tag: str = "[PRAZO][1_VENCIDOS_API]") -> Dict[str, Any]:
    """Etapa 1 (API): Prazos Vencidos (Liq/Exec) → movimenta todos para Análise."""
    from pje_api.filtro_analise import (
        FASES_LIQUIDACAO_EXECUCAO,
        ID_AGRUPAMENTO_PRAZOS_VENCIDOS,
        NOME_TRANSICAO_ANALISE,
    )

    processos = client.listar_agrupamento_processos(
        ID_AGRUPAMENTO_PRAZOS_VENCIDOS,
        fases=list(FASES_LIQUIDACAO_EXECUCAO),
    )
    logger.info("%s Encontrados %d processo(s) em Prazos Vencidos (Liq/Exec)", tag, len(processos))
    if not processos:
        return {"ok": True, "total": 0, "movidos": [], "bloqueados": [], "falhas": []}

    res_mov = _movimentar_processos_api(client, processos, NOME_TRANSICAO_ANALISE, tag=tag)
    logger.info(
        "%s Concluído | total=%d movidos=%d bloqueados=%d falhas=%d",
        tag, len(processos), len(res_mov["movidos"]), len(res_mov["bloqueados"]), len(res_mov["falhas"]),
    )
    return {"ok": True, "total": len(processos), **res_mov}


def ciclo2_3_analise_api(
    client,
    *,
    ids_escaninho_cache: Optional[set] = None,
    cache_prazo: Optional[Dict[Any, str]] = None,
    tag_mov: str = "[PRAZO][2_ANALISE_MOV_API]",
    tag_liv: str = "[PRAZO][3_ANALISE_LIVRES_API]",
) -> Dict[str, Any]:
    """Etapas 2 e 3 (API) em Análise (Liq/Exec, tarefa 500):
    - Etapa 2: não-livres (com GIGS/comentário/responsável) → Cumprimento de providências.
    - Etapa 3: livres com 'Aguardando prazo' disponível → Aguardando prazo;
               livres com 'Aguardando prazo' indisponível → GIGS `-1//xs1` via API.
    """
    from pje_api.filtro_analise import (
        FASES_LIQUIDACAO_EXECUCAO,
        ID_AGRUPAMENTO_ANALISE,
        ID_TAREFA_ANALISE,
        NOME_TAREFA_ANALISE,
        NOME_TRANSICAO_AGUARDANDO_PRAZO,
        NOME_TRANSICAO_CUMPRIMENTO,
        classificar_processos_agrupamento,
    )

    logger.info("%s Iniciando classificação da Análise (Liq/Exec)...", tag_mov)
    classif = classificar_processos_agrupamento(
        client,
        ID_AGRUPAMENTO_ANALISE,
        fases=FASES_LIQUIDACAO_EXECUCAO,
        id_tarefa=ID_TAREFA_ANALISE,
        nome_tarefa=NOME_TAREFA_ANALISE,
        confirmar_gigs_individual=True,
        consultar_escaninho=True,
        ids_escaninho_cache=ids_escaninho_cache,
        verificar_aguardando_prazo_nos_livres=True,
        excetuar_apenas_xs1=True,
    )
    nao_livres = classif["nao_livres"]
    apenas_xs1 = classif.get("apenas_xs1") or []
    livres = classif["livres"]
    ids_escaninho = classif["ids_escaninho"]

    logger.info(
        "%s Não-livres para Cumprimento de providências: %d (apenas_xs1 excetuados=%d | doc_nao_apreciado preservados=%d)",
        tag_mov, len(nao_livres), len(apenas_xs1), len(classif["com_doc_nao_apreciado"]),
    )
    res_nao_livres = (
        _movimentar_processos_api(client, nao_livres, NOME_TRANSICAO_CUMPRIMENTO, tag=tag_mov)
        if nao_livres
        else {"movidos": [], "bloqueados": [], "falhas": []}
    )

    para_ag_prazo = [p for p in livres if p.aguardando_prazo_disponivel is True]
    para_xs1 = [p for p in livres if p.aguardando_prazo_disponivel is False]
    sem_status = [p for p in livres if p.aguardando_prazo_disponivel is None]

    logger.info(
        "%s Livres=%d | aguardando_prazo=%d | xs1_api=%d | sem_status=%d",
        tag_liv, len(livres), len(para_ag_prazo), len(para_xs1), len(sem_status),
    )
    res_ag_prazo = (
        _movimentar_processos_api(client, para_ag_prazo, NOME_TRANSICAO_AGUARDANDO_PRAZO, tag=tag_liv)
        if para_ag_prazo
        else {"movidos": [], "bloqueados": [], "falhas": []}
    )
    res_xs1 = (
        _criar_gigs_xs1_em_lote_api(client, para_xs1, dias=-1, observacao="xs1", cache_prazo=cache_prazo, tag=tag_liv)
        if para_xs1
        else {"criadas": [], "falhas": []}
    )

    return {
        "ok": True,
        "ids_escaninho": ids_escaninho,
        "diagnostico": classif["diagnostico"],
        "nao_livres": {"total": len(nao_livres), **res_nao_livres},
        "livres": {
            "total": len(livres),
            "movidos_aguardando_prazo": res_ag_prazo["movidos"],
            "falhas_movimento": res_ag_prazo["falhas"],
            "gigs_xs1_criadas": res_xs1["criadas"],
            "falhas_gigs": res_xs1["falhas"],
            "sem_status": [p.numero_processo for p in sem_status],
        },
    }


def ciclo4_cumprimento_livres_api(
    client,
    *,
    ids_escaninho_cache: Optional[set] = None,
    cache_prazo: Optional[Dict[Any, str]] = None,
    tag: str = "[PRAZO][4_CUMPRIMENTO_API]",
) -> Dict[str, Any]:
    """Etapa 4 (API): Cumprimento de Providências (agrupamento 6, todas as fases) livres → GIGS `-1//xs1`."""
    from pje_api.filtro_analise import (
        ID_AGRUPAMENTO_CUMPRIMENTO,
        classificar_processos_agrupamento,
    )

    logger.info("%s Iniciando classificação do Cumprimento de Providências...", tag)
    classif = classificar_processos_agrupamento(
        client,
        ID_AGRUPAMENTO_CUMPRIMENTO,
        fases=None,
        id_tarefa=None,
        confirmar_gigs_individual=True,
        consultar_escaninho=True,
        ids_escaninho_cache=ids_escaninho_cache,
        verificar_aguardando_prazo_nos_livres=False,
    )
    livres = classif["livres"]
    logger.info(
        "%s Total=%d | livres=%d | nao_livres=%d | doc_nao_apreciado=%d",
        tag,
        classif["diagnostico"]["total"],
        len(livres),
        len(classif["nao_livres"]),
        len(classif["com_doc_nao_apreciado"]),
    )
    res_xs1 = (
        _criar_gigs_xs1_em_lote_api(client, livres, dias=-1, observacao="xs1", cache_prazo=cache_prazo, tag=tag)
        if livres
        else {"criadas": [], "falhas": []}
    )
    return {
        "ok": True,
        "diagnostico": classif["diagnostico"],
        "total_livres": len(livres),
        "gigs_xs1_criadas": res_xs1["criadas"],
        "falhas_gigs": res_xs1["falhas"],
    }


def loop_prazo(driver) -> ResultadoExecucao:
    """Executa o fluxo Prazo completo em 4 etapas 100% via API REST antes do P2B:
    1. Prazos Vencidos (Liq/Exec) → Análise
    2. Análise (Liq/Exec) não-livres → Cumprimento de providências
    3. Análise (Liq/Exec) livres → Aguardando prazo (se disponível) ou GIGS `-1//xs1`
    4. Cumprimento de providências livres → GIGS `-1//xs1`
    """
    from Fix.variaveis import cliente_para

    logger.info(
        "[PRAZO] Iniciando fluxo 100%% API (1:Vencidos→Análise | 2:Análise não-livres→Cumprimento | "
        "3:Análise livres→Ag.Prazo/xs1 | 4:Cumprimento livres→xs1)"
    )
    try:
        client = cliente_para(driver)
        cache_prazo: Dict[Any, str] = {}

        res1 = ciclo1_vencidos_para_analise_api(client)
        # Etapa 1 zerada NÃO interrompe o fluxo: as etapas 2/3 (Análise) e 4 (Cumprimento)
        # rodam sempre, independentemente de haver vencidos para movimentar.
        if not res1.get("total"):
            logger.info(
                "[PRAZO][1_VENCIDOS_API] Nenhum vencido encontrado; seguindo para Análise "
                "(etapas 2/3) e Cumprimento (etapa 4).",
            )
        res23 = ciclo2_3_analise_api(client, cache_prazo=cache_prazo)
        res4 = ciclo4_cumprimento_livres_api(
            client,
            ids_escaninho_cache=res23.get("ids_escaninho"),
            cache_prazo=cache_prazo,
        )

        logger.info(
            "[PRAZO] Concluído (API) | vencidos→analise=%d | analise→cumprimento=%d | "
            "analise→ag_prazo=%d | analise_xs1=%d | cumprimento_xs1=%d",
            len(res1["movidos"]),
            len(res23["nao_livres"]["movidos"]),
            len(res23["livres"]["movidos_aguardando_prazo"]),
            len(res23["livres"]["gigs_xs1_criadas"]),
            len(res4["gigs_xs1_criadas"]),
        )
        return ResultadoExecucao(
            sucesso=True,
            status="OK",
            detalhes={
                "prazos_vencidos": res1,
                "analise_nao_livres": res23["nao_livres"],
                "analise_livres": res23["livres"],
                "cumprimento_providencias": res4,
                "ciclo0": True,
                "ciclo3": True,
            },
        )
    except Exception as exc:
        logger.error("[PRAZO] Erro crítico no fluxo Prazo (API): %s", exc)
        return ResultadoExecucao(
            sucesso=False,
            status="ERRO",
            erro=str(exc),
            detalhes={"erro": str(exc)},
        )
