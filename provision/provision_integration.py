"""
Wire Dataverse to the Lam integration service (Azure Container Apps) in the LamIntegration solution.

  1. Application user for the service's managed identity (System Administrator) - lets the service write back to D365.
  2. Webhook service endpoint  -> <service>/api/dataverse/webhook (WebhookKey auth = the service's shared key).
  3. Async steps: Create of lam_integrationlog (every outbound call), Update of lam_slotrequest.lam_slotstatus (Submitted -> Kinaxis),
     Update of opportunity.msdyn_forecastcategory (forecast publish -> Kinaxis + Workday Adaptive).
IDs are deterministic (uuid5), so the same components are produced in any org. Re-run after every infra/deploy.ps1.

Usage: python provision/provision_integration.py --org https://<org>.crmN.dynamics.com
       [--deploy-output infra/deploy-output.json] [--webhook-url URL --key KEY --app-id GUID]
"""
import argparse
import json
import os
import subprocess
import sys
import uuid

import provision_schema as ps

SOLUTION = "LamIntegration"
NS = uuid.UUID("7a4c1d52-93be-4c0e-b1f4-2e6a0d1c9b77")
ENDPOINT_NAME = "Lam Integration Service"
STEPS = [
    # (key, message, entity, filtering attributes, description)
    ("log-create", "Create", "lam_integrationlog", None, "Outbound Lam system call queued (Sent) -> orchestrator"),
    ("slot-update", "Update", "lam_slotrequest", "lam_slotstatus", "Slot request submitted -> Kinaxis slot request"),
    ("opp-forecast", "Update", "opportunity", "msdyn_forecastcategory,lam_shippingapproval,lam_slottingapproval,lam_acceptanceresult,lam_evaloutcome,lam_buyoutpo",
     "Forecast category changed -> Kinaxis + Workday Adaptive; evaluation gates/outcome changed -> SAP release, conversion or return"),
    ("quote-terms", "Update", "quote", "paymenttermscode,lam_isprimary,opportunityid",
     "Primary quote payment terms changed -> re-evaluate deal approval guardrails without submitting approval"),
]


def gid(*parts):
    return str(uuid.uuid5(NS, "|".join(parts)))


def az(*args):
    r = subprocess.run(["az", *args, "-o", "tsv"], capture_output=True, text=True, shell=sys.platform == "win32")
    if r.returncode:
        sys.exit(f"az {' '.join(args)} failed: {r.stderr}")
    return r.stdout.strip()


def ensure_solution(api):
    pub = api.call("GET", "publishers?$select=publisherid&$filter=uniquename eq 'lamresearchdemo'", solution=False)["value"][0]
    if not api.call("GET", f"solutions?$select=solutionid&$filter=uniquename eq '{SOLUTION}'", solution=False)["value"]:
        api.call("POST", "solutions", {"uniquename": SOLUTION, "friendlyname": "Lam Integration", "version": "1.0.0.0",
                                       "description": "Webhook + steps to the Lam integration service (simulated SAP, Kinaxis, MDM). Depends on LamCore.",
                                       "publisherid@odata.bind": f"/publishers({pub['publisherid']})"}, solution=False)
        print("created solution", SOLUTION)


def add_component(api, cid, ctype):
    api.call("POST", "AddSolutionComponent", {"ComponentId": cid, "ComponentType": ctype, "SolutionUniqueName": SOLUTION,
                                              "AddRequiredComponents": False, "DoNotIncludeSubcomponents": False}, solution=False)


def ensure_app_user(api, app_id):
    found = api.call("GET", f"systemusers?$select=systemuserid&$filter=applicationid eq {app_id}", solution=False)["value"]
    root = api.call("GET", "businessunits?$select=businessunitid&$filter=_parentbusinessunitid_value eq null", solution=False)["value"][0]["businessunitid"]
    if found:
        uid = found[0]["systemuserid"]
        print("app user exists", uid)
    else:
        u = api.call("POST", "systemusers", {"applicationid": app_id, "businessunitid@odata.bind": f"/businessunits({root})",
                                             "firstname": "Lam", "lastname": "Integration Service"}, solution=False, prefer=True)
        uid = u["systemuserid"]
        print("created app user", uid)
    role = api.call("GET", f"roles?$select=roleid&$filter=name eq 'System Administrator' and _businessunitid_value eq {root}", solution=False)["value"][0]["roleid"]
    has = api.call("GET", f"systemusers({uid})/systemuserroles_association?$select=roleid&$filter=roleid eq {role}", solution=False)["value"]
    if not has:
        api.call("POST", f"systemusers({uid})/systemuserroles_association/$ref", {"@odata.id": f"{api.base}roles({role})"}, solution=False)
        print("  assigned System Administrator")


def ensure_endpoint(api, url, key):
    eid = gid("serviceendpoint", ENDPOINT_NAME)
    body = {"name": ENDPOINT_NAME, "url": url, "contract": 8, "authtype": 4, "authvalue": key, "messageformat": 2, "userclaim": 1,
            "description": "Lam integration service (Azure Container Apps): mocks + orchestrator with retries and lam_integrationlog."}
    if api.exists(f"serviceendpoints({eid})"):
        api.call("PATCH", f"serviceendpoints({eid})", body)
        print("updated webhook", url)
    else:
        api.call("POST", "serviceendpoints", {**body, "serviceendpointid": eid})
        print("created webhook", url)
    add_component(api, eid, 95)
    return eid


def ensure_step(api, eid, key, message, entity, attrs, desc):
    msg = api.call("GET", f"sdkmessages?$select=sdkmessageid&$filter=name eq '{message}'", solution=False)["value"][0]["sdkmessageid"]
    flt = api.call("GET", f"sdkmessagefilters?$select=sdkmessagefilterid&$filter=primaryobjecttypecode eq '{entity}' and _sdkmessageid_value eq {msg}",
                   solution=False)["value"][0]["sdkmessagefilterid"]
    sid = gid("step", key)
    body = {"name": f"Lam Integration: {message} of {entity}", "description": desc, "mode": 1, "rank": 1, "stage": 40,
            "supporteddeployment": 0, "asyncautodelete": True, "filteringattributes": attrs,
            "sdkmessageid@odata.bind": f"/sdkmessages({msg})", "sdkmessagefilterid@odata.bind": f"/sdkmessagefilters({flt})",
            "eventhandler_serviceendpoint@odata.bind": f"/serviceendpoints({eid})"}
    if api.exists(f"sdkmessageprocessingsteps({sid})"):
        api.call("PATCH", f"sdkmessageprocessingsteps({sid})", body)
        print("updated step", body["name"])
    else:
        api.call("POST", "sdkmessageprocessingsteps", {**body, "sdkmessageprocessingstepid": sid})
        print("created step", body["name"])
    add_component(api, sid, 92)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--deploy-output", default=os.environ.get("LAM_DEPLOY_OUTPUT") or os.path.join(os.path.dirname(__file__), "..", "infra", "deploy-output.json"))
    ap.add_argument("--webhook-url")
    ap.add_argument("--key")
    ap.add_argument("--app-id")
    a = ap.parse_args()
    out = json.load(open(a.deploy_output, encoding="utf-8-sig")) if os.path.exists(a.deploy_output) else {}
    url = a.webhook_url or out.get("webhookUrl")
    app_id = a.app_id or out.get("appId")
    key = a.key or az("containerapp", "secret", "show", "-g", out["resourceGroup"], "-n", out["appName"], "--secret-name", "lam-key", "--query", "value")
    if not (url and app_id and key):
        sys.exit("Need webhook url, key and managed identity app id (run infra/deploy.ps1 first or pass the overrides).")

    ps.SOLUTION = SOLUTION
    api = ps.Api(a.org, False)
    ensure_solution(api)
    ensure_app_user(api, app_id)
    eid = ensure_endpoint(api, url, key)
    for s in STEPS:
        ensure_step(api, eid, *s)
    print("done")


if __name__ == "__main__":
    main()
