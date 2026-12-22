"""The fifth-floor route and its movement costs are decided separately."""
from pathlib import Path
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import server
from test_dual_reserve import item
from test_itinerary import advance, board


def short_trip(moves, ap=3):
    state = board()
    coords = {"start": [0, 0], "market": [1, 0], "prelude": [1, 1], "gate": [8, 4]}
    state["nodes"] = [dict(n, gridXY=coords[n["id"]]) for n in state["nodes"] if n["id"] in coords]
    state.update(edges=[], movementItems=moves, ap=ap)
    return state


class ItineraryAssignmentTest(unittest.TestCase):
    def test_whole_trip_beats_greedy_even_beyond_market_checkpoint(self):
        # M01 can serve either of the first two steps, M10 only the first.
        # The long final jump after the pact requires the sole M11.
        for cost, items, total in ((.5, ["M01", "M02", "M11"], 4.6),
                                   (100, ["M10", "M01", "M11"], 39.1)):
            moves = [item(11), item(10, keepCost=35), item(1, keepCost=.1),
                     item(2, keepCost=cost)]
            for stock in (moves, moves[::-1]):
                with self.subTest(cost=cost, first=stock[0]["name"]):
                    result = server.handle_plan({"state": short_trip(stock)})
                    trip = result["itinerary"]
                    self.assertEqual(trip["nodes"], ["start", "market", "prelude", "gate"])
                    self.assertEqual([s["item"] for s in trip["steps"]], items)
                    self.assertEqual(trip["movementWeight"], total)
                    self.assertEqual(trip["checkpoint"], "market")
                    self.assertEqual([s["item"] for s in result["primary"]["steps"]], items[:1])

    def test_cost_cannot_remove_a_reachable_detour(self):
        # Walking straight to the prelude skips a side encounter. The
        # engine makes the longer route with both the camp and side possible.
        def trip(price):
            state = board()
            if price is None:
                state["movementItems"].pop()  # engine absent
            else:
                state["movementItems"][-1]["keepCost"] = price
            return server.handle_plan({"state": state})["itinerary"]

        cheap, expensive, missing = trip(0), trip(1000), trip(None)
        self.assertEqual(cheap["nodes"], expensive["nodes"])
        self.assertIn("camp", expensive["nodes"])
        self.assertNotIn("camp", missing["nodes"])
        self.assertGreater(expensive["movementWeight"], missing["movementWeight"])
        self.assertEqual(cheap["steps"][2]["item"], "标准引擎")
        self.assertEqual(expensive["steps"][2]["item"], "气垫底座")

    def test_walk_unless_ap_would_run_out_before_the_pact(self):
        for ap, first, total in ((2, None, 9), (1, "M08", 13.5)):
            with self.subTest(ap=ap):
                state = short_trip([item(8, 3, charges=[1, 1, 1])], ap=ap)
                state["edges"] = [dict(board()["edges"][0], to="market")]
                trip = server.handle_plan({"state": state})["itinerary"]
                self.assertEqual([s["item"] for s in trip["steps"]], [first, "M08", "M08"])
                self.assertEqual(trip["movementWeight"], total)
                self.assertEqual(trip["apLeft"], 1)

    def test_whistle_on_fogged_source_preserves_refund_and_reserve(self):
        state = advance("prelude", 1, ["start", "event", "market", "camp", "island", "east"])
        state["endingMarks"].update(pact=True, fourth=None, target="gate")
        state["relicIds"] = ["sun_pact"]
        next(n for n in state["nodes"] if n["id"] == "source")["gridXY"] = [13, 5]
        for reserve, first in ((0, "M15"), (1, "M11")):
            with self.subTest(reserve=reserve):
                state["movementItems"] = [item(11), item(15, hardReserve=reserve)]
                trip = server.handle_plan({"state": state})["itinerary"]
                self.assertEqual(trip["nodes"], ["prelude", "source", "return", "gate"])
                self.assertEqual([s["item"] for s in trip["steps"]], [first, None, None])
                self.assertEqual(trip["steps"][0]["apRefund"], 2)
                self.assertEqual(trip["apLeft"], 0)


if __name__ == "__main__":
    unittest.main()
