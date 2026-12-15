"""Candidate-only inference for visible game fog. Never mutates route inputs."""
from collections import Counter, defaultdict, deque
from heapq import heappop, heappush
import json
from pathlib import Path

DATA = Path(__file__).parent / "data"
LAYERS = json.loads((DATA / "fog_rules.json").read_bytes())["layers"]
MAPS = json.loads((DATA / "templates/lubiao-map-constructions.json").read_bytes())["maps"]
COMBAT = {"combat_normal", "combat_elite", "resident", "boss_exit"}


def supported(domains, bounds, overflow=0):
    """One integral flow, then test each unused choice for an alternating cycle.

    Exactly N units enter N cells. Mandatory type quotas go straight to the
    sink. The optional shared spill arc lets at most 'overflow' cells exceed
    type maxima, without relaxing minima or any cell's domain.
    """
    n = len(domains)
    cap = defaultdict(dict)
    def link(u, v, amount):
        cap[u][v] = amount
        cap[v][u] = 0
    for key, values in domains.items():
        link("src", (0, key), 1)
        for t in values:
            link((0, key), (1, t), 1)
    spare = n
    for t in set(bounds).union(*domains.values()):
        low, high = bounds.get(t, (0, n))
        if high < low or low < 0:
            return None
        spare -= low
        link((1, t), "end", low)
        link((1, t), "extra", high-low)
        if overflow and high<n:
            link((1, t), "spill", n-high)
    if spare < 0:
        return None
    link("extra", "end", spare)
    if overflow:
        link("spill", "extra", overflow)
    def search(source, stop=None):
        parent = {source: None}
        queue = deque([source])
        while queue:
            u = queue.popleft()
            for v, room in cap[u].items():
                if room > 0 and v not in parent:
                    parent[v] = u
                    if v == stop:
                        return parent
                    queue.append(v)
        return parent
    for _ in range(n):
        prev = search("src", "end")
        v = "end"
        if v not in prev:
            return None
        while v != "src":
            u = prev[v]
            cap[u][v] -= 1
            cap[v][u] += 1
            v = u
    closures = {t: search((1,t)) for t in set().union(*domains.values())}
    return {k: {t for t in choices if cap[(1,t)][(0,k)] or (0,k) in closures[t]}
            for k, choices in domains.items()}


def minimum_overflow(domains, bounds):
    """Find the smallest excess forced by observations alone, before user pins."""
    strict = supported(domains, bounds)
    if strict is not None or not domains:
        return 0, strict
    low, high = 1, len(domains)
    best = supported(domains, bounds, high)
    if best is None:
        return 0, None
    while low < high:
        mid = (low + high) // 2
        choices = supported(domains, bounds, mid)
        if choices is None:
            low = mid + 1
        else:
            high, best = mid, choices
    return high, best


def template_graph(tpl):
    point = lambda x,y: (x//24,y//24)
    nodes = {point(r["x"],r["y"]):r["class"] for r in tpl["nodes"]}
    edges = {frozenset((point(e["x1"],e["y1"]),point(e["x2"],e["y2"]))) for e in tpl["edges"]}
    return nodes, edges


def match(layer, nodes, edges):
    # Match complete memory geometry, including edges. A player can have moved already.
    coords = {}
    for key, n in nodes.items():
        xy = n.get("gridXY")
        if n.get("source") != "memory" or not isinstance(xy,list) or len(xy)!=2 or not all(type(x) is int for x in xy):
            return None
        coords[key] = tuple(xy)
    if not coords or len(set(coords.values())) != len(coords):
        return None
    left, top = min(x for x,y in coords.values()), max(y for x,y in coords.values())
    pts = {i:(x-left,top-y) for i,(x,y) in coords.items()}
    links = {frozenset((pts[a],pts[b])) for a,b,c in edges if c == 1}
    matches = set()
    for tpl in MAPS:
        label = tpl["label"].split("地图")[0]
        if not label.startswith(layer[0]+".") or len(tpl["nodes"])!=len(nodes):
            continue
        cells, pairs = template_graph(tpl)
        if set(pts.values())==set(cells) and links==pairs and len(links)==len(edges):
            matches.add((label,next(i for i,p in pts.items() if cells[p]=="start")))
    return next(iter(matches)) if len(matches)==1 else None


def distances(start, links):
    adj = defaultdict(list)
    for a,b,c in links:
        adj[a].append((b,c))
        adj[b].append((a,c))
    d = {start:0}
    q = [(0,start)]
    while q:
        cost,i = heappop(q)
        if cost != d[i]:
            continue
        for j,w in adj[i]:
            if j not in d or cost+w < d[j]:
                d[j] = cost+w
                heappush(q,(cost+w,j))
    return d


def roamer_state(node):
    """Manual corrections override the read value. Missing is not a negative."""
    for source in ("manualMarkers", "markerRead"):
        flags = node.get(source)
        if isinstance(flags, dict) and type(flags.get("roamer")) is bool:
            return flags["roamer"]
    return None


def roamer_status(nodes, count, complete):
    """Expose the floor observation independently of quota and display filters."""
    states = [roamer_state(n) for n in nodes]
    if any(states):
        return "present"
    # An import count also covers disconnected islands. A mismatched count
    # signals a cropped or edited floor, even when a smaller template matches.
    if count is not None:
        complete = (type(count) is int and count == len(nodes)
                    and all(n.get("source") == "memory" for n in nodes))
    if complete and len(nodes) > 1 and all(value is False for value in states):
        return "none"
    return "unknown"


def solve(layer, fog, known, steps, complete=False, pins=None, *, no_roamers=False):
    rules = LAYERS[layer]["types"]
    tally = Counter(known)
    rows, limits, domains = {}, {}, {}
    visible_excess = 0
    for t,r in rules.items():
        if r["quantity"] and t!="forest_empty":
            lo,hi = r["quantity"]
            visible_excess += max(0,tally[t]-hi)
            limits[t]=(max(0,lo-tally[t]) if complete else 0,max(0,hi-tally[t]))
    def order(t):
        return -(rules[t]["layerPercent"] or 0),t
    for key, family in fog.items():
        distance = steps.get(key)
        pool = [t for t in rules if t!="forest_empty" and
                (family not in ("event","combat") or (t in COMBAT)==(family=="combat"))]
        short = {t for t in pool if distance is None or distance in rules[t]["steps"] or distance in rules[t].get("online",[])}
        row = rows[key] = dict(distance=distance)
        # A floor observation is stronger than the historical quantity table.
        # Remove the base before flow, so even a relaxed quota cannot restore it.
        if no_roamers and "resident" in pool:
            if "resident" in short:
                row["residentNote"]="本层没有流窜“居民”，已排除居民据点。"
            pool.remove("resident")
            short.discard("resident")
        domains[key] = short
        row.update(base=len(pool),pool=sorted(pool,key=order),byDistance=sorted(short,key=order))
    extra, valid = minimum_overflow(domains, limits)
    if valid is None:
        empty = next((k for k,v in domains.items() if not v), None)
        reason = (f"{empty} 的迷雾类别与起点步数不符，请核对起点和通路" if empty is not None
                  else "无法满足整层数量下限，请核对完整地图和改写节点")
        for row in rows.values():
            row["candidates"]=[]
        return dict(rows=rows, feasible=False, reason=reason)
    for key,t in (pins or {}).items():
        if key not in domains or t not in domains[key]:
            return dict(rows=rows,feasible=False,reason="指定类型与迷雾类别、楼层或起点步数不符")
        domains[key]={t}
    # A what-if choice must not buy more exceptions than the map requires.
    if pins:
        valid = supported(domains, limits, extra)
    for key,row in rows.items():
        row["candidates"]=sorted(valid[key],key=order) if valid is not None else []
    return dict(rows=rows, feasible=valid is not None, quotaOverflow=visible_excess+extra,
                reason=None if valid is not None else "试选组合与本层数量冲突，请撤销或更换假设")


def infer(data):
    if not isinstance(data,dict):
        raise ValueError("无效地图")
    zone = data.get("zoneId") or ""
    layer = str(data.get("layer"))
    if zone=="zone_4_1" and layer=="4":
        layer="4R"
    elif zone and zone!="zone_"+layer:
        return dict(unavailable="特殊区域暂不套用普通层规则")
    if layer not in LAYERS or data.get("difficulty")!=16:
        return dict(unavailable="当前仅适用 N16 普通 I–V 层及已标明的 IV 追忆")
    raw,paths=data.get("nodes"),data.get("edges")
    if not isinstance(raw,list) or not isinstance(paths,list) or len(raw)>100 or len(paths)>400:
        raise ValueError("地图规模或格式不支持")
    nodes={n["id"]:n for n in raw}
    if len(nodes)!=len(raw) or not all(isinstance(k,str) and k for k in nodes):
        raise ValueError("节点编号无效")
    links=[]
    for e in paths:
        a,b,c=e.get("from"),e.get("to"),e.get("cells")
        if (a in nodes and b in nodes and a!=b and e.get("observed") is True and
            e.get("structureStatus")=="confirmed" and e.get("cellsStatus")=="confirmed"
            and type(c) is int and 1<=c<=50 and e.get("cellsKnown") is not False):
            links.append((a,b,c))
    template=match(layer,nodes,links)
    start=data.get("start") or (template[1] if template else None)
    if start not in nodes:
        start=None
    fog, known, skipped = {},[],[]
    excluded = set(data.get("excluded") or [])
    for key,n in nodes.items():
        t=n.get("type")
        if key in excluded:
            skipped.append(key)
        elif not n.get("revealed") and n.get("knowledgeReason")=="game-fog" and n.get("existsConfirmed") is True:
            fog[key]=n.get("unknownKind") or {"unknown_fierce":"combat","unknown_sly":"event"}.get(t)
        elif n.get("confirmed") is True and n.get("revealed") is True and t in LAYERS[layer]["types"]:
            known.append(t)
        else:
            skipped.append(key)
    if start in fog:
        return dict(unavailable="起点不能是未揭示的迷雾格")
    d=distances(start,links) if start else {}
    lo,hi=LAYERS[layer]["size"]
    connected=bool(start and len(d)==len(nodes) and len(paths)==len(links))
    whole=bool(connected and lo<=len(nodes)<=hi and (template or data.get("complete") is True))
    exact=whole and not skipped
    notices=[]
    if not whole:
        notices.append("起点或完整通路待核，暂不按步数和数量下限筛选")
    elif skipped:
        notices.append("有未核对或改写的格子，暂不套用数量下限")
    if template and start!=template[1]:
        notices.append("已手动覆盖模板起点")
    if template and not data.get("start"):
        notices.append("起点按完整模板推定，结果以该匹配成立为前提")
    if layer=="4R":
        notices.append("追忆沿用单独统计，尚缺独立实战回放")
    # Filter the suggestions after solving. Repeated types are possible, and
    # an all-repeat cell must not make the other cells look contradictory.
    seen = set()
    if data.get("hideSeen", True) is not False:
        # A named point is already visible on the map even while its existence
        # awaits review. Only the display filter uses it, never the hard quotas.
        seen = {n["type"] for n in raw if n.get("revealed") is True
                and n.get("type") in LAYERS[layer]["types"]}
    roamers = None
    if "resident" in LAYERS[layer]["types"]:
        roamers = roamer_status(raw, data.get("memoryNodeCount"), bool(template or whole))
    no_roamers = roamers == "none"
    pins = {key:t for key,t in (data.get("pins") or {}).items()
            if t not in seen and not (no_roamers and t=="resident")}
    result=solve(layer,fog,known,d if whole else {},exact,pins,no_roamers=no_roamers)
    if roamers is not None:
        result["roamerStatus"] = roamers
    # Player observation about the two branches of I/1.3. Preserve the user's
    # display filter and the solver's domains. Neither a quota nor a reveal.
    if (template and template == ("1.3", start) and whole and result["feasible"]):
        x0 = nodes[start]["gridXY"][0]
        def side(key):
            x = nodes[key]["gridXY"][0]
            return (x > x0) - (x < x0)
        shops = {side(k) for k,n in nodes.items() if k not in excluded and n.get("revealed") is True
                 and n.get("confirmed") is True and n.get("type") == "shop_green"}
        for key,row in result["rows"].items():
            branch = side(key)
            if branch and shops == {-branch} and "shop_green" in row["candidates"]:
                here, there = ("右", "左") if branch > 0 else ("左", "右")
                row["merchantHint"] = f"1.3 实战经验 · {there}侧已见诡意行商，{here}侧仍可能有一家。"
    for row in result["rows"].values():
        row["hiddenRepeats"] = any(t in seen for t in row.get("candidates", []))
        for field in ("pool","byDistance","candidates"):
            row[field] = [t for t in row.get(field, []) if t not in seen]
        row["base"] = len(row["pool"])
        row["onlySeen"] = result["feasible"] and not row["candidates"]
    if result["feasible"] and result.get("quotaOverflow"):
        result["quotaNote"] = f"本层样本上限已放宽 {result['quotaOverflow']} 格，候选仅供参考。"
    result.update(layer=layer,start=start,template=template[0] if template else None,
                  notices=notices,complete=exact,skipped=skipped,types=LAYERS[layer]["types"])
    return result
