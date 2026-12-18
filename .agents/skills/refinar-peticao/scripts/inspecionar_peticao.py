# -*- coding: utf-8 -*-
"""Inspeciona peticoes reais de um processo via API HTTP pura (cookies -> BiDi :9222 -> renovacao headless).

Uso:
  py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py <CNJ> [--limite 4] [--id-doc ID] [--max-chars 3500] [--renovar]
  py .agents/skills/refinar-peticao/scripts/inspecionar_peticao.py --status-sessao [--renovar]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

RAIZ = Path(__file__).resolve().parents[4]
for _p in (str(RAIZ), str(RAIZ / "Play")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DOCS_INTERNOS = (
    "despacho",
    "decisao",
    "sentenca",
    "certidao",
    "intimacao",
    "notificacao",
    "alvara",
    "mandado",
    "ata de audiencia",
    "ata da audiencia",
    "conclusao",
    "oficio",
    "edital",
    "carta",
    "expediente",
    "ato ordinatorio",
    "termo",
)


def _norm(txt: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(txt or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c)).strip()


def _eh_doc_interno(doc: dict) -> bool:
    rot = _norm(f"{doc.get('tipo') or doc.get('tipoDocumento') or ''} {doc.get('titulo') or ''}")
    return any(rot.startswith(k) or f" {k}" in rot for k in DOCS_INTERNOS)


def _eh_ato_judicial(doc: dict) -> bool:
    rot = _norm(str(doc.get("tipo") or doc.get("tipoDocumento") or doc.get("titulo") or ""))
    return any(rot.startswith(k) for k in ("despacho", "decisao", "sentenca"))


def _renovar_via_cdp_lab(porta: int = 9222) -> bool:
    """Sobe/renova o Firefox Dev Edition headless na porta BiDi para manter o ambiente vivo."""
    cdp_script = RAIZ / "tools" / "cdp_lab.py"
    if not cdp_script.is_file():
        return False
    print(f"[SESSAO] Renovando sessao via tools/cdp_lab.py --porta {porta} abrir --headless --forcar-login...", file=sys.stderr)
    proc = subprocess.run(
        [sys.executable, str(cdp_script), "--porta", str(porta), "abrir", "--headless", "--forcar-login"],
        cwd=str(RAIZ),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        print(f"[SESSAO] cdp_lab retornou codigo {proc.returncode}: {err[:400]}", file=sys.stderr)
        return False
    return True


def _exportar_cookies_do_bidi(porta: int = 9222) -> Optional[Path]:
    """Salva snapshot dos cookies ativos do BiDi (:9222) em cookies_sessoes/ para chamadas HTTP puras."""
    from datetime import datetime
    from pje_api.session import _carregar_bidi_client_cls, _decodificar_valor_cookie

    _BiDiClient = _carregar_bidi_client_cls()
    with _BiDiClient(porta=porta, timeout=8.0) as bidi:
        res = bidi.cmd("storage.getCookies", {})
        raw_cookies = res.get("cookies") or []

    cookies = []
    for c in raw_cookies:
        if not isinstance(c, dict):
            continue
        dom = str(c.get("domain") or "").lower()
        if "trt2.jus.br" not in dom:
            continue
        cookies.append({
            "name": c.get("name"),
            "value": _decodificar_valor_cookie(c.get("value")),
            "domain": c.get("domain"),
            "path": c.get("path") or "/",
            "secure": bool(c.get("secure", True)),
            "httpOnly": bool(c.get("httpOnly", False)),
        })
    if not cookies:
        return None

    pasta = RAIZ / "cookies_sessoes"
    pasta.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = pasta / f"cookies_sessao_login_headless_{ts}.json"
    payload = {
        "url_base": "https://pje.trt2.jus.br",
        "origem": f"bidi:{porta}",
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "cookies": cookies,
    }
    destino.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def _obter_cliente(porta_bidi: int = 9222, forcar_renovar: bool = False, sem_renovar: bool = False):
    """Cascata barata: cookies_sessoes/ -> BiDi :9222 -> renovacao headless via cdp_lab."""
    from Fix.variaveis import PjeApiClient
    from pje_api.session import (
        obter_cliente_http_puro,
        session_from_bidi,
        validar_sessao_http,
    )

    if not forcar_renovar:
        try:
            client = obter_cliente_http_puro(
                grau=1,
                porta_bidi=porta_bidi,
                permitir_renovar_headless=False,
                validar=True,
            )
            return client, "sessao_ativa"
        except Exception as exc:
            if sem_renovar:
                raise RuntimeError(f"Sessao expirada/inativa (sem renovar): {exc}") from exc
            print(f"[SESSAO] Sessao rapida indisponivel/expirada ({exc}). Tentando renovacao...", file=sys.stderr)

    # Renovacao 1: cdp_lab headless (mantem navegador teste vivo em :9222)
    if _renovar_via_cdp_lab(porta=porta_bidi):
        try:
            sess, host = session_from_bidi(porta=porta_bidi, grau=1, timeout=8.0)
            client = PjeApiClient(sess, host)
            if validar_sessao_http(client):
                return client, "renovada_cdp_lab_headless"
        except Exception as exc:
            print(f"[SESSAO] Falha ao ler cookies do BiDi apos cdp_lab: {exc}", file=sys.stderr)

    # Renovacao 2: fallback direto de pje_api.session (salva cookies_sessoes/)
    try:
        client = obter_cliente_http_puro(
            grau=1,
            porta_bidi=porta_bidi,
            permitir_renovar_headless=True,
            validar=True,
        )
        return client, "renovada_headless_direto"
    except Exception as exc:
        raise RuntimeError(
            "Nao foi possivel obter sessao autenticada no PJe. "
            "Execute o atalho da Area de Trabalho `C:\\Users\\s164283\\Desktop\\PJePlus_Renovar_Sessao.bat` "
            f"e tente novamente. Detalhe: {exc}"
        ) from exc


def _extrair_texto_doc(client, id_proc: str, id_doc: str) -> str:
    """Extrai texto real do documento (HTML primeiro, fallback PDF/conteudo)."""
    try:
        from fluxos.peticao.buscador_padroes.coleta_api import obter_texto_documento_rapido
        base_url = client._url("")
        txt = obter_texto_documento_rapido(client.sess, base_url, int(id_proc), int(id_doc))
        if txt and txt.strip():
            return txt.strip()
    except Exception:
        pass

    url = client._url(f"/pje-comum-api/api/processos/id/{id_proc}/documentos/id/{id_doc}/conteudo")
    resp = client.sess.get(url, timeout=25)
    if not resp.ok:
        return f"[HTTP {resp.status_code} ao baixar documento {id_doc}]"
    ctype = (resp.headers.get("content-type") or "").lower()
    if "pdf" in ctype or (resp.content and resp.content[:4] == b"%PDF"):
        import pdfplumber
        partes = []
        with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
            for pag in pdf.pages:
                t = pag.extract_text()
                if t:
                    partes.append(t)
        return "\n".join(partes).strip()
    return re.sub(r"<[^>]+>", " ", resp.text or "").strip()


def _simular_regras_python(doc: dict, texto: str, proc_meta: dict, partes_raw: Any) -> dict:
    """Roda dry-run puro das regras Python (_regras + _detectar_acao_analise) sem driver."""
    from types import SimpleNamespace
    from fluxos.peticao.regras_execucao import _Dados, _detectar_acao_analise, _nome_acao, explicar

    tipo = str(doc.get("tipo") or doc.get("tipoDocumento") or doc.get("nomeTipoDocumento") or "")
    desc = str(doc.get("titulo") or doc.get("descricao") or "")
    polo = str(doc.get("tipoPolo") or doc.get("polo") or "")
    fase = str(proc_meta.get("labelFaseProcessual") or proc_meta.get("fase") or "")
    tarefa = str(
        (proc_meta.get("tarefa") or {}).get("nome")
        if isinstance(proc_meta.get("tarefa"), dict)
        else (proc_meta.get("nomeTarefa") or proc_meta.get("tarefa") or "")
    )
    papel = _norm(
        str(
            doc.get("papelUsuarioDocumento")
            or doc.get("nomePapelUsuarioDocumento")
            or doc.get("papelUsuario")
            or doc.get("perfilUsuario")
            or doc.get("tipoPapel")
            or ""
        )
    )
    polo_norm = _norm(polo)
    eh_perito = (
        "perit" in papel
        or polo_norm in ("perito", "perita")
        or (polo_norm == "terceiro" and "perit" in _norm(f"{tipo} {desc}"))
    )

    item = SimpleNamespace(
        numero_processo=str(proc_meta.get("numero") or ""),
        id_processo=str(proc_meta.get("id") or ""),
        id_item=str(doc.get("id") or doc.get("idDocumento") or ""),
        tipo_peticao=tipo,
        descricao=desc,
        tarefa=tarefa,
        fase=fase,
        polo=polo,
        tipo_polo=polo,
        eh_perito=eh_perito,
        nome_usuario=str(doc.get("nomeUsuario") or doc.get("nomeSignatario") or ""),
        id_usuario=str(doc.get("idUsuario") or doc.get("idSignatario") or ""),
        parte=str(doc.get("nomeParte") or ""),
    )

    exp = explicar(item)
    res: Dict[str, Any] = {
        "camada1_bucket": exp.get("bucket"),
        "camada1_regra_idx": f"{exp.get('indice_regra')}/{exp.get('total_regras')}",
        "camada1_acao": exp.get("nome_acao"),
    }

    if exp.get("bucket") == "analise":
        dados = _Dados()
        dados._d = {
            "labelFaseProcessual": fase,
            "autor": partes_raw.get("ATIVO", []) if isinstance(partes_raw, dict) else [],
            "reu": partes_raw.get("PASSIVO", []) if isinstance(partes_raw, dict) else [],
            "terceiro": partes_raw.get("TERCEIROS", []) if isinstance(partes_raw, dict) else [],
        }
        acao_txt = _detectar_acao_analise(texto, dados, item=item)
        res["camada2_analise_acao"] = (
            acao_txt if isinstance(acao_txt, str) else _nome_acao(acao_txt)
        )
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspeciona peticoes reais de um processo no PJe.")
    parser.add_argument("cnj", nargs="?", help="Numero CNJ do processo (ex.: 1001234-56.2025.5.02.0001)")
    parser.add_argument("--limite", type=int, default=4, help="Quantidade maxima de peticoes recentes a exibir (padrao: 4)")
    parser.add_argument("--id-doc", dest="id_doc", default=None, help="Inspecionar um ID de documento especifico")
    parser.add_argument("--max-chars", type=int, default=3500, help="Limite de caracteres do texto por peticao (padrao: 3500)")
    parser.add_argument("--porta", type=int, default=9222, help="Porta BiDi do cdp_lab (padrao: 9222)")
    parser.add_argument("--renovar", action="store_true", help="Forca renovacao da sessao via cdp_lab headless")
    parser.add_argument("--sem-renovar", action="store_true", help="Nao tentar renovar sessao automaticamente se expirada")
    parser.add_argument("--exportar-cookies", action="store_true", help="Exporta cookies ativos do BiDi para cookies_sessoes/")
    parser.add_argument("--sem-avaliar", action="store_true", help="Nao executar dry-run das regras Python")
    parser.add_argument("--status-sessao", action="store_true", help="Apenas testa/valida a sessao HTTP ativa")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Saida em JSON estruturado")
    args = parser.parse_args()

    client, origem_sessao = _obter_cliente(
        porta_bidi=args.porta,
        forcar_renovar=args.renovar,
        sem_renovar=args.sem_renovar,
    )

    arquivo_cookies: Optional[str] = None
    if args.exportar_cookies:
        try:
            salvo = _exportar_cookies_do_bidi(porta=args.porta)
            if salvo:
                arquivo_cookies = str(salvo)
        except Exception as exc:
            print(f"[SESSAO] Aviso ao exportar cookies do BiDi: {exc}", file=sys.stderr)

    if args.status_sessao:
        info: Dict[str, Any] = {"ok": True, "origem_sessao": origem_sessao, "host": client.trt_host}
        if arquivo_cookies:
            info["cookies_salvos"] = arquivo_cookies
        print(json.dumps(info, ensure_ascii=False))
        return 0

    if not args.cnj:
        parser.error("Informe o numero CNJ do processo ou use --status-sessao.")

    id_proc = client.id_processo_por_numero(args.cnj)
    if not id_proc:
        print(f"[ERRO] Processo nao encontrado: {args.cnj}", file=sys.stderr)
        return 1

    proc_meta = client.processo_por_id(id_proc) or {}
    partes_raw = client.partes(id_proc) or {}
    timeline = client.timeline(id_proc, buscarDocumentos=True, buscarMovimentos=False) or []

    atos_jud = [d for d in timeline if isinstance(d, dict) and _eh_ato_judicial(d)][:3]

    if args.id_doc:
        peticoes = [
            d for d in timeline
            if isinstance(d, dict) and str(d.get("id") or d.get("idDocumento") or "") == str(args.id_doc)
        ]
    else:
        peticoes = [d for d in timeline if isinstance(d, dict) and not _eh_doc_interno(d)][: max(1, args.limite)]

    saida: Dict[str, Any] = {
        "origem_sessao": origem_sessao,
        "cnj": args.cnj,
        "id_processo": str(id_proc),
        "fase": proc_meta.get("labelFaseProcessual") or proc_meta.get("fase") or "-",
        "tarefa": (
            (proc_meta.get("tarefa") or {}).get("nome")
            if isinstance(proc_meta.get("tarefa"), dict)
            else (proc_meta.get("nomeTarefa") or proc_meta.get("tarefa") or "-")
        ),
        "ultimos_atos_judiciais": [
            {
                "id": str(a.get("id") or a.get("idDocumento") or ""),
                "data": a.get("data") or a.get("dataJuntada") or "",
                "tipo": a.get("tipo") or a.get("tipoDocumento") or "",
                "titulo": a.get("titulo") or a.get("descricao") or "",
            }
            for a in atos_jud
        ],
        "peticoes": [],
    }

    for doc in peticoes:
        did = str(doc.get("id") or doc.get("idDocumento") or "")
        texto = _extrair_texto_doc(client, str(id_proc), did) if did else ""
        anexos = doc.get("anexos") if isinstance(doc.get("anexos"), list) else []
        reg = {
            "id": did,
            "data": doc.get("data") or doc.get("dataJuntada") or "",
            "tipo": doc.get("tipo") or doc.get("tipoDocumento") or "",
            "titulo": doc.get("titulo") or doc.get("descricao") or "",
            "polo": doc.get("tipoPolo") or doc.get("polo") or "",
            "usuario": doc.get("nomeUsuario") or doc.get("nomeSignatario") or "",
            "qtd_anexos": len(anexos),
            "tamanho_texto": len(texto),
            "texto": texto[: args.max_chars],
        }
        if not args.sem_avaliar:
            try:
                reg["simulacao_python"] = _simular_regras_python(doc, texto, proc_meta, partes_raw)
            except Exception as exc:
                reg["simulacao_python"] = {"erro": str(exc)}
        saida["peticoes"].append(reg)

    if args.as_json:
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return 0

    print("=" * 88)
    print(f"PROCESSO: {saida['cnj']} (id={saida['id_processo']}) | Sessao: {origem_sessao}")
    print(f"FASE: {saida['fase']} | TAREFA: {saida['tarefa']}")
    print("-" * 88)
    print("ULTIMOS ATOS JUDICIAIS:")
    for a in saida["ultimos_atos_judiciais"]:
        print(f"  - [{a['id']}] {a['data']} | {a['tipo']} — {a['titulo']}")
    print("-" * 88)
    print(f"PETICOES INSPECIONADAS ({len(saida['peticoes'])}):")
    for idx, p in enumerate(saida["peticoes"], 1):
        print(f"\n[{idx}] ID={p['id']} | {p['data']} | Polo={p['polo'] or '-'} | Anexos={p['qtd_anexos']}")
        print(f"    Tipo:   {p['tipo']}")
        print(f"    Titulo: {p['titulo']}")
        print(f"    Autor:  {p['usuario'] or '-'}")
        if "simulacao_python" in p:
            print(f"    DryRun: {json.dumps(p['simulacao_python'], ensure_ascii=False)}")
        print(f"    Texto ({p['tamanho_texto']} chars, exibindo ate {args.max_chars}):")
        print("    " + "-" * 76)
        for linha in (p["texto"] or "").splitlines()[:60]:
            print(f"    {linha}")
    print("=" * 88)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
