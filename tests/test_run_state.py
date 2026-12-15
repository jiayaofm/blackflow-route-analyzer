"""Offline checks of run difficulty, band identity and civilization rewards."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rules


SQUADS = json.loads((ROOT / "data/squads.json").read_bytes())


class RunStateTest(unittest.TestCase):
    def test_all_band_ids_resolve_once(self):
        names = json.loads((ROOT / "data/memory_names.json").read_bytes())["names"]
        ids = [key for key in names if key.startswith("rogue_6_band_")]
        self.assertEqual(len(ids), 27)
        self.assertEqual(len({s["id"] for s in SQUADS}), 17)
        self.assertCountEqual([key for s in SQUADS for key in s["bandLevels"]], ids)
        # The index is the bandLevel from rogue_6.bandRef, including base level 0.
        variants = {
            "commander": [1, 2], "band_3": [3, 22], "logistics": [4, 5], "band_6": [6, 7],
            "origin_study": [14], "civilization": [15, 16, 25], "pioneer": [17, 18, 26],
            "multilateral_trade": [19, 20, 27], "geological_survey": [21],
        }
        for squad in SQUADS:
            key = squad["id"]
            with self.subTest(squad=key):
                codes = variants.get(key) or [int(key.removeprefix("band_"))]
                self.assertEqual(squad["bandLevels"], [f"rogue_6_band_{i}" for i in codes])
                for ident in squad["bandLevels"]:
                    self.assertEqual(names[ident].removesuffix("分队"), squad["name"].removesuffix("分队"))
                if key.startswith("band_"):
                    self.assertIs(squad["modeled"], False)
                    self.assertEqual(rules.squad_effects(squad, {"tier": 2}), {})

    def test_recorded_band_level_is_independent_of_relic_layer(self):
        sample = json.loads((ROOT / "tests/memory_sample.json").read_bytes())
        band, = [r for r in sample["relics"]["value"] if r["id"].startswith("rogue_6_band_")]
        squad, = [s for s in SQUADS if band["id"] in s["bandLevels"]]
        tier = squad["bandLevels"].index(band["id"])
        self.assertEqual((sample["grade"], band["layer"], squad["id"], tier),
                         (16, 0, "civilization", 2))

    def test_known_base_tier_and_unknown_are_distinct(self):
        civ = next(s for s in SQUADS if s["id"] == "civilization")
        cases = [(0, 0, 1), ("0", 0, 1), (1, 1, 2), ("1", 1, 2), (2, 2, 4), ("2", 2, 4)]
        cases.extend((v, "unknown", 1) for v in (None, "unknown", -1, 3, False, True))
        for value, tier, count in cases:
            with self.subTest(value=value):
                state = rules.normalize_state({"schemaVersion": 2, "civilization": {"tier": value}})
                self.assertEqual(state["civilization"]["tier"], tier)
                effects = rules.squad_effects(civ, state["civilization"])
                self.assertEqual(effects["idealSourceTier"], str(tier))
                self.assertEqual(effects["idealSourceCollectibles"], count)
                self.assertEqual(effects["idealSourceApRefund"], 2)

    def test_model_difficulty_buckets(self):
        for grade in range(18):
            expected = 0 if grade < 12 else 12 if grade < 16 else 16
            for raw in (grade, str(grade), f"N{grade}"):
                with self.subTest(value=raw):
                    warnings = []
                    state = rules.normalize_state({"schemaVersion": 2, "difficulty": raw}, warnings=warnings)
                    self.assertEqual(state["difficulty"], expected)
                    self.assertFalse(any("未知难度" in w for w in warnings))
        warnings = []
        state = rules.normalize_state({"schemaVersion": 2, "difficulty": "invalid"}, warnings=warnings)
        self.assertEqual(state["difficulty"], 0)
        self.assertTrue(any("未知难度" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
