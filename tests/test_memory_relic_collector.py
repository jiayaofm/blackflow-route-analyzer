"""Pure diff/normalization tests for memory_relic_collector (no game access)."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_relic_collector as collector  # noqa: E402


def _snap(entries, status="ok", theme="rogue_6", pid=1084,
          started="2026-12-01T04:47:55.091024+00:00", uid=None):
    return {
        "schemaVersion": 1,
        "status": status,
        "pid": pid,
        "process": {"startedAt": started},
        "identity": {"theme": {"ok": True, "value": theme},
                     "uid": {"ok": bool(uid), "value": uid}},
        "entries": entries,
        "collectibleEntryCount": sum(1 for e in entries if e.get("kind") == "collectible"),
        "collectibleSumCount": sum(e.get("count") or 0 for e in entries if e.get("kind") == "collectible"),
        "bandEntryCount": sum(1 for e in entries if e.get("kind") == "band"),
    }


def _entry(key, ident, count=1, layer=0, used=False, kind="collectible", name=None):
    return {"key": key, "id": ident, "count": count, "layer": layer,
            "used": used, "kind": kind, "name": name}


class CollectorDiffTest(unittest.TestCase):
    def test_same_snapshot_has_no_diff(self):
        entries = [_entry("r_0", "rogue_6_band_25", kind="band"),
                   _entry("r_5", "rogue_6_relic_assign_4")]
        diff = collector.diff_snapshots(_snap(entries), _snap(entries))
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["unchangedCount"], 2)
        self.assertTrue(diff["comparable"])

    def test_added_and_removed_by_key_and_id(self):
        before = _snap([_entry("r_0", "old")])
        after = _snap([_entry("r_5", "new")])
        diff = collector.diff_snapshots(before, after)
        self.assertEqual([x["key"] for x in diff["removed"]], ["r_0"])
        self.assertEqual([x["key"] for x in diff["added"]], ["r_5"])
        self.assertEqual(diff["changed"], [])

    def test_count_layer_used_changes_are_separate(self):
        before = _snap([_entry("r_7", "relic", count=1, layer=0, used=False)])
        after = _snap([_entry("r_7", "relic", count=2, layer=1, used=True)])
        diff = collector.diff_snapshots(before, after)
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"][0]["changes"]["count"], {"before": 1, "after": 2})
        self.assertEqual(diff["changed"][0]["changes"]["layer"], {"before": 0, "after": 1})
        self.assertEqual(diff["changed"][0]["changes"]["used"], {"before": False, "after": True})

    def test_duplicate_ids_at_different_keys_are_preserved(self):
        before = _snap([_entry("r_7", "same")])
        after = _snap([_entry("r_7", "same"), _entry("r_8", "same")])
        diff = collector.diff_snapshots(before, after)
        self.assertEqual(len(diff["added"]), 1)
        self.assertEqual(diff["added"][0]["key"], "r_8")
        self.assertEqual(diff["added"][0]["id"], "same")

    def test_band_classification_does_not_count_as_collectible(self):
        self.assertEqual(collector._classify({"key": "r_0", "id": "rogue_6_band_25"}), "band")
        self.assertEqual(collector._classify({"key": "r_5", "id": "rogue_6_relic_assign_4"}), "collectible")
        snap = _snap([_entry("r_0", "rogue_6_band_25", kind="band"),
                      _entry("r_5", "rogue_6_relic_assign_4")])
        self.assertEqual(snap["collectibleEntryCount"], 1)
        self.assertEqual(snap["collectibleSumCount"], 1)
        self.assertEqual(snap["bandEntryCount"], 1)

    def test_unknown_status_is_not_comparable_and_has_no_fake_counts(self):
        diff = collector.diff_snapshots(_snap([], status="unknown"), _snap([], status="unknown"))
        self.assertFalse(diff["comparable"])
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertIsNone(diff["beforeCollectibleEntryCount"])
        self.assertIsNone(diff["afterCollectibleEntryCount"])


    def test_cross_process_is_not_comparable(self):
        before = _snap([_entry("r_5", "same")], pid=1084)
        after = _snap([_entry("r_5", "same")], pid=9999)
        diff = collector.diff_snapshots(before, after)
        self.assertFalse(diff["comparable"])
        self.assertEqual(diff["comparableReason"], "different-process-pid")
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["unchangedCount"], 0)

    def test_cross_process_start_is_not_comparable(self):
        before = _snap([_entry("r_5", "same")], started="A")
        after = _snap([_entry("r_5", "same")], started="B")
        diff = collector.diff_snapshots(before, after)
        self.assertFalse(diff["comparable"])
        self.assertEqual(diff["comparableReason"], "different-process-start")

    def test_different_theme_is_not_comparable(self):
        before = _snap([_entry("r_5", "same")], theme="rogue_6")
        after = _snap([_entry("r_5", "same")], theme="rogue_5")
        diff = collector.diff_snapshots(before, after)
        self.assertFalse(diff["comparable"])
        self.assertEqual(diff["comparableReason"], "different-theme")

    def test_same_process_but_unknown_run_is_not_labeled_same_run(self):
        before = _snap([_entry("r_5", "same", count=1)])
        after = _snap([_entry("r_5", "same", count=2)])
        diff = collector.diff_snapshots(before, after)
        self.assertTrue(diff["comparable"])
        self.assertEqual(diff["sameRun"], "unknown")
        self.assertEqual(diff["interpretation"], "data-only; run identity unknown")
        self.assertEqual(diff["changed"][0]["changes"]["count"], {"before": 1, "after": 2})

    def test_same_uid_is_same_run_candidate(self):
        before = _snap([_entry("r_5", "same")], uid="run-1")
        after = _snap([_entry("r_5", "same")], uid="run-1")
        diff = collector.diff_snapshots(before, after)
        self.assertTrue(diff["comparable"])
        self.assertEqual(diff["sameRun"], "same-uid")
        self.assertEqual(diff["interpretation"], "same-run delta candidate")

    def test_unknown_status_does_not_emit_diffs(self):
        before = _snap([_entry("r_5", "old")], status="unknown")
        after = _snap([_entry("r_6", "new")], status="unknown")
        diff = collector.diff_snapshots(before, after)
        self.assertFalse(diff["comparable"])
        self.assertEqual(diff["comparableReason"], "status-not-ok")
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])

    def test_small_value_change_detector(self):
        a = [_entry("r_5", "relic", count=1, layer=0)]
        b = [_entry("r_5", "relic", count=1, layer=0)]
        self.assertFalse(collector._entry_values_changed(a, b))
        b[0]["layer"] = 1
        self.assertTrue(collector._entry_values_changed(a, b))
        b[0]["layer"] = 0
        b[0]["count"] = 2
        self.assertTrue(collector._entry_values_changed(a, b))


    def test_cstring_decoder_is_not_managed_string(self):
        old_read = collector._read
        try:
            collector._read = lambda handle, address, size: (b"Game\x00ignored", None, 12)
            out = collector._decode_cstring(1, 0x1000, 32)
            self.assertTrue(out["ok"])
            self.assertEqual(out["value"], "Game")
            self.assertEqual(out["source"], "native-cstring")
        finally:
            collector._read = old_read

    def test_cstring_decoder_rejects_unterminated(self):
        old_read = collector._read
        try:
            collector._read = lambda handle, address, size: (b"Game", None, 4)
            out = collector._decode_cstring(1, 0x1000, 4)
            self.assertFalse(out["ok"])
            self.assertEqual(out["reason"], "cstring-unterminated")
        finally:
            collector._read = old_read


if __name__ == "__main__":
    unittest.main()
