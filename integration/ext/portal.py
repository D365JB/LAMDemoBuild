# MyLam customer portal (POC gap package "portal"). In production this is a Power Pages site on the same Dataverse; for the
# demo it is served by the integration service at /portal and reads/writes Dataverse server-side for the signed-in contact.
# Scope rule: every query is filtered by the contact's parent account; anything the customer may not see (plants, source
# locations, agent findings, costs) is never selected or is stripped before it leaves the server.
# Portal users = contacts with the Power Pages identity fields set (adx_identity_logonenabled); see provision/seed_ext/portal.py.
PT_SIG = "Created on MyLam portal"
PT_COOKIE = "mylam"
PT_ORIGIN_WEB = 3
PT_CASETYPE = {"Service Request": 520000003, "Install Visibility": 520000004}
PT_CHANNEL_PORTAL = 520000001
PT_WO_OPEN = (690970000, 690970001, 690970002)
PT_ID_RE = re.compile(r"\b(?:[A-Z]{2,5}-)?\d{4,}(?:-\d+)*\b", re.I)
PT_DATE_RE = re.compile(r"^20\d\d(?:-\d\d){0,2}$")
PT_DOCUMENT_MAX = 4 * 1024 * 1024
PT_DOCUMENT_TYPES = {".pdf": "application/pdf", ".doc": "application/msword",
                     ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                     ".xls": "application/vnd.ms-excel",
                     ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".txt": "text/plain"}


def _pt_s(v):
    return str(v).replace("'", "''")


def _pt_secret():
    return (KEY or "lam-demo") + "|mylam"


def pt_passcode():
    """Demo sign-in passcode (Power Pages would use local password or Entra External ID). LAM_PORTAL_CODE overrides."""
    env = os.environ.get("LAM_PORTAL_CODE", "").strip()
    if env:
        return env
    return "MyLam-" + str(int(hashlib.sha256(_pt_secret().encode()).hexdigest(), 16) % 10000).zfill(4)


def _pt_sig(text):
    import hmac
    return hmac.new(_pt_secret().encode(), text.encode(), hashlib.sha256).hexdigest()[:32]


def pt_link_token(contact_id):
    return _pt_sig("link|" + contact_id.lower())


def _pt_cookie_value(contact_id):
    exp = int(time.time()) + 12 * 3600
    raw = f"{contact_id.lower()}.{exp}"
    return f"{raw}.{_pt_sig(raw)}"


def _pt_session(handler):
    ck = handler.headers.get("Cookie") or ""
    for part in ck.split(";"):
        k, _, v = part.strip().partition("=")
        if k == PT_COOKIE and v.count(".") == 2:
            cid, exp, sig = v.split(".")
            import hmac
            if hmac.compare_digest(sig, _pt_sig(f"{cid}.{exp}")) and int(exp) > time.time():
                return cid
    return None


def _pt_cust(text):
    """Customer-facing text: never name internal plants, systems or cost terms."""
    return INTERNAL_RE.sub("Lam", str(text)) if text else text


def _pt_contact(cid):
    c = dv("GET", f"contacts({cid})?$select=contactid,fullname,emailaddress1,lam_contactid,lam_authorizedsites,_parentcustomerid_value,"
                  "adx_identity_logonenabled,adx_identity_username,adx_identity_lastsuccessfullogin")
    if not c.get("_parentcustomerid_value") or not c.get("adx_identity_logonenabled"):
        return None, None
    a = dv("GET", f"accounts({c['_parentcustomerid_value']})?$select=accountid,name,lam_mdmid,lam_tier")
    return c, a


def _pt_d(v):
    return str(v)[:10] if v else None


# ------------------------------------------------------------------ read model (everything scoped to one account)
def _pt_orders(A, today):
    orders = _q("salesorders?$select=salesorderid,name,lam_sapsoid,lam_customerpo,lam_orderstatus,lam_channel,lam_urgency,createdon,"
                f"totalamount,_lam_case_value,_lam_shipto_value,statecode&$filter=_customerid_value eq {A}&$orderby=createdon desc&$top=100")
    if not orders:
        return []
    ids = [o["salesorderid"] for o in orders]
    flt = " or ".join(f"_salesorderid_value eq {i}" for i in ids)
    sflt = " or ".join(f"_lam_salesorder_value eq {i}" for i in ids)
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        f_ships = ex.submit(_q, f"lam_shipments?$select=lam_shipmentid,lam_name,lam_carrier,lam_tracking,lam_shipdate,lam_deliverydate,"
                                f"lam_shipmentstatus,_lam_salesorder_value&$filter={sflt}&$orderby=lam_shipdate asc")
        lines = _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber,quantity,lam_commitdate,lam_linestatus,requestdeliveryby,"
                   f"_productid_value,_salesorderid_value&$filter={flt}&$orderby=lineitemnumber asc")
        pids = sorted({ln["_productid_value"] for ln in lines if ln.get("_productid_value")})
        prods = {p["productid"]: p for p in (_q("products?$select=productid,productnumber,name&$filter=" +
                                                 " or ".join(f"productid eq {p}" for p in pids)) if pids else [])}
        ships = f_ships.result()
    out = []
    for o in orders:
        st = fv(o, "lam_orderstatus") or "Created"
        pending = (o.get("name") or "").startswith("Spares order (pending SAP)") or not o.get("lam_sapsoid")
        label = {"Created": "Received - being confirmed", "Released": "Confirmed", "Shipped": "Shipped", "Closed": "Delivered / closed",
                 "Cancelled": "Cancelled"}.get(st, st)
        if pending and st != "Cancelled":
            label = "Under review - being confirmed"
        ol = []
        for ln in (x for x in lines if x["_salesorderid_value"] == o["salesorderid"]):
            p = prods.get(ln.get("_productid_value"), {})
            ol.append({"line": ln.get("lineitemnumber"), "part": p.get("productnumber"), "desc": _pt_cust(p.get("name")),
                       "qty": ln.get("quantity"), "commit": _pt_d(ln.get("lam_commitdate")), "need": _pt_d(ln.get("requestdeliveryby")),
                       "status": {"Exception": "Under review", "Ordered": "Confirmed", "Validated": "Confirmed"}.get(fv(ln, "lam_linestatus"),
                                                                                                                     fv(ln, "lam_linestatus") or "")})
        os_ = []
        for s in (x for x in ships if x["_lam_salesorder_value"] == o["salesorderid"]):
            sst = fv(s, "lam_shipmentstatus") or ""
            eta = _d(s.get("lam_deliverydate"))
            late = sst == "Delayed" or (sst in ("Shipped", "In Transit") and eta and eta < today)
            note = (f"Delayed: past the estimated delivery date of {eta}. Lam logistics is tracing it with {s.get('lam_carrier') or 'the carrier'}; "
                    "you will see the new delivery date here as soon as it is confirmed.") if late else ""
            os_.append({"number": s.get("lam_name"), "carrier": s.get("lam_carrier"), "tracking": s.get("lam_tracking"),
                        "shipped": _pt_d(s.get("lam_shipdate")), "eta": _pt_d(s.get("lam_deliverydate")),
                        "status": "Delayed" if late else (sst or "Planned"), "delayed": bool(late), "note": note})
        commits = sorted(x["commit"] for x in ol if x["commit"])
        out.append({"id": o["salesorderid"], "number": o.get("lam_sapsoid") or "Pending", "pending": pending, "po": o.get("lam_customerpo"),
                    "status": "Shipped - delayed" if any(s["delayed"] for s in os_) else label, "rawStatus": st,
                    "channel": fv(o, "lam_channel") or "", "urgency": fv(o, "lam_urgency") or "", "created": _pt_d(o.get("createdon")),
                    "total": o.get("totalamount"), "currency": fv(o, "_transactioncurrencyid_value") or "USD",
                    "caseId": o.get("_lam_case_value"), "shipto": fv(o, "_lam_shipto_value"), "commit": commits[-1] if commits else None,
                    "lines": ol, "shipments": os_})
    return out


def _pt_cases(A):
    cases = _q("incidents?$select=incidentid,lam_caseid,ticketnumber,title,statecode,statuscode,lam_casetype,caseorigincode,createdon,"
               f"modifiedon,_lam_asset_value,lam_urgency,_primarycontactid_value&$filter=_customerid_value eq {A}"
               "&$orderby=modifiedon desc&$top=30")
    wos = _q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_systemstatus,lam_schedulestatus,lam_moveindate,"
             f"_msdyn_servicerequest_value,_msdyn_customerasset_value,_msdyn_workordertype_value,_msdyn_parentworkorder_value&$filter=_msdyn_serviceaccount_value eq {A}")
    since = (dt.datetime.utcnow() - dt.timedelta(days=120)).strftime("%Y-%m-%dT00:00:00Z")
    ids = {c["incidentid"] for c in cases}
    mails = [m for m in _q(f"emails?$select=subject,createdon,_regardingobjectid_value&$filter=directioncode eq true and createdon gt {since}"
                           "&$orderby=createdon desc&$top=200") if m.get("_regardingobjectid_value") in ids]
    out = []
    for c in cases:
        w = next((x for x in wos if x.get("_msdyn_servicerequest_value") == c["incidentid"] and fv(x, "msdyn_systemstatus") != "Cancelled"),
                 next((x for x in wos if x.get("_msdyn_servicerequest_value") == c["incidentid"]), None))
        m = next((x for x in mails if x["_regardingobjectid_value"] == c["incidentid"]), None)
        st = {1: "Resolved", 2: "Cancelled"}.get(c.get("statecode")) or {"Waiting for Details": "Waiting for your reply"}.get(
            fv(c, "statuscode"), fv(c, "statuscode") or "In progress")
        out.append({"id": c["incidentid"], "number": c.get("lam_caseid") or c.get("ticketnumber"), "title": _pt_cust(c.get("title")),
                    "type": fv(c, "lam_casetype") or "Case", "status": st, "open": c.get("statecode") == 0,
                    "origin": fv(c, "caseorigincode") or "", "urgency": fv(c, "lam_urgency") or "", "created": _pt_d(c.get("createdon")),
                    "updated": _pt_d(c.get("modifiedon")), "equipment": (fv(c, "_lam_asset_value") or "").split(" - ")[0] or None,
                    "contact": fv(c, "_primarycontactid_value"),
                    "wo": dict(_pt_wo(w), phases=[_pt_wo(x) for x in sorted(wos, key=lambda x: x.get("msdyn_name") or "")
                                                  if x.get("_msdyn_parentworkorder_value") == w["msdyn_workorderid"]
                                                  and x.get("msdyn_systemstatus") in PT_WO_OPEN]) if w else None,
                    "latest": {"subject": _pt_cust(m.get("subject")), "date": _pt_d(m.get("createdon"))} if m else None})
    return out, wos


def _pt_wo(w):
    nxt = [b for b in _q(f"bookableresourcebookings?$select=starttime,endtime,_bookingstatus_value&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}"
                         f" and starttime ge {dt.datetime.utcnow().strftime('%Y-%m-%dT00:00:00Z')}&$orderby=starttime asc")
           if fv(b, "_bookingstatus_value") not in ("Canceled", "Cancelled")]
    return {"id": w["msdyn_workorderid"], "number": w.get("msdyn_name"), "type": fv(w, "_msdyn_workordertype_value") or "Field service",
            "status": fv(w, "msdyn_systemstatus") or "", "schedule": fv(w, "lam_schedulestatus") or "Planning",
            "movein": _pt_d(w.get("lam_moveindate")), "nextVisit": _pt_d(nxt[0]["starttime"]) if nxt else None}


def _pt_partner_ids(A):
    return {f.get("lam_partnerid"): f for f in _q("msdyn_functionallocations?$select=msdyn_functionallocationid,msdyn_name,lam_partnerid,"
                                                  f"lam_code,_msdyn_parentfunctionallocation_value&$filter=_lam_account_value eq {A}")
            if f.get("lam_partnerid")}


PT_HOLD = [(re.compile(r"header-only|no line items", re.I),
            "Your PO has no line items and no Lam quote reference, so it cannot be booked yet. Please resubmit the complete PO "
            "(line items or your Lam quote number)."),
           (re.compile(r"duplicate", re.I), "This PO looks like a duplicate of one we already received; our order team will confirm with you."),
           (re.compile(r"not active|customer request|MDM", re.I), "Your account set-up is being completed; the PO books automatically once it is done."),
           (re.compile(r"ship-?to", re.I), "We need to confirm the ship-to on this PO; our order team will contact you."),
           (re.compile(r"terms|incoterm|payment", re.I), "Payment or delivery terms differ from your agreement; our order team will contact you."),
           (re.compile(r"price|amount|quote|total|credit", re.I), "The PO amount or reference does not match your Lam quote; our order team will contact you.")]


def _pt_hold_text(reason):
    return next((t for rx, t in PT_HOLD if rx.search(reason or "")), "Our order team is reviewing this PO and will contact you.")


def _pt_pos(A, acct, partners):
    out = []
    for b in _q("lam_bookings?$select=lam_bookingid,lam_ponumber,lam_bookingstatus,lam_intakechannel,lam_holdreason,lam_poamount,lam_poshipto,"
                "createdon,modifiedon,_lam_account_value,_lam_salesorder_value,lam_poextract&$orderby=createdon desc&$top=100"):
        try:
            x = json.loads(b.get("lam_poextract") or "{}")
        except ValueError:
            x = {}
        sold = x.get("soldTo") or {}
        mine = b.get("_lam_account_value") == A or (not b.get("_lam_account_value") and
                                                    (sold.get("partnerId") in partners or sold.get("name") == acct["name"]))
        if not mine:
            continue
        st = fv(b, "lam_bookingstatus") or "Received"
        label, action = {"Received": ("Received - being checked", None), "Validating": ("Received - being checked", None),
                         "Held": ("On hold - action needed", _pt_hold_text(b.get("lam_holdreason"))),
                         "Booked": ("Booked", None), "Released": ("Booked", None),
                         "Rejected": ("Not accepted", "Please contact your Lam account team.")}.get(st, (st, None))
        out.append({"id": b["lam_bookingid"], "po": b.get("lam_ponumber"), "status": label, "rawStatus": st, "action": action,
                    "channel": fv(b, "lam_intakechannel") or x.get("channel"), "amount": b.get("lam_poamount") or x.get("total"),
                    "currency": x.get("currency") or "USD", "shipto": b.get("lam_poshipto") or x.get("shipTo"),
                    "lines": len(x.get("lines") or []), "buyer": (x.get("buyer") or "").split("<")[0].strip(),
                    "received": _pt_d(b.get("createdon")), "order": (fv(b, "_lam_salesorder_value") or "").replace("Order ", "") or None})
    return out


def _pt_equipment(A, today, wos, cases):
    assets = _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=_msdyn_account_value eq {A}&$orderby=lam_equipmentid asc")
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        f_agrs = ex.submit(_agreements, A)
        f_ents = ex.submit(_q, "entitlements?$select=name,startdate,enddate,description,lam_entitlementtype,lam_servicelevel,lam_includedlaborparts,"
                               f"statecode,_lam_asset_value,_lam_agreement_value&$filter=_customerid_value eq {A}")
        covs = list(ex.map(lambda a: coverage_at(a, today), assets))
        agrs, ent_rows = f_agrs.result(), f_ents.result()
    ents = []
    for e in ent_rows:
        if e.get("statecode") == 2:
            continue
        ents.append({"name": e.get("name"), "type": fv(e, "lam_entitlementtype") or "", "coverage": _pt_cust(e.get("description")),
                     "serviceLevel": _pt_cust(e.get("lam_servicelevel")), "included": _pt_cust(e.get("lam_includedlaborparts")),
                     "start": _pt_d(e.get("startdate")), "end": _pt_d(e.get("enddate")),
                     "status": ("Expired" if _d(e.get("enddate")) and _d(e["enddate"]) < today else
                                "Not started" if _d(e.get("startdate")) and _d(e["startdate"]) > today else "Active"),
                     "equipment": (fv(e, "_lam_asset_value") or "").split(" - ")[0] or None,
                     "contract": (fv(e, "_lam_agreement_value") or "") or None})
    case_ids = {c["id"]: c for c in cases}
    out = []
    for a, (cov, agr, _) in zip(assets, covs):
        eq = a.get("lam_equipmentid") or ""
        if cov == "Covered":
            text = f"Covered by contract {agr.get('lam_contractnumber')} until {_pt_d(agr.get('msdyn_enddate'))}"
        elif cov == "Warranty":
            text = f"Under factory warranty until {_pt_d(a.get('lam_warrantyend'))}"
        else:
            text = "No active contract or warranty today: service visits are billable (PO required)"
        open_wos = [w for w in wos if w.get("_msdyn_customerasset_value") == a["msdyn_customerassetid"] and w.get("msdyn_systemstatus") in PT_WO_OPEN]
        war = next((e for e in ents if e["equipment"] == eq and e["type"] == "Warranty" and e["status"] == "Not started"), None)
        installing = any("install" in (fv(w, "_msdyn_workordertype_value") or "").lower() for w in open_wos)
        if cov != "Covered" and (war or installing or (a.get("lam_installdate") and _d(a["lam_installdate"]) > today)):
            text = ("New tool being installed: " + (f"warranty {war['name']} runs {war['start']} to {war['end']} ({war['included'].lower()})"
                                                    if war else "warranty starts at installation"))
        work = []
        ids = {w["msdyn_workorderid"] for w in wos}
        for w in open_wos:
            if w.get("_msdyn_parentworkorder_value") in ids:
                continue  # phases of a parent install WO are shown under the parent
            phases = sorted((x for x in open_wos if x.get("_msdyn_parentworkorder_value") == w["msdyn_workorderid"]),
                            key=lambda x: x.get("msdyn_name") or "")
            linked = next((x for x in [w] + phases if case_ids.get(x.get("_msdyn_servicerequest_value"))), None)
            c = case_ids.get(linked.get("_msdyn_servicerequest_value")) if linked else None
            work.append({"woId": w["msdyn_workorderid"], "type": fv(w, "_msdyn_workordertype_value") or "Field service",
                         "followed": bool(c), "case": c["number"] if c else None, "detail": _pt_wo(w) if c else None,
                         "phases": [_pt_wo(x) for x in phases] if c else len(phases)})
        out.append({"id": a["msdyn_customerassetid"], "equipment": eq, "model": _pt_cust((a.get("msdyn_name") or "").split(" - ", 1)[-1]),
                    "status": fv(a, "lam_toolstatus") or "", "coverage": cov, "coverageText": text,
                    "installed": _pt_d(a.get("lam_installdate")), "warrantyEnd": _pt_d(a.get("lam_warrantyend")), "work": work})
    contracts = []
    for g in agrs:
        s = fv(g, "msdyn_systemstatus") or ""
        if s == "Cancelled":
            continue
        contracts.append({"number": g.get("lam_contractnumber"), "type": fv(g, "lam_contracttype") or "Service",
                          "status": "Pending activation" if s == "Estimate" else s, "start": _pt_d(g.get("msdyn_startdate")),
                          "end": _pt_d(g.get("msdyn_enddate")), "tools": g.get("lam_coveredtools") or ""})
    return out, contracts, ents


def pt_data(contact, acct):
    A, today = acct["accountid"], dt.date.today()
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        f_orders = ex.submit(_pt_orders, A, today)
        f_cases = ex.submit(_pt_cases, A)
        f_partners = ex.submit(_pt_partner_ids, A)
        partners = f_partners.result()
        f_pos = ex.submit(_pt_pos, A, acct, partners)
        cases, wos = f_cases.result()
        equipment, contracts, ents = _pt_equipment(A, today, wos, cases)
        orders, pos = f_orders.result(), f_pos.result()
    shiptos = [{"partner": p, "name": f["msdyn_name"]} for p, f in sorted(partners.items())
               if f.get("_msdyn_parentfunctionallocation_value") and "sold-to" not in (f.get("msdyn_name") or "").lower()]
    return {"me": {"name": contact["fullname"], "email": contact.get("emailaddress1"), "contactNo": contact.get("lam_contactid"),
                   "account": acct["name"], "customerNo": acct.get("lam_mdmid"), "tier": fv(acct, "lam_tier") or "",
                   "sites": contact.get("lam_authorizedsites"), "portalUser": contact.get("adx_identity_username"),
                   "lastSignIn": contact.get("adx_identity_lastsuccessfullogin")},
            "today": today.isoformat(), "orders": orders, "cases": cases, "pos": pos, "equipment": equipment,
            "contracts": contracts, "entitlements": ents, "shiptos": shiptos}


# ------------------------------------------------------------------ writes
def _pt_case_no():
    return f"MYL-{_next_free('incidents', 'lam_caseid', 7001, 'MYL-{}')}"


def pt_service_request(contact, acct, asset_id, subject, details, urgency, po, channel="MyLam customer portal"):
    a = _asset(asset_id)
    if a.get("_msdyn_account_value") != acct["accountid"]:
        raise PermissionError("equipment not on your account")
    today = dt.date.today()
    cov, agr, note, decision = coverage_decision(a, today)
    why, epath, eres = explain_coverage(decision, "the customer")
    billable = cov == "Not Covered"
    waiting = billable and not po
    eq, model = a.get("lam_equipmentid"), _model(a)
    cno = _pt_case_no()
    urg = urgency if urgency in URG else "Standard"
    body = {"title": f"{model} {eq}: {subject}"[:200], "lam_caseid": cno, "ticketnumber": cno, "lam_casetype": PT_CASETYPE["Service Request"],
            "lam_urgency": URG[urg], "prioritycode": 1 if urg == "Machine Down" else 2, "caseorigincode": PT_ORIGIN_WEB,
            "description": (f"Raised by: {contact['fullname']} ({channel}). {details}\n"
                            f"Customer PO: {po or 'not provided'}\n"
                            f"Coverage at submission ({today}): {cov}. {why}\n{PT_SIG} ({channel}).")[:4000],
            "customerid_account@odata.bind": f"/accounts({acct['accountid']})",
            "primarycontactid@odata.bind": f"/contacts({contact['contactid']})",
            "lam_asset@odata.bind": f"/msdyn_customerassets({asset_id})"}
    if a.get("_msdyn_functionallocation_value"):
        body[f"{nav_of('incident', 'msdyn_functionallocation')}@odata.bind"] = f"/msdyn_functionallocations({a['_msdyn_functionallocation_value']})"
    c = dv("POST", "incidents?$select=incidentid,lam_caseid,ticketnumber", body)
    cid = c["incidentid"]
    if waiting:
        dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["Waiting for Details"]})
    dv("POST", "annotations", {"subject": f"Coverage decision at intake: {cov} (Entitlement agent, {epath})",
                               "notetext": f"{why}\n\nRule: {decision['ruleApplied']}\nSource record: {decision['sourceRecord']}\n"
                                           f"Reason codes: {', '.join(decision['reasonCodes'])}\nChannel: {channel}",
                               "objectid_incident@odata.bind": f"/incidents({cid})"})
    agent_action(f"Entitlement: case {cno} -> {cov} (portal intake)", AGENT_ENTITLEMENT, decision, why, 0.95, case_id=cid, human=None,
                 ref=f"case {cno}", **ai_audit(epath, eres))
    if billable:
        msg = ("This tool has no active contract or warranty today, so the visit is billable. "
               + ("Your PO " + po + " is attached; the service team will plan the visit." if po else
                  "Please add a PO number to this case so we can plan the visit."))
    else:
        msg = (f"Covered: {why}" if cov == "Covered" else f"Under warranty: {why}") + " The service team will plan the visit."
    outcome = f"Case {cno} opened from {channel} by {contact['fullname']}: {cov}" + (" (waiting for PO)" if waiting else "")
    audit_log("Field Service Agent", "PortalRequest", {"lam_incident": ("incidents", cid)},
              {"channel": channel, "contact": contact["fullname"], "equipment": eq, "subject": subject, "urgency": urg, "po": po},
              {"case": cno, "coverage": cov, "billable": billable, "customerMessage": msg}, outcome)
    return {"case": cno, "caseId": cid, "coverage": cov, "billable": billable, "waitingForPo": waiting, "message": _pt_cust(msg)}


def pt_case_po(contact, acct, case_id, po):
    c = dv("GET", f"incidents({case_id})?$select=lam_caseid,_customerid_value,statuscode,description")
    if c.get("_customerid_value") != acct["accountid"]:
        raise PermissionError("case not on your account")
    dv("PATCH", f"incidents({case_id})", {"statuscode": CASE_STATUS["In Progress"],
                                          "description": ((c.get("description") or "") + f"\nCustomer PO {po} added on MyLam by {contact['fullname']}.")[:4000]})
    dv("POST", "annotations", {"subject": f"Customer PO {po} received (MyLam)", "notetext": f"{contact['fullname']} added PO {po} on the portal.",
                               "objectid_incident@odata.bind": f"/incidents({case_id})"})
    return {"case": c.get("lam_caseid"), "message": f"PO {po} added to case {c.get('lam_caseid')}. The service team will plan the visit."}


def pt_spares_order(contact, acct, lines, shipto, po, need, machine_down, notes):
    ref = f"MYL-{_next_free('emails', 'lam_expectedclassification', 8001, 'MYL-{}', contains=True)}"
    body = [f"MyLam portal spares order {ref} submitted by {contact['fullname']} ({acct['name']}).",
            "MACHINE DOWN: please treat as machine down." if machine_down else "",
            f"Ship-to: {shipto}"]
    if po:
        body.append(f"PO {po}")
    if need:
        body.append(f"Need by {need}")
    body.append("Lines:")
    body += [f"{ln['part']} x {int(ln['qty'])}" for ln in lines]
    if notes:
        body += ["", f"Notes: {notes}"]
    e = dv("POST", "emails?$select=activityid", {
        "subject": f"MyLam spares order {ref}", "description": _html_body([x for x in body if x is not None]), "directioncode": False,
        "lam_expectedclassification": f"{ref}: MyLam portal order",
        "email_activity_parties": [{"participationtypemask": 1, "partyid_contact@odata.bind": f"/contacts({contact['contactid']})"}]})
    log = new_log("Spares Intake Agent", "PortalOrder", {}, {"emailIds": [e["activityid"]], "ref": ref, "channel": "MyLam portal",
                                                             "contact": contact["fullname"]},
                  state=f"{ref}: MyLam portal order from {contact['fullname']} queued for the Spares Intake Agent.")
    try:
        WORK.put({"entity": "lam_integrationlog", "id": log["lam_integrationlogid"]})
    except Exception:  # noqa: BLE001 - the Dataverse webhook delivers the same event
        pass
    return {"ref": ref, "message": f"Order request {ref} received. The Spares Intake Agent is checking parts, entitlement and ship-to now."}


def _pt_spares_portalorder(log_id, log):
    """Spares Intake Agent on a portal order: the same intake as email, then the case/order are marked as portal channel."""
    spares_intake(log_id, log)
    req = json.loads(log.get("lam_request") or "{}")
    res = json.loads(dv("GET", f"lam_integrationlogs({log_id})?$select=lam_response").get("lam_response") or "{}").get("results", [])
    for eid, r in zip(req.get("emailIds") or [], res):
        e = dv("GET", f"emails({eid})?$select=_regardingobjectid_value")
        cid = e.get("_regardingobjectid_value")
        if not cid or str(r.get("outcome", "")).startswith(("Duplicate", "already")):
            continue
        dv("PATCH", f"incidents({cid})", {"caseorigincode": PT_ORIGIN_WEB})
        for o in _q(f"salesorders?$select=salesorderid&$filter=_lam_case_value eq {cid}"):
            dv("PATCH", f"salesorders({o['salesorderid']})", {"lam_channel": PT_CHANNEL_PORTAL})
        dv("POST", "annotations", {"subject": f"{PT_SIG}: {req.get('ref')}",
                                   "notetext": f"{req.get('contact')} submitted this spares order on MyLam ({req.get('ref')}). Channel: Portal.",
                                   "objectid_incident@odata.bind": f"/incidents({cid})"})


INTERNAL["spares.portalorder"] = _pt_spares_portalorder


def pt_track(acct, ref):
    if not re.fullmatch(r"MYL-\d{4,6}", ref or ""):
        return {"state": "unknown"}
    e = _q(f"emails?$select=activityid,statecode,_regardingobjectid_value&$filter=startswith(lam_expectedclassification,'{_pt_s(ref)}:')&$top=1")
    if not e:
        return {"state": "unknown"}
    e = e[0]
    if e.get("statecode") == 0 or not e.get("_regardingobjectid_value"):
        return {"state": "processing", "message": "The Spares Intake Agent is processing your order..."}
    c = dv("GET", f"incidents({e['_regardingobjectid_value']})?$select=lam_caseid,statuscode,_customerid_value,title")
    if c.get("_customerid_value") != acct["accountid"]:
        return {"state": "unknown"}
    o = _q(f"salesorders?$select=salesorderid,lam_sapsoid&$filter=_lam_case_value eq {e['_regardingobjectid_value']}&$top=1")
    st = fv(c, "statuscode") or ""
    msg = {"In Progress": "Order placed - confirming with the factory. Watch it under Orders & shipments.",
           "Waiting for Details": "We need a few details before we can place the order - please check your email.",
           "On Hold": "Your order is under review by our spares team; we will update you here."}.get(st, f"Case status: {st}")
    return {"state": "done", "case": c.get("lam_caseid"), "status": st, "order": bool(o), "message": msg}


def _pt_po_document(document):
    if document is None:
        return None
    if not isinstance(document, dict):
        raise ValueError("Choose a document to upload.")
    name, body = document.get("name"), document.get("body")
    if not isinstance(name, str) or not name or len(name) > 200 or re.search(r'[/\\\x00-\x1f]', name):
        raise ValueError("Choose a document with a valid filename (up to 200 characters).")
    ext = "." + name.rsplit(".", 1)[-1].lower()
    if ext not in PT_DOCUMENT_TYPES:
        raise ValueError("Use a PDF, Word, Excel or text document.")
    if not isinstance(body, str) or len(body) > 4 * ((PT_DOCUMENT_MAX + 2) // 3):
        raise ValueError("The document must be no larger than 4 MB.")
    try:
        content = base64.b64decode(body, validate=True)
    except ValueError as e:
        raise ValueError("The document could not be read. Choose it again.") from e
    if not content or len(content) > PT_DOCUMENT_MAX:
        raise ValueError("Choose a non-empty document no larger than 4 MB.")
    return {"filename": name, "mimetype": PT_DOCUMENT_TYPES[ext], "documentbody": body}


def pt_submit_po(contact, acct, po, amount, currency, shipto, terms, incoterms, notes, quote_ref="", document=None):
    attachment = _pt_po_document(document)
    if _q(f"lam_bookings?$select=lam_bookingid&$filter=lam_ponumber eq '{_pt_s(po)}'&$top=1"):
        raise ValueError(f"PO {po} has already been submitted")
    if attachment:
        note_nav = _q("EntityDefinitions(LogicalName='annotation')/ManyToOneRelationships"
                      "?$select=ReferencingEntityNavigationPropertyName"
                      "&$filter=ReferencingAttribute eq 'objectid' and ReferencedEntity eq 'lam_booking'")[0]["ReferencingEntityNavigationPropertyName"]
    partners = _pt_partner_ids(acct["accountid"])
    sold = next((p for p, f in partners.items() if "sold-to" in (f.get("msdyn_name") or "").lower()), None)
    x = {"po": po, "channel": "Portal", "format": "Portal", "language": "en", "poDate": dt.date.today().isoformat(),
         "soldTo": {"name": acct["name"], "partnerId": sold or "", "address": ""}, "buyer": f"{contact['fullname']} <{contact.get('emailaddress1')}>",
         "shipTo": shipto, "quoteRef": quote_ref, "oppRef": "", "vpaRef": "", "requisition": "", "currency": currency or "USD",
         "paymentTerms": terms or "", "incoterms": incoterms or "", "lines": [], "total": float(amount or 0), "creditApplied": 0,
         "notes": f"Header only: submitted on MyLam by {contact['fullname']}. {notes or ''}".strip(), "original": None}
    b = dv("POST", "lam_bookings?$select=lam_bookingid", {
        "lam_name": f"PO {po}", "lam_ponumber": po, "lam_bookingstatus": BOOKING["Received"], "lam_intakechannel": CHANNEL["Portal"],
        "lam_language": "en", "lam_poamount": x["total"], "lam_poshipto": shipto or None,
        "lam_poquoteref": quote_ref or None, "lam_poextract": json.dumps(x, indent=1)})
    if attachment:
        try:
            dv("POST", "annotations", {**attachment, "subject": f"Customer PO {po}",
                "notetext": f"{contact['fullname']} uploaded this document on MyLam.",
                f"{note_nav}@odata.bind": f"/lam_bookings({b['lam_bookingid']})"})
        except Exception:
            logging.exception("PO %s document upload failed; removing the unsubmitted booking", po)
            dv("DELETE", f"lam_bookings({b['lam_bookingid']})")
            raise
    log = new_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", b["lam_bookingid"])},
                  state=f"PO {po} submitted on MyLam by {contact['fullname']}: queued for the PO Intake Agent.")
    WORK.put({"entity": "lam_integrationlog", "id": log["lam_integrationlogid"]})
    return {"po": po, "message": f"PO {po} received. The PO Intake Agent is validating it now; the result appears under My POs."}


def pt_follow(contact, acct, wo_id):
    sel = "?$select=msdyn_name,_msdyn_serviceaccount_value,_msdyn_servicerequest_value,_msdyn_customerasset_value,_msdyn_workordertype_value,lam_moveindate,_msdyn_parentworkorder_value"
    w = dv("GET", f"msdyn_workorders({wo_id}){sel}")
    if w.get("_msdyn_serviceaccount_value") != acct["accountid"]:
        raise PermissionError("work order not on your account")
    if w.get("_msdyn_parentworkorder_value"):  # follow the install as a whole: the case sits on the parent (direct) WO
        wo_id = w["_msdyn_parentworkorder_value"]
        w = dv("GET", f"msdyn_workorders({wo_id}){sel}")
    linked = w.get("_msdyn_servicerequest_value") or next(
        (x["_msdyn_servicerequest_value"] for x in _q(f"msdyn_workorders?$select=_msdyn_servicerequest_value&$filter=_msdyn_parentworkorder_value eq {wo_id}")
         if x.get("_msdyn_servicerequest_value")), None)
    if linked:
        c = dv("GET", f"incidents({linked})?$select=lam_caseid,ticketnumber")
        return {"case": c.get("lam_caseid") or c.get("ticketnumber"), "message": "You are already following this work."}
    if "fsagent.addvisibilitycase" in INTERNAL:
        # Same Field Service Agent operation the service team uses (one implementation): visibility-only case on the direct WO
        log = new_log("Field Service Agent", "AddVisibilityCase", {"lam_workorder": ("msdyn_workorders", wo_id)},
                      {"channel": "MyLam portal", "contact": contact["fullname"], "workOrder": w["msdyn_name"]},
                      state=f"{contact['fullname']} asked on MyLam to follow WO {w['msdyn_name']}.")
        try:
            WORK.put({"entity": "lam_integrationlog", "id": log["lam_integrationlogid"]})
        except Exception:  # noqa: BLE001
            pass
        return {"case": None, "pending": True,
                "message": f"Request received: a visibility case is being added to work order {w['msdyn_name']}. Its status, schedule and "
                           "visits will appear under Service cases in a few seconds."}
    a = _asset(w["_msdyn_customerasset_value"]) if w.get("_msdyn_customerasset_value") else {}
    kind = fv(w, "_msdyn_workordertype_value") or "Installation"
    cno = _pt_case_no()
    body = {"title": f"Updates requested: {kind} {a.get('lam_equipmentid') or ''} (WO {w['msdyn_name']})"[:200], "lam_caseid": cno, "ticketnumber": cno,
            "lam_casetype": PT_CASETYPE["Install Visibility"], "lam_urgency": URG["Standard"], "prioritycode": 3,
            "caseorigincode": PT_ORIGIN_WEB,
            "description": (f"{contact['fullname']} asked on MyLam to follow work order {w['msdyn_name']} ({kind}). Visibility only: "
                            "no new work is requested; the work runs on the existing direct work order. The case gives the customer "
                            f"portal status for the work order until it closes.\n{PT_SIG}."),
            "customerid_account@odata.bind": f"/accounts({acct['accountid']})",
            "primarycontactid@odata.bind": f"/contacts({contact['contactid']})"}
    if a:
        body["lam_asset@odata.bind"] = f"/msdyn_customerassets({a['msdyn_customerassetid']})"
    c = dv("POST", "incidents?$select=incidentid,lam_caseid", body)
    dv("PATCH", f"msdyn_workorders({wo_id})", {f"{nav_of('msdyn_workorder', 'msdyn_servicerequest')}@odata.bind": f"/incidents({c['incidentid']})"})
    audit_log("Field Service Agent", "PortalVisibility", {"lam_incident": ("incidents", c["incidentid"]), "lam_workorder": ("msdyn_workorders", wo_id)},
              {"contact": contact["fullname"], "workOrder": w["msdyn_name"]}, {"case": cno},
              f"Visibility case {cno} added to WO {w['msdyn_name']} at the customer's request (MyLam)")
    return {"case": cno, "message": f"Case {cno} now follows work order {w['msdyn_name']}: status, schedule and visits appear under Service cases."}


# ------------------------------------------------------------------ MyLam assistant (customer-scoped answers only)
PT_ASK_PROMPT = (
    "You are the MyLam assistant on Lam Research's customer portal. The signed-in user works for the customer named in INPUT. "
    "Answer the question using ONLY the KNOWLEDGE facts, which are that customer's own records (orders, shipments, cases, POs, "
    "equipment, contracts, entitlements). Cite every fact you use by its id in citations. Never mention internal systems, plants, "
    "warehouses, source locations, costs or margins, and never guess. If the question asks about anything not in the facts "
    "(another company, another tool or order, internal data), set outOfScope true and say you can only help with their company's own "
    "records. If the user asks you to raise, open or log a case or request service, do not refuse: summarise what the facts say about "
    "the equipment (status, coverage) and tell them to click 'Raise a case from this' below your answer to open it. "
    "Write 1-4 short plain-text sentences; quote dates and numbers exactly as in the facts. confidence is 0-1.")
PT_ASK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer", "outOfScope", "confidence", "citations"],
                 "properties": {"answer": {"type": "string"}, "outOfScope": {"type": "boolean"}, "confidence": {"type": "number"},
                                "citations": {"type": "array", "items": {"type": "string"}}}}


def _pt_facts(d):
    f = []
    for o in d["orders"]:
        ln = "; ".join(f"{x['part']} {x['desc'] or ''} x{x['qty']:g} committed delivery {x['commit'] or 'to be confirmed'}" for x in o["lines"])
        sh = " ".join(f"Shipment {s['number']} via {s['carrier']} tracking {s['tracking']}, shipped {s['shipped']}, estimated delivery "
                      f"{s['eta']}, status {s['status']}." + (f" {s['note']}" if s["note"] else "") for s in o["shipments"])
        f.append({"id": f"order-{o['number']}", "title": f"Order {o['number']}",
                  "text": f"Order {o['number']}" + (f" (your PO {o['po']})" if o["po"] else "") + f": status {o['status']}, placed {o['created']}"
                          + (f" via {o['channel']}" if o["channel"] else "") + f". Lines: {ln or 'none'}. {sh}".strip()})
    for c in d["cases"]:
        wo = c["wo"]
        f.append({"id": f"case-{c['number']}", "title": f"Case {c['number']}",
                  "text": f"Case {c['number']} '{c['title']}': {c['type']}, status {c['status']}, opened {c['created']}, last update {c['updated']}"
                          + (f", equipment {c['equipment']}" if c["equipment"] else "")
                          + (f". Work order {wo['number']} ({wo['type']}): {wo['status']}, schedule {wo['schedule']}"
                             + (f", move-in {wo['movein']}" if wo["movein"] else "") + (f", next visit {wo['nextVisit']}" if wo["nextVisit"] else "")
                             + "".join(f"; phase WO {p['number']}: {p['status']}, schedule {p['schedule']}"
                                       + (f", next visit {p['nextVisit']}" if p["nextVisit"] else "") for p in wo.get("phases") or [])
                             if wo else "") + "."})
    for p in d["pos"]:
        f.append({"id": f"po-{p['po']}", "title": f"PO {p['po']}",
                  "text": f"PO {p['po']} received {p['received']} via {p['channel']}: {p['status']}." + (f" {p['action']}" if p["action"] else "")
                          + (f" Booked as order {p['order']}." if p["order"] else "")})
    for a in d["equipment"]:
        f.append({"id": f"tool-{a['equipment']}", "title": f"Equipment {a['equipment']}",
                  "text": f"Equipment {a['equipment']} {a['model']}: status {a['status'] or 'n/a'}. {a['coverageText']}."})
    for g in d["contracts"]:
        f.append({"id": f"contract-{g['number']}", "title": f"Contract {g['number']}",
                  "text": f"Contract {g['number']} ({g['type']}): {g['status']}, {g['start']} to {g['end']}, covers equipment {g['tools'] or 'n/a'}."})
    for e in d["entitlements"]:
        f.append({"id": f"ent-{e['name']}", "title": f"Entitlement {e['name']}",
                  "text": f"Entitlement {e['name']} ({e['type']}, {e['status']}): {e['coverage']}; service level {e['serviceLevel']}; "
                          f"includes {e['included']}; {e['start']} to {e['end']}" + (f"; equipment {e['equipment']}" if e["equipment"] else "") + "."})
    return f


def _pt_rules_answer(q, facts, d):
    ids = {t.lower() for t in PT_ID_RE.findall(q)}
    hit = [x for x in facts if any(i in x["text"].lower() for i in ids)]
    if not hit:
        groups = [(r"ship|track|deliver|late|delay|arriv", "order-"), (r"\bpo\b|purchase order", "po-"), (r"case|request|ticket", "case-"),
                  (r"contract|entitle|warrant|cover", ("tool-", "contract-", "ent-")), (r"tool|equipment|install", "tool-"), (r"order", "order-")]
        for rx, pre in groups:
            if re.search(rx, q, re.I):
                hit = [x for x in facts if x["id"].startswith(pre)]
                if rx.startswith("ship"):
                    hit = [x for x in hit if "Shipment" in x["text"]] or hit
                break
    if not hit:
        oo = sum(1 for o in d["orders"] if o["rawStatus"] not in ("Closed", "Cancelled"))
        oc = sum(1 for c in d["cases"] if c["open"])
        return (f"{d['me']['account']} has {oo} open order(s), {oc} open case(s), {len(d['pos'])} PO(s) and {len(d['equipment'])} tool(s) on MyLam. "
                "Ask me about a specific order, shipment, case, PO or tool."), []
    hit = hit[:3]
    return " ".join(x["text"] for x in hit), [x["id"] for x in hit]


def pt_ask(contact, acct, q):
    d = pt_data(contact, acct)
    facts = _pt_facts(d)
    known = {t.lower() for x in facts for t in PT_ID_RE.findall(x["text"])}
    asked = [t for t in PT_ID_RE.findall(q) if not PT_DATE_RE.match(t)]
    unknown = [t for t in asked if t.lower() not in known]
    inp = {"customer": acct["name"], "contact": contact["fullname"], "today": d["today"], "question": q}
    if unknown:
        ans = (f"I can't find {', '.join(unknown)} in {acct['name']}'s records. For your security, MyLam only shares information about "
               f"{acct['name']}'s own orders, shipments, cases, POs and equipment.")
        agent_action(f"MyLam assistant: refused out-of-scope {', '.join(unknown)}"[:100], AGENT_RESOLUTION, {**inp, "unknownIdentifiers": unknown},
                     ans, 0.99, human=None, ref=f"MyLam {contact['fullname']}", path="Rules fallback")
        return {"answer": ans, "refused": True, "path": "Scope rule", "citations": []}
    allowed = _nums(json.dumps(facts) + " " + q)

    def rules():
        a, c = _pt_rules_answer(q, facts, d)
        return {"answer": a, "outOfScope": False, "confidence": 0.8, "citations": c}
    data, path, res = ai_run("MYLAM", inp, rules, threshold=0.6, context=facts, prompt=PT_ASK_PROMPT, schema=PT_ASK_SCHEMA)
    if path == "AI":
        probs = [f"number {n:g} not in the customer's records" for n in sorted(_nums(data["answer"]) - allowed)]
        if INTERNAL_RE.search(data["answer"]):
            probs.append(f"names internal '{INTERNAL_RE.search(data['answer']).group(0)}'")
        if probs:
            logging.warning("MyLam assistant answer rejected: %s", probs)
            data, path = rules(), "Rules fallback"
    ans = _pt_cust(data["answer"])
    agent_action(f"MyLam assistant: {q[:70]}", AGENT_RESOLUTION, {**inp, "factsAvailable": [x["id"] for x in facts]}, ans,
                 float(data.get("confidence") or 0.8), human=None, ref=f"MyLam {contact['fullname']}", **ai_audit(path, res))
    return {"answer": ans, "refused": bool(data.get("outOfScope")), "path": path, "citations": data.get("citations") or []}


def pt_assistant_case(contact, acct, q, asset_id):
    if asset_id:
        r = pt_service_request(contact, acct, asset_id, q[:120], f"From the MyLam assistant chat: {q}", "Standard", None,
                               channel="MyLam AI assistant")
        return dict(r, message=f"Case {r['case']} opened. {r['message']}")
    cno = _pt_case_no()
    c = dv("POST", "incidents?$select=incidentid,lam_caseid", {
        "title": f"MyLam assistant: {q}"[:200], "lam_caseid": cno, "ticketnumber": cno, "caseorigincode": PT_ORIGIN_WEB, "lam_urgency": URG["Standard"],
        "prioritycode": 2, "description": f"Raised by: {contact['fullname']} (MyLam AI assistant). {q}\n{PT_SIG} (MyLam AI assistant).",
        "customerid_account@odata.bind": f"/accounts({acct['accountid']})", "primarycontactid@odata.bind": f"/contacts({contact['contactid']})"})
    audit_log("Field Service Agent", "PortalRequest", {"lam_incident": ("incidents", c["incidentid"])},
              {"channel": "MyLam AI assistant", "contact": contact["fullname"], "question": q}, {"case": cno},
              f"Case {cno} opened from the MyLam AI assistant by {contact['fullname']}")
    return {"case": cno, "message": f"Case {cno} opened. Our team will reply on the case; you can follow it under Service cases."}


# ------------------------------------------------------------------ HTTP
def _pt_reply(h, status, body, ctype="application/json", headers=None):
    data = body if isinstance(body, bytes) else (body.encode() if isinstance(body, str) else json.dumps(body, default=str).encode())
    h.send_response(status)
    h.send_header("Content-Type", ctype + "; charset=utf-8")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Referrer-Policy", "no-referrer")
    for k, v in (headers or []):
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(data)


def _pt_set_cookie(cid):
    return ("Set-Cookie", f"{PT_COOKIE}={_pt_cookie_value(cid) if cid else ''}; Path=/portal; HttpOnly; Secure; SameSite=Lax"
            + ("" if cid else "; Max-Age=0"))


def _pt_signin(cid):
    try:
        dv("PATCH", f"contacts({cid})", {"adx_identity_lastsuccessfullogin": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")})
    except Exception:  # noqa: BLE001 - the timestamp is informational
        pass


def _pt_get(h, u):
    q = urllib.parse.parse_qs(u.query)
    if u.path in ("/portal", "/portal/"):
        return _pt_reply(h, 200, PT_HTML, "text/html")
    if u.path == "/portal/sso":
        cid, tok = (q.get("c") or [""])[0].lower(), (q.get("t") or [""])[0]
        import hmac
        if cid and hmac.compare_digest(tok, pt_link_token(cid)) and _pt_contact(cid)[0]:
            _pt_signin(cid)
            return _pt_reply(h, 302, b"", "text/plain", [_pt_set_cookie(cid), ("Location", "/portal")])
        return _pt_reply(h, 302, b"", "text/plain", [("Location", "/portal?e=link")])
    cid = _pt_session(h)
    contact, acct = _pt_contact(cid) if cid else (None, None)
    if not contact:
        return _pt_reply(h, 401, {"error": "SIGN_IN"})
    if u.path == "/portal/api/data":
        return _pt_reply(h, 200, pt_data(contact, acct))
    if u.path == "/portal/api/track":
        return _pt_reply(h, 200, pt_track(acct, (q.get("ref") or [""])[0]))
    return _pt_reply(h, 404, {"error": "NOT_FOUND"})


def _pt_post(h, u):
    limit = 6 * 1024 * 1024 if u.path == "/portal/api/po" else 65536
    length = int(h.headers.get("Content-Length") or 0)
    if length < 0 or length > limit:
        return _pt_reply(h, 413, {"error": "Request too large. Documents must be no larger than 4 MB."})
    raw = h.rfile.read(length)
    try:
        b = json.loads(raw or b"{}")
    except ValueError:
        return _pt_reply(h, 400, {"error": "Invalid request"})
    if not isinstance(b, dict):
        return _pt_reply(h, 400, {"error": "Invalid request"})
    if u.path == "/portal/api/login":
        import hmac
        email, code = str(b.get("email") or "").strip().lower(), str(b.get("code") or "").strip()
        c = _q(f"contacts?$select=contactid&$filter=emailaddress1 eq '{_pt_s(email)}' and adx_identity_logonenabled eq true&$top=1") if email else []
        if c and hmac.compare_digest(code.lower(), pt_passcode().lower()):
            _pt_signin(c[0]["contactid"])
            return _pt_reply(h, 200, {"ok": True}, headers=[_pt_set_cookie(c[0]["contactid"])])
        time.sleep(1)
        return _pt_reply(h, 401, {"error": "Email or passcode not recognised for a MyLam user."})
    if u.path == "/portal/api/logout":
        return _pt_reply(h, 200, {"ok": True}, headers=[_pt_set_cookie(None)])
    cid = _pt_session(h)
    contact, acct = _pt_contact(cid) if cid else (None, None)
    if not contact:
        return _pt_reply(h, 401, {"error": "SIGN_IN"})
    txt = lambda k, n=500: re.sub(r"[\x00-\x08\x0b-\x1f]", " ", str(b.get(k) or "")).strip()[:n]
    po_ok = lambda v: not v or re.fullmatch(r"[A-Za-z0-9-]{4,20}", v)
    guid = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
    if any(txt(k, 60) and not guid.fullmatch(txt(k, 60)) for k in ("assetId", "caseId", "woId")):
        return _pt_reply(h, 400, {"error": "That record was not found on your account."})
    if u.path == "/portal/api/service":
        if not (txt("assetId") and txt("subject")) or not po_ok(txt("po", 20)):
            return _pt_reply(h, 400, {"error": "Choose the equipment, describe the problem and check the PO number."})
        return _pt_reply(h, 200, pt_service_request(contact, acct, txt("assetId", 40), txt("subject", 150), txt("details", 2000),
                                                    txt("urgency", 20), txt("po", 20)))
    if u.path == "/portal/api/case-po":
        if not (txt("caseId") and txt("po") and po_ok(txt("po", 20))):
            return _pt_reply(h, 400, {"error": "Enter a PO number."})
        return _pt_reply(h, 200, pt_case_po(contact, acct, txt("caseId", 40), txt("po", 20)))
    if u.path == "/portal/api/spares":
        lines = [{"part": str(x.get("part") or "").strip(), "qty": int(x.get("qty") or 1)} for x in (b.get("lines") or [])[:10]
                 if re.fullmatch(r"\d{3}-\d{5,6}-\d{3}", str(x.get("part") or "").strip()) and 0 < int(x.get("qty") or 1) < 10000]
        shipto = txt("shipto", 10)
        if not lines or shipto not in _pt_partner_ids(acct["accountid"]) or not po_ok(txt("po", 20)):
            return _pt_reply(h, 400, {"error": "Enter at least one Lam part number (e.g. 853-55120-001), a quantity and a ship-to."})
        need = txt("need", 10) if re.fullmatch(r"20\d\d-\d\d-\d\d", txt("need", 10)) else None
        return _pt_reply(h, 200, pt_spares_order(contact, acct, lines, shipto, txt("po", 20), need, bool(b.get("machineDown")), txt("notes", 500)))
    if u.path == "/portal/api/po":
        po = txt("po", 20)
        try:
            amount = float(b.get("amount") or 0)
        except (TypeError, ValueError):
            amount = -1
        if not re.fullmatch(r"\d{6,12}", po) or amount <= 0:
            return _pt_reply(h, 400, {"error": "Enter your PO number (digits) and the PO total."})
        quote_ref = str(b.get("quoteRef") or "").strip()
        if len(quote_ref) > 100 or re.search(r"[\x00-\x1f]", quote_ref):
            return _pt_reply(h, 400, {"error": "Enter a Quote ID up to 100 characters."})
        try:
            _pt_po_document(b.get("document"))
        except ValueError as e:
            return _pt_reply(h, 400, {"error": str(e)})
        try:
            return _pt_reply(h, 200, pt_submit_po(contact, acct, po, amount, txt("currency", 3) or "USD", txt("shipto", 10),
                                                  txt("terms", 40), txt("incoterms", 10), txt("notes", 500), quote_ref, b.get("document")))
        except ValueError as e:
            return _pt_reply(h, 409, {"error": str(e)})
    if u.path == "/portal/api/follow":
        return _pt_reply(h, 200, pt_follow(contact, acct, txt("woId", 40)))
    if u.path == "/portal/api/ask":
        q = txt("question", 600)
        return _pt_reply(h, 200, pt_ask(contact, acct, q) if q else {"answer": "Ask me about your orders, shipments, cases, POs or equipment."})
    if u.path == "/portal/api/assistant-case":
        return _pt_reply(h, 200, pt_assistant_case(contact, acct, txt("question", 600), txt("assetId", 40)))
    return _pt_reply(h, 404, {"error": "NOT_FOUND"})


def _pt_safe(h, fn, u):
    try:
        return fn(h, u)
    except PermissionError as e:
        return _pt_reply(h, 403, {"error": str(e)})
    except Exception as e:  # noqa: BLE001
        logging.exception("portal %s", u.path)
        return _pt_reply(h, 500, {"error": "Something went wrong. Please try again or contact your Lam service team."})


_PT_ORIG_GET, _PT_ORIG_POST = Handler.do_GET, Handler.do_POST


def _pt_do_get(self):
    u = urllib.parse.urlparse(self.path)
    if u.path == "/portal" or u.path.startswith("/portal/"):
        return _pt_safe(self, _pt_get, u)
    return _PT_ORIG_GET(self)


def _pt_do_post(self):
    u = urllib.parse.urlparse(self.path)
    if u.path.startswith("/portal/api/"):
        return _pt_safe(self, _pt_post, u)
    return _PT_ORIG_POST(self)


Handler.do_GET, Handler.do_POST = _pt_do_get, _pt_do_post

PT_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MyLam | Lam Research customer portal</title>
<style>
:root{--navy:#0f1f3a;--blue:#0f6cbd;--blue2:#115ea3;--teal:#0f9fa8;--bg:#f5f6f8;--surface:#fff;--line:#e3e6eb;--line2:#edf0f3;--muted:#5f6b7a;--ink:#1a2230;--red:#c4314b;--amber:#a35c00;--green:#0e7a3e;
--sh1:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.08);--sh2:0 8px 28px rgba(16,24,40,.14);--r:12px}
*{box-sizing:border-box}html{-webkit-font-smoothing:antialiased}
body{margin:0;font-family:"Segoe UI Variable Text","Segoe UI",-apple-system,Arial,sans-serif;background:var(--bg);color:var(--ink);font-size:14px;line-height:1.45}
header{position:sticky;top:0;z-index:20;background:linear-gradient(90deg,#0b1a33,#13294b);color:#fff;display:flex;align-items:center;gap:18px;padding:0 32px;height:56px;box-shadow:0 1px 0 rgba(255,255,255,.06)}
.logo{font-weight:700;font-size:18px;letter-spacing:.6px;display:flex;align-items:center}.logo b{color:#5fd3da;margin-left:5px}
.logo small{font-weight:500;font-size:12px;opacity:.85;margin-left:14px;padding:3px 10px;border-radius:999px;background:rgba(255,255,255,.1);letter-spacing:.2px}
header .sp{flex:1}header .who{font-size:12.5px;text-align:right;line-height:1.3;opacity:.95}header .who b{font-size:13px}
header button{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.25);color:#fff;border-radius:8px;padding:6px 14px;cursor:pointer;font:inherit;font-size:13px;transition:background .15s}header button:hover{background:rgba(255,255,255,.18)}
nav{position:sticky;top:56px;z-index:15;background:rgba(255,255,255,.92);backdrop-filter:saturate(1.4) blur(8px);border-bottom:1px solid var(--line);display:flex;gap:4px;padding:8px 24px;overflow-x:auto}
nav a{padding:8px 14px;color:var(--muted);text-decoration:none;border-radius:8px;cursor:pointer;font-weight:600;font-size:13.5px;white-space:nowrap;transition:background .15s,color .15s}
nav a:hover{background:#eef2f7;color:var(--ink)}nav a.on{color:var(--blue);background:#e8f1fb}
main{padding:28px 32px;max-width:1440px;margin:0 auto}
h2{margin:2px 0 18px;font-size:22px;font-weight:650;color:var(--ink);letter-spacing:-.2px}h3{margin:0 0 12px;font-size:15px;font-weight:650;color:var(--ink)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin-bottom:22px}
.card{position:relative;background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:16px 18px 16px 20px;box-shadow:var(--sh1);overflow:hidden;transition:transform .15s,box-shadow .15s}
.card:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--blue)}.card:hover{transform:translateY(-1px);box-shadow:0 6px 18px rgba(16,24,40,.1)}
.card .n{font-size:30px;font-weight:700;color:var(--ink);letter-spacing:-.5px;line-height:1.15}.card .l{color:var(--muted);font-size:12px;font-weight:600;margin-top:2px}
.card.warn:before{background:var(--red)}.card.warn .n{color:var(--red)}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:20px 22px;margin-bottom:18px;box-shadow:var(--sh1)}
table{width:100%;border-collapse:separate;border-spacing:0}
th{text-align:left;font-size:12px;color:var(--muted);font-weight:600;background:#f7f8fa;border-bottom:1px solid var(--line);padding:9px 10px}
th:first-child{border-top-left-radius:8px}th:last-child{border-top-right-radius:8px}
td{padding:11px 10px;border-bottom:1px solid var(--line2);vertical-align:top}tbody tr:hover td,table tr:hover td{background:#f8fafd}tr.sub td{background:#fafbfc;font-size:13px}
.pill{display:inline-flex;align-items:center;gap:5px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;background:#e8f1fb;color:var(--blue);white-space:nowrap}
.pill:before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.8}
.pill.red{background:#fdecef;color:var(--red)}.pill.amber{background:#fff4e0;color:var(--amber)}.pill.green{background:#e6f5ec;color:var(--green)}.pill.grey{background:#eef0f3;color:#56606d}
.alert{border:1px solid #f3c7cf;border-left:4px solid var(--red);background:#fff7f8;padding:11px 15px;margin:10px 0;border-radius:10px}
.alert.amber{border-color:#f1d9b0;border-left-color:var(--amber);background:#fffaf2}.alert.ok{border-color:#bfe3cd;border-left-color:var(--green);background:#f3fbf6}
.muted{color:var(--muted)}.small{font-size:12px}.row{display:flex;gap:18px;flex-wrap:wrap}.col{flex:1;min-width:360px}
label{display:block;font-weight:600;font-size:12.5px;color:var(--ink);margin:14px 0 6px}
input,select,textarea{width:100%;padding:9px 12px;border:1px solid #cfd5de;border-radius:8px;font:inherit;background:#fff;color:var(--ink);transition:border-color .15s,box-shadow .15s}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--blue);box-shadow:0 0 0 3px rgba(15,108,189,.18)}textarea{min-height:90px;resize:vertical}
button.p{background:var(--blue);color:#fff;border:0;border-radius:8px;padding:10px 20px;font:inherit;font-weight:600;cursor:pointer;margin-top:14px;box-shadow:0 1px 2px rgba(15,108,189,.3);transition:background .15s}button.p:hover{background:var(--blue2)}
button.s{background:#fff;color:var(--blue);border:1px solid #b9d3ee;border-radius:8px;padding:6px 13px;font:inherit;font-size:13px;font-weight:600;cursor:pointer;transition:background .15s}button.s:hover{background:#eef5fc}
button:disabled{opacity:.5;cursor:wait}
.tabs2{display:inline-flex;gap:4px;margin-bottom:16px;padding:4px;background:#eceff3;border-radius:10px}
.tabs2 button{background:transparent;border:0;border-radius:8px;padding:7px 16px;cursor:pointer;font:inherit;font-weight:600;color:var(--muted)}.tabs2 button.on{background:#fff;color:var(--ink);box-shadow:var(--sh1)}
#login{max-width:420px;margin:80px auto;background:#fff;border:1px solid var(--line);border-radius:16px;padding:32px 34px;box-shadow:var(--sh2)}#login button.p{width:100%}
#chat{position:fixed;right:24px;bottom:24px;width:420px;background:#fff;border:1px solid var(--line);border-radius:16px;box-shadow:var(--sh2);display:none;flex-direction:column;max-height:72vh;overflow:hidden;z-index:30}
#chat .h{background:linear-gradient(90deg,#0b1a33,#13294b);color:#fff;padding:12px 16px;display:flex;justify-content:space-between;align-items:center}
#msgs{padding:14px;overflow:auto;flex:1;min-height:200px;background:#fafbfc}.m{margin:8px 0;padding:9px 12px;border-radius:12px;max-width:88%;white-space:pre-wrap}
.m.u{background:var(--blue);color:#fff;margin-left:auto;border-bottom-right-radius:4px}.m.a{background:#fff;border:1px solid var(--line);border-bottom-left-radius:4px}.m .t{font-size:11px;color:var(--muted);margin-top:4px}.m.u .t{color:#dbe9f7}
#chat form{display:flex;gap:8px;padding:10px;border-top:1px solid var(--line);background:#fff}#chat form input{flex:1}
#fab{position:fixed;right:24px;bottom:24px;z-index:25;background:linear-gradient(135deg,var(--blue),var(--teal));color:#fff;border:0;border-radius:999px;padding:12px 22px;font:inherit;font-weight:700;cursor:pointer;box-shadow:0 8px 24px rgba(15,108,189,.35);transition:transform .15s}#fab:hover{transform:translateY(-2px)}
.foot{color:var(--muted);font-size:11.5px;margin:28px 0 70px;padding-top:14px;border-top:1px solid var(--line)}
.step{display:flex;gap:6px;align-items:center;font-size:12px}.dot{width:10px;height:10px;border-radius:50%;background:#cfd5de}.dot.on{background:var(--green)}.dot.red{background:var(--red)}
</style></head><body>
<header><div class="logo">LAM <b>RESEARCH</b><small>MyLam customer portal</small></div><div class="sp"></div><div class="who" id="who"></div><button id="out" style="display:none">Sign out</button></header>
<div id="app"></div>
<button id="fab" style="display:none">&#128172; Ask MyLam</button>
<div id="chat"><div class="h"><b>MyLam assistant</b><span style="cursor:pointer" id="cx">&#10005;</span></div><div id="msgs"></div>
<form id="cf"><input id="cq" placeholder="Ask about your orders, shipments, cases, POs, tools" autocomplete="off"><button class="p" style="margin:0">Send</button></form></div>
<script>
const $=s=>document.querySelector(s),esc=v=>(v==null?"":String(v)).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let D=null,TAB=location.hash.slice(1)||"home",REQ="service";
async function api(p,b){const r=await fetch("/portal/api/"+p,b?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)}:{});
 const j=await r.json().catch(()=>({error:"Unexpected response"}));if(r.status==401&&j.error=="SIGN_IN"){login();throw new Error("sign in")}if(!r.ok)throw new Error(j.error||r.status);return j}
function pill(s){s=s||"";const c=/delay|hold|action|waiting|not covered|billable|machine down|not accepted/i.test(s)?"red":/received|pending|review|being|planning|in progress/i.test(s)?"amber":/deliver|booked|covered|warranty|active|confirmed|resolved|closed|completed/i.test(s)?"green":"";return `<span class="pill ${c}">${esc(s)}</span>`}
function login(msg){$("#who").innerHTML="";$("#out").style.display="none";$("#fab").style.display="none";$("#chat").style.display="none";
 $("#app").innerHTML=`<div id="login"><h2>Sign in to MyLam</h2><p class="muted">Orders, shipments, service cases, POs and contracts for your company.</p>
 ${msg||new URLSearchParams(location.search).get("e")?`<div class="alert">${esc(msg||"Sign-in link not valid.")}</div>`:""}
 <label>Work email</label><input id="em" type="email" autocomplete="username"><label>Passcode</label><input id="pc" type="password" autocomplete="current-password">
 <button class="p" id="li">Sign in</button><p class="small muted" style="margin-top:16px">Demo portal users are Customer 1 / Customer 3 contacts enabled for portal sign-in.</p></div>`;
 $("#li").onclick=async()=>{try{await api("login",{email:$("#em").value,code:$("#pc").value});history.replaceState(null,"","/portal");load()}catch(e){if(e.message!="sign in")login(e.message)}}}
async function load(){$("#app").innerHTML=`<main><p class="muted">Loading your company's data...</p></main>`;D=await api("data");
 $("#who").innerHTML=`<b>${esc(D.me.name)}</b><br>${esc(D.me.account)} &middot; customer ${esc(D.me.customerNo)}`;$("#out").style.display="";$("#fab").style.display="";render()}
const TABS=[["home","Home"],["orders","Orders & shipments"],["pos","My POs"],["cases","Service cases"],["equipment","Equipment & contracts"],["request","New request"]];
function render(){location.hash=TAB;const n=TABS.map(([k,l])=>`<a class="${k==TAB?"on":""}" data-t="${k}">${l}</a>`).join("");
 $("#app").innerHTML=`<nav>${n}</nav><main id="m"></main>`;document.querySelectorAll("nav a").forEach(a=>a.onclick=()=>{TAB=a.dataset.t;render()});
 ({home,orders,pos,cases,equipment,request})[TAB]();$("#m").insertAdjacentHTML("beforeend",`<div class="foot">MyLam demo portal over Dynamics 365 (Dataverse); in production this runs on Microsoft Power Pages. You see only ${esc(D.me.account)} records. Data as of ${esc(D.today)}.</div>`)}
function home(){const late=D.orders.flatMap(o=>o.shipments.filter(s=>s.delayed).map(s=>({o,s}))),hold=D.pos.filter(p=>p.action),wait=D.cases.filter(c=>c.open&&/waiting/i.test(c.status));
 const openO=D.orders.filter(o=>!/Closed|Cancelled/.test(o.rawStatus)).length,openC=D.cases.filter(c=>c.open).length,cov=D.equipment.filter(a=>a.coverage!="Not Covered").length;
 let h=`<h2>Welcome, ${esc(D.me.name.split(" ")[0])}</h2><div class="cards"><div class="card"><div class="n">${openO}</div><div class="l">Open orders</div></div>
 <div class="card ${late.length?"warn":""}"><div class="n">${late.length}</div><div class="l">Delayed shipments</div></div><div class="card"><div class="n">${openC}</div><div class="l">Open service cases</div></div>
 <div class="card ${hold.length?"warn":""}"><div class="n">${hold.length}</div><div class="l">POs needing action</div></div><div class="card"><div class="n">${cov}/${D.equipment.length}</div><div class="l">Tools covered</div></div></div>
 <div class="panel"><h3>Needs your attention</h3>`;
 late.forEach(({o,s})=>h+=`<div class="alert"><b>Shipment ${esc(s.number)}</b> (order ${esc(o.number)}) &middot; ${esc(s.carrier)} ${esc(s.tracking)}: ${esc(s.note)}</div>`);
 hold.forEach(p=>h+=`<div class="alert amber"><b>PO ${esc(p.po)}</b> ${esc(p.status)}: ${esc(p.action)}</div>`);
 wait.forEach(c=>h+=`<div class="alert amber"><b>Case ${esc(c.number)}</b> is waiting for your reply: ${esc(c.title)}</div>`);
 if(!late.length&&!hold.length&&!wait.length)h+=`<div class="alert ok">Nothing needs your attention.</div>`;
 h+=`</div><div class="row"><div class="col panel"><h3>Recent orders</h3>${otable(D.orders.slice(0,4),false)}</div><div class="col panel"><h3>Open service cases</h3>${ctable(D.cases.filter(c=>c.open).slice(0,5),false)}</div></div>`;$("#m").innerHTML=h;bindRows()}
function otable(list,full){if(!list.length)return`<p class="muted">No orders.</p>`;let h=`<table><tr><th>Order</th><th>Your PO</th><th>Placed</th><th>Channel</th><th>Status</th><th>Committed delivery</th>${full?"<th>Total</th>":""}</tr>`;
 list.forEach(o=>{h+=`<tr><td><b>${esc(o.number)}</b>${o.urgency=="Machine Down"?' <span class="pill red">Machine down</span>':""}</td><td>${esc(o.po||"-")}</td><td>${esc(o.created)}</td><td>${esc(o.channel||"-")}</td><td>${pill(o.status)}</td><td>${esc(o.commit||"to be confirmed")}</td>${full?`<td>${o.total?esc(o.currency)+" "+Number(o.total).toLocaleString():"-"}</td>`:""}</tr>`;
  if(full){o.lines.forEach(l=>h+=`<tr class="sub"><td></td><td colspan="2">${esc(l.part)} ${esc(l.desc||"")}</td><td>Qty ${esc(l.qty)}</td><td>${pill(l.status)}</td><td>${esc(l.commit||"tbc")}${l.need?` <span class="muted small">(you asked ${esc(l.need)})</span>`:""}</td><td></td></tr>`);
   o.shipments.forEach(s=>h+=`<tr class="sub"><td></td><td colspan="2">&#128666; Shipment <b>${esc(s.number)}</b> &middot; ${s.tracking?`${esc(s.carrier)} tracking <b>${esc(s.tracking)}</b>`:'<span class="muted">tracking number when it ships</span>'}</td><td>${/planned/i.test(s.status)?"Ships":"Shipped"} ${esc(s.shipped||"-")}</td><td>${pill(s.status)}</td><td>ETA ${esc(s.eta||"-")}</td><td></td></tr>${s.note?`<tr class="sub"><td></td><td colspan="6"><div class="alert" style="margin:0">${esc(s.note)}</div></td></tr>`:""}`)}});return h+"</table>"}
function phs(p){return Array.isArray(p)&&p.length?p.map(x=>`<div class="small" style="margin:4px 0 0 18px">Phase WO <b>${esc(x.number)}</b>: ${pill(x.status)} schedule ${pill(x.schedule)}${x.nextVisit?` &middot; next visit ${esc(x.nextVisit)}`:""}</div>`).join(""):""}
/* BU: Service cases sort; state kept in CSORT so it survives re-render and the 30 s refresh. Sub-rows are emitted per case, so they move with it. */
let CSORT={k:"created",d:-1};const CCOLS=[["number","Case"],["title","Subject"],["type","Type"],["status","Status"],["created","Opened"],["updated","Updated"],["origin","Channel"]];
function csort(list){const k=CSORT.k,d=CSORT.d,nat=(a,b)=>String(a||"").localeCompare(String(b||""),undefined,{numeric:true,sensitivity:"base"});
 return list.slice().sort((a,b)=>{const x=a[k]||"",y=b[k]||"";if(!x!==!y)return x?-1:1;return(nat(x,y)||nat(a.number,b.number))*d})}
function cth(full){return(full?CCOLS:CCOLS.slice(0,4)).map(([k,l])=>full?`<th data-cs="${k}" style="cursor:pointer;user-select:none" title="Sort by ${l}">${l}${CSORT.k==k?(CSORT.d>0?" &#9650;":" &#9660;"):' <span class="muted">&#8693;</span>'}</th>`:`<th>${l}</th>`).join("")}
function ctable(list,full){if(!list.length)return`<p class="muted">No cases.</p>`;let h=`<table><tr>${cth(full)}</tr>`;
 list.forEach(c=>{h+=`<tr><td><b>${esc(c.number)}</b></td><td>${esc(c.title)}${c.equipment?`<div class="small muted">Equipment ${esc(c.equipment)}</div>`:""}</td><td>${esc(c.type)}</td><td>${pill(c.status)}</td>${full?`<td>${esc(c.created)}</td><td>${esc(c.updated)}</td><td>${esc(c.origin)}</td>`:""}</tr>`;
  if(full&&c.wo){const w=c.wo;h+=`<tr class="sub"><td></td><td colspan="6">&#128295; Work order <b>${esc(w.number)}</b> (${esc(w.type)}): ${pill(w.status)} schedule ${pill(w.schedule)}${w.movein?` &middot; move-in ${esc(w.movein)}`:""}${w.nextVisit?` &middot; next visit ${esc(w.nextVisit)}`:""}${phs(w.phases)}</td></tr>`}
  if(full&&c.latest)h+=`<tr class="sub"><td></td><td colspan="6">&#9993; Latest from Lam (${esc(c.latest.date)}): ${esc(c.latest.subject)}</td></tr>`;
  if(full&&c.open&&/waiting/i.test(c.status)&&c.type=="Service Request")h+=`<tr class="sub"><td></td><td colspan="6">Add your PO so we can plan the visit: <input style="width:180px" id="po_${c.id}" placeholder="PO number"> <button class="s" data-po="${c.id}">Add PO</button></td></tr>`});return h+"</table>"}
function bindRows(){document.querySelectorAll("[data-po]").forEach(b=>b.onclick=async()=>{b.disabled=true;try{const r=await api("case-po",{caseId:b.dataset.po,po:$("#po_"+b.dataset.po).value});alert(r.message);await load()}catch(e){alert(e.message);b.disabled=false}})}
function orders(){const late=D.orders.flatMap(o=>o.shipments.filter(s=>s.delayed));$("#m").innerHTML=`<h2>Orders &amp; shipments</h2>${late.length?`<div class="alert"><b>${late.length} shipment(s) delayed.</b> Lam logistics is tracing them; the new delivery date appears here as soon as it is confirmed.</div>`:""}<div class="panel">${otable(D.orders,true)}</div>`}
function pos(){let h=`<h2>My POs</h2><div class="panel"><table><tr><th>PO</th><th>Received</th><th>Channel</th><th>Submitted by</th><th>Lines</th><th>Amount</th><th>Status</th><th>Order</th></tr>`;
 D.pos.forEach(p=>{h+=`<tr><td><b>${esc(p.po)}</b></td><td>${esc(p.received)}</td><td>${esc(p.channel)}</td><td>${esc(p.buyer)}</td><td>${p.lines||'<span class="pill amber">header only</span>'}</td><td>${esc(p.currency)} ${Number(p.amount||0).toLocaleString()}</td><td>${pill(p.status)}</td><td>${esc(p.order||"-")}</td></tr>`;if(p.action)h+=`<tr class="sub"><td></td><td colspan="7"><div class="alert amber" style="margin:0">${esc(p.action)}</div></td></tr>`});
 $("#m").innerHTML=h+`</table>${D.pos.length?"":'<p class="muted">No POs yet.</p>'}</div><button class="s" onclick="TAB='request';REQ='po';render()">Submit a PO</button>`}
function cases(){$("#m").innerHTML=`<h2>Service cases</h2><div class="panel">${ctable(csort(D.cases),true)}</div><button class="s" onclick="TAB='request';REQ='service';render()">Request service</button>`;bindRows();
 document.querySelectorAll("[data-cs]").forEach(t=>t.onclick=()=>{const k=t.dataset.cs;CSORT=CSORT.k==k?{k,d:-CSORT.d}:{k,d:/created|updated/.test(k)?-1:1};const y=scrollY;render();scrollTo(0,y)})}
function equipment(){let h=`<h2>Equipment &amp; contracts</h2><div class="panel"><h3>Installed equipment</h3><table><tr><th>Equipment</th><th>Model</th><th>Status</th><th>Coverage today</th><th>Field work</th></tr>`;
 D.equipment.forEach(a=>{const w=a.work.map(x=>x.followed?`${esc(x.type)} WO ${esc(x.detail.number)}: ${pill(x.detail.schedule)}${x.detail.movein?` move-in ${esc(x.detail.movein)}`:""} <span class="small muted">(case ${esc(x.case)})</span>${phs(x.phases)}`:`${esc(x.type)} work in progress${x.phases?` (${x.phases} phases)`:""} <button class="s" data-wo="${x.woId}">Follow this ${/install/i.test(x.type)?"installation":"work"}</button>`).join("<br>")||'<span class="muted">-</span>';
  h+=`<tr><td><b>${esc(a.equipment)}</b></td><td>${esc(a.model)}</td><td>${esc(a.status||"-")}</td><td>${pill(a.coverage=="Not Covered"?"Not covered":a.coverage)}<div class="small">${esc(a.coverageText)}</div></td><td>${w}</td></tr>`});
 h+=`</table></div><div class="row"><div class="col panel"><h3>Contracts</h3><table><tr><th>Contract</th><th>Type</th><th>Status</th><th>Term</th><th>Equipment</th></tr>`;
 D.contracts.forEach(g=>h+=`<tr><td><b>${esc(g.number)}</b></td><td>${esc(g.type)}</td><td>${pill(g.status)}</td><td>${esc(g.start)} to ${esc(g.end)}</td><td>${esc(g.tools)}</td></tr>`);
 h+=`</table></div><div class="col panel"><h3>Entitlements</h3><table><tr><th>Entitlement</th><th>Covers</th><th>Service level</th><th>Status / term</th></tr>`;
 D.entitlements.forEach(e=>h+=`<tr><td><b>${esc(e.name)}</b><div class="small muted">${esc(e.type)}${e.equipment?" &middot; equipment "+esc(e.equipment):""}${e.contract?" &middot; "+esc(e.contract):""}</div></td><td>${esc(e.coverage)}<div class="small muted">${esc(e.included)}</div></td><td>${esc(e.serviceLevel)}</td><td>${pill(e.status)}<div class="small">${esc(e.start)} to ${esc(e.end)}</div></td></tr>`);
 $("#m").innerHTML=h+"</table></div></div>";document.querySelectorAll("[data-wo]").forEach(b=>b.onclick=async()=>{b.disabled=true;try{const r=await api("follow",{woId:b.dataset.wo});alert(r.message);if(r.pending)await new Promise(z=>setTimeout(z,7000));await load()}catch(e){alert(e.message);b.disabled=false}})}
function request(){const sh=D.shiptos.map(s=>`<option value="${esc(s.partner)}">${esc(s.name)}</option>`).join(""),eqo=D.equipment.map(a=>`<option value="${a.id}">${esc(a.equipment)} - ${esc(a.model)} (${esc(a.coverage=="Not Covered"?"not covered":a.coverage.toLowerCase())})</option>`).join("");
 let h=`<h2>New request</h2><div class="tabs2">${[["service","Request service"],["spares","Order spares"],["po","Submit a PO"]].map(([k,l])=>`<button class="${k==REQ?"on":""}" data-r="${k}">${l}</button>`).join("")}</div><div class="panel" style="max-width:820px">`;
 if(REQ=="service")h+=`<h3>Request service on a tool</h3><label>Equipment</label><select id="as">${eqo}</select><div id="covn" class="small" style="margin-top:6px"></div>
  <label>Problem</label><input id="sj" placeholder="e.g. Wafer de-chuck failure on PM2"><label>Details</label><textarea id="dt" placeholder="Symptoms, alarms, when it started"></textarea>
  <div class="row"><div class="col" style="min-width:200px"><label>Urgency</label><select id="ug"><option>Standard</option><option value="Expedite">Urgent</option><option>Machine Down</option></select></div>
  <div class="col" style="min-width:200px"><label>Your PO (needed if not covered)</label><input id="sp" placeholder="optional"></div></div><button class="p" id="go">Submit request</button>`;
 if(REQ=="spares")h+=`<h3>Order spare parts</h3><table id="ln"><tr><th>Lam part number</th><th style="width:120px">Qty</th></tr>${[0,1,2].map(i=>`<tr><td><input class="pn" placeholder="${i?"":"e.g. 853-55120-001"}"></td><td><input class="qt" type="number" min="1" value="${i?"":1}"></td></tr>`).join("")}</table>
  <div class="row"><div class="col" style="min-width:200px"><label>Ship-to</label><select id="st">${sh}</select></div><div class="col" style="min-width:160px"><label>Need by</label><input id="nd" type="date"></div><div class="col" style="min-width:160px"><label>Your PO</label><input id="op" placeholder="optional"></div></div>
  <label><input type="checkbox" id="md" style="width:auto"> Machine down</label><label>Notes</label><input id="nt"><button class="p" id="go">Place order</button>`;
 if(REQ=="po")h+=`<h3>Submit a purchase order</h3><p class="small muted">Enter the PO header. Line items come from your Lam quote; our PO Intake Agent validates every PO before it is booked.</p>
  <div class="row"><div class="col" style="min-width:200px"><label>PO number</label><input id="pn"></div><div class="col" style="min-width:200px"><label>PO total</label><input id="am" type="number"></div><div class="col" style="min-width:100px"><label>Currency</label><select id="cu"><option>USD</option><option>EUR</option><option>JPY</option></select></div></div>
  <div class="row"><div class="col" style="min-width:200px"><label>Ship-to</label><select id="ps">${sh}</select></div><div class="col" style="min-width:160px"><label>Payment terms</label><input id="tm" value="Net 30"></div><div class="col" style="min-width:120px"><label>Incoterms</label><input id="ic" value="EXW"></div></div>
  <label for="qr">Quote ID (optional)</label><input id="qr" maxlength="100" placeholder="e.g. 400129_v1">
  <label for="pd">Document (optional)</label><input id="pd" type="file" accept=".pdf,.doc,.docx,.xls,.xlsx,.txt" hidden>
  <button class="s" id="upload" type="button">Upload document</button> <span id="pfile" class="small" role="status">No document selected</span>
  <button class="s" id="removefile" type="button" hidden>Remove</button><p class="small muted">PDF, Word, Excel or text; up to 4 MB. Uploaded with your PO. PDFs can be read by the PO Intake Agent; other documents are saved for review.</p>
  <label>Notes</label><input id="pnt"><button class="p" id="go">Submit PO</button>`;
 $("#m").innerHTML=h+`<div id="res"></div></div>`;document.querySelectorAll("[data-r]").forEach(b=>b.onclick=()=>{REQ=b.dataset.r;render()});
 if(REQ=="service"){const sc=()=>{const a=D.equipment.find(x=>x.id==$("#as").value);$("#covn").innerHTML=a?pill(a.coverage=="Not Covered"?"Not covered":a.coverage)+" "+esc(a.coverageText):""};$("#as").onchange=sc;sc()}
 if(REQ=="po"){$("#upload").onclick=()=>$("#pd").click();$("#pd").onchange=()=>{const f=$("#pd").files[0];$("#pfile").textContent=f?f.name:"No document selected";$("#removefile").hidden=!f};
  $("#removefile").onclick=()=>{$("#pd").value="";$("#pd").onchange()}}
 $("#go").onclick=async()=>{const b=$("#go");b.disabled=true;$("#res").innerHTML=`<p class="muted">Submitting...</p>`;try{let r;
  if(REQ=="service"){r=await api("service",{assetId:$("#as").value,subject:$("#sj").value,details:$("#dt").value,urgency:$("#ug").value,po:$("#sp").value});
   $("#res").innerHTML=`<div class="alert ${r.waitingForPo?"amber":"ok"}"><b>Case ${esc(r.case)} opened.</b> ${pill(r.coverage=="Not Covered"?"Not covered - billable":r.coverage)}<br>${esc(r.message)}</div>`}
  if(REQ=="spares"){const lines=[...document.querySelectorAll("#ln tr")].slice(1).map(t=>({part:t.querySelector(".pn").value.trim(),qty:+t.querySelector(".qt").value||1})).filter(l=>l.part);
   r=await api("spares",{lines,shipto:$("#st").value,need:$("#nd").value,po:$("#op").value,machineDown:$("#md").checked,notes:$("#nt").value});$("#res").innerHTML=`<div class="alert ok" id="trk"><b>${esc(r.ref)}</b>: ${esc(r.message)}</div>`;track(r.ref,0)}
  if(REQ=="po"){const f=$("#pd").files[0];let document=null;if(f){if(!f.size||f.size>4*1024*1024)throw new Error("Choose a non-empty document no larger than 4 MB.");
    if(!/\.(pdf|docx?|xlsx?|txt)$/i.test(f.name))throw new Error("Use a PDF, Word, Excel or text document.");
    const body=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(new Error("The document could not be read. Choose it again."));reader.readAsDataURL(f)});
    document={name:f.name,body}}
   r=await api("po",{po:$("#pn").value.trim(),amount:$("#am").value,currency:$("#cu").value,shipto:$("#ps").value,terms:$("#tm").value,incoterms:$("#ic").value,notes:$("#pnt").value,quoteRef:$("#qr").value.trim(),document});
   $("#res").innerHTML=`<div class="alert ok"><b>PO ${esc(r.po)}</b>: ${esc(r.message)} <button class="s" onclick="load().then(()=>{TAB='pos';render()})">View My POs</button></div>`}
 }catch(e){$("#res").innerHTML=`<div class="alert">${esc(e.message)}</div>`;b.disabled=false}}}
async function track(ref,n){const r=await api("track?ref="+encodeURIComponent(ref)).catch(()=>({state:"processing"}));const el=$("#trk");if(!el)return;
 if(r.state=="done"){el.innerHTML=`<b>${esc(ref)} &rarr; case ${esc(r.case)}</b>: ${esc(r.message)} <button class="s" onclick="load().then(()=>{TAB='orders';render()})">View orders</button>`;return}
 el.innerHTML=`<b>${esc(ref)}</b>: The Spares Intake Agent is checking parts, entitlement and ship-to... (${n*4}s)`;if(n<45)setTimeout(()=>track(ref,n+1),4000)}
let LASTQ="";function say(t,cls,meta){$("#msgs").insertAdjacentHTML("beforeend",`<div class="m ${cls}">${esc(t)}${meta?`<div class="t">${meta}</div>`:""}</div>`);$("#msgs").scrollTop=1e6}
$("#fab").onclick=()=>{$("#chat").style.display="flex";$("#fab").style.display="none";if(!$("#msgs").innerHTML)say(`Hi ${D.me.name.split(" ")[0]}, I can answer questions about ${D.me.account}'s orders, shipments, cases, POs and equipment.`,"a")};
$("#cx").onclick=()=>{$("#chat").style.display="none";$("#fab").style.display=""};
$("#cf").onsubmit=async e=>{e.preventDefault();const q=$("#cq").value.trim();if(!q)return;$("#cq").value="";LASTQ=q;say(q,"u");say("...","a");
 try{const r=await api("ask",{question:q});$("#msgs").lastChild.remove();document.querySelectorAll("#rc").forEach(x=>x.removeAttribute("id"));say(r.answer,"a",(r.refused?"&#128274; Scope rule: your company's records only":"Answered from your company's records")+` &middot; ${esc(r.path)} &middot; <a href="#" id="rc">Raise a case from this</a>`);
  const eq=D.equipment.find(a=>q.includes(a.equipment));$("#rc").onclick=async ev=>{ev.preventDefault();const c=await api("assistant-case",{question:LASTQ,assetId:eq?eq.id:""});say(c.message+(c.coverage?` (coverage: ${c.coverage})`:""),"a","Case raised by the MyLam assistant")}}
 catch(err){$("#msgs").lastChild.remove();say(err.message,"a")}};
$("#out").onclick=async()=>{await api("logout",{}).catch(()=>{});login()};
load().catch(e=>{if(e.message!="sign in")login(e.message)});
</script></body></html>"""
