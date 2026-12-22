"""Seed for package `cross` (POC non-functionals, scenes C.1 and C.3). Runs in reset step `gaps`; idempotent.

C.1  Record shares for the restricted demo persona (application user "Riley Chen (Restricted Sales persona)"): Customer 1 APAC Ltd.
     (100245) and its contacts / opportunities / quotes / orders / cases, plus every knowledge article that is NOT export-controlled
     and not restricted to another customer. Everything else (Customer 2/3, export-controlled KB) stays invisible to the persona.
C.3  A dedicated spares case + Spares-Intake-style order (synthetic, "DRILL-9503") that the Command Center failure drill sends to
     SAP. Reset puts it back to "not yet in SAP" and removes the shipments / acknowledgment drafts of the previous run.
"""
PERSONA_APPID = "e6c2fbf3-1eb5-47cf-b83b-6eb247033002"
ACCOUNT_MDM = "100245"
DRILL_CASE = "DRILL-9503"
SPARES_SIG = "Created by Spares Intake Agent"
DRILL_DESC = f"{SPARES_SIG}: C.3 integration failure drill (synthetic)"
DRILL_PART = "716-23455-021"
SHIPTO_PARTNER = "300145"
BUYER_EMAIL_NAME = "Mei Chen"


def _grant(L, entity, rid, uid, mask="ReadAccess"):
    L.api.call("POST", "GrantAccess", {
        "Target": {"@odata.type": f"Microsoft.Dynamics.CRM.{entity}", f"{entity}id": rid},
        "PrincipalAccess": {"Principal": {"@odata.type": "Microsoft.Dynamics.CRM.systemuser", "systemuserid": uid}, "AccessMask": mask}},
        solution=False)


def shares(L, acct):
    u = L.q(f"systemusers?$select=systemuserid&$filter=applicationid eq {PERSONA_APPID}")
    if not u:
        print("  persona not provisioned (run provision/gap_cross.py --only security); shares skipped")
        return
    uid, n = u[0]["systemuserid"], 0
    _grant(L, "account", acct, uid, "ReadAccess, AppendToAccess")
    n += 1
    for es, ent, flt in [("contacts", "contact", f"_parentcustomerid_value eq {acct}"),
                         ("opportunities", "opportunity", f"_parentaccountid_value eq {acct}"),
                         ("quotes", "quote", f"_customerid_value eq {acct}"),
                         ("salesorders", "salesorder", f"_customerid_value eq {acct}"),
                         ("incidents", "incident", f"_customerid_value eq {acct}")]:
        for r in L.q(f"{es}?$select={ent}id&$filter={flt}"):
            _grant(L, ent, r[f"{ent}id"], uid)
            n += 1
    for a in L.q("knowledgearticles?$select=knowledgearticleid,lam_accessrestriction,_lam_restrictedaccount_value&$filter=lam_articleid ne null"):
        acc = a.get("lam_accessrestriction")
        if acc == 520000002 or (acc == 520000001 and a.get("_lam_restrictedaccount_value") != acct):
            try:
                L.api.call("POST", "RevokeAccess", {"Target": {"@odata.type": "Microsoft.Dynamics.CRM.knowledgearticle", "knowledgearticleid": a["knowledgearticleid"]},
                                                    "Revokee": {"@odata.type": "Microsoft.Dynamics.CRM.systemuser", "systemuserid": uid}}, solution=False)
            except Exception as e:  # noqa: BLE001 - nothing to revoke
                print("  revoke skipped:", str(e)[:120])
            continue
        _grant(L, "knowledgearticle", a["knowledgearticleid"], uid)
        n += 1
    print(f"  shared {n} record(s) with the restricted persona")


def drill(L, acct):
    fl = L.q(f"msdyn_functionallocations?$select=msdyn_functionallocationid&$filter=lam_partnerid eq '{SHIPTO_PARTNER}'&$top=1")
    p = L.q(f"products?$select=productid,_defaultuomid_value,price&$filter=productnumber eq '{DRILL_PART}'&$top=1")
    pl = [{"_pricelevelid_value": r["pricelevelid"], "_transactioncurrencyid_value": r["_transactioncurrencyid_value"]}
          for r in L.q("pricelevels?$select=pricelevelid,_transactioncurrencyid_value&$filter=name eq 'Lam Demo Price List'&$top=1")] or \
        L.q(f"salesorders?$select=_pricelevelid_value,_transactioncurrencyid_value&$filter=_customerid_value eq {acct} and _pricelevelid_value ne null&$top=1")
    buyer = L.q(f"contacts?$select=contactid&$filter=fullname eq '{BUYER_EMAIL_NAME}' and _parentcustomerid_value eq {acct}&$top=1") or \
        L.q(f"contacts?$select=contactid&$filter=_parentcustomerid_value eq {acct}&$top=1")
    if not (fl and p and pl):
        print("  drill prerequisites missing (ship-to / part / price list); drill not seeded")
        return
    cid = L.upsert(f"case {DRILL_CASE}", "incident", "incidents", "incidentid", "lam_caseid", DRILL_CASE, {
        "lam_caseid": DRILL_CASE, "ticketnumber": DRILL_CASE, "title": f"Spares order: {DRILL_PART} x2 to {SHIPTO_PARTNER} (SAP outage drill, synthetic)",
        "lam_casetype": 520000000, "lam_urgency": 520000002, "statuscode": 1,
        "description": "Synthetic case for the C.3 integration failure drill: the spares order is validated and waits for SAP. "
                       "The Command Center arms a simulated SAP 503 outage, the call retries and is held, then the presenter retries it.",
        "customerid_account@odata.bind": f"/accounts({acct})",
        "primarycontactid@odata.bind": f"/contacts({buyer[0]['contactid']})" if buyer else None})
    if not cid:
        return
    L.api.call("PATCH", f"incidents({cid})", {"lam_sapsoid": None, "lam_commitdate": None, "statuscode": 1}, solution=False)
    so = {"name": f"Spares order (pending SAP) - case {DRILL_CASE}", "lam_ordertype": 520000004, "lam_orderstatus": 520000000,
          "lam_channel": 520000000, "lam_urgency": 520000002, "lam_customerpo": "PO-DRILL-9503", "description": DRILL_DESC,
          "customerid_account@odata.bind": f"/accounts({acct})", "pricelevelid@odata.bind": f"/pricelevels({pl[0]['_pricelevelid_value']})",
          "transactioncurrencyid@odata.bind": f"/transactioncurrencies({pl[0]['_transactioncurrencyid_value']})",
          "lam_case@odata.bind": f"/incidents({cid})", "lam_shipto@odata.bind": f"/msdyn_functionallocations({fl[0]['msdyn_functionallocationid']})",
          "lam_buyer@odata.bind": f"/contacts({buyer[0]['contactid']})" if buyer else None}
    sid = L.upsert_where("drill spares order", "salesorders", "salesorderid", f"description eq '{DRILL_DESC}'", so)
    if not sid:
        return
    L.api.call("PATCH", f"salesorders({sid})", {"lam_sapsoid": None, "lam_releaseddate": None}, solution=False)
    line = {"lineitemnumber": 10, "quantity": 2, "ispriceoverridden": True, "priceperunit": p[0].get("price") or 2000, "lam_pricesource": 520000003,
            "lam_linestatus": 520000001, "lam_commitdate": None, "lam_entitlementresult": "List price (synthetic drill)"}
    ln = L.q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {sid}&$top=1")
    if ln:
        L.api.call("PATCH", f"salesorderdetails({ln[0]['salesorderdetailid']})", line, solution=False)
    else:
        L.api.call("POST", "salesorderdetails", {**{k: v for k, v in line.items() if v is not None},
                                                 "salesorderid@odata.bind": f"/salesorders({sid})", "productid@odata.bind": f"/products({p[0]['productid']})",
                                                 "uomid@odata.bind": f"/uoms({p[0]['_defaultuomid_value']})"}, solution=False)
    for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {sid}"):
        L.api.call("DELETE", f"lam_shipments({s['lam_shipmentid']})", solution=False)
    for e in L.q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and statecode eq 0"):
        L.api.call("DELETE", f"emails({e['activityid']})", solution=False)
    print(f"  drill case {DRILL_CASE} + order ready (not yet in SAP)")


def load(L, ctx):
    acct = L.find("accounts", "accountid", "lam_mdmid", ACCOUNT_MDM)
    if not acct:
        print("  account 100245 missing; cross seed skipped")
        return
    drill(L, acct)
    shares(L, acct)
