"""CLI de Progressive Disclosure para a memoria persistente do PJePlus."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from pje_mem.db import (  # noqa: E402
    VALID_TRACKS,
    add_observation,
    build_session_briefing,
    connect,
    get_observations,
    get_timeline,
    list_api_facts,
    search_observations,
    upsert_api_fact,
    upsert_checkpoint,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pje_mem", description="Memoria persistente do PJePlus")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="Busca compacta (camada 1 - indice)")
    p_search.add_argument("query", nargs="?", default="")
    p_search.add_argument("--track", choices=VALID_TRACKS, default=None)
    p_search.add_argument("--kind", default=None)
    p_search.add_argument("--limit", type=int, default=12)

    p_tl = sub.add_parser("timeline", help="Janela ao redor de uma observacao (camada 2)")
    p_tl.add_argument("id", type=int)
    p_tl.add_argument("--window", type=int, default=3)

    p_get = sub.add_parser("get", help="Detalhes completos por ID (camada 3)")
    p_get.add_argument("ids", nargs="+", type=int)

    p_save = sub.add_parser("save", help="Salva nota/descoberta estruturada")
    p_save.add_argument("--track", choices=VALID_TRACKS, default="geral")
    p_save.add_argument("--kind", default="note")
    p_save.add_argument("--title", required=True)
    p_save.add_argument("--body", default="")
    p_save.add_argument("--files", nargs="*", default=[])
    p_save.add_argument("--endpoints", nargs="*", default=None)

    p_fact = sub.add_parser("fact", help="Salva ou lista descobertas de endpoint/API")
    p_fact.add_argument("--list", action="store_true")
    p_fact.add_argument("--track", choices=VALID_TRACKS, default=None)
    p_fact.add_argument("--method", default="GET")
    p_fact.add_argument("--endpoint", default="")
    p_fact.add_argument("--status", type=int, default=0)
    p_fact.add_argument("--summary", default="")
    p_fact.add_argument("--payload", default="")
    p_fact.add_argument("--source", default="manual")

    p_cp = sub.add_parser("checkpoint", help="Atualiza checkpoint de um trilho")
    p_cp.add_argument("--track", choices=VALID_TRACKS, required=True)
    p_cp.add_argument("--status", required=True)
    p_cp.add_argument("--next", dest="next_step", default="")
    p_cp.add_argument("--sha", default="")

    sub.add_parser("briefing", help="Imprime o briefing de retomada atual")
    sub.add_parser("stats", help="Mostra contagem de registros no banco")

    args = parser.parse_args(argv)

    if args.cmd == "search":
        rows = search_observations(args.query, track=args.track, kind=args.kind, limit=args.limit)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "timeline":
        rows = get_timeline(args.id, window=args.window)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "get":
        rows = get_observations(args.ids)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "save":
        obs_id = add_observation(
            kind=args.kind,
            track=args.track,
            title=args.title,
            body=args.body,
            files=args.files,
            endpoints=args.endpoints,
        )
        print(json.dumps({"ok": True, "id": obs_id}, ensure_ascii=False))
        return 0

    if args.cmd == "fact":
        if args.list or not args.endpoint:
            print(json.dumps(list_api_facts(track=args.track), ensure_ascii=False, indent=2))
            return 0
        upsert_api_fact(
            method=args.method,
            endpoint=args.endpoint,
            status_code=args.status,
            summary=args.summary or args.endpoint,
            payload_hint=args.payload,
            track=args.track or "api-pw",
            source=args.source,
        )
        print(json.dumps({"ok": True, "endpoint": args.endpoint}, ensure_ascii=False))
        return 0

    if args.cmd == "checkpoint":
        upsert_checkpoint(
            track=args.track,
            status=args.status,
            next_step=args.next_step,
            ref_sha=args.sha,
        )
        build_session_briefing()
        print(json.dumps({"ok": True, "track": args.track}, ensure_ascii=False))
        return 0

    if args.cmd == "briefing":
        print(build_session_briefing())
        return 0

    if args.cmd == "stats":
        with connect() as conn:
            data = {
                "observations": conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0],
                "sessions": conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
                "api_facts": conn.execute("SELECT COUNT(*) FROM api_facts").fetchone()[0],
                "checkpoints": conn.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0],
                "by_track": {
                    r["track"]: r["n"]
                    for r in conn.execute("SELECT track, COUNT(*) AS n FROM observations GROUP BY track")
                },
            }
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
