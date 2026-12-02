"""Entrada unica para lifecycle hooks do Antigravity (.agents/hooks.json).

Eventos suportados:
- SessionStart: injeta indice compacto de retomada via injectSteps.systemMessage.
- PostToolUse: grava observacoes deterministas de edicoes, comandos, probes e erros.
- Stop: consolida o resumo da sessao atual no SQLite e atualiza last_briefing.md.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# Garante import quando invocado de .agents/ ou qualquer cwd
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from pje_mem.db import (  # noqa: E402
    REPO_ROOT,
    add_observation,
    build_session_briefing,
    connect,
    extract_endpoints,
    infer_track,
    upsert_api_fact,
    upsert_session,
)

_HTTP_STATUS_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[^\s\"']+)[^\n]{0,60}?\b([245]\d{2})\b")
_NOISY_CMD_PREFIXES = (
    "git status",
    "git branch",
    "git log",
    "git diff",
    "ls",
    "dir",
    "get-childitem",
    "test-path",
)


def _rel_path(path_str: str) -> str:
    if not path_str:
        return ""
    try:
        p = Path(path_str).resolve()
        return str(p.relative_to(REPO_ROOT)).replace("\\", "/")
    except Exception:
        return path_str.replace("\\", "/")


def _current_branch() -> str:
    try:
        res = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return (res.stdout or "main").strip() or "main"
    except Exception:
        return "main"


def handle_session_start(payload: dict[str, Any]) -> dict[str, Any]:
    briefing = build_session_briefing()
    if not briefing.strip():
        return {}
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": briefing,
                }
            }
        ]
    }


def handle_post_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") or {}
    error = str(payload.get("error") or "").strip()
    conv_id = str(payload.get("conversationId") or "")

    # Ignora ferramentas de memoria para nao gerar recursao/ruido
    if "pje_mem" in json.dumps(args, ensure_ascii=False):
        return {}

    if tool_name in ("edit_file", "write_file"):
        path = _rel_path(str(args.get("Path") or args.get("path") or ""))
        if not path or ".agents/mem/" in path:
            return {}
        track = infer_track(path, [path])
        kind = "error" if error else "edit"
        title = f"{'Erro ao editar' if error else 'Editado'} {path}"
        body = error if error else f"tool={tool_name} path={path}"
        add_observation(
            kind=kind,
            title=title,
            body=body,
            track=track,
            conversation_id=conv_id,
            files=[path],
            meta={"tool": tool_name, "stepIdx": payload.get("stepIdx")},
        )
        return {}

    if tool_name == "run_command":
        cmd = str(args.get("CommandLine") or args.get("command") or "").strip()
        if not cmd:
            return {}
        cmd_low = cmd.lower()
        is_noisy = any(cmd_low.startswith(p) for p in _NOISY_CMD_PREFIXES)
        if is_noisy and not error:
            return {}

        if "cdp_lab" in cmd_low or "probe" in cmd_low:
            kind = "probe"
        elif "git commit" in cmd_low or "git push" in cmd_low:
            kind = "commit"
        elif error:
            kind = "error"
        elif any(k in cmd_low for k in ("pw.py", "check_pw.py", "node --check", "py_compile", "pytest")):
            kind = "command"
        else:
            # Captura apenas comandos relevantes para manter o banco limpo
            return {}

        track = infer_track(cmd)
        endpoints = extract_endpoints(cmd)
        short_cmd = cmd.splitlines()[0][:140]
        title = f"{'[ERRO] ' if error else ''}{short_cmd}"
        body = f"cmd: {cmd}\nerror: {error}" if error else f"cmd: {cmd}"
        add_observation(
            kind=kind,
            title=title,
            body=body,
            track=track,
            conversation_id=conv_id,
            endpoints=endpoints,
            meta={"tool": tool_name, "stepIdx": payload.get("stepIdx"), "has_error": bool(error)},
        )

        # Se houver padrao HTTP explicito no comando/erro, salva como api_fact
        for method, ep, code in _HTTP_STATUS_RE.findall(body):
            upsert_api_fact(
                method=method,
                endpoint=ep,
                status_code=int(code),
                summary=short_cmd,
                track=track,
                source="hook:PostToolUse",
            )
        return {}

    return {}


def handle_stop(payload: dict[str, Any]) -> dict[str, Any]:
    conv_id = str(payload.get("conversationId") or "")
    if not conv_id:
        return {}

    with connect() as conn:
        rows = conn.execute(
            "SELECT kind, track, title, files FROM observations WHERE conversation_id = ? ORDER BY id ASC",
            (conv_id,),
        ).fetchall()

    if not rows:
        return {}

    tracks: set[str] = set()
    files: set[str] = set()
    commits: list[str] = []
    cmds = 0
    errs = 0
    highlights: list[str] = []

    for r in rows:
        tracks.add(r["track"])
        for f in json.loads(r["files"] or "[]"):
            files.add(f)
        if r["kind"] in ("command", "probe", "commit"):
            cmds += 1
        if r["kind"] == "error":
            errs += 1
        if r["kind"] == "commit":
            commits.append(r["title"])
        if len(highlights) < 5:
            highlights.append(r["title"])

    last_input = str(payload.get("lastUserInput") or "").strip().splitlines()[0][:140] if payload.get("lastUserInput") else ""
    parts = []
    if last_input:
        parts.append(f"Pedido: {last_input}")
    if files:
        parts.append(f"Arquivos ({len(files)}): {', '.join(sorted(files)[:6])}")
    if errs:
        parts.append(f"Erros: {errs}")
    if highlights and not last_input:
        parts.append("Acoes: " + " | ".join(highlights[:3]))
    summary = " ; ".join(parts) or f"{len(rows)} observacoes registradas"

    upsert_session(
        conversation_id=conv_id,
        branch=_current_branch(),
        tracks=sorted(tracks),
        summary=summary,
        files_touched=sorted(files),
        commands_count=cmds,
        errors_count=errs,
        commits=commits,
    )
    build_session_briefing()
    return {}


def main() -> int:
    raw = sys.stdin.read().strip()
    try:
        payload = json.loads(raw) if raw else {}
    except Exception:
        payload = {}

    event = str(payload.get("hookEventName") or (sys.argv[1] if len(sys.argv) > 1 else ""))
    try:
        if event == "SessionStart":
            out = handle_session_start(payload)
        elif event == "PostToolUse":
            out = handle_post_tool_use(payload)
        elif event == "Stop":
            out = handle_stop(payload)
        else:
            out = {}
    except Exception:
        # Nunca quebrar o loop do agente por erro interno no hook de memoria
        out = {}

    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
