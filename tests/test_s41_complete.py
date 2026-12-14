import ast
import pathlib
import unittest
from unittest.mock import Mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


class S41CompleteTests(unittest.TestCase):
    def setUp(self):
        src = (ROOT / "integration" / "ext" / "zzz_fix4.py").read_text(encoding="utf-8-sig")
        nodes = [n for n in ast.parse(src).body
                 if isinstance(n, ast.FunctionDef) and n.name in {"_f4_complete", "_f4_auto_complete"}
                 or isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "F4_AUTO_KINDS" for t in n.targets)]
        self.emails = [
            {"activityid": "a", "subject": "Order acknowledgment", "lam_expectedclassification": "Created by Spares Intake Agent: Acknowledgment"},
            {"activityid": "q", "subject": "RE: question", "lam_expectedclassification": "Created by Spares Intake Agent: Answer"},
        ]
        self.logs, self.posts = [], []
        self.env = {"_f4_case": lambda n: {"incidentid": "c1"}, "_f4_hist": Mock(), "new_log": Mock(),
                    "_f4_endpoints": Mock(return_value="endpoints"), "_f4_shipmail": Mock(return_value="ships"),
                    "_q": self.q, "dv": self.dv}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "zzz_fix4.py", "exec"), self.env)

    def q(self, path):
        if path.startswith("lam_integrationlogs"):
            return self.logs
        return self.emails

    def dv(self, method, path, body=None):
        self.posts.append(path)
        return {}

    def test_sends_only_customer_order_emails_and_enriches_once(self):
        self.env["_f4_complete"]("SP-4101")
        self.assertEqual(self.posts, ["emails(a)/Microsoft.Dynamics.CRM.SendEmail"])
        self.env["_f4_endpoints"].assert_called_once()
        self.env["_f4_shipmail"].assert_called_once()

    def test_rerun_does_not_duplicate_enrichment_or_shipment_mail(self):
        self.logs = [{"lam_integrationlogid": "x"}]
        self.emails.append({"activityid": "s", "subject": "Shipment 1-10-1 for order 1: Planned", "lam_expectedclassification": "x"})
        self.env["_f4_complete"]("SP-4101")
        self.env["_f4_endpoints"].assert_not_called()
        self.env["_f4_shipmail"].assert_not_called()

    def test_send_failure_fails_the_followup_log(self):
        def bad(method, path, body=None):
            raise OSError("down")
        self.env["dv"] = bad
        with self.assertRaises(RuntimeError):
            self.env["_f4_complete"]("SP-4101")

    def test_only_spares_cases_queue_completion(self):
        wrap = self.env["_f4_auto_complete"](lambda log, req, res: "ok")
        wrap({"_lam_incident_value": "c1"}, {"caseId": "FP-5102"}, {})
        self.env["new_log"].assert_not_called()
        wrap({"_lam_incident_value": "c1"}, {"caseId": "SP-4101"}, {})
        self.env["new_log"].assert_called_once()


if __name__ == "__main__":
    unittest.main()
