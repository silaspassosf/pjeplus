"""Servidor MCP local (stdio JSON-RPC 2.0, zero dependencias externas) para PJePlus Memory.

Ferramentas expostas (Progressive Disclosure):
- mem_search: busca compacta (IDs + titulos + trilho)
- mem_timeline: janela temporal ao redor de uma observacao
- mem_get: detalhes completos por lista de IDs
- mem_save: salva descoberta/decisao ou fato de API
- mem_briefing: retorna o indice compacto de retomada atual
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from pje_mem.db import (  # noqa: E402
    VALID_TRACKS,
    add_observation,
    build_session_briefing,
    get_observations,
    get_timeline,
    list_api_facts,
    search_observations,
    upsert_api_fact,
    upsert_checkpoint,
)

SERVER_INFO = {"name": "pje-mem", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "mem_search",
        "description": "Busca compacta na memoria persistente do PJePlus (camada 1: retorna apenas IDs, trilhos e titulos).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Termos de busca (endpoint, erro, modulo, conceito)."},
                "track": {"type": "string", "enum": list(VALID_TRACKS)},
                "kind": {"type": "string"},
                "limit": {"type": "integer", "default": 12},
            },
        },
    },
    {
        "name": "mem_timeline",
        "description": "Mostra observacoes imediatamente antes e depois de um ID (camada 2).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "window": {"type": "integer", "default": 3},
            },
            "required": ["id"],
        },
    },
    {
        "name": "mem_get",
        "description": "Retorna o conteudo completo das observacoes selecionadas (camada 3).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ids": {"type": "array", "items": {"type": "integer"}},
            },
            "required": ["ids"],
        },
    },
    {
        "name": "mem_save",
        "description": "Grava nota/descoberta estruturada, fato de endpoint API ou checkpoint de trilho.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "track": {"type": "string", "enum": list(VALID_TRACKS), "default": "geral"},
                "title": {"type": "string"},
                "body": {"type": "string", "default": ""},
                "files": {"type": "array", "items": {"type": "string"}},
                "endpoint": {"type": "string", "description": "Opcional: registra tambem em api_facts."},
                "method": {"type": "string", "default": "GET"},
                "status_code": {"type": "integer", "default": 0},
                "next_step": {"type": "string", "description": "Opcional: atualiza checkpoint do trilho."},
            },
            "required": ["title"],
        },
    },
    {
        "name": "mem_briefing",
        "description": "Retorna o indice compacto de retomada atual e descobertas recentes de API/Probe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_facts": {"type": "boolean", "default": False},
            },
        },
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "mem_search":
        return search_observations(
            args.get("query", ""),
            track=args.get("track"),
            kind=args.get("kind"),
            limit=int(args.get("limit", 12)),
        )
    if name == "mem_timeline":
        return get_timeline(int(args["id"]), window=int(args.get("window", 3)))
    if name == "mem_get":
        return get_observations(args.get("ids") or [])
    if name == "mem_save":
        track = args.get("track", "geral")
        obs_id = add_observation(
            kind="note",
            track=track,
            title=args["title"],
            body=args.get("body", ""),
            files=args.get("files") or [],
        )
        if args.get("endpoint"):
            upsert_api_fact(
                method=args.get("method", "GET"),
                endpoint=args["endpoint"],
                status_code=int(args.get("status_code", 0)),
                summary=args["title"],
                payload_hint=args.get("body", "")[:500],
                track=track,
                source="mcp:mem_save",
            )
        if args.get("next_step"):
            upsert_checkpoint(track=track, status=args["title"], next_step=args["next_step"])
        return {"ok": True, "id": obs_id}
    if name == "mem_briefing":
        res: dict[str, Any] = {"briefing": build_session_briefing()}
        if args.get("include_facts"):
            res["api_facts"] = list_api_facts(limit=15)
        return res
    raise ValueError(f"Tool desconhecida: {name}")


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _handle_request(req: dict[str, Any]) -> None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return

    if method == "initialize":
        _send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            }
        )
        return

    if method == "tools/list":
        _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        return

    if method == "tools/call":
        try:
            data = _call_tool(params.get("name", ""), params.get("arguments") or {})
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    },
                }
            )
        except Exception as exc:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Erro: {exc}"}],
                        "isError": True,
                    },
                }
            )
        return

    if req_id is not None:
        _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Metodo nao suportado: {method}"}})


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        _handle_request(req)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
