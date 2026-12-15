"""Regression for PC snapshot counts and grid-based item movement."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import memory_sync
import movement_rules as moves
import server


def item(i, count):
    return dict(id=f"rogue_6_scrap_M_{i:02d}", name=f"item{i}", uses=count,
                autoRule=True, source="memory")


def node(key, x, y, typ="combat_normal", confirmed=True):
    return dict(id=key, gridXY=[x,y], source="memory", type=typ, confirmed=confirmed,
                revealed=True, existsConfirmed=True, knowledgeReason="confirmed" if confirmed else "recognition-uncertain",
                typeStatus="confirmed" if confirmed else "unknown", completionStatus="not-started")


def plan(items, nodes, ap=1, relics=None):
    state = dict(schemaVersion=2, nodes=nodes, edges=[], current="a", currentConfirmed=True,
                 movementItems=items, ap=ap, difficulty=16, layer=1, squadId="civilization",
                 goal=dict(requireExit=False), relicIds=relics or [])
    return server.handle_plan(dict(state=state))


def fog(key, x, y, family=None, **overrides):
    kind = {"combat": "unknown_fierce", "event": "unknown_sly"}.get(family, "unknown")
    hidden = node(key, x, y, kind, False)
    hidden.update(revealed=False, unknownKind=family, knowledgeReason="game-fog")
    hidden.update(overrides)
    return hidden


class MovementTest(unittest.TestCase):
    def test_fog_uses_the_same_geometry_as_revealed_cells(self):
        for i in (1, 2, 3, 4, 5, 6, 8, 11, 12, 14):
            with self.subTest(item=i):
                state = dict(schemaVersion=2, current="a", currentConfirmed=True, layer=5, ap=1,
                             comboReserve=False, movementItems=[item(i, 1)], edges=[])
                coords = [(0, 1), (1, 1), (0, 2), (0, 3), (0, 5), (4, 5)]
                def run(factory):
                    cells = [node("a", 0, 0)] + [factory(str(k), x, y) for k,(x,y) in enumerate(coords)]
                    return server.handle_plan(dict(state=dict(state, nodes=cells)))
                visible, hidden = run(node), run(fog)
                self.assertEqual(visible["flight"]["items"][0]["currentTargets"],
                                 hidden["flight"]["items"][0]["currentTargets"])
                self.assertEqual(hidden["primary"]["routeClass"], "exploration")
                self.assertEqual(hidden["primary"]["rewardBasis"], "estimated")
                self.assertEqual(hidden["primary"]["steps"][0]["item"], f"item{i}")
                self.assertEqual(hidden["flight"]["decision"], "use")
                self.assertEqual(hidden["flight"]["itemBest"]["nodes"], hidden["primary"]["nodes"])
                self.assertEqual(hidden["primary"]["refund"], 3 if i == 12 else 0)

    def test_fog_only_proves_family_for_restricted_items(self):
        cells = [node("a", 0, 0), fog("battle", 1, 1, "combat"), fog("far", 3, 0, "combat"),
                 fog("peace", 1, 0, "event"), fog("unknown", 0, 1),
                 fog("mixed", -1, 0, "combat", unknownKind="event")]
        items = [item(i, 1) for i in (9, 15, 10, 13)]
        result = server.handle_plan(dict(state=dict(schemaVersion=2, nodes=cells, current="a", edges=[],
            ap=1, currentConfirmed=True, layer=5, comboReserve=False, movementItems=items)))
        self.assertEqual([i["currentTargets"] for i in result["flight"]["items"]],
                         [["peace"], ["battle"], [], []])

    def test_only_real_fog_with_verified_existence_is_a_target(self):
        cells = [node("a", 0, 0), fog("fog", 1, 0), fog("bad", 0, 1, existsConfirmed=False),
                 fog("guess", 0, -1, knowledgeReason="recognition-uncertain"),
                 fog("template", 1, -1, knowledgeReason="template-inferred")]
        for i in (3, 11):
            state = dict(schemaVersion=2, nodes=cells, current="a", currentConfirmed=True, edges=[],
                         ap=1, layer=5, endingLanding="fog", movementItems=[item(i, 1)])
            result = server.handle_plan(dict(state=state))
            self.assertEqual(result["flight"]["items"][0]["currentTargets"], ["fog"])
            self.assertEqual(result["primary"]["nodes"], ["a", "fog"])
            self.assertIsNone(result["mobilityReserve"]["automatic"])
            state["movementItems"][0].update(hardReserve=1)
            self.assertIsNone(server.handle_plan(dict(state=state))["primary"])

    def test_live_counts(self):
        sample = json.loads(Path(__file__).with_name("memory_sample.json").read_bytes())
        sample["goods"]["value"]["items"] = [
            dict(key=k,id=item(i,n)["id"],value=1,useCnt=n,equipped=False)
            for i,k,n in [(10,"s_4",2),(6,"s_6",1),(2,"s_8",1)]]
        result = memory_sync.format_snapshot(sample)
        self.assertEqual([(g["name"],g["remainingUses"]) for g in result["goods"]],
                         [("坎诺特的触须",2),("试作外骨骼",1),("报废假肢",1)])
        self.assertEqual(result["map"]["nodes"][0]["gridXY"], [0,1])

    def test_invalid_count_never_uses_value(self):
        for n in (None, -1, True, 1.5, 100, "1"):
            self.assertIsNone(moves.describe(item(6,1)["id"], dict(useCnt=n,value=2))["remainingUses"])
        self.assertEqual(moves.describe(item(6,1)["id"], dict(useCnt=0,value=2))["remainingUses"], 0)

    def test_real_scopes(self):
        nodes = [node("a",0,0), node("b",1,1), node("c",0,3), node("d",0,4,"shop_yellow"),
                 node("e",0,5,"shop_green",False), node("f",0,6,"emergency_help")]
        res = plan([item(10,2),item(6,1),item(2,1)],nodes)
        shop,line,near=res["flight"]["items"]
        self.assertEqual(shop["currentTargets"],["d"])
        self.assertEqual(line["currentTargets"],["c"])
        self.assertEqual(near["currentTargets"],["b"])
        self.assertIn("d",line["reach"]["targets"]["c"])
        self.assertNotIn("d",line["reach"]["targets"]["a"])
        self.assertEqual([g["apCost"] for g in (shop,line,near)], [1,1,1])

    def test_no_pixel_fallback(self):
        a=node("a",0,0)
        del a["gridXY"]
        b=node("b",1,0)
        res=plan([item(6,1)],[a,b])
        self.assertFalse(res["flight"]["items"][0]["currentTargets"])
        self.assertFalse(res.get("primary"))

    def test_free_last(self):
        nodes=[node("a",0,0),node("b",1,0,"combat_elite")]
        result=plan([item(2,1)],nodes,relics=["satiate"])
        step=result["primary"]["steps"][0]
        self.assertEqual(step["cost"],0)
        self.assertEqual(step["usesAfter"],0)
        self.assertEqual(plan([item(6,2)],nodes,relics=["satiate"])["primary"]["steps"][0]["cost"],1)

    def test_exit_settlement(self):
        result=plan([item(13,1)],[node("a",0,0),node("b",1,1,"dangerous_end")])
        step=result["primary"]["steps"][0]
        self.assertEqual(step["kind"],"exit")
        self.assertTrue(result["primary"]["exited"])
        self.assertEqual(step["usesAfter"],0)
        self.assertEqual(result["primary"]["events"][0]["processedGood"],0)

    def test_remote(self):
        result=plan([item(12,1)],[node("a",0,0),node("b",1,0,"combat_elite")])
        step=result["primary"]["steps"][0]
        self.assertEqual((step["cost"],step["apAfter"]),(0,4))

    def test_unavailable_items(self):
        result=plan([item(2,0),item(7,1),item(16,1),item(99,1)],[node("a",0,0),node("b",1,0)])
        self.assertFalse(result.get("primary"))
        self.assertTrue(all(not i["currentTargets"] for i in result["flight"]["items"]))

    def test_shape(self):
        self.assertTrue(moves.within("diamond", (0,0), (1,1)))
        self.assertFalse(moves.within("diamond", (0,0), (2,1)))
        self.assertFalse(moves.within("line3", (0,0), (1,1)))
        self.assertFalse(moves.within("near", (0,0), (0,0)))


if __name__ == "__main__":
    unittest.main()
