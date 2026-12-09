"""Seed for package `s1b` (Scenario 1 order/booking gaps: scenes 1.10-1.13 and inserts into 1.5 / 1.6a). Runs in reset step `gaps`; idempotent.

1.10  UC1.4 package change: strategic 90002 (Customer 1 Fab 2) with FID 23457 (quote 400231_v1, slot CTL-610047) that joins approved
      deal 70001 after approval; second deal 70012 (Draft) with FID 23458 (clean PO 4500098778, also in the 1.5 batch); PO 4500098780
      for the changed package. Fab 2 site + ship-to 300146 for Customer 1.
1.11  Two tools + service on one PO 4500098779: FID 23485 (400241_v1, system credit 100,000), FID 23486 (400242_v1), CID 12386
      (400243_v1 Fleet Matching covering 23485).
1.12  VPA release: VPA-5002 and its release opportunities/quotes are created live; reset deletes them. PO 4500098781 releases one tool.
1.13  Prospect: strategic 90004 for Customer 4 (100260) above 23470, txn 23471 with configured quote 400235_v1 and draft slot CTL-610048.
      TWD PO 4500098782 for FID 23487 (quote 400244_v1, supplied rate 32.15) and Customer 1 booking-rule versions (lam_bookingrule).
1.11  also: equipment 54690 for FID 23485, approved warranty exception on 400241_v1 line 1, catalog entitlement terms (if empty).
1.5   Batch POs 765-773 / 99120 are restored to Received (bookings, holds, tasks, orders and rollups the intake produced removed).
Reset also restores deal 70001 (value, approval snapshot) and removes everything the s1b handlers created.
"""
import base64
import io
import json
import os
import sys

M = sys.modules.get("__main__")
if not hasattr(M, "ch"):
    import load_seed as M  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "..", "data", "seed_ext", "s1b")
PDFDIR = os.path.join(HERE, "..", "..", "data", "po")
C1, C4 = "100245", "100260"

FABS = [  # code, partnerid, function, parent, name
    ("FAB-2", "SITE-FAB-2", "Site / Fab", None, "Fab 2"),
    ("F2-DOCK1", "300146", "Ship-To", "FAB-2", "300146 - Customer 1 Fab 2 dock 1"),
]

OPPS = [  # oppid, type, name, account, value, parent, deal, extra
    ("90002", "Strategic", "90002 - Customer 1 Fab 2 130 nm conductor etch (replication)", C1, 31020000, None, None,
     {"fab": "FAB-2", "node": "130 nm", "application": "Conductor etch", "opportunitytype": "Tools and Services", "stage": "PTOR"}),
    ("70012", "Deal", "Deal 70012 - Customer 1 Fab 2", C1, 11000000, "90002", None,
     {"dealtype": "Single Product Group", "dealstatus": "Draft", "paymentterms": "30 Net", "discountmax": 12}),
    ("23457", "Transaction", "FID 23457 - Customer 1 Fab 2 Kiyo GX (replication of Fab 1)", C1, 9800000, "90002", None,
     {"txntype": "Tools", "fab": "FAB-2", "shipto": "300146", "forecast": "Upside", "probability": 60, "reqdate": "2027-10-30",
      "shipdate": "2027-10-24", "opportunitytype": "Tools", "stage": "PTOR"}),
    ("23458", "Transaction", "FID 23458 - Customer 1 Fab 2 Flex HX", C1, 11000000, "90002", "70012",
     {"txntype": "Tools", "fab": "FAB-2", "shipto": "300146", "forecast": "Commit", "probability": 90, "opportunitytype": "Tools"}),
    ("23485", "Transaction", "FID 23485 - Customer 1 Fab 2 Kiyo GX tool 1 (two-tool PO)", C1, 10000000, "90002", None,
     {"txntype": "Tools", "fab": "FAB-2", "shipto": "300145", "forecast": "Commit", "probability": 90, "opportunitytype": "Tools"}),
    ("23486", "Transaction", "FID 23486 - Customer 1 Fab 2 Flex HX tool 2 (two-tool PO)", C1, 11000000, "90002", None,
     {"txntype": "Tools", "fab": "FAB-2", "shipto": "300145", "forecast": "Commit", "probability": 90, "opportunitytype": "Tools"}),
    ("12386", "Transaction", "CID 12386 - Fleet Matching for FID 23485", C1, 450000, "90002", None,
     {"txntype": "Services", "forecast": "Commit", "probability": 90, "opportunitytype": "Services"}),
    ("90004", "Strategic", "90004 - Customer 4 Singapore 40 nm conductor etch", C4, 19600000, None, None,
     {"fab": "C4-FAB-S1", "node": "(synthetic) 40 nm", "application": "Conductor etch", "opportunitytype": "Tools and Services",
      "stage": "Commercial / Negotiate"}),
    ("23471", "Transaction", "FID 23471 - Customer 4 second Kiyo GX", C4, 9800000, "90004", None,
     {"txntype": "Tools", "fab": "C4-FAB-S1", "shipto": "C4-FAB-S1", "forecast": "Upside", "probability": 50, "reqdate": "2027-12-15",
      "opportunitytype": "Tools"}),
]

QUOTES = [  # version, number, oppid, account, versiontype, primary, config, lines[(line, sku, qty, list, price, discountpct, credit, coveredtool)]
    ("400231_v1", "400231", "23457", C1, "Accepted", True, "Kiyo GX, L6, 6 PMs",
     [(1, "CFG-KGX-L6-6PM", 1, 12500000, 9800000, 21.6, None, "FID 23457 (new tool)")]),
    ("400232_v1", "400232", "23458", C1, "Accepted", True, None, [(1, "FLEX-HX", 1, 11000000, 11000000, None, None, "FID 23458 (new tool)")]),
    ("400241_v1", "400241", "23485", C1, "Accepted", True, "Kiyo GX, L6, 6 PMs",
     [(1, "CFG-KGX-L6-6PM", 1, 12500000, 10000000, 20.0, 100000, "FID 23485 (new tool)")]),
    ("400242_v1", "400242", "23486", C1, "Accepted", True, None, [(1, "FLEX-HX", 1, 11000000, 11000000, None, None, "FID 23486 (new tool)")]),
    ("400243_v1", "400243", "12386", C1, "Accepted", True, None,
     [(1, "SVC-FLEET-MATCH", 12, 20000, 37500, None, None, "FID 23485 (Kiyo GX tool 1)")]),
    ("400235_v1", "400235", "23471", C4, "Configured", True, "Kiyo GX, L6, 6 PMs",
     [(1, "KIYO-GX", 1, 12500000, 9800000, 21.6, None, "FID 23471 (new tool)")]),
]

SLOTS = [  # id, oppid, quote, requested, committed, status, location
    ("CTL-610047", "23457", "400231_v1", "2027-10-30", "2027-10-24", "Approved", "Livermore"),
    ("CTL-610048", "23471", "400235_v1", "2027-12-15", None, "Draft", None),
]

OPPS.append(("23487", "Transaction", "FID 23487 - Customer 1 Fab 2 Kiyo GX (TWD PO)", C1, 9800000, "90002", None,
              {"txntype": "Tools", "fab": "FAB-2", "shipto": "300146", "forecast": "Commit", "probability": 90, "opportunitytype": "Tools"}))
QUOTES.append(("400244_v1", "400244", "23487", C1, "Accepted", True, "Kiyo GX, L6, 6 PMs",
               [(1, "CFG-KGX-L6-6PM", 1, 12500000, 9800000, 21.6, None, "FID 23487 (new tool)")]))
# UC1.2-16..19: approved contract exception on the accepted quote line -> carried into the warranty entitlement at booking
LINE_EXCEPTIONS = {("400241_v1", 1): "Approved contract exception (Deal Desk, 2027-01-08): tool warranty extended from 12 to 24 months "
                                     "for FID 23485; parts and labour included; on-site response 48 hours."}
CATALOG_TERMS = {"CFG-KGX-L6-6PM": {"lam_entitlementterms": "12-month tool warranty: parts and labour, on-site response 48 hours "
                                                            "(offering catalog standard)",
                                    "lam_servicelevel": "Warranty: on-site response 48 hours; spares parts 98% within 3 days"}}
ASSET = ("54690", "23485", "CFG-KGX-L6-6PM", "54690 - Kiyo GX L6 6PM (FID 23485, in build; equipment ID assigned at slot approval)")
ENTITLEMENTS = ("ENT-54690-WAR", "ENT-SC-12386-54690")
# E22: customer booking rules as governed data with effective dates (workbook 1.c: Payment terms effective 2027-01-01)
RULES = [  # name, type, value, from, to, status, approver, reason
    ("C1 Payment terms 2026", "Payment terms", "Net 45", "2026-01-01", "2026-12-31", "Superseded", "Finance - credit control",
     "2026 frame agreement."),
    ("C1 Payment terms 2027", "Payment terms", "Net 30", "2027-01-01", None, "Approved", "Finance - credit control",
     "2027 frame agreement renegotiated: Net 30 from 2027-01-01 (supersedes Net 45)."),
    ("C1 Payment terms 2027-H2 (proposed)", "Payment terms", "Net 45 for tools above USD 10M", "2027-07-01", None, "In approval",
     "", "Customer request for H2; not in force until approved."),
    ("C1 Incoterms", "Incoterms", "EXW", "2026-01-01", None, "Approved", "Order management", "Standard for Customer 1."),
    ("C1 Warranty terms", "Warranty terms", "Standard 12-month tool warranty (synthetic)", "2026-01-01", None, "Approved",
     "Service contracts", "Catalog standard; contract exceptions on the quote line override it."),
    ("C1 Documents required 2027", "Documents required", "PO referencing quote version; ship-to partner ID", "2027-01-01", None,
     "Approved", "Order management", "Added ship-to partner ID with the 2027 frame agreement."),
]
RULE_TYPE = {"Payment terms": 520000000, "Incoterms": 520000001, "Warranty terms": 520000002, "Documents required": 520000003}
RULE_STATUS = {"Draft": 520000000, "In approval": 520000001, "Approved": 520000002, "Superseded": 520000003}
# Scene 1.5 batch POs (base po_documents.json) the s1b runbook books / holds / rejects; restored to Received by this reset
BATCH = ("4500098765", "4500098766", "4500098767", "4500098768", "4500098769", "4500098770", "4500098771", "4500098772", "4500098773",
         "4500099120")
DYNAMIC_OPPS = ("VPA-5002", "23495", "23496", "23497", "23498")  # created live in scene 1.12
DYNAMIC_QUOTES = ("400231_v2", "400231_v3", "400231_v4", "400231_v5", "400295_v1", "400296_v1", "400297_v1", "400298_v1")
CHILD_PREFIX = "4500098779-"
PACKAGE = 520000005  # lam_opptype Package


def _del(L, es, pk, flt):
    for r in L.q(f"{es}?$select={pk}&$filter={flt}"):
        try:
            L.api.call("DELETE", f"{es}({r[pk]})", solution=False)
        except RuntimeError as e:
            print(f"  warn delete {es}: {str(e)[:120]}")


def opp_body(L, ctx, oid, typ, name, acct, value, x):
    t, g = "opportunity", x.get
    body = {"name": name, "lam_oppid": oid, "lam_opptype": M.ch(t, "lam_opptype", typ), "estimatedvalue": value,
            "lam_transactiontype": M.ch(t, "lam_transactiontype", g("txntype")),
            "lam_opportunitytype": M.ch(t, "lam_opportunitytype", g("opportunitytype")), "lam_stage": M.ch(t, "lam_stage", g("stage")),
            "lam_node": g("node"), "lam_application": g("application"),
            "msdyn_forecastcategory": M.FORECAST.get(g("forecast")), "closeprobability": g("probability"),
            "lam_dealtype": M.ch(t, "lam_dealtype", g("dealtype")), "lam_dealstatus": M.ch(t, "lam_dealstatus", g("dealstatus")),
            "lam_paymentterms": g("paymentterms"), "lam_discountmax": g("discountmax"),
            "lam_customerrequesteddate": g("reqdate"), "lam_committedshipdate": g("shipdate")}
    L.bind(body, t, "customerid", "accounts", ctx["acct"].get(acct))
    L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(acct))
    L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
    L.bind(body, t, "lam_functionallocation", "msdyn_functionallocations", ctx["fab"].get(g("fab")))
    L.bind(body, t, "lam_shipto", "msdyn_functionallocations", ctx["fab"].get(g("shipto")))
    return body


def cleanup(L, ctx, pos):
    """Remove what the s1b handlers produced in the previous run."""
    print("  cleanup: s1b bookings, orders, demo quote versions, VPA-5002 and release opportunities")
    for so in L.q("salesorders?$select=salesorderid,lam_customerpo,description&$filter=lam_customerpo ne null"):
        if so.get("lam_customerpo") in pos or (so.get("lam_customerpo") or "").startswith(CHILD_PREFIX):
            L.api.call("DELETE", f"salesorders({so['salesorderid']})", solution=False)
    for b in L.q("lam_bookings?$select=lam_bookingid,lam_ponumber"):
        p = b.get("lam_ponumber") or ""
        if p in pos or p.startswith(CHILD_PREFIX):
            bid = b["lam_bookingid"]
            for es, pk, f in (("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value"),
                              ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                              ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
                              ("annotations", "annotationid", "_objectid_value")):
                _del(L, es, pk, f"{f} eq {bid}")
            L.api.call("DELETE", f"lam_bookings({bid})", solution=False)
    for v in DYNAMIC_QUOTES:
        for q in L.q(f"quotes?$select=quoteid,statecode&$filter=lam_quoteversionid eq '{v}'"):
            if q.get("statecode") != 0:
                L.soft_patch(f"reopen {v}", "quotes", q["quoteid"], {"statecode": 0, "statuscode": 1})
            _del(L, "quotes", "quoteid", f"quoteid eq {q['quoteid']}")
    # Deal desk (Create deal on a Strategic): deals 70013+ with their logs, notes, packages and emails
    for d in L.q("opportunities?$select=opportunityid,lam_oppid&$filter=startswith(lam_oppid,'70')"):
        n = d.get("lam_oppid") or ""
        if not (n.isdigit() and int(n) >= 70013):
            continue
        did = d["opportunityid"]
        for c in L.q(f"opportunities?$select=opportunityid&$filter=_lam_deal_value eq {did}"):
            L.soft_patch(f"unlink from {n}", "opportunities", c["opportunityid"],
                         {f"{L.nav('opportunity', 'lam_deal')}@odata.bind": None, "lam_gatestatus": None})
        for es, pk, f in (("emails", "activityid", "_regardingobjectid_value"), ("tasks", "activityid", "_regardingobjectid_value"),
                          ("lam_integrationlogs", "lam_integrationlogid", "_lam_opportunity_value"),
                          ("annotations", "annotationid", "_objectid_value")):
            _del(L, es, pk, f"{f} eq {did}")
        _del(L, "opportunities", "opportunityid", f"opportunityid eq {did}")
        print(f"  deleted deal-desk deal {n}")
    _del(L, "lam_integrationlogs", "lam_integrationlogid", "lam_operation eq 'CreateDeal' or lam_operation eq 'SendDealPackage'")
    for o in L.q("opportunities?$select=opportunityid&$filter=contains(lam_gatestatus,'Joined deal 70') or contains(lam_gatestatus,'moved to deal 70')"):
        L.soft_patch("clear deal-desk status", "opportunities", o["opportunityid"], {"lam_gatestatus": None})
    for oid in DYNAMIC_OPPS:
        for o in L.q(f"opportunities?$select=opportunityid&$filter=lam_oppid eq '{oid}'"):
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {o['opportunityid']}")
            _del(L, "quotes", "quoteid", f"_opportunityid_value eq {o['opportunityid']}")
            _del(L, "opportunities", "opportunityid", f"opportunityid eq {o['opportunityid']}")
            print(f"  deleted demo-created {oid}")
    for name in ENTITLEMENTS:  # generated at booking in scene 1.11
        for e in L.q(f"entitlements?$select=entitlementid,statecode&$filter=name eq '{name}'"):
            if e.get("statecode") != 0:
                L.soft_patch(f"draft {name}", "entitlements", e["entitlementid"], {"statecode": 0, "statuscode": 0})
            _del(L, "entitlements", "entitlementid", f"entitlementid eq {e['entitlementid']}")


def restore_batch(L, ctx):
    """Scene 1.5 batch POs back to Received with their PDFs; bookings, holds, tasks and orders the intake agent produced removed."""
    print("  restore Scene 1.5 batch POs " + ", ".join(p[-3:] for p in BATCH))
    with open(os.path.join(M.SEED, "po_documents.json"), encoding="utf-8") as f:
        docs = [p for p in json.load(f) if p["po"] in BATCH]
    api, tb = L.api, "lam_booking"
    touched = set()
    for so in L.q("salesorders?$select=salesorderid,lam_customerpo,description&$filter=lam_customerpo ne null"):
        if so.get("lam_customerpo") in BATCH:
            d = so.get("description") or ""
            if d.startswith("Created from PO intake") or d.startswith("Created from evaluation"):
                api.call("DELETE", f"salesorders({so['salesorderid']})", solution=False)
            else:
                api.call("PATCH", f"salesorders({so['salesorderid']})", {"lam_customerpo": None}, solution=False)
    for p in docs:
        for b in L.q(f"lam_bookings?$select=lam_bookingid,_lam_opportunity_value&$filter=lam_ponumber eq '{p['po']}'"):
            bid = b["lam_bookingid"]
            if b.get("_lam_opportunity_value"):
                touched.add(b["_lam_opportunity_value"])
            for es, pk, fl in (("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value"),
                               ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                               ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
                               ("annotations", "annotationid", "_objectid_value")):
                _del(L, es, pk, f"{fl} eq {bid}")
            api.call("DELETE", f"lam_bookings({bid})", solution=False)
    note_nav = L.nav("annotation", "objectid", tb)
    sys.path.insert(0, os.path.join(HERE, "..", "..", "data", "po"))
    from make_po_pdfs import cjk_font, render
    font = cjk_font()
    for p in docs:
        body = {"lam_name": f"PO {p['po']}", "lam_ponumber": p["po"], "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Received"),
                "lam_intakechannel": M.ch(tb, "lam_intakechannel", p["channel"]), "lam_language": p["language"],
                "lam_poamount": p["total"], "lam_poquoteref": p.get("quoteRef") or p.get("vpaRef") or None,
                "lam_pooppref": p.get("oppRef") or None, "lam_poshipto": p.get("shipTo") or None,
                "lam_poextract": json.dumps(p, indent=1, ensure_ascii=False)}
        bid = L.upsert(f"PO {p['po']}", tb, "lam_bookings", "lam_bookingid", "lam_ponumber", p["po"], body)
        if bid:
            buf = io.BytesIO()
            render(p, font, buf)
            api.call("POST", "annotations", {"subject": f"Customer PO {p['po']}", "filename": f"PO-{p['po']}.pdf",
                                             "mimetype": "application/pdf", "documentbody": base64.b64encode(buf.getvalue()).decode(),
                                             "notetext": f"Received via {p['channel']} ({p['format']}) from {p.get('buyer')}",
                                             f"{note_nav}@odata.bind": f"/lam_bookings({bid})"}, solution=False)
    # booked rollups of the opportunities those bookings touched, their parents and deals, back to the seed values
    seen, todo = set(), list(touched)
    while todo:
        oid = todo.pop()
        if oid in seen:
            continue
        seen.add(oid)
        o = L.q(f"opportunities?$select=_lam_parentopportunity_value,_lam_deal_value&$filter=opportunityid eq {oid}")
        for x in o:
            todo += [v for v in (x.get("_lam_parentopportunity_value"), x.get("_lam_deal_value")) if v]
    fids = set()
    for r in M.rows("opportunities"):
        oid = ctx["opp"].get(r["oppid"])
        if oid not in seen:
            continue
        fids.add(r["oppid"])
        body = {"lam_bookedvalue": M.num(r.get("bookedvalue"))}
        if r.get("bookedvolume"):
            body.update(lam_bookedvolume=int(r["bookedvolume"]), lam_remainingvolume=int(r["remainingvolume"]))
        L.soft_patch(f"reset {r['oppid']}", "opportunities", oid, body)
    assets = {r["equipmentid"] for r in M.rows("assets") if r.get("fid") in fids}
    for r in M.rows("entitlements"):
        eid = ctx["ent"].get(r["name"])
        if eid and r["type"] == "Warranty" and r.get("asset") in assets:
            L.soft_patch(f"draft {r['name']}", "entitlements", eid, {"statecode": 0, "statuscode": 0})
    print(f"  batch restored: {len(docs)} POs Received; {len(seen)} opportunities reset")


def rearm_mdm(L, ctx):
    """Scene 1.3a start state, so the gaps reset alone re-arms it: seeded Prospect customers (Customer 4, 100260) back to their seed
    status without an SAP sold-to, and the MDM requests back to the seed (NCR-2002 Duplicate Check, NCR-2003 Prospect Created);
    requests raised live, and the prospect accounts MDM created for them, are deleted by load_leads."""
    print("s1b: re-arm MDM scene 1.3a (customer status + new customer requests)")
    for r in M.rows("accounts"):
        aid = ctx["acct"].get(r["key"])
        if aid and r["status"] != "Active":
            L.soft_patch(f"re-arm {r['key']} {r['status']}", "accounts", aid,
                         {"lam_customerstatus": M.ch("account", "lam_customerstatus", r["status"]), "lam_sapsoldto": None})
    M.load_leads(L, ctx)


def seed_batch_acceptance(L, ctx):
    """The Traditional Chinese batch PO keeps its own acceptance evidence, independent of Scenario 2."""
    oid = ctx["opp"].get("23462") or L.find("opportunities", "opportunityid", "lam_oppid", "23462")
    if not oid:
        raise RuntimeError("Scene 1 evaluation 23462 is missing")
    existing = L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {oid} and filename eq 'ACC-23462-01.txt'")
    if not existing:
        certificate = ("(synthetic) Acceptance certificate ACC-23462-01\nFID 23462: Kiyo GX evaluation\n"
                       "PASSED - all acceptance criteria met\nSigned: Customer 1 Fab 1 equipment manager\n")
        body = {"subject": "(s1) Acceptance certificate ACC-23462-01 (signed)", "filename": "ACC-23462-01.txt",
                "mimetype": "text/plain", "documentbody": base64.b64encode(certificate.encode()).decode()}
        L.bind(body, "annotation", "objectid", "opportunities", oid, "opportunity")
        L.api.call("POST", "annotations", body, solution=False)


def load(L, ctx):
    t = "opportunity"
    with open(os.path.join(DATA, "po_s1b.json"), encoding="utf-8") as f:
        docs = json.load(f)
    pos = {p["po"] for p in docs}
    rearm_mdm(L, ctx)
    cleanup(L, ctx, pos)
    restore_batch(L, ctx)
    seed_batch_acceptance(L, ctx)

    print("  Fab 2 site + ship-to 300146 for Customer 1")
    tf = "msdyn_functionallocation"
    for code, pid, fn, parent, name in FABS:
        body = {"msdyn_name": name, "lam_code": code, "lam_partnerid": pid, "lam_partnerfunction": M.ch(tf, "lam_partnerfunction", fn),
                "lam_node": "130 nm" if code == "FAB-2" else None, "lam_region": M.ch(tf, "lam_region", "APAC"),
                "lam_badgerequired": True, "lam_exportcontrolclass": M.ch(tf, "lam_exportcontrolclass", "EC-2"),
                "lam_servingplant": "Lam APAC spares hub, plant 4100", "msdyn_address1": "(synthetic) 12 Kexue Rd., Hsinchu Science Park",
                "msdyn_city": "Hsinchu", "msdyn_postalcode": "30078", "msdyn_country": "Taiwan"}
        L.bind(body, tf, "lam_account", "accounts", ctx["acct"].get(C1))
        L.bind(body, tf, "msdyn_parentfunctionallocation", "msdyn_functionallocations", ctx["fab"].get(parent))
        ctx["fab"][code] = ctx["fab"][pid] = L.upsert(f"fl {code}", tf, "msdyn_functionallocations", "msdyn_functionallocationid",
                                                      "lam_code", code, body)

    print("  opportunities 90002 / 70012 / 23457 / 23458 / 23485 / 23486 / 12386 / 90004 / 23471")
    for oid, typ, name, acct, value, parent, deal, x in OPPS:
        body = opp_body(L, ctx, oid, typ, name, acct, value, x)
        body.update(lam_bookedvalue=0, lam_publishedcategory=M.PUBLISHED.get(M.FORECAST.get(x.get("forecast"))),
                    lam_forecastpublished=None, lam_gatestatus=None, lam_orderreference=None)
        if typ == "Deal":
            body.update(lam_approvalsnapshot=None, lam_approveddealvalue=None, lam_costsnapshot=None, lam_costatapproval=None,
                        lam_approvalroute=None)
        ctx["opp"][oid] = rid = L.upsert(oid, t, "opportunities", "opportunityid", "lam_oppid", oid, body)
        if rid:
            L.soft_patch(f"clear {oid}", "opportunities", rid, {"lam_gatestatus": None, "lam_forecastpublished": None, "lam_bookedvalue": 0,
                                                                 **({"lam_approvalsnapshot": None} if typ == "Deal" else {})})
    for oid, typ, name, acct, value, parent, deal, x in OPPS:
        body = {}
        L.bind(body, t, "lam_parentopportunity", "opportunities", ctx["opp"].get(parent))
        if deal:
            L.bind(body, t, "lam_deal", "opportunities", ctx["opp"].get(deal))
        elif typ == "Transaction":
            body[f"{L.nav(t, 'lam_deal')}@odata.bind"] = None
        if oid in ("23457", "23458"):
            rid = ctx["opp"].get(oid)
            if not rid or (deal and not ctx["opp"].get(deal)):
                raise RuntimeError(f"Cannot reset Scene 1.4a membership for {oid}: opportunity or deal missing")
            L.api.call("PATCH", f"opportunities({rid})", body, solution=False)
        else:
            L.soft_patch(f"links {oid}", "opportunities", ctx["opp"].get(oid), body)
    b = {}
    L.bind(b, t, "lam_parentopportunity", "opportunities", ctx["opp"].get("90004"))
    L.soft_patch("23470 under 90004", "opportunities", ctx["opp"].get("23470"), b)

    print("  deal 70001 back to its approved baseline (UC1.4 changes it live)")
    for r in M.rows("opportunities"):
        if r["oppid"] == "70001":
            M.reset_scene_deal(L, ctx["opp"].get(r["oppid"]), r)
    L.soft_patch("reset 90001 booked", "opportunities", ctx["opp"].get("90001"), {"lam_bookedvalue": None})
    L.soft_patch("reset 12386 refs", "opportunities", ctx["opp"].get("12386"), {"lam_contractref": None, "lam_orderreference": None})

    print("  quotes 400231 / 400232 / 400235 / 400241-400243")
    tq, tl = "quote", "quotedetail"
    for ver, num, oid, acct, vt, prim, cfg, lines in QUOTES:
        body = {"name": f"Quote {ver}", "lam_quoteversionid": ver, "lam_versiontype": M.ch(tq, "lam_versiontype", vt), "lam_isprimary": prim,
                "lam_configuration": cfg, "lam_configstatus": M.ch(tq, "lam_configstatus", "Not Checked"),
                "description": "(synthetic) s1b gap scene quote", "lam_changesfromprevious": None, "lam_approvedby": None}
        L.bind(body, tq, "customerid", "accounts", ctx["acct"].get(acct))
        L.bind(body, tq, "opportunityid", "opportunities", ctx["opp"].get(oid))
        L.bind(body, tq, "pricelevelid", "pricelevels", ctx.get("pricelist"))
        qid = ctx["quote"][ver] = L.upsert(ver, tq, "quotes", "quoteid", "lam_quoteversionid", ver, body, create_only={"quotenumber": num})
        if not qid:
            continue
        L.soft_patch(f"reset {ver}", "quotes", qid, {"description": "(synthetic) s1b gap scene quote", "lam_changesfromprevious": None,
                                                    "lam_serviceorderno": None, "lam_customerproject": None, "lam_releasehold": None})
        _del(L, "annotations", "annotationid", f"_objectid_value eq {qid}")
        for ln, sku, qty, lst, price, disc, credit, cov in lines:
            lb = {"lineitemnumber": ln, "quantity": qty, "ispriceoverridden": True, "priceperunit": price, "lam_listprice": lst,
                  "lam_finalprice": price, "lam_discountpct": disc, "lam_creditamount": credit,
                  "lam_credittype": "System credit" if credit else None, "lam_coveredtool": cov,
                  "lam_contractpriceterms": LINE_EXCEPTIONS.get((ver, ln)),
                  "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({ctx['prod'].get(sku)})",
                  "uomid@odata.bind": f"/uoms({ctx['uom']})"}
            L.upsert_where(f"quote line {ver}/{ln}", "quotedetails", "quotedetailid", f"_quoteid_value eq {qid} and lineitemnumber eq {ln}", lb)
        for ex in L.q(f"quotedetails?$select=quotedetailid,lineitemnumber&$filter=_quoteid_value eq {qid}"):
            if ex.get("lineitemnumber") not in {x[0] for x in lines}:
                L.api.call("DELETE", f"quotedetails({ex['quotedetailid']})", solution=False)

    print("  offering catalog terms, equipment 54690 for FID 23485, Customer 1 booking rule versions")
    for sku, terms in CATALOG_TERMS.items():
        for pr in L.q(f"products?$select=productid,{','.join(terms)}&$filter=productnumber eq '{sku}'"):
            empty = {k: v for k, v in terms.items() if not pr.get(k)}
            if empty:
                L.soft_patch(f"catalog {sku}", "products", pr["productid"], empty)
    equip, fid, sku, name = ASSET
    ta = "msdyn_customerasset"
    body = {"msdyn_name": name, "lam_equipmentid": equip, "lam_originalfid": fid, "lam_application": "Conductor etch"}
    L.bind(body, ta, "msdyn_account", "accounts", ctx["acct"].get(C1))
    L.bind(body, ta, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get("FAB-2"))
    L.bind(body, ta, "msdyn_product", "products", ctx["prod"].get(sku))
    ctx["asset"][equip] = L.upsert(f"asset {equip}", ta, "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", equip, body)
    tr = "lam_bookingrule"
    for rname, typ, val, frm, to, st, by, why in RULES:
        body = {"lam_name": rname, "lam_ruletype": RULE_TYPE[typ], "lam_rulevalue": val, "lam_effectivefrom": frm,
                "lam_effectiveto": to, "lam_rulestatus": RULE_STATUS[st], "lam_approvedby": by or None,
                "lam_changereason": why}
        L.bind(body, tr, "lam_account", "accounts", ctx["acct"].get(C1))
        L.upsert(rname, tr, "lam_bookingrules", "lam_bookingruleid", "lam_name", rname, body)

    print("  slot requests CTL-610047 (23457) / CTL-610048 (23471, draft)")
    ts = "lam_slotrequest"
    for sid, oid, ver, req, com, st, loc in SLOTS:
        body = {"lam_name": sid, "lam_requesteddate": req, "lam_committedshipdate": com, "lam_buildlocation": loc,
                "lam_slotstatus": M.ch(ts, "lam_slotstatus", st), "lam_approveddate": "2027-01-10" if st == "Approved" else None,
                "lam_kinaxisref": None}
        L.bind(body, ts, "lam_opportunity", "opportunities", ctx["opp"].get(oid))
        L.bind(body, ts, "lam_quote", "quotes", ctx["quote"].get(ver))
        rid = L.upsert(sid, ts, "lam_slotrequests", "lam_slotrequestid", "lam_name", sid, body)
        if rid:
            L.soft_patch(f"reset {sid}", "lam_slotrequests", rid, {"lam_committedshipdate": com, "lam_approveddate": body["lam_approveddate"],
                                                                   "lam_kinaxisref": None, "lam_buildlocation": loc})
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_slotrequest_value eq {rid}")
            _del(L, "tasks", "activityid", f"_regardingobjectid_value eq {ctx['opp'].get(oid)}")
    for oid, *_ in OPPS:
        if ctx["opp"].get(oid):
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {ctx['opp'][oid]}")
    for oid in ("70001", "23470", "90001"):
        if ctx["opp"].get(oid):  # only logs written by the s1b handlers (their operations start with S1B / are s1b-specific)
            _del(L, "lam_integrationlogs", "lam_integrationlogid",
                 f"_lam_opportunity_value eq {ctx['opp'][oid]} and startswith(lam_operation,'S1B')")

    a4 = ctx["acct"].get(C4)
    if a4:  # rep notification written by the s1b MDM activation wrapper (UC1.3-08)
        _del(L, "tasks", "activityid", f"_regardingobjectid_value eq {a4} and startswith(subject,'Customer active')")

    print("  PO intake: 4500098778 (batch), 4500098779 (two tools + service), 4500098780 (changed package), 4500098781 (VPA release)")
    tb = "lam_booking"
    note_nav = L.nav("annotation", "objectid", "lam_booking")
    sys.path.insert(0, PDFDIR)
    from make_po_pdfs import cjk_font, render
    font = cjk_font()
    for p in docs:
        body = {"lam_name": f"PO {p['po']}", "lam_ponumber": p["po"], "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Received"),
                "lam_intakechannel": M.ch(tb, "lam_intakechannel", p["channel"]), "lam_language": p["language"],
                "lam_poamount": p["total"], "lam_poquoteref": p.get("quoteRef") or p.get("vpaRef") or None,
                "lam_pooppref": p.get("oppRef") or None, "lam_poshipto": p.get("shipTo") or None,
                "lam_poextract": json.dumps(p, indent=1, ensure_ascii=False)}
        bid = L.upsert(f"PO {p['po']}", tb, "lam_bookings", "lam_bookingid", "lam_ponumber", p["po"], body)
        if bid:
            buf = io.BytesIO()
            render(p, font, buf)
            L.api.call("POST", "annotations", {"subject": f"Customer PO {p['po']}", "filename": f"PO-{p['po']}.pdf",
                                               "mimetype": "application/pdf", "documentbody": base64.b64encode(buf.getvalue()).decode(),
                                               "notetext": f"Received via {p['channel']} ({p['format']}) from {p.get('buyer')}",
                                               f"{note_nav}@odata.bind": f"/lam_bookings({bid})"}, solution=False)
    for oid in ("90002", "70012"):
        L.soft_patch(f"booked {oid}", "opportunities", ctx["opp"].get(oid), {"lam_bookedvalue": 0})

    print("  Deals & Packages: PKG-1001 (70001 + 70012); other packages and package links removed")
    pkg_nav = L.nav(t, "lam_package")
    for o in L.q("opportunities?$select=opportunityid&$filter=_lam_package_value ne null"):
        try:
            L.api.call("DELETE", f"opportunities({o['opportunityid']})/{pkg_nav}/$ref", solution=False)
        except RuntimeError as e:
            print(f"  warn unlink package: {str(e)[:120]}")
    _del(L, "opportunities", "opportunityid", f"lam_opptype eq {PACKAGE} and lam_oppid ne 'PKG-1001'")
    body = {"name": "Customer 1 Fab 2 etch package (PKG-1001)", "lam_oppid": "PKG-1001", "lam_opptype": PACKAGE,
            "msdyn_forecastcategory": 100000004, "estimatedvalue": None,
            "description": "(synthetic) Package grouping deals 70001 and 70012; holds no value of its own"}
    L.bind(body, t, "customerid", "accounts", ctx["acct"].get(C1))
    L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(C1))
    pid = L.upsert("PKG-1001", t, "opportunities", "opportunityid", "lam_oppid", "PKG-1001", body)
    for oid in ("70001", "70012"):
        if pid and ctx["opp"].get(oid):
            L.soft_patch(f"{oid} in PKG-1001", "opportunities", ctx["opp"][oid], {f"{pkg_nav}@odata.bind": f"/opportunities({pid})"})
    print("  s1b seed done")
