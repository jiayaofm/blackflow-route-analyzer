"""Offline end-to-end checks of the combined movement reserve.

There are no walkable edges unless a test explicitly provides one. Distinct
geometries isolate full-map, axis, and adjacent moves without score fixtures.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server


def item(code, count=1, **extra):
    return dict(id=f"rogue_6_scrap_M_{code:02d}", name=f"M{code:02d}",
                uses=count, source="memory", autoRule=True, **extra)


def node(key, x, y, typ="combat_elite", **extra):
    value = dict(id=key, gridXY=[x, y], source="memory", type=typ,
                 confirmed=True, revealed=True, existsConfirmed=True,
                 knowledgeReason="confirmed", typeStatus="confirmed",
                 completionStatus="not-started")
    value.update(extra)
    return value


def plan(items, *destinations, **overrides):
    state = dict(schemaVersion=2, current="a", currentConfirmed=True,
                 nodes=[node("a", 0, 0, "combat_normal"), *destinations],
                 edges=[], movementItems=items, ap=1, layer=4, difficulty=16,
                 squadId="civilization", goal=dict(requireExit=False))
    state.update(overrides)
    return server.handle_plan(dict(state=state, topK=12, nextK=12))


class DualReserveTest(unittest.TestCase):
    def assert_blocked(self, result):
        self.assertIsNone(result["primary"])
        self.assertEqual(result["blocked"], "no-legal-route")
        self.assertFalse(result["routes"])
        self.assertFalse(result["next"])
        self.assertFalse(result["flight"]["itemBest"])

    def assert_move(self, result, code, dest="b"):
        self.assertIsNotNone(result["primary"])
        first = result["primary"]["steps"][0]
        self.assertEqual((first["itemId"], first["nodeId"]), (item(code)["id"], dest))
        self.assertEqual(result["next"][0]["item"], item(code)["name"])

    def test_default_all_four_big_types_and_switch(self):
        for code, typ in [(8, "combat_elite"), (9, "shop_green"),
                          (11, "combat_elite"), (14, "combat_elite")]:
            # The landing is valid for this item's own rule, even for M14.
            dest = node("b", 0, 4, typ)
            for layer in range(1, 5):
                with self.subTest(code=code, layer=layer):
                    self.assert_blocked(plan([item(code)], dest, layer=layer))
                    self.assert_move(plan([item(code)], dest, layer=layer,
                                          comboReserve=False), code)

    def test_two_to_one_needs_support_and_sums_distinct_items(self):
        far = node("b", 4, 3)
        for spare in [9, 14]:  # Cannot reach b, but still in inventory.
            for reverse in (False, True):
                with self.subTest(spare=spare, reverse=reverse):
                    items = [item(11), item(spare), item(1), item(2)]
                    self.assert_blocked(plan(items[::-1] if reverse else items, far))
                    items.append(item(3))
                    self.assert_move(plan(items[::-1] if reverse else items, far), 11)

    def test_support_minima_and_flexible_cushion(self):
        far = node("b", 4, 3)
        cases = [
            ([item(1), item(6, 2)], False),
            ([item(3, 3)], False),
            ([item(1), item(5)], False),  # A single cushion use cannot count twice.
            ([item(1), item(6), item(5)], True),
            ([item(3, 2), item(5)], True),
            ([item(5, 3, charges=[1, 2])], True),
            ([item(1), item(2), item(12)], True),
            ([item(6, 2), item(2)], True),
            ([item(6, 2), item(2, 0)], False),
            ([item(6, 2), item(2, None)], False),
            ([item(6, 2), item(4)], False),
            ([item(6, 2), item(15)], False),
        ]
        for support, allowed in cases:
            with self.subTest(support=support):
                r = plan([item(11, 2), *support], far)
                if allowed:
                    self.assert_move(r, 11)
                else:
                    self.assert_blocked(r)

    def test_last_big_stays_even_with_excess_support(self):
        self.assert_blocked(plan([item(8), item(6, 2), item(3, 3)], node("b", 4, 3)))

    def test_support_shortfall_must_not_worsen(self):
        diagonal = node("b", 1, 1)
        self.assert_blocked(plan([item(11), item(1), item(2)], diagonal))
        self.assert_blocked(plan([item(11), item(6, 2), item(2)], diagonal))
        self.assert_blocked(plan([item(11), item(6, 3), item(2)], diagonal))
        self.assert_move(plan([item(11), item(6, 2), item(3, 2)], diagonal), 3)
        self.assert_blocked(plan([item(11), item(3, 3), item(6)], node("b", 3, 0)))
        self.assert_move(plan([item(11), item(3, 2), item(6, 2)], node("b", 3, 0)), 6)

    def test_no_big_does_not_lock_support_and_special_items_do_not_count(self):
        self.assert_move(plan([item(11, 0), item(2)], node("b", 1, 1)), 2)
        self.assert_move(plan([item(6)], node("b", 3, 0)), 6)
        self.assert_move(plan([item(10)], node("b", 5, 4, "shop_yellow")), 10)
        self.assert_move(plan([item(13)], node("b", 5, 4, "dangerous_end")), 13)
        # Two fake 'big' spares must not unlock the only unrestricted item.
        self.assert_blocked(plan([item(11), item(10), item(13)], node("b", 4, 3)))

    def test_recheck_after_each_spend_and_grouped_charges(self):
        far = [node("b", 3, 2), node("c", 6, 4), node("d", 9, 6)]
        with_support = [item(6, 2), item(2)]
        for support, expected in [([], 1), (with_support, 2)]:
            with self.subTest(remaining_big=3-expected):
                items = [item(11, 3, charges=[1, 2]), *support]
                r = plan(items, *far, ap=3)
                self.assertEqual(len(r["primary"]["steps"]), expected)
                for route in r["routes"]:
                    self.assertLessEqual(len(route["steps"]), expected)
                self.assertEqual(items[0]["charges"], [1, 2])
        # One turn of support surplus cannot be spent repeatedly.
        r = plan([item(11), item(6, 2), item(3, 2)],
                 node("b", 1, 1), node("c", 2, 2), ap=2)
        self.assert_move(r, 3)
        self.assertEqual(len(r["primary"]["steps"]), 1)

    def test_flexibility_and_charges(self):
        far = node("b", 0, 5, "shop_yellow")
        for restricted in (9, 14):
            items = [item(11), item(restricted), item(6, 2), item(3)]
            result = plan(items, far)
            self.assert_move(result, restricted)
            self.assertEqual(result["primary"]["carry"]["big"], 1)
            self.assertTrue(result["primary"]["carry"]["ready"])
        # The contract relic destroys a whole item on use; raw charges overstate stock.
        r = plan([item(11, 3, charges=[3]), item(6, 2), item(3)], far, relicIds=["sun_pact"])
        self.assertEqual(r["mobilityReserve"]["initial"]["big"], 1)
        self.assertEqual(r["mobilityReserve"]["initial"]["support"], 2)
        self.assert_blocked(r)
        # A free move still costs an inventory charge, including an exit or hunt.
        self.assert_blocked(plan([item(11), item(6, 2), item(2)], node("b", 1, 1, "dangerous_end"),
                                 relicIds=["satiate"]))

    def test_manual_carry_and_never_relax_into_fog(self):
        manual = dict(name="老妈妈的融雪", uses=1, apCost=1, source="manual",
                      reach={"kind":"any"}, crossLayer=True)
        self.assert_blocked(plan([manual], node("b", 4, 5, "shop_yellow")))
        self.assert_blocked(plan([manual], node("b", 4, 5), layer=5, endingLanding="b"))
        self.assert_blocked(plan([dict(manual, name="力反馈方向盘")], node("b", 4, 5),
                                 layer=5, endingLanding="b"))
        self.assert_blocked(plan([item(11)], node("b", 3, 2, "unknown_sly", revealed=False),
                                 layer=5, endingLanding="b"))

    def test_layer_five_needs_explicit_visible_confirmed_landing(self):
        target = node("b", 3, 2)
        for opts in ({}, {"endingLanding": "missing"}, {"endingLanding": "a"}):
            self.assert_blocked(plan([item(11)], target, layer=5, **opts))
        for changed in [dict(revealed=False), dict(confirmed=False, typeStatus="unknown",
                                                     knowledgeReason="recognition-uncertain")]:
            self.assert_blocked(plan([item(11)], dict(target, **changed), layer=5,
                                     endingLanding="b"))
        self.assert_move(plan([item(11)], target, node("c", 6, 4),
                              layer=5, endingLanding="b"), 11)
        self.assert_move(plan([item(11)], target, layer=6), 11)

    def test_layer_five_second_jump_limited_to_target(self):
        r = plan([item(11, 2)], node("b", 3, 2), node("c", 6, 4),
                 layer=5, ap=2, endingLanding="c")
        self.assertEqual([s["nodeId"] for s in r["primary"]["steps"]], ["b", "c"])
        for route in r["routes"]:
            for step in route["steps"]:
                if step.get("usesAfter") == 0:
                    self.assertEqual(step["nodeId"], "c")

    def test_target_never_overrides_range_type_or_hard_reserve(self):
        far = node("b", 3, 2)
        for restricted in (item(14), item(9), item(11, hardReserve=1)):
            self.assert_blocked(plan([restricted], far, layer=5, endingLanding="b"))
        self.assert_move(plan([item(14)], node("b", 4, 0), layer=5, endingLanding="b"), 14)
        self.assert_move(plan([item(9)], node("b", 3, 2, "shop_green"),
                              layer=5, endingLanding="b"), 9)
        for layer in (2, 5, 6):
            self.assert_blocked(plan([item(11, hardReserve=1)], far,
                                     layer=layer, comboReserve=False, endingLanding="b"))


if __name__ == "__main__":
    unittest.main()
