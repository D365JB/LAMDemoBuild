"""
Deal approvals with Power Automate Approvals (Teams / Outlook approval cards), solution LamIntegration.

  1. Approvals connection in the environment (created if missing; Approvals needs no credentials).
  2. Connection reference lam_sharedapprovals -> that connection.
  3. Cloud flow "Lam Deal Approval": HTTP request trigger -> Create an approval (Outlook email + Teams Approvals app) ->
     post the approval card to the approver's Teams chat (Flow bot; needs lam_sharedteams from provision_teams.py) ->
     Wait for an approval -> HTTP POST outcome back to
     the Lam integration service (callback URL arrives in the trigger payload, so the flow holds no secrets or org values).
     No Dataverse connector: the integration service owns all Dataverse reads/writes and logs every step.
  4. Environment variable lam_ApprovalFlowUrl = the flow's trigger URL (read by the integration service).
IDs are deterministic (uuid5). Re-run any time; the flow is deactivated, updated and re-activated.

Usage: python provision/provision_approvals.py --org https://<org>.crmN.dynamics.com
"""
import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

import provision_schema as ps

SOLUTION = "LamIntegration"
NS = uuid.UUID("7a4c1d52-93be-4c0e-b1f4-2e6a0d1c9b77")
FLOW_NAME = "Lam Deal Approval"
CONNREF = "lam_sharedapprovals"
ENVVAR = "lam_ApprovalFlowUrl"
APPROVALS_API = "/providers/Microsoft.PowerApps/apis/shared_approvals"
TEAMS_API = "/providers/Microsoft.PowerApps/apis/shared_teams"
TEAMS_CONNREF = "lam_sharedteams"  # created by provision_teams.py

DEFINITION = {
    "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
    "contentVersion": "1.0.0.0",
    "parameters": {"$connections": {"defaultValue": {}, "type": "Object"},
                   "$authentication": {"defaultValue": {}, "type": "SecureObject"}},
    "triggers": {"manual": {"type": "Request", "kind": "Http", "inputs": {"schema": {
        "type": "object", "required": ["logId", "title", "approver", "callbackUrl"],
        "properties": {k: {"type": "string"} for k in ["logId", "title", "details", "approver", "link", "linkText", "callbackUrl"]}}}}},
    "actions": {
        # Create -> post the approval card to the approver's Teams chat (Flow bot) -> wait. The same approval is also emailed
        # (Outlook actionable message) and listed in the Teams Approvals app; answering in any of them completes it.
        "Create_an_approval": {
            "type": "OpenApiConnection", "runAfter": {},
            "inputs": {"host": {"connectionName": "shared_approvals", "operationId": "CreateAnApproval", "apiId": APPROVALS_API},
                       "parameters": {"approvalType": "Basic",
                                      "ApprovalCreationInput/title": "@triggerBody()?['title']",
                                      "ApprovalCreationInput/assignedTo": "@triggerBody()?['approver']",
                                      "ApprovalCreationInput/details": "@triggerBody()?['details']",
                                      "ApprovalCreationInput/itemLink": "@triggerBody()?['link']",
                                      "ApprovalCreationInput/itemLinkDescription": "@triggerBody()?['linkText']",
                                      "ApprovalCreationInput/enableNotifications": True,
                                      "ApprovalCreationInput/enableReassignment": True},
                       "authentication": "@parameters('$authentication')"}},
        "Post_approval_to_Teams_chat": {
            "type": "OpenApiConnection", "runAfter": {"Create_an_approval": ["Succeeded"]},
            "inputs": {"host": {"connectionName": "shared_teams", "operationId": "PostCardToConversation", "apiId": TEAMS_API},
                       "parameters": {"poster": "Flow bot", "location": "Chat with Flow bot",
                                      "body/recipient": "@{triggerBody()?['approver']};",
                                      "body/messageBody": "@{body('Create_an_approval')?['adaptiveCard']}"},
                       "authentication": "@parameters('$authentication')"}},
        "Wait_for_an_approval": {
            "type": "OpenApiConnectionWebhook",
            "runAfter": {"Post_approval_to_Teams_chat": ["Succeeded", "Failed", "Skipped", "TimedOut"]},
            "inputs": {"host": {"connectionName": "shared_approvals", "operationId": "WaitForAnApproval", "apiId": APPROVALS_API},
                       "parameters": {"approvalName": "@body('Create_an_approval')?['name']"},
                       "authentication": "@parameters('$authentication')"}},
        "Report_outcome_to_Lam_integration": {
            "type": "Http", "runAfter": {"Wait_for_an_approval": ["Succeeded"]},
            "inputs": {"method": "POST", "uri": "@triggerBody()?['callbackUrl']", "headers": {"Content-Type": "application/json"},
                       "body": {"logId": "@triggerBody()?['logId']",
                                "outcome": "@body('Wait_for_an_approval')?['outcome']",
                                "responses": "@body('Wait_for_an_approval')?['responses']"},
                       "retryPolicy": {"type": "exponential", "count": 4, "interval": "PT10S"}}}},
    "outputs": {}}


def gid(*parts):
    return str(uuid.uuid5(NS, "|".join(parts)))


def token(resource):
    r = subprocess.run(["az", "account", "get-access-token", "--resource", resource, "--query", "accessToken", "-o", "tsv"],
                       capture_output=True, text=True, shell=sys.platform == "win32")
    if r.returncode:
        sys.exit(f"token for {resource} failed: {r.stderr}")
    return r.stdout.strip()


def http(method, url, resource, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token(resource), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url} -> {e.code}: {e.read().decode()[:500]}")


def environment_id(org):
    envs = http("GET", "https://api.bap.microsoft.com/providers/Microsoft.BusinessAppPlatform/scopes/admin/environments"
                       "?api-version=2020-10-01", "https://service.powerapps.com/")["value"]
    for e in envs:
        url = ((e["properties"].get("linkedEnvironmentMetadata") or {}).get("instanceUrl") or "").rstrip("/")
        if url.lower() == org.lower():
            return e["name"]
    sys.exit(f"no Power Platform environment for {org}")


def ensure_connection(env):
    base = f"https://api.powerapps.com/providers/Microsoft.PowerApps/apis/shared_approvals/connections"
    flt = f"api-version=2016-11-01&$filter=environment%20eq%20%27{env}%27"
    for c in http("GET", f"{base}?{flt}", "https://service.powerapps.com/")["value"]:
        if any(s.get("status") == "Connected" for s in c["properties"].get("statuses") or []):
            print("approvals connection:", c["name"])
            return c["name"]
    name = "lam-approvals-" + gid("conn", env)[:8]
    http("PUT", f"{base}/{name}?{flt}", "https://service.powerapps.com/",
         {"properties": {"environment": {"id": f"/providers/Microsoft.PowerApps/environments/{env}", "name": env},
                         "connectionParameters": {}, "displayName": "Lam Demo Approvals"}})
    print("created approvals connection:", name)
    return name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    org = a.org.rstrip("/")
    ps.SOLUTION = SOLUTION
    api = ps.Api(org, False)
    env = environment_id(org)
    conn = ensure_connection(env)

    # connection reference
    cr = api.call("GET", f"connectionreferences?$select=connectionreferenceid,connectionid&$filter=connectionreferencelogicalname eq '{CONNREF}'",
                  solution=False)["value"]
    if cr:
        if cr[0].get("connectionid") != conn:
            api.call("PATCH", f"connectionreferences({cr[0]['connectionreferenceid']})", {"connectionid": conn})
        print("connection reference: exists")
    else:
        api.call("POST", "connectionreferences", {"connectionreferenceid": gid("connref", CONNREF), "connectionreferencelogicalname": CONNREF,
                                                  "connectionreferencedisplayname": "Lam Approvals", "connectorid": APPROVALS_API,
                                                  "connectionid": conn})
        print("connection reference: created")

    # environment variable (definition only; the value is per org)
    ev = api.call("GET", f"environmentvariabledefinitions?$select=environmentvariabledefinitionid&$filter=schemaname eq '{ENVVAR}'",
                  solution=False)["value"]
    evid = ev[0]["environmentvariabledefinitionid"] if ev else gid("envvar", ENVVAR)
    if not ev:
        api.call("POST", "environmentvariabledefinitions", {"environmentvariabledefinitionid": evid, "schemaname": ENVVAR,
                                                            "displayname": "Lam Deal Approval flow URL", "type": 100000000,
                                                            "description": "HTTP trigger URL of the Lam Deal Approval flow; set by provision_approvals.py."})
        print("environment variable: created")

    # flow
    fid = gid("flow", FLOW_NAME)
    clientdata = {"properties": {"connectionReferences": {"shared_approvals": {
        "runtimeSource": "embedded", "connection": {"connectionReferenceLogicalName": CONNREF}, "api": {"name": "shared_approvals"}},
        "shared_teams": {"runtimeSource": "embedded", "connection": {"connectionReferenceLogicalName": TEAMS_CONNREF},
                         "api": {"name": "shared_teams"}}},
        "definition": DEFINITION, "templateName": ""}, "schemaVersion": "1.0.0.0"}
    body = {"name": FLOW_NAME, "category": 5, "type": 1, "primaryentity": "none", "clientdata": json.dumps(clientdata),
            "description": "Deal approval card for one approver role; outcome is posted back to the Lam integration service."}
    existing = api.call("GET", f"workflows?$select=workflowid,statecode&$filter=workflowid eq {fid}", solution=False)["value"]
    if existing:
        if existing[0]["statecode"] == 1:
            api.call("PATCH", f"workflows({fid})", {"statecode": 0, "statuscode": 1})
        api.call("PATCH", f"workflows({fid})", body)
        print("flow: updated")
    else:
        api.call("POST", "workflows", {"workflowid": fid, **body})
        print("flow: created")
    api.call("PATCH", f"workflows({fid})", {"statecode": 1, "statuscode": 2})
    print("flow: activated")

    # trigger URL -> environment variable value
    cb = http("POST", f"https://api.flow.microsoft.com/providers/Microsoft.ProcessSimple/environments/{env}/flows/{fid}"
                      "/triggers/manual/listCallbackUrl?api-version=2016-11-01", "https://service.flow.microsoft.com/")
    url = (cb.get("response") or {}).get("value") or cb.get("value")
    if not url:
        sys.exit(f"no callback URL: {cb}")
    vals = api.call("GET", f"environmentvariablevalues?$select=environmentvariablevalueid&$filter=_environmentvariabledefinitionid_value eq {evid}",
                    solution=False)["value"]
    if vals:
        api.call("PATCH", f"environmentvariablevalues({vals[0]['environmentvariablevalueid']})", {"value": url}, solution=False)
    else:
        api.call("POST", "environmentvariablevalues", {"schemaname": ENVVAR, "value": url,
                                                       "EnvironmentVariableDefinitionId@odata.bind": f"/environmentvariabledefinitions({evid})"},
                 solution=False)
    print("environment variable value set:", url.split("?")[0])


if __name__ == "__main__":
    main()
