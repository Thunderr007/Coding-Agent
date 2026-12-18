from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import context as ctx
from patches import apply_one, clip, read_range
from paths import list_files, resolve_in_workspace
import prefs

ALLOW = {"git", "python", "pip", "npm", "npx", "node", "pytest", "pnpm"}
SCHEMAS = {
    "read_range": {
        "type": "function",
        "function": {
            "name": "read_range",
            "description": "Read file lines start-end",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                },
                "required": ["path"],
            },
        },
    },
    "search": {
        "type": "function",
        "function": {
            "name": "search",
            "description": "Find a string in workspace files",
            "parameters": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"],
            },
        },
    },
    "apply_patch": {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": "SEARCH/REPLACE one file (preview until user apply if confirm)",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "search": {"type": "string"},
                    "replace": {"type": "string"},
                },
                "required": ["path", "search", "replace"],
            },
        },
    },
    "run": {
        "type": "function",
        "function": {
            "name": "run",
            "description": "Allowlisted command in workspace",
            "parameters": {
                "type": "object",
                "properties": {"cmd": {"type": "string"}},
                "required": ["cmd"],
            },
        },
    },
    "write_file": {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or replace a text file in the workspace",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    "list_dir": {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List workspace files",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    "set_todos": {
        "type": "function",
        "function": {
            "name": "set_todos",
            "description": "Replace the live agent todo list",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string"},
                                "done": {"type": "boolean"},
                            },
                            "required": ["text"],
                        },
                    }
                },
                "required": ["items"],
            },
        },
    },
    "git_status": {
        "type": "function",
        "function": {
            "name": "git_status",
            "description": "git status --short",
            "parameters": {"type": "object", "properties": {}},
        },
    },
}


def schemas(names: list[str]) -> list[dict[str, Any]]:
    return [SCHEMAS[n] for n in names if n in SCHEMAS]


def run_tool(ws: Path, name: str, args: dict[str, Any]) -> Any:
    if name == "read_range":
        p = resolve_in_workspace(ws, str(args.get("path") or ""))
        return read_range(p, int(args.get("start") or 1), int(args.get("end") or 80))
    if name == "search":
        q = str(args.get("q") or "")
        return {"hits": ctx.search(ws, q)}
    if name == "apply_patch":
        rel = str(args.get("path") or "")
        p = resolve_in_workspace(ws, rel)
        before = p.read_text(encoding="utf-8") if p.is_file() else ""
        after = apply_one(before, args)
        written = False
        if prefs.load().get("trusted_write"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(after, encoding="utf-8", newline="\n")
            written = True
        return {"path": rel, "before": before, "after": after, "proposed": not written, "written": written}
    if name == "run":
        cmd = str(args.get("cmd") or "").strip()
        exe = cmd.split()[0].lower() if cmd else ""
        if exe.endswith(".exe"):
            exe = exe[:-4]
        if exe not in ALLOW:
            raise ValueError(f"command not allowed: {exe}")
        timeout = 180 if exe in {"npx", "npm", "pnpm", "pip"} else 60
        proc = subprocess.run(
            cmd,
            cwd=ws,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return {"code": proc.returncode, "output": clip(out)}
    if name == "git_status":
        proc = subprocess.run(
            ["git", "status", "--short", "--branch"],
            cwd=ws,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        return {"output": clip(proc.stdout or proc.stderr or "")}
    if name == "list_dir":
        return {"files": list_files(ws, limit=80)}
    if name == "write_file":
        rel = str(args.get("path") or "").replace("\\", "/")
        after = str(args.get("content") or "")
        p = resolve_in_workspace(ws, rel)
        before = p.read_text(encoding="utf-8") if p.is_file() else ""
        written = False
        if prefs.load().get("trusted_write"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(after, encoding="utf-8", newline="\n")
            written = True
        return {"path": rel, "before": before, "after": after, "proposed": not written, "written": written}
    if name == "set_todos":
        items = []
        for it in args.get("items") or []:
            if isinstance(it, str):
                items.append({"text": it, "done": False})
            elif isinstance(it, dict) and it.get("text"):
                items.append({"text": str(it["text"]), "done": bool(it.get("done"))})
        return {"todos": items}
    raise ValueError(f"unknown tool {name}")
