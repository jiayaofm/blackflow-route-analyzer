"""只用决策时可见的特征。历史观测和本局状态分开，训练时可整局排除。"""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import sqlite3

from movement_rules import BIG_FLIGHTS

# 采用明确的最低证据量。局数约束避免一段反复操作独自形成一条规则。
MIN_N, MIN_RUNS = 5, 3
DETAIL_N, DETAIL_RUNS = 10, 4
PRIOR = 8
EXTRA = "movement-observations.json"
UNKNOWN = {"unknown", "unknown_sly", "unknown_fierce", None, ""}


@dataclass(frozen=True)
class Move:
    run: str
    seq: object
    item: str
    target: str
    layer: int
    side: bool
    ap: int | None = None
    cash: int | None = None
    remaining: int | None = None
    stock: tuple = ()
    sand: str | None = None
    goal: str | None = None
    manual: bool = False
    sec: float | None = None


def number(v):
    return v if type(v) is int and 0 <= v <= 9999 else None


def area_of(region):
    area = str(region or "").strip()
    roman = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
    layer = roman.get(area.removesuffix("附区"))
    if not layer:
        match = re.match(r"^第?([1-6])(?:层|[ab]?$)", area)
        layer = int(match[1]) if match else None
    return layer, "摇篮" in area or "附区" in area


def state_features(state, item):
    marks = state.get("endingMarks")
    marks = marks if isinstance(marks, dict) and marks.get("layer") == state.get("layer") else {}
    sand = None
    if all(type(marks.get(k)) is bool for k in ("alpha", "beta")):
        sand = ("α" if marks["alpha"] else "") + ("β" if marks["beta"] else "") or "无"
    resource = state.get("resource")
    resource = resource if isinstance(resource, dict) else {}
    cash = number(resource.get("originium")) if resource.get("originiumKnown") is True else None
    goal = state.get("endingId")
    moves = state.get("movementItems")
    stock = {}
    for m in moves if isinstance(moves, list) else []:
        if isinstance(m, dict) and isinstance(m.get("id"), str) and number(m.get("uses")):
            stock[m["id"]] = m["uses"]
    return dict(ap=number(state.get("ap")), cash=cash, sand=sand,
                goal=goal if isinstance(goal, str) and goal else None,
                remaining=stock.get(item), stock=tuple(sorted(stock.items())))


def load_rows(path, extra=None):
    """不启动服务器、不新建库。若实际时间在多段中重复，拒绝有歧义的映射。"""
    supplements = {}
    if extra and extra.is_file():
        for x in json.loads(extra.read_bytes())["records"]:
            key = x["run"], x["seq"], x["item"], x["target"], x["sec"]
            if key in supplements:
                raise ValueError("同一移动出现重复补录")
            supplements[key] = x
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
        sources = defaultdict(list)
        if "video_move" in names:
            for v in db.execute("""SELECT run_id,sec,item_id,target_type,layer,region,ap_before
                                 FROM video_move WHERE pair_eligible=1"""):
                sources[v["run_id"], v["sec"], v["item_id"], v["target_type"]].append(v)
        rows = []
        for m in db.execute("SELECT run_id,seq,item_id,target_type,video_sec,area FROM movement ORDER BY run_id,seq"):
            run, seq, item, target, sec, area = m
            matches = sources.get((run, sec, item, target), [])
            if len(matches) > 1:
                raise ValueError("录像证据键不唯一")
            layer, side = area_of(area)
            ap = None
            if matches:
                v = matches[0]
                layer, side = v["layer"], area_of(v["region"] or area)[1]
                ap = number(v["ap_before"])
            if not layer or not item or target in UNKNOWN:
                continue
            x = supplements.get((run, seq, item, target, sec), {})
            stock = tuple((k, number(n)) for k, n in sorted(x.get("stock", {}).items()))
            rows.append(Move(run, seq, item, target, layer, side,
                             ap if ap is not None else number(x.get("ap")), number(x.get("cash")),
                             # 可见 2 次足以确认有余次。仅见到 1 次不能排除画外同名道具。
                             n if (n := dict(stock).get(item)) and n >= 2 else None, stock, sec=sec))
        if "manual_targets" in names:
            for r in db.execute("""SELECT m.run_id,m.id,m.item_id,m.target_type,m.layer,d.state_json
                                  FROM manual_targets m JOIN decision d ON m.id=d.id
                                  WHERE d.scope='manual' AND m.mode='item' AND m.item_id IS NOT NULL"""):
                run, seq, item, target, layer, data = r
                state = json.loads(data)
                if target not in UNKNOWN and layer and state.get("currentConfirmed") is True:
                    rows.append(Move(run, seq, item, target, layer, state.get("historySide") is True,
                                     **state_features(state, item), manual=True))
    return tuple(rows)


def enough(rows, detailed=False):
    n, runs = (DETAIL_N, DETAIL_RUNS) if detailed else (MIN_N, MIN_RUNS)
    return len(rows) >= n and len({r.run for r in rows}) >= runs


def bucket(key, value):
    if value is None:
        return None
    if key == "ap":
        return value <= 2
    if key == "cash":
        return sum(value >= t for t in (15, 30, 45))
    if key == "remaining":
        return value <= 1
    return value


def conditions(q):
    if q.ap is not None:
        yield "ap", "≤2 AP" if q.ap <= 2 else "≥3 AP"
    if q.sand is not None:
        yield "sand", "沙盘 " + q.sand
    if q.remaining is not None:
        yield "remaining", "剩 1 次" if q.remaining <= 1 else "剩多次"
    if q.cash is not None:
        yield "cash", ("余额 <15", "余额 15–29", "余额 30–44", "余额 ≥45")[bucket("cash", q.cash)]
    if any(k in BIG_FLIGHTS and k != q.item for k, _ in q.stock):
        yield "other_big", "另有大飞"
    if q.goal:
        yield "goal", "同结局设置"


def same_condition(r, q, key):
    if key == "other_big":
        return any(k in BIG_FLIGHTS and k != r.item for k, _ in r.stock)
    return bucket(key, getattr(r, key)) == bucket(key, getattr(q, key))


class Model:
    def __init__(self, rows, side=False):
        self.rows = tuple(r for r in rows if r.side == side)
        self.total = Counter(r.target for r in self.rows)
        self.items = defaultdict(list)
        for r in self.rows:
            self.items[r.item].append(r)
        self.base = sorted(self.total, key=lambda t: (-self.total[t], t))

    def predict(self, q, limit=None):
        """只从训练集生成候选。未见道具、稀疏分组均保留上级排序。"""
        observed = self.items.get(q.item, [])
        sample = self.rows
        labels = []
        filters = []
        counts = self.total
        order = self.base
        rates = {}
        if enough(observed):
            sample = observed
            labels.append("同加工品")
            counts = Counter(r.target for r in sample)
            order = sorted(order, key=lambda t: -counts[t])
            rates = {t: counts[t] / len(sample) for t in order}
            group = [r for r in sample if r.layer == q.layer]
            if enough(group) and limit != "item":
                def refine(data, label):
                    nonlocal sample, counts, order, rates
                    sample = data
                    labels.append(label)
                    counts = Counter(r.target for r in sample)
                    rates = {t: (counts[t] + PRIOR * rates[t]) / (len(sample) + PRIOR) for t in order}
                    order = sorted(order, key=lambda t: -rates[t])
                refine(group, f"第 {q.layer} 层")
                filters.append("layer")
                if limit != "layer":
                    for key, label in conditions(q):
                        subset = [r for r in sample if same_condition(r, q, key)]
                        if enough(subset, detailed=True):
                            refine(subset, label)
                            filters.append(key)
        seen = defaultdict(set)
        for r in sample:
            seen[r.target].add(r.run)
        return dict(criteria=labels or ["同区域全部移动"], matched=bool(labels), filters=filters,
                    moves=len(sample), runs=len({r.run for r in sample}),
                    itemMoves=len(observed), itemRuns=len({r.run for r in observed}),
                    order=order, counts=counts, runsByType={t: len(v) for t, v in seen.items()})


def file_stamp(path):
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return None


@lru_cache(maxsize=4)
def cached(path, stamp, side):
    return Model(load_rows(path, path.with_name(EXTRA)), side)


def model_for(path, side=False):
    if not path.is_file():
        return None
    try:
        stamp = tuple(file_stamp(p) for p in (path, path.with_name(path.name + "-wal"), path.with_name(EXTRA)))
        return cached(path, stamp, side)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError):
        logging.getLogger(__name__).warning("移动样本读取失败，沿用基础规划。", exc_info=True)
        return None


class Advice:
    """每次规划只评估一次当前物品条件。分数、路径消耗、可达性都由规划器独立决定。"""
    def __init__(self, model, state, catalog, types):
        self.model = model
        self.state = state
        self.catalog = catalog
        self.types = types
        self.enabled = state.get("useHistory") is True
        self.cache = {}
        self.changed = False
        self.changed_items = set()

    def predict(self, item):
        if item not in self.cache:
            query = Move("", 0, item, "", self.state.get("layer"), self.state.get("historySide") is True,
                         **state_features(self.state, item))
            result = self.model.predict(query)
            # 对照组保留相同区域、楼层和状态条件，只去掉所用加工品的限制。
            population = Counter(r.target for r in self.model.rows
                                 if all(same_condition(r, query, key) for key in result["filters"]))
            result["population"] = population
            self.cache[item] = result
        return self.cache[item]

    def rank(self, candidate, nodes):
        if candidate.get("historyAmbiguous") or candidate.get("routeClass") != "legal" or not candidate["steps"]:
            return None
        step = candidate["steps"][0]
        item = step.get("itemId")
        node = nodes.get(step["node"]) or {}
        target = node.get("type")
        if (not item or step.get("mode") != "item" or not node.get("confirmed") or
                not node.get("revealed") or target in UNKNOWN or node.get("completed") or
                node.get("completionStatus") != "not-started" or node.get("knowledgeReason") == "game-fog"):
            return None
        prediction = self.predict(item)
        if not prediction["matched"] or prediction["runsByType"].get(target, 0) < 2:
            return None
        return item, prediction["order"].index(target)

    def resolve_ties(self, paths, keys, nodes):
        """只能在同优先级、同首步加工品的原槽位内稳定重排。"""
        if not self.enabled:
            return
        groups = defaultdict(list)
        for pos, c in enumerate(paths):
            key = keys[id(c)][:-1]  # 最后一项才是任意的节点编号序
            if ((pos and keys[id(paths[pos-1])][:-1] == key) or
                    (pos+1 < len(paths) and keys[id(paths[pos+1])][:-1] == key)):
                ranked = self.rank(c, nodes)
                if ranked:
                    item, rank = ranked
                    groups[key, item].append((pos, rank, c))
        for (_, item), group in groups.items():
            for (slot, _, _), (old, _, c) in zip(group, sorted(group, key=lambda e: e[1])):
                if slot != old:
                    self.changed = True
                    self.changed_items.add(item)
                    c["historyChanged"] = True
                    paths[slot] = c

    def details(self, item, target=None):
        p = self.predict(item)
        total = sum(p["population"].values())
        def info(t):
            count = p["counts"].get(t, 0)
            base = p["population"].get(t, 0)
            return dict(name=self.types.get(t, t), count=count, baseline=base,
                        runs=p["runsByType"].get(t, 0), type=t)
        return dict(item=self.catalog.get(item, {}).get("name", item),
                    **{k: p[k] for k in ("criteria", "runs", "moves", "itemRuns", "itemMoves", "matched")},
                    population=total, reordered=item in self.changed_items, top=[info(t) for t in p["order"][:3]],
                    target=info(target) if target else None)

    def overview(self):
        items = {key for key, row in self.catalog.items() if row.get("kind") == "move"}
        return dict(enabled=self.enabled, changed=self.changed, total=len(self.model.rows),
                    runs=len({r.run for r in self.model.rows}), layer=self.state.get("layer"),
                    side=self.state.get("historySide") is True,
                    manual=sum(r.manual for r in self.model.rows),
                    items={k: self.details(k) for k in sorted(items)})


def prepare(state):
    if state.get("useHistory") is not True and state.get("previewHistory") is not True:
        return None
    import history_db
    model = model_for(history_db.DB, state.get("historySide") is True)
    if not model or not model.rows:
        return None
    return Advice(model, state, history_db.CATALOG, history_db.TYPES)
