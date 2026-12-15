"""Offline regressions for the sand table clue and mandatory second-floor exit."""
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]
from test_dual_reserve import item, node, plan
from test_ending_marks import relics
from test_prayer_exit import edge, marks


def clue(**changes):
    return dict(node("clue", 1, 0, "random_event", ending2Clue=True), **changes)


def fork(layer=2, inventory=(7,), candidate=None, **options):
    # With one AP and no special target, the shop wins on score.
    state = dict(layer=layer, endingMarks=marks(layer, relics(*inventory)),
                 edges=[edge("a", "clue"), edge("a", "market")])
    state.update(options)
    return plan([], candidate or clue(), node("market", 0, 1, "shop_yellow"), **state)


def dual(ap, **changes):
    # The shop and clue both lead to the same exit. The shop scores higher.
    state = dict(layer=2, ap=ap, endingMarks=marks(2, []), huntPolicy={"mode": "prefer"},
                 edges=[edge("a", "clue"), edge("clue", "end"), edge("a", "market"),
                        edge("market", "end"), edge("a", "end")])
    state.update(changes)
    return plan([], clue(), node("market", 0, 1, "shop_yellow"),
                node("end", 1, 1, "dangerous_end"), **state)


class SandRouteTest(unittest.TestCase):
    def assert_no_recommendation(self, result):
        self.assertIsNone(result["primary"])
        self.assertFalse(result["next"])
        self.assertIsNone(result["alternative"])

    def test_only_alpha_clue_is_prioritized_on_floors_two_and_three(self):
        for layer in (2, 3):
            for inventory in ((7,), (8,), (2, 7), (2, 8)):
                with self.subTest(layer=layer, inventory=inventory):
                    result = fork(layer, inventory)
                    self.assertEqual(result["primary"]["nodes"], ["a", "clue"])
                    self.assertEqual(result["next"][0]["nodeId"], "clue")
        # The third floor has no mandatory exit even when neither relic is held.
        self.assertEqual(fork(3, ())["primary"]["nodes"], ["a", "clue"])

    def test_no_special_priority_when_off_unknown_stale_or_already_held(self):
        for options in [dict(layer=1), dict(layer=4), dict(layer=5), dict(comboReserve=False),
                        dict(endingMarks=marks(2, None)), dict(endingMarks={}),
                        dict(endingMarks=marks(3, [])), dict(inventory=(1, 7)),
                        dict(inventory=(1, 2, 7))]:
            with self.subTest(options=options):
                self.assertEqual(fork(**options)["primary"]["nodes"], ["a", "market"])

    def test_missing_beta_alone_never_promotes_a_shop(self):
        for layer in (2, 3):
            for kind in ("shop_green", "shop_yellow"):
                with self.subTest(layer=layer, kind=kind):
                    def compare(*inventory):
                        result = plan([], node("market", 0, 2, kind),
                                      node("b", 1, 0, "lose_and_gain"),
                                      node("c", 2, 0, "lose_and_gain"), layer=layer, ap=2,
                                      edges=[edge("a", "market", 2), edge("a", "b"), edge("b", "c")],
                                      endingMarks=marks(layer, relics(*inventory)))
                        return [(r["nodes"], r["score"]) for r in result["routes"]]
                    baseline = compare(1, 2, 7)
                    self.assertEqual(baseline[0][0], ["a", "b", "c"])
                    self.assertEqual(compare(1, 7), baseline)

    def test_clue_must_be_visible_confirmed_fresh_and_from_memory(self):
        for changes in [dict(ending2Clue=False), dict(source="manual"), dict(type="safe_corner"),
                        dict(confirmed=False, typeStatus="unknown", knowledgeReason="recognition-uncertain"),
                        dict(revealed=False, confirmed=False, typeStatus="unknown",
                             knowledgeReason="game-fog", unknownKind="event"),
                        dict(completed=True, completionStatus="completed")]:
            with self.subTest(changes=changes):
                self.assertEqual(fork(candidate=clue(**changes))["primary"]["nodes"], ["a", "market"])

    def test_when_both_fit_clue_before_exit_beats_richer_exit_and_hunt(self):
        result = dual(2)
        self.assertEqual(result["primary"]["nodes"], ["a", "clue", "end"])
        self.assertTrue(result["primary"]["exited"])
        self.assertEqual(result["next"][0]["nodeId"], "clue")
        if result["alternative"]:
            self.assertEqual(result["alternative"]["nodes"][-1], "end")
        # An existing alpha removes the clue preference, not the exit obligation.
        ordinary = dual(2, endingMarks=marks(2, relics(1)))
        self.assertEqual(ordinary["primary"]["nodes"], ["a", "market", "end"])

    def test_one_ap_only_direct_exit_is_actionable(self):
        result = dual(1)
        self.assertEqual(result["primary"]["nodes"], ["a", "end"])
        self.assertEqual([s["nodeId"] for s in result["next"]], ["end"])
        self.assertIsNone(result["alternative"])

    def test_no_exit_free_fallback_when_exit_missing_or_unreachable(self):
        self.assert_no_recommendation(fork(inventory=()))
        self.assert_no_recommendation(dual(1, edges=[edge("a", "clue"), edge("clue", "end")]))
        for change in [dict(confirmed=False, typeStatus="unknown", knowledgeReason="recognition-uncertain"),
                       dict(completed=True, completionStatus="completed"), dict(type="dangerous_path")]:
            with self.subTest(change=change):
                exit_node = dict(node("end", 0, 1, "dangerous_end"), **change)
                result = plan([], clue(), exit_node, layer=2, endingMarks=marks(2, []),
                              edges=[edge("a", "clue"), edge("a", "end")])
                self.assert_no_recommendation(result)

    def test_only_item_can_complete_both_goals_and_reserve_still_applies(self):
        def jump(move):
            return plan([move], clue(), node("end", 2, 0, "dangerous_end"), ap=2, layer=2,
                        edges=[edge("a", "clue")], endingMarks=marks(2, []))

        route = jump(item(2))["primary"]
        self.assertEqual(route["nodes"], ["a", "clue", "end"])
        self.assertEqual(route["steps"][-1]["itemId"], item(2)["id"])
        for move in (item(2, hardReserve=1), item(11)):
            with self.subTest(move=move):
                self.assert_no_recommendation(jump(move))


if __name__ == "__main__":
    unittest.main()
