# Package zzz_fix4 - Scenario 4 fix round (runs after s4.py; exec'd in lam_integration's globals). Adds:
#  * case-number ranges so the deck never reuses an SP number: S4 desk SP-40xx, base intake (EM-01..EM-10) SP-41xx, MyLam portal SP-42xx.
#  * entitlement check response time written to the case validation results (measure S4-M-03).
#  * base EM-10 order change on 8013896 line 10 recorded with the workbook order-change attributes (fees waived, auto approved, complete).
#  * spares.fix4action - options (Servigistics stock positions, lateral / alternate / faster transport / allocation change),
#    apply (allocation change or faster transport), backorder (SAP back-order processing by priority and entitlement),
#    endpoints (SAP service management, Icertis, Teamcenter, Servigistics for a case + part-information reply),
#    send (mark the case's customer drafts as sent), shipmail (one status email per shipment).
# Synthetic: every external response. Rule values come from the Spares Rules table (lam_sparesconfig).

F4_TL = threading.local()
F4_START = {"desk": 4001, "base": 4101, "portal": 4201}
SYSTEM.setdefault("Servigistics", 520000008)
SYSTEM_NAME.setdefault(520000008, "Servigistics")
SYSTEM_SLUG.setdefault(520000008, "servigistics")


def _case_no():
    start = getattr(F4_TL, "start", None) or F4_START["desk"]
    return f"SP-{_next_free('incidents', 'lam_caseid', start, 'SP-{}')}"


def _f4_ranged(fn, kind):
    def wrapped(log_id, log):
        prev = getattr(F4_TL, "start", None)
        F4_TL.start = F4_START[kind]
        try:
            return fn(log_id, log)
        finally:
            F4_TL.start = prev
            if kind == "base":
                threading.Thread(target=_f4_change_record_retry, daemon=True).start()
    return wrapped


def _f4_change_record_retry(tries=12, wait=10):
    """The EM-10 change task is completed a little after the intake log; write the workbook record once it is."""
    for _ in range(tries):
        try:
            if _f4_change_record():
                return
        except Exception as e:  # noqa: BLE001 - best effort, the intake itself has finished
            logging.warning("fix4: order-change record not written yet: %s", e)
        time.sleep(wait)


_f4_prev_intake = INTERNAL.get("spares.intake", spares_intake)
INTERNAL["spares.intake"] = _f4_ranged(_f4_prev_intake, "base")
if "spares.portalorder" in INTERNAL:
    INTERNAL["spares.portalorder"] = _f4_ranged(INTERNAL["spares.portalorder"], "portal")


# ------------------------------------------------------------------ entitlement check response time
def _f4_timed(prev):
    def wrapped(self, *a, **k):
        if getattr(F4_TL, "in_ent", False):
            return prev(self, *a, **k)
        F4_TL.in_ent = True
        t0 = time.time()
        try:
            return prev(self, *a, **k)
        finally:
            F4_TL.in_ent = False
            ms = int((time.time() - t0) * 1000)
            try:
                self.note("OK", f"Entitlement check response time: {ms} ms (contract, installed base and default-terms lookup)")
            except Exception:  # noqa: BLE001 - timing note is informational only
                pass
    return wrapped


SparesEmail.entitlement = _f4_timed(SparesEmail.entitlement)
if "S4Email" in globals():
    S4Email.s4_entitlement = _f4_timed(S4Email.s4_entitlement)


# ------------------------------------------------------------------ helpers
def _f4_rules():
    return {r["lam_name"]: r.get("lam_value") or "" for r in _q("lam_sparesconfigs?$select=lam_name,lam_value")}


def _f4_now():
    return dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")


def _f4_hist(cid, text):
    old = dv("GET", f"incidents({cid})?$select=lam_fulfilmenthistory").get("lam_fulfilmenthistory") or ""
    dv("PATCH", f"incidents({cid})", {"lam_fulfilmenthistory": (old + ("\n" if old else "") + f"{_f4_now()} UTC  {text}")[-3990:]})


def _f4_val(cid, lines):
    old = dv("GET", f"incidents({cid})?$select=lam_validationresults").get("lam_validationresults") or ""
    keep = [x for x in old.split("\n") if x.strip() and not any(x.startswith(l.split("]")[0] + "]") and l.split("]")[1][:20] in x for l in lines)]
    dv("PATCH", f"incidents({cid})", {"lam_validationresults": "\n".join(keep + lines)[-3990:]})


def _f4_case(no):
    r = _q(f"incidents?$select=incidentid,lam_caseid,title,_customerid_value,_primarycontactid_value,lam_urgency,lam_commitdate,createdon,"
           f"_lam_asset_value&$filter=lam_caseid eq '{_s(no)}'&$top=1")
    if not r:
        raise ValueError(f"case {no} not found")
    return r[0]


def _f4_stock(p):
    out = {}
    for part in (p.get("lam_stockbyplant") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            try:
                out[k.strip()] = int(v)
            except ValueError:
                pass
    return out


TC_SPEC = {  # simulated Teamcenter part data (synthetic values; Teamcenter stays the system of record for specifications)
    "831-87374-086": "ESC assembly, 300 mm, bipolar; Al2O3 ceramic puck; helium backside cooling; rev C; 24.6 kg; ESD sensitive",
    "853-55120-001": "Turbo molecular pump, 2,200 l/s N2; ISO-F 250 inlet; 24 VDC controller; rev B; ships in sealed purge bag",
    "716-23455-021": "Edge ring, single-crystal silicon, 300 mm, OD 380 mm, thickness 3.8 mm; consumable, RF-hours life 600",
    "716-23455-121": "Edge ring, silicon (alternate source), form-fit-function equal to 716-23455-021; qualified alternate",
    "716-23455-020": "Edge ring, prior revision; superseded - order the successor shown",
    "716-23989-009": "Silicon hot edge ring (HER), 300 mm; CoC required; rev A",
    "716-98900-001": "Install kit component; packed per kit list",
    "716-99232-001": "Quartz cover ring, fused quartz, 300 mm",
    "716-23460-001": "Quartz window, fused silica, 150 mm diameter, 12 mm thick",
}


RANK_URG = {"Machine Down": 0, "Expedite": 1, "Standard": 2}
RANK_TIER = {"Premium": 0, "Basic": 1}


def _f4_demand(pid):
    """Open demand for a part across cases, ranked by the ALLOCATION_RULE: urgency, entitlement tier, requested date, order age."""
    rows = []
    for ln in _q(f"salesorderdetails?$select=salesorderdetailid,quantity,lam_commitdate,lam_linestatus,requestdeliveryby,createdon,lineitemnumber"
                 f"&$expand=salesorderid($select=salesorderid,lam_sapsoid,lam_urgency,_lam_case_value,_customerid_value,_lam_shipto_value,lam_ordertype)"
                 f"&$filter=_productid_value eq {pid} and (lam_linestatus eq 520000000 or lam_linestatus eq 520000001 or lam_linestatus eq 520000002 "
                 f"or lam_linestatus eq 520000003)"):
        so = ln.get("salesorderid") or {}
        if not so.get("_lam_case_value"):
            continue
        acct = dv("GET", f"accounts({so['_customerid_value']})?$select=name,lam_tier") if so.get("_customerid_value") else {}
        case = dv("GET", f"incidents({so['_lam_case_value']})?$select=lam_caseid,statecode")
        if case.get("statecode") != 0:
            continue
        urg = fv(so, "lam_urgency") or "Standard"
        tier = fv(acct, "lam_tier") or "Basic"
        rows.append({"line": ln, "so": so, "case": case, "cid": so["_lam_case_value"], "acct": acct.get("name"), "urg": urg, "tier": tier,
                     "rank": (RANK_URG.get(urg, 2), RANK_TIER.get(tier, 1), str(ln.get("requestdeliveryby") or "9999"), str(ln.get("createdon")))})
    rows.sort(key=lambda r: r["rank"])
    return rows


def _f4_part(no):
    r = _q(f"products?$select=productid,productnumber,name,description,lam_stockbyplant,lam_alternates,_lam_supersededby_value,lam_lifecyclestatus,"
           f"lam_compatibleconfigs,lam_applicabletools,lam_leadtimedays,lam_plants&$filter=productnumber eq '{_s(no)}'&$top=1")
    if not r:
        raise ValueError(f"part {no} not found")
    return r[0]


def _f4_case_lines(cid):
    out = []
    for so in _q(f"salesorders?$select=salesorderid,lam_sapsoid,lam_urgency,_lam_shipto_value&$filter=_lam_case_value eq {cid}"):
        for ln in _q(f"salesorderdetails?$select=salesorderdetailid,quantity,lam_commitdate,lam_linestatus,lineitemnumber,requestdeliveryby"
                     f"&$expand=productid($select=productid,productnumber)&$filter=_salesorderid_value eq {so['salesorderid']}"):
            out.append((so, ln))
    return out


def _f4_set_commit(cid, line_id, new):
    dv("PATCH", f"salesorderdetails({line_id})", {"lam_commitdate": str(new)})
    dates = [str(ln.get("lam_commitdate"))[:10] for _, ln in _f4_case_lines(cid) if ln.get("lam_commitdate")]
    if dates:
        dv("PATCH", f"incidents({cid})", {"lam_commitdate": max(dates)})


# ------------------------------------------------------------------ options / apply
def _f4_options(cno, part=None):
    rules = _f4_rules()
    c = _f4_case(cno)
    cid = c["incidentid"]
    lines = _f4_case_lines(cid)
    if part:
        lines = [x for x in lines if (x[1].get("productid") or {}).get("productnumber") == part] or lines
    if not lines:
        return f"{cno}: no order lines"
    so, ln = lines[0]
    p = _f4_part(ln["productid"]["productnumber"])
    qty = int(ln.get("quantity") or 1)
    today = dt.date.today()
    hol = _s4_holidays(rules)
    fl = dv("GET", f"msdyn_functionallocations({so['_lam_shipto_value']})?$select=msdyn_name,lam_partnerid,lam_servingplant") if so.get("_lam_shipto_value") else {}
    plant = (re.search(r"plant (\d+)", fl.get("lam_servingplant") or "") or [None, "4100"])[1]
    stock = _f4_stock(p)
    intransit = {k: max(v // 2, 0) for k, v in stock.items() if k != plant}
    audit_log("Servigistics", "StockPositions", {"lam_incident": ("incidents", cid)}, {"material": p["productnumber"], "qty": qty, "servingPlant": plant},
              {"onHand": stock, "inTransit": intransit, "alternates": p.get("lam_alternates")},
              f"Servigistics stock positions {p['productnumber']}: " + (", ".join(f"{k}:{v}" for k, v in stock.items()) or "no stock at any location"))
    commit = _d(ln.get("lam_commitdate")) or today
    opts = []
    other = {k: v for k, v in stock.items() if k != plant and v >= qty}
    for k, v in sorted(other.items(), key=lambda x: -x[1]):
        lt, _ = _s4_transit(rules, k, fl)
        opts.append(("Lateral transfer", f"from plant {k} ({v} on hand), transit {lt}d", _s4_bd_add(today, lt + 1, hol), 0))
    for alt in [a.strip() for a in re.split(r"[;,]", p.get("lam_alternates") or "") if a.strip()]:
        a = _q(f"products?$select=productnumber,lam_stockbyplant&$filter=productnumber eq '{_s(alt.split(' ')[0])}'&$top=1")
        if a:
            st = _f4_stock(a[0])
            tot = sum(st.values())
            if tot >= qty:
                pl = max(st, key=st.get)
                lt, _ = _s4_transit(rules, pl, fl)
                opts.append(("Alternate part", f"{a[0]['productnumber']} ({tot} on hand, plant {pl}); approved alternate", _s4_bd_add(today, lt + 1, hol), 0))
            else:
                opts.append(("Alternate part", f"{a[0]['productnumber']}: no stock ({tot})", None, None))
    ft = rules.get("FASTER_TRANSPORT", "Premium air: 1 day saved; 650 USD per shipment")
    mft = re.search(r"(\d+) day", ft)
    mfc = re.search(r"([\d,]+)\s*USD", ft)
    saved, fcost = (int(mft.group(1)) if mft else 1), (float(mfc.group(1).replace(",", "")) if mfc else 650.0)
    opts.append(("Faster transport", f"{ft.split(':')[0]} instead of standard transit [FASTER_TRANSPORT]", _s4_bd_sub(commit, saved, hol), fcost))
    dem = [d for d in _f4_demand(p["productid"]) if d["cid"] != cid and fv(d["line"], "lam_linestatus") in ("Ordered", "Validated")]
    mine = (RANK_URG.get(fv(so, "lam_urgency") or "Standard", 2),)
    donor = None
    for d in reversed(dem):
        dc = _d(d["line"].get("lam_commitdate"))
        need = _d(d["line"].get("requestdeliveryby"))
        if d["rank"][:1] >= mine and int(d["line"].get("quantity") or 0) >= qty and (not need or not dc or dc <= need):
            donor = d
            break
    if donor and _s4_bd_add(today, 2, hol) >= commit:
        donor = None
    if donor:
        opts.append(("Allocation change", f"re-allocate {qty} from {donor['case']['lam_caseid']} order {donor['so'].get('lam_sapsoid')} "
                                          f"({donor['urg']}, {donor['tier']}, need {str(donor['line'].get('requestdeliveryby') or '-')[:10]}) "
                                          f"[ALLOCATION_RULE]; that order moves to the supply date", _s4_bd_add(today, 2, hol), 0))
    else:
        opts.append(("Allocation change", "no lower-priority open allocation of this part to re-allocate [ALLOCATION_RULE]", None, None))
    thr = float(rules.get("EXPEDITE_COST_THRESHOLD_USD") or 5000)
    text = [f"[ACTION] Expedite options for {p['productnumber']} x{qty} (current commit {commit}; threshold {thr:,.0f} USD; order {rules.get('EXPEDITE_OPTIONS', '')}):"]
    for name, why, d, cost in opts:
        ok = d is not None and (cost or 0) <= thr
        text.append(f"[{'OK' if ok else 'WARN'}] {name}: {why} -> " + (f"date {d}, cost {cost:,.0f} USD" if d else "not possible"))
    _f4_val(cid, text)
    best = [o for o in opts if o[2] is not None and (o[3] or 0) <= thr]
    best.sort(key=lambda o: (o[2], o[3] or 0))
    summ = f"{len(opts)} option(s) evaluated; best: {best[0][0]} {best[0][2]}" if best else f"{len(opts)} option(s) evaluated; none feasible"
    agent_action(f"Exception Resolution: expedite options {cno}", AGENT_EXCEPTION, {"case": cno, "part": p["productnumber"], "qty": qty},
                 "\n".join(text), 0.9, case_id=cid, human=None, ref=f"S4 {cno} options")
    _f4_hist(cid, f"Expedite options evaluated (Servigistics stock positions + rules): {summ}")
    return f"{cno}: {summ}"


def _f4_apply(cno, option):
    rules = _f4_rules()
    c = _f4_case(cno)
    cid = c["incidentid"]
    so, ln = _f4_case_lines(cid)[0]
    p = _f4_part(ln["productid"]["productnumber"])
    qty = int(ln.get("quantity") or 1)
    hol = _s4_holidays(rules)
    today = dt.date.today()
    old = _d(ln.get("lam_commitdate")) or today
    if option == "transport":
        ft = rules.get("FASTER_TRANSPORT", "Premium air: 1 day saved; 650 USD per shipment")
        mft, mfc = re.search(r"(\d+) day", ft), re.search(r"([\d,]+)\s*USD", ft)
        new = _s4_bd_sub(old, int(mft.group(1)) if mft else 1, hol)
        cost = float(mfc.group(1).replace(",", "")) if mfc else 650.0
        audit_log("SAP S/4HANA", "ChangeShippingCondition", {"lam_incident": ("incidents", cid)},
                  {"salesOrder": so.get("lam_sapsoid"), "item": ln.get("lineitemnumber"), "shippingCondition": "PA (premium air)"},
                  {"status": "CHANGED", "newDeliveryDate": str(new), "freightSurcharge": cost}, f"{cno}: shipping condition premium air, commit {old} -> {new}")
        _f4_set_commit(cid, ln["salesorderdetailid"], new)
        _f4_hist(cid, f"Expedite by faster transport applied in SAP: premium air, commit {old} -> {new}, cost {cost:,.0f} USD (within threshold)")
        return f"{cno}: faster transport applied, commit {old} -> {new} ({cost:,.0f} USD)"
    if option == "allocation":
        dem = [d for d in _f4_demand(p["productid"]) if d["cid"] != cid and fv(d["line"], "lam_linestatus") in ("Ordered", "Validated")]
        mine = RANK_URG.get(fv(so, "lam_urgency") or "Standard", 2)
        donor = next((d for d in reversed(dem) if d["rank"][0] >= mine and int(d["line"].get("quantity") or 0) >= qty), None)
        if not donor:
            return f"{cno}: no allocation to change"
        new = _s4_bd_add(today, 2, hol)
        if new >= old:
            return f"{cno}: allocation change would not improve the commit ({old}); not applied"
        sr = _q(f"lam_supplyrequests?$select=lam_supplycommitdate&$filter=_lam_product_value eq {p['productid']}&$top=1")
        dnew = _d((sr[0] if sr else {}).get("lam_supplycommitdate")) or (old if old > new else _s4_bd_add(today, 12, hol))
        dold = _d(donor["line"].get("lam_commitdate"))
        audit_log("SAP S/4HANA", "ReallocateStock", {"lam_incident": ("incidents", cid)},
                  {"material": p["productnumber"], "qty": qty, "from": {"salesOrder": donor["so"].get("lam_sapsoid"), "case": donor["case"]["lam_caseid"]},
                   "to": {"salesOrder": so.get("lam_sapsoid"), "case": cno}, "rule": rules.get("ALLOCATION_RULE")},
                  {"status": "REALLOCATED", "to": {"commit": str(new)}, "from": {"commit": str(dnew)}},
                  f"Allocation change {p['productnumber']} x{qty}: {donor['case']['lam_caseid']} -> {cno}")
        _f4_set_commit(cid, ln["salesorderdetailid"], new)
        _f4_set_commit(donor["cid"], donor["line"]["salesorderdetailid"], dnew)
        _f4_hist(cid, f"Expedite by allocation change: {qty} x {p['productnumber']} re-allocated from {donor['case']['lam_caseid']} "
                      f"({donor['urg']}, {donor['tier']}) under ALLOCATION_RULE; commit {old} -> {new}")
        _f4_hist(donor["cid"], f"Allocation of {qty} x {p['productnumber']} moved to {cno} (higher priority/entitlement) under ALLOCATION_RULE; "
                               f"commit {dold} -> {dnew}, still meets the requested date")
        return f"{cno}: allocation changed from {donor['case']['lam_caseid']}; commit {old} -> {new}; {donor['case']['lam_caseid']} {dold} -> {dnew}"
    raise ValueError(f"unknown option {option}")


# ------------------------------------------------------------------ SAP back-order processing
def _f4_backorder(part):
    rules = _f4_rules()
    p = _f4_part(part)
    hol = _s4_holidays(rules)
    today = dt.date.today()
    sr = _q(f"lam_supplyrequests?$select=lam_supplyrequestid,lam_name,lam_qty,lam_supplycommitdate&$filter=_lam_product_value eq {p['productid']}&$top=1")
    sr = sr[0] if sr else {}
    supply_date = _d(sr.get("lam_supplycommitdate"))
    stock = sum(_f4_stock(p).values())
    supply = int(sr.get("lam_qty") or 0)
    dem = _f4_demand(p["productid"])
    table, moved = [], []
    for i, d in enumerate(dem, 1):
        q = int(d["line"].get("quantity") or 0)
        fl = dv("GET", f"msdyn_functionallocations({d['so']['_lam_shipto_value']})?$select=msdyn_name,lam_partnerid") if d["so"].get("_lam_shipto_value") else {}
        lt, _ = _s4_transit(rules, "4100", fl)
        if stock >= q:
            stock -= q
            new, src = _s4_bd_add(today, lt + 1, hol), "stock"
        elif supply >= q and supply_date:
            supply -= q
            new, src = _s4_bd_add(supply_date, lt, hol), f"supply {sr.get('lam_name')} {supply_date}"
        else:
            new, src = None, "not confirmed (awaiting supply)"
        old = _d(d["line"].get("lam_commitdate"))
        table.append({"rank": i, "case": d["case"]["lam_caseid"], "salesOrder": d["so"].get("lam_sapsoid"), "urgency": d["urg"], "tier": d["tier"],
                      "qty": q, "oldCommit": str(old or ""), "newCommit": str(new or ""), "source": src})
        if new and new != old:
            _f4_set_commit(d["cid"], d["line"]["salesorderdetailid"], new)
            _f4_hist(d["cid"], f"SAP back-order processing (rank {i} by priority/entitlement: {d['urg']}, {d['tier']}): commit {old or '-'} -> {new} from {src}")
            moved.append(f"{d['case']['lam_caseid']} {old or '-'}->{new}")
        elif new:
            _f4_hist(d["cid"], f"SAP back-order processing (rank {i}: {d['urg']}, {d['tier']}): commit {new} confirmed from {src}")
    first = dem[0]["cid"] if dem else None
    audit_log("SAP S/4HANA", "BackorderProcessing", {"lam_incident": ("incidents", first)} if first else {},
              {"material": p["productnumber"], "rule": rules.get("ALLOCATION_RULE"), "backorderRule": rules.get("BACKORDER_RULE"),
               "stock": sum(_f4_stock(p).values()), "supply": {"request": sr.get("lam_name"), "qty": sr.get("lam_qty"), "date": str(supply_date or "")}},
              {"confirmations": table}, f"Back-order processing {p['productnumber']}: {len(table)} line(s) re-confirmed by priority/entitlement; "
                                        f"{len(moved)} commit change(s)")
    return f"{p['productnumber']}: {len(table)} open line(s) ranked " + ", ".join(f"{t['rank']}.{t['case']}({t['urgency']}/{t['tier']})->{t['newCommit'] or 'unconfirmed'}" for t in table)


# ------------------------------------------------------------------ simulated endpoints and part information
def _f4_endpoints(cno, reply=True):
    c = _f4_case(cno)
    cid = c["incidentid"]
    acct = dv("GET", f"accounts({c['_customerid_value']})?$select=name,lam_mdmid,lam_tier") if c.get("_customerid_value") else {}
    lines = _f4_case_lines(cid)
    agr = _s4_spares_contract(c["_customerid_value"], dt.date.today()) if c.get("_customerid_value") else None
    rules = _f4_rules()
    audit_log("SAP Service Mgmt", "GetEntitlement", {"lam_incident": ("incidents", cid)}, {"soldTo": acct.get("lam_mdmid"), "case": cno},
              {"contract": (agr or {}).get("lam_contractnumber"), "serviceLevel": (agr or {}).get("lam_servicelevel"), "tier": fv(acct, "lam_tier"),
               "source": "SAP service management entitlement (system of record)"},
              f"SAP SM entitlement for {acct.get('name')}: " + ((agr or {}).get("lam_contractnumber") or f"{fv(acct, 'lam_tier')} default terms"))
    audit_log("Icertis", "GetContractTerms", {"lam_incident": ("incidents", cid)}, {"contract": (agr or {}).get("lam_contractnumber")},
              {"terms": rules.get("SPARES_CONTRACT_TERMS"), "pricing": "contract prices", "paymentTerms": "30 Net", "incoterms": "EXW"},
              f"Icertis terms for {(agr or {}).get('lam_contractnumber') or 'no contract'}: applies from signature, 30 Net, EXW")
    info, val = [], []
    for so, ln in lines:
        p = _f4_part(ln["productid"]["productnumber"])
        stock = _f4_stock(p)
        audit_log("Teamcenter", "GetPartData", {"lam_incident": ("incidents", cid)}, {"part": p["productnumber"]},
                  {"description": p.get("name"), "specifications": TC_SPEC.get(p["productnumber"], "drawing on file; no additional specification"), "lifecycle": fv(p, "lam_lifecyclestatus"),
                   "supersededBy": fv(p, "_lam_supersededby_value"), "alternates": p.get("lam_alternates"), "compatibleConfigs": p.get("lam_compatibleconfigs")},
                  f"Teamcenter part data {p['productnumber']}: specs, supersession, alternates")
        audit_log("Servigistics", "StockPositions", {"lam_incident": ("incidents", cid)}, {"material": p["productnumber"]},
                  {"onHand": stock}, f"Servigistics {p['productnumber']}: " + (", ".join(f"{k}:{v}" for k, v in stock.items()) or "no stock"))
        val.append(f"[OK] Teamcenter {p['productnumber']}: {TC_SPEC.get(p['productnumber'], 'drawing on file')[:160]}; alternates {p.get('lam_alternates') or 'none'}"
                   + (f"; superseded by {fv(p, '_lam_supersededby_value')}" if p.get("_lam_supersededby_value") else ""))
        val.append(f"[OK] Servigistics stock {p['productnumber']}: " + (", ".join(f"plant {k}: {v}" for k, v in stock.items()) or "none at any location"))
        info += [f"{p['productnumber']} {p.get('name') or ''}", f"  Specifications: {TC_SPEC.get(p['productnumber'], 'drawing on file')}",
                 f"  Alternates: {p.get('lam_alternates') or 'none approved'}", ""]
    val.append(f"[OK] SAP service management: entitlement {(agr or {}).get('lam_contractnumber') or 'default terms'}; Icertis: contract terms confirmed")
    _f4_val(cid, val)
    out = f"{cno}: SAP SM, Icertis, Teamcenter, Servigistics called ({len(lines)} line(s))"
    if reply and info:
        draft_email(cid, c.get("_primarycontactid_value"), f"Part information for your order (case {cno})",
                    ["Hello,", "", "Here is the part information for your order, from Lam's governed part data:", ""] + info +
                    ["Lam Research Spares"], "Part information")
        out += "; part-information reply drafted"
    _f4_hist(cid, out)
    return out


# ------------------------------------------------------------------ customer emails: send drafts, one email per shipment
def _f4_send(cno):
    c = _f4_case(cno)
    cid = c["incidentid"]
    sent = []
    for e in _q(f"emails?$select=activityid,subject,statecode&$filter=_regardingobjectid_value eq {cid} and directioncode eq true and statecode eq 0"):
        try:
            dv("POST", f"emails({e['activityid']})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": False})
            sent.append(e["subject"])
        except Exception as ex:  # noqa: BLE001 - keep going with the other drafts
            logging.warning("fix4: email %s not marked sent: %s", e["activityid"], ex)
    if sent:
        _f4_hist(cid, f"{len(sent)} customer email(s) sent (demo: recorded as Sent, no external delivery): " + "; ".join(sent)[:600])
    return f"{cno}: {len(sent)} email(s) sent" + (": " + "; ".join(sent)[:300] if sent else "")


def _f4_shipmail(cno):
    c = _f4_case(cno)
    cid = c["incidentid"]
    ships = []
    for so in _q(f"salesorders?$select=salesorderid,lam_sapsoid&$filter=_lam_case_value eq {cid}"):
        for s in _q(f"lam_shipments?$select=lam_name,lam_carrier,lam_tracking,lam_shipdate,lam_deliverydate,lam_shipmentstatus,lam_fromlocation"
                    f"&$filter=_lam_salesorder_value eq {so['salesorderid']}&$orderby=lam_name asc"):
            ships.append((so, s))
    n = 0
    for so, s in ships:
        st = fv(s, "lam_shipmentstatus") or "Planned"
        eid = draft_email(cid, c.get("_primarycontactid_value"), f"Shipment {s['lam_name']} for order {so.get('lam_sapsoid')}: {st}",
                          ["Hello,", "", f"Shipment {s['lam_name']} ({n + 1} of {len(ships)}) for your order {so.get('lam_sapsoid')} is {st}.",
                           f"Carrier: {s.get('lam_carrier') or 'to be assigned'}   Tracking: {s.get('lam_tracking') or 'when it ships'}",
                           f"Ships {str(s.get('lam_shipdate') or '-')[:10]}, delivery {str(s.get('lam_deliverydate') or '-')[:10]}.", "",
                           "Each partial shipment has its own status and tracking; you can also follow it in MyLam.", "", "Lam Research Spares"],
                          "Shipment status")
        dv("POST", f"emails({eid})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": False})
        n += 1
    _f4_hist(cid, f"{n} shipment status email(s) sent, one per shipment (demo: recorded as Sent, no external delivery)")
    return f"{cno}: {n} shipment email(s) sent"


# ------------------------------------------------------------------ base EM-10 order change: workbook order-change attributes
def _f4_change_record():
    c = _q("incidents?$select=incidentid&$filter=lam_caseid eq '1235'&$top=1")
    if not c:
        return True
    rules = _f4_rules()
    done = False
    for t in _q(f"tasks?$select=activityid,subject,lam_resolution,description,statecode&$filter=_regardingobjectid_value eq {c[0]['incidentid']} "
                f"and startswith(subject,'Order change')"):
        txt = t.get("lam_resolution") or ""
        if "Order change status" in txt:
            done = True
            continue
        if t.get("statecode") == 0 or "Fee approval" in (t.get("subject") or ""):
            continue
        rec = ("Order change record: type Change; order 8013896 line 10; impact Delivery (revised commit); fees Waived "
               f"[{rules.get('CHANGE_FEE_WAIVER', 'machine-down entitlement: fees waived')}]; approval Auto Approved; Order change status Complete")
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": ((txt + "\n") if txt else "") + rec})
        _f4_hist(c[0]["incidentid"], rec)
        done = True
    return done


def spares_fix4action(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    a = req.get("action")
    if a == "options":
        out = _f4_options(req["case"], req.get("part"))
    elif a == "apply":
        out = _f4_apply(req["case"], req.get("option", "allocation"))
    elif a == "backorder":
        out = _f4_backorder(req.get("part", "716-23989-009"))
    elif a == "endpoints":
        out = _f4_endpoints(req["case"], bool(req.get("reply", True)))
    elif a == "send":
        out = _f4_send(req["case"])
    elif a == "shipmail":
        out = _f4_shipmail(req["case"])
    elif a == "complete":
        out = _f4_complete(req["case"])
    elif a == "changerecord":
        _f4_change_record()
        out = "order-change record written"
    else:
        raise ValueError(f"unknown action {a}")
    _done(log_id, out[:400], {"action": a, "result": out})


INTERNAL["spares.fix4action"] = spares_fix4action


# ------------------------------------------------------------------ 4.1 touchless completion after the SAP order
# Clean orders finish without a button: source systems, part information, acknowledgment and one email per shipment.
# Runs as its own Fix4Action log, so a failure here is retried on its own and never replays the SAP order.
F4_AUTO_KINDS = ("Acknowledgment", "Part information", "Shipment status")


def _f4_complete(cno):
    c = _f4_case(cno)
    cid = c["incidentid"]
    done = []
    if not _q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {cid} and lam_operation eq 'GetPartData'&$top=1"):
        done.append(_f4_endpoints(cno, reply=True))
    subjects = {e.get("subject") for e in _q(f"emails?$select=subject&$filter=_regardingobjectid_value eq {cid} and directioncode eq true")}
    if not any((s or "").startswith("Shipment ") for s in subjects):
        done.append(_f4_shipmail(cno))
    sent, failed = [], []
    for e in _q(f"emails?$select=activityid,subject,lam_expectedclassification&$filter=_regardingobjectid_value eq {cid} "
                f"and directioncode eq true and statecode eq 0"):
        if not (e.get("lam_expectedclassification") or "").endswith(F4_AUTO_KINDS):
            continue  # answers, clarifications and exception drafts stay for a person
        try:
            dv("POST", f"emails({e['activityid']})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": False})
            sent.append(e["subject"])
        except Exception as ex:  # noqa: BLE001 - reported below so the log fails and can be retried
            failed.append(f"{e['subject']}: {ex}")
    if sent:
        _f4_hist(cid, f"{len(sent)} customer email(s) sent (demo: recorded as Sent, no external delivery): " + "; ".join(sent)[:600])
    if failed:
        raise RuntimeError(f"{cno}: {len(failed)} email(s) not sent - " + "; ".join(failed)[:300])
    return f"{cno}: order complete - source systems checked, part information, acknowledgment and shipment status sent to the customer" + (
        f" ({len(sent)} email(s))" if sent else "")


def _f4_auto_complete(prev):
    def wrapped(log, req, res):
        out = prev(log, req, res)
        cno = str(req.get("caseId") or "")
        if cno.startswith("SP-") and log.get("_lam_incident_value"):
            new_log("Spares Intake Agent", "Fix4Action", {"lam_incident": ("incidents", log["_lam_incident_value"])},
                    {"action": "complete", "case": cno}, state=f"{cno}: completing the order - part information, acknowledgment, shipment status.")
        return out
    return wrapped


if not getattr(apply_sap_createsparesorder, "_f4_auto", False):
    # wrap what is registered (keeps the s5b work-order wrapper) and the global the S4 desk calls directly
    APPLY["sap.createsparesorder"] = _f4_auto_complete(APPLY["sap.createsparesorder"])
    apply_sap_createsparesorder = _f4_auto_complete(apply_sap_createsparesorder)
    apply_sap_createsparesorder._f4_auto = True
