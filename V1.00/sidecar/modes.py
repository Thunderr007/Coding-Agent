from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parents[1] / "config" / "modes.json"

SYSTEM_PREFIX = (
    "You are Personal Coding Agent on this PC. Author is the user (Thunderr007). "
    "Default brain is local Ollama. Never credit Cursor. "
    "Git only under Personal Projects. No .env or GGUF in git. "
    "Obey the current mode."
)

MODE_TAILS = {
    "ask": (
        "Mode ask: read-only Q&A. Answer in plain prose like a coding assistant chat. "
        "Do not output JSON, JSON Patch, SEARCH/REPLACE, or tool calls. No file writes."
    ),
    "code": (
        "Mode code: OpenCode-style agent. First output a short markdown todo list "
        "(- [ ] step). Then use tools: list_dir, read_range, search, write_file, apply_patch, run. "
        "Speak to the user in plain language. After each step, mark todos done. "
        "run may use npm/npx/python/git in the workspace. Writes wait for Apply unless trusted-write is on."
    ),
    "edit": (
        "Mode edit: change files with write_file or apply_patch. "
        "Keep replies short. Prefer SEARCH/REPLACE when the file already exists."
    ),
    "plan": (
        "Mode plan: inspect with list_dir/read_range/search, then set_todos. "
        "Do not write app files. Reply in plain language with a numbered plan."
    ),
    "quick": (
        "Mode quick: one or two short sentences. Plain language only. No JSON, no patches, no tools."
    ),
}


def load_modes() -> dict[str, Any]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def spec(mode: str) -> dict[str, Any]:
    modes = load_modes()
    if mode not in modes or mode == "flush":
        raise ValueError(f"Unknown mode: {mode}")
    return dict(modes[mode], name=mode)


def system_prompt(mode: str) -> str:
    return SYSTEM_PREFIX + " " + MODE_TAILS.get(mode, "")
