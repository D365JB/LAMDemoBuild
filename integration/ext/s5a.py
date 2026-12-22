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
    # AA: on a covered WO the 'Scope change' tasks (hours + parts) stay billable; the rest stays Entitled / Warranty
    scope_h, scope_pn = 0.0, {}
    if not billable and w.get("lam_billingbasis") in (BILL["Entitled"], BILL["Warranty"], BILL["Mixed"]):
        _xa, scope_h, xp, _xt = _scope_extra(wid)
        for pn, q, _a in xp:
            scope_pn[pn] = scope_pn.get(pn, 0) + q
        if (scope_h or scope_pn) and w.get("lam_billingbasis") == BILL["Mixed"] and w.get("lam_entitlementstatus") == ENT_ST["Warranty"]:
            ent_basis = "Warranty"
    bks = _q(f"bookableresourcebookings?$select=name,duration,starttime,_resource_value&$filter=_msdyn_workorder_value eq {wid}")
    labor = sum((b.get("duration") or 0) for b in bks if "COBOT" not in (b.get("name") or "")) / 60.0
    if not labor:
        labor = sum((t.get("msdyn_estimatedduration") or 0) / 60.0 for t in
                    _q(f"msdyn_workorderservicetasks?$select=msdyn_estimatedduration&$filter=_msdyn_workorder_value eq {wid}"))
    who = sorted({fv(b, "_resource_value") for b in bks if "COBOT" not in (b.get("name") or "") and fv(b, "_resource_value")})
    scope_h = min(scope_h, labor)
    labor -= scope_h
    lines.append({"type": "Labor", "text": f"Labor {labor:g} h" + (f" ({', '.join(who)})" if who else ""), "qty": labor,
                  "amount": round(labor * LABOR_RATE, 2), "basis": "Billable" if billable else ent_basis})
    if scope_h:
        lines.append({"type": "Labor", "text": f"Labor {scope_h:g} h (approved scope change)", "qty": scope_h,
                      "amount": round(scope_h * LABOR_RATE, 2), "basis": "Billable"})
    if billable:
        lines.append({"type": "Call-out", "text": "Call-out fee", "qty": 1, "amount": CALLOUT_FEE, "basis": "Billable"})
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,msdyn_linestatus,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,name,price")
        q = float(p.get("msdyn_quantity") or 1)
        extra = scope_pn.get(pr["productnumber"], 0) > 0
        if extra:
            scope_pn[pr["productnumber"]] -= q
        lines.append({"type": "Part", "text": f"{pr['productnumber']} {pr['name']} x{q:g}" + (" (used)" if p.get("msdyn_linestatus") == 690970001 else "")
                      + (" (approved scope change)" if extra else ""),
                      "qty": q, "amount": round(float(pr.get("price") or 0) * q, 2), "basis": "Billable" if billable or extra else ent_basis})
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


def _s5_replan_pending(w):
    return _s5_install(w) and w.get("lam_schedulestatus") == SCHED["Re-plan Proposed"]


def _s5_install_open(w):
    """5.1.6/5.1.7: a Tool Install signs and closes only once every task WO is completed and acceptance vs as-shipped has passed. -> why not, or None."""
    if not _s5_install(w):
        return None
    wid = w["msdyn_workorderid"]
    tasks = [k for k in _q(f"msdyn_workorders?$select=msdyn_workordersummary,msdyn_systemstatus&$filter=_msdyn_parentworkorder_value eq {wid}")
             if re.search(r" phase \d+ - ", k.get("msdyn_workordersummary") or "")]
    n_open = sum(1 for k in tasks if k.get("msdyn_systemstatus") not in (WO_SYS["Completed"], S5A_WO_CLOSED))
    acc = _q(f"lam_integrationlogs?$select=lam_response,lam_businessstate&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'InstallAcceptance'"
             f" and lam_logstatus eq {LOG['Completed']}&$orderby=createdon desc&$top=1")
    r = _s5i_json(acc[0].get("lam_response")) if acc else {}
    passed = bool(acc) and (r["confirmed"] if "confirmed" in r else "NOT CONFIRMED" not in (acc[0].get("lam_businessstate") or ""))
    why = ([f"{n_open} of {len(tasks)} tasks open"] if n_open else [] if tasks else ["micro-schedule not released (no task WOs)"]) + (
        [] if passed else ["acceptance not passed (differences with the data steward)" if acc else "acceptance not run"])
    return "; ".join(why) or None


def _s5_close(w, how):
    """Close the WO (and its install phase WOs), then the case once every WO on it is closed. -> text."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    x = _s5_ext(wid)
    if (x.get("lam_corereturn") or "").startswith("Open"):
        return None, f"WO {wo} not closed: exchange core return still open ({x['lam_corereturn']}). Receive or waive the core first."
    if _s5_replan_pending(w):
        return None, "Re-plan pending: approve or rebuild before closing"
    gap = _s5_install_open(w)
    if gap:
        return None, f"WO {wo} not closed: {gap}."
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
    if cov == "Covered" and agr:
        e = _s5_entitlement(asset["msdyn_customerassetid"], agr["msdyn_agreementid"], when)
        cov_by = (f"Covered by {e['name']} on contract {agr.get('lam_contractnumber') or agr.get('msdyn_name')}" if e else
                  f"Covered by contract {agr.get('lam_contractnumber') or agr.get('msdyn_name')} (no entitlement record)")
        note = f"{cov_by}; {note}"
    text = (f"Check-in {when:%Y-%m-%d %H:%M} UTC at {asset['lam_equipmentid']}: {cov} - {note}. "
            + ("Matches the coverage on the work order; work may start." if same else f"DIFFERS from the work order ({planned}): coordinator to review before work starts."))
    _s5_note(wid, f"Entitlement confirmed at the tool: {cov}", text + f"\nReason codes: {', '.join(decision['reasonCodes'])}")
    agent_action(f"Entitlement: check-in WO {wo} -> {cov}", AGENT_ENTITLEMENT, decision, text, 0.95, wo_id=wid,
                 case_id=w.get("_msdyn_servicerequest_value"), human=None, ref=f"WO {wo}")
    if not same:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_entitlementstatus": ENT_ST["Review"]})
    _done(log_id, text, {"coverage": cov, "matches": same, "decision": decision})


# ---- UC5.2-38/39/40/41: shift-end pass-down drafted from WO activity, confirmed, incoming engineer booked, knowledge candidate
def _s5_shift_facts(w):
    """Done-section facts for the pass-down: check-in result, escalation answer (if any), scope change / PO status."""
    wid, wo, out = w["msdyn_workorderid"], w["msdyn_name"], []
    ci = _q(f"annotations?$select=subject&$filter=_objectid_value eq {wid} and startswith(subject,'Entitlement confirmed at the tool')"
            "&$orderby=createdon desc&$top=1")
    if ci:
        out.append("check-in: " + ci[0]["subject"].replace("Entitlement confirmed at the tool", "entitlement confirmed at the tool"))
    esc = _q(f"annotations?$select=notetext&$filter=_objectid_value eq {wid} and (startswith(subject,'Product support guidance') or "
             "startswith(subject,'Escalation answer'))&$orderby=createdon desc&$top=1")
    if esc:
        out.append("escalation answer: " + _s5_sentences(re.sub(r"\s+", " ", esc[0].get("notetext") or "").strip()))
    else:
        ex = _q(f"lam_integrationlogs?$select=lam_businessstate&$filter=_lam_workorder_value eq {wid} and lam_logstatus eq {LOG['Completed']} and "
                "(lam_operation eq 'S5bExpertAsk' or lam_operation eq 'EscalatePSE') and startswith(lam_businessstate,'AI expert')"
                "&$orderby=createdon desc&$top=1")
        if ex:
            out.append("escalation answer: " + _s5_sentences(ex[0]["lam_businessstate"]).rstrip("."))
    scope = _q(f"tasks?$select=subject&$filter=statecode eq 0 and startswith(subject,'Approve scope change on WO {_s(wo)}:')&$top=1")
    if scope:
        out.append("scope change awaiting approval")
    if w.get("lam_customerauth"):
        out.append("scope / PO: " + w["lam_customerauth"])
    return out


def _s5_sentences(t, n=600):
    """The whole text, or cut at the end of a sentence (never mid-word) when it is long."""
    t = (t or "").strip()
    if len(t) <= n:
        return t
    cut = max(t.rfind(". ", 0, n), t.rfind("; ", 0, n))
    return t[:cut + 1] if cut > 0 else t


def s5_endshift(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,lam_parts,lam_safety&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder")
    bks = _q(f"bookableresourcebookings?$select=name,starttime,endtime,_resource_value&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc")
    out_b = next((b for b in bks if "COBOT" not in b["name"]), None)
    eng = fv(out_b, "_resource_value") if out_b else "the engineer"
    shift_end = _dtp(out_b["endtime"]) if out_b and out_b.get("endtime") else dt.datetime.utcnow()
    done = [(rq.get("done") or S5A_PASSDOWN).rstrip(".")] + _s5_shift_facts(w)
    open_ = [f"{t['msdyn_name']}" + (f" (parts {t['lam_parts']})" if t.get("lam_parts") else "") for t in tasks]
    # CN: one section per block, the name on its own line and one "- " item per line (ConfirmPassdown / start of shift read both layouts)
    sec = lambda k, items: k + "\n" + "\n".join(f"- {i}" for i in items)
    text = "\n\n".join([f"Outgoing: {eng}. Shift end {shift_end:%Y-%m-%d %H:%M} UTC.", sec("Done", done), sec("Open", open_ or ["none"]),
                        sec("Safety", ["tool remains under LOTO", tasks[0].get("lam_safety") or "follow the procedure"] if tasks else
                            ["tool remains under LOTO", "follow the procedure"]),
                        sec("Next", ["continue from the open task above"])])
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
    obs = [re.sub(r"^-\s+", "", s.strip()) for s in re.split(r"[.\n]", text) if re.search(r"purge|evacuat|LOTO|vibration|damper|bearing", s, re.I)][:3]
    art = _kb_candidate(wid, {
        "title": f"Pass-down observations: {model} turbo pump replacement (WO {wo})"[:160],
        "content": _html_body(["Reusable observations from the shift pass-down:"] + [f"- {o}" for o in obs] + [f"Source: pass-down WO {wo} [PASSDOWN]"]),
        "description": f"Candidate from pass-down WO {wo} | source Pass-Down", "lam_source": S5A_KB_PASSDOWN,
        "lam_citations": f"WO {wo} pass-down", "lam_validator": "Product Support - must validate; the agent cannot publish",
        "lam_workorder@odata.bind": f"/msdyn_workorders({wid})"}, f"Candidate from pass-down WO {wo} |")
    _done(log_id, f"Pass-down confirmed on WO {wo}; {r['name']} booked for shift 2 from {start:%Y-%m-%d %H:%M} UTC and starts from it; "
                  f"{len(obs)} reusable observation(s) captured as a knowledge candidate (source Pass-Down).", {"articleId": art["knowledgearticleid"]})


def s5_startshift(log_id, log):
    """Incoming engineer acknowledges the confirmed pass-down: note on the WO, their shift booking In Progress, audited."""
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    pd = _q(f"annotations?$select=notetext,modifiedon&$filter=_objectid_value eq {wid} and startswith(subject,'Shift pass-down (confirmed')"
            "&$orderby=modifiedon desc&$top=1")
    if not pd:
        return _done(log_id, f"WO {wo}: no confirmed pass-down to start from yet.", failed=True)
    m = re.search(r"Handed to: ([^(\n]+?) \(([^)]+)\)", pd[0].get("notetext") or "")
    name, key = (m.group(1).strip(), m.group(2)) if m else ("The incoming engineer", "")
    bks = _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name,starttime,endtime&$filter=_msdyn_workorder_value eq {wid}"
             "&$orderby=starttime desc")
    b = next((x for x in bks if "(shift 2)" in (x.get("name") or "") and (not key or key in x["name"])), None)
    if not b:
        return _done(log_id, f"WO {wo}: no shift booking found for {name}.", failed=True)
    now = dt.datetime.utcnow()
    bid = b["bookableresourcebookingid"]
    dv("PATCH", f"bookableresourcebookings({bid})", {"BookingStatus@odata.bind": f"/bookingstatuses({_bstatus('In Progress')})"})
    # CO: Field Service moves the start to "now" on In Progress; keep the booking on its scheduled shift
    after = dv("GET", f"bookableresourcebookings({bid})?$select=starttime,endtime")
    if b.get("starttime") and (after.get("starttime") != b["starttime"] or after.get("endtime") != b.get("endtime")):
        s0, s1 = _dtp(b["starttime"]), _dtp(b.get("endtime") or b["starttime"])
        dv("PATCH", f"bookableresourcebookings({bid})", {"starttime": _iso(s0), "endtime": _iso(s1), "duration": int((s1 - s0).total_seconds() // 60)})
    text = f"{name} started from the pass-down at {now:%Y-%m-%d %H:%M} UTC."
    _s5_note(wid, f"Start of shift: {name} - WO {wo}", text + f"\nBooking {b['name']} set to In Progress.")
    agent_action(f"Start of shift: WO {wo}", AGENT_KBDRAFT, {"workOrder": wo, "booking": b["name"], "acknowledgedBy": name}, text, 0.95,
                 wo_id=wid, human=None, ref=f"WO {wo}")
    _done(log_id, f"{text} Booking {b['name']} is In Progress.", {"bookingId": b["bookableresourcebookingid"]})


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


# ---- S (12-08d, POC 5.1.7): Tool Install service report, one PDF (Draft, then Signed) built from the records. 5.2 / 5.3 keep the report below.
S5I_SR, S5I_NR = "Service report WO", "Not recorded"
S5I_SECTIONS = ["1. Summary", "2. Work performed", "3. Labour", "4. Parts installed", "5. Configuration at acceptance",
                "6. Changes during the install", "7. Customer sign-off", "8. Footer"]


def _s5i_try(fn, default):
    try:
        return fn()
    except (RuntimeError, KeyError, ValueError, TypeError, AttributeError) as e:
        logging.warning("s5 install report: %s", e)
        return default


def _s5i_json(s):
    try:
        v = json.loads(s or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def _s5i_col(v, n):
    v = str(v if v not in (None, "") else S5I_NR)
    return (v[:n - 2] + "..") if len(v) > n else v.ljust(n)


def _s5i_hours(b):
    if b.get("duration"):
        return float(b["duration"]) / 60.0
    if b.get("starttime") and b.get("endtime"):
        return (_dtp(b["endtime"]) - _dtp(b["starttime"])).total_seconds() / 3600.0
    return 0.0


def _s5i_span(bks):
    """First and last completed booking -> 'start -> finish' text, or None."""
    done = [b for b in bks if fv(b, "_bookingstatus_value") == "Completed" and b.get("starttime")]
    if not done:
        return None
    s, e = min(_dtp(b["starttime"]) for b in done), max(_dtp(b.get("endtime") or b["starttime"]) for b in done)
    return f"{s:%Y-%m-%d %H:%M} -> {e:%Y-%m-%d %H:%M} UTC"


def _s5i_pick(own, ins, step, col, rx):
    """Step detail value: the task WO's own service tasks, then its instructions text (item T), then the parent's procedure step."""
    v = "; ".join(t[col] for t in own if t.get(col))
    if not v:
        m = re.search(rx + r"\s*(.+?)(?=\s+[A-Z][\w ]{1,24}:|\n|$)", ins or "")
        v = m.group(1).strip().rstrip(".") if m else ""
    return v or (step or {}).get(col) or ""


def _s5i_report(w, sig, role, why):
    """-> (title, lines, meta): the install service report header and its eight sections (S1). sig: signer dict for the Signed version."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    now, nr = dt.datetime.utcnow(), S5I_NR
    a = (_s5i_try(lambda: dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=msdyn_name,lam_equipmentid,lam_serial,"
                                    "lam_configasshipped,lam_configasmaintained,lam_asmaintainedbom,lam_installdate,lam_warrantyend,_msdyn_product_value"), None)
         or _s5i_try(lambda: _asset(w["_msdyn_customerasset_value"]), {}) or {})
    eq = a.get("lam_equipmentid") or nr
    proc = w.get("lam_procedureref")
    kb = _s5i_try(lambda: _kb(proc), None) if proc else None
    basis = fv(w, "lam_billingbasis") or nr
    warranty = (f"No charge, covered by warranty to {str(a['lam_warrantyend'])[:10]}" if w.get("lam_billingbasis") == BILL["Warranty"] and a.get("lam_warrantyend")
                else "No charge, covered by warranty" if w.get("lam_billingbasis") == BILL["Warranty"] else "")
    ent = fv(w, "_lam_entitlement_value")
    if not ent and w.get("lam_entitlementstatus") == ENT_ST["Warranty"]:
        # an install's warranty entitlement comes from the SAP shipment confirmation (WO summary), else the tool's warranty end
        m = re.search(r"Warranty entitlement from shipment to (\d{4}-\d\d-\d\d)", w.get("msdyn_workordersummary") or "")
        wd = _s5i_try(lambda: dt.date.fromisoformat(m.group(1) if m else str(a.get("lam_warrantyend") or "")[:10]), None)
        ent = f"Warranty to {wd:%b} {wd.day}, {wd.year}" if wd else "Warranty"
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,msdyn_instructions,msdyn_systemstatus,"
              f"msdyn_timefrompromised,msdyn_timetopromised&$filter=_msdyn_parentworkorder_value eq {wid}")
    tasks, other = [], []
    for k in kids:
        m = re.search(r" phase (\d+) - (?:Task (\d+):)?\s*(.*)", k.get("msdyn_workordersummary") or "")
        (tasks.append((int(m.group(2) or m.group(1)), re.sub(r":\s*Step \d+:.*$", "", m.group(3)).strip(), k)) if m else other.append(k))
    tasks.sort(key=lambda t: t[0])
    other.sort(key=lambda k: k["msdyn_name"])
    steps = {int(t["msdyn_lineorder"]): t for t in _s5i_try(lambda: _q(
        "msdyn_workorderservicetasks?$select=msdyn_lineorder,msdyn_name,msdyn_description,lam_skills,lam_parts,lam_safety,lam_qccheckpoint"
        f"&$filter=_msdyn_workorder_value eq {wid}"), []) if t.get("msdyn_lineorder") is not None}
    planned = {}
    for n, t in steps.items():
        m = re.search(r"Planned: (\S+) -> (\S+)", t.get("msdyn_description") or "")
        if m:
            planned[n] = (m.group(1)[:10], m.group(2)[:10])
    # bookings: non-cancelled, people only; on the signed version the future ones are left out (closing cancels them)
    res = _s5i_try(_resources, {})
    by_id = {r["bookableresourceid"]: r for r in res.values()}
    bks = {}
    for o in [w] + [t[2] for t in tasks] + other:
        bks[o["msdyn_workorderid"]] = [
            b for b in _q(f"bookableresourcebookings?$select=name,starttime,endtime,duration,_bookingstatus_value,_resource_value"
                          f"&$filter=_msdyn_workorder_value eq {o['msdyn_workorderid']}&$orderby=starttime asc")
            if fv(b, "_bookingstatus_value") != "Canceled" and "COBOT" not in (b.get("name") or "")
            and not (sig and fv(b, "_bookingstatus_value") != "Completed" and b.get("starttime") and _dtp(b["starttime"]) > now)]
    allb = [b for v in bks.values() for b in v]
    total = round(sum(_s5i_hours(b) for b in allb), 1)
    crew = {}
    for b in allb:
        r = by_id.get(b.get("_resource_value")) or {}
        c = crew.setdefault(b.get("_resource_value"), {"name": r.get("name") or fv(b, "_resource_value") or nr, "key": r.get("lam_resourcekey"),
                                                     "skill": ", ".join(sorted(x for x in (r.get("chars") or ()) if x and not x.startswith(("Badge-", "ExportControl-")))),
                                                     "days": set(), "hours": 0.0})
        c["hours"] += _s5i_hours(b)
        if b.get("starttime"):
            c["days"].add(str(b["starttime"])[:10])
    status = "Closed on customer sign-off" if sig else (fv(w, "msdyn_systemstatus") or nr)
    pw = (min(p[0] for p in planned.values()), max(p[1] for p in planned.values())) if planned else (
        (str(w.get("lam_moveindate") or "")[:10], str(w.get("msdyn_datewindowend") or "")[:10]))
    L = [f"Report {wo}-SR  |  Version: {'Signed' if sig else 'Draft'}",
         f"Customer: {fv(w, '_msdyn_serviceaccount_value') or nr}  |  Fab: {fv(w, '_msdyn_functionallocation_value') or nr}",
         f"Tool: {eq}  |  Serial: {a.get('lam_serial') or nr}  |  Product: {fv(a, '_msdyn_product_value') or a.get('msdyn_name') or nr}"
         f"  |  Configuration: {a.get('lam_configasshipped') or nr}",
         f"Procedure: {proc or nr}  |  Revision: {_kb_ver(kb) if kb else nr}",
         f"Billing basis: {basis}  |  Entitlement: {ent or nr}" + (f"  |  {warranty}" if warranty else "")]
    # 1. Summary
    span = _s5i_span(allb)
    L += [("H", S5I_SECTIONS[0]), f"Status: {status}",
          f"Planned window (target): {pw[0] or nr} -> {pw[1] or nr}" if any(pw) else f"Planned window (target): {nr}",
          f"Actual start - finish: {span or nr + ' (no completed booking)'}",
          f"Total labour: {total:g} h  |  Crew size: {len(crew)}  |  Tasks: {len(tasks)}"]
    # 2. Work performed, one row per task WO in step order
    L.append(("H", S5I_SECTIONS[1]))
    if not tasks:
        L.append("No task work orders: the micro-schedule has not been released.")
    for n, title, k in tasks:
        kb_ = bks.get(k["msdyn_workorderid"], [])
        own = _s5i_try(lambda: _q(f"msdyn_workorderservicetasks?$select=msdyn_name,lam_safety,lam_qccheckpoint&$filter=_msdyn_workorder_value eq {k['msdyn_workorderid']}"), [])
        qc = _s5i_pick(own, k.get("msdyn_instructions"), steps.get(n), "lam_qccheckpoint", r"(?:QC|Quality)[^:\n]{0,24}:")
        safety = _s5i_pick(own, k.get("msdyn_instructions"), steps.get(n), "lam_safety", r"Safety[^:\n]{0,24}:")
        done = k.get("msdyn_systemstatus") in (WO_SYS["Completed"], S5A_WO_CLOSED)
        pl = ((str(k.get("msdyn_timefrompromised") or "")[:10], str(k.get("msdyn_timetopromised") or "")[:10]) if k.get("msdyn_timefrompromised")
              else planned.get(n, ("", "")))
        eng = sorted({(by_id.get(b.get("_resource_value")) or {}).get("name") or fv(b, "_resource_value") or "" for b in kb_} - {""})
        L += [("T", f"{k['msdyn_name']}  Step {n}: {title or (steps.get(n) or {}).get('msdyn_name') or nr}"),
              ("T", f"    Planned {pl[0] or nr} -> {pl[1] or nr}  |  Actual {_s5i_span(kb_) or nr}  |  Status {fv(k, 'msdyn_systemstatus') or nr}"),
              ("T", f"    Engineers {', '.join(eng) or nr}  |  Hours {sum(_s5i_hours(b) for b in kb_):g}"),
              ("T", f"    QC checkpoint: {qc or nr}  |  Result: " + ("task completed, no deviation recorded" if done and qc else nr)),
              ("T", f"    Safety steps: {safety or nr}  |  Confirmed: " + ("yes, at task completion" if done and safety else nr))]
    for k in other:
        kb_ = bks.get(k["msdyn_workorderid"], [])
        L.append(("T", f"{k['msdyn_name']}  {(k.get('msdyn_workordersummary') or nr)[:150]}  |  Actual {_s5i_span(kb_) or nr}  |  Hours {sum(_s5i_hours(b) for b in kb_):g}"))
    # 3. Labour
    L += [("H", S5I_SECTIONS[2]), ("T", f"{_s5i_col('Engineer', 24)} {_s5i_col('Resource ID', 12)} {_s5i_col('Skill', 44)} {_s5i_col('Days', 5)} Hours")]
    for c in sorted(crew.values(), key=lambda c: c["name"]):
        L.append(("T", f"{_s5i_col(c['name'], 24)} {_s5i_col(c['key'], 12)} {_s5i_col(c['skill'], 44)} {_s5i_col(len(c['days']), 5)} {c['hours']:g}"))
    if not crew:
        L.append(("T", "No crew bookings recorded."))
    L.append(("T", f"{_s5i_col('Total', 87)} {total:g}"))
    # 4. Parts installed
    gr = {}
    for g in _s5i_try(lambda: _q(f"lam_integrationlogs?$select=lam_request,lam_response&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'GoodsReceipt'"), []):
        p, d = _s5i_json(g.get("lam_request")).get("part"), _s5i_json(g.get("lam_response")).get("document")
        if p and d:
            gr[p] = d
    for m in re.finditer(r"(\S+) RECEIVED \S+ \((GR-\d+)\)", w.get("lam_partshortages") or ""):
        gr.setdefault(m.group(1), m.group(2))
    for k in other:
        m = re.search(r"short part (\S+) .*?\((GR-\d+)\)", k.get("msdyn_workordersummary") or "")
        if m:
            gr.setdefault(m.group(1), m.group(2))
    parts, prods = [], {}
    for o in [w] + [t[2] for t in tasks] + other:
        for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorder_value eq {o['msdyn_workorderid']}"):
            pid = p.get("_msdyn_product_value")
            if pid and pid not in prods:
                prods[pid] = _s5i_try(lambda: dv("GET", f"products({pid})?$select=productnumber,name"), {})
            pr = prods.get(pid) or {}
            pn, qty = pr.get("productnumber") or fv(p, "_msdyn_product_value") or nr, f"{float(p.get('msdyn_quantity') or 1):g}"
            parts.append(("T", f"{_s5i_col(pn, 18)} {_s5i_col(pr.get('name'), 36)} {_s5i_col(qty, 5)} {_s5i_col(o['msdyn_name'], 18)} {gr.get(pn, '-')}"))
    L.append(("H", S5I_SECTIONS[3]))
    L += ([("T", f"{_s5i_col('Part number', 18)} {_s5i_col('Description', 36)} {_s5i_col('Qty', 5)} {_s5i_col('Work order', 18)} Goods receipt")] + parts
          if parts else ["No parts recorded."])
    # 5. Configuration at acceptance (item Z)
    L.append(("H", S5I_SECTIONS[4]))
    acc = _s5i_try(lambda: _q(f"lam_integrationlogs?$select=lam_response,createdon&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'InstallAcceptance'"
                              f" and lam_logstatus eq {LOG['Completed']}&$orderby=createdon desc&$top=1"), [])
    if not acc:
        L.append("Acceptance not yet recorded.")
    else:
        r = _s5i_json(acc[0].get("lam_response"))
        rows = next((r[k] for k in ("positions", "comparison", "rows", "table") if isinstance(r.get(k), list)), [])
        if rows:
            L.append(("T", f"{_s5i_col('Position / module', 30)} {_s5i_col('As shipped', 28)} {_s5i_col('As installed', 28)} Match"))
            for p in rows:
                p = p if isinstance(p, dict) else {}
                ok = p.get("match")
                L.append(("T", f"{_s5i_col(p.get('position') or p.get('module'), 30)} {_s5i_col(p.get('asShipped') or p.get('shipped'), 28)} "
                               f"{_s5i_col(p.get('asInstalled') or p.get('installed'), 28)} {'Yes' if ok else 'No' if ok is not None else nr}"))
        else:
            L.append(f"Acceptance run {str(acc[0].get('createdon'))[:10]}: no per-position comparison in the record.")
        if r.get("source"):
            L.append(f"Installed configuration source: {r['source']}")
        confirmed = r.get("confirmed", not r.get("diffs"))
        idate = str(r.get("installDate") or a.get("lam_installdate") or "")[:10]
        L.append(f"As-maintained baseline recorded on {eq} on {idate or nr}" if confirmed
                 else "Not confirmed: the baseline was not written; differences routed to the data steward (" + "; ".join(r.get("diffs") or []) + ")")
    # 6. Changes during the install: re-plans (proposed, approved / refused, by whom, when), shortages and parts cases
    L.append(("H", S5I_SECTIONS[5]))
    notes = _s5i_try(lambda: _q(f"annotations?$select=subject,notetext,createdon,_createdby_value&$filter=_objectid_value eq {wid} and "
                                "startswith(subject,'Re-plan proposed')&$orderby=createdon asc"), [])
    dec = _s5i_try(lambda: _q(f"lam_integrationlogs?$select=lam_operation,lam_logstatus,lam_businessstate,createdon,_createdby_value&$filter=_lam_workorder_value eq {wid}"
                              " and (lam_operation eq 'ReleaseSchedule' or lam_operation eq 'ResolveReplan')&$orderby=createdon asc"), [])
    for i, nt in enumerate(notes):
        t0, t1 = nt.get("createdon") or "", (notes[i + 1].get("createdon") if i + 1 < len(notes) else None) or "9999"
        sm = re.search(r"\+(\d+) d", nt.get("subject") or "")
        st = re.search(r"\b(Step|Task) (\d+)", nt.get("notetext") or "")
        kind = "task slip" if "task slip" in (nt.get("subject") or "") else "move-in change" if "move-in" in (nt.get("subject") or "") else "re-plan"
        L.append(f"Re-plan proposed {str(t0)[:16].replace('T', ' ')} UTC by {fv(nt, '_createdby_value') or nr}: {kind}"
                 + (f", {st.group(1).lower()} {st.group(2)}" if st else "") + (f", +{sm.group(1)} days" if sm else "") + ".")
        out = []
        for g in dec:
            if not (t0 <= (g.get("createdon") or "") < t1):
                continue
            at, by, txt = str(g.get("createdon"))[:16].replace("T", " "), fv(g, "_createdby_value") or nr, g.get("lam_businessstate") or ""
            if g.get("lam_operation") == "ReleaseSchedule" and g.get("lam_logstatus") == LOG["Completed"]:
                out.append(f"  Approved by {by} on {at} UTC (plan re-released).")
            elif g.get("lam_operation") == "ReleaseSchedule" and "NOT approved" in txt:
                out.append(f"  Refused on {at} UTC (approval attempted by {by}): {txt[:160]}")
            elif g.get("lam_operation") == "ResolveReplan" and g.get("lam_logstatus") == LOG["Completed"]:
                out.append(f"  Conflicts resolved by {by} on {at} UTC: {txt[:160]}")
        L += out or ["  Pending: no approval or refusal recorded."]
    sh = (w.get("lam_partshortages") or "").strip()
    if sh:
        L.append(f"Part shortages on record: {sh[:400]}")
    names = [w["msdyn_name"]] + [k["msdyn_name"] for k in kids]
    flt = " or ".join([f"_lam_workorder_value eq {o['msdyn_workorderid']}" for o in [w] + kids]
                      + [f"contains(description,'{FS_SIG}: field parts for WO {_s(n)}.')" for n in names])
    for c in _s5i_try(lambda: _q(f"incidents?$select=lam_caseid,title,statecode&$filter=lam_casetype eq {CASE_FIELDPARTS} and ({flt})"), []):
        grs = [d for p, d in gr.items() if p in (c.get("title") or "")]
        how = ("resolved" + (f" on goods receipt {grs[0]}" if grs else "")) if c.get("statecode") == 1 else "open" if c.get("statecode") == 0 else (fv(c, "statecode") or nr)
        L.append(f"Field parts case {c.get('lam_caseid') or nr}: {(c.get('title') or '')[:120]} - {how}")
    if L[-1] == ("H", S5I_SECTIONS[5]):
        L.append("No re-plans, shortages or parts cases recorded.")
    # 7. Customer sign-off
    L.append(("H", S5I_SECTIONS[6]))
    if sig:
        L += [f"Signed by: {sig['name']}", f"Role: {sig['role'] or nr} (looked up on the server from the customer's contact record)",
              f"Date and time: {sig['at']}", f"Channel: {sig['channel']}", "Signature:", ("IMG", 60)]
    else:
        L += [f"Awaiting sign-off by {role or nr} ({why}).", "Name: ______________________   Role: ______________________   Date and time (UTC): ______________",
              "Signature:", "", ""]
    # 8. Footer
    L += [("H", S5I_SECTIONS[7]), f"Generated from Dynamics 365 Field Service records on {now:%Y-%m-%d %H:%M} UTC. Work order {wo}."]
    return "Installation service report", L, {"labourHours": total, "tasks": len(tasks), "crew": len(crew), "sections": S5I_SECTIONS,
                                              "taskOrder": [t[2]["msdyn_name"] for t in tasks]}


def _s5i_reports(wid):
    return _q(f"annotations?$select=annotationid,subject,filename,createdon&$filter=_objectid_value eq {wid} and startswith(subject,'{S5I_SR}')"
              "&$orderby=createdon desc")


def _s5i_servicereport(log_id, log, w):
    import base64
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    req, role, why = _s5_signrule(w)
    old = _s5i_reports(wid)
    if any("(install, Signed)" in (n.get("subject") or "") for n in old):
        return _done(log_id, f"WO {wo}: the service report is already signed; the signed version is kept.", failed=True)
    title, lines, meta = _s5i_report(w, None, role, why)
    fname = f"{wo}-SR Draft.pdf"
    aid = _s5_note(wid, f"{S5I_SR} {wo} (install, Draft)",
                   f"Installation service report {wo}-SR, Draft, generated {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC: {meta['tasks']} task WOs, "
                   f"{meta['labourHours']:g} h labour, crew {meta['crew']}.",
                   filename=fname, b64=base64.b64encode(_u53_pdf_doc(title, lines, footer=f"{wo}-SR Draft")).decode(), mime="application/pdf")
    for n in old:
        dv("DELETE", f"annotations({n['annotationid']})")
    if req and _s5_ext(wid).get("lam_customersignoff") != S5A_SIGN["Signed"]:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Open"]})
    _done(log_id, f"Installation service report {wo}-SR (Draft) generated: {meta['tasks']} task WOs, {meta['labourHours']:g} h labour"
                  + (f"; replaces {len(old)} earlier version(s)" if old else "") + (f"; awaiting customer sign-off ({role})." if req else f"; {why}."),
          {"report": {"annotationId": aid, "version": "Draft", "filename": fname}, **meta, "signoff": {"required": req, "role": role, "why": why}})


def _s5i_signoff(log_id, log, w):
    import base64
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    req, role, why = _s5_signrule(w)
    acct = w.get("_msdyn_serviceaccount_value")
    # F37: the signer's role comes from the contact record on the server (same check as /portal/api/signoff), not from the browser
    if rq.get("contactId"):
        ct = _s5i_try(lambda: dv("GET", f"contacts({rq['contactId']})?$select=fullname,jobtitle,_parentcustomerid_value"), None)
        ct = ct if ct and ct.get("_parentcustomerid_value") == acct else None
    else:
        cs = _q(f"contacts?$select=fullname,jobtitle,_parentcustomerid_value&$filter=_parentcustomerid_value eq {acct} and "
                f"fullname eq '{_s(rq.get('signer') or '')}'&$top=1") if acct and rq.get("signer") else []
        ct = cs[0] if cs else None
    if not ct:
        return _done(log_id, f"Sign-off rejected: {rq.get('signer') or 'the signer'} is not a contact of this customer.", failed=True)
    name, jt, channel = ct.get("fullname") or "", (ct.get("jobtitle") or "").strip(), "D365"
    if not rq.get("png"):
        return _done(log_id, "Sign-off needs the signer's name and a signature.", failed=True)
    if _s5_replan_pending(w):
        return _done(log_id, "Re-plan pending: approve or rebuild before closing", failed=True)
    gap = _s5_install_open(w)
    if gap:
        return _done(log_id, f"Not signed: {gap}. No signed report was written.", {"open": gap}, failed=True)
    if req and role and jt.lower() != role.lower():
        audit_log("Field Service Agent", "SignOffRefused", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"signer": name, "role": jt, "roleSource": "contact record (server)", "channel": channel}, {"status": "Refused"},
                  f"WO {wo}: sign-off by {name} ({jt or 'no role'}) refused; role resolved on the server.")
        return _done(log_id, f"Sign-off rejected: {name} ({jt or 'no role'} on the contact record) is not an authorised signer. {why}; "
                             f"the signer must be the customer's {role}. No signed report was written.", failed=True)
    drafts = _s5i_reports(wid)
    if not drafts:
        return _done(log_id, f"WO {wo}: generate the service report before sign-off.", failed=True)
    when = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    sig = {"name": name, "role": jt, "at": when, "channel": channel}
    title, lines, meta = _s5i_report(w, sig, role, why)
    pdf = _u53_pdf_doc(title, lines, image=base64.b64decode(rq["png"].split(",")[-1]), footer=f"{wo}-SR Signed")
    fname = f"{wo}-SR Signed.pdf"
    aid = _s5_note(wid, f"{S5I_SR} {wo} (install, Signed)", f"Installation service report {wo}-SR signed by {name} ({jt}) {when} via {channel}; "
                   "role from the customer's contact record.", filename=fname, b64=base64.b64encode(pdf).decode(), mime="application/pdf")
    ok, out = _s5_close(_wo(wid), f"signed by {name}, {jt}")
    if not ok:
        dv("DELETE", f"annotations({aid})")
        return _done(log_id, f"Not signed: {out} No signed report was written.", failed=True)
    for n in drafts:
        dv("DELETE", f"annotations({n['annotationid']})")
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Signed"], "lam_signedby": f"{name} ({jt}) {when[:16]} via {channel}"[:100]})
    audit_log("Field Service Agent", "CustomerSignature", {"lam_workorder": ("msdyn_workorders", wid)},
              {"signer": name, "role": jt, "roleSource": "contact record (server)", "at": when, "channel": channel},
              {"status": "Signed", "report": fname}, f"WO {wo}: installation service report signed by {name} ({jt}) {when} via {channel}.")
    _done(log_id, f"Installation service report {wo}-SR signed by {name} ({jt}, from the contact record) {when} via {channel}. " + out,
          {"report": {"annotationId": aid, "version": "Signed", "filename": fname}, "signer": sig, **meta})


# ---- UC5.1-13 / UC5.3-13: service report
def s5_servicereport(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _s5_install(w):
        return _s5i_servicereport(log_id, log, w)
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
    if _s5_install(w):
        return _s5i_signoff(log_id, log, w)
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    req, role, why = _s5_signrule(w)
    signer, srole = (rq.get("signer") or "").strip(), (rq.get("role") or "").strip()
    if not signer or not rq.get("png"):
        return _done(log_id, "Sign-off needs the signer's name and a signature.", failed=True)
    if _s5_replan_pending(w):
        return _done(log_id, "Re-plan pending: approve or rebuild before closing", failed=True)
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
            for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid,_msdyn_product_value,msdyn_disableentitlement&$filter=_msdyn_workorder_value eq {wid}"):
                if dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber")["productnumber"] == pn and (
                        p.get("msdyn_disableentitlement") or not _covered(w)):
                    dv("DELETE", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})")
        dv("DELETE", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})")
    for x in _q(f"msdyn_workorderservices?$select=msdyn_workorderserviceid&$filter=_msdyn_workorder_value eq {wid} and msdyn_disableentitlement eq true "
                "and startswith(msdyn_description,'Extra scope')"):
        dv("DELETE", f"msdyn_workorderservices({x['msdyn_workorderserviceid']})")
    for x in _q(f"msdyn_workorderincidents?$select=msdyn_workorderincidentid,msdyn_name&$filter=_msdyn_workorder_value eq {wid} and startswith(msdyn_name,'Scope change')"):
        held.append(x["msdyn_name"])
        dv("DELETE", f"msdyn_workorderincidents({x['msdyn_workorderincidentid']})")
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


def _s5_link_gap_why(eq, g):
    return (f"Coverage unresolved: tool {eq} points to contract {g['lam_contractnumber']} ({str(g['msdyn_startdate'])[:10]}..{str(g['msdyn_enddate'])[:10]}), "
            f"but the contract's covered-tools list does not include {eq}. This is a missing contract link, not 'no coverage'.")


# AY.2: the link gap is found before the WO is first written, so it is created in Review (never Not Covered / Billable / estimate sent)
_s5_prev_propose_coverage = propose_coverage


def propose_coverage(c, asset, cov, agr, cnote, decision):
    cov, agr, cnote, decision, extra = _s5_prev_propose_coverage(c, asset, cov, agr, cnote, decision)
    if cov != "Not Covered" or not c.get("createdon"):
        return cov, agr, cnote, decision, extra
    g = _s5_link_gap(asset["msdyn_customerassetid"], _dtp(c["createdon"]).date())
    if not g:
        return cov, agr, cnote, decision, extra
    why = _s5_link_gap_why(asset.get("lam_equipmentid"), g)
    decision = dict(decision, coverage="under entitlement review", ruleApplied=why + " The work order is held for entitlement review and not billed.",
                    reasonCodes=list(decision.get("reasonCodes") or []) + ["CONTRACT_LINK_MISSING"])
    return "Review", None, why, decision, dict(extra, lam_billingbasis=None, lam_costlimit=None,
                                               lam_customerauth=f"Held: entitlement review (contract {g['lam_contractnumber']} link missing)"[:100])


# BM: the entitlement record is matched on tool + contract + Active + date range containing the event date (never by name)
def _s5_entitlement(asset_id, agr_id, when):
    if not asset_id or not agr_id:
        return None
    day = when.date() if isinstance(when, dt.datetime) else when
    for e in _q(f"entitlements?$select=entitlementid,name,startdate,enddate&$filter=_lam_asset_value eq {asset_id} and "
                f"_lam_agreement_value eq {agr_id} and statecode eq 1&$orderby=startdate desc"):
        s, f = e.get("startdate"), e.get("enddate")
        if (not s or _dtp(s).date() <= day) and (not f or day <= _dtp(f).date()):
            return e
    return None


_s5_prev_propose_coverage_bm = propose_coverage


def propose_coverage(c, asset, cov, agr, cnote, decision):
    cov, agr, cnote, decision, extra = _s5_prev_propose_coverage_bm(c, asset, cov, agr, cnote, decision)
    if cov != "Covered" or not agr:
        return cov, agr, cnote, decision, extra
    when = _dtp(c["lam_alarmtime"]) if c.get("lam_alarmtime") else _dtp(c["createdon"])
    e = _s5_entitlement(asset["msdyn_customerassetid"], agr["msdyn_agreementid"], when)
    if not e:
        return cov, agr, f"{cnote}; no entitlement record on this contract for {when:%Y-%m-%d}", dict(decision, entitlementRecord=None), extra
    return (cov, agr, f"{cnote}; entitlement {e['name']}", dict(decision, entitlementRecord=e["name"]),
            dict(extra, **{"lam_entitlement@odata.bind": f"/entitlements({e['entitlementid']})"}))


_s5_orig_proposewo = fs_proposewo


def s5_proposewo(log_id, log):
    base = _s5_deferred(_s5_orig_proposewo, log_id, log)
    if not base:
        return
    cid = log.get("_lam_incident_value")
    ws = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,lam_entitlementstatus,_msdyn_customerasset_value,createdon&$filter=_msdyn_servicerequest_value eq {cid}&$top=1")
    st = ws[0].get("lam_entitlementstatus") if ws else None
    # created in Review by propose_coverage during this run (a re-run on an existing WO returns no workOrder)
    fresh = st == ENT_ST["Review"] and (base[1] or {}).get("workOrder") == ws[0].get("msdyn_name")
    if not ws or not (st == ENT_ST["Not Covered"] or fresh):
        return _done(log_id, base[0], base[1])
    w = ws[0]
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,createdon")
    g = _s5_link_gap(w["_msdyn_customerasset_value"], _dtp(c["createdon"]).date())
    if not g:
        return _done(log_id, base[0], base[1])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    eq = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=lam_equipmentid")["lam_equipmentid"]
    why = _s5_link_gap_why(eq, g)
    if not fresh:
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


# ---- 5.1.E2 (BE/BF): the SAP SO BOM pre-shipment shortage of an install drives its micro-schedule and flags the blocked task WO
S5A_SO_SHORT = {"54645": "1020045678"}  # demo installs whose SAP sales order has the short install kit (BE); Tool B (KIT_SHORT_TOOLS) as before
S5A_WAITSUB = "Waiting for parts"
_s5_kit_lock = threading.Lock()
_s5_gr_lock = threading.Lock()


def _s5_shortages(wid):
    """{part: {part, qty, eta, task, step, so, reason, gr, received}} from the install's SAP rows. The latest PreShipmentShortage row per part
    wins (a changed projected ship date replaces the old one); a GoodsReceipt for the part after it closes it (gr = receipt document)."""
    out = {}
    for r in _q("lam_integrationlogs?$select=lam_operation,lam_request,lam_response,createdon&$filter=_lam_workorder_value eq "
                f"{wid} and (lam_operation eq 'PreShipmentShortage' or lam_operation eq 'GoodsReceipt')&$orderby=createdon asc"):
        rq = _s5i_json(r.get("lam_request"))
        if r.get("lam_operation") == "PreShipmentShortage":
            for x in rq.get("shortages") or []:
                if not x.get("part"):
                    continue
                m = re.match(r"Step (\d+)", x.get("neededForTask") or "")
                out[x["part"]] = {"part": x["part"], "qty": x.get("qty") or 1, "eta": _d(x.get("projectedShipDate")), "task": x.get("neededForTask") or "",
                                  "step": int(m.group(1)) if m else None, "so": rq.get("salesOrder") or "", "reason": x.get("reason") or "",
                                  "gr": None, "received": None}
        elif rq.get("part") in out and _s5i_json(r.get("lam_response")).get("document"):  # the SAP receipt (not the agent request log)
            out[rq["part"]].update(gr=_s5i_json(r.get("lam_response"))["document"], received=_d(rq.get("receivedOn") or r.get("createdon")))
    return out


def _s5_steps_of(win, pn, x):
    """Plan steps that need part pn: from the service tasks' parts, else the step the SAP row names."""
    ns = sorted(n for n, v in win.items() if pn in (v.get("parts") or ""))
    return ns or ([x["step"]] if x.get("step") in win else [])


def _s5_kitplan(w, call):
    """BF.1: run a micro-schedule build / re-plan of an install with the kit supply read from its open SAP shortage rows instead of the static
    Tool B table, so a step whose part is short never starts before the part's projected ship date (work that doesn't need it may be pulled
    ahead). Installs without shortage rows plan exactly as before."""
    sh = _s5_shortages(w["msdyn_workorderid"]) if _s5_install(w) and w.get("_msdyn_customerasset_value") else {}
    if not sh:
        return call()
    eq = _asset(w["_msdyn_customerasset_value"]).get("lam_equipmentid")
    sup = {pn: {"onHand": 0, "nextSupply": x["eta"].isoformat(), "plant": "4100",
                "reason": f"SAP SO {x['so']} pre-shipment BOM check" + (f": {x['reason']}" if x["reason"] else "")}
           for pn, x in sh.items() if not x["gr"] and x["eta"]}
    g = globals()
    with _s5_kit_lock:
        old = g["KIT_SUPPLY"], g["KIT_SHORT_TOOLS"]
        g["KIT_SUPPLY"], g["KIT_SHORT_TOOLS"] = sup, {eq}
        try:
            return call()
        finally:
            g["KIT_SUPPLY"], g["KIT_SHORT_TOOLS"] = old


def _s5_kitcite(wid, sh=None):
    """BF.1: one line citing each SAP shortage and where the plan put the step that needs it."""
    sh = _s5_shortages(wid) if sh is None else sh
    if not sh:
        return ""
    win = _windows(wid)
    out = []
    for pn, x in sh.items():
        for n in _s5_steps_of(win, pn, x):
            if x["gr"]:
                out.append(f"Step {n}: {pn} received {x['gr']}" + (f" {x['received']}" if x["received"] else "") + f" (SO {x['so']}), no longer waits")
            else:
                out.append(f"Step {n} after {pn} ETA {x['eta']} (SO {x['so']})" + (f", starts {win[n]['start']:%Y-%m-%d}" if n in win else ""))
    return ("SAP SO BOM shortage: " + "; ".join(out) + ".") if out else ""


def _s5_kitcite_action(wid, cite):
    """Append the shortage citation to the latest Micro-Schedule agent action (the AI output on the install Gantt)."""
    aid = cite and _latest_action(wid, AGENT_MICRO)
    if not aid:
        return
    try:
        a = dv("GET", f"lam_agentactions({aid})?$select=lam_output")
        if cite not in (a.get("lam_output") or ""):
            dv("PATCH", f"lam_agentactions({aid})", {"lam_output": ((a.get("lam_output") or "").rstrip() + " " + cite).strip()})
    except RuntimeError as e:
        logging.warning("s5a: shortage citation on agent action %s not written: %s", aid, e)


def _s5_waitsub():
    """BF.6: the OOB work order substatus 'Waiting for parts' under system status Scheduled (created if missing)."""
    return _by_name("msdyn_workordersubstatuses", "msdyn_workordersubstatusid", S5A_WAITSUB,
                    {"msdyn_systemstatus": WO_SYS["Scheduled"], "msdyn_defaultsubstatus": False})


def _s5_flag_tasks(w, sh=None):
    """BF.3 / BF.4 / BF.6: the task WO of a step whose part is short reads 'Waiting for <part> x<qty>, SAP projected <date>, SO <so>' and carries
    substatus Waiting for parts; once the part is received it reads 'received GR-...' and the substatus is cleared. Returns the task WOs touched."""
    wid = w["msdyn_workorderid"]
    sh = _s5_shortages(wid) if sh is None else sh
    if not sh:
        return []
    win = _windows(wid)
    nav, sub, done = nav_of("msdyn_workorder", "msdyn_substatus"), None, []
    for k in _q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,msdyn_systemstatus,lam_partshortages,_msdyn_substatus_value"
                f"&$filter=_msdyn_parentworkorder_value eq {wid}"):
        m = re.search(r" phase \d+ - Task (\d+):", k.get("msdyn_workordersummary") or "")
        hit = [x for pn, x in sh.items() if m and int(m.group(1)) in _s5_steps_of(win, pn, x)]
        if not hit:
            continue
        wait = any(not x["gr"] for x in hit)
        line = "; ".join((f"{x['part']} \u00d7{x['qty']} received {x['gr']}" + (f" {x['received']}" if x["received"] else "") + f" (SO {x['so']})") if x["gr"]
                         else f"Waiting for {x['part']} \u00d7{x['qty']}, SAP projected {x['eta']}, SO {x['so']}" for x in hit)
        if k.get("lam_partshortages") != line:
            dv("PATCH", f"msdyn_workorders({k['msdyn_workorderid']})", {"lam_partshortages": line})
        try:
            if wait and k.get("msdyn_systemstatus") == WO_SYS["Scheduled"]:
                sub = sub or _s5_waitsub()
                if k.get("_msdyn_substatus_value") != sub:
                    dv("PATCH", f"msdyn_workorders({k['msdyn_workorderid']})", {f"{nav}@odata.bind": f"/msdyn_workordersubstatuses({sub})"})
            elif not wait and k.get("_msdyn_substatus_value"):
                sub = sub or _s5_waitsub()
                if k["_msdyn_substatus_value"] == sub:
                    dv("DELETE", f"msdyn_workorders({k['msdyn_workorderid']})/{nav}/$ref")
        except RuntimeError as e:
            logging.warning("s5a: substatus %s on task WO %s not set: %s", S5A_WAITSUB, k["msdyn_name"], e)
        done.append(k["msdyn_name"])
    return done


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
    body = {"title": f"Install visibility: {asset['msdyn_name']} (WO {wo})", "lam_caseid": cno, "ticketnumber": cno, "lam_casetype": S5A_CASE_VIS, "caseorigincode": 3,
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
    # 5.1.E2: SAP's pre-shipment BOM check finds the short install kit on Tool B (KIT_SHORT_TOOLS) and, from the S5 packet (BE), on the 54645
    # sales order (S5A_SO_SHORT); the row is linked to the new install WO and drives its micro-schedule (BF)
    short = []
    if eq in KIT_SHORT_TOOLS or eq in S5A_SO_SHORT:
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
                          ("msdyn_functionallocation", "msdyn_functionallocations", asset.get("_msdyn_functionallocation_value")),
                          ("msdyn_priority", "msdyn_priorities", _priority())):
        _bind(body, "msdyn_workorder", attr, es, rid)
    # CG: the tool's warranty entitlement (e.g. ENT-54645-WAR) on the install WO's Entitlement lookup
    ent = _q(f"entitlements?$select=entitlementid&$filter=_lam_asset_value eq {asset['msdyn_customerassetid']} and endswith(name,'-WAR')&$top=1")
    if ent:
        body["lam_entitlement@odata.bind"] = f"/entitlements({ent[0]['entitlementid']})"
    wid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", body)["msdyn_workorderid"]
    audit_log("SAP S/4HANA", "ShipmentConfirmation", {"lam_workorder": ("msdyn_workorders", wid)},
              {"equipment": eq, "delivery": rq.get("delivery") or "80012345", "shipDate": str(ship), "soldTo": fv(asset, "_msdyn_account_value"),
               "config": asset.get("lam_configasshipped")},
              {"installWorkOrder": wno, "moveIn": str(movein)}, f"Shipment of {eq} confirmed in SAP: install WO {wno} created with warranty entitlement.")
    if short:
        so = rq.get("salesOrder") or S5A_SO_SHORT.get(eq) or f"10200{stable_num(eq, 'so', digits=5):05d}"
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
    with _s5_gr_lock:  # BG: one receipt at a time, so a double press can't create two INST-02 WOs
        return _s5_goodsreceipt(log_id, log)


def _s5_goodsreceipt(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    pn = rq.get("part") or S5A_KIT
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_instructions,msdyn_workordersummary&$filter=_msdyn_parentworkorder_value eq {wid}")
    ex = [k for k in kids if "rule INST-02" in (k.get("msdyn_instructions") or "") and pn in (k.get("msdyn_workordersummary") or "")]
    prior = [r for r in _q("lam_integrationlogs?$select=lam_request,lam_response&$filter=lam_operation eq 'GoodsReceipt' and lam_logstatus eq 520000004 and "
                           f"_lam_workorder_value eq {wid} and lam_integrationlogid ne {log_id}")
             if _s5i_json(r.get("lam_request")).get("part") == pn and _s5i_json(r.get("lam_response")).get("document")]
    if ex or prior:
        doc = _s5i_json(prior[-1].get("lam_response")).get("document") if prior else None
        return _done(log_id, f"Part {pn} already received" + (f" ({doc})" if doc else "") + " for this install"
                     + (f": rule INST-02 WO {ex[0]['msdyn_name']} exists" if ex else "") + " (no duplicate).",
                     {"workOrder": ex[0]["msdyn_name"] if ex else None, "receipt": doc})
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
    w1 = _d(w.get("msdyn_datewindowend"))
    # BH.3: the simulated receipt is dated on/after the SAP projected ship date inside the install window (never before move-in)
    x = _s5_shortages(wid).get(pn) or {}
    rdate = _d(rq.get("receivedOn")) or max(d for d in (today, x.get("eta"), _d(w.get("lam_moveindate"))) if d)
    if w1 and rdate > w1 and not rq.get("receivedOn"):
        rdate = today
    qty = x.get("qty") or 1
    # first free shift on/after the receipt inside the install window, same crew and booking helper as release
    w0 = max(rdate, _d(w.get("lam_moveindate")) or rdate)
    w1 = w1 or (w0 + dt.timedelta(days=45))
    crew, res = _s5_crew(wid)
    # CI: book on the receipt day, or the day of the step that needs the part when later, and before customer acceptance;
    # free crew first, then other eligible engineers (same skill, badge, export class); else today's first free crew shift
    win = _windows(wid)
    need = [v["start"].date() for v in win.values() if pn in (v.get("parts") or "")]
    acc = [v["start"].date() for v in win.values() if re.search(r"acceptance", v.get("name") or "", re.I)]
    t0, t1 = max([rdate] + need), (min(acc) - dt.timedelta(days=1)) if acc else w1
    asset = _asset(w["_msdyn_customerasset_value"]) if w.get("_msdyn_customerasset_value") else {}
    model = _model(asset) if asset else ""
    fab = _fab_of(asset.get("_msdyn_functionallocation_value") or w.get("_msdyn_functionallocation_value")) if asset else ""
    elig = lambda r: (not model or (any(c in r["chars"] for c in (f"{model} L2", f"{model} L3")) and f"Badge-{fab}" in r["chars"]
                                    and f"ExportControl-{EXPORT_REQ.get(model, 'EC-2')}" in r["chars"]))
    keys = {r["lam_resourcekey"] for r in crew}
    pool = crew + [r for r in res.values() if r["lam_resourcekey"] not in keys and re.match(r"(ENG|LSP)-", r["lam_resourcekey"] or "") and elig(r)]
    slot, d, team, fallback = None, t0, crew, False
    while d <= t1 and not slot:
        s0 = dt.datetime.combine(d, dt.time())
        s1 = s0 + dt.timedelta(hours=SHIFT_HOURS)
        if s1 > dt.datetime.utcnow():
            free = [r for r in pool if not _busy(r["bookableresourceid"], s0, s1)]
            if len(free) >= max(1, len(crew)):
                slot, team = (s0, s1), free[:max(1, len(crew))]
        d += dt.timedelta(days=1)
    d = w0
    while d <= w1 and not slot:
        s0 = dt.datetime.combine(d, dt.time())
        s1 = s0 + dt.timedelta(hours=SHIFT_HOURS)
        if s1 > dt.datetime.utcnow() and not any(_busy(r["bookableresourceid"], s0, s1) for r in crew):
            slot, team, fallback = (s0, s1), crew, True
        d += dt.timedelta(days=1)
    body = {"msdyn_name": name, "msdyn_instructions": f"{FS_SIG}: rule INST-02 short part received -> install WO",
            "msdyn_workordersummary": f"Install short part {pn} {p[0]['name']} received {rdate} ({gr}): fit kit, leak check, re-run step 5 checks.",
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
    _add_part(kid, p[0], qty)
    if slot:
        for r in team:
            _book(f"{name} {r['lam_resourcekey']} {slot[0].date()}", r["bookableresourceid"], kid, slot[0], slot[1])
        booked = (f" Booked {slot[0].date()} for {', '.join(r['name'] for r in team)} "
                  + (f"(first free shift in the install window: nobody eligible was free {t0}..{t1}, before customer acceptance)." if fallback else
                     "(" + ("install crew" if team == crew else "eligible engineers, install crew busy") + f"; part needed from {t0}, before customer acceptance)."))
    else:
        booked = f" No free crew shift in the install window {w0}..{w1}: left unscheduled for the planner."
    audit_log("SAP S/4HANA", "GoodsReceipt", {"lam_workorder": ("msdyn_workorders", wid)},
              {"part": pn, "qty": qty, "plant": "4100", "for": f"WO {wo}", "receivedOn": rdate.isoformat(), "salesOrder": x.get("so") or None},
              {"document": gr}, f"Goods receipt {gr}: {pn} for install WO {wo}, received {rdate}; rule INST-02 created WO {name}.")
    closed = [c["lam_caseid"] for c in _s5_fp_cases([w] + kids)
              if pn in (c.get("title") or "") and _s5_resolve_case(c, f"Part received: {gr} \u2192 WO {name}")]
    sh = (w.get("lam_partshortages") or "")
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_partshortages": (f"{pn} RECEIVED {rdate} ({gr}) -> WO {name}. " + sh)[:4000]})
    flagged = _s5_flag_tasks(w) if x else []  # BF.4 / BF.6: the blocked task WO now reads 'received GR-...' and leaves Waiting for parts
    _done(log_id, f"Goods receipt {gr} for {pn} (received {rdate}): Lam rule INST-02 created WO {name} to install it (child of {wo})." + booked
          + (f" Field parts case {', '.join(closed)} resolved." if closed else "")
          + (f" Task WO {', '.join(flagged)} no longer waiting for parts." if flagged else ""), {"workOrder": name})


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
# positions and part numbers as the tool's As-maintained 3D tab (bom3d.html) draws them, so both screens agree
S5A_BOM_PARTS = {"chamber": ("Process chamber", "(synthetic) 715-KGX-CHB-01"), "liner": ("Chamber liner", "(synthetic) 715-KGX-LNR-C"),
                 "esc": ("Electrostatic chuck (ESC)", "(synthetic) 839-KGX-ESC-02"), "rf": ("RF generator", "(synthetic) 660-KGX-RFG-01"),
                 "turbo": ("Turbo pump", "853-55120-001"), "vtm": ("Vacuum transfer module", "(synthetic) 715-VTM-L6-01"),
                 "vtmrobot": ("Vacuum robot", "(synthetic) 810-VTM-RBT-01"), "airlock": ("Airlock", "(synthetic) 715-ALK-01"),
                 "efem": ("EFEM enclosure", "(synthetic) 715-EFM-01"), "efemrobot": ("Atmospheric robot", "(synthetic) 810-ATM-RBT-01"),
                 "lp": ("Load port", "(synthetic) 715-LPT-01")}


def _s5_rev(s):
    m = re.search(r"revision\s+([A-Z])\b", s or "", re.I)
    return m.group(1).upper() if m else None


def _s5_positions(eq, cfg, rev):
    m = re.search(r"(\d+)\s*PMs?", cfg or "")
    n = max(1, min(6, int(m.group(1)) if m else 6))
    kids = [("efem", "EFEM"), ("efemrobot", "EFEM"), ("lp", "LP1"), ("lp", "LP2"), ("lp", "LP3"), ("airlock", "AL-A"), ("airlock", "AL-B"),
            ("vtm", "VTM"), ("vtmrobot", "VTM")] + [(t, f"PM{i}") for i in range(1, n + 1) for t in ("chamber", "liner", "esc", "rf", "turbo")]
    out = []
    for t, mod in kids:
        h = 0
        for ch in eq + mod + t:
            h = (h * 31 + ord(ch)) % 99991
        ser = {"turbo": "TP", "esc": "ESC", "rf": "RFG", "liner": "LNR", "chamber": "CHB"}.get(t, "SN") + f"-{eq}-{h:05d}"
        name = S5A_BOM_PARTS[t][0] + (f" {mod[2:]}" if t == "lp" else f" {mod[3:]}" if t == "airlock" else "")
        out.append({"position": f"{mod} {name}", "value": f"{S5A_BOM_PARTS[t][1]} s/n {ser} rev {rev or '-'}"})
    return out


S5A_NOT_DEBRIEFED = "as-shipped default: not yet debriefed"


def _s5_install_ctx(w):
    """Install WO -> (tool, child WOs, task WOs in task order) for the acceptance and its read-only preview."""
    wid = w["msdyn_workorderid"]
    a = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=msdyn_customerassetid,msdyn_name,lam_equipmentid,lam_configasshipped,"
                  "lam_asmaintainedbom,lam_asshippedbom")
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_instructions,msdyn_workordersummary,msdyn_systemstatus,"
              f"msdyn_timetopromised,msdyn_completedon&$filter=_msdyn_parentworkorder_value eq {wid}")
    tasks = sorted([(int(m.group(2) or m.group(1)), k) for k in kids
                    for m in [re.search(r" phase (\d+) - (?:Task (\d+):)?", k.get("msdyn_workordersummary") or "")] if m], key=lambda t: t[0])
    return a, kids, tasks


def _s5_install_compare(a, tasks, acc_name=None):
    """As-shipped positions (Teamcenter, simulated) vs the installed values the task debriefs recorded, in task order; read-only."""
    shipped = a.get("lam_configasshipped") or "as shipped"
    # installed configuration: what the task debriefs recorded (build tasks 4 and 6, acceptance task 8), in task order; else the as-shipped values
    drq, used, pos_in, pos_src, cfg_src = {}, [], {}, {}, None
    for n, k in tasks:
        for d in _q(f"lam_integrationlogs?$select=lam_operation,lam_request,createdon&$filter=_lam_workorder_value eq {k['msdyn_workorderid']} and "
                    f"(lam_operation eq 'Debrief' or lam_operation eq 'Settle' or lam_operation eq 'S5bWarrantyDebrief') and "
                    f"lam_logstatus eq {LOG['Completed']}&$orderby=createdon asc"):
            try:
                q = json.loads(d.get("lam_request") or "{}")
            except ValueError:
                continue
            got = False
            if q.get("installed") or q.get("configuration"):
                drq["installed"], got, cfg_src = q.get("installed") or q.get("configuration"), True, k["msdyn_name"]
            for pos, val in (q.get("positions") or {}).items():
                if str(val or "").strip():
                    pos_in[str(pos).strip()], got = str(val).strip(), True
                    pos_src[str(pos).strip()] = k["msdyn_name"]
            if got and k["msdyn_name"] not in used:
                used.append(k["msdyn_name"])
    if used:
        installed = drq.get("installed") or shipped
        source = "debrief of task WO" + ("s " if len(used) > 1 else " ") + ", ".join(used)
    else:
        installed = shipped
        source = f"as-shipped default: no task debrief (build tasks or acceptance task {acc_name or '-'}) records an installed configuration"
    r = _s5_rev(a.get("lam_asshippedbom")) or _s5_rev(a.get("lam_asmaintainedbom"))
    sp = _s5_positions(a.get("lam_equipmentid") or "", shipped, r)
    ip = {p["position"]: p for p in _s5_positions(a.get("lam_equipmentid") or "", installed, r)}
    src = {p: (f"debrief of {cfg_src} (configuration {installed})" if cfg_src else S5A_NOT_DEBRIEFED) for p in ip}
    canon = {p["position"].lower(): p["position"] for p in sp}
    for pos, val in pos_in.items():
        cp = canon.get(pos.lower(), pos)
        ip[cp] = {**ip.get(cp, {"position": cp}), "value": val}
        src[cp] = f"debrief of {pos_src[pos]}"
    positions = [{"position": p["position"], "asShipped": p["value"], "asInstalled": ip.get(p["position"], {}).get("value", "not installed"),
                  "installedFrom": src.get(p["position"], f"debrief of {cfg_src} (configuration {installed})" if cfg_src else S5A_NOT_DEBRIEFED),
                  "match": ip.get(p["position"], {}).get("value") == p["value"]} for p in sp]
    positions += [{"position": k, "asShipped": "not shipped", "asInstalled": v["value"], "installedFrom": src.get(k, ""), "match": False}
                  for k, v in ip.items() if k not in {p["position"] for p in sp}]
    diffs = [] if installed.replace(" ", "").lower() == shipped.replace(" ", "").lower() else [f"configuration {installed} differs from as-shipped {shipped}"]
    diffs += [f"{p['position']}: installed {p['asInstalled']} vs shipped {p['asShipped']}" for p in positions if not p["match"]]
    return {"shipped": shipped, "installed": installed, "source": source, "revision": r, "positions": positions, "diffs": diffs}


def s5_installconfigview(log_id, log):
    """BJ (POC 5.1.6): read-only as-shipped vs installed for the install WO panel, before acceptance. Writes nothing but this log."""
    w = _wo(log["_lam_workorder_value"])
    a, kids, tasks = _s5_install_ctx(w)
    c = _s5_install_compare(a, tasks, tasks[-1][1]["msdyn_name"] if tasks else None)
    nd = sum(1 for p in c["positions"] if p["installedFrom"] != S5A_NOT_DEBRIEFED)
    _done(log_id, (f"As-shipped vs installed for {a.get('lam_equipmentid') or ''} (WO {w['msdyn_name']}): {len(c['positions'])} positions read from Teamcenter "
                   f"(simulated); {nd} recorded by a task debrief, {len(c['positions']) - nd} as-shipped default (not yet debriefed). Nothing recorded or accepted."),
          {"positions": c["positions"], "source": c["source"], "installed": c["installed"], "asShipped": c["shipped"], "revision": c["revision"] or "-",
           "tasks": len(tasks), "preview": True})


INTERNAL.update({"fsagent.installconfigview": s5_installconfigview})


def s5_installacceptance(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    a, kids, tasks = _s5_install_ctx(w)
    kit = [k for k in kids if "rule INST-02" in (k.get("msdyn_instructions") or "")]
    # gate: every task (phase) WO before the acceptance task is completed
    if not tasks:
        return _done(log_id, f"Acceptance of WO {wo} refused: release the micro-schedule first (no task work orders).", failed=True)
    acc = tasks[-1][1]
    open_ = [f"task {n}" for n, k in tasks[:-1] if k.get("msdyn_systemstatus") not in (WO_SYS["Completed"], S5A_WO_CLOSED)]
    if open_:
        return _done(log_id, f"Acceptance of WO {wo} refused: {', '.join(open_)} not completed ({', '.join(k['msdyn_name'] for n, k in tasks[:-1] if f'task {n}' in open_)}). "
                             f"Complete tasks 1-{tasks[-1][0] - 1} before acceptance.", {"open": open_}, failed=True)
    c = _s5_install_compare(a, tasks, acc["msdyn_name"])
    shipped, installed, source, r, positions, diffs = c["shipped"], c["installed"], c["source"], c["revision"], c["positions"], c["diffs"]
    idate = ((acc.get("msdyn_completedon") or acc.get("msdyn_timetopromised") or "")[:10]) or dt.date.today().isoformat()
    base = (a.get("lam_asshippedbom") or a.get("lam_asmaintainedbom") or "As-shipped BOM").split("\n")[0]
    bom = (f"As-maintained baseline at install acceptance {idate} (WO {wo}; installed configuration from the {source}): {base}" +
           (f"; BOM revision {r}" if r and not _s5_rev(base) else "") +
           (f"; short kit {S5A_KIT} fitted on WO {kit[0]['msdyn_name']}" if kit else "") + ".")
    res = {"diffs": diffs, "positions": positions, "source": source, "installed": installed, "asShipped": shipped, "revision": r or "-",
           "installDate": idate, "acceptanceTask": acc["msdyn_name"], "confirmed": not diffs}
    if diffs:
        dv("POST", "lam_ibchangereviews", {"lam_name": f"{a['lam_equipmentid']}: install acceptance difference (WO {wo})"[:100], "lam_reviewstatus": IB_PENDING,
                                           "lam_workorder@odata.bind": f"/msdyn_workorders({wid})", "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})",
                                           "lam_proposedchange": bom, "lam_conflict": "; ".join(diffs)})
    else:
        dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", {"lam_configasmaintained": installed, "lam_asmaintainedbom": bom,
                                                                          "lam_installdate": idate, "lam_toolstatus": TOOL_UP})
        dv("POST", "lam_ibchangereviews", {"lam_name": f"{a['lam_equipmentid']}: install acceptance baseline (WO {wo}) - auto-applied"[:100],
                                           "lam_reviewstatus": S5A_IB_ACCEPTED, "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
                                           "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})", "lam_proposedchange": bom,
                                           "lam_conflict": "No conflict: installed configuration matches the as-shipped baseline."})
        tc = f"TC-AM-{stable_num(wo, 'acc', digits=6):06d}"
        audit_log("Teamcenter", "AsMaintainedBaseline", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"equipment": a["lam_equipmentid"], "asShipped": shipped, "installed": installed, "bom": bom, "positions": len(positions), "source": source},
                  {"changeNotice": tc}, f"Install acceptance of {a['lam_equipmentid']}: as-maintained baseline {tc} released.")
        for k in kids:
            _s5_complete(k["msdyn_workorderid"])
        _s5_complete(wid)
    n_ok = sum(1 for p in positions if p["match"])
    _done(log_id, (f"Acceptance of {a['lam_equipmentid']}: installed {installed} vs as-shipped {shipped}, {n_ok} of {len(positions)} positions match - "
                   + (f"MATCH; as-maintained baseline recorded in the installed base and Teamcenter (install date {idate}, task {acc['msdyn_name']}); install WOs completed."
                      if not diffs else "NOT CONFIRMED; baseline not written, difference routed to the data steward: " + "; ".join(diffs))), res)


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
    body = {"title": (rq.get("subject") or f"{asset['msdyn_name']}: {text[:80]}")[:200], "lam_caseid": cno, "ticketnumber": cno,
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
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,title,lam_alarmid,lam_alarmtime,lam_urgency,statecode,_lam_asset_value,description")
    if _q(f"msdyn_workorders?$select=msdyn_name&$filter=_msdyn_servicerequest_value eq {cid}&$top=1"):
        return _done(log_id, f"Case {c['lam_caseid']} already has a work order.", failed=True)
    if _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {cid} and startswith(subject,'Case accepted')&$top=1"):
        return _done(log_id, f"Case {c['lam_caseid']} already accepted.")
    who = _who(log)
    checks = []
    if c.get("_lam_asset_value"):
        asset = _asset(c["_lam_asset_value"])
        # CJ: an alarm case is judged on the alarm date, like the alarm intake and ProposeWO
        cov, agr, note, _ = coverage_decision(asset, _dtp(c["lam_alarmtime"]).date() if c.get("lam_alarmtime") else dt.date.today())
        checks.append(f"tool {asset['msdyn_name']} at {fv(asset, '_msdyn_functionallocation_value') or 'site on record'}")
        checks.append(f"coverage {cov}" + (f" (contract {agr.get('lam_contractnumber')})" if agr else ""))
    checks.append(f"urgency {fv(c, 'lam_urgency') or 'Standard'}")
    dup = [x["lam_caseid"] for x in _q(f"incidents?$select=lam_caseid&$filter=_lam_asset_value eq {c.get('_lam_asset_value')} and statecode eq 0 and incidentid ne {cid}")] \
        if c.get("_lam_asset_value") else []
    checks.append("no other open case on the tool" if not dup else f"related open case(s) {', '.join(dup)} noted")
    txt = f"Reviewed and accepted by {who} {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC: " + "; ".join(checks) + ". No work order yet: the agent may now propose one."
    _s5_note(None, f"Case accepted by {who}", txt, case_id=cid)
    if log.get("_createdby_value"):
        try:
            dv("PATCH", f"incidents({cid})", {"ownerid@odata.bind": f"/systemusers({log['_createdby_value']})"})
        except Exception as e:  # the acceptance stands even if the owner can't be set
            logging.warning("AcceptCase owner %s: %s", c.get("lam_caseid"), e)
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
    rows = _s5_shortages(wid) if _s5_install(w) else {}
    for pn, x in rows.items():  # BF: the install's SAP shortage rows (latest ETA, receipts) decide; the WO text is the fallback
        for n in ([] if x["gr"] or not x["eta"] else _s5_steps_of(win, pn, x)):
            if x["eta"] > win[n]["start"].date():
                out.append({"type": "Dependency", "resource": "", "text": f"Step {n} starts {win[n]['start']:%Y-%m-%d} before kit {pn} lands {x['eta']} (SAP SO {x['so']})"})
    for n, x in sorted(win.items()) if not rows else ():
        pm = PART_RE.search(x.get("parts") or "")
        if pm and pm.group(1) in sh and "RECEIVED" not in sh:
            md = re.search(re.escape(pm.group(1)) + r".{0,200}?next supply (\d{4}-\d\d-\d\d)", sh)
            if md and _d(md.group(1)) > x["start"].date():
                out.append({"type": "Dependency", "resource": "", "text": f"Step {n} starts {x['start']:%Y-%m-%d} before kit {pm.group(1)} lands {md.group(1)}"})
    return out, win


def _s5_slips(wid, win=None):
    """Released task WOs whose promised window is later than their planned step -> {step: (days, kid)}. Completed tasks don't slip."""
    win = _windows(wid) if win is None else win
    out = {}
    for k in _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,msdyn_timefrompromised,msdyn_timetopromised,msdyn_systemstatus"
                f"&$filter=_msdyn_parentworkorder_value eq {wid}"):
        m = re.search(r" phase \d+ - Task (\d+):", k.get("msdyn_workordersummary") or "")
        n = int(m.group(1)) if m else None
        if n not in win or k.get("msdyn_systemstatus") in (WO_SYS["Completed"], S5A_WO_CLOSED) or not k.get("msdyn_timefrompromised"):
            continue
        days = max(((_d(k.get(c)) or ref.date()) - ref.date()).days for c, ref in (("msdyn_timefrompromised", win[n]["start"]), ("msdyn_timetopromised", win[n]["end"])))
        if days > 0:
            out[n] = (days, k)
    return out


def _s5_stepslip(log_id, w, n):
    """5.1.5: task WO n was moved later than its planned step. Propose a re-plan: step n moves by the slip, the later steps are pushed back in
    sequence, earlier steps stay. Only the plan (parent service tasks) changes; task WOs, bookings and move-in wait for approval."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    win = _windows(wid)
    slip = _s5_slips(wid, win).get(n)
    if not slip:
        return _done(log_id, f"WO {wo}: task {n} is not later than its planned step; nothing to re-plan.", failed=True)
    days, kid = slip
    tasks = {int(t["msdyn_lineorder"]): t for t in _q("msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_lineorder,msdyn_description"
                                                       f"&$filter=_msdyn_workorder_value eq {wid}") if t.get("msdyn_lineorder") is not None}
    bm = re.search(r"Plan basis: move-in (\d{4}-\d\d-\d\d); (.+?) step \d+", tasks[n].get("msdyn_description") or "")
    day0 = _d(bm.group(1)) if bm else min(x["start"] for x in win.values()).date()

    def off(t):
        return (t.date() - day0).days * SHIFT_HOURS + t.hour + t.minute / 60.0
    new, cur = {}, None
    for k, x in sorted(win.items(), key=lambda i: i[1]["start"]):
        a, b = off(x["start"]), off(x["end"])
        if k == n:
            a2 = a + days * SHIFT_HOURS
        elif cur is not None and x["start"] >= win[n]["start"]:
            a2 = max(a, cur)
        else:
            continue
        new[k] = (a2, a2 + (b - a))
        cur = new[k][1]
    moves = []
    for k, (a2, b2) in sorted(new.items()):
        s, e = _wt(day0, a2), _wt(day0, b2, end=True)
        if s == win[k]["start"]:
            continue
        moves.append(f"Step {k}: {_iso(win[k]['start'])[:16]} -> {_iso(s)[:16]}")
        d = tasks[k].get("msdyn_description") or ""
        d = re.sub(r"^Planned: \S+ -> \S+ \(shift day \d+,", f"Planned: {_iso(s)} -> {_iso(e)} (shift day {int(a2 // SHIFT_HOURS) + 1},", d)
        dv("PATCH", f"msdyn_workorderservicetasks({tasks[k]['msdyn_workorderservicetaskid']})", {"msdyn_description": d})
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Re-plan Proposed"]})
    f0 = max(x["end"] for x in win.values())
    f1 = max([f0] + [_wt(day0, b2, end=True) for _, b2 in new.values()])
    proc = bm.group(2) if bm else w.get("lam_procedureref")
    later = len([k for k in new if k != n])
    out = (f"RE-PLAN for the task {n} slip: task WO {kid['msdyn_name']} promised {kid['msdyn_timefrompromised'][:10]} to {(kid.get('msdyn_timetopromised') or '')[:10]}, "
           f"{days} day(s) after its planned step ({win[n]['start']:%Y-%m-%d}). Step {n} moved {days} day(s) and {later} later task(s) pushed back in sequence; "
           f"earlier tasks unchanged; finish {f0:%Y-%m-%d} now {f1:%Y-%m-%d} ({len(moves)} task(s) moved). Moves: " + "; ".join(moves))
    agent_action(f"Micro-Schedule: WO {wo} re-plan", AGENT_MICRO,
                 {"workOrder": wo, "procedure": proc, "moveIn": day0.isoformat(), "slip": {"step": n, "taskWorkOrder": kid["msdyn_name"], "days": days,
                                                                                           "promisedFrom": kid.get("msdyn_timefrompromised"),
                                                                                           "promisedTo": kid.get("msdyn_timetopromised")}},
                 out, 0.9, wo_id=wid, human=None, ref=f"WO {wo}")
    conf, _ = _s5_conflicts(_wo(wid))
    nk = len(_q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}"))
    txt = (f"Task slip: step {n} task WO {kid['msdyn_name']} is {days} day(s) late. Re-plan PROPOSED, not applied: {nk} task WOs, their crew bookings "
           f"and the customer move-in stay unchanged until a planner approves. ")
    txt += ("Conflicts: " + "; ".join(c["type"] + ": " + c["text"] for c in conf) + ". Approval is blocked until they are resolved.") if conf else "No conflicts: crew free, eligible, kit in time."
    _s5_note(wid, f"Re-plan proposed (task slip step {n} +{days} d)", txt + "\n\n" + out)
    _done(log_id, txt, {"conflicts": conf, "step": n, "days": days, "moves": moves})


def _s5_partplan(log_id, w, pn):
    """BF.5: the SAP shortage of part pn changed against a released plan. Late (a step that needs pn starts before its ETA): those steps move to
    the ETA and the later steps are pushed back in sequence. Received / earlier ETA: the remaining steps are re-sequenced in procedure order from
    the part date, pulling the waiting step forward. Proposed only, through the same Re-plan Proposed / approve flow as a task slip."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    x = _s5_shortages(wid).get(pn)
    win = _windows(wid)
    need = set(_s5_steps_of(win, pn, x)) if x else set()
    floor = (x["received"] or x["eta"]) if x and x["gr"] else (x or {}).get("eta")
    if not need or not floor:
        return _done(log_id, f"WO {wo}: no SAP shortage of {pn} against a planned step; nothing to re-plan.", failed=True)
    tasks = {int(t["msdyn_lineorder"]): t for t in _q("msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_lineorder,msdyn_description"
                                                       f"&$filter=_msdyn_workorder_value eq {wid}") if t.get("msdyn_lineorder") is not None}
    bm = re.search(r"Plan basis: move-in (\d{4}-\d\d-\d\d); (.+?) step \d+", tasks[min(need)].get("msdyn_description") or "")
    day0 = _d(bm.group(1)) if bm else min(v["start"] for v in win.values()).date()

    def off(t):
        return (t.date() - day0).days * SHIFT_HOURS + t.hour + t.minute / 60.0
    f0 = max(0, (floor - day0).days) * SHIFT_HOURS
    order = sorted(win, key=lambda k: win[k]["start"])
    new = {}
    late = any(win[n]["start"].date() < floor for n in need)
    if late:
        s1 = min(win[n]["start"] for n in need)
        cur = None
        for k in order:
            if win[k]["start"] < s1:
                continue
            a, b = off(win[k]["start"]), off(win[k]["end"])
            a2 = max(a, f0 if k in need else a, cur if cur is not None else a)
            new[k] = (a2, a2 + (b - a))
            cur = new[k][1]
    else:
        # steps not yet due at the part date keep running in procedure order (dependencies are always on lower step numbers)
        fixed = [k for k in order if win[k]["start"].date() < floor]
        cur = max([f0] + [off(win[k]["end"]) for k in fixed])
        for k in sorted(k for k in order if k not in fixed):
            a, b = off(win[k]["start"]), off(win[k]["end"])
            new[k] = (cur, cur + (b - a))
            cur = new[k][1]
        if not any(new.get(n, (off(win[n]["start"]),))[0] < off(win[n]["start"]) for n in need):
            return _done(log_id, f"WO {wo}: step {', '.join(map(str, sorted(need)))} already starts as early as {pn} allows ({floor}); nothing to pull forward.",
                         {"moves": []})
    starts = {k: (_wt(day0, new[k][0]) if k in new else win[k]["start"]) for k in win}
    seq = {k: i for i, k in enumerate(sorted(win, key=lambda k: (starts[k], k)), start=1)}
    flag = (f"\nWaits for kit {pn} x{x['qty']} (Kinaxis next supply {x['eta']})." if not x["gr"] else "")
    moves = []
    for k in sorted(win):
        d = d0 = tasks[k].get("msdyn_description") or ""
        if k in new and starts[k] != win[k]["start"]:
            a2, b2 = new[k]
            moves.append(f"Step {k}: {_iso(win[k]['start'])[:16]} -> {_iso(starts[k])[:16]}")
            d = re.sub(r"^Planned: \S+ -> \S+ \(shift day \d+,", f"Planned: {_iso(starts[k])} -> {_iso(_wt(day0, b2, end=True))} (shift day {int(a2 // SHIFT_HOURS) + 1},", d)
        d = re.sub(r"(\(shift day \d+, sequence )\d+\)", lambda m: f"{m.group(1)}{seq[k]})", d, count=1)
        if k in need:
            d = re.sub(r"\nWaits for kit [^\n]*", "", d) + flag
        if d != d0:
            dv("PATCH", f"msdyn_workorderservicetasks({tasks[k]['msdyn_workorderservicetaskid']})", {"msdyn_description": d})
    if not moves:
        return _done(log_id, f"WO {wo}: the plan already respects {pn} ({'received ' + x['gr'] if x['gr'] else 'ETA ' + str(x['eta'])}); nothing to re-plan.",
                     {"moves": []})
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Re-plan Proposed"]})
    f0d = max(v["end"] for v in win.values())
    f1d = max([win[k]["end"] for k in win if k not in new] + [_wt(day0, b2, end=True) for _, b2 in new.values()])
    what = (f"{pn} x{x['qty']} late to {x['eta']} (SAP SO {x['so']}): step {', '.join(map(str, sorted(need)))} can't start before it"
            if late else (f"{pn} x{x['qty']} received {x['gr']} {x['received'] or ''} (SAP SO {x['so']}): step {', '.join(map(str, sorted(need)))} pulled forward"
                          if x["gr"] else f"{pn} x{x['qty']} now due {x['eta']} (SAP SO {x['so']}): step {', '.join(map(str, sorted(need)))} pulled forward"))
    out = (f"RE-PLAN for the SAP shortage: {what}; finish {f0d:%Y-%m-%d} now {f1d:%Y-%m-%d} ({len(moves)} task(s) moved). Moves: " + "; ".join(moves))
    agent_action(f"Micro-Schedule: WO {wo} re-plan", AGENT_MICRO,
                 {"workOrder": wo, "procedure": bm.group(2) if bm else w.get("lam_procedureref"), "moveIn": day0.isoformat(),
                  "shortage": {"part": pn, "qty": x["qty"], "salesOrder": x["so"], "projectedShipDate": str(x["eta"]), "goodsReceipt": x["gr"],
                               "receivedOn": str(x["received"]) if x["received"] else None, "steps": sorted(need)}},
                 out, 0.9, wo_id=wid, human=None, ref=f"WO {wo}")
    conf, _ = _s5_conflicts(_wo(wid))
    nk = len(_q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}"))
    txt = (f"SAP part {pn}: {what}. Re-plan PROPOSED, not applied: {nk} task WOs, their crew bookings and the customer move-in stay unchanged until a "
           "planner approves. ")
    txt += ("Conflicts: " + "; ".join(c["type"] + ": " + c["text"] for c in conf) + ". Approval is blocked until they are resolved.") if conf else "No conflicts: crew free, eligible, kit in time."
    _s5_note(wid, f"Re-plan proposed (part {pn} " + (f"late to {x['eta']})" if late else (f"received {x['gr']})" if x["gr"] else f"due {x['eta']})")), txt + "\n\n" + out)
    _s5_flag_tasks(w)
    _done(log_id, txt, {"conflicts": conf, "part": pn, "moves": moves})


def s5_taskslip(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    if w.get("lam_schedulestatus") != SCHED["Released"]:
        return _done(log_id, f"WO {wo}: only a released plan is re-planned (status {fv(w, 'lam_schedulestatus')}).", failed=True)
    rq = _s5_req(log)
    if rq.get("part") and _s5_install(w):
        return _s5_partplan(log_id, w, rq["part"])
    if rq.get("step") and _s5_install(w):
        return _s5_stepslip(log_id, w, int(rq["step"]))
    days = int(rq.get("days") or 7)
    why = rq.get("reason") or "Step 1 (move-in and uncrate) slips: cleanroom certification of the bay delayed"
    old = _d(w.get("lam_moveindate")) or dt.date.today()
    inst = _s5_install(w)
    kids = _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_parentworkorder_value eq {wid}")
    nbk0 = sum(len(_q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {k['msdyn_workorderid']}")) for k in kids)
    # the planner works from the new date, but the WO header keeps the old one until the re-plan is approved (5.1.5)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_moveindate": (old + dt.timedelta(days=days)).isoformat()})
    try:
        base = _s5_kitplan(w, lambda: _s5_deferred(fs_microschedule, log_id, log))
        if not base:
            return
        cite = _s5_kitcite(wid) if inst else ""
        if cite:
            _s5_kitcite_action(wid, cite)
            base = (cite + " " + base[0]), base[1]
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
                if m and not (notes[0].get("notetext") or "").startswith("Task slip: step"):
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
            base = _s5_deferred(_s5_orig_release, log_id, log)
        finally:
            g["PHASES"], g["dv"] = orig, orig_dv
        if base:
            try:
                extra = _s5_task_detail(w) if inst else ""
            except RuntimeError as e:
                logging.warning("s5a: task WO detail for %s not written: %s", w["msdyn_name"], e)
                extra = " Task WO detail not written (see the service log)."
            try:  # BF.3 / BF.6: the task WO a short part blocks reads 'Waiting for ...' with substatus Waiting for parts
                fl = _s5_flag_tasks(_wo(wid)) if inst else []
                extra += f" Task WO {', '.join(fl)} flagged with its SAP part status." if fl else ""
            except RuntimeError as e:
                logging.warning("s5a: shortage flags for %s not written: %s", w["msdyn_name"], e)
            _done(log_id, base[0] + extra, base[1])
        return
    _s5_orig_release(log_id, log)


def _s5_task_detail(w):
    """D-4: each released task WO carries its step's parts, headcount, skills, safety and QC checkpoint, citing the procedure step.
    Values from the released plan (procedure plus reviewer edits), else the procedure. Parts become WO product lines when the product exists."""
    wid, wo, proc = w["msdyn_workorderid"], w["msdyn_name"], w.get("lam_procedureref")
    kb = _kb(proc) if proc else None
    steps = {s["n"]: s for s in (_steps(kb) if kb else [])}
    cite = f"{proc} {_kb_ver(kb)}" if kb else (proc or "procedure")
    tasks = {int(t["msdyn_lineorder"]): t for t in _q("msdyn_workorderservicetasks?$select=msdyn_lineorder,msdyn_name,lam_parts,lam_headcount,lam_skills,lam_safety,"
                                                       f"lam_qccheckpoint,lam_changedbyreviewer&$filter=_msdyn_workorder_value eq {wid}") if t.get("msdyn_lineorder") is not None}
    done, lines = 0, 0
    for k in _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_workordersummary&$filter=_msdyn_parentworkorder_value eq {wid}"):
        m = re.search(r" phase \d+ - Task (\d+): ([^:]+)", k.get("msdyn_workordersummary") or "")
        if not m:
            continue
        n, s, t = int(m.group(1)), steps.get(int(m.group(1)), {}), tasks.get(int(m.group(1)), {})
        parts = t.get("lam_parts") or s.get("parts")
        pnote = ""
        pm = PART_RE.search(parts or "")
        if pm:
            p = _q(f"products?$select={PROD_COLS},msdyn_fieldserviceproducttype&$filter=productnumber eq '{pm.group(1)}'&$top=1")
            qm = re.search(r"x\s*(\d+)", parts)
            if p and p[0].get("msdyn_fieldserviceproducttype") in (690970000, 690970001) and p[0].get("_defaultuomid_value"):
                try:
                    if not _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {k['msdyn_workorderid']} "
                              f"and _msdyn_product_value eq {p[0]['productid']}"):
                        q = float(qm.group(1)) if qm else 1.0
                        dv("POST", "msdyn_workorderproducts", {"msdyn_name": p[0]["productnumber"], "msdyn_quantity": q, "msdyn_estimatequantity": q,
                                                               "msdyn_linestatus": 690970000, "msdyn_workorder@odata.bind": f"/msdyn_workorders({k['msdyn_workorderid']})",
                                                               "msdyn_product@odata.bind": f"/products({p[0]['productid']})",
                                                               "msdyn_unit@odata.bind": f"/uoms({p[0]['_defaultuomid_value']})"})
                        lines += 1
                    pnote = " (WO product line)"
                except RuntimeError as e:
                    logging.warning("s5a: product line %s on task WO %s not added: %s", pm.group(1), n, e)
        txt = (f"{FS_SIG}: child of install WO {wo} (released micro-schedule)\n"
               f"Task {n}: {m.group(2).strip()} - from {cite} step {n}" + (" (reviewer-edited plan)" if t.get("lam_changedbyreviewer") else "") + "\n"
               f"Parts: {parts or 'none'}{pnote}\nHeadcount: {t.get('lam_headcount') or s.get('headcount') or '-'}\n"
               f"Skills: {t.get('lam_skills') or s.get('skill') or '-'}\nSafety: {t.get('lam_safety') or s.get('safety') or 'none'}\n"
               f"QC checkpoint: {t.get('lam_qccheckpoint') or s.get('qc') or '-'}")
        dv("PATCH", f"msdyn_workorders({k['msdyn_workorderid']})", {"msdyn_instructions": txt})
        done += 1
    return f" Step detail from {cite} written to {done} task WO(s)" + (f", {lines} part line(s) added" if lines else "") + "." if done else ""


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
    base = _s5_kitplan(w, lambda: _s5_deferred(fs_microschedule, log_id, log))
    if not base:
        return
    cite = _s5_kitcite(wid)
    if cite:  # BF.1: the AI output cites the SAP shortage it planned around
        _s5_kitcite_action(wid, cite)
        h, s, t = base[0].partition(": ")
        base = (h + s + cite + " " + t if s else cite + " " + base[0]), base[1]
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
                 "fsagent.startshift": s5_startshift,
                 "fsagent.debrief": s5_debrief, "fsagent.settle": s5_settle, "fsagent.servicereport": s5_servicereport, "fsagent.signoff": s5_signoff,
                 "fsagent.closewo": s5_closewo, "fsagent.corereturn": s5_corereturn, "fsagent.scopedecision": s5_scopedecision,
                 "fsagent.overrideassign": s5_overrideassign, "fsagent.proposewo": s5_proposewo, "fsagent.acceptwo": s5_acceptwo,
                 "fsagent.resolveentitlement": s5_resolveentitlement, "fsagent.addvisibilitycase": s5_addvisibilitycase,
                 "fsagent.shipmentconfirmed": s5_shipmentconfirmed, "fsagent.goodsreceipt": s5_goodsreceipt,
                 "fsagent.workforcedemand": s5_workforcedemand, "fsagent.installacceptance": s5_installacceptance})
