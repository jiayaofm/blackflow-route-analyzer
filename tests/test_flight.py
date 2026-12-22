"""大飞（可配置加工品）比较：保留/使用/脱困/耗尽/硬预留/缺参 + L2-5 条件回放。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import planner  # noqa: E402
import server  # noqa: E402

D = server.load_data()


def node(nid, tid, x=0.2):
    return {"id": nid, "x": x, "y": 0.5, "type": tid, "revealed": True,
            "existsConfirmed": True, "confirmed": True, "typeStatus": "confirmed",
            "completionStatus": "not-started", "knowledgeReason": "confirmed"}


def state(target_type="combat_elite", ap=2, uses=2, reserve=0, cost=1, ap_source=None):
    st = {
        "schemaVersion": 2, "layer": 1, "ap": ap, "difficulty": 1, "riskMode": "aggressive",
        "current": "a", "currentConfirmed": True, "squadId": "civilization", "relicIds": [],
        "goal": {"requireExit": False},
        "nodes": [node("a", "safe_corner"), node("b", "combat_normal", 0.5),
                  node("c", target_type, 0.8)],
        "edges": [{"from": "a", "to": "b", "cells": 2, "observed": True,
                   "structureStatus": "confirmed", "cellsStatus": "confirmed"}],
        "movementItems": [{"name": "结构性原理", "uses": uses, "apCost": cost,
                           "reach": {"kind": "list", "ids": ["c"]}, "crossLayer": False,
                           "keepCost": 0.75, "highValueGain": 7.0, "hardReserve": reserve,
                           "source": "manual"}],
    }
    if ap_source:
        st["apSource"] = ap_source
    return st


def run(st):
    return planner.plan_state(st, nodes_data=D["nodes"], squads_data=D["squads"],
                              relics_data=D["relics"], endings_data=D["endings"],
                              valuations=D["valuations"], rulebook=D["rulebook"])


class FlightComparisonTest(unittest.TestCase):
    def test_low_extra_benefit_keeps_item(self):
        res = run(state("combat_normal"))
        self.assertIsNone(res.get("blocked"))
        self.assertEqual(res["flight"]["decision"], "keep")
        self.assertEqual(res["primary"]["steps"][0]["mode"], "move")
        self.assertFalse(any(s.get("item") for s in res["primary"]["steps"]))

    def test_high_extra_benefit_uses_item(self):
        res = run(state("combat_elite"))
        self.assertEqual(res["flight"]["decision"], "use")
        step = res["primary"]["steps"][0]
        self.assertEqual(step["mode"], "item")
        self.assertEqual(step["item"], "结构性原理")
        self.assertEqual((step["usesBefore"], step["usesAfter"]), (2, 1))

    def test_rescue_when_walk_unaffordable(self):
        res = run(state("combat_elite", ap=1))
        self.assertEqual(res["flight"]["decision"], "use")
        self.assertIsNone(res["flight"]["walkBest"])
        self.assertEqual(res["primary"]["steps"][0]["mode"], "item")
        self.assertLessEqual(res["primary"]["apLeft"], 0)

    def test_exhausted_uses_cannot_fly(self):
        res = run(state("combat_elite", uses=0))
        self.assertEqual(res["flight"]["decision"], "keep")
        self.assertIsNone(res["flight"]["itemBest"])
        self.assertFalse(any(s.get("item") for r in res["routes"] for s in r["steps"]))

    def test_hard_reserve_blocks_use(self):
        res = run(state("combat_elite", uses=1, reserve=1))
        self.assertEqual(res["flight"]["decision"], "keep")
        self.assertIsNone(res["flight"]["itemBest"])

    def test_missing_ap_cost_is_conditional(self):
        res = run(state("combat_elite", cost=None))
        self.assertEqual(res["flight"]["decision"], "conditional")
        self.assertIsNone(res["flight"]["itemBest"])
        self.assertTrue(any("缺少" in w for w in res["warnings"]))

    def test_next_and_primary_same_source(self):
        res = run(state("combat_elite"))
        first = res["primary"]["steps"][0]
        brief = res["next"][0]
        self.assertEqual((brief["nodeId"], brief["mode"]), (first["nodeId"], first["mode"]))
        self.assertEqual(brief["item"], first["item"])

    def test_l2_5_conditional_replay_marks_derived_ap(self):
        # L2-5：步行 3 AP 不可用、AP=2 为推算；只作条件回放，不宣称当时绝对只能飞
        st = state("combat_elite", ap=2, uses=2, ap_source="derived")
        st["edges"][0]["cells"] = 3  # 步行 3 AP，超出当前 AP
        res = run(st)
        flight = res["flight"]
        self.assertEqual(flight["decision"], "conditional")
        self.assertIsNone(res["primary"])
        self.assertEqual(flight["apSource"], "derived")
        self.assertTrue(any("推算" in r for r in flight["reasons"]))
        cond = res.get("conditional") or []
        self.assertTrue(any(r.get("conditionalReason") == "derived-ap" for r in cond))
        self.assertTrue(any(p.get("type") == "derivedAp"
                            for r in cond for p in (r.get("premises") or [])))

    def test_flight_obeys_hard_constraints(self):
        # 硬约束导致 no-legal-route 时，flight 不能给出 use
        st = state("combat_elite", ap=1)
        st["nodes"][0]["completed"] = True
        st["constraints"] = [{"id": "nohunt", "strength": "hard", "scope": "layer",
                              "status": "verified", "predicate": {"kind": "maxHunt", "count": 0}}]
        res = run(st)
        self.assertEqual(res.get("blocked"), "no-legal-route")
        self.assertIsNone(res.get("primary"))
        self.assertNotEqual(res["flight"]["decision"], "use")
        self.assertIsNone(res["flight"]["itemBest"])

    def test_missing_reach_is_conditional(self):
        st = state("combat_elite")
        st["movementItems"][0].pop("reach")
        res = run(st)
        self.assertEqual(res["flight"]["decision"], "conditional")
        self.assertIsNone(res["flight"]["itemBest"])
        self.assertIn("reach", res["flight"]["items"][0]["missing"])
        self.assertFalse(any(s.get("item") for r in res["routes"] for s in r["steps"]))

    def test_item_and_walk_settle_same_target_identically(self):
        # 同一目标：步行与大飞除移动方式/成本外，结算（收益/事件/首通）一致
        base = state("combat_elite", ap=2)
        base["nodes"] = [node("a", "safe_corner"), node("b", "combat_elite", 0.5)]
        base["edges"] = [{"from": "a", "to": "b", "cells": 1, "observed": True,
                          "structureStatus": "confirmed", "cellsStatus": "confirmed"}]
        walk_state = {k: v for k, v in base.items() if k != "movementItems"}
        fly_state = dict(base)
        fly_state["edges"] = []
        fly_state["movementItems"] = [{"name": "结构性原理", "uses": 1, "apCost": 1,
                                       "reach": {"kind": "list", "ids": ["b"]},
                                       "keepCost": 0.0, "source": "manual"}]
        walk = run(walk_state)["primary"]["steps"][0]
        fly = run(fly_state)["primary"]["steps"][0]
        self.assertEqual(walk["value"], fly["value"])
        self.assertEqual(walk["kind"], fly["kind"])
        self.assertEqual(walk["cost"], fly["cost"])
        self.assertTrue(walk.get("usesBefore") is None)
        self.assertEqual((fly["usesBefore"], fly["usesAfter"]), (1, 0))

    def test_start_revisit_grants_no_first_clear_value(self):
        # 起点已完成：a→c→a 不能领 a 的首通收益
        st = state("combat_elite", ap=3)
        st["movementItems"][0]["reach"] = {"kind": "list", "ids": ["a", "c"]}
        res = run(st)
        self.assertIsNotNone(res.get("primary"))
        primary = res["primary"]
        self.assertEqual(primary["nodes"].count("a"), 1, primary["nodes"])
        self.assertNotIn("a", primary["nodes"][1:])


    def test_conservative_exit_priority_matches_primary(self):
        # 精确反例：保守模式下主推荐走出口，flight 不能因为分数高就建议大飞
        st = state("safe_corner", ap=2)
        st["riskMode"] = "conservative"
        st["nodes"].append(node("e", "dangerous_end", 0.6))
        st["edges"].append({"from": "a", "to": "e", "cells": 1, "observed": True,
                            "structureStatus": "confirmed", "cellsStatus": "confirmed"})
        res = run(st)
        primary = res["primary"]
        self.assertTrue(primary.get("exited") or primary["steps"][0]["kind"] == "exit")
        self.assertEqual(res["flight"]["decision"], "keep")
        self.assertIsNotNone(res["flight"]["itemBest"])  # 仅解释用，不作为推荐
        self.assertFalse(any(s.get("item") for s in primary["steps"]))

    def test_flight_decision_follows_primary_order(self):
        # use/keep 必须与主推荐首步一致（同一排序），而不是各自比分数
        cases = [state("combat_elite"), state("combat_normal")]
        for st in cases:
            res = run(st)
            primary = res.get("primary")
            uses_item = bool(primary and any(s.get("item") for s in primary["steps"]))
            self.assertEqual(res["flight"]["decision"], "use" if uses_item else "keep", st)

    def test_flight_tracks_changed_hunt_preference(self):
        st = state("combat_elite", ap=1)
        st["nodes"].append(node("e", "dangerous_end", 0.6))
        st["edges"].append({"from": "a", "to": "e", "cells": 1, "observed": True,
                            "structureStatus": "confirmed", "cellsStatus": "confirmed"})
        for mode, expected_route, expected_flight in (("avoid", "exit", "keep"),
                                                      ("prefer", "hunt", "use")):
            with self.subTest(mode=mode):
                st["huntPolicy"] = {"mode": mode}
                res = run(st)
                self.assertEqual(res["primary"]["endKind"], expected_route)
                self.assertEqual(res["flight"]["decision"], expected_flight)

    def test_soft_constraint_sort_is_shared(self):
        # 软约束影响 legal 排序时，flight 跟随排序结果
        st = state("combat_elite")
        st["constraints"] = [{"id": "prefer-walk", "strength": "soft", "scope": "firstStep",
                              "status": "verified", "predicate": {"kind": "firstStepType",
                                                                   "types": ["combat_elite"]}}]
        res = run(st)
        primary = res["primary"]
        self.assertIsNotNone(primary)
        uses_item = any(s.get("item") for s in primary["steps"])
        self.assertEqual(res["flight"]["decision"], "use" if uses_item else "keep")

    def test_no_duplicate_spend_in_one_route(self):
        # 同一条路线里次数只减不增，且不超过初始次数
        res = run(state("combat_elite", uses=2))
        for route in res.get("routes") or []:
            used = [s for s in route["steps"] if s.get("item")]
            before = [s["usesBefore"] for s in used]
            self.assertEqual(before, sorted(before, reverse=True))
            for s in used:
                self.assertGreater(s["usesBefore"], s["usesAfter"])

    def test_same_destination_and_cost_preserves_each_movement_mode(self):
        st = state(ap=1, uses=1)
        st["movementItems"].append({
            "name": "另一加工品", "uses": 1, "apCost": 1,
            "reach": {"kind": "list", "ids": ["c"]}, "keepCost": 0.25,
        })
        res = server.handle_plan({"state": st})
        self.assertEqual(res["primary"]["steps"][0]["item"], "另一加工品")
        self.assertIsNone(res["alternative"])  # Only one distinct first destination.
        self.assertEqual(res["flight"]["items"][0]["itemBest"]["firstItem"], "结构性原理")
        st["edges"].append({"from": "a", "to": "c", "cells": 1, "observed": True,
                            "structureStatus": "confirmed", "cellsStatus": "confirmed"})
        res = server.handle_plan({"state": st})
        self.assertEqual(res["primary"]["steps"][0]["mode"], "move")
        self.assertIsNone(res["alternative"])
        self.assertEqual(len(res["routes"]), 1)
        items = {i["name"]: i for i in res["flight"]["items"]}
        for name, item in items.items():
            self.assertEqual(item["decision"], "keep")
            self.assertEqual(item["itemBest"]["firstItem"], name)

    def test_zero_ap_and_origin_specific_reach_use_independent_stock(self):
        st = state(ap=2, uses=2, reserve=1, cost=0)
        st["edges"] = []
        st["movementItems"][0]["reach"] = {"kind": "byFrom", "targets": {"a": ["b", "b"]}}
        st["movementItems"].append({
            "name": "另一加工品", "uses": 1, "apCost": 1,
            "reach": {"kind": "byFrom", "targets": {"b": ["c"]}},
        })
        res = server.handle_plan({"state": st})
        steps = res["primary"]["steps"]
        self.assertEqual([s["nodeId"] for s in steps], ["b", "c"])
        self.assertEqual([(s["cost"], s["apAfter"]) for s in steps], [(0, 2), (1, 1)])
        self.assertEqual([(s["usesBefore"], s["usesAfter"]) for s in steps], [(2, 1), (1, 0)])
        self.assertEqual([i["decision"] for i in res["flight"]["items"]], ["use", "use"])
        st["ap"] = 0
        res = run(st)
        self.assertTrue(res["hunt"]["willTriggerNow"])
        self.assertIsNone(res["primary"])

    def test_malformed_reach_and_duplicate_names_leave_valid_item_available(self):
        st = state(ap=1)
        st["movementItems"] += [
            dict(st["movementItems"][0]),
            {"name": "缺范围", "uses": 1, "apCost": 1, "reach": {"kind": "list", "ids": "c"}},
            {"name": "可用加工品", "uses": 1, "apCost": 1, "reach": {"kind": "list", "ids": ["c"]}},
        ]
        res = server.handle_plan({"state": st})
        self.assertEqual(res["primary"]["steps"][0]["item"], "可用加工品")
        items = {i["name"]: i for i in res["flight"]["items"]}
        self.assertEqual(items["结构性原理"]["configIssue"], "duplicate-name")
        self.assertEqual(items["缺范围"]["missing"], ["reach"])
        self.assertEqual([i["decision"] for i in items.values()], ["conditional", "conditional", "use"])


if __name__ == "__main__":
    unittest.main()
