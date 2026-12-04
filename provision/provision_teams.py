"""
Scene 5.2 escalation: field engineer -> product support engineer in Microsoft Teams (two-way), solution LamIntegration.

  1. Team "Lam Product Support" with channel "Etch Escalations" (Microsoft Graph, signed-in az user as owner).
  2. Microsoft Teams connection in the environment. Teams needs a signed-in connection: if none is Connected, the script creates
     "Lam Demo Teams" and stops with a link; sign in once (Fix connection) and re-run.
  3. Connection reference lam_sharedteams -> that connection.
  4. Cloud flow "Lam PSE Escalation": HTTP request trigger -> Post adaptive card and wait for a response (Flow bot, channel)
     -> HTTP POST the engineer's answer back to the Lam integration service (callback URL arrives in the trigger payload).
  5. Environment variable lam_TeamsFlowUrl = the flow's trigger URL (read by the integration service).
Re-run any time; the flow is deactivated, updated and re-activated.

Usage: python provision/provision_teams.py --org https://<org>.crmN.dynamics.com
"""
import argparse
import json
import sys
import time

import provision_approvals as pa
import provision_schema as ps

TEAM, CHANNEL = "Lam Product Support", "Etch Escalations"
FLOW_NAME = "Lam PSE Escalation"
CONNREF = "lam_sharedteams"
ENVVAR = "lam_TeamsFlowUrl"
TEAMS_API = "/providers/Microsoft.PowerApps/apis/shared_teams"
GRAPH = "https://graph.microsoft.com/"
PA = "https://service.powerapps.com/"


def g(method, path, body=None):
    return pa.http(method, "https://graph.microsoft.com/v1.0/" + path, GRAPH, body)


def ensure_team():
    flt = "groups?$filter=displayName%20eq%20%27" + TEAM.replace(" ", "%20") + "%27&$select=id,resourceProvisioningOptions"
    found = [x for x in g("GET", flt)["value"] if "Team" in (x.get("resourceProvisioningOptions") or [])]
    if not found:
        me = g("GET", "me?$select=id")["id"]
        g("POST", "teams", {"template@odata.bind": "https://graph.microsoft.com/v1.0/teamsTemplates('standard')", "displayName": TEAM,
                            "description": "Lam Research product support engineers: field escalations from Dynamics 365 Field Service.",
                            "members": [{"@odata.type": "#microsoft.graph.aadUserConversationMember", "roles": ["owner"],
                                         "user@odata.bind": f"https://graph.microsoft.com/v1.0/users('{me}')"}]})
        print("team: creating", end="", flush=True)
        for _ in range(30):  # team creation is asynchronous
            time.sleep(10)
            found = [x for x in g("GET", flt)["value"] if "Team" in (x.get("resourceProvisioningOptions") or [])]
            if found:
                break
            print(".", end="", flush=True)
        print()
        if not found:
            sys.exit("team was not provisioned in 5 minutes; re-run")
    tid = found[0]["id"]
    for _ in range(12):  # the channel API lags the group for a minute after creation
        try:
            chans = g("GET", f"teams/{tid}/channels?$select=id,displayName")["value"]
            break
        except RuntimeError:
            time.sleep(10)
    else:
        sys.exit("team channels not reachable yet; re-run")
    ch = next((c for c in chans if c["displayName"] == CHANNEL), None)
    if not ch:
        ch = g("POST", f"teams/{tid}/channels", {"displayName": CHANNEL, "membershipType": "standard",
                                                 "description": "Field escalations from D365 cases: alarm, tool, what was tried, the agent's diagnosis."})
        print("channel: created")
    print(f"team {tid}, channel {ch['id']}")
    return tid, ch["id"]


def ensure_connection(env):
    base = "https://api.powerapps.com/providers/Microsoft.PowerApps/apis/shared_teams/connections"
    flt = f"api-version=2016-11-01&$filter=environment%20eq%20%27{env}%27"
    conns = pa.http("GET", f"{base}?{flt}", PA)["value"]
    for c in conns:
        if any(s.get("status") == "Connected" for s in c["properties"].get("statuses") or []):
            print("teams connection:", c["name"], c["properties"].get("displayName"))
            return c["name"]
    if not conns:
        name = "lam-teams-" + pa.gid("teamsconn", env)[:8]
        pa.http("PUT", f"{base}/{name}?{flt}", PA,
                {"properties": {"environment": {"id": f"/providers/Microsoft.PowerApps/environments/{env}", "name": env},
                                "connectionParameters": {}, "displayName": "Lam Demo Teams"}})
        print("created teams connection (not signed in yet):", name)
    sys.exit("\nThe Microsoft Teams connection needs a one-time sign-in:\n"
             f"  https://make.powerautomate.com/environments/{env}/connections\n"
             "  -> Microsoft Teams (Lam Demo Teams) -> Fix connection -> sign in as the demo admin.\n"
             "Then re-run this script.")


def definition(team_id, channel_id):
    card = "Post_card_to_Etch_Escalations"
    return {
        "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {"$connections": {"defaultValue": {}, "type": "Object"},
                       "$authentication": {"defaultValue": {}, "type": "SecureObject"}},
        "triggers": {"manual": {"type": "Request", "kind": "Http", "inputs": {"schema": {
            "type": "object", "required": ["logId", "card", "callbackUrl"],
            "properties": {k: {"type": "string"} for k in ["logId", "card", "updateMessage", "callbackUrl"]}}}}},
        "actions": {
            card: {
                "type": "OpenApiConnectionWebhook", "runAfter": {},
                "inputs": {"host": {"connectionName": "shared_teams", "operationId": "PostCardAndWaitForResponse", "apiId": TEAMS_API},
                           "parameters": {"poster": "Flow bot", "location": "Channel",
                                          "body/body/messageBody": "@triggerBody()?['card']",
                                          "body/body/updateMessage": "@coalesce(triggerBody()?['updateMessage'], 'Answer sent to the field engineer and written to the case timeline.')",
                                          "body/body/recipient/groupId": team_id,
                                          "body/body/recipient/channelId": channel_id},
                           "authentication": "@parameters('$authentication')"}},
            "Report_answer_to_Lam_integration": {
                "type": "Http", "runAfter": {card: ["Succeeded"]},
                "inputs": {"method": "POST", "uri": "@triggerBody()?['callbackUrl']", "headers": {"Content-Type": "application/json"},
                           "body": {"logId": "@triggerBody()?['logId']", "responder": "@body('" + card + "')?['responder']",
                                    "data": "@body('" + card + "')?['data']", "responseTime": "@body('" + card + "')?['responseTime']"},
                           "retryPolicy": {"type": "exponential", "count": 4, "interval": "PT10S"}}}},
        "outputs": {}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    org = a.org.rstrip("/")
    ps.SOLUTION = pa.SOLUTION
    api = ps.Api(org, False)
    team_id, channel_id = ensure_team()
    env = pa.environment_id(org)
    conn = ensure_connection(env)

    cr = api.call("GET", f"connectionreferences?$select=connectionreferenceid,connectionid&$filter=connectionreferencelogicalname eq '{CONNREF}'",
                  solution=False)["value"]
    if cr:
        if cr[0].get("connectionid") != conn:
            api.call("PATCH", f"connectionreferences({cr[0]['connectionreferenceid']})", {"connectionid": conn})
        print("connection reference: exists")
    else:
        api.call("POST", "connectionreferences", {"connectionreferenceid": pa.gid("connref", CONNREF), "connectionreferencelogicalname": CONNREF,
                                                  "connectionreferencedisplayname": "Lam Teams", "connectorid": TEAMS_API, "connectionid": conn})
        print("connection reference: created")

    ev = api.call("GET", f"environmentvariabledefinitions?$select=environmentvariabledefinitionid&$filter=schemaname eq '{ENVVAR}'",
                  solution=False)["value"]
    evid = ev[0]["environmentvariabledefinitionid"] if ev else pa.gid("envvar", ENVVAR)
    if not ev:
        api.call("POST", "environmentvariabledefinitions", {"environmentvariabledefinitionid": evid, "schemaname": ENVVAR,
                                                            "displayname": "Lam PSE Escalation flow URL", "type": 100000000,
                                                            "description": "HTTP trigger URL of the Lam PSE Escalation flow; set by provision_teams.py."})
        print("environment variable: created")

    fid = pa.gid("flow", FLOW_NAME)
    clientdata = {"properties": {"connectionReferences": {"shared_teams": {
        "runtimeSource": "embedded", "connection": {"connectionReferenceLogicalName": CONNREF}, "api": {"name": "shared_teams"}}},
        "definition": definition(team_id, channel_id), "templateName": ""}, "schemaVersion": "1.0.0.0"}
    body = {"name": FLOW_NAME, "category": 5, "type": 1, "primaryentity": "none", "clientdata": json.dumps(clientdata),
            "description": f"Field escalation card to {TEAM} > {CHANNEL}; the product support engineer's answer is posted back to the Lam integration service."}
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

    cb = pa.http("POST", f"https://api.flow.microsoft.com/providers/Microsoft.ProcessSimple/environments/{env}/flows/{fid}"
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
