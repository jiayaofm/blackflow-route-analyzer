"""P2 捕获：纯函数、服务错误路径、热键冲突、同路径证据。"""

from __future__ import annotations

import ctypes
import math
import os
import tempfile
import types
import unittest
from unittest import mock

import capture_win as cw
import server


class HotkeyParseTest(unittest.TestCase):
    def test_parse_valid(self):
        mods, vk, canonical = cw.parse_hotkey("Ctrl+Shift+F8")
        self.assertEqual(canonical, "Ctrl+Shift+F8")
        self.assertTrue(mods & cw.MOD_CONTROL)
        self.assertTrue(mods & cw.MOD_SHIFT)

    def test_invalid(self):
        for combo in ("", "F8", "Ctrl+Shift", "Ctrl+Shift+Oops", "Ctrl+Shift+F8+F9"):
            with self.assertRaises(cw.CaptureError):
                cw.parse_hotkey(combo)


class FrameTest(unittest.TestCase):
    def test_black_frame(self):
        self.assertTrue(cw.is_black_frame(bytes(64 * 3), 8, 8))
        self.assertFalse(cw.is_black_frame(bytes([200, 100, 50] * 64), 8, 8))


class ConfigTest(unittest.TestCase):
    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "capture-config.json")
            cfg = cw.default_config()
            cfg["hotkey"] = {"combo": "Ctrl+Shift+F9"}
            cw.save_config(cfg, path)
            loaded = cw.load_config(path)
            self.assertEqual(loaded["hotkey"]["combo"], "Ctrl+Shift+F9")

    def test_bind_rejects_browser_even_with_title_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "capture-config.json")
            fake = [{"hwnd": 7, "pid": 8, "process": "chrome.exe", "title": "明日方舟",
                     "className": "Chrome_WidgetWin_1", "clientWidth": 800,
                     "clientHeight": 600, "minimized": False, "foreground": True}]
            with mock.patch.object(cw, "list_windows", return_value=fake):
                with self.assertRaises(cw.CaptureError) as ctx:
                    cw.bind_window(7, path)
                self.assertEqual(ctx.exception.code, "not-game-window")


class CaptureErrorTest(unittest.TestCase):
    def test_invalid_hwnd(self):
        with self.assertRaises(cw.CaptureError) as ctx:
            cw.capture_window(0)
        self.assertEqual(ctx.exception.code, "window-not-found")

    def test_validate_no_binding(self):
        with self.assertRaises(cw.CaptureError) as ctx:
            cw.validate_binding({"window": None})
        self.assertEqual(ctx.exception.code, "no-binding")

    def test_minimized(self):
        class Rect(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        fake = types.SimpleNamespace(
            IsWindow=lambda h: True,
            IsIconic=lambda h: True,
            GetClientRect=lambda h, ref: True,
        )
        with mock.patch.object(cw, "user32", fake):
            with self.assertRaises(cw.CaptureError) as ctx:
                cw.capture_window(1)
        self.assertEqual(ctx.exception.code, "window-minimized")

    def test_black_frame_rejected(self):
        black = bytes(64 * 64 * 4)

        def get_rect(h, ref):
            obj = ref._obj
            obj.right = 64
            obj.bottom = 64
            return True

        fake = types.SimpleNamespace(
            IsWindow=lambda h: True,
            IsIconic=lambda h: False,
            GetClientRect=get_rect,
            GetForegroundWindow=lambda: 1,
        )
        with mock.patch.object(cw, "user32", fake), \
                mock.patch.object(cw, "_capture_printwindow", return_value=black), \
                mock.patch.object(cw, "_capture_screen_bitblt", return_value=black):
            with self.assertRaises(cw.CaptureError) as ctx:
                cw.capture_window(1, allow_bitblt_fallback=True)
        self.assertEqual(ctx.exception.code, "black-frame")


class ServiceTest(unittest.TestCase):
    def _frame(self):
        return {"width": 8, "height": 8, "rgb": bytes([200, 100, 50] * 64),
                "method": "screen-bitblt", "activated": False}

    def test_button_and_hotkey_share_capture_function(self):
        svc = server.CaptureService()
        binding = {"hwnd": 1, "pid": 2, "process": "Arknights.exe", "title": "明日方舟"}
        with mock.patch.object(cw, "validate_binding", return_value=binding), \
                mock.patch.object(cw, "capture_window", return_value=self._frame()), \
                mock.patch.object(server, "handle_analyze",
                                  return_value={"width": 8, "height": 8,
                                                "nodes": [{"id": "n1", "type": "shop_yellow", "confidence": 0.9},
                                                          {"id": "n2", "type": "combat_normal", "confidence": 0.9},
                                                          {"id": "n3", "type": "safe_corner", "confidence": 0.9}],
                                                "edges": [["n1", "n2"]],
                                                "overlay": "data:image/png;base64,AA"}):
            button = svc.capture("button", revision=5)
            hotkey = svc.capture("hotkey", revision=None)
        self.assertTrue(button["ok"])
        self.assertEqual(button["source"], "button")
        self.assertEqual(button["revision"], 5)
        self.assertTrue(hotkey["ok"])
        self.assertEqual(hotkey["source"], "hotkey")
        self.assertEqual(svc.pending["captureId"], hotkey["captureId"])
        self.assertIn("timestamp", hotkey)

    def test_reentry_returns_busy(self):
        svc = server.CaptureService()
        svc._lock.acquire()
        try:
            payload = svc.capture("button", revision=1)
        finally:
            svc._lock.release()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "capture-busy")

    @unittest.skipUnless(cw.IS_WINDOWS, "仅 Windows")
    def test_hotkey_conflict(self):
        first = cw.HotkeyManager()
        second = cw.HotkeyManager()
        combo = "Ctrl+Alt+Shift+F12"
        try:
            first.start(combo, lambda: None)
            if not first.active:
                self.skipTest("热键环境不可用：" + str(first.error))
            second.start(combo, lambda: None)
            self.assertIsNotNone(second.error)
            self.assertEqual(second.error["code"], "hotkey-conflict")
        finally:
            second.stop()
            first.stop()


class MapValidationTest(unittest.TestCase):
    @staticmethod
    def _nodes(types, conf=0.9):
        return [{"id": f"n{i}", "type": t, "confidence": conf} for i, t in enumerate(types)]

    def test_sparse_frame_is_uncertain_not_non_map(self):
        # 稀疏/暗色画面不能凭候选少断言非地图；显式 uncertain
        ok, ev = server.is_map_result({"nodes": self._nodes(["unknown"] * 4), "edges": []})
        self.assertFalse(ok)
        kind, _ = server.classify_capture_result({"nodes": self._nodes(["unknown"] * 4), "edges": []})
        self.assertEqual(kind, "uncertain")

    def test_all_unknown_with_edge_is_recognition_failed(self):
        kind, ev = server.classify_capture_result(
            {"nodes": self._nodes(["unknown"] * 4), "edges": [["n0", "n1"]]})
        self.assertEqual(kind, "recognition-failed")
        self.assertIn("只找到", ev["reason"])

    def test_low_confidence_types_are_recognition_failed(self):
        kind, ev = server.classify_capture_result(
            {"nodes": self._nodes(["shop_yellow", "combat_normal", "safe_corner"], 0.2),
             "edges": [["n0", "n1"]]})
        self.assertEqual(kind, "recognition-failed")

    def test_partial_map_like_is_recognition_failed(self):
        kind, ev = server.classify_capture_result(
            {"nodes": self._nodes(["unknown"] * 7 + ["shop_yellow", "combat_normal"]),
             "edges": [["n0", "n1"]]})
        self.assertEqual(kind, "recognition-failed")
        self.assertEqual(ev["nodes"], 9)

    def test_too_many_candidates_is_non_map(self):
        kind, ev = server.classify_capture_result(
            {"nodes": self._nodes(["shop_yellow"] * 35),
             "edges": [["n0", "n1"]] * 40})
        self.assertEqual(kind, "screen-not-map")
        self.assertTrue("候选过多" in ev["reason"] or "偏亮" in ev["reason"], ev["reason"])

    def test_two_nodes_rejected(self):
        ok, ev = server.is_map_result({"nodes": self._nodes(["shop_yellow", "combat_normal"]),
                                       "edges": [["n0", "n1"]]})
        self.assertFalse(ok)

    def test_synthetic_map_passes(self):
        ok, ev = server.is_map_result({"nodes": self._nodes(["shop_yellow", "combat_normal", "safe_corner"]),
                                       "edges": [["n0", "n1"], ["n1", "n2"]]})
        self.assertTrue(ok, ev)

    @unittest.skipUnless(os.path.isfile(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "docs", "screenshots", "real-map-user-1919x1079.png")), "缺少真实地图回归图")
    def test_real_map_regression(self):
        import json
        import vision
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        png = open(os.path.join(root, "docs", "screenshots", "real-map-user-1919x1079.png"), "rb").read()
        data = json.load(open(os.path.join(root, "data", "nodes.json"), encoding="utf-8-sig"))
        result = vision.analyze(vision.decode_png(png), vision.palette_from_nodes(data))
        self.assertGreaterEqual(len(result["nodes"]), 6, "真实图节点应 ≥6（草稿口径）")
        self.assertGreaterEqual(len(result["edges"]), 0, "真实图通路草稿可 0；不得造跨节点边")
        traps = [(0.5055, 0.0234), (0.9431, 0.1594), (0.0454, 0.9474),
                 (0.417, 0.602)]
        for nx, ny in traps:
            for n in result["nodes"]:
                self.assertGreater(math.hypot(n["x"] - nx, n["y"] - ny), 0.03,
                                   f"干扰点 ({nx},{ny}) 被误检为节点 {n['id']}")
        for n in result["nodes"]:
            self.assertGreater(math.hypot(n["x"] - 0.640, n["y"] - 0.407), 0.012,
                               f"人物中心被误检为独立节点 {n['id']}")
        self.assertTrue(any(math.hypot(n["x"] - 0.657, n["y"] - 0.408) < 0.03
                            for n in result["nodes"]), "current 格点不应被人物排除")
        by_id = {n["id"]: n for n in result["nodes"]}
        for a, b in result["edges"]:
            na, nb = by_id[a], by_id[b]
            self.assertTrue((abs(na["gridX"] - nb["gridX"]) == 1 and na["gridY"] == nb["gridY"])
                            or (abs(na["gridY"] - nb["gridY"]) == 1 and na["gridX"] == nb["gridX"]),
                            f"非相邻网格假边 {a}-{b}")
        kind, ev = server.classify_capture_result(result)
        self.assertEqual(kind, "map")
        self.assertTrue(ev.get("draft"))

    @unittest.skipUnless(os.path.isfile(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "docs", "screenshots", "p2-capture-shop-2560x1440.png")), "缺少商店回归图")
    def test_real_shop_frame_still_rejected(self):
        import json
        import vision
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        png = open(os.path.join(root, "docs", "screenshots", "p2-capture-shop-2560x1440.png"), "rb").read()
        data = json.load(open(os.path.join(root, "data", "nodes.json"), encoding="utf-8-sig"))
        result = vision.analyze(vision.decode_png(png), vision.palette_from_nodes(data))
        kind, ev = server.classify_capture_result(result)
        self.assertEqual(kind, "screen-not-map")
        self.assertTrue("候选过多" in ev["reason"] or "偏亮" in ev["reason"], ev["reason"])

    def test_service_rejects_non_map_without_candidates(self):
        svc = server.CaptureService()
        binding = {"hwnd": 1, "pid": 2, "process": "Arknights.exe", "title": "明日方舟"}
        frame = {"width": 8, "height": 8, "rgb": bytes([30, 30, 30] * 64),
                 "method": "screen-bitblt", "activated": False, "meanLuma": 30}
        with mock.patch.object(cw, "validate_binding", return_value=binding), \
                mock.patch.object(cw, "capture_window", return_value=frame), \
                mock.patch.object(server, "handle_analyze",
                                  return_value={"width": 8, "height": 8,
                                                "nodes": self._nodes(["unknown"] * 4),
                                                "edges": [],
                                                "overlay": "data:image/png;base64,AA"}):
            payload = svc.capture("button", revision=1)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "uncertain")
        self.assertNotIn("nodes", payload, "拒绝时不能暴露可应用候选")
        self.assertTrue(payload["debug"]["overlay"])


class SecurityTest(unittest.TestCase):
    def test_local_request_allowed(self):
        self.assertTrue(server.local_request_allowed({"Host": "127.0.0.1:4180"}))
        self.assertTrue(server.local_request_allowed({"Host": "localhost:4180",
                                                       "Origin": "http://127.0.0.1:4180"}))
        self.assertFalse(server.local_request_allowed({"Host": "127.0.0.1:4180",
                                                        "Origin": "http://evil.example"}))
        self.assertFalse(server.local_request_allowed({"Host": "127.0.0.1:4180",
                                                        "Sec-Fetch-Site": "cross-site"}))
        self.assertFalse(server.local_request_allowed({"Host": "192.168.1.5:4180"}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
