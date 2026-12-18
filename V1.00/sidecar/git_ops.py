from __future__ import annotations

import subprocess
from pathlib import Path

from paths import FORBIDDEN_GIT_SUFFIXES, PERSONAL_PROJECTS, _is_under


def _run(workspace: Path, args: list[str]) -> tuple[int, str]:
    if not _is_under(workspace.resolve(), PERSONAL_PROJECTS):
        raise ValueError("Git is only allowed under Personal Projects.")
    proc = subprocess.run(
        args,
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def status(workspace: Path) -> dict:
    _, root = _run(workspace, ["git", "rev-parse", "--show-toplevel"])
    code, out = _run(workspace, ["git", "status", "--short", "--branch"])
    header = f"repo: {root}\n" if root else ""
    return {"ok": code == 0, "output": (header + out).strip(), "code": code, "repo": root}


def commit(workspace: Path, message: str) -> dict:
    msg = (message or "").strip()
    if not msg:
        raise ValueError("Commit message is required.")
    lower = msg.lower()
    if "co-authored-by" in lower or "made-with: cursor" in lower or "cursoragent" in lower:
        raise ValueError("Commit message must not credit Cursor or an agent.")
    _run(workspace, ["git", "add", "-A"])
    # Unstage forbidden files if git add picked them up
    proc = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    for name in (proc.stdout or "").splitlines():
        p = Path(name)
        if p.suffix.lower() in FORBIDDEN_GIT_SUFFIXES or p.name == ".env":
            _run(workspace, ["git", "reset", "HEAD", "--", name])
    code, out = _run(workspace, ["git", "commit", "-m", msg])
    return {"ok": code == 0, "output": out, "code": code}


def push(workspace: Path, confirm: bool = False) -> dict:
    if not confirm:
        raise ValueError("Push requires confirm=true")
    code, out = _run(workspace, ["git", "push"])
    return {"ok": code == 0, "output": out, "code": code}
