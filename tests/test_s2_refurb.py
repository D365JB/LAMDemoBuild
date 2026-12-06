import ast
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
from seed_ext.zzz_fix2 import PO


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


if __name__ == "__main__":
    unittest.main()
