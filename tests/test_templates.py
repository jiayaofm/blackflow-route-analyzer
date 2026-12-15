"""C1-C lubiao 本地模板：分组、配准、多候选、inferred 语义。"""

from __future__ import annotations

import os
import unittest

import template_match as tm


class TemplateLoadTest(unittest.TestCase):
    def test_groups_and_recall_iv_distinct(self):
        ts = tm.load_templates()
        self.assertGreaterEqual(len(ts), 50)
        ids = {t["id"] for t in ts}
        self.assertIn("IV:4.1", ids)
        self.assertIn("recall:4.1", ids)
        self.assertNotEqual("IV:4.1", "recall:4.1")
        self.assertTrue(all(t["source"] == "lubiao-local" for t in ts))

    def test_filter_by_layer(self):
        ts = tm.load_templates()
        only3 = [t for t in ts if t["layer"] == 3]
        self.assertTrue(only3)
        obs = [(n["x"], n["y"]) for n in only3[0]["nodes"]]
        r = tm.match_templates(obs, only3[:1], top=3)
        self.assertEqual(r["candidates"][0]["templateId"], only3[0]["id"])


class TemplateMatchTest(unittest.TestCase):
    def setUp(self):
        self.ts = tm.load_templates()

    def test_exact_scaled_template_accepted(self):
        t = self.ts[0]
        obs = [(n["x"] * 0.5 + 0.2, n["y"] * 0.5 + 0.1) for n in t["nodes"]]
        r = tm.match_templates(obs, [t], top=3)
        self.assertTrue(r["accepted"], r["reason"])
        self.assertEqual(r["candidates"][0]["templateId"], t["id"])
        self.assertEqual(r["candidates"][0]["status"], "inferred")

    def test_ambiguous_two_templates_not_accepted(self):
        t = self.ts[0]
        alt = dict(t)
        alt["id"] = t["id"] + ":alt"
        alt["edges"] = []  # 结构不同（边集不同），但几何分数接近
        obs = [(n["x"], n["y"]) for n in t["nodes"]]
        r = tm.match_templates(obs, [t, alt], top=3)
        self.assertFalse(r["accepted"])
        self.assertIn("差距", r["reason"])

    def test_inferred_nodes_not_observed(self):
        t = self.ts[0]
        obs = [(n["x"], n["y"]) for n in t["nodes"][:4]]
        r = tm.match_templates(obs, [t], top=1)
        cand = r["candidates"][0]
        self.assertTrue(all(n["status"] == "inferred" for n in cand["nodes"]))

    def test_server_endpoint(self):
        import server
        t = self.ts[0]
        payload = {"nodes": [{"x": n["x"], "y": n["y"]} for n in t["nodes"]], "top": 3}
        r = server.handle_templates(payload)
        self.assertTrue(r["candidates"])
        self.assertTrue(r["requiresHumanConfirm"])
        self.assertEqual(r["templateSource"], "lubiao-local")
        self.assertTrue(all(n["status"] == "inferred" for n in r["candidates"][0]["nodes"]))

    def test_partial_observation_matches_in_pixel_space(self):
        # 只识别到模板中间一部分节点：bbox 缩放会错，鲁棒配准应仍能命中
        t = next(x for x in self.ts if len(x["nodes"]) >= 10)
        chosen = t["nodes"][3:9]
        W, H = 2557.0, 1437.0
        s = 92.0
        obs = [((n["gridX"] * s + 120.0) / W, (n["gridY"] * s + 90.0) / H) for n in chosen]
        r = tm.match_templates(obs, [t], top=2, image_width=W, image_height=H)
        self.assertTrue(r["candidates"])
        cand = r["candidates"][0]
        self.assertEqual(cand["templateId"], t["id"])
        self.assertGreaterEqual(cand["matched"], 5)
        self.assertTrue(cand["partial"])

    def test_partial_observation_matches_without_image_size(self):
        t = next(x for x in self.ts if len(x["nodes"]) >= 10)
        chosen = t["nodes"][2:8]
        obs = [(n["x"] * 0.55 + 0.2, n["y"] * 0.55 + 0.12) for n in chosen]
        r = tm.match_templates(obs, [t], top=2)
        self.assertTrue(r["candidates"])
        self.assertEqual(r["candidates"][0]["templateId"], t["id"])
        self.assertGreaterEqual(r["candidates"][0]["matched"], 5)

    def test_outlier_nodes_do_not_break_match(self):
        t = next(x for x in self.ts if len(x["nodes"]) >= 8)
        W, H = 2000.0, 1200.0
        s = 80.0
        obs = [((n["gridX"] * s + 60.0) / W, (n["gridY"] * s + 40.0) / H) for n in t["nodes"]]
        obs.extend([(0.02, 0.97), (0.98, 0.03)])
        r = tm.match_templates(obs, [t], top=1, image_width=W, image_height=H)
        cand = r["candidates"][0]
        self.assertEqual(cand["templateId"], t["id"])
        self.assertGreaterEqual(cand["unmatchedObserved"], 2)

    def test_requires_human_confirm(self):
        t = self.ts[0]
        obs = [(n["x"], n["y"]) for n in t["nodes"]]
        r = tm.match_templates(obs, [t], top=1)
        self.assertTrue(r["requiresHumanConfirm"])

    def test_edge_hit_requires_the_edge_in_template(self):
        nodes = [
            {"id": "a", "x": 0.0, "y": 0.0, "class": ""},
            {"id": "b", "x": 0.5, "y": 0.0, "class": ""},
            {"id": "c", "x": 1.0, "y": 0.0, "class": ""},
        ]
        with_edge = {"id": "T:edge", "label": "edge", "section": "II", "layer": 2,
                     "nodes": nodes, "edges": [["a", "b"], ["b", "c"]]}
        without_edge = {"id": "T:noedge", "label": "noedge", "section": "II", "layer": 2,
                        "nodes": nodes, "edges": [["a", "c"]]}
        obs = [(0.0, 0.0), (0.5, 0.0), (1.0, 0.0)]
        r = tm.match_templates(obs, [with_edge, without_edge], top=2,
                               observed_edges=[[0, 1]])
        scores = {c["templateId"]: c["score"] for c in r["candidates"]}
        hits = {c["templateId"]: c["edgeHits"] for c in r["candidates"]}
        self.assertGreater(scores["T:edge"], scores["T:noedge"])
        self.assertEqual(hits["T:edge"], 1)
        self.assertEqual(hits["T:noedge"], 0)

    def test_reason_lists_acceptance_failures(self):
        t = self.ts[0]
        alt = dict(t)
        alt["id"] = t["id"] + ":alt"
        alt["edges"] = []
        obs = [(n["x"], n["y"]) for n in t["nodes"]]
        r = tm.match_templates(obs, [t, alt], top=3)
        self.assertFalse(r["accepted"])
        self.assertIn("候选差距不足", r["reason"])
        self.assertTrue(r["acceptance"]["coverage"]["pass"])
        self.assertFalse(r["acceptance"]["gap"]["pass"])
        self.assertGreaterEqual(r["acceptance"]["coverage"]["value"], 0.50)

    def test_duplicate_structures_grouped(self):
        # 同一结构的多张地图不应当成互相冲突的候选；编号另标 mapAmbiguous
        t = self.ts[0]
        dup = dict(t)
        dup["id"] = t["id"] + ":dup"
        obs = [(n["x"], n["y"]) for n in t["nodes"]]
        r = tm.match_templates(obs, [t, dup], top=3)
        cand = r["candidates"][0]
        self.assertEqual(cand["structureCount"], 2)
        self.assertTrue(cand["mapAmbiguous"])
        self.assertIn(t["id"] + ":dup", cand["aliases"])
        self.assertTrue(r["accepted"])




class TemplateCurrentProjectionTest(unittest.TestCase):
    def test_current_error_threshold_scales_with_grid(self):
        template = {
            "id": "T:x", "label": "x", "section": "II", "layer": 2,
            "nodes": [
                {"id": "t1", "x": 0.0, "y": 0.0, "class": ""},
                {"id": "t2", "x": 0.5, "y": 0.0, "class": ""},
                {"id": "t3", "x": 1.0, "y": 0.0, "class": ""},
            ],
            "edges": [["t1", "t2"], ["t2", "t3"]],
        }
        obs = [(0.0, 0.0), (0.52, 0.0), (1.0, 0.0)]
        wide = tm.match_templates(obs, [template], top=1, current_index=1, grid_spacing=0.10)
        narrow = tm.match_templates(obs, [template], top=1, current_index=1, grid_spacing=0.04)
        self.assertEqual(wide["candidates"][0]["currentResidual"], 0.02)
        self.assertTrue(wide["candidates"][0]["currentTrusted"])
        self.assertEqual(wide["candidates"][0]["currentThreshold"], 0.025)
        self.assertFalse(narrow["candidates"][0]["currentTrusted"])
        self.assertEqual(narrow["candidates"][0]["currentThreshold"], 0.01)
        self.assertFalse(narrow["accepted"])

    def test_current_index_outside_pairs_not_trusted(self):
        t = tm.load_templates()[0]
        obs = [(n["x"], n["y"]) for n in t["nodes"]]
        r = tm.match_templates(obs, [t], top=1, current_index=999, grid_spacing=0.1)
        self.assertFalse(r["candidates"][0]["currentTrusted"])
        self.assertFalse(r["accepted"])




class PixelGridRegistrationTest(unittest.TestCase):
    def _obs(self, template, width=1000.0, height=800.0, scale=5.0, tx=100.0, ty=50.0):
        return [((tx + scale * n["gridX"]) / width,
                 (ty + scale * n["gridY"]) / height) for n in template["nodes"]]

    def test_ii28_exact_17_of_17_in_pixel_units(self):
        templates = tm.load_templates()
        t = next(x for x in templates if x["id"] == "II:2.8")
        obs = self._obs(t)
        r = tm.match_templates(obs, [t], top=1, current_index=14,
                               image_width=1000.0, image_height=800.0,
                               grid_spacing_x=5.0 / 1000.0, grid_spacing_y=5.0 / 800.0)
        c = r["candidates"][0]
        self.assertEqual(c["matched"], 17)
        self.assertEqual(c["coverage"], 1.0)
        self.assertEqual(len(c["pairs"]), 17)
        self.assertEqual(c["transform"]["unit"], "px/grid")
        self.assertLess(c["residualPx"], 0.01)
        self.assertEqual(c["currentClass"], "start")

    def test_ii26_and_ii24_have_extra_template_nodes(self):
        templates = tm.load_templates()
        t28 = next(x for x in templates if x["id"] == "II:2.8")
        obs = self._obs(t28)
        for tid, extra_count in (("II:2.6", 1), ("II:2.4", 2)):
            t = next(x for x in templates if x["id"] == tid)
            r = tm.match_templates(obs, [t], top=1, current_index=15,
                                   image_width=1000.0, image_height=800.0,
                                   grid_spacing_x=5.0 / 1000.0, grid_spacing_y=5.0 / 800.0)
            c = r["candidates"][0]
            used = {p["template"] for p in c["pairs"]}
            self.assertEqual(c["matched"], 17)
            self.assertEqual(len(t["nodes"]) - len(used), extra_count)


if __name__ == "__main__":
    unittest.main(verbosity=2)
