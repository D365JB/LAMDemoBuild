import ast
import copy
import io
import json
import pathlib
import re
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from urllib.parse import parse_qs

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "provision"))
import prepare_s2_eval as setup
from load_seed import Loader
from seed_ext.s2 import BUYOUT_PO
from provision_processes import PROCESSES, gid


class Store:
    keys = {"opportunities": "opportunityid", "msdyn_customerassets": "msdyn_customerassetid", "quotes": "quoteid",
            "quotedetails": "quotedetailid", "lam_bookings": "lam_bookingid", "annotations": "annotationid",
            "salesorders": "salesorderid", "entitlements": "entitlementid", "tasks": "activityid",
            "emails": "activityid", "lam_agentactions": "lam_agentactionid", "lam_integrationlogs": "lam_integrationlogid",
            "lam_slotrequests": "lam_slotrequestid", "lam_legalreviews": "lam_legalreviewid", "lam_toolrequirements": "lam_toolrequirementid"}

    def __init__(self):
        self.keys = {**self.keys, **{p["uniquename"] + "es": "businessprocessflowinstanceid" for p in PROCESSES}}
        self.rows = {key: {} for key in self.keys}
        self.writes = []
        self.sequence = 0
        self.processes = {}

    def add(self, es, rid, **body):
        row = {self.keys[es]: rid, "statecode": 0, **body}
        self.rows[es][rid] = row
        return row

    def call(self, method, path, body=None, **_):
        if path.startswith("RetrieveProcessInstances"):
            oid = path.split("EntityId=")[1].split(",")[0]
            process = self.processes.get(oid)
            instance = next((r for r in self.rows.get((process or "") + "es", {}).values()
                             if r.get("_bpf_opportunityid_value") == oid), None)
            return {"value": [{"_processid_value": gid(process), "processstageid": instance["_activestageid_value"]}]
                    if instance else []}
        if path == "SetProcess":
            oid = body["Target"]["opportunityid"]
            self.processes[oid] = next(p["uniquename"] for p in PROCESSES if gid(p["uniquename"]) == body["NewProcess"]["workflowid"])
            self.writes.append((method, path, "", copy.deepcopy(body)))
            return {}
        resource, _, query = path.partition("?")
        es, _, rid = resource.partition("(")
        rid = rid.removesuffix(")")
        if method == "GET":
            params = parse_qs(query)
            rows = list(self.rows[es].values()) if not rid else [self.rows[es][rid]]
            predicate = params.get("$filter", [""])[0]
            if predicate:
                # The harness evaluates only comparisons from these production OData queries.
                expression = re.sub(r"(\w+) (eq|ne) ('[^']*'|[\w-]+)",
                                    lambda m: f"row.get({m[1]!r}) {'==' if m[2] == 'eq' else '!='} "
                                              f"{'None' if m[3] == 'null' else m[3] if m[3].isdigit() or m[3].startswith(chr(39)) else repr(m[3])}", predicate)
                expression = re.sub(r"startswith\((\w+),('[^']*')\)",
                                    lambda m: f"(row.get({m[1]!r}) or '').startswith({m[2]})", expression)
                expression = re.sub(r"contains\((\w+),('[^']*')\)",
                                    lambda m: f"({m[2]} in (row.get({m[1]!r}) or ''))", expression)
                rows = [row for row in rows if eval(expression, {"__builtins__": {}}, {"row": row})]
            fields = params.get("$select", [""])[0].split(",")
            return {"value": [{k: row[k] for k in fields if k in row} if fields != [""] else copy.deepcopy(row) for row in rows]}
        self.writes.append((method, es, rid, copy.deepcopy(body)))
        if method == "DELETE":
            del self.rows[es][rid]
            return {}
        values = {}
        for key, value in body.items():
            if key.endswith("@odata.bind"):
                key = "_" + key.split("@")[0] + "_value"
                value = value.split("(")[1].removesuffix(")") if value else None
            values[key] = value
        if method == "POST":
            self.sequence += 1
            rid = "generated-" + str(self.sequence)
            return copy.deepcopy(self.add(es, rid, **values))
        self.rows[es][rid].update(values)
        return {}


def functions(path, names, env):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)


class BuyoutTests(unittest.TestCase):
    def setUp(self):
        self.api = Store()
        self.api.add("opportunities", "scene1", lam_oppid="23462", lam_opptype=520000002, lam_bookedvalue=9900000,
                     lam_buyoutpo="4500099120", estimatedvalue=9900000, _customerid_value="customer",
                     _lam_parentopportunity_value="parent")
        self.api.add("opportunities", "parent", lam_oppid="90001", lam_bookedvalue=9900000)
        self.api.add("lam_bookings", "oldbooking", lam_name="BK-23462-02", lam_ponumber="4500099120", lam_bookingstatus=520000004,
                     lam_sapsoid="8310206", lam_bookedvalue=9900000, _lam_opportunity_value="scene1")
        self.api.add("salesorders", "oldorder", lam_customerpo="4500099120", _opportunityid_value="scene1", description="(s2) legacy buy-out")
        self.api.add("annotations", "oldcertificate", _objectid_value="scene1", filename="ACC-23462-01.txt")
        self.api.add("msdyn_customerassets", "reference", lam_equipmentid="21345",
                     _msdyn_functionallocation_value="fab", _msdyn_product_value="product")
        self.ctx = {"acct": {"100245": "customer"}, "fab": {"FAB-1": "fab"}, "prod": {"KIYO-GX": "product"},
                    "asset": {"21345": "reference"}, "opp": {"90001": "parent"}, "quote": {}, "pricelist": "prices", "uom": "unit"}
        self.nav = patch.object(Loader, "nav", lambda self, table, attr, target=None: attr)
        self.nav.start()
        self.addCleanup(self.nav.stop)
        self.output = redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        self.render = patch("make_po_pdfs.render", lambda p, f, out: out.write(b"%PDF-synthetic-fixture"))
        sys.path.insert(0, str(ROOT / "data" / "po"))
        self.render.start()
        self.addCleanup(self.render.stop)

    def seed(self, reset=False):
        setup.seed_chain(self.api, self.ctx, reset)

    def test_scene1_then_s2_then_repeated_refresh_preserves_scene1(self):
        preserved = {es: copy.deepcopy(self.api.rows[es]) for es in ("opportunities", "lam_bookings", "salesorders", "annotations")}
        self.seed()
        oid = self.ctx["opp"]["23469"]
        inbox = next(b for b in self.api.rows["lam_bookings"].values() if b["lam_ponumber"] == BUYOUT_PO["po"])
        self.assertEqual(inbox["lam_bookingstatus"], 520000000)
        self.assertEqual(inbox["_lam_opportunity_value"], oid)
        self.assertEqual(self.api.rows["opportunities"][oid]["estimatedvalue"], 9900000)
        self.assertEqual(self.api.rows["opportunities"]["parent"]["lam_bookedvalue"], 9900000)
        with self.assertRaisesRegex(RuntimeError, "already exist"):
            self.seed()
        self.api.rows["opportunities"][oid]["lam_bookedvalue"] = 9900000
        self.api.rows["opportunities"]["parent"]["lam_bookedvalue"] = 19800000
        inbox.update(lam_bookingstatus=520000004, lam_sapsoid="neworder", lam_bookedvalue=9900000)
        aid = self.ctx["asset"]["EV-23469"]
        self.api.rows["msdyn_customerassets"][aid]["_msdyn_account_value"] = "customer"
        self.api.add("entitlements", "newwarranty", _lam_asset_value=aid, statecode=1)
        self.api.add("salesorders", "neworder", _opportunityid_value=oid)
        self.api.rows["quotes"][self.ctx["quote"]["400135_v1"]]["lam_orderreference"] = "neworder"
        self.seed(reset=True)
        self.seed(reset=True)
        for es, rows in preserved.items():
            for rid, row in rows.items():
                self.assertEqual(self.api.rows[es][rid], row)
        self.assertEqual(len([b for b in self.api.rows["lam_bookings"].values() if b.get("_lam_opportunity_value") == oid]), 2)
        self.assertEqual(len([n for n in self.api.rows["annotations"].values() if n.get("filename") == "ACC-23469-01.txt"]), 1)
        self.assertIsNone(self.api.rows["msdyn_customerassets"][aid]["_msdyn_account_value"])
        self.assertFalse(self.api.rows["entitlements"])
        self.assertNotIn("neworder", self.api.rows["salesorders"])
        self.assertIsNone(self.api.rows["quotes"][self.ctx["quote"]["400135_v1"]]["lam_orderreference"])

    def test_active_work_or_pdf_failure_stops_reset_before_writes(self):
        self.seed()
        self.api.add("lam_integrationlogs", "active", _lam_opportunity_value=self.ctx["opp"]["23469"], lam_logstatus=520000000)
        before = len(self.api.writes)
        with self.assertRaisesRegex(RuntimeError, "active integration"):
            self.seed(reset=True)
        self.assertEqual(len(self.api.writes), before)
        del self.api.rows["lam_integrationlogs"]["active"]
        self.api.add("lam_integrationlogs", "queued", lam_logstatus=520000000,
                     lam_request=json.dumps({"action": "runIntake", "po": BUYOUT_PO["po"]}))
        with self.assertRaisesRegex(RuntimeError, "active integration"):
            self.seed(reset=True)
        self.assertEqual(len(self.api.writes), before)
        del self.api.rows["lam_integrationlogs"]["queued"]
        with patch("make_po_pdfs.render", side_effect=RuntimeError("PDF unavailable")):
            with self.assertRaisesRegex(RuntimeError, "PDF unavailable"):
                self.seed(reset=True)
        self.assertEqual(len(self.api.writes), before)

    def test_s2_seed_cleanup_leaves_legacy_scene1_booking_and_order_untouched(self):
        from seed_ext.s2 import cleanup
        preserved = {es: copy.deepcopy(self.api.rows[es]) for es in ("opportunities", "lam_bookings", "salesorders", "annotations")}
        cleanup(Loader(self.api), self.ctx)
        for es, rows in preserved.items():
            for rid, row in rows.items():
                self.assertEqual(self.api.rows[es][rid], row)

    def test_fresh_scene1_seed_owns_its_certificate_and_does_not_duplicate_it(self):
        from seed_ext.s1b import seed_batch_acceptance
        del self.api.rows["annotations"]["oldcertificate"]
        seed_batch_acceptance(Loader(self.api), self.ctx)
        seed_batch_acceptance(Loader(self.api), self.ctx)
        notes = list(self.api.rows["annotations"].values())
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["filename"], "ACC-23462-01.txt")
        self.assertEqual(notes[0]["_objectid_value"], "scene1")

    def test_buyout_reference_uses_new_price_and_new_signed_certificate(self):
        self.seed()
        tree = ast.parse((ROOT / "integration" / "lam_integration.py").read_text(encoding="utf-8"))
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Intake")
        method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "reference")
        env = {"_q": lambda p: self.api.call("GET", p)["value"], "_s": str, "PRICE_TOLERANCE": 0.005, "TASK_PRICE": 1}
        module = ast.Module(body=[ast.ClassDef(name="Intake", bases=[], keywords=[], body=[method], decorator_list=[])], type_ignores=[])
        exec(compile(ast.fix_missing_locations(module), "reference", "exec"), env)
        env.update(_s2_prev_reference=env["Intake"].reference, S2_SW_PO="4500098776", S2_BUYOUT_PO=BUYOUT_PO["po"],
                   _s2_rule=lambda _: {}, _s1b_nav=lambda *a: "objectid", dv=self.api.call)
        functions(ROOT / "integration" / "ext" / "s2.py", {"_s2_reference"}, env)
        intake = env["Intake"]()
        intake.bid, intake.po, intake.acct, intake.opp, intake.patch = "current", copy.deepcopy(BUYOUT_PO), {"accountid": "customer"}, None, {}
        intake.note = intake.task = lambda *a: None
        self.assertIsNone(env["_s2_reference"](intake))
        self.assertEqual(intake.opp["lam_oppid"], "23469")
        self.assertIn("ACC-23469-01", intake.patch["lam_requireddocs"])
        intake.po["total"] = 9500000
        self.assertEqual(env["_s2_reference"](intake)[0], "Held")
        intake.po["total"] = 9900000
        for rid, note in list(self.api.rows["annotations"].items()):
            if note.get("_objectid_value") == self.ctx["opp"]["23469"]:
                del self.api.rows["annotations"][rid]
        self.assertEqual(env["_s2_reference"](intake)[0], "Held")

    def test_repeated_intake_does_not_queue_another_booking(self):
        self.seed()
        queued = []
        env = {"S2_POS": (BUYOUT_PO["po"], "4500099120"), "BOOKED": (520000003, 520000004),
               "BOOKING": {"Validating": 520000001}, "dv": self.api.call,
               "_s2_booking": lambda po: next(b for b in self.api.rows["lam_bookings"].values() if b["lam_ponumber"] == po),
               "new_log": lambda *a, **k: queued.append(a)}
        functions(ROOT / "integration" / "ext" / "s2.py", {"s2_runintake"}, env)
        self.assertIn("already booked", env["s2_runintake"]({"po": "4500099120"}))
        self.assertIn("queued", env["s2_runintake"]({"po": BUYOUT_PO["po"]}))
        booking = env["_s2_booking"](BUYOUT_PO["po"])
        booking.update(lam_bookingstatus=520000004, lam_name="BK-23469-02")
        writes = len(self.api.writes)
        self.assertIn("already booked", env["s2_runintake"]({"po": BUYOUT_PO["po"]}))
        self.assertEqual(len(self.api.writes), writes)
        self.assertEqual(len(queued), 1)

    def test_completed_buyout_tags_its_own_certificate_and_transfers_ownership(self):
        self.seed()
        oid = self.ctx["opp"]["23469"]
        inbox = next(b for b in self.api.rows["lam_bookings"].values() if b["lam_ponumber"] == BUYOUT_PO["po"])
        self.api.add("salesorders", "neworder", lam_sapsoid="generated-sap", _opportunityid_value=oid)
        old = copy.deepcopy(self.api.rows["opportunities"]["scene1"])

        def dv(method, path, body=None):
            result = self.api.call(method, path, body)
            return result["value"][0] if method == "GET" and "(" in path.partition("?")[0] else result

        import datetime
        import logging
        env = {"S2_POS": (BUYOUT_PO["po"],), "S2_OPP_COLS": "", "_q": lambda p: self.api.call("GET", p)["value"],
               "dv": dv, "_s": str, "_s2_prev_so_booking": lambda *a: "Order created", "dt": datetime, "logging": logging,
               "S2_OT": {"System": 520000000}, "S2_REL": {"23469": "BKP-EVAL-2"}, "_s1b_note": lambda *a: None}
        functions(ROOT / "integration" / "ext" / "s2.py", {"apply_sap_createsalesorder_booking"}, env)
        env["apply_sap_createsalesorder_booking"]({"_lam_booking_value": inbox["lam_bookingid"]},
                                                 {"poNumber": BUYOUT_PO["po"]}, {"SalesOrder": "generated-sap"})
        self.assertIn("ACC-23469-01", inbox["lam_requireddocs"])
        self.assertEqual(inbox["lam_billingref"], "DM-generated-sap")
        self.assertIn("Customer-owned", self.api.rows["opportunities"][oid]["lam_toolownership"])
        self.assertEqual(self.api.rows["salesorders"]["neworder"]["lam_releaserule"], "BKP-EVAL-2")
        self.assertEqual(self.api.rows["opportunities"]["scene1"], old)

    def test_missing_inbox_during_refresh_never_directly_converts_the_new_evaluation(self):
        previous = []
        opportunity = {"lam_oppid": "23469", "lam_transactiontype": 520000004,
                       "lam_evaloutcome": 520000000, "lam_buyoutpo": BUYOUT_PO["po"]}
        env = {"dv": lambda *a: opportunity, "S2_OPP_COLS": "", "TXN": {"Evaluation": 520000004},
               "EVAL_OUT": {"Buy-out": 520000000}, "_s2_eval_rules": lambda o: None, "_s2_booking": lambda po: None,
               "_s2_prev_eval_changed": lambda oid: previous.append(oid)}
        functions(ROOT / "integration" / "ext" / "s2.py", {"eval_changed"}, env)
        env["eval_changed"]("dedicated")
        self.assertEqual(previous, [])
        opportunity["lam_oppid"], opportunity["lam_buyoutpo"] = "23462", "4500099120"
        env["eval_changed"]("legacy")
        self.assertEqual(previous, ["legacy"])


if __name__ == "__main__":
    unittest.main()
