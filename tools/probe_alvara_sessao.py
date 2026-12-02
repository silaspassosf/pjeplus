# -*- coding: utf-8 -*-
"""Probe específico para capturar cookies (incluindo HttpOnly) e tokens da sessão
ativa de https://alvaraeletronico.trt2.jus.br e injetar no driver Playwright (pw.py).

Uso CLI:
  # 1. Inspecionar cookies já presentes no perfil ativo do Firefox (sem gravar nada)
  py tools/probe_alvara_sessao.py --inspecionar

  # 2. Capturar cookies HttpOnly do Firefox + mesclar JSON copiado do probe_alvara_sessao.js
  py tools/probe_alvara_sessao.py --clipboard

  # 3. Ou mesclar a partir do arquivo baixado pelo probe_alvara_sessao.js
  py tools/probe_alvara_sessao.py --storage-json C:\\Users\\Silas\\Downloads\\alvara_browser_snapshot.json

  # 4. Capturar somente os cookies do Firefox (quando a sessão depende só de cookies)
  py tools/probe_alvara_sessao.py

Uso no código do PJePlus (com o driver de pw.py):
  from tools.probe_alvara_sessao import injetar_sessao_alvara
  injetar_sessao_alvara(driver, "tools/alvara_sessao.json")
"""
from __future__ import annotations

import argparse
import configparser
import datetime
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

URL_ALVARA = "https://alvaraeletronico.trt2.jus.br"
PADRAO_SAIDA = Path(__file__).resolve().parent / "alvara_sessao.json"

DOMINIOS_ALVARA = (
    "alvaraeletronico.trt2.jus.br",
    ".alvaraeletronico.trt2.jus.br",
    "trt2.jus.br",
    ".trt2.jus.br",
)

DOMINIOS_SSO_EXTRAS = (
    "pje.trt2.jus.br",
    ".pje.trt2.jus.br",
    "sso.cloud.pje.jus.br",
    ".cloud.pje.jus.br",
    "sso.acesso.gov.br",
    ".sso.acesso.gov.br",
)

_SAMESITE_MAP = {
    0: "None",
    1: "Lax",
    2: "Strict",
}


def localizar_perfil_firefox(nome_ou_caminho: str | None = None) -> Path:
    """Retorna o diretório do perfil Firefox mais recente ou o informado."""
    if nome_ou_caminho:
        p = Path(nome_ou_caminho)
        if p.is_dir():
            return p
        ff_profiles = Path(os.path.expandvars(r"%APPDATA%\Mozilla\Firefox\Profiles"))
        candidato = ff_profiles / nome_ou_caminho
        if candidato.is_dir():
            return candidato
        raise FileNotFoundError(f"Perfil Firefox não encontrado: {nome_ou_caminho}")

    ff_root = Path(os.path.expandvars(r"%APPDATA%\Mozilla\Firefox"))
    profiles_dir = ff_root / "Profiles"
    if not profiles_dir.is_dir():
        raise FileNotFoundError(f"Diretório de perfis Firefox não encontrado: {profiles_dir}")

    # Prioriza perfil com parent.lock (aberto agora) e cookies.sqlite mais recente
    candidatos: list[tuple[int, float, Path]] = []
    for d in profiles_dir.iterdir():
        if not d.is_dir():
            continue
        ck = d / "cookies.sqlite"
        if not ck.is_file():
            continue
        aberto = 1 if (d / "parent.lock").exists() else 0
        mtime = ck.stat().st_mtime
        candidatos.append((aberto, mtime, d))

    if not candidatos:
        # Fallback para profiles.ini
        ini = ff_root / "profiles.ini"
        if ini.is_file():
            cfg = configparser.ConfigParser()
            cfg.read(ini, encoding="utf-8")
            for sec in cfg.sections():
                if cfg.has_option(sec, "Path") and cfg.get(sec, "Default", fallback="0") == "1":
                    rel = cfg.get(sec, "Path")
                    return (ff_root / rel) if cfg.get(sec, "IsRelative", fallback="1") == "1" else Path(rel)
        raise FileNotFoundError("Nenhum perfil Firefox com cookies.sqlite encontrado.")

    candidatos.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return candidatos[0][2]


def _host_bate(host: str, dominios: tuple[str, ...]) -> bool:
    h = (host or "").lower().lstrip(".")
    for dom in dominios:
        d = dom.lower().lstrip(".")
        if h == d or h.endswith("." + d):
            return True
    return False


def _normalizar_expiry(raw_exp: Any) -> float | None:
    if not raw_exp:
        return None
    val = float(raw_exp)
    # Firefox moderno grava expiry em milissegundos ou segundos dependendo da versão
    if val > 10_000_000_000:
        val = val / 1000.0
    return val


def _descomprimir_mozlz4(data: bytes) -> bytes:
    """Descomprime arquivos mozLz40 (recovery.jsonlz4 do Firefox) em Python puro."""
    if not data.startswith(b"mozLz40\0"):
        raise ValueError("Formato inválido: cabeçalho mozLz40 ausente.")
    src = data[12:]
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match_len = (token & 0x0F) + 4
        if match_len == 19:
            while True:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        start = len(out) - offset
        for j in range(match_len):
            out.append(out[start + j])
    return bytes(out)


def extrair_cookies_sessao_recovery(
    perfil: Path,
    incluir_sso: bool = False,
) -> list[dict[str, Any]]:
    """Extrai cookies de sessão (ex.: JSESSIONID HttpOnly) de sessionstore-backups/recovery.jsonlz4."""
    dominios = DOMINIOS_ALVARA + (DOMINIOS_SSO_EXTRAS if incluir_sso else ())
    rec = perfil / "sessionstore-backups" / "recovery.jsonlz4"
    if not rec.is_file():
        return []

    raw = rec.read_bytes()
    obj = json.loads(_descomprimir_mozlz4(raw).decode("utf-8"))
    cookies_pw: list[dict[str, Any]] = []
    for c in obj.get("cookies") or []:
        oa = c.get("originAttributes")
        if isinstance(oa, dict):
            if any(oa.values()):
                continue
        elif oa:
            continue
        host = c.get("host") or ""
        if not _host_bate(host, dominios):
            continue
        item: dict[str, Any] = {
            "name": c.get("name") or "",
            "value": c.get("value") or "",
            "domain": host,
            "path": c.get("path") or "/",
            "secure": bool(c.get("secure")),
            "httpOnly": bool(c.get("httponly")),
        }
        ss = _SAMESITE_MAP.get(c.get("sameSite"))
        if ss:
            if ss == "None" and not item["secure"]:
                ss = "Lax"
            item["sameSite"] = ss
        if item["name"]:
            cookies_pw.append(item)
    return cookies_pw


def extrair_cookies_firefox(
    perfil: Path,
    incluir_sso: bool = False,
) -> list[dict[str, Any]]:
    """Extrai cookies persistentes (cookies.sqlite) + de sessão (recovery.jsonlz4),
    incluindo HttpOnly, sem travar o Firefox aberto."""
    dominios = DOMINIOS_ALVARA + (DOMINIOS_SSO_EXTRAS if incluir_sso else ())
    src = perfil / "cookies.sqlite"
    if not src.is_file():
        raise FileNotFoundError(f"cookies.sqlite não encontrado em {perfil}")

    cookies_pw: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="alvara_probe_") as td:
        dst = Path(td) / "cookies.sqlite"
        shutil.copy2(src, dst)
        for sufixo in ("-wal", "-shm"):
            extra = Path(str(src) + sufixo)
            if extra.is_file():
                shutil.copy2(extra, Path(str(dst) + sufixo))

        con = sqlite3.connect(str(dst))
        try:
            cur = con.cursor()
            rows = cur.execute(
                "SELECT host, name, value, path, expiry, isSecure, isHttpOnly, sameSite, originAttributes "
                "FROM moz_cookies ORDER BY host, name"
            ).fetchall()
        finally:
            con.close()

    chaves: set[tuple[str, str, str]] = set()
    for host, name, value, path, expiry, is_secure, is_http_only, same_site, oa in rows:
        if oa:
            # Ignora cookies de containers/private browsing particionados de outro contexto
            continue
        if not _host_bate(host, dominios):
            continue
        item: dict[str, Any] = {
            "name": name,
            "value": value,
            "domain": host,
            "path": path or "/",
            "secure": bool(is_secure),
            "httpOnly": bool(is_http_only),
        }
        exp = _normalizar_expiry(expiry)
        if exp is not None:
            item["expires"] = exp
        ss = _SAMESITE_MAP.get(same_site)
        if ss:
            # Playwright rejeita SameSite=None sem secure=True
            if ss == "None" and not item["secure"]:
                ss = "Lax"
            item["sameSite"] = ss
        cookies_pw.append(item)
        chaves.add((host, item["path"], name))

    # Cookies de sessão em memória (ex.: JSESSIONID do /portaltrtsp) ficam no recovery.jsonlz4
    for item in extrair_cookies_sessao_recovery(perfil, incluir_sso=incluir_sso):
        chave = (item["domain"], item["path"], item["name"])
        if chave not in chaves:
            cookies_pw.append(item)
            chaves.add(chave)

    return cookies_pw


def ler_clipboard_windows() -> str:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def montar_pacote_sessao(
    perfil: Path,
    incluir_sso: bool = False,
    browser_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cookies = extrair_cookies_firefox(perfil, incluir_sso=incluir_sso)
    chaves_existentes = {(c["domain"], c["path"], c["name"]) for c in cookies}

    local_storage: dict[str, str] = {}
    session_storage: dict[str, str] = {}
    headers: dict[str, str] = {}
    url_origem = URL_ALVARA

    if browser_snapshot:
        url_origem = browser_snapshot.get("origin") or URL_ALVARA
        local_storage = dict(browser_snapshot.get("localStorage") or {})
        session_storage = dict(browser_snapshot.get("sessionStorage") or {})
        headers = dict(browser_snapshot.get("headers") or {})
        for c in browser_snapshot.get("cookies_js") or []:
            chave = (c.get("domain", ""), c.get("path", "/"), c.get("name", ""))
            if chave not in chaves_existentes and c.get("name"):
                cookies.append(
                    {
                        "name": c["name"],
                        "value": c.get("value", ""),
                        "domain": c.get("domain") or "alvaraeletronico.trt2.jus.br",
                        "path": c.get("path") or "/",
                        "secure": True,
                        "httpOnly": False,
                        "sameSite": "Lax",
                    }
                )

    return {
        "captured_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "origin": url_origem,
        "firefox_profile": str(perfil),
        "cookies": cookies,
        "localStorage": local_storage,
        "sessionStorage": session_storage,
        "headers": headers,
    }


def _obter_page_playwright(driver: Any):
    """Obtém o objeto Playwright Page a partir do driver do pw.py (PWDriver ou Page)."""
    if hasattr(driver, "context") and hasattr(driver, "goto"):
        return driver
    page = getattr(driver, "page", None)
    if page is not None:
        return page
    raise TypeError(
        f"Driver incompatível ({type(driver).__name__}): esperado PWDriver (pw.py) ou Playwright Page."
    )


def injetar_sessao_alvara(
    driver: Any,
    caminho: str | Path = PADRAO_SAIDA,
    navegar: bool = True,
    aplicar_extra_headers: bool = True,
) -> dict[str, Any]:
    """Injeta cookies, localStorage, sessionStorage e headers capturados no driver do pw.py.

    Retorna o dicionário da sessão carregada (incluindo `headers` para chamadas diretas via API).
    """
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    page = _obter_page_playwright(driver)
    context = page.context

    cookies = dados.get("cookies") or []
    if cookies:
        context.add_cookies(cookies)

    headers = dados.get("headers") or {}
    if aplicar_extra_headers and headers:
        # Remove Cookie dos extra_http_headers para não conflitar com context.add_cookies
        filtrados = {k: v for k, v in headers.items() if k.lower() != "cookie"}
        if filtrados:
            context.set_extra_http_headers(filtrados)

    ls = dados.get("localStorage") or {}
    ss = dados.get("sessionStorage") or {}
    origin = dados.get("origin") or URL_ALVARA

    if ls or ss:
        # Registra init_script antes do goto para garantir que sessionStorage/localStorage
        # já estejam populados na carga da SPA.
        page.add_init_script(
            """([alvoOrigin, lsData, ssData]) => {
                if (window.location.origin !== alvoOrigin) return;
                for (const [k, v] of Object.entries(lsData || {})) {
                    try { window.localStorage.setItem(k, String(v)); } catch (e) {}
                }
                for (const [k, v] of Object.entries(ssData || {})) {
                    try { window.sessionStorage.setItem(k, String(v)); } catch (e) {}
                }
            }""",
            [origin, ls, ss],
        )

    if navegar:
        page.goto(origin, wait_until="domcontentloaded")

    return dados


def injetar_sessao_firefox_ativo(
    driver: Any,
    perfil: str | None = None,
    incluir_sso: bool = False,
    navegar: bool = True,
    url_destino: str = f"{URL_ALVARA}/portaltrtsp/pages/home/",
) -> dict[str, Any]:
    """Captura automaticamente os cookies (incluindo JSESSIONID HttpOnly) direto do
    Firefox ativo e injeta no driver do pw.py — sem precisar rodar JS nem exportar arquivo."""
    prof = localizar_perfil_firefox(perfil)
    pacote = montar_pacote_sessao(prof, incluir_sso=incluir_sso, browser_snapshot=None)
    page = _obter_page_playwright(driver)
    cookies = pacote.get("cookies") or []
    if cookies:
        page.context.add_cookies(cookies)
    if navegar:
        page.goto(url_destino, wait_until="domcontentloaded")
    return pacote


def _imprimir_resumo(pacote: dict[str, Any]) -> None:
    cookies = pacote.get("cookies") or []
    print(f"Perfil Firefox : {pacote.get('firefox_profile')}")
    print(f"Origin         : {pacote.get('origin')}")
    print(f"Cookies        : {len(cookies)} (HttpOnly={sum(1 for c in cookies if c.get('httpOnly'))})")
    for c in cookies:
        exp = c.get("expires")
        exp_txt = (
            datetime.datetime.fromtimestamp(exp).strftime("%Y-%m-%d %H:%M")
            if exp
            else "sessao"
        )
        flags = []
        if c.get("httpOnly"):
            flags.append("HttpOnly")
        if c.get("secure"):
            flags.append("Secure")
        if c.get("sameSite"):
            flags.append(f"SameSite={c['sameSite']}")
        print(f"  - {c['domain']} | {c['name']} | path={c['path']} | exp={exp_txt} | {','.join(flags)}")
    print(f"localStorage   : {len(pacote.get('localStorage') or {})} chave(s)")
    print(f"sessionStorage : {len(pacote.get('sessionStorage') or {})} chave(s)")
    print(f"headers        : {list((pacote.get('headers') or {}).keys())}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Captura cookies (HttpOnly) + tokens do Alvará Eletrônico TRT2 para o driver pw.py."
    )
    parser.add_argument("--perfil", help="Nome ou caminho do perfil Firefox (padrão: ativo/mais recente).")
    parser.add_argument(
        "--incluir-sso",
        action="store_true",
        help="Inclui também cookies de pje.trt2.jus.br, cloud.pje.jus.br e sso.acesso.gov.br.",
    )
    parser.add_argument(
        "--storage-json",
        help="Caminho do JSON exportado por tools/probe_alvara_sessao.js.",
    )
    parser.add_argument(
        "--clipboard",
        action="store_true",
        help="Lê o JSON exportado por tools/probe_alvara_sessao.js direto da área de transferência.",
    )
    parser.add_argument(
        "--out",
        default=str(PADRAO_SAIDA),
        help=f"Arquivo de saída (padrão: {PADRAO_SAIDA}).",
    )
    parser.add_argument(
        "--inspecionar",
        action="store_true",
        help="Apenas exibe os cookies encontrados no Firefox sem gravar arquivo.",
    )
    args = parser.parse_args(argv)

    perfil = localizar_perfil_firefox(args.perfil)
    snapshot = None
    if args.storage_json:
        snapshot = json.loads(Path(args.storage_json).read_text(encoding="utf-8"))
    elif args.clipboard:
        raw = ler_clipboard_windows()
        if not raw.startswith("{"):
            print("ERRO: área de transferência não contém um JSON válido do probe_alvara_sessao.js.", file=sys.stderr)
            return 2
        snapshot = json.loads(raw)

    pacote = montar_pacote_sessao(perfil, incluir_sso=args.incluir_sso, browser_snapshot=snapshot)
    _imprimir_resumo(pacote)

    if args.inspecionar:
        return 0

    saida = Path(args.out)
    saida.write_text(json.dumps(pacote, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSessão salva em: {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
