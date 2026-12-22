"""Layer-five itinerary across the pact, with inventory checkpoints."""
from copy import copy
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from itertools import count

import item_effects
import movement_rules as movement
import rules


@dataclass(frozen=True)
class Route:
    engine: object
    state: object
    steps: tuple = ()
    score: float = 0.0
    branch: str = ""


def _on_pact(p, state, entry, cache):
    """Reprice remaining physical items once, after the actual incoming move."""
    if state.uses in cache:
        engine, uses = cache[state.uses]
        return engine, replace(state, uses=uses)
    engine = copy(p)
    engine.landing, engine.auto_landing = entry, "entry"
    relics = [*p.state["relicIds"], "sun_pact"]
    engine.state = dict(p.state, relicIds=relics)
    engine.configured_items = {}
    uses = []
    for name, remaining in state.uses:
        old = p.configured_items[name]
        # Incoming moves consume the smallest balances first. Last-use
        # boundaries reconstruct the surviving slots, including a partial one.
        balances, top = [], remaining
        for boundary in sorted(old["lastUses"], reverse=True):
            if boundary <= top:
                balances.append(top - boundary + 1)
                top = boundary - 1
        count, last, broken = item_effects.charges(
            {"charges": balances}, remaining, relics, old["rule"] or movement.RULES.get(old["id"]))
        engine.configured_items[name] = dict(old, uses=count, lastUses=last, broken=broken)
        uses.append((name, count))
    cache[state.uses] = engine, tuple(uses)
    return engine, replace(state, uses=tuple(uses))


def _options(p, st, eye, after, *, target=None):
    # Consider the source as a last-flight waypoint only while searching
    # complete paths to the entry. Normal item geometry and costs still apply.
    moves = p._moves(st, via=eye if after and eye not in st.completed else None, only=target)
    if target is None:
        # Keep the beam independent of the order in which the inventory was read.
        walking = {(a["to"], a["cost"]) for a in moves if a["kind"] == "move"}
        moves.sort(key=lambda a: (a.get("to", a.get("node")), a["kind"], a.get("item", "")))
    for a in moves:
        if a["kind"] == "reenter" and a["node"] in p.tunnels:
            yield dict(a, to=a["node"])
            continue
        if a["kind"] not in ("move", "item"):
            continue
        dest = a["to"]
        if (not p.exists_confirmed[dest] or p.premise_node[dest] or p.is_exit[dest]
                or (not p.confirmed[dest] and not p.exploration_node[dest])):
            continue
        # During path discovery a same-AP walk dominates a plain item unless
        # spending a charge can unlock a future free move. Allocation considers
        # every legal way to reach the fixed destination.
        if (target is None and "satiate" not in p.state["relicIds"]
                and a.get("item") and (dest, a["cost"]) in walking and not a.get("concepts")
                and p.configured_items[a["item"]]["id"] not in ("rogue_6_scrap_M_10", "rogue_6_scrap_M_12")):
            continue
        yield a


def _neighbors(p, nid):
    return {e["to"] for e in p.graph["adj"].get(nid, ()) if rules.is_edge_usable(e)}


def _output(route, start, entry, fourth, eye):
    p = route.engine
    ids = [start]
    steps = []
    after = not fourth
    for s in route.steps:
        dest = s["node"]
        typ = p.nodes[dest]["type"]
        role = ("entry" if dest == entry else "fourth" if dest == fourth else
                "ideal" if dest == eye else "yellow" if typ == "shop_yellow" and s.get("firstClear")
                else "branch" if dest == route.branch else None)
        steps.append(dict(nodeId=dest, name=p.types.get(typ, {}).get("name") or "未知节点",
                          item=s.get("item"), itemId=s.get("itemId"), cost=s["cost"],
                          movementWeight=s.get("keepCost", 0), keepCost=s.get("keepCost", 0),
                          keepReason=s.get("keepReason"), apBefore=s["apBefore"], apAfter=s["apAfter"],
                          apRefund=s.get("apRefund", 0), fog=p.exploration_node[dest],
                          stage="after" if after else "before", role=role,
                          conceptBonus=s.get("conceptBonus", 0), **{"from": ids[-1]},
                          **{k:s[k] for k in ("teleportTo","greenBudget") if k in s}))
        ids.append(s.get("teleportTo", dest))
        after |= dest == fourth
    return dict(nodes=ids, steps=steps, apLeft=route.state.ap,
                movementWeight=round(sum(s["movementWeight"] for s in steps), 2))


def _advance(route, action, fourth, entry, cache):
    """Use identical timing for discovery and allocation, especially the pact."""
    eng, st = route.engine, route.state
    dest = action["to"]
    nxt, _, effect = eng._apply(st, action)
    if nxt.ap <= 0 and dest != entry:
        return None
    if dest == fourth and eng.auto_landing == "fourth":
        eng, nxt = _on_pact(eng, nxt, entry, cache)
    step = dict(effect, origin=st.current, apBefore=st.ap, apAfter=nxt.ap)
    return eng, nxt, step


def _allocate(planner, root, witness, fourth, entry, eye, cache, allowed):
    """Solve the fixed path as a shortest path over (step, pact layout, game state).

    The inventory, AP, spent concepts and market state must all agree before a
    cheaper prefix may replace another one. The lower bound only orders work.
    Actual eligibility and settlement always come from the planner.
    """
    bounds = movement.assignment_bounds(planner, witness.steps)
    ceiling = movement.assignment_key(witness.steps)
    queue, ranks, serial = [], {}, count()

    def enqueue(route):
        i = len(route.steps)
        weight, *ties = movement.assignment_key(route.steps)
        # The remaining cost cannot be below bounds[i]. All further tie
        # breakers use nonnegative counts or extend a fixed tuple prefix.
        rank = (round(weight + bounds[i], 6), *ties)
        key = (i, route.engine, route.state)
        if rank < ranks.get(key, ceiling):
            ranks[key] = rank
            heappush(queue, (rank, next(serial), route))

    enqueue(Route(planner, root))
    while queue:
        rank, _, route = heappop(queue)
        eng, st = route.engine, route.state
        i = len(route.steps)
        if ranks[i, eng, st] != rank:
            continue
        if i == len(witness.steps):
            return route
        target = witness.steps[i]
        after = eng.auto_landing == "entry"
        for action in _options(eng, st, eye, after, target=target["node"]):
            advanced = _advance(route, action, fourth, entry, cache)
            if advanced is None:
                continue
            engine, nxt, step = advanced
            if (step.get("teleportTo") != target.get("teleportTo")
                    or step["gain"] < target["gain"]
                    or step.get("conceptBonus", 0) < target.get("conceptBonus", 0)):
                continue
            steps = route.steps + (step,)
            if step["node"] != entry or allowed(steps):
                enqueue(Route(engine, nxt, steps, witness.score, witness.branch))
    # No cheaper assignment. The original witness passed the hard constraints.
    return witness


def project(planner, root, allowed):
    """Rank complete paths. Only verified actions before the next checkpoint may be promoted."""
    marks = planner.state.get("endingMarks") or {}
    if not planner.auto_landing or root.ap <= 0:
        return None, ()
    p = copy(planner)
    entry = marks.get("entry")
    fourth = p.landing if p.auto_landing == "fourth" else None
    if (not isinstance(entry, str) or entry not in p.nodes or entry in root.completed
            or (not fourth and not marks.get("pact"))
            or [i for i,n in p.nodes.items() if n.get("ending2Entry")] != [entry]
            or p.nodes[entry]["type"] != "destiny_point" or not p.confirmed[entry]
            or p.completion_status[entry] != "not-started"
            or p.unknown_node[entry] or p.premise_node[entry] or not p.exists_confirmed[entry]):
        return None, ()
    candidates = [i for i,n in p.nodes.items() if p.is_ideal[i] and not p.ideal_unconfirmed[i]
                  and n.get("idealSource") and not n.get("manualIdeal")
                  and n.get("source") == "memory" and p.exists_confirmed[i]
                  and i not in root.completed and p.completion_status[i] == "not-started"
                  and n["type"] in ("combat_normal", "combat_elite", "unknown_fierce", "ideal_source")
                  and not p.premise_node[i] and (p.confirmed[i] or p.exploration_node[i])]
    eye = candidates[0] if len(candidates) == 1 and p.ap_refund > 0 else None
    if not eye and not (fourth and any(n["type"] == "shop_yellow" for n in p.nodes.values())):
        return None, ()
    shops = {i for i in _neighbors(p, fourth) if p.nodes[i]["type"] in movement.SHOP
             and p.confirmed[i]} if fourth else set()
    choices = {i: _neighbors(p, i) - {fourth} for i in shops}
    side_groups = {side: group for group in choices.values() for side in group}
    weights = p.ctx.valuations.get("itinerary", {})
    cache, finished = {}, []
    beam = [Route(p, root)]
    # Distinct inventories and side choices remain separate. The search never
    # assumes a purchase, a fog reveal or an AP reward from an unknown event.
    for depth in range(min(18, root.ap + 8)):
        pool = {}
        for route in beam:
            eng, st = route.engine, route.state
            after = eng.auto_landing == "entry"
            for a in _options(eng, st, eye, after):
                dest = a["to"]
                fresh = dest not in st.completed and a["kind"] != "reenter"
                landing = eng.tunnels.get(dest, dest)
                typ = p.nodes[dest]["type"]
                if (dest == entry and not after) or (dest == eye and not after):
                    continue
                if route.steps and landing == route.steps[-1]["origin"]:
                    continue
                if fresh and dest in side_groups and side_groups[dest].intersection(st.completed):
                    continue
                # One side encounter per island shop. Return diagonally to
                # the prerequisite only if an actual movement item permits it.
                wing = (landing == dest and not after and st.current in shops and dest in choices[st.current]
                        and fresh and typ not in movement.SHOP)
                if (wing and route.branch) or (st.current == route.branch and dest != fourth):
                    continue
                if not fresh and a["kind"] == "item" and dest not in eng.tunnels:
                    continue
                advanced = _advance(route, a, fourth, entry, cache)
                if advanced is None:
                    continue
                engine, nxt, step = advanced
                extra = weights.get(typ, 0) if fresh else 0
                if typ == "shop_green" and "greenBudget" in step:
                    extra *= step["greenBudget"]["percent"] / 100
                if wing:
                    extra += weights.get("sideVisit", 0)
                if fresh and typ == "shop_yellow":
                    extra += max(0, 3 - depth)
                child = Route(engine, nxt, route.steps + (step,), route.score + step["gain"] + extra,
                              dest if wing else route.branch)
                if dest == entry:
                    finished.append(child)
                    continue
                key = (engine, nxt, child.branch)
                if key not in pool or child.score > pool[key].score:
                    pool[key] = child
        if not pool:
            break
        def priority(r):
            return (r.score + 3*r.state.ap, -len(r.steps))
        # Keep both stages represented even if a richer prefix dominates.
        groups = {}
        for r in pool.values():
            groups.setdefault((r.engine.auto_landing, r.branch, r.state.current in shops), []).append(r)
        beam = [r for group in groups.values() for r in sorted(group, key=priority, reverse=True)[:24]][:192]
    # Compare only the node itinerary and the rewards the route can deliver.
    # A witness proves feasibility but does not dictate which items to spend.
    def order(r):
        return (-round(r.score, 6), len(r.steps), tuple(s["node"] for s in r.steps))
    ranked = sorted(finished, key=order)
    best = next((r for r in ranked if allowed(r.steps)), None)
    if not best:
        return None, ()
    best = _allocate(p, root, best, fourth, entry, eye, cache, allowed)
    trip = _output(best, root.current, entry, fourth, eye)
    if not any(s["role"] in ("ideal", "yellow", "branch") for s in trip["steps"]):
        return None, ()
    trip.update(alternative=None, notes=[])
    if best.branch:
        signature = [i for i in trip["nodes"] if i != best.branch]
        for alt in ranked:
            if not alt.branch or alt.branch == best.branch:
                continue
            other = _output(alt, root.current, entry, fourth, eye)
            if [i for i in other["nodes"] if i != alt.branch] == signature and allowed(alt.steps):
                alt = _allocate(p, root, alt, fourth, entry, eye, cache, allowed)
                trip["alternative"] = _output(alt, root.current, entry, fourth, eye)
                break
    if fourth:
        trip["notes"].append("拿到祭日之契后重新读取。后半段按每件移动后损毁推算。")
    prefix = []
    for step, view in zip(best.steps, trip["steps"]):
        prefix.append(step)
        if view["role"] in ("yellow", "fourth", "entry") or view["nodeId"] in shops:
            break
    trip["checkpoint"] = prefix[-1]["node"]
    return trip, tuple(prefix)
