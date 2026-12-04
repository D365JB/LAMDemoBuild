"""Deals & Packages: package opportunity type, the deal -> package lookup and the form tabs that host lam_/html/dealspkg.html. Idempotent.

  python gap_dealpkg.py --org https://forge-lam.crm.dynamics.com [--schema-only]

- opportunity.lam_opptype  adds "Package" (520000005): a grouping row with no value of its own (Account > Package > Deal)
- opportunity.lam_package  lookup from a deal to its package
- account main forms       tab "Deals & Packages" (scenes 1.4 / 1.5), never the first tab
- lead main forms          tab "Prospect slot" (slide 193)
- opportunity main forms   tab "Deal hierarchy" (package / deal / strategic tree from the record)
The old Scenario 1b cockpit (gap_s1b_cockpit.html) is left in place as a hidden fallback.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api, ensure_column  # noqa: E402

ps.SOLUTION = "LamSales"
APP_ID = "3a038ca4-194d-51e9-9ef4-2d3c08da98a2"
WR = "lam_/html/dealspkg.html"
OPPTYPES = ["Strategic", "Deal", "Transaction", "Planning Placeholder", "Volume Purchase Agreement", "Package"]
TABS = [("account", "dealpkg_account", "Deals & Packages", 30),
        ("lead", "dealpkg_lead", "Prospect slot", 22),
        ("opportunity", "dealpkg_opp", "Deal hierarchy", 26)]


def schema(api):
    print("opportunity lam_opptype", ensure_column(api, "opportunity", ("lam_opptype", "choice", "Lam Opportunity Type", OPPTYPES)))
    print("opportunity lam_package", ensure_column(api, "opportunity", ("lam_package", "lookup", "Package", "opportunity")))
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>opportunity</entity></entities></importexportxml>"})


def tabs(api):
    from gaplock import lock
    from provision_ui import esc, gid, webres_cell
    wr = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{WR}'", solution=False)["value"]
    if not wr:
        raise SystemExit(f"upload {WR} first")
    wrid = wr[0]["webresourceid"]
    for ent, name, label, rows in TABS:
        cell = webres_cell(f"{name}_wr", WR, wrid, label=label, rowspan=rows)
        sec = (f'<section name="{name}_s" showlabel="false" showbar="false" id="{{{gid("section", name)}}}" IsUserDefined="0" columns="1" '
               f'locklevel="0"><labels><label description="{esc(label)}" languagecode="1033" /></labels><rows><row>{cell}</row></rows></section>')
        tab = (f'<tab name="{name}" verticallayout="true" id="{{{gid("tab", name, ent)}}}" IsUserDefined="0" expanded="true" locklevel="0" '
               f'showlabel="true"><labels><label description="{esc(label)}" languagecode="1033" /></labels><columns>'
               f'<column width="100%"><sections>{sec}</sections></column></columns></tab>')
        with lock(f"form-{ent}"):
            for f in api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{ent}' and type eq 2 "
                                     "and formactivationstate eq 1", solution=False)["value"]:
                xml = f["formxml"] or ""
                if "</tabs>" not in xml or xml.count("<tab ") < 1:
                    continue
                xml2 = re.sub(rf'<tab name="{name}".*?</tab>', "", xml, flags=re.S).replace("</tabs>", tab + "</tabs>", 1)
                if xml2 != xml:
                    api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
                    print("form", ent, f["name"], "tab", label)
    ents = "".join(f"<entity>{e}</entity>" for e, *_ in TABS)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities>{ents}</entities><webresources><webresource>{{{wrid}}}"
                                                    f"</webresource></webresources><appmodules><appmodule>{APP_ID}</appmodule></appmodules>"
                                                    "</importexportxml>"})
    print("published")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--schema-only", action="store_true")
    a = ap.parse_args()
    api = Api(a.org, False)
    schema(api)
    if not a.schema_only:
        tabs(api)


if __name__ == "__main__":
    main()
