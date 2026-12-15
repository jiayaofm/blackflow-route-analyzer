"""Offline tests for visible attachments. No game process or game files required."""
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from memory_run import Reader
from memory_map import marker_read
from memory_sync import format_snapshot
from fog_inference import infer

ROAMER = "rogue_6_bubble_01"
FRUIT = "rogue_6_bubble_07"


class AttachFixture:
    """Synthetic bounded attachment list, with the same reader interface."""
    node, items, array = 0x10000, 0x20000, 0x30000

    def __init__(self, ids):
        self.classes = {self.items: "List`1"}
        self.labels = {}
        self.cells = {self.node + 56: self.items, self.items + 16: self.array,
                      self.items + 24: len(ids), self.items + 28: 1, self.array + 24: len(ids)}
        for i, name in enumerate(ids):
            ref = 0x40000 + 256*i
            self.cells[self.array+32+8*i] = ref
            self.classes[ref] = "String"
            self.labels[ref] = name
            self.cells[ref+16] = len(name)

    def _read(self, handle, addr, size):
        if addr not in self.cells:
            return None, 5, 0
        return struct.pack("<Q" if size == 8 else "<i", self.cells[addr]), 0, size

    def _class_name(self, handle, addr):
        return {"value": self.classes.get(addr)}

    def _decode_il2cpp_string(self, handle, addr):
        return {"ok": True, "value": self.labels[addr]}

    def read(self):
        return Reader(self, None, 0).visible_attachments(self.node)


class MarkerTest(unittest.TestCase):
    def test_occupancy_is_optional_and_independent(self):
        f = AttachFixture([])
        flag, content, occupant = 0x50000, 0x60000, 0x70000
        f.classes.update({content: "GridMapZoneNodeContentData", occupant: "GridMapNodeSavageData"})
        read = Reader(f, None, 0).visible_roamer
        self.assertIsNone(read(flag))
        f.cells[flag+16] = 0
        self.assertIs(read(flag), False)
        f.cells[flag+16] = content
        f.cells[content+16] = 0
        self.assertIs(read(flag), False)
        f.cells[content+16] = occupant
        self.assertIs(read(flag), True)
        f.classes[occupant] = "GridMapNodeShopData"
        self.assertIsNone(read(flag))
        f.classes[occupant] = "GridMapNodeSavageData"
        first = f._read
        def moved(h,addr,size):
            value = first(h,addr,size)
            if addr == content+16:
                f.cells[addr] = 0
            return value
        f._read = moved
        self.assertIsNone(read(flag))

    def test_partial_marker_values(self):
        def read(r, a):
            return marker_read(dict(shown=True, roamer=r, attach=a))
        self.assertEqual(read(True, None), {"roamer": True})
        self.assertEqual(read(False, None), {"roamer": False})
        self.assertEqual(read(None, [FRUIT]), {"fruit": True})
        self.assertEqual(read(None, []), {"fruit": False})
        self.assertEqual(read(True, [FRUIT]), {"roamer": True, "fruit": True})
        self.assertEqual(read(True, []), {"roamer": True, "fruit": False})
        self.assertIsNone(read(None, None))
        self.assertIsNone(marker_read(dict(shown=False, roamer=True, attach=[FRUIT])))

    def test_second_floor_visible_map(self):
        raw = json.loads(Path(__file__).with_name("memory_roamers.json").read_bytes())
        m = format_snapshot(dict(theme="rogue_6", status="partial", grade=16,
                                 map=dict(status="ok", value=raw)))["map"]
        self.assertEqual((m["layer"],m["current"],m["ap"],len(m["nodes"]),len(m["edges"])),
                         (2,"m0",5,17,19))
        self.assertEqual({n["id"] for n in m["nodes"] if n["markerRead"]["roamer"]},
                         {"m103","m201","m300"})
        self.assertEqual(sum(n["markerRead"]["roamer"] is False for n in m["nodes"]),14)
        for n in m["nodes"]:
            if n["markerRead"]["roamer"]:
                self.assertEqual(n["type"],"forest_empty")
                self.assertNotIn("fruit", n["markerRead"])
        self.assertEqual(sum(not n["revealed"] for n in m["nodes"]),9)

    def test_visible_ids_only(self):
        f=AttachFixture(["rogue_6_bubble_02","rogue_6_bubble_03"])
        self.assertEqual(f.read(),[])
        self.assertEqual(Reader(f,None,0).visible_attachments(f.node,encounter=True),["rogue_6_bubble_02"])
        self.assertEqual(AttachFixture([FRUIT, ROAMER, FRUIT, "rogue_6_bubble_06"]).read(),
                         [ROAMER, FRUIT])
        self.assertEqual(AttachFixture(["rogue_6_bubble_010", "rogue_6_relic_cargo_4"]).read(), [])
        self.assertEqual(AttachFixture([]).read(), [])

    def test_failed_or_changing_list_is_unknown(self):
        for fixture in (AttachFixture([FRUIT]*33), AttachFixture([""])):
            self.assertIsNone(fixture.read())
        for addr, value in [(0x10000+56,0), (0x30000+24,0), (0x30000+32,0)]:
            f=AttachFixture([ROAMER])
            f.cells[addr]=value
            self.assertIsNone(f.read())
        f=AttachFixture([FRUIT])
        f.classes[f.items]="OTHER"
        self.assertIsNone(f.read())
        f=AttachFixture([FRUIT])
        old=f._read
        def unstable(h,addr,size):
            result=old(h,addr,size)
            if addr==f.items+28:
                f.cells[addr]+=1
            return result
        f._read=unstable
        self.assertIsNone(f.read())

    def test_no_read_is_not_a_negative(self):
        self.assertIsNone(marker_read({"shown":False, "attach":[FRUIT]}))
        self.assertIsNone(marker_read({"shown":True}))
        self.assertIsNone(marker_read({"shown":True, "attach":[None]}))
        self.assertEqual(marker_read({"shown":True, "attach":[]}),dict(roamer=False,fruit=False))

    def test_grid_passes_markers_only_on_shown_nodes(self):
        class Grid(Reader):
            zone_id = "zone_1"
            visibility = 1
            event = 0x10000
            def __init__(self):
                self.calls = []
            def obj(self, addr, name):
                return {"Module":100, "GridMapData":200, "PlayerStatus":300,
                        "NodePosition":400, "PlayerRoguelikeV2Dungeon":500}.get(name, addr)
            def num(self, addr):
                return {224:6,416:1000,924:0,1024:0,1188:self.visibility,1132:self.event,1136:0}[addr]
            def dictionary(self, addr, target, integer=False):
                return {"PlayerRoguelikeV2Zone":{1000:600}, "GridMapZoneData":{"1000":700},
                        "GridMapZoneNodeData":{"1":900,"2":1000},
                        "PlayerRoguelikeNode":{1:1100,2:1200,3:1300}}[target]
            def ptr(self, addr):
                return addr
            def string(self, addr):
                return self.zone_id
            def xy(self, addr):
                return {424:(0,0),1116:(1,0),1216:(0,0),1316:(2,0)}[addr]
            def flag(self, addr):
                return addr==928
            def lines(self, node):
                return []
            def visible_domain(self, module, rows):
                return None
            def visible_attachments(self, node, encounter=False, story=False):
                self.mark_flags = (encounter, story)
                self.calls.append(node)
                return [FRUIT]
            def visible_roamer(self, flag):
                self.calls.append(flag)
                return True
        reader=Grid()
        result=reader.grid(0)
        self.assertEqual(reader.calls,[1100,900])
        self.assertEqual(len(result["nodes"]),2)
        fog,cursor=result["nodes"]
        self.assertEqual(fog["attach"],[FRUIT])
        self.assertIsNone(fog["type"])
        self.assertIsNone(cursor["attach"])
        self.assertTrue(fog["roamer"])
        self.assertIsNone(cursor["roamer"])
        for zone, visibility, event, expected in (
                ("zone_4", 0, 0x10000, (False, False)),
                ("zone_5", 1, 0x10000, (False, False)),
                ("zone_5", 0, 0x10000, (False, True)),
                ("zone_5", 0, 0x8000, (False, True)),
                ("zone_3", 0, 0x20, (True, False))):
            reader = Grid()
            reader.zone_id, reader.visibility, reader.event = zone, visibility, event
            reader.grid(0)
            self.assertEqual(reader.mark_flags, expected)
            self.assertEqual(reader.calls, [1100, 900])

    def test_map_and_fog_unchanged(self):
        base=Path(__file__).parent
        sample=json.loads((base/"memory_sample.json").read_bytes())
        raw=json.loads((base/"memory_visible.json").read_bytes())
        sample["map"]["value"]=raw
        before=format_snapshot(sample)["map"]
        rows={n["key"]:n for n in raw["nodes"]}
        rows[300]["attach"]=AttachFixture([ROAMER,FRUIT]).read()
        rows[201]["attach"]=[ROAMER]
        rows[202]["attach"]=[FRUIT]
        rows[102]["attach"]=["rogue_6_bubble_02"]
        after=format_snapshot(sample)["map"]
        nodes={n["id"]:n for n in after["nodes"]}
        self.assertEqual(nodes["m300"]["markerRead"],dict(roamer=True,fruit=True))
        self.assertEqual(nodes["m300"]["type"],"unknown_sly")
        self.assertEqual(nodes["m201"]["markerRead"],dict(roamer=True,fruit=False))
        self.assertEqual(nodes["m201"]["type"],"forest_empty")
        self.assertEqual(nodes["m202"]["markerRead"],dict(roamer=False,fruit=True))
        self.assertEqual(nodes["m102"]["markerRead"],dict(roamer=False,fruit=False))
        self.assertIsNone(nodes["m401"]["markerRead"])
        self.assertNotIn("rogue_6_bubble",json.dumps(after))
        self.assertEqual(infer(before),infer(after))
        for n in after["nodes"]:
            n["markerRead"]=None
        self.assertEqual(before,after)


if __name__=="__main__":
    unittest.main()
