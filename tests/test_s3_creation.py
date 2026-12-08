import ast
import copy
import datetime as dt
import json
import logging
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ServiceCreationTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.logs = {}
        self.response = {"deal": {"id": "deal"}, "cid": {"id": "cid"}, "quote": {"id": "quote"}}
        self.pricing_failure = None
        self.base_refused = False
        self.env = {
            "json": json, "dt": dt, "logging": logging, "OUTBOUND": 0,
            "LOG": {"Completed": 4, "Failed": 2, "Acknowledged": 1},
            "SYSTEM": {"Service Contract Engine": 15},
            "_s3_req": lambda log: json.loads(log["lam_request"]),
            "_s3_kind": lambda product: {"SVC-COC-OPT": "Results-Based", "SVC-SPARES-FCST": "Spares Forecast"}.get(product, "Service"),
            "_d": lambda value: dt.date.fromisoformat(value) if value else None,
            "_add_months": lambda start, months: start.replace(year=start.year + 1),
            "_s3_prev_createopp": self.create, "dv": self.dv, "_done": self.done,
            "services_costmodel": self.price,
        }
        source = (ROOT / "integration" / "ext" / "s3.py").read_text(encoding="utf-8-sig")
        fn = next(node for node in ast.parse(source).body
                  if isinstance(node, ast.FunctionDef) and node.name == "services_createopportunity")
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "s3.py", "exec"), self.env)

    def create(self, log_id, log, complete=True):
        self.assertFalse(complete, "Creation must not report success before pricing finishes")
        self.events.append("created")
        return None if self.base_refused else ("Created records.", copy.deepcopy(self.response))

    def dv(self, method, path, body=None):
        self.events.append((method, path, body))
        if method == "POST":
            self.assertEqual(body["lam_logstatus"], 1, "Inline cost model must not be queued for duplicate processing")
            return {"lam_integrationlogid": "pricing"}
        if method == "GET":
            return self.logs[path.split("(")[1].split(")")[0]]

    def done(self, log_id, state, response=None, failed=False):
        self.logs[log_id] = {"lam_logstatus": 2 if failed else 4, "lam_businessstate": state,
                             "lam_response": json.dumps(response, default=str)}
        self.events.append(("done", log_id))

    def price(self, log_id, log):
        self.assertEqual(log["_lam_quote_value"], "quote")
        self.assertEqual(json.loads(log["lam_request"]), {})
        self.assertNotIn("creation", self.logs, "Creation must remain in progress during pricing")
        self.assertTrue(any(isinstance(event, tuple) and event[:2] == ("PATCH", "quotes(quote)") for event in self.events),
                        "Term must be set before customer price lookup")
        if self.pricing_failure == "exception":
            raise RuntimeError("Pricing unavailable")
        self.done(log_id, "Pricing unavailable" if self.pricing_failure else "Priced",
                  {"totals": {"net": 250000}}, failed=bool(self.pricing_failure))

    def run_creation(self, product):
        self.env["services_createopportunity"]("creation", {"lam_request": json.dumps({"product": product})})

    def test_coc_creation_finishes_only_after_default_pricing_and_preserves_links(self):
        self.run_creation("SVC-COC-OPT")
        result = self.logs["creation"]
        self.assertEqual(result["lam_logstatus"], 4)
        response = json.loads(result["lam_response"])
        self.assertEqual(response["quote"], {"id": "quote"})
        self.assertEqual(response["pricing"]["totals"]["net"], 250000)
        self.assertLess(self.events.index(("done", "pricing")), self.events.index(("done", "creation")))

    def test_other_products_do_not_start_default_cost_model(self):
        for product in ["SVC-FLEET-MATCH", "SVC-SPARES-FCST"]:
            with self.subTest(product=product):
                self.setUp()
                self.run_creation(product)
                self.assertEqual(self.logs["creation"]["lam_logstatus"], 4)
                self.assertNotIn("pricing", self.logs)

    def test_failed_or_throwing_pricing_preserves_record_links_and_reports_failure(self):
        for failure in ["failed", "exception"]:
            with self.subTest(failure=failure):
                self.setUp()
                self.pricing_failure = failure
                with self.assertLogs(level="ERROR") if failure == "exception" else self.subTest():
                    self.run_creation("SVC-COC-OPT")
                self.assertEqual(self.logs["creation"]["lam_logstatus"], 2)
                self.assertEqual(self.logs["pricing"]["lam_logstatus"], 2)
                self.assertEqual(json.loads(self.logs["creation"]["lam_response"])["quote"], {"id": "quote"})
                self.assertIn("do not create another deal", self.logs["creation"]["lam_businessstate"])

    def test_refused_creation_never_attempts_pricing(self):
        self.base_refused = True
        self.run_creation("SVC-COC-OPT")
        self.assertEqual(self.events, ["created"])


if __name__ == "__main__":
    unittest.main()
