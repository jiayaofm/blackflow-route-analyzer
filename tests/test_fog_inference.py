"""Fog inference must not promote evidence to confirmed map nodes."""
from pathlib import Path
import itertools
import random
import copy
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fog_inference import supported, infer, solve, LAYERS, MAPS, template_graph
from memory_map import map_candidate


def sample():
    m=map_candidate(json.loads((ROOT/"tests/memory_visible.json").read_bytes()),16)
    for n in m["nodes"]:
        n["confirmed"]=n["revealed"]
    for e in m["edges"]:
        e.update(observed=True,cellsKnown=True,cells=1,structureStatus="confirmed",cellsStatus="confirmed")
    return m


class FogTests(unittest.TestCase):
    def test_floor_12_three_normal_two_hidden_fights(self):
        tpl=next(t for t in MAPS if t["label"].startswith("1.2地图"))
        coords,links=template_graph(tpl)
        def key(p):
            return "m"+str(100*p[0]+2-p[1])
        grid=dict(layer=1,difficulty=16,zoneId="zone_1",nodes=[],edges=[])
        for p in coords:
            k=key(p)
            t=("combat_normal" if k in {"m1","m102","m201"} else
               "unknown_fierce" if k in {"m300","m302"} else
               "unknown_sly" if k in {"m301","m200"} else
               "dangerous_end" if k=="m401" else "forest_empty")
            hidden=t.startswith("unknown")
            grid["nodes"].append(dict(id=k,source="memory",type=t,gridXY=[p[0],2-p[1]],
                confirmed=not hidden,revealed=not hidden,existsConfirmed=True,
                knowledgeReason="game-fog" if hidden else "confirmed"))
        for a,b in links:
            grid["edges"].append({"from":key(a),"to":key(b),"cells":1,"observed":True,
                "structureStatus":"confirmed","cellsStatus":"confirmed"})
        original=copy.deepcopy(grid)
        r=infer(grid)
        self.assertTrue(r["feasible"])
        self.assertEqual((r["template"],r["start"],r["quotaOverflow"]),("1.2","m101",1))
        all_types=infer(dict(grid,hideSeen=False))
        for k in ["m300","m302"]:
            self.assertEqual(r["rows"][k]["distance"],3)
            self.assertEqual(r["rows"][k]["candidates"],["combat_elite"])
            self.assertTrue(r["rows"][k]["hiddenRepeats"])
            self.assertCountEqual(all_types["rows"][k]["candidates"],["combat_elite","combat_normal"])
        self.assertIn("shop_green",r["rows"]["m301"]["candidates"])
        self.assertNotIn("combat_elite",r["rows"]["m301"]["candidates"])
        self.assertEqual(grid,original)

    def test_relax_only_unavoidable_overflow(self):
        fog={"a":"combat","b":"combat","x":"event"}
        known=["combat_normal"]*3+["shop_yellow"]
        steps={"a":3,"b":3,"x":3}
        r=solve("1",fog,known,steps)
        self.assertTrue(r["feasible"])
        self.assertNotIn("shop_yellow",r["rows"]["x"]["candidates"])
        pinned=solve("1",fog,known,steps,pins={"a":"combat_normal"})
        self.assertEqual(pinned["rows"]["b"]["candidates"],["combat_elite"])
        for pins in ({"a":"combat_normal","b":"combat_normal"},{"x":"shop_yellow"},{"a":"shop_green"}):
            self.assertFalse(solve("1",fog,known,steps,pins=pins)["feasible"])
        self.assertFalse(solve("1",{"a":"combat"},known,{"a":2})["feasible"])
        r=solve("1",{"x":"event"},["combat_normal"]*5,{"x":4})
        self.assertEqual(r["quotaOverflow"],2)
        self.assertIn("shop_green",r["rows"]["x"]["candidates"])

    def test_overflow_flow_matches_enumeration(self):
        rng=random.Random(1215)
        for _ in range(120):
            n=rng.randint(1,5)
            choices={k:{t for t in "abc" if rng.random()<.7} for k in range(n)}
            bounds={t:sorted((rng.randint(0,1),rng.randint(0,3))) for t in "abc"}
            budget=rng.randrange(n+1)
            valid=[p for p in itertools.product(*choices.values())
                   if all(p.count(t)>=lo for t,(lo,_) in bounds.items())
                   and sum(max(0,p.count(t)-hi) for t,(_,hi) in bounds.items())<=budget]
            expected={k:{p[k] for p in valid} for k in choices} if valid else None
            self.assertEqual(supported(choices,bounds,budget),expected)

    def test_flow_matches_enumeration(self):
        rng=random.Random(312)
        for _ in range(160):
            n=rng.randint(1,5)
            choices={k:{t for t in "abcd" if rng.random()<.65} for k in range(n)}
            bounds={t:sorted((rng.randint(0,1),rng.randint(0,3))) for t in "abcd"}
            valid=[p for p in itertools.product(*choices.values())
                   if all(lo<=p.count(t)<=hi for t,(lo,hi) in bounds.items())]
            expected={i:{p[i] for p in valid} for i in choices} if valid else None
            self.assertEqual(supported(choices,bounds),expected)

    def test_eight_pairs(self):
        keys=["shop_yellow","random_event","wish_granted"]
        result=[solve("1",{"a":"event","b":"event"},[],{"a":3,"b":3},pins={"a":a,"b":b})["feasible"]
                for a,b in itertools.product(keys,repeat=2)]
        self.assertEqual(result,[False]+[True]*8)

    def test_complete_and_no_partial_minimum(self):
        self.assertTrue(solve("4",{"a":"event"},[],{})["feasible"])
        self.assertFalse(solve("4",{"a":"event"},[],{},True)["feasible"])
        self.assertIsNone(supported({"a":{"x","y"},"b":{"x","y"},"c":{"x","y"}},{"x":(0,1),"y":(0,1)}))
        self.assertEqual(supported({"a":{"x","y"},"b":{"x"}},{"y":(1,1)})["a"],{"y"})

    def test_first_floor(self):
        grid=sample()
        grid["current"]="m302"
        old=copy.deepcopy(grid)
        r=infer(dict(grid,hideSeen=False))
        self.assertEqual(grid,old)
        self.assertEqual((r["template"],r["start"]),("1.3","m201"))
        self.assertEqual(r["rows"]["m0"]["candidates"],["dangerous_end"])
        self.assertEqual(r["rows"]["m0"]["distance"],5)
        self.assertTrue(r["complete"])
        self.assertIn("shop_green",r["rows"]["m102"]["candidates"])

    def test_opposite_merchant_is_only_a_hint_on_template_13(self):
        m=sample()
        by_id={n["id"]:n for n in m["nodes"]}
        by_id["m102"].update(type="shop_green",revealed=True,confirmed=True)
        by_id["m100"].update(type="shop_yellow",revealed=True,confirmed=True)
        r=infer(m)
        self.assertTrue(r["feasible"])
        for key in ("m300","m302","m401"):
            row=r["rows"][key]
            self.assertIn("右侧",row["merchantHint"])
            self.assertNotIn("shop_green",row["candidates"])
        self.assertNotIn("merchantHint",r["rows"]["m0"])
        self.assertNotIn("merchantHint",r["rows"]["m1"])
        full=infer(dict(m,hideSeen=False))
        self.assertIn("shop_green",full["rows"]["m401"]["candidates"])
        self.assertNotIn("shop_yellow",full["rows"]["m401"]["candidates"])
        for other in (dict(m,excluded=["m102"]),dict(m,start="m101"),dict(m,edges=m["edges"][:-1])):
            self.assertFalse(any("merchantHint" in row for row in infer(other)["rows"].values()))
        by_id["m401"].update(type="shop_green",revealed=True,confirmed=True)
        self.assertNotIn("merchantHint",infer(m)["rows"]["m300"])
        by_id["m102"].update(type="unknown_sly",revealed=False,confirmed=False)
        self.assertIn("左侧",infer(m)["rows"]["m102"]["merchantHint"])

    def test_seen_types_filtered_without_poisoning_other_cells(self):
        m=sample()
        old=copy.deepcopy(m)
        result=infer(m)
        self.assertTrue(result["feasible"])
        self.assertEqual(m,old)
        self.assertTrue(result["rows"]["m0"]["onlySeen"])
        self.assertEqual(result["rows"]["m0"]["candidates"],[])
        self.assertEqual(result["rows"]["m1"]["candidates"],["combat_elite"])
        present={n["type"] for n in m["nodes"] if n["revealed"]}
        for row in result["rows"].values():
            self.assertEqual(row["base"],len(row["pool"]))
            for field in ("pool","byDistance","candidates"):
                self.assertTrue(present.isdisjoint(row[field]))

    def test_seen_on_partial_map_and_after_reveal(self):
        m=sample()
        m["edges"]=[]
        n=next(n for n in m["nodes"] if n["id"]=="m302")
        n.update(type="random_event",revealed=False)
        self.assertIn("random_event",infer(m)["rows"]["m401"]["candidates"])
        n.update(revealed=True,confirmed=False,knowledgeReason="recognition-uncertain")
        self.assertNotIn("random_event",infer(m)["rows"]["m401"]["candidates"])
        self.assertIn("random_event",infer(dict(m,hideSeen=False))["rows"]["m401"]["candidates"])
        n.update(existsConfirmed=False)
        self.assertNotIn("random_event",infer(m)["rows"]["m401"]["candidates"])
        n.update(revealed=False)
        self.assertIn("random_event",infer(m)["rows"]["m401"]["candidates"])

    def test_second_floor_visible_labels_without_existence_review(self):
        visible="safe_corner feather_view combat_elite wish_granted combat_normal emergency_help dangerous_end random_event combat_normal".split()
        nodes=[dict(id="v"+str(i),type=t,existsConfirmed=False,confirmed=False,revealed=True)
               for i,t in enumerate(visible)]
        nodes.extend(dict(id=k,type="unknown_sly",revealed=False,existsConfirmed=True,
                          knowledgeReason="game-fog") for k in ("m0","m100","m301","m403"))
        m=dict(layer=2,difficulty=16,nodes=nodes,edges=[],
               pins=dict(m0="dangerous_end",m100="shop_yellow",m301="shop_green"))
        old=copy.deepcopy(m)
        self.assertEqual(len(infer(dict(m,hideSeen=False))["rows"]["m403"]["candidates"]),9)
        for reviewed in (False,True):
            result=infer(dict(m,nodes=[dict(n,existsConfirmed=True) if reviewed else n for n in nodes]))
            self.assertTrue(result["feasible"])
            self.assertFalse(result["complete"])
            self.assertCountEqual(result["rows"]["m403"]["candidates"],
                                  ["expedition","lose_and_gain","dangerous_path"])
            for row in result["rows"].values():
                self.assertTrue(set(visible).isdisjoint(row["pool"]))
        self.assertEqual(m,old)

    def test_seen_pins_do_not_constrain_other_cells(self):
        m=sample()
        m["pins"]={"m1":"combat_normal","m302":"shop_yellow"}
        result=infer(m)
        self.assertEqual(result["rows"]["m1"]["candidates"],["combat_elite"])
        self.assertNotIn("shop_yellow",result["rows"]["m401"]["candidates"])

    def test_holes_and_source_disagreement(self):
        self.assertNotIn("combat_normal",solve("1",{"x":"combat"},[],{"x":2})["rows"]["x"]["byDistance"])
        self.assertIn("shop_green",solve("2",{"x":"event"},[],{"x":2})["rows"]["x"]["byDistance"])
        self.assertNotIn("shop_green",solve("5",{"x":"event"},[],{"x":3})["rows"]["x"]["byDistance"])
        self.assertIn("resident",solve("2",{"x":"combat"},[],{"x":4})["rows"]["x"]["candidates"])

    def test_partial_map(self):
        m=sample()
        m["edges"][0]["observed"]=False
        m.update(complete=True,start="m201")
        result=infer(m)
        self.assertFalse(result["complete"])
        self.assertIsNone(result["rows"]["m0"]["distance"])
        self.assertIn("shop_yellow", result["rows"]["m0"]["candidates"])

    def test_exclude_modified_type(self):
        m=sample()
        n=next(n for n in m["nodes"] if n["id"]=="m302")
        n.update(confirmed=True,revealed=True,type="shop_yellow",knowledgeReason="confirmed")
        self.assertNotIn("shop_yellow",infer(m)["rows"]["m401"]["candidates"])
        m["hideSeen"]=False  # exercise the original quantity rule independently
        self.assertNotIn("shop_yellow",infer(m)["rows"]["m401"]["candidates"])
        m["excluded"]=["m302"]
        self.assertIn("shop_yellow",infer(m)["rows"]["m401"]["candidates"])
        self.assertFalse(infer(m)["complete"])

    def test_recognition_is_not_fog(self):
        m=sample()
        m["nodes"][0]["knowledgeReason"]="recognition-uncertain"
        r=infer(m)
        self.assertNotIn("m0",r["rows"])
        self.assertFalse(r["complete"])

    def test_special_maps_and_difficulty(self):
        for change in (dict(difficulty=12),dict(zoneId="zone_portal_normal_3_2"),dict(layer=6,zoneId="zone_6")):
            self.assertIn("unavailable",infer(dict(sample(),**change)))
        self.assertEqual(infer(dict(sample(),layer=4,zoneId="zone_4_1"))["layer"],"4R")

    def test_conflicting_pins(self):
        m=sample()
        m["pins"]={"m302":"shop_yellow","m401":"shop_yellow"}
        self.assertFalse(infer(m)["feasible"])
        m["pins"].pop("m302")
        self.assertNotIn("shop_yellow",infer(m)["rows"]["m302"]["candidates"])

if __name__=="__main__":
    unittest.main()
