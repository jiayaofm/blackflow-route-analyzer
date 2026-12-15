"""规则语义层（纯函数，无 IO）：state schema、迁移、合法动作、结算。

分成两层，互不混写：

* **规则**（本模块 + data/rulebook.json）：触发条件、状态变化、验证状态。
* **估值**（data/valuations.json + planner.py）：所有 baseValue / bias / 先验，
  统一标 ``heuristic_unvalidated``，只用于排序，不是校准期望收益。

v2 状态要点：

* 难度分档 ``difficulty`` ∈ {0, 12, 16}，独立于楼层 layer。
* 风险偏好：``riskMode`` ∈ {aggressive, conservative}，默认 aggressive；
  合法性是唯一硬约束，追猎路线不会被"留 AP 给出口"的启发式剪掉。
* 资源向量：源石锭 / 希望 / 生命 / 加工品+次数 / 追猎次数，仅记录与展示；
  本模型只对「影响 AP、合法性、出口结算」的效果建模（例如文明开化的理想源返还）。
* 节点状态：revealed（游戏迷雾）/ confirmed（识别确认）/ completed（已完成）/
  repeatable（可重复）/ idealSource（实托邦理想源）。
* 观察与状态分离：``observation`` 记录截图来源、原始尺寸、ROI、缩放、相似度；
  相似度不是概率。
"""

from __future__ import annotations

import heapq
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = 2

HUNT_MODES = ("auto", "avoid", "allow", "prefer")
RISK_MODES = ("aggressive", "conservative")
UNKNOWN_KINDS = ("combat", "event")
EXIT_KINDS = ("safe", "boss")
DIFFICULTY_LEVELS = (0, 12, 16)
CIVILIZATION_TIERS = ("unknown", 0, 1, 2)

DEFAULT_EDGE_CELLS = 1
MAX_EDGE_CELLS = 9
AP_CAP = 30


class RulesError(Exception):
    """状态/动作不合法。"""


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _num(value: Any, default: float = 0.0) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    if f != f or f in (float("inf"), float("-inf")):
        return default
    return f


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def difficulty_code(value: Any, *, warnings: Optional[List[str]] = None) -> int:
    """按 N0–11、N12–15、N16 及以上分档，兼容旧存档 normal/n16。"""
    text = str(value).strip().lower() if value is not None else "0"
    if text in ("normal", "0", "", "none", "false"):
        return 0
    grade = _num(text.removeprefix("n"), -1)
    if grade < 0 and warnings is not None:
        warnings.append(f"未知难度 {value}，按 0（普通）处理。")
    return 16 if grade >= 16 else 12 if grade >= 12 else 0


def _civilization_tier(value: Any) -> int | str:
    """分队基础档是实测的 0，缺少等级时保留 unknown。"""
    if isinstance(value, bool) or value not in (0, 1, 2, "0", "1", "2"):
        return "unknown"
    return int(value)


def settlement_ap(ap_before: int, cost: int, refund: int = 0) -> int:
    """AP 结算顺序：扣除移动代价 → 节点效果（返还）→ 钳制。

    追猎判定发生在结算之后；因此「最后 1 AP 进入理想源并被返还」不会触发追猎。
    """
    return int(max(0, min(AP_CAP, _int(ap_before) - _int(cost) + _int(refund))))


# ---------------------------------------------------------------------------
# 类型辅助
# ---------------------------------------------------------------------------


def types_index(nodes_data: Optional[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    out: Dict[str, Mapping[str, Any]] = {}
    for entry in (nodes_data or {}).get("types", []) or []:
        tid = entry.get("id")
        if tid and str(tid) not in out:
            out[str(tid)] = entry
    return out


def is_exit_entry(entry: Optional[Mapping[str, Any]]) -> bool:
    if not entry:
        return False
    return entry.get("category") == "exit" or entry.get("exitKind") in EXIT_KINDS


def exit_kind_of(entry: Optional[Mapping[str, Any]]) -> Optional[str]:
    if not is_exit_entry(entry):
        return None
    kind = entry.get("exitKind")
    return kind if kind in EXIT_KINDS else "safe"


def is_legacy_ambiguous(entry: Optional[Mapping[str, Any]]) -> bool:
    return bool(entry and entry.get("legacy_ambiguous"))


def is_selectable(entry: Optional[Mapping[str, Any]]) -> bool:
    return not entry or entry.get("selectable", True) is not False


def is_ideal_source(node: Optional[Mapping[str, Any]], entry: Optional[Mapping[str, Any]] = None) -> bool:
    if not node:
        return False
    if node.get("idealSource"):
        return True
    return bool(entry and entry.get("id") == "ideal_source")


def node_entry(node: Optional[Mapping[str, Any]], nodes_data: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    if not node:
        return None
    return types_index(nodes_data).get(node.get("type"))


# ---------------------------------------------------------------------------
# 规范化 / 迁移
# ---------------------------------------------------------------------------


def _normalize_goods(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if isinstance(raw, str):
        # "名称:3, 名称2:1" 这种手填格式
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                name, uses = part.rsplit(":", 1)
            elif "：" in part:
                name, uses = part.rsplit("：", 1)
            else:
                name, uses = part, "1"
            out.append({"name": name.strip()[:40], "uses": int(_clamp(_int(uses, 1), 0, 99))})
        return out
    for item in raw or []:
        if isinstance(item, Mapping):
            out.append({"name": str(item.get("name") or "")[:40],
                        "uses": int(_clamp(_int(item.get("uses"), 1), 0, 99))})
        elif isinstance(item, (list, tuple)) and item:
            out.append({"name": str(item[0])[:40],
                        "uses": int(_clamp(_int(item[1] if len(item) > 1 else 1, 1), 0, 99))})
    return out


_CONFIRM_FIELDS = ("knowledgeReason", "typeStatus", "completionStatus", "existsConfirmed")


def confirmation_explicit(raw: Mapping[str, Any]) -> bool:
    """原始输入是否真的带过确认字段；归一化自身要幂等，二次归一化不能把 false 抬成 true。"""
    marker = raw.get("confirmationExplicit")
    values = any(raw.get(k) is not None for k in _CONFIRM_FIELDS)
    return bool(marker) or values


def _normalize_node(raw: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    nid = raw.get("id")
    if nid in (None, ""):
        return None
    nid = str(nid)
    tid = raw.get("type")
    if tid in (None, ""):
        tid = raw.get("typeId")
    tid = str(tid).strip() if tid not in (None, "") else "unknown"
    entry = types_index(nodes_data).get(tid)

    revealed_raw = raw.get("revealed")
    if tid == "unknown":
        revealed = False if revealed_raw is None else _bool(revealed_raw)
    else:
        revealed = True if revealed_raw is None else _bool(revealed_raw)

    kind = raw.get("unknownKind")
    if kind not in UNKNOWN_KINDS:
        kind = None
    if revealed:
        kind = None

    source = str(raw.get("source") or "manual")
    locked = _bool(raw.get("locked"), False)
    # 单一判据：显式 confirmed 或用户锁定才是 confirmed；
    # 仅当完全缺少 confirmed 时，手工 map 沿用旧默认；截图/检测来源默认 false。
    if "confirmed" in raw:
        confirmed = _bool(raw.get("confirmed"), False)
    else:
        confirmed = source == "manual"
    confirmed = confirmed or locked
    reviewed = (_bool(raw.get("reviewed"), False)
                or str(raw.get("status") or "") in ("agent-reviewed", "reviewed")
                or raw.get("typeStatus") == "reviewed")
    inferred = _bool(raw.get("inferred"), False)
    knowledge = raw.get("knowledgeReason")
    if knowledge not in ("game-fog", "recognition-uncertain", "template-inferred", "confirmed"):
        if source == "template":
            knowledge = "template-inferred"
        elif inferred:
            knowledge = "recognition-uncertain"
        else:
            knowledge = None
    exists = raw.get("existsConfirmed")
    if exists is None:
        exists = None if knowledge is None else (knowledge in ("game-fog", "confirmed"))
    type_status = raw.get("typeStatus")
    if type_status not in ("confirmed", "unknown", "recognition-uncertain", "reviewed"):
        type_status = None
    if type_status == "confirmed" and not confirmed:
        type_status = "reviewed" if reviewed else "unknown"
    if knowledge == "confirmed" and not confirmed:
        knowledge = "recognition-uncertain"
    completion_status = raw.get("completionStatus")
    if completion_status not in ("completed", "not-started", "current", "unknown"):
        completion_status = None
    if completion_status is None and _bool(raw.get("completed"), False):
        completion_status = "completed"
    return {
        "id": nid,
        "gridXY": raw.get("gridXY") if source == "memory" else None,
        "ending2Clue": (source == "memory" and tid == "random_event" and revealed
                        and raw.get("ending2Clue") is True),
        "ending2Entry": source == "memory" and raw.get("ending2Entry") is True,
        "ending4Prelude": source == "memory" and raw.get("ending4Prelude") is True,
        "x": _clamp(_num(raw.get("x"), 0.5), 0.0, 1.0),
        "y": _clamp(_num(raw.get("y"), 0.5), 0.0, 1.0),
        "type": tid,
        "revealed": revealed,
        "unknownKind": kind,
        "completed": _bool(raw.get("completed"), False),
        "repeatable": _bool(raw.get("repeatable"), bool((entry or {}).get("repeatable", False))),
        "idealSource": _bool(raw.get("idealSource"), False),
        "manualIdeal": raw.get("manualIdeal") is True,
        "confirmed": bool(confirmed),
        "locked": _bool(raw.get("locked"), False),
        "reviewed": bool(reviewed),
        "source": source,
        "similarity": _clamp(_num(raw.get("similarity"), 1.0), 0.0, 1.0),
        "inferred": inferred,
        "smallCircleGrid": _bool(raw.get("smallCircleGrid"), False),
        "status": str(raw.get("status") or "auto"),
        "knowledgeReason": knowledge,
        "existsConfirmed": exists,
        "typeStatus": type_status,
        "completionStatus": completion_status,
        # 记录原始输入里这几个确认字段是否真的出现过；归一化后所有键都会存在，
        # planner 不能靠“键存在”区分旧截图与显式确认数据。
        "confirmationExplicit": confirmation_explicit(raw),
        "observedId": raw.get("observedId"),
        "templateId": raw.get("templateId"),
        "pendingResolution": _bool(raw.get("pendingResolution"), False),
    }


def _normalize_edge(raw: Any) -> Optional[Dict[str, Any]]:
    a = b = None
    cells = DEFAULT_EDGE_CELLS
    observed = True
    if isinstance(raw, Mapping):
        a = raw.get("from", raw.get("a"))
        b = raw.get("to", raw.get("b"))
        cells = _int(raw.get("cells"), DEFAULT_EDGE_CELLS)
        observed = _bool(raw.get("observed"), True)
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        a, b = raw[0], raw[1]
        if len(raw) >= 3:
            cells = _int(raw[2], DEFAULT_EDGE_CELLS)
        if len(raw) >= 4:
            observed = _bool(raw[3], True)
    if a in (None, "") or b in (None, ""):
        return None
    a, b = str(a), str(b)
    if a == b:
        return None
    if a > b:
        a, b = b, a
    source = "manual"
    structure_status = "confirmed" if observed else "needs-review"
    cells_status = "confirmed" if observed else "needs-review"
    frame_id = template_id = template_version = None
    confirmation_source = None
    if isinstance(raw, Mapping):
        source = str(raw.get("source") or ("manual" if observed else "screenshot"))
        structure_status = str(raw.get("structureStatus") or structure_status)
        cells_status = str(raw.get("cellsStatus") or cells_status)
        frame_id = raw.get("frameId")
        template_id = raw.get("templateId")
        template_version = raw.get("templateVersion")
        confirmation_source = raw.get("confirmationSource")
    return {
        "from": a, "to": b,
        "cells": int(_clamp(cells, 1, MAX_EDGE_CELLS)),
        "observed": bool(observed),
        "source": source,
        "structureStatus": structure_status,
        "cellsStatus": cells_status,
        "frameId": str(frame_id) if frame_id else None,
        "templateId": str(template_id) if template_id else None,
        "templateVersion": str(template_version) if template_version else None,
        "confirmationSource": str(confirmation_source) if confirmation_source else None,
    }


def _normalize_constraints(raw: Any, warnings: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in raw or []:
        if not isinstance(item, Mapping):
            continue
        cid = str(item.get("id") or "")
        if not cid:
            warnings.append("约束缺少 id，已忽略。")
            continue
        scope = item.get("scope") if item.get("scope") in ("step", "layer", "run") else "layer"
        strength = item.get("strength") if item.get("strength") in ("hard", "soft") else "soft"
        predicate = item.get("predicate") if isinstance(item.get("predicate"), Mapping) else {"kind": "unknown"}
        status = item.get("status") if item.get("status") in ("verified", "pending", "unknown") else "pending"
        out.append({
            "id": cid,
            "scope": scope,
            "predicate": dict(predicate),
            "strength": strength,
            "source": str(item.get("source") or ""),
            "status": status,
            "note": str(item.get("note") or ""),
        })
    return out


def _normalize_observation(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    out: Dict[str, Any] = {}
    for key in ("frameId", "capturedAt", "source"):
        if raw.get(key) not in (None, ""):
            out[key] = str(raw.get(key))
    original = raw.get("original")
    if isinstance(original, Mapping):
        out["original"] = {
            "width": _int(original.get("width"), 0),
            "height": _int(original.get("height"), 0),
        }
    roi = raw.get("roi")
    if isinstance(roi, Mapping):
        out["roi"] = {k: _num(roi.get(k)) for k in ("x", "y", "w", "h") if roi.get(k) is not None}
    if raw.get("scale") is not None:
        out["scale"] = _num(raw.get("scale"), 1.0)
    if raw.get("similarity") is not None:
        out["similarity"] = _clamp(_num(raw.get("similarity")), 0.0, 1.0)
        out["similarityNote"] = "相似度是匹配得分，不是概率"
    if raw.get("manualConfirmedAt") is not None:
        out["manualConfirmedAt"] = str(raw.get("manualConfirmedAt"))
    return out


def normalize_state(raw: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]] = None,
                    warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    """把任意来源的 state 规范化为 v2（纯函数，不修改入参）。"""
    warn = warnings if warnings is not None else []
    if not isinstance(raw, Mapping):
        raise RulesError("state 必须是对象")
    version = _int(raw.get("schemaVersion"), 1)
    if version < SCHEMA_VERSION:
        warn.append(f"state 是旧版 schemaVersion={version}，已迁移到 v2；请重新确认当前位置、节点完成状态与难度。")

    nodes: List[Dict[str, Any]] = []
    seen = set()
    for item in raw.get("nodes") or []:
        if not isinstance(item, Mapping):
            continue
        node = _normalize_node(item, nodes_data)
        if node is None:
            continue
        if node["id"] in seen:
            warn.append(f"节点 id 重复，已忽略后一个：{node['id']}")
            continue
        seen.add(node["id"])
        nodes.append(node)

    # Old maps stored repeatable=False even for usable tunnels. Only a known
    # pair can offer re-entry at the current location.
    tunnels, _ = _tunnel_links(nodes)
    for node in nodes:
        if node["type"] == "winding_path":
            node["repeatable"] = node["id"] in tunnels

    edges: List[Dict[str, Any]] = []
    edge_keys = set()
    for item in raw.get("edges") or []:
        edge = _normalize_edge(item)
        if edge is None:
            continue
        if edge["from"] not in seen or edge["to"] not in seen:
            continue
        key = (edge["from"], edge["to"])
        if key in edge_keys:
            continue
        edge_keys.add(key)
        edges.append(edge)

    pending_nodes: List[Dict[str, Any]] = []
    for item in raw.get("pendingNodes") or []:
        if isinstance(item, Mapping):
            node = _normalize_node(item, nodes_data)
            if node is not None:
                node["pendingResolution"] = True
                pending_nodes.append(node)
    pending_edges: List[Dict[str, Any]] = []
    for item in raw.get("pendingEdges") or []:
        edge = _normalize_edge(item)
        if edge is not None:
            pending_edges.append(edge)

    current = raw.get("current")
    current = str(current) if current not in (None, "") else None
    if current is not None and current not in seen:
        warn.append("当前位置不在节点列表里，已清空。")
        current = None
    current_confirmed = _bool(raw.get("currentConfirmed"), False)
    if current is None:
        current_confirmed = False

    risk_mode = str(raw.get("riskMode") or "aggressive")
    if risk_mode not in RISK_MODES:
        warn.append(f"未知风险偏好 {risk_mode}，按 aggressive 处理。")
        risk_mode = "aggressive"

    hunt_mode = "auto"
    if isinstance(raw.get("huntPolicy"), Mapping):
        hunt_mode = str(raw["huntPolicy"].get("mode") or "auto")
    elif raw.get("huntMode"):
        hunt_mode = str(raw.get("huntMode"))
    if hunt_mode not in HUNT_MODES:
        warn.append(f"未知追猎偏好 {hunt_mode}，按 auto 处理。")
        hunt_mode = "auto"

    difficulty = difficulty_code(raw.get("difficulty"), warnings=warn)

    known_keys = {
        "schemaVersion", "layer", "ap", "difficulty", "riskMode", "current", "currentConfirmed",
        "squadId", "endingId", "relics", "relicIds", "huntPolicy", "huntMode", "goal",
        "constraints", "endingProgress", "resource", "civilization", "observation",
        "exited", "revision", "nodes", "edges", "nextLayerApDelta",
        "pendingNodes", "pendingEdges", "movementItems", "ownedParts", "economy",
        "comboReserve", "endingLanding", "endingMarks",
    }
    unsupported = sorted(set(raw.keys()) - known_keys)
    if unsupported:
        warn.append("state 含未支持字段，未参与计算也未静默保存：" + "、".join(unsupported))

    resource_raw = raw.get("resource") if isinstance(raw.get("resource"), Mapping) else {}
    cash = resource_raw.get("originium")
    sale = resource_raw.get("saleValue")
    civilization_raw = raw.get("civilization") if isinstance(raw.get("civilization"), Mapping) else {}
    tier = _civilization_tier(civilization_raw.get("tier"))

    goal_raw = raw.get("goal") if isinstance(raw.get("goal"), Mapping) else {}
    goal = {
        "requireExit": _bool(goal_raw.get("requireExit"), True),
        "exitKind": goal_raw.get("exitKind") if goal_raw.get("exitKind") in ("any", "safe", "boss") else "any",
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "layer": int(_clamp(_int(raw.get("layer"), 1), 1, 7)),
        "ap": int(_clamp(_int(raw.get("ap"), 0), 0, AP_CAP)),
        "difficulty": difficulty,
        "riskMode": risk_mode,
        "current": current,
        "currentConfirmed": bool(current_confirmed),
        "squadId": raw.get("squadId"),
        "endingId": raw.get("endingId"),
        "relicIds": [str(r) for r in (raw.get("relics") or raw.get("relicIds") or []) if r],
        "huntPolicy": {"mode": hunt_mode},
        "goal": goal,
        "constraints": _normalize_constraints(raw.get("constraints"), warn),
        "endingProgress": dict(raw.get("endingProgress") or {}),
        "comboReserve": raw.get("comboReserve") is not False,
        "endingMarks": (dict(raw["endingMarks"]) if isinstance(raw.get("endingMarks"), Mapping) else {}),
        "endingLanding": raw.get("endingLanding") if isinstance(raw.get("endingLanding"), str) else None,
        "resource": {
            "originium": int(_clamp(_int(resource_raw.get("originium"), 0), 0, 999)),
            "originiumKnown": (resource_raw.get("originiumKnown", True) is True and
                                type(cash) is int and 0 <= cash <= 999),
            "inventoryKnown": resource_raw.get("inventoryKnown", True) is True,
            "saleValue": sale if type(sale) is int and 0 <= sale <= 99999 else None,
            "hope": int(_clamp(_int(resource_raw.get("hope"), 0), 0, 999)),
            "life": int(_clamp(_int(resource_raw.get("life"), 0), 0, 99)),
            "huntCount": int(_clamp(_int(resource_raw.get("huntCount"), 0), 0, 99)),
            "collectibles": int(_clamp(_int(resource_raw.get("collectibles"), 0), 0, 9999)),
            "goods": _normalize_goods(resource_raw.get("goods")),
        },
        "nextLayerApDelta": int(_clamp(_int(
            raw.get("nextLayerApDelta", resource_raw.get("nextLayerApDelta")), 0), -10, 10)),
        "civilization": {
            "tier": tier,
            "unlocked": _bool(civilization_raw.get("unlocked"), True),
        },
        "observation": _normalize_observation(raw.get("observation")),
        "exited": _bool(raw.get("exited"), False),
        "revision": _int(raw.get("revision"), 0),
        "nodes": nodes,
        "edges": edges,
        "pendingNodes": pending_nodes,
        "pendingEdges": pending_edges,
    }


def legacy_map_to_state(payload: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]] = None,
                        warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    """把 P0/P1 的扁平 map JSON 迁移为 v2 state；不静默猜测语义。"""
    warn = warnings if warnings is not None else []
    src: Mapping[str, Any] = payload.get("map") if isinstance(payload.get("map"), Mapping) else payload
    nodes = []
    for item in src.get("nodes") or []:
        if not isinstance(item, Mapping):
            continue
        nodes.append({
            "id": item.get("id"),
            "x": item.get("x"),
            "y": item.get("y"),
            "type": item.get("type"),
            "revealed": item.get("revealed", item.get("type") not in (None, "", "unknown")),
            "unknownKind": item.get("unknownKind"),
            "completed": item.get("completed"),
            "repeatable": item.get("repeatable"),
            "idealSource": item.get("idealSource"),
            "source": item.get("source") or "legacy",
            "similarity": item.get("similarity", 1.0),
            "confirmed": bool(item.get("confirmed", True) or item.get("locked", False)),
            "locked": bool(item.get("locked", False)),
        })
    edges = []
    for item in src.get("edges") or []:
        if isinstance(item, Mapping):
            edges.append(item)
        elif isinstance(item, (list, tuple)):
            edges.append({"from": item[0], "to": item[1], "cells": 1, "observed": True})
    state = {
        "schemaVersion": 1,
        "layer": src.get("layer", 1),
        "ap": src.get("ap", 0),
        "difficulty": src.get("difficulty", 0),
        "current": src.get("current"),
        "currentConfirmed": src.get("currentConfirmed", True),
        "squadId": src.get("squadId"),
        "endingId": src.get("endingId"),
        "relics": src.get("relics", []),
        "huntPolicy": src.get("huntPolicy", {"mode": "auto"}),
        "goal": src.get("goal", {}),
        "resource": src.get("resource"),
        "civilization": src.get("civilization"),
        "nodes": nodes,
        "edges": edges,
        "pendingNodes": [],
        "pendingEdges": [],
    }
    warn.append("收到旧版扁平 map，已迁移为 schemaVersion=2；出口、难度与节点完成状态需人工确认。")
    return normalize_state(state, nodes_data, warn)


# ---------------------------------------------------------------------------
# 图 / 出口
# ---------------------------------------------------------------------------


def _tunnel_links(nodes: Iterable[Mapping[str, Any]]) -> Tuple[Dict[str, str], set[str]]:
    """Return the unique pair or the confirmed entrances whose landing is unknown."""
    ends = [n for n in nodes if n.get("type") == "winding_path"]
    confirmed = {
        n["id"] for n in ends
        if n.get("revealed") and (n.get("confirmed") or n.get("locked"))
        and n.get("existsConfirmed") is not False and not n.get("pendingResolution")
        and n.get("typeStatus") in (None, "confirmed")
        and n.get("knowledgeReason") in (None, "confirmed")
    }
    if len(ends) != 2 or len(confirmed) != 2:
        return {}, confirmed
    a, b = (n["id"] for n in ends)
    return {a: b, b: a}, set()


def build_graph(state: Mapping[str, Any]) -> Dict[str, Any]:
    nodes = {n["id"]: n for n in state.get("nodes") or []}
    adj: Dict[str, List[Dict[str, Any]]] = {nid: [] for nid in nodes}
    for edge in state.get("edges") or []:
        a, b = edge["from"], edge["to"]
        if a not in nodes or b not in nodes:
            continue
        meta = {
            "cells": edge["cells"], "observed": edge["observed"],
            "source": edge.get("source"), "structureStatus": edge.get("structureStatus"),
            "cellsStatus": edge.get("cellsStatus"), "frameId": edge.get("frameId"),
            "templateId": edge.get("templateId"), "templateVersion": edge.get("templateVersion"),
        }
        adj[a].append({"to": b, **meta})
        adj[b].append({"to": a, **meta})
    for nid in adj:
        adj[nid].sort(key=lambda e: e["to"])
    # Keep the physical roads intact. Teleportation is an effect of arrival.
    tunnels, unpaired = _tunnel_links(nodes.values())
    graph = {"nodes": nodes, "adj": adj, "tunnels": tunnels, "unpairedTunnels": unpaired}
    if not tunnels and any(n.get("type") == "winding_path" for n in nodes.values()):
        graph["tunnelWarning"] = "曲折密道未能唯一配对，暂不规划进入已确认的密道。请核对两端的位置和类型。"
    return graph


def is_edge_usable(edge: Mapping[str, Any]) -> bool:
    """唯一可用性契约：已观测 + 结构确认 + cells 确认。"""
    if not edge.get("observed"):
        return False
    if edge.get("cellsStatus", "confirmed") != "confirmed":
        return False
    if edge.get("structureStatus", "confirmed") not in ("confirmed", "user-confirmed"):
        return False
    return True


def _is_confirmed_exit(node: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]]) -> bool:
    """出口既是出口类型，又必须由用户 confirmed/locked；reviewed 不算。"""
    return bool(node.get("revealed")
                and (node.get("confirmed") or node.get("locked"))
                and is_exit_entry(node_entry(node, nodes_data)))


def exit_nodes(graph: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]]) -> List[str]:
    """对外确认出口：仅 confirmed/locked。reviewed 出口见 exit_unconfirmed_nodes。"""
    out = []
    for nid, node in graph["nodes"].items():
        if _is_confirmed_exit(node, nodes_data):
            out.append(nid)
    return sorted(out)


def exit_unconfirmed_nodes(graph: Mapping[str, Any],
                           nodes_data: Optional[Mapping[str, Any]]) -> List[str]:
    """reviewed 或未确认的出口候选；不能当 confirmed 出口对外建议。"""
    out = []
    for nid, node in graph["nodes"].items():
        if (node.get("revealed") and not (node.get("confirmed") or node.get("locked"))
                and is_exit_entry(node_entry(node, nodes_data))):
            out.append(nid)
    return sorted(out)


def exit_kinds_present(graph: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]]) -> List[str]:
    kinds = set()
    for nid in exit_nodes(graph, nodes_data):
        kind = exit_kind_of(node_entry(graph["nodes"][nid], nodes_data))
        if kind:
            kinds.add(kind)
    return sorted(kinds)


def _walking_predecessors(graph, landing, blocked):
    """Reverse a walk into an entrance, including paid re-entry from that entrance."""
    entry = graph.get("tunnels", {}).get(landing, landing)
    if entry in blocked or entry in graph.get("unpairedTunnels", ()):
        return
    if entry != landing:
        yield entry, 1
    for edge in graph["adj"].get(entry, ()):
        if is_edge_usable(edge) and edge["to"] not in blocked:
            yield edge["to"], edge["cells"]


def walking_distances(graph: Mapping[str, Any], sources: Iterable[str],
                      with_parents: bool = False, *, blocked=()):
    """多源逆向 Dijkstra，返回到最近目标的步行开销和每次行动后的落点。"""
    dist: Dict[str, int] = {}
    parent: Dict[str, Optional[str]] = {}
    heap: List[Tuple[int, str]] = []
    for nid in sources:
        dist[nid] = 0
        parent[nid] = None
        heap.append((0, nid))
    heapq.heapify(heap)
    while heap:
        cost, nid = heapq.heappop(heap)
        if cost > dist.get(nid, math.inf):
            continue
        for nxt, cells in _walking_predecessors(graph, nid, blocked):
            ncost = cost + cells
            if ncost < dist.get(nxt, math.inf):
                dist[nxt] = ncost
                parent[nxt] = nid
                heapq.heappush(heap, (ncost, nxt))
    if with_parents:
        return dist, parent
    return dist


def exit_distances(graph: Mapping[str, Any], nodes_data: Optional[Mapping[str, Any]],
                   kind: str = "any") -> Dict[str, int]:
    """只走已观测通路的、到最近出口的最短格数。"""
    targets = []
    exits = exit_nodes(graph, nodes_data)
    for nid in exits:
        node_kind = exit_kind_of(node_entry(graph["nodes"][nid], nodes_data))
        if kind in ("any", None) or node_kind == kind:
            targets.append(nid)
    if not targets:
        return {}
    return walking_distances(graph, targets, blocked=set(exits).difference(targets))


def reachable_exit(state: Mapping[str, Any], graph: Mapping[str, Any],
                   nodes_data: Optional[Mapping[str, Any]], kind: str = "any",
                   *, target_ids=None) -> Dict[str, Any]:
    targets = []
    exits = exit_nodes(graph, nodes_data)
    for nid in exits:
        if target_ids is not None and nid not in target_ids:
            continue
        node_kind = exit_kind_of(node_entry(graph["nodes"][nid], nodes_data))
        if kind in ("any", None) or node_kind == kind:
            targets.append(nid)
    if not targets:
        return {"known": False, "distance": None, "node": None, "kinds": []}
    dist, parent = walking_distances(graph, targets, with_parents=True,
                                     blocked=set(exits).difference(targets))
    current = state.get("current")
    best = dist.get(current) if current else None
    best_node = None
    path = []
    teleports = []
    tunnels = graph.get("tunnels", {})
    if best is not None:
        node = current
        path.append(node)
        while parent.get(node) is not None:
            node = parent[node]
            if node in tunnels:
                entry = tunnels[node]
                if entry != path[-1]:
                    path.append(entry)
                teleports.append({"from": entry, "to": node})
            path.append(node)
        best_node = node
    return {
        "known": True,
        "distance": best,
        "node": best_node, "path": path,
        **({"teleports": teleports} if teleports else {}),
        "kinds": exit_kinds_present(graph, nodes_data),
        "unreachable": best is None,
    }


def is_at_exit(state: Mapping[str, Any], graph: Mapping[str, Any],
               nodes_data: Optional[Mapping[str, Any]] = None) -> bool:
    node = graph["nodes"].get(state.get("current"))
    return bool(node and _is_confirmed_exit(node, nodes_data))


def hunt_will_trigger(state: Mapping[str, Any], graph: Optional[Mapping[str, Any]] = None,
                      nodes_data: Optional[Mapping[str, Any]] = None) -> bool:
    """追猎：AP 耗尽、未离层、也不在出口节点上。

    结算顺序：AP 扣除 → 节点效果（含理想源返还）→ 离层 → 追猎判定。
    所以最后 1 AP 进安全出口 = 正常离层，不触发追猎；进理想源拿到返还也不会触发。
    """
    if state.get("exited"):
        return False
    if int(state.get("ap") or 0) > 0:
        return False
    if graph is not None and is_at_exit(state, graph, nodes_data):
        return False
    return True


# ---------------------------------------------------------------------------
# 动作与转移
# ---------------------------------------------------------------------------


def legal_actions(state: Mapping[str, Any], graph: Mapping[str, Any],
                  nodes_data: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
    actions: List[Dict[str, Any]] = []
    current = state.get("current")
    ap = int(state.get("ap") or 0)
    if not current or current not in graph["nodes"] or state.get("exited"):
        return actions
    node = graph["nodes"][current]
    tunnels = graph.get("tunnels", {})
    unpaired = graph.get("unpairedTunnels", ())
    if current not in unpaired and (current in tunnels or node.get("repeatable")) and ap >= 1:
        actions.append({"kind": "reenter", "node": current, "cost": 1, "cells": 0})
        if current in tunnels:
            actions[-1]["teleportTo"] = tunnels[current]
    for edge in graph["adj"].get(current, ()):
        if not is_edge_usable(edge) or edge["to"] in unpaired:
            continue
        cost = edge["cells"]
        if cost > ap:
            continue
        target = graph["nodes"][edge["to"]]
        is_exit = _is_confirmed_exit(target, nodes_data)
        actions.append({"kind": "exit" if is_exit else "move", "from": current,
                        "to": edge["to"], "cost": cost, "cells": cost})
        if edge["to"] in tunnels:
            actions[-1]["teleportTo"] = tunnels[edge["to"]]
    actions.append({"kind": "stop", "cost": 0})
    return actions


def apply_action(state: Mapping[str, Any], action: Mapping[str, Any],
                 nodes_data: Optional[Mapping[str, Any]] = None,
                 squad_effects: Optional[Mapping[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """执行动作并结算。

    ``squad_effects`` 例如 ``{"idealSourceApRefund": 2, "idealSourceCollectibles": 1}``。
    文明开化：AP 固定 +2；收藏品按强化档位 1/2/4（①/② 只改收藏品数量）。
    返回 (新 state, effect)；effect 里带 apBefore/apAfter/apRefund/events。
    """
    kind = action.get("kind")
    if kind not in ("move", "exit", "reenter", "stop"):
        raise RulesError(f"未知动作 {kind}")
    ap_before = int(state.get("ap") or 0)
    nodes = [dict(n) for n in state.get("nodes") or []]
    by_id = {n["id"]: n for n in nodes}
    new_state = {
        **state,
        "ap": ap_before,
        "current": state.get("current"),
        "nodes": nodes,
        "edges": [dict(e) for e in state.get("edges") or []],
        "exited": bool(state.get("exited")),
    }
    effect: Dict[str, Any] = {"kind": kind, "apBefore": ap_before, "apAfter": ap_before,
                              "apRefund": 0, "events": []}

    if kind == "stop":
        effect.update({"cost": 0, "node": state.get("current")})
        return new_state, effect

    tunnels, unpaired = _tunnel_links(nodes)

    def settle_arrival(nid):
        if nid in tunnels:
            new_state["current"] = tunnels[nid]
            effect["teleportTo"] = tunnels[nid]
            effect["events"].append({"type": "tunnelTeleport", "node": nid, "to": tunnels[nid]})

    if kind == "reenter":
        nid = str(action.get("node"))
        node = by_id.get(nid)
        if (nid != state.get("current") or node is None or nid in unpaired
                or not (node.get("repeatable") or nid in tunnels)):
            raise RulesError("原地再入只允许对可重复节点使用")
        if ap_before < 1:
            raise RulesError("行动力不足")
        new_state["ap"] = settlement_ap(ap_before, 1, 0)
        effect.update({"cost": 1, "node": nid, "apAfter": new_state["ap"],
                       "firstClear": False, "reentry": True,
                       "repeatable": True})
        if nid in tunnels:
            node["completed"] = True
            settle_arrival(nid)
        return new_state, effect

    nid = str(action.get("to"))
    node = by_id.get(nid)
    if node is None:
        raise RulesError("目标节点不存在")
    if nid in unpaired:
        raise RulesError("曲折密道的落点未确认，无法结算传送")
    if kind == "exit" and not _is_confirmed_exit(node, nodes_data):
        raise RulesError("出口未由用户确认/锁定，不能离层（reviewed 出口只能按 move 处理）")
    current = new_state.get("current")
    matched_edge = None
    for edge in new_state.get("edges") or []:
        if {str(edge.get("from")), str(edge.get("to"))} == {str(current), nid}:
            matched_edge = edge
            break
    if matched_edge is not None and not is_edge_usable(matched_edge):
        raise RulesError("通路结构或步数未确认，不能执行")
    cost = int(action.get("cost") or 0)
    if nid in tunnels and (matched_edge is None or cost != matched_edge.get("cells")):
        raise RulesError("步行进入曲折密道需按已确认通路的步数结算")
    if cost <= 0 or cost > ap_before:
        raise RulesError("行动力不足")

    entry = node_entry(node, nodes_data)
    was_completed = bool(node.get("completed"))
    first_clear = (not was_completed) and node.get("revealed") and not is_exit_entry(entry)
    refund = 0
    if first_clear and is_ideal_source(node, entry):
        refund = int(settlement_ap(0, 0, _int((squad_effects or {}).get("idealSourceApRefund"), 0)))
        if refund:
            effect["events"].append({
                "type": "idealSourceDestroyed",
                "node": nid,
                "apRefund": refund,
                "collectibles": int(_int((squad_effects or {}).get("idealSourceCollectibles"), 0)),
                "note": "文明开化：每个理想源只返还一次（completed 后不再触发）",
            })
    new_state["ap"] = settlement_ap(ap_before, cost, refund)
    new_state["current"] = nid
    effect.update({"cost": cost, "node": nid, "firstClear": first_clear,
                   "apRefund": refund, "apAfter": new_state["ap"]})

    if kind == "exit":
        new_state["exited"] = True
        effect.update({"exited": True, "exitKind": exit_kind_of(entry)})
        return new_state, effect

    node["completed"] = True
    effect.update({"reentry": was_completed, "repeatable": bool(node.get("repeatable")),
                   "wasCompleted": was_completed, "exitKind": None, "exited": False})
    settle_arrival(nid)
    return new_state, effect


def squad_effects(squad: Optional[Mapping[str, Any]], civilization: Optional[Mapping[str, Any]],
                  rulebook: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """把「分队 + 局外强化等级 + 规则台账」编译成转移参数。"""
    if not squad:
        return {}
    effects = squad.get("effects") or {}
    if not effects:
        return {}
    out: Dict[str, Any] = {}
    ideal = effects.get("idealSourceDestroyed") or {}
    if ideal:
        tier_key = str(_civilization_tier((civilization or {}).get("tier")))
        by_tier = ideal.get("collectiblesByTier") or {}
        out["idealSourceApRefund"] = int(_int(ideal.get("apRefund"), 0))
        out["idealSourceCollectibles"] = int(_int(
            by_tier.get(tier_key), _int(by_tier.get("unknown"), 0)))
        out["idealSourceTier"] = tier_key
    return out


__all__ = [
    "AP_CAP",
    "CIVILIZATION_TIERS",
    "DEFAULT_EDGE_CELLS",
    "DIFFICULTY_LEVELS",
    "EXIT_KINDS",
    "HUNT_MODES",
    "MAX_EDGE_CELLS",
    "RISK_MODES",
    "SCHEMA_VERSION",
    "UNKNOWN_KINDS",
    "RulesError",
    "apply_action",
    "build_graph",
    "difficulty_code",
    "exit_distances",
    "walking_distances",
    "exit_kind_of",
    "exit_kinds_present",
    "exit_nodes",
    "exit_unconfirmed_nodes",
    "hunt_will_trigger",
    "is_at_exit",
    "is_exit_entry",
    "is_ideal_source",
    "is_legacy_ambiguous",
    "is_selectable",
    "legal_actions",
    "legacy_map_to_state",
    "node_entry",
    "normalize_state",
    "reachable_exit",
    "settlement_ap",
    "squad_effects",
    "types_index",
]
