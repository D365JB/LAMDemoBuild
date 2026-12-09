# s2: Scenario 2 gaps (refurb, upgrade, evaluation, software, revisions): scenes 2.6-2.9 and inserts into 2.1-2.5.
# Runs inside lam_integration's globals (exec'd by infra/pack_code.py after s1b, so the _s1b_ helpers are available).
# Scenario 2 uses FIDs 23461/23463-23466/23468-23469, deal 70004, quotes 400128-400135,
# POs 4500099131-136/4500098776 and tool 21345. Legacy Scene 1 PO 4500099120 retains its buy-out rules.
#
# Demo Control "S2Action" logs (posted by lam_/html/gap_s2_variants.html) carry {"action": ...}:
#   vcCheck / stewardFix / newUpgradeVersion          upgrade 23461: SAP VC + IB check, IB data steward fix, RF2-only version 400128_v2
#   requestSlot {oppid}                               slot request -> Kinaxis -> SAP order (D365 order tagged with its release rule)
#   setSlotting / setShipping {oppid, value}          evaluation gates (EVAL-AUTOCAT: declined slotting -> forecast Lost)
#   runIntake {po}                                    PO Intake Agent on an s2 PO
#   resetBranch                                       23466 back to its start (run A decline -> run B ship-before-book)
#   extension / overdueCheck                          evaluation 23464: extension to 2027-07-31, overdue against the demo clock
#   tierApproval / tierDecide / legalDecision         software 23463: discount tier approval, legal review LR-23463-01
#   recomputeToolReq                                  net tool requirement on 90001 (reused Reliant tools)
#   revInside / revRound2 / costCheck / approvePending  revisions of approved refurb quote 400134 on deal 70004 (guardrails)

import threading as _s2_threading

S2_EVAL_OPPS = ("23462", "23464", "23466", "23469")
S2_SLOT_OPPS = {"23468": "400134_v1", "23461": "400128_v2", "23466": "400133_v1"}
S2_SW_PO, S2_SW_ORDER, S2_SW_KEY = "4500098776", "880145", "LISC098454"
S2_BUYOUT_PO = "4500099136"
# Retain the original Scene 1 buy-out's processing rules, but never seed/reset it from Scenario 2.
S2_POS = ("4500099120", S2_BUYOUT_PO, "4500099131", "4500099132", "4500099133", "4500099134", "4500098776")
S2_OT = {"System": 520000000, "Upgrade": 520000001, "Evaluation": 520000002, "Software": 520000003}
S2_TXN_OT = {520000000: "System", 520000002: "System", 520000003: "Upgrade", 520000004: "Evaluation", 520000005: "Software"}
S2_REL = {"23468": "REL-SYSTEM", "23461": "REL-UPGRADE-CFG", "23465": "REL-UPGRADE-KIT", "23466": "REL-EVAL", "23463": "REL-SOFTWARE",
          "23462": "BKP-EVAL-2", "23469": "BKP-EVAL-2"}
S2_GATE = {"Pending": 520000000, "Approved": 520000001, "Rejected": 520000002}
S2_FC = {"Upside": 100000002, "Commit": 100000003, "Lost": 100000006}
S2_ACCEPT_FAILED = 520000002
S2_LEGAL = {"Pending": 520000000, "Approved": 520000001, "Approved with changes": 520000002, "Rejected": 520000003}
S2_RT = {"Guardrail": 520000005, "Eval Auto-Category": 520000003, "Demo Clock": 520000009, "Software Tier": 520000007}
S2_ENT_TYPE = {"Upgrade": 520000002, "Software": 520000003}
S2_OPP_COLS = ("opportunityid,lam_oppid,name,estimatedvalue,estimatedclosedate,lam_transactiontype,lam_slottingapproval,lam_shippingapproval,"
               "lam_acceptanceresult,lam_evaloutcome,lam_buyoutpo,msdyn_forecastcategory,lam_forecastrisk,lam_gatestatus,_ownerid_value,"
               "_customerid_value,_pricelevelid_value,_lam_installedasset_value,lam_discounttier,lam_acceptancewindowend,lam_extensionend,"
               "lam_evaloverdue,lam_toolownership,lam_application,lam_node,lam_newfab,lam_originalapplication,lam_originalnode,lam_originalfab")
_S2_TL = _s2_threading.local()


def _s2_opp(oppid):
    return _s1b_opp(oppid, S2_OPP_COLS)


def _s2_oppid_of(guid):
    try:
        return dv("GET", f"opportunities({guid})?$select=lam_oppid").get("lam_oppid")
    except RuntimeError:
        return None


def _s2_quote(ver):
    r = _q(f"quotes?$select=quoteid,lam_quoteversionid,totalamount,paymenttermscode,_opportunityid_value,_pricelevelid_value,_customerid_value,"
           f"lam_configuration&$filter=lam_quoteversionid eq '{_s(ver)}'&$top=1")
    return r[0] if r else None


def _s2_rule(name):
    r = _q(f"lam_variantrules?$select=lam_name,lam_setting,lam_active,lam_threshold,lam_requirement,lam_approverrole,lam_watchedinput"
           f"&$filter=lam_name eq '{_s(name)}'&$top=1")
    return r[0] if r else None


def _s2_booking(po):
    r = _q(f"lam_bookings?$select=lam_bookingid,lam_name,lam_ponumber,lam_bookingstatus,lam_sapsoid,_lam_opportunity_value,lam_holdreason"
           f"&$filter=lam_ponumber eq '{_s(po)}'&$top=1")
    return r[0] if r else None


def _s2_patch_if(es, rid, cur, body):
    """Patch only the columns that change (opportunity updates re-trigger the webhook)."""
    diff = {k: v for k, v in body.items() if cur.get(k) != v}
    if diff:
        dv("PATCH", f"{es}({rid})", diff)
    return diff


def _s2_open_tasks(oid, prefix):
    return _q(f"tasks?$select=activityid,subject&$filter=_regardingobjectid_value eq {oid} and statecode eq 0 and startswith(subject,'{_s(prefix)}')")


def _s2_close_tasks(oid, prefix, resolution):
    for t in _s2_open_tasks(oid, prefix):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": resolution[:2000]})
        dv("PATCH", f"tasks({t['activityid']})", {"statecode": 1, "statuscode": 5})


def _s2_order_lines(qid):
    out = []
    for i, l in enumerate(_s1b_qlines(qid)):
        p = l.get("productid") or {}
        if p.get("productid"):
            pr = _q(f"products?$select=_defaultuomid_value&$filter=productid eq {p['productid']}")
            out.append({"lineitemnumber": (i + 1) * 10, "quantity": l.get("quantity") or 1, "ispriceoverridden": True,
                        "priceperunit": l.get("lam_finalprice") or l.get("priceperunit") or 0,
                        "productid@odata.bind": f"/products({p['productid']})",
                        "uomid@odata.bind": f"/uoms({l.get('_uomid_value') or pr[0]['_defaultuomid_value']})"})
    return out


# ------------------------------------------------------------------ upgrade 23461: SAP VC + installed-base check, IB data steward
def _s2_vc(oppid="23461"):
    o = _s2_opp(oppid)
    q = _s1b_primary_quote(o["opportunityid"])
    new_log("SAP S/4HANA", "VCCheck", {"lam_quote": ("quotes", q["quoteid"])},
            state=f"Upgrade {oppid}: checking {q['lam_quoteversionid']} against SAP VC and the installed tool's as-maintained record.")
    return q["lam_quoteversionid"]


def s2_vccheck(req):
    ver = _s2_vc(req.get("oppid") or "23461")
    return f"SAP VC check requested for {ver} (kits vs tool 21345 as maintained; IB record vs Teamcenter)."


def s2_stewardfix(req):
    a = _q("msdyn_customerassets?$select=msdyn_customerassetid,lam_asmaintainedbom,lam_installedupgrades&$filter=lam_equipmentid eq '21345'")[0]
    rec = (FIXTURES.get("sap.vccheck", {}).get("asMaintained") or {}).get("21345") or {}
    bom = rec.get("bom") or "BOM revision D (synthetic)"
    upg = rec.get("installedUpgrades") or "UPG-KGX-LINER (field change FCO-2026-114, 2026-08-14)"
    dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", {"lam_asmaintainedbom": bom, "lam_installedupgrades": upg})
    for t in _q("tasks?$select=activityid&$filter=statecode eq 0 and startswith(subject,'IB data steward: update equipment 21345')"):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"IB data steward updated 21345 from {rec.get('source') or 'Teamcenter'}: "
                                                                    f"BOM '{a.get('lam_asmaintainedbom')}' -> '{bom}'; installed upgrades "
                                                                    f"'{a.get('lam_installedupgrades')}' -> '{upg}'. SAP VC check re-run."})
        dv("PATCH", f"tasks({t['activityid']})", {"statecode": 1, "statuscode": 5})
    ver = _s2_vc("23461")
    return f"IB data steward fixed 21345 (BOM -> {bom}; upgrades -> {upg}); steward task closed; SAP VC re-check requested for {ver}."


def s2_newupgradeversion(req):
    if _s2_quote("400128_v2"):
        return "400128_v2 already exists."
    v1 = _s2_quote("400128_v1")
    change = ("400128_v2 vs 400128_v1: customer orders the RF upgrade kit only (UPG-KGX-RF2, 420,000); the HTESC kit is dropped. "
              "Configurable upgrade for installed tool 21345 (onsite).")
    qid = _s1b_new_quote(v1["quoteid"], "400128_v2", [("UPG-KGX-RF2", 1, 420000, 420000, None, None, "Tool 21345 (installed)")], change,
                         config=v1.get("lam_configuration"), versiontype="Accepted")
    o = _s2_opp("23461")
    dv("PATCH", f"opportunities({o['opportunityid']})", {"estimatedvalue": 420000})
    new_log("SAP S/4HANA", "VCCheck", {"lam_quote": ("quotes", qid)}, state="Upgrade 23461: checking 400128_v2 in SAP VC.")
    return "Accepted primary version 400128_v2 (RF2 only, 420,000) created; SAP VC check requested."


# ------------------------------------------------------------------ slot request -> Kinaxis -> SAP order at slot approval
def s2_requestslot(req):
    oppid = req.get("oppid") or "23468"
    o = _s2_opp(oppid)
    ver = S2_SLOT_OPPS.get(oppid)
    q = _s2_quote(ver) if ver else _s1b_primary_quote(o["opportunityid"])
    if not q:
        raise RuntimeError(f"quote {ver} not found for {oppid}")
    if o.get("lam_transactiontype") == TXN["Evaluation"] and o.get("lam_slottingapproval") != S2_GATE["Approved"]:
        st = fv(o, "lam_slottingapproval") or "Pending"
        _s2_patch_if("opportunities", o["opportunityid"], o, {"lam_gatestatus": f"Slot request waits: slotting approval is {st} "
                                                                                 "with the Product Group (rule AUTO-SLOTTING)."})
        return f"{oppid}: slot request not sent - slotting approval is {st}. Forecast stays {fv(o, 'msdyn_forecastcategory')}."
    if o.get("lam_transactiontype") == TXN["Evaluation"]:
        rel = _q(f"lam_bookings?$select=lam_name,lam_sapsoid&$top=1&$filter=_lam_opportunity_value eq {o['opportunityid']} "
                 f"and lam_bookingstatus eq {BOOKING['Released']} and lam_sapsoid ne null")
        if rel:
            return f"{oppid}: evaluation order {rel[0]['lam_sapsoid']} already released with {rel[0]['lam_name']}; no separate slot order needed."
    live = _q(f"lam_slotrequests?$select=lam_name,lam_slotstatus&$filter=_lam_opportunity_value eq {o['opportunityid']} "
              f"and _lam_quote_value eq {q['quoteid']}&$top=1")
    if live:
        return f"{oppid}: slot {live[0]['lam_name']} already exists ({fv(live[0], 'lam_slotstatus')})."
    name = "CTL-{}".format(_next_free("lam_slotrequests", "lam_name", 610200, "CTL-{}"))
    sid = dv("POST", "lam_slotrequests?$select=lam_slotrequestid", {
        "lam_name": name, "lam_slotstatus": SLOT["Submitted"], "lam_requesteddate": (dt.date.today() + dt.timedelta(days=270)).isoformat(),
        f"{_s1b_nav('lam_slotrequest', 'lam_opportunity', 'opportunity')}@odata.bind": f"/opportunities({o['opportunityid']})",
        f"{_s1b_nav('lam_slotrequest', 'lam_quote', 'quote')}@odata.bind": f"/quotes({q['quoteid']})"})["lam_slotrequestid"]
    time.sleep(6)
    if not _q(f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter=_lam_slotrequest_value eq {sid} and lam_operation eq 'SlotRequest'"):
        submit_slot(sid)
    return f"Slot request {name} for {oppid} ({q['lam_quoteversionid']}) submitted to Kinaxis; SAP order follows at slot approval."


def _s2_slot_order(log, res, o):
    """Slot approved: the D365 sales order mirrors the SAP order, tagged with order type, quote version and release rule."""
    so = res["SalesOrder"]
    if _q(f"salesorders?$select=salesorderid&$filter=lam_sapsoid eq '{_s(so)}'&$top=1"):
        return ""
    qid = log.get("_lam_quote_value")
    q = dv("GET", f"quotes({qid})?$select=lam_quoteversionid,_pricelevelid_value,_customerid_value") if qid else {}
    otype = S2_TXN_OT.get(o.get("lam_transactiontype"), "System")
    rule = S2_REL.get(o["lam_oppid"], "REL-SYSTEM")
    body = {"name": f"Order {so} ({q.get('lam_quoteversionid')})", "ordernumber": so, "lam_sapsoid": so, "lam_ordertype": S2_OT[otype],
            "lam_quoteversion": q.get("lam_quoteversionid"), "lam_releaserule": rule,
            "description": f"(s2) Created at slot approval for {o['lam_oppid']} ({otype} order, rule {rule}); released when the PO is booked.",
            "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})", "opportunityid@odata.bind": f"/opportunities({o['opportunityid']})"}
    if qid:
        body["quoteid@odata.bind"] = f"/quotes({qid})"
        body["order_details"] = _s2_order_lines(qid)
    pl = q.get("_pricelevelid_value") or o.get("_pricelevelid_value")
    if pl:
        body["pricelevelid@odata.bind"] = f"/pricelevels({pl})"
    _post_salesorder(body)
    if qid:
        dv("PATCH", f"quotes({qid})", {"lam_orderreference": so})
    return f"D365 {otype} order {so} created ({rule}); quote {q.get('lam_quoteversionid')} carries the order reference."


_s2_prev_so_apply = APPLY["sap.createsalesorder"]


def _s2_so_apply(log, req, res):
    out = _s2_prev_so_apply(log, req, res)
    if not log.get("_lam_booking_value") and log.get("_lam_opportunity_value"):
        try:
            o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select={S2_OPP_COLS}")
            if o.get("lam_oppid") in S2_SLOT_OPPS:
                out = f"{out} {_s2_slot_order(log, res, o)}".strip()
        except Exception:
            logging.exception("s2: slot order failed")
    return out[:400]


_s2_prev_so_booking = apply_sap_createsalesorder_booking


def apply_sap_createsalesorder_booking(log, req, res):
    po = str(req.get("poNumber") or "")
    if po not in S2_POS:
        return _s2_prev_so_booking(log, req, res)
    bid = log["_lam_booking_value"]
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,_lam_opportunity_value,_lam_quote_value,lam_poquoteref")
    o = dv("GET", f"opportunities({b['_lam_opportunity_value']})?$select={S2_OPP_COLS}")
    if o["lam_oppid"] == "23466":  # evaluation: reuse the order created at slot approval
        slot_so = _q(f"salesorders?$select=salesorderid,lam_sapsoid&$filter=_opportunityid_value eq {o['opportunityid']} and lam_customerpo eq null&$top=1")
        if slot_so:
            res = dict(res, SalesOrder=slot_so[0]["lam_sapsoid"])
    out = _s2_prev_so_booking(log, req, res)
    so = res["SalesOrder"]
    try:
        r = _q(f"salesorders?$select=salesorderid,description&$filter=lam_sapsoid eq '{_s(so)}'&$top=1")
        buyout = po == (o.get("lam_buyoutpo") or "")
        otype = "System" if buyout else S2_TXN_OT.get(o.get("lam_transactiontype"), "System")
        rule = S2_REL.get(o["lam_oppid"], "REL-SYSTEM")
        extra = ""
        if r:
            body = {"lam_ordertype": S2_OT[otype], "lam_releaserule": rule, "lam_customerpo": po,
                    "lam_quoteversion": b.get("lam_poquoteref") or None, "lam_releaseddate": dt.date.today().isoformat(),
                    "description": (f"(s2) {otype} order for {o['lam_oppid']}, release rule {rule}. " + (r[0].get("description") or ""))[:2000]}
            if buyout:
                body["lam_billingref"] = f"DM-{so}"
            dv("PATCH", f"salesorders({r[0]['salesorderid']})", {k: v for k, v in body.items() if v is not None})
        if b.get("_lam_quote_value"):
            dv("PATCH", f"quotes({b['_lam_quote_value']})", {"lam_orderreference": so})
        if buyout:
            today = dt.date.today().isoformat()
            dv("PATCH", f"lam_bookings({bid})", {"lam_billingref": f"DM-{so}",
                                                 "lam_requireddocs": f"Acceptance certificate ACC-{o['lam_oppid']}-01 (signed) - received; "
                                                                     f"Buy-out PO {po} at the accepted evaluation price - received (rule BKP-EVAL-2)"})
            dv("PATCH", f"opportunities({o['opportunityid']})", {
                "lam_toolownership": f"Customer-owned: title transferred on buy-out PO {po} (SAP order {so}, debit memo DM-{so})",
                "lam_ownershipdate": today, "lam_orderreference": so})
            _s1b_note("opportunity", "opportunities", o["opportunityid"], f"(s2) Ownership transferred to the customer ({today})",
                      f"Buy-out PO {po} booked through the PO Intake Agent with the signed acceptance certificate. SAP order {so}; "
                      f"billing by debit memo DM-{so}. Evaluation tool is now customer-owned.")
            extra = f" Buy-out: debit memo DM-{so}; ownership transferred to the customer."
        out = f"{out} Order tagged {otype} / {rule}.{extra}"
    except Exception:
        logging.exception("s2: booking order tagging failed")
    return out[:400]


# ------------------------------------------------------------------ PO intake: legal hold (software), buy-out documents, upgrade IB
_s2_prev_reference = Intake.reference


def _s2_reference(self):
    p = self.po
    if p.get("po") == S2_SW_PO:
        lr = _q("lam_legalreviews?$select=lam_name,lam_decision,lam_terms&$filter=lam_name eq 'LR-23463-01'&$top=1")
        if lr and lr[0].get("lam_decision") in (S2_LEGAL["Pending"], S2_LEGAL["Rejected"]):
            st = fv(lr[0], "lam_decision") or "Pending"
            self.note("HOLD", f"Legal review LR-23463-01 is {st}: the PO references quote {p.get('quoteRef')} with non-standard terms "
                              f"({(lr[0].get('lam_terms') or '')[:160]}). Booking waits for Legal (rule REL-SOFTWARE).")
            self.task(f"PO {p['po']}: legal review LR-23463-01 {st}", "Decide legal review LR-23463-01 on the modified software terms; "
                      "the PO is re-run automatically when Legal approves.", "Legal")
            return ("Held", f"Legal review LR-23463-01 {st}: software order waits for Legal approval of the modified terms.")
    out = _s2_prev_reference(self)
    if out is None and self.opp and p.get("po") in (S2_BUYOUT_PO, "4500099120"):
        oid = self.opp["opportunityid"]
        docs = _q(f"annotations?$select=annotationid,subject,filename,mimetype,documentbody&$filter=_objectid_value eq {oid} "
                  "and (startswith(subject,'(s2) Acceptance certificate') or startswith(subject,'(s1) Acceptance certificate'))&$top=1")
        rule = _s2_rule("BKP-EVAL-2") or {}
        if not docs:
            self.note("HOLD", f"Second booking pass ({rule.get('lam_name', 'BKP-EVAL-2')}): {rule.get('lam_setting') or 'acceptance certificate'} - "
                              "the signed acceptance certificate is missing.")
            self.task(f"PO {p['po']}: signed acceptance certificate missing", "Attach the customer's signed acceptance certificate "
                      f"to {self.opp['lam_oppid']} and re-run the PO.", "Order Manager")
            return ("Held", "Buy-out PO waits for the signed acceptance certificate (rule BKP-EVAL-2).")
        d = docs[0]
        dv("POST", "annotations", {"subject": d["subject"], "filename": d.get("filename"), "mimetype": d.get("mimetype"),
                                   "documentbody": d.get("documentbody"), "notetext": "Copied from the evaluation opportunity by the PO Intake Agent "
                                                                                       "(required document for rule BKP-EVAL-2).",
                                   f"{_s1b_nav('annotation', 'objectid', 'lam_booking')}@odata.bind": f"/lam_bookings({self.bid})"})
        self.patch["lam_requireddocs"] = f"Acceptance certificate {d.get('filename')} (signed) - received; Buy-out PO {p['po']} - received"
        self.note("OK", f"Second booking pass ({rule.get('lam_name', 'BKP-EVAL-2')}): signed acceptance certificate {d.get('filename')} found "
                        "and attached to the booking; buy-out PO at the accepted evaluation price.")
    return out


Intake.reference = _s2_reference

_s2_prev_after = Intake.after_booking


def _s2_upgrade_ib(it):
    o = dv("GET", f"opportunities({it.opp['opportunityid']})?$select=lam_oppid,_lam_installedasset_value,_customerid_value")
    aid = o.get("_lam_installedasset_value")
    if not aid:
        return "no installed tool linked"
    parent = dv("GET", f"msdyn_customerassets({aid})?$select=lam_equipmentid,_msdyn_account_value")
    kit = it.po["lines"][0]["material"]
    sfx = "RF2" if "RF2" in kit else "LINER"
    eq = parent.get("lam_equipmentid")
    name = f"{eq} / {kit}"
    so = _q(f"salesorders?$select=lam_sapsoid&$filter=_opportunityid_value eq {it.opp['opportunityid']}&$top=1")
    son = f"SAP order {so[0]['lam_sapsoid']}" if so else "SAP order requested"
    status = f"{kit} booked (PO {it.po['po']}, {son}); FS install per KB-2001; configuration updated at install"
    if not _q(f"msdyn_customerassets?$select=msdyn_customerassetid&$filter=_msdyn_parentasset_value eq {aid} and msdyn_name eq '{_s(name)}'"):
        dv("POST", "msdyn_customerassets", {"msdyn_name": name, "lam_equipmentid": f"{eq}-{sfx}", "lam_upgradestatus": status,
                                            f"{_s1b_nav('msdyn_customerasset', 'msdyn_parentasset', 'msdyn_customerasset')}@odata.bind": f"/msdyn_customerassets({aid})",
                                            f"{_s1b_nav('msdyn_customerasset', 'msdyn_account', 'account')}@odata.bind": f"/accounts({parent.get('_msdyn_account_value') or o['_customerid_value']})"})
    dv("PATCH", f"msdyn_customerassets({aid})", {"lam_upgradestatus": status})
    ent = f"ENT-{eq}-UPG-{sfx}"
    e = _q(f"entitlements?$select=entitlementid,statecode&$filter=name eq '{_s(ent)}'&$top=1")
    start = dt.date.today()
    if not e:
        eid = dv("POST", "entitlements?$select=entitlementid", {
            "name": ent, "startdate": start.isoformat(), "enddate": start.replace(year=start.year + 1).isoformat(), "allocationtypecode": 0,
            "decreaseremainingon": 0, "totalterms": 100, "lam_entitlementtype": S2_ENT_TYPE["Upgrade"],
            "description": f"Upgrade entitlement: {kit} for tool {eq} (install support and kit warranty, rule ENT-CHECKPOINT at booking).",
            "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})", "lam_asset@odata.bind": f"/msdyn_customerassets({aid})"})["entitlementid"]
        e = [{"entitlementid": eid, "statecode": 0}]
    if e[0].get("statecode") not in (1, 4):
        try:
            dv("PATCH", f"entitlements({e[0]['entitlementid']})", {"statecode": 1, "statuscode": 1})
        except RuntimeError as ex:
            logging.warning("s2: entitlement activate %s", ex)
    _opp_task(it.opp["opportunityid"], f"(s2) Install {kit} on tool {eq} per KB-2001",
              f"Field service: install {kit} on {eq} following knowledge article KB-2001 (kit install procedure). "
              "Update the as-maintained configuration and installed upgrades at install.\nOwner: Field Service Engineer")
    it.note("OK", f"Upgrade linked to installed tool {eq}: child record {name}, entitlement {ent} (rule ENT-CHECKPOINT), FS install task per KB-2001.")
    return f"IB link {name}, entitlement {ent}"


def _s2_after(self):
    out = _s2_prev_after(self)
    try:
        if (self.opp or {}).get("lam_oppid") in ("23461", "23465"):
            out = f"{out}; {_s2_upgrade_ib(self)}"
    except Exception:
        logging.exception("s2: upgrade IB link failed")
    return out


Intake.after_booking = _s2_after


def s2_runintake(req):
    po = req.get("po")
    if po not in S2_POS:
        raise RuntimeError(f"PO {po} is not an s2 PO")
    b = _s2_booking(po)
    if not b:
        raise RuntimeError(f"PO {po} not found")
    if b.get("lam_bookingstatus") in BOOKED:
        return f"PO {po} is already booked ({b['lam_name']})."
    dv("PATCH", f"lam_bookings({b['lam_bookingid']})", {"lam_bookingstatus": BOOKING["Validating"]})
    new_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", b["lam_bookingid"])}, state=f"PO {po} queued to the PO Intake Agent.")
    return f"PO {po} queued to the PO Intake Agent."


# ------------------------------------------------------------------ evaluation rules (EVAL-AUTOCAT, ship before book, buy-out via PO intake)
def _s2_eval_rules(o):
    if o.get("lam_oppid") not in S2_EVAL_OPPS:
        return
    oid = o["opportunityid"]
    released = _q(f"lam_bookings?$select=lam_bookingid&$top=1&$filter=_lam_opportunity_value eq {oid} and lam_bookingstatus eq {BOOKING['Released']}"
                  " and lam_ponumber ne '4500099130' and lam_ponumber ne '4500099135'")
    rule = _s2_rule("EVAL-AUTOCAT") or {}
    on = rule.get("lam_active") and (rule.get("lam_setting") or "").lower().startswith("on")
    if o.get("lam_slottingapproval") == S2_GATE["Rejected"] and on:
        _s2_patch_if("opportunities", oid, o, {
            "msdyn_forecastcategory": S2_FC["Lost"],
            "lam_forecastrisk": "Slotting approval declined by the Product Group: evaluation will not ship (rule EVAL-AUTOCAT)",
            "lam_gatestatus": "Slotting approval Rejected -> forecast category Lost automatically (rule EVAL-AUTOCAT)."})
        return
    if o.get("lam_oppid") != "23466" or released:
        return
    booked = _q(f"lam_bookings?$select=lam_bookingid&$top=1&$filter=_lam_opportunity_value eq {oid} and lam_bookingstatus eq {BOOKING['Booked']}")
    parts = []
    if o.get("lam_slottingapproval") != S2_GATE["Approved"]:
        parts.append(f"slotting approval {fv(o, 'lam_slottingapproval') or 'Pending'} (forecast stays Upside)")
    if o.get("lam_shippingapproval") == S2_GATE["Approved"] and not booked:
        parts.append("shipping approved before booking - release waits for the zero-value PO to be booked and validated")
    elif o.get("lam_shippingapproval") != S2_GATE["Approved"]:
        parts.append("shipping approval pending")
    if not booked and o.get("lam_shippingapproval") != S2_GATE["Approved"]:
        parts.append("zero-value PO not booked")
    if parts:
        _s2_patch_if("opportunities", oid, o, {"lam_gatestatus": ("Release gates (REL-EVAL): " + "; ".join(parts) + ".")[:400]})
    else:
        _s2_patch_if("opportunities", oid, o, {"lam_gatestatus": "Release gates (REL-EVAL) met: zero-value PO booked, slotting and shipping "
                                                                 "approved - SAP evaluation order released."})


_s2_prev_eval_changed = eval_changed


def eval_changed(opp_id):
    o = dv("GET", f"opportunities({opp_id})?$select={S2_OPP_COLS}")
    if o.get("lam_transactiontype") != TXN["Evaluation"]:
        return
    try:
        _s2_eval_rules(o)
    except Exception:
        logging.exception("s2: eval rules failed")
    if (o.get("lam_evaloutcome") == EVAL_OUT["Buy-out"] and o.get("lam_buyoutpo")
            and (o.get("lam_oppid") == "23469" or _s2_booking(o["lam_buyoutpo"]))):
        # The dedicated buy-out always waits for PO intake, including while a reset rebuilds its inbox.
        return
    return _s2_prev_eval_changed(opp_id)


def s2_setgate(req, col):
    oppid = req.get("oppid") or "23466"
    o = _s2_opp(oppid)
    val = S2_GATE[req.get("value") or "Approved"]
    dv("PATCH", f"opportunities({o['opportunityid']})", {col: val})
    eval_changed(o["opportunityid"])
    o = _s2_opp(oppid)
    return (f"{oppid}: {'slotting' if col == 'lam_slottingapproval' else 'shipping'} approval {req.get('value')}. "
            f"Forecast {fv(o, 'msdyn_forecastcategory')}. {o.get('lam_gatestatus') or ''}")[:400]


def s2_resetbranch(req):
    o = _s2_opp("23466")
    oid = o["opportunityid"]
    for so in _q(f"salesorders?$select=salesorderid,statecode&$filter=_opportunityid_value eq {oid}"):
        if so.get("statecode") not in (0, None):
            dv("PATCH", f"salesorders({so['salesorderid']})", {"statecode": 0, "statuscode": 1})
        dv("DELETE", f"salesorders({so['salesorderid']})")
    for s in _q(f"lam_slotrequests?$select=lam_slotrequestid&$filter=_lam_opportunity_value eq {oid}"):
        for lg in _q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_slotrequest_value eq {s['lam_slotrequestid']}"):
            dv("DELETE", f"lam_integrationlogs({lg['lam_integrationlogid']})")
        dv("DELETE", f"lam_slotrequests({s['lam_slotrequestid']})")
    b = _s2_booking("4500099132")
    if b:
        bid = b["lam_bookingid"]
        for es, pk, f in (("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"), ("tasks", "activityid", "_regardingobjectid_value"),
                          ("lam_agentactions", "lam_agentactionid", "_lam_booking_value")):
            for r in _q(f"{es}?$select={pk}&$filter={f} eq {bid}"):
                dv("DELETE", f"{es}({r[pk]})")
        dv("PATCH", f"lam_bookings({bid})", {"lam_name": "PO 4500099132", "lam_bookingstatus": BOOKING["Received"], "lam_bookingunit": None,
                                             "lam_bookedvalue": None, "lam_bookeddate": None, "lam_sapsoid": None, "lam_agentfindings": None,
                                             "lam_holdreason": None, "lam_touchless": False, "lam_approver": None,
                                             f"{_s1b_nav('lam_booking', 'lam_opportunity', 'opportunity')}@odata.bind": None,
                                             f"{_s1b_nav('lam_booking', 'lam_salesorder', 'salesorder')}@odata.bind": None})
    for lg in _q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_opportunity_value eq {oid} and lam_operation ne 'ForecastUpdate' "
                 "and lam_operation ne 'ForecastPublish'"):
        dv("DELETE", f"lam_integrationlogs({lg['lam_integrationlogid']})")
    for t in _q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {oid}"):
        dv("DELETE", f"tasks({t['activityid']})")
    dv("PATCH", f"opportunities({oid})", {"lam_slottingapproval": S2_GATE["Pending"], "lam_shippingapproval": S2_GATE["Pending"],
                                          "msdyn_forecastcategory": S2_FC["Upside"], "lam_forecastrisk": None, "lam_gatestatus": None,
                                          "lam_bookedvalue": 0, "lam_orderreference": None, "closeprobability": 40,
                                          "lam_acceptanceresult": None, "lam_evaloutcome": None, "lam_returnref": None})
    return "23466 reset: slotting and shipping Pending, forecast Upside, PO 4500099132 back in the inbox, orders and slots removed."


def s2_evalreturn(req):
    """Failed evaluation: acceptance Failed + outcome Return -> SAP return order / RMA (base EvalReturn) and forecast Lost."""
    oppid = req.get("oppid") or "23466"
    o = _s2_opp(oppid)
    dv("PATCH", f"opportunities({o['opportunityid']})", {
        "lam_acceptanceresult": S2_ACCEPT_FAILED, "lam_evaloutcome": EVAL_OUT["Return"], "msdyn_forecastcategory": S2_FC["Lost"],
        "lam_forecastrisk": "Evaluation tool failed acceptance: return requested through the Lam returns process (RMA); evaluation closed as lost",
        "lam_gatestatus": "Acceptance Failed -> outcome Return: SAP return order and RMA requested; evaluation closed (forecast Lost)."})
    eval_changed(o["opportunityid"])
    return f"{oppid}: acceptance Failed, outcome Return - SAP return order / RMA requested; forecast Lost."


# ------------------------------------------------------------------ evaluation 23464: extension and overdue against the demo clock
def s2_extension(req):
    o = _s2_opp("23464")
    end = req.get("end") or "2027-07-31"
    note = (f"Extension approved to {end} (was {o.get('lam_acceptancewindowend')}): customer needs a second qualification lot. "
            "Evaluation terms unchanged; Lam keeps ownership.")
    dv("PATCH", f"opportunities({o['opportunityid']})", {"lam_extensionend": end, "lam_extensionnote": note[:400], "lam_evaloverdue": False})
    _s1b_note("opportunity", "opportunities", o["opportunityid"], f"(s2) Evaluation extended to {end}", note)
    return f"23464 evaluation extended to {end}."


def s2_overduecheck(req):
    o = _s2_opp("23464")
    clock = (_s2_rule("DEMO-CLOCK") or {}).get("lam_setting") or dt.date.today().isoformat()
    end = str(o.get("lam_extensionend") or o.get("lam_acceptancewindowend") or "")[:10]
    if o.get("lam_acceptanceresult") == ACCEPT_PASSED or not end or clock <= end:
        _s2_patch_if("opportunities", o["opportunityid"], o, {"lam_evaloverdue": False})
        return f"23464 not overdue (clock {clock}, window end {end or 'n/a'})."
    days = (dt.date.fromisoformat(clock) - dt.date.fromisoformat(end)).days
    risk = f"Evaluation overdue {days} days (window ended {end}, clock {clock}); no acceptance result - decide extend, buy-out or return"
    _s2_patch_if("opportunities", o["opportunityid"], o, {"lam_evaloverdue": True, "lam_forecastrisk": risk[:400],
                                                          "lam_gatestatus": f"OVERDUE: {risk}"[:400]})
    _opp_task(o["opportunityid"], "(s2) Eval 23464 overdue: decide extend, buy-out or return",
              f"{risk}.\nIf acceptance fails, set Acceptance = Failed and Outcome = Return to start the SAP return.\nOwner: Sales Rep",
              o.get("_ownerid_value"))
    return f"23464 flagged overdue: {risk}."


# ------------------------------------------------------------------ software 23463: discount tier approval, legal review
def _s2_tier(o):
    tier = o.get("lam_discounttier") or ""
    m = re.search(r"Tier\s*(\d)", tier)
    return _s2_rule(f"SW-TIER-{m.group(1) if m else '1'}") or {}


def s2_tierapproval(req):
    o = _s2_opp("23463")
    r = _s2_tier(o)
    if (r.get("lam_setting") or "") == "Auto":
        return f"{o.get('lam_discounttier')}: auto-approved by {r.get('lam_name')}."
    if _q(f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter=_lam_opportunity_value eq {o['opportunityid']} "
          f"and lam_operation eq 'S2TierApproval' and lam_logstatus ne {LOG['Completed']}"):
        return "Discount tier approval already pending."
    role = r.get("lam_approverrole") or "Software Product Manager"
    _s1b_log("Power Automate Approvals", "S2TierApproval", {"lam_opportunity": ("opportunities", o["opportunityid"])},
             request={"rule": r.get("lam_name"), "tier": o.get("lam_discounttier"), "approver": role, "value": o.get("estimatedvalue")},
             state=f"Discount tier approval: {o.get('lam_discounttier')} -> {role} (rule {r.get('lam_name')}).", status="Acknowledged")
    _opp_task(o["opportunityid"], f"(s2) Approve software discount tier for 23463 ({o.get('lam_discounttier')})",
              f"Rule {r.get('lam_name')}: {r.get('lam_requirement')}.\nOwner: {role}", o.get("_ownerid_value"))
    _s2_patch_if("opportunities", o["opportunityid"], o, {"lam_gatestatus": f"Discount tier approval pending with {role} ({r.get('lam_name')})."})
    return f"{o.get('lam_discounttier')}: approval routed to {role} (rule {r.get('lam_name')})."


def s2_tierdecide(req):
    o = _s2_opp("23463")
    ok = (req.get("outcome") or "Approve") == "Approve"
    who = req.get("responder") or "Software Product Manager (synthetic)"
    for lg in _q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_opportunity_value eq {o['opportunityid']} "
                 f"and lam_operation eq 'S2TierApproval' and lam_logstatus ne {LOG['Completed']}"):
        dv("PATCH", f"lam_integrationlogs({lg['lam_integrationlogid']})", {
            "lam_logstatus": LOG["Completed"], "lam_httpstatus": 200,
            "lam_businessstate": f"{o.get('lam_discounttier')} {'approved' if ok else 'rejected'} by {who}."[:400]})
    _s2_close_tasks(o["opportunityid"], "(s2) Approve software discount tier", f"{'Approved' if ok else 'Rejected'} by {who}.")
    dv("PATCH", f"opportunities({o['opportunityid']})", {"lam_gatestatus": f"Discount tier {o.get('lam_discounttier')} "
                                                                            f"{'approved' if ok else 'rejected'} by {who}."[:400]})
    return f"Discount tier {'approved' if ok else 'rejected'} by {who}."


def s2_legaldecision(req):
    lr = _q("lam_legalreviews?$select=lam_legalreviewid,lam_name&$filter=lam_name eq 'LR-23463-01'&$top=1")
    if not lr:
        raise RuntimeError("LR-23463-01 not found")
    dec = req.get("decision") or "Approved"
    dv("PATCH", f"lam_legalreviews({lr[0]['lam_legalreviewid']})", {
        "lam_decision": S2_LEGAL[dec], "lam_approvedversion": "400129_v1", "lam_decidedon": dt.date.today().isoformat(),
        "lam_reapproval": ("Terms approved as redlined on 400129_v1. No commercial change, so the Software Product Manager approval stands."
                           if dec == "Approved" else f"Legal decision: {dec}.")})
    tail = ""
    b = _s2_booking(S2_SW_PO)
    if dec in ("Approved", "Approved with changes") and b and b.get("lam_bookingstatus") == BOOKING["Held"]:
        for t in _q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {b['lam_bookingid']} and statecode eq 0"):
            dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"Legal review LR-23463-01 {dec}."})
            dv("PATCH", f"tasks({t['activityid']})", {"statecode": 1, "statuscode": 5})
        dv("PATCH", f"lam_bookings({b['lam_bookingid']})", {"lam_bookingstatus": BOOKING["Validating"],
                                                           "lam_holdreason": f"Legal review LR-23463-01 {dec}; re-running PO intake."})
        new_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", b["lam_bookingid"])}, state=f"Re-queued: LR-23463-01 {dec}.")
        tail = f" PO {S2_SW_PO} re-queued to the PO Intake Agent."
    return f"Legal review LR-23463-01 {dec} (version 400129_v1).{tail}"


_s2_prev_so_mock = MOCKS["sap.createsalesorder"]
_s2_prev_lk_mock = MOCKS["sap.licensekeys"]
_s2_prev_lk_apply = APPLY["sap.licensekeys"]


def _s2_so_mock(req, fx):
    st, body = _s2_prev_so_mock(req, fx)
    if req.get("poNumber") == S2_SW_PO:
        body = dict(body, SalesOrder=S2_SW_ORDER)
    return st, body


def _s2_lk_mock(req, fx):
    st, body = _s2_prev_lk_mock(req, fx)
    if req.get("salesOrder") == S2_SW_ORDER and body.get("licenseKeys"):
        body = dict(body, licenseKeys=[S2_SW_KEY] + body["licenseKeys"][1:])
    return st, body


def _s2_lk_apply(log, req, res):
    out = _s2_prev_lk_apply(log, req, res)
    if req.get("salesOrder") != S2_SW_ORDER:
        return out
    try:
        keys = ", ".join(res["licenseKeys"])
        q = _s2_quote("400129_v1")
        if q:
            dv("PATCH", f"quotes({q['quoteid']})", {"lam_licensekeys": keys[:400], "lam_orderreference": S2_SW_ORDER})
        o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select=lam_oppid,_customerid_value,_lam_renewalopportunity_value,lam_renewaluplift")
        if not _q("entitlements?$select=entitlementid&$filter=name eq 'ENT-23463-SW'&$top=1"):
            eid = dv("POST", "entitlements?$select=entitlementid", {
                "name": "ENT-23463-SW", "startdate": res["entitlementStart"], "enddate": res["entitlementEnd"], "allocationtypecode": 0,
                "decreaseremainingon": 0, "totalterms": 100, "lam_entitlementtype": S2_ENT_TYPE["Software"],
                "description": f"Software subscription: license keys {keys} (SAP order {S2_SW_ORDER}).",
                "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})"})["entitlementid"]
            try:
                dv("PATCH", f"entitlements({eid})", {"statecode": 1, "statuscode": 1})
            except RuntimeError as ex:
                logging.warning("s2: entitlement activate %s", ex)
        rid = o.get("_lam_renewalopportunity_value")
        if rid and q and not _q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {rid}&$top=1"):
            r = dv("GET", f"opportunities({rid})?$select=lam_oppid,estimatedvalue")
            up = 1 + (o.get("lam_renewaluplift") or 0) / 100
            lines = [(sku, qty, round((lst or price) * up, 2), round(price * up, 2), disc, None, cov) for sku, qty, lst, price, disc, _, cov in _s1b_lines_of(q["quoteid"])]
            ver = f"R{r['lam_oppid']}_v1"
            qb = {"name": f"Quote {ver} (renewal of 400129_v1)", "lam_quoteversionid": ver, "quotenumber": ver, "lam_isprimary": True,
                  "lam_versiontype": VERSION["Customer"], "lam_licensekeys": keys[:400],
                  "description": f"(s2) Renewal quote for {r['lam_oppid']}: renews {keys} at {(up - 1) * 100:g}% uplift.",
                  "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})", "opportunityid@odata.bind": f"/opportunities({rid})"}
            if q.get("_pricelevelid_value"):
                qb["pricelevelid@odata.bind"] = f"/pricelevels({q['_pricelevelid_value']})"
            nq = dv("POST", "quotes?$select=quoteid", qb)["quoteid"]
            for i, (sku, qty, lst, price, disc, _, cov) in enumerate(lines, 1):
                pr = _q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{_s(sku)}'&$top=1")
                if pr:
                    dv("POST", "quotedetails", {"lineitemnumber": i, "quantity": qty, "ispriceoverridden": True, "priceperunit": price,
                                                "lam_listprice": lst, "lam_finalprice": price, "quoteid@odata.bind": f"/quotes({nq})",
                                                "productid@odata.bind": f"/products({pr[0]['productid']})",
                                                "uomid@odata.bind": f"/uoms({pr[0]['_defaultuomid_value']})"})
            out = f"{out} Renewal quote {ver} created."
        out = f"{out} Keys and order {S2_SW_ORDER} on quote 400129_v1; entitlement ENT-23463-SW."
    except Exception:
        logging.exception("s2: license follow-up failed")
    return out[:400]


# ------------------------------------------------------------------ net tool requirement (reused Reliant tools)
def s2_recomputetoolreq(req):
    p = _s1b_opp("90001", "opportunityid,lam_oppid")
    rows = _q(f"lam_toolrequirements?$select=lam_toolrequirementid,lam_name,lam_application,lam_node,lam_fab,lam_quarter,lam_required,lam_source"
              f"&$filter=_lam_opportunity_value eq {p['opportunityid']}&$orderby=lam_quarter asc")
    rel = _q(f"opportunities?$select=lam_oppid,name,estimatedclosedate,lam_application,lam_node,lam_newfab,lam_originalapplication,lam_originalnode,"
             "lam_originalfab,statecode&$filter=lam_transactiontype eq 520000002 and statecode ne 2")
    counts, used = {}, {}
    for r in rel:
        match = [x for x in rows if (x.get("lam_application"), x.get("lam_node"), x.get("lam_fab")) ==
                 (r.get("lam_application"), r.get("lam_node"), r.get("lam_newfab"))]
        if not match:
            continue
        cd = str(r.get("estimatedclosedate") or "")[:10]
        qtr = f"{cd[:4]}-Q{(int(cd[5:7]) - 1) // 3 + 1}" if cd else None
        tgt = next((x for x in match if x.get("lam_quarter") == qtr), match[0])
        counts[tgt["lam_toolrequirementid"]] = counts.get(tgt["lam_toolrequirementid"], 0) + 1
        used.setdefault(tgt["lam_toolrequirementid"], []).append(
            f"FID {r['lam_oppid']} (Reliant, from {r.get('lam_originalapplication')} {r.get('lam_originalnode')} {r.get('lam_originalfab')})")
    out = []
    for x in rows:
        n = counts.get(x["lam_toolrequirementid"], 0)
        net = max((x.get("lam_required") or 0) - n, 0)
        src = (x.get("lam_source") or "").split(" | Reused:")[0]
        dv("PATCH", f"lam_toolrequirements({x['lam_toolrequirementid']})", {
            "lam_reused": n, "lam_net": net, "lam_source": (src + (" | Reused: " + "; ".join(used[x["lam_toolrequirementid"]]) if n else ""))[:2000]})
        out.append(f"{x['lam_quarter']} {x['lam_application']} {x['lam_node']} {x['lam_fab']}: {x.get('lam_required')} required - {n} reused = {net} new")
    return "Net tool requirement: " + "; ".join(out)


# ------------------------------------------------------------------ revisions of approved refurb quote 400134 (deal 70004) with guardrails
def _s2_guardrails():
    return {r["lam_watchedinput"]: float(r.get("lam_threshold") or 0) for r in
            _q(f"lam_variantrules?$select=lam_watchedinput,lam_threshold&$filter=lam_ruletype eq {S2_RT['Guardrail']} and lam_active eq true")
            if r.get("lam_watchedinput")}


_s2_prev_worse = worse_inputs


def worse_inputs(prev, cur):
    out = _s2_prev_worse(prev, cur)
    gr = getattr(_S2_TL, "gr", None)
    if not gr:
        return out
    keep = []
    for d in out:
        p, v, t = prev.get(d), cur.get(d), gr.get(d)
        ok = False
        if t is not None and isinstance(p, (int, float)) and isinstance(v, (int, float)):
            if d == "Deal Value":
                ok = p > 0 and (p - v) / p * 100 <= t + 1e-9
            elif d == "Margin":
                ok = (p - v) <= t + 1e-9
            elif d in ("Payment Terms", "Discount"):
                ok = (v - p) <= t + 1e-9
        if not ok:
            keep.append(d)
    return keep


_s2_prev_route = INTERNAL["approvals.submitdeal"]


def _s2_is_gr(log):
    if log.get("_lam_quote_value"):
        q = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_quoteversionid")
        return (q.get("lam_quoteversionid") or "").startswith("400134_v")
    return bool(log.get("_lam_opportunity_value")) and _s2_oppid_of(log["_lam_opportunity_value"]) == "70004"


def _s2_route_deal(log_id, log):
    try:
        mine = _s2_is_gr(log)
    except Exception:
        mine = False
    if not mine:
        return _s2_prev_route(log_id, log)
    gr = _s2_guardrails()
    _S2_TL.gr = gr
    try:
        _s2_prev_route(log_id, log)
    finally:
        _S2_TL.gr = None
    lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_businessstate,lam_request")
    tol = ", ".join(f"{k} {v:g}{'%' if k == 'Deal Value' else (' pt' if k in ('Margin', 'Discount') else ' days')}" for k, v in sorted(gr.items()))
    try:
        rq = json.loads(lg.get("lam_request") or "{}")
        rq["configurableGuardrails"] = {k: v for k, v in gr.items()}
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_request": json.dumps(rq, indent=2),
                                                       "lam_businessstate": f"{lg.get('lam_businessstate') or ''} Guardrail tolerances: {tol}."[:400]})
    except ValueError:
        pass


INTERNAL["approvals.submitdeal"] = _s2_route_deal


def _s2_revise(ver_from, ver_to, price, terms_code, why):
    if _s2_quote(ver_to):
        return f"{ver_to} already exists."
    src = _s2_quote(ver_from)
    if not src:
        raise RuntimeError(f"{ver_from} not found")
    lines = [(sku, qty, lst, price, disc, credit, cov) for sku, qty, lst, _, disc, credit, cov in _s1b_lines_of(src["quoteid"])]
    old = src.get("totalamount") or 0
    change = (f"{ver_to} vs {ver_from}: {why}. Price {old:,.0f} -> {price:,.0f}"
              + (f"; payment terms -> {terms_code[1]}" if terms_code else "") + ".")
    qid = _s1b_new_quote(src["quoteid"], ver_to, lines, change, versiontype="Customer")
    dv("PATCH", f"quotes({qid})", {"paymenttermscode": terms_code[0] if terms_code else src.get("paymenttermscode"),
                                   "lam_configuration": src.get("lam_configuration")})
    new_log("Power Automate Approvals", "SubmitDeal", {"lam_quote": ("quotes", qid)},
            state=f"Revision {ver_to} of approved refurb quote: checking it against deal 70004's approvals and guardrails.")
    return f"{ver_to} created ({price:,.0f}{', ' + terms_code[1] if terms_code else ''}) and submitted against deal 70004."


def s2_revinside(req):
    return _s2_revise("400134_v1", "400134_v2", 5950000, (3, "Net 45"), "customer asks for Net 45 and a 50,000 reduction")


def s2_revround2(req):
    base = "400134_v2" if _s2_quote("400134_v2") else "400134_v1"
    return _s2_revise(base, "400134_v3", 5700000, None, "second price round: customer counter at 5.7M")


def s2_costcheck(req):
    d = _s1b_opp("70004", "opportunityid,lam_oppid")
    new_log("SAP S/4HANA", "GetCost", {"lam_opportunity": ("opportunities", d["opportunityid"])},
            state="Deal 70004: re-reading the SAP S/4 standard cost after the revision.")
    return "SAP S/4 cost check requested for deal 70004 (a cost change re-opens the approved deal)."


def s2_approvepending(req):
    d = _s1b_opp("70004", "opportunityid,lam_oppid")
    open_ = _q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request,createdon&$filter=_lam_opportunity_value eq {d['opportunityid']} "
               f"and lam_operation eq 'RequestApproval' and lam_logstatus ne {LOG['Completed']} and lam_logstatus ne {LOG['Failed']}"
               "&$orderby=createdon asc&$top=1")
    if not open_:
        return "No approval pending on deal 70004."
    role = json.loads(open_[0].get("lam_request") or "{}").get("role", "approver")
    who = req.get("responder") or f"{role} (synthetic)"
    _s1b_log("Power Automate Approvals", "Decide", {"lam_opportunity": ("opportunities", d["opportunityid"])},
             request={"requestLogId": open_[0]["lam_integrationlogid"], "outcome": "Approve", "responder": who,
                      "comments": "Approved in the s2 revision scene."}, state=f"{role} approves in D365.")
    return f"{role} approval submitted for deal 70004."


# ------------------------------------------------------------------ UC2.5-07: configuration change on a revision carried to the slot request
S2_CFG_CHANGE = "process kit changed to conductor etch 130 nm chemistry (customer request, no price change)"


def s2_revconfig(req):
    vers = [v for v in ("400134_v3", "400134_v2", "400134_v1") if _s2_quote(v)]
    if not vers:
        raise RuntimeError("400134 not found")
    for q in _q("quotes?$select=lam_quoteversionid,lam_configuration&$filter=startswith(lam_quoteversionid,'400134_v')"):
        if S2_CFG_CHANGE in (q.get("lam_configuration") or ""):
            return f"Configuration change already on {q['lam_quoteversionid']}."
    src = _s2_quote(vers[0])
    ver = f"400134_v{int(vers[0].split('_v')[1]) + 1}"
    cfg = f"{src.get('lam_configuration') or 'Kiyo GX refurbished'}; {S2_CFG_CHANGE}"
    change = (f"{ver} vs {vers[0]}: configuration change - {S2_CFG_CHANGE}. Price {src.get('totalamount') or 0:,.0f} and payment terms unchanged.")
    qid = _s1b_new_quote(src["quoteid"], ver, _s1b_lines_of(src["quoteid"]), change, config=cfg, versiontype="Customer")
    dv("PATCH", f"quotes({qid})", {"paymenttermscode": src.get("paymenttermscode")})
    new_log("Power Automate Approvals", "SubmitDeal", {"lam_quote": ("quotes", qid)},
            state=f"Configuration change {ver}: checking it against deal 70004's approvals and guardrails.")
    o = _s2_opp("23468")
    sl = _q(f"lam_slotrequests?$select=lam_slotrequestid,lam_name&$filter=_lam_opportunity_value eq {o['opportunityid']}&$top=1")
    if not sl:
        return f"{ver} created ({cfg}). No slot yet for 23468: the next slot request reads {ver} as the primary version."
    s = sl[0]
    t0 = dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    dv("PATCH", f"lam_slotrequests({s['lam_slotrequestid']})", {"lam_quote@odata.bind": f"/quotes({qid})", "lam_slotstatus": SLOT["Submitted"]})
    time.sleep(6)
    if not _q(f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter=_lam_slotrequest_value eq {s['lam_slotrequestid']} "
              f"and lam_operation eq 'SlotRequest' and createdon ge {t0}"):
        submit_slot(s["lam_slotrequestid"])
    return f"{ver} created with the configuration change; slot {s['lam_name']} now points at {ver} and was re-submitted to Kinaxis."


def _s2_slot_existing_order(sid):
    sr = dv("GET", f"lam_slotrequests({sid})?$select=_lam_opportunity_value,_lam_quote_value")
    oid = sr.get("_lam_opportunity_value")
    if not oid or _s2_oppid_of(oid) not in S2_SLOT_OPPS:
        return None, sr
    so = _q(f"salesorders?$select=salesorderid,lam_sapsoid,lam_quoteversion&$filter=_opportunityid_value eq {oid} "
            "and lam_customerpo eq null and lam_sapsoid ne null&$top=1")
    return (so[0] if so else None), sr


_s2_prev_kx_apply = APPLY["kinaxis.slotrequest"]


def _s2_kx_apply(log, req, res):
    so, sr = _s2_slot_existing_order(log["_lam_slotrequest_value"])
    if not so or so.get("lam_quoteversion") == req.get("quoteVersion"):
        return _s2_prev_kx_apply(log, req, res)
    sid = log["_lam_slotrequest_value"]
    dv("PATCH", f"lam_slotrequests({sid})", {"lam_slotstatus": SLOT["Committed"], "lam_committedshipdate": res["committedShipDate"],
                                             "lam_kinaxisref": res["kinaxisRef"], "lam_buildlocation": res["buildLocation"]})
    dv("PATCH", f"opportunities({sr['_lam_opportunity_value']})", {"lam_committedshipdate": res["committedShipDate"]})
    reg = {"lam_slotrequest": ("lam_slotrequests", sid), "lam_opportunity": ("opportunities", sr["_lam_opportunity_value"])}
    if sr.get("_lam_quote_value"):
        reg["lam_quote"] = ("quotes", sr["_lam_quote_value"])
    new_log("SAP S/4HANA", "ChangeSalesOrder", reg,
            state=f"Configuration change on {req.get('quoteVersion')}: SAP order {so['lam_sapsoid']} to be changed (not re-created).")
    return (f"Slot re-committed for {req.get('quoteVersion')}: ship {res['committedShipDate']} ({res['kinaxisRef']}). "
            f"Existing SAP order {so['lam_sapsoid']} gets a change request.")


def _s2_build_chg(log):
    so, sr = _s2_slot_existing_order(log["_lam_slotrequest_value"])
    q = dv("GET", f"quotes({sr['_lam_quote_value']})?$select=lam_quoteversionid,lam_configuration,lam_changesfromprevious")
    sl = dv("GET", f"lam_slotrequests({log['_lam_slotrequest_value']})?$select=lam_name,lam_committedshipdate")
    lines = dv("GET", f"quotedetails?$select=quantity&$filter=_quoteid_value eq {sr['_lam_quote_value']}"
                      "&$expand=productid($select=productnumber)")["value"]
    return {"salesOrder": (so or {}).get("lam_sapsoid"), "previousQuoteVersion": (so or {}).get("lam_quoteversion"),
            "quoteVersion": q.get("lam_quoteversionid"), "configuration": q.get("lam_configuration"), "slotRequestId": sl.get("lam_name"),
            "committedShipDate": sl.get("lam_committedshipdate"), "change": q.get("lam_changesfromprevious"),
            "items": [{"material": (l.get("productid") or {}).get("productnumber"), "qty": l.get("quantity")} for l in lines]}


def _s2_mock_chg(req, fx):
    return 200, {"SalesOrder": req["salesOrder"], "status": "CHANGED", "changeDocument": f"CD-{stable_num(req['salesOrder'], req['quoteVersion'], digits=6):06d}",
                 "ReferenceQuote": req["quoteVersion"], "Configuration": req.get("configuration"), "RequestedDeliveryDate": req.get("committedShipDate"),
                 "message": f"Sales order {req['salesOrder']} configuration updated from {req.get('previousQuoteVersion')} to {req['quoteVersion']}."}


def _s2_apply_chg(log, req, res):
    so, sr = _s2_slot_existing_order(log["_lam_slotrequest_value"])
    qid = sr.get("_lam_quote_value")
    if so:
        dv("PATCH", f"salesorders({so['salesorderid']})", {
            "lam_quoteversion": req["quoteVersion"], "quoteid@odata.bind": f"/quotes({qid})", "name": f"Order {so['lam_sapsoid']} ({req['quoteVersion']})",
            "description": f"(s2) Changed by {res['changeDocument']}: configuration from {req.get('previousQuoteVersion')} to {req['quoteVersion']} "
                           f"({req.get('configuration')})."[:2000]})
    dv("PATCH", f"lam_slotrequests({log['_lam_slotrequest_value']})", {"lam_slotstatus": SLOT["Approved"], "lam_approveddate": dt.date.today().isoformat()})
    if qid:
        dv("PATCH", f"quotes({qid})", {"lam_orderreference": res["SalesOrder"]})
    return (f"SAP order {res['SalesOrder']} changed ({res['changeDocument']}): now {req['quoteVersion']} with the new configuration; "
            "slot approved again. No second order.")


S2_ACTIONS = {
    "revConfig": s2_revconfig,
    "vcCheck": s2_vccheck, "stewardFix": s2_stewardfix, "newUpgradeVersion": s2_newupgradeversion, "requestSlot": s2_requestslot,
    "setSlotting": lambda r: s2_setgate(r, "lam_slottingapproval"), "setShipping": lambda r: s2_setgate(r, "lam_shippingapproval"),
    "runIntake": s2_runintake, "resetBranch": s2_resetbranch, "evalReturn": s2_evalreturn, "extension": s2_extension, "overdueCheck": s2_overduecheck,
    "tierApproval": s2_tierapproval, "tierDecide": s2_tierdecide, "legalDecision": s2_legaldecision,
    "recomputeToolReq": s2_recomputetoolreq, "revInside": s2_revinside, "revRound2": s2_revround2, "costCheck": s2_costcheck,
    "approvePending": s2_approvepending}


def s2_action(log_id, log):
    req = _s1b_req(log)
    act = req.get("action")
    if act == "resetBuyout":
        demo_reset(log_id, {**log, "lam_request": json.dumps({"groups": ["s2eval"]})})
        return
    fn = S2_ACTIONS.get(act)
    if not fn:
        _done(log_id, f"Unknown s2 action '{act}'.", failed=True)
        return
    try:
        _done(log_id, str(fn(req))[:400], response=req)
    except Exception as e:
        logging.exception("s2 action %s failed", act)
        _done(log_id, f"{act} failed: {e}"[:400], failed=True)


MOCKS.update({"sap.createsalesorder": _s2_so_mock, "sap.licensekeys": _s2_lk_mock, "sap.changesalesorder": _s2_mock_chg})
APPLY.update({"sap.createsalesorder": _s2_so_apply, "sap.licensekeys": _s2_lk_apply, "sap.changesalesorder": _s2_apply_chg,
              "kinaxis.slotrequest": _s2_kx_apply})
BUILDERS["sap.changesalesorder"] = _s2_build_chg
INTERNAL["democontrol.s2action"] = s2_action
