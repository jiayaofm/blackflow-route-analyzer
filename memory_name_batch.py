#!/usr/bin/env python3
"""One-shot elevated batch: collect fresh inventory, then query names.

Runs in one process.  Does not open a second UAC window.  An exclusive lock
prevents duplicate starts; the lock is released in all normal/error paths.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict

import memory_name_diag as name_diag
import memory_relic_collector as collector
import memory_inventory as inventory

LOCK_NAME = ".name-batch.lock"


def _write(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, path)


def _acquire(out: str) -> str:
    lock = os.path.join(os.path.dirname(os.path.abspath(out)), LOCK_NAME)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return ""
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"pid": os.getpid(), "started": time.time()}))
    return lock


def run(pid: int, out: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"schemaVersion": 1, "source": "name-batch",
                              "pid": pid, "status": "unknown",
                              "stage": "start"}
    lock = _acquire(out)
    if not lock:
        result.update({"stage": "lock", "reason": "already-running"})
        return result
    snapshot_path = out + ".snapshot.json"
    name_path = out + ".name.json"
    try:
        result["stage"] = "collector"
        snapshot = collector.collect(pid=pid, names=None, retries=1)
        result["snapshotStatus"] = snapshot.get("status")
        _write(snapshot_path, snapshot)
        result["snapshotPath"] = snapshot_path
        if snapshot.get("status") != "ok":
            result.update({"stage": "collector-failed",
                           "reason": snapshot.get("reason") or "collector-status"})
            return result
        identity = snapshot.get("identity") or {}
        theme = (identity.get("theme") or {}).get("value")
        entries = snapshot.get("entries") or []
        ids = [e.get("id") for e in entries
               if isinstance(e, dict) and e.get("kind") == "collectible" and e.get("id")]
        if not theme or not ids:
            result.update({"stage": "snapshot-ids",
                           "reason": "theme-or-collectible-ids-missing"})
            return result
        meta = {"source": snapshot_path, "sourcePid": snapshot.get("pid"),
                "sourceStartedAt": (snapshot.get("process") or {}).get("startedAt"),
                "sourceCapturedAt": snapshot.get("capturedAt"),
                "snapshotTheme": theme, "topic": theme}
        result["stage"] = "name-query"
        name_result = name_diag.probe(pid, theme, ids, meta)
        _write(name_path, name_result)
        result["namePath"] = name_path
        result["nameStatus"] = name_result.get("status")
        result["nameReason"] = name_result.get("reason")
        result["items"] = name_result.get("query", {}).get("items", {})
        formal = inventory.build(snapshot, name_result, None, "zh-CN")
        inventory_path = out + ".inventory.json"
        _write(inventory_path, formal)
        cache_path = out + ".cache.json"
        cache_data = inventory._cache_formal(formal)
        existing_valid = False
        if os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as fh:
                    old_cache = json.load(fh)
                existing_valid = bool(old_cache.get("cacheAllowed")
                                      and old_cache.get("sourceValid")
                                      and any(v.get("available") for v in
                                              (old_cache.get("names") or {}).values()))
            except (OSError, ValueError):
                existing_valid = False
        new_valid = bool(cache_data.get("cacheAllowed")
                         and cache_data.get("sourceValid")
                         and any(v.get("available") for v in
                                 (cache_data.get("names") or {}).values()))
        if existing_valid and not new_valid:
            result["cacheSkipped"] = "kept-existing-valid"
        else:
            _write(cache_path, cache_data)
        result["inventoryPath"] = inventory_path
        result["cachePath"] = cache_path
        result["cacheValid"] = new_valid
        result["inventoryStatus"] = formal.get("status")
        result["inventoryNameStatus"] = formal.get("nameStatus")
        result["dataVersion"] = formal.get("dataVersion")
        result["stage"] = "done"
        result["status"] = formal.get("status", "unknown")
        return result
    except Exception as exc:
        result.update({"stage": "exception", "reason": type(exc).__name__,
                       "error": str(exc)})
        return result
    finally:
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = run(args.pid, args.out)
    _write(args.out, result)
    print(json.dumps({"status": result.get("status"),
                      "stage": result.get("stage"),
                      "reason": result.get("reason"),
                      "out": args.out}, ensure_ascii=False))
    return 0 if result.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
