"""Import Cursor / VS Code rules and editor settings from this machine.

Sources (public Cursor/VS Code layouts):
- Project rules: <workspace>/.cursor/rules/*.mdc, AGENTS.md, .cursorrules
- Machine global files: %USERPROFILE%\\.cursor\\rules
- Workspace copy: C:\\Kal new\\.cursor\\rules
- User settings: %APPDATA%\\Cursor\\User\\settings.json
                 %APPDATA%\\Code\\User\\settings.json
- Workspace editor: <workspace>/.vscode/settings.json
- Legacy user rules (pre cloud): Cursor state.vscdb key aicontext.personalContext

Account-synced Cursor User Rules (Settings > Rules, since ~0.50) live in Cursor's
cloud, not a local file we can legally scrape. Those must be pasted into
rules/user/ if they are not in the sqlite store.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

V100 = Path(__file__).resolve().parents[1]
RULES_DIR = V100 / "rules"
COMPILED = RULES_DIR / "RULES.md"
SETTINGS_OUT = RULES_DIR / "imported_settings.json"
KAL_CURSOR = Path(r"C:\Kal new\.cursor\rules")
HOME_CURSOR = Path.home() / ".cursor" / "rules"
APPDATA = Path(os.environ.get("APPDATA", ""))
FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
EDITOR_KEYS = (
    "editor.tabSize",
    "editor.insertSpaces",
    "editor.detectIndentation",
    "editor.fontSize",
    "editor.fontFamily",
    "files.autoSave",
    "files.eol",
    "git.scanRepositories",
    "git.autoRepositoryDetection",
)


def _parse_mdc(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    body = text
    m = FRONT.match(text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = text[m.end() :]
    return meta, body.strip() + "\n"


def _always(meta: dict[str, str]) -> bool:
    return meta.get("alwaysApply", "").lower() in {"true", "yes", "1"}


def _copy_mdc_dir(src: Path, dest: Path, always: list[str], log: list[str]) -> None:
    if not src.is_dir():
        return
    dest.mkdir(parents=True, exist_ok=True)
    for item in sorted(src.glob("*.mdc")):
        raw = item.read_text(encoding="utf-8", errors="replace")
        (dest / item.name).write_text(raw, encoding="utf-8")
        meta, body = _parse_mdc(raw)
        log.append(str(item))
        if _always(meta) or not meta:
            always.append(f"\n## {item.stem}\n\n{body}")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _editor_subset(data: dict[str, Any]) -> dict[str, Any]:
    return {k: data[k] for k in EDITOR_KEYS if k in data}


def _sqlite_user_rules() -> str:
    db = APPDATA / "Cursor" / "User" / "globalStorage" / "state.vscdb"
    if not db.is_file():
        return ""
    keys = (
        "aicontext.personalContext",
        "aicontext.personalcontext",
        "cursor/userRules",
    )
    try:
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            for key in keys:
                row = conn.execute(
                    "SELECT value FROM ItemTable WHERE key = ?", (key,)
                ).fetchone()
                if row and row[0]:
                    return str(row[0])
        finally:
            conn.close()
    except sqlite3.Error:
        return ""
    return ""


def import_all(workspace: Path | None = None) -> dict[str, Any]:
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    (RULES_DIR / "imported").mkdir(exist_ok=True)
    (RULES_DIR / "workspace").mkdir(exist_ok=True)
    (RULES_DIR / "user").mkdir(exist_ok=True)
    always: list[str] = [
        "# Compiled always-on rules\n",
        "Imported from Cursor/VS Code files on this machine. Independent app — not Cursor.\n",
        "You are a **tool**. The user (Thunderr007 / ThunderrXD) is the only author.\n",
        "Never add Co-authored-by or Made-with Cursor. Git only under Personal Projects.\n",
        "Never commit `.env`, tokens, or `.gguf`.\n",
    ]
    log: list[str] = []

    _copy_mdc_dir(KAL_CURSOR, RULES_DIR / "imported", always, log)
    _copy_mdc_dir(HOME_CURSOR, RULES_DIR / "user", always, log)
    if workspace:
        _copy_mdc_dir(workspace / ".cursor" / "rules", RULES_DIR / "workspace", always, log)
        for name in ("AGENTS.md", ".cursorrules", "CLAUDE.md"):
            p = workspace / name
            if p.is_file():
                always.append(f"\n## {name}\n\n{p.read_text(encoding='utf-8', errors='replace')}")
                log.append(str(p))

    blob = _sqlite_user_rules()
    if blob.strip():
        dest = RULES_DIR / "user" / "cursor_personal_context.md"
        dest.write_text(blob, encoding="utf-8")
        always.append("\n## cursor-user-rules-local-db\n\n" + blob + "\n")
        log.append("Cursor state.vscdb aicontext.personalContext")

    COMPILED.write_text("\n".join(always).rstrip() + "\n", encoding="utf-8")

    settings: dict[str, Any] = {
        "cursorUser": _editor_subset(_read_json(APPDATA / "Cursor" / "User" / "settings.json")),
        "vscodeUser": _editor_subset(_read_json(APPDATA / "Code" / "User" / "settings.json")),
        "workspace": {},
    }
    if workspace:
        settings["workspace"] = _editor_subset(_read_json(workspace / ".vscode" / "settings.json"))
    SETTINGS_OUT.write_text(json.dumps(settings, indent=2), encoding="utf-8")

    return {
        "rulesFile": str(COMPILED),
        "sources": log,
        "settings": settings,
        "note": (
            "Cursor Settings > Rules (account/cloud since ~0.50) are not in a local file. "
            "Paste those into V1.00/rules/user/ if missing."
        ),
    }


if __name__ == "__main__":
    info = import_all(Path(r"C:\Kal new"))
    print(json.dumps({k: info[k] for k in ("sources", "note")}, indent=2))
