"""Workspace HTML preview + optional isolated Playwright. No cookie theft."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from paths import PERSONAL_PROJECTS, _is_under, resolve_in_workspace

PROFILE = Path(__file__).resolve().parents[2] / ".coding-agent" / "pw-profile"
PREVIEW_OK = {".html", ".htm", ".svg", ".txt", ".md", ".css", ".js", ".json"}


def allowed_http(url: str) -> bool:
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        return False
    host = (u.hostname or "").lower()
    return host in {"127.0.0.1", "localhost"}


def preview_file(ws: Path, rel: str) -> Path:
    target = resolve_in_workspace(ws, rel)
    if not target.is_file():
        raise ValueError("Not a file")
    if target.suffix.lower() not in PREVIEW_OK:
        raise ValueError("Preview only html/txt/md/css/js/json/svg")
    return target


def snapshot(url: str, *, confirm: bool) -> dict[str, Any]:
    """Isolated Playwright snapshot. Off unless confirm. Never attaches to Chrome."""
    if not confirm:
        raise ValueError("Browser snapshot requires confirm=true")
    if not allowed_http(url) and not url.startswith("file:"):
        raise ValueError("Only http://127.0.0.1 or file:// (workspace) allowed")
    if url.startswith("file:"):
        raw = unquote(url.replace("file:///", "").replace("file://", ""))
        path = Path(raw).resolve()
        if not _is_under(path, PERSONAL_PROJECTS):
            raise ValueError("file:// outside Personal Projects")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {
            "ok": False,
            "output": "playwright not installed; use Preview tab (iframe) instead",
            "via": "none",
        }
    PROFILE.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                str(PROFILE),
                headless=True,
                viewport={"width": 900, "height": 700},
            )
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                text = page.inner_text("body")[:2500]
                title = page.title()
            finally:
                ctx.close()
    except Exception as e:
        return {"ok": False, "output": str(e)[:400], "via": "playwright-isolated"}
    return {"ok": True, "title": title, "text": text, "via": "playwright-isolated"}
