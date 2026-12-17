"""fluxos/peticao/conferir_habilitacao.py — Conferência de Habilitação (polo passivo / DOM).

Varre todas as execuções do script de Petição em `logs_execucao/` desde ontem
(ou data informada), coleta todos os processos com petição do tipo Habilitação,
verifica via API se ainda há parte no polo passivo sem advogado (ignorando PJDP)
e, se todos já tiverem advogado, remove chips de Domicílio Eletrônico e o
lembrete post-it "renovei via/por correios" (ou "renovei por carreios"), se houver.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fluxos.peticao.conferir_esclarecimentos import (
    _RE_PET_EXEC,
    _normalizar,
    encontrar_logs_peticao_desde,
)

logger = logging.getLogger(__name__)

CHIPS_DOMICILIO_ELETRONICO: Tuple[str, ...] = (
    "Domicilio Eletronico - Ciencia Automatica",
    "Domicilio Eletronico - Prazo de Ciencia Expirado",
    "Domicilio Eletronico - Prazo de Resposta Excedido",
    "Domicilio Eletronico - Erro na Transmissao",
    "Domicilio Eletronico",
)

MARCADORES_LEMBRETE_CORREIOS: Tuple[str, ...] = (
    "renovei via correios",
    "renovei por correios",
    "renovei por carreios",
    "renovei via correio",
    "renovei por correio",
    "renovado por correio",
    "renovado via correio",
)


def _tipo_eh_habilitacao(tipo_peticao: str) -> bool:
    norm = _normalizar(tipo_peticao)
    if "habilitacao" not in norm:
        return False
    if "credito" in norm:
        return False
    return True


def extrair_processos_habilitacao_dos_logs(
    caminhos_logs: Sequence[Path],
) -> List[Dict[str, Any]]:
    """Extrai processos únicos (em ordem) com petição do tipo Habilitação."""
    encontrados: List[Dict[str, Any]] = []
    vistos: set[str] = set()

    for caminho in caminhos_logs:
        try:
            linhas = Path(caminho).read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as e:
            logger.warning("[CONF_HAB] Falha ao ler log %s: %s", caminho, e)
            continue

        for linha in linhas:
            m = _RE_PET_EXEC.search(linha)
            if not m:
                continue
            bucket = m.group(1).strip()
            cnj = m.group(2).strip()
            tipo = m.group(3).strip()
            if not _tipo_eh_habilitacao(tipo):
                continue
            if cnj in vistos:
                continue
            vistos.add(cnj)
            encontrados.append({
                "numero": cnj,
                "bucket": bucket,
                "tipo": tipo,
                "log": Path(caminho).name,
            })

    return encontrados


def _resolver_api_client(driver_ou_client: Any):
    if driver_ou_client is None:
        return None
    if hasattr(driver_ou_client, "id_processo_por_numero") and hasattr(
        driver_ou_client, "partes"
    ):
        return driver_ou_client
    from Fix.variaveis import cliente_para

    return cliente_para(driver_ou_client)


def _analisar_polo_passivo(partes_raw: Any) -> Dict[str, Any]:
    """Classifica partes do polo passivo em PJDP, com advogado e sem advogado."""
    passivos: List[Dict[str, Any]] = []
    if isinstance(partes_raw, dict):
        passivos = (
            partes_raw.get("PASSIVO")
            or partes_raw.get("passivo")
            or partes_raw.get("reu")
            or []
        )
    elif isinstance(partes_raw, list):
        passivos = [
            p
            for p in partes_raw
            if isinstance(p, dict)
            and (
                (p.get("polo") or p.get("tipoPolo") or "").upper() == "PASSIVO"
                or (p.get("tipo") or "").upper() == "REU"
            )
        ]

    pjdp: List[str] = []
    com_advogado: List[str] = []
    sem_advogado: List[str] = []

    for p in passivos:
        if not isinstance(p, dict):
            continue
        if p.get("inativo") is True or p.get("ativo") is False:
            continue
        nome = (p.get("nome") or p.get("nomeParte") or "").strip() or "<sem nome>"
        if p.get("procuradoria"):
            pjdp.append(nome)
            continue
        reps = (
            p.get("representantes")
            or p.get("representante")
            or p.get("procuradores")
            or []
        )
        if bool(reps):
            com_advogado.append(nome)
        else:
            sem_advogado.append(nome)

    return {
        "pjdp": pjdp,
        "com_advogado": com_advogado,
        "sem_advogado": sem_advogado,
        "todos_com_advogado": len(sem_advogado) == 0,
    }


def _etiquetas_domicilio_do_processo(client: Any, id_processo: Any) -> Optional[List[Dict[str, Any]]]:
    """Retorna etiquetas de Domicílio Eletrônico (`{id, nome}`) do processo via API (ou None se falhar)."""
    try:
        pid = int(id_processo)
        res = client.gateway_get(
            f"/pje-etiquetas-api/api/processos/{pid}/etiquetas",
            timeout=15,
        )
        itens = None
        if res.get("ok"):
            data = res.get("data")
            if isinstance(data, list):
                itens = data
            elif isinstance(data, dict):
                itens = data.get("resultado") or data.get("content") or data.get("etiquetas")
        if itens is None:
            res_lote = client.gateway_post(
                "/pje-etiquetas-api/api/etiquetas/etiquetasprocessos",
                json_data={"idsProcesso": [pid]},
                timeout=20,
            )
            if not res_lote.get("ok"):
                return None
            dados = res_lote.get("data") or []
            if not isinstance(dados, list):
                return None
            itens = []
            for bloco in dados:
                if isinstance(bloco, dict):
                    itens.extend(bloco.get("etiquetas") or [])

        encontradas: List[Dict[str, Any]] = []
        for et in itens or []:
            if not isinstance(et, dict):
                continue
            sub = et.get("etiqueta") if isinstance(et.get("etiqueta"), dict) else {}
            inst = et.get("etiquetaInstancia") if isinstance(et.get("etiquetaInstancia"), dict) else {}
            inst_sub = inst.get("etiqueta") if isinstance(inst.get("etiqueta"), dict) else {}
            nome = str(
                et.get("nome")
                or et.get("nomeEtiqueta")
                or et.get("descricao")
                or inst.get("nome")
                or inst.get("descricao")
                or inst_sub.get("nome")
                or sub.get("nome")
                or ""
            ).strip()
            id_et = et.get("id") or et.get("idEtiqueta") or inst.get("id") or sub.get("id")
            if "domicilio eletronico" in _normalizar(nome):
                encontradas.append({"id": id_et, "nome": nome})
        return encontradas
    except Exception as e:
        logger.debug("[CONF_HAB] Falha ao consultar etiquetas proc=%s: %s", id_processo, e)
        return None


def _remover_etiquetas_api(client: Any, id_processo: Any, etiquetas: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """Remove etiquetas via `DELETE /pje-etiquetas-api/api/processos/{pid}/etiquetas/{idEt}`."""
    pid = int(id_processo)
    removidas: List[str] = []
    falhas: List[str] = []
    for et in etiquetas:
        nome = str(et.get("nome") or "")
        id_et = et.get("id")
        if not id_et:
            falhas.append(nome or "<sem_id>")
            continue
        try:
            url = f"{client.base_url}/pje-etiquetas-api/api/processos/{pid}/etiquetas/{int(id_et)}"
            resp = client.sess.delete(url, headers=client._headers(), timeout=15)
            if resp.ok:
                removidas.append(nome)
            else:
                falhas.append(nome)
        except Exception:
            falhas.append(nome)
    return removidas, falhas


def _postits_correios_do_processo(client: Any, id_processo: Any) -> List[Dict[str, Any]]:
    """Retorna post-its do processo cujo título/conteúdo corresponda a 'renovei ... correios/carreios'."""
    try:
        postits = client.listar_postits(id_processo) or []
    except Exception as e:
        logger.debug("[CONF_HAB] Falha ao listar post-its proc=%s: %s", id_processo, e)
        return []

    casados: List[Dict[str, Any]] = []
    for p in postits:
        if not isinstance(p, dict):
            continue
        titulo = str(p.get("titulo") or "").strip()
        conteudo = str(
            p.get("textoPostit") or p.get("texto") or p.get("conteudo") or ""
        ).strip()
        blob = _normalizar(f"{titulo} {conteudo}")
        if any(m in blob for m in MARCADORES_LEMBRETE_CORREIOS):
            casados.append({"id": p.get("id"), "titulo": titulo, "conteudo": conteudo})
    return casados


def _remover_postits_api(client: Any, id_processo: Any, postits: List[Dict[str, Any]]) -> Tuple[int, List[Dict[str, Any]]]:
    """Remove post-its via `DELETE /pje-comum-api/api/processos/id/{pid}/postits/{idPostit}`."""
    pid = int(id_processo)
    removidos = 0
    restantes: List[Dict[str, Any]] = []
    for p in postits:
        id_postit = p.get("id")
        if not id_postit:
            restantes.append(p)
            continue
        try:
            url = f"{client.base_url}/pje-comum-api/api/processos/id/{pid}/postits/{int(id_postit)}"
            resp = client.sess.delete(url, headers=client._headers(), timeout=15)
            if resp.ok:
                removidos += 1
            else:
                restantes.append(p)
        except Exception:
            restantes.append(p)
    return removidos, restantes


def limpar_dom_se_passivo_com_advogado(
    driver_ou_client: Any,
    id_processo: Any,
    numero_processo: str = "",
    *,
    dry_run: bool = False,
    ja_no_processo: bool = False,
) -> Dict[str, Any]:
    """Verifica polo passivo (ignorando PJDP); se todos têm advogado, remove chips DOM e lembrete correios."""
    client = _resolver_api_client(driver_ou_client)
    if not client or not id_processo:
        return {"ok": False, "acao": "erro", "erro": "client_ou_id_indisponivel"}

    partes_raw = client.partes(str(id_processo))
    if partes_raw is None:
        return {"ok": False, "acao": "erro", "erro": "falha_api_partes"}

    analise = _analisar_polo_passivo(partes_raw)
    if not analise["todos_com_advogado"]:
        logger.info(
            "[CONF_HAB] %s: ainda há polo passivo sem advogado (%s) — mantendo chips/lembretes",
            numero_processo or id_processo,
            ", ".join(analise["sem_advogado"]),
        )
        return {
            "ok": True,
            "acao": "pendente_sem_advogado",
            "sem_advogado": analise["sem_advogado"],
            "pjdp": analise["pjdp"],
        }

    chips_dom = _etiquetas_domicilio_do_processo(client, id_processo)
    lembretes = _postits_correios_do_processo(client, id_processo)

    precisa_chips = chips_dom is None or len(chips_dom) > 0
    precisa_lembretes = len(lembretes) > 0

    if not precisa_chips and not precisa_lembretes:
        return {
            "ok": True,
            "acao": "nada_a_remover",
            "pjdp": analise["pjdp"],
        }

    if dry_run:
        return {
            "ok": True,
            "acao": "dry_run",
            "chips_dom": [e.get("nome") for e in chips_dom] if chips_dom is not None else None,
            "lembretes": lembretes,
        }

    chips_ok = True
    chips_removidos_api: List[str] = []
    precisa_chips_dom = False
    if precisa_chips:
        if chips_dom:
            chips_removidos_api, chips_falhas = _remover_etiquetas_api(client, id_processo, chips_dom)
            if chips_falhas:
                precisa_chips_dom = True
        else:
            precisa_chips_dom = True

    lembretes_removidos_api = 0
    lembretes_restantes: List[Dict[str, Any]] = []
    if precisa_lembretes:
        lembretes_removidos_api, lembretes_restantes = _remover_postits_api(client, id_processo, lembretes)

    lembretes_removidos_dom = 0
    tem_driver = hasattr(driver_ou_client, "get")
    if (precisa_chips_dom or lembretes_restantes) and tem_driver:
        res_dom = _remover_chips_e_lembretes_dom(
            driver_ou_client,
            numero_processo or str(id_processo),
            id_processo,
            remover_chips=precisa_chips_dom,
            lembretes=lembretes_restantes,
            navegar=not ja_no_processo,
        )
        if precisa_chips_dom:
            chips_ok = bool(res_dom.get("chips_ok"))
        lembretes_removidos_dom = int(res_dom.get("lembretes_removidos", 0))
    elif precisa_chips_dom or lembretes_restantes:
        chips_ok = not precisa_chips_dom

    total_lem_rem = lembretes_removidos_api + lembretes_removidos_dom
    ok_final = chips_ok and (total_lem_rem >= len(lembretes))
    return {
        "ok": ok_final,
        "acao": "limpo" if ok_final else "parcial",
        "chips_removidos_api": chips_removidos_api,
        "chips_ok": chips_ok,
        "lembretes_removidos": total_lem_rem,
        "lembretes_esperados": len(lembretes),
    }


def _remover_chips_e_lembretes_dom(
    driver: Any,
    cnj: str,
    id_processo: Any,
    *,
    remover_chips: bool,
    lembretes: List[Dict[str, Any]],
    navegar: bool = True,
) -> Dict[str, Any]:
    """Abre `/processo/{id}/detalhe` (se `navegar=True`) e remove chips de Domicílio Eletrônico e lembretes alvo."""
    from Fix import espera
    from Fix.core import aguardar_renderizacao_nativa
    from Fix.extracao import remover_lembrete_posit
    from Fix.variaveis import url_processo_detalhe
    from atos.movimentos_chips import def_chip

    if navegar:
        url = url_processo_detalhe(id_processo, rota="detalhe")
        driver.get(url)
        aguardar_renderizacao_nativa(driver, "pje-lista-etiquetas, pje-visualizador-post-its, mat-card", timeout=15)
        espera.assentar(driver, 0.5)

    chips_ok = True
    if remover_chips:
        chips_ok = bool(
            def_chip(
                driver,
                numero_processo=cnj,
                observacao="Remover chips domicilio eletronico (habilitacao)",
                chips_para_remover=list(CHIPS_DOMICILIO_ELETRONICO),
                debug=True,
            )
        )

    lembretes_removidos = 0
    for lem in lembretes:
        titulo = lem.get("titulo") or ""
        conteudo = lem.get("conteudo") or ""
        ok = remover_lembrete_posit(
            driver,
            titulo=titulo,
            conteudo=conteudo[:80] if conteudo else None,
            debug=True,
        )
        if not ok and titulo:
            ok = remover_lembrete_posit(driver, titulo=titulo, conteudo=None, debug=True)
        if not ok:
            for marcador in MARCADORES_LEMBRETE_CORREIOS:
                if remover_lembrete_posit(driver, titulo="", conteudo=marcador, debug=True):
                    ok = True
                    break
        if ok:
            lembretes_removidos += 1

    return {
        "chips_ok": chips_ok,
        "lembretes_removidos": lembretes_removidos,
        "lembretes_esperados": len(lembretes),
    }


def executar_conferir_habilitacao(
    driver_ou_client: Any,
    *,
    desde: Optional[date] = None,
    log_dir: str = "logs_execucao",
    ignorar_caminho: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Confere petições de Habilitação desde ontem e limpa DOM/lembrete quando polo passivo já tem advogado."""
    data_min = desde if desde is not None else (date.today() - timedelta(days=1))
    logs = encontrar_logs_peticao_desde(
        desde=data_min,
        log_dir=log_dir,
        ignorar_caminho=ignorar_caminho,
    )
    logger.info(
        "[CONF_HAB] Logs de Petição desde %s: %d (%s)",
        data_min.isoformat(),
        len(logs),
        ", ".join(p.name for p in logs) if logs else "nenhum",
    )

    processos = extrair_processos_habilitacao_dos_logs(logs)
    logger.info("[CONF_HAB] Processos com petição de Habilitação: %d", len(processos))

    if not processos:
        return {
            "sucesso": True,
            "status": "SEM_PROCESSOS",
            "desde": data_min.isoformat(),
            "logs": [p.name for p in logs],
            "total": 0,
            "limpos": 0,
            "pendentes_sem_adv": 0,
            "nada_a_remover": 0,
            "erros": 0,
            "detalhes": [],
        }

    client = _resolver_api_client(driver_ou_client)
    tem_driver = hasattr(driver_ou_client, "get")
    if not client:
        if dry_run:
            detalhes_dry = []
            for idx, item in enumerate(processos, start=1):
                logger.info(
                    "[CONF_HAB][DRY-RUN] (%d/%d) %s | %s | log=%s",
                    idx,
                    len(processos),
                    item["numero"],
                    item["tipo"],
                    item["log"],
                )
                detalhes_dry.append({**item, "acao": "dry_run_sem_api"})
            return {
                "sucesso": True,
                "status": "DRY_RUN",
                "desde": data_min.isoformat(),
                "logs": [p.name for p in logs],
                "total": len(processos),
                "limpos": 0,
                "pendentes_sem_adv": 0,
                "nada_a_remover": 0,
                "erros": 0,
                "detalhes": detalhes_dry,
            }
        logger.error("[CONF_HAB] PjeApiClient indisponível.")
        return {
            "sucesso": False,
            "status": "FALHA",
            "erro": "PjeApiClient indisponível",
            "desde": data_min.isoformat(),
            "logs": [p.name for p in logs],
            "total": len(processos),
            "limpos": 0,
            "pendentes_sem_adv": 0,
            "nada_a_remover": 0,
            "erros": len(processos),
            "detalhes": [],
        }

    limpos = 0
    pendentes_sem_adv = 0
    nada_a_remover = 0
    erros = 0
    detalhes: List[Dict[str, Any]] = []

    for idx, item in enumerate(processos, start=1):
        cnj = item["numero"]
        try:
            id_proc = client.id_processo_por_numero(cnj)
            if not id_proc:
                logger.warning("[CONF_HAB] (%d/%d) %s: id_processo não encontrado", idx, len(processos), cnj)
                erros += 1
                detalhes.append({**item, "acao": "erro", "erro": "id_processo_nao_encontrado"})
                continue

            res_limp = limpar_dom_se_passivo_com_advogado(
                driver_ou_client,
                id_proc,
                cnj,
                dry_run=dry_run,
                ja_no_processo=False,
            )
            acao = res_limp.get("acao", "erro")
            if acao == "pendente_sem_advogado":
                pendentes_sem_adv += 1
            elif acao == "nada_a_remover":
                logger.info(
                    "[CONF_HAB] (%d/%d) %s: todos com advogado (PJDP=%d), sem chip DOM nem lembrete correios",
                    idx,
                    len(processos),
                    cnj,
                    len(res_limp.get("pjdp") or []),
                )
                nada_a_remover += 1
            elif acao == "dry_run":
                logger.info(
                    "[CONF_HAB][DRY-RUN] (%d/%d) %s: todos com advogado -> removeria chips=%s lembretes=%d",
                    idx,
                    len(processos),
                    cnj,
                    res_limp.get("chips_dom") if res_limp.get("chips_dom") is not None else "verificar_dom",
                    len(res_limp.get("lembretes") or []),
                )
            elif acao == "limpo":
                limpos += 1
                logger.info(
                    "[CONF_HAB] (%d/%d) %s: limpo (chips_api=%s chips_ok=%s lembretes=%d/%d)",
                    idx,
                    len(processos),
                    cnj,
                    res_limp.get("chips_removidos_api"),
                    res_limp.get("chips_ok"),
                    res_limp.get("lembretes_removidos", 0),
                    res_limp.get("lembretes_esperados", 0),
                )
            else:
                erros += 1
                logger.warning("[CONF_HAB] (%d/%d) %s: %s (%s)", idx, len(processos), cnj, acao, res_limp.get("erro"))
            detalhes.append({**item, "id_processo": id_proc, **res_limp})
        except Exception as e:
            logger.error("[CONF_HAB] (%d/%d) %s: exceção %s: %s", idx, len(processos), cnj, type(e).__name__, e)
            erros += 1
            detalhes.append({**item, "acao": "erro", "erro": f"{type(e).__name__}: {e}"})

    sucesso = erros == 0
    logger.info(
        "[CONF_HAB] Resumo: total=%d limpos=%d pendentes_sem_adv=%d nada_a_remover=%d erros=%d",
        len(processos),
        limpos,
        pendentes_sem_adv,
        nada_a_remover,
        erros,
    )
    return {
        "sucesso": sucesso,
        "status": "SUCESSO" if sucesso else "PARCIAL",
        "desde": data_min.isoformat(),
        "logs": [p.name for p in logs],
        "total": len(processos),
        "limpos": limpos,
        "pendentes_sem_adv": pendentes_sem_adv,
        "nada_a_remover": nada_a_remover,
        "erros": erros,
        "detalhes": detalhes,
    }


__all__ = [
    "CHIPS_DOMICILIO_ELETRONICO",
    "MARCADORES_LEMBRETE_CORREIOS",
    "extrair_processos_habilitacao_dos_logs",
    "limpar_dom_se_passivo_com_advogado",
    "executar_conferir_habilitacao",
]
