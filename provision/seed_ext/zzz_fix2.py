"""Seed for fix-round package `zzz_fix2` (Scenario 2 PDF gaps). Runs after s2.py in reset step `gaps`; idempotent.

- Refurbished tool PO 4500099134 uses dedicated FID 23468, quote 400134_v1 and deal 70004 (USD 6.0M).
  Scenario 1 retains 23460 / 400127_v1 / 70003 / PO 4500098773. Reset removes only the Scenario 2 booking artefacts
  and takes 23468's booked value back out of the 90001 and deal 70004 roll-ups.
- Software quote 400129_v1 line: installed tools covered (21345 + Fab 1 EI server), 12-month term and 5% renewal uplift on the line.
- 23468 forecast publication history cleared, so the publish in Scene 2.1 is the only entry.
- 23461 / 23462 / 23463 forecast category re-saved with the published category cleared, so the integration publishes each to
  Kinaxis and Workday Adaptive (every variant's forecast is in sales forecasting).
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
REFURB_PO = "4500099134"
PO = {"channel": "Email", "format": "PDF", "language": "en", "poDate": "2027-02-01",
      "soldTo": {"name": "Customer 1 APAC Ltd.", "partnerId": "290", "address": "9F, Zhifu Rd., Zhongshan Dist., Taipei City 10466, Taiwan"},
      "buyer": "Lin Wu <lin.wu@customer1.example>", "shipTo": "300145", "vpaRef": "", "currency": "USD", "paymentTerms": "Net 30",
      "incoterms": "EXW", "creditApplied": 0, "original": None,
      "po": REFURB_PO, "quoteRef": "400134_v1", "oppRef": "FID 23468", "requisition": "REQ-7864",
      "lines": [{"line": 10, "material": "CFG-KGX-4", "description": "Reliant refurbished Kiyo GX_4 for Fab 1 (Conductor etch, 130 nm)",
                 "qty": 1, "unitPrice": 6000000, "amount": 6000000}], "total": 6000000,
      "notes": "Refurbished (Reliant) Kiyo GX_4 per Lam quote 400134_v1. Original use: Wafer clean, 180 nm, Fab."}
PUBLISH_FIDS = ("23461", "23462", "23463")
SW_QUOTE = {"lam_contractmonths": 12, "effectivefrom": "2027-01-01", "effectiveto": "2027-12-31", "paymenttermscode": 1,
            "lam_serviceconfig": "EI analytics software subscription: installed tool 21345 (Kiyo GX, Fab 1) via Fab 1 EI server; 12 months; renewal uplift 5%"}
SW_LINE = {"lam_coveredtool": "Installed tools: 21345 (Kiyo GX, Fab 1) via Fab 1 EI server", "lam_equipmentids": "21345",
           "lam_contractpriceterms": "Subscription term 12 months; renewal uplift 5% (renewal opportunity 24567 at USD 157,500)"}


def _del(L, es, pk, flt):
    for r in L.q(f"{es}?$select={pk}&$filter={flt}"):
        try:
            L.api.call("DELETE", f"{es}({r[pk]})", solution=False)
        except RuntimeError as e:
            print(f"  warn delete {es}: {str(e)[:120]}")


def seed_refurb(L, ctx):
    from seed_ext.s2 import _opp, _quote
    t = "opportunity"
    ctx["opp"]["90001"] = ctx["opp"].get("90001") or L.find("opportunities", "opportunityid", "lam_oppid", "90001")
    deal = {"name": "Deal 70004 - Customer 1 Fab 1 Scenario 2 Reliant tool", "lam_oppid": "70004",
            "lam_opptype": M.ch(t, "lam_opptype", "Deal"),
            "lam_dealtype": M.ch(t, "lam_dealtype", "Refurbished and Upgrades Only"),
            "lam_dealstatus": M.ch(t, "lam_dealstatus", "Approved"), "estimatedvalue": 6000000,
            "lam_approveddealvalue": 6000000, "lam_costsnapshot": 3360000, "lam_costatapproval": 3360000,
            "lam_costdifference": 0, "lam_margin": 44, "lam_paymentterms": "30 Net", "lam_discountmax": 10,
            "lam_approvalroute": "Refurbished & Upgrades BD -> Financial ADM (margin below 45%)",
            "description": "(synthetic) Dedicated Scenario 2 refurbished deal; no Scenario 1 booking capacity is shared."}
    did = _opp(L, ctx, "70004", deal)
    body = {"name": "FID 23468 - Customer 1 Fab 1 Scenario 2 Reliant refurbished Kiyo GX", "lam_oppid": "23468",
            "lam_opptype": M.ch(t, "lam_opptype", "Transaction"), "lam_transactiontype": M.ch(t, "lam_transactiontype", "Reliant"),
            "lam_opportunitytype": M.ch(t, "lam_opportunitytype", "Reliant"), "lam_stage": M.ch(t, "lam_stage", "Qualification"),
            "estimatedvalue": 6000000, "estimatedclosedate": "2027-08-16", "msdyn_forecastcategory": M.FORECAST["Upside"],
            "lam_publishedcategory": "Upside", "closeprobability": 40, "lam_bookedvalue": 0,
            "lam_refurbished": M.ch(t, "lam_refurbished", "Refurbished"),
            "lam_originalappnodefab": "Wafer clean, 180 nm, Fab", "lam_originalapplication": "Wafer clean",
            "lam_originalnode": "180 nm", "lam_originalfab": "Fab", "lam_application": "Conductor etch", "lam_node": "130 nm",
            "lam_newfab": "Fab 1", "lam_targetconfiguration": "Kiyo GX_4", "lam_productbu": "Clean",
            "lam_dealtype": deal["lam_dealtype"]}
    L.bind(body, t, "lam_deal", "opportunities", did)
    oid = _opp(L, ctx, "23468", body)
    qid = _quote(L, ctx, "400134_v1", "400134", "23468", "Accepted",
                 [(1, "CFG-KGX-4", 1, 6000000, 6000000, "FID 23468 (refurbished)")],
                 {"lam_configuration": "Kiyo GX_4", "paymenttermscode": 1})
    if not all((did, oid, qid)):
        raise RuntimeError("Could not create the dedicated Scenario 2 refurbished record chain")
    L.soft_patch("reset 70004", "opportunities", did, {**deal, "lam_approvalsnapshot": None,
                                                        "lam_gatestatus": None, "lam_bookedvalue": 0})
    L.soft_patch("reset 23468", "opportunities", oid, {"lam_orderreference": None, "lam_gatestatus": None,
                                                       "lam_forecastpublished": None, "lam_bookedvalue": 0})
    for ln in L.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid}"):
        L.soft_patch("400134_v1 rounds", "quotedetails", ln["quotedetailid"], {
            "lam_pricerounds": "Round 1: $6,200,000; Round 2: $6,000,000", "lam_offeredprice": 6000000,
            "lam_targetprice": 5900000, "lam_targetpricesource": "(synthetic) last accepted Reliant refurbished Kiyo GX_4 price for Customer 1",
            "lam_refurbished": True})


def cleanup(L, ctx):
    print("  cleanup: refurbished PO 4500099134 booking, its logs/tasks/actions; 23468 booked value out of the 90001 roll-up")
    for b in L.q(f"lam_bookings?$select=lam_bookingid&$filter=lam_ponumber eq '{REFURB_PO}'"):
        bid = b["lam_bookingid"]
        for es, pk, f in (("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value"),
                          ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                          ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
                          ("annotations", "annotationid", "_objectid_value")):
            _del(L, es, pk, f"{f} eq {bid}")
        _del(L, "lam_bookings", "lam_bookingid", f"lam_bookingid eq {bid}")
    for so in L.q(f"salesorders?$select=salesorderid,statecode&$filter=lam_customerpo eq '{REFURB_PO}'"):
        if so.get("statecode") not in (0, None):
            L.soft_patch("reopen so", "salesorders", so["salesorderid"], {"statecode": 0, "statuscode": 1})
        _del(L, "salesorders", "salesorderid", f"salesorderid eq {so['salesorderid']}")
    rid = ctx["opp"].get("23468") or L.find("opportunities", "opportunityid", "lam_oppid", "23468")
    if not rid:
        return
    cur = L.q(f"opportunities?$select=lam_bookedvalue,_lam_parentopportunity_value,_lam_deal_value&$filter=opportunityid eq {rid}")
    was = (cur[0].get("lam_bookedvalue") or 0) if cur else 0
    L.soft_patch("23468 unbooked", "opportunities", rid, {"lam_bookedvalue": 0, "lam_orderreference": None, "lam_forecastpublished": None,
                                                          "msdyn_forecastcategory": M.FORECAST["Upside"], "lam_publishedcategory": "Upside"})
    for key, label in (("_lam_parentopportunity_value", "90001"), ("_lam_deal_value", "deal 70004")):
        pid = cur[0].get(key) if cur else None
        if was and pid:
            p = L.q(f"opportunities?$select=lam_bookedvalue&$filter=opportunityid eq {pid}")
            if p and (p[0].get("lam_bookedvalue") or 0) >= was:
                L.soft_patch(f"{label} roll-up less 23468", "opportunities", pid, {"lam_bookedvalue": round(p[0]["lam_bookedvalue"] - was, 2)})


def load(L, ctx):
    cleanup(L, ctx)
    seed_refurb(L, ctx)
    print("  refurbished tool PO 4500099134 (FID 23468, quote 400134_v1) -> PO inbox (Received)")
    tb = "lam_booking"
    body = {"lam_name": f"PO {REFURB_PO}", "lam_ponumber": REFURB_PO, "lam_bookingstatus": M.ch(tb, "lam_bookingstatus", "Received"),
            "lam_intakechannel": M.ch(tb, "lam_intakechannel", PO["channel"]), "lam_language": PO["language"],
            "lam_poamount": PO["total"], "lam_poquoteref": PO["quoteRef"], "lam_pooppref": PO["oppRef"], "lam_poshipto": PO["shipTo"],
            "lam_poextract": json.dumps(PO, indent=1, ensure_ascii=False)}
    bid = L.upsert(f"PO {REFURB_PO}", tb, "lam_bookings", "lam_bookingid", "lam_ponumber", REFURB_PO, body)
    if bid:
        sys.path.insert(0, PDFDIR)
        from make_po_pdfs import cjk_font, render
        buf = io.BytesIO()
        render(PO, cjk_font(), buf)
        L.api.call("POST", "annotations", {"subject": f"Customer PO {REFURB_PO}", "filename": f"PO-{REFURB_PO}.pdf", "mimetype": "application/pdf",
                                           "documentbody": base64.b64encode(buf.getvalue()).decode(),
                                           "notetext": f"Received via {PO['channel']} ({PO['format']}) from {PO['buyer']}",
                                           f"{L.nav('annotation', 'objectid', 'lam_booking')}@odata.bind": f"/lam_bookings({bid})"}, solution=False)

    print("  software quote 400129_v1 line: installed tools, 12-month term, 5% renewal uplift")
    qid = ctx["quote"].get("400129_v1") or L.find("quotes", "quoteid", "lam_quoteversionid", "400129_v1")
    if qid:
        L.soft_patch("400129_v1 term", "quotes", qid, SW_QUOTE)
        for ln in L.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid}"):
            L.soft_patch("400129_v1 line", "quotedetails", ln["quotedetailid"], SW_LINE)

    # The integration publishes to Kinaxis/Workday whenever the category differs from lam_publishedcategory.
    print("  forecast publish for 23461 / 23462 / 23463 (category re-saved, published category cleared)")
    for fid in PUBLISH_FIDS:
        oid = ctx["opp"].get(fid) or L.find("opportunities", "opportunityid", "lam_oppid", fid)
        cur = L.q(f"opportunities?$select=msdyn_forecastcategory&$filter=opportunityid eq {oid}") if oid else []
        if cur and cur[0].get("msdyn_forecastcategory") is not None:
            L.soft_patch(f"{fid} forecast publish", "opportunities", oid,
                         {"lam_publishedcategory": None, "msdyn_forecastcategory": cur[0]["msdyn_forecastcategory"]})
    print("  zzz_fix2 seed done")
