"""vision.py 的单元测试：PNG 解码 + 节点/连线检测 + 颜色分类。

测试用的是 tests/synthetic_map.py 生成的合成截图（有精确真值），
真实游戏截图还需要按分辨率/UI 缩放在 README 里说明的范围内标定。
"""

import os
import struct
import sys
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.dirname(os.path.abspath(__file__))
for _path in (ROOT, TESTS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import vision  # noqa: E402
import synthetic_map as sm  # noqa: E402


# ---------------------------------------------------------------------------
# 构造 PNG 的小工具（覆盖真实截图会用到的过滤/颜色类型）
# ---------------------------------------------------------------------------


def _chunk(tag, payload):
    return (
        struct.pack(">I", len(payload))
        + tag
        + payload
        + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    )


def _filter_rows(raw, width, bpp, ftype):
    stride = width * bpp
    height = len(raw) // stride
    out = bytearray()
    prev = bytearray(stride)
    for y in range(height):
        line = raw[y * stride:(y + 1) * stride]
        out.append(ftype)
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ftype == 0:
                v = line[i]
            elif ftype == 1:
                v = line[i] - a
            elif ftype == 2:
                v = line[i] - b
            elif ftype == 3:
                v = line[i] - ((a + b) >> 1)
            elif ftype == 4:
                v = line[i] - vision._paeth(a, b, c)
            else:
                raise ValueError(ftype)
            out.append(v & 0xFF)
        prev = line
    return bytes(out)


def build_png(width, height, raw, color_type=2, bpp=3, ftype=0, palette=None, depth=8, interlace=0):
    raw_rows = _filter_rows(raw, width, bpp, ftype) if depth == 8 else raw
    ihdr = struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, interlace)
    parts = [vision.PNG_SIG, _chunk(b"IHDR", ihdr)]
    if palette:
        parts.append(_chunk(b"PLTE", palette))
    parts.append(_chunk(b"IDAT", zlib.compress(raw_rows)))
    parts.append(_chunk(b"IEND", b""))
    return b"".join(parts)


def gradient_rgb(width, height):
    raw = bytearray()
    for y in range(height):
        for x in range(width):
            raw += bytes(((x * 7) % 256, (y * 11) % 256, (x + y) % 256))
    return bytes(raw)


# ---------------------------------------------------------------------------
# PNG 解码
# ---------------------------------------------------------------------------


class PngDecodeTest(unittest.TestCase):
    def test_roundtrip_via_encoder(self):
        img = sm.render(96, 64, [(20, 20, "safe_corner"), (70, 40, "resident")], [(0, 1)],
                        sm.all_colors(), radius=8, labels=False, grid=False)
        decoded = vision.decode_png(vision.encode_png(img))
        self.assertEqual((decoded.width, decoded.height), (96, 64))
        for x, y in ((0, 0), (20, 20), (70, 40), (95, 63)):
            self.assertEqual(decoded.pixel(x, y), img.pixel(x, y))

    def test_all_filter_types(self):
        w, h = 17, 11
        raw = gradient_rgb(w, h)
        for ftype in range(5):
            png = build_png(w, h, raw, ftype=ftype)
            img = vision.decode_png(png)
            self.assertEqual(bytes(img.rgb), raw, f"filter {ftype}")

    def test_rgba(self):
        w, h = 4, 3
        src = bytearray()
        for i in range(w * h):
            src += bytes((i * 10 % 256, 255 - i, i * 3 % 256, 128))
        img = vision.decode_png(build_png(w, h, bytes(src), color_type=6, bpp=4))
        self.assertEqual(img.width, w)
        for i in range(w * h):
            self.assertEqual(
                img.pixel(i % w, i // w),
                (src[i * 4], src[i * 4 + 1], src[i * 4 + 2]),
            )

    def test_palette(self):
        w, h = 3, 2
        palette = bytes((255, 0, 0, 0, 255, 0, 0, 0, 255))
        src = bytes((0, 1, 2, 2, 1, 0))
        img = vision.decode_png(build_png(w, h, src, color_type=3, bpp=1, palette=palette))
        self.assertEqual(img.pixel(0, 0), (255, 0, 0))
        self.assertEqual(img.pixel(1, 0), (0, 255, 0))
        self.assertEqual(img.pixel(2, 0), (0, 0, 255))
        self.assertEqual(img.pixel(0, 1), (0, 0, 255))

    def test_rejects_unsupported_inputs(self):
        with self.assertRaises(vision.VisionError):
            vision.decode_png(b"GIF89a")
        with self.assertRaises(vision.VisionError):
            vision.decode_png(build_png(2, 2, b"\x00" * 12, depth=16))
        with self.assertRaises(vision.VisionError):
            vision.decode_png(build_png(2, 2, bytes(12), interlace=1))

    def test_encode_rejects_bad_buffer(self):
        with self.assertRaises(vision.VisionError):
            vision.Image(2, 2, bytearray(3))


# ---------------------------------------------------------------------------
# 节点 / 连线检测
# ---------------------------------------------------------------------------


class DetectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.palette = sm.sample_palette()
        cls.colors = sm.all_colors()
        cls.nodes, cls.edges = sm.sample_layout()
        cls.image = sm.render(640, 420, cls.nodes, cls.edges, cls.colors, radius=18)
        cls.result = vision.analyze(cls.image, cls.palette)

    def _by_position(self, result):
        """把识别结果按"离哪个真值节点最近"重新映射到真值下标。"""
        mapping = {}
        for node in result["nodes"]:
            px, py = node["x"] * 640, node["y"] * 420
            index = min(
                range(len(self.nodes)),
                key=lambda k: (px - self.nodes[k][0]) ** 2 + (py - self.nodes[k][1]) ** 2,
            )
            mapping[node["id"]] = index
        return mapping

    def test_node_count_and_positions(self):
        self.assertEqual(len(self.result["nodes"]), len(self.nodes))
        mapping = self._by_position(self.result)
        self.assertEqual(sorted(mapping.values()), list(range(len(self.nodes))))
        for node in self.result["nodes"]:
            ex, ey, _ = self.nodes[mapping[node["id"]]]
            self.assertAlmostEqual(node["x"] * 640, ex, delta=2.5)
            self.assertAlmostEqual(node["y"] * 420, ey, delta=2.5)

    def test_edge_set_matches_ground_truth(self):
        mapping = self._by_position(self.result)
        got = {tuple(sorted((mapping[a], mapping[b]))) for a, b in self.result["edges"]}
        want = {tuple(sorted((a, b))) for a, b in self.edges}
        self.assertEqual(got, want)

    def test_types_classified(self):
        mapping = self._by_position(self.result)
        for node in self.result["nodes"]:
            expected = self.nodes[mapping[node["id"]]][2]
            self.assertEqual(node["type"], expected, f"{node['id']} 期望 {expected}")
            if expected != "unknown":
                self.assertGreaterEqual(node["confidence"], 0.9)

    def test_coordinates_normalized(self):
        for node in self.result["nodes"]:
            self.assertTrue(0.0 < node["x"] < 1.0)
            self.assertTrue(0.0 < node["y"] < 1.0)
            self.assertLessEqual(node["confidence"], 1.0)

    def test_overlay_is_decodable_png(self):
        overlay = vision.decode_png(self.result["overlay"])
        self.assertEqual(overlay.width, self.result["analysisWidth"])
        self.assertEqual(overlay.height, self.result["analysisHeight"])

    def test_deterministic(self):
        again = vision.analyze(self.image, self.palette)
        self.assertEqual(again["nodes"], self.result["nodes"])
        self.assertEqual(again["edges"], self.result["edges"])


class RobustnessTest(unittest.TestCase):
    def setUp(self):
        self.palette = sm.sample_palette()
        self.colors = sm.all_colors()

    def test_no_edges_when_no_lines(self):
        nodes = [(80, 100, "safe_corner"), (250, 100, "resident"), (420, 100, "shop_yellow")]
        image = sm.render(560, 260, nodes, [], self.colors, radius=18)
        result = vision.analyze(image, self.palette)
        self.assertEqual(len(result["nodes"]), 3)
        self.assertEqual(result["edges"], [])

    def test_collinear_node_blocks_shortcut(self):
        """A—B—C 三点共线：不能把 A—C 判成直连。"""
        nodes = [(70, 120, "safe_corner"), (320, 120, "resident"), (570, 120, "shop_yellow")]
        image = sm.render(640, 260, nodes, [(0, 1), (1, 2)], self.colors, radius=18)
        result = vision.analyze(image, self.palette)
        by_pos = {}
        for node in result["nodes"]:
            px = node["x"] * 640
            by_pos[node["id"]] = min(range(3), key=lambda k: abs(px - nodes[k][0]))
        pairs = {tuple(sorted((by_pos[a], by_pos[b]))) for a, b in result["edges"]}
        self.assertIn((0, 1), pairs)
        self.assertIn((1, 2), pairs)
        self.assertNotIn((0, 2), pairs)

    def test_large_image_downscaled(self):
        nodes, edges = sm.sample_layout()
        nodes = [(x * 2, y * 2, t) for x, y, t in nodes]
        image = sm.render(1280, 840, nodes, edges, self.colors, radius=36)
        result = vision.analyze(image, self.palette)
        self.assertEqual(result["scale"], 2.0)
        self.assertEqual(len(result["nodes"]), 6)
        self.assertEqual(len(result["edges"]), 6)

    def test_blank_image_raises(self):
        image = vision.new_image(320, 240, (14, 19, 25))
        with self.assertRaises(vision.VisionError):
            vision.analyze(image, self.palette)

    def test_analyze_png_entry(self):
        png = sm.render_png(640, 420, *sm.sample_layout(), self.colors, radius=18)
        result = vision.analyze_png(png, self.palette)
        self.assertEqual(len(result["nodes"]), 6)
        self.assertEqual(result["stats"]["edges"], 6)


class PaletteTest(unittest.TestCase):
    def test_palette_excludes_unknown(self):
        import json

        with open(os.path.join(ROOT, "data", "nodes.json"), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        palette = vision.palette_from_nodes(data)
        expected = [t for t in data["types"] if t["id"] not in ("unknown", "forest_empty", "expedition") and not t.get("legacy_ambiguous")]
        self.assertEqual({p["id"] for p in palette}, {t["id"] for t in expected})
        self.assertEqual(len(palette), len(expected))
        self.assertNotIn("unknown", {p["id"] for p in palette})
        for entry in palette:
            self.assertTrue(entry["color"].startswith("#"))


class VisionPurityTest(unittest.TestCase):
    def test_vision_has_no_file_io(self):
        """vision.py 保持纯内核：不读文件、不联网，图片数据由调用方传入。"""
        with open(os.path.join(ROOT, "vision.py"), "r", encoding="utf-8") as fh:
            source = fh.read()
        for banned in ("import json", "open(", "import os", "pathlib", "urllib", "socket", "requests"):
            self.assertNotIn(banned, source, f"vision.py 不应出现 {banned!r}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
