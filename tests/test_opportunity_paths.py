import json
import pathlib
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
from provision_opportunity_paths import deploy, migrate
from provision_processes import PROCESSES, build, gid, process_for_type, stage_for_process
import publish_changed


class OpportunityPathTests(unittest.TestCase):
    def test_deployment_registers_bpf_tables_by_logical_name_and_verifies_published_membership(self):
        names = ["lam_servicesstrategicprocess", "lam_servicestransactionprocess"]
        for include_tables in (True, False):
            with self.subTest(include_tables=include_tables):
                api = Mock()

                def call(method, path, body=None, **kwargs):
                    if path.startswith("EntityDefinitions"):
                        return {"MetadataId": "table-" + next(n for n in names if n in path)}
                    if path.startswith("appmodules?"):
                        return {"value": [{"appmoduleid": "app"}]}
                    if path.startswith("RetrieveAppComponents"):
                        return {"value": [{"componenttype": typ, "objectid": obj} for n in names
                                          for typ, obj in ([(29, gid(n)), (1, "table-" + n)]
                                                           if include_tables else [(29, gid(n))])]}
                    return {"value": []} if method == "GET" else {}

                api.call.side_effect = call
                with patch("provision_opportunity_paths.provision"):
                    if include_tables:
                        deploy(api)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "missing opportunity-path components"):
                            deploy(api)
                added = next(c.args[2]["Components"] for c in api.call.call_args_list if c.args[:2] == ("POST", "AddAppComponents"))
                self.assertEqual([c for c in added if "workflowid" not in c],
                                 [{"@odata.type": "Microsoft.Dynamics.CRM." + n,
                                   "businessprocessflowinstanceid": "table-" + n} for n in names])

    def test_metadata_only_publication_includes_only_its_dependent_web_resources_once(self):
        names = ["lam_/scripts/opportunity.js", "lam_/html/oppoverview.html", "lam_/html/gap_s1a.html"]
        with patch.object(sys, "argv", ["publish_changed", "--org", "https://demo.invalid", "--base", "HEAD",
                                       "--include", *names, names[0]]), \
                patch.object(publish_changed, "git", return_value=[]), \
                patch.object(publish_changed.subprocess, "run", return_value=Mock(returncode=0)) as run:
            with self.assertRaises(SystemExit) as result:
                publish_changed.main()
            self.assertEqual(result.exception.code, 0)
            self.assertEqual(run.call_args.args[0][4:], sorted(names))

    def test_native_short_processes_remove_engineering_stages_and_keep_remaining_required_gates(self):
        for typ in ("Strategic", "Transaction"):
            full = next(p for p in PROCESSES if p["uniquename"] == process_for_type(typ, "Tools"))
            short = next(p for p in PROCESSES if p["uniquename"] == process_for_type(typ, "Services"))
            types = {field: "String" for _, steps in short["stages"] for field, _, _ in steps}
            xaml, client, stages = build(short, types)
            self.assertEqual(list(stages), ["Research", "Sizing", "Qualification", "Commercial / Negotiate", "Ramp"])
            labels = [stage["stepLabels"]["list"][0]["description"]
                      for stage in json.loads(client)["steps"]["list"][0]["steps"]["list"]]
            self.assertEqual(labels, list(stages))
            self.assertNotIn('Description="PTOR"', xaml)
            self.assertNotIn('DataFieldName="lam_committedshipdate"', xaml)
            self.assertIn('DataFieldName="parentaccountid"', xaml)
            self.assertIn('<x:Boolean x:Key="IsProcessRequired">True</x:Boolean>', xaml)
            self.assertEqual(len(full["stages"]), 8)
            self.assertEqual(process_for_type(typ, "Software"), short["uniquename"])
            for other in ("Tools", "Reliant", "Upgrade", "Evaluation", None):
                self.assertEqual(process_for_type(typ, other), full["uniquename"])
        self.assertEqual(process_for_type("Deal", "Services"), "lam_dealprocess")
        self.assertEqual(process_for_type("Volume Purchase Agreement", "Software"), "lam_dealprocess")

    def test_migration_uses_native_stage_and_changes_only_process_and_stage_fields(self):
        short = process_for_type("Transaction", "Software")
        for old, expected in (("Resourcing", "Qualification"), ("DTOR", "Commercial / Negotiate"),
                              ("PTOR", "Commercial / Negotiate"), ("Sizing", "Sizing"), ("Ramp", "Ramp")):
            with self.subTest(stage=old):
                api = Mock()
                writes = []

                def call(method, path, body=None, **kwargs):
                    if method == "GET" and path.startswith("RetrieveProcessInstances"):
                        return {"value": [{"processstageid": gid("lam_transactionopportunityprocess", old),
                                           "_processid_value": gid("lam_transactionopportunityprocess")}]}
                    if method == "GET":
                        return {"value": [{"businessprocessflowinstanceid": "instance"}]}
                    writes.append((method, path, body))
                    return {}

                api.call.side_effect = call
                migrate(api, {"opportunityid": "opp", "lam_oppid": "23463", "lam_opptype": 520000002,
                              "lam_transactiontype": 520000005, "lam_stage": None})
                record = next(body for method, path, body in writes if path == "opportunities(opp)")
                self.assertEqual(set(record), {"lam_stage", "lam_gatestatus"})
                stage = next(body for method, path, body in writes if path == short + "es(instance)")
                self.assertEqual(stage["activestageid@odata.bind"], f"/processstages({gid(short, expected)})")
                self.assertEqual(stage["traversedpath"].split(",")[-1], gid(short, expected))
        with self.assertRaises(ValueError):
            stage_for_process(short, "Unrecognized")

    def test_migration_preserves_already_migrated_records_and_refuses_unknown_native_stages(self):
        api = Mock()
        short = process_for_type("Transaction", "Services")
        api.call.return_value = {"value": [{"processstageid": gid(short, "Qualification"),
                                           "_processid_value": gid(short)}]}
        row = {"opportunityid": "opp", "lam_opptype": 520000002,
               "lam_transactiontype": 520000001, "lam_stage": 520000003}
        migrate(api, row)
        self.assertTrue(all(call.args[0] == "GET" for call in api.call.call_args_list))
        api.call.return_value = {"value": [{"processstageid": "unknown"}]}
        with self.assertRaisesRegex(RuntimeError, "Unrecognized current stage"):
            migrate(api, row)

    def test_migration_maps_verified_standard_initial_qualify_without_resetting_progressed_unknown_stages(self):
        for native_name in ("qualify", "develop"):
            with self.subTest(stage=native_name):
                api = Mock()

                def call(method, path, body=None, **kwargs):
                    if path.startswith("RetrieveProcessInstances"):
                        return {"value": [{"processstageid": "standard-stage", "_processid_value": "standard-process"}]}
                    if path == "processstages(standard-stage)?$select=stagename":
                        return {"stagename": native_name, "_processid_value": "standard-process"}
                    return {"value": [{"businessprocessflowinstanceid": "instance"}]} if method == "GET" else {}

                api.call.side_effect = call
                row = {"opportunityid": "opp", "lam_oppid": "12360", "lam_opptype": 520000002,
                       "lam_transactiontype": 520000001, "lam_stage": None}
                if native_name == "qualify":
                    migrate(api, row)
                    record = next(c.args[2] for c in api.call.call_args_list if c.args[:2] == ("PATCH", "opportunities(opp)"))
                    self.assertEqual(record["lam_stage"], 520000000)
                else:
                    with self.assertRaisesRegex(RuntimeError, "Unrecognized current stage"):
                        migrate(api, row)
                    self.assertTrue(all(c.args[0] == "GET" for c in api.call.call_args_list))


if __name__ == "__main__":
    unittest.main()
