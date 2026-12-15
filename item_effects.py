"""Local item catalog and per-route inventory effects for rogue_6."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from typing import NamedTuple

import movement_rules as movement

CATALOG = json.loads((Path(__file__).parent / "web" / "items.json").read_bytes())["items"]
RELIC_IDS = {k: v["plannerId"] for k,v in CATALOG.items() if v.get("plannerId")}


class Concept(NamedTuple):
    key: str
    copies: int
    types: frozenset
    once: bool
    bonus: float
    note: str
    target: str


# Only movement-triggered random collectible drops. P08 requires a sale.
_DROPS = {
    "01": (movement.BATTLE, "作战", 1, True),
    "02": (movement.PEACE - {"forest_empty"}, "非作战事件", 1, True),
    "05": ({"wish_granted"}, "得偿所愿", 1, False),
    "06": ({"lose_and_gain"}, "失与得", 2, False),
}


def movement_concepts(owned, points):
    """One entry per physical slot. Passive useCnt is not a move balance."""
    slots, counts = set(), Counter()
    for row in owned:
        if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                or row.get("used") or row.get("count") == 0 or row.get("remainingUses") == 0):
            continue
        key = row.get("key")
        if isinstance(key, (str, int)) and key != "":
            if str(key) in slots:
                continue
            slots.add(str(key))
        counts[row["id"]] += 1
    result = []
    for code, (types, target, quantity, once) in _DROPS.items():
        ident = "rogue_6_scrap_P_" + code
        copies = counts[ident]
        if not copies:
            continue
        bonus = points * quantity * copies
        label = CATALOG[ident]["name"] + (f" ×{copies}" if copies > 1 else "")
        timing = "战后" if code == "01" else "抵达"
        note = f"{label} · {timing}每件 {quantity} 个随机藏品 · 估分 +{bonus:g}（已计入）"
        if once:
            note += " · 限一次"
        if copies > 1 and code != "01":
            note += " · 叠加待核"
        result.append(Concept(ident, copies, frozenset(types), once, bonus, note, target))
    return result


def charges(raw, uses, relics, rule):
    """Use smaller balances first. Store item boundaries in the existing group counter."""
    if not rule or not uses:
        return uses, set(), False
    counts = raw.get("charges")
    if not (isinstance(counts, list) and 0 < len(counts) <= 512
            and all(type(n) is int and 0 <= n <= 99 for n in counts) and sum(counts) == uses):
        counts = [uses]
    counts = sorted(n for n in counts if n)
    broken = "sun_pact" in relics
    remaining = total = len(counts) if broken else uses
    last = set()
    for n in counts:
        if not broken or n == 1:
            last.add(remaining if broken else remaining - n + 1)
        remaining -= 1 if broken else n
    return total, last, broken


def free(item, remaining, relics):
    return remaining in item["lastUses"] and "satiate" in relics and item["apCost"] > 0


def movement_notes(item, remaining, relics):
    notes = []
    if item["broken"]:
        notes.append("祭日之契 · 本件移动后损毁")
    # The wheel is described as triggering on exhaustion. Early destruction is uncertain.
    if "wheel_return" in relics and remaining in item["lastUses"]:
        notes.append("复得之轮 · 耗尽后获得随机加工品，未计入后续可用次数")
    if item["id"] == "rogue_6_scrap_M_09":
        notes.append("希望 +2")
    if item["id"] == "rogue_6_scrap_M_10":
        notes.append("源石锭 +4")
    return notes


def route_effects(steps, nodes, owned, relics, current):
    """Explain inventory triggers without assigning AP, scores or guaranteed random drops."""
    prices = defaultdict(list)
    parts = Counter()
    for row in owned:
        if not isinstance(row, dict):
            continue
        ident = row.get("id")
        if not isinstance(ident, str) or ident not in CATALOG:
            continue
        parts[ident] += 1
        value = row.get("value")
        if CATALOG[ident]["kind"] == "goods" and type(value) is int and 0 <= value <= 999:
            prices[ident].append(value)
    seen = {current}
    spent = set()
    for step in steps:
        notes = step["inventoryNotes"]
        if step["kind"] == "exit" and "reminiscence" in relics:
            notes.append("追忆 · 下一区域改为再次进入本区域，随后失效")
        if step["kind"] == "reenter":
            continue
        target = step["nodeId"]
        node = nodes.get(target) or {}
        known = node.get("confirmed") and node.get("revealed")
        typ = node.get("type") if known else None
        battle = typ in movement.BATTLE
        event = typ in movement.PEACE and typ != "forest_empty"
        fresh = target not in seen and node.get("completionStatus") == "not-started" and not node.get("completed")
        seen.add(target)
        def value(code, delta):
            key = "rogue_6_scrap_G_" + code
            if not parts[key]:
                return
            name = CATALOG[key]["name"]
            if len(prices[key]) != parts[key]:
                notes.append(f"{name} · 每件估价变化 {delta:+d}（当前值待核）")
                return
            before = sum(prices[key])
            prices[key] = [min(999, max(0, v + delta)) for v in prices[key]]
            after = sum(prices[key])
            notes.append(f"{name}估价 {before} → {after}（{after-before:+d}）")
        value("10", -2)
        if fresh and battle:
            value("02", 2)
            value("17", 6)
        if fresh and event:
            value("15", 2)
        if fresh and typ in movement.SHOP:
            value("18", 10)
        if step.get("mode") != "item":
            continue
        # The scored collectible concepts are attached once during search.
        for code, match in (("03", True), ("04", battle and fresh), ("07", typ == "feather_view"),
                            ("09", typ == "safe_corner")):
            key = "rogue_6_scrap_P_" + code
            if not match or not parts[key] or key in spent:
                continue
            info = CATALOG[key]
            # The same item ID can occur in several independent inventory slots.
            copies = parts[key]
            suffix = ""
            if copies > 1:
                suffix = f" ×{copies}（叠加待核）"
            notes.append(info["name"] + suffix + "（若可用）· " + info["effect"])
            if code in ("03", "07"):
                spent.add(key)
