import ast
import json
import pathlib
import unittest


class ServicesResetTests(unittest.TestCase):
    def setUp(self):
        source = pathlib.Path(__file__).resolve().parents[1] / "provision" / "load_seed.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "clear_services_reset_leftovers")
        env = {"json": json}
        exec(compile(ast.Module(body=[helper], type_ignores=[]), str(source), "exec"), env)
        self.cleanup = env[helper.name]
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

    def q(self, path):
        if path.startswith("entitlements?"):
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


if __name__ == "__main__":
    unittest.main()
