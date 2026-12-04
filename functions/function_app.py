"""Lam Research demo - simulated Lam systems and the D365 integration orchestrator.

Flow:  Dataverse row (lam_integrationlog, status Sent)  --webhook-->  /api/dataverse/webhook  --queue-->
       orchestrate(): build request from the business record -> call /api/mock/<system>/<op> with retries ->
       write every attempt to the log row -> apply the result to D365 -> optionally chain the next call.
A slot request moved to "Submitted" creates its own Kinaxis log row, so users never touch the log directly.
"""
import datetime as dt
import hashlib
import json
import logging
import os
import time
import urllib.error
import urllib.request

import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

FIXTURES = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "mocks.json"), encoding="utf-8"))
DV = os.environ.get("DATAVERSE_URL", "").rstrip("/")
MOCK_BASE = os.environ.get("LAM_MOCK_BASE", "").rstrip("/")
MOCK_KEY = os.environ.get("LAM_MOCK_KEY", "")
MAX_ATTEMPTS = int(os.environ.get("LAM_MAX_ATTEMPTS", "4"))

SYSTEM = {"SAP S/4HANA": 520000000, "SAP Service Mgmt": 520000001, "Kinaxis": 520000002, "Informatica MDM": 520000003,
          "Icertis": 520000004, "Workday Adaptive": 520000005}
SYSTEM_NAME = {v: k for k, v in SYSTEM.items()}
SYSTEM_SLUG = {520000000: "sap", 520000001: "sapsm", 520000002: "kinaxis", 520000003: "mdm", 520000004: "icertis", 520000005: "workday"}
LOG = {"Sent": 520000000, "Acknowledged": 520000001, "Failed": 520000002, "Retrying": 520000003, "Completed": 520000004}
SLOT = {"Draft": 520000000, "Submitted": 520000001, "Committed": 520000002, "Changed": 520000003, "Rejected": 520000004, "Approved": 520000005}
DEAL = {"Draft": 520000000, "In Approval": 520000001, "Approved": 520000002, "Reopened": 520000003, "Rejected": 520000004}
OUTBOUND = 520000000


# ------------------------------------------------------------------ Dataverse client (managed identity)
_token = {"value": None, "exp": 0}


def dv_token():
    if _token["value"] and _token["exp"] > time.time() + 120:
        return _token["value"]
    url = f"{os.environ['IDENTITY_ENDPOINT']}?resource={DV}&api-version=2019-08-01"
    req = urllib.request.Request(url, headers={"X-IDENTITY-HEADER": os.environ["IDENTITY_HEADER"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = json.load(r)
    _token.update(value=t["access_token"], exp=int(t["expires_on"]))
    return t["access_token"]


def dv(method, path, body=None):
    h = {"Authorization": "Bearer " + dv_token(), "Content-Type": "application/json", "Accept": "application/json",
         "OData-Version": "4.0", "OData-MaxVersion": "4.0", "Prefer": 'odata.include-annotations="*"'}
    if method == "POST":
        h["Prefer"] += ",return=representation"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{DV}/api/data/v9.2/{path}", data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Dataverse {method} {path} -> {e.code}: {e.read().decode()[:400]}")


def fv(rec, name):
    """Formatted value of a column (choice label / lookup name)."""
    return rec.get(f"{name}@OData.Community.Display.V1.FormattedValue")


def new_log(system, operation, regarding, request=None, state=None):
    body = {"lam_name": f"{system} {operation}", "lam_system": SYSTEM[system], "lam_operation": operation,
            "lam_direction": OUTBOUND, "lam_logstatus": LOG["Sent"], "lam_retrycount": 0}
    for col, (eset, rid) in regarding.items():
        body[f"{col}@odata.bind"] = f"/{eset}({rid})"
    if request is not None:
        body["lam_request"] = json.dumps(request, indent=2)
    if state:
        body["lam_businessstate"] = state
    return dv("POST", "lam_integrationlogs", body)


# ------------------------------------------------------------------ mocks
def stable_num(*parts, digits=7):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16) % (10 ** digits)


def mock_kinaxis_slotrequest(req, fx):
    reqdate = dt.date.fromisoformat(req["requestedDate"])
    ship = reqdate - dt.timedelta(days=fx["shipBeforeRequestedDays"])
    return 200, {"status": "COMMITTED", "kinaxisRef": f"KX-{stable_num(req['slotRequestId'], digits=6):06d}",
                 "slotRequestId": req["slotRequestId"], "committedShipDate": ship.isoformat(),
                 "slotWeek": f"{ship.isocalendar()[0]}-W{ship.isocalendar()[1]:02d}", "buildLocation": fx["buildLocation"],
                 "message": "Slot committed against tool build plan."}


def mock_sap_createsalesorder(req, fx):
    so = f"{stable_num(req['quoteVersion'], req.get('poNumber', ''), digits=7) + 1000000:07d}"
    return 201, {"SalesOrder": so, "SalesOrganization": fx["salesOrg"], "DistributionChannel": fx["distributionChannel"],
                 "SoldToParty": req.get("soldTo"), "PurchaseOrderByCustomer": req.get("poNumber"),
                 "RequestedDeliveryDate": req.get("committedShipDate"), "OverallSDProcessStatus": "A",
                 "to_Item": [{"SalesOrderItem": f"{(i + 1) * 10:06d}", "Material": l.get("material"), "RequestedQuantity": l.get("qty")}
                             for i, l in enumerate(req.get("items", []))]}


def mock_sap_getcost(req, fx):
    deal = fx["deals"].get(req.get("dealId"))
    phase = "current" if req.get("dealStatus") == "Approved" else "analysis"
    if deal:
        cost, cur = deal[phase], deal["currency"]
    else:
        cost, cur = round(float(req.get("dealValue") or 0) * fx["defaultCostRatio"], 2), req.get("currency", "USD")
    return 200, {"dealId": req.get("dealId"), "costingVariant": "PPC1", "costingDate": dt.date.today().isoformat(),
                 "totalStandardCost": cost, "currency": cur, "costBasis": phase}


def mock_mdm_customerrequest(req, fx):
    dup = fx["duplicates"].get(req.get("name"))
    if dup:
        return 200, {"status": "DUPLICATE_SUSPECTED", "matchedCustomerId": dup, "rule": "Alias / name match",
                     "message": "Request blocked: possible duplicate of existing customer."}
    return 200, {"status": "PROSPECT", "customerId": f"{stable_num(req.get('name'), digits=6) + 200000}", "sanctionCheck": "Clear"}


MOCKS = {"kinaxis.slotrequest": mock_kinaxis_slotrequest, "sap.createsalesorder": mock_sap_createsalesorder,
         "sap.getcost": mock_sap_getcost, "mdm.customerrequest": mock_mdm_customerrequest}


@app.route(route="mock/{system}/{operation}", methods=["POST"])
def mock(req: func.HttpRequest) -> func.HttpResponse:
    key = f"{req.route_params['system']}.{req.route_params['operation']}".lower()
    if key not in MOCKS:
        return func.HttpResponse(json.dumps({"error": "NOT_FOUND", "operation": key}), status_code=404, mimetype="application/json")
    fx = FIXTURES.get(key, {})
    body = req.get_json()
    attempt = int(req.headers.get("x-lam-attempt", "1"))
    fail_first = int(body.get("simulateFailures", fx.get("failFirst", 0)))
    if attempt <= fail_first:
        return func.HttpResponse(json.dumps(fx.get("failBody", {"error": "SIMULATED_FAILURE"})),
                                 status_code=fx.get("failStatus", 503), mimetype="application/json")
    status, out = MOCKS[key](body, fx)
    return func.HttpResponse(json.dumps(out), status_code=status, mimetype="application/json")


# ------------------------------------------------------------------ request builders (from D365 data)
def build_kinaxis_slotrequest(log):
    sr = dv("GET", f"lam_slotrequests({log['_lam_slotrequest_value']})?$select=lam_name,lam_requesteddate"
                   "&$expand=lam_quote($select=name,quotenumber,lam_quoteversionid),lam_opportunity($select=lam_oppid,name)")
    opp = sr.get("lam_opportunity") or {}
    q = sr.get("lam_quote") or {}
    return {"slotRequestId": sr["lam_name"], "requestedDate": sr.get("lam_requesteddate") or (dt.date.today() + dt.timedelta(days=270)).isoformat(),
            "opportunityId": opp.get("lam_oppid"), "quoteVersion": q.get("lam_quoteversionid") or q.get("quotenumber"),
            "description": opp.get("name")}


def build_sap_createsalesorder(log):
    sr = dv("GET", f"lam_slotrequests({log['_lam_slotrequest_value']})?$select=lam_name,lam_committedshipdate"
                   "&$expand=lam_quote($select=quotenumber,lam_quoteversionid,_customerid_value),lam_opportunity($select=lam_oppid)")
    q = sr.get("lam_quote") or {}
    items = []
    if q:
        lines = dv("GET", f"quotedetails?$select=quantity,productdescription&$filter=_quoteid_value eq {q['quoteid']}"
                          "&$expand=productid($select=productnumber)")["value"]
        items = [{"material": (l.get("productid") or {}).get("productnumber") or l.get("productdescription"), "qty": l.get("quantity")} for l in lines]
    sold = None
    if q.get("_customerid_value"):
        acct = dv("GET", f"accounts({q['_customerid_value']})?$select=lam_sapsoldto,lam_mdmid")
        sold = acct.get("lam_sapsoldto") or acct.get("lam_mdmid")
    return {"quoteVersion": q.get("lam_quoteversionid") or q.get("quotenumber"), "opportunityId": (sr.get("lam_opportunity") or {}).get("lam_oppid"),
            "slotRequestId": sr["lam_name"], "committedShipDate": sr.get("lam_committedshipdate"), "soldTo": sold, "items": items}


def build_sap_getcost(log):
    o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select=lam_oppid,estimatedvalue,lam_dealstatus,lam_approveddealvalue"
                  "&$expand=transactioncurrencyid($select=isocurrencycode)")
    return {"dealId": o.get("lam_oppid"), "dealStatus": fv(o, "lam_dealstatus"),
            "dealValue": o.get("lam_approveddealvalue") or o.get("estimatedvalue"),
            "currency": (o.get("transactioncurrencyid") or {}).get("isocurrencycode", "USD")}


def build_mdm_customerrequest(log):
    a = dv("GET", f"accounts({log['_lam_account_value']})?$select=name,address1_country,address1_city")
    return {"name": a["name"], "country": a.get("address1_country"), "city": a.get("address1_city"), "requestType": "NEW_CUSTOMER"}


BUILDERS = {"kinaxis.slotrequest": build_kinaxis_slotrequest, "sap.createsalesorder": build_sap_createsalesorder,
            "sap.getcost": build_sap_getcost, "mdm.customerrequest": build_mdm_customerrequest}


# ------------------------------------------------------------------ result handlers (write back + chain)
def apply_kinaxis_slotrequest(log, req, res):
    sid = log["_lam_slotrequest_value"]
    dv("PATCH", f"lam_slotrequests({sid})", {"lam_slotstatus": SLOT["Committed"], "lam_committedshipdate": res["committedShipDate"],
                                             "lam_kinaxisref": res["kinaxisRef"], "lam_buildlocation": res["buildLocation"]})
    sr = dv("GET", f"lam_slotrequests({sid})?$select=_lam_opportunity_value,_lam_quote_value")
    if sr.get("_lam_opportunity_value"):
        dv("PATCH", f"opportunities({sr['_lam_opportunity_value']})", {"lam_committedshipdate": res["committedShipDate"]})
    reg = {"lam_slotrequest": ("lam_slotrequests", sid)}
    if sr.get("_lam_opportunity_value"):
        reg["lam_opportunity"] = ("opportunities", sr["_lam_opportunity_value"])
    if sr.get("_lam_quote_value"):
        reg["lam_quote"] = ("quotes", sr["_lam_quote_value"])
    new_log("SAP S/4HANA", "CreateSalesOrder", reg, state="Slot committed; waiting for SAP sales order before slot approval.")
    return f"Slot committed: ship {res['committedShipDate']} from {res['buildLocation']} ({res['kinaxisRef']})."


def apply_sap_createsalesorder(log, req, res):
    so = res["SalesOrder"]
    sid = log.get("_lam_slotrequest_value")
    if sid:
        dv("PATCH", f"lam_slotrequests({sid})", {"lam_slotstatus": SLOT["Approved"], "lam_approveddate": dt.date.today().isoformat()})
    if log.get("_lam_opportunity_value"):
        dv("PATCH", f"opportunities({log['_lam_opportunity_value']})", {"lam_orderreference": so, "lam_slottingapproval": 520000001})
    return f"SAP sales order {so} created; slot approved."


def apply_sap_getcost(log, req, res):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select=lam_dealstatus,lam_costatapproval,lam_costsnapshot")
    cost = res["totalStandardCost"]
    if o.get("lam_dealstatus") == DEAL["Approved"]:
        base = o.get("lam_costatapproval") or o.get("lam_costsnapshot") or 0
        diff = round(cost - base, 2)
        if abs(diff) >= 1:
            dv("PATCH", f"opportunities({oid})", {"lam_costdifference": diff, "lam_dealstatus": DEAL["Reopened"],
                                                  "lam_gatestatus": f"Deal reopened: SAP S/4 cost changed by {diff:,.0f} "
                                                                    f"({base:,.0f} -> {cost:,.0f}). Affected approvers must re-approve."})
            return f"Cost changed by {diff:,.0f} after approval; deal reopened."
        return "Cost unchanged since approval."
    dv("PATCH", f"opportunities({oid})", {"lam_costsnapshot": cost})
    return f"Cost snapshot {cost:,.0f} {res['currency']} recorded for deal analysis."


def apply_mdm_customerrequest(log, req, res):
    aid = log["_lam_account_value"]
    if res["status"] == "DUPLICATE_SUSPECTED":
        dv("PATCH", f"accounts({aid})", {"lam_customerstatus": 520000002})
        return f"Blocked as possible duplicate of {res['matchedCustomerId']}."
    dv("PATCH", f"accounts({aid})", {"lam_mdmid": res["customerId"], "lam_customerstatus": 520000000})
    return f"Prospect created in MDM: {res['customerId']}."


APPLY = {"kinaxis.slotrequest": apply_kinaxis_slotrequest, "sap.createsalesorder": apply_sap_createsalesorder,
         "sap.getcost": apply_sap_getcost, "mdm.customerrequest": apply_mdm_customerrequest}


# ------------------------------------------------------------------ orchestrator
def call_mock(key, body, attempt):
    system, op = key.split(".")
    url = f"{MOCK_BASE}/{system}/{op}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-lam-attempt": str(attempt), "x-functions-key": MOCK_KEY})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}"), int((time.time() - t0) * 1000), url
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
        try:
            payload = json.loads(txt)
        except ValueError:
            payload = {"raw": txt}
        return e.code, payload, int((time.time() - t0) * 1000), url


def orchestrate(log_id):
    log = dv("GET", f"lam_integrationlogs({log_id})")
    if log.get("lam_logstatus") != LOG["Sent"]:
        return
    key = f"{SYSTEM_SLUG[log['lam_system']]}.{log['lam_operation']}".lower()
    if key not in BUILDERS:
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"], "lam_response": f"No handler for {key}"})
        return
    req = json.loads(log["lam_request"]) if log.get("lam_request") else BUILDERS[key](log)
    corr = log.get("lam_correlationid") or log_id
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_request": json.dumps(req, indent=2), "lam_correlationid": corr,
                                                   "lam_logstatus": LOG["Acknowledged"]})
    attempts, total_ms = [], 0
    for n in range(1, MAX_ATTEMPTS + 1):
        status, body, ms, url = call_mock(key, req, n)
        total_ms += ms
        attempts.append({"attempt": n, "at": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "httpStatus": status,
                         "durationMs": ms, "body": body})
        ok = 200 <= status < 300
        if ok or n == MAX_ATTEMPTS:
            break
        wait = 2 ** n
        dv("PATCH", f"lam_integrationlogs({log_id})", {
            "lam_logstatus": LOG["Retrying"], "lam_retrycount": n, "lam_httpstatus": status, "lam_endpoint": url,
            "lam_response": json.dumps({"attempts": attempts}, indent=2),
            "lam_businessstate": log.get("lam_businessstate") or f"Held: waiting for {SYSTEM_NAME[log['lam_system']]} (retry in {wait}s)."})
        time.sleep(wait)
    update = {"lam_retrycount": len(attempts) - 1, "lam_httpstatus": status, "lam_endpoint": url, "lam_durationms": total_ms,
              "lam_response": json.dumps({"final": body, "attempts": attempts}, indent=2)}
    if ok:
        try:
            outcome = APPLY[key](log, req, body)
            update.update(lam_logstatus=LOG["Completed"], lam_businessstate=outcome)
        except Exception as e:  # result could not be applied in D365
            logging.exception("apply failed")
            update.update(lam_logstatus=LOG["Failed"], lam_businessstate=f"Response received but D365 update failed: {e}"[:400])
    else:
        update.update(lam_logstatus=LOG["Failed"], lam_businessstate=f"Failed after {len(attempts)} attempts; record stays held for manual retry.")
    dv("PATCH", f"lam_integrationlogs({log_id})", update)


# ------------------------------------------------------------------ Dataverse webhook -> queue
@app.route(route="dataverse/webhook", methods=["POST"])
@app.queue_output(arg_name="msg", queue_name="lam-integration", connection="AzureWebJobsStorage")
def webhook(req: func.HttpRequest, msg: func.Out[str]) -> func.HttpResponse:
    ctx = req.get_json()
    msg.set(json.dumps({"entity": ctx.get("PrimaryEntityName"), "id": ctx.get("PrimaryEntityId"), "message": ctx.get("MessageName"),
                        "correlationId": ctx.get("CorrelationId")}))
    return func.HttpResponse(status_code=202)


@app.queue_trigger(arg_name="item", queue_name="lam-integration", connection="AzureWebJobsStorage")
def process(item: func.QueueMessage) -> None:
    m = json.loads(item.get_body().decode())
    logging.info("lam-integration %s", m)
    if m["entity"] == "lam_integrationlog":
        orchestrate(m["id"])
    elif m["entity"] == "lam_slotrequest":
        sr = dv("GET", f"lam_slotrequests({m['id']})?$select=lam_slotstatus,_lam_opportunity_value,_lam_quote_value")
        if sr.get("lam_slotstatus") != SLOT["Submitted"]:
            return
        reg = {"lam_slotrequest": ("lam_slotrequests", m["id"])}
        if sr.get("_lam_opportunity_value"):
            reg["lam_opportunity"] = ("opportunities", sr["_lam_opportunity_value"])
        if sr.get("_lam_quote_value"):
            reg["lam_quote"] = ("quotes", sr["_lam_quote_value"])
        new_log("Kinaxis", "SlotRequest", reg, state="Slot request submitted; quote held until Kinaxis commits a ship date.")
