# s5a: Scenario 5 install / break-fix / T&M close-out (POC gap package s5a).
# Runs inside lam_integration's globals (exec'd by infra/pack_code.py). New Field Service Agent operations:
#   ConfirmEntitlement, EndShift, ConfirmPassdown, Settle, ServiceReport, SignOff, CloseWO, CoreReturn, ScopeDecision,
#   OverrideAssign, ResolveEntitlement, AddVisibilityCase, ShipmentConfirmed, GoodsReceipt, WorkforceDemand, InstallAcceptance
# and wraps Debrief (engineer-confirmed, EHS + Teamcenter, IB auto-apply rule, core return), ProposeWO (missing contract link ->
# entitlement review) and AcceptWO (held while the entitlement review is open).

S5A_WO_CLOSED, S5A_LAM_CLOSED = 690970004, 520000001
S5A_SIGN = {"Not Required": 520000000, "Open": 520000001, "Signed": 520000002}
S5A_CASE_VIS = 520000004
S5A_KB_PASSDOWN = 520000001
S5A_IB_ACCEPTED = 520000001
S5A_SIGNER_DEFAULT = "Equipment Manager"
S5A_PASSDOWN = "LOTO complete. Pump and purge cycles to evacuate the process module is complete"
S5A_SL_HOURS = {"Machine Down": 4, "Expedite": 24, "Standard": 72}
S5A_IB_LIKE_FOR_LIKE = "Lam rule IB-01: like-for-like replacement of a serialised FRU with a scanned serial writes to the as-maintained BOM automatically"
S5A_KIT = "716-98900-001"


def _s5_req(log):
    return json.loads(log.get("lam_request") or "{}")


def _s5_note(wid, subject, text, filename=None, b64=None, mime=None, case_id=None):
    body = {"subject": subject[:200], "notetext": text}
    if filename:
        body.update(filename=filename, documentbody=b64, mimetype=mime)
    body["objectid_incident@odata.bind" if case_id else "objectid_msdyn_workorder@odata.bind"] = (
        f"/incidents({case_id})" if case_id else f"/msdyn_workorders({wid})")
    return dv("POST", "annotations?$select=annotationid", body)["annotationid"]


def _s5_ext(wid):
    return dv("GET", f"msdyn_workorders({wid})?$select=lam_customersignoff,lam_signedby,lam_corereturn,lam_lamstatus,lam_travelhours,"
                     "lam_otherexpenses,lam_signoffrequired,_msdyn_parentworkorder_value")


def _s5_agr(w):
    if not w.get("_msdyn_agreement_value"):
        return {}
    return dv("GET", f"msdyn_agreements({w['_msdyn_agreement_value']})?$select=lam_contractnumber,lam_contracttype,lam_signoffrequired,"
                     "lam_signoffsignerrole,lam_servicelevel")


def _s5_install(w):
    return fv(w, "_msdyn_workordertype_value") == "Tool Install" or (w.get("_msdyn_workordertype_value") and
                                                                      dv("GET", f"msdyn_workordertypes({w['_msdyn_workordertype_value']})?$select=msdyn_name")
                                                                      .get("msdyn_name") == "Tool Install")


def _s5_signrule(w):
    """-> (required, signer role, why). Configurable per contract (lam_signoffrequired / lam_signoffsignerrole)."""
    g = _s5_agr(w)
    if g.get("lam_contracttype") == AGR_TYPE["Results-Based"]:
        return False, None, f"Results-based contract {g.get('lam_contractnumber')}: closes without individual sign-off (paid on uptime results)"
    if g.get("lam_signoffrequired"):
        return True, g.get("lam_signoffsignerrole") or S5A_SIGNER_DEFAULT, f"Contract {g.get('lam_contractnumber')} requires customer sign-off"
    if _s5_install(w):
        return True, S5A_SIGNER_DEFAULT, "Tool install: customer acceptance sign-off required (install rule)"
    if w.get("lam_billingbasis") in (BILL["Billable"], BILL["Mixed"]):
        return True, S5A_SIGNER_DEFAULT, "Billable work: the customer signs the service report before invoicing"
    if g:
        return False, None, f"Contract {g.get('lam_contractnumber')} does not require sign-off"
    return False, None, "No sign-off rule applies"


def _s5_lines(w):
    """Service-report lines with the basis per line -> (lines, totals, basis)."""
    wid = w["msdyn_workorderid"]
    x = _s5_ext(wid)
    billable = w.get("lam_billingbasis") == BILL["Billable"]
    ent_basis = "Warranty" if w.get("lam_billingbasis") == BILL["Warranty"] else "Entitled"
    lines = []
    bks = _q(f"bookableresourcebookings?$select=name,duration,starttime,_resource_value&$filter=_msdyn_workorder_value eq {wid}")
    labor = sum((b.get("duration") or 0) for b in bks if "COBOT" not in (b.get("name") or "")) / 60.0
    if not labor:
        labor = sum((t.get("msdyn_estimatedduration") or 0) / 60.0 for t in
                    _q(f"msdyn_workorderservicetasks?$select=msdyn_estimatedduration&$filter=_msdyn_workorder_value eq {wid}"))
    who = sorted({fv(b, "_resource_value") for b in bks if "COBOT" not in (b.get("name") or "") and fv(b, "_resource_value")})
    lines.append({"type": "Labor", "text": f"Labor {labor:g} h" + (f" ({', '.join(who)})" if who else ""), "qty": labor,
                  "amount": round(labor * LABOR_RATE, 2), "basis": "Billable" if billable else ent_basis})
    if billable:
        lines.append({"type": "Call-out", "text": "Call-out fee", "qty": 1, "amount": CALLOUT_FEE, "basis": "Billable"})
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,msdyn_linestatus,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,name,price")
        q = float(p.get("msdyn_quantity") or 1)
        lines.append({"type": "Part", "text": f"{pr['productnumber']} {pr['name']} x{q:g}" + (" (used)" if p.get("msdyn_linestatus") == 690970001 else ""),
                      "qty": q, "amount": round(float(pr.get("price") or 0) * q, 2), "basis": "Billable" if billable else ent_basis})
    th = float(x.get("lam_travelhours") or 0)
    if th:
        lines.append({"type": "Travel", "text": f"Travel {th:g} h (primary engineer)", "qty": th, "amount": round(th * LABOR_RATE, 2),
                      "basis": "Billable" if billable else ent_basis})
    ex = float(x.get("lam_otherexpenses") or 0)
    if ex:
        lines.append({"type": "Expenses", "text": "Other billable expenses", "qty": 1, "amount": ex, "basis": "Billable"})
    bill = sum(l["amount"] for l in lines if l["basis"] == "Billable")
    cov = sum(l["amount"] for l in lines if l["basis"] != "Billable")
    basis = "Billable" if billable else ("Mixed" if bill and cov else ("Billable" if bill and not cov else ent_basis))
    return lines, {"billable": round(bill, 2), "covered": round(cov, 2)}, basis


def _s5_nte(w, lines):
    """T&M not-to-exceed check: every billable line (labour, call-out, parts, travel, expenses) counts against the PO cost limit."""
    lim = float(w.get("lam_costlimit") or 0)
    if not lim or w.get("lam_billingbasis") != BILL["Billable"]:
        return None
    inside = round(sum(l["amount"] for l in lines if l["basis"] == "Billable"), 2)
    return {"limit": lim, "withinNte": inside, "ok": inside <= lim, "separate": 0,
            "note": f"NTE check: labour, call-out, parts, travel and expenses {inside:,.0f} of {lim:,.0f} USD authorised"
                    + (" - within limit." if inside <= lim else " - OVER LIMIT.")}


def _s5_complete(wid):
    for b in _q(f"bookableresourcebookings?$select=bookableresourcebookingid,_bookingstatus_value&$filter=_msdyn_workorder_value eq {wid}"):
        if fv(b, "_bookingstatus_value") not in ("Completed", "Canceled"):
            dv("PATCH", f"bookableresourcebookings({b['bookableresourcebookingid']})", {"BookingStatus@odata.bind": f"/bookingstatuses({_bstatus('Completed')})"})
    st = dv("GET", f"msdyn_workorders({wid})?$select=msdyn_systemstatus").get("msdyn_systemstatus")
    if st not in (WO_SYS["Completed"], S5A_WO_CLOSED):
        dv("PATCH", f"msdyn_workorders({wid})", {"msdyn_systemstatus": WO_SYS["Completed"]})


def _s5_close_one(wid):
    _s5_complete(wid)
    dv("PATCH", f"msdyn_workorders({wid})", {"msdyn_systemstatus": S5A_WO_CLOSED, "lam_lamstatus": S5A_LAM_CLOSED})


def _s5_fp_cases(wos):
    """Open field parts cases raised for these WOs (rows with msdyn_workorderid, msdyn_name): by the case -> WO lookup or by the case text."""
    out = {}
    for o in wos:
        flt = (f"_lam_workorder_value eq {o['msdyn_workorderid']} or "
               f"contains(description,'{FS_SIG}: field parts for WO {_s(o['msdyn_name'])}.')")
        for c in _q(f"incidents?$select=incidentid,lam_caseid,title&$filter=lam_casetype eq {CASE_FIELDPARTS} and statecode eq 0 and ({flt})"):
            out[c["incidentid"]] = c
    return list(out.values())


def _s5_resolve_case(c, subject):
    try:
        dv("POST", "CloseIncident", {"IncidentResolution": {"subject": subject[:200], "incidentid@odata.bind": f"/incidents({c['incidentid']})"}, "Status": 5})
        return True
    except RuntimeError as e:
        logging.warning("s5a: case %s not resolved: %s", c.get("lam_caseid"), e)
        return False


def _s5_close_install(w, kids):
    """Tool Install closure (UC5.1): future crew bookings are canceled, not completed; open field parts cases close with the WO. -> text."""
    wo, now = w["msdyn_name"], dt.datetime.utcnow()
    canceled = 0
    for o in [w] + kids:
        for b in _q(f"bookableresourcebookings?$select=bookableresourcebookingid,starttime,_bookingstatus_value"
                    f"&$filter=_msdyn_workorder_value eq {o['msdyn_workorderid']}"):
            if b.get("starttime") and _dtp(b["starttime"]) > now and fv(b, "_bookingstatus_value") not in ("Completed", "Canceled"):
                dv("PATCH", f"bookableresourcebookings({b['bookableresourcebookingid']})", {"BookingStatus@odata.bind": f"/bookingstatuses({_bstatus('Canceled')})"})
                canceled += 1
    closed = [c["lam_caseid"] for c in _s5_fp_cases([w] + kids) if _s5_resolve_case(c, f"Closed with install WO {wo}")]
    return ((f" {canceled} future crew booking(s) canceled." if canceled else "")
            + (f" Field parts case(s) {', '.join(closed)} resolved (closed with install WO {wo})." if closed else ""))


def _s5_close(w, how):
    """Close the WO (and its install phase WOs), then the case once every WO on it is closed. -> text."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    x = _s5_ext(wid)
    if (x.get("lam_corereturn") or "").startswith("Open"):
        return None, f"WO {wo} not closed: exchange core return still open ({x['lam_corereturn']}). Receive or waive the core first."
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_parentworkorder_value eq {wid}")
    inst = _s5_install(w)
    extra = _s5_close_install(w, kids) if inst else ""
    for k in kids:
        _s5_close_one(k["msdyn_workorderid"])
    _s5_close_one(wid)
    out = (f"WO {wo} closed ({how})" + (f" with {len(kids)} install {'child' if inst else 'phase'} WO(s) {', '.join(k['msdyn_name'] for k in kids)}" if kids else "")
           + "." + extra)
    cid = w.get("_msdyn_servicerequest_value")
    if cid:
        c = dv("GET", f"incidents({cid})?$select=lam_caseid,lam_casetype,statecode")
        openw = [o["msdyn_name"] for o in _q(f"msdyn_workorders?$select=msdyn_name,msdyn_systemstatus&$filter=_msdyn_servicerequest_value eq {cid}")
                 if o.get("msdyn_systemstatus") != S5A_WO_CLOSED]
        if openw:
            out += f" Case {c.get('lam_caseid')} stays open: WO {', '.join(openw)} still open."
        elif c.get("statecode") == 0:
            kind = "visibility case" if c.get("lam_casetype") == S5A_CASE_VIS else "case"
            dv("POST", "CloseIncident", {"IncidentResolution": {"subject": f"Resolved: all work orders closed (WO {wo}, {how})"[:200],
                                                                "incidentid@odata.bind": f"/incidents({cid})"}, "Status": 5})
            out += f" {kind.capitalize()} {c.get('lam_caseid')} resolved: all its work orders are closed."
    return True, out


def _s5_check_date(w):
    b = _q(f"bookableresourcebookings?$select=starttime&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}&$orderby=starttime asc&$top=1")
    return _dtp(b[0]["starttime"]) if b else dt.datetime.utcnow()


# ---- 9.1 V-04 / UC5.2-17: entitlement confirmed at the tool on check-in
def s5_confirmentitlement(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    when = _s5_check_date(w)
    cov, agr, note, decision = coverage_decision(asset, when.date())
    planned = fv(w, "lam_entitlementstatus") or ("Covered" if w.get("lam_billingbasis") == BILL["Entitled"] else "Not Covered")
    same = (cov == planned) or (cov == "Covered" and planned in ("Covered", "Entitled"))
    text = (f"Check-in {when:%Y-%m-%d %H:%M} UTC at {asset['lam_equipmentid']}: {cov} - {note}. "
            + ("Matches the coverage on the work order; work may start." if same else f"DIFFERS from the work order ({planned}): coordinator to review before work starts."))
    _s5_note(wid, f"Entitlement confirmed at the tool: {cov}", text + f"\nReason codes: {', '.join(decision['reasonCodes'])}")
    agent_action(f"Entitlement: check-in WO {wo} -> {cov}", AGENT_ENTITLEMENT, decision, text, 0.95, wo_id=wid,
                 case_id=w.get("_msdyn_servicerequest_value"), human=None, ref=f"WO {wo}")
    if not same:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_entitlementstatus": ENT_ST["Review"]})
    _done(log_id, text, {"coverage": cov, "matches": same, "decision": decision})


# ---- UC5.2-38/39/40/41: shift-end pass-down drafted from WO activity, confirmed, incoming engineer booked, knowledge candidate
def s5_endshift(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,lam_parts,lam_safety&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder")
    bks = _q(f"bookableresourcebookings?$select=name,starttime,endtime,_resource_value&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc")
    eng = next((fv(b, "_resource_value") for b in bks if "COBOT" not in b["name"]), "the engineer")
    done = rq.get("done") or S5A_PASSDOWN
    open_ = [f"{t['msdyn_name']}" + (f" (parts {t['lam_parts']})" if t.get("lam_parts") else "") for t in tasks]
    text = (f"Outgoing: {eng}. Shift end {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC.\nDone: {done}.\nOpen: " + ("; ".join(open_) or "none")
            + ".\nSafety: tool remains under LOTO; " + (tasks[0].get("lam_safety") or "follow the procedure") + ".\nNext: continue from the open task above.")
    nid = _s5_note(wid, f"Shift pass-down (draft, from WO activity) - WO {wo}", text)
    agent_action(f"Pass-down draft: WO {wo}", AGENT_KBDRAFT, {"workOrder": wo, "sources": ["WO tasks", "bookings", "engineer entry"]}, text, 0.85,
                 wo_id=wid, human=None, ref=f"WO {wo}")
    _done(log_id, f"Shift pass-down drafted for WO {wo} from the work order activity; {eng} to confirm before handover.", {"noteId": nid, "text": text})


def s5_confirmpassdown(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    notes = _q(f"annotations?$select=annotationid,notetext&$filter=_objectid_value eq {wid} and startswith(subject,'Shift pass-down (draft')"
               "&$orderby=createdon desc&$top=1")
    if not notes:
        return _done(log_id, f"WO {wo}: no draft pass-down to confirm; end the shift first.", failed=True)
    text = (rq.get("text") or notes[0]["notetext"]).strip()
    res = _resources()
    key = rq.get("incoming") or "ENG-MK"
    r = res.get(key)
    if not r:
        return _done(log_id, f"Incoming engineer {key} not found.", failed=True)
    asset = _asset(w["_msdyn_customerasset_value"])
    model, fab = _model(asset), _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    miss = [m for m, ok in ((f"{model} skill", any(c in r["chars"] for c in (f"{model} L2", f"{model} L3"))),
                            (f"export control {EXPORT_REQ.get(model, 'EC-2')}", f"ExportControl-{EXPORT_REQ.get(model, 'EC-2')}" in r["chars"]),
                            (f"{fab} badge", f"Badge-{fab}" in r["chars"])) if not ok]
    if miss:
        return _done(log_id, f"Pass-down not handed to {r['name']}: not eligible ({', '.join(miss)}).", failed=True)
    bks = _q(f"bookableresourcebookings?$select=endtime,name&$filter=_msdyn_workorder_value eq {wid}&$orderby=endtime desc")
    start = max((_dtp(b["endtime"]) for b in bks), default=dt.datetime.utcnow())
    end = start + dt.timedelta(hours=4)
    busy = _busy(r["bookableresourceid"], start, end, ignore_wo={wid})
    if busy:
        return _done(log_id, f"Incoming engineer {r['name']} is busy {start:%Y-%m-%d %H:%M}: {busy[0]['name']}.", failed=True)
    _book(f"{wo} {key} (shift 2)", r["bookableresourceid"], wid, start, end)
    dv("PATCH", f"annotations({notes[0]['annotationid']})", {"subject": f"Shift pass-down (confirmed by outgoing engineer) - WO {wo}"[:200],
                                                             "notetext": text + f"\nHanded to: {r['name']} ({key}), shift 2 from {start:%Y-%m-%d %H:%M} UTC."})
    obs = [s.strip() for s in re.split(r"[.\n]", text) if re.search(r"purge|evacuat|LOTO|vibration|damper|bearing", s, re.I)][:3]
    art = dv("POST", "knowledgearticles?$select=knowledgearticleid", {
        "title": f"Pass-down observations: {model} turbo pump replacement (WO {wo})"[:160],
        "content": _html_body(["Reusable observations from the shift pass-down:"] + [f"- {o}" for o in obs] + [f"Source: pass-down WO {wo} [PASSDOWN]"]),
        "description": f"Candidate from pass-down WO {wo} | source Pass-Down", "lam_source": S5A_KB_PASSDOWN,
        "lam_citations": f"WO {wo} pass-down", "lam_validator": "Product Support - must validate; the agent cannot publish",
        "lam_workorder@odata.bind": f"/msdyn_workorders({wid})"})
    _done(log_id, f"Pass-down confirmed on WO {wo}; {r['name']} booked for shift 2 from {start:%Y-%m-%d %H:%M} UTC and starts from it; "
                  f"{len(obs)} reusable observation(s) captured as a knowledge candidate (source Pass-Down).", {"articleId": art["knowledgearticleid"]})


# ---- UC5.2-20/25/26/43, V-02/06/14/16/17: engineer-confirmed debrief adds EHS + Teamcenter, IB auto-apply rule, core return
_s5_orig_debrief = fs_debrief


def _s5_deferred(fn, log_id, log):
    """Run a base operation but hold its final _done for this log, so the wrapper finishes its own writes before the log completes
    (the UI polls the log and would otherwise show the base outcome only). Other logs' _done calls pass straight through."""
    held, real = [], globals()["_done"]

    def hold(lid, outcome, response=None, failed=False):
        if lid == log_id:
            held.append((outcome, response, failed))
        else:
            real(lid, outcome, response, failed)
    globals()["_done"] = hold
    try:
        fn(log_id, log)
    finally:
        globals()["_done"] = real
    if held and held[-1][2]:
        real(log_id, held[-1][0], held[-1][1], failed=True)
        return None
    return held[-1] if held else None


def s5_debrief(log_id, log):
    rq = _s5_req(log)
    wid = log["_lam_workorder_value"]
    patch = {}
    if rq.get("travel") is not None:
        patch["lam_travelhours"] = float(rq["travel"])
    if rq.get("expenses") is not None:
        patch["lam_otherexpenses"] = float(rq["expenses"])
    if patch:
        dv("PATCH", f"msdyn_workorders({wid})", patch)
    base = _s5_deferred(_s5_orig_debrief, log_id, log)
    if not base:
        return
    w = _wo(wid)
    wo = w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    eq = asset["lam_equipmentid"]
    parts = [dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,name") for p in
             _q(f"msdyn_workorderproducts?$select=_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}")]
    pn = parts[0]["productnumber"] if parts else "Turbo pump"
    newser = f"TP-{stable_num(wo, eq, digits=6):06d}"
    oldser = f"TP-{stable_num(eq, pn, 'old', digits=6):06d}"
    reason = (rq.get("notes") or DEBRIEF_NOTES).split(".")[0]
    who = rq.get("confirmedBy")
    if not who or who == "engineer":
        bks = _q(f"bookableresourcebookings?$select=name,_resource_value&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc")
        who = next((fv(b, "_resource_value") for b in bks if "COBOT" not in (b.get("name") or "")), None) or "the engineer"
    # certain change: like-for-like with a scanned serial -> written automatically (the uncertain serial conflict stays with the steward)
    bom = dv("GET", f"msdyn_customerassets({asset['msdyn_customerassetid']})?$select=lam_asmaintainedbom").get("lam_asmaintainedbom") or ""
    line = f"{dt.date.today()} WO {wo}: PM2 {pn} replaced like-for-like, new serial {newser} (scanned); service date reset."
    dv("PATCH", f"msdyn_customerassets({asset['msdyn_customerassetid']})", {"lam_asmaintainedbom": (bom + "\n" + line).strip()[-4000:]})
    dv("POST", "lam_ibchangereviews", {
        "lam_name": f"{eq}: {pn} service date reset (WO {wo}) - auto-applied"[:100], "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
        "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})", "lam_reviewstatus": S5A_IB_ACCEPTED,
        "lam_proposedchange": line, "lam_conflict": f"No conflict. {S5A_IB_LIKE_FOR_LIKE}. Written to the as-maintained BOM without steward review."})
    tc = f"TC-AM-{stable_num(wo, 'tc', digits=6):06d}"
    audit_log("Teamcenter", "AsMaintainedUpdate", {"lam_workorder": ("msdyn_workorders", wid)},
              {"equipment": eq, "workOrder": wo, "changes": [{"position": "PM2 turbo pump", "part": pn, "newSerial": newser, "rule": "IB-01 auto-apply"}],
               "pendingSteward": [f"{pn} removed-serial conflict"]},
              {"changeNotice": tc, "status": "Released"}, f"WO {wo}: as-maintained BOM of {eq} updated in Teamcenter ({tc}); serial conflict held for the steward.")
    ehs = f"EHS-{stable_num(wo, 'ehs', digits=5):05d}"
    audit_log("ComplianceQuest", "SafetyRecord", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "equipment": eq, "controls": ["LOTO on all energy sources", f"{pn} {PART_KG.get(pn, 0)} kg lift with Dextro Cobot COBOT-01, two-person rule"],
               "incidents": [], "reportedBy": who},
              {"recordId": ehs, "type": "Work safety record (no incident)"}, f"WO {wo}: safety record {ehs} (LOTO, cobot lift; no incident).")
    fr = _q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'FailureRecord'"
            "&$orderby=createdon desc&$top=1")
    if fr:
        r = json.loads(fr[0].get("lam_request") or "{}")
        r.update(removedSerial=oldser, replacementSerial=newser, reasonForReplacement=reason, engineer=who)
        dv("PATCH", f"lam_integrationlogs({fr[0]['lam_integrationlogid']})", {"lam_request": json.dumps(r, indent=1, ensure_ascii=False)})
    rma = f"RMA-{stable_num(wo, 'core', digits=6):06d}"
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_corereturn": f"Open {rma}: exchange core {pn} s/n {oldser} to factory (started {dt.date.today()})"[:100]})
    audit_log("SAP S/4HANA", "CoreReturn", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "part": pn, "serial": oldser, "type": "Exchange core return"}, {"rma": rma, "status": "Awaiting core"},
              f"WO {wo}: exchange core return {rma} started for {pn} s/n {oldser}; closure rule holds the WO until it is received or waived.")
    sfx = f" Confirmed by {who}. Auto-applied IB-01 change; Teamcenter {tc}; EHS {ehs}; core return {rma} open."
    head = base[0]
    if len(head) + len(sfx) > 400:
        head = head[:400 - len(sfx) - 4].rsplit(";", 1)[0] + " ..."
    _done(log_id, head + sfx, base[1])


# ---- UC5.3-07..12 / UC5.2-34: settle labor, parts, travel and expenses once at debrief; billing basis to SAP
def s5_settle(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    patch = {}
    if rq.get("travel") is not None:
        patch["lam_travelhours"] = float(rq["travel"])
    if rq.get("expenses") is not None:
        patch["lam_otherexpenses"] = float(rq["expenses"])
    if patch:
        dv("PATCH", f"msdyn_workorders({wid})", patch)
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid}"):
        dv("PATCH", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})", {"msdyn_linestatus": 690970001})
    lines, tot, basis = _s5_lines(w)
    nte = _s5_nte(w, lines)
    _s5_complete(wid)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_billingbasis": BILL[basis]})
    if rq.get("notes"):
        _s5_note(wid, f"Debrief (confirmed by {rq.get('confirmedBy') or 'engineer'}) - WO {wo}", rq["notes"])
    bs = f"BS-{stable_num(wo, 'bill', digits=7):07d}"
    audit_log("SAP S/4HANA", "BillingSettlement", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "billingBasis": basis, "lines": lines, "customerPO": w.get("lam_customerauth")},
              {"document": bs, "invoice": tot["billable"] > 0, "invoiceAmount": tot["billable"], "contractCost": tot["covered"]},
              f"WO {wo}: settled {basis}; invoice {tot['billable']:,.0f} USD, contract-absorbed {tot['covered']:,.0f} USD ({bs}).")
    _done(log_id, f"Debrief WO {wo}: {len(lines)} line(s) captured once (labor, parts, travel, expenses) and settled as {basis}: "
                  f"{tot['billable']:,.0f} USD billable, {tot['covered']:,.0f} USD covered; SAP {bs}. WO Completed." + (f" {nte['note']}" if nte else ""),
          {"lines": lines, "totals": tot, "basis": basis, "nte": nte})


# ---- UC5.1-13 / UC5.3-13: service report
def s5_servicereport(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    lines, tot, basis = _s5_lines(w)
    nte = _s5_nte(w, lines)
    req, role, why = _s5_signrule(w)
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder")
    kids = _q(f"msdyn_workorders?$select=msdyn_name,msdyn_workordersummary&$filter=_msdyn_parentworkorder_value eq {wid}&$orderby=msdyn_name")
    work = [t["msdyn_name"] for t in tasks] + [f"{k['msdyn_name']}: {(k.get('msdyn_workordersummary') or '')[:90]}" for k in kids]
    rows = "".join(f"<tr><td>{l['type']}</td><td>{l['text']}</td><td style='text-align:right'>{l['amount']:,.2f}</td><td>{l['basis']}</td></tr>" for l in lines)
    html = (f"<html><body style='font-family:Segoe UI'><h2>Lam Research service report - WO {wo}</h2>"
            f"<p>{fv(w, '_msdyn_serviceaccount_value')} | {asset['msdyn_name']} | {fv(w, '_msdyn_workordertype_value')}</p>"
            f"<p>{(w.get('msdyn_workordersummary') or '')[:400]}</p><h3>Work performed</h3><ul>" + "".join(f"<li>{x}</li>" for x in work) + "</ul>"
            f"<table border='1' cellpadding='4' style='border-collapse:collapse'><tr><th>Type</th><th>Line</th><th>USD</th><th>Basis</th></tr>{rows}</table>"
            f"<p>Billing basis: <b>{basis}</b>. Customer pays {tot['billable']:,.2f} USD; covered {tot['covered']:,.2f} USD.</p>"
                        + (f"<p><b>{nte['note']}</b></p>" if nte else "") +
            f"<p>Sign-off: {why}" + (f" - signer role: {role}" if req else "") + "</p></body></html>")
    import base64
    _s5_note(wid, f"Service report WO {wo}", f"Service report generated {dt.date.today()}: {basis}, customer pays {tot['billable']:,.0f} USD.",
             filename=f"Service report WO {wo}.html", b64=base64.b64encode(html.encode()).decode(), mime="text/html")
    if req and _s5_ext(wid).get("lam_customersignoff") != S5A_SIGN["Signed"]:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Open"]})
    _done(log_id, f"Service report for WO {wo} generated ({len(lines)} lines, {basis}); " + (f"awaiting customer sign-off ({role})." if req else why + "."),
          {"lines": lines, "totals": tot, "basis": basis, "work": work, "nte": nte, "signoff": {"required": req, "role": role, "why": why}})


def s5_signoff(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    req, role, why = _s5_signrule(w)
    signer, srole = (rq.get("signer") or "").strip(), (rq.get("role") or "").strip()
    if not signer or not rq.get("png"):
        return _done(log_id, "Sign-off needs the signer's name and a signature.", failed=True)
    if req and role and srole.lower() != role.lower():
        return _done(log_id, f"Sign-off rejected: {signer} ({srole or 'no role'}) is not an authorised signer. {why}; the signer must be the customer's {role}.",
                     failed=True)
    if not _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {wid} and startswith(subject,'Service report WO')&$top=1"):
        return _done(log_id, f"WO {wo}: generate the service report before sign-off.", failed=True)
    _s5_note(wid, f"Customer sign-off: {signer} ({srole})", f"Signed the service report for WO {wo} on {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC.",
             filename=f"Signature WO {wo}.png", b64=rq["png"].split(",")[-1], mime="image/png")
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Signed"], "lam_signedby": f"{signer} ({srole}) {dt.date.today()}"[:100]})
    ok, out = _s5_close(_wo(wid), f"signed by {signer}, {srole}")
    _done(log_id, f"Service report signed by {signer} ({srole}). " + out)


def s5_closewo(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    req, role, why = _s5_signrule(w)
    if req and _s5_ext(wid).get("lam_customersignoff") != S5A_SIGN["Signed"]:
        return _done(log_id, f"WO {wo} not closed: {why}; awaiting the customer's {role} signature.", failed=True)
    if w.get("msdyn_systemstatus") not in (WO_SYS["Completed"], S5A_WO_CLOSED):
        return _done(log_id, f"WO {wo} not closed: debrief the work first.", failed=True)
    if not req:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Not Required"]})
    ok, out = _s5_close(w, why if not req else "signed")
    _done(log_id, out, failed=not ok)


def s5_corereturn(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    cur = _s5_ext(wid).get("lam_corereturn") or ""
    m = re.search(r"RMA-\d+", cur)
    if not m:
        return _done(log_id, f"WO {wo}: no core return open.", failed=True)
    act = (rq.get("action") or "received").lower()
    txt = (f"Received {m.group(0)} at factory {dt.date.today()}" if act == "received" else
           f"Waived {m.group(0)}: {rq.get('reason') or 'core scrapped on site (contaminated)'}")[:100]
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_corereturn": txt})
    audit_log("SAP S/4HANA", "CoreReturn", {"lam_workorder": ("msdyn_workorders", wid)}, {"rma": m.group(0), "action": act},
              {"status": "Received" if act == "received" else "Waived"}, f"WO {wo}: {txt}. Closure hold released.")
    _done(log_id, f"WO {wo}: {txt}. The core-return hold on closure is released.")


# ---- UC5.2-33: denied extra scope stays held; original scope continues
def s5_scopedecision(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    reason = rq.get("reason") or "Customer declined the extra cost"
    who = _who(log)
    for t in _q(f"tasks?$select=activityid,subject&$filter=lam_detectedby eq 'Field Service Agent' and statecode eq 0 and contains(subject,'scope change on WO {wo}')"):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"Denied by {who}: {reason}", "statecode": 1, "statuscode": 5})
    held = []
    for t in _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_name,lam_parts&$filter=_msdyn_workorder_value eq {wid} and startswith(msdyn_name,'Scope change')"):
        held.append(t["msdyn_name"])
        for pn in re.findall(r"([\w-]+) x\d", t.get("lam_parts") or ""):
            for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
                if dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber")["productnumber"] == pn:
                    dv("DELETE", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})")
        dv("DELETE", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})")
    total, est = _estimate(wid)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Released"],
                                             "lam_customerauth": f"Scope change denied {dt.date.today()}; original PO scope continues"[:100]})
    aid = _latest_action(wid, AGENT_WOGEN)
    if aid:
        dv("PATCH", f"lam_agentactions({aid})", {"lam_humandecision": HUMAN["Rejected"], "lam_reviewnote": f"Denied by {who}: {reason}"[:400]})
    _s5_note(wid, f"Extra scope denied - WO {wo}", f"{who}: {reason}. Held work not performed: {'; '.join(held) or 'none'}. Revised estimate: {est}.")
    _done(log_id, f"Extra scope on WO {wo} denied by {who} ({reason}): {len(held)} task(s) held and not performed; original scope continues ({total:,.0f} USD).")


# ---- UC5.2-10/11: FSM override only to an eligible engineer with the required service assets; SL risk on the change
def _s5_sl(w):
    case = dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=lam_alarmtime,createdon,lam_urgency") if w.get("_msdyn_servicerequest_value") else {}
    g = _s5_agr(w)
    urg = URG_NAME.get(case.get("lam_urgency"), "Standard")
    m = re.search(r"(\d+)\s*(?:h|hours?)\b", g.get("lam_servicelevel") or "")
    hours = int(m.group(1)) if m else S5A_SL_HOURS.get(urg, 72)
    t0 = _dtp(case.get("lam_alarmtime") or case.get("createdon")) if case else None
    return (t0 + dt.timedelta(hours=hours)) if t0 else None, hours, urg, g.get("lam_contractnumber")


def s5_overrideassign(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    key, shift = rq.get("resource"), float(rq.get("shiftHours") or 0)
    res = _resources()
    r = res.get(key)
    if not r:
        return _done(log_id, f"Override: engineer {key} not found.", failed=True)
    asset = _asset(w["_msdyn_customerasset_value"])
    model, fab = _model(asset), _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    bks = _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name,starttime,endtime,_resource_value&$filter=_msdyn_workorder_value eq {wid}")
    eng = [b for b in bks if "COBOT" not in b["name"]]
    if not eng:
        return _done(log_id, f"WO {wo} has no engineer booking to override.", failed=True)
    start, end = _dtp(eng[0]["starttime"]) + dt.timedelta(hours=shift), _dtp(eng[0]["endtime"]) + dt.timedelta(hours=shift)
    need = EXPORT_REQ.get(model, "EC-2")
    why = []
    if not any(c in r["chars"] for c in (f"{model} L2", f"{model} L3")):
        why.append(f"no {model} L2/L3 skill")
    if f"ExportControl-{need}" not in r["chars"]:
        why.append(f"not export-control eligible ({model} needs {need})")
    if f"Badge-{fab}" not in r["chars"]:
        why.append(f"no {fab} site badge")
    busy = _busy(r["bookableresourceid"], start, end, ignore_wo={wid})
    if busy:
        why.append(f"busy: {busy[0]['name']}")
    tasks = _q(f"msdyn_workorderservicetasks?$select=lam_safety&$filter=_msdyn_workorder_value eq {wid}")
    cobot = any("COBOT" in (t.get("lam_safety") or "") for t in tasks)
    cb = res.get("COBOT-01")
    if cobot and (not cb or _busy(cb["bookableresourceid"], start, end, ignore_wo={wid})):
        why.append("Dextro Cobot COBOT-01 (required for the > 25 kg lift) not available in that slot")
    due, slh, urg, cno = _s5_sl(w)
    sl = (f"SL {urg} {slh} h" + (f" (contract {cno})" if cno else "") + (f": due {due:%Y-%m-%d %H:%M} UTC, on site {start:%H:%M} -> "
          + ("MET" if start <= due else f"BREACH by {(start - due).total_seconds() / 3600:.1f} h") if due else ""))
    if why:
        return _done(log_id, f"Override to {r['name']} blocked (work is never moved into an infeasible assignment): {'; '.join(why)}. Booking unchanged.",
                     {"blocked": why, "sl": sl}, failed=True)
    for b in eng:
        dv("DELETE", f"bookableresourcebookings({b['bookableresourcebookingid']})")
    _book(f"{wo} {key}", r["bookableresourceid"], wid, start, end)
    if cobot and shift:
        for b in bks:
            if "COBOT" in b["name"]:
                dv("PATCH", f"bookableresourcebookings({b['bookableresourcebookingid']})", {"starttime": _iso(start), "endtime": _iso(end)})
    agent_action(f"Scheduling override: WO {wo} -> {r['name']}", AGENT_WOGEN, {"override": key, "shiftHours": shift, "by": _who(log)},
                 f"FSM override accepted: {r['name']} {start:%Y-%m-%d %H:%M}-{end:%H:%M} UTC; eligibility, badge, export control, availability and "
                 f"{'cobot ' if cobot else ''}checked. {sl}.", 0.99, wo_id=wid, case_id=w.get("_msdyn_servicerequest_value"),
                 human=HUMAN["Modified"], ref=f"WO {wo}")
    _done(log_id, f"Override to {r['name']} accepted: {start:%Y-%m-%d %H:%M} UTC. {sl}.", {"sl": sl})


# ---- UC5.3-15/16/17: coverage unresolved (contract link missing) -> entitlement review, then the WO proceeds
def _s5_link_gap(asset_id, when):
    a = dv("GET", f"msdyn_customerassets({asset_id})?$select=lam_equipmentid,_lam_agreement_value")
    if not a.get("_lam_agreement_value"):
        return None
    g = dv("GET", f"msdyn_agreements({a['_lam_agreement_value']})?$select=msdyn_agreementid,lam_contractnumber,lam_coveredtools,msdyn_startdate,msdyn_enddate,msdyn_systemstatus")
    s, e = _d(g.get("msdyn_startdate")), _d(g.get("msdyn_enddate"))
    if a["lam_equipmentid"] in (g.get("lam_coveredtools") or "").split() or not (s and e and s <= when <= e):
        return None
    return g


_s5_orig_proposewo = fs_proposewo


def s5_proposewo(log_id, log):
    base = _s5_deferred(_s5_orig_proposewo, log_id, log)
    if not base:
        return
    cid = log.get("_lam_incident_value")
    ws = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,lam_entitlementstatus,_msdyn_customerasset_value,createdon&$filter=_msdyn_servicerequest_value eq {cid}&$top=1")
    if not ws or ws[0].get("lam_entitlementstatus") != ENT_ST["Not Covered"]:
        return _done(log_id, base[0], base[1])
    w = ws[0]
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,createdon")
    g = _s5_link_gap(w["_msdyn_customerasset_value"], _dtp(c["createdon"]).date())
    if not g:
        return _done(log_id, base[0], base[1])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    eq = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=lam_equipmentid")["lam_equipmentid"]
    why = (f"Coverage unresolved: tool {eq} points to contract {g['lam_contractnumber']} ({str(g['msdyn_startdate'])[:10]}..{str(g['msdyn_enddate'])[:10]}), "
           f"but the contract's covered-tools list does not include {eq}. This is a missing contract link, not 'no coverage'.")
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_entitlementstatus": ENT_ST["Review"], "lam_billingbasis": None, "lam_costlimit": None,
                                             "lam_customerauth": f"Held: entitlement review (contract {g['lam_contractnumber']} link missing)"[:100]})
    for e in _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and startswith(subject,'Authorisation needed before work starts') and statecode eq 0"):
        dv("DELETE", f"emails({e['activityid']})")
    case_task(cid, f"Entitlement review: {eq} / contract {g['lam_contractnumber']} link missing (WO {wo})", TASK_ENT_REVIEW, "Service Coordinator",
              why + " Confirm the tool belongs on the contract (or that it is billable) before the work order proceeds.", hours=4, priority=2,
              detected="Field Service Agent")
    _s5_note(wid, "Entitlement review (coverage unresolved)", why)
    agent_action(f"Entitlement: case {c['lam_caseid']} -> Review", AGENT_ENTITLEMENT, {"equipment": eq, "assetContract": g["lam_contractnumber"],
                                                                                        "reasonCodes": ["CONTRACT_LINK_MISSING"]}, why, 0.9,
                 case_id=cid, wo_id=wid, human=None, ref=f"case {c['lam_caseid']}")
    _done(log_id, f"WO {wo} held for ENTITLEMENT REVIEW (contract {g['lam_contractnumber']} link missing for {eq}), not billed. " + base[0], base[1])


_s5_orig_acceptwo = fs_acceptwo


def s5_acceptwo(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if w.get("lam_entitlementstatus") == ENT_ST["Review"]:
        return _done(log_id, f"WO {w['msdyn_name']} held: entitlement review open ({w.get('lam_customerauth') or 'coverage unresolved'}). "
                             "The service coordinator resolves coverage first.", failed=True)
    _s5_orig_acceptwo(log_id, log)


def s5_resolveentitlement(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    cid = w.get("_msdyn_servicerequest_value")
    asset = _asset(w["_msdyn_customerasset_value"])
    eq = asset["lam_equipmentid"]
    when = _dtp(dv("GET", f"incidents({cid})?$select=createdon")["createdon"]).date() if cid else dt.date.today()
    g = _s5_link_gap(asset["msdyn_customerassetid"], when)
    who = _who(log)
    if (rq.get("decision") or "link") == "link":
        if g:
            dv("PATCH", f"msdyn_agreements({g['msdyn_agreementid']})", {"lam_coveredtools": f"{g.get('lam_coveredtools') or ''} {eq}".strip()})
        cov, agr, note, decision = coverage_decision(asset, when)
        if cov != "Covered":
            return _done(log_id, f"WO {wo}: still {cov} after linking ({note}).", failed=True)
        body = {"lam_entitlementstatus": ENT_ST["Covered"], "lam_billingbasis": BILL["Entitled"], "lam_costlimit": None,
                "lam_customerauth": f"Coverage resolved by {who}: contract {agr.get('lam_contractnumber')}"[:100]}
        _bind(body, "msdyn_workorder", "msdyn_agreement", "msdyn_agreements", agr["msdyn_agreementid"])
        res_txt = f"linked {eq} to contract {agr.get('lam_contractnumber')}: Covered - {note}"
    else:
        total, est = _estimate(wid)
        body = {"lam_entitlementstatus": ENT_ST["Not Covered"], "lam_billingbasis": BILL["Billable"], "lam_costlimit": total,
                "lam_customerauth": f"Awaiting customer PO (estimate {total:,.0f} USD)"[:100]}
        res_txt = f"confirmed not covered: billable ({est})"
    dv("PATCH", f"msdyn_workorders({wid})", body)
    for t in _q(f"tasks?$select=activityid&$filter=lam_detectedby eq 'Field Service Agent' and statecode eq 0 and startswith(subject,'Entitlement review')"
                + (f" and _regardingobjectid_value eq {cid}" if cid else "")):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"Resolved by {who}: {res_txt}"[:2000], "statecode": 1, "statuscode": 5})
    _s5_note(wid, "Entitlement review resolved", f"{who}: {res_txt}.")
    out = f"Entitlement review on WO {wo} resolved by {who}: {res_txt}."
    if body["lam_billingbasis"] == BILL["Entitled"]:
        w = _wo(wid)
        slot, trail = _schedule(w, log)
        out += " " + (_after_schedule(w, slot, trail, log, "WO proceeds and is scheduled") if slot else "No qualified engineer free: " + " | ".join(trail))
    _done(log_id, out)


# ---- V-12 / UC5.1-23/24/25: a case added to a direct WO for customer portal visibility only
def s5_addvisibilitycase(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    if w.get("_msdyn_servicerequest_value"):
        c = dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=lam_caseid")
        return _done(log_id, f"WO {wo} already has case {c.get('lam_caseid')}.")
    asset = _asset(w["_msdyn_customerasset_value"])
    cno = f"VIS-{_next_free('incidents', 'lam_caseid', 5101, 'VIS-{}')}"
    contact = _q(f"contacts?$select=contactid&$filter=_parentcustomerid_value eq {w['_msdyn_serviceaccount_value']} and jobtitle eq 'Equipment Manager'&$top=1")
    body = {"title": f"Install visibility: {asset['msdyn_name']} (WO {wo})", "lam_caseid": cno, "lam_casetype": S5A_CASE_VIS, "caseorigincode": 3,
            "description": (f"{FS_SIG}. Customer asked to follow install WO {wo} on the portal. Visibility only: no triage, no entitlement "
                            "check, no work orders created from this case; it closes with the work order."),
            "customerid_account@odata.bind": f"/accounts({w['_msdyn_serviceaccount_value']})",
            "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})"}
    if contact:
        body["primarycontactid@odata.bind"] = f"/contacts({contact[0]['contactid']})"
    cid = dv("POST", "incidents?$select=incidentid", body)["incidentid"]
    before = (w.get("lam_entitlementstatus"), w.get("lam_billingbasis"), w.get("_lam_entitlement_value"))
    b2 = {}
    _bind(b2, "msdyn_workorder", "msdyn_servicerequest", "incidents", cid)
    dv("PATCH", f"msdyn_workorders({wid})", b2)
    after = _wo(wid)
    same = before == (after.get("lam_entitlementstatus"), after.get("lam_billingbasis"), after.get("_lam_entitlement_value"))
    _done(log_id, f"Visibility case {cno} added to WO {wo} at the customer's request: no triage, no new WO, entitlement "
                  + ("unchanged" if same else "CHANGED") + f" ({fv(after, 'lam_billingbasis') or 'Warranty'}); it closes with the WO.", {"case": cno})


# ---- UC5.1-01/02, SE-01: install record created from the SAP shipment confirmation (workbook: Customer 3, equipment 97325)
def s5_shipmentconfirmed(log_id, log):
    rq = _s5_req(log)
    eq = rq.get("equipment") or "97325"
    a = _q(f"msdyn_customerassets?$select={ASSET_COLS},_lam_agreement_value&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")
    if not a:
        return _done(log_id, f"Shipment confirmation: equipment {eq} not in the installed base.", failed=True)
    asset = a[0]
    wot = _by_name("msdyn_workordertypes", "msdyn_workordertypeid", "Tool Install")
    # duplicate = an open top-level Tool Install WO on this tool; the 34590 offline follow-up and install child WOs don't count
    ex = _q(f"msdyn_workorders?$select=msdyn_name&$filter=_msdyn_customerasset_value eq {asset['msdyn_customerassetid']} and msdyn_systemstatus ne {S5A_WO_CLOSED}"
            f" and _msdyn_parentworkorder_value eq null and _msdyn_workordertype_value eq {wot} and msdyn_name ne '34590'&$top=1") if wot else []
    if ex:
        return _done(log_id, f"Shipment {eq}: install WO {ex[0]['msdyn_name']} already exists (no duplicate).", {"workOrder": ex[0]["msdyn_name"]})
    ship = _d(rq.get("shipDate")) or dt.date(2027, 2, 1)
    movein = ship + dt.timedelta(days=21)
    cur, pl = _usd(asset["_msdyn_account_value"])
    free = lambda n: not _q(f"msdyn_workorders?$select=msdyn_name&$filter=msdyn_name eq '{n}'&$top=1")
    wno = next((n for n in (("34536",) if eq == "54645" else ()) + ("34537",) if free(n)), None) or str(_next_free("msdyn_workorders", "msdyn_name", 34590))
    wend = _d(asset.get("lam_warrantyend"))
    body = {"msdyn_name": wno, "msdyn_instructions": f"{FS_SIG}: install record from SAP shipment confirmation",
            "msdyn_workordersummary": (f"Install {asset['msdyn_name']} ({asset.get('lam_configasshipped') or 'as shipped'}) at {fv(asset, '_msdyn_functionallocation_value')}. "
                                       f"Created from SAP shipment confirmation (delivery {rq.get('delivery') or '80012345'}, shipped {ship}). "
                                       f"Warranty entitlement from shipment" + (f" to {wend}" if wend else "") + ".")[:4000],
            "lam_moveindate": movein.isoformat(), "msdyn_datewindowend": f"{movein + dt.timedelta(days=45)}T23:59:00Z",
            "msdyn_timefrompromised": f"{movein}T00:00:00Z", "lam_procedureref": "KB-2001", "lam_entitlementstatus": ENT_ST["Warranty"],
            "lam_billingbasis": BILL["Warranty"], "lam_customersignoff": S5A_SIGN["Open"], "lam_signoffrequired": True, "lam_lamstatus": 520000000}
    # 5.1.E2: SAP's pre-shipment BOM check finds the damaged install kit only on Tool B (KIT_SHORT_TOOLS); Tool A ships complete
    short = []
    if eq in KIT_SHORT_TOOLS:
        kb = _kb("KB-2001")
        for s in (_steps(kb) if kb else []):
            fx = KIT_SUPPLY.get(s["part"])
            if fx and fx["onHand"] < s["qty"]:
                p = _q(f"products?$select=name&$filter=productnumber eq '{s['part']}'&$top=1")
                short.append({"part": s["part"], "description": (p[0]["name"] if p else "Install kit"), "qty": s["qty"],
                              "projectedShipDate": fx["nextSupply"], "neededForTask": f"Step {s['n']}: {s['title']}", "reason": fx["reason"]})
    body["lam_partshortages"] = "; ".join(f"{x['part']} x{x['qty']} for {x['neededForTask'].split(':')[0].lower()}: {x['reason']}; "
                                          f"next supply {x['projectedShipDate']}" for x in short) or "No shortages"
    for attr, es, rid in (("msdyn_serviceaccount", "accounts", asset["_msdyn_account_value"]), ("msdyn_billingaccount", "accounts", asset["_msdyn_account_value"]),
                          ("msdyn_pricelist", "pricelevels", pl), ("transactioncurrencyid", "transactioncurrencies", cur),
                          ("msdyn_workordertype", "msdyn_workordertypes", wot),
                          ("msdyn_primaryincidenttype", "msdyn_incidenttypes", _by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", "Tool Install")),
                          ("msdyn_customerasset", "msdyn_customerassets", asset["msdyn_customerassetid"]),
                          ("msdyn_functionallocation", "msdyn_functionallocations", asset.get("_msdyn_functionallocation_value"))):
        _bind(body, "msdyn_workorder", attr, es, rid)
    wid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", body)["msdyn_workorderid"]
    audit_log("SAP S/4HANA", "ShipmentConfirmation", {"lam_workorder": ("msdyn_workorders", wid)},
              {"equipment": eq, "delivery": rq.get("delivery") or "80012345", "shipDate": str(ship), "soldTo": fv(asset, "_msdyn_account_value"),
               "config": asset.get("lam_configasshipped")},
              {"installWorkOrder": wno, "moveIn": str(movein)}, f"Shipment of {eq} confirmed in SAP: install WO {wno} created with warranty entitlement.")
    if short:
        so = rq.get("salesOrder") or f"10200{stable_num(eq, 'so', digits=5):05d}"
        audit_log("SAP S/4HANA", "PreShipmentShortage", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"salesOrder": so, "equipment": eq, "check": "SO BOM vs available stock before shipment", "shortages": short},
                  {"backorders": len(short)},
                  f"SO {so}: {len(short)} BOM line(s) short before shipment ("
                  + ", ".join(f"{x['part']} ETA {x['projectedShipDate']}" for x in short) + "); linked to install "
                  + ", ".join(x["neededForTask"].split(":")[0].lower() for x in short) + ".")
    _done(log_id, f"SAP shipment confirmation for {eq} ({fv(asset, '_msdyn_account_value')}): install WO {wno} created - tool, configuration, site, "
                  f"target window {movein}..{movein + dt.timedelta(days=45)}, warranty entitlement."
                  + (f" SAP pre-shipment check: {', '.join(x['part'] + ' x' + str(x['qty']) for x in short)} short." if short else ""),
          {"workOrder": wno, "workOrderId": wid})


# ---- UC5.1-22: short part arrives -> Lam rule creates the WO to install it
def s5_goodsreceipt(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    pn = _s5_req(log).get("part") or S5A_KIT
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_instructions,msdyn_workordersummary&$filter=_msdyn_parentworkorder_value eq {wid}")
    ex = [k for k in kids if "rule INST-02" in (k.get("msdyn_instructions") or "") and pn in (k.get("msdyn_workordersummary") or "")]
    if ex:
        return _done(log_id, f"Part {pn} receipt already handled: rule INST-02 WO {ex[0]['msdyn_name']} exists (no duplicate).")
    p = _q(f"products?$select={PROD_COLS}&$filter=productnumber eq '{_s(pn)}'&$top=1")
    if not p:
        return _done(log_id, f"Part {pn} not found.", failed=True)
    # next free child number after the released task / phase WOs (-9 after eight task WOs)
    n = max([int(m.group(1)) for k in kids for m in [re.fullmatch(re.escape(wo) + r"-(\d+)", k["msdyn_name"])] if m] + [0]) + 1
    while _q(f"msdyn_workorders?$select=msdyn_name&$filter=msdyn_name eq '{_s(wo)}-{n}'&$top=1"):
        n += 1
    name = f"{wo}-{n}"
    gr = f"GR-{stable_num(wo, pn, digits=7):07d}"
    today = dt.date.today()
    # first free shift on/after the receipt inside the install window, same crew and booking helper as release
    w0 = max(today, _d(w.get("lam_moveindate")) or today)
    w1 = _d(w.get("msdyn_datewindowend")) or (w0 + dt.timedelta(days=45))
    crew, _ = _s5_crew(wid)
    slot, d = None, w0
    while d <= w1 and not slot:
        s0 = dt.datetime.combine(d, dt.time())
        s1 = s0 + dt.timedelta(hours=SHIFT_HOURS)
        if s1 > dt.datetime.utcnow() and not any(_busy(r["bookableresourceid"], s0, s1) for r in crew):
            slot = (s0, s1)
        d += dt.timedelta(days=1)
    body = {"msdyn_name": name, "msdyn_instructions": f"{FS_SIG}: rule INST-02 short part received -> install WO",
            "msdyn_workordersummary": f"Install short part {pn} {p[0]['name']} received {today} ({gr}): fit kit, leak check, re-run step 5 checks.",
            "lam_entitlementstatus": w.get("lam_entitlementstatus"), "lam_billingbasis": w.get("lam_billingbasis"), "lam_procedureref": w.get("lam_procedureref")}
    if slot:
        # Field Service rejects from == to promised; promise to the next day
        body.update(msdyn_timefrompromised=slot[0].date().isoformat(), msdyn_timetopromised=(slot[0].date() + dt.timedelta(days=1)).isoformat())
    for attr, es, col in (("msdyn_serviceaccount", "accounts", "_msdyn_serviceaccount_value"), ("msdyn_billingaccount", "accounts", "_msdyn_billingaccount_value"),
                          ("msdyn_pricelist", "pricelevels", "_msdyn_pricelist_value"), ("transactioncurrencyid", "transactioncurrencies", "_transactioncurrencyid_value"),
                          ("msdyn_workordertype", "msdyn_workordertypes", "_msdyn_workordertype_value"),
                          ("msdyn_primaryincidenttype", "msdyn_incidenttypes", "_msdyn_primaryincidenttype_value"),
                          ("msdyn_customerasset", "msdyn_customerassets", "_msdyn_customerasset_value"),
                          ("msdyn_functionallocation", "msdyn_functionallocations", "_msdyn_functionallocation_value")):
        _bind(body, "msdyn_workorder", attr, es, w.get(col))
    _bind(body, "msdyn_workorder", "msdyn_parentworkorder", "msdyn_workorders", wid)
    kid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", body)["msdyn_workorderid"]
    _add_part(kid, p[0], 1)
    if slot:
        for r in crew:
            _book(f"{name} {r['lam_resourcekey']} {slot[0].date()}", r["bookableresourceid"], kid, slot[0], slot[1])
        booked = f" Booked {slot[0].date()} for {', '.join(r['name'] for r in crew)} (first free shift in the install window)."
    else:
        booked = f" No free crew shift in the install window {w0}..{w1}: left unscheduled for the planner."
    audit_log("SAP S/4HANA", "GoodsReceipt", {"lam_workorder": ("msdyn_workorders", wid)}, {"part": pn, "qty": 1, "plant": "4100", "for": f"WO {wo}"},
              {"document": gr}, f"Goods receipt {gr}: {pn} for install WO {wo}; rule INST-02 created WO {name}.")
    closed = [c["lam_caseid"] for c in _s5_fp_cases([w] + kids)
              if pn in (c.get("title") or "") and _s5_resolve_case(c, f"Part received: {gr} \u2192 WO {name}")]
    sh = (w.get("lam_partshortages") or "")
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_partshortages": (f"{pn} RECEIVED {today} ({gr}) -> WO {name}. " + sh)[:4000]})
    _done(log_id, f"Goods receipt {gr} for {pn}: Lam rule INST-02 created WO {name} to install it (child of {wo})." + booked
          + (f" Field parts case {', '.join(closed)} resolved." if closed else ""), {"workOrder": name})


# ---- UC5.1-07: resource requirements from the micro-schedule -> Workday Adaptive
def s5_workforcedemand(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,msdyn_lineorder,msdyn_estimatedduration,lam_skills,lam_headcount&$filter=_msdyn_workorder_value eq {wid}")
    if not tasks:
        return _done(log_id, f"WO {wo}: build the micro-schedule first.", failed=True)
    kids = {int(k["msdyn_name"].rsplit("-", 1)[1]): k for k in
            _q(f"msdyn_workorders?$select=msdyn_name,msdyn_timefrompromised&$filter=_msdyn_parentworkorder_value eq {wid}") if re.search(r"-\d+$", k["msdyn_name"])}
    m0 = _d(w.get("lam_moveindate")) or dt.date.today()
    demand = {}
    for t in tasks:
        ph = next((i + 1 for i, (_, steps) in enumerate(PHASES) if t.get("msdyn_lineorder") in steps), 1)
        start = _d(kids[ph]["msdyn_timefrompromised"]) if ph in kids and kids[ph].get("msdyn_timefrompromised") else m0
        wk = f"{start.isocalendar()[0]}-W{start.isocalendar()[1]:02d}"
        skill = (t.get("lam_skills") or "Install L2").split(";")[0].strip()
        k = (wk, skill)
        d0 = demand.setdefault(k, {"week": wk, "skill": skill, "headcount": 0, "hours": 0.0})
        d0["headcount"] = max(d0["headcount"], int(t.get("lam_headcount") or 1))
        d0["hours"] += (t.get("msdyn_estimatedduration") or 0) / 60.0 * int(t.get("lam_headcount") or 1)
    rows = sorted(demand.values(), key=lambda r: (r["week"], r["skill"]))
    ref = f"WDA-{stable_num(wo, 'wd', digits=6):06d}"
    audit_log("Workday Adaptive", "InstallResourceDemand", {"lam_workorder": ("msdyn_workorders", wid)},
              {"installWorkOrder": wo, "source": "approved micro-schedule", "demand": rows}, {"planVersion": ref, "status": "Accepted"},
              f"WO {wo}: {len(rows)} demand line(s) (week x skill x headcount) sent to Workday Adaptive {ref}.")
    _done(log_id, f"Resource requirements for install {wo} sent to Workday Adaptive ({ref}): "
                  + "; ".join(f"{r['week']} {r['skill']} x{r['headcount']} ({r['hours']:g} h)" for r in rows)[:300], {"demand": rows})


# ---- UC5.1-12, V-02: acceptance - installed configuration vs the as-shipped baseline, recorded in the installed base
def s5_installacceptance(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    a = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=msdyn_customerassetid,msdyn_name,lam_equipmentid,lam_configasshipped,"
                  "lam_asmaintainedbom,lam_asshippedbom")
    shipped = a.get("lam_configasshipped") or "as shipped"
    installed = rq.get("installed") or shipped
    kit = [k for k in _q(f"msdyn_workorders?$select=msdyn_name,msdyn_instructions&$filter=_msdyn_parentworkorder_value eq {wid}")
           if "rule INST-02" in (k.get("msdyn_instructions") or "")]
    diffs = [] if installed.replace(" ", "").lower() == shipped.replace(" ", "").lower() else [f"configuration {installed} differs from as-shipped {shipped}"]
    base = (a.get("lam_asshippedbom") or a.get("lam_asmaintainedbom") or "As-shipped BOM").split("\n")[0]
    bom = (f"As-maintained baseline at install acceptance {dt.date.today()} (WO {wo}): {base}" +
           (f"; short kit {S5A_KIT} fitted on WO {kit[0]['msdyn_name']}" if kit else "") + ".")
    if diffs:
        dv("POST", "lam_ibchangereviews", {"lam_name": f"{a['lam_equipmentid']}: install acceptance difference (WO {wo})"[:100], "lam_reviewstatus": IB_PENDING,
                                           "lam_workorder@odata.bind": f"/msdyn_workorders({wid})", "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})",
                                           "lam_proposedchange": bom, "lam_conflict": "; ".join(diffs)})
    else:
        dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", {"lam_configasmaintained": installed, "lam_asmaintainedbom": bom,
                                                                          "lam_installdate": dt.date.today().isoformat(), "lam_toolstatus": TOOL_UP})
        dv("POST", "lam_ibchangereviews", {"lam_name": f"{a['lam_equipmentid']}: install acceptance baseline (WO {wo}) - auto-applied"[:100],
                                           "lam_reviewstatus": S5A_IB_ACCEPTED, "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
                                           "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})", "lam_proposedchange": bom,
                                           "lam_conflict": "No conflict: installed configuration matches the as-shipped baseline."})
        tc = f"TC-AM-{stable_num(wo, 'acc', digits=6):06d}"
        audit_log("Teamcenter", "AsMaintainedBaseline", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"equipment": a["lam_equipmentid"], "asShipped": shipped, "installed": installed, "bom": bom}, {"changeNotice": tc},
                  f"Install acceptance of {a['lam_equipmentid']}: as-maintained baseline {tc} released.")
    for k in _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}"):
        _s5_complete(k["msdyn_workorderid"])
    _s5_complete(wid)
    _done(log_id, (f"Acceptance of {a['lam_equipmentid']}: installed {installed} vs as-shipped {shipped} - "
                   + ("MATCH; as-maintained baseline recorded in the installed base and Teamcenter; install WOs completed." if not diffs else
                      "DIFFERENCE routed to the data steward: " + "; ".join(diffs))), {"diffs": diffs})


# ---- V-08 / ST-01: one intake for email, phone and AI-assistant demand -> service case with customer, tool, site and contract context
S5A_ORIGIN = {"Phone": 1, "Email": 2, "AI assistant": 3, "Web": 3}


def s5_intakerequest(log_id, log):
    rq = _s5_req(log)
    ch = rq.get("channel") if rq.get("channel") in S5A_ORIGIN else "Email"
    text = (rq.get("text") or "").strip()
    m = re.search(r"\b(\d{5,6})\b", (rq.get("equipment") or "") + " " + text)
    if not m:
        return _done(log_id, f"{ch} request: no tool id found in the message; routed to the coordinator queue unresolved.", failed=True)
    eq = m.group(1)
    a = _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=lam_equipmentid eq '{eq}'&$top=1")
    if not a:
        return _done(log_id, f"{ch} request: tool {eq} is not in the installed base.", failed=True)
    asset = a[0]
    acc = asset["_msdyn_account_value"]
    cov, agr, note, _ = coverage_decision(asset, dt.date.today())
    who = (rq.get("from") or "").strip()
    ct = []
    if who:
        ct = _q(f"contacts?$select=contactid,fullname,jobtitle&$filter=_parentcustomerid_value eq {acc} and (fullname eq '{_s(who)}' or emailaddress1 eq '{_s(who)}')&$top=1")
    if not ct:
        ct = _q(f"contacts?$select=contactid,fullname,jobtitle&$filter=_parentcustomerid_value eq {acc}&$orderby=fullname&$top=1")
    site = fv(asset, "_msdyn_functionallocation_value") or ""
    cno = f"SR-{_next_free('incidents', 'lam_caseid', 5310, 'SR-{}')}"
    urg = rq.get("urgency") if rq.get("urgency") in URG else ("Machine Down" if re.search(r"\bdown\b", text, re.I) else "Standard")
    ctx_line = (f"Intake context: customer {fv(asset, '_msdyn_account_value')}, tool {asset['msdyn_name']}, site {site}, "
                f"coverage {cov}" + (f" (contract {agr.get('lam_contractnumber')})" if agr else "") + f" - {note}.")
    body = {"title": (rq.get("subject") or f"{asset['msdyn_name']}: {text[:80]}")[:200], "lam_caseid": cno,
            "lam_casetype": 520000003, "lam_urgency": URG[urg], "caseorigincode": S5A_ORIGIN[ch],
            "description": (f"Channel: {ch}. Raised by: {ct[0]['fullname'] if ct else who or 'customer'}" + (f" ({who})" if who and ct and who != ct[0]['fullname'] else "")
                            + f".\n{text}\n{ctx_line}")[:4000],
            "customerid_account@odata.bind": f"/accounts({acc})", "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})"}
    if asset.get("_msdyn_functionallocation_value"):
        body["msdyn_FunctionalLocation@odata.bind"] = f"/msdyn_functionallocations({asset['_msdyn_functionallocation_value']})"
    if ct:
        body["primarycontactid@odata.bind"] = f"/contacts({ct[0]['contactid']})"
    cid = dv("POST", "incidents?$select=incidentid", body)["incidentid"]
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_incident@odata.bind": f"/incidents({cid})"})
    _done(log_id, f"{ch} request -> case {cno} ({urg}) in the one service intake: {ctx_line}", {"case": cno, "caseId": cid, "channel": ch, "coverage": cov})


# ---- V-10 / UC5.2-01: the coordinator reviews and accepts the case before any work order is proposed
def s5_acceptcase(log_id, log):
    cid = log.get("_lam_incident_value")
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,title,lam_alarmid,lam_urgency,statecode,_lam_asset_value,description")
    if _q(f"msdyn_workorders?$select=msdyn_name&$filter=_msdyn_servicerequest_value eq {cid}&$top=1"):
        return _done(log_id, f"Case {c['lam_caseid']} already has a work order.", failed=True)
    if _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {cid} and startswith(subject,'Case accepted')&$top=1"):
        return _done(log_id, f"Case {c['lam_caseid']} already accepted.")
    who = _who(log)
    checks = []
    if c.get("_lam_asset_value"):
        asset = _asset(c["_lam_asset_value"])
        cov, agr, note, _ = coverage_decision(asset, dt.date.today())
        checks.append(f"tool {asset['msdyn_name']} at {fv(asset, '_msdyn_functionallocation_value') or 'site on record'}")
        checks.append(f"coverage {cov}" + (f" (contract {agr.get('lam_contractnumber')})" if agr else ""))
    checks.append(f"urgency {fv(c, 'lam_urgency') or 'Standard'}")
    dup = [x["lam_caseid"] for x in _q(f"incidents?$select=lam_caseid&$filter=_lam_asset_value eq {c.get('_lam_asset_value')} and statecode eq 0 and incidentid ne {cid}")] \
        if c.get("_lam_asset_value") else []
    checks.append("no other open case on the tool" if not dup else f"related open case(s) {', '.join(dup)} noted")
    txt = f"Reviewed and accepted by {who} {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC: " + "; ".join(checks) + ". No work order yet: the agent may now propose one."
    _s5_note(None, f"Case accepted by {who}", txt, case_id=cid)
    _done(log_id, f"Case {c['lam_caseid']} accepted: " + "; ".join(checks) + ".")


# ---- UC5.1-11/15/17: a task slip proposes a re-plan with conflicts; nothing moves until a planner approves a feasible plan
def _s5_crew(wid):
    res = _resources()
    by_id = {r["bookableresourceid"]: r for r in res.values()}
    crew = [by_id[b["_resource_value"]] for b in _q(f"bookableresourcebookings?$select=_resource_value&$filter=_msdyn_workorder_value eq {wid}")
            if b.get("_resource_value") in by_id]
    crew = list({r["lam_resourcekey"]: r for r in crew}.values()) or [res[k] for k in ("ENG-JA", "ENG-MK") if k in res]
    return crew, res


def _s5_conflicts(w):
    """Check the proposed step windows against crew availability, eligibility (skill, badge, export class) and kit dependencies."""
    wid = w["msdyn_workorderid"]
    win = _windows(wid)
    if not win:
        return [], {}
    asset = _asset(w["_msdyn_customerasset_value"])
    model = _model(asset)
    fab = _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    kids = {k["msdyn_workorderid"] for k in _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}")}
    crew, _ = _s5_crew(wid)
    out, slots = [], _day_slots([(x["start"], x["end"]) for x in win.values()])
    for r in crew:
        k = r["lam_resourcekey"]
        if not any(ch in r["chars"] for ch in (f"{model} L2", f"{model} L3")):
            out.append({"type": "Eligibility", "resource": k, "text": f"{r['name']} ({k}) lacks {model} L2/L3 skill"})
        if f"Badge-{fab}" not in r["chars"]:
            out.append({"type": "Eligibility", "resource": k, "text": f"{r['name']} ({k}) has no {fab} site badge"})
        if f"ExportControl-{EXPORT_REQ.get(model, 'EC-2')}" not in r["chars"]:
            out.append({"type": "Eligibility", "resource": k, "text": f"{r['name']} ({k}) lacks export class {EXPORT_REQ.get(model, 'EC-2')}"})
        seen = set()
        for d, (a, b) in sorted(slots.items()):
            for bk in _busy(r["bookableresourceid"], a, b, ignore_wo=kids | {wid}):
                if bk["name"] not in seen:
                    seen.add(bk["name"])
                    out.append({"type": "Resource", "resource": k, "text": f"{r['name']} ({k}) double-booked {d}: {bk['name']}"})
    sh = w.get("lam_partshortages") or ""
    for n, x in sorted(win.items()):
        pm = PART_RE.search(x.get("parts") or "")
        if pm and pm.group(1) in sh and "RECEIVED" not in sh:
            md = re.search(re.escape(pm.group(1)) + r".{0,200}?next supply (\d{4}-\d\d-\d\d)", sh)
            if md and _d(md.group(1)) > x["start"].date():
                out.append({"type": "Dependency", "resource": "", "text": f"Step {n} starts {x['start']:%Y-%m-%d} before kit {pm.group(1)} lands {md.group(1)}"})
    return out, win


def s5_taskslip(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    if w.get("lam_schedulestatus") != SCHED["Released"]:
        return _done(log_id, f"WO {wo}: only a released plan is re-planned (status {fv(w, 'lam_schedulestatus')}).", failed=True)
    rq = _s5_req(log)
    days = int(rq.get("days") or 7)
    why = rq.get("reason") or "Step 1 (move-in and uncrate) slips: cleanroom certification of the bay delayed"
    old = _d(w.get("lam_moveindate")) or dt.date.today()
    inst = _s5_install(w)
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}")
    nbk0 = sum(len(_q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {k['msdyn_workorderid']}")) for k in kids)
    # the planner works from the new date, but the WO header keeps the old one until the re-plan is approved (5.1.5)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_moveindate": (old + dt.timedelta(days=days)).isoformat()})
    try:
        base = _s5_deferred(fs_microschedule, log_id, log)
        if not base:
            return
        w = _wo(wid)
        conf, _ = _s5_conflicts(w)
        txt = (f"Task slip: {why} (+{days} days, {old} -> {old + dt.timedelta(days=days)}). Re-plan PROPOSED, not applied: {len(kids)} {'child' if inst else 'phase'} WOs and {nbk0} "
               f"crew bookings unchanged until a planner approves. ")
        txt += ("Conflicts: " + "; ".join(c["type"] + ": " + c["text"] for c in conf) + ". Approval is blocked until they are resolved.") if conf else "No conflicts: crew free, eligible, kit in time."
        _s5_note(wid, f"Re-plan proposed (task slip +{days} d)", txt + "\n\n" + base[0])
    finally:
        if inst:
            dv("PATCH", f"msdyn_workorders({wid})", {"lam_moveindate": old.isoformat()})
    _done(log_id, txt, {"conflicts": conf, "days": days})


_s5_orig_release = fs_releaseschedule


def s5_releaseschedule(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid = w["msdyn_workorderid"]
    inst = _s5_install(w)
    # every re-plan approval of an install is gated (task slip and customer move-in change, 5.1.E1); other WO types: task-slip re-plans only, as before
    if w.get("lam_schedulestatus") == SCHED["Re-plan Proposed"]:
        notes = _q(f"annotations?$select=subject,notetext&$filter=_objectid_value eq {wid} and startswith(subject,'Re-plan proposed')&$orderby=createdon desc")
        slip = [n for n in notes if (n.get("subject") or "").startswith("Re-plan proposed (task slip")]
        if slip or inst:
            conf, _ = _s5_conflicts(w)
            if conf:
                return _done(log_id, f"Re-plan NOT approved for WO {w['msdyn_name']}: {len(conf)} conflict(s) - " + "; ".join(c["text"] for c in conf)
                             + ". Nothing was moved; resolve the conflicts first.", {"conflicts": conf}, failed=True)
            # a task slip only proposed its move-in date; it lands on the WO header now that the re-plan is approved
            if inst and notes and notes[0] in slip:
                m = re.search(r"-> (\d{4}-\d\d-\d\d)\)", notes[0].get("notetext") or "")
                if m:
                    dv("PATCH", f"msdyn_workorders({wid})", {"lam_moveindate": m.group(1)})
    # UC5.1-08: one child WO per task, the default for Tool Install ("grouping": "phase" keeps PHASES); re-release keeps the existing grouping
    kids = _q(f"msdyn_workorders?$select=msdyn_workordersummary&$filter=_msdyn_parentworkorder_value eq {wid}")
    win = _windows(wid)
    k_task = any(re.search(r" phase \d+ - Task \d+:", k.get("msdyn_workordersummary") or "") for k in kids)
    k_phase = any(re.search(r" phase \d+ - (?!Task \d+:)", k.get("msdyn_workordersummary") or "") for k in kids)
    grp = _s5_req(log).get("grouping")
    if win and (grp == "task" or k_task or (inst and not k_phase and grp != "phase")):
        g, orig, orig_dv = globals(), globals()["PHASES"], globals()["dv"]
        g["PHASES"] = [(f"Task {n}: {re.sub(r'^Step \d+: ', '', x['name'])}"[:80], (n,)) for n, x in sorted(win.items())]

        def _dv(method, path, body=None, *a, **k):
            # a one-day task has from == to promised date, which Field Service rejects; end it late the same day (end date is inclusive)
            if isinstance(body, dict) and body.get("msdyn_timefrompromised") and body.get("msdyn_timefrompromised") == body.get("msdyn_timetopromised"):
                body = {**body, "msdyn_timetopromised": f"{body['msdyn_timetopromised'][:10]}T15:59:00Z"}
            return orig_dv(method, path, body, *a, **k)
        g["dv"] = _dv
        try:
            _s5_orig_release(log_id, log)
        finally:
            g["PHASES"], g["dv"] = orig, orig_dv
        return
    _s5_orig_release(log_id, log)


def s5_resolvereplan(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    conf, win = _s5_conflicts(w)
    bad = sorted({c["resource"] for c in conf if c["resource"]})
    if not bad:
        return _done(log_id, f"WO {wo}: no crew conflicts to resolve" + (" (dependency conflicts remain: " + "; ".join(c["text"] for c in conf) + ")" if conf else "."),
                     failed=bool(conf))
    asset = _asset(w["_msdyn_customerasset_value"])
    model, fab = _model(asset), _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    crew, res = _s5_crew(wid)
    keep = [r for r in crew if r["lam_resourcekey"] not in bad]
    kids = {k["msdyn_workorderid"] for k in _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}")}
    slots = _day_slots([(x["start"], x["end"]) for x in win.values()])
    trail, subs = [], []
    for k in sorted(res, key=lambda k: -FTF.get(k, 0)):
        r = res[k]
        if len(subs) >= len(bad) or k in bad or k in [x["lam_resourcekey"] for x in keep] or not re.match(r"(ENG|LSP)-", k):
            continue
        if not any(ch in r["chars"] for ch in (f"{model} L2", f"{model} L3")):
            trail.append(f"{k}: no {model} skill")
            continue
        if f"Badge-{fab}" not in r["chars"]:
            trail.append(f"{k}: no {fab} badge")
            continue
        if f"ExportControl-{EXPORT_REQ.get(model, 'EC-2')}" not in r["chars"]:
            trail.append(f"{k}: export class")
            continue
        if any(_busy(r["bookableresourceid"], a, b, ignore_wo=kids | {wid}) for a, b in slots.values()):
            trail.append(f"{k}: busy")
            continue
        subs.append(r)
        trail.append(f"{k}: SELECTED")
    if len(subs) < len(bad):
        return _done(log_id, f"WO {wo}: no eligible free substitute for {', '.join(bad)} ({'; '.join(trail)}). Plan stays as released; escalate.", failed=True)
    first = min(x["start"] for x in win.values())
    for r in keep + subs:
        _book(f"{wo} crew {r['lam_resourcekey']}", r["bookableresourceid"], wid, first, first + dt.timedelta(hours=1), status="Canceled")
    for b in _q(f"bookableresourcebookings?$select=bookableresourcebookingid,_resource_value&$filter=_msdyn_workorder_value eq {wid}"):
        if b["_resource_value"] not in [r["bookableresourceid"] for r in keep + subs]:
            dv("DELETE", f"bookableresourcebookings({b['bookableresourcebookingid']})")
    txt = (f"Crew for the re-plan of {wo}: {', '.join(bad)} replaced by {', '.join(r['name'] + ' (' + r['lam_resourcekey'] + ')' for r in subs)} "
           f"after checking skill, badge, export class and availability ({'; '.join(trail)}). Still a PROPOSAL: approve to move the phase WOs.")
    _s5_note(wid, "Re-plan conflicts resolved (crew substitution)", txt)
    _done(log_id, txt)


def s5_microschedule(log_id, log):
    """Re-plan button: a customer move-in re-plan of a Tool Install is proposed with its conflicts, like a task slip (5.1.E1)."""
    w = _wo(log["_lam_workorder_value"])
    if not _s5_install(w):
        return fs_microschedule(log_id, log)
    wid = w["msdyn_workorderid"]
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}")
    nbk0 = sum(len(_q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {k['msdyn_workorderid']}")) for k in kids)
    base = _s5_deferred(fs_microschedule, log_id, log)
    if not base:
        return
    w = _wo(wid)
    m = re.search(r"RE-PLAN for the customer's move-in change (\S+) -> (\S+) ", base[0])
    if w.get("lam_schedulestatus") != SCHED["Re-plan Proposed"] or not m:
        return _done(log_id, base[0], base[1])
    conf, _ = _s5_conflicts(w)
    txt = (f"Customer move-in change: {m.group(1)} -> {m.group(2)}. Re-plan PROPOSED, not applied: {len(kids)} child WOs and {nbk0} "
           f"crew bookings unchanged until a planner approves. ")
    txt += ("Conflicts: " + "; ".join(c["type"] + ": " + c["text"] for c in conf) + ". Approval is blocked until they are resolved.") if conf else "No conflicts: crew free, eligible, kit in time."
    _s5_note(wid, "Re-plan proposed (move-in change)", txt + "\n\n" + base[0])
    _done(log_id, txt + " " + base[0], {"outcome": txt + " " + base[0], "conflicts": conf, **(base[1] if isinstance(base[1], dict) else {})})


INTERNAL.update({"fsagent.intakerequest": s5_intakerequest, "fsagent.acceptcase": s5_acceptcase, "fsagent.taskslip": s5_taskslip,
                 "fsagent.releaseschedule": s5_releaseschedule, "fsagent.resolvereplan": s5_resolvereplan, "fsagent.microschedule": s5_microschedule})

INTERNAL.update({"fsagent.confirmentitlement": s5_confirmentitlement, "fsagent.endshift": s5_endshift, "fsagent.confirmpassdown": s5_confirmpassdown,
                 "fsagent.debrief": s5_debrief, "fsagent.settle": s5_settle, "fsagent.servicereport": s5_servicereport, "fsagent.signoff": s5_signoff,
                 "fsagent.closewo": s5_closewo, "fsagent.corereturn": s5_corereturn, "fsagent.scopedecision": s5_scopedecision,
                 "fsagent.overrideassign": s5_overrideassign, "fsagent.proposewo": s5_proposewo, "fsagent.acceptwo": s5_acceptwo,
                 "fsagent.resolveentitlement": s5_resolveentitlement, "fsagent.addvisibilitycase": s5_addvisibilitycase,
                 "fsagent.shipmentconfirmed": s5_shipmentconfirmed, "fsagent.goodsreceipt": s5_goodsreceipt,
                 "fsagent.workforcedemand": s5_workforcedemand, "fsagent.installacceptance": s5_installacceptance})
