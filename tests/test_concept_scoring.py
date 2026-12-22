"""Offline route comparisons. Stacking is a scoring heuristic, not verified loot."""
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]
from test_dual_reserve import item, node, plan


def passive(code, **fields):
    return dict(id=f"rogue_6_scrap_P_{code:02d}", **fields)


def loss():
    return node("b", 1, 0, "lose_and_gain")


def road():
    return {"from": "a", "to": "b", "cells": 1, "observed": True,
            "structureStatus": "confirmed", "cellsStatus": "confirmed"}


def bonuses(route):
    return [s.get("conceptBonus", 0) for s in route["steps"]]


def notes(step):
    return "".join(step["inventoryNotes"])


class ConceptScoringTest(unittest.TestCase):
    def test_two_copies_change_action_not_walking_score(self):
        def compare(parts):
            return plan([item(2)], loss(), edges=[road()], ownedParts=parts)

        baseline = compare([])
        boosted = compare([passive(6), passive(6)])
        self.assertEqual(baseline["primary"]["steps"][0]["mode"], "move")
        self.assertEqual(boosted["primary"]["steps"][0]["mode"], "item")
        # The same node sequence appears once. Compare other modes separately.
        self.assertEqual(len(boosted["routes"]), 1)
        self.assertEqual(bonuses(boosted["primary"]), [6])
        before, after = baseline["flight"], boosted["flight"]
        self.assertAlmostEqual(after["itemBest"]["score"] - before["itemBest"]["score"], 6)
        walk = plan([], loss(), edges=[road()], ownedParts=[passive(6), passive(6)])["primary"]
        self.assertEqual(after["walkBest"]["score"], before["walkBest"]["score"])
        self.assertEqual(walk["score"], after["walkBest"]["score"])
        self.assertEqual(bonuses(walk), [0])
        self.assertNotIn("涂装阿戈尔", notes(walk["steps"][0]))
        self.assertIn("涂装阿戈尔", notes(boosted["primary"]["steps"][0]))

    def test_inventory_instances_and_inactive_rows(self):
        cases = [
            ([passive(6, key="x"), passive(6, key="x")], 3),
            ([passive(6, key="x"), passive(6, key="y")], 6),
            ([passive(6, used=True), passive(6, remainingUses=0)], 0),
            ([passive(6, useCnt=0)], 3),
            ([passive(8)], 0),  # 白模坎诺特 requires a sale.
        ]
        for parts, expected in cases:
            with self.subTest(parts=parts):
                r = plan([item(2)], loss(), ownedParts=parts)["primary"]
                self.assertEqual(bonuses(r), [expected])
                if not expected:
                    self.assertNotIn("涂装阿戈尔", notes(r["steps"][0]))
                    self.assertNotIn("白模坎诺特", notes(r["steps"][0]))

    def test_only_new_confirmed_visible_nodes_count(self):
        cases = [
            ("routes", dict(completed=True, completionStatus="completed")),
            ("conditional", dict(confirmed=False, typeStatus="unknown",
                                 knowledgeReason="recognition-uncertain")),
            ("exploration", dict(type="unknown_sly", revealed=False, unknownKind="event",
                                 knowledgeReason="game-fog", typeStatus="unknown", confirmed=False)),
        ]
        for group, change in cases:
            with self.subTest(group=group):
                r = plan([item(2)], dict(loss(), **change), edges=[road()],
                         ownedParts=[passive(2), passive(6)])
                self.assertTrue(r[group])
                for route in r[group]:
                    self.assertEqual(bonuses(route), [0])
                    self.assertNotIn("涂装阿戈尔", notes(route["steps"][0]))
                    self.assertNotIn("白模狗", notes(route["steps"][0]))

    def test_repeat_visit_cannot_farm_even_when_first_visit_walked(self):
        c = node("c", 2, 0, "wish_granted")
        for walk in (False, True):
            with self.subTest(walk=walk):
                r = plan([item(2, 2 if walk else 3)], loss(), c, ap=3,
                         edges=[road()] if walk else [], ownedParts=[passive(6)])
                route = next(x for x in r["routes"] if x["nodes"] == ["a", "b", "c", "b"])
                self.assertEqual(route["steps"][0]["mode"], "move" if walk else "item")
                self.assertEqual(bonuses(route), [0 if walk else 3, 0, 0])
                self.assertNotIn("涂装阿戈尔", notes(route["steps"][2]))

    def test_white_models_each_trigger_once_per_route(self):
        # Both visiting orders must start with a full stock of both one-shots.
        for code, kind, name in ((1, "combat_normal", "白模鸟"), (2, "safe_corner", "白模狗")):
            with self.subTest(code=code):
                r = plan([item(2, 2)], node("b", 1, 0, kind), node("c", 0, 1, kind),
                         ap=2, ownedParts=[passive(1), passive(2)])
                for path in (["a", "b", "c"], ["a", "c", "b"]):
                    route = next(x for x in r["routes"] if x["nodes"] == path)
                    self.assertEqual(bonuses(route), [1.5, 0])
                    self.assertIn(name, notes(route["steps"][0]))
                    self.assertNotIn(name, notes(route["steps"][1]))

    def test_white_models_are_independent(self):
        route = plan([item(2, 2)], node("b", 1, 0, "combat_normal"), node("c", 2, 0, "lose_and_gain"),
                     ap=2, ownedParts=[passive(1), passive(2)])["primary"]
        self.assertEqual(bonuses(route), [1.5, 1.5])
        self.assertIn("白模鸟", notes(route["steps"][0]))
        self.assertIn("白模狗", notes(route["steps"][1]))

    def test_painted_models_trigger_per_distinct_new_node(self):
        for code, kind, name, points in [(5, "wish_granted", "涂装佩洛", 3),
                                         (6, "lose_and_gain", "涂装阿戈尔", 6)]:
            with self.subTest(code=code):
                route = plan([item(2, 2)], node("b", 1, 0, kind), node("c", 2, 0, kind),
                             ap=2, ownedParts=[passive(code), passive(code), passive(2)])["primary"]
                self.assertEqual(bonuses(route), [points + 1.5, points])
                for step in route["steps"]:
                    self.assertIn(name, notes(step))

    def test_free_item_still_triggers_but_hard_reserve_wins(self):
        free = plan([item(2)], loss(), relicIds=["satiate"], ownedParts=[passive(6)])["primary"]
        self.assertEqual((free["steps"][0]["cost"], bonuses(free)), (0, [3]))
        locked = plan([item(2, hardReserve=1)], loss(), edges=[road()],
                      ownedParts=[passive(6) for _ in range(3)])
        self.assertEqual(locked["primary"]["steps"][0]["mode"], "move")
        self.assertEqual(bonuses(locked["primary"]), [0])
        self.assertIsNone(locked["flight"]["itemBest"])

    def test_fifth_floor_spare_ap_allows_a_rewarding_detour_before_landing(self):
        # Both routes spend the final M11 only on z. M02 can reach b but not z.
        z = node("z", 7, 0, "destiny_point", ending4Prelude=True)
        marks = dict(layer=5, entry=None, fourth="z", target="z", prayer=True, pact=False)
        result = plan([item(2), item(11)], loss(), z, ap=4, layer=5, endingMarks=marks,
                      ownedParts=[passive(6) for _ in range(3)])
        self.assertEqual(result["mobilityReserve"]["automatic"], "fourth")
        self.assertTrue(any(r["nodes"] == ["a", "z"] for r in result["routes"]))
        route = result["primary"]
        self.assertEqual(route["nodes"], ["a", "b", "z"])
        self.assertEqual([s["itemId"] for s in route["steps"]], [item(2)["id"], item(11)["id"]])
        self.assertEqual(bonuses(route), [9, 0])
        self.assertEqual(route["apLeft"], 2)


    def test_after_pact_skip_ap_burning_shop_loop(self):
        shop = node("b", 0, 1, "shop_green", completed=True, completionStatus="completed")
        entry = node("z", 5, 0, "destiny_point", ending2Entry=True)
        marks = dict(layer=5, entry="z", fourth=None, target="z", prayer=True, pact=True)
        result = plan([item(11), item(3, 3), item(5, 2)], shop, entry, edges=[road()], ap=5, layer=5,
                      huntPolicy={"mode": "prefer"}, relicIds=["sun_pact"], endingMarks=marks)
        self.assertEqual(result["primary"]["nodes"], ["a", "z"])
        self.assertEqual(result["primary"]["apLeft"], 4)


if __name__ == "__main__":
    unittest.main()
