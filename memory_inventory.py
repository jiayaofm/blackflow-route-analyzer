#!/usr/bin/env python3
"""Build formal inventory output from a saved snapshot + saved name records.

Pure data layer: no game process, no Windows API, no heap addresses in cache.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from typing import Any, Dict, List, Optional

import memory_item_layouts as layouts

CACHE_SCHEMA = 1


def _name_records(name_result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    records: Dict[str, Dict[str, Any]] = {}
    for ident, item in (name_result.get("query", {}).get("items") or {}).items():
        slots = item.get("sourceSlots") or {}
        def s(key: str) -> Dict[str, Any]:
            return (slots.get(key) or {}).get("string") or {}
        raw_id_s = s("rawId")
        name_s = s("rawNameCandidate")
        desc_s = s("rawUsageCandidate")
        cls = (item.get("class") or {}).get("value")
        raw_id = raw_id_s.get("value")
        layout = layouts.layout_for(cls)
        ok = bool(layout and layout.get("role") == "source-record"
                  and raw_id_s.get("ok") is True and raw_id == ident
                  and name_s.get("ok") is True
                  and isinstance(name_s.get("value"), str)
                  and name_s.get("value").strip() != ""
                  and desc_s.get("ok") is True and desc_s.get("value") is not None)
        records[ident] = {
            "sourceType": cls,
            "layout": (layout or {}).get("role", "unknown"),
            "sourceFields": ["+0x10 itemId", "+0x18 rawName", "+0x20 rawDescription"],
            "rawId": raw_id,
            "idMatch": raw_id == ident,
            "name": name_s.get("value") if ok else None,
            "rawDescription": desc_s.get("value") if ok else None,
            "nameStatus": "ok" if ok else "unknown",
            "mechanicalEffects": {"status": "unknown", "value": None},
        }
    return records


def derive_table_version(items: List[Dict[str, Any]]) -> str:
    """Content fingerprint of the full exported definition table."""
    canonical = []
    for item in items:
        canonical.append({
            "id": item.get("id"),
            "name": (item.get("name") or {}).get("value"),
            "description": (item.get("usage") or item.get("rawUsage") or {}).get("value"),
            "class": (item.get("class") or {}).get("value"),
            "kind": item.get("kind"),
        })
    canonical.sort(key=lambda x: (x.get("id") or "", x.get("name") or ""))
    digest = hashlib.sha256(json.dumps(
        canonical, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    return "item-dict-" + digest[:16]


def derive_data_version(records: Dict[str, Dict[str, Any]]) -> str:
    """Legacy held-record hash; not used as a full-table version by default."""
    canonical = [
        {"id": ident, "name": rec.get("name"),
         "description": rec.get("rawDescription"),
         "sourceType": rec.get("sourceType")}
        for ident, rec in sorted(records.items())
    ]
    digest = hashlib.sha256(json.dumps(
        canonical, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    return "item-dict-" + digest[:16]


def _valid_pid(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _valid_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_address(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return False
    try:
        return int(text, 16) > 0
    except ValueError:
        return False


def derive_name_content_hash(records: Dict[str, Dict[str, Any]]) -> str:
    canonical = [
        {"id": ident, "name": rec.get("name"),
         "description": rec.get("rawDescription"),
         "sourceType": rec.get("sourceType")}
        for ident, rec in sorted(records.items())
    ]
    digest = hashlib.sha256(json.dumps(
        canonical, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    return "names-" + digest[:16]


def build(snapshot: Dict[str, Any], name_result: Dict[str, Any],
          data_version: Optional[str] = None,
          language: str = "zh-CN",
          data_version_basis: Optional[str] = None,
          language_basis: Optional[str] = None) -> Dict[str, Any]:
    identity = snapshot.get("identity") or {}
    theme = (identity.get("theme") or {}).get("value")
    uid = (identity.get("uid") or {}).get("value")
    records = _name_records(name_result)
    name_content_hash = derive_name_content_hash(records)
    cache_scope_key = data_version or name_content_hash
    version_info = {
        "value": data_version,
        "status": "known" if data_version else "unknown",
        "basis": data_version_basis or ("explicit" if data_version else
                                        "not provided; no cross-version cache claim"),
    }
    language_info = {
        "value": language,
        "basis": language_basis or "literal Chinese strings observed; client locale not queried",
    }
    name_theme = (name_result.get("query") or {}).get("topic")
    source_meta = name_result.get("sourceMeta") or {}
    source_theme = source_meta.get("topic") or source_meta.get("snapshotTheme")
    theme_match = bool(theme and name_theme == theme
                       and (source_theme is None or source_theme == theme))
    entries: List[Dict[str, Any]] = []
    for raw in snapshot.get("entries") or []:
        if not isinstance(raw, dict):
            continue
        ident = raw.get("id")
        kind = raw.get("kind")
        rec = records.get(ident) if kind == "collectible" else None
        item = {
            "key": raw.get("key"),
            "itemId": ident,
            "count": raw.get("count"),
            "layer": raw.get("layer"),
            "used": raw.get("used"),
            "ts": raw.get("ts"),
            "kind": kind,
            "cacheKey": f"{theme}:{ident}:{cache_scope_key}:{language}",
        }
        if kind == "collectible":
            rec_ok = bool(theme_match and rec and rec.get("nameStatus") == "ok"
                          and rec.get("idMatch") is True)
            item["name"] = {
                "value": (rec or {}).get("name") if rec_ok else None,
                "status": "ok" if rec_ok else "unknown",
                "source": "RoguelikeGameItemData+0x18",
                "sourceType": (rec or {}).get("sourceType"),
            }
            item["rawDescription"] = {
                "value": (rec or {}).get("rawDescription") if rec_ok else None,
                "status": "ok" if rec_ok else "unknown",
                "source": "RoguelikeGameItemData+0x20",
                "semantics": "background-text",
            }
            item["mechanicalEffects"] = {"status": "unknown", "value": None}
            item["nameStatus"] = "ok" if rec_ok else "unknown"
            item["idMatch"] = bool(rec and rec.get("idMatch") is True)
        else:
            item["name"] = {"value": None, "status": "not-applicable"}
            item["rawDescription"] = {"value": None, "status": "not-applicable"}
            item["mechanicalEffects"] = {"status": "not-applicable", "value": None}
            item["nameStatus"] = "not-applicable"
        entries.append(item)

    collectibles = [e for e in entries if e["kind"] == "collectible"]
    before = name_result.get("before") or {}
    after = name_result.get("after") or {}
    process_before = before.get("process") or {}
    process_after = after.get("process") or {}
    module_before = (before.get("module") or {}).get("base")
    module_after = (after.get("module") or {}).get("base")
    snapshot_module = (snapshot.get("module") or {}).get("base")
    snap_pid = snapshot.get("pid")
    snap_start = (snapshot.get("process") or {}).get("startedAt")
    identity_stable = bool(
        _valid_pid(process_before.get("pid"))
        and _valid_pid(process_after.get("pid"))
        and process_after.get("pid") == process_before.get("pid")
        and _valid_text(process_before.get("startedAt"))
        and process_after.get("startedAt") == process_before.get("startedAt")
        and _valid_address(module_before)
        and module_before == module_after
        and (not snapshot_module or
             (_valid_address(snapshot_module) and snapshot_module == module_before))
        and _valid_pid(snap_pid)
        and snap_pid == process_before.get("pid")
        and _valid_text(snap_start)
        and snap_start == process_before.get("startedAt"))
    chain_stable = name_result.get("chainStable") is True
    source_valid = bool(theme_match and identity_stable and chain_stable)
    cache_allowed = bool(source_valid and cache_scope_key)
    if not source_valid:
        for entry in collectibles:
            entry["name"]["value"] = None
            entry["name"]["status"] = "unavailable"
            entry["rawDescription"]["value"] = None
            entry["rawDescription"]["status"] = "unavailable"
            entry["nameStatus"] = "unknown"
            entry["idMatch"] = False
    names_ok = sum(1 for e in collectibles if e["nameStatus"] == "ok")
    names_bad = len(collectibles) - names_ok
    source_types = {e["name"]["sourceType"] for e in collectibles
                    if e["name"].get("sourceType")}
    inventory_ok = snapshot.get("status") == "ok" and len(entries) > 0
    name_status = ("complete" if names_ok == len(collectibles) and names_ok > 0
                   else "partial" if names_ok > 0 else "unknown")
    status = "unknown"
    if (inventory_ok and source_valid and name_status == "complete"
            and len(source_types) == 1
            and "RoguelikeGameItemData" in source_types):
        status = "ok"
    elif inventory_ok and names_bad:
        status = "partial"
    return {
        "schemaVersion": 1,
        "source": "memory-inventory-formal",
        "sampledAt": snapshot.get("capturedAt"),
        "dataVersion": data_version,
        "dataVersionInfo": version_info,
        "nameContentHash": derive_name_content_hash(records),
        "nameContentScope": "queried-items",
        "language": language,
        "languageInfo": language_info,
        "cacheAllowed": cache_allowed,
        "cacheScope": "full-item-table" if data_version else "queried-items",
        "theme": theme,
        "runIdentity": {
            "pid": snapshot.get("pid"),
            "startedAt": (snapshot.get("process") or {}).get("startedAt"),
            "uid": uid,
            "status": "unknown" if not uid else "observable",
            "note": "empty uid does not prove a new run",
        },
        "status": status,
        "inventoryStatus": "ok" if inventory_ok else "unknown",
        "nameStatus": name_status,
        "identityStable": identity_stable,
        "chainStable": chain_stable,
        "themeMatch": theme_match,
        "sourceValid": source_valid,
        "counts": {
            "heldEntries": len(entries),
            "collectibles": len(collectibles),
            "bands": sum(1 for e in entries if e["kind"] == "band"),
            "namesOk": names_ok,
            "namesFailed": names_bad,
        },
        "sourceLayouts": {
            "source": "RoguelikeGameItemData+0x10/+0x18/+0x20",
            "outputModel": "RoguelikeTopicItemModel+0x10/+0x18/+0x20/+0x28/+0x30 (not source)",
            "registered": layouts.SOURCE_LAYOUTS,
        },
        "entries": entries,
        "limitations": [
            "raw +0x20 is background/description text; mechanical effects are unknown",
            "cache contains no heap addresses; keyed by theme/dataVersion/language",
            "empty uid means latest sample, not proof of a new run",
        ],
    }


def _cache_formal(formal: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schemaVersion": CACHE_SCHEMA,
        "theme": formal.get("theme"),
        "dataVersion": formal.get("dataVersion"),
        "dataVersionInfo": formal.get("dataVersionInfo"),
        "nameContentHash": formal.get("nameContentHash"),
        "nameContentScope": "queried-items",
        "language": formal.get("language"),
        "languageInfo": formal.get("languageInfo"),
        "cacheAllowed": formal.get("cacheAllowed"),
        "cacheScope": formal.get("cacheScope"),
        "sourceValid": formal.get("sourceValid"),
        "names": {
            e["itemId"]: {
                "available": bool(formal.get("cacheAllowed")
                                   and formal.get("sourceValid")
                                   and e.get("nameStatus") == "ok"),
                "name": (e.get("name") or {}).get("value")
                        if formal.get("cacheAllowed") and formal.get("sourceValid")
                        and e.get("nameStatus") == "ok" else None,
                "rawDescription": (e.get("rawDescription") or {}).get("value")
                        if formal.get("cacheAllowed") and formal.get("sourceValid")
                        and e.get("nameStatus") == "ok" else None,
                "sourceType": (e.get("name") or {}).get("sourceType"),
                "nameStatus": e.get("nameStatus"),
            }
            for e in formal.get("entries", [])
            if e.get("kind") == "collectible" and e.get("itemId")
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache-out", default=None)
    ap.add_argument("--data-version", default=None)
    ap.add_argument("--data-version-basis", default=None)
    ap.add_argument("--items-file", default=None,
                    help="full exported item table used for content fingerprint")
    ap.add_argument("--language", default="zh-CN")
    ap.add_argument("--language-basis", default=None)
    args = ap.parse_args()
    with open(args.snapshot, encoding="utf-8") as fh:
        snapshot = json.load(fh)
    with open(args.names, encoding="utf-8") as fh:
        name_result = json.load(fh)
    data_version = args.data_version
    basis = args.data_version_basis
    if args.items_file:
        with open(args.items_file, encoding="utf-8") as fh:
            items = (json.load(fh).get("items") or [])
        data_version = derive_table_version(items)
        basis = f"sha256(canonical {len(items)} definitions from {args.items_file})"
    formal = build(snapshot, name_result, data_version, args.language,
                   basis, args.language_basis)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(formal, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    if args.cache_out:
        with open(args.cache_out, "w", encoding="utf-8") as fh:
            json.dump(_cache_formal(formal), fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    print(json.dumps({"status": formal["status"],
                      "counts": formal["counts"],
                      "out": args.out}, ensure_ascii=False))
    return 0 if formal["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
