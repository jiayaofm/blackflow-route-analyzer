"""handle_qwen 的 provider 分发契约：DeepSeek 走线上适配器，本地仍走 qwen_vision。"""

from __future__ import annotations

import base64
import json
import unittest
from unittest import mock

import server


def _payload(provider: str) -> dict:
    blob = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii")
    return {"imageBase64": blob, "provider": provider,
            "frame": {"width": 1920, "height": 1080}}


class HandleQwenDispatchTest(unittest.TestCase):
    def test_local_provider_calls_qwen(self):
        sentinel = {"source": "qwen-local", "nodes": []}
        with mock.patch.object(server.qwen_vision, "analyze_image_bytes", return_value=sentinel) as call:
            out = server.handle_qwen(_payload("local"))
        self.assertEqual(out, sentinel)
        self.assertEqual(call.call_count, 1)

    def test_deepseek_provider_calls_ds_vision_with_frame(self):
        sentinel = {"source": "deepseek-online", "nodes": []}
        with mock.patch.object(server.ds_vision, "analyze_image_bytes", return_value=sentinel) as call:
            out = server.handle_qwen(_payload("deepseek"))
        self.assertEqual(out, sentinel)
        kwargs = call.call_args.kwargs
        self.assertEqual(kwargs["frame"]["width"], 1920)
        self.assertEqual(kwargs["frame"]["height"], 1080)

    def test_no_key_maps_to_503_with_code(self):
        err = server.ds_vision.VisionApiError("no-key", "未配置 DeepSeek API Key")
        with mock.patch.object(server.ds_vision, "analyze_image_bytes", side_effect=err):
            with self.assertRaises(server.ApiError) as ctx:
                server.handle_qwen(_payload("deepseek"))
        self.assertEqual(ctx.exception.status, 503)
        body = json.loads(str(ctx.exception))
        self.assertEqual(body["code"], "no-key")
        self.assertNotIn("sk-", str(ctx.exception))

    def test_timeout_maps_to_422(self):
        err = server.ds_vision.VisionApiError("timeout", "DeepSeek 请求超时")
        with mock.patch.object(server.ds_vision, "analyze_image_bytes", side_effect=err):
            with self.assertRaises(server.ApiError) as ctx:
                server.handle_qwen(_payload("deepseek"))
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(json.loads(str(ctx.exception))["code"], "timeout")

    def test_unknown_provider_rejected(self):
        with self.assertRaises(server.ApiError) as ctx:
            server.handle_qwen(_payload("openai"))
        self.assertEqual(ctx.exception.status, 400)


if __name__ == "__main__":
    unittest.main()
