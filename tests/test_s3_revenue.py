import ast
import datetime as dt
import json
import logging
import pathlib
import re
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
            "dt": dt, "json": json, "re": re, "logging": logging, "dv": self.dv, "_q": self.query, "_s": lambda s: s,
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
        self.load("integration/ext/s3.py", ["_s3_req", "_s3_publish_forecast", "_s3_carry_proposal", "_s3_after_price", "services_configure"])
        self.request = {
            "product": "SVC-FLEET-MATCH", "options": ["SVC-F-ETCHRATE", "SVC-F-UPTIME"],
            "agreedStart": "2027-01-01", "coterm": True, "paymentTerms": "Net 30",
            "addLabor": True, "laborHours": 120, "laborRate": 185, "addKit": True, "kitQty": 4, "kitPrice": 6500,
        }

    def load(self, filename, names):
        tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
        for name in names:
            fn = next(node for node in tree.body if
                      (isinstance(node, ast.FunctionDef) and node.name == name) or
                      (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)))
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

    def test_live_revision_flow_reprices_v2_and_carries_only_a_review_required_draft(self):
        self.configure()
        self.quote.update(lam_propsummary="Original narrative [[TABLE]]", lam_propscope="Three tools",
                          lam_propvalue="Uptime", lam_propassumptions="Review terms",
                          lam_proposaldata='{"terms":"Net 30"}', lam_proposalstatus=1, lam_quoterelease=2)
        source = dict(self.quote)
        source_lines = list(self.lines)
        queued = []
        original_dv, original_query, original_log = self.dv, self.query, self.new_log

        def query(path):
            if path.startswith("quotes?"):
                exists = re.search(r"lam_quoteversionid eq '([^']+)'", path)
                if exists:
                    return [row for row in [source, self.quote] if row["lam_quoteversionid"] == exists[1]]
                return [{**source, "_customerid_value": "other", "lam_propsummary": "WRONG ACCOUNT"},
                        {**source, "lam_quoteversionid": "400312_v1", "lam_propsummary": "WRONG FAMILY"},
                        source, self.quote]
            return original_query(path)

        def dv(method, path, body=None):
            if method == "GET" and path.startswith("quotes("):
                return dict(source if path.startswith("quotes(quote)") else self.quote)
            if method == "POST" and path.startswith("quotes?"):
                self.quote = {**body, "quoteid": "quote2", "statecode": 0,
                              "_opportunityid_value": "cid", "_customerid_value": "account"}
                self.lines = []
                return {"quoteid": "quote2"}
            if method == "PATCH" and path == "quotes(quote)":
                source.update(body)
                return
            result = original_dv(method, path.replace("quotes(quote2)", "quotes(quote)"), body)
            if path == "quotedetails" or path.startswith("quotedetails("):
                for line in self.lines:
                    line["extendedamount"] = round(line["quantity"] * line["priceperunit"], 2)
                self.quote["totalamount"] = self.line_total()
            return result

        def new_log(system, operation, links, **kwargs):
            if operation == "Configure":
                queued.append(kwargs["request"])
            else:
                original_log(system, operation, links, **kwargs)

        self.env.update(dv=dv, _q=query, new_log=new_log, PROPOSAL={"Draft": 0, "Released": 1},
                        fv=lambda row, key: "Net 90" if row.get(key) == 90 else "Net 30",
                        VERSION={"Configured": 520000000})
        self.env["PAYTERMS"]["Net 90"] = (90,)
        self.load("integration/lam_integration.py", ["PROP_LINE_COLS", "_prop_lines", "_prop_snapshot", "_prop_match", "dealdesk_releaseproposal"])
        self.load("integration/ext/s3.py", ["services_revisequote"])
        self.env["services_revisequote"]("revision-log", {
            "_lam_quote_value": "quote", "lam_request": json.dumps({"changes": {"paymentTerms": "Net 90"}})})
        self.assertEqual(self.quote["lam_quoteversionid"], "400311_v2")
        self.assertEqual(self.quote["lam_quoterelease"], 0)
        self.env["services_configure"]("price-log", {"_lam_quote_value": "quote2", "lam_request": json.dumps(queued[0])})
        self.assertEqual(self.log["lam_logstatus"], self.env["LOG"]["Completed"])
        snapshot = json.loads(self.quote["lam_proposaldata"])
        self.assertEqual(snapshot["terms"], "Net 90")
        self.assertEqual(snapshot["total"], 4015400)
        self.assertEqual(len(snapshot["lines"]), 5)
        self.assertEqual(snapshot["carriedFrom"], "400311_v1")
        self.assertTrue(snapshot["reviewRequired"])
        self.assertEqual(self.quote["lam_propsummary"], source["lam_propsummary"])
        self.assertEqual(self.quote["lam_proposalstatus"], 0)
        self.assertEqual(source["lam_proposalstatus"], 1)
        self.assertEqual(source["lam_quoterelease"], 2)
        self.assertEqual(len(source_lines), 5)
        self.opps["deal"]["lam_dealstatus"] = self.env["DEAL"]["Approved"]
        self.env["dealdesk_releaseproposal"]("release-log", {"_lam_quote_value": "quote2"})
        self.assertEqual(self.log["lam_logstatus"], self.env["LOG"]["Failed"])
        self.assertIn("regenerate", self.log["lam_businessstate"])
        self.assertEqual(self.quote["lam_proposalstatus"], 0)
        regenerated = self.env["_prop_snapshot"](self.quote, self.lines)
        self.quote["lam_proposaldata"] = json.dumps(regenerated)
        self.env["dealdesk_releaseproposal"]("release-log", {"_lam_quote_value": "quote2"})
        self.assertEqual(self.log["lam_logstatus"], self.env["LOG"]["Completed"])
        self.assertEqual(self.quote["lam_proposalstatus"], 1)

    def test_existing_current_proposal_is_not_overwritten_by_prior_narrative(self):
        self.quote.update(lam_quoteversionid="400311_v2", lam_proposaldata='{"path":"AI"}')
        self.env["dv"] = lambda *args: {"lam_proposaldata": self.quote["lam_proposaldata"]}
        self.env["_q"] = lambda path: self.fail("A current proposal must not query or copy prior narratives")
        self.env["_s3_carry_proposal"]("quote")
        self.assertEqual(self.quote["lam_proposaldata"], '{"path":"AI"}')


class RenewalApprovalTests(unittest.TestCase):
    def setUp(self):
        self.lines = [{"priceperunit": 257.5, "description": "1,080,000 RF-min/yr (priced per 1,000 RF-min)"}]
        self.rules = [
            {"lam_name": name, "lam_dimension": dimension, "lam_threshold": threshold,
             "lam_approverrole": role, "lam_sequence": sequence, "lam_appliesto": "Services"}
            for name, dimension, threshold, role, sequence in [
                ("Services margin below floor", "Margin", 35, "Services Finance", 1),
                ("Renewal price outside band", "Price Band", 0, "Services Finance", 1),
                ("Services Finance review", "Deal Value", 0, "Services Finance", 1),
                ("Services BD Executive", "Deal Value", 0, "Services BD Executive", 2),
                ("Results-based contract", "Contract Type", 10, "Services Operations", 3),
            ]
        ]
        self.env = {
            "_q": self.query, "dv": lambda method, path: {"value": self.rules},
            "fv": lambda row, field: row.get(field), "APPLIES": {"Services": "Services"},
        }
        source = ast.parse((ROOT / "integration" / "lam_integration.py").read_text(encoding="utf-8-sig"))
        for name in ("price_band", "is_results", "rule_fires", "results_auto", "required_roles"):
            fn = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == name)
            exec(compile(ast.Module(body=[fn], type_ignores=[]), "lam_integration.py", "exec"), self.env)

    def query(self, path):
        if path.startswith("opportunities?"):
            self.assertIn("_lam_deal_value eq deal", path)
            return [{"opportunityid": "cid", "lam_pricemin": 0.24, "lam_pricemax": 0.28}]
        if path.startswith("quotes?"):
            self.assertIn("_opportunityid_value eq cid and lam_isprimary eq true", path)
            return [{"quoteid": "quote"}]
        if path.startswith("quotedetails?"):
            self.assertIn("_quoteid_value eq quote", path)
            return self.lines
        raise AssertionError(path)

    def approval(self, low=20.7, margin=43.1):
        deal = {"opportunityid": "deal", "lam_dealtype": "Services"}
        inputs = {
            "Deal Value": 278100, "Contract Type": "Results-Based", "Low-Case Margin": low,
            "Margin": margin, "Price Band": self.env["price_band"](deal),
        }
        auto = {}
        roles = self.env["required_roles"](deal, inputs, auto)
        return inputs, roles, auto

    def test_subcent_renewal_and_band_boundaries_auto_approve_in_economic_units(self):
        for rate in (240, 257.5, 280):
            with self.subTest(stored_rate=rate):
                self.lines[0]["priceperunit"] = rate
                inputs, roles, auto = self.approval()
                self.assertEqual(inputs["Price Band"], 0)
                self.assertEqual(roles, [])
                self.assertEqual(auto["threshold"], 10)

    def test_022_request_still_routes_finance_bd_and_operations_scaled_or_unscaled(self):
        for rate, description in [(220, "RF-min/yr (priced per 1,000 RF-min)"), (0.22, "RF-min/yr")]:
            with self.subTest(stored_rate=rate):
                self.lines[0].update(priceperunit=rate, description=description)
                inputs, roles, auto = self.approval(low=7.2, margin=33.4)
                self.assertEqual(inputs["Price Band"], 8.33)
                self.assertEqual([role["role"] for role in roles],
                                 ["Services Finance", "Services BD Executive", "Services Operations"])
                self.assertIn("Renewal price outside band", roles[0]["rules"])
                self.assertEqual(auto, {})

    def test_unscaled_prices_are_not_divided_and_multiple_lines_keep_worst_exception(self):
        self.lines.append({"priceperunit": 257.5, "description": "RF-min/yr"})
        inputs, roles, _ = self.approval()
        self.assertEqual(inputs["Price Band"], 91864.29)
        self.assertEqual([role["role"] for role in roles], ["Services Finance"])

    def test_in_band_rate_does_not_bypass_a_real_margin_exception(self):
        inputs, roles, _ = self.approval(margin=34)
        self.assertEqual(inputs["Price Band"], 0)
        self.assertEqual([role["role"] for role in roles], ["Services Finance"])
        self.assertEqual(roles[0]["rules"], ["Services margin below floor"])


class RegionalApproverTest(unittest.TestCase):
    def setUp(self):
        self.rules = [
            {"lam_name": "Services Finance review", "lam_dimension": "Deal Value", "lam_threshold": 0,
             "lam_approverrole": "Services Finance", "lam_sequence": 1, "lam_appliesto": "Services"},
            {"lam_name": "Results-based contract", "lam_dimension": "Contract Type", "lam_threshold": 10,
             "lam_approverrole": "Services Operations", "lam_sequence": 3, "lam_appliesto": "Services"},
            {"lam_name": "Services deal above $5M (APAC)", "lam_dimension": "Region", "lam_threshold": 5000000,
             "lam_approverrole": "Services VP APAC", "lam_sequence": 3, "lam_appliesto": "Services", "lam_region": "APAC"},
        ]
        self.env = {"dv": lambda method, path: {"value": self.rules}, "fv": lambda row, field: row.get(field),
                    "APPLIES": {"Services": "Services"}}
        for path, names in (("lam_integration.py", ("is_results", "rule_fires", "results_auto")), ("ext/s3.py", ("required_roles",))):
            source = ast.parse((ROOT / "integration" / path).read_text(encoding="utf-8-sig"))
            for name in names:
                fn = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == name)
                exec(compile(ast.Module(body=[fn], type_ignores=[]), path, "exec"), self.env)

    def roles(self, low, contract="Results-Based"):
        inputs = {"Deal Value": 12250000, "Contract Type": contract, "Low-Case Margin": low, "Region": "APAC"}
        return [r["role"] for r in self.env["required_roles"]({"lam_dealtype": "Services"}, inputs, {})]

    def test_auto_approved_results_deal_skips_regional_vp(self):
        self.assertEqual(self.roles(low=11.8), [])

    def test_regional_vp_still_applies_when_results_deal_routes_or_is_fixed_price(self):
        self.assertIn("Services VP APAC", self.roles(low=8.1))
        self.assertIn("Services VP APAC", self.roles(low=None, contract="Fixed Price"))


if __name__ == "__main__":
    unittest.main()
