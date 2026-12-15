"""网格拟合与吸附（C1-B，纯标准库）。

输入归一化节点坐标，估计 x/y 轴间距与原点，把候选吸附到网格交点；
只保留相邻网格通路（水平/垂直），拒绝跨格/斜向假边。
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


def _median(values: Sequence[float]) -> float:
    vals = sorted(values)
    if not vals:
        return 0.0
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def _cluster_centers(values: Sequence[float], tol: float = 0.035) -> List[float]:
    ordered = sorted(float(v) for v in values if math.isfinite(float(v)))
    groups: List[List[float]] = []
    for v in ordered:
        if groups and v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


def estimate_spacing(values: Sequence[float], lo: float, hi: float) -> float:
    """先聚类去碎片，再取相邻中心差中位数；避免局部碎片把间距压小。"""
    centers = _cluster_centers(values)
    diffs = [b - a for a, b in zip(centers, centers[1:]) if lo <= b - a <= hi]
    if diffs:
        return round(_median(diffs), 4)
    return round((lo + hi) / 2.0, 4)


def fit_axis(values: Sequence[float], spacing: float, tol: float) -> Dict[str, Any]:
    """用模 spacing 的直方图找原点；返回 origin/inliers/residual。"""
    vals = list(values)
    if not vals or spacing <= 0:
        return {"origin": 0.0, "spacing": spacing, "inliers": [], "residual": 0.0}
    best_origin = 0.0
    best_in: List[float] = []
    best_res = 1e9
    bins = 40
    for k in range(bins):
        origin = spacing * k / bins
        inn = []
        res = 0.0
        for v in vals:
            delta = ((v - origin) % spacing + spacing) % spacing
            if min(delta, spacing - delta) <= tol:
                inn.append(v)
                res += min(delta, spacing - delta)
        if len(inn) > len(best_in) or (len(inn) == len(best_in) and res < best_res):
            best_origin, best_in, best_res = origin, inn, res
    return {"origin": round(best_origin, 4), "spacing": spacing,
            "inliers": sorted(best_in), "residual": round(best_res / max(1, len(best_in)), 4)}


def fit_grid(points: Sequence[Sequence[float]],
             x_range: Tuple[float, float] = (0.05, 0.20),
             y_range: Tuple[float, float] = (0.08, 0.24)) -> Optional[Dict[str, Any]]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if len(xs) < 3 or len(ys) < 3:
        return None
    sx = estimate_spacing(xs, x_range[0], x_range[1])
    sy = estimate_spacing(ys, y_range[0], y_range[1])
    xfit = fit_axis(xs, sx, max(0.012, sx * 0.28))
    yfit = fit_axis(ys, sy, max(0.012, sy * 0.20))
    if len(xfit["inliers"]) < 3 or len(yfit["inliers"]) < 3:
        return None
    return {
        "spacingX": sx, "spacingY": sy,
        "originX": xfit["origin"], "originY": yfit["origin"],
        "residualX": xfit["residual"], "residualY": yfit["residual"],
        "inliersX": len(xfit["inliers"]), "inliersY": len(yfit["inliers"]),
    }


def grid_xy(grid: Dict[str, Any], x: float, y: float) -> Tuple[int, int]:
    return (round((x - grid["originX"]) / grid["spacingX"]),
            round((y - grid["originY"]) / grid["spacingY"]))


def snap_nodes(nodes: Sequence[Dict[str, Any]], grid: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """把候选吸附到最近网格交点；同格合并，离格过远的丢弃。"""
    tol_x = max(0.012, grid["spacingX"] * 0.35)
    tol_y = max(0.012, grid["spacingY"] * 0.30)
    cells: Dict[Tuple[int, int], Dict[str, Any]] = {}
    rejected: List[Dict[str, Any]] = []
    for n in nodes:
        ix, iy = grid_xy(grid, n["x"], n["y"])
        gx = grid["originX"] + ix * grid["spacingX"]
        gy = grid["originY"] + iy * grid["spacingY"]
        if abs(n["x"] - gx) > tol_x or abs(n["y"] - gy) > tol_y:
            rejected.append({**n, "reason": "off-grid"})
            continue
        key = (ix, iy)
        prev = cells.get(key)
        if prev is None or float(n.get("area") or 0) > float(prev.get("area") or 0):
            cells[key] = {**n, "x": round(gx, 4), "y": round(gy, 4),
                          "gridX": ix, "gridY": iy,
                          "residual": round(math.hypot(n["x"] - gx, n["y"] - gy), 4)}
    out = sorted(cells.values(), key=lambda n: (n.get("gridY", 0), n.get("gridX", 0)))
    for i, n in enumerate(out, start=1):
        n["id"] = "n%d" % i
    return out, rejected


def grid_edge_cells(a: Dict[str, Any], b: Dict[str, Any], grid: Dict[str, Any]) -> Optional[int]:
    """仅接受水平/垂直相邻格；返回路径格数，斜向/跨格返回 None。"""
    ax, ay = a["gridX"], a["gridY"]
    bx, by = b["gridX"], b["gridY"]
    dx, dy = abs(bx - ax), abs(by - ay)
    if dx == 0 and dy == 1:
        return 1
    if dy == 0 and dx == 1:
        return 1
    return None
