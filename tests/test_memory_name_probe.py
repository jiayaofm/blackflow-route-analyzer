import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_name_probe as probe  # noqa: E402


class FakeMemory:
    def __init__(self):
        self.q = {
            0x1020: 0x1100, 0x11C0: 0x1200, 0x1220: 0x1300,
            0x1320: 0x1400, 0x14C0: 0x1500, 0x1500: 0x1600,
            0x16B8: 0x1700,
            0x1700: 0x1800,
            0x1850: 0x1900,
            0x1920: 0x1A00,
            0x2258: 0x2200,
        }
        self.strings = {
            0x2000: "rogue_6",
            0x2300: "rogue_6_relic_fight_30",
            0x2500: "探测先锋",
            0x2600: "完成追猎后叠加1层",
            0x2700: "rogue_6_relic_fight_30",
        }
        self.classes = {
            0x1800: "RoguelikeTopicDB",
            0x1900: "RoguelikeTopicTable",
            0x2100: "RoguelikeTopicDetail",
            0x2400: "RoguelikeTopicItemModel",
        }
        self.dicts = {
            0x1A00: {"ok": True, "count": 1, "items": [
                {"index": 0, "keyPtr": hex(0x2000), "valuePtr": hex(0x2100)}]},
            0x2200: {"ok": True, "count": 1, "items": [
                {"index": 0, "keyPtr": hex(0x2300), "valuePtr": hex(0x2400)}]},
        }
        self.raw = {
            0x2400: struct.pack("<Q", 0) + struct.pack("<Q", 0)
            + struct.pack("<Q", 0x2600) + struct.pack("<Q", 0)
            + struct.pack("<Q", 0x2700) + struct.pack("<Q", 0x2500)
            + struct.pack("<Q", 0) + struct.pack("<Q", 0),
        }


class NameProbeSimulationTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeMemory()
        self.saved = (probe.c._q, probe.c._read, probe.c._read_dictionary,
                      probe.c._decode_il2cpp_string, probe.c._class_name)
        probe.c._q = lambda handle, address: (self.fake.q.get(address), None)
        probe.c._read = lambda handle, address, size: (
            self.fake.raw.get(address), None, len(self.fake.raw.get(address, b"")))
        probe.c._read_dictionary = lambda handle, address: self.fake.dicts.get(
            address, {"ok": False, "reason": "not-found"})
        probe.c._decode_il2cpp_string = lambda handle, ptr: {
            "ok": bool(ptr), "value": self.fake.strings.get(ptr),
        }
        probe.c._class_name = lambda handle, ptr: {
            "ok": bool(ptr), "value": self.fake.classes.get(ptr),
        }

    def tearDown(self):
        (probe.c._q, probe.c._read, probe.c._read_dictionary,
         probe.c._decode_il2cpp_string, probe.c._class_name) = self.saved

    def test_chain_and_item_name(self):
        chain = probe._chain(None, 0x1000)
        self.assertEqual(chain["status"], "ok")
        self.assertEqual(chain["S2"], "0x1700")
        self.assertEqual(chain["detailsDictionary"], "0x1a00")

        out = probe._query(None, 0x1A00, "rogue_6", ["rogue_6_relic_fight_30"])
        self.assertEqual(out["status"], "ok")
        item = out["items"]["rogue_6_relic_fight_30"]
        self.assertEqual(item["class"]["value"], "RoguelikeTopicItemModel")
        self.assertEqual(item["fields"]["name"]["value"], "探测先锋")
        self.assertEqual(item["fields"]["usage"]["value"], "完成追猎后叠加1层")


if __name__ == "__main__":
    unittest.main()
