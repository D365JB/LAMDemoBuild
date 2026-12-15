import ast
import copy
import concurrent.futures
import datetime as dt
import json
import math
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest.mock import Mock, call, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import load_seed
from seed_ext import s1a, s1b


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
        self.log_sequence = 0
        self.loader = load_seed.Loader(Mock())
        self.loader.api.call.side_effect = self.dv
        self.loader.q = Mock(side_effect=self.query)
        self.env = {
            "json": json, "dt": dt, "dv": self.dv, "fv": lambda o, key: o.get(key),
            "DEAL_COLS": "", "LOG": {"Sent": 520000000, "Acknowledged": 520000001, "Failed": 520000002, "Completed": 520000004},
            "threading": threading, "_q": self.query, "price_band": lambda o: None,
            "approver_email": lambda o: "approver@example.invalid", "new_log": self.new_log,
            "decide_revision": lambda *args: None, "decide_exception": lambda *args: None,
        }
        load_functions(ROOT / "integration" / "lam_integration.py", {
            "mock_sap_getcost", "apply_sap_getcost", "deal_inputs", "rule_fires", "is_results",
            "results_auto", "required_roles", "load_snapshot", "worse_inputs", "effective_inputs",
            "route_deal", "start_next", "complete_approval", "approval_changes",
            "_serialize_deal_action", "active_approval_requests", "approval_context", "decide_in_d365",
            "request_approval",
        }, self.env, ("DEAL", "BETTER", "APPLIES", "_deal_action_lock"))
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
            logs = [copy.deepcopy(log) for log in self.logs.values() if log["_lam_opportunity_value"] == oid]
            if " and lam_name eq '" in path:
                name = path.split(" and lam_name eq '")[1].rsplit("'", 1)[0].replace("''", "'")
                logs = [log for log in logs if log.get("lam_name") == name]
            if "lam_operation eq 'RequestApproval'" in path and " or lam_operation" not in path:
                logs = [log for log in logs if log["lam_operation"] == "RequestApproval"]
            if "lam_logstatus ne 520000004" in path:
                logs = [log for log in logs if log["lam_logstatus"] != 520000004]
            if "$orderby=createdon desc" in path:
                logs.reverse()
            return logs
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
        if method == "POST" and path.startswith("lam_integrationlogs?"):
            oid = body["lam_opportunity@odata.bind"].split("(")[1][:-1]
            rid = self.new_log(body["lam_system"], body["lam_operation"],
                               {"lam_opportunity": ("opportunities", oid)}, json.loads(body["lam_request"]),
                               body["lam_businessstate"])
            self.dv("PATCH", f"lam_integrationlogs({rid})", body)
            return {"lam_integrationlogid": rid}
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
        self.log_sequence += 1
        rid = f"log-{self.log_sequence}"
        self.logs[rid] = {"lam_integrationlogid": rid, "lam_operation": operation,
                          "lam_logstatus": self.env["LOG"]["Sent"],
                          "_lam_opportunity_value": links["lam_opportunity"][1],
                          "lam_request": json.dumps(request), "lam_businessstate": state}
        return rid

    def latest(self, operation):
        return next((rid, log) for rid, log in reversed(list(self.logs.items())) if log["lam_operation"] == operation)

    def approve(self):
        rid, _ = self.latest("RequestApproval")
        self.env["complete_approval"]({"logId": rid, "outcome": "Approve",
                                      "responses": [{"responder": {"displayName": "Test approver"}}]})

    def submit(self, **request):
        rid = self.new_log("Power Automate Approvals", "SubmitDeal",
                           {"lam_opportunity": ("opportunities", "70001")}, request, "")
        self.env["route_deal"](rid, copy.deepcopy(self.logs[rid]))

    def test_scope_approval_survives_repeat_and_concurrent_submissions_without_duplicate_cards(self):
        self.records["70001"].update(estimatedvalue=29800000, lam_costsnapshot=17680000)
        self.submit(scopeAdded=True, reason="Added FID 23457")
        request_id, request = self.latest("RequestApproval")
        self.assertIn("Deal scope (new transaction)", json.loads(request["lam_request"])["changed"])
        self.submit()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.submit(), range(4)))
        self.assertEqual(self.latest("RequestApproval")[0], request_id)
        self.assertEqual(sum(log["lam_operation"] == "RequestApproval" and log["lam_logstatus"] != 520000004
                             for log in self.logs.values()), 1)
        self.assertEqual(json.loads(self.records["70001"]["lam_approvalsnapshot"])["pending"], ["Financial ADM"])
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["In Approval"])
        self.approve()
        approved = copy.deepcopy(self.records["70001"])
        self.approve()
        self.assertEqual(self.records["70001"], approved)
        self.submit()
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["Approved"])

    def test_submit_recovers_legacy_orphan_card_instead_of_auto_approving(self):
        self.records["70001"].update(estimatedvalue=29800000, lam_costsnapshot=17680000)
        self.submit(scopeAdded=True, reason="Added FID 23457")
        rid, log = self.latest("RequestApproval")
        request = json.loads(log["lam_request"])
        request.pop("context")
        log["lam_request"] = json.dumps(request)
        snap = json.loads(self.records["70001"]["lam_approvalsnapshot"])
        snap["pending"] = []
        snap.pop("scopeChange")
        self.records["70001"].update(lam_approvalsnapshot=json.dumps(snap), lam_dealstatus=self.env["DEAL"]["Approved"])
        self.submit()
        self.assertEqual(self.latest("RequestApproval")[0], rid)
        self.assertEqual(json.loads(self.records["70001"]["lam_approvalsnapshot"])["pending"], ["Financial ADM"])
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["In Approval"])

    def test_changed_inputs_reject_old_callback_and_require_a_fresh_approval(self):
        self.records["70001"].update(estimatedvalue=29800000, lam_costsnapshot=17680000)
        self.submit(scopeAdded=True, reason="Added FID 23457")
        old_id, _ = self.latest("RequestApproval")
        previous_finance = json.loads(self.records["70001"]["lam_approvalsnapshot"])["roles"]["Financial ADM"]
        self.records["70001"]["lam_costsnapshot"] = 18500000
        self.assertFalse(self.env["complete_approval"]({"logId": old_id, "outcome": "Approve"}))
        snap = json.loads(self.records["70001"]["lam_approvalsnapshot"])
        self.assertEqual(snap["roles"]["Financial ADM"], previous_finance)
        self.assertEqual(snap["pending"], ["Financial ADM"])
        self.assertEqual(self.logs[old_id]["lam_httpstatus"], 409)
        fresh_id, fresh = self.latest("RequestApproval")
        self.assertNotEqual(fresh_id, old_id)
        self.assertEqual(json.loads(fresh["lam_request"])["inputs"]["Margin"], round((29800000 - 18500000) / 29800000 * 100, 2))
        self.approve()
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["Approved"])
        self.assertEqual(self.records["70001"]["lam_costatapproval"], 18500000)

    def test_changed_scope_supersedes_old_card_and_d365_does_not_claim_its_response_approved(self):
        self.records["70001"].update(estimatedvalue=29800000, lam_costsnapshot=17680000)
        self.submit(scopeAdded=True, reason="Added FID 23457")
        old_id, _ = self.latest("RequestApproval")
        self.submit(scopeAdded=True, reason="Added another transaction with unchanged numeric inputs")
        fresh_id, _ = self.latest("RequestApproval")
        self.assertNotEqual(old_id, fresh_id)
        self.assertEqual(self.logs[old_id]["lam_httpstatus"], 409)
        self.assertFalse(self.env["complete_approval"]({"logId": old_id, "outcome": "Approve"}))
        self.records["70001"]["lam_costsnapshot"] = 18500000
        decide_id = self.new_log("", "Decide", {"lam_opportunity": ("opportunities", "70001")},
                                 {"requestLogId": fresh_id, "outcome": "Approve"}, "")
        self.env["decide_in_d365"](decide_id, self.logs[decide_id])
        self.assertEqual(self.logs[decide_id]["lam_httpstatus"], 409)
        self.assertIn("ignored", self.logs[decide_id]["lam_businessstate"])
        self.assertEqual(self.records["70001"]["lam_dealstatus"], self.env["DEAL"]["In Approval"])

    def test_delayed_flow_response_cannot_reopen_a_completed_or_superseded_request(self):
        self.records["70001"].update(estimatedvalue=29800000, lam_costsnapshot=17680000)
        self.submit(scopeAdded=True, reason="Added FID 23457")
        rid, log = self.latest("RequestApproval")
        self.env.update({"urllib": urllib, "time": time, "MAX_ATTEMPTS": 1,
                         "DV": "https://d365.example.invalid", "PUBLIC_BASE": "https://integration.example.invalid",
                         "KEY": "test-only", "env_value": lambda name: "https://flow.example.invalid"})

        def finish_during_start(*args, **kwargs):
            self.env["complete_approval"]({"logId": rid, "outcome": "Approve"})
            return Mock(status=202, read=lambda: b"{}")

        with patch("urllib.request.urlopen", side_effect=finish_during_start) as send:
            self.env["request_approval"](rid, copy.deepcopy(log))
            self.assertEqual(self.logs[rid]["lam_logstatus"], self.env["LOG"]["Completed"])
            self.assertIn("Approved by", self.logs[rid]["lam_businessstate"])
            send.assert_called_once()
            self.env["request_approval"](rid, copy.deepcopy(log))
            send.assert_called_once()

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

    def test_reset_after_run_replaces_completed_history_with_prior_approvals_idempotently(self):
        for oid in self.seed:
            self.records[oid].update(estimatedvalue=40800000, lam_costatapproval=24178000,
                                      lam_approvalsnapshot='{"pending":["Treasury"],"scopeChange":"old-scope"}',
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
                snapshot = json.loads(deal["lam_approvalsnapshot"])
                self.assertEqual(snapshot["pending"], [])
                self.assertNotIn("scopeChange", snapshot)
                self.assertEqual(snapshot["roles"]["Business development"]["inputs"], {"Discount": 22})
                self.assertEqual(snapshot["roles"]["Financial ADM"]["inputs"], {"Deal Value": 20000000, "Margin": 39.25})
                self.assertEqual(deal["lam_approvalroute"], "Business development -> Financial ADM")
                self.assertIsNone(deal["lam_dealdesksummary"])
                self.assertIn("Previously approved", deal["lam_gatestatus"])
            history = [log for log in self.logs.values() if log["_lam_opportunity_value"] == "70001"]
            self.assertEqual(len(history), 2)
            self.assertEqual({json.loads(log["lam_request"])["role"] for log in history},
                             {"Business development", "Financial ADM"})
            for log in history:
                self.assertEqual(log["lam_system"], 520000013)
                self.assertEqual(log["lam_logstatus"], 520000004)
                self.assertEqual(json.loads(log["lam_response"])["outcome"], "Approve")
                self.assertIn("seeded baseline", log["lam_businessstate"])
            self.assertEqual(len([log for log in self.logs.values() if log["_lam_opportunity_value"] == "unrelated"]), 1)

    def test_history_repair_preserves_current_reapproval_and_proposal_idempotently(self):
        snapshot = json.loads(self.records["70001"]["lam_approvalsnapshot"])
        snapshot["roles"]["Financial ADM"]["inputs"]["Margin"] = 38
        self.records["70001"].update(lam_proposalquotes="saved manifest", lam_bookedvalue=10000000,
                                      lam_costsnapshot=12400000, lam_costatapproval=12400000, lam_margin=38,
                                      lam_approvalsnapshot=json.dumps(snapshot))
        before = copy.deepcopy(self.records["70001"])
        self.logs.clear()
        existing = self.new_log("Power Automate Approvals", "RequestApproval",
                                 {"lam_opportunity": ("opportunities", "70001")},
                                 {"role": "Financial ADM", "inputs": {"Margin": 38}}, "Approved during demo")
        previous_log = copy.deepcopy(self.logs[existing])
        for _ in range(2):
            load_seed.seed_scene_deal_approval_history(self.loader, "70001", self.seed["70001"])
        self.assertEqual(len(self.logs), 3)
        self.assertEqual(self.logs[existing], previous_log)
        self.assertEqual(self.records["70001"], before)

    def test_history_write_failure_is_reported(self):
        self.loader.upsert_where = Mock(return_value=None)
        with self.assertRaisesRegex(RuntimeError, "Could not seed approval history"):
            load_seed.seed_scene_deal_approvals(self.loader, "70001", self.seed["70001"])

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


class ChangeOrderTests(unittest.TestCase):
    def setUp(self):
        self.booking = {"lam_ponumber": "4500098780", "lam_bookingstatus": 520000004,
                        "_lam_quote_value": "quote-v3", "_lam_account_value": "customer",
                        "lam_poextract": '{"buyer":"PO Buyer <buyer@example.invalid>"}',
                        "lam_bookedvalue": 10220000, "lam_sapsoid": "8509075"}
        self.quotes = {"quote-v3": {"lam_quoteversionid": "400231_v3", "totalamount": 10220000}}
        self.lines = {"quote-v3": [("CFG-KGX-L6-6PM", 1, 10220000, 10220000, None, None, None)]}
        self.emails = {}
        self.send_error = False
        self.env = {"json": json, "dt": dt, "math": math, "threading": threading,
                    "LOG": {"Completed": 520000004}, "_done": Mock(), "_s1b_log": Mock(),
                    "_s1b_req": lambda log: json.loads(log["lam_request"]), "regarding_nav": lambda *args: "regardingobjectid_lam_booking",
                    "_s1b_next_ver": lambda root: f"{root}_v{len(self.quotes) + 3}",
                    "_s1b_pname": lambda part: "Liner kit", "_s1b_lines_of": lambda qid: list(self.lines[qid]),
                    "_s1b_new_quote": Mock(side_effect=self.new_quote), "dv": Mock(side_effect=self.dv),
                    "_s": lambda value: value, "_q": lambda path: [self.booking]}
        load_functions(ROOT / "integration" / "lam_integration.py", {"_serialize_deal_action"},
                       self.env, ("_deal_action_lock", "BOOKING", "BOOKED"))
        load_functions(ROOT / "integration" / "ext" / "s1b.py",
                       {"_s1b_change_inputs", "_s1b_preview_change", "s1b_change_order"}, self.env)

    def new_quote(self, source, version, lines, change, **kwargs):
        qid = f"quote-{len(self.quotes) + 3}"
        self.quotes[qid] = {"lam_quoteversionid": version, "totalamount": sum(line[1] * line[3] for line in lines)}
        self.lines[qid] = list(lines)
        return qid

    def dv(self, method, path, body=None):
        if method == "GET":
            if path.startswith("accounts("):
                return {"_primarycontactid_value": "buyer"}
            return copy.deepcopy(self.quotes[path.split("(")[1].split(")")[0]] if path.startswith("quotes(") else self.booking)
        if path.startswith("lam_bookings("):
            self.booking.update(body)
            if body.get("lam_quote@odata.bind"):
                self.booking["_lam_quote_value"] = body["lam_quote@odata.bind"].split("(")[1][:-1]
            return {}
        if path.startswith("emails?"):
            self.emails["email"] = body
            return {"activityid": "email"}
        self.assertEqual(path, "emails(email)/Microsoft.Dynamics.CRM.SendEmail")
        self.assertEqual(body, {"IssueSend": False})
        if self.send_error:
            raise RuntimeError("Email action failed")
        self.emails["email"]["sent"] = True
        return {}

    def change(self, request):
        self.env["s1b_change_order"]("change", {"_lam_booking_value": "booking", "lam_request": json.dumps(request)})

    def test_no_price_change_keeps_booking_and_sap_order_without_another_email_or_duplicate_version(self):
        request = {"price": False, "amount": 0, "baseQuote": "400231_v3"}
        self.change(request)
        self.assertEqual(self.booking["lam_bookingstatus"], 520000004)
        self.assertEqual(self.booking["lam_bookedvalue"], 10220000)
        self.assertEqual(self.quotes[self.booking["_lam_quote_value"]]["totalamount"], 10220000)
        self.assertEqual(self.emails, {})
        self.env["_s1b_log"].assert_called_once()
        self.change(request)
        self.env["_s1b_new_quote"].assert_called_once()
        self.assertTrue(self.env["_done"].call_args.kwargs["failed"])
        self.assertIn("changed since this preview", self.env["_done"].call_args.args[1])

    def test_60000_price_change_holds_booking_and_records_revised_confirmation_once(self):
        request = {"price": True, "part": "UPG-KGX-LINER", "amount": 60000, "baseQuote": "400231_v3"}
        preview = self.env["_s1b_preview_change"]({**request, "po": "4500098780"})
        self.assertEqual(preview["total"], [10220000, 10280000])
        self.assertTrue(preview["hold"])
        self.change(request)
        self.assertEqual(self.booking["lam_bookingstatus"], 520000002)
        self.assertEqual(self.booking["lam_bookedvalue"], 10220000)
        self.assertEqual(self.quotes[self.booking["_lam_quote_value"]]["totalamount"], 10280000)
        self.assertIn("awaiting customer PO change", self.booking["lam_holdreason"])
        self.assertTrue(self.emails["email"]["sent"])
        self.assertEqual(self.emails["email"]["email_activity_parties"], [
            {"participationtypemask": 2, "addressused": "buyer@example.invalid"}])
        self.assertIn("60,000", self.emails["email"]["description"])
        self.assertIn("recorded as sent", self.booking["lam_agentfindings"])
        self.env["_s1b_log"].assert_not_called()
        self.change(request)
        self.env["_s1b_new_quote"].assert_called_once()
        self.assertEqual(len(self.emails), 1)

    def test_invalid_or_ambiguous_price_inputs_are_rejected_without_writes_in_preview_and_execution(self):
        for request in ({}, {"price": "false"}, {"price": False, "amount": 60000},
                        *({"price": True, "part": "UPG-KGX-LINER", "amount": amount}
                          for amount in (None, 0, -1, "NaN", "Infinity", True)),
                        {"price": True, "amount": 60000}):
            with self.subTest(request=request):
                self.assertFalse(self.env["_s1b_preview_change"](request)["ok"])
                self.change(request)
                self.assertTrue(self.env["_done"].call_args.kwargs["failed"])
        self.env["dv"].assert_not_called()
        self.env["_s1b_new_quote"].assert_not_called()

    def test_notification_failure_is_visible_and_leaves_booking_held_without_claiming_customer_notified(self):
        self.send_error = True
        self.change({"price": True, "part": "UPG-KGX-LINER", "amount": 60000})
        self.assertEqual(self.booking["lam_bookingstatus"], 520000002)
        self.assertIn("revised order confirmation pending", self.booking["lam_agentfindings"])
        self.assertTrue(self.env["_done"].call_args.kwargs["failed"])
        self.assertIn("could not be recorded as sent", self.env["_done"].call_args.args[1])
        self.assertNotIn("re-notified", self.env["_done"].call_args.args[1])

    def test_primary_contact_is_used_only_when_the_po_has_no_buyer_email(self):
        self.booking["lam_poextract"] = "{}"
        self.change({"price": True, "part": "UPG-KGX-LINER", "amount": 60000})
        self.assertTrue(self.emails["email"]["sent"])
        self.assertEqual(self.emails["email"]["email_activity_parties"], [
            {"participationtypemask": 2, "partyid_contact@odata.bind": "/contacts(buyer)"}])


if __name__ == "__main__":
    unittest.main()
