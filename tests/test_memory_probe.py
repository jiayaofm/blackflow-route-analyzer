"""Read-only memory feasibility adapter tests: unknown is never zero/empty."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import memory_probe  # noqa: E402


class MemoryProbeTest(unittest.TestCase):
    def test_integrity_rid_mapping(self):
        self.assertEqual(memory_probe._integrity_name(0x2000), "medium")
        self.assertEqual(memory_probe._integrity_name(0x3000), "high")
        self.assertEqual(memory_probe._integrity_name(0x4000), "system")
        self.assertEqual(memory_probe._integrity_name(0x5000), "protected")

    def test_missing_fields_are_unknown_not_zero_or_empty(self):
        fields = memory_probe._unknown_fields("vm-read-denied:5", "t", "v")
        for name, field in fields.items():
            self.assertEqual(field["status"], "unknown", name)
            self.assertIsNone(field["value"], name)
            self.assertEqual(field["reason"], "vm-read-denied:5")

    def test_nonexistent_pid_is_reported_unknown(self):
        result = memory_probe.probe(999999)
        self.assertEqual(result["blockedAt"], "process-query")
        self.assertEqual(result["fields"]["collectibles"]["status"], "unknown")
        self.assertIsNone(result["fields"]["collectibles"]["value"])


if __name__ == "__main__":
    unittest.main()
