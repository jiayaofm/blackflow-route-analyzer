"""C1-A 标注数据完整性：不得用预测生成 GT。"""

from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AnnotationDataTest(unittest.TestCase):
    def _load(self, name):
        with open(os.path.join(ROOT, "data", "annotations", name), encoding="utf-8") as fh:
            return json.load(fh)

    def test_real003_is_draft_not_truth(self):
        d = self._load("real003-1919.json")
        self.assertTrue(d["notGroundTruth"])
        self.assertEqual(d["annotationStatus"], "draft-needs-point-review")
        self.assertEqual(len(d["nodes"]), 17)
        self.assertEqual(d["edges"], [])
        self.assertEqual(d["current"], {"x": 1260, "y": 440, "kind": "small-circle-grid",
                                        "status": "needs-review", "note": "不是偏左人物亮块"})
        excluded = {(e["kind"], e["x"], e["y"]) for e in d["excluded"]}
        self.assertIn(("mouse-pointer", 800, 650), excluded)
        self.assertIn(("character-or-effect", 1228, 439), excluded)

    def test_real001_real002_not_fabricated(self):
        for name in ("real001.json", "real002.json"):
            d = self._load(name)
            self.assertEqual(d["annotationStatus"], "unannotated-pending-human")
            self.assertEqual(d["nodes"], [])
            self.assertTrue(d["notGroundTruth"])

    def test_real003_reviewed_small_circles_and_current(self):
        d = self._load("real003-reviewed.json")
        self.assertEqual(d["annotationStatus"], "agent-reviewed-pending-human")
        self.assertTrue(d["notGroundTruth"])
        self.assertFalse(d["humanVerified"])
        self.assertEqual(d["reviewMethod"], "agent-assisted-visual-review")
        self.assertEqual(d["layer"], 2)
        self.assertEqual(len(d["nodes"]), 17)
        small = [(n["x"], n["y"]) for n in d["nodes"] if n["smallCircleGrid"]]
        self.assertEqual(set(small), {(1260, 440), (650, 595), (1110, 595), (1260, 745)})
        cur = [n for n in d["nodes"] if n["current"]]
        self.assertEqual(len(cur), 1)
        self.assertEqual((cur[0]["x"], cur[0]["y"]), (1260, 440))
        self.assertTrue(cur[0]["smallCircleGrid"])
        self.assertTrue(all(e["source"] == "agent-visual-review" for e in d["edges"]))
        self.assertTrue(all(e["status"] == "needs-human-review" for e in d["edges"]))

    def test_negative_labels(self):
        d = self._load("negatives.json")
        self.assertEqual({s["label"] for s in d["samples"]}, {"shop", "hunt-ui"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
