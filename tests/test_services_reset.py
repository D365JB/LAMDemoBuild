import ast
import json
import pathlib
import unittest
from unittest.mock import Mock, patch
import sys
import types


class ServicesResetTests(unittest.TestCase):
    def setUp(self):
        source = pathlib.Path(__file__).resolve().parents[1] / "provision" / "load_seed.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "clear_services_reset_leftovers")
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and
                     n.name in ("delete_services_entitlement", "clear_services_reset_leftovers", "load_services")]
        self.sleep = Mock()
        env = {"json": json, "time": types.SimpleNamespace(sleep=self.sleep), "rows": lambda _: [],
               "AGR_STATUS": {"Active": 690970001}}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"), env)
        self.cleanup = env[helper.name]
        self.delete_entitlement = env["delete_services_entitlement"]
        self.load_services = env["load_services"]
        self.entitlements = [
            {"entitlementid": "orphan", "name": "ENT-456801-54645", "statecode": 4,
             "description": "Fleet Matching (Service) for 54645 from contract 456801 (SAP S/4 4100001), coverage"},
            {"entitlementid": "existing", "name": "ENT-456743-SPARES", "statecode": 0,
             "description": "Spares from contract 456743 (SAP S/4 4100002), coverage"},
            {"entitlementid": "manual", "name": "Manual service", "statecode": 1, "description": "Customer service coverage"},
        ]
        self.logs = [
            {"lam_integrationlogid": "linked", "_lam_opportunity_value": "generated",
             "lam_request": json.dumps({"role": "Treasury", "title": "Deal approval (Treasury): Generated deal"})},
            {"lam_integrationlogid": "old-services", "_lam_opportunity_value": None,
             "lam_request": json.dumps({"role": "Services Finance", "title": "Deal approval (Services Finance): Deal 70004"})},
            {"lam_integrationlogid": "old-treasury", "_lam_opportunity_value": None,
             "lam_request": json.dumps({"role": "Treasury", "title": "Deal approval (Treasury): Customer 1 services"}),
             "lam_response": json.dumps({"attempts": [{"httpStatus": 202}]})},
            {"lam_integrationlogid": "other", "_lam_opportunity_value": None,
             "lam_request": json.dumps({"role": "Treasury", "title": "Deal approval (Treasury): Equipment deal"})},
        ]
        self.writes = []
        self.api = self
        self.fail_delete = False
        self.transient_failures = 0

    def q(self, path):
        if path.startswith("entitlements?"):
            if "$filter=entitlementid eq " in path:
                eid = path.split("$filter=entitlementid eq ")[1]
                return [e for e in self.entitlements if e["entitlementid"] == eid]
            self.assertIn("_lam_agreement_value eq null", path)
            self.assertIn("lam_entitlementtype eq 520000001", path)
            return self.entitlements
        if path.startswith("msdyn_agreements?"):
            return [{"msdyn_agreementid": "spares"}] if "'456743'" in path else []
        if path.startswith("lam_integrationlogs?"):
            self.assertIn("_lam_opportunity_value eq generated", path)
            self.assertIn("lam_logstatus ne 520000004", path)
            return self.logs
        raise AssertionError(path)

    def call(self, method, path, body=None, solution=False):
        self.writes.append((method, path, body))
        if method == "DELETE" and self.fail_delete:
            raise RuntimeError("Entitlement deletion denied")
        if method == "DELETE" and path.startswith("entitlements("):
            if self.transient_failures:
                self.transient_failures -= 1
                raise RuntimeError("500: 0x80040251 There is no active transaction")
            eid = path.split("(")[1][:-1]
            self.entitlements = [e for e in self.entitlements if e["entitlementid"] != eid]

    def test_only_proven_orphans_and_generated_service_requests_are_cleaned(self):
        self.cleanup(self, ["generated"])
        self.assertEqual(self.writes[0], ("PATCH", "entitlements(orphan)", {"statecode": 0, "statuscode": 0}))
        self.assertEqual(self.writes[1], ("DELETE", "entitlements(orphan)", None))
        patched = {path: body for method, path, body in self.writes[2:]}
        self.assertEqual(set(patched), {"lam_integrationlogs(linked)", "lam_integrationlogs(old-services)",
                                        "lam_integrationlogs(old-treasury)"})
        for body in patched.values():
            self.assertEqual(body["lam_logstatus"], 520000004)
            self.assertEqual(json.loads(body["lam_response"])["outcome"], "Superseded")
        self.assertEqual(json.loads(patched["lam_integrationlogs(old-treasury)"]["lam_response"])["attempts"],
                         [{"httpStatus": 202}])

    def test_cleanup_write_failure_is_not_reported_as_success(self):
        self.fail_delete = True
        with self.assertRaisesRegex(RuntimeError, "deletion denied"):
            self.cleanup(self, ["generated"])
        self.assertEqual(len(self.writes), 2)

    def test_transient_transaction_failure_is_retried_and_deletion_verified(self):
        self.transient_failures = 1
        self.delete_entitlement(self, self.entitlements[0])
        self.sleep.assert_called_once_with(15)
        self.assertFalse(any(e["entitlementid"] == "orphan" for e in self.entitlements))

    def test_persistent_transaction_failure_stops_after_three_attempts(self):
        self.transient_failures = 3
        with self.assertRaisesRegex(RuntimeError, "0x80040251"):
            self.delete_entitlement(self, self.entitlements[0])
        self.assertEqual(self.sleep.call_count, 2)

    def test_delete_response_does_not_hide_a_remaining_entitlement(self):
        loader = Mock()
        loader.q.return_value = [{"entitlementid": "remaining"}]
        with self.assertRaisesRegex(RuntimeError, "remains after deletion"):
            self.delete_entitlement(loader, {"entitlementid": "remaining", "name": "ENT-test", "statecode": 0})

    def test_contract_is_preserved_when_entitlement_cleanup_fails(self):
        loader = Mock()
        loader.q.side_effect = lambda path: (
            [{"msdyn_agreementid": "contract", "lam_contractnumber": "345346"}]
            if path.startswith("msdyn_agreements?") and "Created from Icertis" in path else
            [{"entitlementid": "child", "name": "ENT-345346-88743", "statecode": 0}]
            if "_lam_agreement_value eq contract" in path else [])
        loader.api.call.side_effect = RuntimeError("Entitlement deletion denied")
        spares = types.ModuleType("seed_ext.s3_spares")
        spares.seed = Mock()
        with patch.dict(sys.modules, {"seed_ext.s3_spares": spares}):
            self.load_services(loader, {"asset": {}})
        loader.api.call.assert_called_once_with("DELETE", "entitlements(child)", solution=False)
        loader._failed.assert_called_once()
        self.assertEqual(loader._failed.call_args.args[0], "delete contract 345346")


if __name__ == "__main__":
    unittest.main()
