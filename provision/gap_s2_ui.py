"""Scenario 2 rework (Phase 1): Customer Asset form tabs "Upgrades" and "Evaluation" hosting the record-scoped pages. Idempotent.

  python gap_s2_ui.py --org https://forge-lam.crm.dynamics.com

The pages and lam_/scripts/s2.js must be uploaded first; the quote / booking / opportunity buttons and the Bookings list
"View Intake Board" command are in provision_ribbon.py. The Scenario 2 console (gap_s2_variants.html) stays as a hidden fallback.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api  # noqa: E402

ps.SOLUTION = "LamSales"
APP_ID = "3a038ca4-194d-51e9-9ef4-2d3c08da98a2"
ENT = "msdyn_customerasset"
TABS = [("s2_upgrades", "Upgrades", "lam_/html/asset_upgrades.html", 30),
        ("s2_evaluation", "Evaluation", "lam_/html/asset_evaluation.html", 30)]


def tabs(api):
    from gaplock import lock
    from provision_ui import esc, gid, webres_cell
    xml_tabs, wrids = "", []
    for name, label, wr, rows in TABS:
        w = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{wr}'", solution=False)["value"]
        if not w:
            raise SystemExit(f"upload {wr} first")
        wrids.append(w[0]["webresourceid"])
        cell = webres_cell(f"{name}_wr", wr, wrids[-1], label=label, rowspan=rows)
        sec = (f'<section name="{name}_s" showlabel="false" showbar="false" id="{{{gid("section", name)}}}" IsUserDefined="0" columns="1" '
               f'locklevel="0"><labels><label description="{esc(label)}" languagecode="1033" /></labels><rows><row>{cell}</row></rows></section>')
        xml_tabs += (f'<tab name="{name}" verticallayout="true" id="{{{gid("tab", name, ENT)}}}" IsUserDefined="0" expanded="true" locklevel="0" '
                     f'showlabel="true"><labels><label description="{esc(label)}" languagecode="1033" /></labels><columns>'
                     f'<column width="100%"><sections>{sec}</sections></column></columns></tab>')
    with lock(f"form-{ENT}"):
        for f in api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{ENT}' and type eq 2 "
                                 "and formactivationstate eq 1", solution=False)["value"]:
            xml = f["formxml"] or ""
            if "</tabs>" not in xml:
                continue
            xml2 = xml
            for name, *_ in TABS:
                xml2 = re.sub(rf'<tab name="{name}".*?</tab>', "", xml2, flags=re.S)
            xml2 = xml2.replace("</tabs>", xml_tabs + "</tabs>", 1)
            if xml2 != xml:
                api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml2})
                print("form", ENT, f["name"], "tabs", ", ".join(t[1] for t in TABS))
    wrx = "".join(f"<webresource>{{{w}}}</webresource>" for w in wrids)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENT}</entity></entities><webresources>{wrx}"
                                                    f"</webresources><appmodules><appmodule>{APP_ID}</appmodule></appmodules></importexportxml>"})
    print("published")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    tabs(Api(a.org, False))


if __name__ == "__main__":
    main()
