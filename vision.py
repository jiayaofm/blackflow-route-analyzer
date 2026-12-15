"""黑流树海路线分析器 · 截图识别（P1 第一阶段，纯标准库）。

能力范围（刻意保守）：

* **PNG 解码**：8 位、非隔行，支持灰度 / 灰度+Alpha / RGB / RGBA / 调色板（P1 只吃 PNG）
* **节点检测**：亮度二值化 → 形态学腐蚀（去掉细连线）→ 连通域 → 圆形度 / 填充度筛选
* **连线检测**：对候选节点两两做"线段对比度采样"，并排除穿过第三个节点的伪连线
* **类型猜测**：取节点内部高饱和像素的平均色，与 nodes.json 里的类型颜色做最近邻；
  置信度不足一律返回 ``unknown``，交给人工校正（计划书 §6「人工校正优先于全自动」）

不做的事：不依赖 OpenCV / numpy / PIL，不联网；不做 OCR（P1 后续再接文字层）。
真实截图的标定（UI 缩放、裁剪、图标模板）需要真实样本，见 README「已知限制」。
"""

from __future__ import annotations

import math
import struct
import time
import zlib
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import mapfit

PNG_SIG = b"\x89PNG\r\n\x1a\n"

#: 分析用最大边长（超过则最近邻缩小，原始坐标再按比例还原）
MAX_ANALYSIS_DIM = 640

#: 连通域参数（相对边长的比例，避免写死像素值）
MIN_SIDE_RATIO = 0.012
MAX_SIDE_RATIO = 0.17

#: 腐蚀次数（5×5 等效两次 3×3），用于断开 1–3 px 的细连线
ERODE_PASSES = 2

#: 候选筛选
MIN_FILL_RATIO = 0.42
MIN_CIRCULARITY = 0.58
MIN_ASPECT = 0.62
MAX_ASPECT = 1.62

#: 连线判定
EDGE_SKIP_FRAC = 0.30
EDGE_MIN_CONTRAST = 14
EDGE_MIN_LUM = 32
EDGE_SIDE_OFFSET = 4
EDGE_MIN_COVERAGE = 0.80

#: 真实截图回退：低尺度识别不足时，用更高分辨率找辉光图标
GLOW_ANALYSIS_DIM = 960
GLOW_VAL_MIN = 100
GLOW_SAT_MIN = 25
GLOW_WHITE_VAL = 170
GLOW_MIN_BOX = 6
GLOW_MAX_BOX = 42
GLOW_MIN_AREA = 25
GLOW_MIN_FILL = 0.40
GLOW_MIN_CIRC = 0.40
GLOW_CLUSTER_DIST = 34.0
GLOW_EDGE_MAX_DIST = 170.0
GLOW_EDGE_MIN_DIST = 22.0
GLOW_EDGE_SIDE = 5
GLOW_EDGE_CONTRAST = 8
GLOW_EDGE_SKIP = 0.15
GLOW_EDGE_COVERAGE = 0.45
GLOW_EDGE_BLOCK_DIST = 10.0

#: 类型颜色匹配
RING_SAMPLE_RATIO = 0.75
COLOR_MIN_SATURATION = 18
COLOR_MIN_LUM = 55
COLOR_MATCH_DISTANCE = 90.0
COLOR_MIN_CONFIDENCE = 0.55


class VisionError(Exception):
    """截图无法识别时抛出的可预期错误。"""


# ---------------------------------------------------------------------------
# 图像容器 / 编解码
# ---------------------------------------------------------------------------


class Image:
    """8 位 RGB 图像，``rgb`` 为 ``width*height*3`` 的 bytearray。"""

    __slots__ = ("width", "height", "rgb")

    def __init__(self, width: int, height: int, rgb: bytearray) -> None:
        if width <= 0 or height <= 0:
            raise VisionError("图像尺寸无效")
        if len(rgb) != width * height * 3:
            raise VisionError("RGB 缓冲区长度与尺寸不符")
        self.width = width
        self.height = height
        self.rgb = rgb

    def pixel(self, x: int, y: int) -> Tuple[int, int, int]:
        i = (y * self.width + x) * 3
        return self.rgb[i], self.rgb[i + 1], self.rgb[i + 2]

    def copy(self) -> "Image":
        return Image(self.width, self.height, bytearray(self.rgb))

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"Image({self.width}x{self.height})"


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png(data: bytes) -> Image:
    """解析 PNG。只支持 8 位、非隔行；其它情况抛 VisionError。"""
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(PNG_SIG):
        raise VisionError("不是 PNG 图片（P1 目前只接受 PNG 截图）")
    pos = len(PNG_SIG)
    idat: List[bytes] = []
    palette = b""
    width = height = depth = color_type = interlace = -1
    saw_ihdr = False
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            if len(body) != 13:
                raise VisionError("IHDR 长度异常")
            width, height, depth, color_type, _comp, _filter, interlace = struct.unpack(">IIBBBBB", body)
            saw_ihdr = True
        elif tag == b"PLTE":
            palette = body
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
    if not saw_ihdr:
        raise VisionError("PNG 缺少 IHDR")
    if width <= 0 or height <= 0:
        raise VisionError("PNG 尺寸无效")
    if depth != 8:
        raise VisionError(f"只支持 8 位 PNG（当前 {depth} 位）")
    if interlace != 0:
        raise VisionError("不支持隔行（Adam7）PNG")
    if color_type not in (0, 2, 3, 4, 6):
        raise VisionError(f"不支持的 PNG 颜色类型 {color_type}")
    if not idat:
        raise VisionError("PNG 缺少图像数据")
    if color_type == 3 and not palette:
        raise VisionError("调色板 PNG 缺少 PLTE")

    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    stride = width * channels
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise VisionError(f"PNG 数据解压失败：{exc}")
    if len(raw) < (stride + 1) * height:
        raise VisionError("PNG 像素数据不完整")

    out = bytearray(stride * height)
    prev = bytearray(stride)
    src = 0
    for y in range(height):
        ftype = raw[src]
        src += 1
        line = bytearray(raw[src:src + stride])
        src += stride
        if ftype == 0:
            pass
        elif ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                upleft = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 0xFF
        else:
            raise VisionError(f"未知的 PNG 行过滤类型 {ftype}")
        out[y * stride:(y + 1) * stride] = line
        prev = line

    rgb = bytearray(width * height * 3)
    if color_type == 2:
        rgb[:] = out
    elif color_type == 6:
        for i in range(width * height):
            j = i * 4
            k = i * 3
            rgb[k] = out[j]
            rgb[k + 1] = out[j + 1]
            rgb[k + 2] = out[j + 2]
    elif color_type == 0:
        for i in range(width * height):
            v = out[i]
            k = i * 3
            rgb[k] = rgb[k + 1] = rgb[k + 2] = v
    elif color_type == 4:
        for i in range(width * height):
            v = out[i * 2]
            k = i * 3
            rgb[k] = rgb[k + 1] = rgb[k + 2] = v
    else:  # 调色板
        for i in range(width * height):
            idx = out[i] * 3
            if idx + 2 >= len(palette):
                raise VisionError("调色板索引越界")
            k = i * 3
            rgb[k] = palette[idx]
            rgb[k + 1] = palette[idx + 1]
            rgb[k + 2] = palette[idx + 2]
    return Image(width, height, rgb)


def encode_png(image: Image, level: int = 6) -> bytes:
    """把 Image 编码成 8 位 RGB PNG（用于识别结果叠加图与测试素材）。"""
    w, h = image.width, image.height
    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += image.rgb[y * stride:(y + 1) * stride]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        PNG_SIG
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), level))
        + chunk(b"IEND", b"")
    )


def new_image(width: int, height: int, color: Tuple[int, int, int] = (0, 0, 0)) -> Image:
    r, g, b = color
    return Image(width, height, bytearray(bytes((r, g, b)) * (width * height)))


# ---------------------------------------------------------------------------
# 基础处理
# ---------------------------------------------------------------------------


def _luminance(rgb: bytearray, count: int) -> bytearray:
    lum = bytearray(count)
    for i in range(count):
        j = i * 3
        lum[i] = (rgb[j] * 299 + rgb[j + 1] * 587 + rgb[j + 2] * 114) // 1000
    return lum


def _otsu(lum: bytearray) -> int:
    hist = [0] * 256
    for v in lum:
        hist[v] += 1
    total = len(lum)
    sum_all = sum(i * hist[i] for i in range(256))
    sum_b = 0
    w_b = 0
    best = 0
    best_var = -1.0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var = var
            best = t
    return best


def _downscale(image: Image, max_dim: int) -> Tuple[Image, float]:
    w, h = image.width, image.height
    longest = max(w, h)
    if longest <= max_dim:
        return image, 1.0
    factor = max_dim / longest
    nw = max(1, int(round(w * factor)))
    nh = max(1, int(round(h * factor)))
    out = bytearray(nw * nh * 3)
    src = image.rgb
    for y in range(nh):
        sy = min(h - 1, int(y * h / nh))
        srow = sy * w * 3
        drow = y * nw * 3
        for x in range(nw):
            sx = min(w - 1, int(x * w / nw))
            si = srow + sx * 3
            di = drow + x * 3
            out[di] = src[si]
            out[di + 1] = src[si + 1]
            out[di + 2] = src[si + 2]
    return Image(nw, nh, out), w / nw


def _erode(mask: bytearray, w: int, h: int, passes: int) -> bytearray:
    """3×3 腐蚀（4 邻域全为 1 才保留），跑 passes 次。"""
    cur = mask
    for _ in range(passes):
        nxt = bytearray(w * h)
        for y in range(1, h - 1):
            row = y * w
            for x in range(1, w - 1):
                i = row + x
                if cur[i] and cur[i - 1] and cur[i + 1] and cur[i - w] and cur[i + w]:
                    nxt[i] = 1
        cur = nxt
    return cur


def _components(mask: bytearray, w: int, h: int) -> List[Dict[str, float]]:
    """8 邻域连通域统计。"""
    seen = bytearray(w * h)
    out: List[Dict[str, float]] = []
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        area = 0
        sumx = sumy = 0
        minx, maxx, miny, maxy = w, -1, h, -1
        while stack:
            i = stack.pop()
            y, x = divmod(i, w)
            area += 1
            sumx += x
            sumy += y
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y
            y0, y1 = (y - 1, y + 1)
            for yy in (y0, y, y1):
                if yy < 0 or yy >= h:
                    continue
                base = yy * w
                for xx in (x - 1, x, x + 1):
                    if xx < 0 or xx >= w:
                        continue
                    j = base + xx
                    if mask[j] and not seen[j]:
                        seen[j] = 1
                        stack.append(j)
        out.append(
            {
                "area": area,
                "cx": sumx / area,
                "cy": sumy / area,
                "minx": minx,
                "maxx": maxx,
                "miny": miny,
                "maxy": maxy,
            }
        )
    return out


def _estimate_radius_from_bbox(bw: int, bh: int) -> float:
    """用腐蚀后的包围盒估算真实半径（补回腐蚀收缩的像素）。"""
    return max(2.0, max(bw, bh) / 2.0 + ERODE_PASSES)


# ---------------------------------------------------------------------------
# 连线检测
# ---------------------------------------------------------------------------


def _lum_at(lum: bytearray, w: int, h: int, x: float, y: float) -> int:
    xi = int(round(x))
    yi = int(round(y))
    if xi < 0 or yi < 0 or xi >= w or yi >= h:
        return 0
    return lum[yi * w + xi]


def _lum_max3(lum: bytearray, w: int, h: int, x: float, y: float) -> int:
    """3×3 邻域最大亮度：抗「缩放后细线变成 1px 虚线」的采样丢点。"""
    xi = int(round(x))
    yi = int(round(y))
    if xi < 0 or yi < 0 or xi >= w or yi >= h:
        return 0
    best = 0
    y0 = yi - 1 if yi > 0 else yi
    y1 = yi + 1 if yi + 1 < h else yi
    x0 = xi - 1 if xi > 0 else xi
    x1 = xi + 1 if xi + 1 < w else xi
    for yy in range(y0, y1 + 1):
        base = yy * w
        for xx in range(x0, x1 + 1):
            v = lum[base + xx]
            if v > best:
                best = v
    return best


def _point_segment_distance(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    length_sq = dx * dx + dy * dy
    if length_sq <= 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / length_sq
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _line_contrast(
    lum: bytearray,
    w: int,
    h: int,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    skip_frac: float = EDGE_SKIP_FRAC,
) -> float:
    """沿线段中段采样，返回"比垂直两侧明显更亮"的比例。"""
    dx = x2 - x1
    dy = y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 4:
        return 0.0
    nx = -dy / dist * EDGE_SIDE_OFFSET
    ny = dx / dist * EDGE_SIDE_OFFSET
    samples = max(12, min(160, int(dist * 0.6)))
    hits = 0
    for k in range(samples):
        t = skip_frac + (1.0 - 2.0 * skip_frac) * (k / (samples - 1)) if samples > 1 else 0.5
        px = x1 + dx * t
        py = y1 + dy * t
        center = _lum_max3(lum, w, h, px, py)
        if center < EDGE_MIN_LUM:
            continue
        side = (_lum_at(lum, w, h, px + nx, py + ny) + _lum_at(lum, w, h, px - nx, py - ny)) / 2
        if center - side >= EDGE_MIN_CONTRAST:
            hits += 1
    return hits / samples


# ---------------------------------------------------------------------------
# 类型颜色匹配
# ---------------------------------------------------------------------------


def _hex_to_rgb(value: str) -> Optional[Tuple[int, int, int]]:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        return None


def _dominant_color(image: Image, cx: float, cy: float, radius: float) -> Optional[Tuple[int, int, int]]:
    """节点内部高饱和像素的平均色（跳过接近黑色的底）。"""
    r = max(3.0, radius * RING_SAMPLE_RATIO)
    x0 = max(0, int(cx - r))
    x1 = min(image.width - 1, int(cx + r))
    y0 = max(0, int(cy - r))
    y1 = min(image.height - 1, int(cy + r))
    r2 = r * r
    acc_r = acc_g = acc_b = 0
    count = 0
    rgb = image.rgb
    w = image.width
    for y in range(y0, y1 + 1):
        dy = y - cy
        row = y * w
        for x in range(x0, x1 + 1):
            dx = x - cx
            if dx * dx + dy * dy > r2:
                continue
            i = (row + x) * 3
            cr = rgb[i]
            cg = rgb[i + 1]
            cb = rgb[i + 2]
            mx = max(cr, cg, cb)
            mn = min(cr, cg, cb)
            if mx - mn < COLOR_MIN_SATURATION:
                continue
            if (cr * 299 + cg * 587 + cb * 114) // 1000 < COLOR_MIN_LUM:
                continue
            acc_r += cr
            acc_g += cg
            acc_b += cb
            count += 1
    if count < 8:
        return None
    return acc_r // count, acc_g // count, acc_b // count


def _match_type(
    color: Optional[Tuple[int, int, int]],
    palette: Sequence[Dict[str, Any]],
) -> Tuple[str, float]:
    if not color or not palette:
        return "unknown", 0.0
    best_id = "unknown"
    best_dist = 1e9
    for entry in palette:
        rgb = _hex_to_rgb(entry.get("color", ""))
        if not rgb:
            continue
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(color, rgb)))
        if dist < best_dist:
            best_dist = dist
            best_id = entry.get("id") or "unknown"
    confidence = max(0.0, min(1.0, 1.0 - best_dist / COLOR_MATCH_DISTANCE))
    if confidence < COLOR_MIN_CONFIDENCE:
        return "unknown", round(confidence, 2)
    return best_id, round(confidence, 2)


# ---------------------------------------------------------------------------
# 叠加图（便于人工核对识别结果）
# ---------------------------------------------------------------------------


def _draw_line(image: Image, x1: float, y1: float, x2: float, y2: float, color: Tuple[int, int, int]) -> None:
    dist = int(max(abs(x2 - x1), abs(y2 - y1)))
    if dist <= 0:
        return
    w, h, rgb = image.width, image.height, image.rgb
    for step in range(dist + 1):
        t = step / dist
        x = int(round(x1 + (x2 - x1) * t))
        y = int(round(y1 + (y2 - y1) * t))
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 3
            rgb[i], rgb[i + 1], rgb[i + 2] = color


def _draw_circle(image: Image, cx: float, cy: float, radius: float, color: Tuple[int, int, int]) -> None:
    w, h, rgb = image.width, image.height, image.rgb
    steps = max(24, int(radius * 6))
    for k in range(steps):
        angle = 2 * math.pi * k / steps
        x = int(round(cx + math.cos(angle) * radius))
        y = int(round(cy + math.sin(angle) * radius))
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 3
            rgb[i], rgb[i + 1], rgb[i + 2] = color


def _overlay(base: Image, nodes: Sequence[Dict[str, Any]], edges: Sequence[Sequence[str]]) -> bytes:
    canvas = base.copy()
    by_id = {n["id"]: n for n in nodes}
    for a, b in edges:
        na, nb = by_id.get(a), by_id.get(b)
        if not na or not nb:
            continue
        _draw_line(canvas, na["px"], na["py"], nb["px"], nb["py"], (212, 161, 42))
    for node in nodes:
        _draw_circle(canvas, node["px"], node["py"], node["pr"] + 2, (88, 214, 140))
        _draw_circle(canvas, node["px"], node["py"], 1.5, (240, 201, 106))
    return encode_png(canvas, level=6)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def _in_hud_zone(nx: float, ny: float) -> bool:
    """排除标题/AP/底部栏/收藏品等 HUD；只保留中央地图区域。"""
    if ny < 0.145 or ny > 0.855:
        return True
    if nx < 0.18 and ny > 0.78:
        return True
    if nx > 0.80 and ny < 0.22:
        return True
    if nx < 0.10 and ny < 0.20:
        return True
    if nx < 0.15 and ny > 0.65:
        return True
    return False


def _line_evidence(lum: bytearray, w: int, h: int, a, b,
                   side: float = GLOW_EDGE_SIDE,
                   contrast: int = GLOW_EDGE_CONTRAST,
                   skip: float = GLOW_EDGE_SKIP) -> float:
    dx = b["px"] - a["px"]
    dy = b["py"] - a["py"]
    dist = math.hypot(dx, dy)
    if dist < 1:
        return 0.0
    nx, ny = -dy / dist * side, dx / dist * side
    steps = max(12, int(dist / 2))
    total = hit = 0
    for k in range(steps + 1):
        t = skip + (1.0 - 2 * skip) * k / steps
        x = a["px"] + dx * t
        y = a["py"] + dy * t
        center = _lum_max3(lum, w, h, x, y)
        flank = (_lum_at(lum, w, h, x + nx, y + ny) + _lum_at(lum, w, h, x - nx, y - ny)) / 2
        total += 1
        if center - flank >= contrast and center >= 28:
            hit += 1
    return hit / max(1, total)


def _small_circle_score(lum: Sequence[float], w: int, h: int,
                        x: float, y: float, r0: float = 3.0, r1: float = 7.0) -> Tuple[float, float]:
    cx, cy = x * w, y * h
    center: List[float] = []
    ring: List[float] = []
    for yy in range(max(0, int(cy - r1)), min(h, int(cy + r1) + 1)):
        for xx in range(max(0, int(cx - r1)), min(w, int(cx + r1) + 1)):
            d = math.hypot(xx - cx, yy - cy)
            if d <= r0:
                center.append(lum[yy * w + xx])
            elif d <= r1:
                ring.append(lum[yy * w + xx])
    c = sum(center) / max(1, len(center))
    r = sum(ring) / max(1, len(ring))
    return c, r


def _roi_stats(work: Image, x: float, y: float, r: float = 9.0) -> Dict[str, float]:
    w, h = work.width, work.height
    rgb = work.rgb
    cx, cy = x * w, y * h
    vals: List[float] = []
    sats: List[float] = []
    for yy in range(max(0, int(cy - r)), min(h, int(cy + r) + 1)):
        for xx in range(max(0, int(cx - r)), min(w, int(cx + r) + 1)):
            if (xx - cx) ** 2 + (yy - cy) ** 2 > r * r:
                continue
            i = (yy * w + xx) * 3
            rr, gg, bb = rgb[i], rgb[i + 1], rgb[i + 2]
            vals.append((rr + gg + bb) / 3.0)
            sats.append(max(rr, gg, bb) - min(rr, gg, bb))
    n = max(1, len(vals))
    mean = sum(vals) / n
    std = (sum((v - mean) ** 2 for v in vals) / n) ** 0.5
    return {
        "n": n,
        "luma": mean,
        "std": std,
        "satMean": sum(sats) / n,
        "sat40": sum(1 for v in sats if v >= 40) / n,
    }


def _grid_inferred_nodes(work: Image, lum: Sequence[float], w: int, h: int,
                         grid: Dict[str, Any], nodes: List[Dict[str, Any]],
                         raw_centers: Sequence[Tuple[float, float]] = ()) -> List[Dict[str, Any]]:
    """在网格交点局部找暗色小圆点/暗图标；只产出 inferred/needs-review。"""
    sx, sy = grid.get("spacingX") or 0, grid.get("spacingY") or 0
    if sx <= 0 or sy <= 0:
        return []
    base = [n for n in nodes if not n.get("inferred")]
    xs = [n["x"] for n in base]
    ys = [n["y"] for n in base]
    if not xs or not ys:
        return []
    min_x, max_x = min(xs) - sx * 0.25, max(xs) + sx * 0.25
    min_y, max_y = min(ys) - sy * 0.25, max(ys) + sy * 1.15
    out: List[Dict[str, Any]] = []
    seen: List[Tuple[float, float]] = []
    for ix in range(-20, 21):
        gx = grid["originX"] + ix * sx
        if not (min_x <= gx <= max_x) or not (0.08 <= gx <= 0.88):
            continue
        for iy in range(-20, 21):
            gy = grid["originY"] + iy * sy
            if not (min_y <= gy <= max_y) or not (0.12 <= gy <= 0.82):
                continue
            if any(math.hypot(gx - n["x"], gy - n["y"]) < 0.02 for n in nodes):
                continue
            if any(math.hypot(gx - x, gy - y) < 0.012 for x, y in seen):
                continue
            center, ring = _small_circle_score(lum, w, h, gx, gy)
            is_small = False
            source = None
            if 25 <= center <= 120 and ring <= center:
                is_small = center <= 60
                source = "small-circle-grid" if is_small else "grid-inferred-icon"
            else:
                # 暗/低饱和图标的通用 ROI 依据：局部颜色/亮度/结构，不用固定坐标
                st = _roi_stats(work, gx, gy)
                if 30 <= st["luma"] <= 110 and st["std"] >= 15 and (
                        st["satMean"] >= 18 or st["sat40"] >= 0.25):
                    source = "grid-roi-icon"
            if source is None:
                continue
            out.append({
                "id": "g%d" % (len(out) + 1),
                "x": round(gx, 4), "y": round(gy, 4),
                "rawX": round(gx, 4), "rawY": round(gy, 4),
                "r": 0.01, "px": gx * w, "py": gy * h, "pr": 8.0,
                "type": "unknown", "confidence": 0.25,
                "color": "", "inferred": True, "status": "needs-review",
                "source": source,
                "smallCircleGrid": bool(is_small),
            })
            seen.append((gx, gy))
    return out


def _glow_detect(work: Image, palette: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[List[str]]]:
    """暗底彩色辉光/图标检测：高饱和亮块 → 连通域 → 邻近聚类 → 细线采样。"""
    w, h = work.width, work.height
    rgb = work.rgb
    mask = bytearray(w * h)
    for i in range(w * h):
        p = i * 3
        r, g, b = rgb[p], rgb[p + 1], rgb[p + 2]
        mx = max(r, g, b)
        if mx >= GLOW_VAL_MIN and (mx - min(r, g, b) >= GLOW_SAT_MIN or mx >= GLOW_WHITE_VAL):
            mask[i] = 1
    comps = []
    raw_centers: List[Tuple[float, float]] = []
    for c in _components(mask, w, h):
        bw = c["maxx"] - c["minx"] + 1
        bh = c["maxy"] - c["miny"] + 1
        if bw < GLOW_MIN_BOX or bh < GLOW_MIN_BOX or bw > GLOW_MAX_BOX or bh > GLOW_MAX_BOX:
            continue
        if c["area"] < GLOW_MIN_AREA:
            continue
        nx, ny = c["cx"] / w, c["cy"] / h
        if _in_hud_zone(nx, ny):
            continue
        raw_centers.append((nx, ny))
        fill = c["area"] / float(bw * bh)
        circ = c["area"] / (math.pi * (max(bw, bh) / 2.0) ** 2)
        if fill < GLOW_MIN_FILL or circ < GLOW_MIN_CIRC:
            continue
        comps.append((nx * w, ny * h, c["area"]))
    comps.sort(key=lambda item: -item[2])

    clusters: List[Dict[str, Any]] = []
    for cx, cy, area in comps:
        for cl in clusters:
            if math.hypot(cx - cl["px"], cy - cl["py"]) < GLOW_CLUSTER_DIST:
                cl["pts"].append((cx, cy, area))
                total = sum(p[2] for p in cl["pts"])
                cl["px"] = sum(p[0] * p[2] for p in cl["pts"]) / total
                cl["py"] = sum(p[1] * p[2] for p in cl["pts"]) / total
                break
        else:
            clusters.append({"px": cx, "py": cy, "pts": [(cx, cy, area)]})

    lum = _luminance(rgb, w * h)
    nodes: List[Dict[str, Any]] = []
    for idx, cl in enumerate(clusters, start=1):
        area = sum(p[2] for p in cl["pts"])
        radius = max(7.0, min(15.0, math.sqrt(area / math.pi) * 1.25))
        color = _dominant_color(work, cl["px"], cl["py"], radius)
        type_id, confidence = _match_type(color, palette)
        nodes.append({
            "id": "n%d" % idx,
            "x": round(cl["px"] / w, 4),
            "y": round(cl["py"] / h, 4),
            "r": round(radius / w, 4),
            "px": cl["px"], "py": cl["py"], "pr": radius,
            "type": type_id, "confidence": confidence,
            "color": "#%02x%02x%02x" % color if color else "",
        })

    for n in nodes:
        n["rawX"] = n["x"]
        n["rawY"] = n["y"]
    grid = mapfit.fit_grid(raw_centers) if len(raw_centers) >= 6 else None
    rejected: List[Dict[str, Any]] = []
    if grid:
        nodes, rejected = mapfit.snap_nodes(nodes, grid)
        for n in nodes:
            n["px"] = n["x"] * w
            n["py"] = n["y"] * h
            n["r"] = n.get("r") or 0.01

    edges: List[List[str]] = []
    edge_cells: List[Dict[str, Any]] = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            if grid:
                cells = mapfit.grid_edge_cells(a, b, grid)
                if not cells:
                    continue
            else:
                dist = math.hypot(a["px"] - b["px"], a["py"] - b["py"])
                if dist < GLOW_EDGE_MIN_DIST or dist > GLOW_EDGE_MAX_DIST:
                    continue
                cells = 1
            if any(k not in (i, j) and _point_segment_distance(
                    n["px"], n["py"], a["px"], a["py"], b["px"], b["py"]) < GLOW_EDGE_BLOCK_DIST
                   for k, n in enumerate(nodes)):
                continue
            if _line_evidence(lum, w, h, a, b) >= GLOW_EDGE_COVERAGE:
                edges.append([a["id"], b["id"]])
                edge_cells.append({"from": a["id"], "to": b["id"], "cells": cells,
                                   "status": "needs-review"})
    if grid and len(raw_centers) >= 8:
        nodes.extend(_grid_inferred_nodes(work, lum, w, h, grid, nodes, raw_centers))
    return nodes, edges, {"grid": grid, "rejected": rejected, "edgeCells": edge_cells}


def analyze(
    image: Image,
    palette: Sequence[Dict[str, Any]] = (),
    *,
    max_dim: int = MAX_ANALYSIS_DIM,
    min_nodes: int = 2,
) -> Dict[str, Any]:
    """识别一张地图截图。

    ``palette`` 是 ``[{"id","name","color"}]``（来自 nodes.json，通常已去掉 unknown）。
    返回的节点坐标为 **0–1 归一化坐标**，可直接喂给前端编辑器。
    """
    started = time.perf_counter()
    if image.width < 32 or image.height < 32:
        raise VisionError("图片太小，无法识别")

    work, scale = _downscale(image, max_dim)
    w, h = work.width, work.height
    lum = _luminance(work.rgb, w * h)
    _step = max(1, (w * h) // 20000)
    _sum = 0
    _n = 0
    for _i in range(0, w * h, _step):
        _p = _i * 3
        _sum += (work.rgb[_p] + work.rgb[_p + 1] + work.rgb[_p + 2]) / 3.0
        _n += 1
    mean_luma = round(_sum / max(1, _n), 1)
    otsu = _otsu(lum)
    # Otsu 会把"暗但明显高于背景"的节点一起切掉（例如深色的未知节点），
    # 因此往下留 8 级余量；背景网格这类细线随后会被腐蚀掉。
    threshold = max(24, otsu - 8)
    mask = bytearray(w * h)
    for i, v in enumerate(lum):
        if v > threshold:
            mask[i] = 1

    eroded = _erode(mask, w, h, ERODE_PASSES)
    min_side = max(6, int(min(w, h) * MIN_SIDE_RATIO))
    max_side = max(min_side + 4, int(min(w, h) * MAX_SIDE_RATIO))

    candidates: List[Dict[str, float]] = []
    for comp in _components(eroded, w, h):
        bw = comp["maxx"] - comp["minx"] + 1
        bh = comp["maxy"] - comp["miny"] + 1
        if bw < min_side or bh < min_side or bw > max_side or bh > max_side:
            continue
        aspect = bw / bh
        if aspect < MIN_ASPECT or aspect > MAX_ASPECT:
            continue
        fill = comp["area"] / float(bw * bh)
        if fill < MIN_FILL_RATIO:
            continue
        circularity = comp["area"] / (math.pi * (max(bw, bh) / 2.0) ** 2)
        if circularity < MIN_CIRCULARITY:
            continue
        cx, cy = comp["cx"], comp["cy"]
        radius = _estimate_radius_from_bbox(bw, bh)
        candidates.append({"cx": cx, "cy": cy, "r": radius, "area": comp["area"]})

    # 合并重复（嵌套的图标 / 双环）
    candidates.sort(key=lambda c: -c["area"])
    merged: List[Dict[str, float]] = []
    for cand in candidates:
        if any(math.hypot(cand["cx"] - m["cx"], cand["cy"] - m["cy"]) < max(6.0, min(cand["r"], m["r"]) * 0.7) for m in merged):
            continue
        merged.append(cand)
    merged.sort(key=lambda c: (round(c["cy"] / 12), c["cx"]))

    nodes: List[Dict[str, Any]] = []
    for idx, cand in enumerate(merged, start=1):
        color = _dominant_color(work, cand["cx"], cand["cy"], cand["r"])
        type_id, confidence = _match_type(color, palette)
        nodes.append(
            {
                "id": "n%d" % idx,
                "x": round(cand["cx"] / w, 4),
                "y": round(cand["cy"] / h, 4),
                "r": round(cand["r"] / w, 4),
                "px": cand["cx"],
                "py": cand["cy"],
                "pr": cand["r"],
                "type": type_id,
                "confidence": confidence,
                "color": "#%02x%02x%02x" % color if color else "",
            }
        )

    # 连线
    edges: List[List[str]] = []
    if len(nodes) >= 2:
        avg_r = sum(n["pr"] for n in nodes) / len(nodes)
        diag = math.hypot(w, h)
        max_edge = diag * 0.62
        min_edge = avg_r * 2.1
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                dist = math.hypot(a["px"] - b["px"], a["py"] - b["py"])
                if dist < min_edge or dist > max_edge:
                    continue
                blocked = False
                for k, other in enumerate(nodes):
                    if k in (i, j):
                        continue
                    if _point_segment_distance(other["px"], other["py"], a["px"], a["py"], b["px"], b["py"]) < other["pr"] * 0.92:
                        blocked = True
                        break
                if blocked:
                    continue
                coverage = _line_contrast(lum, w, h, a["px"], a["py"], b["px"], b["py"])
                if coverage >= EDGE_MIN_COVERAGE:
                    edges.append([a["id"], b["id"]])

    glow_info: Dict[str, Any] = {}
    # 低尺度只找到少量 HUD/碎块时，用更高分辨率的辉光图标检测重试一次
    if len(nodes) < 6 or len(edges) < 4:
        glow_work, glow_scale = _downscale(image, GLOW_ANALYSIS_DIM)
        glow_nodes, glow_edges, glow_meta = _glow_detect(glow_work, palette)
        if (len(glow_nodes) > len(nodes) or len(glow_edges) > len(edges)) and len(glow_nodes) >= 3:
            work, scale = glow_work, glow_scale
            w, h = work.width, work.height
            nodes, edges = glow_nodes, glow_edges
            glow_info = glow_meta
            threshold = -1

    if min_nodes and len(nodes) < min_nodes:
        raise VisionError(
            f"只识别到 {len(nodes)} 个节点（阈值 {threshold}），请确认截图包含完整地图，或改用纯手工绘制"
        )

    detect_ms = round((time.perf_counter() - started) * 1000, 1)
    overlay_started = time.perf_counter()
    overlay = _overlay(work, nodes, edges)
    overlay_ms = round((time.perf_counter() - overlay_started) * 1000, 1)

    public_nodes = [
        {
            "id": n["id"],
            "x": n["x"],
            "y": n["y"],
            "type": n["type"],
            "confidence": n["confidence"],
            "source": n.get("source") or "glow",
            "inferred": bool(n.get("inferred")),
            "smallCircleGrid": bool(n.get("smallCircleGrid")),
            "status": n.get("status") or "auto",
            "knowledgeReason": ("template-inferred" if n.get("source") == "template" else
                                "recognition-uncertain" if (n.get("inferred") or n.get("type") == "unknown")
                                else "confirmed"),
            "existsConfirmed": not bool(n.get("inferred")),
            "typeStatus": "unknown" if n.get("type") == "unknown" else "confirmed",
            "completionStatus": "unknown",
            "gridX": n.get("gridX"),
            "gridY": n.get("gridY"),
            "rawX": n.get("rawX"),
            "rawY": n.get("rawY"),
            "residual": n.get("residual"),
        }
        for n in nodes
    ]
    return {
        "width": image.width,
        "height": image.height,
        "analysisWidth": w,
        "analysisHeight": h,
        "scale": round(scale, 3),
        "meanLuma": mean_luma,
        "threshold": threshold,
        "otsu": otsu,
        "nodes": public_nodes,
        "edges": edges,
        "overlay": overlay,
        "grid": glow_info.get("grid"),
        "gridRejected": glow_info.get("rejected") or [],
        "edgeCells": glow_info.get("edgeCells") or [],
        "stats": {
            "blobs": len(candidates),
            "nodes": len(public_nodes),
            "edges": len(edges),
            "elapsedMs": round(detect_ms + overlay_ms, 1),
        },
        "timings": {
            "decodeMs": 0.0,
            "detectMs": detect_ms,
            "overlayMs": overlay_ms,
            "totalMs": round(detect_ms + overlay_ms, 1),
        },
    }


def analyze_png(
    data: bytes,
    palette: Sequence[Dict[str, Any]] = (),
    *,
    max_dim: int = MAX_ANALYSIS_DIM,
    min_nodes: int = 2,
) -> Dict[str, Any]:
    """``decode_png`` + ``analyze`` 的组合入口（服务端使用）。"""
    decode_started = time.perf_counter()
    image = decode_png(data)
    decode_ms = round((time.perf_counter() - decode_started) * 1000, 1)
    result = analyze(image, palette, max_dim=max_dim, min_nodes=min_nodes)
    result["stats"]["decodeMs"] = decode_ms
    result["stats"]["elapsedMs"] = round(decode_ms + result["stats"]["elapsedMs"], 1)
    result["timings"]["decodeMs"] = decode_ms
    result["timings"]["totalMs"] = round(decode_ms + result["timings"]["totalMs"], 1)
    return result


def palette_from_nodes(nodes_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """仅使用可参与截图颜色识别的节点，排除 unknown 与仅供编辑器显示的配色。"""
    out = []
    for entry in (nodes_data or {}).get("types", []) or []:
        if not entry.get("id") or entry.get("id") == "unknown":
            continue
        if entry.get("legacy_ambiguous") or entry.get("selectable") is False or entry.get("colorMatch") is False:
            continue
        if not _hex_to_rgb(entry.get("color", "")):
            continue
        out.append({"id": entry["id"], "name": entry.get("name", entry["id"]), "color": entry["color"]})
    return out


__all__ = [
    "Image",
    "VisionError",
    "analyze",
    "analyze_png",
    "decode_png",
    "encode_png",
    "new_image",
    "palette_from_nodes",
]
