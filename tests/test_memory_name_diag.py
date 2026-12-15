import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_name_diag as p  # noqa: E402


class Fake:
    def __init__(self):
        self.q = {
            0x120: 0x1100, 0x11C0: 0x1200, 0x1220: 0x1300,
            0x1320: 0x1400, 0x14C0: 0x1500, 0x1500: 0x1600,
            0x16B8: 0x1700,
            0x1700: 0x1800, 0x1850: 0x1900, 0x1920: 0x3000,
            0x3018: 0x4000, 0x3020: 1, 0x4018: 2,
            0x4028: 0x6000, 0x4030: 0x7000, 0x7158: 0x8000,
            0x8018: 0x9000, 0x8020: 2, 0x9018: 4,
            0x9028: 0xB000, 0x9030: 0x2000,
        }
        self.strings = {0x6000: "rogue_6", 0xB000: "rogue_6_relic_fight_30",
                        0x2100: "探测先锋", 0x2200: "完成追猎后叠加1层",
                        0x2300: "rogue_6_relic_fight_30",
                        0x2400: "描述不是名称"}
        self.classes = {0x1800: "RoguelikeTopicDB", 0x1900: "RoguelikeTopicTable",
                        0x3000: "Dictionary`2", 0x7000: "RoguelikeTopicDetail",
                        0x2000: "RoguelikeGameItemData"}
        self.raw = {0x2000: struct.pack("<Q", 0) + struct.pack("<Q", 0)
                    + struct.pack("<Q", 0x2300) + struct.pack("<Q", 0x2100)
                    + struct.pack("<Q", 0x2200) + struct.pack("<Q", 0x2400)}


class FakeMemoryMixin:
    def patch(self):
        self.f = Fake()
        self.saved = (p.c._q, p.c._read, p.c._decode_il2cpp_string, p.c._class_name)
        p.c._q = lambda h, a: (self.f.q.get(a), None)
        p.c._read = lambda h, a, n: (self.f.raw.get(a), None,
                                     len(self.f.raw.get(a, b"")))
        p.c._decode_il2cpp_string = lambda h, ptr: {
            "ok": bool(ptr), "value": self.f.strings.get(ptr),
            "bytes": len(self.f.strings.get(ptr, "").encode("utf-16-le"))}
        p.c._class_name = lambda h, ptr: {
            "ok": bool(ptr), "value": self.f.classes.get(ptr)}

    def unpatch(self):
        p.c._q, p.c._read, p.c._decode_il2cpp_string, p.c._class_name = self.saved


class DiagFixtureTest(FakeMemoryMixin, unittest.TestCase):
    def setUp(self):
        self.patch()

    def tearDown(self):
        self.unpatch()

    def test_target_hit_source_layout(self):
        chain = p._resolve(None, 0x100)
        self.assertEqual(chain["status"], "ok")
        out = p._query(None, 0x3000, "rogue_6",
                       ["rogue_6_relic_fight_30"], p.Budget())
        item = out["items"]["rogue_6_relic_fight_30"]
        self.assertEqual(item["name"]["value"], "探测先锋")
        self.assertEqual(item["name"]["source"], "RoguelikeGameItemData+0x18")
        self.assertEqual(item["rawUsage"]["source"], "RoguelikeGameItemData+0x20")
        self.assertEqual(item["mechanicalEffects"]["status"], "unknown")
        self.assertNotEqual(item["name"]["value"], "描述不是名称")

    def test_budget_limit_sets_unknown(self):
        old = p.MAX_SLOTS
        p.MAX_SLOTS = 1
        try:
            out = p._query(None, 0x3000, "rogue_6",
                           ["rogue_6_relic_fight_30"], p.Budget())
            self.assertEqual(out["status"], "unknown")
            self.assertEqual(out["items"]["rogue_6_relic_fight_30"]["status"], "not-found")
            self.assertTrue(out["itemLookup"]["truncated"])
        finally:
            p.MAX_SLOTS = old

    def test_id_mismatch_not_ok(self):
        self.f.raw[0x2000] = (struct.pack("<Q", 0) + struct.pack("<Q", 0)
                               + struct.pack("<Q", 0x2400) + struct.pack("<Q", 0x2100)
                               + struct.pack("<Q", 0x2200))
        item = p._source_item(None, 0x2000, "rogue_6_relic_fight_30")
        self.assertEqual(item["status"], "id-mismatch")
        self.assertNotIn("name", item)

    def test_string_failure_not_ok(self):
        self.f.raw[0x2000] = (struct.pack("<Q", 0) + struct.pack("<Q", 0)
                               + struct.pack("<Q", 0x2300) + struct.pack("<Q", 0x9999)
                               + struct.pack("<Q", 0x2200))
        item = p._source_item(None, 0x2000, "rogue_6_relic_fight_30")
        self.assertEqual(item["status"], "string-decode-failed")
        self.assertNotIn("name", item)

    def test_output_viewmodel_is_not_source(self):
        self.f.classes[0x2000] = "RoguelikeTopicItemModel"
        item = p._source_item(None, 0x2000, "rogue_6_relic_fight_30")
        self.assertEqual(item["status"], "output-layout-not-source")
        self.assertNotIn("name", item)

    def _probe_env(self):
        old = (p._identity, p.c._open, p.c._close)
        p._identity = lambda pid: {
            "process": {"pid": pid, "startedAt": "2026-01-01T00:00:00Z",
                        "path": "Arknights.exe"},
            "module": {"name": "GameAssembly.dll", "base": "0x1000"}}
        p.c._open = lambda pid: object()
        p.c._close = lambda handle: None
        self.f.q[0x1000 + p.SLOT_RVA] = 0x100
        return old

    def _restore(self, old):
        p._identity, p.c._open, p.c._close = old

    def test_full_probe_hit(self):
        old = self._probe_env()
        try:
            result = p.probe(7, "rogue_6", ["rogue_6_relic_fight_30"],
                             {"sourcePid": 7,
                              "sourceStartedAt": "2026-01-01T00:00:00Z"})
            self.assertEqual(result["status"], "ok")
            item = result["query"]["items"]["rogue_6_relic_fight_30"]
            self.assertEqual(item["name"]["value"], "探测先锋")
        finally:
            self._restore(old)

    def test_full_probe_missing_is_unknown(self):
        old = self._probe_env()
        try:
            result = p.probe(7, "rogue_6", ["missing"],
                             {"sourcePid": 7,
                              "sourceStartedAt": "2026-01-01T00:00:00Z"})
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["query"]["items"]["missing"]["status"], "not-found")
        finally:
            self._restore(old)

    def test_full_probe_wrong_value_type_unknown(self):
        old = self._probe_env()
        self.f.classes[0x2000] = "UnexpectedType"
        try:
            result = p.probe(7, "rogue_6", ["rogue_6_relic_fight_30"],
                             {"sourcePid": 7,
                              "sourceStartedAt": "2026-01-01T00:00:00Z"})
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["query"]["items"]["rogue_6_relic_fight_30"]["status"],
                             "unknown-value-type")
        finally:
            self._restore(old)

    def test_full_probe_empty_chain_unknown(self):
        old = self._probe_env()
        self.f.q[0x1000 + p.SLOT_RVA] = 0
        try:
            result = p.probe(7, "rogue_6", ["rogue_6_relic_fight_30"],
                             {"sourcePid": 7,
                              "sourceStartedAt": "2026-01-01T00:00:00Z"})
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["reason"], "slot-null")
        finally:
            self._restore(old)


if __name__ == "__main__":
    unittest.main()
