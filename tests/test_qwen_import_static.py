import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class QwenImportStaticTest(unittest.TestCase):
    def test_partial_import_keeps_unmatched_old_and_has_error_feedback(self):
        app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        start = app.index("function applyQwenCandidates()")
        end = app.index("// ------------------------------------------------------------------\n  // 渲染总入口", start)
        body = app[start:end]
        self.assertIn("keepUnmatchedOld: true", body)
        self.assertIn("导入失败：", body)
        self.assertIn("inferCandidateEdges", body)
        self.assertIn("qwen-auto-edges", html)
        self.assertIn("qwen-use-template", html)
        self.assertIn("qwen-template-match", html)
        self.assertIn("qwen-template-select", html)
        self.assertIn("qwen-template-node", html)
        self.assertIn("qwen-template-calibrate", html)
        self.assertIn("qwen-template-confirm", html)
        self.assertIn("qwen-template-overlay", html)
        self.assertIn("/api/templates/match", app)
        self.assertIn("templateReconciliation", app)
        self.assertIn("matchQwenTemplateManual", app)
        self.assertIn("renderQwenTemplateManual", app)
        self.assertIn("qwenImportStillCurrent", app)
        self.assertIn("stale template response discarded", body)
        self.assertIn("btn-auto-edges", html)
        self.assertIn("autoConnectCurrentMap", app)
        self.assertIn("qwen-type", app)
        self.assertIn("qwen-merge", html)
        self.assertIn("qwen-new-map", html)
        self.assertIn("qwen-import-warning", html)
        # 新地图导入不再硬编码 current: null；当前点由单独控件指定
        self.assertIn("pendingManualCurrent", body)
        self.assertIn("currentConfirmed: false", body)
        self.assertIn("qwen-current-node", html)
        self.assertIn("buildManualTemplateNodes", app)
        self.assertIn("manual-anchor", app)
        self.assertIn("state.qwenImportAction = 'new'", app)
        self.assertIn("已作为新地图导入", body)
        self.assertNotIn("|| n.type === 'unknown'", body)
        self.assertIn("reviewedCandidateType(n)", body)
        self.assertIn("reviewedCandidateType(suggestion)", app)
        self.assertIn("existsConfirmed: confirmExists", body)
        self.assertNotIn("未知凶夷", body)
        self.assertNotIn("不自动追加孤立节点", body)

    def test_toast_is_above_qwen_modal(self):
        css = (ROOT / "web" / "style.css").read_text(encoding="utf-8")
        toast = re.search(r"\.toast\s*\{[^}]*z-index:\s*(\d+)", css, re.S)
        modal = re.search(r"\.modal\s*\{[^}]*z-index:\s*(\d+)", css, re.S)
        self.assertIsNotNone(toast)
        self.assertIsNotNone(modal)
        self.assertGreater(int(toast.group(1)), int(modal.group(1)))


if __name__ == "__main__":
    unittest.main()
