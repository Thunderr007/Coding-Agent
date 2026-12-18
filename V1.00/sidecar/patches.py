from __future__ import annotations

from pathlib import Path
from typing import Any

MAX_WHOLE = 8000


def apply_one(text: str, patch: dict[str, Any]) -> str:
    search = patch.get("search")
    repl = patch.get("replace")
    after = patch.get("after")
    if search:
        if search not in text:
            raise ValueError("search block not found")
        if text.count(search) != 1:
            raise ValueError("search block not unique")
        return text.replace(search, str(repl if repl is not None else ""), 1)
    if after is not None:
        if len(str(after)) > MAX_WHOLE and text:
            raise ValueError("whole-file patch too large; use search/replace")
        return str(after)
    raise ValueError("patch needs search or after")


def read_range(path: Path, start: int = 1, end: int = 80) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    n = len(lines)
    start = max(1, start)
    end = min(n, max(start, end))
    body = "\n".join(lines[start - 1 : end])
    return {"start": start, "end": end, "total": n, "text": body}


def clip(text: str, head: int = 40, tail: int = 20) -> str:
    lines = (text or "").splitlines()
    n = len(lines)
    if n <= head + tail:
        return text
    return "\n".join(lines[:head] + [f"... {n - head - tail} lines ..."] + lines[-tail:])
