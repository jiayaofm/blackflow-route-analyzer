"""rogue_6 visible map adapter. Only the client display state is interpreted here."""
import json
from pathlib import Path
import re

# Numeric constants decoded from RoguelikeEventType on the pinned client.
# Names checked against rogue_6.nodeTypeData, not shared with other themes.
EVENTS = {
    0x0000001: "combat_normal",
    0x0000002: "combat_elite",
    0x0000004: "boss_exit",
    0x0000010: "safe_corner",
    0x0000020: "random_event",
    0x0000200: "wish_granted",
    0x0000400: "lose_and_gain",
    0x0000800: "expedition",
    0x0001000: "shop_green",      # BATTLE_SHOP
    0x0002000: "lost_wonderland",
    0x0008000: "destiny_point",
    0x0010000: "destiny_point",
    0x0040000: "narrow_meet",
    0x0200000: "shop_yellow",     # SCRAP_SHOP
    0x0400000: "winding_path",    # DOOR
    0x0800000: "dangerous_end",   # FINAL
    0x1000000: "dangerous_path",  # EVACUATE
    0x2000000: "emergency_help",
    0x4000000: "feather_view",
    0x8000000: "resident",
    0x10000000: "forest_empty",
}
FOG = {1: ("unknown_sly", "event"), 2: ("unknown_fierce", "combat")}
ZONES = {
    "zone_1": "玻利瓦尔肤层", "zone_2": "甜美的伤口", "zone_3": "血色空脉",
    "zone_4": "受害者腐殖", "zone_4_1": "受害者腐殖", "zone_5": "卡德霍之颅",
    "zone_6": "源流交汇处", "zone_7": "盲目者所见",
}


# Only these two NODE_BUOY items have isVisible=true in rogue_6.
# The node type "resident" denotes the base, not the moving occupant.
MARKER_IDS = {"roamer": "rogue_6_bubble_01", "fruit": "rogue_6_bubble_07"}
ENDING2_ID = "rogue_6_bubble_02"  # 线人与线索. Only check on a revealed encounter.
PUZZLE_ID = "rogue_6_bubble_03"  # 谜题与谜底. Visible marker on layer V.
STORY = 0x8000
STORY_HIDDEN = 0x10000
WEATHER = json.loads((Path(__file__).parent / "data/ideal_weather.json").read_bytes())


def ideal_overlay(weather, nodes):
    """Join only the current visible grid. A missing area is never a radius."""
    if not isinstance(weather, dict) or weather.get("present") is not True:
        return None
    shown = {n["id"]:n for n in nodes}
    eye = "m" + str(weather.get("eye") or "")
    source = shown.get(eye)
    if not source or source["completed"] or source["type"] not in (
            "combat_elite", "combat_normal", "unknown_fierce"):
        return None
    area = weather.get("area")
    # The current build reports positive membership flags, not screen radii.
    valid = (isinstance(area,dict) and area and
             all("m"+str(k) in shown and type(v) is int and v in (0,1) for k,v in area.items()))
    affected = {"m"+str(k) for k,v in area.items() if v == 1} if valid else set()
    name, effect = WEATHER["mainWeatherData"].get(weather.get("main"), ("实托邦",""))
    policy, policy_effect = WEATHER["subWeatherData"].get(weather.get("sub"), ("",""))
    for n in nodes:
        n["idealSource"] = n["id"] == eye
        n["idealDomain"] = n["id"] in affected
    return dict(present=True, sourceNode=eye, source={"x":source["x"],"y":source["y"]},
                affected=sorted(affected), areaKnown=bool(affected), boundary=[], rangeCells=None,
                fromMemory=True, name=name, effect=effect, policy=policy, policyEffect=policy_effect)


def marker_read(row):
    if row.get("shown") is not True:
        return None
    attached = row.get("attach")
    result = {}
    if (isinstance(attached, list) and len(attached) <= 32
            and all(isinstance(s, str) and s for s in attached)):
        result["fruit"] = MARKER_IDS["fruit"] in attached
        if MARKER_IDS["roamer"] in attached:
            result["roamer"] = True
        elif "roamer" not in row:  # legacy attachment-only sample
            result["roamer"] = False
    # Grid occupancy is independent of the attachment list. A failed read
    # must not become a negative or erase a known value for the other marker.
    if type(row.get("roamer")) is bool:
        result.setdefault("roamer", row["roamer"])
    return result or None


def display(row):
    shown = row.get("shown") is True
    # Legacy snapshots already removed hidden types but did not retain visibility.
    visibility = row.get("visibility", 0 if row.get("type") is not None else None)
    if not shown or visibility != 0 or type(visibility) is not int:
        fog = FOG.get(visibility) if shown and type(visibility) is int else None
        kind, family = fog or ("unknown", None)
        return dict(type=kind, unknownKind=family, revealed=False, unlabeledDot=False,
                    knowledgeReason="game-fog" if fog or not shown or visibility is None
                    else "recognition-uncertain", label=None)
    event = row.get("type")
    sub = row.get("sub")
    valid = type(event) is int and type(sub) is int and sub == 0
    kind = EVENTS.get(event, "unknown") if valid else "unknown"
    return dict(type=kind, unknownKind=None, revealed=kind != "unknown",
                unlabeledDot=kind == "forest_empty", knowledgeReason="recognition-uncertain",
                label="类型待核" if kind == "unknown" else None)


def _right_island(nodes, edges):
    """Only an intact, detached eastern region qualifies as 熄日余径."""
    if not edges or not all(e["unitCandidate"] for e in edges):
        return set()
    x = {n["id"]: n["gridXY"][0] for n in nodes}
    adj = {k: set() for k in x}
    for e in edges:
        a, b = e["from"], e["to"]
        adj[a].add(b)
        adj[b].add(a)
    def component(start):
        seen, pending = {start}, [start]
        while pending:
            todo = adj[pending.pop()] - seen
            seen.update(todo)
            pending.extend(todo)
        return seen
    right = component(max(x, key=x.get))
    left = set(x) - right
    if (len(right) < 6 or not left or min(x[i] for i in right) <= max(x[i] for i in left) + 1
            or component(next(iter(left))) != left):
        return set()
    return right


def _ending_marks(layer, rows, nodes, edges, relics, current):
    known = isinstance(relics, list) and all(
        isinstance(r, dict) and isinstance(r.get("id"), str)
        and type(r.get("count")) is int and type(r.get("used")) is bool for r in relics)
    active = {r["id"] for r in relics if r["count"] > 0 and not r["used"]} if known else set()
    marks = {k: f"rogue_6_relic_final_{i}" in active if known else None
             for k, i in (("alpha", 1), ("beta", 2), ("prayer", 7), ("pact", 8))}
    needs_fourth = marks["prayer"] and not marks["pact"]
    island = _right_island(nodes, edges) if layer in (3, 4, 5) and needs_fourth else set()
    stars, stories = [], []
    for r, n in zip(rows, nodes):
        if not n["typeVerified"] or n["type"] != "destiny_point":
            continue
        attached = r.get("attach")
        if (layer == 5 and isinstance(attached, list) and len(attached) <= 32
                and all(isinstance(s, str) and s for s in attached) and PUZZLE_ID in attached):
            stars.append(n["id"])
        if n["id"] in island and r["type"] == STORY:
            stories.append(n["id"])
    # Sand tables explain the star but never identify its location by themselves.
    entry = stars[0] if len(stars) == 1 and stars[0] not in island else None
    fourth = stories[0] if len(stories) == 1 and stories[0] not in stars else None
    goal = fourth if needs_fourth else entry
    target = None
    for n in nodes:
        n["ending2Entry"] = n["id"] == entry
        n["ending4Prelude"] = n["id"] == fourth
        if (layer == 5 and n["id"] == goal and goal != current
                and n["completionStatus"] == "not-started"):
            target = goal
    return dict(marks, layer=layer, entry=entry, fourth=fourth, target=target)


def map_candidate(raw, grade, relics=None):
    rows = raw["nodes"]
    if not rows or len(rows) > 512:
        raise ValueError("node-count")
    coords = {tuple(r["xy"]): "m" + str(r["key"]) for r in rows}
    if len(coords) != len(rows) or len(set(coords.values())) != len(rows):
        raise ValueError("duplicate-node")
    current = coords.get(tuple(raw["cursor"]))
    if not current:
        raise ValueError("cursor-missing")
    zone_id = raw["zoneId"]
    match = re.fullmatch(r"zone_([1-7])", zone_id)
    layer = int(match[1]) if match else 4 if zone_id == "zone_4_1" else None
    xs, ys = zip(*coords)
    mid_x, mid_y = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
    scale = min(820 / max(1, max(xs) - min(xs)), 480 / max(1, max(ys) - min(ys)))
    nodes, links = [], set()
    for row in rows:
        x, y = row["xy"]
        ident = coords[x, y]
        state = row["state"] if row["shown"] is True else None
        finished = state == 2
        visible = display(row)
        attached = row.get("attach")
        clue = (visible["type"] == "random_event" and visible["revealed"]
                and isinstance(attached,list) and ENDING2_ID in attached)
        # Old saved samples without a visibility field stay in manual review.
        verified = (visible['revealed'] and row.get('visibility') == 0
                    and type(row.get('visibility')) is int)
        nodes.append(dict(id=ident, gridXY=[x, y], typeVerified=verified, x=.5 + (x-mid_x)*scale/1000,
                          y=.5 - (y-mid_y)*scale/640,
                          markerRead=marker_read(row), ending2Clue=clue,
                          source="memory", existsConfirmed=True, confirmed=False, inferred=True,
                          completed=finished, completionStatus="current" if ident == current else
                          "completed" if finished else "not-started" if state == 0 else "unknown",
                          **visible))
        for pair in row["lines"]:
            to = coords.get(tuple(pair))
            if to and to != ident:
                links.add((ident, to))
    edges = []
    by_id = {v: k for k, v in coords.items()}
    for a, b in sorted({tuple(sorted(pair)) for pair in links}):
        two_way = (a, b) in links and (b, a) in links
        adjacent = sum(abs(u-v) for u,v in zip(by_id[a], by_id[b])) == 1
        edges.append({"unitCandidate": two_way and adjacent, "from": a, "to": b,
                      "observed": False, "source": "memory", "cellsKnown": False,
                      "cellsStatus": "needs-review", "structureStatus": "needs-review",
                      "twoWay": two_way})
    # The player's cursor can move. Identify the origin only from an intact,
    # uniquely matching template, never from the first click on "read".
    indexed = {n['id']: n for n in nodes}
    origin = None
    if layer in range(1, 6) and edges and all(e['unitCandidate'] for e in edges):
        from fog_inference import match as match_template
        fit = match_template(str(layer), indexed, [(e['from'],e['to'],1) for e in edges])
        if fit and indexed[fit[1]]['typeVerified'] and indexed[fit[1]]['type']=='forest_empty':
            origin = fit[1]
    cursor_row = next(r for r in rows if tuple(r['xy']) == tuple(raw['cursor']))
    current_verified = (cursor_row['shown'] is True and type(cursor_row.get('visibility')) is int
                        and cursor_row['visibility'] == 0 and type(raw.get('ap')) is int
                        and 0 <= raw['ap'] <= 30)
    return dict(memoryStart=origin, currentVerified=current_verified,
                endingMarks=_ending_marks(layer, rows, nodes, edges, relics, current),
                idealDomain=ideal_overlay(raw.get("weather"), nodes),
                zoneId=zone_id, zoneName=ZONES.get(zone_id), zone=raw["zone"], layer=layer,
                current=current, currentConfirmed=False, ap=raw["ap"], difficulty=grade,
                nodes=nodes, edges=edges)
