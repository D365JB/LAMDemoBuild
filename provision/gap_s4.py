"""s4 (Scenario 4: spares order to cash): schema, configuration table, supply-request table and the case tab.
Idempotent. Adds a "Spares Fulfilment" tab (fields: entitlement applied, validation results, fulfilment history,
closure criteria, supply request) to the active incident main forms under lock form-incident, followed by a
"Spares Case Lens" tab (lam_/html/gap_fix4_case.html, bound to the open case). The tab names do not
start with lam_ so provision_ui keeps them when it rebuilds its own tabs.

  python gap_s4.py --org https://forge-lam.crm.dynamics.com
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

TABLES = {
    "lam_sparesconfig": (dict(display="Spares Rule", plural="Spares Rules", primary="Rule", ownership="OrganizationOwned"), [
        ("lam_area", "text", "Area", None),
        ("lam_value", "text", "Setting", None),
        ("lam_description", "memo", "What it controls", None)]),
    "lam_supplyrequest": (dict(display="Supply Request", plural="Supply Requests", primary="Supply request", ownership="UserOwned"), [
        ("lam_product", "lookup", "Part", "product"),
        ("lam_qty", "int", "Quantity", None),
        ("lam_needdate", "date", "Need date", None),
        ("lam_supplycommitdate", "date", "Supply commit date", None),
        ("lam_srstatus", "text", "Status", None),
        ("lam_supplier", "text", "Supplier / source", None),
        ("lam_expeditecost", "money", "Cost to expedite", None),
        ("lam_cases", "memo", "Linked cases (shared shortage)", None),
        ("lam_history", "memo", "Supply commit history", None)]),
}

TASK_EXC = ["Missing Price", "Price Discrepancy", "Credit Hold", "Trade Restriction", "Part Extension", "Entitlement Review",
            "Sender Scope", "Order Change", "Supply Shortage", "Booking Issue", "Price Request", "Lifecycle Notice",
            "Not Sold as Spare", "Quality Block", "Cancellation", "Return Request", "Priority Override", "Transit Delay",
            "Fee Approval", "Supplier Verification", "Supply Slip", "Expedite Rejected", "Spares Escalation"]

COLUMNS = {
    "incident": [("lam_entitlementapplied", "memo", "Entitlement applied (with reason)", None),
                 ("lam_validationresults", "memo", "Validation results (SAP, MDM, CQ, Kinaxis)", None),
                 ("lam_fulfilmenthistory", "memo", "Fulfilment, commit and notification history", None),
                 ("lam_closurecriteria", "memo", "Closure criteria and continuing work", None),
                 ("lam_supplyrequest", "lookup", "Supply request", "lam_supplyrequest")],
    "contact": [("lam_notificationprefs", "text", "Spares notification preferences", None)],
    "product": [("lam_stockbyplant", "text", "Stock by plant (synthetic)", None)],
    "salesorderdetail": [("lam_shiptoref", "text", "Line ship-to", None)],
    "task": [("lam_exceptiontype", "choice", "Exception type", TASK_EXC)],
}

CASE_FIELDS = [("lam_entitlementapplied", "Entitlement applied"), ("lam_validationresults", "Validation results"),
               ("lam_fulfilmenthistory", "Fulfilment & notifications"), ("lam_closurecriteria", "Closure"),
               ("lam_supplyrequest", "Supply request"), ("lam_commitdate", "Commit date"), ("lam_sapsoid", "SAP order")]
FORM_FIELDS = {"lam_supplyrequest": ["lam_product", "lam_qty", "lam_needdate", "lam_supplycommitdate", "lam_srstatus", "lam_supplier",
                                     "lam_expeditecost", "lam_cases", "lam_history"],
               "lam_sparesconfig": ["lam_area", "lam_value", "lam_description"]}
VIEW_COLS = {"lam_sparesconfig": ["lam_name", "lam_area", "lam_value", "lam_description"],
             "lam_supplyrequest": ["lam_name", "lam_product", "lam_qty", "lam_needdate", "lam_supplycommitdate", "lam_srstatus"]}


CONSOLE_WR = "lam_/html/gap_s4_console.html"
LENS_WR = "lam_/html/gap_fix4_case.html"


def lens_tab(lwrid):
    from provision_ui import esc, gid, section, webres_cell
    sec = section("gaps4_lens_sec", "Spares case lens", [webres_cell("WebResource_gaps4_lens", LENS_WR, lwrid, "Spares case lens", rowspan=60)])
    return (f'<tab name="gaps4_lens" verticallayout="true" id="{{{gid("tab", "gaps4_lens", "incident")}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc("Spares Case Lens")}" languagecode="1033" /></labels><columns>'
            f'<column width="100%"><sections>{sec}</sections></column></columns></tab>')


def case_tab(types, wrid=None):
    from provision_ui import esc, field_cell, gid, section, webres_cell
    cells = [field_cell(f, lbl, types, cid=f"gaps4_{f}") for f, lbl in CASE_FIELDS]
    console = section("gaps4_console_sec", "Spares console",
                      [webres_cell("WebResource_gaps4_console", CONSOLE_WR, wrid, "Spares console", rowspan=40)]) if wrid else ""
    return (f'<tab name="gaps4_fulfil" verticallayout="true" id="{{{gid("tab", "gaps4_fulfil", "incident")}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc("Spares Fulfilment")}" languagecode="1033" /></labels><columns>'
            f'<column width="100%"><sections>{console}{section("gaps4_fulfil_sec", "Entitlement, validation, fulfilment and closure", cells)}'
            f'</sections></column></columns></tab>')


def patch_case_form(api):
    from gaplock import lock
    from provision_ui import attr_types
    types = attr_types(api, "incident")
    wr = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{CONSOLE_WR}'", solution=False)["value"]
    wrid = wr[0]["webresourceid"] if wr else None
    if not wrid:
        print(f"WARNING {CONSOLE_WR} not uploaded: case tab built without the console (run upload_wr.py, then re-run)")
    lw = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{LENS_WR}'", solution=False)["value"]
    lwrid = lw[0]["webresourceid"] if lw else None
    if not lwrid:
        print(f"WARNING {LENS_WR} not uploaded: Spares Case Lens tab skipped (run upload_wr.py, then re-run)")
    with lock("form-incident"):
        forms = api.call("GET", "systemforms?$select=formid,name,formxml&$filter=objecttypecode eq 'incident' and type eq 2 and formactivationstate eq 1",
                         solution=False)["value"]
        for f in forms:
            xml = f["formxml"] or ""
            if "</tabs>" not in xml or 'name="lam_ctab_lam"' not in xml:
                continue
            xml2 = re.sub(r'<tab name="gaps4_(fulfil|lens)".*?</tab>', "", xml, flags=re.S)
            tab = case_tab(types, wrid) + (lens_tab(lwrid) if lwrid else "")
            xml2 = xml2.replace('<tab name="lam_ctab_lam"', tab + '<tab name="lam_ctab_lam"', 1)
            if xml2 != xml:
                api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
                print("form incident", f["name"], "patched")
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>incident</entity></entities></importexportxml>"})


def patch_table_ui(api, table):
    from provision_ui import attr_types, field_cell
    types = attr_types(api, table)
    for f in api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{table}' and type eq 2", solution=False)["value"]:
        xml = f["formxml"] or ""
        if "gaps4_" in xml or "<rows>" not in xml:
            continue
        labels = {c[0]: c[2] for c in TABLES[table][1]}
        cells = "".join(f"<row>{field_cell(c, labels[c], types, cid=f'gaps4_{c}')}</row>" for c in FORM_FIELDS[table])
        i = xml.index("</rows>")
        xml2 = xml[:i] + cells + xml[i:]
        api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
        print("form", table, f["name"], "patched")
    for v in api.call("GET", f"savedqueries?$select=savedqueryid,name,querytype,fetchxml,layoutxml&$filter=returnedtypecode eq '{table}' and (querytype eq 0 or querytype eq 2)",
                      solution=False)["value"]:
        cols = VIEW_COLS[table]
        fetch = re.sub(r"<attribute [^>]*/>", "", v["fetchxml"])
        fetch = fetch.replace("<order ", "".join(f'<attribute name="{c}" />' for c in cols) + "<order ", 1) if "<order " in fetch else \
            fetch.replace("</entity>", "".join(f'<attribute name="{c}" />' for c in cols) + "</entity>", 1)
        idc = f"{table}id"
        if f'name="{idc}"' not in fetch:
            fetch = fetch.replace("<attribute ", f'<attribute name="{idc}" /><attribute ', 1)
        lay = (f'<grid name="resultset" object="{v["layoutxml"].split("object=\"")[1].split("\"")[0]}" jump="lam_name" select="1" icon="1" preview="1">'
               f'<row name="result" id="{idc}">' + "".join(f'<cell name="{c}" width="{300 if c == "lam_description" else 160}" />' for c in cols)
               + "</row></grid>")
        api.call("PATCH", f"savedqueries({v['savedqueryid']})", {"fetchxml": fetch, "layoutxml": lay})
        print("view", table, v["name"], "patched")


def add_to_app(api, table):
    md = api.call("GET", f"EntityDefinitions(LogicalName='{table}')?$select=MetadataId", solution=False)
    try:
        api.call("POST", "AddAppComponents", {"AppId": APP_ID, "Components": [{"@odata.type": "Microsoft.Dynamics.CRM.entity",
                                                                                "entityid": md["MetadataId"]}]}, solution=False)
        print("app component", table)
    except RuntimeError as e:
        print("app component", table, str(e)[:160])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--skip-forms", action="store_true")
    a = ap.parse_args()
    api = Api(a.org, False)
    for t, (spec, cols) in TABLES.items():
        ensure_table(api, t, spec)
        for c in cols:
            print(t, c[0], ensure_column(api, t, c))
    for table, cols in COLUMNS.items():
        for c in cols:
            print(table, c[0], ensure_column(api, table, c))
    ents = "".join(f"<entity>{t}</entity>" for t in list(TABLES) + list(COLUMNS))
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities>{ents}</entities></importexportxml>"})
    if not a.skip_forms:
        for t in TABLES:
            patch_table_ui(api, t)
            add_to_app(api, t)
        patch_case_form(api)
        api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities>{ents}</entities>"
                                                        f"<appmodules><appmodule>{APP_ID}</appmodule></appmodules></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
