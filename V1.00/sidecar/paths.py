from __future__ import annotations

from pathlib import Path

PERSONAL_PROJECTS = Path(r"C:\Kal new\Personal Projects").resolve()
DEFAULT_WORKSPACE = (PERSONAL_PROJECTS / "Coding Agent" / "Workspacedemo").resolve()
V100 = Path(__file__).resolve().parents[1]
RULES_MD = V100 / "rules" / "RULES.md"
SKIP_DIR_NAMES = {
    ".git",
    "venv",
    "node_modules",
    "__pycache__",
    ".venv",
    "gguf",
    "adapters",
    ".coding-agent",
}
FORBIDDEN_GIT_SUFFIXES = {".gguf", ".safetensors", ".env"}


def resolve_workspace(raw: str | None) -> Path:
    if not raw:
        raise ValueError("workspace is required")
    path = Path(raw).expanduser().resolve()
    if not _is_under(path, PERSONAL_PROJECTS):
        raise ValueError(
            f"Workspace must be inside {PERSONAL_PROJECTS}. Got: {path}"
        )
    if not path.is_dir():
        raise ValueError(f"Workspace is not a directory: {path}")
    return path


def resolve_in_workspace(workspace: Path, rel: str) -> Path:
    rel_path = Path(rel)
    if rel_path.is_absolute():
        target = rel_path.resolve()
    else:
        target = (workspace / rel_path).resolve()
    if not _is_under(target, workspace):
        raise ValueError(f"Path escapes workspace: {rel}")
    return target


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def load_rules(limit: int = 800) -> str:
    if not RULES_MD.is_file():
        return (
            "You are a tool on this machine. Author is the user (Thunderr007). "
            "Git only under Personal Projects. Local Ollama only."
        )
    text = RULES_MD.read_text(encoding="utf-8")
    if len(text) > limit:
        return text[:limit] + "\n\n[rules truncated]\n"
    return text


def list_files(workspace: Path, limit: int = 200) -> list[str]:
    out: list[str] = []
    for p in sorted(workspace.rglob("*")):
        if not p.is_file():
            continue
        if any(part in SKIP_DIR_NAMES for part in p.parts):
            continue
        rel = p.relative_to(workspace).as_posix()
        out.append(rel)
        if len(out) >= limit:
            break
    return out
