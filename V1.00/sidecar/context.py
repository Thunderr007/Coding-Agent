"""Workspace FTS5 index. No embeddings."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Any

from paths import SKIP_DIR_NAMES, list_files, resolve_in_workspace

ROOT = Path(__file__).resolve().parents[2] / ".coding-agent"
DB = ROOT / "index.sqlite"
MAX_FILE = 200_000
STALE_S = 60.0
_last: dict[str, float] = {}


def _con() -> sqlite3.Connection:
    ROOT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS files USING fts5(ws, path, body)"
    )
    return con


def _key(ws: Path) -> str:
    return hashlib.sha1(str(ws.resolve()).encode()).hexdigest()[:16]


def ensure(ws: Path, force: bool = False) -> dict[str, Any]:
    k = _key(ws)
    now = time.time()
    if not force and (now - _last.get(k, 0)) < STALE_S:
        return {"ok": True, "cached": True, "ws": str(ws)}
    con = _con()
    wsid = str(ws.resolve())
    con.execute("DELETE FROM files WHERE ws = ?", (wsid,))
    n = 0
    for rel in list_files(ws, limit=400):
        try:
            p = resolve_in_workspace(ws, rel)
            if p.stat().st_size > MAX_FILE:
                continue
            body = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        con.execute(
            "INSERT INTO files(ws, path, body) VALUES (?,?,?)",
            (wsid, rel, body[:MAX_FILE]),
        )
        n += 1
    con.commit()
    con.close()
    _last[k] = now
    return {"ok": True, "cached": False, "files": n, "ws": str(ws)}


def search(ws: Path, q: str, limit: int = 12) -> list[dict[str, str]]:
    ensure(ws)
    q = (q or "").strip()
    if not q:
        return []
    # FTS5: quote tokens; fallback to LIKE if MATCH fails
    con = _con()
    wsid = str(ws.resolve())
    rows: list[tuple] = []
    try:
        safe = " ".join(t for t in q.replace('"', " ").split() if t)[:80]
        rows = con.execute(
            "SELECT path, snippet(files, 2, '[', ']', '…', 8) FROM files "
            "WHERE ws = ? AND files MATCH ? LIMIT ?",
            (wsid, safe, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    if not rows:
        like = f"%{q[:40]}%"
        rows = con.execute(
            "SELECT path, substr(body,1,120) FROM files WHERE ws = ? AND "
            "(path LIKE ? OR body LIKE ?) LIMIT ?",
            (wsid, like, like, limit),
        ).fetchall()
    con.close()
    return [{"path": r[0], "snip": r[1] or ""} for r in rows]


def map_files(ws: Path, limit: int = 80) -> str:
    names = list_files(ws, limit=limit)
    return "\n".join(names)
