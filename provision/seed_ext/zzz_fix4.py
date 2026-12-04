"""Seed for fix-round package `zzz_fix4` (Scenario 4 PDF gaps). Runs after s4.py in reset step `gaps`; idempotent.

- Spares Rules: VALIDATION_SOURCES (validation rules stay in SAP / MDM / SAP service management / Icertis / Teamcenter / Servigistics;
  this table holds orchestration settings only), CASE_NUMBERING, ALLOCATION_RULE, BACKORDER_RULE, EXPEDITE_OPTIONS, FASTER_TRANSPORT,
  CHANGE_FEE_WAIVER.
- Workbook values: Customer 1 APAC Ltd. full address and account owner/team (Mr. John Doe, as an account note: no such D365 user),
  buyer number 201 on Jane Smith C-5001 (contact employee id), case 1234 entitlement, part compatible configurations.
- Workbook spares email: received 2026-07-05 from xyx@onsemi.com (sender "xyz"), subject "Customer 1 Purchase Order", request type
  Order, PDF purchase order attached, completed and linked to case 1234 (not an EM-xx intake email, so no agent picks it up).
Reset: removes the integration logs written by the fix4 actions (the cases/emails they touch are reset by the base and s4 seeds).
"""
import base64
import datetime as _dt
import importlib.util
import os
import sys

M = sys.modules.get("__main__")
if not hasattr(M, "ch"):
    import load_seed as M  # noqa: E402,F401

HERE = os.path.dirname(os.path.abspath(__file__))
WB_SUBJECT = "Customer 1 Purchase Order"
WB_MARK = "Workbook spares email (S4)"
OWNER_NOTE = "Account owner and team (workbook)"
MY_OPS = ("StockPositions", "ChangeShippingCondition", "ReallocateStock", "BackorderProcessing", "GetEntitlement", "GetContractTerms",
          "GetPartData", "Fix4Action")

RULES = [  # name, area, value, description
    ("VALIDATION_SOURCES", "Validation",
     "Rules stay in the source systems: credit, trade and price in SAP S/4HANA; customer, sold-to and ship-to in Informatica MDM; "
     "entitlement in SAP service management + Icertis; part data, supersession and alternates in Teamcenter; stock positions in Servigistics",
     "Validation rules are not copied into Dynamics 365. The agent calls each source system and records the answer on the case; "
     "this table holds orchestration settings only (thresholds, routing, notifications, close criteria)."),
    ("CASE_NUMBERING", "Case model", "SP-40xx service desk (4.6-4.9); SP-41xx email intake (Scene 4); SP-42xx MyLam portal (4.10)",
     "Case number ranges by intake channel, so a case number is never reused for a different transaction."),
    ("ALLOCATION_RULE", "Supply",
     "Rank open demand by urgency (Machine Down > Expedite > Standard), then entitlement tier (Premium > Basic), then requested date, then order age",
     "Used when stock or new supply is short of open demand (allocation, back-order processing, allocation change)."),
    ("BACKORDER_RULE", "Supply",
     "SAP back-order processing re-confirms open lines when stock or supply arrives, in ALLOCATION_RULE order; changed commit dates update line + case",
     "Keeps commit dates current without manual re-planning; each change is written to the case history."),
    ("EXPEDITE_OPTIONS", "Supply",
     "Lateral transfer; alternate part; faster transport; allocation change; supplier expedite - earliest feasible date within the cost threshold",
     "Options the Exception Resolution agent evaluates when a line cannot meet the service-level date."),
    ("FASTER_TRANSPORT", "Supply", "Premium air: 1 day saved; 650 USD per shipment", "Simulated carrier option for expedite (synthetic)."),
    ("CHANGE_FEE_WAIVER", "Change", "Machine-down entitlement: change and expedite fees waived; change auto-approved",
     "Workbook order change 8013896 line 10 (Delivery): fees Waived, Auto Approved, status Complete. Other changes with a fee follow CHANGE_FEES."),
    ("EXPECTED_INTENT", "Measures",
     "Order=01,02,03,04,08,11,12,13,14,15,16,17,18,19,20,23,27,28,29,30,32,Workbook; Technical Question=05; Duplicate=06; "
     "Machine Down=07,22; Change=10,26,31; Expedite=09,21; Cancellation=24,25,33",
     "Test key: expected transaction type per demo email, compared with the agent's classification for the accuracy measure "
     "(case intent, or Duplicate when the email is linked to a case opened from an earlier email)."),
]
CONFIGS = {  # part: compatible configurations (installed-base fit)
    "831-87374-086": "Kiyo GX / Kiyo45 conductor etch chambers, 300 mm (config KGX-4 and later)",
    "853-55120-001": "Kiyo GX and Vantex DX platforms (all configs)",
    "716-23455-021": "Kiyo GX chamber kit rev C+; alternate 716-23455-121",
    "716-23455-121": "Kiyo GX chamber kit rev C+ (alternate source of 716-23455-021)",
    "716-23989-009": "Akara BX / Kiyo GX HER chambers, 300 mm",
}


def _s4_pdf():
    m = sys.modules.get("seed_ext_s4")
    if m is None:
        spec = importlib.util.spec_from_file_location("seed_ext_s4_fix4", os.path.join(HERE, "s4.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return m._pdf


def reset(L, ctx):
    ops = " or ".join(f"lam_operation eq '{o}'" for o in MY_OPS)
    n = 0
    for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter={ops}"):
        try:
            L.api.call("DELETE", f"lam_integrationlogs({g['lam_integrationlogid']})", solution=False)
            n += 1
        except RuntimeError as e:
            print(f"  warn delete log: {str(e)[:120]}")
    print(f"  removed {n} fix4 log(s)")


def _em33(L, ctx):
    """EM-33: a cancellable, not-yet-shipped line (EM-23 / SP-4012, SAP order 8123982) -> cancellation applied, then closed by type."""
    for e in L.q("emails?$select=activityid&$filter=startswith(lam_expectedclassification,'EM-33')"):
        try:
            L.api.call("DELETE", f"emails({e['activityid']})", solution=False)
        except RuntimeError as ex:
            print(f"  warn delete EM-33: {str(ex)[:120]}")
    lin = ctx["contact"].get("C-5004") or L.find("contacts", "contactid", "lam_contactid", "C-5004")
    if not lin:
        print("  C-5004 not found - EM-33 skipped")
        return
    lines = ["Hello,", "", "Please cancel line 10 of order 8123982 (O-rings 716-99232-001 x 5). We sourced them locally.", "", "Lin Wu"]
    body = {"subject": "Cancel order 8123982 line 10", "description": "".join(f"<p>{x}</p>" if x else "<p>&nbsp;</p>" for x in lines),
            "directioncode": False, "lam_expectedclassification": "EM-33: Cancellable line not yet shipped -> cancellation applied in SAP",
            "email_activity_parties": [{"participationtypemask": 1, "partyid_contact@odata.bind": f"/contacts({lin})"}]}
    try:
        L.api.call("POST", "emails", body, solution=False)
        L.ok += 1
        print("  EM-33 cancellation email seeded (run it on the desk after EM-23)")
    except RuntimeError as e:
        L._failed("EM-33", e)


def load(L, ctx):
    print("zzz_fix4: Scenario 4 fix-round data")
    reset(L, ctx)
    api = L.api
    for name, area, value, desc in RULES:
        L.upsert(f"rule {name}", "lam_sparesconfig", "lam_sparesconfigs", "lam_sparesconfigid", "lam_name", name,
                 {"lam_name": name, "lam_area": area, "lam_value": value, "lam_description": desc})
    c1 = ctx["acct"].get("100245") or L.find("accounts", "accountid", "lam_mdmid", "100245")
    if c1:
        L.soft_patch("100245 address", "accounts", c1, {"address1_line1": "9F, Zhifu Rd.", "address1_line2": "Zhongshan Dist.",
                                                         "address1_city": "Taipei City", "address1_postalcode": "10466",
                                                         "address1_country": "Taiwan"})
        notes = L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {c1} and subject eq '{OWNER_NOTE}'")
        body = {"subject": OWNER_NOTE, "notetext": "Account owner: Mr. John Doe (Lam account manager, APAC). Account team: John Doe (owner), "
                                                   "spares CSR desk, contract specialist. Workbook value; the D365 record owner is the demo user."}
        if notes:
            L.soft_patch("owner note", "annotations", notes[0]["annotationid"], body)
        else:
            try:
                api.call("POST", "annotations", {**body, "objectid_account@odata.bind": f"/accounts({c1})"}, solution=False)
                L.ok += 1
            except RuntimeError as e:
                L._failed("owner note", e)
    jane = ctx["contact"].get("C-5001") or L.find("contacts", "contactid", "lam_contactid", "C-5001")
    if jane:
        L.soft_patch("C-5001 buyer no. 201", "contacts", jane, {"employeeid": "201"})
    for pn, cfg in CONFIGS.items():
        pid = ctx["prod"].get(pn) or L.find("products", "productid", "productnumber", pn)
        if pid:
            L.soft_patch(f"part {pn} configs", "products", pid, {"lam_compatibleconfigs": cfg})
    _em33(L, ctx)
    case = ctx["case"].get("1234") or L.find("incidents", "incidentid", "lam_caseid", "1234")
    if not case:
        print("  case 1234 not found - workbook email skipped")
        return
    L.soft_patch("case 1234 entitlement", "incidents", case, {
        "lam_entitlementapplied": "Transactional spares contract (Spares forecast) covering 831-87374-086: Delivery Service Level: 98% within 3 days"})
    c1235 = ctx["case"].get("1235") or L.find("incidents", "incidentid", "lam_caseid", "1235")
    if c1235:
        L.soft_patch("case 1235 entitlement", "incidents", c1235, {
            "lam_entitlementapplied": "Machine-down entitlement (Premium tier, contract 456743 / Delivery Service Level 98% within 3 days): "
                                      "next-day priority, change and expedite fees waived (CHANGE_FEE_WAIVER), change auto-approved"})
    for e in L.q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {case} and subject eq '{WB_SUBJECT}'"):
        try:
            api.call("DELETE", f"emails({e['activityid']})", solution=False)
        except RuntimeError as ex:
            print(f"  warn delete workbook email: {str(ex)[:120]}")
    lines = ["From: xyz &lt;xyx@onsemi.com&gt;", "Sent: 5 July 2026", f"Subject: {WB_SUBJECT}", "",
             "Hello Lam spares team,", "", "Please find attached our purchase order 45635456 for 1 x 831-87374-086 (electrostatic chuck assembly), "
             "ship to Fab 1, partner 489. Requested delivery 2026-07-05, standard priority, EXW.", "", "Regards,", "xyz", "",
             "(Workbook sample email: sender and address are the workbook values; the address does not resolve to a contact.)"]
    body = {"subject": WB_SUBJECT, "description": "".join(f"<p>{x}</p>" if x else "<p>&nbsp;</p>" for x in lines), "directioncode": False,
            "lam_expectedclassification": f"{WB_MARK}: Order"[:100], "lam_requesttype": 520000000,
            "overriddencreatedon": "2026-07-05T01:30:00Z", "actualend": "2026-07-05T01:30:00Z",
            "email_activity_parties": [{"participationtypemask": 1, "addressused": "xyx@onsemi.com"}],
            f"{L.nav('email', 'regardingobjectid', 'incident')}@odata.bind": f"/incidents({case})"}
    try:
        eid = api.call("POST", "emails?$select=activityid", body, solution=False, prefer=True)["activityid"]
        L.ok += 1
    except RuntimeError as e:
        L._failed("workbook email", e)
        return
    pdf = _s4_pdf()("Purchase Order 45635456", ["Line", "Part", "Description", "Qty", "Unit price", "Requested"],
                    [["10", "831-87374-086", "Electrostatic chuck assembly", "1", "96,000.00 USD", "2026-07-05"]])
    try:
        api.call("POST", "activitymimeattachments", {"filename": "PO-45635456.pdf", "mimetype": "application/pdf", "subject": "PO-45635456.pdf",
                                                     "body": base64.b64encode(pdf).decode(), "objecttypecode": "email",
                                                     "objectid_activitypointer@odata.bind": f"/activitypointers({eid})"}, solution=False)
    except RuntimeError as e:
        L._failed("workbook email PDF", e)
    L.soft_patch("workbook email received", "emails", eid, {"statecode": 1, "statuscode": 4})
    print(f"  workbook email on case 1234 ({_dt.date(2026, 7, 5)})")
