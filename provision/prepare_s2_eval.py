"""Prepare only the isolated Scenario 2 buy-out; dry-run unless --apply is supplied.

Use --reset --apply for an approved replay. Never resets Scene 1 or runs intake.
"""
import argparse
import base64
import io
import os
import sys

from load_seed import Api, Loader, prime, finalize_opportunities


class StrictLoader(Loader):
    def _failed(self, label, error):
        raise RuntimeError(f"{label}: {error}") from error

    def soft_patch(self, label, entityset, rid, body):
        if not rid:
            raise RuntimeError(f"{label}: required record is missing")
        self.api.call("PATCH", f"{entityset}({rid})", body, solution=False)


def _delete(L, entityset, pk, predicate):
    for row in L.q(f"{entityset}?$select={pk}&$filter={predicate}"):
        L.api.call("DELETE", f"{entityset}({row[pk]})", solution=False)


def seed_chain(api, ctx, reset=False):
    from seed_ext.s2 import BUYOUT_PO, OWN_LAM, _eval_tools, _opp, _po, _quote, M
    L = StrictLoader(api)
    if not all((ctx["acct"].get("100245"), ctx["fab"].get("FAB-1"), ctx["prod"].get("KIYO-GX"),
                ctx.get("pricelist"), ctx.get("uom"), ctx["opp"].get("90001"), ctx["asset"].get("21345"))):
        raise RuntimeError("Buy-out preparation requires Customer 1, Fab 1, Kiyo GX, price list, unit, 90001 and tool 21345")
    oid = L.find("opportunities", "opportunityid", "lam_oppid", "23469")
    aid = L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "EV-23469")
    qid = L.find("quotes", "quoteid", "lam_quoteversionid", "400135_v1")
    bookings = L.q("lam_bookings?$select=lam_bookingid,lam_ponumber,lam_bookingstatus,_lam_opportunity_value"
                   "&$filter=lam_ponumber eq '4500099135' or lam_ponumber eq '4500099136'")
    if any((oid, aid, qid, bookings)) and not reset:
        raise RuntimeError("Dedicated buy-out records already exist; inspect them or explicitly approve --reset")
    if any(b.get("_lam_opportunity_value") not in (None, oid) for b in bookings):
        raise RuntimeError("A dedicated PO belongs to another opportunity; refusing to reset it")
    if oid:
        unexpected = L.q(f"lam_bookings?$select=lam_ponumber&$filter=_lam_opportunity_value eq {oid} "
                         "and lam_ponumber ne '4500099135' and lam_ponumber ne '4500099136'")
        if unexpected:
            raise RuntimeError("23469 has an unexpected PO; inspect before resetting")
    predicates = ["contains(lam_request,'4500099136')", "contains(lam_request,'23469')"]
    predicates += [f"_lam_booking_value eq {b['lam_bookingid']}" for b in bookings]
    if oid:
        predicates.append(f"_lam_opportunity_value eq {oid}")
    active = L.q("lam_integrationlogs?$select=lam_integrationlogid&$filter=(" + " or ".join(predicates) +
                 ") and (lam_logstatus eq 520000000 or lam_logstatus eq 520000001 or lam_logstatus eq 520000003)")
    if active:
        raise RuntimeError("Buy-out has active integration work; wait before refreshing")
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "data", "po"))
    from make_po_pdfs import cjk_font, render
    font = cjk_font()
    pdf = io.BytesIO()
    render(BUYOUT_PO, font, pdf)  # Fail before deleting anything if the PDF cannot be rendered.
    # Do not let opportunity webhooks convert a passed evaluation while its PO is being rebuilt.
    if oid:
        L.soft_patch("pause buy-out outcome during refresh", "opportunities", oid,
                     {"lam_acceptanceresult": 520000000, "lam_evaloutcome": None})
    for b in bookings:
        bid = b["lam_bookingid"]
        for es, pk, field in (("annotations", "annotationid", "_objectid_value"), ("tasks", "activityid", "_regardingobjectid_value"),
                              ("emails", "activityid", "_regardingobjectid_value"), ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
                              ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value")):
            _delete(L, es, pk, f"{field} eq {bid}")
        api.call("DELETE", f"lam_bookings({bid})", solution=False)
    if oid:
        for so in L.q(f"salesorders?$select=salesorderid,statecode&$filter=_opportunityid_value eq {oid}"):
            if so.get("statecode") != 0:
                L.soft_patch("reopen buy-out order", "salesorders", so["salesorderid"], {"statecode": 0, "statuscode": 1})
            api.call("DELETE", f"salesorders({so['salesorderid']})", solution=False)
        for es, pk, field in (("annotations", "annotationid", "_objectid_value"), ("tasks", "activityid", "_regardingobjectid_value"),
                              ("lam_integrationlogs", "lam_integrationlogid", "_lam_opportunity_value")):
            _delete(L, es, pk, f"{field} eq {oid}")
    if aid:
        for ent in L.q(f"entitlements?$select=entitlementid,statecode&$filter=_lam_asset_value eq {aid}"):
            if ent.get("statecode") != 0:
                L.soft_patch("deactivate buy-out warranty", "entitlements", ent["entitlementid"], {"statecode": 0, "statuscode": 0})
            api.call("DELETE", f"entitlements({ent['entitlementid']})", solution=False)
    terms = "(synthetic) 90-day no-charge evaluation; accepted buy-out price USD 9.9M; signed certificate ACC-23469-01"
    body = {"name": "FID 23469 - Customer 1 Fab 1 Kiyo GX evaluation buy-out (Scenario 2)", "lam_oppid": "23469",
            "lam_opptype": M.ch("opportunity", "lam_opptype", "Transaction"),
            "lam_transactiontype": M.ch("opportunity", "lam_transactiontype", "Evaluation"),
            "lam_opportunitytype": M.ch("opportunity", "lam_opportunitytype", "Tools"),
            "lam_stage": M.ch("opportunity", "lam_stage", "Commercial / Negotiate"), "estimatedvalue": 9900000,
            "estimatedclosedate": "2027-07-31", "closeprobability": 90, "msdyn_forecastcategory": M.FORECAST["Commit"],
            "lam_publishedcategory": "Commit", "lam_evaluationterms": terms, "lam_acceptancewindowend": "2027-06-30",
            "lam_extensionend": "2027-07-31", "lam_slottingapproval": 520000001, "lam_shippingapproval": 520000001,
            "lam_acceptanceresult": M.ch("opportunity", "lam_acceptanceresult", "Pending"), "lam_buyoutpo": BUYOUT_PO["po"],
            "lam_toolownership": OWN_LAM, "lam_bookedvalue": 0, "lam_bookedvolume": 0,
            "lam_application": "Conductor etch", "lam_node": "130 nm", "lam_newfab": "Fab 1"}
    oid = _opp(L, ctx, "23469", body)
    L.soft_patch("reset buy-out", "opportunities", oid, {
        "statecode": 0, "statuscode": 1, "lam_ownershipdate": None, "lam_orderreference": None, "lam_gatestatus": None,
        "lam_forecastrisk": None, "lam_evaloverdue": False, "lam_returnref": None, "lam_forecastpublished": None})
    qid = _quote(L, ctx, "400135_v1", "400135", "23469", "Accepted", [(1, "KIYO-GX", 1, 12500000, 9900000, "EV-23469")],
           {"lam_evalterms": terms, "lam_ownership": OWN_LAM, "lam_configuration": "Kiyo GX, L6, 6 PMs",
            "lam_orderreference": None})
    L.soft_patch("clear buy-out quote order", "quotes", qid, {"lam_orderreference": None})
    _eval_tools(L, ctx, (("23469", "2027-01-20"),))
    aid = ctx["asset"]["EV-23469"]
    L.soft_patch("Lam-owned buy-out asset", "msdyn_customerassets", aid,
                 {f"{L.nav('msdyn_customerasset', 'msdyn_account', 'account')}@odata.bind": None})
    certificate = ("(synthetic) Acceptance certificate ACC-23469-01\nTool EV-23469, FID 23469\n"
                   "PASSED - all acceptance criteria met\nSigned: Customer 1 Fab 1 equipment manager\n")
    note = {"subject": "(s2) Acceptance certificate ACC-23469-01 (signed)", "filename": "ACC-23469-01.txt",
            "mimetype": "text/plain", "documentbody": base64.b64encode(certificate.encode()).decode()}
    L.bind(note, "annotation", "objectid", "opportunities", oid, "opportunity")
    api.call("POST", "annotations", note, solution=False)
    hist = {"lam_name": "BK-23469-01", "lam_bookingunit": "23469-01", "lam_ponumber": "4500099135", "lam_poamount": 0,
            "lam_bookedvalue": 0, "lam_bookingstatus": 520000004, "lam_bookeddate": "2027-01-12", "lam_sapsoid": "1020046135",
            "lam_pooppref": "FID 23469", "lam_touchless": True, "lam_language": "en",
            "lam_agentfindings": "[OK] Synthetic history: zero-value evaluation PO booked at zero; slotting and shipping approved; ZEVL released."}
    L.bind(hist, "lam_booking", "lam_opportunity", "opportunities", oid)
    L.bind(hist, "lam_booking", "lam_account", "accounts", ctx["acct"]["100245"])
    L.upsert("BK-23469-01", "lam_booking", "lam_bookings", "lam_bookingid", "lam_ponumber", "4500099135", hist)
    bid = _po(L, ctx, BUYOUT_PO, font, lambda p, f, out: out.write(pdf.getvalue()))
    L.soft_patch("link buy-out inbox", "lam_bookings", bid,
                 {f"{L.nav('lam_booking', 'lam_opportunity', 'opportunity')}@odata.bind": f"/opportunities({oid})"})
    L.soft_patch("restore accepted buy-out after inbox and certificate exist", "opportunities", oid,
                 {"lam_acceptanceresult": M.ch("opportunity", "lam_acceptanceresult", "Passed"),
                  "lam_evaloutcome": M.ch("opportunity", "lam_evaloutcome", "Buy-out")})
    parent = ctx["opp"]["90001"]
    children = L.q(f"opportunities?$select=lam_bookedvalue,lam_opptype&$filter=_lam_parentopportunity_value eq {parent}")
    L.soft_patch("90001 booked roll-up", "opportunities", parent,
                 {"lam_bookedvalue": sum(c.get("lam_bookedvalue") or 0 for c in children if c["lam_opptype"] in (520000002, 520000004))})
    ready = L.q(f"lam_bookings?$select=lam_bookingstatus,_lam_opportunity_value&$filter=lam_bookingid eq {bid}")
    if len(ready) != 1 or ready[0]["lam_bookingstatus"] != 520000000 or ready[0].get("_lam_opportunity_value") != oid:
        raise RuntimeError("Buy-out preparation readback failed")
    finalize_opportunities(L)
    print("23469 / EV-23469 ready; PO 4500099136 Received, certificate ACC-23469-01 attached. No intake submitted.")


def prepare(api, apply=False, reset=False):
    if not apply:
        print("Dry run: provision 23469 / EV-23469 / 400135_v1 / historical PO4500099135 / buy-out PO4500099136.")
        print("Scenario 1 is unchanged. Add --apply after approval; --reset is required to replay existing records.")
        return
    L = StrictLoader(api)
    ctx = {k: {} for k in ("acctcur", "acct", "fab", "contact", "prod", "agr", "asset", "opp", "quote", "qline",
                          "case", "order", "ent", "res", "wo")}
    prime(L, ctx)
    seed_chain(api, ctx, reset=reset)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    prepare(Api(args.org.rstrip("/"), False), args.apply, args.reset)
