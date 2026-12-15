import pathlib
import sys
import unittest
from unittest.mock import Mock, call

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import load_seed


class MdmResetTests(unittest.TestCase):
    def setUp(self):
        self.loader = Mock()
        self.loader.upsert.side_effect = ["request1", "request2", "request3"]
        self.ctx = {"acct": {"100245": "customer1", "100260": "customer4"}}

    def test_seeded_requests_remove_only_their_previous_mdm_results(self):
        queries = []

        def query(path):
            queries.append(path)
            if path.startswith("leads?"):
                return [{"leadid": f"request{i}", "lam_mdmrequestid": f"NCR-200{i}"} for i in (1, 2, 3)]
            self.assertTrue(path.startswith("lam_integrationlogs?"))
            self.assertIn("and (lam_operation eq 'CustomerRequest' or lam_operation eq 'ActivateCustomer')", path)
            rid = path.split("_lam_lead_value eq ")[1].split(" ")[0]
            return [{"lam_integrationlogid": f"{rid}-old"}]

        self.loader.q.side_effect = query
        load_seed.load_leads(self.loader, self.ctx)
        self.assertEqual(self.loader.api.call.call_args_list, [
            call("DELETE", f"lam_integrationlogs(request{i}-old)", solution=False) for i in (1, 2, 3)
        ])
        self.assertEqual(len(queries), 4)
        bodies = [c.args[6] for c in self.loader.upsert.call_args_list]
        self.assertEqual(bodies[1]["lam_requeststatus"], load_seed.ch("lead", "lam_requeststatus", "Duplicate Check"))
        self.assertEqual(bodies[2]["lam_requeststatus"], load_seed.ch("lead", "lam_requeststatus", "Prospect Created"))
        request = bodies[2]
        self.assertEqual(request["address1_name"], "Customer 4 Foundry")
        self.assertEqual(request["address1_city"], "Singapore")
        self.assertEqual(request["address2_name"], "C4-FAB-S1")
        self.assertEqual(request["address2_line1"], "(synthetic) 4 Woodlands Ave.")
        self.assertEqual(request["address2_city"], "Singapore")
        self.assertEqual(request["address2_postalcode"], "738000")
        self.assertEqual(request["address2_country"], "Singapore")
        for role in ("Sold-To", "Bill-To", "Payer", "Ship-To"):
            self.assertIn(role, request["description"])
        self.assertIsNone(bodies[0]["address2_name"])

    def test_missing_request_does_not_run_an_unscoped_log_delete(self):
        self.loader.upsert.side_effect = [None, None, None]
        self.loader.q.return_value = []
        load_seed.load_leads(self.loader, self.ctx)
        self.loader.api.call.assert_not_called()
        self.assertEqual(len(self.loader.q.call_args_list), 1)

    def test_log_cleanup_failure_is_reported_as_reset_failure(self):
        self.loader.q.return_value = [{"lam_integrationlogid": "old"}]
        self.loader.api.call.side_effect = RuntimeError("delete denied")
        with self.assertRaisesRegex(RuntimeError, "delete denied"):
            load_seed.load_leads(self.loader, self.ctx)


if __name__ == "__main__":
    unittest.main()
