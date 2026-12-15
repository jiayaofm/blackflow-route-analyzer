import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memory_relics  # noqa: E402


ENTRIES = [
    {"id": "rogue_6_band_25", "count": 1, "layer": 0, "used": False, "ts": 1},
    {"id": "rogue_6_relic_assign_4", "count": 1, "layer": 0, "used": False, "ts": 2},
    {"id": "rogue_6_relic_final_2", "count": 1, "layer": 0, "used": False, "ts": 3},
    {"id": "rogue_6_relic_legacy_4", "count": 1, "layer": 0, "used": False, "ts": 4},
    {"id": "rogue_6_relic_final_7", "count": 1, "layer": 0, "used": False, "ts": 5},
    {"id": "rogue_6_relic_fight_30", "count": 1, "layer": 1, "used": False, "ts": 6},
]


class RelicNormalizationTests(unittest.TestCase):
    def test_band_is_not_collectible(self):
        out = memory_relics.normalize_relic_entries(ENTRIES)
        self.assertEqual(out["rawEntryCount"], 6)
        self.assertEqual(out["collectibleCount"], 5)
        self.assertEqual(out["bandCount"], 1)
        self.assertEqual(out["unknownCount"], 0)
        self.assertEqual(
            {e["id"] for e in out["bands"]},
            {"rogue_6_band_25"},
        )
        ids = {e["id"] for e in out["collectibles"]}
        self.assertNotIn("rogue_6_band_25", ids)

    def test_layer_is_stack_not_extra_entry(self):
        out = memory_relics.normalize_relic_entries(ENTRIES)
        fight = next(e for e in out["collectibles"] if e["id"] == "rogue_6_relic_fight_30")
        self.assertEqual(fight["layer"], 1)
        self.assertEqual(out["collectibleCount"], 5)
        self.assertEqual(out["rawEntryCount"], 6)

    def test_only_evidence_backed_name_is_attached(self):
        out = memory_relics.normalize_relic_entries(ENTRIES)
        by_id = {e["id"]: e for e in out["collectibles"]}
        self.assertEqual(by_id["rogue_6_relic_fight_30"]["name"], "探测先锋")
        self.assertEqual(by_id["rogue_6_relic_fight_30"]["name_status"], "known")
        self.assertIsNone(by_id["rogue_6_relic_fight_30"]["memoryName"])
        self.assertEqual(by_id["rogue_6_relic_fight_30"]["referenceName"], "探测先锋")
        self.assertEqual(by_id["rogue_6_relic_fight_30"]["effectiveName"], "探测先锋")
        self.assertEqual(by_id["rogue_6_relic_fight_30"]["nameSource"], "reference")
        self.assertIsNone(by_id["rogue_6_relic_assign_4"]["name"])
        self.assertIsNone(by_id["rogue_6_relic_assign_4"]["referenceName"])
        self.assertIsNone(by_id["rogue_6_relic_assign_4"]["effectiveName"])
        self.assertEqual(by_id["rogue_6_relic_assign_4"]["name_status"], "unknown")
        self.assertEqual(out["names"], {"known": 1, "unknown": 4, "status": "partial"})

    def test_unknown_prefix_is_preserved_not_counted(self):
        out = memory_relics.normalize_relic_entries(
            ENTRIES + [{"id": "mystery_1", "count": 1}]
        )
        self.assertEqual(out["collectibleCount"], 5)
        self.assertEqual(out["bandCount"], 1)
        self.assertEqual(out["unknownCount"], 1)
        self.assertEqual(out["unknown"][0]["id"], "mystery_1")

    def test_duplicate_ids_do_not_change_counts(self):
        out = memory_relics.normalize_relic_entries(
            ENTRIES + [{"id": "rogue_6_relic_assign_4", "count": 2}]
        )
        self.assertEqual(out["collectibleCount"], 5)
        self.assertEqual(out["classification"]["duplicateIds"], ["rogue_6_relic_assign_4"])
        self.assertEqual(out["status"], "needs-review")

    def test_real_snapshot_file(self):
        path = os.path.join(ROOT, "docs", "memory-relic-read-result.json")
        if not os.path.exists(path):
            self.skipTest("snapshot missing")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        out = memory_relics.normalize_relic_entries(data["relics"])
        self.assertEqual(out["collectibleCount"], 5)
        self.assertEqual(out["bandCount"], 1)
        self.assertEqual(
            {e["id"] for e in out["bands"]},
            {"rogue_6_band_25"},
        )


if __name__ == "__main__":
    unittest.main()
