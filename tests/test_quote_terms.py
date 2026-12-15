import ast
import copy
import json
import pathlib
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuoteTermsTests(unittest.TestCase):
    def setUp(self):
        self.quote = {"lam_quoteversionid": "400311_v2", "lam_isprimary": True,
                      "paymenttermscode": 520000000, "_opportunityid_value": "cid", "statecode": 0}
        self.owner = {"_lam_deal_value": "deal"}
        self.snapshot = {"roles": {"Legal": {"inputs": {"Legal": 1}, "approver": "Original approver"},
                                   "Services Finance": {"inputs": {"Margin": 38}}}, "pending": []}
        self.deal = {"opportunityid": "deal", "lam_oppid": "70005", "lam_dealstatus": 2,
                     "lam_paymentterms": "Net 30", "lam_approvalsnapshot": json.dumps(self.snapshot)}
        self.writes, self.queued, self.delegated, self.finished = [], [], [], []
        source = ast.parse((ROOT / "integration" / "lam_integration.py").read_text(encoding="utf-8"))
        names = {"worse_inputs", "approval_changes", "rule_fires", "_serialize_deal_action"}
        nodes = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.env = {"process": self.delegated.append, "threading": threading, "dv": self.api,
                    "OPPTYPE": {"Deal": 1}, "DEAL": {"Approved": 2, "Reopened": 3},
                    "DEAL_COLS": "lam_paymentterms,lam_dealstatus", "PAYTERMS": {"Net 30": (1, 30), "Net 90": (520000000, 90)},
                    "fv": lambda row, key: row.get(key + "@label"),
                    "load_snapshot": lambda row: json.loads(row["lam_approvalsnapshot"]),
                    "deal_inputs": lambda row: {"Payment Terms": int(row["lam_paymentterms"].split()[-1])},
                    "required_roles": self.roles, "new_log": lambda *args, **kwargs: self.queued.append((args, kwargs)),
                    "_done": lambda *args: self.finished.append(args), "INTERNAL": {}, "BETTER": {"Payment Terms": -1},
                    "_deal_action_lock": threading.RLock()}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "approval-guardrails", "exec"), self.env)
        exec((ROOT / "integration" / "ext" / "zz_quote_terms.py").read_text(), self.env)

    def roles(self, deal, inputs):
        roles = [{"role": "Legal", "inputs": {"Legal": 1}}]
        if self.env["rule_fires"]("Payment Terms", 60, inputs["Payment Terms"]):
            roles.append({"role": "Treasury", "inputs": {"Payment Terms": inputs["Payment Terms"]}})
        return roles

    def api(self, method, path, body=None):
        if method == "GET":
            return copy.deepcopy(self.quote if path.startswith("quotes(") else
                                 self.owner if path.startswith("opportunities(cid)") else self.deal)
        self.assertEqual((method, path), ("PATCH", "opportunities(deal)"))
        self.writes.append(copy.deepcopy(body))
        self.deal.update(body)
        return {}

    def test_primary_header_change_reopens_and_retains_prior_approvals_without_submitting(self):
        result = self.env["quote_terms_changed"]("quote")
        self.assertTrue(result["reopened"])
        self.assertEqual(result["affectedRoles"], ["Treasury"])
        self.assertEqual(self.deal["lam_dealstatus"], 3)
        self.assertEqual(self.deal["lam_paymentterms"], "Net 90")
        self.assertEqual(json.loads(self.deal["lam_approvalsnapshot"]), self.snapshot)
        self.assertEqual(self.queued, [])
        self.assertNotIn("lam_approveddealvalue", self.writes[0])
        self.assertIn("submit for approval", self.deal["lam_gatestatus"])
        self.assertFalse(self.env["quote_terms_changed"]("quote")["changed"])
        self.assertEqual(len(self.writes), 1)

    def test_old_nonprimary_event_cannot_reopen_or_overwrite_current_terms(self):
        self.quote["lam_isprimary"] = False
        self.assertFalse(self.env["quote_terms_changed"]("quote")["changed"])
        self.assertEqual(self.writes, [])

    def test_unchanged_improved_and_within_rule_terms_do_not_force_reapproval(self):
        for code, label in ((1, "Net 30"), (3, "Net 45")):
            with self.subTest(terms=label):
                self.quote.update(paymenttermscode=code, **{"paymenttermscode@label": label})
                result = self.env["quote_terms_changed"]("quote")
                self.assertFalse(result.get("reopened", False))
                self.assertEqual(self.deal["lam_dealstatus"], 2)
        self.deal["lam_paymentterms"] = "Net 90"
        self.quote["paymenttermscode"] = 1
        self.assertFalse(self.env["quote_terms_changed"]("quote")["reopened"])

    def test_historical_closed_quote_and_draft_deal_do_not_reopen(self):
        self.quote["statecode"] = 3
        self.assertFalse(self.env["quote_terms_changed"]("quote")["changed"])
        self.quote["statecode"] = 0
        self.deal["lam_dealstatus"] = 0
        self.assertFalse(self.env["quote_terms_changed"]("quote")["changed"])
        self.assertEqual(self.writes, [])

    def test_unknown_terms_and_failed_writes_surface_instead_of_reporting_success(self):
        self.quote["paymenttermscode"] = 999
        with self.assertRaisesRegex(RuntimeError, "Unknown payment terms"):
            self.env["quote_terms_changed"]("quote")
        self.quote["paymenttermscode"] = 520000000
        def fail(method, path, body=None):
            if method == "PATCH":
                raise RuntimeError("Deal update denied")
            return self.api(method, path, body)
        self.env["dv"] = fail
        with self.assertRaisesRegex(RuntimeError, "Deal update denied"):
            self.env["dealdesk_quote_terms_changed"]("log", {"_lam_quote_value": "quote"})
        self.assertEqual(self.finished, [])

    def test_quote_event_queues_auditable_rule_and_other_events_keep_existing_processing(self):
        self.env["process"]({"entity": "quote", "id": "quote"})
        self.assertEqual(self.queued[0][0][:2], ("Deal Desk Agent", "QuoteTermsChanged"))
        self.assertEqual(self.writes, [])
        message = {"entity": "opportunity", "id": "other"}
        self.env["process"](message)
        self.assertEqual(self.delegated, [message])
        self.env["INTERNAL"]["dealdesk.quotetermschanged"]("log", {"_lam_quote_value": "quote"})
        self.assertEqual(self.finished[0][2]["affectedRoles"], ["Treasury"])

    def test_service_revision_keeps_header_configuration_and_icertis_request_in_agreement(self):
        self.quote["lam_serviceconfig"] = json.dumps({"input": {"paymentTerms": "Net 30", "clauses": ["Agreed clause"]},
                                                     "result": {"totals": {"net": 100}}})
        self.quote["lam_icertisresult"] = "Old Net 30 check"
        self.env.update(json=json, S3_QREL={"Not released": 0}, LOG={"Failed": 2, "Sent": 0, "Acknowledged": 1, "Retrying": 3},
                        BUILDERS={"icertis.termscheck": lambda log: {"quote": "400311_v2", "paymentTerms": "Net 30"}},
                        _q=lambda path: [{"lam_logstatus": 4, "lam_request": '{"paymentTerms":"Net 30"}'}])
        original_api = self.env["dv"]
        def api(method, path, body=None):
            if method == "PATCH" and path == "quotes(quote)":
                self.quote.update(body)
                return {}
            return original_api(method, path, body)
        self.env["dv"] = api
        result = self.env["quote_terms_changed"]("quote")
        self.assertTrue(result["reopened"])
        config = json.loads(self.quote["lam_serviceconfig"])
        self.assertEqual(config["input"], {"paymentTerms": "Net 90", "clauses": ["Agreed clause"]})
        self.assertEqual(config["result"]["totals"]["net"], 100)
        self.assertIsNone(self.quote["lam_icertisresult"])
        self.assertEqual(self.quote["lam_quoterelease"], 0)
        self.assertEqual(self.queued[0][0][:2], ("Icertis", "TermsCheck"))
        request = self.queued[0][1]["request"]
        self.assertEqual(request["paymentTerms"], "Net 90")
        self.env["_q"] = lambda path: [{"lam_logstatus": 0, "lam_request": json.dumps(request)}]
        self.env["quote_terms_changed"]("quote")
        self.assertEqual(len(self.queued), 1)

    def test_quote_update_registration_covers_terms_and_primary_changes(self):
        import sys
        sys.path.insert(0, str(ROOT / "provision"))
        import provision_integration
        step = next(s for s in provision_integration.STEPS if s[0] == "quote-terms")
        self.assertEqual(step[1:4], ("Update", "quote", "paymenttermscode,lam_isprimary,opportunityid"))


if __name__ == "__main__":
    unittest.main()
