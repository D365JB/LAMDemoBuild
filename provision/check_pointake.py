"""Post-reset check: the Bookings grid "Run PO Intake Agent" command is configured in Lam Demo and Sales Hub.

The command shows only once a row checkbox is ticked (selection rule). Usage:
  python check_pointake.py --org https://forge-lam.crm.dynamics.com [--fix]
"""
import argparse
import sys

from provision_schema import Api
from provision_ribbon import MODERN_COMMANDS, ensure_modern_commands


def check(api):
    bad = []
    for c in (m for m in MODERN_COMMANDS if m["entity"] == "lam_booking"):
        app = c.get("app", "lam_demo")
        rows = api.call("GET", f"appactions?$select=appactionid,hidden,isdisabled,visibilitytype,_appmoduleid_value&$filter=uniquename eq '{c['uniquename']}'",
                        solution=False)["value"]
        if not rows:
            bad.append(f"{app}: command {c['uniquename']} missing")
            continue
        a = rows[0]
        if a["hidden"] or a["isdisabled"]:
            bad.append(f"{app}: command hidden or disabled")
        rid = api.call("GET", f"appactionrules?$select=appactionruleid&$filter=uniquename eq '{c['rule']}'", solution=False)["value"]
        linked = api.call("GET", f"appactions({a['appactionid']})/appaction_appactionrule_classicrules?$select=appactionruleid", solution=False)["value"]
        if not rid or not any(x["appactionruleid"] == rid[0]["appactionruleid"] for x in linked):
            bad.append(f"{app}: selection rule {c['rule']} not linked")
        if not bad or not bad[-1].startswith(app):
            print(f"  OK  {app}: Run PO Intake Agent (shows when a row checkbox is ticked)")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--fix", action="store_true", help="re-apply the modern commands if a check fails")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    bad = check(api)
    if bad and a.fix:
        for b in bad:
            print("  FIX " + b)
        ensure_modern_commands(api)
        bad = check(api)
    for b in bad:
        print("  FAIL " + b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
