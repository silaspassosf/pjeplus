"""fluxos/pec/assinar_pendentes.py — Fluxo corretor: Assinar PEC Pendente.

Lê o último log de execução de PEC em `logs_execucao/`, filtra os processos que
executaram comunicação (`pec_`) com `assinar=True` (excluindo `ato_`), localiza
rascunhos pendentes via API (portado de `RoboPJE/src/pje-api/pec/ato-agrupado.ts`
e `assinatura.ts`), assina o 1º processo sempre em driver VISÍVEL aguardando
confirmação do usuário, transfere os cookies de sessão validados para o driver
headless e assina os demais em headless (API-first com fallback DOM).
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_RE_CNJ = re.compile(r"\b(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})\b")
_RE_TAREFA_PEC = re.compile(
    r"\[PROGRESSO_PEC\].*?Tarefa marcada (?:como executada|com erro):\s*"
    r"(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})(?:::id:(\d+))?(?:::(.*))?$"
)
_RE_AQUECIMENTO_PEC = re.compile(
    r"\[PEC\]\[ASSINATURA\]\s+processo=(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})"
)

_MARCADORES_LOG_PEC = (
    "[PECAPIClient]",
    "[PROGRESSO_PEC]",
    "[PEC][ASSINATURA]",
    "[PEC] D-1",
)

_MARCADORES_ASSINATURA_COMUNICACAO = (
    "abrindo /minutas apenas para assinatura",
    "botão assinar disponível",
    "botao assinar disponivel",
    "botão assinar ato(s) clicado",
    "botao assinar ato(s) clicado",
    'dialog "validacao por dispositivo movel"',
    "assinatura pós-api",
    "assinatura pos-api",
    "falha ao salvar/assinar minuta final",
    "botão assinar não habilitou",
    "botao assinar nao habilitou",
)

_ACOES_PEC_COM_ASSINATURA = (
    "_xs_sigilo",
    "_xs_exequente_pessoal",
    "pec_sigilo",
    "pec_exeq",
    "xs sigilo",
    "xs pec exequente pessoal",
    "xs exequente pessoal",
)


def encontrar_ultimo_log_pec(
    log_dir: str = "logs_execucao",
    ignorar_caminho: Optional[str] = None,
) -> Optional[Path]:
    """Retorna o arquivo `.log` mais recente em `log_dir` que contenha execução de PEC."""
    pasta = Path(log_dir)
    if not pasta.exists() or not pasta.is_dir():
        return None

    ignorar_res = Path(ignorar_caminho).resolve() if ignorar_caminho else None
    candidatos = sorted(
        pasta.glob("*.log"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for arq in candidatos:
        try:
            if ignorar_res and arq.resolve() == ignorar_res:
                continue
            texto = arq.read_text(encoding="utf-8", errors="replace")
            if any(m in texto for m in _MARCADORES_LOG_PEC):
                return arq
        except Exception:
            continue
    return None


def _bloco_eh_pec_com_assinatura(linhas_bloco: List[str], obs: str = "") -> bool:
    """True se o bloco corresponde a comunicação PEC (`pec_`) com `assinar=True` (não `ato_`)."""
    bloco_low = "\n".join(linhas_bloco).lower()
    obs_low = (obs or "").strip().lower()

    tem_comunicacao = "[comunicacao" in bloco_low or "comunicacao processual" in bloco_low
    tem_ato = "[ato]" in bloco_low or "[ato-api]" in bloco_low or "[cls]" in bloco_low

    # Exclui explicitamente blocos que são apenas ato_ (sem comunicação PEC).
    if tem_ato and not tem_comunicacao:
        return False

    if any(tok in bloco_low for tok in _ACOES_PEC_COM_ASSINATURA):
        return True
    if any(tok in obs_low for tok in _ACOES_PEC_COM_ASSINATURA):
        return True
    if tem_comunicacao and any(m in bloco_low for m in _MARCADORES_ASSINATURA_COMUNICACAO):
        return True
    return False


def extrair_processos_pec_assinatura_do_log(caminho_log: Path) -> List[Dict[str, Any]]:
    """Extrai processos (sem duplicatas, em ordem) que tiveram `pec_` + `assinar=True` no log."""
    texto = Path(caminho_log).read_text(encoding="utf-8", errors="replace")
    linhas = texto.splitlines()

    encontrados: List[Dict[str, Any]] = []
    vistos: set[str] = set()
    bloco_atual: List[str] = []

    def _registrar(cnj: str, obs: str, id_ativ: Optional[str], erro_log: bool) -> None:
        if cnj in vistos:
            return
        vistos.add(cnj)
        encontrados.append({
            "numero": cnj,
            "obs": (obs or "").strip(),
            "id_atividade": id_ativ,
            "erro_log": erro_log,
        })

    for linha in linhas:
        # Linhas de resumo pós-tarefa pertencem ao processo anterior — não contaminam o próximo bloco.
        if "[PROGRESSO_PEC][" in linha or "Progresso salvo com segurança" in linha:
            continue

        bloco_atual.append(linha)

        m_aq = _RE_AQUECIMENTO_PEC.search(linha)
        if m_aq:
            cnj = m_aq.group(1)
            _registrar(cnj, "pec_aquecimento_assinatura", None, "sucesso=False" in linha)
            bloco_atual = []
            continue

        m_tar = _RE_TAREFA_PEC.search(linha)
        if m_tar:
            cnj = m_tar.group(1)
            id_ativ = m_tar.group(2)
            obs = (m_tar.group(3) or "").strip()
            erro_log = "marcada com erro" in linha.lower()
            if _bloco_eh_pec_com_assinatura(bloco_atual, obs=obs):
                _registrar(cnj, obs, id_ativ, erro_log)
            bloco_atual = []
            continue

        # Mantém janela limitada para não contaminar entre fluxos distintos no mesmo log.
        if "── fluxo:" in linha or "[PECAPIClient] Iniciando" in linha:
            bloco_atual = [linha]
        elif len(bloco_atual) > 120:
            bloco_atual = bloco_atual[-60:]

    return encontrados


def _extrair_lista_api(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for chave in ("resultado", "content", "itens", "lista", "dados"):
            val = data.get(chave)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def listar_minutas_temporarias_processo(client: Any, id_processo: int) -> List[Dict[str, Any]]:
    """Lista minutas temporárias de comunicação (rascunhos) via API (espelho RoboPJE)."""
    pid = int(id_processo)
    res = client.request_gateway(
        "GET",
        "/pje-comum-api/api/comunicacoesprocessuais/minutas/",
        params={
            "idProcesso": str(pid),
            "temporario": "true",
            "origemExpedientes": ["PEC_MENU", "NOTIFICACAO_EXPRESSA"],
        },
        timeout=20,
    )
    minutas = _extrair_lista_api(res.get("data")) if res.get("ok") else []
    if not minutas:
        res_tar = client.request_gateway(
            "GET",
            "/pje-comum-api/api/comunicacoesprocessuais/minutas/",
            params={
                "idProcesso": str(pid),
                "temporario": "true",
                "origemExpedientes": ["TAREFA"],
            },
            timeout=20,
        )
        if res_tar.get("ok"):
            minutas = _extrair_lista_api(res_tar.get("data"))

    return [
        m for m in minutas
        if isinstance(m.get("documentoProcessualPDF"), dict)
        and int(m["documentoProcessualPDF"].get("id") or 0) > 0
    ]


def assinar_minutas_comunicacao_api(
    client: Any,
    id_processo: int,
    minutas: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Assina minutas de comunicação pendentes via `/assinaturas2/certificadotribunal` (espelho RoboPJE)."""
    pid = int(id_processo)
    lista = minutas if minutas is not None else listar_minutas_temporarias_processo(client, pid)

    docs_principais: List[Dict[str, Any]] = []
    vistos: set[int] = set()
    for m in lista:
        pdf = m.get("documentoProcessualPDF") or {}
        id_doc = int(pdf.get("id") or 0)
        if not id_doc or id_doc in vistos:
            continue
        vistos.add(id_doc)
        anexos_payload = []
        for ax in (m.get("anexosPdf") or []):
            if not isinstance(ax, dict):
                continue
            id_ax = int(ax.get("id") or ax.get("idProcessoDocumento") or 0)
            if id_ax > 0:
                anexos_payload.append({"idProcesso": pid, "idProcessoDocumento": id_ax})
        docs_principais.append({
            "idProcesso": pid,
            "idProcessoDocumento": id_doc,
            "anexos": anexos_payload,
            "associados": [],
        })

    if not docs_principais:
        return {
            "ok": False,
            "quantidade": 0,
            "ids_documentos": [],
            "motivo": "Nenhuma minuta temporária encontrada para assinar via API.",
        }

    res = client.request_gateway(
        "POST",
        "/pje-comum-api/api/assinaturas2/certificadotribunal",
        params={
            "modoExecucao": "SEQUENCIAL",
            "esperarAssinaturas": "true",
        },
        json_data={
            "processos": [
                {
                    "idProcesso": pid,
                    "documentosPrincipais": docs_principais,
                    "nomeRecurso": "page:processo-comunicacao-processual",
                }
            ],
            "tipoAssinador": "OTP",
            "algoritmoAssinatura": "RSA_SHA256",
            "transitarNoFluxo": False,
            "otp": "",
            "otpPersistido": True,
        },
        headers={"Content-Type": "application/json"},
        timeout=30,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    erros_proc = [
        str(p.get("mensagemDeErro") or "").strip()
        for p in (data.get("processos") or [])
        if isinstance(p, dict) and str(p.get("mensagemDeErro") or "").strip()
    ]
    ids_docs = [d["idProcessoDocumento"] for d in docs_principais]
    if res.get("ok") and data.get("sucesso") is True and not erros_proc:
        return {
            "ok": True,
            "quantidade": len(docs_principais),
            "ids_documentos": ids_docs,
        }

    motivo = (
        (erros_proc[0] if erros_proc else None)
        or data.get("mensagem")
        or str(res.get("error") or "Assinatura via API não confirmada")
    )
    return {
        "ok": False,
        "quantidade": 0,
        "ids_documentos": ids_docs,
        "motivo": motivo,
    }


def _criar_driver_headless_com_cookies(
    cookies_origem: List[Dict[str, Any]],
    host: str,
    vt_mode: bool,
) -> Optional[Any]:
    """Cria driver HEADLESS injetando os cookies já validados pós-assinatura."""
    from Fix.core import criar_driver_pc, criar_driver_vt, finalizar_driver

    hl = criar_driver_vt(headless=True) if vt_mode else criar_driver_pc(headless=True)
    if not hl:
        return None
    try:
        n_ck = _aplicar_lista_cookies_no_driver(cookies_origem, hl, host)
        logger.info("[ASSINAR_PEC] Driver HEADLESS criado com %d cookie(s) pós-assinatura.", n_ck)
        hl.get(f"https://{host}/pjekz/gigs/meu-painel")
        return hl
    except Exception as e:
        logger.error("[ASSINAR_PEC] Falha ao preparar driver headless pós-assinatura: %s", e)
        try:
            finalizar_driver(hl)
        except Exception:
            pass
        return None


def _extrair_cookies_do_driver(origem: Any) -> List[Dict[str, Any]]:
    try:
        ctx_orig = getattr(origem, "context", None)
        if ctx_orig is not None and hasattr(ctx_orig, "cookies"):
            return list(ctx_orig.cookies() or [])
        return list(origem.get_cookies() or [])
    except Exception as e:
        logger.warning("[ASSINAR_PEC] Falha ao ler cookies do driver origem: %s", e)
        return []


def _aplicar_lista_cookies_no_driver(cookies: List[Dict[str, Any]], destino: Any, host: str) -> int:
    if not cookies:
        return 0
    ctx_dest = getattr(destino, "context", None)
    if ctx_dest is not None and hasattr(ctx_dest, "add_cookies"):
        pw_cookies = []
        for c in cookies:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            item = {
                "name": str(c["name"]),
                "value": str(c.get("value", "")),
                "domain": str(c.get("domain") or host),
                "path": str(c.get("path") or "/"),
            }
            if c.get("expires") is not None:
                item["expires"] = c["expires"]
            elif c.get("expiry") is not None:
                item["expires"] = c["expiry"]
            if c.get("httpOnly") is not None:
                item["httpOnly"] = bool(c["httpOnly"])
            if c.get("secure") is not None:
                item["secure"] = bool(c["secure"])
            if c.get("sameSite") in ("Strict", "Lax", "None"):
                item["sameSite"] = c["sameSite"]
            pw_cookies.append(item)
        try:
            ctx_dest.add_cookies(pw_cookies)
            return len(pw_cookies)
        except Exception as e:
            logger.warning("[ASSINAR_PEC] add_cookies em lote falhou (%s) — tentando individualmente", e)
            ok_count = 0
            for ck in pw_cookies:
                try:
                    ctx_dest.add_cookies([ck])
                    ok_count += 1
                except Exception:
                    pass
            return ok_count

    ok_count = 0
    for c in cookies:
        try:
            destino.add_cookie(c)
            ok_count += 1
        except Exception:
            pass
    return ok_count


def _transferir_cookies_entre_drivers(origem: Any, destino: Any, host: str) -> int:
    """Copia cookies da sessão (incluindo validação OTP/assinatura) entre drivers Playwright."""
    cookies = _extrair_cookies_do_driver(origem)
    return _aplicar_lista_cookies_no_driver(cookies, destino, host)


def _assinar_minutas_no_browser(driver: Any, host: str, id_processo: int, debug: bool = False) -> bool:
    """Abre `/comunicacoesprocessuais/minutas` do processo e conclui a assinatura da minuta pendente."""
    from Fix.core import aguardar_renderizacao_nativa
    from atos.comunicacao_finalizacao import salvar_minuta_final

    url_minutas = f"https://{host}/pjekz/processo/{id_processo}/comunicacoesprocessuais/minutas"
    logger.info("[ASSINAR_PEC] Abrindo minutas para assinatura: %s", url_minutas)
    driver.get(url_minutas)
    aguardar_renderizacao_nativa(driver, "tbody.cdk-drop-list tr.cdk-drag", "aparecer", 20)

    return bool(
        salvar_minuta_final(
            driver,
            sigilo=False,
            debug=debug,
            log=lambda msg: logger.info("%s", msg),
            executar_visibilidade=False,
            assinar=True,
            remover_endereco_invalido=False,
            pular_salvar_se_assinar_pronto=True,
        )
    )


def _criar_driver_visivel_com_cookies(
    cookies_origem: List[Dict[str, Any]],
    host: str,
    vt_mode: bool,
) -> Optional[Any]:
    """Cria driver VISÍVEL herdando cookies já extraídos (sem sobrepor instâncias Playwright)."""
    from Fix.core import criar_driver_pc, criar_driver_vt, finalizar_driver
    from Fix.utils import login_cpf, sessao_oauth_completa

    vis = criar_driver_vt(headless=False) if vt_mode else criar_driver_pc(headless=False)
    if not vis:
        return None
    try:
        n_ck = _aplicar_lista_cookies_no_driver(cookies_origem, vis, host)
        logger.info("[ASSINAR_PEC] Driver VISÍVEL criado com %d cookie(s) da sessão atual", n_ck)
        vis.get(f"https://{host}/pjekz/gigs/meu-painel")
        if not sessao_oauth_completa(vis):
            logger.info("[ASSINAR_PEC] Sessão não ativa no driver visível — autenticando via login_cpf...")
            if not login_cpf(vis, forcar=True):
                finalizar_driver(vis)
                return None
        return vis
    except Exception as e:
        logger.error("[ASSINAR_PEC] Falha ao preparar driver visível: %s", e)
        try:
            finalizar_driver(vis)
        except Exception:
            pass
        return None


def _carregar_client(driver: Any) -> Tuple[Any, str]:
    from Fix.variaveis import PjeApiClient, session_from_driver

    sess, host = session_from_driver(driver)
    if not sess or not host:
        raise RuntimeError("Sessão HTTP do PJe indisponível no driver.")
    return PjeApiClient(sess, host), host


def executar_assinar_pec_pendentes(
    driver: Any,
    *,
    driver_type: Any = None,
    log_dir: str = "logs_execucao",
    log_path: Optional[str] = None,
    log_atual: Optional[str] = None,
    processos_explicitos: Optional[List[str]] = None,
    debug: bool = False,
) -> Dict[str, Any]:
    """Fluxo corretor: assina rascunhos de comunicação PEC (`pec_` + `assinar=True`) do último log PEC."""
    from Fix.core import finalizar_driver
    from Fix.utils import salvar_cookies_sessao

    env_procs = (os.environ.get("PJEPLUS_ASSINAR_PROCESSOS") or "").strip()
    env_log = (os.environ.get("PJEPLUS_ASSINAR_LOG") or "").strip() or None

    caminho_log: Optional[Path] = None
    if processos_explicitos:
        candidatos = [{"numero": p.strip(), "obs": "explicito", "id_atividade": None, "erro_log": False} for p in processos_explicitos if p.strip()]
    elif env_procs:
        candidatos = [{"numero": p.strip(), "obs": "env", "id_atividade": None, "erro_log": False} for p in re.split(r"[,;\s]+", env_procs) if _RE_CNJ.fullmatch(p.strip())]
    else:
        caminho_log = Path(log_path or env_log) if (log_path or env_log) else encontrar_ultimo_log_pec(log_dir=log_dir, ignorar_caminho=log_atual)
        if not caminho_log or not caminho_log.exists():
            logger.warning("[ASSINAR_PEC] Nenhum log de execução PEC encontrado em %s.", log_dir)
            return {
                "sucesso": True,
                "status": "SEM_LOG_PEC",
                "log_origem": None,
                "candidatos": [],
                "com_rascunho": [],
                "assinados": [],
                "sem_rascunho": [],
                "erros": [],
            }
        logger.info("[ASSINAR_PEC] Lendo último log PEC: %s", caminho_log)
        candidatos = extrair_processos_pec_assinatura_do_log(caminho_log)

    if not candidatos:
        logger.info("[ASSINAR_PEC] Nenhum processo pec_ com assinar=True encontrado no log.")
        return {
            "sucesso": True,
            "status": "SEM_CANDIDATOS",
            "log_origem": str(caminho_log) if caminho_log else None,
            "candidatos": [],
            "com_rascunho": [],
            "assinados": [],
            "sem_rascunho": [],
            "erros": [],
        }

    logger.info(
        "[ASSINAR_PEC] %d processo(s) candidato(s) pec_ + assinar=True: %s",
        len(candidatos),
        [c["numero"] for c in candidatos],
    )

    client, host = _carregar_client(driver)
    com_rascunho: List[Dict[str, Any]] = []
    sem_rascunho: List[str] = []
    erros: List[Dict[str, Any]] = []

    for item in candidatos:
        cnj = item["numero"]
        try:
            pid_raw = client.id_processo_por_numero(cnj)
            if not pid_raw:
                logger.warning("[ASSINAR_PEC] %s: idProcesso não resolvido via API — pulando.", cnj)
                sem_rascunho.append(cnj)
                continue
            pid = int(pid_raw)
            minutas = listar_minutas_temporarias_processo(client, pid)
            if not minutas:
                logger.info("[ASSINAR_PEC] %s (id=%s): sem rascunho de comunicação pendente — pulando.", cnj, pid)
                sem_rascunho.append(cnj)
                continue
            logger.info("[ASSINAR_PEC] %s (id=%s): %d rascunho(s) de comunicação localizado(s).", cnj, pid, len(minutas))
            com_rascunho.append({**item, "id_processo": pid, "minutas": minutas})
        except Exception as e:
            logger.error("[ASSINAR_PEC] %s: erro ao consultar rascunho: %s", cnj, e)
            erros.append({"numero": cnj, "erro": str(e)})

    if not com_rascunho:
        logger.info("[ASSINAR_PEC] Nenhum rascunho de comunicação pendente encontrado nos candidatos.")
        return {
            "sucesso": len(erros) == 0,
            "status": "SEM_RASCUNHOS" if not erros else "ERRO",
            "log_origem": str(caminho_log) if caminho_log else None,
            "candidatos": [c["numero"] for c in candidatos],
            "com_rascunho": [],
            "assinados": [],
            "sem_rascunho": sem_rascunho,
            "erros": erros,
        }

    dt_val = getattr(driver_type, "value", str(driver_type or "")).lower()
    quer_headless_restante = "headless" in dt_val
    driver_eh_headless = bool(getattr(driver, "headless", False))
    vt_mode = "vt" in dt_val

    assinados: List[str] = []

    # ── 1º processo: SEMPRE em driver VISÍVEL esperando confirmação do usuário ──
    primeiro = com_rascunho[0]
    logger.info(
        "[ASSINAR_PEC] [1/%d] Assinando %s (id=%s) em modo VISÍVEL (aguardando confirmação do usuário)...",
        len(com_rascunho),
        primeiro["numero"],
        primeiro["id_processo"],
    )

    ok_primeiro = False
    cookies_pos_visivel: List[Dict[str, Any]] = []
    precisa_recriar_headless = False

    if driver_eh_headless:
        # Fecha o headless ANTES de abrir o visível (evita finalizar_driver parar o event loop do outro).
        cookies_pre = _extrair_cookies_do_driver(driver)
        try:
            finalizar_driver(driver)
        except Exception:
            pass
        driver = None
        precisa_recriar_headless = True

        vis = _criar_driver_visivel_com_cookies(cookies_pre, host, vt_mode=vt_mode)
        if not vis:
            erros.append({"numero": primeiro["numero"], "erro": "Falha ao abrir driver visível para 1ª assinatura"})
            return {
                "sucesso": False,
                "status": "ERRO_DRIVER_VISIVEL",
                "log_origem": str(caminho_log) if caminho_log else None,
                "candidatos": [c["numero"] for c in candidatos],
                "com_rascunho": [c["numero"] for c in com_rascunho],
                "assinados": assinados,
                "sem_rascunho": sem_rascunho,
                "erros": erros,
                "_driver": None,
            }
        try:
            ok_primeiro = _assinar_minutas_no_browser(vis, host, primeiro["id_processo"], debug=debug)
            if ok_primeiro:
                try:
                    salvar_cookies_sessao(vis, info_extra="pos_assinatura_pec_visivel")
                except Exception as e_ck:
                    logger.warning("[ASSINAR_PEC] Falha ao persistir cookies pós-assinatura: %s", e_ck)
                cookies_pos_visivel = _extrair_cookies_do_driver(vis)
        finally:
            try:
                finalizar_driver(vis)
            except Exception:
                pass
    else:
        # Driver já iniciou VISÍVEL (inclusive quando o usuário escolheu PC/VT Headless no fluxo L).
        ok_primeiro = _assinar_minutas_no_browser(driver, host, primeiro["id_processo"], debug=debug)
        if ok_primeiro:
            try:
                salvar_cookies_sessao(driver, info_extra="pos_assinatura_pec_visivel")
            except Exception as e_ck:
                logger.warning("[ASSINAR_PEC] Falha ao persistir cookies pós-assinatura: %s", e_ck)
            cookies_pos_visivel = _extrair_cookies_do_driver(driver)

    if ok_primeiro:
        assinados.append(primeiro["numero"])
        logger.info("[ASSINAR_PEC] ✅ [1/%d] %s assinado com sucesso.", len(com_rascunho), primeiro["numero"])
    else:
        logger.error("[ASSINAR_PEC] ❌ 1ª assinatura (%s) não concluída — abortando lote.", primeiro["numero"])
        erros.append({"numero": primeiro["numero"], "erro": "1ª assinatura visível não confirmada"})
        return {
            "sucesso": False,
            "status": "FALHA_PRIMEIRA_ASSINATURA",
            "log_origem": str(caminho_log) if caminho_log else None,
            "candidatos": [c["numero"] for c in candidatos],
            "com_rascunho": [c["numero"] for c in com_rascunho],
            "assinados": assinados,
            "sem_rascunho": sem_rascunho,
            "erros": erros,
            "_driver": driver,
        }

    # Se o usuário escolheu ambiente Headless, encerra o visível PRIMEIRO (liberando _pw_instancia)
    # e só então cria o driver HEADLESS com os cookies pós-assinatura!
    if len(com_rascunho) > 1 and (quer_headless_restante or precisa_recriar_headless):
        logger.info("[ASSINAR_PEC] Trocando de driver VISÍVEL para HEADLESS com os cookies da sessão...")
        if driver is not None:
            try:
                finalizar_driver(driver)
            except Exception:
                pass
            driver = None
        hl_novo = _criar_driver_headless_com_cookies(cookies_pos_visivel, host, vt_mode=vt_mode)
        if not hl_novo:
            erros.append({"numero": com_rascunho[1]["numero"], "erro": "Falha ao recriar driver headless pós-assinatura"})
            return {
                "sucesso": False,
                "status": "PARCIAL",
                "log_origem": str(caminho_log) if caminho_log else None,
                "candidatos": [c["numero"] for c in candidatos],
                "com_rascunho": [c["numero"] for c in com_rascunho],
                "assinados": assinados,
                "sem_rascunho": sem_rascunho,
                "erros": erros,
                "_driver": None,
            }
        driver = hl_novo

    # ── Demais processos (2º em diante): headless com cookies da sessão (API-first + fallback DOM) ──
    if len(com_rascunho) > 1:
        # Atualiza cliente HTTP a partir dos cookies recém-transferidos ao driver headless.
        client_pos, host_pos = _carregar_client(driver)
        for idx, item in enumerate(com_rascunho[1:], start=2):
            cnj = item["numero"]
            pid = item["id_processo"]
            logger.info("[ASSINAR_PEC] [%d/%d] Assinando %s (id=%s) em modo headless...", idx, len(com_rascunho), cnj, pid)
            try:
                minutas_atuais = listar_minutas_temporarias_processo(client_pos, pid)
                if not minutas_atuais:
                    logger.info("[ASSINAR_PEC] %s: rascunho já não existe (já assinado) — pulando.", cnj)
                    sem_rascunho.append(cnj)
                    continue

                res_api = assinar_minutas_comunicacao_api(client_pos, pid, minutas_atuais)
                if res_api.get("ok"):
                    assinados.append(cnj)
                    logger.info(
                        "[ASSINAR_PEC] ✅ [%d/%d] %s assinado via API (%d doc(s)).",
                        idx,
                        len(com_rascunho),
                        cnj,
                        res_api.get("quantidade", 0),
                    )
                    continue

                logger.warning(
                    "[ASSINAR_PEC] %s: assinatura via API não confirmou (%s) — tentando fallback DOM headless...",
                    cnj,
                    res_api.get("motivo"),
                )
                ok_dom = _assinar_minutas_no_browser(driver, host_pos, pid, debug=debug)
                if ok_dom:
                    assinados.append(cnj)
                    logger.info("[ASSINAR_PEC] ✅ [%d/%d] %s assinado via DOM headless.", idx, len(com_rascunho), cnj)
                else:
                    erros.append({"numero": cnj, "erro": f"API ({res_api.get('motivo')}) e DOM falharam"})
                    logger.error("[ASSINAR_PEC] ❌ [%d/%d] %s falhou na assinatura.", idx, len(com_rascunho), cnj)
            except Exception as e:
                erros.append({"numero": cnj, "erro": f"{type(e).__name__}: {e}"})
                logger.error("[ASSINAR_PEC] ❌ [%d/%d] %s exceção: %s", idx, len(com_rascunho), cnj, e)

    sucesso_geral = len(erros) == 0 and len(assinados) > 0
    logger.info(
        "[ASSINAR_PEC] Concluído: assinados=%d/%d | sem_rascunho=%d | erros=%d",
        len(assinados),
        len(com_rascunho),
        len(sem_rascunho),
        len(erros),
    )
    return {
        "sucesso": sucesso_geral,
        "status": "SUCESSO" if sucesso_geral else ("PARCIAL" if assinados else "FALHA"),
        "log_origem": str(caminho_log) if caminho_log else None,
        "candidatos": [c["numero"] for c in candidatos],
        "com_rascunho": [c["numero"] for c in com_rascunho],
        "assinados": assinados,
        "sem_rascunho": sem_rascunho,
        "erros": erros,
        "_driver": driver,
    }
