"""s1b (Scenario 1 order/booking): booking-rule table, PO currency columns and the account "Booking rules" tab. Idempotent.

  python gap_s1b.py --org https://forge-lam.crm.dynamics.com

- lam_bookingrule      customer booking rules as governed data: account, rule type, value, effective from/to, status, approved by
- lam_booking          lam_pocurrency / lam_exchangerate / lam_poamountdoc: PO in its own currency, supplied rate, converted on booking
- account main forms   tab "Booking rules": the account's current rule fields + the rule versions subgrid (lock form-account)
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api, ensure_column, ensure_table  # noqa: E402

ps.SOLUTION = "LamSales"
APP_ID = "3a038ca4-194d-51e9-9ef4-2d3c08da98a2"
RULE = "lam_bookingrule"
RULE_TYPES = ["Payment terms", "Incoterms", "Warranty terms", "Documents required"]
RULE_STATUS = ["Draft", "In approval", "Approved", "Superseded"]

TABLES = {RULE: (dict(display="Booking Rule", plural="Booking Rules", primary="Rule", ownership="UserOwned"), [
    ("lam_account", "lookup", "Customer", "account"),
    ("lam_ruletype", "choice", "Rule type", RULE_TYPES),
    ("lam_rulevalue", "text", "Rule value", None),
    ("lam_effectivefrom", "date", "Effective from", None),
    ("lam_effectiveto", "date", "Effective to", None),
    ("lam_rulestatus", "choice", "Status", RULE_STATUS),
    ("lam_approvedby", "text", "Approved by", None),
    ("lam_changereason", "memo", "Change reason", None)])}
COLUMNS = {"lam_booking": [("lam_pocurrency", "text", "PO currency", None),
                           ("lam_exchangerate", "decimal", "Supplied exchange rate (per USD)", None),
                           ("lam_poamountdoc", "decimal", "PO amount (PO currency)", None)]}
FORM_FIELDS = ["lam_account", "lam_ruletype", "lam_rulevalue", "lam_effectivefrom", "lam_effectiveto", "lam_rulestatus", "lam_approvedby",
               "lam_changereason"]
VIEW_COLS = ["lam_name", "lam_ruletype", "lam_rulevalue", "lam_effectivefrom", "lam_effectiveto", "lam_rulestatus", "lam_approvedby"]
ACCOUNT_FIELDS = [("paymenttermscode", "Payment terms (current)"), ("lam_incoterms", "Incoterms (current)"),
                  ("lam_warrantyterms", "Warranty terms (current)"), ("lam_docsrequired", "Documents required (current)"),
                  ("lam_bookingruleseffective", "Current rules effective from")]
CLS = {"String": "{4273EDBD-AC1D-40d3-9FB2-095C621B552D}", "Picklist": "{3EF39988-22BB-4f0b-BBBE-64B5A3748AEE}",
       "Boolean": "{67FAC785-CD58-4f9f-ABB3-4B7DDC6ED5ED}", "DateTime": "{5B773807-9FB2-42db-97C3-7A91EFF8ADFF}",
       "Memo": "{E0DECE4B-6FC8-4a8f-A065-082708572369}", "Lookup": "{270BD3DB-D9AF-4782-9025-509E298DEC0A}",
       "Decimal": "{C3EFE0C3-0EC6-42be-8349-CBD9079DFD8E}", "Money": "{533B9E00-756B-4312-95A0-DC888637AC78}"}


def cell(field, label, types, cid):
    from provision_ui import esc, gid
    return (f'<cell id="{{{gid("cell", cid)}}}" showlabel="true" locklevel="0"><labels><label description="{esc(label)}" languagecode="1033" /></labels>'
            f'<control id="{cid}" classid="{CLS.get(types[field], CLS["String"])}" datafieldname="{field}" disabled="false" /></cell>')


def rule_ui(api):
    from provision_ui import attr_types
    types = attr_types(api, RULE)
    labels = {c[0]: c[2] for c in TABLES[RULE][1]}
    for f in api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{RULE}' and type eq 2", solution=False)["value"]:
        xml = f["formxml"] or ""
        if "gaps1b_" in xml or "<rows>" not in xml:
            continue
        cells = "".join(f"<row>{cell(c, labels[c], types, f'gaps1b_{c}')}</row>" for c in FORM_FIELDS)
        i = xml.index("</rows>")
        api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml[:i] + cells + xml[i:]})
        print("form", RULE, f["name"], "patched")
    for v in api.call("GET", f"savedqueries?$select=savedqueryid,name,fetchxml,layoutxml&$filter=returnedtypecode eq '{RULE}' and "
                             "(querytype eq 0 or querytype eq 2)", solution=False)["value"]:
        fetch = re.sub(r"<attribute [^>]*/>", "", v["fetchxml"])
        attrs = "".join(f'<attribute name="{c}" />' for c in [f"{RULE}id"] + VIEW_COLS)
        fetch = re.sub(r"<order [^>]*/>", "", fetch)
        fetch = fetch.replace("</entity>", attrs + '<order attribute="lam_ruletype" descending="false" />'
                                                  '<order attribute="lam_effectivefrom" descending="false" /></entity>', 1)
        obj = v["layoutxml"].split('object="')[1].split('"')[0]
        lay = (f'<grid name="resultset" object="{obj}" jump="lam_name" select="1" icon="1" preview="1"><row name="result" id="{RULE}id">'
               + "".join(f'<cell name="{c}" width="{220 if c in ("lam_rulevalue", "lam_name") else 120}" />' for c in VIEW_COLS) + "</row></grid>")
        api.call("PATCH", f"savedqueries({v['savedqueryid']})", {"fetchxml": fetch, "layoutxml": lay})
        print("view", RULE, v["name"], "patched")
    md = api.call("GET", f"EntityDefinitions(LogicalName='{RULE}')?$select=MetadataId", solution=False)
    try:
        api.call("POST", "AddAppComponents", {"AppId": APP_ID, "Components": [{"@odata.type": "Microsoft.Dynamics.CRM.entity",
                                                                                "entityid": md["MetadataId"]}]}, solution=False)
        print("app component", RULE)
    except RuntimeError as e:
        print("app component", RULE, str(e)[:160])


def account_tab(api):
    from gaplock import lock
    from provision_ui import attr_types, esc, gid, grid_cell, section
    types = attr_types(api, "account")
    view = api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{RULE}' and querytype eq 0 and isdefault eq true",
                    solution=False)["value"]
    view = view[0]["savedqueryid"] if view else api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{RULE}' "
                                                                "and querytype eq 0", solution=False)["value"][0]["savedqueryid"]
    rel = api.call("GET", f"EntityDefinitions(LogicalName='{RULE}')/ManyToOneRelationships?$select=SchemaName"
                          "&$filter=ReferencingAttribute eq 'lam_account'", solution=False)["value"][0]["SchemaName"]
    cur = section("gaps1b_rules_cur", "Current booking rules (on the customer master)",
                  [cell(f, lbl, types, f"gaps1b_{f}") for f, lbl in ACCOUNT_FIELDS if f in types])
    grid = section("gaps1b_rules_grid", "Booking rule versions",
                   [grid_cell("gaps1b_rulegrid", "Booking rules (governed, with effective dates)", rel, target=RULE, view=view)])
    tab = (f'<tab name="gaps1b_rules" verticallayout="true" id="{{{gid("tab", "gaps1b_rules", "account")}}}" IsUserDefined="0" expanded="true" '
           f'locklevel="0" showlabel="true"><labels><label description="{esc("Booking rules")}" languagecode="1033" /></labels><columns>'
           f'<column width="35%"><sections>{cur}</sections></column><column width="65%"><sections>{grid}</sections></column></columns></tab>')
    with lock("form-account"):
        forms = api.call("GET", "systemforms?$select=formid,name,formxml&$filter=objecttypecode eq 'account' and type eq 2 and formactivationstate eq 1",
                         solution=False)["value"]
        for f in forms:
            xml = f["formxml"] or ""
            if "</tabs>" not in xml:
                continue
            xml2 = re.sub(r'<tab name="gaps1b_rules".*?</tab>', "", xml, flags=re.S).replace("</tabs>", tab + "</tabs>", 1)
            if xml2 != xml:
                api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
                print("form account", f["name"], "patched")
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>account</entity></entities></importexportxml>"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org, False)
    for t, (spec, cols) in TABLES.items():
        ensure_table(api, t, spec)
        for c in cols:
            print(t, c[0], ensure_column(api, t, c))
    for t, cols in COLUMNS.items():
        for c in cols:
            print(t, c[0], ensure_column(api, t, c))
    ents = "".join(f"<entity>{t}</entity>" for t in list(TABLES) + list(COLUMNS))
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities>{ents}</entities></importexportxml>"})
    rule_ui(api)
    account_tab(api)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities>{ents}</entities>"
                                                    f"<appmodules><appmodule>{APP_ID}</appmodule></appmodules></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
