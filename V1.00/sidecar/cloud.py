"""Official API fallback with a local spend cap. Off by default."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CFG = Path(__file__).resolve().parents[1] / "config" / "cloud.json"


def load() -> dict[str, Any]:
    if not CFG.is_file():
        return {"enabled": False, "cap_usd": 5.0, "spent_usd": 0.0}
    return json.loads(CFG.read_text(encoding="utf-8"))


def save(cfg: dict[str, Any]) -> None:
    CFG.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def allowed() -> tuple[bool, str]:
    cfg = load()
    if not cfg.get("enabled"):
        return False, "cloud disabled"
    if float(cfg.get("spent_usd") or 0) >= float(cfg.get("cap_usd") or 0):
        return False, "spend cap reached"
    if not os.environ.get(str(cfg.get("api_key_env") or "OPENAI_API_KEY")):
        return False, "no API key in env"
    if not cfg.get("base_url"):
        return False, "no base_url"
    return True, "ok"


def chat(messages: list[dict[str, Any]], model: str = "gpt-4o-mini") -> dict[str, Any]:
    ok, why = allowed()
    if not ok:
        raise RuntimeError(why)
    cfg = load()
    import httpx

    key = os.environ[str(cfg.get("api_key_env") or "OPENAI_API_KEY")]
    url = str(cfg["base_url"]).rstrip("/") + "/chat/completions"
    r = httpx.post(
        url,
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "messages": messages, "temperature": 0.2},
        timeout=120.0,
    )
    r.raise_for_status()
    data = r.json()
    text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
    usage = data.get("usage") or {}
    spent = record(int(usage.get("completion_tokens") or 0))
    return {"text": text, "usage": usage, "spent_usd": spent, "provider": "cloud"}


def record(tokens_out: int, usd_per_mtok: float = 0.5) -> float:
    """Assumption: 0.5 USD / 1M output tokens if provider unknown."""
    cfg = load()
    add = (max(0, tokens_out) / 1_000_000.0) * usd_per_mtok
    cfg["spent_usd"] = round(float(cfg.get("spent_usd") or 0) + add, 6)
    save(cfg)
    return float(cfg["spent_usd"])
