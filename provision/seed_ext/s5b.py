"""s5b seed + reset (Scenario 5: field parts request, resident-engineer warranty WO 34534 on 54645, T&M, field change closure).
Runs in reset step gaps after s5a:
- Field Service rules (installed-base update, core-return closure, warranty attribution) read by the s5b operations
- pass-down notes on the other tools at Customer 1 Fab 1 (context the engineer sees on the field desk)
- WO 34534 removed (the resident engineer creates it live at tool 54645), claim WC-5501 back to Draft on 54645 with no WO
- 54645 warranty dates cleared (filled from Icertis when the WO is created), PCN-6001 campaign reset (priority, window, verified closure)."""
import sys

S = sys.modules.get("__main__")
if not hasattr(S, "rows"):
    import load_seed as S  # noqa: E402

WO = "34534"
OPS = ("S5bREWorkOrder", "S5bPartsRequest", "S5bPartsStatus", "S5bExpertAsk", "S5bPassdown", "S5bCore", "S5bCaptureLine", "S5bWarrantyDebrief",
       "S5bCloseClaim", "S5bFCPrioritize", "S5bFCWindow", "S5bFCVerify", "WarrantyCredit", "ValidateWarranty")
# (rule id, name, type, condition, outcome, note); outcome index into the lam_ruleoutcome choice
OUT = ["Auto-apply", "Steward review", "Hold closure", "Linked follow-up", "Warranty", "Billable", "No change"]
TYPES = ["Installed base update", "Core return closure", "Warranty attribution"]
RULES = [
    ("R-IB-01", "Like-for-like serialised replacement", 0, "Part replaced with the same part number; removed and new serials captured", "Auto-apply",
     "Written to the as-maintained BOM and Teamcenter without review."),
    ("R-IB-02", "Configuration change (superseded or different part)", 0, "Installed part differs from the removed part (supersession, upgrade, alternate)",
     "Steward review", "Routed to the installed-base data steward before the BOM changes."),
    ("R-IB-03", "Consumable without serial", 0, "Non-serialised consumable (e.g. quartz cover ring)", "No change", "Recorded in tool history only."),
    ("R-CORE-QUAL", "Core under quality investigation", 1, "Open core return and a ComplianceQuest reference on the WO", "Linked follow-up",
     "The WO may close; the return continues as a linked follow-up task for Service Logistics."),
    ("R-CORE-EXCH", "Exchange core not yet received", 1, "Open exchange core return, no quality record", "Hold closure",
     "The WO cannot close until the core is received or waived."),
    ("R-WAR-01", "Premature failure part", 2, "Part failed below 50% of rated life (Equipment Intelligence) and the tool is in warranty", "Warranty",
     "Part goes on the warranty claim."),
    ("R-WAR-02", "Labor to replace the warranty part", 2, "Labor hours up to the standard replacement time of the warranty part", "Warranty",
     "Remaining labor follows R-WAR-03."),
    ("R-WAR-03", "Everything else", 2, "Parts without premature-failure evidence, other labor, travel and expenses", "Billable",
     "Billed to the customer through an SAP billing request."),
]
PASSDOWN = [("34511", "ENG-KM", "PM4 turbo replaced last November; vibration soak was borderline at 2 h - re-check the PM4 turbo at the next PM. "
                                 "HER on this tool has 610 RF-hours, inspect at the next wetclean."),
            ("34512", "ENG-AS", "PM2 dampers replaced; customer asked to keep PM2 down-time to night shift. Same quartz cover ring lot as 54645 - watch for early wear.")]


def load(L, ctx):
    print("s5b: Scenario 5 field desk / resident-engineer warranty / field change closure seed + reset")
    api = L.api

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            L._failed(f"delete {label}", ex)

    # ---------------- seed: rules
    t = "lam_fsrule"
    for rid, name, typ, cond, out, note in RULES:
        L.upsert(f"rule {rid}", t, "lam_fsrules", "lam_fsruleid", "lam_ruleid", rid,
                 {"lam_name": name, "lam_ruleid": rid, "lam_ruletype": 520000000 + typ, "lam_condition": cond,
                  "lam_ruleoutcome": 520000000 + OUT.index(out), "lam_rulenote": note, "lam_ruleactive": True})

    # ---------------- reset: s5b logs
    flt = " or ".join(f"lam_operation eq '{o}'" for o in OPS)
    for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter={flt}"):
        delete("lam_integrationlogs", g["lam_integrationlogid"], "s5b log")
    c1 = ctx["acct"].get("100245") or L.find("accounts", "accountid", "accountnumber", "100245")
    if c1:
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_account_value eq {c1} and "
                     "(lam_operation eq 'EntitlementLookup' or lam_operation eq 'SiteCheck') and contains(lam_businessstate,'54645')"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "s5b account log")

    # ---------------- reset: WO 34534 and everything hanging off it (the resident engineer creates it live)
    cid = L.find("lam_warrantyclaims", "lam_warrantyclaimid", "lam_name", "WC-5501")
    for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=msdyn_name eq '{WO}'"):
        wid = w["msdyn_workorderid"]
        if cid:
            try:
                api.call("DELETE", f"lam_warrantyclaims({cid})/{L.nav('lam_warrantyclaim', 'lam_workorder')}/$ref", solution=False)
            except RuntimeError:
                pass
        for c in L.q(f"incidents?$select=incidentid&$filter=contains(description,'field parts for WO {WO}')"):
            for so in L.q(f"salesorders?$select=salesorderid&$filter=_lam_case_value eq {c['incidentid']}"):
                delete("salesorders", so["salesorderid"], "field parts SO")
            for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
                delete("lam_integrationlogs", g["lam_integrationlogid"], "FP case log")
            for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {c['incidentid']}"):
                delete("tasks", tk["activityid"], "FP task")
            delete("incidents", c["incidentid"], "field parts case")
        for es, pk, col in (("bookableresourcebookings", "bookableresourcebookingid", "_msdyn_workorder_value"),
                            ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid", "_msdyn_workorder_value"),
                            ("msdyn_workorderproducts", "msdyn_workorderproductid", "_msdyn_workorder_value"),
                            ("msdyn_workorderservices", "msdyn_workorderserviceid", "_msdyn_workorder_value"),
                            ("lam_wocharges", "lam_wochargeid", "_lam_workorder_value"),
                            ("lam_ibchangereviews", "lam_ibchangereviewid", "_lam_workorder_value"),
                            ("lam_agentactions", "lam_agentactionid", "_lam_workorder_value"),
                            ("knowledgearticles", "knowledgearticleid", "_lam_workorder_value"),
                            ("lam_integrationlogs", "lam_integrationlogid", "_lam_workorder_value"),
                            ("msdyn_actuals", "msdyn_actualid", "_msdyn_workorder_value"),
                            ("tasks", "activityid", "_regardingobjectid_value")):
            try:
                xs = L.q(f"{es}?$select={pk}&$filter={col} eq {wid}")
            except RuntimeError:
                xs = []
            for x in xs:
                delete(es, x[pk], f"WO {WO} {es}")
        delete("msdyn_workorders", wid, f"WO {WO}")
        ctx["wo"].pop(WO, None)
        print(f"  deleted WO {WO} (re-created live by the resident engineer at 54645)")

    # ---------------- reset: claim WC-5501 back to Draft on tool 54645, no WO, no quality record
    aid = ctx["asset"].get("54645") or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "54645")
    if cid:
        body = {"lam_claimstatus": 520000000, "lam_decision": 520000000, "lam_decisionowner": "(synthetic) Warranty Administrator", "lam_cqncrid": None,
                "lam_parts": None, "lam_laborhours": None,
                "lam_failurecontext": "Raised from the WO debrief by the resident engineer (tool 54645, Customer 1). Not submitted yet."}
        if aid:
            body[f"{L.nav('lam_warrantyclaim', 'lam_asset')}@odata.bind"] = f"/msdyn_customerassets({aid})"
        L.soft_patch("WC-5501 draft on 54645", "lam_warrantyclaims", cid, body)
        print("  WC-5501 back to Draft on 54645")

    # ---------------- reset: tool 54645 warranty dates (Icertis fills them when the resident engineer opens the WO)
    if aid:
        L.soft_patch("54645 warranty dates", "msdyn_customerassets", aid, {"lam_warrantyend": None})

    # ---------------- seed: pass-down notes on the other Fab 1 tools (D-03 context)
    for wo, who, text in PASSDOWN:
        wid = ctx["wo"].get(wo) or L.find("msdyn_workorders", "msdyn_workorderid", "msdyn_name", wo)
        if not wid:
            continue
        subj = f"Shift pass-down (confirmed by {who}) - WO {wo}"
        L.upsert_where(f"pass-down WO {wo}", "annotations", "annotationid", f"_objectid_value eq {wid} and subject eq '{subj}'",
                       {"subject": subj, "notetext": text, f"{L.nav('annotation', 'objectid', 'msdyn_workorder')}@odata.bind": f"/msdyn_workorders({wid})"})

    # ---------------- reset: PCN-6001 campaign (priority ranking, customer window, verified closure)
    fc = next((r for r in S.rows("field_changes") if r["id"] == "PCN-6001"), None)
    fid = L.find("lam_fieldchanges", "lam_fieldchangeid", "lam_name", "PCN-6001")
    if fc and fid:
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_lam_fieldchange_value eq {fid}"):
            wid = w["msdyn_workorderid"]
            for es, pk, col in (("bookableresourcebookings", "bookableresourcebookingid", "_msdyn_workorder_value"),
                                ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid", "_msdyn_workorder_value"),
                                ("msdyn_workorderproducts", "msdyn_workorderproductid", "_msdyn_workorder_value"),
                                ("lam_agentactions", "lam_agentactionid", "_lam_workorder_value"),
                                ("lam_integrationlogs", "lam_integrationlogid", "_lam_workorder_value"),
                                ("msdyn_actuals", "msdyn_actualid", "_msdyn_workorder_value")):
                for x in L.q(f"{es}?$select={pk}&$filter={col} eq {wid}"):
                    delete(es, x[pk], "campaign child")
            delete("msdyn_workorders", wid, f"campaign WO {w['msdyn_name']}")
        for es, pk in (("lam_agentactions", "lam_agentactionid"), ("lam_integrationlogs", "lam_integrationlogid")):
            for x in L.q(f"{es}?$select={pk}&$filter=_lam_fieldchange_value eq {fid}"):
                delete(es, x[pk], "PCN-6001 child")
        L.soft_patch("PCN-6001 reset", "lam_fieldchanges", fid, {"lam_affectedtools": fc["tools"] or None, "lam_compliancepct": None, "lam_priorityrank": None,
                                                                 "lam_customertiming": fc.get("timing") or None, "lam_criteria": fc.get("note") or None,
                                                                 "lam_fcstatus": S.ch("lam_fieldchange", "lam_fcstatus", fc["status"])})
        for r in S.rows("assets"):
            if r["equipmentid"] in ("435234", "324345", "545345"):
                a = ctx["asset"].get(r["equipmentid"]) or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", r["equipmentid"])
                L.soft_patch(f"asset {r['equipmentid']} upgrades", "msdyn_customerassets", a, {"lam_installedupgrades": r.get("upgrades") or None})
        print("  PCN-6001 campaign reset (Draft, no scope, window from the CSV)")
