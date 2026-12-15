"""Offline catalogue, planning and inventory regressions."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_movement_rules import item, node, plan
import item_effects as effects
import memory_sync
import movement_rules
import server


class InventoryTest(unittest.TestCase):
    def test_catalog(self):
        names = json.loads((ROOT / "data/memory_names.json").read_bytes())["names"]
        items = effects.CATALOG
        self.assertEqual(set(items), {k for k in names if k.startswith(("rogue_6_relic_", "rogue_6_scrap_"))})
        self.assertEqual(Counter(r["kind"] for r in items.values()), dict(relic=278,move=16,goods=19,passive=9))
        for key, info in items.items():
            self.assertEqual(names[key], info["name"])
            self.assertTrue(info["effect"].strip())
            self.assertNotIn("<color", info["effect"])
            icon = info.get("variantOf", info["iconId"])
            self.assertTrue(icon)
            self.assertTrue(info["name"].strip())
        self.assertEqual({r["id"] for r in server.load_data()["relics"]}, set(effects.RELIC_IDS.values()))

    def test_config_consistency(self):
        for key, rule in movement_rules.RULES.items():
            entry = effects.CATALOG[key]
            self.assertEqual(rule.cost,entry["ap"])
            self.assertEqual(entry["model"] == "移动规划",rule.scope not in movement_rules.NO_ROUTE)
            self.assertGreater(entry["initialUses"],0)

    def test_real_ids(self):
        sample = json.loads((ROOT / "tests/memory_sample.json").read_bytes())
        sample["relics"]["value"] = [dict(key=k,id=k,count=1,used=False,layer=1) for k in
            ("rogue_6_end_3_relic_trigger_1","rogue_6_relic_final_8","rogue_6_relic_cargo_6","rogue_6_relic_missing")]
        rows = memory_sync.format_snapshot(sample)["relics"]
        self.assertEqual(rows[0]["kind"], "trigger")
        self.assertIsNone(rows[0]["plannerId"])
        self.assertEqual(rows[1]["plannerId"],"sun_pact")
        self.assertIn("行动力",rows[2]["effect"])
        self.assertIsNone(rows[3]["effect"])

    def test_individual_charges(self):
        rule = movement_rules.RULES[item(6,1)["id"]]
        self.assertEqual(effects.charges({"charges":[2,1,0,3]},6,[],rule),(6,{6,4,1},False))
        for x in ([True,1], [1,1,2], [-1,3], None):
            self.assertEqual(effects.charges({"charges":x},2,[],rule),(2,{1},False))

    def test_route_and_pact(self):
        ns = [node("a",0,0),node("b",0,1,"combat_elite"),node("c",1,1)]
        parts = [dict(item(2,3),charges=[2,1])]
        result = plan(parts,ns,ap=3,relics=["satiate","wheel_return","sun_pact"])
        self.assertEqual(result["flight"]["items"][0]["uses"],2)
        self.assertTrue(result["flight"]["items"][0]["freeNow"])
        steps = result["primary"]["steps"]
        self.assertEqual([s["cost"] for s in steps],[0,1])
        self.assertIn("复得之轮","".join(steps[0]["inventoryNotes"]))
        self.assertNotIn("复得之轮","".join(steps[1]["inventoryNotes"]))
        self.assertEqual(steps[1]["usesAfter"],0)
        self.assertEqual(plan(parts,ns,ap=3,relics=["satiate"])["flight"]["items"][0]["uses"],3)

    def test_pact_does_not_make_early_break_free(self):
        res = plan([item(6,2)], [node("a",0,0),node("b",0,1)],relics=["satiate","sun_pact"])
        self.assertEqual(res["primary"]["steps"][0]["cost"],1)
        self.assertEqual(res["primary"]["steps"][0]["usesAfter"],0)

    def test_growth_and_conditional_passive(self):
        rows = [dict(id="rogue_6_scrap_"+code,value=n) for code,n in
                [("G_02",2),("G_02",4),("G_10",1),("P_03",1)]]
        state = dict(schemaVersion=2,nodes=[node("a",0,0),node("b",0,1,"combat_elite"),node("c",1,1)],
                     edges=[],current="a",currentConfirmed=True,ap=3,layer=1,difficulty=16,
                     movementItems=[item(2,2)],ownedParts=rows,goal=dict(requireExit=False))
        result = server.handle_plan(dict(state=state))["primary"]
        first, second = ["".join(s["inventoryNotes"]) for s in result["steps"]]
        self.assertIn("血蕈估价 6 → 10",first)
        self.assertIn("恋家果估价 1 → 0",first)
        self.assertIn("白模鱼",first)
        self.assertNotIn("白模鱼",second)
        self.assertIn("血蕈估价 10 → 14",second)
        state["ownedParts"]=[]
        self.assertEqual(result["score"],server.handle_plan(dict(state=state))["primary"]["score"])

    def test_shop_and_exit(self):
        result=plan([item(10,1)],[node("a",0,0),node("b",1,0,"shop_green")])
        self.assertIn("源石锭 +4",result["primary"]["steps"][0]["inventoryNotes"])
        result=plan([item(13,1)],[node("a",0,0),node("b",1,0,"dangerous_end")],relics=["reminiscence"])
        self.assertIn("追忆","".join(result["primary"]["steps"][0]["inventoryNotes"]))

    def test_placeholder_has_no_score(self):
        ns=[node("a",0,0),node("b",0,1,"combat_elite")]
        self.assertEqual(plan([item(2,1)],ns)["primary"]["score"],
                         plan([item(2,1)],ns,relics=["sad_red"])["primary"]["score"])


if __name__ == "__main__":
    unittest.main()
