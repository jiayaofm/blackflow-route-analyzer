"""Route utility and fixed-path movement assignment are independent objectives."""
import sys
import unittest
from itertools import permutations
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]
from test_concept_scoring import passive
from test_dual_reserve import item, node, plan
from test_movement_rules import fog


def manual(name, cost, targets, count=1):
    return dict(name=name, source="manual", uses=count, apCost=1, keepCost=cost,
                reach={"kind": "byFrom", "targets": targets})


def edge(a, b, cells=1):
    return {"from": a, "to": b, "observed": True, "cells": cells, "cellsKnown": True,
            "structureStatus": "confirmed", "cellsStatus": "confirmed"}


class RouteFirstTest(unittest.TestCase):
    def check_accounting(self, route):
        steps = route["steps"]
        for step in steps:
            self.assertEqual(step["movementWeight"], step["keepCost"])
            self.assertGreaterEqual(step["movementWeight"], 0)
            if not step["item"]:
                self.assertEqual(step["movementWeight"], 0)
        self.assertAlmostEqual(route["movementWeight"], sum(s["movementWeight"] for s in steps),
                               delta=.01)
        self.assertAlmostEqual(route["score"], sum(s["value"] for s in steps),
                               delta=.005 * (1 + len(steps)))
        self.assertEqual(route["movementCost"], sum(s["cost"] for s in steps))

    def test_named_manual_price_does_not_grant_automatic_reach(self):
        custom = manual("结构性原理", None, {"a": ["b"]})
        r = plan([custom, item(1)], node("b", 2, 0), node("c", 6, 4, "shop_yellow"))
        self.assertEqual(r["primary"]["nodes"], ["a", "b"])
        self.assertEqual(r["primary"]["steps"][0]["item"], "M01")
        self.assertEqual(r["flight"]["items"][0]["movementWeight"], 4)

    def test_same_score_prefers_immediate_reward_over_empty_stop(self):
        r = plan([manual("jump", 1, {"a": ["b", "c"], "b": ["c"], "c": ["b"]})],
                 node("b", 0, 1, "forest_empty"), node("c", 2, 1), ap=2,
                 edges=[edge("b", "c")], huntPolicy={"mode": "prefer"})
        self.assertEqual(r["primary"]["nodes"], ["a", "c", "b"])
        self.assertIsNone(r["primary"]["steps"][1]["item"])

    def test_price_never_changes_which_node_wins_or_its_value(self):
        near = node("b", 1, 0, "wish_granted")
        far = node("c", 6, 4, "lost_wonderland")
        baseline = plan([], far, edges=[edge("a", "c")])["primary"]
        for cost in (.25, 5):
            with self.subTest(cost=cost):
                route = plan([manual("jump", cost, {"a": ["c"]})], near, far,
                             edges=[edge("a", "b")])["primary"]
                self.assertEqual(route["nodes"], ["a", "c"])
                self.assertEqual(route["score"], baseline["score"])
                self.assertEqual(route["movementWeight"], cost)
                self.check_accounting(route)

    def test_equal_value_routes_are_independent_of_method_prices(self):
        # Even a tie between equally valuable cells is decided by route-level criteria.
        outcomes = set()
        for left, right in ((.5, 4), (4, .5)):
            choices = [manual("left", left, {"a": ["b"]}), manual("right", right, {"a": ["c"]})]
            for inventory in (choices, choices[::-1]):
                route = plan(inventory, node("b", 2, 0), node("c", 3, 0))["primary"]
                outcomes.add((tuple(route["nodes"]), route["score"]))
        self.assertEqual(len(outcomes), 1)

    def test_same_path_changed_prices_only_change_assignment(self):
        outcomes = []
        for first, second in ((.25, 4), (4, .5)):
            inventory = [manual("first", first, {"a": ["b"]}),
                         manual("second", second, {"a": ["b"]})]
            r = plan(inventory, node("b", 1, 0))
            route = r["primary"]
            self.assertEqual(route["steps"][0]["item"], "first" if first < second else "second")
            self.assertEqual(route["movementWeight"], min(first, second))
            self.assertEqual(r["next"][0]["item"], route["steps"][0]["item"])
            outcomes.append((route["nodes"], route["score"]))
            self.check_accounting(route)
        self.assertEqual(outcomes[0], outcomes[1])

    def test_enough_ap_walks_too_little_ap_uses_item_for_same_route(self):
        b, c = node("b", 2, 0), node("c", 3, 0)
        roads = [edge("a", "b", 2), edge("b", "c")]
        for ap, method in ((3, None), (2, "M01")):
            with self.subTest(ap=ap):
                r = plan([item(1)], b, c, ap=ap, edges=roads, huntPolicy={"mode": "allow"})
                route = r["primary"]
                self.assertEqual(route["nodes"], ["a", "b", "c"])
                self.assertEqual([s["item"] for s in route["steps"]], [method, None])
                self.assertEqual(route["apLeft"], 0)
                self.check_accounting(route)

    def test_save_cheap_shared_item_for_later_even_with_expensive_backup(self):
        # A greedy assignment pays .25 + 4 instead of .75 + .25. The second
        # decision must depend on the *remaining* inventory after the first.
        options = [manual("shared", .25, {"a": ["b"], "b": ["c"]}),
                   manual("early", .75, {"a": ["b"]}),
                   manual("backup", 4, {"b": ["c"]})]
        for inventory in permutations(options):
            r = plan(list(inventory), node("b", 1, 1), node("c", 3, 1), ap=2)
            route = r["primary"]
            self.assertEqual(route["nodes"], ["a", "b", "c"])
            self.assertEqual([s["item"] for s in route["steps"]], ["early", "shared"])
            self.assertEqual(route["movementWeight"], 1)
            self.assertEqual([s["usesAfter"] for s in route["steps"]], [0, 0])
            self.check_accounting(route)

    def test_insufficient_charges_and_wrong_family_do_not_create_a_path(self):
        nodes = [node("b", 2, 0), node("c", 4, 0, "shop_yellow")]
        for stock in ([item(1)], [item(1, 2, hardReserve=1)], [item(1, 2, charges=[2])]):
            r = plan(stock, *nodes, ap=2, relicIds=["sun_pact"] if "charges" in stock[0] else [])
            self.assertEqual(r["primary"]["nodes"], ["a", "b"])
            self.assertFalse(any("c" in route["nodes"] for route in r["routes"]))
        for hidden in (fog("b", 1, 0, "event"), fog("b", 3, 0, "combat")):
            self.assertIsNone(plan([item(15)], hidden)["primary"])

    def test_fifth_floor_last_jump_reserved_for_target(self):
        b, end = node("b", 2, 0), node("end", 6, 4, "destiny_point")
        r = plan([item(11), item(15)], b, end, layer=5, ap=2, endingLanding="end")
        route = r["primary"]
        self.assertEqual(route["nodes"], ["a", "b", "end"])
        self.assertEqual([s["item"] for s in route["steps"]], ["M15", "M11"])
        self.assertEqual(route["carry"]["big"], 0)
        self.check_accounting(route)
        locked = plan([item(11, hardReserve=1), item(15)], b, end,
                      layer=5, ap=2, endingLanding="end")
        self.assertNotIn("end", locked["primary"]["nodes"])

    def test_costing_targets_tunnel_entrance_then_starts_at_other_end(self):
        cells = [node("in", 2, 0, "winding_path"), node("out", 8, 0, "winding_path"),
                 node("c", 9, 1)]
        r = plan([item(1), item(2)], *cells, ap=2)
        route = r["primary"]
        self.assertEqual(route["nodes"], ["a", "out", "c"])
        enter, leave = route["steps"]
        self.assertEqual((enter["item"], enter["nodeId"], enter["teleportTo"]),
                         ("M01", "in", "out"))
        self.assertEqual((leave["item"], leave["nodeId"]), ("M02", "c"))
        self.assertEqual(route["movementCost"], 2)
        self.check_accounting(route)

    def test_real_arrival_bonuses_are_not_movement_weights(self):
        concept = plan([item(2)], node("b", 1, 0, "lose_and_gain"), edges=[edge("a", "b")],
                       ownedParts=[passive(6), passive(6)])["primary"]
        self.assertEqual(concept["steps"][0]["conceptBonus"], 6)
        self.check_accounting(concept)
        shop = plan([item(10)], node("b", 6, 4, "shop_green"),
                    resource={"originium": 12})["primary"]
        self.assertEqual(shop["steps"][0]["greenBudget"]["funds"], 16)
        self.check_accounting(shop)


if __name__ == "__main__":
    unittest.main()
