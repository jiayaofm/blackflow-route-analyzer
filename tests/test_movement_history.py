"""Offline context ranking. Tests always use synthetic rows or an isolated ledger."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import history_db as db
import movement_history as mh
import server
from test_movement_rules import item, node
from tools.evaluate_movement_history import test_fold as score_fold


ENGINE = item(3, 2)["id"]


def state():
    return dict(schemaVersion=2, layer=5, ap=2, current="a", currentConfirmed=True,
                goal={"requireExit":False}, nodes=[node("a",0,0), node("b",1,0,"lose_and_gain"),
                node("c",1,1,"combat_elite")], edges=[], movementItems=[item(3,2)],
                difficulty=16, squadId="civilization", useHistory=True)


def row(i, l=5, target="combat_elite", **kw):
    return mh.Move(str(i), i, ENGINE, target, l, False, **kw)


class TestHistoryModel(unittest.TestCase):
    def test_sample_sizes_ignore_run_renaming(self):
        from dataclasses import replace
        from tools.evaluate_movement_history import evaluate
        rows = [row(i, target="combat_elite" if i < 3 else "destiny_point") for i in range(8)]
        renamed = [replace(r, run=str((int(r.run) * 3 + 5) % 8)) for r in reversed(rows)]
        def outcomes(data):
            return [p[1:] for p in evaluate(data, "full", sizes=3, repeats=5)]
        self.assertEqual(outcomes(rows), outcomes(renamed))

    def test_scopes_and_insufficient_runs(self):
        rows = [row(0) for _ in range(25)] + [row(1)]
        self.assertFalse(mh.Model(rows).predict(row(2))["matched"])
        self.assertEqual(len(mh.Model(rows, True).rows), 0)
        rows += [row(i, 3) for i in range(2, 8)]
        self.assertEqual(mh.Model(rows).predict(row(9))["criteria"], ["同加工品"])

    def test_floor_and_detail_backoff(self):
        model = mh.Model([row(i, ap=2, cash=0, sand="αβ", remaining=3, goal="e2") for i in range(10)])
        p = model.predict(row(20, ap=1, cash=0, sand="αβ", remaining=2, goal="e2"))
        self.assertEqual(len(p["criteria"]), 7)
        self.assertIn("余额 <15", p["criteria"])
        self.assertEqual(len(model.predict(row(20, ap=6))["criteria"]), 2)
        self.assertEqual(len(model.predict(row(20))["criteria"]), 2)

    def test_zero_missing_and_stale_marks(self):
        x = state()
        x.update(endingMarks={"layer":4,"alpha":True,"beta":True},
                 resource={"originium":0,"originiumKnown":False})
        features = mh.state_features(x, ENGINE)
        self.assertIsNone(features["sand"])
        self.assertIsNone(features["cash"])
        x["endingMarks"]["layer"] = 5
        x["resource"]["originiumKnown"] = True
        self.assertEqual(mh.state_features(x, ENGINE)["sand"], "αβ")
        self.assertEqual(mh.state_features(x, ENGINE)["cash"], 0)

    def test_display_uses_the_same_backoff_order_as_evaluation(self):
        rows = [row(i) for i in range(5)]
        rows += [row(i, 4, "random_event") for i in range(6, 12)]
        rows += [row(13, 4, "lose_and_gain"), mh.Move("other", 14, "other_item", "shop_green", 5, False)]
        model = mh.Model(rows)
        advice = mh.Advice(model, state(), {}, {})
        view = advice.details(ENGINE)
        order = model.predict(row(17, ap=2, remaining=2))["order"]
        self.assertEqual([t["type"] for t in view["top"]], order[:3])
        self.assertEqual(view["top"][1]["count"], 0)
        self.assertEqual(view["top"][1]["runs"], 0)
        self.assertEqual(view["population"], 6)
        self.assertEqual(view["top"][0]["baseline"], 5)

    def test_no_training_leakage(self):
        with self.assertRaises(ValueError):
            list(score_fold([row(1)], [row(1)], "full"))
        p = list(score_fold([row(i) for i in range(5)], [row(8, target="unseen")], "full"))
        self.assertFalse(p[0][2])

    def test_real_server_tie_and_switch(self):
        st = state()
        model = mh.Model([row(i) for i in range(5)] +
                         [row(1,target="lose_and_gain"), row(2,target="lose_and_gain")])
        with patch.object(mh, "model_for", return_value=model):
            a = server.handle_plan(dict(state=dict(st, useHistory=False)))
            b = server.handle_plan(dict(state=st))
            self.assertEqual(a["primary"]["nodes"], ["a","b","c"])
            self.assertEqual(b["primary"]["nodes"], ["a","c","b"])
            self.assertEqual(a["primary"]["score"], b["primary"]["score"])
            self.assertTrue(b["primary"]["history"]["changed"])
            self.assertEqual(b["primary"]["history"]["target"]["count"], 5)
            self.assertNotIn("history", a["primary"])
            self.assertEqual(b["next"][0]["nodeId"], "c")
            self.assertEqual(b["primary"]["nodes"], b["routes"][0]["nodes"])

    def test_higher_score_still_wins(self):
        st = dict(state(), ap=1)
        model = mh.Model([row(i,target="lose_and_gain") for i in range(8)] + [row(1),row(2)])
        with patch.object(mh, "model_for", return_value=model):
            result = server.handle_plan(dict(state=st))
            self.assertEqual(result["primary"]["nodes"], ["a","c"])
            self.assertFalse(result["primary"]["history"]["changed"])

    def test_ineligible_steps_have_no_rank(self):
        st = state()
        advice = mh.Advice(mh.Model([row(i) for i in range(6)]), st, {}, {})
        c = dict(routeClass="legal", steps=[dict(mode="item",itemId=ENGINE,node="c")])
        nodes = {"c":st["nodes"][-1]}
        self.assertIsNotNone(advice.rank(c,nodes))
        for k in ("conditional","exploration","infeasible"):
            self.assertIsNone(advice.rank(dict(c,routeClass=k),nodes))
        for change in (dict(revealed=False),dict(confirmed=False),dict(completed=True),
                       dict(knowledgeReason="game-fog"),dict(type="unknown_fierce")):
            self.assertIsNone(advice.rank(c,{"c":dict(nodes["c"],**change)}))

    def test_missing_ledger_never_creates_one(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"DB",Path(tmp)/"x.db"):
            self.assertIsNone(mh.prepare(state()))
            self.assertFalse(db.DB.exists())

    def test_only_manual_confirmed_item_choices_and_no_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"DB",Path(tmp)/"x.db"):
            st = dict(state(), resource={"originium":0,"originiumKnown":True},
                      endingMarks={"layer":5,"alpha":True,"beta":True})
            key = db.record(dict(action="save",run="test",state=st))["key"]
            self.assertFalse(any(r.manual for r in mh.prepare(st).model.rows))
            req = dict(action="actual",node="c",key=key,mode="item",itemId=ENGINE,nextAp=0)
            db.record(req)
            db.record(dict(req,nextAp=3))
            rows = [r for r in mh.prepare(st).model.rows if r.manual]
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0].target,rows[0].ap,rows[0].cash,rows[0].sand),
                             ("combat_elite",2,0,"αβ"))
            db.record(dict(req,mode="move"))
            self.assertFalse(any(r.manual for r in mh.prepare(st).model.rows))


if __name__=="__main__":
    unittest.main()
