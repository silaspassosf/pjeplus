"""tools/probe_pjeoffice_dialog.py — Probe externo de janelas/dialogs Windows (Win32 + UIA).

Rode em um terminal interativo do Windows (mesma sessao grafica do PJeOffice):
    py tools/probe_pjeoffice_dialog.py

Monitora qualquer nova janela/dialog fora do navegador (PJeOffice / Java SunAwtDialog /
diálogos de certificado/PIN) e grava o dump completo em:
    Play/medicoes/probe-pjeoffice-dialog.json
    Play/medicoes/probe-pjeoffice-dialog.log
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

OUT_DIR = Path(__file__).resolve().parent.parent / "Play" / "medicoes"
OUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = OUT_DIR / "probe-pjeoffice-dialog.log"
JSON_FILE = OUT_DIR / "probe-pjeoffice-dialog.json"

KEYWORDS = (
    "pjeoffice", "pje", "certificad", "pin", "senha", "token", "assinat",
    "java", "awt", "smart", "safenet", "gemalto", "windows security",
    "segurança do windows", "seguranca do windows", "autentica",
)
PROC_KEYWORDS = ("java", "javaw", "pjeoffice", "credential", "consent", "rundll32", "lsass")


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _get_text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(hwnd, buf, n + 2)
    return buf.value


def _get_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _get_rect(hwnd: int) -> list[int]:
    r = wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return [r.left, r.top, r.right, r.bottom]
    return [0, 0, 0, 0]


def _get_pid(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def enum_visible_windows() -> dict[int, dict]:
    wins: dict[int, dict] = {}

    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        try:
            pid = _get_pid(hwnd)
            try:
                proc_name = psutil.Process(pid).name()
            except Exception:
                proc_name = "?"
            wins[int(hwnd)] = {
                "hwnd": int(hwnd),
                "title": _get_text(hwnd),
                "class": _get_class(hwnd),
                "pid": pid,
                "proc": proc_name,
                "rect": _get_rect(hwnd),
            }
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    return wins


def enum_child_controls_win32(hwnd: int) -> list[dict]:
    children: list[dict] = []

    def _cb(ch, _):
        try:
            children.append({
                "hwnd": int(ch),
                "class": _get_class(ch),
                "text": _get_text(ch),
                "visible": bool(user32.IsWindowVisible(ch)),
                "enabled": bool(user32.IsWindowEnabled(ch)),
                "rect": _get_rect(ch),
            })
        except Exception:
            pass
        return True

    try:
        user32.EnumChildWindows(hwnd, EnumWindowsProc(_cb), 0)
    except Exception:
        pass
    return children


def dump_uia_tree(hwnd: int, max_nodes: int = 100) -> list[dict]:
    nodes: list[dict] = []
    try:
        from pywinauto import Desktop
        win = Desktop(backend="uia").window(handle=hwnd)
        w_info = win.element_info
        nodes.append({
            "depth": 0,
            "control_type": getattr(w_info, "control_type", None),
            "name": getattr(w_info, "name", None),
            "class_name": getattr(w_info, "class_name", None),
            "automation_id": getattr(w_info, "automation_id", None),
            "framework_id": getattr(w_info, "framework_id", None),
        })
        for desc in win.descendants()[:max_nodes]:
            ei = desc.element_info
            rect = getattr(ei, "rectangle", None)
            nodes.append({
                "control_type": getattr(ei, "control_type", None),
                "name": getattr(ei, "name", None),
                "class_name": getattr(ei, "class_name", None),
                "automation_id": getattr(ei, "automation_id", None),
                "enabled": getattr(ei, "enabled", None),
                "rect": [rect.left, rect.top, rect.right, rect.bottom] if rect else None,
            })
    except Exception as e:
        nodes.append({"uia_error": f"{type(e).__name__}: {e}"})
    return nodes


def is_interesting(info: dict) -> bool:
    t = (info.get("title") or "").lower()
    c = (info.get("class") or "").lower()
    p = (info.get("proc") or "").lower()
    if any(k in p for k in PROC_KEYWORDS):
        return True
    if "sunawt" in c or "#32770" in c or "credential" in c:
        return True
    if any(k in t for k in KEYWORDS):
        return True
    return False


def main() -> None:
    duracao = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    LOG_FILE.write_text("", encoding="utf-8")
    baseline = enum_visible_windows()
    log(f"Probe externo iniciado (duracao={duracao}s, janelas baseline={len(baseline)})")
    if len(baseline) == 0:
        log("AVISO: 0 janelas detectadas — rode este script no seu terminal interativo do Windows!")

    eventos: list[dict] = []
    inspecionados: set[int] = set()
    t0 = time.time()
    last_fg = None

    _pausa = threading.Event()
    while time.time() - t0 < duracao:
        atual = enum_visible_windows()
        fg = int(user32.GetForegroundWindow())

        candidatos = []
        for hwnd, info in atual.items():
            eh_nova = hwnd not in baseline
            eh_nova_nao_browser = eh_nova and (
                info["proc"].lower() not in ("firefox.exe", "chrome.exe", "msedge.exe")
                or "#32770" in info["class"]
            )
            eh_foco_interessante = hwnd == fg and fg != last_fg and is_interesting(info)
            if (eh_nova_nao_browser or eh_foco_interessante or (eh_nova and is_interesting(info))) and hwnd not in inspecionados:
                candidatos.append((hwnd, info, "NOVA" if eh_nova else "FOCO"))

        if fg != last_fg and fg in atual:
            finfo = atual[fg]
            if is_interesting(finfo):
                log(f"FOCO INTERESSANTE: hwnd={fg} proc={finfo['proc']} class={finfo['class']} title={finfo['title']!r}")
            last_fg = fg

        for hwnd, info, origem in candidatos:
            inspecionados.add(hwnd)
            log(
                f"DETECTADA [{origem}]: hwnd={hwnd} pid={info['pid']} "
                f"proc={info['proc']} class={info['class']} title={info['title']!r} rect={info['rect']}"
            )
            win32_children = enum_child_controls_win32(hwnd)
            uia_nodes = dump_uia_tree(hwnd)
            ev = {
                "ts": datetime.now().isoformat(),
                "origem": origem,
                "window": info,
                "win32_children": win32_children,
                "uia_nodes": uia_nodes,
            }
            eventos.append(ev)
            log(f"  -> win32_children={len(win32_children)} | uia_nodes={len(uia_nodes)}")
            for n in uia_nodes[:20]:
                log(
                    f"     UIA: type={n.get('control_type')} name={n.get('name')!r} "
                    f"id={n.get('automation_id')!r} cls={n.get('class_name')!r}"
                )
            JSON_FILE.write_text(json.dumps(eventos, ensure_ascii=False, indent=2), encoding="utf-8")

        for h in list(inspecionados):
            if h not in atual:
                inspecionados.discard(h)

        _pausa.wait(0.25)

    log(f"Probe finalizado. Total eventos capturados: {len(eventos)}")


if __name__ == "__main__":
    main()
