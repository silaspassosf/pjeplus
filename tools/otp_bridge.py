"""tools/otp_bridge.py — Micro-servidor HTTP local (127.0.0.1) para fornecer códigos TOTP do Windows Credential Manager (keyring) ao Tampermonkey (Script/modules/atalhos/otp.js).

Nunca expõe o segredo Base32 — retorna apenas o código TOTP de 6 dígitos e o tempo restante.

Uso:
    py tools/otp_bridge.py              # roda em 127.0.0.1:8765
    pyw tools/otp_bridge.py             # roda em segundo plano sem janela de console
    py tools/otp_bridge.py --port 8765
"""
import argparse
import base64
import hmac
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from Fix.sessao import obter_credencial, obter_totp_pje, obter_totp_sisbajud

DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 8765

_ALLOWED_EXACT_HOSTS = frozenset({
    'sso.cloud.pje.jus.br',
    'sisbajud.pdpj.jus.br',
    'sisbajud.cnj.jus.br',
})

_ALLOWED_HOST_PATTERNS = (
    re.compile(r'^pje[a-z0-9-]*(?:\.[a-z0-9-]+)*\.jus\.br$'),
    re.compile(r'^alvaraeletronico[a-z0-9-]*(?:\.[a-z0-9-]+)*\.jus\.br$'),
    re.compile(r'^siscondj[a-z0-9-]*(?:\.[a-z0-9-]+)*\.jus\.br$'),
)


def _origin_permitida(origin: Optional[str]) -> bool:
    """Valida se o header Origin pertence à allowlist estrita de domínios HTTPS judiciais."""
    if not origin:
        return True
    try:
        parsed = urlparse(origin.strip())
    except Exception:
        return False
    if parsed.scheme != 'https':
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path not in ('', '/') or parsed.params or parsed.query or parsed.fragment:
        return False
    host = (parsed.hostname or '').lower().rstrip('.')
    if not host:
        return False
    if host in _ALLOWED_EXACT_HOSTS:
        return True
    return any(pat.fullmatch(host) for pat in _ALLOWED_HOST_PATTERNS)


def _resolver_bridge_token(cli_token: Optional[str] = None) -> str:
    """Resolve token opcional via --token, PJEPLUS_BRIDGE_TOKEN ou keyring (pjeplus/BRIDGE_TOKEN)."""
    if cli_token is not None and cli_token.strip():
        return cli_token.strip()
    env_token = os.environ.get('PJEPLUS_BRIDGE_TOKEN', '').strip()
    if env_token:
        return env_token
    try:
        kr_token = obter_credencial('BRIDGE_TOKEN', servicos=('pjeplus',))
        if kr_token and str(kr_token).strip():
            return str(kr_token).strip()
    except Exception:
        pass
    return ''


class OtpBridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def _obter_origin_validada(self):
        """Retorna (autorizado: bool, origin_echo: Optional[str])."""
        origin = self.headers.get('Origin')
        if not origin:
            return True, None
        origin_clean = origin.strip()
        if _origin_permitida(origin_clean):
            return True, origin_clean
        return False, None

    def _responder_json(self, status: int, payload: dict, origin_echo: Optional[str] = None):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if origin_echo:
            self.send_header('Access-Control-Allow-Origin', origin_echo)
            self.send_header('Vary', 'Origin')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _verificar_token(self) -> bool:
        expected = getattr(self.server, 'bridge_token', '') or ''
        if not expected:
            return True
        recebido = (self.headers.get('X-PjePlus-Token') or '').strip()
        if not recebido:
            return False
        return hmac.compare_digest(recebido, expected)

    def do_OPTIONS(self):
        ok_origin, origin_echo = self._obter_origin_validada()
        if not ok_origin:
            self._responder_json(403, {'ok': False, 'erro': 'Origin não autorizada'})
            return
        self.send_response(204)
        if origin_echo:
            self.send_header('Access-Control-Allow-Origin', origin_echo)
            self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-PjePlus-Token')
        self.end_headers()

    def do_GET(self):
        ok_origin, origin_echo = self._obter_origin_validada()
        if not ok_origin:
            self._responder_json(403, {'ok': False, 'erro': 'Origin não autorizada'})
            return

        rota = (self.path or '').split('?')[0].rstrip('/')
        if rota == '/health':
            self._responder_json(200, {'ok': True}, origin_echo=origin_echo)
            return

        if not self._verificar_token():
            self._responder_json(401, {'ok': False, 'erro': 'Token ausente ou inválido'}, origin_echo=origin_echo)
            return

        if rota in ('/otp/pje', '/otp/sisb'):
            tipo = 'sisb' if rota.endswith('/sisb') else 'pje'
            codigo = obter_totp_sisbajud() if tipo == 'sisb' else obter_totp_pje()
            if not codigo:
                self._responder_json(
                    404,
                    {'ok': False, 'tipo': tipo, 'erro': f'Chave TOTP ({tipo.upper()}) não encontrada no keyring'},
                    origin_echo=origin_echo,
                )
                return
            restante = 30 - (int(time.time()) % 30)
            self._responder_json(
                200,
                {'ok': True, 'tipo': tipo, 'codigo': codigo, 'restante': restante, 'origem': 'keyring'},
                origin_echo=origin_echo,
            )
            return

        if rota == '/cred/sisb-senha':
            senha = obter_credencial(
                'SISB_SENHA',
                servicos=('pjeplus', 'pje', 'sisbajud', 'SISB'),
                aliases=('PJE_SENHA', 'PJE_PASSWORD', 'BP_PASS', 'SENHA', 'PASSWORD'),
            )
            if not senha:
                self._responder_json(
                    404,
                    {'ok': False, 'erro': 'Credencial de senha SISBAJUD/PJe não encontrada no keyring'},
                    origin_echo=origin_echo,
                )
                return
            self._responder_json(200, {'ok': True, 'senha': senha, 'origem': 'keyring'}, origin_echo=origin_echo)
            return

        if rota == '/downloads/pdf':
            qs = parse_qs(urlparse(self.path or '').query)
            proc_raw = (qs.get('processo') or [''])[0].strip()
            proc_dig = re.sub(r'\D+', '', proc_raw)
            if len(proc_dig) < 20:
                self._responder_json(
                    400,
                    {'ok': False, 'erro': 'Informe o número completo do processo (20 dígitos)'},
                    origin_echo=origin_echo,
                )
                return
            downloads_dir = os.path.join(os.path.expanduser('~'), 'Downloads')
            if not os.path.isdir(downloads_dir):
                self._responder_json(
                    200,
                    {'ok': True, 'encontrado': False, 'erro': 'Pasta Downloads não encontrada'},
                    origin_echo=origin_echo,
                )
                return
            try:
                entradas = []
                for nome in os.listdir(downloads_dir):
                    if not nome.lower().endswith('.pdf'):
                        continue
                    caminho = os.path.join(downloads_dir, nome)
                    if not os.path.isfile(caminho):
                        continue
                    st = os.stat(caminho)
                    entradas.append((st.st_mtime, st.st_size, nome, caminho))
                entradas.sort(key=lambda x: x[0], reverse=True)
                alvo = None
                for mtime, size, nome, caminho in entradas[:80]:
                    nome_dig = re.sub(r'\D+', '', nome)
                    if (proc_raw and proc_raw in nome) or (proc_dig in nome_dig):
                        alvo = (mtime, size, nome, caminho)
                        break
                if not alvo:
                    self._responder_json(200, {'ok': True, 'encontrado': False}, origin_echo=origin_echo)
                    return
                mtime, size, nome, caminho = alvo
                if size > 30 * 1024 * 1024:
                    self._responder_json(413, {'ok': False, 'erro': 'PDF excede 30 MB'}, origin_echo=origin_echo)
                    return
                with open(caminho, 'rb') as f:
                    b64 = base64.b64encode(f.read()).decode('ascii')
                self._responder_json(
                    200,
                    {
                        'ok': True,
                        'encontrado': True,
                        'arquivo': {
                            'nome': nome,
                            'tamanho': size,
                            'mtime': mtime,
                            'base64': b64,
                        },
                    },
                    origin_echo=origin_echo,
                )
            except Exception as exc:
                self._responder_json(500, {'ok': False, 'erro': str(exc)}, origin_echo=origin_echo)
            return

        self._responder_json(404, {'ok': False, 'erro': 'Rota não encontrada'}, origin_echo=origin_echo)


def instalar_startup(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    """Cria launcher .vbs no Startup do Windows para iniciar o bridge sem janela."""
    startup_dir = os.path.join(
        os.environ.get('APPDATA', ''),
        'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Startup',
    )
    os.makedirs(startup_dir, exist_ok=True)
    vbs_path = os.path.join(startup_dir, 'PJePlus_OTP_Bridge.vbs')
    script_path = os.path.abspath(__file__)
    pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    if not os.path.exists(pyw):
        pyw = 'pyw'
    cmd = f'"{pyw}" "{script_path}" --host {host} --port {port}'
    vbs = (
        'Set sh = CreateObject("WScript.Shell")\n'
        f'sh.Run "{cmd.replace(chr(34), chr(34) * 2)}", 0, False\n'
    )
    with open(vbs_path, 'w', encoding='utf-8') as f:
        f.write(vbs)
    return vbs_path


def main():
    parser = argparse.ArgumentParser(description='Bridge local keyring -> TOTP para Tampermonkey')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--token', default=None,
                        help='Token opcional exigido via header X-PjePlus-Token (ou PJEPLUS_BRIDGE_TOKEN / keyring)')
    parser.add_argument('--instalar-startup', action='store_true',
                        help='Instala inicialização automática (sem janela) no Startup do Windows')
    args = parser.parse_args()

    if args.instalar_startup:
        caminho = instalar_startup(args.host, args.port)
        print(f'[otp_bridge] Startup instalado: {caminho}')
        return

    bridge_token = _resolver_bridge_token(args.token)

    try:
        srv = ThreadingHTTPServer((args.host, args.port), OtpBridgeHandler)
        srv.bridge_token = bridge_token
    except OSError as e:
        if getattr(e, 'winerror', None) in (10048, 10013) or getattr(e, 'errno', None) in (98, 48):
            print(f'[otp_bridge] Já está em execução em http://{args.host}:{args.port}')
            return
        raise

    modo_token = 'com token X-PjePlus-Token' if bridge_token else 'Origin allowlist ativa'
    print(f'[otp_bridge] Escutando em http://{args.host}:{args.port} (keyring -> TOTP, {modo_token})')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == '__main__':
    main()
