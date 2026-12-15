"""Qwen async guard: late response cannot rewrite current candidates."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "tests", "qwen_guard_runner.cjs")
NODE = shutil.which("node")


def valid(pending, token, revision):
    proc = subprocess.run(
        [NODE, RUNNER], input=json.dumps({
            "pending": pending, "currentToken": token, "revision": revision,
        }), capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or "qwen guard runner failed")
    return json.loads(proc.stdout)["valid"]


@unittest.skipUnless(NODE, "需要 node 运行 web/merge.js")
class QwenAsyncGuardTest(unittest.TestCase):
    def test_current_pending_is_valid(self):
        self.assertTrue(valid({"token": 3, "openedRevision": 7}, 3, 7))

    def test_cancelled_or_superseded_response_is_stale(self):
        self.assertFalse(valid({"token": 2, "openedRevision": 7}, 3, 7))
        self.assertFalse(valid(None, 3, 7))

    def test_map_change_invalidates_inflight_response(self):
        self.assertFalse(valid({"token": 3, "openedRevision": 7}, 3, 8))


if __name__ == "__main__":
    unittest.main()
