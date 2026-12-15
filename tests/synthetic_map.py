"""测试用合成截图生成器（纯标准库）。

它把「地图 → 截图」这条链路画出来，用来给 vision.py 提供**有真值**的识别样本：
深色背景 + 细网格 + 连线 + 彩色圆形节点 + 节点下方的标签条。
真实游戏截图另需标定（见 README），这里只保证算法在受控样本上可回归。
"""

from __future__ import annotations

import os
import sys
from typing import Iterable, List, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import vision  # noqa: E402

BG = (14, 19, 25)
GRID = (28, 36, 48)
EDGE = (58, 70, 86)
LABEL = (125, 135, 152)
WHITE = (235, 240, 248)


def _fill_rect(img: "vision.Image", x0: int, y0: int, x1: int, y1: int, color: Tuple[int, int, int]) -> None:
    r, g, b = color
    w, h, rgb = img.width, img.height, img.rgb
    for y in range(max(0, y0), min(h, y1)):
        for x in range(max(0, x0), min(w, x1)):
            i = (y * w + x) * 3
            rgb[i], rgb[i + 1], rgb[i + 2] = r, g, b


def _fill_circle(img: "vision.Image", cx: float, cy: float, radius: float, color: Tuple[int, int, int]) -> None:
    r, g, b = color
    w, h, rgb = img.width, img.height, img.rgb
    r2 = radius * radius
    for y in range(max(0, int(cy - radius)), min(h, int(cy + radius) + 1)):
        dy = y - cy
        for x in range(max(0, int(cx - radius)), min(w, int(cx + radius) + 1)):
            dx = x - cx
            if dx * dx + dy * dy <= r2:
                i = (y * w + x) * 3
                rgb[i], rgb[i + 1], rgb[i + 2] = r, g, b


def _draw_line(img: "vision.Image", x1: float, y1: float, x2: float, y2: float, color: Tuple[int, int, int], width: int = 2) -> None:
    steps = int(max(abs(x2 - x1), abs(y2 - y1))) + 1
    for s in range(steps):
        t = s / (steps - 1)
        x = int(round(x1 + (x2 - x1) * t))
        y = int(round(y1 + (y2 - y1) * t))
        half = width // 2
        _fill_rect(img, x - half, y - half, x - half + width, y - half + width, color)


def render(
    width: int,
    height: int,
    nodes: Sequence[Tuple[float, float, str]],
    edges: Sequence[Tuple[int, int]],
    colors: dict,
    *,
    radius: int = 18,
    labels: bool = True,
    grid: bool = True,
) -> "vision.Image":
    """``nodes`` 为 ``[(x, y, type_id)]``（像素坐标），``edges`` 为节点下标对。"""
    img = vision.new_image(width, height, BG)
    if grid:
        for x in range(0, width, 48):
            _fill_rect(img, x, 0, x + 1, height, GRID)
        for y in range(0, height, 48):
            _fill_rect(img, 0, y, width, y + 1, GRID)

    for a, b in edges:
        if a >= len(nodes) or b >= len(nodes):
            continue
        x1, y1, _ = nodes[a]
        x2, y2, _ = nodes[b]
        _draw_line(img, x1, y1, x2, y2, EDGE, width=2)

    for (x, y, type_id) in nodes:
        hex_color = colors.get(type_id, "#8a93a6")
        rgb = vision._hex_to_rgb(hex_color) or (138, 147, 166)
        _fill_circle(img, x, y, radius, rgb)
        _fill_circle(img, x, y, max(3.0, radius * 0.42), (24, 30, 40))
        if labels:
            _fill_rect(img, int(x) - 32, int(y) + radius + 10, int(x) + 32, int(y) + radius + 22, LABEL)
            _fill_rect(img, int(x) - 20, int(y) + radius + 14, int(x) + 20, int(y) + radius + 18, WHITE)
    return img


def render_png(*args, **kwargs) -> bytes:
    return vision.encode_png(render(*args, **kwargs))


def sample_palette() -> List[dict]:
    """与 data/nodes.json 一致的类型颜色（供合成样本使用）。"""
    import json

    with open(os.path.join(ROOT, "data", "nodes.json"), "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return vision.palette_from_nodes(data)


def all_colors() -> dict:
    """包含 unknown 在内的全部类型颜色：{type_id: "#rrggbb"}。"""
    import json

    with open(os.path.join(ROOT, "data", "nodes.json"), "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {t["id"]: t["color"] for t in data["types"]}


def sample_layout(width: int = 640, height: int = 420):
    """一张确定的 6 节点小图：位置、类型、边都写死，便于断言。"""
    nodes = [
        (70.0, 210.0, "safe_corner"),
        (200.0, 110.0, "shop_yellow"),
        (200.0, 310.0, "resident"),
        (350.0, 210.0, "unknown"),
        (500.0, 110.0, "lost_wonderland"),
        (570.0, 240.0, "boss_exit"),
    ]
    edges = [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 5)]
    return nodes, edges


if __name__ == "__main__":  # pragma: no cover - 生成一张演示截图
    out_dir = os.path.join(ROOT, "docs", "samples")
    os.makedirs(out_dir, exist_ok=True)
    colors = all_colors()
    nodes, edges = sample_layout()
    nodes = [(x * 2, y * 2, t) for (x, y, t) in nodes]
    png = render_png(1280, 840, nodes, edges, colors, radius=36)
    path = os.path.join(out_dir, "sample-map-1280x840.png")
    with open(path, "wb") as fh:
        fh.write(png)
    print(path, len(png), "bytes")
