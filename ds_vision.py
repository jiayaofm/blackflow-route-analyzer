"""DeepSeek 线上视觉识图适配器（OpenAI 兼容 chat/completions）。

本批只接受未裁剪整图：传入 crop 会以 ``unsupported-crop`` 明确拒绝，
不做“调用方给对裁图才算对”的坐标映射。

只提出观察，不写地图：调用方拿到结果是候选，仍需人工确认；迷雾保持未知，
不自动确认类型/完成态/出口。失败、超时、无效 JSON 一律返回带 code 的错误，
由调用方决定“保留旧图”，适配器自身不触碰任何状态。

密钥只来自服务端环境变量或本机配置文件，绝不写入前端、git、日志或报告。

官方契约（2026-12-05 核对 https://api-docs.deepseek.com/guides/vision/）：
- base_url 默认 https://api.deepseek.com
- POST /chat/completions，OpenAI 兼容
- 图片以 base64 data URL 放进 image_url
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import qwen_vision

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_TIMEOUT = 90.0
CONFIG_ENV = "BLACKFLOW_VISION_CONFIG"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


class VisionApiError(Exception):
    """带稳定 code 的失败；message 不含密钥。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class VisionConfig:
    api_key: str
    base_url: str
    model: str
    timeout: float
    source: str  # env | file | none
    extra_headers: Dict[str, str] = field(default_factory=dict)
    proxy: Optional[str] = None
    user_agent: str = ""
    max_tokens: int = 2048


def _config_candidates() -> List[Path]:
    paths: List[Path] = []
    override = os.environ.get(CONFIG_ENV)
    if override:
        paths.append(Path(override).expanduser())
    local = os.environ.get("LOCALAPPDATA")
    if local:
        paths.append(Path(local) / "blackflow" / "vision.json")
    project = Path(__file__).resolve().parent
    paths.append(project / "config" / "vision.local.json")
    return paths


def _read_config_file(path: Path) -> Optional[Dict[str, Any]]:
    try:
        if not path.is_file():
            return None
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def load_config() -> VisionConfig:
    """env 优先，其次本机配置文件；都没有则 configured=False。"""
    api_key = str(os.environ.get("DEEPSEEK_API_KEY") or "").strip()
    base_url = str(os.environ.get("DEEPSEEK_BASE_URL") or "").strip()
    model = str(os.environ.get("DEEPSEEK_VISION_MODEL") or "").strip()
    timeout_raw = str(os.environ.get("DEEPSEEK_VISION_TIMEOUT") or "").strip()
    source = "env" if api_key else "none"
    extra_headers: Dict[str, str] = {}
    proxy: Optional[str] = str(os.environ.get("VISION_PROXY") or "").strip() or None
    user_agent = str(os.environ.get("VISION_USER_AGENT") or "").strip()
    max_tokens_raw = str(os.environ.get("VISION_MAX_TOKENS") or "").strip()
    if not api_key:
        for path in _config_candidates():
            data = _read_config_file(path)
            if not data:
                continue
            key = str(data.get("apiKey") or data.get("api_key") or "").strip()
            if key:
                api_key = key
                base_url = base_url or str(data.get("baseUrl") or data.get("base_url") or "").strip()
                model = model or str(data.get("model") or "").strip()
                timeout_raw = timeout_raw or str(data.get("timeoutSeconds") or "")
                proxy = proxy or str(data.get("proxy") or "").strip() or None
                raw_headers = data.get("extraHeaders") or data.get("headers") or {}
                if isinstance(raw_headers, dict):
                    extra_headers = {
                        str(k): str(v) for k, v in raw_headers.items()
                        if str(k).strip() and v is not None and str(v) != ""
                    }
                user_agent = user_agent or str(data.get("userAgent") or "").strip()
                max_tokens_raw = max_tokens_raw or str(data.get("maxTokens") or data.get("max_tokens") or "")
                source = "file"
                break
    try:
        timeout = float(timeout_raw) if timeout_raw else DEFAULT_TIMEOUT
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    return VisionConfig(
        api_key=api_key,
        base_url=(base_url or DEFAULT_BASE_URL).rstrip("/"),
        model=model or DEFAULT_MODEL,
        timeout=max(5.0, min(300.0, timeout)),
        source=source,
        extra_headers=extra_headers,
        proxy=proxy,
        user_agent=user_agent,
        max_tokens=max(64, min(8000, int(max_tokens_raw))) if max_tokens_raw.isdigit() else 2048,
    )


def public_status(cfg: Optional[VisionConfig] = None) -> Dict[str, Any]:
    """给前端的状态：有没有凭据、用哪个模型；永远不含密钥。"""
    cfg = cfg or load_config()
    return {
        "provider": "deepseek-online",
        "configured": bool(cfg.api_key),
        "model": cfg.model,
        "baseUrl": cfg.base_url,
        "keySource": cfg.source,
        "timeoutSeconds": cfg.timeout,
        "extraHeaderCount": len(cfg.extra_headers),
        "proxySet": bool(cfg.proxy),
    }


# ---------------------------------------------------------------- prompt ---

def _prompt(frame: Dict[str, Any]) -> str:
    names = "；".join(f"{label}->{tid}" for label, tid in qwen_vision.TYPE_NAMES.items())
    width = int(frame.get("width") or 0)
    height = int(frame.get("height") or 0)
    return (
        "你是明日方舟「黑流树海」路线图截图识别器。只看这一张图片，输出严格 JSON，不要 markdown、不要解释。\n"
        "坐标一律用相对本图的比例：左上角 (0,0)，右下角 (1,1)。\n"
        f"本图上传尺寸 {width}x{height}（如果不是原图，坐标仍相对本图）。\n"
        "格式：\n"
        '{"isMap":true|false,'
        '"ap":整数或null,"layer":整数或null,'
        '"current":{"x":0..1,"y":0..1}|null,'
        '"nodes":[{"x":0..1,"y":0..1,"label":"原图中文标签","type":"规范类型",'
        '"idealSource":true|false,"confidence":0..1}],'
        '"edges":[{"from":节点下标,"to":节点下标,"visible":true|false,"cells":整数,"confidence":0..1}],'
        '"idealDomain":{"present":true|false,"source":{"x":0..1,"y":0..1}|null,'
        '"rangeCells":整数|null,"affected":[节点下标],"boundary":[{"x":0..1,"y":0..1}]},'
        '"uncertain":["看不清或不确定的点，简短中文"]}\n'
        "规则：\n"
        "1) 不是路线图必须 isMap=false 且 nodes=[]。\n"
        "2) 看不清/认不出的节点 type=unknown，不要猜，不要补迷雾内容。\n"
        "3) 不要输出 confirmed；你的输出只是候选，人工会复核。\n"
        "4) edges 只写图上确实看得见的通路；不确定就不要写。\n"
        "5) ap / layer 看不清就输出 null，不要用 0 代替未知。\n"
        "6) 层数是顶部标题下方括号里的罗马数字 (I)/(II)/(III)；行动力是右上角圆形数字。\n"
        "7) 本批上传的就是完整原图（未裁剪），坐标相对整张图。\n"
        "8) 图上没有文字的小圆点、以及所在位置标记（YOU ARE HERE 下面的圆点）也是节点：必须输出，"
        "label 用空字符串 \"\"，type 用 \"unknown\"，不要因为没字就省略。\n"
        "9) 先从上到下、从左到右数一遍所有可交互圆点（含空白点），再逐个给坐标；"
        "连线必须经过这些空白节点，不能跳过它们把相邻的点直接连起来。"
        "对每个点，把它四周每一条看得见的连线都记一条边，最后去重；不能只连“看起来最近”的一对，也不能漏。\n"
        "10) 每条边必须给 cells：两个相邻点之间算 1 格；中间隔了 1 个点（含空白点）算 2 格，"
        "依次类推。只连相邻的点，不要输出跨点的长边。\n"
        "11) 每条边还要给 confidence（0..1）：两点之间能直接看到连线才给高分；"
        "中间是暗区/看不出线就不要输出这条边，不要靠“应该连着”补边。\n"
        "12) 实托邦：带紫色触手/脉络的作战节点是理想源（节点写 idealSource=true）；范围中心必须落在这个"
        "有触手的节点上，不能是角色位置或空白点。它周围一圈白色/灰白雾状区域就是实托邦影响范围。"
        "发现时输出 idealDomain：present=true、source=该节点中心、rangeCells=范围格数（看不清 null）、"
        "affected=雾区内节点的下标、boundary=雾圈边缘折线点（相对整图比例）。"
        "没有触手节点/白雾就 present=false、affected=[]；看不清就留空，不要猜。\n"
        "规范中文名与类型：\n" + names
    )


# ------------------------------------------------------------- transport ---

def _post_json(url: str, payload: Dict[str, Any], api_key: str, timeout: float,
               *, extra_headers: Optional[Dict[str, str]] = None,
               proxy: Optional[str] = None,
               user_agent: str = "") -> Tuple[Dict[str, Any], float]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": user_agent or DEFAULT_USER_AGENT,
    }
    # 中转/网关要求的额外头（例如 x-opencode-session）；值只来自本机配置，不进日志
    for key, value in (extra_headers or {}).items():
        headers[str(key)] = str(value)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    urlopen = urllib.request.urlopen
    if proxy:
        urlopen = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        ).open
    started = time.perf_counter()
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        exc.close()
        code = "auth" if exc.code in (401, 403) else "rate-limit" if exc.code == 429 else "upstream"
        raise VisionApiError(code, f"DeepSeek 返回 HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        text = str(reason)
        code = "timeout" if "timed out" in text.lower() or "timeout" in text.lower() else "network"
        raise VisionApiError(code, f"DeepSeek 连接失败：{text[:160]}") from None
    except TimeoutError:
        raise VisionApiError("timeout", "DeepSeek 请求超时") from None
    except OSError as exc:  # ConnectionAbortedError / ConnectionResetError 等
        text = str(exc)
        code = "timeout" if "timed out" in text.lower() else "network"
        raise VisionApiError(code, f"DeepSeek 连接中断：{text[:160]}") from None
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError:
        raise VisionApiError("bad-response", "DeepSeek 响应不是 JSON") from None
    if not isinstance(envelope, dict):
        raise VisionApiError("bad-response", "DeepSeek 响应结构异常")
    return envelope, elapsed_ms


def _extract_json(text: str) -> Dict[str, Any]:
    value = _FENCE_RE.sub("", text or "").strip()
    if value.startswith("{"):
        try:
            data = json.loads(value)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    start, end = value.find("{"), value.rfind("}")
    if start < 0 or end <= start:
        raise VisionApiError("bad-json", "模型输出里没有 JSON 对象")
    try:
        data = json.loads(value[start : end + 1])
    except json.JSONDecodeError:
        raise VisionApiError("bad-json", "模型输出不是合法 JSON（已保留旧状态）") from None
    if not isinstance(data, dict):
        raise VisionApiError("bad-json", "模型输出不是 JSON 对象")
    return data


def _as_float(value: Any, fallback: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return fallback
    return out if out == out and out not in (float("inf"), float("-inf")) else fallback


def _as_int_or_none(value: Any, low: int = 0, high: int = 999) -> Optional[int]:
    try:
        out = int(value)
    except (TypeError, ValueError):
        return None
    return out if low <= out <= high else None


def _image_size(blob: bytes) -> Optional[Tuple[int, int]]:
    """尽量从图片头读出真实尺寸；读不出返回 None（不假装校验过）。"""
    if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR":
        return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    if blob[:2] == b"\xff\xd8":
        i = 2
        soft = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            if marker in soft:
                height = int.from_bytes(blob[i + 5 : i + 7], "big")
                width = int.from_bytes(blob[i + 7 : i + 9], "big")
                return (width, height)
            segment = int.from_bytes(blob[i + 2 : i + 4], "big")
            if segment < 2:
                break
            i += 2 + segment
    return None

def _map_xy(x: float, y: float) -> Tuple[float, float]:
    """本批只接受未裁剪整图：上传图就是原图，坐标归一化后原样保留。"""
    return round(x, 6), round(y, 6)

def _annotate_edge_pixels(blob: bytes, nodes: List[Dict[str, Any]],
                          edges: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """给边打“像素支持”标记；只标记，不删除、不当作不存在。

    仅对模型明确给出 1 格的边做采样；格数未知/2 格以上一律跳过，避免把采样失败
    当成“边不存在”。依赖不可用时记录 check=skipped，不声称已验证。
    """
    summary: Dict[str, Any] = {"check": "skipped", "checked": 0,
                               "unverified": [], "skippedEdges": []}
    if not edges:
        summary["reason"] = "no-edges"
        return edges, summary
    try:
        import numpy as np
        from PIL import Image
    except Exception:
        summary["reason"] = "deps-unavailable"
        return edges, summary
    try:
        img = Image.open(io.BytesIO(blob)).convert("L")
    except Exception:
        summary["reason"] = "image-decode-failed"
        return edges, summary
    arr = np.asarray(img, dtype=np.float32)
    h, w = arr.shape
    if not nodes or w < 32 or h < 32:
        summary["reason"] = "frame-unavailable"
        return edges, summary
    median = float(np.median(arr))
    peak_floor = max(75.0, median + 55.0)
    summary["check"] = "checked"
    checked = 0
    for e in edges:
        # 只有“模型明确报 1 格”的边才做直线采样；缺格数/2 格以上不硬判
        if not e.get("cellsKnown") or e.get("cellsSource") != "model":
            e["pixelStatus"] = "skipped"
            e["pixelReason"] = "cells-unknown"
            summary["skippedEdges"].append({"from": e.get("from"), "to": e.get("to"),
                                            "reason": "cells-unknown"})
            continue
        try:
            cells = int(e.get("cells") or 0)
        except (TypeError, ValueError):
            cells = 0
        if cells != 1:
            e["pixelStatus"] = "skipped"
            e["pixelReason"] = "not-adjacent"
            summary["skippedEdges"].append({"from": e.get("from"), "to": e.get("to"),
                                            "reason": "not-adjacent"})
            continue
        try:
            a, b = nodes[e["from"]], nodes[e["to"]]
        except (IndexError, KeyError, TypeError):
            e["pixelStatus"] = "skipped"
            e["pixelReason"] = "endpoint-missing"
            continue
        ax, ay = a["x"] * w, a["y"] * h
        bx, by = b["x"] * w, b["y"] * h
        length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        if length < 6:
            e["pixelStatus"] = "skipped"
            e["pixelReason"] = "too-close"
            continue
        nx, ny = -(by - ay) / length, (bx - ax) / length
        best_prom = -999.0
        best_peak = 0.0
        best_frac = 0.0
        # 端点可能有 ±20px 级误差：沿法线搜索最佳采样线，采样不到才算“未验证”
        for shift in (0, -20, -15, -10, -5, 5, 10, 15, 20):
            proms: List[float] = []
            peaks: List[float] = []
            for t in np.linspace(0.32, 0.68, 61):
                cx = ax + (bx - ax) * t + nx * shift
                cy = ay + (by - ay) * t + ny * shift
                center = 0.0
                for off in (-2, 0, 2):
                    x = int(round(cx + nx * off))
                    y = int(round(cy + ny * off))
                    if 0 <= x < w and 0 <= y < h:
                        center = max(center, float(arr[y, x]))
                sides = []
                for off in (-18, -14, -10, 10, 14, 18):
                    x = int(round(cx + nx * off))
                    y = int(round(cy + ny * off))
                    if 0 <= x < w and 0 <= y < h:
                        sides.append(float(arr[y, x]))
                if sides:
                    proms.append(center - float(np.median(sides)))
                peaks.append(center)
            if proms:
                p = float(np.median(proms))
                if p > best_prom:
                    best_prom = p
                    best_peak = max(peaks) if peaks else 0.0
                    # 连续亮线：多数采样点都应显著高于两侧；节点光晕/零散亮斑达不到
                    best_frac = sum(1 for v in proms if v > 4.0) / len(proms)
        if not best_peak:
            e["pixelStatus"] = "skipped"
            e["pixelReason"] = "no-samples"
            continue
        checked += 1
        e["pixelProminence"] = round(best_prom, 1)
        e["pixelPeak"] = round(best_peak, 1)
        e["pixelLineFraction"] = round(best_frac, 2)
        if best_frac < 0.6 or (best_prom < 8.0 and best_peak < peak_floor):
            e["pixelStatus"] = "unverified"
            e["pixelReason"] = "low-line-support"
            e["suspectedNoPath"] = True
            summary["unverified"].append({
                "from": e.get("from"), "to": e.get("to"),
                "prominence": e["pixelProminence"], "peak": e["pixelPeak"],
                "lineFraction": e["pixelLineFraction"],
                "note": "连续亮度不足只表示未能像素确认，不等于确认无通路",
            })
        else:
            e["pixelStatus"] = "verified"
            e["pixelReason"] = "line-support"
    summary["checked"] = checked
    return edges, summary


def _normalize(data: Dict[str, Any], *, cfg: VisionConfig, frame: Dict[str, Any],
               elapsed_ms: float, usage: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raw_is_map = data.get("isMap")
    if not isinstance(raw_is_map, bool):
        # 严格要求 JSON boolean：字符串 "false"/0/1 都不接受，避免把非地图当地图
        raise VisionApiError("bad-json", "isMap 必须是 JSON 布尔值（true/false）")
    is_map = raw_is_map
    nodes: List[Dict[str, Any]] = []
    index_map: Dict[int, int] = {}  # 原始下标 -> 输出下标；只在真正 append 时登记
    unlabeled = 0
    ideal_source_ids: List[int] = []
    uncertain: List[str] = []
    if is_map:
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, list):
            raise VisionApiError("bad-json", "模型输出缺少 nodes 数组")
        for index, item in enumerate(raw_nodes[:64]):
            if not isinstance(item, dict):
                continue
            ux = _as_float(item.get("x"), -1.0)
            uy = _as_float(item.get("y"), -1.0)
            if not (0.0 <= ux <= 1.0 and 0.0 <= uy <= 1.0):
                # 真正被过滤的节点不登记 index_map，指向它的边随后会被丢弃
                continue
            ox, oy = _map_xy(ux, uy)
            raw_label = str(item.get("label") or item.get("name") or "").strip()
            label = qwen_vision._clean_label(raw_label)
            model_type = str(item.get("type") or "").strip() or None
            # 空白点：完全没有文字，或模型只写了“未知/小圆格点”这类占位词。
            # “未知的凶戾/未知的诡秘”是迷雾节点的正式标签，不能当空白。
            blank_label = label in ("", "未知", "未知节点", "小圆格点")
            placeholder = blank_label
            if placeholder:
                # 无文字小圆点也是地图上的真实位置：保留为空白节点，不自动确认类型/完成态
                type_id = "unknown"
                unlabeled += 1
            else:
                type_id = qwen_vision._type_id(label, model_type)
            unknown_kind = None
            if type_id == "unknown_fierce":
                unknown_kind = "combat"
            elif type_id == "unknown_sly":
                unknown_kind = "event"
            is_source = bool(item.get("idealSource") is True) or type_id == "ideal_source"
            if is_source and placeholder:
                # 空白点/角色位置不是理想源；宁可漏认，不把普通空点当实托邦中心
                is_source = False
                uncertain.append("模型把空白点标成理想源，已忽略（理想源应有触手且通常是作战节点）")
            index_map[index] = len(nodes)
            nodes.append({
                "id": str(item.get("id") or f"d{index + 1}"),
                "x": ox,
                "y": oy,
                # 空白节点不写任何文字；原文保留在 rawLabel 供复核
                "label": "" if placeholder else label,
                "rawLabel": raw_label,
                "type": type_id,
                "modelType": model_type,
                "unknownKind": unknown_kind,
                "idealSource": is_source,
                "confidence": round(max(0.0, min(1.0, _as_float(item.get("confidence"), 0.0))), 3),
                "unlabeledDot": placeholder,
                "idealDomain": False,
            })
            if is_source:
                ideal_source_ids.append(len(nodes) - 1)

    current = None
    raw_current = data.get("current")
    if isinstance(raw_current, dict):
        ux = _as_float(raw_current.get("x"), -1.0)
        uy = _as_float(raw_current.get("y"), -1.0)
        if 0.0 <= ux <= 1.0 and 0.0 <= uy <= 1.0:
            ox, oy = _map_xy(ux, uy)
            current = {"x": ox, "y": oy}

    edges: List[Dict[str, Any]] = []
    raw_edges = data.get("edges")
    if isinstance(raw_edges, list):
        for item in raw_edges[:128]:
            if not isinstance(item, dict):
                continue
            a_raw = _as_int_or_none(item.get("from"), 0, 63)
            b_raw = _as_int_or_none(item.get("to"), 0, 63)
            if a_raw is None or b_raw is None or a_raw == b_raw:
                continue
            # 端点被过滤掉（越界/非法）就丢边，绝不按过滤后的长度重新解释原下标
            a = index_map.get(a_raw)
            b = index_map.get(b_raw)
            if a is None or b is None or a == b:
                continue
            visible = item.get("visible", True)
            if not isinstance(visible, bool):
                continue  # 字符串 "false" 等不可信，直接丢边
            # 模型报的格数；缺失保持未知来源，不能当成可靠的 1 格
            cells_raw = item.get("cells")
            cells_known = (isinstance(cells_raw, int) and not isinstance(cells_raw, bool)
                           and 1 <= cells_raw <= 6)
            cells = cells_raw if cells_known else 1
            edge = {"from": a, "to": b, "visible": visible, "cells": cells,
                    "cellsKnown": bool(cells_known),
                    "cellsSource": "model" if cells_known else "unknown"}
            conf = item.get("confidence")
            try:
                conf = float(conf)
            except (TypeError, ValueError):
                conf = 0.5
            edge["confidence"] = max(0.0, min(1.0, conf))
            edges.append(edge)

    # 模型不报格数时按节点间距推算：取最近邻距离的中位数当 1 格，round(d/step) 得格数
    if len(nodes) >= 3 and edges:
        nn = []
        for i, a in enumerate(nodes):
            best = None
            for j, b in enumerate(nodes):
                if i == j:
                    continue
                d = ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5
                best = d if best is None or d < best else best
            if best is not None:
                nn.append(best)
        nn.sort()
        step = nn[len(nn) // 2] if nn else 0.0
        if 0.02 <= step <= 0.4:
            for e in edges:
                a, b = nodes[e["from"]], nodes[e["to"]]
                d = ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5
                est = max(1, min(4, int(round(d / step))))
                if est != e["cells"]:
                    e["cells"] = est
                    e["cellsSource"] = "geometry"

    raw_uncertain = data.get("uncertain")
    if isinstance(raw_uncertain, list):
        uncertain.extend([str(x).strip()[:80] for x in raw_uncertain if str(x).strip()][:20])

    # 实托邦：模型只给“雾状影响区域”，我们保留其范围与受影响节点，不当已确认
    ideal_domain: Optional[Dict[str, Any]] = None
    raw_domain = data.get("idealDomain")
    if is_map and isinstance(raw_domain, Mapping):
        affected: List[int] = []
        for raw_idx in (raw_domain.get("affected") or [])[:64]:
            try:
                mapped = index_map.get(int(raw_idx))
            except (TypeError, ValueError):
                continue
            if mapped is not None:
                affected.append(mapped)
        source = None
        raw_source = raw_domain.get("source")
        if isinstance(raw_source, Mapping):
            sx = _as_float(raw_source.get("x"), -1.0)
            sy = _as_float(raw_source.get("y"), -1.0)
            if 0.0 <= sx <= 1.0 and 0.0 <= sy <= 1.0:
                mx, my = _map_xy(sx, sy)
                source = {"x": mx, "y": my}
        boundary = []
        for pt in (raw_domain.get("boundary") or [])[:32]:
            if not isinstance(pt, Mapping):
                continue
            bx = _as_float(pt.get("x"), -1.0)
            by = _as_float(pt.get("y"), -1.0)
            if 0.0 <= bx <= 1.0 and 0.0 <= by <= 1.0:
                mx, my = _map_xy(bx, by)
                boundary.append({"x": mx, "y": my})
        range_cells = raw_domain.get("rangeCells")
        rng = None
        if isinstance(range_cells, int) and not isinstance(range_cells, bool) and 1 <= range_cells <= 6:
            rng = range_cells
        present = bool(raw_domain.get("present")) or bool(affected) or bool(boundary)
        if present:
            for i in affected:
                nodes[i]["idealDomain"] = True
            ideal_domain = {
                "present": True,
                "source": source,
                "rangeCells": rng,
                "affected": sorted(set(affected)),
                "boundary": boundary,
                "note": "实托邦影响范围来自识图（雾状区域），仅作提示；理念/方针效果未在本批建模",
            }
            uncertain.append(
                f"实托邦影响范围：{len(set(affected))} 个节点（未确认，需人工核对）")

    # 只看到理想源、没看到范围：保留“理想源”位置，明确范围仍未知，不猜
    if ideal_domain is not None and ideal_domain.get("source"):
        src = ideal_domain["source"]
        for n in nodes:
            if n.get("unlabeledDot") and abs(n["x"] - src["x"]) < 0.02 and abs(n["y"] - src["y"]) < 0.02:
                ideal_domain["source"] = None
                uncertain.append("实托邦范围中心落在空白点/角色位置，来源可疑；仅保留范围提示")
                break
    if is_map and ideal_domain is None and ideal_source_ids:
        src_node = nodes[ideal_source_ids[0]]
        ideal_domain = {
            "present": True,
            "source": {"x": src_node["x"], "y": src_node["y"]},
            "rangeCells": None,
            "affected": [],
            "boundary": [],
            "note": "仅识别到理想源（触手节点），影响范围未识别；可人工标记范围",
        }
        uncertain.append("识别到理想源，但实托邦影响范围未识别（需人工核对/标记）")
    elif ideal_domain is not None and ideal_domain.get("source") is None and ideal_source_ids:
        src_node = nodes[ideal_source_ids[0]]
        ideal_domain["source"] = {"x": src_node["x"], "y": src_node["y"]}

    return {
        "source": "deepseek-online",
        "provider": "deepseek",
        "model": cfg.model,
        "isMap": is_map,
        "nodes": nodes,
        "edges": edges,
        "current": current,
        "ap": _as_int_or_none(data.get("ap"), 0, 99),
        "layer": _as_int_or_none(data.get("layer"), 1, 20),
        "uncertain": uncertain,
        "unlabeledCount": unlabeled,
        "idealDomain": ideal_domain,
        "elapsedMs": round(elapsed_ms, 1),
        "usage": usage or None,
        "reviewRequired": True,
        "notConfirmed": True,
        "frame": {
            "width": _as_int_or_none(frame.get("width"), 1, 10000),
            "height": _as_int_or_none(frame.get("height"), 1, 10000),
            "path": frame.get("path"),
            "coordinateSpace": "original-normalized",
            "crop": None,  # 本批只接受未裁剪整图
        },
    }


# ------------------------------------------------------------------ entry ---

def analyze_image_bytes(
    image_bytes: bytes,
    *,
    mime: str = "image/png",
    frame: Optional[Dict[str, Any]] = None,
    crop: Optional[Dict[str, Any]] = None,
    model: Optional[str] = None,
    timeout: Optional[float] = None,
    cfg: Optional[VisionConfig] = None,
) -> Dict[str, Any]:
    """调用 DeepSeek 视觉模型，返回结构化候选；失败抛 VisionApiError。"""
    cfg = cfg or load_config()
    if not cfg.api_key:
        raise VisionApiError(
            "no-key",
            "未配置 DeepSeek API Key：请设置服务端环境变量 DEEPSEEK_API_KEY，"
            "或写入本机 config/vision.local.json（不入库、不回传前端）",
        )
    if not image_bytes:
        raise VisionApiError("empty-image", "图片为空")
    frame = frame or {}
    width = int(_as_float(frame.get("width"), 0) or 0)
    height = int(_as_float(frame.get("height"), 0) or 0)
    if width <= 0 or height <= 0:
        raise VisionApiError("bad-frame", "缺少原图尺寸，无法绑定坐标")
    if width > 20000 or height > 20000:
        raise VisionApiError("bad-frame", "原图尺寸超出合理范围")
    if crop:
        # 本批只支持未裁剪整图：传入 crop 说明调用方期望裁剪映射，直接拒绝而不是假装算对
        raise VisionApiError("unsupported-crop", "本批只支持未裁剪整图；裁剪映射待本地裁剪实现后再启用")
    actual = _image_size(image_bytes)
    if actual and actual != (width, height):
        raise VisionApiError(
            "bad-frame",
            f"上传图片实际尺寸 {actual[0]}x{actual[1]} 与 frame {width}x{height} 不一致",
        )
    use_model = model or cfg.model
    b64 = base64.b64encode(image_bytes).decode("ascii")
    data_url = f"data:{mime or 'image/png'};base64,{b64}"
    payload = {
        "model": use_model,
        "temperature": 0,
        "stream": False,
        "max_tokens": cfg.max_tokens,
        "messages": [
            {"role": "system", "content": "只输出合法 JSON；不要 markdown、不要解释。"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _prompt(frame)},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
    }
    envelope, elapsed_ms = _post_json(
        cfg.base_url + "/chat/completions", payload, cfg.api_key,
        cfg.timeout if timeout is None else timeout,
        extra_headers=cfg.extra_headers,
        proxy=cfg.proxy,
        user_agent=cfg.user_agent,
    )
    choices = envelope.get("choices")
    content = None
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            str(part.get("text") or "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        err = envelope.get("error")
        detail = ""
        if isinstance(err, dict):
            detail = str(err.get("message") or err.get("type") or "")[:120]
        raise VisionApiError("empty", f"模型没有返回内容{('：' + detail) if detail else ''}")
    data = _extract_json(content)
    usage = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else None
    result = _normalize(data, cfg=cfg, frame=frame, elapsed_ms=elapsed_ms, usage=usage)
    # 像素支持只作“疑似无通路”提示：保留模型原始边，不删除、不当作不存在
    edges, pixel_check = _annotate_edge_pixels(image_bytes, result.get("nodes") or [],
                                               result.get("edges") or [])
    result["edges"] = edges
    result["pixelCheck"] = pixel_check
    unverified = pixel_check.get("unverified") or []
    if unverified:
        result.setdefault("uncertain", []).append(
            f"像素校验有 {len(unverified)} 条边亮度不足（pixel-unverified，疑似无通路）；默认不采用，可在候选面板恢复")
    return result
