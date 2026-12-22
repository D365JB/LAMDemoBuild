"""s5b seed + reset (Scenario 5: field parts request, resident-engineer warranty WO 34534 on 54645, T&M, field change closure).
Runs in reset step gaps after s5a:
- Field Service rules (installed-base update, core-return closure, warranty attribution) read by the s5b operations
- pass-down notes on the other tools at Customer 1 Fab 1 (context the engineer sees on the field desk)
- WO 34534 removed (the resident engineer creates it live at tool 54645), claim WC-5501 back to Draft on 54645 with no WO
- 54645 warranty dates cleared (filled from Icertis when the WO is created), PCN-6001 campaign reset (priority, window, verified closure)
- PCN-6001 pilot: one campaign WO on PILOT_TOOL with a Completed booking, kit Used and a BOM rev D debrief, awaiting verification (5.F)."""
import sys

S = sys.modules.get("__main__")
if not hasattr(S, "rows"):
    import load_seed as S  # noqa: E402

WO = "34534"
# 5.F pilot (agreed with the Scenario 3 owner): the one PCN-6001 campaign WO whose work is recorded before the demo. Another tool = change this line.
PILOT_TOOL = "324345"
PILOT_ENG, PILOT_DAY = "ENG-MB", "2026-12-10"  # Akara BX L3, Fab 12A badge: the top engineer for the campaign skill "Akara BX L2+"
# PCN-6001 change, as in integration/mocks.json teamcenter.whereused.changes (that file is not in the reset pack)
FC_FCO, FC_KIT, FC_QTY, FC_HOURS, FC_ENGINEERS, FC_BOM_FROM, FC_BOM = "FCO-2026-131", "UPG-ABX-HEM-01", 6, 10, 2, "C", "D"
FC_TITLE = "(synthetic) Akara BX ESC helium manifold retrofit"
FC_REASON = "Gate-etch CD drift traced to a backside-helium leak at the revision C ESC manifold; the revision D manifold and seals fix it."
FC_SKILL = "Akara BX L2+; ESC / helium"
FC_SAFETY = "LOTO on RF and gas; helium line purge before opening the manifold"
FC_QC = "Helium leak rate below 1e-9 mbar l/s on every PM; CD within 0.3 nm on the qualification wafer"
FS_SIG = "Created by Field Service Agent"
# 5.4 start (O, SB30): WO 34560 = the 5.2 work order on 21345 when the turbo pump turns out not to be on site. Own case SNP-5401 (not ALM-:
# the live 5.2 alarm numbers itself from the ALM- cases); alarm time > 10 min from the live 5.2 alarm (2027-01-10 02:14Z) so it is no duplicate.
# Booking outside the live 5.2 slot (alarm + 2 h) so 5.2 scheduling is unchanged.
SNAP_WO, SNAP_CASE, SNAP_TOOL, SNAP_AGR, SNAP_ENG = "34560", "SNP-5401", "21345", "456743", "ENG-PN"
SNAP_ALARM, SNAP_START, SNAP_END, SNAP_ARRIVE = "2027-01-09T22:40:00Z", "2027-01-10T14:00:00Z", "2027-01-10T22:00:00Z", "2027-01-10T14:20:00Z"
SNAP_NOTE = "Turbo pump 853-55120-001 failed (TMP-VIB-HIGH); replacement not on site"
WO_COMPLETED, WO_POSTED = 690970003, 690970004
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
    if cid and L.q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=msdyn_name eq '{WO}'"):
        try:
            api.call("DELETE", f"lam_warrantyclaims({cid})/{L.nav('lam_warrantyclaim', 'lam_workorder')}/$ref", solution=False)
        except RuntimeError:
            pass
    if drop_wo(L, delete, WO):
        ctx["wo"].pop(WO, None)
        print(f"  deleted WO {WO} (re-created live by the resident engineer at 54645)")

    # ---------------- reset + seed: WO 34560, the 5.2 work order when the turbo pump turns out not to be on site (5.4 start, O / SB30)
    drop_wo(L, delete, SNAP_WO)
    snapshot(L, ctx, delete)

    # ---------------- reset: claim WC-5501 back to Draft on tool 54645, no WO, no quality record
    aid = ctx["asset"].get("54645") or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "54645")
    if cid:
        body = {"lam_claimstatus": 520000000, "lam_decision": 520000000, "lam_decisionowner": "(synthetic) Warranty Administrator", "lam_cqncrid": None,
                "lam_parts": None, "lam_laborhours": None,
                "lam_failurecontext": "Raised from the WO debrief by the resident engineer (tool 54645, Customer 1). Not submitted yet."}
        if aid:
            body[f"{L.nav('lam_warrantyclaim', 'lam_asset')}@odata.bind"] = f"/msdyn_customerassets({aid})"
        L.soft_patch("WC-5501 draft on 54645", "lam_warrantyclaims", cid, body)
        # no work order link either, so the hero WO 34534 picks WC-5501 up again (a stray link would hand it WC-5502+)
        if L.q(f"lam_warrantyclaims?$select=lam_warrantyclaimid&$filter=lam_warrantyclaimid eq {cid} and _lam_workorder_value ne null"):
            try:
                api.call("DELETE", f"lam_warrantyclaims({cid})/{L.nav('lam_warrantyclaim', 'lam_workorder')}/$ref", solution=False)
            except RuntimeError as ex:
                L._failed("WC-5501 unlink WO", ex)
        print("  WC-5501 back to Draft on 54645, no WO")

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
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_systemstatus&$filter=_lam_fieldchange_value eq {fid}"):
            wid = w["msdyn_workorderid"]
            if w.get("msdyn_systemstatus") == WO_POSTED:  # verified = closed (posted); posted WOs can't be deleted
                L.soft_patch(f"campaign WO {w['msdyn_name']} unpost", "msdyn_workorders", wid, {"msdyn_systemstatus": WO_COMPLETED})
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
        pilot(L, ctx, fid)


def pilot(L, ctx, fid):
    """5.F pilot: one PCN-6001 campaign WO on PILOT_TOOL, worked before the demo and awaiting verification (Verify closes it live).
    Same shape as fs_createcampaignwos (integration/lam_integration.py) plus what s5b_fcverify checks: a Completed booking, the kit line Used,
    a 'Debrief...' note naming the new BOM revision. Not verified, not closed; no case; the tool record is left as the reset made it."""
    api = L.api
    a = L.q(f"msdyn_customerassets?$select=msdyn_customerassetid,_msdyn_account_value,_msdyn_functionallocation_value&$filter=lam_equipmentid eq '{PILOT_TOOL}'")
    res = ctx["res"].get(PILOT_ENG) or L.find("bookableresources", "bookableresourceid", "lam_resourcekey", PILOT_ENG)
    done = L.find("bookingstatuses", "bookingstatusid", "name", "Completed")
    if not (a and res and done):
        return L._failed("PCN-6001 pilot", RuntimeError(f"missing tool {PILOT_TOOL}, resource {PILOT_ENG} or booking status Completed"))
    a = a[0]
    acct = a["_msdyn_account_value"]
    pl = S.pricelist_for(L, ctx, L.q(f"accounts?$select=lam_mdmid&$filter=accountid eq {acct}")[0].get("lam_mdmid"))
    cur = L.q(f"pricelevels?$select=_transactioncurrencyid_value&$filter=pricelevelid eq {pl}")[0]["_transactioncurrencyid_value"] if pl else None
    wot = L.by_name("msdyn_workordertypes", "msdyn_workordertypeid", "Field Change", {"msdyn_name": "Field Change", "msdyn_incidentrequired": False})
    inc = L.by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", "Field Change",
                    {"msdyn_name": "Field Change", "msdyn_defaultworkordertype@odata.bind": f"/msdyn_workordertypes({wot})"})
    tt = L.by_name("msdyn_servicetasktypes", "msdyn_servicetasktypeid", "Field Change Install", {"msdyn_name": "Field Change Install", "msdyn_estimatedduration": 60})
    kit = L.find("products", "productid", "productnumber", FC_KIT)
    if not kit:
        kit = L.upsert(f"product {FC_KIT}", "product", "products", "productid", "productnumber", FC_KIT, {
            "name": FC_TITLE, "productnumber": FC_KIT, "quantitydecimal": 0, "msdyn_fieldserviceproducttype": 690970000, "price": 0,
            "defaultuomscheduleid@odata.bind": f"/uomschedules({ctx['uomschedule']})", "defaultuomid@odata.bind": f"/uoms({ctx['uom']})"})
        try:
            api.call("POST", f"products({kit})/Microsoft.Dynamics.CRM.PublishProductHierarchy", {}, solution=False)
        except RuntimeError:
            pass
    uom = L.q(f"products?$select=_defaultuomid_value&$filter=productid eq {kit}")[0]["_defaultuomid_value"]
    n = 36001  # campaign WO numbering (fs_createcampaignwos: next free from 36001)
    while L.find("msdyn_workorders", "msdyn_workorderid", "msdyn_name", str(n)):
        n += 1
    wno, t = str(n), "msdyn_workorder"
    body = {"msdyn_name": wno, "msdyn_workordersummary": f"PCN-6001 field change on {PILOT_TOOL}: {FC_TITLE}. {FC_REASON}"[:4000],
            "msdyn_instructions": f"{FS_SIG} for campaign PCN-6001 ({FC_FCO}). Lam-funded; pilot tool, worked {PILOT_DAY}.",
            "lam_entitlementstatus": 520000000, "lam_billingbasis": 520000000, "lam_schedulestatus": 520000002,  # Covered, Entitled, Released
            "lam_procedureref": FC_FCO, "msdyn_timefrompromised": f"{PILOT_DAY}T00:00:00Z", "msdyn_timetopromised": f"{PILOT_DAY}T{FC_HOURS:02d}:00:00Z"}
    for attr, es, rid in (("msdyn_serviceaccount", "accounts", acct), ("msdyn_billingaccount", "accounts", acct), ("msdyn_pricelist", "pricelevels", pl),
                          ("transactioncurrencyid", "transactioncurrencies", cur), ("msdyn_workordertype", "msdyn_workordertypes", wot),
                          ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc), ("msdyn_customerasset", "msdyn_customerassets", a["msdyn_customerassetid"]),
                          ("msdyn_functionallocation", "msdyn_functionallocations", a.get("_msdyn_functionallocation_value")),
                          ("lam_fieldchange", "lam_fieldchanges", fid),
                          ("msdyn_priority", "msdyn_priorities", L.find("msdyn_priorities", "msdyn_priorityid", "msdyn_name", "Medium"))):  # as fs_createcampaignwos (_priority)
        L.bind(body, t, attr, es, rid)
    try:
        wid = api.call("POST", "msdyn_workorders?$select=msdyn_workorderid", body, solution=False, prefer=True)["msdyn_workorderid"]
        api.call("POST", "msdyn_workorderservicetasks", {
            "msdyn_name": f"Install (synthetic) {FC_KIT} per {FC_FCO}"[:100], "msdyn_lineorder": 1, "msdyn_estimatedduration": FC_HOURS * 60,
            "msdyn_description": FC_REASON, "lam_skills": FC_SKILL, "lam_headcount": FC_ENGINEERS, "lam_parts": f"(synthetic) {FC_KIT} x{FC_QTY}",
            "lam_safety": FC_SAFETY, "lam_qccheckpoint": FC_QC, "msdyn_percentcomplete": 100.0,
            "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_tasktype@odata.bind": f"/msdyn_servicetasktypes({tt})"}, solution=False)
        api.call("POST", "bookableresourcebookings", {
            "name": f"{wno} {PILOT_ENG}", "starttime": f"{PILOT_DAY}T00:00:00Z", "endtime": f"{PILOT_DAY}T{FC_HOURS:02d}:00:00Z", "duration": FC_HOURS * 60,
            "Resource@odata.bind": f"/bookableresources({res})", "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
            "BookingStatus@odata.bind": f"/bookingstatuses({done})"}, solution=False)
        # kit line added Estimated, then Used (consumed), as the line moves on a real work order
        api.call("POST", "msdyn_workorderproducts", {
            "msdyn_name": FC_KIT, "msdyn_quantity": float(FC_QTY), "msdyn_estimatequantity": float(FC_QTY), "msdyn_linestatus": 690970000,
            "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_product@odata.bind": f"/products({kit})",
            "msdyn_unit@odata.bind": f"/uoms({uom})"}, solution=False)
        for wp in L.q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid} and _msdyn_product_value eq {kit}"):
            api.call("PATCH", f"msdyn_workorderproducts({wp['msdyn_workorderproductid']})", {"msdyn_linestatus": 690970001, "msdyn_quantity": float(FC_QTY)},
                     solution=False)
        api.call("POST", "annotations", {
            "subject": f"Debrief - field change WO {wno}",
            "notetext": (f"Field change {FC_FCO} installed on WO {wno} on {PILOT_DAY}: kit {FC_KIT} x{FC_QTY} fitted and consumed; {FC_HOURS} h, {PILOT_ENG} "
                         f"(skill {FC_SKILL}). Safety: {FC_SAFETY}. QC: {FC_QC} - passed. Tool {PILOT_TOOL} now at BOM rev {FC_BOM} "
                         f"(was {FC_BOM_FROM}). Lam-funded (entitled); no customer charge. Awaiting verification in Teamcenter."),
            f"{L.nav('annotation', 'objectid', 'msdyn_workorder')}@odata.bind": f"/msdyn_workorders({wid})"}, solution=False)
    except RuntimeError as ex:
        return L._failed("PCN-6001 pilot", ex)
    L.ok += 1
    print(f"  PCN-6001 pilot WO {wno} on {PILOT_TOOL}: booking {PILOT_ENG} {PILOT_DAY} Completed, kit Used, debrief rev {FC_BOM}; awaiting verification")


def drop_wo(L, delete, wno):
    """Delete work order wno and everything hanging off it (field-parts cases with their sales orders, bookings, lines, charges,
    reviews, agent actions, KB drafts, logs, actuals, tasks, notes). Returns True if it existed."""
    found = False
    for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=msdyn_name eq '{wno}'"):
        found, wid, WO = True, w["msdyn_workorderid"], wno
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
        for n in L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {wid}"):
            delete("annotations", n["annotationid"], f"WO {WO} note")
        delete("msdyn_workorders", wid, f"WO {WO}")
    return found


def snapshot(L, ctx, delete):
    """O (SB30): seed WO 34560 in the state of the 5.2 work order when the turbo pump turns out not to be on site: its own 5.2-style alarm case,
    Corrective Maintenance on 21345 with the 5.2 coverage (Spares Forecast 456743: Covered / Entitled), In Progress / Released, one booking for
    Priya Nair In Progress and checked in, one note. No parts request, no parts case. drop_wo(SNAP_WO) runs first, so a reset recreates it."""
    api, t, ti = L.api, "msdyn_workorder", "incident"
    for c in L.q(f"incidents?$select=incidentid&$filter=lam_caseid eq '{SNAP_CASE}'"):
        for es, pk, col in (("lam_integrationlogs", "lam_integrationlogid", "_lam_incident_value"), ("tasks", "activityid", "_regardingobjectid_value"),
                            ("emails", "activityid", "_regardingobjectid_value"), ("lam_agentactions", "lam_agentactionid", "_lam_case_value")):
            try:
                xs = L.q(f"{es}?$select={pk}&$filter={col} eq {c['incidentid']}")
            except RuntimeError:
                xs = []
            for x in xs:
                delete(es, x[pk], f"case {SNAP_CASE} {es}")
        delete("incidents", c["incidentid"], f"case {SNAP_CASE}")
    a = L.q("msdyn_customerassets?$select=msdyn_customerassetid,msdyn_name,_msdyn_account_value,_msdyn_functionallocation_value"
            f"&$filter=lam_equipmentid eq '{SNAP_TOOL}'")
    agr = ctx["agr"].get(SNAP_AGR) or L.find("msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", SNAP_AGR)
    res = ctx["res"].get(SNAP_ENG) or L.find("bookableresources", "bookableresourceid", "lam_resourcekey", SNAP_ENG)
    st = {b["msdyn_fieldservicestatus"]: b["bookingstatusid"] for b in L.q("bookingstatuses?$select=bookingstatusid,msdyn_fieldservicestatus"
                                                                          "&$filter=msdyn_fieldservicestatus eq 690970000 or msdyn_fieldservicestatus eq 690970003")}
    if not (a and agr and res and 690970000 in st and 690970003 in st):
        return L._failed(f"WO {SNAP_WO}", RuntimeError(f"missing tool {SNAP_TOOL}, agreement {SNAP_AGR}, resource {SNAP_ENG} or booking status Scheduled/In Progress"))
    a = a[0]
    acct, fl = a["_msdyn_account_value"], a.get("_msdyn_functionallocation_value")
    pl = L.q(f"msdyn_agreements?$select=_msdyn_pricelist_value&$filter=msdyn_agreementid eq {agr}")[0].get("_msdyn_pricelist_value")
    cur = L.q(f"pricelevels?$select=_transactioncurrencyid_value&$filter=pricelevelid eq {pl}")[0]["_transactioncurrencyid_value"] if pl else None
    wot = L.find("msdyn_workordertypes", "msdyn_workordertypeid", "msdyn_name", "Corrective Maintenance")
    inc = L.find("msdyn_incidenttypes", "msdyn_incidenttypeid", "msdyn_name", "Corrective Maintenance")
    try:
        body = {"title": f"ALARM TMP-VIB-HIGH - {a['msdyn_name']} (Critical)"[:200], "lam_caseid": SNAP_CASE, "ticketnumber": SNAP_CASE,
                "caseorigincode": 700610000, "lam_casetype": 520000005, "lam_urgency": 520000000, "prioritycode": 1,  # IoT, Alarm, Machine Down
                "lam_intent": "Equipment alarm", "lam_alarmid": SNAP_CASE, "lam_alarmcode": "TMP-VIB-HIGH", "lam_alarmtime": SNAP_ALARM,
                "description": (f"(synthetic) Equipment Intelligence alarm {SNAP_CASE} from EI-01 via Event Hub.\n"
                                f"Code TMP-VIB-HIGH, severity Critical, at {SNAP_ALARM}. PM4 turbo pump vibration above limit.\n"
                                f"Coverage at alarm time: Covered - Spares Forecast contract {SNAP_AGR}"),
                "customerid_account@odata.bind": f"/accounts({acct})", "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})"}
        L.bind(body, ti, "msdyn_functionallocation", "msdyn_functionallocations", fl)
        cid = api.call("POST", "incidents?$select=incidentid", body, solution=False, prefer=True)["incidentid"]
        api.call("PATCH", f"incidents({cid})", {"statuscode": 1}, solution=False)  # In Progress, as after 5.2 ProposeWO
        body = {"msdyn_name": SNAP_WO, "msdyn_workordersummary": (f"ALARM TMP-VIB-HIGH - {a['msdyn_name']}. PM4 turbo pump vibration above limit; "
                                                                  "replace the turbo pump per KB-2002. Coverage: Covered (Spares Forecast "
                                                                  f"contract {SNAP_AGR})."),
                "msdyn_instructions": f"From case {SNAP_CASE}", "lam_entitlementstatus": 520000000, "lam_billingbasis": 520000000,  # Covered, Entitled
                "lam_schedulestatus": 520000002, "lam_procedureref": "KB-2002", "msdyn_timefrompromised": SNAP_START[:10]}  # Released
        for attr, es, rid in (("msdyn_serviceaccount", "accounts", acct), ("msdyn_billingaccount", "accounts", acct), ("msdyn_pricelist", "pricelevels", pl),
                              ("transactioncurrencyid", "transactioncurrencies", cur), ("msdyn_workordertype", "msdyn_workordertypes", wot),
                              ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc),
                              ("msdyn_customerasset", "msdyn_customerassets", a["msdyn_customerassetid"]),
                              ("msdyn_functionallocation", "msdyn_functionallocations", fl), ("msdyn_servicerequest", "incidents", cid),
                              ("msdyn_agreement", "msdyn_agreements", agr)):
            L.bind(body, t, attr, es, rid)
        wid = api.call("POST", "msdyn_workorders?$select=msdyn_workorderid", body, solution=False, prefer=True)["msdyn_workorderid"]
        bid = api.call("POST", "bookableresourcebookings?$select=bookableresourcebookingid", {
            "name": f"{SNAP_WO} {SNAP_ENG}", "starttime": SNAP_START, "endtime": SNAP_END, "duration": 480,
            "Resource@odata.bind": f"/bookableresources({res})", "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
            "BookingStatus@odata.bind": f"/bookingstatuses({st[690970000]})"}, solution=False, prefer=True)["bookableresourcebookingid"]
        api.call("PATCH", f"bookableresourcebookings({bid})", {"BookingStatus@odata.bind": f"/bookingstatuses({st[690970003]})",
                                                              "msdyn_actualarrivaltime": SNAP_ARRIVE}, solution=False)
        api.call("POST", "annotations", {"subject": SNAP_NOTE, "notetext": SNAP_NOTE,
                                         f"{L.nav('annotation', 'objectid', 'msdyn_workorder')}@odata.bind": f"/msdyn_workorders({wid})"}, solution=False)
    except RuntimeError as ex:
        return L._failed(f"WO {SNAP_WO}", ex)
    if api.call("GET", f"msdyn_workorders({wid})?$select=msdyn_systemstatus", solution=False).get("msdyn_systemstatus") != 690970002:
        L.soft_patch(f"WO {SNAP_WO} In Progress", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970002})
    ctx["wo"][SNAP_WO] = wid
    L.ok += 1
    print(f"  WO {SNAP_WO} on {SNAP_TOOL} (case {SNAP_CASE}): In Progress / Released, {SNAP_ENG} checked in {SNAP_ARRIVE}, note '{SNAP_NOTE}'")
