"""Add a "Configure" tab (lam_/html/configurator.html, BRD config rules demo) to every active Quote main form, after the Studio tab.

Add-only and idempotent, same safeguards as provision_bom3d.py: backs up each form XML once, inserts or refreshes only its own tab,
verifies every other tab is unchanged after publishing, otherwise restores the backup. provision_story.keep_story keeps the tab on rebuilds.

  python provision_cpq.py --org https://lamdemo.crm3.dynamics.com [--dry-run]
"""
import argparse
import os
import re

import provision_story as st
import provision_ui as ui
from provision_schema import Api

PAGE = "lam_/html/configurator.html"
UPLOAD = ["lam_/html/three.min.js", "lam_/html/lamkit.css", "lam_/html/lamkit.js", PAGE, "lam_/scripts/integration.js"]
ENTITY = "quote"
TAB, SEC, LABEL, ANCHOR = "lam_ttab_configure", "lam_tsec_configure", "Configure", "lam_qtab_studio"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    os.makedirs(st.BACKUP, exist_ok=True)

    print("Web resources")
    wrids = {n: st.upload(api, n, a.dry_run) for n in UPLOAD}
    tab = ui.build_hero_tab(wrids[PAGE], TAB, LABEL, SEC, PAGE)

    for f in st.forms_of(api, ENTITY):
        xml = f["formxml"] or ""
        if not re.search(r"<tabs[\s>]", xml):
            print(f"  skip {f['name']} (no tabs)")
            continue
        bk = os.path.join(st.BACKUP, f"{ENTITY}_{f['formid']}_precpq.xml")
        if not os.path.exists(bk):
            with open(bk, "w", encoding="utf-8") as fh:
                fh.write(xml)
        names = st.tab_names(xml)
        if TAB in names:
            new = re.sub(rf'<tab [^>]*?name="{TAB}".*?</tab>', lambda m: tab, xml, count=1, flags=re.S)
        else:
            anc = re.search(rf'<tab [^>]*?name="{ANCHOR}".*?</tab>', xml, flags=re.S)
            at = anc.end() if anc else re.search(r"<tabs(?:\s[^>]*)?>", xml).end()
            new = xml[:at] + tab + xml[at:]
        others = [n for n in names if n != TAB]
        if a.dry_run:
            print(f"  [dry] {f['name']}: {names[:4]}... -> {TAB}")
            continue
        if new != xml:
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": new}, solution=False)
        api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities><webresources>"
                                        + "".join(f"<webresource>{{{w}}}</webresource>" for w in wrids.values()) + "</webresources></importexportxml>"},
                 solution=False)
        now = st.tab_names(api.call("GET", f"systemforms({f['formid']})?$select=formxml", solution=False)["formxml"])
        if TAB in now and [n for n in now if n != TAB] == others:
            print(f"  ok   {f['name']}: {TAB} at position {now.index(TAB) + 1}, {len(others)} existing tabs unchanged")
            continue
        print(f"  FAIL {f['name']}: got {now} - restoring backup")
        with open(bk, encoding="utf-8") as fh:
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": fh.read()}, solution=False)
        api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities></importexportxml>"}, solution=False)


if __name__ == "__main__":
    main()
