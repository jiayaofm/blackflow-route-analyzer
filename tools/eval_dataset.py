#!/usr/bin/env python3
"""真实截图评测框架（C 阶段：只做可核验的评估，不做无样本的承诺）。

原则：
* 预测只能来自 ``prediction`` 字段或 ``vision.analyze``；不得用真值生成预测；
* 缺图 / 缺预测 → ``not_evaluated``，不静默移出分母；
* 空数据集 / 样本不足 → ``blocked_on_samples``；
* ``status`` 只表示“评估是否执行”，``acceptance`` 才表示“是否达标”；
* 2K 为第一组、1K 为第二组，分辨率按实际像素分桶；
* 合成图只用于 tests/test_vision.py 的受控回归，不进入本报告。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import vision  # noqa: E402

#: 固化门槛（Codex 要求）
THRESHOLDS = {
    "nodePrecision": 0.95,
    "nodeRecall": 0.95,
    "edgePrecision": 0.99,
    "edgeRecall": 0.95,
    "typeAccuracy": 0.95,
    "typeCoverage": 0.80,
    "currentAccuracy": 1.00,
    "minCalibrationImages": 10,
    "minFrozenImages": 10,
}

MATCH_TOLERANCE = 0.012
REQUIRED_IMAGE_FIELDS = ("id", "width", "height", "roi", "current", "nodes", "edges")


def load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def load_nodes_data() -> Dict[str, Any]:
    with open(os.path.join(ROOT, "data", "nodes.json"), "r", encoding="utf-8") as fh:
        return json.load(fh)


def validate(dataset: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if not isinstance(dataset, dict):
        return ["dataset 必须是对象"]
    if dataset.get("schemaVersion") != 1:
        errors.append("schemaVersion 必须为 1")
    if not isinstance(dataset.get("groups"), list):
        return errors + ["groups 必须是数组"]
    seen_ids = set()
    seen_paths = set()
    for gi, group in enumerate(dataset.get("groups") or []):
        if not isinstance(group, dict):
            errors.append(f"groups[{gi}] 不是对象")
            continue
        if group.get("split") not in ("calibration", "frozen", "controlled-regression"):
            errors.append(f"groups[{gi}].split 非法")
        for ii, image in enumerate(group.get("images") or []):
            where = f"groups[{gi}].images[{ii}]"
            for field in REQUIRED_IMAGE_FIELDS:
                if field not in image:
                    errors.append(f"{where} 缺少 {field}")
            iid = image.get("id")
            if iid in seen_ids:
                errors.append(f"{where}.id 跨组重复：{iid}")
            seen_ids.add(iid)
            path = image.get("file")
            if path:
                norm = os.path.normcase(os.path.abspath(path))
                if norm in seen_paths:
                    errors.append(f"{where}.file 跨组重复：{path}")
                seen_paths.add(norm)
            roi = image.get("roi") or {}
            if not all(k in roi for k in ("x", "y", "w", "h")):
                errors.append(f"{where}.roi 需要 x/y/w/h")
            elif roi.get("w", 0) <= 0 or roi.get("h", 0) <= 0:
                errors.append(f"{where}.roi 尺寸必须为正")
            if not image.get("width") or not image.get("height"):
                errors.append(f"{where} 需要真实 width/height（不要用『1K』代替）")
            pred = image.get("prediction")
            if pred is not None:
                if not isinstance(pred, dict) or not isinstance(pred.get("nodes"), list):
                    errors.append(f"{where}.prediction 需要 nodes 数组")
            for node in image.get("nodes") or []:
                if not all(k in node for k in ("id", "cx", "cy")):
                    errors.append(f"{where} 节点缺少 id/cx/cy")
    return errors


def _bucket(width: int) -> str:
    if width >= 2000:
        return "2k"
    if width >= 900:
        return "1k"
    return "other"


def _crop(image: vision.Image, roi: Dict[str, Any]) -> vision.Image:
    x = int(roi.get("x") or 0)
    y = int(roi.get("y") or 0)
    w = int(roi.get("w") or image.width)
    h = int(roi.get("h") or image.height)
    x = max(0, min(x, image.width - 1))
    y = max(0, min(y, image.height - 1))
    w = max(1, min(w, image.width - x))
    h = max(1, min(h, image.height - y))
    rgb = bytearray(w * h * 3)
    for row in range(h):
        src = ((y + row) * image.width + x) * 3
        dst = row * w * 3
        rgb[dst:dst + w * 3] = image.rgb[src:src + w * 3]
    return vision.Image(w, h, rgb)


def _predict(image: Dict[str, Any], palette: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """返回 {status, nodes, edges, current, source, filePresent}；不伪造预测。"""
    path = image.get("file")
    file_present = bool(path) and os.path.isfile(path)
    prediction = image.get("prediction")
    if isinstance(prediction, dict) and isinstance(prediction.get("nodes"), list):
        return {
            "status": "ok",
            "nodes": prediction.get("nodes") or [],
            "edges": prediction.get("edges") or [],
            "current": prediction.get("current"),
            "source": "prediction",
            "filePresent": file_present,
        }
    if not file_present:
        return {"status": "image-missing", "source": "none", "nodes": [], "edges": [], "current": None,
                "filePresent": False}
    try:
        with open(path, "rb") as fh:
            decoded = vision.decode_png(fh.read())
        cropped = _crop(decoded, image.get("roi") or {})
        result = vision.analyze(cropped, palette)
    except Exception as exc:  # 失败必须计入分母
        return {"status": "error", "source": "vision", "error": str(exc),
                "nodes": [], "edges": [], "current": None, "filePresent": True}
    return {
        "status": "ok",
        "nodes": result.get("nodes") or [],
        "edges": result.get("edges") or [],
        "current": None,  # vision 不预测当前位置 → not_evaluated
        "source": "vision",
        "filePresent": True,
    }


def _match_nodes(pred: Sequence[Dict[str, Any]], truth: Sequence[Dict[str, Any]],
                 tol: float) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
    pairs: List[Tuple[int, int]] = []
    used_truth = set()
    unmatched_pred: List[int] = []
    for pi, p in enumerate(pred):
        px = p.get("x", p.get("cx"))
        py = p.get("y", p.get("cy"))
        best = None
        best_d = tol
        for ti, t in enumerate(truth):
            if ti in used_truth:
                continue
            d = ((px - t["cx"]) ** 2 + (py - t["cy"]) ** 2) ** 0.5
            if d <= best_d:
                best, best_d = ti, d
        if best is None:
            unmatched_pred.append(pi)
        else:
            pairs.append((pi, best))
            used_truth.add(best)
    unmatched_truth = [ti for ti in range(len(truth)) if ti not in used_truth]
    return pairs, unmatched_pred, unmatched_truth


def _ratio(tp: int, fp: int, fn: int) -> Tuple[float, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    return round(precision, 4), round(recall, 4)


def evaluate_image(image: Dict[str, Any], palette: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    truth = image.get("nodes") or []
    predicted = _predict(image, palette)
    base = {
        "id": image.get("id"),
        "resolution": {"width": image.get("width"), "height": image.get("height"),
                       "bucket": _bucket(int(image.get("width") or 0))},
        "predictionSource": predicted.get("source"),
        "filePresent": bool(predicted.get("filePresent")),
    }
    if predicted["status"] != "ok":
        return {**base, "status": predicted["status"], "error": predicted.get("error")}

    pred = predicted["nodes"]
    pairs, unmatched_pred, unmatched_truth = _match_nodes(pred, truth, MATCH_TOLERANCE)
    tp = len(pairs)
    fp = len(unmatched_pred)
    fn = len(unmatched_truth)

    type_ok = 0
    type_checked = 0
    typed_pred = 0
    for pi, ti in pairs:
        p, t = pred[pi], truth[ti]
        ptype = p.get("type")
        ttype = t.get("type")
        if ptype and ptype != "unknown":
            typed_pred += 1
        if ptype and ttype and ptype != "unknown":
            type_checked += 1
            if ptype == ttype:
                type_ok += 1
    type_accuracy = round(type_ok / type_checked, 4) if type_checked else None
    type_coverage = round(typed_pred / len(truth), 4) if truth else None

    truth_edges = {tuple(sorted((e[0], e[1]))) for e in (image.get("edges") or [])}
    id_map = {truth[ti]["id"]: pred[pi].get("id") for pi, ti in pairs if pred[pi].get("id")}
    reverse = {v: k for k, v in id_map.items()}
    pred_edge_pairs = set()
    for e in predicted["edges"]:
        a, b = e[0], e[1]
        if a == b:
            continue
        pred_edge_pairs.add(tuple(sorted((a, b))))
    translated = set()
    for a, b in pred_edge_pairs:
        if a in reverse and b in reverse:
            translated.add(tuple(sorted((reverse[a], reverse[b]))))
    edge_tp = len(translated & truth_edges)
    # 端点未匹配的预测边也是误检，不能丢出分母
    edge_fp = len(pred_edge_pairs) - edge_tp
    edge_fn = len(truth_edges - translated)
    precision, recall = _ratio(tp, fp, fn)
    edge_precision, edge_recall = _ratio(edge_tp, edge_fp, edge_fn)

    current_truth = image.get("current")
    current_pred_raw = predicted.get("current")
    current_evaluated = current_pred_raw is not None
    current_pred = None
    if current_evaluated:
        current_pred = str(current_pred_raw)
        for pi, ti in pairs:
            if str(pred[pi].get("id")) == str(current_pred_raw):
                current_pred = truth[ti]["id"]
                break
    current_ok = (current_pred == current_truth) if current_evaluated else None

    completed_truth = [n for n in truth if "completed" in n]
    completed_pred = [p for p in pred if "completed" in p]
    completed_evaluated = bool(completed_truth and completed_pred and len(completed_pred) == len(pred))
    completed_ok = None
    if completed_evaluated:
        correct = sum(1 for pi, ti in pairs if bool(pred[pi].get("completed")) == bool(truth[ti].get("completed")))
        completed_ok = round(correct / max(1, len(pairs)), 4)

    failures = []
    if current_evaluated and not current_ok:
        failures.append("current")
    if fp:
        failures.append(f"node_fp:{fp}")
    if fn:
        failures.append(f"node_fn:{fn}")
    if edge_fp:
        failures.append(f"edge_fp:{edge_fp}")
    if edge_fn:
        failures.append(f"edge_fn:{edge_fn}")

    return {
        **base,
        "status": "ok",
        "failures": failures,
        "nodes": {"truth": len(truth), "pred": len(pred), "tp": tp, "fp": fp, "fn": fn,
                  "precision": precision, "recall": recall,
                  "typeAccuracy": type_accuracy, "typeCoverage": type_coverage},
        "edges": {"truth": len(truth_edges), "pred": len(pred_edge_pairs), "tp": edge_tp,
                  "fp": edge_fp, "fn": edge_fn, "precision": edge_precision, "recall": edge_recall},
        "current": {"truth": current_truth, "pred": current_pred,
                    "evaluated": current_evaluated, "ok": current_ok},
        "completed": {"evaluated": completed_evaluated, "accuracy": completed_ok},
    }


def _sum_metric(items: Sequence[Dict[str, Any]], group: str, key: str) -> Optional[float]:
    vals = [i[group][key] for i in items if i.get("status") == "ok" and i[group].get(key) is not None]
    if not vals:
        return None
    return round(sum(vals) / len(vals), 4)


def _aggregate(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ok = [i for i in items if i.get("status") == "ok"]
    tp = sum(i["nodes"]["tp"] for i in ok)
    fp = sum(i["nodes"]["fp"] for i in ok)
    fn = sum(i["nodes"]["fn"] for i in ok)
    precision, recall = _ratio(tp, fp, fn)
    etp = sum(i["edges"]["tp"] for i in ok)
    efp = sum(i["edges"]["fp"] for i in ok)
    efn = sum(i["edges"]["fn"] for i in ok)
    ep, er = _ratio(etp, efp, efn)
    current_ok = [i["current"]["ok"] for i in ok if i["current"]["evaluated"]]
    return {
        "imagesEvaluated": len(ok),
        "nodePrecision": precision,
        "nodeRecall": recall,
        "edgePrecision": ep,
        "edgeRecall": er,
        "typeAccuracy": _sum_metric(ok, "nodes", "typeAccuracy"),
        "typeCoverage": _sum_metric(ok, "nodes", "typeCoverage"),
        "currentAccuracy": round(sum(1 for v in current_ok if v) / len(current_ok), 4) if current_ok else None,
        "completedAccuracy": _sum_metric(ok, "completed", "accuracy"),
    }


def build_report(dataset: Dict[str, Any], palette: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    errors = validate(dataset)
    if errors:
        return {"status": "invalid-dataset", "errors": errors,
                "evaluation": {"executed": False}, "acceptance": {"passed": False, "basis": "frozen", "reasons": ["schema 错误"]}}

    groups = dataset.get("groups") or []
    all_images = [img for g in groups for img in (g.get("images") or [])]
    if not all_images:
        return {
            "status": "blocked_on_samples",
            "reason": "数据集没有任何真实截图；合成图只算受控回归，不能代替真实指标。",
            "evaluation": {"executed": False, "imagesTotal": 0, "imagesEvaluated": 0},
            "acceptance": {"passed": False, "basis": "frozen", "reasons": ["无真实样本"], "thresholds": THRESHOLDS},
        }

    results = []
    for group in groups:
        items = [evaluate_image(img, palette) for img in group.get("images") or []]
        buckets: Dict[str, List[Dict[str, Any]]] = {}
        for item in items:
            bucket = (item.get("resolution") or {}).get("bucket", "other")
            buckets.setdefault(bucket, []).append(item)
        results.append({
            "id": group.get("id"),
            "split": group.get("split"),
            "label": group.get("label", ""),
            "images": len(items),
            "evaluated": sum(1 for i in items if i.get("status") == "ok"),
            "byResolution": {k: _aggregate(v) for k, v in buckets.items()},
            "overall": _aggregate(items),
            "items": items,
        })

    evaluated = [i for r in results for i in r["items"] if i.get("status") == "ok"]
    total = len(all_images)
    missing = [i for r in results for i in r["items"] if i.get("status") != "ok"]
    calib = [i for r in results if r["split"] == "calibration" for i in r["items"] if i.get("status") == "ok"]
    frozen = [i for r in results if r["split"] == "frozen" for i in r["items"] if i.get("status") == "ok"]
    calib_agg = _aggregate(calib)
    frozen_agg = _aggregate(frozen)
    overall_agg = _aggregate(evaluated)
    frozen_by_res: Dict[str, List[Dict[str, Any]]] = {}
    for item in frozen:
        bucket = (item.get("resolution") or {}).get("bucket", "other")
        frozen_by_res.setdefault(bucket, []).append(item)

    # 分组泄漏：同一局不得跨 calibration/frozen；缺 runId 不得宣称已防泄漏
    run_splits: Dict[str, set] = {}
    missing_run: List[str] = []
    for group in groups:
        split = group.get("split")
        for image in group.get("images") or []:
            rid = image.get("runId") or group.get("runId")
            if not rid:
                missing_run.append(image.get("id"))
            else:
                run_splits.setdefault(str(rid), set()).add(split)
    leaked = sorted([rid for rid, splits in run_splits.items()
                     if "calibration" in splits and "frozen" in splits])

    acceptance_reasons: List[str] = []
    if len(calib) < THRESHOLDS["minCalibrationImages"]:
        acceptance_reasons.append(f"标定样本 {len(calib)} < {THRESHOLDS['minCalibrationImages']}")
    if len(frozen) < THRESHOLDS["minFrozenImages"]:
        acceptance_reasons.append(f"冻结样本 {len(frozen)} < {THRESHOLDS['minFrozenImages']}")
    if missing:
        acceptance_reasons.append(f"{len(missing)} 张图缺失或识别失败（已计入分母），验收不通过")
    inline = [i for i in frozen if i.get("predictionSource") != "vision"]
    if inline:
        acceptance_reasons.append(f"冻结样本中 {len(inline)} 张使用内联 prediction，不是真实截图识别，不能用于验收")
    no_file = [i for i in frozen if not i.get("filePresent")]
    if no_file:
        acceptance_reasons.append(f"冻结样本中 {len(no_file)} 张缺少真实图片文件，不能用于验收")
    if missing_run:
        acceptance_reasons.append(f"{len(missing_run)} 张样本缺少 runId，无法证明标定/冻结无泄漏")
    if leaked:
        acceptance_reasons.append(f"{len(leaked)} 个 runId 同时出现在 calibration 与 frozen（分组泄漏）")

    # 验收只看 frozen；calibration/controlled-regression 不能抬高指标
    for key in ("nodePrecision", "nodeRecall", "edgePrecision", "edgeRecall",
                "typeAccuracy", "typeCoverage", "currentAccuracy"):
        need = THRESHOLDS[key]
        have = frozen_agg.get(key)
        if have is None:
            acceptance_reasons.append(f"frozen {key} 未评估")
        elif have < need:
            acceptance_reasons.append(f"frozen {key} {have} < {need}")

    complete = len(evaluated) == total and total > 0
    if total == 0:
        status = "blocked_on_samples"
    elif not complete or missing:
        status = "not_evaluated"
    else:
        status = "evaluated"

    return {
        "status": status,
        "reason": "" if status == "evaluated" else (
            "存在缺图/缺预测/识别失败，不能当作评估通过" if missing else "样本不足"),
        "profile": dataset.get("profile") or {},
        "thresholds": THRESHOLDS,
        "groups": results,
        "metrics": {
            "frozen": frozen_agg,
            "frozenByResolution": {k: _aggregate(v) for k, v in frozen_by_res.items()},
            "calibration": calib_agg,
            "overall": overall_agg,
        },
        "leakage": {
            "runIds": sorted(run_splits.keys()),
            "missingRunId": missing_run,
            "leakedRunIds": leaked,
        },
        "evaluation": {
            "executed": bool(evaluated),
            "imagesTotal": total,
            "imagesEvaluated": len(evaluated),
            "missingOrFailed": len(missing),
            "calibrationEvaluated": len(calib),
            "frozenEvaluated": len(frozen),
        },
        "acceptance": {
            "passed": status == "evaluated" and not acceptance_reasons,
            "basis": "frozen",
            "reasons": acceptance_reasons,
            "thresholds": THRESHOLDS,
            "note": "status=evaluated 只表示评估已执行；acceptance 只看 frozen，且要求真实图片识别。",
        },
        "syntheticNote": "合成样本只用于受控回归（tests/test_vision.py），不计入本报告。",
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="真实截图评测框架（C 阶段）")
    parser.add_argument("--dataset", default=os.path.join(ROOT, "data", "eval", "dataset.json"))
    parser.add_argument("--out", default=os.path.join(ROOT, "data", "eval", "report.json"))
    args = parser.parse_args(argv)

    if not os.path.isfile(args.dataset):
        report = {
            "status": "blocked_on_samples",
            "reason": f"找不到数据集 {args.dataset}；请按 data/eval/README.md 采集真实截图。",
            "evaluation": {"executed": False},
            "acceptance": {"passed": False, "reasons": ["无数据集"], "thresholds": THRESHOLDS},
        }
    else:
        report = build_report(load_json(args.dataset), vision.palette_from_nodes(load_nodes_data()))

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({
        "status": report.get("status"),
        "evaluated": (report.get("evaluation") or {}).get("imagesEvaluated"),
        "acceptance": (report.get("acceptance") or {}).get("passed"),
    }, ensure_ascii=False))
    return 0 if report.get("status") in ("evaluated", "not_evaluated", "blocked_on_samples") else 1


if __name__ == "__main__":
    sys.exit(main())
