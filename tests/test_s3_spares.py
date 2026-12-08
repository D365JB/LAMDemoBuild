import copy
import pathlib
import re
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import load_seed
import prepare_s3_spares
from seed_ext import s3_spares


class MemoryApi:
    keys = {"opportunities": "opportunityid", "quotes": "quoteid", "quotedetails": "quotedetailid",
            "opportunityproducts": "opportunityproductid", "lam_sparesforecastlines": "lam_sparesforecastlineid",
            "lam_integrationlogs": "lam_integrationlogid", "lam_agentactions": "lam_agentactionid",
            "annotations": "annotationid", "tasks": "activityid", "products": "productid"}

    def __init__(self):
        self.data = {es: {} for es in self.keys}
        self.writes = []
        self.data["products"]["spares"] = {"productid": "spares", "_defaultuomid_value": "unit"}
        self.data["opportunities"]["s1cid"] = {"opportunityid": "s1cid", "lam_oppid": "12345", "estimatedvalue": 10000000}
        self.data["opportunities"]["s1deal"] = {"opportunityid": "s1deal", "lam_oppid": "70001"}
        for version in (1, 2):
            self.data["quotes"][f"s1v{version}"] = {
                "quoteid": f"s1v{version}", "lam_quoteversionid": f"400124_v{version}",
                "_opportunityid_value": "s1cid", "statecode": 0, "totalamount": 10000000,
            }

    def call(self, method, path, body=None, **kwargs):
        es, _, query = path.partition("?")
        match = re.fullmatch(r"(\w+)\(([^)]+)\)", es)
        es, rid = (match[1], match[2]) if match else (es, None)
        if method == "GET":
            if es.startswith("EntityDefinitions"):
                return {"value": []}
            values = list(self.data.get(es, {}).values())
            flt = query.partition("$filter=")[2].split("&")[0]
            if flt:
                # The scoped seed uses equality, prefixes, and the legacy services cleanup's OR of prefixes.
                terms = re.findall(r"startswith\((\w+),'([^']*)'\)|(\w+) eq '?([^' )]+)'?", flt)
                def matches(row):
                    tests = [str(row.get(prefix, "") or "").startswith(text) if prefix else str(row.get(col)) == value
                             for prefix, text, col, value in terms]
                    return any(tests) if " or " in flt else all(tests)
                values = [r for r in values if matches(r)]
            return {"value": copy.deepcopy(values)}
        self.writes.append((method, es, rid, copy.deepcopy(body)))
        if method == "DELETE":
            del self.data[es][rid]
            return {}
        if method == "POST":
            rid = f"new-{es}-{len(self.writes)}"
            self.data[es][rid] = {self.keys[es]: rid, "statecode": 0}
        row = self.data[es][rid]
        for key, value in body.items():
            if key.endswith("@odata.bind"):
                attr = key.removesuffix("@odata.bind")
                row["_" + attr + "_value"] = value.split("(")[1].rstrip(")") if value else None
            else:
                row[key] = value
        return copy.deepcopy(row)

    def exists(self, path):
        return False


class IsolatedSparesTests(unittest.TestCase):
    def setUp(self):
        self.api = MemoryApi()
        self.loader = load_seed.Loader(self.api)
        self.ctx = {
            "acct": {"100245": "account"}, "fab": {"FAB-1": "fab", "F1-DOCK2": "ship"},
            "prod": {"SVC-SPARES-FCST": "spares", "KIYO-GX": "kiyo", "FLEX-HX": "flex"},
            "pricelist": "prices", "opp": {}, "quote": {}, "asset": {},
        }
        self.before = copy.deepcopy(self.api.data)
        self.stage = patch("seed_ext.zzz_fix3._stage")
        self.stage.start()
        self.addCleanup(self.stage.stop)

    def seed(self):
        s3_spares.seed(self.loader, self.ctx)

    def assert_scenario1_unchanged(self):
        for es, ids in (("opportunities", ("s1cid", "s1deal")), ("quotes", ("s1v1", "s1v2"))):
            for rid in ids:
                self.assertEqual(self.api.data[es][rid], self.before[es][rid])

    def test_creates_independent_working_chain_with_all_five_consumption_tools(self):
        self.seed()
        cid = self.api.data["opportunities"][self.ctx["opp"][s3_spares.CID]]
        quote = self.api.data["quotes"][self.ctx["quote"][s3_spares.QUOTE]]
        self.assertEqual(cid["_lam_deal_value"], self.ctx["opp"][s3_spares.DEAL])
        self.assertIsNone(cid["_lam_parentopportunity_value"])
        self.assertEqual(quote["_opportunityid_value"], cid["opportunityid"])
        self.assertTrue(quote["lam_isprimary"])
        self.assertEqual(quote["lam_versiontype"], load_seed.ch("quote", "lam_versiontype", "Configured"))
        self.assertIsNone(quote["_lam_agreement_value"])
        tools = " ".join(line["lam_equipmentids"] for line in self.api.data["opportunityproducts"].values()).split()
        self.assertEqual(set(tools), set(s3_spares.TOOLS.split()))
        self.assertEqual(len(tools), 5)
        self.assertEqual(len(self.api.data["quotedetails"]), 1)
        self.assert_scenario1_unchanged()

    def test_services_reset_removes_only_isolated_forecast_output_and_revisions(self):
        self.seed()
        qid, cid = self.ctx["quote"][s3_spares.QUOTE], self.ctx["opp"][s3_spares.CID]
        self.api.data["quotes"][qid].update(lam_serviceconfig='{"result":{}}', lam_quoterelease=520000002)
        self.api.data["quotes"]["revision"] = {
            "quoteid": "revision", "lam_quoteversionid": "400144_v2", "_opportunityid_value": cid, "statecode": 0
        }
        for key, quote in (("s1forecast", "s1v1"), ("s3forecast", qid), ("revisionforecast", "revision")):
            self.api.data["lam_sparesforecastlines"][key] = {"lam_sparesforecastlineid": key, "_lam_quote_value": quote}
        with patch.object(load_seed, "rows", return_value=[]):
            load_seed.load_services(self.loader, self.ctx)
        self.assertEqual(set(self.api.data["lam_sparesforecastlines"]), {"s1forecast"})
        self.assertNotIn("revision", self.api.data["quotes"])
        self.assertEqual(self.ctx["quote"][s3_spares.QUOTE], qid)
        quote = self.api.data["quotes"][qid]
        self.assertIsNone(quote["lam_serviceconfig"])
        self.assertEqual(quote["lam_quoterelease"], 520000000)
        self.assertEqual(len(self.api.data["quotedetails"]), 1)
        self.assert_scenario1_unchanged()

    def test_deployment_prepare_leaves_existing_rehearsal_untouched(self):
        self.seed()
        self.api.writes.clear()
        prepare_s3_spares.prepare(self.api, apply=True)
        self.assertEqual(self.api.writes, [])

    def test_quotes_reset_preserves_seed_identity_and_restores_working_quote(self):
        self.seed()
        qid = self.ctx["quote"][s3_spares.QUOTE]
        self.ctx["quote"].update({"400124_v1": "s1v1", "400124_v2": "s1v2"})
        self.api.data["quotes"][qid]["lam_isprimary"] = False
        with patch.object(load_seed, "rows", return_value=[]):
            load_seed.load_quotes(self.loader, self.ctx)
        self.assertEqual(self.ctx["quote"][s3_spares.QUOTE], qid)
        self.assertTrue(self.api.data["quotes"][qid]["lam_isprimary"])
        self.assert_scenario1_unchanged()

    def test_missing_tool_product_prevents_partial_chain_creation(self):
        del self.ctx["prod"]["FLEX-HX"]
        with self.assertRaisesRegex(RuntimeError, "missing or inaccessible: FLEX-HX"):
            self.seed()
        self.assertEqual(self.api.writes, [])

    def test_conflicting_business_key_prevents_all_writes(self):
        self.api.data["opportunities"]["conflict"] = {"opportunityid": "conflict", "lam_oppid": s3_spares.DEAL}
        with self.assertRaisesRegex(RuntimeError, "already used"):
            self.seed()
        self.assertEqual(self.api.writes, [])

    def test_partial_deployment_is_not_silently_reset(self):
        self.api.data["opportunities"]["partial"] = {
            "opportunityid": "partial", "lam_oppid": s3_spares.DEAL, "description": s3_spares.MARKER
        }
        with self.assertRaisesRegex(RuntimeError, "Partial"):
            prepare_s3_spares.prepare(self.api, apply=True)
        self.assertEqual(self.api.writes, [])


if __name__ == "__main__":
    unittest.main()
