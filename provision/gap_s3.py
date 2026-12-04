"""s3 (Scenario 3: sell and activate service contracts): schema, environment variables and the Contract Desk tab.
Idempotent. Adds a "Contract Desk" tab (lam_/html/gap_s3_desk.html) to the active main forms of quote and msdyn_agreement
under the form locks; the tab name does not start with lam_ so provision_ui keeps it when it rebuilds its own tabs.

  python gap_s3.py --org https://forge-lam.crm.dynamics.com
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api, attr_body, ensure_column, ensure_table  # noqa: E402

ps.SOLUTION = "LamSales"
WR = "lam_/html/gap_s3_desk.html"
PRICING_STEPS = ('[{"key": "list", "label": "List price", "seq": 1}, {"key": "proration", "label": "Co-terminus proration", "seq": 2}, '
                 '{"key": "volume", "label": "Volume discount", "seq": 3}, {"key": "requested", "label": "Requested discount", "seq": 4}, '
                 '{"key": "net", "label": "Net price", "seq": 9}]')

PRICE_TABLE = ("lam_customerprice", dict(display="Customer Price", plural="Customer Prices", primary="Name", ownership="UserOwned"))
PRICE_COLS = [("lam_account", "lookup", "Account", "account"),
              ("lam_product", "lookup", "Product", "product"),
              ("lam_productnumber", "text", "Product number", None),
              ("lam_unit", "text", "Unit", None),
              ("lam_effectivefrom", "date", "Effective from", None),
              ("lam_expiry", "date", "Expiry", None),
              ("lam_sourcecontract", "text", "Source contract", None)]
PRICE_DEC4 = [("lam_listprice", "List price"), ("lam_customerprice", "Customer price"), ("lam_contractprice", "Contract price"),
              ("lam_bandmin", "Band minimum"), ("lam_bandmax", "Band maximum")]

COLUMNS = {
    "msdyn_agreement": [("lam_activationtrigger", "choice", "Activation trigger", ["On signature", "On PO received", "On start date", "Manual"]),
                        ("lam_activationstatus", "text", "Activation status", None),
                        ("lam_icertisstatus", "text", "Icertis status", None),
                        ("lam_icertisevents", "memo", "Icertis status events", None),
                        ("lam_bookingchecklist", "memo", "Booking checklist", None),
                        ("lam_ponumber", "text", "Customer PO", None),
                        ("lam_pocontractref", "text", "PO contract reference", None),
                        ("lam_poamount", "money", "PO amount", None),
                        ("lam_renewalleaddays", "int", "Renewal lead days", None),
                        ("lam_activatedon", "date", "Activated on", None)],
    "quote": [("lam_quoterelease", "choice", "Quote release", ["Not released", "Pending", "Released", "Rejected"]),
              ("lam_quotereleasedby", "text", "Released by (Quote Approver)", None),
              ("lam_quotereleasedon", "date", "Released on", None),
              ("lam_priorquote", "lookup", "Revision of", "quote")],
    "entitlement": [("lam_approvedexceptions", "memo", "Approved exceptions", None)],
    "lam_approvalrule": [("lam_region", "text", "Region", None)],
}

ENV = [("lam_S3AsOfDate", "Scenario 3 demo as-of date", "2026-12-17",
        "Business date for Scenario 3 (coverage, terms, contracts, activation, renewal). Blank = today. A request 'asOf' overrides it."),
       ("lam_S3QuoteApproverGate", "Scenario 3 Quote Approver gate", "on", "'off' lets the customer accept without a Quote Approver release."),
       ("lam_S3BookingGate", "Scenario 3 booking checklist gate", "on", "'off' lets a contract activate without the booking checklist."),
       ("lam_S3RenewalLeadDays", "Scenario 3 default renewal lead days", "120", "Days before contract end the renewal window opens."),
       ("lam_S3PricingSteps", "Scenario 3 services pricing steps", PRICING_STEPS,
        "JSON list of the services price waterfall steps (key, label, seq). Labels and order are configurable; keys: list, proration, "
        "volume, requested, net. Edited on the quote Contract Desk.")]


def ensure_view(api):
    """Region column on the Active Approval Rules view (regional thresholds)."""
    from gaplock import lock
    with lock("view-lam_approvalrule"):
        for v in api.call("GET", "savedqueries?$select=savedqueryid,name,layoutxml,fetchxml&$filter=returnedtypecode eq 'lam_approvalrule' and querytype eq 0",
                          solution=False)["value"]:
            if v["name"] != "Active Approval Rules" or "lam_region" in (v["layoutxml"] or ""):
                continue
            lay = v["layoutxml"].replace('<cell name="lam_appliesto" width="130" />', '<cell name="lam_appliesto" width="130" /><cell name="lam_region" width="100" />')
            fx = v["fetchxml"].replace('<attribute name="lam_appliesto" />', '<attribute name="lam_appliesto" /><attribute name="lam_region" />')
            if 'name="lam_region"' not in fx:
                fx = fx.replace("</entity>", '<attribute name="lam_region" /></entity>', 1)
            api.call("PATCH", f"savedqueries({v['savedqueryid']})", {"layoutxml": lay, "fetchxml": fx})
            print("view", v["name"], "patched")
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>lam_approvalrule</entity></entities></importexportxml>"})


def ensure_env(api):
    for schema, name, default, desc in ENV:
        f = api.call("GET", f"environmentvariabledefinitions?$select=environmentvariabledefinitionid,defaultvalue&$filter=schemaname eq '{schema}'",
                     solution=False)["value"]
        if f:
            print("env", schema, "exists", f[0].get("defaultvalue"))
            continue
        api.call("POST", "environmentvariabledefinitions", {"schemaname": schema, "displayname": name, "description": desc,
                                                            "type": 100000000, "defaultvalue": default})
        print("env", schema, "created")


def ensure_dec4(api, table, name, display):
    if api.exists(f"EntityDefinitions(LogicalName='{table}')/Attributes(LogicalName='{name}')?$select=LogicalName"):
        return "exists"
    body = attr_body(name, "decimal", display, None)
    body["Precision"] = 4
    api.call("POST", f"EntityDefinitions(LogicalName='{table}')/Attributes", body)
    return "created"


def desk_tab(wrid, entity):
    from provision_ui import esc, gid, section, webres_cell
    cell = webres_cell(f"WebResource_gaps3_desk_{entity}", WR, wrid, "Contract Desk", rowspan=40)
    return (f'<tab name="gaps3_desk" verticallayout="true" id="{{{gid("tab", "gaps3_desk", entity)}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc("Contract Desk")}" languagecode="1033" /></labels><columns>'
            f'<column width="100%"><sections>{section("gaps3_desk_" + entity, "Contract Desk", [cell])}</sections></column></columns></tab>')


def patch_forms(api):
    import re
    from gaplock import lock
    wr = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{WR}'", solution=False)["value"]
    if not wr:
        raise SystemExit(f"upload {WR} first (upload_wr.py)")
    wrid = wr[0]["webresourceid"]
    for entity in ("quote", "msdyn_agreement"):
        with lock(f"form-{entity}"):
            forms = api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{entity}' and type eq 2 and formactivationstate eq 1",
                             solution=False)["value"]
            for f in forms:
                xml = f["formxml"] or ""
                if "</tabs>" not in xml:
                    continue
                xml2 = re.sub(r'<tab name="gaps3_desk".*?</tab>', "", xml, flags=re.S)
                xml2 = xml2.replace("</tabs>", desk_tab(wrid, entity) + "</tabs>", 1)
                if xml2 != xml:
                    api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
                    print("form", entity, f["name"], "patched")
            api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{entity}</entity></entities></importexportxml>"})


def ensure_collateral_option(api):
    """Knowledge article type 'Value Collateral' (case studies, uptime value models) surfaced on the Proposal tab."""
    md = api.call("GET", "EntityDefinitions(LogicalName='knowledgearticle')/Attributes(LogicalName='lam_articletype')/"
                         "Microsoft.Dynamics.CRM.PicklistAttributeMetadata?$select=LogicalName&$expand=OptionSet($select=Options)", solution=False)
    if any(o["Value"] == COLLATERAL_TYPE for o in md["OptionSet"]["Options"]):
        return "exists"
    api.call("POST", "InsertOptionValue", {"EntityLogicalName": "knowledgearticle", "AttributeLogicalName": "lam_articletype", "Value": COLLATERAL_TYPE,
                                           "Label": {"LocalizedLabels": [{"Label": "Value Collateral", "LanguageCode": 1033}]},
                                           "SolutionUniqueName": ps.SOLUTION})
    return "created"


COLLATERAL_TYPE = 520000005


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--skip-forms", action="store_true")
    ap.add_argument("--only-collateral", action="store_true")
    a = ap.parse_args()
    api = Api(a.org, False)
    print("knowledgearticle lam_articletype Value Collateral", ensure_collateral_option(api))
    if a.only_collateral:
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>knowledgearticle</entity></entities></importexportxml>"})
        return
    t, spec = PRICE_TABLE
    ensure_table(api, t, spec)
    for c in PRICE_COLS:
        print(t, c[0], ensure_column(api, t, c))
    for n, d in PRICE_DEC4:
        print(t, n, ensure_dec4(api, t, n, d))
    for table, cols in COLUMNS.items():
        for c in cols:
            print(table, c[0], ensure_column(api, table, c))
    ensure_env(api)
    ensure_view(api)
    if not a.skip_forms:
        patch_forms(api)
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>lam_customerprice</entity><entity>quote</entity>"
                                                    "<entity>msdyn_agreement</entity><entity>entitlement</entity></entities></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
