# s5b: Scenario 5 field parts request (UC5.4), resident-engineer warranty WO 34534 (UC5.5), T&M capture, field change closure (9.4-9.6).
# Runs inside lam_integration's globals (exec'd by infra/pack_code.py after s5a). New Field Service Agent operations:
#   S5bREWorkOrder, S5bPartsRequest, S5bPartsStatus, S5bExpertAsk, S5bPassdown, S5bCore, S5bCaptureLine, S5bWarrantyDebrief,
#   S5bCloseClaim, S5bFCPrioritize, S5bFCWindow, S5bFCVerify
# Overrides: _s5_lines (charge lines when captured), _s5_close (configurable core-return closure rule), ValidateWarranty (uncovered lines routed to
# billing, decision owner), APPLY cq.createncr (CQ reference on the WO) and APPLY sap.createsparesorder (commit date kept current on the WO).

S5B_LINE = {"Part": 520000000, "Labor": 520000001, "Travel": 520000002, "Expense": 520000003, "Core Return": 520000004}
S5B_COV = {"Warranty": 520000000, "Billable": 520000001, "Entitled": 520000002}
S5B_ST = {"Captured": 520000000, "Requested": 520000001, "Ordered": 520000002, "Shipped": 520000003, "Return Open": 520000004,
          "Return Received": 520000005, "Billed": 520000006, "Credited": 520000007, "Consumed": 520000008}
S5B_RTYPE = {"Installed base update": 520000000, "Core return closure": 520000001, "Warranty attribution": 520000002}
S5B_OUT = ["Auto-apply", "Steward review", "Hold closure", "Linked follow-up", "Warranty", "Billable", "No change"]
S5B_DATE = "2027-03-15"
S5B_SL = "Parts: 98% within 4 hours | Wetclean recovery: 48 hrs"
S5B_OWNER = "(synthetic) Warranty Administrator"
S5B_NOFIX = "No confirmed fix in similar work orders or published knowledge"
S5B_FAILURE = ("Silicon HER (hot edge ring) cracked at the outer edge after 380 RF-hours; particles on the wafer edge. "
               "Quartz cover rings worn at the inner lip. Engineer pinched fingers removing the cover ring (no lost time).")
_s5b_orig_lines, _s5b_orig_close, _s5b_orig_validate = _s5_lines, _s5_close, fs_validatewarranty
_s5b_orig_debrief = s5_debrief
_s5b_orig_cq_apply, _s5b_orig_sap_apply = APPLY["cq.createncr"], APPLY["sap.createsparesorder"]


def _s5b_rules(rtype):
    out = {}
    for r in _q(f"lam_fsrules?$select=lam_ruleid,lam_name,lam_condition,lam_ruleoutcome,lam_rulenote,lam_ruleactive&$filter=lam_ruletype eq {S5B_RTYPE[rtype]}"):
        if r.get("lam_ruleactive") is False:
            continue
        o = r.get("lam_ruleoutcome")
        out[r["lam_ruleid"]] = {**r, "outcome": S5B_OUT[o - 520000000] if o is not None else None}
    return out


def _s5b_charges(wid, types=None):
    rows = _q("lam_wocharges?$select=lam_wochargeid,lam_name,lam_linetype,lam_coverage,lam_chargestatus,lam_qty,lam_hours,lam_amountusd,lam_resource,"
              f"lam_serialremoved,lam_serialnew,lam_reason,lam_commitdate,lam_extref,lam_ibrule,_lam_product_value&$filter=_lam_workorder_value eq {wid}"
              "&$orderby=createdon asc")
    return [r for r in rows if not types or r.get("lam_linetype") in [S5B_LINE[t] for t in types]]


def _s5b_charge(wid, name, body, product_id=None):
    body = {"lam_name": name[:200], **{k: v for k, v in body.items() if v is not None}}
    ex = _q(f"lam_wocharges?$select=lam_wochargeid&$filter=_lam_workorder_value eq {wid} and lam_name eq '{_s(name[:200])}'&$top=1")
    if product_id:
        _bind(body, "lam_wocharge", "lam_product", "products", product_id)
    if ex:
        dv("PATCH", f"lam_wocharges({ex[0]['lam_wochargeid']})", body)
        return ex[0]["lam_wochargeid"]
    _bind(body, "lam_wocharge", "lam_workorder", "msdyn_workorders", wid)
    return dv("POST", "lam_wocharges?$select=lam_wochargeid", body)["lam_wochargeid"]


def _s5b_prod(pn):
    r = _q(f"products?$select={PROD_COLS}&$filter=productnumber eq '{_s(pn)}'&$top=1")
    return r[0] if r else None


def _s5b_cov_name(v):
    return {val: k for k, val in S5B_COV.items()}.get(v, "Billable")


# ---- UC5.5-01/02/03, O-01, D-14, D-20 (Icertis, MDM): the resident engineer creates the WO at the tool, with no case, assigned to self
def s5b_reworkorder(log_id, log):
    rq = _s5_req(log)
    a = _asset(rq["asset"])
    eq = a["lam_equipmentid"]
    when = _d(rq.get("date") or S5B_DATE)
    res = _resources()
    key, key2 = rq.get("engineer") or "ENG-AK", rq.get("second")
    eng, eng2 = res.get(key), res.get(key2) if key2 else None
    if not eng:
        return _done(log_id, f"Engineer {key} not found.", failed=True)
    acct = dv("GET", f"accounts({a['_msdyn_account_value']})?$select=name,accountnumber")
    ents = _q(f"entitlements?$select=entitlementid,name,startdate,enddate,lam_includedlaborparts,description&$filter=contains(name,'{_s(eq)}')")
    ent = next((e for e in ents if "WAR" in e["name"].upper()), ents[0] if ents else None)
    ic = {"entitlement": ent["name"], "type": "Warranty", "term": f"{str(ent.get('startdate'))[:10]}..{str(ent.get('enddate'))[:10]}",
          "includes": ent.get("lam_includedlaborparts")} if ent else {"entitlement": None}
    audit_log("Icertis", "EntitlementLookup", {"lam_account": ("accounts", a["_msdyn_account_value"])},
              {"customer": acct.get("accountnumber"), "equipment": eq, "eventDate": when.isoformat()}, ic,
              f"Icertis: {eq} " + (f"warranty {ic['entitlement']} {ic['term']} ({ic['includes']})." if ent else "no warranty contract found."))
    patch = {}
    if ent and not a.get("lam_installdate"):
        patch["lam_installdate"] = str(ent["startdate"])[:10]
    if ent and (not a.get("lam_warrantyend") or _d(a["lam_warrantyend"]) < when):
        patch["lam_warrantyend"] = str(ent["enddate"])[:10]
    if patch:
        dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", patch)
        a = _asset(rq["asset"])
    cov, agr, note, decision = coverage_decision(a, when)
    audit_log("Informatica MDM", "SiteCheck", {"lam_account": ("accounts", a["_msdyn_account_value"])},
              {"customer": acct.get("accountnumber"), "equipment": eq, "site": fv(a, "_msdyn_functionallocation_value")},
              {"goldenRecord": acct.get("accountnumber"), "name": acct.get("name"), "status": "Active", "siteMatch": True},
              f"MDM: customer {acct.get('accountnumber')} golden record active; {eq} site confirmed.")
    wo = str(rq.get("woNumber") or "34534")
    ex = _q(f"msdyn_workorders?$select=msdyn_workorderid,_msdyn_customerasset_value&$filter=msdyn_name eq '{_s(wo)}'&$top=1")
    if ex and ex[0]["_msdyn_customerasset_value"] != a["msdyn_customerassetid"]:
        return _done(log_id, f"WO {wo} already exists on another tool; run the demo reset (gaps) first.", failed=True)
    basis = {"Warranty": "Warranty", "Covered": "Entitled"}.get(cov, "Billable")
    wot = _by_name("msdyn_workordertypes", "msdyn_workordertypeid", "Warranty Repair", {"msdyn_incidentrequired": False})
    inc = _by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", "Warranty Repair", {"msdyn_defaultworkordertype@odata.bind": f"/msdyn_workordertypes({wot})"})
    pri = _q("msdyn_priorities?$select=msdyn_priorityid&$filter=msdyn_name eq 'Emergency'&$top=1")
    cur, pl = _usd(a["_msdyn_account_value"])
    start = dt.datetime.combine(when, dt.time(1))
    symptom = (rq.get("symptom") or "Particles at the wafer edge after the last wetclean; HER suspected. Tool down.").strip()
    body = {"msdyn_name": wo, "msdyn_workordersummary": symptom[:4000],
            "msdyn_instructions": f"{FS_SIG}: created at the tool by resident engineer {eng['name']} ({key}), assigned to self; no case.",
            "lam_entitlementstatus": ENT_ST.get(cov, ENT_ST["Not Covered"]), "lam_billingbasis": BILL[basis], "lam_schedulestatus": SCHED["Released"],
            "lam_servicelevel": S5B_SL, "msdyn_timefrompromised": _iso(start), "msdyn_timetopromised": _iso(start + dt.timedelta(hours=4))}
    for attr, es, rid in (("msdyn_serviceaccount", "accounts", a["_msdyn_account_value"]), ("msdyn_billingaccount", "accounts", a["_msdyn_account_value"]),
                          ("msdyn_pricelist", "pricelevels", pl), ("transactioncurrencyid", "transactioncurrencies", cur),
                          ("msdyn_workordertype", "msdyn_workordertypes", wot), ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc),
                          ("msdyn_customerasset", "msdyn_customerassets", a["msdyn_customerassetid"]),
                          ("msdyn_functionallocation", "msdyn_functionallocations", a.get("_msdyn_functionallocation_value")),
                          ("msdyn_priority", "msdyn_priorities", pri[0]["msdyn_priorityid"] if pri else None),
                          ("lam_entitlement", "entitlements", ent["entitlementid"] if ent and cov == "Warranty" else None)):
        _bind(body, "msdyn_workorder", attr, es, rid)
    if ex:
        wid = ex[0]["msdyn_workorderid"]
        dv("PATCH", f"msdyn_workorders({wid})", {k: v for k, v in body.items() if v is not None and k != "msdyn_name"})
    else:
        wid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", {k: v for k, v in body.items() if v is not None})["msdyn_workorderid"]
    _book(f"{wo} {key}", eng["bookableresourceid"], wid, start, start + dt.timedelta(hours=4))
    if eng2:
        _book(f"{wo} {key2}", eng2["bookableresourceid"], wid, start, start + dt.timedelta(hours=4))
    dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", {"lam_toolstatus": TOOL_DOWN})
    text = (f"WO {wo} created at {eq} by resident engineer {eng['name']} and assigned to self" + (f" with {eng2['name']}" if eng2 else "")
            + f"; no case. Coverage on {when}: {cov} - {note}" + (f" ({ent['name']}: {ent.get('lam_includedlaborparts')})" if ent and cov == "Warranty" else "")
            + f". Billing basis {basis}; priority Emergency; service level {S5B_SL}.")
    _s5_note(wid, f"Created by resident engineer {eng['name']} at the tool", text + f"\nReason codes: {', '.join(decision['reasonCodes'])}")
    agent_action(f"Entitlement: resident-engineer WO {wo} -> {cov}", AGENT_ENTITLEMENT, decision, text, 0.95, wo_id=wid, human=None, ref=f"WO {wo}")
    _done(log_id, text, {"workOrderId": wid, "workOrder": wo, "coverage": cov, "basis": basis, "entitlement": ent and ent["name"], "decision": decision})


# ---- UC5.4-03/04/08/13, K-06, O-06: field parts request from the WO with parts knowledge, supersession, urgency and the reason
def s5b_partsrequest(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    urgency = rq.get("urgency") or "Machine Down"
    reason = (rq.get("reason") or "").strip()
    if not reason:
        return _done(log_id, "Say why the part is needed and what was wrong with the removed part.", failed=True)
    parts, notes = [], []
    for ln in rq.get("lines") or []:
        p = _s5b_prod(ln["pn"])
        if not p:
            return _done(log_id, f"Part {ln['pn']} not found.", failed=True)
        sup = None
        if p.get("_lam_supersededby_value"):
            s = dv("GET", f"products({p['_lam_supersededby_value']})?$select={PROD_COLS}")
            sup = f"{p['productnumber']} superseded by {s['productnumber']}"
            notes.append(f"{sup} (KB-2004); successor ordered")
            p = s
        parts.append((p, float(ln.get("qty") or 1), ln, sup))
    if not parts:
        return _done(log_id, "No parts in the request.", failed=True)
    need = rq.get("needBy") or (dt.date.today() + dt.timedelta(days=1 if urgency == "Machine Down" else 3)).isoformat()
    why = f"Reason: {reason}" + (f" Removed: {rq['condition']}" if rq.get("condition") else "") + (f" ({'; '.join(notes)})" if notes else "")
    # BZ: a second press on a WO with an open parts case adds only the new parts and keeps the engineer's first reason / condition / serial
    open_fp = _q(f"incidents?$select=incidentid,lam_caseid&$filter=lam_casetype eq {CASE_FIELDPARTS} and "
                 f"contains(description,'{FS_SIG}: field parts for WO {_s(wo)}')&$top=1")
    have = _s5b_charges(wid, ["Part"]) if open_fp else []
    if open_fp:
        held = {g.get("_lam_product_value") for g in have}
        parts = [x for x in parts if x[0]["productid"] not in held]
    cno, created = _field_parts(w, [(p, int(q)) for p, q, _, _ in parts], urgency, need, why) if parts or not open_fp else (open_fp[0]["lam_caseid"], False)
    entitled = w.get("lam_billingbasis") == BILL["Entitled"]
    for p, q, ln, sup in parts:
        _add_part(wid, p, q)
        _s5b_charge(wid, f"{wo} Part {p['productnumber']}", {
            "lam_linetype": S5B_LINE["Part"], "lam_chargestatus": S5B_ST["Requested"], "lam_qty": q, "lam_amountusd": round(float(p.get("price") or 0) * q, 2),
            "lam_reason": (reason + (f" | Removed part: {rq['condition']}" if rq.get("condition") else "") + (f" | {sup}" if sup else ""))[:4000],
            "lam_coverage": S5B_COV["Entitled"] if entitled else None,
            "lam_serialremoved": (ln.get("removedSerial") or rq.get("removedSerial")) if ln.get("serialised", True) else None,
            "lam_extref": f"{cno} ({urgency})", "lam_commitdate": need}, p["productid"])
    lines = ", ".join(f"{p['productnumber']} x{q:g}" for p, q, _, _ in parts)
    if open_fp:
        first = reason + (f" | Removed part: {rq['condition']}" if rq.get("condition") else "")
        differs = bool(have) and not any((g.get("lam_reason") or "").startswith(first) for g in have)
        stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        if differs:
            follow = f"Follow-up request {stamp}: {reason} / {rq.get('condition') or '-'}"
            _s5_note(None, f"Follow-up parts request - WO {wo}", follow + (f"\nLines added: {lines}." if lines else ""), case_id=open_fp[0]["incidentid"])
            _s5_note(wid, f"Follow-up parts request on {cno}", follow + (f"\nLines added: {lines}." if lines else "\nNo new lines; the earlier reason is kept."))
        elif lines:
            _s5_note(wid, f"Field parts request {cno} ({urgency}): lines added", f"Added to {cno} from WO {wo}: {lines}. Need by {need}.")
        msg = (f"{cno} already open: {len(parts)} line(s) added" + (f" ({lines})" if lines else "") + (", earlier reason kept" if have else "")
               + ("; follow-up noted on the case" if differs else "") + ".")
        return _done(log_id, f"WO {wo}: {msg}" + (f" {'; '.join(notes)}." if notes and lines else ""),
                     {"case": cno, "need": need, "notes": notes, "added": len(parts), "followUp": differs})
    _s5_note(wid, f"Field parts request {cno} ({urgency})", f"Requested from WO {wo}: {lines}. Need by {need}. {why}")
    _done(log_id, f"WO {wo}: field parts request {cno} ({urgency}) for {lines}" + (" sent to the spares flow; SAP order being created." if created
                                                                                 else " already open; lines added to the WO.")
          + (f" {'; '.join(notes)}." if notes else ""), {"case": cno, "need": need, "notes": notes})


def _s5b_sync_commit(wid):
    """Commit date and SAP order from the field parts case onto the WO and its charge lines -> (case, so, commit) or None."""
    w = dv("GET", f"msdyn_workorders({wid})?$select=msdyn_name")
    c = _q(f"incidents?$select=incidentid,lam_caseid,lam_sapsoid,lam_commitdate&$filter=lam_casetype eq {CASE_FIELDPARTS} and "
           f"contains(description,'{FS_SIG}: field parts for WO {_s(w['msdyn_name'])}')&$top=1")
    if not c or not c[0].get("lam_sapsoid"):
        return None
    c = c[0]
    commit = str(c.get("lam_commitdate") or "")[:10] or None
    lines = {}
    for so in _q(f"salesorders?$select=salesorderid&$filter=_lam_case_value eq {c['incidentid']}"):
        for d in _q(f"salesorderdetails?$select=lam_commitdate,_productid_value&$filter=_salesorderid_value eq {so['salesorderid']}"):
            lines[d.get("_productid_value")] = str(d.get("lam_commitdate") or "")[:10] or commit
    for g in _s5b_charges(wid, ["Part"]):
        if g.get("lam_chargestatus") in (S5B_ST["Requested"], S5B_ST["Ordered"]):
            dv("PATCH", f"lam_wocharges({g['lam_wochargeid']})", {"lam_chargestatus": S5B_ST["Ordered"], "lam_commitdate": lines.get(g.get("_lam_product_value")) or commit,
                                                                 "lam_extref": f"{c['lam_caseid']} / SAP {c['lam_sapsoid']}"})
    if commit:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_committedshipdate": commit})
    return c["lam_caseid"], c["lam_sapsoid"], commit


def s5b_partsstatus(log_id, log):
    wid = log["_lam_workorder_value"]
    r = _s5b_sync_commit(wid)
    if not r:
        return _done(log_id, "SAP spares order not confirmed yet; the commit date appears on the WO when SAP confirms.", failed=True)
    _done(log_id, f"Spares status: case {r[0]}, SAP order {r[1]}, committed delivery {r[2]} - shown on the WO and its part lines.", {"case": r[0], "so": r[1], "commit": r[2]})


def s5b_apply_spares(log, req, res):
    out = _s5b_orig_sap_apply(log, req, res)
    if log.get("_lam_workorder_value"):
        try:
            _s5b_sync_commit(log["_lam_workorder_value"])
            out = (out + " Commit date on the WO.")[:400]
        except Exception as e:  # noqa: BLE001 - the spares order stands; the WO view refreshes on the next status check
            logging.warning("s5b commit sync failed: %s", e)
    return out


# ---- AI-07, O-04, AI-11, 5.2.E4: troubleshooting assistant inside the WO; Escalate = AI expert first (similar WOs + governed knowledge),
# then the engineer can take it to a live product support engineer in Teams (EscalatePSE from the WO, Field desk)
def _s5b_similar(w, q, n=3):
    """Completed / posted WOs on tools of the same model whose summary matches the question -> (model, [{wo, id, tool, date, fix}])."""
    if not w.get("_msdyn_customerasset_value"):
        return None, []
    model = _model(_asset(w["_msdyn_customerasset_value"]))
    words = {x if len(x) <= 6 else x[:6] for x in re.findall(r"[a-z0-9]{4,}", q.lower()) if x not in STOP} | set(PART_RE.findall(q))
    tools = {a["msdyn_customerassetid"]: a["msdyn_name"] for a in
             _q(f"msdyn_customerassets?$select=msdyn_customerassetid,msdyn_name&$filter=contains(msdyn_name,'{_s(model)}')")}
    if not words or not tools:
        return model, []
    test, hits = (w.get("msdyn_name") or "").startswith("ZZ"), []
    for r in _q("msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,msdyn_instructions,msdyn_timefrompromised,createdon,"
                f"_msdyn_customerasset_value&$filter=(msdyn_systemstatus eq 690970003 or msdyn_systemstatus eq 690970004) and msdyn_workorderid ne {w['msdyn_workorderid']}"):
        if r.get("_msdyn_customerasset_value") not in tools or ((r.get("msdyn_name") or "").startswith("ZZ") and not test):
            continue
        s = r.get("msdyn_workordersummary") or ""
        score = sum(1 for x in words if x.lower() in s.lower())
        if score < min(2, len(words)):
            continue
        deb = re.findall(r"Debrief \([^)]*\): ([^\n]+)", s)
        fix = re.sub(r"\s+", " ", deb[-1] if deb else s).strip()
        day = (re.search(r"\d{4}-\d{2}-\d{2}", r.get("msdyn_instructions") or "") or re.search(r"\d{4}-\d{2}-\d{2}", str(r.get("msdyn_timefrompromised") or r.get("createdon") or "")))
        hits.append((score, day.group(0) if day else "", {"wo": r["msdyn_name"], "id": r["msdyn_workorderid"], "tool": tools[r["_msdyn_customerasset_value"]],
                                                          "date": day.group(0) if day else "", "fix": fix[:240]}))
    hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
    return model, [h[2] for h in hits[:n]]


def s5b_expertask(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    q = (rq.get("question") or "").strip()
    if not q:
        return _done(log_id, "Ask a question.", failed=True)
    st, out = kb_search({"question": q, "workOrder": wo})
    res = out.get("results") or []
    resp = {"results": res, "filtered": out.get("filtered") or []}
    if out.get("refused"):
        text = "Refused: " + out["refused"]
    else:
        text = (f"{len(res)} governed passage(s): " + "; ".join(sorted({r['id'] for r in res}))) if res else "No governed passage answers this."
    if rq.get("escalate") and not out.get("refused"):
        # AI expert: wider than Ask - similar work on the same tool model and how it was fixed, plus the governed passages (same access rules)
        model, sim = _s5b_similar(w, q)
        kb = sorted({r["id"] for r in res})
        lines = ([f"Similar work orders on {model} and how they were fixed:"] + [f"- WO {s['wo']} ({s['tool']}{', ' + s['date'] if s['date'] else ''}): {s['fix']}" for s in sim]
                 if sim else []) + (["Governed knowledge:"] + [f"- {r['Title']}: {str(r.get('Content') or '')[:220]}" for r in res] if res else [])
        answer = "\n".join(lines) if lines else S5B_NOFIX + "."
        cites = kb + [f"WO {s['wo']}" for s in sim]
        agent_action(f"AI expert (escalation): WO {wo}", AGENT_TROUBLE, {"question": q, "workOrder": wo, "model": model,
                                                                         "filtered": out.get("filtered") or []},
                     answer + (f"\nCited: {', '.join(cites)}" if cites else ""), 0.85 if cites else 0.3, wo_id=wid, human=None, ref=f"WO {wo}",
                     citations=cites or None)
        resp["expert"] = {"model": model, "similar": sim, "answer": answer, "noFix": not cites}
        text = (f"AI expert: {len(sim)} similar work order(s) on {model} with fixes" + (f" ({', '.join(s['wo'] for s in sim)})" if sim else "")
                + f"; {len(kb)} governed article passage(s)" + (f" ({', '.join(kb)})" if kb else "") + "." if cites
                else f"AI expert: {S5B_NOFIX}. Talk to a live expert in Teams.")
    _done(log_id, text, resp)


def s5b_passdown(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    rq = _s5_req(log)
    text = (rq.get("text") or "").strip()
    if not text:
        return _done(log_id, "Pass-down text is empty.", failed=True)
    _s5_note(w["msdyn_workorderid"], f"Shift pass-down (confirmed by {rq.get('from') or 'outgoing engineer'}) - WO {w['msdyn_name']}",
             text + (f"\nHanded to: {rq['to']}." if rq.get("to") else ""))
    _done(log_id, f"Pass-down on WO {w['msdyn_name']} confirmed by {rq.get('from') or 'the outgoing engineer'}" + (f" for {rq['to']}." if rq.get("to") else "."))


# ---- UC5.4-10/11: exchange core return started from the WO and tracked through simulated receipt
def _s5b_core(w, action, part=None, serial=None, reason=None):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rma = f"RMA-{stable_num(wo, 'core', digits=6):06d}"
    name = f"{wo} Core Return {rma}"
    if action == "start":
        pn = part or "part"
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_corereturn": f"Open {rma}: core {pn} s/n {serial or '-'} to factory (started {dt.date.today()})"[:100]})
        p = _s5b_prod(pn) if part else None
        # BZ: an existing core return keeps the reason it was started with
        old = [g for g in _s5b_charges(wid, ["Core Return"]) if g.get("lam_name") == name and g.get("lam_reason")]
        _s5b_charge(wid, name, {"lam_linetype": S5B_LINE["Core Return"], "lam_chargestatus": S5B_ST["Return Open"], "lam_qty": 1,
                                "lam_serialremoved": serial, "lam_extref": rma, "lam_reason": None if old else reason}, p and p["productid"])
        audit_log("SAP S/4HANA", "CoreReturn", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "part": pn, "serial": serial, "type": "Exchange core return"}, {"rma": rma, "status": "Awaiting core"},
                  f"WO {wo}: core return {rma} started for {pn} s/n {serial or '-'}.")
        return f"core return {rma} started for {pn} s/n {serial or '-'}"
    txt = (f"Received {rma} at factory {dt.date.today()}" if action == "receive" else f"Waived {rma}: {reason or 'core scrapped on site'}")[:100]
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_corereturn": txt})
    _s5b_charge(wid, name, {"lam_chargestatus": S5B_ST["Return Received"] if action == "receive" else S5B_ST["Consumed"]})
    audit_log("SAP S/4HANA", "CoreReturn", {"lam_workorder": ("msdyn_workorders", wid)}, {"rma": rma, "action": action},
              {"status": "Received" if action == "receive" else "Waived", "goodsReceipt": f"GR-{stable_num(rma, 'gr', digits=7):07d}" if action == "receive" else None},
              f"WO {wo}: {txt}.")
    return txt


def s5b_core(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    rq = _s5_req(log)
    act = (rq.get("action") or "start").lower()
    if act != "start" and not re.search(r"RMA-\d+", _s5_ext(w["msdyn_workorderid"]).get("lam_corereturn") or ""):
        return _done(log_id, f"WO {w['msdyn_name']}: no core return to {act}.", failed=True)
    _done(log_id, f"WO {w['msdyn_name']}: " + _s5b_core(w, act, rq.get("part"), rq.get("serial"), rq.get("reason")) + ".")


# ---- UC5.5-04, D-21, UC5.3 T&M: lines captured during the work and attributed warranty vs billable by the supplied rules
def _s5b_capture(w, rq):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rules = _s5b_rules("Warranty attribution")
    entb = w.get("lam_billingbasis") == BILL["Entitled"]
    warranty_basis = w.get("lam_billingbasis") in (BILL["Warranty"], BILL["Mixed"])
    out, war_h = [], 0.0
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productid,productnumber,name,price")
        q = float(p.get("msdyn_quantity") or 1)
        life = PART_LIFE.get(pr["productnumber"])
        if warranty_basis and life and life["actual"] < 0.5 * life["rated"] and "R-WAR-01" in rules:
            cov, rid = "Warranty", "R-WAR-01"
            war_h += life["laborHours"]
            why = f"failed at {life['actual']:,} of {life['rated']:,} rated {life['unit']} ({life['actual'] / life['rated']:.0%}) - premature failure"
        else:
            cov, rid = ("Entitled", "contract") if entb else ("Billable", "R-WAR-03")
            why = "no premature-failure evidence" if not entb else "covered by the contract"
        out.append(f"{pr['productnumber']} x{q:g}: {cov} ({rid})")
        _s5b_charge(wid, f"{wo} Part {pr['productnumber']}", {"lam_linetype": S5B_LINE["Part"], "lam_coverage": S5B_COV[cov], "lam_qty": q,
                                                              "lam_amountusd": round(float(pr.get("price") or 0) * q, 2), "lam_ibrule": f"{rid}: {why}"[:100]},
                    pr["productid"])
    bks = _q(f"bookableresourcebookings?$select=name,duration,starttime,_resource_value&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc,name asc")
    if warranty_basis:
        # the resident engineer who created the WO (its first booking) replaced the part: warranty hours go to them first
        ins = dv("GET", f"msdyn_workorders({wid})?$select=msdyn_instructions").get("msdyn_instructions") or ""
        m = re.search(r"resident engineer .*?\((ENG-[A-Z0-9]+)\)", ins)
        if m:
            bks.sort(key=lambda b: (b.get("name") or "") != f"{wo} {m.group(1)}")
    left = war_h if "R-WAR-02" in rules else 0
    for b in bks:
        if "COBOT" in (b.get("name") or ""):
            continue
        h = (b.get("duration") or 0) / 60.0
        who = fv(b, "_resource_value") or b["name"]
        if left > 0:
            wh = min(h, left)
            left -= wh
            cov, rid, why = "Warranty", "R-WAR-02", "labor to replace the warranty part"
        else:
            wh, cov = h, ("Entitled" if entb else "Billable")
            rid, why = ("contract", "contract labor") if entb else ("R-WAR-03", "labor not attributable to the warranty failure")
        out.append(f"labor {who} {h:g} h: {cov} ({rid})")
        _s5b_charge(wid, f"{wo} Labor {b['name']}", {"lam_linetype": S5B_LINE["Labor"], "lam_coverage": S5B_COV[cov], "lam_hours": h,
                                                    "lam_amountusd": round(h * LABOR_RATE, 2), "lam_resource": who, "lam_chargestatus": S5B_ST["Captured"],
                                                    "lam_ibrule": f"{rid}: {why}"[:100]})
    x = _s5_ext(wid)
    th = float(rq["travel"]) if rq.get("travel") is not None else float(x.get("lam_travelhours") or 0)
    ex = float(rq["expenses"]) if rq.get("expenses") is not None else float(x.get("lam_otherexpenses") or 0)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_travelhours": th, "lam_otherexpenses": ex})
    prim = fv(bks[0], "_resource_value") if bks else None
    if th:
        _s5b_charge(wid, f"{wo} Travel", {"lam_linetype": S5B_LINE["Travel"], "lam_coverage": S5B_COV["Billable"], "lam_hours": th, "lam_resource": prim,
                                          "lam_amountusd": round(th * LABOR_RATE, 2), "lam_chargestatus": S5B_ST["Captured"],
                                          "lam_ibrule": "R-WAR-03: travel is billable"})
        out.append(f"travel {th:g} h: Billable (R-WAR-03)")
    if ex:
        _s5b_charge(wid, f"{wo} Expense", {"lam_linetype": S5B_LINE["Expense"], "lam_coverage": S5B_COV["Billable"], "lam_qty": 1, "lam_amountusd": ex,
                                           "lam_chargestatus": S5B_ST["Captured"], "lam_reason": rq.get("expenseNote") or "Other billable expenses",
                                           "lam_ibrule": "R-WAR-03: expenses are billable"})
        out.append(f"expenses {ex:,.0f} USD: Billable (R-WAR-03)")
    return out


def s5b_captureline(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    out = _s5b_capture(w, _s5_req(log))
    lines, tot, basis = _s5_lines(_wo(w["msdyn_workorderid"]))
    _done(log_id, f"WO {w['msdyn_name']}: {len(out)} line(s) captured and attributed by rule - warranty {tot['covered']:,.0f} USD, "
                  f"billable {tot['billable']:,.0f} USD.", {"lines": lines, "totals": tot, "attribution": out})


def _s5_lines(w):
    """s5a's service-report lines; when s5b charge lines exist they carry the per-line warranty / billable attribution."""
    ch = [g for g in _s5b_charges(w["msdyn_workorderid"]) if g.get("lam_linetype") != S5B_LINE["Core Return"]]
    if not ch:
        return _s5b_orig_lines(w)
    kind = {v: k for k, v in S5B_LINE.items()}
    lines = []
    for g in ch:
        t = kind.get(g.get("lam_linetype"), "Part")
        q = float(g.get("lam_hours") or g.get("lam_qty") or 1)
        txt = {"Part": lambda: g["lam_name"].split(" Part ", 1)[-1] + (f" {fv(g, '_lam_product_value') or ''}".rstrip()) + f" x{q:g}",
               "Labor": lambda: f"Labor {q:g} h ({g.get('lam_resource') or '-'})", "Travel": lambda: f"Travel {q:g} h (primary engineer)",
               "Expense": lambda: g.get("lam_reason") or "Other billable expenses"}[t]()
        lines.append({"type": "Expenses" if t == "Expense" else t, "text": txt, "qty": q, "amount": float(g.get("lam_amountusd") or 0),
                      "basis": _s5b_cov_name(g.get("lam_coverage")), "rule": g.get("lam_ibrule")})
    bill = sum(l["amount"] for l in lines if l["basis"] == "Billable")
    cov = sum(l["amount"] for l in lines if l["basis"] != "Billable")
    other = next((l["basis"] for l in lines if l["basis"] != "Billable"), "Entitled")
    basis = "Mixed" if bill and cov else ("Billable" if bill else other)
    return lines, {"billable": round(bill, 2), "covered": round(cov, 2)}, basis


# ---- UC5.4-05/06/14, UC5.5-10/12/13/14, O-05, AI-10/11, K-09, D-16, D-20: one warranty debrief
def _s5b_ib(w, asset, rq):
    """Installed-base update by the configured rules -> list of applied / routed texts."""
    wid, wo, eq = w["msdyn_workorderid"], w["msdyn_name"], asset["lam_equipmentid"]
    rules = _s5b_rules("Installed base update")
    bom = dv("GET", f"msdyn_customerassets({asset['msdyn_customerassetid']})?$select=lam_asmaintainedbom").get("lam_asmaintainedbom") or ""
    done, add = [], []
    for g in _s5b_charges(wid, ["Part"]):
        pn = g["lam_name"].split(" Part ", 1)[-1]
        ser_old, ser_new = g.get("lam_serialremoved"), g.get("lam_serialnew")
        if "superseded" in (g.get("lam_reason") or "").lower():
            rid = "R-IB-02"
        elif ser_old or ser_new:
            rid = "R-IB-01"
        else:
            rid = "R-IB-03"
        r = rules.get(rid) or {"outcome": "Steward review", "lam_name": rid}
        line = (f"{dt.date.today()} WO {wo}: {pn} replaced" + (f", removed s/n {ser_old}" if ser_old else "") + (f", new s/n {ser_new}" if ser_new else "")
                + f" ({rid})")
        if r["outcome"] == "Auto-apply":
            add.append(line)
            status, conflict = S5A_IB_ACCEPTED, f"No conflict. {rid} {r.get('lam_name') or ''}: written to the as-maintained BOM automatically."
        elif r["outcome"] == "No change":
            status, conflict = S5A_IB_ACCEPTED, f"{rid} {r.get('lam_name') or ''}: consumable without serial - recorded in tool history only, BOM unchanged."
        else:
            status, conflict = IB_PENDING, f"{rid} {r.get('lam_name') or ''}: configuration change - routed to the data steward before the BOM changes."
        dv("POST", "lam_ibchangereviews", {"lam_name": f"{eq}: {pn} (WO {wo}) - {r['outcome']}"[:100], "lam_reviewstatus": status,
                                           "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
                                           "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})",
                                           "lam_proposedchange": line, "lam_conflict": conflict[:4000]})
        dv("PATCH", f"lam_wocharges({g['lam_wochargeid']})", {"lam_chargestatus": S5B_ST["Consumed"] if g.get("lam_coverage") != S5B_COV["Billable"]
                                                              else g.get("lam_chargestatus"), "lam_ibrule": f"{rid} {r['outcome']} | {g.get('lam_ibrule') or ''}"[:100]})
        done.append(f"{pn}: {rid} {r['outcome']}")
    if add:
        dv("PATCH", f"msdyn_customerassets({asset['msdyn_customerassetid']})", {"lam_asmaintainedbom": (bom + "\n" + "\n".join(add)).strip()[-4000:]})
    return done, add


def _s5b_multipart(w):
    """5.4 scope: service WO (not Tool Install, basis not Warranty/Mixed) whose field parts request has more than one part line or swapped a
    superseded part -> its Part charge lines, else None (the 5.2 single-part debrief stays as it is)."""
    if w.get("lam_billingbasis") in (BILL["Warranty"], BILL["Mixed"]) or _s5_install(w):
        return None
    ch = _s5b_charges(w["msdyn_workorderid"], ["Part"])
    if len(ch) > 1 or any("superseded" in (g.get("lam_reason") or "").lower() for g in ch):
        return ch
    return None


def _s5b_reason(g):
    """Engineer's words on a parts-request line -> (reason, removed-part condition)."""
    bits = [b.strip() for b in (g.get("lam_reason") or "").split(" | ")]
    cond = next((b[len("Removed part:"):].strip() for b in bits if b.startswith("Removed part:")), "")
    return bits[0] if bits else "", cond


def _s5b_debrief_gate(w):
    """12-09 AL/AM: refusal text for a 5.2 break-fix debrief (alarm case, not install / campaign / warranty) before check-in or while a
    scope change waits for approval; None = debrief may go ahead."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    if not w.get("_msdyn_servicerequest_value") or w.get("lam_billingbasis") == BILL["Warranty"]:
        return None
    if dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=lam_casetype").get("lam_casetype") != CASE_ALARM:
        return None
    if _s5_install(w) or dv("GET", f"msdyn_workorders({wid})?$select=_lam_fieldchange_value").get("_lam_fieldchange_value"):
        return None
    checked = (_q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'ConfirmEntitlement' "
                  f"and lam_logstatus eq {LOG['Completed']}&$top=1")
               or _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {wid} and startswith(subject,'Entitlement confirmed at the tool')&$top=1"))
    if not checked:
        return "Not debriefed: check in at the tool first (entitlement not confirmed)."
    if _q(f"tasks?$select=activityid&$filter=statecode eq 0 and startswith(subject,'Approve scope change on WO {_s(wo)}:')&$top=1"):
        return f"Not debriefed: scope change on WO {wo} waits for the Service Manager (or a customer PO)."
    return None


# ---- UC5.4-05/06, 5.4.E4, SB33: debrief of a multi-part field parts request; every part through the installed-base rules
def s5b_debrief(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    ch = _s5b_multipart(w)
    if not ch:
        stop = _s5b_debrief_gate(w)
        if stop:
            return _done(log_id, stop, {"refused": True, "workOrder": w["msdyn_name"]}, failed=True)
        return _s5b_orig_debrief(log_id, log)
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    patch = {}
    if rq.get("travel") is not None:
        patch["lam_travelhours"] = float(rq["travel"])
    if rq.get("expenses") is not None:
        patch["lam_otherexpenses"] = float(rq["expenses"])
    if patch:
        dv("PATCH", f"msdyn_workorders({wid})", patch)
    asset = _asset(w["_msdyn_customerasset_value"])
    eq = asset["lam_equipmentid"]
    who = rq.get("confirmedBy")
    if not who or who == "engineer":
        bks = _q(f"bookableresourcebookings?$select=name,_resource_value&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc")
        who = next((fv(b, "_resource_value") for b in bks if "COBOT" not in (b.get("name") or "")), None) or "the engineer"
    sup = lambda g: "superseded" in (g.get("lam_reason") or "").lower()  # noqa: E731
    rem = next((g for g in ch if g.get("lam_serialremoved") and not sup(g)), None) or next((g for g in ch if g.get("lam_serialremoved")), None)
    src = rem or ch[0]
    rpn, rser = src["lam_name"].split(" Part ", 1)[-1], (rem or {}).get("lam_serialremoved")
    why, cond = _s5b_reason(src)
    ib, applied = _s5b_ib(w, asset, rq)
    steward = [x for x in ib if "Steward review" in x]
    pp = {"ib": ib, "open": [f"steward review: {x}" for x in steward],
          "cq": {"part": rpn, "serial": rser, "reason": why or "-", "failureMode": cond or why or "-", "engineer": who}}
    base = _s5_deferred(lambda lid, lg: fs_debrief(lid, lg, perpart=pp), log_id, log)
    if not base:
        return
    tc = f"TC-AM-{stable_num(wo, 'tc', digits=6):06d}"
    audit_log("Teamcenter", "AsMaintainedUpdate", {"lam_workorder": ("msdyn_workorders", wid)},
              {"equipment": eq, "workOrder": wo, "applied": applied, "rules": ib, "pendingSteward": steward},
              {"changeNotice": tc, "status": "Released"},
              f"WO {wo}: {len(applied)} as-maintained change(s) on {eq} released in Teamcenter ({tc}); {len(steward)} held for the steward.")
    ehs = f"EHS-{stable_num(wo, 'ehs', digits=5):05d}"
    audit_log("ComplianceQuest", "SafetyRecord", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "equipment": eq, "controls": ["LOTO on all energy sources"], "incidents": [], "reportedBy": who},
              {"recordId": ehs, "type": "Work safety record (no incident)"}, f"WO {wo}: safety record {ehs} (LOTO; no incident).")
    core = (_s5b_core(w, "start", rpn, rser, f"Exchange core return: {why}"[:4000]) if rem
            else "no core return (no part line with a removed serial)")
    _s5_note(wid, f"Debrief (confirmed by {who}) - WO {wo}",
             "Installed base by rule, per part:\n" + "\n".join(f"- {x}" for x in ib)
             + f"\nTeamcenter {tc}. Quality record on {rpn} s/n {rser or '-'}: {cond or why}. {core[:1].upper() + core[1:]}.")
    agent_action(f"Debrief installed base: WO {wo}", AGENT_WOGEN, {"workOrder": wo, "equipment": eq, "parts": [g["lam_name"] for g in ch]},
                 "\n".join(ib), 0.9, wo_id=wid, human=None, ref=f"WO {wo}")
    sfx = f" Confirmed by {who}. Teamcenter {tc}; EHS {ehs}; {core}."
    head = base[0]
    if len(head) + len(sfx) > 400:
        head = head[:400 - len(sfx) - 4].rsplit(";", 1)[0] + " ..."
    _done(log_id, head + sfx, base[1])


def _s5b_install_parent(wid):
    """Parent WO when this WO is a task WO of a Tool Install WO, else None."""
    pid = _s5_ext(wid).get("_msdyn_parentworkorder_value")
    if not pid:
        return None
    p = _wo(pid)
    return p if _s5_install(p) else None


# 12-09 AJ: debrief of an install task WO records completion only (notes, hours from bookings, WO Completed; installed configuration
# on build tasks 4/6 and acceptance task 8). No claim, NCR, billing request, core return or installed-base rules.
def _s5b_task_debrief(log_id, log, w, parent):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    m = re.search(r" phase \d+ - Task (\d+): ([^:]+)", w.get("msdyn_workordersummary") or "")
    n, title = (int(m.group(1)), m.group(2).strip()) if m else (None, (w.get("msdyn_workordersummary") or wo)[:100])
    notes = (rq.get("notes") or "").strip()
    if not notes or notes == S5B_FAILURE:
        notes = title
    who = rq.get("confirmedBy")
    bks = [b for b in _q(f"bookableresourcebookings?$select=name,duration,starttime,endtime,_bookingstatus_value,_resource_value"
                         f"&$filter=_msdyn_workorder_value eq {wid}") if fv(b, "_bookingstatus_value") != "Canceled" and "COBOT" not in (b.get("name") or "")]
    if not who or who == "engineer":
        who = next((fv(b, "_resource_value") for b in bks), None) or "the engineer"
    hrs = sum(_s5i_hours(b) for b in bks)
    pos = {k: v for k, v in (rq.get("positions") or {}).items() if str(v or "").strip()}
    cfg = rq.get("installed") or rq.get("configuration")
    rec = n in (4, 6, 8) and (pos or cfg)
    tl = f"Task {n}: {title}" if n else title
    _s5_note(wid, f"Debrief (confirmed by {who}) - install task WO {wo}",
             f"{tl}\n{notes}\nHours from bookings: {hrs:g} h ({len(bks)} booking(s)).\n"
             + (("Installed configuration recorded for acceptance:\n" + (f"- configuration: {cfg}\n" if cfg else "")
                 + "\n".join(f"- {k} = {v}" for k, v in pos.items())) if rec else "No installed configuration recorded on this task."))
    _s5_complete(wid)
    _done(log_id, (f"Install task WO {wo} ({tl}) of {parent['msdyn_name']} debriefed by {who}: {hrs:g} h from {len(bks)} booking(s); WO Completed"
                   + (f"; {len(pos)} configuration position(s)" + (" and configuration" if cfg else "") + " recorded for acceptance" if rec else "")
                   + ". No claim, NCR, billing request or core return (install task).")[:400],
          {"task": n, "title": title, "hours": hrs, "bookings": len(bks), "positions": pos if rec else {}, "installed": cfg if rec else None})


def s5b_warrantydebrief(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    parent = _s5b_install_parent(wid)
    if parent:
        return _s5b_task_debrief(log_id, log, w, parent)
    rq = _s5_req(log)
    asset = _asset(w["_msdyn_customerasset_value"])
    eq = asset["lam_equipmentid"]
    notes = (rq.get("notes") or S5B_FAILURE).strip()
    who = rq.get("confirmedBy") or "the engineer"
    if not _s5b_charges(wid, ["Part", "Labor"]):
        _s5b_capture(w, rq)
    her = next((g for g in _s5b_charges(wid, ["Part"]) if g.get("lam_coverage") == S5B_COV["Warranty"]), None)
    if her:
        dv("PATCH", f"lam_wocharges({her['lam_wochargeid']})", {"lam_serialremoved": rq.get("removedSerial") or her.get("lam_serialremoved"),
                                                               "lam_serialnew": rq.get("newSerial") or f"SH-{stable_num(wo, eq, digits=5):05d}"})
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid}"):
        dv("PATCH", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})", {"msdyn_linestatus": 690970001})
    ib, applied = _s5b_ib(w, asset, rq)
    her = next((g for g in _s5b_charges(wid, ["Part"]) if g.get("lam_coverage") == S5B_COV["Warranty"]), None)
    pn = her["lam_name"].split(" Part ", 1)[-1] if her else "part"
    serial = (her or {}).get("lam_serialremoved") or "-"
    tc = f"TC-AM-{stable_num(wo, 'tc', digits=6):06d}"
    audit_log("Teamcenter", "AsMaintainedUpdate", {"lam_workorder": ("msdyn_workorders", wid)},
              {"equipment": eq, "workOrder": wo, "applied": applied, "rules": ib}, {"changeNotice": tc, "status": "Released"},
              f"WO {wo}: {len(applied)} as-maintained change(s) on {eq} released in Teamcenter ({tc}).")
    audit_log("Teamcenter", "FailureFeedback", {"lam_workorder": ("msdyn_workorders", wid)},
              {"part": pn, "serial": serial, "equipment": eq, "failure": notes[:500]}, {"feedbackId": f"TC-FB-{stable_num(wo, 'fb', digits=5):05d}"},
              f"WO {wo}: field failure of {pn} s/n {serial} fed back to engineering (Teamcenter).")
    core = ""
    if her and not re.search(r"RMA-\d+", _s5_ext(wid).get("lam_corereturn") or ""):
        core = _s5b_core(w, "start", pn, serial, "Failed part returned for warranty failure analysis")
    cl = _q(f"lam_warrantyclaims?$select=lam_warrantyclaimid,lam_name&$filter=_lam_workorder_value eq {wid}&$orderby=createdon asc&$top=1")
    if not cl and wo == "34534":
        # the hero keeps the demo number WC-5501 while it is not linked to another work order
        cl = _q("lam_warrantyclaims?$select=lam_warrantyclaimid,lam_name&$filter=lam_name eq 'WC-5501' and _lam_workorder_value eq null&$top=1")
    war_h = sum(float(g.get("lam_hours") or 0) for g in _s5b_charges(wid, ["Labor"]) if g.get("lam_coverage") == S5B_COV["Warranty"])
    cbody = {"lam_parts": f"{pn} {fv(her, '_lam_product_value') or ''}, serial {serial}"[:400] if her else None, "lam_laborhours": war_h,
             "lam_failurecontext": notes, "lam_claimstatus": CLAIM_STATUS["Submitted"], "lam_decision": CLAIM_DECISION["Pending"],
             "lam_decisionowner": S5B_OWNER, "lam_cqncrid": None,
             "lam_workorder@odata.bind": f"/msdyn_workorders({wid})", "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})"}
    if cl:
        cid, cname = cl[0]["lam_warrantyclaimid"], cl[0]["lam_name"]
        dv("PATCH", f"lam_warrantyclaims({cid})", cbody)
    else:
        cname = "WC-{}".format(_next_free("lam_warrantyclaims", "lam_name", 5502, "WC-{}"))
        cid = dv("POST", "lam_warrantyclaims?$select=lam_warrantyclaimid", {"lam_name": cname, **{k: v for k, v in cbody.items() if v is not None}})["lam_warrantyclaimid"]
    safety = re.search(r"pinch\w* fingers|injur\w+", notes, re.I)
    new_log("ComplianceQuest", "CreateNCR", {"lam_warrantyclaim": ("lam_warrantyclaims", cid), "lam_workorder": ("msdyn_workorders", wid)},
            {"claim": cname, "workOrder": wo, "equipment": eq, "parts": [pn] if her else [], "serial": serial, "failure": notes,
             "evidence": [f"{pn} s/n {serial}: {her.get('lam_ibrule')}"] if her else [], "safetyEvent": safety.group(0) if safety else None,
             "disposition": "Decon, then return to factory for quality investigation", "source": "WO debrief"},
            state=f"Debrief WO {wo}: raising the non-conformance for {pn} s/n {serial} in ComplianceQuest.")
    lines, tot, basis = _s5_lines(_wo(wid))
    sc = f"SC-{stable_num(wo, 'sc', digits=7):07d}"
    audit_log("SAP Service Mgmt", "ServiceConfirmation", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "lines": lines, "billingBasis": basis}, {"confirmation": sc, "warrantyCost": tot["covered"], "billable": tot["billable"]},
              f"WO {wo}: service confirmation {sc} ({basis}); warranty {tot['covered']:,.0f} USD, billable {tot['billable']:,.0f} USD.")
    br = None
    bl = [l for l in lines if l["basis"] == "Billable"]
    if bl:
        br = f"BR-{stable_num(wo, 'br', digits=7):07d}"
        audit_log("SAP S/4HANA", "BillingRequest", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "soldTo": fv(w, "_msdyn_billingaccount_value"), "lines": bl}, {"billingRequest": br, "amount": tot["billable"], "status": "Open"},
                  f"WO {wo}: billing request {br} for the uncovered work, {tot['billable']:,.0f} USD.")
        for g in _s5b_charges(wid):
            if g.get("lam_coverage") == S5B_COV["Billable"]:
                dv("PATCH", f"lam_wocharges({g['lam_wochargeid']})", {"lam_chargestatus": S5B_ST["Billed"], "lam_extref": br})
    hrs = sum(l["qty"] for l in lines if l["type"] in ("Labor", "Travel"))
    wd = f"WDA-{stable_num(wo, 'act', digits=6):06d}"
    audit_log("Workday Adaptive", "ActualsPublish", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "hours": hrs, "warrantyCost": tot["covered"], "billable": tot["billable"]}, {"version": wd, "status": "Accepted"},
              f"WO {wo}: actuals ({hrs:g} h; warranty {tot['covered']:,.0f} USD) published to Workday Adaptive {wd}.")
    patch = {"lam_billingbasis": BILL[basis], "lam_billingrequest": br,
             "msdyn_workordersummary": ((w.get("msdyn_workordersummary") or "") + f"\nDebrief ({who}): {notes}")[:4000]}
    dv("PATCH", f"msdyn_workorders({wid})", {k: v for k, v in patch.items() if v is not None})
    _s5_note(wid, f"Debrief (confirmed by {who}) - WO {wo}", notes)
    kb, kpath = _s5b_kb(w, asset, notes, pn)
    _s5_complete(wid)
    dv("PATCH", f"msdyn_customerassets({asset['msdyn_customerassetid']})", {"lam_toolstatus": TOOL_UP})
    out = (f"Debrief WO {wo} ({who}): IB {'; '.join(ib)}; Teamcenter {tc}; claim {cname} submitted from the debrief; CQ NCR raised ({pn} s/n {serial}"
           f"{', EHS' if safety else ''}); SAP {sc}" + (f", billing request {br} {tot['billable']:,.0f} USD" if br else "") + f"; Workday {wd}; "
           + (core + "; " if core else "") + f"knowledge candidate ({kpath}).")
    _done(log_id, out, {"lines": lines, "totals": tot, "basis": basis, "claim": cname, "billingRequest": br, "ib": ib, "kb": kb})


def _s5b_kb(w, asset, notes, pn):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    model, cfg = _model(asset), asset.get("lam_configasmaintained") or ""
    src = [{"id": "DEBRIEF", "title": "Work order debrief", "text": f"WO {wo} on {asset['lam_equipmentid']} ({model}). Engineer notes: {notes}"}]
    pdn = _q(f"annotations?$select=notetext&$filter=_objectid_value eq {wid} and startswith(subject,'Shift pass-down')&$orderby=createdon desc&$top=1")
    if pdn:
        src.append({"id": "PASSDOWN", "title": "Shift pass-down", "text": pdn[0]["notetext"]})
    esc = _q(f"annotations?$select=notetext&$filter=_objectid_value eq {wid} and (startswith(subject,'Product support guidance') or "
             "startswith(subject,'Escalation answer'))&$orderby=createdon desc&$top=1")
    if esc:
        src.append({"id": "ESCALATION", "title": "Escalation to Product Support", "text": esc[0]["notetext"]})
    ids = [s["id"] for s in src]
    tag = lambda *k: (" [" + ", ".join(x for x in k if x in ids) + "]") if any(x in ids for x in k) else ""  # noqa: E731

    def rules():
        return {"title": f"Silicon HER cracks early on {model}: replace the HER and the quartz cover rings together",
                "symptom": "Particles at the wafer edge; HER cracked at the outer edge well before rated life." + tag("DEBRIEF"),
                "cause": "Worn quartz cover rings let the HER run hot at the outer edge." + tag("ESCALATION", "DEBRIEF"),
                "resolution": ["LOTO and vent the chamber." + tag("DEBRIEF"), f"Replace the HER {pn} and both quartz cover rings." + tag("DEBRIEF", "ESCALATION"),
                               "Torque the clamp ring to the procedure value." + tag("ESCALATION"),
                               "Return the cracked HER for failure analysis under the warranty claim." + tag("ESCALATION", "DEBRIEF")],
                "verification": "Particle check at the wafer edge after the wetclean recovery.",
                "safetyNotes": ["Use the two-hand ring tool to keep fingers clear of the clamp." + tag("ESCALATION", "DEBRIEF")],
                "appliesTo": {"model": model, "config": cfg}, "passdown": {"done": [f"HER {pn} and quartz cover rings replaced"], "open": ["HER failure analysis"]},
                "citations": ids, "confidence": 0.8}

    data, path, res = ai_run("A13", {"workOrder": wo, "model": model, "config": cfg}, rules,
                             threshold=AGENT_PACK.get("A13", {}).get("threshold", 0.6), context=src, timeout=40)
    if path == "AI":
        why = _a13_check(data, src)
        if why:
            logging.warning("s5b A13 check failed, using template: %s", why)
            data, path = rules(), "Rules fallback"
    article = (["Symptom: " + data["symptom"], "Cause: " + data["cause"], "Resolution:"] + [f"{i}. {s}" for i, s in enumerate(data["resolution"], 1)]
               + (["Verification: " + data["verification"]] if data.get("verification") else [])
               + (["Safety:"] + [f"- {s}" for s in data["safetyNotes"]] if data.get("safetyNotes") else [])
               + [f"Applies to: {model}" + (f", {cfg}" if cfg else ""), "Sources: " + ", ".join(ids)])
    src_names = {"DEBRIEF": "Debrief", "PASSDOWN": "Pass-Down", "ESCALATION": "Escalation"}
    art = _kb_candidate(wid, {
        "title": data["title"][:160], "content": _html_body(article),
        "description": f"Candidate from debrief WO {wo} | sources {', '.join(src_names[i] for i in ids)} | {path}",
        "lam_source": KB_FROM_DEBRIEF, "lam_citations": f"WO {wo} " + ", ".join(src_names[i] for i in ids),
        "lam_validator": "Product Support (Dr. Elena Rossi) - must validate; the agent cannot publish", "lam_workorder@odata.bind": f"/msdyn_workorders({wid})"},
        f"Candidate from debrief WO {wo} |")
    agent_action(f"Knowledge Drafter: WO {wo}", AGENT_KBDRAFT, {"workOrder": wo, "sources": ids},
                 json.dumps({"articleId": art["knowledgearticleid"], "title": data["title"], "published": False, "sources": ids,
                             "draftText": "\n".join(article)}, indent=1),
                 res.confidence if res and path == "AI" else 0.8, wo_id=wid, human=None, ref=f"WO {wo}", **ai_audit(path, res))
    return {"articleId": art["knowledgearticleid"], "sources": ids}, f"{path}; sources {', '.join(ids)}"


def s5b_cq_apply(log, req, res):
    out = _s5b_orig_cq_apply(log, req, res)
    if log.get("_lam_workorder_value"):
        ids = res["ncrId"] + (f"; {res['ehsId']}" if res.get("ehsId") else "")
        dv("PATCH", f"msdyn_workorders({log['_lam_workorder_value']})", {"lam_cqreference": ids[:100]})
        out = (out + f" CQ reference on WO {req.get('workOrder')}.")[:400]
    return out


# ---- UC5.4-12, D-19: configurable closure rule for an open core return
def _s5_close(w, how):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    x = dv("GET", f"msdyn_workorders({wid})?$select=lam_corereturn,lam_cqreference")
    cur = x.get("lam_corereturn") or ""
    if cur.startswith("Open"):
        rules = _s5b_rules("Core return closure")
        rid = "R-CORE-QUAL" if x.get("lam_cqreference") else "R-CORE-EXCH"
        r = rules.get(rid)
        if r and r["outcome"] == "Linked follow-up":
            rma = re.search(r"RMA-\d+", cur).group(0)
            body = {"subject": f"Core return {rma} follow-up - WO {wo}"[:200], "lam_detectedby": "Field Service Agent", "prioritycode": 1,
                    "description": f"Owner: Service Logistics\n{cur}. {rid}: {r.get('lam_name') or ''}. The WO closed; the return stays tracked here.",
                    "scheduledend": (dt.datetime.utcnow() + dt.timedelta(days=14)).isoformat(timespec="seconds") + "Z",
                    f"{regarding_nav('task', 'msdyn_workorder')}@odata.bind": f"/msdyn_workorders({wid})"}
            try:
                dv("POST", "tasks", body)
            except RuntimeError:
                body.pop(f"{regarding_nav('task', 'msdyn_workorder')}@odata.bind")
                dv("POST", "tasks", body)
            dv("PATCH", f"msdyn_workorders({wid})", {"lam_corereturn": f"Follow-up {rma} (linked task, {rid})"[:100]})
            ok, out = _s5b_orig_close(w, how)
            return ok, (out + f" Core return {rma} continues as a linked follow-up ({rid}).") if ok else out
        if r:
            ok, out = _s5b_orig_close(w, how)
            return ok, (out + f" ({rid}: {r['outcome']})") if not ok else out
    return _s5b_orig_close(w, how)


# ---- UC5.5-07/08/09: validation routes uncovered lines to billing; decision owner; claim tracked to closure
def s5b_validatewarranty(log_id, log):
    _s5b_orig_validate(log_id, log)
    cl_id = log["_lam_warrantyclaim_value"]
    cl = dv("GET", f"lam_warrantyclaims({cl_id})?$select=lam_name,lam_failurecontext,_lam_workorder_value")
    wid = cl.get("_lam_workorder_value")
    ch = _s5b_charges(wid) if wid else []
    owner = f"{_who(log)} ({S5B_OWNER.replace('(synthetic) ', '')})"
    if not ch:
        dv("PATCH", f"lam_warrantyclaims({cl_id})", {"lam_decisionowner": owner[:100]})
        return
    ctx = cl.get("lam_failurecontext") or ""
    head, _, val = ctx.partition("\n\nValidation")
    vl = val.split("\n")
    br = dv("GET", f"msdyn_workorders({wid})?$select=lam_billingrequest").get("lam_billingrequest") or "SAP billing"
    bill = [f"BILLABLE {_s5b_bill_text(g)}: {(g.get('lam_ibrule') or 'R-WAR-03').split('|')[-1].strip()} -> {br}, {float(g.get('lam_amountusd') or 0):,.0f} USD"
            for g in ch if g.get("lam_coverage") == S5B_COV["Billable"]]
    total = sum(float(g.get("lam_amountusd") or 0) for g in ch if g.get("lam_coverage") == S5B_COV["Billable"])
    keep = [vl[0]] + [l for l in vl[1:] if l.strip() and not l.startswith("NOT ")]
    dv("PATCH", f"lam_warrantyclaims({cl_id})", {"lam_failurecontext": head + "\n\nValidation" + "\n".join(keep + bill), "lam_decisionowner": owner[:100]})
    prev = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_businessstate").get("lam_businessstate") or ""
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": (f"Uncovered {total:,.0f} USD routed to {br}; decision owner {owner}. " + prev)[:400]})


def _s5b_bill_text(g):
    t = {v: k for k, v in S5B_LINE.items()}.get(g.get("lam_linetype"), "Part")
    if t == "Part":
        return f"{g['lam_name'].split(' Part ', 1)[-1]} {fv(g, '_lam_product_value') or ''} x{float(g.get('lam_qty') or 1):g}".replace("  ", " ")
    if t == "Labor":
        return f"labor {float(g.get('lam_hours') or 0):g} h ({g.get('lam_resource') or '-'})"
    if t == "Travel":
        return f"travel {float(g.get('lam_hours') or 0):g} h"
    return f"expenses ({g.get('lam_reason') or 'other'})"


def s5b_closeclaim(log_id, log):
    cl_id = log["_lam_warrantyclaim_value"]
    cl = dv("GET", f"lam_warrantyclaims({cl_id})?$select=lam_name,lam_claimstatus,lam_failurecontext,lam_decisionowner,lam_cqncrid,_lam_workorder_value")
    if cl.get("lam_claimstatus") != CLAIM_STATUS["Decided"]:
        return _done(log_id, f"Claim {cl['lam_name']} is not decided yet; validate it first.", failed=True)
    m = re.search(r"credit ([\d,]+) USD", cl.get("lam_failurecontext") or "")
    credit = float(m.group(1).replace(",", "")) if m else 0.0
    wid = cl.get("_lam_workorder_value")
    cm = f"CM-{stable_num(cl['lam_name'], 'credit', digits=7):07d}"
    audit_log("SAP S/4HANA", "WarrantyCredit", {"lam_warrantyclaim": ("lam_warrantyclaims", cl_id), "lam_workorder": ("msdyn_workorders", wid)},
              {"claim": cl["lam_name"], "credit": credit, "currency": "USD"}, {"creditMemo": cm, "status": "Posted"},
              f"Claim {cl['lam_name']}: warranty credit {credit:,.0f} USD posted ({cm}).")
    owner = cl.get("lam_decisionowner") or f"{_who(log)} (Warranty Administrator)"
    dv("PATCH", f"lam_warrantyclaims({cl_id})", {"lam_claimstatus": CLAIM_STATUS["Closed"], "lam_decisionowner": owner[:100]})
    if wid:
        for g in _s5b_charges(wid):
            if g.get("lam_coverage") == S5B_COV["Warranty"]:
                dv("PATCH", f"lam_wocharges({g['lam_wochargeid']})", {"lam_chargestatus": S5B_ST["Credited"], "lam_extref": cm})
    _done(log_id, f"Claim {cl['lam_name']} closed by {owner}: credit {credit:,.0f} USD posted in SAP ({cm}). Quality record "
                  f"{cl.get('lam_cqncrid') or '-'} stays open in ComplianceQuest independently of the claim.", {"creditMemo": cm, "credit": credit})


# ---- FC-04/05/07/09: field change priority, customer window confirmation, verified closure per tool
def _s5b_whereused(fc_id):
    r = _q(f"lam_integrationlogs?$select=lam_response&$filter=_lam_fieldchange_value eq {fc_id} and lam_operation eq 'WhereUsed' and lam_logstatus eq {LOG['Completed']}"
           "&$orderby=createdon desc&$top=1")
    if not r or not r[0].get("lam_response"):
        return None
    j = json.loads(r[0]["lam_response"])
    return j.get("final") or j


def s5b_fcprioritize(log_id, log):
    fc_id = log["_lam_fieldchange_value"]
    fc = _fc(fc_id)
    tc = _s5b_whereused(fc_id)
    if not tc:
        return _done(log_id, f"{fc['lam_name']}: find the affected tools first.", failed=True)
    note = FIXTURES.get("teamcenter.whereused", {}).get("asMaintained", {})
    ch = _fc_change(fc)[1]
    wos = {w["_msdyn_customerasset_value"]: w for w in
           _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,lam_fcverified,_msdyn_customerasset_value&$filter=_lam_fieldchange_value eq {fc_id}")}
    ranked = []
    for t in [t for t in tc["tools"] if t["status"] == "AFFECTED"]:
        a = _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=lam_equipmentid eq '{_s(t['equipmentId'])}'&$top=1")
        a = a[0] if a else {}
        score, why = 2, ["CD drift risk on gate etch (all affected tools)"]
        if a.get("lam_toolstatus") == TOOL_DOWN:
            score += 3
            why.append("tool down")
        cases = _q(f"incidents?$select=lam_caseid&$filter=_lam_asset_value eq {a['msdyn_customerassetid']} and statecode eq 0") if a else []
        if cases:
            score += len(cases)
            why.append(f"{len(cases)} open case(s) {', '.join(c.get('lam_caseid') or '' for c in cases)}")
        rec = note.get(t["equipmentId"]) or {}
        if rec.get("note"):
            score += int(rec.get("riskScore") or 1)
            why.append(rec["note"].rstrip("."))
        w = wos.get(a.get("msdyn_customerassetid"))
        waiting = bool(w and ch and not w.get("lam_fcverified") and not _s5b_fc_recorded(w["msdyn_workorderid"], ch)[0])
        if waiting:
            why.append(f"work recorded on WO {w['msdyn_name']}, awaiting verification")
        ranked.append((score, t["equipmentId"], why, waiting))
    ranked.sort(key=lambda r: (r[3], -r[0], r[1]))
    text = "\n".join(f"{i}. {eq} (score {s}): {'; '.join(w)}" for i, (s, eq, w, _) in enumerate(ranked, 1))
    # campaign windows are handed out in lam_affectedtools order: keep it in priority order
    dv("PATCH", f"lam_fieldchanges({fc_id})", {"lam_priorityrank": text, "lam_affectedtools": " ".join(r[1] for r in ranked)})
    agent_action(f"Field change priority: {fc['lam_name']}", AGENT_FIELDCHANGE, {"change": fc["lam_name"], "criteria": ["tool down", "open cases", "risk", "combine with PM"]},
                 text, 0.9, human=None, ref=fc["lam_name"], fc_id=fc_id)
    _done(log_id, f"{fc['lam_name']}: {len(ranked)} affected tools ranked by criticality and risk: " + ", ".join(r[1] for r in ranked) + ".", {"ranked": text})


def s5b_fcwindow(log_id, log):
    fc_id = log["_lam_fieldchange_value"]
    fc = _fc(fc_id)
    rq = _s5_req(log)
    window = (rq.get("window") or "Q2 2027").strip()
    who = rq.get("contact") or "Customer 2 fab manager, Fab 12A"
    when = rq.get("date") or dt.date.today().isoformat()
    text = f"Customer 2 confirmed {window} window - {who}, {when}; recorded by {_who(log)}"
    dv("PATCH", f"lam_fieldchanges({fc_id})", {"lam_customertiming": text[:400]})
    # priority 1 gets the earliest slot: same slots as campaign WO creation, in lam_affectedtools (= priority) order
    eqs = (fc.get("lam_affectedtools") or "").split()
    start, end = _quarter(text)
    slot = max(7, ((end - start).days - 14) // max(len(eqs), 1))
    ch = _fc_change(fc)[1] or {}
    days = max(2, int(float(ch.get("hoursPerTool") or 8) // 8) + 1)
    # only open campaign WOs take the window (Unscheduled / Scheduled / In Progress); Completed, Posted and Canceled ones are left as they are
    wos = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,lam_fcverified,_msdyn_customerasset_value&$filter=_lam_fieldchange_value eq {fc_id}"
             " and msdyn_systemstatus lt 690970003")
    moved = []
    for w in wos:
        body = {"lam_customerwindow": text[:400]}
        eq = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=lam_equipmentid").get("lam_equipmentid") if w.get("_msdyn_customerasset_value") else None
        booked = _q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}&$top=1")
        if eq in eqs and not w.get("lam_fcverified") and not booked:
            ws = start + dt.timedelta(days=7 + eqs.index(eq) * slot)
            body.update(msdyn_timefrompromised=f"{ws.isoformat()}T16:00:00Z", msdyn_timetopromised=f"{(ws + dt.timedelta(days=days)).isoformat()}T16:00:00Z")
            moved.append(f"{eqs.index(eq) + 1}. {eq} WO {w['msdyn_name']} from {ws:%d %b %Y}")
        dv("PATCH", f"msdyn_workorders({w['msdyn_workorderid']})", body)
    moved.sort()
    agent_action(f"Customer window confirmed: {fc['lam_name']}", AGENT_FIELDCHANGE, {"change": fc["lam_name"], "window": window, "contact": who},
                 text + (f"; {len(wos)} campaign WO(s) updated." if wos else "; campaign WOs will use this window, in priority order.")
                 + ("\nSlots in priority order:\n" + "\n".join(moved) if moved else ""), 0.95,
                 human=None, ref=fc["lam_name"], fc_id=fc_id)
    _done(log_id, f"{fc['lam_name']}: {text}" + (f"; {len(wos)} campaign WO(s) updated" + (", slots in priority order" if moved else "") + "." if wos else "."))


def _s5b_kit_prod(pn, label):
    p = _s5b_prod(pn)
    if p:
        return p
    tmpl = _q("products?$select=_defaultuomid_value,_defaultuomscheduleid_value&$filter=startswith(productnumber,'UPG-') and statecode eq 0&$top=1")
    if not tmpl:
        return None
    pid = dv("POST", "products?$select=productid", {
        "name": f"(synthetic) {label}"[:100], "productnumber": pn, "quantitydecimal": 0, "msdyn_fieldserviceproducttype": 690970000, "price": 0,
        "defaultuomscheduleid@odata.bind": f"/uomschedules({tmpl[0]['_defaultuomscheduleid_value']})",
        "defaultuomid@odata.bind": f"/uoms({tmpl[0]['_defaultuomid_value']})"})["productid"]
    try:
        dv("POST", f"products({pid})/Microsoft.Dynamics.CRM.PublishProductHierarchy", {})
    except Exception as e:  # noqa: BLE001 - already active in orgs without product-hierarchy publishing
        logging.warning("publish %s: %s", pn, e)
    return _s5b_prod(pn)


def _s5b_fc_execute(w, ch, kit):
    """Field change executed on site before verification: qualified crew (completed bookings), kit consumed, debrief note. -> summary text."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    need, hrs = int(ch.get("engineers") or 1), float(ch.get("hoursPerTool") or 8)
    m = re.search(r"([A-Za-z][A-Za-z ]*?) L(\d)\+?", ch.get("skill") or "")
    live = [b for b in _q(f"bookableresourcebookings?$select=_resource_value,_bookingstatus_value&$filter=_msdyn_workorder_value eq {wid}")
            if fv(b, "_bookingstatus_value") not in ("Canceled", "Cancelled")]
    crew = [fv(b, "_resource_value") for b in live]
    if len(live) < need:
        have = {b.get("_resource_value") for b in live}

        def lvl(r):
            if not m:
                return 1
            return max([int(c.rsplit(" L", 1)[1]) for c in r["chars"] if c and c.startswith(m.group(1).strip() + " L") and c.rsplit(" L", 1)[1].isdigit()] or [0])
        cands = sorted(((lvl(r), k, r) for k, r in _resources().items() if k.startswith("ENG-") and r["bookableresourceid"] not in have
                        and (not m or lvl(r) >= int(m.group(2)))), key=lambda x: (-x[0], x[1]))
        end = dt.datetime.utcnow().replace(minute=0, second=0, microsecond=0)
        for _, k, r in cands[:need - len(live)]:
            _book(f"{wo} {k}", r["bookableresourceid"], wid, end - dt.timedelta(hours=hrs), end, "Completed")
            crew.append(r["name"])
    p = _s5b_kit_prod(kit, ch.get("title") or kit)
    qty = float(ch.get("kitPerTool") or 1)
    if p:
        _add_part(wid, p, qty)
        for wp in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid} and _msdyn_product_value eq {p['productid']}"):
            dv("PATCH", f"msdyn_workorderproducts({wp['msdyn_workorderproductid']})", {"msdyn_linestatus": 690970001, "msdyn_quantity": qty})
    for t in _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid&$filter=_msdyn_workorder_value eq {wid}"):
        try:
            dv("PATCH", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})", {"msdyn_percentcomplete": 100.0})
        except Exception as e:  # noqa: BLE001 - task progress is cosmetic
            logging.warning("fc task complete %s: %s", wo, e)
    text = (f"Field change {ch['fco']} installed on WO {wo}: kit {kit} x{qty:g} fitted and consumed; {hrs:g} h x {len(crew)} engineer(s) "
            f"({', '.join(c for c in crew if c)}; skill {ch.get('skill')}). Safety: {ch.get('safety') or 'per FCO'}. QC: {ch.get('qc') or 'per FCO'} - passed. "
            "Lam-funded (entitled); no customer charge.")
    _s5_note(wid, f"Debrief - field change WO {wo}", text)
    return f"Crew {', '.join(c for c in crew if c)} ({hrs:g} h each), kit {kit} x{qty:g} used, debrief recorded."


def _s5b_fc_recorded(wid, ch):
    """Decision D2: work recorded on a campaign WO -> (missing, completed bookings, Used kit lines). Nothing is created here."""
    kit, bom = ch["kit"].replace("(synthetic) ", ""), ch["appliesTo"]["fixedInBom"]
    missing = []
    bks = [b for b in _q(f"bookableresourcebookings?$select=name,_resource_value,_bookingstatus_value&$filter=_msdyn_workorder_value eq {wid}")
           if fv(b, "_bookingstatus_value") == "Completed"]
    if not bks:
        missing.append("no completed booking")
    p = _s5b_prod(kit)
    used = _q(f"msdyn_workorderproducts?$select=msdyn_quantity&$filter=_msdyn_workorder_value eq {wid} and _msdyn_product_value eq {p['productid']}"
              " and msdyn_linestatus eq 690970001") if p else []
    if not used:
        missing.append(f"kit {kit} not consumed")
    notes = [n for n in _q(f"annotations?$select=subject,notetext&$filter=_objectid_value eq {wid} and startswith(subject,'Debrief')")
             if re.search(rf"\b(BOM )?rev(ision)? {re.escape(bom)}\b", n.get("notetext") or "", re.I)]
    if not notes:
        missing.append(f"no debrief note recording BOM revision {bom}")
    return missing, bks, used


def s5b_fcverify(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    fcw = dv("GET", f"msdyn_workorders({wid})?$select=_lam_fieldchange_value,lam_fcverified")
    fc_id = fcw.get("_lam_fieldchange_value")
    if not fc_id:
        return _done(log_id, f"WO {wo} is not a field change work order.", failed=True)
    # the notice's integration trail reads logs linked to the notice: show refusals and verifications there too
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_fieldchange@odata.bind": f"/lam_fieldchanges({fc_id})"})
    if fcw.get("lam_fcverified"):
        return _done(log_id, f"WO {wo} already verified: {fcw['lam_fcverified']}.")
    fc = _fc(fc_id)
    ch = _fc_change(fc)[1]
    if not ch:
        return _done(log_id, f"{fc['lam_name']}: no released change in Teamcenter for this notice.", failed=True)
    a = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=msdyn_customerassetid,lam_equipmentid,lam_installedupgrades")
    eq = a["lam_equipmentid"]
    kit = ch["kit"].replace("(synthetic) ", "")
    missing, bks, used = _s5b_fc_recorded(wid, ch)
    if missing:
        return _done(log_id, f"WO {wo} not verified: {'; '.join(missing)}.", {"missing": missing}, failed=True)
    crew = sorted({fv(b, "_resource_value") or "" for b in bks} - {""})
    bom = ch["appliesTo"]["fixedInBom"]
    done_txt = (f"booking{'s' if len(bks) != 1 else ''} {', '.join(b.get('name') or '' for b in bks)} completed ({', '.join(crew)}), "
                f"kit {kit} x{sum(float(u.get('msdyn_quantity') or 0) for u in used):g} used, BOM revision {bom}")
    tc = f"TC-VF-{stable_num(wo, 'verify', digits=6):06d}"
    audit_log("Teamcenter", "VerifyAsMaintained", {"lam_workorder": ("msdyn_workorders", wid), "lam_fieldchange": ("lam_fieldchanges", fc_id)},
              {"equipment": eq, "fco": ch["fco"], "kit": kit, "expectedBom": ch["appliesTo"]["fixedInBom"]},
              {"bomRevision": ch["appliesTo"]["fixedInBom"], "verified": True, "record": tc},
              f"{eq}: as-maintained BOM revision {ch['appliesTo']['fixedInBom']} verified in Teamcenter ({tc}) after WO {wo}.")
    up = f"{kit} fitted on WO {wo} ({ch['fco']}, {dt.date.today()})"
    dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", {"lam_installedupgrades": "; ".join(x for x in (a.get("lam_installedupgrades"), up) if x)[:4000]})
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_fcverified": f"Verified {dt.date.today()}: BOM rev {ch['appliesTo']['fixedInBom']} ({tc})"[:100]})
    _s5_close_one(wid)
    tcr = _s5b_whereused(fc_id) or {"tools": []}
    done_n, scope, pct = _fc_compliance(fc_id, tcr["tools"])
    st = "Complete" if scope and pct >= 100 else "In Progress"
    dv("PATCH", f"lam_fieldchanges({fc_id})", {"lam_compliancepct": pct, "lam_fcstatus": FC_STATUS[st]})
    agent_action(f"Field change verified: {eq} ({fc['lam_name']})", AGENT_FIELDCHANGE, {"workOrder": wo, "equipment": eq, "teamcenter": tc},
                 f"{eq} verified compliant ({tc}); WO {wo} closed. Compliance {done_n} of {scope} = {pct:g}%.", 0.95, wo_id=wid, human=None,
                 ref=fc["lam_name"], fc_id=fc_id)
    _done(log_id, f"WO {wo} verified: {done_txt} ({eq}, Teamcenter {tc}); WO closed. {fc['lam_name']} compliance "
                  f"{done_n} of {scope} = {pct:g}% ({st}).", {"pct": pct})


APPLY.update({"cq.createncr": s5b_cq_apply, "sap.createsparesorder": s5b_apply_spares})
INTERNAL.update({"fsagent.s5breworkorder": s5b_reworkorder, "fsagent.s5bpartsrequest": s5b_partsrequest, "fsagent.s5bpartsstatus": s5b_partsstatus,
                 "fsagent.s5bexpertask": s5b_expertask, "fsagent.s5bpassdown": s5b_passdown, "fsagent.s5bcore": s5b_core,
                 "fsagent.s5bcaptureline": s5b_captureline, "fsagent.s5bwarrantydebrief": s5b_warrantydebrief, "fsagent.s5bcloseclaim": s5b_closeclaim,
                 "fsagent.s5bfcprioritize": s5b_fcprioritize, "fsagent.s5bfcwindow": s5b_fcwindow, "fsagent.s5bfcverify": s5b_fcverify,
                 "fsagent.validatewarranty": s5b_validatewarranty, "fsagent.debrief": s5b_debrief})
