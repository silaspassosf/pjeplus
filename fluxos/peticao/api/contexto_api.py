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


_CACHE_TEXTO_DOC_API: Dict[Tuple[str, str, bool], str] = {}
_CACHE_TEXTO_DOC_MAX = 400


def _extrair_texto_documento_api_sem_cache(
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
    """Extrai o texto de um documento via API com cache LRU em memória por `(id_proc, id_doc)`."""
    if not client or not id_proc or not id_doc:
        return None
    chave = (str(id_proc), str(id_doc), bool(apenas_primeira_pagina))
    if chave in _CACHE_TEXTO_DOC_API:
        return _CACHE_TEXTO_DOC_API[chave]
    res = _extrair_texto_documento_api_sem_cache(
        client,
        id_proc,
        id_doc,
        apenas_primeira_pagina=apenas_primeira_pagina,
        timeout=timeout,
        usar_ocr=usar_ocr,
        max_paginas_ocr=max_paginas_ocr,
    )
    if res:
        if len(_CACHE_TEXTO_DOC_API) >= _CACHE_TEXTO_DOC_MAX:
            _CACHE_TEXTO_DOC_API.pop(next(iter(_CACHE_TEXTO_DOC_API)), None)
        _CACHE_TEXTO_DOC_API[chave] = res
    return res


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


def _eh_rascunho_nao_assinado_timeline(doc: Dict[str, Any]) -> bool:
    """Rascunhos/minutas não assinadas na timeline do PJe não trazem `data` nem `idSignatario`/`nomeSignatario`
    num item completo da API (`codigoDocumento`/`idUsuario`)."""
    if "data" in doc and doc.get("data") is None and not doc.get("idSignatario") and not doc.get("nomeSignatario"):
        return True
    if (
        ("codigoDocumento" in doc or "idUsuario" in doc or "ativo" in doc)
        and not doc.get("data")
        and not doc.get("idSignatario")
        and not doc.get("nomeSignatario")
    ):
        return True
    return False


def listar_atos_judiciais_timeline(
    timeline: Sequence[Dict[str, Any]],
    tipos: Iterable[str] = ("despacho", "decisao", "sentenca"),
    *,
    antes_de_id: Optional[int] = None,
    limite: int = 15,
    ignorar_rascunhos: bool = True,
) -> List[Tuple[str, Dict[str, Any]]]:
    """Filtra atos judiciais assinados na timeline (mais recentes primeiro) por prefixo do tipo normalizado."""
    tipos_norm = tuple(normalizar_basico(t) for t in tipos if t)
    encontrados: List[Tuple[str, Dict[str, Any]]] = []
    for doc in timeline or []:
        if not isinstance(doc, dict):
            continue
        if ignorar_rascunhos and _eh_rascunho_nao_assinado_timeline(doc):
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
    limite_despachos: int = 15,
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


def _eh_rubrica_custas(obrigacao: Dict[str, Any]) -> bool:
    rub = obrigacao.get("tipoRubrica") or {}
    if not isinstance(rub, dict):
        return False
    if rub.get("codigo") == 45:
        return True
    elem = rub.get("elementoDominio") or {}
    if isinstance(elem, dict) and str(elem.get("codigo") or "") == "7164":
        return True
    desc = normalizar_basico(rub.get("descricao") or elem.get("valor") or "")
    return "custas" in desc


def _transitar_para_tarefa_acordo_api(client: Any, id_proc: str) -> bool:
    """Garante que o processo esteja na tarefa 462 (Aguardando cumprimento de acordo) via API."""
    sess = getattr(client, "sess", None)
    if sess is None:
        return False
    base = f"https://pje.trt2.jus.br/pje-comum-api/api/processos/id/{id_proc}"

    def _tarefa_atual() -> Optional[Dict[str, Any]]:
        r = sess.get(f"{base}/tarefas?maisRecente=true", timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        return data[0] if isinstance(data, list) and data else None

    def _transitar_de(id_t: int, destino_norm: str) -> bool:
        r_tr = sess.get(f"{base}/tarefas/{id_t}/transicoes", timeout=15)
        if r_tr.status_code != 200:
            return False
        trs = r_tr.json() if isinstance(r_tr.json(), list) else []
        alvo = None
        for t in trs:
            if isinstance(t, dict) and t.get("transicaoDisponivel") is False:
                continue
            nome = t if isinstance(t, str) else (t.get("nomeTransicaoDestino") or t.get("nome") or "")
            if destino_norm in normalizar_basico(nome):
                alvo = nome
                break
        if not alvo:
            return False
        try:
            sess.put(f"{base}/tarefas/{id_t}/", json={"idProcesso": int(id_proc)}, timeout=15)
        except Exception:
            pass
        r_post = sess.post(
            f"{base}/tarefas/{id_t}/transicoes",
            json={
                "idProcesso": int(id_proc),
                "idTarefaOrigem": int(id_t),
                "nomeTransicaoDestino": alvo,
            },
            timeout=15,
        )
        return r_post.status_code in (200, 201, 204)

    tar = _tarefa_atual()
    if not tar:
        return False
    id_t = int(tar.get("idTarefa") or 0)
    if id_t == 462:
        return True

    # Tenta transição direta para Aguardando cumprimento de acordo; se não houver, roteia via Análise (500)
    if not _transitar_de(id_t, "aguardando cumprimento de acordo"):
        if id_t != 500 and _transitar_de(id_t, "analise"):
            tar2 = _tarefa_atual()
            id_t2 = int(tar2.get("idTarefa") or 0) if tar2 else 0
            if id_t2 and id_t2 != 462:
                _transitar_de(id_t2, "aguardando cumprimento de acordo")

    tar_final = _tarefa_atual()
    return bool(tar_final and int(tar_final.get("idTarefa") or 0) == 462)


def registrar_custas_acordo_api(client: Any, id_proc: str) -> Dict[str, Any]:
    """Registra o cumprimento da(s) rubrica(s) de Custas no último acordo judicial via API:
    1) GET /acordos?ultimoAcordo=true&calcularValorTotalAcordo=true&codigoAcordoJudicialTipo=A
    2) GET /acordos/id/{idAcordo}/obrigacoespagar + /obrigacoesfazer
    3) Se houver Custas pendentes, transita para tarefa 462 (Aguardando cumprimento de acordo),
       faz lock PUT /tarefas/462/ e envia PATCH obrigacoespagar/cumprimento + obrigacoesfazer/cumprimento
       marcando cumprida=True apenas nas obrigações de Custas.
    4) Retorna status consolidado indicando se todas as obrigações do acordo estão cumpridas/dispensadas.
    """
    res_vazio: Dict[str, Any] = {
        "tem_acordo": False,
        "id_acordo": None,
        "custas_registradas": False,
        "todas_cumpridas": False,
        "pendentes": 0,
    }
    sess = getattr(client, "sess", None)
    if sess is None or not id_proc:
        return res_vazio

    base = f"https://pje.trt2.jus.br/pje-comum-api/api/processos/id/{id_proc}"
    try:
        r_ac = sess.get(
            f"{base}/acordos?ultimoAcordo=true&calcularValorTotalAcordo=true&codigoAcordoJudicialTipo=A",
            timeout=15,
        )
        if r_ac.status_code != 200:
            return res_vazio
        acordos = r_ac.json()
        if not isinstance(acordos, list) or not acordos:
            return res_vazio
        acordo = acordos[0]
        id_ac = acordo.get("idAcordoJudicial")
        if not id_ac:
            return res_vazio
        cod_tipo = str(acordo.get("codigoAcordoJudicialTipo") or "A")

        r_pag = sess.get(f"{base}/acordos/id/{id_ac}/obrigacoespagar", timeout=15)
        r_faz = sess.get(f"{base}/acordos/id/{id_ac}/obrigacoesfazer", timeout=15)
        ob_pagar = r_pag.json() if (r_pag.status_code == 200 and isinstance(r_pag.json(), list)) else []
        ob_fazer = r_faz.json() if (r_faz.status_code == 200 and isinstance(r_faz.json(), list)) else []

        custas_pendentes = [
            o for o in ob_pagar
            if _eh_rubrica_custas(o) and not o.get("cumprida") and not o.get("dispensada")
        ]
        custas_registradas = False

        if custas_pendentes:
            _transitar_para_tarefa_acordo_api(client, id_proc)
            try:
                sess.put(f"{base}/tarefas/462/", json={"idProcesso": int(id_proc)}, timeout=15)
            except Exception:
                pass

            payload_pagar = []
            for o in ob_pagar:
                copia = dict(o)
                if _eh_rubrica_custas(copia) and not copia.get("dispensada"):
                    copia["cumprida"] = True
                payload_pagar.append(copia)

            r_patch_pag = sess.patch(
                f"{base}/acordos/id/{id_ac}/obrigacoespagar/cumprimento?codigoAcordoJudicialTipo={cod_tipo}",
                json=payload_pagar,
                timeout=15,
            )
            sess.patch(
                f"{base}/acordos/id/{id_ac}/obrigacoesfazer/cumprimento",
                json=ob_fazer,
                timeout=15,
            )
            if r_patch_pag.status_code in (200, 204):
                custas_registradas = True
                ob_pagar = payload_pagar

        pendentes_pag = sum(1 for o in ob_pagar if not o.get("cumprida") and not o.get("dispensada"))
        pendentes_faz = sum(1 for o in ob_fazer if not o.get("cumprida") and not o.get("dispensada"))
        total_pendentes = pendentes_pag + pendentes_faz

        return {
            "tem_acordo": True,
            "id_acordo": id_ac,
            "custas_registradas": custas_registradas,
            "todas_cumpridas": total_pendentes == 0 and (len(ob_pagar) > 0 or len(ob_fazer) > 0),
            "pendentes": total_pendentes,
        }
    except Exception as exc:
        logger.warning("[ACORDO_CUSTAS] erro ao consultar/registrar custas no acordo (%s): %s", id_proc, exc)
        return res_vazio


def ultimo_despacho_fala_extincao_acordo_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_despachos: int = 15,
) -> bool:
    """Verifica se algum dos últimos despachos/decisões/sentenças ou atas anteriores fala de extinção/homologação de acordo."""
    return ato_anterior_eh_acordo_ou_extincao_api(
        client,
        id_proc,
        antes_de_id=antes_de_id,
        limite_atos=limite_despachos,
        incluir_ata=True,
    )


def ato_anterior_eh_acordo_ou_extincao_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atos: int = 15,
    incluir_ata: bool = True,
) -> bool:
    """Verifica se algum ato judicial anterior (despacho, decisão, sentença ou ata de audiência)
    homologa acordo ou trata de extinção do feito/acordo após quitação/custas."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    tipos_busca: Tuple[str, ...] = (
        ("ata", "sentenca", "despacho", "decisao")
        if incluir_ata
        else ("sentenca", "despacho", "decisao")
    )
    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=tipos_busca,
        antes_de_id=antes_de_id,
        limite=limite_atos,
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
    termos_homologacao_acordo = (
        "homologado o acordo",
        "homologo o acordo",
        "homologacao do acordo",
        "homologacao de acordo",
        "acordo homologado",
    )
    for tipo_matched, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in termos_extincao) and any(c in txt_norm for c in termos_contexto):
            return True
        if any(t in txt_norm for t in termos_homologacao_acordo):
            return True
        if tipo_matched == "ata" and "conciliacao" in txt_norm and "acordo" in txt_norm and any(
            k in txt_norm for k in ("quitacao", "pagara", "parcela", "homolog")
        ):
            return True
    return False


_TERMOS_DESPACHO_ADMISSAO_ASSISTENTES = (
    "venham a ser nomeados futuramente",
    "admissao dos assistentes tecnicos",
    "admissao dos assistentes",
    "admitidos os assistentes",
    "independentemente de novo despacho",
    "autorizado o comparecimento ao local da pericia",
    "cientes as partes da admissao",
)


def despacho_assistentes_admitidos_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atos: int = 15,
) -> bool:
    """Verifica se despacho/decisão anterior já admitiu os assistentes técnicos (inclusive os que
    venham a ser nomeados futuramente), dispensando novo despacho de Assist."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("despacho", "decisao", "sentenca"),
        antes_de_id=antes_de_id,
        limite=limite_atos,
    )
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in _TERMOS_DESPACHO_ADMISSAO_ASSISTENTES):
            return True
    return False


def ata_anterior_tem_arquivamento_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atas: int = 15,
) -> bool:
    """Verifica se existe Ata de Audiência anterior na timeline em que conste arquivamento."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atas = listar_atos_judiciais_timeline(
        timeline,
        tipos=("ata",),
        antes_de_id=antes_de_id,
        limite=limite_atas,
    )
    termos_arquivamento = (
        "arquivamento",
        "arquive-se",
        "arquivem-se",
        "arquivado",
        "arquivada",
    )
    for _, doc_ata in atas:
        did = doc_id_timeline(doc_ata)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in termos_arquivamento):
            return True
    return False


def ata_anterior_designa_julgamento_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atas: int = 15,
) -> bool:
    """Verifica se existe Ata de Audiência anterior na timeline que designa julgamento / encerra instrução."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atas = listar_atos_judiciais_timeline(
        timeline,
        tipos=("ata",),
        antes_de_id=antes_de_id,
        limite=limite_atas,
    )
    termos_julgamento = (
        "julgamento",
        "conclusos para sentenca",
        "encerrada a instrucao",
        "encerro a instrucao",
        "instrucao processual encerrada",
    )
    for _, doc_ata in atas:
        did = doc_id_timeline(doc_ata)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in termos_julgamento):
            return True
    return False


_TERMOS_DESPACHO_CONTESTAR_CALCULOS = (
    "contestar os calculos",
    "contestar calculos",
    "impugnar os calculos",
    "impugnacao aos calculos",
    "impugnacao de calculos",
    "manifestar-se sobre os calculos",
    "manifestar sobre os calculos",
    "manifestem-se sobre os calculos",
    "manifestacao sobre os calculos",
    "art. 879",
    "art 879",
    "879, § 2",
    "879, paragrafo 2",
    "concordancia ou impugnacao",
    "prazo de 8 dias para impugnacao",
    "prazo de oito dias para impugnacao",
)

_TERMOS_PJDP_PASSIVO = (
    "procuradoria",
    "fazenda publica",
    "municipio",
    "prefeitura",
    "estado de ",
    "uniao",
    "inss",
    "autarquia",
    "fundacao publica",
    "universidade publica",
    "hospital das clinicas",
    "fazenda do estado",
)


def _parte_passiva_eh_pjdp(parte: Dict[str, Any]) -> bool:
    nome = normalizar_basico(parte.get("nome") or parte.get("nomeParte") or "")
    tipo_p = normalizar_basico(parte.get("tipo") or parte.get("tipoPessoa") or "")
    if "direito publico" in tipo_p or "ente publico" in tipo_p:
        return True
    return any(t in nome for t in _TERMOS_PJDP_PASSIVO)


def avaliar_impugnacao_calculos_reclamadas_api(
    client: Any,
    id_proc: str,
    *,
    id_doc_atual: Optional[int] = None,
    autor_atual: str = "",
) -> Dict[str, Any]:
    """Avalia impugnação de cálculos em Liquidação:
    1) Verifica se o despacho/decisão anterior intima para contestar/impugnar cálculos.
    2) Verifica quantas reclamadas com advogado ou PJDP existem e se TODAS já se
       manifestaram após esse despacho (considerando também a petição atual).
    """
    res: Dict[str, Any] = {
        "despacho_intimacao_calculos": False,
        "id_despacho_calculos": None,
        "total_reus_habilitados": 0,
        "reus_manifestados": 0,
        "todas_reclamadas_manifestaram": False,
        "falta_reclamada": False,
    }
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return res

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("despacho", "decisao"),
        antes_de_id=id_doc_atual,
        limite=15,
    )
    id_desp_calc: Optional[int] = None
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in _TERMOS_DESPACHO_CONTESTAR_CALCULOS):
            res["despacho_intimacao_calculos"] = True
            if did.isdigit():
                id_desp_calc = int(did)
                res["id_despacho_calculos"] = id_desp_calc
            break

    if not res["despacho_intimacao_calculos"]:
        return res

    # Lista reclamadas habilitadas (com advogado ou PJDP/procuradoria)
    partes_raw = client.partes(id_proc) if hasattr(client, "partes") else []
    passivos: List[Dict[str, Any]] = []
    if isinstance(partes_raw, dict):
        passivos = list(partes_raw.get("PASSIVO") or partes_raw.get("passivo") or [])
    elif isinstance(partes_raw, list):
        for p in partes_raw:
            if not isinstance(p, dict):
                continue
            pol = _normalizar_polo_parte(p.get("polo") or p.get("tipoPolo") or p.get("poloParte"))
            if pol == "passivo":
                passivos.append(p)

    reus_habilitados: List[Dict[str, Any]] = []
    for idx, p in enumerate(passivos):
        advs_raw = p.get("representantes") or p.get("advogados") or []
        advs_nomes = {
            normalizar_basico(a.get("nome") or a.get("nomeAdvogado") or "")
            for a in (advs_raw if isinstance(advs_raw, list) else [])
            if isinstance(a, dict) and (a.get("nome") or a.get("nomeAdvogado"))
        }
        eh_pjdp = _parte_passiva_eh_pjdp(p)
        if not advs_nomes and not eh_pjdp:
            continue
        reus_habilitados.append(
            {
                "idx": idx,
                "nome": normalizar_basico(p.get("nome") or p.get("nomeParte") or ""),
                "advs": advs_nomes,
                "eh_pjdp": eh_pjdp,
            }
        )

    total = len(reus_habilitados)
    res["total_reus_habilitados"] = total
    if total == 0:
        return res

    reus_manifestados: set[int] = set()

    def _marcar_por_autor(autor_str: str) -> None:
        a_norm = normalizar_basico(autor_str)
        if not a_norm:
            return
        for r in reus_habilitados:
            if a_norm in r["advs"] or any(adv and (adv in a_norm or a_norm in adv) for adv in r["advs"]):
                reus_manifestados.add(r["idx"])
            elif r["eh_pjdp"] and any(t in a_norm for t in ("procurador", "advogado da uniao", "fazenda", "municipio", "estado")):
                reus_manifestados.add(r["idx"])
            elif r["nome"] and r["nome"] in a_norm:
                reus_manifestados.add(r["idx"])

    def _compactar_nome_empresa(s: str) -> str:
        base = re.sub(r"[^a-z0-9\s]", "", normalizar_basico(s))
        base = re.sub(r"\b(?:epp|me)\b", "", base)
        return re.sub(r"\s+", " ", base).strip()

    def _marcar_por_preambulo(texto_pet: str) -> None:
        if not texto_pet:
            return
        tnorm = normalizar_basico(texto_pet[:2200])
        m_corte = re.search(
            r"\b(?:ja\s+qualificad[ao]s?|que\s+lhes?\s+move|movid[ao]\s+por|promovid[ao]\s+por)\b",
            tnorm,
        )
        preambulo = tnorm[: m_corte.start()] if m_corte else tnorm[:1200]
        pre_comp = _compactar_nome_empresa(preambulo)
        if not pre_comp:
            return
        for r in reus_habilitados:
            if r["idx"] in reus_manifestados:
                continue
            alvo_comp = _compactar_nome_empresa(r["nome"])
            if len(alvo_comp) >= 6 and alvo_comp in pre_comp:
                reus_manifestados.add(r["idx"])

    if autor_atual:
        _marcar_por_autor(autor_atual)

    docs_passivos_pos_desp: List[str] = []
    for doc in timeline:
        if not isinstance(doc, dict):
            continue
        did_s = doc_id_timeline(doc)
        if id_desp_calc is not None and did_s.isdigit() and int(did_s) <= id_desp_calc:
            continue
        polo_doc = _normalizar_polo_parte(doc.get("tipoPolo") or doc.get("polo") or "")
        if polo_doc != "passivo":
            continue
        tipo_doc = normalizar_basico(doc.get("tipo") or doc.get("tipoDocumento") or "")
        if any(tipo_doc.startswith(p) for p in ("despacho", "decisao", "sentenca", "certidao", "intimacao", "notificacao", "ata")):
            continue
        autor_doc = str(
            doc.get("nomeUsuario")
            or doc.get("nomeSignatario")
            or doc.get("usuarioCriacao")
            or doc.get("autor")
            or ""
        )
        _marcar_por_autor(autor_doc)
        if did_s:
            docs_passivos_pos_desp.append(did_s)

    # Petição conjunta assinada por advogado cadastrado apenas em uma das empresas do grupo:
    # verifica se as demais reclamadas habilitadas estão expressamente qualificadas como co-peticionantes no preâmbulo.
    if len(reus_manifestados) < total and docs_passivos_pos_desp:
        for did_p in docs_passivos_pos_desp[:5]:
            txt_p = extrair_texto_documento_api(client, id_proc, did_p, apenas_primeira_pagina=True, timeout=20)
            if txt_p:
                _marcar_por_preambulo(txt_p)
            if len(reus_manifestados) >= total:
                break

    # Caso só haja 1 reclamada habilitada e a petição atual já é do polo passivo, ela se manifestou.
    if total == 1 and not reus_manifestados:
        reus_manifestados.add(reus_habilitados[0]["idx"])

    res["reus_manifestados"] = len(reus_manifestados)
    res["todas_reclamadas_manifestaram"] = len(reus_manifestados) >= total
    res["falta_reclamada"] = len(reus_manifestados) < total
    return res


_TERMOS_COMANDO_PAGAMENTO_LIBERACAO = (
    "homologo os calculos",
    "homologacao dos calculos",
    "homologados os calculos",
    "para pagamento",
    "efetuar o pagamento",
    "comprovar o pagamento",
    "citacao para pagamento",
    "cite-se para pagamento",
    "intime-se para pagamento",
    "intimem-se para pagamento",
    "deposito judicial",
    "deposito do valor",
    "valor remanescente",
    "saldo remanescente",
    "diferenca remanescente",
    "complementacao do deposito",
    "complementar o deposito",
    "execucao do saldo",
    "garantir a execucao",
    "garantia da execucao",
    "pague o valor",
    "recolha o valor",
    "quitacao do debito",
    "saldo devedor",
)


def ato_anterior_determina_pagamento_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atos: int = 15,
) -> bool:
    """Verifica se há ato judicial anterior (Sentença, Decisão ou Despacho) determinando pagamento,
    homologação de cálculos ou cobrança de valor remanescente (pré-requisito da regra de Liberação)."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("sentenca", "decisao", "despacho"),
        antes_de_id=antes_de_id,
        limite=limite_atos,
    )
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in _TERMOS_COMANDO_PAGAMENTO_LIBERACAO):
            return True
    return False


_HOMOLOGACAO_CALCULOS_TERMOS = (
    "homologo os calculos",
    "homologacao dos calculos",
    "homologados os calculos",
    "homologacao de calculos",
)


def ato_anterior_homologa_calculos_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    limite_atos: int = 4,
) -> bool:
    """Verifica se há ato judicial anterior homologando cálculos (pré-requisito do suspprov)."""
    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        return False

    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("sentenca", "decisao", "despacho"),
        antes_de_id=antes_de_id,
        limite=limite_atos,
    )
    for _, doc_ato in atos:
        did = doc_id_timeline(doc_ato)
        if not did:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did, timeout=20, usar_ocr=False)
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if any(t in txt_norm for t in _HOMOLOGACAO_CALCULOS_TERMOS):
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


def ultimo_ato_judicial_eh_sentenca_api(
    client: Any,
    id_proc: str,
    *,
    antes_de_id: Optional[int] = None,
    timeline: Optional[Sequence[Dict[str, Any]]] = None,
) -> bool:
    """Retorna True se o ato judicial assinado mais recente (antes de `antes_de_id`, se informado) for Sentença."""
    if not client or not id_proc:
        return False
    tl = timeline if timeline is not None else obter_timeline_documentos(client, id_proc)
    if not tl:
        return False
    atos = listar_atos_judiciais_timeline(
        tl,
        tipos=("despacho", "decisao", "sentenca"),
        antes_de_id=antes_de_id,
        limite=1,
    )
    if not atos:
        return False
    tipo_matched, _ = atos[0]
    return tipo_matched == "sentenca"


def ultimos_despachos_contem_api(
    client: Any,
    id_proc: str,
    termos: Iterable[str],
    *,
    antes_de_id: Optional[int] = None,
    limite: int = 3,
    tipos: Iterable[str] = ("despacho",),
    timeline: Optional[Sequence[Dict[str, Any]]] = None,
) -> bool:
    """Retorna True se algum dos últimos `limite` atos judiciais contiver qualquer um dos termos informados."""
    if not client or not id_proc:
        return False
    termos_norm = tuple(normalizar_basico(t) for t in termos if t)
    if not termos_norm:
        return False
    tl = timeline if timeline is not None else obter_timeline_documentos(client, id_proc)
    if not tl:
        return False
    atos = listar_atos_judiciais_timeline(
        tl,
        tipos=tipos,
        antes_de_id=antes_de_id,
        limite=limite,
    )
    for _, doc in atos:
        did = doc_id_timeline(doc)
        if not did:
            continue
        txt = normalizar_basico(extrair_texto_documento_api(client, id_proc, did, timeout=12, usar_ocr=False) or "")
        if txt and any(t in txt for t in termos_norm):
            return True
    return False


_RE_DESPACHO_PEDE_FICHA_JUCESP = re.compile(
    r"\b(?:"
    r"ficha\s+(?:jucesp|cadastral|simplificada)"
    r"|apresentar\s+(?:a\s+)?ficha"
    r"|juntada\s+d[ae]\s+ficha"
    r"|jucesp.{0,80}(?:simplificada|cadastral|idpj)"
    r"|readequar\s+o\s+(?:seu\s+)?idpj"
    r")\b"
)


def despacho_anterior_pede_ficha_jucesp_api(
    client: Any,
    id_proc: str,
    *,
    max_atos: int = 15,
    timeline: Optional[list[dict]] = None,
) -> bool:
    """Retorna True se algum dos últimos `max_atos` despachos/decisões da timeline
    determinou a apresentação/juntada de ficha JUCESP/cadastral simplificada ou readequação do IDPJ."""
    if not client or not id_proc:
        return False
    tl = timeline if timeline is not None else obter_timeline_documentos(client, id_proc)
    if not tl:
        return False

    candidatos: list[dict] = []
    for doc in tl:
        if not isinstance(doc, dict):
            continue
        tipo_norm = normalizar_basico(str(doc.get("tipo") or doc.get("tipoDocumento") or ""))
        if not any(k in tipo_norm for k in ("despacho", "decisao")):
            continue
        id_doc = str(doc.get("id") or doc.get("idDocumento") or "").strip()
        if not id_doc:
            continue
        candidatos.append(doc)
        if len(candidatos) >= max(1, int(max_atos)):
            break

    for doc in candidatos:
        id_doc = str(doc.get("id") or doc.get("idDocumento") or "").strip()
        txt = extrair_texto_documento_api(client, id_proc, id_doc, timeout=12) or ""
        if not txt:
            continue
        txt_norm = normalizar_basico(txt)
        if _RE_DESPACHO_PEDE_FICHA_JUCESP.search(txt_norm):
            return True
    return False


_RE_ADMISSIBILIDADE_RO_REF = re.compile(
    r"\b(?:recursos?\s+ordinarios?|recursos?\s+interpostos?|recurso\s+adesivo|apelo|recurso\s+d[oa]s?\s+(?:reclamante|reclamad[ao]s?|autor|re[us]?))\b"
)
_RE_ADMISSIBILIDADE_RO_ACAO = re.compile(
    r"\b(?:"
    r"processo\s+os?\s+recursos?|prossiga-?se\s+os?\s+recursos?"
    r"|recebo\s+os?\s+recursos?|recebidos?\s+os?\s+recursos?"
    r"|admito\s+os?\s+recursos?|defiro\s+o\s+processamento"
    r"|preenchidos\s+os\s+pressupostos"
    r"|intime(?:m)?-?se[^.;\n]{0,100}contrarrazoes"
    r"|contrarrazoes\s+no\s+prazo\s+legal|prazo\s+legal\s+para\s+contrarrazoes"
    r"|para\s+(?:apresentacao\s+de\s+|apresentarem\s+|oferecerem\s+|oferecimento\s+de\s+)?contrarrazoes"
    r"|subam\s+os\s+autos|remetam-?se\s+os\s+autos\s+ao\s+e\.?\s*trt"
    r")\b"
)
_RE_RO_ADM_AMBAS = re.compile(
    r"\b(?:"
    r"recursos?\s+(?:ordinarios?\s+)?(?:interpostos?\s+)?pelas\s+partes"
    r"|ambas\s+as\s+partes"
    r"|contrarrazoes\s+reciprocas"
    r"|intimem-?se\s+as\s+partes\s+para\s+(?:apresentacao\s+de\s+|apresentarem\s+|apresentar\s+|oferecerem\s+)?contrarrazoes"
    r"|partes\s+para\s+contrarrazoes"
    r"|recursos?\s+(?:ordinarios?\s+)?(?:interpostos?\s+)?pel[oa]\s+(?:reclamante|autor|autora)\s+e\s+pel[ao]s?\s+(?:reclamad[ao]s?|re[us]?)"
    r"|recursos?\s+(?:ordinarios?\s+)?(?:interpostos?\s+)?pel[ao]s?\s+(?:reclamad[ao]s?|re[us]?)\s+e\s+pel[oa]\s+(?:reclamante|autor|autora)"
    r"|recursos?\s+(?:ordinarios?\s+)?d[oa]\s+(?:reclamante|autor|autora)\s+e\s+d[ao]s?\s+(?:reclamad[ao]s?|re[us]?)"
    r"|recursos?\s+(?:ordinarios?\s+)?d[ao]s?\s+(?:reclamad[ao]s?|re[us]?)\s+e\s+d[oa]\s+(?:reclamante|autor|autora)"
    r"|recurso\s+ordinario[^.;\n]{0,60}recurso\s+adesivo"
    r")\b"
)
_RE_RO_ADM_RCTE = re.compile(
    r"\b(?:"
    r"recurso\s+(?:ordinario\s+)?(?:interposto\s+)?pel[oa]\s+(?:parte\s+)?(?:reclamante|autor|autora)\b"
    r"|recurso\s+(?:ordinario\s+)?d[oa]\s+(?:parte\s+)?(?:reclamante|autor|autora)\b"
    r"|intime(?:m)?-?se\s+(?:a|as|o|os)\s+(?:parte\s+)?(?:reclamad[ao]s?|reus?|res|re|demandad[ao]s?)\b[^.;\n]{0,90}contrarrazoes"
    r"|contrarrazoes\s+pel[ao]s?\s+(?:reclamad[ao]s?|reus?|res|re)\b"
    r")"
)
_RE_RO_ADM_RCDA = re.compile(
    r"\b(?:"
    r"recurso\s+(?:ordinario\s+)?(?:interposto\s+)?pel[ao]s?\s+(?:parte\s+)?(?:reclamad[ao]s?|reus?|res|re|demandad[ao]s?)\b"
    r"|recurso\s+(?:ordinario\s+)?d[ao]s?\s+(?:parte\s+)?(?:reclamad[ao]s?|reus?|res|re)\b"
    r"|intime-?se\s+(?:o|a)\s+(?:parte\s+)?(?:reclamante|autor|autora)\b[^.;\n]{0,90}contrarrazoes"
    r"|contrarrazoes\s+pel[oa]\s+(?:reclamante|autor|autora)\b"
    r")"
)
_RE_DOC_CONTRARRAZOES_TL = re.compile(r"contra(?:r|[-\s])razoes")


def classificar_decisao_admissibilidade_ro(texto: str) -> Optional[str]:
    """Classifica uma decisão de admissibilidade de RO como 'rcte', 'rcda', 'ambas', 'indeterminado' ou None."""
    if not texto:
        return None
    norm = normalizar_basico(texto)
    if not (_RE_ADMISSIBILIDADE_RO_REF.search(norm) and _RE_ADMISSIBILIDADE_RO_ACAO.search(norm)):
        return None
    if _RE_RO_ADM_AMBAS.search(norm):
        return "ambas"
    tem_rcte = bool(_RE_RO_ADM_RCTE.search(norm))
    tem_rcda = bool(_RE_RO_ADM_RCDA.search(norm))
    if tem_rcte and tem_rcda:
        return "ambas"
    if tem_rcte:
        return "rcte"
    if tem_rcda:
        return "rcda"
    return "indeterminado"


def avaliar_contrarrazoes_ro_api(
    client: Any,
    id_proc: str,
    *,
    id_doc_atual: Optional[int] = None,
    polo_atual: str = "",
    autor_atual: str = "",
    max_atos: int = 8,
) -> Dict[str, Any]:
    """Avalia contrarrazões na fase de Conhecimento via API:
    1) Exige pelo menos uma Sentença na timeline;
    2) Localiza a decisão/despacho anterior de admissibilidade de RO ('rcte' | 'rcda' | 'ambas');
    3) Verifica se todas as partes obrigadas (reclamante e/ou todas as reclamadas com adv + PJDP)
       já apresentaram contrarrazões após a decisão de admissibilidade.
    Retorna dict com `acao`: 'remeter_2_grau' | 'apagar' | 'ignorar'.
    """
    res: Dict[str, Any] = {
        "tem_sentenca": False,
        "id_decisao_adm": None,
        "tipo_ro": None,
        "tem_cr_rcte": False,
        "total_reus_habilitados": 0,
        "reus_com_cr": 0,
        "todas_rcdas_cr": False,
        "acao": "ignorar",
        "motivo": "",
    }
    if not client or not id_proc:
        res["motivo"] = "sem_client"
        return res

    tl = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=False) or []
    docs = [d for d in tl if isinstance(d, dict)]

    # 1) Exige pelo menos uma sentença na timeline
    id_sentenca_mais_recente: Optional[int] = None
    for d in docs:
        tipo_d = normalizar_basico(str(d.get("tipo") or d.get("tipoDocumento") or ""))
        if "sentenca" in tipo_d:
            res["tem_sentenca"] = True
            did_s = doc_id_timeline(d)
            if did_s.isdigit():
                val = int(did_s)
                if id_sentenca_mais_recente is None or val > id_sentenca_mais_recente:
                    id_sentenca_mais_recente = val
    if not res["tem_sentenca"]:
        res["motivo"] = "sem_sentenca"
        return res

    # 2) Procura decisão/despacho anterior até achar a decisão de admissibilidade do recurso
    atos = listar_atos_judiciais_timeline(
        docs,
        tipos=("decisao", "despacho"),
        antes_de_id=id_doc_atual,
        limite=max_atos,
    )
    id_dec_adm: Optional[int] = None
    tipo_ro: Optional[str] = None
    for _, ato in atos:
        did_s = doc_id_timeline(ato)
        if not did_s.isdigit():
            continue
        did_int = int(did_s)
        if id_sentenca_mais_recente is not None and did_int < id_sentenca_mais_recente:
            break
        txt = extrair_texto_documento_api(client, id_proc, did_s, timeout=12) or ""
        cls = classificar_decisao_admissibilidade_ro(txt)
        if cls is not None:
            id_dec_adm = did_int
            tipo_ro = cls
            break

    if id_dec_adm is None:
        res["motivo"] = "sem_decisao_admissibilidade"
        return res

    # Fallback se a decisão de admissibilidade for genérica: infere pelos ROs entre a sentença e a decisão
    if tipo_ro == "indeterminado":
        ro_ativo = False
        ro_passivo = False
        for d in docs:
            did_s = doc_id_timeline(d)
            if not did_s.isdigit():
                continue
            did_int = int(did_s)
            if did_int >= id_dec_adm:
                continue
            if id_sentenca_mais_recente is not None and did_int < id_sentenca_mais_recente:
                continue
            t_norm = normalizar_basico(f"{d.get('tipo') or d.get('tipoDocumento') or ''} {d.get('titulo') or ''}")
            if "recurso ordinario" in t_norm and not _RE_DOC_CONTRARRAZOES_TL.search(t_norm):
                p_doc = _normalizar_polo_parte(d.get("tipoPolo") or d.get("polo") or "")
                if p_doc == "ativo":
                    ro_ativo = True
                elif p_doc == "passivo":
                    ro_passivo = True
        if ro_ativo and ro_passivo:
            tipo_ro = "ambas"
        elif ro_ativo:
            tipo_ro = "rcte"
        elif ro_passivo:
            tipo_ro = "rcda"
        else:
            res["id_decisao_adm"] = id_dec_adm
            res["motivo"] = "admissibilidade_polo_indeterminado"
            return res

    res["id_decisao_adm"] = id_dec_adm
    res["tipo_ro"] = tipo_ro

    # 3) Mapeia reclamadas habilitadas (com advogado OU PJDP)
    partes_raw = client.partes(id_proc)
    passivos: List[Dict[str, Any]] = []
    if isinstance(partes_raw, dict):
        passivos = [p for p in (partes_raw.get("PASSIVO") or partes_raw.get("passivo") or []) if isinstance(p, dict)]
    elif isinstance(partes_raw, list):
        passivos = [
            p for p in partes_raw
            if isinstance(p, dict) and _normalizar_polo_parte(p.get("polo") or p.get("tipoPolo") or "") == "passivo"
        ]

    reus_habilitados: List[Dict[str, Any]] = []
    for idx_r, p in enumerate(passivos):
        advs = p.get("representantes") or p.get("advogados") or []
        advs_nomes: List[str] = []
        if isinstance(advs, list):
            for adv in advs:
                if isinstance(adv, dict):
                    nm = normalizar_basico(adv.get("nome") or adv.get("nomeAdvogado") or "")
                    if nm:
                        advs_nomes.append(nm)
        eh_pjdp = _parte_passiva_eh_pjdp(p)
        if advs_nomes or eh_pjdp:
            reus_habilitados.append({
                "idx": idx_r,
                "nome": normalizar_basico(p.get("nome") or p.get("nomeParte") or ""),
                "advs": advs_nomes,
                "eh_pjdp": eh_pjdp,
            })

    total_reus = len(reus_habilitados)
    res["total_reus_habilitados"] = total_reus

    reus_com_cr: set = set()
    tem_cr_rcte = False
    tem_cr_passivo_doc = False

    def _marcar_reu_por_autor(autor_str: str) -> None:
        a_norm = normalizar_basico(autor_str)
        if not a_norm:
            return
        for r in reus_habilitados:
            if any(a_norm == adv or (len(adv) >= 6 and (adv in a_norm or a_norm in adv)) for adv in r["advs"]):
                reus_com_cr.add(r["idx"])
                continue
            if r["eh_pjdp"] and any(k in a_norm for k in ("procurador", "advogado da uniao", "fazenda", "municipio", "estado")):
                reus_com_cr.add(r["idx"])
                continue
            if r["nome"] and len(r["nome"]) >= 5 and r["nome"] in a_norm:
                reus_com_cr.add(r["idx"])

    polo_norm_atual = _normalizar_polo_parte(polo_atual)
    if polo_norm_atual == "ativo":
        tem_cr_rcte = True
    elif polo_norm_atual == "passivo":
        tem_cr_passivo_doc = True
        _marcar_reu_por_autor(autor_atual)

    for d in docs:
        did_s = doc_id_timeline(d)
        if did_s.isdigit() and int(did_s) <= id_dec_adm:
            continue
        tipo_doc = normalizar_basico(str(d.get("tipo") or d.get("tipoDocumento") or ""))
        if any(tipo_doc.startswith(p) for p in ("despacho", "decisao", "sentenca", "certidao", "intimacao", "notificacao", "ata")):
            continue
        rotulo_doc = normalizar_basico(f"{tipo_doc} {d.get('titulo') or ''} {d.get('descricao') or ''}")
        eh_cr_doc = bool(_RE_DOC_CONTRARRAZOES_TL.search(rotulo_doc)) or (
            id_doc_atual is not None and did_s.isdigit() and int(did_s) == int(id_doc_atual)
        )
        if not eh_cr_doc:
            continue
        polo_doc = _normalizar_polo_parte(d.get("tipoPolo") or d.get("polo") or "")
        if polo_doc == "ativo":
            tem_cr_rcte = True
        elif polo_doc == "passivo":
            tem_cr_passivo_doc = True
            autor_doc = str(
                d.get("nomeUsuario")
                or d.get("nomeSignatario")
                or d.get("usuarioCriacao")
                or d.get("autor")
                or ""
            )
            _marcar_reu_por_autor(autor_doc)

    if total_reus == 1 and tem_cr_passivo_doc and not reus_com_cr:
        reus_com_cr.add(reus_habilitados[0]["idx"])

    todas_rcdas_cr = total_reus > 0 and len(reus_com_cr) >= total_reus
    res["tem_cr_rcte"] = tem_cr_rcte
    res["reus_com_cr"] = len(reus_com_cr)
    res["todas_rcdas_cr"] = todas_rcdas_cr

    if tipo_ro == "rcte":
        pronto = todas_rcdas_cr
    elif tipo_ro == "rcda":
        pronto = tem_cr_rcte
    else:  # ambas
        pronto = tem_cr_rcte and todas_rcdas_cr

    res["acao"] = "remeter_2_grau" if pronto else "apagar"
    res["motivo"] = (
        f"ro={tipo_ro} cr_rcte={tem_cr_rcte} rcdas={len(reus_com_cr)}/{total_reus}"
    )
    return res


def preparar_remessa_segundo_grau_api(
    client: Any,
    id_proc: str,
    driver: Any = None,
) -> Dict[str, Any]:
    """Port da ferramenta 'Remessa 2º Grau' para Python (100% API-first):
    1) Cancela audiências marcadas/designadas via PATCH /pautasaudiencias/audiencias/cancelamento;
    2) Fecha expedientes em aberto via PATCH /processos/id/{id}/expedientes/fechamentos;
    3) Movimenta o processo para 'Remeter ao 2o Grau' via API.
    """
    resultado: Dict[str, Any] = {
        "ok": False,
        "audiencias_canceladas": 0,
        "expedientes_fechados": 0,
        "movimentado": False,
        "erro": "",
    }
    if not client or not id_proc:
        resultado["erro"] = "sem_client"
        return resultado

    host = str(getattr(client, "trt_host", "") or "").strip()
    if host and not host.startswith("http"):
        host = f"https://{host}"
    base = host.rstrip("/")

    # 1) Cancelar audiências marcadas
    try:
        auds = client.audiencias_processo(id_proc) or []
    except Exception:
        auds = []
    if not auds and base and hasattr(client, "sess"):
        try:
            r_aud = client.sess.get(
                f"{base}/pje-comum-api/api/pautasaudiencias/audiencias",
                params={"idProcesso": id_proc},
                headers=client._headers(),
                timeout=15,
            )
            if r_aud.ok:
                d_aud = r_aud.json()
                auds = d_aud if isinstance(d_aud, list) else (d_aud.get("resultado") or d_aud.get("content") or [])
        except Exception:
            auds = []

    ids_aud: List[int] = []
    for a in auds:
        if not isinstance(a, dict):
            continue
        aid = a.get("id") or a.get("idAudiencia")
        if not aid or not str(aid).isdigit():
            continue
        st_raw = a.get("statusAudiencia")
        if isinstance(st_raw, dict):
            st_txt = str(st_raw.get("descricao") or st_raw.get("codigo") or "")
        else:
            st_txt = str(a.get("status") or a.get("situacao") or a.get("descricaoStatus") or st_raw or "")
        st_norm = normalizar_basico(st_txt)
        if any(k in st_norm for k in ("cancelad", "realizad", "convertid", "redistribu", "prejudicad")):
            continue
        aid_int = int(aid)
        if aid_int not in ids_aud:
            ids_aud.append(aid_int)

    if ids_aud and base and hasattr(client, "sess"):
        try:
            hdrs = dict(client._headers())
            hdrs["Content-Type"] = "application/json"
            r_canc = client.sess.patch(
                f"{base}/pje-comum-api/api/pautasaudiencias/audiencias/cancelamento",
                json=ids_aud,
                headers=hdrs,
                timeout=20,
            )
            if r_canc.ok:
                resultado["audiencias_canceladas"] = len(ids_aud)
        except Exception as e:
            logger.warning("[REMESSA_2G] Falha ao cancelar audiências proc=%s: %s", id_proc, e)

    # 2) Fechar expedientes em aberto
    try:
        exps = client.expedientes_processo(id_proc) or []
    except Exception:
        exps = []
    ids_exp: List[int] = []
    for e in exps:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        if e.get("fechado") or e.get("dataFechamento") or str(e.get("situacao") or "").upper() == "FECHADO":
            continue
        if str(e["id"]).isdigit():
            ids_exp.append(int(e["id"]))

    if ids_exp:
        try:
            if driver is not None:
                from atos.api_fluxos import fechar_expedientes_api
                r_fech = fechar_expedientes_api(driver, ids_exp, id_processo=str(id_proc))
                if r_fech.get("ok"):
                    resultado["expedientes_fechados"] = len(ids_exp)
            elif base and hasattr(client, "sess"):
                hdrs = dict(client._headers())
                hdrs["Content-Type"] = "application/json"
                hdrs["X-Grau-Instancia"] = "1"
                r_fech = client.sess.patch(
                    f"{base}/pje-comum-api/api/processos/id/{id_proc}/expedientes/fechamentos",
                    json=ids_exp,
                    headers=hdrs,
                    timeout=20,
                )
                if r_fech.ok:
                    resultado["expedientes_fechados"] = len(ids_exp)
        except Exception as e:
            logger.warning("[REMESSA_2G] Falha ao fechar expedientes proc=%s: %s", id_proc, e)

    # 3) Movimentar para 'Remeter ao 2o Grau' via API
    try:
        if driver is not None:
            from atos.judicial_api import transitar_tarefa_api
            res_t = transitar_tarefa_api(driver, "Remeter ao 2o Grau", abrir_url=False)
            if res_t:
                resultado["movimentado"] = True
                resultado["ok"] = True
                return resultado
        tarefas = client.tarefas_processo(id_proc) if hasattr(client, "tarefas_processo") else []
        t_atual = tarefas[0] if isinstance(tarefas, list) and tarefas else (tarefas if isinstance(tarefas, dict) else {})
        id_t = int(t_atual.get("idTarefa") or 0)
        nome_t = normalizar_basico(str(t_atual.get("nomeTarefa") or ""))
        if "remeter ao 2" in nome_t or id_t == 199:
            resultado["movimentado"] = False
            resultado["ok"] = True
            return resultado
        if id_t > 0 and hasattr(client, "transitar_tarefa_processo"):
            client.transitar_tarefa_processo(id_proc, id_t, "Remeter ao 2o Grau")
            resultado["movimentado"] = True
            resultado["ok"] = True
    except Exception as e:
        resultado["erro"] = str(e)
        logger.warning("[REMESSA_2G] Falha ao transitar para Remeter ao 2o Grau proc=%s: %s", id_proc, e)

    return resultado


_RE_DESPACHO_CIENCIA_LAUDO = re.compile(
    r"\bintimem-?se\s+as\s+partes\s+para\s+(?:tomar\s+)?ciencia\s+d[eo]\s+laudo\b"
    r"|\bintimacao\s+das\s+partes\s+para\s+(?:tomar\s+)?ciencia\s+d[eo]\s+laudo\b"
    r"|\bciencia\s+d[eo]\s+laudo\s+(?:tecnico|pericial)\b"
)
_RE_MANIFESTACAO_LAUDO = re.compile(
    r"\b(?:manifesta\w*|impugna\w*|concord\w*|ciencia|discord\w*)\b"
)
_RE_TIPOS_INTERNOS_LAUDO = (
    "despacho", "decisao", "sentenca", "certidao", "intimacao", "notificacao", "ata",
    "apresentacao de laudo", "apresentacao de esclarecimentos", "indicacao de data",
)


def _doc_parece_manifestacao_laudo(tipo: Any, titulo: Any, texto: Any) -> bool:
    tipo_n = normalizar_basico(tipo)
    rotulo = normalizar_basico(f"{tipo or ''} {titulo or ''}")
    if any(tipo_n.startswith(p) for p in _RE_TIPOS_INTERNOS_LAUDO):
        return False
    if any(
        x in rotulo
        for x in (
            "quesitos", "parecer do assistente", "replica", "razoes finais",
            "recurso", "agravo", "embargos", "contestacao",
        )
    ):
        return False
    texto_n = normalizar_basico(texto)
    if "laudo" not in rotulo and "laudo" not in texto_n:
        return False
    if any(
        x in rotulo
        for x in ("manifestacao", "impugnacao", "concordancia", "ciencia", "discordancia", "peticao")
    ):
        return True
    return bool(_RE_MANIFESTACAO_LAUDO.search(texto_n) and "laudo" in texto_n)


def _parte_habilitada_laudo(parte: Dict[str, Any]) -> bool:
    if not isinstance(parte, dict):
        return False
    if _nomes_advogados_da_parte(parte) or parte.get("procuradoria"):
        return True
    return _parte_passiva_eh_pjdp(parte)


def _listar_partes_por_polo(client: Any, id_proc: str) -> Dict[str, List[Dict[str, Any]]]:
    resultado: Dict[str, List[Dict[str, Any]]] = {"ativo": [], "passivo": []}
    try:
        partes_raw = client.partes(id_proc) if hasattr(client, "partes") else []
    except Exception:
        partes_raw = []
    if isinstance(partes_raw, dict):
        resultado["ativo"] = [
            p for p in (partes_raw.get("ATIVO") or partes_raw.get("ativo") or []) if isinstance(p, dict)
        ]
        resultado["passivo"] = [
            p for p in (partes_raw.get("PASSIVO") or partes_raw.get("passivo") or []) if isinstance(p, dict)
        ]
    elif isinstance(partes_raw, list):
        for p in partes_raw:
            if not isinstance(p, dict):
                continue
            polo = _normalizar_polo_parte(p.get("polo") or p.get("tipoPolo") or p.get("poloParte"))
            if polo in resultado:
                resultado[polo].append(p)
    return resultado


def _autor_do_documento_timeline(doc: Dict[str, Any]) -> str:
    for chave in (
        "signatario", "criador", "nomePessoaJuntada", "nomeSignatario", "nomeUsuario",
        "nomeResponsavel", "usuarioCriacao", "autor",
    ):
        valor = doc.get(chave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return ""


def avaliar_manifestacoes_laudo_api(
    client: Any,
    id_proc: str,
    *,
    id_doc_atual: Optional[int] = None,
    polo_atual: str = "",
    autor_atual: str = "",
) -> Dict[str, Any]:
    """Avalia se há contexto de laudo e se todas as partes com adv/PJDP já se manifestaram."""
    res: Dict[str, Any] = {
        "contexto_ok": False,
        "tem_audiencia_designada": False,
        "tem_laudo_pericial": False,
        "id_despacho_laudo": None,
        "total_partes_habilitadas": 0,
        "partes_manifestadas": 0,
        "todas_manifestaram": False,
        "id_pericia": None,
        "nome_perito": "",
        "situacao_pericia": "",
        "ja_solicitado": False,
        "pericia_encerrada": False,
        "motivo": "",
    }
    if not client or not id_proc:
        res["motivo"] = "sem_client_ou_processo"
        return res

    timeline = obter_timeline_documentos(client, id_proc, com_movimentos=False)
    if not timeline:
        res["motivo"] = "sem_timeline"
        return res

    id_laudo: Optional[int] = None
    for doc in timeline:
        if "apresentacao de laudo pericial" not in doc_rotulo_timeline(doc):
            continue
        did_s = doc_id_timeline(doc)
        if did_s.isdigit():
            id_laudo = max(id_laudo or 0, int(did_s))
    res["tem_laudo_pericial"] = id_laudo is not None

    try:
        auds = obter_audiencias_designadas_api(client, id_proc)
    except Exception:
        auds = []
    res["tem_audiencia_designada"] = bool(auds)

    limite_id = id_doc_atual if isinstance(id_doc_atual, int) and id_doc_atual > 0 else None
    atos = listar_atos_judiciais_timeline(
        timeline,
        tipos=("despacho", "decisao"),
        antes_de_id=limite_id,
        limite=3,
    )
    id_desp: Optional[int] = None
    for _, doc in atos:
        did_s = doc_id_timeline(doc)
        if not did_s:
            continue
        txt = extrair_texto_documento_api(client, id_proc, did_s, timeout=20, usar_ocr=False) or ""
        if _RE_DESPACHO_CIENCIA_LAUDO.search(normalizar_basico(txt)):
            if did_s.isdigit():
                id_desp = int(did_s)
            break
    res["id_despacho_laudo"] = id_desp
    res["contexto_ok"] = bool(
        res["tem_audiencia_designada"] and res["tem_laudo_pericial"] and id_desp
    )
    if not res["contexto_ok"]:
        res["motivo"] = "sem_contexto_laudo"
        return res

    # Perícia vinculada ao laudo mais recente
    try:
        pericias = client.pericias(id_proc) or []
    except Exception:
        pericias = []
    candidatas: List[Dict[str, Any]] = []
    for p in pericias:
        if not isinstance(p, dict):
            continue
        id_doc_laudo_p = str(p.get("idDocumentoLaudo") or "").strip()
        if id_laudo is not None and id_doc_laudo_p and id_doc_laudo_p != str(id_laudo):
            continue
        if not (p.get("laudoJuntado") or id_doc_laudo_p):
            continue
        candidatas.append(p)

    if len(candidatas) == 1:
        p = candidatas[0]
        situacao_obj = p.get("situacao")
        situacao_txt = (
            str(situacao_obj.get("descricao") or situacao_obj.get("codigo") or "")
            if isinstance(situacao_obj, dict)
            else str(situacao_obj or "")
        )
        situacao_completa = normalizar_basico(f"{situacao_txt} {p.get('situacaoPericia') or ''}")
        res["id_pericia"] = p.get("id")
        res["nome_perito"] = str(p.get("nomePerito") or "")
        res["situacao_pericia"] = situacao_completa
        res["ja_solicitado"] = (
            "aguardando esclarecimentos" in situacao_completa
            or "aguardando_esclarecimentos" in situacao_completa
        )
        res["pericia_encerrada"] = any(
            x in situacao_completa
            for x in ("finalizada", "cancelada", "recusada", "substituida", "excluida")
        )

    # Partes habilitadas (advogado, procuradoria ou PJDP)
    partes = _listar_partes_por_polo(client, id_proc)
    habilitadas: List[Dict[str, Any]] = []
    for polo in ("ativo", "passivo"):
        for p in partes[polo]:
            if not _parte_habilitada_laudo(p):
                continue
            advs = {
                normalizar_basico(nome)
                for nome in _nomes_advogados_da_parte(p)
                if normalizar_basico(nome)
            }
            habilitadas.append(
                {
                    "polo": polo,
                    "nome": normalizar_basico(p.get("nome") or p.get("nomeParte") or ""),
                    "advs": advs,
                    "pjdp": _parte_passiva_eh_pjdp(p),
                }
            )
    res["total_partes_habilitadas"] = len(habilitadas)
    if not habilitadas:
        res["motivo"] = "sem_partes_habilitadas"
        return res

    manifestadas: set[int] = set()
    docs_com_texto: List[tuple[str, Dict[str, Any]]] = []
    for doc in timeline:
        did_s = doc_id_timeline(doc)
        if not did_s.isdigit():
            continue
        did_int = int(did_s)
        if id_desp is not None and did_int <= id_desp:
            continue
        if limite_id is not None and did_int > limite_id:
            continue
        polo_doc = _normalizar_polo_parte(doc.get("tipoPolo") or doc.get("polo") or "")
        if polo_doc not in ("ativo", "passivo"):
            continue
        tipo_doc = normalizar_basico(doc.get("tipo") or doc.get("tipoDocumento") or "")
        if any(tipo_doc.startswith(p) for p in _RE_TIPOS_INTERNOS_LAUDO):
            continue
        docs_com_texto.append((did_s, doc))

    for did_s, doc in docs_com_texto:
        polo_doc = _normalizar_polo_parte(doc.get("tipoPolo") or doc.get("polo") or "")
        texto_doc = extrair_texto_documento_api(client, id_proc, did_s, timeout=20, usar_ocr=False) or ""
        if not _doc_parece_manifestacao_laudo(
            doc.get("tipo") or doc.get("tipoDocumento"),
            doc.get("titulo") or doc.get("descricao"),
            texto_doc,
        ):
            continue
        candidatas_polo = [i for i, h in enumerate(habilitadas) if h["polo"] == polo_doc]
        if not candidatas_polo:
            continue
        if len(candidatas_polo) == 1:
            manifestadas.add(candidatas_polo[0])
            continue
        autor_norm = normalizar_basico(_autor_do_documento_timeline(doc))
        if not autor_norm and id_doc_atual and did_s.isdigit() and int(did_s) == id_doc_atual and autor_atual:
            autor_norm = normalizar_basico(autor_atual)
        if not autor_norm:
            try:
                det = client.documento_por_id(id_proc, did_s) or {}
                autor_norm = normalizar_basico(
                    det.get("signatario") or det.get("criador") or det.get("nomePessoaJuntada") or ""
                )
            except Exception:
                autor_norm = ""
        if not autor_norm:
            continue
        for idx in candidatas_polo:
            h = habilitadas[idx]
            if any(adv and (adv in autor_norm or autor_norm in adv) for adv in h["advs"]):
                manifestadas.add(idx)
            elif h["pjdp"] and any(
                t in autor_norm for t in ("procurador", "advogado da uniao", "fazenda", "municipio", "estado")
            ):
                manifestadas.add(idx)
            elif h["nome"] and h["nome"] in autor_norm:
                manifestadas.add(idx)

    res["partes_manifestadas"] = len(manifestadas)
    res["todas_manifestaram"] = len(manifestadas) >= len(habilitadas)
    if not res["todas_manifestaram"]:
        res["motivo"] = "faltam_manifestacoes"
    return res


def _assinar_documento_certificado_tribunal_api(
    client: Any,
    id_proc: str,
    id_doc: int,
    *,
    nome_recurso: str = "page:processo-pericias",
) -> Dict[str, Any]:
    return client.request_gateway(
        "POST",
        "/pje-comum-api/api/assinaturas2/certificadotribunal",
        params={"modoExecucao": "SEQUENCIAL", "esperarAssinaturas": "true"},
        json_data={
            "processos": [
                {
                    "idProcesso": int(id_proc),
                    "documentosPrincipais": [
                        {
                            "idProcesso": int(id_proc),
                            "idProcessoDocumento": int(id_doc),
                            "anexos": [],
                            "associados": [],
                        }
                    ],
                    "nomeRecurso": nome_recurso,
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


def solicitar_esclarecimentos_perito_api(
    client: Any,
    id_proc: str,
    id_pericia: Any,
    nome_perito: str,
    *,
    prazo_dias: int = 5,
) -> Dict[str, Any]:
    """Cria a intimação 'Solicitar Esclarecimentos', assina via OTP e atualiza a perícia."""
    pid = str(id_proc or "").strip()
    if not client or not pid or not id_pericia:
        return {"ok": False, "motivo": "dados_invalidos"}

    try:
        r_param = client.request_gateway(
            "GET", f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/S/parametros"
        )
        param_data = r_param.get("data") if isinstance(r_param.get("data"), dict) else {}
        estruturas = param_data.get("estruturasDocumento") or []
        estrutura_id = next(
            (e.get("id") for e in estruturas if isinstance(e, dict) and e.get("padraoFuncionalidade")),
            estruturas[0].get("id") if estruturas and isinstance(estruturas[0], dict) else None,
        )
        tipos = param_data.get("tiposDocumentoProcessoRecurso") or []
        tipo_obj = (tipos[0].get("tipo") if tipos and isinstance(tipos[0], dict) else {}) or {}
        id_tipo = tipo_obj.get("id") or 60
        nome_tipo = str(tipo_obj.get("nomeTipoProcessoDocumento") or "Intimação")
        if not estrutura_id:
            return {"ok": False, "motivo": "sem_estrutura_minuta_s"}

        payload_template = [
            {"chave": "prazoEntregaDias", "valor": str(prazo_dias)},
            {"chave": "nomePerito", "valor": str(nome_perito or "")},
            {"chave": "idEstruturaDocumento", "valor": str(estrutura_id)},
        ]
        r_tmpl = client.request_gateway(
            "POST",
            f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/S/template",
            json_data=payload_template,
            headers={"Content-Type": "application/json"},
            timeout=20,
        )
        tmpl = r_tmpl.get("data") if isinstance(r_tmpl.get("data"), dict) else {}
        if not r_tmpl.get("ok") or not tmpl:
            return {"ok": False, "motivo": "falha_template", "erro": r_tmpl.get("error")}

        meta_payload = {
            "estruturaDocumento": {"id": 0, "titulo": "", "padraoFuncionalidade": True},
            "numComentariosNaoLidos": 0,
            "tipoArquivo": "HTML",
            "tipo": nome_tipo,
            "anexos": [],
            "idTipo": int(id_tipo),
            "titulo": nome_tipo,
        }
        r_meta = client.request_gateway(
            "POST",
            f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/S/metadados",
            json_data=meta_payload,
            headers={"Content-Type": "application/json"},
            timeout=20,
        )
        meta = r_meta.get("data") if isinstance(r_meta.get("data"), dict) else {}
        id_doc = int(meta.get("id") or 0)
        if not r_meta.get("ok") or not id_doc:
            return {"ok": False, "motivo": "falha_metadados", "erro": r_meta.get("error")}

        topicos = tmpl.get("topicos") or []
        put_payload: Dict[str, Any] = {
            "topicos": topicos,
            "minutaTipoFuncionalidade": tmpl.get("minutaTipoFuncionalidade")
            if tmpl.get("minutaTipoFuncionalidade") is not None
            else "\u0000",
            "id": id_doc,
        }
        versao = tmpl.get("version") or meta.get("version")
        if versao is not None:
            put_payload["version"] = versao
        md5 = tmpl.get("md5") or meta.get("md5")
        if md5:
            put_payload["md5"] = md5
        r_put = client.request_gateway(
            "PUT",
            f"/pje-comum-api/api/processos/id/{pid}/documentos/minuta/{id_doc}",
            json_data=put_payload,
            headers={"Content-Type": "application/json"},
            timeout=20,
        )
        if not r_put.get("ok"):
            return {"ok": False, "motivo": "falha_salvar_minuta", "id_documento": id_doc, "erro": r_put.get("error")}

        r_sign = _assinar_documento_certificado_tribunal_api(client, pid, id_doc)
        data_sign = r_sign.get("data") if isinstance(r_sign.get("data"), dict) else {}
        erros_proc = [
            str(p.get("mensagemDeErro") or "").strip()
            for p in (data_sign.get("processos") or [])
            if isinstance(p, dict) and str(p.get("mensagemDeErro") or "").strip()
        ]
        if not r_sign.get("ok") or data_sign.get("sucesso") is not True or erros_proc:
            return {
                "ok": False,
                "motivo": "falha_assinatura",
                "id_documento": id_doc,
                "erro": r_sign.get("error") or (erros_proc[0] if erros_proc else data_sign.get("mensagem")),
            }

        r_escl = client.request_gateway(
            "PUT",
            f"/pje-comum-api/api/processos/id/{pid}/pericias/{id_pericia}/esclarecimentos/",
            json_data={
                "prazoEsclarecimentoDias": int(prazo_dias),
                "idDocumentoIntimacaoAutomatica": id_doc,
            },
            headers={"Content-Type": "application/json"},
            timeout=20,
        )
        if not r_escl.get("ok"):
            return {
                "ok": False,
                "motivo": "falha_atualizar_pericia",
                "id_documento": id_doc,
                "erro": r_escl.get("error"),
            }
        return {"ok": True, "id_documento": id_doc, "id_pericia": id_pericia, "prazo_dias": prazo_dias}
    except Exception as exc:
        logger.warning("[PET_ESCL_LAUDO] Falha ao solicitar esclarecimentos proc=%s: %s", pid, exc)
        return {"ok": False, "motivo": "excecao", "erro": str(exc)}


def executar_wrapper_ato(fn_ato: Any, driver: Any, *args: Any, **kwargs: Any) -> bool:
    """Executa wrapper de ato padronizando retorno bool/tupla."""
    if not callable(fn_ato):
        return False
    res = fn_ato(driver, *args, **kwargs)
    return bool(res[0] if isinstance(res, tuple) else res)
