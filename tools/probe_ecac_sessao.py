# -*- coding: utf-8 -*-
"""Probe específico para capturar cookies (incluindo HttpOnly e sessão em memória)
da sessão ativa do e-CAC / Infojud (https://cav.receita.fazenda.gov.br) no Firefox
e injetar no driver Playwright (pw.py) — mesmo padrão de tools/probe_alvara_sessao.py.

Uso CLI:
  # 1. Inspecionar cookies já presentes no perfil ativo do Firefox (sem gravar nada)
  py tools/probe_ecac_sessao.py --inspecionar

  # 2. Capturar cookies do Firefox e salvar em tools/ecac_sessao.json
  py tools/probe_ecac_sessao.py

  # 3. Incluir também cookies do Gov.br SSO (sso.acesso.gov.br)
  py tools/probe_ecac_sessao.py --incluir-sso

Uso no código do PJePlus (com o driver de pw.py):
  from tools.probe_ecac_sessao import injetar_sessao_ecac, injetar_sessao_ecac_firefox_ativo
  injetar_sessao_ecac_firefox_ativo(driver)
  # ou a partir de arquivo salvo:
  injetar_sessao_ecac(driver, "tools/ecac_sessao.json")
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from probe_alvara_sessao import (  # noqa: E402
    _SAMESITE_MAP,
    _descomprimir_mozlz4,
    _host_bate,
    _normalizar_expiry,
    _obter_page_playwright,
    localizar_perfil_firefox,
)

URL_ECAC = "https://cav.receita.fazenda.gov.br"
URL_INFOJUD_MENU = "https://cav.receita.fazenda.gov.br/ecac/Aplicacao.aspx?id=5032&origem=menu"
URL_DECJUIZ_PRINCIPAL = "https://cav.receita.fazenda.gov.br/Servicos/ATSDR/Decjuiz/principal.asp"
PADRAO_SAIDA = Path(__file__).resolve().parent / "ecac_sessao.json"

DOMINIOS_ECAC = (
    "cav.receita.fazenda.gov.br",
    ".cav.receita.fazenda.gov.br",
    "receita.fazenda.gov.br",
    ".receita.fazenda.gov.br",
    "fazenda.gov.br",
    ".fazenda.gov.br",
)

DOMINIOS_SSO_EXTRAS = (
    "sso.acesso.gov.br",
    ".sso.acesso.gov.br",
    "certificado.sso.acesso.gov.br",
    ".acesso.gov.br",
)


def extrair_cookies_sessao_recovery(
    perfil: Path,
    incluir_sso: bool = False,
) -> list[dict[str, Any]]:
    """Extrai cookies de sessão em memória (ex.: ASP.NET_SessionId, ASPSESSIONID*,
    cookies HttpOnly do e-CAC/Decjuiz) de sessionstore-backups/recovery.jsonlz4."""
    dominios = DOMINIOS_ECAC + (DOMINIOS_SSO_EXTRAS if incluir_sso else ())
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
    dominios = DOMINIOS_ECAC + (DOMINIOS_SSO_EXTRAS if incluir_sso else ())
    src = perfil / "cookies.sqlite"
    if not src.is_file():
        raise FileNotFoundError(f"cookies.sqlite não encontrado em {perfil}")

    cookies_pw: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="ecac_probe_") as td:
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
            if ss == "None" and not item["secure"]:
                ss = "Lax"
            item["sameSite"] = ss
        cookies_pw.append(item)
        chaves.add((host, item["path"], name))

    for item in extrair_cookies_sessao_recovery(perfil, incluir_sso=incluir_sso):
        chave = (item["domain"], item["path"], item["name"])
        if chave not in chaves:
            cookies_pw.append(item)
            chaves.add(chave)

    return cookies_pw


def montar_pacote_sessao(
    perfil: Path,
    incluir_sso: bool = False,
) -> dict[str, Any]:
    cookies = extrair_cookies_firefox(perfil, incluir_sso=incluir_sso)
    return {
        "captured_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "origin": URL_ECAC,
        "firefox_profile": str(perfil),
        "cookies": cookies,
    }


def injetar_sessao_ecac(
    driver: Any,
    caminho: str | Path = PADRAO_SAIDA,
    navegar: bool = True,
    url_destino: str = URL_INFOJUD_MENU,
) -> dict[str, Any]:
    """Injeta cookies do e-CAC/Infojud salvos em JSON no driver Playwright (pw.py)."""
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    page = _obter_page_playwright(driver)
    cookies = dados.get("cookies") or []
    if cookies:
        page.context.add_cookies(cookies)
    if navegar:
        page.goto(url_destino, wait_until="domcontentloaded")
    return dados


def injetar_sessao_ecac_firefox_ativo(
    driver: Any,
    perfil: str | None = None,
    incluir_sso: bool = False,
    navegar: bool = True,
    url_destino: str = URL_INFOJUD_MENU,
) -> dict[str, Any]:
    """Captura automaticamente os cookies (incluindo HttpOnly e ASPSESSIONID*) direto do
    Firefox ativo e injeta no driver do pw.py — sem precisar rodar JS nem exportar arquivo."""
    prof = localizar_perfil_firefox(perfil)
    pacote = montar_pacote_sessao(prof, incluir_sso=incluir_sso)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Captura cookies (HttpOnly + sessão) do e-CAC / Infojud no Firefox para o driver pw.py."
    )
    parser.add_argument("--perfil", help="Nome ou caminho do perfil Firefox (padrão: ativo/mais recente).")
    parser.add_argument(
        "--incluir-sso",
        action="store_true",
        help="Inclui também cookies de sso.acesso.gov.br / acesso.gov.br.",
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
    pacote = montar_pacote_sessao(perfil, incluir_sso=args.incluir_sso)
    _imprimir_resumo(pacote)

    if args.inspecionar:
        return 0

    saida = Path(args.out)
    saida.write_text(json.dumps(pacote, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSessão salva em: {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
