import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import memory_inventory as inv  # noqa: E402


def snap(uid=""):
    return {
        "status": "ok", "pid": 7, "capturedAt": "2026-01-01T00:00:00Z",
        "process": {"startedAt": "2026-01-01T00:00:00Z"},
        "identity": {"theme": {"value": "rogue_6"}, "uid": {"value": uid}},
        "entries": [
            {"key": "r_1", "id": "id1", "count": 1, "layer": 0, "used": False,
             "ts": 1, "kind": "collectible"},
            {"key": "r_2", "id": "id2", "count": 1, "layer": 0, "used": False,
             "ts": 2, "kind": "collectible"},
            {"key": "r_3", "id": "band1", "count": 1, "layer": 0, "used": False,
             "ts": 3, "kind": "band"},
        ],
    }


def item(ident, cls="RoguelikeGameItemData", name="名称", desc="描述"):
    return {
        "class": {"value": cls},
        "sourceSlots": {
            "rawId": {"string": {"ok": True, "value": ident}},
            "rawNameCandidate": {"string": {"ok": True, "value": name}},
            "rawUsageCandidate": {"string": {"ok": True, "value": desc}},
        },
    }


def names(mapping):
    return {"query": {"topic": "rogue_6", "items": mapping}, "chainStable": True,
            "before": {"process": {"pid": 7, "startedAt": "2026-01-01T00:00:00Z"},
                       "module": {"base": "0x1000"}},
            "after": {"process": {"pid": 7, "startedAt": "2026-01-01T00:00:00Z"},
                      "module": {"base": "0x1000"}}}


class InventoryFormalTest(unittest.TestCase):
    def test_complete_output(self):
        out = inv.build(snap(), names({"id1": item("id1"), "id2": item("id2")}),
                        "v706", "zh-CN")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["counts"]["collectibles"], 2)
        self.assertEqual(out["counts"]["namesOk"], 2)
        self.assertEqual(out["entries"][0]["rawDescription"]["semantics"], "background-text")
        self.assertEqual(out["entries"][0]["mechanicalEffects"]["status"], "unknown")
        self.assertEqual(out["runIdentity"]["status"], "unknown")
        self.assertIn("rogue_6:id1:v706:zh-CN",
                      json.dumps(out, ensure_ascii=False))

    def test_unknown_type_retains_inventory(self):
        out = inv.build(snap(), names({"id1": item("id1", "UnexpectedType")}),
                        "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["inventoryStatus"], "ok")
        self.assertEqual(out["counts"]["collectibles"], 2)
        self.assertEqual(out["entries"][0]["nameStatus"], "unknown")
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertIsNone(out["entries"][0]["rawDescription"]["value"])

    def test_missing_identity_cannot_be_ok(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["before"] = {}
        n["after"] = {}
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertNotEqual(out["status"], "ok")
        self.assertFalse(out["identityStable"])
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertFalse(inv._cache_formal(out)["names"]["id1"]["available"])

    def test_theme_mismatch_clears_names(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["query"]["topic"] = "rogue_5"
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertFalse(out["themeMatch"])
        self.assertNotEqual(out["status"], "ok")
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_source_meta_theme_mismatch_clears_names(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["sourceMeta"] = {"snapshotTheme": "rogue_5"}
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertFalse(out["themeMatch"])
        self.assertFalse(out["sourceValid"])
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertFalse(inv._cache_formal(out)["names"]["id1"]["available"])

    def test_chain_unstable_clears_names_and_cache(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["chainStable"] = False
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertFalse(out["chainStable"])
        self.assertFalse(out["sourceValid"])
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertFalse(inv._cache_formal(out)["names"]["id1"]["available"])

    def test_failed_item_not_available_in_cache(self):
        bad = item("id1")
        bad["sourceSlots"]["rawNameCandidate"]["string"] = {"ok": False, "value": "不应出现"}
        out = inv.build(snap(), names({"id1": bad}), "v706", "zh-CN")
        cache = inv._cache_formal(out)
        self.assertFalse(cache["names"]["id1"]["available"])
        self.assertIsNone(cache["names"]["id1"]["name"])

    def test_decode_false_with_value_is_not_ok(self):
        bad = item("id1")
        bad["sourceSlots"]["rawNameCandidate"]["string"] = {"ok": False,
                                                            "value": "不应出现"}
        out = inv.build(snap(), names({"id1": bad}), "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_raw_id_wrong_clears_formal_fields(self):
        wrong = item("id1")
        wrong["sourceSlots"]["rawId"]["string"]["value"] = "WRONG"
        out = inv.build(snap(), names({"id1": wrong}), "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertIsNone(out["entries"][0]["rawDescription"]["value"])

    def test_snapshot_pid_mismatch(self):
        s = snap()
        s["pid"] = 999
        out = inv.build(s, names({"id1": item("id1"), "id2": item("id2")}),
                        "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertFalse(out["identityStable"])
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_empty_string_identity_is_invalid(self):
        s = snap()
        s["process"]["startedAt"] = ""
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["query"]["topic"] = "rogue_6"
        for key in ("before", "after"):
            n[key]["process"]["startedAt"] = ""
            n[key]["module"]["base"] = ""
        out = inv.build(s, n)
        self.assertEqual(out["status"], "partial")
        self.assertFalse(out["identityStable"])
        self.assertFalse(out["sourceValid"])
        self.assertIsNone(out["entries"][0]["name"]["value"])
        self.assertFalse(inv._cache_formal(out)["names"]["id1"]["available"])

    def test_zero_module_base_is_invalid(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["before"]["module"]["base"] = "0x0"
        n["after"]["module"]["base"] = "0x0"
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertFalse(out["identityStable"])
        self.assertNotEqual(out["status"], "ok")

    def test_whitespace_started_at_is_invalid(self):
        n = names({"id1": item("id1"), "id2": item("id2")})
        n["before"]["process"]["startedAt"] = "   "
        n["after"]["process"]["startedAt"] = "   "
        out = inv.build(snap(), n, "v706", "zh-CN")
        self.assertFalse(out["identityStable"])

    def test_empty_name_is_not_success(self):
        bad = item("id1", name="")
        out = inv.build(snap(), names({"id1": bad}), "v706", "zh-CN")
        self.assertEqual(out["entries"][0]["nameStatus"], "unknown")
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_empty_description_is_still_valid(self):
        ok = item("id1", name="合法名称", desc="")
        out = inv.build(snap(), names({"id1": ok, "id2": item("id2")}),
                        "v706", "zh-CN")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["entries"][0]["rawDescription"]["value"], "")

    def test_unknown_version_has_no_valid_cache(self):
        out = inv.build(snap(), names({"id1": item("id1"), "id2": item("id2")}),
                        None, "zh-CN")
        self.assertIsNone(out["dataVersion"])
        self.assertEqual(out["cacheScope"], "queried-items")
        self.assertTrue(out["cacheAllowed"])
        self.assertTrue(inv._cache_formal(out)["names"]["id1"]["available"])

    def test_table_content_version(self):
        a = inv.derive_table_version([{"id": "x", "name": {"value": "A"}}])
        b = inv.derive_table_version([{"id": "x", "name": {"value": "B"}}])
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("item-dict-"))

    def test_failed_values_are_not_exposed(self):
        bad = item("id1")
        bad["sourceSlots"]["rawNameCandidate"]["string"] = {"ok": False, "value": "不应出现"}
        out = inv.build(snap(), names({"id1": bad}), "v706", "zh-CN")
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_data_version_changes_with_content(self):
        a = inv.derive_data_version(inv._name_records(
            names({"id1": item("id1", name="A")})))
        b = inv.derive_data_version(inv._name_records(
            names({"id1": item("id1", name="B")})))
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("item-dict-"))

    def test_id_mismatch_retains_inventory(self):
        out = inv.build(snap(), names({"id1": item("other")}), "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["counts"]["collectibles"], 2)
        self.assertEqual(out["entries"][0]["idMatch"], False)
        self.assertIsNone(out["entries"][0]["name"]["value"])

    def test_partial_decode_retains_inventory(self):
        bad = item("id1")
        bad["sourceSlots"]["rawNameCandidate"]["string"] = {"ok": False, "value": None}
        out = inv.build(snap(), names({"id1": bad}), "v706", "zh-CN")
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["entries"][0]["nameStatus"], "unknown")

    def test_cache_has_no_heap_addresses(self):
        out = inv.build(snap(), names({"id1": item("id1"), "id2": item("id2")}),
                        "v706", "zh-CN")
        cache = inv._cache_formal(out)
        text = json.dumps(cache, ensure_ascii=False)
        self.assertNotIn("0x", text)
        self.assertEqual(cache["theme"], "rogue_6")
        self.assertEqual(cache["dataVersion"], "v706")
        self.assertEqual(cache["language"], "zh-CN")


if __name__ == "__main__":
    unittest.main()
