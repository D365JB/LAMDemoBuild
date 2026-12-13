"""Preview Lam opportunity corrections; applying requires a saved, unchanged preview and explicit approval."""
import argparse
import json
from pathlib import Path

from opportunity_state import STATE_COLUMNS, opportunity_plan, opportunity_apply
from provision_schema import Api


def preview(api):
    plans, blocked = [], []
    url = f"opportunities?$select={STATE_COLUMNS}&$filter=lam_opptype ne null and statecode eq 0&$orderby=lam_oppid"
    while url:
        page = api.call("GET", url, solution=False)
        for row in page["value"]:
            try:
                plan = opportunity_plan(api.call, row)
                if plan:
                    plans.append(plan)
            except ValueError as error:
                blocked.append({"oppid": row.get("lam_oppid"), "id": row["opportunityid"], "reason": str(error)})
        url = page.get("@odata.nextLink", "").split("/api/data/v9.2/")[-1] or None
    return {"org": api.org, "changes": plans, "blocked": blocked}


def apply(api, approved):
    if approved["org"] != api.org:
        raise RuntimeError("The approved preview belongs to a different environment")
    current = preview(api)
    if current != approved:
        raise RuntimeError("Data or native process state changed after the preview; generate and approve a fresh preview")
    if current["blocked"]:
        raise RuntimeError("Resolve the blocked classifications before applying this preview")
    for plan in approved["changes"]:
        row = api.call("GET", f"opportunities({plan['id']})?$select={STATE_COLUMNS}", solution=False)
        if opportunity_plan(api.call, row) != plan:
            raise RuntimeError(f"{plan['oppid']} changed since approval; generate a fresh preview")
        opportunity_apply(api.call, plan)
        row = api.call("GET", f"opportunities({plan['id']})?$select={STATE_COLUMNS}", solution=False)
        if opportunity_plan(api.call, row):
            raise RuntimeError(f"Readback still requires a correction on {plan['oppid']}")
        print(f"Verified {plan['oppid'] or plan['id']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--out", help="Write the read-only preview as JSON")
    parser.add_argument("--apply-plan", help="Apply a previously approved JSON preview; no reset is performed")
    args = parser.parse_args()
    api = Api(args.org, False)
    if args.apply_plan:
        apply(api, json.loads(Path(args.apply_plan).read_text(encoding="utf-8")))
    else:
        result = preview(api)
        text = json.dumps(result, indent=2)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        for change in result["changes"]:
            print(f"{change['oppid'] or change['id']}: {change['before']} -> {change['fields']}; process={change['process']}")
        for row in result["blocked"]:
            print(f"BLOCKED {row['oppid'] or row['id']}: {row['reason']}")
        print(f"{len(result['changes'])} corrections proposed; {len(result['blocked'])} blocked. No live records changed.")


if __name__ == "__main__":
    main()
