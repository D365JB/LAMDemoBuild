import ast
import copy
import pathlib
import re
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
import load_seed
from opportunity_state import STATE_COLUMNS, opportunity_fields, opportunity_plan, opportunity_process, opportunity_gid, opportunity_apply
from provision_processes import PROCESSES
from repair_opportunity_state import apply
import repair_opportunity_state


class OpportunityStateTests(unittest.TestCase):
    def row(self, **values):
        return {"opportunityid": "opp", "lam_oppid": "23485", "lam_opptype": 520000002,
                "lam_transactiontype": 520000000, "statecode": 0, **values}

    def native(self, process, stage):
        return {"_processid_value": opportunity_gid(process), "processstageid": opportunity_gid(process, stage)}

    def test_booking_ready_seed_entries_advance_but_demonstration_gates_remain_at_their_start(self):
        for oppid, stage in (("23485", 6), ("23463", 6), ("12345", 6), ("23468", 6),
                             ("90006", 3), ("23477", 1), ("23488", 1), ("23466", 3), ("12363", 1)):
            row = self.row(lam_oppid=oppid, lam_stage=520000007)
            fields = opportunity_fields(row, baseline=True)
            self.assertEqual(fields["lam_stage"], 520000000 + stage)
        row = self.row(lam_oppid="90006", lam_opptype=520000000, lam_stage=520000004)
        self.assertNotIn("lam_stage", opportunity_fields(row))
        self.assertEqual(opportunity_fields(self.row(lam_bookedvalue=100))["lam_stage"], 520000007)
        strategic = self.row(lam_oppid="90001", lam_opptype=520000000, lam_bookedvalue=100, lam_stage=520000005)
        self.assertNotIn("lam_stage", opportunity_fields(strategic))

    def test_deal_status_drives_approval_path_and_separate_lam_stage_without_approving_or_booking(self):
        for status, native, lam in ((0, "Draft", 1), (1, "Approval", 5), (2, "Approved", 6),
                                     (3, "Deal Analysis", 4), (4, "Approval", 5)):
            row = self.row(lam_opptype=520000004, lam_transactiontype=None, lam_dealstatus=520000000 + status,
                           lam_bookedvalue=20000000)
            fields = opportunity_fields(row)
            self.assertEqual(fields, {"lam_transactiontype": 520000000, "lam_stage": 520000000 + lam})
            self.assertEqual(opportunity_process({**row, **fields})[2], native)
        with self.assertRaisesRegex(ValueError, "Deal Status"):
            opportunity_fields(self.row(lam_opptype=520000001))

    def test_services_and_refurb_deals_get_correct_transaction_types_and_native_paths(self):
        inferred = self.row(lam_transactiontype=None, lam_opportunitytype=520000000)
        self.assertEqual(opportunity_fields(inferred)["lam_transactiontype"], 520000000)
        with self.assertRaisesRegex(ValueError, "cannot infer"):
            opportunity_fields(self.row(lam_transactiontype=None))
        for kind, expected in ((520000002, 520000001), (520000003, 520000002)):
            row = self.row(lam_opptype=520000001, lam_transactiontype=None, lam_dealstatus=520000002, lam_dealtype=kind)
            self.assertEqual(opportunity_fields(row)["lam_transactiontype"], expected)
        row = self.row(lam_transactiontype=520000001, lam_stage=520000005)
        fields = opportunity_fields(row, seed_defaults=False)
        spec = opportunity_process({**row, **fields})
        self.assertEqual(spec[0], "lam_servicestransactionprocess")
        self.assertEqual(spec[2], "Commercial / Negotiate")
        for process in PROCESSES:
            candidate = {**row, "lam_opptype": 520000001, "lam_dealstatus": 520000000} if process["uniquename"] == "lam_dealprocess" else {
                **row, "lam_stage": 520000000,
                "lam_opptype": 520000000 if "strategic" in process["uniquename"] else 520000002,
                "lam_transactiontype": 520000001 if "services" in process["uniquename"] else 520000000}
            self.assertEqual(opportunity_process(candidate)[1], [name for name, _ in process["stages"]])

    def test_live_repair_preserves_later_native_progress_and_refuses_unknown_progress(self):
        row = self.row(lam_oppid="90006", lam_opptype=520000000, lam_stage=520000003)
        call = Mock(return_value={"value": [self.native("lam_strategicopportunityprocess", "DTOR")]})
        plan = opportunity_plan(call, row)
        self.assertEqual(plan["fields"], {"lam_stage": 520000004})
        self.assertIsNone(plan["process"])
        self.assertTrue(all(c.args[0] == "GET" for c in call.call_args_list))
        call.side_effect = [{"value": [{"processstageid": "unknown"}]}, {"stagename": "develop"}]
        with self.assertRaisesRegex(ValueError, "unrecognized progressed"):
            opportunity_plan(call, row)
        self.assertIsNone(opportunity_plan(call, self.row(lam_opptype=None)))
        self.assertIsNone(opportunity_plan(call, self.row(statecode=1)))

    def test_reset_finalizer_only_repairs_written_opportunities_and_surfaces_failures(self):
        api = Mock()
        loader = load_seed.Loader(api)
        loader.opportunity_ids.add("touched")
        api.call.side_effect = [
            {"value": [self.row(opportunityid="touched", lam_stage=520000000)]},
            {"value": []}, {"value": []}, {}, {}, {"value": [{"businessprocessflowinstanceid": "instance"}]}, {},
        ]
        load_seed.finalize_opportunities(loader)
        self.assertFalse(loader.opportunity_ids)
        written = [c.args for c in api.call.call_args_list if c.args[0] != "GET"]
        self.assertTrue(any(c[1] == "opportunities(touched)" and c[2] == {"lam_stage": 520000006} for c in written))
        self.assertTrue(all("unrelated" not in str(c) for c in api.call.call_args_list))
        loader.opportunity_ids.add("touched")
        api.call.side_effect = RuntimeError("Denied")
        with self.assertRaisesRegex(RuntimeError, "Denied"):
            load_seed.finalize_opportunities(loader)

    def test_approved_repair_is_rejected_if_live_data_changed_after_preview(self):
        api = Mock(org="https://demo.invalid")
        api.call.return_value = {"value": []}
        with self.assertRaisesRegex(RuntimeError, "changed after the preview"):
            apply(api, {"org": api.org, "changes": [{"id": "old"}], "blocked": []})
        self.assertTrue(all(c.args[0] == "GET" for c in api.call.call_args_list))

    def test_preview_never_writes_and_apply_requires_successful_readback(self):
        api = Mock(org="https://demo.invalid")
        api.call.side_effect = [
            {"value": [self.row(lam_opptype=520000004, lam_dealstatus=520000002, lam_transactiontype=None)]},
            {"value": [self.native("lam_dealprocess", "Draft")]}]
        result = repair_opportunity_state.preview(api)
        self.assertEqual(len(result["changes"]), 1)
        self.assertTrue(all(c.args[0] == "GET" for c in api.call.call_args_list))
        api.call.side_effect = None
        plan = result["changes"][0]
        with patch.object(repair_opportunity_state, "preview", return_value=result), \
                patch.object(repair_opportunity_state, "opportunity_plan", return_value=plan), \
                patch.object(repair_opportunity_state, "opportunity_apply") as write:
            with self.assertRaisesRegex(RuntimeError, "Readback"):
                apply(api, result)
            write.assert_called_once_with(api.call, plan)

    def test_native_stage_write_failures_and_duplicate_instances_are_explicit(self):
        call = Mock(return_value={"value": [{}, {}]})
        plan = {"id": "opp", "fields": {}, "process": {"name": "lam_dealprocess", "stage": "Approval"}}
        with self.assertRaisesRegex(RuntimeError, "Multiple"):
            opportunity_apply(call, plan)
        self.assertFalse(any(c.args[0] == "PATCH" for c in call.call_args_list))

    def test_service_writes_use_the_same_policy_and_leave_unrelated_updates_alone(self):
        oid = "11111111-1111-1111-1111-111111111111"
        previous = Mock(side_effect=[
            self.row(opportunityid=oid, lam_opptype=520000001, lam_stage=520000001,
                     lam_dealstatus=520000000, lam_transactiontype=None),
            {},
            {"value": [self.native("lam_dealprocess", "Draft")]},
            {"value": [{"businessprocessflowinstanceid": "instance"}]},
            {},
            {"value": [{"businessprocessflowinstanceid": "instance"}]},
            {},
        ])
        env = {"dv": previous, "re": re, "STATE_COLUMNS": STATE_COLUMNS, "opportunity_fields": opportunity_fields,
               "opportunity_plan": opportunity_plan, "opportunity_apply": opportunity_apply}
        script = pathlib.Path(__file__).resolve().parents[1] / "integration" / "ext" / "zz_opportunity_state.py"
        exec(compile(script.read_text(), str(script), "exec"), env)
        env["dv"]("PATCH", f"opportunities({oid})", {"lam_dealstatus": 520000002})
        self.assertEqual(previous.call_args_list[1].args[2], {
            "lam_dealstatus": 520000002, "lam_transactiontype": 520000000, "lam_stage": 520000006})
        self.assertEqual(previous.call_args_list[-1].args[2]["activestageid@odata.bind"],
                         f"/processstages({opportunity_gid('lam_dealprocess', 'Approved')})")
        previous.reset_mock(side_effect=True)
        previous.return_value = {"unchanged": True}
        self.assertEqual(env["dv"]("PATCH", "quotes(quote)", {"name": "Quote"}), {"unchanged": True})
        previous.assert_called_once_with("PATCH", "quotes(quote)", {"name": "Quote"})
        previous.side_effect = RuntimeError("Stage update denied")
        with self.assertRaisesRegex(RuntimeError, "denied"):
            env["dv"]("PATCH", f"opportunities({oid})", {"lam_stage": 520000003})

    def test_vpa_scope_copy_is_retry_safe_and_validates_before_creating_an_agreement(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        tree = ast.parse((root / "integration" / "ext" / "s1b.py").read_text(encoding="utf-8"))
        names = {"_s1b_vpa_scope", "_s1b_copy_vpa_scope", "s1b_create_vpa"}
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        scope = [{"lam_toolset": 1, "quantity": 3, "priceperunit": 12500000,
                  "_productid_value": "product", "_uomid_value": "unit"}]
        existing, writes = [], []

        def write(method, path, body=None):
            writes.append((method, path, copy.deepcopy(body)))
            if method == "POST":
                existing.append({"lam_toolset": body["lam_toolset"]})
            return {"lam_oppid": "90001"}

        env = {"_q": lambda query: copy.deepcopy(scope if "eq source" in query else existing),
               "dv": write, "S1B_VPA_SRC": "VPA-5001", "S1B_VPA": "VPA-5002", "VPA_COPY": "estimatedvalue",
               "_s1b_opp": Mock(side_effect=[None, {"opportunityid": "source"}])}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "vpa-scope", "exec"), env)
        env["_s1b_copy_vpa_scope"]("source", "target")
        env["_s1b_copy_vpa_scope"]("source", "target")
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][2]["quantity"], 3)
        self.assertEqual(writes[0][2]["productid@odata.bind"], "/products(product)")
        scope.clear()
        writes.clear()
        with self.assertRaisesRegex(RuntimeError, "no agreement product scope"):
            env["s1b_create_vpa"]("log", {"_lam_opportunity_value": "strategic"})
        self.assertTrue(all(method == "GET" for method, _, _ in writes))


if __name__ == "__main__":
    unittest.main()
