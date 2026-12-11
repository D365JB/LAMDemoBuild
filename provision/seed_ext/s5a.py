"""s5a seed + reset (Scenario 5 install / break-fix / T&M close-out).
Runs after the Act V fieldservice reset (load_seed --only fieldservice,gaps or --only gaps):
- sign-off signer role per contract; install tool 97325 (workbook: Customer 3); historical turbo-pump WOs 34511/34512
- tool 33671 + contract 456744 whose covered-tools list misses it + portal case SR-5302 (entitlement review demo)
- no SAP pre-shipment shortage row: the SAP shipment button writes it with the install WO (5.1.E2; SO 1020045678 on 54645, BE)
- s5 group only (ctx["s5_reset"]): delete install WO 34536 and its tree, like the fieldservice reset (BA)
- reset of everything the s5a operations change (close-out, sign-off, core return, settle, acceptance, visibility case, 34537)."""
import sys

S = sys.modules.get("__main__")
if not hasattr(S, "rows"):  # in the reset service __main__ is the host, not load_seed
    import load_seed as S  # noqa: E402

FS_SIG = "Created by Field Service Agent"
OPS = ("ConfirmEntitlement", "EndShift", "ConfirmPassdown", "StartShift", "Settle", "ServiceReport", "SignOff", "CloseWO", "CoreReturn", "ScopeDecision",
       "OverrideAssign", "ResolveEntitlement", "AddVisibilityCase", "ShipmentConfirmed", "GoodsReceipt", "WorkforceDemand", "InstallAcceptance", "InstallConfigView",
       "SafetyRecord", "AsMaintainedUpdate", "BillingSettlement", "ShipmentConfirmation", "GoodsReceipt", "InstallResourceDemand",
       "AsMaintainedBaseline", "IntakeRequest", "AcceptCase", "TaskSlip", "ResolveReplan",
       # UC5.3 pilot (integration/ext/s5d_uc53.py)
       "CustomerAuthorization", "SendForSignoff", "SignOffRefused", "CustomerSignature", "BillingBlockRelease", "EntitlementResolution")
NOTE_PREFIX = ("Service report WO", "Customer sign-off", "Entitlement confirmed at the tool", "Shift pass-down (draft", "Shift pass-down (confirmed",
               "Start of shift:", "Debrief (confirmed", "Extra scope denied", "Entitlement review", "Held: awaiting customer authorization", "Customer authorization",
               "Scope change held", "Extra scope declined", "Sent for customer sign-off", "Entitlement resolution")
U53_TOOL = "12545"  # UC5.3 starts live in MyLam on this tool: no open case or work order
WO_SYS = {"Scheduled": 690970001, "Completed": 690970003, "Closed": 690970004}


def _rows(name):
    return S.rows(name)


# 5.1 substitute engineer: Tool A crew skills, Fab 1 badge, EC-2, never booked by the seed, so "Resolve conflicts (substitute crew)" finds him.
# Not in the shared resources.csv and not in the integration's first-time-fix table, so the 5.2 dispatch never ranks him; his key sorts after the
# other Kiyo GX L3 engineers, so the 5.4 crew backfill picks are unchanged.
SUB_ENG = {"key": "ENG-WC", "name": "Wei-Chen Lin", "role": "Employee", "skills": "Kiyo GX L3;Install Lead;Install", "exportclass": "EC-2",
           "badges": "Fab 1", "location": "Taipei"}


def _substitute_engineer(L, ctx):
    r, t = SUB_ENG, "bookableresource"
    body = {"name": r["name"], "lam_resourcekey": r["key"], "lam_resourcerole": S.ch(t, "lam_resourcerole", r["role"]), "lam_location": r["location"],
            "timezone": S.TIMEZONE_TAIPEI}
    rid = L.upsert(f"resource {r['key']}", t, "bookableresources", "bookableresourceid", "lam_resourcekey", r["key"], body,
                   create_only={"resourcetype": 1})
    if not rid:
        return
    ctx.setdefault("res", {})[r["key"]] = rid
    chars = [(s, 1) for s in r["skills"].split(";")] + [(f"Badge-{b}", 2) for b in r["badges"].split(";")] + [(f"ExportControl-{r['exportclass']}", 2)]
    for name, ctype in chars:
        cid = S.characteristic(L, ctx, name, ctype)
        if cid:
            L.upsert_where(f"  {r['key']} {name}", "bookableresourcecharacteristics", "bookableresourcecharacteristicid",
                           f"_resource_value eq {rid} and _characteristic_value eq {cid}",
                           {"name": f"{r['name']} - {name}", "Resource@odata.bind": f"/bookableresources({rid})",
                            "Characteristic@odata.bind": f"/characteristics({cid})"})
    # free on every date: drop anything a previous run booked (only the 5.1 substitution books him)
    for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_resource_value eq {rid}"):
        try:
            L.api.call("DELETE", f"bookableresourcebookings({b['bookableresourcebookingid']})", solution=False)
        except RuntimeError as ex:
            L._failed(f"delete {r['key']} booking", ex)


def load(L, ctx):
    print("s5a: Scenario 5 close-out seed + reset")
    api = L.api
    _substitute_engineer(L, ctx)

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            L._failed(f"delete {label}", ex)

    # ---------------- reset: logs, notes, knowledge candidates, agent actions written by the s5a operations
    flt = " or ".join(f"lam_operation eq '{o}'" for o in dict.fromkeys(OPS))
    n = 0
    for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter={flt}"):
        delete("lam_integrationlogs", g["lam_integrationlogid"], "s5a log")
        n += 1
    # the ZZ-S5T test fixtures' own shortage rows are left alone (BE)
    zzt = {w["msdyn_workorderid"] for w in L.q("msdyn_workorders?$select=msdyn_workorderid&$filter=startswith(msdyn_name,'ZZ-S5T')")}
    for g in L.q("lam_integrationlogs?$select=lam_integrationlogid,_lam_workorder_value&$filter=lam_operation eq 'CoreReturn' or lam_operation eq 'PreShipmentShortage'"):
        if g.get("_lam_workorder_value") not in zzt:
            delete("lam_integrationlogs", g["lam_integrationlogid"], "s5a log")
    print(f"  removed {n} s5a logs")
    for k in L.q("knowledgearticles?$select=knowledgearticleid&$filter=lam_source eq 520000001 and lam_articleid eq null"):
        delete("knowledgearticles", k["knowledgearticleid"], "pass-down KB candidate")
    for a in L.q("lam_agentactions?$select=lam_agentactionid&$filter=startswith(lam_name,'Entitlement: check-in') or startswith(lam_name,'Entitlement: case SR-5302') "
                 "or startswith(lam_name,'Scheduling override') or startswith(lam_name,'Pass-down draft')"):
        delete("lam_agentactions", a["lam_agentactionid"], "s5a agent action")
    # ---------------- reset (s5 group only, BA): install WO 34536 and its whole tree, as the fieldservice reset does; the SAP shipment button
    # recreates it. Everything else on 54645 (warranty dates, WC-5501, 34590) is reset as before.
    if ctx.get("s5_reset"):
        def drop_wo(wid, label):
            # Posted WOs (and their lines) can't be deleted: step back to Completed first
            cur = L.q(f"msdyn_workorders?$select=msdyn_systemstatus&$filter=msdyn_workorderid eq {wid}")
            if cur and cur[0].get("msdyn_systemstatus") == 690970004:
                L.soft_patch(f"{label} unpost", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970003})
            for es, pk, col in (("annotations", "annotationid", "_objectid_value"), ("lam_integrationlogs", "lam_integrationlogid", "_lam_workorder_value"),
                                ("bookableresourcebookings", "bookableresourcebookingid", "_msdyn_workorder_value"),
                                ("msdyn_actuals", "msdyn_actualid", "_msdyn_workorder_value"),
                                ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid", "_msdyn_workorder_value"),
                                ("msdyn_workorderproducts", "msdyn_workorderproductid", "_msdyn_workorder_value"),
                                ("lam_agentactions", "lam_agentactionid", "_lam_workorder_value"), ("lam_ibchangereviews", "lam_ibchangereviewid", "_lam_workorder_value")):
                for x in L.q(f"{es}?$select={pk}&$filter={col} eq {wid}"):
                    delete(es, x[pk], f"{label} {es}")
            delete("msdyn_workorders", wid, label)
            print(f"  deleted WO {label}")

        # field parts cases raised on release for the install / its task WOs (with their spares orders, shipments and logs)
        for c in L.q("incidents?$select=incidentid,lam_caseid&$filter=contains(description,'field parts for WO 34536')"):
            for o in L.q(f"salesorders?$select=salesorderid,name&$filter=_lam_case_value eq {c['incidentid']}"):
                for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
                    delete("lam_shipments", s["lam_shipmentid"], "shipment")
                delete("salesorders", o["salesorderid"], o["name"])
            for es, pk, col in (("lam_shipments", "lam_shipmentid", "_lam_case_value"), ("lam_integrationlogs", "lam_integrationlogid", "_lam_incident_value"),
                                ("tasks", "activityid", "_regardingobjectid_value")):
                for x in L.q(f"{es}?$select={pk}&$filter={col} eq {c['incidentid']}"):
                    delete(es, x[pk], f"case {c['lam_caseid']} {es}")
            delete("incidents", c["incidentid"], f"case {c['lam_caseid']}")
            print(f"  deleted field parts case {c['lam_caseid']}")
        drop = L.q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=startswith(msdyn_name,'34536-')")
        drop += L.q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=msdyn_name eq '34536'")
        for w in drop:
            drop_wo(w["msdyn_workorderid"], w["msdyn_name"])
        ctx["wo"].pop("34536", None)
        # BK: the alarm IoT Alerts on 21345 (the alarm case itself is removed by the fieldservice reset), duplicates first
        aid = L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "21345")
        if aid:
            alerts = L.q(f"msdyn_iotalerts?$select=msdyn_iotalertid,msdyn_description,_msdyn_parentalert_value&$filter=_msdyn_customerasset_value eq "
                         f"{aid} and startswith(msdyn_description,'ALM-')")
            for x in sorted(alerts, key=lambda x: x.get("_msdyn_parentalert_value") is None):
                delete("msdyn_iotalerts", x["msdyn_iotalertid"], f"IoT Alert {x['msdyn_description']}")
    # 34534 / WC-5501 belong to s5b (seed_ext\s5b.py recreates them); ids are looked up fresh because other seeds delete/recreate WOs
    seed_wo = {r["wo"]: r for r in _rows("work_orders") if r["wo"] != "34534"}
    for wo in seed_wo:
        wid = L.find("msdyn_workorders", "msdyn_workorderid", "msdyn_name", wo)
        if not wid:
            ctx["wo"].pop(wo, None)
            continue
        ctx["wo"][wo] = wid
        pre = " or ".join(f"startswith(subject,'{p}')" for p in NOTE_PREFIX)
        for nt in L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {wid} and ({pre})"):
            delete("annotations", nt["annotationid"], f"WO {wo} note")

    # ---------------- reset: WOs created by the s5a operations (rule INST-02 goods-receipt WOs, e.g. 34536-4 / 34536-9, shipment WO for 97325) and closed install phases
    a97 = L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "97325")
    for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=msdyn_name eq '34536-4' or startswith(msdyn_instructions,'{FS_SIG}: rule INST-02')" +
                 (f" or _msdyn_customerasset_value eq {a97}" if a97 else "") + "&$orderby=msdyn_name desc"):
        for p in L.q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"):
            delete("msdyn_workorderproducts", p["msdyn_workorderproductid"], "part")
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_workorder_value eq {w['msdyn_workorderid']}"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
        for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"):
            delete("bookableresourcebookings", b["bookableresourcebookingid"], f"WO {w['msdyn_name']} booking")
        delete("msdyn_workorders", w["msdyn_workorderid"], f"WO {w['msdyn_name']}")
        print(f"  deleted WO {w['msdyn_name']}")
    for w in L.q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_systemstatus,lam_lamstatus&$filter=startswith(msdyn_name,'34536-') and "
                 f"(msdyn_systemstatus eq {WO_SYS['Completed']} or msdyn_systemstatus eq {WO_SYS['Closed']})"):
        L.soft_patch(f"reopen {w['msdyn_name']}", "msdyn_workorders", w["msdyn_workorderid"], {"msdyn_systemstatus": WO_SYS["Scheduled"], "lam_lamstatus": 520000000})
        for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"):
            L.soft_patch("phase booking", "bookableresourcebookings", b["bookableresourcebookingid"],
                         {"BookingStatus@odata.bind": f"/bookingstatuses({L.find('bookingstatuses', 'bookingstatusid', 'name', 'Scheduled')})"})
        print(f"  reopened phase WO {w['msdyn_name']}")
    for r in L.q("lam_ibchangereviews?$select=lam_ibchangereviewid&$filter=contains(lam_name,'install acceptance') or contains(lam_name,'auto-applied')"):
        delete("lam_ibchangereviews", r["lam_ibchangereviewid"], "s5a IB review")

    # ---------------- reset: cases raised through the intake board (email / phone / AI assistant) and case acceptances
    def drop_case(c):
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_servicerequest_value eq {c['incidentid']}"):
            for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"):
                delete("bookableresourcebookings", b["bookableresourcebookingid"], f"{c['lam_caseid']} booking")
            for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_workorder_value eq {w['msdyn_workorderid']}"):
                delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
            delete("msdyn_workorders", w["msdyn_workorderid"], f"{c['lam_caseid']} WO {w['msdyn_name']}")
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
        for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {c['incidentid']}"):
            delete("tasks", tk["activityid"], "task")
        for e in L.q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {c['incidentid']}"):
            delete("emails", e["activityid"], "email")
        delete("incidents", c["incidentid"], f"case {c['lam_caseid']}")
        print(f"  deleted case {c['lam_caseid']}")
    for c in L.q("incidents?$select=incidentid,lam_caseid,description&$filter=startswith(lam_caseid,'SR-53')"):
        if (c.get("description") or "").startswith("Channel: "):
            drop_case(c)
    for nt in L.q("annotations?$select=annotationid&$filter=startswith(subject,'Case accepted by') or startswith(subject,'Re-plan ')"):
        delete("annotations", nt["annotationid"], "s5a note")

    # ---------------- reset: visibility cases (unbind from the WO first), seeded WO close-out fields
    t = "msdyn_workorder"
    nav = L.nav(t, "msdyn_servicerequest")
    for c in L.q("incidents?$select=incidentid,lam_caseid&$filter=lam_casetype eq 520000004 and startswith(lam_caseid,'VIS-')"):
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_servicerequest_value eq {c['incidentid']}"):
            try:
                api.call("DELETE", f"msdyn_workorders({w['msdyn_workorderid']})/{nav}/$ref", solution=False)
            except RuntimeError as ex:
                L._failed("unbind visibility case", ex)
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
        delete("incidents", c["incidentid"], f"visibility case {c['lam_caseid']}")
        print(f"  deleted visibility case {c['lam_caseid']}")
    sched = L.find("bookingstatuses", "bookingstatusid", "name", "Scheduled")
    for wo, r in seed_wo.items():
        wid = ctx["wo"].get(wo)
        if not wid:
            continue
        try:
            cur = api.call("GET", f"msdyn_workorders({wid})?$select=msdyn_systemstatus,lam_signedby,lam_corereturn,lam_travelhours,lam_lamstatus,"
                                  "lam_customersignoff,lam_billingbasis,lam_otherexpenses", solution=False)
        except RuntimeError:
            continue
        want = {"lam_signedby": None, "lam_corereturn": None, "lam_travelhours": None,
                "lam_lamstatus": S.ch(t, "lam_lamstatus", r.get("status")), "lam_customersignoff": S.ch(t, "lam_customersignoff", r.get("signoff")),
                "lam_billingbasis": S.ch(t, "lam_billingbasis", r.get("billing")), "lam_otherexpenses": S.num(r.get("expenses"))}
        diff = {k: v for k, v in want.items() if cur.get(k) != v and not (k == "lam_otherexpenses" and v is not None and cur.get(k) is not None
                                                                          and float(cur[k]) == float(v))}
        closed = r.get("status") == "Closed"
        if not closed and cur.get("msdyn_systemstatus") in (WO_SYS["Completed"], WO_SYS["Closed"]) and wo == "34536":
            L.soft_patch(f"reopen WO {wo}", "msdyn_workorders", wid, {"msdyn_systemstatus": WO_SYS["Scheduled"]})
            for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid,name&$filter=_msdyn_workorder_value eq {wid}"):
                L.soft_patch(f"{wo} booking", "bookableresourcebookings", b["bookableresourcebookingid"], {"BookingStatus@odata.bind": f"/bookingstatuses({sched})"})
            for p in L.q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid}"):
                L.soft_patch(f"{wo} part", "msdyn_workorderproducts", p["msdyn_workorderproductid"], {"msdyn_linestatus": 690970000})
            print(f"  reopened WO {wo}")
        if diff:
            L.soft_patch(f"reset WO {wo}", "msdyn_workorders", wid, diff)
            print(f"  reset WO {wo} close-out fields {sorted(diff)}")

    # ---------------- reset: installed base of the tools the s5a operations write (alarm tool 21345, install tool 54645)
    ta = "msdyn_customerasset"
    for r in _rows("assets"):
        if r["equipmentid"] not in ("21345", "54645"):
            continue
        aid = ctx["asset"].get(r["equipmentid"])
        L.soft_patch(f"asset {r['equipmentid']} baseline", "msdyn_customerassets", aid,
                     {"lam_asmaintainedbom": r.get("bom") or None, "lam_configasmaintained": r.get("cfg_maint") or None,
                      "lam_installdate": S.d(r.get("install")), "lam_toolstatus": S.ch(ta, "lam_toolstatus", r.get("status"))})
    print("  reset installed base 21345 / 54645")

    # ---------------- seed: who signs per contract
    for cno in ("86576", "86501"):
        aid = ctx["agr"].get(cno) or L.find("msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", cno)
        L.soft_patch(f"agreement {cno} signer", "msdyn_agreements", aid, {"lam_signoffsignerrole": "Equipment Manager"})
    print("  sign-off signer role: Equipment Manager on 86576, 86501 (456743 stays sign-off N/A)")

    # ---------------- seed: install tool 97325 (workbook Scenario 5 install example, Customer 3)
    body = {"msdyn_name": "97325 - Kiyo GX, L6, 6 PMs", "lam_equipmentid": "97325", "lam_serial": "(synthetic) KGX-26-0325",
            "lam_configasshipped": "L6, 6 PMs", "lam_asshippedbom": "As-shipped BOM: tool order 1020045699 (synthetic)",
            "lam_asmaintainedbom": "As-shipped BOM: tool order 1020045699 (synthetic)", "lam_warrantyend": "2029-03-31",
            "lam_toolstatus": S.ch(ta, "lam_toolstatus", "Down")}
    L.bind(body, ta, "msdyn_account", "accounts", ctx["acct"].get("100247"))
    L.bind(body, ta, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get("FAB-3"))
    L.bind(body, ta, "msdyn_product", "products", ctx["prod"].get("KIYO-GX") or L.find("products", "productid", "name", "Kiyo GX"))
    ctx["asset"]["97325"] = L.upsert("asset 97325", ta, "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "97325", body)
    if ctx["asset"]["97325"]:
        L.soft_patch("asset 97325 not installed", "msdyn_customerassets", ctx["asset"]["97325"],
                     {"lam_installdate": None, "lam_configasmaintained": None})

    # ---------------- seed: missing contract link (UC5.3-15..17): 33671 points to 456744, whose covered-tools list misses it
    c1 = ctx["acct"].get("100245")
    ref = L.q("msdyn_agreements?$select=_msdyn_pricelist_value&$filter=lam_contractnumber eq '86501'")
    ag = "msdyn_agreement"
    body = {"msdyn_name": "456744", "lam_contractnumber": "456744", "msdyn_startdate": "2026-07-01", "msdyn_enddate": "2027-12-31",
            "lam_agreedstart": "2026-07-01", "lam_contracttype": S.ch(ag, "lam_contracttype", "Service"), "lam_coveredtools": "33670",
            "lam_paymentterms": "30 Net", "lam_signoffrequired": True, "lam_signoffsignerrole": "Equipment Manager",
            "msdyn_description": "Flex HX service contract (synthetic). Tool 33671 was added to the contract in Icertis but the covered-tools link was not synced."}
    L.bind(body, ag, "msdyn_serviceaccount", "accounts", c1)
    L.bind(body, ag, "msdyn_billingaccount", "accounts", c1)
    L.bind(body, ag, "msdyn_pricelist", "pricelevels", ref[0]["_msdyn_pricelist_value"] if ref else ctx.get("pricelist"))
    agr = L.upsert("agreement 456744", ag, "msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", "456744", body)
    ctx["agr"]["456744"] = agr
    L.soft_patch("agreement 456744 active", "msdyn_agreements", agr, {"msdyn_systemstatus": 690970001})
    flex = L.find("products", "productid", "productnumber", "FLEX-HX")
    body = {"msdyn_name": "33671 - Flex HX", "lam_equipmentid": "33671", "lam_serial": "(synthetic) FHX-24-0671", "lam_configasshipped": "4 PMs",
            "lam_configasmaintained": "4 PMs", "lam_installdate": "2024-06-03", "lam_warrantyend": "2025-06-30",
            "lam_toolstatus": S.ch(ta, "lam_toolstatus", "Down")}
    L.bind(body, ta, "msdyn_account", "accounts", c1)
    L.bind(body, ta, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get("F1-DOCK2"))
    L.bind(body, ta, "msdyn_product", "products", flex)
    L.bind(body, ta, "lam_agreement", "msdyn_agreements", agr)
    ctx["asset"]["33671"] = L.upsert("asset 33671", ta, "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", "33671", body)
    for c in L.q("incidents?$select=incidentid&$filter=lam_caseid eq 'SR-5302'"):
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_servicerequest_value eq {c['incidentid']}"):
            for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"):
                delete("bookableresourcebookings", b["bookableresourcebookingid"], "SR-5302 booking")
            delete("msdyn_workorders", w["msdyn_workorderid"], f"SR-5302 WO {w['msdyn_name']}")
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
        for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {c['incidentid']}"):
            delete("tasks", tk["activityid"], "task")
        for e in L.q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {c['incidentid']}"):
            delete("emails", e["activityid"], "email")
        delete("incidents", c["incidentid"], "case SR-5302")
    ti = "incident"
    body = {"title": "Flex HX 33671 down: RF match fault on PM1, plasma ignition failures", "lam_caseid": "SR-5302",
            "lam_casetype": S.ch(ti, "lam_casetype", "Service Request"), "lam_urgency": S.ch(ti, "lam_urgency", "Machine Down"), "caseorigincode": 3,
            "description": ("Raised by: Lin Wu (customer portal). Flex HX 33671 PM1 reports RF match faults and plasma will not ignite. "
                            "The tool was added to our service contract 456744 in July; please send an engineer.")}
    L.bind(body, ti, "customerid", "accounts", c1)
    L.bind(body, ti, "primarycontactid", "contacts", ctx["contact"].get("C-5004"))
    L.bind(body, ti, "lam_asset", "msdyn_customerassets", ctx["asset"].get("33671"))
    L.bind(body, ti, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get("F1-DOCK2"))
    ctx["case"]["SR-5302"] = L.upsert("case SR-5302", ti, "incidents", "incidentid", "lam_caseid", "SR-5302", body,
                                      create_only={"ticketnumber": "SR-5302"})

    # ---------------- reset: UC5.3 start state (S5-UC5.3-AI-BUILD-SPEC-v1 P1): tool 12545 has no open case or work order.
    # The live MyLam request replaces SR-5301 in the 5.3 run; SR-5301 is kept as a resolved record.
    a12 = ctx["asset"].get(U53_TOOL) or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", U53_TOOL)
    if a12:
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_customerasset_value eq {a12}"):
            for es, key in (("bookableresourcebookings", "bookableresourcebookingid"), ("msdyn_workorderproducts", "msdyn_workorderproductid"),
                            ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid"), ("msdyn_workorderservices", "msdyn_workorderserviceid"),
                            ("lam_integrationlogs", "lam_integrationlogid")):
                fk = "_lam_workorder_value" if es == "lam_integrationlogs" else "_msdyn_workorder_value"
                for x in L.q(f"{es}?$select={key}&$filter={fk} eq {w['msdyn_workorderid']}"):
                    delete(es, x[key], f"12545 WO {w['msdyn_name']} child")
            delete("msdyn_workorders", w["msdyn_workorderid"], f"12545 WO {w['msdyn_name']}")
            print(f"  deleted 12545 WO {w['msdyn_name']}")
        for c in L.q(f"incidents?$select=incidentid,lam_caseid,statecode&$filter=_lam_asset_value eq {a12}"):
            if c.get("lam_caseid") == "SR-5301":
                if c.get("statecode") == 0:
                    try:
                        api.call("POST", "CloseIncident", {"IncidentResolution": {"subject": "Retired from the 5.3 run: replaced by the live MyLam request",
                                                                                  "incidentid@odata.bind": f"/incidents({c['incidentid']})"},
                                                           "Status": 5}, solution=False)
                    except RuntimeError as ex:
                        L._failed("resolve SR-5301", ex)
                continue
            for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
                delete("lam_integrationlogs", g["lam_integrationlogid"], "12545 case log")
            delete("incidents", c["incidentid"], f"12545 case {c.get('lam_caseid')}")
            print(f"  deleted 12545 case {c.get('lam_caseid')}")

    # ---------------- seed: service history / similar work (K-10, UC5.2-14/35): two closed turbo-pump WOs
    hist = [("34511", "21345", "2025-11-18", "PM4 turbo pump replaced (excess vibration, bearing wear); KB-2002 followed; 2 h vibration soak in spec. "
             "Cobot lift COBOT-01. Engineer ENG-KM."),
            ("34512", "64567", "2026-04-07", "PM2 turbo pump replaced after vibration alarm; mounting dampers replaced; KB-2002 + KB-2003 cobot lift. "
             "Engineer ENG-AS.")]
    wot = L.find("msdyn_workordertypes", "msdyn_workordertypeid", "msdyn_name", "Corrective Maintenance")
    for wo, eq, day, summ in hist:
        aid = ctx["asset"].get(eq) or L.find("msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", eq)
        a = api.call("GET", f"msdyn_customerassets({aid})?$select=_msdyn_account_value,_msdyn_functionallocation_value", solution=False) if aid else {}
        acc = a.get("_msdyn_account_value")
        pl = L.q(f"msdyn_agreements?$select=_msdyn_pricelist_value&$filter=_msdyn_serviceaccount_value eq {acc}&$top=1") if acc else []
        body = {"msdyn_name": wo, "msdyn_workordersummary": summ, "lam_procedureref": "KB-2002", "msdyn_timefrompromised": f"{day}T01:00:00Z",
                "msdyn_instructions": f"Historical work order (service history) {day}", "msdyn_workordertype@odata.bind": f"/msdyn_workordertypes({wot})"}
        L.bind(body, t, "msdyn_primaryincidenttype", "msdyn_incidenttypes",
               L.find("msdyn_incidenttypes", "msdyn_incidenttypeid", "msdyn_name", "Corrective Maintenance"))
        L.bind(body, t, "msdyn_serviceaccount", "accounts", acc)
        L.bind(body, t, "msdyn_billingaccount", "accounts", acc)
        L.bind(body, t, "msdyn_pricelist", "pricelevels", pl[0]["_msdyn_pricelist_value"] if pl else ctx.get("pricelist"))
        L.bind(body, t, "msdyn_customerasset", "msdyn_customerassets", aid)
        L.bind(body, t, "msdyn_functionallocation", "msdyn_functionallocations", a.get("_msdyn_functionallocation_value"))
        wid = L.upsert(f"WO {wo} (history)", t, "msdyn_workorders", "msdyn_workorderid", "msdyn_name", wo, body)
        st = api.call("GET", f"msdyn_workorders({wid})?$select=msdyn_systemstatus", solution=False).get("msdyn_systemstatus") if wid else None
        if wid and st != WO_SYS["Closed"]:
            L.soft_patch(f"WO {wo} completed", "msdyn_workorders", wid, {"msdyn_systemstatus": WO_SYS["Completed"]})
            L.soft_patch(f"WO {wo} closed", "msdyn_workorders", wid, {"msdyn_systemstatus": WO_SYS["Closed"], "lam_lamstatus": 520000001})

    # ---------------- seed: ENG-MK is on a certification course 2027-03-04..06 (UC5.1-15: a 7-day slip of the 97325 install collides with it)
    mk = L.find("bookableresources", "bookableresourceid", "lam_resourcekey", "ENG-MK")
    if mk:
        L.upsert_where("ENG-MK certification course booking", "bookableresourcebookings", "bookableresourcebookingid",
                       f"name eq 'ENG-MK Akara BX L3 certification course' and _resource_value eq {mk}",
                       {"name": "ENG-MK Akara BX L3 certification course", "starttime": "2027-03-04T00:00:00Z", "endtime": "2027-03-06T10:00:00Z",
                        "duration": 3480, "Resource@odata.bind": f"/bookableresources({mk})",
                        "BookingStatus@odata.bind": f"/bookingstatuses({L.find('bookingstatuses', 'bookingstatusid', 'name', 'Scheduled')})"})

    # ---------------- seed: Fab 3 (Customer 3) site badge for the 97325 install crew (ENG-JA, ENG-MK) and the substitute ENG-AS, so the
    # task-slip re-plan's only crew conflict is ENG-MK's course and Resolve conflicts finds an eligible substitute (UC5.1-17 / ST-03)
    cid = S.characteristic(L, ctx, "Badge-Fab 3 (Customer 3)", 2)
    for k in ("ENG-JA", "ENG-MK", "ENG-AS"):
        rid = L.find("bookableresources", "bookableresourceid", "lam_resourcekey", k)
        if rid and cid:
            L.upsert_where(f"{k} Badge-Fab 3 (Customer 3)", "bookableresourcecharacteristics", "bookableresourcecharacteristicid",
                           f"_resource_value eq {rid} and _characteristic_value eq {cid}",
                           {"name": f"{k} - Badge-Fab 3 (Customer 3)", "Resource@odata.bind": f"/bookableresources({rid})",
                            "Characteristic@odata.bind": f"/characteristics({cid})"})
