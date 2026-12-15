"""Local Qwen candidate normalization tests; no model/network required."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import qwen_vision  # noqa: E402


class QwenNormalizeTest(unittest.TestCase):
    def test_map_candidates_are_unconfirmed_and_typed(self):
        result = qwen_vision._normalize_result({
            "isMap": True,
            "nodes": [
                {"x": 0.1, "y": 0.2, "label": "险路尽头", "type": "unknown", "confidence": 0.9},
                {"x": 0.4, "y": 0.2, "label": "作战", "type": "unknown", "confidence": 0.8},
                {"x": 0.5, "y": 0.3, "label": "未知的诡秘", "type": "unknown", "confidence": 0.7},
            ],
        }, "qwen3-vl:4b-instruct", 12.0)
        self.assertTrue(result["isMap"])
        self.assertTrue(result["reviewRequired"])
        self.assertTrue(result["notConfirmed"])
        self.assertEqual([n["type"] for n in result["nodes"]],
                         ["dangerous_end", "combat_normal", "unknown_sly"])
        self.assertFalse(any("confirmed" in n for n in result["nodes"]))

    def test_canonical_type_mapping_and_standard_labels(self):
        cases = {
            "诡意行商": "shop_green",
            "秘境行商": "shop_yellow",
            "不期而遇": "random_event",
            "紧急作战（0.8）": "combat_elite",
            "作战": "combat_normal",
            "安全的角落": "safe_corner",
            "险路尽头": "dangerous_end",
        }
        for label, expected in cases.items():
            self.assertEqual(qwen_vision._type_id(label, "unknown"), expected, label)
        self.assertIn("random_event", qwen_vision.KNOWN_TYPES)
        self.assertIn("dangerous_path", qwen_vision.KNOWN_TYPES)
        self.assertIn("boss_exit", qwen_vision.KNOWN_TYPES)

    def test_generic_exit_and_unknown_label_are_not_inferred(self):
        self.assertEqual(qwen_vision._type_id("出口", "dangerous_end"), "unknown")
        self.assertEqual(qwen_vision._type_id("看不清", "dangerous_end"), "unknown")
        for label in ("未知", "未知节点", "小圆格点", "疑似未知的凶戾", ""):
            self.assertEqual(qwen_vision._type_id(label, "unknown_sly"), "unknown")

    def test_visible_fog_family_overrides_raw_model_type(self):
        for family, labels in (("unknown_fierce", ("未知的凶戾", "未知凶戾")),
                               ("unknown_sly", ("未知的诡秘", "未知诡秘"))):
            for label in labels:
                self.assertEqual(qwen_vision._type_id(label, "dangerous_end"), family)

    def test_non_map_drops_any_nodes(self):
        result = qwen_vision._normalize_result({
            "isMap": False,
            "nodes": [{"x": 0.1, "y": 0.2, "label": "作战", "type": "combat_normal"}],
        }, "qwen3-vl:4b-instruct", 1.0)
        self.assertFalse(result["isMap"])
        self.assertEqual(result["nodes"], [])

    def test_missing_is_map_is_invalid(self):
        with self.assertRaises(qwen_vision.QwenError):
            qwen_vision._normalize_result({"nodes": []}, "qwen3-vl:4b-instruct", 1.0)

    @mock.patch("qwen_vision.urllib.request.urlopen")
    def test_invalid_json_raises_and_does_not_return_candidates(self, urlopen):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({
            "message": {"content": "这不是 JSON"}}).encode("utf-8")
        urlopen.return_value = response
        with self.assertRaises(qwen_vision.QwenError):
            qwen_vision.analyze_image_bytes(b"image", timeout=0.1)

    @mock.patch("qwen_vision.urllib.request.urlopen", side_effect=TimeoutError("t"))
    def test_timeout_raises(self, _urlopen):
        with self.assertRaises(qwen_vision.QwenError):
            qwen_vision.analyze_image_bytes(b"image", timeout=0.1)

    def test_out_of_range_coordinates_are_dropped(self):
        result = qwen_vision._normalize_result({
            "isMap": True,
            "nodes": [
                {"x": -0.1, "y": 0.2, "label": "作战", "type": "combat_normal"},
                {"x": 0.2, "y": 1.1, "label": "作战", "type": "combat_normal"},
                {"x": 0.5, "y": 0.5, "label": "安全角落", "type": "unknown"},
            ],
        }, "qwen3-vl:4b-instruct", 1.0)
        self.assertEqual(len(result["nodes"]), 1)
        self.assertEqual(result["nodes"][0]["type"], "safe_corner")


if __name__ == "__main__":
    unittest.main()
