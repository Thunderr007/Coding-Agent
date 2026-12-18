"""Trim prompt to a token budget. Estimate chars/4 (assumption)."""

from __future__ import annotations

from typing import Any

CHARS_PER_TOKEN = 4


def tokens(text: str) -> int:
    return max(1, len(text or "") // CHARS_PER_TOKEN)


def fit(
    system: str,
    user: str,
    *,
    num_ctx: int,
    reply_reserve: int = 1024,
) -> tuple[str, str, dict[str, Any]]:
    cap = max(1024, int(num_ctx) - reply_reserve - tokens(system) - 64)
    notes: list[str] = []
    u = user
    if tokens(u) <= cap:
        return system, u, {"tokens_est": tokens(system) + tokens(u), "trimmed": False}

    # drop oldest "tool:" / "Older summary" first, then middle of open files
    for marker in ("Older summary:", "tool:", "Open:"):
        if tokens(u) <= cap:
            break
        idx = u.find(marker)
        if idx < 0:
            continue
        nxt = u.find("\nGoal:", idx)
        if nxt > idx:
            u = u[:idx] + f"[{marker} trimmed]\n" + u[nxt:]
            notes.append("trimmed " + marker)

    while tokens(u) > cap and len(u) > 400:
        u = u[: int(len(u) * 0.8)] + "\n[trimmed]"
        notes.append("hard trim")
        if notes.count("hard trim") > 6:
            break
    return system, u, {"tokens_est": tokens(system) + tokens(u), "trimmed": True, "notes": notes}
