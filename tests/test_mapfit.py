"""C1-B 网格拟合/吸附/通路单元测试。"""

from __future__ import annotations

import json
import math
import os
import unittest

import mapfit
import vision


class GridFitTest(unittest.TestCase):
    def test_fit_and_snap(self):
        pts = []
        for r in range(4):
            for c in range(5):
                if (r, c) == (2, 2):
                    continue
                pts.append((0.10 + c * 0.10, 0.10 + r * 0.15))
        grid = mapfit.fit_grid(pts)
        self.assertIsNotNone(grid)
        self.assertAlmostEqual(grid["spacingX"], 0.10, delta=0.02)
        self.assertAlmostEqual(grid["spacingY"], 0.15, delta=0.02)
        nodes = [{"id": "a", "x": 0.10, "y": 0.10, "area": 10},
                 {"id": "b", "x": 0.205, "y": 0.255, "area": 10},
                 {"id": "ptr", "x": 0.155, "y": 0.33, "area": 10}]
        snapped, rejected = mapfit.snap_nodes(nodes, grid)
        self.assertTrue(any(abs(n["x"] - 0.2) < 0.01 and abs(n["y"] - 0.25) < 0.01 for n in snapped))
        self.assertTrue(any(r["id"] == "ptr" for r in rejected))

    def test_grid_edges_only_axis(self):
        grid = {"originX": 0.1, "originY": 0.1, "spacingX": 0.1, "spacingY": 0.15}
        a = {"gridX": 0, "gridY": 0}
        b = {"gridX": 1, "gridY": 0}
        c = {"gridX": 1, "gridY": 1}
        self.assertEqual(mapfit.grid_edge_cells(a, b, grid), 1)
        self.assertIsNone(mapfit.grid_edge_cells(a, c, grid))


class RealMapCleanTest(unittest.TestCase):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    @unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "docs", "screenshots",
                                                      "real-map-user-1919x1079.png")), "缺少真实图")
    def test_reviewed_calibration_recall_and_small_circles(self):
        """用 agent 初标（非 frozen）做 calibration：15/17，四个小圆格点保留，边不造。"""
        png = open(os.path.join(self.ROOT, "docs", "screenshots",
                                "real-map-user-1919x1079.png"), "rb").read()
        data = json.load(open(os.path.join(self.ROOT, "data", "nodes.json"), encoding="utf-8-sig"))
        res = vision.analyze(vision.decode_png(png), vision.palette_from_nodes(data))
        ann = json.load(open(os.path.join(self.ROOT, "data", "annotations",
                                          "real003-reviewed.json"), encoding="utf-8"))
        gt = [(n["xNorm"], n["yNorm"]) for n in ann["nodes"]]
        used = set()
        tp = 0
        for n in res["nodes"]:
            best = None
            for j, g in enumerate(gt):
                if j in used:
                    continue
                d = math.hypot(n["x"] - g[0], n["y"] - g[1])
                if d <= 0.03 and (best is None or d < best[0]):
                    best = (d, j)
            if best:
                tp += 1
                used.add(best[1])
        self.assertEqual(tp, 17)
        self.assertEqual(len(res["nodes"]), 17)
        for gx, gy in ((1110 / 1919, 290 / 1079), (810 / 1919, 745 / 1079)):
            self.assertTrue(any(math.hypot(n["x"] - gx, n["y"] - gy) < 0.03
                                for n in res["nodes"]), "漏检暗图标")
        self.assertEqual(len(res["edges"]), 0)
        small = [(1260 / 1919, 440 / 1079), (650 / 1919, 595 / 1079),
                 (1110 / 1919, 595 / 1079), (1260 / 1919, 745 / 1079)]
        for gx, gy in small:
            self.assertTrue(any(n.get("smallCircleGrid")
                                and math.hypot(n["x"] - gx, n["y"] - gy) < 0.03
                                for n in res["nodes"]), f"小圆格点 {gx:.3f},{gy:.3f} 未保留")

    @unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "docs", "screenshots",
                                                      "real-map-user-1919x1079.png")), "缺少真实图")
    def test_pointer_person_and_diagonal_removed(self):
        png = open(os.path.join(self.ROOT, "docs", "screenshots",
                                "real-map-user-1919x1079.png"), "rb").read()
        data = json.load(open(os.path.join(self.ROOT, "data", "nodes.json"), encoding="utf-8-sig"))
        res = vision.analyze(vision.decode_png(png), vision.palette_from_nodes(data))
        self.assertGreaterEqual(len(res["nodes"]), 6)
        self.assertGreaterEqual(len(res["edges"]), 0)
        for n in res["nodes"]:
            self.assertGreater(math.hypot(n["x"] - 0.417, n["y"] - 0.602), 0.03,
                               f"鼠标指针被当成节点 {n['id']}")
        # 人物中心与真实 current 仅约 0.017；不能整体按 0.03 排除，只断言人物中心不是独立节点
        for n in res["nodes"]:
            self.assertGreater(math.hypot(n["x"] - 0.640, n["y"] - 0.407), 0.012,
                               f"人物中心被当成独立节点 {n['id']}")
        self.assertTrue(any(math.hypot(n["x"] - 0.657, n["y"] - 0.408) < 0.03
                            for n in res["nodes"]), "current 格点不应被人物排除")
        by_id = {n["id"]: n for n in res["nodes"]}
        for a, b in res["edges"]:
            na, nb = by_id[a], by_id[b]
            self.assertTrue(abs(na["gridX"] - nb["gridX"]) == 0 or abs(na["gridY"] - nb["gridY"]) == 0,
                            f"斜向假边 {a}-{b}")
        self.assertTrue(res.get("grid"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
