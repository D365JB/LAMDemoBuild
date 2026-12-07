"""Add the isolated Scene 2.1a chain without resetting Scenario 1 or other demo records.

Dry run: python provision\\prepare_s2_refurb.py --org https://forge-lam.crm.dynamics.com
Apply after approval: add --apply. Existing completed bookings are never rewritten.
"""
import argparse
import base64
import io
import json
import os
import sys

from load_seed import Api, Loader, prime
from seed_ext.zzz_fix2 import PO, seed_refurb


def render_po():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "data", "po"))
    from make_po_pdfs import cjk_font, render
    buf = io.BytesIO()
    render(PO, cjk_font(), buf)
    return {"documentbody": base64.b64encode(buf.getvalue()).decode(), "mimetype": "application/pdf",
            "filename": f"PO-{PO['po']}.pdf", "subject": f"Customer PO {PO['po']}",
            "notetext": f"Scenario 2 isolated quote {PO['quoteRef']} / {PO['oppRef']}"}


def prepare(api, apply=False):
    L = Loader(api)
    records = {key: L.find(es, pk, field, key) for key, es, pk, field in (
        ("23468", "opportunities", "opportunityid", "lam_oppid"),
        ("70004", "opportunities", "opportunityid", "lam_oppid"),
        ("400134_v1", "quotes", "quoteid", "lam_quoteversionid"))}
    bid = L.find("lam_bookings", "lam_bookingid", "lam_ponumber", PO["po"])
    if not bid:
        raise RuntimeError("PO 4500099134 is missing; run the approved seed pack first")
    b = L.q(f"lam_bookings?$select=lam_bookingstatus,lam_poquoteref,lam_pooppref,_lam_quote_value,lam_bookedvalue"
            f"&$filter=lam_bookingid eq {bid}")[0]
    notes = L.q(f"annotations?$select=annotationid,notetext&$filter=_objectid_value eq {bid} and filename eq 'PO-{PO['po']}.pdf'")
    isolated = all(records.values()) and b["lam_poquoteref"] == PO["quoteRef"] and b["lam_pooppref"] == PO["oppRef"]
    document_ready = bool(notes) and all(n.get("notetext") == f"Scenario 2 isolated quote {PO['quoteRef']} / {PO['oppRef']}" for n in notes)
    if isolated and document_ready:
        print("Scene 2.1a already uses the isolated chain; no records changed.")
        return
    if any(records.values()) and not isolated:
        raise RuntimeError("Partial or conflicting Scenario 2 setup exists; inspect it before making changes")
    if b["lam_bookingstatus"] not in (520000000, 520000002) or b.get("_lam_quote_value") or b.get("lam_bookedvalue"):
        raise RuntimeError("PO 4500099134 has booking progress; refusing to rewrite it")
    print("Create 23468 / 400134_v1 / 70004; redirect only unbooked PO 4500099134 and its PDF. Scenario 1 is unchanged.")
    if not apply:
        print("Dry run only. Add --apply after shared-instance approval.")
        return
    content = render_po()
    if not isolated:
        ctx = {k: {} for k in ("acctcur", "acct", "fab", "contact", "prod", "agr", "asset", "opp", "quote", "qline",
                              "case", "order", "ent", "res", "wo")}
        prime(L, ctx)
        if not all((ctx["acct"].get("100245"), ctx["fab"].get("FAB-1"), ctx["prod"].get("CFG-KGX-4"),
                    ctx["pricelist"], ctx.get("uom"), ctx["opp"].get("90001"))):
            raise RuntimeError("Required account, fab, product, price list, unit or strategic opportunity is missing")
        seed_refurb(L, ctx)
        if L.fail:
            raise RuntimeError(f"Scenario 2 seed failed: {L.fail}")
    api.call("PATCH", f"lam_bookings({bid})", {
        "lam_poquoteref": PO["quoteRef"], "lam_pooppref": PO["oppRef"], "lam_poextract": json.dumps(PO, indent=1),
        "lam_bookingstatus": 520000000, "lam_holdreason": None, "lam_agentfindings": None}, solution=False)
    if notes:
        for note in notes:
            api.call("PATCH", f"annotations({note['annotationid']})", content, solution=False)
    else:
        L.bind(content, "annotation", "objectid", "lam_bookings", bid, "lam_booking")
        api.call("POST", "annotations", content, solution=False)
    print("Scene 2.1a ready. No intake or approval decision was submitted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    prepare(Api(args.org.rstrip("/"), False), args.apply)
