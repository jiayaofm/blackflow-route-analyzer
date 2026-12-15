"""C1 E2E 修复：模板预览/应用统一映射的 Node 回归。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "tests", "c1_reconcile_runner.cjs")
NODE = shutil.which("node")


def run(payload):
    proc = subprocess.run([NODE, RUNNER], input=json.dumps(payload, ensure_ascii=False),
                          capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or "reconcile runner failed")
    return json.loads(proc.stdout)


@unittest.skipUnless(NODE, "需要 node 运行 web/merge.js")
class ReconcileTest(unittest.TestCase):
    def payload(self):
        candidate = {
            "templateId": "II:2.4", "section": "II",
            "nodes": [
                {"id": "t1", "x": 0.1, "y": 0.1, "class": "start"},
                {"id": "t2", "x": 0.2, "y": 0.1, "class": ""},
                {"id": "t3", "x": 0.3, "y": 0.1, "class": "terminal"},
                {"id": "t4", "x": 0.4, "y": 0.1, "class": ""},
            ],
            "edges": [["t1", "t2"], ["t2", "t3"], ["t3", "t4"]],
            "pairs": [
                {"obs": 0, "template": 0, "dist": 0.001},
                {"obs": 1, "template": 1, "dist": 0.002},
                {"obs": 2, "template": 2, "dist": 0.003},
            ],
        }
        res = {"nodes": [
            {"id": "s1", "x": 0.1, "y": 0.1, "type": "unknown", "source": "glow",
             "inferred": True, "smallCircleGrid": True, "status": "needs-review"},
            {"id": "s2", "x": 0.21, "y": 0.1, "type": "shop_yellow", "source": "glow"},
            {"id": "s3", "x": 0.3, "y": 0.1, "type": "unknown", "source": "glow"},
            {"id": "s4", "x": 0.9, "y": 0.9, "type": "unknown", "source": "glow"},
        ]}
        return {"candidate": candidate, "res": res, "frameId": "f1", "currentId": "s1"}

    def test_preview_apply_same_mapping_and_pending(self):
        rec = run(self.payload())
        self.assertEqual(len(rec["nodes"]), 4)
        self.assertEqual(len(rec["edges"]), 3)
        self.assertEqual(len(rec["pendingNodes"]), 1)
        self.assertEqual(rec["pendingNodes"][0]["id"], "s4")
        self.assertTrue(rec["pendingNodes"][0]["pendingResolution"])
        self.assertEqual(rec["currentId"], "t1")
        self.assertEqual(len({n["id"] for n in rec["nodes"]}), 4)
        self.assertFalse(any(n["id"].startswith("s") for n in rec["nodes"]))
        self.assertTrue(all(e["structureStatus"] == "needs-review" for e in rec["edges"]))
        self.assertTrue(all(e["confirmationSource"] is None for e in rec["edges"]))

    def test_template_new_node_keeps_inferred_status(self):
        rec = run(self.payload())
        new = next(n for n in rec["nodes"] if n["id"] == "t4")
        self.assertEqual(new["source"], "template")
        self.assertTrue(new["inferred"])
        self.assertEqual(new["status"], "template-inferred")
        self.assertEqual(new["knowledgeReason"], "template-inferred")
        self.assertFalse(new["existsConfirmed"])
        self.assertEqual(new["typeStatus"], "unknown")
        self.assertEqual(new["completionStatus"], "unknown")

    def test_pending_blocks_until_false_positive_disposition(self):
        payload = self.payload()
        rec = run(payload)
        self.assertEqual(len(rec["unresolvedPending"]), 1)
        payload["dispositions"] = {"s4": "false-positive"}
        rec = run(payload)
        self.assertEqual(rec["unresolvedPending"], [])

    def test_matched_current_uses_observed_coordinate(self):
        rec = run(self.payload())
        current = next(n for n in rec["nodes"] if n["id"] == "t1")
        self.assertAlmostEqual(current["x"], 0.1)
        self.assertAlmostEqual(current["y"], 0.1)
        self.assertEqual(current["observedId"], "s1")
        self.assertTrue(current["smallCircleGrid"])


if __name__ == "__main__":
    unittest.main()
