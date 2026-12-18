"""Release CPU RAM / mmap / pagefile commit after Ollama unloads a model.

Ollama stop drops GPU VRAM. Weights that spilled to host RAM, GGUF mmap
(standby pages backed by SSD), and leftover llama-server still hold host
memory until we trim working sets, purge the standby list, and kill runners.
"""

from __future__ import annotations

import ctypes
import gc
import subprocess
import time
from ctypes import wintypes
from typing import Any

# Do not kill the Ollama daemon — only inference children that hold weights.
_KILL_NAMES = {
    "ollama_llama_server.exe",
    "llama-server.exe",
    "llama_server.exe",
}

# ntdll SystemMemoryListInformation
_SYSTEM_MEMORY_LIST_INFORMATION = 80
_MEMORY_EMPTY_WORKING_SETS = 2
_MEMORY_PURGE_STANDBY_LIST = 4
_MEMORY_PURGE_LOW_PRIORITY_STANDBY = 5

_SE_INCREASE_QUOTA = "SeIncreaseQuotaPrivilege"
_SE_PROFILE_SINGLE = "SeProfileSingleProcessPrivilege"


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]


class TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [
        ("PrivilegeCount", wintypes.DWORD),
        ("Privileges", LUID_AND_ATTRIBUTES),
    ]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

_HANDLE = ctypes.c_void_p
_kernel32.GetCurrentProcess.restype = _HANDLE
_kernel32.GetCurrentProcess.argtypes = []
_kernel32.OpenProcess.restype = _HANDLE
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [_HANDLE]
_kernel32.SetProcessWorkingSetSize.restype = wintypes.BOOL
_kernel32.SetProcessWorkingSetSize.argtypes = [_HANDLE, ctypes.c_size_t, ctypes.c_size_t]
_psapi.EmptyWorkingSet.restype = wintypes.BOOL
_psapi.EmptyWorkingSet.argtypes = [_HANDLE]
_advapi32.OpenProcessToken.restype = wintypes.BOOL
_advapi32.OpenProcessToken.argtypes = [_HANDLE, wintypes.DWORD, ctypes.POINTER(_HANDLE)]
_advapi32.LookupPrivilegeValueW.restype = wintypes.BOOL
_advapi32.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(LUID)]
_advapi32.AdjustTokenPrivileges.restype = wintypes.BOOL
_advapi32.AdjustTokenPrivileges.argtypes = [
    _HANDLE,
    wintypes.BOOL,
    ctypes.POINTER(TOKEN_PRIVILEGES),
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.DWORD),
]


def reclaim_host() -> dict[str, Any]:
    """Best-effort: stop leftover runners, drop working sets, purge file cache."""
    out: dict[str, Any] = {
        "killed": [],
        "empty_working_set": False,
        "purge_standby": False,
        "purge_low_standby": False,
        "empty_all_working_sets": False,
        "errors": [],
    }
    gc.collect()
    out["killed"] = _kill_runners()
    time.sleep(0.2)
    ok, err = _empty_working_set_self()
    out["empty_working_set"] = ok
    if err:
        out["errors"].append(err)
    for name in ("ollama.exe",):
        trimmed, terr = _empty_working_set_named(name)
        if trimmed:
            out["empty_working_set"] = True
        if terr:
            out["errors"].append(terr)
    priv_ok, perr = _enable_trim_privileges()
    if perr:
        out["errors"].append(perr)
        out["privileges"] = False
    else:
        out["privileges"] = priv_ok
    out["empty_all_working_sets"] = _memory_list_command(_MEMORY_EMPTY_WORKING_SETS)
    out["purge_standby"] = _memory_list_command(_MEMORY_PURGE_STANDBY_LIST)
    out["purge_low_standby"] = _memory_list_command(_MEMORY_PURGE_LOW_PRIORITY_STANDBY)
    gc.collect()
    return out


def _kill_runners() -> list[str]:
    killed: list[str] = []
    for name in sorted(_KILL_NAMES):
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["taskkill", "/F", "/IM", name],
                capture_output=True,
                text=True,
                timeout=8,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
            if proc.returncode == 0:
                killed.append(name)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            continue
    return killed


def _trim_working_set(handle: object) -> bool:
    ok = bool(_psapi.EmptyWorkingSet(handle))
    if not ok:
        ok = bool(_kernel32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value))
    return ok


def _empty_working_set_self() -> tuple[bool, str | None]:
    try:
        handle = _kernel32.GetCurrentProcess()
        ok = _trim_working_set(handle)
        if ok:
            return True, None
        return False, f"EmptyWorkingSet self failed err={ctypes.get_last_error()}"
    except Exception as e:
        return False, str(e)[:160]


def _empty_working_set_named(image: str) -> tuple[bool, str | None]:
    pids = _pids_for(image)
    any_ok = False
    last_err: str | None = None
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_QUERY_LIMITED = 0x1000
    access = PROCESS_SET_QUOTA | PROCESS_QUERY_LIMITED
    for pid in pids:
        h = _kernel32.OpenProcess(access, False, pid)
        if not h:
            last_err = f"OpenProcess {image} pid={pid} err={ctypes.get_last_error()}"
            continue
        try:
            if _trim_working_set(h):
                any_ok = True
            else:
                last_err = f"EmptyWorkingSet {image} pid={pid} err={ctypes.get_last_error()}"
        finally:
            _kernel32.CloseHandle(h)
    return any_ok, last_err if not any_ok else None


def _pids_for(image: str) -> list[int]:
    want = image.lower()
    pids: list[int] = []
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=8,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return pids
    for line in (proc.stdout or "").splitlines():
        parts = [p.strip().strip('"') for p in line.split(",")]
        if len(parts) < 2:
            continue
        if parts[0].lower() != want:
            continue
        try:
            pids.append(int(parts[1]))
        except ValueError:
            continue
    return pids


def _enable_trim_privileges() -> tuple[bool, str | None]:
    TOKEN_ADJUST_PRIVILEGES = 0x0020
    TOKEN_QUERY = 0x0008
    SE_PRIVILEGE_ENABLED = 0x00000002
    handle = _HANDLE()
    if not _advapi32.OpenProcessToken(
        _kernel32.GetCurrentProcess(),
        TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
        ctypes.byref(handle),
    ):
        return False, f"OpenProcessToken failed err={ctypes.get_last_error()}"
    ok_any = False
    err: str | None = None
    try:
        for name in (_SE_INCREASE_QUOTA, _SE_PROFILE_SINGLE):
            luid = LUID()
            if not _advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
                err = f"LookupPrivilegeValue {name} failed err={ctypes.get_last_error()}"
                continue
            tp = TOKEN_PRIVILEGES()
            tp.PrivilegeCount = 1
            tp.Privileges.Luid = luid
            tp.Privileges.Attributes = SE_PRIVILEGE_ENABLED
            ctypes.set_last_error(0)
            if _advapi32.AdjustTokenPrivileges(handle, False, ctypes.byref(tp), 0, None, None):
                last = ctypes.get_last_error()
                if last == 0:
                    ok_any = True
                else:
                    err = f"AdjustTokenPrivileges {name} not granted err={last} (admin for full SSD cache purge)"
            else:
                err = f"AdjustTokenPrivileges {name} failed err={ctypes.get_last_error()}"
    finally:
        if handle:
            _kernel32.CloseHandle(handle)
    return ok_any, err


def _memory_list_command(cmd: int) -> bool:
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtSetSystemInformation.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
    ]
    ntdll.NtSetSystemInformation.restype = ctypes.c_long
    value = ctypes.c_int(cmd)
    status = ntdll.NtSetSystemInformation(
        _SYSTEM_MEMORY_LIST_INFORMATION,
        ctypes.byref(value),
        ctypes.sizeof(value),
    )
    return int(status) == 0


def page_mib(snap: dict[str, Any]) -> tuple[int, int]:
    used = int(snap.get("ram_used_mib") or 0)
    page = int(snap.get("page_used_mib") or 0)
    return used, page
