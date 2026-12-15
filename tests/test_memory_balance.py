"""Offline balance regression, including a known zero next to a nonzero capacity."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import economy
import history_db
import memory_run
import memory_sync


class PropertiesReader(memory_run.Reader):
    """Only the named data in the current roguelike run is available."""
    def __init__(self, gold, capacity=7):
        super().__init__(None, None, 0)
        self.values = {3040: gold, 3044: capacity}

    def obj(self, address, name):
        return {(1016, "PlayerStatus"): 2000, (2024, "Properties"): 3000}[address, name]

    def num(self, address):
        return self.values[address]


class Balance(unittest.TestCase):
    def test_balance_is_independent_of_squad_capacity(self):
        for gold, capacity in [(0, 7), (31, 7), (7, 0), (999, 9)]:
            self.assertEqual(PropertiesReader(gold, capacity).originium(1000), gold)

    def test_failed_optional_field_does_not_break_snapshot(self):
        reader = PropertiesReader(0)
        with patch.object(reader, "obj", side_effect=memory_run.Unavailable("missing-property")):
            self.assertIsNone(reader.originium(1000))
        for invalid in (-1, 1000):
            self.assertIsNone(PropertiesReader(invalid).originium(1000))
        sample = json.loads(Path(__file__).with_name("memory_sample.json").read_bytes())
        for fields in ({}, {"originium": True}, {"originium": "0"}, {"originium": -1},
                       {"originium": None}, {"originium": 1000}, {"originium": 2.5}):
            result = memory_sync.format_snapshot(dict(sample, **fields))
            self.assertIsNone(result["originium"])
            self.assertEqual(result["map"]["current"], "m1")
            self.assertEqual(result["status"], "ok")

    def test_authorized_and_regular_paths_preserve_zero_and_nonzero(self):
        sample = json.loads(Path(__file__).with_name("memory_sample.json").read_bytes())
        for balance in (0, 15, 81):
            payload = dict(sample, originium=balance)
            with patch.object(memory_sync, "read_run", return_value=payload):
                self.assertEqual(memory_sync.sync()["originium"], balance)
            with patch.object(memory_sync, "read_run", return_value={"reason":"access-denied"}), \
                 patch.object(memory_sync.sys, "platform", "win32"), \
                 patch.object(memory_sync, "authorized_once", return_value=payload):
                self.assertEqual(memory_sync.sync(True)["originium"], balance)

    def test_two_seeds_and_a_movement_item(self):
        items = [dict(id="rogue_6_scrap_G_01",value=2), dict(id="rogue_6_scrap_G_01",value=2),
                 dict(id="rogue_6_scrap_M_11",value=1,remainingUses=3)]
        state = dict(layer=2,difficulty=16,nodes=[dict(id="a",type="forest_empty")],ownedParts=items,
                     resource=dict(originium=0,originiumKnown=True,inventoryKnown=True))
        def budget():
            replay = history_db.snapshot(state)
            p = economy.Portfolio(replay["ownedParts"], {}, replay["resource"])
            return p.green_budget(economy.Progress())
        self.assertEqual(sum(r["value"] for r in items), 5)
        self.assertEqual(budget()["saleValue"], 4)
        self.assertEqual(budget()["funds"], 4)
        self.assertEqual(budget()["percent"], 20)
        state["resource"]["originium"] = 10
        self.assertEqual(budget()["percent"], 20)  # 10+4, never 10+5
        state["resource"]["originium"] = 11
        self.assertEqual(budget()["percent"], 50)
        state["resource"].update(originium=0, originiumKnown=False)
        self.assertIsNone(budget()["funds"])


if __name__ == "__main__":
    unittest.main()
