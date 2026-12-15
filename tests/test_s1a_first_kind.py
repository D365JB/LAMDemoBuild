import ast
import copy
import inspect
import pathlib
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
from seed_ext import s1a


class FirstKindResetTests(unittest.TestCase):
    def setUp(self):
        self.ctx = {"opp": {"23477": "tool-b", "90008": "services-parent", "90006": "stage-parent", "23488": "stage-child"},
                    "quote": {"400160_v1": "tool-quote", "400123_v4": "tool-a"},
                    "qline": {("400160_v1", "1"): "tool-line", ("400123_v4", "1"): "other-line"}}
        self.rows = {
            "quotes": [{"quoteid": "tool-quote", "_opportunityid_value": "tool-b"}],
            "incidents": [{"incidentid": "nsr", "_lam_opportunity_value": "tool-b"}],
            "lam_integrationlogs": [{"lam_integrationlogid": "terms"}],
            "opportunities": [
                {"opportunityid": "deal", "lam_proposalquotes": "Quote 400123_v4; Quote 400124_v2; Quote 400160_v1; Quote 400160_v10",
                 "lam_proposalreleased": "2026-12-15", "lam_dealstatus": 520000002},
                {"opportunityid": "stage-parent", "lam_proposalquotes": "Quote 400160_v10", "lam_gatestatus": "Gate approved"},
            ],
        }
        self.loader = Mock()
        def read(query):
            table = query.split("?")[0]
            if table == "opportunities" and "contains(lam_proposalquotes," not in query:
                return []
            return copy.deepcopy(self.rows.get(table, []))
        self.loader.q.side_effect = read
        self.loader.api.call.side_effect = self.write

    def write(self, method, path, body=None, **kwargs):
        table, rid = path.rstrip(")").split("(")
        pk = {"quotes": "quoteid", "incidents": "incidentid", "lam_integrationlogs": "lam_integrationlogid",
              "opportunities": "opportunityid"}[table]
        if method == "DELETE":
            self.rows[table] = [row for row in self.rows[table] if row[pk] != rid]
        elif method == "PATCH":
            next(row for row in self.rows[table] if row[pk] == rid).update(body)
        else:
            self.fail("Unexpected write: " + method + " " + path)

    def test_reset_removes_only_first_kind_work_and_is_rerunnable_without_recreating_quote(self):
        hierarchy = copy.deepcopy(self.ctx["opp"])
        gate = copy.deepcopy(self.rows["opportunities"][1])
        s1a.reset_first_kind(self.loader, self.ctx)
        s1a.reset_first_kind(self.loader, self.ctx)
        self.assertEqual(self.rows["quotes"], [])
        self.assertEqual(self.rows["incidents"], [])
        self.assertEqual(self.rows["lam_integrationlogs"], [])
        self.assertEqual(self.rows["opportunities"][0]["lam_proposalquotes"], "Quote 400123_v4; Quote 400124_v2; Quote 400160_v10")
        self.assertIsNone(self.rows["opportunities"][0]["lam_proposalreleased"])
        self.assertEqual(self.rows["opportunities"][0]["lam_dealstatus"], 520000002)
        self.assertEqual(self.rows["opportunities"][1], gate)
        self.assertEqual(self.ctx["opp"], hierarchy)
        self.assertEqual(self.ctx["quote"], {"400123_v4": "tool-a"})
        self.assertEqual(self.ctx["qline"], {("400123_v4", "1"): "other-line"})
        paths = [call.args[1] for call in self.loader.api.call.call_args_list]
        self.assertLess(paths.index("incidents(nsr)"), paths.index("quotes(tool-quote)"))

    def test_deletion_and_readback_failures_stop_the_reset(self):
        def deny_delete(method, *args, **kwargs):
            if method == "DELETE":
                raise RuntimeError("Delete denied")
            return self.write(method, *args, **kwargs)
        self.loader.api.call.side_effect = deny_delete
        with self.assertRaisesRegex(RuntimeError, "Delete denied"):
            s1a.reset_first_kind(self.loader, self.ctx)
        self.loader.api.call.side_effect = None
        with self.assertRaisesRegex(RuntimeError, "did not remove"):
            s1a.reset_first_kind(self.loader, self.ctx)

    def test_missing_context_or_foreign_quote_fails_before_any_write(self):
        for ctx in ({"opp": {}}, self.ctx):
            self.rows["quotes"][0]["_opportunityid_value"] = "another-scene"
            with self.assertRaises(RuntimeError):
                s1a.reset_first_kind(self.loader, ctx)
        self.loader.api.call.assert_not_called()

    def test_the_actual_load_reset_section_leaves_quote_creation_in_the_scene(self):
        self.ctx["opp"]["70001"] = "deal"
        self.loader.soft_patch.side_effect = lambda label, table, rid, body: self.write("PATCH", f"{table}({rid})", body)
        statements = ast.parse(inspect.getsource(s1a.load)).body[0].body
        start = next(i for i, node in enumerate(statements) if "demo reset - settings" in ast.unparse(node))
        end = next(i for i in range(start, len(statements)) if ast.unparse(statements[i]).startswith("_stage("))
        module = ast.fix_missing_locations(ast.Module(body=statements[start:end], type_ignores=[]))
        scope = dict(vars(s1a), L=self.loader, ctx=self.ctx, api=self.loader.api)
        exec(compile(module, "<actual s1a reset section>", "exec"), scope)
        self.assertEqual(self.rows["quotes"], [])
        self.assertEqual(self.rows["incidents"], [])
        self.assertNotIn("400160_v1", self.ctx["quote"])
        self.assertEqual(self.rows["opportunities"][0]["lam_proposalquotes"], "Quote 400123_v3; Quote 400124_v2")


if __name__ == "__main__":
    unittest.main()
