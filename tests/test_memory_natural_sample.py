import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_natural_sample as sample  # noqa: E402


def snap(pid=7, uid="", entries=None):
    return {
        "schemaVersion": 1, "source": "memory_relic_collector", "status": "ok",
        "pid": pid, "capturedAt": "2026-01-01T00:00:00Z",
        "process": {"startedAt": "2026-01-01T00:00:00Z"},
        "identity": {"theme": {"value": "rogue_6"},
                     "uid": {"value": uid}},
        "entries": entries or [], "collectibleEntryCount": len(entries or []),
        "collectibleSumCount": len(entries or []), "bandEntryCount": 0,
    }


def entry(key, ident, count=1, layer=0):
    return {"key": key, "id": ident, "count": count, "layer": layer,
            "used": False, "ts": 1, "kind": "collectible"}


class NaturalSampleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = sample.collector.collect
        sample.collector.collect = lambda **kwargs: snap(entries=[entry("r_1", "id1")])

    def tearDown(self):
        sample.collector.collect = self.saved
        self.tmp.cleanup()

    def test_capture_refuses_overwrite_and_preserves_raw(self):
        path = os.path.join(self.tmp.name, "snap.json")
        self.assertEqual(sample.capture(7, path), 0)
        before = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        with self.assertRaises(SystemExit):
            sample.capture(7, path)
        after = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual(json.loads(Path(path).read_bytes())["status"], "ok")

    def test_diff_unknown_run_and_raw_preserved(self):
        before = os.path.join(self.tmp.name, "before.json")
        after = os.path.join(self.tmp.name, "after.json")
        out = os.path.join(self.tmp.name, "diff.json")
        with open(before, "w", encoding="utf-8") as fh:
            json.dump(snap(entries=[entry("r_1", "id1")]), fh)
        with open(after, "w", encoding="utf-8") as fh:
            json.dump(snap(entries=[entry("r_1", "id1"), entry("r_2", "id2")]), fh)
        raw_before = hashlib.sha256(Path(before).read_bytes()).hexdigest()
        raw_after = hashlib.sha256(Path(after).read_bytes()).hexdigest()
        self.assertEqual(sample.diff(before, after, out), 0)
        result = json.loads(Path(out).read_bytes())
        self.assertTrue(result["comparable"])
        self.assertEqual(result["sameRun"], "unknown")
        self.assertEqual(len(result["added"]), 1)
        self.assertEqual(result["rawSnapshots"]["before"]["sha256"], raw_before)
        self.assertEqual(result["rawSnapshots"]["after"]["sha256"], raw_after)
        self.assertEqual(hashlib.sha256(Path(before).read_bytes()).hexdigest(),
                         raw_before)

    def test_diff_different_pid_not_comparable(self):
        b = os.path.join(self.tmp.name, "b.json")
        a = os.path.join(self.tmp.name, "a.json")
        out = os.path.join(self.tmp.name, "d.json")
        Path(b).write_text(json.dumps(snap(pid=7)), encoding="utf-8")
        Path(a).write_text(json.dumps(snap(pid=8)), encoding="utf-8")
        sample.diff(b, a, out)
        result = json.loads(Path(out).read_bytes())
        self.assertFalse(result["comparable"])
        self.assertEqual(result["sameRun"], "different")


if __name__ == "__main__":
    unittest.main()
