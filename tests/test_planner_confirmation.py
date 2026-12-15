"""反例：存在确认 ≠ 收益依据确认；显式未确认字段保持 conditional；迷雾仍 exploration。"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import planner  # noqa: E402
import server  # noqa: E402

DATA = server.load_data()


def plan(state):
    return planner.plan_state(state, nodes_data=DATA["nodes"], squads_data=DATA["squads"],
                              relics_data=DATA["relics"], endings_data=DATA["endings"],
                              valuations=DATA["valuations"], rulebook=DATA["rulebook"])


def base_state(nodes, edges, current="q1"):
    return {
        "schemaVersion": 2, "layer": 1, "ap": 6, "difficulty": 1, "riskMode": "aggressive",
        "current": current, "currentConfirmed": True,
        "civilization": {"tier": "unknown", "unlocked": True},
        "squadId": "civilization", "relicIds": [],
        "nodes": nodes, "edges": edges,
    }


def node(nid, **kw):
    base = {"id": nid, "x": 0.2, "y": 0.5, "type": "combat_normal", "revealed": True,
            "existsConfirmed": True, "confirmed": False, "typeStatus": "reviewed",
            "completionStatus": "unknown"}
    base.update(kw)
    return base


def edge(a, b):
    return {"from": a, "to": b, "cells": 1, "observed": True,
            "structureStatus": "confirmed", "cellsStatus": "confirmed"}


class ConfirmationSemanticsTest(unittest.TestCase):
    def test_exists_only_stays_conditional(self):
        # 只确认存在：typeStatus=reviewed / completion=unknown 仍是条件方案
        st = base_state(
            [node("q1", type="safe_corner", typeStatus="confirmed", completionStatus="not-started",
                  existsConfirmed=True, knowledgeReason="confirmed"),
             node("q2", existsConfirmed=True)],
            [edge("q1", "q2")])
        res = plan(st)
        self.assertEqual(res.get("blocked"), "no-legal-route")
        self.assertFalse(res.get("routes"))
        self.assertEqual((res.get("meta") or {}).get("routeCounts", {}).get("legal", 0), 0)

    def test_exists_only_does_not_establish_exit_or_ideal(self):
        # 危险出口/理想源：仅确认存在，不得当作已确认出口/已确认理想源
        st = base_state(
            [node("q1", type="safe_corner", typeStatus="confirmed", completionStatus="not-started",
                  existsConfirmed=True, knowledgeReason="confirmed"),
             node("q2", type="dangerous_end", typeStatus="reviewed", existsConfirmed=True,
                  idealSource=True)],
            [edge("q1", "q2")])
        res = plan(st)
        meta = res.get("meta") or {}
        self.assertFalse((meta.get("exit") or {}).get("known"), "存在确认不应把出口变成已知")
        exit_info = (meta.get("exit") or {})
        self.assertFalse(exit_info.get("verified"), "存在确认不应 verified 出口")
        self.assertEqual((meta.get("routeCounts") or {}).get("legal", 0), 0)

    def test_game_fog_exists_confirm_stays_exploration(self):
        # 真游戏迷雾：存在确认后仍是 exploration，不是 conditional/legal 收益依据
        st = base_state(
            [node("q1", type="safe_corner", typeStatus="confirmed", completionStatus="not-started",
                  existsConfirmed=True, knowledgeReason="confirmed"),
             node("q2", type="unknown", typeStatus="unknown", existsConfirmed=True,
                  knowledgeReason="game-fog", unknownKind="combat")],
            [edge("q1", "q2")])
        res = plan(st)
        counts = ((res.get("meta") or {}).get("routeCounts") or {})
        self.assertGreaterEqual(counts.get("exploration", 0), 1, "迷雾点应进入探索候选")
        self.assertEqual(counts.get("legal", 0), 0)

    def test_null_knowledge_does_not_bypass_unconfirmed_existence(self):
        # knowledgeReason=null + existsConfirmed=false：不能借 null 知识标记绕过存在准入
        st = base_state(
            [node("q1", type="safe_corner", typeStatus="confirmed", completionStatus="not-started",
                  existsConfirmed=True, knowledgeReason="confirmed"),
             node("q2", existsConfirmed=False, knowledgeReason=None,
                  typeStatus="confirmed", completionStatus="not-started")],
            [edge("q1", "q2")])
        res = plan(st)
        self.assertEqual(res.get("blocked"), "no-legal-route")
        self.assertFalse(res.get("routes"))
        self.assertEqual((res.get("meta") or {}).get("routeCounts", {}).get("legal", 0), 0)

    def test_normalized_legacy_node_keeps_legacy_marker(self):
        # 归一化会补齐四个确认键；旧节点必须靠 confirmationExplicit=False 保持 legacy 语义
        import rules
        legacy = rules._normalize_node(
            {"id": "a", "type": "combat_normal", "source": "screenshot",
             "confirmed": False, "revealed": True, "x": 0.5, "y": 0.5}, None)
        self.assertFalse(legacy["confirmationExplicit"])
        explicit = rules._normalize_node(
            {"id": "b", "type": "combat_normal", "existsConfirmed": True}, None)
        self.assertTrue(explicit["confirmationExplicit"])

    def test_roundtrip_legacy_stays_conditional(self):
        # 二次归一化（含 JSON 重载）不能把旧节点的 false 标记抬成 true
        import rules
        from tests.test_planner import GenericPremiseTest
        raw = GenericPremiseTest._state(False)
        res_raw = plan(raw)
        self.assertIsNone(res_raw.get("primary"))
        self.assertEqual(res_raw.get("blocked"), "no-legal-route")

        once = rules.normalize_state(raw, DATA["nodes"])
        self.assertFalse(once["nodes"][1]["confirmationExplicit"])
        res_once = plan(once)
        self.assertIsNone(res_once.get("primary"))
        self.assertEqual(res_once.get("blocked"), "no-legal-route")

        reloaded = json.loads(json.dumps(once, ensure_ascii=False))
        res_reload = plan(reloaded)
        self.assertIsNone(res_reload.get("primary"))
        self.assertEqual(res_reload.get("blocked"), "no-legal-route")

    def test_legacy_false_marker_does_not_override_later_confirmations(self):
        # 旧 false 标记不能覆盖后来人工设置的类型/完成态/存在确认
        import rules
        from tests.test_planner import GenericPremiseTest
        once = rules.normalize_state(GenericPremiseTest._state(False), DATA["nodes"])
        edited = json.loads(json.dumps(once, ensure_ascii=False))
        for n in edited["nodes"]:
            if n["id"] == "b":
                n.update({"existsConfirmed": True, "typeStatus": "confirmed",
                          "completionStatus": "not-started", "confirmed": True})
        self.assertFalse(edited["nodes"][1]["confirmationExplicit"])
        res = plan(edited)
        self.assertIsNotNone(res.get("primary"))
        self.assertEqual((res.get("primary") or {}).get("nodes"), ["a", "b"])

    def test_type_and_completion_confirmed_gives_consistent_next(self):
        st = base_state(
            [node("q1", type="safe_corner", typeStatus="confirmed", completionStatus="not-started",
                  existsConfirmed=True, knowledgeReason="confirmed"),
             node("q2", existsConfirmed=True, typeStatus="confirmed",
                  completionStatus="not-started", confirmed=True, knowledgeReason="confirmed")],
            [edge("q1", "q2")])
        res = plan(st)
        nxt = res.get("next") or []
        prim = res.get("primary") or {}
        self.assertTrue(nxt, "类型与完成态都确认后应给出 next")
        self.assertEqual(nxt[0].get("routeClass"), "legal")
        self.assertEqual(prim.get("nodes"), ["q1", nxt[0].get("nodeId")])
        self.assertEqual(prim.get("nodes", [None, None])[1], nxt[0].get("nodeId"))


if __name__ == "__main__":
    unittest.main()
