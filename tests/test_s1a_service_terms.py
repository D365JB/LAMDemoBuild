import copy
import json
import pathlib
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
from seed_ext import s1a


class QuotedServiceTermsTests(unittest.TestCase):
    def setUp(self):
        self.ctx = {"quote": {"400161_v1": "combined"}}
        self.quote = {"quoteid": "combined", "lam_quoteversionid": "400161_v1", "_customerid_value": "customer", "paymenttermscode": None}
        self.lines = [
            {"quotedetailid": "tool", "lineitemnumber": 1, "quantity": 1, "priceperunit": 10000000},
            {"quotedetailid": "spares", "lineitemnumber": 2, "quantity": 1, "priceperunit": 10000000,
             "_lam_coveredquoteline_value": "tool", "_lam_lineopportunity_value": "cid", "lam_coveredtool": "FID 23456"},
            {"quotedetailid": "uptime", "lineitemnumber": 3, "quantity": 1, "priceperunit": 30000,
             "_lam_coveredquoteline_value": "tool", "_lam_lineopportunity_value": "cid", "lam_coveredtool": "FID 23456"},
        ]
        self.logs = []
        self.loader = Mock()
        self.loader.q.side_effect = self.read
        self.loader.api.call.side_effect = self.write

    def read(self, path):
        table = path.split("?")[0]
        return copy.deepcopy({"quotes": [self.quote], "quotedetails": self.lines,
                              "accounts": [{"paymenttermscode": 1}], "lam_integrationlogs": self.logs}[table])

    def write(self, method, table, body, **kwargs):
        self.assertEqual((method, table), ("POST", "lam_integrationlogs"))
        self.assertEqual(body["lam_quote@odata.bind"], "/quotes(combined)")
        self.assertNotIn("lam_response", body)
        row = dict(body, lam_integrationlogid="log-" + str(len(self.logs)))
        self.logs.append(row)
        return row

    def test_reset_queues_actual_service_request_and_is_idempotent_until_lines_change(self):
        first = s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.assertEqual(s1a.reset_one_quote_terms(self.loader, self.ctx), first)
        self.assertEqual(len(self.logs), 1)
        request = json.loads(self.logs[0]["lam_request"])
        self.assertEqual(request["quote"], "400161_v1")
        self.assertEqual(request["value"], 10030000)
        self.assertEqual(request["paymentTerms"], "Net 30")
        self.assertEqual(request["tools"], ["FID 23456"])
        self.assertEqual([line["lineNumber"] for line in request["serviceLines"]], [2, 3])
        self.assertEqual(request["serviceLines"][0]["coveredQuoteLine"], "tool")
        self.assertEqual(self.logs[0]["lam_logstatus"], 520000000)
        self.lines.pop()
        self.assertNotEqual(s1a.reset_one_quote_terms(self.loader, self.ctx), first)
        self.assertEqual(json.loads(self.logs[1]["lam_request"])["value"], 10000000)

    def test_failed_calls_can_be_retried_but_completed_calls_are_not_duplicated(self):
        s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.logs[0]["lam_logstatus"] = 520000002
        s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.assertEqual(len(self.logs), 2)
        self.logs[1]["lam_logstatus"] = 520000004
        s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.assertEqual(len(self.logs), 2)

    def test_bad_coverage_price_or_payment_terms_fail_before_any_write(self):
        original = copy.deepcopy(self.lines)
        for field, value in (("_lam_coveredquoteline_value", "another-quote"), ("priceperunit", None)):
            self.lines = copy.deepcopy(original)
            self.lines[1][field] = value
            with self.assertRaises(RuntimeError):
                s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.lines = original
        self.quote["paymenttermscode"] = 999
        with self.assertRaisesRegex(RuntimeError, "valid payment terms"):
            s1a.reset_one_quote_terms(self.loader, self.ctx)
        self.loader.api.call.assert_not_called()

    def test_missing_quote_and_write_failures_are_reported(self):
        with self.assertRaisesRegex(RuntimeError, "missing"):
            s1a.reset_one_quote_terms(self.loader, {})
        self.loader.api.call.side_effect = RuntimeError("Write rejected")
        with self.assertRaisesRegex(RuntimeError, "Write rejected"):
            s1a.reset_one_quote_terms(self.loader, self.ctx)


if __name__ == "__main__":
    unittest.main()
