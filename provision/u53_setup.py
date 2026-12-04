"""S5-UC5.3 (P4, P12) one-off setup, idempotent:
- teams "Lam Service Manager" / "Lam Service Coordinator" (owner teams with Basic User + Field Service - Dispatcher) that own the
  5.3 approval and review tasks;
- URS booking rule "Lam 5.3 held work order" (lam_/scripts/bookingrule_held.js) so the schedule board, schedule assistant and
  booking form refuse a held 5.3 work order.

Usage: python u53_setup.py --org https://<org>.crm.dynamics.com   (upload lam_/scripts/bookingrule_held.js first with upload_wr.py)
"""
import argparse

import provision_schema as ps
from provision_schema import Api

ps.SOLUTION = "LamSales"
TEAMS = ("Lam Service Manager", "Lam Service Coordinator")
ROLES = ("Basic User", "Field Service - Dispatcher")
RULE = ("Lam 5.3 held work order", "lam_/scripts/bookingrule_held.js", "LamBookingRules.heldWorkOrder")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    api = Api(ap.parse_args().org, False)
    g = lambda p: api.call("GET", p, solution=False)["value"]
    bu = g("businessunits?$select=businessunitid&$filter=_parentbusinessunitid_value eq null")[0]["businessunitid"]
    roles = [r["roleid"] for n in ROLES for r in g(f"roles?$select=roleid&$filter=name eq '{n}' and _businessunitid_value eq {bu}")]
    for name in TEAMS:
        t = g(f"teams?$select=teamid&$filter=name eq '{name}'")
        tid = t[0]["teamid"] if t else api.call("POST", "teams?$select=teamid", {
            "name": name, "teamtype": 0, "businessunitid@odata.bind": f"/businessunits({bu})",
            "description": "Owns S5 use case 5.3 approval / review tasks"}, prefer=True, solution=False)["teamid"]
        have = {r["roleid"] for r in g(f"teams({tid})/teamroles_association?$select=roleid")}
        for rid in roles:
            if rid not in have:
                api.call("POST", f"teams({tid})/teamroles_association/$ref", {"@odata.id": f"{api.base}roles({rid})"}, solution=False)
        print(f"team {name}: {tid}")
    r = g(f"msdyn_bookingrules?$select=msdyn_bookingruleid&$filter=msdyn_name eq '{RULE[0]}'")
    wr = g(f"webresourceset?$select=webresourceid&$filter=name eq '{RULE[1]}'")
    if not wr:
        raise SystemExit(f"web resource {RULE[1]} not found: upload it first with upload_wr.py")
    # URS reads the web resource id from chars 1-36 and the name from char 39; a bare name makes every evaluation skip the rule
    body = {"msdyn_name": RULE[0], "msdyn_webresource": "{" + wr[0]["webresourceid"].upper() + "}," + RULE[1],
            "msdyn_methodname": RULE[2]}
    if r:
        api.call("PATCH", f"msdyn_bookingrules({r[0]['msdyn_bookingruleid']})", body, solution=False)
    else:
        api.call("POST", "msdyn_bookingrules", body, solution=False)
    print(f"booking rule {RULE[0]} -> {body['msdyn_webresource']} {RULE[2]}")


if __name__ == "__main__":
    main()
