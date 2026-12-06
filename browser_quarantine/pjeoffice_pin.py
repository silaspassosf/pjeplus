# -*- coding: utf-8 -*-
"""Fix/pjeoffice_pin.py — Preenchimento automático da dialog 'Informe a senha' do PJeOffice Pro.

Usa o Windows Credential Manager (`keyring`, serviço `pjeplus`, chave `PJE_CERT_PIN`)
e Win32 (`ctypes.windll.user32`) + `pyautogui` para detectar a janela Java Swing
(`javaw.exe` / `SunAwtDialog` / título `Informe a senha`) e digitar o PIN uma única vez
(protegido contra retry múltiplo para nunca bloquear token/smartcard).

Uso CLI:
  py Fix/pjeoffice_pin.py salvar   # grava PJE_CERT_PIN com segurança (sem eco no terminal)
  py Fix/pjeoffice_pin.py testar   # observa por 60s e preenche a próxima dialog do PJeOffice
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import getpass
import logging
import os
import sys
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

SERVICO_KEYRING = "pjeplus"
CHAVE_PIN = "PJE_CERT_PIN"
_ALIASES_PIN = ("PJE_CERT_PIN", "PJEOFFICE_PIN", "CERT_PIN", "PIN_CERTIFICADO")
_PROCS_PJEOFFICE = ("javaw.exe", "java.exe", "pjeoffice.exe", "pjeoffice-pro.exe")


def obter_pin_pjeoffice() -> Optional[str]:
    """Lê o PIN do certificado do Windows Credential Manager (ou env PJE_CERT_PIN)."""
    env_pin = (os.environ.get(CHAVE_PIN) or "").strip()
    if env_pin:
        return env_pin
    try:
        import keyring
        for svc in (SERVICO_KEYRING, "pje"):
            for chave in _ALIASES_PIN:
                val = keyring.get_password(svc, chave)
                if val and str(val).strip():
                    return str(val).strip()
    except Exception as e:
        logger.debug("[PJEOFFICE_PIN] Falha ao ler keyring: %s", e)
    return None


def _encontrar_dialog_senha_pjeoffice() -> Optional[int]:
    """Retorna o HWND da janela visível `SunAwtDialog` ('Informe a senha') do PJeOffice."""
    if sys.platform != "win32":
        return None
    try:
        import psutil
    except ImportError:
        return None

    user32 = ctypes.windll.user32
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    encontrado: list[int] = []

    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        try:
            buf_cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, buf_cls, 128)
            if buf_cls.value != "SunAwtDialog":
                return True

            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf_txt = ctypes.create_unicode_buffer(n + 2)
            user32.GetWindowTextW(hwnd, buf_txt, n + 2)
            titulo = (buf_txt.value or "").strip().lower()
            if "informe a senha" not in titulo and "senha" not in titulo:
                return True

            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = psutil.Process(int(pid.value)).name().lower()
            if proc_name in _PROCS_PJEOFFICE:
                encontrado.append(int(hwnd))
                return False
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    return encontrado[0] if encontrado else None


def _send_unicode_text_e_enter(texto: str) -> int:
    """Envia texto via Win32 SendInput (KEYEVENTF_UNICODE) + VK_RETURN.

    Independe de layout de teclado (ABNT2/US) e CapsLock. Retorna o total de eventos
    aceitos pelo Windows (0 indica bloqueio UIPI, ex.: PJeOffice elevado como Admin).
    """
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002
    INPUT_KEYBOARD = 1
    VK_RETURN = 0x0D

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    extra = ctypes.pointer(wintypes.ULONG(0))
    eventos = []
    for ch in texto:
        code = ord(ch)
        eventos.append(INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, extra))))
        eventos.append(INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, extra))))

    eventos.append(INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=KEYBDINPUT(VK_RETURN, 0, 0, 0, extra))))
    eventos.append(INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=KEYBDINPUT(VK_RETURN, 0, KEYEVENTF_KEYUP, 0, extra))))

    arr = (INPUT * len(eventos))(*eventos)
    user32 = ctypes.windll.user32
    return int(user32.SendInput(len(eventos), ctypes.byref(arr), ctypes.sizeof(INPUT)))


def _preencher_dialog_hwnd(hwnd: int, pin: str, stop_event: threading.Event) -> bool:
    """Traz a dialog do PJeOffice para foco, clica no campo de senha e envia PIN + Enter (1 tentativa)."""
    user32 = ctypes.windll.user32
    SW_RESTORE = 9

    # Aguarda Swing renderizar o campo de senha
    if stop_event.wait(0.45):
        return False

    rect = wintypes.RECT()
    tem_rect = bool(user32.GetWindowRect(hwnd, ctypes.byref(rect)))

    try:
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass

    # Clique real dentro do JPasswordField (aprox. x=50%, y=66% da SunAwtDialog 'Informe a senha')
    if tem_rect and (rect.right - rect.left) > 100 and (rect.bottom - rect.top) > 80:
        cx = rect.left + (rect.right - rect.left) // 2
        cy = rect.top + int((rect.bottom - rect.top) * 0.66)
        try:
            import pyautogui
            pyautogui.click(cx, cy)
            logger.info("[PJEOFFICE_PIN] Clique de foco enviado em (%d, %d) dentro de rect=%s", cx, cy, [rect.left, rect.top, rect.right, rect.bottom])
        except Exception as e_clk:
            logger.warning("[PJEOFFICE_PIN] Falha no clique de foco: %s", e_clk)

    if stop_event.wait(0.20):
        return False

    fg_atual = int(user32.GetForegroundWindow())
    if fg_atual != int(hwnd) or not user32.IsWindowVisible(hwnd):
        logger.warning(
            "[PJEOFFICE_PIN][ABORT] Janela alvo nao esta em foco (fg=%d, alvo=%d) — "
            "abortando SendInput para nao digitar o PIN em janela alheia.",
            fg_atual,
            hwnd,
        )
        return False

    enviados = _send_unicode_text_e_enter(pin)
    logger.info(
        "[PJEOFFICE_PIN] SendInput concluído: eventos=%d/%d | fg=%d (alvo=%d)",
        enviados,
        (len(pin) + 1) * 2,
        fg_atual,
        hwnd,
    )
    if enviados == 0:
        logger.warning(
            "[PJEOFFICE_PIN][WARN] SendInput retornou 0 — provável bloqueio UIPI "
            "(PJeOffice rodando como Administrador em nível maior que o Python)."
        )
        return False

    # Confirma fechamento da dialog em até 4s
    limite = time.monotonic() + 4.0
    while time.monotonic() < limite:
        if not user32.IsWindowVisible(hwnd):
            logger.info("[PJEOFFICE_PIN] ✅ Dialog 'Informe a senha' preenchida e fechada.")
            return True
        if stop_event.wait(0.20):
            return False

    logger.warning(
        "[PJEOFFICE_PIN][WARN] Dialog 'Informe a senha' ainda visível após envio do PIN + Enter "
        "(sem retry automático para proteger o token)."
    )
    return False


def iniciar_watcher_pin_pjeoffice(timeout: float = 180.0) -> Optional[threading.Event]:
    """Inicia thread daemon que aguarda e preenche a dialog 'Informe a senha' do PJeOffice.

    Retorna o `threading.Event` para cancelar o watcher assim que a assinatura terminar,
    ou `None` se não houver `PJE_CERT_PIN` cadastrado no Windows Credential Manager.
    """
    if sys.platform != "win32":
        return None
    pin = obter_pin_pjeoffice()
    if not pin:
        return None

    stop_event = threading.Event()

    def _run() -> None:
        logger.info("[PJEOFFICE_PIN] Watcher ativo (timeout=%.0fs) aguardando dialog 'Informe a senha'...", timeout)
        limite = time.monotonic() + float(timeout)
        try:
            while not stop_event.is_set() and time.monotonic() < limite:
                hwnd = _encontrar_dialog_senha_pjeoffice()
                if hwnd:
                    logger.info("[PJEOFFICE_PIN] Dialog 'Informe a senha' detectada (hwnd=%d) — preenchendo...", hwnd)
                    _preencher_dialog_hwnd(hwnd, pin, stop_event)
                    # Encerra após 1 tentativa (nunca repete para não bloquear token/smartcard)
                    return
                stop_event.wait(0.25)
        finally:
            stop_event.set()

    t = threading.Thread(target=_run, name="pjeoffice-pin-watcher", daemon=True)
    t.start()
    return stop_event


def _cli() -> int:
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    if cmd == "salvar":
        import keyring
        pin = getpass.getpass("Digite o PIN/senha do certificado PJeOffice (não aparece na tela): ").strip()
        if not pin:
            print("[ERRO] PIN vazio — nada foi salvo.")
            return 1
        conf = getpass.getpass("Confirme o PIN/senha: ").strip()
        if pin != conf:
            print("[ERRO] Os valores não coincidem — nada foi salvo.")
            return 1
        keyring.set_password(SERVICO_KEYRING, CHAVE_PIN, pin)
        print(f"[OK] PIN salvo com segurança no Windows Credential Manager ({SERVICO_KEYRING}/{CHAVE_PIN}).")
        return 0

    if cmd == "testar":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
        pin = obter_pin_pjeoffice()
        if not pin:
            print(f"[ERRO] {SERVICO_KEYRING}/{CHAVE_PIN} não encontrado no keyring. Rode: py Fix/pjeoffice_pin.py salvar")
            return 1
        duracao = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
        ev = iniciar_watcher_pin_pjeoffice(timeout=duracao)
        if not ev:
            return 1
        print(f"[TESTE] Aguardando dialog 'Informe a senha' por até {duracao:.0f}s... (dispare uma assinatura agora)")
        try:
            ev.wait(duracao)
        except KeyboardInterrupt:
            ev.set()
        return 0

    print("Uso:\n  py Fix/pjeoffice_pin.py salvar\n  py Fix/pjeoffice_pin.py testar [segundos]")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
