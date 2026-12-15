"""Offline cases for the one-click map import."""
import json
import unittest
from pathlib import Path

from memory_map import map_candidate


class QuickReadTest(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(Path(__file__).with_name("memory_visible.json").read_text(encoding="utf8"))
        self.rows = {n["key"]: n for n in self.raw["nodes"]}

    def test_explicit_visibility_only(self):
        result = map_candidate(self.raw, 12)
        self.assertTrue(result["currentVerified"])
        self.assertEqual(sum(n["typeVerified"] for n in result["nodes"]), 7)
        self.assertFalse(result["currentConfirmed"])
        self.assertFalse(any(n["confirmed"] for n in result["nodes"]))
        self.assertFalse(any(e["observed"] for e in result["edges"]))
        for row in self.rows.values():
            row.pop("visibility", None)
        result = map_candidate(self.raw, 12)
        self.assertFalse(result["currentVerified"])
        self.assertFalse(any(n["typeVerified"] for n in result["nodes"]))
        self.assertIsNone(result["memoryStart"])

    def test_moved_cursor_is_not_origin(self):
        self.raw["cursor"] = self.rows[200]["xy"]
        result = map_candidate(self.raw, 12)
        self.assertEqual(result["current"], "m200")
        self.assertEqual(result["memoryStart"], "m201")
        self.assertTrue(result["currentVerified"])
        self.rows[200]["visibility"] = None
        self.assertFalse(map_candidate(self.raw, 12)["currentVerified"])

    def test_incomplete_links(self):
        self.rows[201]["lines"].pop()
        result = map_candidate(self.raw, 12)
        self.assertIsNone(result["memoryStart"])
        self.assertEqual(sum(not e["unitCandidate"] for e in result["edges"]), 1)

    def test_invalid_ap_and_unknown_subtype(self):
        self.raw["ap"] = -1
        self.rows[200]["sub"] = 999
        result = map_candidate(self.raw, 12)
        self.assertFalse(result["currentVerified"])
        self.assertFalse(next(n for n in result["nodes"] if n["id"]=="m200")["typeVerified"])
