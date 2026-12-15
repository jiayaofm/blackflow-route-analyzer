#!/usr/bin/env python3
"""Executable natural-change sampling wrapper.

- capture: one raw snapshot, never overwrites an existing path.
- diff: read two raw snapshots, call collector.diff_snapshots, never edits them.

No game actions, no UAC here; capture needs an already-elevated process/launcher.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from typing import Any, Dict

import memory_relic_collector as collector


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_new(path: str, data: Dict[str, Any]) -> None:
    if os.path.exists(path):
        raise SystemExit(f"refusing to overwrite raw snapshot: {path}")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "x", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def capture(pid: int, out: str, retries: int = 1) -> int:
    if os.path.exists(out):
        raise SystemExit(f"refusing to overwrite raw snapshot: {out}")
    snapshot = collector.collect(pid=pid, names=None, retries=retries)
    _write_new(out, snapshot)
    print(json.dumps({"status": snapshot.get("status"),
                      "pid": pid, "out": out,
                      "sha256": _sha256(out)}, ensure_ascii=False))
    return 0 if snapshot.get("status") == "ok" else 2


def diff(before_path: str, after_path: str, out: str) -> int:
    if os.path.exists(out):
        raise SystemExit(f"refusing to overwrite diff: {out}")
    with open(before_path, encoding="utf-8") as fh:
        before = json.load(fh)
    with open(after_path, encoding="utf-8") as fh:
        after = json.load(fh)
    result = collector.diff_snapshots(before, after)
    result["rawSnapshots"] = {
        "before": {"path": os.path.abspath(before_path),
                   "sha256": _sha256(before_path)},
        "after": {"path": os.path.abspath(after_path),
                  "sha256": _sha256(after_path)},
        "preserved": True,
    }
    _write_new(out, result)
    print(json.dumps({"comparable": result.get("comparable"),
                      "sameRun": result.get("sameRun"),
                      "interpretation": result.get("interpretation"),
                      "added": len(result.get("added", [])),
                      "removed": len(result.get("removed", [])),
                      "changed": len(result.get("changed", [])),
                      "out": out}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, default=None,
                    help="launcher-compatible capture shortcut")
    ap.add_argument("--out", default=None,
                    help="launcher-compatible capture shortcut")
    ap.add_argument("--retries", type=int, default=1)
    sub = ap.add_subparsers(dest="cmd", required=False)
    cap = sub.add_parser("capture")
    cap.add_argument("--pid", type=int, required=True)
    cap.add_argument("--out", required=True)
    cap.add_argument("--retries", type=int, default=1)
    dif = sub.add_parser("diff")
    dif.add_argument("--before", required=True)
    dif.add_argument("--after", required=True)
    dif.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd == "capture" or (args.cmd is None and args.pid and args.out):
        pid = args.pid if args.cmd is None else args.pid
        out = args.out if args.cmd is None else args.out
        retries = args.retries if args.cmd is None else args.retries
        return capture(pid, out, retries)
    if args.cmd == "diff":
        return diff(args.before, args.after, args.out)
    raise SystemExit("use capture --pid --out or diff --before --after --out")


if __name__ == "__main__":
    raise SystemExit(main())
