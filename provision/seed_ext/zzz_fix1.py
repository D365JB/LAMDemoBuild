"""Seed for fix-round package `zzz_fix1` (Scenario 1 PDF gaps). Runs in reset step `gaps` after s1a.py; idempotent.

- Tool sales order 1020045678: quote version 400123_v3, buyer Jane Smith (C-5001) and the sale details carried from the quote line
  (the customer PO stays empty: the PO Intake agent writes it when PO 4500098765 is booked in Scene 1.5).
- FID 23456 target configuration "Kiyo GX, L6, 6 PMs" (repeat of FID 19876), so Tool A shows its configuration next to Tool B's Kiyo GX_4.
- Icertis ContractAssembly call for services quote 400124_v2 (contract 456743 standard template, no deviations) on the integration log,
  linked to the quote and transaction CID 12345 (not to the agreement, whose log Scenario 3.7 resets and rebuilds).
- 90001-S clean start: Margin target % cleared again (Scene 1.1 step 5.1 fills it live to open the PTOR gate).
"""
import json
import sys

M = sys.modules.get("__main__")
if not hasattr(M, "ch"):
    import load_seed as M  # noqa: E402,F401

SO = "1020045678"
SO_NOTE = ("Sale details carried from quote 400123_v3 line 1 (deal 70001, proposal PR-7001 round 2): Kiyo GX, L6, 6 PMs (repeat of FID 19876); "
           "list $12,500,000, final $10,000,000 (round 2, Business development override, competitive response), credits on the line "
           "netted at booking (BK-23456-01 books $9,850,000 on PO 4500098765); NSR-3101 line 2 $150,000 approved by the product group; "
           "slot CTL-610045 committed ship 2027-09-24 (requested 2027-09-30); ship-to 300145 Fab 1; buyer Jane Smith; payment 30 Net; "
           "warranty entitlement ENT-54645-WAR on equipment 54645.")
CONFIG_23456 = "Kiyo GX, L6, 6 PMs (repeat of FID 19876)"
LOG_NAME = "Icertis ContractAssembly 400124_v2"
REQ = {"quote": "400124_v2", "opportunity": "CID 12345", "contract": "456743", "template": "Spares Forecast Contract - standard",
       "account": "Customer 1 APAC Ltd. (100245)", "equipment": ["21345", "23435", "64567"],
       "priceLines": [{"partNumber": "716-23455-021", "contractPrice": 2000, "qtyPerYear": 1000, "consignment": True},
                      {"partNumber": "831-87374-086", "contractPrice": 96000, "qtyPerYear": 10, "consignment": False}],
       "serviceLevel": "Parts availability 98% within 3 days", "term": "2027-02-01 to 2029-01-31", "value": 10000000}
RESP = {"status": "Assembled", "contractId": "456743", "template": "Spares Forecast Contract - standard v4",
        "termsCheck": {"result": "Standard", "deviations": []}, "clauses": 18, "signature": "Ready for customer e-signature after PO"}


def load(L, ctx):
    print("zzz_fix1: SO 1020045678 sale details, 23456 configuration, Icertis ContractAssembly for 400124_v2")
    so = L.find("salesorders", "salesorderid", "lam_sapsoid", SO)
    buyer = (ctx.get("contact") or {}).get("C-5001") or L.find("contacts", "contactid", "lam_contactid", "C-5001")
    if so:
        body = {"lam_quoteversion": "400123_v3", "description": SO_NOTE}
        if buyer:
            body["lam_buyer@odata.bind"] = f"/contacts({buyer})"
        L.soft_patch(f"SO {SO} sale details", "salesorders", so, body)
    twin = L.find("opportunities", "opportunityid", "lam_oppid", "90001-S")
    L.soft_patch("90001-S margin target cleared", "opportunities", twin, {"lam_margintarget": None})
    opp = ctx["opp"].get("23456") or L.find("opportunities", "opportunityid", "lam_oppid", "23456")
    if opp:
        L.soft_patch("23456 configuration", "opportunities", opp, {"lam_targetconfiguration": CONFIG_23456})
    qid = ctx["quote"].get("400124_v2") or L.find("quotes", "quoteid", "lam_quoteversionid", "400124_v2")
    cid = ctx["opp"].get("12345") or L.find("opportunities", "opportunityid", "lam_oppid", "12345")
    body = {"lam_name": LOG_NAME, "lam_system": 520000004, "lam_operation": "ContractAssembly", "lam_direction": 520000000,
            "lam_logstatus": 520000004, "lam_httpstatus": 200, "lam_durationms": 1840,
            "lam_endpoint": "https://lam-integration.example/api/mock/icertis/contractassembly",
            "lam_request": json.dumps(REQ, indent=1), "lam_response": json.dumps(RESP, indent=1),
            "lam_businessstate": "Contract 456743 assembled in Icertis from the standard spares template for quote 400124_v2: "
                                 "2 contract-priced parts, 3 covered tools, terms check standard (no deviations, no legal review)."}
    if qid:
        body["lam_quote@odata.bind"] = f"/quotes({qid})"
    if cid:
        body["lam_opportunity@odata.bind"] = f"/opportunities({cid})"
    L.upsert("Icertis 400124_v2", "lam_integrationlog", "lam_integrationlogs", "lam_integrationlogid", "lam_name", LOG_NAME, body)
