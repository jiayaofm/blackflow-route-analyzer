#!/usr/bin/env python3
"""One-shot root type diagnostic; read-only, bounded addresses only."""

from __future__ import annotations

import argparse
import json
import os
import struct
from typing import Any, Dict

import memory_relic_collector as c
import memory_probe

ROOTS = {"0x188b70030": 0x8B70030, "0x188b79fb8": 0x8B79FB8}


def _qwords(raw: bytes) -> list:
    return [hex(struct.unpack_from("<Q", raw, i)[0]) for i in range(0, len(raw) - 7, 8)]


def _raw_cstring(handle, pointer: int, max_bytes: int = 128) -> Dict[str, Any]:
    if not pointer:
        return {"pointer": "0x0", "ok": False, "reason": "null"}
    raw, err, got = c._read(handle, pointer, max_bytes)
    if not raw:
        return {"pointer": hex(pointer), "ok": False, "reason": "read", "win32Error": err}
    zero = raw.find(b"\x00")
    body = raw[:zero] if zero >= 0 else raw
    return {
        "pointer": hex(pointer), "ok": True, "read": got,
        "terminated": zero >= 0, "hex": body.hex(),
        "ascii": "".join(chr(x) if 32 <= x < 127 else "." for x in body),
        "latin1": body.decode("latin-1", "replace"),
        "utf8": body.decode("utf-8", "replace"),
    }


def _object(handle, address: int) -> Dict[str, Any]:
    raw, err, got = c._read(handle, address, 0x40)
    out = {"address": hex(address), "read": got, "win32Error": err,
           "hex": raw.hex() if raw else None}
    if raw:
        out["firstQword"] = hex(struct.unpack_from("<Q", raw, 0)[0])
        out["qword10"] = hex(struct.unpack_from("<Q", raw, 0x10)[0])
        out["qword18"] = hex(struct.unpack_from("<Q", raw, 0x18)[0])
        out["qwords"] = _qwords(raw)
    return out


def probe(pid: int) -> Dict[str, Any]:
    info = memory_probe.process_info(pid)
    mods, _ = memory_probe.modules(pid)
    mod = next((m for m in mods if m.get("name", "").lower() == "gameassembly.dll"), None)
    result: Dict[str, Any] = {"pid": pid, "process": info, "module": mod, "roots": {}}
    if not mod:
        result["blockedAt"] = "module"
        return result
    base = int(mod["base"], 16)
    result["moduleBase"] = hex(base)
    handle = c._open(pid)
    if not handle:
        result.update({"blockedAt": "OpenProcess", "win32Error": c._err()})
        return result
    try:
        for name, rva in ROOTS.items():
            static_addr = base + rva
            static_value, err = c._q(handle, static_addr)
            row: Dict[str, Any] = {
                "rva": hex(rva), "staticAddress": hex(static_addr),
                "staticValue": hex(static_value) if static_value is not None else None,
                "staticWin32Error": err,
            }
            if not static_value:
                row["status"] = "null-static"
                result["roots"][name] = row
                continue
            row["root"] = _object(handle, static_value)
            klass = static_value
            row["classPointer"] = hex(klass)
            row["classObject"] = _object(handle, klass) if klass else None
            # Il2CppClass: root+0x10 = name, root+0x18 = namespace.
            name_ptr = c._q(handle, static_value + 0x10)[0]
            ns_ptr = c._q(handle, static_value + 0x18)[0]
            row["classNamePointer"] = hex(name_ptr) if name_ptr else None
            row["namespacePointer"] = hex(ns_ptr) if ns_ptr else None
            row["classNameRaw"] = _raw_cstring(handle, name_ptr or 0)
            row["namespaceRaw"] = _raw_cstring(handle, ns_ptr or 0)
            b8, b8_err = c._q(handle, static_value + 0xB8)
            row["plusB8"] = {"value": hex(b8) if b8 is not None else None,
                             "win32Error": b8_err,
                             "address": hex(static_value + 0xB8)}
            init_flag, init_err = c._i32(handle, static_value + 0xE0)
            row["initFlagE0"] = {"value": init_flag, "win32Error": init_err}
            if b8:
                block, block_err, got = c._read(handle, b8, 0x80)
                row["plusB8Block"] = {
                    "address": hex(b8), "read": got, "win32Error": block_err,
                    "hex": block.hex() if block else None,
                    "qwords": _qwords(block) if block else None,
                }
                row["plusB8_18"] = hex(c._q(handle, b8 + 0x18)[0] or 0)
                row["plusB8_8"] = hex(c._q(handle, b8 + 0x8)[0] or 0)
            # Type inference: if A+0x10 points back at A or into code, it is
            # not a class; class pointer is the first qword of a managed object.
            row["typeVerdict"] = (
                "il2cpp-class-candidate" if row["classNameRaw"].get("ok")
                and row["namespaceRaw"].get("ok") else "class-layout-not-proven"
            )
            result["roots"][name] = row
        result["status"] = "ok"
    finally:
        c._close(handle)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = probe(args.pid)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "w", encoding="utf-8").write(text)
    print(text)
    return 0 if result.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
