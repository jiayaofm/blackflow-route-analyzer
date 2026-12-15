"""Offline route choices for the early dangerous_end encounter."""
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]
from memory_map import map_candidate
from test_dual_reserve import item, node, plan
from test_ending_marks import board, relics


def marks(layer, inventory):
    return map_candidate(board(layer), 16, inventory)["endingMarks"]


def edge(src, dest, cells=1):
    return {"from": src, "to": dest, "observed": True, "cells": cells,
            "structureStatus": "confirmed", "cellsStatus": "confirmed"}


def encounter(**changes):
    return node("end", 1, 0, "dangerous_end", **changes)


def choose(layer=1, **overrides):
    # The confirmed hunt wins on both score and the user's hunting preference.
    options = dict(layer=layer, endingMarks=marks(layer, []), huntPolicy={"mode": "prefer"},
                   edges=[edge("a", "hunt"), edge("a", "end")])
    options.update(overrides)
    return plan([], node("hunt", 0, 1, "combat_elite"), encounter(), **options)


class PrayerExitTest(unittest.TestCase):
    def assert_prayer_exit(self, result):
        route = result["primary"]
        self.assertEqual(result["prayerExit"]["status"], "planned")
        self.assertEqual(result["prayerExit"]["target"], "end")
        self.assertEqual(result["prayerExit"].get("required", False), result["meta"]["layer"] == 2)
        self.assertEqual(route["nodes"][-1], "end")
        self.assertTrue(route["exited"])
        self.assertEqual(route["steps"][-1]["kind"], "exit")
        self.assertFalse(route["huntWillTrigger"])
        self.assertEqual(result["next"][0]["nodeId"], route["nodes"][1])

    def test_default_prioritizes_encounter_over_hunt_on_first_two_floors(self):
        for layer in (1, 2):
            with self.subTest(layer=layer):
                self.assert_prayer_exit(choose(layer))

    def test_other_safe_exit_is_not_the_encounter(self):
        def compare(inventory):
            return plan([], node("path", 0, 1, "dangerous_path"), encounter(),
                        edges=[edge("a", "path"), edge("a", "end")],
                        layer=2, endingMarks=marks(2, inventory))

        self.assertEqual(compare(relics(7))["primary"]["nodes"], ["a", "path"])
        self.assert_prayer_exit(compare([]))

    def test_ordinary_ranking_when_inactive_or_unknown(self):
        for reason, options in [
            ("prayer", dict(endingMarks=marks(1, relics(7)))),
            ("pact", dict(endingMarks=marks(1, relics(8)))),
            ("no inventory", dict(endingMarks=marks(1, None))),
            ("no marks", dict(endingMarks={})),
            ("partial", dict(endingMarks=dict(layer=1, prayer=False, pact=None))),
            ("wrong floor", dict(endingMarks=marks(2, []))),
            ("disabled", dict(comboReserve=False)),
            *[(f"floor {layer}", dict(layer=layer)) for layer in (3, 4, 5, 6)],
        ]:
            with self.subTest(reason=reason):
                route = choose(**options)["primary"]
                self.assertEqual(route["nodes"], ["a", "hunt"])
                self.assertTrue(route["huntWillTrigger"])

    def test_route_via_fog_can_win_but_remains_exploration(self):
        fog = node("fog", 1, 0, "unknown_sly", confirmed=False, revealed=False,
                   typeStatus="unknown", knowledgeReason="game-fog", unknownKind="event")
        result = plan([], node("hunt", 0, 1), fog, node("end", 2, 0, "dangerous_end"),
                      layer=2, endingMarks=marks(2, []), ap=2, huntPolicy={"mode": "prefer"},
                      edges=[edge("a", "hunt"), edge("a", "fog"), edge("fog", "end")])
        self.assert_prayer_exit(result)
        self.assertEqual(result["primary"]["nodes"], ["a", "fog", "end"])
        self.assertEqual(result["primary"]["rewardBasis"], "estimated")

    def test_use_available_movement_but_respect_both_reserves(self):
        def jump(move):
            return plan([move], node("hunt", 0, 1), encounter(), edges=[edge("a", "hunt")],
                        layer=1, endingMarks=marks(1, []), huntPolicy={"mode": "prefer"})

        with self.subTest(reserved=False):
            r = jump(item(2))
            self.assert_prayer_exit(r)
            self.assertEqual(r["primary"]["steps"][0]["itemId"], item(2)["id"])
        for reserved in (item(2, hardReserve=1), item(11)):
            with self.subTest(reserved=reserved):
                r = jump(reserved)
                self.assertEqual(r["primary"]["nodes"], ["a", "hunt"])
                self.assertFalse(any(path["exited"] for path in r["routes"]))

    def test_ineligible_exit_blocks_floor_two_only(self):
        for changes in (dict(confirmed=False, typeStatus="unknown",
                             knowledgeReason="recognition-uncertain"),
                        dict(completed=True, completionStatus="completed")):
            for layer in (1, 2):
                with self.subTest(changes=changes, layer=layer):
                    r = plan([], encounter(**changes), node("hunt", 0, 1), layer=layer,
                             edges=[edge("a", "hunt"), edge("a", "end")],
                             endingMarks=marks(layer, []), huntPolicy={"mode": "prefer"})
                    if layer == 1:
                        self.assertEqual(r["primary"]["nodes"], ["a", "hunt"])
                    else:
                        self.assertIsNone(r["primary"])
                        self.assertEqual(r["prayerExit"]["status"], "unlocated")

    def test_ap_and_hard_constraints_still_apply(self):
        avoid = dict(id="forbidden", scope="step", strength="hard", status="verified",
                     source="test", predicate=dict(kind="avoidTypes", types=["dangerous_end"]))
        for options in (dict(edges=[edge("a", "hunt"), edge("a", "end", 2)]),
                        dict(constraints=[avoid])):
            with self.subTest(options=options):
                r = choose(**options)
                self.assertEqual(r["prayerExit"], {"status": "no-route", "target": None})
                self.assertEqual(r["primary"]["nodes"], ["a", "hunt"])
                self.assertFalse(any(path["exited"] for path in r["routes"]))

    def test_targeted_walk_cannot_cross_another_exit(self):
        result = plan([item(2)], node("path", 0, 1, "dangerous_path"), encounter(),
                      layer=1, endingMarks=marks(1, []), ap=2,
                      edges=[edge("a", "path"), edge("path", "end")])
        self.assert_prayer_exit(result)
        self.assertEqual(result["primary"]["steps"][-1]["mode"], "item")
        self.assertIsNone(result["meta"]["exit"]["distance"])
        self.assertEqual(result["meta"]["exit"]["path"], [])

    def test_missing_inventory_is_not_an_empty_inventory(self):
        self.assertEqual(choose(endingMarks=marks(1, None))["prayerExit"]["status"], "unknown")
        self.assertEqual(choose(endingMarks=marks(1, relics(7)))["prayerExit"]["status"], "held")
        self.assertEqual(choose(endingMarks=marks(1, relics(8)))["prayerExit"]["status"], "pact")
        self.assertIsNone(choose(comboReserve=False)["prayerExit"])
        self.assertIsNone(choose(layer=3)["prayerExit"])


if __name__ == "__main__":
    unittest.main()
