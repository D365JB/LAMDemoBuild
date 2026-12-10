import json
import pathlib
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
from provision_opportunity_paths import migrate
from provision_processes import PROCESSES, build, gid, process_for_type, stage_for_process


class OpportunityPathTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
