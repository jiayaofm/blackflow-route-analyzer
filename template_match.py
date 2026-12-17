"""截图 × lubiao 模板联合验证（C1-C，纯标准库，本地离线）。

模板只提供网格结构/start/terminal，不提供随机节点真实类型。
所有模板推断结果标 ``inferred``，不自动变 observed/confirmed。
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "data", "templates",
                                     "lubiao-map-constructions.json")
SECTIONS = ("I", "II", "III", "IV", "V", "追忆")


def _section_names(markdown: str) -> List[str]:
    names = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            m = re.search(r"([IVX]+)", line)
            names.append(m.group(1) if m else ("recall" if "追忆" in line else line[3:].strip()))
    return names


def load_templates(path: Optional[str] = None) -> List[Dict[str, Any]]:
    path = path or DEFAULT_TEMPLATE_PATH
    with open(path, encoding="utf-8-sig") as stream:
        data = json.load(stream)
    maps = data.get("maps") or []
    sec_names = _section_names(data.get("markdown", ""))
    # 每个 ### 标签对应 maps 中的一项，按顺序归入最近的 ## 小节
    labels = []
    current = 0
    for line in data.get("markdown", "").splitlines():
        if line.startswith("## "):
            current += 1
        elif line.startswith("### "):
            labels.append(current - 1)
    if len(labels) != len(maps):
        labels = [i // 5 for i in range(len(maps))]
    out = []
    for i, (m, sec) in enumerate(zip(maps, labels)):
        nodes = m.get("nodes") or []
        if not nodes:
            continue
        xs = [float(n["x"]) for n in nodes]
        ys = [float(n["y"]) for n in nodes]
        grid_w = max(1.0, max(xs))
        grid_h = max(1.0, max(ys))
        tnodes = []
        for n in nodes:
            # 保留原始网格单位；x/y 只作 UI/旧路径的同一网格回退，
            # 物理匹配使用 gridX/gridY + 图片 W/H，不能再各轴独立 bbox 归一。
            tnodes.append({
                "id": "t%d" % (len(tnodes) + 1),
                "x": float(n["x"]) / grid_w,
                "y": float(n["y"]) / grid_h,
                "class": n.get("class") or "",
                "gridX": float(n["x"]), "gridY": float(n["y"]),
            })
        # 模板边端点用最近节点映射
        def nearest(px, py):
            return min(tnodes, key=lambda t: (t["gridX"] - px) ** 2 + (t["gridY"] - py) ** 2)["id"]
        tedges = []
        for e in m.get("edges") or []:
            a = nearest(float(e["x1"]), float(e["y1"]))
            b = nearest(float(e["x2"]), float(e["y2"]))
            if a != b:
                tedges.append([a, b])
        sec_name = sec_names[sec] if 0 <= sec < len(sec_names) else "sec%d" % sec
        raw_label = str(m.get("label", ""))
        mm = re.match(r"(\d+)\.(\d+)", raw_label)
        map_no = ("%s.%s" % (mm.group(1), mm.group(2))) if mm else ""
        layer = int(mm.group(1)) if mm else None
        out.append({
            "id": "%s:%s" % (sec_name, map_no or i),
            "label": raw_label,
            "mapNo": map_no,
            "section": sec_name,
            "layer": layer,
            "nodes": tnodes,
            "edges": tedges,
            "gridWidth": grid_w, "gridHeight": grid_h,
            "source": "lubiao-local",
        })
    return out


def _extent(points: Sequence[Sequence[float]]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), max(xs), min(ys), max(ys)


def _register(observed: Sequence[Sequence[float]], template_nodes: Sequence[Dict[str, Any]],
              tol: float = 0.035) -> Dict[str, Any]:
    if not observed or not template_nodes:
        return {"scale": 1.0, "scaleX": 1.0, "scaleY": 1.0,
                "tx": 0.0, "ty": 0.0, "pairs": [], "residual": 1.0}
    ox0, ox1, oy0, oy1 = _extent(observed)
    tx0, tx1, ty0, ty1 = _extent([(n["x"], n["y"]) for n in template_nodes])
    sx = max(1e-6, (ox1 - ox0) / max(1e-6, tx1 - tx0))
    sy = max(1e-6, (oy1 - oy0) / max(1e-6, ty1 - ty0))
    # 网格横纵间距通常不同；各向异性缩放才能把 17 个位置一对一钉住。
    scale_pairs = []
    if 0.1 <= sx <= 10 and 0.1 <= sy <= 10:
        scale_pairs.append((sx, sy))
    uniform = round((sx + sy) / 2, 3) if 0.1 <= (sx + sy) / 2 <= 10 else None
    if uniform:
        scale_pairs.extend([(uniform, uniform), (round(sx, 3), round(sx, 3)),
                            (round(sy, 3), round(sy, 3))])
    if not scale_pairs:
        scale_pairs = [(1.0, 1.0)]
    best = None
    for scale_x, scale_y in scale_pairs:
        for base in template_nodes[:min(8, len(template_nodes))]:
            for op in observed[:min(12, len(observed))]:
                tx = op[0] - base["x"] * scale_x
                ty = op[1] - base["y"] * scale_y
                pairs = []
                residual = 0.0
                used = set()
                for oi, o in enumerate(observed):
                    cand = None
                    bestd = tol
                    for ti, t in enumerate(template_nodes):
                        if ti in used:
                            continue
                        px, py = t["x"] * scale_x + tx, t["y"] * scale_y + ty
                        d = math.hypot(px - o[0], py - o[1])
                        if d < bestd:
                            bestd = d
                            cand = ti
                    if cand is not None:
                        used.add(cand)
                        pairs.append({"obs": oi, "template": cand, "dist": round(bestd, 4)})
                        residual += bestd
                if best is None or len(pairs) > len(best["pairs"]) or (
                        len(pairs) == len(best["pairs"]) and residual < best["residual"]):
                    best = {"scale": round((scale_x + scale_y) / 2, 4),
                            "scaleX": round(scale_x, 4), "scaleY": round(scale_y, 4),
                            "tx": tx, "ty": ty, "pairs": pairs,
                            "residual": round(residual / max(1, len(pairs)), 4)}
    return best or {"scale": 1.0, "scaleX": 1.0, "scaleY": 1.0,
                    "tx": 0.0, "ty": 0.0, "pairs": [], "residual": 1.0}


def _register_pixels(observed_norm: Sequence[Sequence[float]],
                     template_nodes: Sequence[Dict[str, Any]],
                     image_width: float, image_height: float,
                     ) -> Dict[str, Any]:
    """物理单位配准：px=tx+s*gridX, py=ty+s*gridY, x=px/W, y=py/H."""
    W, H = max(1.0, float(image_width)), max(1.0, float(image_height))
    obs = [(float(x) * W, float(y) * H) for x, y in observed_norm]
    grid = [(float(t["gridX"]), float(t["gridY"])) for t in template_nodes]
    if not obs or not grid:
        return {"scale": 1.0, "tx": 0.0, "ty": 0.0, "pairs": [],
                "residual": 1.0, "residualPx": None}
    ox0, ox1 = min(x for x, _ in obs), max(x for x, _ in obs)
    oy0, oy1 = min(y for _, y in obs), max(y for _, y in obs)
    gx0, gx1 = min(x for x, _ in grid), max(x for x, _ in grid)
    gy0, gy1 = min(y for _, y in grid), max(y for _, y in grid)
    sx = (ox1 - ox0) / max(1e-6, gx1 - gx0)
    sy = (oy1 - oy0) / max(1e-6, gy1 - gy0)
    tol = max(8.0, 0.025 * min(W, H))
    scales = {round(v, 5) for v in (sx, sy, (sx + sy) / 2) if 0.1 <= v <= 100}
    if not scales:
        scales = {1.0}
    best = None
    for scale in scales:
        tx = ox0 - gx0 * scale
        ty = oy0 - gy0 * scale
        for _ in range(2):
            pairs = []
            used = set()
            for oi, (ox, oy) in enumerate(obs):
                cand = None
                bestd = tol
                for ti, (gx, gy) in enumerate(grid):
                    if ti in used:
                        continue
                    d = math.hypot(tx + gx * scale - ox, ty + gy * scale - oy)
                    if d < bestd:
                        bestd = d
                        cand = ti
                if cand is not None:
                    used.add(cand)
                    pairs.append({"obs": oi, "template": cand, "dist": round(bestd, 3)})
            if not pairs:
                break
            # 用配对点做一次最小二乘精修，仍保持同一物理单位 scale。
            num = sum((grid[p["template"]][0] - gx0) * (obs[p["obs"]][0] - ox0)
                      + (grid[p["template"]][1] - gy0) * (obs[p["obs"]][1] - oy0) for p in pairs)
            den = sum((grid[p["template"]][0] - gx0) ** 2
                      + (grid[p["template"]][1] - gy0) ** 2 for p in pairs)
            if den > 1e-6:
                scale = max(0.1, min(100.0, num / den))
            tx = ox0 - gx0 * scale
            ty = oy0 - gy0 * scale
        residual = sum(p["dist"] for p in pairs) / max(1, len(pairs))
        key = (len(pairs), -residual)
        if best is None or key > best[0]:
            best = (key, {"scale": round(scale, 5), "tx": tx, "ty": ty,
                          "pairs": pairs, "residual": round(residual / min(W, H), 6),
                          "residualPx": round(residual, 3)})
    return best[1] if best else {"scale": 1.0, "tx": 0.0, "ty": 0.0, "pairs": [],
                                 "residual": 1.0, "residualPx": None}


def _inliers(obs: Sequence[Sequence[float]], grid: Sequence[Sequence[float]],
             sx: float, sy: float, tx: float, ty: float, tol: float,
             ) -> List[Dict[str, Any]]:
    pairs = []
    used = set()
    for oi, (ox, oy) in enumerate(obs):
        cand = None
        bestd = tol
        for ti, (gx, gy) in enumerate(grid):
            if ti in used:
                continue
            d = math.hypot(tx + gx * sx - ox, ty + gy * sy - oy)
            if d < bestd:
                bestd = d
                cand = ti
        if cand is not None:
            used.add(cand)
            pairs.append({"obs": oi, "template": cand, "dist": round(bestd, 6)})
    return pairs


def _refine_normalized(obs, grid, pairs, fallback_sx=1.0, fallback_sy=1.0):
    if len(pairs) < 2:
        return None
    n = len(pairs)
    otx = sum(grid[p["template"]][0] for p in pairs) / n
    oty = sum(grid[p["template"]][1] for p in pairs) / n
    ox_ = sum(obs[p["obs"]][0] for p in pairs) / n
    oy_ = sum(obs[p["obs"]][1] for p in pairs) / n
    varx = sum((grid[p["template"]][0] - otx) ** 2 for p in pairs)
    vary = sum((grid[p["template"]][1] - oty) ** 2 for p in pairs)
    sx = fallback_sx
    sy = fallback_sy
    if varx > 1e-9:
        sx = sum((grid[p["template"]][0] - otx) * (obs[p["obs"]][0] - ox_) for p in pairs) / varx
    if vary > 1e-9:
        sy = sum((grid[p["template"]][1] - oty) * (obs[p["obs"]][1] - oy_) for p in pairs) / vary
    if not (0.1 <= sx <= 10 and 0.1 <= sy <= 10):
        return None
    return sx, sy, ox_ - sx * otx, oy_ - sy * oty


def _ransac_normalized(obs: Sequence[Sequence[float]], tnodes: Sequence[Dict[str, Any]],
                       tol: float = 0.035) -> Dict[str, Any]:
    """部分/带噪观测的鲁棒配准：用点对投票代替 bbox 缩放。

    模板 x/y 是各轴归一化后的坐标，因此允许各轴独立缩放（sx/sy）。
    只用两对点即可给出假设；按内点数与残差选最优，再做最小二乘精修。
    """
    grid = [(float(t["x"]), float(t["y"])) for t in tnodes]
    empty = {"scaleX": 1.0, "scaleY": 1.0, "scale": 1.0, "tx": 0.0, "ty": 0.0,
             "pairs": [], "residual": 1.0}
    if not obs or not grid:
        return empty
    best = None
    n, m = len(obs), len(grid)
    obs_pairs = [(i, j) for i in range(min(n, 8)) for j in range(i + 1, min(n, 8))]
    tmp_pairs = [(a, b) for a in range(min(m, 14)) for b in range(a + 1, min(m, 14))]
    seen = set()
    perfect = min(n, m)
    for i, j in obs_pairs:
        odx = obs[j][0] - obs[i][0]
        ody = obs[j][1] - obs[i][1]
        if abs(odx) < 1e-6 and abs(ody) < 1e-6:
            continue
        for a, b in tmp_pairs:
            gdx = grid[b][0] - grid[a][0]
            gdy = grid[b][1] - grid[a][1]
            if abs(gdx) < 1e-6 and abs(gdy) < 1e-6:
                continue
            sx = odx / gdx if abs(gdx) > 1e-6 else 1.0
            sy = ody / gdy if abs(gdy) > 1e-6 else 1.0
            if not (0.1 <= sx <= 10 and 0.1 <= sy <= 10):
                continue
            if abs(gdx) > 1e-6 and abs(gdy) > 1e-6 and (sx < 0) != (sy < 0):
                continue
            tx = obs[i][0] - grid[a][0] * sx
            ty = obs[i][1] - grid[a][1] * sy
            key = (round(sx, 3), round(sy, 3), round(tx, 3), round(ty, 3))
            if key in seen:
                continue
            seen.add(key)
            pairs = _inliers(obs, grid, sx, sy, tx, ty, tol)
            if best is None or len(pairs) > len(best[0]):
                best = (pairs, sx, sy, tx, ty)
                if len(pairs) >= perfect:
                    break
        if best and len(best[0]) >= perfect:
            break
    if best is None:
        return empty
    pairs, sx, sy, tx, ty = best
    for _ in range(3):
        refined = _refine_normalized(obs, grid, pairs, sx, sy)
        if not refined:
            break
        sx, sy, tx, ty = refined
        new_pairs = _inliers(obs, grid, sx, sy, tx, ty, tol)
        if len(new_pairs) < len(pairs):
            break
        pairs = new_pairs
    residual = sum(p["dist"] for p in pairs) / max(1, len(pairs))
    return {"scaleX": round(sx, 5), "scaleY": round(sy, 5),
            "scale": round((sx + sy) / 2, 5), "tx": round(tx, 5), "ty": round(ty, 5),
            "pairs": pairs, "residual": round(residual, 6)}


def _refine_pixels(obs, grid, pairs):
    n = len(pairs)
    gx_ = sum(grid[p["template"]][0] for p in pairs) / n
    gy_ = sum(grid[p["template"]][1] for p in pairs) / n
    ox_ = sum(obs[p["obs"]][0] for p in pairs) / n
    oy_ = sum(obs[p["obs"]][1] for p in pairs) / n
    den = sum((grid[p["template"]][0] - gx_) ** 2 + (grid[p["template"]][1] - gy_) ** 2
              for p in pairs)
    if den <= 1e-9:
        return None
    num = sum((grid[p["template"]][0] - gx_) * (obs[p["obs"]][0] - ox_)
              + (grid[p["template"]][1] - gy_) * (obs[p["obs"]][1] - oy_) for p in pairs)
    s = num / den
    if not (0.1 <= s <= 100):
        return None
    return s, ox_ - s * gx_, oy_ - s * gy_


def _ransac_pixels(observed_norm: Sequence[Sequence[float]],
                   template_nodes: Sequence[Dict[str, Any]],
                   image_width: float, image_height: float) -> Dict[str, Any]:
    """物理单位（像素）鲁棒配准：同一 scale、无旋转，点对投票。"""
    W, H = max(1.0, float(image_width)), max(1.0, float(image_height))
    obs = [(float(x) * W, float(y) * H) for x, y in observed_norm]
    grid = [(float(t["gridX"]), float(t["gridY"])) for t in template_nodes]
    empty = {"scale": 1.0, "tx": 0.0, "ty": 0.0, "pairs": [], "residual": 1.0,
             "residualPx": None}
    if not obs or not grid:
        return empty
    tol = max(8.0, 0.02 * min(W, H))
    best = None
    n, m = len(obs), len(grid)
    obs_pairs = [(i, j) for i in range(min(n, 8)) for j in range(i + 1, min(n, 8))]
    tmp_pairs = [(a, b) for a in range(min(m, 14)) for b in range(a + 1, min(m, 14))]
    seen = set()
    perfect = min(n, m)
    for i, j in obs_pairs:
        od = math.hypot(obs[j][0] - obs[i][0], obs[j][1] - obs[i][1])
        if od < 1e-6:
            continue
        for a, b in tmp_pairs:
            gd = math.hypot(grid[b][0] - grid[a][0], grid[b][1] - grid[a][1])
            if gd < 1e-6:
                continue
            s = od / gd
            if not (0.1 <= s <= 100):
                continue
            tx = obs[i][0] - grid[a][0] * s
            ty = obs[i][1] - grid[a][1] * s
            key = (round(s, 4), round(tx, 2), round(ty, 2))
            if key in seen:
                continue
            seen.add(key)
            pairs = _inliers(obs, grid, s, s, tx, ty, tol)
            if best is None or len(pairs) > len(best[0]):
                best = (pairs, s, tx, ty)
                if len(pairs) >= perfect:
                    break
        if best and len(best[0]) >= perfect:
            break
    if best is None:
        return empty
    pairs, s, tx, ty = best
    for _ in range(3):
        refined = _refine_pixels(obs, grid, pairs)
        if not refined:
            break
        s, tx, ty = refined
        new_pairs = _inliers(obs, grid, s, s, tx, ty, tol)
        if len(new_pairs) < len(pairs):
            break
        pairs = new_pairs
    residual = sum(p["dist"] for p in pairs) / max(1, len(pairs))
    return {"scale": round(s, 5), "tx": round(tx, 4), "ty": round(ty, 4),
            "pairs": pairs, "residual": round(residual / min(W, H), 6),
            "residualPx": round(residual, 3)}


def match_templates(observed: Sequence[Sequence[float]],
                    templates: Optional[Sequence[Dict[str, Any]]] = None,
                    *,
                    top: int = 3,
                    layer: Optional[int] = None,
                    section: Optional[str] = None,
                    observed_edges: Optional[Sequence[Sequence[int]]] = None,
                    current_index: Optional[int] = None,
                    grid_spacing: Optional[float] = None,
                    image_width: Optional[float] = None,
                    image_height: Optional[float] = None,
                    grid_spacing_x: Optional[float] = None,
                    grid_spacing_y: Optional[float] = None) -> Dict[str, Any]:
    templates = list(templates if templates is not None else load_templates())
    if layer is not None:
        templates = [t for t in templates if t.get("layer") == layer]
    if section:
        templates = [t for t in templates if t.get("section") == section]
    results = []
    for t in templates:
        if len(observed) > len(t["nodes"]) + 3:
            continue
        if image_width and image_height:
            old_reg = _register_pixels(observed, t["nodes"], image_width, image_height)
            new_reg = _ransac_pixels(observed, t["nodes"], image_width, image_height)
        else:
            old_reg = _register(observed, t["nodes"])
            new_reg = _ransac_normalized(observed, t["nodes"])
        # 旧 bbox 配准在“完整/近完整”观测上更稳，保留既有阈值行为；
        # 只有鲁棒配准找到更多内点（部分观测/离群点）时才替换。
        reg = new_reg if len(new_reg["pairs"]) > len(old_reg["pairs"]) else old_reg
        matched = len(reg["pairs"])
        if matched < 2:
            continue
        coverage = matched / max(1, len(t["nodes"]))
        recall = matched / max(1, len(observed))
        unmatched_observed = max(0, len(observed) - matched)
        missing_template = max(0, len(t["nodes"]) - matched)
        partial = coverage < 0.65
        edge_hits = 0
        if observed_edges:
            template_edge_set = set()
            template_index = {n["id"]: i for i, n in enumerate(t["nodes"])}
            for a, b in t.get("edges") or []:
                ia = template_index.get(a)
                ib = template_index.get(b)
                if ia is None or ib is None or ia == ib:
                    continue
                template_edge_set.add((min(ia, ib), max(ia, ib)))
            obs_to_template = {p["obs"]: p["template"] for p in reg["pairs"]}
            for a, b in observed_edges:
                ta = obs_to_template.get(a)
                tb = obs_to_template.get(b)
                if ta is None or tb is None or ta == tb:
                    continue
                if (min(ta, tb), max(ta, tb)) in template_edge_set:
                    edge_hits += 1
        score = round(0.55 * coverage + 0.30 * recall + 0.15 * min(1.0, edge_hits / max(1, len(observed_edges or [1]))) - reg["residual"] * 2, 4)
        if image_width and image_height:
            conflict_tol = max(8.0, 0.25 * (grid_spacing_x or 0.02) * float(image_width)
                               if grid_spacing_x else 0.025 * min(float(image_width), float(image_height)))
            conflict = [p for p in reg["pairs"] if p["dist"] > conflict_tol]
        else:
            conflict = [p for p in reg["pairs"] if p["dist"] > 0.025]
        current_pair = next((p for p in reg["pairs"] if p["obs"] == current_index), None)
        threshold = max(0.008, 0.25 * float(grid_spacing)) if grid_spacing else 0.02
        current_residual = current_pair["dist"] if current_pair else None
        current_node = t["nodes"][current_pair["template"]] if current_pair else None
        current_class = current_node.get("class") if current_node else None
        if current_residual is not None and image_width and image_height:
            current_residual_px = current_residual
            current_residual = round(current_residual_px / min(image_width, image_height), 6)
            if grid_spacing_x and grid_spacing_y:
                gsx = float(grid_spacing_x) * float(image_width)
                gsy = float(grid_spacing_y) * float(image_height)
                threshold_px = max(8.0, 0.25 * min(gsx, gsy))
            elif grid_spacing:
                threshold_px = max(8.0, 0.25 * float(grid_spacing) * min(image_width, image_height))
            else:
                threshold_px = max(8.0, 0.02 * min(image_width, image_height))
            current_trusted = bool(current_pair and current_residual_px <= threshold_px)
        else:
            current_residual_px = None
            threshold_px = None
            current_trusted = bool(current_pair and current_residual is not None
                                   and current_residual <= threshold)
        results.append({
            "templateId": t["id"], "label": t["label"], "section": t["section"],
            "layer": t.get("layer"), "score": score,
            "coverage": round(coverage, 3), "recall": round(recall, 3),
            "residual": reg["residual"], "residualPx": reg.get("residualPx"),
            "matched": matched, "conflicts": len(conflict),
            "unmatchedObserved": unmatched_observed,
            "missingTemplate": missing_template,
            "partial": partial,
            "inlierRatio": round(recall, 3),
            "edgeHits": edge_hits,
            "transform": {"scale": reg["scale"],
                          "scaleX": reg.get("scaleX"), "scaleY": reg.get("scaleY"),
                          "tx": round(reg["tx"], 4), "ty": round(reg["ty"], 4),
                          "unit": "px/grid" if image_width and image_height else "normalized"},
            "pairs": reg["pairs"],
            "currentResidual": current_residual,
            "currentResidualPx": current_residual_px,
            "currentThreshold": (round(threshold_px, 3) if threshold_px is not None
                                 else round(threshold, 4)),
            "currentThresholdPx": (round(threshold_px, 3) if threshold_px is not None else None),
            "currentClass": current_class,
            "currentSemanticWarning": ("current 对应模板 terminal 类，仅作结构锚点，不能当出口" if current_class == "terminal" else None),
            "currentTrusted": current_trusted,
            "currentTrustReason": ("当前点重投影在格距阈值内" if current_trusted
                                   else "当前点不在匹配对或重投影超阈值"),
            "nodes": [{"id": n["id"],
                       "x": ((n["gridX"] * reg["scale"] + reg["tx"]) / image_width
                             if image_width and image_height else n["x"] * reg.get("scaleX", reg["scale"]) + reg["tx"]),
                       "y": ((n["gridY"] * reg["scale"] + reg["ty"]) / image_height
                             if image_width and image_height else n["y"] * reg.get("scaleY", reg["scale"]) + reg["ty"]),
                       # 原始 grid 单位：人工锚点标定必须用它，不能用已摆放的 x/y
                       "gridX": n.get("gridX"), "gridY": n.get("gridY"),
                       "class": n["class"], "status": "inferred"} for n in t["nodes"]],
            "gridWidth": t.get("gridWidth"), "gridHeight": t.get("gridHeight"),
            "edges": t["edges"],
            "status": "inferred",
        })
    # 同一结构常对应多张地图（如 2.4/2.5/2.7 布局相同）：按几何分组，
    # 避免把“同结构的不同编号”误报成互相冲突的候选。
    def _sig(r):
        return (len(r["nodes"]), len(r["edges"]),
                tuple(sorted((round(n.get("gridX") or 0.0, 2),
                              round(n.get("gridY") or 0.0, 2)) for n in r["nodes"])),
                round(r["transform"]["scale"], 3),
                round(r["transform"]["tx"], 2), round(r["transform"]["ty"], 2))

    groups: Dict[Any, List[Dict[str, Any]]] = {}
    for r in results:
        groups.setdefault(_sig(r), []).append(r)
    merged = []
    for g in groups.values():
        g.sort(key=lambda r: (-r["score"], r["templateId"]))
        rep = g[0]
        rep["aliases"] = [x["templateId"] for x in g]
        rep["structureCount"] = len(g)
        rep["mapAmbiguous"] = len(g) > 1
        merged.append(rep)
    results = merged
    results.sort(key=lambda r: (-r["score"], -r["coverage"], r["templateId"]))
    topn = results[:top]
    gap = round(topn[0]["score"] - topn[1]["score"], 4) if len(topn) > 1 else 1.0
    best = topn[0] if topn else None
    accepted = bool(best and best["coverage"] >= 0.5 and best["recall"] >= 0.9
                    and best["residual"] <= 0.035
                    and gap >= 0.12 and best["score"] >= 0.45 and best["conflicts"] == 0
                    and (current_index is None or best.get("currentTrusted")))
    failures = []
    acceptance = {}
    reason_suffix = ""
    if best:
        current_ok = current_index is None or bool(best.get("currentTrusted"))
        checks = {
            "coverage": (best["coverage"], 0.50, best["coverage"] >= 0.50),
            "recall": (best["recall"], 0.90, best["recall"] >= 0.90),
            "residual": (best["residual"], 0.035, best["residual"] <= 0.035),
            "gap": (gap, 0.12, gap >= 0.12),
            "score": (best["score"], 0.45, best["score"] >= 0.45),
            "conflicts": (best["conflicts"], 0, best["conflicts"] == 0),
            "current": (bool(best.get("currentTrusted")) if current_index is not None else None,
                        True if current_index is not None else None, current_ok),
        }
        acceptance = {
            name: {"value": value, "threshold": threshold, "pass": bool(ok)}
            for name, (value, threshold, ok) in checks.items()
        }
        labels = {
            "coverage": "覆盖不足",
            "recall": "截图点未全部对上",
            "residual": "残差过大",
            "gap": "候选差距不足",
            "score": "分数不足",
            "conflicts": "存在冲突",
            "current": "当前点重投影未达阈值",
        }
        failures = [labels[name] for name, check in acceptance.items() if not check["pass"]]
        if best.get("mapAmbiguous"):
            reason_suffix = f"；结构相同的地图 {len(best['aliases'])} 张（{', '.join(best['aliases'][:6])}），编号需人工确认"
    reason = ("" if accepted else ("；".join(failures) if failures else "无候选")) + reason_suffix
    return {"candidates": topn, "gap": gap, "accepted": accepted,
            "currentIndex": current_index, "gridSpacing": grid_spacing,
            "reason": reason,
            "acceptance": acceptance,
            "requiresHumanConfirm": True}
