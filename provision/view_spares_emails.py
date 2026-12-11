"""Email view "Spares Demo Emails": the ten seeded spares inbox emails (data/seed/spares_emails.json, EM-01 .. EM-10). Idempotent.

Filters on lam_expectedclassification ("EM-01: ..." .. "EM-10: ...", set by load_seed), so the view survives reseeds (new activity ids)
and excludes the later EM-11+ emails. Added to the Lam Demo app so it shows under Inbound Emails.

  python view_spares_emails.py --org https://forge-lam.crm.dynamics.com
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api  # noqa: E402

ps.SOLUTION = "LamSales"
APP_ID = "3a038ca4-194d-51e9-9ef4-2d3c08da98a2"
NAME = "Spares Demo Emails"
FETCH = ('<fetch version="1.0" output-format="xml-platform" mapping="logical"><entity name="email">'
         '<attribute name="subject" /><attribute name="from" /><attribute name="to" /><attribute name="regardingobjectid" />'
         '<attribute name="prioritycode" /><attribute name="statuscode" /><attribute name="modifiedon" /><attribute name="activityid" />'
         '<order attribute="subject" descending="false" />'
         '<filter type="and"><condition attribute="directioncode" operator="eq" value="0" />'
         '<filter type="or"><condition attribute="lam_expectedclassification" operator="like" value="EM-0%" />'
         '<condition attribute="lam_expectedclassification" operator="like" value="EM-10:%" /></filter></filter>'
         '</entity></fetch>')
LAYOUT = ('<grid name="resultset" object="4202" jump="subject" select="1" preview="1" icon="1"><row name="result" id="activityid">'
          '<cell name="subject" width="250" /><cell name="from" disableSorting="1" width="150" /><cell name="to" disableSorting="1" width="150" />'
          '<cell name="regardingobjectid" width="100" /><cell name="prioritycode" width="140" /><cell name="statuscode" width="100" />'
          '<cell name="modifiedon" width="140" /></row></grid>')


def ensure_view(api):
    body = {"name": NAME, "description": "The ten seeded spares inbox emails (EM-01 to EM-10).", "returnedtypecode": "email",
            "querytype": 0, "fetchxml": FETCH, "layoutxml": LAYOUT}
    cur = api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq 'email' and querytype eq 0 and name eq '{NAME}'",
                   solution=False)["value"]
    if cur:
        vid = cur[0]["savedqueryid"]
        api.call("PATCH", f"savedqueries({vid})", {k: body[k] for k in ("description", "fetchxml", "layoutxml")})
        print("view", NAME, "updated", vid)
    else:
        vid = api.call("POST", "savedqueries?$select=savedqueryid", body, prefer=True)["savedqueryid"]
        print("view", NAME, "created", vid)
    try:
        api.call("POST", "AddAppComponents", {"AppId": APP_ID, "Components": [{"@odata.type": "Microsoft.Dynamics.CRM.savedquery",
                                                                                "savedqueryid": vid}]}, solution=False)
        print("app component", NAME)
    except RuntimeError as e:
        print("app component", NAME, str(e)[:160])
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>email</entity></entities></importexportxml>"},
             solution=False)
    print("published email")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    ensure_view(Api(a.org, a.dry))
