from __future__ import annotations

import gzip
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.I)

ROOT = Path(__file__).resolve().parents[2] / ".coding-agent"
SESS_DIR = ROOT / "sessions"
DB = ROOT / "sessions.sqlite"
LAST_N = 8


def _db() -> sqlite3.Connection:
    ROOT.mkdir(parents=True, exist_ok=True)
    SESS_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS sess_fts USING fts5("
        "id, title, summary, mode, model, date)"
    )
    return con


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def path_for(sid: str) -> Path:
    return SESS_DIR / f"{sid}.json.gz"


def load(sid: str) -> dict[str, Any]:
    p = path_for(sid)
    if not p.is_file():
        raise FileNotFoundError(sid)
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def compact(doc: dict[str, Any]) -> dict[str, Any]:
    """Disk shape: last N turns, no KV cache, no thinking blocks."""
    out = {
        "id": doc.get("id"),
        "title": doc.get("title"),
        "created": doc.get("created"),
        "updated": int(time.time()),
        "mode": doc.get("mode"),
        "model": doc.get("model"),
        "summary": (doc.get("summary") or "")[:400],
        "rolling": (doc.get("rolling") or "")[:800],
        "tasks": doc.get("tasks") or [],
        "files": doc.get("files") or [],
        "messages": [],
    }
    msgs = []
    for m in doc.get("messages") or []:
        if not isinstance(m, dict):
            continue
        text = THINK_RE.sub("", str(m.get("content") or "")).strip()
        msgs.append({"role": m.get("role"), "content": text[:4000], "ts": m.get("ts")})
    out["messages"] = msgs[-LAST_N:]
    return out


def save(doc: dict[str, Any]) -> Path:
    sid = doc["id"]
    doc["updated"] = int(time.time())
    ROOT.mkdir(parents=True, exist_ok=True)
    SESS_DIR.mkdir(parents=True, exist_ok=True)
    p = path_for(sid)
    disk = compact(doc)
    tmp = Path(str(p) + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(disk, f, ensure_ascii=False, separators=(",", ":"))
    tmp.replace(p)
    title = (doc.get("title") or "session")[:80]
    summary = (doc.get("summary") or "")[:400]
    con = _db()
    con.execute("DELETE FROM sess_fts WHERE id = ?", (sid,))
    con.execute(
        "INSERT INTO sess_fts(id, title, summary, mode, model, date) VALUES (?,?,?,?,?,?)",
        (
            sid,
            title,
            summary,
            doc.get("mode") or "",
            doc.get("model") or "",
            str(doc.get("updated") or ""),
        ),
    )
    con.commit()
    con.close()
    return p


def create(mode: str, model: str, title: str = "", persist: bool = False) -> dict[str, Any]:
    doc = {
        "id": new_id(),
        "title": title or f"{mode} {time.strftime('%Y-%m-%d %H:%M')}",
        "created": int(time.time()),
        "updated": int(time.time()),
        "mode": mode,
        "model": model,
        "summary": "",
        "rolling": "",
        "messages": [],
        "tasks": [],
        "files": [],
    }
    if persist:
        save(doc)
    return doc


def append_turn(doc: dict[str, Any], role: str, text: str, persist: bool = False) -> dict[str, Any]:
    msg = {"role": role, "content": (text or "")[:4000], "ts": int(time.time())}
    doc.setdefault("messages", []).append(msg)
    msgs = doc["messages"]
    if len(msgs) > LAST_N + 4:
        old = msgs[: -LAST_N]
        blob = " ".join(m.get("content", "")[:120] for m in old)
        doc["rolling"] = (doc.get("rolling") or "")[:200] + " " + blob[:400]
        doc["messages"] = msgs[-LAST_N:]
        doc["summary"] = (doc.get("summary") or doc["title"])[:300]
    if persist:
        save(doc)
    return doc


def prompt_tail(doc: dict[str, Any]) -> str:
    parts = []
    if doc.get("rolling"):
        parts.append("Older summary: " + doc["rolling"][:800])
    if doc.get("summary"):
        parts.append("Session: " + doc["summary"][:300])
    for m in doc.get("messages") or []:
        parts.append(f"{m.get('role')}: {m.get('content')}")
    return "\n".join(parts)


def list_sessions(limit: int = 30) -> list[dict[str, str]]:
    con = _db()
    rows = con.execute(
        "SELECT id, title, summary, mode, model, date FROM sess_fts LIMIT ?",
        (limit,),
    ).fetchall()
    con.close()
    keys = ("id", "title", "summary", "mode", "model", "date")
    return [dict(zip(keys, r)) for r in rows]


def search_sessions(q: str, limit: int = 20) -> list[dict[str, str]]:
    con = _db()
    rows = con.execute(
        "SELECT id, title, summary, mode, model, date FROM sess_fts WHERE sess_fts MATCH ? LIMIT ?",
        (q, limit),
    ).fetchall()
    con.close()
    keys = ("id", "title", "summary", "mode", "model", "date")
    return [dict(zip(keys, r)) for r in rows]
