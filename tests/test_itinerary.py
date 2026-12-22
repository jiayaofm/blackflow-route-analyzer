"""Offline end-to-end check of the fifth-floor two-ending itinerary."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def board():
    # Deliberately different IDs and coordinates from a live game. Fog at the
    # source hides its battle type, not the separately observed domain marker.
    def cell(key, x, y, kind, **marks):
        fog = kind.startswith("unknown_")
        return dict(id=key, gridXY=[x, y], type=kind, source="memory",
                    existsConfirmed=True, confirmed=not fog, revealed=not fog,
                    typeStatus="unknown" if fog else "confirmed", inferred=fog,
                    knowledgeReason="game-fog" if fog else "confirmed",
                    unknownKind={"unknown_fierce": "combat", "unknown_sly": "event"}.get(kind),
                    completed=key == "start",
                    completionStatus="current" if key == "start" else "not-started",
                    **marks)

    nodes = [
        cell("start", 1, 4, "forest_empty"),
        cell("event", 2, 4, "random_event"),
        cell("market", 2, 2, "shop_yellow"),
        cell("camp", 3, 1, "resident"),
        cell("island", 13, 3, "shop_green"),
        cell("west", 12, 3, "unknown_fierce"),
        cell("east", 14, 3, "unknown_sly"),
        cell("prelude", 13, 4, "destiny_point", ending4Prelude=True),
        cell("source", 7, 5, "unknown_fierce", idealSource=True, idealDomain=True),
        cell("return", 8, 5, "shop_green", idealDomain=True),
        cell("gate", 8, 4, "destiny_point", ending2Entry=True, idealDomain=True),
    ]
    # The direct walk to the prelude is shorter but bypasses the player's
    # choice of one additional fog cell before a diagonal engine jump.
    links = [("start", "event"), ("island", "west"), ("island", "east"),
             ("island", "prelude"), ("source", "return"), ("return", "gate")]
    edges = [{"from": a, "to": b, "observed": True, "source": "memory",
              "cells": 1, "cellsKnown": True, "cellsStatus": "confirmed",
              "structureStatus": "confirmed", "twoWay": True} for a, b in links]
    stock = [(11, "结构性原理", 1), (5, "气垫底座", 2), (10, "坎诺特的触须", 1),
             (3, "标准引擎", 3)]
    moves = [dict(id=f"rogue_6_scrap_M_{i:02d}", name=name, source="memory",
                  autoRule=True, uses=count, charges=[count], saveFlight=True)
             for i, name, count in stock]
    return dict(schemaVersion=2, layer=5, difficulty=16, squadId="civilization",
                current="start", currentConfirmed=True, ap=7, endingId="ending_1",
                riskMode="aggressive", huntPolicy={"mode": "prefer"},
                nodes=nodes, edges=edges, movementItems=moves,
                endingMarks=dict(layer=5, alpha=True, beta=True, prayer=True, pact=False,
                                 fourth="prelude", entry="gate", target="prelude"))


def advance(current, ap, cleared):
    """Build a fresh snapshot, without carrying forward any forecast."""
    state = dict(board(), current=current, ap=ap)
    for n in state["nodes"]:
        if n["id"] in cleared or n["id"] == current:
            n.update(completed=True, completionStatus="current" if n["id"] == current else "completed")
    return state


def reveal(state, key, kind):
    node = next(n for n in state["nodes"] if n["id"] == key)
    node.update(type=kind, unknownKind=None, confirmed=True, revealed=True, inferred=False,
                typeStatus="confirmed", knowledgeReason="confirmed")


class ItineraryTest(unittest.TestCase):
    def test_player_detour_and_safe_prefix(self):
        result = server.handle_plan({"state": board()})
        route = result["itinerary"]
        self.assertIsNotNone(route)
        self.assertIsNotNone(route["alternative"])
        self.assertEqual(route["checkpoint"], "market")
        self.assertTrue(route["notes"])
        self.assertEqual(result["primary"]["nodes"], ["start", "event", "market"])
        self.assertEqual([s["item"] for s in result["primary"]["steps"]], [None, "气垫底座"])
        both = [route, route["alternative"]]
        self.assertCountEqual([r["nodes"][5] for r in both], ["west", "east"])
        for path in both:
            branch = path["nodes"][5]
            with self.subTest(branch=branch):
                expected = ["start", "event", "market", "camp", "island", branch,
                            "prelude", "source", "return", "gate"]
                self.assertEqual(path["nodes"], expected)
                steps = path["steps"]
                self.assertEqual([s["nodeId"] for s in steps], expected[1:])
                self.assertEqual([s["item"] for s in steps],
                                 [None, "气垫底座", "标准引擎", "坎诺特的触须", None,
                                  "标准引擎", "结构性原理", None, None])
                self.assertEqual([s["stage"] for s in steps], ["before"]*6 + ["after"]*3)
                self.assertEqual([steps[i]["role"] for i in (1, 5, 6, 8)],
                                 ["yellow", "fourth", "ideal", "entry"])
                self.assertEqual([s["nodeId"] for s in steps if s["fog"]], [branch, "source"])
                self.assertEqual([s["cost"] for s in steps], [1]*9)
                self.assertEqual([s["apRefund"] for s in steps], [0]*6 + [2, 0, 0])
                self.assertEqual([s["apAfter"] for s in steps], [6, 5, 4, 3, 2, 1, 2, 1, 0])
                self.assertEqual(path["apLeft"], 0)

    def test_requires_confirmed_position_automatic_target_and_reserve_mode(self):
        for change in (dict(currentConfirmed=False), dict(comboReserve=False),
                       dict(endingMarks={}, endingLanding="prelude")):
            with self.subTest(change=change):
                self.assertIsNone(server.handle_plan({"state": dict(board(), **change)})["itinerary"])

    def test_never_spend_reserved_flight(self):
        state = board()
        state["movementItems"][0]["hardReserve"] = 1
        result = server.handle_plan({"state": state})
        self.assertIsNone(result["itinerary"])
        for route in result["routes"]:
            self.assertNotIn("结构性原理", [s["item"] for s in route["steps"]])

    def test_market_replan_uses_only_observed_inventory(self):
        state = advance("market", 5, ["start", "event"])
        state["movementItems"][1].update(uses=1, charges=[1])
        result = server.handle_plan({"state": state})
        self.assertEqual(result["primary"]["nodes"], ["market", "camp", "island"])
        self.assertEqual(result["itinerary"]["apLeft"], 0)
        self.assertEqual(result["itinerary"]["checkpoint"], "island")
        # Simulate replacing a shop-only jump with a zero-AP jetpack.
        state["movementItems"][2].update(id="rogue_6_scrap_M_08", name="一次性喷气背包")
        result = server.handle_plan({"state": state})
        trip = result["itinerary"]
        self.assertEqual(trip["apLeft"], 1)
        # Both full-map jumps are required. At equal total weight, spend
        # the cheaper one first and keep the zero-AP jetpack for the return.
        self.assertEqual([(s["nodeId"], s["item"]) for s in trip["steps"]
                          if s["nodeId"] in ("island", "source")],
                         [("island", "结构性原理"), ("source", "一次性喷气背包")])
        self.assertEqual(trip["movementWeight"], 10)
        self.assertNotIn("坎诺特的触须", [s["item"] for s in trip["steps"]])

    def test_island_reveal_triggers_paint_and_keeps_diagonal(self):
        state = advance("island", 3, ["start", "event", "market", "camp"])
        state["movementItems"] = [state["movementItems"][0], state["movementItems"][3]]
        state["movementItems"][1].update(uses=2, charges=[2])
        state["ownedParts"] = [dict(id="rogue_6_scrap_P_06", key=str(i)) for i in range(3)]
        result = server.handle_plan({"state": state})
        self.assertEqual(result["itinerary"]["checkpoint"], "prelude")
        self.assertEqual(result["primary"]["nodes"], result["itinerary"]["nodes"][:3])
        self.assertIn(result["next"][0]["nodeId"], ["east", "west"])
        self.assertEqual(result["primary"]["steps"][1]["item"], "标准引擎")
        self.assertEqual(result["primary"]["steps"][0]["conceptBonus"], 0)
        self.assertEqual(result["primary"]["rewardBasis"], "estimated")
        self.assertTrue(result["itinerary"]["alternative"])
        reveal(state, "east", "lose_and_gain")
        reveal(state, "west", "combat_elite")
        result = server.handle_plan({"state": state})
        self.assertEqual(result["primary"]["nodes"], ["island", "east", "prelude"])
        steps = result["itinerary"]["steps"]
        self.assertEqual([s["item"] for s in steps[:2]], ["标准引擎", "标准引擎"])
        self.assertEqual(steps[0]["conceptBonus"], 9)
        state["movementItems"][1].update(uses=1, charges=[1])
        trip = server.handle_plan({"state": state})["itinerary"]
        self.assertEqual([s["item"] for s in trip["steps"][:2]], [None, "标准引擎"])

    def test_after_pact_visibility_does_not_change_source_reach_or_refund(self):
        state = advance("prelude", 1, ["start", "event", "market", "camp", "island", "east"])
        state["endingMarks"].update(pact=True, fourth=None, target="gate")
        state["relicIds"] = ["sun_pact"]
        state["movementItems"] = state["movementItems"][:1]
        fog = server.handle_plan({"state": state})
        self.assertEqual(fog["itinerary"]["checkpoint"], "gate")
        self.assertEqual(fog["primary"]["nodes"], ["prelude", "source", "return", "gate"])
        self.assertEqual(fog["primary"]["nodes"], fog["itinerary"]["nodes"])
        self.assertEqual(fog["next"][0]["nodeId"], "source")
        self.assertEqual(fog["flight"]["decision"], "use")
        self.assertCountEqual(fog["flight"]["items"][0]["currentTargets"], ["source", "gate"])
        self.assertEqual(fog["primary"]["steps"][0]["knowledgeReason"], "game-fog")
        self.assertEqual(fog["primary"]["steps"][0]["typeId"], "unknown_fierce")
        self.assertEqual(fog["primary"]["refund"], 2)
        self.assertEqual(fog["primary"]["apLeft"], 0)
        self.assertEqual(fog["alternative"]["nodes"], ["prelude", "gate"])
        reveal(state, "source", "combat_elite")
        seen = server.handle_plan({"state": state})
        self.assertEqual(seen["primary"]["nodes"], ["prelude", "source", "return", "gate"])
        self.assertIn("source", seen["flight"]["items"][0]["currentTargets"])
        self.assertEqual(seen["itinerary"]["steps"][0]["apAfter"], 2)

    def test_stale_or_manual_source_never_funds_a_fog_jump(self):
        for change in (dict(manualIdeal=True), dict(completed=True, completionStatus="completed"),
                       dict(existsConfirmed=False), dict(knowledgeReason="recognition-uncertain")):
            with self.subTest(change=change):
                state = board()
                next(n for n in state["nodes"] if n["id"] == "source").update(change)
                trip = server.handle_plan({"state": state})["itinerary"]
                if trip:
                    self.assertNotIn("source", trip["nodes"])
                    self.assertTrue(all(s["apRefund"] == 0 for s in trip["steps"]))

    def test_no_ideal_refund_for_other_squads(self):
        state = dict(board(), squadId="commander")
        route = server.handle_plan({"state": state})["itinerary"]
        self.assertIsNotNone(route)
        self.assertEqual(route["nodes"][-2:], ["prelude", "gate"])
        self.assertTrue(all(s["apRefund"] == 0 for s in route["steps"]))
        self.assertEqual(route["apLeft"], state["ap"] - sum(s["cost"] for s in route["steps"]))

    def test_map_only_pact_counts_physical_slots_and_conflicts_are_safe(self):
        state = advance("prelude", 1, ["start", "event", "market", "camp", "island", "east"])
        state["endingMarks"].update(pact=True, fourth=None, target="gate")
        state.update(edges=[], relicIds=[])
        state["movementItems"] = [dict(state["movementItems"][0], uses=3, charges=[3])]
        reveal(state, "source", "combat_normal")
        result = server.handle_plan({"state": state})
        self.assertEqual(result["flight"]["items"][0]["uses"], 1)
        self.assertTrue(result["flight"]["items"][0]["breakOnUse"])
        self.assertEqual(result["primary"]["nodes"], ["prelude", "gate"])
        self.assertIsNone(result["itinerary"])
        conflict = server.handle_plan({"state": dict(board(), relicIds=["sun_pact"])})
        self.assertIsNone(conflict["itinerary"])
        self.assertIsNone(conflict["mobilityReserve"]["automatic"])
        self.assertTrue(any("不一致" in w for w in conflict["warnings"]))

    def test_duplicate_or_completed_source_does_not_refund(self):
        for extra in (True, False):
            state = advance("prelude", 1, ["start", "event", "market", "camp", "island", "east"])
            state["endingMarks"].update(pact=True, fourth=None, target="gate")
            state["movementItems"] = state["movementItems"][:1]
            if extra:
                next(n for n in state["nodes"] if n["id"] == "return").update(
                    idealSource=True, manualIdeal=True)
            else:
                reveal(state, "source", "combat_normal")
                next(n for n in state["nodes"] if n["id"] == "source").update(
                    completionStatus="completed", completed=False)
            result = server.handle_plan({"state": state})
            self.assertIsNone(result["itinerary"])
            self.assertEqual(result["primary"]["refund"], 0)

    def test_free_jumps_on_two_separate_items_can_finish_with_one_ap(self):
        state = board()
        state["nodes"] = [n for n in state["nodes"] if n["id"] in {"start", "market", "prelude", "gate"}]
        state["edges"] = [dict(state["edges"][0], to="market")]
        state["ap"] = 2
        state["movementItems"] = [dict(id="rogue_6_scrap_M_08", name="一次性喷气背包",
                                      source="memory", autoRule=True, uses=2, charges=[1, 1])]
        trip = server.handle_plan({"state": state})["itinerary"]
        self.assertEqual(trip["nodes"], ["start", "market", "prelude", "gate"])
        self.assertEqual([s["apAfter"] for s in trip["steps"]], [1, 1, 1])
        state["movementItems"][0].update(uses=1, charges=[1])
        self.assertIsNone(server.handle_plan({"state": state})["itinerary"])


if __name__ == "__main__":
    unittest.main()
