"""C1 II:2.8 收尾：独立 agent-reviewed fixture、边审核和用户确认前后回归。"""

from __future__ import annotations

import copy
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import planner  # noqa: E402
import rules  # noqa: E402

FIXTURE = os.path.join(ROOT, "docs", "fixtures", "c1-ii28-agent-reviewed.json")


def load_json(name):
    with open(os.path.join(ROOT, "data", name), encoding="utf-8-sig") as fh:
        return json.load(fh)


def run_plan(state):
    return planner.plan_state(
        state,
        nodes_data=load_json("nodes.json"),
        squads_data=load_json("squads.json"),
        relics_data=load_json("relics.json"),
        endings_data=load_json("endings.json"),
        valuations=load_json("valuations.json"),
        rulebook=load_json("rulebook.json"),
        top_k=5,
        next_k=3,
    )


class II28CalibrationTest(unittest.TestCase):
    def setUp(self):
        with open(FIXTURE, encoding="utf-8") as fh:
            self.fixture = json.load(fh)
        self.state = self.fixture["state"]

    def test_fixture_preserves_ap_current_and_unknown_completion(self):
        self.assertEqual(self.state["ap"], 5)
        self.assertEqual(self.state["current"], "t15")
        self.assertEqual(self.state["currentConfirmed"], True)
        self.assertEqual(len(self.state["nodes"]), 17)
        self.assertEqual(len(self.state["edges"]), 18)
        self.assertEqual(self.state["pendingNodes"], [])
        # 不自动补全完成态；当前点只有它自己 completed。
        current = next(n for n in self.state["nodes"] if n["id"] == "t15")
        self.assertTrue(current["completed"])
        self.assertEqual(current["completionStatus"], "completed")
        for node in self.state["nodes"]:
            if node["id"] != "t15":
                self.assertNotEqual(node.get("completionStatus"), "completed")
        by_id = {n["id"]: n for n in self.state["nodes"]}
        self.assertEqual(by_id["t12"]["type"], "combat_normal")
        self.assertEqual(by_id["t2"]["type"], "dangerous_end")
        self.assertEqual(by_id["t6"]["type"], "dangerous_end")
        self.assertEqual(by_id["t7"]["type"], "safe_corner")
        self.assertEqual(by_id["t14"]["type"], "combat_normal")
        self.assertEqual(by_id["t16"]["type"], "combat_normal")
        self.assertFalse(by_id["t12"]["confirmed"])
        self.assertEqual(by_id["t12"]["typeStatus"], "reviewed")
        self.assertFalse(by_id["t2"]["confirmed"])
        self.assertFalse(by_id["t6"]["confirmed"])
        self.assertEqual(by_id["t7"]["typeStatus"], "reviewed")
        self.assertEqual(by_id["t10"]["knowledgeReason"], "game-fog")
        self.assertEqual(by_id["t11"]["knowledgeReason"], "game-fog")
        self.assertEqual(by_id["t10"]["type"], "unknown")
        self.assertEqual(by_id["t3"]["completionStatus"], "unknown")
        self.assertEqual(by_id["t13"]["completionStatus"], "unknown")
        self.assertEqual(by_id["t17"]["completionStatus"], "unknown")
        self.assertEqual(self.fixture["nodeReview"][9]["pixel"], [960, 745])
        self.assertEqual(self.fixture["nodeReview"][11]["fixtureType"], "combat_normal")
        normalized = rules.normalize_state(self.state, load_json("nodes.json"))
        n12 = next(n for n in normalized["nodes"] if n["id"] == "t12")
        self.assertFalse(n12["confirmed"])
        self.assertEqual(n12["typeStatus"], "reviewed")
        self.assertEqual(n12["knowledgeReason"], "recognition-uncertain")
        self.assertIn("detectorState", self.fixture)
        self.assertIn("reviewedAnnotations", self.fixture)
        self.assertTrue(all(not n["confirmed"] for n in self.fixture["reviewedAnnotations"]["nodes"]))

    def test_edge_review_has_18_reviewed_and_no_user_confirmation(self):
        review = self.fixture["edgeReview"]
        self.assertEqual(len(review), 18)
        self.assertEqual(len({(e["from"], e["to"]) for e in review}), 18)
        supported = [e for e in review if e["source"].startswith("template")]
        self.assertEqual(len(supported), 5)
        self.assertEqual({tuple(sorted((e["from"], e["to"]))) for e in supported},
                         {("t4", "t5"), ("t7", "t8"), ("t11", "t12"),
                          ("t13", "t16"), ("t14", "t15")})
        for edge in review:
            self.assertTrue(edge["visible"])
            self.assertFalse(edge["crossCell"])
            self.assertEqual(edge["cells"], 1)
            self.assertIn("dx=", edge["cellsBasis"])
            self.assertIn("dy=", edge["cellsBasis"])
            self.assertFalse(edge["userConfirmed"])
            self.assertEqual(edge["status"], "agent-reviewed")
        self.assertGreater(len({e["cellsBasis"] for e in review}), 1)
        for edge in self.state["edges"]:
            self.assertEqual(edge["structureStatus"], "agent-reviewed")
            self.assertEqual(edge["cellsStatus"], "agent-reviewed")
            self.assertEqual(edge["confirmationSource"], "agent-visual-review")

    def test_excluded_conflicts_are_not_walkable_edges(self):
        excluded = self.fixture["excludedEdges"]
        self.assertEqual(len(excluded), 2)
        pairs = {tuple(sorted((e["from"], e["to"]))) for e in excluded}
        self.assertEqual(pairs, {("m-810-440", "m-960-440"),
                                 ("m-650-290", "m-650-440")})
        state_pairs = {tuple(sorted((e["from"], e["to"]))) for e in self.state["edges"]}
        for pair in pairs:
            self.assertNotIn(pair, state_pairs)
        # 统一到 t-ID 后，两条冲突的模板端点也绝不能作为可走边。
        self.assertNotIn(("t5", "t8"), state_pairs)
        self.assertNotIn(("t1", "t2"), state_pairs)
        for edge in excluded:
            self.assertFalse(edge["visible"])
            self.assertFalse(edge["userConfirmed"])
            self.assertEqual(edge["status"], "excluded-conflict")

    def test_before_user_confirmation_no_legal_route(self):
        plan = run_plan(self.state)
        self.assertEqual(plan["blocked"], "no-legal-route")
        self.assertIsNone(plan["primary"])
        self.assertEqual(plan["meta"]["routeCounts"],
                         {"legal": 0, "exploration": 0, "conditional": 0, "infeasible": 0})

    def test_after_user_confirmation_control_path_is_conditional(self):
        state = copy.deepcopy(self.state)
        control = {tuple(sorted((a, b))) for a, b in self.fixture["controlPath"]["edges"]}
        for edge in state["edges"]:
            if tuple(sorted((edge["from"], edge["to"]))) in control:
                edge["structureStatus"] = "user-confirmed"
                edge["cellsStatus"] = "confirmed"
                edge["confirmationSource"] = "user"
        plan = run_plan(state)
        self.assertIsNone(plan["primary"])
        self.assertEqual(plan["meta"]["routeCounts"]["legal"], 0)
        path = self.fixture["controlPath"]["nodes"]
        route = next((r for r in plan["conditional"] if r.get("nodes") == path), None)
        self.assertIsNotNone(route, "control path should appear as conditional")
        self.assertEqual(route["routeClass"], "conditional")
        self.assertEqual(route["endKind"], "hunt")  # t6 未确认：不是已离层
        self.assertFalse(route["exited"])
        self.assertTrue(route["huntWillTrigger"])
        self.assertIn("unconfirmedExit", [p["type"] for p in route["premises"]])
        self.assertEqual(sum(s["cost"] for s in route["steps"]), 5)
        self.assertEqual(self.fixture["controlPath"]["apAfter"], 0)
        self.assertTrue(self.fixture["controlPath"]["huntConditional"])
        self.assertEqual(self.fixture["controlPath"]["endKindIfUnconfirmedT6"], "hunt")
        self.assertEqual(self.fixture["controlPath"]["endKindIfUserConfirmsT6Exit"], "exit")
        # 实际逐步结算，不直接改 ap/current。
        stepped = state
        for a, b in self.fixture["controlPath"]["edges"]:
            stepped, effect = rules.apply_action(
                stepped, {"kind": "move", "to": b, "cost": 1}, load_json("nodes.json"))
            self.assertEqual(effect["apAfter"], stepped["ap"])
        self.assertEqual(stepped["ap"], 0)
        self.assertEqual(stepped["current"], "t6")
        # t6 只是 reviewed，不是用户确认；AP0 仍按 hunt 条件推演。
        self.assertTrue(rules.hunt_will_trigger(stepped, rules.build_graph(stepped),
                                                load_json("nodes.json")))
        self.assertFalse(rules.is_at_exit(stepped, rules.build_graph(stepped),
                                          load_json("nodes.json")))
        # 仅在副本中把 t6 用户确认/锁定后，才是安全离层且不追猎。
        confirmed_state = copy.deepcopy(state)
        for node in confirmed_state["nodes"]:
            if node["id"] == "t6":
                node["confirmed"] = True
                node["locked"] = True
                node["typeStatus"] = "confirmed"
                node["knowledgeReason"] = "confirmed"
        confirmed_plan = run_plan(confirmed_state)
        confirmed_route = next(r for r in confirmed_plan["conditional"]
                               if r.get("nodes") == path)
        self.assertEqual(confirmed_route["endKind"], "exit")
        self.assertTrue(confirmed_route["exited"])
        self.assertFalse(confirmed_route["huntWillTrigger"])
        confirmed = copy.deepcopy(stepped)
        for node in confirmed["nodes"]:
            if node["id"] == "t6":
                node["confirmed"] = True
                node["locked"] = True
                node["typeStatus"] = "confirmed"
                node["knowledgeReason"] = "confirmed"
        self.assertTrue(rules.is_at_exit(confirmed, rules.build_graph(confirmed),
                                         load_json("nodes.json")))
        self.assertFalse(rules.hunt_will_trigger(confirmed, rules.build_graph(confirmed),
                                                 load_json("nodes.json")))

    def test_registration_reports_mean_and_max_residual(self):
        reg = self.fixture["registration"]
        self.assertEqual(reg["transform"]["unit"], "px/grid")
        self.assertAlmostEqual(reg["residualMeanPx"], 10.871)
        self.assertGreater(reg["residualMaxPx"], reg["residualMeanPx"])
        self.assertLess(reg["currentResidualPx"], reg["currentThresholdPx"])
        self.assertEqual(reg["currentClass"], "start")


if __name__ == "__main__":
    unittest.main()
