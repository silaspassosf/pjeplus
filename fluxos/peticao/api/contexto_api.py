"""fluxos/peticao/api/contexto_api.py — Camada centralizada API-first para regras e helpers de Petição.

Centraliza as fases repetidas em todas as regras do fluxo Petição, sem depender de cliques/DOM:
  1. Resolução de `(PjeApiClient, id_processo)` a partir de `(driver, item)`
  2. Extração de texto de documentos (HTML e PDF) via HTTP API
  3. Consulta e filtragem de atos judiciais / petições na timeline via API
  4. Leitura estruturada de partes, advogados e peritos via API (com fallback `dadosatuais.json`)
  5. Execução padronizada de wrappers de atos (`ato_*`)
"""

from __future__ import annotations

import base64
import html as html_lib
import io
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from fluxos.peticao.suporte_pet import get_module_logger

logger = get_module_logger(__name__)

_RE_ARTEFATOS_PJE = re.compile(
    r"(?:^\s*(?:PJe\s+)?Documento assinado (?:eletronicamente|digitalmente) por[^\n]*\n?)"
    r"|(?:^\s*https?://pje[^\n]*\n?)"
    r"|(?:^\s*N[uú]mero do documento[:\s]+\d+[^\n]*\n?)"
    r"|(?:^(?:Start|End) of OCR for page \d+[^\n]*\n?)"
    r"|(?:^\s*PJe\s*\n?)"
    r"|(?:^\s*LOGO\s+IMAGE[^\n]*\n?)",
    re.IGNORECASE | re.MULTILINE,
)

_TESSERACT_CANDIDATOS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files\PDF24\tesseract\tesseract.exe",
    r"D:\Tesseract-OCR\tesseract.exe",
    r"D:\Program Files\Tesseract-OCR\tesseract.exe",
)

_LIMIAR_CHARS_UTEIS_PAGINA = 150
_LIMIAR_CHARS_UTEIS_DOC = 40
_TESSERACT_CMD_CACHE: Optional[str] = None
_TESSDATA_DIR_CACHE: Optional[str] = None


def normalizar_basico(texto: Any) -> str:
    """Lowercase sem acentos e espaços colapsados."""
    s = unicodedata.normalize("NFKD", str(texto or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.split())


def remover_artefatos_pje(texto: str) -> str:
    """Remove carimbos de assinatura eletrônica, URLs e rodapés padrão do PJe."""
    if not texto:
        return ""
    return _RE_ARTEFATOS_PJE.sub("", texto).strip()


def _localizar_tesseract_cmd() -> Optional[str]:
    global _TESSERACT_CMD_CACHE
    if _TESSERACT_CMD_CACHE and os.path.exists(_TESSERACT_CMD_CACHE):
        return _TESSERACT_CMD_CACHE

    cmd_path = shutil.which("tesseract")
    if cmd_path and os.path.exists(cmd_path):
        _TESSERACT_CMD_CACHE = cmd_path
        return cmd_path

    candidatos = list(_TESSERACT_CANDIDATOS)
    local_app = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")
    if local_app and "%" not in local_app:
        candidatos.append(local_app)

    for cand in candidatos:
        if os.path.exists(cand):
            _TESSERACT_CMD_CACHE = cand
            return cand
    return None


def _resolver_tessdata_por() -> Optional[str]:
    global _TESSDATA_DIR_CACHE
    if _TESSDATA_DIR_CACHE and os.path.exists(os.path.join(_TESSDATA_DIR_CACHE, "por.traineddata")):
        return _TESSDATA_DIR_CACHE

    # 1) Cache local já usado pela Triagem (fluxos/cache/tessdata/por.traineddata)
    raiz_fluxos = Path(__file__).resolve().parents[2]
    dir_cache = raiz_fluxos / "cache" / "tessdata"
    if (dir_cache / "por.traineddata").exists() and (dir_cache / "por.traineddata").stat().st_size > 100_000:
        _TESSDATA_DIR_CACHE = str(dir_cache)
        return _TESSDATA_DIR_CACHE

    # 2) Reaproveita helper da Triagem (faz download sob demanda se necessário)
    try:
        from fluxos.triagem.coleta import _garantir_tessdata_por
        dir_ok = _garantir_tessdata_por()
        if dir_ok and os.path.exists(os.path.join(dir_ok, "por.traineddata")):
            _TESSDATA_DIR_CACHE = dir_ok
            return dir_ok
    except Exception as e:
        logger.debug("[PET_OCR] _garantir_tessdata_por indisponivel: %s", e)

    return None


def _renderizar_pagina_pdf_para_pil(pdf_bytes: bytes, page_index: int, dpi: int = 250) -> Any:
    """Renderiza página de PDF para PIL.Image usando fitz (PyMuPDF) ou fallback pypdfium2."""
    # 1) PyMuPDF (fitz), se instalado
    try:
        import fitz  # type: ignore
        from PIL import Image

        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if page_index >= len(doc):
                return None
            page = doc[page_index]
            pix = page.get_pixmap(dpi=dpi)
            return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    except ImportError:
        pass
    except Exception as e:
        logger.debug("[PET_OCR] Render fitz falhou pag=%d: %s", page_index, e)

    # 2) pypdfium2 (presente no ambiente junto com pdfplumber)
    try:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            if page_index >= len(doc):
                return None
            page = doc[page_index]
            try:
                bitmap = page.render(scale=dpi / 72.0)
                return bitmap.to_pil()
            finally:
                try:
                    page.close()
                except Exception:
                    pass
        finally:
            try:
                doc.close()
            except Exception:
                pass
    except Exception as e:
        logger.debug("[PET_OCR] Render pypdfium2 falhou pag=%d: %s", page_index, e)
        return None


def _ocr_paginas_pdf(
    pdf_bytes: bytes,
    id_doc: str,
    indices_paginas: Sequence[int],
    *,
    dpi: int = 250,
) -> Dict[int, str]:
    """Executa OCR via Tesseract nas páginas indicadas de um PDF (suporta fitz e pypdfium2)."""
    if not pdf_bytes or not indices_paginas:
        return {}

    try:
        import pytesseract
    except Exception as e:
        logger.debug("[PET_OCR] pytesseract indisponivel: %s", e)
        return {}

    tess_cmd = _localizar_tesseract_cmd()
    if tess_cmd:
        pytesseract.pytesseract.tesseract_cmd = tess_cmd

    tessdata_dir = _resolver_tessdata_por()
    lang = "por" if tessdata_dir else "eng"
    config = "--psm 6"
    prev_tessdata = os.environ.get("TESSDATA_PREFIX")
    if tessdata_dir:
        os.environ["TESSDATA_PREFIX"] = tessdata_dir

    resultados: Dict[int, str] = {}
    try:
        for idx in indices_paginas:
            img = _renderizar_pagina_pdf_para_pil(pdf_bytes, idx, dpi=dpi)
            if img is None:
                continue
            try:
                txt = pytesseract.image_to_string(img, lang=lang, config=config) or ""
                txt = txt.strip()
                if txt:
                    resultados[idx] = txt
            except Exception as e:
                logger.debug("[PET_OCR] Falha OCR doc=%s pag=%d: %s", id_doc, idx + 1, e)
    finally:
        if tessdata_dir:
            if prev_tessdata is None:
                os.environ.pop("TESSDATA_PREFIX", None)
            else:
                os.environ["TESSDATA_PREFIX"] = prev_tessdata

    if resultados:
        logger.info(
            "[PET_OCR] OCR extraiu %d chars em %d/%d pag(s) (doc=%s)",
            sum(len(v) for v in resultados.values()),
            len(resultados),
            len(indices_paginas),
            id_doc,
        )
    return resultados


def _extrair_texto_pdf_bytes(
    pdf_bytes: bytes,
    id_doc: str,
    *,
    apenas_primeira_pagina: bool = False,
    usar_ocr: bool = True,
    max_paginas_ocr: int = 6,
) -> Optional[str]:
    """Extrai texto de bytes PDF via pdfplumber (+ fallback PyPDF2) e OCR seletivo por página."""
    if not pdf_bytes:
        return None

    textos_por_pagina: List[str] = []
    total_paginas = 0

    # 1) Texto nativo com pdfplumber
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            total_paginas = len(pdf.pages)
            if total_paginas == 0:
                return None
            limite = 1 if apenas_primeira_pagina else total_paginas
            for i in range(limite):
                try:
                    t = (pdf.pages[i].extract_text() or "").strip()
                except Exception:
                    t = ""
                textos_por_pagina.append(t)
    except Exception as e:
        logger.debug("[PET_CTX_API] pdfplumber falhou doc=%s: %s", id_doc, e)

    # 2) Fallback PyPDF2 se pdfplumber não conseguiu abrir ou zerou todas as páginas
    if not textos_por_pagina or not any(remover_artefatos_pje(t) for t in textos_por_pagina):
        try:
            import PyPDF2

            reader = PyPDF2.PdfReader(io.BytesIO(pdf_bytes))
            total_p2 = len(reader.pages)
            if total_p2 > 0:
                total_paginas = max(total_paginas, total_p2)
                limite = 1 if apenas_primeira_pagina else total_p2
                cand_p2: List[str] = []
                for i in range(limite):
                    try:
                        t = (reader.pages[i].extract_text() or "").strip()
                    except Exception:
                        t = ""
                    cand_p2.append(t)
                if len(remover_artefatos_pje("\n".join(cand_p2))) > len(
                    remover_artefatos_pje("\n".join(textos_por_pagina))
                ):
                    textos_por_pagina = cand_p2
        except Exception as e:
            logger.debug("[PET_CTX_API] PyPDF2 fallback falhou doc=%s: %s", id_doc, e)

    # 3) Se ainda não sabemos quantas páginas o PDF tem, consulta pypdfium2
    if total_paginas == 0:
        try:
            import pypdfium2 as pdfium  # type: ignore

            doc = pdfium.PdfDocument(pdf_bytes)
            try:
                total_paginas = len(doc)
            finally:
                doc.close()
            if total_paginas > 0:
                limite = 1 if apenas_primeira_pagina else total_paginas
                textos_por_pagina = [""] * limite
        except Exception:
            return None

    # 4) Verifica texto útil por página (ignorando carimbo de assinatura PJe) e aciona OCR seletivo
    if usar_ocr and textos_por_pagina:
        limite_ocr = 1 if apenas_primeira_pagina else max(1, int(max_paginas_ocr))
        paginas_sem_texto: List[int] = []
        for idx, txt_pag in enumerate(textos_por_pagina):
            if len(paginas_sem_texto) >= limite_ocr:
                break
            util_pag = remover_artefatos_pje(txt_pag)
            if len(util_pag) < _LIMIAR_CHARS_UTEIS_PAGINA:
                paginas_sem_texto.append(idx)

        texto_util_global = remover_artefatos_pje("\n".join(textos_por_pagina))
        media_global = len(texto_util_global) / max(len(textos_por_pagina), 1)
        precisa_ocr = bool(paginas_sem_texto) and (
            media_global < _LIMIAR_CHARS_UTEIS_PAGINA
            or len(texto_util_global) < _LIMIAR_CHARS_UTEIS_DOC
            or (apenas_primeira_pagina and len(remover_artefatos_pje(textos_por_pagina[0])) < _LIMIAR_CHARS_UTEIS_PAGINA)
        )
        if precisa_ocr:
            logger.info(
                "[PET_OCR] Acionando OCR doc=%s (media_util=%.1f chars/pag, paginas_alvo=%s)",
                id_doc,
                media_global,
                [p + 1 for p in paginas_sem_texto],
            )
            ocr_map = _ocr_paginas_pdf(pdf_bytes, id_doc, paginas_sem_texto)
            for idx, txt_ocr in ocr_map.items():
                if len(remover_artefatos_pje(txt_ocr)) > len(remover_artefatos_pje(textos_por_pagina[idx])):
                    textos_por_pagina[idx] = txt_ocr

    texto_final = "\n".join(t for t in textos_por_pagina if t).strip()
    return texto_final or None


def _extrair_de_base64(
    b64_val: Any,
    id_doc: str,
    *,
    apenas_primeira_pagina: bool = False,
    usar_ocr: bool = True,
    max_paginas_ocr: int = 6,
) -> Optional[str]:
    if not isinstance(b64_val, str) or len(b64_val) < 16:
        return None
    try:
        bruto = base64.b64decode(b64_val, validate=False)
    except Exception:
        return None
    if not bruto:
        return None
    if bruto[:4] == b"%PDF":
        return _extrair_texto_pdf_bytes(
            bruto,
            id_doc,
            apenas_primeira_pagina=apenas_primeira_pagina,
            usar_ocr=usar_ocr,
            max_paginas_ocr=max_paginas_ocr,
        )
    try:
        dec = bruto.decode("utf-8", errors="ignore")
    except Exception:
        return None
    limpo = _limpar_html_para_texto(dec)
    if apenas_primeira_pagina:
        limpo = limpo[:3500]
    return limpo or None


def resolver_cliente_e_processo(driver: Any, item: Any = None) -> Tuple[Optional[Any], str]:
    """Resolve `(PjeApiClient, id_processo)` de forma unificada a partir de `driver` e `item`."""
    client = None
    try:
        from Fix.variaveis import cliente_para
        client = cliente_para(driver)
    except Exception as e:
        logger.debug("[PET_CTX_API] cliente_para indisponivel: %s", e)

    if client is None:
        try:
            from Fix.variaveis import PjeApiClient, session_from_driver
            sess, trt_host = session_from_driver(driver)
            client = PjeApiClient(sess, trt_host)
        except Exception as e:
            logger.debug("[PET_CTX_API] session_from_driver falhou: %s", e)

    id_proc = str(getattr(item, "id_processo", "") or "").strip() if item is not None else ""
    if not id_proc and driver is not None:
        m_url = re.search(r"/processo/(\d+)\b", str(getattr(driver, "current_url", "") or ""))
        if m_url:
            id_proc = m_url.group(1)

    if not id_proc and client is not None and item is not None:
        num = str(getattr(item, "numero_processo", "") or "").strip()
        if num:
            try:
                id_proc = str(client.id_processo_por_numero(num) or "").strip()
            except Exception as e:
                logger.debug("[PET_CTX_API] id_processo_por_numero(%s) falhou: %s", num, e)

    return client, id_proc


def _limpar_html_para_texto(bruto: str) -> str:
    sem_script = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", bruto or "")
    com_quebras = re.sub(r"(?i)</?(?:p|div|br|tr|li|h[1-6])\b[^>]*>", "\n", sem_script)
    sem_tags = re.sub(r"<[^>]+>", " ", com_quebras)
    desescapado = html_lib.unescape(sem_tags)
    linhas = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in desescapado.splitlines()]
    return "\n".join(ln for ln in linhas if ln).strip()


def _extrair_de_objeto_documento(
    obj: Dict[str, Any],
    id_doc: str,
    *,
    apenas_primeira_pagina: bool = False,
    usar_ocr: bool = True,
    max_paginas_ocr: int = 6,
) -> Optional[str]:
    for chave in (
        "conteudo",
        "conteudoHtml",
        "conteudoTexto",
        "texto",
        "html",
        "modeloDocumento",
        "previewModeloDocumento",
    ):
        val = obj.get(chave)
        if isinstance(val, str) and val.strip():
            limpo = _limpar_html_para_texto(val)
            if len(remover_artefatos_pje(limpo)) >= 15:
                return limpo[:3500] if apenas_primeira_pagina else limpo

    for chave_b64 in ("conteudoBase64", "arquivo", "pdf", "bytes"):
        val_b64 = obj.get(chave_b64)
        if isinstance(val_b64, str) and len(val_b64) >= 16:
            txt_b64 = _extrair_de_base64(
                val_b64,
                id_doc,
                apenas_primeira_pagina=apenas_primeira_pagina,
                usar_ocr=usar_ocr,
                max_paginas_ocr=max_paginas_ocr,
            )
            if txt_b64 and len(remover_artefatos_pje(txt_b64)) >= 15:
                return txt_b64
    return None


def extrair_texto_documento_api(
    client: Any,
    id_proc: str,
    id_doc: str,
    *,
    apenas_primeira_pagina: bool = False,
    timeout: int = 45,
    usar_ocr: bool = True,
    max_paginas_ocr: int = 6,
) -> Optional[str]:
    """Extrai o texto de um documento do PJe via API (HTML, PDF nativo, PDF escaneado com OCR e base64)."""
    if not client or not id_proc or not id_doc:
        return None

    melhor_fallback: Optional[str] = None

    # 1) Endpoint /html (rápido e ideal para despachos/petições HTML; alguns despachos assinados retornam JSON com modeloDocumento)
    if not apenas_primeira_pagina:
        try:
            url_html = client._url(
                f"/pje-comum-api/api/processos/id/{id_proc}/documentos/id/{id_doc}/html"
            )
            r_html = client.sess.get(url_html, timeout=min(timeout, 15))
            if r_html.ok and r_html.text:
                ctype_h = (r_html.headers.get("Content-Type") or "").lower()
                raw_h = r_html.text
                if "json" in ctype_h or raw_h.lstrip().startswith("{"):
                    try:
                        obj_h = r_html.json()
                        if isinstance(obj_h, dict):
                            txt_obj_h = _extrair_de_objeto_documento(
                                obj_h,
                                id_doc,
                                apenas_primeira_pagina=False,
                                usar_ocr=usar_ocr,
                                max_paginas_ocr=max_paginas_ocr,
                            )
                            if txt_obj_h:
                                return txt_obj_h
                    except Exception:
                        pass
                else:
                    txt_h = _limpar_html_para_texto(raw_h)
                    if len(remover_artefatos_pje(txt_h)) >= 20:
                        return txt_h
                    if txt_h:
                        melhor_fallback = txt_h
        except Exception as e:
            logger.debug("[PET_CTX_API] /html falhou doc=%s: %s", id_doc, e)

    # 2) Endpoint /conteudo (PDF nativo/escaneado, JSON com base64 ou HTML/texto)
    try:
        url_bin = client._url(
            f"/pje-comum-api/api/processos/id/{id_proc}/documentos/id/{id_doc}/conteudo"
        )
        resp = client.sess.get(url_bin, timeout=timeout)
        if resp.status_code == 401:
            logger.warning("[PET_CTX_API] HTTP 401 ao ler doc=%s (sessao expirada)", id_doc)
            return None
        if resp.ok:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            eh_pdf = "pdf" in ctype or (bool(resp.content) and resp.content[:4] == b"%PDF")

            if eh_pdf:
                txt_pdf = _extrair_texto_pdf_bytes(
                    resp.content,
                    id_doc,
                    apenas_primeira_pagina=apenas_primeira_pagina,
                    usar_ocr=usar_ocr,
                    max_paginas_ocr=max_paginas_ocr,
                )
                if txt_pdf and len(remover_artefatos_pje(txt_pdf)) >= 15:
                    return txt_pdf
                if txt_pdf and not melhor_fallback:
                    melhor_fallback = txt_pdf
            else:
                raw_txt = resp.text or ""
                if "json" in ctype or raw_txt.lstrip().startswith("{"):
                    try:
                        obj = resp.json()
                        if isinstance(obj, dict):
                            txt_obj = _extrair_de_objeto_documento(
                                obj,
                                id_doc,
                                apenas_primeira_pagina=apenas_primeira_pagina,
                                usar_ocr=usar_ocr,
                                max_paginas_ocr=max_paginas_ocr,
                            )
                            if txt_obj:
                                return txt_obj
                    except Exception:
                        pass

                texto_limpo = _limpar_html_para_texto(raw_txt)
                if apenas_primeira_pagina:
                    texto_limpo = texto_limpo[:3500]
                if len(remover_artefatos_pje(texto_limpo)) >= 15:
                    return texto_limpo
                if texto_limpo and not melhor_fallback:
                    melhor_fallback = texto_limpo
        else:
            logger.debug("[PET_CTX_API] HTTP %s ao ler doc=%s", resp.status_code, id_doc)
    except Exception as e:
        logger.debug("[PET_CTX_API] Falha ao extrair doc=%s via /conteudo: %s", id_doc, e)

    # 3) Fallback metadados completos (`documento_por_id` com `conteudoBase64` / `conteudoHtml`)
    if hasattr(client, "documento_por_id"):
        try:
            doc_obj = client.documento_por_id(
                id_proc,
                id_doc,
                incluirAssinatura=True,
                incluirAnexos=True,
            )
            if isinstance(doc_obj, dict):
                txt_doc = _extrair_de_objeto_documento(
                    doc_obj,
                    id_doc,
                    apenas_primeira_pagina=apenas_primeira_pagina,
                    usar_ocr=usar_ocr,
                    max_paginas_ocr=max_paginas_ocr,
                )
                if txt_doc:
                    return txt_doc
        except Exception as e:
            logger.debug("[PET_CTX_API] documento_por_id falhou doc=%s: %s", id_doc, e)

    # 4) Fallback canônico `Fix.variaveis.obter_texto_documento` (cobre endpoints alternativos)
    try:
        from Fix.variaveis import obter_texto_documento

        txt_var = obter_texto_documento(client, id_proc, id_doc) or ""
        if txt_var:
            txt_var = _limpar_html_para_texto(txt_var) if "<" in txt_var and ">" in txt_var else txt_var.strip()
            if apenas_primeira_pagina:
                txt_var = txt_var[:3500]
            if len(remover_artefatos_pje(txt_var)) >= 15:
                return txt_var
            if not melhor_fallback:
                melhor_fallback = txt_var
    except Exception as e:
        logger.debug("[PET_CTX_API] obter_texto_documento fallback falhou doc=%s: %s", id_doc, e)

    return melhor_fallback


def _localizar_anexos_documento_timeline(
    timeline: Sequence[Dict[str, Any]],
    id_doc: str,
) -> List[Dict[str, Any]]:
    """Encontra anexos vinculados ao documento principal (via campo `anexos` ou `idDocumentoPai`)."""
    alvo = str(id_doc or "").strip()
    if not alvo:
        return []

    encontrados: List[Dict[str, Any]] = []
    vistos: set = set()

    for doc in timeline or []:
        if not isinstance(doc, dict):
            continue
        did = doc_id_timeline(doc)
        did_unico = str(doc.get("idUnicoDocumento") or "").strip()
        if did == alvo or did_unico == alvo:
            for anx in doc.get("anexos") or []:
                if not isinstance(anx, dict):
                    continue
                aid = doc_id_timeline(anx) or str(anx.get("idUnicoDocumento") or "").strip()
                if aid and aid != alvo and aid not in vistos:
                    vistos.add(aid)
                    encontrados.append(anx)

        pai = str(doc.get("idDocumentoPai") or "").strip()
        if pai == alvo and did and did != alvo and did not in vistos:
            vistos.add(did)
            encontrados.append(doc)

    return encontrados


def extrair_texto_peticao_com_anexos_api(
    client: Any,
    id_proc: str,
    id_doc: str,
    *,
    timeout: int = 45,
    usar_ocr: bool = True,
    max_paginas_ocr: int = 6,
    max_anexos: int = 2,
    limiar_folha_rosto: int = 120,
) -> Optional[str]:
    """Extrai o texto da petição (com OCR) e complementa com anexos se a petição for folha-de-rosto/vazia."""
    texto_principal = extrair_texto_documento_api(
        client,
        id_proc,
        id_doc,
        timeout=timeout,
        usar_ocr=usar_ocr,
        max_paginas_ocr=max_paginas_ocr,
    )
    texto_util_principal = remover_artefatos_pje(texto_principal or "")
    if len(texto_util_principal) >= limiar_folha_rosto:
        return texto_principal

    # Corpo principal vazio ou curtíssimo ("segue anexo..."): consulta anexos vinculados na timeline
    partes_texto: List[str] = []
    if texto_util_principal:
        partes_texto.append(texto_principal or "")

    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    anexos = _localizar_anexos_documento_timeline(timeline, id_doc)
    for anx in anexos[: max(0, int(max_anexos))]:
        aid = doc_id_timeline(anx) or str(anx.get("idUnicoDocumento") or "").strip()
        if not aid:
            continue
        titulo = str(anx.get("titulo") or anx.get("tipo") or "").strip()
        txt_anx = extrair_texto_documento_api(
            client,
            id_proc,
            aid,
            timeout=timeout,
            usar_ocr=usar_ocr,
            max_paginas_ocr=min(max_paginas_ocr, 4),
        )
        util_anx = remover_artefatos_pje(txt_anx or "")
        if util_anx:
            bloco = f"{titulo}\n{txt_anx}" if titulo else (txt_anx or "")
            partes_texto.append(bloco)
            logger.info(
                "[PET_API] Anexo %s complementou peticao folha-de-rosto doc=%s (%d chars uteis)",
                aid,
                id_doc,
                len(util_anx),
            )

    combinado = "\n\n".join(p for p in partes_texto if p and p.strip()).strip()
    if len(remover_artefatos_pje(combinado)) >= 15:
        return combinado
    return None


def obter_timeline_documentos(
    client: Any,
    id_proc: str,
    *,
    com_movimentos: bool = False,
) -> List[Dict[str, Any]]:
    """Consulta a timeline do processo via API e retorna apenas entradas dict válidas."""
    if not client or not id_proc:
        return []
    try:
        tl = client.timeline(
            id_proc,
            buscarDocumentos=True,
            buscarMovimentos=com_movimentos,
        ) or []
        return [d for d in tl if isinstance(d, dict)]
    except Exception as e:
        logger.debug("[PET_CTX_API] Falha ao consultar timeline proc=%s: %s", id_proc, e)
        return []


def doc_id_timeline(doc: Dict[str, Any]) -> str:
    return str(doc.get("id") or doc.get("idDocumento") or "").strip()


def doc_rotulo_timeline(doc: Dict[str, Any]) -> str:
    return normalizar_basico(
        " ".join(
            str(doc.get(k) or "")
            for k in ("tipo", "tipoDocumento", "nomeTipoDocumento", "titulo", "descricao")
        )
    )


def listar_atos_judiciais_timeline(
    timeline: Sequence[Dict[str, Any]],
    tipos: Iterable[str] = ("despacho", "decisao", "sentenca"),
    *,
    antes_de_id: Optional[int] = None,
    limite: int = 5,
) -> List[Tuple[str, Dict[str, Any]]]:
    """Filtra atos judiciais na timeline (mais recentes primeiro) por prefixo do tipo normalizado."""
    tipos_norm = tuple(normalizar_basico(t) for t in tipos if t)
    encontrados: List[Tuple[str, Dict[str, Any]]] = []
    for doc in timeline or []:
        if not isinstance(doc, dict):
            continue
        tipo_raw = normalizar_basico(
            str(doc.get("tipo") or doc.get("tipoDocumento") or doc.get("nomeTipoDocumento") or doc.get("titulo") or "")
        )
        matched = next((t for t in tipos_norm if tipo_raw.startswith(t)), None)
        if not matched:
            continue
        if antes_de_id is not None:
            did_str = doc_id_timeline(doc)
            if did_str.isdigit() and int(did_str) >= antes_de_id:
                continue
        encontrados.append((matched, doc))
        if limite > 0 and len(encontrados) >= limite:
            break
    return encontrados


def _normalizar_polo_parte(valor: Any) -> str:
    n = normalizar_basico(valor)
    if n in ("a", "ativo", "autor", "reclamante", "exequente"):
        return "ativo"
    if n in ("p", "passivo", "reu", "reclamada", "reclamado", "executado", "executada"):
        return "passivo"
    return "terceiro"


def _nomes_advogados_da_parte(parte: Dict[str, Any]) -> List[str]:
    nomes: List[str] = []
    adv_unico = parte.get("advogado")
    if isinstance(adv_unico, dict):
        n = str(adv_unico.get("nome") or "").strip()
        if n:
            nomes.append(n)
    for chave in ("representantes", "representante", "advogados", "procuradores"):
        reps = parte.get(chave)
        if isinstance(reps, list):
            for r in reps:
                if isinstance(r, dict):
                    n = str(r.get("nome") or r.get("nomeParte") or r.get("nomePessoa") or "").strip()
                    if n:
                        nomes.append(n)
                elif isinstance(r, str) and r.strip():
                    nomes.append(r.strip())
    proc_obj = parte.get("procuradoria")
    if isinstance(proc_obj, dict):
        np = str(proc_obj.get("nome") or proc_obj.get("descricao") or "").strip()
        if np:
            nomes.append(np)
    return nomes


def obter_partes_estruturadas(client: Any, id_proc: str) -> Dict[str, Any]:
    """Lê partes e advogados via API (com fallback em `dadosatuais.json`) num formato único."""
    ativos: List[Dict[str, Any]] = []
    passivos: List[Dict[str, Any]] = []
    terceiros: List[Dict[str, Any]] = []
    origem = "vazio"

    if client and id_proc:
        try:
            raw = client.partes(id_proc)
            if isinstance(raw, dict) and raw:
                ativos = [p for p in (raw.get("ATIVO") or raw.get("ativo") or raw.get("autor") or []) if isinstance(p, dict)]
                passivos = [p for p in (raw.get("PASSIVO") or raw.get("passivo") or raw.get("reu") or []) if isinstance(p, dict)]
                terceiros = [
                    p
                    for p in (raw.get("TERCEIROS") or raw.get("OUTROS") or raw.get("terceiro") or raw.get("terceiros") or [])
                    if isinstance(p, dict)
                ]
                if ativos or passivos or terceiros:
                    origem = "api"
            elif isinstance(raw, list) and raw:
                for p in raw:
                    if not isinstance(p, dict):
                        continue
                    polo = _normalizar_polo_parte(p.get("polo") or p.get("tipoPolo") or p.get("tipo"))
                    if polo == "ativo":
                        ativos.append(p)
                    elif polo == "passivo":
                        passivos.append(p)
                    else:
                        terceiros.append(p)
                if ativos or passivos or terceiros:
                    origem = "api"
        except Exception as e:
            logger.debug("[PET_CTX_API] Falha ao consultar partes via API proc=%s: %s", id_proc, e)

    if origem == "vazio":
        try:
            p_json = Path("dadosatuais.json")
            if p_json.exists():
                d = json.loads(p_json.read_text(encoding="utf-8"))
                ativos = [p for p in (d.get("autor") or []) if isinstance(p, dict)]
                passivos = [p for p in (d.get("reu") or []) if isinstance(p, dict)]
                terceiros = [p for p in (d.get("terceiro") or []) if isinstance(p, dict)]
                origem = "dadosatuais"
        except Exception as e:
            logger.debug("[PET_CTX_API] Fallback dadosatuais.json falhou: %s", e)

    advogados_todos: List[str] = []
    advogados_passivo: List[str] = []
    for p in ativos:
        advogados_todos.extend(_nomes_advogados_da_parte(p))
    for p in passivos:
        advs_p = _nomes_advogados_da_parte(p)
        advogados_passivo.extend(advs_p)
        advogados_todos.extend(advs_p)

    reu_tem_advogado = bool(advogados_passivo) or any(bool(p.get("procuradoria")) for p in passivos)
    todos_reus_com_advogado = bool(passivos) and all(
        bool(_nomes_advogados_da_parte(p)) or bool(p.get("procuradoria"))
        for p in passivos
    )
    um_reu_com_advogado = len(passivos) == 1 and reu_tem_advogado

    nomes_terceiros = [normalizar_basico(t.get("nome") or t.get("nomeParte") or "") for t in terceiros]
    papeis_terceiros = [
        normalizar_basico(t.get("tipo") or t.get("papel") or t.get("tipoParte") or "")
        for t in terceiros
    ]
    sem_perito_terceiro = not any(
        "perito" in n or "perito" in pap
        for n, pap in zip(nomes_terceiros, papeis_terceiros)
    )
    nomes_todas_partes = [
        normalizar_basico(p.get("nome") or p.get("nomeParte") or "")
        for p in (ativos + passivos + terceiros)
    ]
    sem_perito_rogerio = not any("rogerio" in n for n in nomes_todas_partes)

    return {
        "origem": origem,
        "ativos": ativos,
        "passivos": passivos,
        "terceiros": terceiros,
        "advogados": advogados_todos,
        "advogados_passivo": advogados_passivo,
        "reu_tem_advogado": reu_tem_advogado,
        "todos_reus_com_advogado": todos_reus_com_advogado,
        "um_reu_com_advogado": um_reu_com_advogado,
        "sem_perito_terceiro": sem_perito_terceiro,
        "sem_perito_rogerio": sem_perito_rogerio,
    }


def _parse_data_iso_para_date(valor: Any):
    from datetime import date, datetime

    s = str(valor or "").strip()
    if not s:
        return None
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    m_br = re.match(r"^(\d{2})/(\d{2})/(\d{4})", s)
    if m_br:
        try:
            return date(int(m_br.group(3)), int(m_br.group(2)), int(m_br.group(1)))
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except Exception:
        return None


def obter_audiencias_designadas_api(
    client: Any,
    id_proc: str,
    *,
    hoje: Optional[Any] = None,
    timeout: int = 15,
) -> List[Dict[str, Any]]:
    """Lista audiências ativas/designadas do processo via API com tipo e dias corridos até a data."""
    from datetime import date

    if not client or not id_proc:
        return []

    data_ref = hoje if isinstance(hoje, date) else date.today()
    inativas = {
        "c", "cancelada", "cancelado",
        "f", "finalizada", "finalizado",
        "r", "realizada", "realizado", "redesignada", "redesignado",
        "e", "excluida", "excluido",
        "n", "nao realizada", "nao realizado",
    }

    try:
        url = client._url(f"/pje-comum-api/api/processos/id/{id_proc}/audiencias")
        r = client.sess.get(url, timeout=timeout)
        if not r.ok:
            return []
        raw = r.json()
    except Exception as e:
        logger.debug("[PET_CTX_API] Falha ao consultar audiencias proc=%s: %s", id_proc, e)
        return []

    lista = raw if isinstance(raw, list) else (raw.get("resultado") if isinstance(raw, dict) else [])
    if not isinstance(lista, list):
        return []

    ativas: List[Dict[str, Any]] = []
    for a in lista:
        if not isinstance(a, dict):
            continue
        raw_st = a.get("status") or a.get("statusDescricao") or a.get("situacao") or ""
        if isinstance(raw_st, dict):
            st_str = str(raw_st.get("codigo") or raw_st.get("sigla") or raw_st.get("descricao") or "")
        else:
            st_str = str(raw_st)
        st_norm = normalizar_basico(st_str)
        eh_ativa = (
            not st_norm
            or st_norm in ("m", "marcada", "marcado", "designada", "designado", "agendada", "agendado")
            or st_norm not in inativas
        )
        if not eh_ativa:
            continue

        tipo_obj = a.get("tipo") if isinstance(a.get("tipo"), dict) else {}
        tipo_str = str(
            a.get("descricaoTipoAudiencia")
            or a.get("tipoAudiencia")
            or tipo_obj.get("descricao")
            or (a.get("tipo") if isinstance(a.get("tipo"), str) else "")
            or ""
        ).strip()
        data_raw = a.get("dataInicio") or a.get("dataAudiencia") or a.get("data") or ""
        dt = _parse_data_iso_para_date(data_raw)
        dias_corridos = (dt - data_ref).days if dt is not None else None
        ativas.append({
            "id": a.get("id"),
            "status": st_str,
            "tipo": tipo_str,
            "data": dt.isoformat() if dt is not None else "",
            "dias_corridos": dias_corridos,
        })
    return ativas


_TIPOS_DOC_PARTE_IGNORAR_SISBAJUD = (
    "peticao",
    "manifestacao",
    "requerimento",
    "recurso",
    "agravo",
    "impugnacao",
    "contestacao",
    "embargos",
    "replica",
    "razoes",
    "contra",
)


def calcular_dias_ultimo_sisbajud_timeline(
    timeline: Sequence[Dict[str, Any]],
    *,
    hoje: Optional[Any] = None,
) -> Optional[int]:
    """Retorna quantos dias corridos se passaram desde o documento oficial SISBAJUD/Teimosinha
    mais recente na timeline (ignorando petições/manifestações das partes). Retorna None se não houver."""
    from datetime import date

    data_ref = hoje if isinstance(hoje, date) else date.today()
    menor_dias: Optional[int] = None

    for doc in timeline or []:
        if not isinstance(doc, dict):
            continue
        tipo_norm = normalizar_basico(
            doc.get("tipo") or doc.get("tipoDocumento") or doc.get("nomeTipoDocumento") or ""
        )
        if any(tipo_norm.startswith(p) for p in _TIPOS_DOC_PARTE_IGNORAR_SISBAJUD):
            continue

        rotulo = doc_rotulo_timeline(doc)
        if "sisbajud" not in rotulo and "teimosinha" not in rotulo:
            continue

        data_raw = (
            doc.get("data")
            or doc.get("dataJuntada")
            or doc.get("dataInclusao")
            or doc.get("dataHora")
            or ""
        )
        dt = _parse_data_iso_para_date(data_raw)
        if dt is None:
            continue
        dias = (data_ref - dt).days
        if dias < 0:
            dias = 0
        if menor_dias is None or dias < menor_dias:
            menor_dias = dias

    return menor_dias


def obter_dias_ultimo_sisbajud_api(
    client: Any,
    id_proc: str,
    *,
    hoje: Optional[Any] = None,
) -> Optional[int]:
    """Consulta a timeline via API e devolve quantos dias faz desde o último SISBAJUD oficial."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    return calcular_dias_ultimo_sisbajud_timeline(timeline, hoje=hoje)


def processo_ja_tem_penhora_rosto_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_despachos: int = 3,
) -> bool:
    """Verifica na timeline via API se já existe deferimento/ofício anterior de penhora no rosto dos autos."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    for doc in timeline:
        if not isinstance(doc, dict):
            continue
        if antes_de_id is not None:
            did_str = doc_id_timeline(doc)
            if did_str.isdigit() and int(did_str) >= antes_de_id:
                continue
        tipo_norm = normalizar_basico(
            doc.get("tipo") or doc.get("tipoDocumento") or doc.get("nomeTipoDocumento") or ""
        )
        if any(tipo_norm.startswith(p) for p in _TIPOS_DOC_PARTE_IGNORAR_SISBAJUD):
            continue
        rotulo = doc_rotulo_timeline(doc)
        if "penhora no rosto" in rotulo or "rosto dos autos" in rotulo:
            return True

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("despacho", "decisao"),
        antes_de_id=antes_de_id,
        limite=limite_despachos,
    )
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if "penhora no rosto" in txt_norm or "rosto dos autos" in txt_norm:
            return True
    return False


def ultimo_despacho_fala_extincao_acordo_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_despachos: int = 2,
) -> bool:
    """Verifica se algum dos últimos despachos anteriores fala de extinção do feito/acordo após quitação/custas."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("despacho", "decisao"),
        antes_de_id=antes_de_id,
        limite=limite_despachos,
    )
    termos_extincao = (
        "extincao do feito",
        "extincao do acordo",
        "extincao da execucao",
        "conclusos para extincao",
        "reputa cumprido acordo",
        "extinto acordo",
    )
    termos_contexto = ("acordo", "presumo quitado", "quitado", "custas")
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in termos_extincao) and any(c in txt_norm for c in termos_contexto):
            return True
    return False


def obter_classe_judicial_api(client: Any, id_proc: str, item: Any = None) -> str:
    """Retorna sigla/descrição da classe judicial do processo (ex.: 'HTE Homologação de Transação Extrajudicial')."""
    partes_txt: List[str] = []
    if item is not None:
        for attr in ("classe", "classe_judicial", "sigla_classe"):
            v = getattr(item, attr, "")
            if v:
                partes_txt.append(str(v))

    if not partes_txt and client and id_proc and hasattr(client, "processo_por_id"):
        try:
            proc = client.processo_por_id(id_proc) or {}
            cj = proc.get("classeJudicial")
            if isinstance(cj, dict):
                for k in ("sigla", "descricao", "nome"):
                    if cj.get(k):
                        partes_txt.append(str(cj[k]))
            elif isinstance(cj, str) and cj.strip():
                partes_txt.append(cj.strip())
            if proc.get("siglaClasse"):
                partes_txt.append(str(proc["siglaClasse"]))
        except Exception as e:
            logger.debug("[PET_CTX_API] Falha ao ler classeJudicial proc=%s: %s", id_proc, e)

    if not partes_txt:
        try:
            p_json = Path("dadosatuais.json")
            if p_json.exists():
                d = json.loads(p_json.read_text(encoding="utf-8"))
                cj = d.get("classeJudicial")
                if isinstance(cj, dict):
                    for k in ("sigla", "descricao"):
                        if cj.get(k):
                            partes_txt.append(str(cj[k]))
                elif isinstance(cj, str) and cj.strip():
                    partes_txt.append(cj.strip())
        except Exception:
            pass

    return " ".join(partes_txt).strip()


def eh_processo_hte_api(client: Any, id_proc: str, item: Any = None) -> bool:
    """Retorna True se o processo for da classe HTE (Homologação de Transação Extrajudicial)."""
    classe_norm = normalizar_basico(obter_classe_judicial_api(client, id_proc, item=item))
    if not classe_norm:
        return False
    return bool(
        re.search(r"\bhte\b", classe_norm)
        or "transacao extrajudicial" in classe_norm
    )


def executar_wrapper_ato(fn_ato: Any, driver: Any, *args: Any, **kwargs: Any) -> bool:
    """Executa wrapper de ato padronizando retorno bool/tupla."""
    if not callable(fn_ato):
        return False
    res = fn_ato(driver, *args, **kwargs)
    return bool(res[0] if isinstance(res, tuple) else res)
