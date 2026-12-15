"""R3 回归：preserve 旧 id 与自动节点 id 冲突时，必须先做统一 ID 分配。

直接驱动生产代码 `web/merge.js`（Node runner），不复制算法。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "tests", "r3_merge_runner.cjs")
NODE = shutil.which("node")


def run_merge(payload):
    proc = subprocess.run(
        [NODE, RUNNER],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
    )
    if proc.returncode != 0:
        raise AssertionError("merge runner failed: " + (proc.stderr or ""))
    return json.loads(proc.stdout)


def old_node(nid, x, **kw):
    base = {"id": nid, "x": x, "y": 0.5, "type": "shop_yellow", "confirmed": True,
            "source": "manual", "locked": False, "completed": False}
    base.update(kw)
    return base


def raw_node(nid, x, ntype, conf=0.1):
    return {"id": nid, "x": x, "y": 0.5, "type": ntype, "confirmed": False,
            "source": "screenshot", "similarity": conf}


@unittest.skipUnless(NODE, "需要 node 运行生产 merge.js")
class MergeIdTest(unittest.TestCase):
    def test_preserve_keeps_full_old_edge_metadata(self):
        result = run_merge({
            "oldNodes": [old_node("a", 0.1), old_node("b", 0.3)],
            "oldEdges": [{
                "from": "a", "to": "b", "cells": 2, "observed": False,
                "source": "template", "structureStatus": "user-confirmed",
                "cellsStatus": "inferred", "frameId": "f1",
                "templateId": "II:2.8", "templateVersion": "v1",
            }],
            "rawNodes": [raw_node("a", 0.1, "unknown"), raw_node("b", 0.3, "unknown")],
            "rawEdges": [], "preserve": True, "currentNewId": "a",
        })
        edge = result["edges"][0]
        self.assertEqual(edge["source"], "template")
        self.assertEqual(edge["structureStatus"], "user-confirmed")
        self.assertEqual(edge["cellsStatus"], "inferred")
        self.assertEqual(edge["frameId"], "f1")
        self.assertEqual(edge["templateId"], "II:2.8")
        self.assertEqual(edge["templateVersion"], "v1")
        self.assertFalse(edge["observed"])

    def test_inferred_node_fields_survive_merge(self):
        result = run_merge({
            "oldNodes": [], "oldEdges": [],
            "rawNodes": [dict(raw_node("g1", 0.5, "unknown"), inferred=True,
                              smallCircleGrid=True, status="needs-review", revealed=False)],
            "rawEdges": [], "preserve": False, "currentNewId": "g1",
        })
        node = result["nodes"][0]
        self.assertTrue(node["inferred"])
        self.assertTrue(node["smallCircleGrid"])
        self.assertEqual(node["status"], "needs-review")
        self.assertFalse(node["revealed"])


    def test_template_new_knowledge_fields_survive_merge(self):
        result = run_merge({
            "oldNodes": [], "oldEdges": [],
            "rawNodes": [dict(raw_node("t1", 0.5, "unknown"),
                              source="template", inferred=True,
                              status="template-inferred",
                              knowledgeReason="template-inferred",
                              existsConfirmed=False, typeStatus="unknown",
                              completionStatus="unknown", templateId="II:2.4")],
            "rawEdges": [], "preserve": False, "currentNewId": None,
        })
        node = result["nodes"][0]
        self.assertTrue(node["inferred"])
        self.assertEqual(node["status"], "template-inferred")
        self.assertEqual(node["knowledgeReason"], "template-inferred")
        self.assertFalse(node["existsConfirmed"])
        self.assertEqual(node["typeStatus"], "unknown")
        self.assertEqual(node["completionStatus"], "unknown")
        self.assertEqual(node["templateId"], "II:2.4")

    def test_edge_confirmation_source_survives_merge(self):
        result = run_merge({
            "oldNodes": [], "oldEdges": [],
            "rawNodes": [raw_node("t1", 0.2, "unknown"), raw_node("t2", 0.4, "unknown")],
            "rawEdges": [{"from": "t1", "to": "t2", "cells": 1, "observed": False,
                          "source": "template", "structureStatus": "user-confirmed",
                          "cellsStatus": "inferred", "confirmationSource": "agent-assisted-demo"}],
            "preserve": False, "currentNewId": "t1",
        })
        self.assertEqual(result["edges"][0]["confirmationSource"], "agent-assisted-demo")

    def test_review_exact_case_keeps_two_nodes_and_edge(self):
        """Codex 反例：新 n1↔旧 n2（人工），新 n2↔旧 n1（自动）→ 不能都叫 n2。"""
        result = run_merge({
            "oldNodes": [
                old_node("n2", 0.1, locked=True, completed=True, type="combat_normal"),
                old_node("n1", 0.7, confirmed=False, source="screenshot", type="shop_yellow"),
            ],
            "oldEdges": [{"from": "n1", "to": "n2", "cells": 3, "observed": True}],
            "rawNodes": [
                raw_node("n1", 0.11, "shop_yellow"),
                raw_node("n2", 0.71, "combat_normal"),
            ],
            "rawEdges": [["n1", "n2"]],
            "preserve": True,
            "currentNewId": "n1",
        })
        nodes = result["nodes"]
        edges = result["edges"]
        self.assertEqual(len(nodes), 2)
        self.assertEqual(len({n["id"] for n in nodes}), 2, "最终 id 必须唯一")
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["cells"], 3, "旧边 cells 必须保留")

        manual = [n for n in nodes if n["id"] == "n2"][0]
        self.assertTrue(manual["locked"])
        self.assertTrue(manual["completed"])
        self.assertEqual(manual["type"], "combat_normal")

        auto = [n for n in nodes if n["id"] != "n2"][0]
        self.assertEqual(auto["type"], "combat_normal")
        self.assertFalse(auto["confirmed"])
        self.assertIn(auto["id"], ("n2_2", "n2_3"))
        self.assertEqual(edges[0]["from"], "n2")
        self.assertEqual(edges[0]["to"], auto["id"])
        self.assertEqual(result["current"], "n2")
        self.assertIn(auto["id"], result["renamed"])

    def test_duplicate_raw_ids_get_unique_suffix(self):
        result = run_merge({
            "oldNodes": [old_node("dup", 0.1, locked=True, completed=True)],
            "oldEdges": [],
            "rawNodes": [raw_node("dup", 0.11, "shop_yellow"),
                         raw_node("dup", 0.6, "combat_elite")],
            "rawEdges": [],
            "preserve": True,
            "currentNewId": "dup",
        })
        nodes = result["nodes"]
        self.assertEqual(len(nodes), 2)
        self.assertEqual(len({n["id"] for n in nodes}), 2)
        ids = {n["id"] for n in nodes}
        self.assertIn("dup", ids)
        self.assertIn("dup_2", ids)
        self.assertTrue(any(n["id"] == "dup" and n["locked"] and n["completed"] for n in nodes))
        self.assertTrue(any(n["id"] == "dup_2" and n["type"] == "combat_elite" for n in nodes))
        self.assertIn("dup", result["duplicateRawIds"])

    def test_manual_and_auto_renumber_mixed(self):
        result = run_merge({
            "oldNodes": [
                old_node("a", 0.1, locked=True, completed=True, type="combat_normal"),
                old_node("b", 0.5, locked=True, type="safe_corner"),
            ],
            "oldEdges": [{"from": "a", "to": "b", "cells": 2, "observed": False}],
            "rawNodes": [
                raw_node("x", 0.11, "shop_yellow"),
                raw_node("x", 0.51, "shop_yellow"),
            ],
            "rawEdges": [["x", "x"]],
            "preserve": True,
            "currentNewId": "x",
        })
        self.assertEqual(len(result["nodes"]), 2)
        self.assertEqual(len({n["id"] for n in result["nodes"]}), 2)
        self.assertEqual(len(result["edges"]), 1)
        self.assertEqual(result["edges"][0]["cells"], 2)
        self.assertFalse(result["edges"][0]["observed"])
        self.assertEqual(result["current"], "a")

    def test_unreliable_match_does_not_preserve(self):
        result = run_merge({
            "oldNodes": [old_node("m1", 0.1), old_node("m2", 0.5), old_node("m3", 0.9)],
            "oldEdges": [],
            "rawNodes": [raw_node("r1", 0.11, "shop_yellow"), raw_node("r2", 0.51, "shop_yellow")],
            "rawEdges": [],
            "preserve": False,
            "currentNewId": "r1",
        })
        self.assertFalse(result["reliable"])
        self.assertEqual({n["id"] for n in result["nodes"]}, {"r1", "r2"})
        self.assertFalse(any(n["locked"] for n in result["nodes"]))

    def test_missing_new_edge_keeps_mapped_old_edge(self):
        result = run_merge({
            "oldNodes": [old_node("a", 0.1, locked=True), old_node("b", 0.5, locked=True)],
            "oldEdges": [{"from": "a", "to": "b", "cells": 4, "observed": True}],
            "rawNodes": [raw_node("a", 0.11, "shop_yellow"), raw_node("b", 0.51, "shop_yellow")],
            "rawEdges": [],
            "preserve": True,
            "currentNewId": "a",
        })
        self.assertEqual(len(result["edges"]), 1)
        self.assertEqual(result["edges"][0]["cells"], 4)

    def test_keep_unmatched_old_for_partial_candidate_import(self):
        result = run_merge({
            "oldNodes": [
                old_node("old1", 0.1, locked=True, completed=True),
                old_node("old2", 0.5, locked=True),
                old_node("old3", 0.9, locked=True),
            ],
            "oldEdges": [
                {"from": "old1", "to": "old2", "cells": 2, "observed": True},
                {"from": "old2", "to": "old3", "cells": 1, "observed": True},
            ],
            "rawNodes": [raw_node("q1", 0.11, "unknown")],
            "rawEdges": [], "preserve": True, "keepUnmatchedOld": True,
            "currentNewId": None,
        })
        self.assertFalse(result["reliable"])
        self.assertEqual(len(result["nodes"]), 3)
        self.assertEqual(len({n["id"] for n in result["nodes"]}), 3)
        self.assertEqual(len(result["edges"]), 2)
        self.assertEqual({n["id"] for n in result["nodes"]}, {"old1", "old2", "old3"})

    def test_screenshot_like_fifteen_old_six_candidates(self):
        old = [old_node("o%d" % i, 0.04 + i * 0.06, locked=True) for i in range(15)]
        raw = [raw_node("q%d" % i, 0.05 + i * 0.06, "unknown") for i in range(6)]
        result = run_merge({
            "oldNodes": old, "oldEdges": [],
            "rawNodes": raw, "rawEdges": [],
            "preserve": True, "keepUnmatchedOld": True,
            "currentNewId": None,
        })
        self.assertFalse(result["reliable"])
        self.assertEqual(len(result["nodes"]), 15)
        self.assertEqual(len({n["id"] for n in result["nodes"]}), 15)

    def test_current_old_matched_keeps_current(self):
        result = run_merge({
            "oldNodes": [old_node("q1", 0.1, locked=True)],
            "oldEdges": [],
            "rawNodes": [raw_node("q1", 0.11, "unknown")],
            "rawEdges": [], "preserve": True, "keepUnmatchedOld": True,
            "currentOldId": "q1", "currentNewId": None,
        })
        self.assertEqual(result["current"], "q1")

    def test_current_old_unmatched_maps_to_suffixed_old(self):
        result = run_merge({
            "oldNodes": [old_node("q1", 0.1, locked=True)],
            "oldEdges": [],
            "rawNodes": [raw_node("q1", 0.7, "unknown")],
            "rawEdges": [], "preserve": True, "keepUnmatchedOld": True,
            "currentOldId": "q1", "currentNewId": None,
        })
        self.assertEqual(result["current"], "q1_2")
        self.assertIn("q1_2", {n["id"] for n in result["nodes"]})

    def test_current_old_missing_clears_current(self):
        result = run_merge({
            "oldNodes": [old_node("q1", 0.1, locked=True)],
            "oldEdges": [],
            "rawNodes": [raw_node("q1", 0.7, "unknown")],
            "rawEdges": [], "preserve": True, "keepUnmatchedOld": True,
            "currentOldId": "missing", "currentNewId": None,
        })
        self.assertIsNone(result["current"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
