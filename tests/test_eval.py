"""C 阶段评测框架测试：指标、拒绝、缺图、重复、ROI、门槛。"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
for path in (ROOT, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import eval_dataset  # noqa: E402
import vision  # noqa: E402


def img(iid, truth_nodes, pred_nodes, current="n1", pred_current=None,
        pred_edges=None, truth_edges=None, file=None, width=2560, run_id=None):
    return {
        "id": iid, "file": file or "", "runId": run_id, "width": width, "height": 1440,
        "roi": {"x": 0, "y": 0, "w": width, "h": 1440},
        "current": current,
        "nodes": truth_nodes, "edges": truth_edges or [],
        "prediction": {"nodes": pred_nodes, "edges": pred_edges or [], "current": pred_current},
    }


def node(nid, cx, cy, ntype="shop_yellow"):
    return {"id": nid, "cx": cx, "cy": cy, "type": ntype}


def dataset(images, split="calibration"):
    return {"schemaVersion": 1, "profile": {}, "groups": [{"id": "g", "split": split, "images": images}]}


class MetricTest(unittest.TestCase):
    def test_tp_fp_fn(self):
        truth = [node("n1", 0.1, 0.1), node("n2", 0.5, 0.5), node("n3", 0.9, 0.9)]
        pred = [node("p1", 0.1, 0.1), node("p2", 0.5, 0.5), node("p3", 0.9, 0.2)]
        report = eval_dataset.build_report(dataset([img("i1", truth, pred)]), [])
        item = report["groups"][0]["items"][0]
        self.assertEqual((item["nodes"]["tp"], item["nodes"]["fp"], item["nodes"]["fn"]), (2, 1, 1))
        self.assertEqual(item["nodes"]["precision"], 0.6667)
        self.assertEqual(item["nodes"]["recall"], 0.6667)
        self.assertEqual(report["status"], "evaluated")

    def test_all_reject(self):
        truth = [node("n1", 0.1, 0.1)]
        report = eval_dataset.build_report(dataset([img("i1", truth, [])]), [])
        item = report["groups"][0]["items"][0]
        self.assertEqual(item["nodes"]["recall"], 0.0)
        self.assertEqual(item["nodes"]["precision"], 0.0)
        self.assertEqual(report["status"], "evaluated")
        self.assertFalse(report["acceptance"]["passed"])

    def test_missing_prediction_is_not_evaluated(self):
        item = {"id": "i1", "file": "Z:/nope.png", "width": 2560, "height": 1440,
                "roi": {"x": 0, "y": 0, "w": 2560, "h": 1440}, "current": "n1",
                "nodes": [node("n1", 0.1, 0.1)], "edges": []}
        report = eval_dataset.build_report(dataset([item]), [])
        self.assertEqual(report["status"], "not_evaluated")
        self.assertEqual(report["evaluation"]["imagesEvaluated"], 0)
        self.assertEqual(report["evaluation"]["imagesTotal"], 1)
        self.assertTrue(report["evaluation"]["missingOrFailed"] >= 1)

    def test_all_missing_images_not_ok(self):
        items = [{"id": f"i{k}", "file": f"Z:/missing{k}.png", "width": 2560, "height": 1440,
                  "roi": {"x": 0, "y": 0, "w": 2560, "h": 1440}, "current": "n1",
                  "nodes": [node("n1", 0.1, 0.1)], "edges": []} for k in range(3)]
        report = eval_dataset.build_report(dataset(items), [])
        self.assertNotEqual(report["status"], "evaluated")
        self.assertEqual(report["evaluation"]["imagesEvaluated"], 0)
        self.assertFalse(report["acceptance"]["passed"])

    def test_duplicate_across_groups_is_invalid(self):
        item = img("dup", [node("n1", 0.1, 0.1)], [node("p1", 0.1, 0.1)])
        ds = {
            "schemaVersion": 1, "profile": {},
            "groups": [
                {"id": "g1", "split": "calibration", "images": [item]},
                {"id": "g2", "split": "frozen", "images": [item]},
            ],
        }
        report = eval_dataset.build_report(ds, [])
        self.assertEqual(report["status"], "invalid-dataset")
        self.assertTrue(any("重复" in e for e in report["errors"]))

    def test_type_coverage_and_accuracy(self):
        truth = [node("n1", 0.1, 0.1, "shop_yellow"), node("n2", 0.5, 0.5, "combat_normal")]
        pred = [node("p1", 0.1, 0.1, "shop_yellow"), node("p2", 0.5, 0.5, "unknown")]
        report = eval_dataset.build_report(dataset([img("i1", truth, pred)]), [])
        nodes = report["groups"][0]["items"][0]["nodes"]
        self.assertEqual(nodes["typeAccuracy"], 1.0)   # 只统计有类型的一对
        self.assertEqual(nodes["typeCoverage"], 0.5)   # 2 个真值里 1 个有类型

    def test_roi_crop(self):
        image = vision.Image(10, 8, bytearray([10] * (10 * 8 * 3)))
        cropped = eval_dataset._crop(image, {"x": 2, "y": 3, "w": 4, "h": 2})
        self.assertEqual((cropped.width, cropped.height), (4, 2))

    def test_thresholds_are_fixed(self):
        self.assertEqual(eval_dataset.THRESHOLDS["nodePrecision"], 0.95)
        self.assertEqual(eval_dataset.THRESHOLDS["nodeRecall"], 0.95)
        self.assertEqual(eval_dataset.THRESHOLDS["edgePrecision"], 0.99)
        self.assertEqual(eval_dataset.THRESHOLDS["edgeRecall"], 0.95)
        self.assertEqual(eval_dataset.THRESHOLDS["typeAccuracy"], 0.95)
        self.assertEqual(eval_dataset.THRESHOLDS["typeCoverage"], 0.80)
        self.assertEqual(eval_dataset.THRESHOLDS["minCalibrationImages"], 10)
        self.assertEqual(eval_dataset.THRESHOLDS["minFrozenImages"], 10)

    def test_template_is_blocked(self):
        template = eval_dataset.load_json(os.path.join(ROOT, "data", "eval", "dataset.template.json"))
        report = eval_dataset.build_report(template, [])
        self.assertEqual(report["status"], "blocked_on_samples")
        self.assertFalse(report["acceptance"]["passed"])


class AcceptanceTest(unittest.TestCase):
    """R6：边分母、current 几何映射、验收只看 frozen、真实来源、runId 泄漏。"""

    @staticmethod
    def _group(gid, split, images, run_id=None):
        return {"id": gid, "split": split, "runId": run_id, "images": images}

    def test_predicted_edge_to_false_node_counts_as_fp(self):
        truth = [node("n1", 0.1, 0.1), node("n2", 0.5, 0.5)]
        pred = [node("p1", 0.1, 0.1), node("p2", 0.5, 0.5), node("pX", 0.9, 0.1)]
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("g", "calibration", [img("i1", truth, pred,
                        truth_edges=[["n1", "n2"]], pred_edges=[["p1", "p2"], ["p1", "pX"]])])]}
        report = eval_dataset.build_report(ds, [])
        item = report["groups"][0]["items"][0]
        self.assertEqual(item["edges"]["pred"], 2)
        self.assertEqual(item["edges"]["tp"], 1)
        self.assertEqual(item["edges"]["fp"], 1)
        self.assertEqual(item["edges"]["precision"], 0.5)
        self.assertEqual(item["edges"]["recall"], 1.0)

    def test_current_uses_geometric_mapping(self):
        truth = [node("n1", 0.1, 0.1), node("n2", 0.5, 0.5)]
        pred = [node("p1", 0.1, 0.1), node("p2", 0.5, 0.5)]
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("g", "calibration", [img("i1", truth, pred,
                        current="n1", pred_current="p1")])]}
        report = eval_dataset.build_report(ds, [])
        item = report["groups"][0]["items"][0]
        self.assertTrue(item["current"]["evaluated"])
        self.assertTrue(item["current"]["ok"], "p1 几何匹配到 n1，current 应判对")

    def test_acceptance_uses_frozen_only(self):
        calib = []
        for k in range(10):
            truth = [node(f"c{k}a", 0.1, 0.1), node(f"c{k}b", 0.5, 0.5)]
            pred = [node(f"p{k}a", 0.1, 0.1), node(f"p{k}b", 0.5, 0.5)]
            calib.append(img(f"calib{k}", truth, pred,
                             truth_edges=[[f"c{k}a", f"c{k}b"]],
                             pred_edges=[[f"p{k}a", f"p{k}b"]], run_id=f"run-c{k}"))
        frozen = []
        for k in range(10):
            truth = [node(f"f{k}a", 0.1, 0.1, "shop_yellow"), node(f"f{k}b", 0.5, 0.5, "combat_normal")]
            pred = [node(f"q{k}a", 0.1, 0.1, "shop_yellow"), node(f"q{k}b", 0.5, 0.5, "shop_yellow")]
            frozen.append(img(f"frozen{k}", truth, pred,
                              truth_edges=[[f"f{k}a", f"f{k}b"]],
                              pred_edges=[[f"q{k}a", f"q{k}b"]], run_id=f"run-f{k}"))
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("calib", "calibration", calib),
            self._group("frozen", "frozen", frozen)]}
        report = eval_dataset.build_report(ds, [])
        self.assertEqual(report["status"], "evaluated")
        self.assertEqual(report["metrics"]["frozen"]["typeAccuracy"], 0.5)
        self.assertEqual(report["metrics"]["calibration"]["typeAccuracy"], 1.0)
        self.assertFalse(report["acceptance"]["passed"])
        self.assertTrue(any("typeAccuracy" in r for r in report["acceptance"]["reasons"]))

    def test_inline_prediction_cannot_pass_acceptance(self):
        calib = []
        frozen = []
        for k in range(10):
            truth = [node(f"n{k}", 0.1, 0.1)]
            pred = [node(f"p{k}", 0.1, 0.1)]
            calib.append(img(f"c{k}", truth, pred, run_id=f"rc{k}"))
            frozen.append(img(f"f{k}", truth, pred, run_id=f"rf{k}"))
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("calib", "calibration", calib),
            self._group("frozen", "frozen", frozen)]}
        report = eval_dataset.build_report(ds, [])
        self.assertEqual(report["status"], "evaluated")
        self.assertFalse(report["acceptance"]["passed"])
        reasons = " | ".join(report["acceptance"]["reasons"])
        self.assertIn("内联 prediction", reasons)
        self.assertIn("缺少真实图片", reasons)

    def test_run_id_leak_blocks_acceptance(self):
        def exact(k):
            truth = [node(f"n{k}", 0.1, 0.1)]
            pred = [node(f"p{k}", 0.1, 0.1)]
            return img(f"i{k}", truth, pred, run_id="same-run")
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("calib", "calibration", [exact(k) for k in range(10)]),
            self._group("frozen", "frozen", [exact(k) for k in range(10, 20)])]}
        report = eval_dataset.build_report(ds, [])
        self.assertFalse(report["acceptance"]["passed"])
        self.assertIn("same-run", report["leakage"]["leakedRunIds"])
        self.assertTrue(any("泄漏" in r for r in report["acceptance"]["reasons"]))

    def test_missing_run_id_blocks_acceptance(self):
        calib = [img(f"c{k}", [node(f"n{k}", 0.1, 0.1)], [node(f"p{k}", 0.1, 0.1)]) for k in range(10)]
        frozen = [img(f"f{k}", [node(f"m{k}", 0.1, 0.1)], [node(f"q{k}", 0.1, 0.1)]) for k in range(10)]
        ds = {"schemaVersion": 1, "profile": {}, "groups": [
            self._group("calib", "calibration", calib),
            self._group("frozen", "frozen", frozen)]}
        report = eval_dataset.build_report(ds, [])
        self.assertFalse(report["acceptance"]["passed"])
        self.assertTrue(report["leakage"]["missingRunId"])
        self.assertTrue(any("runId" in r for r in report["acceptance"]["reasons"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
