"""Fix-round package zzz_fix1 (Scenario 1 PDF gaps): add an "Evidence" tab to every active Opportunity main form.

The tab hosts lam_/html/gap_zzz_fix1_evidence.html (record id passed), with live sub-views: roll-up and forecast categories,
Tool A / Tool B, proposal and line prices, approval thresholds and stage definitions, contract prices and Icertis, customer master,
PO run sheet, orders and measures, spec confidentiality and the PDF data set. Add-only and idempotent: replaces only its own tab,
checks every other tab is unchanged after publishing, otherwise restores the form.

  python gap_zzz_fix1.py --org https://forge-lam.crm.dynamics.com
"""
import argparse
import re
import sys

import provision_schema as ps
import provision_ui as ui
from gaplock import lock
from provision_schema import Api

ps.SOLUTION = "LamSales"
PAGE = "lam_/html/gap_zzz_fix1_evidence.html"
TAB, SEC, LABEL = "gapzf1_evidence", "gapzf1_sec_evidence", "Evidence"


def tab_names(xml):
    return re.findall(r'<tab [^>]*?name="([^"]+)"', xml)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    if "lamdemo" in a.org:
        sys.exit("zzz_fix1 is for the forge org only")
    api = Api(a.org.rstrip("/"), False)
    wr = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{PAGE}'", solution=False)["value"]
    if not wr:
        sys.exit(f"upload {PAGE} first: python upload_wr.py --org {a.org} {PAGE}")
    tab = ui.build_hero_tab(wr[0]["webresourceid"], TAB, LABEL, SEC, PAGE)
    with lock("form-opportunity"):
        forms = api.call("GET", "systemforms?$select=formid,name,formxml&$filter=objecttypecode eq 'opportunity' and type eq 2 and formactivationstate eq 1",
                         solution=False)["value"]
        for f in forms:
            xml = f["formxml"] or ""
            if "</tabs>" not in xml:
                print(f"  skip {f['name']} (no tabs)")
                continue
            others = [n for n in tab_names(xml) if n != TAB]
            new = re.sub(rf'<tab [^>]*?name="{TAB}".*?</tab>', "", xml, flags=re.S).replace("</tabs>", tab + "</tabs>", 1)
            if new != xml:
                api.call("PATCH", f"systemforms({f['formid']})", {"formxml": new}, solution=False)
            api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>opportunity</entity></entities></importexportxml>"},
                     solution=False)
            now = tab_names(api.call("GET", f"systemforms({f['formid']})?$select=formxml", solution=False)["formxml"])
            if TAB in now and [n for n in now if n != TAB] == others:
                print(f"  ok   {f['name']}: {LABEL} tab at position {now.index(TAB) + 1}, {len(others)} other tabs unchanged")
                continue
            print(f"  FAIL {f['name']}: got {now} - restoring")
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml}, solution=False)
            api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities><entity>opportunity</entity></entities></importexportxml>"},
                     solution=False)


if __name__ == "__main__":
    main()
