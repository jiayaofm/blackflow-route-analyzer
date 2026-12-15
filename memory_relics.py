#!/usr/bin/env python3
"""Normalize read-only current-run relic inventory.

Pure data layer: no game process, no Windows API, no planner writes.

Rules:
- ``relic_*`` IDs are collectible relics.
- ``band_*`` IDs are band records; they are preserved separately and never
  counted as collectibles.
- ``layer`` is a stack/upgrade level; it does not create another entry.
- Unknown ID prefixes are preserved in ``unknown`` and are never counted as
  collectibles.
- Names are attached only from an explicit evidence-backed map; an unknown
  name stays ``None`` and is never replaced with the ID.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Iterable


# Only evidence-backed names belong here.  Do not infer names from suffixes
# such as assign/final/legacy/fight.
KNOWN_RELIC_NAMES: dict[str, dict[str, str]] = {
    "rogue_6_relic_fight_30": {
        "name": "探测先锋",
        "basis": "用户确认 layer=1 对应探测先锋叠层；UI 首图标带 1 层标记",
        "source": "reference",
    },
}


def _entry_id(entry: Any) -> str:
    if not isinstance(entry, dict):
        return ""
    value = entry.get("id")
    return value if isinstance(value, str) else ""


def _classify(relic_id: str) -> str:
    if "_relic_" in relic_id:
        return "collectible"
    if "_band_" in relic_id:
        return "band"
    return "unknown"


def normalize_relic_entries(
    entries: Iterable[Any],
    names: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Classify raw inventory entries without silently dropping anything."""
    name_map = KNOWN_RELIC_NAMES if names is None else names
    raw = list(entries)
    collectibles: list[dict[str, Any]] = []
    bands: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicate_ids: list[str] = []

    for entry in raw:
        relic_id = _entry_id(entry)
        if not relic_id:
            unknown.append({"id": None, "reason": "missing-id", "raw": entry})
            continue
        if relic_id in seen:
            duplicate_ids.append(relic_id)
            unknown.append({"id": relic_id, "reason": "duplicate-id", "raw": entry})
            continue
        seen.add(relic_id)

        kind = _classify(relic_id)
        reference = name_map.get(relic_id) or {}
        reference_name = reference.get("name")
        item = {
            "id": relic_id,
            "count": entry.get("count"),
            "layer": entry.get("layer"),
            "used": entry.get("used"),
            "ts": entry.get("ts"),
            "kind": kind,
            "memoryName": None,
            "referenceName": reference_name,
            "effectiveName": reference_name,
            "name": reference_name,
            "nameStatus": "reference-known" if reference_name else "unknown",
            "name_status": "known" if reference_name else "unknown",
            "nameBasis": reference.get("basis"),
            "nameSource": reference.get("source") if reference_name else None,
        }
        if kind == "collectible":
            collectibles.append(item)
        elif kind == "band":
            bands.append(item)
        else:
            unknown.append(item)

    names_known = sum(1 for item in collectibles if item["effectiveName"])
    names_unknown = len(collectibles) - names_known
    status = "needs-review"
    if duplicate_ids or unknown:
        status = "needs-review"
    return {
        "schemaVersion": 1,
        "source": "memory-relic-normalizer",
        "rawEntryCount": len(raw),
        "collectibleCount": len(collectibles),
        "bandCount": len(bands),
        "unknownCount": len(unknown),
        "collectibles": collectibles,
        "bands": bands,
        "unknown": unknown,
        "names": {
            "known": names_known,
            "unknown": names_unknown,
            "status": "complete" if names_unknown == 0 and names_known > 0 else "partial",
        },
        "classification": {
            "basis": "id-prefix + evidence-backed name map",
            "layerSemantics": "stack/upgrade level; does not create a new entry",
            "duplicateIds": duplicate_ids,
        },
        "status": status,
        "constraints": "read-only data normalization; no planner write",
    }


def load_result(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("result root must be an object")
    relics = data.get("relics")
    if not isinstance(relics, list):
        raise ValueError("result must contain relics[]")
    return normalize_relic_entries(relics)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python memory_relics.py <memory-relic-read-result.json>", file=sys.stderr)
        return 2
    print(json.dumps(load_result(args[0]), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
