"""Print the MyLam portal URL, demo passcode and one-click sign-in links for the portal users (forge).

Usage:  $env:AZURE_CONFIG_DIR="$HOME\\.azure-forge"; python gap_portal_links.py
The passcode and links derive from the integration service's LAM_KEY secret (same formulas as integration/ext/portal.py),
so they stay valid across redeploys while the key is unchanged. LAM_PORTAL_CODE on the container app overrides the passcode.
"""
import hashlib
import hmac
import json
import os
import subprocess
import sys

from provision_schema import Api

ORG = "https://forge-lam.crm.dynamics.com"
HERE = os.path.dirname(os.path.abspath(__file__))
USERS = ["mei.chen@customer1.example", "raj.patel@customer1.example", "lin.wu@customer1.example",
         "jane.smith@customer.example", "jonas.weber@customer3.example"]


def main():
    out = json.load(open(os.path.join(HERE, "..", "infra", "deploy-output.forge.json"), encoding="utf-8"))
    key = subprocess.run(f'az containerapp secret show -g {out["resourceGroup"]} -n {out["appName"]} --secret-name lam-key '
                         "--query value -o tsv", shell=True, capture_output=True, text=True).stdout.strip()
    if not key:
        sys.exit("Could not read the lam-key secret (az login to the forge tenant / PIM?)")
    secret = (key + "|mylam").encode()
    code = "MyLam-" + str(int(hashlib.sha256(secret).hexdigest(), 16) % 10000).zfill(4)
    base = out["baseUrl"].rstrip("/") + "/portal"
    print(f"MyLam portal: {base}\nPasscode:     {code}  (unless LAM_PORTAL_CODE is set on the container app)\n")
    api = Api(ORG, False)
    rows = api.call("GET", "contacts?$select=contactid,fullname,emailaddress1,adx_identity_logonenabled"
                           "&$filter=adx_identity_logonenabled eq true", None, solution=False).get("value", [])
    order = {e: i for i, e in enumerate(USERS)}
    for c in sorted(rows, key=lambda r: order.get((r.get("emailaddress1") or "").lower(), 99)):
        cid = c["contactid"].lower()
        tok = hmac.new(secret, ("link|" + cid).encode(), hashlib.sha256).hexdigest()[:32]
        print(f"{c['fullname']:<16} {c.get('emailaddress1') or '':<34} {base}/sso?c={cid}&t={tok}")


if __name__ == "__main__":
    main()
