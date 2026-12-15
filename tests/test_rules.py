"""规则语义层测试：state 迁移、合法动作、结算顺序、追猎判定、文明开化事件。"""

from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import rules  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, "data", name), "r", encoding="utf-8") as fh:
        return json.load(fh)


NODES = load("nodes.json")
SQUADS = load("squads.json")


def base_state(**over):
    state = {
        "schemaVersion": 2,
        "layer": 2,
        "ap": 3,
        "difficulty": 16,
        "riskMode": "aggressive",
        "current": "a",
        "currentConfirmed": True,
        "squadId": "civilization",
        "endingId": "ending_1",
        "nodes": [
            {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner"},
            {"id": "b", "x": 0.5, "y": 0.5, "type": "shop_yellow"},
            {"id": "i", "x": 0.5, "y": 0.8, "type": "ideal_source"},
            {"id": "x", "x": 0.9, "y": 0.5, "type": "dangerous_end"},
        ],
        "edges": [
            {"from": "a", "to": "b", "cells": 1},
            {"from": "a", "to": "i", "cells": 1},
            {"from": "b", "to": "x", "cells": 2},
        ],
    }
    state.update(over)
    return state


class NormalizeTest(unittest.TestCase):
    def test_migrates_flat_legacy_map(self):
        warnings = []
        state = rules.legacy_map_to_state(
            {
                "layer": 2, "ap": 4, "current": "n1",
                "nodes": [{"id": "n1", "type": "safe_corner"}, {"id": "n2", "type": "unknown"}],
                "edges": [["n1", "n2"]],
            },
            NODES, warnings,
        )
        self.assertEqual(state["schemaVersion"], 2)
        self.assertEqual(state["edges"][0]["cells"], 1)
        self.assertEqual(state["nodes"][1]["revealed"], False)
        self.assertTrue(warnings)

    def test_explicit_false_confirmed_is_not_upgraded_by_type(self):
        warnings = []
        state = rules.normalize_state({
            "schemaVersion": 2, "layer": 2, "ap": 3, "current": "a",
            "currentConfirmed": True,
            "nodes": [{"id": "a", "x": 0.1, "y": 0.5, "type": "destiny_point",
                       "source": "screenshot", "confirmed": False,
                       "typeStatus": "confirmed", "knowledgeReason": "confirmed"}],
            "edges": [],
        }, NODES, warnings)
        node = state["nodes"][0]
        self.assertFalse(node["confirmed"])
        self.assertNotEqual(node["typeStatus"], "confirmed")
        self.assertNotEqual(node["knowledgeReason"], "confirmed")

    def test_difficulty_codes(self):
        self.assertEqual(rules.difficulty_code(0), 0)
        self.assertEqual(rules.difficulty_code(16), 16)
        self.assertEqual(rules.difficulty_code(12), 12)
        self.assertEqual(rules.difficulty_code("n12"), 12)
        self.assertEqual(rules.difficulty_code("n16"), 16)
        self.assertEqual(rules.difficulty_code("normal"), 0)
        self.assertEqual(rules.difficulty_code(None), 0)

    def test_defaults(self):
        state = rules.normalize_state(base_state(difficulty=16, riskMode="aggressive"))
        self.assertEqual(state["riskMode"], "aggressive")
        self.assertEqual(state["civilization"]["tier"], "unknown")
        self.assertEqual(state["resource"]["huntCount"], 0)

    def test_edge_cells_and_observed(self):
        state = rules.normalize_state(base_state(
            edges=[{"from": "a", "to": "x", "cells": 5}, ["a", "b", 2, False]]
        ))
        by_pair = {(e["from"], e["to"]): e for e in state["edges"]}
        self.assertEqual(by_pair[("a", "x")]["cells"], 5)
        self.assertFalse(by_pair[("a", "b")]["observed"])

    def test_constraints_normalized(self):
        state = rules.normalize_state(base_state(constraints=[
            {"id": "c1", "scope": "run", "predicate": {"kind": "unknown"}, "strength": "hard", "status": "pending", "source": "test"}
        ]))
        self.assertEqual(len(state["constraints"]), 1)
        self.assertEqual(state["constraints"][0]["strength"], "hard")


class RoundTripTest(unittest.TestCase):
    """R2：明确支持的字段必须完整往返；未支持字段要明说。"""

    def test_supported_fields_roundtrip(self):
        raw = base_state(
            constraints=[{"id": "c1", "scope": "run", "predicate": {"kind": "progress", "key": "k", "value": 2},
                          "strength": "hard", "status": "verified", "source": "test"}],
            endingProgress={"k": 2},
            exited=True,
            resource={"originium": 3, "hope": 4, "life": 5, "huntCount": 1,
                      "collectibles": 6, "goods": [{"name": "羽毛", "uses": 2}]},
            nextLayerApDelta=-1,
            observation={"frameId": "f1", "original": {"width": 2560, "height": 1440}},
        )
        once = rules.normalize_state(raw, NODES)
        twice = rules.normalize_state(once, NODES)
        for state in (once, twice):
            self.assertEqual(state["constraints"][0]["id"], "c1")
            self.assertEqual(state["endingProgress"], {"k": 2})
            self.assertTrue(state["exited"])
            self.assertEqual(state["resource"]["collectibles"], 6)
            self.assertEqual(state["nextLayerApDelta"], -1)
            self.assertEqual(state["observation"]["frameId"], "f1")

    def test_unsupported_field_is_reported(self):
        warnings = []
        rules.normalize_state(base_state(warpDrive=1), NODES, warnings)
        self.assertTrue(any("未支持字段" in w and "warpDrive" in w for w in warnings))


class ActionTest(unittest.TestCase):
    def test_ap_budget(self):
        state = rules.normalize_state(base_state(ap=1))
        graph = rules.build_graph(state)
        actions = rules.legal_actions(state, graph, NODES)
        tos = {a.get("to") for a in actions if a["kind"] in ("move", "exit")}
        self.assertEqual(tos, {"b", "i"})  # b→x 需要 2 AP，不可达

    def test_reenter_only_repeatable(self):
        state = rules.normalize_state(base_state(
            ap=2,
            nodes=[{"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner", "repeatable": True},
                   {"id": "b", "x": 0.5, "y": 0.5, "type": "shop_yellow"}],
            edges=[["a", "b"]],
        ))
        graph = rules.build_graph(state)
        kinds = [a["kind"] for a in rules.legal_actions(state, graph, NODES)]
        self.assertIn("reenter", kinds)

    def test_exit_action_kind(self):
        state = rules.normalize_state(base_state(
            current="b", ap=2,
            edges=[{"from": "b", "to": "x", "cells": 2}],
        ))
        graph = rules.build_graph(state)
        actions = rules.legal_actions(state, graph, NODES)
        exit_actions = [a for a in actions if a.get("to") == "x"]
        self.assertEqual(exit_actions[0]["kind"], "exit")

    def test_no_actions_after_exit(self):
        state = rules.normalize_state(base_state(current="b", ap=2, exited=True))
        graph = rules.build_graph(state)
        self.assertEqual(rules.legal_actions(state, graph, NODES), [])



class ExitConfirmationTest(unittest.TestCase):
    def _state(self, confirmed):
        return {
            "schemaVersion": 2, "layer": 2, "ap": 3, "current": "a",
            "currentConfirmed": True,
            "nodes": [
                {"id": "a", "x": 0.1, "y": 0.5, "type": "safe_corner",
                 "confirmed": True, "revealed": True},
                {"id": "b", "x": 0.5, "y": 0.5, "type": "dangerous_end",
                 "revealed": True, "confirmed": confirmed,
                 "typeStatus": "confirmed" if confirmed else "reviewed"},
            ],
            "edges": [{"from": "a", "to": "b", "cells": 1, "observed": True,
                       "structureStatus": "user-confirmed", "cellsStatus": "confirmed"}],
        }

    def test_reviewed_exit_is_move_not_exit(self):
        state = self._state(False)
        graph = rules.build_graph(state)
        actions = rules.legal_actions(state, graph, NODES)
        self.assertFalse(any(a["kind"] == "exit" for a in actions))
        self.assertTrue(any(a["kind"] == "move" and a.get("to") == "b" for a in actions))
        self.assertEqual(rules.exit_nodes(graph, NODES), [])
        self.assertEqual(rules.exit_unconfirmed_nodes(graph, NODES), ["b"])

    def test_manual_exit_action_on_reviewed_exit_is_rejected(self):
        state = self._state(False)
        with self.assertRaises(rules.RulesError):
            rules.apply_action(state, {"kind": "exit", "to": "b", "cost": 1}, NODES)
        self.assertFalse(state.get("exited", False))

    def test_confirmed_exit_is_exit_and_sets_exited(self):
        state = self._state(True)
        graph = rules.build_graph(state)
        actions = rules.legal_actions(state, graph, NODES)
        self.assertTrue(any(a["kind"] == "exit" and a.get("to") == "b" for a in actions))
        self.assertEqual(rules.exit_nodes(graph, NODES), ["b"])
        new_state, effect = rules.apply_action(state, {"kind": "exit", "to": "b", "cost": 1}, NODES)
        self.assertTrue(new_state["exited"])
        self.assertTrue(effect["exited"])


class SettlementTest(unittest.TestCase):
    def test_exit_with_last_ap_does_not_hunt(self):
        state = rules.normalize_state(base_state(current="b", ap=2))
        graph = rules.build_graph(state)
        act = {"kind": "exit", "to": "x", "cost": 2}
        new_state, effect = rules.apply_action(state, act, NODES, {"idealSourceApRefund": 0})
        self.assertTrue(new_state["exited"])
        self.assertEqual(new_state["ap"], 0)
        self.assertFalse(rules.hunt_will_trigger(new_state, graph, NODES))

    def test_ap_zero_without_exit_triggers_hunt(self):
        state = rules.normalize_state(base_state(current="a", ap=1))
        graph = rules.build_graph(state)
        new_state, _ = rules.apply_action(state, {"kind": "move", "to": "b", "cost": 1}, NODES, {})
        self.assertEqual(new_state["ap"], 0)
        self.assertTrue(rules.hunt_will_trigger(new_state, graph, NODES))

    def test_ideal_source_refund_before_hunt(self):
        state = rules.normalize_state(base_state(current="a", ap=1))
        graph = rules.build_graph(state)
        new_state, effect = rules.apply_action(
            state, {"kind": "move", "to": "i", "cost": 1}, NODES,
            {"idealSourceApRefund": 2, "idealSourceCollectibles": 1},
        )
        self.assertEqual(effect["apRefund"], 2)
        self.assertEqual(new_state["ap"], 2)
        self.assertFalse(rules.hunt_will_trigger(new_state, graph, NODES))
        self.assertEqual(effect["events"][0]["type"], "idealSourceDestroyed")

    def test_refund_only_once(self):
        state = rules.normalize_state(base_state(current="a", ap=3))
        effects = {"idealSourceApRefund": 2, "idealSourceCollectibles": 1}
        s1, e1 = rules.apply_action(state, {"kind": "move", "to": "i", "cost": 1}, NODES, effects)
        self.assertEqual(e1["apRefund"], 2)
        s2, e2 = rules.apply_action(s1, {"kind": "move", "to": "a", "cost": 1}, NODES, effects)
        s3, e3 = rules.apply_action(s2, {"kind": "move", "to": "i", "cost": 1}, NODES, effects)
        self.assertEqual(e3["apRefund"], 0)
        self.assertEqual(e3["events"], [])
        self.assertIn("i", [n["id"] for n in s3["nodes"] if n["completed"]])

    def test_squad_effects_tiers(self):
        """AP 固定 +2；①/② 只改收藏品数量（1 / 2 / 4）。"""
        civ = [s for s in SQUADS if s["id"] == "civilization"][0]
        for tier, collectibles in (("unknown", 1), (1, 2), (2, 4)):
            effects = rules.squad_effects(civ, {"tier": tier})
            self.assertEqual(effects["idealSourceApRefund"], 2, f"tier={tier} AP 必须固定 2")
            self.assertEqual(effects["idealSourceCollectibles"], collectibles, f"tier={tier} 收藏品")

    def test_hunt_not_at_exit_node(self):
        state = rules.normalize_state(base_state(current="x", ap=0))
        graph = rules.build_graph(state)
        self.assertTrue(rules.is_at_exit(state, graph, NODES))
        self.assertFalse(rules.hunt_will_trigger(state, graph, NODES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
