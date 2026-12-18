"""fluxos/peticao/helpers/helpers.py — Helpers API-first de regras específicas de Petições."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from Fix.log import logger

from ..api.contexto_api import (
    doc_id_timeline,
    doc_rotulo_timeline,
    executar_wrapper_ato,
    extrair_texto_documento_api,
    listar_atos_judiciais_timeline,
    normalizar_basico,
    obter_audiencias_designadas_api,
    obter_partes_estruturadas,
    obter_timeline_documentos,
    resolver_cliente_e_processo,
)
from ..core.extracao import criar_gigs


def _normalizar_delete_processes(delete_processes: dict) -> dict:
    normalizado = {}
    for numero_processo, entradas in delete_processes.items():
        ids_documento = []
        if isinstance(entradas, list):
            for entrada in entradas:
                if isinstance(entrada, dict):
                    id_doc = str(entrada.get("id_doc") or entrada.get("id") or "").strip()
                else:
                    id_doc = str(entrada).strip()
                if id_doc and id_doc not in ids_documento:
                    ids_documento.append(id_doc)
        else:
            id_doc = str(entradas).strip()
            if id_doc:
                ids_documento.append(id_doc)
        if ids_documento:
            normalizado[numero_processo] = ids_documento
    return normalizado


def apagar(numero_processo: str, id_documento: str):
    """DESATIVADA: o delete.js nao e mais escrito."""
    logger.info(
        "[PET_APAG][DESATIVADO] %s (id_doc=%s) - nada gravado em delete.js",
        numero_processo,
        id_documento,
    )


def _extrair_nome_assinante(texto_doc: str) -> Optional[str]:
    """Extrai o nome do assinante do rodapé eletrônico da petição."""
    try:
        for linha in reversed((texto_doc or "").splitlines()):
            limpa = linha.strip()
            if "Documento assinado eletronicamente por" in limpa:
                m = re.search(r"Documento assinado eletronicamente por\s+(.+)", limpa)
                if m:
                    nome = re.sub(r"[.,;:!?]+$", "", m.group(1).strip())
                    if nome:
                        return nome
        m_inline = re.search(
            r"Documento assinado eletronicamente por\s+([^,\n\r.;:!?]+)",
            texto_doc or "",
        )
        if m_inline:
            return m_inline.group(1).strip() or None
    except Exception as e:
        logger.warning("[HABILITACAO] Erro ao extrair nome do assinante: %s", e)
    return None


def _resolver_texto_peticao_atual(client: Any, id_proc: str, item: Any, timeline: List[Dict[str, Any]], termo_fallback: str = "") -> Optional[str]:
    """Obtém texto da petição atual via API usando `item.id_item` ou localizando na timeline."""
    id_doc = str(getattr(item, "id_item", "") or "").strip()
    if id_doc:
        txt = extrair_texto_documento_api(client, id_proc, id_doc)
        if txt:
            return txt

    if termo_fallback and timeline:
        termo_norm = normalizar_basico(termo_fallback)
        for doc in timeline:
            if termo_norm in doc_rotulo_timeline(doc):
                did = doc_id_timeline(doc)
                if did:
                    txt = extrair_texto_documento_api(client, id_proc, did)
                    if txt:
                        return txt
    return None


def _avaliar_elegibilidade_ato_ceju(
    fase: str,
    todos_reus_com_advogado: bool,
    timeline: List[Dict[str, Any]],
    audiencias_designadas: List[Dict[str, Any]],
    *,
    min_dias_corridos: int = 30,
) -> Tuple[bool, str]:
    """Avalia critérios de `ato_ceju` (Interesse CEJUSC) na Habilitação:
    - Fase Conhecimento
    - Todas as reclamadas (polo passivo) com advogado/procuradoria
    - Sem ata de audiência na timeline
    - Sem despacho anterior de Interesse CEJUSC na timeline
    - Audiência designada marcada para daqui a pelo menos `min_dias_corridos` dias corridos (excl. julgamento/encerramento)
    """
    fase_norm = normalizar_basico(fase)
    if "conhecimento" not in fase_norm:
        return False, f"fase_nao_conhecimento({fase_norm or '-'})"

    if not todos_reus_com_advogado:
        return False, "nem_todos_reus_com_advogado"

    for doc in timeline or []:
        if not isinstance(doc, dict):
            continue
        rotulo = doc_rotulo_timeline(doc)
        if "ata" in rotulo and "audiencia" in rotulo:
            return False, "ja_tem_ata_audiencia"
        if "interesse cejusc" in rotulo:
            return False, "ja_tem_despacho_interesse_cejusc"

    max_dias: Optional[int] = None
    for aud in audiencias_designadas or []:
        if not isinstance(aud, dict):
            continue
        tipo_norm = normalizar_basico(aud.get("tipo") or "")
        if any(x in tipo_norm for x in ("julgamento", "encerramento")):
            continue
        dias = aud.get("dias_corridos")
        if isinstance(dias, int):
            if max_dias is None or dias > max_dias:
                max_dias = dias

    if max_dias is None:
        return False, "sem_audiencia_designada"
    if max_dias < min_dias_corridos:
        return False, f"audiencia_menor_que_{min_dias_corridos}d({max_dias}d)"

    return True, f"ok(aud_{max_dias}d)"


def checar_habilitacao(item, driver: Any) -> bool:
    """Checagem completa API-first para a regra de habilitação."""
    try:
        numero_processo = getattr(item, "numero_processo", "") or ""
        if not numero_processo:
            return False

        client, id_proc = resolver_cliente_e_processo(driver, item)
        timeline = obter_timeline_documentos(client, id_proc)
        partes_info = obter_partes_estruturadas(client, id_proc)

        fase_proc = str(getattr(item, "fase", "") or "").strip()
        if not fase_proc and client and id_proc and hasattr(client, "processo_por_id"):
            try:
                proc_dados = client.processo_por_id(id_proc) or {}
                fase_proc = str(
                    proc_dados.get("labelFaseProcessual") or proc_dados.get("faseProcessual") or ""
                ).strip()
            except Exception:
                pass
        if not fase_proc:
            try:
                from pathlib import Path
                import json

                p_json = Path("dadosatuais.json")
                if p_json.exists():
                    d = json.loads(p_json.read_text(encoding="utf-8"))
                    fase_proc = str(d.get("labelFaseProcessual") or "").strip()
            except Exception:
                pass

        audiencias = obter_audiencias_designadas_api(client, id_proc)
        elegivel_ceju, motivo_ceju = _avaliar_elegibilidade_ato_ceju(
            fase_proc,
            bool(partes_info.get("todos_reus_com_advogado")),
            timeline,
            audiencias,
            min_dias_corridos=30,
        )
        logger.info(
            "[HABILITACAO] %s - ato_ceju=%s (%s)",
            numero_processo,
            elegivel_ceju,
            motivo_ceju,
        )

        if id_proc:
            try:
                from ..conferir_habilitacao import limpar_dom_se_passivo_com_advogado
                res_dom = limpar_dom_se_passivo_com_advogado(
                    driver,
                    id_proc,
                    numero_processo,
                    ja_no_processo=True,
                )
                logger.info(
                    "[HABILITACAO] %s - checagem DOM/lembrete: %s",
                    numero_processo,
                    res_dom.get("acao"),
                )
            except Exception as e:
                logger.warning("[HABILITACAO] Aviso ao limpar DOM/lembrete para %s: %s", numero_processo, e)

        fez_gigs = False
        texto_pet = _resolver_texto_peticao_atual(client, id_proc, item, timeline, termo_fallback="habilitacao")
        if texto_pet:
            texto_norm = normalizar_basico(texto_pet)
            contem_exclusao = "excluir" in texto_norm or "exclusao" in texto_norm
            nome_assinante = _extrair_nome_assinante(texto_pet)
            logger.debug(
                "[HABILITACAO] %s - assinante=%s | contem_exclusao=%s",
                numero_processo,
                nome_assinante or "(nao identificado)",
                contem_exclusao,
            )

            adv_diverso = False
            if nome_assinante:
                advogados = partes_info.get("advogados") or []
                if advogados:
                    ass_norm = normalizar_basico(nome_assinante)
                    assinante_eh_adv = any(
                        ass_norm in normalizar_basico(adv) or normalizar_basico(adv) in ass_norm
                        for adv in advogados
                        if adv
                    )
                    if not assinante_eh_adv:
                        adv_diverso = True

            if adv_diverso and contem_exclusao:
                tipo_gigs = "hab adv diverso + exclusao"
            elif adv_diverso:
                tipo_gigs = "hab adv diverso"
            elif contem_exclusao:
                tipo_gigs = "hab pede exclusao"
            else:
                tipo_gigs = None

            if tipo_gigs:
                try:
                    criar_gigs(driver, "-1", "", tipo_gigs)
                    fez_gigs = True
                    logger.info("[HABILITACAO] %s - GIGS: %s", numero_processo, tipo_gigs)
                except Exception as e:
                    logger.warning("[HABILITACAO] Erro ao criar GIGS para %s: %s", numero_processo, e)
        else:
            logger.debug("[HABILITACAO] %s - texto nao extraido via API, checagem de advogado ignorada", numero_processo)

        if elegivel_ceju:
            logger.info("[HABILITACAO] %s - ato_ceju=True (%s), executando ato_ceju", numero_processo, motivo_ceju)
            from atos.wrappers_ato import ato_ceju
            return executar_wrapper_ato(ato_ceju, driver)

        if not fez_gigs:
            logger.info("[HABILITACAO] %s - ato_ceju=False (%s), separado como apagar (sem marcar GIGS)", numero_processo, motivo_ceju)
        else:
            logger.info("[HABILITACAO] %s - ato_ceju=False (%s) + GIGS feito", numero_processo, motivo_ceju)
        return True

    except Exception as e:
        logger.error("ERRO em checar_habilitacao: %s: %s", type(e).__name__, e)
        return False


_RE_CABECALHO_SENTENCA_IDPJ = re.compile(
    r"\b(?:"
    r"incidente\s+de\s+desconsideracao(?:\s+da\s+personalidade(?:\s+juridica)?)?|"
    r"desconsideracao\s+da\s+personalidade(?:\s+juridica)?|"
    r"despersonalizacao\s+da\s+pessoa\s+juridica|"
    r"idpj"
    r")\b",
    re.IGNORECASE,
)


def _decidir_agravo_peticao(
    tipo_ultimo_ato: str,
    texto_sentenca: Optional[str] = None,
    fase: Optional[str] = None,
) -> str:
    """Decide o ato para Agravo de Petição com base na fase e no último ato judicial relevante:
    - execucao (ou fase nao informada) + sentenca com contexto de incidente de desconsideracao/IDPJ no cabecalho (2000 chars) -> 'ato_agpetidpj' (modelo 'em idpj')
    - sentenca geral                                                                                                          -> 'ato_agpet'
    - decisao / despacho                                                                                                      -> 'ato_agpinter'
    """
    if normalizar_basico(tipo_ultimo_ato) == "sentenca":
        fase_norm = normalizar_basico(fase or "")
        eh_execucao = (not fase_norm) or ("execucao" in fase_norm)
        cabecalho = normalizar_basico((texto_sentenca or "")[:2000])
        if eh_execucao and _RE_CABECALHO_SENTENCA_IDPJ.search(cabecalho):
            return "ato_agpetidpj"
        return "ato_agpet"
    return "ato_agpinter"


def agravo_peticao(item, driver: Any) -> bool:
    """Processa Agravo de Petição 100% API-first: lê o último ato judicial (Sentença/Decisão/Despacho) na timeline."""
    numero_processo = getattr(item, "numero_processo", "") or ""
    fase_item = getattr(item, "fase", "") or ""
    logger.info("[AGPET] Iniciando processamento API-first de agravo de peticao: %s (fase=%s)", numero_processo, fase_item or "-")

    client, id_proc = resolver_cliente_e_processo(driver, item)
    timeline = obter_timeline_documentos(client, id_proc)
    atos = listar_atos_judiciais_timeline(timeline, tipos=("sentenca", "decisao", "despacho"), limite=1)

    if not atos:
        logger.warning("[AGPET] Nenhum ato judicial (sentenca/decisao/despacho) encontrado na timeline API de %s", numero_processo)
        return False

    tipo_ato, doc_ato = atos[0]
    id_doc_ato = doc_id_timeline(doc_ato)
    logger.info("[AGPET] Ultimo ato judicial via API: %s (doc=%s)", tipo_ato, id_doc_ato or "-")

    texto_sentenca: Optional[str] = None
    if tipo_ato == "sentenca":
        texto_sentenca = extrair_texto_documento_api(client, id_proc, id_doc_ato) if id_doc_ato else None
        if not texto_sentenca:
            logger.error("ERRO em agravo_peticao: Nao foi possivel extrair texto da sentenca (doc=%s)", id_doc_ato or "-")
            return False

    decisao = _decidir_agravo_peticao(tipo_ato, texto_sentenca, fase=fase_item)
    try:
        from atos.wrappers_ato import ato_agpet, ato_agpetidpj, ato_agpinter

        if decisao == "ato_agpetidpj":
            logger.info("[AGPET] Sentenca decide desconsideracao -> ato_agpetidpj")
            return executar_wrapper_ato(ato_agpetidpj, driver)
        if decisao == "ato_agpet":
            logger.info("[AGPET] Sentenca geral -> ato_agpet")
            return executar_wrapper_ato(ato_agpet, driver)

        polo_item = normalizar_basico(getattr(item, "polo", "") or getattr(item, "tipo_polo", ""))
        nome_parte = str(getattr(item, "parte", "") or "").strip()
        if polo_item == "passivo" and nome_parte:
            nome_parte_limpo = re.sub(r"[,+/]+", " ", nome_parte).strip()
            mov_agpinter = f"(7154),(804),({nome_parte_limpo})"
        elif polo_item == "passivo":
            mov_agpinter = "(7154),(804),polo passivo"
        else:
            mov_agpinter = "(7154),(804),polo ativo"
        logger.info("[AGPET] Ato e %s -> ato_agpinter movimento=%s (polo=%s)", tipo_ato, mov_agpinter, polo_item or "-")
        return executar_wrapper_ato(ato_agpinter, driver, movimento=mov_agpinter)
    except Exception as e:
        logger.error("ERRO em agravo_peticao (%s): %s: %s", decisao, type(e).__name__, e)
        return False


def _decidir_quesitos(texto_peticao: str, textos_despachos: List[str]) -> str:
    """Decide ação para petição de quesitos em Conhecimento:
    - sem indicação de assistente técnico                                    -> 'apagar'
    - com indicação + algum dos 2 últimos despachos cita nomeação futura     -> 'apagar'
    - com indicação + sem menção a nomeação futura nos despachos             -> 'assistente'
    """
    txt_norm = normalizar_basico(texto_peticao)
    tem_assistente = any(
        k in txt_norm
        for k in ("indicar assistente", "indicar assistentes", "assistente tecnico", "assistentes tecnicos")
    )
    if not tem_assistente:
        return "apagar"
    for td in textos_despachos[:2]:
        if "venham a ser nomeados futuramente" in normalizar_basico(td):
            return "apagar"
    return "assistente"


def def_quesitos(item, driver: Any) -> bool:
    """Processa petições com quesitos 100% API-first: lê petição e até 2 despachos via API."""
    try:
        numero_processo = getattr(item, "numero_processo", "") or ""
        if not numero_processo:
            return False

        client, id_proc = resolver_cliente_e_processo(driver, item)
        timeline = obter_timeline_documentos(client, id_proc)

        texto_peticao = _resolver_texto_peticao_atual(client, id_proc, item, timeline, termo_fallback="quesitos")
        if not texto_peticao:
            logger.warning("[QUESITOS] Nao foi possivel extrair texto da peticao via API para %s", numero_processo)
            return False

        textos_despachos: List[str] = []
        txt_norm = normalizar_basico(texto_peticao)
        if any(k in txt_norm for k in ("indicar assistente", "indicar assistentes", "assistente tecnico", "assistentes tecnicos")):
            despachos = listar_atos_judiciais_timeline(timeline, tipos=("despacho",), limite=15)
            for _, d in despachos:
                did = doc_id_timeline(d)
                if did:
                    td = extrair_texto_documento_api(client, id_proc, did)
                    if td:
                        textos_despachos.append(td)

        decisao = _decidir_quesitos(texto_peticao, textos_despachos)
        logger.info("[QUESITOS] %s | despachos_lidos=%d -> %s", numero_processo, len(textos_despachos), decisao)

        if decisao == "apagar":
            logger.info("[QUESITOS] %s - separado como apagar (sem marcar GIGS)", numero_processo)
            return True

        from atos.wrappers_ato import ato_assistente
        criar_gigs(driver, "1", "", "xs audx")
        return executar_wrapper_ato(ato_assistente, driver)

    except Exception as e:
        logger.error("ERRO em def_quesitos: %s: %s", type(e).__name__, e)
        return False


_TERMOS_APRESENTAR_CALCULOS = (
    "para apresentar calculos de liquidacao",
    "apresentar os calculos de liquidacao",
    "apresente os calculos de liquidacao",
    "apresentacao de calculos de liquidacao",
)


def _decidir_acao_calculos(texto_despacho: Optional[str], reu_tem_advogado: bool) -> str:
    """Decide o ato para petição de cálculos (paridade com RoboPJE pet_dir_calc_*):
    - despacho com comando de apresentar cálculos de liquidação + réu c/ adv -> 'ato_contestar_calc'
    - despacho com comando de apresentar cálculos de liquidação + réu revel  -> 'ato_revel'
    - demais casos                                                           -> 'ato_respcalc'
    """
    txt = normalizar_basico(texto_despacho or "")
    if any(t in txt for t in _TERMOS_APRESENTAR_CALCULOS):
        return "ato_contestar_calc" if reu_tem_advogado else "ato_revel"
    return "ato_respcalc"


def contesta_calc(item, driver: Any) -> bool:
    """Processa petição de cálculos de liquidação 100% API-first (varrendo despachos assinados da timeline)."""
    numero_processo = getattr(item, "numero_processo", "") or ""
    logger.info("[CONTESTA_CALC] Iniciando (API-first) para %s", numero_processo)

    client, id_proc = resolver_cliente_e_processo(driver, item)
    timeline = obter_timeline_documentos(client, id_proc)
    despachos = listar_atos_judiciais_timeline(timeline, tipos=("despacho",), limite=15)

    texto_despacho: Optional[str] = None
    for _, doc_desp in despachos:
        id_desp = doc_id_timeline(doc_desp)
        if not id_desp:
            continue
        td = extrair_texto_documento_api(client, id_proc, id_desp)
        if not td:
            continue
        if texto_despacho is None:
            texto_despacho = td
        if any(t in normalizar_basico(td) for t in _TERMOS_APRESENTAR_CALCULOS):
            texto_despacho = td
            logger.info("[CONTESTA_CALC] Despacho de liquidacao encontrado doc=%s (%d chars)", id_desp, len(td))
            break

    partes_info = obter_partes_estruturadas(client, id_proc)
    tem_advogado_reclamada = bool(partes_info.get("reu_tem_advogado"))
    decisao = _decidir_acao_calculos(texto_despacho, tem_advogado_reclamada)
    logger.info(
        "[CONTESTA_CALC] %s | despacho_lido=%s reu_tem_adv=%s (origem=%s) -> %s",
        numero_processo,
        bool(texto_despacho),
        tem_advogado_reclamada,
        partes_info.get("origem"),
        decisao,
    )

    try:
        from atos.wrappers_ato import ato_contestar_calc, ato_revel, ato_respcalc
        mapa_atos = {
            "ato_contestar_calc": ato_contestar_calc,
            "ato_revel": ato_revel,
            "ato_respcalc": ato_respcalc,
        }
        return executar_wrapper_ato(mapa_atos.get(decisao), driver)
    except Exception as e:
        logger.error("ERRO em contesta_calc (%s): %s: %s", decisao, type(e).__name__, e)
        return False
