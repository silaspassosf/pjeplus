# -*- coding: utf-8 -*-
"""Orquestrador paralelo do Buscador Automatico de Padroes de Peticoes -> Modelos PJe."""

from __future__ import annotations

import inspect
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import fields as dataclass_fields
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type, TypeVar

from .coleta_api import (
    DEFAULT_ORIGIN,
    buscar_atos_pesquisa_textual,
    carregar_arvore_modelos,
    clonar_sessao,
    criar_sessao_pje,
    obter_fase_processo,
    obter_metadados_documento,
    obter_texto_documento_rapido,
    obter_timeline_processo,
)
from .matcher_modelos import (
    IndiceModelos,
    encontrar_modelo_correspondente,
    extrair_pos_vistos,
    normalizar_ascii,
    preparar_indice_modelos,
)
from .matcher_peticao import (
    extrair_nucleo_tematico,
    extrair_secao_requerimentos,
    limpar_boilerplate_peticao,
    selecionar_peticao_anterior,
)
from .priorizador import priorizar_padroes, salvar_relatorios
from .tipos import (
    AtoJudicialEncontrado,
    MatchModelo,
    NucleoTematico,
    OcorrenciaAnalisada,
    PeticaoAnterior,
    RelatorioPadroes,
)

logger = logging.getLogger("peticao.buscador_padroes.orquestrador")

_T = TypeVar("_T")

_SINAIS_PERITO_PAPEL = ("perito", "perita")
_SINAIS_NAO_PERITO_PAPEL = ("advogado", "advogada", "procurador", "procuradora", "defensor")
_SINAIS_NEGATIVOS_TITULO_PERITO = (
    "impugnacao",
    "manifestacao",
    "ciencia",
    "quesitos",
    "discordancia",
    "assistente tecnico",
    "impugnar",
    "contestacao",
)
_REGEX_PERITO_TEXTO = re.compile(
    r"\b(?:perit[oa]\s+(?:judicial|do\s+juizo|nomead[oa]|oficial|contador[a]?|medic[oa]|engenheir[oa])|"
    r"esclarecimentos\s+do\s+perito|laudo\s+pericial\s+(?:medico|tecnico|contabil|de\s+insalubridade|de\s+periculosidade))\b",
    flags=re.IGNORECASE,
)
_REGEX_PARTE_SOBRE_PERITO = re.compile(
    r"\b(?:impugna\w*\s+ao\s+laudo|manifesta\w*\s+sobre\s+o\s+laudo|intimacao\s+do\s+perito|"
    r"indica\w*\s+de\s+assistente\s+tecnico|apresenta\w*\s+de\s+quesitos)\b",
    flags=re.IGNORECASE,
)


def _norm(texto: Any) -> str:
    return re.sub(r"\s+", " ", normalizar_ascii(str(texto or "")).lower()).strip()


def _extrair_pos_vistos_seguro(texto_completo: str) -> Tuple[str, bool]:
    """Chama extrair_pos_vistos aceitando retorno (str, bool) ou apenas str."""
    res = extrair_pos_vistos(texto_completo)
    if isinstance(res, tuple) and len(res) >= 2:
        return str(res[0] or ""), bool(res[1])
    texto_pos = str(res or "")
    tem_vistos = bool(re.search(r"\bvistos\b", _norm(texto_completo[:1200])))
    return texto_pos, tem_vistos


def _detectar_eh_perito(
    item_tl: Dict[str, Any],
    meta: Dict[str, Any],
    texto_pet: str,
) -> bool:
    """Detecta se a peticao anterior foi protocolada por perito judicial."""
    tl = item_tl or {}
    md = meta or {}

    papeis = [
        _norm(tl.get("papelUsuario")),
        _norm(tl.get("tipoUsuario")),
        _norm(tl.get("papel")),
        _norm(md.get("papelUsuario")),
        _norm(md.get("tipoUsuario")),
        _norm(md.get("papel")),
    ]
    papel_blob = " ".join(p for p in papeis if p)
    if any(sig in papel_blob for sig in _SINAIS_PERITO_PAPEL):
        return True

    criadores = [
        _norm(tl.get("criador")),
        _norm(tl.get("nomeUsuario")),
        _norm(md.get("criador")),
        _norm(md.get("nomeUsuario")),
    ]
    criador_blob = " ".join(c for c in criadores if c)
    if any(sig in criador_blob for sig in _SINAIS_PERITO_PAPEL):
        return True

    tipos_titulos = [
        _norm(tl.get("tipo")),
        _norm(tl.get("titulo")),
        _norm(tl.get("descricao")),
        _norm(md.get("tipo")),
        _norm(md.get("tipoDocumento")),
        _norm(md.get("titulo")),
        _norm(md.get("descricao")),
    ]
    tt_blob = " ".join(t for t in tipos_titulos if t)
    eh_nao_perito_explicit = any(sig in papel_blob for sig in _SINAIS_NAO_PERITO_PAPEL)

    if tt_blob and not any(neg in tt_blob for neg in _SINAIS_NEGATIVOS_TITULO_PERITO):
        if (
            "laudo pericial" in tt_blob
            or "esclarecimentos do perito" in tt_blob
            or "esclarecimentos periciais" in tt_blob
            or "apresentacao de laudo" in tt_blob
        ):
            return True
        if not eh_nao_perito_explicit and re.search(r"\bperit[oa]\b", tt_blob):
            return True

    if eh_nao_perito_explicit or not texto_pet:
        return False

    trecho_norm = _norm(texto_pet[:1400] + " " + texto_pet[-800:])
    if _REGEX_PARTE_SOBRE_PERITO.search(trecho_norm):
        return False
    return bool(_REGEX_PERITO_TEXTO.search(trecho_norm))


def _chamar_com_assinatura(fn: Any, args_pos: Sequence[Any], candidatos_kw: Dict[str, Any]) -> Any:
    """Invoca funcao do modulo irmao repassando apenas os kwargs suportados pela assinatura."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args_pos, **candidatos_kw)

    params = sig.parameters
    aceita_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if aceita_var_kw:
        return fn(*args_pos, **candidatos_kw)

    kwargs_filtrados = {k: v for k, v in candidatos_kw.items() if k in params}
    return fn(*args_pos, **kwargs_filtrados)


def _abrir_sessao_pje(driver: Any, porta_bidi: int) -> Tuple[Any, str]:
    res = _chamar_com_assinatura(
        criar_sessao_pje,
        [],
        {
            "driver": driver,
            "porta_bidi": porta_bidi,
            "origin": DEFAULT_ORIGIN,
            "base_url": DEFAULT_ORIGIN,
        },
    )
    if isinstance(res, tuple) and len(res) >= 2:
        sess, base_url = res[0], str(res[1] or DEFAULT_ORIGIN)
        return sess, base_url
    base_url = str(getattr(res, "base_url", "") or DEFAULT_ORIGIN)
    return res, base_url


def _obter_sessao_worker(
    session_mae: Any,
    thread_local: threading.local,
    sessoes_clonadas: Optional[List[Any]] = None,
    lock_sessoes: Optional[threading.Lock] = None,
) -> Any:
    sess = getattr(thread_local, "session", None)
    if sess is None:
        sess = clonar_sessao(session_mae)
        thread_local.session = sess
        if sessoes_clonadas is not None:
            if lock_sessoes is not None:
                with lock_sessoes:
                    sessoes_clonadas.append(sess)
            else:
                sessoes_clonadas.append(sess)
    return sess


def _parse_int_opcional(valor: Any) -> Optional[int]:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    s = str(valor).strip()
    if s.isdigit():
        return int(s)
    return None


def _analisar_um_ato(
    ato: AtoJudicialEncontrado,
    indice_modelos: IndiceModelos,
    base_url: str,
    session_mae: Any,
    limiar_modelo: float,
    thread_local: threading.local,
    sessoes_clonadas: Optional[List[Any]] = None,
    lock_sessoes: Optional[threading.Lock] = None,
) -> OcorrenciaAnalisada:
    """Executa o pipeline completo para um unico ato judicial sem derrubar o lote."""
    try:
        sess = _obter_sessao_worker(
            session_mae,
            thread_local,
            sessoes_clonadas=sessoes_clonadas,
            lock_sessoes=lock_sessoes,
        )

        texto_completo = (
            obter_texto_documento_rapido(sess, base_url, ato.id_processo, ato.id_documento) or ""
        )
        ato.texto_completo = texto_completo
        texto_pos_vistos, tem_vistos = _extrair_pos_vistos_seguro(texto_completo)
        ato.texto_pos_vistos = texto_pos_vistos
        ato.tem_vistos = tem_vistos

        match = encontrar_modelo_correspondente(
            texto_completo,
            indice_modelos,
            tipo_ato=ato.tipo_documento,
            limiar_minimo=limiar_modelo,
        )

        if not match.corresponde:
            return OcorrenciaAnalisada(ato=ato, match_modelo=match)

        timeline = obter_timeline_processo(sess, base_url, ato.id_processo) or []
        item_pet, dist, pulados, motivo = selecionar_peticao_anterior(timeline, ato.id_documento)

        try:
            fase = obter_fase_processo(sess, base_url, ato.id_processo)
            if fase:
                ato.fase_processual = str(fase)
        except Exception as exc_fase:
            logger.debug(
                "[FASE] Falha ao consultar fase do processo %s: %s",
                ato.numero_processo,
                exc_fase,
            )

        if item_pet is None:
            pet_ausente = PeticaoAnterior(
                encontrada=False,
                motivo_ausencia=str(motivo or "sem_peticao_anterior"),
                distancia_timeline=int(dist or 0),
                documentos_pulados=list(pulados or []),
            )
            return OcorrenciaAnalisada(ato=ato, match_modelo=match, peticao=pet_ausente)

        id_doc_pet_raw = (
            item_pet.get("id")
            if isinstance(item_pet, dict)
            else getattr(item_pet, "id", None)
        )
        if id_doc_pet_raw is None and isinstance(item_pet, dict):
            id_doc_pet_raw = item_pet.get("idDocumento") or item_pet.get("idUnicoDocumento")

        id_doc_pet_int = _parse_int_opcional(id_doc_pet_raw)
        id_doc_pet_api = id_doc_pet_int if id_doc_pet_int is not None else id_doc_pet_raw

        meta: Dict[str, Any] = {}
        if id_doc_pet_api is not None:
            try:
                meta = (
                    obter_metadados_documento(sess, base_url, ato.id_processo, id_doc_pet_api)
                    or {}
                )
            except Exception as exc_meta:
                logger.debug(
                    "[META] Falha ao obter metadados doc=%s proc=%s: %s",
                    id_doc_pet_api,
                    ato.numero_processo,
                    exc_meta,
                )

        texto_pet = ""
        if id_doc_pet_api is not None:
            texto_pet = (
                obter_texto_documento_rapido(sess, base_url, ato.id_processo, id_doc_pet_api) or ""
            )

        item_dict = item_pet if isinstance(item_pet, dict) else {}
        tipo_pet = str(
            item_dict.get("tipo")
            or meta.get("tipo")
            or meta.get("tipoDocumento")
            or ""
        ).strip()
        titulo_pet = str(
            item_dict.get("titulo")
            or item_dict.get("descricao")
            or meta.get("titulo")
            or meta.get("descricao")
            or ""
        ).strip()
        data_pet = str(
            item_dict.get("data")
            or item_dict.get("dataJuntada")
            or meta.get("dataJuntada")
            or meta.get("data")
            or ""
        ).strip()
        criador_pet = str(
            item_dict.get("criador")
            or item_dict.get("nomeUsuario")
            or meta.get("criador")
            or meta.get("nomeUsuario")
            or ""
        ).strip()

        texto_limpo = limpar_boilerplate_peticao(texto_pet) or ""
        secao_req = extrair_secao_requerimentos(texto_limpo or texto_pet) or ""
        eh_perito = _detectar_eh_perito(item_dict, meta, texto_limpo or texto_pet)

        nucleo = extrair_nucleo_tematico(
            texto_pet,
            tipo_peticao=tipo_pet,
            titulo_peticao=titulo_pet,
            eh_perito=eh_perito,
        )

        peticao = PeticaoAnterior(
            encontrada=True,
            id_documento=id_doc_pet_int,
            tipo=tipo_pet,
            titulo=titulo_pet,
            data=data_pet,
            criador=criador_pet,
            eh_perito=eh_perito,
            distancia_timeline=int(dist or 0),
            documentos_pulados=list(pulados or []),
            texto_bruto=texto_pet,
            texto_limpo=texto_limpo,
            secao_requerimentos=secao_req,
        )
        return OcorrenciaAnalisada(
            ato=ato,
            match_modelo=match,
            peticao=peticao,
            nucleo=nucleo,
        )

    except Exception as exc:
        logger.warning(
            "[ANALISE] Erro ao analisar ato doc=%s proc=%s: %s",
            ato.id_documento,
            ato.numero_processo,
            exc,
        )
        return OcorrenciaAnalisada(
            ato=ato,
            match_modelo=MatchModelo(
                corresponde=False,
                classificacao="sem_modelo",
                score_final=0.0,
            ),
            erro=f"{type(exc).__name__}: {exc}",
        )


def _construir_dataclass(cls: Type[_T], dados: Dict[str, Any]) -> _T:
    nomes_validos = {f.name for f in dataclass_fields(cls)}
    filtrado = {k: v for k, v in (dados or {}).items() if k in nomes_validos}
    return cls(**filtrado)


def _classificar_score_modelo(score: float, limiar: float) -> str:
    if score < limiar:
        return "sem_modelo"
    if score >= 0.92:
        return "exato"
    if score >= 0.78:
        return "alto"
    return "parcial"


def _carregar_ocorrencias_de_json(
    caminho_json: Path,
    limiar_modelo: float,
    limite_docs: Optional[int] = None,
) -> Tuple[List[OcorrenciaAnalisada], Dict[str, Any]]:
    """Recarrega ocorrencias de um relatorio JSON anterior e re-executa extracao de nucleo offline."""
    caminho = Path(caminho_json)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo JSON para reanalise nao encontrado: {caminho}")

    bruto = json.loads(caminho.read_text(encoding="utf-8"))
    itens_raw = bruto.get("ocorrencias") or []
    params_orig = bruto.get("parametros") or {}

    if limite_docs is not None and limite_docs > 0:
        itens_raw = itens_raw[:limite_docs]

    ocorrencias: List[OcorrenciaAnalisada] = []
    for raw in itens_raw:
        if not isinstance(raw, dict):
            continue
        ato = _construir_dataclass(AtoJudicialEncontrado, raw.get("ato") or {})
        match = _construir_dataclass(MatchModelo, raw.get("match_modelo") or {})

        # Recalibra match contra limiar_modelo informado na reanalise
        tem_id_modelo = match.modelo_id_efetivo is not None or match.modelo_id is not None
        if tem_id_modelo and match.score_final >= limiar_modelo:
            match.corresponde = True
            if match.classificacao == "sem_modelo" or not match.classificacao:
                match.classificacao = _classificar_score_modelo(match.score_final, limiar_modelo)
        else:
            match.corresponde = False
            match.classificacao = "sem_modelo"

        pet_raw = raw.get("peticao")
        peticao: Optional[PeticaoAnterior] = None
        nucleo: Optional[NucleoTematico] = None

        if isinstance(pet_raw, dict):
            peticao = _construir_dataclass(PeticaoAnterior, pet_raw)
            if peticao.encontrada and match.corresponde:
                texto_base = peticao.texto_bruto or peticao.texto_limpo or peticao.secao_requerimentos
                if texto_base:
                    peticao.texto_limpo = limpar_boilerplate_peticao(texto_base) or peticao.texto_limpo
                    peticao.secao_requerimentos = (
                        extrair_secao_requerimentos(peticao.texto_limpo or texto_base)
                        or peticao.secao_requerimentos
                    )
                nucleo = extrair_nucleo_tematico(
                    texto_base,
                    tipo_peticao=peticao.tipo,
                    titulo_peticao=peticao.titulo,
                    eh_perito=peticao.eh_perito,
                )
        elif isinstance(raw.get("nucleo"), dict) and match.corresponde:
            nucleo = _construir_dataclass(NucleoTematico, raw["nucleo"])

        ocorrencias.append(
            OcorrenciaAnalisada(
                ato=ato,
                match_modelo=match,
                peticao=peticao,
                nucleo=nucleo,
                erro=str(raw.get("erro") or ""),
            )
        )

    return ocorrencias, params_orig


def _slug_arquivo(texto: str, max_len: int = 28) -> str:
    norm = _norm(texto)
    slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    return (slug[:max_len].rstrip("_")) or "busca"


def executar_busca_padroes(
    termo: str = "ANDREI BOARETO",
    dias: int = 30,
    tipos: Sequence[str] = ("Despacho", "Decisão", "Sentença"),
    driver: Any = None,
    porta_bidi: int = 9222,
    limiar_modelo: float = 0.60,
    min_repeticoes: int = 2,
    limite_docs: Optional[int] = None,
    atualizar_modelos: bool = False,
    apenas_pastas_decisorias: bool = False,
    max_workers: int = 8,
    diretorio_saida: Optional[Path] = None,
    cache_modelos_path: Optional[Path] = None,
    data_inicio: Optional[str] = None,
    data_fim: Optional[str] = None,
    reanalisar_json: Optional[Path] = None,
) -> Tuple[RelatorioPadroes, Path, Path]:
    """Executa coleta, pareamento com modelos, extracao de nucleos, priorizacao e exportacao."""
    t_inicio = time.monotonic()

    raiz_projeto = Path(__file__).resolve().parents[2]
    dir_saida = (
        Path(diretorio_saida)
        if diretorio_saida is not None
        else (raiz_projeto / "logs" / "buscador_padroes")
    )
    dir_saida.mkdir(parents=True, exist_ok=True)

    cache_path = (
        Path(cache_modelos_path)
        if cache_modelos_path is not None
        else (dir_saida / "cache_modelos_pje.json")
    )

    tipos_lista = list(tipos) if tipos else ["Despacho", "Decisão", "Sentença"]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    parametros: Dict[str, Any] = {
        "termo": termo,
        "dias": dias,
        "tipos": tipos_lista,
        "porta_bidi": porta_bidi,
        "limiar_modelo": limiar_modelo,
        "min_repeticoes": min_repeticoes,
        "limite_docs": limite_docs,
        "atualizar_modelos": atualizar_modelos,
        "apenas_pastas_decisorias": apenas_pastas_decisorias,
        "max_workers": max_workers,
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "reanalisar_json": str(reanalisar_json) if reanalisar_json else None,
    }

    # Modo offline: reanalise a partir de JSON salvo anteriormente
    if reanalisar_json is not None:
        logger.info(
            "[BUSCADOR] Modo reanalise offline: json=%s limiar_modelo=%.2f min_repeticoes=%d",
            reanalisar_json,
            limiar_modelo,
            min_repeticoes,
        )
        ocorrencias, params_orig = _carregar_ocorrencias_de_json(
            Path(reanalisar_json),
            limiar_modelo=limiar_modelo,
            limite_docs=limite_docs,
        )
        if params_orig.get("termo"):
            parametros["termo_original"] = params_orig.get("termo")
        relatorio = priorizar_padroes(
            ocorrencias,
            parametros=parametros,
            min_repeticoes=min_repeticoes,
        )
        prefixo = f"padroes_reanalise_{ts}"
        path_md, path_json = salvar_relatorios(relatorio, dir_saida, prefixo)
        logger.info(
            "[BUSCADOR] Reanalise concluida em %.1fs: %d atos -> %d padroes recorrentes",
            time.monotonic() - t_inicio,
            len(ocorrencias),
            len(relatorio.padroes_recorrentes),
        )
        return relatorio, path_md, path_json

    # Modo online via API REST do PJe
    logger.info(
        "[BUSCADOR] Iniciando busca: termo='%s' dias=%s tipos=%s limiar=%.2f workers=%d",
        termo,
        dias,
        tipos_lista,
        limiar_modelo,
        max_workers,
    )

    session_mae, base_url = _abrir_sessao_pje(driver=driver, porta_bidi=porta_bidi)
    logger.info("[BUSCADOR] Sessao PJe ativa em %s", base_url)

    sessoes_clonadas: List[Any] = []
    lock_sessoes = threading.Lock()

    try:
        modelos = _chamar_com_assinatura(
            carregar_arvore_modelos,
            [session_mae, base_url],
            {
                "cache_path": cache_path,
                "caminho_cache": cache_path,
                "forcar_atualizacao": atualizar_modelos,
                "atualizar": atualizar_modelos,
                "usar_cache": not atualizar_modelos,
                "apenas_pastas_decisorias": apenas_pastas_decisorias,
                "max_workers": max_workers,
            },
        )
        logger.info("[BUSCADOR] Arvore de modelos carregada: %d modelos", len(modelos or []))

        indice_modelos = _chamar_com_assinatura(
            preparar_indice_modelos,
            [modelos],
            {"apenas_pastas_decisorias": apenas_pastas_decisorias},
        )

        atos = _chamar_com_assinatura(
            buscar_atos_pesquisa_textual,
            [session_mae, base_url],
            {
                "termo": termo,
                "dias": dias,
                "tipos": tipos_lista,
                "tipos_documento": tipos_lista,
                "limite": limite_docs,
                "limite_docs": limite_docs,
                "data_inicio": data_inicio,
                "data_fim": data_fim,
            },
        ) or []
        if limite_docs is not None and limite_docs > 0 and len(atos) > limite_docs:
            atos = atos[:limite_docs]

        total_atos = len(atos)
        logger.info("[BUSCADOR] Pesquisa textual retornou %d atos para analise", total_atos)

        ocorrencias_ordenadas: List[Optional[OcorrenciaAnalisada]] = [None] * total_atos
        if total_atos > 0:
            workers = max(1, min(int(max_workers), total_atos))
            thread_local = threading.local()
            concluidos = 0
            com_modelo = 0
            com_peticao = 0
            passo_log = max(1, min(25, total_atos // 5 or 1))

            with ThreadPoolExecutor(max_workers=workers) as executor:
                futuros = {
                    executor.submit(
                        _analisar_um_ato,
                        ato,
                        indice_modelos,
                        base_url,
                        session_mae,
                        limiar_modelo,
                        thread_local,
                        sessoes_clonadas,
                        lock_sessoes,
                    ): idx
                    for idx, ato in enumerate(atos)
                }

                for futuro in as_completed(futuros):
                    idx = futuros[futuro]
                    try:
                        oc = futuro.result()
                    except Exception as exc:
                        ato_ref = atos[idx]
                        logger.warning(
                            "[BUSCADOR] Falha inesperada no worker para proc=%s doc=%s: %s",
                            ato_ref.numero_processo,
                            ato_ref.id_documento,
                            exc,
                        )
                        oc = OcorrenciaAnalisada(
                            ato=ato_ref,
                            match_modelo=MatchModelo(
                                corresponde=False,
                                classificacao="sem_modelo",
                                score_final=0.0,
                            ),
                            erro=f"{type(exc).__name__}: {exc}",
                        )
                    ocorrencias_ordenadas[idx] = oc
                    concluidos += 1
                    if oc.match_modelo and oc.match_modelo.corresponde:
                        com_modelo += 1
                    if oc.peticao and oc.peticao.encontrada:
                        com_peticao += 1

                    if concluidos % passo_log == 0 or concluidos == total_atos:
                        logger.info(
                            "[BUSCADOR] Progresso: %d/%d atos | modelos=%d | peticoes=%d | %.1fs",
                            concluidos,
                            total_atos,
                            com_modelo,
                            com_peticao,
                            time.monotonic() - t_inicio,
                        )

        ocorrencias_finais = [o for o in ocorrencias_ordenadas if o is not None]
        relatorio = priorizar_padroes(
            ocorrencias_finais,
            parametros=parametros,
            min_repeticoes=min_repeticoes,
        )

        prefixo = f"padroes_{_slug_arquivo(termo)}_{ts}"
        path_md, path_json = salvar_relatorios(relatorio, dir_saida, prefixo)
        logger.info(
            "[BUSCADOR] Concluido em %.1fs: %d atos -> %d padroes recorrentes (%d oportunidades novas)",
            time.monotonic() - t_inicio,
            len(ocorrencias_finais),
            len(relatorio.padroes_recorrentes),
            int(relatorio.estatisticas.get("total_oportunidades_novas", 0)),
        )
        return relatorio, path_md, path_json

    finally:
        for sess in sessoes_clonadas:
            try:
                sess.close()
            except Exception:
                pass
        try:
            if hasattr(session_mae, "close"):
                session_mae.close()
        except Exception:
            pass
