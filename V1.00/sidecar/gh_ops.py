"""GitHub via official `gh` CLI. Tokens stay in gh keyring — never in this repo."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from paths import PERSONAL_PROJECTS, _is_under

GH_HOST = "github.com"
_LOGIN_RE = re.compile(r"Logged in to github\.com account (\S+)", re.I)
_USER_RE = re.compile(r"account (\S+)", re.I)


def _gh(args: list[str], cwd: Path | None = None, timeout: int = 12, stdin: str | None = None) -> tuple[int, str]:
    if shutil.which("gh") is None:
        return 127, "gh CLI not on PATH. Install GitHub CLI, then sign in from Accounts."
    proc = subprocess.run(
        ["gh", *args],
        cwd=str(cwd) if cwd else None,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out[:8000]


def _parse_login(status_out: str) -> str | None:
    m = _LOGIN_RE.search(status_out) or _USER_RE.search(status_out)
    if m:
        return m.group(1).strip(":")
    return None


def status() -> dict[str, Any]:
    installed = shutil.which("gh") is not None
    code, out = _gh(["auth", "status"], timeout=8)
    user = _parse_login(out) if code == 0 else None
    return {
        "ok": code == 0 and bool(user),
        "installed": installed,
        "user": user,
        "host": GH_HOST,
        "output": out,
        "code": code,
        "profile": f"https://github.com/{user}" if user else None,
    }


def login_token(token: str) -> dict[str, Any]:
    tok = (token or "").strip()
    if not tok:
        raise ValueError("Paste a GitHub token (ghp_ / github_pat_).")
    if " " in tok or "\n" in tok:
        raise ValueError("Token looks invalid.")
    code, out = _gh(
        ["auth", "login", "--hostname", GH_HOST, "--git-protocol", "https", "--with-token"],
        stdin=tok + "\n",
        timeout=60,
    )
    if code == 0:
        _gh(["auth", "setup-git"])
    st = status()
    st["login_ok"] = code == 0
    st["login_output"] = out[:800]
    return st


def login_web() -> dict[str, Any]:
    if shutil.which("gh") is None:
        raise ValueError("gh CLI not on PATH.")
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(
        [
            "gh",
            "auth",
            "login",
            "--hostname",
            GH_HOST,
            "--git-protocol",
            "https",
            "--web",
        ],
        creationflags=flags,
        close_fds=True,
        env=os.environ.copy(),
    )
    return {
        "ok": True,
        "pending": True,
        "message": "A GitHub login window opened. Finish it, then click Refresh.",
    }


def logout() -> dict[str, Any]:
    code, out = _gh(["auth", "logout", "--hostname", GH_HOST, "--yes"], timeout=30)
    if code != 0:
        code, out = _gh(["auth", "logout", "--hostname", GH_HOST], stdin="y\n", timeout=30)
    st = status()
    st["logout_output"] = out[:500]
    st["logout_code"] = code
    return st


def repos(limit: int = 40) -> dict[str, Any]:
    code, out = _gh(
        [
            "repo",
            "list",
            "--limit",
            str(limit),
            "--json",
            "name,nameWithOwner,visibility,url,isPrivate,updatedAt,description",
        ],
        timeout=15,
    )
    if code != 0:
        return {"ok": False, "output": out, "repos": []}
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "output": out, "repos": []}
    return {"ok": True, "repos": data, "output": ""}


def create_private(workspace: Path, name: str, *, confirm: bool, public: bool = False) -> dict[str, Any]:
    if not confirm:
        raise ValueError("Repo create requires confirm=true")
    if not name.strip() or any(c in name for c in " /\\"):
        raise ValueError("Invalid repo name")
    if not _is_under(workspace.resolve(), PERSONAL_PROJECTS):
        raise ValueError("Workspace must be under Personal Projects")
    if public:
        raise ValueError("Public GitHub repos need an explicit product ask; default is private")
    code, out = _gh(
        ["repo", "create", name.strip(), "--private", "--source", ".", "--remote", "origin", "--push"],
        cwd=workspace,
        timeout=120,
    )
    return {"ok": code == 0, "output": out, "code": code, "visibility": "private"}


def clone(repo: str, dest: str | None = None) -> dict[str, Any]:
    spec = (repo or "").strip().replace("https://github.com/", "").strip("/")
    if spec.endswith(".git"):
        spec = spec[:-4]
    if not spec or ".." in spec or "\\" in spec:
        raise ValueError("Repo must look like owner/name")
    folder = spec.split("/")[-1]
    target = Path(dest).expanduser() if dest else (PERSONAL_PROJECTS / folder)
    target = target.resolve()
    if not _is_under(target, PERSONAL_PROJECTS) and target != PERSONAL_PROJECTS:
        raise ValueError(f"Clone destination must be under {PERSONAL_PROJECTS}")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"Destination already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    code, out = _gh(["repo", "clone", spec, str(target)], timeout=180)
    return {"ok": code == 0, "output": out, "path": str(target), "repo": spec, "code": code}
