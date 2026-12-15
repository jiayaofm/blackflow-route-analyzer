"""Local Qwen3-VL candidate analysis.

Read-only: sends an image to local Ollama and returns structured candidates.
It never edits map state, never sets confirmed, and never fills fog/completion.

Canonical types/names are generated from ``data/nodes.json``; only explicit
aliases are added below. Unknown labels stay ``unknown`` — generic words such
as "出口" are not mapped to a specific exit type.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional


class QwenError(Exception):
    """Qwen unavailable, timed out, or returned unusable JSON."""


def _load_catalog() -> tuple[Dict[str, str], set[str]]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "nodes.json")
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    names: Dict[str, str] = {}
    ids: set[str] = set()
    for item in data.get("types") or []:
        tid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not tid or not name:
            continue
        ids.add(tid)
        names[name] = tid
    return names, ids


TYPE_NAMES, KNOWN_TYPES = _load_catalog()

# Explicit aliases only. Keys are exact after cleaning confidence suffixes.
# Do not add generic words such as "出口": they do not identify an exit kind.
_EXPLICIT_ALIASES = {
    "作战": "combat_normal",
    "普通作战": "combat_normal",
    "紧急作战": "combat_elite",
    "精英作战": "combat_elite",
    "险路尽头": "dangerous_end",
    "危险终点": "dangerous_end",
    "安全的角落": "safe_corner",
    "安全角落": "safe_corner",
    "树洞": "tree_hole",
    "诡意行商": "shop_green",
    "秘境行商": "shop_yellow",
    "羽瞰点": "feather_view",
    "羽默点": "feather_view",
    "羽礁点": "feather_view",
    "不期而遇": "random_event",
    "狭路相逢": "narrow_meet",
    "命运所指": "destiny_point",
    "实托邦理想源": "ideal_source",
    "理想源": "ideal_source",
    "未知的凶戾": "unknown_fierce",
    "未知的诡秘": "unknown_sly",
    "未知凶戾": "unknown_fierce",
    "未知诡秘": "unknown_sly",
    "未知": "unknown",
    "小圆格点": "unknown",
}
TYPE_ALIASES: Dict[str, str] = dict(TYPE_NAMES)
for alias, type_id in _EXPLICIT_ALIASES.items():
    if type_id not in KNOWN_TYPES:
        raise RuntimeError(f"unknown canonical type alias: {alias}->{type_id}")
    prior = TYPE_ALIASES.get(alias)
    if prior is not None and prior != type_id:
        raise RuntimeError(f"conflicting type alias: {alias}->{prior}/{type_id}")
    TYPE_ALIASES[alias] = type_id


DEFAULT_MODEL = os.environ.get("QWEN_VL_MODEL", "qwen3-vl:4b-instruct")
DEFAULT_ENDPOINT = os.environ.get("OLLAMA_ENDPOINT", "http://127.0.0.1:11434")
DEFAULT_TIMEOUT = float(os.environ.get("QWEN_VL_TIMEOUT", "120"))
_SUFFIX_RE = re.compile(r"\s*[（(]\s*\d+(?:\.\d+)?\s*[）)]\s*$")


def _clean_label(text: Any) -> str:
    value = str(text or "").strip()
    value = _SUFFIX_RE.sub("", value).strip()
    return value


def _type_id(label: Any, raw_type: Any = None) -> str:
    """Exact label/type mapping after cleaning; no substring guessing."""
    cleaned = _clean_label(label)
    if cleaned:
        return TYPE_ALIASES.get(cleaned, "unknown")
    # No visible label: keep type unknown; modelType remains evidence only.
    return "unknown"


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        lines = t.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    return t


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalize_result(data: Any, model: str, elapsed_ms: float) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise QwenError("Qwen 返回不是 JSON 对象")
    is_map = data.get("isMap")
    if not isinstance(is_map, bool):
        raise QwenError("Qwen JSON 缺少布尔字段 isMap")
    nodes_in = data.get("nodes")
    if not isinstance(nodes_in, list):
        raise QwenError("Qwen JSON 缺少 nodes 数组")
    nodes: List[Dict[str, Any]] = []
    for i, item in enumerate(nodes_in[:96]):
        if not isinstance(item, dict):
            continue
        x = _as_float(item.get("x"), -1)
        y = _as_float(item.get("y"), -1)
        if not (0 <= x <= 1 and 0 <= y <= 1):
            continue
        raw_label = str(item.get("label") or item.get("name") or "").strip()
        label = _clean_label(raw_label)
        model_type = str(item.get("type") or "").strip() or None
        type_id = _type_id(label, model_type)
        nodes.append({
            "id": str(item.get("id") or f"q{i + 1}"),
            "x": round(x, 6),
            "y": round(y, 6),
            "label": label,
            "rawLabel": raw_label,
            "type": type_id,
            "modelType": model_type,
            "confidence": round(max(0.0, min(1.0, _as_float(item.get("confidence"), 0.0))), 3),
        })
    if not is_map:
        nodes = []
    return {
        "source": "qwen-local",
        "model": model,
        "isMap": is_map,
        "nodes": nodes,
        "elapsedMs": round(elapsed_ms, 1),
        "reviewRequired": True,
        "notConfirmed": True,
    }


def _prompt() -> str:
    names = "；".join(f"{name}->{tid}" for name, tid in TYPE_NAMES.items())
    return (
        "你是明日方舟地图截图识别器。只看图片，返回严格 JSON，不要 markdown。\n"
        "格式：{\"isMap\":true|false,\"nodes\":[{\"x\":0..1,\"y\":0..1,"
        "\"label\":\"原图中文标签\",\"type\":\"规范类型\",\"confidence\":0..1}]}。\n"
        "若图片不是明日方舟路线图，必须 isMap=false 且 nodes=[]。\n"
        "规范中文名与类型：\n" + names + "\n"
        "看不清/不认识的节点 type=unknown，不要猜，不要补迷雾，不要输出 confirmed。"
        "不要把通用“出口”当成险路尽头；出口种类按可见标签选择。"
    )


def analyze_image_bytes(image_bytes: bytes, *,
                        model: Optional[str] = None,
                        timeout: Optional[float] = None,
                        endpoint: Optional[str] = None) -> Dict[str, Any]:
    if not image_bytes:
        raise QwenError("图片为空")
    model = model or DEFAULT_MODEL
    timeout = DEFAULT_TIMEOUT if timeout is None else timeout
    endpoint = (endpoint or DEFAULT_ENDPOINT).rstrip("/")
    b64 = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": "只输出合法 JSON；不要解释。"},
            {"role": "user", "content": _prompt(), "images": [b64]},
        ],
        "options": {"temperature": 0, "num_predict": 2048, "num_ctx": 8192},
    }
    req = urllib.request.Request(
        endpoint + "/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        raise QwenError(f"本地 Ollama 不可用或超时：{exc}") from exc
    except TimeoutError as exc:
        raise QwenError("本地 Qwen 超时") from exc
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise QwenError("Ollama 响应不是 JSON") from exc
    message = envelope.get("message") if isinstance(envelope, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        err = envelope.get("error") if isinstance(envelope, dict) else None
        raise QwenError(str(err or "Qwen 没有返回内容"))
    try:
        data = json.loads(_strip_fences(content))
    except json.JSONDecodeError as exc:
        raise QwenError("Qwen 输出不是合法 JSON（已保留旧状态）") from exc
    return _normalize_result(data, model, elapsed_ms)
