"""Exercise paired tunnel actions and shop budgets through production planning."""
import copy
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from test_movement_rules import item, node
from test_economy_history import part
from test_itinerary import board
import server


def plan(nodes, edges, ap=1, **options):
    base = dict(schemaVersion=2, layer=3, difficulty=16, nodes=nodes, ap=ap,
                edges=[dict(**{"from":a}, to=b, cells=1, observed=True, cellsKnown=True,
                            structureStatus="confirmed", cellsStatus="confirmed") for a,b in edges],
                current=nodes[0]['id'], currentConfirmed=True, goal=dict(requireExit=False),
                huntPolicy=dict(mode="allow"), riskMode="aggressive", comboReserve=False)
    base.update(options)
    return server.handle_plan({"state":base, "topK":8})


def shop(cash, goods=(), kind="shop_green", **extra):
    resource = dict(originium=cash)
    resource.update(extra)
    return plan([node("a",0,0),node("b",1,0,kind)],[("a","b")],resource=resource,
                ownedParts=list(goods))["primary"]


class ShopBudget(unittest.TestCase):
    def test_all_boundary_values_and_yellow_unchanged(self):
        original = shop(45)["score"]
        yellow = shop(45, kind="shop_yellow")["score"]
        for coins, pct in [(0,20),(14,20),(15,50),(29,50),(30,80),(44,80),(45,100),(80,100)]:
            with self.subTest(cash=coins):
                r = shop(coins)
                self.assertEqual(r["economy"]["greenBudget"]["percent"],pct)
                self.assertEqual(r["steps"][0]["greenBudget"],r["economy"]["greenBudget"])
                self.assertAlmostEqual(r["score"], original*pct/100, delta=.01)
                y = shop(coins,kind="shop_yellow")
                self.assertEqual(y["score"],yellow)
                self.assertNotIn("greenBudget",y["economy"])

    def test_only_sellable_goods_and_no_duplicate_manual_total(self):
        r=shop(1,[part("G_09",14),part("P_08",70),part("M_01",30)],saleValue=120)
        b=r["economy"]["greenBudget"]
        self.assertEqual((b["funds"],b["percent"],b["manual"]),(15,50,False))
        for extra in (dict(inventoryKnown=False),dict()):
            b=shop(1,[part("G_09",14),part("G_03")],saleValue=29,**extra)["economy"]["greenBudget"]
            self.assertEqual((b["funds"],b["percent"],b["manual"]),(30,80,True))

    def test_missing_is_not_zero(self):
        for r in [shop(None),shop(-1),shop(True),shop(0,originiumKnown=False),
                  shop(1,inventoryKnown=False),shop(1,[part("G_03")])]:
            b=r["economy"]["greenBudget"]
            self.assertIsNone(b["funds"])
            self.assertEqual(b["percent"],100)

    def test_pricing_updates_at_arrival_not_from_what_if(self):
        for code,price,cash,expected in [("02",12,1,15),("10",18,0,14),("15",13,0,15),("09",10,1,11)]:
            nodes=[node("s",0,0),node("b",1,0),node("g",2,0,"shop_green")]
            r=plan(nodes,[("s","b"),("b","g")],2,resource=dict(originium=cash),
                   economy=dict(picked=40), ownedParts=[part("G_"+code,price)])["primary"]
            b=r["economy"]["greenBudget"]
            self.assertEqual(b["funds"],expected)
            self.assertEqual(r["steps"][-1]["greenBudget"],b)

    def test_bonus_and_tie_break_are_separate(self):
        nodes=[node("s",0,0),node("g",5,0,"shop_green")]
        r=plan(nodes,[],resource=dict(originium=1), movementItems=[item(10,1)],
               ownedParts=[part("G_18",0)])["primary"]
        b=r["economy"]["greenBudget"]
        self.assertEqual((b["funds"],b["percent"],b["bonus"]),(15,50,4))
        self.assertAlmostEqual(r["steps"][0]["value"],shop(45)["score"]*.5,delta=.01)

    def test_budget_changes_real_route_ranking(self):
        nodes=[node("s",0,0),node("b",0,1),node("g",1,0,"shop_green")]
        def first(balance):
            return plan(nodes,[("s","b"),("s","g")],resource=dict(originium=balance))["next"][0]["nodeId"]
        self.assertEqual((first(0),first(45)),("b","g"))


class TunnelPlanning(unittest.TestCase):
    def setUp(self):
        self.cells=[node("s",0,0),node("in",1,0,"winding_path"),node("out",4,0,"winding_path"),
                    node("x",5,0,"boss_exit")]
        for cell in self.cells[1:3]:
            cell.update(repeatable=False,completionStatus="unknown")

    def test_reusable_with_unknown_completion_and_no_repeated_gain(self):
        before=copy.deepcopy(self.cells)
        r=plan(self.cells,[("s","in"),("out","x")],2,goal=dict(requireExit=True))
        self.assertEqual(r["meta"]["exit"]["path"],["s","in","out","x"])
        self.assertEqual(r["meta"]["exit"]["distance"],2)
        self.assertEqual(r["primary"]["nodes"],["s","out","x"])
        self.assertEqual(r["primary"]["routeClass"],"legal")
        self.assertEqual(r["primary"]["movementCost"],2)
        self.assertEqual(r["next"][0]["teleportTo"],"out")
        a,b=r["primary"]["steps"]
        self.assertEqual((a["nodeId"],a["teleportTo"],a["value"],a["apAfter"]),("in","out",0,1))
        self.assertEqual(b["kind"],"exit")
        self.assertEqual(before,self.cells)

    def test_item_reach_uses_entrance_then_landing_and_does_not_double_spend(self):
        r=plan(self.cells,[("out","x")],2,goal=dict(requireExit=True),movementItems=[item(1,1)])
        p=r["primary"]
        a=p["steps"][0]
        self.assertEqual(p["nodes"],["s","out","x"])
        self.assertEqual((a["nodeId"],a["teleportTo"],a["usesAfter"],a["cost"]),("in","out",0,1))
        self.assertEqual(r["flight"]["itemBest"]["steps"][0]["teleportTo"],"out")

    def test_unpaired_tunnel_cannot_fake_an_exit_route(self):
        for cells in [self.cells[:2]+self.cells[-1:],self.cells+[node("extra",8,0,"winding_path")]]:
            r=plan(cells,[("s","in"),("in","x")],2,goal=dict(requireExit=True), movementItems=[item(1,1)])
            self.assertFalse(r["meta"]["tunnels"])
            self.assertIsNone(r["primary"])
            self.assertTrue(any("密道" in a for a in r["warnings"]))

    def test_fifth_floor_itinerary_can_walk_through_a_pair(self):
        m=board()
        src=next(n for n in m["nodes"] if n["id"]=="start")
        dest=next(n for n in m["nodes"] if n["id"]=="market")
        m.update(nodes=[src,node("a",8,0,"winding_path"), node("b",15,0,"winding_path"),dest,
                        *[n for n in m["nodes"] if n["id"] in ("prelude","gate")]],
                 movementItems=[],ap=5,edges=[])
        for left,right in [("start","a"),("b","market"),("market","prelude"),("prelude","gate")]:
            m["edges"].append({"from":left,"to":right,"observed":True,"cells":1,"cellsKnown":True,
                               "cellsStatus":"confirmed","structureStatus":"confirmed"})
        r=server.handle_plan({"state":m})
        self.assertEqual(r["itinerary"]["nodes"],["start","b","market","prelude","gate"])
        self.assertEqual(r["itinerary"]["steps"][0]["teleportTo"],"b")
        self.assertEqual(r["itinerary"]["steps"][1]["from"],"b")
        self.assertEqual(r["primary"]["nodes"],["start","b","market"])


if __name__ == "__main__":
    unittest.main()
