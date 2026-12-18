"""User-driven CMD / PowerShell in the workspace. Not used by the model."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from paths import PERSONAL_PROJECTS, _is_under


def run(workspace: Path, shell: str, command: str, timeout: int = 60) -> dict[str, Any]:
    ws = workspace.resolve()
    if not _is_under(ws, PERSONAL_PROJECTS):
        raise ValueError("Terminal only under Personal Projects.")
    cmd = (command or "").strip()
    if not cmd:
        raise ValueError("Command is empty.")
    kind = (shell or "cmd").lower()
    if kind in ("powershell", "pwsh", "ps"):
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd]
        label = "powershell"
    else:
        args = ["cmd.exe", "/d", "/s", "/c", cmd]
        label = "cmd"
    try:
        proc = subprocess.run(
            args,
            cwd=str(ws),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise ValueError("command timed out (60s)") from e
    out = (proc.stdout or "") + (proc.stderr or "")
    if len(out) > 8000:
        out = out[:8000] + "\n… truncated"
    return {"ok": proc.returncode == 0, "code": proc.returncode, "shell": label, "output": out, "cwd": str(ws)}
