import ast
import datetime as dt
import json
import logging
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ServiceRevenueTests(unittest.TestCase):
    def setUp(self):
        self.quote = {"quoteid": "quote", "lam_quoteversionid": "400311_v1", "statecode": 0,
                      "_customerid_value": "account", "_opportunityid_value": "cid"}
        self.opps = {
            "cid": {"opportunityid": "cid", "lam_oppid": "12350", "_lam_deal_value": "deal",
                    "estimatedvalue": 0, "msdyn_forecastcategory": 100000002, "estimatedclosedate": "2027-01-31"},
            "deal": {"opportunityid": "deal", "lam_oppid": "70005", "lam_dealstatus": 0, "estimatedvalue": 0},
        }
        self.lines, self.log, self.forecasts, self.forecast_states = [], {}, [], []
        self.fail_extra = False
        self.fail_revenue = False
        self.fail_forecast = False
        self.serial = 0
        self.assets = [{"lam_equipmentid": eq, "msdyn_customerassetid": eq, "msdyn_name": eq, "pms": pms}
                       for eq, pms in [("23435", 6), ("64567", 6), ("567658", 4)]]
        self.products = {
            no: {"productid": no, "productnumber": no, "name": no, "price": price, "lam_unitcost": cost,
                 "_defaultuomid_value": "unit"}
            for no, price, cost in [("SVC-FLEET-MATCH", 20000, 12000),
                                    ("SVC-F-ETCHRATE", 1500, 800), ("SVC-F-UPTIME", 2500, 1500)]
        }
        self.env = {
            "dt": dt, "json": json, "logging": logging, "dv": self.dv, "_q": self.query, "_s": lambda s: s,
            "ASSET_COLS": "lam_equipmentid", "AGR_STATUS": {"Active": 1, "Estimate": 0},
            "AGR_TYPE": {"Default": 5}, "MARGIN_FLOOR": 35, "FIXED_PRICE": 2, "PAYTERMS": {"Net 30": (1,)},
            "LOG": {"Completed": 520000004, "Failed": 520000005}, "DEAL": {"Approved": 1, "Reopened": 2},
            "S3_MODEL": {"Variable Pricing": 1, "Transactional Spares Pricing": 0},
            "S3_QREL": {"Not released": 0}, "S3_FCAT": {100000002: "Best case"},
            "_quote_ctx": lambda qid: (self.quote, self.opps["cid"], self.opps.get("deal")),
            "_agreements": lambda aid: [{"msdyn_systemstatus": 1, "lam_contracttype": 0, "msdyn_enddate": "2028-01-01"}],
            "_pms": lambda asset: asset["pms"],
            "coverage_of": lambda asset, agrs, today: (
                (None, None, dt.date(2027, 3, 31), {"lam_contractnumber": "86501"})
                if asset["lam_equipmentid"] == "64567" else (None, None, None, None)),
            "_s3_released_guard": lambda *args: False,
            "_s3_cid_ctx": lambda qid: (self.quote, self.opps["cid"]),
            "_s3_prodno": lambda pid: "SVC-FLEET-MATCH",
            "_s3_price_on": lambda *args: (None, None), "_s3_price_note": lambda *args: {},
            "new_log": self.new_log,
        }
        self.load("integration/lam_integration.py", ["_d", "_months", "_add_months", "_done", "_deal_rollup", "services_configure"])
        self.env["_s3_prev_configure"] = self.env["services_configure"]
        self.load("integration/ext/s3.py", ["_s3_req", "_s3_publish_forecast", "_s3_after_price", "services_configure"])
        self.request = {
            "product": "SVC-FLEET-MATCH", "options": ["SVC-F-ETCHRATE", "SVC-F-UPTIME"],
            "agreedStart": "2027-01-01", "coterm": True, "paymentTerms": "Net 30",
            "addLabor": True, "laborHours": 120, "laborRate": 185, "addKit": True, "kitQty": 4, "kitPrice": 6500,
        }

    def load(self, filename, names):
        tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
        for name in names:
            fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
            exec(compile(ast.Module(body=[fn], type_ignores=[]), filename, "exec"), self.env)

    def query(self, path):
        if path.startswith("opportunityproducts?"):
            return [{"lam_equipmentids": "23435 64567 567658"}]
        if path.startswith("msdyn_customerassets?"):
            return [asset for asset in self.assets if "'" + asset["lam_equipmentid"] + "'" in path]
        if path.startswith("products?"):
            return [product for no, product in self.products.items() if "'" + no + "'" in path]
        if path.startswith("quotedetails?"):
            self.assertIn("_quoteid_value eq quote", path)
            return list(self.lines)
        if path.startswith("opportunities?"):
            self.assertIn("_lam_deal_value eq deal", path)
            return [opp for opp in self.opps.values() if opp.get("_lam_deal_value") == "deal"]
        raise AssertionError(path)

    def dv(self, method, path, body=None):
        if method == "GET" and path.startswith("lam_integrationlogs("):
            return dict(self.log)
        if method == "GET" and path.startswith("opportunities("):
            return dict(self.opps[path.split("(")[1].split(")")[0]])
        if method == "POST" and path == "quotedetails":
            if self.fail_extra and body.get("productdescription"):
                raise RuntimeError("Extra line write failed")
            self.serial += 1
            row = {**body, "quotedetailid": str(self.serial)}
            self.lines.append(row)
            return row
        if method == "DELETE" and path.startswith("quotedetails("):
            self.lines[:] = [row for row in self.lines if path != "quotedetails(" + row["quotedetailid"] + ")"]
            return
        if method == "PATCH":
            if path == "quotes(quote)":
                self.quote.update(body)
            elif path.startswith("quotedetails("):
                next(row for row in self.lines if path == "quotedetails(" + row["quotedetailid"] + ")").update(body)
            elif path.startswith("lam_integrationlogs("):
                self.log.update(body)
            elif path.startswith("opportunities("):
                if self.fail_revenue and body.get("estimatedvalue") == 4015400:
                    raise RuntimeError("Revenue write failed")
                self.opps[path.split("(")[1].split(")")[0]].update(body)
            else:
                raise AssertionError(path)
            return
        raise AssertionError((method, path))

    def new_log(self, system, operation, links, **kwargs):
        if operation == "ForecastPublish":
            if self.fail_forecast:
                raise RuntimeError("Forecast write failed")
            self.forecasts.append(kwargs["request"])
            self.forecast_states.append({
                "quote": self.line_total(), "cid": self.opps["cid"]["estimatedvalue"],
                "configuration": json.loads(self.quote["lam_serviceconfig"])["result"]["totals"]["net"],
                "deal": self.opps.get("deal", {}).get("estimatedvalue"),
            })

    def line_total(self):
        return round(sum(round(row["quantity"] * row["priceperunit"], 2) for row in self.lines), 2)

    def configure(self):
        self.env["services_configure"]("log", {"_lam_quote_value": "quote", "lam_request": json.dumps(self.request)})

    def test_selected_extras_sync_quote_cid_deal_and_forecast(self):
        for labor, kits, total, count in [(True, True, 4015400, 5), (True, False, 3989400, 4),
                                           (False, True, 3993200, 4), (False, False, 3967200, 3)]:
            with self.subTest(labor=labor, kits=kits):
                self.request.update(addLabor=labor, addKit=kits)
                self.configure()
                self.assertEqual(len(self.lines), count)
                self.assertEqual(self.line_total(), total)
                self.assertEqual(self.opps["cid"]["estimatedvalue"], total)
                self.assertEqual(self.opps["deal"]["estimatedvalue"], total)
                self.assertEqual(self.forecasts[-1]["value"], total)
                self.assertEqual(self.forecast_states[-1], {"quote": total, "cid": total, "configuration": total, "deal": total})
                totals = json.loads(self.quote["lam_serviceconfig"])["result"]["totals"]
                self.assertEqual(totals["serviceNet"], 3967200)
                self.assertEqual(totals["net"], total)
                self.assertEqual(totals["additionalNet"], total - 3967200)
                self.assertEqual(totals["margin"], self.opps["cid"]["lam_margin"])
                self.assertEqual(json.loads(self.log["lam_response"])["totals"]["net"], total)

    def test_reconfiguration_does_not_accumulate_extras_and_removing_them_resyncs_revenue(self):
        self.configure()
        original_cost = self.opps["deal"]["lam_costsnapshot"]
        original_margin = self.opps["cid"]["lam_margin"]
        self.configure()
        self.assertEqual(len(self.lines), 5)
        self.assertEqual(self.forecasts[-1]["value"], 4015400)
        self.request.update(addLabor=False, addKit=False)
        self.configure()
        self.assertEqual(len(self.lines), 3)
        self.assertEqual(self.opps["deal"]["estimatedvalue"], 3967200)
        self.assertEqual(self.forecasts[-1]["value"], 3967200)
        self.assertEqual(self.opps["deal"]["lam_costsnapshot"], original_cost)
        self.assertEqual(self.opps["cid"]["lam_margin"], original_margin)

    def test_deal_preserves_revenue_from_its_other_cids(self):
        self.opps["other"] = {"opportunityid": "other", "_lam_deal_value": "deal",
                              "estimatedvalue": 250000, "lam_margin": 30}
        self.configure()
        self.assertEqual(self.opps["deal"]["estimatedvalue"], 4265400)
        self.assertEqual(self.opps["other"]["estimatedvalue"], 250000)
        self.assertEqual(self.forecasts[-1]["value"], 4015400)
        self.assertEqual(self.forecast_states[-1]["deal"], 4265400)

    def test_quote_without_parent_deal_still_syncs_cid_and_forecast(self):
        del self.opps["deal"]
        self.opps["cid"].pop("_lam_deal_value")
        self.configure()
        self.assertEqual(self.opps["cid"]["estimatedvalue"], 4015400)
        self.assertEqual(self.forecasts[-1]["value"], 4015400)

    def test_failed_extra_revenue_or_forecast_write_marks_operation_failed(self):
        for failure in ("fail_extra", "fail_revenue", "fail_forecast"):
            with self.subTest(failure=failure):
                self.setUp()
                setattr(self, failure, True)
                with self.assertLogs(level="ERROR"):
                    self.configure()
                self.assertEqual(self.log["lam_logstatus"], self.env["LOG"]["Failed"])
                self.assertIn("failed", self.log["lam_businessstate"])
                self.assertEqual(self.forecasts, [])

    def test_failed_base_configuration_does_not_sync_or_publish(self):
        self.quote["statecode"] = 1
        self.configure()
        self.assertEqual(self.log["lam_logstatus"], self.env["LOG"]["Failed"])
        self.assertEqual(self.lines, [])
        self.assertEqual(self.opps["cid"]["estimatedvalue"], 0)
        self.assertEqual(self.forecasts, [])


if __name__ == "__main__":
    unittest.main()
