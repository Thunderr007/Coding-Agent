"""Read-only hardware snapshot. Never fed to a model. NVML + ctypes, not per-poll nvidia-smi."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from typing import Any

CACHE_S = 3.0
CACHE_GEN_S = 0.9
FALLBACK = {
    "gpu_name": "NVIDIA GeForce RTX 5060 Laptop GPU",
    "vram_total_mib": 8192,
    "ram_total_mib": 32768,
    "cpu_name": "unknown",
}

_cache: dict[str, Any] | None = None
_cache_at = 0.0
_nvml = None
_nvml_dev = None
_cpu_sample: tuple[int, int, int] | None = None
_page_avail_last: int | None = None


def snapshot(force: bool = False, max_age: float | None = None) -> dict[str, Any]:
    global _cache, _cache_at
    now = time.time()
    age = CACHE_S if max_age is None else max_age
    if not force and _cache is not None and (now - _cache_at) < age:
        out = dict(_cache)
        out["cached"] = True
        return out
    data = _collect()
    _cache = data
    _cache_at = now
    data["cached"] = False
    return dict(data)


def nvidia_smi_verify() -> dict[str, Any]:
    """One-shot verify after flush. Not used for the live panel."""
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        return {"ok": False, "error": str(e)}
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout or "nvidia-smi")[:200]}
    line = (proc.stdout or "").strip().splitlines()
    if not line:
        return {"ok": False, "error": "empty"}
    parts = [p.strip() for p in line[0].split(",")]
    return {
        "ok": True,
        "vram_used_mib": _num(parts[0]) if parts else None,
        "vram_total_mib": _num(parts[1]) if len(parts) > 1 else None,
        "gpu_util_pct": _num(parts[2]) if len(parts) > 2 else None,
    }


def _collect() -> dict[str, Any]:
    errors: list[str] = []
    assumed = False
    gpu = _nvml_gpu()
    if gpu.get("error"):
        errors.append(str(gpu.pop("error")))
        assumed = True
        gpu = {
            "gpu_name": FALLBACK["gpu_name"],
            "vram_total_mib": FALLBACK["vram_total_mib"],
            "vram_used_mib": None,
            "vram_free_mib": FALLBACK["vram_total_mib"],
            "gpu_util_pct": None,
            "gpu_temp_c": None,
            "gpu_power_w": None,
            "source": "fallback",
        }
    ram = _ram_cpu()
    if ram.get("error"):
        errors.append(str(ram.pop("error")))
        assumed = True
        ram.setdefault("ram_total_mib", FALLBACK["ram_total_mib"])
        ram.setdefault("ram_free_mib", None)
        ram.setdefault("cpu_name", FALLBACK["cpu_name"])
    loaded = _ollama_ps()
    if loaded.get("error"):
        errors.append(str(loaded.pop("error")))
    return {
        "ts": int(time.time()),
        "assumed": assumed,
        **gpu,
        **{k: v for k, v in ram.items() if k != "error"},
        "ollama_loaded": loaded.get("models") or [],
        "errors": errors,
    }


def _nvml_lib():
    global _nvml, _nvml_dev
    if _nvml is False:
        return None, None
    if _nvml is not None:
        return _nvml, _nvml_dev
    names = ("nvml.dll", r"C:\Windows\System32\nvml.dll", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll")
    lib = None
    for n in names:
        try:
            lib = ctypes.WinDLL(n)
            break
        except OSError:
            continue
    if lib is None:
        _nvml = False
        return None, None
    if lib.nvmlInit_v2() != 0:
        _nvml = False
        return None, None
    handle = ctypes.c_void_p()
    if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
        _nvml = False
        return None, None
    _nvml = lib
    _nvml_dev = handle
    return lib, handle


class _NvmlMem(ctypes.Structure):
    _fields_ = [
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("used", ctypes.c_ulonglong),
    ]


class _NvmlUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


def _nvml_gpu() -> dict[str, Any]:
    lib, handle = _nvml_lib()
    if not lib or not handle:
        return {"error": "nvml unavailable"}
    name_buf = ctypes.create_string_buffer(96)
    lib.nvmlDeviceGetName(handle, name_buf, 96)
    mem = _NvmlMem()
    lib.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(mem))
    util = _NvmlUtil()
    lib.nvmlDeviceGetUtilizationRates(handle, ctypes.byref(util))
    temp = ctypes.c_uint()
    lib.nvmlDeviceGetTemperature(handle, 0, ctypes.byref(temp))
    power = ctypes.c_uint()
    p_ok = lib.nvmlDeviceGetPowerUsage(handle, ctypes.byref(power)) == 0
    total = int(mem.total // (1024 * 1024))
    used = int(mem.used // (1024 * 1024))
    free = int(mem.free // (1024 * 1024))
    gpu_name = name_buf.value.decode("utf-8", errors="replace") or FALLBACK["gpu_name"]
    return {
        "gpu_name": gpu_name,
        "vram_total_mib": total,
        "vram_used_mib": used,
        "vram_free_mib": free,
        "gpu_util_pct": int(util.gpu),
        "gpu_temp_c": int(temp.value),
        "gpu_power_w": round(power.value / 1000.0, 1) if p_ok else None,
        "source": "nvml",
    }


def _ram_cpu() -> dict[str, Any]:
    fast = _ram_cpu_ctypes()
    if fast:
        return fast
    return _ram_cpu_cim()


def _ram_cpu_ctypes() -> dict[str, Any] | None:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        return None
    global _page_avail_last
    total = int(stat.ullTotalPhys // (1024 * 1024))
    free = int(stat.ullAvailPhys // (1024 * 1024))
    page_total = int(stat.ullTotalPageFile // (1024 * 1024))
    page_avail = int(stat.ullAvailPageFile // (1024 * 1024))
    page_used = max(0, page_total - page_avail)
    swap_active = False
    if _page_avail_last is not None and (_page_avail_last - page_avail) >= 64:
        swap_active = True
    _page_avail_last = page_avail
    threads = os.cpu_count()
    return {
        "cpu_name": _cpu_name(),
        "cpu_cores": threads,
        "cpu_threads": threads,
        "ram_total_mib": total,
        "ram_free_mib": free,
        "ram_used_mib": max(0, total - free),
        "cpu_pct": _cpu_pct_ctypes(),
        "page_total_mib": page_total,
        "page_avail_mib": page_avail,
        "page_used_mib": page_used,
        "swap_active": swap_active,
    }


def _cpu_name() -> str:
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        )
        name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        winreg.CloseKey(key)
        return str(name).strip()
    except Exception:
        return FALLBACK.get("cpu_name") or "CPU"


def _cpu_pct_ctypes() -> float | None:
    global _cpu_sample

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    def ft(t: FILETIME) -> int:
        return (int(t.dwHighDateTime) << 32) + int(t.dwLowDateTime)

    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    cur = (ft(idle), ft(kernel), ft(user))
    prev = _cpu_sample
    _cpu_sample = cur
    if not prev:
        return 0.0
    idle_d = cur[0] - prev[0]
    total = (cur[1] - prev[1]) + (cur[2] - prev[2])
    if total <= 0:
        return 0.0
    busy = total - idle_d
    return round(max(0.0, min(100.0, 100.0 * busy / total)), 1)


def _ram_cpu_cim() -> dict[str, Any]:
    ps = (
        "$p=Get-CimInstance Win32_Processor;"
        "$c=Get-CimInstance Win32_ComputerSystem;"
        "$o=Get-CimInstance Win32_OperatingSystem;"
        "$load=($p | Measure-Object -Property LoadPercentage -Average).Average;"
        "if ($load -eq $null) { $load = 0 };"
        "Write-Output ($p.Name+'|'+$p.NumberOfCores+'|'+$p.NumberOfLogicalProcessors"
        "+'|'+$c.TotalPhysicalMemory+'|'+$o.FreePhysicalMemory+'|'+$load)"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=12,
            encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        return {"error": f"cim: {e}"}
    if proc.returncode != 0:
        return {"error": (proc.stderr or "cim failed")[:200]}
    raw = (proc.stdout or "").strip().splitlines()
    if not raw:
        return {"error": "cim empty"}
    bits = raw[-1].split("|")
    if len(bits) < 5:
        return {"error": "cim parse"}
    total_b = int(float(bits[3]))
    free_kb = int(float(bits[4]))
    ram_total = total_b // (1024 * 1024)
    ram_free = free_kb // 1024
    cpu_pct = None
    if len(bits) >= 6:
        try:
            cpu_pct = round(float(bits[5]), 1)
        except ValueError:
            cpu_pct = None
    return {
        "cpu_name": bits[0].strip(),
        "cpu_cores": int(bits[1]),
        "cpu_threads": int(bits[2]),
        "ram_total_mib": ram_total,
        "ram_free_mib": ram_free,
        "ram_used_mib": max(0, ram_total - ram_free),
        "cpu_pct": cpu_pct,
        "page_total_mib": None,
        "page_avail_mib": None,
        "page_used_mib": None,
        "swap_active": False,
    }


def _ollama_ps() -> dict[str, Any]:
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception as e:
        return {"error": f"ollama ps: {e}", "models": []}
    models = []
    for m in data.get("models") or []:
        size = int(m.get("size") or 0)
        vram = int(m.get("size_vram") or 0)
        split = round(100.0 * vram / size, 1) if size else None
        models.append(
            {
                "name": m.get("name") or m.get("model"),
                "size_mib": int(size / (1024 * 1024)),
                "size_vram_mib": int(vram / (1024 * 1024)),
                "gpu_split_pct": split,
                "cpu_split_pct": round(100.0 - split, 1) if split is not None else None,
            }
        )
    return {"models": models}


def _num(s: str) -> float | int | None:
    try:
        v = float(s)
        return int(v) if v == int(v) else v
    except (TypeError, ValueError):
        return None
