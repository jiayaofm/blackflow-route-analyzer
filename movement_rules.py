"""Local movement effects. See docs/加工品剩余次数-20261212.md for evidence."""
from typing import NamedTuple


class Rule(NamedTuple):
    label: str
    cost: int
    scope: str
    note: str = ""


# This table contains no inventory or initial charges. Read each inventory instance independently.
RULES = {f"rogue_6_scrap_M_{i:02d}": rule for i, rule in enumerate((
    Rule("同行或同列 2 格内", 1, "line2"),
    Rule("相邻 8 格", 1, "near"),
    Rule("相邻 8 格", 1, "near"),
    Rule("周围 12 格", 0, "diamond"),
    Rule("周围 12 格", 1, "diamond"),
    Rule("同行或同列 3 格内", 1, "line3"),
    Rule("随机非作战节点", 0, "random", "随机落点，仅显示库存"),
    Rule("全图", 0, "any"),
    Rule("非作战节点", 1, "peace", "移动后希望 +2，未折算评分"),
    Rule("已确认的行商", 1, "shop", "仅限诡意行商和秘境行商，移动后源石锭 +4，未折算评分"),
    Rule("全图", 1, "any"),
    Rule("相邻 8 格", 0, "remote", "到达后返还 3 AP"),
    Rule("已确认的出口", 1, "exit"),
    Rule("同行或同列", 1, "axis"),
    Rule("周围 12 格内作战点", 1, "battle"),
    Rule("不期而遇转行商", 1, "convert", "节点转换尚未建模，仅显示库存"),
), 1)}

NO_ROUTE = {"random", "convert"}
BIG_FLIGHT = "rogue_6_scrap_M_11"

# Inventory roles do not change the movement scopes or AP costs above.
# The air cushion can fill either support role, but each charge counts once.
CARRY_ROLE = {f"rogue_6_scrap_M_{i:02d}": role
              for role, ids in (("big", (8, 9, 11, 14)), ("line", (1, 6)),
                                ("near", (2, 3, 12)), ("flex", (5,)))
              for i in ids}
BIG_FLIGHTS = frozenset(k for k, role in CARRY_ROLE.items() if role == "big")


class Carry(NamedTuple):
    big: int = 0
    line: int = 0
    near: int = 0
    flex: int = 0

    @property
    def support(self):
        return self.line + self.near + self.flex

    @property
    def covered(self):
        return (self.support >= 3 and self.line + self.flex >= 1
                and self.near + self.flex >= 1)

    def allows(self, role):
        """Before layer 5, apply the floor to each transition, including exits."""
        if not role or self.big == 0:
            return True
        if role == "big":
            return self.big > 2 or (self.big == 2 and self.covered)
        if self.big > 1:
            return True
        # When already short, never deepen a deficit or consume the last
        # remaining capability. Excess uses of one kind are still spendable.
        if self.support <= 3:
            return False
        if role == "line":
            return self.line + self.flex > 1
        if role == "near":
            return self.near + self.flex > 1
        return self.line + self.flex > 1 and self.near + self.flex > 1

    def summary(self):
        return dict(**self._asdict(), support=self.support, covered=self.covered,
                    ready=self.big >= 2 or (self.big == 1 and self.covered))


def carry_counts(items, uses):
    counts = dict.fromkeys(Carry._fields, 0)
    for name, remaining in uses:
        role = items[name]["carryRole"]
        if role:
            counts[role] += remaining
    return Carry(**counts)


def flight_premium(layer, uses, remaining):
    """Soft option value for automatic big flights. Does not change AP or legality.

    Use the existing 0.75 movement unit. Keep later floors flexible while there
    is still a long run ahead. Count repeats in this route, not previous floors.
    """
    if layer > 3:
        return 0.0
    return 0.75 * (int(layer <= 2) + int(uses > remaining) + int(remaining == 1))


SHOP = {"shop_green", "shop_yellow"}
EXIT = {"dangerous_end", "dangerous_path", "boss_exit"}
BATTLE = {"combat_normal", "combat_elite", "resident", "boss_exit"}
PEACE = SHOP | {"safe_corner", "random_event", "wish_granted", "emergency_help", "feather_view",
                "forest_empty", "lose_and_gain", "expedition", "lost_wonderland", "destiny_point",
                "narrow_meet", "winding_path", "dangerous_end", "dangerous_path"}


def describe(ident, row):
    rule = RULES.get(ident)
    count = row.get("useCnt")
    # PC 2026-12-12: useCnt matched 2/1/1 in the player's item box. value did not.
    valid = type(count) is int and 0 <= count <= 99
    return dict(remainingUses=count if valid else None, usesSource="useCnt" if valid else None,
                rule=None if not rule else dict(label=rule.label, apCost=rule.cost,
                                                enabled=rule.scope not in NO_ROUTE, note=rule.note))


def grid_pos(node):
    xy = node.get("gridXY")
    if (node.get("source") == "memory" and isinstance(xy, list) and len(xy) == 2
            and all(type(v) is int and abs(v) <= 1024 for v in xy)):
        return tuple(xy)
    return None


def within(scope, a, b):
    dx, dy = abs(a[0]-b[0]), abs(a[1]-b[1])
    if dx + dy == 0:
        return False
    if scope in {"near", "remote"}:
        return max(dx, dy) == 1
    if scope in {"diamond", "battle"}:
        return dx + dy <= 2
    if scope in {"axis", "line2", "line3"}:
        return min(dx, dy) == 0 and (scope == "axis" or max(dx, dy) <= int(scope[-1]))
    return False


def game_fog(node):
    """A real but visually obscured cell, distinct from an uncertain detection."""
    return (node.get("knowledgeReason") == "game-fog" and node.get("existsConfirmed") is True
            and node.get("typeStatus") != "confirmed")


def fog_matches(node, scope):
    """Only the broad family is known. Do not infer a shop or an exit."""
    if scope in NO_ROUTE or scope in ("shop", "exit"):
        return False
    if scope not in ("battle", "peace"):
        return True
    family = {"unknown_fierce": "combat", "unknown_sly": "event"}.get(node.get("type"))
    kind = node.get("unknownKind")
    if family and kind and family != kind:
        return False
    return (family or kind) == ("combat" if scope == "battle" else "event")


def reach(rule, nodes):
    """Check geometry independently of visibility and require only the type evidence the item needs."""
    scope = rule.scope
    if scope in NO_ROUTE:
        return None
    if scope == "any":
        return {"kind": "any"}
    types = {"shop": SHOP, "exit": EXIT, "peace": PEACE, "battle": BATTLE}.get(scope)
    eligible = []
    for k, n in nodes.items():
        if game_fog(n):
            if fog_matches(n, scope):
                eligible.append(k)
        elif (n.get("revealed") and not str(n.get("type")).startswith("unknown")
              and n.get("existsConfirmed") is not False
              and (not types or (n.get("confirmed") and n.get("type") in types))):
            eligible.append(k)
    if types and scope != "battle":
        return {"kind": "list", "ids": sorted(eligible)}
    if len(nodes) > 512:
        return None
    coords = {k: grid_pos(n) for k, n in nodes.items() if grid_pos(n) is not None}
    if not coords or len(coords) != len(set(coords.values())):
        return None
    return {"kind": "byFrom", "targets": {
        k: [dest for dest in eligible if dest in coords and within(scope, pos, coords[dest])]
        for k, pos in coords.items()
    }}
