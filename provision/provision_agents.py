"""Agents provisioning (agents/README.md): solution LamAgents and what the Copilot Studio agents need.

  python provision/provision_agents.py --org https://lamdemo.crm3.dynamics.com

A12 Lam Troubleshooter (Option B, D5): environment variables lam_IntegrationBaseUrl and lam_IntegrationKey that the topics use
to call /api/kb/search and /api/kb/escalate. Values come from infra/deploy-output.json and the Container App secret.
A13 Knowledge Drafter: reports whether the service's application user can publish knowledge (it should not).
Idempotent; safe to re-run after every deploy.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import provision_approvals as pa  # noqa: E402
import provision_schema as ps  # noqa: E402

SOLUTION = "LamAgents"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TEXT = 100000000


def ensure_solution(api):
    if api.call("GET", f"solutions?$select=solutionid&$filter=uniquename eq '{SOLUTION}'", solution=False)["value"]:
        print(f"solution {SOLUTION}: exists")
        return
    pid = api.call("GET", "publishers?$select=publisherid&$filter=uniquename eq 'lamresearchdemo'", solution=False)["value"][0]["publisherid"]
    api.call("POST", "solutions", {"uniquename": SOLUTION, "friendlyname": "Lam Agents", "version": "1.0.0.0",
                                   "description": "Copilot Studio agents, their topics, flows and environment variables (agents/README.md).",
                                   "publisherid@odata.bind": f"/publishers({pid})"}, solution=False)
    print(f"solution {SOLUTION}: created")


def ensure_envvar(api, schema, display, desc, value):
    ev = api.call("GET", f"environmentvariabledefinitions?$select=environmentvariabledefinitionid&$filter=schemaname eq '{schema}'",
                  solution=False)["value"]
    evid = ev[0]["environmentvariabledefinitionid"] if ev else pa.gid("envvar", schema)
    if not ev:
        api.call("POST", "environmentvariabledefinitions", {"environmentvariabledefinitionid": evid, "schemaname": schema,
                                                            "displayname": display, "type": TEXT, "description": desc})
    vals = api.call("GET", f"environmentvariablevalues?$select=environmentvariablevalueid&$filter=_environmentvariabledefinitionid_value eq {evid}",
                    solution=False)["value"]
    if vals:
        api.call("PATCH", f"environmentvariablevalues({vals[0]['environmentvariablevalueid']})", {"value": value}, solution=False)
    else:
        api.call("POST", "environmentvariablevalues", {"schemaname": schema, "value": value,
                                                       "EnvironmentVariableDefinitionId@odata.bind": f"/environmentvariabledefinitions({evid})"})
    print(f"environment variable {schema}: {'updated' if ev else 'created'}")


def check_publish_privilege(api, app_id):
    """A13 evidence: the integration service's application user must not hold prvPublishKnowledgeArticle (the agent drafts, people publish).
    Reports only; it never changes roles. System Administrator bypasses privilege checks, so it always counts as holding it."""
    u = api.call("GET", f"systemusers?$select=systemuserid,fullname&$filter=applicationid eq {app_id}"
                        "&$expand=systemuserroles_association($select=roleid,name)", solution=False)["value"]
    if not u:
        print("A13 publish check: integration application user not found")
        return False
    roles = u[0]["systemuserroles_association"]
    if any(r["name"] == "System Administrator" for r in roles):
        print(f"A13 publish check: WARN {u[0]['fullname']} is System Administrator, so it can publish knowledge. "
              "The service code only creates Draft articles; production uses a role without prvPublishKnowledgeArticle.")
        return False
    held = [r["name"] for r in roles for p in api.call("GET", f"roles({r['roleid']})/roleprivileges_association?$select=name"
                                                       "&$filter=name eq 'prvPublishKnowledgeArticle'", solution=False)["value"]]
    print(f"A13 publish check: {'FAIL roles with publish: ' + ', '.join(held) if held else 'OK, no role grants prvPublishKnowledgeArticle'}")
    return not held


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    ps.SOLUTION = SOLUTION
    api = ps.Api(a.org.rstrip("/"), False)
    out = json.load(open(os.environ.get("LAM_DEPLOY_OUTPUT") or os.path.join(ROOT, "infra", "deploy-output.json"), encoding="utf-8-sig"))
    key = subprocess.run(f"az containerapp secret show -g {out['resourceGroup']} -n {out['appName']} --secret-name lam-key --query value -o tsv",
                         shell=True, capture_output=True, text=True).stdout.strip()
    if not key:
        sys.exit("could not read the lam-key secret from the Container App (az login?)")
    ensure_solution(api)
    ensure_envvar(api, "lam_IntegrationBaseUrl", "Lam integration service URL",
                  "Base URL of the Lam integration service (Container App); A12 topics call /api/kb/search and /api/kb/escalate.",
                  out["baseUrl"].rstrip("/"))
    ensure_envvar(api, "lam_IntegrationKey", "Lam integration service key",
                  "Shared key sent as x-lam-key by the A12 topics. Demo only: production would use a Key Vault secret variable.", key)
    check_publish_privilege(api, out["appId"])


if __name__ == "__main__":
    main()
