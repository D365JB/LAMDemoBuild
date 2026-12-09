import ast
import copy
import pathlib
import re
import unittest
from urllib.parse import parse_qs

ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuoteVersionTests(unittest.TestCase):
    def setUp(self):
        source = ast.parse((ROOT / "integration" / "ext" / "s1b.py").read_text(encoding="utf-8"))
        names = {"_s1b_qlines", "_s1b_new_quote", "_s1b_lines_of"}
        nodes = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in names or
                 isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("S1B_QUOTE_COPY", "S1B_LINE_COPY") for t in n.targets)]
        self.env = {"_q": self.query, "dv": self.api, "_s": str, "_s1b_nav": lambda *a: "lam_lineopportunity",
                    "VERSION": {"Customer": 520000001, "Accepted": 520000002}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "quote-functions", "exec"), self.env)
        self.quotes = {"source": {
            "quoteid": "source", "lam_quoteversionid": "400123_v4", "lam_isprimary": True,
            "lam_configuration": "L6", "paymenttermscode": 2, "effectivefrom": "2027-01-01",
            "description": "Original scope", "_customerid_value": "customer", "_opportunityid_value": "opportunity",
            "_pricelevelid_value": "prices", "_transactioncurrencyid_value": "currency",
            "lam_quoteapproval": "Approved", "lam_configstatus": 520000001
        }}
        self.products = {sku: {"productid": sku.lower(), "productnumber": sku, "_defaultuomid_value": "default-unit"}
                         for sku in ("TOOL", "KIT")}
        self.lines = {"source": [{
            "quotedetailid": "line-a", "lineitemnumber": 1, "productid": self.products["TOOL"],
            "quantity": 1, "priceperunit": 100, "lam_finalprice": 100, "lam_offeredprice": 100,
            "lam_listprice": 120, "lam_targetprice": 95, "lam_targetpricesource": "Approved prior sale",
            "lam_overrideapprover": "Business development", "lam_pricereason": "Competitive response",
            "lam_pricemethod": 520000000, "lam_pricerounds": "Round 1: $100", "lam_discountpct": 16.67,
            "lam_coveredtool": "Tool A", "lam_refurbished": False, "lam_onsite": 520000000,
            "lam_creditamount": 0, "lam_credittype": "Approved credit", "_uomid_value": "custom-unit",
            "_lam_lineopportunity_value": "split-opportunity"
        }]}
        self.writes = []

    @staticmethod
    def project(row, path):
        fields = parse_qs(path.partition("?")[2]).get("$select", [""])[0].split(",")
        return {k: copy.deepcopy(row[k]) for k in fields if k in row}

    def query(self, path):
        if path.startswith("products?"):
            sku = re.search(r"productnumber eq '([^']+)'", path)[1]
            return [self.project(self.products[sku], path)]
        if path.startswith("quotedetails?"):
            qid = re.search(r"_quoteid_value eq ([^& ]+)", path)[1]
            return [{**self.project(line, path), "productid": copy.deepcopy(line["productid"])} for line in self.lines[qid]]
        if path.startswith("quotes?"):
            rows = list(self.quotes.values())
            version = re.search(r"lam_quoteversionid eq '([^']+)'", path)
            if version:
                rows = [r for r in rows if r["lam_quoteversionid"] == version[1]]
            if "lam_isprimary eq true" in path:
                new_id = re.search(r"quoteid ne ([^& ]+)", path)[1]
                rows = [r for r in rows if r["quoteid"] != new_id and r["lam_isprimary"]]
            return [self.project(row, path) for row in rows]
        raise AssertionError(path)

    def api(self, method, path, body=None):
        if method == "GET":
            qid = re.search(r"quotes\(([^)]+)\)", path)[1]
            return self.project(self.quotes[qid], path)
        self.writes.append((method, path, copy.deepcopy(body)))
        if method == "POST" and path.startswith("quotes?"):
            qid = "quote-" + str(len(self.quotes))
            row = {**body, "quoteid": qid}
            for key, value in body.items():
                if key.endswith("@odata.bind"):
                    field = key.split("@")[0].removesuffix("_account")
                    row["_" + field + "_value"] = value.split("(")[1].rstrip(")")
            self.quotes[qid], self.lines[qid] = row, []
            return {"quoteid": qid}
        if method == "POST" and path == "quotedetails":
            qid = body["quoteid@odata.bind"].split("(")[1].rstrip(")")
            row = {**body, "quotedetailid": "line-" + str(len(self.lines[qid]))}
            product_id = body["productid@odata.bind"].split("(")[1].rstrip(")")
            row["productid"] = next(p for p in self.products.values() if p["productid"] == product_id)
            for field in ("uomid", "lam_lineopportunity"):
                if field + "@odata.bind" in body:
                    row["_" + field + "_value"] = body[field + "@odata.bind"].split("(")[1].rstrip(")")
            self.lines[qid].append(row)
            return {}
        if method == "PATCH":
            self.quotes[re.search(r"quotes\(([^)]+)\)", path)[1]].update(body)
            return {}
        raise AssertionError((method, path))

    def clone(self, source, version, lines=None):
        if lines is None:
            lines = self.env["_s1b_lines_of"](source)
        return self.env["_s1b_new_quote"](source, version, lines, "Configuration revised", config="L6 + kit")

    def test_configuration_revisions_retain_pricing_context_across_multiple_versions(self):
        first = self.clone("source", "400123_v5")
        second = self.clone(first, "400123_v6")
        for qid in (first, second):
            line = self.lines[qid][0]
            self.assertEqual(line["lam_overrideapprover"], "Business development")
            self.assertEqual(line["lam_pricereason"], "Competitive response")
            self.assertEqual(line["lam_targetprice"], 95)
            self.assertEqual(line["lam_targetpricesource"], "Approved prior sale")
            self.assertEqual(line["lam_pricerounds"], "Round 1: $100")
            self.assertFalse(line["lam_refurbished"])
            self.assertEqual(line["lam_creditamount"], 0)
            self.assertEqual(line["_uomid_value"], "custom-unit")
            self.assertEqual(line["_lam_lineopportunity_value"], "split-opportunity")
            self.assertEqual(self.quotes[qid]["paymenttermscode"], 2)
            self.assertEqual(self.quotes[qid]["_transactioncurrencyid_value"], "currency")
            self.assertNotIn("lam_quoteapproval", self.quotes[qid])
            self.assertNotIn("lam_configstatus", self.quotes[qid])
            self.assertEqual(self.quotes[qid]["lam_configuration"], "L6 + kit")

    def test_reordered_duplicate_products_match_their_coverage_and_new_lines_do_not_borrow_approvals(self):
        self.lines["source"].append({**self.lines["source"][0], "quotedetailid": "line-b", "lineitemnumber": 2,
                                     "lam_coveredtool": "Tool B", "lam_overrideapprover": "Finance", "lam_pricereason": "Other tool"})
        qid = self.clone("source", "400123_v5", [
            ("TOOL", 1, 120, 110, 8.33, 0, "Tool B"),
            ("TOOL", 1, 120, 100, 16.67, 0, "Tool A"),
            ("KIT", 1, 10, 10, 0, 0, "Tool A")
        ])
        self.assertEqual(self.lines[qid][0]["lam_overrideapprover"], "Finance")
        self.assertEqual(self.lines[qid][0]["lam_offeredprice"], 110)
        self.assertEqual(self.lines[qid][0]["lam_finalprice"], 110)
        self.assertEqual(self.lines[qid][1]["lam_pricereason"], "Competitive response")
        self.assertNotIn("lam_overrideapprover", self.lines[qid][2])
        self.assertNotIn("lam_pricereason", self.lines[qid][2])

    def test_ambiguous_line_match_fails_before_creating_or_deleting_a_version(self):
        self.lines["source"].append({**self.lines["source"][0], "lam_coveredtool": "Tool B"})
        with self.assertRaisesRegex(RuntimeError, "Ambiguous source lines"):
            self.clone("source", "400123_v5", [("TOOL", 1, 120, 100, 0, 0, "Unknown tool")])
        self.assertEqual(self.writes, [])

    def test_source_metadata_read_failure_does_not_create_a_blank_revision(self):
        def unavailable(path):
            raise RuntimeError("Source quote lines could not be read")
        self.env["_q"] = unavailable
        with self.assertRaisesRegex(RuntimeError, "Source quote lines"):
            self.clone("source", "400123_v5", [("TOOL", 1, 120, 100, 0, 0, "Tool A")])
        self.assertEqual(self.writes, [])


if __name__ == "__main__":
    unittest.main()
