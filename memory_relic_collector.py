#!/usr/bin/env python3
"""Repeatable read-only Arknights current-run relic collector.

Safety:
* read-only ReadProcessMemory; no writes/injection/clicks;
* no full-process/scene scan, no dump;
* every run recomputes the module base and RVA chain; heap addresses are never
  accepted as replay input;
* missing/elevation-denied data stays unknown, never an empty inventory;
* diagnostic only; never writes planner state.

Run normally (ordinary DS): attempts PROCESS_VM_READ and reports denial.
For UAC, launch this file through memory_probe_elevated.py --script.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as _dt
import json
import os
import struct
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
from ctypes import wintypes

import memory_probe

PROCESS_VM_READ = 0x0010
SIZE_T = ctypes.c_size_t
STATIC_RVA = 0x8BF0220  # 0x188bf0220 - 0x180000000
MAX_ENTRIES = 512
MAX_STRING = 256
MAX_RETRIES = 3

# Dictionary<TKey,TValue> / object offsets, using the same observed layout as
# the bounded probe. These are not used without the chain/class checks.
OBJ_HEADER = 0x10
DICT_BUCKETS = 0x10
DICT_ENTRIES = 0x18
DICT_COUNT = 0x20
DICT_FREE_LIST = 0x24
DICT_FREE_COUNT = 0x28
DICT_VERSION = 0x2C
ARRAY_LENGTH = 0x18
ARRAY_DATA = 0x20
ENTRY_SIZE = 0x18
ENTRY_HASH = 0x00
ENTRY_NEXT = 0x04
ENTRY_KEY = 0x08
ENTRY_VALUE = 0x10

# Relic / Game / CurrentData / Inventory field offsets.
RELIC_INDEX = 0x10
RELIC_ID = 0x18
RELIC_COUNT = 0x20
RELIC_LAYER = 0x24
RELIC_TS = 0x28
RELIC_USED = 0x30
GAME_UID = 0x10
GAME_THEME = 0x18
GAME_MODE = 0x20
GAME_MODE_GRADE = 0x24
GAME_DIFFICULT = 0x38
CURRENT_PLAYER = 0x10
CURRENT_INVENTORY = 0x20
CURRENT_GAME = 0x28
INVENTORY_RELIC = 0x10


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def _err() -> Optional[int]:
    return ctypes.get_last_error() or None


def _open(pid: int):
    return memory_probe.kernel32.OpenProcess(PROCESS_VM_READ, False, pid)


def _close(handle) -> None:
    if handle:
        memory_probe.kernel32.CloseHandle(handle)


def _read(handle, address: int, size: int) -> Tuple[Optional[bytes], Optional[int], int]:
    if not address:
        return None, None, 0
    buf = ctypes.create_string_buffer(size)
    got = SIZE_T(0)
    ok = memory_probe.kernel32.ReadProcessMemory(
        handle, ctypes.c_void_p(address), buf, size, ctypes.byref(got))
    if not ok:
        return None, _err(), int(got.value)
    return buf.raw[:got.value], None, int(got.value)


def _q(handle, address: int) -> Tuple[Optional[int], Optional[int]]:
    raw, err, got = _read(handle, address, 8)
    if raw is None or len(raw) != 8:
        return None, err
    return struct.unpack("<Q", raw)[0], None


def _i32(handle, address: int) -> Tuple[Optional[int], Optional[int]]:
    raw, err, got = _read(handle, address, 4)
    if raw is None or len(raw) != 4:
        return None, err
    return struct.unpack("<i", raw)[0], None


def _decode_il2cpp_string(handle, pointer: int) -> Dict[str, Any]:
    """Decode System.String: object+0x10 int32 length, +0x14 UTF-16LE."""
    if not pointer:
        return {"ok": False, "reason": "null-string-pointer", "value": None}
    raw, err, got = _read(handle, pointer, OBJ_HEADER + 4)
    if raw is None or len(raw) < OBJ_HEADER + 4:
        return {"ok": False, "reason": "string-header-read", "win32Error": err, "read": got, "value": None}
    length = struct.unpack_from("<i", raw, OBJ_HEADER)[0]
    if length < 0 or length > MAX_STRING:
        return {"ok": False, "reason": "string-length-out-of-range", "length": length, "value": None}
    if length == 0:
        return {"ok": True, "length": 0, "value": "", "bytes": 0}
    nbytes = length * 2
    chars, err, got = _read(handle, pointer + OBJ_HEADER + 4, nbytes)
    if chars is None or len(chars) != nbytes:
        return {"ok": False, "reason": "string-chars-read", "win32Error": err,
                "requested": nbytes, "read": got, "value": None}
    return {"ok": True, "length": length, "value": chars.decode("utf-16le", "replace"),
            "bytes": len(chars)}


def _decode_cstring(handle, pointer: int, max_bytes: int = MAX_STRING) -> Dict[str, Any]:
    """Decode a native NUL-terminated C string (Il2CppClass.name), bounded.

    This is deliberately different from ``_decode_il2cpp_string``: the class
    name field is ``const char*``, not a managed System.String with a length
    header.
    """
    if not pointer:
        return {"ok": False, "reason": "null-cstring-pointer", "value": None,
                "source": "native-cstring"}
    raw, err, got = _read(handle, pointer, max_bytes)
    if raw is None or len(raw) == 0:
        return {"ok": False, "reason": "cstring-read", "win32Error": err,
                "read": got, "value": None, "source": "native-cstring"}
    end = raw.find(b"\x00")
    if end < 0:
        return {"ok": False, "reason": "cstring-unterminated", "read": got,
                "maxBytes": max_bytes, "value": None, "source": "native-cstring"}
    try:
        value = raw[:end].decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "reason": "cstring-utf8", "read": got,
                "value": None, "source": "native-cstring"}
    return {"ok": True, "value": value, "bytes": end, "source": "native-cstring"}


def _process_identity(pid: int) -> Dict[str, Any]:
    info = memory_probe.process_info(pid)
    return {
        "pid": pid,
        "path": info.get("path"),
        "startedAt": info.get("startedAt"),
        "exeFileVersion": info.get("exeFileVersion"),
        "exeArchitecture": info.get("exeArchitecture"),
        "status": info.get("status"),
    }


def _module(pid: int, name: str) -> Optional[Dict[str, Any]]:
    mods, _meta = memory_probe.modules(pid)
    return next((m for m in mods if m.get("name", "").lower() == name.lower()), None)


def _resolve_chain(handle, base: int) -> Dict[str, Any]:
    steps = []

    def step(label: str, address: int, offset: int = 0, deref: bool = True):
        if deref:
            value, err = _q(handle, address)
        else:
            value, err = address, None
        row = {"label": label, "address": hex(address) if address else None,
               "offset": hex(offset), "value": hex(value) if value is not None else None,
               "ok": value is not None, "win32Error": err}
        steps.append(row)
        return value

    static_addr = base + STATIC_RVA
    cls = step("cls", static_addr)
    if cls is None:
        return {"ok": False, "steps": steps, "blockedAt": "static"}
    p1 = step("p1", cls + 0x20)
    if p1 is None:
        return {"ok": False, "steps": steps, "blockedAt": "p1"}
    p2 = step("p2", p1 + 0xC0)
    if p2 is None:
        return {"ok": False, "steps": steps, "blockedAt": "p2"}
    p3 = step("p3", p2)
    if p3 is None:
        return {"ok": False, "steps": steps, "blockedAt": "p3"}
    sf = step("sf", p3 + 0xB8)
    if sf is None:
        return {"ok": False, "steps": steps, "blockedAt": "sf"}
    instance = step("instance", sf)
    if instance is None:
        return {"ok": False, "steps": steps, "blockedAt": "instance"}
    model = step("model", instance + 0x20)
    if model is None:
        return {"ok": False, "steps": steps, "blockedAt": "model"}
    rlv2 = step("rlv2", model + 0x128)
    if rlv2 is None:
        return {"ok": False, "steps": steps, "blockedAt": "rlv2"}
    current = step("current", rlv2 + 0x10)
    if current is None:
        return {"ok": False, "steps": steps, "blockedAt": "current"}
    inventory = step("inventory", current + 0x20)
    if inventory is None:
        return {"ok": False, "steps": steps, "blockedAt": "inventory"}
    relic = step("relic", inventory + 0x10)
    if not relic:
        return {"ok": False, "steps": steps, "blockedAt": "relic-null",
                "reason": "Inventory.relic is null (no current-run container)"}
    return {"ok": True, "steps": steps, "current": current, "inventory": inventory,
            "relic": relic, "staticAddress": static_addr}


def _class_name(handle, object_pointer: int) -> Dict[str, Any]:
    klass, err = _q(handle, object_pointer)
    if klass is None:
        return {"ok": False, "reason": "class-pointer", "win32Error": err,
                "source": "native-cstring"}
    name_ptr, err = _q(handle, klass + 0x10)
    if name_ptr is None:
        return {"ok": False, "reason": "class-name-pointer", "win32Error": err,
                "source": "native-cstring"}
    # Il2CppClass.name is const char*; do not parse it as a managed string.
    return _decode_cstring(handle, name_ptr)


def _read_dictionary(handle, address: int) -> Dict[str, Any]:
    raw, err, got = _read(handle, address, 0x40)
    if raw is None or len(raw) < 0x38:
        return {"ok": False, "reason": "dictionary-header-read", "win32Error": err,
                "read": got, "address": hex(address)}
    buckets = struct.unpack_from("<Q", raw, DICT_BUCKETS)[0]
    entries = struct.unpack_from("<Q", raw, DICT_ENTRIES)[0]
    count = struct.unpack_from("<i", raw, DICT_COUNT)[0]
    free_list = struct.unpack_from("<i", raw, DICT_FREE_LIST)[0]
    free_count = struct.unpack_from("<i", raw, DICT_FREE_COUNT)[0]
    version = struct.unpack_from("<i", raw, DICT_VERSION)[0]
    if count < 0 or count > MAX_ENTRIES:
        return {"ok": False, "reason": "dictionary-count-out-of-range", "count": count,
                "address": hex(address)}
    if not entries:
        return {"ok": False, "reason": "dictionary-null-entries", "address": hex(address)}
    arr_raw, arr_err, arr_got = _read(handle, entries, ARRAY_DATA)
    if arr_raw is None or len(arr_raw) < ARRAY_DATA:
        return {"ok": False, "reason": "entries-array-header", "win32Error": arr_err,
                "read": arr_got, "address": hex(entries)}
    array_length = struct.unpack_from("<Q", arr_raw, ARRAY_LENGTH)[0]
    if array_length < count or array_length > MAX_ENTRIES + 1:
        return {"ok": False, "reason": "entries-array-length", "length": array_length,
                "count": count, "address": hex(entries)}
    items = []
    entry_base = entries + ARRAY_DATA
    slots_read = 0
    for index in range(array_length):
        raw_entry, entry_err, entry_got = _read(handle, entry_base + index * ENTRY_SIZE, ENTRY_SIZE)
        if raw_entry is None or len(raw_entry) != ENTRY_SIZE:
            return {"ok": False, "reason": "entry-read", "index": index,
                    "win32Error": entry_err, "read": entry_got}
        slots_read += 1
        h = struct.unpack_from("<i", raw_entry, ENTRY_HASH)[0]
        nxt = struct.unpack_from("<i", raw_entry, ENTRY_NEXT)[0]
        key = struct.unpack_from("<Q", raw_entry, ENTRY_KEY)[0]
        value = struct.unpack_from("<Q", raw_entry, ENTRY_VALUE)[0]
        if not key or not value:
            continue
        items.append({"index": index, "hash": h, "next": nxt, "keyPtr": hex(key),
                      "valuePtr": hex(value)})
    if len(items) != count:
        return {"ok": False, "reason": "dictionary-valid-count-mismatch",
                "count": count, "validItems": len(items), "arrayLength": array_length,
                "freeCount": free_count, "address": hex(address)}
    return {"ok": True, "address": hex(address), "buckets": hex(buckets),
            "entries": hex(entries), "count": count, "freeList": free_list,
            "freeCount": free_count, "version": version,
            "arrayLength": array_length, "entryBase": hex(entry_base),
            "slotsRead": slots_read, "items": items}


def _read_relic(handle, item: Dict[str, Any]) -> Dict[str, Any]:
    key_data = _decode_il2cpp_string(handle, int(item["keyPtr"], 16))
    value_ptr = int(item["valuePtr"], 16)
    value_class = _class_name(handle, value_ptr)
    raw, err, got = _read(handle, value_ptr, 0x38)
    if raw is None or len(raw) < 0x38:
        return {"ok": False, "key": key_data.get("value"), "reason": "relic-value-read",
                "win32Error": err, "read": got}
    index_data = _decode_il2cpp_string(handle, struct.unpack_from("<Q", raw, RELIC_INDEX)[0])
    id_data = _decode_il2cpp_string(handle, struct.unpack_from("<Q", raw, RELIC_ID)[0])
    count = struct.unpack_from("<i", raw, RELIC_COUNT)[0]
    layer = struct.unpack_from("<i", raw, RELIC_LAYER)[0]
    ts = struct.unpack_from("<q", raw, RELIC_TS)[0]
    used = bool(raw[RELIC_USED])
    return {
        "ok": True,
        "key": key_data.get("value") if key_data.get("ok") else None,
        "index": index_data.get("value") if index_data.get("ok") else None,
        "id": id_data.get("value") if id_data.get("ok") else None,
        "class": value_class.get("value") if value_class.get("ok") else None,
        "count": count, "layer": layer, "ts": ts, "used": used,
        "keyDecode": key_data, "idDecode": id_data,
    }


def _read_entries(handle, dictionary: Dict[str, Any]) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for item in dictionary.get("items") or []:
        relic = _read_relic(handle, item)
        if not relic.get("ok"):
            return {"ok": False, "reason": "relic-read", "detail": relic}
        relic["kind"] = _classify(relic)
        entries.append(relic)
    return {"ok": True, "entries": entries}


def _container_signature(dictionary: Dict[str, Any]) -> Tuple[Any, ...]:
    return tuple(dictionary.get(k) for k in (
        "address", "buckets", "entries", "count", "freeList", "freeCount",
        "version", "arrayLength", "entryBase"))


def _entry_values_changed(before: List[Dict[str, Any]],
                          after: List[Dict[str, Any]]) -> bool:
    if len(before) != len(after):
        return True
    fields = ("key", "id", "count", "layer", "used")
    for old, new in zip(before, after):
        if any(old.get(k) != new.get(k) for k in fields):
            return True
    return False


def _read_identity(handle, current: int) -> Dict[str, Any]:
    game, err = _q(handle, current + CURRENT_GAME)
    out = {"game": hex(game) if game else None, "readError": err,
           "uid": None, "theme": None, "mode": None, "modeGrade": None,
           "difficult": None, "status": "unknown"}
    if not game:
        out["reason"] = "game-null"
        return out
    out["gameClass"] = _class_name(handle, game)
    uid_ptr, _ = _q(handle, game + GAME_UID)
    theme_ptr, _ = _q(handle, game + GAME_THEME)
    mode, _ = _i32(handle, game + GAME_MODE)
    grade, _ = _i32(handle, game + GAME_MODE_GRADE)
    difficult, _ = _i32(handle, game + GAME_DIFFICULT)
    out["uid"] = _decode_il2cpp_string(handle, uid_ptr or 0)
    out["theme"] = _decode_il2cpp_string(handle, theme_ptr or 0)
    out["mode"] = mode
    out["modeGrade"] = grade
    out["difficult"] = difficult
    if out["theme"].get("ok") and out["theme"].get("value"):
        out["status"] = "theme-confirmed"
    return out


def _classify(entry: Dict[str, Any]) -> str:
    ident = (entry.get("id") or "") + " " + (entry.get("key") or "")
    return "band" if "band" in ident.lower() else "collectible"


def _attach_names(entries: List[Dict[str, Any]], name_map: Optional[Dict[str, str]]) -> None:
    for entry in entries:
        ident = entry.get("id") or entry.get("key")
        entry["name"] = (name_map or {}).get(ident) if ident else None
        entry["nameStatus"] = "joined" if entry["name"] else "unknown"


def collect(pid: Optional[int] = None, names: Optional[Dict[str, str]] = None,
            retries: int = MAX_RETRIES) -> Dict[str, Any]:
    if pid is None:
        pid = memory_probe.find_process("Arknights.exe")
    result: Dict[str, Any] = {
        "schemaVersion": 1, "source": "memory_relic_collector",
        "capturedAt": _now(), "pid": pid, "status": "unknown",
        "identity": {}, "container": {}, "entries": [],
        "collectibleEntryCount": None, "collectibleSumCount": None,
        "bandEntryCount": None, "rawEntryCount": None,
        "chain": {}, "errors": [],
        "limitations": ["read-only; heap addresses are diagnostic and not replay inputs",
                        "names only via itemId join; no LZHAM/asset unpacking"],
    }
    if not pid:
        result.update({"blockedAt": "find_process", "reason": "Arknights.exe not found"})
        return result
    last_failure = None
    for attempt in range(max(1, min(int(retries), 3))):
        before = _process_identity(pid)
        if before.get("status") != "queried":
            result["errors"].append({"attempt": attempt + 1, "error": "process-query",
                                     "detail": before})
            continue
        module = _module(pid, "GameAssembly.dll")
        if not module:
            result["errors"].append({"attempt": attempt + 1, "error": "module-not-found"})
            continue
        try:
            base = int(module["base"], 16)
        except (TypeError, ValueError):
            result["errors"].append({"attempt": attempt + 1, "error": "module-base"})
            continue
        result["process"] = before
        result["module"] = {"name": module.get("name"), "base": hex(base), "size": module.get("size")}
        handle = _open(pid)
        if not handle:
            result.update({
                "blockedAt": "OpenProcess(PROCESS_VM_READ)", "reason": "vm-read-denied",
                "win32Error": _err(), "process": before,
                "module": {"name": module.get("name"), "base": hex(base), "size": module.get("size")},
            })
            return result
        try:
            chain = _resolve_chain(handle, base)
            if not chain.get("ok"):
                last_failure = {"phase": "chain", "detail": chain}
                result["errors"].append({"attempt": attempt + 1, "error": "chain",
                                         "detail": chain})
                continue
            dictionary = _read_dictionary(handle, chain["relic"])
            if not dictionary.get("ok"):
                last_failure = {"phase": "dictionary", "detail": dictionary}
                result["errors"].append({"attempt": attempt + 1, "error": "dictionary",
                                         "detail": dictionary})
                continue
            entries_result = _read_entries(handle, dictionary)
            if not entries_result.get("ok"):
                result["errors"].append({"attempt": attempt + 1, "error": "relic-read",
                                         "detail": entries_result})
                continue
            entries = entries_result["entries"]
            if len(entries) != dictionary["count"]:
                result["errors"].append({"attempt": attempt + 1, "error": "entry-count",
                                         "expected": dictionary["count"], "got": len(entries)})
                continue
            _attach_names(entries, names)
            identity = _read_identity(handle, chain["current"])

            # Same-process transitions can change current/inventory/relic between
            # reading the chain and reading values.  Re-resolve and discard this
            # attempt unless the chain, container, and small values are unchanged.
            chain_after = _resolve_chain(handle, base)
            if not chain_after.get("ok"):
                result["errors"].append({"attempt": attempt + 1, "error": "chain-changed",
                                         "detail": chain_after})
                if attempt + 1 < retries:
                    time.sleep(0.05)
                    continue
                result.update({"blockedAt": "chain-changed", "lastFailure": chain_after})
                return result
            if any(chain_after.get(k) != chain.get(k) for k in ("current", "inventory", "relic")):
                result["errors"].append({"attempt": attempt + 1, "error": "chain-changed"})
                if attempt + 1 < retries:
                    time.sleep(0.05)
                    continue
                result.update({"blockedAt": "chain-changed"})
                return result
            dictionary_after = _read_dictionary(handle, chain_after["relic"])
            if not dictionary_after.get("ok"):
                result["errors"].append({"attempt": attempt + 1, "error": "dictionary-changed",
                                         "detail": dictionary_after})
                if attempt + 1 < retries:
                    time.sleep(0.05)
                    continue
                result.update({"blockedAt": "dictionary-changed"})
                return result
            if _container_signature(dictionary_after) != _container_signature(dictionary):
                result["errors"].append({"attempt": attempt + 1, "error": "container-changed"})
                if attempt + 1 < retries:
                    time.sleep(0.05)
                    continue
                result.update({"blockedAt": "container-changed"})
                return result
            entries_after_result = _read_entries(handle, dictionary_after)
            if not entries_after_result.get("ok") or _entry_values_changed(
                    entries, entries_after_result.get("entries") or []):
                result["errors"].append({"attempt": attempt + 1, "error": "values-changed"})
                if attempt + 1 < retries:
                    time.sleep(0.02)
                    continue
                result.update({"blockedAt": "values-changed"})
                return result

            after = _process_identity(pid)
            module_after = _module(pid, "GameAssembly.dll")
            same_identity = (
                before.get("startedAt") == after.get("startedAt")
                and before.get("path") == after.get("path")
                and module_after is not None
                and int(module_after["base"], 16) == base
            )
            if not same_identity:
                result["errors"].append({"attempt": attempt + 1, "error": "identity-changed",
                                         "before": before, "after": after})
                if attempt + 1 < retries:
                    time.sleep(0.05)
                    continue
                result.update({"blockedAt": "process-identity", "process": after})
                return result
            collectibles = [e for e in entries if e["kind"] == "collectible"]
            bands = [e for e in entries if e["kind"] == "band"]
            result.update({
                "status": "ok",
                "process": before,
                "module": {"name": module.get("name"), "base": hex(base), "size": module.get("size")},
                "identity": identity,
                "chain": {"staticRva": hex(STATIC_RVA), "steps": chain["steps"],
                           "current": hex(chain["current"]), "inventory": hex(chain["inventory"]),
                           "relic": hex(chain["relic"]),
                           "note": "diagnostic pointers only; never replay inputs"},
                "container": dictionary,
                "entries": entries,
                "collectibleEntryCount": len(collectibles),
                "collectibleSumCount": sum(e["count"] for e in collectibles),
                "bandEntryCount": len(bands),
                "rawEntryCount": len(entries),
            })
            return result
        finally:
            _close(handle)
    if last_failure:
        detail = last_failure.get("detail") or {}
        result.update({"blockedAt": last_failure.get("phase"),
                       "reason": detail.get("reason") or "chain/dictionary failure",
                       "lastFailure": last_failure})
    else:
        result.update({"blockedAt": "bounded-retry",
                       "reason": "could not obtain consistent snapshot"})
    return result


def normalize_snapshot(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize only observable fields; never manufactures empty inventory."""
    entries = snapshot.get("entries") or []
    if not isinstance(entries, list):
        entries = []
    identity = snapshot.get("identity") or {}
    theme = identity.get("theme")
    if isinstance(theme, dict):
        theme = theme.get("value")
    uid = identity.get("uid")
    if isinstance(uid, dict):
        uid = uid.get("value")
    return {
        "schemaVersion": 1,
        "pid": snapshot.get("pid"),
        "processStartedAt": (snapshot.get("process") or {}).get("startedAt"),
        "theme": theme,
        "uid": uid,
        "entries": [
            {"key": e.get("key"), "id": e.get("id"), "count": e.get("count"),
             "layer": e.get("layer"), "used": e.get("used"), "kind": e.get("kind"),
             "name": e.get("name")}
            for e in entries if isinstance(e, dict)
        ],
        "collectibleEntryCount": (snapshot.get("collectibleEntryCount")
                                  if snapshot.get("status") == "ok" else None),
        "collectibleSumCount": (snapshot.get("collectibleSumCount")
                                if snapshot.get("status") == "ok" else None),
        "bandEntryCount": (snapshot.get("bandEntryCount")
                           if snapshot.get("status") == "ok" else None),
        "status": snapshot.get("status"),
    }


def _comparability(b: Dict[str, Any], a: Dict[str, Any]) -> Tuple[bool, str, str]:
    """Return (comparable, reason, sameRun).

    ``comparable`` means the observable difference is mathematically valid.
    It does not by itself prove two snapshots are the same run.
    """
    if b.get("status") != "ok" or a.get("status") != "ok":
        return False, "status-not-ok", "unknown"
    if b.get("pid") is None or a.get("pid") is None:
        return False, "missing-pid", "unknown"
    if b.get("pid") != a.get("pid"):
        return False, "different-process-pid", "different"
    if not b.get("processStartedAt") or not a.get("processStartedAt"):
        return False, "missing-process-start", "unknown"
    if b.get("processStartedAt") != a.get("processStartedAt"):
        return False, "different-process-start", "different"
    if b.get("theme") and a.get("theme") and b["theme"] != a["theme"]:
        return False, "different-theme", "different"
    if b.get("uid") and a.get("uid") and b["uid"] != a["uid"]:
        return False, "different-uid", "different"
    if b.get("uid") and a.get("uid"):
        return True, "same-process-theme-uid", "same-uid"
    return True, "same-process-theme; run-id unknown", "unknown"


def diff_snapshots(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """Pure key+id diff; duplicate IDs at different keys remain separate."""
    b = normalize_snapshot(before)
    a = normalize_snapshot(after)
    comparable, reason, same_run = _comparability(b, a)

    def index(snap):
        out = {}
        for e in snap["entries"]:
            if e.get("key") is not None and e.get("id") is not None:
                out[(e["key"], e["id"])] = e
        return out

    bi, ai = index(b), index(a)
    if comparable:
        added = [ai[k] for k in ai.keys() - bi.keys()]
        removed = [bi[k] for k in bi.keys() - ai.keys()]
        changed = []
        for key in bi.keys() & ai.keys():
            old, new = bi[key], ai[key]
            delta = {field: {"before": old.get(field), "after": new.get(field)}
                     for field in ("count", "layer", "used") if old.get(field) != new.get(field)}
            if delta:
                changed.append({"key": key[0], "id": key[1], "changes": delta})
        added.sort(key=lambda x: (str(x.get("key")), str(x.get("id"))))
        removed.sort(key=lambda x: (str(x.get("key")), str(x.get("id"))))
        changed.sort(key=lambda x: (str(x.get("key")), str(x.get("id"))))
        unchanged = len(bi.keys() & ai.keys()) - len(changed)
    else:
        added, removed, changed, unchanged = [], [], [], 0

    interpretation = "data-only; run identity unknown"
    if comparable and same_run == "same-uid":
        interpretation = "same-run delta candidate"
    return {
        "before": {"pid": b["pid"], "processStartedAt": b["processStartedAt"],
                   "theme": b["theme"], "uid": b["uid"], "status": b["status"]},
        "after": {"pid": a["pid"], "processStartedAt": a["processStartedAt"],
                  "theme": a["theme"], "uid": a["uid"], "status": a["status"]},
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchangedCount": unchanged,
        "comparable": comparable,
        "comparableReason": reason,
        "sameRun": same_run,
        "interpretation": interpretation,
        "beforeCollectibleEntryCount": b["collectibleEntryCount"],
        "afterCollectibleEntryCount": a["collectibleEntryCount"],
        "beforeCollectibleSumCount": b["collectibleSumCount"],
        "afterCollectibleSumCount": a["collectibleSumCount"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--names", default=None, help="optional JSON map itemId -> name")
    ap.add_argument("--retries", type=int, default=MAX_RETRIES)
    ap.add_argument("--diff-before", default=None)
    ap.add_argument("--diff-after", default=None)
    ap.add_argument("--diff-out", default=None)
    args = ap.parse_args()
    if args.diff_before or args.diff_after:
        if not (args.diff_before and args.diff_after):
            raise SystemExit("--diff-before and --diff-after are both required")
        before = json.load(open(args.diff_before, encoding="utf-8"))
        after = json.load(open(args.diff_after, encoding="utf-8"))
        diff = diff_snapshots(before, after)
        text = json.dumps(diff, ensure_ascii=False, indent=1)
        if args.diff_out:
            os.makedirs(os.path.dirname(os.path.abspath(args.diff_out)), exist_ok=True)
            open(args.diff_out, "w", encoding="utf-8").write(text)
        print(text)
        return 0
    names = None
    if args.names:
        with open(args.names, "r", encoding="utf-8") as fh:
            names = json.load(fh)
        if not isinstance(names, dict):
            raise SystemExit("--names must be a JSON object")
    snapshot = collect(args.pid, names, args.retries)
    text = json.dumps(snapshot, ensure_ascii=False, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0 if snapshot.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
