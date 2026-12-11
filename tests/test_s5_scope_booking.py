import ast
import datetime as dt
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FV = "@OData.Community.Display.V1.FormattedValue"


def load_functions(path, names, env, assignments=()):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in assignments for t in n.targets)]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)


def _dtp(s):
    return dt.datetime.fromisoformat(s.replace("Z", ""))


class BookExtraTests(unittest.TestCase):
    """BR: recording the customer PO keeps the checked-in engineer and books the extra hours after the current booking."""

    def setUp(self):
        self.booked, self.patched = [], []
        res = {k: {"bookableresourceid": f"r-{k}", "name": n, "lam_resourcekey": k,
                   "chars": {"Kiyo GX L2", "ExportControl-EC-2", "Badge-F1"}}
               for k, n in (("ENG-PN", "Priya Nair"), ("ENG-JA", "Joseph Aurore"), ("COBOT-01", "Dextro Cobot"))}
        busy = {("r-ENG-PN",): [{"name": "34560 ENG-PN"}]}
        self.env = {
            "dt": dt, "fv": lambda r, c: r.get(f"{c}{FV}"), "_dtp": _dtp, "FTF": {"ENG-PN": 0.91, "ENG-JA": 0.88}, "EXPORT_REQ": {},
            "_asset": lambda a: {"_msdyn_functionallocation_value": "fl"}, "_model": lambda a: "Kiyo GX", "_fab_of": lambda f: "F1",
            "_resources": lambda: res, "_who": lambda log: "James", "SCHED": {"Released": 1},
            "_busy": lambda rid, s, e, ignore_wo=None: busy.get((rid,), []),
            "_book": lambda name, rid, wid, s, e: self.booked.append((name, rid, s, e)),
            "dv": lambda m, p, b=None: self.patched.append((m, p, b)),
            "_q": self.q,
        }
        load_functions(ROOT / "integration" / "lam_integration.py", {"_checked_in", "_book_extra"}, self.env, ("BK_CHECKED_IN",))

    def q(self, path):
        if path.startswith("msdyn_workorderservicetasks"):
            return [{"msdyn_name": "Replace ESC", "msdyn_estimatedduration": 360, "lam_safety": None},
                    {"msdyn_name": "Scope change: chuck worn", "msdyn_estimatedduration": 240, "lam_safety": "P-10001 weighs 38 kg: COBOT-01"}]
        return [{"name": "WO25 ENG-PN", "starttime": "2027-01-10T04:15:00Z", "endtime": "2027-01-10T10:15:00Z", "_resource_value": "r-ENG-PN",
                 f"_resource_value{FV}": "Priya Nair", f"_bookingstatus_value{FV}": "In Progress"}]

    def test_keeps_checked_in_engineer_and_books_extra_hours_after(self):
        w = {"msdyn_workorderid": "w1", "msdyn_name": "WO25", "_msdyn_customerasset_value": "a", "_msdyn_functionallocation_value": "fl"}
        slot, trail = self.env["_book_extra"](w, {})
        self.assertTrue(slot.startswith("+4 h booked for shift 2: Joseph Aurore + Dextro Cobot COBOT-01 2027-01-10 10:15-14:15 UTC"), slot)
        self.assertIn("existing booking kept: Priya Nair 2027-01-10 04:15-10:15 UTC (checked in)", slot)
        self.assertTrue(trail[0].startswith("Priya Nair (ENG-PN, first-time-fix 91%): SELECTED"))
        self.assertEqual([b[1] for b in self.booked], ["r-ENG-JA", "r-COBOT-01"])
        self.assertFalse([p for p in self.patched if p[0] == "DELETE"])


class EntitlementMatchTests(unittest.TestCase):
    """BM: the WO's entitlement is the active one on the tool + contract whose dates contain the event date."""

    def test_matches_on_dates_not_name(self):
        rows = [{"entitlementid": "e-old", "name": "ENT-OLD", "startdate": "2025-01-01T00:00:00Z", "enddate": "2026-01-01T00:00:00Z"},
                {"entitlementid": "e-svc", "name": "ENT-ZZ-S5T-AGR1-SVC", "startdate": "2026-12-01T08:00:00Z", "enddate": "2028-01-01T08:00:00Z"}]
        seen = []
        env = {"dt": dt, "_dtp": _dtp, "_q": lambda p: seen.append(p) or rows}
        load_functions(ROOT / "integration" / "ext" / "s5a.py", {"_s5_entitlement"}, env)
        self.assertEqual(env["_s5_entitlement"]("a1", "g1", dt.datetime(2027, 1, 10, 4))["name"], "ENT-ZZ-S5T-AGR1-SVC")
        self.assertIsNone(env["_s5_entitlement"]("a1", "g1", dt.datetime(2028, 6, 1)))
        self.assertIn("_lam_asset_value eq a1 and _lam_agreement_value eq g1 and statecode eq 1", seen[0])


if __name__ == "__main__":
    unittest.main()
