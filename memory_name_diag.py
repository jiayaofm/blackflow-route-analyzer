#!/usr/bin/env python3
"""Minimal read-only name diagnostic for the current Roguelike run.

Single path only:
  [GameAssembly.base + 0x8b40000] -> M2/S2 -> RoguelikeTopicDB
  -> +0x50 RoguelikeTopicTable -> +0x20 details Dictionary
  -> topic "rogue_6" -> +0x158 item Dictionary -> requested IDs.

No old roots, no whole-table output, no game-function calls, no writes.
"""
from __future__ import annotations

import argparse
import json
import struct
from typing import Any, Dict, Iterable, List, Optional, Tuple

import memory_probe
import memory_relic_collector as c
import memory_item_layouts as layouts

SLOT_RVA = 0x8B40000
MAX_SLOTS = 2048
MAX_BYTES = 4 * 1024 * 1024
ENTRY_SIZE = 0x18


class Budget:
    def __init__(self):
        self.slots = 0
        self.bytes = 0

    def take(self, slots: int, nbytes: int) -> bool:
        if self.slots + slots > MAX_SLOTS or self.bytes + nbytes > MAX_BYTES:
            return False
        self.slots += slots
        self.bytes += nbytes
        return True

    def snapshot(self) -> Dict[str, int]:
        return {"slotsUsed": self.slots, "bytesUsed": self.bytes,
                "maxSlots": MAX_SLOTS, "maxBytes": MAX_BYTES}


def _follow(handle, start: int, offsets: Iterable[int]) -> Dict[str, Any]:
    current = start
    steps = []
    for offset in offsets:
        if not current:
            break
        value, err = c._q(handle, current + offset)
        steps.append({"offset": hex(offset), "address": hex(current + offset),
                      "value": hex(value) if value is not None else None,
                      "error": err})
        current = value or 0
    return {"start": hex(start), "steps": steps,
            "final": hex(current) if current else None}


def _string(handle, pointer: int) -> Dict[str, Any]:
    return c._decode_il2cpp_string(handle, pointer or 0)


def _class(handle, address: int) -> Dict[str, Any]:
    return c._class_name(handle, address)


def _dictionary_header(handle, address: int) -> Dict[str, Any]:
    entries, err = c._q(handle, address + 0x18)
    count_raw, err2 = c._q(handle, address + 0x20)
    if entries is None or count_raw is None:
        return {"ok": False, "reason": "dictionary-header", "error": err or err2}
    length, err3 = c._q(handle, entries + 0x18)
    if length is None:
        return {"ok": False, "reason": "dictionary-entries",
                "error": err3}
    # Dictionary<TKey,TValue> entry storage is inline at entries + 0x20;
    # it is NOT a pointer to a second allocation.
    data = entries + 0x20
    version_raw, verr, got = c._read(handle, address + 0x2C, 4)
    version = (struct.unpack_from("<i", version_raw)[0]
               if version_raw is not None and got == 4 else None)
    return {"ok": True, "entries": entries, "count": count_raw & 0xFFFFFFFF,
            "arrayLength": length, "data": data, "version": version,
            "versionError": verr if version is None else None}


def _scan_targets(handle, dictionary: int, targets: List[str],
                  budget: Budget) -> Dict[str, Any]:
    """Bounded target-only scan; full entries are never returned."""
    header = _dictionary_header(handle, dictionary)
    if not header.get("ok"):
        return {"ok": False, "reason": header.get("reason"),
                "error": header.get("error"), "budget": budget.snapshot()}
    wanted = list(dict.fromkeys(targets))
    found: Dict[str, Dict[str, Any]] = {}
    limit = min(header["arrayLength"], MAX_SLOTS - budget.slots)
    truncated = limit < header["arrayLength"]
    for index in range(limit):
        entry = header["data"] + index * ENTRY_SIZE
        if not budget.take(1, 8):
            truncated = True
            break
        keyptr, kerr = c._q(handle, entry + 0x8)
        if keyptr is None:
            continue
        key = _string(handle, keyptr)
        key_bytes = key.get("bytes") or 0
        if not budget.take(0, key_bytes + 8):
            truncated = True
            break
        value = key.get("value")
        if value in wanted and value not in found:
            valueptr, verr = c._q(handle, entry + 0x10)
            found[value] = {"key": key, "valuePtr": hex(valueptr) if valueptr else None,
                            "entryIndex": index, "valueError": verr}
        if len(found) == len(wanted):
            break
    return {"ok": True, "requested": wanted, "found": found,
            "count": header["count"], "arrayLength": header["arrayLength"],
            "version": header.get("version"), "truncated": truncated,
            "lookupMode": "bounded-target-scan", "budget": budget.snapshot()}


def _resolve(handle, slot: int) -> Dict[str, Any]:
    path = _follow(handle, slot, [0x20, 0xC0, 0x20, 0x20, 0xC0, 0x0, 0xB8])
    out: Dict[str, Any] = {"slot": hex(slot), "path": path, "status": "unknown"}
    if not path.get("final"):
        out["reason"] = "S2-null"
        return out
    s2 = int(path["final"], 16)
    db, err = c._q(handle, s2)
    db_cls = _class(handle, db) if db else None
    out.update({"S2": hex(s2), "S2plus0": hex(db) if db else None,
                "dbClass": db_cls, "dbError": err})
    if not db:
        out["reason"] = "DB-null"
        return out
    if not db_cls or db_cls.get("value") != "RoguelikeTopicDB":
        out["reason"] = "DB-class-mismatch"
        return out
    table, err = c._q(handle, db + 0x50)
    table_cls = _class(handle, table) if table else None
    out.update({"data": hex(db), "table": hex(table) if table else None,
                "tableClass": table_cls, "tableError": err})
    if not table:
        out["reason"] = "TopicTable-null"
        return out
    if not table_cls or table_cls.get("value") != "RoguelikeTopicTable":
        out["reason"] = "TopicTable-class-mismatch"
        return out
    dictionary, err = c._q(handle, table + 0x20)
    dict_cls = _class(handle, dictionary) if dictionary else None
    out.update({"dictionary": hex(dictionary) if dictionary else None,
                "dictionaryClass": dict_cls, "dictionaryError": err})
    if not dictionary:
        out["reason"] = "details-dictionary-null"
        return out
    if not dict_cls or not str(dict_cls.get("value", "")).startswith("Dictionary`2"):
        out["reason"] = "details-dictionary-class-mismatch"
        return out
    out["status"] = "ok"
    return out


def _source_item(handle, value: int, requested_id: str) -> Dict[str, Any]:
    raw, err, got = c._read(handle, value, 0x28)
    item: Dict[str, Any] = {"value": hex(value), "class": _class(handle, value),
                            "queryKey": requested_id, "bytesRead": got, "error": err}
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
    item["sourceSlots"] = evidence
    cls_value = (item.get("class") or {}).get("value")
    layout = layouts.layout_for(cls_value)
    item["sourceType"] = cls_value
    item["layout"] = (layout or {}).get("role", "unknown")
    if not layout or layout.get("role") != "source-record":
        item["status"] = ("output-layout-not-source"
                          if layout and layout.get("role") == "output-viewmodel"
                          else "unknown-value-type")
        item["rawSlotsPreserved"] = True
        return item
    raw_id = evidence["rawId"]["string"].get("value")
    if raw_id != requested_id:
        item["status"] = "id-mismatch"
        item["matchedItemId"] = raw_id
        return item
    name = evidence["rawNameCandidate"]["string"]
    description = evidence["rawUsageCandidate"]["string"]
    if (not name.get("ok") or name.get("value") is None
            or not description.get("ok") or description.get("value") is None):
        item["status"] = "string-decode-failed"
        return item
    item["status"] = "ok"
    item["matchedItemId"] = raw_id
    item["name"] = {"value": name["value"], "source": "RoguelikeGameItemData+0x18",
                    "kind": "rawName"}
    item["rawUsage"] = {"value": description["value"],
                        "source": "RoguelikeGameItemData+0x20",
                        "kind": "rawDescription"}
    item["description"] = {"value": description["value"],
                           "source": "RoguelikeGameItemData+0x20",
                           "semantics": "background-text"}
    item["mechanicalEffects"] = {
        "value": None, "status": "unknown",
        "reason": "+0x20 is background/description; tactical/AP effects are separate",
    }
    return item


def _query(handle, dictionary: int, topic: str, ids: List[str],
           budget: Budget) -> Dict[str, Any]:
    out: Dict[str, Any] = {"topic": topic, "ids": ids, "status": "unknown",
                           "items": {}}
    topics = _scan_targets(handle, dictionary, [topic], budget)
    out["topicLookup"] = topics
    if not topics.get("ok") or topic not in topics["found"]:
        out["reason"] = "topic-not-found"
        return out
    topic_ptr = topics["found"][topic].get("valuePtr")
    if not topic_ptr:
        out["reason"] = "topic-value-null"
        return out
    topic_value = int(topic_ptr, 16)
    out["topicValue"] = hex(topic_value)
    out["topicClass"] = _class(handle, topic_value)
    item_dict, err = c._q(handle, topic_value + 0x158)
    out["itemDictionary"] = hex(item_dict) if item_dict else None
    out["itemDictionaryError"] = err
    if not item_dict:
        out["reason"] = "item-dictionary-null"
        return out
    found = _scan_targets(handle, item_dict, ids, budget)
    out["itemLookup"] = found
    if not found.get("ok"):
        out["reason"] = "item-scan-failed"
        return out
    for ident in ids:
        row = found["found"].get(ident)
        if not row or not row.get("valuePtr"):
            out["items"][ident] = {"status": "not-found",
                                   "truncated": found.get("truncated"),
                                   "scan": found.get("budget")}
            continue
        out["items"][ident] = _source_item(handle, int(row["valuePtr"], 16), ident)
    out["status"] = "ok" if all(v.get("status") == "ok"
                                for v in out["items"].values()) else "unknown"
    return out


def _snapshot(args) -> Tuple[str, List[str], Dict[str, Any]]:
    with open(args.ids_file, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise SystemExit("snapshot must be a JSON object")
    identity = data.get("identity") or {}
    theme = identity.get("theme") or {}
    topic = args.topic or theme.get("value")
    if not topic:
        raise SystemExit("snapshot identity.theme missing; pass --topic")
    rows = data.get("entries") or data.get("collectibles") or []
    rows = [r for r in rows if isinstance(r, dict)
            and r.get("kind") in (None, "collectible")]
    ids = [r["id"] for r in rows if r.get("id")]
    if not ids:
        raise SystemExit("snapshot has no collectible entries")
    meta = {"source": args.ids_file, "sourcePid": data.get("pid"),
            "sourceStartedAt": (data.get("process") or {}).get("startedAt"),
            "sourceCapturedAt": data.get("capturedAt"),
            "snapshotTheme": theme.get("value"), "topic": topic}
    return str(topic), ids, meta


def _identity(pid: int) -> Dict[str, Any]:
    info = memory_probe.process_info(pid)
    mods, _ = memory_probe.modules(pid)
    mod = next((m for m in mods if m.get("name", "").lower() == "gameassembly.dll"), None)
    return {"process": info, "module": mod}


def probe(pid: int, topic: str, ids: List[str],
          source_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    before = _identity(pid)
    out: Dict[str, Any] = {"schemaVersion": 1, "source": "name-diag",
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
        chain = _resolve(handle, slot)
        out["chain"] = chain
        if chain.get("status") != "ok":
            out["reason"] = chain.get("reason")
            return out
        budget = Budget()
        out["query"] = _query(handle, int(chain["dictionary"], 16), topic, ids, budget)
        out["budget"] = budget.snapshot()
        chain_after = _resolve(handle, slot)
        out["chainAfter"] = chain_after
        stable = all(chain.get(k) == chain_after.get(k)
                     for k in ("slot", "S2", "data", "table", "dictionary"))
        out["chainStable"] = stable
        if not stable:
            out["reason"] = "chain-changed"
        elif out["query"].get("status") != "ok":
            out["reason"] = out["query"].get("reason", "query-unknown")
    finally:
        c._close(handle)
    after = _identity(pid)
    out["after"] = after
    before_key = [before.get("process", {}).get("pid"),
                  before.get("process", {}).get("startedAt"),
                  before.get("process", {}).get("path"),
                  (before.get("module") or {}).get("base")]
    after_key = [after.get("process", {}).get("pid"),
                 after.get("process", {}).get("startedAt"),
                 after.get("process", {}).get("path"),
                 (after.get("module") or {}).get("base")]
    if before_key != after_key:
        out["status"] = "unknown"
        out["reason"] = "identity-changed"
    elif out.get("chainStable") and out.get("query", {}).get("status") == "ok":
        out["status"] = "ok"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ids-file", required=True)
    ap.add_argument("--topic", default=None)
    args = ap.parse_args()
    topic, ids, meta = _snapshot(args)
    result = probe(args.pid, topic, ids, meta)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    open(args.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"status": result.get("status"),
                      "reason": result.get("reason"),
                      "items": list(result.get("query", {}).get("items", {})),
                      "out": args.out}, ensure_ascii=False))
    return 0 if result.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
