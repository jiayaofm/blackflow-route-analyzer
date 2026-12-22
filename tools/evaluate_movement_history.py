"""逐局留出，复用与规划器相同的落点排序。只使用已确认的移动，不评估通关率。"""
from collections import Counter
import argparse
import csv
import hashlib
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from movement_history import Model, load_rows, EXTRA
from movement_rules import BIG_FLIGHTS


def test_fold(train, test, mode):
    if not train or not test or {r.run for r in train} & {r.run for r in test}:
        raise ValueError("训练集与测试集必须非空且按局隔离")
    model = Model(train)
    for q in test:
        if mode == "base":
            order, criteria = model.base, []
        elif mode == "item":
            counts = Counter(x.target for x in model.items.get(q.item, []))
            order, criteria = sorted(model.base, key=lambda t: -counts[t]), []
        else:
            result = model.predict(q, limit=mode)
            order, criteria = result["order"], result["criteria"]
        yield q.run, q.target in order[:1], q.target in order[:3], criteria


def evaluate(rows, mode, sizes=None, repeats=1):
    rng = random.Random(1217)
    output = []
    runs = sorted({x.run for x in rows})
    if sizes:
        # 抽样单元按局内观测生成稳定标识，局号脱敏、调换行序后仍可复算同一组抽样。
        signatures = {run: [] for run in runs}
        for r in rows:
            signatures[r.run].append(repr((r.item, r.target, r.layer, r.side, r.ap, r.cash,
                                            r.remaining, r.stock, r.sand, r.goal)))
        runs.sort(key=lambda run: hashlib.sha256(
            "\n".join(sorted(signatures[run])).encode("utf-8")).digest())
    for run in runs:
        test = [r for r in rows if r.run == run]
        others = [k for k in runs if k != run]
        for _ in range(repeats):
            chosen = set(rng.sample(others, sizes)) if sizes else set(others)
            train = [r for r in rows if r.run in chosen]
            output.extend(test_fold(train, test, mode))
    return output


def stats(predictions):
    return tuple(sum(p[i] for p in predictions) for i in (1, 2))


def report(rows, output=None):
    main = [r for r in rows if not r.side]
    runs = {x.run for x in main}
    assert len(runs) >= 2
    table = [["子集", "排序", "局数", "次数", "首选命中", "前三命中", "首选命中率", "前三命中率"]]
    counts = Counter()
    for mode, label in [("base", "全局"), ("item", "原道具频次"), ("layer", "分层至楼层"),
                        ("full", "分层全部条件")]:
        predictions = evaluate(main, mode)
        ordered = sorted(main, key=lambda r:r.run)
        if mode == "full":
            for _, _, _, labels in predictions:
                counts.update(labels)
        for name, group in [("主图", predictions),
                            ("五层主图", [p for r,p in zip(ordered, predictions) if r.layer == 5])]:
            top1, top3 = stats(group)
            if group:
                n = len(group)
                table.append([name, label, len({p[0] for p in group}), n, top1, top3,
                              f"{top1/n:.1%}", f"{top3/n:.1%}"])
    for record in table:
        print(*record)
    print("测试时实际使用的条件（可重叠）", dict(counts))
    curve = [["可用训练局数", "每折抽样次数", "首选命中率", "前三命中率"]]
    for size in sorted({k for k in [3, 7, 10, len(runs)-1] if k < len(runs)}):
        repeats = 1 if size == len(runs)-1 else 20
        predictions = evaluate(main, "full", size, repeats)
        top1, top3 = stats(predictions)
        curve.append([size, repeats, f"{top1/len(predictions):.1%}", f"{top3/len(predictions):.1%}"])
    for record in curve:
        print(*record)
    fifth = [r for r in main if r.layer==5]
    fly = [r for r in fifth if r.item in BIG_FLIGHTS]
    both = [r for r in fly if r.target == "destiny_point"]
    print("按规划器大飞清单，五层主图次数、大飞次数、到命运所指、共同涉及局数",
          len(fifth), len(fly), len(both), len({x.run for x in both}))
    if output:
        output.mkdir(exist_ok=True, parents=True)
        for filename, records in [("按局回测.csv", table), ("训练局数对照.csv", curve)]:
            with (output / filename).open("w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "local-data/blackflow.sqlite3")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report(load_rows(args.db, args.db.with_name(EXTRA)), args.out)
