"""s5b (Scenario 5: field parts request, resident-engineer warranty WO 34534, T&M capture, field change closure).
Idempotent. Schema (LamSales) + one "Field desk" tab on the work order forms + one "Resident engineer" tab on the customer asset forms.

  python gap_s5b.py --org https://forge-lam.crm.dynamics.com [--only schema,forms]

Tabs are named s5btab_* (not lam_*) so provision_ui re-runs do not strip them. Forms are edited under the gaplock form-<entity> locks.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api, ensure_column, ensure_table  # noqa: E402
from provision_ui import gid, webres_cell, esc  # noqa: E402
from gaplock import lock  # noqa: E402
from mobile_wo import is_embedded_wo, is_mobile_wo, mobile_wo_extras  # noqa: E402

ps.SOLUTION = "LamSales"

TABLES = {
    "lam_wocharge": dict(display="Work Order Charge Line", plural="Work Order Charge Lines", primary="Line", ownership="UserOwned"),
    "lam_fsrule": dict(display="Field Service Rule", plural="Field Service Rules", primary="Rule", ownership="UserOwned"),
}
LINE_TYPES = ["Part", "Labor", "Travel", "Expense", "Core Return"]
COVERAGE = ["Warranty", "Billable", "Entitled"]
CHARGE_STATUS = ["Captured", "Requested", "Ordered", "Shipped", "Return Open", "Return Received", "Billed", "Credited", "Consumed"]
RULE_TYPES = ["Installed base update", "Core return closure", "Warranty attribution"]
RULE_OUTCOMES = ["Auto-apply", "Steward review", "Hold closure", "Linked follow-up", "Warranty", "Billable", "No change"]

COLUMNS = {
    "lam_wocharge": [("lam_workorder", "lookup", "Work Order", "msdyn_workorder"),
                     ("lam_product", "lookup", "Product", "product"),
                     ("lam_linetype", "choice", "Line Type", LINE_TYPES),
                     ("lam_coverage", "choice", "Coverage", COVERAGE),
                     ("lam_chargestatus", "choice", "Status", CHARGE_STATUS),
                     ("lam_qty", "decimal", "Quantity", None),
                     ("lam_hours", "decimal", "Hours", None),
                     ("lam_amountusd", "decimal", "Amount (USD)", None),
                     ("lam_resource", "text", "Engineer", None),
                     ("lam_serialremoved", "text", "Removed Serial", None),
                     ("lam_serialnew", "text", "Installed Serial", None),
                     ("lam_reason", "memo", "Reason / Failure", None),
                     ("lam_commitdate", "date", "Commit Date", None),
                     ("lam_extref", "text", "External Reference", None),
                     ("lam_ibrule", "text", "Rule Applied", None)],
    "lam_fsrule": [("lam_ruletype", "choice", "Rule Type", RULE_TYPES),
                   ("lam_ruleid", "text", "Rule ID", None),
                   ("lam_condition", "memo", "Condition", None),
                   ("lam_ruleoutcome", "choice", "Outcome", RULE_OUTCOMES),
                   ("lam_rulenote", "memo", "Note", None),
                   ("lam_ruleactive", "bool", "Active", None)],
    "msdyn_workorder": [("lam_cqreference", "text", "ComplianceQuest Reference", None),
                        ("lam_billingrequest", "text", "SAP Billing Request", None),
                        ("lam_customerwindow", "text", "Customer Window Confirmation", None),
                        ("lam_fcverified", "text", "Field Change Verified Closure", None)],
    "lam_fieldchange": [("lam_priorityrank", "memo", "Priority Ranking", None)],
}

WO_TAB, WO_WR, WO_LABEL = "s5btab_field", "lam_/html/gap_s5b_wo.html", "Field desk"
AS_TAB, AS_WR, AS_LABEL = "s5btab_re", "lam_/html/gap_s5b_rewo.html", "Resident engineer"


def schema(api):
    for t, spec in TABLES.items():
        ensure_table(api, t, spec)
    for table, cols in COLUMNS.items():
        for c in cols:
            print(" ", table, c[0], ensure_column(api, table, c))
    for t in COLUMNS:
        try:
            api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{t}</entity></entities></importexportxml>"},
                     solution=False)
            print("published", t)
        except RuntimeError as e:  # large OOB entities can outlast the client timeout; the server-side publish still completes
            print("publish", t, "->", e)


def tab_xml(tab, label, wr, wrid, rows=40):
    sec_name = tab.replace("tab", "sec")
    cell = webres_cell("WebResource_" + sec_name, wr, wrid, label, rowspan=rows)
    sec = (f'<section name="{sec_name}" showlabel="false" showbar="false" id="{{{gid("section", sec_name)}}}" IsUserDefined="0" '
           f'columns="1" labelwidth="115" celllabelalignment="Left" celllabelposition="Left" locklevel="0">'
           f'<labels><label description="{esc(label)}" languagecode="1033" /></labels><rows><row>{cell}</row></rows></section>')
    return (f'<tab name="{tab}" verticallayout="true" id="{{{gid("tab", tab)}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc(label)}" languagecode="1033" /></labels><columns>'
            f'<column width="100%"><sections>{sec}</sections></column></columns></tab>')


def add_tab(api, entity, tab, label, wr, after_tabs):
    wrs = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{wr}'", solution=False)["value"]
    if not wrs:
        raise SystemExit(f"upload {wr} first (python upload_wr.py --org ... {wr})")
    wrid = wrs[0]["webresourceid"]
    with lock(f"form-{entity}"):
        forms = api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{entity}' and type eq 2", solution=False)["value"]
        ids = []
        for f in forms:
            if is_embedded_wo(f["formid"], f["name"]):
                print(f"  skip form {f['name']}: embedded in the FS Mobile booking form, kept as is")
                continue
            xml = f["formxml"]
            xml = re.sub(rf'<tab name="{tab}".*?</tab>(?=<tab |</tabs>)', "", xml, flags=re.S)
            pos = -1
            for t in after_tabs:
                m = re.search(rf'<tab name="{t}".*?</tab>', xml, flags=re.S)
                if m:
                    pos = m.end()
                    break
            if pos < 0:
                print(f"  skip form {f['name']}: no anchor tab")
                continue
            xml = xml[:pos] + tab_xml(tab, label, wr, wrid) + xml[pos:]
            if is_mobile_wo(f["formid"]):
                xml = mobile_wo_extras(xml)
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml}, solution=False)
            ids.append(f["formid"])
            print(f"  {entity} form {f['name']}: tab {tab}")
        try:
            api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{entity}</entity></entities></importexportxml>"},
                     solution=False)
        except RuntimeError as e:
            print("publish", entity, "->", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default="https://forge-lam.crm.dynamics.com")
    ap.add_argument("--only", default="schema,forms")
    a = ap.parse_args()
    api = Api(a.org, False)
    steps = a.only.split(",")
    if "schema" in steps:
        schema(api)
    if "forms" in steps:
        add_tab(api, "msdyn_workorder", WO_TAB, WO_LABEL, WO_WR, ["lam_wotab_fs", "lam_wotab_hero"])
        add_tab(api, "msdyn_customerasset", AS_TAB, AS_LABEL, AS_WR, ["lam_attab_tool", "lam_ttab_story"])


if __name__ == "__main__":
    main()
