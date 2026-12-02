"""Camada SQLite + FTS5 para memoria persistente do PJePlus."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MEM_DIR = REPO_ROOT / ".agents" / "mem"
DB_PATH = MEM_DIR / "pjeplus.db"
BRIEFING_PATH = MEM_DIR / "last_briefing.md"

VALID_TRACKS = ("api-pw", "probe-cdp", "pjeactions", "geral")

_ENDPOINT_RE = re.compile(
    r"(?:/(?:pje-[a-z0-9_-]+|pjekz|comunicacoesprocessuais|api)/[A-Za-z0-9_./{}-]{2,120})"
)

_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS sessions (
    conversation_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    branch TEXT DEFAULT 'main',
    tracks TEXT DEFAULT '[]',
    summary TEXT DEFAULT '',
    files_touched TEXT DEFAULT '[]',
    commands_count INTEGER DEFAULT 0,
    errors_count INTEGER DEFAULT 0,
    commits TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    conversation_id TEXT DEFAULT '',
    kind TEXT NOT NULL,
    track TEXT NOT NULL DEFAULT 'geral',
    title TEXT NOT NULL,
    body TEXT DEFAULT '',
    files TEXT DEFAULT '[]',
    endpoints TEXT DEFAULT '[]',
    meta TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_obs_created ON observations(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_obs_track ON observations(track);
CREATE INDEX IF NOT EXISTS idx_obs_conv ON observations(conversation_id);

CREATE VIRTUAL TABLE IF NOT EXISTS observations_fts USING fts5(
    title,
    body,
    track,
    kind,
    files,
    endpoints,
    content='observations',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS obs_ai AFTER INSERT ON observations BEGIN
    INSERT INTO observations_fts(rowid, title, body, track, kind, files, endpoints)
    VALUES (new.id, new.title, new.body, new.track, new.kind, new.files, new.endpoints);
END;

CREATE TRIGGER IF NOT EXISTS obs_ad AFTER DELETE ON observations BEGIN
    INSERT INTO observations_fts(observations_fts, rowid, title, body, track, kind, files, endpoints)
    VALUES ('delete', old.id, old.title, old.body, old.track, old.kind, old.files, old.endpoints);
END;

CREATE TRIGGER IF NOT EXISTS obs_au AFTER UPDATE ON observations BEGIN
    INSERT INTO observations_fts(observations_fts, rowid, title, body, track, kind, files, endpoints)
    VALUES ('delete', old.id, old.title, old.body, old.track, old.kind, old.files, old.endpoints);
    INSERT INTO observations_fts(rowid, title, body, track, kind, files, endpoints)
    VALUES (new.id, new.title, new.body, new.track, new.kind, new.files, new.endpoints);
END;

CREATE TABLE IF NOT EXISTS api_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    updated_at TEXT NOT NULL,
    track TEXT NOT NULL DEFAULT 'api-pw',
    method TEXT NOT NULL DEFAULT 'GET',
    endpoint TEXT NOT NULL,
    status_code INTEGER DEFAULT 0,
    summary TEXT NOT NULL,
    payload_hint TEXT DEFAULT '',
    source TEXT DEFAULT '',
    UNIQUE(method, endpoint)
);

CREATE TABLE IF NOT EXISTS checkpoints (
    track TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    next_step TEXT DEFAULT '',
    ref_sha TEXT DEFAULT ''
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db_path() -> Path:
    custom = os.environ.get("PJE_MEM_DB")
    return Path(custom) if custom else DB_PATH


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA_SQL)
    return conn


def infer_track(text: str = "", files: list[str] | None = None) -> str:
    blob = f"{text} {' '.join(files or [])}".lower()
    if any(
        k in blob
        for k in (
            "pjeactions",
            "autoactions",
            "pjetools",
            "script/",
            ".user.js",
            "ato agrupado",
            "rascunho",
            "limpar rascunhos",
        )
    ):
        return "pjeactions"
    if any(
        k in blob
        for k in (
            "cdp_lab",
            "probe",
            "9222",
            "bidi",
            "dom --html",
            "logs_execucao",
            "p2b_log",
            "bookmarklet",
        )
    ):
        return "probe-cdp"
    if any(
        k in blob
        for k in (
            "pw.py",
            "variaveis",
            "pjeapiclient",
            "pje-comum-api",
            "pje-gigs-api",
            "mandado/",
            "prazo/",
            "pec/",
            "bianca/",
            "peticao/",
            "sisb/",
            "api/",
            "atos/",
            "fix/",
            "play/",
        )
    ):
        return "api-pw"
    return "geral"


def extract_endpoints(text: str) -> list[str]:
    if not text:
        return []
    found = []
    seen = set()
    for match in _ENDPOINT_RE.findall(text):
        cleaned = match.rstrip(".,;:)'\"`")
        if cleaned not in seen:
            seen.add(cleaned)
            found.append(cleaned)
    return found[:12]


def add_observation(
    *,
    kind: str,
    title: str,
    body: str = "",
    track: str | None = None,
    conversation_id: str = "",
    files: list[str] | None = None,
    endpoints: list[str] | None = None,
    meta: dict[str, Any] | None = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> int:
    files_list = [str(f).replace("\\", "/") for f in (files or []) if f]
    ep_list = endpoints if endpoints is not None else extract_endpoints(f"{title}\n{body}")
    resolved_track = track if track in VALID_TRACKS else infer_track(f"{title}\n{body}", files_list)
    ts = created_at or utc_now()
    with connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO observations
                (created_at, conversation_id, kind, track, title, body, files, endpoints, meta)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                conversation_id,
                kind,
                resolved_track,
                title[:300],
                body[:4000],
                json.dumps(files_list, ensure_ascii=False),
                json.dumps(ep_list, ensure_ascii=False),
                json.dumps(meta or {}, ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid)


def upsert_api_fact(
    *,
    endpoint: str,
    summary: str,
    method: str = "GET",
    status_code: int = 0,
    payload_hint: str = "",
    track: str = "api-pw",
    source: str = "",
    db_path: Path | None = None,
) -> None:
    resolved_track = track if track in VALID_TRACKS else "api-pw"
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO api_facts
                (updated_at, track, method, endpoint, status_code, summary, payload_hint, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(method, endpoint) DO UPDATE SET
                updated_at = excluded.updated_at,
                track = excluded.track,
                status_code = CASE WHEN excluded.status_code != 0 THEN excluded.status_code ELSE api_facts.status_code END,
                summary = excluded.summary,
                payload_hint = CASE WHEN excluded.payload_hint != '' THEN excluded.payload_hint ELSE api_facts.payload_hint END,
                source = CASE WHEN excluded.source != '' THEN excluded.source ELSE api_facts.source END
            """,
            (
                utc_now(),
                resolved_track,
                method.upper(),
                endpoint.strip(),
                int(status_code or 0),
                summary[:400],
                payload_hint[:1000],
                source[:200],
            ),
        )


def upsert_checkpoint(
    *,
    track: str,
    status: str,
    next_step: str = "",
    ref_sha: str = "",
    db_path: Path | None = None,
) -> None:
    resolved_track = track if track in VALID_TRACKS else "geral"
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO checkpoints (track, updated_at, status, next_step, ref_sha)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(track) DO UPDATE SET
                updated_at = excluded.updated_at,
                status = excluded.status,
                next_step = excluded.next_step,
                ref_sha = CASE WHEN excluded.ref_sha != '' THEN excluded.ref_sha ELSE checkpoints.ref_sha END
            """,
            (resolved_track, utc_now(), status[:400], next_step[:400], ref_sha[:40]),
        )


def upsert_session(
    *,
    conversation_id: str,
    branch: str = "main",
    tracks: list[str] | None = None,
    summary: str = "",
    files_touched: list[str] | None = None,
    commands_count: int = 0,
    errors_count: int = 0,
    commits: list[str] | None = None,
    db_path: Path | None = None,
) -> None:
    if not conversation_id:
        return
    ts = utc_now()
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sessions
                (conversation_id, started_at, updated_at, branch, tracks, summary,
                 files_touched, commands_count, errors_count, commits)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
                updated_at = excluded.updated_at,
                branch = excluded.branch,
                tracks = excluded.tracks,
                summary = excluded.summary,
                files_touched = excluded.files_touched,
                commands_count = excluded.commands_count,
                errors_count = excluded.errors_count,
                commits = excluded.commits
            """,
            (
                conversation_id,
                ts,
                ts,
                branch,
                json.dumps(sorted(set(tracks or [])), ensure_ascii=False),
                summary[:1200],
                json.dumps(sorted(set(files_touched or []))[:40], ensure_ascii=False),
                int(commands_count),
                int(errors_count),
                json.dumps((commits or [])[:15], ensure_ascii=False),
            ),
        )


def search_observations(
    query: str = "",
    *,
    track: str | None = None,
    kind: str | None = None,
    limit: int = 12,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 12), 50))
    filters = []
    params: list[Any] = []
    if track and track in VALID_TRACKS:
        filters.append("o.track = ?")
        params.append(track)
    if kind:
        filters.append("o.kind = ?")
        params.append(kind)

    with connect(db_path) as conn:
        rows: list[sqlite3.Row] = []
        q = (query or "").strip()
        if q:
            where = (" AND " + " AND ".join(filters)) if filters else ""
            try:
                fts_q = " ".join(f'"{tok}"' for tok in re.findall(r"[A-Za-z0-9_./:-]+", q)[:8])
                if fts_q:
                    rows = conn.execute(
                        f"""
                        SELECT o.id, o.created_at, o.track, o.kind, o.title, o.files, o.endpoints
                        FROM observations_fts f
                        JOIN observations o ON o.id = f.rowid
                        WHERE observations_fts MATCH ? {where}
                        ORDER BY bm25(observations_fts), o.id DESC
                        LIMIT ?
                        """,
                        [fts_q, *params, limit],
                    ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                like = f"%{q}%"
                rows = conn.execute(
                    f"""
                    SELECT o.id, o.created_at, o.track, o.kind, o.title, o.files, o.endpoints
                    FROM observations o
                    WHERE (o.title LIKE ? OR o.body LIKE ? OR o.files LIKE ? OR o.endpoints LIKE ?)
                    {where}
                    ORDER BY o.id DESC
                    LIMIT ?
                    """,
                    [like, like, like, like, *params, limit],
                ).fetchall()
        else:
            where = ("WHERE " + " AND ".join(filters)) if filters else ""
            rows = conn.execute(
                f"""
                SELECT o.id, o.created_at, o.track, o.kind, o.title, o.files, o.endpoints
                FROM observations o
                {where}
                ORDER BY o.id DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()

    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "track": r["track"],
            "kind": r["kind"],
            "title": r["title"],
            "files": json.loads(r["files"] or "[]"),
            "endpoints": json.loads(r["endpoints"] or "[]"),
        }
        for r in rows
    ]


def get_timeline(obs_id: int, window: int = 3, db_path: Path | None = None) -> list[dict[str, Any]]:
    window = max(1, min(int(window or 3), 10))
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, conversation_id, track, kind, title
            FROM observations
            WHERE id BETWEEN ? AND ?
            ORDER BY id ASC
            """,
            (obs_id - window, obs_id + window),
        ).fetchall()
    return [dict(r) for r in rows]


def get_observations(ids: list[int], db_path: Path | None = None) -> list[dict[str, Any]]:
    clean_ids = [int(i) for i in ids if str(i).isdigit()][:20]
    if not clean_ids:
        return []
    placeholders = ",".join("?" for _ in clean_ids)
    with connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM observations WHERE id IN ({placeholders}) ORDER BY id ASC",
            clean_ids,
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["files"] = json.loads(item.get("files") or "[]")
        item["endpoints"] = json.loads(item.get("endpoints") or "[]")
        item["meta"] = json.loads(item.get("meta") or "{}")
        out.append(item)
    return out


def list_api_facts(track: str | None = None, limit: int = 12, db_path: Path | None = None) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        if track and track in VALID_TRACKS:
            rows = conn.execute(
                "SELECT * FROM api_facts WHERE track = ? ORDER BY updated_at DESC LIMIT ?",
                (track, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM api_facts ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(r) for r in rows]


def _recent_git_commits(limit: int = 5) -> list[str]:
    try:
        res = subprocess.run(
            ["git", "log", f"-n{limit}", "--oneline"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0:
            return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    except Exception:
        pass
    return []


def build_session_briefing(max_chars: int = 2400, db_path: Path | None = None) -> str:
    """Monta indice compacto (~400-600 tokens) para SessionStart (progressive disclosure)."""
    lines: list[str] = ["[PJePlus Memory — Indice de Retomada]"]

    commits = _recent_git_commits(5)
    if commits:
        lines.append("Commits recentes (main):")
        for c in commits:
            lines.append(f"- {c}")

    with connect(db_path) as conn:
        checkpoints = conn.execute(
            "SELECT track, status, next_step, ref_sha FROM checkpoints ORDER BY updated_at DESC"
        ).fetchall()
        sessions = conn.execute(
            "SELECT updated_at, tracks, summary FROM sessions WHERE summary != '' ORDER BY updated_at DESC LIMIT 3"
        ).fetchall()
        facts = conn.execute(
            "SELECT method, endpoint, status_code, summary FROM api_facts ORDER BY updated_at DESC LIMIT 6"
        ).fetchall()
        recent_obs = conn.execute(
            "SELECT id, track, kind, title FROM observations ORDER BY id DESC LIMIT 6"
        ).fetchall()

    if checkpoints:
        lines.append("Trilhos ativos:")
        for cp in checkpoints:
            nxt = f" | prox: {cp['next_step']}" if cp["next_step"] else ""
            sha = f" ({cp['ref_sha']})" if cp["ref_sha"] else ""
            lines.append(f"- [{cp['track']}]{sha} {cp['status']}{nxt}")

    if sessions:
        lines.append("Ultimas sessoes:")
        for s in sessions:
            day = (s["updated_at"] or "")[:10]
            lines.append(f"- {day} {s['tracks']}: {s['summary'][:160]}")

    if facts:
        lines.append("Descobertas API/Probe recentes:")
        for f in facts:
            sc = f" [{f['status_code']}]" if f["status_code"] else ""
            lines.append(f"- {f['method']} {f['endpoint']}{sc}: {f['summary'][:110]}")

    if recent_obs:
        lines.append("Observacoes recentes (use `py tools/pje_mem/cli.py get <id>` ou MCP `mem_search`):")
        for o in recent_obs:
            lines.append(f"- #{o['id']} [{o['track']}/{o['kind']}] {o['title'][:100]}")

    text = "\n".join(lines)[:max_chars]
    try:
        BRIEFING_PATH.parent.mkdir(parents=True, exist_ok=True)
        BRIEFING_PATH.write_text(text + "\n", encoding="utf-8")
    except Exception:
        pass
    return text
