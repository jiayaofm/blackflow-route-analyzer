"""Specialist movement and search truncation regressions. No game or user database."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
import planner
import movement_rules as moves
from test_dual_reserve import item, node, plan
from test_movement_rules import fog


def truncated_first(jumps):
    """Only the expensive path survived the general search."""
    def run(engine):
        engine.truncated = True
        state = engine.root()
        route = (state, 0.0, [state.current], [], [])
        for code, dest in jumps:
            route = next(child for child in engine._children(*route)
                         if child[3][-1]["node"] == dest and
                         child[3][-1].get("itemId") == (item(code)["id"] if code else None))
        return [engine._candidate(*route)]
    return patch.object(planner.Planner, 'run', run)


class SaveMobilityTest(unittest.TestCase):
    def test_whistle_wins_regardless_of_order_and_reserve_switch(self):
        for layer in range(1, 6):
            for reverse in (False, True):
                with self.subTest(layer=layer, reverse=reverse):
                    stock = [item(11, 3), item(14, 2), item(6, 2), item(15)]
                    r = plan(stock[::-1] if reverse else stock, node("b", 0, 2),
                             layer=layer, comboReserve=False)
                    self.assertEqual(r['primary']['steps'][0]['itemId'], moves.WHISTLE)
                    self.assertEqual(r['next'][0]['item'], "M15")

    def test_replay_same_fog_source_ap_and_preserve_inventory(self):
        with truncated_first([(11, 'eye'), (6, 'other')]):
            r = plan([item(11, 2), item(15), item(6, 2), item(3, 3)],
                     fog("eye", 0, 2, "combat", idealSource=True, idealDomain=True),
                     node("other", 3, 2, "wish_granted"), ap=2)
        s, t = r["primary"]["steps"]
        self.assertEqual((s["itemId"], t["itemId"]), (moves.WHISTLE, item(6)["id"]))
        self.assertEqual((s["apAfter"], s["apRefund"], t["apAfter"]), (3, 2, 2))
        self.assertEqual((s["usesAfter"], t["usesAfter"]), (0, 1))
        self.assertEqual(r["primary"]["carry"]["big"], 2)
        self.assertEqual(len(r["exploration"]), 1)
        self.assertEqual(r["exploration"][0]["steps"], [s, t])
        self.assertEqual([i["decision"] for i in r["flight"]["items"]][:2], ["keep", "use"])

    def test_fog_whistle_cannot_fly_to_unknown_event_or_far_combat(self):
        for target in (fog('b', 0, 2, 'event'), fog('b', 0, 3, 'combat')):
            r = plan([item(11, 3),item(15)], target)
            self.assertEqual(r['primary']['steps'][0]['itemId'], moves.BIG_FLIGHT)

    def test_equal_total_spend_delays_the_big_flight(self):
        with truncated_first([(11,'b'),(15,'c')]):
            r = plan([item(11, 3),item(15)],node("b",0,2),node("c",2,2),ap=2)
        self.assertEqual([s["itemId"] for s in r["primary"]["steps"]],
                         [moves.WHISTLE, moves.BIG_FLIGHT])

    def test_manual_reserve_and_zero_cost_are_not_overwritten(self):
        for stock, relics, ap in [
            ([item(11,3),item(15,hardReserve=1)], [], 1),
            ([item(11,3,charges=[1,2]),item(15,2)], ["satiate"], 0)
        ]:
            with truncated_first([(11,'b')]):
                r = plan(stock,node('b',2,0),relicIds=relics,huntPolicy={'mode':'avoid'})
            s = r['primary']['steps'][0]
            self.assertEqual((s["itemId"],s["cost"]), (moves.BIG_FLIGHT,ap))

    def test_same_cost_walk_can_replace_snow(self):
        with truncated_first([(9,'b')]):
            r = plan([item(9,3)],node('b',0,1,'wish_granted'),edges=[['a','b']])
        self.assertIsNone(r['primary']['steps'][0]['itemId'])
        self.assertEqual(r['primary']['carry']['big'],3)

    def test_flight_premium_never_changes_the_destination(self):
        # Two confirmed choices, with the same 1 AP and hunt outcome.
        walk = node("b",0,1,"wish_granted")
        def pick(other, **options):
            return plan([item(11, 3, **options)],walk,other,edges=[["a","b"]])["primary"]
        small = node("c",3,3,"lost_wonderland")
        big = node("c",3,3,"shop_yellow")
        saved, regular = pick(small), pick(small, saveFlight=False)
        self.assertEqual(saved["nodes"], ["a", "c"])
        self.assertEqual(saved["nodes"], regular["nodes"])
        self.assertEqual(saved["score"], regular["score"])
        self.assertGreater(saved["movementWeight"], regular["movementWeight"])
        self.assertEqual(pick(big)["nodes"][-1], "c")

    def test_short_budget_still_seeks_full_nonflight_route(self):
        stock = [item(11, 3),item(15),item(3, 3),item(6)]
        # Many competing big flights, but the two fresh combat cells are in reach.
        nodes = [node("b",0,2), node("c",1,3)]
        nodes += [node("far"+str(i),20+i,20,"forest_empty") for i in range(38)]
        with patch.object(planner,"MAX_ROUTE_CANDIDATES",1000):
            r = plan(stock,*nodes,ap=2)
        self.assertTrue(r["meta"]["truncated"])
        self.assertEqual(r["primary"]["nodes"],["a","b","c"])
        self.assertEqual(r["primary"]["carry"]["big"],3)


if __name__ == "__main__":
    unittest.main()
