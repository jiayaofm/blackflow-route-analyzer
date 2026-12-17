"""ds_vision 离线契约测试：不联网、不调用付费模型，用本地 HTTP 桩验证契约。"""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import ds_vision

FRAME = {"width": 1920, "height": 1080, "path": "docs/screenshots/real-map-user-1919x1079.png"}


class _State:
    scenario = "ok"
    body = b""
    headers = {}
    calls = []
    reply = None


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - 静默
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)  # 先读完，否则客户端会收到 10053
        _State.calls.append({"path": self.path, "headers": dict(self.headers)})
        if _State.scenario == "timeout":
            time.sleep(0.6)
        if _State.scenario == "http-500":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"{}")
            return
        if _State.scenario == "http-401":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"unauthorized"}')
            return
        if _State.scenario == "http-429":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"rate limited"}')
            return
        payload = _State.reply
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError):
            pass


def _envelope(content: str):
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": "deepseek-flash",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 1234, "completion_tokens": 56, "total_tokens": 1290},
    }


class DsVisionContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(5)

    def setUp(self):
        _State.calls = []
        _State.scenario = "ok"
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "ap": 5,
            "layer": 2,
            "current": {"x": 0.66, "y": 0.41},
            "nodes": [
                {"x": 0.33, "y": 0.33, "label": "紧急作战", "type": "combat_elite", "confidence": 0.9},
                {"x": 0.43, "y": 0.33, "label": "诡意行商", "type": "shop_green", "confidence": 0.8},
                {"x": 1.4, "y": 0.2, "label": "越界点", "type": "unknown", "confidence": 0.5},
            ],
            "edges": [{"from": 0, "to": 1, "visible": True}, {"from": 0, "to": 9}],
            "uncertain": ["左侧出口标签被遮挡"],
        }, ensure_ascii=False))
        self.tmpdir = tempfile.mkdtemp(prefix="bfr-vision-test-")
        self.env = mock.patch.dict(os.environ, {
            "DEEPSEEK_API_KEY": "sk-test-secret-0001",
            "DEEPSEEK_BASE_URL": self.base,
            "DEEPSEEK_VISION_MODEL": "deepseek-flash",
            "DEEPSEEK_VISION_TIMEOUT": "5",
            "BLACKFLOW_VISION_CONFIG": os.path.join(self.tmpdir, "none.json"),
            "LOCALAPPDATA": self.tmpdir,
            "VISION_PROXY": "",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # ---- 配置 ----

    def test_env_config_public_status_has_no_key(self):
        cfg = ds_vision.load_config()
        self.assertTrue(cfg.api_key)
        self.assertEqual(cfg.source, "env")
        self.assertEqual(cfg.model, "deepseek-flash")
        status = ds_vision.public_status(cfg)
        shown = json.dumps(status, ensure_ascii=False)
        self.assertTrue(status["configured"])
        self.assertNotIn("sk-test-secret-0001", shown)

    def test_file_config_used_when_env_missing(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump({"apiKey": "sk-file-key", "model": "deepseek-flash",
                       "baseUrl": "https://example.invalid"}, fh)
            path = fh.name
        try:
            with mock.patch.dict(os.environ, {
                    "DEEPSEEK_API_KEY": "", "DEEPSEEK_BASE_URL": "",
                    "DEEPSEEK_VISION_MODEL": "", "BLACKFLOW_VISION_CONFIG": path}, clear=False):
                cfg = ds_vision.load_config()
            self.assertEqual(cfg.api_key, "sk-file-key")
            self.assertEqual(cfg.source, "file")
            self.assertEqual(cfg.base_url, "https://example.invalid")
        finally:
            os.unlink(path)

    def test_missing_key_raises_no_key_without_request(self):
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "BLACKFLOW_VISION_CONFIG": "/nonexistent.json"}, clear=False):
            with self.assertRaises(ds_vision.VisionApiError) as ctx:
                ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "no-key")
        self.assertEqual(_State.calls, [])

    # ---- 正常契约 ----

    def test_valid_response_maps_to_original_frame(self):
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(out["source"], "deepseek-online")
        self.assertEqual(out["provider"], "deepseek")
        self.assertTrue(out["isMap"])
        self.assertTrue(out["reviewRequired"] and out["notConfirmed"])
        self.assertEqual(len(out["nodes"]), 2)  # 越界点被丢弃
        self.assertAlmostEqual(out["nodes"][0]["x"], 0.33, places=6)
        self.assertEqual(out["nodes"][0]["type"], "combat_elite")
        self.assertEqual(out["nodes"][1]["type"], "shop_green")
        self.assertEqual(out["ap"], 5)
        self.assertEqual(out["layer"], 2)
        self.assertIsNotNone(out["current"])
        self.assertEqual(len(out["edges"]), 1)  # 非法下标被丢弃
        self.assertEqual(out["usage"]["total_tokens"], 1290)
        self.assertIn("uncertain", out)
        # 请求：Bearer 头 + data URL 图片
        self.assertEqual(len(_State.calls), 1)
        auth = _State.calls[0]["headers"].get("Authorization", "")
        self.assertEqual(auth, "Bearer sk-test-secret-0001")

    def test_crop_is_rejected_in_this_batch(self):
        crop = {"x": 100, "y": 50, "width": 960, "height": 540}
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME, crop=crop)
        self.assertEqual(ctx.exception.code, "unsupported-crop")
        self.assertEqual(_State.calls, [])  # 不发请求、不假装算对

    def test_code_fenced_json_accepted(self):
        _State.reply = _envelope("```json\n{\"isMap\":true,\"nodes\":[{\"x\":0.5,\"y\":0.5,"
                                 "\"label\":\"安全的角落\",\"type\":\"safe_corner\",\"confidence\":0.7}]}\n```")
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(len(out["nodes"]), 1)
        self.assertEqual(out["nodes"][0]["type"], "safe_corner")

    def test_not_a_map_returns_empty_nodes(self):
        _State.reply = _envelope('{"isMap": false, "nodes": [{"x":0.1,"y":0.1,"label":"x"}]}')
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertFalse(out["isMap"])
        self.assertEqual(out["nodes"], [])

    def test_unknown_ap_layer_stay_none(self):
        _State.reply = _envelope('{"isMap":true,"nodes":[]}')
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertIsNone(out["ap"])
        self.assertIsNone(out["layer"])

    # ---- 失败契约 ----

    def test_bad_json_is_typed(self):
        _State.reply = _envelope("这不是 JSON")
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "bad-json")

    def test_missing_is_map_is_typed(self):
        _State.reply = _envelope('{"nodes": []}')
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "bad-json")

    def test_http_401_is_auth_and_hides_key(self):
        _State.scenario = "http-401"
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "auth")
        shown = json.dumps(ctx.exception.as_dict(), ensure_ascii=False)
        self.assertNotIn("sk-test-secret-0001", shown)

    def test_http_429_is_rate_limit(self):
        _State.scenario = "http-429"
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "rate-limit")

    def test_http_500_is_upstream(self):
        _State.scenario = "http-500"
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "upstream")

    def test_timeout_is_typed(self):
        _State.scenario = "timeout"
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME, timeout=0.2)
        self.assertEqual(ctx.exception.code, "timeout")

    def test_empty_content_is_typed(self):
        _State.reply = _envelope("")
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "empty")

    def test_missing_frame_is_typed(self):
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame={})
        self.assertEqual(ctx.exception.code, "bad-frame")
        self.assertEqual(_State.calls, [])

    # ---- 边下标重映射（Codex 精确反例） ----

    def test_edge_indices_remapped_after_node_filtering(self):
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 1.4, "y": 0.2, "label": "越界点", "type": "unknown"},
                {"x": 0.2, "y": 0.5, "label": "A", "type": "unknown"},
                {"x": 0.5, "y": 0.5, "label": "B", "type": "unknown"},
                {"x": 0.8, "y": 0.5, "label": "C", "type": "unknown"},
            ],
            "edges": [{"from": 1, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual([x["label"] for x in out["nodes"]], ["A", "B", "C"])
        # 原 1->2 是 A->B，过滤后必须是 0->1；不能按过滤后长度解释成 B->C
        self.assertEqual(out["edges"], [{"from": 0, "to": 1, "visible": True, "cells": 1, "confidence": 0.5, "cellsKnown": False, "cellsSource": "unknown"}])

    def test_edge_dropped_when_endpoint_filtered(self):
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 0.2, "y": 0.5, "label": "A", "type": "unknown"},
                {"x": 1.9, "y": 0.5, "label": "越界", "type": "unknown"},
                {"x": 0.8, "y": 0.5, "label": "C", "type": "unknown"},
            ],
            "edges": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(len(out["nodes"]), 2)
        self.assertEqual(out["edges"], [{"from": 0, "to": 1, "visible": True, "cells": 1, "confidence": 0.5, "cellsKnown": False, "cellsSource": "unknown"}])

    # ---- 严格布尔 ----

    def test_string_false_is_map_is_rejected(self):
        _State.reply = _envelope('{"isMap": "false", "nodes": []}')
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "bad-json")

    def test_numeric_is_map_is_rejected(self):
        _State.reply = _envelope('{"isMap": 1, "nodes": []}')
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "bad-json")

    def test_string_visible_is_not_treated_true(self):
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [{"x": 0.2, "y": 0.5, "label": "A"}, {"x": 0.8, "y": 0.5, "label": "B"}],
            "edges": [{"from": 0, "to": 1, "visible": "false"},
                      {"from": 0, "to": 1, "visible": False}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(out["edges"], [{"from": 0, "to": 1, "visible": False, "cells": 1, "confidence": 0.5, "cellsKnown": False, "cellsSource": "unknown"}])

    # ---- 网络中断 ----

    def test_connection_aborted_maps_to_network(self):
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionAbortedError(10053, "aborted")):
            with self.assertRaises(ds_vision.VisionApiError) as ctx:
                ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "network")

    def test_connection_reset_maps_to_network(self):
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError(10054, "reset")):
            with self.assertRaises(ds_vision.VisionApiError) as ctx:
                ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(ctx.exception.code, "network")

    # ---- 尺寸绑定 ----

    def test_image_size_mismatch_is_bad_frame(self):
        png = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
               + (8).to_bytes(4, "big") + (8).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
        with self.assertRaises(ds_vision.VisionApiError) as ctx:
            ds_vision.analyze_image_bytes(png, frame=FRAME)
        self.assertEqual(ctx.exception.code, "bad-frame")
        self.assertIn("1920x1080", str(ctx.exception))

    def test_image_size_match_passes(self):
        png = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
               + (1920).to_bytes(4, "big") + (1080).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
        out = ds_vision.analyze_image_bytes(png, frame=FRAME)
        self.assertEqual(out["frame"]["width"], 1920)
    def test_unlabeled_dot_kept_as_placeholder(self):
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 0.2, "y": 0.2, "label": "作战", "type": "combat_normal"},
                {"x": 0.5, "y": 0.5, "label": "", "type": "combat_normal"},
                {"x": 0.7, "y": 0.7},
            ],
            "edges": [{"from": 0, "to": 1}, {"from": 1, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(len(out["nodes"]), 3)
        dot = out["nodes"][1]
        self.assertEqual(dot["label"], "")
        self.assertEqual(dot["type"], "unknown")
        self.assertTrue(dot["unlabeledDot"])
        self.assertEqual(out["unlabeledCount"], 2)
        # 空标签点位仍然参与下标映射，边 0->1、1->2 原样保留
        self.assertEqual([(e["from"], e["to"]) for e in out["edges"]], [(0, 1), (1, 2)])

    def test_pixel_check_marks_unverified_without_dropping(self):
        # 有亮线 → verified；暗区 → 保留但标 unverified（不得删除）
        from PIL import Image, ImageDraw

        def png(draw_line):
            img = Image.new("L", (200, 100), 20)
            if draw_line:
                ImageDraw.Draw(img).line((20, 50, 180, 50), fill=130, width=3)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()

        nodes = [{"x": 0.1, "y": 0.5}, {"x": 0.9, "y": 0.5}]
        edge = {"from": 0, "to": 1, "visible": True, "cells": 1,
                "cellsKnown": True, "cellsSource": "model", "confidence": 0.9}
        edges, summary = ds_vision._annotate_edge_pixels(png(True), nodes, [dict(edge)])
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["pixelStatus"], "verified")
        self.assertEqual(summary["unverified"], [])
        edges, summary = ds_vision._annotate_edge_pixels(png(False), nodes, [dict(edge)])
        self.assertEqual(len(edges), 1, "不得删除模型原始边")
        self.assertEqual(edges[0]["pixelStatus"], "unverified")
        self.assertTrue(edges[0]["suspectedNoPath"])
        self.assertEqual(summary["unverified"][0]["from"], 0)

    def test_pixel_check_tolerates_endpoint_offset(self):
        # 端点整体偏 20px：真线仍应判 verified（法线搜索），不能被当作无线
        from PIL import Image, ImageDraw

        img = Image.new("L", (200, 100), 20)
        ImageDraw.Draw(img).line((20, 50, 180, 50), fill=130, width=3)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        nodes = [{"x": 0.1, "y": 0.7}, {"x": 0.9, "y": 0.7}]  # 线在 y=50，端点在 y=70
        edge = {"from": 0, "to": 1, "visible": True, "cells": 1,
                "cellsKnown": True, "cellsSource": "model", "confidence": 0.9}
        edges, summary = ds_vision._annotate_edge_pixels(buf.getvalue(), nodes, [edge])
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["pixelStatus"], "verified", summary)

    def test_pixel_check_skips_unknown_cells(self):
        # 缺 cells：保持未知来源，跳过硬过滤，不当作可靠 1 格
        import json as _json

        frame = {"width": 200, "height": 100}
        data = {"isMap": True, "nodes": [
            {"x": 0.1, "y": 0.5, "label": "作战"},
            {"x": 0.9, "y": 0.5, "label": "作战"},
        ], "edges": [{"from": 0, "to": 1, "visible": True}]}
        cfg = ds_vision.VisionConfig(api_key="", base_url="", model="m", timeout=1, source="none")
        out = ds_vision._normalize(_json.loads(_json.dumps(data)),
                                   cfg=cfg, frame=frame,
                                   elapsed_ms=1, usage=None)
        self.assertFalse(out["edges"][0]["cellsKnown"])
        self.assertEqual(out["edges"][0]["cellsSource"], "unknown")
        import vision
        blank = vision.encode_png(vision.Image(200, 100, bytearray(200 * 100 * 3)))
        edges, summary = ds_vision._annotate_edge_pixels(blank, out["nodes"], out["edges"])
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["pixelStatus"], "skipped")
        self.assertEqual(edges[0]["pixelReason"], "cells-unknown")

    def test_cells_estimated_from_spacing(self):
        # 三个点等距排列，跨两格的边应被几何推算为 2 格
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 0.2, "y": 0.5, "label": "作战"},
                {"x": 0.5, "y": 0.5, "label": "不期而遇"},
                {"x": 0.8, "y": 0.5, "label": "作战"},
            ],
            "edges": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        cells = {(e["from"], e["to"]): e["cells"] for e in out["edges"]}
        self.assertEqual(cells[(0, 1)], 1)
        self.assertEqual(cells[(0, 2)], 2)
        self.assertEqual(out["edges"][1]["cellsSource"], "geometry")

    def test_filtered_node_does_not_shift_edges(self):
        # 越界点被过滤后，A/B 变成 0/1；指向被过滤点的 0->1 必须整条丢弃，不能改接 A->B
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 2.0, "y": 0.5, "label": "作战"},
                {"x": 0.2, "y": 0.5, "label": "作战"},
                {"x": 0.8, "y": 0.5, "label": "不期而遇"},
            ],
            "edges": [{"from": 0, "to": 1}, {"from": 1, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(len(out["nodes"]), 2)
        self.assertEqual([(e["from"], e["to"]) for e in out["edges"]], [(0, 1)])
        self.assertEqual(out["nodes"][0]["label"], "作战")
        self.assertEqual(out["nodes"][1]["label"], "不期而遇")

    def test_tail_filtered_endpoint_drops_edge(self):
        # 尾部端点被过滤：1->2 必须丢弃，不能回落成 1->1 或 0->1
        _State.reply = _envelope(json.dumps({
            "isMap": True,
            "nodes": [
                {"x": 0.2, "y": 0.2, "label": "作战"},
                {"x": 0.5, "y": 0.5, "label": "不期而遇"},
                {"x": 1.5, "y": 0.5, "label": "作战"},
            ],
            "edges": [{"from": 0, "to": 1}, {"from": 1, "to": 2}],
        }, ensure_ascii=False))
        out = ds_vision.analyze_image_bytes(b"\x89PNG", frame=FRAME)
        self.assertEqual(len(out["nodes"]), 2)
        self.assertEqual([(e["from"], e["to"]) for e in out["edges"]], [(0, 1)])

if __name__ == "__main__":
    unittest.main()

class UnknownAndDomainTest(unittest.TestCase):
    def _norm(self, data):
        cfg = ds_vision.VisionConfig(api_key="", base_url="", model="m", timeout=1, source="none")
        return ds_vision._normalize(json.loads(json.dumps(data)), cfg=cfg,
                                    frame={"width": 1000, "height": 1000},
                                    elapsed_ms=1, usage=None)

    def test_blank_label_unknown_is_blank_not_text(self):
        out = self._norm({"isMap": True, "nodes": [
            {"x": 0.2, "y": 0.2, "label": "", "type": "unknown"},
            {"x": 0.5, "y": 0.2, "label": "未知", "type": "unknown"},
        ]})
        for n in out["nodes"]:
            self.assertTrue(n["unlabeledDot"])
            self.assertEqual(n["label"], "")
            self.assertEqual(n["type"], "unknown")
        self.assertEqual(out["unlabeledCount"], 2)

    def test_unknown_fierce_and_sly_are_distinct(self):
        out = self._norm({"isMap": True, "nodes": [
            {"x": 0.2, "y": 0.2, "label": "未知的凶戾"},
            {"x": 0.5, "y": 0.2, "label": "未知的诡秘"},
        ]})
        fierce, sly = out["nodes"]
        self.assertEqual(fierce["type"], "unknown_fierce")
        self.assertEqual(fierce["unknownKind"], "combat")
        self.assertFalse(fierce["unlabeledDot"])
        self.assertEqual(sly["type"], "unknown_sly")
        self.assertEqual(sly["unknownKind"], "event")
        self.assertFalse(sly["unlabeledDot"])

    def test_ideal_domain_marks_affected_nodes(self):
        out = self._norm({"isMap": True,
            "nodes": [
                {"x": 0.2, "y": 0.2, "label": "未知的凶戾"},
                {"x": 0.5, "y": 0.2, "label": "未知的诡秘"},
                {"x": 0.8, "y": 0.2, "label": "普通作战"},
            ],
            "idealDomain": {"present": True,
                            "source": {"x": 0.5, "y": 0.5},
                            "rangeCells": 3,
                            "affected": [0, 1],
                            "boundary": [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1},
                                         {"x": 0.9, "y": 0.9}]}})
        domain = out["idealDomain"]
        self.assertTrue(domain["present"])
        self.assertEqual(domain["affected"], [0, 1])
        self.assertEqual(domain["rangeCells"], 3)
        self.assertTrue(out["nodes"][0]["idealDomain"])
        self.assertTrue(out["nodes"][1]["idealDomain"])
        self.assertFalse(out["nodes"][2]["idealDomain"])
        self.assertEqual(len(domain["boundary"]), 3)

class IdealSourceTest(unittest.TestCase):
    def _norm(self, data):
        cfg = ds_vision.VisionConfig(api_key="", base_url="", model="m", timeout=1, source="none")
        return ds_vision._normalize(json.loads(json.dumps(data)), cfg=cfg,
                                    frame={"width": 1000, "height": 1000},
                                    elapsed_ms=1, usage=None)

    def test_ideal_source_node_without_range(self):
        out = self._norm({"isMap": True, "nodes": [
            {"x": 0.4, "y": 0.4, "label": "作战", "type": "combat_normal", "idealSource": True},
        ]})
        self.assertTrue(out["nodes"][0]["idealSource"])
        domain = out["idealDomain"]
        self.assertTrue(domain["present"])
        self.assertEqual(domain["source"], {"x": 0.4, "y": 0.4})
        self.assertEqual(domain["affected"], [])
        self.assertIn("仅识别到理想源", domain["note"])

    def test_blank_dot_cannot_be_ideal_source(self):
        out = self._norm({"isMap": True, "nodes": [
            {"x": 0.5, "y": 0.5, "label": "", "idealSource": True},
        ]})
        self.assertFalse(out["nodes"][0]["idealSource"])
        self.assertIsNone(out["idealDomain"])
        self.assertTrue(any("空白点标成理想源" in u for u in out["uncertain"]))

    def test_blank_domain_center_is_flagged(self):
        out = self._norm({"isMap": True,
            "nodes": [{"x": 0.5, "y": 0.5, "label": ""}],
            "idealDomain": {"present": True, "source": {"x": 0.5, "y": 0.5},
                            "affected": [], "boundary": []}})
        self.assertIsNone(out["idealDomain"]["source"])
        self.assertTrue(any("中心落在空白点" in u for u in out["uncertain"]))
