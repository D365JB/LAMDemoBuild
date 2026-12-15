import copy
import pathlib
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
from seed_ext import s1a


class StageGateTransactionTests(unittest.TestCase):
    def setUp(self):
        self.ctx = {
            "opp": {"90006": "stage-parent", "90008": "services-parent", "23477": "tool-b"},
            "acct": {"100245": "account"}, "fab": {"FAB-2": "fab"}, "contact": {"C-5005": "buyer"},
            "pricelist": "prices",
        }
        self.rows = {
            "23477": {"lam_parentopportunity@odata.bind": "/opportunities(services-parent)", "estimatedvalue": 11800000},
            "90006": {"lam_gatestatus": "Gate approved", "lam_stage": s1a.STAGE["DTOR"]},
        }
        self.loader = Mock()
        self.loader.bind.side_effect = self.bind
        self.loader.upsert.side_effect = self.upsert
        self.loader.api.call.side_effect = self.patch

    def bind(self, body, table, column, entityset, rid):
        if rid:
            body[column + "@odata.bind"] = f"/{entityset}({rid})"

    def upsert(self, label, table, entityset, pk, field, key, body):
        self.assertEqual(entityset, "opportunities")
        self.assertEqual(key, "23488")
        self.rows.setdefault(key, {}).update(copy.deepcopy(body))
        return "stage-transaction"

    def patch(self, method, path, body, **kwargs):
        self.assertEqual((method, path), ("PATCH", "opportunities(stage-transaction)"))
        self.rows["23488"].update(body)

    def test_reset_creates_independent_child_and_restores_it_without_moving_tool_b_or_resetting_parent(self):
        preserved = copy.deepcopy(self.rows)
        first = s1a.reset_stage_gate_transaction(self.loader, self.ctx)
        self.assertEqual(first, "stage-transaction")
        self.assertEqual(self.ctx["opp"]["23488"], first)
        child = self.rows["23488"]
        self.assertEqual(child["lam_parentopportunity@odata.bind"], "/opportunities(stage-parent)")
        self.assertEqual(child["customerid@odata.bind"], "/accounts(account)")
        self.assertEqual(child["lam_functionallocation@odata.bind"], "/msdyn_functionallocations(fab)")
        self.assertEqual(child["parentcontactid@odata.bind"], "/contacts(buyer)")
        child.update(estimatedvalue=1, lam_bookedvalue=42, lam_stage=s1a.STAGE["Ramp"],
                     lam_gatestatus="old approval", **{"lam_deal@odata.bind": "/opportunities(other-deal)"})
        second = s1a.reset_stage_gate_transaction(self.loader, self.ctx)
        self.assertEqual(first, second)
        self.assertEqual(len(self.rows), 3)
        self.assertEqual(child["estimatedvalue"], 11800000)
        self.assertEqual(child["lam_bookedvalue"], 0)
        self.assertEqual(child["lam_stage"], s1a.STAGE["Sizing"])
        self.assertIsNone(child["lam_gatestatus"])
        self.assertIsNone(child["lam_deal@odata.bind"])
        for key in preserved:
            self.assertEqual(self.rows[key], preserved[key])
        self.assertEqual(self.ctx["opp"]["23477"], "tool-b")
        self.assertEqual(self.ctx["opp"]["90008"], "services-parent")

    def test_missing_parent_or_site_fails_before_creating_an_orphan(self):
        for group, key in (("opp", "90006"), ("acct", "100245"), ("fab", "FAB-2"), ("contact", "C-5005")):
            with self.subTest(group=group):
                ctx = copy.deepcopy(self.ctx)
                del ctx[group][key]
                with self.assertRaisesRegex(RuntimeError, "missing " + group):
                    s1a.reset_stage_gate_transaction(self.loader, ctx)
        self.loader.upsert.assert_not_called()
        self.loader.api.call.assert_not_called()

    def test_write_failures_are_reported_instead_of_claiming_the_child_was_restored(self):
        self.loader.upsert.side_effect = None
        self.loader.upsert.return_value = None
        with self.assertRaisesRegex(RuntimeError, "Failed to restore"):
            s1a.reset_stage_gate_transaction(self.loader, self.ctx)
        self.loader.api.call.assert_not_called()
        self.loader.upsert.return_value = "stage-transaction"
        self.loader.api.call.side_effect = RuntimeError("Write rejected")
        with self.assertRaisesRegex(RuntimeError, "Write rejected"):
            s1a.reset_stage_gate_transaction(self.loader, self.ctx)


if __name__ == "__main__":
    unittest.main()
