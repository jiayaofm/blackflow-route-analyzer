"""黑流树海路线分析器 · 启发式评分与搜索（纯函数，无 IO）。

分层：

* 规则语义在 ``rules.py`` + ``data/rulebook.json``；
* 所有数值（baseValue / layerScale / bias / 先验）在 ``data/valuations.json``，
  统一标 ``heuristic_unvalidated``——只用于排序，**不是期望收益、不是胜率**；
* 本模块只做：状态 → 合法动作（rules 提供）→ 收益估计 → 路线搜索 → 约束评估 → 排序。

关键行为：

* 合法性是唯一硬约束；默认 ``riskMode=aggressive``，不会用「留 AP 给出口」剪掉合法追猎路线。
* ``conservative`` 只是把「已离层」排前面的可选偏好。
* 追猎不是节点：AP 耗尽且未离层才触发；出口/理想源的结算发生在追猎判定之前。
* 已完成节点不再给首通收益；可重复节点原地再入消耗 1 AP。
* 结局约束三态（satisfied / violated / unknown），不可见前提不等于 violated。
"""

from __future__ import annotations

from collections import Counter, deque
from heapq import heappop, heappush
from itertools import count
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import rules
import movement_rules as movement
import item_effects
import itinerary
from economy import Portfolio, Progress

MAX_EXPANSIONS = 200_000
MAX_ROUTE_CANDIDATES = 20_000
DEFAULT_TOP_K = 3
DEFAULT_NEXT_K = 2

UNKNOWN_ID = "unknown"
UNKNOWN_TYPES = {"unknown", "unknown_fierce", "unknown_sly"}
LEGACY_ID = "hunt_boss"

SCORE_LABEL = "heuristic_unvalidated"

CONSTRAINT_STATUS_ORDER = {"satisfied": 0, "unknown": 1, "unsupported": 1, "violated": 2}
SUPPORTED_SCOPES = ("step", "layer", "run")


def layer_phase(layer: Any) -> str:
    n = _int(layer, 1)
    if n <= 2:
        return "early"
    if n <= 4:
        return "mid"
    return "late"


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


def _round(value: float, ndigits: int = 2) -> float:
    out = round(float(value) + 0.0, ndigits)
    return 0.0 if out == 0 else out


def _display_score(value):
    # Drop insignificant path-order noise before displaying half-cent ties.
    return _round(_round(value, 6))


def _find(records: Optional[Iterable[Mapping[str, Any]]], wanted: Any) -> Optional[Mapping[str, Any]]:
    if not wanted:
        return None
    for rec in records or ():
        if rec.get("id") == wanted:
            return rec
    return None


# ---------------------------------------------------------------------------
# 评分上下文
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScoringContext:
    types: Mapping[str, Mapping[str, Any]]
    valuations: Mapping[str, Any]
    phase: str
    layer: int
    difficulty: int
    squad: Optional[Mapping[str, Any]]
    ending: Optional[Mapping[str, Any]]
    squad_bias: Mapping[str, float]
    relic_bias: Mapping[str, float]
    ending_bias: Mapping[str, float]
    unknown_estimates: Mapping[str, Mapping[str, Any]]
    difficulty_applied: Tuple[str, ...]
    difficulty_notes: Tuple[str, ...]

    def val(self, type_id: str) -> Mapping[str, Any]:
        return ((self.valuations.get("types") or {}).get(type_id)) or {}

    def difference_delta(self, type_id: str) -> float:
        deltas = self.val(type_id).get("difficultyDeltas") or {}
        return _num(deltas.get(str(self.difficulty)), 0.0)

    def type_value(self, type_id: Any) -> float:
        entry = self.types.get(type_id)
        if not entry:
            return 0.0
        data = self.val(str(type_id))
        scale = _num((data.get("layerScale") or {}).get(self.phase), 1.0)
        return (
            (_num(data.get("baseValue")) + self.difference_delta(str(type_id))) * scale
            + _num(self.squad_bias.get(type_id))
            + _num(self.relic_bias.get(type_id))
            + _num(self.ending_bias.get(type_id))
            - (0 if type_id == "ideal_source" and self.layer >= 4 else _num(data.get("risk")))
        )

    def repeat_value(self, type_id: Any) -> float:
        data = self.val(str(type_id))
        base = _num(data.get("repeatValue"), 0.0)
        if base <= 0:
            return 0.0
        return base * _num((data.get("layerScale") or {}).get(self.phase), 1.0)

    def unknown_value(self, kind: Optional[str]) -> float:
        return _num((self.unknown_estimates.get(kind or "unclassified") or {}).get("value"))


def _build_unknown_estimates(valuations: Mapping[str, Any], types: Mapping[str, Mapping[str, Any]],
                             phase: str, squad_bias, relic_bias, ending_bias,
                             map_known_values: Sequence[float]) -> Dict[str, Dict[str, Any]]:
    cfg = valuations.get("unknown") or {}
    out: Dict[str, Dict[str, Any]] = {}

    def mix_value(mix: Mapping[str, Any]) -> Dict[str, float]:
        total = weight = 0.0
        values = []
        for tid, p in (mix or {}).items():
            if tid not in types:
                continue
            p = max(0.0, _num(p))
            if p <= 0:
                continue
            data = (valuations.get("types") or {}).get(tid) or {}
            scale = _num((data.get("layerScale") or {}).get(phase), 1.0)
            value = (
                _num(data.get("baseValue")) * scale
                + _num(squad_bias.get(tid)) + _num(relic_bias.get(tid)) + _num(ending_bias.get(tid))
                - _num(data.get("risk"))
            )
            values.append(value)
            total += value * p
            weight += p
        if weight <= 0:
            return {"value": 0.0, "low": 0.0, "high": 0.0}
        return {"value": total / weight, "low": min(values), "high": max(values)}

    factor = max(0.0, _num(cfg.get("fallbackEvFactor"), 0.6))
    if map_known_values:
        fallback = sum(map_known_values) / len(map_known_values) * factor
        fallback_basis = "map-node-mean-fallback"
    else:
        fallback = 0.0
        fallback_basis = "no-data"

    classes = cfg.get("classes") or {}
    for kind in ("combat", "event"):
        spec = classes.get(kind) or {}
        mix = spec.get("mix") or {}
        if mix:
            est = mix_value(mix)
            out[kind] = {
                "kind": kind, "label": str(spec.get("label") or kind),
                "value": est["value"], "low": est["low"], "high": est["high"],
                "basis": "heuristic-prior", "mix": {k: _round(_num(v), 3) for k, v in mix.items()},
                "samples": 0, "calibrated": False,
            }
    unclassified = cfg.get("unclassifiedMix") or {}
    if unclassified and out:
        total = weight = 0.0
        for kind, p in unclassified.items():
            if kind not in out:
                continue
            p = max(0.0, _num(p))
            total += _num(out[kind].get("value")) * p
            weight += p
        if weight > 0:
            out["unclassified"] = {
                "kind": "unclassified", "label": "未知（未区分凶戾/诡秘）",
                "value": total / weight,
                "low": min(_num(out[k].get("low")) for k in out),
                "high": max(_num(out[k].get("high")) for k in out),
                "basis": "heuristic-prior",
                "mix": {k: _round(_num(v), 3) for k, v in unclassified.items()},
                "samples": 0, "calibrated": False,
            }
    for kind in ("combat", "event", "unclassified"):
        out.setdefault(kind, {
            "kind": kind,
            "label": {"combat": "未知的凶戾（战斗）", "event": "未知的诡秘（事件）"}.get(kind, "未知"),
            "value": fallback, "low": fallback, "high": fallback,
            "basis": fallback_basis, "mix": {}, "samples": 0, "calibrated": False,
        })
    return out


def build_context(state: Mapping[str, Any], nodes_data, squads_data, relics_data, endings_data,
                  valuations: Optional[Mapping[str, Any]] = None,
                  warnings: Optional[List[str]] = None) -> ScoringContext:
    warn = warnings if warnings is not None else []
    valuations = valuations or {}
    types = rules.types_index(nodes_data)

    squad = _find(squads_data, state.get("squadId"))
    if state.get("squadId") and squad is None:
        warn.append(f"未找到分队 {state.get('squadId')}，按无分队加成计算。")
    ending = _find(endings_data, state.get("endingId"))
    if state.get("endingId") and ending is None:
        warn.append(f"未找到结局 {state.get('endingId')}。")

    squad_bias = {str(k): _num(v) for k, v in
                  (((valuations.get("squads") or {}).get(state.get("squadId")) or {}).get("biases") or {}).items()}
    ending_weights = ((valuations.get("endings") or {}).get(state.get("endingId")) or {}).get("weights") or {}
    ending_bias = {str(k): _num(v) for k, v in ending_weights.items()}

    relic_bias: Dict[str, float] = {}
    for rid in state.get("relicIds") or []:
        relic = _find(relics_data, rid)
        if relic is None:
            warn.append(f"未找到藏品 {rid}，已忽略。")
            continue
        rating = (valuations.get("relics") or {}).get(rid) or {}
        if rating.get("basis") == "placeholder":
            continue
        for key, val in rating.get("effects", {}).items():
            relic_bias[str(key)] = relic_bias.get(str(key), 0.0) + _num(val)

    phase = layer_phase(state.get("layer"))
    difficulty = rules.difficulty_code(state.get("difficulty"))

    map_known_values: List[float] = []
    applied: List[str] = []
    notes: List[str] = []
    for node in state.get("nodes") or []:
        if not node.get("revealed"):
            continue
        tid = node.get("type")
        entry = types.get(tid)
        if not entry or tid in UNKNOWN_TYPES or tid == LEGACY_ID or entry.get("legacy_ambiguous"):
            continue
        data = (valuations.get("types") or {}).get(tid) or {}
        delta = _num((data.get("difficultyDeltas") or {}).get(str(difficulty)), 0.0)
        if delta:
            applied.append(tid)
        note = str(data.get("note") or "")
        if difficulty == 16 and delta and note and note not in notes:
            notes.append(note)
        scale = _num((data.get("layerScale") or {}).get(phase), 1.0)
        map_known_values.append(
            (_num(data.get("baseValue")) + delta) * scale
            + _num(squad_bias.get(tid)) + _num(relic_bias.get(tid)) + _num(ending_bias.get(tid))
            - _num(data.get("risk"))
        )

    estimates = _build_unknown_estimates(valuations, types, phase, squad_bias, relic_bias,
                                         ending_bias, map_known_values)
    return ScoringContext(
        types=types, valuations=valuations, phase=phase, layer=_int(state.get("layer"), 1),
        difficulty=difficulty, squad=squad, ending=ending,
        squad_bias=squad_bias, relic_bias=relic_bias, ending_bias=ending_bias,
        unknown_estimates=estimates,
        difficulty_applied=tuple(sorted(set(applied))),
        difficulty_notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# 搜索
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SearchState:
    current: str
    ap: int
    completed: frozenset
    exited: bool = False
    uses: tuple = ()  # ((加工品名, 剩余次数), ...) 排序元组，随路线真实扣减
    spent_concepts: frozenset = frozenset()
    market: Progress = Progress()


def _empty_loop(candidate):
    """Detect a return to the same position without any intervening benefit."""
    visited = {candidate["path"][0]}
    for step in candidate["steps"]:
        # Destruction by 祭日之契 also produces an inventory note, with no gain.
        if step["gain"] > 0 or step.get("apRefund"):
            visited.clear()
        elif step.get("teleportTo", step["node"]) in visited:
            return True
        visited.add(step.get("teleportTo", step["node"]))
    return False


def _target_ids(raw: Any) -> List[str]:
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(str(nid).strip() for nid in raw
                              if type(nid) in (str, int) and str(nid).strip()))


def _movement_reach(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    kind = raw.get("kind")
    if kind == "any":
        return {"kind": "any"}
    if kind == "list":
        ids = _target_ids(raw.get("ids"))
        return {"kind": "list", "ids": ids} if ids else None
    if kind == "byFrom" and isinstance(raw.get("targets"), Mapping):
        targets = {origin: ids for origin, values in raw["targets"].items()
                   if isinstance(origin, str) and origin and (ids := _target_ids(values))}
        return {"kind": "byFrom", "targets": targets} if targets else None
    return None


def _prayer_status(state):
    """Do not infer an empty inventory from a failed or stale read."""
    layer = state["layer"]
    if layer not in (1, 2) or not state.get("comboReserve", True):
        return None
    marks = state.get("endingMarks") or {}
    if marks.get("layer") != layer:
        return None
    if marks.get("pact") is True or "sun_pact" in state["relicIds"]:
        return "pact"
    if marks.get("prayer") is True:
        return "held"
    if marks.get("prayer") is False and marks.get("pact") is False:
        return "missing"
    return "unknown"


class Planner:
    def __init__(self, state, ctx: ScoringContext, graph, *, goal, max_expansions: int,
                 warnings: List[str], inventory=(), portfolio=None) -> None:
        self.state = state
        self.ctx = ctx
        self.graph = graph
        self.nodes = graph["nodes"]
        self.tunnels = graph.get("tunnels", {})
        self.unpaired = graph.get("unpairedTunnels", set())
        self.portfolio = portfolio or Portfolio(inventory, {}, state.get("resource"))
        self.track_budget = self.portfolio.can_scale and any(n.get("type") == "shop_green" for n in self.nodes.values())
        self.goal = goal
        self.max_expansions = max(1000, int(max_expansions))
        self.warnings = warnings
        self.expansions = 0
        self.truncated = False
        self.candidates: List[Dict[str, Any]] = []
        self.types = ctx.types

        squad = ctx.squad or {}
        effects = rules.squad_effects(squad, state.get("civilization"), None)
        self.ap_refund = int(effects.get("idealSourceApRefund") or 0)
        self.collectibles = int(effects.get("idealSourceCollectibles") or 0)
        if effects and effects.get("idealSourceTier") == "unknown":
            self.warnings.append(
                "文明开化局外强化等级未确认：按未升级基础值（+2 AP）计算，不自动当点满。"
            )
        self._prepare()
        # The two safe exits have different events. Only a confirmed 险路尽头
        # can be a target. Keep this separate from the fifth-floor flight rule.
        self.prayer_status = _prayer_status(state)
        self.prayer_required = self.prayer_status == "missing" and self.ctx.layer == 2
        self.prayer_targets = set()
        self.prayer_distances = {}
        exits = {nid for nid in self.nodes if self.is_exit[nid]}
        if self.prayer_status == "missing":
            self.prayer_targets = {
                nid for nid in exits if self.nodes[nid]["type"] == "dangerous_end"
                and not self.nodes[nid].get("completed") and not self.premise_node[nid]
                and self.completion_status[nid] not in ("current", "completed", "unknown")
                and self.type_status[nid] in (None, "confirmed") and self.exists_confirmed[nid]
            }
            if self.prayer_targets:
                self.prayer_distances = rules.walking_distances(
                    graph, self.prayer_targets, blocked=exits - self.prayer_targets)
        # Only the marked encounter grants alpha. Beta does not affect shop ranking.
        self.sand_target = self.sand_status = None
        self.sand_distances = {}
        marks = state.get("endingMarks") or {}
        if (state.get("comboReserve", True) and self.ctx.layer in (2, 3)
                and marks.get("layer") == self.ctx.layer and marks.get("alpha") is False):
            clues = [nid for nid, n in self.nodes.items()
                     if n.get("ending2Clue") and self.confirmed[nid] and self.exists_confirmed[nid]
                     and self.type_status[nid] == "confirmed" and not self.premise_node[nid]
                     and self.completion_status[nid] == "not-started"
                     and not n.get("completed") and nid != state.get("current")]
            if len(clues) == 1:
                self.sand_target = clues[0]
                self.sand_distances = rules.walking_distances(graph, clues, blocked=exits)
                self.sand_status = "located"
            else:
                self.sand_status = "ambiguous" if clues else "unlocated"
        sources = [i for i, n in self.nodes.items() if rules.is_ideal_source(n, self.types.get(n["type"]))]
        if len(sources) > 1 and self.ap_refund:
            self.ap_refund = 0
            self.warnings.append("理想源标记冲突，暂不计返还行动力。请重新读取或清除重复标记。")
        points = (ctx.valuations.get("movementConcept") or {}).get("pointsPerCollectible")
        self.concepts = item_effects.movement_concepts(inventory, _num(points, 1.5))
        self.concept_targets = {}
        for nid, n in self.nodes.items():
            if (self.concepts and nid != state["current"] and not n.get("completed")
                    and self.completion_status[nid] == "not-started" and self.confirmed[nid]
                    and self.exists_confirmed[nid] and not self.unknown_node[nid]
                    and not self.premise_node[nid] and not self.exploration_node[nid]):
                hits = tuple(c for c in self.concepts if n["type"] in c.types)
                if hits:
                    self.concept_targets[nid] = hits
        # 每种加工品单独记录库存、AP、可达范围和保留代价。
        self.movement_items: List[Dict[str, Any]] = []
        raw_items = state.get("movementItems")
        if isinstance(raw_items, list):
            name_counts = Counter(str(raw.get("name") or "").strip() for raw in raw_items
                                  if isinstance(raw, Mapping))
            seen_names = set()
            for raw in raw_items:
                if not isinstance(raw, Mapping):
                    continue
                name = str(raw.get("name") or "").strip()
                if not name or name in seen_names:
                    continue
                seen_names.add(name)
                uses = raw.get("uses")
                ap_cost = raw.get("apCost")
                automatic = raw.get("autoRule") is True
                rule = movement.RULES.get(str(raw.get("id"))) if automatic else None
                ident = str(raw.get("id") or "")
                if not ident and raw.get("crossLayer") is True:
                    ident = next((k for k in movement.CARRY_ROLE
                                  if item_effects.CATALOG.get(k, {}).get("name") == name), "")
                role = movement.CARRY_ROLE.get(ident)
                # A manual label may supply a default price, never extra reach,
                # charges, carry eligibility or a game effect.
                price_id = ident or next((k for k in movement.WEIGHTS
                                          if item_effects.CATALOG.get(k, {}).get("name") == name), "")
                if automatic:
                    reach = movement.reach(rule, self.nodes) if rule else None
                    ap_cost = rule.cost if rule else None
                else:
                    reach = _movement_reach(raw.get("reach"))
                ok_uses = isinstance(uses, int) and not isinstance(uses, bool) and uses >= 0
                ok_cost = isinstance(ap_cost, int) and not isinstance(ap_cost, bool) and ap_cost >= 0
                ambiguous = name_counts[name] > 1
                missing = [key for key, valid in (("uses", ok_uses), ("apCost", ok_cost),
                                                 ("reach", reach is not None)) if not valid]
                usable, last, broken = item_effects.charges(
                    raw, uses if ok_uses else None, state.get("relicIds", []),
                    rule or movement.RULES.get(ident))
                item = {
                    "name": name,
                    "id": ident if ident in movement.RULES else None,
                    "carryRole": role,
                    "lastUses": last, "broken": broken,
                    "rule": rule,
                    "uses": usable if ok_uses and not ambiguous else None,
                    "apCost": ap_cost if ok_cost and not ambiguous else None,
                    "reach": reach if not ambiguous else None,
                    "crossLayer": bool(raw.get("crossLayer", False)),
                    "source": str(raw.get("source") or "manual"),
                    "keepCost": _round(max(0.0, _num(raw.get("keepCost"), movement.WEIGHTS.get(price_id, .75)))),
                    "manualWeight": raw.get("keepCost") is not None,
                    "saveFlight": bool(rule and role == "big"
                                       and raw.get("saveFlight") is not False
                                       and raw.get("keepCost") is None and self.ctx.layer <= 4),
                    "highValueGain": _num(raw.get("highValueGain"), 2.5),
                    "hardReserve": max(0, int(_num(raw.get("hardReserve")))),
                    "configured": not (ambiguous or missing),
                    "missing": missing,
                    "configIssue": "duplicate-name" if ambiguous else None,
                }
                self.movement_items.append(item)
                if ambiguous:
                    self.warnings.append(f"加工品「{name}」重复登记：请合并同名配置后再规划使用。")
                elif missing:
                    self.warnings.append(
                        f"加工品「{name}」缺少 {'/'.join(item['missing'])}：只比较步行与保留，不生成使用动作（不默认全图可飞）。")
        # Reordering the inventory must not change which feasible paths fit in
        # a bounded search. Keep the original order for the inventory display.
        self.configured_items = {
            item["name"]: item for item in sorted(
                self.movement_items, key=lambda it: (it["id"] or "", it["name"]))
            if item["configured"]}
        self.initial_uses = tuple(sorted(
            (name, item["uses"]) for name, item in self.configured_items.items()))
        self.roads = {(src, edge["to"]) for src, edges in self.graph["adj"].items()
                      for edge in edges if rules.is_edge_usable(edge)}
        self.coords = {nid: movement.grid_pos(node) for nid, node in self.nodes.items()}
        self.carry = movement.carry_counts(self.configured_items, self.initial_uses)
        self.reserve = state.get("comboReserve", True) and self.ctx.layer <= 5
        self.reserve_limited = False
        self.landing = None
        self.auto_landing = None
        self.guard_story = False
        if self.reserve and self.ctx.layer == 5:
            marks = state.get("endingMarks") or {}
            fourth = marks.get("prayer") is True and marks.get("pact") is False
            kind, flag = ("fourth", "ending4Prelude") if fourth else ("entry", "ending2Entry")
            marked = [nid for nid, n in self.nodes.items() if n.get(flag)]
            auto = marks.get("target")
            if (marks.get("layer") == 5 and isinstance(auto, str) and marked == [auto]
                    and marks.get("fourth") != marks.get("entry")
                    and marks.get(kind) == auto and self.nodes[auto].get("type") == "destiny_point"
                    and self.nodes[auto].get("completionStatus") == "not-started"):
                self.auto_landing = kind
            dest = auto if self.auto_landing else state.get("endingLanding")
            node = self.nodes.get(dest) or {}
            # An explicit waypoint can name a real fog cell. Automatic ending
            # identification still requires a confirmed destiny marker.
            manual_fog = (not self.auto_landing and self.exploration_node.get(dest)
                          and self.completion_status.get(dest) == "not-started")
            if ((manual_fog or (node.get("revealed") and self.confirmed.get(dest)
                                and not self.unknown_node.get(dest)))
                    and self.exists_confirmed.get(dest)
                    and not self.premise_node.get(dest) and not node.get("completed")
                    and dest != state["current"]):
                self.landing = dest
            elif dest:
                self.auto_landing = None
                warnings.append("指定的结局落点未确认、已到达或已完成，继续保留最后一次大飞。")
            # Manual fallback and the time spent waiting for it must not send
            # the player through an unmarked lookalike, even on foot.
            self.guard_story = (bool(self.landing and node.get("type") == "destiny_point")
                                or (marks.get("layer") == 5 and any(marks.get(k) is True
                                    for k in ("alpha", "beta", "prayer", "pact"))))
        if self.reserve and self.movement_items:
            if not self.carry.big:
                warnings.append("二四连打缺少可确认的大飞，无法保证到达结局目标。")
            elif self.ctx.layer < 5 and self.carry.big == 1 and not self.carry.covered:
                warnings.append("只剩 1 次大飞，其他移动不足 3 次或方向不全。保住现有余量，优先补充移动加工品。")
            elif self.ctx.layer == 5 and not self.landing:
                warnings.append("五层最后一次大飞已预留，请指定四结局前置或二结局入口。")

    def route_carry(self, steps):
        uses = dict(self.initial_uses)
        for step in steps:
            if step.get("item"):
                uses[step["item"]] = step["usesAfter"]
        return movement.carry_counts(self.configured_items, uses.items())

    # -- 预计算 -----------------------------------------------------------
    def _prepare(self) -> None:
        self.is_exit: Dict[str, bool] = {}
        self.exit_kind: Dict[str, Optional[str]] = {}
        self.first_value: Dict[str, float] = {}
        self.repeat_value: Dict[str, float] = {}
        self.repeatable: Dict[str, bool] = {}
        self.is_ideal: Dict[str, bool] = {}
        self.confirmed: Dict[str, bool] = {}
        self.premise_node: Dict[str, bool] = {}
        self.exit_unconfirmed: Dict[str, bool] = {}
        self.ideal_unconfirmed: Dict[str, bool] = {}
        self.unknown_node: Dict[str, bool] = {}
        self.knowledge_reason: Dict[str, Optional[str]] = {}
        self.exists_confirmed: Dict[str, bool] = {}
        self.type_status: Dict[str, Optional[str]] = {}
        self.completion_status: Dict[str, Optional[str]] = {}
        self.exploration_node: Dict[str, bool] = {}
        self.info_conditional: Dict[str, bool] = {}
        self.legacy: List[str] = []
        self.exit_reward: Dict[str, Dict[str, Any]] = {}
        for nid, node in self.nodes.items():
            entry = self.types.get(node.get("type"))
            if entry and entry.get("legacy_ambiguous"):
                self.legacy.append(nid)
            unknown = ((not node.get("revealed")) or node.get("type") in (None, "") or node.get("type") in UNKNOWN_TYPES
                       or entry is None or bool(entry and entry.get("legacy_ambiguous")))
            self.unknown_node[nid] = bool(unknown)
            # 显式节点（原始输入带 knowledgeReason/typeStatus/completionStatus/existsConfirmed 之一）
            # 必须按显式字段判定；归一化会补齐这些键，所以优先读 confirmationExplicit 标记。
            marker = node.get("confirmationExplicit")
            if marker is None:
                explicit = any(k in node for k in ("knowledgeReason", "typeStatus",
                                                   "completionStatus", "existsConfirmed"))
            else:
                explicit = bool(marker)
            confirmed = bool(node.get("confirmed")) if explicit else bool(node.get("confirmed", True))
            self.confirmed[nid] = confirmed
            source = str(node.get("source") or "")
            knowledge = node.get("knowledgeReason")
            if knowledge not in ("game-fog", "recognition-uncertain", "template-inferred", "confirmed"):
                if explicit:
                    # 显式节点未声明 knowledge 就是 None，不再用 revealed/confirmed 推导成不确定
                    knowledge = None
                elif source == "template":
                    knowledge = "template-inferred"
                elif node.get("inferred"):
                    knowledge = "recognition-uncertain"
                elif node.get("revealed") and not confirmed:
                    knowledge = "recognition-uncertain"
                else:
                    knowledge = None
            self.knowledge_reason[nid] = knowledge
            exists = node.get("existsConfirmed")
            if exists is None:
                exists = None if knowledge is None else (knowledge in ("game-fog", "confirmed"))
            self.exists_confirmed[nid] = True if exists is None else bool(exists)
            type_status = node.get("typeStatus")
            if type_status not in ("confirmed", "unknown", "recognition-uncertain", "reviewed"):
                type_status = None if knowledge is None else ("unknown" if unknown else "confirmed")
            # 显式 typeStatus 不再因 confirmed=false 被降级；只有旧存档才降级
            if type_status == "confirmed" and not confirmed and not explicit:
                type_status = "reviewed"
            self.type_status[nid] = type_status
            completion = node.get("completionStatus")
            if completion not in ("completed", "not-started", "current", "unknown"):
                completion = "completed" if node.get("completed") else (None if knowledge is None else "unknown")
            self.completion_status[nid] = completion
            # A 真正游戏迷雾：存在已确认、结构可用，类型隐藏 -> exploration，不是 conditional。
            # B 识别/模板/完成态未知：依赖收益的路线归 conditional。
            exploration = movement.game_fog(node)
            self.exploration_node[nid] = bool(exploration)
            if knowledge is None:
                # 显式 reviewed/unknown 类型、unknown 完成态，或存在未确认，都是条件方案；
                # 存在确认不能替代类型/完成态确认，null 知识标记也不能绕过存在准入。
                uncertain = explicit and (
                    not self.exists_confirmed[nid]
                    or type_status in ("reviewed", "unknown", "recognition-uncertain")
                    or (completion == "unknown" and not node.get("completed")))
                self.info_conditional[nid] = bool(uncertain and not exploration)
                self.premise_node[nid] = bool(uncertain and not exploration)
            else:
                conditional = (not self.exists_confirmed[nid]
                               or knowledge in ("recognition-uncertain", "template-inferred")
                               or (completion == "unknown" and not node.get("completed")))
                self.info_conditional[nid] = bool(conditional and not exploration)
                self.premise_node[nid] = bool(conditional and not exploration)
            exit_candidate = bool(node.get("revealed") and rules.is_exit_entry(entry))
            # exit 只能由 confirmed/locked 成立；reviewed 的 dangerous_end 仍是候选出口，
            # 不能在 planner 里当已离层。
            self.is_exit[nid] = bool(exit_candidate and confirmed)
            self.exit_kind[nid] = rules.exit_kind_of(entry) if self.is_exit[nid] else None
            self.exit_unconfirmed[nid] = bool(exit_candidate and not confirmed)
            self.repeatable[nid] = bool(node.get("repeatable"))
            if nid in self.tunnels:
                # Reusable transit has no first-visit reward or completion prerequisite.
                self.repeatable[nid] = True
                self.info_conditional[nid] = self.premise_node[nid] = False
            # The domain marker and the hidden battle subtype are independent.
            marked_eye = (exploration and source == "memory" and node.get("idealSource")
                          and not node.get("manualIdeal") and node["type"] == "unknown_fierce"
                          and completion == "not-started" and not node.get("completed"))
            self.is_ideal[nid] = bool(marked_eye or (node.get("revealed") and rules.is_ideal_source(node, entry)))
            self.ideal_unconfirmed[nid] = self.is_ideal[nid] and not (confirmed or marked_eye)
            if marked_eye:
                self.first_value[nid] = self.ctx.type_value("ideal_source")
                self.repeat_value[nid] = 0.0
            elif unknown:
                self.first_value[nid] = self.ctx.unknown_value(node.get("unknownKind"))
                self.repeat_value[nid] = 0.0
            else:
                self.first_value[nid] = self.ctx.type_value(node.get("type"))
                self.repeat_value[nid] = self.ctx.repeat_value(node.get("type"))
            if nid in self.tunnels or nid in self.unpaired:
                self.first_value[nid] = self.repeat_value[nid] = 0.0
            if self.is_exit[nid]:
                self.exit_reward[nid] = self._exit_reward(entry)

    def _exit_reward(self, entry: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
        base = dict((entry or {}).get("exitReward") or {})
        by_diff = base.pop("byDifficulty", {}) or {}
        if str(self.ctx.difficulty) in by_diff:
            base.update(by_diff[str(self.ctx.difficulty)] or {})
        return base

    # -- 转移 -------------------------------------------------------------
    def _other_story(self, st, nid):
        # A different unresolved destiny can change the ending before this goal.
        return (self.guard_story and nid != self.landing and nid not in st.completed
                and self.nodes[nid].get("type") == "destiny_point" and not self.nodes[nid].get("completed"))

    def _item_targets(self, st: SearchState, item: Mapping[str, Any], carry=None, via=None, only=None) -> List[str]:
        final_target = None
        if self.reserve and item["carryRole"]:
            carry = carry or movement.carry_counts(self.configured_items, st.uses)
            if self.ctx.layer < 5:
                if not carry.allows(item["carryRole"]):
                    self.reserve_limited = True
                    return []
            elif item["carryRole"] == "big" and carry.big == 1:
                if not self.landing or self.landing in st.completed:
                    self.reserve_limited = True
                    return []
                final_target = self.landing
                # A hand-edited range may narrow a known item's last jump,
                # but cannot turn an axis/peace jump into a universal one.
                if not item["rule"]:
                    scope = movement.RULES[item["id"]].scope
                    dest = self.nodes[final_target]
                    if scope == "peace" and not self.exploration_node[final_target] and dest["type"] not in movement.PEACE:
                        return []
                    if scope == "axis":
                        src_xy = movement.grid_pos(self.nodes[st.current])
                        dest_xy = movement.grid_pos(dest)
                        if not src_xy or not dest_xy or not movement.within("axis", src_xy, dest_xy):
                            return []
        reach = item["reach"]
        kind = reach["kind"]
        if kind == "list":
            ids = reach["ids"]
        elif kind == "byFrom":
            ids = reach["targets"].get(st.current, ())
        else:
            ids = self.nodes
        if only is not None:
            ids = (only,) if only in ids else ()
        out: List[str] = []
        for nid in ids:
            if nid == st.current or nid in self.unpaired:
                continue
            if final_target and nid != final_target and not (item.get("rule") and nid == via):
                continue
            node = self.nodes.get(nid)
            if not node or self._other_story(st, nid) or not self.exists_confirmed[nid]:
                continue
            if self.exploration_node[nid]:
                rule = item.get("rule") or movement.RULES.get(item["id"])
                if not rule or movement.fog_matches(node, rule.scope):
                    out.append(nid)
                continue
            if not node.get("revealed"):
                continue
            if item.get("rule") and (self.unknown_node.get(nid) or self.exit_unconfirmed.get(nid)):
                continue
            if self.is_exit.get(nid) and not item.get("rule"):
                continue
            out.append(nid)
        return out

    def _item_move(self, st, name, target, cost):
        move = {"kind": "item", "to": target, "cost": cost, "item": name}
        if target in self.concept_targets and target not in st.completed:
            hits = tuple(c for c in self.concept_targets[target] if c.key not in st.spent_concepts)
            if hits:
                move["concepts"] = hits
                move["conceptBonus"] = sum(c.bonus for c in hits)
        return move

    def _moves(self, st: SearchState, via=None, *, only=None) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if st.exited or st.current not in self.nodes:
            return out
        if only in (None, st.current) and self.repeatable.get(st.current) and st.ap >= 1:
            out.append({"kind": "reenter", "node": st.current, "cost": 1})
        for edge in self.graph["adj"].get(st.current, ()):
            if not rules.is_edge_usable(edge):
                continue
            if edge["cells"] > st.ap:
                continue
            target = edge["to"]
            if only is not None and target != only:
                continue
            if target in self.unpaired or self._other_story(st, target):
                continue
            out.append({"kind": "exit" if self.is_exit.get(target) else "move",
                        "to": target, "cost": edge["cells"]})
        # 加工品动作独立于通路，次数从行囊状态扣减。
        uses = dict(st.uses)
        carry = movement.carry_counts(self.configured_items, st.uses) if self.reserve else None
        for name, item in self.configured_items.items():
            remaining = uses[name]
            free_last = item_effects.free(item, remaining, self.state.get("relicIds", []))
            cost = 0 if free_last else item["apCost"]
            if remaining <= item["hardReserve"] or cost > st.ap:
                continue
            for target in self._item_targets(st, item, carry, via=via, only=only):
                out.append(self._item_move(st, name, target, cost))
        return out

    def _premise_for(self, nid: str) -> Optional[Dict[str, Any]]:
        node = self.nodes.get(nid) or {}
        if node.get("completed") or self.completion_status.get(nid) == "completed":
            return None
        if not self.premise_node.get(nid):
            return None
        entry = self.types.get(node.get("type"))
        return {
            "type": "unconfirmedNode", "node": nid,
            "guessedType": node.get("type"),
            "guessedName": (entry or {}).get("name") or node.get("type"),
            "reason": "节点类型/状态未人工确认，收益与约束按猜测处理",
        }

    def _apply(self, st: SearchState, action: Mapping[str, Any]) -> Tuple[SearchState, float, Dict[str, Any]]:
        if action["kind"] == "reenter":
            nid = action["node"]
            if nid in self.tunnels:
                nxt, gain, step = self._enter_node(st, nid, 1, reenter=True)
                step["kind"] = "reenter"
                return nxt, gain, step
            gain = self.repeat_value.get(nid, 0.0) if self.repeatable.get(nid) else 0.0
            premise = self._premise_for(nid)
            premises = [premise] if premise else []
            return SearchState(st.current, st.ap - 1, st.completed, False, st.uses, st.spent_concepts, st.market), gain, {
                "kind": "reenter", "node": nid, "cost": 1, "gain": gain, "apRefund": 0,
                "events": [], "premises": premises, "premiseUnknown": bool(premises),
                "exploration": False}

        if action["kind"] == "item":
            item = self.configured_items[action["item"]]
            uses = dict(st.uses)
            remaining = uses[item["name"]]
            target = action["to"]
            cost = int(action["cost"])
            # 统一“移动支付 → 进入目标结算”：与步行共用奖励/理想源/一次性结算，
            # 只替换移动方式与次数消耗
            if self.is_exit.get(target):
                new_state, gain, effect = self._apply(st, {"kind":"exit", "to":target, "cost":cost})
            else:
                new_state, gain, effect = self._enter_node(st, target, cost, item_id=item.get("id"))
            rule = item.get("rule")
            if rule and rule.scope == "remote" and not new_state.exited:
                ap = rules.settlement_ap(new_state.ap, 0, 3)
                refund = ap - new_state.ap
                new_state = SearchState(new_state.current, ap, new_state.completed, False, new_state.uses,
                                        st.spent_concepts, new_state.market)
                effect["apRefund"] += refund
                effect["events"].append({"type": "itemRefund", "node": target, "apRefund": refund})
            effect["inventoryNotes"] = item_effects.movement_notes(item, remaining, self.state.get("relicIds", []))
            spent = st.spent_concepts
            if action.get("concepts"):
                hits = action["concepts"]
                spent = spent.union(c.key for c in hits if c.once)
                gain += action["conceptBonus"]
                effect["gain"] = gain
                effect["conceptBonus"] = action["conceptBonus"]
                effect["conceptCopies"] = sum(c.copies for c in hits)
                effect["inventoryNotes"].extend(c.note for c in hits)
            if cost < item["apCost"]:
                effect["inventoryNotes"].append("果腹 · 本件最后一次移动免行动力")
                effect["events"].append({"type":"satiate", "node":target, "note":"果腹免除最后一次移动消耗"})
            uses[item["name"]] = remaining - 1
            new_uses = tuple(sorted(uses.items()))
            premium = 0.0
            if item["saveFlight"]:
                big_left = movement.carry_counts(self.configured_items, st.uses).big
                premium = movement.flight_premium(self.ctx.layer, self.carry.big, big_left)
            keep_cost = item["keepCost"] + premium
            effect.update({
                "mode": "item", "item": item["name"], "itemId": item["id"],
                "usesBefore": remaining, "usesAfter": remaining - 1,
                "keepCost": _round(keep_cost),
                "keepReason": (f"大飞基础代价 {item['keepCost']:g}，前四层额外保留代价 {premium:g}" if premium
                               else "采用手填移动代价" if item["manualWeight"]
                               else "重弹簧不耗行动力，不能带到下一区域，优先于普通八向移动" if item["id"] == "rogue_6_scrap_M_04" and rule
                               else (rule.label if rule else "手动范围") + "，按整条路线比较移动代价"),
            })
            return (SearchState(new_state.current, new_state.ap, new_state.completed,
                                new_state.exited, new_uses, spent, new_state.market),
                    gain, effect)

        cost = int(action["cost"])
        target = action["to"]
        if action["kind"] == "exit":
            gain = self.first_value.get(target, 0.0)
            reward = self.exit_reward.get(target, {}) or {}
            premise = bool(self.exit_unconfirmed.get(target))
            events = [{
                "type": "exitReward", "node": target, "exitKind": self.exit_kind.get(target),
                "processedGood": int(reward.get("processedGood") or 0),
                "rare": bool(reward.get("processedGoodRare")),
                "note": "N16 下险路尽头不给加工品（配置项，pending）" if self.ctx.difficulty == 16 else "",
            }]
            premises = []
            generic = self._premise_for(target)
            if generic:
                premises.append(generic)
            if premise:
                events.append({
                    "type": "premiseUnknown", "node": target, "fact": "exit",
                    "note": "出口识别未确认：离层与出口奖励是条件结果，需人工核对",
                })
                premises.append({
                    "type": "unconfirmedExit", "node": target,
                    "reason": "出口类型未确认：离层与出口奖励是条件结果",
                })
            return SearchState(target, st.ap - cost, st.completed, True, st.uses, st.spent_concepts, st.market), gain, {
                "kind": "exit", "node": target, "cost": cost, "gain": gain, "apRefund": 0,
                "events": events, "exitKind": self.exit_kind.get(target), "exitReward": reward,
                "premises": premises, "premiseUnknown": bool(premises),
                "exploration": bool(self.exploration_node.get(target))}

        return self._enter_node(st, target, cost)

    def _market_after(self, st, target, item_id):
        """Use the same arrival budget for search ordering and actual scoring."""
        typ = self.nodes[target]["type"] if self.confirmed[target] and not self.unknown_node[target] else None
        visiting = target not in st.completed
        fresh = visiting and self.completion_status[target] == "not-started"
        market = st.market.advance(typ, fresh, item_id == "rogue_6_scrap_M_10")
        budget = self.portfolio.green_budget(market) if typ == "shop_green" and visiting else None
        return market, budget

    def _enter_node(self, st: SearchState, target: str, cost: int, *, item_id=None, reenter=False) -> Tuple[SearchState, float, Dict[str, Any]]:
        was_completed = reenter or target in st.completed
        if was_completed:
            gain = self.repeat_value.get(target, 0.0) if self.repeatable.get(target) else 0.0
            refund = 0
            events: List[Dict[str, Any]] = []
        else:
            gain = self.first_value.get(target, 0.0)
            refund = 0
            events = []
            if self.is_ideal.get(target) and self.ap_refund:
                if self.ideal_unconfirmed.get(target):
                    refund = 0
                    events.append({
                        "type": "premiseUnknown", "node": target, "fact": "idealSourceApRefund",
                        "note": "理想源识别未确认：+2 AP 返还未计入，需人工核对后再规划",
                    })
                else:
                    refund = self.ap_refund
                    events.append({
                        "type": "idealSourceDestroyed", "node": target,
                        "apRefund": refund, "collectibles": self.collectibles,
                        "note": "文明开化：同一理想源只返还一次",
                    })
        premises = []
        generic = self._premise_for(target)
        if generic:
            premises.append(generic)
        if any(e.get("type") == "premiseUnknown" for e in events):
            premises.append({
                "type": "unconfirmedIdealSource", "node": target,
                "reason": "理想源识别未确认：AP 返还未计入",
            })
        if self.exit_unconfirmed.get(target):
            premises.append({
                "type": "unconfirmedExit", "node": target,
                "reason": "出口标识仅 reviewed、未用户确认：AP0 只能按未离层/hunt 条件推演",
            })
        market = st.market
        budget = None
        if self.track_budget and not reenter:
            market, budget = self._market_after(st, target, item_id)
            if budget:
                gain *= budget["percent"] / 100
        ap_after = rules.settlement_ap(st.ap, cost, refund)
        step = {"kind": "move", "node": target, "cost": cost, "gain": gain,
                "apRefund": refund, "events": events, "firstClear": not was_completed,
                "premises": premises, "premiseUnknown": bool(premises),
                "exploration": bool(self.exploration_node.get(target))}
        if budget:
            step["greenBudget"] = budget
        landing = self.tunnels.get(target, target)
        if landing != target:
            step["teleportTo"] = landing
            events.append({"type":"tunnelTeleport","node":target,"to":landing})
        return SearchState(landing, ap_after, st.completed | {target}, False, st.uses, st.spent_concepts, market), gain, step

    @staticmethod
    def _candidate(st: SearchState, score: float, path, steps, events):
        end_kind = "exit" if st.exited else ("hunt" if st.ap <= 0 else "idle")
        premise = any(s.get("premiseUnknown") for s in steps)
        premises: List[Dict[str, Any]] = []
        for step in steps:
            premises.extend(step.get("premises") or [])
        notes = [e.get("note") for e in events if e.get("type") == "premiseUnknown"]
        return {
            "path": list(path), "steps": [dict(s) for s in steps], "events": list(events),
            "score": score, "apLeft": st.ap, "endKind": end_kind, "exited": st.exited,
            "premiseUnknown": premise, "premises": premises,
            "exploration": bool(any(s.get("exploration") for s in steps)),
            "notes": [n for n in notes if n],
        }

    def assign_path(self, witness, accept):
        """Minimize weighted consumption along one proven path, never reroute.

        The first search supplies a feasible upper bound. Keep distinct stocks
        and AP balances until the end, even for the same prefix of nodes.
        """
        original = witness["steps"]
        if not self.configured_items or not any(s.get("item") for s in original):
            return witness
        bounds = movement.assignment_bounds(self, original)
        ceiling = movement.assignment_key(original)
        serial = count()
        root = self.root()
        queue = [((bounds[0],), next(serial), root, (), 0.0, None)]
        seen = {}
        while queue:
            estimate, _, st, steps, score, key = heappop(queue)
            if key is not None and seen[key] != estimate:
                continue
            pos = len(steps)
            if pos == len(original):
                if score + 1e-7 >= witness["score"]:
                    cand = self._candidate(st, score, witness["path"], steps,
                                           [e for s in steps for e in s["events"]])
                    if accept(cand):
                        return cand
                continue
            if st.exited or st.ap <= 0:
                continue
            expected = original[pos]
            for action in self._moves(st, only=expected["node"]):
                if (action["kind"] == "reenter") != (expected["kind"] == "reenter"):
                    continue
                nxt, gain, effect = self._apply(st, action)
                if nxt.current != witness["path"][pos + 1]:
                    continue
                revised = steps + (dict(effect, apBefore=st.ap, apAfter=nxt.ap),)
                # Remaining charges can only raise cost and tie-break counts.
                # Thus the first accepted terminal state is cheapest.
                weight, *ties = movement.assignment_key(revised)
                bound = (round(weight + bounds[pos + 1], 6), *ties)
                if bound >= ceiling:
                    continue
                earned = score + gain
                economic = (self.portfolio.estimate(revised, self.nodes, root.current, detail=False)
                            if self.portfolio.prefer else 0)
                key = (pos + 1, nxt, round(earned, 6), economic)
                if key in seen and seen[key] <= bound:
                    continue
                seen[key] = bound
                heappush(queue, (bound, next(serial), nxt, revised, earned, key))
        return witness

    def path_shape(self, path, steps):
        # Measured on the map alone. Charge the distance to a tunnel entrance,
        # never the automatic transfer which follows it.
        gaps = span = longest = 0
        for src, step in zip(path, steps):
            dest = step["node"]
            gaps += src != dest and (src, dest) not in self.roads
            a, b = self.coords[src], self.coords[dest]
            if a and b:
                distance = abs(a[0] - b[0]) + abs(a[1] - b[1])
                span += distance
                longest = max(longest, distance)
        visited = [*path, *(s["node"] for s in steps if s.get("teleportTo"))]
        return len(visited) - len(set(visited)), longest, gaps, span

    def root(self):
        start = self.state["current"]
        done = frozenset(nid for nid, node in self.nodes.items()
                         if node.get("completed") or self.completion_status[nid] == "completed") | {start}
        return SearchState(start, int(self.state.get("ap") or 0), done, False, self.initial_uses)

    def run(self) -> List[Dict[str, Any]]:
        start = self.state.get("current")
        if not start or start not in self.nodes:
            return []
        root = self.root()
        if root.ap <= 0:
            return []
        # Reserve a slice for path diversity before the general DFS. Neither
        # search reads movement weights. Every prefix has an inventory witness.
        limit = min(MAX_ROUTE_CANDIDATES, self.max_expansions - 1)
        if (limit >= 1000 and root.ap > 1 and self.configured_items
                and not self.guard_story):
            budget = min(limit // 4, 4000)
            # Keep local chains represented alongside far-reaching choices.
            # Proximity uses grid coordinates only, regardless of item type.
            self._diverse_paths(root, budget // 2, nearby=True)
            self._diverse_paths(root, budget)
        self._search(root, limit)
        return self.candidates

    def _diverse_paths(self, root, limit, *, nearby=False):
        # One possible inventory per distinct prefix in this extra pass.
        # The general search also explores other resource states.
        def priority(child):
            st, score, _, steps, _ = child
            # As in the final ranking, a marked ideal source is known to refund
            # AP. Other fog values are only estimates. AP guides beam width
            # selection, never the score shown or compared at the end.
            uncertain = sum(1 for s in steps if s.get("exploration") and not self.is_ideal[s["node"]])
            return (-uncertain, round(score + 4 * st.ap, 6),
                    *(-v for v in self.path_shape(child[2], steps)))

        beam = [(root, 0.0, [root.current], [], [])]
        width = min(24, max(3, limit // (max(10, len(self.nodes)) * (root.ap + 2))))
        if nearby:
            width = min(24, max(width, limit // (10 * (root.ap + 2))))
        while beam:
            pool = {}
            for parent in beam:
                for step in self._children(*parent):
                    st, score, path, steps, _ = step
                    if nearby:
                        a, b = self.coords[path[-2]], self.coords[steps[-1]["node"]]
                        if a and b:
                            dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
                            if dx + dy > 2 and not (max(dx, dy) == 3 and min(dx, dy) == 0):
                                continue
                    key = (st.current, st.completed, st.ap, st.spent_concepts, st.market)
                    previous = pool.get(key)
                    if (previous is None or score > previous[1] + 1e-7 or
                            (abs(score - previous[1]) < 1e-7 and
                             self.path_shape(path, steps) < self.path_shape(previous[2], previous[3]))):
                        pool[key] = step
            beam = []
            ranked = sorted(pool.values(), key=priority, reverse=True)
            if nearby:
                ranked = ranked[:max(width, limit // (root.ap + 4))]
            for step in ranked:
                if self.expansions >= limit:
                    return
                self.expansions += 1
                self.candidates.append(self._candidate(*step))
                if len(beam) < width and not step[0].exited and step[0].ap > 0:
                    beam.append(step)

    def _search(self, root, limit):
        # A single walk with an AP refund can exhaust the entire search before
        # a single item is tried. Rotate the DFS stacks by first action.
        self.expansions += 1
        branches = deque([iter((child,))] for child in
                         self._children(root, 0.0, [root.current], [], []))
        deferred = deque()
        while branches or deferred:
            if not branches:
                branches, deferred = deferred, deque()
            pending = branches.popleft()
            while pending:
                current = next(pending[-1], None)
                if current is not None:
                    break
                pending.pop()
            else:
                continue
            if self.expansions >= self.max_expansions or len(self.candidates) >= limit:
                self.truncated = True
                break
            self.expansions += 1
            st, score, path, steps, events = current
            self.candidates.append(self._candidate(st, score, path, steps, events))
            if not st.exited and st.ap > 0 and not (self.guard_story and st.current == self.landing):
                children = self._children(st, score, path, steps, events)
                # Share the limited search budget across short prefixes. This
                # lets a walk and a second stop compete with an immediate jump.
                if steps[-1].get("walkEquivalent"):
                    deferred.append([children])
                elif self.reserve and self.carry.big and len(steps) in (2, 3):
                    branches.append([children])
                else:
                    pending.append(children)
            branches.append(pending)

    def _children(self, st, score, path, steps, events):
        actions = self._moves(st)
        walking = {(m["to"], m["cost"]) for m in actions if m["kind"] in ("move", "exit")}
        if self.configured_items:
            # Search valuable first visits before spending the bounded search
            # on loops over completed nodes. Retain every legal alternative.
            def priority(move):
                target = move.get("to") or move.get("node")
                fresh = target not in st.completed
                gain = self.first_value.get(target, 0) if fresh else 0
                item = self.configured_items.get(move.get("item"))
                if fresh and self.track_budget and self.nodes[target]["type"] == "shop_green":
                    _, budget = self._market_after(st, target, (item or {}).get("id"))
                    if budget:
                        gain *= budget["percent"] / 100
                gain += move.get("conceptBonus", 0)
                # Try confirmed exits before deep detours, then fresh confirmed
                # nodes. An early branch through fog otherwise consumes most of
                # the search budget before even one known exit is considered.
                uncertain = self.premise_node.get(target) or self.exploration_node.get(target)
                if not (self.reserve and self.carry.big):
                    return (not (fresh and self.is_ideal.get(target) and self.ap_refund),
                            -gain, move["cost"], target)
                return (target != self.landing, not self.is_exit.get(target),
                        not (fresh and self.is_ideal.get(target) and self.ap_refund),
                        bool(uncertain), not fresh, -gain, move["cost"], target)
            actions.sort(key=priority)
        seek_sand = self.sand_target and self.sand_target not in st.completed
        if self.prayer_targets or seek_sand:
            # Try immediate exits and approaches to alpha, then aim back at the
            # exit. Distances guide search order only; items can bypass roads.
            distances = self.sand_distances if seek_sand else self.prayer_distances
            def approach(move):
                nid = move.get("to") or move.get("node")
                remaining = distances.get(self.tunnels.get(nid, nid), float("inf"))
                return (nid not in self.prayer_targets, self.premise_node[nid],
                        remaining > st.ap - move["cost"], remaining,
                        self.prayer_distances.get(nid, float("inf")), nid)
            actions.sort(key=approach)
        for action in actions:
            new_st, gain, effect = self._apply(st, action)
            # Keep the item comparison but defer long continuations that spend
            # a charge for a walk of identical cost and no modelled benefit.
            if (self.reserve and self.carry.big and action["kind"] == "item"
                    and (action["to"], action["cost"]) in walking
                    and not effect.get("inventoryNotes") and not effect.get("apRefund")
                    and "satiate" not in self.state.get("relicIds", [])):
                effect["walkEquivalent"] = True
            yield (new_st, score + gain, path + [new_st.current],
                   steps + [{**effect, "apBefore": st.ap, "apAfter": new_st.ap}],
                   events + effect.get("events", []))


# ---------------------------------------------------------------------------
# 约束
# ---------------------------------------------------------------------------


def _node_types_visible(types: Sequence[str], nodes: Mapping[str, Mapping[str, Any]],
                        ctx: ScoringContext) -> Tuple[bool, bool]:
    """(是否有节点命中, 是否还有不可见节点)"""
    hit = False
    hidden = False
    for node in nodes.values():
        entry = ctx.types.get(node.get("type"))
        if node.get("revealed") and entry and node.get("type") in types:
            hit = True
        if not node.get("revealed"):
            hidden = True
    return hit, hidden


def _compare(left: Any, op: str, right: Any) -> Optional[bool]:
    if op in ("==", "="):
        return str(left) == str(right)
    try:
        a, b = float(left), float(right)
    except (TypeError, ValueError):
        return None
    if op in (">=", "gte"):
        return a >= b
    if op in ("<=", "lte"):
        return a <= b
    if op in (">", "gt"):
        return a > b
    if op in ("<", "lt"):
        return a < b
    return None


def _eval_predicate(kind: str, predicate: Mapping[str, Any], scope: str, cand, state, ctx,
                    graph, hunts_so_far: int, visited: Sequence[Mapping[str, Any]]) -> Tuple[str, str]:
    """返回 (status, evidence)。

    status: satisfied / violated / unknown / unsupported
    * 只有已实现且可核验的 predicate+scope 才给出 satisfied/violated；
    * 未支持/缺前提一律 unknown，不假判定。
    """
    if scope not in SUPPORTED_SCOPES:
        return "unknown", f"scope={scope} 未支持"

    if kind == "progress":
        if scope != "run":
            return "unknown", "progress 只支持 scope=run（跨层进度）"
        key = str(predicate.get("key") or "")
        progress = state.get("endingProgress") or {}
        if not key or key not in progress:
            return "unknown", f"跨层进度缺少 {key or '(空)'}"
        ok = _compare(progress.get(key), str(predicate.get("op") or ">="), predicate.get("value"))
        if ok is None:
            return "unknown", "进度比较不可解析"
        return ("satisfied" if ok else "violated"), f"endingProgress[{key}]={progress.get(key)}"

    if kind == "avoidTypes":
        if scope != "step":
            return "unknown", "avoidTypes 只支持 scope=step"
        avoided = [t for t in predicate.get("types") or [] if t]
        confirmed_hit = [n.get("type") for n in visited
                         if n.get("type") in avoided and n.get("confirmed") is not False]
        guessed_hit = [n.get("type") for n in visited
                       if n.get("type") in avoided and n.get("confirmed") is False]
        uncertain_on_route = [n.get("id") for n in visited
                              if n.get("confirmed") is False or not n.get("revealed")]
        if confirmed_hit:
            return "violated", "经过已确认禁区 " + "、".join(confirmed_hit)
        if guessed_hit:
            return "unknown", "禁区类型来自未确认节点 " + "、".join(guessed_hit)
        if uncertain_on_route:
            return "unknown", "路线经过未确认/迷雾节点，不能判未经过禁区"
        return "satisfied", "未经过禁区"

    if kind == "exit":
        if scope == "step":
            return "unknown", "exit 需要 layer/run 作用域"
        if cand.get("exited"):
            wanted = predicate.get("exitKind", "any")
            exit_node = _exit_node_of_path(cand, graph)
            if exit_node and exit_node.get("confirmed") is False:
                return "unknown", "出口识别未确认，不能判已离层"
            kind_ok = wanted in ("any", None) or _exit_kind_of_path(cand, graph, ctx) == wanted
            return ("satisfied" if kind_ok else "violated"), ("已离层" if kind_ok else "离层类型不符")
        return "violated", "未离层"

    if kind == "visitTypes":
        if scope == "step":
            return "unknown", "visitTypes 需要 layer/run 作用域"
        wanted = [t for t in predicate.get("types") or [] if t]
        hit, hidden = _node_types_visible(wanted, graph["nodes"], ctx)
        confirmed_hit = [n.get("type") for n in visited
                         if n.get("type") in wanted and n.get("confirmed") is not False]
        guessed_hit = [n.get("type") for n in visited
                       if n.get("type") in wanted and n.get("confirmed") is False]
        if confirmed_hit:
            return "satisfied", "路线经过已确认目标类型"
        if guessed_hit:
            return "unknown", "目标类型来自未确认节点，不能判 satisfied"
        if hidden:
            return "unknown", "存在未观测节点，不能判 violated"
        if hit:
            return "violated", "目标类型可见但未被经过"
        return "unknown", "目标类型未出现"

    if kind == "maxHunt":
        if scope == "step":
            return "unknown", "maxHunt 需要 layer/run 作用域"
        limit = _int(predicate.get("count"), 0)
        total = hunts_so_far + (1 if cand.get("endKind") == "hunt" else 0)
        return ("satisfied" if total <= limit else "violated"), f"追猎次数 {total}/{limit}"

    if kind == "minResource":
        return "unknown", "经济/支付模型未实现：不能拿起始余额假装验证"

    if kind == "unknown":
        return "unknown", "条件未核实"

    return "unsupported", f"predicate {kind!r} 未支持"


def evaluate_constraints(constraints, cand: Mapping[str, Any], state, ctx: ScoringContext,
                         graph, hunts_so_far: int) -> List[Dict[str, Any]]:
    out = []
    visited = _visited_nodes(cand, graph)
    for c in constraints:
        predicate = c.get("predicate") or {}
        kind = str(predicate.get("kind") or "unknown")
        scope = str(c.get("scope") or "layer")
        declared = str(c.get("status") or "pending")

        if declared in ("unknown", "pending", "unsupported"):
            status, evidence = "unknown", f"声明状态 {declared}，不判 verified"
        else:
            status, evidence = _eval_predicate(kind, predicate, scope, cand, state, ctx,
                                               graph, hunts_so_far, visited)
        out.append({
            "id": c.get("id"), "scope": scope, "strength": c.get("strength", "soft"),
            "source": c.get("source"), "declaredStatus": declared,
            "predicate": kind, "status": status, "evidence": evidence,
        })
    return out


def _visited_nodes(cand, graph) -> List[Dict[str, Any]]:
    seen = []
    for nid in cand.get("path") or []:
        node = graph["nodes"].get(nid)
        if node:
            seen.append({**node, "id": nid})
    return seen


def _exit_node_of_path(cand, graph) -> Optional[Mapping[str, Any]]:
    if not cand.get("exited") or not cand.get("path"):
        return None
    return graph["nodes"].get(cand["path"][-1])


def _exit_kind_of_path(cand, graph, ctx) -> Optional[str]:
    if not cand.get("exited") or not cand.get("path"):
        return None
    node = graph["nodes"].get(cand["path"][-1])
    return rules.exit_kind_of(ctx.types.get((node or {}).get("type")))


def _hard_tier(constraints: List[Mapping[str, Any]]) -> int:
    tier = 0
    for c in constraints:
        if c.get("strength") != "hard":
            continue
        tier = max(tier, CONSTRAINT_STATUS_ORDER.get(c.get("status", "unknown"), 1))
    return tier


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def plan_state(raw_state: Mapping[str, Any], *, nodes_data, squads_data, relics_data, endings_data,
               valuations: Optional[Mapping[str, Any]] = None, rulebook: Optional[Mapping[str, Any]] = None,
               top_k: int = DEFAULT_TOP_K, next_k: int = DEFAULT_NEXT_K,
               max_expansions: int = MAX_EXPANSIONS, history_advice=None) -> Dict[str, Any]:
    warnings: List[str] = []
    raw_goal = raw_state.get("goal") if isinstance(raw_state, Mapping) else None
    state = rules.normalize_state(raw_state, nodes_data, warnings)
    # Map-only imports can carry the pact marker without the relic inventory.
    marks = state.get("endingMarks") or {}
    if state["layer"] == marks.get("layer") == 5:
        if marks.get("pact") is True and "sun_pact" not in state["relicIds"]:
            state["relicIds"] = [*state["relicIds"], "sun_pact"]
        elif marks.get("pact") is False and "sun_pact" in state["relicIds"]:
            state["endingMarks"] = dict(marks, target=None)
            warnings.append("祭日之契与地图标记不一致，暂停自动选点。请重新读取当前局。")
    if isinstance(raw_state, Mapping) and raw_state.get("movementItems") is not None:
        # 归一化不保留加工品配置，这里原样带回，由 Planner 校验参数并标注来源
        state["movementItems"] = raw_state.get("movementItems")
    ctx = build_context(state, nodes_data, squads_data, relics_data, endings_data, valuations, warnings)

    goal = dict(state.get("goal") or {})
    ending = ctx.ending or {}
    if not (isinstance(raw_goal, Mapping) and "requireExit" in raw_goal):
        goal["requireExit"] = bool((ending.get("goal") or {}).get("requireExit", goal.get("requireExit", True)))
        goal["exitKind"] = (ending.get("goal") or {}).get("exitKind", goal.get("exitKind", "any"))
    state["goal"] = goal

    graph = rules.build_graph(state)
    if graph.get("tunnelWarning"):
        warnings.append(graph["tunnelWarning"])
    nodes = graph["nodes"]
    inventory = raw_state.get("ownedParts")
    inventory = inventory[:512] if isinstance(inventory,list) else []
    portfolio = Portfolio(inventory, raw_state.get("economy"), state.get("resource"))
    current = state.get("current")

    pending_nodes = state.get("pendingNodes") or []
    pending_edges = state.get("pendingEdges") or []
    if pending_nodes or pending_edges:
        pending_msg = (f"存在 {len(pending_nodes)} 个待处理截图点和 {len(pending_edges)} 条待处理边；"
                       "逐项处置前不生成执行推荐，也不替换正式地图。")
        warnings.append(pending_msg)
        return {
            "schemaVersion": rules.SCHEMA_VERSION,
            "blocked": "pending-map-conflicts",
            "next": [],
            "primary": None,
            "flight": None,
            "alternative": None,
            "routes": [],
            "exploration": [],
            "conditional": [],
            "conditionalExit": None,
            "infeasible": [],
            "pending": {
                "nodes": [{"id": n.get("id"), "x": n.get("x"), "y": n.get("y")}
                          for n in pending_nodes],
                "edges": [{"from": e.get("from"), "to": e.get("to")} for e in pending_edges],
            },
            "ending": {"id": (ctx.ending or {}).get("id"),
                        "name": (ctx.ending or {}).get("name")},
            "hunt": {"mode": state.get("huntPolicy", {}).get("mode", "auto"),
                      "willTriggerNow": False, "count": 0},
            "meta": {
                "schemaVersion": rules.SCHEMA_VERSION,
                "layer": state.get("layer"),
                "phase": ctx.phase,
                "difficulty": state.get("difficulty"),
                "riskMode": state.get("riskMode"),
                "ap": state.get("ap"),
                "current": current,
                "currentConfirmed": bool(state.get("currentConfirmed")),
                "exit": {"known": False, "kinds": [], "distance": None,
                          "node": None, "unreachable": True},
                "routeCounts": {"legal": 0, "exploration": 0,
                                 "conditional": 0, "infeasible": 0},
                "pendingNodes": len(pending_nodes),
                "pendingEdges": len(pending_edges),
            },
            "warnings": warnings,
        }

    for nid, node in nodes.items():
        entry = ctx.types.get(node.get("type"))
        if entry and entry.get("legacy_ambiguous"):
            warnings.append(f"节点 {nid} 使用旧类型 {node.get('type')}（出口/追猎语义歧义），已按未知处理，请重标。")

    uncertain = [nid for nid, n in nodes.items() if not n.get("confirmed")]
    reason_counts: Dict[str, int] = {}
    for n in nodes.values():
        reason = n.get("knowledgeReason")
        if reason not in ("game-fog", "recognition-uncertain", "template-inferred", "confirmed"):
            reason = "legacy-unrevealed" if not n.get("revealed") else "legacy-confirmed"
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
    game_fog = [nid for nid, n in nodes.items()
                if n.get("knowledgeReason") == "game-fog"]
    recognition = [nid for nid, n in nodes.items()
                   if n.get("knowledgeReason") == "recognition-uncertain"]
    template_inferred = [nid for nid, n in nodes.items()
                         if n.get("knowledgeReason") == "template-inferred"]
    completion_unknown = [nid for nid, n in nodes.items()
                          if n.get("completionStatus") == "unknown"
                          and nid not in graph.get("tunnels", {})
                          and not n.get("completed")]
    if uncertain:
        warnings.append(f"存在 {len(uncertain)} 个未确认的识别节点；未确认前结果仅供参考。")
    if game_fog:
        warnings.append(f"有 {len(game_fog)} 个游戏迷雾(game-fog)节点：按探索估计收益，不是确定 AP/掉落。")
    if recognition:
        warnings.append(f"有 {len(recognition)} 个 recognition-uncertain 节点：依赖收益归条件方案。")
    if template_inferred:
        warnings.append(f"有 {len(template_inferred)} 个 template-inferred 节点：存在性/类型未确认，不能当确定收益。")
    if completion_unknown:
        warnings.append(f"有 {len(completion_unknown)} 个节点完成态 unknown：首通/回走收益归条件方案。")
    if reason_counts.get("legacy-unrevealed"):
        warnings.append(f"有 {reason_counts['legacy-unrevealed']} 个 legacy 未揭示节点（无 knowledgeReason，按旧“迷雾”先验估算；不冒充 game-fog）。")
    unconfirmed_exits = [
        nid for nid, n in nodes.items()
        if n.get("revealed") and not n.get("confirmed", True)
        and rules.is_exit_entry(ctx.types.get(n.get("type")))
    ]
    unconfirmed_ideals = [
        nid for nid, n in nodes.items()
        if n.get("revealed") and not n.get("confirmed", True)
        and rules.is_ideal_source(n, ctx.types.get(n.get("type")))
    ]
    if unconfirmed_exits:
        warnings.append(f"{len(unconfirmed_exits)} 个出口识别未确认：进入这些出口的路线归为条件方案，离层与奖励需人工核对。")
    if unconfirmed_ideals:
        warnings.append(f"{len(unconfirmed_ideals)} 个理想源识别未确认：AP 返还未计入，相关路线归为条件方案。")

    exit_info = rules.reachable_exit(state, graph, nodes_data, kind=goal.get("exitKind", "any"))
    if goal.get("requireExit"):
        if not exit_info.get("known"):
            warnings.append("未观测到出口：离层可行性未确认，本层方案只作暂定参考。")
        elif exit_info.get("distance") is None:
            warnings.append("出口已观测但通路未观测：离层可行性未确认。")
    hunt_at_start = rules.hunt_will_trigger(state, graph, nodes_data)
    if hunt_at_start:
        warnings.append("行动力为 0 且未离层：按规则将触发追猎（节点外事件，节点效果不作用）。")

    constraints = list((ctx.ending or {}).get("constraints") or []) + list(state.get("constraints") or [])
    hunts_so_far = _int((state.get("resource") or {}).get("huntCount"), 0)
    derived_ap = bool(isinstance(raw_state, Mapping)
                      and str(raw_state.get("apSource") or "") == "derived")

    blocked: Optional[str] = None
    candidates: List[Dict[str, Any]] = []
    legal: List[Dict[str, Any]] = []
    conditional: List[Dict[str, Any]] = []
    exploration: List[Dict[str, Any]] = []
    actionable = []
    witnesses = []
    infeasible: List[Dict[str, Any]] = []
    planner = None
    trip = None
    checkpoint = None

    at_exit = rules.is_at_exit(state, graph, nodes_data)
    if state.get("exited"):
        warnings.append("本层已离层：请开始下一层或把状态改回层内节点。")
    elif at_exit:
        warnings.append("当前位置就在出口节点：本层应已结束，请把当前节点改到层内节点。")
    elif not nodes:
        warnings.append("地图为空，先添加节点。")
    elif not current:
        warnings.append("未指定当前节点（右键节点可设为当前）。")
    elif not state.get("currentConfirmed"):
        blocked = "current-unconfirmed"
        warnings.append("当前位置未确认：不输出可执行推荐。请先在界面上确认当前位置。")
    else:
        planner = Planner(state, ctx, graph, goal=goal, max_expansions=max_expansions,
                          warnings=warnings, inventory=inventory, portfolio=portfolio)
        if planner.auto_landing and not derived_ap:
            def segment(steps):
                ap_left = steps[-1]["apAfter"]
                return dict(path=[current, *(s.get("teleportTo", s["node"]) for s in steps)], steps=list(steps),
                            score=sum(s["gain"] for s in steps),
                            apLeft=ap_left, exited=False, endKind="idle" if ap_left else "hunt",
                            premiseUnknown=any(s.get("premiseUnknown") for s in steps),
                            exploration=any(s.get("exploration") for s in steps),
                            events=[e for s in steps for e in s.get("events", [])])

            def allowed(steps):
                checked = evaluate_constraints(constraints, segment(steps), state, ctx, graph, hunts_so_far)
                return _hard_tier(checked) == 0

            trip, prefix = itinerary.project(planner, planner.root(), allowed)
            if prefix and allowed(prefix):
                checkpoint = tuple(_action_key(s) for s in prefix)
            elif prefix:
                trip = None
        if trip:
            # A complete itinerary was already found. Keep a bounded secondary
            # search for direct alternatives and the existing item comparison.
            planner.max_expansions = min(planner.max_expansions, 4000)
        # On floor two, an unmet prayer requirement rules out every non-exit
        # prefix, including alternative first moves and item comparisons.
        if planner.prayer_required:
            exit_info = rules.reachable_exit(state, graph, nodes_data, target_ids=planner.prayer_targets)
        raw_candidates = [] if planner.prayer_required and not planner.prayer_targets else planner.run()
        if checkpoint:
            raw_candidates.append(segment(prefix))
        seen = set()

        def assess(cand):
            if planner.prayer_required and not (
                    cand["exited"] and cand["path"][-1] in planner.prayer_targets):
                return False
            key = tuple((*_action_key(s), s["cost"]) for s in cand["steps"])
            if key in seen:
                return False
            seen.add(key)
            cand["constraints"] = evaluate_constraints(constraints, cand, state, ctx, graph, hunts_so_far)
            cand["hardTier"] = _hard_tier(cand["constraints"])
            cand["softTier"] = max([CONSTRAINT_STATUS_ORDER.get(c["status"], 1)
                                    for c in cand["constraints"] if c.get("strength") == "soft"] or [0])
            candidates.append(cand)
            return True

        for cand in raw_candidates:
            assess(cand)

        hunt_mode = state["huntPolicy"]["mode"]
        conservative = state.get("riskMode") == "conservative"

        def sort_key(c):
            ends_in_hunt = c["endKind"] == "hunt"
            hunt_order = 0
            if hunt_mode == "avoid":
                hunt_order = int(ends_in_hunt)
            elif hunt_mode == "prefer":
                hunt_order = int(not ends_in_hunt)
            exit_order = int(conservative and not c["exited"])
            economic = 0
            if portfolio.prefer and c.get("routeClass") == "legal":
                economic = portfolio.estimate(c["steps"], nodes, current, detail=False)
            missed = bool(planner.landing and planner.landing not in c["path"])
            if planner.prayer_targets:
                missed = not (c["exited"] and c["path"][-1] in planner.prayer_targets)
            missed_sand = bool(planner.sand_target and planner.sand_target not in c["path"])
            # Hunt preference must not create a pointless round-trip between
            # already cleared tiles immediately before a marked ending.
            if planner.guard_story and not missed and ends_in_hunt and hunt_mode == "prefer" and _empty_loop(c):
                hunt_order = 1
            # Preserve AP for the return trip and allow one concept detour.
            onward = ()
            if planner.auto_landing == "fourth" and not missed:
                detour = any(s.get("conceptCopies", 0) >= 2 and s["node"] != planner.landing
                             for s in c["steps"])
                onward = (c["apLeft"] <= 0, -(c["apLeft"] + int(detour)))
            other = bool(checkpoint and (len(c["steps"]) != len(checkpoint)
                         or tuple(_action_key(s) for s in c["steps"]) != checkpoint))
            # Prefer established rewards to speculative detours for the same
            # objective. A confirmed domain marker already establishes its AP.
            speculative = c.get("routeClass") == "exploration" and any(
                s.get("exploration") and not planner.is_ideal[s["node"]] for s in c["steps"])
            return (other, missed, missed_sand, c["softTier"], speculative, onward,
                    hunt_order, exit_order, -_round(c["score"], 6), -economic,
                    len(c["steps"]), c["steps"][0]["gain"] <= 0,
                    (*planner.path_shape(c["path"], c["steps"]), tuple(c["path"])))

        for cand in candidates:
            if cand["hardTier"] >= 2:
                cand["routeClass"] = "infeasible"
                infeasible.append(cand)
            elif cand["hardTier"] == 1 or cand.get("premiseUnknown"):
                cand["routeClass"] = "conditional"
                conditional.append(cand)
            elif cand.get("exploration"):
                cand["routeClass"] = "exploration"
                exploration.append(cand)
            else:
                cand["routeClass"] = "legal"
                legal.append(cand)
        if derived_ap:
            # AP 是推算值：不给可执行推荐，所有路线降为条件方案（机器可见前提）
            moved = list(legal) + list(exploration)
            for cand in moved:
                cand["routeClass"] = "conditional"
                cand["conditionalReason"] = "derived-ap"
                cand.setdefault("premises", []).insert(0, {
                    "type": "derivedAp",
                    "reason": "当前 AP 为推算值，非实测；本路线仅作条件回放",
                })
            if moved:
                legal.clear()
                exploration.clear()
                conditional.extend(moved)
                warnings.append("当前 AP 为推算值：所有路线按条件方案输出，不生成可执行推荐。")
        # Phase 1. Every path has a playable witness. Neither inventory order
        # nor a cost assigned to a particular way of arriving ranks the paths.
        witnesses = legal + exploration
        keys = {id(c): sort_key(c) for c in witnesses}
        witnesses.sort(key=lambda c: keys[id(c)])

        def distinct(paths):
            unique = {}
            for cand in paths:
                signature = tuple((s["node"], s.get("teleportTo")) for s in cand["steps"])
                rep = unique.setdefault(signature, cand)
                if (history_advice and history_advice.enabled and rep is not cand
                        and keys.get(id(cand)) == keys.get(id(rep))
                        and cand["steps"][0].get("itemId") != rep["steps"][0].get("itemId")):
                    rep["historyAmbiguous"] = True
            return list(unique.values())

        actionable = distinct(witnesses)
        if history_advice:
            history_advice.resolve_ties(actionable, keys, nodes)
        conditional = distinct(sorted(conditional, key=sort_key))
        infeasible.sort(key=sort_key)

        # Phase 2. Optimize whole paths after ranking. The multi-leg itinerary
        # has already allocated across its checkpoint, including the return.
        def allocate(witness):
            if checkpoint and not sort_key(witness)[0]:
                return witness

            def accept(cand):
                cand["routeClass"] = witness["routeClass"]
                cand["constraints"] = evaluate_constraints(constraints, cand, state, ctx, graph, hunts_so_far)
                cand["hardTier"] = _hard_tier(cand["constraints"])
                cand["softTier"] = max((CONSTRAINT_STATUS_ORDER.get(c["status"], 1)
                                        for c in cand["constraints"] if c.get("strength") == "soft"), default=0)
                if (cand["hardTier"] != witness["hardTier"]
                        or cand["premiseUnknown"] != witness["premiseUnknown"]
                        or sort_key(cand) > sort_key(witness)):
                    return False
                for field in ("conditionalReason", "historyChanged", "historyAmbiguous"):
                    if field in witness:
                        cand[field] = witness[field]
                if witness.get("conditionalReason") == "derived-ap":
                    cand["premises"].insert(0, witness["premises"][0])
                return True

            return planner.assign_path(witness, accept)

        displayed = Counter()
        allocated = set()
        for pos, witness in enumerate(actionable):
            group = witness["routeClass"]
            if displayed[group] < max(1, top_k):
                actionable[pos] = allocate(witness)
                allocated.add(id(actionable[pos]))
                displayed[group] += 1
        legal = [c for c in actionable if c["routeClass"] == "legal"]
        exploration = [c for c in actionable if c["routeClass"] == "exploration"]
        for pos in range(min(len(conditional), max(1, top_k))):
            conditional[pos] = allocate(conditional[pos])

    def to_route(cand: Mapping[str, Any]) -> Dict[str, Any]:
        steps_out = []
        for s in cand["steps"]:
            node = nodes.get(s["node"]) or {}
            entry = ctx.types.get(node.get("type"))
            steps_out.append({
                "nodeId": s["node"], "typeId": node.get("type"),
                **{k:s[k] for k in ("teleportTo","greenBudget") if k in s},
                "name": str((entry or {}).get("name") or ("未知" if not node.get("revealed") else node.get("type"))),
                "kind": s["kind"], "cost": s["cost"], "value": _display_score(s["gain"]),
                "mode": s.get("mode") or s["kind"],
                "item": s.get("item"), "itemId": s.get("itemId"),
                "inventoryNotes": list(s.get("inventoryNotes", [])),
                "conceptBonus": _round(s.get("conceptBonus", 0)),
                "usesBefore": s.get("usesBefore"),
                "usesAfter": s.get("usesAfter"),
                "keepCost": s.get("keepCost", 0),
                "movementWeight": s.get("keepCost", 0),
                "keepReason": s.get("keepReason"),
                "apBefore": s["apBefore"], "apAfter": s["apAfter"], "apRefund": s.get("apRefund", 0),
                "knowledgeReason": node.get("knowledgeReason"),
                "existsConfirmed": node.get("existsConfirmed"),
                "typeStatus": node.get("typeStatus"),
                "completionStatus": node.get("completionStatus"),
                "exploration": bool(s.get("exploration")),
            })
        item_effects.route_effects(steps_out, nodes, inventory,
                                   state.get("relicIds", []), state.get("current"))
        movement_cost = sum(int(s.get("cost") or 0) for s in cand["steps"])
        refund_total = sum(int(s.get("apRefund") or 0) for s in cand["steps"])
        evidence = {}
        if history_advice and history_advice.enabled and steps_out and cand.get("routeClass") == "legal":
            head = steps_out[0]
            if (head.get("itemId") and head["typeId"] not in UNKNOWN_TYPES
                    and planner.confirmed[head["nodeId"]] and not head.get("exploration")):
                info = history_advice.details(head["itemId"], head["typeId"])
                evidence["history"] = dict(info, changed=bool(cand.get("historyChanged")))
        return {
            **evidence,
            "nodes": list(cand["path"]),
            "steps": steps_out,
            "carry": planner.route_carry(steps_out).summary() if planner.reserve else None,
            "economy": portfolio.estimate(cand["steps"], nodes, current),
            "score": _display_score(cand["score"]),
            "scoreLabel": SCORE_LABEL,
            "routeClass": cand.get("routeClass", "legal"),
            "conditionalReason": cand.get("conditionalReason"),
            "movementCost": movement_cost,
            "movementWeight": movement.assignment_key(cand["steps"])[0],
            "refund": refund_total,
            "netApChange": movement_cost - refund_total,
            "apCost": movement_cost - refund_total,
            "apLeft": cand["apLeft"],
            "endKind": cand["endKind"],
            "exited": cand["exited"],
            "huntWillTrigger": cand["endKind"] == "hunt",
            "premiseUnknown": bool(cand.get("premiseUnknown")),
            "exploration": bool(cand.get("exploration")),
            "rewardBasis": ("estimated" if cand.get("exploration")
                            else "conditional-estimate" if cand.get("routeClass") == "conditional"
                            else "confirmed"),
            "premises": list(cand.get("premises") or []),
            "notes": list(cand.get("notes") or []),
            "events": cand["events"],
            "constraints": cand["constraints"],
            "hardTier": cand["hardTier"],
        }

    routes = [to_route(c) for c in legal[:max(1, top_k)]]
    exploration_routes = [to_route(c) for c in exploration[:max(1, top_k)]]
    conditional_routes = [to_route(c) for c in conditional[:max(1, top_k)]]
    conditional_exit = None
    exit_candidates = [c for c in conditional if c.get("exited") and c.get("endKind") == "exit"]
    if exit_candidates:
        conditional_exit = to_route(exit_candidates[0])
        shown = {tuple(r.get("nodes") or []) for r in conditional_routes}
        if tuple(conditional_exit.get("nodes") or []) not in shown:
            conditional_routes.append(conditional_exit)
    infeasible_routes = [to_route(c) for c in infeasible[:max(1, top_k)]]

    if not candidates and not blocked:
        blocked = "no-legal-route"
        if planner and planner.prayer_required:
            warnings.append("二层缺少谒日之祈，必须从险路尽头离层。请核对尽头位置、行动力和移动预留。")
        elif planner and planner.reserve_limited:
            warnings.append("保留二四连打所需移动后暂无可走路线，请核对地图和库存。")
        else:
            warnings.append("没有任何可用边/候选路线：不输出可执行推荐；请先逐边核验结构、格数与观测状态。")

    # 位置和通路确定的迷雾路线可执行。未确认前提和违反硬约束的路线仍不参与。
    next_items: List[Dict[str, Any]] = []
    primary = None
    alternative = None
    if actionable:
        first = actionable[0]
        primary = to_route(first)
        primary["reason"] = _reason(first, state, nodes, ctx)
        primary["label"] = "当前可走段" if trip else "主推荐"
        next_items.append(_brief(primary))
        for cand in actionable[1:]:
            if cand["steps"][0]["node"] == first["steps"][0]["node"]:
                continue
            if id(cand) not in allocated:
                cand = allocate(cand)
            alt = to_route(cand)
            alt["reason"] = _reason(cand, state, nodes, ctx)
            alt["label"] = "不同首步备选"
            alternative = alt
            next_items.append(_brief(alt))
            break
        next_items = next_items[:max(1, next_k)]
    elif candidates:
        blocked = "no-legal-route"
        reasons = []
        if infeasible:
            reasons.append(f"{len(infeasible)} 条违反硬约束")
        if conditional:
            reasons.append(f"{len(conditional)} 条前提未确认")
        warnings.append(
            "没有合法路线（" + "、".join(reasons) + "）：不输出可执行下一步；条件路线仅供参考。"
        )
        for cand in conditional:
            cand["note"] = "前提未确认，不能当作合法方案"
            cand["notes"] = list(cand.get("notes") or []) + ["硬约束前提或识别结果未确认"]

    prayer = _prayer_status(state)
    prayer_exit = None
    if prayer:
        target = None
        if prayer == "missing":
            if not planner:
                prayer = "pending"
            elif not planner.prayer_targets:
                prayer = "unlocated"
            elif primary and primary["exited"] and primary["nodes"][-1] in planner.prayer_targets:
                prayer = "planned"
                target = primary["nodes"][-1]
                exit_info = rules.reachable_exit(state, graph, nodes_data, target_ids={target})
            else:
                prayer = "no-route"
        prayer_exit = {"status": prayer, "target": target}
        if planner and planner.prayer_required:
            prayer_exit["required"] = True
    sand_route = None
    if planner and planner.sand_status:
        status = planner.sand_status
        if planner.sand_target:
            if primary and planner.sand_target in primary["nodes"]:
                status = "planned"
            elif planner.prayer_required:
                status = "conflict" if primary else "blocked"
            else:
                status = "no-route"
        sand_route = {"status": status, "target": planner.sand_target}
    if planner and not trip and planner.landing and (not primary or planner.landing not in primary["nodes"]):
        warnings.append("当前推荐未能到达指定结局落点。请核对方向盘同行同列、融雪非作战等限制。")
    if planner is not None and planner.truncated:
        warnings.append("搜索达到展开上限，推荐为近似结果（truncated）。")
    if state.get("difficulty") == 16:
        shop_delta = _shop_price_delta(nodes_data)
        if shop_delta:
            warnings.append(f"N16：秘境行商/诡意行商刷新价格 +{shop_delta}（配置项，本模型未对商店价格建模）。")
        if ctx.difficulty_applied:
            warnings.append("已应用 N16 估值折价（启发式，非实测）：" + "、".join(ctx.difficulty_applied))

    calibration = _ledger_calibration(rulebook)
    missing = _prerequisite_missing(state, graph, current, goal, exit_info, {
        "recognition": recognition,
        "completion_unknown": completion_unknown,
        "template_inferred": template_inferred,
    })
    return {
        "schemaVersion": rules.SCHEMA_VERSION,
        "blocked": blocked,
        # 可执行推荐还缺什么：只列清单，绝不为凑路线自动确认出口/迷雾/完成态/边格数
        # ok 是兼容别名 == informationComplete，只表示“地图信息是否齐全”，不代表推荐可执行；
        # 判断能否执行请看 executable。
        "prerequisites": {
            "ok": not missing,
            "informationComplete": not missing,
            "executable": bool(blocked is None and primary is not None),
            "missing": missing,
        },
        "next": next_items,
        "primary": primary,
        "itinerary": trip,
        "prayerExit": prayer_exit,
        "sandRoute": sand_route,
        "movementConcepts": [
            dict(id=c.key, name=item_effects.CATALOG[c.key]["name"], copies=c.copies,
                 target=c.target, bonus=_round(c.bonus), once=c.once,
                 targets=[nid for nid, hits in planner.concept_targets.items() if c in hits])
            for c in planner.concepts
        ] if planner else [],
        "mobilityReserve": (dict(initial=planner.carry.summary(), landing=planner.landing,
                                 automatic=planner.auto_landing,
                                 limited=planner.reserve_limited)
                            if planner and planner.reserve else None),
        "flight": _flight_summary(planner, actionable[:1] + witnesses, conditional,
                                  raw_state if isinstance(raw_state, Mapping) else {}),
        "alternative": alternative,
        "routes": routes,
        "exploration": exploration_routes,
        "conditional": conditional_routes,
        "conditionalExit": conditional_exit,
        "infeasible": infeasible_routes,
        "ending": {
            "id": (ctx.ending or {}).get("id"),
            "name": (ctx.ending or {}).get("name"),
            "calibration": (ctx.ending or {}).get("calibration", "unknown"),
            "constraints": [
                {"id": c.get("id"), "scope": c.get("scope"), "strength": c.get("strength"),
                 "source": c.get("source"), "status": c.get("status")}
                for c in constraints
            ],
            "goalMet": None,
            "note": "结局资格未核实时显示 unknown，不宣称达成；进度跨层单独保存。",
        },
        "hunt": {
            "mode": state.get("huntPolicy", {}).get("mode", "auto"),
            "advice": ((ctx.squad or {}).get("huntPolicy") or {}).get("advice"),
            "adviceNote": ((ctx.squad or {}).get("huntPolicy") or {}).get("note"),
            "willTriggerNow": bool(hunt_at_start),
            "count": hunts_so_far,
            "rewards": {
                "normal": {"recruitTickets": 1, "exp": 0, "originium": 0, "collectibles": 0},
                "bossExit": {"note": "险路恶敌追猎按正常掉落；本模型未建模具体奖励。"},
            },
            "note": "追猎是节点外事件；通常追猎获得 1 张招募券（+1）。是否追猎由玩家偏好决定，不是分队硬约束。",
        },
        "meta": {
            "schemaVersion": rules.SCHEMA_VERSION,
            "layer": state.get("layer"),
            "phase": ctx.phase,
            "difficulty": state.get("difficulty"),
            "riskMode": state.get("riskMode"),
            "ap": state.get("ap"),
            "current": current,
            "currentConfirmed": bool(state.get("currentConfirmed")),
            "squadId": (ctx.squad or {}).get("id"),
            "squadName": (ctx.squad or {}).get("name"),
            "endingId": (ctx.ending or {}).get("id"),
            "goal": goal,
            "tunnels": graph.get("tunnels", {}),
            "exit": {"known": bool(exit_info.get("known")), "kinds": exit_info.get("kinds") or [],
                     "teleports": exit_info.get("teleports", []) if state.get("currentConfirmed") else [],
                     "distance": exit_info.get("distance"), "node": exit_info.get("node"),
                     "path": exit_info.get("path", []) if state.get("currentConfirmed") else [],
                     "unreachable": bool(exit_info.get("unreachable"))},
            "unknownEstimate": {k: dict(v) for k, v in ctx.unknown_estimates.items()},
            "scoreLabel": SCORE_LABEL,
            "disclaimer": "启发式收益评分，未校准；不是期望收益/胜率",
            "ledger": calibration,
            "resource": state.get("resource"),
            "civilization": state.get("civilization"),
            "revision": state.get("revision", 0),
            "candidates": len(candidates),
            "routeCounts": {
                "legal": len(legal), "exploration": len(exploration),
                "conditional": len(conditional), "infeasible": len(infeasible),
            },
            "nextLayerApDelta": state.get("nextLayerApDelta", 0),
            "truncated": bool(planner.truncated) if planner else False,
            "fogCount": len([nid for nid, n in nodes.items() if not n.get("revealed")]),
            "gameFogCount": len(game_fog),
            "knowledgeReasonCounts": reason_counts,
            "uncertainCount": len(uncertain),
            "observation": state.get("observation"),
        },
        "warnings": warnings,
    }


def _prerequisite_missing(
    state: Mapping[str, Any],
    graph: Mapping[str, Any],
    current: Optional[str],
    goal: Mapping[str, Any],
    exit_info: Mapping[str, Any],
    lists: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """把“要给出可执行推荐还缺什么”列成可操作清单。

    只做清单：不自动确认出口、迷雾、完成态或边格数，也不要求整张图类型已知。
    game-fog 不进清单——它本来就可以按探索估计走。
    """
    missing: List[Dict[str, Any]] = []
    if current and not state.get("currentConfirmed"):
        missing.append({
            "code": "current-unconfirmed",
            "label": "确认当前位置",
            "count": 1,
            "detail": f"当前节点 {current} 未确认：规划只给条件/探索参考，不给可执行下一步",
            "samples": [{"node": current}],
        })
    bad_edges = [e for e in (state.get("edges") or []) if not rules.is_edge_usable(e)]
    if bad_edges:
        samples = [{
            "from": e.get("from"), "to": e.get("to"),
            "observed": bool(e.get("observed")),
            "cellsStatus": e.get("cellsStatus"),
            "structureStatus": e.get("structureStatus"),
        } for e in bad_edges[:5]]
        missing.append({
            "code": "edges-unconfirmed",
            "label": "确认通路步数/结构",
            "count": len(bad_edges),
            "detail": f"{len(bad_edges)} 条通路的观测/格数/结构未确认，不参与正式推荐",
            "samples": samples,
        })
    lists = lists or {}
    recognition = list(lists.get("recognition") or [])
    if recognition:
        missing.append({
            "code": "nodes-recognition-uncertain",
            "label": "确认识别未定的节点",
            "count": len(recognition),
            "detail": f"{len(recognition)} 个节点识别未定（recognition-uncertain）：依赖它们的收益只算条件方案",
            "samples": [{"node": n} for n in recognition[:5]],
        })
    inferred = list(lists.get("template_inferred") or [])
    if inferred:
        missing.append({
            "code": "nodes-template-inferred",
            "label": "核对模板补出的节点",
            "count": len(inferred),
            "detail": f"{len(inferred)} 个节点来自模板推断（存在性/类型未确认），不能当确定收益",
            "samples": [{"node": n} for n in inferred[:5]],
        })
    completion_unknown = list(lists.get("completion_unknown") or [])
    if completion_unknown:
        missing.append({
            "code": "nodes-completion-unknown",
            "label": "确认节点完成态",
            "count": len(completion_unknown),
            "detail": f"{len(completion_unknown)} 个节点完成态 unknown：首通/回走收益只算条件方案",
            "samples": [{"node": n} for n in completion_unknown[:5]],
        })
    if goal.get("requireExit") and not exit_info.get("known"):
        missing.append({
            "code": "exit-unconfirmed",
            "label": "确认出口",
            "count": 1,
            "detail": "未观测到已确认出口：离层可行性未确认（不会自动确认出口）",
            "samples": [],
        })
    return missing


def _route_brief_summary(cand: Mapping[str, Any]) -> Dict[str, Any]:
    steps = cand.get("steps") or []
    used = [s for s in steps if s.get("mode") == "item" or s.get("item")]
    return {
        "nodes": list(cand.get("path") or []),
        **({"steps": [{"nodeId":s["node"],"teleportTo":s.get("teleportTo")} for s in steps]}
           if any("teleportTo" in s for s in steps) else {}),
        "score": _display_score(cand.get("score")),
        "routeClass": cand.get("routeClass"),
        "apLeft": cand.get("apLeft"),
        "firstMode": (steps[0].get("mode") if steps else None),
        "firstItem": (steps[0].get("item") if steps else None),
        "itemsUsed": [{"item": s.get("item"), "before": s.get("usesBefore"),
                       "after": s.get("usesAfter"), "cost": s.get("cost")} for s in used],
        "keepCost": movement.assignment_key(steps)[0],
        "movementWeight": movement.assignment_key(steps)[0],
    }


def _flight_summary(planner, actionable: List[Dict[str, Any]], conditional: List[Dict[str, Any]],
                    state: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    if planner is None or not planner.movement_items:
        return None
    # 用与主推荐相同的合法路线排序，按实际消耗的加工品分别取第一条。
    best_walk = None
    best_item = None
    best_by_name = {}
    for route in actionable:
        names = _route_item_names(route)
        if names:
            best_item = best_item or route
            for name in names:
                best_by_name.setdefault(name, route)
        else:
            best_walk = best_walk or route
    first = actionable[0] if actionable else None
    first_names = set(_route_item_names(first)) if first else set()
    conditional_names = {name for route in conditional for name in _route_item_names(route)}

    def item_decision(item):
        name = item["name"]
        if not item["configured"]:
            return "conditional"
        if first:
            return "use" if name in first_names else "keep"
        return "conditional" if name in conditional_names else "no-route"

    def current_targets(item):
        if not item["configured"] or item["uses"] <= item["hardReserve"]:
            return []
        via = None
        # Expose the same source detour as the selected complete route.
        if first and first["steps"] and planner.auto_landing == "entry" and first["path"][-1] == planner.landing:
            step = first["steps"][0]
            dest = step["node"]
            if (step.get("item") == item["name"] and planner.is_ideal.get(dest)
                    and not planner.ideal_unconfirmed[dest]):
                via = dest
        return planner._item_targets(planner.root(), item, via=via)

    items = [{
        "name": it["name"], "uses": it["uses"], "apCost": it["apCost"],
        "reach": it["reach"], "crossLayer": it["crossLayer"], "source": it["source"],
        "rangeLabel": it["rule"].label if it.get("rule") else None,
        "saveFlight": it["saveFlight"], "carryRole": it["carryRole"],
        "currentTargets": current_targets(it),
        "freeLast": bool(it.get("rule") and "satiate" in planner.state.get("relicIds", [])),
        "freeNow": item_effects.free(it, it["uses"], planner.state.get("relicIds", [])),
        "breakOnUse": it["broken"],
        "movementWeight": _round(it["keepCost"] + (movement.flight_premium(
            planner.ctx.layer, planner.carry.big, planner.carry.big) if it["saveFlight"] else 0)),
        "keepCost": _round(it["keepCost"]), "highValueGain": _round(it["highValueGain"]),
        "hardReserve": it["hardReserve"], "configured": it["configured"],
        "missing": it["missing"], "configIssue": it["configIssue"],
        "decision": item_decision(it),
        "itemBest": _route_brief_summary(best_by_name[it["name"]]) if it["name"] in best_by_name else None,
    } for it in planner.movement_items]
    configured = bool(planner.configured_items)
    reasons: List[str] = []
    if not configured:
        decision = "conditional"
        reasons.append("加工品配置待确认：当前没有可生成使用动作的加工品")
    elif first_names:
        decision = "use"
        reasons.append("主路线使用：" + "、".join(_route_item_names(first)))
        if best_walk is not None:
            reasons.append(f"主推荐分 {first['score']:.2f}；步行最佳 {best_walk['score']:.2f}")
    elif first is not None:
        decision = "keep"
        reasons.append("主路线全程可以步行，保留所有加工品")
        if best_item is not None:
            reasons.append(f"使用加工品的可选走法收益 {best_item['score']:.2f}")
    elif conditional_names:
        decision = "conditional"
        reasons.append("只有条件方案会用到加工品（前提未确认），不作为可用推荐")
    else:
        decision = "no-route"
        reasons.append("没有可执行的加工品方案，也没有可执行步行方案")
    if str(state.get("riskMode") or "") == "conservative":
        reasons.append("保守模式：同一排序依次考虑软约束、追猎偏好和离层，use/keep 服从主推荐")
    if str(state.get("apSource") or "") == "derived":
        reasons.append("当前 AP 为推算值：本次比较是条件回放，不宣称当时唯一可行")
    comparison_names = _route_item_names(best_item) if best_item else ()
    reference = (planner.configured_items[comparison_names[0]] if comparison_names else
                 next(iter(planner.configured_items.values()), planner.movement_items[0]))
    return {
        "schemaVersion": 1,
        "configured": configured,
        "items": items,
        "walkBest": _route_brief_summary(best_walk) if best_walk else None,
        "itemBest": _route_brief_summary(best_item) if best_item else None,
        "decision": decision,
        "apSource": str(state.get("apSource") or "unknown"),
        "heuristic": {
            "keepCost": _round(reference["keepCost"]),
            "highValueGain": _round(reference["highValueGain"]),
            "note": "先按收益和目标确定可行路线，再选择全程移动代价最低的组合。",
        },
        "reasons": reasons,
    }


def _route_item_names(route: Mapping[str, Any]) -> Tuple[str, ...]:
    return tuple(dict.fromkeys(step["item"] for step in route["steps"] if step.get("item")))


def _brief(route: Mapping[str, Any]) -> Dict[str, Any]:
    first = (route.get("steps") or [{}])[0]
    return {
        "nodeId": first.get("nodeId"),
        **{k:first[k] for k in ("teleportTo","greenBudget") if k in first},
        "kind": first.get("kind"),
        "mode": first.get("mode") or first.get("kind"),
        "item": first.get("item"),
        "typeId": first.get("typeId"),
        "name": first.get("name"),
        "score": route.get("score"),
        "immediate": first.get("value"),
        "cost": first.get("cost"),
        "movementWeight": first.get("movementWeight", 0),
        "endKind": route.get("endKind"),
        "routeClass": route.get("routeClass", "legal"),
        "rewardBasis": route.get("rewardBasis", "confirmed"),
        "reason": route.get("reason"),
        "label": route.get("label"),
    }


def _action_key(step: Mapping[str, Any]) -> Tuple[str, str, Optional[str]]:
    return (step.get("mode") or step["kind"], step["node"], step.get("item"))


def _node_name(nodes, ctx: ScoringContext, nid: str) -> str:
    node = nodes.get(nid) or {}
    entry = ctx.types.get(node.get("type"))
    if entry and not entry.get("legacy_ambiguous"):
        return str(entry.get("name") or node.get("type"))
    return "未知" if not node.get("revealed") else str(node.get("type"))


def _reason(cand: Mapping[str, Any], state, nodes, ctx: ScoringContext) -> str:
    steps = cand.get("steps") or []
    if not steps:
        return "无可行动作"
    first = steps[0]
    node = nodes.get(first["node"]) or {}
    entry = ctx.types.get(node.get("type"))
    name = str((entry or {}).get("name") or ("未知" if not node.get("revealed") else node.get("type")))
    parts = [f"进入「{name}」{first['gain']:+.1f}（{first['cost']} AP）"]
    if first.get("teleportTo"):
        parts.append(f" 从 {first['node']} 传送至 {first['teleportTo']}")
    if first.get("item"):
        parts.insert(0, f"使用「{first['item']}」")
    if first.get("conceptBonus"):
        parts.append(f"，含概念体估分 +{first['conceptBonus']:g}")
    if first.get("apRefund"):
        parts.append(f"；返还 +{first['apRefund']} AP")
    if len(steps) > 1:
        tail = " → ".join((f"密道 {s['node']} 传送至 {s['teleportTo']}" if s.get("teleportTo")
                           else _node_name(nodes, ctx, s["node"])) for s in steps[1:4])
        more = "…" if len(steps) > 4 else ""
        parts.append(f"；后续 {len(steps) - 1} 步：{tail}{more}")
    if cand.get("endKind") == "exit":
        parts.append("；从出口离层")
    elif cand.get("endKind") == "hunt":
        parts.append("；行动力耗尽未离层 → 将触发追猎")
    else:
        parts.append(f"；停在剩余 {cand.get('apLeft')} AP（未离层）")
    if cand.get("hardTier"):
        parts.append("；存在未满足的硬约束")
    return "".join(parts)


def _shop_price_delta(nodes_data) -> int:
    for entry in (nodes_data or {}).get("types", []) or []:
        if entry.get("id") in ("shop_yellow", "shop_green"):
            return _int(((entry.get("shop") or {}).get("n16PriceDelta")), 0)
    return 0


def _ledger_calibration(rulebook) -> Dict[str, Any]:
    rules_list = (rulebook or {}).get("rules") or []
    verified = sum(1 for r in rules_list if r.get("status") == "verified")
    pending = sum(1 for r in rules_list if r.get("status") == "pending")
    unsupported = sum(1 for r in rules_list if r.get("status") == "unsupported")
    page = (rulebook or {}).get("sourcePage") or {}
    return {
        "rules": {"verified": verified, "pending": pending, "unsupported": unsupported},
        "source": {
            "url": page.get("url"), "fetchedAt": page.get("snapshotDate"),
            "wikiSnapshot": page.get("wikiSnapshot"), "clientVersion": page.get("clientVersion", "pending"),
            "contentPack": page.get("contentPack", "pending"),
        },
        "valuations": "heuristic_unvalidated",
    }


__all__ = [
    "DEFAULT_NEXT_K",
    "DEFAULT_TOP_K",
    "MAX_EXPANSIONS",
    "SCORE_LABEL",
    "ScoringContext",
    "build_context",
    "evaluate_constraints",
    "layer_phase",
    "plan_state",
]
