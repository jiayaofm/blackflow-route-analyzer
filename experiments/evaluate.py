"""已知移动道具，预测落点类型。按整局留一验证。仅使用 Python 3 标准库。

与 moves.csv 放在同一目录，运行 python evaluate.py 重算 evaluation.json。
可用 python evaluate.py --export <分析器项目根目录> 在 local/ 单独评估个人样本。
导出仅以只读方式访问已有 SQLite 文件，不启动分析器，也不连接游戏。
"""

import argparse
import csv
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "moves.csv"
RESULT = ROOT / "evaluation.json"
FIELDS = ("id", "run", "item_id", "item", "target_id", "target", "origin")
TENTACLE = "rogue_6_scrap_M_10"


def export_sample(project, destination):
    """只保留匿名局号、道具和落点类别，不导出源视频、账号、实时时间和原始局号。"""
    db_path = (project / "local-data" / "blackflow.sqlite3").resolve(strict=True)
    if any(Path(str(db_path) + suffix).exists() for suffix in ("-wal", "-journal", "-shm")):
        raise RuntimeError("检测到数据库日志文件。请使用已关闭的、一致的只读快照导出。")
    node_types = json.loads((project / "data" / "nodes.json").read_bytes())["types"]
    names = {row["id"]: row["name"] for row in node_types}
    uri = db_path.as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.execute("PRAGMA query_only=ON")
        rows = con.execute("""
            SELECT m.run_id, m.item_id, i.name, m.target_type, r.origin
            FROM movement AS m
            LEFT JOIN item AS i ON m.item_id = i.id
            LEFT JOIN run AS r ON m.run_id = r.id
            ORDER BY m.run_id, m.seq
        """).fetchall()
    if not rows or any(not all(row) or row[3] not in names for row in rows):
        raise ValueError("移动记录不完整，请先核查道具和落点类别。")
    aliases = {key: f"R{i:02d}" for i, key in enumerate(sorted({r[0] for r in rows}), 1)}
    source = {"settlement": "settlement", "replay": "replay"}
    with destination.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        for index, (run, item_id, item, target_id, origin) in enumerate(rows, 1):
            writer.writerow([f"M{index:03d}", aliases[run], item_id, item,
                             target_id, names[target_id], source.get(origin, "other")])


def read_sample(path=SAMPLE):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("CSV 表头应为 " + ", ".join(FIELDS))
        records = list(reader)
    if not records or any(set(r) != set(FIELDS) or not all(r.values()) for r in records):
        raise ValueError("CSV 为空或存在缺失字段。")
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("同一条移动记录不应重复计入。")
    if len({r["run"] for r in records}) < 2:
        raise ValueError("留一局验证至少需要两局。")
    return records


def fit(training):
    """候选类型、道具计数、全局计数和同频排序都只来自本折训练局。"""
    global_counts = Counter()
    item_counts = defaultdict(Counter)
    for row in training:
        target = row["target_id"]
        global_counts[target] += 1
        item_counts[row["item_id"]][target] += 1
    order = sorted(global_counts, key=lambda t: (-global_counts[t], t))
    return order, item_counts


def predict(order, item_counts, item_id):
    """输入只有训练统计和已知道具。稳定排序保留全局频次与 ID 的决胜顺序。"""
    counts = item_counts.get(item_id, Counter())
    # 在训练折中未配对的类别计 0，自动按全局频次补齐，也包含未见道具的回退。
    ranked = sorted(order, key=lambda t: -counts[t])
    return {
        "global_top3": order[:3],
        "item_top3": ranked[:3],
        "train_item_n": sum(counts.values()),
        "train_item_types": len(counts),
    }


def score(predicted):
    """逐次汇总命中数。某折未见的真实类别仍计入分母，并记未命中。"""
    summary = {
        "n": len(predicted),
        "coverage": sum(r["train_item_n"] > 0 for r in predicted),
        "fallback": sum(r["train_item_n"] == 0 for r in predicted),
        "padded": sum(0 < r["train_item_types"] < len(r["item_top3"]) for r in predicted),
        "unseen_target": sum(not r["seen_target"] for r in predicted),
    }
    for label in ("global", "item"):
        summary[label] = {
            "top" + str(k): sum(r["target_id"] in r[label + "_top3"][:k] for r in predicted)
            for k in (1, 3)
        }
    return summary


def without_tentacles(rows):
    # 直接复用已产生的预测，只改测试分母；不删训练行、不重排。
    return score([row for row in rows if row["item_id"] != TENTACLE])


def evaluate(records):
    runs = sorted({r["run"] for r in records})
    predictions, folds = [], []
    for held_out in runs:
        train = [r for r in records if r["run"] != held_out]
        test = [r for r in records if r["run"] == held_out]
        train_ids = sorted({r["run"] for r in train})
        assert held_out not in train_ids and len(train) + len(test) == len(records)
        order, counts = fit(train)
        current = []
        for row in test:
            forecast = predict(order, counts, row["item_id"])
            current.append({**row, **forecast, "seen_target": row["target_id"] in order})
        folds.append({
            "run": held_out, "train_n": len(train), "train_runs": len(train_ids),
            "train_ids": train_ids, "train_target_types": len(order),
            "global_top3": order[:3], **score(current),
            "without_tentacles": without_tentacles(current),
        })
        predictions.extend(current)
    assert Counter(r["id"] for r in predictions) == Counter(r["id"] for r in records)
    return {
        "meta": {
            "unit": "一条已归档的加工品移动。已知道具，预测其落点类型。",
            "split": "每次留出一整局。训练与测试局号不交叠，每条记录只测试一次。按动作汇总，非各局百分比平均。",
            "ranking": "基线按训练局落点频次降序。同道具频次优先，同频按训练局全局频次再按落点 ID 升序。少于三类时优先补全局高频类别。未见道具回退到基线。",
            "isolation": "不向模型传入测试局落点、全量关联表、局号、局名或时间。全量中文名仅用于显示。候选类别仅取训练局，测试独有类别按未命中计。",
            "coverage": "coverage 为训练中见过道具的测试次数，fallback 为整条回退次数，padded 为道具已见但需补齐前三类的次数。",
            "sensitivity": "仅从每折测试计分中剔除坎诺特的触须，训练集及预测保持不变。",
            "caveats": [
                "使用已知加工品时的观测行为，不推断未使用道具的反事实，也不参与路线打分。",
                "同局内的多次移动相互关联，各局样本不平衡。训练局数少，留一验证无法证明泛化能力。",
                "道具存在目标限制，特别是触须仅能前往行商。未校正当时的实际候选、库存、可见性、玩家偏好和难度。",
                "结算履历含小八界随机落点，视频筛选排除了随机落点，两种来源口径存在差异。",
                "按局隔离仅保证本实验的训练和测试局号分离，未独立验证不同来源有无重复录像或同一玩家。",
            ],
        },
        "overall": score(predictions),
        "without_tentacles": without_tentacles(predictions),
        "folds": folds,
        "records": predictions,
        "items": {row["item_id"]: row["item"] for row in records},
        "targets": {row["target_id"]: row["target"] for row in records},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, metavar="项目根目录",
                        help="只读导出并评估个人样本，结果写入 local/")
    args = parser.parse_args()
    sample, result = SAMPLE, RESULT
    if args.export:
        folder = ROOT / "local"
        folder.mkdir(exist_ok=True)
        sample, result = folder / SAMPLE.name, folder / RESULT.name
        export_sample(args.export, sample)
    stats = evaluate(read_sample(sample))
    result.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"留一局验证，共 {len(stats['folds'])} 折，明细已写入 {result.relative_to(ROOT)}")
    for key in ("overall", "without_tentacles"):
        print(key, stats[key])


if __name__ == "__main__":
    main()
