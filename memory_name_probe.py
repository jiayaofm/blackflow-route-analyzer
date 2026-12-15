#!/usr/bin/env python3
"""Single-purpose read-only name probe for current Roguelike items.

Resolves the live accessor chain from GameAssembly.s current base; no cached
heap address is accepted. Does not execute game functions, scan memory, dump,
or write planner state.
"""
from __future__ import annotations

import argparse
import json
import struct
from typing import Any, Dict, List

import memory_probe
import memory_relic_collector as c

SLOT_RVA = 0x8B40000
IDS = [
    "rogue_6_relic_assign_4",
    "rogue_6_relic_final_2",
    "rogue_6_relic_legacy_48",
    "rogue_6_relic_final_7",
    "rogue_6_relic_fight_30",
]

def _s(handle, ptr):
    return c._decode_il2cpp_string(handle, ptr or 0)


def _follow(handle, start: int, offsets: List[int]) -> Dict[str, Any]:
    current = start
    steps = []
    for offset in offsets:
        if not current:
            break
        value, err = c._q(handle, current + offset)
        steps.append({"offset": hex(offset), "address": hex(current + offset),
                      "value": hex(value) if value is not None else None,
                      "ok": value is not None, "win32Error": err})
        current = value or 0
    return {"start": hex(start), "offsets": [hex(x) for x in offsets],
            "steps": steps, "final": hex(current) if current else None}

def _rows(handle, address):
    d = c._read_dictionary(handle, address)
    if not d.get("ok"):
        return {"ok": False, "reason": d.get("reason"), "detail": d}
    rows = []
    for item in d["items"]:
        rows.append({"index": item["index"],
                     "key": _s(handle, int(item["keyPtr"], 16)),
                     "valuePtr": item["valuePtr"]})
    return {"ok": True, "count": d["count"], "rows": rows}

def _chain(handle, slot):
    path = _follow(handle, slot, [0x20, 0xC0, 0x20, 0x20, 0xC0, 0x0, 0xB8])
    out = {"slot": hex(slot), "path": path, "status": "unknown"}
    if not path.get("final"):
        out["reason"] = "S2-null"
        return out
    s2 = int(path["final"], 16)
    db, err = c._q(handle, s2)
    out.update({"S2": hex(s2), "S2plus0": hex(db) if db else None,
                "S2plus0ReadError": err,
                "S2plus0Class": c._class_name(handle, db) if db else None})
    if not db:
        out["reason"] = "S2-plus0-null"
        return out
    table, err = c._q(handle, db + 0x50)
    out.update({"dataPlus50": hex(table) if table else None,
                "dataPlus50ReadError": err,
                "tableClass": c._class_name(handle, table) if table else None})
    if not table:
        out["reason"] = "TopicTable-null"
        return out
    dictionary, err = c._q(handle, table + 0x20)
    out.update({"detailsDictionary": hex(dictionary) if dictionary else None,
                "dictionaryReadError": err,
                "tableField": "RoguelikeTopicTable.details(+0x20)"})
    if not dictionary:
        out["reason"] = "dictionary-null"
        return out
    out["status"] = "ok"
    return out

def _query(handle, table_dictionary, topic_id, ids):
    out = {"tableDictionary": hex(table_dictionary), "topicId": topic_id,
           "status": "unknown", "items": {}}
    topics = _rows(handle, table_dictionary)
    out["topicRows"] = topics
    if not topics.get("ok"):
        out["reason"] = "topic-dictionary"
        return out
    topic_value = None
    for row in topics["rows"]:
        if (row["key"] or {}).get("value") == topic_id:
            topic_value = int(row["valuePtr"], 16)
            break
    out["topicValue"] = hex(topic_value) if topic_value else None
    if not topic_value:
        out["reason"] = "topic-not-found"
        return out
    out["topicClass"] = c._class_name(handle, topic_value)
    dptr, err = c._q(handle, topic_value + 0x158)
    out.update({"itemDictionaryPtr": hex(dptr) if dptr else None,
                "itemDictionaryReadError": err})
    if not dptr:
        out["reason"] = "item-dictionary-null"
        return out
    items = _rows(handle, dptr)
    out["itemRows"] = items
    if not items.get("ok"):
        out["reason"] = "item-dictionary"
        return out
    by_id = {}
    for row in items["rows"]:
        key = (row["key"] or {}).get("value")
        if key is not None:
            by_id[key] = row
    for ident in ids:
        row = by_id.get(ident)
        if not row:
            out["items"][ident] = {"status": "not-found"}
            continue
        value = int(row["valuePtr"], 16)
        raw, rerr, got = c._read(handle, value, 0x40)
        cls = c._class_name(handle, value)
        item = {"status": "ok", "value": hex(value), "class": cls}
        if raw is None or len(raw) < 0x38:
            item.update({"status": "value-read", "win32Error": rerr, "read": got})
        elif cls.get("value") == "RoguelikeTopicItemModel":
            item["layout"] = "RoguelikeTopicItemModel"
            item["fields"] = {
                "usage": _s(handle, struct.unpack_from("<Q", raw, 0x10)[0]),
                "shortUsage": _s(handle, struct.unpack_from("<Q", raw, 0x18)[0]),
                "id": _s(handle, struct.unpack_from("<Q", raw, 0x20)[0]),
                "name": _s(handle, struct.unpack_from("<Q", raw, 0x28)[0]),
                "description": _s(handle, struct.unpack_from("<Q", raw, 0x30)[0]),
            }
        else:
            item["layout"] = "unknown-not-interpreted-as-name"
            item["rawSlots"] = {
                "plus10": hex(struct.unpack_from("<Q", raw, 0x10)[0]),
                "plus18": hex(struct.unpack_from("<Q", raw, 0x18)[0]),
                "plus20": hex(struct.unpack_from("<Q", raw, 0x20)[0]),
                "plus28": hex(struct.unpack_from("<Q", raw, 0x28)[0]),
            }
        out["items"][ident] = item
    out["status"] = "ok"
    return out

def probe(pid):
    info = memory_probe.process_info(pid)
    mods, _ = memory_probe.modules(pid)
    mod = next((m for m in mods if m.get("name", "").lower() == "gameassembly.dll"), None)
    out = {"schemaVersion": 1, "source": "memory_name_probe",
           "pid": pid, "process": info, "module": mod, "status": "unknown"}
    if not mod:
        out["reason"] = "module-not-found"
        return out
    base = int(mod["base"], 16)
    handle = c._open(pid)
    if not handle:
        out.update({"reason": "vm-read-denied", "win32Error": c._err()})
        return out
    try:
        slot, err = c._q(handle, base + SLOT_RVA)
        out["slot"] = {"rva": hex(SLOT_RVA), "address": hex(base + SLOT_RVA),
                       "value": hex(slot) if slot else None, "readError": err}
        if not slot:
            out["reason"] = "slot-null"
            return out
        chain = _chain(handle, slot)
        out["chain"] = chain
        if chain.get("status") != "ok":
            out["reason"] = chain.get("reason")
            return out
        out["query"] = _query(handle, int(chain["detailsDictionary"], 16),
                              "rogue_6", IDS)
        out["status"] = "ok" if out["query"].get("status") == "ok" else "unknown"
    finally:
        c._close(handle)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = probe(args.pid)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    open(args.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"ok": result.get("status") == "ok",
                      "status": result.get("status"),
                      "reason": result.get("reason"),
                      "out": args.out}, ensure_ascii=False))
    return 0 if result.get("status") == "ok" else 2

if __name__ == "__main__":
    raise SystemExit(main())
