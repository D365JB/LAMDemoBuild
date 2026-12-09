import copy
import pathlib
import re
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import load_seed


class SlotApi:
    keys = {"lam_slotrequests": "lam_slotrequestid", "quotes": "quoteid",
            "lam_integrationlogs": "lam_integrationlogid", "tasks": "activityid", "annotations": "annotationid"}

    def __init__(self):
        self.data = {es: {} for es in self.keys}
        self.writes = []
        for rid, name, opp in (("baseline", "CTL-610045", "s1"), ("old", "CTL-993319", "s1"),
                               ("orphan", "CTL-838662", "s1"), ("s2slot", "CTL-610200", "s2"),
                               ("s1bslot", "CTL-610047", "s1b")):
            self.data["lam_slotrequests"][rid] = {
                "lam_slotrequestid": rid, "lam_name": name, "_lam_opportunity_value": opp,
                "_lam_quote_value": None,
            }
            self.data["lam_integrationlogs"][rid] = {
                "lam_integrationlogid": rid, "_lam_slotrequest_value": rid,
            }
            self.data["tasks"][rid] = {"activityid": rid, "_regardingobjectid_value": rid}
            self.data["annotations"][rid] = {"annotationid": rid, "_objectid_value": rid}
        for version in (1, 2, 3):
            self.data["quotes"][f"v{version}"] = {"quoteid": f"v{version}", "_lam_slotrequest_value": "old"}
        self.data["quotes"]["other"] = {"quoteid": "other", "_lam_slotrequest_value": "s2slot"}
        self.data["quotes"]["accepted"] = {"quoteid": "accepted", "_lam_slotrequest_value": "old", "statecode": 2}

    def call(self, method, path, body=None, **kwargs):
        target, _, query = path.partition("?")
        match = re.fullmatch(r"(\w+)\(([^)]+)\)", target)
        es, rid = (match[1], match[2]) if match else (target, None)
        if method == "GET":
            values = list(self.data[es].values())
            flt = query.partition("$filter=")[2].split("&")[0]
            if flt:
                col, value = flt.split(" eq ")
                values = [r for r in values if str(r.get(col)) == value.strip("'")]
            return {"value": copy.deepcopy(values)}
        self.writes.append((method, target, copy.deepcopy(body)))
        if method == "DELETE":
            if es == "lam_slotrequests":
                assert not any(r.get("_lam_slotrequest_value") == rid for r in self.data["lam_integrationlogs"].values())
                assert not any(r.get("_regardingobjectid_value") == rid for r in self.data["tasks"].values())
                assert not any(r.get("_objectid_value") == rid for r in self.data["annotations"].values())
                for quote in self.data["quotes"].values():
                    if quote.get("_lam_slotrequest_value") == rid:
                        quote["_lam_slotrequest_value"] = None
            del self.data[es][rid]
            return {}
        if method != "PATCH":
            raise AssertionError(method)
        row = self.data[es][rid]
        if es == "quotes" and row.get("statecode") == 2:
            raise RuntimeError("The quote is read-only.")
        for key, value in body.items():
            if key.endswith("@odata.bind"):
                row["_" + key.removesuffix("@odata.bind") + "_value"] = value.split("(")[1][:-1] if value else None
            else:
                row[key] = value
        return {}

class SlotResetTests(unittest.TestCase):
    def setUp(self):
        self.api = SlotApi()
        self.loader = load_seed.Loader(self.api)
        self.loader.nav_cache.update({("quote", "lam_slotrequest", None): "lam_slotrequest",
                                      ("lam_slotrequest", "lam_opportunity", None): "lam_opportunity",
                                      ("lam_slotrequest", "lam_quote", None): "lam_quote"})
        self.ctx = {"opp": {"23456": "s1"}, "quote": {f"400123_v{v}": f"v{v}" for v in (1, 2, 3)}}

    def test_removes_previous_runs_including_slots_whose_quotes_were_already_deleted(self):
        before = copy.deepcopy(self.api.data)
        load_seed.load_slot_requests(self.loader, self.ctx)
        self.assertEqual(set(self.api.data["lam_slotrequests"]), {"baseline", "s2slot", "s1bslot"})
        for es in ("lam_integrationlogs", "tasks", "annotations"):
            self.assertEqual(self.api.data[es], {k: v for k, v in before[es].items() if k not in ("old", "orphan")})
        for rid in ("s2slot", "s1bslot"):
            self.assertEqual(self.api.data["lam_slotrequests"][rid], before["lam_slotrequests"][rid])
        self.assertEqual(self.api.data["quotes"]["other"], before["quotes"]["other"])
        self.assertIsNone(self.api.data["quotes"]["accepted"]["_lam_slotrequest_value"])
        for v in (1, 2, 3):
            self.assertEqual(self.api.data["quotes"][f"v{v}"]["_lam_slotrequest_value"], "baseline")
        self.assertEqual(self.api.data["lam_slotrequests"]["baseline"]["lam_slotstatus"], 520000005)
        self.api.writes.clear()
        load_seed.load_slot_requests(self.loader, self.ctx)
        self.assertFalse(any(method == "DELETE" for method, *_ in self.api.writes))

    def test_cleanup_failure_stops_reset_instead_of_reporting_success(self):
        call = self.api.call

        def fail(method, path, *args, **kwargs):
            if method == "DELETE" and path == "lam_integrationlogs(old)":
                raise RuntimeError("delete denied")
            return call(method, path, *args, **kwargs)

        with patch.object(self.api, "call", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "delete denied"):
                load_seed.load_slot_requests(self.loader, self.ctx)
        self.assertIn("old", self.api.data["lam_slotrequests"])

    def test_missing_opportunity_prevents_unscoped_cleanup(self):
        self.ctx["opp"].clear()
        with self.assertRaisesRegex(RuntimeError, "opportunity 23456 is missing"):
            load_seed.load_slot_requests(self.loader, self.ctx)
        self.assertEqual(self.api.writes, [])


if __name__ == "__main__":
    unittest.main()
