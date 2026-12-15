#!/usr/bin/env python3
"""Read-only Arknights PC memory feasibility probe.

Safety contract:
* read-only: no writes, no injection, no clicks, no game start/stop;
* no full-process dump and no credential collection;
* failed fields are ``unknown`` with value null, never zero/empty inventory;
* diagnostic only; never drives the route planner.

If PROCESS_VM_READ is denied, this reports the exact Win32 error and leaves all
game fields unknown. An elevated launcher is provided separately.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as _dt
import json
import os
import struct
import sys
from ctypes import wintypes
from typing import Any, Dict, List, Optional

HANDLE = wintypes.HANDLE
SIZE_T = ctypes.c_size_t
LPVOID = ctypes.c_void_p
LPCVOID = ctypes.c_void_p
LPWSTR = ctypes.c_wchar_p
LPDWORD = ctypes.POINTER(wintypes.DWORD)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
TOKEN_INTEGRITY_LEVEL = 25
ERROR_NO_MORE_FILES = 18
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


def _invalid_handle(handle) -> bool:
    return (not handle) or handle == INVALID_HANDLE_VALUE

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
version = ctypes.WinDLL("version", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD),
                ("dwHighDateTime", wintypes.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * 256),
        ("szExePath", wintypes.WCHAR * 260),
    ]


class TOKEN_ELEVATION_STRUCT(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


# -- complete Win32 declarations (64-bit safe) --------------------------------
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = HANDLE
kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentProcess.argtypes = []
kernel32.GetCurrentProcess.restype = HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [HANDLE, wintypes.DWORD, LPWSTR, LPDWORD]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetProcessTimes.argtypes = [HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
                                     ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [HANDLE, LPCVOID, LPVOID, SIZE_T,
                                       ctypes.POINTER(SIZE_T)]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = HANDLE
kernel32.Process32FirstW.argtypes = [HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.Module32FirstW.argtypes = [HANDLE, ctypes.POINTER(MODULEENTRY32W)]
kernel32.Module32FirstW.restype = wintypes.BOOL
kernel32.Module32NextW.argtypes = [HANDLE, ctypes.POINTER(MODULEENTRY32W)]
kernel32.Module32NextW.restype = wintypes.BOOL

advapi32.OpenProcessToken.argtypes = [HANDLE, wintypes.DWORD, ctypes.POINTER(HANDLE)]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [HANDLE, ctypes.c_int, LPVOID,
                                         wintypes.DWORD, LPDWORD]
advapi32.GetTokenInformation.restype = wintypes.BOOL
advapi32.GetSidSubAuthorityCount.argtypes = [LPVOID]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthority.argtypes = [LPVOID, wintypes.DWORD]
advapi32.GetSidSubAuthority.restype = LPDWORD

version.GetFileVersionInfoSizeW.argtypes = [LPWSTR, LPDWORD]
version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
version.GetFileVersionInfoW.argtypes = [LPWSTR, wintypes.DWORD, wintypes.DWORD, LPVOID]
version.GetFileVersionInfoW.restype = wintypes.BOOL
version.VerQueryValueW.argtypes = [LPCVOID, LPWSTR, ctypes.POINTER(LPVOID),
                                   ctypes.POINTER(wintypes.UINT)]
version.VerQueryValueW.restype = wintypes.BOOL
shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL


def _err() -> int:
    return int(ctypes.get_last_error())


def _filetime_iso(ft: FILETIME) -> Optional[str]:
    ticks = (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)
    if ticks <= 0:
        return None
    return (_dt.datetime(1601, 1, 1, tzinfo=_dt.timezone.utc)
            + _dt.timedelta(microseconds=ticks / 10)).isoformat()


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _pe_arch(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as fh:
            head = fh.read(0x200)
        if len(head) < 0x40 or head[:2] != b"MZ":
            return None
        off = int.from_bytes(head[0x3C:0x40], "little")
        with open(path, "rb") as fh:
            fh.seek(off)
            pe = fh.read(6)
        if len(pe) < 6 or pe[:4] != b"PE\0\0":
            return None
        machine = int.from_bytes(pe[4:6], "little")
        return {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine, f"unknown:0x{machine:04x}")
    except Exception:
        return None


def _pe_file_version(path: str) -> Optional[str]:
    if not path:
        return None
    try:
        dummy = wintypes.DWORD()
        size = version.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(path, 0, size, buf):
            return None
        ptr = LPVOID()
        length = wintypes.UINT()
        if not version.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)) or not ptr:
            return None
        values = ctypes.cast(ptr, ctypes.POINTER(wintypes.DWORD))
        ms, ls = values[2], values[3]
        return f"{ms >> 16}.{ms & 0xffff}.{ls >> 16}.{ls & 0xffff}"
    except Exception:
        return None


def _integrity_name(rid: int) -> str:
    # Windows integrity RID values (verified against whoami /groups):
    # 0x1000 Low, 0x2000 Medium, 0x3000 High, 0x4000 System, 0x5000 Protected.
    names = {
        0x0000: "untrusted",
        0x1000: "low",
        0x2000: "medium",
        0x3000: "high",
        0x4000: "system",
        0x5000: "protected",
    }
    return names.get(int(rid), f"unknown:0x{int(rid):x}")


def _integrity(handle: HANDLE) -> Optional[str]:
    token = HANDLE()
    if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        size = wintypes.DWORD()
        advapi32.GetTokenInformation(token, TOKEN_INTEGRITY_LEVEL, None, 0,
                                     ctypes.byref(size))
        if not size.value:
            return None
        buf = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(token, TOKEN_INTEGRITY_LEVEL, buf, size.value,
                                            ctypes.byref(size)):
            return None
        sid = ctypes.cast(buf, ctypes.POINTER(LPVOID))[0]
        if not sid:
            return None
        count = advapi32.GetSidSubAuthorityCount(sid).contents.value
        rid = advapi32.GetSidSubAuthority(sid, count - 1).contents.value
        return _integrity_name(rid)
    finally:
        kernel32.CloseHandle(token)


def _token_elevation(handle: HANDLE) -> Optional[bool]:
    token = HANDLE()
    if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        value = TOKEN_ELEVATION_STRUCT()
        size = wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(value),
                                            ctypes.sizeof(value), ctypes.byref(size)):
            return None
        return bool(value.TokenIsElevated)
    finally:
        kernel32.CloseHandle(token)


def _elevated() -> bool:
    return bool(shell32.IsUserAnAdmin())


def find_process(exe_name: str = "Arknights.exe") -> Optional[int]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if _invalid_handle(snap):
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        target = exe_name.lower()
        while ok:
            if str(entry.szExeFile).lower() == target:
                return int(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snap)


def reader_access() -> List[Dict[str, Any]]:
    pid = int(os.getpid())
    attempts = []
    for name, access in (("PROCESS_QUERY_LIMITED_INFORMATION", PROCESS_QUERY_LIMITED_INFORMATION),
                         ("PROCESS_QUERY_INFORMATION", PROCESS_QUERY_INFORMATION),
                         ("PROCESS_VM_READ", PROCESS_VM_READ)):
        h = kernel32.OpenProcess(access, False, pid)
        attempts.append({"access": name, "ok": not _invalid_handle(h),
                         "win32Error": None if not _invalid_handle(h) else _err()})
        if not _invalid_handle(h):
            kernel32.CloseHandle(h)
    return attempts


def process_info(pid: int) -> Dict[str, Any]:
    out: Dict[str, Any] = {"pid": pid}
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    out["queryAccess"] = {"access": "PROCESS_QUERY_LIMITED_INFORMATION",
                          "ok": not _invalid_handle(h),
                          "win32Error": None if not _invalid_handle(h) else _err()}
    qh = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid)
    out["queryInformationAccess"] = {"access": "PROCESS_QUERY_INFORMATION",
                                     "ok": not _invalid_handle(qh),
                                     "win32Error": None if not _invalid_handle(qh) else _err()}
    if not _invalid_handle(qh):
        kernel32.CloseHandle(qh)
    if _invalid_handle(h):
        err = _err()
        out.update({"status": "error", "error": f"OpenProcess(QUERY_LIMITED) failed: {err}",
                    "win32Error": err})
        return out
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            out["path"] = buf.value
        created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if kernel32.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(exited),
                                    ctypes.byref(kernel), ctypes.byref(user)):
            out["startedAt"] = _filetime_iso(created)
        out["targetIntegrity"] = _integrity(h) or "unknown"
        out["targetElevation"] = _token_elevation(h)
        out["status"] = "queried"
        out["exeFileVersion"] = _pe_file_version(out.get("path") or "")
        out["exeArchitecture"] = _pe_arch(out.get("path") or "")
    finally:
        kernel32.CloseHandle(h)
    return out


def modules(pid: int) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    meta: Dict[str, Any] = {"snapshotCreated": False, "firstError": None,
                            "enumerationError": None, "empty": True}
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if _invalid_handle(snap):
        meta["snapshotError"] = _err()
        return [], meta
    meta["snapshotCreated"] = True
    try:
        entry = MODULEENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        out: List[Dict[str, Any]] = []
        ok = kernel32.Module32FirstW(snap, ctypes.byref(entry))
        if not ok:
            meta["firstError"] = _err()
            return [], meta
        while True:
            out.append({
                "name": str(entry.szModule),
                "base": hex(ctypes.cast(entry.modBaseAddr, ctypes.c_void_p).value or 0),
                "size": int(entry.modBaseSize),
                "path": str(entry.szExePath),
            })
            ok = kernel32.Module32NextW(snap, ctypes.byref(entry))
            if not ok:
                err = _err()
                if err != ERROR_NO_MORE_FILES:
                    meta["enumerationError"] = err
                break
        meta["empty"] = not out
        return out, meta
    finally:
        kernel32.CloseHandle(snap)


def _unknown_fields(reason: str, sampled_at: str, exe_file_version: Optional[str]):
    field_names = [
        "collectibles", "processedGoods", "squadRoster", "squadCurrent",
        "operatorLevels", "operatorElite", "operatorSkills",
    ]
    return {
        name: {
            "status": "unknown",
            "reason": reason,
            "source": "read-only-memory-adapter",
            "sampledAt": sampled_at,
            "clientVersion": None,
            "exeFileVersion": exe_file_version,
            "value": None,
        }
        for name in field_names
    }


def _read_qword(h, address: int):
    buf = ctypes.create_string_buffer(8)
    got = SIZE_T(0)
    ok = kernel32.ReadProcessMemory(h, ctypes.c_void_p(address), buf, 8, ctypes.byref(got))
    if not ok or got.value != 8:
        return None, (None if ok else _err())
    return struct.unpack("<Q", buf.raw)[0], None


def _run_chain(h, mods: List[Dict[str, Any]], spec: str) -> Dict[str, Any]:
    """Read one explicitly supplied module-relative qword chain.

    spec = "GameAssembly.dll+0x8b396f8:0xb8:0x30"
    """
    head, *offsets = spec.split(":")
    if "+" not in head:
        return {"ok": False, "spec": spec, "error": "expected module+offset"}
    mod_name, off_text = head.rsplit("+", 1)
    try:
        initial_offset = int(off_text, 0)
        offsets = [int(x, 0) for x in offsets]
    except ValueError:
        return {"ok": False, "spec": spec, "error": "bad offset"}
    mod = next((m for m in mods if m.get("name", "").lower() == mod_name.lower()), None)
    if mod is None:
        return {"ok": False, "spec": spec, "error": f"module not found: {mod_name}"}
    base = int(mod["base"], 16)
    address = base + initial_offset
    steps = []
    current = address
    for index, extra in enumerate([0] + offsets):
        if index:
            current = steps[-1]["next"] + extra if steps and steps[-1].get("next") is not None else None
            if current is None:
                break
        value, err = _read_qword(h, current)
        step = {
            "step": index,
            "address": hex(current),
            "moduleRelative": hex(current - base) if current >= base else None,
            "offset": hex(extra),
            "ok": value is not None,
            "win32Error": err,
            "value": hex(value) if value is not None else None,
        }
        if value is None:
            steps.append(step)
            return {"ok": False, "spec": spec, "module": mod["name"],
                    "base": hex(base), "steps": steps, "error": "read failed",
                    "blockedAt": "chain-read"}
        step["next"] = value
        steps.append(step)
    final = steps[-1]["next"]
    final_bytes = None
    if final is not None:
        buf = ctypes.create_string_buffer(256)
        got = SIZE_T(0)
        ok = kernel32.ReadProcessMemory(h, ctypes.c_void_p(final), buf, 256, ctypes.byref(got))
        final_bytes = {
            "ok": bool(ok),
            "read": int(got.value),
            "win32Error": None if ok else _err(),
            "previewHex": buf.raw[:int(got.value)].hex() if ok else None,
        }
    return {
        "ok": True,
        "spec": spec,
        "module": mod["name"],
        "base": hex(base),
        "steps": steps,
        "final": hex(final) if final is not None else None,
        "finalBytes": final_bytes,
    }


def probe(pid: Optional[int] = None, read_addresses: Optional[List[int]] = None,
          chain_spec: Optional[str] = None, read_size: int = 64) -> Dict[str, Any]:
    sampled_at = _now_iso()
    if pid is None:
        pid = find_process("Arknights.exe")
    result: Dict[str, Any] = {
        "schemaVersion": 2,
        "source": "read-only-memory-adapter",
        "sampledAt": sampled_at,
        "pid": pid,
        "probeElevated": _elevated(),
        "readerPid": os.getpid(),
        "readerAccess": reader_access(),
        "currentIntegrity": _integrity(kernel32.GetCurrentProcess()) or "unknown",
        "currentTokenElevation": _token_elevation(kernel32.GetCurrentProcess()),
        "targetIntegrity": "unknown",
        "targetTokenElevation": None,
        "clientVersion": None,
        "exeFileVersion": None,
        "exeArchitecture": None,
        "process": None,
        "modules": [],
        "vmRead": {"status": "not-attempted"},
        "accessAttempts": [],
        "fields": {},
        "runIdentity": {"runId": None, "layer": None, "processStart": None},
        "limitations": [
            "Read-only probe; no writes/injection/clicking.",
            "No full process dump and no credential collection.",
            "Missing/failed fields are unknown, never zero/empty inventory.",
            "Not merged into planner; map remains image-based.",
        ],
    }
    if not pid:
        result["fields"] = _unknown_fields("process-not-found", sampled_at, None)
        result["blockedAt"] = "find_process"
        return result
    info = process_info(pid)
    result["process"] = info
    result["targetIntegrity"] = info.get("targetIntegrity", "unknown")
    result["targetTokenElevation"] = info.get("targetElevation")
    result["exeFileVersion"] = info.get("exeFileVersion")
    result["exeArchitecture"] = info.get("exeArchitecture")
    result["runIdentity"]["processStart"] = info.get("startedAt")
    result["accessAttempts"].append(info.get("queryAccess"))
    if info.get("queryInformationAccess"):
        result["accessAttempts"].append(info.get("queryInformationAccess"))
    if info.get("status") != "queried":
        result["fields"] = _unknown_fields("process-query-denied", sampled_at,
                                           info.get("exeFileVersion"))
        result["blockedAt"] = "process-query"
        return result
    try:
        mods, mod_meta = modules(pid)
        result["modules"] = mods
        result["modulesMeta"] = mod_meta
        result["modulesStatus"] = "observed" if mods else (
            "empty" if mod_meta.get("snapshotCreated") and not mod_meta.get("firstError")
            and not mod_meta.get("enumerationError") else "error")
        if not mods:
            result["modulesError"] = mod_meta
    except Exception as exc:  # noqa: BLE001
        result["modulesStatus"] = "error"
        result["modulesError"] = str(exc)
    h = kernel32.OpenProcess(PROCESS_VM_READ, False, pid)
    vm_err = None if not _invalid_handle(h) else _err()
    result["accessAttempts"].append({
        "access": "PROCESS_VM_READ", "ok": not _invalid_handle(h),
        "win32Error": vm_err,
    })
    if _invalid_handle(h):
        err = vm_err
        result["vmRead"] = {"status": "denied", "win32Error": err,
                            "meaning": "PROCESS_VM_READ not granted; cannot read game fields"}
        result["fields"] = _unknown_fields(f"vm-read-denied:{err}", sampled_at,
                                           info.get("exeFileVersion"))
        result["blockedAt"] = "OpenProcess(PROCESS_VM_READ)"
        return result
    result["vmRead"] = {"status": "granted"}
    if read_addresses:
        reads = []
        for addr in read_addresses:
            buf = ctypes.create_string_buffer(read_size)
            got = SIZE_T(0)
            ok = kernel32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, read_size, ctypes.byref(got))
            err = None if ok else _err()
            reads.append({"address": hex(addr), "ok": ok, "read": int(got.value),
                          "win32Error": err,
                          "previewHex": buf.raw[:int(got.value)].hex() if ok else None})
        result["manualReads"] = reads
    if chain_spec:
        result["chainReads"] = _run_chain(h, result.get("modules") or [], chain_spec)
    # A successful handle is not a successful field read. Verify one small,
    # non-dump read from a module base before reporting any field support.
    mods = result.get("modules") or []
    if mods:
        base = int(mods[0]["base"], 16)
        buf = ctypes.create_string_buffer(16)
        got = SIZE_T(0)
        ok = kernel32.ReadProcessMemory(h, ctypes.c_void_p(base), buf, 16, ctypes.byref(got))
        err = None if ok else _err()
        result["smallRead"] = {"status": "ok" if ok else "error",
                               "module": mods[0]["name"], "address": hex(base),
                               "requested": 16, "read": int(got.value),
                               "win32Error": err,
                               "previewHex": buf.raw[:int(got.value)].hex() if ok else None}
        if not ok:
            kernel32.CloseHandle(h)
            result["fields"] = _unknown_fields(f"small-read-denied:{err}", sampled_at,
                                               info.get("exeFileVersion"))
            result["blockedAt"] = "ReadProcessMemory small block"
            return result
    else:
        result["smallRead"] = {"status": "unknown", "reason": "no module base available"}
    kernel32.CloseHandle(h)
    # VM_READ is not enough: no structure/offset is asserted in this prototype.
    result["fields"] = _unknown_fields("structure-offsets-not-established", sampled_at,
                                       info.get("exeFileVersion"))
    result["blockedAt"] = "structure/offset discovery"
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--read", action="append", default=[], help="bounded address hex")
    ap.add_argument("--chain", default=None, help="module+offset:offsets pointer chain")
    ap.add_argument("--read-size", type=int, default=64)
    args = ap.parse_args()
    result = probe(args.pid, [int(x, 0) for x in args.read] or None, args.chain, args.read_size)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
