"""Walking and AP settlement for paired 曲折密道."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rules


NODES = json.loads((ROOT / "data/nodes.json").read_bytes())


def floor(**changes):
    m = dict(schemaVersion=2, layer=3, current="s", currentConfirmed=True, ap=3,
             nodes=[{"id": "s", "type": "forest_empty"},
                    {"id": "a", "type": "winding_path", "repeatable": False},
                    {"id": "b", "type": "winding_path", "repeatable": False},
                    {"id": "x", "type": "boss_exit"}],
             edges=[["s", "a", 2], ["b", "x", 1]])
    m.update(changes)
    return rules.normalize_state(m, NODES)


class TunnelRulesTest(unittest.TestCase):
    def test_transport_leaves_roads_unchanged_and_charges_only_entry(self):
        state = floor()
        before = copy.deepcopy(state)
        graph = rules.build_graph(state)
        self.assertEqual(graph["tunnels"], {"a": "b", "b": "a"})
        self.assertEqual([e["to"] for e in graph["adj"]["a"]], ["s"])
        move = next(a for a in rules.legal_actions(state, graph, NODES) if a["kind"] == "move")
        self.assertEqual((move["to"], move["teleportTo"], move["cost"]), ("a", "b", 2))
        arrived, effect = rules.apply_action(state, move, NODES)
        self.assertEqual((arrived["current"], arrived["ap"]), ("b", 1))
        self.assertEqual((effect["node"], effect["teleportTo"], effect["apAfter"]), ("a", "b", 1))
        self.assertEqual([n["id"] for n in arrived["nodes"] if n["completed"]], ["a"])
        exit_action = next(a for a in rules.legal_actions(arrived, graph, NODES) if a["kind"] == "exit")
        out, _ = rules.apply_action(arrived, exit_action, NODES)
        self.assertTrue(out["exited"])
        self.assertEqual(out["ap"], 0)
        self.assertFalse(rules.hunt_will_trigger(out, graph, NODES))
        self.assertEqual(state, before)

    def test_directional_shortest_walk_and_reentry(self):
        state = floor()
        for node in state["nodes"][1:3]:
            node.update(source="memory", knowledgeReason="confirmed", typeStatus="confirmed",
                        existsConfirmed=True, completionStatus="unknown", repeatable=False)
        state = rules.normalize_state(state, NODES)
        self.assertTrue(all(n["repeatable"] for n in state["nodes"][1:3]))
        graph = rules.build_graph(state)
        info = rules.reachable_exit(state, graph, NODES)
        self.assertEqual((info["distance"], info["node"]), (3, "x"))
        self.assertEqual(info["path"], ["s", "a", "b", "x"])
        self.assertEqual(info["teleports"], [{"from": "a", "to": "b"}])
        self.assertEqual(rules.exit_distances(graph, NODES), {"s": 3, "a": 2, "b": 1, "x": 0})
        self.assertEqual(rules.walking_distances(graph, ["s"])["x"], 3)
        self.assertNotIn("s", rules.walking_distances(graph, ["x"], blocked={"a"}))
        self.assertNotIn("s", rules.walking_distances(graph, ["x"], blocked={"b"}))
        for current, dist, path in [("a", 2, ["a", "b", "x"]), ("b", 1, ["b", "x"])]:
            info = rules.reachable_exit(dict(state, current=current), graph, NODES)
            self.assertEqual((info["distance"], info["path"]), (dist, path))
        self.assertNotIn("teleports", info)

    def test_cannot_walk_through_entry_without_paying_for_return(self):
        state = floor(edges=[["s", "a"], ["a", "x"]])
        graph = rules.build_graph(state)
        info = rules.reachable_exit(state, graph, NODES)
        self.assertEqual(info["distance"], 3)
        self.assertEqual(info["path"], ["s", "a", "b", "a", "x"])
        self.assertEqual(info["teleports"], [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}])
        state, _ = rules.apply_action(state, dict(kind="move", to="a", cost=1), NODES)
        for expected, ap in (("a", 1), ("b", 0)):
            action = next(a for a in rules.legal_actions(state, graph, NODES) if a["kind"] == "reenter")
            self.assertEqual(action["teleportTo"], expected)
            state, effect = rules.apply_action(state, action, NODES)
            self.assertEqual((state["current"], state["ap"], effect["apAfter"]), (expected, ap, ap))
        self.assertTrue(rules.hunt_will_trigger(state, graph, NODES))
        self.assertFalse(any(a["kind"] == "reenter" for a in rules.legal_actions(state, graph, NODES)))

    def test_unpaired_or_unconfirmed_is_not_a_bridge(self):
        for fault in (dict(type="forest_empty"), dict(confirmed=False), dict(revealed=False),
                      dict(existsConfirmed=False), dict(typeStatus="reviewed"),
                      dict(knowledgeReason="game-fog"), dict(pendingResolution=True), None):
            with self.subTest(fault=fault):
                state = floor()
                if fault is None:
                    state["nodes"].append(dict(state["nodes"][1], id="third"))
                else:
                    state["nodes"][2].update(fault)
                graph = rules.build_graph(state)
                self.assertEqual(graph["tunnels"], {})
                self.assertIn("a", graph["unpairedTunnels"])
                self.assertIn("曲折密道", graph["tunnelWarning"])
                self.assertTrue(rules.reachable_exit(state, graph, NODES)["unreachable"])
                self.assertFalse(any(a.get("to") == "a" for a in rules.legal_actions(state, graph, NODES)))
                action = dict(kind="move", to="a", cost=2, teleportTo="b")
                with self.assertRaises(rules.RulesError):
                    rules.apply_action(state, action, NODES)

    def test_unpaired_entry_cannot_be_used_for_transit_but_can_be_departed(self):
        m = floor(edges=[["s", "a"], ["a", "x"]])
        m["nodes"].pop(2)
        graph = rules.build_graph(m)
        self.assertTrue(rules.reachable_exit(m, graph, NODES)["unreachable"])
        m["current"] = "a"
        self.assertEqual(rules.reachable_exit(m, graph, NODES)["path"], ["a", "x"])
        self.assertNotIn("reenter", [a["kind"] for a in rules.legal_actions(m, graph, NODES)])

    def test_tunnel_transition_uses_graph_not_caller_supplied_destination(self):
        m = floor()
        action = dict(kind="move", to="a", cost=2, teleportTo="x")
        arrived, effect = rules.apply_action(m, action, NODES)
        self.assertEqual((arrived["current"], effect["teleportTo"]), ("b", "b"))
        for invalid in (dict(action, cost=1), dict(action, to="b")):
            with self.assertRaises(rules.RulesError):
                rules.apply_action(m, invalid, NODES)

    def test_blocked_and_unaffordable_entry(self):
        state = floor(ap=1)
        graph = rules.build_graph(state)
        self.assertEqual([a["kind"] for a in rules.legal_actions(state, graph, NODES)], ["stop"])
        for action in (dict(kind="move", to="a", cost=2), dict(kind="reenter", node="a", cost=1)):
            with self.assertRaises(rules.RulesError):
                rules.apply_action(state, action, NODES)
        state = floor(edges=[["s", "a", 1, False], ["b", "x"]])
        self.assertTrue(rules.reachable_exit(state, rules.build_graph(state), NODES)["unreachable"])


if __name__ == "__main__":
    unittest.main()
