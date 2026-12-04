"""POC gap package "portal" (MyLam customer portal): portal users + demo reset of everything the portal created.
Run by load_seed.py --only gaps. Idempotent: deletes MyLam cases/orders/emails/POs/logs and re-enables the demo portal users."""
import json
import os

PT_SIG = "Created on MyLam portal"
PORTAL_USERS = ["jane.smith@customer.example", "mei.chen@customer1.example", "raj.patel@customer1.example", "lin.wu@customer1.example",
                "jonas.weber@customer3.example"]


def load(L, ctx):
    print("MyLam portal reset + portal users")
    api = L.api

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            if "404" not in str(ex) and "Does Not Exist" not in str(ex):
                L._failed(f"delete {label}", ex)

    def drop_case(cid, label):
        for o in L.q(f"salesorders?$select=salesorderid,name&$filter=_lam_case_value eq {cid}"):
            for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
                delete("lam_shipments", s["lam_shipmentid"], "portal shipment")
            delete("salesorders", o["salesorderid"], f"portal order {o['name']}")
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_servicerequest_value eq {cid}"):
            unlink_wo(w["msdyn_workorderid"], w["msdyn_name"])
        for es, pk, col in (("lam_integrationlogs", "lam_integrationlogid", "_lam_incident_value"),
                            ("lam_agentactions", "lam_agentactionid", "_lam_incident_value"),
                            ("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value")):
            for x in L.q(f"{es}?$select={pk}&$filter={col} eq {cid}"):
                delete(es, x[pk], f"{label} {es}")
        delete("incidents", cid, label)
        print(f"  deleted {label}")

    def unlink_wo(wid, name):
        try:
            api.call("DELETE", f"msdyn_workorders({wid})/{L.nav('msdyn_workorder', 'msdyn_servicerequest')}/$ref", solution=False)
            print(f"  WO {name}: portal visibility case unlinked")
        except RuntimeError as ex:
            if "404" not in str(ex):
                print(f"  warn unlink WO {name}: {str(ex)[:160]}")

    # Spares orders placed on the portal: inbound email MYL-8xxx -> Spares Intake case/order
    for e in L.q("emails?$select=activityid,lam_expectedclassification,_regardingobjectid_value&$filter=startswith(lam_expectedclassification,'MYL-')"):
        if e.get("_regardingobjectid_value"):
            c = L.q(f"incidents?$select=incidentid,lam_caseid&$filter=incidentid eq {e['_regardingobjectid_value']}")
            if c:
                drop_case(c[0]["incidentid"], f"portal spares case {c[0]['lam_caseid']}")
        delete("emails", e["activityid"], "portal email")
        print(f"  deleted portal email {e['lam_expectedclassification'][:9]}")
    # Service requests / follow-install / assistant cases MYL-7xxx (dropping a case also unlinks any WO it was following)
    for c in L.q("incidents?$select=incidentid,lam_caseid&$filter=startswith(lam_caseid,'MYL-')"):
        drop_case(c["incidentid"], f"portal case {c['lam_caseid']}")
    # POs submitted on the portal (header-only) + their PO Intake logs / Order Manager tasks
    pdoc = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "seed", "po_documents.json")
    seed_pos = {str(p.get("po")) for p in json.load(open(pdoc, encoding="utf-8"))} if os.path.exists(pdoc) else set()
    for b in L.q("lam_bookings?$select=lam_bookingid,lam_ponumber&$filter=contains(lam_poextract,'submitted on MyLam')"):
        if b.get("lam_ponumber") in seed_pos:
            continue
        for es, pk, col in (("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
                            ("tasks", "activityid", "_regardingobjectid_value"), ("lam_agentactions", "lam_agentactionid", "_lam_booking_value")):
            try:
                rows = L.q(f"{es}?$select={pk}&$filter={col} eq {b['lam_bookingid']}")
            except RuntimeError:
                rows = []
            for x in rows:
                delete(es, x[pk], f"portal PO {es}")
        delete("lam_bookings", b["lam_bookingid"], f"portal PO {b['lam_ponumber']}")
        print(f"  deleted portal PO {b['lam_ponumber']}")
    # Portal-only logs and assistant actions
    for g in L.q("lam_integrationlogs?$select=lam_integrationlogid&$filter=lam_operation eq 'PortalOrder' or lam_operation eq 'PortalRequest'"
                 " or lam_operation eq 'PortalVisibility'"):
        delete("lam_integrationlogs", g["lam_integrationlogid"], "portal log")
    for a in L.q("lam_agentactions?$select=lam_agentactionid&$filter=startswith(lam_regardingref,'MyLam ')"):
        delete("lam_agentactions", a["lam_agentactionid"], "MyLam assistant action")
    # Portal users (Power Pages contact identity): demo contacts can sign in to MyLam
    for em in PORTAL_USERS:
        cid = L.find("contacts", "contactid", "emailaddress1", em)
        if cid:
            L.soft_patch(f"portal user {em}", "contacts", cid, {"adx_identity_logonenabled": True, "adx_identity_username": em,
                                                                "adx_identity_emailaddress1confirmed": True,
                                                                "adx_identity_lastsuccessfullogin": None})
            L.ok += 1
            print(f"  portal user {em}")
        else:
            print(f"  warn portal user {em}: contact not found")
