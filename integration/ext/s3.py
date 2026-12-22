# s3 (Scenario 3: sell and activate service contracts) - gap extension, exec'd in lam_integration globals.
# Adds: demo as-of date for every Scenario 3 operation, customer price list with band and expiry, results-based / spares
# contracts end to end, Quote Approver release gate and quote revisions, Icertis status events and negotiated change,
# PO intake hold, services clean booking checklist, configurable activation trigger, SAP S/4 Service Management
# activation, entitlements with approved exceptions, forecast publication and the renewal sweep for Fleet contracts.
import datetime as _s3_real_dt
import types as _s3_types

# ------------------------------------------------------------------ demo as-of date (thread-local, Scenario 3 operations only)
_S3_TL = threading.local()


class _S3AsOfMeta(type):
    def __instancecheck__(cls, o):
        return isinstance(o, _s3_real_dt.date)

    def __subclasscheck__(cls, c):
        return issubclass(c, _s3_real_dt.date)


class _S3AsOfDate(_s3_real_dt.date, metaclass=_S3AsOfMeta):
    @classmethod
    def today(cls):
        v = getattr(_S3_TL, "asof", None)
        return _s3_real_dt.date(v.year, v.month, v.day) if v else _s3_real_dt.date.today()


if not getattr(dt, "_s3_proxy", False):
    dt = _s3_types.SimpleNamespace(**{k: getattr(_s3_real_dt, k) for k in dir(_s3_real_dt) if not k.startswith("__")})
    dt.date = _S3AsOfDate
    dt._s3_proxy = True

S3_ASOF_ENV = "lam_S3AsOfDate"


def _s3_asof(request_json=None):
    try:
        v = _d((json.loads(request_json or "{}") or {}).get("asOf"))
        if v:
            return v
    except (ValueError, TypeError, AttributeError):
        pass
    try:
        return _d((env_value(S3_ASOF_ENV) or "").strip()[:10])
    except Exception:
        return None


_s3_prev_orchestrate = orchestrate


def orchestrate(log_id):
    asof = None
    try:
        lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_system,lam_operation,lam_request")
        slug, op = SYSTEM_SLUG.get(lg.get("lam_system")), (lg.get("lam_operation") or "").lower()
        if slug in ("services", "icertis", "sapsm") or (slug == "sap" and op in ("createserviceorder", "consumptionhistory")):
            asof = _s3_asof(lg.get("lam_request"))
    except Exception:
        logging.exception("s3 as-of lookup failed")
    prev = getattr(_S3_TL, "asof", None)
    _S3_TL.asof = asof
    try:
        return _s3_prev_orchestrate(log_id)
    finally:
        _S3_TL.asof = prev


# ------------------------------------------------------------------ shared helpers
S3_QREL = {"Not released": 520000000, "Pending": 520000001, "Released": 520000002, "Rejected": 520000003}
S3_TRIGGER = {"On signature": 520000000, "On PO received": 520000001, "On start date": 520000002, "Manual": 520000003}
S3_TRIGGER_NAME = {v: k for k, v in S3_TRIGGER.items()}
S3_MODEL = {"Transactional Spares Pricing": 520000000, "Variable Pricing": 520000001, "Fixed Price": 520000002}
S3_SERIES = {"Service": 456800, "Results-Based": 345346, "Spares Forecast": 456744}
# Workbook seeds (S2) own quotes 400131-400133 and upsert them by version id, so services quotes created live
# (Account 360, renewals) start in their own series.
S3_QUOTE_BASE = 400311
_s3_prev_next_free = _next_free


def _next_free(entity, col, start, *a, **k):
    if entity == "quotes" and start == 400131:
        start = S3_QUOTE_BASE
    return _s3_prev_next_free(entity, col, start, *a, **k)


S3_FCAT = {100000001: "Pipeline", 100000002: "Best case", 100000003: "Commit", 100000004: "Omitted", 100000005: "Won", 100000006: "Lost"}


def _s3_req(log):
    try:
        return json.loads(log.get("lam_request") or "{}") or {}
    except ValueError:
        return {}


def _s3_prodno(pid):
    if not pid:
        return None
    return (dv("GET", f"products({pid})?$select=productnumber") or {}).get("productnumber")


def _s3_kind(prodno):
    return {"SVC-COC-OPT": "Results-Based", "SVC-SPARES-FCST": "Spares Forecast"}.get(prodno or "", "Service")


def _s3_gate(name):
    return (env_value(name) or "on").strip().lower() != "off"


def _s3_custprices(aid, prodno):
    return _q("lam_customerprices?$select=lam_name,lam_listprice,lam_customerprice,lam_contractprice,lam_effectivefrom,lam_expiry,"
              f"lam_bandmin,lam_bandmax,lam_sourcecontract,lam_unit&$filter=_lam_account_value eq {aid} and lam_productnumber eq '{_s(prodno)}'"
              "&$orderby=lam_effectivefrom desc")


def _s3_price_on(aid, prodno, on):
    """(current row valid on the date, most recent expired row) from the customer price list."""
    rows = _s3_custprices(aid, prodno)
    cur = next((r for r in rows if _d(r.get("lam_effectivefrom")) and _d(r["lam_effectivefrom"]) <= on
                and (not _d(r.get("lam_expiry")) or _d(r["lam_expiry"]) >= on)), None)
    old = next((r for r in rows if _d(r.get("lam_expiry")) and _d(r["lam_expiry"]) < on), None)
    return cur, old


def _s3_price_note(cur, old):
    if not cur:
        return {"source": "List price (no customer price on file)"}
    n = {"source": f"Customer price list {cur['lam_name']}", "customerPrice": cur.get("lam_customerprice"), "listPrice": cur.get("lam_listprice"),
         "validFrom": cur.get("lam_effectivefrom"), "expiry": cur.get("lam_expiry"), "bandMin": cur.get("lam_bandmin"),
         "bandMax": cur.get("lam_bandmax")}
    if old:
        n["expired"] = {"price": old.get("lam_customerprice") or old.get("lam_contractprice"), "expiredOn": old.get("lam_expiry"),
                        "source": old.get("lam_sourcecontract") or old.get("lam_name")}
    return n


def _s3_publish_forecast(cid_id, why):
    try:
        o = dv("GET", f"opportunities({cid_id})?$select=lam_oppid,estimatedvalue,msdyn_forecastcategory,estimatedclosedate")
        cat = S3_FCAT.get(o.get("msdyn_forecastcategory"), "Pipeline")
        close = str(o.get("estimatedclosedate") or "")[:10] or (dt.date.today() + dt.timedelta(days=30)).isoformat()
        new_log("Workday Adaptive", "ForecastPublish", {"lam_opportunity": ("opportunities", cid_id)},
                request={"opportunity": o.get("lam_oppid"), "category": cat, "value": o.get("estimatedvalue") or 0, "closeDate": close,
                         "currency": "USD", "source": "Service demand (services CID)", "trigger": why},
                state=f"Publishing service demand for CID {o.get('lam_oppid')} ({cat}) to Workday Adaptive: {why}.")
    except Exception:
        logging.exception("s3 forecast publish failed")
        raise


def _s3_append(old, line):
    return ((old or "").rstrip() + "\n" + line).strip()[:100000]


def _s3_event(agr_id, event):
    a = dv("GET", f"msdyn_agreements({agr_id})?$select=lam_icertisevents")
    dv("PATCH", f"msdyn_agreements({agr_id})", {"lam_icertisevents": _s3_append(a.get("lam_icertisevents"), f"{dt.date.today()}  {event}")})


# ------------------------------------------------------------------ Account 360: opportunity creation (eligibility, type, forecast, term)
_s3_prev_createopp = services_createopportunity


def services_createopportunity(log_id, log):
    rq = _s3_req(log)
    prod = rq.get("product") or "SVC-FLEET-MATCH"
    today = dt.date.today()
    lapsed, refused = None, []
    if prod == "SVC-COC-OPT" and rq.get("assets"):
        agrs = _agreements(log["_lam_account_value"])
        keep = []
        for i in rq["assets"]:
            a = dv("GET", f"msdyn_customerassets({i})?$select={ASSET_COLS}")
            _, _, until, contract = coverage_of(a, agrs, today)
            pms = _pms(a)
            if contract and contract.get("lam_contracttype") == AGR_TYPE["Results-Based"]:
                refused.append(f"{a['lam_equipmentid']}: already on results-based contract {contract.get('lam_contractnumber')} to {until}")
            elif pms < 6:
                refused.append(f"{a['lam_equipmentid']}: {pms} PMs; CoC Optimization needs a tool with at least 6 PMs of RF-minute telemetry")
            else:
                keep.append(i)
                for g in agrs:
                    if (a.get("lam_equipmentid") in (g.get("lam_coveredtools") or "").split() and g.get("lam_contracttype") == AGR_TYPE["Results-Based"]
                            and _d(g.get("msdyn_enddate")) and _d(g["msdyn_enddate"]) < today):
                        lapsed = g
        if not keep:
            _done(log_id, "No results-based opportunity: " + "; ".join(refused), {"refused": refused}, failed=True)
            return
        log = {**log, "lam_request": json.dumps({**rq, "assets": keep})}
    created = _s3_prev_createopp(log_id, log, complete=False)
    if not created:
        return
    state, resp = created
    try:
        kind = _s3_kind(prod)
        ctype = {"Service": 520000000, "Results-Based": 520000001, "Spares Forecast": 520000002}[kind]
        close = today + dt.timedelta(days=45)
        cpatch = {"lam_contracttype": ctype, "msdyn_forecastcategory": 100000001, "estimatedclosedate": close.isoformat()}
        dpatch = {"lam_contracttype": ctype, "msdyn_forecastcategory": 100000001, "estimatedclosedate": close.isoformat()}
        qpatch = {}
        if kind != "Service":
            start = (_d(lapsed["msdyn_enddate"]) + dt.timedelta(days=1)) if lapsed else dt.date(today.year + 1, 1, 1)
            if start < today:
                start = today + dt.timedelta(days=1)
            stop = _add_months(start, 12) - dt.timedelta(days=1)
            qpatch = {"effectivefrom": start.isoformat(), "effectiveto": stop.isoformat()}
            cpatch.update(lam_contractstart=start.isoformat(), lam_contractmonths=12)
        if lapsed:
            cpatch.update({"lam_newrenewal": RENEWAL, "lam_existingagreement@odata.bind": f"/msdyn_agreements({lapsed['msdyn_agreementid']})"})
        dv("PATCH", f"opportunities({resp['cid']['id']})", cpatch)
        dv("PATCH", f"opportunities({resp['deal']['id']})", dpatch)
        if qpatch:
            dv("PATCH", f"quotes({resp['quote']['id']})", qpatch)
        extra = f" {kind} CID in the forecast as Pipeline (close {close})."
        if lapsed:
            extra += f" Renews lapsed results-based contract {lapsed.get('lam_contractnumber')}."
        if refused:
            extra += " Not eligible: " + "; ".join(refused) + "."
        resp.update(kind=kind, refusedEligibility=refused, renews=lapsed.get("lam_contractnumber") if lapsed else None,
                    term=qpatch or None, forecast={"category": "Pipeline", "close": close})
        if prod == "SVC-COC-OPT":
            pricing = dv("POST", "lam_integrationlogs?$select=lam_integrationlogid", {
                "lam_name": "Service Contract Engine CostModel", "lam_system": SYSTEM["Service Contract Engine"],
                "lam_operation": "CostModel", "lam_direction": OUTBOUND, "lam_logstatus": LOG["Acknowledged"], "lam_retrycount": 0,
                "lam_quote@odata.bind": f"/quotes({resp['quote']['id']})",
                "lam_opportunity@odata.bind": f"/opportunities({resp['cid']['id']})",
                "lam_request": "{}", "lam_businessstate": "Applying the default CoC Optimization cost model after creation."})
            pricing_id = pricing["lam_integrationlogid"]
            resp["pricingLogId"] = pricing_id
            try:
                services_costmodel(pricing_id, {"_lam_quote_value": resp["quote"]["id"], "lam_request": "{}"})
            except Exception as exc:
                _done(pricing_id, f"Default cost model failed: {exc}", failed=True)
                raise
            result = dv("GET", f"lam_integrationlogs({pricing_id})?$select=lam_logstatus,lam_businessstate,lam_response")
            if result.get("lam_logstatus") != LOG["Completed"]:
                _done(log_id, state + " Default pricing failed: " + (result.get("lam_businessstate") or "See the cost model log.")
                      + " Open the existing quote and retry Configure service; do not create another deal.", resp, failed=True)
                return
            resp["pricing"] = json.loads(result.get("lam_response") or "{}")
            extra = " Default CoC Optimization pricing completed. " + extra
        _done(log_id, state + extra, resp)
    except Exception as e:
        logging.exception("s3 createopportunity post-step failed")
        _done(log_id, state + f" Setup failed: {e}. Open the existing quote; do not create another deal.", resp, failed=True)


# ------------------------------------------------------------------ configure / cost model / spares: price source, extra lines, forecast
_s3_prev_configure = services_configure


def _s3_released_guard(log_id, log):
    qid = log.get("_lam_quote_value")
    if not qid:
        return False
    q = dv("GET", f"quotes({qid})?$select=lam_quoteversionid,lam_quoterelease")
    if q.get("lam_quoterelease") == S3_QREL["Released"]:
        _done(log_id, f"{q['lam_quoteversionid']} was released by the Quote Approver and is locked; use Revise to create the next version.", failed=True)
        return True
    return False


def _s3_cid_ctx(qid):
    q = dv("GET", f"quotes({qid})?$select=_opportunityid_value,_customerid_value,effectivefrom,effectiveto,lam_quoteversionid")
    cid = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=opportunityid,lam_oppid,description,_lam_serviceproduct_value")
    return q, cid


def _s3_carry_proposal(qid):
    q, _, _ = _quote_ctx(qid)
    version = re.fullmatch(r"(.+)_v([1-9]\d*)", q.get("lam_quoteversionid") or "")
    if not version or int(version[2]) < 2 or q.get("statecode") != 0:
        return
    current = dv("GET", f"quotes({qid})?$select=lam_proposaldata")
    if current.get("lam_proposaldata"):
        return
    fields = ("lam_propsummary", "lam_propscope", "lam_propvalue", "lam_propassumptions")
    sources = _q(f"quotes?$select=lam_quoteversionid,_opportunityid_value,_customerid_value,{','.join(fields)}"
                 f"&$filter=startswith(lam_quoteversionid,'{_s(version[1])}_v')"
                 f" and _opportunityid_value eq {q['_opportunityid_value']} and _customerid_value eq {q['_customerid_value']}")
    prior = []
    for source in sources:
        v = re.fullmatch(r"(.+)_v([1-9]\d*)", source.get("lam_quoteversionid") or "")
        if (v and v[1] == version[1] and int(v[2]) < int(version[2])
                and source.get("_opportunityid_value") == q["_opportunityid_value"]
                and source.get("_customerid_value") == q["_customerid_value"] and any(source.get(k) for k in fields)):
            prior.append((int(v[2]), source))
    if not prior:
        return
    source = max(prior, key=lambda item: item[0])[1]
    snapshot = _prop_snapshot(q, _prop_lines(qid))
    snapshot.update(path="Carried forward", carriedFrom=source["lam_quoteversionid"], reviewRequired=True)
    body = {key: source.get(key) for key in fields}
    body.update(lam_proposalstatus=PROPOSAL["Draft"], lam_proposaldata=json.dumps(snapshot, default=str))
    dv("PATCH", f"quotes({qid})", body)


def _s3_after_price(log_id, qid, why):
    """Annotate lines with the customer price source, reset the quote release, publish the forecast."""
    q, cid = _s3_cid_ctx(qid)
    prodno = _s3_prodno(cid.get("_lam_serviceproduct_value"))
    on = _d(q.get("effectivefrom")) or dt.date.today()
    cur, old = _s3_price_on(q["_customerid_value"], prodno, on)
    note = _s3_price_note(cur, old)
    for ln in _q(f"quotedetails?$select=quotedetailid,lam_waterfall&$filter=_quoteid_value eq {qid}"):
        try:
            wf = json.loads(ln.get("lam_waterfall") or "{}")
        except ValueError:
            continue
        if isinstance(wf, dict) and wf:
            wf["priceSource"] = note
            dv("PATCH", f"quotedetails({ln['quotedetailid']})", {"lam_waterfall": json.dumps(wf, default=str)})
    dv("PATCH", f"quotes({qid})", {"lam_quoterelease": S3_QREL["Not released"], "lam_quotereleasedby": None, "lam_quotereleasedon": None})
    _s3_carry_proposal(qid)
    _s3_publish_forecast(cid["opportunityid"], why)
    return cur, note


def services_configure(log_id, log):
    if _s3_released_guard(log_id, log):
        return
    rq = _s3_req(log)
    _s3_prev_configure(log_id, log)
    lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_businessstate")
    if lg.get("lam_logstatus") != LOG["Completed"]:
        return
    try:
        qid = log["_lam_quote_value"]
        added = []
        extra_net = 0
        n = len(_q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid}"))
        if rq.get("addLabor"):
            hrs, rate = float(rq.get("laborHours") or 120), float(rq.get("laborRate") or 185)
            n += 1
            dv("POST", "quotedetails", {"lineitemnumber": n, "quantity": hrs, "isproductoverridden": True, "ispriceoverridden": True,
                                        "productdescription": "Field service labor (T&M, billed as used)", "priceperunit": rate,
                                        "lam_commercialmodel": S3_MODEL["Variable Pricing"], "lam_listprice": rate, "lam_finalprice": rate,
                                        "description": f"Estimate {hrs:g} h x ${rate:g}/h outside the fixed fee; billed as used (T&M).",
                                        "quoteid@odata.bind": f"/quotes({qid})"})
            extra_net += round(hrs * rate, 2)
            added.append(f"labor {hrs:g} h T&M")
        if rq.get("addKit"):
            kits, kp = int(rq.get("kitQty") or 4), float(rq.get("kitPrice") or 6500)
            n += 1
            dv("POST", "quotedetails", {"lineitemnumber": n, "quantity": kits, "isproductoverridden": True, "ispriceoverridden": True,
                                        "productdescription": "PM spares kit (consumables per PM)", "priceperunit": kp,
                                        "lam_commercialmodel": S3_MODEL["Transactional Spares Pricing"], "lam_listprice": kp, "lam_finalprice": kp,
                                        "description": f"{kits} PM kits at ${kp:,.0f}; transactional spares pricing.",
                                        "quoteid@odata.bind": f"/quotes({qid})"})
            extra_net += round(kits * kp, 2)
            added.append(f"{kits} PM kits")
        q, cid, deal = _quote_ctx(qid)
        cfg = json.loads(q["lam_serviceconfig"])
        totals = cfg["result"]["totals"]
        service_net = totals["net"]
        total = round(service_net + extra_net, 2)
        # Extras have no cost model; retain the fixed-service cost, margin and discount calculations.
        totals.update(serviceNet=service_net, additionalNet=extra_net, net=total)
        dv("PATCH", f"quotes({qid})", {"lam_serviceconfig": json.dumps(cfg, default=str)})
        dv("PATCH", f"opportunities({cid['opportunityid']})", {"estimatedvalue": total})
        if deal:
            value, _ = _deal_rollup(deal["opportunityid"])
            dv("PATCH", f"opportunities({deal['opportunityid']})", {"estimatedvalue": value})
        _s3_after_price(log_id, qid, "quote configured")
        state = lg["lam_businessstate"]
        if added:
            state += " Added " + ", ".join(added) + "."
        _done(log_id, state + f" Revenue synchronized to quote total {total:,.2f}.", cfg["result"])
    except Exception as exc:
        logging.exception("s3 configure post-step failed")
        _done(log_id, f"Service configuration revenue synchronization failed: {exc}", failed=True)


_s3_prev_costmodel = services_costmodel


def services_costmodel(log_id, log):
    if _s3_released_guard(log_id, log):
        return
    qid = log["_lam_quote_value"]
    rq = _s3_req(log)
    q, cid = _s3_cid_ctx(qid)
    a360 = (cid.get("description") or "").startswith(FROM_A360)
    cur = None
    if a360:
        prodno = _s3_prodno(cid.get("_lam_serviceproduct_value"))
        on = _d(q.get("effectivefrom")) or dt.date.today()
        cur, old = _s3_price_on(q["_customerid_value"], prodno, on)
        if cur and not rq.get("rate"):
            rq["rate"] = cur.get("lam_customerprice")
            log = {**log, "lam_request": json.dumps(rq)}
        if cur:
            dv("PATCH", f"opportunities({cid['opportunityid']})", {"lam_pricemin": cur.get("lam_bandmin"), "lam_pricemax": cur.get("lam_bandmax")})
    _s3_prev_costmodel(log_id, log)
    lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_businessstate")
    if lg.get("lam_logstatus") == LOG["Completed"]:
        try:
            # Currency fields keep 2 decimals ($0.245 would store as $0.25), so the line is priced per 1,000 RF-min.
            r = float(rq.get("rate") or 0)
            for ln in _q(f"quotedetails?$select=quotedetailid,quantity,priceperunit,lam_listprice,description&$filter=_quoteid_value eq {qid}"):
                if "RF-min/yr" in (ln.get("description") or "") and r and round(r, 2) != r:
                    dv("PATCH", f"quotedetails({ln['quotedetailid']})", {"quantity": round(float(ln["quantity"]) / 1000, 3),
                                                                        "priceperunit": round(r * 1000, 2), "lam_finalprice": round(r * 1000, 2),
                                                                        "lam_listprice": round(float(ln.get("lam_listprice") or r) * 1000, 2),
                                                                        "description": ln["description"] + " (priced per 1,000 RF-min)"})
        except Exception:
            logging.exception("s3 costmodel line restate failed")
    if lg.get("lam_logstatus") != LOG["Completed"] or not a360:
        return
    try:
        _, note = _s3_after_price(log_id, qid, "results-based cost model run")
        if cur:
            r = float(rq.get("rate") or 0)
            inb = (cur.get("lam_bandmin") or 0) <= r <= (cur.get("lam_bandmax") or 1e12)
            msg = (f" Customer price ${cur.get('lam_customerprice'):g} ({cur['lam_name']}, expires {cur.get('lam_expiry')}); rate ${r:g} is "
                   + ("inside" if inb else "OUTSIDE") + f" the band ${cur.get('lam_bandmin'):g}-${cur.get('lam_bandmax'):g}"
                   + ("." if inb else ": Services Finance must approve."))
            if note.get("expired"):
                msg += f" Expired price ${note['expired']['price']:g} ({note['expired']['source']}) not used."
            dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": (lg["lam_businessstate"] + msg)[:400]})
    except Exception:
        logging.exception("s3 costmodel post-step failed")


_s3_prev_spares = services_sparesforecast


def services_sparesforecast(log_id, log):
    if _s3_released_guard(log_id, log):
        return
    try:
        # Account 360 creates the spares quote without lines; the SAP history step only updates an existing spares line.
        qid = log["_lam_quote_value"]
        sp = _q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{SPARES_PRODUCT}'&$top=1")
        if sp and not _q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid} and _productid_value eq {sp[0]['productid']}"):
            dv("POST", "quotedetails", {"lineitemnumber": 1, "quantity": 1, "ispriceoverridden": True, "priceperunit": 0,
                                        "lam_commercialmodel": S3_MODEL["Transactional Spares Pricing"],
                                        "description": "Spares forecast: waiting for SAP consumption history",
                                        "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({sp[0]['productid']})",
                                        "uomid@odata.bind": f"/uoms({sp[0]['_defaultuomid_value']})"})
    except Exception:
        logging.exception("s3 spares line seed failed")
    _s3_prev_spares(log_id, log)


_s3_prev_apply_consumption = apply_sap_consumptionhistory


def apply_sap_consumptionhistory(log, req, res):
    out = _s3_prev_apply_consumption(log, req, res)
    try:
        q, cid = _s3_cid_ctx(log["_lam_quote_value"])
        cfg = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_serviceconfig").get("lam_serviceconfig")
        tot = (json.loads(cfg or "{}").get("result") or {}).get("totals") or {}
        if tot.get("net"):
            dv("PATCH", f"opportunities({cid['opportunityid']})", {"estimatedvalue": round(tot["net"], 2)})
        _s3_carry_proposal(log["_lam_quote_value"])
        _s3_publish_forecast(cid["opportunityid"], "spares forecast priced from SAP history")
    except Exception:
        logging.exception("s3 consumption post-step failed")
    return out


# ------------------------------------------------------------------ Quote Approver, revisions, accept gate
def services_quoterelease(log_id, log):
    qid = log["_lam_quote_value"]
    rq = _s3_req(log)
    q, cid, deal = _quote_ctx(qid)
    who = rq.get("approver") or "Quote Approver"
    if rq.get("decision") == "Reject":
        dv("PATCH", f"quotes({qid})", {"lam_quoterelease": S3_QREL["Rejected"], "lam_quotereleasedby": who,
                                       "lam_quotereleasedon": dt.date.today().isoformat()})
        _done(log_id, f"{q['lam_quoteversionid']} rejected by {who}: {rq.get('note') or 'no reason given'}. Revise the quote and resubmit.")
        return
    if not q.get("lam_serviceconfig") or not q.get("totalamount"):
        _done(log_id, f"Not released: {q['lam_quoteversionid']} is not configured and priced yet.", failed=True)
        return
    if not deal or deal.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"Not released: deal {deal.get('lam_oppid') if deal else '?'} is {fv(deal, 'lam_dealstatus') if deal else 'missing'}. "
                      "The Quote Approver releases only a quote whose deal is fully approved.", failed=True)
        return
    snap = json.loads(deal.get("lam_approvalsnapshot") or "{}") if "lam_approvalsnapshot" in deal else {}
    roles = ", ".join(snap.get("roles", {})) or "auto-approved by rule"
    dv("PATCH", f"quotes({qid})", {"lam_quoterelease": S3_QREL["Released"], "lam_quotereleasedby": who,
                                   "lam_quotereleasedon": dt.date.today().isoformat()})
    _done(log_id, f"{q['lam_quoteversionid']} released to the customer by {who} (deal {deal['lam_oppid']} approved: {roles}). "
                  "The quote is locked; changes need a new version.", {"quote": q["lam_quoteversionid"], "releasedBy": who})


def services_revisequote(log_id, log):
    qid = log["_lam_quote_value"]
    rq = _s3_req(log)
    q = dv("GET", f"quotes({qid})?$select=name,lam_quoteversionid,quotenumber,lam_serviceconfig,_opportunityid_value,_customerid_value,"
                  "_pricelevelid_value,effectivefrom,effectiveto,description")
    base = (q.get("lam_quoteversionid") or "").split("_v")[0]
    n = 2
    while _q(f"quotes?$select=quoteid&$top=1&$filter=lam_quoteversionid eq '{base}_v{n}'"):
        n += 1
    ver = f"{base}_v{n}"
    body = {"name": f"Quote {ver}", "lam_quoteversionid": ver, "quotenumber": ver,
            "lam_versiontype": VERSION["Configured"], "lam_isprimary": True, "lam_quoterelease": S3_QREL["Not released"],
            "description": f"Revision of {q['lam_quoteversionid']}: {rq.get('reason') or 'customer change'}.",
            "effectivefrom": q.get("effectivefrom"), "effectiveto": q.get("effectiveto"),
            "customerid_account@odata.bind": f"/accounts({q['_customerid_value']})",
            "opportunityid@odata.bind": f"/opportunities({q['_opportunityid_value']})", "lam_priorquote@odata.bind": f"/quotes({qid})"}
    if q.get("_pricelevelid_value"):
        body["pricelevelid@odata.bind"] = f"/pricelevels({q['_pricelevelid_value']})"
    nid = dv("POST", "quotes?$select=quoteid", body)["quoteid"]
    dv("PATCH", f"quotes({qid})", {"lam_isprimary": False})
    prev = (json.loads(q.get("lam_serviceconfig") or "{}") or {}).get("input") or {}
    cid = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=_lam_serviceproduct_value")
    prodno = _s3_prodno(cid.get("_lam_serviceproduct_value"))
    op = {"SVC-COC-OPT": "CostModel", "SVC-SPARES-FCST": "SparesForecast"}.get(prodno, "Configure")
    new_log("Service Contract Engine", op, {"lam_quote": ("quotes", nid)}, request={**prev, **(rq.get("changes") or {})},
            state=f"Pricing {ver} from {q['lam_quoteversionid']} with the customer's change.")
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_quote@odata.bind": f"/quotes({nid})"})
    _done(log_id, f"{ver} created from {q['lam_quoteversionid']} (kept as history, no longer primary); {op} queued with "
                  f"{json.dumps(rq.get('changes') or {})}.", {"quote": {"id": nid, "version": ver}, "prior": q["lam_quoteversionid"]})


_s3_prev_accept = services_accept


def services_accept(log_id, log):
    q = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_quoteversionid,lam_quoterelease")
    if _s3_gate("lam_S3QuoteApproverGate") and q.get("lam_quoterelease") != S3_QREL["Released"]:
        _done(log_id, f"Not sent: {q['lam_quoteversionid']} has not been released by the Quote Approver. Deal approval alone does not "
                      "release the quote.", failed=True)
        return
    _s3_prev_accept(log_id, log)


# ------------------------------------------------------------------ Icertis: contract assembly for every contract type, status events
def _s3_legal(deal, clauses):
    if not clauses:
        return "Not Required"
    snap = json.loads((deal or {}).get("lam_approvalsnapshot") or "{}")
    roles = snap.get("roles") or {}
    if any("legal" in r.lower() for r in roles) and not any("legal" in r.lower() for r in snap.get("pending") or []):
        return "Approved"
    return "Pending"


def build_icertis_contractassembly(log):
    q, cid, deal = _quote_ctx(log["_lam_quote_value"])
    cfg = json.loads(q.get("lam_serviceconfig") or "{}")
    res, inp = cfg.get("result") or {}, cfg.get("input") or {}
    acct = dv("GET", f"accounts({q['_customerid_value']})?$select=name,lam_mdmid")
    prodno = _s3_prodno(cid.get("_lam_serviceproduct_value"))
    qs = _d(q.get("effectivefrom")) or _d(inp.get("agreedStart")) or dt.date(dt.date.today().year + 1, 1, 1)
    tools = [{"equipmentId": t.get("eq"), "start": str(t.get("start") or qs)[:10]} for t in res.get("tools", [])]
    if not tools and res.get("lines"):
        tools = [{"equipmentId": None, "start": qs.isoformat()}]
    end = str(q.get("effectiveto") or res.get("end") or (_add_months(qs, 12) - dt.timedelta(days=1)))[:10]
    # a tool already covered past the quoted term has no service period here; activation skips it
    tools = [t for t in tools if t["start"] <= end] or tools
    clauses = inp.get("clauses") or [c for c in ((deal or {}).get("lam_nonstandardclauses") or "").split("\n") if c.strip()]
    return {"quote": q["lam_quoteversionid"], "account": acct.get("name"), "customerId": acct.get("lam_mdmid"),
            "deal": deal.get("lam_oppid") if deal else None, "value": res.get("totals", {}).get("net"),
            "contractType": _s3_kind(prodno), "product": prodno, "paymentTerms": inp.get("paymentTerms") or "Net 30",
            "clauses": clauses, "legalReview": _s3_legal(deal, clauses), "start": min([t["start"] for t in tools] or [qs.isoformat()]),
            "end": end, "tools": tools, "asOf": dt.date.today().isoformat()}


def mock_icertis_contractassembly(req, fx):
    n = stable_num(req["quote"], digits=5)
    on = req.get("asOf") or _s3_real_dt.date.today().isoformat()
    tpl = {"Results-Based": "LAM-RBS-2026.1", "Spares Forecast": "LAM-SPF-2026.1"}.get(req.get("contractType"), "LAM-SVC-2026.2")
    legal = req.get("legalReview") or "Not Required"
    ev = [{"on": on, "status": "Draft", "event": f"Draft assembled from template {tpl} (approved deal {req.get('deal')}, accepted quote {req['quote']})"},
          {"on": on, "status": "In Review", "event": "Internal review: commercial terms match the approved deal"}]
    if req.get("clauses"):
        ev.append({"on": on, "status": "In Review", "event": f"Legal review of {len(req['clauses'])} non-standard clause(s): {legal}"})
    executed = legal != "Pending"
    if executed:
        ev += [{"on": on, "status": "Out for Signature", "event": "Sent for e-signature to customer and Lam signers"},
               {"on": on, "status": "Executed", "event": "Executed by e-signature"}]
    return 201, {"contractId": f"ICM-{n:05d}", "status": "Executed" if executed else "In Review", "template": tpl, "events": ev,
                 "esign": {"envelope": f"ENV-{stable_num(req['quote'], 'env', digits=8):08d}", "customerSigner": fx.get("signer"),
                           "lamSigner": fx.get("lamSigner"), "signedOn": on if executed else None},
                 "message": "Contract assembled from the approved deal and accepted quote" + ("; executed by e-signature." if executed
                                                                                               else "; waiting for Legal review.")}


def apply_icertis_contractassembly(log, req, res):
    qid = log["_lam_quote_value"]
    q, cid, deal = _quote_ctx(qid)
    sp = dv("GET", f"opportunities({cid['opportunityid']})?$select=_lam_serviceproduct_value")
    prod = dv("GET", f"products({sp['_lam_serviceproduct_value']})?$select=lam_servicelevel") if sp.get("_lam_serviceproduct_value") else {}
    acur = dv("GET", f"accounts({q['_customerid_value']})?$select=_transactioncurrencyid_value").get("_transactioncurrencyid_value")
    pl = (_q(f"pricelevels?$select=pricelevelid&$filter=startswith(name,'{PRICE_LIST}') and _transactioncurrencyid_value eq {acur}&$top=1")
          if acur else []) or _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")
    kind = req.get("contractType") or "Service"
    # the workbook's spares contract (456743) is pre-seeded in Estimate: the first spares deal signs that record
    pre = _q(f"msdyn_agreements?$select=msdyn_agreementid,lam_contractnumber,lam_coveredtools&$filter=_msdyn_serviceaccount_value eq "
             f"{q['_customerid_value']} and lam_contracttype eq {AGR_TYPE[kind]} and msdyn_systemstatus eq {AGR_STATUS['Estimate']} "
             "and lam_icertisid eq null&$orderby=lam_contractnumber&$top=1") if kind == "Spares Forecast" else []
    no = pre[0]["lam_contractnumber"] if pre else str(_next_free("msdyn_agreements", "lam_contractnumber", S3_SERIES.get(kind, 456800)))
    start, end = _d(req["start"]), _d(req["end"])
    model = {"Results-Based": "Variable Pricing", "Spares Forecast": "Transactional Spares Pricing"}.get(kind, "Fixed Price")
    lead = int(env_value("lam_S3RenewalLeadDays") or 120)
    executed = res.get("status") == "Executed"
    tools = " ".join(t["equipmentId"] for t in req.get("tools") or [] if t.get("equipmentId"))
    if not tools:
        tools = " ".join(sorted({e for ln in _q(f"opportunityproducts?$select=lam_equipmentids&$filter=_opportunityid_value eq {cid['opportunityid']}")
                                 for e in (ln.get("lam_equipmentids") or "").split()}))
    body = {"msdyn_name": no, "lam_contractnumber": no, "msdyn_startdate": start.isoformat(), "msdyn_enddate": end.isoformat(),
            "lam_agreedstart": start.isoformat(), "lam_contracttype": AGR_TYPE[kind], "lam_commercialmodel": S3_MODEL[model],
            "lam_coveredtools": tools, "lam_paymentterms": req.get("paymentTerms"),
            "lam_nonstandardclauses": "\n".join(req.get("clauses") or []) or None,
            "lam_legalreview": LEGAL_REVIEW[req.get("legalReview") or "Not Required"], "lam_signoffrequired": True,
            "lam_servicelevel": prod.get("lam_servicelevel"), "lam_renewalleaddays": lead,
            "lam_renewalwindowstart": (end - dt.timedelta(days=lead)).isoformat(), "lam_icertisid": res["contractId"],
            "lam_icertisstatus": res.get("status"), "lam_activationtrigger": S3_TRIGGER["Manual"],
            "lam_activationstatus": "Waiting for customer PO and booking checklist" if executed else "Waiting for Icertis execution",
            "lam_icertisevents": "\n".join(f"{e['on']}  {e['status']}: {e['event']}" for e in res.get("events") or []),
            "msdyn_description": f"{FROM_ICERTIS} {res['contractId']} ({res.get('status')}"
                                 + (f", e-signed {res['esign']['signedOn']}, envelope {res['esign']['envelope']}" if executed else "")
                                 + f") for quote {q['lam_quoteversionid']}, deal {req.get('deal')}; {kind}, {model}.",
            "msdyn_serviceaccount@odata.bind": f"/accounts({q['_customerid_value']})",
            "msdyn_billingaccount@odata.bind": f"/accounts({q['_customerid_value']})",
            "lam_quote@odata.bind": f"/quotes({qid})"}
    if pl:
        body["msdyn_pricelist@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    if sp.get("_lam_serviceproduct_value"):
        body["lam_serviceproduct@odata.bind"] = f"/products({sp['_lam_serviceproduct_value']})"
    if pre:
        # keep the seeded number, sign-off rule and covered fleet; not "Created from Icertis", so the services reset keeps the record
        agr = pre[0]["msdyn_agreementid"]
        for k in ("msdyn_name", "lam_contractnumber", "lam_signoffrequired", "msdyn_serviceaccount@odata.bind", "msdyn_billingaccount@odata.bind"):
            body.pop(k, None)
        old = (pre[0].get("lam_coveredtools") or "").split()
        body["lam_coveredtools"] = " ".join(old + [t for t in tools.split() if t not in old])
        body["msdyn_description"] = "Signed in Icertis" + body["msdyn_description"][len(FROM_ICERTIS):]
        dv("PATCH", f"msdyn_agreements({agr})", body)
    else:
        agr = dv("POST", "msdyn_agreements?$select=msdyn_agreementid", body)["msdyn_agreementid"]
    dv("PATCH", f"quotes({qid})", {"lam_icertisid": res["contractId"], "lam_agreement@odata.bind": f"/msdyn_agreements({agr})"})
    dv("PATCH", f"lam_integrationlogs({log['lam_integrationlogid']})", {"lam_agreement@odata.bind": f"/msdyn_agreements({agr})"})
    for oid in [cid["opportunityid"]] + ([deal["opportunityid"]] if deal else []):
        dv("PATCH", f"opportunities({oid})", {"lam_contractref": no})
    if executed:
        new_log("SAP S/4HANA", "CreateServiceOrder", {"lam_agreement": ("msdyn_agreements", agr), "lam_quote": ("quotes", qid),
                                                      "lam_opportunity": ("opportunities", cid["opportunityid"])},
                state=f"Creating the SAP service order and customer project for contract {no}.")
    return (f"Icertis {res['contractId']} {res.get('status')} ({len(res.get('events') or [])} events); {kind} contract {no} ({model}) "
            + ("(pre-seeded) signed and kept in " if pre else "created in ") +
            f"Estimate, {start} to {end}, legal review {req.get('legalReview')}; contract ref written to CID and deal.")


_s3_prev_sap_cso = apply_sap_createserviceorder


def apply_sap_createserviceorder(log, req, res):
    out = _s3_prev_sap_cso(log, req, res)
    agr = log["_lam_agreement_value"]
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_activationtrigger,_lam_quote_value")
    q = dv("GET", f"quotes({a['_lam_quote_value']})?$select=_opportunityid_value") if a.get("_lam_quote_value") else {}
    if q.get("_opportunityid_value"):
        c = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=_lam_deal_value")
        if c.get("_lam_deal_value"):
            dv("PATCH", f"opportunities({c['_lam_deal_value']})", {"lam_contractref": req["contract"], "lam_orderreference": res["ServiceOrder"]})
    if a.get("lam_activationtrigger") == S3_TRIGGER["On signature"]:
        new_log("Service Contract Engine", "Activate", {"lam_agreement": ("msdyn_agreements", agr)},
                state=f"Activation trigger 'On signature': activating contract {req['contract']}.")
        out += " Activation triggered (On signature)."
    return out


def icertis_negotiatedchange(log_id, log):
    """Inbound Icertis event: the customer negotiated a clause change after approval. The deal reopens and only the
    approvers whose inputs got worse (Legal) re-approve; the contract stays in review until re-executed."""
    agr = log["_lam_agreement_value"]
    rq = _s3_req(log)
    clause = (rq.get("clause") or "").strip()
    if not clause:
        _done(log_id, "No clause text in the Icertis event.", failed=True)
        return
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,lam_nonstandardclauses,_lam_quote_value,msdyn_systemstatus")
    q, cid, deal = _quote_ctx(a["_lam_quote_value"])
    dv("PATCH", f"msdyn_agreements({agr})", {"lam_nonstandardclauses": _s3_append(a.get("lam_nonstandardclauses"), clause),
                                             "lam_icertisstatus": "Negotiated Change", "lam_legalreview": LEGAL_REVIEW["Pending"],
                                             "lam_activationstatus": "Held: negotiated change awaiting re-approval"})
    _s3_event(agr, f"Negotiated Change: customer redline '{clause}'; re-approval requested")
    if deal:
        dv("PATCH", f"opportunities({deal['opportunityid']})", {"lam_nonstandardclauses": _s3_append(deal.get("lam_nonstandardclauses"), clause),
                                                                "lam_dealstatus": DEAL["Reopened"]})
        new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", deal["opportunityid"])},
                request={"reason": f"Icertis negotiated change on contract {a['lam_contractnumber']}: {clause}"},
                state=f"Re-approval after Icertis negotiated change on {a['lam_contractnumber']}.")
    _done(log_id, f"Icertis negotiated change on {a['lam_contractnumber']}: '{clause}'. Legal review Pending; deal "
                  f"{deal['lam_oppid'] if deal else '?'} reopened and resubmitted (only approvers whose inputs got worse re-approve).")


def icertis_execute(log_id, log):
    agr = log["_lam_agreement_value"]
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,lam_icertisstatus,_lam_quote_value,lam_s4contract")
    q, cid, deal = _quote_ctx(a["_lam_quote_value"])
    if not deal or deal.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"Icertis holds {a['lam_contractnumber']}: deal {deal.get('lam_oppid') if deal else '?'} is "
                      f"{fv(deal, 'lam_dealstatus') if deal else 'missing'}; re-approval must complete before re-signature.", failed=True)
        return
    dv("PATCH", f"msdyn_agreements({agr})", {"lam_icertisstatus": "Executed", "lam_legalreview": LEGAL_REVIEW["Approved"],
                                             "lam_activationstatus": "Waiting for customer PO and booking checklist"})
    _s3_event(agr, "Executed: amendment re-signed after Legal re-approval")
    if not a.get("lam_s4contract"):
        new_log("SAP S/4HANA", "CreateServiceOrder", {"lam_agreement": ("msdyn_agreements", agr), "lam_quote": ("quotes", a["_lam_quote_value"]),
                                                      "lam_opportunity": ("opportunities", cid["opportunityid"])},
                state=f"Creating the SAP service order for contract {a['lam_contractnumber']}.")
    _done(log_id, f"Icertis: {a['lam_contractnumber']} executed (amendment re-signed); Legal review Approved.")


# ------------------------------------------------------------------ PO intake, booking checklist, activation trigger, SAP Service Mgmt
def services_contractsettings(log_id, log):
    agr = log["_lam_agreement_value"]
    rq = _s3_req(log)
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,msdyn_enddate,lam_renewalleaddays,lam_activationtrigger")
    patch, said = {}, []
    if rq.get("trigger") in S3_TRIGGER:
        patch["lam_activationtrigger"] = S3_TRIGGER[rq["trigger"]]
        said.append(f"activation trigger '{rq['trigger']}'")
    if rq.get("leadDays"):
        lead = int(rq["leadDays"])
        patch.update(lam_renewalleaddays=lead, lam_renewalwindowstart=(_d(a["msdyn_enddate"]) - dt.timedelta(days=lead)).isoformat())
        said.append(f"renewal window {lead} days before end (opens {patch['lam_renewalwindowstart']})")
    if patch:
        dv("PATCH", f"msdyn_agreements({agr})", patch)
    _done(log_id, f"Contract {a['lam_contractnumber']}: " + ("; ".join(said) or "no change") + ".")


def services_receivepo(log_id, log):
    agr = log["_lam_agreement_value"]
    rq = _s3_req(log)
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,lam_activationtrigger,lam_icertisid")
    po, ref, amt = (rq.get("po") or "").strip(), (rq.get("contractRef") or "").strip(), rq.get("amount")
    if not po:
        _done(log_id, "No PO number received.", failed=True)
        return
    patch = {"lam_ponumber": po, "lam_poamount": float(amt) if amt not in (None, "") else None, "lam_pocontractref": ref or None}
    if ref not in (a["lam_contractnumber"], a.get("lam_icertisid")):
        patch["lam_activationstatus"] = f"Held: PO {po} has no valid contract reference" + (f" ('{ref}')" if ref else "")
        dv("PATCH", f"msdyn_agreements({agr})", patch)
        _done(log_id, f"HELD: customer PO {po} " + (f"references '{ref}', not {a['lam_contractnumber']}" if ref else "carries no contract reference")
                      + ". Booking and activation stay on hold; the contract manager asks the customer for a corrected PO.", failed=True)
        return
    patch["lam_activationstatus"] = f"PO {po} received; run the booking checklist"
    dv("PATCH", f"msdyn_agreements({agr})", patch)
    out = f"Customer PO {po} recorded against contract {a['lam_contractnumber']}" + (f" for {float(amt):,.0f}" if amt else "") + "."
    if a.get("lam_activationtrigger") == S3_TRIGGER["On PO received"]:
        new_log("Service Contract Engine", "Activate", {"lam_agreement": ("msdyn_agreements", agr)},
                state=f"Activation trigger 'On PO received': activating contract {a['lam_contractnumber']}.")
        out += " Activation triggered (On PO received)."
    _done(log_id, out)


def _s3_checklist(agr):
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,lam_icertisstatus,lam_legalreview,lam_s4contract,lam_ponumber,"
                  "lam_pocontractref,lam_poamount,lam_commercialmodel,lam_nonstandardclauses,_lam_quote_value,lam_icertisid")
    items = []

    def add(name, ok, detail, flag=False):
        items.append({"item": name, "status": "Flag" if flag else ("Pass" if ok else "Fail"), "detail": detail})
    if not a.get("_lam_quote_value"):
        add("Accepted quote", False, "No source quote")
        return a, items, False
    q, cid, deal = _quote_ctx(a["_lam_quote_value"])
    q2 = dv("GET", f"quotes({q['quoteid']})?$select=lam_quoterelease,lam_quotereleasedby,totalamount")
    add("Customer accepted the quote", q.get("lam_versiontype") == VERSION["Accepted"], f"{q['lam_quoteversionid']} {fv(q, 'lam_versiontype') or ''}")
    add("Deal approved", bool(deal) and deal.get("lam_dealstatus") == DEAL["Approved"],
        f"Deal {deal.get('lam_oppid') if deal else '?'}: {fv(deal, 'lam_dealstatus') if deal else 'missing'}")
    add("Quote released by the Quote Approver", q2.get("lam_quoterelease") == S3_QREL["Released"], q2.get("lam_quotereleasedby") or "not released")
    add("Contract executed in Icertis", a.get("lam_icertisstatus") == "Executed", f"{a.get('lam_icertisid')}: {a.get('lam_icertisstatus')}")
    add("Legal review complete", a.get("lam_legalreview") != LEGAL_REVIEW["Pending"], fv(a, "lam_legalreview") or "")
    add("SAP service contract created", bool(a.get("lam_s4contract")), a.get("lam_s4contract") or "waiting for SAP")
    add("Customer PO received with contract reference", bool(a.get("lam_ponumber")) and a.get("lam_pocontractref") in (a["lam_contractnumber"], a.get("lam_icertisid")),
        f"PO {a.get('lam_ponumber') or '-'} ref {a.get('lam_pocontractref') or '-'}")
    tot = q2.get("totalamount") or 0
    poa = a.get("lam_poamount")
    add("PO amount matches the accepted quote", poa is not None and abs((poa or 0) - tot) <= max(1.0, tot * 0.005),
        f"PO {poa or 0:,.0f} vs quote {tot:,.0f}")
    var = a.get("lam_commercialmodel") == S3_MODEL["Variable Pricing"] or re.search(r"credit|refund|penalt|acceptance", a.get("lam_nonstandardclauses") or "", re.I)
    add("Revenue deferral terms", True, ("Flagged for revenue accounting: variable consideration ("
                                        + ("usage-based price" if a.get("lam_commercialmodel") == S3_MODEL["Variable Pricing"] else "service credit clause")
                                        + "); revenue recognised as delivered, credits reserved") if var else "None: fixed fee recognised ratably", flag=bool(var))
    ok = all(i["status"] != "Fail" for i in items)
    return a, items, ok


def services_bookingcheck(log_id, log):
    agr = log["_lam_agreement_value"]
    a, items, ok = _s3_checklist(agr)
    live = dv("GET", f"msdyn_agreements({agr})?$select=msdyn_systemstatus").get("msdyn_systemstatus") == AGR_STATUS["Active"]
    patch = {"lam_bookingchecklist": json.dumps({"on": dt.date.today(), "ok": ok, "items": items}, default=str)}
    if not live:
        patch["lam_activationstatus"] = "Booking checklist passed; ready to activate" if ok else "Held: booking checklist incomplete"
    dv("PATCH", f"msdyn_agreements({agr})", patch)
    fails = [i["item"] for i in items if i["status"] == "Fail"]
    flags = [i["item"] for i in items if i["status"] == "Flag"]
    _done(log_id, f"Services clean booking checklist for {a['lam_contractnumber']}: " + ("PASSED" if ok else "HELD - " + "; ".join(fails))
          + (f". Flagged: {', '.join(flags)}." if flags else "."), {"ok": ok, "items": items}, failed=not ok)


def services_activate(log_id, log):
    agr = log["_lam_agreement_value"]
    rq = _s3_req(log)
    a, items, ok = _s3_checklist(agr)
    g = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,msdyn_systemstatus,lam_s4contract,msdyn_startdate,lam_activationtrigger")
    if g.get("msdyn_systemstatus") == AGR_STATUS["Active"]:
        _done(log_id, f"Contract {g['lam_contractnumber']} is already active.")
        return
    if _s3_gate("lam_S3BookingGate") and not ok:
        fails = [i["item"] for i in items if i["status"] == "Fail"]
        dv("PATCH", f"msdyn_agreements({agr})", {"lam_activationstatus": "Held: " + "; ".join(fails)})
        _done(log_id, f"Not activated: contract {g['lam_contractnumber']} fails the booking checklist ({'; '.join(fails)}).",
              {"items": items}, failed=True)
        return
    start = _d(g.get("msdyn_startdate"))
    if g.get("lam_activationtrigger") == S3_TRIGGER["On start date"] and start and dt.date.today() < start and not rq.get("force"):
        dv("PATCH", f"msdyn_agreements({agr})", {"lam_activationstatus": f"Scheduled: activates on the start date {start}"})
        _done(log_id, f"Contract {g['lam_contractnumber']}: activation trigger 'On start date', scheduled for {start}.")
        return
    dv("PATCH", f"msdyn_agreements({agr})", {"lam_activationstatus": "Sent to SAP S/4HANA Service Management"})
    new_log("SAP Service Mgmt", "ActivateContract", {"lam_agreement": ("msdyn_agreements", agr)},
            state=f"Releasing service contract {g['lam_contractnumber']} (S/4 {g.get('lam_s4contract')}) in SAP S/4HANA Service Management.")
    _done(log_id, f"Contract {g['lam_contractnumber']} passed the booking checklist; activation sent to SAP S/4HANA Service Management.",
          {"items": items})


def build_sapsm_activatecontract(log):
    a = dv("GET", f"msdyn_agreements({log['_lam_agreement_value']})?$select=lam_contractnumber,lam_s4contract,msdyn_startdate,msdyn_enddate,"
                  "lam_coveredtools,lam_contracttype")
    return {"contract": a["lam_contractnumber"], "serviceContract": a.get("lam_s4contract"), "type": fv(a, "lam_contracttype"),
            "validFrom": str(a.get("msdyn_startdate"))[:10], "validTo": str(a.get("msdyn_enddate"))[:10],
            "equipment": (a.get("lam_coveredtools") or "").split(), "asOf": dt.date.today().isoformat()}


def mock_sapsm_activatecontract(req, fx):
    return 200, {"ServiceContract": req.get("serviceContract"), "Status": "Released", "ReleasedOn": req.get("asOf"),
                 "Items": [{"Equipment": e, "Item": f"{(i + 1) * 10:04d}", "ServiceProfile": "LAM-24x7"} for i, e in enumerate(req.get("equipment") or [])],
                 "message": "Service contract released in S/4HANA Service Management; entitlement items active for billing and service orders."}


def apply_sapsm_activatecontract(log, req, res):
    agr = log["_lam_agreement_value"]
    a = dv("GET", f"msdyn_agreements({agr})?$select=lam_contractnumber,msdyn_systemstatus,lam_s4contract,lam_servicelevel,lam_contracttype,"
                  "msdyn_startdate,msdyn_enddate,lam_nonstandardclauses,lam_paymentterms,_lam_quote_value,_msdyn_serviceaccount_value,_lam_serviceproduct_value")
    q, cid, deal = _quote_ctx(a["_lam_quote_value"])
    snap = json.loads((deal or {}).get("lam_approvalsnapshot") or "{}")
    exc = [f"Clause: {c}" for c in (a.get("lam_nonstandardclauses") or "").split("\n") if c.strip()]
    if a.get("lam_paymentterms") and a["lam_paymentterms"] != "Net 30":
        exc.append(f"Payment terms {a['lam_paymentterms']}")
    if exc:
        exc.append("Approved by: " + (", ".join(snap.get("roles") or {}) or "deal approval"))
    feats = dv("GET", f"products({a['_lam_serviceproduct_value']})?$select=name,lam_standardfeatures") if a.get("_lam_serviceproduct_value") else {}
    kind = fv(a, "lam_contracttype") or "Service"
    s0, e0 = _d(a["msdyn_startdate"]), _d(a["msdyn_enddate"])
    dv("PATCH", f"msdyn_agreements({agr})", {"msdyn_systemstatus": AGR_STATUS["Active"], "lam_activatedon": dt.date.today().isoformat(),
                                             "lam_activationstatus": f"Active: released in SAP S/4HANA Service Management on {res.get('ReleasedOn')}"})
    made = []

    def ent(name, s, e, asset_id, line_id, desc):
        body = {"name": name, "startdate": s.isoformat(), "enddate": e.isoformat(), "lam_entitlementtype": ENT_SERVICE,
                "lam_servicelevel": (a.get("lam_servicelevel") or "")[:400] or None,
                "lam_includedlaborparts": (feats.get("lam_standardfeatures") or kind)[:400],
                "lam_approvedexceptions": "\n".join(exc) or None, "description": desc[:2000],
                "customerid_account@odata.bind": f"/accounts({a['_msdyn_serviceaccount_value']})",
                "lam_agreement@odata.bind": f"/msdyn_agreements({agr})"}
        if asset_id:
            body["lam_asset@odata.bind"] = f"/msdyn_customerassets({asset_id})"
        if line_id:
            body["lam_sourcequoteline@odata.bind"] = f"/quotedetails({line_id})"
        found = _q(f"entitlements?$select=entitlementid&$filter=name eq '{_s(name)}'&$top=1")
        eid = found[0]["entitlementid"] if found else dv("POST", "entitlements?$select=entitlementid",
                                                         {**body, "allocationtypecode": 0, "decreaseremainingon": 0, "totalterms": 100})["entitlementid"]
        if found:
            dv("PATCH", f"entitlements({eid})", {k: v for k, v in body.items() if not k.endswith("@odata.bind")})
        dv("PATCH", f"entitlements({eid})", {"statecode": 1, "statuscode": 1})
        st = _q(f"entitlements?$select=statecode&$filter=entitlementid eq {eid}")[0].get("statecode")
        state = "Waiting until " + s.isoformat() if st == 4 else "Active"
        made.append(f"{name} ({state})")
        return state

    if kind == "Spares Forecast":
        n = len(_q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {q['quoteid']}"))
        ent(f"ENT-{a['lam_contractnumber']}-SPARES", s0, e0, None, None,
            f"Spares forecast contract {a['lam_contractnumber']}: contract prices and consignment for {n} part line(s) on quote "
            f"{q['lam_quoteversionid']} (SAP {a.get('lam_s4contract')}); applies to every spares order from this account.")
    else:
        for ln in _q(f"quotedetails?$select=quotedetailid,lam_equipmentids,lam_servicestart,lam_serviceend,lam_optionalfeatures"
                     f"&$filter=_quoteid_value eq {q['quoteid']}&$orderby=lineitemnumber"):
            for eq in (ln.get("lam_equipmentids") or "").split():
                asset = _q(f"msdyn_customerassets?$select=msdyn_customerassetid&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")
                if not asset:
                    continue
                s, e = _d(ln.get("lam_servicestart")) or s0, _d(ln.get("lam_serviceend")) or e0
                if s > e:
                    made.append(f"{eq} skipped (no service period: already covered to {e})")
                    continue
                name = f"ENT-{a['lam_contractnumber']}-{eq}"
                state = ent(name, s, e, asset[0]["msdyn_customerassetid"], ln["quotedetailid"],
                            f"{feats.get('name') or kind} ({kind}) for {eq} from contract {a['lam_contractnumber']} (SAP S/4 {a.get('lam_s4contract')}), "
                            f"{s} to {e}" + (f"; options: {ln.get('lam_optionalfeatures')}" if ln.get("lam_optionalfeatures") else "") + ".")
                dv("PATCH", f"msdyn_customerassets({asset[0]['msdyn_customerassetid']})", {
                    "lam_agreement@odata.bind": f"/msdyn_agreements({agr})", "lam_coveragestatus": COVERAGE["Covered"], "lam_coverageend": e.isoformat(),
                    "lam_coveragenote": f"Contract {a['lam_contractnumber']} from {s} to {e} ({name}, {state})"[:400]})
    return (f"SAP S/4HANA Service Management released {res.get('ServiceContract')}; contract {a['lam_contractnumber']} Active; "
            f"{sum(1 for m in made if m.startswith('ENT-'))} entitlement(s): " + ", ".join(made) + (f". Approved exceptions carried: {len(exc) - 1}." if exc else "."))[:400]


# ------------------------------------------------------------------ renewal sweep for Fleet service contracts (co-term, proration, add / remove)
def _s3_warranty_end(asset):
    w = _d(asset.get("lam_warrantyend"))
    if w:
        return w
    e = _q(f"entitlements?$select=enddate&$filter=_lam_asset_value eq {asset['msdyn_customerassetid']} and lam_entitlementtype eq 520000000"
           "&$orderby=enddate desc&$top=1")
    return _d(str(e[0].get("enddate"))[:10]) if e else None


def services_renewalsweep(log_id, log):
    rq = _s3_req(log)
    today = dt.date.today()
    if log.get("_lam_agreement_value"):
        cands = [dv("GET", f"msdyn_agreements({log['_lam_agreement_value']})?$select=msdyn_agreementid,_msdyn_serviceaccount_value")]
        aid = cands[0]["_msdyn_serviceaccount_value"]
    else:
        aid = log["_lam_account_value"]
    agrs = _q("msdyn_agreements?$select=msdyn_agreementid,lam_contractnumber,lam_contracttype,msdyn_systemstatus,msdyn_startdate,msdyn_enddate,"
              f"lam_coveredtools,lam_renewalwindowstart,lam_renewalleaddays,_lam_quote_value&$filter=_msdyn_serviceaccount_value eq {aid}")
    if rq.get("contract"):
        agrs_s = [g for g in agrs if g.get("lam_contractnumber") == str(rq["contract"])]
    elif log.get("_lam_agreement_value"):
        agrs_s = [g for g in agrs if g["msdyn_agreementid"] == log["_lam_agreement_value"]]
    else:
        agrs_s = agrs
    notes, made = [], []
    for g in agrs_s:
        no = g.get("lam_contractnumber")
        if g.get("msdyn_systemstatus") != AGR_STATUS["Active"] or g.get("lam_contracttype") != AGR_TYPE["Service"]:
            continue
        win = _d(g.get("lam_renewalwindowstart"))
        if win and today < win:
            notes.append(f"{no}: renewal window opens {win} ({g.get('lam_renewalleaddays') or 120} days before end)")
            continue
        if not g.get("_lam_quote_value"):
            notes.append(f"{no}: no sold quote to renew from (legacy contract; renewed in SAP)")
            continue
        if _q(f"opportunities?$select=lam_oppid&$filter=_lam_existingagreement_value eq {g['msdyn_agreementid']} and startswith(description,'Created from renewal')&$top=1"):
            notes.append(f"{no}: renewal already generated")
            continue
        made.append(_s3_renew_fleet(g, aid, rq, today, agrs))
    if not made:
        _done(log_id, f"Renewal sweep as of {today}: nothing generated. " + "; ".join(notes), {"notes": notes}, failed=bool(rq.get("contract")))
        return
    r = made[0]
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_opportunity@odata.bind": f"/opportunities({r['cid']['id']})", "lam_quote@odata.bind": f"/quotes({r['quote']['id']})"})
    _done(log_id, f"Renewal sweep as of {today}: " + " | ".join(m["summary"] for m in made) + (f" Skipped: {'; '.join(notes)}." if notes else ""),
          {"renewals": made, "notes": notes})


# Tool health at renewal (synthetic SAP SM notifications + tool telemetry, trailing 12 months): a health credit for tools running
# above 96% uptime, a risk loading below 93% (more corrective visits expected), none in between.
S3_TOOL_HEALTH = {"23435": {"uptime": 94.1, "downs": 3, "adj": 0.0, "basis": "SAP SM notifications + tool telemetry; inside the 93-96% band"},
                  "64567": {"uptime": 91.8, "downs": 6, "adj": 3.0, "basis": "SAP SM notifications + tool telemetry; below 93%: risk loading"},
                  "567658": {"uptime": 97.2, "downs": 1, "adj": -2.0, "basis": "SAP SM notifications + tool telemetry; above 96%: health credit"},
                  "54645": {"uptime": 98.6, "downs": 0, "adj": 0.0, "basis": "warranty history; new to contract: standard rate"}}


def _s3_renew_fleet(g, aid, rq, today, agrs):
    no = g["lam_contractnumber"]
    q0 = dv("GET", f"quotes({g['_lam_quote_value']})?$select=quoteid,lam_quoteversionid,lam_serviceconfig,_opportunityid_value")
    cfg0 = json.loads(q0.get("lam_serviceconfig") or "{}")
    inp0, res0 = cfg0.get("input") or {}, cfg0.get("result") or {}
    prodno = inp0.get("product") or "SVC-FLEET-MATCH"
    removed = [o for o in rq.get("removeOptions", ["SVC-F-UPTIME"]) if o in (inp0.get("options") or [])]
    options = [o for o in inp0.get("options") or [] if o not in removed]
    sp = _q(f"products?$select=productid,name,price,lam_unitcost,lam_standardfeatures,lam_servicelevel,_defaultuomid_value&$filter=productnumber eq '{prodno}'&$top=1")[0]
    optp = {o: _q(f"products?$select=productnumber,name,price,lam_unitcost&$filter=productnumber eq '{o}'&$top=1")[0] for o in (inp0.get("options") or [])}
    lines0 = _q(f"quotedetails?$select=lam_serviceend&$filter=_quoteid_value eq {q0['quoteid']} and lam_serviceend ne null")
    old_end = max([_d(l["lam_serviceend"]) for l in lines0] or [_d(g["msdyn_enddate"])])
    start = old_end + dt.timedelta(days=1)
    end = _d(rq.get("coterm")) or (_add_months(start, 12) - dt.timedelta(days=1))
    cur, old = _s3_price_on(aid, prodno, start)
    cur_old, _ = _s3_price_on(aid, prodno, old_end)
    base_new = (cur or {}).get("lam_customerprice") or sp.get("price") or 0
    base_old = (cur_old or {}).get("lam_customerprice") or sp.get("price") or 0
    prior_rate = res0.get("ratePerPmMonth") or base_old + sum((optp[o].get("price") or 0) for o in inp0.get("options") or [])
    rate = base_new + sum((optp[o].get("price") or 0) for o in options)
    crate = (sp.get("lam_unitcost") or 0) + sum((optp[o].get("lam_unitcost") or 0) for o in options)
    eqs = (g.get("lam_coveredtools") or "").split()
    assets = {a["lam_equipmentid"]: a for a in _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=_msdyn_account_value eq {aid}")}
    tools = [{"asset": assets[e], "eq": e, "start": start, "why": f"renewal of {no}", "kind": "Renewal"} for e in eqs if e in assets]
    if rq.get("addWarrantyTools", True):
        for e, a in assets.items():
            if e in eqs:
                continue
            _, _, until, contract = coverage_of(a, agrs, today)
            w = _s3_warranty_end(a)
            if contract or not w or w < today or w >= end:
                continue
            tools.append({"asset": a, "eq": e, "start": w + dt.timedelta(days=1), "why": f"warranty ends {w}: converted to contract", "kind": "Added"})
    total_pm = sum(_pms(t["asset"]) for t in tools)
    vol = 8.0 if total_pm >= 24 else 5.0 if total_pm >= 12 else 0.0
    tot = {"list12": 0, "prorated": 0, "net": 0, "cost": 0}
    out = []
    for t in tools:
        pms = _pms(t["asset"])
        months = round(_months(t["start"], end + dt.timedelta(days=1)), 2)
        prior12 = prior_rate * pms * 12
        list12 = rate * pms * 12
        prorated = round(rate * pms * months, 2)
        hl = S3_TOOL_HEALTH.get(t["eq"])
        hp = hl["adj"] if hl else 0.0
        h_amt = round(prorated * hp / 100, 2)
        v_amt = round((prorated + h_amt) * vol / 100, 2)
        net = round(prorated + h_amt - v_amt, 2)
        cost = round(crate * pms * months, 2)
        esc_pct = (base_new / base_old - 1) * 100 if base_old else 0
        steps = [{"label": f"Prior contract {no} rate (12 months x {pms} PMs x {prior_rate:,.0f})", "amount": prior12},
                 {"label": f"Customer price {base_old:,.0f} expired {(cur_old or {}).get('lam_expiry') or '-'} -> current {base_new:,.0f} "
                           f"({(cur or {}).get('lam_name') or 'list'}; {esc_pct:+.1f}% escalator)", "amount": round((base_new - base_old) * pms * 12, 2)}]
        for o in removed:
            steps.append({"label": f"Removed service: {optp[o]['name']}", "amount": -round((optp[o].get("price") or 0) * pms * 12, 2)})
        steps.append({"label": f"Co-term proration: {months:g} of 12 months ({t['start']} to {end})", "amount": round(prorated - list12, 2)})
        if hl:
            steps.append({"label": f"Tool health: uptime {hl['uptime']}%, {hl['downs']} unscheduled downs in 12 months ({hl['basis']}): {hp:+g}%",
                          "amount": h_amt})
        steps += [{"label": f"Volume discount {vol:g}% ({total_pm} PMs)", "amount": -v_amt},
                  {"label": "Net price", "amount": net, "total": True}]
        margin = round((net - cost) / net * 100, 1) if net else 0
        t.update(pms=pms, months=months, list12=list12, prorated=prorated, net=net, cost=cost, margin=margin, steps=steps,
                 health=hl and {**hl, "amount": h_amt})
        for k in ("list12", "prorated", "net", "cost"):
            tot[k] += t[k]
        out.append(t)
    margin = round((tot["net"] - tot["cost"]) / tot["net"] * 100, 2) if tot["net"] else 0
    acct = dv("GET", f"accounts({aid})?$select=name,_ownerid_value")
    pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")
    deal_no = _next_free("opportunities", "lam_oppid", 70003)
    cid_no = _next_free("opportunities", "lam_oppid", 12350)
    q_no = _next_free("quotes", "lam_quoteversionid", 400131, "{}_", contains=True)
    added = [t["eq"] for t in out if t["kind"] == "Added"]
    desc = (f"{FROM_RENEWAL} sweep of contract {no} ({today}): {len(out)} tools co-termed to {end}"
            + (f"; added {', '.join(added)} (warranty conversion)" if added else "")
            + (f"; removed {', '.join(optp[o]['name'] for o in removed)}" if removed else "") + f"; prior quote {q0['lam_quoteversionid']}.")
    common = {"customerid_account@odata.bind": f"/accounts({aid})", "parentaccountid@odata.bind": f"/accounts({aid})"}
    if pl:
        common["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    close = today + dt.timedelta(days=60)
    deal = dv("POST", "opportunities?$select=opportunityid", {
        **common, "name": f"Deal {deal_no} - {acct['name']} renewal of {no}", "lam_oppid": str(deal_no), "lam_opptype": OPPTYPE["Deal"],
        "lam_dealtype": DEALTYPE_SERVICES, "lam_dealstatus": DEAL["Draft"], "lam_contracttype": CONTRACT_SERVICE,
        "lam_paymentterms": inp0.get("paymentTerms") or "Net 30", "description": desc, "estimatedvalue": round(tot["net"], 2),
        "lam_costsnapshot": round(tot["cost"], 2), "lam_margin": margin, "msdyn_forecastcategory": 100000002,
        "estimatedclosedate": close.isoformat()})["opportunityid"]
    cid = dv("POST", "opportunities?$select=opportunityid", {
        **common, "name": f"CID {cid_no} - Renewal {no} - {sp['name']}", "lam_oppid": str(cid_no), "lam_opptype": OPPTYPE["Transaction"],
        "lam_transactiontype": TXN_SERVICES, "lam_opportunitytype": OPPKIND_SERVICES, "lam_newrenewal": RENEWAL,
        "lam_contracttype": CONTRACT_SERVICE, "lam_margintarget": MARGIN_FLOOR, "lam_includesservices": True, "description": desc,
        "lam_contractstart": start.isoformat(), "lam_contractmonths": round(_months(start, end + dt.timedelta(days=1))),
        "estimatedvalue": round(tot["net"], 2), "lam_margin": margin, "msdyn_forecastcategory": 100000002, "estimatedclosedate": close.isoformat(),
        "lam_deal@odata.bind": f"/opportunities({deal})", "lam_serviceproduct@odata.bind": f"/products({sp['productid']})",
        "lam_existingagreement@odata.bind": f"/msdyn_agreements({g['msdyn_agreementid']})"})["opportunityid"]
    groups = {}
    for t in out:
        groups.setdefault(t["asset"]["_msdyn_product_value"], []).append(t["asset"])
    for i, (pid, grp) in enumerate(groups.items(), 1):
        uom = (_q(f"products?$select=_defaultuomid_value&$filter=productid eq {pid}") or [{}])[0].get("_defaultuomid_value")
        dv("POST", "opportunityproducts", {
            "quantity": float(len(grp)), "ispriceoverridden": True, "priceperunit": 0, "lam_toolset": i,
            "lam_equipmentids": " ".join(a["lam_equipmentid"] for a in grp),
            "lam_toolconfiguration": "; ".join(sorted({a.get("lam_configasmaintained") or "N/A" for a in grp})),
            "opportunityid@odata.bind": f"/opportunities({cid})", "productid@odata.bind": f"/products({pid})", "uomid@odata.bind": f"/uoms({uom})"})
    first = min(t["start"] for t in out)
    inp = {**inp0, "options": options, "agreedStart": start.isoformat(), "coterm": True, "renewalOf": no, "removed": removed, "clauses": []}
    result = {"tools": [{k: t[k] for k in ("eq", "start", "pms", "months", "list12", "prorated", "net", "cost", "margin")} | {"startReason": t["why"], "kind": t["kind"], "health": t.get("health")}
                        for t in out],
              "end": end.isoformat(), "coterminus": True, "ratePerPmMonth": rate, "priorRatePerPmMonth": prior_rate, "costPerPmMonth": crate,
              "volumeDiscount": vol, "priceSource": _s3_price_note(cur, old), "removed": removed, "added": added,
              "totals": {**tot, "margin": margin, "discount": round((tot["prorated"] - tot["net"]) / tot["prorated"] * 100, 2) if tot["prorated"] else 0}}
    qid = dv("POST", "quotes?$select=quoteid", {
        "name": f"Quote {q_no}_v1", "lam_quoteversionid": f"{q_no}_v1", "quotenumber": str(q_no), "lam_versiontype": VERSION["Configured"],
        "lam_isprimary": True, "description": desc[:2000], "effectivefrom": first.isoformat(), "effectiveto": end.isoformat(),
        "lam_quoterelease": S3_QREL["Not released"], "lam_priorquote@odata.bind": f"/quotes({q0['quoteid']})",
        "lam_serviceconfig": json.dumps({"input": inp, "result": result}, indent=1, default=str),
        "lam_configuration": f"Renewal of {no}: {sp['name']} + {', '.join(optp[o]['name'] for o in options) or 'no options'}; {len(out)} tools / "
                             f"{total_pm} PMs; co-term to {end}"[:400],
        "lam_contractmonths": round(_months(first, end + dt.timedelta(days=1))),
        **({"pricelevelid@odata.bind": f"/pricelevels({pl[0]['pricelevelid']})"} if pl else {}),
        "customerid_account@odata.bind": f"/accounts({aid})", "opportunityid@odata.bind": f"/opportunities({cid})"})["quoteid"]
    for i, t in enumerate(out, 1):
        wf = {"steps": t["steps"], "cost": t["cost"], "margin": t["margin"], "floor": MARGIN_FLOOR, "belowFloor": t["margin"] < MARGIN_FLOOR,
              "start": t["start"], "end": end, "startReason": t["why"], "priceSource": _s3_price_note(cur, old), "renewalOf": no}
        dv("POST", "quotedetails", {
            "lineitemnumber": i, "quantity": 1, "ispriceoverridden": True, "priceperunit": t["net"], "lam_listprice": t["list12"],
            "lam_finalprice": t["net"], "lam_discountpct": round((t["prorated"] - t["net"]) / t["prorated"] * 100, 2) if t["prorated"] else 0,
            "lam_linecost": t["cost"], "lam_waterfall": json.dumps(wf, default=str), "lam_servicestart": t["start"].isoformat(),
            "lam_serviceend": end.isoformat(), "lam_toolset": i, "lam_equipmentids": t["eq"],
            "lam_toolconfiguration": t["asset"].get("lam_configasmaintained") or f"{t['pms']} PMs (default)",
            "lam_coveredtool": t["asset"].get("msdyn_name"), "lam_commercialmodel": FIXED_PRICE, "lam_standardfeatures": sp.get("lam_standardfeatures"),
            "lam_optionalfeatures": ", ".join(optp[o]["name"] for o in options) or "None", "lam_servicelevel": sp.get("lam_servicelevel"),
            "description": f"{t['kind']}: {t['eq']} {t['pms']} PMs x {t['months']:g} months from {t['start']} ({t['why']}).",
            "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({sp['productid']})",
            "uomid@odata.bind": f"/uoms({sp['_defaultuomid_value']})"})
    owner = acct.get("_ownerid_value")
    msg = (f"Renewal of {no} for {acct['name']} is ready: Deal {deal_no}, CID {cid_no}, quote {q_no}_v1, {tot['net']:,.0f} "
           f"({len(out)} tools to {end}). Window opened {g.get('lam_renewalwindowstart')}.")
    try:
        dv("POST", "tasks", {"subject": f"Renewal of contract {no} generated - review and submit", "description": msg,
                             "scheduledend": (today + dt.timedelta(days=14)).isoformat(), "regardingobjectid_opportunity@odata.bind": f"/opportunities({cid})",
                             **({"ownerid@odata.bind": f"/systemusers({owner})"} if owner else {})})
    except Exception:
        logging.exception("s3 renewal task failed")
    if owner:
        try:
            dv("POST", "appnotifications", {"title": f"Renewal of {no} generated", "body": msg, "icontype": 100000000, "toasttype": 200000000,
                                            "ttlinseconds": 1209600, "ownerid@odata.bind": f"/systemusers({owner})"})
        except Exception:
            logging.exception("s3 renewal notification failed")
    _s3_publish_forecast(cid, f"renewal of {no} generated")
    return {"contract": no, "deal": {"id": deal, "oppid": str(deal_no)}, "cid": {"id": cid, "oppid": str(cid_no)},
            "quote": {"id": qid, "version": f"{q_no}_v1"}, "prior": q0["lam_quoteversionid"], "added": added, "removed": removed,
            "net": tot["net"], "margin": margin, "term": {"start": first, "end": end},
            "summary": (f"{no} -> Deal {deal_no} / CID {cid_no} / {q_no}_v1: {len(out)} tools co-termed to {end}, net {tot['net']:,.0f} at {margin:.1f}%"
                        + (f"; added {', '.join(added)}" if added else "") + (f"; removed {', '.join(optp[o]['name'] for o in removed)}" if removed else "")
                        + f"; price {base_old:,.0f} expired -> {base_new:,.0f}; owner notified.")}


# ------------------------------------------------------------------ Talk-row closure: initiator, configurable pricing steps, scope overlap,
# per-feature customer price bands, regional approval thresholds, parts list upload
S3_INITIATOR = "Services Business Development"
S3_STEP_KEYS = (("List", "list"), ("Co-terminus", "proration"), ("Volume", "volume"), ("Requested", "requested"), ("Net", "net"))
S3_STEPS_DEFAULT = [{"key": "list", "label": "List price", "seq": 1}, {"key": "proration", "label": "Co-terminus proration", "seq": 2},
                    {"key": "volume", "label": "Volume discount", "seq": 3}, {"key": "requested", "label": "Requested discount", "seq": 4},
                    {"key": "net", "label": "Net price", "seq": 9}]
S3_REGION = {"APAC": ("Taiwan", "Singapore", "Korea", "South Korea", "Japan", "China", "Malaysia", "Philippines", "Vietnam", "Thailand", "India"),
             "EMEA": ("Germany", "Ireland", "Israel", "France", "Netherlands", "United Kingdom", "UK", "Italy", "Austria", "Belgium"),
             "Americas": ("United States", "USA", "US", "Canada", "Mexico", "Costa Rica", "Brazil")}


def _s3_region(country):
    c = (country or "").strip().lower()
    return next((r for r, cs in S3_REGION.items() if c in (x.lower() for x in cs)), None)


def _s3_steps_cfg():
    """lam_S3PricingSteps read fresh (no cache) so an edit on the Contract Desk applies to the next configure."""
    try:
        d = dv("GET", "environmentvariabledefinitions?$select=defaultvalue&$filter=schemaname eq 'lam_S3PricingSteps'"
                      "&$expand=environmentvariabledefinition_environmentvariablevalue($select=value)")["value"]
        if d:
            vals = d[0].get("environmentvariabledefinition_environmentvariablevalue") or []
            raw = (vals[0]["value"] if vals else None) or d[0].get("defaultvalue")
            cfg = json.loads(raw or "[]")
            if isinstance(cfg, list) and cfg:
                return cfg
    except Exception:
        logging.exception("s3 pricing steps setting unreadable")
    return S3_STEPS_DEFAULT


def _s3_apply_steps(wf, cfg, vol, extra):
    """Relabel and order the waterfall steps from the configured pricing steps. Discount steps are re-computed in the configured
    order (the net is the same: the percentages compound); the calculation per step type stays in the engine."""
    by = {c.get("key"): c for c in cfg}
    steps = wf.get("steps") or []
    keyed = []
    for s in steps:
        k = next((key for pre, key in S3_STEP_KEYS if str(s.get("label", "")).startswith(pre)), None)
        keyed.append((k, s))
    if not all(k for k, _ in keyed):
        return wf
    amt = {k: s for k, s in keyed}
    prorated = sum(s["amount"] for k, s in keyed if k in ("list", "proration"))
    order = sorted((k for k, _ in keyed), key=lambda k: (k == "net", float(by.get(k, {}).get("seq", 50))))
    base = prorated
    for k in order:
        if k in ("volume", "requested"):
            pct = vol if k == "volume" else extra
            a = round(base * pct / 100, 2)
            amt[k]["amount"] = -a
            base -= a
    out = []
    for k in order:
        s = dict(amt[k])
        lab = (by.get(k) or {}).get("label")
        if lab:
            detail = s["label"]
            for pre, key in S3_STEP_KEYS:
                if key == k and detail.startswith(pre):
                    detail = detail[len(pre):].strip()
            detail = re.sub(r"^(price|discount|proration)\b", "", detail).strip()
            s["label"] = lab + (f" {detail}" if detail else "")
        s["stepKey"] = k
        out.append(s)
    wf["steps"] = out
    wf["pricingSteps"] = [{"key": k, "label": (by.get(k) or {}).get("label") or k, "seq": (by.get(k) or {}).get("seq")} for k in order]
    return wf


def _s3_scope_overlap(aid, eq, kind, start, end, agrs):
    """Scope-level overlap: only another contract of the same scope (contract type) covering the same tool on the same dates is excluded."""
    rows = []
    for g in agrs:
        if eq not in (g.get("lam_coveredtools") or "").split() or (fv(g, "msdyn_systemstatus") or "") in ("Canceled", "Cancelled", "Expired"):
            continue
        gs, ge = _d(g.get("msdyn_startdate")), _d(g.get("msdyn_enddate"))
        if not gs or not ge or ge < start or gs > end:
            continue
        scope = fv(g, "lam_contracttype") or "Service"
        same = scope == kind
        rows.append({"contract": g.get("lam_contractnumber"), "scope": scope, "from": gs, "to": ge, "excluded": same,
                     "note": (f"same scope ({scope}) on {eq} until {ge}: these dates are excluded from the new contract" if same else
                              f"different scope ({scope}): no overlap, both contracts cover {eq}")})
    return rows


def _s3_feature_bands(aid, prodno, options, start, vol, extra):
    """Quoted per-PM-month rate of each feature against the customer's approved price band (lam_customerprice)."""
    rows = []
    for pn in [prodno] + list(options or []):
        p = (_q(f"products?$select=name,price&$filter=productnumber eq '{_s(pn)}'&$top=1") or [{}])[0]
        cur, _ = _s3_price_on(aid, pn, start)
        base = ((cur or {}).get("lam_customerprice") if pn == prodno else None) or p.get("price") or 0  # options are priced at list by the engine
        quoted = round(base * (1 - vol / 100) * (1 - extra / 100), 2)
        r = {"feature": pn, "name": p.get("name") or pn, "base": base, "quoted": quoted}
        if cur and cur.get("lam_bandmax") is not None:
            lo, hi = cur.get("lam_bandmin") or 0, cur["lam_bandmax"]
            out = (lo - quoted) / lo * 100 if quoted < lo and lo else (quoted - hi) / hi * 100 if quoted > hi else 0.0
            r.update(priceList=cur["lam_name"], bandMin=lo, bandMax=hi, expiry=cur.get("lam_expiry"), source=cur.get("lam_sourcecontract"),
                     outPct=round(out, 2), status="OUTSIDE band" if out > 0 else "inside band")
        else:
            r.update(status="no customer band (list price)")
        rows.append(r)
    return rows


_s3g_prev_createopp = services_createopportunity


def services_createopportunity(log_id, log):
    _s3g_prev_createopp(log_id, log)
    try:
        lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_response,lam_businessstate")
        if lg.get("lam_logstatus") != LOG["Completed"]:
            return
        who = _s3_req(log).get("initiatedBy") or S3_INITIATOR
        resp = json.loads(lg.get("lam_response") or "{}")
        for k in ("deal", "cid"):
            if (resp.get(k) or {}).get("id"):
                o = dv("GET", f"opportunities({resp[k]['id']})?$select=description")
                dv("PATCH", f"opportunities({resp[k]['id']})", {"description": f"{o.get('description') or ''} Initiated by {who}.".strip()[:2000]})
        resp["initiatedBy"] = who
        _done(log_id, f"Initiated by {who}. " + (lg.get("lam_businessstate") or ""), resp)
    except Exception:
        logging.exception("s3 initiator stamp failed")


_s3g_prev_configure = services_configure


def services_configure(log_id, log):
    _s3g_prev_configure(log_id, log)
    try:
        lg = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_businessstate")
        if lg.get("lam_logstatus") != LOG["Completed"]:
            return
        qid = log["_lam_quote_value"]
        q, cid = _s3_cid_ctx(qid)
        prodno = _s3_prodno(cid.get("_lam_serviceproduct_value"))
        if _s3_kind(prodno) != "Service":
            return
        cfgq = json.loads(dv("GET", f"quotes({qid})?$select=lam_serviceconfig").get("lam_serviceconfig") or "{}")
        rq, res = cfgq.get("input") or {}, cfgq.get("result") or {}
        vol, extra = float(res.get("volumeDiscount") or 0), float(rq.get("extraDiscount") or 0)
        aid = q["_customerid_value"]
        agrs = _agreements(aid)
        steps_cfg = _s3_steps_cfg()
        first = _d(q.get("effectivefrom")) or dt.date.today()
        bands = _s3_feature_bands(aid, prodno, rq.get("options"), first, vol, extra)
        worst = max([b.get("outPct") or 0 for b in bands] or [0])
        agreed = _d(rq.get("agreedStart")) or first
        notes = []
        for ln in _q(f"quotedetails?$select=quotedetailid,lam_waterfall,lam_equipmentids,lam_serviceend&$filter=_quoteid_value eq {qid}"):
            try:
                wf = json.loads(ln.get("lam_waterfall") or "{}")
            except ValueError:
                continue
            if not isinstance(wf, dict) or not wf.get("steps"):
                continue
            eq = (ln.get("lam_equipmentids") or "").strip()
            ov = _s3_scope_overlap(aid, eq, "Service", agreed, _d(ln.get("lam_serviceend")) or agreed, agrs)
            wf = _s3_apply_steps(wf, steps_cfg, vol, extra)
            wf.update(scopeOverlap=ov, featureBands=bands, bandOutPct=worst)
            notes += [f"{eq} {o['contract']} {'excluded' if o['excluded'] else 'kept'}" for o in ov]
            dv("PATCH", f"quotedetails({ln['quotedetailid']})", {"lam_waterfall": json.dumps(wf, default=str)})
        res.update(featureBands=bands, bandOutPct=worst, pricingSteps=steps_cfg)
        dv("PATCH", f"quotes({qid})", {"lam_serviceconfig": json.dumps({**cfgq, "result": res}, indent=1, default=str)})
        out = [b for b in bands if (b.get("outPct") or 0) > 0]
        extra_txt = (" Price band: " + "; ".join(f"{b['name']} {b['quoted']:,.0f} OUTSIDE {b['bandMin']:,.0f}-{b['bandMax']:,.0f}" for b in out)
                     + " (routes the deal)." if out else " All feature prices inside the customer bands.")
        if notes:
            extra_txt += " Scope overlap: " + "; ".join(notes) + "."
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": ((lg.get("lam_businessstate") or "") + extra_txt)[:400]})
    except Exception:
        logging.exception("s3 pricing checks failed")


_s3g_prev_price_band = price_band


def price_band(o):
    """Base renewal band (CID min/max) plus the per-feature customer price bands stamped on the configured service quote lines."""
    worst = _s3g_prev_price_band(o)
    if not o.get("opportunityid"):
        return worst
    try:
        for c in _q(f"opportunities?$select=opportunityid&$filter=_lam_deal_value eq {o['opportunityid']}"):
            qs = _q(f"quotes?$select=quoteid,lam_isprimary,lam_serviceconfig&$filter=_opportunityid_value eq {c['opportunityid']} and statecode ne 3"
                    "&$orderby=createdon desc")
            qt = next((x for x in qs if x.get("lam_isprimary")), qs[0] if qs else None)
            if not qt:
                continue
            res = (json.loads(qt.get("lam_serviceconfig") or "{}").get("result") or {})
            if res.get("bandOutPct") is not None:
                worst = max(worst or 0.0, float(res["bandOutPct"]))
    except Exception:
        logging.exception("s3 feature price band failed")
    return worst


_s3g_prev_deal_inputs = deal_inputs


def deal_inputs(o, cost=None):
    inputs = _s3g_prev_deal_inputs(o, cost)
    region = None
    try:
        if o.get("opportunityid"):
            d = dv("GET", f"opportunities({o['opportunityid']})?$select=_customerid_value&$expand=customerid_account($select=address1_country)")
            region = _s3_region((d.get("customerid_account") or {}).get("address1_country"))
    except Exception:
        logging.exception("s3 deal region lookup failed")
    inputs["Region"] = region
    return inputs


def required_roles(o, inputs, auto_out=None):
    """Base rules plus lam_region: a rule with a region applies only to deals in that region; a Region rule fires when the deal value
    is above its threshold (regional deal-size approver)."""
    applies = APPLIES.get(fv(o, "lam_dealtype"), "Tool")
    try:
        rules = dv("GET", "lam_approvalrules?$select=lam_name,lam_dimension,lam_threshold,lam_approverrole,lam_sequence,lam_appliesto,lam_region"
                          "&$filter=statecode eq 0&$orderby=lam_sequence")["value"]
    except Exception:
        rules = dv("GET", "lam_approvalrules?$select=lam_name,lam_dimension,lam_threshold,lam_approverrole,lam_sequence,lam_appliesto"
                          "&$filter=statecode eq 0&$orderby=lam_sequence")["value"]
    auto = results_auto(rules, applies, inputs)
    if auto_out is not None and auto:
        auto_out.update(auto)
    region = inputs.get("Region")
    roles = {}
    for r in rules:
        if fv(r, "lam_appliesto") != applies or not r.get("lam_approverrole"):
            continue
        rr = (r.get("lam_region") or "").strip()
        if rr and rr != region:
            continue
        dim = fv(r, "lam_dimension")
        if auto and (dim == "Region" or (dim == "Deal Value" and not (r.get("lam_threshold") or 0))):
            continue  # results-based auto-approval also replaces the regional deal-size approver
        e = roles.setdefault(r["lam_approverrole"], {"sequence": 999, "rules": [], "watch": []})
        watch = [dim, "Low-Case Margin"] if dim == "Contract Type" else ["Region", "Deal Value"] if dim == "Region" else [dim]
        for w in watch:
            if w not in e["watch"]:
                e["watch"].append(w)
        fires = (bool(rr) and (inputs.get("Deal Value") or 0) > (r.get("lam_threshold") or 0)) if dim == "Region" else \
            rule_fires(dim, r.get("lam_threshold"), inputs.get(dim), inputs)
        if fires:
            e["rules"].append(r["lam_name"])
            e["sequence"] = min(e["sequence"], r.get("lam_sequence") or 999)
    req = [(role, e) for role, e in roles.items() if e["rules"]]
    req.sort(key=lambda x: x[1]["sequence"])
    return [{"role": role, "rules": e["rules"], "inputs": {d: inputs.get(d) for d in sorted(e["watch"])}} for role, e in req]


_s3g_prev_mock_consumption = mock_sap_consumptionhistory


def mock_sap_consumptionhistory(req, fx):
    """SAP also returns each material's standard price (material valuation, MBEW-STPRS) as the unit cost of the forecast."""
    code, body = _s3g_prev_mock_consumption(req, fx)
    for p in body.get("parts") or []:
        prod = _q(f"products?$select=lam_unitcost,_lam_supersededby_value&$filter=productnumber eq '{_s(p['material'])}'&$top=1")
        if prod:
            p["standardCost"] = prod[0].get("lam_unitcost")
            p["costSource"] = f"Material valuation, plant {body.get('plant')} (standard price)"
    return code, body


_s3g_prev_apply_consumption = apply_sap_consumptionhistory


def apply_sap_consumptionhistory(log, req, res):
    """Customer parts list (pasted / uploaded from Excel on the Service Contract tab): forecast only the listed parts (a listed
    successor keeps its superseded predecessor's history) and report listed parts with no SAP consumption."""
    plist, unmatched = [], []
    try:
        cfg = json.loads(dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_serviceconfig").get("lam_serviceconfig") or "{}")
        plist = [p for p in ((cfg.get("input") or {}).get("partsList") or []) if p.get("part")]
        if plist:
            want = {p["part"].strip() for p in plist}
            keep = []
            for p in res.get("parts") or []:
                succ = None
                prod = _q(f"products?$select=_lam_supersededby_value&$filter=productnumber eq '{_s(p['material'])}'&$top=1")
                if prod and prod[0].get("_lam_supersededby_value"):
                    succ = dv("GET", f"products({prod[0]['_lam_supersededby_value']})?$select=productnumber").get("productnumber")
                if p["material"] in want or succ in want:
                    keep.append(p)
            seen = {p["material"] for p in keep}
            unmatched = sorted(want - seen)
            res = {**res, "parts": keep}
    except Exception:
        logging.exception("s3 parts list filter failed")
    out = _s3g_prev_apply_consumption(log, req, res)
    sap_cost = {p["material"]: p.get("standardCost") for p in res.get("parts") or [] if p.get("standardCost") is not None}
    try:
        qid = log["_lam_quote_value"]
        cfg = json.loads(dv("GET", f"quotes({qid})?$select=lam_serviceconfig").get("lam_serviceconfig") or "{}")
        r = cfg.get("result") or {}
        for l in r.get("lines") or []:
            if l.get("part") in sap_cost:
                l["unitCostSource"] = "SAP S/4HANA standard price"
        r["unitCostSource"] = "SAP S/4HANA material valuation (standard price) returned with the consumption history"
        if plist:
            fc = {l["part"]: l["forecast"] for l in r.get("lines") or []}
            r["partsList"] = [{"part": p["part"], "customerQty": p.get("qty"), "forecast": fc.get(p["part"]),
                               "status": "forecast from SAP history" if p["part"] in fc else "no SAP consumption on these tools (not forecast)"}
                              for p in plist]
        cfg["result"] = r
        dv("PATCH", f"quotes({qid})", {"lam_serviceconfig": json.dumps(cfg, indent=1, default=str)})
        for ql in _q(f"quotedetails?$select=quotedetailid,lam_waterfall&$filter=_quoteid_value eq {qid}"):
            try:
                wf = json.loads(ql.get("lam_waterfall") or "{}")
            except ValueError:
                continue
            if isinstance(wf, dict) and wf.get("kind") == "spares":
                for l in wf.get("lines") or []:
                    if l.get("part") in sap_cost:
                        l["unitCostSource"] = "SAP S/4HANA standard price"
                wf["unitCostSource"] = r["unitCostSource"]
                if plist:
                    wf["partsList"] = r["partsList"]
                dv("PATCH", f"quotedetails({ql['quotedetailid']})", {"lam_waterfall": json.dumps(wf, default=str)})
    except Exception:
        logging.exception("s3 parts list annotate failed")
    if not plist:
        return ((out or "") + " Unit cost: SAP standard price.")[:400]
    return (f"Customer parts list: {len(plist)} parts uploaded" + (f", {len(unmatched)} without SAP history ({', '.join(unmatched)})" if unmatched else "")
            + ". " + (out or ""))[:400]


INTERNAL.update({"services.createopportunity": services_createopportunity, "services.configure": services_configure,
                 "services.costmodel": services_costmodel, "services.sparesforecast": services_sparesforecast,
                 "services.accept": services_accept, "services.activate": services_activate,
                 "services.quoterelease": services_quoterelease, "services.revisequote": services_revisequote,
                 "services.contractsettings": services_contractsettings, "services.receivepo": services_receivepo,
                 "services.bookingcheck": services_bookingcheck, "services.renewalsweep": services_renewalsweep,
                 "icertis.negotiatedchange": icertis_negotiatedchange, "icertis.execute": icertis_execute})
BUILDERS.update({"icertis.contractassembly": build_icertis_contractassembly, "sapsm.activatecontract": build_sapsm_activatecontract})
MOCKS.update({"icertis.contractassembly": mock_icertis_contractassembly, "sapsm.activatecontract": mock_sapsm_activatecontract})
APPLY.update({"icertis.contractassembly": apply_icertis_contractassembly, "sap.createserviceorder": apply_sap_createserviceorder,
              "sapsm.activatecontract": apply_sapsm_activatecontract, "sap.consumptionhistory": apply_sap_consumptionhistory})
MOCKS.update({"sap.consumptionhistory": mock_sap_consumptionhistory})
