"""Regression checks for the weight change and held-out map fragments."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import evaluate_allocation as ev
from test_dual_reserve import item, node, plan
from test_route_first import edge


class AllocationReplayTest(unittest.TestCase):
    def test_spring_cost_changes_assignment_only(self):
        paths = set()
        for items, edges, expected, cost, ap in (
            ([item(3), item(4)], [], "M04", .65, 0),
            ([item(4), item(3)], [], "M04", .65, 0),
            ([item(4, keepCost=1.5), item(3)], [], "M03", .75, 1),
            ([item(3), item(4, 0)], [], "M03", .75, 1),
            ([item(4), item(3)], [edge("a", "b")], None, 0, 1),
        ):
            with self.subTest(expected=expected, items=items):
                route = plan(items, node("b", 1, 0), ap=2, edges=edges,
                             huntPolicy=dict(mode="allow"), comboReserve=False)["primary"]
                paths.add((tuple(route["nodes"]), route["score"]))
                step = route["steps"][0]
                self.assertEqual((step["item"], step["movementWeight"], step["cost"]),
                                 (expected, cost, ap))
        self.assertEqual(len(paths), 1)

    def test_historical_holdouts_and_shipped_prices(self):
        obj = json.loads((ROOT / "data/eval/allocation-cases.json").read_bytes())
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            prices, summary, groups = ev.evaluate(obj, Path(folder))
        self.assertEqual({ev.ident(k): v for k, v in prices.items()}, ev.move.WEIGHTS)
        self.assertEqual(len(groups), 9)
        self.assertTrue(all(g["训练选择"] == "重弹簧 0.65" for g in groups))
        main = next(r for r in summary if r["口径"].startswith("主评估："))
        self.assertEqual([main[k] for k in ("样本", "原命中", "留出命中", "改对", "改错")],
                         [146, 121, 128, 14, 7])
        reserve = next(r for r in summary if r["口径"].startswith("开启五层预留，原主"))
        self.assertEqual((reserve["样本"], reserve["原命中"], reserve["留出命中"]),
                         (146, 105, 111))
        rows = [r for r in obj["rows"] if r["group"] == "E" and r["seq"] in (5, 6)]
        self.assertEqual(ev.run_assignment(rows, ev.BASE), (3, 3))
        self.assertEqual(ev.run_assignment(rows, None), (4, 3))

    def test_never_refill_from_future_frames(self):
        row = dict(group="X", seq=1, actual=3, walk=0, stock={"3": 1}, dx=1, dy=0,
                   layer=2, target="combat_normal", ap=3)
        later = dict(row, seq=2, stock={"3": 5})
        self.assertIsNone(ev.replay([row, later]))
        self.assertEqual(ev.run_assignment([dict(row, stock={"3": 2}), later], None), (3, 3))
