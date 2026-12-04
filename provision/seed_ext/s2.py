"""Seed for package `s2` (Scenario 2 gaps: refurb, upgrade, evaluation, software, revisions; scenes 2.6-2.9 and inserts into 2.1-2.5).
Runs in reset step `gaps`; idempotent. Everything is synthetic demo data using the workbook example values (Scenario 2.c).

- Deal 70003 (Refurbished and Upgrades Only, Approved) holding 23460 (Reliant) and 23461 (upgrade); Refurb/Used approval rules
  (Refurbished & Upgrades BD, Financial ADM, Treasury).
- lam_variantrule: release rules by order type, eval booking pass, entitlement check point, eval auto-category, automated checks,
  revision guardrails, material-change rules, software tiers, booking threshold, demo clock, transaction-type required fields.
- lam_toolrequirement (net tool requirement on 90001), lam_legalreview LR-23463-01 (Pending).
- 23465 liner kit (quote 400131_v1, PO 4500099133), 23466 evaluation clone (quote 400133_v1, zero-value PO 4500099132),
  eval quote 400132_v1 on 23464, upgrade PO 4500099131 (RF2 only, quote 400128_v2 created live), historical BK-23462-01.
Reset removes what the s2 handlers created (orders, slot requests, quote versions, entitlements, child assets, logs, tasks).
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
PDFDIR = os.path.join(HERE, "..", "..", "data", "po")
C1 = "100245"
S2_OPPS = ("23460", "23461", "23462", "23463", "23464", "23465", "23466", "70003")
LIVE_OPPS = ("23467", "24567")  # created live by the s2 handlers / license booking
LIVE_QUOTE_PREFIX = ("400127_v", "400128_v", "400131_v", "400132_v", "400133_v")
KEEP_QUOTES = ("400127_v1", "400128_v1", "400131_v1", "400132_v1", "400133_v1")
S2_POS = ("4500099130", "4500099131", "4500099132", "4500099133")
ENT_NAMES = ("ENT-21345-UPG-RF2", "ENT-21345-UPG-LINER", "ENT-23463-SW")
OT = {"System": 520000000, "Upgrade": 520000001, "Evaluation": 520000002, "Software": 520000003}
RT = {"Release": 520000000, "Booking Pass": 520000001, "Entitlement Check": 520000002, "Eval Auto-Category": 520000003,
      "Automated Check": 520000004, "Guardrail": 520000005, "Material Change": 520000006, "Software Tier": 520000007,
      "Booking Threshold": 520000008, "Demo Clock": 520000009, "Transaction Type": 520000010}
LEGAL = {"Pending": 520000000, "Approved": 520000001, "Approved with changes": 520000002, "Rejected": 520000003}

APPROVAL_RULES = [  # name, dimension, threshold, role, sequence
    ("RU deal review - Refurbished and Upgrades BD", 520000002, 0, "Refurbished & Upgrades BD", 1),
    ("RU discount above 15 pct", 520000000, 15, "Refurbished & Upgrades BD", 1),
    ("RU margin below 45 pct - BD", 520000001, 45, "Refurbished & Upgrades BD", 1),
    ("RU margin below 45 pct - Finance", 520000001, 45, "Financial ADM", 2),
    ("RU payment terms over 60 days", 520000003, 60, "Treasury", 3),
]

# name, type, ordertype, trigger, requirement, setting, seq, approverrole, threshold, watched, comparator
RULES = [
    ("REL-SYSTEM", "Release", "System", "Slot approved in Kinaxis", "SAP system order (ZOR) created at slot approval; released to ship once the PO is booked and validated", "Slot -> SO at slot approval -> release at booking", 10, None, None, None, None),
    ("REL-UPGRADE-CFG", "Release", "Upgrade", "Configurable upgrade: slot approved", "Upgrade order created at slot approval; released at booking; IB link at booking, configuration changes at FS install", "Slot -> SO at slot approval -> release at booking", 20, None, None, None, None),
    ("REL-UPGRADE-KIT", "Release", "Upgrade", "Upgrade kit (no configuration): PO booked", "No slot request; SAP upgrade order requested from the accepted quote at booking and released immediately", "No slot -> SO at booking -> release", 30, None, None, None, None),
    ("REL-EVAL", "Release", "Evaluation", "Zero-value PO booked + slotting approval + shipping approval", "ZEVL evaluation order (no charge) released only when all three gates are met, in any order", "Gates: booking, slotting approval, shipping approval", 40, None, None, None, None),
    ("REL-SOFTWARE", "Release", "Software", "PO booked + legal/commercial approvals complete", "Software order released at booking; license keys requested from the license server; no slot", "No slot -> SO at booking -> license keys", 50, None, None, None, None),
    ("BKP-EVAL-2", "Booking Pass", "Evaluation", "Buy-out PO received after acceptance Passed", "Second booking pass requires: signed acceptance certificate; buy-out PO at the accepted evaluation price", "Required docs: Acceptance certificate; Buy-out PO", 60, "Order Manager", None, None, None),
    ("ENT-CHECKPOINT", "Entitlement Check", None, "Upgrade and software entitlements", "Where the entitlement agent checks upgrade/software entitlements (Lam to decide)", "Booking", 70, None, None, None, None),
    ("EVAL-AUTOCAT", "Eval Auto-Category", "Evaluation", "Slotting approval decision", "Rejected -> forecast Lost; Pending -> stays Upside; Approved -> stays Upside until booking", "On", 80, None, None, None, None),
    ("AUTO-SLOTTING", "Automated Check", "Evaluation", "Slotting approval", "Recorded by the Product Group in D365 (could be a rule-based auto-check or Power Automate approval)", "Manual (Product Group approval)", 90, "Product Group", None, None, None),
    ("AUTO-SHIPPING", "Automated Check", "Evaluation", "Shipping approval", "Recorded by Trade Compliance/Logistics (could be an export-licence auto-check)", "Manual (Logistics approval)", 100, "Logistics", None, None, None),
    ("GR-DEALVALUE", "Guardrail", None, "Quote revision", "Approval stands if deal value drops by no more than the tolerance", "Tolerance 2%", 110, "Refurbished & Upgrades BD", 2, "Deal Value", "drop % <="),
    ("GR-MARGIN", "Guardrail", None, "Quote revision", "Approval stands if margin drops by no more than the tolerance", "Tolerance 0.5 pt", 120, "Financial ADM", 0.5, "Margin", "drop pt <="),
    ("GR-TERMS", "Guardrail", None, "Quote revision", "Approval stands if payment terms lengthen by no more than the tolerance", "Tolerance 15 days", 130, "Treasury", 15, "Payment Terms", "increase days <="),
    ("GR-DISCOUNT", "Guardrail", None, "Quote revision", "Any increase in maximum discount re-opens the approval", "Tolerance 0 pt", 140, "Refurbished & Upgrades BD", 0, "Discount", "increase pt <="),
    ("MC-CONFIG", "Material Change", None, "Configuration changed on a revision", "Material: re-run SAP VC, re-commit the slot in Kinaxis, re-approve affected roles", "Material", 150, None, None, "Configuration", "changed"),
    ("MC-VALUE", "Material Change", None, "Total changed on a revision", "Material when the quote total moves more than 2% or any guardrail input gets worse", "> 2%", 160, None, 2, "Quote total", "delta % >"),
    ("MC-TERMS", "Material Change", None, "Payment terms changed", "Material when terms exceed the Treasury guardrail", "> 60 days", 170, "Treasury", 60, "Payment Terms", ">"),
    ("SW-TIER-1", "Software Tier", "Software", "Volume discount up to 5%", "Tier 1 - 5% volume: auto-approved", "Auto", 180, None, 5, "Discount", "<="),
    ("SW-TIER-2", "Software Tier", "Software", "Volume discount up to 10%", "Tier 2 - 10% volume: Software Product Manager approves", "Approval", 190, "Software Product Manager", 10, "Discount", "<="),
    ("SW-TIER-3", "Software Tier", "Software", "Volume discount above 10%", "Tier 3 - 15% volume: Software Product Manager and Finance approve", "Approval", 200, "Software Product Manager; Financial ADM", 15, "Discount", "<="),
    ("BOOK-THRESHOLD", "Booking Threshold", None, "PO amount", "Below the threshold the PO Intake Agent builds and validates the booking packet without manual preparation", "USD 50,000,000", 210, "Order Manager", 50000000, "PO amount", "<"),
    ("DEMO-CLOCK", "Demo Clock", None, "Overdue evaluation check", "POC clock used by the overdue rule (no waiting for real time)", "2027-08-15", 220, None, None, None, None),
    ("TT-RELIANT", "Transaction Type", "System", "Reliant (refurbished/used)", "Required: Refurbished or used; Original application, node and fab; New application, node and fab; Target configuration", "lam_refurbished;lam_originalapplication;lam_originalnode;lam_originalfab;lam_application;lam_node;lam_newfab", 230, None, None, None, None),
    ("TT-UPGRADE", "Transaction Type", "Upgrade", "Upgrade", "Required: Installed tool; With or without configuration; Onsite or offsite", "lam_installedasset;lam_withconfiguration;lam_upgradelocation", 240, None, None, None, None),
    ("TT-EVAL", "Transaction Type", "Evaluation", "Evaluation", "Required: Evaluation terms; Acceptance window end; Slotting approval; Shipping approval", "lam_evaluationterms;lam_acceptancewindowend;lam_slottingapproval;lam_shippingapproval", 250, None, None, None, None),
    ("TT-SOFTWARE", "Transaction Type", "Software", "Software", "Required: Subscription term; Discount tier; Renewal uplift", "lam_subscriptionmonths;lam_discounttier;lam_renewaluplift", 260, None, None, None, None),
]

TOOLREQ = [  # name, application, node, fab, quarter, required, reused, source
    ("TR-90001-27Q3 Conductor etch 130 nm Fab 1", "Conductor etch", "130 nm", "Fab 1", "2027-Q3", 3, 0,
     "(synthetic) Customer 1 capacity plan: 3 etch tools for Fab 1 130 nm in 2027-Q3. Reused tools are counted from Reliant opportunities."),
    ("TR-90001-27Q4 Conductor etch 130 nm Fab 1", "Conductor etch", "130 nm", "Fab 1", "2027-Q4", 2, 0, "(synthetic) Customer 1 capacity plan."),
    ("TR-90001-27Q3 Wafer clean 180 nm Fab", "Wafer clean", "180 nm", "Fab", "2027-Q3", 1, 0, "(synthetic) Original application of the reused tool."),
]

EVAL_TERMS = "(synthetic) 90-day evaluation at no charge; buy-out at accepted price USD 9.5M or return at Lam cost"
OWN_LAM = "Lam Research retains ownership during the evaluation (loaned equipment); title transfers to the customer on buy-out"

PO_BASE = {"channel": "Email", "format": "PDF", "language": "en", "poDate": "2027-02-01",
           "soldTo": {"name": "Customer 1 APAC Ltd.", "partnerId": "290", "address": "9F, Zhifu Rd., Zhongshan Dist., Taipei City 10466, Taiwan"},
           "buyer": "Lin Wu <lin.wu@customer1.example>", "shipTo": "300145", "vpaRef": "", "currency": "USD", "paymentTerms": "Net 30",
           "incoterms": "EXW", "creditApplied": 0, "original": None}
POS = [
    dict(PO_BASE, po="4500099131", quoteRef="400128_v2", oppRef="FID 23461", requisition="REQ-7861",
         lines=[{"line": 10, "material": "UPG-KGX-RF2", "description": "(synthetic) Kiyo GX RF upgrade kit - with configuration, tool 21345",
                 "qty": 1, "unitPrice": 420000, "amount": 420000}], total=420000,
         notes="Upgrade for installed tool 21345 (onsite). Configurable upgrade - RF generator."),
    dict(PO_BASE, po="4500099132", quoteRef="", oppRef="FID 23466", requisition="REQ-7862", channel="Portal", format="Portal",
         lines=[{"line": 10, "material": "KIYO-GX", "description": "Kiyo GX evaluation tool (no charge)", "qty": 1, "unitPrice": 0, "amount": 0}],
         total=0, notes="Zero-value evaluation PO. Evaluation terms per Lam evaluation agreement for FID 23466."),
    dict(PO_BASE, po="4500099133", quoteRef="400131_v1", oppRef="FID 23465", requisition="REQ-7863",
         lines=[{"line": 10, "material": "UPG-KGX-LINER", "description": "(synthetic) Kiyo GX chamber liner kit - without configuration",
                 "qty": 1, "unitPrice": 60000, "amount": 60000}], total=60000, notes="Upgrade kit, no configuration. Fit to tool 21345."),
]


def _del(L, es, pk, flt):
    for r in L.q(f"{es}?$select={pk}&$filter={flt}"):
        try:
            L.api.call("DELETE", f"{es}({r[pk]})", solution=False)
        except RuntimeError as e:
            print(f"  warn delete {es}: {str(e)[:120]}")


def _del_booking(L, bid):
    for es, pk, f in (("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value"),
                      ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                      ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
                      ("annotations", "annotationid", "_objectid_value")):
        _del(L, es, pk, f"{f} eq {bid}")
    _del(L, "lam_bookings", "lam_bookingid", f"lam_bookingid eq {bid}")


def _del_quote(L, qid, label):
    q = L.q(f"quotes?$select=statecode&$filter=quoteid eq {qid}")
    if q and q[0].get("statecode") != 0:
        L.soft_patch(f"reopen {label}", "quotes", qid, {"statecode": 0, "statuscode": 1})
    _del(L, "quotes", "quoteid", f"quoteid eq {qid}")


EVAL_TOOLS = (  # (opp, install date) - Lam-owned evaluation tools; no customer account so account installed-base counts stay unchanged
    ("23462", "2027-01-20"), ("23464", None), ("23466", "2027-01-25"))


def _eval_tools(L, ctx):
    print("  evaluation tool assets EV-23462 / EV-23464 / EV-23466 (Lam-owned, at Customer 1 Fab 1) linked to their opportunities")
    ta, t = "msdyn_customerasset", "opportunity"
    ref = L.q("msdyn_customerassets?$select=_msdyn_functionallocation_value,_msdyn_product_value&$filter=lam_equipmentid eq '21345'")
    for oppid, inst in EVAL_TOOLS:
        eq = f"EV-{oppid}"
        body = {"msdyn_name": f"{eq} - Kiyo GX evaluation tool (Lam-owned, FID {oppid})", "lam_equipmentid": eq,
                "lam_serial": f"(synthetic) KGX-EV-{oppid}", "lam_originalfid": oppid, "lam_configasshipped": "L6, 6 PMs",
                "lam_configasmaintained": "L6, 6 PMs" if inst else None, "lam_installdate": inst,
                "lam_asshippedbom": "BOM revision D (synthetic)", "lam_asmaintainedbom": "BOM revision D (synthetic)",
                "lam_toolstatus": M.ch(ta, "lam_toolstatus", "Up")}
        if ref:
            if ref[0].get("_msdyn_functionallocation_value"):
                L.bind(body, ta, "msdyn_functionallocation", "msdyn_functionallocations", ref[0]["_msdyn_functionallocation_value"])
            if ref[0].get("_msdyn_product_value"):
                L.bind(body, ta, "msdyn_product", "products", ref[0]["_msdyn_product_value"])
        aid = L.upsert(f"asset {eq}", ta, "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", eq,
                       {k: v for k, v in body.items() if v is not None})
        L.soft_patch(f"{eq} reset", "msdyn_customerassets", aid, {"lam_configasmaintained": body["lam_configasmaintained"],
                                                                  "lam_installdate": inst, "lam_upgradestatus": None})
        ctx["asset"][eq] = aid
        if aid and ctx["opp"].get(oppid):
            L.soft_patch(f"{oppid} tool", "opportunities", ctx["opp"][oppid],
                         {f"{L.nav(t, 'lam_installedasset')}@odata.bind": f"/msdyn_customerassets({aid})"})


def cleanup(L, ctx):
    print("  cleanup: s2 orders, bookings, quote versions, slot requests, entitlements, child assets, logs, tasks")
    opp_ids = {o: L.find("opportunities", "opportunityid", "lam_oppid", o) for o in S2_OPPS + LIVE_OPPS}
    for so in L.q("salesorders?$select=salesorderid,lam_customerpo,description,_opportunityid_value,statecode"):
        mine = (so.get("lam_customerpo") in S2_POS or "(s2)" in (so.get("description") or "")
                or (so.get("_opportunityid_value") in {opp_ids.get(o) for o in ("23460", "23461", "23465", "23466")}))
        if mine:
            if so.get("statecode") not in (0, None):
                L.soft_patch("reopen so", "salesorders", so["salesorderid"], {"statecode": 0, "statuscode": 1})
            _del(L, "salesorders", "salesorderid", f"salesorderid eq {so['salesorderid']}")
    for b in L.q("lam_bookings?$select=lam_bookingid,lam_ponumber"):
        if (b.get("lam_ponumber") or "") in S2_POS:
            _del_booking(L, b["lam_bookingid"])
    # Base-seed POs used by s2 (buy-out 4500099120, software 4500098776): keep the PO document, put them back in the inbox, drop their orders.
    for so in L.q("salesorders?$select=salesorderid,statecode&$filter=lam_customerpo eq '4500099120' or lam_customerpo eq '4500098776'"):
        if so.get("statecode") not in (0, None):
            L.soft_patch("reopen so", "salesorders", so["salesorderid"], {"statecode": 0, "statuscode": 1})
        _del(L, "salesorders", "salesorderid", f"salesorderid eq {so['salesorderid']}")
    for b in L.q("lam_bookings?$select=lam_bookingid,lam_ponumber&$filter=lam_ponumber eq '4500099120' or lam_ponumber eq '4500098776'"):
        bid = b["lam_bookingid"]
        for es, pk, f in (("tasks", "activityid", "_regardingobjectid_value"), ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                          ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value")):
            _del(L, es, pk, f"{f} eq {bid}")
        _del(L, "annotations", "annotationid", f"_objectid_value eq {bid} and startswith(subject,'(s2)')")
        tb = "lam_booking"
        L.soft_patch(f"reset PO {b['lam_ponumber']}", "lam_bookings", bid, {
            "lam_name": f"PO {b['lam_ponumber']}", "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Received"), "lam_bookingunit": None,
            "lam_bookedvalue": None, "lam_bookeddate": None, "lam_sapsoid": None, "lam_agentfindings": None, "lam_holdreason": None,
            "lam_touchless": False, "lam_approver": None, "lam_billingref": None, "lam_requireddocs": None,
            f"{L.nav(tb, 'lam_opportunity', 'opportunity')}@odata.bind": None, f"{L.nav(tb, 'lam_salesorder', 'salesorder')}@odata.bind": None,
            f"{L.nav(tb, 'lam_quote', 'quote')}@odata.bind": None})
    for name in ENT_NAMES:
        for e in L.q(f"entitlements?$select=entitlementid,statecode&$filter=name eq '{name}'"):
            if e.get("statecode") != 0:
                L.soft_patch(f"deactivate {name}", "entitlements", e["entitlementid"], {"statecode": 0, "statuscode": 0})
            _del(L, "entitlements", "entitlementid", f"entitlementid eq {e['entitlementid']}")
    a21345 = ctx["asset"].get("21345") or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "21345")
    if a21345:
        _del(L, "msdyn_customerassets", "msdyn_customerassetid", f"_msdyn_parentasset_value eq {a21345}")
        L.soft_patch("reset 21345 upgrades", "msdyn_customerassets", a21345, {"lam_installedupgrades": "None", "lam_asmaintainedbom": "BOM revision C (synthetic)", "lam_upgradestatus": None})
    for q in L.q("quotes?$select=quoteid,lam_quoteversionid,_opportunityid_value"):
        v = q.get("lam_quoteversionid") or ""
        if (v.startswith(LIVE_QUOTE_PREFIX) and v not in KEEP_QUOTES) or q.get("_opportunityid_value") in (opp_ids.get("24567"), opp_ids.get("23467")):
            _del_quote(L, q["quoteid"], v)
    for oid in S2_OPPS:
        rid = opp_ids.get(oid)
        if not rid:
            continue
        _del(L, "lam_slotrequests", "lam_slotrequestid", f"_lam_opportunity_value eq {rid}")
        _del(L, "lam_legalreviews", "lam_legalreviewid", f"_lam_opportunity_value eq {rid}")
        _del(L, "lam_toolrequirements", "lam_toolrequirementid", f"_lam_opportunity_value eq {rid}")
        if oid in ("23460", "23461", "23463", "23465", "23466", "70003"):
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {rid}")
            _del(L, "tasks", "activityid", f"_regardingobjectid_value eq {rid}")
        else:  # 23462 / 23464 are also used by other scenes: only remove what the s2 handlers wrote
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {rid} and startswith(lam_operation,'S2')")
            _del(L, "tasks", "activityid", f"_regardingobjectid_value eq {rid} and startswith(subject,'(s2)')")
        _del(L, "annotations", "annotationid", f"_objectid_value eq {rid} and startswith(subject,'(s2)')")
    for strat in ("90001", "90005"):  # 90005 = legacy parent before the workbook realignment
        pid = L.find("opportunities", "opportunityid", "lam_oppid", strat)
        if pid:
            _del(L, "lam_toolrequirements", "lam_toolrequirementid", f"_lam_opportunity_value eq {pid} and startswith(lam_name,'TR-9000')")
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {pid} and startswith(lam_operation,'S2')")
    _del(L, "tasks", "activityid", "startswith(subject,'IB data steward: update equipment 21345')")
    _del(L, "lam_integrationlogs", "lam_integrationlogid", "lam_operation eq 'S2Action'")
    for oid in LIVE_OPPS:
        rid = opp_ids.get(oid)
        if rid:
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {rid}")
            _del(L, "opportunities", "opportunityid", f"opportunityid eq {rid}")
            print(f"  deleted live-created {oid}")
    for q in ("400128_v1", "400127_v1", "400129_v1"):
        qid = ctx["quote"].get(q) or L.find("quotes", "quoteid", "lam_quoteversionid", q)
        if qid:
            _del(L, "lam_integrationlogs", "lam_integrationlogid", f"_lam_quote_value eq {qid}")
            _del(L, "tasks", "activityid", f"_regardingobjectid_value eq {qid}")


def _opp(L, ctx, oid, body, parent="90001"):
    t = "opportunity"
    L.bind(body, t, "customerid", "accounts", ctx["acct"].get(C1))
    L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(C1))
    L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
    L.bind(body, t, "lam_functionallocation", "msdyn_functionallocations", ctx["fab"].get("FAB-1"))
    L.bind(body, t, "lam_parentopportunity", "opportunities", ctx["opp"].get(parent))
    ctx["opp"][oid] = rid = L.upsert(oid, t, "opportunities", "opportunityid", "lam_oppid", oid, body)
    return rid


def _quote(L, ctx, ver, num, oid, vt, lines, extra=None):
    tq = "quote"
    body = {"name": f"Quote {ver}", "lam_quoteversionid": ver, "lam_versiontype": M.ch(tq, "lam_versiontype", vt), "lam_isprimary": True,
            "description": "(synthetic) s2 gap scene quote", "lam_changesfromprevious": None}
    body.update(extra or {})
    L.bind(body, tq, "customerid", "accounts", ctx["acct"].get(C1))
    L.bind(body, tq, "opportunityid", "opportunities", ctx["opp"].get(oid))
    L.bind(body, tq, "pricelevelid", "pricelevels", ctx.get("pricelist"))
    qid = L.find("quotes", "quoteid", "lam_quoteversionid", ver)
    if qid:
        st = L.q(f"quotes?$select=statecode&$filter=quoteid eq {qid}")
        if st and st[0].get("statecode") != 0:
            L.soft_patch(f"reopen {ver}", "quotes", qid, {"statecode": 0, "statuscode": 1})
    qid = ctx["quote"][ver] = L.upsert(ver, tq, "quotes", "quoteid", "lam_quoteversionid", ver, body, create_only={"quotenumber": num})
    if not qid:
        return None
    for ln, sku, qty, lst, price, cov in lines:
        lb = {"lineitemnumber": ln, "quantity": qty, "ispriceoverridden": True, "priceperunit": price, "lam_listprice": lst,
              "lam_finalprice": price, "lam_coveredtool": cov, "quoteid@odata.bind": f"/quotes({qid})",
              "lam_waterfall": None, "lam_equipmentids": None, "lam_standardfeatures": None, "lam_optionalfeatures": None, "lam_linecost": None,
              "productid@odata.bind": f"/products({ctx['prod'].get(sku)})", "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        L.upsert_where(f"quote line {ver}/{ln}", "quotedetails", "quotedetailid", f"_quoteid_value eq {qid} and lineitemnumber eq {ln}", lb)
    for ex in L.q(f"quotedetails?$select=quotedetailid,lineitemnumber&$filter=_quoteid_value eq {qid}"):
        if ex.get("lineitemnumber") not in {x[0] for x in lines}:
            L.api.call("DELETE", f"quotedetails({ex['quotedetailid']})", solution=False)
    return qid


def _po(L, ctx, p, font, render):
    tb = "lam_booking"
    body = {"lam_name": f"PO {p['po']}", "lam_ponumber": p["po"], "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Received"),
            "lam_intakechannel": M.ch(tb, "lam_intakechannel", p["channel"]), "lam_language": p["language"],
            "lam_poamount": p["total"], "lam_poquoteref": p.get("quoteRef") or None, "lam_pooppref": p.get("oppRef") or None,
            "lam_poshipto": p.get("shipTo") or None, "lam_poextract": json.dumps(p, indent=1, ensure_ascii=False)}
    bid = L.upsert(f"PO {p['po']}", tb, "lam_bookings", "lam_bookingid", "lam_ponumber", p["po"], body)
    if bid:
        buf = io.BytesIO()
        render(p, font, buf)
        L.api.call("POST", "annotations", {"subject": f"Customer PO {p['po']}", "filename": f"PO-{p['po']}.pdf", "mimetype": "application/pdf",
                                           "documentbody": base64.b64encode(buf.getvalue()).decode(),
                                           "notetext": f"Received via {p['channel']} ({p['format']}) from {p.get('buyer')}",
                                           f"{L.nav('annotation', 'objectid', 'lam_booking')}@odata.bind": f"/lam_bookings({bid})"}, solution=False)
    return bid


def load(L, ctx):
    t = "opportunity"
    cleanup(L, ctx)

    print("  approval rules for Refurb/Used deals (Refurbished & Upgrades BD, Financial ADM, Treasury)")
    for name, dim, thr, role, seq in APPROVAL_RULES:
        L.upsert(name, "lam_approvalrule", "lam_approvalrules", "lam_approvalruleid", "lam_name", name,
                 {"lam_name": name, "lam_dimension": dim, "lam_threshold": thr, "lam_approverrole": role, "lam_sequence": seq,
                  "lam_appliesto": 520000003})

    print("  variant rules (release by order type, booking pass, guardrails, material change, tiers, clock, transaction types)")
    for name, rt, ot, trig, req, setting, seq, role, thr, watched, comp in RULES:
        rid = L.upsert(name, "lam_variantrule", "lam_variantrules", "lam_variantruleid", "lam_name", name,
                       {"lam_name": name, "lam_ruletype": RT[rt], "lam_ordertype": ot, "lam_trigger": trig, "lam_requirement": req,
                        "lam_setting": setting, "lam_active": True, "lam_sequence": seq, "lam_approverrole": role, "lam_threshold": thr,
                        "lam_watchedinput": watched, "lam_comparator": comp})
        L.soft_patch(f"reset {name}", "lam_variantrules", rid, {"lam_setting": setting, "lam_active": True})

    print("  deal 70003 (Refurbished and Upgrades Only, Approved) with 23460 + 23461")
    ctx["opp"]["90001"] = ctx["opp"].get("90001") or L.find("opportunities", "opportunityid", "lam_oppid", "90001")
    deal = {"name": "Deal 70003 - Customer 1 Fab 1 Reliant tool and upgrades (refurbished and upgrades only)", "lam_oppid": "70003",
            "lam_opptype": M.ch(t, "lam_opptype", "Deal"), "lam_dealtype": M.ch(t, "lam_dealtype", "Refurbished and Upgrades Only"),
            "lam_dealstatus": M.ch(t, "lam_dealstatus", "Approved"), "estimatedvalue": 6420000, "lam_approveddealvalue": 6420000,
            "lam_costsnapshot": 3600000, "lam_costatapproval": 3600000, "lam_costdifference": 0, "lam_margin": 43.93,
            "lam_paymentterms": "30 Net", "lam_discountmax": 10,
            "lam_approvalroute": "Refurbished & Upgrades BD -> Financial ADM (margin below 45%)",
            "description": "(synthetic) Deal structured by Refurbished & Upgrades business development: Reliant refurbished Kiyo GX_4 (FID 23460) "
                           "and RF upgrade for installed tool 21345 (FID 23461)."}
    did = _opp(L, ctx, "70003", deal)
    L.soft_patch("reset 70003", "opportunities", did, {"lam_dealstatus": deal["lam_dealstatus"], "estimatedvalue": 6420000,
                                                       "lam_approveddealvalue": 6420000, "lam_costsnapshot": 3600000, "lam_costatapproval": 3600000,
                                                       "lam_costdifference": 0, "lam_margin": 43.93, "lam_paymentterms": "30 Net",
                                                       "lam_discountmax": 10, "lam_approvalroute": deal["lam_approvalroute"],
                                                       "lam_approvalsnapshot": None, "lam_gatestatus": None, "lam_bookedvalue": None})

    print("  23460 Reliant: split original / new application, node, fab; 23461 + 23460 under deal 70003")
    for oid in ("23460", "23461"):
        b = {}
        L.bind(b, t, "lam_deal", "opportunities", did)
        L.soft_patch(f"{oid} -> 70003", "opportunities", ctx["opp"].get(oid), {**b, "lam_orderreference": None, "lam_gatestatus": None})
    L.soft_patch("23460 reliant", "opportunities", ctx["opp"].get("23460"), {
        "lam_originalapplication": "Wafer clean", "lam_originalnode": "180 nm", "lam_originalfab": "Fab",
        "lam_application": "Conductor etch", "lam_node": "130 nm", "lam_newfab": "Fab 1", "lam_slottingapproval": None,
        "lam_dealtype": M.ch(t, "lam_dealtype", "Refurbished and Upgrades Only")})
    L.soft_patch("23461 reset", "opportunities", ctx["opp"].get("23461"), {"lam_slottingapproval": None,
                                                                            "lam_dealtype": M.ch(t, "lam_dealtype", "Refurbished and Upgrades Only")})
    b63 = {"lam_licensekeys": None, "lam_orderreference": None, "lam_gatestatus": None, f"{L.nav(t, 'lam_renewalopportunity')}@odata.bind": None}
    L.bind(b63, t, "lam_parentopportunity", "opportunities", ctx["opp"].get("90001"))
    L.soft_patch("23463 under 90001", "opportunities", ctx["opp"].get("23463"), b63)
    q127 = ctx["quote"].get("400127_v1") or L.find("quotes", "quoteid", "lam_quoteversionid", "400127_v1")
    if q127:
        L.soft_patch("400127_v1 primary", "quotes", q127, {"lam_isprimary": True, "lam_orderreference": None, "paymenttermscode": 1})
        for ln in L.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {q127}"):
            L.soft_patch("400127_v1 rounds", "quotedetails", ln["quotedetailid"], {
                "lam_pricerounds": "Round 1: $6,200,000; Round 2: $6,000,000", "lam_offeredprice": 6000000, "lam_finalprice": 6000000,
                "lam_targetprice": 5900000, "lam_targetpricesource": "(synthetic) last accepted Reliant refurbished Kiyo GX_4 price for Customer 1",
                "lam_refurbished": True})
    for v in ("400128_v1", "400129_v1"):
        qid = ctx["quote"].get(v) or L.find("quotes", "quoteid", "lam_quoteversionid", v)
        ctx["quote"][v] = qid
        if qid:
            L.soft_patch(f"reset {v}", "quotes", qid, {"lam_orderreference": None, "lam_licensekeys": None, "lam_ibhold": None,
                                                       **({"lam_isprimary": True, "lam_configstatus": M.ch("quote", "lam_configstatus", "Not Checked"),
                                                           "lam_configresult": None} if v == "400128_v1" else {})})

    print("  23462 evaluation (buy-out): ownership, acceptance certificate, historical BK-23462-01")
    L.soft_patch("23462 ownership", "opportunities", ctx["opp"].get("23462"), {
        "lam_toolownership": OWN_LAM, "lam_ownershipdate": None, "lam_evaloverdue": False, "lam_forecastrisk": None})
    if ctx["opp"].get("23462"):
        L.api.call("POST", "annotations", {"subject": "(s2) Acceptance certificate ACC-23462-01 (signed)", "filename": "ACC-23462-01.txt",
                                           "mimetype": "text/plain", "documentbody": base64.b64encode(
                                               b"(synthetic) Acceptance certificate ACC-23462-01\nTool: Kiyo GX evaluation (FID 23462)\n"
                                               b"Result: PASSED - all acceptance criteria met\nSigned: Customer 1 APAC Ltd. Fab 1 equipment manager\n").decode(),
                                           "notetext": "Signed acceptance certificate received from the customer (required for the buy-out booking pass).",
                                           f"{L.nav('annotation', 'objectid', 'opportunity')}@odata.bind": f"/opportunities({ctx['opp']['23462']})"},
                   solution=False)
    tb = "lam_booking"
    hist = {"lam_name": "BK-23462-01", "lam_ponumber": "4500099130", "lam_bookingunit": "23462-01", "lam_poamount": 0, "lam_bookedvalue": 0,
            "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Released"), "lam_bookeddate": "2027-01-12", "lam_sapsoid": "1020046130",
            "lam_approver": "PO Intake Agent (touchless)", "lam_touchless": True, "lam_pooppref": "FID 23462", "lam_language": "en",
            "lam_agentfindings": "[OK] (synthetic history) Zero-value evaluation PO for 23462 booked at zero.\n"
                                 "[OK] Release gates met: slotting and shipping approved; SAP evaluation order 1020046130 (ZEVL, no charge) released."}
    L.bind(hist, tb, "lam_opportunity", "opportunities", ctx["opp"].get("23462"))
    L.bind(hist, tb, "lam_account", "accounts", ctx["acct"].get(C1))
    L.upsert("BK-23462-01", tb, "lam_bookings", "lam_bookingid", "lam_ponumber", "4500099130", hist)

    print("  23464 evaluation: workbook window (end 2027-06-30, no extension yet), eval quote 400132_v1")
    L.soft_patch("23464 window", "opportunities", ctx["opp"].get("23464"), {
        "lam_acceptancewindowend": "2027-06-30", "lam_extensionend": None, "lam_extensionnote": None, "lam_evaloverdue": False, "lam_gatestatus": None,
        "lam_forecastrisk": None, "lam_toolownership": OWN_LAM, "lam_evaluationterms": EVAL_TERMS})
    _quote(L, ctx, "400132_v1", "400132", "23464", "Customer", [(1, "KIYO-GX", 1, 12500000, 9500000, "FID 23464 (evaluation tool)")],
           {"lam_evalterms": EVAL_TERMS, "lam_ownership": OWN_LAM, "lam_configuration": "Kiyo GX, L6, 6 PMs"})

    print("  23465 liner kit (no configuration) + quote 400131_v1; 23466 evaluation clone + quote 400133_v1")
    _opp(L, ctx, "23465", {"name": "FID 23465 - Customer 1 Fab 1 chamber liner kit for 21345 (upgrade, no configuration)", "lam_oppid": "23465",
                           "lam_opptype": M.ch(t, "lam_opptype", "Transaction"), "lam_transactiontype": M.ch(t, "lam_transactiontype", "Upgrade"),
                           "lam_opportunitytype": M.ch(t, "lam_opportunitytype", "Upgrade"), "lam_stage": M.ch(t, "lam_stage", "Commercial / Negotiate"),
                           "estimatedvalue": 60000, "msdyn_forecastcategory": M.FORECAST["Commit"], "closeprobability": 90,
                           "lam_withconfiguration": 520000001, "lam_upgradelocation": 520000000, "lam_bookedvalue": 0,
                           **({f"{L.nav(t, 'lam_installedasset')}@odata.bind": f"/msdyn_customerassets({ctx['asset']['21345']})"}
                              if ctx["asset"].get("21345") else {})})
    L.soft_patch("23465 reset", "opportunities", ctx["opp"].get("23465"), {"lam_bookedvalue": 0, "lam_orderreference": None})
    _quote(L, ctx, "400131_v1", "400131", "23465", "Accepted", [(1, "UPG-KGX-LINER", 1, 60000, 60000, "Tool 21345 (installed)")],
           {"lam_configuration": "No configuration (kit)"})
    ev = {"name": "FID 23466 - Customer 1 Fab 1 Kiyo GX evaluation (slot decision branch)", "lam_oppid": "23466",
          "lam_opptype": M.ch(t, "lam_opptype", "Transaction"), "lam_transactiontype": M.ch(t, "lam_transactiontype", "Evaluation"),
          "lam_opportunitytype": M.ch(t, "lam_opportunitytype", "Tools"), "lam_stage": M.ch(t, "lam_stage", "Qualification"),
          "estimatedvalue": 9500000, "msdyn_forecastcategory": M.FORECAST["Upside"], "closeprobability": 40,
          "lam_evaluationterms": EVAL_TERMS, "lam_acceptancewindowend": "2027-06-30", "lam_slottingapproval": 520000000,
          "lam_shippingapproval": 520000000, "lam_acceptanceresult": 520000000, "lam_toolownership": OWN_LAM, "lam_bookedvalue": 0}
    rid = _opp(L, ctx, "23466", ev)
    L.soft_patch("23466 reset", "opportunities", rid, {"msdyn_forecastcategory": M.FORECAST["Upside"], "lam_slottingapproval": 520000000,
                                                       "lam_shippingapproval": 520000000, "lam_acceptanceresult": 520000000, "lam_evaloutcome": None,
                                                       "lam_forecastrisk": None, "lam_gatestatus": None, "lam_publishedcategory": "Upside",
                                                       "lam_bookedvalue": 0, "closeprobability": 40})
    if rid:
        st = L.q(f"opportunities?$select=statecode&$filter=opportunityid eq {rid}")
        if st and st[0].get("statecode") != 0:
            L.soft_patch("reopen 23466", "opportunities", rid, {"statecode": 0, "statuscode": 1})
            L.soft_patch("23466 upside", "opportunities", rid, {"msdyn_forecastcategory": M.FORECAST["Upside"]})
    _quote(L, ctx, "400133_v1", "400133", "23466", "Customer", [(1, "KIYO-GX", 1, 12500000, 9500000, "FID 23466 (evaluation tool)")],
           {"lam_evalterms": EVAL_TERMS, "lam_ownership": OWN_LAM, "lam_configuration": "Kiyo GX, L6, 6 PMs"})

    _eval_tools(L, ctx)

    print("  net tool requirement on 90001")
    for name, app, node, fab, qtr, req, reused, src in TOOLREQ:
        b = {"lam_name": name, "lam_application": app, "lam_node": node, "lam_fab": fab, "lam_quarter": qtr, "lam_required": req,
             "lam_reused": reused, "lam_net": req - reused, "lam_source": src}
        L.bind(b, "lam_toolrequirement", "lam_opportunity", "opportunities", ctx["opp"].get("90001"))
        L.upsert(name, "lam_toolrequirement", "lam_toolrequirements", "lam_toolrequirementid", "lam_name", name, b)

    print("  legal review LR-23463-01 (Pending) for the modified software terms")
    lr = {"lam_name": "LR-23463-01", "lam_reviewer": "Legal - commercial contracts (synthetic reviewer)", "lam_decision": LEGAL["Pending"],
          "lam_approvedversion": None, "lam_reapproval": None, "lam_decidedon": None,
          "lam_terms": "(synthetic) Customer redline: 99.5% license-server availability service level (standard 99.0%) and governing law Taiwan. "
                       "Non-standard terms -> Legal review; any commercial change re-approved by the Software Product Manager."}
    L.bind(lr, "lam_legalreview", "lam_opportunity", "opportunities", ctx["opp"].get("23463"))
    L.bind(lr, "lam_legalreview", "lam_quote", "quotes", ctx["quote"].get("400129_v1"))
    L.upsert("LR-23463-01", "lam_legalreview", "lam_legalreviews", "lam_legalreviewid", "lam_name", "LR-23463-01",
             {k: v for k, v in lr.items() if v is not None})

    print("  POs 4500099131 (upgrade RF2) / 4500099132 (zero-value eval 23466) / 4500099133 (liner kit)")
    sys.path.insert(0, PDFDIR)
    from make_po_pdfs import cjk_font, render
    font = cjk_font()
    for p in POS:
        _po(L, ctx, p, font, render)
    print("  s2 seed done")
