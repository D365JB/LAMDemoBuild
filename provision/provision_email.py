"""Outbound email for the agents (agents/README.md D4): approve + test the sender mailbox, allow sending to an address that is
not a contact, and let the integration service send on the sender's behalf.

  python provision/provision_email.py --org https://lamdemo.crm3.dynamics.com --sender admin@<tenant>.onmicrosoft.com

The service then sends every customer email from --sender to LAM_DEMO_MAILTO (main.bicep param demoMailTo).
Needs: the sender has an Exchange Online mailbox; the signed-in az user is a Global or Exchange admin (mailbox approval).
"""
import argparse
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--sender", required=True)
    a = ap.parse_args()
    org = a.org.rstrip("/")
    tok = json.loads(subprocess.run(f"az account get-access-token --resource {org} -o json", shell=True, capture_output=True,
                                    text=True, check=True).stdout)["accessToken"]

    def call(method, path, body=None):
        req = urllib.request.Request(f"{org}/api/data/v9.2/{urllib.parse.quote(path, safe='/?$=&(),.@')}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + tok, "Accept": "application/json", "Content-Type": "application/json",
                                              "Prefer": 'odata.include-annotations="*"'})
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read()
            return json.loads(t) if t else {}

    fmt = "@OData.Community.Display.V1.FormattedValue"
    oid = call("GET", "organizations?$select=organizationid")["value"][0]["organizationid"]
    call("PATCH", f"organizations({oid})", {"allowunresolvedpartiesonemailsend": True})
    print("org: unresolved recipients allowed")
    u = call("GET", f"systemusers?$select=systemuserid&$filter=internalemailaddress eq '{a.sender}'")["value"]
    if not u:
        raise SystemExit(f"{a.sender} is not a user in {org}")
    uid = u[0]["systemuserid"]
    call("PATCH", f"usersettingscollection({uid})", {"issendasallowed": True})
    print(f"user {a.sender}: others may send on their behalf")
    mb = call("GET", f"mailboxes?$select=mailboxid&$filter=emailaddress eq '{a.sender}'")["value"][0]["mailboxid"]
    call("PATCH", f"mailboxes({mb})", {"emailrouteraccessapproval": 1})
    call("PATCH", f"mailboxes({mb})", {"testemailconfigurationscheduled": True})
    for _ in range(30):
        time.sleep(10)
        m = call("GET", f"mailboxes({mb})?$select=outgoingemailstatus,incomingemailstatus,testemailconfigurationscheduled")
        if not m.get("testemailconfigurationscheduled"):
            print(f"mailbox: outgoing {m.get('outgoingemailstatus' + fmt)}, incoming {m.get('incomingemailstatus' + fmt)}")
            return
    print("mailbox test still running - check Settings > Email configuration > Mailboxes")


if __name__ == "__main__":
    main()
