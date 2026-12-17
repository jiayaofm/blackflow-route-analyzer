"""从分局匿名移动记录枚举全部实际出现的道具与落点二项关联规则。"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rules():
    with (ROOT / "moves.csv").open(encoding="utf-8-sig", newline="") as f:
        moves = list(csv.DictReader(f))
    if not moves or len({r["id"] for r in moves}) != len(moves):
        raise ValueError("移动表为空或有重复记录")
    total = len(moves)
    a, b, joint = Counter(), Counter(), Counter()
    runs = defaultdict(set)
    item, target = {}, {}
    for row in moves:
        x, y = row["item_id"], row["target_id"]
        item[x], target[y] = row["item"], row["target"]
        a[x] += 1
        b[y] += 1
        joint[x, y] += 1
        runs[x, y].add(row["run"])
    result = []
    for (x, y), n in sorted(joint.items(), key=lambda t: (-t[1], t[0])):
        result.append([item[x], target[y], n, len(runs[x, y]), a[x], b[y], total,
                       round(n/total, 9), round(n/a[x], 9), round(n*total/(a[x]*b[y]), 9),
                       x, y])
    return result


def write_rules(path):
    rows = rules()
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["道具A", "落点B", "共同出现次数", "涉及局数", "A次数", "B次数", "总次数",
                    "支持度", "置信度", "提升度", "道具编号", "落点编号"])
        w.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    count = write_rules(ROOT / "rules.csv")
    print(f"已导出 {count} 种搭配，支持度和置信度以 0 到 1 的小数表示。")
