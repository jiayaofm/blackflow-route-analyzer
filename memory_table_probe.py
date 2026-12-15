#!/usr/bin/env python3
"""Bounded, read-only name lookup for the current Roguelike run.

Only resolves the live accessor chain and scans a capped number of dictionary
entries for the explicitly supplied item IDs.  It does not execute game
functions, dump tables, write memory, or assume a fixed run.
"""
from __future__ import annotations

import argparse
import json
import struct
from typing import Any, Dict, Iterable, List, Optional, Tuple

import memory_probe
import memory_relic_collector as c

SLOT_RVA = 0x8B40000
MAX_SCAN = 4096
MAX_SCAN_BYTES = 262144
ENTRY_SIZE = 0x18


def _follow(handle, start: int, offsets: Iterable[int]) -> Dict[str, Any]:
    current = start
    steps = []
    for offset in offsets:
        if not current:
            break
        value, err = c._q(handle, current + offset)
        steps.append({"offset": hex(offset), "address": hex(current + offset),
                      "value": hex(value) if value is not None else None,
                      "bytesRead": 8 if value is not None else 0,
                      "error": err})
        current = value or 0
    return {"start": hex(start), "offsets": [hex(x) for x in offsets],
            "steps": steps, "final": hex(current) if current else None}


def _class(handle, address: int) -> Dict[str, Any]:
    return c._class_name(handle, address)


def _string(handle, pointer: int) -> Dict[str, Any]:
    return c._decode_il2cpp_string(handle, pointer or 0)


def _dictionary_header(handle, address: int) -> Dict[str, Any]:
    entries, err = c._q(handle, address + 0x18)
    count_raw, err2 = c._q(handle, address + 0x20)
    if entries is None or count_raw is None:
        return {"ok": False, "reason": "dictionary-header", "error": err or err2}
    count = count_raw & 0xFFFFFFFF
    length, err3 = c._q(handle, entries + 0x18)
    if length is None:
        return {"ok": False, "reason": "dictionary-entries", "error": err3}
    # Entry storage is inline at entries + 0x20 (not a second pointer).
    data = entries + 0x20
    version_raw, verr, vgot = c._read(handle, address + 0x2C, 4)
    version = (struct.unpack_from("<i", version_raw)[0]
               if version_raw is not None and vgot == 4 else None)
    return {"ok": True, "entries": entries, "count": count,
            "arrayLength": length, "data": data, "version": version,
            "versionError": verr if version is None else None}


def _scan_for_keys(handle, dictionary: int, targets: List[str],
                   max_scan: int = MAX_SCAN,
                   max_bytes: int = MAX_SCAN_BYTES) -> Dict[str, Any]:
    """Bounded target scan; hash/bucket lookup is intentionally not claimed.

    Reads at most ``max_scan`` entry slots / ``max_bytes`` qword bytes and stops
    once every target is found.  Full rows are never returned.
    """
    header = _dictionary_header(handle, dictionary)
    if not header.get("ok"):
        return {"ok": False, "reason": header.get("reason"),
                "error": header.get("error")}
    wanted = list(dict.fromkeys(targets))
    found: Dict[str, Dict[str, Any]] = {}
    scanned = 0
    scanned_bytes = 0
    limit = min(header["arrayLength"], max_scan)
    for index in range(limit):
        if scanned_bytes + 16 > max_bytes:
            break
        entry = header["data"] + index * ENTRY_SIZE
        keyptr, kerr = c._q(handle, entry + 0x8)
        scanned_bytes += 8
        if keyptr is None:
            continue
        scanned += 1
        key = _string(handle, keyptr)
        scanned_bytes += (key.get("bytes") or 0)
        key_value = key.get("value")
        if key_value in wanted and key_value not in found:
            value, verr = c._q(handle, entry + 0x10)
            scanned_bytes += 8
            found[key_value] = {"key": key, "valuePtr": hex(value) if value else None,
                                "entryIndex": index, "valueReadError": verr}
        if len(found) == len(wanted):
            break
    return {"ok": True, "requested": wanted, "found": found,
            "scannedEntries": scanned, "scannedBytes": scanned_bytes,
            "arrayLength": header["arrayLength"], "count": header["count"],
            "version": header.get("version"),
            "maxScan": max_scan, "maxBytes": max_bytes,
            "lookupMode": "bounded-entry-scan",
            "hashLookup": "not-implemented",
            "hashRequired": ("string comparer/hash and bucket target are not "
                             "implemented; this scan is capped and does not dump rows"),
            "truncated": len(found) < len(wanted)
                         and (limit < header["arrayLength"]
                              or scanned_bytes + 16 > max_bytes)}


def _chain(handle, slot: int) -> Dict[str, Any]:
    path = _follow(handle, slot, [0x20, 0xC0, 0x20, 0x20, 0xC0, 0x0, 0xB8])
    out: Dict[str, Any] = {"slot": hex(slot), "path": path, "status": "unknown"}
    if not path.get("final"):
        out["reason"] = "S2-null"
        return out
    s2 = int(path["final"], 16)
    db, err = c._q(handle, s2)
    db_cls = _class(handle, db) if db else None
    out.update({"S2": hex(s2), "S2plus0": hex(db) if db else None,
                "S2plus0Error": err, "S2plus0Class": db_cls})
    if not db:
        out["reason"] = "S2-plus0-null"
        return out
    if not db_cls or db_cls.get("value") != "RoguelikeTopicDB":
        out["reason"] = "DB-class-mismatch"
        return out
    table, err = c._q(handle, db + 0x50)
    table_cls = _class(handle, table) if table else None
    out.update({"data": hex(db), "dataPlus50": hex(table) if table else None,
                "dataPlus50Error": err, "tableClass": table_cls})
    if not table:
        out["reason"] = "TopicTable-null"
        return out
    if not table_cls or table_cls.get("value") != "RoguelikeTopicTable":
        out["reason"] = "TopicTable-class-mismatch"
        return out
    dictionary, err = c._q(handle, table + 0x20)
    dict_cls = _class(handle, dictionary) if dictionary else None
    out.update({"dictionary": hex(dictionary) if dictionary else None,
                "dictionaryError": err, "dictionaryClass": dict_cls,
                "tableField": "RoguelikeTopicTable.details(+0x20)"})
    if not dictionary:
        out["reason"] = "dictionary-null"
        return out
    if not dict_cls or not str(dict_cls.get("value", "")).startswith("Dictionary`2"):
        out["reason"] = "dictionary-class-mismatch"
        return out
    out["dictionaryHeader"] = _dictionary_header(handle, dictionary)
    out["status"] = "ok"
    return out


def _item_fields(handle, value: int, cls: Dict[str, Any],
                 requested_id: str) -> Dict[str, Any]:
    """Read the raw source record (itemData), not the output ViewModel layout.

    Evidence path: itemData +0x10/+0x18/+0x20 -> ViewModel +0x38/+0x40/+0x48.
    The raw id at +0x10 must equal the requested dictionary key before the
    +0x18/+0x20 strings are named.
    """
    raw, err, got = c._read(handle, value, 0x28)
    item: Dict[str, Any] = {"value": hex(value), "class": cls,
                            "queryKey": requested_id,
                            "sourceLayout": "itemData+0x10/+0x18/+0x20",
                            "bytesRead": got, "error": err}
    if raw is None or len(raw) < 0x28:
        item["status"] = "value-read-failed"
        return item
    slots = {
        "rawId": ("+0x10", struct.unpack_from("<Q", raw, 0x10)[0]),
        "rawNameCandidate": ("+0x18", struct.unpack_from("<Q", raw, 0x18)[0]),
        "rawUsageCandidate": ("+0x20", struct.unpack_from("<Q", raw, 0x20)[0]),
    }
    evidence = {}
    for label, (offset, pointer) in slots.items():
        evidence[label] = {"offset": offset, "pointer": hex(pointer),
                           "string": _string(handle, pointer)}
    item["sourceFields"] = evidence
    raw_id = evidence["rawId"]["string"].get("value")
    if raw_id != requested_id:
        item["status"] = "id-mismatch"
        item["matchedItemId"] = raw_id
        return item
    name = evidence["rawNameCandidate"]["string"]
    usage = evidence["rawUsageCandidate"]["string"]
    if (not name.get("ok") or name.get("value") is None
            or not usage.get("ok") or usage.get("value") is None):
        item["status"] = "string-decode-failed"
        return item
    item["status"] = "ok"
    item["matchedItemId"] = raw_id
    item["name"] = {"value": name.get("value"), "source": "itemData+0x18",
                    "kind": "rawNameCandidate"}
    item["usage"] = {"value": usage.get("value"), "source": "itemData+0x20",
                     "kind": "rawUsageCandidate"}
    return item


def _query(handle, dictionary: int, topic: str, ids: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"topic": topic, "ids": ids, "status": "unknown",
                           "items": {}}
    topics = _scan_for_keys(handle, dictionary, [topic])
    out["topicLookup"] = topics
    if not topics.get("ok") or topic not in topics["found"]:
        out["reason"] = "topic-not-found"
        return out
    topic_value = topics["found"][topic]["valuePtr"]
    if not topic_value:
        out["reason"] = "topic-value-null"
        return out
    topic_value = int(topic_value, 16)
    out["topicValue"] = hex(topic_value)
    out["topicClass"] = _class(handle, topic_value)
    item_dict, err = c._q(handle, topic_value + 0x158)
    out["itemDictionary"] = hex(item_dict) if item_dict else None
    out["itemDictionaryError"] = err
    if not item_dict:
        out["reason"] = "item-dictionary-null"
        return out
    items = _scan_for_keys(handle, item_dict, ids)
    out["itemLookup"] = items
    if not items.get("ok"):
        out["reason"] = "item-dictionary"
        return out
    for ident in ids:
        row = items["found"].get(ident)
        if not row or not row.get("valuePtr"):
            out["items"][ident] = {"status": "not-found",
                                   "scannedEntries": items.get("scannedEntries"),
                                   "truncated": items.get("truncated")}
            continue
        out["items"][ident] = _item_fields(handle, int(row["valuePtr"], 16),
                                           _class(handle, int(row["valuePtr"], 16)),
                                           ident)
    out["status"] = "ok" if all(v.get("status") == "ok"
                                for v in out["items"].values()) else "unknown"
    return out


def _read_ids(args) -> Tuple[str, List[str], Dict[str, Any]]:
    if not args.topic and not args.ids_file:
        raise SystemExit("--topic is required (or a snapshot with identity.theme)")
    meta: Dict[str, Any] = {"source": args.ids_file or "explicit-ids"}
    if args.ids_file:
        with open(args.ids_file, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            topic = args.topic
            identity = data.get("identity") or {}
            theme = identity.get("theme") or {}
            if not topic and theme.get("value"):
                topic = str(theme["value"])
            if topic and theme.get("value") and topic != theme["value"]:
                raise SystemExit("--topic does not match snapshot identity.theme")
            rows = data.get("entries") or data.get("collectibles") or data.get("ids") or []
            if data.get("entries"):
                rows = [r for r in rows if not isinstance(r, dict)
                        or r.get("kind") in (None, "collectible")]
            ids = [r["id"] if isinstance(r, dict) else str(r) for r in rows]
            meta.update({"sourcePid": data.get("pid"),
                         "sourceStartedAt": (data.get("process") or {}).get("startedAt"),
                         "sourceCapturedAt": data.get("capturedAt"),
                         "snapshotTheme": theme.get("value")})
        else:
            topic = args.topic
            ids = [str(x) for x in data]
    elif args.ids:
        topic = args.topic
        ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    else:
        raise SystemExit("provide --ids-file or --ids; no fixed current-run IDs")
    if not topic:
        raise SystemExit("topic unresolved; provide --topic")
    if not ids:
        raise SystemExit("empty IDs")
    return topic, ids, meta


def _identity(pid: int) -> Dict[str, Any]:
    info = memory_probe.process_info(pid)
    mods, _ = memory_probe.modules(pid)
    mod = next((m for m in mods if m.get("name", "").lower() == "gameassembly.dll"), None)
    return {"process": info, "module": mod,
            "key": [info.get("pid"), info.get("startedAt"), info.get("path"),
                    (mod or {}).get("base")]}


def probe(pid: int, topic: str, ids: List[str],
          source_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    before = _identity(pid)
    out: Dict[str, Any] = {"schemaVersion": 1, "source": "bounded-name-probe",
                           "pid": pid, "before": before,
                           "sourceMeta": source_meta or {}, "status": "unknown"}
    meta = source_meta or {}
    if meta.get("sourcePid") not in (None, pid):
        out["reason"] = "snapshot-pid-mismatch"
        return out
    if (meta.get("sourceStartedAt")
            and before.get("process", {}).get("startedAt")
            and meta["sourceStartedAt"] != before["process"]["startedAt"]):
        out["reason"] = "snapshot-start-mismatch"
        return out
    mod = before.get("module")
    if not mod:
        out["reason"] = "module-not-found"
        return out
    handle = c._open(pid)
    if not handle:
        out.update({"reason": "vm-read-denied", "win32Error": c._err()})
        return out
    try:
        base = int(mod["base"], 16)
        slot, err = c._q(handle, base + SLOT_RVA)
        out["slot"] = {"rva": hex(SLOT_RVA), "address": hex(base + SLOT_RVA),
                       "value": hex(slot) if slot else None, "error": err}
        if not slot:
            out["reason"] = "slot-null"
            return out
        chain = _chain(handle, slot)
        out["chain"] = chain
        if chain.get("status") != "ok":
            out["reason"] = chain.get("reason")
            return out
        out["query"] = _query(handle, int(chain["dictionary"], 16), topic, ids)
        chain_after = _chain(handle, slot)
        out["chainAfter"] = chain_after
        keys = ("slot", "S2", "data", "dataPlus50", "dictionary")
        stable = all(chain.get(k) == chain_after.get(k) for k in keys)
        v_before = (chain.get("dictionaryHeader") or {}).get("version")
        v_after = (chain_after.get("dictionaryHeader") or {}).get("version")
        if v_before != v_after:
            stable = False
        out["chainStable"] = stable
        if not stable:
            out["reason"] = "chain-or-version-changed"
        elif out["query"].get("status") != "ok":
            out["reason"] = out["query"].get("reason", "query-unknown")
    finally:
        c._close(handle)
    after = _identity(pid)
    out["after"] = after
    if before.get("key") != after.get("key"):
        out["status"] = "unknown"
        out["reason"] = "identity-changed-during-read"
    elif out.get("chainStable") and out.get("query", {}).get("status") == "ok":
        out["status"] = "ok"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--topic", default=None)
    ap.add_argument("--ids-file", default=None)
    ap.add_argument("--ids", default=None)
    args = ap.parse_args()
    topic, ids, source_meta = _read_ids(args)
    result = probe(args.pid, topic, ids, source_meta)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    open(args.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"status": result.get("status"),
                      "reason": result.get("reason"),
                      "items": list(result.get("query", {}).get("items", {})),
                      "out": args.out}, ensure_ascii=False))
    return 0 if result.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
