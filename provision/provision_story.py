"""Add a first "Story" / "Summary" tab (lam_/html/story.html) to the main forms of records that have no bespoke page.

Add-only and idempotent: never removes or reorders anything. For every active main form of each entity below it
  1. backs up the form XML (provision/formbackup/<entity>_<formid>.xml, first run only),
  2. inserts the hero tab as the first tab if it is not there yet,
  3. adds lam_/scripts/integration.js + Lam.Integration.onLoadHero (hands the page its form context) if missing,
  4. verifies the existing tabs are unchanged and in the same order after publishing - otherwise restores the backup.

Also uploads story.html and alarmfix.html (non-alarm cases hand off to story.html from the existing Case Story tab).

provision_ui.py and provision_forms.py call keep_story() when they rebuild a form, so re-running them keeps these tabs.

  python provision_story.py --org https://lamdemo.crm3.dynamics.com [--dry-run]
"""
import argparse
import base64
import os
import re

import provision_ui as ui
from provision_schema import Api

STORY = "lam_/html/story.html"
UPLOAD = [STORY, "lam_/html/alarmfix.html"]
LIB, HANDLER = "lam_/scripts/integration.js", "Lam.Integration.onLoadHero"
BACKUP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "formbackup")
# entity -> (tab name, section name, label)
TARGETS = {
    "account": ("lam_atab_story", "lam_asec_story", "Overview"),
    "msdyn_customerasset": ("lam_ttab_story", "lam_tsec_story", "Overview"),
    "msdyn_agreement": ("lam_gtab_story", "lam_gsec_story", "Overview"),
    "lead": ("lam_ltab_story", "lam_lsec_story", "Story"),
    "lam_booking": ("lam_btab_story", "lam_bsec_story", "Story"),
    "lam_slotrequest": ("lam_stab_story", "lam_ssec_story", "Story"),
    "lam_shipment": ("lam_shtab_story", "lam_shsec_story", "Story"),
    "lam_sparesforecastline": ("lam_ftab_story", "lam_fsec_story", "Story"),
    "lam_specresponse": ("lam_rtab_story", "lam_rsec_story", "Story"),
    "lam_ibchangereview": ("lam_itab_story", "lam_isec_story", "Story"),
}


def tab_names(xml):
    return re.findall(r'<tab [^>]*?name="([^"]+)"', xml or "")


def upload(api, name, dry):
    path = os.path.join(ui.WR_DIR, *name.split("/"))
    with open(path, "rb") as fh:
        content = base64.b64encode(fh.read()).decode()
    wrtype = {".js": 3, ".css": 2}.get(os.path.splitext(name)[1].lower(), 1)
    body = {"name": name, "displayname": name.split("/")[-1], "webresourcetype": wrtype, "content": content}
    found = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)["value"]
    if dry:
        print(f"  [dry] {name}")
        return found[0]["webresourceid"] if found else "00000000-0000-0000-0000-000000000000"
    if found:
        wid = found[0]["webresourceid"]
        api.call("PATCH", f"webresourceset({wid})", body)
        print(f"  updated {name}")
    else:
        api.call("POST", "webresourceset", body)
        wid = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)["value"][0]["webresourceid"]
        print(f"  created {name}")
    ui.add_component(api, wid, 61, dry)
    return wid


def add_lib_and_handler(xml, form_key):
    if f'<Library name="{LIB}"' not in xml:
        lib_xml = f'<Library name="{LIB}" libraryUniqueId="{{{ui.gid("lib", LIB)}}}" />'
        if "<formLibraries>" in xml:
            xml = xml.replace("</formLibraries>", lib_xml + "</formLibraries>", 1)
        elif "<formLibraries />" in xml:
            xml = xml.replace("<formLibraries />", f"<formLibraries>{lib_xml}</formLibraries>", 1)
        else:
            xml = xml.replace("</form>", f"<formLibraries>{lib_xml}</formLibraries></form>", 1)
    if f'functionName="{HANDLER}"' in xml:
        return xml
    handler = (f'<Handler functionName="{HANDLER}" libraryName="{LIB}" handlerUniqueId="{{{ui.gid("handler", LIB, form_key, "onload")}}}" '
               f'enabled="true" parameters="" passExecutionContext="true" />')
    m = re.search(r'<event name="onload"[^>]*>.*?</event>', xml, flags=re.S)
    if m:
        ev = m.group(0)
        ev2 = (ev.replace("</Handlers>", handler + "</Handlers>", 1) if "<Handlers>" in ev
               else ev.replace("<Handlers />", f"<Handlers>{handler}</Handlers>", 1) if "<Handlers />" in ev
               else ev.replace("</event>", f"<Handlers>{handler}</Handlers></event>", 1))
        return xml[:m.start()] + ev2 + xml[m.end():]
    ev = f'<event name="onload" application="false" active="false"><Handlers>{handler}</Handlers></event>'
    if "<events>" in xml:
        return xml.replace("<events>", "<events>" + ev, 1)
    return xml.replace("</form>", f"<events>{ev}</events></form>", 1)


STORY_TABS = {v[0] for v in TARGETS.values()}
# tabs added by other scripts, kept right after their anchor tab: provision_bom3d.py (asset), provision_cpq.py (quote)
EXTRA_TABS = {"lam_ttab_bom3d": "lam_ttab_story", "lam_ttab_configure": "lam_qtab_studio"}


def keep_story(old_xml, new_xml, form_key):
    """Carry the story tab (and its onLoadHero wiring), plus any extra tabs, from a form's current XML into a rebuilt one."""
    new_xml = _keep_story(old_xml, new_xml, form_key)
    for name, anchor in EXTRA_TABS.items():
        m = re.search(rf'<tab [^>]*?name="{name}".*?</tab>(?=<tab |</tabs>)', old_xml or "", flags=re.S)
        if not m or f'name="{name}"' in new_xml:
            continue
        story = re.search(rf'<tab [^>]*?name="{anchor}".*?</tab>(?=<tab |</tabs>)', new_xml, flags=re.S)
        at = story.end() if story else (re.search(r"<tabs(?:\s[^>]*)?>", new_xml) or re.search(r"$", new_xml)).end()
        new_xml = new_xml[:at] + m.group(0) + new_xml[at:]
    return new_xml


def _keep_story(old_xml, new_xml, form_key):
    for name in STORY_TABS:
        m = re.search(rf'<tab name="{name}".*?</tab>(?=<tab |</tabs>)', old_xml or "", flags=re.S)
        if not m or f'<tab name="{name}"' in new_xml:
            continue
        mt = re.search(r"<tabs(?:\s[^>]*)?>", new_xml)
        if not mt:
            return new_xml
        new_xml = new_xml[:mt.end()] + m.group(0) + new_xml[mt.end():]
        return add_lib_and_handler(new_xml, form_key)
    return new_xml


def forms_of(api, entity):
    return api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{entity}' and type eq 2 and formactivationstate eq 1",
                    solution=False)["value"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="comma-separated entities")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)  # reads always run; every write below is guarded by a.dry_run
    targets = {k: v for k, v in TARGETS.items() if not a.only or k in a.only.split(",")}
    os.makedirs(BACKUP, exist_ok=True)

    print("Web resources")
    wrids = {n: upload(api, n, a.dry_run) for n in UPLOAD}

    print("Forms")
    before, patched = {}, []
    for entity, (tab, sec, label) in targets.items():
        hero = ui.build_hero_tab(wrids[STORY], tab, label, sec, STORY)
        for f in forms_of(api, entity):
            xml = f["formxml"] or ""
            if not re.search(r"<tabs[\s>]", xml) or re.search(r"Card|TimelineWall|profile cases", f["name"]):
                print(f"  skipped {entity} '{f['name']}' (no tabs / special-purpose form)")
                continue
            bk = os.path.join(BACKUP, f"{entity}_{f['formid']}.xml")
            if not os.path.exists(bk):
                with open(bk, "w", encoding="utf-8") as fh:
                    fh.write(xml)
            names = tab_names(xml)
            new = xml
            if tab not in names:
                mt = re.search(r"<tabs(?:\s[^>]*)?>", new)
                new = new[:mt.end()] + hero + new[mt.end():]
            else:  # refresh our own tab in place (label / web resource), nothing else is touched
                new = re.sub(rf'<tab [^>]*?name="{tab}".*?</tab>', lambda m: hero, new, count=1, flags=re.S)
                if tab_names(new) != names:
                    new = xml
            new = add_lib_and_handler(new, f["formid"])
            before[f["formid"]] = (entity, f["name"], [n for n in names if n != tab], tab, bk)
            if new == xml:
                print(f"  ok      {entity} '{f['name']}' (already has {tab})")
                continue
            if a.dry_run:
                print(f"  [dry]   {entity} '{f['name']}' tabs {names[:4]}... -> +{tab}")
                continue
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": new}, solution=False)
            patched.append(entity)
            print(f"  patched {entity} '{f['name']}' (+{tab}, {len(names)} existing tabs kept)")

    if a.dry_run:
        return
    ents = sorted(set(patched))
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{e}</entity>" for e in ents) + "</entities><webresources>"
                                    + "".join(f"<webresource>{{{w}}}</webresource>" for w in wrids.values()) + "</webresources></importexportxml>"}, solution=False)
    print(f"Published {len(ents)} entities + {len(wrids)} web resources")

    print("Verify")
    bad = 0
    for fid, (entity, name, old, tab, bk) in before.items():
        xml = api.call("GET", f"systemforms({fid})?$select=formxml", solution=False)["formxml"]
        now = tab_names(xml)
        if now and now[0] == tab and now[1:] == old:
            print(f"  ok   {entity} '{name}': {tab} first, {len(old)} existing tabs unchanged")
            continue
        bad += 1
        print(f"  FAIL {entity} '{name}': expected [{tab}] + {old}, got {now} - restoring backup")
        with open(bk, encoding="utf-8") as fh:
            api.call("PATCH", f"systemforms({fid})", {"formxml": fh.read()}, solution=False)
        api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{entity}</entity></entities></importexportxml>"}, solution=False)
    print("All forms verified." if not bad else f"{bad} form(s) restored from backup.")


if __name__ == "__main__":
    main()
