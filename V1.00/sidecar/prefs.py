"""UI prefs. Not sent to models. Autosave and remember-choice default OFF."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2] / ".coding-agent"
PATH = ROOT / "prefs.json"
DEFAULT: dict[str, Any] = {
    "remember_close_choice": False,
    "close_choice": None,
    "autosave": False,
    "flush_on_exit": True,
    "show_stats": False,
    "trusted_write": False,
}


def load() -> dict[str, Any]:
    data = dict(DEFAULT)
    if PATH.is_file():
        try:
            data.update(json.loads(PATH.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    return data


def save(patch: dict[str, Any]) -> dict[str, Any]:
    data = load()
    for k, v in patch.items():
        if k in DEFAULT:
            data[k] = v
    ROOT.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data
