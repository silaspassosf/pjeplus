# -*- coding: utf-8 -*-
"""Camada nativa de Probe de API para `py pw.py --probe` (Playwright).

Intercepta chamadas XHR/fetch em todas as abas/origens do BrowserContext
(PJe, SISBAJUD, e-Carta, SSO) e gera relatório estruturado de endpoints,
payloads sanitizados, headers customizados, shapes de resposta e candidatos
a migração de DOM -> API.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from urllib.parse import parse_qs, parse_qsl, urlparse, urlunparse

_MONITOR_ATIVO = None
_LOCK = threading.Lock()

_EXTENSOES_IGNORAR = (
    ".js", ".mjs", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".ico", ".woff", ".woff2", ".ttf", ".eot", ".map", ".webp", ".mp4",
)

_CHAVES_SENSIVEIS = (
    "senha", "chave", "password", "passwd", "secret", "client_secret",
    "token", "refresh_token", "access_token", "id_token",
    "authorization", "cookie", "set-cookie", "xsrf", "csrf",
    "otp", "totp", "pin", "cpf",
)

_RE_JWT_OU_SEGREDO = re.compile(r"^eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*$")
_RE_TEXTO_SENSIVEL = re.compile(
    r"(?i)\b(password|passwd|senha|refresh_token|access_token|id_token|client_secret|"
    r"token|totp|otp|cpf|pin|secret|authorization|cookie|x-xsrf-token)\b(\s*[=:]\s*)([^\s&;\"']+)"
)


def _eh_chave_sensivel(chave: str) -> bool:
    kl = str(chave or "").lower()
    return any(s in kl for s in _CHAVES_SENSIVEIS)


def _sanitizar_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        if not parsed.query:
            return url[:260]
        pares = parse_qsl(parsed.query, keep_blank_values=True)
        sanitizados = []
        for k, v in pares:
            if _eh_chave_sensivel(k) or _RE_JWT_OU_SEGREDO.match(v or ""):
                sanitizados.append(f"{k}=<redacted>")
            else:
                sanitizados.append(f"{k}={v[:60]}")
        nova_query = "&".join(sanitizados)
        return urlunparse(parsed._replace(query=nova_query, fragment=""))[:260]
    except Exception:
        return url.split("?", 1)[0][:260]


def _sanitizar_payload(raw_post: str, content_type: str = ""):
    if not raw_post:
        return None
    try:
        return _sanitizar_obj(json.loads(raw_post))
    except Exception:
        pass

    ctype = (content_type or "").lower()
    texto = str(raw_post)
    if "application/x-www-form-urlencoded" in ctype or (
        "=" in texto and not texto.lstrip().startswith(("<", "{", "["))
    ):
        try:
            pares = parse_qsl(texto, keep_blank_values=True)
            if pares:
                partes = []
                for k, v in pares[:30]:
                    if _eh_chave_sensivel(k) or _RE_JWT_OU_SEGREDO.match(v or ""):
                        partes.append(f"{k}=<redacted>")
                    else:
                        partes.append(f"{k}={v[:80]}")
                return "&".join(partes)[:300]
        except Exception:
            pass

    mascarado = _RE_TEXTO_SENSIVEL.sub(r"\1\2<redacted>", texto)
    mascarado = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._-]+", r"\1<redacted>", mascarado)
    return mascarado[:300]

_HEADERS_PADRAO_IGNORAR = {
    "accept", "accept-encoding", "accept-language", "cache-control",
    "connection", "content-length", "host", "origin", "pragma", "referer",
    "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform", "sec-fetch-dest",
    "sec-fetch-mode", "sec-fetch-site", "user-agent", "upgrade-insecure-requests",
}

# Endpoints que o PJePlus já consome diretamente via API (Fix/variaveis.py, SISB/api_series.py, PEC)
_JA_MIGRADOS = (
    "/pje-gigs-api/api/relatorioatividades",
    "/pje-gigs-api/api/atividade",
    "/pje-comum-api/api/processos/id/{id}/timeline",
    "/pje-comum-api/api/processos/id/{id}/partes",
    "/pje-comum-api/api/processos/id/{id}/documentos",
    "/pje-comum-api/api/processos/id/{id}/pericias",
    "/v1/serie",
    "/v1/serie/{id}",
    "/v1/ordem/judicial/{id}",
    "/v1/ordem/{id}/reus-com-resposta",
    "/v1/ordem/{id}/desdobramentos",
    "/v2/ordem/{id}/desdobramentos/protocolo",
    "/v1/ordem/{id}/lida/",
    "/v1/delegacao-protocolizacao/ativa/juiz",
)


def _classificar_servico(url: str) -> str:
    low = url.lower()
    if "sisbajud" in low:
        return "sisbajud"
    if "/pje-gigs-api/" in low:
        return "pje-gigs-api"
    if "/pje-comum-api/" in low:
        return "pje-comum-api"
    if "/pje-seguranca/" in low:
        return "pje-seguranca"
    if "/pje-consulta-api/" in low:
        return "pje-consulta-api"
    if "/pje-expediente" in low or "/expediente" in low:
        return "pje-expedientes"
    if "ecarta" in low:
        return "ecarta"
    if "sso.cloud" in low or "/realms/" in low:
        return "sso"
    parsed = urlparse(url)
    return parsed.netloc or "outro"


def _template_url(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    path = parsed.path or "/"
    path = re.sub(r"/\d{20}(?=/|$)", "/{cnj}", path)
    path = re.sub(r"/\d{5,}(?=/|$)", "/{id}", path)
    path = re.sub(r"/[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}(?=/|$)", "/{uuid}", path)
    path = re.sub(r"/[0-9a-fA-F]{16,}(?=/|$)", "/{hash}", path)
    qkeys = sorted(parse_qs(parsed.query, keep_blank_values=True).keys())
    query_sig = ("?" + "&".join(f"{k}=..." for k in qkeys)) if qkeys else ""
    return path, query_sig


def _sanitizar_obj(obj, profundidade: int = 0):
    if profundidade > 4:
        return "..."
    if isinstance(obj, dict):
        out = {}
        for i, (k, v) in enumerate(obj.items()):
            if i >= 25:
                out["..."] = f"+{len(obj) - 25} chaves"
                break
            kl = str(k).lower()
            if any(s in kl for s in _CHAVES_SENSIVEIS):
                out[k] = "<redacted>"
            else:
                out[k] = _sanitizar_obj(v, profundidade + 1)
        return out
    if isinstance(obj, list):
        if not obj:
            return []
        amostra = [_sanitizar_obj(obj[0], profundidade + 1)]
        if len(obj) > 1:
            amostra.append(f"...(+{len(obj) - 1} itens)")
        return amostra
    if isinstance(obj, str) and len(obj) > 160:
        return obj[:160] + "..."
    return obj


def _shape_json(body) -> str:
    if body is None:
        return ""
    if isinstance(body, list):
        if not body:
            return "Array[0]"
        if isinstance(body[0], dict):
            return f"Array[{len(body)}]{{{', '.join(list(body[0].keys())[:12])}}}"
        return f"Array[{len(body)}]({type(body[0]).__name__})"
    if isinstance(body, dict):
        partes = []
        for k in list(body.keys())[:14]:
            v = body[k]
            if isinstance(v, list):
                sub = f"{{{', '.join(list(v[0].keys())[:6])}}}" if v and isinstance(v[0], dict) else ""
                partes.append(f"{k}:Array[{len(v)}]{sub}")
            else:
                partes.append(k)
        suf = f", +{len(body) - 14}" if len(body) > 14 else ""
        return "{" + ", ".join(partes) + suf + "}"
    return str(type(body).__name__)


def _filtrar_headers(headers: dict) -> dict:
    out = {}
    for k, v in (headers or {}).items():
        kl = str(k).lower()
        if kl in _HEADERS_PADRAO_IGNORAR:
            continue
        if _eh_chave_sensivel(kl):
            if kl == "authorization" and isinstance(v, str) and v.lower().startswith("bearer "):
                out[k] = "Bearer <redacted>"
            else:
                out[k] = "<redacted>"
        elif kl in ("content-type", "x-requested-with") or kl.startswith("x-"):
            out[k] = str(v)[:120]
    return out


def _status_migracao(method: str, path_tpl: str) -> str:
    low = path_tpl.lower()
    for ja in _JA_MIGRADOS:
        if low == ja or low.startswith(ja):
            return "JA_EM_API"
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return "CANDIDATO_MUTACAO"
    return "CANDIDATO_LEITURA"


class MonitorAPI:
    """Captura passivamente chamadas XHR/fetch em todas as páginas Playwright da sessão."""

    def __init__(self, raiz_projeto: str = "", caminho_base: str = ""):
        self.raiz_projeto = raiz_projeto
        self.caminho_base = caminho_base
        self.inicio = datetime.now()
        self._endpoints: dict[str, dict] = {}
        self._paginas_anexadas: set[int] = set()
        self._ativo = False
        self._total_chamadas = 0

    def ativar(self):
        global _MONITOR_ATIVO
        with _LOCK:
            self._ativo = True
            _MONITOR_ATIVO = self

    def desativar(self):
        global _MONITOR_ATIVO
        with _LOCK:
            self._ativo = False
            if _MONITOR_ATIVO is self:
                _MONITOR_ATIVO = None

    def anexar_pagina(self, pagina):
        if not self._ativo or pagina is None:
            return
        pid = id(pagina)
        if pid in self._paginas_anexadas:
            return
        self._paginas_anexadas.add(pid)
        try:
            pagina.on("response", lambda resp, p=pagina: self._ao_responder(resp, p))
        except Exception:
            pass

    def _ao_responder(self, resp, pagina):
        if not self._ativo:
            return
        try:
            req = resp.request
            rtype = (req.resource_type or "").lower()
            url = req.url or ""
            if rtype not in ("xhr", "fetch"):
                return
            low_path = urlparse(url).path.lower()
            if any(low_path.endswith(ext) for ext in _EXTENSOES_IGNORAR):
                return

            method = (req.method or "GET").upper()
            servico = _classificar_servico(url)
            path_tpl, query_sig = _template_url(url)
            key = f"{method} {servico} {path_tpl}"

            status = resp.status
            tela = ""
            try:
                tela = urlparse(pagina.url or "").path
            except Exception:
                pass

            req_headers = {}
            req_ctype = ""
            try:
                raw_req_headers = req.headers or {}
                req_ctype = str(raw_req_headers.get("content-type") or raw_req_headers.get("Content-Type") or "")
                req_headers = _filtrar_headers(raw_req_headers)
            except Exception:
                pass

            req_payload = None
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                try:
                    raw_post = req.post_data
                    if raw_post:
                        req_payload = _sanitizar_payload(raw_post, content_type=req_ctype)
                except Exception:
                    pass

            res_shape = ""
            try:
                ctype = (resp.headers.get("content-type") or "").lower()
                if "json" in ctype or status in (200, 201):
                    txt = resp.text()
                    if txt and txt.lstrip().startswith(("{", "[")):
                        res_shape = _shape_json(json.loads(txt))
            except Exception:
                pass

            with _LOCK:
                entry = self._endpoints.get(key)
                if not entry:
                    entry = self._endpoints[key] = {
                        "method": method,
                        "servico": servico,
                        "path": path_tpl,
                        "query": query_sig,
                        "status_migracao": _status_migracao(method, path_tpl),
                        "count": 0,
                        "statuses": {},
                        "telas": [],
                        "example_url": _sanitizar_url(url),
                        "req_headers": req_headers,
                        "req_payload": req_payload,
                        "res_shape": res_shape,
                    }
                entry["count"] += 1
                s_key = str(status)
                entry["statuses"][s_key] = entry["statuses"].get(s_key, 0) + 1
                if tela and tela not in entry["telas"] and len(entry["telas"]) < 5:
                    entry["telas"].append(tela)
                if req_payload is not None and entry["req_payload"] is None:
                    entry["req_payload"] = req_payload
                if res_shape and not entry["res_shape"]:
                    entry["res_shape"] = res_shape
                if req_headers and not entry["req_headers"]:
                    entry["req_headers"] = req_headers
                self._total_chamadas += 1
                deve_flush = bool(self.caminho_base) and (self._total_chamadas % 20 == 0)
            if deve_flush:
                try:
                    self.salvar(self.caminho_base)
                except Exception:
                    pass
        except Exception:
            pass

    def gerar_markdown(self) -> str:
        dur = int((datetime.now() - self.inicio).total_seconds())
        itens = list(self._endpoints.values())
        mut_cand = sorted(
            [e for e in itens if e["status_migracao"] == "CANDIDATO_MUTACAO"],
            key=lambda x: (-x["count"], x["servico"], x["path"]),
        )
        leit_cand = sorted(
            [e for e in itens if e["status_migracao"] == "CANDIDATO_LEITURA"],
            key=lambda x: (-x["count"], x["servico"], x["path"]),
        )
        ja_api = sorted(
            [e for e in itens if e["status_migracao"] == "JA_EM_API"],
            key=lambda x: (-x["count"], x["servico"], x["path"]),
        )

        linhas = [
            f"# PJePlus API Probe — {self.inicio.strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            f"- Duração: **{dur}s**",
            f"- Endpoints únicos: **{len(itens)}** "
            f"(Candidatos mutação: **{len(mut_cand)}** | Candidatos leitura: **{len(leit_cand)}** | Já em API: **{len(ja_api)}**)",
            "",
        ]

        def _render_secao(titulo: str, lista: list[dict]):
            linhas.append(f"## {titulo} ({len(lista)})")
            if not lista:
                linhas.append("_(nenhum)_")
                linhas.append("")
                return
            for e in lista:
                st = ", ".join(f"{k}x{v}" for k, v in sorted(e["statuses"].items()))
                linhas.append(f"### `{e['method']} {e['path']}{e['query']}` — **{e['servico']}** ({e['count']}x | {st})")
                if e["telas"]:
                    linhas.append(f"- Telas: `{', '.join(e['telas'])}`")
                linhas.append(f"- Exemplo: `{e['example_url']}`")
                if e["req_headers"]:
                    linhas.append(f"- Headers: `{json.dumps(e['req_headers'], ensure_ascii=False)}`")
                if e["req_payload"] is not None:
                    linhas.append(f"- Payload: `{json.dumps(e['req_payload'], ensure_ascii=False)[:600]}`")
                if e["res_shape"]:
                    linhas.append(f"- Resposta: `{e['res_shape']}`")
                linhas.append("")

        _render_secao("Candidatos prioritários (MUTAÇÃO — POST/PUT/PATCH/DELETE ainda via DOM)", mut_cand)
        _render_secao("Candidatos de LEITURA (GET ainda via DOM)", leit_cand)
        _render_secao("Já cobertos via API no PJePlus", ja_api)
        return "\n".join(linhas)

    def salvar(self, caminho_base: str) -> tuple[str, str]:
        os.makedirs(os.path.dirname(caminho_base), exist_ok=True)
        md_path = caminho_base + ".md"
        json_path = caminho_base + ".json"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(self.gerar_markdown())
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "inicio": self.inicio.isoformat(),
                    "total_endpoints": len(self._endpoints),
                    "endpoints": list(self._endpoints.values()),
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
        return md_path, json_path

    def imprimir_resumo(self):
        itens = list(self._endpoints.values())
        mut = [e for e in itens if e["status_migracao"] == "CANDIDATO_MUTACAO"]
        leit = [e for e in itens if e["status_migracao"] == "CANDIDATO_LEITURA"]
        print(
            f"\n[PROBE API] {len(itens)} endpoint(s) único(s) | "
            f"candidatos mutação: {len(mut)} | leitura: {len(leit)}"
        )
        for e in sorted(mut, key=lambda x: -x["count"])[:10]:
            print(f"  [MUT] {e['count']}x {e['method']} [{e['servico']}] {e['path']}")


def anexar_se_ativo(pagina):
    """Hook leve chamado por PWDriver._registrar_pagina."""
    mon = _MONITOR_ATIVO
    if mon is not None:
        mon.anexar_pagina(pagina)
