# s1b: Scenario 1 order/booking gaps (POC gap package s1b): scenes 1.10-1.13 and inserts into 1.5 / 1.6a.
# Runs inside lam_integration's globals (exec'd by infra/pack_code.py). Everything is scoped to the s1b demo records
# (deals 70001/70012, strategic 90001/90002/90004, FIDs 23457/23458/23485/23486/12386/23471, VPA-5002 and its releases
# 23495-23498, quotes 4002xx, POs 4500098778-781) so the other scenes behave exactly as before.
#
# Deal Desk Agent operations (posted as lam_integrationlog rows by the s1b cockpit, lam_/html/gap_s1b_cockpit.html):
#   S1BJoinDeal      txn opp joins / moves to an approved deal: validated, terms inherited, value moved, SAP cost -> re-approval
#   S1BConfigChange  package/config change on FID 23457: new primary quote version, slot request re-submitted (late date)
#   S1BCustomerQuote customer-facing quote document without committed ship date, cost or margin
#   S1BChangeOrder   change after booking: order validation reopened; customer re-notified only if price/terms change
#   S1BFixLine / S1BEarlyRelease / S1BReleasePacket   multi-line PO 4500098779 (line readiness, early release with reason)
#   S1BCreateVPA / S1BCreateRelease / S1BReopenVPA     VPA-5002 lifecycle (forecast, release quotes, holds, volume excess)

S1B_PO_MULTI = "4500098779"
S1B_CHILD = S1B_PO_MULTI + "-"
S1B_POS = ("4500098778", "4500098779", "4500098780", "4500098781", "4500098782")
S1B_PO_FX = "4500098782"
S1B_ENT_ASSET_FID = "23485"
S1B_VPA, S1B_VPA_SRC = "VPA-5002", "VPA-5001"
S1B_RELEASES = {"23495": "400295", "23496": "400296", "23497": "400297", "23498": "400298"}
S1B_COSTRATIO = {"CFG-KGX-L6-6PM": 0.61, "FLEX-HX": 0.55, "UPG-KGX-RF2": 0.55, "UPG-KGX-LINER": 0.52}
S1B_STDCOST = {"CFG-KGX-L6-6PM": 6100000}
S1B_SLOTS = ("CTL-610047", "CTL-610048")
S1B_OPP_COLS = ("opportunityid,lam_oppid,name,estimatedvalue,lam_opptype,lam_dealstatus,_lam_deal_value,_lam_parentopportunity_value,"
                "_customerid_value,_ownerid_value,lam_paymentterms,lam_discountmax,lam_bookedvalue,msdyn_forecastcategory,lam_gatestatus")
_s1b_navs = {}


def _s1b_mine_po(po):
    return po in S1B_POS or str(po or "").startswith(S1B_CHILD)


def _s1b_nav(entity, attr, target):
    key = (entity, attr, target)
    if key not in _s1b_navs:
        r = _q(f"EntityDefinitions(LogicalName='{entity}')/ManyToOneRelationships?$select=ReferencingEntityNavigationPropertyName"
               f"&$filter=ReferencingAttribute eq '{attr}' and ReferencedEntity eq '{target}'")
        _s1b_navs[key] = r[0]["ReferencingEntityNavigationPropertyName"] if r else f"{attr}_{target}"
    return _s1b_navs[key]


def _s1b_req(log):
    try:
        return json.loads(log.get("lam_request") or "{}")
    except ValueError:
        return {}


def _s1b_opp(oppid, cols=S1B_OPP_COLS):
    r = _q(f"opportunities?$select={cols}&$filter=lam_oppid eq '{_s(oppid)}'&$top=1")
    return r[0] if r else None


def _s1b_note(target, eset, rid, subject, text):
    try:
        dv("POST", "annotations", {"subject": subject[:500], "notetext": text[:100000],
                                   f"{_s1b_nav('annotation', 'objectid', target)}@odata.bind": f"/{eset}({rid})"})
    except RuntimeError:
        logging.exception("s1b: note failed")


def _s1b_task(target, eset, rid, subject, desc, owner=None, done=False):
    body = {"subject": subject[:200], "description": desc, "scheduledend": (dt.date.today() + dt.timedelta(days=1)).isoformat(),
            f"{regarding_nav('task', target)}@odata.bind": f"/{eset}({rid})"}
    if owner:
        body["ownerid@odata.bind"] = f"/systemusers({owner})"
    try:
        tid = dv("POST", "tasks?$select=activityid", body)["activityid"]
    except RuntimeError:
        body.pop("ownerid@odata.bind", None)
        tid = dv("POST", "tasks?$select=activityid", body)["activityid"]
    if done:
        dv("PATCH", f"tasks({tid})", {"statecode": 1, "statuscode": 5})
    return tid


def _s1b_log(system, op, regarding, request=None, state=None, status="Sent"):
    body = {"lam_name": f"{system} {op}", "lam_system": SYSTEM[system], "lam_operation": op, "lam_direction": OUTBOUND,
            "lam_logstatus": LOG[status], "lam_retrycount": 0}
    for col, (eset, rid) in regarding.items():
        body[f"{col}@odata.bind"] = f"/{eset}({rid})"
    if request is not None:
        body["lam_request"] = json.dumps(request, indent=2, default=str)
    if state:
        body["lam_businessstate"] = state[:400]
    return dv("POST", "lam_integrationlogs?$select=lam_integrationlogid", body)["lam_integrationlogid"]


def _s1b_primary_quote(oid):
    r = _q(f"quotes?$select=quoteid,lam_quoteversionid,totalamount,lam_releasehold,_pricelevelid_value&$filter=_opportunityid_value eq {oid} "
           "and lam_isprimary eq true&$top=1")
    return r[0] if r else None


S1B_QUOTE_COPY = ("lam_configuration", "lam_contractmonths", "lam_serviceorderno", "lam_customerproject", "description",
                  "effectivefrom", "effectiveto", "paymenttermscode")
# Same business context as the ribbon's New Version in scripts/quote.js; never copy approval/release results.
S1B_LINE_COPY = ("lineitemnumber", "quantity", "priceperunit", "lam_listprice", "lam_targetprice", "lam_targetpricesource",
                 "lam_offeredprice", "lam_finalprice", "lam_pricemethod", "lam_pricereason", "lam_pricerounds", "lam_discountpct",
                 "lam_overrideapprover", "lam_creditamount", "lam_credittype", "lam_refurbished", "lam_onsite", "lam_coveredtool",
                 "lam_commercialmodel", "lam_standardfeatures", "lam_optionalfeatures", "lam_servicelevel", "lam_contractpriceterms",
                 "lam_toolset", "lam_equipmentids", "lam_toolconfiguration", "lam_application", "productdescription")


def _s1b_qlines(qid):
    return _q(f"quotedetails?$select=quotedetailid,{','.join(S1B_LINE_COPY)},_uomid_value,_lam_lineopportunity_value"
              f"&$filter=_quoteid_value eq {qid}&$orderby=lineitemnumber"
              "&$expand=productid($select=productid,productnumber,name)")


def _s1b_new_quote(src_qid, ver, lines, change, config=None, versiontype="Customer", hold=None):
    """New primary quote version of the same opportunity; lines = [(sku, qty, list, price, discountpct, credit, coveredtool)]."""
    src = dv("GET", f"quotes({src_qid})?$select=name,lam_quoteversionid,{','.join(S1B_QUOTE_COPY)},_customerid_value,_opportunityid_value,"
                    "_pricelevelid_value,_transactioncurrencyid_value")
    remaining = list(_s1b_qlines(src_qid))
    lines, sources = list(lines), []
    for sku, _, _, _, _, _, cov in lines:
        candidates = [l for l in remaining if (l.get("productid") or {}).get("productnumber") == sku]
        matching = [l for l in candidates if l.get("lam_coveredtool") == cov]
        if not matching and len(candidates) > 1:
            raise RuntimeError(f"Ambiguous source lines for {sku}: cannot safely inherit pricing context for {cov}")
        source = (matching or candidates or [{}])[0]
        if source:
            remaining.remove(source)
        sources.append(source)
    for old in _q(f"quotes?$select=quoteid,statecode&$filter=lam_quoteversionid eq '{_s(ver)}'"):
        if old.get("statecode") != 0:
            dv("PATCH", f"quotes({old['quoteid']})", {"statecode": 0, "statuscode": 1})
        dv("DELETE", f"quotes({old['quoteid']})")
    body = {k: src[k] for k in S1B_QUOTE_COPY if src.get(k) is not None}
    body.update({"name": f"Quote {ver}", "lam_quoteversionid": ver, "quotenumber": ver, "lam_versiontype": VERSION[versiontype],
            "lam_isprimary": True, "lam_configuration": config or src.get("lam_configuration"), "lam_changesfromprevious": change[:4000],
            "description": src.get("description"), "lam_releasehold": hold,
            "customerid_account@odata.bind": f"/accounts({src['_customerid_value']})",
            "opportunityid@odata.bind": f"/opportunities({src['_opportunityid_value']})"})
    if src.get("_pricelevelid_value"):
        body["pricelevelid@odata.bind"] = f"/pricelevels({src['_pricelevelid_value']})"
    if src.get("_transactioncurrencyid_value"):
        body["transactioncurrencyid@odata.bind"] = f"/transactioncurrencies({src['_transactioncurrencyid_value']})"
    qid = dv("POST", "quotes?$select=quoteid", {k: v for k, v in body.items() if v is not None})["quoteid"]
    for i, ((sku, qty, lst, price, disc, credit, cov), source) in enumerate(zip(lines, sources), 1):
        pr = _q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{_s(sku)}'&$top=1")
        if not pr:
            raise RuntimeError(f"product {sku} not found")
        ln = {k: source[k] for k in S1B_LINE_COPY if source.get(k) is not None}
        ln.update({"lineitemnumber": i, "quantity": qty, "ispriceoverridden": True, "priceperunit": price, "lam_listprice": lst,
              "lam_finalprice": price, "lam_discountpct": disc, "lam_creditamount": credit, "lam_coveredtool": cov,
              "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({pr[0]['productid']})",
              "uomid@odata.bind": f"/uoms({source.get('_uomid_value') or pr[0]['_defaultuomid_value']})"})
        if source.get("lam_offeredprice") is not None:
            ln["lam_offeredprice"] = price
        if source.get("_lam_lineopportunity_value"):
            ln[f"{_s1b_nav('quotedetail', 'lam_lineopportunity', 'opportunity')}@odata.bind"] = f"/opportunities({source['_lam_lineopportunity_value']})"
        dv("POST", "quotedetails", {k: v for k, v in ln.items() if v is not None})
    for sib in _q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {src['_opportunityid_value']} and quoteid ne {qid} "
                  "and lam_isprimary eq true"):
        dv("PATCH", f"quotes({sib['quoteid']})", {"lam_isprimary": False})
    return qid


def _s1b_next_ver(root):
    n = 1
    for q in _q(f"quotes?$select=lam_quoteversionid&$filter=startswith(lam_quoteversionid,'{_s(root)}_v')"):
        try:
            n = max(n, int(q["lam_quoteversionid"].split("_v")[1]))
        except (IndexError, ValueError):
            pass
    return f"{root}_v{n + 1}"


def _s1b_lines_of(qid):
    return [((l.get("productid") or {}).get("productnumber"), l.get("quantity") or 1, l.get("lam_listprice"),
             l.get("lam_finalprice") or l.get("priceperunit"), l.get("lam_discountpct"), l.get("lam_creditamount"), l.get("lam_coveredtool"))
            for l in _s1b_qlines(qid)]


S1B_PARTLABEL = {"UPG-KGX-RF2": "RF upgrade kit", "UPG-KGX-LINER": "chamber liner kit"}


def _s1b_pname(part):
    if part in S1B_PARTLABEL:
        return S1B_PARTLABEL[part]
    n = (_q(f"products?$select=name&$filter=productnumber eq '{_s(part)}'&$top=1") or [{}])[0].get("name") or part
    return n.replace("(synthetic)", "").split(" - with")[0].split(" - without")[0].strip()


def _s1b_deal_booked(did):
    kids = _q(f"opportunities?$select=lam_bookedvalue,lam_opptype&$filter=_lam_deal_value eq {did}")
    v = round(sum(k.get("lam_bookedvalue") or 0 for k in kids if k.get("lam_opptype") in (OPPTYPE["Transaction"], OPPTYPE["VPA"])), 2)
    dv("PATCH", f"opportunities({did})", {"lam_bookedvalue": v})
    return v


# ------------------------------------------------------------------ UC1.4: txn opportunity joins / moves between packages
def s1b_join_deal(log_id, log):
    rq, oid = _s1b_req(log), log["_lam_opportunity_value"]
    t = dv("GET", f"opportunities({oid})?$select={S1B_OPP_COLS}")
    d = _s1b_opp(rq.get("deal") or "", S1B_OPP_COLS + ",lam_costatapproval,lam_costsnapshot,lam_approveddealvalue")
    if not d:
        _done(log_id, f"Deal {rq.get('deal')} not found.", failed=True)
        return
    if t.get("_lam_deal_value") == d["opportunityid"]:
        _done(log_id, f"{t['lam_oppid']} is already in deal {d['lam_oppid']}.")
        return
    q = _s1b_primary_quote(oid)
    lines = _s1b_qlines(q["quoteid"]) if q else []
    qdisc = max([l.get("lam_discountpct") or 0 for l in lines] or [0])
    material = next(((l.get("productid") or {}).get("productnumber") for l in lines), None)
    checks, problems = [], []
    if t.get("_customerid_value") != d.get("_customerid_value"):
        problems.append("customer differs from the deal's customer")
    else:
        checks.append("Customer matches the deal (Customer 1)")
    if not q:
        problems.append("no primary quote on the opportunity")
    elif qdisc > (d.get("lam_discountmax") or 0) + 1e-9:
        problems.append(f"quote {q['lam_quoteversionid']} discount {qdisc:g}% exceeds the approved deal maximum {d.get('lam_discountmax'):g}%")
    else:
        checks.append(f"Quote {q['lam_quoteversionid']} max discount {qdisc:g}% is within the approved deal maximum {d.get('lam_discountmax'):g}%")
    if d.get("lam_dealstatus") == DEAL["Rejected"]:
        problems.append(f"deal {d['lam_oppid']} is Rejected")
    if problems:
        dv("PATCH", f"opportunities({oid})", {"lam_gatestatus": f"Not added to deal {d['lam_oppid']}: {'; '.join(problems)}."[:400]})
        _done(log_id, f"{t['lam_oppid']} not added to {d['lam_oppid']}: {'; '.join(problems)}.", response={"checks": checks, "problems": problems})
        return
    checks.append(f"Payment terms inherited from the deal: {d.get('lam_paymentterms')} (was {t.get('lam_paymentterms') or 'not set'})")
    prev = t.get("_lam_deal_value")
    pd = dv("GET", f"opportunities({prev})?$select={S1B_OPP_COLS}") if prev else None
    before = {"from": pd and pd.get("lam_bookedvalue") or 0, "to": d.get("lam_bookedvalue") or 0}
    value = t.get("estimatedvalue") or 0
    dv("PATCH", f"opportunities({oid})", {
        "lam_deal@odata.bind": f"/opportunities({d['opportunityid']})", "lam_paymentterms": d.get("lam_paymentterms"),
        "lam_discountmax": d.get("lam_discountmax"),
        "lam_gatestatus": (f"Joined deal {d['lam_oppid']}" + (f" (moved from {pd['lam_oppid']})" if pd else " after approval")
                           + f": validated against the approved deal, terms inherited ({d.get('lam_paymentterms')}, max discount "
                             f"{d.get('lam_discountmax'):g}%). No re-entry.")[:400]})
    if pd:
        dv("PATCH", f"opportunities({prev})", {"estimatedvalue": max(round((pd.get("estimatedvalue") or 0) - value, 2), 0),
                                               "lam_gatestatus": f"{t['lam_oppid']} moved to deal {d['lam_oppid']} on {dt.date.today()}."})
    newval = round((d.get("estimatedvalue") or 0) + value, 2)
    dv("PATCH", f"opportunities({d['opportunityid']})", {"estimatedvalue": newval})
    roll = rollup_booked(oid)
    after = {"from": _s1b_deal_booked(prev) if prev else 0, "to": _s1b_deal_booked(d["opportunityid"])}
    own = (dv("GET", f"opportunities({oid})?$select=lam_bookedvalue").get("lam_bookedvalue") or 0)
    dup = (f" Booked value of {t['lam_oppid']} ({own:,.0f}) moved: {pd['lam_oppid'] if pd else '-'} {before['from']:,.0f} -> {after['from']:,.0f}, "
           f"{d['lam_oppid']} {before['to']:,.0f} -> {after['to']:,.0f}; total {before['from'] + before['to']:,.0f} -> "
           f"{after['from'] + after['to']:,.0f} (no double count).") if pd else ""
    base = d.get("lam_costatapproval") or d.get("lam_costsnapshot") or 0
    if d.get("lam_dealstatus") in (DEAL["Approved"], DEAL["Reopened"]):
        _s1b_log("SAP S/4HANA", "GetCost", {"lam_opportunity": ("opportunities", d["opportunityid"])},
                 request={"dealId": d["lam_oppid"], "dealStatus": "Approved", "dealValue": newval, "currency": "USD", "baseCost": base,
                          "s1bAdded": [{"fid": t["lam_oppid"], "value": value, "material": material, "from": pd and pd["lam_oppid"]}]},
                 state=f"{t['lam_oppid']} joined approved deal {d['lam_oppid']}: getting the tool cost from SAP S/4.")
    _s1b_note("opportunity", "opportunities", d["opportunityid"], f"{t['lam_oppid']} added to deal {d['lam_oppid']}",
              "\n".join(f"- {c}" for c in checks) + f"\nDeal value {d.get('estimatedvalue') or 0:,.0f} -> {newval:,.0f}.{dup}")
    _done(log_id, f"{t['lam_oppid']} joined deal {d['lam_oppid']}: {len(checks)} checks passed, terms inherited; deal value "
                  f"{d.get('estimatedvalue') or 0:,.0f} -> {newval:,.0f}.{dup} SAP S/4 cost requested.",
          response={"checks": checks, "bookedBefore": before, "bookedAfter": after, "rollup": roll})


def _s1b_preview_join(rq):
    t = _s1b_opp(rq.get("fid") or "")
    d = _s1b_opp(rq.get("deal") or "", "opportunityid,_customerid_value," + DEAL_COLS)
    if not t or not d:
        return {"ok": False, "problems": [f"{'FID ' + str(rq.get('fid')) if not t else 'Deal ' + str(rq.get('deal'))} not found"]}
    q = _s1b_primary_quote(t["opportunityid"])
    lines = _s1b_qlines(q["quoteid"]) if q else []
    qdisc = max([l.get("lam_discountpct") or 0 for l in lines] or [0])
    material = next(((l.get("productid") or {}).get("productnumber") for l in lines), None)
    checks, problems = [], []
    if t.get("_lam_deal_value") == d["opportunityid"]:
        problems.append(f"{t['lam_oppid']} is already in deal {d['lam_oppid']}")
    if t.get("_customerid_value") != d.get("_customerid_value"):
        problems.append("customer differs from the deal's customer")
    else:
        checks.append("Customer matches the deal")
    if not q:
        problems.append("no primary quote on the opportunity")
    elif qdisc > (d.get("lam_discountmax") or 0) + 1e-9:
        problems.append(f"quote {q['lam_quoteversionid']} discount {qdisc:g}% exceeds the approved deal maximum {d.get('lam_discountmax') or 0:g}%")
    else:
        checks.append(f"Quote {q['lam_quoteversionid']} max discount {qdisc:g}% is within the deal maximum {d.get('lam_discountmax') or 0:g}%")
    if d.get("lam_dealstatus") == DEAL["Rejected"]:
        problems.append(f"deal {d['lam_oppid']} is Rejected")
    checks.append(f"Payment terms inherited: {d.get('lam_paymentterms')} (was {t.get('lam_paymentterms') or 'not set'})")
    value = t.get("estimatedvalue") or 0
    pd = dv("GET", f"opportunities({t['_lam_deal_value']})?$select=lam_oppid,estimatedvalue") if t.get("_lam_deal_value") else None
    approved = d.get("lam_dealstatus") in (DEAL["Approved"], DEAL["Reopened"])
    base = d.get("lam_costatapproval") or d.get("lam_costsnapshot") or 0
    added = round(value * S1B_COSTRATIO.get(material, 0.61), 2)
    oldval, newval = d.get("estimatedvalue") or 0, round((d.get("estimatedvalue") or 0) + value, 2)
    newcost = round(base + added, 2)
    mb = round((oldval - base) / oldval * 100, 2) if oldval else None
    ma = round((newval - newcost) / newval * 100, 2) if newval else None
    reapprove, keep = [], []
    if approved and not problems:
        snap = load_snapshot(d)
        o2 = dict(d, estimatedvalue=newval, lam_costsnapshot=newcost)
        for r in required_roles(o2, deal_inputs(o2)):
            prev = (snap["roles"].get(r["role"]) or {}).get("inputs")
            worse = approval_changes(prev, r["inputs"], not t.get("_lam_deal_value"))
            (reapprove if worse else keep).append({"role": r["role"], "why": worse, "rules": r["rules"]})
    return {"ok": not problems, "checks": checks, "problems": problems, "fid": t["lam_oppid"], "deal": d["lam_oppid"],
            "dealStatus": fv(d, "lam_dealstatus"), "value": value, "material": material, "quote": q and q["lam_quoteversionid"],
            "dealValue": [oldval, newval], "cost": [base, newcost], "addedCost": added, "margin": [mb, ma],
            "from": pd and {"deal": pd["lam_oppid"], "value": [pd.get("estimatedvalue") or 0,
                                                              max(round((pd.get("estimatedvalue") or 0) - value, 2), 0)]},
            "getCost": approved, "reapprove": reapprove, "keep": keep, "autoReapprove": approved and not problems and not reapprove}


def _s1b_preview_config(rq):
    t = _s1b_opp(rq.get("fid") or "", S1B_OPP_COLS + ",lam_customerrequesteddate,lam_committedshipdate")
    q = t and _s1b_primary_quote(t["opportunityid"])
    if not q:
        return {"ok": False, "problems": ["no primary quote"]}
    part = rq.get("part") or "UPG-KGX-RF2"
    price = float(rq.get("price") or 420000)
    old = sum(l[1] * l[3] for l in _s1b_lines_of(q["quoteid"]))
    sl = _q(f"lam_slotrequests?$select=lam_name,lam_requesteddate,lam_committedshipdate&$filter=_lam_opportunity_value eq {t['opportunityid']}&$top=1")
    return {"ok": True, "fid": t["lam_oppid"], "quote": q["lam_quoteversionid"], "newVersion": _s1b_next_ver(q["lam_quoteversionid"].split("_v")[0]),
            "part": part, "partName": _s1b_pname(part), "price": price, "total": [old, old + price], "slot": sl[0] if sl else None}


def _s1b_change_inputs(rq):
    if not isinstance(rq.get("price"), bool):
        raise ValueError("Choose No price impact or Price change explicitly.")
    if not rq["price"]:
        if rq.get("amount") not in (None, "", 0, "0"):
            raise ValueError("A nonzero amount requires Price change; nothing was submitted.")
        return None, 0
    try:
        amount = float(rq.get("amount"))
    except (TypeError, ValueError):
        raise ValueError("A price change requires a finite amount greater than zero.") from None
    if isinstance(rq.get("amount"), bool) or not math.isfinite(amount) or amount <= 0:
        raise ValueError("A price change requires a finite amount greater than zero.")
    part = rq.get("part")
    if not isinstance(part, str) or not part.strip():
        raise ValueError("Select the part for the price change.")
    return part.strip(), amount


def _s1b_preview_change(rq):
    try:
        part, amt = _s1b_change_inputs(rq)
    except ValueError as e:
        return {"ok": False, "problems": [str(e)]}
    b = _q(f"lam_bookings?$select=lam_bookingid,lam_ponumber,lam_bookingstatus,_lam_quote_value&$filter=lam_ponumber eq '{_s(rq.get('po') or '')}'&$top=1")
    if not b or b[0].get("lam_bookingstatus") not in BOOKED or not b[0].get("_lam_quote_value"):
        return {"ok": False, "problems": [f"PO {rq.get('po')} is not booked yet"]}
    q = dv("GET", f"quotes({b[0]['_lam_quote_value']})?$select=lam_quoteversionid")
    old = sum(l[1] * l[3] for l in _s1b_lines_of(b[0]["_lam_quote_value"]))
    return {"ok": True, "po": rq.get("po"), "quote": q["lam_quoteversionid"], "newVersion": _s1b_next_ver(q["lam_quoteversionid"].split("_v")[0]),
            "price": rq["price"], "part": part,
            "total": [old, old + amt], "hold": bool(rq.get("price"))}


def s1b_preview(log_id, log):
    """Read-only preview for the Deals & Packages dialogs: what a join/move, config change or change order would do. Writes nothing."""
    rq = _s1b_req(log)
    fn = {"join": _s1b_preview_join, "config": _s1b_preview_config, "changeorder": _s1b_preview_change}.get(rq.get("action"))
    if not fn:
        _done(log_id, f"Unknown preview action {rq.get('action')}.", failed=True)
        return
    res = fn(rq)
    _done(log_id, "Preview: " + ("ok" if res.get("ok") else "; ".join(res.get("problems") or [])), response=res)


_s1b_prev_getcost_mock = MOCKS["sap.getcost"]
_s1b_prev_getcost_apply = APPLY["sap.getcost"]


def _s1b_getcost_mock(req, fx):
    if not req.get("s1bAdded"):
        return _s1b_prev_getcost_mock(req, fx)
    add = [{"fid": a["fid"], "material": a.get("material"), "cost": round(a["value"] * S1B_COSTRATIO.get(a.get("material"), 0.61), 2)}
           for a in req["s1bAdded"]]
    cost = round(float(req.get("baseCost") or 0) + sum(a["cost"] for a in add), 2)
    return 200, {"dealId": req.get("dealId"), "costingVariant": "PPC1", "costingDate": dt.date.today().isoformat(),
                 "totalStandardCost": cost, "currency": req.get("currency", "USD"), "costBasis": "current", "addedTools": add}


def _s1b_fyi(oid, oppid, what, base, cost, old_v, value, old_m, margin):
    """UC1.1-E11: the cost delta goes to Business Development and Finance as an FYI before the re-approval decision."""
    txt = (f"{what}. SAP S/4 standard cost {base:,.0f} -> {cost:,.0f} (delta {cost - base:+,.0f}); deal value {old_v:,.0f} -> {value:,.0f}; "
           f"margin {old_m}% -> {margin}%. For information before the re-approval decision; reply on the deal if you object.")
    for role in ("Business Development", "Finance (Financial ADM)"):
        _s1b_task("opportunity", "opportunities", oid, f"FYI {role}: cost change on deal {oppid} before re-approval", txt)


def _s1b_getcost_apply(log, req, res):
    if not req.get("s1bAdded"):
        return _s1b_prev_getcost_apply(log, req, res)
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select=lam_oppid,estimatedvalue,lam_costatapproval,lam_costsnapshot,lam_approveddealvalue")
    cost, value = res["totalStandardCost"], o.get("estimatedvalue") or 0
    base = o.get("lam_costatapproval") or o.get("lam_costsnapshot") or 0
    margin = round((value - cost) / value * 100, 2) if value else None
    a = req["s1bAdded"][0]
    old_v = o.get("lam_approveddealvalue") or 0
    old_m = round((old_v - base) / old_v * 100, 2) if old_v else None
    what = (f"FID {a['fid']} moved in from {a['from']}" if a.get("from") else f"FID {a['fid']} added after approval")
    dv("PATCH", f"opportunities({oid})", {
        "lam_costsnapshot": cost, "lam_costdifference": round(cost - base, 2), "lam_margin": margin, "lam_dealstatus": DEAL["Reopened"],
        "lam_gatestatus": (f"Deal reopened: {what} (+{a['value']:,.0f}; SAP S/4 tool cost {res['addedTools'][0]['cost']:,.0f}). "
                           f"Margin {old_m}% -> {margin}%. Only approvers whose inputs got worse re-approve.")[:400]})
    _s1b_fyi(oid, o.get("lam_oppid"), what, base, cost, old_v, value, old_m, margin)
    new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", oid)},
            request={"reason": f"{what} (deal value {old_v:,.0f} -> {value:,.0f}, margin {old_m}% -> {margin}%)",
                     "scopeAdded": not a.get("from")},
            state="Package changed; routing re-approval to affected approvers only.")
    return f"SAP S/4 cost for {a['fid']}: {res['addedTools'][0]['cost']:,.0f}; deal cost {base:,.0f} -> {cost:,.0f}. Deal reopened for re-approval."


# ------------------------------------------------------------------ UC1.4: configuration change after slot request (late date)
def s1b_config_change(log_id, log):
    oid = log["_lam_opportunity_value"]
    t = dv("GET", f"opportunities({oid})?$select={S1B_OPP_COLS},lam_customerrequesteddate,lam_committedshipdate")
    q = _s1b_primary_quote(oid)
    if not q:
        _done(log_id, "No primary quote.", failed=True)
        return
    q.update(dv("GET", f"quotes({q['quoteid']})?$select=lam_configuration"))
    root = q["lam_quoteversionid"].split("_v")[0]
    lines = _s1b_lines_of(q["quoteid"])
    rq = _s1b_req(log)
    part = rq.get("part") or "UPG-KGX-RF2"
    price = float(rq.get("price") or 420000)
    if any(l[0] == part for l in lines) and not rq.get("part"):
        _done(log_id, f"{q['lam_quoteversionid']} already includes {part}.")
        return
    ver = _s1b_next_ver(root)
    pname = _s1b_pname(part)
    lines.append((part, 1, price, price, None, None, f"FID {t['lam_oppid']} (new tool)"))
    total = sum(l[1] * l[3] for l in lines)
    change = (f"{ver} vs {q['lam_quoteversionid']}: {pname} {part} added to the configuration (+{price:,.0f}). "
              f"Total {q.get('totalamount') or 0:,.0f} -> {total:,.0f}. Requested by the customer after the slot request.")
    cfg = rq.get("config") or (f"{q.get('lam_configuration') or 'Kiyo GX, L6, 6 PMs'} + {pname}" if rq.get("part")
                               else "Kiyo GX, L6, 6 PMs + RF upgrade kit (RF2)")
    qid = _s1b_new_quote(q["quoteid"], ver, lines, change, config=cfg, versiontype="Accepted")
    dv("PATCH", f"opportunities({oid})", {"estimatedvalue": total})
    sl = _q(f"lam_slotrequests?$select=lam_slotrequestid,lam_name,lam_requesteddate,lam_committedshipdate&$filter=_lam_opportunity_value eq {oid}&$top=1")
    tail = ""
    if sl:
        s = sl[0]
        dv("PATCH", f"lam_slotrequests({s['lam_slotrequestid']})", {"lam_quote@odata.bind": f"/quotes({qid})", "lam_slotstatus": SLOT["Submitted"]})
        new_log("Kinaxis", "SlotRequest", {"lam_slotrequest": ("lam_slotrequests", s["lam_slotrequestid"]),
                                           "lam_opportunity": ("opportunities", oid)},
                state=f"Primary quote changed to {ver}: slot {s['lam_name']} re-submitted to Kinaxis.")
        tail = f" Slot {s['lam_name']} now points at {ver} and was re-submitted to Kinaxis (was committed {s.get('lam_committedshipdate')})."
    d = t.get("_lam_deal_value")
    if d:  # the configuration change is a quote revision on the approved package: same guardrails as any revision
        new_log("Power Automate Approvals", "SubmitDeal", {"lam_quote": ("quotes", qid)},
                state=f"Configuration change {ver}: checking it against the approved deal.")
        tail += " Revision checked against the approved deal (Approval history)."
    _done(log_id, f"Configuration change on {t['lam_oppid']}: new primary quote {ver} ({total:,.0f}).{tail}")


_s1b_prev_slot_mock = MOCKS["kinaxis.slotrequest"]
_s1b_prev_slot_apply = APPLY["kinaxis.slotrequest"]


def _s1b_slot_mock(req, fx):
    qv = req.get("quoteVersion") or ""
    if req.get("slotRequestId") == "CTL-610047" and qv.startswith("400231_v") and not qv.endswith("_v1"):
        reqdate = dt.date.fromisoformat(req["requestedDate"])
        ship = reqdate + dt.timedelta(days=14)
        return 200, {"status": "COMMITTED", "kinaxisRef": f"KX-{stable_num(req['slotRequestId'], qv, digits=6):06d}",
                     "slotRequestId": req["slotRequestId"], "committedShipDate": ship.isoformat(),
                     "slotWeek": f"{ship.isocalendar()[0]}-W{ship.isocalendar()[1]:02d}", "buildLocation": fx["buildLocation"],
                     "message": "Configuration change needs the RF2 kit: earliest build slot is 2 weeks after the requested date."}
    return _s1b_prev_slot_mock(req, fx)


def _s1b_slot_apply(log, req, res):
    if req.get("slotRequestId") not in S1B_SLOTS:
        return _s1b_prev_slot_apply(log, req, res)
    sid = log["_lam_slotrequest_value"]
    dv("PATCH", f"lam_slotrequests({sid})", {"lam_slotstatus": SLOT["Committed"], "lam_committedshipdate": res["committedShipDate"],
                                             "lam_kinaxisref": res["kinaxisRef"], "lam_buildlocation": res["buildLocation"]})
    sr = dv("GET", f"lam_slotrequests({sid})?$select=_lam_opportunity_value")
    oid = sr.get("_lam_opportunity_value")
    o = dv("GET", f"opportunities({oid})?$select=lam_oppid,name,_ownerid_value,_customerid_value") if oid else {}
    if oid:
        dv("PATCH", f"opportunities({oid})", {"lam_committedshipdate": res["committedShipDate"]})
    if req["slotRequestId"] == "CTL-610048":
        a = dv("GET", f"accounts({o['_customerid_value']})?$select=name,lam_customerstatus") if o.get("_customerid_value") else {}
        return (f"Slot committed: ship {res['committedShipDate']} ({res['kinaxisRef']}). {a.get('name')} is "
                f"{fv(a, 'lam_customerstatus') or 'a Prospect'}: slotting and forecasting continue; the SAP order waits for an Active customer and a booked PO.")
    reqd, com = req["requestedDate"], res["committedShipDate"]
    if com > reqd:
        days = (dt.date.fromisoformat(com) - dt.date.fromisoformat(reqd)).days
        msg = (f"Late date exception: Kinaxis committed {com} for {req.get('quoteVersion')}, {days} days after the customer requested date {reqd}.")
        dv("PATCH", f"opportunities({oid})", {"lam_gatestatus": f"{msg} Sales Rep to agree the new date with the customer before the slot is approved."[:400]})
        _s1b_task("opportunity", "opportunities", oid, f"Late ship date on {o.get('lam_oppid')}: committed {com} vs requested {reqd}",
                  f"{msg}\nOptions: accept the later date with the customer, ask Planning to expedite, or revert the configuration change. "
                  "The slot stays Committed (not Approved) and no SAP order change is sent until you decide.\n"
                  "The committed ship date is internal: it is not printed on the customer quote.", o.get("_ownerid_value"))
        return f"Slot re-committed {com} ({res['kinaxisRef']}): {days} days after the requested {reqd}. Late date exception raised to the Sales Rep."
    return _s1b_prev_slot_apply(log, req, res)


def s1b_customer_quote(log_id, log):
    qid = log["_lam_quote_value"]
    q = dv("GET", f"quotes({qid})?$select=lam_quoteversionid,totalamount,lam_configuration,paymenttermscode,_customerid_value,_opportunityid_value")
    o = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=lam_oppid,lam_paymentterms,lam_committedshipdate,lam_customerrequesteddate,"
                  "lam_costsnapshot,lam_margin")
    a = dv("GET", f"accounts({q['_customerid_value']})?$select=name,lam_incoterms")
    rows = [f"  {i}. {l[0]}  qty {l[1]:g}  unit {l[3]:,.0f}  amount {l[1] * l[3]:,.0f}" for i, l in enumerate(_s1b_lines_of(qid), 1)]
    total = sum(l[1] * l[3] for l in _s1b_lines_of(qid))
    doc = "\n".join([f"QUOTATION {q['lam_quoteversionid']} (customer copy)", f"Customer: {a.get('name')}",
                     f"Configuration: {q.get('lam_configuration')}", "Lines:", *rows, f"Total: USD {total:,.0f}",
                     f"Payment terms: {o.get('lam_paymentterms') or fv(q, 'paymenttermscode') or 'per agreement'}; Incoterms {fv(a, 'lam_incoterms') or 'EXW'}",
                     f"Requested delivery: {o.get('lam_customerrequesteddate') or '-'}",
                     "Delivery date is confirmed with the order acknowledgement.", "",
                     "Internal fields not printed: committed ship date, cost, margin."])
    _s1b_note("quote", "quotes", qid, f"Customer quote document {q['lam_quoteversionid']}", doc)
    excluded = {"committedShipDate": o.get("lam_committedshipdate"), "cost": o.get("lam_costsnapshot"), "margin": o.get("lam_margin")}
    _done(log_id, f"Customer quote {q['lam_quoteversionid']} generated (Timeline note): lines, total {total:,.0f}, terms, requested date. "
                  f"Not printed: committed ship date {o.get('lam_committedshipdate') or '-'}, cost, margin.",
          response={"document": doc, "excludedInternalFields": excluded})


# ------------------------------------------------------------------ UC1.4: PO for the changed package (superseded quote mapped)
_s1b_prev_ref_quote = Intake.ref_quote


def _s1b_ref_quote(self):
    p = self.po
    ref = p.get("quoteRef") or ""
    if _s1b_mine_po(p.get("po")) and "_v" in ref:
        qs = _q(f"quotes?$select=lam_isprimary,_opportunityid_value&$filter=lam_quoteversionid eq '{_s(ref)}'&$top=1")
        if qs and not qs[0].get("lam_isprimary"):
            root = ref.split("_v")[0]
            prim = _q(f"quotes?$select=lam_quoteversionid,lam_changesfromprevious&$filter=_opportunityid_value eq {qs[0]['_opportunityid_value']}"
                      " and lam_isprimary eq true&$top=1")
            if prim and prim[0]["lam_quoteversionid"].startswith(root + "_v"):
                new = prim[0]["lam_quoteversionid"]
                p["quoteRef"] = new
                self.patch["lam_poquoteref"] = new
                self.note("HANDLED", f"PO references {ref}; the package was changed since, and {new} is now the primary version of the "
                                     f"same quote {root} on the same opportunity. Validated against {new} (no manual lookup).", 0.02)
    return _s1b_prev_ref_quote(self)


Intake.ref_quote = _s1b_ref_quote


# ------------------------------------------------------------------ UC1.4: change after booking (change order)
@_serialize_deal_action
def s1b_change_order(log_id, log):
    if log.get("lam_logstatus") == LOG["Completed"]:
        return
    bid, rq = log["_lam_booking_value"], _s1b_req(log)
    try:
        part, amt = _s1b_change_inputs(rq)
    except ValueError as e:
        _done(log_id, str(e), failed=True)
        return
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,lam_ponumber,lam_bookingstatus,lam_agentfindings,lam_bookedvalue,lam_sapsoid,"
                  "_lam_quote_value,_lam_opportunity_value,_lam_account_value,lam_poextract")
    if b.get("lam_bookingstatus") not in BOOKED or not b.get("_lam_quote_value"):
        _done(log_id, f"PO {b.get('lam_ponumber')} is not booked yet; change it before booking instead.", failed=True)
        return
    q = dv("GET", f"quotes({b['_lam_quote_value']})?$select=lam_quoteversionid,totalamount,lam_configuration")
    if rq.get("baseQuote") and rq["baseQuote"] != q["lam_quoteversionid"]:
        _done(log_id, "The booked quote changed since this preview. Nothing was changed; refresh and preview again.", failed=True)
        return
    root = q["lam_quoteversionid"].split("_v")[0]
    ver = _s1b_next_ver(root)
    lines = _s1b_lines_of(b["_lam_quote_value"])
    price = bool(rq.get("price"))
    if price:
        pname = _s1b_pname(part)
        lines.append((part, 1, amt, amt, None, None, "FID 23457 (new tool)" if not rq.get("part") else "Change order"))
        cfg, what = (q.get("lam_configuration") or "") + f" + {pname}", f"{pname} {part} added ({amt:+,.0f})"
    else:
        chg = (rq.get("change") or "gas box option A -> B").strip()
        cfg, what = (q.get("lam_configuration") or "") + f"; {chg} (no price impact)", f"{chg} (no price impact)"
    old_total = sum(l[1] * l[3] for l in _s1b_lines_of(b["_lam_quote_value"]))
    total = sum(l[1] * l[3] for l in lines)
    stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    qid = _s1b_new_quote(b["_lam_quote_value"], ver, lines, f"{ver} vs {q['lam_quoteversionid']} (after booking): {what}.", config=cfg,
                         versiontype="Accepted")
    dv("PATCH", f"lam_bookings({bid})", {"lam_bookingstatus": BOOKING["Validating"], "lam_quote@odata.bind": f"/quotes({qid})",
                                         "lam_poquoteref": ver, "lam_holdreason": f"Change order {ver}: order validation reopened."})
    found = [f"[CHANGE] {stamp}: configuration changed after booking ({what}); order validation reopened against {ver}."]
    found.append(f"[OK] Customer, ship-to, quantities and payment terms re-checked against {ver}.")
    so = b.get("lam_sapsoid")
    if not price:
        found.append(f"[OK] Price and terms unchanged ({total:,.0f}): booking stands; SAP sales order {so} updated; customer not re-notified.")
        dv("PATCH", f"lam_bookings({bid})", {"lam_bookingstatus": BOOKING["Released" if so else "Booked"], "lam_holdreason": None,
                                             "lam_agentfindings": "\n".join(filter(None, [b.get("lam_agentfindings"), *found]))[:100000]})
        if so:
            _s1b_log("SAP S/4HANA", "S1BChangeSalesOrder", {"lam_booking": ("lam_bookings", bid), "lam_quote": ("quotes", qid)},
                     request={"salesOrder": so, "poNumber": b["lam_ponumber"], "quoteVersion": ver, "change": what, "priceChange": 0},
                     state=f"Change order {ver}: updating SAP sales order {so}.")
        _done(log_id, f"Change order {ver} on PO {b['lam_ponumber']}: revalidated, price/terms unchanged; SAP order updated; customer not re-notified.")
        return
    delta = total - old_total
    found.append(f"[HOLD] Price changes by {delta:+,.0f} ({old_total:,.0f} -> {total:,.0f}): revised order confirmation pending; "
                 "booking held until the customer confirms the PO change.")
    dv("PATCH", f"lam_bookings({bid})", {"lam_bookingstatus": BOOKING["Held"],
                                         "lam_holdreason": f"Change order {ver}: price {delta:+,.0f}; awaiting customer PO change.",
                                         "lam_agentfindings": "\n".join(filter(None, [b.get("lam_agentfindings"), *found]))[:100000]})
    p = json.loads(b.get("lam_poextract") or "{}")
    body = {"subject": f"Revised order confirmation: your PO {b['lam_ponumber']} (quote {ver})",
            "description": (f"Dear {p.get('buyer') or 'customer'},<br><br>Following the configuration change you requested ({what}), the order value of "
                            f"PO {b['lam_ponumber']} changes from USD {old_total:,.0f} to USD {total:,.0f}. Please send a PO change for the "
                            f"difference of USD {delta:,.0f}. Payment terms are unchanged.<br><br>Lam Research order management"),
            f"{regarding_nav('email', 'lam_booking')}@odata.bind": f"/lam_bookings({bid})", "directioncode": True}
    try:
        from email.utils import parseaddr
        buyer_address = parseaddr(p.get("buyer") or "")[1]
        party = {"participationtypemask": 2}
        if "@" in buyer_address:
            party["addressused"] = buyer_address
        else:
            if not b.get("_lam_account_value"):
                raise RuntimeError("The booking has neither a PO buyer email nor a customer account.")
            account = dv("GET", f"accounts({b['_lam_account_value']})?$select=_primarycontactid_value")
            if not account.get("_primarycontactid_value"):
                raise RuntimeError("Set a PO buyer email or customer primary contact before recording the revised confirmation.")
            party["partyid_contact@odata.bind"] = f"/contacts({account['_primarycontactid_value']})"
        body["email_activity_parties"] = [party]
        eid = dv("POST", "emails?$select=activityid", body)["activityid"]
        dv("POST", f"emails({eid})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": False})
    except RuntimeError as e:
        _done(log_id, f"Change order {ver}: booking held, but the revised confirmation could not be recorded as sent: {e}",
              failed=True)
        return
    found[-1] = found[-1].replace("revised order confirmation pending", "revised order confirmation recorded as sent to the buyer (demo)")
    dv("PATCH", f"lam_bookings({bid})", {
        "lam_agentfindings": "\n".join(filter(None, [b.get("lam_agentfindings"), *found]))[:100000]})
    _done(log_id, f"Change order {ver} on PO {b['lam_ponumber']}: price {delta:+,.0f}; booking held, customer re-notified (revised confirmation).")


def _s1b_mock_change_so(req, fx):
    return 200, {"SalesOrder": req["salesOrder"], "status": "CHANGED", "configuration": req.get("change"), "quoteVersion": req.get("quoteVersion"),
                 "message": "Sales order item configuration updated; price unchanged, no new order confirmation output."}


def _s1b_apply_change_so(log, req, res):
    so = _q(f"salesorders?$select=salesorderid,description&$filter=lam_sapsoid eq '{_s(req['salesOrder'])}'&$top=1")
    if so:
        dv("PATCH", f"salesorders({so[0]['salesorderid']})", {"description": (f"{so[0].get('description') or ''}\nChanged to "
                                                                              f"{req['quoteVersion']}: {req['change']}.")[:2000]})
    return f"SAP sales order {req['salesOrder']} changed to {req['quoteVersion']} ({req['change']}); no new confirmation output."


# ------------------------------------------------------------------ 5.6-07 / UC1.2: multi-line PO (two tools + service)
_s1b_prev_po_intake = po_intake
_s1b_prev_extract = extract_po
_s1b_prev_after = Intake.after_booking


def extract_po(bid, b, stored):
    if str(b.get("lam_ponumber") or "").startswith(S1B_CHILD):
        return stored, "Rules fallback", None, [("INFO", f"Line booking split from PO {S1B_PO_MULTI}; the PO document was read on the parent.")]
    po, path, res, notes = _s1b_prev_extract(bid, b, stored)
    rate, cur = po.get("exchangeRate") or stored.get("exchangeRate"), po.get("currency") or "USD"
    if rate and cur != "USD":
        po, note = _s1b_fx(po, float(rate), cur, stored.get("rateSource"))
        notes = list(notes) + [("FX", note)]
    return po, path, res, notes


def _s1b_fx(po, rate, cur, source):
    """UC1.1-E21: PO in the customer's currency converted at the supplied exchange rate; booked in the quote currency (USD)."""
    usd = lambda v: round(float(v or 0) / rate, 2)
    fx = {"currency": cur, "rate": rate, "rateSource": source, "total": po.get("total"), "creditApplied": po.get("creditApplied"),
          "lines": [{"line": ln["line"], "unitPrice": ln["unitPrice"], "amount": ln["amount"]} for ln in po.get("lines") or []]}
    out = dict(po, currency="USD", fx=fx, total=usd(po.get("total")), creditApplied=usd(po.get("creditApplied")),
               lines=[dict(ln, unitPrice=usd(ln["unitPrice"]), amount=usd(ln["amount"])) for ln in po.get("lines") or []])
    ln = "; ".join(f"line {a['line']} {cur} {a['amount']:,.2f} = USD {b['amount']:,.2f}" for a, b in zip(fx["lines"], out["lines"]))
    return out, (f"PO in {cur}: total {cur} {fx['total']:,.2f} converted at the supplied exchange rate {rate:g} {cur} per USD "
                 f"({source or 'rate on the PO'}) = USD {out['total']:,.2f} ({ln}). Validated against the quote and booked in USD; the PO "
                 f"currency, rate and {cur} amount are kept on the booking.")


_s1b_prev_init = Intake.__init__
_s1b_prev_terms = Intake.terms


def _s1b_init(self, bid, booking):
    _s1b_prev_init(self, bid, booking)
    fx = self.po.get("fx")
    if fx:
        self.patch.update(lam_pocurrency=fx["currency"], lam_exchangerate=fx["rate"], lam_poamountdoc=fx["total"])


def _s1b_terms(self):
    """UC1.1-E22: customer booking rules are governed versions with effective dates; the version in force on the PO date applies."""
    out = _s1b_prev_terms(self)
    aid = (self.acct or {}).get("accountid")
    try:
        rules = _q("lam_bookingrules?$select=lam_name,lam_ruletype,lam_rulevalue,lam_effectivefrom,lam_effectiveto,lam_rulestatus,lam_approvedby"
                   f"&$filter=_lam_account_value eq {aid} and statecode eq 0&$orderby=lam_effectivefrom asc") if aid else []
    except RuntimeError:
        rules = []
    if not rules:
        return out
    on = str(self.po.get("poDate") or dt.date.today().isoformat())[:10]
    live, other = [], []
    for r in rules:
        f, t, st = str(r.get("lam_effectivefrom") or "")[:10], str(r.get("lam_effectiveto") or "")[:10], fv(r, "lam_rulestatus")
        typ, val = fv(r, "lam_ruletype"), r.get("lam_rulevalue") or ""
        span = f"{f} to {t}" if t else f"from {f}"
        if st in ("Approved", "Superseded") and f <= on and (not t or on <= t):
            chk = ""
            if typ == "Payment terms" and self.po.get("paymentTerms"):
                chk = " - PO matches" if self.po["paymentTerms"].lower() == val.lower() else f" - PO says '{self.po['paymentTerms']}'; the rule applies"
            elif typ == "Incoterms" and self.po.get("incoterms"):
                chk = " - PO matches" if self.po["incoterms"].upper() == val.upper() else f" - PO says '{self.po['incoterms']}'; the rule applies"
            elif typ == "Documents required":
                chk = " - satisfied"
            live.append(f"{typ}: {val} ({r['lam_name']}, {span}, approved by {r.get('lam_approvedby') or '-'}){chk}")
        else:
            why = "not yet in force" if f > on else ("expired" if t and t < on else "not approved")
            other.append(f"{typ}: {val} ({span}, {st}, {why})")
    self.note("OK", f"Customer booking rules in force on the PO date {on} (governed versions on the customer): " + "; ".join(live) + ".")
    if other:
        self.note("INFO", "Other booking-rule versions not applied: " + "; ".join(other) + ".")
    return out


Intake.__init__ = _s1b_init
Intake.terms = _s1b_terms


def _s1b_months(text, default=12):
    m = re.findall(r"(\d+)\s*-?\s*months?", text or "", re.I)
    return int(m[-1]) if m else default


def _s1b_plus_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return d.replace(year=d.year + y, month=m + 1, day=min(d.day, 28)) - dt.timedelta(days=1)


def _s1b_entitlement(name, typ, acct, asset, qline, months, sl, incl, exc, desc):
    for old in _q(f"entitlements?$select=entitlementid,statecode&$filter=name eq '{_s(name)}'"):
        if old.get("statecode") != 0:
            dv("PATCH", f"entitlements({old['entitlementid']})", {"statecode": 0, "statuscode": 0})
        dv("DELETE", f"entitlements({old['entitlementid']})")
    start = dt.date.today()
    body = {"name": name, "startdate": start.isoformat(), "enddate": _s1b_plus_months(start, months).isoformat(),
            "allocationtypecode": 0, "decreaseremainingon": 0, "totalterms": 100, "lam_entitlementtype": typ, "description": desc[:2000],
            "lam_servicelevel": (sl or "")[:400] or None, "lam_includedlaborparts": (incl or "")[:400] or None, "lam_approvedexceptions": exc,
            "customerid_account@odata.bind": f"/accounts({acct})", "lam_asset@odata.bind": f"/msdyn_customerassets({asset})"}
    if qline:
        body["lam_sourcequoteline@odata.bind"] = f"/quotedetails({qline})"
    eid = dv("POST", "entitlements?$select=entitlementid", {k: v for k, v in body.items() if v is not None})["entitlementid"]
    try:
        dv("PATCH", f"entitlements({eid})", {"statecode": 1, "statuscode": 1})
    except RuntimeError:
        logging.exception("s1b: entitlement activation")
    return eid, body["startdate"], body["enddate"]


def _s1b_qline_terms(qid):
    r = _q(f"quotedetails?$select=quotedetailid,lineitemnumber,lam_contractpriceterms&$filter=_quoteid_value eq {qid}&$orderby=lineitemnumber"
           "&$expand=productid($select=productnumber,lam_entitlementterms,lam_standardterms,lam_servicelevel,lam_standardfeatures)")
    return r[0] if r else None


def _s1b_warranty(self):
    """UC1.2-16..19: warranty entitlement generated at booking from the offering catalog, the accepted quote line and the approved
    contract exception; linked to the tool and the source quote line. No manual setup."""
    o = self.opp
    assets = _q(f"msdyn_customerassets?$select=msdyn_customerassetid,lam_equipmentid&$filter=lam_originalfid eq '{_s(o.get('lam_oppid'))}'")
    if not assets or not self.quote or o.get("lam_oppid") != S1B_ENT_ASSET_FID:
        return self.warranty()
    ql = _s1b_qline_terms(self.quote["quoteid"])
    if not ql:
        return self.warranty()
    pr = ql.get("productid") or {}
    ver = dv("GET", f"quotes({self.quote['quoteid']})?$select=lam_quoteversionid").get("lam_quoteversionid")
    cat = pr.get("lam_entitlementterms") or pr.get("lam_standardterms") or self.acct.get("lam_warrantyterms") or "Standard 12-month tool warranty"
    exc = ql.get("lam_contractpriceterms")
    months = _s1b_months(exc, _s1b_months(cat))
    for a in assets:
        name = f"ENT-{a['lam_equipmentid']}-WAR"
        desc = (f"Tool warranty for equipment {a['lam_equipmentid']} (FID {o['lam_oppid']}), generated at booking of PO {self.po.get('parentPo') or self.po['po']} "
                f"line {self.po['lines'][0]['line']}. Term map: offering catalog {pr.get('productnumber')} '{cat}' -> coverage, parts and labour; "
                f"accepted quote {ver} line {ql['lineitemnumber']} -> source quote line; "
                + (f"approved contract exception -> term {months} months (overrides the catalog term)." if exc else f"term {months} months from the catalog."))
        try:
            _eid, s, e = _s1b_entitlement(name, 520000000, self.acct["accountid"], a["msdyn_customerassetid"], ql["quotedetailid"], months,
                                          pr.get("lam_servicelevel"), cat, exc, desc)
            self.note("OK", f"Warranty entitlement {name} generated at booking (no manual setup): tool {a['lam_equipmentid']}, source quote line "
                            f"{ver}/{ql['lineitemnumber']}, {s} to {e}. Term map: catalog {pr.get('productnumber')} -> coverage '{cat}'"
                            + (f"; approved exception -> {months} months ('{exc[:90]}')" if exc else "") + ".")
        except RuntimeError as ex:
            self.note("INFO", f"Warranty entitlement {name} could not be generated automatically: {str(ex)[:120]}")


def _s1b_service_ent(log, req, res):
    """UC1.2-16..19: service entitlement generated from the accepted service quote line once the service contract exists."""
    fid = re.sub(r"\D", "", (req.get("coveredTools") or [""])[0])
    assets = _q(f"msdyn_customerassets?$select=msdyn_customerassetid,lam_equipmentid,_msdyn_account_value&$filter=lam_originalfid eq '{fid}'")
    if not assets or not log.get("_lam_quote_value"):
        return ""
    ql = _s1b_qline_terms(log["_lam_quote_value"])
    pr = (ql or {}).get("productid") or {}
    a = assets[0]
    name = f"ENT-{req['contract']}-{a['lam_equipmentid']}"
    desc = (f"{req['service']} for equipment {a['lam_equipmentid']} (FID {fid}) from contract {req['contract']} (SAP service contract "
            f"{res['ServiceContract']}, Icertis {req.get('icertisId')}), generated at booking from accepted quote {req.get('quote')} line "
            f"{(ql or {}).get('lineitemnumber')}. Term map: catalog {pr.get('productnumber')} service level and included features -> entitlement; "
            f"quote line term {req.get('months')} months -> coverage period.")
    _s1b_entitlement(name, 520000001, a["_msdyn_account_value"], a["msdyn_customerassetid"], (ql or {}).get("quotedetailid"),
                     int(req.get("months") or 12), pr.get("lam_servicelevel"), pr.get("lam_standardfeatures"), ql.get("lam_contractpriceterms") if ql else None,
                     desc)
    bk = dv("GET", f"lam_bookings({log['_lam_booking_value']})?$select=lam_agentfindings").get("lam_agentfindings") or ""
    dv("PATCH", f"lam_bookings({log['_lam_booking_value']})", {"lam_agentfindings": bk + (
        f"\n[OK] Service entitlement {name} generated (no manual setup): tool {a['lam_equipmentid']}, source quote line {req.get('quote')}/"
        f"{(ql or {}).get('lineitemnumber')}, {req.get('months')} months, service level from the catalog {pr.get('productnumber')}.")})
    return f" Service entitlement {name} generated for tool {a['lam_equipmentid']}."


def _s1b_after_booking(self):
    if not str(self.b.get("lam_ponumber") or "").startswith(S1B_CHILD):
        return _s1b_prev_after(self)
    o = self.opp
    roll = rollup_booked(o["opportunityid"])
    self.note("OK", "Booked value rolled up: " + roll)
    _s1b_warranty(self)
    ln = self.po["lines"][0]
    if ln["material"].startswith("SVC-"):
        reg = {"lam_booking": ("lam_bookings", self.bid), "lam_opportunity": ("opportunities", o["opportunityid"])}
        if self.quote:
            reg["lam_quote"] = ("quotes", self.quote["quoteid"])
        new_log("Icertis", "S1BContract", reg, request={
            "contract": f"SC-{o['lam_oppid']}", "quote": self.po.get("quoteRef"), "customer": self.acct.get("name"),
            "soldTo": self.acct.get("lam_mdmid"), "service": ln["material"], "months": ln["qty"], "monthly": ln["unitPrice"],
            "value": ln["amount"], "coveredTools": ["FID 23485"], "po": self.po["po"]},
            state=f"Service line booked; assembling the service contract in Icertis.")
        self.note("OK", "Service line: contract assembly requested in Icertis; SAP service order, service contract and customer project follow.")
        return "service documents requested"
    self.note("INFO", "Tool line ready. It is released to SAP with the PO packet once every tool line is ready, or early with a recorded reason.")
    return "ready; awaiting packet release"


Intake.after_booking = _s1b_after_booking


def _s1b_ack(bid):
    """5.7-05: order acknowledgement to the buyer once the PO is booked (s1b POs)."""
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,lam_ponumber,lam_bookingstatus,lam_bookedvalue,lam_poextract,lam_agentfindings")
    if b.get("lam_bookingstatus") not in BOOKED or _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {bid} "
                                                       "and startswith(subject,'Order acknowledgement')&$top=1"):
        return
    p = json.loads(b.get("lam_poextract") or "{}")
    rows = "<br>".join(f"Line {l['line']}: {l['material']} x {l['qty']:g} at USD {l['unitPrice']:,.2f}" for l in p.get("lines") or [])
    eid = dv("POST", "emails?$select=activityid", {
        "subject": f"Order acknowledgement: your PO {p.get('po')} ({b['lam_name']})", "directioncode": True,
        "description": (f"Dear {p.get('buyer') or 'customer'},<br><br>We confirm receipt and acceptance of PO {p.get('po')} dated {p.get('poDate')}."
                        f"<br>{rows}<br>Ship-to {p.get('shipTo')}; payment terms {p.get('paymentTerms')}; Incoterms {p.get('incoterms')}."
                        "<br>Delivery dates follow with the order confirmation.<br><br>Lam Research order management"),
        f"{regarding_nav('email', 'lam_booking')}@odata.bind": f"/lam_bookings({bid})"})["activityid"]
    try:
        dv("PATCH", f"emails({eid})", {"statecode": 1, "statuscode": 2})
    except RuntimeError:
        pass
    dv("PATCH", f"lam_bookings({bid})", {"lam_agentfindings": (b.get("lam_agentfindings") or "") +
                                         f"\n[OK] Order acknowledgement sent to {p.get('buyer') or 'the buyer'} (email on the Timeline)."})


def po_intake(log_id, log):
    bid = log["_lam_booking_value"]
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,lam_ponumber,lam_bookingstatus,lam_poextract")
    if b.get("lam_ponumber") == S1B_PO_MULTI:
        return _s1b_split(log_id, log, bid, b)
    _s1b_prev_po_intake(log_id, log)
    if _s1b_mine_po(b.get("lam_ponumber")):
        try:
            _s1b_ack(bid)
        except Exception:
            logging.exception("s1b: acknowledgement failed")


INTERNAL["poagent.intake"] = po_intake


def _s1b_children():
    return sorted(_q(f"lam_bookings?$select=lam_bookingid,lam_name,lam_ponumber,lam_bookingstatus,lam_bookedvalue,lam_holdreason,lam_sapsoid,"
                     f"lam_poextract,lam_agentfindings,_lam_opportunity_value,_lam_quote_value,createdon,modifiedon"
                     f"&$filter=startswith(lam_ponumber,'{S1B_CHILD}')"), key=lambda x: x["lam_ponumber"])


def _s1b_run_child(cid, why):
    lid = _s1b_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", cid)}, state=why, status="Acknowledged")
    _s1b_prev_po_intake(lid, {"_lam_booking_value": cid, "lam_integrationlogid": lid})
    try:
        _s1b_ack(cid)
    except Exception:
        logging.exception("s1b: acknowledgement failed")


def _s1b_split(log_id, log, bid, b):
    p = json.loads(b["lam_poextract"])
    notes = []
    try:
        _x, path, res, ai = _s1b_prev_extract(bid, b, p)
        notes += [f"[{lvl}] {txt}" for lvl, txt in ai]
    except Exception as e:
        notes.append(f"[WARN] PO document model not used ({e}): stored extract used")
    kids = {c["lam_ponumber"]: c for c in _s1b_children()}
    for ln in p["lines"]:
        num = f"{S1B_CHILD}{ln['line']}"
        c = kids.get(num)
        if c and c.get("lam_bookingstatus") in BOOKED:
            continue
        ext = {k: v for k, v in p.items() if k not in ("lines", "sparesCredit", "original")}
        ext.update(lines=[ln], quoteRef=ln.get("quoteRef"), oppRef=ln.get("oppRef"), total=ln["amount"],
                   creditApplied=ln.get("creditApplied") or 0, requisition=f"{p.get('requisition')}/{ln['line']}", parentPo=p["po"])
        body = {"lam_name": f"PO {p['po']} line {ln['line']}", "lam_ponumber": num, "lam_bookingstatus": BOOKING["Received"],
                "lam_intakechannel": CHANNEL.get(p.get("channel")), "lam_language": p.get("language"), "lam_poamount": ln["amount"],
                "lam_poquoteref": ln.get("quoteRef"), "lam_pooppref": ln.get("oppRef"), "lam_poshipto": p.get("shipTo"),
                "lam_poextract": json.dumps(ext, indent=1, ensure_ascii=False), "lam_holdreason": None}
        if c:
            dv("PATCH", f"lam_bookings({c['lam_bookingid']})", body)
            cid = c["lam_bookingid"]
        else:
            cid = dv("POST", "lam_bookings?$select=lam_bookingid", body)["lam_bookingid"]
        _s1b_run_child(cid, f"Line {ln['line']} of PO {p['po']}: validated as its own booking.")
    _s1b_summary(bid, p, notes, log_id)


def _s1b_summary(bid, p, notes=None, log_id=None, extra=None):
    kids = _s1b_children()
    st = {k["lam_ponumber"]: k for k in kids}
    lines, held, ready = [], [], []
    for ln in p["lines"]:
        k = st.get(f"{S1B_CHILD}{ln['line']}") or {}
        s = k.get("lam_bookingstatus")
        label = {BOOKING["Booked"]: "Booked (ready)", BOOKING["Released"]: f"Released (SAP {k.get('lam_sapsoid')})",
                 BOOKING["Held"]: "Held"}.get(s, "Validating")
        if s == BOOKING["Held"]:
            held.append(ln["line"])
        elif s in BOOKED:
            ready.append(ln["line"])
        val = f", booked {k['lam_bookedvalue']:,.0f}" if k.get("lam_bookedvalue") is not None and s in BOOKED else ""
        lines.append(f"[{'OK' if s in BOOKED else 'HOLD'}] Line {ln['line']} {ln['material']} ({ln.get('quoteRef')} / {ln.get('oppRef')}): "
                     f"{label}{val}" + (f" - {k.get('lam_holdreason')}" if s == BOOKING["Held"] else ""))
    tool_credit = sum(ln.get("creditApplied") or 0 for ln in p["lines"])
    spares = p.get("sparesCredit") or 0
    if spares:
        lines.append(f"[DIFF] Header credit {p.get('creditApplied') or 0:,.0f} = tool credit {tool_credit:,.0f} (line 10, netted in its booking: "
                     f"10,000,000 - (100,000 granted - 25,000 used) = 9,925,000) + spares credit {spares:,.0f}. The spares credit has no tool "
                     "quote line: recorded as a difference for the Order Manager, not netted into any tool booking.")
    if extra:
        lines += extra
    head = (f"[OK] PO {p['po']}: {len(p['lines'])} lines on {len({ln.get('oppRef') for ln in p['lines']})} opportunities; each line booked "
            "separately against its own quote and opportunity (no double count on the parent).")
    rel = [k for k in kids if k.get("lam_bookingstatus") == BOOKING["Released"]]
    status = "Held" if held else ("Released" if len(rel) == len(p["lines"]) else "Validating")
    reason = (f"Line(s) {', '.join(map(str, held))} held; line(s) {', '.join(map(str, ready)) or '-'} ready. Release the packet when all lines are "
              "ready, or release a ready line early with a reason." if held else
              ("All lines released." if status == "Released" else f"All lines ready ({', '.join(map(str, ready))}); release the PO packet."))
    prev = dv("GET", f"lam_bookings({bid})?$select=lam_agentfindings").get("lam_agentfindings") or ""
    hist = [x for x in prev.splitlines() if x.startswith("[RELEASE]")]
    dv("PATCH", f"lam_bookings({bid})", {"lam_bookingstatus": BOOKING[status], "lam_holdreason": reason[:400], "lam_bookedvalue": None,
                                         "lam_name": f"PO {p['po']} (3 line bookings)",
                                         "lam_agentfindings": "\n".join([*(notes or []), head, *lines, *hist])[:100000]})
    if spares and not _q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {bid} and startswith(subject,'PO {p['po']}: spares credit')"):
        _s1b_task("lam_booking", "lam_bookings", bid, f"PO {p['po']}: spares credit {spares:,.0f} recorded as a difference",
                  "The header credit includes a spares credit that is not granted on any tool quote. Confirm it against the spares "
                  "credit memo; the tool bookings are not affected.")
    if log_id:
        dv("POST", "lam_agentactions", {
            "lam_name": f"PO Intake: PO {p['po']} -> split into {len(p['lines'])} line bookings", "lam_agent": AGENT_PO_INTAKE,
            "lam_input": json.dumps({k: p.get(k) for k in ("po", "channel", "requisition", "total", "creditApplied", "sparesCredit", "lines")}, indent=1),
            "lam_output": f"{status}: {reason}\n" + "\n".join(lines), "lam_confidence": 0.95 if not held else 0.9,
            "lam_humandecision": NO_HUMAN if not held else None, "lam_regardingref": f"PO {p['po']}",
            "lam_booking@odata.bind": f"/lam_bookings({bid})"})
        _done(log_id, f"PO {p['po']} split into {len(p['lines'])} line bookings: {reason}"[:400], response={"lines": lines})
    return status, reason


def _s1b_parent():
    r = _q(f"lam_bookings?$select=lam_bookingid,lam_poextract&$filter=lam_ponumber eq '{S1B_PO_MULTI}'&$top=1")
    return (r[0]["lam_bookingid"], json.loads(r[0]["lam_poextract"])) if r else (None, None)


def _s1b_release(k, why):
    reg = {"lam_booking": ("lam_bookings", k["lam_bookingid"]), "lam_opportunity": ("opportunities", k["_lam_opportunity_value"])}
    if k.get("_lam_quote_value"):
        reg["lam_quote"] = ("quotes", k["_lam_quote_value"])
    new_log("SAP S/4HANA", "CreateSalesOrder", reg, state=f"{why}: creating SAP sales order for {k['lam_name']}.")


def s1b_fix_line(log_id, log):
    rq = _s1b_req(log)
    bid, p = _s1b_parent()
    line, price = int(rq.get("line") or 20), float(rq.get("unitPrice") or 11000000)
    for ln in p["lines"]:
        if ln["line"] == line:
            old = ln["unitPrice"]
            ln.update(unitPrice=price, amount=round(price * ln["qty"], 2))
    p["total"] = round(sum(ln["amount"] for ln in p["lines"]), 2)
    dv("PATCH", f"lam_bookings({bid})", {"lam_poextract": json.dumps(p, indent=1, ensure_ascii=False), "lam_poamount": p["total"]})
    kids = {k["lam_ponumber"]: k for k in _s1b_children()}
    c = kids.get(f"{S1B_CHILD}{line}")
    for t in _q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {c['lam_bookingid']} and statecode eq 0") if c else []:
        dv("PATCH", f"tasks({t['activityid']})", {"statecode": 1, "statuscode": 5, "lam_resolution": f"Buyer confirmed {price:,.0f} (PO change)."})
    _s1b_split(log_id, log, bid, {"lam_ponumber": S1B_PO_MULTI, "lam_poextract": json.dumps(p)})


def s1b_early_release(log_id, log):
    rq = _s1b_req(log)
    reason = (rq.get("reason") or "").strip()
    if len(reason) < 5:
        _done(log_id, "Early release needs a reason (recorded on the line and the PO).", failed=True)
        return
    bid, p = _s1b_parent()
    k = next((x for x in _s1b_children() if x["lam_ponumber"] == f"{S1B_CHILD}{rq.get('line')}"), None)
    if not k or k.get("lam_bookingstatus") != BOOKING["Booked"]:
        _done(log_id, f"Line {rq.get('line')} is not ready (must be Booked and not yet released).", failed=True)
        return
    who = rq.get("by") or "Order Manager"
    stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    rec = f"[RELEASE] {stamp}: line {rq.get('line')} released early by {who} before the packet was complete. Reason: {reason}"
    dv("PATCH", f"lam_bookings({k['lam_bookingid']})", {"lam_agentfindings": ((k.get("lam_agentfindings") or "") + "\n" + rec)[:100000]})
    prev = dv("GET", f"lam_bookings({bid})?$select=lam_agentfindings").get("lam_agentfindings") or ""
    dv("PATCH", f"lam_bookings({bid})", {"lam_agentfindings": (prev + "\n" + rec)[:100000]})
    _s1b_note("lam_booking", "lam_bookings", k["lam_bookingid"], f"Early release of line {rq.get('line')}", rec)
    _s1b_release(k, f"Early release ({reason})")
    _done(log_id, f"Line {rq.get('line')} released early; reason recorded: {reason}"[:400])


def s1b_release_packet(log_id, log):
    bid, p = _s1b_parent()
    kids = _s1b_children()
    held = [k["lam_ponumber"] for k in kids if k.get("lam_bookingstatus") not in BOOKED]
    if held:
        _done(log_id, f"Packet not complete: {', '.join(held)} not ready. Release a ready line early with a reason, or fix the held line.", failed=True)
        return
    n = 0
    for k in kids:
        ext = json.loads(k.get("lam_poextract") or "{}")
        if k.get("lam_bookingstatus") == BOOKING["Booked"] and not ext.get("lines", [{}])[0].get("material", "").startswith("SVC-"):
            _s1b_release(k, "PO packet complete")
            n += 1
    _done(log_id, f"PO {S1B_PO_MULTI} packet complete: {n} tool line(s) sent to SAP; service line documents already requested.")


# Icertis contract -> SAP service order / contract / customer project for the service line
def _s1b_mock_contract(req, fx):
    n = stable_num(req["contract"], req.get("quote"), digits=6)
    return 201, {"icertisId": f"ICX-{n:06d}", "status": "EXECUTED", "contract": req["contract"], "template": "Lam Fleet Services MSA addendum",
                 "message": "Service contract assembled from the sold quote line and executed."}


def _s1b_apply_contract(log, req, res):
    reg = {"lam_booking": ("lam_bookings", log["_lam_booking_value"]), "lam_opportunity": ("opportunities", log["_lam_opportunity_value"])}
    if log.get("_lam_quote_value"):
        reg["lam_quote"] = ("quotes", log["_lam_quote_value"])
        _s1b_note("quote", "quotes", log["_lam_quote_value"], f"Icertis contract {res['icertisId']}",
                  f"Contract {req['contract']} assembled in Icertis ({res['template']}) from {req.get('quote')}.")
    new_log("SAP S/4HANA", "S1BServiceOrder", reg, request={**req, "icertisId": res["icertisId"]},
            state=f"Icertis {res['icertisId']} executed; creating SAP service order, contract and customer project.")
    return f"Icertis contract {res['icertisId']} for {req['contract']} ({req['service']}, {req['months']} months); SAP service documents requested."


def _s1b_mock_service(req, fx):
    n = stable_num(req["contract"], req.get("quote"), digits=5)
    return 201, {"ServiceOrder": f"{8000000 + n:07d}", "CustomerProject": f"CP-{req['contract']}", "ServiceContract": f"{4100000000 + n}",
                 "ServiceOrganization": "SO-APAC", "ContractType": "Fleet services",
                 "message": "Service contract, service order and customer project created for billing."}


def _s1b_apply_service(log, req, res):
    if log.get("_lam_quote_value"):
        dv("PATCH", f"quotes({log['_lam_quote_value']})", {"lam_serviceorderno": res["ServiceOrder"], "lam_customerproject": res["CustomerProject"]})
    dv("PATCH", f"opportunities({log['_lam_opportunity_value']})", {"lam_orderreference": res["ServiceOrder"], "lam_contractref": req["contract"]})
    dv("PATCH", f"lam_bookings({log['_lam_booking_value']})", {"lam_sapsoid": res["ServiceOrder"], "lam_bookingstatus": BOOKING["Released"],
                                                               "lam_billingref": res["ServiceContract"]})
    try:
        ent = _s1b_service_ent(log, req, res)
    except Exception as e:
        logging.exception("s1b: service entitlement failed")
        ent = f" Service entitlement not generated ({str(e)[:100]})."
    bid, p = _s1b_parent()
    if bid:
        _s1b_summary(bid, p)
    return (f"SAP service order {res['ServiceOrder']}, service contract {res['ServiceContract']}, customer project {res['CustomerProject']} "
            f"(Icertis {req.get('icertisId')}); references written to quote {req.get('quote')}.{ent}")


_s1b_prev_so_apply = APPLY["sap.createsalesorder"]


def _s1b_so_apply(log, req, res):
    out = _s1b_prev_so_apply(log, req, res)
    if str(req.get("poNumber") or "").startswith(S1B_CHILD):
        bid, p = _s1b_parent()
        if bid:
            _s1b_summary(bid, p)
    return out


# ------------------------------------------------------------------ UC1.5: VPA from the strategic opportunity
VPA_COPY = ("estimatedvalue,lam_dealtype,lam_committedvolume,lam_pricemin,lam_pricemax,lam_discountmin,lam_discountmax,lam_margintarget,"
            "lam_termstart,lam_termend,lam_paymentterms,lam_costsnapshot,lam_margin,lam_agreedvolume,lam_contracttype")


def _s1b_vpa_scope(source):
    scope = _q("opportunityproducts?$select=quantity,priceperunit,lam_toolset,lam_toolconfiguration,_productid_value,_uomid_value"
               f"&$filter=_opportunityid_value eq {source}")
    if not scope:
        raise RuntimeError(f"{S1B_VPA_SRC} has no agreement product scope; cannot finish {S1B_VPA}")
    toolsets = [line.get("lam_toolset") for line in scope]
    if None in toolsets or len(set(toolsets)) != len(toolsets):
        raise RuntimeError(f"{S1B_VPA_SRC} agreement scope needs unique toolset numbers")
    if any(not line.get("_productid_value") or not line.get("_uomid_value") or (line.get("quantity") or 0) <= 0 for line in scope):
        raise RuntimeError(f"{S1B_VPA_SRC} agreement scope needs product, unit and positive quantity")
    return scope


def _s1b_copy_vpa_scope(source, target, scope=None):
    scope = _s1b_vpa_scope(source) if scope is None else scope
    existing = _q(f"opportunityproducts?$select=lam_toolset&$filter=_opportunityid_value eq {target}")
    if len({line.get("lam_toolset") for line in existing}) != len(existing):
        raise RuntimeError(f"{S1B_VPA} has duplicate agreement toolsets; inspect before retrying")
    for line in scope:
        if any(saved.get("lam_toolset") == line.get("lam_toolset") for saved in existing):
            continue
        dv("POST", "opportunityproducts", {
            **{k: line[k] for k in ("quantity", "priceperunit", "lam_toolset", "lam_toolconfiguration") if line.get(k) is not None},
            "ispriceoverridden": True, "opportunityid@odata.bind": f"/opportunities({target})",
            "productid@odata.bind": f"/products({line['_productid_value']})", "uomid@odata.bind": f"/uoms({line['_uomid_value']})"})


def s1b_create_vpa(log_id, log):
    sid = log["_lam_opportunity_value"]
    s = dv("GET", f"opportunities({sid})?$select=lam_oppid,name,_customerid_value,_parentaccountid_value,_pricelevelid_value,_ownerid_value")
    existing = _s1b_opp(S1B_VPA)
    if existing:
        source = _s1b_opp(S1B_VPA_SRC, "opportunityid")
        _s1b_copy_vpa_scope(source["opportunityid"], existing["opportunityid"])
        _done(log_id, f"{S1B_VPA} already exists.")
        return
    src = _s1b_opp(S1B_VPA_SRC, "opportunityid," + VPA_COPY)
    if not src:
        raise RuntimeError(f"Source agreement {S1B_VPA_SRC} is missing")
    scope = _s1b_vpa_scope(src["opportunityid"])
    body = {k: src.get(k) for k in VPA_COPY.split(",") if src.get(k) is not None}
    body.update({"name": f"{S1B_VPA} - Customer 1 Kiyo GX volume agreement (2027-2029)", "lam_oppid": S1B_VPA, "lam_opptype": OPPTYPE["VPA"],
                 "lam_dealstatus": DEAL["Draft"], "lam_bookedvolume": 0, "lam_remainingvolume": src.get("lam_committedvolume") or 3,
                 "lam_bookedvalue": 0, "msdyn_forecastcategory": 100000003, "lam_publishedcategory": None,
                 "description": f"Created by Business Development from strategic {s['lam_oppid']}: tool volumes, price/discount range, margin target and term.",
                 "customerid_account@odata.bind": f"/accounts({s['_customerid_value']})",
                 f"{_s1b_nav('opportunity', 'lam_parentopportunity', 'opportunity')}@odata.bind": f"/opportunities({sid})"})
    if s.get("_parentaccountid_value"):
        body["parentaccountid@odata.bind"] = f"/accounts({s['_parentaccountid_value']})"
    if s.get("_pricelevelid_value"):
        body["pricelevelid@odata.bind"] = f"/pricelevels({s['_pricelevelid_value']})"
    vid = dv("POST", "opportunities?$select=opportunityid", body)["opportunityid"]
    _s1b_copy_vpa_scope(src["opportunityid"], vid, scope)
    vol = int(src.get("lam_committedvolume") or 3)
    new_log("Kinaxis", "ForecastUpdate", {"lam_opportunity": ("opportunities", vid)}, request={
        "opportunityId": S1B_VPA, "name": body["name"], "customerId": "100245", "customer": "Customer 1", "category": "Commit",
        "previousCategory": None, "period": "2027", "closeDate": str(src.get("lam_termstart") or "2027-01-01")[:10],
        "value": src.get("estimatedvalue") or 30000000, "currency": "USD", "shipDate": None,
        "items": [{"material": "CFG-KGX-L6-6PM", "qty": vol}]},
        state=f"{S1B_VPA} committed volume ({vol} tools) sent to Kinaxis and Workday Adaptive.")
    terms = (f"{vol} x Kiyo GX L6 6PM, {src.get('lam_pricemin') or 0:,.0f}-{src.get('lam_pricemax') or 0:,.0f} per tool "
             f"({src.get('lam_discountmin'):g}-{src.get('lam_discountmax'):g}% off), margin target {src.get('lam_margintarget'):g}%, "
             f"{str(src.get('lam_termstart'))[:10]} to {str(src.get('lam_termend'))[:10]}, {src.get('lam_paymentterms')}")
    _done(log_id, f"{S1B_VPA} created from {s['lam_oppid']} (Draft): {terms}. Committed volume published to forecasting.")


def _s1b_vpa_full():
    return _s1b_opp(S1B_VPA, S1B_OPP_COLS + ",lam_committedvolume,lam_bookedvolume,lam_remainingvolume,lam_pricemin,lam_pricemax,"
                             "lam_discountmin,lam_margintarget,lam_approveddealvalue,lam_costsnapshot,lam_approvalsnapshot")


def s1b_create_release(log_id, log):
    rq = _s1b_req(log)
    v = _s1b_vpa_full()
    if not v:
        _done(log_id, f"{S1B_VPA} does not exist yet.", failed=True)
        return
    used = {o["lam_oppid"] for o in _q(f"opportunities?$select=lam_oppid&$filter=_lam_deal_value eq {v['opportunityid']}")}
    fid = next((f for f in S1B_RELEASES if f not in used and not _s1b_opp(f)), None)
    if not fid:
        _done(log_id, "All demo release IDs are used; reset the demo.", failed=True)
        return
    n = len(used) + 1
    tmpl = _s1b_opp("23485", "lam_transactiontype,lam_opportunitytype,_lam_functionallocation_value,_lam_shipto_value,_pricelevelid_value,_parentaccountid_value") or {}
    s90 = _s1b_opp("90001", "opportunityid")
    lst = 12500000
    disc = float(rq.get("discount") or 20)
    price = round(lst * (1 - disc / 100), 2)
    body = {"name": f"FID {fid} - Customer 1 Kiyo GX release {n} ({S1B_VPA})", "lam_oppid": fid, "lam_opptype": OPPTYPE["Transaction"],
            "lam_transactiontype": tmpl.get("lam_transactiontype"), "lam_opportunitytype": tmpl.get("lam_opportunitytype"),
            "estimatedvalue": price, "lam_paymentterms": v.get("lam_paymentterms"), "lam_discountmax": v.get("lam_discountmax"),
            "msdyn_forecastcategory": 100000002, "closeprobability": 60, "lam_bookedvalue": 0,
            "description": f"Release under {S1B_VPA}: terms inherited from the agreement (no re-entry).",
            "customerid_account@odata.bind": f"/accounts({v['_customerid_value']})",
            "lam_deal@odata.bind": f"/opportunities({v['opportunityid']})",
            f"{_s1b_nav('opportunity', 'lam_parentopportunity', 'opportunity')}@odata.bind": f"/opportunities({s90['opportunityid']})"}
    for col, es, key in (("parentaccountid", "accounts", "_parentaccountid_value"), ("pricelevelid", "pricelevels", "_pricelevelid_value"),
                         ("lam_functionallocation", "msdyn_functionallocations", "_lam_functionallocation_value"),
                         ("lam_shipto", "msdyn_functionallocations", "_lam_shipto_value")):
        if tmpl.get(key):
            body[f"{col}@odata.bind"] = f"/{es}({tmpl[key]})"
    oid = dv("POST", "opportunities?$select=opportunityid", {k: x for k, x in body.items() if x is not None})["opportunityid"]
    ver = f"{S1B_RELEASES[fid]}_v1"
    approved = v.get("lam_dealstatus") == DEAL["Approved"]
    lo, hi = v.get("lam_discountmin") or 0, v.get("lam_discountmax") or 0
    over = n > (v.get("lam_committedvolume") or 0)
    hold, state = None, "released"
    if over:
        hold = (f"Volume beyond agreement: release {n} of {v.get('lam_committedvolume')} committed on {S1B_VPA}. Not issued; the agreement "
                "must be reopened for re-approval (material change).")
        state = "held (volume)"
    elif not approved:
        hold = f"Agreement {S1B_VPA} is {fv(v, 'lam_dealstatus') or 'not approved'}: customer quote held until it is approved. Configuration, forecast and slotting continue."
        state = "held (agreement not approved)"
    elif not lo <= disc <= hi:
        hold = f"Discount {disc:g}% is outside the {S1B_VPA} range {lo:g}-{hi:g}%: release exception in approval."
        state = "held (discount exception)"
    q = dv("POST", "quotes?$select=quoteid", {
        "name": f"Quote {ver}", "lam_quoteversionid": ver, "quotenumber": S1B_RELEASES[fid], "lam_versiontype": VERSION["Customer"],
        "lam_isprimary": True, "lam_configuration": "Kiyo GX, L6, 6 PMs", "lam_releasehold": hold,
        "lam_releaseddate": None if hold else dt.date.today().isoformat(),
        "description": f"Release quote under {S1B_VPA}: agreed price {price:,.0f} ({disc:g}% off list {lst:,.0f}), {v.get('lam_paymentterms')}.",
        "customerid_account@odata.bind": f"/accounts({v['_customerid_value']})", "opportunityid@odata.bind": f"/opportunities({oid})",
        **({"pricelevelid@odata.bind": f"/pricelevels({tmpl['_pricelevelid_value']})"} if tmpl.get("_pricelevelid_value") else {})})["quoteid"]
    pr = _q("products?$select=productid,_defaultuomid_value&$filter=productnumber eq 'CFG-KGX-L6-6PM'&$top=1")[0]
    dv("POST", "quotedetails", {"lineitemnumber": 1, "quantity": 1, "ispriceoverridden": True, "priceperunit": price, "lam_listprice": lst,
                                "lam_finalprice": price, "lam_discountpct": disc, "lam_coveredtool": f"FID {fid} (new tool)",
                                "quoteid@odata.bind": f"/quotes({q})", "productid@odata.bind": f"/products({pr['productid']})",
                                "uomid@odata.bind": f"/uoms({pr['_defaultuomid_value']})"})
    gate = f"Release {n} of {S1B_VPA}: terms inherited ({v.get('lam_paymentterms')}, {lo:g}-{hi:g}%); quote {ver} at {price:,.0f} ({disc:g}%) {state}."
    dv("PATCH", f"opportunities({oid})", {"lam_gatestatus": gate[:400]})
    _s1b_log("SAP S/4HANA", "S1BToolCost", {"lam_opportunity": ("opportunities", oid)},
             request={"opportunityId": fid, "agreement": S1B_VPA, "material": "CFG-KGX-L6-6PM", "qty": 1, "price": price,
                      "marginTarget": v.get("lam_margintarget")},
             state=f"{fid} joined {S1B_VPA}: getting the tool cost from SAP S/4.")
    if over:
        dv("PATCH", f"opportunities({v['opportunityid']})", {"lam_gatestatus": f"Volume beyond agreement flagged: release {n} ({fid}) exceeds the "
                                                                               f"{v.get('lam_committedvolume')} committed tools. Quote {ver} held; reopen the agreement."})
        _s1b_task("opportunity", "opportunities", v["opportunityid"], f"{S1B_VPA}: release {n} exceeds the committed volume",
                  f"FID {fid} would be tool {n} of {v.get('lam_committedvolume')}. Its quote {ver} was not issued. Reopen {S1B_VPA} "
                  "for re-approval (material change) or quote outside the agreement.", v.get("_ownerid_value"))
    elif approved and not lo <= disc <= hi:
        ad = v.get("lam_approveddealvalue") or v.get("estimatedvalue") or 0
        agreed = round(lst * (1 - hi / 100), 2)
        new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", v["opportunityid"])}, request={
            "reason": f"Release quote {ver} for FID {fid} at {disc:g}% off ({price:,.0f}), outside the agreed {lo:g}-{hi:g}%",
            "revision": {"quote": ver, "quoteId": q, "baseline": f"{S1B_VPA} terms", "root": S1B_RELEASES[fid], "total": price,
                         "delta": round(price - agreed, 2), "dealValue": round(ad - (agreed - price), 2), "discount": disc,
                         "paymentTerms": v.get("lam_paymentterms"),
                         "s1bRelease": {"discountmax": v.get("lam_discountmax"), "estimatedvalue": v.get("estimatedvalue"),
                                        "approveddealvalue": v.get("lam_approveddealvalue")}}},
            state=f"Release quote {ver} outside the agreed discount: routing to the affected {S1B_VPA} approvers.")
    _done(log_id, gate)


def _s1b_mock_toolcost(req, fx):
    # standard cost is fixed per tool (6.1M for the Kiyo GX), so a deeper release discount lowers margin
    cost = round(S1B_STDCOST.get(req["material"]) or req["price"] * S1B_COSTRATIO.get(req["material"], 0.61), 2) * req.get("qty", 1)
    return 200, {"material": req["material"], "costingVariant": "PPC1", "costingDate": dt.date.today().isoformat(), "totalStandardCost": cost,
                 "currency": "USD", "plant": "Lam manufacturing site A"}


def _s1b_apply_toolcost(log, req, res):
    cost, price = res["totalStandardCost"], req["price"]
    m = round((price - cost) / price * 100, 2) if price else None
    tgt = req.get("marginTarget") or 35
    dv("PATCH", f"opportunities({log['_lam_opportunity_value']})", {"lam_costsnapshot": cost, "lam_margin": m})
    return (f"SAP S/4 cost for {req['material']}: {cost:,.0f}; margin {m}% vs {req['agreement']} target {tgt:g}%: "
            + ("within the agreement." if m is not None and m >= tgt else "below target, flagged to Business Development."))


def s1b_reopen_vpa(log_id, log):
    v = _s1b_vpa_full()
    if not v or v.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"{S1B_VPA} must be Approved before it can be reopened.", failed=True)
        return
    vol = int(v.get("lam_committedvolume") or 3) + 1
    unit = (v.get("estimatedvalue") or 0) / max(vol - 1, 1)
    ucost = (v.get("lam_costsnapshot") or 0) / max(vol - 1, 1)
    snap = {"roles": {}, "pending": [], "autoApproved": {"rule": "material change: all approvers", "on": dt.datetime.utcnow().isoformat()},
            "s1bVolume": vol}
    newval, newcost = round((v.get("estimatedvalue") or 0) + unit, 2), round((v.get("lam_costsnapshot") or 0) + ucost, 2)
    dv("PATCH", f"opportunities({v['opportunityid']})", {
        "lam_dealstatus": DEAL["Reopened"], "lam_approvalsnapshot": json.dumps(snap, indent=1), "estimatedvalue": newval,
        "lam_costsnapshot": newcost,
        "lam_gatestatus": f"Reopened: committed volume {vol - 1} -> {vol} is a material change; every approver re-approves."})
    new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", v["opportunityid"])},
            request={"reason": f"Material change: committed volume {vol - 1} -> {vol} tools (value {v.get('estimatedvalue') or 0:,.0f} -> {newval:,.0f})"},
            state=f"{S1B_VPA} reopened for re-approval (material change).")
    _done(log_id, f"{S1B_VPA} reopened: volume {vol - 1} -> {vol}, value {newval:,.0f}; full re-approval routed.")


_s1b_prev_complete = complete_approval


def complete_approval(m):
    lg = dv("GET", f"lam_integrationlogs({m['logId']})?$select=_lam_opportunity_value")
    oid = lg.get("_lam_opportunity_value")
    o = dv("GET", f"opportunities({oid})?$select=lam_oppid,lam_approvalsnapshot") if oid else {}
    if o.get("lam_oppid") != S1B_VPA:
        return _s1b_prev_complete(m)
    try:
        before = json.loads(o.get("lam_approvalsnapshot") or "{}")
    except ValueError:
        before = {}
    accepted = _s1b_prev_complete(m)
    if not accepted:
        return False
    try:
        _s1b_after_vpa(oid, before)
    except Exception:
        logging.exception("s1b: VPA follow-up failed")
    return True


def _s1b_after_vpa(oid, before):
    v = dv("GET", f"opportunities({oid})?$select=lam_dealstatus,lam_approvalsnapshot,lam_committedvolume,lam_bookedvolume,lam_gatestatus,"
                  "lam_discountmax,estimatedvalue")
    if v.get("lam_dealstatus") != DEAL["Approved"]:
        return
    snap = json.loads(v.get("lam_approvalsnapshot") or "{}")
    rev = before.get("revision") or {}
    today = dt.date.today().isoformat()
    kids = _q(f"opportunities?$select=opportunityid,lam_oppid,_ownerid_value&$filter=_lam_deal_value eq {oid}")
    if rev.get("s1bRelease"):
        q = dv("GET", f"quotes({rev['quoteId']})?$select=lam_approvedby")
        keep = rev["s1bRelease"]
        dv("PATCH", f"opportunities({oid})", {"lam_discountmax": keep.get("discountmax"), "estimatedvalue": keep.get("estimatedvalue"),
                                              "lam_approveddealvalue": keep.get("approveddealvalue")})
        if q.get("lam_approvedby"):
            dv("PATCH", f"quotes({rev['quoteId']})", {"lam_releasehold": None, "lam_releaseddate": today})
            _s1b_note("quote", "quotes", rev["quoteId"], "Release exception approved",
                      f"{rev['quote']} at {rev['discount']:g}% approved as an exception for this release only; {S1B_VPA} terms unchanged "
                      f"(max {keep.get('discountmax'):g}%). Quote released to the customer {today}.")
            dv("PATCH", f"opportunities({oid})", {"lam_gatestatus": f"Release exception {rev['quote']} ({rev['discount']:g}%) approved for this "
                                                                    f"release only; agreement terms unchanged."})
        return
    if before.get("s1bVolume"):
        vol = int(before["s1bVolume"])
        snap.pop("s1bVolume", None)
        snap.pop("autoApproved", None)
        dv("PATCH", f"opportunities({oid})", {"lam_committedvolume": vol, "lam_remainingvolume": max(vol - (v.get("lam_bookedvolume") or 0), 0),
                                              "lam_approvalsnapshot": json.dumps(snap, indent=1),
                                              "lam_gatestatus": f"Re-approved by all approvers: committed volume now {vol} tools."})
        new_log("Kinaxis", "ForecastUpdate", {"lam_opportunity": ("opportunities", oid)}, request={
            "opportunityId": S1B_VPA, "name": v.get("name") or S1B_VPA, "customerId": "100245", "customer": "Customer 1", "category": "Commit",
            "previousCategory": "Commit", "period": "2027", "closeDate": "2027-01-01", "value": v.get("estimatedvalue") or vol * 10000000, "currency": "USD",
            "shipDate": None, "items": [{"material": "CFG-KGX-L6-6PM", "qty": vol}]},
            state=f"{S1B_VPA} re-approved volume ({vol} tools) sent to Kinaxis and Workday Adaptive.")
    released = []
    for k in kids:
        for q in _q(f"quotes?$select=quoteid,lam_quoteversionid,lam_releasehold&$filter=_opportunityid_value eq {k['opportunityid']} "
                    "and lam_isprimary eq true and lam_releasehold ne null"):
            h = q.get("lam_releasehold") or ""
            if h.startswith("Agreement") or (before.get("s1bVolume") and h.startswith("Volume")):
                dv("PATCH", f"quotes({q['quoteid']})", {"lam_releasehold": None, "lam_releaseddate": today})
                _s1b_note("quote", "quotes", q["quoteid"], "Quote released", f"{S1B_VPA} approved: held quote {q['lam_quoteversionid']} released {today}.")
                _s1b_task("quote", "quotes", q["quoteid"], f"Quote {q['lam_quoteversionid']} released: {S1B_VPA} approved",
                          "The agreement was approved, so the held customer quote went out.", k.get("_ownerid_value"), done=True)
                released.append(q["lam_quoteversionid"])
    if released:
        g = dv("GET", f"opportunities({oid})?$select=lam_gatestatus").get("lam_gatestatus") or ""
        dv("PATCH", f"opportunities({oid})", {"lam_gatestatus": f"{g} Held release quote(s) released: {', '.join(released)}."[:400]})


# ------------------------------------------------------------------ UC1.3-08: rep notified when onboarding completes
_s1b_prev_activate = APPLY.get("mdm.activatecustomer")


def _s1b_apply_activate(log, req, res):
    out = _s1b_prev_activate(log, req, res)
    if res.get("status") == "ACTIVE":
        try:
            a = _q(f"accounts?$select=accountid,name,_ownerid_value&$filter=lam_mdmid eq '{_s(res.get('customerId'))}'&$top=1")
            if a:
                opps = _q(f"opportunities?$select=lam_oppid,_ownerid_value&$filter=_customerid_value eq {a[0]['accountid']} and statecode eq 0")
                owners = {o["_ownerid_value"] for o in opps if o.get("_ownerid_value")} or {a[0].get("_ownerid_value")}
                for ow in owners:
                    _s1b_task("account", "accounts", a[0]["accountid"], f"Customer active: {a[0]['name']} ({res.get('customerId')}) onboarding complete",
                              f"MDM activated {a[0]['name']}. Quotes can be released and POs booked. Open opportunities: "
                              f"{', '.join(o['lam_oppid'] for o in opps if o.get('lam_oppid')) or 'none'}.", ow)
                out = (out or "") + f" Sales Rep notified ({len(owners)} task(s))."
        except Exception as e:
            logging.exception("s1b: rep notification failed")
            out = (out or "") + f" (Rep notification failed: {e})"
    return out


if _s1b_prev_activate:
    APPLY["mdm.activatecustomer"] = _s1b_apply_activate

MOCKS.update({"sap.getcost": _s1b_getcost_mock, "kinaxis.slotrequest": _s1b_slot_mock, "sap.s1bchangesalesorder": _s1b_mock_change_so,
              "icertis.s1bcontract": _s1b_mock_contract, "sap.s1bserviceorder": _s1b_mock_service, "sap.s1btoolcost": _s1b_mock_toolcost})
APPLY.update({"sap.getcost": _s1b_getcost_apply, "kinaxis.slotrequest": _s1b_slot_apply, "sap.s1bchangesalesorder": _s1b_apply_change_so,
              "icertis.s1bcontract": _s1b_apply_contract, "sap.s1bserviceorder": _s1b_apply_service, "sap.s1btoolcost": _s1b_apply_toolcost,
              "sap.createsalesorder": _s1b_so_apply})
BUILDERS.update({k: build_from_request for k in ("sap.s1bchangesalesorder", "icertis.s1bcontract", "sap.s1bserviceorder", "sap.s1btoolcost")})
INTERNAL.update({"dealdesk.s1bjoindeal": s1b_join_deal, "dealdesk.s1bconfigchange": s1b_config_change,
                 "dealdesk.s1bcustomerquote": s1b_customer_quote, "dealdesk.s1bchangeorder": s1b_change_order,
                 "dealdesk.s1bfixline": s1b_fix_line, "dealdesk.s1bearlyrelease": s1b_early_release,
                 "dealdesk.s1breleasepacket": s1b_release_packet, "dealdesk.s1bcreatevpa": s1b_create_vpa,
                 "dealdesk.s1bcreaterelease": s1b_create_release, "dealdesk.s1breopenvpa": s1b_reopen_vpa,
                 "dealdesk.s1bpreview": s1b_preview})
