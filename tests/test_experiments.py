"""The public experiment can be reproduced without the game or a private database."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from experiments import compare
from experiments.rules import rules


class MovementExperiments(unittest.TestCase):
    def test_fixed_split_rejects_run_leakage(self):
        with self.assertRaises(ValueError):
            compare.holdout([{"run": "R01"}], [{"run": "R01"}])

    def test_cohort_requires_exactly_one_label_per_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cohort.csv"
            for second in ("R01,new,1", "R02,original,1", "R01,invalid,1"):
                with self.subTest(row=second):
                    path.write_text("run,batch,finished\nR01,original,1\n" + second, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        compare.read_cohort(path, [{"run": "R01"}])

    def test_export_keeps_reference_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "local-data").mkdir()
            (project / "data").mkdir()
            shutil.copy(compare.ROOT.parent / "data" / "nodes.json", project / "data")
            script = shutil.copy(compare.ROOT / "evaluate.py", project)
            sample = project / "moves.csv"
            sample.write_text("reference", encoding="utf-8")
            con = sqlite3.connect(project / "local-data" / "blackflow.sqlite3")
            try:
                con.executescript("""
                    CREATE TABLE run(id, origin);
                    CREATE TABLE item(id, name);
                    CREATE TABLE movement(run_id, seq, item_id, target_type);
                    INSERT INTO run VALUES ('one','replay'), ('two','settlement');
                    INSERT INTO item VALUES ('x', 'example');
                    INSERT INTO movement VALUES ('one',1,'x','combat_normal'), ('two',1,'x','resident');
                """)
            finally:
                con.close()
            subprocess.run([sys.executable, "-X", "utf8", script, "--export", project],
                           check=True, stdout=subprocess.PIPE)
            self.assertEqual(sample.read_text(encoding="utf-8"), "reference")
            self.assertEqual(len(compare.read_sample(project / "local" / "moves.csv")), 2)
            self.assertTrue((project / "local" / "evaluation.json").is_file())

    def test_reproduce_report_and_verify_test_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            scores = compare.report(output)
            full = json.loads((output / "evaluation.json").read_text(encoding="utf-8"))
            fixed = json.loads((output / "holdout.json").read_text(encoding="utf-8"))

        html = (compare.ROOT / "report.html").read_text(encoding="utf-8")
        data = json.loads(html.split('id="payload">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(len(scores), 9)
        self.assertEqual(data["scores"], scores)
        self.assertEqual(data["rules"], rules())
        self.assertEqual(len(data["rules"]), 124)
        self.assertEqual(len(full["folds"]), 17)
        for fold in full["folds"]:
            self.assertNotIn(fold["run"], fold["train_ids"])
            self.assertEqual(len(fold["train_ids"]), 16)
        rows = compare.read_sample()
        self.assertCountEqual([r["id"] for r in rows], [r["id"] for r in full["records"]])
        self.assertEqual(len(fixed), 378)
        self.assertCountEqual([r["id"] for r in rows if int(r["run"][1:]) >= 8],
                              [r["id"] for r in fixed])
        for label, expected in [(compare.FULL, (436, 160, 224)),
                                (compare.HOLDOUT, (378, 148, 159)),
                                ("去随机与限定落点", (375, 143, 162))]:
            s = scores[label]
            self.assertEqual((s["n"], s["global"]["top3"], s["item"]["top3"]), expected)


if __name__ == "__main__":
    unittest.main()
