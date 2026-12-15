"""规划器行为测试：出口/追猎分离、硬约束、回走、难度、未知先验、推荐一致性。"""

from __future__ import annotations

import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import planner  # noqa: E402
import rules  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, "data", name), "r", encoding="utf-8") as fh:
        return json.load(fh)


NODES = load("nodes.json")
SQUADS = load("squads.json")
RELICS = load("relics.json")
ENDINGS = load("endings.json")
VALUATIONS = load("valuations.json")
RULEBOOK = load("rulebook.json")


def plan(state, **kw):
    return planner.plan_state(
        state, nodes_data=NODES, squads_data=SQUADS, relics_data=RELICS,
        endings_data=ENDINGS, valuations=VALUATIONS, rulebook=RULEBOOK, **kw
    )


def base_state(**over):
    state = {
        "schemaVersion": 2, "layer": 2, "ap": 3, "difficulty": 16,
        "riskMode": "aggressive", "current": "a", "currentConfirmed": True,
        "squadId": "civilization", "endingId": "ending_1",
        "civilization": {"tier": "unknown", "unlocked": True},
        "nodes": [
            {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
            {"id": "h", "x": 0.4, "y": 0.2, "type": "combat_elite"},
            {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end"},
            {"id": "i", "x": 0.4, "y": 0.8, "type": "ideal_source"},
            {"id": "n", "x": 0.6, "y": 0.2, "type": "shop_yellow"},
        ],
        "edges": [
            {"from": "a", "to": "h", "cells": 1},
            {"from": "a", "to": "i", "cells": 1},
            {"from": "a", "to": "e", "cells": 3},
            {"from": "h", "to": "e", "cells": 1},
            {"from": "h", "to": "n", "cells": 1},
        ],
        "goal": {"requireExit": True, "exitKind": "any"},
    }
    state.update(over)
    return state


class EdgeCertaintyTest(unittest.TestCase):
    def test_needs_review_cells_not_in_legal_primary(self):
        st = base_state(ap=2, edges=[
            {"from": "a", "to": "e", "cells": 1,
             "observed": True, "source": "screenshot",
             "structureStatus": "confirmed", "cellsStatus": "needs-review",
             "frameId": "f1"},
        ])
        res = plan(st)
        self.assertEqual(res["primary"], None)
        self.assertTrue(all(r.get("routeClass") != "legal" for r in (res.get("routes") or [])))

    def test_legal_actions_use_same_predicate(self):
        st = base_state(ap=2, edges=[
            {"from": "a", "to": "e", "cells": 1,
             "observed": True, "structureStatus": "user-confirmed",
             "cellsStatus": "needs-review"},
        ])
        normalized = rules.normalize_state(st)
        graph = rules.build_graph(normalized)
        actions = rules.legal_actions(normalized, graph, NODES)
        self.assertEqual([a for a in actions if a.get("kind") in ("move", "exit")], [])
        with self.assertRaises(rules.RulesError):
            rules.apply_action(normalized, {"kind": "exit", "to": "e", "cost": 1}, NODES)

    def test_edge_metadata_preserved(self):
        st = base_state(edges=[
            {"from": "a", "to": "h", "cells": 2, "observed": False,
             "source": "template", "structureStatus": "user-confirmed",
             "cellsStatus": "inferred", "frameId": "f1", "templateId": "II:2.10",
             "templateVersion": "II"},
        ])
        normalized = rules.normalize_state(st)
        edge = normalized["edges"][0]
        self.assertEqual(edge["source"], "template")
        self.assertEqual(edge["structureStatus"], "user-confirmed")
        self.assertEqual(edge["cellsStatus"], "inferred")
        self.assertEqual(edge["frameId"], "f1")
        self.assertEqual(edge["templateId"], "II:2.10")

class RouteSemanticsTest(unittest.TestCase):
    def test_exit_terminates_route(self):
        res = plan(base_state(ap=4))
        self.assertTrue(res["routes"])
        for route in res["routes"]:
            if route["exited"]:
                self.assertEqual(route["endKind"], "exit")
                self.assertEqual(route["steps"][-1]["kind"], "exit")
                # 出口只能是最后一步
                self.assertFalse(any(s["kind"] == "exit" for s in route["steps"][:-1]))

    def test_completed_node_no_first_clear_reward(self):
        state = base_state(
            ap=4,
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "b", "x": 0.4, "y": 0.5, "type": "shop_yellow"},
                {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end", "revealed": True},
            ],
            edges=[["a", "b"], ["b", "a"], ["a", "e"]],
        )
        res = plan(state)
        # 找到 a→b→a→e 这种回走的路线
        walked = [r for r in res["routes"] if r["nodes"] == ["a", "b", "a", "e"]]
        if not walked:
            # 退而求其次：任何含重复节点的路线，重复进入的节点价值必须为 0
            walked = [r for r in res["routes"] if len(r["nodes"]) != len(set(r["nodes"]))]
        self.assertTrue(walked, "应存在回走路线")
        route = walked[0]
        seen = set()
        for step in route["steps"]:
            if step["nodeId"] in seen:
                self.assertEqual(step["value"], 0.0, "已完成节点不应再给首通收益")
            seen.add(step["nodeId"])

    def test_backtrack_to_exit_scores_only_new_nodes(self):
        state = base_state(
            ap=4,
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "b", "x": 0.4, "y": 0.5, "type": "shop_yellow"},
                {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end", "revealed": True},
            ],
            edges=[["a", "b"], ["b", "a"], ["a", "e"]],
        )
        res = plan(state)
        route = [r for r in res["routes"] if r["nodes"] == ["a", "b", "a", "e"]][0]
        total = round(sum(s["value"] for s in route["steps"]), 2)
        self.assertEqual(route["score"], total)

    def test_ap_zero_triggers_hunt(self):
        res = plan(base_state(ap=2))
        hunt_routes = [r for r in res["routes"] if r["endKind"] == "hunt"]
        self.assertTrue(hunt_routes, "2 AP 时应存在耗尽行动力并触发追猎的路线")
        self.assertTrue(hunt_routes[0]["huntWillTrigger"])

    def test_hunt_policy_is_not_hard_constraint(self):
        res = plan(base_state(ap=2, huntPolicy={"mode": "avoid"}), top_k=20)
        self.assertTrue(any(r["endKind"] == "hunt" for r in res["routes"]),
                        "avoid 只是偏好，不能剪掉合法追猎路线")


class RiskModeTest(unittest.TestCase):
    def test_aggressive_prefers_hunt(self):
        # 线性图：最后 1 AP 只能用来清一个新节点，收益最高的合法方案就是追猎
        state = base_state(
            ap=3, riskMode="aggressive",
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "h", "x": 0.35, "y": 0.5, "type": "combat_elite"},
                {"id": "n", "x": 0.6, "y": 0.5, "type": "shop_yellow"},
                {"id": "z", "x": 0.85, "y": 0.5, "type": "combat_normal"},
            ],
            edges=[["a", "h"], ["h", "n"], ["n", "z"]],
            goal={"requireExit": False, "exitKind": "any"},
        )
        res = plan(state)
        self.assertEqual(res["routes"][0]["endKind"], "hunt")

    def test_conservative_prefers_exit(self):
        res = plan(base_state(ap=3, riskMode="conservative"))
        self.assertEqual(res["routes"][0]["endKind"], "exit")

    def test_explicit_hunt_preference_ranks_both_legal_branches(self):
        for risk_mode in ("aggressive", "conservative"):
            default = "hunt" if risk_mode == "aggressive" else "exit"
            for mode, expected in (("avoid", "exit"), ("prefer", "hunt"),
                                   ("allow", default), ("auto", default)):
                with self.subTest(risk_mode=risk_mode, mode=mode):
                    result = plan(base_state(ap=1, riskMode=risk_mode,
                                             huntPolicy={"mode": mode},
                                             edges=[["a", "h"], ["a", "e"]]))
                    self.assertEqual(result["primary"]["endKind"], expected)
                    self.assertEqual({r["endKind"] for r in result["routes"]}, {"exit", "hunt"})
                    self.assertNotEqual(result["alternative"]["endKind"], expected)

    def test_avoid_keeps_only_legal_hunt_as_recommendation(self):
        result = plan(base_state(ap=1, huntPolicy={"mode": "avoid"}, edges=[["a", "h"]]))
        self.assertEqual(result["primary"]["endKind"], "hunt")
        self.assertTrue(result["primary"]["huntWillTrigger"])

    def test_hard_constraint_beats_high_score(self):
        state = base_state(
            ap=3, riskMode="aggressive", huntPolicy={"mode": "prefer"},
            constraints=[{
                "id": "no-hunt", "scope": "layer",
                "predicate": {"kind": "maxHunt", "count": 0},
                "strength": "hard", "status": "verified", "source": "test",
            }],
        )
        res = plan(state)
        self.assertNotEqual(res["routes"][0]["endKind"], "hunt",
                            "硬约束不能被高收益追猎路线覆盖")
        hunt = [r for r in res["routes"] if r["endKind"] == "hunt"]
        if hunt:
            self.assertEqual(hunt[0]["constraints"][0]["status"], "violated")


class CivilizationTest(unittest.TestCase):
    def test_ideal_source_refund_only_once(self):
        state = base_state(ap=2, civilization={"tier": 2, "unlocked": True},
                           nodes=[
                               {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                               {"id": "i", "x": 0.4, "y": 0.5, "type": "ideal_source"},
                               {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end"},
                           ],
                           edges=[["a", "i"], ["i", "a"], ["a", "e"]])
        res = plan(state, top_k=20)
        repeated = [r for r in res["routes"] if r["nodes"].count("i") >= 2]
        self.assertTrue(repeated, "应存在重复经过理想源的路线")
        for route in repeated:
            refunds = sum(s["apRefund"] for s in route["steps"] if s["nodeId"] == "i")
            self.assertEqual(refunds, 2, "AP 固定 +2，且同一理想源只返还一次")
            events = [e for e in route["events"] if e["type"] == "idealSourceDestroyed"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["collectibles"], 4, "tier2 收藏品应为 4")




class KnowledgeReasonTest(unittest.TestCase):
    def _state(self, node, ap=1):
        state = base_state(ap=ap)
        state["nodes"] = [
            {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner",
             "knowledgeReason": "confirmed", "existsConfirmed": True,
             "typeStatus": "confirmed", "completionStatus": "completed"},
            node,
        ]
        state["edges"] = [{"from": "a", "to": "b", "cells": 1,
                           "observed": True, "structureStatus": "confirmed",
                           "cellsStatus": "confirmed"}]
        return state

    def test_game_fog_is_exploration_not_legal(self):
        node = {"id": "b", "x": 0.5, "y": 0.5, "type": "unknown",
                "knowledgeReason": "game-fog", "existsConfirmed": True,
                "typeStatus": "unknown", "completionStatus": "unknown"}
        res = plan(self._state(node))
        self.assertIsNotNone(res["primary"])
        self.assertEqual(res["primary"]["routeClass"], "exploration")
        self.assertEqual(res["primary"]["rewardBasis"], "estimated")
        self.assertEqual(res["meta"]["routeCounts"]["legal"], 0)
        self.assertEqual(res["routes"], [])

    def test_template_inferred_not_legal_primary(self):
        node = {"id": "b", "x": 0.5, "y": 0.5, "type": "unknown",
                "source": "template", "inferred": True, "revealed": False,
                "confirmed": False}
        res = plan(self._state(node))
        self.assertIsNone(res["primary"])
        self.assertEqual(res["meta"]["routeCounts"]["legal"], 0)
        self.assertTrue(res["conditional"])
        self.assertTrue(all(r["routeClass"] == "conditional" for r in res["conditional"]))
        self.assertTrue(all(r.get("rewardBasis") == "confirmed" for r in res["routes"]))


    def test_recognition_uncertain_conditional(self):
        node = {"id": "b", "x": 0.5, "y": 0.5, "type": "unknown",
                "source": "small-circle-grid", "inferred": True,
                "knowledgeReason": "recognition-uncertain",
                "existsConfirmed": False, "typeStatus": "unknown",
                "completionStatus": "unknown"}
        res = plan(self._state(node))
        self.assertIsNone(res["primary"])
        self.assertEqual(res["meta"]["routeCounts"]["legal"], 0)
        self.assertTrue(res["conditional"])

    def test_confirmed_known_node_legal_positive(self):
        node = {"id": "b", "x": 0.5, "y": 0.5, "type": "safe_corner",
                "knowledgeReason": "confirmed", "existsConfirmed": True,
                "typeStatus": "confirmed", "completionStatus": "not-started"}
        res = plan(self._state(node))
        self.assertIsNotNone(res["primary"])
        self.assertEqual(res["primary"]["routeClass"], "legal")

    def test_completed_unknown_node_backtrack_zero(self):
        state = self._state({"id": "b", "x": 0.5, "y": 0.5, "type": "unknown",
                             "knowledgeReason": "confirmed", "existsConfirmed": True,
                             "typeStatus": "unknown", "completionStatus": "completed"}, ap=4)
        state["nodes"][1]["completed"] = True
        state["edges"] = [["a", "b"], ["b", "a"], ["a", "e"]]
        state["nodes"].append({"id": "e", "x": 0.8, "y": 0.5,
                               "type": "dangerous_end", "revealed": True,
                               "knowledgeReason": "confirmed", "existsConfirmed": True,
                               "typeStatus": "confirmed", "completionStatus": "not-started"})
        res = plan(state)
        routes = [r for r in (res["routes"] + res["conditional"] + res["exploration"])
                  if len(r["nodes"]) != len(set(r["nodes"]))]
        self.assertTrue(routes, "需要回走路线")
        for route in routes:
            seen = set()
            for step in route["steps"]:
                if step["nodeId"] in seen:
                    self.assertEqual(step["value"], 0.0)
                seen.add(step["nodeId"])

    def test_schema_fields_roundtrip(self):
        raw = {"id": "x", "type": "unknown", "source": "template",
               "inferred": True, "knowledgeReason": "template-inferred",
               "existsConfirmed": False, "typeStatus": "unknown",
               "completionStatus": "unknown"}
        norm = rules._normalize_node(raw, NODES)
        self.assertEqual(norm["knowledgeReason"], "template-inferred")
        self.assertFalse(norm["existsConfirmed"])
        self.assertEqual(norm["typeStatus"], "unknown")
        self.assertEqual(norm["completionStatus"], "unknown")




class PendingMapTest(unittest.TestCase):
    def test_pending_nodes_block_plan(self):
        state = base_state()
        state["pendingNodes"] = [{"id": "p1", "x": 0.9, "y": 0.9,
                                   "type": "unknown", "source": "screenshot"}]
        res = plan(state)
        self.assertEqual(res["blocked"], "pending-map-conflicts")
        self.assertIsNone(res["primary"])
        self.assertEqual(res["routes"], [])
        self.assertEqual(res["meta"]["pendingNodes"], 1)
        self.assertIn("待处理截图点", " ".join(res["warnings"]))

    def test_pending_edges_block_plan(self):
        state = base_state()
        state["pendingEdges"] = [{"from": "a", "to": "h", "cells": 1}]
        res = plan(state)
        self.assertEqual(res["blocked"], "pending-map-conflicts")
        self.assertEqual(res["meta"]["pendingEdges"], 1)
        self.assertIsNone(res["primary"])


class DifficultyTest(unittest.TestCase):
    def test_n16_exit_perk_zero_vs_normal(self):
        def perk(difficulty):
            res = plan(base_state(ap=4, difficulty=difficulty))
            exit_route = [r for r in res["routes"] if r["endKind"] == "exit"][0]
            ev = [e for e in exit_route["events"] if e["type"] == "exitReward"]
            return ev[0]["processedGood"] if ev else None
        self.assertEqual(perk(0), 1)
        self.assertEqual(perk(16), 0)

    def test_n16_shop_price_config(self):
        for entry in NODES["types"]:
            if entry["id"] in ("shop_yellow", "shop_green"):
                self.assertEqual(entry["shop"]["n16PriceDelta"], 4)
                self.assertEqual(entry["shop"]["basePriceDelta"], 0)

    def test_n16_warning_and_delta(self):
        res = plan(base_state(difficulty=16, ap=4))
        self.assertTrue(any("+4" in w for w in res["warnings"]))
        self.assertTrue(any("N16" in w for w in res["warnings"]))


class UnknownTest(unittest.TestCase):
    def test_fallback_uses_per_node_mean(self):
        valuations = {
            "schemaVersion": 1, "status": "heuristic_unvalidated",
            "types": {
                "t1": {"baseValue": 1.0, "risk": 0.0, "layerScale": {"early": 1.0, "mid": 1.0, "late": 1.0}},
                "t2": {"baseValue": 30.0, "risk": 0.0, "layerScale": {"early": 1.0, "mid": 1.0, "late": 1.0}},
            },
            "squads": {}, "relics": {}, "endings": {},
            "unknown": {"fallbackEvFactor": 0.5},
        }
        nodes_data = {"types": [{"id": "t1", "name": "低"}, {"id": "t2", "name": "高"}, {"id": "unknown", "name": "未知"}]}
        nodes = [{"id": "c", "x": 0.5, "y": 0.5, "type": "t1", "revealed": True}]
        for k in range(8):
            nid = "l%d" % k
            nodes.append({"id": nid, "x": 0.1, "y": 0.1 + k * 0.02, "type": "t1", "revealed": True})
        nodes.append({"id": "hi", "x": 0.9, "y": 0.9, "type": "t2", "revealed": True})
        nodes.append({"id": "fog", "x": 0.3, "y": 0.3, "type": "unknown", "revealed": False})
        edges = [{"from": "c", "to": "l%d" % k} for k in range(8)] + [{"from": "c", "to": "fog"}]
        state = {"schemaVersion": 2, "layer": 1, "ap": 1, "difficulty": 0, "riskMode": "aggressive",
                 "current": "c", "currentConfirmed": True, "nodes": nodes, "edges": edges,
                 "goal": {"requireExit": False}}
        res = planner.plan_state(
            state, nodes_data=nodes_data, squads_data=[], relics_data=[], endings_data=[],
            valuations=valuations, rulebook={},
        )
        est = res["meta"]["unknownEstimate"]["unclassified"]
        self.assertAlmostEqual(est["value"], 1.95, places=2)
        self.assertEqual(est["basis"], "map-node-mean-fallback")

    def test_fog_vs_recognition_unknown(self):
        state = base_state(
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "fog", "x": 0.4, "y": 0.5, "type": "unknown", "revealed": False},
                {"id": "shot", "x": 0.6, "y": 0.5, "type": "shop_yellow", "revealed": True,
                 "source": "screenshot", "confidence": 0.4, "confirmed": False},
                {"id": "e", "x": 0.9, "y": 0.5, "type": "dangerous_end"},
            ],
            edges=[["a", "fog"], ["fog", "shot"], ["shot", "e"]],
        )
        res = plan(state)
        self.assertEqual(res["meta"]["fogCount"], 1)
        self.assertEqual(res["meta"]["uncertainCount"], 1)
        self.assertTrue(any("迷雾" in w for w in res["warnings"]))
        self.assertTrue(any("未确认的识别节点" in w for w in res["warnings"]))

    def test_unknown_exit_is_unconfirmed(self):
        state = base_state(
            ap=3,
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                   {"id": "b", "x": 0.5, "y": 0.5, "type": "shop_yellow"}],
            edges=[["a", "b"]],
        )
        res = plan(state)
        self.assertFalse(res["meta"]["exit"]["known"])
        self.assertTrue(any("未观测到出口" in w for w in res["warnings"]))
        self.assertEqual(res["ending"]["calibration"], "unknown")


class RecommendationTest(unittest.TestCase):
    def test_next_matches_top1_and_deterministic(self):
        a = plan(base_state(ap=4))
        b = plan(base_state(ap=4))
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True),
                         json.dumps(b, ensure_ascii=False, sort_keys=True))
        self.assertEqual(a["primary"]["score"], a["routes"][0]["score"])
        self.assertNotEqual(a["primary"]["steps"][0]["nodeId"],
                            (a["alternative"] or {}).get("steps", [{}])[0].get("nodeId"))

    def test_blocked_when_current_unconfirmed(self):
        res = plan(base_state(currentConfirmed=False))
        self.assertEqual(res["blocked"], "current-unconfirmed")
        self.assertEqual(res["next"], [])
        self.assertIsNone(res["primary"])

    def test_no_missing_goal_penalty(self):
        res = plan(base_state(ap=4))
        route = res["routes"][0]
        expected = round(sum(s["value"] for s in route["steps"]), 2)
        self.assertEqual(route["score"], expected)

    def test_legacy_type_warns(self):
        state = base_state(
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                   {"id": "z", "x": 0.5, "y": 0.5, "type": "hunt_boss"}],
            edges=[["a", "z"]],
        )
        res = plan(state)
        self.assertTrue(any("旧类型" in w for w in res["warnings"]))


class RouteClassTest(unittest.TestCase):
    """硬约束剔除：violated 不进推荐，unknown 标 conditional，soft 只排序。"""

    def test_all_violated_blocks(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "avoid-start-step", "scope": "step",
            "predicate": {"kind": "avoidTypes", "types": ["safe_corner"]},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route")
        self.assertIsNone(res["primary"])
        self.assertEqual(res["next"], [])
        self.assertEqual(res["routes"], [])
        self.assertTrue(res["infeasible"])
        self.assertTrue(all(r["routeClass"] == "infeasible" for r in res["infeasible"]))
        self.assertTrue(any("没有合法路线" in w for w in res["warnings"]))

    def test_violated_high_score_not_recommended(self):
        state = base_state(
            ap=3, riskMode="aggressive",
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "h", "x": 0.35, "y": 0.5, "type": "combat_elite"},
                {"id": "n", "x": 0.6, "y": 0.5, "type": "shop_yellow"},
                {"id": "z", "x": 0.85, "y": 0.5, "type": "combat_normal"},
            ],
            edges=[["a", "h"], ["h", "n"], ["n", "z"]],
            goal={"requireExit": False},
            constraints=[{
                "id": "no-hunt", "scope": "layer",
                "predicate": {"kind": "maxHunt", "count": 0},
                "strength": "hard", "status": "verified", "source": "test",
            }],
        )
        res = plan(state)
        self.assertIsNone(res["blocked"])
        self.assertTrue(res["routes"])
        self.assertTrue(all(r["routeClass"] == "legal" for r in res["routes"]))
        self.assertNotIn("hunt", [r["endKind"] for r in res["routes"]])
        self.assertNotIn("hunt", [s["kind"] for s in res["primary"]["steps"]])
        hunt_scores = [r["score"] for r in res["infeasible"] if r["endKind"] == "hunt"]
        self.assertTrue(hunt_scores)
        self.assertGreater(max(hunt_scores), res["primary"]["score"],
                           "被剔除的违规高分路线不能进入推荐")

    def test_hard_unknown_is_conditional(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "unknown-premise", "scope": "run",
            "predicate": {"kind": "unknown"},
            "strength": "hard", "status": "unknown", "source": "test",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route")
        self.assertIsNone(res["primary"])
        self.assertEqual(res["next"], [])
        self.assertEqual(res["routes"], [])
        self.assertTrue(res["conditional"])
        self.assertTrue(all(r["routeClass"] == "conditional" for r in res["conditional"]))
        self.assertTrue(any("前提未确认" in w for w in res["warnings"]))

    def test_soft_violation_only_demotes(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "soft-no-hunt", "scope": "layer",
            "predicate": {"kind": "maxHunt", "count": 0},
            "strength": "soft", "status": "verified", "source": "test",
        }]), top_k=100)
        self.assertIsNone(res["blocked"])
        self.assertTrue(res["routes"])
        self.assertIn("hunt", [r["endKind"] for r in res["routes"]],
                      "soft 约束不能淘汰路线，只能降序")
        self.assertTrue(all(r["routeClass"] == "legal" for r in res["routes"]))

    def test_next_matches_primary_first_step(self):
        res = plan(base_state(ap=4))
        self.assertIsNotNone(res["primary"])
        self.assertTrue(res["next"])
        first = res["primary"]["steps"][0]
        nxt = res["next"][0]
        self.assertEqual(first["nodeId"], nxt["nodeId"])
        self.assertEqual(first["kind"], nxt["kind"])
        self.assertEqual(nxt["routeClass"], "legal")
        self.assertEqual(res["primary"]["routeClass"], "legal")


class ConstraintSemanticsTest(unittest.TestCase):
    """R1：pending 不算 verified；scope/endingProgress 真正参与；未支持 predicate 不假判定。"""

    def test_pending_is_not_verified(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "pending-exit", "scope": "layer",
            "predicate": {"kind": "exit", "exitKind": "any"},
            "strength": "hard", "status": "pending", "source": "rulebook:pending",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route")
        self.assertIsNone(res["primary"])
        statuses = {c["status"] for r in res["conditional"] for c in r["constraints"]}
        self.assertEqual(statuses, {"unknown"})

    def test_cross_layer_progress_satisfies_run_scope(self):
        res = plan(base_state(ap=3, endingProgress={"ending1.stage": 2}, constraints=[{
            "id": "stage-2", "scope": "run",
            "predicate": {"kind": "progress", "key": "ending1.stage", "op": ">=", "value": 2},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertIsNone(res["blocked"])
        self.assertIsNotNone(res["primary"])
        self.assertTrue(all(
            c["status"] == "satisfied"
            for r in res["routes"] for c in r["constraints"] if c["id"] == "stage-2"
        ))

    def test_progress_missing_is_unknown(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "stage-3", "scope": "run",
            "predicate": {"kind": "progress", "key": "ending1.stage", "op": ">=", "value": 3},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route")
        self.assertTrue(res["conditional"])

    def test_scope_is_enforced(self):
        # avoidTypes 只支持 step；layer 作用域 → unknown
        res_layer = plan(base_state(ap=3, constraints=[{
            "id": "avoid-shop-layer", "scope": "layer",
            "predicate": {"kind": "avoidTypes", "types": ["shop_yellow"]},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertEqual(res_layer["blocked"], "no-legal-route")
        self.assertTrue(all(c["status"] == "unknown"
                            for r in res_layer["conditional"] for c in r["constraints"]))

        # avoidTypes + step 作用域：经过商店的路线 violated（被剔除），不经过的 legal
        res_step = plan(base_state(
            ap=3,
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                   {"id": "s", "x": 0.4, "y": 0.5, "type": "shop_yellow"},
                   {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end"}],
            edges=[["a", "s"], ["s", "e"], ["a", "e"]],
            constraints=[{
                "id": "avoid-shop-step", "scope": "step",
                "predicate": {"kind": "avoidTypes", "types": ["shop_yellow"]},
                "strength": "hard", "status": "verified", "source": "test",
            }],
        ))
        self.assertTrue(res_step["routes"])
        for route in res_step["routes"]:
            self.assertNotIn("s", route["nodes"])
        self.assertTrue(any("s" in r["nodes"] for r in res_step["infeasible"]))

    def test_visit_types_with_step_scope_is_unknown(self):
        res = plan(base_state(ap=3, constraints=[{
            "id": "visit-step", "scope": "step",
            "predicate": {"kind": "visitTypes", "types": ["shop_yellow"]},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route")
        self.assertTrue(all(c["status"] == "unknown"
                            for r in res["conditional"] for c in r["constraints"]))

    def test_min_resource_is_not_fake_verified(self):
        res = plan(base_state(ap=3, resource={"originium": 99}, constraints=[{
            "id": "need-originium", "scope": "layer",
            "predicate": {"kind": "minResource", "resource": "originium", "value": 5},
            "strength": "hard", "status": "verified", "source": "test",
        }]))
        self.assertEqual(res["blocked"], "no-legal-route", "不能拿起始余额假装验证支付")
        self.assertTrue(all(c["status"] == "unknown"
                            for r in res["conditional"] for c in r["constraints"]))


class RecognitionPremiseTest(unittest.TestCase):
    """R5：未确认的识别结果不能当已保证事实。"""

    def test_unconfirmed_ideal_source_gives_no_ap_and_is_conditional(self):
        state = base_state(
            ap=3,
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "i", "x": 0.4, "y": 0.5, "type": "ideal_source",
                 "source": "screenshot", "confirmed": False, "similarity": 0.1},
                {"id": "e", "x": 0.85, "y": 0.5, "type": "dangerous_end"},
            ],
            edges=[["a", "i"], ["i", "e"], ["a", "e"]],
        )
        res = plan(state)
        via_i = [r for r in res["conditional"] if "i" in r["nodes"]]
        self.assertTrue(via_i, "未确认理想源路线应列为条件方案")
        route = via_i[0]
        self.assertTrue(route["premiseUnknown"])
        step = [x for x in route["steps"] if x["nodeId"] == "i"][0]
        self.assertEqual(step["apRefund"], 0, "未确认的理想源不能当已保证 AP 返还")
        self.assertTrue(any("返还未计入" in n for n in route["notes"]))
        for r in res["routes"]:
            self.assertNotIn("i", r["nodes"])
        if res["primary"]:
            self.assertEqual(res["primary"]["routeClass"], "legal")

    def test_unconfirmed_exit_is_conditional(self):
        state = base_state(
            ap=2,
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "x", "x": 0.6, "y": 0.5, "type": "dangerous_end",
                 "source": "screenshot", "confirmed": False, "similarity": 0.55},
            ],
            edges=[["a", "x"]],
            goal={"requireExit": True},
        )
        res = plan(state)
        exit_routes = [r for r in res["conditional"] if "x" in r["nodes"]]
        self.assertTrue(exit_routes, "未确认出口不能算已证实离层")
        self.assertTrue(exit_routes[0]["premiseUnknown"])
        self.assertTrue(any("出口识别未确认" in w for w in res["warnings"]))
        self.assertNotIn("x", [n for r in res["routes"] for n in r["nodes"]])

    def test_reveal_recomputes(self):
        base = base_state(
            ap=2,
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "f", "x": 0.5, "y": 0.5, "type": "unknown", "revealed": False},
            ],
            edges=[["a", "f"]],
            goal={"requireExit": False},
        )
        fogged = plan(base)
        self.assertEqual(fogged["meta"]["fogCount"], 1)

        revealed_state = copy.deepcopy(base)
        revealed_state["nodes"][1].update({"revealed": True, "type": "shop_yellow", "confirmed": True})
        revealed = plan(revealed_state)
        self.assertEqual(revealed["meta"]["fogCount"], 0)
        fog_score = max(r["score"] for r in fogged["routes"])
        clear_score = max(r["score"] for r in revealed["routes"])
        self.assertNotEqual(fog_score, clear_score, "揭示后必须重算")


class RouteOutputTest(unittest.TestCase):
    """附带修复：成本拆分、追猎奖励 +1、结算契约。"""

    def test_cost_split(self):
        res = plan(base_state(ap=3, civilization={"tier": 2, "unlocked": True},
                              nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                                     {"id": "i", "x": 0.4, "y": 0.5, "type": "ideal_source"},
                                     {"id": "e", "x": 0.8, "y": 0.5, "type": "dangerous_end"}],
                              edges=[["a", "i"], ["i", "a"], ["a", "e"]]))
        route = [r for r in res["routes"] if r["refund"] > 0][0]
        self.assertEqual(route["movementCost"], route["netApChange"] + route["refund"])
        self.assertEqual(route["apLeft"], 3 - route["netApChange"])
        self.assertGreaterEqual(route["netApChange"], 0)

    def test_hunt_reward_is_plus_one(self):
        res = plan(base_state(ap=2))
        self.assertEqual(res["hunt"]["rewards"]["normal"]["recruitTickets"], 1)

    def test_planner_step_matches_rules_settlement(self):
        simple = base_state(
            ap=4,
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                   {"id": "b", "x": 0.5, "y": 0.5, "type": "shop_yellow"}],
            edges=[["a", "b"]],
        )
        res = plan(simple)
        route = res["routes"][0]
        step = [s for s in route["steps"] if s["kind"] == "move"][0]
        state = rules.normalize_state(simple, NODES)
        new_state, effect = rules.apply_action(
            state, {"kind": "move", "to": step["nodeId"], "cost": step["cost"]}, NODES, {})
        self.assertEqual(new_state["ap"], step["apAfter"],
                         "Planner._apply 与 rules.apply_action 的 AP 结算必须一致")


class GenericPremiseTest(unittest.TestCase):
    """R5：凡依赖未确认节点类型的收益/约束都要 premise + conditional。"""

    @staticmethod
    def _state(confirmed, revealed=True, unknown_kind=None):
        return base_state(
            ap=1, endingId="ending_free",
            nodes=[
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                {"id": "b", "x": 0.5, "y": 0.5, "type": "combat_elite",
                 "confirmed": confirmed, "revealed": revealed, "unknownKind": unknown_kind,
                 "source": "screenshot", "similarity": 0.1},
            ],
            edges=[["a", "b"]],
            goal={"requireExit": False},
        )

    def test_unconfirmed_normal_combat_is_conditional(self):
        res = plan(self._state(False))
        self.assertIsNone(res["primary"])
        self.assertEqual(res["next"], [])
        self.assertEqual(res["routes"], [])
        self.assertTrue(res["conditional"])
        route = res["conditional"][0]
        self.assertEqual(route["nodes"], ["a", "b"])
        self.assertTrue(route["premiseUnknown"])
        self.assertEqual(route["routeClass"], "conditional")
        self.assertTrue(route["premises"])
        self.assertEqual(route["premises"][0]["node"], "b")

    def test_confirmed_combat_becomes_legal(self):
        res = plan(self._state(True))
        self.assertIsNotNone(res["primary"])
        self.assertEqual(res["primary"]["nodes"], ["a", "b"])
        self.assertEqual(res["primary"]["routeClass"], "legal")
        self.assertFalse(res["primary"]["premiseUnknown"])
        self.assertEqual(res["conditional"], [])

    def test_fog_is_exploration_not_premise(self):
        res = plan(base_state(
            ap=1, endingId="ending_free",
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                   {"id": "f", "x": 0.5, "y": 0.5, "type": "unknown",
                    "revealed": False, "unknownKind": "combat"}],
            edges=[["a", "f"]],
            goal={"requireExit": False},
        ))
        self.assertIsNotNone(res["primary"])
        self.assertEqual(res["primary"]["nodes"], ["a", "f"])
        self.assertEqual(res["primary"]["routeClass"], "legal")
        self.assertFalse(res["primary"]["premiseUnknown"])
        self.assertEqual(res["meta"]["fogCount"], 1)

    def test_constraints_do_not_trust_guessed_type(self):
        for kind, scope in (("visitTypes", "layer"), ("avoidTypes", "step")):
            res = plan(base_state(
                ap=1, endingId="ending_free",
                nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
                       {"id": "b", "x": 0.5, "y": 0.5, "type": "combat_elite",
                        "confirmed": False, "source": "screenshot", "similarity": 0.1}],
                edges=[["a", "b"]],
                goal={"requireExit": False},
                constraints=[{
                    "id": "c-" + kind, "scope": scope,
                    "predicate": {"kind": kind, "types": ["combat_elite"]},
                    "strength": "hard", "status": "verified", "source": "test",
                }],
            ))
            statuses = [c["status"] for r in res["conditional"] + res["routes"]
                        for c in r["constraints"] if c["id"] == "c-" + kind]
            self.assertTrue(statuses)
            self.assertTrue(all(s == "unknown" for s in statuses),
                            f"{kind} 不得把猜测判成 satisfied/violated：{statuses}")
            self.assertIsNone(res["primary"])


class PrerequisiteListTest(unittest.TestCase):
    """可执行推荐的前提清单：只列缺项，不自动确认出口/迷雾/完成态/边格数。"""

    def _codes(self, res):
        return [m["code"] for m in (res.get("prerequisites") or {}).get("missing") or []]

    def test_current_unconfirmed_lists_missing_prerequisite(self):
        res = plan(base_state(currentConfirmed=False))
        self.assertEqual(res["blocked"], "current-unconfirmed")
        codes = self._codes(res)
        self.assertIn("current-unconfirmed", codes)
        self.assertFalse(res["prerequisites"]["ok"])
        self.assertFalse(res["prerequisites"]["executable"])
        self.assertEqual(res["next"], [])
        self.assertIsNone(res["primary"])
        detail = next(m for m in res["prerequisites"]["missing"]
                      if m["code"] == "current-unconfirmed")
        self.assertIn("未确认", detail["detail"])
        self.assertEqual(detail["samples"][0]["node"], "a")

    def test_confirmed_state_has_no_missing_and_next_matches_primary(self):
        res = plan(base_state(ap=4))
        self.assertIsNone(res["blocked"])
        self.assertTrue(res["prerequisites"]["ok"])
        self.assertTrue(res["prerequisites"]["informationComplete"])
        self.assertTrue(res["prerequisites"]["executable"])
        self.assertEqual(res["prerequisites"]["missing"], [])
        # “下一步”必须就是主推荐的首步，不能是另一套排序
        self.assertEqual(res["next"][0]["nodeId"], res["primary"]["steps"][0]["nodeId"])
        self.assertEqual(res["next"][0]["cost"], res["primary"]["steps"][0]["cost"])

    def test_unconfirmed_edge_listed_not_silently_dropped(self):
        st = base_state(edges=[
            {"from": "a", "to": "h", "cells": 1, "observed": True, "source": "screenshot",
             "structureStatus": "needs-review", "cellsStatus": "needs-review",
             "frameId": "f1"},
        ])
        res = plan(st)
        codes = self._codes(res)
        self.assertIn("edges-unconfirmed", codes)
        item = next(m for m in res["prerequisites"]["missing"]
                    if m["code"] == "edges-unconfirmed")
        self.assertEqual(item["count"], 1)
        self.assertEqual(item["samples"][0]["from"], "a")
        self.assertEqual(item["samples"][0]["cellsStatus"], "needs-review")
        self.assertFalse(res["prerequisites"]["executable"])

    def test_unrelated_unconfirmed_nodes_do_not_block_recommendation(self):
        """断开分支反例：无关节点/边未确认时，推荐可执行性不变，列表只算“地图信息未齐”。"""
        base = plan(base_state(ap=4))
        self.assertIsNone(base["blocked"])
        extra_nodes = [
            {"id": "u", "x": 0.9, "y": 0.1, "type": "unknown", "source": "qwen",
             "revealed": False, "confirmed": False, "knowledgeReason": "recognition-uncertain",
             "existsConfirmed": False, "typeStatus": "unknown", "completionStatus": "unknown"},
            {"id": "v", "x": 0.9, "y": 0.9, "type": "unknown", "source": "qwen",
             "revealed": False, "confirmed": False, "knowledgeReason": "recognition-uncertain",
             "existsConfirmed": False, "typeStatus": "unknown", "completionStatus": "unknown"},
        ]
        st = base_state(ap=4, nodes=base_state()["nodes"] + extra_nodes,
                        edges=base_state()["edges"] + [{
                            "from": "u", "to": "v", "cells": 1, "observed": True,
                            "source": "screenshot", "structureStatus": "needs-review",
                            "cellsStatus": "needs-review", "frameId": "f1",
                        }])
        res = plan(st)
        # 推荐本身完全不变：不因无关节点把 executable 降级
        self.assertIsNone(res["blocked"])
        self.assertTrue(res["prerequisites"]["executable"])
        self.assertEqual(res["primary"]["nodes"], base["primary"]["nodes"])
        self.assertEqual(res["primary"]["score"], base["primary"]["score"])
        # 但地图信息确实不完整：ok 只是 informationComplete 的兼容别名
        self.assertFalse(res["prerequisites"]["ok"])
        self.assertFalse(res["prerequisites"]["informationComplete"])
        codes = sorted(m["code"] for m in res["prerequisites"]["missing"])
        self.assertEqual(codes, ["edges-unconfirmed", "nodes-completion-unknown",
                                 "nodes-recognition-uncertain"])
        # 文案必须体现“不阻塞/不参与”，不能被读成当前推荐的必要前提
        details = " ".join(m["detail"] for m in res["prerequisites"]["missing"])
        self.assertTrue("不参与" in details and "条件方案" in details)

    def test_fog_exploration_does_not_require_all_types_known(self):
        node = {"id": "b", "x": 0.5, "y": 0.5, "type": "unknown",
                "source": "qwen", "revealed": False, "confirmed": False,
                "knowledgeReason": "game-fog", "existsConfirmed": True,
                "typeStatus": "unknown", "completionStatus": "not-started"}
        res = plan(base_state(nodes=[
            {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
            node,
        ], edges=[{"from": "a", "to": "b", "cells": 1}],
            goal={"requireExit": False, "exitKind": "any"}))
        # 迷雾不进入缺项清单，也不需要把类型伪造成已确认
        self.assertEqual(self._codes(res), [])
        self.assertTrue(res["prerequisites"]["executable"])
        self.assertEqual(res["primary"]["routeClass"], "exploration")
        self.assertEqual(res["primary"]["rewardBasis"], "estimated")
        self.assertEqual(res["primary"]["steps"][0]["knowledgeReason"], "game-fog")


if __name__ == "__main__":
    unittest.main(verbosity=2)
