import copy
import importlib.util
import pathlib
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("quick_find", ROOT / "provision" / "quick_find.py")
quick_find = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quick_find)


class QuickFindTests(unittest.TestCase):
    def setUp(self):
        self.view = {
            "savedqueryid": "quick-find",
            "fetchxml": '<fetch distinct="true"><entity name="opportunity"><attribute name="name" />'
                        '<order attribute="estimatedvalue" descending="true" />'
                        '<filter type="and"><condition attribute="statecode" operator="eq" value="0" /></filter>'
                        '<filter type="or" isquickfindfields="1"><condition attribute="name" operator="like" value="{0}" />'
                        '<condition attribute="custom_reference" operator="like" value="{0}" /></filter></entity></fetch>',
            "layoutxml": '<grid jump="name"><row name="result" id="opportunityid">'
                         '<cell name="name" width="300" /><cell name="custom_reference" width="190" /></row></grid>'
        }

    def test_restores_search_and_display_without_replacing_customizations(self):
        before = copy.deepcopy(self.view)
        patch = quick_find.quick_find_patch(self.view)
        self.assertEqual(self.view, before)
        fetch, layout = ET.fromstring(patch["fetchxml"]), ET.fromstring(patch["layoutxml"])
        self.assertEqual(fetch.get("distinct"), "true")
        self.assertIsNotNone(fetch.find(".//order[@attribute='estimatedvalue'][@descending='true']"))
        self.assertIsNotNone(fetch.find(".//condition[@attribute='statecode'][@value='0']"))
        self.assertIsNotNone(fetch.find(".//condition[@attribute='custom_reference']"))
        self.assertIsNotNone(fetch.find(".//filter[@isquickfindfields='1']/condition[@attribute='lam_oppid'][@value='{0}']"))
        self.assertEqual([(c.get("name"), c.get("width")) for c in layout.findall("./row/cell")],
                         [("name", "300"), ("lam_oppid", "140"), ("custom_reference", "190")])
        self.assertEqual(quick_find.quick_find_patch({**self.view, **patch}), {})

    def test_preserves_managed_fetchxml_when_search_and_display_are_already_protected(self):
        patch = quick_find.quick_find_patch(self.view)
        protected = {**self.view, **patch}
        protected["layoutxml"] = protected["layoutxml"].replace('width="140"', 'width="215"')
        repair = quick_find.quick_find_patch(protected)
        self.assertEqual(repair, {})
        self.assertEqual(len(ET.fromstring(protected["fetchxml"]).findall(".//condition[@attribute='lam_oppid']")), 1)

    def test_restores_only_layout_when_the_managed_find_condition_already_exists(self):
        self.view["fetchxml"] = quick_find.quick_find_patch(self.view)["fetchxml"]
        repair = quick_find.quick_find_patch(self.view)
        self.assertEqual(list(repair), ["layoutxml"])

    def test_rejects_an_ambiguous_search_filter_instead_of_changing_search_semantics(self):
        self.view["fetchxml"] = self.view["fetchxml"].replace('type="or"', 'type="and"')
        with self.assertRaisesRegex(ValueError, "one OR search filter"):
            quick_find.quick_find_patch(self.view)

    def test_apply_targets_only_quick_find_and_is_idempotent(self):
        calls = []
        view = self.view
        pending = {}

        class Api:
            def call(self, method, path, body=None, solution=True):
                calls.append((method, path, body))
                if method == "GET":
                    self_test.assertIn("returnedtypecode eq 'opportunity' and querytype eq 4", path)
                    return {"value": [copy.deepcopy(view)]}
                if method == "PATCH":
                    self_test.assertEqual(path, "savedqueries(quick-find)")
                    if "fetchxml" in body:
                        self_test.assertIsNotNone(ET.fromstring(view["layoutxml"]).find(".//cell[@name='lam_oppid']"))
                    pending.update(body)
                if method == "POST":
                    view.update(pending)
                    pending.clear()

        self_test = self
        self.assertTrue(quick_find.apply_quick_find(Api()))
        self.assertFalse(quick_find.apply_quick_find(Api()))
        self.assertEqual([method for method, _, _ in calls if method != "GET"], ["PATCH", "POST", "PATCH", "POST"])

    def test_rechecks_published_layout_before_trying_to_update_generated_fetchxml(self):
        complete = {**self.view, **quick_find.quick_find_patch(self.view)}
        calls = []
        view = self.view

        class Api:
            def call(self, method, path, body=None, solution=True):
                calls.append((method, body))
                if method == "GET":
                    return {"value": [copy.deepcopy(view)]}
                if method == "POST":
                    view.update(complete)

        self.assertTrue(quick_find.apply_quick_find(Api()))
        writes = [body for method, body in calls if method == "PATCH"]
        self.assertEqual(writes, [{"layoutxml": complete["layoutxml"]}])


if __name__ == "__main__":
    unittest.main()
