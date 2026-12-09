import ast
import copy
import datetime as dt
import json
import pathlib
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import load_seed
from seed_ext import s1b


def load_functions(path, names, env, assignments=()):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if
             isinstance(n, ast.FunctionDef) and n.name in names or
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in assignments for t in n.targets)]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)


class DealResetTests(unittest.TestCase):
    def setUp(self):
        self.seed = {r["oppid"]: r for r in load_seed.rows("opportunities") if r["oppid"] == "70001"}
        self.records = {oid: {"opportunityid": oid, "lam_oppid": oid, "name": r["name"]}
                        for oid, r in self.seed.items()}
        self.logs = {}
        self.loader = Mock()
        self.loader.api.call.side_effect = self.dv
        self.loader.q.side_effect = self.query
        self.env = {
            "json": json, "dt": dt, "dv": self.dv, "fv": lambda o, key: o.get(key),
            "DEAL_COLS": "", "LOG": {"Completed": 520000004}, "price_band": lambda o: None,
            "approver_email": lambda o: "approver@example.invalid", "new_log": self.new_log,
            "decide_revision": lambda *args: None, "decide_exception": lambda *args: None,
        }
        load_functions(ROOT / "integration" / "lam_integration.py", {
            "mock_sap_getcost", "apply_sap_getcost", "deal_inputs", "rule_fires", "is_results",
            "results_auto", "required_roles", "load_snapshot", "worse_inputs", "effective_inputs",
            "route_deal", "start_next", "complete_approval", "approval_changes",
        }, self.env, ("DEAL", "BETTER", "APPLIES"))
        self.env.update({
            "_s1b_prev_getcost_mock": self.env["mock_sap_getcost"],
            "_s1b_prev_getcost_apply": self.env["apply_sap_getcost"],
            "_s1b_req": lambda log: json.loads(log["lam_request"]),
            "_s1b_opp": lambda oid, *args: copy.deepcopy(self.records.get(oid)),
            "_s1b_primary_quote": lambda oid: {"quoteid": oid, "lam_quoteversionid": "400231_v1"},
            "_s1b_qlines": lambda qid: [{
                "lam_discountpct": 21.6,
                "productid": {"productnumber": "FLEX-HX" if qid == "23458" else "CFG-KGX-L6-6PM"}
            }],
            "_s1b_log": self.new_log, "_s1b_deal_booked": lambda oid: 0,
            "rollup_booked": lambda oid: {}, "_s1b_note": Mock(), "_done": Mock(), "_s1b_fyi": Mock(),
            "S1B_OPP_COLS": "",
        })
        load_functions(ROOT / "integration" / "ext" / "s1b.py", {
            "s1b_join_deal", "_s1b_preview_join", "_s1b_getcost_mock", "_s1b_getcost_apply",
        }, self.env, ("S1B_COSTRATIO",))
        for oid in self.seed:
            load_seed.reset_scene_deal(self.loader, oid, self.seed[oid])
        self.records["23457"] = {
            "opportunityid": "23457", "lam_oppid": "23457", "estimatedvalue": 9800000,
            "_customerid_value": None, "_lam_deal_value": None,
        }

    def query(self, path):
        if path.startswith("lam_integrationlogs?"):
            oid = path.split("_lam_opportunity_value eq ")[1].split(" ")[0]
            return [copy.deepcopy(log) for log in self.logs.values() if log["_lam_opportunity_value"] == oid]
        return []

    def dv(self, method, path, body=None, **kwargs):
        if path.startswith("lam_approvalrules?"):
            return {"value": [
                {"lam_name": name, "lam_dimension": dim, "lam_threshold": threshold,
                 "lam_approverrole": role, "lam_sequence": seq, "lam_appliesto": "Tool"}
                for name, dim, threshold, role, seq in (
                    ("Discount above guardrail", "Discount", 20, "Business development", 1),
                    ("Margin below floor", "Margin", 35, "Financial ADM", 2),
                    ("Deal below $50M - Financial ADM", "Deal Value", 50000000, "Financial ADM", 3),
                )
            ]}
        es, rid = path.split("(", 1)
        rid = rid.split(")", 1)[0]
        rows = self.records if es == "opportunities" else self.logs
        if method == "GET":
            return copy.deepcopy(rows[rid])
        if method == "DELETE":
            del rows[rid]
            return {}
        self.assertEqual(method, "PATCH")
        for key, value in body.items():
            if key.endswith("@odata.bind"):
                rows[rid]["_" + key.removesuffix("@odata.bind") + "_value"] = value.split("(")[1][:-1] if value else None
            else:
                rows[rid][key] = value
        return {}

    def new_log(self, system, operation, links, request, state):
        rid = f"log-{len(self.logs) + 1}"
        self.logs[rid] = {"lam_integrationlogid": rid, "lam_operation": operation,
                          "_lam_opportunity_value": links["lam_opportunity"][1],
                          "lam_request": json.dumps(request), "lam_businessstate": state}
        return rid

    def latest(self, operation):
        return next((rid, log) for rid, log in reversed(list(self.logs.items())) if log["lam_operation"] == operation)

    def approve(self):
        rid, _ = self.latest("RequestApproval")
        self.env["complete_approval"]({"logId": rid, "outcome": "Approve",
                                      "responses": [{"responder": {"displayName": "Test approver"}}]})

    def test_cost_exercise_then_package_change_requests_finance_on_same_deal_without_reset(self):
        fixtures = json.loads((ROOT / "integration" / "mocks.json").read_text())["sap.getcost"]
        _, res = self.env["_s1b_getcost_mock"]({"dealId": "70001", "dealStatus": "Approved"}, fixtures)
        self.env["_s1b_getcost_apply"]({"_lam_opportunity_value": "70001"}, {}, res)
        self.env["route_deal"](*self.latest("SubmitDeal"))
        self.assertEqual(json.loads(self.records["70001"]["lam_approvalsnapshot"])["pending"], ["Financial ADM"])
        self.approve()
        self.assertEqual(self.records["70001"]["lam_costatapproval"], 12400000)

        preview = self.env["_s1b_preview_join"]({"fid": "23457", "deal": "70001"})
        self.assertEqual(preview["margin"], [38.0, 38.33])
        self.assertEqual([r["role"] for r in preview["reapprove"]], ["Financial ADM"])
        self.assertEqual([r["role"] for r in preview["keep"]], ["Business development"])
        self.assertIn("Deal scope (new transaction)", preview["reapprove"][0]["why"])
        self.env["s1b_join_deal"]("join", {"_lam_opportunity_value": "23457",
                                          "lam_request": json.dumps({"deal": "70001"})})
        _, cost_log = self.latest("GetCost")
        req = json.loads(cost_log["lam_request"])
        _, res = self.env["_s1b_getcost_mock"](req, fixtures)
        self.env["_s1b_getcost_apply"](cost_log, req, res)
        self.env["route_deal"](*self.latest("SubmitDeal"))
        self.assertEqual(self.records["70001"]["estimatedvalue"], 29800000)
        self.assertEqual(self.records["70001"]["lam_costsnapshot"], 18378000)
        self.assertEqual(json.loads(self.records["70001"]["lam_approvalsnapshot"])["pending"], ["Financial ADM"])
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["In Approval"])
        self.approve()
        self.records["70012"] = {
            "opportunityid": "70012", "lam_oppid": "70012", "name": "Donor deal", "estimatedvalue": 11000000,
        }
        self.records["23458"] = {
            "opportunityid": "23458", "lam_oppid": "23458", "estimatedvalue": 11000000,
            "_customerid_value": None, "_lam_deal_value": "70012",
        }
        preview = self.env["_s1b_preview_join"]({"fid": "23458", "deal": "70001"})
        self.assertTrue(preview["autoReapprove"])
        self.assertEqual(preview["reapprove"], [])
        self.env["s1b_join_deal"]("move", {"_lam_opportunity_value": "23458",
                                          "lam_request": json.dumps({"deal": "70001"})})
        _, cost_log = self.latest("GetCost")
        req = json.loads(cost_log["lam_request"])
        _, res = self.env["_s1b_getcost_mock"](req, fixtures)
        self.env["_s1b_getcost_apply"](cost_log, req, res)
        self.env["route_deal"](*self.latest("SubmitDeal"))
        self.assertEqual(self.records["70001"]["estimatedvalue"], 40800000)
        self.assertEqual(self.records["70012"]["estimatedvalue"], 0)
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["Approved"])
        self.assertEqual(json.loads(self.records["70001"]["lam_approvalsnapshot"])["pending"], [])
        before = copy.deepcopy(self.records)
        log_count = len(self.logs)
        self.env["s1b_join_deal"]("repeat", {"_lam_opportunity_value": "23457",
                                            "lam_request": json.dumps({"deal": "70001"})})
        self.assertEqual(self.records, before)
        self.assertEqual(len(self.logs), log_count)

    def test_reset_after_run_clears_completed_history_and_restores_baseline_idempotently(self):
        for oid in self.seed:
            self.records[oid].update(estimatedvalue=40800000, lam_costatapproval=24178000,
                                      lam_approvalsnapshot='{"pending":["Treasury"]}',
                                      lam_gatestatus="Approved in previous run", lam_dealdesksummary="Old summary")
            for operation in ("GetCost", "SubmitDeal", "RequestApproval", "Decide"):
                rid = self.new_log("", operation, {"lam_opportunity": ("opportunities", oid)}, {}, "")
                self.logs[rid]["lam_logstatus"] = 520000004
        self.new_log("", "RequestApproval", {"lam_opportunity": ("opportunities", "unrelated")}, {}, "")
        for _ in range(2):
            for oid in self.seed:
                load_seed.reset_scene_deal(self.loader, oid, self.seed[oid])
                deal = self.records[oid]
                self.assertEqual(deal["estimatedvalue"], 20000000)
                self.assertEqual(deal["lam_costatapproval"], 12150000)
                self.assertIsNone(deal["lam_approvalsnapshot"])
                self.assertIsNone(deal["lam_dealdesksummary"])
                self.assertIsNone(deal["lam_gatestatus"])
            self.assertEqual([l["_lam_opportunity_value"] for l in self.logs.values()], ["unrelated"])

    def test_failed_reset_is_not_reported_as_success(self):
        with self.assertRaisesRegex(RuntimeError, "opportunity missing"):
            load_seed.reset_scene_deal(self.loader, None, self.seed["70001"])
        self.loader.api.call.side_effect = RuntimeError("update denied")
        with self.assertRaisesRegex(RuntimeError, "update denied"):
            load_seed.reset_scene_deal(self.loader, "70001", self.seed["70001"])
        def deny_delete(method, *args, **kwargs):
            if method == "DELETE":
                raise RuntimeError("delete denied")
            return self.dv(method, *args, **kwargs)
        self.loader.api.call.side_effect = deny_delete
        self.new_log("", "RequestApproval", {"lam_opportunity": ("opportunities", "70001")}, {}, "")
        with self.assertRaisesRegex(RuntimeError, "delete denied"):
            load_seed.reset_scene_deal(self.loader, "70001", self.seed["70001"])

    def test_package_reset_unlinks_23457_and_returns_23458_to_donor(self):
        loader = Mock()
        ctx = {"opp": {"70001": "70001"}, "acct": {}, "fab": {}}
        loader.upsert.side_effect = lambda *args, **kwargs: args[5]
        loader.nav.return_value = "lam_deal"
        loader.bind.side_effect = lambda body, table, column, entityset, rid: (
            body.update({column + "@odata.bind": f"/{entityset}({rid})"}) if rid else None)
        with patch.object(s1b, "rearm_mdm"), patch.object(s1b, "cleanup"), patch.object(s1b, "restore_batch"), \
             patch.object(s1b, "opp_body", return_value={}), \
             patch.object(s1b.M, "reset_scene_deal", side_effect=RuntimeError("stop after links")):
            with self.assertRaisesRegex(RuntimeError, "stop after links"):
                s1b.load(loader, ctx)
        calls = {c.args[1]: c.args[2] for c in loader.api.call.call_args_list}
        self.assertIsNone(calls["opportunities(23457)"]["lam_deal@odata.bind"])
        self.assertEqual(calls["opportunities(23458)"]["lam_deal@odata.bind"], "/opportunities(70012)")
        loader.api.call.side_effect = RuntimeError("membership denied")
        with patch.object(s1b, "rearm_mdm"), patch.object(s1b, "cleanup"), patch.object(s1b, "restore_batch"), \
             patch.object(s1b, "opp_body", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "membership denied"):
                s1b.load(loader, ctx)


if __name__ == "__main__":
    unittest.main()
