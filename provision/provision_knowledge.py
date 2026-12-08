"""X01 Knowledge in the flow: built-in knowledge on the case and work order, no search box needed.

1. Sets search keywords on the five Lam articles (while draft) and publishes them (suggestions only show published articles).
2. Links them to incident types and products (Field Service shows incident-type articles on the work order Knowledge tab,
   web and mobile).
3. Links KB-2001 and KB-2003 to install WO 34536 (Reference tab; skipped while 34536 doesn't exist - the SAP shipment button creates it
   with incident type Tool Install, which brings the same articles) and removes case-article links made live in a demo.
4. Adds a "Suggested knowledge" section with the built-in Knowledge Base Search control to the Case main form, first in
   the "Associated Knowledge Records" tab (UCI does not render a stand-alone tab holding only this control). Add-only and
   idempotent; backs up the form, verifies the tabs are unchanged, restores the backup on failure.

  python provision_knowledge.py --org https://forge-lam.crm.dynamics.com [--dry-run]
"""
import argparse
import os
import re

import provision_story as st
from provision_schema import Api

# title fragment -> (keywords, incident types, products)
ARTICLES = {
    "Turbo pump excessive vibration": ("turbo pump; vibration; machine down; alarm; prior resolution; Kiyo GX",
                                       ["Corrective Maintenance"], ["KIYO-GX"]),
    "superseded by": ("turbo pump; part superseded; 716-23455-020; 716-23455-021; spares; order",
                      ["Corrective Maintenance"], ["KIYO-GX"]),
    "RF upgrade applicability": ("RF upgrade; liner; compatibility; specification; Kiyo GX", [], ["KIYO-GX"]),
    "install procedure rev 7": ("install; installation procedure; Kiyo GX; export controlled",
                                ["Tool Install"], ["KIYO-GX"]),
    "Confined-space parts install": ("safety; confined space; cobot; Dextro; chamber lift; heavy part; turbo pump",
                                     ["Tool Install", "Corrective Maintenance"], ["VANTEX-DX", "KIYO-GX"]),
}
ENTITY, FORM, TAB, SEC, HOST = "incident", "Case", "lam_ctab_knowledge", "lam_csec_knowledge", "AssociatedKnowledgeBaseRecords"
# work order -> article title fragments shown on its Reference tab (Field Service copies incident-type articles
# only when the incident is added, so seeded WOs are linked directly)
WO_ARTICLES = {"34536": ["install procedure rev 7", "Confined-space parts install"]}
KB_CLASS = "{7CCD1494-1F7A-4E3A-8BDE-F32069DAEB9F}"


def kb_section():
    params = ("<FilterResults>3</FilterResults><AllowChangingFiltersOnUI>true</AllowChangingFiltersOnUI><ShowLanguageFilter>false</ShowLanguageFilter>"
              "<ShowDepartmentFilter>false</ShowDepartmentFilter><EnableAutoSuggestions>true</EnableAutoSuggestions>"
              "<SearchForAutoSuggestionsUsing>title</SearchForAutoSuggestionsUsing><AutoSuggestionSource>0</AutoSuggestionSource>"
              "<EnableRating>false</EnableRating><NumberOfResults>10</NumberOfResults><ShowContextualActions>ShowAll</ShowContextualActions>"
              "<ActionList /><SelectPrimaryCustomer>customerid</SelectPrimaryCustomer>"
              "<SelectDefaultLanguage>00000000-0000-0000-0000-000000000000</SelectDefaultLanguage>")
    cell = (f'<cell id="{{{st.ui.gid("cell", TAB)}}}" colspan="1" showlabel="false" rowspan="16"><labels><label description="Knowledge" languagecode="1033" /></labels>'
            f'<control id="lam_kbsearch" classid="{KB_CLASS}"><parameters>{params}</parameters></control></cell>')
    return (f'<section name="{SEC}" showlabel="true" showbar="false" id="{{{st.ui.gid("section", SEC)}}}" IsUserDefined="0" columns="1" labelwidth="115">'
            f'<labels><label description="Suggested knowledge" languagecode="1033" /></labels><rows><row>{cell}</row>' + "<row />" * 15 +
            '</rows></section>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    g = lambda u: api.call("GET", u, solution=False)["value"]
    one = lambda es, pk, flt: (g(f"{es}?$select={pk}&$filter={flt}&$top=1") or [{}])[0].get(pk)

    print("Articles")
    arts = g("knowledgearticles?$select=knowledgearticleid,title,statecode,lam_articleid&$filter=lam_articleid ne null and isrootarticle eq false")
    for frag, (kw, incs, prods) in ARTICLES.items():
        art = next((x for x in arts if frag in x["title"]), None)
        if not art:
            print(f"  MISSING article '{frag}' - run load_seed first")
            continue
        aid = art["knowledgearticleid"]
        if a.dry_run:
            print(f"  [dry] {art['lam_articleid']} state {art['statecode']} -> {incs} {prods}")
            continue
        if art["statecode"] != 3:
            api.call("PATCH", f"knowledgearticles({aid})", {"keywords": kw}, solution=False)
            api.call("PATCH", f"knowledgearticles({aid})", {"statecode": 3, "statuscode": 7}, solution=False)
        for es, pk, flt, rel in [("msdyn_incidenttypes", "msdyn_incidenttypeid", f"msdyn_name eq '{n}'", "msdyn_msdyn_incidenttype_knowledgearticle") for n in incs] + \
                                [("products", "productid", f"productnumber eq '{n}'", "msdyn_product_knowledgearticle") for n in prods]:
            rid = one(es, pk, flt)
            if not rid:
                print(f"  missing {es} {flt}")
                continue
            try:
                api.call("POST", f"knowledgearticles({aid})/{rel}/$ref", {"@odata.id": f"{a.org.rstrip('/')}/api/data/v9.2/{es}({rid})"}, solution=False)
            except RuntimeError as e:
                if "duplicate" not in str(e).lower() and "already" not in str(e).lower():
                    raise
        print(f"  ok   {art['lam_articleid']} {art['title'][:50]}: published, linked to {incs + prods}")

    print("Work orders")
    for wo, frags in WO_ARTICLES.items():
        wid = one("msdyn_workorders", "msdyn_workorderid", f"msdyn_name eq '{wo}'")
        ids = [x["knowledgearticleid"] for x in arts if any(fr in x["title"] for fr in frags)]
        if not wid or a.dry_run:
            print(f"  {'[dry]' if wid else 'missing'} WO {wo} -> {len(ids)} articles")
            continue
        for aid in ids:
            try:
                api.call("POST", f"msdyn_workorders({wid})/msdyn_msdyn_workorder_knowledgearticle/$ref",
                         {"@odata.id": f"{a.org.rstrip('/')}/api/data/v9.2/knowledgearticles({aid})"}, solution=False)
            except RuntimeError as e:
                if "duplicate" not in str(e).lower() and "already" not in str(e).lower():
                    raise
        print(f"  ok   WO {wo}: {len(ids)} articles on the Reference tab")

    # Reset: case links made live with the Link button during a demo.
    lam_ids = {x["knowledgearticleid"] for x in arts}
    links = [x for x in g("knowledgearticleincidents?$select=knowledgearticleincidentid,_knowledgearticleid_value")
             if x["_knowledgearticleid_value"] in lam_ids]
    for x in ([] if a.dry_run else links):
        api.call("DELETE", f"knowledgearticleincidents({x['knowledgearticleincidentid']})", solution=False)
    print(f"  {'[dry] ' if a.dry_run else ''}removed {len(links)} case-article link(s) made in a demo")

    print("Case form")
    f = [x for x in st.forms_of(api, ENTITY) if x["name"] == FORM][0]
    xml = f["formxml"]
    bk = os.path.join(st.BACKUP, f"{ENTITY}_{f['formid']}_preknowledge.xml")
    os.makedirs(st.BACKUP, exist_ok=True)
    if not os.path.exists(bk):
        with open(bk, "w", encoding="utf-8") as fh:
            fh.write(xml)
    # UCI does not render a stand-alone tab holding only this control, so the section goes first in the
    # existing "Associated Knowledge Records" tab.
    xml = re.sub(rf'<tab [^>]*?name="{TAB}".*?</tab>', "", xml, count=1, flags=re.S)
    xml = re.sub(rf'<section [^>]*?name="{SEC}".*?</section>', "", xml, count=1, flags=re.S)
    names = st.tab_names(xml)
    host = re.search(rf'<tab [^>]*?name="{HOST}".*?<sections>', xml, flags=re.S)
    new = xml[:host.end()] + kb_section() + xml[host.end():]
    if a.dry_run:
        print(f"  [dry] {FORM}: {SEC} -> {HOST}")
        return
    api.call("PATCH", f"systemforms({f['formid']})", {"formxml": new}, solution=False)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities></importexportxml>"}, solution=False)
    now_xml = api.call("GET", f"systemforms({f['formid']})?$select=formxml", solution=False)["formxml"]
    if f'name="{SEC}"' in now_xml and st.tab_names(now_xml) == names:
        print(f"  ok   {FORM}: {SEC} first in {HOST}, {len(names)} tabs unchanged")
        return
    print(f"  FAIL {FORM}: got {now} - restoring backup")
    with open(bk, encoding="utf-8") as fh:
        api.call("PATCH", f"systemforms({f['formid']})", {"formxml": fh.read()}, solution=False)
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><entities><entity>{ENTITY}</entity></entities></importexportxml>"}, solution=False)


if __name__ == "__main__":
    main()
