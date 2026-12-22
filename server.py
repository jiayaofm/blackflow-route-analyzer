#!/usr/bin/env python3
"""黑流树海路线分析器 · 本地服务（仅 Python 标准库）。

* 静态文件：``web/``
* ``GET  /api/data`` → 四份配置种子 + 地图默认值，供前端填充下拉框
* ``POST /api/plan`` → 调用 :mod:`planner` 返回下一步 + top-K 路线
* ``GET  /api/health`` → 存活检查

默认监听 http://127.0.0.1:4180/，只绑定回环地址，不对外暴露。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import threading
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
WEB_DIR = os.path.join(BASE_DIR, "web")
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import planner  # noqa: E402  (需要先补 sys.path)
import rules  # noqa: E402
import vision  # noqa: E402
import template_match  # noqa: E402
import capture_win  # noqa: E402
import qwen_vision  # noqa: E402
import ds_vision  # noqa: E402

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4180

DATA_FILES = {
    "nodes": "nodes.json",
    "squads": "squads.json",
    "relics": "relics.json",
    "endings": "endings.json",
    "rulebook": "rulebook.json",
    "valuations": "valuations.json",
}


class ApiError(Exception):
    """可预期的 4xx 错误。"""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_data() -> Dict[str, Any]:
    """每次请求都重新读盘，改 JSON 不用重启服务（P0 调参方便）。"""
    data: Dict[str, Any] = {}
    for key, filename in DATA_FILES.items():
        path = os.path.join(DATA_DIR, filename)
        try:
            data[key] = read_json(path)
        except FileNotFoundError:
            raise ApiError(f"缺少数据文件：{filename}", status=500)
        except json.JSONDecodeError as exc:
            raise ApiError(f"{filename} 不是合法 JSON：{exc}", status=500)
    return data


def handle_plan(payload: Dict[str, Any]) -> Dict[str, Any]:
    """state v2 优先；旧的扁平 map 自动迁移（会提示需人工确认）。"""
    if not isinstance(payload, dict):
        raise ApiError("请求体必须是 JSON 对象")
    data = load_data()
    warnings: list = []
    if isinstance(payload.get("state"), dict):
        raw_state = payload["state"]
    elif payload.get("schemaVersion") == 2 and isinstance(payload.get("nodes"), list):
        raw_state = payload
    elif isinstance(payload.get("map"), dict):
        raw_state = rules.legacy_map_to_state(payload, data["nodes"], warnings)
    elif isinstance(payload.get("nodes"), list):
        raw_state = rules.legacy_map_to_state(payload, data["nodes"], warnings)
    else:
        raise ApiError("缺少 state（或旧的 map/nodes 字段）")

    import movement_history
    history = movement_history.prepare(raw_state)
    result = planner.plan_state(
        raw_state, history_advice=history,
        nodes_data=data["nodes"],
        squads_data=data["squads"],
        relics_data=data["relics"],
        endings_data=data["endings"],
        valuations=data["valuations"],
        rulebook=data["rulebook"],
        top_k=int(payload.get("topK", planner.DEFAULT_TOP_K)),
        next_k=int(payload.get("nextK", planner.DEFAULT_NEXT_K)),
    )
    if history:
        result["movementAdvice"] = history.overview()
    if warnings:
        result.setdefault("warnings", [])
        result["warnings"] = warnings + result["warnings"]
    return result


#: /api/analyze 允许的最大请求体（截图 base64 膨胀约 1.37 倍）
MAX_ANALYZE_BYTES = 24 * 1024 * 1024


def _strip_data_url(text: str) -> str:
    text = text.strip()
    if text.startswith("data:"):
        comma = text.find(",")
        if comma < 0:
            raise ApiError("data URL 格式不对")
        return text[comma + 1:]
    return text


_TEMPLATES: Optional[List[Dict[str, Any]]] = None


def handle_templates(payload: Dict[str, Any]) -> Dict[str, Any]:
    """本地 lubiao 模板匹配；只返回候选，绝不自动应用。"""
    global _TEMPLATES
    if _TEMPLATES is None:
        _TEMPLATES = template_match.load_templates()
    raw = payload.get("nodes") or []
    if not isinstance(raw, list) or not (3 <= len(raw) <= 60):
        raise ApiError("nodes 需要 3–60 个点")
    observed = []
    for n in raw:
        try:
            x, y = float(n.get("x")), float(n.get("y"))
        except (TypeError, ValueError, AttributeError):
            raise ApiError("节点坐标非法")
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ApiError("节点坐标需归一化到 0–1")
        observed.append((x, y))
    edges = payload.get("edges") or []
    if not isinstance(edges, list):
        raise ApiError("edges 非法")
    layer = payload.get("layer")
    section = payload.get("section") or None
    current_raw = payload.get("currentIndex")
    try:
        current_index = int(current_raw) if current_raw is not None else None
    except (TypeError, ValueError):
        current_index = None
    if current_index is not None and not (0 <= current_index < len(observed)):
        raise ApiError("currentIndex 越界")
    spacing_x_raw = payload.get("gridSpacingX")
    spacing_y_raw = payload.get("gridSpacingY")
    spacing_raw = spacing_x_raw or payload.get("gridSpacing")
    try:
        grid_spacing = float(spacing_raw) if spacing_raw else None
    except (TypeError, ValueError):
        grid_spacing = None
    try:
        grid_spacing_x = float(spacing_x_raw) if spacing_x_raw else None
        grid_spacing_y = float(spacing_y_raw) if spacing_y_raw else None
    except (TypeError, ValueError):
        grid_spacing_x = grid_spacing_y = None
    result = template_match.match_templates(
        observed, _TEMPLATES, top=int(payload.get("top") or 3),
        layer=int(layer) if layer not in (None, "", "unknown") else None,
        section=section if section in ("I", "II", "III", "IV", "V", "recall") else None,
        observed_edges=[[int(a), int(b)] for a, b in edges if isinstance(a, int) and isinstance(b, int)],
        current_index=current_index, grid_spacing=grid_spacing,
        image_width=payload.get("imageWidth"), image_height=payload.get("imageHeight"),
        grid_spacing_x=grid_spacing_x, grid_spacing_y=grid_spacing_y,
    )
    result["templateSource"] = "lubiao-local"
    result["typesAuthority"] = "inferred-structure-only"
    return result


def handle_qwen(payload: Dict[str, Any]) -> Dict[str, Any]:
    """视觉候选分析：本地 Qwen（默认）或 DeepSeek 线上；都不写地图/确认字段。"""
    raw = payload.get("imageBase64") or payload.get("image")
    if not isinstance(raw, str) or not raw.strip():
        raise ApiError("JSON 里缺少 imageBase64 字段")
    try:
        blob = base64.b64decode(_strip_data_url(raw), validate=False)
    except Exception:
        raise ApiError("imageBase64 不是合法的 base64")
    provider = str(payload.get("provider") or "local").strip().lower()
    if provider in ("deepseek", "ds", "deepseek-online"):
        frame = payload.get("frame") if isinstance(payload.get("frame"), dict) else {}
        crop = payload.get("crop") if isinstance(payload.get("crop"), dict) else None
        try:
            return ds_vision.analyze_image_bytes(
                blob,
                mime=str(payload.get("mime") or "image/png"),
                frame=frame,
                crop=crop,
            )
        except ds_vision.VisionApiError as exc:
            body = exc.as_dict()
            status = 503 if exc.code in ("no-key", "auth") else 422
            raise ApiError(json.dumps(body, ensure_ascii=False), status=status)
    if provider not in ("local", "qwen", "qwen-local"):
        raise ApiError(f"未知识图 provider：{provider}")
    try:
        return qwen_vision.analyze_image_bytes(blob)
    except qwen_vision.QwenError as exc:
        raise ApiError(str(exc), status=422)
    except Exception as exc:  # pragma: no cover - provider failure
        traceback.print_exc()
        raise ApiError(f"Qwen 失败：{exc}", status=500)


def handle_analyze(image_bytes: bytes) -> Dict[str, Any]:
    """把一张 PNG 截图识别成地图 JSON（节点 + 连通关系 + 叠加预览图）。"""
    if not image_bytes:
        raise ApiError("请求体为空：请以 image/png 原始字节或 JSON 的 imageBase64 提交")
    data = load_data()
    palette = vision.palette_from_nodes(data["nodes"])
    try:
        result = vision.analyze_png(image_bytes, palette)
    except vision.VisionError as exc:
        raise ApiError(str(exc), status=422)
    except Exception as exc:  # pragma: no cover - 兜底
        traceback.print_exc()
        raise ApiError(f"识别失败：{exc}", status=500)

    encode_started = time.perf_counter()
    overlay_bytes = result["overlay"]
    result["overlay"] = "data:image/png;base64," + base64.b64encode(overlay_bytes).decode("ascii")
    encode_ms = round((time.perf_counter() - encode_started) * 1000, 1)
    result["paletteSize"] = len(palette)
    result.setdefault("timings", {})
    result["timings"]["previewEncodeMs"] = encode_ms
    result["timings"]["overlayBytes"] = len(overlay_bytes)
    result["timings"]["totalServerMs"] = round(
        result["timings"].get("totalMs", 0.0) + encode_ms, 1
    )
    result["observationBase"] = {
        "original": {"width": result.get("width"), "height": result.get("height")},
        "analysis": {"width": result.get("analysisWidth"), "height": result.get("analysisHeight")},
        "scale": result.get("scale"),
    }
    return result


# ---------------------------------------------------------------------------
# P2 捕获服务（按钮/热键共用同一个 capture 函数）
# ---------------------------------------------------------------------------


#: 地图证据阈值：暗色商店/追猎也可能 meanLuma 低，不能只靠亮度
MAP_MIN_NODES = 3
MAP_MIN_EDGES = 1
MAP_MIN_KNOWN = 1
MAP_MIN_KNOWN_RATIO = 0.4
MAP_MIN_TYPE_CONFIDENCE = 0.55
MAP_UNKNOWN_TYPES = {"", "unknown", "未知"}
MAP_STRONG_NODES = 8
MAP_STRONG_EDGES = 4
MAP_MAX_NODES = 24
MAP_MAX_EDGES = 40


def classify_capture_result(result: Dict[str, Any]) -> tuple:
    """返回 (kind, evidence)：map / recognition-failed / screen-not-map。"""
    nodes = result.get("nodes") or []
    edges = result.get("edges") or []
    known = [n for n in nodes
             if str(n.get("type") or "") not in MAP_UNKNOWN_TYPES
             and float(n.get("confidence") or 0) >= MAP_MIN_TYPE_CONFIDENCE]
    ratio = (len(known) / len(nodes)) if nodes else 0.0
    evidence = {
        "nodes": len(nodes), "edges": len(edges),
        "knownTypes": len(known), "knownRatio": round(ratio, 3),
        "minNodes": MAP_MIN_NODES, "minEdges": MAP_MIN_EDGES,
        "strongNodes": MAP_STRONG_NODES, "strongEdges": MAP_STRONG_EDGES,
        "maxNodes": MAP_MAX_NODES, "maxEdges": MAP_MAX_EDGES,
        "minTypeConfidence": MAP_MIN_TYPE_CONFIDENCE,
    }
    if len(nodes) > MAP_MAX_NODES or len(edges) > MAP_MAX_EDGES:
        evidence["reason"] = f"候选过多（{len(nodes)} 节点/{len(edges)} 通路），更像商店/战斗界面"
        return "screen-not-map", evidence
    mean_luma = float(result.get("meanLuma") or 0)
    evidence["meanLuma"] = mean_luma
    if mean_luma >= 34 and len(nodes) >= 8:
        evidence["reason"] = f"画面偏亮（meanLuma {mean_luma}）且候选密集，更像商店/战斗 UI"
        return "screen-not-map", evidence
    grid = result.get("grid") or {}
    grid_ok = bool(grid and grid.get("inliersX", 0) >= 5 and grid.get("inliersY", 0) >= 5
                   and grid.get("residualX", 1) <= 0.025 and grid.get("residualY", 1) <= 0.03)
    if grid_ok and len(nodes) >= 6:
        evidence["draft"] = True
        evidence["grid"] = {"inliersX": grid.get("inliersX"), "inliersY": grid.get("inliersY"),
                            "residualX": grid.get("residualX"), "residualY": grid.get("residualY")}
        return "map", evidence
    if len(nodes) >= MAP_STRONG_NODES and len(edges) >= MAP_STRONG_EDGES:
        return "map", evidence
    if (len(nodes) >= MAP_MIN_NODES and len(edges) >= MAP_MIN_EDGES
            and len(known) >= MAP_MIN_KNOWN and ratio >= MAP_MIN_KNOWN_RATIO):
        return "map", evidence
    if len(nodes) >= MAP_MIN_NODES and (len(edges) >= MAP_MIN_EDGES or len(known) > 0):
        evidence["reason"] = (f"只找到 {len(nodes)} 节点/{len(edges)} 通路，"
                              f"已知类型 {len(known)}/{len(nodes)}")
        return "recognition-failed", evidence
    evidence["reason"] = f"证据不足（{len(nodes)} 节点/{len(edges)} 通路），不能确定页面"
    return "uncertain", evidence


def is_map_result(result: Dict[str, Any]) -> tuple:
    kind, evidence = classify_capture_result(result)
    return kind == "map", evidence


class CaptureService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.hotkey = capture_win.HotkeyManager()
        self.pending: Dict[str, Any] = {}
        self.started = False

    def start(self) -> None:
        if self.started:
            return
        cfg = capture_win.load_config()
        self.hotkey.start((cfg.get("hotkey") or {}).get("combo") or capture_win.DEFAULT_HOTKEY,
                          self._hotkey_capture)
        self.started = True

    def _hotkey_capture(self) -> None:
        self.capture("hotkey", revision=None)

    def capture(self, source: str, revision: Any = None) -> Dict[str, Any]:
        capture_id = capture_win.new_capture_id()
        if not self._lock.acquire(blocking=False):
            payload = {"ok": False, "captureId": capture_id, "source": source,
                       "revision": revision,
                       "error": {"code": "capture-busy", "message": "上一次捕获尚未结束"}}
            if source == "hotkey":
                self.pending = {**payload, "timestamp": time.time()}
            return payload
        try:
            binding = capture_win.validate_binding()
            frame = capture_win.capture_window(binding["hwnd"], allow_activate=True)
            png = vision.encode_png(vision.Image(frame["width"], frame["height"],
                                                 bytearray(frame["rgb"])))
            result = handle_analyze(png)
            decision, map_evidence = classify_capture_result(result)
            if decision != "map":
                payload = {
                    "ok": False, "captureId": capture_id, "source": source,
                    "revision": revision, "timestamp": time.time(),
                    "imageBase64": base64.b64encode(png).decode("ascii"),
                    "window": {"hwnd": binding.get("hwnd"), "pid": binding.get("pid"),
                               "process": binding.get("process"), "title": binding.get("title")},
                    "capture": {"width": frame["width"], "height": frame["height"],
                                "method": frame["method"],
                                "activated": frame.get("activated", False),
                                "meanLuma": frame.get("meanLuma")},
                    "error": {
                        "code": decision,
                        "message": (
                            f"识别失败：只找到 {map_evidence['nodes']} 节点/"
                            f"{map_evidence['edges']} 通路，请确认地图完整/缩放"
                            if decision == "recognition-failed"
                            else ("无法确定画面是否为路线图，请重截或人工核对"
                                  if decision == "uncertain"
                                  else "未识别到地图（可能不在路线图界面），请切到路线图后重试")
                        ),
                        "detail": map_evidence,
                    },
                    "debug": {"overlay": result.get("overlay"),
                              "nodes": result.get("nodes") or [],
                              "edges": result.get("edges") or []},
                }
                print(f"[capture] source={source} id={capture_id} rejected={decision} "
                      f"nodes={map_evidence['nodes']} edges={map_evidence['edges']}", file=sys.stderr)
                if source == "hotkey":
                    self.pending = payload
                return payload
            payload = {
                **result,
                "ok": True,
                "captureId": capture_id,
                "source": source,
                "revision": revision,
                "timestamp": time.time(),
                "imageBase64": base64.b64encode(png).decode("ascii"),
                "window": {"hwnd": binding.get("hwnd"), "pid": binding.get("pid"),
                           "process": binding.get("process"), "title": binding.get("title")},
                "capture": {"width": frame["width"], "height": frame["height"],
                            "method": frame["method"], "activated": frame.get("activated", False),
                            "meanLuma": frame.get("meanLuma")},
                "mapEvidence": map_evidence,
                "draft": bool(map_evidence.get("draft")),
            }
            print(f"[capture] source={source} id={capture_id} window={binding.get('process')} "
                  f"{frame['width']}x{frame['height']} method={frame['method']}", file=sys.stderr)
        except capture_win.CaptureError as exc:
            payload = {"ok": False, "captureId": capture_id, "source": source,
                       "revision": revision, "timestamp": time.time(),
                       "error": exc.as_dict()}
            print(f"[capture] source={source} id={capture_id} failed={exc.code}", file=sys.stderr)
        except ApiError as exc:
            payload = {"ok": False, "captureId": capture_id, "source": source,
                       "revision": revision, "timestamp": time.time(),
                       "error": {"code": "analyze-failed", "message": str(exc)}}
        except Exception as exc:  # pragma: no cover - 兜底
            traceback.print_exc()
            payload = {"ok": False, "captureId": capture_id, "source": source,
                       "revision": revision, "timestamp": time.time(),
                       "error": {"code": "capture-failed", "message": str(exc)}}
        finally:
            self._lock.release()
        if source == "hotkey":
            self.pending = payload
        return payload

    def status(self) -> Dict[str, Any]:
        cfg = capture_win.load_config()
        return {
            "binding": cfg.get("window"),
            "hotkey": self.hotkey.status(),
            "processPatterns": cfg.get("processPatterns"),
            "allowAnyWindow": bool(cfg.get("allowAnyWindow")),
            "platform": "windows" if capture_win.IS_WINDOWS else sys.platform,
        }

    def windows(self) -> Dict[str, Any]:
        cfg = capture_win.load_config()
        candidates = capture_win.discover_candidates(cfg)
        return {"candidates": candidates, "count": len(candidates)}

    def bind(self, hwnd: int) -> Dict[str, Any]:
        capture_win.bind_window(hwnd)
        return self.status()

    def set_hotkey(self, combo: str) -> Dict[str, Any]:
        old = self.hotkey.combo or (capture_win.load_config().get("hotkey") or {}).get("combo")
        capture_win.parse_hotkey(combo)  # 先校验，失败不改变现状
        self.hotkey.start(combo, self._hotkey_capture)
        if self.hotkey.error:
            error = self.hotkey.error
            if old:
                self.hotkey.start(old, self._hotkey_capture)
            return {"ok": False, "error": error, "status": self.status()}
        cfg = capture_win.load_config()
        cfg.setdefault("hotkey", {})["combo"] = self.hotkey.combo
        capture_win.save_config(cfg)
        return {"ok": True, "status": self.status()}


CAPTURE = CaptureService()




def local_request_allowed(headers) -> bool:
    from urllib.parse import urlparse
    host = urlparse("//" + (headers.get("Host") or "")).hostname or ""
    if host.lower() not in ("127.0.0.1", "localhost", "::1"):
        return False
    origin = headers.get("Origin")
    if origin:
        origin_host = (urlparse(origin).hostname or "").lower()
        if origin_host not in ("127.0.0.1", "localhost", "::1"):
            return False
    if (headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
        return False
    return True


class Handler(SimpleHTTPRequestHandler):
    server_version = "BlackflowRoute/0.5.6"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    # -- 工具 -------------------------------------------------------------
    def _send_json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False, indent=None).encode("utf-8")
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self, max_bytes: int) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError("Content-Length 非法")
        if length <= 0:
            raise ApiError("请求体为空")
        if length > max_bytes:
            raise ApiError(f"请求体过大（上限 {max_bytes // (1024 * 1024)}MB）", status=413)
        return self.rfile.read(length)

    def _require_local(self) -> None:
        if not local_request_allowed(self.headers):
            raise ApiError("捕获接口只接受本机同源请求", status=403)

    def _read_json_body(self) -> Dict[str, Any]:
        return self._read_json_body_with_limit(8 * 1024 * 1024)

    def _read_json_body_with_limit(self, max_bytes: int) -> Dict[str, Any]:
        raw = self._read_body(max_bytes)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(f"请求体不是合法 UTF-8 JSON：{exc}")

    # -- 路由 -------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 (http.server 约定)
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/health":
                self._send_json({"ok": True, "version": self.server_version, "features": ["plan", "analyze", "capture", "qwen", "vision-status"]})
                return
            if path == "/api/data":
                self._send_json(self._build_data_payload())
                return
            if path == "/api/vision/status":
                self._require_local()
                try:
                    ds_status = ds_vision.public_status()
                except Exception as exc:  # pragma: no cover - 配置读取失败
                    ds_status = {"configured": False, "error": str(exc)[:120]}
                self._send_json({
                    "providers": {
                        "local": {"configured": True, "model": qwen_vision.DEFAULT_MODEL},
                        "deepseek": ds_status,
                    },
                    "default": "local",
                })
                return
            if path in ("/api/capture/status", "/api/capture/windows", "/api/capture/pending"):
                self._require_local()
                if path == "/api/capture/status":
                    self._send_json(CAPTURE.status())
                elif path == "/api/capture/windows":
                    self._send_json(CAPTURE.windows())
                else:
                    self._send_json({"pending": CAPTURE.pending or None})
                return
            if path in ("/", "/index.html"):
                self.path = "/index.html"
            super().do_GET()
        except ApiError as exc:
            self._send_json({"error": str(exc)}, status=exc.status)
        except Exception:  # pragma: no cover - 兜底
            traceback.print_exc()
            self._send_json({"error": "服务器内部错误"}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        capture_paths = ("/api/capture", "/api/capture/bind", "/api/capture/hotkey")
        template_paths = ("/api/templates/match",)
        qwen_paths = ("/api/qwen/analyze",)
        if path in ("/api/history/summary", "/api/history/record"):
            try:
                self._require_local()
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + self.headers.get("Host", ""):
                    raise ApiError("实战库只接受本机同源请求", status=403)
                import history_db
                body = self._read_json_body_with_limit(256 * 1024)
                if path.endswith("/record"):
                    result = history_db.record(body)
                else:
                    result = history_db.summary()
                self._send_json(result)
            except ApiError as exc:
                self._send_json({"error": str(exc)}, status=exc.status)
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                self._send_json({"error": "请核对局号、已选节点、移动方式和实际行动力"}, status=400)
            except Exception:
                traceback.print_exc()
                self._send_json({"error": "本地数据库暂不可用，路线规划仍可使用"}, status=503)
            return
        if path == "/api/fog":
            try:
                self._require_local()
                from fog_inference import infer
                result = infer(self._read_json_body_with_limit(256 * 1024))
            except ApiError as exc:
                self._send_json({"error": str(exc)}, status=exc.status)
                return
            except (ValueError, KeyError, AttributeError, TypeError):
                self._send_json({"error": "迷雾推算输入不合法"}, status=400)
                return
            self._send_json(result)
            return
        if path == "/api/memory/snapshot":
            try:
                self._require_local()
                host = self.headers.get("Host", "")
                if (self.client_address[0] not in ("127.0.0.1", "::1")
                        or self.headers.get("Origin") != "http://" + host
                        or self.headers.get("X-Blackflow-Read") != "once"
                        or self.headers.get_content_type() != "application/json"):
                    raise ApiError("仅允许本机页面手动读取", status=403)
                body = self._read_json_body_with_limit(128)
                if (not isinstance(body, dict) or set(body) != {"consent"}
                        or type(body["consent"]) is not bool):
                    raise ApiError("读取参数无效")
                from memory_sync import sync
                self._send_json(sync(body["consent"]))
            except ApiError as exc:
                self._send_json({"error": str(exc)}, status=exc.status)
            except Exception:
                self._send_json({"status": "unknown", "reason": "read-error"}, status=500)
            return
        if path not in ("/api/plan", "/api/analyze") + capture_paths + template_paths + qwen_paths:
            self._send_json({"error": "未知接口"}, status=404)
            return
        try:
            if path in template_paths:
                self._require_local()
                self._send_json(handle_templates(self._read_json_body_with_limit(128 * 1024)))
                return
            if path in qwen_paths:
                self._require_local()
                self._send_json(handle_qwen(self._read_json_body_with_limit(MAX_ANALYZE_BYTES)))
                return
            if path in capture_paths:
                self._require_local()
                payload = self._read_json_body_with_limit(64 * 1024)
                if path == "/api/capture":
                    self._send_json(CAPTURE.capture("button", payload.get("revision")))
                elif path == "/api/capture/bind":
                    try:
                        self._send_json(CAPTURE.bind(int(payload.get("hwnd") or 0)))
                    except (TypeError, ValueError):
                        raise ApiError("hwnd 非法")
                else:
                    combo = str(payload.get("combo") or "")
                    try:
                        self._send_json(CAPTURE.set_hotkey(combo))
                    except capture_win.CaptureError as exc:
                        self._send_json({"ok": False, "error": exc.as_dict(),
                                         "status": CAPTURE.status()}, status=400)
                return
            if path == "/api/plan":
                payload = self._read_json_body()
                if isinstance(payload, dict):
                    state = payload.get("state") if isinstance(payload.get("state"), dict) else payload
                    if state.get("useHistory") is True or state.get("previewHistory") is True:
                        self._require_local()
                        origin = self.headers.get("Origin")
                        if origin and origin != "http://" + self.headers.get("Host", ""):
                            raise ApiError("实战库只接受本机同源请求", status=403)
                self._send_json(handle_plan(payload))
                return
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype == "image/png":
                self._send_json(handle_analyze(self._read_body(MAX_ANALYZE_BYTES)))
                return
            payload = self._read_json_body_with_limit(MAX_ANALYZE_BYTES)
            raw = payload.get("imageBase64") or payload.get("image")
            if not isinstance(raw, str) or not raw.strip():
                raise ApiError("JSON 里缺少 imageBase64 字段")
            try:
                blob = base64.b64decode(_strip_data_url(raw), validate=False)
            except Exception:
                raise ApiError("imageBase64 不是合法的 base64")
            self._send_json(handle_analyze(blob))
        except ApiError as exc:
            self._send_json({"error": str(exc)}, status=exc.status)
        except Exception as exc:  # pragma: no cover - 兜底
            traceback.print_exc()
            self._send_json({"error": f"请求处理失败：{exc}"}, status=500)

    # -- 辅助 -------------------------------------------------------------
    @staticmethod
    def _build_data_payload() -> Dict[str, Any]:
        data = load_data()
        return {
            "serviceVersion": Handler.server_version,
            "nodes": data["nodes"],
            "squads": data["squads"],
            "relics": data["relics"],
            "endings": data["endings"],
            "rulebook": data["rulebook"],
            "valuations": data["valuations"],
            "defaults": {
                "layer": 2,
                "ap": 5,
                "difficulty": (data["nodes"].get("difficulty") or {}).get("default", 16),
                "riskMode": "aggressive",
                "squadId": _default_squad_id(data["squads"]),
                "endingId": (data["endings"][0]["id"] if data["endings"] else None),
                "currentConfirmed": False,
                "civilizationTier": "unknown",
            },
            "meta": {
                "scoreLabel": planner.SCORE_LABEL,
                "schemaVersion": rules.SCHEMA_VERSION,
                "disclaimer": "启发式收益评分，未校准；不是期望收益/胜率",
            },
        }

    def end_headers(self) -> None:
        # 本地开发：禁用缓存，改样式 / 改 JSON 立即生效
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


def _default_squad_id(squads: list) -> Any:
    for squad in squads or []:
        if squad.get("primary"):
            return squad.get("id")
    return squads[0]["id"] if squads else None


def build_server(host: str, port: int) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(description="黑流树海路线分析器 · 本地服务")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"监听地址（默认 {DEFAULT_HOST}）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    args = parser.parse_args(argv)

    if not os.path.isdir(WEB_DIR):
        print(f"[x] 找不到 web 目录：{WEB_DIR}", file=sys.stderr)
        return 2
    for key, filename in DATA_FILES.items():
        if not os.path.isfile(os.path.join(DATA_DIR, filename)):
            print(f"[x] 缺少数据文件：{os.path.join(DATA_DIR, filename)}", file=sys.stderr)
            return 2

    try:
        httpd = build_server(args.host, args.port)
    except OSError as exc:
        print(f"[x] 端口 {args.port} 无法监听：{exc}", file=sys.stderr)
        print(f"    换个端口试试：python server.py --port {args.port + 1}", file=sys.stderr)
        return 1

    url = f"http://{args.host}:{args.port}/"
    print(f"黑流树海路线分析器 v{Handler.server_version.split('/')[-1]}")
    print(f"  数据目录 : {DATA_DIR}")
    print(f"  页面目录 : {WEB_DIR}")
    print(f"  打开地址 : {url}")
    print("  Ctrl+C 退出")
    if not args.no_browser:
        _open_browser(url)
    CAPTURE.start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")
    finally:
        CAPTURE.hotkey.stop()
        httpd.server_close()
    return 0


def _open_browser(url: str) -> None:
    """可选：启动后打开默认浏览器；失败静默忽略。"""
    try:
        import webbrowser

        webbrowser.open(url)
    except Exception:  # pragma: no cover - 无浏览器环境
        pass


if __name__ == "__main__":
    raise SystemExit(main())
