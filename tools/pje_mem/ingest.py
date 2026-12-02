"""Seed inicial / ingestao idempotente de git log e logs recentes do PJePlus."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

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
    upsert_checkpoint,
)

_HTTP_LOG_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(?:https?://[^\s/]+)?(/[^\s\"']+)[^\n]{0,80}?\b([245]\d{2})\b")
_ERROR_LINE_RE = re.compile(r"(ERROR|ERRO|Traceback|Exception|TimeoutError|HTTP\s+[45]\d{2})", re.IGNORECASE)


def _already_ingested(conn, key: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM observations WHERE meta LIKE ? LIMIT 1",
        (f'%"ingest_key": "{key}"%',),
    ).fetchone()
    return row is not None


def ingest_git_commits(limit: int = 40) -> int:
    res = subprocess.run(
        ["git", "log", f"-n{limit}", "--date=iso-strict", "--pretty=format:%H|%h|%ad|%s", "--name-only"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        check=False,
    )
    if res.returncode != 0:
        return 0

    blocks = [b.strip() for b in res.stdout.split("\n\n") if b.strip()]
    inserted = 0
    latest_by_track: dict[str, tuple[str, str]] = {}

    with connect() as conn:
        for block in reversed(blocks):
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if not lines or "|" not in lines[0]:
                continue
            parts = lines[0].split("|", 3)
            if len(parts) < 4:
                continue
            full_sha, short_sha, iso_date, subject = parts
            files = lines[1:15]
            track = infer_track(subject, files)
            latest_by_track[track] = (short_sha, subject)

            key = f"git:{full_sha}"
            if _already_ingested(conn, key):
                continue

            body = f"commit {short_sha} ({iso_date})\narquivos: {', '.join(files)}"
            add_observation(
                kind="commit",
                track=track,
                title=f"{short_sha} {subject}",
                body=body,
                files=files,
                created_at=iso_date,
                meta={"ingest_key": key, "sha": short_sha},
            )
            inserted += 1

    # Inicializa checkpoints dos 3 trilhos principais com o estado mais recente do git
    defaults = {
        "api-pw": "Migracao progressiva dos fluxos pw.py para camada REST/API",
        "probe-cdp": "Validacao real de DOM/API via tools/cdp_lab.py (Firefox BiDi :9222)",
        "pjeactions": "Evolucao modular do pjeactions/autoactions com bump + SHA pinado",
    }
    for track, fallback in defaults.items():
        sha, subj = latest_by_track.get(track, ("", fallback))
        upsert_checkpoint(track=track, status=subj, ref_sha=sha)

    return inserted


def ingest_recent_logs(max_files: int = 8) -> int:
    candidates: list[Path] = []
    for folder in ("logs_execucao", "logs"):
        d = REPO_ROOT / folder
        if d.is_dir():
            candidates.extend(p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in (".log", ".txt", ".json"))
    p2b = REPO_ROOT / "p2b_log.txt"
    if p2b.is_file():
        candidates.append(p2b)

    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    candidates = candidates[:max_files]

    inserted = 0
    with connect() as conn:
        for path in candidates:
            rel = str(path.relative_to(REPO_ROOT)).replace("\\", "/")
            mtime = int(path.stat().st_mtime)
            key = f"log:{rel}:{mtime}"
            if _already_ingested(conn, key):
                continue

            try:
                raw = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue

            tail = raw[-12000:]
            err_lines = [ln.strip()[:180] for ln in tail.splitlines() if _ERROR_LINE_RE.search(ln)][-10:]
            endpoints = extract_endpoints(tail)

            for method, ep, code in _HTTP_LOG_RE.findall(tail)[:8]:
                upsert_api_fact(
                    method=method,
                    endpoint=ep,
                    status_code=int(code),
                    summary=f"Capturado em {rel}",
                    track=infer_track(rel + " " + ep, [rel]),
                    source=f"log:{rel}",
                )

            if not err_lines and not endpoints:
                continue

            summary_lines = err_lines[:6] if err_lines else [f"Endpoints: {', '.join(endpoints[:6])}"]
            add_observation(
                kind="log",
                track=infer_track(rel + "\n" + "\n".join(summary_lines), [rel]),
                title=f"Log recente: {rel} ({len(err_lines)} alertas, {len(endpoints)} endpoints)",
                body="\n".join(summary_lines),
                files=[rel],
                endpoints=endpoints,
                meta={"ingest_key": key, "mtime": mtime},
            )
            inserted += 1

    return inserted


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingestao inicial de git log e logs no PJePlus Memory")
    parser.add_argument("--commits", type=int, default=40)
    parser.add_argument("--logs", type=int, default=8)
    args = parser.parse_args()

    n_git = ingest_git_commits(limit=args.commits)
    n_logs = ingest_recent_logs(max_files=args.logs)
    build_session_briefing()
    print(json.dumps({"ingested_commits": n_git, "ingested_logs": n_logs}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
