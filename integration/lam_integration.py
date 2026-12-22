"""Lam Research demo - simulated Lam systems and the D365 integration orchestrator.

Python standard library only (no build step) so it runs on a stock Python image in Azure Container Apps.

Flow:  Dataverse row (lam_integrationlog, status Sent)  --webhook-->  POST /api/dataverse/webhook  --work queue-->
       orchestrate(): build request from the business record -> call POST /api/mock/<system>/<op> with retries ->
       write every attempt to the log row -> apply the result to D365 -> optionally chain the next call.
A slot request moved to "Submitted" creates its own Kinaxis log row, so users never touch the log directly.
A sweeper also picks up any log row left in "Sent" (e.g. webhook missed), so processing is self-healing.

Env: DATAVERSE_URL, LAM_KEY (shared key for webhook + mocks), LAM_FIXTURES (mocks.json text),
     LAM_PUBLIC_BASE (optional), IDENTITY_ENDPOINT/IDENTITY_HEADER (managed identity, set by the platform),
     AOAI_ENDPOINT/AOAI_DEPLOYMENT/AOAI_EMBED_DEPLOYMENT/AOAI_REASONING, AI_MODE (ai|rules|shadow), AGENT_PACK (agents/*/prompt.md+schema.json).
"""
import base64
import concurrent.futures
import datetime as dt
import hashlib
import html as _html
import io
import json
import logging
import math
import os
import queue
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

FIXTURES = json.loads(os.environ.get("LAM_FIXTURES") or open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mocks.json"), encoding="utf-8").read())
DV = os.environ.get("DATAVERSE_URL", "").rstrip("/")
KEY = os.environ.get("LAM_KEY", "")
PORT = int(os.environ.get("PORT", "8080"))
_fqdn = os.environ.get("CONTAINER_APP_NAME") and os.environ.get("CONTAINER_APP_ENV_DNS_SUFFIX") and \
    f"https://{os.environ['CONTAINER_APP_NAME']}.{os.environ['CONTAINER_APP_ENV_DNS_SUFFIX']}"
PUBLIC_BASE = (os.environ.get("LAM_PUBLIC_BASE") or _fqdn or f"http://localhost:{PORT}").rstrip("/")
MOCK_BASE = PUBLIC_BASE + "/api/mock"
MAX_ATTEMPTS = int(os.environ.get("LAM_MAX_ATTEMPTS", "4"))

SYSTEM = {"SAP S/4HANA": 520000000, "SAP Service Mgmt": 520000001, "Kinaxis": 520000002, "Informatica MDM": 520000003,
          "Icertis": 520000004, "Workday Adaptive": 520000005, "Teamcenter": 520000006, "ComplianceQuest": 520000007, "Pricing Workflow": 520000009,
          "Equipment Intelligence": 520000011, "Power Automate Approvals": 520000013, "PO Intake Agent": 520000014,
          "Service Contract Engine": 520000015, "Deal Desk Agent": 520000016, "Spares Intake Agent": 520000017,
          "Field Service Agent": 520000018, "Spec Response Agent": 520000019, "Lifecycle Notice Agent": 520000020, "Demo Control": 520000021}
SYSTEM_NAME = {v: k for k, v in SYSTEM.items()}
SYSTEM_SLUG = {520000000: "sap", 520000001: "sapsm", 520000002: "kinaxis", 520000003: "mdm", 520000004: "icertis", 520000005: "workday",
               520000006: "teamcenter", 520000007: "cq", 520000009: "pricing", 520000011: "ei", 520000013: "approvals", 520000014: "poagent",
               520000015: "services", 520000016: "dealdesk", 520000017: "spares", 520000018: "fsagent", 520000019: "spec", 520000020: "lifecycle", 520000021: "democontrol"}
LOG = {"Sent": 520000000, "Acknowledged": 520000001, "Failed": 520000002, "Retrying": 520000003, "Completed": 520000004}
SLOT = {"Draft": 520000000, "Submitted": 520000001, "Committed": 520000002, "Changed": 520000003, "Rejected": 520000004, "Approved": 520000005}
DEAL = {"Draft": 520000000, "In Approval": 520000001, "Approved": 520000002, "Reopened": 520000003, "Rejected": 520000004}
CONFIG = {"Not Checked": 520000000, "Valid": 520000001, "Invalid": 520000002}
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


_OWNED = {"tasks": None, "incidents": ("customerid", "accounts"), "msdyn_workorders": ("serviceaccount", "accounts")}
_me = {}


def _app_user():
    if "id" not in _me:
        _me["id"] = _dv("GET", "WhoAmI")["UserId"]
    return _me["id"]


def _owner_of(eset, rid):
    """(entity set, id) of the owner of a record, or None when it is the integration's own app user."""
    r = _dv("GET", f"{eset}({rid})?$select=_ownerid_value")
    oid = r.get("_ownerid_value")
    if not oid or oid == _app_user():
        return None
    return ("teams" if r.get("_ownerid_value@Microsoft.Dynamics.CRM.lookuplogicalname") == "team" else "systemusers"), oid


def _default_owner(eset, body):
    """Records the agents create belong to a person: a case or WO to its customer account's owner, a task to the owner of the
    record it is regarding (falling back to that record's customer account owner)."""
    if any(k.startswith("ownerid") for k in body):
        return None
    if eset == "tasks":
        ref = next((v for k, v in body.items() if k.startswith("regardingobjectid") and k.endswith("@odata.bind")), None)
        m = re.match(r"/(\w+)\(([0-9a-f-]{36})\)", ref or "")
        if not m:
            return None
        own = _owner_of(m.group(1), m.group(2))
        if own or m.group(1) not in _OWNED:
            return own
        col = {"incidents": "_customerid_value", "msdyn_workorders": "_msdyn_serviceaccount_value"}[m.group(1)]
        acc = _dv("GET", f"{m.group(1)}({m.group(2)})?$select={col}").get(col)
        return _owner_of("accounts", acc) if acc else None
    nav, es = _OWNED[eset]
    ref = next((v for k, v in body.items() if nav in k.lower() and k.endswith("@odata.bind") and str(v).startswith(f"/{es}(")), "")
    m = re.match(r"/\w+\(([0-9a-f-]{36})\)", ref)
    return _owner_of(es, m.group(1)) if m else None


def dv(method, path, body=None):
    eset = path.split("?")[0]
    if method == "POST" and eset in _OWNED and isinstance(body, dict):
        try:
            own = _default_owner(eset, body)
        except Exception as e:  # noqa: BLE001 - ownership is cosmetic; never block the business write
            logging.warning("default owner for %s not resolved: %s", eset, e)
            own = None
        if own:
            try:
                return _dv(method, path, {**body, "ownerid@odata.bind": f"/{own[0]}({own[1]})"})
            except RuntimeError as e:
                logging.warning("create %s as owner %s failed, creating as the app user: %s", eset, own[1], e)
    return _dv(method, path, body)


def _dv(method, path, body=None):
    h = {"Authorization": "Bearer " + dv_token(), "Content-Type": "application/json", "Accept": "application/json",
         "OData-Version": "4.0", "OData-MaxVersion": "4.0", "Prefer": 'odata.include-annotations="*"'}
    if method == "POST":
        h["Prefer"] += ",return=representation"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{DV}/api/data/v9.2/{urllib.parse.quote(path, safe='/()=?&$,@:*')}", data=data, method=method, headers=h)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = r.read().decode()
                return json.loads(txt) if txt else {}
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:400]
            if method == "GET" and attempt < 3 and (e.code in (429, 503) or "0x80048551" in msg):
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"Dataverse {method} {path} -> {e.code}: {msg}")
        except (TimeoutError, urllib.error.URLError):
            if method == "GET" and attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            raise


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


# ------------------------------------------------------------------ AI foundation (agents/00-foundation/BLUEPRINT.md)
# Azure OpenAI Responses API over urllib with managed identity; every agent keeps its rules path as the fallback.
AOAI_ENDPOINT = os.environ.get("AOAI_ENDPOINT", "").rstrip("/")
AOAI_DEPLOYMENT = os.environ.get("AOAI_DEPLOYMENT", "chat")
AOAI_EMBED_DEPLOYMENT = os.environ.get("AOAI_EMBED_DEPLOYMENT", "embed")
AOAI_REASONING = os.environ.get("AOAI_REASONING", "low")
AI_MODE = (os.environ.get("AI_MODE") or "rules").lower()  # ai | rules | shadow
AGENT_PACK = json.loads(os.environ.get("AGENT_PACK") or "{}")
AI_PATH = {"AI": 520000000, "Rules fallback": 520000001, "Shadow": 520000002}
COG_SCOPE = "https://cognitiveservices.azure.com"
_ai_token = {"value": None, "exp": 0}
_ai_lock = threading.Lock()
MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class LlmResult:
    __slots__ = ("ok", "data", "confidence", "citations", "model", "latency_ms", "error", "prompt_version")

    def __init__(self, ok=False, data=None, confidence=0.0, citations=None, model=None, latency_ms=None, error=None, prompt_version=None):
        self.ok, self.data, self.confidence, self.citations = ok, data, confidence, citations or []
        self.model, self.latency_ms, self.error, self.prompt_version = model, latency_ms, error, prompt_version

    def __repr__(self):
        return f"LlmResult(ok={self.ok}, conf={self.confidence}, {self.latency_ms}ms, err={self.error!r})"


def ai_enabled():
    return AI_MODE in ("ai", "shadow") and bool(AOAI_ENDPOINT)


def ai_token():
    with _ai_lock:
        if _ai_token["value"] and _ai_token["exp"] > time.time() + 300:
            return _ai_token["value"]
        if os.environ.get("IDENTITY_ENDPOINT"):
            url = f"{os.environ['IDENTITY_ENDPOINT']}?resource={COG_SCOPE}&api-version=2019-08-01"
            req = urllib.request.Request(url, headers={"X-IDENTITY-HEADER": os.environ["IDENTITY_HEADER"]})
            with urllib.request.urlopen(req, timeout=30) as r:
                t = json.load(r)
            tok, exp = t["access_token"], int(t["expires_on"])
        else:  # local runs (agents/eval/run_eval.py) use the Azure CLI sign-in
            import subprocess
            p = subprocess.run(["az", "account", "get-access-token", "--resource", COG_SCOPE, "-o", "json"],
                               capture_output=True, text=True, shell=os.name == "nt", check=True)
            t = json.loads(p.stdout)
            tok, exp = t["accessToken"], int(t.get("expires_on") or time.time() + 1800)
        _ai_token.update(value=tok, exp=exp)
        return tok


def _fill(text, inputs):
    for k, v in inputs.items():
        text = text.replace("{{" + k + "}}", v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str))
    return text


def _aoai_post(body, timeout):
    req = urllib.request.Request(f"{AOAI_ENDPOINT}/openai/v1/responses", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + ai_token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def llm(agent_id, inputs, files=None, context=None, timeout=25.0, prompt=None, schema=None):
    """One structured call for an agent. Never raises: failures come back as ok=False so the caller uses its rules path.
    files: [(filename, bytes)] PDFs/images; context: [{id,title,text,url}] knowledge the answer may cite."""
    spec = AGENT_PACK.get(agent_id, {})
    prompt, schema = prompt or spec.get("prompt"), schema or spec.get("schema")
    version = spec.get("version")
    if not (AOAI_ENDPOINT and prompt and schema):
        return LlmResult(error="AI not configured" if not AOAI_ENDPOINT else f"no prompt/schema for {agent_id}", prompt_version=version)
    started = time.time()
    try:
        instructions = _fill(prompt, inputs)
        content = [] if "{{" in prompt else [{"type": "input_text", "text": "INPUT:\n" + json.dumps(inputs, ensure_ascii=False, default=str, indent=1)}]
        if context:
            kb = "\n\n".join(f"[{c['id']}] {c.get('title', '')}\n{c.get('text', '')}" for c in context)
            content.append({"type": "input_text", "text": "KNOWLEDGE (cite by id in citations; use nothing else):\n" + kb})
        for name, data in files or []:
            mime = MIME.get(os.path.splitext(name)[1].lower(), "application/octet-stream")
            url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
            content.append({"type": "input_image", "image_url": url} if mime.startswith("image/")
                           else {"type": "input_file", "filename": name, "file_data": url})
        if not content:
            content = [{"type": "input_text", "text": "Respond per the instructions."}]
        body = {"model": AOAI_DEPLOYMENT, "instructions": instructions, "store": False,
                "input": [{"role": "user", "content": content}],
                "text": {"format": {"type": "json_schema", "name": agent_id.replace("-", "_"), "schema": schema, "strict": True}}}
        if AOAI_REASONING:
            body["reasoning"] = {"effort": AOAI_REASONING}
        resp, last = None, None
        for attempt in range(3):
            try:
                resp = _aoai_post(body, timeout)
                break
            except urllib.error.HTTPError as e:
                msg = e.read().decode()[:400]
                last = f"HTTP {e.code}: {msg}"
                if e.code == 400 and "reasoning" in msg and "reasoning" in body:
                    body.pop("reasoning")
                    continue
                if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(min(float(e.headers.get("retry-after") or 2), 5))
                    continue
                break
            except (urllib.error.URLError, TimeoutError) as e:
                last = f"{type(e).__name__}: {e}"
                if attempt == 0:
                    continue
                break
        ms = int((time.time() - started) * 1000)
        if resp is None:
            logging.warning("llm %s failed: %s", agent_id, last)
            return LlmResult(error=last, latency_ms=ms, prompt_version=version)
        text = next((c.get("text") for o in resp.get("output", []) if o.get("type") == "message"
                     for c in o.get("content", []) if c.get("type") == "output_text"), None)
        if resp.get("status") != "completed" or not text:
            return LlmResult(error=f"status {resp.get('status')}: {resp.get('incomplete_details') or 'no output'}",
                             model=resp.get("model"), latency_ms=ms, prompt_version=version)
        data = json.loads(text)
        conf = float(data.get("confidence") or 0)
        cites = [c for c in data.get("citations") or [] if c]
        res = LlmResult(True, data, conf, cites, resp.get("model"), ms, None, version)
        known = {c["id"] for c in context or []}
        bad = [c for c in cites if c not in known]
        if bad:
            res.ok, res.error = False, f"cited unknown source(s): {bad}"
        empty = [f for f in spec.get("nonempty", []) if data.get(f) in (None, "", [], {})]
        if empty:
            res.ok, res.error = False, f"empty required field(s): {empty}"
        logging.info("llm %s ok=%s conf=%.2f %dms", agent_id, res.ok, conf, ms)
        return res
    except Exception as e:  # noqa: BLE001 - the contract is "never raises"
        logging.exception("llm %s error", agent_id)
        return LlmResult(error=f"{type(e).__name__}: {e}", latency_ms=int((time.time() - started) * 1000), prompt_version=version)


def ai_run(agent_id, inputs, rules_fn, threshold=0.7, **kw):
    """Standard agent pattern -> (data, path, res). rules: no call; ai: model then rules fallback; shadow: both, rules wins."""
    if not ai_enabled():
        return rules_fn(), "Rules fallback", None
    res = llm(agent_id, inputs, **kw)
    if AI_MODE == "shadow":
        return rules_fn(), "Shadow", res
    if res.ok and res.confidence >= threshold:
        return res.data, "AI", res
    return rules_fn(), "Rules fallback", res


def ai_audit(path, res):
    """agent_action() keyword arguments for an ai_run() outcome."""
    return {"path": path, "model": res.model if res else None, "latency": res.latency_ms if res else None,
            "citations": res.citations if res and res.citations else None, "prompt_version": res.prompt_version if res else None}


HEALTH_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply", "confidence", "citations"],
                 "properties": {"reply": {"type": "string"}, "confidence": {"type": "number"}, "citations": {"type": "array", "items": {"type": "string"}}}}


def ai_health():
    res = llm("health", {"ping": "pong"}, prompt="Reply with reply='ok', confidence=1, citations=[].", schema=HEALTH_SCHEMA)
    return {"ok": res.ok, "mode": AI_MODE, "deployment": AOAI_DEPLOYMENT, "model": res.model, "latencyMs": res.latency_ms,
            "error": res.error, "agents": sorted(AGENT_PACK)}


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


def _norm(name):
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _mdm_mastered():
    """Customers MDM already mastered in this org (e.g. a prospect created by an earlier request) also count as golden records."""
    try:
        return {a["name"]: a["lam_mdmid"] for a in _q("accounts?$select=name,lam_mdmid&$filter=lam_mdmid ne null and statecode eq 0") if a.get("name")}
    except Exception as e:  # noqa: BLE001 - MDM still answers from the fixture if Dataverse is unreachable
        logging.warning("mdm golden lookup failed: %s", e)
        return {}


def mock_mdm_customerrequest(req, fx):
    names = [req.get("name")] + list(req.get("aliases") or [])
    golden = {**_mdm_mastered(), **fx.get("goldenRecords", {}), **fx.get("duplicates", {})}
    own = req.get("existingCustomerId")
    for n in names:
        for gname, gid in golden.items():
            if gid != own and _norm(n) and _norm(n) == _norm(gname):
                rule = "Name match" if n == req.get("name") else f"Alias match ('{n}')"
                return 200, {"status": "DUPLICATE_SUSPECTED", "requestId": req.get("requestId"), "matchedCustomerId": gid,
                             "matchedName": gname, "rule": rule, "sanctionCheck": "Not run",
                             "message": f"Request blocked: {rule} with golden record {gid} ({gname})."}
    hit = next((w for w in fx.get("sanctionsWatch", []) if w.lower() in " ".join(n or "" for n in names).lower()), None)
    if hit:
        return 200, {"status": "SANCTIONS_REVIEW", "requestId": req.get("requestId"), "sanctionCheck": "Potential Match",
                     "message": f"Denied-party screening returned a potential match ('{hit}'); routed to Trade Compliance."}
    cid = own or f"{stable_num(req.get('name'), digits=5) + 200000}"
    return 200, {"status": "PROSPECT", "requestId": req.get("requestId"), "customerId": cid, "sanctionCheck": "Clear",
                 "message": "No duplicate found; denied-party screening clear. Prospect golden record created."}


def mock_mdm_activatecustomer(req, fx):
    if req.get("sanctionCheck") not in (None, "Clear"):
        return 200, {"status": "REJECTED", "customerId": req.get("customerId"),
                     "message": f"Cannot activate: sanctions screening is '{req.get('sanctionCheck')}'."}
    return 200, {"status": "ACTIVE", "customerId": req["customerId"], "sapSoldTo": f"{stable_num(req['customerId'], digits=3) + 500}",
                 "salesOrg": "1000", "creditLimit": 25000000, "message": "Customer activated in MDM and distributed to SAP S/4HANA (sold-to created)."}


def mock_sap_vccheck(req, fx):
    cfg = (req.get("configuration") or "").lower()
    model = next((m for m in fx["models"] if m["match"].lower() in cfg), None)
    if not model:
        return 200, {"status": "UNKNOWN_CONFIGURATION", "valid": False, "knowledgeBase": fx["knowledgeBase"],
                     "messages": [f"No SAP VC model matches configuration '{req.get('configuration')}'."], "options": []}
    msgs = [r["message"] for r in model.get("rules", []) if all(t.lower() in cfg for t in r["when"])]
    res = {"status": "INCONSISTENT" if msgs else "CONSISTENT", "valid": not msgs, "knowledgeBase": fx["knowledgeBase"],
           "material": model["material"], "messages": msgs or ["Configuration is consistent with SAP VC dependencies."],
           "options": model.get("options", []), "basePrice": model.get("basePrice")}
    rel = req.get("reliant")
    if rel:  # Reliant: the refurbished / used condition selects the pricing method
        meth = fx["reliantPricing"][rel["condition"]]
        res["pricing"] = []
        for it in req["items"]:
            new = fx["reliantPricing"]["newListByMaterial"].get(it["material"])
            if new:
                ref = round(new * meth["factor"] + meth["recertification"], -3)
                res["pricing"].append({"lineId": it.get("lineId"), "material": it["material"], "method": meth["method"], "newList": new,
                                       "factor": meth["factor"], "recertification": meth["recertification"], "referencePrice": ref,
                                       "discountVsNew": round((1 - ref / new) * 100, 1)})
    tool = req.get("installedTool")
    if tool:  # upgrade: check each kit against the tool's as-maintained configuration, and the IB record against the system of record
        cmap = fx["configurations"]
        res["lines"] = []
        for it in req["items"]:
            compat = [c.strip() for c in (it.get("compatibleConfigs") or "").split(";") if c.strip()]
            if not compat:
                continue
            ok = any(cmap.get(c, "").lower() == (tool.get("configAsMaintained") or "").lower() for c in compat)
            res["lines"].append({"lineId": it.get("lineId"), "material": it["material"], "status": "OK" if ok else "LOCKED",
                                 "reason": (f"Fits {tool['equipmentId']} as maintained ({tool.get('configAsMaintained')}); kit procedure {it.get('kitProcedure')}."
                                            if ok else f"Not compatible with {tool['equipmentId']} as maintained ({tool.get('configAsMaintained')}); "
                                                       f"requires {', '.join(cmap.get(c, c) for c in compat)}.")})
        rec = fx["asMaintained"].get(tool.get("equipmentId"))
        if rec:
            diffs = [f"{k}: D365 '{tool.get(f) or '-'}' vs {rec['source']} '{rec[k]}'" for k, f in (("bom", "bom"), ("installedUpgrades", "installedUpgrades"))
                     if (tool.get(f) or "").strip().lower() != rec[k].strip().lower()]
            res["installedBase"] = {"current": not diffs, "source": rec["source"], "differences": diffs, "record": rec}
        if any(l["status"] == "LOCKED" for l in res["lines"]):
            res.update(valid=False, status="INCONSISTENT")
            res["messages"] = [m for m in res["messages"] if "consistent" not in m.lower()] + \
                [f"{l['material']} locked: {l['reason']}" for l in res["lines"] if l["status"] == "LOCKED"]
    return 200, res


def _quarters(start, n):
    q = (start.month - 1) // 3
    return [f"{start.year + (q + i) // 4}-Q{(q + i) % 4 + 1}" for i in range(n)]


def mock_kinaxis_forecastupdate(req, fx):
    close = dt.date.fromisoformat(req.get("closeDate") or dt.date.today().isoformat())
    weight = fx["categoryWeight"].get(req["category"], 0)
    units = sum(int(l.get("qty") or 0) for l in req.get("items", [])) or 1
    return 200, {"status": "ACCEPTED", "scenario": fx["scenario"], "kinaxisRef": f"KXF-{stable_num(req['opportunityId'], req['category'], digits=6):06d}",
                 "demandType": "Firm" if req["category"] == "Commit" else "Forecast", "demandWeight": weight,
                 "demand": [{"bucket": b, "units": units if i == 0 else 0, "weightedUnits": round(units * weight, 2) if i == 0 else 0}
                            for i, b in enumerate(_quarters(close, 2))],
                 "message": f"{req['category']} demand loaded to scenario {fx['scenario']}; supply plan will re-run overnight."}


def mock_workday_forecastpublish(req, fx):
    close = dt.date.fromisoformat(req.get("closeDate") or dt.date.today().isoformat())
    value = float(req.get("value") or 0)
    weight = fx["categoryWeight"].get(req["category"], 0)
    return 200, {"status": "PUBLISHED", "planVersion": fx["planVersion"], "sheet": fx["sheet"],
                 "account": "Commit Revenue" if req["category"] == "Commit" else "Upside Revenue",
                 "period": _quarters(close, 1)[0], "amount": value, "weightedAmount": round(value * weight, 2),
                 "currency": req.get("currency", "USD"), "message": f"Revenue forecast updated in {fx['planVersion']}."}


MOCKS = {"kinaxis.slotrequest": mock_kinaxis_slotrequest, "sap.createsalesorder": mock_sap_createsalesorder,
         "sap.getcost": mock_sap_getcost, "mdm.customerrequest": mock_mdm_customerrequest, "sap.vccheck": mock_sap_vccheck,
         "mdm.activatecustomer": mock_mdm_activatecustomer, "kinaxis.forecastupdate": mock_kinaxis_forecastupdate,
         "workday.forecastpublish": mock_workday_forecastpublish}


def handle_mock(system, operation, body, attempt):
    key = f"{system}.{operation}".lower()
    if key not in MOCKS:
        return 404, {"error": "NOT_FOUND", "operation": key}
    fx = FIXTURES.get(key, {})
    fail_first = int(body.get("simulateFailures", fx.get("failFirst", 0)))
    if attempt <= fail_first:
        return fx.get("failStatus", 503), fx.get("failBody", {"error": "SIMULATED_FAILURE"})
    return MOCKS[key](body, fx)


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
    if log.get("_lam_booking_value"):
        return build_sap_createsalesorder_booking(log)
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


LEAD_COLS = ("companyname,lam_aliases,address1_country,address1_city,lam_mdmrequestid,lam_requeststatus,lam_sanctionsresult,"
             "_parentaccountid_value")


def _lead_account(ld):
    if ld.get("_parentaccountid_value"):
        return dv("GET", f"accounts({ld['_parentaccountid_value']})?$select=name,lam_mdmid,lam_customerstatus")
    return {}


def build_mdm_customerrequest(log):
    if log.get("_lam_lead_value"):
        ld = dv("GET", f"leads({log['_lam_lead_value']})?$select={LEAD_COLS}")
        aliases = [a.strip() for a in (ld.get("lam_aliases") or "").replace(";", ",").split(",") if a.strip()]
        return {"requestId": ld.get("lam_mdmrequestid"), "name": ld.get("companyname"), "aliases": aliases,
                "country": ld.get("address1_country"), "city": ld.get("address1_city"), "requestType": "NEW_CUSTOMER",
                "existingCustomerId": _lead_account(ld).get("lam_mdmid")}
    a = dv("GET", f"accounts({log['_lam_account_value']})?$select=name,address1_country,address1_city,lam_mdmid")
    return {"name": a["name"], "country": a.get("address1_country"), "city": a.get("address1_city"), "requestType": "NEW_CUSTOMER",
            "existingCustomerId": a.get("lam_mdmid")}


def build_mdm_activatecustomer(log):
    if log.get("_lam_lead_value"):
        ld = dv("GET", f"leads({log['_lam_lead_value']})?$select={LEAD_COLS}")
        a = _lead_account(ld)
        if not a.get("lam_mdmid"):
            raise RuntimeError(f"request {ld.get('lam_mdmrequestid')} has no prospect customer yet; submit it to MDM first")
        return {"requestId": ld.get("lam_mdmrequestid"), "customerId": a["lam_mdmid"], "name": a.get("name"),
                "sanctionCheck": fv(ld, "lam_sanctionsresult")}
    a = dv("GET", f"accounts({log['_lam_account_value']})?$select=name,lam_mdmid")
    return {"customerId": a.get("lam_mdmid"), "name": a.get("name")}


def build_sap_vccheck(log):
    q = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_quoteversionid,quotenumber,lam_configuration,_opportunityid_value")
    lines = dv("GET", f"quotedetails?$select=quotedetailid,quantity,productdescription,lam_toolconfiguration&$filter=_quoteid_value eq {q['quoteid']}"
                      "&$expand=productid($select=productnumber,name,lam_compatibleconfigs,lam_kitprocedure,lam_producttype)")["value"]
    req = {"quoteVersion": q.get("lam_quoteversionid") or q.get("quotenumber"), "configuration": q.get("lam_configuration"),
           "items": [{"lineId": l["quotedetailid"], "material": (l.get("productid") or {}).get("productnumber") or l.get("productdescription"),
                      "qty": l.get("quantity"), "characteristics": l.get("lam_toolconfiguration"),
                      "compatibleConfigs": (l.get("productid") or {}).get("lam_compatibleconfigs"),
                      "kitProcedure": (l.get("productid") or {}).get("lam_kitprocedure")} for l in lines]}
    if q.get("_opportunityid_value"):
        o = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=lam_oppid,lam_refurbished,lam_originalappnodefab,_lam_installedasset_value")
        if o.get("lam_refurbished"):
            req["reliant"] = {"condition": fv(o, "lam_refurbished"), "originalUse": o.get("lam_originalappnodefab")}
        if o.get("_lam_installedasset_value"):
            a = dv("GET", f"msdyn_customerassets({o['_lam_installedasset_value']})?$select=lam_equipmentid,lam_configasmaintained,"
                          "lam_asmaintainedbom,lam_installedupgrades,lam_serial")
            req["installedTool"] = {"equipmentId": a.get("lam_equipmentid"), "serial": a.get("lam_serial"),
                                    "configAsMaintained": a.get("lam_configasmaintained"), "bom": a.get("lam_asmaintainedbom"),
                                    "installedUpgrades": a.get("lam_installedupgrades"), "assetId": a["msdyn_customerassetid"],
                                    "opportunity": o.get("lam_oppid"), "opportunityId": q["_opportunityid_value"]}
    return req


FORECAST_CAT = {100000001: "Pipeline", 100000002: "Upside", 100000003: "Commit", 100000004: "Omitted", 100000005: "Won", 100000006: "Lost"}
OPP_FC_COLS = ("name,lam_oppid,estimatedvalue,estimatedclosedate,msdyn_forecastcategory,lam_publishedcategory,lam_forecastperiod,"
               "lam_forecastpublished,lam_committedshipdate,_customerid_value")


def build_forecast(log):
    o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select={OPP_FC_COLS}"
                  "&$expand=transactioncurrencyid($select=isocurrencycode)")
    a = dv("GET", f"accounts({o['_customerid_value']})?$select=name,lam_mdmid") if o.get("_customerid_value") else {}
    lines = dv("GET", f"opportunityproducts?$select=quantity,productdescription&$filter=_opportunityid_value eq {o['opportunityid']}"
                      "&$expand=productid($select=productnumber)")["value"]
    return {"opportunityId": o.get("lam_oppid"), "name": o.get("name"), "customerId": a.get("lam_mdmid"), "customer": a.get("name"),
            "category": FORECAST_CAT.get(o.get("msdyn_forecastcategory")), "previousCategory": o.get("lam_publishedcategory"),
            "period": o.get("lam_forecastperiod"), "closeDate": (o.get("estimatedclosedate") or "")[:10] or None,
            "value": o.get("estimatedvalue"), "currency": (o.get("transactioncurrencyid") or {}).get("isocurrencycode", "USD"),
            "shipDate": o.get("lam_committedshipdate"),
            "items": [{"material": (l.get("productid") or {}).get("productnumber") or l.get("productdescription"), "qty": l.get("quantity")}
                      for l in lines]}


BUILDERS = {"kinaxis.slotrequest": build_kinaxis_slotrequest, "sap.createsalesorder": build_sap_createsalesorder,
            "sap.getcost": build_sap_getcost, "mdm.customerrequest": build_mdm_customerrequest, "sap.vccheck": build_sap_vccheck,
            "mdm.activatecustomer": build_mdm_activatecustomer, "kinaxis.forecastupdate": build_forecast,
            "workday.forecastpublish": build_forecast}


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
    if log.get("_lam_booking_value"):
        return apply_sap_createsalesorder_booking(log, req, res)
    sid = log.get("_lam_slotrequest_value")
    if sid:
        dv("PATCH", f"lam_slotrequests({sid})", {"lam_slotstatus": SLOT["Approved"], "lam_approveddate": dt.date.today().isoformat()})
    if log.get("_lam_opportunity_value"):
        dv("PATCH", f"opportunities({log['_lam_opportunity_value']})", {"lam_orderreference": so, "lam_slottingapproval": 520000001})
    return f"SAP sales order {so} created; slot approved."


def apply_sap_getcost(log, req, res):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select=lam_dealstatus,lam_costatapproval,lam_costsnapshot,estimatedvalue,lam_approveddealvalue")
    cost = res["totalStandardCost"]
    value = o.get("estimatedvalue") or o.get("lam_approveddealvalue") or 0
    margin = round((value - cost) / value * 100, 2) if value else None
    if o.get("lam_dealstatus") == DEAL["Approved"]:
        base = o.get("lam_costatapproval") or o.get("lam_costsnapshot") or 0
        diff = round(cost - base, 2)
        if abs(diff) >= 1:
            dv("PATCH", f"opportunities({oid})", {"lam_costdifference": diff, "lam_dealstatus": DEAL["Reopened"],
                                                  "lam_costsnapshot": cost, "lam_margin": margin,
                                                  "lam_gatestatus": f"Deal reopened: SAP S/4 cost changed by {diff:,.0f} "
                                                                    f"({base:,.0f} -> {cost:,.0f}). Affected approvers must re-approve."})
            new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", oid)},
                    request={"reason": f"SAP S/4 cost changed by {diff:,.0f} after approval"},
                    state="Deal reopened; routing re-approval to affected approvers only.")
            return f"Cost changed by {diff:,.0f} after approval; deal reopened and sent for re-approval."
        return "Cost unchanged since approval."
    dv("PATCH", f"opportunities({oid})", {"lam_costsnapshot": cost, "lam_margin": margin})
    return f"Cost snapshot {cost:,.0f} {res['currency']} recorded for deal analysis."


REQ = {"Submitted": 520000000, "Duplicate Check": 520000001, "Sanctions Check": 520000002, "Prospect Created": 520000003,
       "Active": 520000004, "Rejected": 520000005}
SANCTIONS = {"Pending": 520000000, "Clear": 520000001, "Potential Match": 520000002, "Blocked": 520000003}
CUST = {"Prospect": 520000000, "Active": 520000001, "Blocked": 520000002, "Inactive": 520000003}


def apply_mdm_customerrequest_lead(log, req, res):
    lid = log["_lam_lead_value"]
    if res["status"] == "DUPLICATE_SUSPECTED":
        body = {"lam_requeststatus": REQ["Rejected"], "lam_currentapprover": "Master data steward (MDM)",
                "lam_duplicatecheckresult": f"{res['rule']}: possible duplicate of {res['matchedCustomerId']} ({res['matchedName']})"[:400]}
        dup = _q(f"accounts?$select=accountid&$filter=lam_mdmid eq '{_s(res['matchedCustomerId'])}'&$top=1")
        if dup:
            body["lam_duplicateof@odata.bind"] = f"/accounts({dup[0]['accountid']})"
        dv("PATCH", f"leads({lid})", body)
        return (f"Blocked by MDM: {res['rule']} with existing customer {res['matchedCustomerId']} ({res['matchedName']}). "
                "No prospect created; data steward to merge or reject.")
    if res["status"] == "SANCTIONS_REVIEW":
        dv("PATCH", f"leads({lid})", {"lam_requeststatus": REQ["Sanctions Check"], "lam_sanctionsresult": SANCTIONS["Potential Match"],
                                      "lam_duplicatecheckresult": "No duplicate found", "lam_currentapprover": "Trade compliance"})
        return res["message"]
    ld = dv("GET", f"leads({lid})?$select={LEAD_COLS}")
    aid = ld.get("_parentaccountid_value")
    if not aid:
        hit = _q(f"accounts?$select=accountid&$filter=lam_mdmid eq '{_s(res['customerId'])}'&$top=1")
        aid = hit[0]["accountid"] if hit else None
    if aid:
        dv("PATCH", f"accounts({aid})", {"lam_mdmid": res["customerId"]})
    else:
        aid = dv("POST", "accounts?$select=accountid", {
            "name": req["name"], "lam_mdmid": res["customerId"], "lam_customerstatus": CUST["Prospect"],
            "address1_country": req.get("country"), "address1_city": req.get("city"),
            "description": f"Created from MDM new customer request {req.get('requestId')} (Prospect: quote allowed, booking held until Active)."})["accountid"]
    dv("PATCH", f"leads({lid})", {"lam_requeststatus": REQ["Prospect Created"], "lam_sanctionsresult": SANCTIONS["Clear"],
                                  "lam_duplicatecheckresult": "No duplicate found", "lam_currentapprover": "Master data steward (MDM)",
                                  "parentaccountid@odata.bind": f"/accounts({aid})"})
    return f"Prospect {res['customerId']} ({req['name']}) created in MDM; sanctions clear. Quoting allowed; booking waits for activation."


def apply_mdm_activatecustomer(log, req, res):
    lid = log.get("_lam_lead_value")
    if res["status"] != "ACTIVE":
        if lid:
            dv("PATCH", f"leads({lid})", {"lam_currentapprover": "Trade compliance"})
        return res["message"]
    acct = _q(f"accounts?$select=accountid,name&$filter=lam_mdmid eq '{_s(res['customerId'])}'&$top=1")
    if not acct:
        raise RuntimeError(f"no account with customer ID {res['customerId']}")
    aid = acct[0]["accountid"]
    dv("PATCH", f"accounts({aid})", {"lam_customerstatus": CUST["Active"], "lam_sapsoldto": res["sapSoldTo"]})
    flt = f"_lam_account_value eq {aid}"
    if lid:
        dv("PATCH", f"leads({lid})", {"lam_requeststatus": REQ["Active"], "lam_currentapprover": None})
        flt = f"({flt} or _lam_customerrequest_value eq {lid})"
    held = _q(f"lam_bookings?$select=lam_bookingid,lam_ponumber&$filter=lam_bookingstatus eq {BOOKING['Held']} and {flt}")
    for b in held:
        dv("PATCH", f"lam_bookings({b['lam_bookingid']})", {"lam_bookingstatus": BOOKING["Validating"],
                                                             "lam_holdreason": "Customer activated in MDM; re-running PO intake."})
        new_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", b["lam_bookingid"])},
                state=f"Re-queued after MDM activated customer {res['customerId']}.")
    tail = (f" Released {len(held)} held PO(s) to the PO Intake Agent: " + ", ".join(b["lam_ponumber"] for b in held) + ".") if held else ""
    return f"{acct[0]['name']} ({res['customerId']}) is Active; SAP sold-to {res['sapSoldTo']}.{tail}"


def apply_mdm_customerrequest(log, req, res):
    if log.get("_lam_lead_value"):
        return apply_mdm_customerrequest_lead(log, req, res)
    aid = log["_lam_account_value"]
    if res["status"] == "DUPLICATE_SUSPECTED":
        dv("PATCH", f"accounts({aid})", {"lam_customerstatus": 520000002})
        return f"Blocked as possible duplicate of {res['matchedCustomerId']}."
    dv("PATCH", f"accounts({aid})", {"lam_mdmid": res["customerId"], "lam_customerstatus": 520000000})
    return f"Prospect created in MDM: {res['customerId']}."


def apply_sap_vccheck(log, req, res):
    lines = [f"{res['status']} (SAP VC knowledge base {res.get('knowledgeBase')})"] + [f"- {m}" for m in res["messages"]]
    if res.get("options"):
        lines += ["Option prices:"] + [f"- {o['name']}: {o['price']:,.0f}" for o in res["options"]]
    for p in res.get("pricing") or []:
        src = (f"{p['method']}: {p['factor']:.0%} of new list {p['newList']:,.0f} + recertification {p['recertification']:,.0f} "
               f"= {p['referencePrice']:,.0f} ({p['discountVsNew']}% below new)")
        lines += [f"Pricing method ({req['reliant']['condition']}, originally {req['reliant'].get('originalUse') or 'n/a'}):", f"- {p['material']}: {src}"]
        if p.get("lineId"):
            dv("PATCH", f"quotedetails({p['lineId']})", {"lam_refurbished": True, "lam_targetprice": p["referencePrice"],
                                                         "lam_targetpricesource": src[:100], "lam_discountpct": p["discountVsNew"]})
    for l in res.get("lines") or []:
        lines.append(f"- {l['material']}: {'OK' if l['status'] == 'OK' else 'LOCKED'} - {l['reason']}")
        if l.get("lineId"):
            dv("PATCH", f"quotedetails({l['lineId']})", {"description": (("" if l["status"] == "OK" else "LOCKED (SAP VC): ") + l["reason"])[:2000]})
    ib = res.get("installedBase")
    tool = req.get("installedTool") or {}
    if ib:
        lines.append(f"Installed base ({tool.get('equipmentId')}): " + ("current." if ib["current"] else
                     f"OUT OF DATE vs {ib['source']} - routed to the IB data steward."))
        lines += [f"- {d}" for d in ib["differences"]]
        if not ib["current"] and not _q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {tool['opportunityId']} "
                                        f"and statecode eq 0 and startswith(subject,'IB data steward')"):
            dv("POST", "tasks", {"subject": f"IB data steward: update equipment {tool['equipmentId']} as-maintained record"[:200],
                                 "description": f"SAP VC upgrade check for quote {req['quoteVersion']} found the D365 installed base out of date "
                                                f"vs {ib['source']}:\n" + "\n".join(ib["differences"]) +
                                                f"\nSource record: {json.dumps(ib['record'])}\nOwner: IB Data Steward",
                                 "lam_detectedby": "SAP VC upgrade check", "scheduledend": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
                                 f"{regarding_nav('task', 'opportunity')}@odata.bind": f"/opportunities({tool['opportunityId']})"})
    dv("PATCH", f"quotes({log['_lam_quote_value']})", {"lam_configstatus": CONFIG["Valid"] if res["valid"] else CONFIG["Invalid"],
                                                      "lam_configresult": "\n".join(lines)})
    out = ("Configuration valid in SAP VC." if res["valid"]
           else "Configuration invalid in SAP VC - quote held: " + "; ".join(res["messages"]))
    if res.get("pricing"):
        out += f" Reliant pricing applied: reference {res['pricing'][0]['referencePrice']:,.0f}."
    if ib and not ib["current"]:
        out += f" IB record for {tool.get('equipmentId')} out of date - routed to IB data steward."
    return out[:400]


def _append_publication(oid, line):
    o = dv("GET", f"opportunities({oid})?$select=lam_forecastpublished")
    text = "\n".join(filter(None, [line, o.get("lam_forecastpublished")]))
    return text[:20000]


def apply_kinaxis_forecastupdate(log, req, res):
    oid = log["_lam_opportunity_value"]
    stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    demand = ", ".join(f"{d['bucket']} {d['units']} units" for d in res["demand"] if d["units"])
    dv("PATCH", f"opportunities({oid})", {"lam_forecastpublished": _append_publication(
        oid, f"{stamp}  Kinaxis {res['kinaxisRef']}: {req['previousCategory'] or 'new'} -> {req['category']}, "
             f"{res['demandType']} demand {demand} in {res['scenario']}.")})
    new_log("Workday Adaptive", "ForecastPublish", {"lam_opportunity": ("opportunities", oid)}, request=req,
            state=f"Kinaxis accepted {req['category']} demand; publishing revenue forecast to Workday Adaptive.")
    return f"Kinaxis {res['kinaxisRef']}: {res['demandType']} demand for {req['opportunityId']} ({demand}) loaded to {res['scenario']}."


def apply_workday_forecastpublish(log, req, res):
    oid = log["_lam_opportunity_value"]
    stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    amount = f"{res['currency']} {res['amount']:,.0f}"
    dv("PATCH", f"opportunities({oid})", {"lam_publishedcategory": req["category"], "lam_forecastpublished": _append_publication(
        oid, f"{stamp}  Workday Adaptive {res['planVersion']}: {amount} to {res['account']} {res['period']}.")})
    return f"Workday Adaptive {res['planVersion']}: {amount} posted to {res['account']} for {res['period']}."


APPLY = {"kinaxis.slotrequest": apply_kinaxis_slotrequest, "sap.createsalesorder": apply_sap_createsalesorder,
         "sap.getcost": apply_sap_getcost, "mdm.customerrequest": apply_mdm_customerrequest, "sap.vccheck": apply_sap_vccheck,
         "mdm.activatecustomer": apply_mdm_activatecustomer, "kinaxis.forecastupdate": apply_kinaxis_forecastupdate,
         "workday.forecastpublish": apply_workday_forecastpublish}


# ------------------------------------------------------------------ deal approvals (Power Automate Approvals)
# Rules (lam_approvalrule) decide which approver roles a deal needs. Each role watches the inputs of all its rules.
# lam_approvalsnapshot on the deal stores what each role approved, so after a change only roles whose inputs moved re-approve.
APPLIES = {"Single Product Group": "Tool", "Across Product Groups": "Tool", "Services Only": "Services",
           "Refurbished and Upgrades Only": "Refurb/Used"}
DEAL_COLS = ("name,lam_oppid,estimatedvalue,lam_approveddealvalue,lam_costsnapshot,lam_costatapproval,lam_costdifference,"
             "lam_discountmax,lam_paymentterms,lam_contracttype,lam_dealtype,lam_dealstatus,lam_approvalsnapshot,_ownerid_value,"
             "lam_nonstandardclauses,lam_marginlow")
_env_cache = {}


def env_value(schema):
    hit = _env_cache.get(schema)
    if hit and hit[1] > time.time():
        return hit[0]
    d = dv("GET", f"environmentvariabledefinitions?$select=defaultvalue&$filter=schemaname eq '{schema}'"
                  "&$expand=environmentvariabledefinition_environmentvariablevalue($select=value)")["value"]
    val = None
    if d:
        vals = d[0].get("environmentvariabledefinition_environmentvariablevalue") or []
        val = (vals[0]["value"] if vals else None) or d[0].get("defaultvalue")
    _env_cache[schema] = (val, time.time() + 300)
    return val


def deal_inputs(o, cost=None):
    value = o.get("estimatedvalue") or o.get("lam_approveddealvalue") or 0
    cost = cost if cost is not None else (o.get("lam_costsnapshot") or o.get("lam_costatapproval") or 0)
    digits = "".join(ch for ch in (o.get("lam_paymentterms") or "") if ch.isdigit())
    return {"Deal Value": value, "Margin": round((value - cost) / value * 100, 2) if value else None,
            "Discount": o.get("lam_discountmax") or 0, "Payment Terms": int(digits) if digits else 0,
            "Contract Type": fv(o, "lam_contracttype"), "Low-Case Margin": o.get("lam_marginlow"),
            "Legal": len([ln for ln in (o.get("lam_nonstandardclauses") or "").splitlines() if ln.strip()]),
            "Price Band": price_band(o)}


def price_band(o):
    """S3 3.4: % the renewal rate on the deal's primary CID quote sits outside the band set at renewal generation (None = no band)."""
    if not o.get("opportunityid"):
        return None
    worst = None
    for c in _q(f"opportunities?$select=opportunityid,lam_pricemin,lam_pricemax&$filter=_lam_deal_value eq {o['opportunityid']} "
                "and lam_pricemax ne null"):
        lo, hi = c.get("lam_pricemin") or 0, c["lam_pricemax"]
        for qt in _q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {c['opportunityid']} and lam_isprimary eq true&$top=1"):
            for ln in _q(f"quotedetails?$select=priceperunit,description&$filter=_quoteid_value eq {qt['quoteid']}"):
                r = ln.get("priceperunit") or 0
                if "(priced per 1,000 RF-min)" in (ln.get("description") or ""):
                    r /= 1000
                out = (lo - r) / lo * 100 if r < lo and lo else (r - hi) / hi * 100 if r > hi else 0.0
                worst = max(worst or 0.0, round(out, 2))
    return worst


def is_results(v):
    return bool(v) and "result" in str(v).lower()


def rule_fires(dim, thr, v, inputs=None):
    thr = thr or 0
    if dim == "Discount":
        return thr > 0 and (v or 0) > thr
    if dim == "Margin":
        return v is not None and v < thr
    if dim == "Deal Value":
        return thr == 0 or (v or 0) < thr
    if dim == "Payment Terms":
        return (v or 0) > thr
    if dim == "Contract Type":
        # Lam rule for results-based contracts: threshold 0 = always route; otherwise route only when the
        # low-case (sensitivity) margin is missing or below the threshold, else the deal is auto-approved
        low = (inputs or {}).get("Low-Case Margin")
        return is_results(v) and (thr == 0 or low is None or low < thr)
    if dim == "Legal":
        return (v or 0) > 0  # number of non-standard clauses on the deal
    if dim == "Price Band":
        return v is not None and v > thr  # renewal rate outside the generated band by more than thr %
    return False  # Software Tier / Region: raised manually, not by deal figures


def results_auto(rules, applies, inputs):
    """The Lam results-based rule that auto-approves this deal (results-based, threshold > 0, low-case margin at or above it)."""
    if not is_results(inputs.get("Contract Type")):
        return None
    for r in rules:
        if (fv(r, "lam_appliesto") == applies and fv(r, "lam_dimension") == "Contract Type" and (r.get("lam_threshold") or 0) > 0
                and not rule_fires("Contract Type", r.get("lam_threshold"), inputs.get("Contract Type"), inputs)):
            return {"rule": r["lam_name"], "threshold": r["lam_threshold"], "low": inputs.get("Low-Case Margin")}
    return None


def required_roles(o, inputs, auto_out=None):
    applies = APPLIES.get(fv(o, "lam_dealtype"), "Tool")
    rules = dv("GET", "lam_approvalrules?$select=lam_name,lam_dimension,lam_threshold,lam_approverrole,lam_sequence,lam_appliesto"
                      "&$filter=statecode eq 0&$orderby=lam_sequence")["value"]
    auto = results_auto(rules, applies, inputs)
    if auto_out is not None and auto:
        auto_out.update(auto)
    roles = {}
    for r in rules:
        if fv(r, "lam_appliesto") != applies or not r.get("lam_approverrole"):
            continue
        dim = fv(r, "lam_dimension")
        if auto and dim == "Deal Value" and not (r.get("lam_threshold") or 0):
            continue  # results-based auto-approval replaces the always-on review steps; exception rules still apply
        e = roles.setdefault(r["lam_approverrole"], {"sequence": 999, "rules": [], "watch": []})
        for w in ([dim, "Low-Case Margin"] if dim == "Contract Type" else [dim]):
            if w not in e["watch"]:
                e["watch"].append(w)
        if rule_fires(dim, r.get("lam_threshold"), inputs.get(dim), inputs):
            e["rules"].append(r["lam_name"])
            e["sequence"] = min(e["sequence"], r.get("lam_sequence") or 999)
    req = [(role, e) for role, e in roles.items() if e["rules"]]
    req.sort(key=lambda x: x[1]["sequence"])
    return [{"role": role, "rules": e["rules"], "inputs": {d: inputs.get(d) for d in sorted(e["watch"])}} for role, e in req]


def load_snapshot(o):
    try:
        snap = json.loads(o.get("lam_approvalsnapshot") or "{}")
    except ValueError:
        snap = {}
    snap.setdefault("roles", {})
    snap.setdefault("pending", [])
    if not snap["roles"] and not snap.get("autoApproved") and o.get("lam_dealstatus") in (DEAL["Approved"], DEAL["Reopened"]) and o.get("lam_costatapproval"):
        # Deal approved before this engine existed (seed data): baseline = figures at approval
        for r in required_roles(o, deal_inputs(o, cost=o["lam_costatapproval"])):
            snap["roles"][r["role"]] = {"inputs": r["inputs"], "approvedOn": None, "approver": "Approved before POC (baseline)"}
    return snap


def approver_email(o):
    fixed = os.environ.get("LAM_APPROVER_EMAIL")
    if fixed:
        return fixed
    try:
        return dv("GET", f"systemusers({o['_ownerid_value']})?$select=internalemailaddress").get("internalemailaddress")
    except RuntimeError:
        return None


def effective_inputs(o, snap):
    """Deal inputs, with a pending VPA release exception or quote revision applied (its discount, value, payment terms)."""
    exc = snap.get("exception") or snap.get("revision")
    if not exc:
        return deal_inputs(o)
    return deal_inputs(dict(o, estimatedvalue=exc["dealValue"], lam_discountmax=exc["discount"],
                            lam_paymentterms=exc.get("paymentTerms") or o.get("lam_paymentterms")))


# Guardrails: an approval stays valid while every input the role watches is no worse than what it approved.
BETTER = {"Discount": -1, "Margin": 1, "Deal Value": 1, "Payment Terms": -1, "Legal": -1, "Low-Case Margin": 1}


def worse_inputs(prev, cur):
    out = []
    for d, v in cur.items():
        p, s = prev.get(d), BETTER.get(d)
        if s is None or p is None or v is None:
            if p != v:
                out.append(d)
        elif (v - p) * s < -1e-9:
            out.append(d)
    return out


def approval_changes(prev, cur, scope_added=False):
    changes = worse_inputs(prev, cur) if prev is not None else list(cur)
    if scope_added and "Deal Value" in cur:
        changes.append("Deal scope (new transaction)")
    return changes


def quote_revision(log):
    """SubmitDeal raised from a quote: compare the revised version with the approved baseline version of the same quote
    and express the change as deal inputs, then bind the log to the deal."""
    q = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_quoteversionid,name,totalamount,paymenttermscode,_opportunityid_value")
    o = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=lam_oppid,lam_opptype,_lam_deal_value")
    deal_id = o.get("_lam_deal_value") or (q["_opportunityid_value"] if o.get("lam_opptype") == OPPTYPE["Deal"] else None)
    if not deal_id:
        raise RuntimeError(f"quote {q.get('lam_quoteversionid')} is not under a deal")
    root = (q.get("lam_quoteversionid") or "").split("_v")[0]
    sib = [x for x in _q(f"quotes?$select=quoteid,lam_quoteversionid,totalamount,lam_isprimary,paymenttermscode"
                         f"&$filter=_opportunityid_value eq {q['_opportunityid_value']} and startswith(lam_quoteversionid,'{_s(root)}_v')")
           if x["quoteid"] != log["_lam_quote_value"]]

    def ver(x):
        try:
            return int(x["lam_quoteversionid"].split("_v")[1])
        except (IndexError, ValueError):
            return 0
    base = next((x for x in sib if x.get("lam_isprimary")), None) or max(sib, key=ver, default=None)
    if not base:
        raise RuntimeError(f"no earlier version of {root} to compare with")
    d = dv("GET", f"opportunities({deal_id})?$select={DEAL_COLS}")

    def maxdisc(qid):
        return max([l.get("lam_discountpct") or 0 for l in _q(f"quotedetails?$select=lam_discountpct&$filter=_quoteid_value eq {qid}")] or [0])
    delta = round((q.get("totalamount") or 0) - (base.get("totalamount") or 0), 2)
    approved_total = (load_snapshot(d).get("quoteTotals") or {}).get(root)  # this quote family already revised and approved
    value_delta = round((q.get("totalamount") or 0) - (approved_total if approved_total is not None else base.get("totalamount") or 0), 2)
    disc = max(d.get("lam_discountmax") or 0, maxdisc(log["_lam_quote_value"]))
    terms = fv(q, "paymenttermscode") if q.get("paymenttermscode") != base.get("paymenttermscode") and q.get("paymenttermscode") else None
    rev = {"quote": q["lam_quoteversionid"], "quoteId": log["_lam_quote_value"], "baseline": base["lam_quoteversionid"], "root": root,
           "total": q.get("totalamount") or 0, "delta": delta,
           "dealValue": round((d.get("lam_approveddealvalue") or d.get("estimatedvalue") or 0) + value_delta, 2),
           "discount": disc, "paymentTerms": terms or d.get("lam_paymentterms")}
    parts = [f"total {base.get('totalamount') or 0:,.0f} -> {q.get('totalamount') or 0:,.0f} ({delta:+,.0f})"]
    if terms:
        parts.append(f"payment terms {fv(base, 'paymenttermscode') or d.get('lam_paymentterms')} -> {terms}")
    if disc != (d.get("lam_discountmax") or 0):
        parts.append(f"max discount {d.get('lam_discountmax')}% -> {disc}%")
    dv("PATCH", f"lam_integrationlogs({log['lam_integrationlogid']})", {"lam_opportunity@odata.bind": f"/opportunities({deal_id})"})
    return deal_id, {"reason": f"Quote revision {q['lam_quoteversionid']} vs {base['lam_quoteversionid']}: " + "; ".join(parts), "revision": rev}


def decide_revision(snap, oid, approved, who):
    """Revision decided: approved -> deal and quote carry the revised figures; rejected -> deal stays at its approved figures."""
    rev = snap.pop("revision", None)
    if not rev:
        return None
    if approved:
        snap.setdefault("quoteTotals", {})[rev.get("root") or rev["baseline"].split("_v")[0]] = rev.get("total")
        dv("PATCH", f"opportunities({oid})", {"estimatedvalue": rev["dealValue"], "lam_approveddealvalue": rev["dealValue"],
                                              "lam_discountmax": rev["discount"], "lam_paymentterms": rev["paymentTerms"]})
    q = dv("GET", f"quotes({rev['quoteId']})?$select=lam_changesfromprevious")
    line = (f"Revision vs {rev['baseline']} {'approved' if approved else 'rejected'} by {who} on {dt.date.today().isoformat()}.")
    body = {"lam_changesfromprevious": "\n".join(filter(None, [q.get("lam_changesfromprevious"), line]))[:4000]}
    if approved:
        body.update(lam_approvedby=who[:100], lam_approveddate=dt.date.today().isoformat())
    dv("PATCH", f"quotes({rev['quoteId']})", body)
    return rev


def decide_exception(snap, approved, who):
    exc = snap.pop("exception", None)
    if exc:
        snap.setdefault("exceptions", {}).setdefault(exc["po"], dict(exc)).update(
            status="Approved" if approved else "Rejected", approvedBy=who,
            decidedOn=dt.datetime.utcnow().isoformat(timespec="seconds") + "Z")
    return exc


def release_exception(exc, approved, who):
    """After the agreement snapshot is saved: re-run the held PO (approved) or record the rejection on it."""
    if approved:
        dv("PATCH", f"lam_bookings({exc['bookingId']})", {"lam_bookingstatus": BOOKING["Validating"],
                                                         "lam_holdreason": f"Release exception approved by {who}; re-running PO intake."})
        new_log("PO Intake Agent", "Intake", {"lam_booking": ("lam_bookings", exc["bookingId"])},
                state=f"Re-queued: release exception for PO {exc['po']} approved.")
        return f" PO {exc['po']} re-queued to the PO Intake Agent."
    dv("PATCH", f"lam_bookings({exc['bookingId']})", {"lam_holdreason": f"Release exception rejected by {who}; re-issue at the agreed price."[:400]})
    return f" PO {exc['po']} stays held."


_deal_action_lock = threading.RLock()


def _serialize_deal_action(handler):
    def run(*args, **kwargs):
        with _deal_action_lock:
            return handler(*args, **kwargs)
    return run


def active_approval_requests(oid):
    return _q("lam_integrationlogs?$select=lam_integrationlogid,lam_request,lam_logstatus"
              f"&$filter=_lam_opportunity_value eq {oid} and lam_operation eq 'RequestApproval'"
              f" and lam_logstatus ne {LOG['Completed']}&$orderby=createdon desc")


def approval_context(snap):
    return {k: snap[k] for k in ("scopeChange", "exception", "revision") if snap.get(k)}


@_serialize_deal_action
def route_deal(log_id, log):
    """SubmitDeal: decide which roles must (re-)approve and start the first approval."""
    rq = json.loads(log["lam_request"]) if log.get("lam_request") else {}
    if log.get("_lam_quote_value") and not log.get("_lam_opportunity_value"):
        oid, rq = quote_revision(log)
    else:
        oid = log["_lam_opportunity_value"]
    reason = rq.get("reason") or "Submitted for deal approval"
    o = dv("GET", f"opportunities({oid})?$select={DEAL_COLS}")
    snap = load_snapshot(o)
    exc, rev = rq.get("exception"), rq.get("revision")
    if exc:
        snap["exception"] = exc
        snap.setdefault("exceptions", {})[exc["po"]] = {**exc, "status": "Pending"}
    if rev:
        snap["revision"] = rev
    if rq.get("scopeAdded"):
        snap["scopeChange"] = log_id
    inputs = effective_inputs(o, snap)
    auto = {}
    req = required_roles(o, inputs, auto)
    outstanding = active_approval_requests(oid)
    waiting = set(snap["pending"]) | {json.loads(a["lam_request"])["role"] for a in outstanding}
    pending, kept = [], []
    for r in req:
        prev = snap["roles"].get(r["role"])
        worse = approval_changes(prev["inputs"] if prev else None, r["inputs"], bool(rq.get("scopeAdded")))
        if prev and not worse and r["role"] not in waiting:
            kept.append(r["role"])
        else:
            pending.append({**r, "changed": worse if prev else []})
    for a in outstanding:
        if json.loads(a["lam_request"])["role"] not in {p["role"] for p in pending}:
            dv("PATCH", f"lam_integrationlogs({a['lam_integrationlogid']})", {
                "lam_logstatus": LOG["Completed"], "lam_httpstatus": 409,
                "lam_businessstate": "Superseded: this approver role is no longer required; no decision recorded."})
    request = {"deal": o.get("lam_oppid") or o["name"], "reason": reason, "inputs": inputs,
               "requiredRoles": [r["role"] for r in req], "reapprove": [p["role"] for p in pending], "keep": kept,
               "guardrail": "An approval stands while every input its role watches is no worse than what it approved; "
                            "adding a new transaction also requires the deal value/scope approver to approve the expanded scope."}
    if exc:
        request["exception"] = exc
    if rev:
        request["revision"] = rev
    snap["pending"] = [p["role"] for p in pending]
    snap["reason"] = reason
    patch = {"lam_approvalsnapshot": json.dumps(snap, indent=1)}
    if not pending and rev:
        decide_revision(snap, oid, True, "auto (within approved guardrails)")
        patch.update(lam_approvalsnapshot=json.dumps(snap, indent=1), lam_dealstatus=DEAL["Approved"],
                     lam_gatestatus=f"Auto re-approved: {reason}. Within approved guardrails "
                                    f"({', '.join(kept) or 'no rules fired'} kept).")
        dv("PATCH", f"opportunities({oid})", patch)
        outcome = "Revision within approved guardrails; auto re-approved."
    elif not pending and exc:
        decide_exception(snap, True, "auto (no affected approvers)")
        patch.update(lam_approvalsnapshot=json.dumps(snap, indent=1), lam_dealstatus=DEAL["Approved"],
                     lam_gatestatus=f"Release exception auto-approved: {reason}. No approver's inputs got worse.")
        dv("PATCH", f"opportunities({oid})", patch)
        outcome = "No affected approvers; release exception auto-approved." + release_exception(exc, True, "auto-approval")
    elif not pending:
        auto_ok = bool(auto) and not req
        why = (f"Lam rule '{auto['rule']}': results-based, low-case margin {auto['low']:.1f}% is at or above {auto['threshold']:g}%."
               + (" Renewal rate is inside the price band." if inputs.get("Price Band") == 0 else "")
               if auto_ok else f"No approver's inputs got worse ({', '.join(kept) or 'no rules fired'}).")
        patch.update(lam_dealstatus=DEAL["Approved"], lam_costatapproval=o.get("lam_costsnapshot") or o.get("lam_costatapproval"),
                     lam_costdifference=0, lam_approveddealvalue=inputs["Deal Value"],
                     lam_gatestatus=f"{'Auto-approved' if auto_ok else 'Auto re-approved'}: {reason}. {why}"[:400])
        if auto_ok:
            patch["lam_approvalroute"] = "Auto-approved"
            # no role approved this deal, so a later change must route normally (no pre-POC baseline)
            snap["autoApproved"] = {**auto, "on": dt.datetime.now(dt.timezone.utc).isoformat()}
            patch["lam_approvalsnapshot"] = json.dumps(snap, indent=1)
        dv("PATCH", f"opportunities({oid})", patch)
        outcome = (f"Results-based deal auto-approved by Lam rule '{auto['rule']}' (low-case margin {auto['low']:.1f}% >= {auto['threshold']:g}%)."
                   if auto_ok else "No affected approvers; deal auto-approved.")
    else:
        names = [p["role"] for p in pending]
        label = "Approvers" if not kept and not rq.get("reason") else "Re-approval"
        patch.update(lam_dealstatus=DEAL["In Approval"], lam_approvalroute=" -> ".join(names),
                     lam_gatestatus=f"{reason}. {label}: {', '.join(names)}."
                                    + (f" Approval kept (within approved guardrails): {', '.join(kept)}." if kept else ""))
        dv("PATCH", f"opportunities({oid})", patch)
        start_next(oid, o, pending[0], reason)
        outcome = f"Routed to {', '.join(names)}" + (f"; kept {', '.join(kept)} (within approved guardrails)." if kept else ".")
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_request": json.dumps(request, indent=2), "lam_logstatus": LOG["Completed"],
                                                   "lam_httpstatus": 200, "lam_businessstate": outcome,
                                                   "lam_response": json.dumps({"pending": snap["pending"], "kept": kept}, indent=2)})


def start_next(oid, o, role_req, reason):
    inp = role_req["inputs"]
    snap = load_snapshot(dv("GET", f"opportunities({oid})?$select={DEAL_COLS}"))
    context = approval_context(snap)
    reuse = False
    for a in active_approval_requests(oid):
        req = json.loads(a["lam_request"])
        if req["role"] != role_req["role"]:
            continue
        if not reuse and a["lam_logstatus"] != LOG["Failed"] and req["inputs"] == inp and (
                req.get("context") or {}) == context and req["rules"] == role_req["rules"]:
            reuse = True
            continue
        dv("PATCH", f"lam_integrationlogs({a['lam_integrationlogid']})", {
            "lam_logstatus": LOG["Completed"], "lam_httpstatus": 409,
            "lam_businessstate": "Superseded by the current approval request; no decision recorded."})
    if reuse:
        return
    lines = [f"Deal: {o['name']}", f"Reason: {reason}", f"Approver role: {role_req['role']}",
             f"Rules: {'; '.join(role_req['rules'])}"]
    if role_req.get("changed"):
        lines.append("Changed since your last approval: " + ", ".join(role_req["changed"]))
    lines += [f"{k}: {v:,.2f}" if isinstance(v, (int, float)) else f"{k}: {v}" for k, v in inp.items() if v is not None]
    if o.get("lam_costdifference"):
        lines.append(f"Cost difference vs approval: {o['lam_costdifference']:,.0f}")
    new_log("Power Automate Approvals", "RequestApproval", {"lam_opportunity": ("opportunities", oid)},
            request={"role": role_req["role"], "rules": role_req["rules"], "inputs": inp, "context": context,
                     "changed": role_req.get("changed", []),
                     "title": f"Deal approval ({role_req['role']}): {o['name']}", "details": "\n\n".join(lines),
                     "approver": approver_email(o)},
            state=f"Waiting to send approval to {role_req['role']}.")


def request_approval(log_id, log):
    """RequestApproval: start the Power Automate approval flow (HTTP trigger) for one role."""
    with _deal_action_lock:
        current = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus")
        if current.get("lam_logstatus") == LOG["Completed"]:
            return
        req = json.loads(log["lam_request"])
        url = env_value("lam_ApprovalFlowUrl")
        if not url:
            dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"],
                                                           "lam_businessstate": "Approval flow URL (env var lam_ApprovalFlowUrl) not set."})
            return
        oid = log["_lam_opportunity_value"]
        payload = {"logId": log_id, "title": req["title"], "details": req["details"], "approver": req["approver"],
                   "link": f"{DV}/main.aspx?pagetype=entityrecord&etn=opportunity&id={oid}", "linkText": "Open deal in D365",
                   "callbackUrl": f"{PUBLIC_BASE}/api/approvals/callback?code={urllib.parse.quote(KEY)}"}
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Acknowledged"], "lam_correlationid": log_id,
                                                       "lam_endpoint": "Power Automate: Lam Deal Approval (HTTP trigger)"})
    attempts = []
    for n in range(1, MAX_ATTEMPTS + 1):
        t0 = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                                              headers={"Content-Type": "application/json"}), timeout=30)
            status, body = r.status, r.read().decode()[:500]
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read().decode()[:500]
        except urllib.error.URLError as e:
            status, body = 0, str(e)
        attempts.append({"attempt": n, "httpStatus": status, "durationMs": int((time.time() - t0) * 1000), "body": body})
        if 200 <= status < 300 or n == MAX_ATTEMPTS:
            break
        time.sleep(2 ** n)
    ok = 200 <= status < 300
    safe = {k: v for k, v in payload.items() if k != "callbackUrl"}
    with _deal_action_lock:
        current = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus")
        if current.get("lam_logstatus") == LOG["Completed"]:
            return
        dv("PATCH", f"lam_integrationlogs({log_id})", {
            "lam_logstatus": LOG["Acknowledged"] if ok else LOG["Failed"], "lam_httpstatus": status, "lam_retrycount": len(attempts) - 1,
            "lam_request": json.dumps({**req, "flowPayload": safe}, indent=2),
            "lam_response": json.dumps({"attempts": attempts}, indent=2),
            "lam_businessstate": (f"Waiting for {req['role']} to approve in Teams / Outlook ({req['approver']})." if ok
                                  else f"Could not start the approval flow (HTTP {status}).")})


@_serialize_deal_action
def complete_approval(m):
    """Callback from the flow when the approver responds."""
    log_id = m["logId"]
    log = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_request,_lam_opportunity_value")
    if log.get("lam_logstatus") == LOG["Completed"]:
        return False
    req = json.loads(log["lam_request"])
    resp = (m.get("responses") or [{}])[0] if isinstance(m.get("responses"), list) else {}
    who = ((resp.get("responder") or {}).get("displayName")) or (resp.get("responder") or {}).get("email") or "approver"
    comments = resp.get("comments") or ""
    approved = (m.get("outcome") or "").lower().startswith("approve")
    role, oid = req["role"], log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select={DEAL_COLS}")
    snap = load_snapshot(o)
    current = next((r for r in required_roles(o, effective_inputs(o, snap)) if r["role"] == role), None)
    if role not in snap["pending"] or not current or req["inputs"] != current["inputs"] or (
            req.get("context") or {}) != approval_context(snap) or req["rules"] != current["rules"]:
        dv("PATCH", f"lam_integrationlogs({log_id})", {
            "lam_logstatus": LOG["Completed"], "lam_httpstatus": 409,
            "lam_businessstate": "Stale approval response ignored: the pending role, scope or inputs changed.",
            "lam_response": json.dumps({"outcome": m.get("outcome"), "responses": m.get("responses"), "ignored": True})})
        if current and role in snap["pending"]:
            start_next(oid, o, current, snap.get("reason") or "Deal approval")
        return False
    note = f"{'Approved' if approved else 'Rejected'} by {who} ({role})" + (f": {comments}" if comments else "")
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Completed"], "lam_businessstate": note[:400],
                                                   "lam_response": json.dumps({"outcome": m.get("outcome"), "responses": m.get("responses")}, indent=2)})
    if not approved:
        snap["pending"] = []
        snap.pop("scopeChange", None)
        if decide_revision(snap, oid, False, who):  # a rejected revision leaves the approved deal in force
            dv("PATCH", f"opportunities({oid})", {"lam_dealstatus": DEAL["Approved"], "lam_approvalsnapshot": json.dumps(snap, indent=1),
                                                  "lam_gatestatus": f"Quote revision rejected; approved figures stand. {note}"[:1000]})
            return True
        exc = decide_exception(snap, False, who)
        if exc:  # a rejected release exception leaves the approved agreement in force
            dv("PATCH", f"opportunities({oid})", {"lam_dealstatus": DEAL["Approved"], "lam_approvalsnapshot": json.dumps(snap, indent=1),
                                                  "lam_gatestatus": f"Release exception for PO {exc['po']} rejected. {note}"[:1000]})
            release_exception(exc, False, who)
            return True
        dv("PATCH", f"opportunities({oid})", {"lam_dealstatus": DEAL["Rejected"], "lam_approvalsnapshot": json.dumps(snap, indent=1),
                                              "lam_gatestatus": note[:1000]})
        return True
    snap["roles"][role] = {"inputs": req["inputs"], "approvedOn": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "approver": who}
    snap["pending"] = [p for p in snap["pending"] if p != role]
    patch = {"lam_approvalsnapshot": json.dumps(snap, indent=1)}
    if snap["pending"]:
        nxt = next((r for r in required_roles(o, effective_inputs(o, snap)) if r["role"] == snap["pending"][0]), None)
        patch["lam_gatestatus"] = f"{note}. Next: {', '.join(snap['pending'])}."
        dv("PATCH", f"opportunities({oid})", patch)
        if nxt:
            prev = (snap["roles"].get(nxt["role"]) or {}).get("inputs") or {}
            nxt["changed"] = worse_inputs(prev, nxt["inputs"]) if prev else []
            start_next(oid, o, nxt, snap.get("reason") or "Deal approval")
        return True
    snap.pop("scopeChange", None)
    patch["lam_approvalsnapshot"] = json.dumps(snap, indent=1)
    rev = decide_revision(snap, oid, True, who)
    if rev:
        patch.update(lam_approvalsnapshot=json.dumps(snap, indent=1), lam_dealstatus=DEAL["Approved"],
                     lam_gatestatus=f"Quote revision {rev['quote']} approved. Last approval: {note}."[:1000])
        dv("PATCH", f"opportunities({oid})", patch)
        return True
    exc = decide_exception(snap, True, who)
    if exc:
        patch.update(lam_approvalsnapshot=json.dumps(snap, indent=1), lam_dealstatus=DEAL["Approved"],
                     lam_gatestatus=f"Release exception for PO {exc['po']} ({exc['discount']}% discount) approved. Last approval: {note}."[:1000])
        dv("PATCH", f"opportunities({oid})", patch)
        release_exception(exc, True, who)
        return True
    inputs = deal_inputs(o)
    patch.update(lam_dealstatus=DEAL["Approved"], lam_costatapproval=o.get("lam_costsnapshot") or o.get("lam_costatapproval"),
                 lam_costdifference=0, lam_approveddealvalue=inputs["Deal Value"],
                 lam_gatestatus=f"Deal approved. Last approval: {note}.")
    dv("PATCH", f"opportunities({oid})", patch)
    return True


def decide_in_d365(log_id, log):
    """Decide: the approver answered on the D365 approval card instead of Teams/Outlook. Same path as the flow callback;
    whichever answer arrives first completes the RequestApproval row, a later one is ignored."""
    rq = json.loads(log.get("lam_request") or "{}")
    target = rq.get("requestLogId")
    t = dv("GET", f"lam_integrationlogs({target})?$select=lam_logstatus,lam_request") if target else {}
    if not t or t.get("lam_logstatus") == LOG["Completed"]:
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Completed"], "lam_httpstatus": 409,
                                                       "lam_businessstate": "This approval was already answered."})
        return
    role = json.loads(t.get("lam_request") or "{}").get("role", "approver")
    outcome = "Approve" if rq.get("outcome") == "Approve" else "Reject"
    accepted = complete_approval({"logId": target, "outcome": outcome,
                                 "responses": [{"responder": {"displayName": rq.get("responder") or "approver"},
                                                "comments": rq.get("comments") or ""}]})
    if not accepted:
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Completed"], "lam_httpstatus": 409,
                                                       "lam_businessstate": "Approval response ignored: the request is no longer current. Refresh the approvals."})
        return
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Completed"], "lam_httpstatus": 200,
                                                   "lam_businessstate": f"{'Approved' if outcome == 'Approve' else 'Rejected'} in D365 by "
                                                                        f"{rq.get('responder') or 'approver'} ({role})."[:400]})


# ------------------------------------------------------------------ PO intake agent (Scene 1.5)
# Input is the PO as extracted by document AI (lam_poextract on the booking: header, lines, original-language text).
# The agent validates it against D365 the way an order administrator would, then books touchlessly or holds/rejects
# with findings, tasks for the right owner, and an Agent Action audit row. Booking drives the SAP order, opportunity
# booked-value rollups, VPA volume and the warranty entitlement.
BOOKING = {"Received": 520000000, "Validating": 520000001, "Held": 520000002, "Booked": 520000003, "Released": 520000004,
           "Rejected": 520000005}
BOOKED = (BOOKING["Booked"], BOOKING["Released"])
CHANNEL = {"Email": 520000000, "Portal": 520000001, "EDI": 520000002}
VERSION = {"Configured": 520000000, "Customer": 520000001, "Accepted": 520000002}
OPPTYPE = {"Strategic": 520000000, "Deal": 520000001, "Transaction": 520000002, "Planning Placeholder": 520000003, "VPA": 520000004}
PARTNER_SITE, PARTNER_SHIPTO = 520000000, 520000003
CUSTOMER_ACTIVE = 520000001
TASK_BOOKING_ISSUE, TASK_PRICE = 520000009, 520000001
AGENT_PO_INTAKE, NO_HUMAN = 520000000, 520000000
LANGS = {"zh-TW": "Traditional Chinese (zh-TW)", "zh-CN": "Simplified Chinese", "ja": "Japanese", "ko": "Korean", "de": "German"}
PRICE_TOLERANCE = 0.005
_nav_cache = {}


def _q(path):
    return dv("GET", path).get("value", [])


def _s(v):
    return str(v).replace("'", "''")


def _ref_id(text):
    """'FID 23456' / 'CID 12345' / '23456' -> '23456'."""
    return (text or "").replace("FID", "").replace("CID", "").strip()


def regarding_nav(activity, target):
    key = (activity, target)
    if key not in _nav_cache:
        r = _q(f"EntityDefinitions(LogicalName='{activity}')/ManyToOneRelationships?$select=ReferencingEntityNavigationPropertyName"
               f"&$filter=ReferencingAttribute eq 'regardingobjectid' and ReferencedEntity eq '{target}'")
        _nav_cache[key] = r[0]["ReferencingEntityNavigationPropertyName"] if r else f"regardingobjectid_{target}"
    return _nav_cache[key]


class Intake:
    def __init__(self, bid, booking):
        self.bid, self.b = bid, booking
        self.po = json.loads(booking["lam_poextract"])
        self.findings, self.tasks, self.conf = [], [], 0.99
        self.acct = self.quote = self.opp = None
        self.qlines, self.granted = [], 0.0
        p = self.po
        self.patch = {"lam_poquoteref": p.get("quoteRef") or p.get("vpaRef") or None, "lam_pooppref": p.get("oppRef") or None,
                      "lam_poshipto": p.get("shipTo") or None, "lam_poamount": p.get("total"), "lam_language": p.get("language"),
                      "lam_intakechannel": CHANNEL.get(p.get("channel")), "lam_holdreason": None, "lam_touchless": False}

    def note(self, level, text, conf=0.0):
        self.findings.append(f"[{level}] {text}")
        self.conf -= conf

    def task(self, subject, description, owner_role, owner_id=None, ttype=TASK_BOOKING_ISSUE, resolved=None):
        self.tasks.append(dict(subject=subject, description=description, owner_role=owner_role, owner_id=owner_id, ttype=ttype,
                               resolved=resolved))

    # -------------------------------------------------- checks (in the order an order administrator works)
    def run(self):
        p = self.po
        n_lines = len(p.get("lines") or [])
        self.note("OK", f"Read PO {p['po']} dated {p['poDate']} from {p['channel']} ({p['format']}): {n_lines} line(s), "
                        f"total {p.get('currency', 'USD')} {p.get('total', 0):,.2f}.")
        lang = p.get("language") or "en"
        if lang != "en":
            self.note("HANDLED", f"PO written in {LANGS.get(lang, lang)}; translated to English for validation. "
                                 "Original wording is kept on the PO document.", 0.03)
        for step in (self.customer, self.lines, self.duplicate, self.reference, self.shipto, self.terms):
            out = step()
            if out:
                return out
        return self.book()

    def customer(self):
        sold = self.po.get("soldTo") or {}
        aid, how = None, ""
        if sold.get("partnerId"):
            fl = _q(f"msdyn_functionallocations?$select=_lam_account_value&$filter=lam_partnerid eq '{_s(sold['partnerId'])}'&$top=1")
            if fl and fl[0].get("_lam_account_value"):
                aid, how = fl[0]["_lam_account_value"], f"sold-to partner {sold['partnerId']}"
        if not aid and sold.get("name"):
            a = _q(f"accounts?$select=accountid&$filter=name eq '{_s(sold['name'])}'&$top=1")
            if a:
                aid, how = a[0]["accountid"], "sold-to name"
        if not aid:
            leads = _q(f"leads?$select=leadid,lam_mdmrequestid,lam_requeststatus,lam_sanctionsresult,companyname"
                       f"&$filter=companyname eq '{_s(sold.get('name'))}'&$top=1")
            if leads:
                ld = leads[0]
                self.patch["lam_customerrequest@odata.bind"] = f"/leads({ld['leadid']})"
                self.note("HOLD", f"Sold-to '{sold.get('name')}' is not an active customer. New customer request "
                                  f"{ld.get('lam_mdmrequestid')} is in {fv(ld, 'lam_requeststatus')} "
                                  f"(sanctions: {fv(ld, 'lam_sanctionsresult') or 'n/a'}). PO is held and books automatically "
                                  "once MDM activates the customer.")
                return ("Held", f"Customer not active: {sold.get('name')} is still in new customer request "
                                f"{ld.get('lam_mdmrequestid')} ({fv(ld, 'lam_requeststatus')}).")
            self.note("HOLD", f"Sold-to '{sold.get('name')}' not found in customer master.")
            self.task(f"PO {self.po['po']}: unknown sold-to '{sold.get('name')}'",
                      "Identify the customer or raise a new customer request in MDM.", "Order Manager")
            return ("Held", f"Unknown sold-to '{sold.get('name')}'.")
        self.acct = dv("GET", f"accounts({aid})?$select=name,lam_mdmid,lam_customerstatus,paymenttermscode,lam_warrantyterms,lam_docsrequired")
        self.patch["lam_account@odata.bind"] = f"/accounts({aid})"
        st = self.acct.get("lam_customerstatus")
        rule = _q(f"lam_customerstatusrules?$select=lam_allowbooking&$filter=lam_status eq {st}&$top=1") if st is not None else []
        allowed = rule[0].get("lam_allowbooking") if rule else st == CUSTOMER_ACTIVE
        label = fv(self.acct, "lam_customerstatus") or "unknown"
        if not allowed:
            req = _q(f"leads?$select=leadid,lam_mdmrequestid,lam_requeststatus&$filter=_parentaccountid_value eq {aid}"
                     f" and lam_requeststatus ne {REQ['Active']}&$top=1")
            via = ""
            if req:
                self.patch["lam_customerrequest@odata.bind"] = f"/leads({req[0]['leadid']})"
                via = (f" New customer request {req[0].get('lam_mdmrequestid')} is {fv(req[0], 'lam_requeststatus')}; "
                       "the PO books automatically when MDM activates the customer.")
            self.note("HOLD", f"Customer {self.acct['name']} ({self.acct.get('lam_mdmid')}) is {label}; status rules do not allow booking.{via}")
            return ("Held", f"Customer {self.acct['name']} is {label}; booking not allowed until MDM activates the customer.")
        self.note("OK", f"Customer {self.acct['name']} ({self.acct.get('lam_mdmid')}) resolved by {how}; status {label}.")

    def lines(self):
        p = self.po
        if p.get("lines"):
            return None
        self.note("HOLD", "Header only: the PO has no line items and no quote or agreement reference. Not bookable.")
        self.task(f"PO {p['po']}: header-only PO, request complete PO",
                  f"PO {p['po']} from {p.get('buyer')} arrived via {p['channel']} without line items or a quote reference. "
                  "Ask the buyer to resend the complete PO. No booking was created.", "Order Manager")
        return ("Held", "Header-only PO (no lines, no quote reference): not booked; Order Manager asked to obtain a complete PO.")

    def duplicate(self):
        p = self.po

        def key(x):
            s = x.get("soldTo") or {}
            return (s.get("partnerId") or s.get("name"), x.get("requisition"), x.get("quoteRef"), x.get("vpaRef"),
                    round(float(x.get("total") or 0), 2))

        mine = key(p)
        if not p.get("requisition"):
            return None
        for o in _q(f"lam_bookings?$select=lam_bookingid,lam_ponumber,lam_poextract,lam_bookingstatus&$filter=lam_bookingid ne {self.bid}"):
            if o.get("lam_bookingstatus") == BOOKING["Rejected"] or not o.get("lam_poextract"):
                continue
            try:
                op = json.loads(o["lam_poextract"])
            except ValueError:
                continue
            if key(op) == mine and (op.get("poDate"), op.get("po")) < (p.get("poDate"), p.get("po")):
                self.patch["lam_duplicateof@odata.bind"] = f"/lam_bookings({o['lam_bookingid']})"
                self.note("REJECT", f"Duplicate of PO {op['po']} ({op['poDate']}): same buyer, requisition {p['requisition']}, "
                                    f"reference {p.get('quoteRef') or p.get('vpaRef')} and amount {p['total']:,.2f}. "
                                    "Rejected before the receipt confirmation was sent.")
                return ("Rejected", f"Duplicate of PO {op['po']} (requisition {p['requisition']}); rejected before receipt confirmation.")

    def reference(self):
        p = self.po
        if p.get("vpaRef"):
            return self.ref_vpa()
        if p.get("quoteRef"):
            return self.ref_quote()
        bo = _q(f"opportunities?$select=opportunityid,lam_oppid,name,estimatedvalue,_customerid_value,_ownerid_value,lam_opptype,"
                f"_lam_parentopportunity_value,_lam_deal_value,lam_bookedvolume,lam_remainingvolume&$filter=lam_buyoutpo eq '{_s(p['po'])}'&$top=1")
        if bo:
            o = bo[0]
            if o.get("_customerid_value") != self.acct.get("accountid"):
                self.note("HOLD", f"Buy-out opportunity {o['lam_oppid']} belongs to a different customer.")
                return ("Held", "Buy-out PO customer does not match the evaluation opportunity.")
            val = o.get("estimatedvalue") or 0
            if val and abs(p["total"] - val) / val > PRICE_TOLERANCE:
                self.note("HOLD", f"Buy-out amount {p['total']:,.2f} differs from accepted evaluation price {val:,.2f}.")
                self.task(f"PO {p['po']}: buy-out price differs from evaluation terms", "Confirm buy-out price with the Sales Rep.",
                          "Sales Rep", o.get("_ownerid_value"), TASK_PRICE)
                return ("Held", "Buy-out price differs from the evaluation terms.")
            self.opp = o
            self.note("OK", f"Matched evaluation buy-out: PO number is registered as the buy-out PO on {o['lam_oppid']} ({o['name']}); "
                            f"amount {p['total']:,.2f} equals the accepted price.")
            return None
        ref = _ref_id(p.get("oppRef"))
        ev = _q(f"opportunities?$select=opportunityid,lam_oppid,name,_customerid_value,_ownerid_value,lam_opptype,lam_transactiontype,"
                f"lam_evaluationterms,_lam_parentopportunity_value,_lam_deal_value,lam_bookedvolume&$filter=lam_oppid eq '{_s(ref)}'&$top=1") \
            if ref and not p.get("total") else []
        if ev and ev[0].get("lam_transactiontype") == TXN["Evaluation"]:
            o = ev[0]
            if o.get("_customerid_value") != self.acct.get("accountid"):
                self.note("HOLD", f"Evaluation opportunity {o['lam_oppid']} belongs to a different customer.")
                return ("Held", "Evaluation PO customer does not match the evaluation opportunity.")
            self.opp = o
            self.note("OK", f"Zero-value evaluation PO for {o['lam_oppid']} ({o['name']}); terms: {o.get('lam_evaluationterms')}.")
            return None
        self.note("HOLD", "No quote, agreement or buy-out reference could be matched.")
        self.task(f"PO {p['po']}: no matching quote or agreement", "Find the quote or agreement this PO belongs to.", "Order Manager")
        return ("Held", "No quote, agreement or buy-out reference matched.")

    def ref_vpa(self):
        p = self.po
        v = _q(f"opportunities?$select=opportunityid,lam_oppid,name,_customerid_value,_ownerid_value,lam_opptype,lam_pricemin,lam_pricemax,"
               f"lam_committedvolume,lam_bookedvolume,lam_remainingvolume,_lam_parentopportunity_value,_lam_deal_value"
               f"&$filter=lam_oppid eq '{_s(p['vpaRef'])}'&$top=1")
        if not v or v[0].get("lam_opptype") != OPPTYPE["VPA"]:
            self.note("HOLD", f"Agreement {p['vpaRef']} not found.")
            return ("Held", f"Volume purchase agreement {p['vpaRef']} not found.")
        o = v[0]
        if o.get("_customerid_value") != self.acct.get("accountid"):
            self.note("HOLD", f"Agreement {p['vpaRef']} belongs to a different customer.")
            return ("Held", f"{p['vpaRef']} belongs to a different customer.")
        qty = sum(ln["qty"] for ln in p["lines"])
        lo, hi = o.get("lam_pricemin") or 0, o.get("lam_pricemax") or float("inf")
        bad = [ln for ln in p["lines"] if not lo <= ln["unitPrice"] <= hi]
        if bad:
            out = self.vpa_exception(o, bad[0], lo, hi)
            if out:
                return out
        remaining = o.get("lam_remainingvolume") or 0
        if qty > remaining:
            self.note("HOLD", f"Release of {qty:g} exceeds remaining agreement volume {remaining}.")
            return ("Held", f"{p['vpaRef']} has only {remaining} unit(s) remaining.")
        self.opp = o
        how = (f"under the approved release exception (outside the agreed range {lo:,.0f} - {hi:,.0f})" if bad
               else f"inside the agreed range {lo:,.0f} - {hi:,.0f}")
        self.note("OK", f"Release against {p['vpaRef']}: {qty:g} unit(s) at {p['lines'][0]['unitPrice']:,.0f} {how}; "
                        f"{remaining} of {o.get('lam_committedvolume')} unit(s) remaining.")

    def vpa_exception(self, o, ln, lo, hi):
        """Release priced outside the VPA band: book if an exception was approved for this PO, otherwise hold and route the
        exception through the deal approval engine so only approvers whose inputs move (discount, margin) re-approve."""
        p = self.po
        o = dv("GET", f"opportunities({o['opportunityid']})?$select={DEAL_COLS},lam_discountmin,lam_committedvolume,opportunityid")
        snap = load_snapshot(o)
        exc = (snap.get("exceptions") or {}).get(p["po"])
        if exc and exc.get("status") == "Approved" and abs(exc["unitPrice"] - ln["unitPrice"]) < 0.01:
            self.note("OK", f"Unit price {ln['unitPrice']:,.0f} is outside the agreed range {lo:,.0f} - {hi:,.0f}, but a release exception "
                            f"({exc['discount']}% discount) was approved on {p['vpaRef']} by {exc.get('approvedBy')}.")
            return None
        self.patch["lam_opportunity@odata.bind"] = f"/opportunities({o['opportunityid']})"
        if exc and exc.get("status") == "Rejected":
            self.note("HOLD", f"Release exception for PO {p['po']} was rejected by {exc.get('approvedBy')}. Buyer must re-issue at the agreed price.")
            self.task(f"PO {p['po']}: VPA exception rejected", f"Ask the buyer to re-issue PO {p['po']} inside {lo:,.0f} - {hi:,.0f}.",
                      "Sales Rep", o.get("_ownerid_value"), TASK_PRICE)
            return ("Held", f"Release exception on {p['vpaRef']} rejected; PO must be re-issued at the agreed price.")
        lines = _q(f"opportunityproducts?$select=priceperunit&$filter=_opportunityid_value eq {o['opportunityid']}"
                   f"&$expand=productid($select=productnumber)")
        listp = next((l.get("priceperunit") for l in lines if (l.get("productid") or {}).get("productnumber") == ln["material"]), None) \
            or hi / (1 - (o.get("lam_discountmin") or 0) / 100)
        disc = round((1 - ln["unitPrice"] / listp) * 100, 1)
        agreed_unit = (o.get("lam_approveddealvalue") or o.get("estimatedvalue") or 0) / (o.get("lam_committedvolume") or 1)
        deal_value = round((o.get("lam_approveddealvalue") or o.get("estimatedvalue") or 0) - (agreed_unit - ln["unitPrice"]) * ln["qty"], 2)
        why = (f"PO {p['po']}: {ln['qty']:g} x {ln['material']} at {ln['unitPrice']:,.0f} = {disc}% off list {listp:,.0f}; "
               f"agreed {o.get('lam_discountmin'):g}-{o.get('lam_discountmax'):g}% ({lo:,.0f} - {hi:,.0f})")
        if not (exc and exc.get("status") == "Pending"):
            new_log("Power Automate Approvals", "SubmitDeal", {"lam_opportunity": ("opportunities", o["opportunityid"])},
                    request={"reason": f"VPA release exception - {why}",
                             "exception": {"po": p["po"], "bookingId": self.bid, "material": ln["material"], "unitPrice": ln["unitPrice"],
                                           "discount": disc, "dealValue": deal_value}},
                    state=f"Release exception for PO {p['po']}: evaluating which {p['vpaRef']} approvers are affected.")
        self.note("HOLD", f"{why}. Held; release exception sent to the {p['vpaRef']} approvers whose inputs change "
                          "(approvers whose inputs are unchanged keep their approval). The PO books automatically once approved.")
        return ("Held", f"Price outside {p['vpaRef']} terms ({disc}% vs agreed max {o.get('lam_discountmax'):g}%); "
                        "release exception in approval.")

    def ref_quote(self):
        p = self.po
        qs = _q(f"quotes?$select=quoteid,name,lam_quoteversionid,lam_isprimary,lam_versiontype,_customerid_value,_opportunityid_value"
                f"&$filter=lam_quoteversionid eq '{_s(p['quoteRef'])}'&$top=1")
        if not qs:
            self.note("HOLD", f"Quote {p['quoteRef']} not found.")
            self.task(f"PO {p['po']}: quote {p['quoteRef']} not found", "Confirm the quote version with the Sales Rep.", "Order Manager")
            return ("Held", f"Quote {p['quoteRef']} not found.")
        q = self.quote = qs[0]
        if q.get("_customerid_value") != self.acct.get("accountid"):
            self.note("HOLD", f"Quote {p['quoteRef']} is for a different customer.")
            return ("Held", f"Quote {p['quoteRef']} is for a different customer.")
        o = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=opportunityid,lam_oppid,name,_ownerid_value,lam_opptype,"
                      "_lam_parentopportunity_value,_lam_deal_value,lam_bookedvolume")
        if not q.get("lam_isprimary") or q.get("lam_versiontype") == VERSION["Configured"]:
            prim = _q(f"quotes?$select=lam_quoteversionid&$filter=_opportunityid_value eq {o['opportunityid']} and lam_isprimary eq true&$top=1")
            self.note("HOLD", f"Quote {p['quoteRef']} is not the primary customer version"
                              + (f" (primary is {prim[0]['lam_quoteversionid']})." if prim else "."))
            self.task(f"PO {p['po']}: references superseded quote {p['quoteRef']}", "Confirm with the buyer which quote version applies.",
                      "Sales Rep", o.get("_ownerid_value"))
            return ("Held", f"PO references {p['quoteRef']}, which is not the primary customer quote version.")
        ref = _ref_id(p.get("oppRef"))
        if ref and ref != o.get("lam_oppid"):
            other = _q(f"opportunities?$select=name,_customerid_value&$filter=lam_oppid eq '{_s(ref)}'&$top=1")
            where = (f"{ref} is '{other[0]['name']}'" + (" for a different customer" if other[0].get("_customerid_value") != self.acct.get("accountid") else "")
                     if other else f"{ref} does not exist")
            self.note("HOLD", f"Opportunity reference mismatch: PO says {p['oppRef']} but quote {p['quoteRef']} belongs to "
                              f"{o['lam_oppid']} ({o['name']}); {where}. Escalated to the Sales Rep.")
            self.task(f"PO {p['po']}: PO references {p['oppRef']} but quote {p['quoteRef']} is on {o['lam_oppid']}",
                      f"Confirm with the buyer whether PO {p['po']} is for {o['name']} (quote {p['quoteRef']}) and ask for a corrected PO "
                      "if needed. The booking stays held until you confirm.", "Sales Rep", o.get("_ownerid_value"))
            return ("Held", f"Wrong opportunity reference ({p['oppRef']} vs {o['lam_oppid']}); escalated to Sales Rep.")
        self.qlines = _q(f"quotedetails?$select=quantity,priceperunit,lam_finalprice,lam_creditamount&$filter=_quoteid_value eq {q['quoteid']}"
                         "&$expand=productid($select=productnumber)")
        byprod = {(l.get("productid") or {}).get("productnumber"): l for l in self.qlines}
        booked_qty = self.booked_qty(q["quoteid"])
        for ln in p["lines"]:
            ql = byprod.get(ln["material"])
            if not ql:
                self.note("HOLD", f"Line {ln['line']}: material {ln['material']} is not on quote {p['quoteRef']}.")
                return ("Held", f"Material {ln['material']} is not on quote {p['quoteRef']}.")
            qp = ql.get("lam_finalprice") or ql.get("priceperunit") or 0
            if qp and abs(ln["unitPrice"] - qp) / qp > PRICE_TOLERANCE:
                self.note("HOLD", f"Line {ln['line']}: PO price {ln['unitPrice']:,.2f} vs quote {qp:,.2f}.")
                self.task(f"PO {p['po']}: price discrepancy on {ln['material']}", f"PO {ln['unitPrice']:,.2f} vs quote {qp:,.2f}.",
                          "Sales Rep", o.get("_ownerid_value"), TASK_PRICE)
                return ("Held", f"Price discrepancy on {ln['material']} (PO {ln['unitPrice']:,.2f}, quote {qp:,.2f}).")
            left = (ql.get("quantity") or 0) - booked_qty.get(ln["material"], 0)
            if ln["qty"] > left:
                self.note("HOLD", f"Line {ln['line']}: quantity {ln['qty']:g} exceeds open quote quantity {left:g}.")
                return ("Held", f"Quantity on {ln['material']} exceeds the open quote quantity.")
        unordered = [m for m in byprod if m not in {ln["material"] for ln in p["lines"]}]
        self.granted = sum(l.get("lam_creditamount") or 0 for l in self.qlines)
        used = p.get("creditApplied") or 0
        if used > self.granted:
            self.note("HOLD", f"PO applies credit {used:,.2f} but quote grants {self.granted:,.2f}.")
            return ("Held", "Credit applied on PO exceeds the credit granted on the quote.")
        self.opp = o
        self.note("OK", f"Matched quote {p['quoteRef']} (primary {fv(q, 'lam_versiontype')} version) on {o['lam_oppid']} ({o['name']}): "
                        "materials, prices (within 0.5%) and open quantities agree.")
        if unordered:
            self.note("INFO", f"Quote line(s) not on this PO stay open on the quote: {', '.join(unordered)}.")
        if self.granted:
            self.note("OK", f"Credits: {self.granted:,.0f} granted on the quote, {used:,.0f} applied on this PO.")

    def booked_qty(self, qid):
        out = {}
        for o in _q(f"lam_bookings?$select=lam_poextract,lam_bookingstatus&$filter=_lam_quote_value eq {qid} and lam_bookingid ne {self.bid}"):
            if o.get("lam_bookingstatus") in BOOKED and o.get("lam_poextract"):
                for ln in json.loads(o["lam_poextract"]).get("lines", []):
                    out[ln["material"]] = out.get(ln["material"], 0) + ln["qty"]
        return out

    def shipto(self):
        st = (self.po.get("shipTo") or "").strip()
        if not st:
            self.note("HOLD", "PO has no ship-to.")
            return ("Held", "PO has no ship-to.")
        sel = "msdyn_functionallocationid,msdyn_name,lam_code,lam_partnerid,lam_partnerfunction,_lam_account_value"
        fl = _q(f"msdyn_functionallocations?$select={sel}&$filter=lam_partnerid eq '{_s(st)}'&$top=1")
        mapped = False
        if not fl:
            fl = _q(f"msdyn_functionallocations?$select={sel}&$filter=lam_code eq '{_s(st)}'&$top=1")
            mapped = bool(fl)
        if not fl or fl[0].get("_lam_account_value") != self.acct.get("accountid"):
            self.note("HOLD", f"Ship-to '{st}' is not a location of {self.acct['name']}.")
            self.task(f"PO {self.po['po']}: ship-to '{st}' not recognised", "Confirm the ship-to partner with the buyer.", "Order Manager")
            return ("Held", f"Ship-to '{st}' not recognised for this customer.")
        f = fl[0]
        self.patch["lam_shipto@odata.bind"] = f"/msdyn_functionallocations({f['msdyn_functionallocationid']})"
        if mapped and f.get("lam_partnerfunction") == PARTNER_SHIPTO:
            msg = f"Fab code {st} mapped to ship-to {f['lam_partnerid']}"
            self.note("HANDLED", f"PO gives fab code {st} instead of a ship-to partner ID; mapped to ship-to {f['lam_partnerid']} "
                                 f"({f['msdyn_name']}).", 0.02)
            self.task(f"Booking issue PO {self.po['po']}: PO ship-to given as fab code", f"{msg}. Resolved automatically by the PO intake agent.",
                      "Order Manager", resolved=msg)
        elif f.get("lam_partnerfunction") == PARTNER_SITE:
            self.note("OK", f"Service site {st} ({f['msdyn_name']}); no physical shipment.")
        else:
            self.note("OK", f"Ship-to partner {st} ({f['msdyn_name']}).")

    def terms(self):
        mine = fv(self.acct, "paymenttermscode")
        po_terms = self.po.get("paymentTerms")
        if mine and po_terms and mine != po_terms:
            self.note("INFO", f"PO payment terms '{po_terms}' differ from customer terms '{mine}'; customer master terms apply.")
        else:
            self.note("OK", f"Payment terms {po_terms or mine}; Incoterms {self.po.get('incoterms')}.")
        if self.acct.get("lam_docsrequired"):
            self.note("INFO", f"Customer booking rules: {self.acct['lam_docsrequired']} - satisfied.")

    # -------------------------------------------------- book
    def book(self):
        p, o = self.po, self.opp
        is_vpa = o.get("lam_opptype") == OPPTYPE["VPA"]
        if is_vpa:
            nn = (o.get("lam_bookedvolume") or 0) + 1
        else:
            nn = len([b for b in _q(f"lam_bookings?$select=lam_bookingstatus&$filter=_lam_opportunity_value eq {o['opportunityid']} "
                                    f"and lam_bookingid ne {self.bid}") if b.get("lam_bookingstatus") in BOOKED]) + 1
        unit = f"{o['lam_oppid']}-{nn:02d}"
        used = p.get("creditApplied") or 0
        booked = round(p["total"] - (self.granted - used), 2)
        self.patch.update({"lam_name": f"BK-{unit}", "lam_bookingunit": unit, "lam_bookedvalue": booked,
                           "lam_grantedcredits": self.granted or None, "lam_creditusage": used or None,
                           "lam_bookeddate": dt.date.today().isoformat(), "lam_touchless": True,
                           "lam_approver": "PO Intake Agent (touchless)",
                           "lam_opportunity@odata.bind": f"/opportunities({o['opportunityid']})"})
        if self.quote:
            self.patch["lam_quote@odata.bind"] = f"/quotes({self.quote['quoteid']})"
        if self.granted:
            self.note("OK", f"Booked value {booked:,.2f} = PO amount {p['total']:,.2f} - unused credit "
                            f"({self.granted:,.2f} granted - {used:,.2f} used).")
        else:
            self.note("OK", f"Booked value {booked:,.2f}.")
        return ("Booked", None)

    def after_booking(self):
        """Side effects once the booking row is saved: VPA volume, rollups, warranty, SAP order."""
        o, out = self.opp, []
        if o.get("lam_opptype") == OPPTYPE["VPA"]:
            qty = int(sum(ln["qty"] for ln in self.po["lines"]))
            bv, rv = (o.get("lam_bookedvolume") or 0) + qty, max((o.get("lam_remainingvolume") or 0) - qty, 0)
            dv("PATCH", f"opportunities({o['opportunityid']})", {"lam_bookedvolume": bv, "lam_remainingvolume": rv})
            self.note("OK", f"{o['lam_oppid']} volume: {bv} booked, {rv} remaining of {o.get('lam_committedvolume')}.")
        out.append(rollup_booked(o["opportunityid"]))
        self.note("OK", "Booked value rolled up: " + out[-1])
        if o.get("lam_transactiontype") == TXN["Evaluation"] and not self.po.get("total"):
            g = dv("GET", f"opportunities({o['opportunityid']})?$select={EVAL_COLS}")
            missing = eval_missing_gates(g)
            if missing:
                self.note("GATE", f"Release gate: booked at zero value, but the SAP evaluation order waits for {' and '.join(missing)} "
                                  f"on {o['lam_oppid']}. It is released automatically when the gate is approved.")
                return "release waits for " + " and ".join(missing)
            reg = {"lam_booking": ("lam_bookings", self.bid), "lam_opportunity": ("opportunities", o["opportunityid"])}
            new_log("SAP S/4HANA", "CreateSalesOrder", reg, state=f"Release gates met for {self.patch['lam_name']}: creating the SAP evaluation order.")
            self.note("OK", "All release gates met (booking, slotting, shipping approval); SAP evaluation order requested.")
            return "SAP evaluation order requested"
        self.warranty()
        so = _q(f"salesorders?$select=salesorderid,lam_sapsoid&$filter=_quoteid_value eq {self.quote['quoteid']}&$top=1") if self.quote else []
        if so:
            dv("PATCH", f"salesorders({so[0]['salesorderid']})", {"lam_customerpo": self.po["po"]})
            dv("PATCH", f"lam_bookings({self.bid})", {"lam_sapsoid": so[0]["lam_sapsoid"], "lam_bookingstatus": BOOKING["Released"],
                                                     "lam_salesorder@odata.bind": f"/salesorders({so[0]['salesorderid']})"})
            self.note("OK", f"Linked to SAP sales order {so[0]['lam_sapsoid']} (created at slot approval); customer PO recorded on the order.")
            return f"linked to SAP SO {so[0]['lam_sapsoid']}"
        reg = {"lam_booking": ("lam_bookings", self.bid), "lam_opportunity": ("opportunities", o["opportunityid"])}
        if self.quote:
            reg["lam_quote"] = ("quotes", self.quote["quoteid"])
        new_log("SAP S/4HANA", "CreateSalesOrder", reg, state=f"Booked {self.patch['lam_name']}; creating SAP sales order.")
        self.note("OK", "SAP sales order requested (see Integration Log).")
        return "SAP sales order requested"

    def warranty(self):
        oppid = self.opp.get("lam_oppid")
        assets = _q(f"msdyn_customerassets?$select=msdyn_customerassetid,lam_equipmentid&$filter=lam_originalfid eq '{_s(oppid)}'")
        if not assets:
            if (self.opp.get("lam_opptype") == OPPTYPE["VPA"]) or any(not ln["material"].startswith("SVC-") for ln in self.po["lines"]):
                self.note("INFO", "No equipment ID assigned yet; the warranty entitlement is generated when the tool is installed.")
            return
        for a in assets:
            name = f"ENT-{a['lam_equipmentid']}-WAR"
            ent = _q(f"entitlements?$select=entitlementid,statecode,startdate,enddate&$filter=name eq '{_s(name)}'&$top=1")
            try:
                if not ent:
                    start = dt.date.today()
                    e = dv("POST", "entitlements?$select=entitlementid", {
                        "name": name, "startdate": start.isoformat(), "enddate": start.replace(year=start.year + 1).isoformat(),
                        "allocationtypecode": 0, "decreaseremainingon": 0, "totalterms": 100, "lam_entitlementtype": 520000000,
                        "description": "New tool warranty", "customerid_account@odata.bind": f"/accounts({self.acct['accountid']})",
                        "lam_asset@odata.bind": f"/msdyn_customerassets({a['msdyn_customerassetid']})"})
                    ent = [{"entitlementid": e["entitlementid"], "statecode": 0}]
                if ent[0].get("statecode") not in (1, 4):
                    dv("PATCH", f"entitlements({ent[0]['entitlementid']})", {"statecode": 1, "statuscode": 1})
                    ent = _q(f"entitlements?$select=entitlementid,statecode,startdate&$filter=entitlementid eq {ent[0]['entitlementid']}")
                terms = self.acct.get("lam_warrantyterms") or "Standard tool warranty"
                when = (f"; coverage starts {str(ent[0].get('startdate'))[:10]} (Waiting until then)"
                        if ent[0].get("statecode") == 4 else "")
                self.note("OK", f"Warranty entitlement {name} activated for equipment {a['lam_equipmentid']} ({terms}{when}).")
            except RuntimeError as e:
                self.note("INFO", f"Warranty entitlement {name} could not be activated automatically: {str(e)[:120]}")


def rollup_booked(opp_id):
    """Opportunity booked value = its Booked/Released bookings; parents and deals = sum of their transaction/VPA children."""
    def own(oid):
        return round(sum(b.get("lam_bookedvalue") or 0 for b in _q(
            f"lam_bookings?$select=lam_bookedvalue,lam_bookingstatus&$filter=_lam_opportunity_value eq {oid}")
            if b.get("lam_bookingstatus") in BOOKED), 2)

    def children(flt):
        kids = _q(f"opportunities?$select=lam_bookedvalue,lam_opptype&$filter={flt}")
        return round(sum(k.get("lam_bookedvalue") or 0 for k in kids if k.get("lam_opptype") in (OPPTYPE["Transaction"], OPPTYPE["VPA"])), 2)

    o = dv("GET", f"opportunities({opp_id})?$select=lam_oppid,_lam_parentopportunity_value,_lam_deal_value")
    v = own(opp_id)
    dv("PATCH", f"opportunities({opp_id})", {"lam_bookedvalue": v})
    parts, seen = [f"{o.get('lam_oppid')} {v:,.0f}"], {opp_id}
    pid = o.get("_lam_parentopportunity_value")
    while pid and pid not in seen:
        seen.add(pid)
        pv = children(f"_lam_parentopportunity_value eq {pid}")
        dv("PATCH", f"opportunities({pid})", {"lam_bookedvalue": pv})
        po_ = dv("GET", f"opportunities({pid})?$select=lam_oppid,_lam_parentopportunity_value")
        parts.append(f"{po_.get('lam_oppid')} {pv:,.0f}")
        pid = po_.get("_lam_parentopportunity_value")
    if o.get("_lam_deal_value"):
        did = o["_lam_deal_value"]
        dvv = children(f"_lam_deal_value eq {did}")
        dv("PATCH", f"opportunities({did})", {"lam_bookedvalue": dvv})
        d_ = dv("GET", f"opportunities({did})?$select=lam_oppid")
        parts.append(f"deal {d_.get('lam_oppid')} {dvv:,.0f}")
    return "; ".join(parts) + "."


PO_TEXT = ("po", "poDate", "language", "buyer", "shipTo", "quoteRef", "oppRef", "vpaRef", "requisition", "currency", "paymentTerms",
           "incoterms", "notes")


def _blank(v):
    return "" if isinstance(v, str) and v.strip().upper() in ("-", "N/A", "NA", "NONE") else (v.strip() if isinstance(v, str) else v)


def extract_po(bid, b, stored):
    """A01: the model reads the PO PDF attached to the booking. Code checks it; on any failure the stored extract
    (loaded with the demo data) is used. Returns (extract, path, res, notes)."""
    docs = _q(f"annotations?$select=filename,documentbody&$filter=_objectid_value eq {bid} and endswith(filename,'.pdf')&$top=1")
    if not docs:
        return stored, "Rules fallback", None, [("WARN", "No PO document attached to the booking: stored extract used")]
    pdf = base64.b64decode(docs[0]["documentbody"])
    data, path, res = ai_run("A01", {"channel": stored.get("channel")}, lambda: None,
                             threshold=AGENT_PACK.get("A01", {}).get("threshold", 0.7), files=[(docs[0]["filename"], pdf)], timeout=60)
    if path == "Shadow" and res and res.ok:
        return stored, path, res, [("SHADOW", f"Model read PO {res.data['po']}: {len(res.data['lines'])} line(s), total {res.data['total']:,.2f} (not used)")]
    if path != "AI":
        why = (res.error or f"confidence {res.confidence:.2f}") if res else "AI off"
        return stored, path, res, ([("WARN", f"PO document model not used ({why}): stored extract used")] if res else [])
    d = {k: _blank(data.get(k)) for k in PO_TEXT}
    d["soldTo"] = {k: _blank(v) for k, v in data["soldTo"].items()}
    d["quoteRef"] = re.sub(r"^(quote|quotation)\s*(no\.?|#)?\s*", "", d["quoteRef"], flags=re.I)
    if d["incoterms"]:  # the PDF prints "Net 30, EXW" in one cell
        d["paymentTerms"] = re.sub(rf"[,;/\s]*\b{re.escape(d['incoterms'])}\b\s*$", "", d["paymentTerms"]).strip()
    d["lines"] = [{"line": ln["line"], "material": _blank(ln["material"]), "description": ln["description"], "qty": ln["qty"],
                   "unitPrice": ln["unitPrice"], "amount": ln["amount"]} for ln in data["lines"]]
    d["total"], d["creditApplied"] = data["total"], data["creditApplied"]
    probs = []
    if not d["soldTo"].get("name"):
        probs.append("no customer name read")
    if re.sub(r"\D", "", d["po"]) != re.sub(r"\D", "", b.get("lam_ponumber") or ""):
        probs.append(f"PO number {d['po']} is not the booking's {b.get('lam_ponumber')}")
    for ln in d["lines"]:
        if abs(ln["qty"] * ln["unitPrice"] - ln["amount"]) > max(0.01, 0.0001 * abs(ln["amount"])):
            probs.append(f"line {ln['line']}: {ln['qty']:g} x {ln['unitPrice']:,.2f} is not {ln['amount']:,.2f}")
    if d["lines"] and abs(sum(ln["amount"] for ln in d["lines"]) - d["total"]) > 0.01:
        probs.append(f"line amounts do not add up to the total {d['total']:,.2f}")
    if probs:
        return stored, "Rules fallback", res, [("WARN", f"PO document read rejected ({'; '.join(probs)}): stored extract used")]
    out = dict(stored, **d)
    same = lambda a, b: abs(float(a or 0) - float(b or 0)) < 0.005 if isinstance(a, (int, float)) else str(a or "") == str(b or "")
    diff = [k for k in ("shipTo", "quoteRef", "oppRef", "vpaRef", "paymentTerms", "total", "creditApplied", "currency")
            if not same(out.get(k), stored.get(k))]
    if [(ln["material"], float(ln["qty"]), float(ln["unitPrice"])) for ln in out["lines"]] != \
            [(ln["material"], float(ln["qty"]), float(ln["unitPrice"])) for ln in stored.get("lines") or []]:
        diff.append("lines")
    notes = [("AI", f"PO document {docs[0]['filename']} read by the PO Intake model ({res.latency_ms} ms, confidence {res.confidence:.2f}): "
                    f"{len(d['lines'])} line(s), total {d['currency']} {d['total']:,.2f}; checks passed (PO number, line maths, total)")]
    if diff:
        notes.append(("INFO", f"Model read differs from the stored extract on: {', '.join(diff)} (model values used)"))
    return out, path, res, notes


def po_intake(log_id, log):
    bid = log["_lam_booking_value"]
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,lam_ponumber,lam_bookingstatus,lam_poextract")
    if b.get("lam_bookingstatus") in BOOKED:
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Completed"], "lam_httpstatus": 200,
                                                       "lam_businessstate": f"PO {b.get('lam_ponumber')} is already booked; no action."})
        return
    if not b.get("lam_poextract"):
        raise RuntimeError("booking has no extracted PO data (lam_poextract)")
    po, ai_path, ai_res, ai_notes = extract_po(bid, b, json.loads(b["lam_poextract"]))
    b["lam_poextract"] = json.dumps(po, indent=1, ensure_ascii=False)
    it = Intake(bid, b)
    for lvl, txt in ai_notes:
        it.note(lvl, txt)
    if ai_path == "AI":
        it.patch["lam_poextract"] = b["lam_poextract"]
    status, reason = it.run()
    it.patch["lam_bookingstatus"] = BOOKING[status]
    if status != "Booked":
        it.patch["lam_holdreason"] = reason
    tail = ""
    if status == "Booked":
        it.patch["lam_agentfindings"] = "\n".join(it.findings)
        dv("PATCH", f"lam_bookings({bid})", it.patch)
        tail = it.after_booking()
    for t in it.tasks:
        body = {"subject": t["subject"][:200], "description": f"Owner: {t['owner_role']}\n{t['description']}",
                "lam_exceptiontype": t["ttype"], "lam_detectedby": "PO Intake Agent", "lam_resolution": t["resolved"],
                "scheduledend": (dt.date.today() + dt.timedelta(days=1)).isoformat(),
                f"{regarding_nav('task', 'lam_booking')}@odata.bind": f"/lam_bookings({bid})"}
        if t["owner_id"]:
            body["ownerid@odata.bind"] = f"/systemusers({t['owner_id']})"
        tid = dv("POST", "tasks?$select=activityid", {k: v for k, v in body.items() if v is not None})["activityid"]
        if t["resolved"]:
            dv("PATCH", f"tasks({tid})", {"statecode": 1, "statuscode": 5})
        if not t["resolved"]:
            it.note("ACTION", f"Task for {t['owner_role']}: {t['subject']}")
    it.conf = round(max(it.conf, 0.5), 2)
    it.patch["lam_agentfindings"] = "\n".join(it.findings) + f"\n\nConfidence {it.conf:.2f}"
    dv("PATCH", f"lam_bookings({bid})", it.patch if status != "Booked" else
       {"lam_agentfindings": it.patch["lam_agentfindings"]})
    name = it.patch.get("lam_name") or b.get("lam_name")
    dv("POST", "lam_agentactions", {
        "lam_name": f"PO Intake: PO {it.po['po']} -> {status}", "lam_agent": AGENT_PO_INTAKE,
        "lam_input": json.dumps({k: it.po.get(k) for k in ("po", "channel", "format", "language", "poDate", "soldTo", "shipTo", "quoteRef",
                                                          "oppRef", "vpaRef", "requisition", "total", "lines")}, indent=1, ensure_ascii=False),
        "lam_output": f"{status}: {reason or name}\n" + "\n".join(it.findings),
        "lam_confidence": it.conf, "lam_humandecision": NO_HUMAN if status in ("Booked", "Rejected") else None,
        "lam_regardingref": f"PO {it.po['po']} / {name}", "lam_booking@odata.bind": f"/lam_bookings({bid})",
        **{k: v for k, v in {"lam_path": AI_PATH.get(ai_path) if ai_res or ai_path == "AI" else None,
                             "lam_model": ai_res.model if ai_res else None, "lam_latencyms": ai_res.latency_ms if ai_res else None,
                             "lam_promptversion": ai_res.prompt_version if ai_res else None}.items() if v is not None}})
    outcome = (f"Booked {name} touchless ({tail})." if status == "Booked" else f"{status}: {reason}")
    dv("PATCH", f"lam_integrationlogs({log_id})", {
        "lam_logstatus": LOG["Completed"], "lam_httpstatus": 200, "lam_businessstate": outcome[:400],
        "lam_request": json.dumps(it.po, indent=1, ensure_ascii=False)[:100000],
        "lam_response": json.dumps({"status": status, "reason": reason, "confidence": it.conf, "findings": it.findings}, indent=1)})


def build_sap_createsalesorder_booking(log):
    b = dv("GET", f"lam_bookings({log['_lam_booking_value']})?$select=lam_ponumber,lam_name,lam_bookingunit,lam_poextract,lam_poquoteref,"
                  "_lam_account_value,_lam_shipto_value,_lam_opportunity_value")
    p = json.loads(b["lam_poextract"])
    a = dv("GET", f"accounts({b['_lam_account_value']})?$select=lam_sapsoldto,lam_mdmid")
    ship = dv("GET", f"msdyn_functionallocations({b['_lam_shipto_value']})?$select=lam_partnerid") if b.get("_lam_shipto_value") else {}
    o = dv("GET", f"opportunities({b['_lam_opportunity_value']})?$select=lam_oppid")
    return {"quoteVersion": b.get("lam_poquoteref") or o.get("lam_oppid"), "opportunityId": o.get("lam_oppid"), "poNumber": b["lam_ponumber"],
            "orderType": "ZEVL evaluation (no charge)" if not p.get("total") else "ZOR standard",
            "bookingUnit": b.get("lam_bookingunit"), "soldTo": a.get("lam_sapsoldto") or a.get("lam_mdmid"), "shipTo": ship.get("lam_partnerid"),
            "currency": p.get("currency"), "paymentTerms": p.get("paymentTerms"), "incoterms": p.get("incoterms"),
            "items": [{"material": ln["material"], "qty": ln["qty"], "netPrice": ln["unitPrice"]} for ln in p.get("lines", [])]}


def _post_salesorder(body):
    """Create a sales order; if the POST times out or collides (slow first create), adopt the committed order."""
    try:
        return dv("POST", "salesorders?$select=salesorderid", body)["salesorderid"]
    except Exception as e:
        if "timed out" not in str(e) and "0x80040237" not in str(e):
            raise
        for _ in range(6):
            r = _q(f"salesorders?$select=salesorderid&$filter=lam_sapsoid eq '{_s(body['lam_sapsoid'])}'&$top=1")
            if r:
                return r[0]["salesorderid"]
            time.sleep(10)
        raise


def apply_sap_createsalesorder_booking(log, req, res):
    so, bid = res["SalesOrder"], log["_lam_booking_value"]
    b = dv("GET", f"lam_bookings({bid})?$select=lam_name,lam_ponumber,_lam_account_value,_lam_quote_value,_lam_opportunity_value,_lam_shipto_value")
    existing = _q(f"salesorders?$select=salesorderid&$filter=lam_sapsoid eq '{_s(so)}'&$top=1")
    if existing:
        sid = existing[0]["salesorderid"]
    else:
        pl = None
        if b.get("_lam_quote_value"):
            pl = dv("GET", f"quotes({b['_lam_quote_value']})?$select=_pricelevelid_value").get("_pricelevelid_value")
        if not pl:
            r = _q("pricelevels?$select=pricelevelid&$filter=name eq 'Lam Demo Price List'&$top=1")
            pl = r[0]["pricelevelid"] if r else None
        lines = []
        for i, it in enumerate(req.get("items", [])):
            pr = _q(f"products?$select=productid,_defaultuomid_value&$filter=productnumber eq '{_s(it['material'])}'&$top=1")
            if pr:
                lines.append({"lineitemnumber": (i + 1) * 10, "quantity": it["qty"], "ispriceoverridden": True, "priceperunit": it["netPrice"],
                              "productid@odata.bind": f"/products({pr[0]['productid']})",
                              "uomid@odata.bind": f"/uoms({pr[0]['_defaultuomid_value']})"})
        body = {"name": f"Order {so} (PO {b['lam_ponumber']})", "ordernumber": so, "lam_sapsoid": so, "lam_customerpo": b["lam_ponumber"],
                "description": f"Created from PO intake: booking {b['lam_name']}",
                "customerid_account@odata.bind": f"/accounts({b['_lam_account_value']})", "order_details": lines}
        if pl:
            body["pricelevelid@odata.bind"] = f"/pricelevels({pl})"
        if b.get("_lam_opportunity_value"):
            body["opportunityid@odata.bind"] = f"/opportunities({b['_lam_opportunity_value']})"
        if b.get("_lam_quote_value"):
            body["quoteid@odata.bind"] = f"/quotes({b['_lam_quote_value']})"
        if b.get("_lam_shipto_value"):
            body["lam_shipto@odata.bind"] = f"/msdyn_functionallocations({b['_lam_shipto_value']})"
        sid = _post_salesorder(body)
    dv("PATCH", f"lam_bookings({bid})", {"lam_sapsoid": so, "lam_bookingstatus": BOOKING["Released"],
                                         "lam_salesorder@odata.bind": f"/salesorders({sid})"})
    if req.get("orderType", "").startswith("ZEVL"):
        return f"SAP evaluation order {so} (no charge) created for {b['lam_name']}; release gates met, booking released to ship."
    if b.get("_lam_opportunity_value"):
        o = dv("GET", f"opportunities({b['_lam_opportunity_value']})?$select=lam_transactiontype")
        if o.get("lam_transactiontype") == TXN["Software"]:
            dv("PATCH", f"opportunities({b['_lam_opportunity_value']})", {"lam_orderreference": so})
            new_log("SAP S/4HANA", "LicenseKeys", {"lam_booking": ("lam_bookings", bid), "lam_opportunity": ("opportunities", b["_lam_opportunity_value"])},
                    state=f"Software order {so} created; requesting license keys.")
            return f"SAP sales order {so} created for {b['lam_name']}; booking released; license keys requested."
    return f"SAP sales order {so} created for {b['lam_name']}; booking released."


# ------------------------------------------------------------------ Act II: evaluation tools (2.3) and software (2.4)
TXN = {"Evaluation": 520000004, "Software": 520000005}
GATE_APPROVED, ACCEPT_PASSED = 520000001, 520000001
EVAL_OUT = {"Buy-out": 520000000, "Return": 520000001}
EVAL_COLS = ("lam_oppid,name,estimatedvalue,lam_transactiontype,lam_slottingapproval,lam_shippingapproval,lam_acceptanceresult,"
             "lam_evaloutcome,lam_buyoutpo,lam_returnref,lam_evaluationterms,_ownerid_value,_customerid_value")


def eval_missing_gates(o):
    return [n for n, c in (("slotting approval", "lam_slottingapproval"), ("shipping approval", "lam_shippingapproval"))
            if o.get(c) != GATE_APPROVED]


def _live_log(flt):
    return _q(f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter={flt} and lam_logstatus ne {LOG['Failed']}")


def _opp_task(oid, subject, description, owner=None):
    if _q(f"tasks?$select=activityid&$top=1&$filter=_regardingobjectid_value eq {oid} and statecode eq 0 and subject eq '{_s(subject[:200])}'"):
        return
    body = {"subject": subject[:200], "description": description, "lam_detectedby": "Lam integration service",
            "scheduledend": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
            f"{regarding_nav('task', 'opportunity')}@odata.bind": f"/opportunities({oid})"}
    if owner:
        body["ownerid@odata.bind"] = f"/systemusers({owner})"
    dv("POST", "tasks", body)


def _eval_order(oid):
    """The released zero-value evaluation booking (holds the SAP evaluation order)."""
    for b in _q(f"lam_bookings?$select=lam_bookingid,lam_name,lam_sapsoid,lam_bookingstatus,lam_poamount,_lam_account_value,_lam_shipto_value"
                f"&$filter=_lam_opportunity_value eq {oid}"):
        if not b.get("lam_poamount") and b.get("lam_bookingstatus") == BOOKING["Released"] and b.get("lam_sapsoid"):
            return b
    return None


def eval_changed(opp_id):
    """Evaluation opportunity updated (shipping approval, outcome): release the zero-value order once all gates are met,
    then convert (buy-out) or return the tool in SAP."""
    o = dv("GET", f"opportunities({opp_id})?$select={EVAL_COLS}")
    if o.get("lam_transactiontype") != TXN["Evaluation"]:
        return
    if not eval_missing_gates(o):
        for b in _q(f"lam_bookings?$select=lam_bookingid,lam_name,lam_poamount&$filter=_lam_opportunity_value eq {opp_id} "
                    f"and lam_bookingstatus eq {BOOKING['Booked']}"):
            if not b.get("lam_poamount") and not _live_log(f"_lam_booking_value eq {b['lam_bookingid']} and lam_operation eq 'CreateSalesOrder'"):
                new_log("SAP S/4HANA", "CreateSalesOrder", {"lam_booking": ("lam_bookings", b["lam_bookingid"]),
                                                            "lam_opportunity": ("opportunities", opp_id)},
                        state=f"Release gates met for {b['lam_name']} (booked, slotting approved, shipping approved): "
                              "creating the SAP evaluation order.")
    outcome = o.get("lam_evaloutcome")
    if outcome is None:
        return
    order = _eval_order(opp_id)
    if not order:
        _opp_task(opp_id, f"Eval {o['lam_oppid']}: outcome set before the evaluation tool was released",
                  "The evaluation outcome was recorded, but there is no released SAP evaluation order yet. "
                  "Check the booking and release gates.", o.get("_ownerid_value"))
        return
    if outcome == EVAL_OUT["Buy-out"]:
        if o.get("lam_acceptanceresult") != ACCEPT_PASSED:
            _opp_task(opp_id, f"Eval {o['lam_oppid']}: buy-out requested before acceptance passed",
                      "Record a passed acceptance result before converting the evaluation tool to a sale.", o.get("_ownerid_value"))
            return
        if not o.get("lam_buyoutpo"):
            _opp_task(opp_id, f"Eval {o['lam_oppid']}: obtain the customer's buy-out PO",
                      f"Buy-out at {o.get('estimatedvalue') or 0:,.0f} per the evaluation terms. Enter the buy-out PO number on "
                      f"{o['lam_oppid']} to convert SAP evaluation order {order['lam_sapsoid']}.", o.get("_ownerid_value"))
            return
        if not _live_log(f"_lam_opportunity_value eq {opp_id} and lam_operation eq 'EvalConversion'"):
            new_log("SAP S/4HANA", "EvalConversion", {"lam_opportunity": ("opportunities", opp_id)},
                    state=f"Buy-out: converting evaluation order {order['lam_sapsoid']} to a sale under PO {o['lam_buyoutpo']}.")
    elif not _live_log(f"_lam_opportunity_value eq {opp_id} and lam_operation eq 'EvalReturn'"):
        new_log("SAP S/4HANA", "EvalReturn", {"lam_opportunity": ("opportunities", opp_id)},
                state=f"Return: creating the SAP return order for evaluation order {order['lam_sapsoid']}.")


def _eval_req(log):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select={EVAL_COLS}")
    order = _eval_order(oid) or {}
    a = dv("GET", f"accounts({o['_customerid_value']})?$select=lam_sapsoldto,lam_mdmid")
    return o, order, {"opportunityId": o["lam_oppid"], "evaluationOrder": order.get("lam_sapsoid"), "soldTo": a.get("lam_sapsoldto") or a.get("lam_mdmid"),
                      "evaluationTerms": o.get("lam_evaluationterms")}


def build_sap_evalconversion(log):
    o, _, req = _eval_req(log)
    req.update(buyoutPo=o.get("lam_buyoutpo"), netPrice=o.get("estimatedvalue"), currency="USD")
    return req


def build_sap_evalreturn(log):
    return _eval_req(log)[2]


def mock_sap_evalconversion(req, fx):
    if not req.get("evaluationOrder"):
        return 422, {"error": "NO_EVALUATION_ORDER", "message": "No released evaluation order to convert."}
    so = f"{stable_num(req['evaluationOrder'], req.get('buyoutPo'), digits=7) + 1000000:07d}"
    return 201, {"SalesOrder": so, "SalesOrderType": "ZOR", "ReferenceSDDocument": req["evaluationOrder"], "ConversionType": fx.get("conversionType"),
                 "PurchaseOrderByCustomer": req.get("buyoutPo"), "NetAmount": req.get("netPrice"), "TransactionCurrency": req.get("currency"),
                 "message": "Evaluation order closed; loaned equipment converted to customer-owned on sale order."}


def mock_sap_evalreturn(req, fx):
    if not req.get("evaluationOrder"):
        return 422, {"error": "NO_EVALUATION_ORDER", "message": "No released evaluation order to return."}
    n = stable_num(req["evaluationOrder"], "return", digits=5)
    pickup = dt.date.today() + dt.timedelta(days=fx.get("pickupDays", 10))
    return 201, {"ReturnOrder": f"{6000000 + n:07d}", "SalesOrderType": "ZRE", "ReferenceSDDocument": req["evaluationOrder"],
                 "RMA": f"RMA-{n:05d}", "PickupDate": pickup.isoformat(), "Freight": fx.get("freight"), "message": "Return order created."}


def mock_sap_licensekeys(req, fx):
    start = dt.date.fromisoformat(req["startDate"])
    months = int(req.get("termMonths") or 12)
    m = start.month - 1 + months
    end = dt.date(start.year + m // 12, m % 12 + 1, min(start.day, 28)) - dt.timedelta(days=1)
    keys = [f"LISC{stable_num(req['salesOrder'], it['material'], i, digits=6):06d}" for it in req["items"] for i in range(int(it["qty"]))]
    return 200, {"salesOrder": req["salesOrder"], "licenseKeys": keys, "licenseServer": fx.get("licenseServer"),
                 "entitlementStart": start.isoformat(), "entitlementEnd": end.isoformat(), "termMonths": months}


def build_sap_licensekeys(log):
    b = dv("GET", f"lam_bookings({log['_lam_booking_value']})?$select=lam_sapsoid,lam_poextract")
    o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select=lam_oppid,lam_subscriptionmonths,lam_renewaluplift")
    p = json.loads(b["lam_poextract"])
    return {"salesOrder": b.get("lam_sapsoid"), "opportunityId": o["lam_oppid"], "termMonths": o.get("lam_subscriptionmonths") or 12,
            "startDate": dt.date.today().isoformat(), "items": [{"material": ln["material"], "qty": ln["qty"]} for ln in p["lines"]]}


def apply_sap_evalconversion(log, req, res):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select={EVAL_COLS}")
    order = _eval_order(oid)
    so, po_no, price = res["SalesOrder"], req["buyoutPo"], req["netPrice"] or 0
    prod = _q("products?$select=productid,_defaultuomid_value&$filter=productnumber eq 'KIYO-GX'&$top=1")
    pl = _q("pricelevels?$select=pricelevelid&$filter=name eq 'Lam Demo Price List'&$top=1")
    body = {"name": f"Order {so} (buy-out PO {po_no})", "ordernumber": so, "lam_sapsoid": so, "lam_customerpo": po_no,
            "description": f"Created from evaluation conversion: {o['lam_oppid']} evaluation order {req['evaluationOrder']}",
            "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})", "opportunityid@odata.bind": f"/opportunities({oid})"}
    if pl:
        body["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    if prod:
        body["order_details"] = [{"lineitemnumber": 10, "quantity": 1, "ispriceoverridden": True, "priceperunit": price,
                                  "productid@odata.bind": f"/products({prod[0]['productid']})",
                                  "uomid@odata.bind": f"/uoms({prod[0]['_defaultuomid_value']})"}]
    sid = _post_salesorder(body)
    nn = len([b for b in _q(f"lam_bookings?$select=lam_bookingstatus&$filter=_lam_opportunity_value eq {oid}") if b.get("lam_bookingstatus") in BOOKED]) + 1
    unit = f"{o['lam_oppid']}-{nn:02d}"
    bk = {"lam_name": f"BK-{unit}", "lam_bookingunit": unit, "lam_ponumber": po_no, "lam_poamount": price, "lam_bookedvalue": price,
          "lam_bookingstatus": BOOKING["Released"], "lam_bookeddate": dt.date.today().isoformat(), "lam_sapsoid": so,
          "lam_approver": "SAP evaluation conversion (buy-out)", "lam_touchless": True, "lam_pooppref": f"FID {o['lam_oppid']}",
          "lam_agentfindings": f"[OK] Acceptance passed; buy-out at {price:,.0f} per evaluation terms.\n"
                               f"[OK] SAP converted evaluation order {req['evaluationOrder']} to sale order {so} ({res.get('ConversionType')}).",
          "lam_opportunity@odata.bind": f"/opportunities({oid})", "lam_account@odata.bind": f"/accounts({o['_customerid_value']})",
          "lam_salesorder@odata.bind": f"/salesorders({sid})"}
    if order and order.get("_lam_shipto_value"):
        bk["lam_shipto@odata.bind"] = f"/msdyn_functionallocations({order['_lam_shipto_value']})"
    new_bid = dv("POST", "lam_bookings?$select=lam_bookingid", bk)["lam_bookingid"]
    dv("PATCH", f"lam_integrationlogs({log['lam_integrationlogid']})", {"lam_booking@odata.bind": f"/lam_bookings({new_bid})"})
    dv("PATCH", f"opportunities({oid})", {"lam_orderreference": so})
    roll = rollup_booked(oid)
    return f"Buy-out: SAP converted evaluation order {req['evaluationOrder']} to sale order {so}; booked {bk['lam_name']} {price:,.0f}. {roll}"[:400]


def apply_sap_evalreturn(log, req, res):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select=lam_oppid,_ownerid_value")
    dv("PATCH", f"opportunities({oid})", {"lam_returnref": res["RMA"]})
    _opp_task(oid, f"Eval {o['lam_oppid']}: de-install and return pickup {res['PickupDate']} ({res['RMA']})",
              f"SAP return order {res['ReturnOrder']} ({res['RMA']}) against evaluation order {req['evaluationOrder']}. "
              f"Freight: {res.get('Freight')}. Schedule FSE de-install and crating before pickup on {res['PickupDate']}.\nOwner: Logistics / FSE",
              o.get("_ownerid_value"))
    return f"Return: SAP return order {res['ReturnOrder']} ({res['RMA']}), pickup {res['PickupDate']}; de-install task created."


def apply_sap_licensekeys(log, req, res):
    oid = log["_lam_opportunity_value"]
    o = dv("GET", f"opportunities({oid})?$select=lam_oppid,name,estimatedvalue,lam_renewaluplift,lam_subscriptionmonths,lam_discounttier,"
                  "_customerid_value,_lam_functionallocation_value,_lam_renewalopportunity_value,_ownerid_value")
    keys = ", ".join(res["licenseKeys"])
    dv("PATCH", f"opportunities({oid})", {"lam_licensekeys": keys[:400]})
    uplift = o.get("lam_renewaluplift") or 0
    value = round((o.get("estimatedvalue") or 0) * (1 + uplift / 100), 2)
    end = dt.date.fromisoformat(res["entitlementEnd"])
    rid, ren = o.get("_lam_renewalopportunity_value"), None
    if not rid:
        ren = (FIXTURES.get("sap.licensekeys", {}).get("renewalIds") or {}).get(o["lam_oppid"]) or f"R{o['lam_oppid']}"
        body = {"name": f"Software renewal {ren} - {o['name'].split(' - ')[-1]}", "lam_oppid": ren,
                "lam_opptype": OPPTYPE["Transaction"], "lam_transactiontype": TXN["Software"], "lam_newrenewal": 520000001,
                "estimatedvalue": value, "estimatedclosedate": (end - dt.timedelta(days=60)).isoformat(),
                "lam_contractstart": (end + dt.timedelta(days=1)).isoformat(), "lam_subscriptionmonths": res["termMonths"],
                "lam_renewaluplift": uplift, "lam_discounttier": o.get("lam_discounttier"),
                "description": f"Created at booking of {o['lam_oppid']} (SAP order {req['salesOrder']}): renews license(s) {keys} "
                               f"ending {end.isoformat()} at {uplift:g}% uplift.",
                "customerid_account@odata.bind": f"/accounts({o['_customerid_value']})",
                "parentaccountid@odata.bind": f"/accounts({o['_customerid_value']})"}
        if o.get("_lam_functionallocation_value"):
            body["lam_functionallocation@odata.bind"] = f"/msdyn_functionallocations({o['_lam_functionallocation_value']})"
        rid = dv("POST", "opportunities?$select=opportunityid", {k: v for k, v in body.items() if v is not None})["opportunityid"]
        dv("PATCH", f"opportunities({oid})", {"lam_renewalopportunity@odata.bind": f"/opportunities({rid})"})
    tail = f"renewal {ren} created at {value:,.0f} ({uplift:g}% uplift), closes {(end - dt.timedelta(days=60)).isoformat()}" if ren \
        else "renewal opportunity already linked"
    return f"License keys {keys} issued ({res['entitlementStart']} to {res['entitlementEnd']}); {tail}."[:400]


MOCKS.update({"sap.evalconversion": mock_sap_evalconversion, "sap.evalreturn": mock_sap_evalreturn, "sap.licensekeys": mock_sap_licensekeys})
BUILDERS.update({"sap.evalconversion": build_sap_evalconversion, "sap.evalreturn": build_sap_evalreturn, "sap.licensekeys": build_sap_licensekeys})
APPLY.update({"sap.evalconversion": apply_sap_evalconversion, "sap.evalreturn": apply_sap_evalreturn, "sap.licensekeys": apply_sap_licensekeys})


# ------------------------------------------------------------------ Act III 3.1: services contract (Account 360 -> quote -> contract -> entitlements)
COVERAGE = {"Covered": 520000000, "Under Warranty": 520000001, "Warranty Ending": 520000002, "Uncovered": 520000003, "Not Installed": 520000004}
COVERAGE_NAME = {v: k for k, v in COVERAGE.items()}
AGR_TYPE = {"Service": 520000000, "Results-Based": 520000001, "Spares Forecast": 520000002, "Default": 520000005}
AGR_STATUS = {"Estimate": 690970000, "Active": 690970001, "Expired": 690970002, "Cancelled": 690970003}
PAYTERMS = {"Net 30": (1, 30), "Net 45": (3, 45), "Net 60": (4, 60), "Net 90": (520000000, 90)}
TOOL_DOWN, DEALTYPE_SERVICES, TXN_SERVICES, OPPKIND_SERVICES = 520000001, 520000002, 520000001, 520000001
CONTRACT_SERVICE, FIXED_PRICE, NEW_BUSINESS, ENT_SERVICE, AGENT_DEAL_DESK = 520000000, 520000002, 520000000, 520000001, 520000001
LEGAL_REVIEW = {"Not Required": 520000000, "Pending": 520000001, "Approved": 520000002}
MARGIN_FLOOR, RENEWAL_NOTICE_DAYS, WARRANTY_NOTICE_DAYS = 35.0, 180, 90
FROM_A360, FROM_ICERTIS = "Created from Account 360", "Created from Icertis"
PRICE_LIST = "Lam Demo Price List"


def _d(v):
    return dt.date.fromisoformat(str(v)[:10]) if v else None


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return dt.date(d.year + y, m + 1, min(d.day, 28))


def _months(a, b):
    return round((b.year - a.year) * 12 + b.month - a.month + (b.day - a.day) / 30.0, 2)


WHOLE_WORD_OPS = ("fsagent.", "ei.")  # Scenario 5 internal operations: messages end at a whole word
_whole_word_logs = set()


def _done(log_id, outcome, response=None, failed=False):
    short = outcome[:400]
    if len(outcome) > 400 and log_id in _whole_word_logs:
        # end at a whole word; the full text stays in lam_response
        short = outcome[:399].rsplit(" ", 1)[0].rstrip(" ,;:") + "\u2026"
        if response is None:
            response = {"outcome": outcome}
        elif isinstance(response, dict):
            response = {"outcome": outcome, **response}
    body = {"lam_logstatus": LOG["Failed" if failed else "Completed"], "lam_httpstatus": 422 if failed else 200,
            "lam_businessstate": short}
    if response is not None:
        body["lam_response"] = json.dumps(response, indent=1, default=str)[:100000]
    dv("PATCH", f"lam_integrationlogs({log_id})", body)


def _next_free(es, col, start, fmt="{}", contains=False):
    n = start
    while _q(f"{es}?$select={col}&$top=1&$filter=" + (f"startswith({col},'{fmt.format(n)}')" if contains else f"{col} eq '{fmt.format(n)}'")):
        n += 1
    return n


def _agreements(aid):
    return _q("msdyn_agreements?$select=msdyn_agreementid,msdyn_name,lam_contractnumber,lam_contracttype,msdyn_systemstatus,"
              f"msdyn_startdate,msdyn_enddate,lam_coveredtools&$filter=_msdyn_serviceaccount_value eq {aid}")


ASSET_COLS = ("msdyn_customerassetid,msdyn_name,lam_equipmentid,lam_installdate,lam_warrantyend,lam_toolstatus,lam_configasmaintained,"
              "lam_configasshipped,lam_coveragestatus,lam_coverageend,_msdyn_product_value,_msdyn_functionallocation_value,_msdyn_account_value")


def coverage_of(a, agrs, today):
    """Coverage for one installed tool from its contracts and warranty. Returns (status, note, covered-until, active service contract)."""
    eq = a.get("lam_equipmentid") or ""
    mine = [g for g in agrs if eq and eq in (g.get("lam_coveredtools") or "").split()]
    live = [g for g in mine if g.get("msdyn_systemstatus") in (AGR_STATUS["Active"], AGR_STATUS["Estimate"])
            and _d(g.get("msdyn_enddate")) and _d(g["msdyn_enddate"]) >= today]
    svc = [g for g in live if g.get("lam_contracttype") in (AGR_TYPE["Service"], AGR_TYPE["Results-Based"])
           and g.get("msdyn_systemstatus") == AGR_STATUS["Active"]]
    spares = [g for g in live if g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"]]
    lapsed = [g for g in mine if g not in live and g.get("lam_contracttype") in (AGR_TYPE["Service"], AGR_TYPE["Results-Based"])]
    notes, until, contract = [], None, None
    if svc:
        contract = max(svc, key=lambda g: _d(g["msdyn_enddate"]))
        until = _d(contract["msdyn_enddate"])
        status = "Covered"
        days = (until - today).days
        notes.append(f"Service contract {contract.get('lam_contractnumber') or contract['msdyn_name']} to {until}"
                     + (f"; renewal due (ends in {days} days)" if days <= RENEWAL_NOTICE_DAYS else ""))
    else:
        install, wend = _d(a.get("lam_installdate")), _d(a.get("lam_warrantyend"))
        if not install:
            status = "Not Installed"
            notes.append("Not installed yet; the warranty starts at installation")
        elif wend and wend >= today:
            until = wend
            status = "Warranty Ending" if (wend - today).days <= WARRANTY_NOTICE_DAYS else "Under Warranty"
            notes.append(f"Warranty to {wend}" + (f" (ends in {(wend - today).days} days)" if status == "Warranty Ending" else ""))
        else:
            status = "Uncovered"
            notes.append(f"Warranty ended {wend}" if wend else "No warranty on record")
            for g in lapsed:
                notes.append(f"contract {g.get('lam_contractnumber') or g['msdyn_name']} expired {str(g.get('msdyn_enddate'))[:10]}")
    if spares:
        g = spares[0]
        s = _d(g.get("msdyn_startdate"))
        notes.append(f"spares contract {g.get('lam_contractnumber')}" + (f" from {s}" if s and s > today else "")
                     + ": parts at contract price and the machine-down break-fix entitlement (not a full service contract)")
    if a.get("lam_toolstatus") == TOOL_DOWN and status not in ("Covered", "Not Installed"):
        notes.append("tool is Down: billable inspection needed before it can be covered")
    return status, "; ".join(notes), until, contract


def services_coveragescan(log_id, log):
    aid = log["_lam_account_value"]
    today = _d(json.loads(log.get("lam_request") or "{}").get("asOf")) or dt.date.today()
    agrs = _agreements(aid)
    rows, counts = [], {}
    for a in _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=_msdyn_account_value eq {aid}&$orderby=lam_equipmentid"):
        status, note, until, contract = coverage_of(a, agrs, today)
        patch = {"lam_coveragestatus": COVERAGE[status], "lam_coveragenote": note[:400], "lam_coverageend": until.isoformat() if until else None}
        dv("PATCH", f"msdyn_customerassets({a['msdyn_customerassetid']})", patch)
        counts[status] = counts.get(status, 0) + 1
        rows.append({"equipmentId": a.get("lam_equipmentid"), "status": status, "note": note, "until": until})
    renewals = [g.get("lam_contractnumber") for g in agrs if g.get("msdyn_systemstatus") == AGR_STATUS["Active"]
                and g.get("lam_contracttype") in (AGR_TYPE["Service"], AGR_TYPE["Results-Based"]) and _d(g.get("msdyn_enddate"))
                and 0 <= (_d(g["msdyn_enddate"]) - today).days <= RENEWAL_NOTICE_DAYS]
    summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items(), key=lambda x: COVERAGE[x[0]]))
    _done(log_id, f"Coverage scan as of {today}: {summary}." + (f" Renewal due: {', '.join(renewals)}." if renewals else ""),
          {"asOf": today, "tools": rows, "renewalsDue": renewals})


def services_createopportunity(log_id, log, complete=True):
    aid = log["_lam_account_value"]
    rq = json.loads(log.get("lam_request") or "{}")
    ids = rq.get("assets") or []
    acct = dv("GET", f"accounts({aid})?$select=name,lam_mdmid,_ownerid_value")
    assets = [dv("GET", f"msdyn_customerassets({i})?$select={ASSET_COLS}&$expand=msdyn_product($select=name,productnumber)") for i in ids]
    take, refused = [], []
    for a in assets:
        if a.get("lam_coveragestatus") == COVERAGE["Not Installed"] or not a.get("lam_installdate"):
            refused.append(f"{a['lam_equipmentid']}: not installed yet; covered by the new tool warranty at installation")
        elif a.get("lam_toolstatus") == TOOL_DOWN:
            refused.append(f"{a['lam_equipmentid']}: tool is Down; quote a billable inspection first")
        else:
            take.append(a)
    if not take:
        _done(log_id, "No opportunity created: " + "; ".join(refused or ["no tools selected"]), {"refused": refused}, failed=True)
        return
    prod = rq.get("product") or "SVC-FLEET-MATCH"
    sp = _q(f"products?$select=productid,name,_defaultuomid_value&$filter=productnumber eq '{_s(prod)}'&$top=1")[0]
    pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")
    fabs = {a.get("_msdyn_functionallocation_value") for a in take if a.get("_msdyn_functionallocation_value")}
    fab = None
    if fabs:
        f = dv("GET", f"msdyn_functionallocations({next(iter(fabs))})?$select=_msdyn_parentfunctionallocation_value")
        fab = f.get("_msdyn_parentfunctionallocation_value") or next(iter(fabs))
    eqs = " ".join(a["lam_equipmentid"] for a in take)
    deal_no = _next_free("opportunities", "lam_oppid", 70003)
    cid_no = _next_free("opportunities", "lam_oppid", 12350)
    q_no = _next_free("quotes", "lam_quoteversionid", 400131, "{}_", contains=True)
    desc = f"{FROM_A360}: uncovered / ending coverage on tools {eqs} ({dt.date.today()})."
    common = {"customerid_account@odata.bind": f"/accounts({aid})", "parentaccountid@odata.bind": f"/accounts({aid})"}
    if pl:
        common["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    deal = dv("POST", "opportunities?$select=opportunityid", {
        **common, "name": f"Deal {deal_no} - {acct['name']} services", "lam_oppid": str(deal_no), "lam_opptype": OPPTYPE["Deal"],
        "lam_dealtype": DEALTYPE_SERVICES, "lam_dealstatus": DEAL["Draft"], "lam_contracttype": CONTRACT_SERVICE,
        "lam_paymentterms": "Net 30", "description": desc})["opportunityid"]
    cid_body = {**common, "name": f"CID {cid_no} - {sp['name']} ({len(take)} tools)", "lam_oppid": str(cid_no),
                "lam_opptype": OPPTYPE["Transaction"], "lam_transactiontype": TXN_SERVICES, "lam_opportunitytype": OPPKIND_SERVICES,
                "lam_newrenewal": NEW_BUSINESS, "lam_contracttype": CONTRACT_SERVICE, "lam_margintarget": MARGIN_FLOOR,
                "lam_includesservices": True, "description": desc, "lam_deal@odata.bind": f"/opportunities({deal})",
                "lam_serviceproduct@odata.bind": f"/products({sp['productid']})"}
    if fab:
        cid_body["lam_functionallocation@odata.bind"] = f"/msdyn_functionallocations({fab})"
    cid = dv("POST", "opportunities?$select=opportunityid", cid_body)["opportunityid"]
    groups = {}
    for a in take:
        groups.setdefault(a["_msdyn_product_value"], []).append(a)
    for i, (pid, grp) in enumerate(groups.items(), 1):
        uom = (_q(f"products?$select=_defaultuomid_value&$filter=productid eq {pid}") or [{}])[0].get("_defaultuomid_value")
        dv("POST", "opportunityproducts", {
            "quantity": float(len(grp)), "ispriceoverridden": True, "priceperunit": 0, "lam_toolset": i,
            "lam_equipmentids": " ".join(a["lam_equipmentid"] for a in grp),
            "lam_toolconfiguration": "; ".join(sorted({a.get("lam_configasmaintained") or a.get("lam_configasshipped") or "N/A" for a in grp})),
            "opportunityid@odata.bind": f"/opportunities({cid})", "productid@odata.bind": f"/products({pid})",
            "uomid@odata.bind": f"/uoms({uom})"})
    qbody = {"name": f"Quote {q_no}_v1", "lam_quoteversionid": f"{q_no}_v1", "quotenumber": str(q_no),
             "lam_versiontype": VERSION["Configured"], "lam_isprimary": True, "description": desc,
             "customerid_account@odata.bind": f"/accounts({aid})", "opportunityid@odata.bind": f"/opportunities({cid})"}
    if pl:
        qbody["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    qid = dv("POST", "quotes?$select=quoteid", qbody)["quoteid"]
    resp = {"deal": {"id": deal, "oppid": str(deal_no)}, "cid": {"id": cid, "oppid": str(cid_no)},
            "quote": {"id": qid, "version": f"{q_no}_v1"}, "tools": eqs.split(), "refused": refused}
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_opportunity@odata.bind": f"/opportunities({cid})", "lam_quote@odata.bind": f"/quotes({qid})"})
    state = (f"Created Deal {deal_no}, CID {cid_no} and quote {q_no}_v1 for tools {eqs}."
             + (f" Not included: {'; '.join(refused)}." if refused else ""))
    if complete:
        _done(log_id, state, resp)
    return state, resp


def _pms(a):
    m = re.search(r"(\d+)\s*PMs?", (a.get("lam_configasmaintained") or a.get("lam_configasshipped") or ""))
    if m:
        return int(m.group(1))
    return 4 if "flex" in ((a.get("msdyn_product") or {}).get("name") or "").lower() else 6


def _quote_ctx(qid):
    q = dv("GET", f"quotes({qid})?$select=quoteid,name,lam_quoteversionid,statecode,lam_serviceconfig,lam_versiontype,_opportunityid_value,"
                  "_customerid_value,_lam_agreement_value,effectivefrom,effectiveto,paymenttermscode,totalamount")
    cid = dv("GET", f"opportunities({q['_opportunityid_value']})?$select=opportunityid,lam_oppid,name,_lam_deal_value,_customerid_value,"
                    "_lam_serviceproduct_value")
    deal = dv("GET", f"opportunities({cid['_lam_deal_value']})?$select=opportunityid,{DEAL_COLS}") if cid.get("_lam_deal_value") else None
    return q, cid, deal


def services_configure(log_id, log):
    qid = log["_lam_quote_value"]
    rq = json.loads(log.get("lam_request") or "{}")
    q, cid, deal = _quote_ctx(qid)
    if q.get("statecode") != 0:
        _done(log_id, f"{q['lam_quoteversionid']} is not a draft; create a new version to change the configuration.", failed=True)
        return
    today = dt.date.today()
    aid = q["_customerid_value"]
    agrs = _agreements(aid)
    eqs = " ".join(l.get("lam_equipmentids") or "" for l in _q(f"opportunityproducts?$select=lam_equipmentids&$filter=_opportunityid_value eq {cid['opportunityid']}")).split()
    assets = [a for eq in eqs for a in _q(f"msdyn_customerassets?$select={ASSET_COLS}&$expand=msdyn_product($select=name)"
                                          f"&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")]
    prod_no = rq.get("product") or "SVC-FLEET-MATCH"
    sp = _q(f"products?$select=productid,name,price,lam_unitcost,lam_standardfeatures,lam_servicelevel,_defaultuomid_value"
            f"&$filter=productnumber eq '{_s(prod_no)}'&$top=1")[0]
    opts = [_q(f"products?$select=productid,productnumber,name,price,lam_unitcost&$filter=productnumber eq '{_s(o)}'&$top=1")[0]
            for o in rq.get("options") or []]
    rate = (sp.get("price") or 0) + sum(o.get("price") or 0 for o in opts)
    crate = (sp.get("lam_unitcost") or 0) + sum(o.get("lam_unitcost") or 0 for o in opts)
    agreed = _d(rq.get("agreedStart")) or dt.date(today.year + 1, 1, 1)
    ends = [_d(g["msdyn_enddate"]) for g in agrs if g.get("msdyn_systemstatus") in (AGR_STATUS["Active"], AGR_STATUS["Estimate"])
            and g.get("lam_contracttype") != AGR_TYPE["Default"] and _d(g.get("msdyn_enddate")) and _d(g["msdyn_enddate"]) > agreed]
    coterm = max(ends) if rq.get("coterm", True) and ends else None
    end = coterm or _add_months(agreed, int(rq.get("months") or 12))
    terms = rq.get("paymentTerms") or "Net 30"
    clauses = [c.strip() for c in rq.get("clauses") or [] if c and c.strip()]
    extra = float(rq.get("extraDiscount") or 0)
    tools, total_pm = [], 0
    for a in assets:
        _, _, until, contract = coverage_of(a, agrs, today)
        start, why = agreed, "agreed start"
        wend = _d(a.get("lam_warrantyend"))
        if wend and wend + dt.timedelta(days=1) > start:
            start, why = wend + dt.timedelta(days=1), f"day after warranty ends {wend}"
        if contract and until and until + dt.timedelta(days=1) > start:
            start, why = until + dt.timedelta(days=1), f"day after contract {contract.get('lam_contractnumber')} ends {until} (no double coverage)"
        pms = _pms(a)
        total_pm += pms
        tools.append({"asset": a, "eq": a["lam_equipmentid"], "start": start, "startReason": why, "pms": pms,
                      "months": _months(start, end) if end > start else 0})
    vol = 8.0 if total_pm >= 24 else 5.0 if total_pm >= 12 else 0.0
    for old in _q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid}"):
        dv("DELETE", f"quotedetails({old['quotedetailid']})")
    opt_names = ", ".join(o["name"] for o in opts) or "None"
    tot = {"list12": 0, "prorated": 0, "net": 0, "cost": 0}
    for i, t in enumerate(tools, 1):
        list12 = rate * t["pms"] * 12
        prorated = round(rate * t["pms"] * t["months"], 2)
        v_amt = round(prorated * vol / 100, 2)
        x_amt = round((prorated - v_amt) * extra / 100, 2)
        net = round(prorated - v_amt - x_amt, 2)
        cost = round(crate * t["pms"] * t["months"], 2)
        margin = round((net - cost) / net * 100, 1) if net else 0
        steps = [{"label": f"List (12 months x {t['pms']} PMs x {rate:,.0f})", "amount": list12},
                 {"label": f"Co-terminus proration ({t['months']:g} months from {t['start']})", "amount": round(prorated - list12, 2)},
                 {"label": f"Volume discount {vol:g}% ({total_pm} PMs)", "amount": -v_amt}]
        if extra:
            steps.append({"label": f"Requested discount {extra:g}%", "amount": -x_amt})
        steps.append({"label": "Net price", "amount": net, "total": True})
        wf = {"steps": steps, "cost": cost, "margin": margin, "floor": MARGIN_FLOOR, "belowFloor": margin < MARGIN_FLOOR,
              "start": t["start"], "end": end - dt.timedelta(days=1), "startReason": t["startReason"]}
        t.update(list12=list12, prorated=prorated, net=net, cost=cost, margin=margin)
        for k in ("list12", "prorated", "net", "cost"):
            tot[k] += t[k]
        dv("POST", "quotedetails", {
            "lineitemnumber": i, "quantity": 1, "ispriceoverridden": True, "priceperunit": net, "lam_listprice": list12,
            "lam_finalprice": net, "lam_discountpct": round((prorated - net) / prorated * 100, 2) if prorated else 0,
            "lam_linecost": cost, "lam_waterfall": json.dumps(wf, default=str), "lam_servicestart": t["start"].isoformat(),
            "lam_serviceend": (end - dt.timedelta(days=1)).isoformat(), "lam_toolset": i, "lam_equipmentids": t["eq"],
            "lam_toolconfiguration": t["asset"].get("lam_configasmaintained") or f"{t['pms']} PMs (default)",
            "lam_coveredtool": t["asset"].get("msdyn_name"), "lam_commercialmodel": FIXED_PRICE,
            "lam_standardfeatures": sp.get("lam_standardfeatures"), "lam_optionalfeatures": opt_names, "lam_servicelevel": sp.get("lam_servicelevel"),
            "description": f"{t['eq']}: {t['pms']} PMs x {t['months']:g} months from {t['start']} ({t['startReason']}).",
            "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({sp['productid']})",
            "uomid@odata.bind": f"/uoms({sp['_defaultuomid_value']})"})
    margin = round((tot["net"] - tot["cost"]) / tot["net"] * 100, 2) if tot["net"] else 0
    disc = round((tot["prorated"] - tot["net"]) / tot["prorated"] * 100, 2) if tot["prorated"] else 0
    result = {"tools": [{k: t[k] for k in ("eq", "start", "startReason", "pms", "months", "list12", "prorated", "net", "cost", "margin")}
                        for t in tools],
              "end": end, "coterminus": bool(coterm), "ratePerPmMonth": rate, "costPerPmMonth": crate, "volumeDiscount": vol,
              "totals": {**tot, "margin": margin, "discount": disc}}
    first = min((t["start"] for t in tools), default=agreed)
    dv("PATCH", f"quotes({qid})", {
        "effectivefrom": first.isoformat(), "effectiveto": (end - dt.timedelta(days=1)).isoformat(),
        "paymenttermscode": PAYTERMS.get(terms, PAYTERMS["Net 30"])[0], "lam_contractmonths": round(_months(first, end)),
        "lam_serviceconfig": json.dumps({"input": rq, "result": result}, indent=1, default=str),
        "lam_configuration": f"{sp['name']} + {opt_names}; {len(tools)} tools / {total_pm} PMs; co-term to {end}"[:400],
        "lam_icertisresult": None, "lam_proposalstatus": None, "lam_proposaldata": None, "lam_propsummary": None,
        "lam_propscope": None, "lam_propvalue": None, "lam_propassumptions": None})
    dv("PATCH", f"opportunities({cid['opportunityid']})", {"estimatedvalue": round(tot["net"], 2), "lam_margin": margin,
                                                          "lam_contractstart": first.isoformat(),
                                                          "lam_contractmonths": round(_months(first, end))})
    state = ""
    if deal:
        dpatch = {"estimatedvalue": round(tot["net"], 2), "lam_costsnapshot": round(tot["cost"], 2), "lam_margin": margin,
                  "lam_discountmax": disc, "lam_paymentterms": terms, "lam_nonstandardclauses": "\n".join(clauses) or None}
        if deal.get("lam_dealstatus") == DEAL["Approved"]:
            dpatch["lam_dealstatus"] = DEAL["Reopened"]
            state = f" Deal {deal['lam_oppid']} reopened."
        dv("PATCH", f"opportunities({deal['opportunityid']})", dpatch)
    new_log("Icertis", "TermsCheck", {"lam_quote": ("quotes", qid)},
            state=f"Checking {terms} and {len(clauses)} non-standard clause(s) against the standard services template.")
    flag = " BELOW 35% FLOOR" if margin < MARGIN_FLOOR else ""
    _done(log_id, f"Configured {len(tools)} tools ({total_pm} PMs) co-termed to {end}: net {tot['net']:,.0f}, margin {margin:.1f}%{flag}."
          + state + " Icertis terms check requested.", result)


# ------------------------------------------------------------------ Act III 3.2: results-based contract (feature cost model + sensitivity)
RESULTS_FEATURES = {"SVC-COC-OPT": (["SVC-F-PMCONS", "SVC-F-PM", "SVC-F-COBOT"], ["SVC-F-CM", "SVC-F-NCP"])}
PMS_PER_TOOL_BASIS = 8  # feature quantities on the product are per 8-PM tool per year


def _deal_rollup(deal_id, override=None):
    """Deal value / cost across its CIDs; a CID's cost comes from its margin, or its service product's list margin."""
    value = cost = 0.0
    for c in _q(f"opportunities?$select=opportunityid,estimatedvalue,lam_margin,_lam_serviceproduct_value&$filter=_lam_deal_value eq {deal_id}"):
        v, m = (override or {}).get(c["opportunityid"], (c.get("estimatedvalue") or 0, c.get("lam_margin")))
        if m is None and c.get("_lam_serviceproduct_value"):
            p = dv("GET", f"products({c['_lam_serviceproduct_value']})?$select=price,lam_unitcost")
            m = (p["price"] - p["lam_unitcost"]) / p["price"] * 100 if p.get("price") and p.get("lam_unitcost") else None
        value += v
        cost += v * (1 - (m if m is not None else 0) / 100)
    return round(value, 2), round(cost, 2)


def services_costmodel(log_id, log):
    qid = log["_lam_quote_value"]
    rq = json.loads(log.get("lam_request") or "{}")
    q, cid, deal = _quote_ctx(qid)
    if q.get("statecode") != 0:
        _done(log_id, f"{q['lam_quoteversionid']} is not a draft; create a new version to change the model.", failed=True)
        return
    sp = dv("GET", f"products({cid['_lam_serviceproduct_value']})?$select=productid,productnumber,name,price,lam_standardfeatures,"
                   "lam_servicelevel,_defaultuomid_value") if cid.get("_lam_serviceproduct_value") else {}
    if sp.get("productnumber") not in RESULTS_FEATURES:
        _done(log_id, f"{cid.get('lam_oppid')} is not a results-based service ({sp.get('name') or 'no service product'}).", failed=True)
        return
    std, optional = RESULTS_FEATURES[sp["productnumber"]]
    chosen = [o for o in (rq["options"] if "options" in rq else optional) if o in optional]
    volume = float(rq.get("volume") or 1000000)
    rate = float(rq.get("rate") or sp.get("price") or 0.25)
    lo_v, hi_v = float(rq.get("lowVolumePct") or 90), float(rq.get("highVolumePct") or 110)
    eqs = " ".join(l.get("lam_equipmentids") or "" for l in _q(f"opportunityproducts?$select=lam_equipmentids&$filter=_opportunityid_value eq {cid['opportunityid']}")).split()
    assets = [a for eq in eqs for a in _q(f"msdyn_customerassets?$select={ASSET_COLS}&$expand=msdyn_product($select=name)"
                                          f"&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")]
    total_pm = sum(_pms(a) for a in assets) or PMS_PER_TOOL_BASIS
    feats = []
    for sku in std + chosen:
        p = _q(f"products?$select=productnumber,name,price,lam_unitcost,lam_unitcostlow,lam_unitcosthigh,lam_qtyperyear,lam_valuemodel,description"
               f"&$filter=productnumber eq '{sku}'&$top=1")[0]
        qty = round((p.get("lam_qtyperyear") or 0) * total_pm / PMS_PER_TOOL_BASIS)
        c, lo, hi = p.get("lam_unitcost") or 0, p.get("lam_unitcostlow") or p.get("lam_unitcost") or 0, p.get("lam_unitcosthigh") or p.get("lam_unitcost") or 0
        rev = (p.get("price") or 0) * qty
        feats.append({"sku": sku, "name": p["name"], "kind": "Standard" if sku in std else "Optional", "qty": qty, "price": p.get("price") or 0,
                      "unitCost": c, "costLow": lo, "costHigh": hi, "revenue": rev, "cost": c * qty,
                      "margin": round((rev - c * qty) / rev * 100, 1) if rev else 0,
                      "costModel": p.get("description") or "", "valueModel": p.get("lam_valuemodel") or ""})

    def scen(name, vol_pct, cost_key):
        rev = round(volume * vol_pct / 100 * rate, 2)
        cost = round(sum(f[cost_key] * f["qty"] for f in feats), 2)
        return {"name": name, "volumePct": vol_pct, "volume": round(volume * vol_pct / 100), "revenue": rev, "cost": cost,
                "margin": round((rev - cost) / rev * 100, 1) if rev else 0}
    scenarios = [scen("Low", lo_v, "costHigh"), scen("Most likely", 100, "unitCost"), scen("High", hi_v, "costLow")]
    low, likely, high = scenarios
    model = {"kind": "results", "unit": "RF-minute", "volume": volume, "rate": rate, "tools": eqs, "pms": total_pm,
             "features": feats, "scenarios": scenarios, "floor": MARGIN_FLOOR}
    lines = _q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid} and _productid_value eq {sp['productid']}")
    line = {"quantity": volume, "ispriceoverridden": True, "priceperunit": rate, "lam_listprice": sp.get("price") or rate,
            "lam_finalprice": rate, "lam_linecost": likely["cost"], "lam_waterfall": json.dumps(model, default=str),
            "lam_equipmentids": " ".join(eqs), "lam_standardfeatures": sp.get("lam_standardfeatures"),
            "lam_optionalfeatures": ", ".join(f["name"] for f in feats if f["kind"] == "Optional") or "None",
            "description": f"{volume:,.0f} RF-min/yr x ${rate:g}; margin low {low['margin']:.1f}% / likely {likely['margin']:.1f}% / high {high['margin']:.1f}%"}
    if lines:
        dv("PATCH", f"quotedetails({lines[0]['quotedetailid']})", line)
    else:
        dv("POST", "quotedetails", {**line, "lineitemnumber": 1, "quoteid@odata.bind": f"/quotes({qid})",
                                    "productid@odata.bind": f"/products({sp['productid']})", "uomid@odata.bind": f"/uoms({sp['_defaultuomid_value']})"})
    terms = rq.get("paymentTerms") or "Net 30"
    result = {**model, "tools": [{"eq": e, "startReason": "results-based"} for e in eqs], "end": q.get("effectiveto"),
              "totals": {"net": likely["revenue"], "cost": likely["cost"], "margin": likely["margin"], "discount": 0}}
    dv("PATCH", f"quotes({qid})", {
        "lam_serviceconfig": json.dumps({"input": {**rq, "paymentTerms": terms, "options": chosen}, "result": result}, indent=1, default=str),
        "lam_configuration": f"{sp['name']} ({', '.join(f['name'] for f in feats)}); {len(eqs)} tools / {total_pm} PMs; "
                             f"{volume:,.0f} RF-min x ${rate:g}"[:400],
        "lam_icertisresult": None})
    dv("PATCH", f"opportunities({cid['opportunityid']})", {"estimatedvalue": likely["revenue"], "lam_margin": likely["margin"],
                                                          "lam_marginlow": low["margin"], "lam_marginhigh": high["margin"]})
    state = ""
    if deal:
        value, cost = _deal_rollup(deal["opportunityid"], {cid["opportunityid"]: (likely["revenue"], likely["margin"])})
        dpatch = {"estimatedvalue": value, "lam_costsnapshot": cost, "lam_margin": round((value - cost) / value * 100, 2) if value else None,
                  "lam_marginlow": low["margin"], "lam_marginhigh": high["margin"], "lam_paymentterms": terms}
        if deal.get("lam_dealstatus") in (DEAL["Approved"], DEAL["In Approval"]):
            dpatch["lam_dealstatus"] = DEAL["Reopened"] if deal["lam_dealstatus"] == DEAL["Approved"] else DEAL["Draft"]
            state = f" Deal {deal['lam_oppid']} {'reopened' if deal['lam_dealstatus'] == DEAL['Approved'] else 'back to Draft'}."
        dv("PATCH", f"opportunities({deal['opportunityid']})", dpatch)
    new_log("Icertis", "TermsCheck", {"lam_quote": ("quotes", qid)},
            state="Checking the results-based terms against the standard services template.")
    _done(log_id, f"Results-based model: {volume:,.0f} RF-min x ${rate:g} = {likely['revenue']:,.0f}/yr; cost {likely['cost']:,.0f}; "
                  f"margin low {low['margin']:.1f}% / likely {likely['margin']:.1f}% / high {high['margin']:.1f}%." + state, result)


# ------------------------------------------------------------------ Act III 3.4: renewal generation (tool health + customer price list -> renewal quote + band)
FROM_RENEWAL, RENEWAL = "Created from renewal", 520000001
CONTRACT_OPP = {"Service": 520000000, "Results-Based": 520000001}
# Fixtures standing in for the tool-health / usage feed (SAP Service Mgmt + tool telemetry) and the customer price list.
RENEWAL_FIXTURES = {
    "345345": {"product": "SVC-COC-OPT", "priorRate": 0.25, "escalatorPct": 3.0, "bandPct": (-6.8, 8.7), "unit": "RF-minute",
               "tools": {"45643": {"volume": 560000, "uptime": 97.1, "pms": 8, "note": "Healthy; chamber kits on plan"},
                         "88743": {"volume": 520000, "uptime": 95.4, "pms": 8,
                                   "note": "ESC wear trending high; ESC refresh in the next contract year"}},
               "priorVolume": 1000000},
}


def services_generaterenewal(log_id, log):
    gid = log["_lam_agreement_value"]
    g = dv("GET", f"msdyn_agreements({gid})?$select=msdyn_name,lam_contractnumber,lam_contracttype,msdyn_systemstatus,msdyn_startdate,"
                  "msdyn_enddate,lam_coveredtools,lam_renewalwindowstart,_msdyn_serviceaccount_value")
    no, today = g.get("lam_contractnumber") or g["msdyn_name"], dt.date.today()
    end, window = _d(g.get("msdyn_enddate")), _d(g.get("lam_renewalwindowstart"))
    if g.get("msdyn_systemstatus") != AGR_STATUS["Active"]:
        _done(log_id, f"Contract {no} is not Active; only active contracts are renewed.", failed=True)
        return
    if window and today < window:
        _done(log_id, f"Contract {no}: renewal window opens {window}; nothing generated yet.", failed=True)
        return
    dup = _q(f"opportunities?$select=lam_oppid&$filter=_lam_existingagreement_value eq {gid} and startswith(description,'{FROM_RENEWAL}')")
    if dup:
        _done(log_id, f"Contract {no} already has a generated renewal (CID {dup[0]['lam_oppid']}).", failed=True)
        return
    fx = RENEWAL_FIXTURES.get(str(no))
    if not fx:
        _done(log_id, f"Contract {no}: no tool-health / usage history available to size a renewal.", failed=True)
        return
    aid = g["_msdyn_serviceaccount_value"]
    acct = dv("GET", f"accounts({aid})?$select=name")
    eqs = re.findall(r"\d{4,}", g.get("lam_coveredtools") or "") or list(fx["tools"])
    assets = [a for e in eqs for a in _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=lam_equipmentid eq '{e}'&$top=1")]
    health = [{"equipmentId": e, **fx["tools"].get(e, {"volume": 0, "uptime": None, "note": "no telemetry"})} for e in eqs]
    volume = sum(h["volume"] for h in health)
    rate = round(fx["priorRate"] * (1 + fx["escalatorPct"] / 100), 4)
    lo, hi = round(rate * (1 + fx["bandPct"][0] / 100), 4), round(rate * (1 + fx["bandPct"][1] / 100), 4)
    sp = _q(f"products?$select=productid,name&$filter=productnumber eq '{fx['product']}'&$top=1")[0]
    pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")
    start = end + dt.timedelta(days=1) if end else today
    stop = _add_months(start, 12) - dt.timedelta(days=1)
    ctype = CONTRACT_OPP["Results-Based" if g.get("lam_contracttype") == AGR_TYPE["Results-Based"] else "Service"]
    deal_no = _next_free("opportunities", "lam_oppid", 70003)
    cid_no = _next_free("opportunities", "lam_oppid", 12350)
    q_no = _next_free("quotes", "lam_quoteversionid", 400131, "{}_", contains=True)
    desc = (f"{FROM_RENEWAL} of contract {no}: {volume:,.0f} {fx['unit']}s at ${rate:g} "
            f"(price list ${fx['priorRate']:g} + {fx['escalatorPct']:g}% escalator), band ${lo:g}-${hi:g} ({today}).")
    common = {"customerid_account@odata.bind": f"/accounts({aid})", "parentaccountid@odata.bind": f"/accounts({aid})"}
    if pl:
        common["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    deal = dv("POST", "opportunities?$select=opportunityid", {
        **common, "name": f"Deal {deal_no} - {acct['name']} renewal of {no}", "lam_oppid": str(deal_no), "lam_opptype": OPPTYPE["Deal"],
        "lam_dealtype": DEALTYPE_SERVICES, "lam_dealstatus": DEAL["Draft"], "lam_contracttype": ctype,
        "lam_paymentterms": "Net 30", "description": desc})["opportunityid"]
    cid = dv("POST", "opportunities?$select=opportunityid", {
        **common, "name": f"CID {cid_no} - Renewal {no} - {sp['name']}", "lam_oppid": str(cid_no), "lam_opptype": OPPTYPE["Transaction"],
        "lam_transactiontype": TXN_SERVICES, "lam_opportunitytype": OPPKIND_SERVICES, "lam_newrenewal": RENEWAL,
        "lam_contracttype": ctype, "lam_margintarget": MARGIN_FLOOR, "lam_includesservices": True, "description": desc,
        "lam_renewaluplift": fx["escalatorPct"], "lam_pricemin": lo, "lam_pricemax": hi,
        "lam_contractstart": start.isoformat(), "lam_contractmonths": 12,
        "lam_deal@odata.bind": f"/opportunities({deal})", "lam_serviceproduct@odata.bind": f"/products({sp['productid']})",
        "lam_existingagreement@odata.bind": f"/msdyn_agreements({gid})"})["opportunityid"]
    groups = {}
    for a in assets:
        groups.setdefault(a["_msdyn_product_value"], []).append(a)
    for i, (pid, grp) in enumerate(groups.items(), 1):
        uom = (_q(f"products?$select=_defaultuomid_value&$filter=productid eq {pid}") or [{}])[0].get("_defaultuomid_value")
        dv("POST", "opportunityproducts", {
            "quantity": float(len(grp)), "ispriceoverridden": True, "priceperunit": 0, "lam_toolset": i,
            "lam_equipmentids": " ".join(a["lam_equipmentid"] for a in grp),
            "lam_toolconfiguration": "; ".join(sorted({a.get("lam_configasmaintained") or a.get("lam_configasshipped") or "N/A" for a in grp})),
            "opportunityid@odata.bind": f"/opportunities({cid})", "productid@odata.bind": f"/products({pid})", "uomid@odata.bind": f"/uoms({uom})"})
    qbody = {"name": f"Quote {q_no}_v1", "lam_quoteversionid": f"{q_no}_v1", "quotenumber": str(q_no),
             "lam_versiontype": VERSION["Configured"], "lam_isprimary": True, "description": desc,
             "effectivefrom": start.isoformat(), "effectiveto": stop.isoformat(),
             "customerid_account@odata.bind": f"/accounts({aid})", "opportunityid@odata.bind": f"/opportunities({cid})"}
    if pl:
        qbody["pricelevelid@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    qid = dv("POST", "quotes?$select=quoteid", qbody)["quoteid"]
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_opportunity@odata.bind": f"/opportunities({cid})", "lam_quote@odata.bind": f"/quotes({qid})"})
    # price the renewal with the 3.2 feature cost model (request preset, so the engine runs it directly)
    new_log("Service Contract Engine", "CostModel", {"lam_quote": ("quotes", qid)},
            request={"volume": volume, "rate": rate, "paymentTerms": "Net 30", "source": f"renewal of {no}"},
            state=f"Pricing renewal {q_no}_v1: {volume:,.0f} {fx['unit']}s x ${rate:g} through the results-based cost model.")
    growth = (volume / fx["priorVolume"] - 1) * 100 if fx.get("priorVolume") else 0
    _done(log_id, f"Renewal of {no} generated: Deal {deal_no}, CID {cid_no}, quote {q_no}_v1 for {start}..{stop}. "
                  f"Tool health sizes {volume:,.0f} {fx['unit']}s ({growth:+.0f}% vs current); rate ${rate:g} "
                  f"(${fx['priorRate']:g} + {fx['escalatorPct']:g}%); approval band ${lo:g}-${hi:g}.",
          {"contract": no, "deal": {"id": deal, "oppid": str(deal_no)}, "cid": {"id": cid, "oppid": str(cid_no)},
           "quote": {"id": qid, "version": f"{q_no}_v1"}, "toolHealth": health, "volume": volume, "rate": rate,
           "band": {"min": lo, "max": hi}, "term": {"start": start, "end": stop}})


# ------------------------------------------------------------------ Act III 3.3: spares forecast contract (consumption history -> forecast -> contract price)
SPARES_PRODUCT = "SVC-SPARES-FCST"
# synthetic SAP goods issues per part and tool over the last 12 months (scaled for other windows)
SPARES_HISTORY = {
    "716-23455-021": {"21345": 260, "23435": 170, "64567": 160, "567658": 110, "12545": 93},
    "716-23455-020": {"21345": 40},  # superseded edge ring: rolls into 716-23455-021 (833 / year in total)
    "831-87374-086": {"21345": 3, "23435": 2, "64567": 2, "567658": 1},
    "716-23460-001": {"23435": 12},  # no customer price yet -> left out, pricing workflow
    "853-40010-001": {"64567": 1},  # not sold as a spare -> FRU suggested
}
SPARES_CUSTOMER_PRICE = {"716-23455-021": 2105, "831-87374-086": 101053}  # SAP customer condition records (else list price)


def mock_sap_consumptionhistory(req, fx):
    k = (req.get("months") or 12) / 12
    parts = []
    for pn, by_tool in SPARES_HISTORY.items():
        use = {eq: round(q * k) for eq, q in by_tool.items() if eq in req.get("equipment", [])}
        if any(use.values()):
            parts.append({"material": pn, "consumption": use, "customerPrice": SPARES_CUSTOMER_PRICE.get(pn)})
    return 200, {"soldTo": req.get("soldTo"), "periodFrom": req.get("from"), "periodTo": req.get("to"), "plant": fx.get("plant", "4100"),
                 "source": "Goods issues (movement types 261/601) for the customer's equipment", "parts": parts}


def services_sparesforecast(log_id, log):
    qid = log["_lam_quote_value"]
    rq = json.loads(log.get("lam_request") or "{}")
    q, cid, deal = _quote_ctx(qid)
    if q.get("statecode") != 0 or q.get("lam_versiontype") == VERSION["Accepted"]:
        _done(log_id, f"{q['lam_quoteversionid']} is accepted or not a draft; build the forecast on a working version.", failed=True)
        return
    eqs = " ".join(l.get("lam_equipmentids") or "" for l in _q(f"opportunityproducts?$select=lam_equipmentids&$filter=_opportunityid_value eq {cid['opportunityid']}")).split()
    acct = dv("GET", f"accounts({q['_customerid_value']})?$select=lam_sapsoldto,lam_mdmid")
    months = int(rq.get("historyMonths") or 12)
    today = dt.date.today()
    dv("PATCH", f"quotes({qid})", {"lam_serviceconfig": json.dumps({"input": rq, "result": None}, indent=1)})
    new_log("SAP S/4HANA", "ConsumptionHistory", {"lam_quote": ("quotes", qid), "lam_opportunity": ("opportunities", cid["opportunityid"])},
            request={"soldTo": acct.get("lam_sapsoldto") or acct.get("lam_mdmid"), "equipment": eqs, "months": months,
                     "from": _add_months(today, -months).isoformat(), "to": today.isoformat()},
            state=f"Pulling {months} months of parts consumption for {len(eqs)} tools from SAP.")
    _done(log_id, f"Consumption history requested from SAP for tools {' '.join(eqs)} ({months} months).")


def build_sap_consumptionhistory(log):
    raise ValueError("ConsumptionHistory is raised by the Service Contract Engine with its request")


def apply_sap_consumptionhistory(log, req, res):
    qid = log["_lam_quote_value"]
    q, cid, _ = _quote_ctx(qid)
    cfg = json.loads(q.get("lam_serviceconfig") or "{}")
    rq = cfg.get("input") or {}
    k = 12 / (req.get("months") or 12)
    uplift, disc = float(rq.get("upliftPct", 20)), float(rq.get("contractDiscountPct", 5))
    consign_min = int(rq.get("consignmentMinQty") or 100)
    cols = "productid,productnumber,name,price,lam_unitcost,lam_spareeligible,_lam_supersededby_value,_lam_fru_value"
    merged, notes = {}, []
    for p in res["parts"]:
        prod = _q(f"products?$select={cols}&$filter=productnumber eq '{_s(p['material'])}'&$top=1")
        if not prod:
            notes.append(f"{p['material']}: not in the product catalog")
            continue
        prod = prod[0]
        if prod.get("_lam_supersededby_value"):
            succ = dv("GET", f"products({prod['_lam_supersededby_value']})?$select={cols}")
            notes.append(f"{prod['productnumber']} superseded: {sum(p['consumption'].values())} rolled into {succ['productnumber']}")
            prod = succ
        if prod.get("lam_spareeligible") is False:
            fru = dv("GET", f"products({prod['_lam_fru_value']})?$select=productnumber").get("productnumber") if prod.get("_lam_fru_value") else None
            notes.append(f"{prod['productnumber']}: not sold as a spare" + (f"; FRU {fru} can be quoted instead" if fru else "") + " (left out)")
            continue
        e = merged.setdefault(prod["productnumber"], {"prod": prod, "use": {}, "customerPrice": None})
        for eq, n in p["consumption"].items():
            e["use"][eq] = e["use"].get(eq, 0) + n
        if prod["productnumber"] == p["material"] and p.get("customerPrice"):
            e["customerPrice"] = p["customerPrice"]
    lines = []
    for pn, e in merged.items():
        prod = e["prod"]
        current = e["customerPrice"] or prod.get("price")
        if not current:
            notes.append(f"{pn}: no customer or list price in SAP; sent to the pricing workflow (left out)")
            continue
        hist = round(sum(e["use"].values()) * k)
        fc = math.ceil(hist * (1 + uplift / 100) - 1e-9)
        cp = round(current * (1 - disc / 100))
        cost = prod.get("lam_unitcost") or 0
        top = max(e["use"], key=e["use"].get)
        lines.append({"part": pn, "name": prod["name"], "productid": prod["productid"], "history": hist, "forecast": fc,
                      "currentPrice": current, "contractPrice": cp, "unitCost": cost, "consignment": fc >= consign_min,
                      "byTool": e["use"], "topTool": top, "value": fc * cp, "cost": fc * cost,
                      "margin": round((cp - cost) / cp * 100, 1) if cp else 0, "saving": fc * (current - cp)})
    lines.sort(key=lambda x: -x["value"])
    for old in _q(f"lam_sparesforecastlines?$select=lam_sparesforecastlineid&$filter=_lam_quote_value eq {qid}"):
        dv("DELETE", f"lam_sparesforecastlines({old['lam_sparesforecastlineid']})")
    fab = _q(f"msdyn_functionallocations?$select=msdyn_functionallocationid&$filter=lam_partnerid eq '300145'&$top=1")
    for ln in lines:
        body = {"lam_name": f"{q['lam_quoteversionid']} {ln['part']}", "lam_historyqty": ln["history"], "lam_forecastqty": ln["forecast"],
                "lam_currentprice": ln["currentPrice"], "lam_contractprice": ln["contractPrice"], "lam_unitcost": ln["unitCost"],
                "lam_onsiteconsignment": ln["consignment"], "lam_quote@odata.bind": f"/quotes({qid})",
                "lam_product@odata.bind": f"/products({ln['productid']})"}
        a = _q(f"msdyn_customerassets?$select=msdyn_customerassetid&$filter=lam_equipmentid eq '{_s(ln['topTool'])}'&$top=1")
        if a:
            body["lam_asset@odata.bind"] = f"/msdyn_customerassets({a[0]['msdyn_customerassetid']})"
        if fab:
            body["lam_shipto@odata.bind"] = f"/msdyn_functionallocations({fab[0]['msdyn_functionallocationid']})"
        dv("POST", "lam_sparesforecastlines", body)
    value, cost = sum(l["value"] for l in lines), sum(l["cost"] for l in lines)
    margin = round((value - cost) / value * 100, 1) if value else 0
    saving = sum(l["saving"] for l in lines)
    eqs = sorted({eq for l in lines for eq in l["byTool"]})
    sp = _q(f"products?$select=productid,price&$filter=productnumber eq '{SPARES_PRODUCT}'&$top=1")[0]
    start = _d(q.get("effectivefrom") or dt.date(today_year() + 1, 1, 1).isoformat())
    end = _d(q.get("effectiveto") or _add_months(start, 12).isoformat())
    model = {"kind": "spares", "months": req.get("months"), "upliftPct": uplift, "contractDiscountPct": disc, "consignmentMinQty": consign_min,
             "lines": [{k2: v for k2, v in l.items() if k2 != "productid"} for l in lines], "notes": notes, "floor": MARGIN_FLOOR,
             "totals": {"value": value, "cost": cost, "margin": margin, "saving": saving}}
    text = " | ".join(f"PN {l['part']}; price ${l['contractPrice']:,.0f}; Qty/yr {l['forecast']}; On-site Consignment: {'Yes' if l['consignment'] else 'No'}"
                      for l in lines)
    ql = _q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {qid} and _productid_value eq {sp['productid']}")
    line = {"quantity": 1, "ispriceoverridden": True, "priceperunit": value, "lam_listprice": value, "lam_finalprice": value,
            "lam_linecost": cost, "lam_waterfall": json.dumps(model, default=str), "lam_contractpriceterms": text[:2000],
            "lam_equipmentids": " ".join(eqs),
            "description": f"Spares forecast: {len(lines)} parts, {value:,.0f}/yr at contract prices ({disc:g}% below current), margin {margin:.1f}%"}
    if ql:
        dv("PATCH", f"quotedetails({ql[0]['quotedetailid']})", line)
    result = {**model, "tools": [{"eq": eq, "start": start.isoformat(), "startReason": "spares forecast"} for eq in eqs], "end": end.isoformat(),
              "totals": {"net": value, "cost": cost, "margin": margin, "discount": disc, "saving": saving}}
    dv("PATCH", f"quotes({qid})", {
        "lam_serviceconfig": json.dumps({"input": rq, "result": result}, indent=1, default=str),
        "lam_configuration": f"Spares forecast: {len(lines)} parts from {req.get('months')} months of consumption on {len(eqs)} tools; "
                             f"forecast +{uplift:g}%, contract price -{disc:g}%"[:400]})
    return (f"{len(lines)} parts forecast from SAP history: " + "; ".join(f"{l['part']} {l['history']}->{l['forecast']} at ${l['contractPrice']:,.0f}"
            for l in lines) + f". Value {value:,.0f}/yr, margin {margin:.1f}%, customer saves {saving:,.0f}." +
            (f" Flags: {'; '.join(notes)}." if notes else ""))[:400]


def today_year():
    return dt.date.today().year


def build_icertis_termscheck(log):
    q, cid, deal = _quote_ctx(log["_lam_quote_value"])
    cfg = json.loads(q.get("lam_serviceconfig") or "{}")
    inp = cfg.get("input") or {}
    res = cfg.get("result") or {}
    return {"quote": q["lam_quoteversionid"], "contractType": "Results-Based (Variable Pricing)" if res.get("kind") == "results" else "Service (Fixed Price)",
            "paymentTerms": inp.get("paymentTerms") or "Net 30",
            "clauses": inp.get("clauses") or [], "value": res.get("totals", {}).get("net"),
            "tools": [t["eq"] for t in res.get("tools", [])]}


def mock_icertis_termscheck(req, fx):
    devs = []
    days = PAYTERMS.get(req.get("paymentTerms"), (0, 30))[1]
    if days > fx.get("standardPaymentDays", 60):
        devs.append({"clause": f"Payment terms {req['paymentTerms']}", "category": "Payment terms", "risk": "High", "route": "Treasury",
                     "standard": f"Net {fx.get('standardPaymentDays', 60)} maximum"})
    for c in req.get("clauses") or []:
        rule = next((r for r in fx["clauseRules"] if any(m in c.lower() for m in r["match"])), fx["defaultClause"])
        devs.append({"clause": c, "category": rule["category"], "risk": rule["risk"], "route": rule["route"], "standard": "Template clause"})
    return 200, {"template": fx["template"], "standard": not devs, "deviations": devs,
                 "checkId": f"ICM-CHK-{stable_num(req['quote'], json.dumps(req.get('clauses')), req.get('paymentTerms'), digits=5):05d}"}


def apply_icertis_termscheck(log, req, res):
    qid = log["_lam_quote_value"]
    lines = [f"{res['checkId']} against {res['template']}:"]
    lines += [f"- [{d['risk']}] {d['category']}: {d['clause']} -> {d['route']}" for d in res["deviations"]] or ["- Standard terms; no deviations."]
    dv("PATCH", f"quotes({qid})", {"lam_icertisresult": "\n".join(lines)})
    _, cid, deal = _quote_ctx(qid)
    if deal:
        new_log("Deal Desk Agent", "Summarize", {"lam_quote": ("quotes", qid), "lam_opportunity": ("opportunities", deal["opportunityid"])},
                request={"termsCheck": res}, state="Deal desk agent summarising margin, risk and the approval path.")
    return ("Icertis: standard template, no deviations." if res["standard"] else
            f"Icertis: {len(res['deviations'])} deviation(s): " + "; ".join(f"{d['category']} ({d['risk']}) -> {d['route']}" for d in res["deviations"]))[:400]


def dealdesk_summarize(log_id, log):
    qid = log["_lam_quote_value"]
    q, cid, _ = _quote_ctx(qid)
    o = dv("GET", f"opportunities({log['_lam_opportunity_value']})?$select={DEAL_COLS}")
    cfg = json.loads(q.get("lam_serviceconfig") or "{}").get("result") or {}
    tc = (json.loads(log.get("lam_request") or "{}").get("termsCheck")) or {}
    tot = cfg.get("totals") or {}
    inputs = deal_inputs(o)
    auto = {}
    req = required_roles(o, inputs, auto)
    snap = load_snapshot(o)
    path = []
    for r in req:
        prev = snap["roles"].get(r["role"])
        worse = worse_inputs(prev["inputs"], r["inputs"]) if prev else None
        path.append(f"{r['role']} ({'; '.join(r['rules'])})" + ("" if prev is None else
                    f" - re-approve: {', '.join(worse)} changed" if worse else " - keeps earlier approval"))
    m = tot.get("margin") or 0
    risks = []
    if m < MARGIN_FLOOR:
        risks.append(f"Margin {m:.1f}% is below the {MARGIN_FLOOR:g}% floor")
    risks += [f"{d['category']} ({d['risk']}): {d['clause']}" for d in tc.get("deviations", [])]
    overlaps = [f"{t['eq']} starts {t['start']} ({t['startReason']})" for t in cfg.get("tools", []) if "no double coverage" in t["startReason"]]
    warr = [f"{t['eq']} starts {t['start']} ({t['startReason']})" for t in cfg.get("tools", []) if "warranty" in t["startReason"]]
    rb = cfg.get("kind") == "results"
    sc = {s["name"]: s for s in cfg.get("scenarios", [])}
    rb_lines = [
        f"Results-based: {cfg.get('volume', 0):,.0f} RF-min/yr x ${cfg.get('rate', 0):g} on tools {' '.join(t['eq'] for t in cfg.get('tools', []))} "
        f"({cfg.get('pms')} PMs); features: " + ", ".join(f"{f['name']} {f['qty']}x" for f in cfg.get("features", [])),
        "Sensitivity: " + " | ".join(f"{n} {s['margin']:.1f}% (volume {s['volumePct']:g}%, revenue {s['revenue']:,.0f}, cost {s['cost']:,.0f})"
                                     for n, s in sc.items()),
        (f"Lam rule '{auto['rule']}': low-case margin {auto['low']:.1f}% >= {auto['threshold']:g}% -> auto-approve" if auto else
         "Lam rule 'Results-based contract': routed (always-route mode, or low-case margin below the auto-approve threshold)")] if rb else []
    if rb and sc.get("Low", {}).get("margin", 100) < 0:
        risks.append(f"Low case loses money ({sc['Low']['margin']:.1f}%)")
    text = "\n".join(filter(None, [
        f"Deal desk summary {dt.date.today()} for {o['name']} / {q['lam_quoteversionid']}",
        f"Value {tot.get('net', 0):,.0f} | cost {tot.get('cost', 0):,.0f} | margin {m:.1f}% (floor {MARGIN_FLOOR:g}%) "
        f"{'BELOW FLOOR' if m < MARGIN_FLOOR else 'OK'} | discount vs list {tot.get('discount', 0):.1f}% (incl. {cfg.get('volumeDiscount', 0):g}% volume)",
        *rb_lines,
        None if rb else f"Coverage: {len(cfg.get('tools', []))} tools co-terminus to {cfg.get('end')}",
        ("Overlap avoided: " + "; ".join(overlaps)) if overlaps else None,
        ("Warranty hand-off: " + "; ".join(warr)) if warr else None,
        f"Payment terms {o.get('lam_paymentterms') or 'Net 30'}; Icertis: " + ("standard terms" if tc.get("standard", True) else
                                                                               f"{len(tc.get('deviations', []))} deviation(s)"),
        ("Risks: " + "; ".join(risks)) if risks else "Risks: none flagged",
        "Proposed approval path: " + (" -> ".join(path) or ("auto-approve (Lam results-based rule)" if auto else "no approval rules fire")),
        "Next: " + ("Submit the deal for approval." if o.get("lam_dealstatus") in (DEAL["Draft"], DEAL["Reopened"], DEAL["Rejected"])
                    else "Deal is " + (fv(o, "lam_dealstatus") or "in progress") + ".")]))
    dv("PATCH", f"opportunities({o['opportunityid']})", {"lam_dealdesksummary": text})
    dv("POST", "lam_agentactions", {
        "lam_name": f"Deal Desk: {o.get('lam_oppid')} / {q['lam_quoteversionid']}"[:200], "lam_agent": AGENT_DEAL_DESK,
        "lam_input": json.dumps({"quote": q["lam_quoteversionid"], "inputs": inputs, "termsCheck": tc}, indent=1, default=str),
        "lam_output": text, "lam_confidence": 0.9, "lam_regardingref": f"Deal {o.get('lam_oppid')} / {q['lam_quoteversionid']}"})
    _done(log_id, f"Deal desk: margin {m:.1f}%, {len(risks)} risk(s); path " + (" -> ".join(r["role"] for r in req) or "none") + ".",
          {"summary": text, "requiredRoles": req})


# ---------------------------------------------------------------- A03 Deal Desk proposal (narrative by the model, numbers by code)
PROPOSAL = {"Draft": 520000000, "Released": 520000001}
PROP_LINE_COLS = ("lineitemnumber,extendedamount,lam_equipmentids,lam_coveredtool,lam_servicestart,lam_serviceend,lam_servicelevel,"
                  "lam_standardfeatures,lam_optionalfeatures,lam_toolconfiguration")


def _prop_lines(qid):
    return _q(f"quotedetails?$select={PROP_LINE_COLS}&$expand=productid($select=name)&$filter=_quoteid_value eq {qid}&$orderby=lineitemnumber asc")


def _prop_snapshot(q, lines):
    """The priced table exactly as the proposal shows it: read from the quote, never from the model."""
    return {"quote": q["lam_quoteversionid"], "total": q.get("totalamount"), "terms": fv(q, "paymenttermscode") or "Net 30",
            "lines": [{"line": l.get("lineitemnumber"), "eq": l.get("lam_equipmentids"), "tool": l.get("lam_coveredtool"),
                       "product": (l.get("productid") or {}).get("name"), "start": (l.get("lam_servicestart") or "")[:10],
                       "end": (l.get("lam_serviceend") or "")[:10], "price": l.get("extendedamount")} for l in lines]}


def _prop_match(snap, live):
    """Field-by-field comparison of the proposal snapshot with the quote now -> (matched, total, mismatches)."""
    pairs = [("total", snap.get("total"), live.get("total")), ("payment terms", snap.get("terms"), live.get("terms")),
             ("line count", len(snap.get("lines", [])), len(live.get("lines", [])))]
    for a, b in zip(snap.get("lines", []), live.get("lines", [])):
        pairs += [(f"line {a['line']} {k}", a.get(k), b.get(k)) for k in ("eq", "product", "start", "end", "price")]
    bad = [n for n, a, b in pairs if (round(a, 2) if isinstance(a, float) else a) != (round(b, 2) if isinstance(b, float) else b)]
    return len(pairs) - len(bad), len(pairs), bad


def _a03_sources(q, cid, deal, lines):
    cfg = json.loads(q.get("lam_serviceconfig") or "{}")
    res, inp = cfg.get("result") or {}, cfg.get("input") or {}
    acct = dv("GET", f"accounts({q['_customerid_value']})?$select=name")
    first = lines[0] if lines else {}
    unlist = lambda s: re.sub(r"(^|\s)\d\)\s*", lambda m: ", " if m.start() else "", s or "").strip(", ") or None  # noqa: E731
    first = {**first, **{k: unlist(first.get(k)) for k in ("lam_servicelevel", "lam_standardfeatures", "lam_optionalfeatures")}}
    prod = (first.get("productid") or {}).get("name") or "Lam service contract"
    tools = [f"{l.get('lam_equipmentids')} ({l.get('lam_coveredtool') or 'tool'})" for l in lines]
    src = [{"id": "DEAL", "title": "Customer and deal",
            "text": f"Customer: {acct.get('name')}. Deal {(deal or cid).get('lam_oppid')} ({(deal or cid).get('name')}). Quote {q['lam_quoteversionid']}."},
           {"id": "SCOPE", "title": "Service configuration",
            "text": f"Service product: {prod}. Service level: {first.get('lam_servicelevel') or 'standard'}. "
                    f"Standard features: {first.get('lam_standardfeatures') or 'as per product'}. Optional features: {first.get('lam_optionalfeatures') or 'None'}. "
                    f"Covered tools: {'; '.join(tools)}."}]
    cov = []
    for t in res.get("tools", []):
        r = t.get("startReason") or ""
        cov.append(f"Tool {t['eq']}: coverage starts the day after its factory warranty ends, with no gap." if "warranty" in r else
                   f"Tool {t['eq']}: coverage starts the day after its current Lam service contract ends, so it is never covered twice." if "double" in r else
                   f"Tool {t['eq']}: coverage starts on the agreed start date.")
    cov.append("All tools end together, co-terminus with the customer's existing Lam service contracts." if res.get("coterminus") else
               "All tools on this contract end on the same date.")
    src.append({"id": "COVERAGE", "title": "Coverage dates (rendered as a table by code)", "text": " ".join(cov)})
    icm = (q.get("lam_icertisresult") or "").splitlines()
    m = re.search(r"\btemplate ([A-Z][\w.-]*\w)", icm[0]) or re.search(r"against ([^:(]+?)\s*[:(]", icm[0]) if icm else None
    tmpl = m.group(1) if m else "the Lam standard service template"
    clauses = inp.get("clauses") or []
    src.append({"id": "TERMS", "title": "Contract terms",
                "text": f"Payment terms: {inp.get('paymentTerms') or fv(q, 'paymenttermscode') or 'Net 30'}. Contract template: {tmpl}. "
                        + (f"Non-standard clauses requested: {'; '.join(clauses)}." if clauses else "Standard terms, no clause deviations.")})
    val = ["One contract and one renewal date for the whole covered fleet, which simplifies planning and procurement." if res.get("coterminus") else
           "One contract covers every listed tool."]
    if any("warranty" in (t.get("startReason") or "") for t in res.get("tools", [])):
        val.append("Tools leaving factory warranty move straight onto service coverage, so there is no uncovered period.")
    if any("double" in (t.get("startReason") or "") for t in res.get("tools", [])):
        val.append("Tools still under an existing contract join when that contract ends, so the customer never pays twice for the same tool.")
    if res.get("volumeDiscount"):
        val.append("Fleet volume pricing applies because the tools are covered together under one contract.")
    val.append(f"The service level and features of {prod} apply to every covered tool.")
    src.append({"id": "VALUE", "title": "Value to the customer", "text": " ".join(val)})
    allowed = {acct.get("name"), (deal or cid).get("lam_oppid"), q["lam_quoteversionid"], tmpl, prod, first.get("lam_servicelevel"),
               first.get("lam_standardfeatures"), first.get("lam_optionalfeatures"), inp.get("paymentTerms") or "Net 30",
               *(l.get("lam_equipmentids") for l in lines), *(l.get("lam_coveredtool") for l in lines), *clauses}
    return src, {a for a in allowed if a}, [l.get("lam_equipmentids") for l in lines if l.get("lam_equipmentids")]


def _a03_check(d, allowed, eqs):
    """Code checks: no numbers except identifiers from the sources, every quoted tool named in the scope, one [[TABLE]] marker."""
    text = " ".join([d["executiveSummary"], d["scopeNarrative"], d["valueNarrative"], *d["assumptions"]])
    if d["executiveSummary"].count("[[TABLE]]") != 1 or text.count("[[TABLE]]") != 1:
        return "executive summary must contain [[TABLE]] exactly once"
    num = lambda s: {n.rstrip(".,") for n in re.findall(r"\d[\d,.%]*", s)}  # noqa: E731
    ok_nums = set().union(*(num(a) for a in allowed))
    extra = sorted(num(text) - ok_nums)
    if extra:
        return f"number not taken from the quote: {extra[:3]}"
    rest = text
    for a in allowed:
        rest = rest.replace(a, " ")
    words = re.findall(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand|million|percent)\b", rest, re.I)
    if [w for w in words if w.lower() != "one"]:
        return f"number in words: {words[:3]}"
    missing = [e for e in eqs if e not in d["scopeNarrative"]]
    return f"scope does not name tool(s) {missing}" if missing else None


def _a03_rules(src_by_id, eqs):
    def grab(pat, key, default):
        m = re.search(pat, src_by_id.get(key, ""))
        return m.group(1) if m else default
    acct = grab(r"Customer: (.*?)\. Deal", "DEAL", "the customer")
    prod = grab(r"Service product: (.*?)\. Service level", "SCOPE", "the Lam service")
    terms = grab(r"Payment terms: (.*?)\. Contract template", "TERMS", "as agreed")
    tmpl = grab(r"Contract template: (.*?)\. ", "TERMS", "Lam standard service")
    return {"executiveSummary": f"Lam Research proposes {prod} for {acct} on tools {', '.join(eqs)}. "
                                f"{src_by_id['VALUE'].split('. ')[0].rstrip('.')}. Pricing is set out in the table below. [[TABLE]]",
            "scopeNarrative": f"{src_by_id['SCOPE']} {src_by_id['COVERAGE']}",
            "valueNarrative": src_by_id["VALUE"],
            "assumptions": [f"Payment terms {terms}.", f"Contract on the {tmpl} template."]
                           + (["Non-standard clauses are subject to agreement."] if "Non-standard" in src_by_id["TERMS"] else []),
            "citations": ["DEAL", "SCOPE", "COVERAGE", "TERMS", "VALUE"], "confidence": 0.8}


def dealdesk_proposal(log_id, log):
    t0 = time.time()
    qid = log["_lam_quote_value"]
    q, cid, deal = _quote_ctx(qid)
    q.update(dv("GET", f"quotes({qid})?$select=lam_icertisresult"))
    lines = _prop_lines(qid)
    if not q.get("lam_serviceconfig") or not lines:
        _done(log_id, "No proposal: configure the service first so the quote has priced lines.", failed=True)
        return
    src, allowed, eqs = _a03_sources(q, cid, deal, lines)
    by_id = {s["id"]: s["text"] for s in src}
    data, path, res = ai_run("A03", {"quote": q["lam_quoteversionid"]}, lambda: _a03_rules(by_id, eqs),
                             threshold=AGENT_PACK.get("A03", {}).get("threshold", 0.6), context=src, timeout=40)
    why = None
    if path == "AI":
        why = _a03_check(data, allowed, eqs)
        if why:
            logging.warning("A03 check failed, using template: %s", why)
            data, path = _a03_rules(by_id, eqs), "Rules fallback"
    elif path == "Rules fallback":
        why = (res.error or f"confidence {res.confidence:.2f} below threshold") if res else "AI mode off"
    snap = _prop_snapshot(q, lines)
    snap["generatedOn"] = dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"
    snap["path"] = path
    ok, total, bad = _prop_match(snap, _prop_snapshot(q, _prop_lines(qid)))
    named = sum(e in data["scopeNarrative"] for e in eqs)
    secs = round(time.time() - t0, 1)
    snap["match"] = {"matched": ok + named, "total": total + len(eqs), "seconds": secs}
    dv("PATCH", f"quotes({qid})", {"lam_propsummary": data["executiveSummary"], "lam_propscope": data["scopeNarrative"],
                                   "lam_propvalue": data["valueNarrative"], "lam_propassumptions": "\n".join(data["assumptions"]),
                                   "lam_proposaldata": json.dumps(snap, default=str), "lam_proposalstatus": PROPOSAL["Draft"]})
    who = deal or cid
    agent_action(f"Deal Desk: proposal {who.get('lam_oppid')} / {q['lam_quoteversionid']}", AGENT_DEAL_DESK,
                 {"quote": q["lam_quoteversionid"], "sources": src},
                 json.dumps({"proposal": data, "match": snap["match"], "mismatches": bad, "check": why, "status": "Draft"}, indent=1, default=str),
                 res.confidence if path == "AI" and res else 0.8, ref=f"Deal {who.get('lam_oppid')} / {q['lam_quoteversionid']}", **ai_audit(path, res))
    _done(log_id, f"Proposal drafted ({path}) in {secs:g}s: {snap['match']['matched']}/{snap['match']['total']} fields match the quote. "
                  + ("Deal approved: ready to release." if deal and deal.get("lam_dealstatus") == DEAL["Approved"]
                     else "Release unlocks when the deal is approved."), {"match": snap["match"], "path": path})


def dealdesk_releaseproposal(log_id, log):
    qid = log["_lam_quote_value"]
    q, cid, deal = _quote_ctx(qid)
    q.update(dv("GET", f"quotes({qid})?$select=lam_proposaldata,lam_proposalstatus"))
    if not deal or deal.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"Not released: deal {(deal or cid).get('lam_oppid')} is {fv(deal, 'lam_dealstatus') if deal else 'missing'}; "
                      "a proposal is released only on an approved deal.", failed=True)
        return
    if not q.get("lam_proposaldata"):
        _done(log_id, "Not released: generate the proposal first.", failed=True)
        return
    proposal = json.loads(q["lam_proposaldata"])
    if proposal.get("reviewRequired"):
        _done(log_id, "Not released: the narrative was carried forward from an earlier quote version. "
              "Review it against this version's prices, scope and terms, then regenerate the proposal.", failed=True)
        return
    ok, total, bad = _prop_match(proposal, _prop_snapshot(q, _prop_lines(qid)))
    if bad:
        _done(log_id, f"Not released: the quote changed since the proposal was generated ({', '.join(bad[:4])}). Regenerate it.", failed=True)
        return
    dv("PATCH", f"quotes({qid})", {"lam_proposalstatus": PROPOSAL["Released"]})
    _done(log_id, f"Proposal for {q['lam_quoteversionid']} released to the customer ({ok}/{total} quote fields match).")


# ------------------------------------------------------------------ A02 Spec response suggester (agents/A02-spec-response)
SPEC = {"Open": 520000000, "Suggested": 520000001, "Needs Expert": 520000002, "Approved": 520000003, "Rejected": 520000004}
AGENT_SPEC = 520000010
SPEC_COLS = ("lam_specresponseid,lam_name,lam_question,lam_answer,lam_suggestion,lam_sourcereference,lam_customerscoped,lam_specstatus,"
             "_lam_product_value,_lam_account_value,_lam_quote_value")
NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


SPEC_STOP = set("the and for our you your are can does with what which must need needs provide please confirm".split())


def _spec_words(t):
    return {x if len(x) <= 6 else x[:6] for x in re.findall(r"[a-z0-9]{3,}|\b[a-z]\d\b", (t or "").lower()) if x not in STOP and x not in SPEC_STOP}


def _a02_library(prod, acct):
    """Retrieval candidates the agent may cite: approved responses for the product (customer-scoped ones only for that customer)
    and knowledge articles for the product (never export-controlled; customer-restricted only for that customer)."""
    lib, filtered = [], []
    for r in _q(f"lam_specresponses?$select={SPEC_COLS}&$filter=lam_specstatus eq {SPEC['Approved']} and _lam_product_value eq {prod}"):
        if r.get("lam_customerscoped") and r.get("_lam_account_value") != acct:
            filtered.append(f"{r['lam_name']}: approved for another customer")
            continue
        lib.append({"id": r["lam_name"], "title": f"Approved response: {r['lam_question']}", "text": r.get("lam_answer") or "",
                    "kind": "response", "scoped": bool(r.get("lam_customerscoped")), "words": _spec_words(r["lam_question"] + " " + (r.get("lam_answer") or ""))})
    seen = set()
    for a in _q("knowledgearticles?$select=title,content,lam_articleid,lam_accessrestriction,_lam_restrictedaccount_value"
                f"&$filter=lam_articleid ne null and _lam_product_value eq {prod}"):
        if a["lam_articleid"] in seen:
            continue
        seen.add(a["lam_articleid"])
        acc = fv(a, "lam_accessrestriction")
        if acc == "Export Control":
            filtered.append(f"{a['lam_articleid']}: export-controlled")
            continue
        if acc == "Customer" and a.get("_lam_restrictedaccount_value") != acct:
            filtered.append(f"{a['lam_articleid']}: restricted to another customer")
            continue
        body = _text(a.get("content")).strip()
        lib.append({"id": a["lam_articleid"], "title": a["title"], "text": body, "kind": "kb", "scoped": acc == "Customer",
                    "words": _spec_words(a["title"] + " " + body)})
    return lib, filtered


def _a02_rank(question, lib):
    qw = _spec_words(question)
    scored = [(len(qw & c["words"]) + (1 if c["kind"] == "response" else 0), c) for c in lib]
    return [c for s, c in sorted(scored, key=lambda x: -x[0]) if s >= 3][:5]


def _a02_check(d, ctx):
    """Code checks on top of llm(): needsExpert means no answer; an answer cites at least one source; every number is in a cited source."""
    if d.get("needsExpert"):
        return None if not d.get("answer") else "needsExpert with an answer"
    if not (d.get("answer") or "").strip():
        return "no answer and needsExpert false"
    if not d.get("citations"):
        return "answer without citations"
    cited = " ".join(c["text"] + " " + c["title"] for c in ctx if c["id"] in d["citations"])
    extra = [n for n in NUM_RE.findall(d["answer"]) if n not in cited]
    return f"number not in cited sources: {extra[:3]}" if extra else None


def _a02_rules(question, ctx):
    best = next((c for c in ctx if c["kind"] == "response"), None)
    if best and len(_spec_words(question) & best["words"]) >= 4:
        return {"answer": best["text"], "citations": [best["id"]], "confidence": 0.6, "needsExpert": False}
    return {"answer": None, "citations": [], "confidence": 0.5, "needsExpert": True}


def _a02_one(r, cust, filtered, lib):
    ctx = _a02_rank(r["lam_question"], lib)
    src = [{"id": c["id"], "title": c["title"], "text": c["text"]} for c in ctx]
    data, path, res = ai_run("A02", {"customer": cust, "question": r["lam_question"]}, lambda: _a02_rules(r["lam_question"], ctx),
                             threshold=AGENT_PACK.get("A02", {}).get("threshold", 0.6), context=src, timeout=30)
    why = None
    if path == "AI":
        why = _a02_check(data, ctx)
        if why:
            logging.warning("A02 check failed for %s: %s", r["lam_name"], why)
            data, path = _a02_rules(r["lam_question"], ctx), "Rules fallback"
    elif path == "Rules fallback":
        why = (res.error or f"confidence {res.confidence:.2f} below threshold") if res else "AI mode off"
    expert = bool(data.get("needsExpert")) or not data.get("answer")
    dv("PATCH", f"lam_specresponses({r['lam_specresponseid']})", {
        "lam_suggestion": None if expert else data["answer"], "lam_sourcereference": ", ".join(data.get("citations") or []) or None,
        "lam_specstatus": SPEC["Needs Expert" if expert else "Suggested"], "lam_specconfidence": round(float(data.get("confidence") or 0), 2),
        "lam_specpath": path})
    agent_action(f"Spec Response: {r['lam_name']}", AGENT_SPEC, {"question": r["lam_question"], "customer": cust, "context": [c["id"] for c in ctx],
                                                                 "filtered": filtered},
                 json.dumps({"suggestion": data, "check": why}, indent=1, ensure_ascii=False),
                 res.confidence if path == "AI" and res else data.get("confidence") or 0.5, human=None, ref=f"Spec {r['lam_name']}",
                 **ai_audit(path, res))
    return expert, path


def spec_suggest(log_id, log):
    qid = log["_lam_quote_value"]
    q = dv("GET", f"quotes({qid})?$select=lam_quoteversionid,_customerid_value")
    acct = q.get("_customerid_value")
    rows = _q(f"lam_specresponses?$select={SPEC_COLS}&$filter=_lam_quote_value eq {qid} and "
              f"(lam_specstatus eq {SPEC['Open']} or lam_specstatus eq {SPEC['Suggested']} or lam_specstatus eq {SPEC['Needs Expert']})")
    if not rows:
        _done(log_id, "No open specification questions on this quote.")
        return
    line = _q(f"quotedetails?$select=_productid_value&$filter=_quoteid_value eq {qid}&$top=1")
    default_prod = line[0]["_productid_value"] if line else None
    libs = {}
    for r in rows:
        prod = r.get("_lam_product_value") or default_prod
        if prod not in libs:
            libs[prod] = _a02_library(prod, acct) if prod else ([], [])
    cust = fv(q, "_customerid_value")

    def one(r):
        lib, filtered = libs[r.get("_lam_product_value") or default_prod]
        return _a02_one(r, cust, filtered, lib)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(one, rows))
    sug, exp = sum(1 for e, _ in out if not e), sum(1 for e, _ in out if e)
    paths = sorted({p for _, p in out})
    _done(log_id, f"Spec response agent: {sug} suggested answer(s) with citations, {exp} need an expert ({'/'.join(paths)}). "
                  "Accept, edit or reject each before it goes to the customer.", {"suggested": sug, "needsExpert": exp, "paths": paths})


def spec_decide(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    rid, decision = req.get("id"), (req.get("decision") or "").lower()
    r = dv("GET", f"lam_specresponses({rid})?$select={SPEC_COLS}") if rid else None
    if not r or decision not in ("accept", "reject"):
        _done(log_id, "Decision needs a spec response id and accept/reject.", failed=True)
        return
    who = fv(log, "_createdby_value") or "seller"
    acts = _q(f"lam_agentactions?$select=lam_agentactionid&$filter=lam_regardingref eq 'Spec {_s(r['lam_name'])}'&$orderby=createdon desc&$top=1")
    if decision == "reject":
        dv("PATCH", f"lam_specresponses({rid})", {"lam_specstatus": SPEC["Rejected"]})
        if acts:
            dv("PATCH", f"lam_agentactions({acts[0]['lam_agentactionid']})", {"lam_humandecision": HUMAN["Rejected"], "lam_reviewnote": f"Rejected by {who}"})
        _done(log_id, f"{r['lam_name']} rejected by {who}; kept as Rejected for measurement.")
        return
    answer = (req.get("answer") or r.get("lam_suggestion") or "").strip()
    if not answer:
        _done(log_id, "Nothing to approve: write the answer first.", failed=True)
        return
    edited = answer != (r.get("lam_suggestion") or "").strip()
    cites = [c.strip() for c in (r.get("lam_sourcereference") or "").split(",") if c.strip()]
    scoped = False
    for c in cites:  # an answer built on customer-specific sources stays scoped to that customer
        if c.startswith("KB-"):
            a = _q(f"knowledgearticles?$select=lam_accessrestriction&$filter=lam_articleid eq '{_s(c)}'&$top=1")
            scoped |= bool(a) and fv(a[0], "lam_accessrestriction") == "Customer"
        else:
            s = _q(f"lam_specresponses?$select=lam_customerscoped&$filter=lam_name eq '{_s(c)}'&$top=1")
            scoped |= bool(s) and bool(s[0].get("lam_customerscoped"))
    dv("PATCH", f"lam_specresponses({rid})", {"lam_answer": answer, "lam_specstatus": SPEC["Approved"], "lam_customerscoped": scoped,
                                             "lam_approvedby": who, "lam_sourcereference": ", ".join(cites) or f"Approved by {who}"})
    if acts:
        dv("PATCH", f"lam_agentactions({acts[0]['lam_agentactionid']})", {"lam_humandecision": HUMAN["Modified" if edited else "Accepted"],
                                                                          "lam_reviewnote": f"{'Edited and approved' if edited else 'Approved'} by {who}"})
    _done(log_id, f"{r['lam_name']} approved by {who}{' (edited)' if edited else ''}; saved for reuse "
                  f"{'for this customer only' if scoped else 'on future quotes for this product'}.")


# ------------------------------------------------------------------ A07 lifecycle notice extraction (S4 4.4)
LN = {"Received": 520000000, "Extracted": 520000001, "Approved": 520000002, "Applied": 520000003, "Failed": 520000004}
LN_LINE = {"Extracted": 520000000, "Not in Catalog": 520000001, "Applied": 520000002, "Skipped": 520000003}
LIFE = ["Active", "Superseded", "Obsolete", "Dormant"]  # product.lam_lifecyclestatus and line lam_newstatus, same order
DISPO = ["Use-up", "Scrap", "Rework", "Replace on failure", "Other"]
AGENT_LIFE = 520000011
LIFECYCLE_NOTICE = 520000001  # lam_fieldchange.lam_noticetype
LN_COLS = ("lam_lifecyclenoticelineid,lam_name,_lam_product_value,lam_newstatus,lam_effectivedate,lam_lasttimebuy,lam_replacement,"
           "lam_disposition,lam_page,lam_impact,lam_extracted,lam_accepted,lam_linestatus")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _prod_by_no(pn):
    r = _q(f"products?$select=productid,productnumber,name,lam_alternates,_lam_supersededby_value&$filter=productnumber eq '{_s(pn)}'&$top=1") if pn else []
    return r[0] if r else None


def _a07_impact(pid):
    """Where the part is used today: open order lines, open quote lines, spares forecasts, tools it is fitted on (WO parts)."""
    orders = [o for o in _q(f"salesorderdetails?$select=lineitemnumber,quantity,lam_linestatus,_salesorderid_value&$filter=_productid_value eq {pid}"
                            "&$expand=salesorderid($select=ordernumber,statecode)")
              if (o.get("salesorderid") or {}).get("statecode") in (0, 1) and fv(o, "lam_linestatus") not in ("Shipped", "Cancelled", "Delivered")]
    quotes = [q for q in _q(f"quotedetails?$select=quantity,_quoteid_value&$filter=_productid_value eq {pid}&$expand=quoteid($select=name,statecode)")
              if (q.get("quoteid") or {}).get("statecode") in (0, 1)]
    fc = _q(f"lam_sparesforecastlines?$select=lam_forecastqty&$filter=_lam_product_value eq {pid}")
    assets = {}
    for w in {x["_msdyn_workorder_value"] for x in _q(f"msdyn_workorderproducts?$select=_msdyn_workorder_value&$filter=_msdyn_product_value eq {pid}")
              if x.get("_msdyn_workorder_value")}:
        wo = dv("GET", f"msdyn_workorders({w})?$select=msdyn_name,_msdyn_customerasset_value")
        if wo.get("_msdyn_customerasset_value"):
            assets[wo["_msdyn_customerasset_value"]] = (fv(wo, "_msdyn_customerasset_value") or "tool", wo.get("msdyn_name"))
    text = []
    if orders:
        text.append("Open orders: " + ", ".join(f"{o['salesorderid']['ordernumber']}/{o['lineitemnumber']} qty {o['quantity']:g}" for o in orders))
    if quotes:
        text.append("Open quotes: " + ", ".join(q["quoteid"]["name"] for q in quotes))
    if fc:
        text.append(f"Spares forecasts: {len(fc)} line(s), {sum(f.get('lam_forecastqty') or 0 for f in fc):,} / year")
    if assets:
        text.append("Fitted on: " + ", ".join(f"{a[0]} (WO {a[1]})" for a in assets.values()))
    return "; ".join(text) or "No open orders, quotes, forecasts or fitted tools.", {"orders": orders, "quotes": quotes, "assets": assets}


def _a07_check(data):
    """Code checks on the model output: ISO dates, enum values, a part number on every line, at least one part."""
    probs = []
    for p in data.get("parts") or []:
        if not re.match(r"^[\w-]{5,}$", p.get("partNumber") or ""):
            probs.append(f"bad part number {p.get('partNumber')!r}")
        for k in ("effectiveDate", "lastTimeBuy"):
            if p.get(k) and not ISO.match(p[k]):
                probs.append(f"{p.get('partNumber')}: {k} {p[k]!r} is not a date")
        if not p.get("effectiveDate"):
            probs.append(f"{p.get('partNumber')}: no effective date")
    return probs if data.get("parts") else ["no parts"]


def lifecycle_extract(log_id, log):
    fid = log["_lam_fieldchange_value"]
    f = dv("GET", f"lam_fieldchanges({fid})?$select=lam_name,lam_noticetype,lam_noticestatus,lam_noticeextract")
    if f.get("lam_noticetype") != LIFECYCLE_NOTICE:
        _done(log_id, "Extraction runs on part lifecycle notices only.", failed=True)
        return
    if f.get("lam_noticestatus") in (LN["Approved"], LN["Applied"]):
        _done(log_id, f"{f['lam_name']} is already {fv(f, 'lam_noticestatus')}; nothing re-extracted.", failed=True)
        return
    stored = json.loads(f["lam_noticeextract"]) if f.get("lam_noticeextract") else None
    docs = _q(f"annotations?$select=filename,documentbody&$filter=_objectid_value eq {fid} and endswith(filename,'.pdf')&$orderby=createdon desc&$top=1")
    res, probs = None, []
    if docs:
        data, path, res = ai_run("A07", {"notice": f["lam_name"]}, lambda: stored, threshold=AGENT_PACK.get("A07", {}).get("threshold", 0.7),
                                 files=[(docs[0]["filename"], base64.b64decode(docs[0]["documentbody"]))], timeout=90)
        if path == "AI":
            probs = _a07_check(data)
            if probs:
                data, path = stored, "Rules fallback"
    else:
        data, path = stored, "Rules fallback"
    if not data:
        dv("PATCH", f"lam_fieldchanges({fid})", {"lam_noticestatus": LN["Failed"]})
        dv("POST", "tasks", {"subject": f"Lifecycle notice {f['lam_name']}: enter the affected parts manually"[:200],
                             "description": "The lifecycle notice agent could not read the notice: " + "; ".join(probs or [res.error if res else "no PDF attached"])})
        _done(log_id, f"{f['lam_name']}: could not read the notice; a task was created for manual entry.", failed=True)
        return
    for old in _q(f"lam_lifecyclenoticelines?$select=lam_lifecyclenoticelineid&$filter=_lam_fieldchange_value eq {fid}"):
        dv("DELETE", f"lam_lifecyclenoticelines({old['lam_lifecyclenoticelineid']})")
    known, unknown, impacted = 0, [], 0
    for p in data["parts"]:
        prod = _prod_by_no(p["partNumber"])
        repl = p.get("replacement")
        notes = []
        if prod:
            impact, hits = _a07_impact(prod["productid"])
            impacted += bool(hits["orders"] or hits["quotes"] or hits["assets"])
            known += 1
        else:
            impact, hits = "Part is not in the D365 catalog: nothing to update; check the part number or create it in MDM.", None
            unknown.append(p["partNumber"])
        if repl and not _prod_by_no(repl):
            notes.append(f"Replacement {repl} is not in the catalog yet: the status changes but no successor link is set.")
        body = {"lam_name": p["partNumber"], "lam_newstatus": 520000000 + LIFE.index(p["newStatus"]),
                "lam_effectivedate": p.get("effectiveDate"), "lam_lasttimebuy": p.get("lastTimeBuy"), "lam_replacement": repl,
                "lam_disposition": 520000000 + DISPO.index(p["disposition"]), "lam_page": p.get("page"),
                "lam_sourcetext": (p.get("sourceText") or "")[:4000], "lam_impact": " ".join([impact.rstrip(".") + "."] + notes)[:4000],
                "lam_extracted": json.dumps({k: p.get(k) for k in ("newStatus", "effectiveDate", "lastTimeBuy", "replacement", "disposition")}),
                "lam_accepted": bool(prod), "lam_linestatus": LN_LINE["Extracted" if prod else "Not in Catalog"],
                "lam_fieldchange@odata.bind": f"/lam_fieldchanges({fid})"}
        if prod:
            body["lam_product@odata.bind"] = f"/products({prod['productid']})"
        dv("POST", "lam_lifecyclenoticelines", {k: v for k, v in body.items() if v is not None})
    eff = sorted(p["effectiveDate"] for p in data["parts"] if p.get("effectiveDate"))
    dv("PATCH", f"lam_fieldchanges({fid})", {"lam_noticestatus": LN["Extracted"], "lam_pcn": data.get("noticeId"), "lam_issuer": data.get("issuer"),
                                            "lam_effectivedate": eff[0] if eff else None,
                                            "lam_affectedparts": "; ".join(f"{p['partNumber']} -> {p['newStatus']}" + (f" ({p['replacement']})" if p.get("replacement") else "")
                                                                           for p in data["parts"])})
    agent_action(f"Lifecycle Notice: {f['lam_name']}", AGENT_LIFE, {"notice": f["lam_name"], "document": docs[0]["filename"] if docs else None,
                                                                     "codeChecks": probs or "passed"},
                 json.dumps(data, indent=1, ensure_ascii=False), res.confidence if res and path == "AI" else 0.5, fc_id=fid, human=None,
                 ref=f"Lifecycle {f['lam_name']}", **ai_audit(path, res))
    secs = f" in {res.latency_ms / 1000:.0f}s" if res and path == "AI" else ""
    _done(log_id, f"Lifecycle notice agent ({path}){secs}: {len(data['parts'])} part(s) read from {data.get('noticeId') or 'the notice'}; "
                  f"{known} in the catalog, {impacted} with open orders, quotes or fitted tools"
                  + (f"; not in catalog: {', '.join(unknown)}" if unknown else "") + ". Nothing changes until a product manager approves.",
          {"path": path, "parts": data["parts"], "codeChecks": probs})


def lifecycle_apply(log_id, log):
    fid = log["_lam_fieldchange_value"]
    f = dv("GET", f"lam_fieldchanges({fid})?$select=lam_name,lam_noticestatus,lam_pcn")
    if f.get("lam_noticestatus") != LN["Extracted"]:
        _done(log_id, f"{f['lam_name']} is {fv(f, 'lam_noticestatus') or 'not extracted'}: only an extracted notice can be approved.", failed=True)
        return
    who = fv(log, "_createdby_value") or "product manager"
    ref = f.get("lam_pcn") or f["lam_name"]
    applied, skipped, edited, tasks, notes = [], [], False, 0, 0
    for ln in _q(f"lam_lifecyclenoticelines?$select={LN_COLS}&$filter=_lam_fieldchange_value eq {fid}&$orderby=lam_name"):
        ext = json.loads(ln.get("lam_extracted") or "{}")
        cur = {"newStatus": LIFE[ln["lam_newstatus"] - 520000000], "effectiveDate": (ln.get("lam_effectivedate") or "")[:10] or None,
               "lastTimeBuy": (ln.get("lam_lasttimebuy") or "")[:10] or None, "replacement": ln.get("lam_replacement") or None,
               "disposition": DISPO[ln["lam_disposition"] - 520000000]}
        edited |= any(cur[k] != ext.get(k) for k in cur)
        pid = ln.get("_lam_product_value")
        if not (ln.get("lam_accepted") and pid):
            dv("PATCH", f"lam_lifecyclenoticelines({ln['lam_lifecyclenoticelineid']})", {"lam_linestatus": LN_LINE["Skipped"]})
            skipped.append(ln["lam_name"])
            continue
        prod = dv("GET", f"products({pid})?$select=productnumber,lam_alternates")
        repl = _prod_by_no(cur["replacement"])
        upd = {"lam_lifecyclestatus": ln["lam_newstatus"]}
        if repl and cur["newStatus"] == "Superseded":
            upd["lam_supersededby@odata.bind"] = f"/products({repl['productid']})"
        elif repl:
            alts = [a.strip() for a in (prod.get("lam_alternates") or "").split(";") if a.strip()]
            upd["lam_alternates"] = ";".join(alts + ([repl["productnumber"]] if repl["productnumber"] not in alts else []))
        dv("PATCH", f"products({pid})", upd)
        what = (f"{ln['lam_name']} becomes {cur['newStatus']} on {cur['effectiveDate']}"
                + (f"; last-time buy {cur['lastTimeBuy']}" if cur["lastTimeBuy"] else "; no last-time buy")
                + (f"; replacement {cur['replacement']}" if cur["replacement"] else "") + f"; existing stock: {cur['disposition']}.")
        _, hits = _a07_impact(pid)
        for o in hits["orders"]:
            subj = f"Lifecycle {ref}: order {o['salesorderid']['ordernumber']} line {o['lineitemnumber']} ({ln['lam_name']})"
            if not _q(f"tasks?$select=activityid&$top=1&$filter=subject eq '{_s(subj[:200])}' and statecode eq 0"):
                dv("POST", "tasks", {"subject": subj[:200], "lam_detectedby": "Lifecycle Notice agent",
                                     "description": what + " Confirm with the customer: convert the line to the replacement, or keep it if it ships before the effective date.",
                                     "scheduledend": (dt.date.today() + dt.timedelta(days=3)).isoformat(),
                                     f"{regarding_nav('task', 'salesorder')}@odata.bind": f"/salesorders({o['_salesorderid_value']})"})
                tasks += 1
        for q in hits["quotes"]:
            subj = f"Lifecycle {ref}: quote {q['quoteid']['name']} ({ln['lam_name']})"
            if not _q(f"tasks?$select=activityid&$top=1&$filter=subject eq '{_s(subj[:200])}' and statecode eq 0"):
                dv("POST", "tasks", {"subject": subj[:200], "lam_detectedby": "Lifecycle Notice agent", "description": what + " Revise the quote line.",
                                     f"{regarding_nav('task', 'quote')}@odata.bind": f"/quotes({q['_quoteid_value']})"})
                tasks += 1
        for aid in hits["assets"]:
            dv("POST", "annotations", {"subject": f"Part lifecycle notice {ref}: {ln['lam_name']}"[:200], "notetext": what + f" Approved by {who}.",
                                       "objectid_msdyn_customerasset@odata.bind": f"/msdyn_customerassets({aid})"})
            notes += 1
        dv("PATCH", f"lam_lifecyclenoticelines({ln['lam_lifecyclenoticelineid']})", {"lam_linestatus": LN_LINE["Applied"]})
        applied.append(ln["lam_name"])
    dv("PATCH", f"lam_fieldchanges({fid})", {"lam_noticestatus": LN["Applied"], "lam_approvedby": who, "lam_approvedon": dt.date.today().isoformat(),
                                            "lam_fcstatus": 520000004})
    acts = _q(f"lam_agentactions?$select=lam_agentactionid&$filter=lam_regardingref eq 'Lifecycle {_s(f['lam_name'])}'&$orderby=createdon desc&$top=1")
    if acts:
        dv("PATCH", f"lam_agentactions({acts[0]['lam_agentactionid']})",
           {"lam_humandecision": HUMAN["Modified" if edited else "Accepted"],
            "lam_reviewnote": f"{'Edited and approved' if edited else 'Approved'} by {who}: applied {', '.join(applied) or 'none'}; skipped {', '.join(skipped) or 'none'}."})
    _done(log_id, f"{f['lam_name']} approved by {who}{' (edited)' if edited else ''}: {len(applied)} product(s) updated"
                  + (f", {len(skipped)} skipped ({', '.join(skipped)})" if skipped else "") + f"; {tasks} order/quote task(s), {notes} tool note(s).",
          {"applied": applied, "skipped": skipped, "tasks": tasks, "notes": notes})


def services_accept(log_id, log):
    qid = log["_lam_quote_value"]
    q, cid, deal = _quote_ctx(qid)
    if not deal or deal.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"Not sent: deal {deal.get('lam_oppid') if deal else '?'} is "
                      f"{fv(deal, 'lam_dealstatus') if deal else 'missing'}; the customer can accept only an approved deal.", failed=True)
        return
    if not q.get("lam_serviceconfig"):
        _done(log_id, "Not sent: configure the service first.", failed=True)
        return
    dv("PATCH", f"quotes({qid})", {"lam_versiontype": VERSION["Accepted"], "lam_releaseddate": dt.date.today().isoformat()})
    new_log("Icertis", "ContractAssembly", {"lam_quote": ("quotes", qid), "lam_opportunity": ("opportunities", cid["opportunityid"])},
            state=f"Assembling the contract for {q['lam_quoteversionid']} from the approved deal and accepted quote.")
    _done(log_id, f"{q['lam_quoteversionid']} accepted; contract assembly sent to Icertis.")


def build_icertis_contractassembly(log):
    q, cid, deal = _quote_ctx(log["_lam_quote_value"])
    cfg = json.loads(q.get("lam_serviceconfig") or "{}")
    res, inp = cfg.get("result") or {}, cfg.get("input") or {}
    acct = dv("GET", f"accounts({q['_customerid_value']})?$select=name,lam_mdmid")
    return {"quote": q["lam_quoteversionid"], "account": acct.get("name"), "customerId": acct.get("lam_mdmid"),
            "deal": deal.get("lam_oppid") if deal else None, "value": res.get("totals", {}).get("net"),
            "paymentTerms": inp.get("paymentTerms") or "Net 30", "clauses": inp.get("clauses") or [], "end": res.get("end"),
            "tools": [{"equipmentId": t["eq"], "start": t["start"]} for t in res.get("tools", [])]}


def mock_icertis_contractassembly(req, fx):
    n = stable_num(req["quote"], digits=5)
    return 201, {"contractId": f"ICM-{n:05d}", "status": "Executed", "template": "LAM-SVC-2026.2",
                 "esign": {"envelope": f"ENV-{stable_num(req['quote'], 'env', digits=8):08d}", "customerSigner": fx.get("signer"),
                           "lamSigner": fx.get("lamSigner"), "signedOn": dt.date.today().isoformat()},
                 "message": "Contract assembled from the approved deal and accepted quote; executed by e-signature."}


def apply_icertis_contractassembly(log, req, res):
    qid = log["_lam_quote_value"]
    q, cid, deal = _quote_ctx(qid)
    cfg = json.loads(q.get("lam_serviceconfig") or "{}").get("result") or {}
    sp = dv("GET", f"opportunities({cid['opportunityid']})?$select=_lam_serviceproduct_value")
    prod = dv("GET", f"products({sp['_lam_serviceproduct_value']})?$select=lam_servicelevel") if sp.get("_lam_serviceproduct_value") else {}
    acur = dv("GET", f"accounts({q['_customerid_value']})?$select=_transactioncurrencyid_value").get("_transactioncurrencyid_value")
    # Field Service requires the agreement price list currency to match the billing account currency
    pl = (_q(f"pricelevels?$select=pricelevelid&$filter=startswith(name,'{PRICE_LIST}') and _transactioncurrencyid_value eq {acur}&$top=1")
          if acur else []) or _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")
    no = str(_next_free("msdyn_agreements", "lam_contractnumber", 456800))
    end = _d(cfg["end"])
    start = min(_d(t["start"]) for t in cfg["tools"])
    body = {"msdyn_name": no, "lam_contractnumber": no, "msdyn_startdate": start.isoformat(), "msdyn_enddate": end.isoformat(),
            "lam_agreedstart": start.isoformat(), "lam_contracttype": AGR_TYPE["Service"], "lam_commercialmodel": FIXED_PRICE,
            "lam_coveredtools": " ".join(t["eq"] for t in cfg["tools"]), "lam_paymentterms": req.get("paymentTerms"),
            "lam_nonstandardclauses": "\n".join(req.get("clauses") or []) or None,
            "lam_legalreview": LEGAL_REVIEW["Approved" if req.get("clauses") else "Not Required"], "lam_signoffrequired": True,
            "lam_servicelevel": prod.get("lam_servicelevel"), "lam_renewalwindowstart": (end - dt.timedelta(days=120)).isoformat(),
            "lam_icertisid": res["contractId"],
            "msdyn_description": f"{FROM_ICERTIS} {res['contractId']} (e-signed {res['esign']['signedOn']}, envelope {res['esign']['envelope']}) "
                                 f"for quote {q['lam_quoteversionid']}, deal {req.get('deal')}.",
            "msdyn_serviceaccount@odata.bind": f"/accounts({q['_customerid_value']})",
            "msdyn_billingaccount@odata.bind": f"/accounts({q['_customerid_value']})",
            "lam_quote@odata.bind": f"/quotes({qid})"}
    if pl:
        body["msdyn_pricelist@odata.bind"] = f"/pricelevels({pl[0]['pricelevelid']})"
    if sp.get("_lam_serviceproduct_value"):
        body["lam_serviceproduct@odata.bind"] = f"/products({sp['_lam_serviceproduct_value']})"
    agr = dv("POST", "msdyn_agreements?$select=msdyn_agreementid", body)["msdyn_agreementid"]
    dv("PATCH", f"quotes({qid})", {"lam_icertisid": res["contractId"], "lam_agreement@odata.bind": f"/msdyn_agreements({agr})"})
    dv("PATCH", f"lam_integrationlogs({log['lam_integrationlogid']})", {"lam_agreement@odata.bind": f"/msdyn_agreements({agr})"})
    new_log("SAP S/4HANA", "CreateServiceOrder", {"lam_agreement": ("msdyn_agreements", agr), "lam_quote": ("quotes", qid),
                                                  "lam_opportunity": ("opportunities", cid["opportunityid"])},
            state=f"Creating the SAP service order and customer project for contract {no}.")
    return f"Icertis {res['contractId']} executed (e-sign {res['esign']['envelope']}); contract {no} created in Estimate, {start} to {end}."


def build_sap_createserviceorder(log):
    a = dv("GET", f"msdyn_agreements({log['_lam_agreement_value']})?$select=lam_contractnumber,lam_icertisid,msdyn_startdate,msdyn_enddate,"
                  "lam_coveredtools,lam_paymentterms&$expand=msdyn_serviceaccount($select=lam_sapsoldto,lam_mdmid)")
    q = dv("GET", f"quotes({log['_lam_quote_value']})?$select=lam_quoteversionid,totalamount")
    acct = a.get("msdyn_serviceaccount") or {}
    return {"contract": a["lam_contractnumber"], "icertisId": a.get("lam_icertisid"), "quote": q["lam_quoteversionid"],
            "soldTo": acct.get("lam_sapsoldto") or acct.get("lam_mdmid"), "value": q.get("totalamount"),
            "start": str(a.get("msdyn_startdate"))[:10], "end": str(a.get("msdyn_enddate"))[:10],
            "equipment": (a.get("lam_coveredtools") or "").split(), "paymentTerms": a.get("lam_paymentterms")}


def mock_sap_createserviceorder(req, fx):
    n = stable_num(req["contract"], req["quote"], digits=5)
    return 201, {"ServiceOrder": f"{8000000 + n:07d}", "CustomerProject": f"CP-{req['contract']}", "ServiceContract": f"{4100000000 + n}",
                 "ServiceOrganization": fx.get("serviceOrg"), "ContractType": fx.get("contractType"),
                 "message": "Service contract, service order and customer project created for billing."}


def apply_sap_createserviceorder(log, req, res):
    dv("PATCH", f"quotes({log['_lam_quote_value']})", {"lam_serviceorderno": res["ServiceOrder"], "lam_customerproject": res["CustomerProject"]})
    dv("PATCH", f"msdyn_agreements({log['_lam_agreement_value']})", {"lam_s4contract": res["ServiceContract"]})
    if log.get("_lam_opportunity_value"):
        dv("PATCH", f"opportunities({log['_lam_opportunity_value']})", {"lam_orderreference": res["ServiceOrder"], "lam_contractref": req["contract"]})
    return (f"SAP service contract {res['ServiceContract']}, service order {res['ServiceOrder']}, customer project {res['CustomerProject']} "
            f"for contract {req['contract']}. Ready to activate.")


def services_activate(log_id, log):
    agr_id = log["_lam_agreement_value"]
    a = dv("GET", f"msdyn_agreements({agr_id})?$select=lam_contractnumber,msdyn_systemstatus,lam_s4contract,lam_servicelevel,"
                  "_lam_quote_value,_msdyn_serviceaccount_value,_lam_serviceproduct_value")
    if not a.get("_lam_quote_value"):
        _done(log_id, f"Contract {a['lam_contractnumber']} has no source quote; entitlements come from the sold quote lines.", failed=True)
        return
    if not a.get("lam_s4contract"):
        _done(log_id, f"Contract {a['lam_contractnumber']} is not in SAP yet (no S/4 contract); wait for the service order.", failed=True)
        return
    if a.get("msdyn_systemstatus") != AGR_STATUS["Active"]:
        dv("PATCH", f"msdyn_agreements({agr_id})", {"msdyn_systemstatus": AGR_STATUS["Active"]})
    feats = ""
    if a.get("_lam_serviceproduct_value"):
        feats = dv("GET", f"products({a['_lam_serviceproduct_value']})?$select=lam_standardfeatures").get("lam_standardfeatures") or ""
    made = []
    for ln in _q(f"quotedetails?$select=quotedetailid,lam_equipmentids,lam_servicestart,lam_serviceend,lam_optionalfeatures"
                 f"&$filter=_quoteid_value eq {a['_lam_quote_value']}&$orderby=lineitemnumber"):
        eq = (ln.get("lam_equipmentids") or "").strip()
        asset = _q(f"msdyn_customerassets?$select=msdyn_customerassetid&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")
        if not asset:
            continue
        name, s, e = f"ENT-{a['lam_contractnumber']}-{eq}", _d(ln["lam_servicestart"]), _d(ln["lam_serviceend"])
        body = {"name": name, "startdate": s.isoformat(), "enddate": e.isoformat(), "lam_entitlementtype": ENT_SERVICE,
                "lam_servicelevel": (a.get("lam_servicelevel") or "")[:400] or None,
                "lam_includedlaborparts": (f"{feats} + options: {ln.get('lam_optionalfeatures')}")[:400],
                "description": f"Fleet Matching coverage for {eq} from contract {a['lam_contractnumber']} (SAP {a['lam_s4contract']}).",
                "customerid_account@odata.bind": f"/accounts({a['_msdyn_serviceaccount_value']})",
                "lam_asset@odata.bind": f"/msdyn_customerassets({asset[0]['msdyn_customerassetid']})",
                "lam_agreement@odata.bind": f"/msdyn_agreements({agr_id})",
                "lam_sourcequoteline@odata.bind": f"/quotedetails({ln['quotedetailid']})"}
        ent = _q(f"entitlements?$select=entitlementid,statecode&$filter=name eq '{_s(name)}'&$top=1")
        if ent:
            eid = ent[0]["entitlementid"]
        else:
            eid = dv("POST", "entitlements?$select=entitlementid",
                     {**body, "allocationtypecode": 0, "decreaseremainingon": 0, "totalterms": 100})["entitlementid"]
        dv("PATCH", f"entitlements({eid})", {"statecode": 1, "statuscode": 1})
        st = _q(f"entitlements?$select=statecode&$filter=entitlementid eq {eid}")[0].get("statecode")
        state = "Waiting until " + s.isoformat() if st == 4 else "Active"
        dv("PATCH", f"msdyn_customerassets({asset[0]['msdyn_customerassetid']})", {
            "lam_agreement@odata.bind": f"/msdyn_agreements({agr_id})", "lam_coveragestatus": COVERAGE["Covered"],
            "lam_coverageend": e.isoformat(),
            "lam_coveragenote": f"Contract {a['lam_contractnumber']} from {s} to {e} ({name}, {state})"[:400]})
        made.append(f"{name} ({state})")
    _done(log_id, f"Contract {a['lam_contractnumber']} active; entitlements: " + ", ".join(made) + ".", {"entitlements": made})


MOCKS.update({"icertis.termscheck": mock_icertis_termscheck, "icertis.contractassembly": mock_icertis_contractassembly,
              "sap.createserviceorder": mock_sap_createserviceorder, "sap.consumptionhistory": mock_sap_consumptionhistory})
BUILDERS.update({"icertis.termscheck": build_icertis_termscheck, "icertis.contractassembly": build_icertis_contractassembly,
                 "sap.createserviceorder": build_sap_createserviceorder, "sap.consumptionhistory": build_sap_consumptionhistory})
APPLY.update({"icertis.termscheck": apply_icertis_termscheck, "icertis.contractassembly": apply_icertis_contractassembly,
              "sap.createserviceorder": apply_sap_createserviceorder, "sap.consumptionhistory": apply_sap_consumptionhistory})


# ------------------------------------------------------------------ Act IV 4.1 / 4.2 / 4.4-4.5: Spares Intake agent
# Inbound spares emails (open, incoming email activities) are read in received order. Per email the agent matches the
# sender to contact / customer / site, classifies the intent, extracts lines (body or extracted attachment text), resolves
# parts (supersession, described parts via the tool configuration), detects duplicates, checks sender scope, applies the
# entitlement (contract or default tier), creates the case and the D365 order, and hands off to SAP. Exceptions become
# typed tasks; the Clarification agent drafts a question; a technical question gets an answer cited from governed knowledge.
SPARES_SIG = "Created by Spares Intake Agent"
REQTYPE = {"Order": 520000000, "Change": 520000001, "Cancellation": 520000002, "Expedite": 520000003, "Machine Down": 520000004,
           "Technical Question": 520000005}
CASETYPE = {"Spares Order": 520000000, "Order Change": 520000001, "Field Parts": 520000002, "Service Request": 520000003}
URG = {"Machine Down": 520000000, "Expedite": 520000001, "Standard": 520000002}
URG_NAME = {v: k for k, v in URG.items()}
ORD_STANDARD, ORD_CREATED, ORD_RELEASED, CHANNEL_EMAIL = 520000004, 520000000, 520000001, 520000000
LINE = {"New": 520000000, "Validated": 520000001, "Exception": 520000002, "Ordered": 520000003}
PSRC = {"Customer Price": 520000000, "Contract": 520000001, "Pricing Workflow": 520000002, "List": 520000003}
AGENT_SPARES, AGENT_CLARIFY, AGENT_RESOLUTION = 520000002, 520000003, 520000004
TASK = {"Missing Price": 520000000, "Sender Scope": 520000006, "Order Change": 520000007, "Supply Shortage": 520000008}
CASE_STATUS = {"In Progress": 1, "On Hold": 2, "Waiting for Details": 3}
FEES_WAIVED, FEES_CHARGED, AUTO_APPROVED, CHANGE, CANCEL = 520000001, 520000000, 520000003, 520000000, 520000001
EXPEDITE = {"Lateral Sourcing": 520000000, "Faster Transport": 520000001, "Allocation": 520000002}
SHIP_PLANNED = 520000000
PLANTS = {"4100": "Lam APAC spares hub, plant 4100", "1100": "Livermore", "2100": "Lam Singapore spares hub, plant 2100"}
SL_DAYS = {"Premium": 3, "Basic": 5}
PART_RE = re.compile(r"\b(\d{3}-\d{5,6}-\d{3})\b")
DATE_RE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
STOP = set("which what will would after before with from that this have want need part parts order right next quarter please thanks "
           "hello regards there their about could should tool equipment".split())
_spares_lock = threading.Lock()


def nav_of(entity, attr):
    key = (entity, "attr:" + attr)
    if key not in _nav_cache:
        r = _q(f"EntityDefinitions(LogicalName='{entity}')/ManyToOneRelationships?$select=ReferencingEntityNavigationPropertyName"
               f"&$filter=ReferencingAttribute eq '{attr}'")
        _nav_cache[key] = r[0]["ReferencingEntityNavigationPropertyName"] if r else attr
    return _nav_cache[key]


def _text(h):
    t = re.sub(r"<br\s*/?>|</p>|</tr>|</div>|</li>", "\n", h or "", flags=re.I)
    t = re.sub(r"</t[dh]>\s*<t[dh][^>]*>", " | ", t, flags=re.I)
    return _html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")


def _html_body(lines):
    return "".join(f"<p>{_html.escape(ln)}</p>" if ln else "<p>&nbsp;</p>" for ln in lines)


def audit_log(system, op, regarding, request, response, outcome):
    """A log row created already Completed: an audit record only (the orchestrator ignores rows not in Sent)."""
    body = {"lam_name": f"{system} {op}", "lam_system": SYSTEM[system], "lam_operation": op, "lam_direction": OUTBOUND,
            "lam_logstatus": LOG["Completed"], "lam_httpstatus": 200, "lam_retrycount": 0, "lam_businessstate": outcome[:400],
            "lam_request": json.dumps(request, indent=1, default=str, ensure_ascii=False)[:100000],
            "lam_response": json.dumps(response, indent=1, default=str, ensure_ascii=False)[:100000]}
    for col, (eset, rid) in regarding.items():
        if not rid:
            continue
        if col == "lam_regardingid":
            body.update(lam_regardingtable=eset, lam_regardingid=rid)
        else:
            body[f"{col}@odata.bind"] = f"/{eset}({rid})"
    return dv("POST", "lam_integrationlogs?$select=lam_integrationlogid", body)["lam_integrationlogid"]


DEMO_MAILTO = os.environ.get("LAM_DEMO_MAILTO", "").strip()
EMAIL_FROM = os.environ.get("LAM_EMAIL_FROM", "").strip()
EMAIL_SEND = (os.environ.get("EMAIL_SEND") or "auto").lower()
_sender = {}


def _sender_id():
    if EMAIL_FROM and "id" not in _sender:
        u = _q(f"systemusers?$select=systemuserid&$filter=internalemailaddress eq '{_s(EMAIL_FROM)}'&$top=1")
        _sender["id"] = u[0]["systemuserid"] if u else None
    return _sender.get("id")


def draft_email(case_id, contact_id, subject, lines, kind):
    """Customer email regarding the case. With LAM_DEMO_MAILTO + LAM_EMAIL_FROM set and EMAIL_SEND=auto it is sent from the
    LAM_EMAIL_FROM mailbox to the demo address (never to the seeded contact); otherwise it stays a draft for review."""
    send = bool(DEMO_MAILTO and EMAIL_SEND == "auto" and _sender_id())
    if send and contact_id:
        c = dv("GET", f"contacts({contact_id})?$select=fullname,emailaddress1")
        lines = list(lines) + ["", f"[Demo routing: written for {c.get('fullname')} <{c.get('emailaddress1')}>, delivered to {DEMO_MAILTO}]"]
    body = {"subject": subject[:200], "description": _html_body(lines), "directioncode": True,
            "lam_expectedclassification": f"{SPARES_SIG}: {kind}"[:100],
            f"{regarding_nav('email', 'incident')}@odata.bind": f"/incidents({case_id})"}
    if send:
        body["email_activity_parties"] = [{"participationtypemask": 1, "partyid_systemuser@odata.bind": f"/systemusers({_sender_id()})"},
                                          {"participationtypemask": 2, "addressused": DEMO_MAILTO}]
    elif contact_id:
        body["email_activity_parties"] = [{"participationtypemask": 2, "partyid_contact@odata.bind": f"/contacts({contact_id})"}]
    eid = dv("POST", "emails?$select=activityid", body)["activityid"]
    if send:
        try:
            dv("POST", f"emails({eid})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": True})
        except Exception as e:  # noqa: BLE001 - a send failure leaves the draft for the rep; the business flow continues
            logging.warning("email %s not sent (left as draft): %s", eid, e)
    return eid


def _hist(case_id, text):
    old = dv("GET", f"incidents({case_id})?$select=lam_fulfilmenthistory").get("lam_fulfilmenthistory") or ""
    line = f"{dt.datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC  {text}"
    dv("PATCH", f"incidents({case_id})", {"lam_fulfilmenthistory": (old + ("\n" if old else "") + line)[-3990:]})


def case_task(case_id, subject, ttype, owner_role, desc, hours=24, priority=1, resolved=None, extra=None, detected="Spares Intake Agent"):
    body = {"subject": subject[:200], "description": f"Owner: {owner_role}\n{desc}", "lam_exceptiontype": ttype,
            "lam_detectedby": detected, "prioritycode": priority, "lam_resolution": resolved,
            "scheduledend": (dt.datetime.utcnow() + dt.timedelta(hours=hours)).isoformat(timespec="seconds") + "Z",
            f"{regarding_nav('task', 'incident')}@odata.bind": f"/incidents({case_id})", **(extra or {})}
    tid = dv("POST", "tasks?$select=activityid", {k: v for k, v in body.items() if v is not None})["activityid"]
    if resolved:
        dv("PATCH", f"tasks({tid})", {"statecode": 1, "statuscode": 5})
    return tid


# ---- A08: code detects the exception and picks the rule option; the model writes the next step and any customer update
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(s):
    """Numeric values in text (1,800 == 1800.0); 0 and 1 are always allowed."""
    out = set()
    for n in NUM_RE.findall(s or ""):
        try:
            out.add(float(n.replace(",", "")))
        except ValueError:
            pass
    return out - {0.0, 1.0}


INTERNAL_RE = re.compile(r"\b(kinaxis|sap|s/4\s?hana|pricing workflow|plant|4100|1100|2100|3100|livermore|fremont|tualatin|villach|"
                         r"standard cost|margin|cost-plus)\b", re.I)


def resolve_exception(etype, facts, options, rule_choice, allow_update=False):
    """-> (recommendation, customerUpdate|None, path, res). Rules fallback: recommendation = the rule choice, no customer update."""
    def rules():
        return {"recommendation": f"Apply the rule outcome: {rule_choice}.", "customerUpdate": None}
    inputs = {"exceptionType": etype, "facts": facts, "options": options, "ruleChoice": rule_choice, "customerUpdateAllowed": allow_update}
    data, path, res = ai_run("A08", inputs, rules, threshold=AGENT_PACK.get("A08", {}).get("threshold", 0.6))
    if path == "AI":
        upd = data.get("customerUpdate") if allow_update else None
        utext = (upd["subject"] + " " + " ".join(upd["paragraphs"])) if upd else ""
        text = data["recommendation"] + " " + utext
        allowed = _nums(json.dumps([facts, options, rule_choice], default=str))
        probs = [f"number {n} not in the facts" for n in sorted(_nums(text) - allowed)]
        if rule_choice.split(":")[0].lower() not in data["recommendation"].lower():
            probs.append("recommendation does not name the rule choice")
        if upd and INTERNAL_RE.search(utext):
            probs.append(f"customer text names internal '{INTERNAL_RE.search(utext).group(0)}'")
        if probs:
            logging.warning("A08 output rejected: %s", probs)
            return rules()["recommendation"], None, "Rules fallback", res
        return data["recommendation"], upd, path, res
    return data["recommendation"], None, path, res


def agent_action(name, agent, inp, out, conf, case_id=None, wo_id=None, human=NO_HUMAN, ref=None, fc_id=None,
                 path=None, model=None, latency=None, citations=None, prompt_version=None):
    body = {"lam_name": name[:100], "lam_agent": agent, "lam_input": inp if isinstance(inp, str) else json.dumps(inp, indent=1, default=str, ensure_ascii=False),
            "lam_output": out, "lam_confidence": round(max(min(conf, 0.99), 0.3), 2), "lam_humandecision": human, "lam_regardingref": ref,
            "lam_path": AI_PATH.get(path), "lam_model": model, "lam_latencyms": latency, "lam_promptversion": prompt_version,
            "lam_citations": json.dumps(citations) if citations else None}
    if case_id:
        body["lam_incident@odata.bind"] = f"/incidents({case_id})"
    if wo_id:
        body["lam_workorder@odata.bind"] = f"/msdyn_workorders({wo_id})"
    if fc_id:
        body["lam_fieldchange@odata.bind"] = f"/lam_fieldchanges({fc_id})"
    return dv("POST", "lam_agentactions?$select=lam_agentactionid", {k: v for k, v in body.items() if v is not None})


FL_COLS = "msdyn_functionallocationid,msdyn_name,lam_code,lam_partnerid,lam_servingplant,_lam_account_value,_msdyn_parentfunctionallocation_value"
PROD_COLS = ("productid,productnumber,name,price,standardcost,lam_plants,lam_traderestriction,lam_spareeligible,lam_alternates,"
             "lam_lifecyclestatus,_lam_supersededby_value,_lam_fru_value,_defaultuomid_value")


def _fl(flt):
    r = _q(f"msdyn_functionallocations?$select={FL_COLS}&$filter={flt}&$top=1")
    return r[0] if r else None


def _price_item(pid, pl):
    r = _q(f"productpricelevels?$select=productpricelevelid,amount&$filter=_productid_value eq {pid} and _pricelevelid_value eq {pl}&$top=1")
    return r[0] if r else None


def _case_no():
    return f"SP-{_next_free('incidents', 'lam_caseid', 4001, 'SP-{}')}"


class SparesEmail:
    def __init__(self, eid):
        self.eid = eid
        self.findings, self.conf = [], 0.97
        self.contact = self.acct = self.shipto = self.asset = None
        self.lines, self.patch = [], {}
        self.ai, self.ai_path, self.ai_res = None, "Rules fallback", None

    def note(self, level, text, conf=0.0):
        self.findings.append(f"[{level}] {text}")
        self.conf -= conf

    # ---- reading
    def load(self):
        self.e = dv("GET", f"emails({self.eid})?$select=subject,description,createdon,statecode,lam_expectedclassification,_regardingobjectid_value")
        self.subject = self.e.get("subject") or ""
        self.body = _text(self.e.get("description"))
        self.text = self.subject + "\n" + self.body
        self.ref = (self.e.get("lam_expectedclassification") or "").split(":")[0] or self.subject[:40]
        p = _q(f"activityparties?$select=addressused,_partyid_value&$filter=_activityid_value eq {self.eid} and participationtypemask eq 1")
        self.addr = p[0].get("addressused") if p else None
        cols = "contactid,fullname,emailaddress1,lam_contactid,lam_authorizedsites,_parentcustomerid_value"
        if p and p[0].get("_partyid_value") and p[0].get("_partyid_value@Microsoft.Dynamics.CRM.lookuplogicalname") == "contact":
            self.contact = dv("GET", f"contacts({p[0]['_partyid_value']})?$select={cols}")
        elif self.addr:
            c = _q(f"contacts?$select={cols}&$filter=emailaddress1 eq '{_s(self.addr)}'&$top=1")
            self.contact = c[0] if c else None
        if self.contact:
            self.addr = self.addr or self.contact.get("emailaddress1")
            if self.contact.get("_parentcustomerid_value"):
                self.acct = dv("GET", f"accounts({self.contact['_parentcustomerid_value']})?$select=accountid,name,lam_mdmid,lam_tier,"
                                      "lam_creditstatus,lam_sapsoldto")
        who = self.contact["fullname"] if self.contact else (self.addr or "unknown sender")
        if self.acct:
            self.note("OK", f"Sender {who} <{self.addr}> -> contact {self.contact.get('lam_contactid')}, customer {self.acct['name']} "
                            f"({self.acct.get('lam_mdmid')}), {fv(self.acct, 'lam_tier') or 'Basic'} tier; authorised sites: "
                            f"{self.contact.get('lam_authorizedsites') or 'none'}")
        else:
            self.note("WARN", f"Sender {who} is not a known customer contact", 0.2)

    # ---- A04: the model reads the email; every value it returns is checked against the email text before use
    def understand(self):
        inputs = {"received": (self.e.get("createdon") or dt.date.today().isoformat())[:10], "subject": self.subject, "body": self.body[:12000]}
        data, self.ai_path, self.ai_res = ai_run("A04", inputs, lambda: None, threshold=AGENT_PACK.get("A04", {}).get("threshold", 0.6))
        r = self.ai_res
        if self.ai_path == "AI":
            self.ai = data
            self.note("AI", f"Email read by the Spares Intake model ({r.latency_ms} ms, confidence {r.confidence:.2f}): intent {data['intent']}, "
                            f"urgency {data['urgency']}, {len(data['lines'])} line(s)")
        elif self.ai_path == "Shadow" and r and r.ok:
            self.note("SHADOW", f"Model read (not used): intent {r.data['intent']}, lines " +
                      (", ".join(f"{ln['partNumber'] or ln['description']} x{ln['qty']}" for ln in r.data["lines"]) or "none"))
        elif r:
            self.note("WARN", f"Model not used ({r.error or f'confidence {r.confidence:.2f}'}): rules path")

    def _in_text(self, v):
        return bool(v) and str(v).lower() in self.text.lower()

    def _ai_date(self, v):
        try:
            return dt.date.fromisoformat(v).isoformat() if v else None
        except ValueError:
            return None

    def intent(self):
        a = self.ai
        t = self.text
        rule_change = re.search(r"order\s*(?:no\.?|number|#)?\s*(\d{6,10})", t, re.I) and re.search(r"\b(instead of|change|increase|additional|reduce|cancel)", t, re.I)
        if a:
            i = a["intent"]
            if rule_change and i not in ("Change", "Cancellation"):
                i = "Cancellation" if re.search(r"\bcancel", t, re.I) else "Change"
                self.note("WARN", f"Model said intent {a['intent']}; the email names an order and a change, so the rules' {i} is used")
                return i
            if i in ("Change", "Cancellation") and not self._in_text(a.get("orderRef")):
                i = "Order"
            if i in ("Order", "Expedite") and a["urgency"] == "Machine Down":
                return "Machine Down"
            if i == "Order" and a["urgency"] == "Expedite":
                return "Expedite"
            if i != "Other":
                return i
        if rule_change:
            return "Cancellation" if re.search(r"\bcancel", t, re.I) else "Change"
        if "?" in t and not PART_RE.search(t) and re.search(r"\b(which|what|compatible|fits?)\b", t, re.I):
            return "Technical Question"
        if re.search(r"machine\s*down", t, re.I):
            return "Machine Down"
        if re.search(r"\b(expedite|urgent)\b", t, re.I):
            return "Expedite"
        return "Order"

    def parse_lines(self):
        if self.ai:
            out, seen = [], set()
            for ln in self.ai["lines"]:
                pn = ln.get("partNumber")
                if pn and PART_RE.fullmatch(pn) and self._in_text(pn) and pn not in seen:
                    seen.add(pn)
                    out.append({"part": pn, "qty": ln["qty"] if (ln.get("qty") or 0) > 0 else None,
                                "need": self._ai_date(ln.get("needDate")), "source": (ln.get("sourceText") or pn)[:160]})
            if out or not PART_RE.search(self.body):
                return out
        seen, out = set(), []
        for raw in self.body.splitlines():
            for m in PART_RE.finditer(raw):
                pn = m.group(1)
                if pn in seen:
                    continue
                seen.add(pn)
                rest = raw[m.end():]
                q = (re.search(r"(?:\bx\s*|qty[:\s]*|quantity[:\s]*|\|\s*)(\d{1,4})\b(?!-)", rest, re.I)
                     or re.search(r"(\d{1,4})\s*(?:pcs|pieces|units|ea)\b", raw, re.I))
                need = DATE_RE.search(rest)
                out.append({"part": pn, "qty": int(q.group(1)) if q else None, "need": need.group(1) if need else None,
                            "source": raw.strip()[:160]})
        return out

    def need_date(self):
        if self.ai and self._ai_date(self.ai.get("needDate")):
            return self._ai_date(self.ai["needDate"])
        m = re.search(r"(?:need(?:ed)?|deliver\w*|by)\D{0,25}(20\d\d-\d\d-\d\d)", self.body, re.I)
        return m.group(1) if m else None

    def find_shipto(self):
        t = self.text
        rows_ = [[c.strip() for c in ln.split("|")] for ln in self.body.splitlines() if ln.count("|") >= 2]
        for hdr, row in zip(rows_, rows_[1:]):
            idx = next((i for i, c in enumerate(hdr) if re.fullmatch(r"ship[- ]?to(?: partner)?", c, re.I)), None)
            if idx is not None and idx < len(row) and re.fullmatch(r"\d{3,6}", row[idx]):
                fl = _fl(f"lam_partnerid eq '{row[idx]}'")
                if fl:
                    self.note("OK", f"Ship-to {row[idx]} from the PO table -> {fl['msdyn_name']}")
                    return fl
        sp = (self.ai or {}).get("shipToPartnerId")
        m = re.search(r"(\d{3,6})", sp) if sp and re.fullmatch(r"\d{3,6}", sp) and self._in_text(sp) else None
        m = m or re.search(r"ship[- ]?to(?:\s+partner)?\s*[:#|]?\s*(\d{3,6})\b", t, re.I)
        if m:
            fl = _fl(f"lam_partnerid eq '{_s(m.group(1))}'")
            if fl:
                self.note("OK", f"Ship-to {m.group(1)} stated -> {fl['msdyn_name']}")
                return fl
            self.note("WARN", f"Ship-to {m.group(1)} is not a known partner record", 0.2)
        if self.asset and self.asset.get("_msdyn_functionallocation_value"):
            fl = _fl(f"msdyn_functionallocationid eq {self.asset['_msdyn_functionallocation_value']}")
            if fl:
                self.note("OK", f"Ship-to from equipment {self.asset['lam_equipmentid']} install location -> {fl['msdyn_name']}")
                return fl
        fc = (self.ai or {}).get("fabCode")
        m = re.search(r"(\d+[a-z]?)", fc, re.I) if fc and re.fullmatch(r"\d+[a-z]?", fc, re.I) and self._in_text(fc) else None
        m = m or re.search(r"\bfab\s*(\d+[a-z]?)\b", t, re.I)
        if m:
            site = _fl(f"lam_code eq 'FAB-{_s(m.group(1).upper())}'")
            if site:
                docks = _q(f"msdyn_functionallocations?$select={FL_COLS}&$filter=_msdyn_parentfunctionallocation_value eq "
                           f"{site['msdyn_functionallocationid']}")
                if docks:
                    used = {}
                    if self.acct:
                        for o in _q(f"salesorders?$select=_lam_shipto_value&$filter=_customerid_value eq {self.acct['accountid']} "
                                    "and _lam_shipto_value ne null&$orderby=createdon desc&$top=20"):
                            used.setdefault(o["_lam_shipto_value"], len(used))
                    fl = sorted(docks, key=lambda d: used.get(d["msdyn_functionallocationid"], 99))[0]
                    self.note("OK", f"'{site['msdyn_name']}' mentioned -> ship-to {fl['lam_partnerid']} ({fl['msdyn_name']}), "
                                    f"the {site['msdyn_name']} ship-to used most recently by this customer", 0.04)
                    return fl
        return None

    def find_asset(self):
        eq = (self.ai or {}).get("equipmentId")
        m = re.search(r"(\d{5,6})", eq) if eq and re.fullmatch(r"\d{5,6}", eq) and self._in_text(eq) else None
        m = m or re.search(r"(?:equipment|tool)\s*(?:id\s*)?[:#]?\s*(\d{5,6})\b", self.text, re.I)
        if not m:
            return None
        a = _q(f"msdyn_customerassets?$select={ASSET_COLS},lam_installedupgrades&$filter=lam_equipmentid eq '{m.group(1)}'&$top=1")
        if a:
            a = a[0]
            self.note("OK", f"Equipment {m.group(1)} -> {a['msdyn_name']} (config {a.get('lam_configasmaintained') or '?'}, "
                            f"upgrades {a.get('lam_installedupgrades') or 'none'})")
            return a
        self.note("WARN", f"Equipment {m.group(1)} not found in the installed base", 0.1)
        return None

    def described_part(self):
        """No part number given: resolve the description against the tool's configuration (Teamcenter as-maintained BOM)."""
        d = next((ln for ln in (self.ai or {}).get("lines", []) if not ln.get("partNumber") and ln.get("description")), None)
        dm = re.search("(" + re.escape(d["description"].strip()) + ")", self.body, re.I) if d and len(d["description"].strip()) > 3 else None
        m = dm or re.search(r"\b(edge ring|cover ring|chamber liner|liner|turbo pump|electrostatic chuck|quartz window)\b", self.body, re.I)
        if not m:
            return []
        q = (re.search(r"(\d+)", str(d["qty"])) if dm and (d.get("qty") or 0) > 0 else None) \
            or re.search(r"(\d{1,4})\s+(?:of|pcs|pieces|units|x)\b", self.body, re.I)
        cands = _q(f"products?$select={PROD_COLS}&$filter=contains(name,'{_s(m.group(1))}')")
        alts = set()
        for c in cands:
            alts.update(x.strip() for x in (c.get("lam_alternates") or "").split(";") if x.strip())
        phrase = re.compile(r"(?<!hot )\b" + re.escape(m.group(1)) + r"\b", re.I)
        primary = sorted([c for c in cands if not c.get("_lam_supersededby_value") and c["productnumber"] not in alts
                          and c.get("lam_spareeligible") is not False and phrase.search(c.get("name") or "")],
                         key=lambda c: c["productnumber"])
        if not primary:
            return []
        p = primary[0]
        cfg = (self.asset or {}).get("lam_configasmaintained") or "the installed configuration"
        self.note("OK", f"'{m.group(0)}' on {('equipment ' + self.asset['lam_equipmentid']) if self.asset else 'the tool'} ({cfg}) -> "
                        f"{p['productnumber']} {p['name']} (current revision; alternates {', '.join(sorted(alts)) or 'none'})", 0.1)
        return [{"part": p["productnumber"], "qty": int(q.group(1)) if q else 1, "need": None, "source": m.group(0), "described": True}]

    def resolve_part(self, ln):
        pr = _q(f"products?$select={PROD_COLS}&$filter=productnumber eq '{_s(ln['part'])}'&$top=1")
        if not pr:
            self.note("EXCEPTION", f"{ln['part']}: not a Lam part number", 0.3)
            return None
        p = pr[0]
        if p.get("_lam_supersededby_value"):
            s = dv("GET", f"products({p['_lam_supersededby_value']})?$select={PROD_COLS}")
            self.note("OK", f"{p['productnumber']} is superseded -> ordering successor {s['productnumber']} (Teamcenter; KB-2004)", 0.02)
            ln["requested"] = p["productnumber"]
            p = s
        if p.get("lam_spareeligible") is False:
            fru = dv("GET", f"products({p['_lam_fru_value']})?$select=productnumber").get("productnumber") if p.get("_lam_fru_value") else None
            self.note("EXCEPTION", f"{p['productnumber']} is not sold as a spare" + (f"; FRU {fru} offered instead" if fru else ""), 0.2)
            return None
        return p

    def entitlement(self, today):
        tier = fv(self.acct, "lam_tier") or "Basic"
        sf = [g for g in _agreements(self.acct["accountid"]) if g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"]]
        live = [g for g in sf if g.get("msdyn_systemstatus") == AGR_STATUS["Active"] and _d(g.get("msdyn_startdate")) and
                _d(g["msdyn_startdate"]) <= today <= _d(g.get("msdyn_enddate"))]
        if live:
            g = live[0]
            return g, f"Contract {g['lam_contractnumber']}", SL_DAYS.get(tier, 5)
        why = "; ".join(f"{g['lam_contractnumber']} is {fv(g, 'msdyn_systemstatus') or '?'} ({g.get('msdyn_startdate', '')[:10]} to "
                        f"{g.get('msdyn_enddate', '')[:10]})" for g in sf) or "no spares contract"
        decision = {"customer": self.acct["name"], "eventDate": today.isoformat(), "coverage": "Default terms",
                    "sourceRecord": f"{tier} tier default terms",
                    "ruleApplied": "No active spares contract on the order date: the customer's tier default entitlement applies "
                                   "(delivery service level by tier, customer price).",
                    "entitlement": {"deliveryWithinDays": SL_DAYS.get(tier, 5), "priceBasis": "customer price"},
                    "alternativesConsidered": [{"record": f"contract {g['lam_contractnumber']}", "type": "Spares Forecast",
                                                "term": f"{g.get('msdyn_startdate', '')[:10]}..{g.get('msdyn_enddate', '')[:10]}",
                                                "notUsedBecause": f"status {fv(g, 'msdyn_systemstatus') or 'unknown'}, term excludes the order date"}
                                               for g in sf],
                    "reasonCodes": (["SPARES_CONTRACT_NOT_ACTIVE"] if sf else ["NO_SPARES_CONTRACT"]) + ["TIER_DEFAULT_APPLIED"]}
        text, path, res = explain_coverage(decision, "the customer service rep")
        self.note("AI" if path == "AI" else "OK", f"No active spares contract ({why}) -> DEFAULT entitlement, {tier} tier: delivery within "
                                                  f"{SL_DAYS.get(tier, 5)} days at customer price. Entitlement agent ({path}): {text}")
        agent_action(f"Entitlement: {self.ref} -> default terms", AGENT_ENTITLEMENT, decision, text, 0.95, human=None, ref=self.ref,
                     **ai_audit(path, res))
        return None, f"DEFAULT ({tier})", SL_DAYS.get(tier, 5)

    def sender_scope(self):
        if not (self.contact and self.acct):
            return "sender is not a known customer contact"
        if self.shipto and self.shipto.get("_lam_account_value") and self.shipto["_lam_account_value"] != self.acct["accountid"]:
            owner = dv("GET", f"accounts({self.shipto['_lam_account_value']})?$select=name")["name"]
            return f"ship-to {self.shipto['lam_partnerid']} belongs to {owner}, not the sender's company {self.acct['name']}"
        return None

    def signature(self, lines):
        return f"{self.acct['lam_mdmid']}|{self.shipto['lam_partnerid'] if self.shipto else '-'}|" + \
            ";".join(sorted(f"{ln['part']}x{ln['qty']}" for ln in lines))

    # ---- outcomes
    def close_email(self, case_id, intent, extra=None):
        body = {"lam_requesttype": REQTYPE.get(intent), f"{regarding_nav('email', 'incident')}@odata.bind": f"/incidents({case_id})",
                "lam_sitesmentioned": ", ".join(x for x in [self.shipto and f"Ship-to {self.shipto['lam_partnerid']} ({self.shipto['msdyn_name']})",
                                                            self.asset and f"Equipment {self.asset['lam_equipmentid']}"] if x)[:200] or None}
        body.update(extra or {})
        dv("PATCH", f"emails({self.eid})", body)
        dv("PATCH", f"emails({self.eid})", {"statecode": 1, "statuscode": 4})

    def new_case(self, title, ctype, intent, urgency, sig="", status=None):
        cno = _case_no()
        body = {"title": title[:200], "lam_caseid": cno, "ticketnumber": cno, "caseorigincode": 2, "lam_casetype": CASETYPE[ctype], "lam_intent": intent,
                "lam_urgency": URG[urgency], "prioritycode": 1 if urgency == "Machine Down" else 2,
                "description": f"{SPARES_SIG} from email '{self.subject}' ({self.addr}).\n" + (f"Demand signature: {sig}\n" if sig else "")
                               + "\n".join(self.findings)}
        if self.acct:
            body["customerid_account@odata.bind"] = f"/accounts({self.acct['accountid']})"
        else:
            body["customerid_account@odata.bind"] = f"/accounts({self._fallback_account()})"
        if self.contact:
            body["primarycontactid@odata.bind"] = f"/contacts({self.contact['contactid']})"
        if self.shipto:
            body[f"{nav_of('incident', 'msdyn_functionallocation')}@odata.bind"] = f"/msdyn_functionallocations({self.shipto['msdyn_functionallocationid']})"
        if self.asset:
            body["lam_asset@odata.bind"] = f"/msdyn_customerassets({self.asset['msdyn_customerassetid']})"
        r = dv("POST", "incidents?$select=incidentid,ticketnumber,lam_caseid", body)
        if status:
            dv("PATCH", f"incidents({r['incidentid']})", {"statuscode": CASE_STATUS[status]})
        return r

    def _fallback_account(self):
        return _q("accounts?$select=accountid&$filter=lam_mdmid eq '100245'&$top=1")[0]["accountid"]

    def finish(self, case, intent, outcome, agent=AGENT_SPARES, human=NO_HUMAN, extra_email=None):
        self.close_email(case["incidentid"], intent, extra_email)
        agent_action(f"Spares Intake: {self.ref} -> {outcome.split(':')[0]}", agent,
                     {"email": self.ref, "subject": self.subject, "from": self.addr, "intent": intent,
                      "lines": self.lines, "body": self.body[:3000]},
                     f"{outcome}\n" + "\n".join(self.findings), self.conf, case_id=case["incidentid"], human=human,
                     ref=f"{self.ref} / case {case.get('lam_caseid') or case.get('ticketnumber')}", **ai_audit(self.ai_path, self.ai_res))
        audit_log("Spares Intake Agent", "ProcessEmail", {"lam_incident": ("incidents", case["incidentid"]), "lam_regardingid": ("email", self.eid)},
                  {"email": self.ref, "subject": self.subject, "from": self.addr},
                  {"intent": intent, "outcome": outcome, "confidence": round(self.conf, 2), "findings": self.findings},
                  f"{self.ref}: {outcome}")
        return {"email": self.ref, "intent": intent, "case": case.get("lam_caseid"), "outcome": outcome}

    def run(self):
        self.load()
        if self.e.get("statecode") != 0:
            return {"email": self.ref, "outcome": "already processed"}
        today = dt.date.today()
        self.understand()
        intent = self.intent()
        self.note("OK", f"Intent: {intent}")
        self.asset = self.find_asset()
        if intent in ("Change", "Cancellation"):
            return self.order_change(intent)
        if intent == "Technical Question":
            return self.answer_question()
        self.lines = self.parse_lines() or self.described_part()
        self.shipto = self.find_shipto()
        for ln in self.lines:
            ln["qty"] = ln["qty"] or 1
            self.note("OK", f"Line: {ln['part']} x{ln['qty']}" + (f" need {ln['need']}" if ln.get("need") else "") + f" (from: {ln['source'][:80]})")
        urgency = "Machine Down" if intent == "Machine Down" else ("Expedite" if intent == "Expedite" else "Standard")
        if self.acct and self.lines:
            sig = self.signature(self.lines)
            # contains() is a prefix match (EM-01's demand is a prefix of desk SP-4002's), so require the exact signature line
            dup = [d for d in _q(f"incidents?$select=incidentid,lam_caseid,ticketnumber,title,description&$filter=statecode eq 0 and "
                                 f"contains(description,'Demand signature: {_s(sig)}')")
                   if f"Demand signature: {sig}\n" in (d.get("description") or "") + "\n"][:1]
            if dup:
                d = dup[0]
                self.note("DUPLICATE", f"Same customer, ship-to, parts and quantities as open case {d['lam_caseid']} ('{d['title']}'): "
                                       "linked to that case, no second demand created")
                dv("POST", "annotations", {"subject": f"Duplicate email linked: {self.subject}"[:200],
                                           "notetext": f"{self.ref} from {self.addr} carries the same demand ({sig}); no new order.",
                                           "objectid_incident@odata.bind": f"/incidents({d['incidentid']})"})
                return self.finish(d, intent, f"Duplicate of case {d['lam_caseid']}: no new demand")
        scope = self.sender_scope()
        if scope:
            self.note("EXCEPTION", f"Sender scope: {scope}", 0.3)
            case = self.new_case(f"Spares request held - sender scope ({self.contact['fullname'] if self.contact else self.addr})",
                                 "Spares Order", "Order (sender scope)", urgency, status="On Hold")
            facts = {"case": case["lam_caseid"], "sender": self.contact["fullname"] if self.contact else self.addr, "senderCompany": (self.acct or {}).get("name"),
                     "authorisedSites": (self.contact or {}).get("lam_authorizedsites") or "none", "finding": scope, "email": self.ref,
                     "lines": [f"{ln['part']} x{ln['qty']}" for ln in self.lines]}
            opts = [{"option": "Hold", "detail": "no order until the account team confirms the sender may order for this ship-to"},
                    {"option": "Ask the sender for a ship-to they are authorised for", "detail": "customer clarification"},
                    {"option": "Process the order", "detail": "not allowed by the sender-scope rule"}]
            rec, _, xpath, xres = resolve_exception("Sender Scope", facts, opts, "Hold")
            case_task(case["incidentid"], f"Sender scope: {self.subject}", TASK["Sender Scope"], "Customer Service lead",
                      f"{scope}.\nConfirm with the customer's account team before any order is placed. Email: {self.ref}."
                      f"\n\nRecommended next step (Exception Resolution agent, {xpath}): {rec}", hours=8, priority=2)
            agent_action(f"Exception Resolution: sender scope (case {case['lam_caseid']})", AGENT_EXCEPTION,
                         {"exceptionType": "Sender Scope", "facts": facts, "options": opts, "ruleChoice": "Hold"}, rec, 0.9,
                         case_id=case["incidentid"], human=None, ref=f"case {case['lam_caseid']}", **ai_audit(xpath, xres))
            return self.finish(case, intent, f"Held: sender scope - {scope}", human=None)
        resolved, unknown = [], []
        for ln in self.lines:
            p = self.resolve_part(ln)
            (resolved if p else unknown).append((ln, p))
        questions = []
        if not self.lines:
            questions.append({"field": "part number", "ask": "Could you tell us the Lam part number (or describe the part and the equipment ID it is for) and the quantity?",
                              "mustMention": [], "options": []})
        for ln, _ in unknown:
            questions.append({"field": "part number", "ask": f"We could not find part number {ln['part']}. Could you check the number, or describe the part and the equipment ID it is for?",
                              "mustMention": [ln["part"]], "options": []})
        if not self.shipto:
            sites = (self.contact or {}).get("lam_authorizedsites") or ""
            docks = []
            for s in [x.strip() for x in sites.split(";") if x.strip()]:
                site = _fl(f"msdyn_name eq '{_s(s)}'")
                if site:
                    docks += [f"{d['lam_partnerid']} ({d['msdyn_name']})" for d in _q(
                        f"msdyn_functionallocations?$select=lam_partnerid,msdyn_name&$filter=_msdyn_parentfunctionallocation_value eq {site['msdyn_functionallocationid']}")]
            questions.append({"field": "ship-to", "ask": (f"Which of your authorised ship-tos should we use for this order: {', '.join(docks[:-1]) + ' or ' + docks[-1] if len(docks) > 1 else docks[0]}?" if docks else "Which ship-to should we use for this order?"),
                              "mustMention": [d.split(" ")[0] for d in docks], "options": docks})
            self.note("EXCEPTION", "No ship-to stated", 0.2)
        if questions:
            case = self.new_case(f"Spares request - details needed ({self.contact['fullname'] if self.contact else self.addr})",
                                 "Spares Order", f"{intent} (incomplete)", urgency, status="Waiting for Details")
            intro = f"Thank you for your request '{self.subject}' (case {case['lam_caseid']}). Before we can place the order we need:"
            fixed = [intro, ""] + [f"{i + 1}. {q['ask']}" for i, q in enumerate(questions)] + \
                    ["", "Reply to this email and we will process the order straight away."]
            return self.clarify(case, intent, questions, fixed, f"RE: {self.subject} - details needed (case {case['lam_caseid']})")
        return self.place_order(intent, urgency, resolved, today)

    # ---- A05: rules decide the questions; the model writes the email; checks below decide whether its text is used
    COMMIT_RE = re.compile(r"(\$|\bUSD\b|\bEUR\b|\bprice|\bcost|\bdiscount|\bin stock\b|\bwe will (?:ship|deliver|send)|"
                           r"\bship(?:ped)? (?:by|on|within|today|tomorrow)\b|\bdeliver(?:ed|y)? (?:by|on|within)\b|\b20\d\d-\d\d-\d\d\b|"
                           r"\bwithin \d+ (?:business |working )?days\b)", re.I)

    def _clarify_problems(self, d, questions):
        text = "\n".join(d["paragraphs"])
        probs = [f"missing '{m}'" for q in questions for m in q["mustMention"] if m.lower() not in text.lower()]
        if len(d["questionsAsked"]) != len(questions):
            probs.append(f"{len(d['questionsAsked'])} questions asked, {len(questions)} required")
        probs += [f"question not in the email: '{x[:40]}'" for x in d["questionsAsked"] if x.strip().lower() not in text.lower()]
        hit = self.COMMIT_RE.search(text)
        if hit:
            probs.append(f"commitment '{hit.group(0)}'")
        if len(text.split()) > 170:
            probs.append(f"{len(text.split())} words")
        return probs

    def clarify(self, case, intent, questions, fixed, subject):
        name = self.contact["fullname"] if self.contact else "customer"
        inputs = {"contactName": name, "caseNumber": case["lam_caseid"], "customerSubject": self.subject,
                  "customerEmail": self.body[:1500], "questions": [{k: q[k] for k in ("field", "ask", "options")} for q in questions]}
        a4_path = self.ai_path
        data, path, res = ai_run("A05", inputs, lambda: None, threshold=AGENT_PACK.get("A05", {}).get("threshold", 0.6))
        if path == "AI":
            probs = self._clarify_problems(data, questions)
            if probs:
                self.note("WARN", f"Clarification text not used ({'; '.join(probs)}): standard wording sent")
                path = "Rules fallback"
        if path == "AI":
            body = [f"{data['greeting']}", ""] + [p for para in data["paragraphs"] for p in (para, "")]
            self.note("AI", f"Clarification email written by the model in {data['language']} ({res.latency_ms} ms): "
                            + " | ".join(data["questionsAsked"]))
        else:
            body = [f"Dear {name},", ""] + fixed + [""]
        body += ["Lam Research Spares (Clarification agent)"]
        draft_email(case["incidentid"], (self.contact or {}).get("contactid"), subject, body, "Clarification")
        sent = bool(DEMO_MAILTO and EMAIL_SEND == "auto" and _sender_id())
        self.note("ACTION", f"Clarification agent {'sent' if sent else 'drafted'} {len(questions)} question(s) "
                            f"{'to ' + DEMO_MAILTO + ' (demo routing for ' + str(self.addr) + ')' if sent else 'to ' + str(self.addr)}: "
                            + "; ".join(q["field"] for q in questions))
        self.note("OK", f"Email read by: {a4_path}; email written by: {path}")
        self.ai_path, self.ai_res = path, res
        return self.finish(case, intent, f"Waiting for details: {len(questions)} question(s) {'sent' if sent else 'drafted'}",
                           agent=AGENT_CLARIFY, human=None)

    def place_order(self, intent, urgency, resolved, today):
        agr, ent_text, days = self.entitlement(today)
        if urgency == "Machine Down":
            days = 1
            self.note("OK", "Machine down: priority High, next-day delivery, plant split allowed")
        sl_date = today + dt.timedelta(days=days)
        pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")[0]["pricelevelid"]
        po = re.search(r"\b(?:PO|purchase order)\b\s*(?:no\.?|number|#)?\s*[:#|]?\s*(\d{6,10}|[A-Z0-9]{1,4}-\d{3,10})\b", self.text, re.I)
        apo = (self.ai or {}).get("poNumber")
        if apo and self._in_text(apo) and len(apo) <= 20:
            po = re.match("(.*)", apo)
        details, exceptions, supers, total = [], [], [], 0.0
        for i, (ln, p) in enumerate(resolved):
            pli = _price_item(p["productid"], pl)
            price = float(pli["amount"]) if pli and pli.get("amount") else (float(p["price"]) if p.get("price") else None)
            need = _d(ln.get("need") or self.need_date())
            commit = max(sl_date, need) if need else sl_date
            src = "Contract" if agr else "Customer Price"
            sup = ln.get("requested")
            body = {"lineitemnumber": (i + 1) * 10, "quantity": ln["qty"], "ispriceoverridden": True, "priceperunit": price or 0,
                    "lam_pricesource": PSRC[src] if price else None, "lam_entitlementresult": ent_text[:100],
                    "lam_linestatus": LINE["Validated"] if price and not sup else LINE["Exception"], "lam_commitdate": commit.isoformat(),
                    "requestdeliveryby": need.isoformat() if need else None,
                    "lam_restriction": (f"Superseded {sup} - successor {p['productnumber']} pending approval" if sup else p.get("lam_traderestriction")),
                    "productid@odata.bind": f"/products({p['productid']})", "uomid@odata.bind": f"/uoms({p['_defaultuomid_value']})"}
            if agr:
                body["lam_agreement@odata.bind"] = f"/msdyn_agreements({agr['msdyn_agreementid']})"
            details.append({k: v for k, v in body.items() if v is not None})
            if sup:
                supers.append((i, ln, p))
                self.note("EXCEPTION", f"{sup} is superseded by {p['productnumber']}: successor and alternates shown for approval before ordering", 0.05)
            if price:
                total += price * ln["qty"]
                self.note("OK", f"{p['productnumber']} x{ln['qty']} at {price:,.0f} ({src}); commit {commit}"
                                + (f"; {p['lam_traderestriction']}: cleared for ship-to {self.shipto['lam_partnerid']}" if p.get("lam_traderestriction") else ""))
            else:
                exceptions.append((i, ln, p))
                self.note("EXCEPTION", f"SAP S/4HANA pricing: no customer or list price condition for {p['productnumber']} "
                                       f"(sold-to {self.acct.get('lam_sapsoldto') or self.acct.get('lam_mdmid')}); order cannot be created -> "
                                       "Lam pricing workflow", 0.15)
        cno = None
        sig = self.signature([ln for ln, _ in resolved])
        title = f"{'MACHINE DOWN - ' if urgency == 'Machine Down' else ''}Spares order: " + \
            ", ".join(f"{p['productnumber']} x{ln['qty']}" for ln, p in resolved) + f" to {self.shipto['lam_partnerid']}"
        case = self.new_case(title, "Spares Order", intent, urgency, sig, status="On Hold" if exceptions or supers else None)
        cno = case["lam_caseid"]
        so = {"name": f"Spares order (pending SAP) - case {cno}", "lam_ordertype": ORD_STANDARD, "lam_orderstatus": ORD_CREATED,
              "lam_channel": CHANNEL_EMAIL, "lam_urgency": URG[urgency], "lam_customerpo": po.group(1) if po else None,
              "description": f"{SPARES_SIG}: {self.ref} '{self.subject}'",
              "customerid_account@odata.bind": f"/accounts({self.acct['accountid']})", "pricelevelid@odata.bind": f"/pricelevels({pl})",
              "lam_case@odata.bind": f"/incidents({case['incidentid']})",
              "lam_shipto@odata.bind": f"/msdyn_functionallocations({self.shipto['msdyn_functionallocationid']})",
              "lam_buyer@odata.bind": f"/contacts({self.contact['contactid']})", "order_details": details}
        sid = dv("POST", "salesorders?$select=salesorderid", {k: v for k, v in so.items() if v is not None})["salesorderid"]
        for i, ln, p in supers:
            line = _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {sid} and lineitemnumber eq {(i + 1) * 10}")[0]
            alts = p.get("lam_alternates") or "none"
            pend = {"kind": "supersede", "inbox": True, "from": ln["requested"], "toNo": p["productnumber"], "alternates": alts,
                    "line": line["salesorderdetailid"], "orderId": sid}
            case_task(case["incidentid"], f"Superseded part: {ln['requested']} -> {p['productnumber']} (case {cno})", 520000011,
                      "Spares CSR", f"{ln['requested']} is superseded (Teamcenter; KB-2004). Successor {p['productnumber']} {p['name']}; "
                      f"approved alternates: {alts}. Approve the successor before the order is placed in SAP S/4HANA."
                      f"\n\nS4PENDING:{json.dumps(pend)}", hours=4, priority=2, detected="Spares Intake Agent")
            _hist(case["incidentid"], f"Superseded part {ln['requested']}: successor {p['productnumber']} (alternates {alts}) shown for approval; order held")
        if exceptions:
            for i, ln, p in exceptions:
                line = _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {sid} and lineitemnumber eq {(i + 1) * 10}")[0]
                facts = {"case": cno, "part": p["productnumber"], "description": p["name"], "qty": ln["qty"], "customer": self.acct["name"],
                         "tier": fv(self.acct, "lam_tier"), "urgency": urgency, "customerPrice": None, "listPrice": None,
                         "approvedAlternates": p.get("lam_alternates") or "none", "otherLinesOnOrder": len(resolved) - len(exceptions)}
                opts = [{"option": "Pricing workflow", "detail": "price request to the spares pricing analyst; the case resumes automatically when priced"},
                        {"option": "Offer an approved alternate", "detail": "only if an approved alternate with a price exists"},
                        {"option": "Release priced lines first", "detail": "split the order; needs customer agreement to a partial shipment"}]
                rec, _, xpath, xres = resolve_exception("Missing Price", facts, opts, "Pricing workflow")
                tid = case_task(case["incidentid"], f"Missing price: {p['productnumber']} x{ln['qty']} (case {cno})", TASK["Missing Price"],
                                "Spares pricing analyst", f"SAP S/4HANA pricing validation: no customer or list price condition for "
                                f"{p['productnumber']} {p['name']} (standard cost "
                                f"{float(p.get('standardcost') or 0):,.0f}). Sent to the Lam pricing workflow; the case resumes automatically."
                                f"\n\nRecommended next step (Exception Resolution agent, {xpath}): {rec}",
                                hours=4, priority=2)
                agent_action(f"Exception Resolution: missing price {p['productnumber']} (case {cno})", AGENT_EXCEPTION,
                             {"exceptionType": "Missing Price", "facts": facts, "options": opts, "ruleChoice": "Pricing workflow"}, rec, 0.9,
                             case_id=case["incidentid"], human=None, ref=f"case {cno}", **ai_audit(xpath, xres))
                new_log("Pricing Workflow", "PriceRequest", {"lam_incident": ("incidents", case["incidentid"])}, {
                    "caseId": cno, "material": p["productnumber"], "description": p["name"], "qty": ln["qty"],
                    "standardCost": float(p.get("standardcost") or 0), "soldTo": self.acct.get("lam_sapsoldto") or self.acct.get("lam_mdmid"),
                    "tier": fv(self.acct, "lam_tier"), "_d365": {"lineId": line["salesorderdetailid"], "taskId": tid, "productId": p["productid"],
                                                                 "priceLevelId": pl, "orderId": sid}},
                    state=f"Case {cno} on hold: price requested for {p['productnumber']}.")
                _hist(case["incidentid"], f"SAP S/4HANA pricing validation: no price condition for {p['productnumber']}. Exception raised: Missing Price on {p['productnumber']} x{ln['qty']} (typed task, owner Spares pricing analyst, "
                                          f"priority Normal, SLA 4h); price request sent to the Lam pricing workflow; order held before SAP creation")
            outcome = f"On hold: missing price ({', '.join(p['productnumber'] for _, _, p in exceptions)}) -> pricing workflow; case {cno}"
        elif supers:
            outcome = f"On hold: superseded part ({', '.join(ln['requested'] for _, ln, _ in supers)}) -> successor awaiting approval; case {cno}"
        else:
            new_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", case["incidentid"])},
                    state=f"Case {cno}: creating the SAP spares order.")
            outcome = f"Touchless: case {cno}, order {total:,.0f} USD sent to SAP"
        return self.finish(case, intent, outcome)

    # ---- A09: code filters the knowledge by access rule; the model answers from the allowed passages; code checks it
    MONEY_DATE_RE = re.compile(r"(\$\s?\d|\b(?:USD|EUR|JPY)\s?\d|\b20\d\d-\d\d-\d\d\b|\bwithin \d+ (?:business |working )?days\b|"
                               r"\bwe will (?:ship|deliver)\b)", re.I)
    PN_RE = re.compile(r"\b\d{3}-\d{5}-\d{3}\b")

    def ai_answer(self, case, arts):
        """Returns finish() result, or None to use the rules answer (paragraph copy)."""
        passages, meta = [], {}
        for a in arts:
            ver = (a.get("description") or "").split(" ")[1] if " " in (a.get("description") or "") else "v1"
            meta[a["lam_articleid"]] = (ver, a["title"])
            paras = [p.strip() for p in _text(a.get("content")).split("\n") if p.strip()]
            for n, t in enumerate(paras[1:] or paras, 2 if len(paras) > 1 else 1):
                passages.append({"id": f"{a['lam_articleid']}#p{n}", "text": t,
                                 "title": f"{a['title']} ({a['lam_articleid']} {ver}; applies to {a.get('lam_applicableconfig') or 'all configurations'})"})
        asset = {"equipmentId": self.asset["lam_equipmentid"], "model": self.asset.get("msdyn_name") or "",
                 "configAsMaintained": self.asset.get("lam_configasmaintained") or "",
                 "installedUpgrades": self.asset.get("lam_installedupgrades") or "None"} if self.asset else None
        name = self.contact["fullname"] if self.contact else "customer"
        inputs = {"contactName": name, "caseNumber": case["lam_caseid"], "customerSubject": self.subject,
                  "customerEmail": self.body[:2000], "asset": asset}
        a4_path = self.ai_path
        data, path, res = ai_run("A09", inputs, lambda: None, threshold=AGENT_PACK.get("A09", {}).get("threshold", 0.6), context=passages)
        if path == "AI":
            text = "\n".join(data["paragraphs"] + [data["configNote"]])
            known = {p["id"] for p in passages}
            probs = [f"made-up part number {pn}" for pn in sorted(set(self.PN_RE.findall(text)) - set(self.PN_RE.findall(" ".join(p["text"] for p in passages))))]
            probs += [f"unknown source {m}" for m in sorted(set(re.findall(r"\[([A-Z]{2,4}-\d+#p\d+)\]", text)) - known)]
            if not data["needsExpert"] and not data["citations"]:
                probs.append("answer without a citation")
            hit = self.MONEY_DATE_RE.search(text)
            if hit:
                probs.append(f"commitment '{hit.group(0)}'")
            if len(text.split()) > 200:
                probs.append(f"{len(text.split())} words")
            if probs:
                self.note("WARN", f"Model answer not used ({'; '.join(probs)}): standard answer used")
                path = "Rules fallback"
        self.ai_path, self.ai_res = path, res
        if path != "AI":
            return None
        used = sorted({c.split("#")[0] for c in data["citations"]})
        self.note("OK", f"Knowledge allowed for this customer: {', '.join(meta)}; email read by: {a4_path}; answer written by: AI")
        if data["needsExpert"]:
            self.note("AI", f"Model found the allowed knowledge does not answer the question ({res.latency_ms} ms): routed to Product Support")
            case_task(case["incidentid"], f"Technical question: {self.subject}", TASK["Order Change"], "Product Support engineer",
                      f"The allowed knowledge ({', '.join(meta)}) does not answer this question.\n" +
                      "".join(f"- {c}\n" for c in data["caveats"]) + "\n" + self.body[:1500], hours=24)
            return self.finish(case, "Technical Question", "Routed to Product Support (allowed knowledge does not answer)",
                               agent=AGENT_RESOLUTION, human=None)

        def cite(m):
            kb = m.group(1).split("#")[0]
            return f"[{kb} {meta[kb][0]}]"
        paras = [re.sub(r"\[([A-Z]{2,4}-\d+#p\d+)\]", cite, p) for p in data["paragraphs"]]
        note = re.sub(r"\[([A-Z]{2,4}-\d+#p\d+)\]", cite, data["configNote"])
        lines = [data["greeting"], ""] + [x for p in paras for x in (p, "")] + ([note, ""] if note else [])
        lines += ["Sources:"] + [f"[{kb} {meta[kb][0]}] {meta[kb][1]}" for kb in used]
        lines += ["", "Lam Research Spares (Resolution agent - answer written from governed knowledge for review)"]
        draft_email(case["incidentid"], (self.contact or {}).get("contactid"), f"RE: {self.subject} (case {case['lam_caseid']})", lines, "Answer")
        refs = ", ".join(f"{kb} {meta[kb][0]}" for kb in used)
        dv("PATCH", f"incidents({case['incidentid']})", {"lam_escalation": f"Answered from {refs}"[:100]})
        self.note("AI", f"Answer written by the Resolution model in {data['language']} ({res.latency_ms} ms, confidence {res.confidence:.2f}) "
                        f"citing {', '.join(data['citations'])}; applies to the tool's configuration today: {'yes' if data['appliesToConfig'] else 'no'}")
        for c in data["caveats"]:
            self.note("INFO", f"For the rep: {c}")
        return self.finish(case, "Technical Question", f"Answered with citation {', '.join(used)}", agent=AGENT_RESOLUTION)

    def answer_question(self):
        words = [w for w in re.findall(r"[a-z]{4,}", self.text.lower()) if w not in STOP]
        arts, seen = [], set()
        for a in _q("knowledgearticles?$select=knowledgearticleid,title,content,lam_articleid,lam_accessrestriction,"
                    "_lam_restrictedaccount_value,description,lam_applicableconfig&$filter=lam_articleid ne null"):
            if a["lam_articleid"] in seen:
                continue
            seen.add(a["lam_articleid"])
            hay = (a.get("title", "") + " " + _text(a.get("content"))).lower()
            score = sum(1 for w in set(words) if w in hay)
            arts.append((score, a))
        arts.sort(key=lambda x: -x[0])
        acct_id = (self.acct or {}).get("accountid")
        allowed = []
        for score, a in arts:
            if score < 2:
                break
            acc = fv(a, "lam_accessrestriction")
            if acc == "Customer" and a.get("_lam_restrictedaccount_value") != acct_id:
                self.note("FILTERED", f"{a['lam_articleid']} matches but is restricted to another customer (not used)")
                continue
            if acc == "Export Control":
                self.note("FILTERED", f"{a['lam_articleid']} matches but is export-controlled (not used in a customer answer)")
                continue
            allowed.append(a)
        answer = allowed[0] if allowed else None
        case = self.new_case(f"Technical question: {self.subject}", "Service Request", "Technical Question", "Standard")
        if not answer:
            self.note("EXCEPTION", "No governed knowledge answers this question: routed to Product Support", 0.4)
            case_task(case["incidentid"], f"Technical question: {self.subject}", TASK["Order Change"], "Product Support engineer",
                      self.body[:1500], hours=24)
            return self.finish(case, "Technical Question", "Routed to Product Support (no governed answer)", agent=AGENT_RESOLUTION, human=None)
        done = self.ai_answer(case, allowed[:3])
        if done:
            return done
        ver = (answer.get("description") or "").split(" ")[1] if " " in (answer.get("description") or "") else "v1"
        cite = f"[{answer['lam_articleid']} {ver}] {answer['title']}"
        paras = [p.strip() for p in _text(answer.get("content")).split("\n") if p.strip()]
        lines = [f"Dear {self.contact['fullname'] if self.contact else 'customer'},", "", "Thank you for your question. "]
        lines += paras[:4]
        if self.asset:
            ups = self.asset.get("lam_installedupgrades") or "None"
            lines += ["", f"Your equipment {self.asset['lam_equipmentid']} ({self.asset.get('lam_configasmaintained')}) currently shows installed "
                          f"upgrades: {ups}." + (" The answer above applies once the RF upgrade is installed." if "RF" not in ups else "")]
        lines += ["", f"Source: {cite}", "", "Lam Research Spares (Resolution agent - answer drafted from governed knowledge for review)"]
        draft_email(case["incidentid"], (self.contact or {}).get("contactid"), f"RE: {self.subject} (case {case['lam_caseid']})", lines, "Answer")
        dv("PATCH", f"incidents({case['incidentid']})", {"lam_escalation": f"Answered from {cite}"})
        self.note("OK", f"Answered from {cite} (access: {fv(answer, 'lam_accessrestriction')}, account check passed)")
        return self.finish(case, "Technical Question", f"Answered with citation {answer['lam_articleid']}", agent=AGENT_RESOLUTION)

    def order_change(self, intent):
        """Scene 4.4: change email -> existing order / case -> impact -> Kinaxis supply check (shortage) -> revised commit."""
        a = self.ai or {}
        m = re.search(r"(\d{6,10})", a["orderRef"]) if self._in_text(a.get("orderRef")) else None
        m = m or re.search(r"order\s*(?:no\.?|number|#)?\s*(\d{6,10})", self.text, re.I)
        so = _q(f"salesorders?$select=salesorderid,name,lam_sapsoid,lam_urgency,_lam_case_value,_lam_shipto_value,_customerid_value"
                f"&$filter=lam_sapsoid eq '{m.group(1)}'&$top=1")
        if not so:
            self.note("EXCEPTION", f"Order {m.group(1)} not found", 0.4)
            self.lines = []
            return self.run_clarify_change(m.group(1), intent)
        so = so[0]
        lno = a.get("orderLine") if isinstance(a.get("orderLine"), int) and self._in_text(a["orderLine"]) else None
        lno = lno or int((re.search(r"line\s*(\d+)", self.text, re.I) or re.match("(10)", "10")).group(1))
        ln = _q(f"salesorderdetails?$select=salesorderdetailid,quantity,priceperunit,lam_commitdate,_productid_value&$filter=_salesorderid_value eq "
                f"{so['salesorderid']} and lineitemnumber eq {lno}")[0]
        prod = dv("GET", f"products({ln['_productid_value']})?$select=productnumber,name,lam_plants")
        qm = re.search(r"(?:need|want|increase to|change to|quantity to)\s+(\d{1,4})\s*(?:units?|pcs|pieces)?\b", self.body, re.I)
        aq = next((ln.get("qty") for ln in a.get("lines", []) if (ln.get("qty") or -1) >= 0 and self._in_text(ln["qty"])), None)
        new_qty = aq if aq is not None else (int(qm.group(1)) if qm else int(ln["quantity"]))
        need = self.need_date()
        old_qty = int(ln["quantity"])
        self.note("OK", f"Change on order {so['lam_sapsoid']} line {lno} ({prod['productnumber']} {prod['name']}): qty {old_qty} -> {new_qty}"
                        + (f", need date {need}" if need else ""))
        case_id = so.get("_lam_case_value")
        if case_id:
            case = dv("GET", f"incidents({case_id})?$select=incidentid,lam_caseid,ticketnumber,title")
            self.note("OK", f"Linked to the existing case {case['lam_caseid']} ('{case['title']}') - same thread, no new case")
        else:
            case = self.new_case(f"Order change {so['lam_sapsoid']} line {lno}", "Order Change", intent, "Standard")
        self.lines = [{"part": prod["productnumber"], "qty": new_qty, "need": need, "source": f"order {so['lam_sapsoid']} line {lno}"}]
        urgency = URG_NAME.get(so.get("lam_urgency"), "Standard")
        new_log("Kinaxis", "SupplyCheck", {"lam_incident": ("incidents", case["incidentid"])}, {
            "orderId": so["lam_sapsoid"], "line": lno, "material": prod["productnumber"], "currentQty": old_qty, "newQty": new_qty,
            "addQty": max(new_qty - old_qty, 0), "needDate": need, "urgency": urgency, "plants": prod.get("lam_plants"),
            "changeType": intent, "_d365": {"orderId": so["salesorderid"], "lineId": ln["salesorderdetailid"], "unitPrice": ln.get("priceperunit"),
                                            "shipTo": so.get("_lam_shipto_value"), "contactId": (self.contact or {}).get("contactid"),
                                            "email": self.ref, "subject": self.subject, "oldCommit": ln.get("lam_commitdate")}},
            state=f"Order change {so['lam_sapsoid']}/{lno}: checking supply in Kinaxis.")
        return self.finish(case, intent, f"Change linked to case {case['lam_caseid']}: impact sent to Kinaxis supply check")

    def run_clarify_change(self, order_no, intent):
        case = self.new_case(f"Order change - order {order_no} not found", "Order Change", intent, "Standard", status="Waiting for Details")
        q = [{"field": "order number", "ask": f"We could not find order {order_no}. Could you confirm the Lam order number or your PO number?",
              "mustMention": [order_no], "options": []}]
        return self.clarify(case, intent, q, [q[0]["ask"]], f"RE: {self.subject} - order number")


def spares_intake(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    ids = [i.strip("{}").lower() for i in (req.get("emailIds") or [])]
    flt = "directioncode eq false and statecode eq 0 and startswith(lam_expectedclassification,'EM-')"
    rows = _q(f"emails?$select=activityid,createdon&$filter={flt}&$orderby=createdon asc")
    order = [r["activityid"] for r in rows]
    ids = [i for i in order if i in ids] + [i for i in ids if i not in order] if ids else order
    results = []
    with _spares_lock:
        for eid in ids:
            try:
                results.append(SparesEmail(eid).run())
            except Exception as e:
                logging.exception("spares email %s", eid)
                results.append({"email": eid, "outcome": f"failed: {e}"[:300]})
    kinds, labels = {}, {"touchless": "touchless", "on hold": "held for price", "duplicate": "duplicate", "held": "held (sender scope)",
                         "waiting": "clarification", "change": "order change", "answered": "answered", "routed": "routed to support",
                         "failed": "failed", "already": "already processed"}
    for r in results:
        k = next((v for p, v in labels.items() if r["outcome"].lower().startswith(p)), "other")
        kinds[k] = kinds.get(k, 0) + 1
    _done(log_id, f"Spares Intake: {len(results)} email(s) - " + ", ".join(f"{v} {k}" for k, v in kinds.items()) + ". "
          + " | ".join(f"{r['email']}: {r['outcome']}" for r in results), {"results": results})


# ---- SAP spares order (4.1)
def build_sap_createsparesorder(log):
    cid = log["_lam_incident_value"]
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,lam_urgency")
    so = _q(f"salesorders?$select=salesorderid,lam_customerpo,_lam_shipto_value,_customerid_value,_lam_buyer_value&$filter=_lam_case_value eq {cid} "
            f"and startswith(description,'{SPARES_SIG}')&$orderby=createdon desc&$top=1")[0]
    a = dv("GET", f"accounts({so['_customerid_value']})?$select=lam_sapsoldto,lam_mdmid")
    ship = dv("GET", f"msdyn_functionallocations({so['_lam_shipto_value']})?$select=lam_partnerid")
    items, ids = [], []
    for ln in _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber,quantity,priceperunit,lam_commitdate,lam_linestatus,_productid_value"
                 f"&$filter=_salesorderid_value eq {so['salesorderid']}&$orderby=lineitemnumber"):
        if ln.get("lam_linestatus") == LINE["Exception"]:
            raise RuntimeError(f"line {ln['lineitemnumber']} still has a price exception")
        p = dv("GET", f"products({ln['_productid_value']})?$select=productnumber,lam_plants")
        items.append({"item": ln["lineitemnumber"], "material": p["productnumber"], "qty": int(ln["quantity"]), "netPrice": ln["priceperunit"],
                      "commitDate": ln.get("lam_commitdate"), "plants": p.get("lam_plants") or "4100"})
        ids.append(ln["salesorderdetailid"])
    return {"caseId": c["lam_caseid"], "orderType": "ZSPR spares", "soldTo": a.get("lam_sapsoldto") or a.get("lam_mdmid"),
            "shipTo": ship.get("lam_partnerid"), "poNumber": so.get("lam_customerpo"), "urgency": URG_NAME.get(c.get("lam_urgency"), "Standard"),
            "items": items, "_d365": {"orderId": so["salesorderid"], "lineIds": ids, "buyerId": so.get("_lam_buyer_value"),
                                      "shipToId": so["_lam_shipto_value"]}}


def mock_sap_createsparesorder(req, fx):
    today = dt.date.today()
    so = f"{stable_num(req['caseId'], req.get('poNumber'), digits=5) + 8100000:07d}"
    out = []
    for it in req["items"]:
        plants = [p.strip() for p in str(it.get("plants") or "4100").split(";") if p.strip()]
        commit = _d(it.get("commitDate")) or today + dt.timedelta(days=3)
        if req.get("urgency") == "Machine Down" and it["qty"] > 1 and len(plants) > 1:
            sched = [{"plant": plants[0], "qty": 1, "shipDate": today.isoformat(), "deliveryDate": (today + dt.timedelta(days=1)).isoformat()},
                     {"plant": plants[1], "qty": it["qty"] - 1, "shipDate": today.isoformat(), "deliveryDate": (today + dt.timedelta(days=2)).isoformat()}]
        else:
            p = "4100" if "4100" in plants else plants[0]
            sched = [{"plant": p, "qty": it["qty"], "shipDate": max(today, commit - dt.timedelta(days=1)).isoformat(), "deliveryDate": commit.isoformat()}]
        out.append({"SalesOrderItem": f"{it['item']:06d}", "Material": it["material"], "RequestedQuantity": it["qty"],
                    "ConfirmedDeliveryDate": max(s["deliveryDate"] for s in sched), "ScheduleLines": sched})
    return 201, {"SalesOrder": so, "SalesOrderType": "ZSPR", "SoldToParty": req.get("soldTo"), "ShipToParty": req.get("shipTo"),
                 "PurchaseOrderByCustomer": req.get("poNumber"), "OverallSDProcessStatus": "A", "to_Item": out}


def apply_sap_createsparesorder(log, req, res):
    d, so, cid = req["_d365"], res["SalesOrder"], log["_lam_incident_value"]
    today = dt.date.today()
    # re-runs (and resets that only unlink shipments) must not leave duplicate or orphaned {so}-* shipments behind
    for old in _q(f"lam_shipments?$select=lam_shipmentid&$filter=startswith(lam_name,'{so}-')"):
        try:
            dv("DELETE", f"lam_shipments({old['lam_shipmentid']})")
        except Exception as e:
            print(f"could not remove old shipment {old['lam_shipmentid']}: {e}")
    ships, commit, text = 0, None, []
    for it, lid in zip(res["to_Item"], d["lineIds"]):
        dv("PATCH", f"salesorderdetails({lid})", {"lam_linestatus": LINE["Ordered"], "lam_commitdate": it["ConfirmedDeliveryDate"]})
        commit = max(commit or it["ConfirmedDeliveryDate"], it["ConfirmedDeliveryDate"])
        for n, s in enumerate(it["ScheduleLines"]):
            dv("POST", "lam_shipments", {"lam_name": f"{so}-{int(it['SalesOrderItem'])}-{n + 1}", "lam_fromlocation": PLANTS.get(s["plant"], s["plant"]),
                                         "lam_shipdate": s["shipDate"], "lam_deliverydate": s["deliveryDate"], "lam_shipmentstatus": SHIP_PLANNED,
                                         "lam_salesorder@odata.bind": f"/salesorders({d['orderId']})", "lam_case@odata.bind": f"/incidents({cid})",
                                         "lam_shipto@odata.bind": f"/msdyn_functionallocations({d['shipToId']})"})
            ships += 1
            text.append(f"{it['Material']} x{s['qty']} from {PLANTS.get(s['plant'], s['plant'])}, delivery {s['deliveryDate']}")
    # release the order only once its lines and shipments are in place
    dv("PATCH", f"salesorders({d['orderId']})", {"lam_sapsoid": so, "name": f"Spares order {so} - case {req['caseId']}",
                                                 "lam_orderstatus": ORD_RELEASED, "lam_releaseddate": today.isoformat()})
    dv("PATCH", f"incidents({cid})", {"lam_sapsoid": so, "lam_commitdate": commit, "statuscode": CASE_STATUS["In Progress"]})
    buyer = dv("GET", f"contacts({d['buyerId']})?$select=fullname")["fullname"] if d.get("buyerId") else "buyer"
    draft_email(cid, d.get("buyerId"), f"Order acknowledgment - Lam order {so}" + (f" (your PO {req['poNumber']})" if req.get("poNumber") else ""),
                [f"Dear {buyer},", "", f"Your order is confirmed as Lam order {so} (case {req['caseId']}).", ""] + [f"- {t}" for t in text] +
                ["", f"Committed delivery: {commit}.", "Live status and tracking: MyLam > Orders.", "", "Lam Research Spares"], "Acknowledgment")
    return (f"SAP spares order {so} released (case {req['caseId']}); commit {commit}; {ships} shipment(s): " + "; ".join(text)
            + f". Acknowledgment drafted to {buyer}; MyLam status Confirmed.")[:400]


# ---- 4.2 pricing workflow: typed exception -> price -> automatic resume
def build_from_request(log):
    raise ValueError("this call is queued by the agent with its request")


def mock_pricing_pricerequest(req, fx):
    time.sleep(float(fx.get("delaySec", 12)))
    margin = float(fx.get("targetMargin", 0.40))
    price = round(float(req["standardCost"]) / (1 - margin) / 10) * 10
    return 200, {"priceRequestId": f"PRW-{stable_num(req['caseId'], req['material'], digits=5):05d}", "material": req["material"],
                 "approvedPrice": price, "currency": "USD", "validTo": (dt.date.today() + dt.timedelta(days=int(fx.get("validDays", 90)))).isoformat(),
                 "approvedBy": "Spares pricing analyst (synthetic)", "basis": f"Cost-plus, {int(margin * 100)}% target margin, APAC spares band"}


def apply_pricing_pricerequest(log, req, res):
    d, cid, price = req["_d365"], log["_lam_incident_value"], float(res["approvedPrice"])
    dv("PATCH", f"salesorderdetails({d['lineId']})", {"priceperunit": price, "lam_pricesource": PSRC["Pricing Workflow"],
                                                      "lam_linestatus": LINE["Validated"]})
    pli = _price_item(d["productId"], d["priceLevelId"])
    if pli:
        dv("PATCH", f"productpricelevels({pli['productpricelevelid']})", {"amount": price})
    dv("PATCH", f"products({d['productId']})", {"price": price})
    t = dv("GET", f"tasks({d['taskId']})?$select=createdon")
    opened = dt.datetime.fromisoformat(t["createdon"].replace("Z", "+00:00"))
    secs = int((dt.datetime.now(dt.timezone.utc) - opened).total_seconds())
    took = f"{secs // 60} min {secs % 60} s"
    dv("PATCH", f"tasks({d['taskId']})", {"lam_approvedprice": price, "lam_priceexpiry": res["validTo"],
                                          "lam_resolution": f"Pricing workflow {res['priceRequestId']}: {res['material']} at {price:,.0f} {res['currency']} "
                                                            f"valid to {res['validTo']} ({res['basis']}; {res['approvedBy']}). Exception open {took}; "
                                                            "case resumed automatically."})
    dv("PATCH", f"tasks({d['taskId']})", {"statecode": 1, "statuscode": 5})
    _hist(cid, f"Pricing workflow {res['priceRequestId']} returned {res['material']} at {price:,.0f} {res['currency']} (valid to {res['validTo']}); "
               f"price applied to the line; Missing Price exception closed after {took}")
    left = _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {d['orderId']} and lam_linestatus eq {LINE['Exception']}")
    if left:
        return f"Price {price:,.0f} applied to {res['material']}; {len(left)} line(s) still waiting for price."
    dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["In Progress"]})
    _hist(cid, "Case resumed automatically: no open exceptions; SAP S/4HANA order creation queued (no manual step other than the pricing decision)")
    new_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", cid)}, state=f"Case {req['caseId']} resumed: creating the SAP spares order.")
    return (f"Price {price:,.0f} USD for {res['material']} approved ({res['priceRequestId']}, valid to {res['validTo']}); exception open {took}. "
            f"Case {req['caseId']} resumed automatically and sent to SAP.")


# ---- 4.4-4.5 change -> supply check -> revised commit
def mock_kinaxis_supplycheck(req, fx):
    today = dt.date.today()
    add = int(req.get("addQty") or 0)
    if add <= 0:
        return 200, {"shortage": False, "message": "Change is within the existing supply commitment.", "options": []}
    nxt = today + dt.timedelta(days=int(fx.get("nextSupplyDays", 18)))
    opts = [{"option": "Lateral Sourcing", "from": "2100", "fromName": PLANTS["2100"], "qty": add,
             "shipDate": (today + dt.timedelta(days=2)).isoformat(), "deliveryDate": (today + dt.timedelta(days=4)).isoformat(), "cost": 2400},
            {"option": "Faster Transport", "from": "1100", "fromName": PLANTS["1100"], "qty": add,
             "shipDate": (nxt - dt.timedelta(days=3)).isoformat(), "deliveryDate": (nxt - dt.timedelta(days=1)).isoformat(), "cost": 1800},
            {"option": "Allocation", "from": "4100", "fromName": PLANTS["4100"], "qty": add,
             "shipDate": nxt.isoformat(), "deliveryDate": (nxt + dt.timedelta(days=1)).isoformat(), "cost": 0}]
    best = opts[0] if req.get("urgency") == "Machine Down" else min(opts, key=lambda o: (o["deliveryDate"] > (req.get("needDate") or "9"), o["cost"]))
    return 200, {"shortage": True, "material": req["material"], "shortQty": add,
                 "available": {"4100": 0, "1100": 0, "2100": add}, "nextSupplyDate": nxt.isoformat(), "options": opts,
                 "recommended": best["option"], "planRef": f"KX-SC-{stable_num(req['orderId'], req['newQty'], digits=5):05d}"}


def apply_kinaxis_supplycheck(log, req, res):
    d, cid = req["_d365"], log["_lam_incident_value"]
    order, lno, add = req["orderId"], req["line"], int(req.get("addQty") or 0)
    if not res.get("shortage"):
        dv("PATCH", f"salesorderdetails({d['lineId']})", {"quantity": req["newQty"]})
        case_task(cid, f"Order change {order} line {lno} ({req['currentQty']} -> {req['newQty']})", TASK["Order Change"], "Order administrator",
                  "Within the existing commitment.", resolved="Applied; no delivery impact.",
                  extra={"lam_changetype": CANCEL if req.get("changeType") == "Cancellation" else CHANGE, "lam_orderline": str(lno),
                         "lam_impact": "No impact on delivery", "lam_fees": FEES_WAIVED, "lam_approval": AUTO_APPROVED})
        return f"Order {order} line {lno} changed to {req['newQty']}; no supply impact."
    best = next(o for o in res["options"] if o["option"] == res["recommended"])
    mdown = req.get("urgency") == "Machine Down"
    price = float(d.get("unitPrice") or 0)
    impact = (f"Qty {req['currentQty']} -> {req['newQty']} (+{add}, +{price * add:,.0f} USD). Shortage {res['shortQty']} at 4100 / Livermore; "
              f"next supply {res['nextSupplyDate']}. {best['option']} from {best['fromName']}: delivery {best['deliveryDate']} "
              f"(need {req.get('needDate') or 'n/a'}), expedite cost {best['cost']:,.0f} USD " + ("waived (machine down)." if mdown else "charged."))
    buyer = dv("GET", f"contacts({d['contactId']})?$select=fullname")["fullname"] if d.get("contactId") else "customer"
    facts = {"order": order, "line": lno, "material": req["material"], "currentQty": req["currentQty"], "newQty": req["newQty"], "addQty": add,
             "alreadyShippedUnchanged": True, "needDate": req.get("needDate"), "urgency": req.get("urgency"), "shortQty": res["shortQty"],
             "nextSupplyDate": res["nextSupplyDate"], "expediteFeesWaived": mdown, "customerName": buyer,
             "customerSubject": d.get("subject"), "selected": {"option": best["option"], "shipDate": best["shipDate"],
                                                               "deliveryDate": best["deliveryDate"], "expediteCost": 0 if mdown else best["cost"]}}
    rec, upd, xpath, xres = resolve_exception("Supply Shortage", facts, res["options"], best["option"], allow_update=True)
    impact += f"\n\nRecommended next step (Exception Resolution agent, {xpath}): {rec}"
    case_task(cid, f"Order change {order} line {lno}: +{add} {req['material']} ({req.get('email')})", TASK["Order Change"], "Order administrator",
              impact, priority=2 if mdown else 1,
              resolved=f"Auto-approved under the machine-down policy; Kinaxis plan {res['planRef']}." if mdown else None,
              extra={"lam_changetype": CHANGE, "lam_orderline": str(lno), "lam_impact": impact[:200], "lam_fees": FEES_WAIVED if mdown else FEES_CHARGED,
                     "lam_approval": AUTO_APPROVED if mdown else None, "lam_needdate": req.get("needDate"),
                     "lam_supplycommitdate": res["nextSupplyDate"], "lam_expediteoption": EXPEDITE.get(best["option"]),
                     "lam_reviseddate": best["deliveryDate"], "lam_expeditecost": best["cost"]})
    dv("PATCH", f"salesorderdetails({d['lineId']})", {"quantity": req["newQty"], "lam_commitdate": best["deliveryDate"]})
    dv("POST", "lam_shipments", {"lam_name": f"{order}-{lno}-X{add}", "lam_fromlocation": best["fromName"], "lam_shipdate": best["shipDate"],
                                 "lam_deliverydate": best["deliveryDate"], "lam_shipmentstatus": SHIP_PLANNED,
                                 "lam_salesorder@odata.bind": f"/salesorders({d['orderId']})", "lam_case@odata.bind": f"/incidents({cid})",
                                 **({"lam_shipto@odata.bind": f"/msdyn_functionallocations({d['shipTo']})"} if d.get("shipTo") else {})})
    dv("PATCH", f"incidents({cid})", {"lam_commitdate": best["deliveryDate"]})
    if upd:
        draft_email(cid, d.get("contactId"), upd["subject"], [f"Dear {buyer},", ""] + [x for p in upd["paragraphs"] for x in (p, "")]
                    + ["Lam Research Spares (revised commit written by the Exception Resolution agent for review)"], "Revised commit")
    else:
        draft_email(cid, d.get("contactId"), f"RE: {d.get('subject')} - revised commit for order {order}",
                    [f"Dear {buyer},", "", f"We have changed order {order} line {lno} to {req['newQty']} x {req['material']}.",
                     f"The additional {add} unit(s) ship from {best['fromName']} on {best['shipDate']}, committed delivery {best['deliveryDate']}.",
                     "Expediting fees are waived for this machine-down order." if mdown else f"Expedite cost: {best['cost']:,.0f} USD.",
                     "The units already shipped are unchanged. Live status: MyLam > Orders.", "", "Lam Research Spares"], "Revised commit")
    agent_action(f"Exception Resolution: supply shortage order {order}/{lno}", AGENT_EXCEPTION,
                 {"exceptionType": "Supply Shortage", "facts": facts, "options": res["options"], "ruleChoice": best["option"]},
                 rec + (f"\nCustomer update drafted: {upd['subject']}" if upd else "\nCustomer update: standard template"), 0.9,
                 case_id=cid, human=None, ref=f"order {order}", **ai_audit(xpath, xres))
    return (f"Kinaxis: short {add} at 4100/Livermore (next supply {res['nextSupplyDate']}); {best['option']} from {best['fromName']} -> "
            f"revised commit {best['deliveryDate']}. Line {lno} now {req['newQty']}; order change task "
            + ("auto-approved, fees waived" if mdown else "awaiting approval") + "; revised commit drafted to the customer.")[:400]


MOCKS.update({"sap.createsparesorder": mock_sap_createsparesorder, "pricing.pricerequest": mock_pricing_pricerequest,
              "kinaxis.supplycheck": mock_kinaxis_supplycheck})
BUILDERS.update({"sap.createsparesorder": build_sap_createsparesorder, "pricing.pricerequest": build_from_request,
                 "kinaxis.supplycheck": build_from_request})
APPLY.update({"sap.createsparesorder": apply_sap_createsparesorder, "pricing.pricerequest": apply_pricing_pricerequest,
              "kinaxis.supplycheck": apply_kinaxis_supplycheck})


# ------------------------------------------------------------------ Act V: install and service the tool (Field Service agents)
# 5.1 micro-schedule from the published install procedure -> release into child WOs, bookings and a parts request.
# 5.2 EI alarm -> one case (dedupe) -> AI-proposed WO with a cited fix -> constraint-based scheduling (export, badge, cobot) -> debrief.
# 5.3 portal request with no coverage -> billable estimate + customer authorisation -> scope change over the limit -> approval.
# 5.5 warranty claim validated on WO actuals -> partial credit -> ComplianceQuest NCR (and EHS event).
FS_SIG = "Created by Field Service Agent"
AGENT_MICRO, AGENT_WOGEN, AGENT_TROUBLE, AGENT_KBDRAFT = 520000005, 520000006, 520000007, 520000008
HUMAN = {"None Required": 520000000, "Accepted": 520000001, "Modified": 520000002, "Rejected": 520000003}
ENT_ST = {"Covered": 520000000, "Not Covered": 520000001, "Review": 520000002, "Warranty": 520000003}
BILL = {"Entitled": 520000000, "Warranty": 520000001, "Billable": 520000002, "Mixed": 520000003}
SCHED = {"AI Draft": 520000000, "In Review": 520000001, "Released": 520000002, "Re-plan Proposed": 520000003}
WO_SYS = {"Unscheduled": 690970000, "Scheduled": 690970001, "In Progress": 690970002, "Completed": 690970003}
CLAIM_DECISION = {"Pending": 520000000, "Covered": 520000001, "Partially Covered": 520000002, "Not Covered": 520000003}
CLAIM_STATUS = {"Draft": 520000000, "Submitted": 520000001, "Decided": 520000002, "Closed": 520000003}
CASE_ALARM, CASE_SR, CASE_FIELDPARTS = 520000005, 520000003, 520000002
ORIGIN_IOT, KB_FROM_DEBRIEF, IB_PENDING, TOOL_UP, TASK_ENT_REVIEW = 700610000, 520000000, 520000000, 520000000, 520000005
SHIFT_HOURS = 10            # one 08:00-18:00 Taipei shift = 00:00-10:00 UTC
LABOR_RATE, CALLOUT_FEE = 350.0, 1500.0
EST_TRAVEL_H, EST_EXPENSES = 4.0, 2000.0
FTF = {"ENG-KM": 0.96, "ENG-AS": 0.93, "ENG-PN": 0.91, "ENG-JA": 0.88, "ENG-MK": 0.84, "ENG-AK": 0.90, "ENG-SK": 0.86, "LSP-01": 0.78}
EXPORT_REQ = {"Kiyo GX": "EC-2", "Flex HX": "EC-2", "Vantex DX": "EC-2", "Akara BX": "EC-2"}
PART_KG = {"853-55120-001": 32, "831-87374-086": 41, "P-10001": 38}
KIT_SUPPLY = {"716-98900-001": {"onHand": 0, "nextSupply": "2027-01-15", "plant": "4100", "reason": "kit shipped with the tool was damaged in transit"}}
KIT_SHORT_TOOLS = {"ZZT003"}   # equipment ids whose install has the damaged kit (5.1.E2, "Tool B"). Tool A (54645) has none. Also in provision/seed_ext/s5a.py.
PART_LIFE = {"716-23989-009": {"rated": 1200, "actual": 380, "unit": "RF-hours", "laborHours": 4}}
MODEL_RE = re.compile(r"(Kiyo GX|Flex HX|Vantex DX|Akara BX)", re.I)
STEP_RE = re.compile(r"Step\s+(\d+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*(\d+)\s*\|\s*([\d.]+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*(.+)")
STEP_DEPS = {5: [4], 6: [3], 7: [5, 6], 8: [7]}   # RF/software config only needs facilities; it can run while kits are short
PHASES = [("Move-in and facilities", (1, 2, 3)), ("Build and configure", (4, 5, 6)), ("Qualify and sign-off", (7, 8))]
CODE_WORDS = {"TMP": "turbo pump", "VIB": "vibration", "ESC": "electrostatic chuck", "HE": "helium", "RF": "rf generator"}
WO_COLS = ("msdyn_workorderid,msdyn_name,lam_moveindate,lam_procedureref,lam_partshortages,lam_schedulestatus,lam_billingbasis,lam_entitlementstatus,"
           "lam_costlimit,lam_customerauth,msdyn_workordersummary,msdyn_instructions,msdyn_timefrompromised,msdyn_datewindowend,msdyn_systemstatus,"
           "_msdyn_serviceaccount_value,_msdyn_billingaccount_value,_msdyn_customerasset_value,_msdyn_functionallocation_value,"
           "_msdyn_workordertype_value,_msdyn_primaryincidenttype_value,_msdyn_pricelist_value,_transactioncurrencyid_value,"
           "_msdyn_servicerequest_value,_msdyn_agreement_value,_lam_entitlement_value")
_fs_lock = threading.Lock()
_status_cache = {}


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _dtp(s):
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).replace(tzinfo=None)


def _bind(body, entity, attr, eset, rid):
    if rid:
        body[f"{nav_of(entity, attr)}@odata.bind"] = f"/{eset}({rid})"


def _priority(urgency=None):
    """Existing msdyn_priority record for a case urgency: Machine Down -> highest level, Expedite -> High, else Medium (never creates one)."""
    try:
        ps = _q("msdyn_priorities?$select=msdyn_priorityid,msdyn_name,msdyn_levelofimportance&$orderby=msdyn_levelofimportance desc")
    except Exception:
        return None
    if not ps:
        return None
    if urgency == "Machine Down":
        return ps[0]["msdyn_priorityid"]
    want = "High" if urgency == "Expedite" else "Medium"
    return next((p["msdyn_priorityid"] for p in ps if p.get("msdyn_name") == want), None)


def _usd(account=None):
    cur = None
    if account:
        cur = dv("GET", f"accounts({account})?$select=_transactioncurrencyid_value").get("_transactioncurrencyid_value")
    cur = cur or _q("transactioncurrencies?$select=transactioncurrencyid&$filter=isocurrencycode eq 'USD'&$top=1")[0]["transactioncurrencyid"]
    pls = _q(f"pricelevels?$select=pricelevelid,_transactioncurrencyid_value&$filter=startswith(name,'{PRICE_LIST}')")
    pl = next((p for p in pls if p["_transactioncurrencyid_value"] == cur), pls[0])
    return pl["_transactioncurrencyid_value"], pl["pricelevelid"]


def _bstatus(name):
    if name not in _status_cache:
        _status_cache[name] = _q(f"bookingstatuses?$select=bookingstatusid&$filter=name eq '{name}'&$top=1")[0]["bookingstatusid"]
    return _status_cache[name]


def _by_name(es, pk, name, create=None):
    r = _q(f"{es}?$select={pk}&$filter=msdyn_name eq '{_s(name)}'&$top=1")
    if r:
        return r[0][pk]
    return dv("POST", f"{es}?$select={pk}", {"msdyn_name": name, **(create or {})})[pk] if create is not None else None


def _wo(wid):
    return dv("GET", f"msdyn_workorders({wid})?$select={WO_COLS}")


def _asset(aid):
    return dv("GET", f"msdyn_customerassets({aid})?$select={ASSET_COLS}")


def _model(asset):
    m = MODEL_RE.search(asset.get("msdyn_name") or "")
    return m.group(1).title().replace("Gx", "GX").replace("Hx", "HX").replace("Dx", "DX").replace("Bx", "BX") if m else "Kiyo GX"


def _fab_of(fl_id):
    """Badge site for a dock / bay: the parent fab's name (e.g. 'Fab 1')."""
    f = dv("GET", f"msdyn_functionallocations({fl_id})?$select=msdyn_name,_msdyn_parentfunctionallocation_value")
    if f.get("_msdyn_parentfunctionallocation_value"):
        return fv(f, "_msdyn_parentfunctionallocation_value") or f["msdyn_name"]
    return f["msdyn_name"]


def _kb(article_id):
    r = _q(f"knowledgearticles?$select=knowledgearticleid,title,content,description,lam_articleid&$filter=lam_articleid eq '{_s(article_id)}'"
           "&$orderby=createdon desc&$top=1")
    return r[0] if r else None


def _kb_ver(a):
    p = (a.get("description") or "").split(" ")
    return p[1] if len(p) > 1 else "v1"


def coverage_at(asset, when):
    """Coverage on the date of the event (alarm time / request date): a contract listing the tool whose term contains the date,
    else the warranty. Returns (status, agreement, note)."""
    eq = asset.get("lam_equipmentid") or ""
    agrs = [g for g in _agreements(asset["_msdyn_account_value"]) if eq in (g.get("lam_coveredtools") or "").split()]
    agrs.sort(key=lambda g: g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"])
    for g in agrs:
        s, e = _d(g.get("msdyn_startdate")), _d(g.get("msdyn_enddate"))
        if g.get("msdyn_systemstatus") in (AGR_STATUS["Active"], AGR_STATUS["Estimate"]) and s and e and s <= when <= e:
            if g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"]:
                return "Covered", g, (f"spares contract {g.get('lam_contractnumber')} covers {eq} {s}..{e}, which includes {when}: "
                                      "machine-down break-fix entitlement (parts at contract price, Lam-funded labour); no service contract")
            return "Covered", g, (f"contract {g.get('lam_contractnumber')} ({fv(g, 'lam_contracttype') or 'service'}) covers {eq} "
                                  f"{s}..{e}, which includes {when}")
    install, wend = _d(asset.get("lam_installdate")), _d(asset.get("lam_warrantyend"))
    if install and wend and wend >= when:
        return "Warranty", None, f"under warranty to {wend}"
    notes = [f"warranty ended {wend}" if wend else "no warranty on record"]
    notes += [f"contract {g.get('lam_contractnumber')} {'expired ' + str(g.get('msdyn_enddate'))[:10] if _d(g.get('msdyn_enddate')) < when else 'starts ' + str(g.get('msdyn_startdate'))[:10]}"
              for g in agrs if _d(g.get("msdyn_enddate"))]
    return "Not Covered", None, f"no contract or warranty covers {eq} on {when}: " + "; ".join(notes)


# ---- A06: code decides coverage; the model only explains the decision (agents/A06-entitlement/BLUEPRINT.md)
AGENT_ENTITLEMENT, AGENT_EXCEPTION = 520000012, 520000013


def coverage_decision(asset, when):
    """coverage_at() plus the structured record of what was checked -> (status, agreement, note, decision)."""
    cov, agr, note = coverage_at(asset, when)
    eq = asset.get("lam_equipmentid") or ""
    alts, codes = [], []
    for g in _agreements(asset["_msdyn_account_value"]):
        if eq not in (g.get("lam_coveredtools") or "").split():
            continue
        s, e = _d(g.get("msdyn_startdate")), _d(g.get("msdyn_enddate"))
        rec = f"contract {g.get('lam_contractnumber')}"
        if agr and g.get("msdyn_agreementid") == agr.get("msdyn_agreementid"):
            codes.append("CONTRACT_TERM_INCLUDES_DATE")
            continue
        why = ("expired" if e and e < when else "not started" if s and s > when else
               f"status {fv(g, 'msdyn_systemstatus') or 'unknown'}")
        codes.append({"expired": "CONTRACT_EXPIRED", "not started": "CONTRACT_NOT_STARTED"}.get(why, "CONTRACT_NOT_ACTIVE"))
        alts.append({"record": rec, "type": fv(g, "lam_contracttype") or "service", "term": f"{s}..{e}", "notUsedBecause": why})
    install, wend = _d(asset.get("lam_installdate")), _d(asset.get("lam_warrantyend"))
    if cov == "Warranty":
        codes.append("WARRANTY_ACTIVE")
    elif wend:
        codes.append("WARRANTY_EXPIRED" if wend < when else "WARRANTY_NOT_APPLIED")
        if cov == "Not Covered" or wend >= when:
            alts.append({"record": f"warranty to {wend}", "type": "warranty", "term": f"{install}..{wend}",
                         "notUsedBecause": "ended before the event date" if wend < when else "contract takes precedence"})
    else:
        codes.append("NO_WARRANTY_ON_RECORD")
    if not any(c.startswith("CONTRACT") for c in codes):
        codes.append("NO_CONTRACT_LISTS_TOOL")
    src = (f"contract {agr.get('lam_contractnumber')}" if agr else f"warranty to {wend}" if cov == "Warranty" else "none")
    rule = {"Covered": "A contract listing the tool whose term contains the event date covers the work (service contracts before spares "
                       "contracts; a spares contract gives the machine-down break-fix entitlement).",
            "Warranty": "No contract covers the date; the factory warranty covers the work.",
            "Not Covered": "No contract or warranty covers the tool on the event date: the work is billable."}[cov]
    return cov, agr, note, {"equipment": eq, "model": _model(asset) if asset.get("msdyn_name") else "", "eventDate": when.isoformat(),
                            "coverage": cov, "sourceRecord": src, "ruleApplied": rule, "alternativesConsidered": alts, "reasonCodes": codes}


def explain_coverage(decision, audience="the service team"):
    """-> (explanation, path, res). The model writes 2 sentences from the decision; code checks it names the source record and adds no numbers."""
    def template():
        alt = "; ".join(f"{a['record']} {a['notUsedBecause']}" for a in decision["alternativesConsidered"])
        return {"explanation": f"{decision.get('equipment') or decision.get('customer')} is {decision['coverage']} on {decision['eventDate']}"
                               + (f" under {decision['sourceRecord']}." if decision["sourceRecord"] != "none" else ".")
                               + f" {decision['ruleApplied']}" + (f" Checked: {alt}." if alt else "")}
    data, path, res = ai_run("A06", {"decision": decision, "audience": audience}, template,
                             threshold=AGENT_PACK.get("A06", {}).get("threshold", 0.6))
    if path == "AI":
        text = data["explanation"]
        extra = sorted(_nums(text) - _nums(json.dumps(decision)))
        key = decision["sourceRecord"].split(" to ")[0] if decision["sourceRecord"] != "none" else None
        if extra or (key and key.lower() not in text.lower()) or data.get("coverage") != decision["coverage"]:
            logging.warning("A06 explanation rejected: numbers %s, source named %s", extra, bool(key and key.lower() in text.lower()))
            data, path = template(), "Rules fallback"
    return data["explanation"], path, res


def _resources():
    res = {r["bookableresourceid"]: {**r, "chars": set()} for r in
           _q("bookableresources?$select=bookableresourceid,name,lam_resourcekey,lam_location&$filter=lam_resourcekey ne null")}
    for c in _q("bookableresourcecharacteristics?$select=_resource_value,_characteristic_value"):
        r = res.get(c.get("_resource_value"))
        if r:
            r["chars"].add(fv(c, "_characteristic_value"))
    return {r["lam_resourcekey"]: r for r in res.values()}


def _busy(rid, start, end, ignore_wo=None):
    out = []
    for b in _q(f"bookableresourcebookings?$select=name,starttime,endtime,_msdyn_workorder_value,_bookingstatus_value"
                f"&$filter=_resource_value eq {rid} and starttime lt {_iso(end)} and endtime gt {_iso(start)}"):
        if fv(b, "_bookingstatus_value") not in ("Canceled", "Completed") and (not ignore_wo or b.get("_msdyn_workorder_value") not in ignore_wo):
            out.append(b)
    return out


def _book(name, rid, wid, start, end, status="Scheduled"):
    body = {"name": name, "starttime": _iso(start), "endtime": _iso(end), "duration": int((end - start).total_seconds() // 60),
            "Resource@odata.bind": f"/bookableresources({rid})", "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
            "BookingStatus@odata.bind": f"/bookingstatuses({_bstatus(status)})"}
    ex = _q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=name eq '{_s(name)}' and _msdyn_workorder_value eq {wid}&$top=1")
    if ex:
        dv("PATCH", f"bookableresourcebookings({ex[0]['bookableresourcebookingid']})", body)
        return ex[0]["bookableresourcebookingid"]
    return dv("POST", "bookableresourcebookings?$select=bookableresourcebookingid", body)["bookableresourcebookingid"]


def _latest_action(wid, agent):
    r = _q(f"lam_agentactions?$select=lam_agentactionid&$filter=_lam_workorder_value eq {wid} and lam_agent eq {agent}&$orderby=createdon desc&$top=1")
    return r[0]["lam_agentactionid"] if r else None


def _who(log):
    return fv(log, "_createdby_value") or "dispatcher"


def _decide_as(log, aid, body):
    """Record a human decision on an agent action as the signed-in user (the log's creator), so 'by' shows them, not the service account."""
    dec = next((k for k, v in globals().get("HUMAN", {}).items() if v == body.get("lam_humandecision")), "Decided")
    body = dict(body, lam_reviewnote=body.get("lam_reviewnote") or f"{dec} by {_who(log)} {dt.date.today()}"[:400])
    uid, as_ = (log or {}).get("_createdby_value"), globals().get("dv_as")
    if uid and as_:
        try:
            return as_(uid, "PATCH", f"lam_agentactions({aid})", body)
        except Exception as e:  # noqa: BLE001 - the user may not have write on agent actions; the note still names them
            logging.warning("decision as %s on %s failed, writing as the app user: %s", uid, aid, e)
    return dv("PATCH", f"lam_agentactions({aid})", body)


def _field_parts(w, parts, urgency, need, why):
    """Field parts request into the spares flow: a Field Parts case + D365 order on the tool's dock, then SAP CreateSparesOrder."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    old = _q(f"incidents?$select=incidentid,lam_caseid&$filter=lam_casetype eq {CASE_FIELDPARTS} and contains(description,'{FS_SIG}: field parts for WO {wo}')"
             "&$top=1")
    if old:
        return old[0]["lam_caseid"], False
    asset = _asset(w["_msdyn_customerasset_value"])
    dock = asset.get("_msdyn_functionallocation_value") or w.get("_msdyn_functionallocation_value")
    _, pl = _usd()
    cno = f"FP-{_next_free('incidents', 'lam_caseid', 5101, 'FP-{}')}"
    lines_txt = ", ".join(f"{p['productnumber']} x{q}" for p, q in parts)
    body = {"title": f"{'MACHINE DOWN - ' if urgency == 'Machine Down' else ''}Field parts for WO {wo}: {lines_txt}"[:200], "lam_caseid": cno, "ticketnumber": cno,
            "caseorigincode": 3, "lam_casetype": CASE_FIELDPARTS, "lam_intent": "Field parts request", "lam_urgency": URG[urgency],
            "prioritycode": 1 if urgency == "Machine Down" else 2, "description": f"{FS_SIG}: field parts for WO {wo}. {why}",
            "customerid_account@odata.bind": f"/accounts({asset['_msdyn_account_value']})",
            "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})",
            "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",  # case -> WO lookup (incident.lam_workorder)
            }
    _bind(body, "incident", "msdyn_functionallocation", "msdyn_functionallocations", dock)
    cid = dv("POST", "incidents?$select=incidentid", body)["incidentid"]
    details = []
    for i, (p, q) in enumerate(parts):
        pli = _price_item(p["productid"], pl)
        price = float(pli["amount"]) if pli and pli.get("amount") else float(p.get("price") or 0)
        details.append({"lineitemnumber": (i + 1) * 10, "quantity": q, "ispriceoverridden": True, "priceperunit": price,
                        "lam_pricesource": PSRC["Contract"] if w.get("lam_billingbasis") == BILL["Entitled"] else PSRC["List"],
                        "lam_linestatus": LINE["Validated"], "lam_commitdate": need, "requestdeliveryby": need,
                        "productid@odata.bind": f"/products({p['productid']})", "uomid@odata.bind": f"/uoms({p['_defaultuomid_value']})"})
    so = {"name": f"Field parts (pending SAP) - case {cno} / WO {wo}", "lam_ordertype": ORD_STANDARD, "lam_orderstatus": ORD_CREATED,
          "lam_urgency": URG[urgency], "description": f"{SPARES_SIG}: field parts for WO {wo} ({FS_SIG})",
          "customerid_account@odata.bind": f"/accounts({asset['_msdyn_account_value']})", "pricelevelid@odata.bind": f"/pricelevels({pl})",
          "lam_case@odata.bind": f"/incidents({cid})", "lam_shipto@odata.bind": f"/msdyn_functionallocations({dock})", "order_details": details}
    dv("POST", "salesorders?$select=salesorderid", so)
    new_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", cid), "lam_workorder": ("msdyn_workorders", wid)},
            state=f"Field parts case {cno} for WO {wo}: creating the SAP spares order ({urgency}).")
    return cno, True


# ---- 5.1 micro-schedule
def _steps(kb):
    out = []
    for ln in _text(kb.get("content")).splitlines():
        m = STEP_RE.search(ln)
        if m:
            n, title, skill, hc, hrs, parts, safety, qc = [x.strip() for x in m.groups()]
            pm = PART_RE.search(parts)
            qm = re.search(r"x\s*(\d+)", parts)
            out.append({"n": int(n), "title": title, "skill": skill, "headcount": int(hc), "hours": float(hrs),
                        "parts": None if parts.lower() == "none" else parts, "part": pm.group(1) if pm else None,
                        "qty": int(qm.group(1)) if qm else 1, "safety": None if safety.lower() == "none" else safety, "qc": qc})
    return out


def _steps_ai(kb, proc):
    """A10: the model reads the procedure (any layout) into a task graph; code validates it -> (steps, deps, path, res, note)."""
    text = _text(kb.get("content"))
    rules = _steps(kb)
    data, path, res = ai_run("A10", {"procedureId": proc}, lambda: None, threshold=AGENT_PACK.get("A10", {}).get("threshold", 0.6),
                             context=[{"id": proc, "title": kb.get("title") or proc, "text": text[:12000]}])
    if path != "AI":
        return rules, None, path, res, "procedure read by the rules parser"
    tasks, probs = data["tasks"], []
    ns = [t["n"] for t in tasks]
    if len(set(ns)) != len(ns):
        probs.append("duplicate step numbers")
    deps = {t["n"]: [d for d in t["dependsOn"]] for t in tasks}
    if any(d not in deps or d == n for n, ds in deps.items() for d in ds):
        probs.append("dependency on an unknown step")
    seen, stack = set(), set()

    def cyc(n):
        if n in stack:
            return True
        if n in seen:
            return False
        seen.add(n), stack.add(n)
        hit = any(cyc(d) for d in deps.get(n, []) if d in deps)
        stack.discard(n)
        return hit
    if any(cyc(n) for n in deps):
        probs.append("dependency cycle")
    for t in tasks:
        if not 0.25 <= t["hours"] <= 24:
            probs.append(f"step {t['n']} hours {t['hours']}")
        if t["part"] and t["part"] not in text:
            probs.append(f"step {t['n']} part {t['part']} not in the procedure")
        if str(t["n"]) not in t["procedureRef"]:
            probs.append(f"step {t['n']} reference '{t['procedureRef']}' does not match the step")
    if rules and (len(rules) != len(tasks) or any(r["hours"] != t["hours"] or (r["part"] or None) != (t["part"] or None)
                                                   for r, t in zip(rules, sorted(tasks, key=lambda x: x["n"])))):
        probs.append("disagrees with the procedure table (count, hours or parts)")
    if probs:
        logging.warning("A10 task graph rejected: %s", probs)
        return rules, None, "Rules fallback", res, "model output rejected (" + "; ".join(probs[:3]) + "): rules parser used"
    steps = [{"n": t["n"], "title": t["name"], "skill": t["skill"], "headcount": t["headcount"], "hours": float(t["hours"]),
              "parts": f"{t['part']} x {t['qty']}" if t["part"] else None, "part": t["part"], "qty": t["qty"] or 1,
              "safety": t["safetyHold"] or None, "qc": t["qualityCheck"]} for t in sorted(tasks, key=lambda x: x["n"])]
    par = [f"{n} after {', '.join(map(str, ds))}" for n, ds in sorted(deps.items()) if ds and ds != [n - 1]]
    return steps, deps, path, res, (f"procedure read by the Micro-Schedule model: {len(steps)} tasks; dependencies beyond the step order: "
                                    + ("; ".join(par) or "none") + (f". {data['notes'].rstrip('. ')}" if data.get("notes") else ""))


def _wt(day0, t, end=False):
    """Working-hour offset from move-in -> UTC datetime on the 10-hour shift calendar."""
    d, h = divmod(round(t, 4), SHIFT_HOURS)
    if end and h == 0 and d > 0:
        d, h = d - 1, SHIFT_HOURS
    return dt.datetime.combine(day0, dt.time()) + dt.timedelta(days=int(d), hours=h)


def _sequence(steps, ready, deps_in=None):
    """Serial list scheduling: lowest-numbered step whose predecessors are done and whose parts are on site."""
    by = {s["n"]: s for s in steps}
    deps = {n: [d for d in (deps_in or {}).get(n, STEP_DEPS.get(n, [n - 1])) if d in by] for n in by}
    done, t, order, pending = {}, 0.0, [], sorted(by)
    while pending:
        cands = [n for n in pending if all(d in done for d in deps[n])]
        avail = [n for n in cands if ready.get(n, 0) <= t]
        if not avail:
            t = min(ready.get(n, 0) for n in cands)
            continue
        n = min(avail)
        start = max([t] + [done[d] for d in deps[n]])
        done[n] = t = start + by[n]["hours"]
        order.append((n, start, t))
        pending.remove(n)
    return order


def fs_microschedule(log_id, log):
    wid = log["_lam_workorder_value"]
    w = _wo(wid)
    wo, proc = w["msdyn_name"], w.get("lam_procedureref")
    kb = _kb(proc) if proc else None
    if not kb:
        return _done(log_id, f"WO {wo}: no published install procedure ({proc or 'none'}) to plan from.", failed=True)
    steps, ai_deps, mpath, mres, read_note = _steps_ai(kb, proc)
    if not steps:
        return _done(log_id, f"WO {wo}: could not read any steps from {proc} ({read_note}).", failed=True)
    movein = _d(w.get("lam_moveindate")) or _d(w.get("msdyn_timefrompromised")) or dt.date.today()
    existing = {int(t["msdyn_lineorder"]): t for t in _q(
        "msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_lineorder,msdyn_estimatedduration,msdyn_description,lam_changedbyreviewer"
        f"&$filter=_msdyn_workorder_value eq {wid}") if t.get("msdyn_lineorder") is not None}
    notes = []
    for s in steps:
        t = existing.get(s["n"])
        if t and t.get("lam_changedbyreviewer") and t.get("msdyn_estimatedduration"):
            if round(t["msdyn_estimatedduration"] / 60.0, 2) != s["hours"]:
                notes.append(f"Step {s['n']}: kept the reviewer's {t['msdyn_estimatedduration'] / 60.0:g} h (procedure says {s['hours']:g} h)")
            s["hours"] = t["msdyn_estimatedduration"] / 60.0
    # parts: Kinaxis supply for every kitted step
    eqid = _asset(w["_msdyn_customerasset_value"]).get("lam_equipmentid") if w.get("_msdyn_customerasset_value") else None
    kit_supply = KIT_SUPPLY if eqid in KIT_SHORT_TOOLS else {}
    ready, shortages, supply = {}, [], []
    for s in [x for x in steps if x["part"]]:
        fx = kit_supply.get(s["part"], {"onHand": s["qty"]})
        res = {"material": s["part"], "requiredQty": s["qty"], "site": "F1-DOCK2", "needBy": movein.isoformat(), "onHandAtSite": fx["onHand"]}
        if fx["onHand"] < s["qty"]:
            arrive = _d(fx["nextSupply"])
            res.update(shortage=True, shortQty=s["qty"] - fx["onHand"], nextSupplyDate=arrive.isoformat(), fromPlant=fx["plant"], reason=fx["reason"])
            ready[s["n"]] = max(0, (arrive - movein).days) * SHIFT_HOURS
            shortages.append((s, arrive, fx))
        else:
            res.update(shortage=False)
        supply.append(res)
        audit_log("Kinaxis", "SupplyCheck", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "material": s["part"], "qty": s["qty"], "needBy": movein.isoformat(), "site": "F1-DOCK2"}, res,
                  (f"WO {wo} step {s['n']}: {s['part']} x{s['qty']} short ({res.get('reason')}); next supply {res.get('nextSupplyDate')} from plant "
                   f"{res.get('fromPlant')}" if res["shortage"] else f"WO {wo} step {s['n']}: {s['part']} x{s['qty']} available"))
    plan = _sequence(steps, ready, ai_deps)
    base = _sequence(steps, {}, ai_deps)
    pos_plan = {n: i for i, (n, _, _) in enumerate(plan)}
    pos_base = {n: i for i, (n, _, _) in enumerate(base)}
    resequenced = [n for n in pos_plan if pos_plan[n] < pos_base[n]]
    by = {s["n"]: s for s in steps}
    tt = _task_type("Install Step")
    old_basis = None
    for t in existing.values():
        m = re.search(r"Plan basis: move-in (\d{4}-\d\d-\d\d)", t.get("msdyn_description") or "")
        if m:
            old_basis = m.group(1)
            break
    diff = []
    for pos, (n, a, b) in sorted(enumerate(plan, start=1), key=lambda x: x[1][0]):
        s = by[n]
        start, end = _wt(movein, a), _wt(movein, b, end=True)
        flag = ""
        if n in resequenced and s["part"] is None:
            flag = f"\nResequenced: pulled ahead while the {', '.join(x[0]['part'] for x in shortages)} kit is short."
        elif s["part"] and n in ready:
            flag = f"\nWaits for kit {s['part']} x{s['qty']} (Kinaxis next supply {_wt(movein, ready[n]).date()})."
        desc = (f"Planned: {_iso(start)} -> {_iso(end)} (shift day {int(a // SHIFT_HOURS) + 1}, sequence {pos})\n"
                f"Plan basis: move-in {movein}; {proc} {_kb_ver(kb)} step {n}{flag}")
        body = {"msdyn_name": f"Step {n}: {s['title']}"[:100], "msdyn_lineorder": n, "msdyn_estimatedduration": int(s["hours"] * 60),
                "msdyn_description": desc, "lam_skills": s["skill"], "lam_headcount": s["headcount"], "lam_parts": s["parts"],
                "lam_safety": s["safety"], "lam_qccheckpoint": s["qc"]}
        t = existing.get(n)
        if t:
            om = re.search(r"Planned: (\S+) -> (\S+)", t.get("msdyn_description") or "")
            if om and om.group(1) != _iso(start):
                diff.append(f"Step {n}: {om.group(1)[:16]} -> {_iso(start)[:16]}")
            dv("PATCH", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})", body)
        else:
            body.update({"msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_tasktype@odata.bind": f"/msdyn_servicetasktypes({tt})"})
            dv("POST", "msdyn_workorderservicetasks", body)
    finish = _wt(movein, plan[-1][2], end=True)
    target = _d(w.get("msdyn_datewindowend"))
    replan = bool(old_basis and old_basis != movein.isoformat())
    status = SCHED["Re-plan Proposed"] if replan and w.get("lam_schedulestatus") in (SCHED["Released"], SCHED["Re-plan Proposed"]) else SCHED["AI Draft"]
    short_txt = "; ".join(f"{s['part']} x{s['qty']} for step {s['n']}: {fx['reason']}; Kinaxis next supply {arrive} from plant {fx['plant']}"
                          for s, arrive, fx in shortages)
    patch = {"lam_schedulestatus": status, "lam_partshortages": (short_txt or "No shortages") + ("; spares request raised on release" if shortages else "")}
    dv("PATCH", f"msdyn_workorders({wid})", patch)
    seq = " > ".join(str(n) for n, _, _ in plan)
    days = (finish.date() - movein).days + 1
    pulled = [str(n) for n in resequenced if by[n]["part"] is None]
    out = ((f"RE-PLAN for the customer's move-in change {old_basis} -> {movein} ({len(diff)} task(s) moved). " if replan else "")
           + f"{len(plan)} tasks from {proc} {_kb_ver(kb)} on 10-hour shifts from move-in {movein}: sequence {seq}; finish {finish.date()} "
           f"({days} days" + (f", {(target - finish.date()).days} days ahead of target {target})" if target else ")")
           + ((f". Shortage: {short_txt}. " + (f"Step(s) {', '.join(pulled)} resequenced ahead of the kitted steps." if pulled
                                                 else "Kit lands before the kitted step is reached, so no resequence is needed."))
              if shortages else ".")
           + (" Moves: " + "; ".join(diff) if replan and diff else "")
           + (" Reviewer edits kept: " + "; ".join(notes) if notes else "")
           + f" ({read_note[0].upper() + read_note[1:]}.)")
    agent_action(f"Micro-Schedule: WO {wo}" + (" re-plan" if replan else ""), AGENT_MICRO,
                 {"workOrder": wo, "procedure": f"{proc} {_kb_ver(kb)}", "moveIn": movein.isoformat(), "supply": supply,
                  "previousBasis": old_basis, "dependencies": ai_deps}, out, 0.88 if shortages else 0.93, wo_id=wid, human=None,
                 ref=f"WO {wo}", **ai_audit(mpath, mres))
    _done(log_id, f"Micro-schedule {'re-plan proposed' if status == SCHED['Re-plan Proposed'] else 'drafted'} for WO {wo}: " + out)


def _task_type(name):
    return _by_name("msdyn_servicetasktypes", "msdyn_servicetasktypeid", name, {"msdyn_estimatedduration": 60})


def _windows(wid):
    out = {}
    for t in _q("msdyn_workorderservicetasks?$select=msdyn_lineorder,msdyn_name,msdyn_description,lam_changedbyreviewer,lam_parts"
                f"&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder"):
        m = re.search(r"Planned: (\S+) -> (\S+)", t.get("msdyn_description") or "")
        if m and t.get("msdyn_lineorder") is not None:
            out[int(t["msdyn_lineorder"])] = {"start": _dtp(m.group(1)), "end": _dtp(m.group(2)), "name": t["msdyn_name"],
                                              "changed": bool(t.get("lam_changedbyreviewer")), "parts": t.get("lam_parts")}
    return out


def _day_slots(intervals):
    """Split multi-day step windows into per-day shift slots (merged per day)."""
    days = {}
    for s, e in intervals:
        d = s.date()
        while dt.datetime.combine(d, dt.time()) < e:
            a = max(s, dt.datetime.combine(d, dt.time()))
            b = min(e, dt.datetime.combine(d, dt.time()) + dt.timedelta(hours=SHIFT_HOURS))
            if b > a:
                lo, hi = days.get(d, (a, b))
                days[d] = (min(lo, a), max(hi, b))
            d += dt.timedelta(days=1)
    return days


def fs_releaseschedule(log_id, log):
    wid = log["_lam_workorder_value"]
    w = _wo(wid)
    wo = w["msdyn_name"]
    win = _windows(wid)
    if not win:
        return _done(log_id, f"WO {wo}: build the micro-schedule first.", failed=True)
    parent_bk = _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name,_resource_value,_bookingstatus_value&$filter=_msdyn_workorder_value eq {wid}")
    res = _resources()
    by_id = {r["bookableresourceid"]: r for r in res.values()}
    crew = [by_id[b["_resource_value"]] for b in parent_bk if b.get("_resource_value") in by_id]
    crew = list({r["lam_resourcekey"]: r for r in crew}.values()) or [res[k] for k in ("ENG-JA", "ENG-MK") if k in res]
    base = {}
    for attr, es, col in (("msdyn_serviceaccount", "accounts", "_msdyn_serviceaccount_value"), ("msdyn_billingaccount", "accounts", "_msdyn_billingaccount_value"),
                          ("msdyn_pricelist", "pricelevels", "_msdyn_pricelist_value"), ("transactioncurrencyid", "transactioncurrencies", "_transactioncurrencyid_value"),
                          ("msdyn_workordertype", "msdyn_workordertypes", "_msdyn_workordertype_value"),
                          ("msdyn_primaryincidenttype", "msdyn_incidenttypes", "_msdyn_primaryincidenttype_value"),
                          ("msdyn_functionallocation", "msdyn_functionallocations", "_msdyn_functionallocation_value"),
                          ("msdyn_customerasset", "msdyn_customerassets", "_msdyn_customerasset_value"),
                          ("lam_entitlement", "entitlements", "_lam_entitlement_value")):
        _bind(base, "msdyn_workorder", attr, es, w.get(col))
    _bind(base, "msdyn_workorder", "msdyn_parentworkorder", "msdyn_workorders", wid)
    children, booked, lines = [], 0, []
    keep_names = set()
    for i, (phase, nums) in enumerate(PHASES, start=1):
        ws = [win[n] for n in nums if n in win]
        if not ws:
            continue
        start, end = min(x["start"] for x in ws), max(x["end"] for x in ws)
        name = f"{wo}-{i}"
        body = {**base, "msdyn_name": name, "msdyn_workordersummary": f"Install {wo} phase {i} - {phase}: " + "; ".join(x["name"] for x in ws),
                "msdyn_instructions": f"{FS_SIG}: child of install WO {wo} (released micro-schedule)", "lam_schedulestatus": SCHED["Released"],
                "lam_procedureref": w.get("lam_procedureref"), "lam_billingbasis": w.get("lam_billingbasis"),
                "msdyn_timefrompromised": start.date().isoformat(), "msdyn_timetopromised": end.date().isoformat()}
        ex = _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=msdyn_name eq '{name}'&$top=1")
        if ex:
            cid = ex[0]["msdyn_workorderid"]
            dv("PATCH", f"msdyn_workorders({cid})", body)
        else:
            cid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", body)["msdyn_workorderid"]
        children.append(name)
        slots = _day_slots([(x["start"], x["end"]) for x in ws])
        for d, (a, b) in sorted(slots.items()):
            for r in crew:
                bname = f"{name} {r['lam_resourcekey']} {d}"
                keep_names.add(bname)
                _book(bname, r["bookableresourceid"], cid, a, b)
                booked += 1
        for b in _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name&$filter=_msdyn_workorder_value eq {cid}"):
            if b["name"] not in keep_names:
                dv("DELETE", f"bookableresourcebookings({b['bookableresourcebookingid']})")
        lines.append(f"{name} {phase} {start:%Y-%m-%d}" + (f"..{end:%Y-%m-%d}" if end.date() != start.date() else "") + f" ({len(slots)} shift days)")
    for b in parent_bk:
        if fv(b, "_bookingstatus_value") != "Canceled":
            dv("PATCH", f"bookableresourcebookings({b['bookableresourcebookingid']})", {"BookingStatus@odata.bind": f"/bookingstatuses({_bstatus('Canceled')})"})
    fp = ""
    short = [(n, x) for n, x in win.items() if x["parts"] and PART_RE.search(x["parts"]) and PART_RE.search(x["parts"]).group(1) in (w.get("lam_partshortages") or "")]
    if short:
        parts = []
        for n, x in short:
            pn = PART_RE.search(x["parts"]).group(1)
            p = _q(f"products?$select={PROD_COLS}&$filter=productnumber eq '{pn}'&$top=1")
            q = re.search(r"x\s*(\d+)", x["parts"])
            if p:
                parts.append((p[0], int(q.group(1)) if q else 1))
        need = (min(win[n]["start"] for n, _ in short) - dt.timedelta(days=1)).date().isoformat()
        if parts:
            cno, new = _field_parts(w, parts, "Expedite", need, f"Install kit short for step(s) {', '.join(str(n) for n, _ in short)}: {w.get('lam_partshortages')}")
            fp = f" Field parts case {cno} " + (f"raised -> SAP spares order (need by {need})." if new else "already open (spares order unchanged).")
    modified = any(x["changed"] for x in win.values())
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Released"], "lam_releasedby": f"{_who(log)} {dt.date.today()}"[:100]})
    aid = _latest_action(wid, AGENT_MICRO)
    if aid:
        _decide_as(log, aid, {"lam_humandecision": HUMAN["Modified" if modified else "Accepted"]})
    _done(log_id, (f"Released by {_who(log)}{' with reviewer edits' if modified else ''}: child WOs " + "; ".join(lines)
                   + f". {booked} shift bookings for {', '.join(r['name'] for r in crew)}; placeholders cancelled." + fp
                   + f" Reviewer kept {sum(not x['changed'] for x in win.values())} of {len(win)} agent tasks unchanged."))


# ---- 5.2 alarm -> case (dedupe)
def _ei_older_alarm_pending(log_id, a):
    """5.2.E1: an alarm and its duplicate can be logged in the same second; True while an unprocessed alarm row for the same tool and
    code has an older alarm timestamp (within the 10-minute dedupe window), so the original, not the duplicate, opens the case."""
    try:
        when = _dtp(a["timestamp"])
    except (KeyError, ValueError):
        return False
    since = (dt.datetime.utcnow() - dt.timedelta(minutes=5)).isoformat(timespec="seconds") + "Z"
    for r in _q(f"lam_integrationlogs?$select=lam_request&$filter=lam_operation eq 'Alarm' and lam_logstatus eq {LOG['Sent']} "
                f"and lam_integrationlogid ne {log_id} and createdon ge {since}"):
        try:
            o = json.loads(r.get("lam_request") or "{}")
            t = _dtp(o["timestamp"])
        except (KeyError, ValueError):
            continue
        if o.get("equipmentId") == a.get("equipmentId") and o.get("code") == a.get("code") and 0 < (when - t).total_seconds() <= 600:
            return True
    return False


def _ei_iotalert(asset, a, parent=None):
    """BK: every EI alarm is also an OOB IoT Alert on the tool; a suppressed duplicate points at the original's alert."""
    body = {"msdyn_description": f"{a.get('alarmId')} {a.get('code')} ({a.get('severity', 'Critical')})"[:100],
            "msdyn_alerttime": a["timestamp"], "msdyn_alertdata": json.dumps(a),
            "msdyn_CustomerAsset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})"}
    if parent:
        body["msdyn_ParentAlert@odata.bind"] = f"/msdyn_iotalerts({parent})"
    try:
        return dv("POST", "msdyn_iotalerts?$select=msdyn_iotalertid", body)["msdyn_iotalertid"]
    except Exception as e:  # the alarm -> case path must not fail on the IoT Alert
        logging.warning("IoT Alert for %s not written: %s", a.get("alarmId"), e)
        return None


def ei_alarm(log_id, log):
    a = json.loads(log.get("lam_request") or "{}")
    deadline = time.time() + 45  # covers the 30 s sweeper if the older row's webhook was missed; then handle as before
    while time.time() < deadline and _ei_older_alarm_pending(log_id, a):
        time.sleep(1)
    with _fs_lock:
        ast = _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=lam_equipmentid eq '{_s(a.get('equipmentId'))}'&$top=1")
        if not ast:
            return _done(log_id, f"Alarm {a.get('alarmId')}: equipment {a.get('equipmentId')} not in the installed base.", failed=True)
        asset = ast[0]
        when = _dtp(a["timestamp"])
        for c in _q(f"incidents?$select=incidentid,lam_caseid,lam_alarmtime,lam_alarmcode,lam_alarmid,_msdyn_iotalert_value&$filter=statecode eq 0 and lam_casetype eq {CASE_ALARM} "
                    f"and _lam_asset_value eq {asset['msdyn_customerassetid']}"):
            if c.get("lam_alarmcode") == a["code"] and c.get("lam_alarmtime") and abs((_dtp(c["lam_alarmtime"]) - when).total_seconds()) <= 600:
                _ei_iotalert(asset, a, parent=c.get("_msdyn_iotalert_value"))
                dv("POST", "annotations", {"subject": f"Duplicate alarm suppressed: {a['alarmId']}",
                                           "notetext": f"{a['alarmId']} {a['code']} at {a['timestamp']} from {a.get('source', 'EI')} matches this case's alarm "
                                                       f"{c['lam_alarmid']} ({c['lam_alarmtime']}): same tool and code within 10 minutes; no second case.",
                                           "objectid_incident@odata.bind": f"/incidents({c['incidentid']})"})
                return _done(log_id, f"Duplicate alarm {a['alarmId']} ({a['timestamp']}): same tool {asset['lam_equipmentid']} and code within 10 min "
                                     f"of case {c['lam_caseid']} -> linked, no new case.", {"duplicateOf": c["lam_caseid"]})
        cov, agr, note = coverage_at(asset, when.date())
        body = {"title": f"ALARM {a['code']} - {asset['msdyn_name']} ({a.get('severity', 'Critical')})"[:200], "lam_caseid": a["alarmId"], "ticketnumber": a["alarmId"],
                "caseorigincode": ORIGIN_IOT, "lam_casetype": CASE_ALARM, "lam_urgency": URG["Machine Down"], "prioritycode": 1,
                "lam_intent": "Equipment alarm", "lam_alarmid": a["alarmId"], "lam_alarmcode": a["code"], "lam_alarmtime": a["timestamp"],
                "description": (f"{FS_SIG}: Equipment Intelligence alarm {a['alarmId']} from {a.get('source', 'EI-01')} via Event Hub.\n"
                                f"Code {a['code']}, severity {a.get('severity')}, at {a['timestamp']}. {a.get('detail', '')}\n"
                                f"Coverage at alarm time: {cov} - {note}"),
                "customerid_account@odata.bind": f"/accounts({asset['_msdyn_account_value']})",
                "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})"}
        _bind(body, "incident", "msdyn_functionallocation", "msdyn_functionallocations", asset.get("_msdyn_functionallocation_value"))
        alert = _ei_iotalert(asset, a)
        if alert:
            body["msdyn_IoTAlert@odata.bind"] = f"/msdyn_iotalerts({alert})"
        case = dv("POST", "incidents?$select=incidentid,lam_caseid", body)
        if alert:
            try:
                dv("PATCH", f"msdyn_iotalerts({alert})", {"msdyn_Case@odata.bind": f"/incidents({case['incidentid']})"})
            except Exception as e:
                logging.warning("IoT Alert %s -> case link not written: %s", alert, e)
        dv("PATCH", f"msdyn_customerassets({asset['msdyn_customerassetid']})", {"lam_toolstatus": TOOL_DOWN})
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_incident@odata.bind": f"/incidents({case['incidentid']})"})
    _done(log_id, f"Alarm {a['alarmId']} {a['code']} on {asset['lam_equipmentid']} -> case {case['lam_caseid']} (Machine Down); coverage at alarm time: "
                  f"{cov} ({note}); tool marked Down.", {"case": case["lam_caseid"]})


# ---- 5.2 / 5.3 AI-proposed work order
def _kb_match(text, model):
    words = {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP and w not in ("synthetic", "alarm", "critical")}
    best, filtered = None, []
    seen = set()
    for a in _q("knowledgearticles?$select=knowledgearticleid,title,content,description,lam_articleid,lam_accessrestriction,lam_articletype,"
                "_lam_product_value&$filter=lam_articleid ne null"):
        if a["lam_articleid"] in seen:
            continue
        seen.add(a["lam_articleid"])
        if fv(a, "lam_articletype") == "Procedure":
            continue
        hay = (a.get("title", "") + " " + _text(a.get("content"))).lower()
        if model.lower() not in (hay + " " + (fv(a, "_lam_product_value") or "").lower()):
            continue
        score = sum(1 for w in words if w in hay)
        if score >= 3 and (not best or score > best[0]):
            if fv(a, "lam_accessrestriction") == "Customer":
                filtered.append(a["lam_articleid"])
                continue
            best = (score, a)
    return best, filtered


def _estimate(wid):
    hours = sum((t.get("msdyn_estimatedduration") or 0) / 60.0 for t in
                _q(f"msdyn_workorderservicetasks?$select=msdyn_estimatedduration&$filter=_msdyn_workorder_value eq {wid}"))
    parts = 0.0
    lines = []
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,price")
        amt = float(pr.get("price") or 0) * float(p.get("msdyn_quantity") or 1)
        parts += amt
        lines.append(f"{pr['productnumber']} x{p.get('msdyn_quantity') or 1:g} {amt:,.0f}")
    # travel and expenses are part of the authorised amount (NTE covers the full invoice); planned values until the debrief captures actuals
    x = dv("GET", f"msdyn_workorders({wid})?$select=lam_travelhours,lam_otherexpenses")
    th = float(x["lam_travelhours"]) if x.get("lam_travelhours") is not None else EST_TRAVEL_H
    ex = float(x["lam_otherexpenses"]) if x.get("lam_otherexpenses") is not None else EST_EXPENSES
    total = round(hours * LABOR_RATE + CALLOUT_FEE + parts + th * LABOR_RATE + ex, 2)
    return total, f"labor {hours:g} h x {LABOR_RATE:,.0f} = {hours * LABOR_RATE:,.0f}; call-out {CALLOUT_FEE:,.0f}; parts {parts:,.0f}" + (
        f" ({', '.join(lines)})" if lines else "") + f"; travel {th:g} h = {th * LABOR_RATE:,.0f}; expenses {ex:,.0f}; total {total:,.0f} USD"


def _add_part(wid, p, qty):
    if _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid} and _msdyn_product_value eq {p['productid']}"):
        return
    ft = dv("GET", f"products({p['productid']})?$select=msdyn_fieldserviceproducttype").get("msdyn_fieldserviceproducttype")
    if ft not in (690970000, 690970001):
        dv("PATCH", f"products({p['productid']})", {"msdyn_fieldserviceproducttype": 690970001})
    dv("POST", "msdyn_workorderproducts", {"msdyn_name": p["productnumber"], "msdyn_quantity": float(qty), "msdyn_estimatequantity": float(qty),
                                           "msdyn_linestatus": 690970000, "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
                                           "msdyn_product@odata.bind": f"/products({p['productid']})", "msdyn_unit@odata.bind": f"/uoms({p['_defaultuomid_value']})"})


def wo_draft(c, code, asset, model, kb, ktxt, pns, hours, heads):
    """A11: the model drafts the corrective WO from the alarm, the matched procedure and tool history; code validates -> (path, res, draft|None)."""
    aid = kb["lam_articleid"]
    paras = [p.strip() for p in ktxt.splitlines() if p.strip()]
    ctx = [{"id": f"{aid}#p{i}", "title": kb["title"], "text": p} for i, p in enumerate(paras, start=1)]
    hist = [{"wo": h["msdyn_name"], "date": (h.get("createdon") or "")[:10], "summary": (h.get("msdyn_workordersummary") or "")[:300]}
            for h in _q(f"msdyn_workorders?$select=msdyn_name,msdyn_workordersummary,createdon&$filter=_msdyn_customerasset_value eq "
                        f"{asset['msdyn_customerassetid']}&$orderby=createdon desc&$top=5")]
    inputs = {"case": c["lam_caseid"], "title": c["title"], "description": _text(c.get("description") or "")[:1500], "alarmCode": code,
              "equipment": asset["lam_equipmentid"], "model": model, "recentWorkOrders": hist}
    data, path, res = ai_run("A11", inputs, lambda: None, threshold=AGENT_PACK.get("A11", {}).get("threshold", 0.6), context=ctx)
    if path != "AI":
        return path, res, None
    probs = []
    bad = [p for p in data["suggestedParts"] if p not in pns]
    if bad:
        probs.append(f"parts not in {aid}: {bad}")
    if not data["suggestedParts"] and pns:
        probs.append("no parts although the procedure lists them")
    if data["procedureRef"] != aid:
        probs.append(f"procedureRef {data['procedureRef']} is not {aid}")
    if float(data["repairHours"]) != hours or int(data["engineers"]) != heads:
        probs.append(f"labour {data['repairHours']} h x{data['engineers']} differs from {aid} ({hours:g} h x{heads})")
    if _nums(data["probableCause"] + " " + data["problem"]) - _nums(ktxt + " " + json.dumps(inputs, default=str)):
        probs.append("numbers not in the alarm, history or procedure")
    if probs:
        logging.warning("A11 draft rejected: %s", probs)
        return "Rules fallback", res, None
    return path, res, data


def propose_coverage(c, asset, cov, agr, cnote, decision):
    """Hook for extensions: adjust the coverage of a work order before fs_proposewo first writes it
    -> (cov, agr, note, decision, extra WO fields). cov "Review" creates the WO held for entitlement review, not billed."""
    return cov, agr, cnote, decision, {}


def fs_proposewo(log_id, log):
    cid = log["_lam_incident_value"]
    c = dv("GET", f"incidents({cid})?$select=title,description,lam_caseid,lam_casetype,lam_alarmcode,lam_alarmtime,lam_urgency,_lam_asset_value,"
                  "_customerid_value,_primarycontactid_value,createdon")
    old = _q(f"msdyn_workorders?$select=msdyn_name,msdyn_workorderid&$filter=_msdyn_servicerequest_value eq {cid}&$top=1")
    # A WO without service tasks is a draft whose earlier run died mid-write: finish it instead of stopping.
    hollow = old and not _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid&$filter=_msdyn_workorder_value eq "
                            f"{old[0]['msdyn_workorderid']}&$top=1")
    if old and not hollow:
        return _done(log_id, f"Case {c['lam_caseid']} already has WO {old[0]['msdyn_name']}.")
    if not c.get("_lam_asset_value"):
        return _done(log_id, f"Case {c['lam_caseid']}: no equipment on the case.", failed=True)
    asset = _asset(c["_lam_asset_value"])
    model = _model(asset)
    when = _dtp(c["lam_alarmtime"]) if c.get("lam_alarmtime") else _dtp(c["createdon"])
    cov, agr, cnote, decision = coverage_decision(asset, when.date())
    cov, agr, cnote, decision, cov_extra = propose_coverage(c, asset, cov, agr, cnote, decision)
    cov_txt = "unresolved - entitlement review" if cov == "Review" else cov
    why, epath, eres = explain_coverage(decision)
    if not hollow:
        dv("POST", "annotations", {"subject": f"Coverage decision: {cov_txt} (Entitlement agent, {epath})",
                                   "notetext": f"{why}\n\nRule: {decision['ruleApplied']}\nSource record: {decision['sourceRecord']}\n"
                                               f"Reason codes: {', '.join(decision['reasonCodes'])}",
                                   "objectid_incident@odata.bind": f"/incidents({cid})"})
        agent_action(f"Entitlement: case {c['lam_caseid']} -> {cov}", AGENT_ENTITLEMENT, decision, why, 0.95, case_id=cid, human=None,
                     ref=f"case {c['lam_caseid']}", **ai_audit(epath, eres))
    code = c.get("lam_alarmcode") or ""
    symptom = " ".join([c["title"], _text(c.get("description") or "").split("Coverage at")[0]]
                       + [v for k, v in CODE_WORDS.items() if re.search(rf"\b{k}\b", code)])
    best, filtered = _kb_match(symptom, model)
    findings = [f"Coverage on {when.date()}: {cov_txt} - {why}"]
    if best:
        kb = best[1]
        ktxt = _text(kb.get("content"))
        kid = f"{kb['lam_articleid']} {_kb_ver(kb)}"
        pns = list(dict.fromkeys(PART_RE.findall(ktxt)))
        hm = re.search(r"(\d+(?:\.\d+)?)\s*hours?,\s*(\d+)\s*engineer", ktxt)
        hours, heads = (float(hm.group(1)), int(hm.group(2))) if hm else (6.0, 1)
        cause = re.search(r"Cause[^:]*:\s*([^\n]+)", ktxt)
        fix = re.search(r"Resolution:\s*([^\n]+)", ktxt)
        soak = re.search(r"run a ([^.]+soak)", ktxt)
        task_name = f"{fix.group(1).split(',')[0].capitalize() if fix else 'Repair'} [{kid}]"
        findings.append(f"Troubleshooter: {kid} '{kb['title']}' matched (score {best[0]}). Likely cause: {cause.group(1) if cause else 'n/a'}")
        qc = f"{soak.group(1)} within spec" if soak else "Function test after repair"
        skill = f"{model} L2+; vacuum / turbo pump" if "vacuum" in ktxt.lower() else f"{model} L2+"
        wpath, wres, wdraft = wo_draft(c, code, asset, model, kb, ktxt, pns, hours, heads)
        if wdraft:
            task_name = f"{wdraft['title']} [{kid}]"
            findings[-1] = (f"Troubleshooter: {kid} '{kb['title']}' matched (score {best[0]}). Likely cause: {wdraft['probableCause']} "
                            f"(WO Generation agent read {', '.join(wres.citations)})")
            skill = f"{model} L2+; " + ", ".join(wdraft["suggestedSkills"])
            pns = wdraft["suggestedParts"]
    else:
        kb, kid, pns, hours, heads, wpath, wres, wdraft = None, None, [], 6.0, 1, "Rules fallback", None, None
        task_name = f"Diagnose and repair: {c['title']}"[:100]
        findings.append("Troubleshooter: no governed prior resolution for this symptom on " + model + "; diagnostic visit planned (6 h)")
        qc, skill = "Function test and customer sign-off", f"{model} L2+"
    if filtered:
        findings.append(f"Not used (customer-specific, outside this request's scope): {', '.join(filtered)}")
    prods = []
    for pn in pns:
        p = _q(f"products?$select={PROD_COLS}&$filter=productnumber eq '{pn}'&$top=1")
        if p:
            prods.append(p[0])
    heavy = [p for p in prods if PART_KG.get(p["productnumber"], 0) > 25]
    safety = "LOTO on all energy sources before work"
    if heavy:
        safety += f"; {heavy[0]['productnumber']} weighs {PART_KG[heavy[0]['productnumber']]} kg (> 25 kg): lift with the Dextro Cobot COBOT-01, two-person rule [KB-2003 v2]"
    ent, bill = {"Covered": ("Covered", "Entitled"), "Warranty": ("Warranty", "Warranty"), "Not Covered": ("Not Covered", "Billable"),
                 "Review": ("Review", None)}[cov]
    cur, pl = _usd(asset["_msdyn_account_value"])
    wno = old[0]["msdyn_name"] if hollow else str(_next_free("msdyn_workorders", "msdyn_name", 34538))
    wot = _by_name("msdyn_workordertypes", "msdyn_workordertypeid", "Corrective Maintenance", {"msdyn_incidentrequired": False})
    inc = _by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", "Corrective Maintenance",
                   {"msdyn_defaultworkordertype@odata.bind": f"/msdyn_workordertypes({wot})"})
    summary = (f"{c['title']}. " + ((f"Problem: {wdraft['problem']} Probable cause: {wdraft['probableCause']} Fix per {kid}." if wdraft else
                                     f"Proposed fix per {kid}: {fix.group(1) if fix else ''} Cause in prior cases: {cause.group(1) if cause else 'n/a'}")
                                    if kb else "No prior resolution in governed knowledge: diagnose on site.") + f" Coverage: {cov_txt} ({cnote}).")
    body = {"msdyn_name": wno, "msdyn_workordersummary": summary[:4000], "msdyn_instructions": f"{FS_SIG} from case {c['lam_caseid']}",
            "lam_entitlementstatus": ENT_ST[ent], "lam_billingbasis": BILL.get(bill), "lam_schedulestatus": SCHED["AI Draft"],
            "lam_procedureref": kb["lam_articleid"] if kb else None, "msdyn_timefrompromised": when.date().isoformat(), **cov_extra}
    for attr, es, rid in (("msdyn_serviceaccount", "accounts", asset["_msdyn_account_value"]), ("msdyn_billingaccount", "accounts", asset["_msdyn_account_value"]),
                          ("msdyn_pricelist", "pricelevels", pl), ("transactioncurrencyid", "transactioncurrencies", cur),
                          ("msdyn_workordertype", "msdyn_workordertypes", wot), ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc),
                          ("msdyn_customerasset", "msdyn_customerassets", asset["msdyn_customerassetid"]),
                          ("msdyn_functionallocation", "msdyn_functionallocations", asset.get("_msdyn_functionallocation_value")),
                          ("msdyn_servicerequest", "incidents", cid), ("msdyn_agreement", "msdyn_agreements", agr["msdyn_agreementid"] if agr else None),
                          ("msdyn_priority", "msdyn_priorities", _priority(URG_NAME.get(c.get("lam_urgency"))))):
        _bind(body, "msdyn_workorder", attr, es, rid)
    if hollow:
        wid = old[0]["msdyn_workorderid"]
        dv("PATCH", f"msdyn_workorders({wid})", {k: v for k, v in body.items() if k in cov_extra or v is not None and (k.startswith("msdyn_priority") or k in
                                                 ("msdyn_workordersummary", "lam_entitlementstatus", "lam_billingbasis", "lam_procedureref"))})
    else:
        wid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", {k: v for k, v in body.items() if v is not None})["msdyn_workorderid"]
    task = {"msdyn_name": task_name[:100], "msdyn_lineorder": 1, "msdyn_estimatedduration": int(hours * 60),
            "msdyn_description": "\n".join(findings), "lam_skills": skill, "lam_headcount": heads,
            "lam_parts": ", ".join(f"{p['productnumber']} x1" for p in prods) or None, "lam_safety": safety,
            "lam_qccheckpoint": qc, "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
            "msdyn_tasktype@odata.bind": f"/msdyn_servicetasktypes({_task_type('Corrective Repair')})"}
    for attempt in range(2):
        try:
            dv("POST", "msdyn_workorderservicetasks", task)
            break
        except (TimeoutError, urllib.error.URLError):
            # Field Service plug-ins can hold the write past our socket timeout; it may still commit server-side.
            landed = False
            for _ in range(6):
                time.sleep(5)
                landed = bool(_q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid&$filter=_msdyn_workorder_value eq {wid}&$top=1"))
                if landed:
                    break
            if landed:
                break
            if attempt:
                raise
    for p in prods:
        _add_part(wid, p, 1)
    est = ""
    if bill == "Billable":
        total, est = _estimate(wid)
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_costlimit": total, "lam_customerauth": f"Awaiting customer PO (estimate {total:,.0f} USD sent {dt.date.today()})"})
        who = dv("GET", f"contacts({c['_primarycontactid_value']})?$select=fullname")["fullname"] if c.get("_primarycontactid_value") else "customer"
        draft_email(cid, c.get("_primarycontactid_value"), f"Authorisation needed before work starts - {asset['msdyn_name']} (case {c['lam_caseid']}, WO {wno})",
                    [f"Dear {who},", "", f"Equipment {asset['lam_equipmentid']} has no active service coverage ({cnote}).",
                     "The visit is therefore billable. Our estimate:", "", f"- {est}", "",
                     f"Please reply with a purchase order for up to {total:,.0f} USD. We schedule the engineer as soon as it arrives;",
                     "any change in scope above this limit is sent to you for approval before we continue.", "", "Lam Research Field Service"],
                    "Authorisation request")
        est = f" Billable estimate {total:,.0f} USD (cost limit); authorisation request drafted to {who}."
    agent_action(f"Troubleshooter: case {c['lam_caseid']}", AGENT_TROUBLE, {"case": c["lam_caseid"], "symptom": symptom[:1500], "model": model},
                 "\n".join(findings) + (f"\nCited: {kid}" if kb else ""), 0.9 if kb else 0.55, case_id=cid, wo_id=wid, human=None,
                 ref=f"case {c['lam_caseid']}")
    agent_action(f"WO Generation: {wno} for case {c['lam_caseid']}", AGENT_WOGEN, {"case": c["lam_caseid"], "asset": asset["lam_equipmentid"],
                                                                                    "alarm": code, "procedure": kid},
                 (f"Drafted by the WO Generation model from the alarm, {kid} and the tool's recent work orders "
                  f"(citations {', '.join(wres.citations)}).\n" if wdraft else "")
                 + f"WO {wno} Corrective Maintenance, {ent} / {bill or 'not billed'}; task '{task_name}' {hours:g} h x{heads}; parts "
                 f"{', '.join(p['productnumber'] for p in prods) or 'none'}; safety: {safety}.{est}", 0.9 if kb else 0.6,
                 case_id=cid, wo_id=wid, human=None, ref=f"WO {wno}", **ai_audit(wpath, wres))
    dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["In Progress"]})
    _done(log_id, f"WO {wno} proposed (AI Draft): {ent} -> {bill or 'not billed'}; {task_name} {hours:g} h"
                  + (f", parts {', '.join(p['productnumber'] for p in prods)}" if prods else "") + (", cobot lift" if heavy else "") + "." + est,
          {"workOrder": wno, "findings": findings})


# ---- scheduling with constraints (skill, export control, site badge, availability) + cobot as one assignment
BK_CHECKED_IN = ("In Progress", "On Break", "Completed")


def _checked_in(b):
    return fv(b, "_bookingstatus_value") in BK_CHECKED_IN or bool(b.get("msdyn_actualarrivaltime"))


def _book_extra(w, log):
    """BR: keep every existing booking (never re-assign an engineer who has checked in) and book the hours not yet covered by
    them as a separate booking right after the current one: the same engineer if eligible and free, else the best eligible one
    (skill, export control, site badge, availability: the OverrideAssign guard), with COBOT-01 if a part is > 25 kg -> (slot, trail)."""
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    model = _model(asset)
    fab = _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    need_ec = EXPORT_REQ.get(model, "EC-2")
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,msdyn_estimatedduration,lam_safety&$filter=_msdyn_workorder_value eq {wid}")
    hours = sum((t.get("msdyn_estimatedduration") or 0) / 60.0 for t in tasks)
    res = _resources()
    rid_key = {r["bookableresourceid"]: k for k, r in res.items()}
    bks = [b for b in _q(f"bookableresourcebookings?$select=name,starttime,endtime,_resource_value,_bookingstatus_value,msdyn_actualarrivaltime"
                         f"&$filter=_msdyn_workorder_value eq {wid}&$orderby=starttime asc")
           if rid_key.get(b["_resource_value"]) != "COBOT-01" and not str(fv(b, "_bookingstatus_value") or "").startswith("Cancel")]
    if not bks:
        return None, ["No existing engineer booking to keep."]
    spans = sorted((_dtp(b["starttime"]), _dtp(b["endtime"])) for b in bks)
    booked, cur = 0.0, None
    for s, e in spans:
        if cur and s <= cur[1]:
            cur = (cur[0], max(cur[1], e))
        else:
            booked += (cur[1] - cur[0]).total_seconds() / 3600 if cur else 0
            cur = (s, e)
    booked += (cur[1] - cur[0]).total_seconds() / 3600
    first = bks[0]
    kept = f"{fv(first, '_resource_value')} {_dtp(first['starttime']):%Y-%m-%d %H:%M}-{_dtp(first['endtime']):%H:%M} UTC" + (
        " (checked in)" if _checked_in(first) else "")
    k0 = rid_key.get(first["_resource_value"])
    trail = [f"{fv(first, '_resource_value')} ({k0}, first-time-fix {FTF.get(k0, 0):.0%}): SELECTED - existing booking kept{' (checked in)' if _checked_in(first) else ''}"]
    extra = round(hours - booked, 2)
    if extra <= 0:
        return f"existing booking kept: {kept}; no extra hours to book", trail
    start = max(_dtp(b["endtime"]) for b in bks)
    end = start + dt.timedelta(hours=extra)
    own = [k0] if k0 in res else []
    cands = own + [r["lam_resourcekey"] for r in sorted(res.values(), key=lambda r: -FTF.get(r["lam_resourcekey"], 0))
                   if r["lam_resourcekey"] in FTF and r["lam_resourcekey"] not in own]
    pick = None
    for k in cands:
        r = res[k]
        tag = f"{r['name']} ({k}, first-time-fix {FTF.get(k, 0):.0%})"
        miss = [m for m, ok in ((f"{model} skill", any(c in r["chars"] for c in (f"{model} L2", f"{model} L3"))),
                                (f"export control {need_ec}", f"ExportControl-{need_ec}" in r["chars"]),
                                (f"{fab} badge", f"Badge-{fab}" in r["chars"])) if not ok]
        if miss:
            if k != k0:
                trail.append(f"{tag}: excluded - shift 2: {', '.join(miss)}")
            continue
        busy = _busy(r["bookableresourceid"], start, end, ignore_wo={wid})
        if busy:
            trail.append(f"{tag}: busy - shift 2: {busy[0]['name']}")
            continue
        pick = r
        trail.append(f"{tag}: shift 2 - +{extra:g} h booked from {start:%H:%M} UTC")
        break
    if not pick:
        return None, trail
    _book(f"{wo} {pick['lam_resourcekey']} (extra scope, shift 2)", pick["bookableresourceid"], wid, start, end)
    scope = [t for t in tasks if (t.get("msdyn_name") or "").startswith("Scope change")] or tasks
    cb = ""
    if any("COBOT" in (t.get("lam_safety") or "") for t in scope) and "COBOT-01" in res:
        c = res["COBOT-01"]
        if f"Badge-{fab}" not in c["chars"] or _busy(c["bookableresourceid"], start, end, ignore_wo={wid}):
            trail.append("COBOT-01: not available for shift 2 - dispatcher to resolve")
        else:
            _book(f"{wo} COBOT-01 (extra scope, shift 2)", c["bookableresourceid"], wid, start, end)
            cb = " + Dextro Cobot COBOT-01"
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Released"], "lam_releasedby": f"{_who(log)} {dt.date.today()}"[:100]})
    return f"+{extra:g} h booked for shift 2: {pick['name']}{cb} {start:%Y-%m-%d %H:%M}-{end:%H:%M} UTC; existing booking kept: {kept}", trail


def _schedule(w, log, extend_only=False):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    model = _model(asset)
    fab = _fab_of(asset.get("_msdyn_functionallocation_value") or w["_msdyn_functionallocation_value"])
    need_ec = EXPORT_REQ.get(model, "EC-2")
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_estimatedduration,lam_safety,lam_headcount&$filter=_msdyn_workorder_value eq {wid}")
    hours = sum((t.get("msdyn_estimatedduration") or 0) / 60.0 for t in tasks) or 6
    cobot = any("COBOT" in (t.get("lam_safety") or "") for t in tasks)
    case = dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=lam_alarmtime,lam_caseid,lam_urgency") if w.get("_msdyn_servicerequest_value") else {}
    existing = _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name,starttime,_resource_value,_bookingstatus_value,msdyn_actualarrivaltime"
                  f"&$filter=_msdyn_workorder_value eq {wid}")
    if any(_checked_in(b) for b in existing):
        return _book_extra(w, log)
    if existing:
        start = min(_dtp(b["starttime"]) for b in existing)
    elif case.get("lam_alarmtime"):
        t = _dtp(case["lam_alarmtime"]) + dt.timedelta(hours=2)
        start = t.replace(second=0, microsecond=0) + dt.timedelta(minutes=(15 - t.minute % 15) % 15)
    else:
        d = dt.date.today() + dt.timedelta(days=1)
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        start = dt.datetime.combine(d, dt.time(1, 0))
    end = start + dt.timedelta(hours=hours)
    res = _resources()
    cands = sorted([r for k, r in res.items() if k in FTF and any(ch in r["chars"] for ch in (f"{model} L2", f"{model} L3"))],
                   key=lambda r: -FTF[r["lam_resourcekey"]])
    trail, pick = [], None
    for r in cands:
        k = r["lam_resourcekey"]
        tag = f"{r['name']} ({k}, first-time-fix {FTF[k]:.0%})"
        if f"ExportControl-{need_ec}" not in r["chars"]:
            trail.append(f"{tag}: excluded - export control, {model} needs {need_ec} eligibility")
            continue
        if f"Badge-{fab}" not in r["chars"]:
            trail.append(f"{tag}: excluded - no {fab} site badge")
            continue
        busy = _busy(r["bookableresourceid"], start, end, ignore_wo={wid})
        if busy:
            trail.append(f"{tag}: busy - {busy[0]['name']}")
            continue
        if pick is None:
            pick = r
            trail.append(f"{tag}: SELECTED")
        else:
            trail.append(f"{tag}: available, lower rank")
    if not pick:
        return None, trail
    rid_key = {r["bookableresourceid"]: k for k, r in res.items()}
    for b in existing:
        if rid_key.get(b["_resource_value"]) not in (pick["lam_resourcekey"], "COBOT-01"):
            dv("DELETE", f"bookableresourcebookings({b['bookableresourcebookingid']})")
    _book(f"{wo} {pick['lam_resourcekey']}", pick["bookableresourceid"], wid, start, end)
    cb = ""
    if cobot and "COBOT-01" in res:
        c = res["COBOT-01"]
        if f"Badge-{fab}" not in c["chars"] or _busy(c["bookableresourceid"], start, end, ignore_wo={wid}):
            trail.append("COBOT-01: not available in the slot - dispatcher to resolve")
        else:
            _book(f"{wo} COBOT-01", c["bookableresourceid"], wid, start, end)
            cb = " + Dextro Cobot COBOT-01 (same slot, one assignment)"
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Released"], "lam_releasedby": f"{_who(log)} {dt.date.today()}"[:100]})
    return f"{pick['name']}{cb} {start:%Y-%m-%d %H:%M}-{end:%H:%M} UTC ({hours:g} h)", trail


def _after_schedule(w, slot, trail, log, label):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    aid = _latest_action(wid, AGENT_WOGEN)
    if aid:
        edited = _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid&$filter=_msdyn_workorder_value eq {wid} and lam_changedbyreviewer eq true&$top=1")
        _decide_as(log, aid, {"lam_humandecision": HUMAN["Modified" if edited else "Accepted"]})
    sid = agent_action(f"Scheduling: WO {wo}", AGENT_WOGEN, {"workOrder": wo, "rule": "rank by first-time-fix; require skill, export class, site badge, availability"},
                       f"Booked {slot}.\n" + "\n".join(trail), 0.92, case_id=w.get("_msdyn_servicerequest_value"), wo_id=wid, human=HUMAN["Accepted"], ref=f"WO {wo}")
    if isinstance(sid, dict) and sid.get("lam_agentactionid"):
        _decide_as(log, sid["lam_agentactionid"], {"lam_humandecision": HUMAN["Accepted"]})
    fp = ""
    case = dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=lam_urgency,lam_caseid") if w.get("_msdyn_servicerequest_value") else {}
    parts = []
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = _q(f"products?$select={PROD_COLS}&$filter=productid eq {p['_msdyn_product_value']}")
        if pr:
            parts.append((pr[0], int(p.get("msdyn_quantity") or 1)))
    if parts:
        urg = "Machine Down" if case.get("lam_urgency") == URG["Machine Down"] else "Expedite"
        sd = re.search(r"\d{4}-\d\d-\d\d", slot or "")
        cno, new = _field_parts(w, parts, urg, sd.group(0) if sd else dt.date.today().isoformat(), f"Parts for {label} on WO {wo} (case {case.get('lam_caseid')}).")
        fp = f" Field parts case {cno} ({urg}) {'-> SAP spares order' if new else 'already open'}."
    rest = [t for t in trail if "SELECTED" not in t]
    return f"{label}: {slot}." + (" " + " | ".join(rest) + "." if rest else "") + fp


def fs_acceptwo(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if w.get("lam_billingbasis") == BILL["Billable"] and not (w.get("lam_customerauth") or "").startswith("PO "):
        return _done(log_id, f"WO {w['msdyn_name']} is billable: held until the customer's PO is recorded ({w.get('lam_customerauth') or 'no authorisation'}).",
                     failed=True)
    slot, trail = _schedule(w, log)
    if not slot:
        return _done(log_id, f"WO {w['msdyn_name']}: no qualified engineer available. " + " | ".join(trail), failed=True)
    _done(log_id, _after_schedule(w, slot, trail, log, "Accepted and scheduled"), {"trail": trail})


# ---- 5.3 customer authorisation and scope change
def _covered(w):
    return w.get("lam_billingbasis") in (BILL["Entitled"], BILL["Warranty"])


def _scope_extra(wid):
    """Extra scope on a covered WO by itself: 'Scope change' tasks' hours at the labour rate plus their parts at list price
    (declined scope is renamed and drops out) -> (amount, hours, [(pn, qty, amount)], text)."""
    hours, parts = 0.0, []
    for t in _q(f"msdyn_workorderservicetasks?$select=msdyn_estimatedduration,lam_parts&$filter=_msdyn_workorder_value eq {wid} "
                "and startswith(msdyn_name,'Scope change')"):
        hours += (t.get("msdyn_estimatedduration") or 0) / 60.0
        for pn, q in re.findall(r"([\w.-]+) x(\d+)", t.get("lam_parts") or ""):
            pr = _q(f"products?$select=productnumber,price&$filter=productnumber eq '{_s(pn)}'&$top=1")
            parts.append((pn, int(q), float(pr[0].get("price") or 0) * int(q) if pr else 0.0))
    amt = round(hours * LABOR_RATE + sum(p[2] for p in parts), 2)
    return amt, hours, parts, (f"extra scope: labor {hours:g} h x {LABOR_RATE:,.0f} = {hours * LABOR_RATE:,.0f}"
                                + "".join(f"; {pn} x{q} {a:,.0f}" for pn, q, a in parts))


def _role_owner(role):
    """The role's owner team ('Lam Service Manager' / 'Lam Service Coordinator') when it exists; never creates one."""
    try:
        r = _q(f"teams?$select=teamid&$filter=name eq 'Lam {_s(role)}'&$top=1")
    except Exception as e:  # noqa: BLE001 - ownership is cosmetic; the task keeps its default owner
        logging.warning("role team %s: %s", role, e)
        return {}
    return {"ownerid@odata.bind": f"/teams({r[0]['teamid']})"} if r else {}


def fs_customerauth(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    po = re.sub(r"^PO[\s#:-]*", "", (json.loads(log.get("lam_request") or "{}").get("po") or "").strip(), flags=re.I)
    if not po:
        return _done(log_id, "No customer PO number given.", failed=True)
    extra = _covered(w) and (w.get("lam_customerauth") or "").startswith("Re-authorisation requested")
    total, est = (lambda x: (x[0], x[3]))(_scope_extra(wid)) if extra else _estimate(wid)
    reauth = w.get("lam_schedulestatus") == SCHED["In Review"]
    by = _who(log)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_customerauth": f"PO {po} received {dt.date.today()}: {'extra scope ' if extra else ''}authorised up to "
                                                                 f"{total:,.0f} USD by {by}"[:100],
                                             "lam_costlimit": total})
    for t in _q(f"tasks?$select=activityid&$filter=lam_detectedby eq 'Field Service Agent' and statecode eq 0 and contains(subject,'WO {wo}')"):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"Customer re-authorised with PO {po} for {total:,.0f} USD"
                                                                    f"{' (extra scope only)' if extra else ''}. Recorded by {by}.", "statecode": 1, "statuscode": 5})
    w = _wo(wid)
    # BR: a re-authorisation keeps the engineer already booked (maybe on site) and books the extra hours after the current booking
    slot, trail = _book_extra(w, log) if extra or reauth else (None, [])
    if not slot and (not trail or trail == ["No existing engineer booking to keep."]):
        slot, trail = _schedule(w, log)
    if not slot:
        return _done(log_id, f"PO {po} recorded; no qualified engineer available. " + " | ".join(trail), failed=True)
    _done(log_id, f"Customer PO {po} {'re-authorised' if reauth else 'authorised'} up to {total:,.0f} USD ({est}). "
                  + _after_schedule(w, slot, trail, log, "Scheduled"), {"trail": trail})


def fs_scopechange(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    req = json.loads(log.get("lam_request") or "{}")
    hours, reason = float(req.get("hours") or 0), (req.get("reason") or "").strip() or "Scope change found on site"
    limit = float(w.get("lam_costlimit") or 0)
    # BQ: several parts [{productId|pn, qty}] and an optional incident type; older callers send one 'part' number
    want = [(str(x.get("pn") or "").strip(), str(x.get("productId") or "").strip(), x.get("qty")) for x in (req.get("parts") or []) if isinstance(x, dict)]
    if not want and (req.get("part") or "").strip():
        want = [(req["part"].strip(), "", 1)]
    prods = []
    for pnx, pid, qty in want:
        flt = f"productid eq {pid}" if re.fullmatch(r"[0-9a-fA-F-]{36}", pid) else f"productnumber eq '{_s(pnx)}'"
        p = _q(f"products?$select={PROD_COLS},msdyn_fieldserviceproducttype&$filter={flt}&$top=1") if pnx or pid else []
        if not p:
            return _done(log_id, f"Part {pnx or pid} not found.", failed=True)
        prods.append((p[0], max(1, int(float(qty or 1)))))
    itid = str(req.get("incidentType") or "").strip()
    it = dv("GET", f"msdyn_incidenttypes({itid})?$select=msdyn_name,msdyn_estimatedduration") if re.fullmatch(r"[0-9a-fA-F-]{36}", itid) else None
    asset_id = w.get("_msdyn_customerasset_value")
    mark = f"Extra scope (billable, customer PO): {reason}"[:2000]
    inc_tasks, inc_prods = [], []
    if it:
        inc = dv("POST", "msdyn_workorderincidents?$select=msdyn_workorderincidentid", {
            "msdyn_name": f"Scope change: {it['msdyn_name']}"[:100], "msdyn_isprimary": False, "msdyn_description": mark,
            "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_incidenttype@odata.bind": f"/msdyn_incidenttypes({itid})",
            **({"msdyn_customerasset@odata.bind": f"/msdyn_customerassets({asset_id})"} if asset_id else {})})["msdyn_workorderincidentid"]
        # Field Service copies the incident type's service tasks / products / services onto the WO: mark them extra scope
        for t in _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_name&$filter=_msdyn_workorderincident_value eq {inc}"):
            dv("PATCH", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})", {"msdyn_name": f"Scope change: {t.get('msdyn_name') or it['msdyn_name']}"[:100]})
            inc_tasks.append(t)
        for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid,msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorderincident_value eq {inc}"):
            dv("PATCH", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})", {"msdyn_disableentitlement": True, "msdyn_description": mark})
            pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber")
            inc_prods.append((pr["productnumber"], int(float(p.get("msdyn_quantity") or 1))))
        for s in _q(f"msdyn_workorderservices?$select=msdyn_workorderserviceid&$filter=_msdyn_workorderincident_value eq {inc}"):
            dv("PATCH", f"msdyn_workorderservices({s['msdyn_workorderserviceid']})", {"msdyn_disableentitlement": True, "msdyn_description": mark})
        if not inc_tasks:
            hours += (it.get("msdyn_estimatedduration") or 0) / 60.0
    plist = [(p["productnumber"], q) for p, q in prods] + inc_prods
    pn = ", ".join([f"{a} x{q}" for a, q in plist] + ([f"incident type {it['msdyn_name']}"] if it else []))
    n = len(_q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid&$filter=_msdyn_workorder_value eq {wid}")) + 1
    heavy = [a for a, _q2 in plist if PART_KG.get(a, 0) > 25]
    dv("POST", "msdyn_workorderservicetasks", {
        "msdyn_name": f"Scope change: {reason}"[:100], "msdyn_lineorder": n, "msdyn_estimatedduration": int(hours * 60),
        "msdyn_description": f"Added on site by the engineer: {reason}", "lam_parts": ", ".join(f"{a} x{q}" for a, q in plist) or None,
        "lam_safety": f"{heavy[0]} weighs {PART_KG[heavy[0]]} kg (> 25 kg): lift with the Dextro Cobot COBOT-01 [KB-2003 v2]" if heavy else None,
        "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_tasktype@odata.bind": f"/msdyn_servicetasktypes({_task_type('Corrective Repair')})"})
    # each part is its own OOB line marked extra scope, even when the same part is already on the WO under the contract
    for p, q in prods:
        line = {"msdyn_name": p["productnumber"], "msdyn_description": mark, "msdyn_disableentitlement": True, "msdyn_linestatus": 690970000,
                "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})", "msdyn_unit@odata.bind": f"/uoms({p['_defaultuomid_value']})"}
        if p.get("msdyn_fieldserviceproducttype") == 690970002:
            dv("POST", "msdyn_workorderservices", {**line, "msdyn_service@odata.bind": f"/products({p['productid']})"})
        else:
            if p.get("msdyn_fieldserviceproducttype") not in (690970000, 690970001):
                dv("PATCH", f"products({p['productid']})", {"msdyn_fieldserviceproducttype": 690970001})
            dv("POST", "msdyn_workorderproducts", {**line, "msdyn_quantity": float(q), "msdyn_estimatequantity": float(q),
                                                   "msdyn_product@odata.bind": f"/products({p['productid']})"})
    covered, by = _covered(w), _who(log)
    if covered:
        total, _h, _p, est = _scope_extra(wid)
    else:
        total, est = _estimate(wid)
    cid = w.get("_msdyn_servicerequest_value")
    if total > limit:
        over = total - limit
        case_task(cid, f"Approve scope change on WO {wo}: +{over:,.0f} USD over the authorised {limit:,.0f} USD", TASK_ENT_REVIEW, "Service Manager",
                  f"{reason}. Added {hours:g} h" + (f" and {pn}" if pn else "") + f". {'Extra scope (billable; the covered work stays on the contract)' if covered else 'Revised estimate'}: "
                  f"{est}. Customer re-authorisation drafted; work above the limit pauses until both approve. Reported by {by}.",
                  hours=8, priority=2, detected="Field Service Agent", extra=_role_owner("Service Manager"))
        c = dv("GET", f"incidents({cid})?$select=lam_caseid,_primarycontactid_value")
        who = dv("GET", f"contacts({c['_primarycontactid_value']})?$select=fullname")["fullname"] if c.get("_primarycontactid_value") else "customer"
        draft_email(cid, c.get("_primarycontactid_value"), f"Scope change on WO {wo} - re-authorisation needed (case {c['lam_caseid']})",
                    [f"Dear {who},", "", f"On site we found: {reason}.",
                     (f"The extra scope is {total:,.0f} USD (billable; the covered repair stays under your contract), {over:,.0f} USD above the "
                      f"authorised {limit:,.0f} USD." if covered else
                      f"The revised estimate is {total:,.0f} USD, {over:,.0f} USD above your PO limit of {limit:,.0f} USD."),
                     "", f"- {est}", "", f"Please send a {'PO for the extra scope' if covered else 'revised PO'} to continue. Work within the original scope continues.",
                     "", "Lam Research Field Service"], "Re-authorisation")
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["In Review"],
                                                 "lam_customerauth": f"Re-authorisation requested: {'extra scope ' if covered else ''}{total:,.0f} USD > limit {limit:,.0f} USD"[:100]})
        out = (f"Scope change on WO {wo}: {reason}; +{hours:g} h" + (f" + {pn}" if pn else "")
               + (f" -> extra scope {total:,.0f} USD (billable; covered work stays on the contract) exceeds the " if covered else f" -> revised {total:,.0f} USD exceeds the ")
               + f"{limit:,.0f} USD limit by {over:,.0f}. Re-estimate: {est}. Reported by {by}. Approval task to the Service Manager, re-authorisation drafted to {who}; WO In Review.")
    else:
        slot, trail = _schedule(w, log)
        out = (f"Scope change on WO {wo} within the {limit:,.0f} USD limit ({'extra scope' if covered else 'revised'} {total:,.0f} USD: {est}); "
               f"booking extended: {slot}. Reported by {by}.")
    agent_action(f"Scope change: WO {wo}", AGENT_WOGEN, req, out, 0.9, case_id=cid, wo_id=wid, human=None, ref=f"WO {wo}")
    _done(log_id, out)


def _kb_candidate(wid, body, prefix):
    """One knowledge candidate per WO and source: re-running a confirm updates the open draft instead of adding a row, and the
    candidate is linked to the WO (N:N). Dataverse itself keeps a root article row next to each version; lists filter isrootarticle."""
    ex = _q(f"knowledgearticles?$select=knowledgearticleid&$filter=_lam_workorder_value eq {wid} and isrootarticle eq false and statecode eq 0 "
            f"and startswith(description,'{_s(prefix)}')&$orderby=createdon desc&$top=1") if wid else []
    if ex:
        aid = ex[0]["knowledgearticleid"]
        dv("PATCH", f"knowledgearticles({aid})", {k: v for k, v in body.items() if not k.endswith("@odata.bind")})
    else:
        aid = dv("POST", "knowledgearticles?$select=knowledgearticleid", body)["knowledgearticleid"]
    if wid:
        try:
            dv("POST", f"msdyn_workorders({wid})/msdyn_msdyn_workorder_knowledgearticle/$ref",
               {"@odata.id": f"{DV}/api/data/v9.2/knowledgearticles({aid})"})
        except RuntimeError as e:
            logging.info("KB candidate %s already linked to WO %s: %s", aid, wid, str(e)[:120])
    return {"knowledgearticleid": aid}


# ---- 5.2 debrief: installed base (steward review), ComplianceQuest, SAP service confirmation, knowledge candidate, pass-down
# ---- A13 Knowledge Drafter: code gathers the evidence, the model drafts the article + pass-down, code checks it; never publishes
DEBRIEF_NOTES = ("Finding: bearing wear on the removed turbo pump. Mounting dampers inspected, no damage. "
                 "2-hour vibration soak run after the replacement; vibration within spec.")  # the engineer's mobile debrief entry (scripted for the demo)


def _a13_draft(log, w, asset, case, kb, tasks, parts, pn, labor, open_items):
    req = json.loads(log.get("lam_request") or "{}")
    notes = (req.get("notes") or DEBRIEF_NOTES).strip()
    model_name, cfg = _model(asset), asset.get("lam_configasmaintained") or ""
    src = []
    if case.get("lam_alarmid"):
        src.append({"id": "ALARM", "title": "Equipment alarm",
                    "text": f"Alarm {case.get('lam_alarmcode') or case['lam_alarmid']} on {model_name}" + (f" (configuration {cfg})" if cfg else "")
                            + f": {case.get('title') or ''}"})
    lines = []
    for t in tasks:
        lines.append(f"Task completed: {t['msdyn_name']}." + (f" {t['msdyn_description']}." if t.get("msdyn_description") else "")
                     + (f" Parts: {t['lam_parts']}." if t.get("lam_parts") else "") + (f" Safety: {t['lam_safety']}." if t.get("lam_safety") else "")
                     + (f" Quality check: {t['lam_qccheckpoint']}." if t.get("lam_qccheckpoint") else ""))
    lines += [f"Parts used: {', '.join(p['productnumber'] + ' ' + p['name'] for p in parts) or 'none'}.", f"Labor {labor:g} h.",
              f"Engineer notes: {notes}", "Open: " + "; ".join(open_items) + "."]
    src.append({"id": "DEBRIEF", "title": "Work order debrief", "text": " ".join(lines)})
    if case.get("incidentid"):
        esc = _q(f"lam_integrationlogs?$select=lam_request&$filter=_lam_incident_value eq {case['incidentid']} and lam_operation eq 'EscalatePSE'"
                 "&$orderby=createdon desc&$top=1")
        q = json.loads(esc[0].get("lam_request") or "{}").get("question") if esc else None
        if q and (case.get("lam_escalation") or "").startswith("Expert"):
            src.append({"id": "ESCALATION", "title": "Escalation to Product Support",
                        "text": f"Question: {q} Expert answer: {case['lam_escalation'].split('Guidance:', 1)[-1].strip()}"})
    kbs = [kb] if kb else []
    for k in sorted(set(re.findall(r"KB-\d{4}", " ".join(t.get("lam_safety") or "" for t in tasks))) - {kb and kb["lam_articleid"]}):
        a = _kb(k)
        if a:
            kbs.append(a)
    for a in kbs:
        paras = [p.strip() for p in _text(a.get("content")).split("\n") if p.strip()]
        for n, t in enumerate(paras[1:] or paras, 2 if len(paras) > 1 else 1):
            src.append({"id": f"{a['lam_articleid']}#p{n}", "title": f"{a['title']} ({a['lam_articleid']} {_kb_ver(a)})", "text": t})
    cite = f"{kb['lam_articleid']} {_kb_ver(kb)}" if kb else "the debrief"

    def rules():
        return {"title": f"Turbo pump vibration on {model_name}: bearing wear, replace the pump",
                "symptom": f"Alarm {case.get('lam_alarmcode') or case.get('lam_alarmid') or ''}: turbo pump vibration.",
                "cause": f"Bearing wear on {pn}; matches the prior-resolution pattern in {cite}.",
                "resolution": ["LOTO, pump down and purge.", f"Replace {pn}.", "Check the mounting dampers.", "Run a 2-hour vibration soak."],
                "verification": "Vibration within spec after the soak.", "safetyNotes": [], "appliesTo": {"model": model_name, "config": cfg},
                "passdown": {"done": ["LOTO, pump/purge", f"{pn} replaced", "dampers checked", "vibration soak in spec"], "open": open_items},
                "citations": [], "confidence": 0.8}

    inputs = {"workOrder": w["msdyn_name"], "model": model_name, "config": cfg}
    data, path, res = ai_run("A13", inputs, rules, threshold=AGENT_PACK.get("A13", {}).get("threshold", 0.6), context=src, timeout=40)
    if path == "AI":
        why = _a13_check(data, src)
        if why:
            logging.warning("A13 check failed, using template: %s", why)
            data, path = rules(), "Rules fallback"
            data["_why"] = why
    elif path == "Rules fallback":
        data["_why"] = (res.error or f"confidence {res.confidence:.2f} below threshold") if res else "AI mode off"
    data["_sources"] = src
    return data, path, res


def _a13_check(d, src):
    """Code checks on the model's draft: every step sourced, no part number or source the evidence doesn't contain."""
    unsourced = [s for s in d["resolution"] if not re.search(r"\[[A-Za-z0-9#,\- ]+\]\s*\.?$", s.strip())]
    if unsourced:
        return f"resolution step without a source: {unsourced[0][:60]}"
    have = set(re.findall(r"\b\d{3}-\d{5}-\d{3}\b", " ".join(s["text"] for s in src)))
    body = " ".join([d["title"], d["symptom"], d["cause"], d["verification"], *d["resolution"], *d["safetyNotes"],
                     *d["passdown"]["done"], *d["passdown"]["open"]])
    extra = set(re.findall(r"\b\d{3}-\d{5}-\d{3}\b", body)) - have
    if extra:
        return f"part number not in the evidence: {sorted(extra)}"
    ids = {s["id"] for s in src}
    bad = {i.strip() for grp in re.findall(r"\[([^\]]+)\]", body) for i in grp.split(",")} - ids
    return f"unknown source id in text: {sorted(bad)}" if bad else None


def fs_debrief(log_id, log, perpart=None):
    """perpart (5.4 multi-part requests, from ext/s5b): {"ib": [...], "open": [...], "cq": {part, serial, reason, failureMode, engineer}}
    replaces the fixed turbo pump steward review and the fixed failure record. None = the 5.2 path."""
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    asset = _asset(w["_msdyn_customerasset_value"])
    case = dv("GET", f"incidents({w['_msdyn_servicerequest_value']})?$select=incidentid,title,lam_caseid,lam_alarmid,lam_alarmcode,lam_escalation") if w.get("_msdyn_servicerequest_value") else {}
    bks = _q(f"bookableresourcebookings?$select=bookableresourcebookingid,name,duration,_resource_value&$filter=_msdyn_workorder_value eq {wid}")
    for b in bks:
        dv("PATCH", f"bookableresourcebookings({b['bookableresourcebookingid']})", {"BookingStatus@odata.bind": f"/bookingstatuses({_bstatus('Completed')})"})
    parts = [dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,name,price,standardcost") for p in
             _q(f"msdyn_workorderproducts?$select=_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}")]
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid&$filter=_msdyn_workorder_value eq {wid}"):
        dv("PATCH", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})", {"msdyn_linestatus": 690970001})
    labor = sum((b.get("duration") or 0) for b in bks if "COBOT" not in b["name"]) / 60.0
    eq = asset["lam_equipmentid"]
    newser = f"TP-{stable_num(wo, eq, digits=6):06d}"
    pn = parts[0]["productnumber"] if parts else "Turbo pump"
    if not perpart:
        dv("POST", "lam_ibchangereviews", {
            "lam_name": f"{eq}: {pn} replaced (WO {wo})"[:100], "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
            "lam_asset@odata.bind": f"/msdyn_customerassets({asset['msdyn_customerassetid']})", "lam_reviewstatus": IB_PENDING,
            "lam_proposedchange": f"As-maintained BOM: {pn} removed and replaced with new serial {newser} on {eq} (debrief WO {wo}).",
            "lam_conflict": (f"Steward review: the debrief's removed serial does not match the as-maintained BOM ({asset.get('lam_configasmaintained') or 'BOM'}"
                             " lists a different turbo pump serial). Confirm before the change is written to the installed base / Teamcenter.")})
    dv("PATCH", f"msdyn_customerassets({asset['msdyn_customerassetid']})", {"lam_toolstatus": TOOL_UP})
    cq = f"CQ-FR-{stable_num(wo, 'cq', digits=5):05d}"
    if perpart:
        fr = perpart["cq"]
        audit_log("ComplianceQuest", "FailureRecord", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "equipment": eq, "part": fr["part"], "removedSerial": fr["serial"], "reasonForReplacement": fr["reason"],
                   "failureMode": fr["failureMode"], "engineer": fr.get("engineer"), "alarm": case.get("lam_alarmid")},
                  {"recordId": cq, "status": "Open", "returnToFactory": True},
                  f"WO {wo}: failure record {cq} for {fr['part']} s/n {fr['serial'] or '-'} ({fr['failureMode']})"[:390] + "; RMA to factory.")
    else:
        audit_log("ComplianceQuest", "FailureRecord", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "equipment": eq, "part": pn, "failureMode": "bearing wear", "alarm": case.get("lam_alarmid")},
                  {"recordId": cq, "status": "Open", "returnToFactory": True}, f"WO {wo}: failure record {cq} for {pn} (bearing wear); RMA to factory.")
    cost = labor * LABOR_RATE + sum(float(p.get("standardcost") or 0) for p in parts)
    billable = w.get("lam_billingbasis") == BILL["Billable"]
    sc = f"SC-{stable_num(wo, 'sc', digits=7):07d}"
    xa = 0.0
    if billable:
        audit_log("SAP Service Mgmt", "ServiceConfirmation", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "laborHours": labor, "parts": [p["productnumber"] for p in parts], "billingBasis": fv(w, "lam_billingbasis")},
                  {"confirmation": sc, "costPosted": round(cost, 2), "invoice": billable},
                  f"WO {wo}: service confirmation {sc}; cost {cost:,.0f} USD posted " + ("and invoiced" if billable else f"to the contract (entitled, no invoice)"))
    else:
        # covered WO: SAP posts the standard cost (internal) to the contract; the list value is what the customer would have paid.
        # Approved extra scope ('Scope change' tasks) is billable: posted for invoicing, the WO basis becomes Mixed.
        xa = _scope_extra(wid)[0] if _covered(w) else 0.0
        listv = round(labor * LABOR_RATE + sum(float(p.get("price") or 0) for p in parts), 2)
        if xa:
            dv("PATCH", f"msdyn_workorders({wid})", {"lam_billingbasis": BILL["Mixed"]})
        audit_log("SAP Service Mgmt", "ServiceConfirmation", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"workOrder": wo, "laborHours": labor, "parts": [p["productnumber"] for p in parts],
                   "billingBasis": "Mixed" if xa else fv(w, "lam_billingbasis")},
                  {"confirmation": sc, "costPosted": round(cost, 2), "costBasis": "standard cost", "listValue": listv, "invoice": bool(xa),
                   **({"invoiceAmount": xa, "contractListValue": round(listv - xa, 2)} if xa else {})},
                  f"WO {wo}: service confirmation {sc}; standard cost {cost:,.0f} USD posted to the contract"
                  + (f"; extra scope {xa:,.0f} USD posted for invoicing (Mixed)" if xa else f" (entitled, no invoice; list value {listv:,.0f} USD)"))
    kb = _kb(w.get("lam_procedureref")) if w.get("lam_procedureref") else None
    cite = f"{kb['lam_articleid']} {_kb_ver(kb)}" if kb else "none"
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,msdyn_description,lam_parts,lam_safety,lam_qccheckpoint"
               f"&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder")
    if perpart:
        open_items = perpart["open"] + [f"{cq} RMA of the removed {perpart['cq']['part']} to the factory"]
        ib_txt = "installed base per part: " + "; ".join(perpart["ib"])
    else:
        open_items = [f"steward review of the installed base change ({pn} new serial {newser})", f"{cq} RMA of the removed {pn} to the factory"]
        ib_txt = f"installed base change {pn} -> {newser} sent to steward review"
    draft, path, res = _a13_draft(log, w, asset, case, kb, tasks, parts, pn, labor, open_items)
    model_name = _model(asset)
    article = (["Symptom: " + draft["symptom"], "Cause: " + draft["cause"], "Resolution:"]
               + [f"{i}. {s}" for i, s in enumerate(draft["resolution"], 1)]
               + (["Verification: " + draft["verification"]] if draft.get("verification") else [])
               + (["Safety:"] + [f"- {s}" for s in draft["safetyNotes"]] if draft.get("safetyNotes") else [])
               + [f"Applies to: {draft['appliesTo'].get('model') or model_name}"
                  + (f", {draft['appliesTo']['config']}" if draft["appliesTo"].get("config") else "")])
    art = _kb_candidate(wid, {
        "title": draft["title"][:160], "content": _html_body(article),
        "description": f"Candidate from debrief WO {wo} | source Debrief | {path}",
        "lam_source": KB_FROM_DEBRIEF, "lam_citations": f"{'; '.join(draft['citations']) or cite}; WO {wo} debrief; case {case.get('lam_caseid')}"[:400],
        "lam_validator": "Product Support (Dr. Elena Rossi) - must validate; the agent cannot publish",
        "lam_workorder@odata.bind": f"/msdyn_workorders({wid})",
        **({"lam_case@odata.bind": f"/incidents({w['_msdyn_servicerequest_value']})"} if w.get("_msdyn_servicerequest_value") else {})},
        f"Candidate from debrief WO {wo} |")
    agent_action(f"Knowledge Drafter: WO {wo}", AGENT_KBDRAFT, {"workOrder": wo, "sources": [s["id"] for s in draft["_sources"]]},
                 json.dumps({"articleId": art["knowledgearticleid"], "title": draft["title"], "published": False,
                             "validator": "Product Support", "checks": draft.get("_why") or "passed", "draftText": "\n".join(article)}, indent=1),
                 res.confidence if res and path == "AI" else 0.8, wo_id=wid, human=None, ref=f"WO {wo}", **ai_audit(path, res))
    pd = {k: [s.strip().rstrip(".") for s in v if s.strip()] for k, v in draft["passdown"].items()}
    dv("POST", "annotations", {"subject": f"Shift pass-down (drafted by Copilot{'' if path == 'AI' else ', template'}) - WO {wo}",
                               "notetext": "Done: " + "; ".join(pd["done"]) + ".\nOpen: " + ("; ".join(pd["open"]) or "none")
                                           + ".\nTool returned to production.",
                               "objectid_msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"})
    try:
        dv("PATCH", f"msdyn_workorders({wid})", {"msdyn_systemstatus": WO_SYS["Completed"]})
    except RuntimeError as e:
        logging.warning("WO complete failed: %s", e)
    _done(log_id, f"Debrief WO {wo}: {len(bks)} booking(s) completed, {labor:g} h labor; {ib_txt}; "
                  f"ComplianceQuest {cq}; SAP {sc} ({'invoiced' if billable else 'mixed: extra scope invoiced, the rest on the contract' if xa else 'entitled, no invoice'}); knowledge candidate drafted citing {cite} "
                  "(validator required); pass-down note; tool Up.", {"articleId": art["knowledgearticleid"]})


# ---- 5.5 warranty claim on actuals -> ComplianceQuest NCR
def fs_validatewarranty(log_id, log):
    cl_id = log["_lam_warrantyclaim_value"]
    cl = dv("GET", f"lam_warrantyclaims({cl_id})?$select=lam_name,lam_parts,lam_failurecontext,lam_laborhours,_lam_workorder_value,_lam_asset_value")
    w = _wo(cl["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    ent = dv("GET", f"entitlements({w['_lam_entitlement_value']})?$select=name,lam_includedlaborparts,description") if w.get("_lam_entitlement_value") else {}
    included = (ent.get("lam_includedlaborparts") or "").lower()
    lines, credit, claimed, rejected = [], 0.0, [], []
    for p in _q(f"msdyn_workorderproducts?$select=msdyn_quantity,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
        pr = dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber,name,price")
        q = float(p.get("msdyn_quantity") or 1)
        life = PART_LIFE.get(pr["productnumber"])
        if pr["productnumber"] in (cl.get("lam_parts") or "") and life and life["actual"] < 0.5 * life["rated"]:
            amt = float(pr.get("price") or 0) * q
            credit += amt
            claimed.append(pr["productnumber"])
            lines.append(f"COVERED {pr['productnumber']} {pr['name']} x{q:g}: failed at {life['actual']:,} of {life['rated']:,} rated {life['unit']} "
                         f"({life['actual'] / life['rated']:.0%}) per EI usage -> premature failure, warranty credit {amt:,.0f} USD")
        elif "consumable" in included:
            rejected.append(pr["productnumber"])
            lines.append(f"NOT CLAIMABLE {pr['productnumber']} {pr['name']} x{q:g}: PM consumable already covered by {ent.get('name')} ({ent.get('lam_includedlaborparts')})")
        else:
            rejected.append(pr["productnumber"])
            lines.append(f"NOT COVERED {pr['productnumber']} {pr['name']} x{q:g}: no premature-failure evidence")
    bks = _q(f"bookableresourcebookings?$select=name,duration&$filter=_msdyn_workorder_value eq {wid}")
    actual_h = sum((b.get("duration") or 0) for b in bks) / 60.0 or float(cl.get("lam_laborhours") or 0)
    fail_h = sum(PART_LIFE[p]["laborHours"] for p in claimed)
    if fail_h:
        credit += fail_h * LABOR_RATE
        lines.append(f"COVERED labor {fail_h:g} h of {actual_h:g} h actual (bookings: {', '.join(b['name'] for b in bks)}): replacement of the failed part, "
                     f"{fail_h * LABOR_RATE:,.0f} USD")
    if actual_h - fail_h > 0:
        lines.append(f"NOT CLAIMABLE labor {actual_h - fail_h:g} h: preventative maintenance labor under {ent.get('name') or 'the contract'}")
    decision = "Covered" if claimed and not rejected and actual_h <= fail_h else ("Partially Covered" if claimed else "Not Covered")
    text = f"{decision}: credit {credit:,.0f} USD.\n" + "\n".join(lines)
    seed_ctx = (cl.get("lam_failurecontext") or "").split("\n\nValidation")[0]
    dv("PATCH", f"lam_warrantyclaims({cl_id})", {"lam_decision": CLAIM_DECISION[decision], "lam_claimstatus": CLAIM_STATUS["Decided"],
                                                 "lam_failurecontext": f"{seed_ctx}\n\nValidation (Field Service Agent, {dt.date.today()}): {text}"})
    agent_action(f"Warranty validation: {cl['lam_name']}", AGENT_WOGEN, {"claim": cl["lam_name"], "workOrder": wo, "parts": cl.get("lam_parts")},
                 text, 0.9, wo_id=wid, human=None, ref=cl["lam_name"])
    safety = re.search(r"pinch\w* fingers|injur\w+", w.get("msdyn_workordersummary") or "", re.I)
    new_log("ComplianceQuest", "CreateNCR", {"lam_warrantyclaim": ("lam_warrantyclaims", cl_id), "lam_workorder": ("msdyn_workorders", wid)},
            {"claim": cl["lam_name"], "workOrder": wo, "parts": claimed, "failure": seed_ctx,
             "evidence": [ln for ln in lines if ln.startswith("COVERED") and "labor" not in ln],
             "safetyEvent": safety.group(0) if safety else None, "disposition": "Decon, then return to factory for quality investigation"},
            state=f"Claim {cl['lam_name']} {decision}: raising the non-conformance in ComplianceQuest.")
    _done(log_id, f"Claim {cl['lam_name']} validated on WO {wo} actuals: {text.replace(chr(10), ' | ')}")


def mock_cq_createncr(req, fx):
    ncr = f"NCR-{stable_num(req['claim'], req['workOrder'], digits=6):06d}"
    out = {"ncrId": ncr, "status": "Open - Investigation", "disposition": req.get("disposition"), "parts": req.get("parts")}
    if req.get("safetyEvent"):
        out["ehsId"] = f"EHS-{stable_num(req['workOrder'], 'ehs', digits=5):05d}"
        out["ehsType"] = "Near miss / minor injury: " + req["safetyEvent"]
    return 201, out


def apply_cq_createncr(log, req, res):
    ids = res["ncrId"] + (f"; {res['ehsId']}" if res.get("ehsId") else "")
    dv("PATCH", f"lam_warrantyclaims({log['_lam_warrantyclaim_value']})", {"lam_cqncrid": ids[:100]})
    return (f"ComplianceQuest {res['ncrId']} opened for {', '.join(res.get('parts') or [])} ({res['disposition']})"
            + (f"; EHS event {res['ehsId']} ({res['ehsType']})" if res.get("ehsId") else "") + f". Claim {req['claim']} updated.")[:400]


MOCKS.update({"cq.createncr": mock_cq_createncr})
BUILDERS.update({"cq.createncr": build_from_request})
APPLY.update({"cq.createncr": apply_cq_createncr})


# 5.6 field change / PCN campaign: Teamcenter where-used on the as-maintained BOM -> affected vs already-compliant tools ->
# one Lam-funded campaign work order per affected tool in the customer's confirmed window; compliance tracked on the notice.
AGENT_FIELDCHANGE = 520000009
FC_STATUS = {"Draft": 520000000, "Customer Confirmation": 520000001, "Scheduled": 520000002, "In Progress": 520000003, "Complete": 520000004}


def _fc(fc_id):
    return dv("GET", f"lam_fieldchanges({fc_id})?$select=lam_name,lam_pcn,lam_criteria,lam_affectedtools,lam_customertiming,lam_fcstatus,lam_compliancepct")


FC_TEST_FCO = "FCO-2026-131"  # ZZ- test notices (copies of PCN-6001) re-run this change on ZZ test tools


def _fc_zz(name):
    return str(name or "").strip().upper().startswith("ZZ")


def _fc_change(fc):
    """(fixture key, Teamcenter change) for a notice: by notice name; a ZZ- test notice uses the FCO named in its criteria, else FC_TEST_FCO."""
    chs = FIXTURES.get("teamcenter.whereused", {}).get("changes", {})
    name = fc.get("lam_name") or ""
    if name in chs:
        return name, chs[name]
    if _fc_zz(name):
        m = re.search(r"FCO-\d{4}-\d+", fc.get("lam_criteria") or "")
        for fco in ([m.group(0)] if m else []) + [FC_TEST_FCO]:
            k = next((k for k, c in chs.items() if c.get("fco") == fco), None)
            if k:
                return k, chs[k]
    return None, None


def _fc_tool_is_test(a):
    return _fc_zz(a.get("lam_equipmentid")) or _fc_zz(a.get("msdyn_name"))


def _fc_compliance(fc_id, tools):
    """One compliance rule (5.F): Teamcenter already COMPLIANT, or AFFECTED with a verified (S5bFCVerify -> lam_fcverified) campaign WO.
    tools = where-used result rows. -> (compliant, in scope, pct)."""
    aff = {t["equipmentId"] for t in tools if t.get("status") == "AFFECTED"}
    ok = sum(1 for t in tools if t.get("status") == "COMPLIANT")
    ver = set()
    for w in _q(f"msdyn_workorders?$select=lam_fcverified,_msdyn_customerasset_value&$filter=_lam_fieldchange_value eq {fc_id} and lam_fcverified ne null"):
        if w.get("_msdyn_customerasset_value"):
            eq = dv("GET", f"msdyn_customerassets({w['_msdyn_customerasset_value']})?$select=lam_equipmentid").get("lam_equipmentid")
            if eq in aff:
                ver.add(eq)
    scope = len(aff) + ok
    done = ok + len(ver)
    return done, scope, (round(100.0 * done / scope, 1) if scope else 0)


def fs_findaffected(log_id, log):
    fc_id = log["_lam_fieldchange_value"]
    fc = _fc(fc_id)
    key, ch = _fc_change(fc)
    if not ch:
        return _done(log_id, f"{fc['lam_name']}: no released change in Teamcenter for this notice.", failed=True)
    allt = _q(f"msdyn_customerassets?$select={ASSET_COLS},lam_serial&$filter=lam_equipmentid ne null")
    test = _fc_zz(fc["lam_name"])
    pool = [a for a in allt if _fc_tool_is_test(a) == test]
    cand = [a for a in pool if _model(a) == ch["appliesTo"]["model"]]
    if test and not cand:  # no ZZ test tool of the change's model: re-test on every ZZ test tool (Teamcenter still checks the configuration)
        cand = pool
    tools = [{"equipmentId": a["lam_equipmentid"], "serial": a.get("lam_serial") or a["msdyn_name"], "account": fv(a, "_msdyn_account_value"),
              "fab": fv(a, "_msdyn_functionallocation_value"), "configAsMaintained": a.get("lam_configasmaintained"),
              "toolStatus": fv(a, "lam_toolstatus")} for a in cand]
    new_log("Teamcenter", "WhereUsed", {"lam_fieldchange": ("lam_fieldchanges", fc_id)},
            {"change": fc["lam_name"], "changeKey": key, "fco": ch["fco"], "model": ch["appliesTo"]["model"], "tools": tools},
            state=f"{fc['lam_name']}: checking the as-maintained BOM of {len(tools)} {ch['appliesTo']['model']} tools in Teamcenter.")
    _done(log_id, f"Scanned {len(allt)} tools in the installed base: {len(tools)} {ch['appliesTo']['model']} tools sent to Teamcenter "
                  f"({ch['fco']}) for an as-maintained BOM check.")


def mock_teamcenter_whereused(req, fx):
    ch = fx["changes"].get(req.get("changeKey") or req["change"])
    if not ch:
        return 404, {"error": "CHANGE_NOT_FOUND", "change": req["change"]}
    ap, out = ch["appliesTo"], []
    for t in req.get("tools", []):
        rec = fx.get("asMaintained", {}).get(t["equipmentId"], {})
        bom = rec.get("bom", ap["baseBom"])
        row = {**t, "bomRevision": bom, "installedUpgrades": rec.get("installedUpgrades")}
        if not (t.get("configAsMaintained") or "").strip():
            row.update(status="NOT_APPLICABLE", reason="No configuration on record: check the tool before ruling it out.")
        elif (t.get("configAsMaintained") or "").lower() != ap["config"].lower():
            row.update(status="NOT_APPLICABLE", reason=f"Configuration {t.get('configAsMaintained') or '-'} is outside the change ({ap['config']}).")
        elif bom >= ap["fixedInBom"]:
            row.update(status="COMPLIANT", reason=f"Already compliant: BOM revision {bom}" + (f", {rec['installedUpgrades']}" if rec.get("installedUpgrades") else "") + ".")
        else:
            row.update(status="AFFECTED", reason=f"BOM revision {bom} has the old part; change needed (fixed in revision {ap['fixedInBom']})." + (f" {rec['note']}" if rec.get("note") else ""))
        out.append(row)
    return 200, {"change": req["change"], "fco": ch["fco"], "released": ch.get("released"), "title": ch["title"], "reason": ch["reason"], "kit": ch["kit"],
                 "hoursPerTool": ch["hoursPerTool"], "engineers": ch["engineers"], "appliesTo": ap, "tools": out}


def apply_teamcenter_whereused(log, req, res):
    fc_id = log["_lam_fieldchange_value"]
    aff = [t for t in res["tools"] if t["status"] == "AFFECTED"]
    ok = [t for t in res["tools"] if t["status"] == "COMPLIANT"]
    na = [t for t in res["tools"] if t["status"] == "NOT_APPLICABLE"]
    ap = res["appliesTo"]
    crit = (f"{res['fco']} {res['title']}. Why: {res['reason']}\nApplies to: {ap['model']}, {ap['config']}, as-maintained BOM before revision {ap['fixedInBom']} "
            f"(Teamcenter where-used).\nKit: {res['kit']}; {res['hoursPerTool']} h x {res['engineers']} engineers per tool.")
    _, _, pct = _fc_compliance(fc_id, res["tools"])
    dv("PATCH", f"lam_fieldchanges({fc_id})", {"lam_affectedtools": " ".join(t["equipmentId"] for t in aff), "lam_criteria": crit,
                                               "lam_compliancepct": pct, "lam_fcstatus": FC_STATUS["Customer Confirmation"]})
    lines = [f"{t['status'].replace('_', ' ')} {t['equipmentId']} {t['serial']} ({t['account']}, {t['fab']}): {t['reason']}" for t in res["tools"]]
    agent_action(f"Field change scope: {req['change']}", AGENT_FIELDCHANGE, {"change": req["change"], "fco": res["fco"], "candidates": len(res["tools"])},
                 f"{len(aff)} affected, {len(ok)} already compliant, {len(na)} not applicable.\n" + "\n".join(lines), 0.94, human=None,
                 ref=req["change"], fc_id=fc_id)
    return (f"Teamcenter {res['fco']}: {len(aff)} of {len(res['tools'])} {ap['model']} tools affected "
            f"({', '.join(t['equipmentId'] for t in aff)}); {len(ok)} already compliant ({', '.join(t['equipmentId'] for t in ok) or '-'}). "
            f"Compliance {pct:g}%.")[:400]


def _quarter(text):
    m = re.search(r"Q([1-4])\s*(\d{4})", text or "")
    if not m:
        start = dt.date.today() + dt.timedelta(days=30)
        return start, start + dt.timedelta(days=90)
    q, y = int(m.group(1)), int(m.group(2))
    start = dt.date(y, 3 * q - 2, 1)
    end = (dt.date(y + (q == 4), (3 * q) % 12 + 1, 1)) - dt.timedelta(days=1)
    return start, end


def fs_createcampaignwos(log_id, log):
    fc_id = log["_lam_fieldchange_value"]
    fc = _fc(fc_id)
    eqs = (fc.get("lam_affectedtools") or "").split()
    if not eqs:
        return _done(log_id, f"{fc['lam_name']}: no affected tools yet - run Find affected tools first.", failed=True)
    _, ch = _fc_change(fc)
    if not ch:
        return _done(log_id, f"{fc['lam_name']}: no released change in Teamcenter for this notice.", failed=True)
    # campaign WOs need the customer's confirmed window (S5bFCWindow records it as "...; recorded by <user>")
    if "recorded by" not in (fc.get("lam_customertiming") or "").lower():
        return _done(log_id, f"{fc['lam_name']}: the customer hasn't confirmed the window yet. No work orders created.", failed=True)
    test = _fc_zz(fc["lam_name"])
    start, end = _quarter(fc.get("lam_customertiming"))
    slot = max(7, ((end - start).days - 14) // max(len(eqs), 1))
    # priority as for other FS WOs (_priority): normal; the tool ranked first by Prioritize tools (lam_affectedtools order) gets High
    ranked = bool(dv("GET", f"lam_fieldchanges({fc_id})?$select=lam_priorityrank").get("lam_priorityrank"))
    pri_norm, pri_top = _priority(), (_priority("Expedite") if ranked else None)
    wot = _by_name("msdyn_workordertypes", "msdyn_workordertypeid", "Field Change", {"msdyn_incidentrequired": False})
    inc = _by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", "Field Change", {"msdyn_defaultworkordertype@odata.bind": f"/msdyn_workordertypes({wot})"})
    tt = _task_type("Field Change Install")
    have = {w["_msdyn_customerasset_value"]: w["msdyn_name"] for w in
            _q(f"msdyn_workorders?$select=msdyn_name,_msdyn_customerasset_value&$filter=_lam_fieldchange_value eq {fc_id}")}
    made, kept = [], []
    for i, eq in enumerate(eqs):
        a = _q(f"msdyn_customerassets?$select={ASSET_COLS}&$filter=lam_equipmentid eq '{_s(eq)}'&$top=1")
        if not a:
            continue
        a = a[0]
        if test and not _fc_tool_is_test(a):  # a ZZ- test notice only creates WOs on ZZ test tools
            continue
        if a["msdyn_customerassetid"] in have:
            kept.append(have[a["msdyn_customerassetid"]])
            continue
        ws = start + dt.timedelta(days=7 + i * slot)
        we = ws + dt.timedelta(days=max(2, int(ch["hoursPerTool"] // 8) + 1))
        cur, pl = _usd(a["_msdyn_account_value"])
        wno = str(_next_free("msdyn_workorders", "msdyn_name", 36001))
        body = {"msdyn_name": wno, "msdyn_workordersummary": f"{fc['lam_name']} field change on {eq}: {ch['title']}. {ch['reason']}"[:4000],
                "msdyn_instructions": f"{FS_SIG} for campaign {fc['lam_name']} ({ch['fco']}). Lam-funded; customer window {fc.get('lam_customertiming') or ''}.",
                "lam_entitlementstatus": ENT_ST["Covered"], "lam_billingbasis": BILL["Entitled"], "lam_schedulestatus": SCHED["Released"],
                "lam_procedureref": ch["fco"], "msdyn_timefrompromised": f"{ws.isoformat()}T16:00:00Z", "msdyn_timetopromised": f"{we.isoformat()}T16:00:00Z"}
        for attr, es, rid in (("msdyn_serviceaccount", "accounts", a["_msdyn_account_value"]), ("msdyn_billingaccount", "accounts", a["_msdyn_account_value"]),
                              ("msdyn_pricelist", "pricelevels", pl), ("transactioncurrencyid", "transactioncurrencies", cur),
                              ("msdyn_workordertype", "msdyn_workordertypes", wot), ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc),
                              ("msdyn_customerasset", "msdyn_customerassets", a["msdyn_customerassetid"]),
                              ("msdyn_functionallocation", "msdyn_functionallocations", a.get("_msdyn_functionallocation_value")),
                              ("lam_fieldchange", "lam_fieldchanges", fc_id),
                              ("msdyn_priority", "msdyn_priorities", (pri_top if i == 0 else None) or pri_norm)):
            _bind(body, "msdyn_workorder", attr, es, rid)
        wid = dv("POST", "msdyn_workorders?$select=msdyn_workorderid", {k: v for k, v in body.items() if v is not None})["msdyn_workorderid"]
        dv("POST", "msdyn_workorderservicetasks", {"msdyn_name": f"Install {ch['kit']} per {ch['fco']}"[:100], "msdyn_lineorder": 1,
                                                   "msdyn_estimatedduration": int(ch["hoursPerTool"] * 60), "msdyn_description": ch["reason"],
                                                   "lam_skills": ch["skill"], "lam_headcount": ch["engineers"], "lam_parts": f"{ch['kit']} x{ch['kitPerTool']}",
                                                   "lam_safety": ch["safety"], "lam_qccheckpoint": ch["qc"],
                                                   "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
                                                   "msdyn_tasktype@odata.bind": f"/msdyn_servicetasktypes({tt})"})
        made.append(f"WO {wno} {eq} {ws:%d %b}-{we:%d %b %Y}")
    dv("PATCH", f"lam_fieldchanges({fc_id})", {"lam_fcstatus": FC_STATUS["Scheduled"]})
    aid = agent_action(f"Campaign work orders: {fc['lam_name']}", AGENT_WOGEN, {"change": fc["lam_name"], "tools": eqs, "window": fc.get("lam_customertiming")},
                 f"{len(made)} campaign work order(s) in the customer's window {start:%d %b} - {end:%d %b %Y}, Lam-funded (entitled), "
                 f"{ch['hoursPerTool']} h x {ch['engineers']} engineers each, kit {ch['kit']} x{ch['kitPerTool']}:\n" + "\n".join(made)
                 + (f"\nAlready created: {', '.join(kept)}" if kept else ""), 0.92, human=HUMAN["Accepted"], ref=fc["lam_name"], fc_id=fc_id)
    # decision D3: the coordinator's "Create campaign work orders" click is the acceptance
    if isinstance(aid, dict) and aid.get("lam_agentactionid"):
        _decide_as(log, aid["lam_agentactionid"], {"lam_humandecision": HUMAN["Accepted"],
                                                   "lam_reviewnote": f"Accepted by {_who(log)} {dt.date.today()}: Create campaign work orders"[:400]})
    _done(log_id, f"{fc['lam_name']}: {len(made)} campaign WO(s) created in {fc.get('lam_customertiming') or 'the agreed window'}: "
                  + "; ".join(made) + (f". Already there: {', '.join(kept)}" if kept else "") + ".")


MOCKS.update({"teamcenter.whereused": mock_teamcenter_whereused})
BUILDERS.update({"teamcenter.whereused": build_from_request})
APPLY.update({"teamcenter.whereused": apply_teamcenter_whereused})


# ------------------------------------------------------------------ Act V (5.2): escalation to product support in Microsoft Teams
# The engineer asks from the case; the agent packages the context (alarm, tool, coverage, WO, diagnosis) into an Adaptive Card that the
# "Lam PSE Escalation" flow posts to Lam Product Support > Etch Escalations and waits on. The answer comes back on /api/teams/callback and
# is written to the case (and WO) timeline plus the case's Escalation field.
PSE_CHANNEL = "Lam Product Support > Etch Escalations"
PSE_VERDICT = {"proceed": "Proceed with the proposed fix", "change": "Change the fix", "swarm": "Swarm: join a call now"}
PSE_QUESTION = ("Turbo pump replaced per the cited article, but PM2 vibration is still 9.1 mm/s RMS after the soak (limit 7.1). "
                "Foreline and mounting look fine. Is there a known issue on this tool or software level?")


def _post_flow(url, payload):
    attempts = []
    for n in range(1, MAX_ATTEMPTS + 1):
        t0 = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                                              headers={"Content-Type": "application/json"}), timeout=30)
            status, body = r.status, r.read().decode()[:500]
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read().decode()[:500]
        except urllib.error.URLError as e:
            status, body = 0, str(e)
        attempts.append({"attempt": n, "httpStatus": status, "durationMs": int((time.time() - t0) * 1000), "body": body})
        if 200 <= status < 300 or n == MAX_ATTEMPTS:
            return status, attempts
        time.sleep(2 ** n)


def _pse_card(c, asset, w, engineer, trouble, question, link, checked=None):
    tool = f"{asset['lam_equipmentid']} ({_model(asset)})" if asset else "-"
    facts = [{"title": "Case", "value": f"{c.get('lam_caseid') or ''} - {fv(c, '_customerid_value') or ''}"},
             {"title": "Tool", "value": tool}]
    if c.get("lam_alarmid"):
        facts.append({"title": "Alarm", "value": f"{c['lam_alarmid']} {c.get('lam_alarmcode') or ''} at {c.get('lam_alarmtime') or ''}"})
    if w:
        facts.append({"title": "Work order", "value": f"{w['msdyn_name']} - {fv(w, 'lam_billingbasis') or ''}" + (f", {engineer} on site" if engineer else "")})
    tried = []
    if trouble:
        conf = int(round((trouble.get("lam_confidence") or 0) * 100))
        tried = [l for l in (trouble.get("lam_output") or "").split("\n") if l.strip()][:4]
        facts.append({"title": "Agent diagnosis", "value": f"Troubleshooter {conf}% confidence"})
    if checked:
        # escalated from the WO Field desk: the engineer's last Ask / AI expert answer is what the agent already checked
        tried = [l.strip() for l in str(checked).split("\n") if l.strip()][:6]
    return {
        "type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.4",
        "body": [
            {"type": "TextBlock", "text": f"Lam Field Service Agent on behalf of {engineer or 'the field engineer'}", "size": "Small",
             "isSubtle": True, "wrap": True, "spacing": "None"},
            {"type": "TextBlock", "text": "FIELD ESCALATION", "size": "Small", "weight": "Bolder", "color": "Accent", "spacing": "Small"},
            {"type": "TextBlock", "text": c.get("title") or "Field escalation", "size": "Large", "weight": "Bolder", "wrap": True, "spacing": "Small"},
            {"type": "FactSet", "facts": facts},
            {"type": "Container", "style": "emphasis", "bleed": False, "items": [
                {"type": "TextBlock", "text": f"{engineer or 'The field engineer'} asks", "weight": "Bolder", "size": "Small"},
                {"type": "TextBlock", "text": question, "wrap": True}]},
            *([{"type": "TextBlock", "text": "What the agent already checked", "weight": "Bolder", "size": "Small", "spacing": "Medium"},
               {"type": "TextBlock", "text": "\n".join("- " + t for t in tried), "wrap": True, "isSubtle": True, "size": "Small"}] if tried else []),
            {"type": "Input.ChoiceSet", "id": "verdict", "label": "Your call", "style": "expanded", "value": "change", "isRequired": True,
             "choices": [{"title": v, "value": k} for k, v in PSE_VERDICT.items()]},
            {"type": "Input.Text", "id": "guidance", "label": "Guidance for the engineer", "isMultiline": True, "isRequired": True,
             "placeholder": "What to check or change; cite the bulletin or FCO if there is one"}],
        "actions": [{"type": "Action.Submit", "title": "Send to the field engineer", "style": "positive"},
                    {"type": "Action.OpenUrl", "title": "Open case in Dynamics 365", "url": link}]}


def fs_escalatepse(log_id, log):
    cid = log["_lam_incident_value"]
    req = json.loads(log.get("lam_request") or "{}")
    from_wo = bool(req.get("fromWorkOrder") and log.get("_lam_workorder_value"))
    question = (req.get("question") or ("" if from_wo else PSE_QUESTION)).strip()
    if not question:
        return _done(log_id, "Type the question for product support first.", failed=True)
    url = env_value("lam_TeamsFlowUrl")
    if not url:
        return _done(log_id, "Teams escalation flow URL (env var lam_TeamsFlowUrl) not set: run provision/provision_teams.py.", failed=True)
    c = dv("GET", f"incidents({cid})?$select=title,lam_caseid,lam_alarmid,lam_alarmcode,lam_alarmtime,_lam_asset_value,_customerid_value")
    asset = _asset(c["_lam_asset_value"]) if c.get("_lam_asset_value") else None
    ws = ([dv("GET", f"msdyn_workorders({log['_lam_workorder_value']})?$select=msdyn_workorderid,msdyn_name,lam_billingbasis")] if from_wo else
          _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,lam_billingbasis&$filter=_msdyn_servicerequest_value eq {cid}&$top=1"))
    w = ws[0] if ws else None
    engineer = ""
    if w:
        bks = _q(f"bookableresourcebookings?$select=name,_resource_value&$filter=_msdyn_workorder_value eq {w['msdyn_workorderid']}&$orderby=starttime asc")
        engineer = next((fv(b, "_resource_value") for b in bks if "COBOT" not in (b.get("name") or "")), "") or ""
    tr = _q(f"lam_agentactions?$select=lam_output,lam_confidence&$filter=_lam_incident_value eq {cid} and lam_agent eq {AGENT_TROUBLE}"
            "&$orderby=createdon desc&$top=1")
    link = f"{DV}/main.aspx?pagetype=entityrecord&etn=incident&id={cid}"
    card = _pse_card(c, asset, w, engineer, tr[0] if tr else None, question, link, (req.get("checked") or None) if from_wo else None)
    payload = {"logId": log_id, "card": json.dumps(card), "callbackUrl": f"{PUBLIC_BASE}/api/teams/callback?code={urllib.parse.quote(KEY)}",
               "updateMessage": "Answer sent to the field engineer and written to the case timeline."}
    dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Acknowledged"], "lam_correlationid": log_id,
                                                   "lam_endpoint": f"Microsoft Teams: {PSE_CHANNEL} (Lam PSE Escalation flow, Flow bot)"})
    status, attempts = _post_flow(url, payload)
    ok = 200 <= status < 300
    at = dt.datetime.utcnow().strftime("%H:%M")
    dv("PATCH", f"lam_integrationlogs({log_id})", {
        "lam_logstatus": LOG["Acknowledged"] if ok else LOG["Failed"], "lam_httpstatus": status, "lam_retrycount": len(attempts) - 1,
        "lam_request": json.dumps({"question": question, "engineer": engineer, "channel": PSE_CHANNEL, "card": card}, indent=1),
        "lam_response": json.dumps({"attempts": attempts}, indent=2),
        "lam_businessstate": (("Posted to " + PSE_CHANNEL.replace(" > ", " \u25b8 ") + "; waiting for a product support engineer." if from_wo else
                               f"Posted to {PSE_CHANNEL} at {at} UTC with the full case context; waiting for a product support engineer.") if ok
                              else f"Could not start the Teams escalation flow (HTTP {status}).")})
    if ok:
        note = {"subject": f"Escalated to product support in Teams ({PSE_CHANNEL})",
                "notetext": f"{engineer or 'Field engineer'} asked: {question}\n\nPackaged by the Field Service Agent: alarm, tool, coverage, work order "
                            "and the Troubleshooter's diagnosis."}
        dv("POST", "annotations", {**note, "objectid_incident@odata.bind": f"/incidents({cid})"})


def complete_escalation(m):
    """Callback from the Lam PSE Escalation flow when an engineer answers the card in Teams."""
    log_id = m["logId"]
    log = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus,lam_request,_lam_incident_value,_lam_workorder_value")
    if log.get("lam_logstatus") == LOG["Completed"]:
        return
    req = json.loads(log.get("lam_request") or "{}")
    r = m.get("responder") or {}
    who = r.get("displayName") or r.get("email") or r.get("userPrincipalName") or "Product support engineer"
    data = m.get("data") or {}
    verdict = PSE_VERDICT.get(data.get("verdict"), data.get("verdict") or "Answered")
    guidance = (data.get("guidance") or "").strip()
    cid = log["_lam_incident_value"]
    text = f"{who} ({PSE_CHANNEL}): {verdict}.\n{guidance}\n\nQuestion: {req.get('question') or ''}"
    dv("POST", "annotations", {"subject": f"Product support answer (Teams): {verdict}"[:200], "notetext": text,
                               "objectid_incident@odata.bind": f"/incidents({cid})"})
    ws = ([dv("GET", f"msdyn_workorders({log['_lam_workorder_value']})?$select=msdyn_workorderid,msdyn_name")] if log.get("_lam_workorder_value") else
          _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=_msdyn_servicerequest_value eq {cid}&$top=1"))
    if ws:
        dv("POST", "annotations", {"subject": f"Product support guidance for the engineer - WO {ws[0]['msdyn_name']}"[:200], "notetext": text,
                                   "objectid_msdyn_workorder@odata.bind": f"/msdyn_workorders({ws[0]['msdyn_workorderid']})"})
    dv("PATCH", f"incidents({cid})", {"lam_escalation": f"Expert: {who} (Lam Product Support, via Teams)\nCall: {verdict}\nGuidance: {guidance}"})
    dv("PATCH", f"lam_integrationlogs({log_id})", {
        "lam_logstatus": LOG["Completed"], "lam_httpstatus": 200, "lam_businessstate": f"Answered by {who} in Teams: {verdict}. {guidance}"[:400],
        "lam_response": json.dumps({"responder": r, "data": data, "responseTime": m.get("responseTime")}, indent=1)})


# ------------------------------------------------------------------ A12 Lam Troubleshooter (Copilot Studio) - Option B
# Copilot Studio calls /api/kb/search and runs generative answers over the returned passages only; the access rules live here
# (same as A09 / WO agents): export-controlled never, customer-restricted only on that customer's WO, agent drafts never.
def _wo_by_name(name):
    r = _q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,_msdyn_serviceaccount_value,_msdyn_customerasset_value,"
           f"_msdyn_servicerequest_value&$filter=msdyn_name eq '{_s(name)}'&$top=1") if name else []
    return r[0] if r else None


NO_DEVICE_POLICY = 520000002  # account.lam_mobiledevicepolicy "No device allowed at the tool" (provision/gap_offline.py)


def kb_search(body):
    q = (body.get("question") or "").strip()
    if not q:
        return 400, {"error": "question required"}
    w = _wo_by_name((body.get("workOrder") or "").strip())
    acct = (w or {}).get("_msdyn_serviceaccount_value")
    if acct:
        pol = dv("GET", f"accounts({acct})?$select=name,lam_mobiledevicepolicy")
        if pol.get("lam_mobiledevicepolicy") == NO_DEVICE_POLICY:
            msg = (f"{pol['name']} does not allow devices at the tool (Mobile Device Policy: {fv(pol, 'lam_mobiledevicepolicy')}). "
                   f"Knowledge for WO {w['msdyn_name']} is not delivered to a device at the tool: brief the engineer before going into the fab, "
                   "or escalate to product support.")
            agent_action(f"Troubleshooter (Copilot Studio): {w['msdyn_name']}", AGENT_TROUBLE, {"question": q, "workOrder": body.get("workOrder")},
                         f"[REFUSED] device policy: {msg}", 0.99, wo_id=w["msdyn_workorderid"], case_id=w.get("_msdyn_servicerequest_value"),
                         human=None, ref=f"WO {w['msdyn_name']}")
            return 200, {"workOrder": w["msdyn_name"], "customer": pol["name"], "equipment": fv(w, "_msdyn_customerasset_value"),
                         "answerable": False, "refused": msg, "filtered": [],
                         "results": [{"Title": "[POLICY] Mobile device policy", "Content": msg, "ContentLocation": "", "id": "POLICY"}]}
    words = {x if len(x) <= 6 else x[:6] for x in re.findall(r"[a-z0-9]{4,}", q.lower()) if x not in STOP} | set(PART_RE.findall(q))
    hits, filtered, seen = [], [], set()
    for a in _q("knowledgearticles?$select=knowledgearticleid,title,content,description,lam_articleid,lam_accessrestriction,"
                "_lam_restrictedaccount_value&$filter=lam_articleid ne null"):
        if a["lam_articleid"] in seen:
            continue
        seen.add(a["lam_articleid"])
        paras = [p.strip() for p in _text(a.get("content")).split("\n") if p.strip()]
        title = a["title"].lower()
        scored = [(sum(1 for x in words if x in p.lower() or x in title), sum(1 for x in words if x in p.lower()), i, p) for i, p in enumerate(paras)]
        if max((s for s, _, _, _ in scored), default=0) < 3:
            continue
        acc = fv(a, "lam_accessrestriction")
        if acc == "Export Control":
            filtered.append({"id": a["lam_articleid"], "reason": "export-controlled"})
            continue
        if acc == "Customer" and a.get("_lam_restrictedaccount_value") != acct:
            filtered.append({"id": a["lam_articleid"], "reason": "restricted to another customer" if w else "customer-restricted (no work order given)"})
            continue
        ref = f"{a['lam_articleid']} {_kb_ver(a)}"
        url = f"{DV}/main.aspx?pagetype=entityrecord&etn=knowledgearticle&id={a['knowledgearticleid']}"
        for s, own, i, p in scored:
            if own >= 1:
                hits.append((s * 10 + own, {"Title": f"[{ref}] {a['title']}", "Content": p, "ContentLocation": url, "id": ref}))
    hits.sort(key=lambda h: -h[0])
    results = [h for _, h in hits[:3]]  # Copilot Studio's generative answers node only uses the first three records
    out = {"workOrder": (w or {}).get("msdyn_name"), "customer": fv(w, "_msdyn_serviceaccount_value") if w else None,
           "equipment": fv(w, "_msdyn_customerasset_value") if w else None, "answerable": bool(results), "results": results, "filtered": filtered}
    agent_action(f"Troubleshooter (Copilot Studio): {(w or {}).get('msdyn_name') or 'no WO'}", AGENT_TROUBLE,
                 {"question": q, "workOrder": body.get("workOrder")},
                 f"Governed passages returned: {', '.join(sorted({r['id'] for r in results})) or 'none'}"
                 + "".join(f"\n[FILTERED] {f['id']}: {f['reason']}" for f in filtered),
                 0.9 if results else 0.3, wo_id=(w or {}).get("msdyn_workorderid"), case_id=(w or {}).get("_msdyn_servicerequest_value"),
                 human=None, ref=f"WO {(w or {}).get('msdyn_name') or '-'}", citations=sorted({r["id"] for r in results}) or None)
    return 200, out


def kb_escalate(body):
    q = (body.get("question") or "").strip()
    w = _wo_by_name((body.get("workOrder") or "").strip())
    if not q or not w:
        return 400, {"error": "question and a valid workOrder are required"}
    if not w.get("_msdyn_servicerequest_value"):
        return 409, {"error": f"WO {w['msdyn_name']} has no case to escalate from"}
    log = new_log("Field Service Agent", "EscalatePSE", {"lam_incident": ("incidents", w["_msdyn_servicerequest_value"])},
                  {"question": q, "source": "Lam Troubleshooter (Copilot Studio)", "transcript": (body.get("transcript") or "")[:4000]},
                  state=f"Engineer on WO {w['msdyn_name']} escalated from the Lam Troubleshooter.")
    return 202, {"logId": log.get("lam_integrationlogid"), "channel": PSE_CHANNEL,
                 "message": f"Escalated to {PSE_CHANNEL}. The expert's answer will appear on the case and WO {w['msdyn_name']} timeline."}


# Minimal MCP server (Streamable HTTP, JSON responses) so the Copilot Studio agent reaches the same two endpoints as tools.
MCP_TOOLS = [
    {"name": "search_lam_knowledge", "fn": kb_search,
     "description": "Search governed Lam Research knowledge for a troubleshooting question on a work order. Returns only the passages the "
                    "engineer may see (export-controlled and other customers' articles are filtered out). Answer only from these passages and cite their id.",
     "inputSchema": {"type": "object", "properties": {"question": {"type": "string", "description": "The engineer's question"},
                                                      "workOrder": {"type": "string", "description": "Work order number, for example 34538"}},
                     "required": ["question", "workOrder"]}},
    {"name": "escalate_to_product_support", "fn": kb_escalate,
     "description": "Escalate the engineer's question to Lam Product Support in Teams when governed knowledge does not answer it. Only call after the engineer agrees.",
     "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}, "workOrder": {"type": "string"},
                                                      "transcript": {"type": "string", "description": "Short summary of the conversation"}},
                     "required": ["question", "workOrder"]}},
]


def mcp_rpc(msg):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        res = {"protocolVersion": params.get("protocolVersion") or "2025-03-26", "capabilities": {"tools": {"listChanged": False}},
               "serverInfo": {"name": "lam-knowledge", "version": "1.0.0"}}
    elif method == "ping":
        res = {}
    elif method == "tools/list":
        res = {"tools": [{k: t[k] for k in ("name", "description", "inputSchema")} for t in MCP_TOOLS]}
    elif method == "tools/call":
        t = next((t for t in MCP_TOOLS if t["name"] == params.get("name")), None)
        if not t:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {params.get('name')}"}}
        try:
            status, out = t["fn"](params.get("arguments") or {})
        except Exception as e:
            logging.exception("mcp %s", t["name"])
            status, out = 500, {"error": str(e)[:300]}
        res = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": status >= 400}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


# ------------------------------------------------------------------ demo control: one-button data reset (Presenter mode)
# The pack (provision/build_reset_pack.py) carries load_seed + seed data; its steps run here in-process with this identity.
RESET_PACK = "lam_/reset/resetpack.js"
RESET_GROUPS = ["accounts,leads", "opportunities,processes,quotes", "bookings", "services", "spares", "fieldservice", "fieldchanges", "s4", "s5", "gaps", "s2eval"]
# The default "all groups" reset: s4 and s5 are left out because spares + gaps already run their seed extensions.
DEFAULT_RESET_GROUPS = [g for g in RESET_GROUPS if g not in ("s4", "s5", "s2eval")]
_reset_lock = threading.Lock()


def demo_reset(log_id, log):
    rq = json.loads(log.get("lam_request") or "{}")
    want = rq.get("groups") or DEFAULT_RESET_GROUPS
    groups = [g for g in RESET_GROUPS if g in want]
    if not groups:
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"], "lam_httpstatus": 400,
                                                       "lam_businessstate": f"No known reset steps in {want}"[:400]})
        return
    if not _reset_lock.acquire(blocking=False):
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"], "lam_httpstatus": 409,
                                                       "lam_businessstate": "A reset is already running. Wait for it to finish."})
        return
    try:
        start = {"lam_logstatus": LOG["Acknowledged"], "lam_correlationid": log_id,
                 "lam_businessstate": f"Reset started: {len(groups)} step(s)."}
        if groups == ["s5"]:
            # the presenter's start-state check finds the Scenario 5-only reset by this name
            start["lam_name"] = "Demo reset: Scenario 5 data"
        dv("PATCH", f"lam_integrationlogs({log_id})", start)
        threading.Thread(target=_run_reset, args=(log_id, groups), name="demo-reset", daemon=True).start()
    except Exception:
        _reset_lock.release()
        raise


def _reset_pack():
    r = dv("GET", f"webresourceset?$select=content&$filter=name eq '{RESET_PACK}'")["value"]
    if not r or not r[0].get("content"):
        raise RuntimeError(f"{RESET_PACK} not found: run provision/build_reset_pack.py")
    data = base64.b64decode(r[0]["content"])
    root = os.path.join(tempfile.gettempdir(), "lamreset", hashlib.sha1(data).hexdigest()[:12])
    if not os.path.isdir(root):
        zipfile.ZipFile(io.BytesIO(data)).extractall(root)
    return root


def _run_reset(log_id, groups):
    t0, out, last, cur = time.time(), [], [0.0], [""]

    def flush(force=False):
        if not force and time.time() - last[0] < 5:
            return
        last[0] = time.time()
        try:
            dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": cur[0][:400], "lam_response": "\n".join(out)[-90000:],
                                                           "lam_durationms": int((time.time() - t0) * 1000)})
        except Exception:
            logging.exception("reset progress update failed")

    def say(*a, **_k):
        line = " ".join(str(x) for x in a)
        out.append(line)
        logging.info("reset| %s", line)
        flush()

    ok, fails, broken = 0, [], []
    try:
        root = _reset_pack()
        for m in list(sys.modules):
            if m in ("load_seed", "provision_schema", "provision_processes", "opportunity_state", "make_po_pdfs", "prepare_s2_eval") or m == "seed_ext" or m.startswith("seed_ext."):
                sys.modules.pop(m, None)
        sys.path.insert(0, os.path.join(root, "provision"))
        import load_seed as ls
        import provision_schema as ps
        import provision_processes as pp
        ps.Api._token = lambda self: dv_token()
        ls.print = pp.print = ps.print = say
        for i, g in enumerate(groups, 1):
            cur[0] = f"Step {i} of {len(groups)}: {g.replace(',', ', ')} ({ok} records so far, {len(fails)} failures)"
            say(f"== step {i}/{len(groups)}: {g}")
            flush(True)
            try:
                L = ls.Loader(ls.Api(DV, False))
                ctx = {k: {} for k in ("acctcur", "acct", "fab", "contact", "prod", "agr", "asset", "opp", "quote", "qline", "case", "order",
                                       "booking", "ent", "res", "wo", "char", "cur", "terr")}
                ctx["acctcur"].update({r["key"]: r["currency"] for r in ls.rows("accounts")})
                ls.prime(L, ctx)
                names = set(g.split(","))
                for name, fn in ls.STEPS:
                    if name in names:
                        fn(L, ctx)
                ls.finalize_opportunities(L)
                ok += L.ok
                fails += [(g,) + tuple(f) for f in L.fail]
            except Exception as e:
                logging.exception("reset step %s failed", g)
                broken.append(g)
                say(f"  STEP FAILED {g}: {e}")
        for f in fails:
            say("  FAIL", *f)
        secs = int(time.time() - t0)
        took = f"{secs // 60}m {secs % 60:02d}s"
        if broken:
            cur[0] = f"Reset finished with errors in {took}: step(s) {', '.join(broken)} failed; {ok} records, {len(fails)} record failures."
        else:
            cur[0] = f"Reset complete in {took}: {len(groups)} step(s), {ok} records" + (f", {len(fails)} record failures." if fails else ", no failures.")
        flush(True)
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed" if broken else "Completed"],
                                                       "lam_httpstatus": 500 if broken else 207 if fails else 200})
    except Exception as e:
        logging.exception("reset failed")
        cur[0] = f"Reset failed: {e}"
        flush(True)
        dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"], "lam_httpstatus": 500})
    finally:
        _reset_lock.release()


INTERNAL = {"democontrol.reset": demo_reset, "approvals.submitdeal": route_deal, "approvals.requestapproval": request_approval, "approvals.decide": decide_in_d365, "poagent.intake": po_intake,
            "services.coveragescan": services_coveragescan, "services.createopportunity": services_createopportunity,
            "services.configure": services_configure, "dealdesk.summarize": dealdesk_summarize, "services.accept": services_accept,
            "dealdesk.proposal": dealdesk_proposal, "dealdesk.releaseproposal": dealdesk_releaseproposal,
            "spec.suggest": spec_suggest, "spec.decide": spec_decide,
            "lifecycle.extract": lifecycle_extract, "lifecycle.apply": lifecycle_apply,
            "services.activate": services_activate, "services.costmodel": services_costmodel,
            "services.sparesforecast": services_sparesforecast, "services.generaterenewal": services_generaterenewal,
            "spares.intake": spares_intake,
            "fsagent.microschedule": fs_microschedule, "fsagent.releaseschedule": fs_releaseschedule, "ei.alarm": ei_alarm,
            "fsagent.proposewo": fs_proposewo, "fsagent.acceptwo": fs_acceptwo, "fsagent.customerauth": fs_customerauth,
            "fsagent.scopechange": fs_scopechange, "fsagent.debrief": fs_debrief, "fsagent.validatewarranty": fs_validatewarranty,
            "fsagent.findaffected": fs_findaffected, "fsagent.createcampaignwos": fs_createcampaignwos,
            "fsagent.escalatepse": fs_escalatepse}


# ------------------------------------------------------------------ orchestrator
def call_mock(key, body, attempt):
    system, op = key.split(".")
    url = f"{MOCK_BASE}/{system}/{op}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-lam-attempt": str(attempt), "x-lam-key": KEY})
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
    if key in INTERNAL:
        try:
            if dv("GET", f"lam_integrationlogs({log_id})?$select=lam_logstatus").get("lam_logstatus") != LOG["Sent"]:
                return
            if key.startswith(WHOLE_WORD_OPS):
                _whole_word_logs.add(log_id)
            INTERNAL[key](log_id, log)
        except Exception as e:
            logging.exception("internal %s failed", key)
            dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_logstatus": LOG["Failed"], "lam_businessstate": f"{key} failed: {e}"[:400]})
        finally:
            _whole_word_logs.discard(log_id)
        return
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


# ------------------------------------------------------------------ work queue, webhook handling, sweeper
WORK = queue.Queue()
_inflight, _inflight_lock = set(), threading.Lock()


def process(m):
    logging.info("lam-integration %s", {k: v for k, v in m.items() if k != "responses"})
    if m["entity"] in ("approvalcallback", "teamscallback"):
        with _inflight_lock:
            if m["logId"] in _inflight:
                return
            _inflight.add(m["logId"])
        try:
            (complete_approval if m["entity"] == "approvalcallback" else complete_escalation)(m)
        finally:
            with _inflight_lock:
                _inflight.discard(m["logId"])
        return
    if m["entity"] == "lam_integrationlog":
        with _inflight_lock:
            if m["id"] in _inflight:
                return
            _inflight.add(m["id"])
        try:
            orchestrate(m["id"])
        finally:
            with _inflight_lock:
                _inflight.discard(m["id"])
    elif m["entity"] == "lam_slotrequest":
        # act on the value this event set (not the current row), so an older event can't re-trigger the call
        if m.get("slotstatus") is not None and m["slotstatus"] != SLOT["Submitted"]:
            return
        with _inflight_lock:
            if m["id"] in _inflight:
                return
            _inflight.add(m["id"])
        try:
            submit_slot(m["id"])
        finally:
            with _inflight_lock:
                _inflight.discard(m["id"])
    elif m["entity"] == "opportunity":
        key = "fc:" + m["id"]
        with _inflight_lock:
            if key in _inflight:
                return
            _inflight.add(key)
        try:
            forecast_changed(m["id"])
            eval_changed(m["id"])
        finally:
            with _inflight_lock:
                _inflight.discard(key)


def forecast_changed(opp_id):
    """Forecast category changed in D365 (form, grid or forecast grid) -> publish to Kinaxis, then Workday Adaptive."""
    o = dv("GET", f"opportunities({opp_id})?$select=msdyn_forecastcategory,lam_publishedcategory,statecode")
    cat = FORECAST_CAT.get(o.get("msdyn_forecastcategory"))
    if not cat or cat == o.get("lam_publishedcategory"):
        return
    open_logs = dv("GET", f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter=_lam_opportunity_value eq {opp_id}"
                          f" and (lam_operation eq 'ForecastUpdate' or lam_operation eq 'ForecastPublish')"
                          f" and lam_logstatus ne {LOG['Completed']} and lam_logstatus ne {LOG['Failed']}")["value"]
    if open_logs:
        return
    new_log("Kinaxis", "ForecastUpdate", {"lam_opportunity": ("opportunities", opp_id)},
            state=f"Forecast category changed {o.get('lam_publishedcategory') or '(none)'} -> {cat}; publishing demand to Kinaxis.")


def submit_slot(slot_id):
    sr = dv("GET", f"lam_slotrequests({slot_id})?$select=lam_slotstatus,_lam_opportunity_value,_lam_quote_value")
    if sr.get("lam_slotstatus") != SLOT["Submitted"]:
        return
    open_logs = dv("GET", f"lam_integrationlogs?$select=lam_integrationlogid&$top=1&$filter=_lam_slotrequest_value eq {slot_id}"
                          f" and lam_operation eq 'SlotRequest' and lam_logstatus ne {LOG['Completed']} and lam_logstatus ne {LOG['Failed']}")["value"]
    if open_logs:
        return
    reg = {"lam_slotrequest": ("lam_slotrequests", slot_id)}
    if sr.get("_lam_opportunity_value"):
        reg["lam_opportunity"] = ("opportunities", sr["_lam_opportunity_value"])
    if sr.get("_lam_quote_value"):
        reg["lam_quote"] = ("quotes", sr["_lam_quote_value"])
    new_log("Kinaxis", "SlotRequest", reg, state="Slot request submitted; quote held until Kinaxis commits a ship date.")


def target_value(ctx, attr):
    """Value of an attribute in the webhook's Target (RemoteExecutionContext JSON)."""
    for p in ctx.get("InputParameters") or []:
        if p.get("key") == "Target":
            for a in (p.get("value") or {}).get("Attributes") or []:
                if a.get("key") == attr:
                    v = a.get("value")
                    return v.get("Value") if isinstance(v, dict) else v
    return None


def worker():
    while True:
        m = WORK.get()
        try:
            process(m)
        except Exception:
            logging.exception("processing failed: %s", m)


def sweeper():
    """Safety net: pick up log rows still in Sent after 30s (missed webhook, restart)."""
    while True:
        time.sleep(30)
        try:
            cutoff = (dt.datetime.utcnow() - dt.timedelta(seconds=30)).isoformat(timespec="seconds") + "Z"
            rows = dv("GET", f"lam_integrationlogs?$select=lam_integrationlogid&$top=20"
                             f"&$filter=lam_logstatus eq {LOG['Sent']} and createdon lt {cutoff}")["value"]
            for r in rows:
                WORK.put({"entity": "lam_integrationlog", "id": r["lam_integrationlogid"], "message": "Sweep"})
        except Exception:
            logging.exception("sweep failed")


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload=None):
        data = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        supplied = self.headers.get("x-lam-key") or self.headers.get("x-functions-key") or (q.get("code") or [""])[0]
        return bool(KEY) and supplied == KEY

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path in ("/", "/health"):
            return self._send(200, {"status": "ok", "service": "lam-integration", "mocks": sorted(MOCKS), "dataverse": DV})
        if urllib.parse.urlparse(self.path).path == "/api/health/ai":
            if not self._authorized():
                return self._send(401, {"error": "UNAUTHORIZED"})
            return self._send(200, ai_health())
        if urllib.parse.urlparse(self.path).path == "/api/mcp":
            return self._send(405, {"error": "SSE stream not supported; POST JSON-RPC"})
        self._send(404, {"error": "NOT_FOUND"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if not self._authorized():
            return self._send(401, {"error": "UNAUTHORIZED"})
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": "INVALID_JSON"})
        if len(path) == 4 and path[:2] == ["api", "mock"]:
            status, out = handle_mock(path[2], path[3], body, int(self.headers.get("x-lam-attempt", "1")))
            return self._send(status, out)
        if path == ["api", "dataverse", "webhook"]:
            WORK.put({"entity": body.get("PrimaryEntityName"), "id": body.get("PrimaryEntityId"),
                      "message": body.get("MessageName"), "correlationId": body.get("CorrelationId"),
                      "slotstatus": target_value(body, "lam_slotstatus")})
            return self._send(202)
        if path == ["api", "approvals", "callback"]:
            if not body.get("logId"):
                return self._send(400, {"error": "logId required"})
            WORK.put({"entity": "approvalcallback", "logId": body["logId"], "outcome": body.get("outcome"),
                      "responses": body.get("responses")})
            return self._send(202)
        if path == ["api", "teams", "callback"]:
            if not body.get("logId"):
                return self._send(400, {"error": "logId required"})
            WORK.put({"entity": "teamscallback", "logId": body["logId"], "responder": body.get("responder"), "data": body.get("data"),
                      "responseTime": body.get("responseTime")})
            return self._send(202)
        if path in (["api", "kb", "search"], ["api", "kb", "escalate"]):
            try:
                status, out = (kb_search if path[2] == "search" else kb_escalate)(body)
            except Exception as e:
                logging.exception("kb %s", path[2])
                status, out = 500, {"error": str(e)[:300]}
            return self._send(status, out)
        if path == ["api", "mcp"]:
            out = [r for r in map(mcp_rpc, body) if r] if isinstance(body, list) else mcp_rpc(body)
            return self._send(200, out) if out else self._send(202)
        self._send(404, {"error": "NOT_FOUND"})

    def log_message(self, fmt, *args):
        logging.info("http %s", (fmt % args).split("?")[0])


if __name__ == "__main__":
    for _ in range(4):
        threading.Thread(target=worker, daemon=True).start()
    if DV and os.environ.get("IDENTITY_ENDPOINT"):
        threading.Thread(target=sweeper, daemon=True).start()
    logging.info("lam-integration listening on %s (public %s)", PORT, PUBLIC_BASE)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
