#!/usr/bin/env python3
"""Launch only memory_probe.py through Windows UAC (runas).

This does not elevate DeepSeek Harness, the web server, or the game. It launches
one auditable read-only probe subprocess and waits for its diagnostic file.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from typing import Optional

HANDLE = wintypes.HANDLE
SEE_MASK_NOCLOSEPROCESS = 0x00000040
SW_SHOWNORMAL = 1
ERROR_CANCELLED = 1223
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", ctypes.c_ulong),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIcon", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
shell32.ShellExecuteExW.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.GetExitCodeProcess.argtypes = [HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=45.0)
    ap.add_argument("--read", action="append", default=[])
    ap.add_argument("--chain", default=None)
    ap.add_argument("--read-size", type=int, default=64)
    ap.add_argument("--script", default="memory_probe.py",
                    choices=["memory_probe.py", "memory_relic_collector.py",
                             "memory_table_probe.py", "memory_type_probe.py",
                             "memory_name_probe.py"])
    ap.add_argument("--script-path", default=None,
                    help="absolute path to an audited read-only probe script")
    ap.add_argument("--names", default=None)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--topic", default=None)
    ap.add_argument("--ids-file", default=None)
    ap.add_argument("--ids", default=None)
    args = ap.parse_args()
    root = os.path.dirname(os.path.abspath(__file__))
    if args.script_path:
        script = os.path.abspath(args.script_path)
    else:
        script = os.path.join(root, args.script)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        os.remove(out)
    except FileNotFoundError:
        pass
    if args.script_path:
        if args.pid is None:
            raise SystemExit("--pid is required for --script-path")
        params = f'"{script}" --pid {int(args.pid)} --out "{out}"'
        if args.topic:
            params += f' --topic "{args.topic}"'
        if args.ids_file:
            params += f' --ids-file "{os.path.abspath(args.ids_file)}"'
        elif args.ids:
            params += f' --ids "{args.ids}"'
    elif args.script == "memory_table_probe.py":
        if args.pid is None:
            raise SystemExit("--pid is required for memory_table_probe.py")
        if not (args.ids_file or args.ids):
            raise SystemExit("--ids-file or --ids is required for memory_table_probe.py")
        params = f'"{script}" --pid {int(args.pid)} --out "{out}"'
        if args.topic:
            params += f' --topic "{args.topic}"'
        if args.ids_file:
            params += f' --ids-file "{os.path.abspath(args.ids_file)}"'
        elif args.ids:
            params += f' --ids "{args.ids}"'
    elif args.script in ("memory_type_probe.py", "memory_name_probe.py"):
        if args.pid is None:
            raise SystemExit("--pid is required for memory_table_probe.py")
        params = f'"{script}" --pid {int(args.pid)} --out "{out}"'
    elif args.script == "memory_relic_collector.py":
        pid_arg = f' --pid {int(args.pid)}' if args.pid is not None else ""
        params = (f'"{script}"{pid_arg} --out "{out}" --retries {int(args.retries)}'
                  + (f' --names "{os.path.abspath(args.names)}"' if args.names else ""))
    else:
        if args.pid is None:
            raise SystemExit("--pid is required for memory_probe.py")
        params = f'"{script}" --pid {int(args.pid)} --out "{out}"' + "".join(
            f' --read {x}' for x in args.read) + (f' --read-size {args.read_size}') + (f' --chain "{args.chain}"' if args.chain else "")
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = sys.executable
    info.lpParameters = params
    info.lpDirectory = root
    info.nShow = SW_SHOWNORMAL
    ok = shell32.ShellExecuteExW(ctypes.byref(info))
    if not ok:
        err = ctypes.get_last_error()
        print(json.dumps({
            "ok": False,
            "stage": "ShellExecuteExW(runas)",
            "win32Error": err,
            "cancelled": err == ERROR_CANCELLED,
            "note": "UAC declined/cancelled or launcher unavailable; no retry",
        }, ensure_ascii=False, indent=1))
        return 2
    code: Optional[int] = None
    wait = kernel32.WaitForSingleObject(info.hProcess, int(args.timeout * 1000))
    if wait == WAIT_OBJECT_0:
        ec = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(ec)):
            code = int(ec.value)
    kernel32.CloseHandle(info.hProcess)
    es = None
    if os.path.exists(out):
        try:
            es = json.load(open(out, encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            es = {"readError": str(exc)}
    print(json.dumps({
        "ok": wait == WAIT_OBJECT_0 and es is not None and "error" not in (es or {}),
        "stage": "wait",
        "wait": "signaled" if wait == WAIT_OBJECT_0 else ("timeout" if wait == WAIT_TIMEOUT else hex(wait)),
        "exitCode": code,
        "out": out,
        "result": es,
        "note": "UAC child only; DS/service/game not elevated",
    }, ensure_ascii=False, indent=1))
    return 0 if wait == WAIT_OBJECT_0 and es is not None else 3


if __name__ == "__main__":
    raise SystemExit(main())
