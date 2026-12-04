"""Add an "As-maintained 3D" tab (lam_/html/bom3d.html) to the Customer Asset main form, after the Overview story tab.

Add-only and idempotent, same safeguards as provision_story.py: backs up the form XML once, inserts or refreshes only its own tab,
verifies every other tab is unchanged after publishing, otherwise restores the backup. Uploads bom3d.html and three.min.js.

  python provision_bom3d.py --org https://forge-lam.crm.dynamics.com [--dry-run]
"""
import argparse
import os
import re

import provision_story as st
import provision_ui as ui
from provision_schema import Api

PAGE = "lam_/html/bom3d.html"
UPLOAD = ["lam_/html/three.min.js", PAGE]
ENTITY, FORM = "msdyn_customerasset", "Customer Asset"
TAB, SEC, LABEL = "lam_ttab_bom3d", "lam_tsec_bom3d", "As-maintained 3D"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    os.makedirs(st.BACKUP, exist_ok=True)

    print("Web resources")
    wrids = {n: st.upload(api, n, a.dry_run) for n in UPLOAD}
    tab = ui.build_hero_tab(wrids[PAGE], TAB, LABEL, SEC, PAGE).replace('rowspan="30"', 'rowspan="18"')

    f = [x for x in st.forms_of(api, ENTITY) if x["name"] == FORM][0]
    xml = f["formxml"]
    bk = os.path.join(st.BACKUP, f"{ENTITY}_{f['formid']}_prebom3d.xml")
    if not os.path.exists(bk):
        with open(bk, "w", encoding="utf-8") as fh:
            fh.write(xml)
    names = st.tab_names(xml)
    if TAB in names:
        new = re.sub(rf'<tab [^>]*?name="{TAB}".*?</tab>', lambda m: tab, xml, count=1, flags=re.S)
    else:
        story = re.search(r'<tab [^>]*?name="lam_ttab_story".*?</tab>', xml, flags=re.S)
        at = story.end() if story else re.search(r"<tabs(?:\s[^>]*)?>", xml).end()
        new = xml[:at] + tab + xml[at:]
    others = [n for n in names if n != TAB]
    if a.dry_run:
        print(f"  [dry] {FORM}: tabs {names[:4]}... -> {TAB}")
        return
    if new != xml:
        api.call("PATCH", f"systemforms({f['formid']})", {"formxml": new}, solution=False)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities><webresources>"
                                    + "".join(f"<webresource>{{{w}}}</webresource>" for w in wrids.values()) + "</webresources></importexportxml>"},
             solution=False)
    now = st.tab_names(api.call("GET", f"systemforms({f['formid']})?$select=formxml", solution=False)["formxml"])
    if TAB in now and [n for n in now if n != TAB] == others:
        print(f"  ok   {FORM}: {TAB} at position {now.index(TAB) + 1}, {len(others)} existing tabs unchanged")
        return
    print(f"  FAIL {FORM}: got {now} - restoring backup")
    with open(bk, encoding="utf-8") as fh:
        api.call("PATCH", f"systemforms({f['formid']})", {"formxml": fh.read()}, solution=False)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities></importexportxml>"}, solution=False)


if __name__ == "__main__":
    main()
