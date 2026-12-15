import json
import os
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_table_probe as p  # noqa: E402


class Fake:
    def __init__(self):
        self.q = {
            # chain: M1 -> K1 -> G1 -> M2 -> K2 -> G2 -> K3 -> S2
            0x120: 0x1100, 0x11C0: 0x1200, 0x1220: 0x1300,
            0x1320: 0x1400, 0x14C0: 0x1500, 0x1500: 0x1600,
            0x16B8: 0x1700,
            0x1700: 0x1800, 0x1850: 0x1900, 0x1920: 0x3000,
            # topic dictionary
            0x3018: 0x4000, 0x3020: 1,
            0x4018: 2, 0x4028: 0x6000, 0x4030: 0x7000,
            0x7158: 0x8000,
            # item dictionary
            0x8018: 0x9000, 0x8020: 2,
            0x9018: 4, 0x9028: 0xB000, 0x9030: 0x2000,
        }
        self.strings = {
            0x6000: "rogue_6",
            0xB000: "rogue_6_relic_fight_30",
            0x2100: "探测先锋",
            0x2200: "完成追猎后叠加1层",
            0x2300: "rogue_6_relic_fight_30",
            0x2400: "这是描述，不是名称",
            0x2500: "another_item_id",
        }
        self.classes = {
            0x1800: "RoguelikeTopicDB",
            0x1900: "RoguelikeTopicTable",
            0x3000: "Dictionary`2",
            0x7000: "RoguelikeTopicDetail",
            0x2000: "RoguelikeTopicItemModel",
        }
        self.raw = {
            0x2000: struct.pack("<Q", 0) + struct.pack("<Q", 0)
            + struct.pack("<Q", 0x2300) + struct.pack("<Q", 0x2100)
            + struct.pack("<Q", 0x2200) + struct.pack("<Q", 0x2400)
            + struct.pack("<Q", 0),
        }


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        self.saved = (p.c._q, p.c._read, p.c._decode_il2cpp_string, p.c._class_name)
        p.c._q = lambda handle, address: (self.f.q.get(address), None)
        p.c._read = lambda handle, address, size: (
            self.f.raw.get(address), None, len(self.f.raw.get(address, b"")))
        p.c._decode_il2cpp_string = lambda handle, ptr: {
            "ok": bool(ptr), "value": self.f.strings.get(ptr)}
        p.c._class_name = lambda handle, ptr: {
            "ok": bool(ptr), "value": self.f.classes.get(ptr)}

    def tearDown(self):
        p.c._q, p.c._read, p.c._decode_il2cpp_string, p.c._class_name = self.saved

    def test_hit(self):
        chain = p._chain(None, 0x100)
        self.assertEqual(chain["status"], "ok")
        out = p._query(None, 0x3000, "rogue_6", ["rogue_6_relic_fight_30"])
        self.assertEqual(out["status"], "ok")
        item = out["items"]["rogue_6_relic_fight_30"]
        self.assertEqual(item["name"]["value"], "探测先锋")
        self.assertEqual(item["name"]["source"], "itemData+0x18")
        self.assertEqual(item["usage"]["value"], "完成追猎后叠加1层")
        self.assertEqual(item["usage"]["source"], "itemData+0x20")
        self.assertNotEqual(item["name"]["value"], "这是描述，不是名称")
        self.assertNotIn("rows", out["itemLookup"])

    def test_miss_is_not_empty_table(self):
        out = p._query(None, 0x3000, "rogue_6", ["missing_id"])
        self.assertEqual(out["status"], "unknown")
        self.assertEqual(out["items"]["missing_id"]["status"], "not-found")
        self.assertGreaterEqual(out["itemLookup"]["scannedEntries"], 1)

    def test_raw_id_mismatch_is_not_named(self):
        self.f.raw[0x2000] = (struct.pack("<Q", 0) + struct.pack("<Q", 0)
                               + struct.pack("<Q", 0x2500) + struct.pack("<Q", 0x2100)
                               + struct.pack("<Q", 0x2200))
        item = p._item_fields(None, 0x2000, {"value": "RoguelikeTopicItemModel"},
                              "rogue_6_relic_fight_30")
        self.assertEqual(item["status"], "id-mismatch")
        self.assertNotIn("name", item)
        self.assertEqual(item["matchedItemId"], "another_item_id")

    def test_string_decode_failure_is_not_ok(self):
        self.f.raw[0x2000] = (struct.pack("<Q", 0) + struct.pack("<Q", 0)
                               + struct.pack("<Q", 0x2300) + struct.pack("<Q", 0x9999)
                               + struct.pack("<Q", 0x2200))
        item = p._item_fields(None, 0x2000, {"value": "RoguelikeTopicItemModel"},
                              "rogue_6_relic_fight_30")
        self.assertEqual(item["status"], "string-decode-failed")
        self.assertNotIn("name", item)

    def test_stale_dictionary_fails(self):
        out = p._query(None, 0xDEAD, "rogue_6", ["rogue_6_relic_fight_30"])
        self.assertEqual(out["status"], "unknown")
        self.assertEqual(out["reason"], "topic-not-found")

    def test_snapshot_ids_and_theme(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as fh:
            json.dump({"pid": 7, "identity": {"theme": {"value": "rogue_6"}},
                       "entries": [
                           {"id": "rogue_6_relic_fight_30", "kind": "collectible"},
                           {"id": "rogue_6_band_25", "kind": "band"}]}, fh)
            path = fh.name
        try:
            topic, ids, meta = p._read_ids(SimpleNamespace(
                topic=None, ids_file=path, ids=None))
            self.assertEqual(topic, "rogue_6")
            self.assertEqual(ids, ["rogue_6_relic_fight_30"])
            self.assertEqual(meta["sourcePid"], 7)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
