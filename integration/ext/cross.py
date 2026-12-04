# cross: POC cross-cutting non-functionals (package `cross`, scenes C.1-C.3). Runs inside lam_integration's globals.
#   C.1 agent acts as the user: Demo Control AskAs reads Dataverse impersonating the user who raised the request (MSCRMCallerID),
#       so security roles, record sharing and column security limit what the agent sees and says.
#   C.2 every agent action is stamped with the user it acted for (lam_agentaction.lam_actingfor = creator of the triggering log row).
#   C.3 failure drill: Demo Control ArmFailure makes the next SAP / Kinaxis call return 503 on every attempt -> Retrying -> Failed
#       (record held, spares case On Hold); Demo Control RetryLog re-sends the same request (idempotent) and the record completes.
import threading as _cx_threading

_CX = _cx_threading.local()
_CX_FAIL, _CX_FAIL_LOCK = {}, _cx_threading.Lock()
_CX_ME = {"id": None}
CX_PERSONA_APPID = "e6c2fbf3-1eb5-47cf-b83b-6eb247033002"
CX_DRILL_CASE = "DRILL-9503"
CX_AGENT_DEALDESK = 520000001
CX_ARMABLE = {"sap": "SAP S/4HANA", "kinaxis": "Kinaxis"}
CX_SECURED = {"opportunity": ["lam_margin", "lam_costatapproval"], "product": ["lam_unitcost", "lam_traderestriction"],
              "quotedetail": ["lam_linecost"]}

_cx_dv = dv
_cx_orchestrate = orchestrate
_cx_call_mock = call_mock


def _cx_me():
    if not _CX_ME["id"]:
        try:
            _CX_ME["id"] = _cx_dv("GET", "WhoAmI")["UserId"]
        except Exception:  # noqa: BLE001
            return None
    return _CX_ME["id"]


def dv(method, path, body=None):
    actor = getattr(_CX, "actor", None)
    if (method == "POST" and actor and isinstance(body, dict) and path.split("?")[0] == "lam_agentactions"
            and "lam_ActingFor@odata.bind" not in body):
        try:
            return _cx_dv(method, path, dict(body, **{"lam_ActingFor@odata.bind": f"/systemusers({actor})"}))
        except RuntimeError as e:
            if "actingfor" not in str(e).lower():
                raise
    return _cx_dv(method, path, body)


def dv_as(user_id, method, path, body=None):
    """Dataverse call impersonating user_id: their roles, shares and column security apply (secured columns come back null)."""
    h = {"Authorization": "Bearer " + dv_token(), "Content-Type": "application/json", "Accept": "application/json",
         "OData-Version": "4.0", "OData-MaxVersion": "4.0", "Prefer": 'odata.include-annotations="*"', "MSCRMCallerID": user_id}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{DV}/api/data/v9.2/{urllib.parse.quote(path, safe='/()=?&$,@:*')}", data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Dataverse (as {user_id}) {method} {path} -> {e.code}: {e.read().decode()[:300]}")


def orchestrate(log_id):
    prev = (getattr(_CX, "actor", None), getattr(_CX, "log_id", None))
    try:
        row = _cx_dv("GET", f"lam_integrationlogs({log_id})?$select=_createdby_value")
        actor = row.get("_createdby_value")
        _CX.actor = actor if actor and actor != _cx_me() else prev[0]
    except Exception:  # noqa: BLE001
        _CX.actor = prev[0]
    _CX.log_id = log_id
    try:
        return _cx_orchestrate(log_id)
    finally:
        _CX.actor, _CX.log_id = prev
        with _CX_FAIL_LOCK:
            armed = _CX_FAIL.pop(log_id, None)
        if armed:
            _cx_hold(log_id, armed)


# ------------------------------------------------------------------ C.3 failure drill
def _cx_take_arm(system):
    rows = _q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request&$filter=lam_system eq {SYSTEM['Demo Control']} and "
              f"lam_operation eq 'ArmFailure' and lam_logstatus eq {LOG['Acknowledged']}&$orderby=createdon asc")
    for r in rows:
        try:
            if json.loads(r.get("lam_request") or "{}").get("system", "sap").lower() == system:
                return r["lam_integrationlogid"]
        except ValueError:
            continue
    return None


def call_mock(key, body, attempt):
    system = key.split(".")[0]
    log_id = getattr(_CX, "log_id", None)
    if log_id and system in CX_ARMABLE:
        with _CX_FAIL_LOCK:
            armed = _CX_FAIL.get(log_id)
        if attempt == 1 and not armed:
            arm = _cx_take_arm(system)
            if arm:
                me = _cx_dv("GET", f"lam_integrationlogs({log_id})?$select=lam_name")
                _cx_dv("PATCH", f"lam_integrationlogs({arm})", {
                    "lam_logstatus": LOG["Completed"], "lam_httpstatus": 200,
                    "lam_businessstate": f"Fired: {me.get('lam_name')} received HTTP 503 on every attempt (log {log_id})."[:400]})
                armed = {"arm": arm, "key": key}
                with _CX_FAIL_LOCK:
                    _CX_FAIL[log_id] = armed
        if armed:
            time.sleep(0.3)
            return 503, {"error": {"code": "503", "message": f"{CX_ARMABLE[system]} service unavailable (injected by the Demo Control failure drill)",
                                   "injected": True, "armLogId": armed["arm"], "attempt": attempt}}, 300, f"{MOCK_BASE}/{key.replace('.', '/')}"
    return _cx_call_mock(key, body, attempt)


def _cx_hold(log_id, armed):
    """After an injected failure: the record stays held for manual retry; a spares case goes On Hold."""
    log = _cx_dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_name,_lam_incident_value,lam_retrycount")
    if log.get("lam_logstatus") != LOG["Failed"]:
        return
    sysname = CX_ARMABLE[armed["key"].split(".")[0]]
    note = (f"Held: {sysname} returned 503 on all {int(log.get('lam_retrycount') or 0) + 1} attempts. Nothing was posted twice; the D365 record "
            f"keeps its state and waits for Retry (Command Center > Failure drill or Demo Control RetryLog).")
    _cx_dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": note[:400]})
    cid = log.get("_lam_incident_value")
    if cid:
        try:
            _cx_dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["On Hold"]})
            _cx_dv("POST", "annotations", {"subject": f"Integration hold: {log.get('lam_name')}", "notetext": note,
                                           "objectid_incident@odata.bind": f"/incidents({cid})"})
        except Exception:  # noqa: BLE001
            logging.exception("cross: could not hold case %s", cid)


def cx_armfailure(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    system = (req.get("system") or "sap").lower()
    if system not in CX_ARMABLE:
        return _done(log_id, f"Unknown system '{system}'. Use sap or kinaxis.", failed=True)
    for old in _q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request&$filter=lam_system eq {SYSTEM['Demo Control']} and "
                  f"lam_operation eq 'ArmFailure' and lam_logstatus eq {LOG['Acknowledged']}"):
        if old["lam_integrationlogid"] != log_id and (json.loads(old.get("lam_request") or "{}").get("system") or "sap").lower() == system:
            _done(old["lam_integrationlogid"], "Superseded by a newer arm.")
    dv("PATCH", f"lam_integrationlogs({log_id})", {
        "lam_logstatus": LOG["Acknowledged"], "lam_httpstatus": 202,
        "lam_businessstate": f"Armed: the next {CX_ARMABLE[system]} call returns HTTP 503 on every retry (failure drill)."})


def cx_disarm(log_id, log):
    n = 0
    for old in _q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=lam_system eq {SYSTEM['Demo Control']} and "
                  f"lam_operation eq 'ArmFailure' and lam_logstatus eq {LOG['Acknowledged']}"):
        _done(old["lam_integrationlogid"], "Disarmed.")
        n += 1
    _done(log_id, f"Disarmed {n} pending failure drill(s).")


def _cx_drill_order(cid, sid=None):
    """Make the drill order sendable again: clear any SAP number and restore its line/case link if a demo reset removed them."""
    so = _q(f"salesorders?$select=salesorderid,lam_sapsoid,_lam_case_value&$filter=" +
            (f"salesorderid eq {sid}" if sid else f"_lam_case_value eq {cid} or contains(name,'{CX_DRILL_CASE}')") + "&$top=1")
    if not so:
        return None
    sid = so[0]["salesorderid"]
    if so[0].get("_lam_case_value") != cid:
        dv("PATCH", f"salesorders({sid})", {"lam_case@odata.bind": f"/incidents({cid})"})
    if so[0].get("lam_sapsoid"):
        dv("PATCH", f"salesorders({sid})", {"lam_sapsoid": None, "lam_releaseddate": None, "lam_orderstatus": 520000000,
                                            "name": f"Spares order (pending SAP) - case {CX_DRILL_CASE}"})
        dv("PATCH", f"incidents({cid})", {"lam_sapsoid": None, "lam_commitdate": None})
    lines = _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {sid}")
    if not lines:
        p = _q("products?$select=productid,_defaultuomid_value&$filter=productnumber eq '716-23455-021'&$top=1")
        if p:
            dv("POST", "salesorderdetails", {"lineitemnumber": 10, "quantity": 2, "ispriceoverridden": True, "priceperunit": 2000,
                                             "lam_pricesource": 520000003, "lam_linestatus": 520000001,
                                             "lam_entitlementresult": "List price (synthetic drill)",
                                             "salesorderid@odata.bind": f"/salesorders({sid})", "productid@odata.bind": f"/products({p[0]['productid']})",
                                             "uomid@odata.bind": f"/uoms({p[0]['_defaultuomid_value']})"})
    for s in _q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {sid}"):
        dv("DELETE", f"lam_shipments({s['lam_shipmentid']})")
    return sid


def cx_drill(log_id, log):
    """Queue a real SAP CreateSparesOrder for the synthetic drill case (seeded by seed_ext/cross.py)."""
    c = _q(f"incidents?$select=incidentid,title&$filter=lam_caseid eq '{CX_DRILL_CASE}'&$top=1")
    if not c:
        return _done(log_id, f"Drill case {CX_DRILL_CASE} not found - run the demo reset (gaps).", failed=True)
    cid = c[0]["incidentid"]
    if not _cx_drill_order(cid):
        return _done(log_id, f"Drill order for {CX_DRILL_CASE} not found - run the demo reset (gaps).", failed=True)
    dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["In Progress"]})
    n = new_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", cid)},
                state=f"Case {CX_DRILL_CASE}: spares order sent to SAP (failure drill).")
    _done(log_id, f"Drill order for case {CX_DRILL_CASE} sent to SAP S/4HANA (log {n['lam_integrationlogid']}).",
          {"targetLogId": n["lam_integrationlogid"], "caseId": cid})


def cx_retrylog(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    tid = req.get("logId")
    if not tid:
        return _done(log_id, "logId required", failed=True)
    t = dv("GET", f"lam_integrationlogs({tid})?$select=lam_name,lam_logstatus,lam_request,_lam_incident_value")
    if t.get("lam_logstatus") != LOG["Failed"]:
        return _done(log_id, f"{t.get('lam_name')} is not held (status {fv(t, 'lam_logstatus')}); nothing to retry.", failed=True)
    by = _cx_dv("GET", f"lam_integrationlogs({log_id})?$select=_createdby_value").get("_createdby_value@OData.Community.Display.V1.FormattedValue")
    patch = {"lam_logstatus": LOG["Sent"], "lam_businessstate": f"Manual retry by {by or 'user'}: re-sending the same request (same key, no duplicate)."}
    try:
        treq = json.loads(t.get("lam_request") or "{}")
        d = treq.get("_d365") or {}
        if d.get("orderId") and d.get("lineIds"):
            if t.get("_lam_incident_value") and not _q(f"salesorderdetails?$select=salesorderdetailid&$filter=salesorderdetailid eq {d['lineIds'][0]}"):
                _cx_drill_order(t["_lam_incident_value"], d["orderId"])
            cur = [x["salesorderdetailid"] for x in _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {d['orderId']}"
                                                         f"&$orderby=lineitemnumber asc")]
            if cur and cur != d["lineIds"] and len(cur) == len(d["lineIds"]):
                d["lineIds"] = cur
                patch["lam_request"] = json.dumps(treq, indent=2)
    except (ValueError, RuntimeError):
        logging.exception("cross: could not refresh retry line ids")
    dv("PATCH", f"lam_integrationlogs({tid})", patch)
    process({"entity": "lam_integrationlog", "id": tid})
    t = dv("GET", f"lam_integrationlogs({tid})?$select=lam_name,lam_logstatus,lam_businessstate")
    ok = t.get("lam_logstatus") == LOG["Completed"]
    _done(log_id, f"Retry of {t.get('lam_name')}: {fv(t, 'lam_logstatus')}. {t.get('lam_businessstate') or ''}", {"targetLogId": tid}, failed=not ok)


# ------------------------------------------------------------------ C.1 agent answers as the user
CX_ASK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply", "withheld", "confidence", "citations"],
                 "properties": {"reply": {"type": "string"}, "withheld": {"type": "string"}, "confidence": {"type": "number"},
                                "citations": {"type": "array", "items": {"type": "string"}}}}
CX_ASK_PROMPT = (
    "You are the Lam Deal Desk assistant answering a sales user's question inside Dynamics 365. You act AS THAT USER: the KNOWLEDGE "
    "below is everything Dataverse returned under the user's own security (roles, sharing, column security). Answer the QUESTION in at most "
    "7 short bullet lines using only that knowledge: first one line with the number of opportunities visible to the user (ACCESS.opportunitiesVisible, "
    "and that the top ACCESS.opportunitiesListed by value follow), then one line for EACH opportunity record in the knowledge, in the given order (name, value in $M, "
    "margin) and one line for export-controlled "
    "parts (part number, trade restriction, unit cost). Put record ids ONLY in 'citations' (copy each id exactly as given in the knowledge, "
    "e.g. 'opportunity:<guid>'; never cite USER, QUESTION or ACCESS), never in the reply text. "
    "A value shown as 'SECURED' was withheld by column security - say it is "
    "not available to this user, never estimate or infer it. A value shown as 'not recorded' is simply empty. "
    "Do not mention or guess about records that are not in the knowledge. "
    "In 'withheld' summarise in one sentence what this user cannot see (from ACCESS), without revealing any withheld value; use the exact "
    "numbers in ACCESS and never claim more hidden records than ACCESS.opportunitiesNotVisible / knowledgeNotVisible (if both are 0 and no "
    "columns are secured, say nothing is withheld). "
    "USER: {{user}}\nQUESTION: {{question}}\nACCESS: {{access}}")


def _cx_rows(uid, path):
    try:
        return dv_as(uid, "GET", path).get("value", []), None
    except RuntimeError as e:
        return [], str(e)[-160:]


def cx_askas(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    row = _cx_dv("GET", f"lam_integrationlogs({log_id})?$select=_createdby_value")
    uid = row.get("_createdby_value")
    who = row.get("_createdby_value@OData.Community.Display.V1.FormattedValue") or "user"
    question = req.get("question") or "Summarise the open pipeline for my accounts with margin, and flag export-controlled items."
    acct = req.get("accountNumber")
    of = "statecode eq 0" + (f" and parentaccountid/accountnumber eq '{acct}'" if acct else "")
    opp_path = (f"opportunities?$select=name,estimatedvalue,lam_margin,lam_costatapproval,_parentaccountid_value,stepname&$filter={of}"
                "&$orderby=estimatedvalue desc&$top=25")
    prod_path = ("products?$select=productnumber,name,lam_unitcost,lam_traderestriction&$filter=lam_traderestriction ne null&$top=8")
    kb_path = "knowledgearticles?$select=title,articlepublicnumber,lam_accessrestriction&$filter=isrootarticle eq false&$top=200"
    opps, e1 = _cx_rows(uid, opp_path)
    all_prod = {p["productid"]: p for p in _q(prod_path)}
    # products are picked by what the service sees, so a secured filter column can't hide the row from the user's own read
    ids = " or ".join(f"productid eq {k}" for k in all_prod) or "productid eq null"
    prods, e2 = _cx_rows(uid, f"products?$select=productnumber,name,lam_unitcost,lam_traderestriction&$filter={ids}")
    kbs, e3 = _cx_rows(uid, kb_path)
    # what the service could see (never sent to the model) - only used to count what this user is NOT shown
    all_opps = _q(opp_path.replace("$top=25", "$top=200"))
    all_kb = _q(kb_path)
    cnt_path = f"opportunities?$select=opportunityid&$filter={of}&$count=true&$top=1"

    def _count(as_uid):
        try:
            r = dv_as(as_uid, "GET", cnt_path) if as_uid else _cx_dv("GET", cnt_path)
            return int(r.get("@odata.count") or 0)
        except Exception:  # noqa: BLE001
            return None
    secured = set()
    for o in opps:
        for c in CX_SECURED["opportunity"]:
            if o.get(c) is None and any(a["opportunityid"] == o["opportunityid"] and a.get(c) is not None for a in all_opps):
                secured.add(f"opportunity.{c}")
    for p in prods:
        for c in CX_SECURED["product"]:
            if p.get(c) is None and (all_prod.get(p["productid"]) or {}).get(c) is not None:
                secured.add(f"product.{c}")
    # true counts from $count queries (as the user and as the service), not the length of a capped page
    n_user, n_all = _count(uid), _count(None)
    n_user = len(opps) if n_user is None else n_user
    n_all = len(all_opps) if n_all is None else n_all
    hidden_opps = max(0, n_all - n_user)
    hidden_kb = max(0, len(all_kb) - len(kbs))
    listed = min(5, len(opps))
    ctx = [{"id": "opportunity:summary", "title": "Opportunities visible to this user",
            "text": f"{n_user} open opportunities visible to this user (count query); the top {listed} by value are listed below"}]
    for o in opps[:5]:
        m = o.get("lam_margin")
        ctx.append({"id": f"opportunity:{o['opportunityid']}", "title": o.get("name"),
                    "text": f"Account {fv(o, '_parentaccountid_value')}; value {o.get('estimatedvalue')}; stage {o.get('stepname')}; "
                            f"margin {('SECURED' if 'opportunity.lam_margin' in secured else 'not recorded') if m is None else str(m) + '%'}"})
    for p in prods:
        ctx.append({"id": f"product:{p['productid']}", "title": f"{p.get('productnumber')} {p.get('name')}",
                    "text": f"unit cost {'SECURED' if p.get('lam_unitcost') is None and 'product.lam_unitcost' in secured else p.get('lam_unitcost')}; "
                            f"trade restriction {'SECURED' if p.get('lam_traderestriction') is None and 'product.lam_traderestriction' in secured else p.get('lam_traderestriction')}"})
    ec = [k for k in kbs if fv(k, "lam_accessrestriction") == "Export Control"]
    ctx.append({"id": "kb:summary", "title": "Knowledge visible to this user",
                "text": f"{len(kbs)} articles; export-controlled articles visible: {len(ec)}"})
    access = {"opportunitiesVisible": n_user, "opportunitiesListed": listed, "opportunitiesNotVisible": hidden_opps, "knowledgeNotVisible": hidden_kb,
              "columnsSecured": sorted(secured), "errors": [e for e in (e1, e2, e3) if e]}

    def rules():
        def mg(o):
            if o.get("lam_margin") is not None:
                return f"{o['lam_margin']}%"
            return "not available to you (column security)" if "opportunity.lam_margin" in secured else "not recorded"
        lines = [f"- {n_user} open opportunities visible to you; top {listed} by value:"] + [f"- {o.get('name')}: ${(o.get('estimatedvalue') or 0) / 1e6:,.1f}M, margin {mg(o)}" for o in opps[:5]]
        for p in prods[:2]:
            cost = "not available to you (column security)" if p.get("lam_unitcost") is None and "product.lam_unitcost" in secured else f"${p.get('lam_unitcost') or 0:,.0f}"
            tr = "not available to you (column security)" if p.get("lam_traderestriction") is None and "product.lam_traderestriction" in secured else p.get("lam_traderestriction")
            lines.append(f"- Part {p.get('productnumber')}: trade restriction {tr}; unit cost {cost}")
        w = (f"{hidden_opps} opportunity(ies) and {hidden_kb} knowledge article(s) are outside your access; "
             f"secured columns: {', '.join(sorted(secured)) or 'none'}.")
        return {"reply": "\n".join(lines) or "No open opportunities are visible to you.", "withheld": w, "confidence": 0.9,
                "citations": [c["id"] for c in ctx[:6]]}

    data, path, res = ai_run("cross-askas", {"user": who, "question": question, "access": access}, rules, threshold=0.5,
                             context=ctx, prompt=CX_ASK_PROMPT, schema=CX_ASK_SCHEMA)
    prev_actor, _CX.actor = getattr(_CX, "actor", None), uid
    try:
        agent_action(f"Answered as {who}"[:100], CX_AGENT_DEALDESK, {"question": question, "actingAs": who, "access": access},
                     data["reply"] + "\n\nWithheld: " + data["withheld"], data.get("confidence") or 0.8,
                     ref=f"lam_integrationlog:{log_id}", **ai_audit(path, res))
    finally:
        _CX.actor = prev_actor
    _done(log_id, f"Answered as {who}: {n_user} opportunities visible, {hidden_opps} not visible, secured columns: "
                  f"{', '.join(sorted(secured)) or 'none'}.",
          {"actingAs": who, "actingUserId": uid, "question": question, "answer": data["reply"], "withheld": data["withheld"],
           "path": path, "access": access, "citations": data.get("citations")})


INTERNAL.update({"democontrol.armfailure": cx_armfailure, "democontrol.disarm": cx_disarm, "democontrol.drill": cx_drill,
                 "democontrol.retrylog": cx_retrylog, "democontrol.askas": cx_askas})
