"""按局复算落点排序、批次留出和敏感性分析。运行 python experiments/compare.py。"""

import csv
import json
import random
from pathlib import Path
from statistics import mean

if __package__:
    from .evaluate import evaluate, fit, predict, read_sample, score
    from .rules import write_rules
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from evaluate import evaluate, fit, predict, read_sample, score
    from rules import write_rules


ROOT = Path(__file__).resolve().parent
RANDOM_AND_TENTACLES = {"M_07", "M_10"}
RESTRICTED = RANDOM_AND_TENTACLES | {"M_13", "M_15", "M_16"}
FULL = "合并留一局"
HOLDOUT = "原七局训练，新增局测试"


def read_cohort(path, rows):
    with path.open(encoding="utf-8-sig", newline="") as f:
        records = list(csv.DictReader(f))
    groups = {}
    for r in records:
        if r["run"] in groups or r["batch"] not in ("original", "new") or r["finished"] not in ("0", "1"):
            raise ValueError(f"重复局号或分组错误：{r}")
        groups[r["run"]] = r
    if set(groups) != {r["run"] for r in rows}:
        raise ValueError("cohort.csv 与 moves.csv 的局号不一致")
    return groups


def holdout(train, test):
    if not train or not test or {r["run"] for r in train} & {r["run"] for r in test}:
        raise ValueError("训练局和测试局必须非空，且局号不能重叠")
    order, counts = fit(train)
    return [{**r, **predict(order, counts, r["item_id"]), "seen_target": r["target_id"] in order}
            for r in test]


def bootstrap(diffs, sizes):
    """对同一批测试局做配对重抽样，每次按动作总数计算前三命中率差值。"""
    rng = random.Random(1217)
    delta = []
    for _ in range(5000):
        indices = rng.choices(range(len(sizes)), k=len(sizes))
        delta.append(sum(diffs[i] for i in indices) / sum(sizes[i] for i in indices))
    delta.sort()
    return [delta[125], delta[4874]]


def summarize(predictions, fixed):
    result = score(predictions)
    runs = sorted({r["run"] for r in predictions})
    by_run = {run: score([r for r in predictions if r["run"] == run]) for run in runs}
    result["runs"] = len(runs)
    for k in ("top1", "top3"):
        for method in ("global", "item"):
            result[method][k + "_macro"] = mean(s[method][k] / s["n"] for s in by_run.values())
    diffs = [s["item"]["top3"] - s["global"]["top3"] for s in by_run.values()]
    result["win_tie_loss"] = [sum(x > 0 for x in diffs), diffs.count(0), sum(x < 0 for x in diffs)]
    if fixed:
        result["test_run_bootstrap_top3_diff"] = bootstrap(diffs, [s["n"] for s in by_run.values()])
    return result, by_run


def cases(rows, groups):
    # 先筛选再拆分，以便敏感性分析也从训练集剔除对应动作。
    free = [r for r in rows if r["item_id"][-4:] not in RESTRICTED]
    yield "旧样本留一局", [r for r in rows if groups[r["run"]]["batch"] == "original"], False
    yield "新增样本留一局", [r for r in rows if groups[r["run"]]["batch"] == "new"], False
    yield FULL, rows, False
    yield "仅结算可见局", [r for r in rows if groups[r["run"]]["finished"] == "1"], False
    yield "去随机和触须", [r for r in rows if r["item_id"][-4:] not in RANDOM_AND_TENTACLES], False
    yield "去随机与限定落点", free, False
    yield "同时去空地", [r for r in free if r["target_id"] != "forest_empty"], False
    yield HOLDOUT, rows, True
    yield HOLDOUT + "，去随机与限定落点", free, True


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)


def report(output=ROOT):
    rows = read_sample()
    groups = read_cohort(ROOT / "cohort.csv", rows)
    stats = {}
    detail = [["测试口径", "测试局数", "移动数", "基线首选", "道具首选", "基线前三", "道具前三",
               "基线前三按局平均", "道具前三按局平均", "前三按局胜平负"]]
    per_run = [["测试口径", "局号", "移动数", "基线首选命中", "道具首选命中",
                "基线前三命中", "道具前三命中", "前三命中差"]]
    for name, data, fixed in cases(rows, groups):
        if fixed:
            predictions = holdout([r for r in data if groups[r["run"]]["batch"] == "original"],
                                  [r for r in data if groups[r["run"]]["batch"] == "new"])
            if name == HOLDOUT:
                write_json(output / "holdout.json", predictions)
        else:
            evaluation = evaluate(data)
            predictions = evaluation["records"]
            if name == FULL:
                write_json(output / "evaluation.json", evaluation)

        result, by_run = summarize(predictions, fixed)
        stats[name] = result
        for run, s in by_run.items():
            base, item = s["global"], s["item"]
            per_run.append([name, run, s["n"], base["top1"], item["top1"], base["top3"],
                            item["top3"], item["top3"] - base["top3"]])
        n = result["n"]
        hits = [result[m][k] for k in ("top1", "top3") for m in ("global", "item")]
        detail.append([name, result["runs"], n, *(f"{v}/{n} ({v/n:.1%})" for v in hits),
                       f"{result['global']['top3_macro']:.1%}", f"{result['item']['top3_macro']:.1%}",
                       "/".join(map(str, result["win_tie_loss"]))])

    write_json(output / "comparison.json", stats)
    write_csv(output / "分组评估.csv", detail)
    write_csv(output / "逐局命中.csv", per_run)
    write_rules(output / "rules.csv")
    return stats


if __name__ == "__main__":
    for name, result in report().items():
        print(name, result["runs"], "局", result["n"], "次，前三命中",
              result["global"]["top3"], "→", result["item"]["top3"])
