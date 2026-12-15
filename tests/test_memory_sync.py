"""Offline replay, including the 2026-12-12 map sample and historical relics."""
import http.client
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import memory_sync as sync
import server


def sample():
    return json.loads(Path(__file__).with_name("memory_sample.json").read_bytes())


class TestSnapshot(unittest.TestCase):
    def test_real_grid(self):
        result = sync.format_snapshot(sample())
        grid = result["map"]
        self.assertEqual((grid["layer"], grid["ap"], grid["difficulty"], grid["current"]), (1, 6, 16, "m1"))
        self.assertEqual(len(grid["nodes"]), 12)
        self.assertEqual(len(grid["edges"]), 13)
        self.assertTrue(all(e["unitCandidate"] and not e["observed"] for e in grid["edges"]))
        self.assertFalse(grid["currentConfirmed"])
        self.assertTrue(all(not n["confirmed"] for n in grid["nodes"]))

    def test_visibility(self):
        data = sample()
        data["map"]["value"]["nodes"][2].update(shown=False, type=2, state=2)
        n = sync.format_snapshot(data)["map"]["nodes"][2]
        self.assertEqual((n["type"], n["completionStatus"], n["label"]), ("unknown", "unknown", None))

    def test_no_auto_one_way(self):
        data = sample()
        data["map"]["value"]["nodes"][0]["lines"] = []
        grid = sync.format_snapshot(data)["map"]
        self.assertEqual(sum(e["unitCandidate"] for e in grid["edges"]), 12)

    def test_map_conflict_preserves_inventory(self):
        data = sample()
        data["map"]["value"]["cursor"] = [777, 777]
        out = sync.format_snapshot(data)
        self.assertNotIn("map", out)
        self.assertEqual(out["status"], "partial")
        self.assertEqual(len(out["goods"]), 2)

    def test_two_instances_not_uses(self):
        out = sync.format_snapshot(sample())
        self.assertEqual([r["name"] for r in out["goods"]], ["种子", "种子"])
        self.assertNotEqual(out["goods"][0]["key"], out["goods"][1]["key"])
        self.assertTrue(all(r["remainingUses"] is None for r in out["goods"]))
        self.assertEqual([r["kind"] for r in out["relics"]], ["band"])

    def test_replay_35_names(self):
        data = sample()
        hist = json.loads((ROOT / "docs/name-batch-result.json.snapshot.json").read_bytes())
        data["relics"]["value"] = hist["entries"]
        out = sync.format_snapshot(data)
        relics = [r for r in out["relics"] if r["kind"] == "relic"]
        self.assertEqual(len(relics), 35)
        self.assertTrue(all(r["name"] for r in relics))

    def test_missing_and_empty_differ(self):
        data = sample()
        data["goods"] = {"status": "unknown"}
        data["relics"]["value"] = []
        out = sync.format_snapshot(data)
        self.assertNotIn("goods", out)
        self.assertEqual(out["relics"], [])

    def test_other_topic(self):
        data = sample()
        data["theme"] = "rogue_4"
        self.assertNotIn("map", sync.format_snapshot(data))

    def test_unknown_and_layer(self):
        data = sample()
        data["relics"]["value"] = [
            dict(key="r_1", id="rogue_6_relic_cargo_2", count=1, layer=2, used=False),
            dict(key="r_2", id="rogue_6_foo", count=1, layer=0, used=False)]
        a,b = sync.format_snapshot(data)["relics"]
        self.assertEqual((a["plannerId"], a["layer"], a["count"]), ("sad_red", 2, 1))
        self.assertEqual((b["kind"], b["name"]), ("unknown", None))

    def test_no_automatic_elevation(self):
        with patch.object(sync, "read_run", return_value=dict(status="unknown", reason="access-denied")), \
                patch.object(sync, "authorized_once") as helper:
            self.assertEqual(sync.sync(False)["reason"], "access-denied")
            helper.assert_not_called()


class TestLocalEndpoint(unittest.TestCase):
    def test_local_only_and_fixed_request(self):
        with server.build_server("127.0.0.1", 0) as srv, patch.object(sync, "read_run", side_effect=sample) as read:
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                host = "127.0.0.1:" + str(srv.server_port)
                for origin, payload, expected in [
                        ("http://localhost:9999", {"consent": True}, 403),
                        ("http://" + host, {"consent": 1}, 400),
                        ("http://" + host, {"consent": False, "pid": 1}, 400),
                        ("http://" + host, {"consent": False}, 200)]:
                    conn = http.client.HTTPConnection(host, timeout=5)
                    conn.request("POST", "/api/memory/snapshot", json.dumps(payload),
                                 {"Origin": origin, "Content-Type": "application/json", "X-Blackflow-Read": "once"})
                    resp = conn.getresponse()
                    res = json.loads(resp.read())
                    conn.close()
                    self.assertEqual(resp.status, expected)
                    if expected == 200:
                        self.assertEqual(res["status"], "ok")
                self.assertEqual(read.call_count, 1)
            finally:
                srv.shutdown()
                t.join(5)


if __name__ == "__main__":
    unittest.main()
