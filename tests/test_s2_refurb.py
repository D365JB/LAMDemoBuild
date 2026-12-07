import ast
import json
import pathlib
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
from seed_ext.zzz_fix2 import PO
import prepare_s2_refurb


class RefurbCapacityTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((ROOT / "integration" / "lam_integration.py").read_text(encoding="utf-8"))
        original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Intake")
        methods = [n for n in original.body if isinstance(n, ast.FunctionDef) and n.name in ("ref_quote", "booked_qty")]
        module = ast.Module(body=[ast.ClassDef(name="Intake", bases=[], keywords=[], body=methods, decorator_list=[])],
                            type_ignores=[])
        self.bookings = [{"id": "scenario1", "quote": "old", "lam_bookingstatus": 520000004,
                          "lam_poextract": json.dumps({"lines": [{"material": "CFG-KGX-4", "qty": 1}]})}]
        self.env = {"json": json, "BOOKED": (520000003, 520000004), "VERSION": {"Configured": 520000000},
                    "_s": lambda v: v, "_ref_id": lambda v: v.removeprefix("FID "),
                    "fv": lambda row, key: "Accepted", "PRICE_TOLERANCE": 0.005}
        self.env["_q"] = self.query
        self.env["dv"] = lambda *args: {"opportunityid": "s2", "lam_oppid": "23468", "name": "Refurb",
                                      "_ownerid_value": "owner"}
        exec(compile(ast.fix_missing_locations(module), "Intake", "exec"), self.env)
        self.intake = self.env["Intake"]()
        self.intake.bid = "current"
        self.intake.po = json.loads(json.dumps(PO))
        self.intake.acct = {"accountid": "customer"}
        self.intake.note = lambda *args: None

    def query(self, path):
        if path.startswith("quotes?"):
            return [{"quoteid": "new", "lam_isprimary": True, "lam_versiontype": 520000002,
                     "_customerid_value": "customer", "_opportunityid_value": "s2"}]
        if path.startswith("quotedetails?"):
            return [{"quantity": 1, "lam_finalprice": 6000000, "productid": {"productnumber": "CFG-KGX-4"}}]
        if path.startswith("lam_bookings?"):
            return [b for b in self.bookings if f"eq {b['quote']} " in path and b["id"] != self.intake.bid]
        raise AssertionError(path)

    def test_scenario1_booking_does_not_consume_scenario2_quote(self):
        self.assertIsNone(self.intake.ref_quote())
        self.assertEqual(self.intake.opp["lam_oppid"], "23468")

    def test_second_po_still_cannot_overbook_scenario2_quote(self):
        self.bookings.append({**self.bookings[0], "id": "another", "quote": "new"})
        self.assertEqual(self.intake.ref_quote()[0], "Held")

    def test_rerunning_same_booking_does_not_consume_its_own_quantity(self):
        self.bookings.append({**self.bookings[0], "id": "current", "quote": "new"})
        self.assertIsNone(self.intake.ref_quote())


class SetupTests(unittest.TestCase):
    def test_pdf_renderer_failure_prevents_all_live_writes(self):
        loader = Mock()
        loader.find.side_effect = [None, None, None, "booking"]
        loader.q.side_effect = [[{"lam_bookingstatus": 520000002, "lam_poquoteref": "400127_v1",
                                  "lam_pooppref": "FID 23460"}], []]
        api = Mock()
        with patch.object(prepare_s2_refurb, "Loader", return_value=loader), \
             patch.object(prepare_s2_refurb, "render_po", side_effect=RuntimeError("Renderer unavailable")), \
             patch.object(prepare_s2_refurb, "seed_refurb") as seed:
            with self.assertRaisesRegex(RuntimeError, "Renderer unavailable"):
                prepare_s2_refurb.prepare(api, True)
        seed.assert_not_called()
        api.call.assert_not_called()

    def test_interrupted_setup_repairs_pdf_without_resetting_the_new_chain(self):
        loader = Mock()
        loader.find.side_effect = ["opp", "deal", "quote", "booking"]
        loader.q.side_effect = [[{"lam_bookingstatus": 520000000, "lam_poquoteref": "400134_v1",
                                 "lam_pooppref": "FID 23468"}], [{"annotationid": "pdf", "notetext": None}]]
        api = Mock()
        with patch.object(prepare_s2_refurb, "Loader", return_value=loader), \
             patch.object(prepare_s2_refurb, "render_po", return_value={"documentbody": "updated"}), \
             patch.object(prepare_s2_refurb, "seed_refurb") as seed:
            prepare_s2_refurb.prepare(api, True)
        seed.assert_not_called()
        self.assertEqual(api.call.call_args_list[-1].args[:2], ("PATCH", "annotations(pdf)"))


if __name__ == "__main__":
    unittest.main()
