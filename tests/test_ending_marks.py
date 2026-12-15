"""Offline ending markers on two disconnected, fully specified map components."""
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]
from memory_map import map_candidate
from memory_run import Reader
from memory_sync import format_snapshot
from test_node_markers import AttachFixture
from test_dual_reserve import item, node, plan

STORY, STORY_HIDDEN = 0x8000, 0x10000
PUZZLE = "rogue_6_bubble_03"


def relics(*numbers):
    return [dict(id=f"rogue_6_relic_final_{n}", key=f"r_{i}", count=1,
                 layer=2, used=False) for i, n in enumerate(numbers)]


def board(layer=5):
    # 4 x 3 mainland (including an exit), empty column, 3 x 3 island.
    cells = {(x, y) for x in range(8) if x != 4 for y in range(3)}
    types = {100: STORY_HIDDEN, 102: STORY_HIDDEN, 201: STORY_HIDDEN,
             302: 0x800000, 701: STORY}
    rows = []
    for x, y in sorted(cells):
        key = x * 100 + y
        links = [[a, b] for a, b in ((x-1, y), (x+1, y), (x, y-1), (x, y+1))
                 if (a, b) in cells]
        rows.append(dict(key=key, xy=[x, y], lines=links, shown=True, visibility=0,
                         state=0, type=types.get(key, 0x10000000), sub=0,
                         attach=[PUZZLE] if key == 100 else [], roamer=False))
    return dict(zone=999+layer, zoneId=f"zone_{layer}", ap=7, cursor=[0, 0], nodes=rows)


def row(raw, key):
    return next(n for n in raw["nodes"] if n["key"] == key)


def marks(raw, *numbers):
    return map_candidate(raw, 16, relics(*numbers))["endingMarks"]


class EndingMarksTest(unittest.TestCase):
    def test_island_first_then_marked_entrance_after_pact(self):
        raw = board()
        raw["nodes"].reverse()
        m = marks(raw, 1, 2, 7)
        self.assertEqual((m["entry"], m["fourth"], m["target"]), ("m100", "m701", "m701"))
        self.assertEqual((m["alpha"], m["beta"], m["prayer"], m["pact"]),
                         (True, True, True, False))
        for inventory in ((1, 2, 8), (1, 2, 7, 8)):
            with self.subTest(inventory=inventory):
                m = marks(raw, *inventory)
                self.assertIs(m["pact"], True)
                self.assertEqual((m["entry"], m["fourth"], m["target"]), ("m100", None, "m100"))

    def test_missing_inventory_differs_from_empty_inventory(self):
        raw = board()
        missing = map_candidate(raw, 16)["endingMarks"]
        empty = marks(raw)
        for flag in ("alpha", "beta", "prayer", "pact"):
            self.assertIsNone(missing[flag])
            self.assertIs(empty[flag], False)
        for m in (missing, empty):
            self.assertEqual((m["entry"], m["fourth"], m["target"]), ("m100", None, "m100"))

    def test_both_story_types_accept_unique_marker_without_double_sand_table(self):
        for kind in (STORY, STORY_HIDDEN):
            with self.subTest(kind=kind):
                raw = board()
                row(raw, 100)["type"] = kind
                m = marks(raw, 2)
                self.assertIs(m["alpha"], False)
                self.assertIs(m["beta"], True)
                self.assertEqual((m["entry"], m["target"]), ("m100", "m100"))

    def test_double_sand_table_does_not_identify_a_node(self):
        for attached in (None, [], ["rogue_6_bubble_02"]):
            with self.subTest(attached=attached):
                raw = board()
                row(raw, 100)["attach"] = attached
                m = marks(raw, 1, 2)
                self.assertIsNone(m["entry"])
                self.assertIsNone(m["target"])

    def test_conflicting_entrances_do_not_select_first_match(self):
        raw = board()
        row(raw, 201).update(type=STORY_HIDDEN, attach=[PUZZLE])
        m = marks(raw, 1, 2)
        self.assertIsNone(m["entry"])
        self.assertIsNone(m["target"])

    def test_entrance_requires_visible_destiny_node(self):
        for change in (dict(shown=False), dict(visibility=1), dict(type=0x20)):
            with self.subTest(change=change):
                raw = board()
                row(raw, 100).update(change)
                m = marks(raw, 1, 2)
                self.assertIsNone(m["entry"])
                self.assertIsNone(m["target"])

    def test_island_requires_unique_visible_story(self):
        for key, change in ((701, dict(shown=False)), (701, dict(visibility=1)),
                            (701, dict(type=STORY_HIDDEN)), (601, dict(type=STORY))):
            with self.subTest(key=key, change=change):
                raw = board()
                row(raw, key).update(change)
                self.assertIsNone(marks(raw, 7)["fourth"])

    def test_mainland_story_cannot_replace_missing_island_story(self):
        raw = board()
        row(raw, 701)["type"] = 0x20
        row(raw, 202)["type"] = STORY
        self.assertIsNone(marks(raw, 7)["fourth"])

    def test_no_island_when_components_are_linked(self):
        raw = board()
        row(raw, 301)["lines"].append([5, 1])
        row(raw, 501)["lines"].append([3, 1])
        self.assertIsNone(marks(raw, 7)["fourth"])

    def test_floor_limits_and_no_early_auto_target(self):
        for layer in (1, 2, 3, 4, 6):
            with self.subTest(layer=layer):
                m = marks(board(layer), 1, 2, 7)
                self.assertIsNone(m["entry"])
                self.assertEqual(m["fourth"], "m701" if layer in (3, 4) else None)
                self.assertIsNone(m["target"])

    def test_attachment_reader_separates_clue_from_puzzle(self):
        clue = "rogue_6_bubble_02"
        f = AttachFixture([clue, PUZZLE, PUZZLE, "rogue_6_bubble_04"])
        read = Reader(f, None, 0).visible_attachments
        self.assertEqual(read(f.node), [])
        self.assertEqual(read(f.node, encounter=True), [clue])
        self.assertEqual(read(f.node, story=True), [PUZZLE])

    def test_snapshot_uses_only_successfully_read_inventory(self):
        snapshot = dict(theme="rogue_6", grade=16, status="partial",
                        map=dict(status="ok", value=board()),
                        relics=dict(status="ok", value=relics(7)))
        m = format_snapshot(snapshot)["map"]["endingMarks"]
        self.assertEqual(m["target"], "m701")
        snapshot["relics"]["status"] = "unknown"
        m = format_snapshot(snapshot)["map"]["endingMarks"]
        self.assertIsNone(m["prayer"])
        self.assertIsNone(m["fourth"])
        self.assertEqual(m["entry"], "m100")
        snapshot["relics"] = ["invalid"]
        self.assertEqual(format_snapshot(snapshot)["map"]["endingMarks"]["entry"], "m100")


    def test_island_not_resolved_or_already_reached_keeps_entry_on_hold(self):
        for change in ("fog", "completed", "current", "broken"):
            raw = board()
            if change == "fog":
                row(raw, 701)["visibility"] = 1
            elif change == "completed":
                row(raw, 701)["state"] = 2
            elif change == "current":
                raw["cursor"] = [7, 1]
            else:
                row(raw, 701)["lines"] = []
            m = marks(raw, 1, 2, 7)
            self.assertEqual(m["entry"], "m100")
            self.assertIsNone(m["target"])

    def test_inactive_relics_and_corrupt_attachment_are_not_evidence(self):
        raw = board()
        stock = relics(1, 2, 7, 8)
        stock[0]["used"] = True
        stock[1]["count"] = 0
        stock[3]["used"] = True
        row(raw, 100)["attach"] = [None, PUZZLE]
        m = map_candidate(raw, 16, stock)["endingMarks"]
        self.assertEqual((m["alpha"], m["beta"], m["pact"]), (False, False, False))
        self.assertEqual((m["target"], m["entry"]), ("m701", None))


class EndingRouteTest(unittest.TestCase):
    def setUp(self):
        self.pre = node("m701", 7, 1, "destiny_point", ending4Prelude=True)
        self.entry = node("m100", 1, 0, "destiny_point", ending2Entry=True)
        self.fake = node("m201", 2, 1, "destiny_point")
        self.prayer = marks(board(), 1, 2, 7)
        self.pact = marks(board(), 1, 2, 8)

    def test_auto_wins_over_old_manual_and_stops_at_each_event(self):
        for mark, expected, kind in [(self.prayer, "m701", "fourth"), (self.pact, "m100", "entry")]:
            r = plan([item(11, 2)], self.entry, self.fake, self.pre, layer=5,
                     endingLanding="m201", endingMarks=mark, ap=5)
            self.assertEqual(r["mobilityReserve"]["automatic"], kind)
            self.assertEqual(r["primary"]["nodes"], ["a", expected])
            self.assertNotIn("m201", r["flight"]["items"][0]["currentTargets"])
            for route in r["routes"]:
                self.assertNotIn("m201", route["nodes"])
                if expected in route["nodes"]:
                    self.assertEqual(route["nodes"][-1], expected)

    def test_last_flight_scope_and_preference_to_save_a_second_charge(self):
        for code, can_reach in [(8, True), (9, True), (11, True), (14, False)]:
            r = plan([item(code)], self.pre, layer=5, endingMarks=self.prayer)
            self.assertEqual(bool(r["primary"]), can_reach)
        r = plan([item(11, 2)], self.pre, self.entry, node("rich", 4, 2),
                 layer=5, endingMarks=self.prayer, ap=3)
        self.assertEqual(r["primary"]["nodes"], ["a", "m701"])
        self.assertEqual(r["primary"]["carry"]["big"], 1)

    def test_invalid_or_stale_auto_marker_does_not_release_final_flight(self):
        for changed in (dict(source="manual"), dict(ending4Prelude=False), dict(completed=True),
                        dict(type="shop_green"), dict(revealed=False), dict(confirmed=False),
                        dict(completionStatus="unknown")):
            r = plan([item(11)], dict(self.pre, **changed), layer=5, endingMarks=self.prayer)
            self.assertIsNone(r["mobilityReserve"]["landing"])
            self.assertIsNone(r["primary"])
        r = plan([item(11)], self.pre, self.entry, layer=5, endingMarks=dict(self.prayer, target=None),
                 endingLanding="m100")
        self.assertEqual(r["primary"]["nodes"], ["a", "m100"])
        self.assertIsNone(r["mobilityReserve"]["automatic"])

    def test_manual_entry_cannot_be_reached_via_an_unmarked_twin(self):
        pending = dict(self.pact, entry=None, target=None)
        path = [dict(**{"from": a, "to": b}, cells=1, observed=True)
                for a, b in (("a", "m201"), ("m201", "m100"))]
        for choice in (None, "m100"):
            r = plan([item(11)], self.fake, dict(self.entry, ending2Entry=False),
                     layer=5, ap=5, edges=path, endingMarks=pending, endingLanding=choice)
            if not choice:
                self.assertIsNone(r["primary"])
            else:
                self.assertEqual(r["primary"]["nodes"], ["a", choice])
                self.assertTrue(all("m201" not in x["nodes"] for x in r["routes"]))


if __name__ == "__main__":
    unittest.main()
