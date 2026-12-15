import copy
import pathlib
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "provision"))
import reset_s1_package


class SceneResetTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "opportunities": [
                {"opportunityid": k, "lam_oppid": k, "lam_opptype": 520000002 if k.startswith("23") else 520000001,
                 "lam_bookedvalue": 11000000 if k == "23458" else 0,
                 "_lam_deal_value": "70001" if k in ("23457", "23458") else None}
                for k in ("70001", "70012", "23457", "23458", "90002", "23456")
            ],
            "quotes": [
                {"quoteid": "q1", "lam_quoteversionid": "400231_v1", "statecode": 0, "totalamount": 9800000},
                {"quoteid": "q2", "lam_quoteversionid": "400231_v2", "statecode": 0, "totalamount": 10220000},
                {"quoteid": "qOther", "lam_quoteversionid": "400123_v5", "statecode": 0, "totalamount": 10570000},
            ],
            "lam_bookings": [
                {"lam_bookingid": "b780", "lam_ponumber": "4500098780", "_lam_opportunity_value": "23457"},
                {"lam_bookingid": "b778", "lam_ponumber": "4500098778", "lam_bookingstatus": 520000004, "lam_sapsoid": "keep"},
            ],
            "lam_slotrequests": [{"lam_slotrequestid": "slot", "lam_name": "CTL-610047"}],
            "quotedetails": [{"quotedetailid": "line1", "_quoteid_value": "q1", "lineitemnumber": 1}],
            "salesorders": [{"salesorderid": "order778", "lam_customerpo": "4500098778"}],
            "lam_integrationlogs": [{"lam_integrationlogid": "keep-log778", "_lam_opportunity_value": "23458",
                                     "_lam_booking_value": "b778", "lam_operation": "POIntake"}],
            "emails": [{"activityid": "revised-email", "subject": "Revised order confirmation: your PO 4500098780",
                        "_regardingobjectid_value": "b780"}],
            "tasks": [{"activityid": "keep-task778", "_regardingobjectid_value": "23458", "subject": "Order acknowledgement"}],
            "emails": [], "annotations": [], "lam_agentactions": [],
        }
        self.writes = []
        self.active = False
        self.fail_write = False
        self.log_sequence = 0

    def call(self, method, path, body=None, **kwargs):
        if method == "GET" and "(" not in path.split("?")[0]:
            es = path.split("?")[0]
            records = self.data[es]
            if es == "lam_integrationlogs" and "lam_operation ne 'RequestApproval'" in path:
                return {"value": [{"lam_operation": "GetCost"}] if self.active else []}
            if "startswith(lam_quoteversionid,'400123_v')" in path:
                records = [r for r in records if r["lam_quoteversionid"].startswith("400123_v") or r["lam_quoteversionid"] == "400232_v1"]
            elif "startswith(lam_quoteversionid,'400231_v')" in path:
                records = [r for r in records if r["lam_quoteversionid"].startswith("400231_v")]
            else:
                match = re.search(r"\$filter=(\w+) eq '?([^' &]+)", path)
                if match:
                    records = [r for r in records if str(r.get(match[1])) == match[2]]
                if "lam_ponumber ne '4500098780'" in path:
                    records = [r for r in records if r["lam_ponumber"] != "4500098780"]
                if " and lam_operation eq 'S1BJoinDeal'" in path:
                    records = [r for r in records if r["lam_operation"] == "S1BJoinDeal"]
                if " and lam_name eq '" in path:
                    name = path.split(" and lam_name eq '")[1].rsplit("'", 1)[0].replace("''", "'")
                    records = [r for r in records if r.get("lam_name") == name]
            return {"value": copy.deepcopy(records)}
        if path.startswith("EntityDefinitions"):
            return {"value": []}
        if method == "POST" and path.startswith("lam_integrationlogs?"):
            if self.fail_write:
                raise RuntimeError("Write rejected")
            self.log_sequence += 1
            rid = f"seeded-history-{self.log_sequence}"
            row = {"lam_integrationlogid": rid}
            self.data["lam_integrationlogs"].append(row)
            self.call("PATCH", f"lam_integrationlogs({rid})", body)
            return {"lam_integrationlogid": rid}
        es, rid = path.split("(", 1)
        rid = rid.split(")")[0]
        pk = {"tasks": "activityid", "emails": "activityid"}.get(es, {
            "opportunities": "opportunityid", "quotes": "quoteid", "quotedetails": "quotedetailid",
            "salesorders": "salesorderid", "annotations": "annotationid",
        }.get(es, es.removesuffix("s") + "id"))
        row = next(r for r in self.data[es] if r[pk] == rid)
        if method == "GET":
            return copy.deepcopy(row)
        if self.fail_write:
            raise RuntimeError("Write rejected")
        self.writes.append((method, es, rid))
        if method == "DELETE":
            self.data[es].remove(row)
        else:
            for key, value in body.items():
                if key.endswith("@odata.bind"):
                    row["_" + key.removesuffix("@odata.bind") + "_value"] = value.split("(")[1][:-1] if value else None
                else:
                    row[key] = value
        return {}

    def test_scoped_reset_preserves_existing_booking_and_wrong_family_and_is_repeatable(self):
        before = copy.deepcopy(self.data)
        with patch.object(reset_s1_package, "Api"):
            reset_s1_package.reset(self, apply=True)
            reset_s1_package.reset(self, apply=True)
        donor = next(r for r in self.data["opportunities"] if r["lam_oppid"] == "70012")
        self.assertEqual(donor["lam_bookedvalue"], 11000000)
        transaction = next(r for r in self.data["opportunities"] if r["lam_oppid"] == "23457")
        self.assertIsNone(transaction["_lam_deal_value"])
        self.assertEqual(transaction["msdyn_forecastcategory"], 100000002)
        self.assertEqual(next(r for r in self.data["lam_bookings"] if r["lam_ponumber"] == "4500098778"), before["lam_bookings"][1])
        self.assertEqual(next(r for r in self.data["quotes"] if r["quoteid"] == "qOther"), before["quotes"][2])
        self.assertEqual([row for row in self.data["lam_integrationlogs"] if row["_lam_opportunity_value"] != "70001"],
                         before["lam_integrationlogs"])
        history = [row for row in self.data["lam_integrationlogs"] if row["_lam_opportunity_value"] == "70001"]
        self.assertEqual(len(history), 2)
        self.assertTrue(all(row["lam_logstatus"] == 520000004 for row in history))
        self.assertEqual(self.data["tasks"], before["tasks"])
        self.assertEqual(self.data["emails"], [])
        self.assertFalse(any(rid in ("qOther", "b778", "order778", "23456") for _, _, rid in self.writes))
        self.assertEqual(len([r for r in self.data["quotes"] if r["lam_quoteversionid"].startswith("400231_v")]), 1)

    def test_preflight_has_no_writes_and_blocks_active_operations(self):
        reset_s1_package.reset(self)
        self.assertEqual(self.writes, [])
        self.active = True
        with self.assertRaisesRegex(RuntimeError, "still running"):
            reset_s1_package.reset(self, apply=True)
        self.assertEqual(self.writes, [])

    def test_write_failures_are_reported(self):
        self.fail_write = True
        with self.assertRaisesRegex(RuntimeError, "Write rejected"):
            reset_s1_package.reset(self, apply=True)


if __name__ == "__main__":
    unittest.main()
