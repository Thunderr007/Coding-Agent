from __future__ import annotations

import subprocess
import time
from typing import Any

import hw
import ollama_client
import reclaim

HEAVY_MARK = ("35b", "ud-q4_k_m")
# gemma4:e4b crashes llama-server on this RTX 5060 (CUDA flash-attn, exit 0xc0000409).
UNSAFE = ("gemma4",)
WINDOWS_MARGIN_MIB = 4096
KV_HEAVY_MIB = 3072


def model_sizes() -> dict[str, int]:
    sizes: dict[str, int] = {}
    for m in ollama_client.list_models_detail():
        name = m.get("name")
        if name:
            sizes[name] = int((m.get("size") or 0) / (1024 * 1024))
    return sizes


def pick(wanted: str, *, heavy: bool = False, num_ctx: int = 16384, fallback: str | None = None) -> dict[str, Any]:
    snap = hw.snapshot()
    sizes = model_sizes()
    installed = list(sizes)
    loaded = [m.get("name") for m in (snap.get("ollama_loaded") or []) if m.get("name")]
    vram_free = snap.get("vram_free_mib") or 0
    ram_free = snap.get("ram_free_mib") or 0
    notes: list[str] = []

    name = wanted if wanted in sizes else _closest(wanted, installed)
    if name is None:
        name = installed[0] if installed else wanted
        notes.append("wanted model not installed")
    if _is_unsafe(name):
        notes.append(f"skip {name}: crashes Ollama on this GPU (CUDA flash-attn)")
        alt = _smallest_fit(sizes, int(vram_free)) or next(
            (n for n in installed if not _is_unsafe(n) and not _is_heavy(n)), None
        )
        name = alt or name

    size = sizes.get(name) or 0
    if heavy or _is_heavy(name):
        need = size + KV_HEAVY_MIB + WINDOWS_MARGIN_MIB
        have = int(ram_free) + int(vram_free)
        if have < need:
            notes.append(f"refuse heavy {name}: need ~{need} MiB RAM+VRAM, have {have}")
            fb = fallback if fallback in sizes else _smallest_fit(sizes, int(vram_free))
            name = fb or (installed[0] if installed else name)
            size = sizes.get(name) or 0
            heavy = False
    elif size and int(vram_free) < int(size * 1.05):
        alt = _smallest_fit(sizes, int(vram_free))
        if alt and alt != name:
            notes.append(f"{name} (~{size} MiB) may not fit free VRAM {vram_free}; using {alt}")
            name = alt
            size = sizes.get(name) or 0

    same = name in loaded
    return {
        "model": name,
        "size_mib": size,
        "already_loaded": same,
        "heavy": heavy or _is_heavy(name),
        "notes": notes,
        "hw": {k: snap.get(k) for k in ("vram_free_mib", "ram_free_mib", "assumed", "gpu_name")},
        "num_ctx": num_ctx,
    }


def preload(wanted: str | None) -> dict[str, Any]:
    """Pick a safe model, unload others if needed, then load into VRAM."""
    t0 = time.time()
    spec_model = wanted or "qwen3.5:9b"
    choice = pick(spec_model, heavy=_is_heavy(spec_model), num_ctx=8192, fallback="qwen3:8b")
    loaded = ensure_loaded(choice)
    name = loaded["model"]
    ollama_client.preload(name, keep_alive="15m")
    hw.snapshot(force=True)
    ms = round((time.time() - t0) * 1000)
    return {
        "ok": True,
        "model": name,
        "notes": loaded.get("notes") or [],
        "unloaded": loaded.get("unloaded") or [],
        "load_ms": ms,
        "already_loaded": bool(loaded.get("already_loaded")),
    }


def ensure_loaded(choice: dict[str, Any]) -> dict[str, Any]:
    name = choice["model"]
    snap = hw.snapshot()
    loaded = [m.get("name") for m in (snap.get("ollama_loaded") or []) if m.get("name")]
    if name in loaded and len(loaded) == 1:
        return {**choice, "unloaded": []}
    unloaded: list[str] = []
    if choice.get("heavy") or any(_is_heavy(x) for x in loaded) or (loaded and loaded != [name]):
        for old in loaded:
            if old != name:
                stop_model(old)
                unloaded.append(old)
    hw.snapshot(force=True)
    return {**choice, "unloaded": unloaded}


def stop_model(name: str) -> None:
    subprocess.run(
        ["ollama", "stop", name],
        capture_output=True,
        text=True,
        timeout=60,
        encoding="utf-8",
        errors="replace",
    )


def _cli_ps_names() -> list[str]:
    try:
        proc = subprocess.run(
            ["ollama", "ps"],
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
    names: list[str] = []
    for i, line in enumerate((proc.stdout or "").splitlines()):
        line = line.strip()
        if not line or i == 0 and line.upper().startswith("NAME"):
            continue
        names.append(line.split()[0])
    return names


def flush_all(extra: list[str] | None = None) -> dict[str, Any]:
    before = hw.snapshot(force=True)
    seen: list[str] = []
    leftover: list[str] = []
    for _ in range(8):
        names = []
        for n in (
            list(extra or [])
            + [m.get("name") for m in (hw.snapshot(force=True).get("ollama_loaded") or [])]
            + ollama_client.running_names()
            + _cli_ps_names()
        ):
            if n and n not in names:
                names.append(n)
        if not names:
            leftover = []
            break
        for n in names:
            if n not in seen:
                seen.append(n)
            try:
                ollama_client.unload(n)
            except Exception:
                stop_model(n)
        leftover = ollama_client.running_names() or _cli_ps_names()
        if not leftover:
            break
        time.sleep(0.45)
    host = reclaim.reclaim_host()
    time.sleep(0.35)
    verify = hw.nvidia_smi_verify()
    after = hw.snapshot(force=True)
    leftover = after.get("ollama_loaded") or leftover
    vram_b = before.get("vram_used_mib") or 0
    vram_a = after.get("vram_used_mib") or 0
    ram_b, page_b = reclaim.page_mib(before)
    ram_a, page_a = reclaim.page_mib(after)
    freed_vram_gb = max(0.0, (float(vram_b) - float(vram_a or 0)) / 1024.0)
    freed_ram_gb = max(0.0, (float(ram_b) - float(ram_a or 0)) / 1024.0)
    freed_page_gb = max(0.0, (float(page_b) - float(page_a or 0)) / 1024.0)
    return {
        "stopped": seen,
        "vram_free_before": before.get("vram_free_mib"),
        "vram_free_after": after.get("vram_free_mib"),
        "ram_free_before": before.get("ram_free_mib"),
        "ram_free_after": after.get("ram_free_mib"),
        "page_used_before": before.get("page_used_mib"),
        "page_used_after": after.get("page_used_mib"),
        "still_loaded": leftover,
        "cleared": not leftover,
        "host_reclaim": host,
        "freed_vram_gb": round(freed_vram_gb, 2),
        "freed_ram_gb": round(freed_ram_gb, 2),
        "freed_page_gb": round(freed_page_gb, 2),
        "verify": verify,
    }


def _is_heavy(name: str) -> bool:
    n = (name or "").lower()
    return any(m in n for m in HEAVY_MARK)


def _is_unsafe(name: str) -> bool:
    n = (name or "").lower()
    return any(m in n for m in UNSAFE)


def _closest(wanted: str, installed: list[str]) -> str | None:
    w = wanted.lower()
    for n in installed:
        if n.lower() == w or w in n.lower() or n.lower() in w:
            return n
    return None


def _smallest_fit(sizes: dict[str, int], vram_free: int) -> str | None:
    fit = [
        (n, s)
        for n, s in sizes.items()
        if s and s * 1.05 <= vram_free and not _is_heavy(n) and not _is_unsafe(n)
    ]
    if not fit:
        return None
    fit.sort(key=lambda x: x[1])
    prefer = [x for x in fit if "coder" in x[0].lower() or "qwen" in x[0].lower()]
    return (prefer[-1] if prefer else fit[-1])[0]
