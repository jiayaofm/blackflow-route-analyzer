import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_name_batch as batch  # noqa: E402


def snapshot():
    return {
        "schemaVersion": 1, "pid": 7, "status": "ok",
        "capturedAt": "2026-01-01T00:00:00Z",
        "process": {"pid": 7, "startedAt": "2026-01-01T00:00:00Z"},
        "identity": {"theme": {"value": "rogue_6"}},
        "entries": [
            {"id": "rogue_6_relic_fight_30", "kind": "collectible"},
            {"id": "rogue_6_band_25", "kind": "band"},
        ],
    }


class BatchFixtureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "batch.json")
        self.saved = (batch.collector.collect, batch.name_diag.probe)
        self.calls = {"collect": 0, "probe": 0}

    def tearDown(self):
        batch.collector.collect, batch.name_diag.probe = self.saved
        self.tmp.cleanup()

    def test_single_collect_then_one_name_query(self):
        def collect(**kwargs):
            self.calls["collect"] += 1
            return snapshot()

        def probe(pid, topic, ids, meta):
            self.calls["probe"] += 1
            self.assertEqual(topic, "rogue_6")
            self.assertEqual(ids, ["rogue_6_relic_fight_30"])
            return {
                "status": "ok", "reason": None, "chainStable": True,
                "before": {"process": {"pid": 7, "startedAt": "2026-01-01T00:00:00Z"},
                           "module": {"base": "0x1000"}},
                "after": {"process": {"pid": 7, "startedAt": "2026-01-01T00:00:00Z"},
                          "module": {"base": "0x1000"}},
                "query": {"topic": "rogue_6", "items": {"rogue_6_relic_fight_30": {
                    "status": "ok", "class": {"value": "RoguelikeGameItemData"},
                    "sourceSlots": {
                        "rawId": {"string": {"ok": True,
                                             "value": "rogue_6_relic_fight_30"}},
                        "rawNameCandidate": {"string": {"ok": True, "value": "探测先锋"}},
                        "rawUsageCandidate": {"string": {"ok": True, "value": "描述"}},
                    }}}}}

        batch.collector.collect = collect
        batch.name_diag.probe = probe
        result = batch.run(7, self.out)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.calls, {"collect": 1, "probe": 1})
        self.assertTrue(os.path.exists(self.out + ".snapshot.json"))
        self.assertTrue(os.path.exists(self.out + ".name.json"))
        self.assertTrue(os.path.exists(self.out + ".inventory.json"))
        self.assertTrue(os.path.exists(self.out + ".cache.json"))
        with open(self.out + ".cache.json", encoding="utf-8") as fh:
            cache = json.load(fh)
        self.assertTrue(cache["cacheAllowed"])
        self.assertTrue(cache["names"]["rogue_6_relic_fight_30"]["available"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, batch.LOCK_NAME)))

    def test_collector_failure_stops_before_name(self):
        batch.collector.collect = lambda **kwargs: {"status": "unknown",
                                                    "reason": "vm-read-denied"}
        result = batch.run(7, self.out)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["stage"], "collector-failed")
        self.assertEqual(self.calls["probe"], 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, batch.LOCK_NAME)))

    def test_lock_prevents_duplicate_start(self):
        lock = os.path.join(self.tmp.name, batch.LOCK_NAME)
        open(lock, "w").close()
        batch.collector.collect = lambda **kwargs: self.fail("must not collect")
        result = batch.run(7, self.out)
        self.assertEqual(result["reason"], "already-running")
        self.assertEqual(self.calls["collect"], 0)

    def test_exception_releases_lock(self):
        batch.collector.collect = lambda **kwargs: snapshot()

        def probe(*args, **kwargs):
            raise RuntimeError("boom")

        batch.name_diag.probe = probe
        result = batch.run(7, self.out)
        self.assertEqual(result["stage"], "exception")
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, batch.LOCK_NAME)))

    def test_invalid_source_does_not_overwrite_valid_cache(self):
        cache_path = self.out + ".cache.json"
        with open(cache_path, "w", encoding="utf-8") as fh:
            json.dump({"cacheAllowed": True, "sourceValid": True,
                       "names": {"old": {"available": True, "name": "旧有效名称"}}}, fh)
        batch.collector.collect = lambda **kwargs: snapshot()

        def probe(pid, topic, ids, meta):
            return {"status": "unknown", "chainStable": False,
                    "before": {}, "after": {},
                    "query": {"topic": "rogue_6",
                              "items": {"rogue_6_relic_fight_30": {
                                  "class": {"value": "RoguelikeGameItemData"},
                                  "sourceSlots": {
                                      "rawId": {"string": {"ok": True,
                                                           "value": "rogue_6_relic_fight_30"}},
                                      "rawNameCandidate": {"string": {"ok": True, "value": "新名称"}},
                                      "rawUsageCandidate": {"string": {"ok": True, "value": "描述"}}
                                  }}}}}

        batch.name_diag.probe = probe
        result = batch.run(7, self.out)
        self.assertEqual(result.get("cacheSkipped"), "kept-existing-valid")
        with open(cache_path, encoding="utf-8") as fh:
            old = json.load(fh)
        self.assertEqual(old["names"]["old"]["name"], "旧有效名称")
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, batch.LOCK_NAME)))


if __name__ == "__main__":
    unittest.main()
