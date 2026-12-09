"""Navigation icons for the Lam custom tables (replaces the default puzzle-piece icon in the app sitemap).

Uploads webresources/lam_/icons/entity/<table>.svg (Lucide line icons, ISC licence) and sets each table's IconVectorName,
then publishes the tables. Idempotent; it only touches the icon property.

  python provision_icons.py --org https://lamdemo.crm3.dynamics.com [--dry-run]
"""
import argparse
import base64
import os
import re

import provision_ui as ui
from provision_schema import Api

TABLES = ["lam_booking", "lam_specresponse", "lam_slotrequest", "lam_shipment", "lam_integrationlog", "lam_agentaction",
          "lam_sparesforecastline", "lam_warrantyclaim", "lam_ibchangereview", "lam_fieldchange", "lam_approvalrule",
          "lam_customerstatusrule"]
PAGES = ["commandcenter", "pointake", "customermaster"]  # Web resource pages (sitemap SubArea Icon/VectorIcon)
APP_ICON = "lam_/icons/app.svg"


def wr_name(table):
    return f"lam_/icons/entity/{table[4:]}.svg"


def upload(api, name, dry):
    with open(os.path.join(ui.WR_DIR, *name.split("/")), "rb") as fh:
        content = base64.b64encode(fh.read()).decode()
    found = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)["value"]
    if dry:
        print(f"  [dry] {name}")
        return found[0]["webresourceid"] if found else None
    if found:
        api.call("PATCH", f"webresourceset({found[0]['webresourceid']})", {"content": content})
        print(f"  updated {name}")
        return found[0]["webresourceid"]
    api.call("POST", "webresourceset", {"name": name, "displayname": name.split("/")[-1], "webresourcetype": 11, "content": content})
    wid = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)["value"][0]["webresourceid"]
    ui.add_component(api, wid, 61, dry)
    print(f"  created {name}")
    return wid


def page_icons(api, dry):
    sm = api.call("GET", "sitemaps?$select=sitemapid,sitemapxml&$filter=sitemapnameunique eq 'lam_demo_sitemap'", solution=False)["value"]
    if not sm:
        return None
    xml = new = sm[0]["sitemapxml"]
    for p in PAGES:
        icon = f"$webresource:lam_/icons/entity/{p}.svg"
        new = re.sub(rf'(<SubArea Id="lam_sa_{p}")(?![^>]*VectorIcon=)', rf'\1 Icon="{icon}" VectorIcon="{icon}"', new)
    if new == xml:
        print("  ok      sitemap page icons")
    elif dry:
        print("  [dry]   sitemap page icons")
    else:
        api.call("PATCH", f"sitemaps({sm[0]['sitemapid']})", {"sitemapxml": new})
        print("  set     sitemap page icons")
    return sm[0]["sitemapid"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)  # reads always run; writes are guarded by a.dry_run
    names = [wr_name(t) for t in TABLES] + [f"lam_/icons/entity/{p}.svg" for p in PAGES]
    print("Web resources")
    for n in names:
        upload(api, n, a.dry_run)
    app_wr = upload(api, APP_ICON, a.dry_run)
    print("Sitemap")
    smid = page_icons(api, a.dry_run)
    print("Tables")
    for t, n in zip(TABLES, names[:len(TABLES)]):
        md = api.call("GET", f"EntityDefinitions(LogicalName='{t}')", solution=False)
        if md.get("IconVectorName") == n:
            print(f"  ok      {t}")
            continue
        if a.dry_run:
            print(f"  [dry]   {t} -> {n}")
            continue
        md = {k: v for k, v in md.items() if not k.startswith("@")}
        md["IconVectorName"] = n
        api.call("PUT", f"EntityDefinitions(LogicalName='{t}')", md)
        print(f"  set     {t} -> {n}")
    if not a.dry_run:
        wrs = api.call("GET", "webresourceset?$select=webresourceid&$filter=startswith(name,'lam_/icons/entity/')", solution=False)["value"]
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{t}</entity>" for t in TABLES)
                                        + "</entities><webresources>" + "".join(f"<webresource>{w['webresourceid']}</webresource>" for w in wrs)
                                        + "</webresources></importexportxml>"}, solution=False)
        app = api.call("GET", "appmodules?$select=appmoduleid,webresourceid&$filter=uniquename eq 'lam_demo'", solution=False)["value"]
        if app:
            if app_wr and app[0].get("webresourceid") != app_wr:
                api.call("PATCH", f"appmodules({app[0]['appmoduleid']})", {"webresourceid": app_wr})
                print(f"  set     app icon -> {APP_ICON}")
            api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><appmodules><appmodule>{app[0]['appmoduleid']}"
                                            "</appmodule></appmodules>" + (f"<sitemaps><sitemap>{smid}</sitemap></sitemaps>" if smid else "")
                                            + "</importexportxml>"}, solution=False)
        print("published (browsers may need a hard refresh to drop cached icons)")


if __name__ == "__main__":
    main()
