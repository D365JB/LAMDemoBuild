"""Seed for package `offline` (POC 9.1 / 9.3 / 9.7, scenes 5.14 offline engineer and 5.15 sync conflict). Runs in reset step `gaps`; idempotent.

WO 34590 is the designated offline record (synthetic): install follow-up on tool 54645 at Customer 1 APAC Fab 1 (cleanroom bay, no Wi-Fi),
booked to Joseph Aurore today so it lands in the "Lam Field Engineer - Offline Profile" work package (provision/gap_offline.py).
Reset removes everything the offline client synced (products used, notes, time, KB feedback, sync logs), restores the WO fields and the
three service tasks, re-dates the booking to today and puts KB-2003 back to v2 (the 5.15 stale-content case publishes v3 while offline).
"""
import datetime as dt

WO = "34590"
SRC_WO = "34536"
OFF_TAG = "[Offline]"
SUMMARY = ("Follow-up verification visit after release of 54645 (Kiyo GX): RF match check and software configuration per KB-2001 rev 7, "
           "step 6.2. Fab 1 cleanroom bay has no Wi-Fi - work package downloaded before entry.")
INSTRUCTIONS = ("Work offline in the cleanroom bay: complete the three tasks, record parts used from the trunk, capture a photo and the customer "
                "signature, and leave procedure feedback. Procedures KB-2001 and KB-2003 are attached as PDFs.")
TASKS = [("10 Verify RF match network per KB-2001 step 6.2", 60), ("20 Load tool software configuration, record version", 45),
         ("30 Customer walk-down and sign-off", 30)]
PART = "716-98900-001"
TRUNK_PARTS = (PART, "716-23455-021")  # the engineer uses both offline; keep >=2 of each in the trunk
WAREHOUSE = "TW-FSL Taipei - ENG-JA trunk"
KB3 = "KB-2003"
KB3_DESC = "KB-2003 v2 | source Contentful"
NATIVE_USER = "jbowen@HSOUSCloud.com"


def load(L, ctx):
    print("offline package (WO 34590)")
    api = L.api

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            if "404" not in str(ex) and "Does Not Exist" not in str(ex):
                L._failed(f"delete {label}", ex)

    src = L.q(f"msdyn_workorders?$filter=msdyn_name eq '{SRC_WO}'&$top=1")
    if not src:
        print(f"  WO {SRC_WO} missing; offline WO not seeded")
        return
    s = src[0]

    def b(nav, es, attr):
        v = s.get(f"_{attr}_value")
        return {f"{nav}@odata.bind": f"/{es}({v})"} if v else {}

    body = {"msdyn_name": WO, "msdyn_systemstatus": 690970001, "msdyn_workordersummary": SUMMARY,
            "msdyn_instructions": INSTRUCTIONS,
            "lam_procedureref": "KB-2001", "lam_signoffrequired": True, "lam_customersignoff": 520000001, "lam_otherexpenses": 0,
            "lam_billingbasis": s.get("lam_billingbasis"), "msdyn_address1": s.get("msdyn_address1"), "msdyn_city": s.get("msdyn_city"),
            "msdyn_country": s.get("msdyn_country"), "msdyn_latitude": s.get("msdyn_latitude"), "msdyn_longitude": s.get("msdyn_longitude")}
    for nav, es, attr in [("msdyn_serviceaccount", "accounts", "msdyn_serviceaccount"), ("msdyn_billingaccount", "accounts", "msdyn_billingaccount"),
                          ("msdyn_pricelist", "pricelevels", "msdyn_pricelist"), ("transactioncurrencyid", "transactioncurrencies", "transactioncurrencyid"),
                          ("msdyn_workordertype", "msdyn_workordertypes", "msdyn_workordertype"),
                          ("msdyn_FunctionalLocation", "msdyn_functionallocations", "msdyn_functionallocation"),
                          ("msdyn_customerasset", "msdyn_customerassets", "msdyn_customerasset"), ("lam_entitlement", "entitlements", "lam_entitlement")]:
        body.update(b(nav, es, attr))
    wid = L.find("msdyn_workorders", "msdyn_workorderid", "msdyn_name", WO)
    if wid:
        # what the offline client created last run
        for es, pk, flt in [("msdyn_workorderproducts", "msdyn_workorderproductid", f"_msdyn_workorder_value eq {wid}"),
                            ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid", f"_msdyn_workorder_value eq {wid}"),
                            ("msdyn_timeentries", "msdyn_timeentryid", f"_msdyn_workorder_value eq {wid}"),
                            ("annotations", "annotationid", f"_objectid_value eq {wid} and not startswith(subject,'Procedure:')"),
                            ("feedback", "feedbackid", f"_lam_workorder_value eq {wid}"),
                            ("lam_integrationlogs", "lam_integrationlogid", f"_lam_workorder_value eq {wid}")]:
            for x in L.q(f"{es}?$select={pk}&$filter={flt}"):
                delete(es, x[pk], f"34590 {es}")
        # the device checked in last run (booking In Progress drives WO In Progress): put the booking back first
        sch0 = L.find("bookingstatuses", "bookingstatusid", "name", "Scheduled")
        for bk in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid,_bookingstatus_value,msdyn_actualarrivaltime&$filter=_msdyn_workorder_value eq {wid}"):
            if bk.get("msdyn_actualarrivaltime"):
                L.soft_patch("34590 booking arrival cleared", "bookableresourcebookings", bk["bookableresourcebookingid"], {"msdyn_actualarrivaltime": None})
            if sch0 and bk.get("_bookingstatus_value") != sch0:
                L.soft_patch("34590 booking back to Scheduled", "bookableresourcebookings", bk["bookableresourcebookingid"],
                             {"BookingStatus@odata.bind": f"/bookingstatuses({sch0})", "msdyn_actualarrivaltime": None})
        L.soft_patch("34590 status", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970001})
    for f in L.q(f"feedback?$select=feedbackid&$filter=startswith(title,'{OFF_TAG}')"):
        delete("feedback", f["feedbackid"], "offline KB feedback")
    if not wid and s.get("_msdyn_primaryincidenttype_value"):
        body.update(b("msdyn_primaryincidenttype", "msdyn_incidenttypes", "msdyn_primaryincidenttype"))
    wid = L.upsert(f"WO {WO}", "msdyn_workorder", "msdyn_workorders", "msdyn_workorderid", "msdyn_name", WO, body)
    if not wid:
        return
    # incident type may have generated tasks/products on create: keep the seed deterministic
    for es, pk in (("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid"), ("msdyn_workorderproducts", "msdyn_workorderproductid")):
        for x in L.q(f"{es}?$select={pk}&$filter=_msdyn_workorder_value eq {wid}"):
            delete(es, x[pk], f"34590 generated {es}")
    tt = L.find("msdyn_servicetasktypes", "msdyn_servicetasktypeid", "msdyn_name", "Install Step")
    asset = s.get("_msdyn_customerasset_value")
    for i, (name, mins) in enumerate(TASKS):
        t = {"msdyn_name": name, "msdyn_lineorder": i + 1, "msdyn_estimatedduration": mins, "msdyn_percentcomplete": 0,
             "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"}
        if tt:
            t["msdyn_tasktype@odata.bind"] = f"/msdyn_servicetasktypes({tt})"
        if asset:
            t["msdyn_customerasset@odata.bind"] = f"/msdyn_customerassets({asset})"
        try:
            api.call("POST", "msdyn_workorderservicetasks", t, solution=False)
        except RuntimeError as ex:
            L._failed(f"34590 task {name[:2]}", ex)
    p = L.q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{PART}'&$top=1")
    wh = L.find("msdyn_warehouses", "msdyn_warehouseid", "msdyn_name", WAREHOUSE)
    if not wh:
        try:
            api.call("POST", "msdyn_warehouses", {"msdyn_name": WAREHOUSE,
                         "msdyn_description": "Synthetic demo stock: Joseph Aurore trunk stock, Taiwan field stocking location"}, solution=False)
            wh = L.find("msdyn_warehouses", "msdyn_warehouseid", "msdyn_name", WAREHOUSE)
        except RuntimeError as ex:
            L._failed("34590 warehouse", ex)
    if p:
        try:
            api.call("POST", "msdyn_workorderproducts", {
                **({"msdyn_warehouse@odata.bind": f"/msdyn_warehouses({wh})"} if wh else {}),
                "msdyn_name": PART, "msdyn_estimatequantity": 1, "msdyn_linestatus": 690970000, "msdyn_description": "Install kit component (estimated)",
                "msdyn_product@odata.bind": f"/products({p[0]['productid']})", "msdyn_unit@odata.bind": f"/uoms({p[0]['_defaultuomid_value']})",
                "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"}, solution=False)
        except RuntimeError as ex:
            L._failed("34590 estimated product", ex)
    # Keep >=2 on hand in the trunk warehouse so marking parts Used on the mobile app raises no stock warning.
    for pn in TRUNK_PARTS if wh else ():
        tp = p if pn == PART else L.q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{pn}'&$top=1")
        if not tp:
            continue
        inv = L.q(f"msdyn_productinventories?$select=msdyn_qtyonhand&$filter=_msdyn_warehouse_value eq {wh} and _msdyn_product_value eq {tp[0]['productid']}")
        need = 2 - ((inv[0]["msdyn_qtyonhand"] if inv else 0) or 0)
        if need > 0:
            try:
                api.call("POST", "msdyn_inventoryadjustments", {"msdyn_description": f"Demo stock top-up (ENG-JA trunk) {pn}",
                             "msdyn_warehouse@odata.bind": f"/msdyn_warehouses({wh})"}, solution=False)
                adj = L.q(f"msdyn_inventoryadjustments?$select=msdyn_inventoryadjustmentid&$filter=_msdyn_warehouse_value eq {wh}&$orderby=createdon desc&$top=1")[0]["msdyn_inventoryadjustmentid"]
                api.call("POST", "msdyn_inventoryadjustmentproducts", {"msdyn_quantity": need,
                         "msdyn_inventoryadjustment@odata.bind": f"/msdyn_inventoryadjustments({adj})",
                         "msdyn_product@odata.bind": f"/products({tp[0]['productid']})", "msdyn_unit@odata.bind": f"/uoms({tp[0]['_defaultuomid_value']})"}, solution=False)
            except RuntimeError as ex:
                L._failed(f"34590 trunk stock top-up {pn}", ex)
    # booking: Joseph Aurore, today 08:00-18:00 Taipei (00:00-10:00 UTC), Scheduled
    res = L.find("bookableresources", "bookableresourceid", "name", "Joseph Aurore")
    sched = L.find("bookingstatuses", "bookingstatusid", "name", "Scheduled")
    day = dt.datetime.now(dt.timezone.utc).date().isoformat()
    for bk in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid,name&$filter=_msdyn_workorder_value eq {wid}"):
        if bk["name"] not in (f"{WO} Offline ENG-JA", f"{WO} Native ENG-JA"):
            delete("bookableresourcebookings", bk["bookableresourcebookingid"], "34590 extra booking")
    if res and sched:
        L.upsert_where(f"{WO} booking", "bookableresourcebookings", "bookableresourcebookingid",
                       f"name eq '{WO} Offline ENG-JA' and _msdyn_workorder_value eq {wid}",
                       {"name": f"{WO} Offline ENG-JA", "starttime": f"{day}T00:00:00Z", "endtime": f"{day}T10:00:00Z", "bookingtype": 1, "msdyn_actualarrivaltime": None,
                        "Resource@odata.bind": f"/bookableresources({res})", "BookingStatus@odata.bind": f"/bookingstatuses({sched})",
                        "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"})
    # Native Field Service mobile app (scenes 5.14/5.15 native shots): the signed-in presenter needs a User-type resource with the same booking.
    usr = L.q(f"systemusers?$select=systemuserid&$filter=domainname eq '{NATIVE_USER}'&$top=1")
    if usr and sched:
        uid = usr[0]["systemuserid"]
        nres = L.q(f"bookableresources?$select=bookableresourceid&$filter=_userid_value eq {uid} and resourcetype eq 3&$top=1")
        if nres:
            nrid = nres[0]["bookableresourceid"]
        else:
            try:
                api.call("POST", "bookableresources", {"name": "Joseph Aurore (FS mobile - presenter device)", "resourcetype": 3,
                                                        "UserId@odata.bind": f"/systemusers({uid})"}, solution=False)
            except RuntimeError as ex:
                L._failed("native resource", ex)
            nres = L.q(f"bookableresources?$select=bookableresourceid&$filter=_userid_value eq {uid} and resourcetype eq 3&$top=1")
            nrid = nres[0]["bookableresourceid"] if nres else None
        if nrid:
            L.upsert_where(f"{WO} native booking", "bookableresourcebookings", "bookableresourcebookingid",
                           f"name eq '{WO} Native ENG-JA' and _msdyn_workorder_value eq {wid}",
                           {"name": f"{WO} Native ENG-JA", "starttime": f"{day}T13:00:00Z", "endtime": f"{day}T23:00:00Z", "bookingtype": 1,
                            "msdyn_actualarrivaltime": None, "Resource@odata.bind": f"/bookableresources({nrid})",
                            "BookingStatus@odata.bind": f"/bookingstatuses({sched})", "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"})
    L.soft_patch("34590 fields", "msdyn_workorders", wid, {"msdyn_workordersummary": SUMMARY, "msdyn_instructions": INSTRUCTIONS,
                                                          "lam_customersignoff": 520000001, "lam_otherexpenses": 0, "msdyn_systemstatus": 690970001})
    kb = L.q(f"knowledgearticles?$select=knowledgearticleid,description&$filter=lam_articleid eq '{KB3}' and statecode eq 3&$top=1")
    if kb and kb[0].get("description") != KB3_DESC:
        L.soft_patch("KB-2003 back to v2", "knowledgearticles", kb[0]["knowledgearticleid"], {"description": KB3_DESC})
    print(f"  WO {WO} ready: 3 tasks, 1 estimated part, booking {day} Joseph Aurore; KB-2003 at v2")
