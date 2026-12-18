"""Hugging Face Hub. Tokens stay in the user HF cache — never in this repo."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from paths import FORBIDDEN_GIT_SUFFIXES, PERSONAL_PROJECTS, _is_under

WEIGHT_OK = {".gguf", ".safetensors"}
DEFAULT_NS = "ThunderrXD"


def _cli(args: list[str], timeout: int = 45, stdin: str | None = None) -> tuple[int, str]:
    exe = shutil.which("hf") or shutil.which("huggingface-cli")
    if not exe:
        return 127, "hf CLI not on PATH. pip install huggingface_hub then sign in from Accounts."
    proc = subprocess.run(
        [exe, *args],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()[:4000]


def whoami() -> dict[str, Any]:
    try:
        from huggingface_hub import HfApi

        info = HfApi(timeout=8).whoami()
        name = info.get("name") if isinstance(info, dict) else str(info)
        orgs = []
        if isinstance(info, dict):
            for o in info.get("orgs") or []:
                if isinstance(o, dict) and o.get("name"):
                    orgs.append(o["name"])
                elif isinstance(o, str):
                    orgs.append(o)
        return {
            "ok": True,
            "user": name,
            "orgs": orgs,
            "profile": f"https://huggingface.co/{name}" if name else None,
            "via": "HfApi",
        }
    except Exception as e:
        code, out = _cli(["auth", "whoami"])
        text = (out or str(e)[:300]).strip()
        low = text.lower()
        if code != 0 or "not logged in" in low or "not logged-in" in low:
            return {"ok": False, "user": None, "output": text, "via": "none"}
        user = text.splitlines()[0].strip()
        return {"ok": True, "user": user, "output": text, "via": "hf-cli"}


def login_token(token: str) -> dict[str, Any]:
    tok = (token or "").strip()
    if not tok:
        raise ValueError("Paste a Hugging Face token (hf_…).")
    if " " in tok or "\n" in tok:
        raise ValueError("Token looks invalid.")
    try:
        from huggingface_hub import login

        login(token=tok, add_to_git_credential=True)
    except Exception as e:
        code, out = _cli(["auth", "login", "--token", tok, "--add-to-git-credential"], timeout=60)
        if code != 0:
            raise ValueError(out or str(e)[:400]) from e
    me = whoami()
    me["login_ok"] = bool(me.get("ok"))
    return me


def logout() -> dict[str, Any]:
    try:
        from huggingface_hub import logout as hf_logout

        hf_logout()
    except Exception:
        _cli(["auth", "logout"])
    me = whoami()
    me["logged_out"] = not me.get("ok")
    return me


def list_models(limit: int = 40) -> dict[str, Any]:
    try:
        from huggingface_hub import HfApi

        api = HfApi()
        me = api.whoami()
        user = me.get("name") if isinstance(me, dict) else None
        if not user:
            return {"ok": False, "models": [], "output": "Not signed in"}
        models = []
        for i, m in enumerate(api.list_models(author=user)):
            if i >= limit:
                break
            models.append(
                {
                    "id": m.id,
                    "private": getattr(m, "private", None),
                    "url": f"https://huggingface.co/{m.id}",
                    "updated": str(getattr(m, "lastModified", "") or ""),
                }
            )
        return {"ok": True, "user": user, "models": models, "via": "HfApi"}
    except Exception as e:
        code, out = _cli(["model", "ls", "-l", str(limit)])
        return {"ok": code == 0, "output": out or str(e)[:300], "models": [], "via": "hf-cli"}


def create_model_repo(name: str, *, private: bool = True, confirm: bool = False) -> dict[str, Any]:
    if not confirm:
        raise ValueError("HF create requires confirm=true")
    raw = (name or "").strip().strip("/")
    if not raw or " " in raw or "\\" in raw:
        raise ValueError("Invalid repo name")
    if "/" not in raw:
        raw = f"{DEFAULT_NS}/{raw}"
    ns, _, rest = raw.partition("/")
    if not rest or ".." in rest:
        raise ValueError("repo_id must be namespace/name")
    if not private:
        raise ValueError("Public HF repos need an explicit product ask; default is private")
    try:
        from huggingface_hub import create_repo

        url = create_repo(repo_id=raw, repo_type="model", private=True, exist_ok=False)
        return {"ok": True, "repo_id": raw, "url": str(url), "private": True, "via": "HfApi"}
    except Exception as e:
        code, out = _cli(
            ["repo", "create", raw, "--type", "model", "--private"],
            timeout=60,
        )
        return {"ok": code == 0, "repo_id": raw, "output": out or str(e)[:400], "via": "hf-cli"}


def upload_weight(local: Path, repo_id: str, *, confirm: bool) -> dict[str, Any]:
    if not confirm:
        raise ValueError("HF upload requires confirm=true")
    path = local.resolve()
    if not _is_under(path, PERSONAL_PROJECTS):
        raise ValueError("File must be under Personal Projects")
    if path.suffix.lower() not in WEIGHT_OK:
        raise ValueError("Only .gguf / .safetensors upload to Hugging Face")
    if path.suffix.lower() in FORBIDDEN_GIT_SUFFIXES:
        pass
    if not path.is_file():
        raise ValueError("Not a file")
    rid = repo_id.strip()
    if "/" not in rid:
        raise ValueError("repo_id must be namespace/name")
    try:
        from huggingface_hub import HfApi

        HfApi().upload_file(
            path_or_fileobj=str(path),
            path_in_repo=path.name,
            repo_id=rid,
            repo_type="model",
        )
        return {"ok": True, "repo": rid, "file": path.name, "url": f"https://huggingface.co/{rid}", "via": "HfApi"}
    except Exception as e:
        code, out = _cli(["upload", rid, str(path), "--repo-type", "model"], timeout=600)
        return {"ok": code == 0, "output": out or str(e)[:400], "via": "hf-cli"}
