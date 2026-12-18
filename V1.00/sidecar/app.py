"""Personal Coding Agent sidecar — localhost:7865 → Ollama."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

import browser
import budget
import cloud
import context
import gh_ops
import git_ops
import hf_ops
import hw
import modes
import ollama_client
import prefs
import router
import session
import term
import tools
from import_ide import import_all
from patches import apply_one, read_range
from paths import (
    DEFAULT_WORKSPACE,
    list_files,
    load_rules,
    resolve_in_workspace,
    resolve_workspace,
)

PORT = 7865
STATIC_DIR = Path(__file__).resolve().parent / "static"
JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
CURRENT: dict[str, Any] = {
    "mode": "ask",
    "session": None,
    "model": None,
    "doc": None,
    "busy": False,
    "usage": {},
    "tokens_in": 0,
    "tokens_out": 0,
    "load_ms": None,
    "loaded_at": None,
    "model_state": "unloaded",
    "todos": [],
}
_TURN_TASK: asyncio.Task | None = None

app = FastAPI(title="Personal Coding Agent Sidecar")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class WorkspaceBody(BaseModel):
    workspace: str


class PlanBody(WorkspaceBody):
    goal: str
    model: str | None = None
    open_files: list[str] = Field(default_factory=list)
    mode: str = "plan"
    session_id: str | None = None


class Patch(BaseModel):
    path: str
    after: str | None = None
    search: str | None = None
    replace: str | None = None


class ApplyBody(WorkspaceBody):
    patches: list[Patch]


class CommitBody(WorkspaceBody):
    message: str


class PushBody(WorkspaceBody):
    confirm: bool = False


class GhCreateBody(WorkspaceBody):
    name: str
    confirm: bool = False
    public: bool = False


class HfUploadBody(BaseModel):
    path: str
    repo_id: str
    confirm: bool = False


class TokenLoginBody(BaseModel):
    token: str = ""


class GhCloneBody(BaseModel):
    repo: str
    dest: str | None = None


class HfCreateBody(BaseModel):
    name: str
    confirm: bool = False
    private: bool = True


class BrowserBody(BaseModel):
    url: str
    confirm: bool = False


class FileRead(WorkspaceBody):
    path: str


class FileWrite(WorkspaceBody):
    path: str
    content: str


class FlushBody(BaseModel):
    save: bool = False
    force: bool = False
    session_id: str | None = None


class LoadBody(BaseModel):
    model: str | None = None


class EndBody(BaseModel):
    action: str = "discard"
    close: bool = False
    remember: bool = False


class PrefsBody(BaseModel):
    remember_close_choice: bool | None = None
    close_choice: str | None = None
    autosave: bool | None = None
    flush_on_exit: bool | None = None
    show_stats: bool | None = None
    trusted_write: bool | None = None


class TermBody(WorkspaceBody):
    shell: str = "cmd"
    command: str


class ModeBody(BaseModel):
    mode: str
    session_id: str | None = None
    save: bool = False


class ResumeBody(BaseModel):
    id: str


def _http_400(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@app.on_event("startup")
def _startup() -> None:
    try:
        import_all(Path(r"C:\Kal new"))
    except Exception:
        pass
    hw.snapshot(force=True)


@app.on_event("shutdown")
def _shutdown() -> None:
    try:
        extra = [CURRENT["model"]] if CURRENT.get("model") else []
        router.flush_all(extra=extra)
    except Exception:
        pass


@app.get("/")
async def index():
    return FileResponse(
        STATIC_DIR / "app.html",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/import-ide")
def api_import_ide() -> dict[str, Any]:
    return import_all(Path(r"C:\Kal new"))


@app.get("/api/hw")
def api_hw(force: bool = False) -> dict[str, Any]:
    return hw.snapshot(force=force)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    ollama = False
    model_names: list[str] = []
    err = None
    try:
        model_names = await ollama_client.list_models()
        ollama = True
    except Exception as e:
        err = str(e)
    snap = hw.snapshot()
    mode = CURRENT.get("mode") or "ask"
    model = CURRENT.get("model")
    if not model:
        try:
            model = modes.spec(mode).get("model")
        except ValueError:
            model = None
    return {
        "ok": True,
        "provider": "local",
        "ollama": ollama,
        "models": model_names,
        "error": err,
        "port": PORT,
        "workspace": str(DEFAULT_WORKSPACE),
        "mode": mode,
        "model": model,
        "session": CURRENT.get("session"),
        "busy": bool(CURRENT.get("busy")),
        "hw": snap,
        "todos": CURRENT.get("todos") or [],
    }


def _ns_to_tps(count: Any, duration_ns: Any) -> float | None:
    try:
        c = float(count or 0)
        d = float(duration_ns or 0) / 1e9
        if d <= 0 or c <= 0:
            return None
        return round(c / d, 1)
    except (TypeError, ValueError):
        return None


def _record_usage(data: dict[str, Any], num_ctx: int) -> dict[str, Any]:
    pec = data.get("prompt_eval_count")
    ec = data.get("eval_count")
    ped = data.get("prompt_eval_duration")
    ed = data.get("eval_duration")
    ld = data.get("load_duration")
    load_ms = round(float(ld) / 1e6, 1) if ld else CURRENT.get("load_ms")
    # Assumption: non-streaming chat; TTFT ≈ load + prompt eval.
    ttft = None
    try:
        ttft = round(((float(ld or 0) + float(ped or 0)) / 1e6), 1)
    except (TypeError, ValueError):
        ttft = None
    ctx_used = int(pec or 0) + int(ec or 0)
    CURRENT["tokens_in"] = int(CURRENT.get("tokens_in") or 0) + int(pec or 0)
    CURRENT["tokens_out"] = int(CURRENT.get("tokens_out") or 0) + int(ec or 0)
    CURRENT["load_ms"] = load_ms
    usage = {
        "prompt_eval_count": pec,
        "eval_count": ec,
        "prompt_eval_duration": ped,
        "eval_duration": ed,
        "load_duration": ld,
        "gen_tps": _ns_to_tps(ec, ed),
        "prompt_tps": _ns_to_tps(pec, ped),
        "ttft_ms": ttft,
        "load_ms": load_ms,
        "num_ctx": num_ctx,
        "ctx_used": min(ctx_used, num_ctx) if num_ctx else ctx_used,
        "ui_only": True,
    }
    CURRENT["usage"] = usage
    return usage


def _live_doc(mode: str, model: str, title: str = "") -> dict[str, Any]:
    doc = CURRENT.get("doc")
    if isinstance(doc, dict) and doc.get("id"):
        return doc
    sid = CURRENT.get("session")
    if sid:
        try:
            doc = session.load(sid)
            CURRENT["doc"] = doc
            CURRENT["session"] = doc["id"]
            return doc
        except FileNotFoundError:
            pass
    persist = bool(prefs.load().get("autosave"))
    doc = session.create(mode, model, title=title, persist=persist)
    CURRENT["doc"] = doc
    CURRENT["session"] = doc["id"]
    return doc


def _persist_doc() -> None:
    doc = CURRENT.get("doc")
    if not isinstance(doc, dict):
        return
    session.save(doc)


@app.get("/api/prefs")
def api_prefs_get() -> dict[str, Any]:
    return prefs.load()


@app.post("/api/prefs")
def api_prefs_set(body: PrefsBody) -> dict[str, Any]:
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    return prefs.save(patch)


@app.get("/api/stats")
def api_stats(generating: bool = False) -> dict[str, Any]:
    """UI-only. Never included in model prompts."""
    snap = hw.snapshot(max_age=hw.CACHE_GEN_S if generating or CURRENT.get("busy") else hw.CACHE_S)
    loaded = snap.get("ollama_loaded") or []
    names = [m.get("name") for m in loaded if m.get("name")]
    wanted = CURRENT.get("model")
    busy = bool(CURRENT.get("busy"))
    if busy and wanted and wanted not in names:
        state = "loading"
    elif wanted and wanted in names:
        state = "loaded"
        if not CURRENT.get("loaded_at"):
            CURRENT["loaded_at"] = time.time()
    elif names:
        state = "loaded"
    else:
        state = "unloaded"
        CURRENT["loaded_at"] = None
    CURRENT["model_state"] = state
    ram_pct = 0
    vram_pct = 0
    if snap.get("ram_total_mib"):
        ram_pct = round(100 * (snap.get("ram_used_mib") or 0) / snap["ram_total_mib"])
    if snap.get("vram_total_mib"):
        vram_pct = round(100 * (snap.get("vram_used_mib") or 0) / snap["vram_total_mib"])
    usage = dict(CURRENT.get("usage") or {})
    ctx_used = usage.get("ctx_used") or 0
    num_ctx = usage.get("num_ctx") or 0
    ctx_pct = round(100 * ctx_used / num_ctx) if num_ctx else 0
    warnings: list[str] = []
    if vram_pct >= 90:
        warnings.append("VRAM >90%")
    if ram_pct >= 90:
        warnings.append("RAM >90%")
    if snap.get("swap_active"):
        warnings.append("pagefile activity")
    if ctx_pct >= 80:
        warnings.append("context >80%")
    cfg = cloud.load()
    primary = loaded[0] if loaded else {}
    load_s = None
    if CURRENT.get("loaded_at") and state == "loaded":
        load_s = round(time.time() - float(CURRENT["loaded_at"]), 1)
    return {
        "ui_only": True,
        "busy": busy,
        "mode": CURRENT.get("mode") or "ask",
        "model": wanted,
        "state": state,
        "load_ms": CURRENT.get("load_ms"),
        "loaded_for_s": load_s,
        "hw": snap,
        "memory": {
            "vram_used_mib": snap.get("vram_used_mib"),
            "vram_total_mib": snap.get("vram_total_mib"),
            "ram_used_mib": snap.get("ram_used_mib"),
            "ram_total_mib": snap.get("ram_total_mib"),
            "model_size_mib": primary.get("size_mib"),
            "size_vram_mib": primary.get("size_vram_mib"),
            "gpu_split_pct": primary.get("gpu_split_pct"),
            "cpu_split_pct": primary.get("cpu_split_pct"),
        },
        "speed": {
            "gen_tps": usage.get("gen_tps"),
            "prompt_tps": usage.get("prompt_tps"),
            "ttft_ms": usage.get("ttft_ms"),
        },
        "context": {"used": ctx_used, "total": num_ctx, "pct": ctx_pct},
        "session_totals": {
            "tokens_in": CURRENT.get("tokens_in") or 0,
            "tokens_out": CURRENT.get("tokens_out") or 0,
            "spent_usd": cfg.get("spent_usd") or 0,
            "cap_usd": cfg.get("cap_usd") or 0,
        },
        "warnings": warnings,
        "loaded": loaded,
    }


@app.get("/api/models")
async def models() -> dict[str, Any]:
    try:
        return {"models": await ollama_client.list_models()}
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Ollama unreachable: {e}") from e


@app.get("/api/files")
async def files(workspace: str) -> dict[str, Any]:
    try:
        ws = resolve_workspace(workspace)
    except ValueError as e:
        raise _http_400(e) from e
    return {"files": list_files(ws)}


@app.get("/api/file")
async def read_file(workspace: str, path: str, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    try:
        ws = resolve_workspace(workspace)
        target = resolve_in_workspace(ws, path)
        if not target.is_file():
            raise ValueError(f"Not a file: {path}")
        if start is not None:
            rng = read_range(target, start, end or start + 80)
            return {"path": path.replace("\\", "/"), **rng, "content": rng["text"]}
        text = target.read_text(encoding="utf-8")
        return {"path": path.replace("\\", "/"), "content": text}
    except (ValueError, OSError, UnicodeDecodeError) as e:
        raise _http_400(e) from e


@app.post("/api/file")
async def write_file(body: FileWrite) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
        target = resolve_in_workspace(ws, body.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body.content, encoding="utf-8", newline="\n")
        return {"ok": True, "path": body.path.replace("\\", "/")}
    except (ValueError, OSError) as e:
        raise _http_400(e) from e


@app.get("/api/git/status")
async def git_status(workspace: str) -> dict[str, Any]:
    try:
        ws = resolve_workspace(workspace)
        return git_ops.status(ws)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/git/commit")
async def git_commit(body: CommitBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
        return git_ops.commit(ws, body.message)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/git/push")
async def git_push(body: PushBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
        return git_ops.push(ws, confirm=body.confirm)
    except ValueError as e:
        raise _http_400(e) from e


@app.get("/api/preview")
def api_preview(workspace: str, path: str):
    try:
        ws = resolve_workspace(workspace)
        target = browser.preview_file(ws, path)
    except ValueError as e:
        raise _http_400(e) from e
    return FileResponse(target)


@app.post("/api/browser/snapshot")
def api_browser_snapshot(body: BrowserBody) -> dict[str, Any]:
    try:
        return browser.snapshot(body.url, confirm=body.confirm)
    except ValueError as e:
        raise _http_400(e) from e


@app.get("/api/gh/status")
async def api_gh_status() -> dict[str, Any]:
    return await asyncio.to_thread(gh_ops.status)


@app.get("/api/gh/repos")
async def api_gh_repos(limit: int = 40) -> dict[str, Any]:
    return await asyncio.to_thread(gh_ops.repos, min(max(limit, 1), 100))


@app.post("/api/gh/login")
def api_gh_login(body: TokenLoginBody) -> dict[str, Any]:
    try:
        return gh_ops.login_token(body.token)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/gh/login-web")
def api_gh_login_web() -> dict[str, Any]:
    try:
        return gh_ops.login_web()
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/gh/logout")
def api_gh_logout() -> dict[str, Any]:
    return gh_ops.logout()


@app.post("/api/gh/clone")
def api_gh_clone(body: GhCloneBody) -> dict[str, Any]:
    try:
        return gh_ops.clone(body.repo, body.dest)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/gh/create")
def api_gh_create(body: GhCreateBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
        return gh_ops.create_private(
            ws, body.name, confirm=body.confirm, public=body.public
        )
    except ValueError as e:
        raise _http_400(e) from e


@app.get("/api/hf/whoami")
async def api_hf_whoami() -> dict[str, Any]:
    return await asyncio.to_thread(hf_ops.whoami)


@app.get("/api/hf/models")
async def api_hf_models(limit: int = 40) -> dict[str, Any]:
    return await asyncio.to_thread(hf_ops.list_models, min(max(limit, 1), 100))


@app.post("/api/hf/login")
def api_hf_login(body: TokenLoginBody) -> dict[str, Any]:
    try:
        return hf_ops.login_token(body.token)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/hf/logout")
def api_hf_logout() -> dict[str, Any]:
    return hf_ops.logout()


@app.post("/api/hf/create")
def api_hf_create(body: HfCreateBody) -> dict[str, Any]:
    try:
        return hf_ops.create_model_repo(body.name, private=body.private, confirm=body.confirm)
    except ValueError as e:
        raise _http_400(e) from e


@app.post("/api/hf/upload")
def api_hf_upload(body: HfUploadBody) -> dict[str, Any]:
    try:
        return hf_ops.upload_weight(
            Path(body.path), body.repo_id, confirm=body.confirm
        )
    except ValueError as e:
        raise _http_400(e) from e


@app.get("/api/index/search")
def api_index_search(workspace: str, q: str) -> dict[str, Any]:
    try:
        ws = resolve_workspace(workspace)
    except ValueError as e:
        raise _http_400(e) from e
    return {"hits": context.search(ws, q)}


@app.post("/api/index/rebuild")
def api_index_rebuild(body: WorkspaceBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
    except ValueError as e:
        raise _http_400(e) from e
    return context.ensure(ws, force=True)


@app.get("/api/cloud")
def api_cloud() -> dict[str, Any]:
    cfg = cloud.load()
    ok, why = cloud.allowed()
    return {"enabled": cfg.get("enabled"), "cap_usd": cfg.get("cap_usd"), "spent_usd": cfg.get("spent_usd"), "allowed": ok, "why": why}


@app.get("/api/sessions")
def api_sessions(q: str | None = None) -> dict[str, Any]:
    if q:
        return {"sessions": session.search_sessions(q)}
    return {"sessions": session.list_sessions()}


@app.post("/api/sessions/resume")
def api_session_resume(body: ResumeBody) -> dict[str, Any]:
    try:
        doc = session.load(body.id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    CURRENT["session"] = doc["id"]
    CURRENT["doc"] = doc
    CURRENT["mode"] = doc.get("mode") or CURRENT.get("mode")
    CURRENT["model"] = doc.get("model")
    return {
        "ok": True,
        "id": doc["id"],
        "mode": doc.get("mode"),
        "model": doc.get("model"),
        "title": doc.get("title"),
        "summary": doc.get("summary") or doc.get("rolling"),
        "tail": session.prompt_tail(doc)[-1500:],
    }


@app.post("/api/mode")
def api_mode(body: ModeBody) -> dict[str, Any]:
    if body.mode == "flush":
        raise HTTPException(status_code=400, detail="Use POST /api/flush")
    spec = modes.spec(body.mode)
    auto = bool(prefs.load().get("autosave"))
    if (body.save or auto) and CURRENT.get("doc"):
        _persist_doc()
    choice = router.pick(
        spec["model"],
        heavy=bool(spec.get("heavy")),
        num_ctx=int(spec.get("num_ctx") or 16384),
        fallback=spec.get("fallback"),
    )
    CURRENT["mode"] = body.mode
    CURRENT["model"] = choice["model"]
    doc = _live_doc(body.mode, choice["model"])
    doc["mode"] = body.mode
    doc["model"] = choice["model"]
    if auto:
        _persist_doc()
    return {"mode": body.mode, "session": CURRENT["session"], **choice}


def _do_flush() -> dict[str, Any]:
    extra = [CURRENT["model"]] if CURRENT.get("model") else []
    result = router.flush_all(extra=extra)
    CURRENT["model"] = None
    CURRENT["model_state"] = "unloaded"
    CURRENT["loaded_at"] = None
    CURRENT["load_ms"] = None
    return result


@app.post("/api/load")
async def api_load(body: LoadBody) -> dict[str, Any]:
    CURRENT["busy"] = True
    CURRENT["model_state"] = "loading"
    try:
        result = await asyncio.to_thread(router.preload, body.model)
        CURRENT["model"] = result.get("model")
        CURRENT["model_state"] = "loaded"
        CURRENT["loaded_at"] = time.time()
        CURRENT["load_ms"] = result.get("load_ms")
        return result
    except Exception as e:
        CURRENT["model_state"] = "unloaded"
        raise HTTPException(status_code=502, detail=str(e)) from e
    finally:
        CURRENT["busy"] = False


@app.post("/api/flush")
def api_flush(body: FlushBody) -> dict[str, Any]:
    global _TURN_TASK
    if CURRENT.get("busy") and not body.force:
        raise HTTPException(status_code=409, detail="generation running; wait or cancel, then flush")
    if body.force and _TURN_TASK and not _TURN_TASK.done():
        _TURN_TASK.cancel()
        CURRENT["busy"] = False
    if body.save and CURRENT.get("doc"):
        _persist_doc()
    result = _do_flush()
    msg = (
        f"freed {result.get('freed_vram_gb', 0)} GB VRAM / "
        f"{result.get('freed_ram_gb', 0)} GB RAM / "
        f"{result.get('freed_page_gb', 0)} GB pagefile"
    )
    host = result.get("host_reclaim") or {}
    if host.get("killed"):
        msg += "; stopped " + ", ".join(str(x) for x in host["killed"])
    bits = []
    if host.get("empty_working_set") or host.get("empty_all_working_sets"):
        bits.append("working-set trimmed")
    if host.get("purge_standby") or host.get("purge_low_standby"):
        bits.append("SSD mmap cache purged")
    elif host.get("privileges") is False:
        bits.append("SSD standby list needs admin for full purge")
    if bits:
        msg += " (" + "; ".join(bits) + ")"
    if result.get("still_loaded"):
        msg += " (still loaded: " + ", ".join(
            str(x.get("name") if isinstance(x, dict) else x) for x in result["still_loaded"]
        ) + ")"
    return {
        "saved": bool(body.save),
        "session": CURRENT.get("session"),
        "message": msg,
        **result,
    }


@app.post("/api/cancel")
async def api_cancel() -> dict[str, Any]:
    global _TURN_TASK
    task = _TURN_TASK
    if task and not task.done():
        task.cancel()
        return {"ok": True, "cancelled": True}
    return {"ok": True, "cancelled": False}


@app.post("/api/chat/end")
def api_chat_end(body: EndBody) -> dict[str, Any]:
    if CURRENT.get("busy"):
        raise HTTPException(status_code=409, detail="generation running; wait or cancel")
    action = (body.action or "discard").lower()
    if body.remember:
        prefs.save({"remember_close_choice": True, "close_choice": action})
    saved = False
    if action == "save" and CURRENT.get("doc"):
        _persist_doc()
        saved = True
    CURRENT["doc"] = None
    CURRENT["session"] = None
    CURRENT["tokens_in"] = 0
    CURRENT["tokens_out"] = 0
    CURRENT["usage"] = {}
    flushed = None
    cfg = prefs.load()
    do_flush = True if body.close else bool(cfg.get("flush_on_exit", True))
    if do_flush:
        flushed = _do_flush()
    return {
        "ok": True,
        "action": action,
        "saved": saved,
        "close": body.close,
        "flushed": flushed,
        "message": (
            f"freed {flushed.get('freed_vram_gb', 0)} GB VRAM / "
            f"{flushed.get('freed_ram_gb', 0)} GB RAM / "
            f"{flushed.get('freed_page_gb', 0)} GB pagefile"
            if flushed
            else ""
        ),
    }


@app.post("/api/plan")
async def plan(body: PlanBody) -> dict[str, Any]:
    return await _turn(body, body.mode or "plan")


@app.post("/api/turn")
async def turn(body: PlanBody) -> dict[str, Any]:
    return await _turn(body, body.mode or CURRENT.get("mode") or "ask")


async def _turn(body: PlanBody, mode: str) -> dict[str, Any]:
    global _TURN_TASK
    try:
        ws = resolve_workspace(body.workspace)
    except ValueError as e:
        raise _http_400(e) from e
    if mode == "flush":
        raise HTTPException(status_code=400, detail="Use POST /api/flush")
    CURRENT["busy"] = True
    CURRENT["model_state"] = "loading"
    _TURN_TASK = asyncio.current_task()
    try:
        return await _turn_body(body, mode, ws)
    except asyncio.CancelledError:
        raise HTTPException(status_code=409, detail="cancelled") from None
    finally:
        CURRENT["busy"] = False
        _TURN_TASK = None


async def _turn_body(body: PlanBody, mode: str, ws: Path) -> dict[str, Any]:
    spec = modes.spec(mode)
    try:
        available = await ollama_client.list_models()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Cannot reach Ollama: {e}") from e
    if not available:
        raise HTTPException(status_code=502, detail="No Ollama models.")
    wanted = body.model or spec["model"]
    choice = router.pick(
        wanted,
        heavy=bool(spec.get("heavy")),
        num_ctx=int(spec.get("num_ctx") or 16384),
        fallback=spec.get("fallback"),
    )
    loaded = router.ensure_loaded(choice)
    model = loaded["model"]
    CURRENT["mode"] = mode
    CURRENT["model"] = model

    if body.session_id:
        CURRENT["session"] = body.session_id
    doc = _live_doc(mode, model, title=body.goal[:60])
    sid = doc["id"]

    snippets = _gather_snippets(ws, body.goal, body.open_files)
    rules = load_rules()
    system = modes.system_prompt(mode)
    tail = session.prompt_tail(doc)
    if mode in ("ask", "quick"):
        open_bit = snippets if snippets and snippets != "(no file contents)" else ""
        user = (
            f"{tail}\n\n"
            + (f"Open file (context only):\n{open_bit}\n\n" if open_bit else "")
            + f"User:\n{body.goal.strip()}\n\nAnswer in plain language. Do not emit JSON."
        )
    else:
        context.ensure(ws)
        hits = context.search(ws, body.goal, limit=8)
        hit_txt = "\n".join(f"{h['path']}: {h['snip']}" for h in hits) or "(none)"
        user = (
            f"{rules}\n\n{tail}\n"
            f"Repo map:\n{context.map_files(ws, 40)}\n"
            f"Index hits:\n{hit_txt}\n"
            f"Open:\n{snippets}\nGoal:\n{body.goal.strip()}"
        )
    system, user, bud = budget.fit(system, user, num_ctx=int(spec.get("num_ctx") or 16384))
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    tool_names = list(spec.get("tools") or [])
    schemas = tools.schemas(tool_names)
    patches: list[dict[str, Any]] = []
    raw = ""
    usage: dict[str, Any] = {}
    try:
        if tool_names:
            data, patches, raw = await _tool_loop(ws, model, messages, schemas, spec)
        else:
            data = await ollama_client.chat(
                model,
                messages,
                num_ctx=int(spec.get("num_ctx") or 16384),
                keep_alive=str(spec.get("keep_alive") or "15m"),
                think=bool(spec.get("think")),
            )
            raw = ((data.get("message") or {}).get("content")) or ""
            parsed = _parse_plan_json(raw)
            patches = _hydrate_patches(ws, parsed.get("patches") or [])
            data["_parsed"] = parsed
        usage = _record_usage(data, int(spec.get("num_ctx") or 16384))
        usage["model"] = model
        usage["budget"] = bud
    except httpx.HTTPError as e:
        ok, why = cloud.allowed()
        if not ok:
            raise HTTPException(
                status_code=502,
                detail=f"Ollama chat failed: {e}. Cloud fallback: {why}",
            ) from e
        try:
            cloud_out = cloud.chat(messages)
        except Exception as ce:
            raise HTTPException(status_code=502, detail=f"Ollama failed; cloud failed: {ce}") from ce
        raw = cloud_out.get("text") or ""
        parsed = _parse_plan_json(raw)
        data = {"_parsed": parsed, "eval_count": (cloud_out.get("usage") or {}).get("completion_tokens")}
        usage = {"model": "cloud", "eval_count": data.get("eval_count"), "spent_usd": cloud_out.get("spent_usd")}
        patches = _hydrate_patches(ws, parsed.get("patches") or [])

    parsed = data.get("_parsed") or _parse_plan_json(raw)
    auto = bool(prefs.load().get("autosave"))
    session.append_turn(doc, "user", body.goal.strip(), persist=False)
    reply = _humanize_reply(raw, parsed)
    session.append_turn(doc, "assistant", reply[:4000], persist=False)
    doc["files"] = list({*doc.get("files", []), *[p["path"] for p in patches]})
    CURRENT["doc"] = doc
    if auto:
        _persist_doc()

    if mode == "plan" and parsed.get("plan"):
        plan_path = ws / "AGENT_PLAN.md"
        plan_path.write_text(
            "# Plan\n\n" + "\n".join(f"- {s}" for s in parsed["plan"]) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return {
        "provider": "local",
        "mode": mode,
        "model": model,
        "session": sid,
        "reply": reply,
        "plan": parsed.get("plan") or [],
        "patches": patches,
        "notes": loaded.get("notes") or [],
        "usage": usage,
        "raw": raw,
        "todos": CURRENT.get("todos") or [],
        "trusted_write": bool(prefs.load().get("trusted_write")),
    }


@app.post("/api/turn/stream")
async def turn_stream(body: PlanBody):
    async def events():
        global _TURN_TASK
        try:
            ws = resolve_workspace(body.workspace)
        except ValueError as e:
            yield _sse({"type": "error", "detail": str(e)})
            return
        mode = body.mode or CURRENT.get("mode") or "ask"
        if mode == "flush":
            yield _sse({"type": "error", "detail": "Use POST /api/flush"})
            return
        CURRENT["busy"] = True
        CURRENT["model_state"] = "loading"
        _TURN_TASK = asyncio.current_task()
        try:
            async for ev in _turn_stream_body(body, mode, ws):
                yield _sse(ev)
        except asyncio.CancelledError:
            yield _sse({"type": "error", "detail": "cancelled"})
        except HTTPException as e:
            yield _sse({"type": "error", "detail": e.detail})
        except Exception as e:
            yield _sse({"type": "error", "detail": str(e)})
        finally:
            CURRENT["busy"] = False
            _TURN_TASK = None
            yield _sse({"type": "end"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


async def _turn_stream_body(body: PlanBody, mode: str, ws: Path):
    spec = modes.spec(mode)
    try:
        available = await ollama_client.list_models()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Cannot reach Ollama: {e}") from e
    if not available:
        raise HTTPException(status_code=502, detail="No Ollama models.")
    wanted = body.model or spec["model"]
    choice = router.pick(
        wanted,
        heavy=bool(spec.get("heavy")),
        num_ctx=int(spec.get("num_ctx") or 16384),
        fallback=spec.get("fallback"),
    )
    loaded = router.ensure_loaded(choice)
    model = loaded["model"]
    CURRENT["mode"] = mode
    CURRENT["model"] = model
    if body.session_id:
        CURRENT["session"] = body.session_id
    doc = _live_doc(mode, model, title=body.goal[:60])
    yield {"type": "start", "mode": mode, "model": model, "session": doc["id"], "notes": loaded.get("notes") or []}

    snippets = _gather_snippets(ws, body.goal, body.open_files)
    rules = load_rules()
    system = modes.system_prompt(mode)
    tail = session.prompt_tail(doc)
    if mode in ("ask", "quick"):
        open_bit = snippets if snippets and snippets != "(no file contents)" else ""
        user = (
            f"{tail}\n\n"
            + (f"Open file (context only):\n{open_bit}\n\n" if open_bit else "")
            + f"User:\n{body.goal.strip()}\n\nAnswer in plain language. Do not emit JSON."
        )
    else:
        context.ensure(ws)
        hits = context.search(ws, body.goal, limit=8)
        hit_txt = "\n".join(f"{h['path']}: {h['snip']}" for h in hits) or "(none)"
        user = (
            f"{rules}\n\n{tail}\n"
            f"Repo map:\n{context.map_files(ws, 40)}\n"
            f"Index hits:\n{hit_txt}\n"
            f"Open:\n{snippets}\nGoal:\n{body.goal.strip()}"
        )
    system, user, bud = budget.fit(system, user, num_ctx=int(spec.get("num_ctx") or 16384))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    tool_names = list(spec.get("tools") or [])
    schemas = tools.schemas(tool_names)
    patches: list[dict[str, Any]] = []
    raw = ""
    last: dict[str, Any] = {}

    if tool_names:
        for _ in range(8):
            acc = ""
            calls: list[Any] = []
            async for ev in ollama_client.chat_events(
                model,
                messages,
                num_ctx=int(spec.get("num_ctx") or 16384),
                keep_alive=str(spec.get("keep_alive") or "15m"),
                think=False,
                tools=schemas,
            ):
                if ev.get("type") == "token":
                    yield ev
                elif ev.get("type") == "done":
                    acc = ev.get("content") or acc
                    calls = ev.get("tool_calls") or []
                    last = ev.get("raw") or {}
            raw = acc or raw
            if not calls:
                break
            messages.append({"role": "assistant", "content": acc, "tool_calls": calls})
            for call in calls:
                fn = call.get("function") or {}
                name = fn.get("name") or ""
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                yield {"type": "tool", "name": name, "args": args}
                if name not in tool_names:
                    result: Any = {"error": "tool not allowed in this mode"}
                else:
                    try:
                        result = await asyncio.to_thread(tools.run_tool, ws, name, args)
                    except Exception as e:
                        result = {"error": str(e)}
                if isinstance(result, dict) and result.get("todos") is not None:
                    CURRENT["todos"] = result.get("todos") or []
                    yield {"type": "todos", "todos": CURRENT["todos"]}
                if isinstance(result, dict) and (result.get("proposed") or result.get("written")):
                    patch = {
                        "path": result["path"],
                        "before": result.get("before") or "",
                        "after": result.get("after") or "",
                        "written": bool(result.get("written")),
                    }
                    patches.append(patch)
                    yield {"type": "patch", **patch}
                preview = json.dumps(result)[:1200]
                yield {"type": "tool_result", "name": name, "ok": not (isinstance(result, dict) and result.get("error")), "preview": preview}
                messages.append({"role": "tool", "content": preview[:2000]})
    else:
        async for ev in ollama_client.chat_events(
            model,
            messages,
            num_ctx=int(spec.get("num_ctx") or 16384),
            keep_alive=str(spec.get("keep_alive") or "15m"),
            think=bool(spec.get("think")),
        ):
            if ev.get("type") == "token":
                yield ev
            elif ev.get("type") == "done":
                raw = ev.get("content") or ""
                last = ev.get("raw") or {}

    parsed = _parse_plan_json(raw)
    extra = _hydrate_patches(ws, parsed.get("patches") or [])
    for p in extra:
        patches.append(p)
        yield {"type": "patch", **p}
    usage = _record_usage(last, int(spec.get("num_ctx") or 16384))
    usage["model"] = model
    usage["budget"] = bud
    auto = bool(prefs.load().get("autosave"))
    session.append_turn(doc, "user", body.goal.strip(), persist=False)
    reply = _humanize_reply(raw, parsed)
    session.append_turn(doc, "assistant", reply[:4000], persist=False)
    doc["files"] = list({*doc.get("files", []), *[p["path"] for p in patches]})
    CURRENT["doc"] = doc
    if auto:
        _persist_doc()
    if mode == "plan" and parsed.get("plan"):
        (ws / "AGENT_PLAN.md").write_text(
            "# Plan\n\n" + "\n".join(f"- {s}" for s in parsed["plan"]) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    yield {
        "type": "complete",
        "mode": mode,
        "model": model,
        "session": doc["id"],
        "reply": reply,
        "plan": parsed.get("plan") or [],
        "patches": patches,
        "notes": loaded.get("notes") or [],
        "usage": usage,
        "todos": CURRENT.get("todos") or [],
        "trusted_write": bool(prefs.load().get("trusted_write")),
    }


async def _tool_loop(
    ws: Path,
    model: str,
    messages: list[dict[str, Any]],
    schemas: list[dict[str, Any]],
    spec: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    patches: list[dict[str, Any]] = []
    last: dict[str, Any] = {}
    raw = ""
    for _ in range(6):
        last = await ollama_client.chat(
            model,
            messages,
            num_ctx=int(spec.get("num_ctx") or 16384),
            keep_alive=str(spec.get("keep_alive") or "15m"),
            think=False,
            tools=schemas,
        )
        msg = last.get("message") or {}
        raw = msg.get("content") or raw
        calls = msg.get("tool_calls") or []
        if not calls:
            break
        messages.append(msg)
        for call in calls:
            fn = (call.get("function") or {})
            name = fn.get("name") or ""
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if name not in (spec.get("tools") or []):
                result = {"error": "tool not allowed in this mode"}
            else:
                try:
                    result = tools.run_tool(ws, name, args)
                except Exception as e:
                    result = {"error": str(e)}
            if isinstance(result, dict) and result.get("todos") is not None:
                CURRENT["todos"] = result.get("todos") or []
            if isinstance(result, dict) and (result.get("proposed") or result.get("written")):
                patches.append(
                    {
                        "path": result["path"],
                        "before": result.get("before") or "",
                        "after": result.get("after") or "",
                        "written": bool(result.get("written")),
                    }
                )
            messages.append({"role": "tool", "content": json.dumps(result)[:2000]})
    parsed = _parse_plan_json(raw)
    last["_parsed"] = parsed
    extra = _hydrate_patches(ws, parsed.get("patches") or [])
    patches.extend(extra)
    return last, patches, raw


def _hydrate_patches(ws: Path, items: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in items:
        if not isinstance(p, dict):
            continue
        rel = str(p.get("path") or "").strip().replace("\\", "/")
        if not rel:
            continue
        try:
            target = resolve_in_workspace(ws, rel)
            before = target.read_text(encoding="utf-8") if target.is_file() else ""
            after = apply_one(before, p)
        except (ValueError, OSError, UnicodeDecodeError):
            continue
        out.append({"path": rel, "before": before, "after": after})
    return out


@app.post("/api/apply")
async def apply(body: ApplyBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
    except ValueError as e:
        raise _http_400(e) from e
    written: list[str] = []
    for patch in body.patches:
        target = resolve_in_workspace(ws, patch.path)
        before = target.read_text(encoding="utf-8") if target.is_file() else ""
        after = apply_one(before, patch.model_dump())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(after, encoding="utf-8", newline="\n")
        written.append(patch.path.replace("\\", "/"))
    return {"ok": True, "written": written}


@app.post("/api/term")
def api_term(body: TermBody) -> dict[str, Any]:
    try:
        ws = resolve_workspace(body.workspace)
        return term.run(ws, body.shell, body.command)
    except ValueError as e:
        raise _http_400(e) from e


def _gather_snippets(ws: Path, goal: str, open_files: list[str], max_chars: int = 4000) -> str:
    wanted: list[str] = [rel for rel in open_files if rel]
    goal_l = goal.lower()
    for rel in list_files(ws, limit=80):
        name = Path(rel).name.lower()
        if name in goal_l or rel.lower() in goal_l:
            wanted.append(rel)
    parts: list[str] = []
    used = 0
    seen: set[str] = set()
    for rel in wanted:
        key = rel.replace("\\", "/")
        if key in seen:
            continue
        seen.add(key)
        try:
            path = resolve_in_workspace(ws, key)
            if not path.is_file():
                continue
            rng = read_range(path, 1, 60)
            text = rng["text"]
        except (ValueError, OSError, UnicodeDecodeError):
            continue
        chunk = f"--- {key} L{rng['start']}-{rng['end']}/{rng['total']} ---\n{text}\n"
        if used + len(chunk) > max_chars:
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n".join(parts) if parts else "(no file contents)"


THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.I)


def _humanize_reply(raw: str, parsed: dict[str, Any] | None = None) -> str:
    text = THINK_RE.sub("", raw or "").strip()
    if parsed:
        for key in ("reply", "answer", "text", "message"):
            if parsed.get(key):
                return str(parsed[key]).strip()
    blob = text
    fenced = JSON_FENCE.search(text)
    if fenced:
        blob = fenced.group(1)
    data: Any = None
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                data = None
        if data is None:
            start, end = text.find("{"), text.rfind("}")
            if start >= 0 and end > start:
                try:
                    data = json.loads(text[start : end + 1])
                except json.JSONDecodeError:
                    data = None
    if isinstance(data, list):
        vals = [str(x.get("value")) for x in data if isinstance(x, dict) and x.get("value") is not None]
        if vals:
            return "\n".join(vals).strip()
    if isinstance(data, dict):
        for key in ("reply", "answer", "text", "message", "value"):
            if data.get(key):
                return str(data[key]).strip()
    return text


def _parse_plan_json(raw: str) -> dict[str, Any]:
    m = JSON_FENCE.search(raw)
    blob = m.group(1) if m else None
    if blob is None:
        stripped = raw.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            blob = stripped
    if not blob:
        return {"plan": [], "reply": raw.strip(), "patches": []}
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        return {"plan": [], "reply": raw.strip(), "patches": []}
    if not isinstance(data, dict):
        return {"plan": [], "reply": raw.strip(), "patches": []}
    return data


if __name__ == "__main__":
    import uvicorn

    print("\n  Personal Coding Agent sidecar")
    print(f"  http://127.0.0.1:{PORT}\n")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="info")
