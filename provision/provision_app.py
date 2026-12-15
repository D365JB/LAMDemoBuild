"""Lam Research demo - "Lam Demo" model-driven app: one app for the whole Sales -> Service story. Re-runnable, portable.

Creates (or updates) in solution LamApp:
  * sitemap lam_demo_sitemap (areas: Sales, Supply & Integration, Service, Field Service, Admin)
  * app module lam_demo (Unified Interface) with every table in the sitemap (all forms/views available)
Tables missing from the target org (e.g. Field Service not installed) are skipped with a warning.

Usage: python provision/provision_app.py --org https://<org>.crmN.dynamics.com
"""
import argparse
import re
import uuid

import provision_schema as ps
from provision_schema import Api

SOLUTION = "LamApp"
APP = "lam_demo"
SITEMAP = "lam_demo_sitemap"
# Lam BPFs from provision_processes.py (deterministic ids) and their BPF entities
BPFS = [("e94b7573-a72e-5dc6-8009-713f3987fda1", "lam_strategicopportunityprocess"),
        ("30913116-4fe7-5bce-b738-bba4dd214e49", "lam_transactionopportunityprocess"),
        ("e4efd7f0-e34e-5e5b-a512-f96ffc222d79", "lam_dealprocess"),
        ("0f23b858-310d-5265-86f5-a2bd53bcd7d5", "lam_servicesstrategicprocess"),
        ("775a095d-1328-54f5-baee-a31a190ecf2c", "lam_servicestransactionprocess")]
OOB_SALES_APPS = ["msdynce_saleshub"]
NS = uuid.UUID("3c2d7e41-0f6a-4b8d-a1e9-6f4b2c8d0e55")
DEFAULT_ICON = "953b9fac-1e5e-e611-80d6-00155ded156f"  # OOB model-driven app icon web resource
PRESENTER_URL = "$webresource:lam_/html/presenter.html?v=presenter-hardening-20261215-2"

AREAS = [
    ("home", "Home", [
        ("home", "Home", [(PRESENTER_URL, "Presenter"),
                          ("$webresource:lam_/html/commandcenter.html", "Command Center"),
                          ("$webresource:lam_/html/pointake.html", "PO Intake Board")]),
    ]),
    ("sales", "Sales", [
        ("customers", "Customers", [("account", "Accounts"), ("contact", "Contacts"), ("lead", "Leads"),
                                    ("$webresource:lam_/html/customermaster.html", "Customer Master (MDM)")]),
        ("pipeline", "Pipeline", [("opportunity", "Opportunities"), ("quote", "Quotes"), ("salesorder", "Orders"),
                                  ("lam_booking", "Bookings (PO Intake)")]),
        ("catalog", "Catalog", [("product", "Products"), ("pricelevel", "Price Lists"), ("lam_specresponse", "Spec Responses")]),
    ]),
    ("supply", "Supply & Integration", [
        ("supply", "Supply", [("lam_slotrequest", "Slot Requests (Kinaxis)"), ("lam_shipment", "Shipments")]),
        ("integration", "Integration & AI", [("lam_integrationlog", "Integration Log"), ("lam_agentaction", "Agent Actions")]),
    ]),
    ("service", "Service", [
        ("cases", "Cases", [("email", "Inbound Emails"), ("incident", "Cases"), ("task", "Tasks"), ("knowledgearticle", "Knowledge Articles")]),
        ("contracts", "Contracts", [("msdyn_agreement", "Agreements"), ("entitlement", "Entitlements"),
                                    ("lam_sparesforecastline", "Spares Forecast Lines"), ("lam_warrantyclaim", "Warranty Claims")]),
    ]),
    ("fieldservice", "Field Service", [
        ("work", "Work", [("msdyn_workorder", "Work Orders"), ("bookableresourcebooking", "Bookings"),
                          ("bookableresource", "Resources"), ("$url:scheduleboard", "Schedule Board")]),
        ("installedbase", "Installed Base", [("msdyn_functionallocation", "Fabs (Functional Locations)"),
                                             ("msdyn_customerasset", "Tools (Customer Assets)"),
                                             ("lam_ibchangereview", "IB Change Reviews")]),
        ("changes", "Changes", [("lam_fieldchange", "Field Changes / PCNs")]),
    ]),
    ("admin", "Lam Admin", [
        ("rules", "Rules", [("lam_approvalrule", "Approval Rules"), ("lam_customerstatusrule", "Customer Status Rules")]),
    ]),
]
# Link subareas: key -> (table that must exist, url, icon). Schedule Board added by David Reinsvold in the app designer 2026-12-04
URLS = {"$url:scheduleboard": ("msdyn_scheduleboardsetting", "/main.aspx?pagetype=entitylist&etn=msdyn_scheduleboardsetting",
                               "/WebResources/msdyn_/fps/Icons/Entity/SchedulerSetting.svg")}


def gid(*parts):
    return str(uuid.uuid5(NS, "|".join(parts)))


def esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;")


def sitemap_xml(present):
    out = ['<SiteMap IntroducedVersion="7.0.0.0">']
    for aid, alabel, groups in AREAS:
        out.append(f'<Area Id="lam_{aid}" ShowGroups="true" IntroducedVersion="7.0.0.0"><Titles><Title LCID="1033" Title="{esc(alabel)}" /></Titles>')
        for gid_, glabel, subs in groups:
            subs = [(e, l) for e, l in subs if e in present or e.startswith("$webresource:")]
            if not subs:
                continue
            out.append(f'<Group Id="lam_{aid}_{gid_}" IsProfile="false"><Titles><Title LCID="1033" Title="{esc(glabel)}" /></Titles>')
            for e, l in subs:
                if e.startswith("$webresource:"):
                    sid = "lam_sa_" + re.sub(r"\W", "_", e.split("/")[-1].split(".")[0])
                    icon = "$webresource:lam_/icons/entity/" + e.split("/")[-1].split(".")[0] + ".svg"  # from provision_icons.py
                    out.append(f'<SubArea Id="{sid}" Url="{esc(e)}" Icon="{icon}" VectorIcon="{icon}" AvailableOffline="false" PassParams="false">'
                               f'<Titles><Title LCID="1033" Title="{esc(l)}" /></Titles></SubArea>')
                    continue
                if e in URLS:
                    _, url, icon = URLS[e]
                    out.append(f'<SubArea Id="lam_sa_{e[5:]}" Url="{esc(url)}" Icon="{icon}" VectorIcon="{icon}" AvailableOffline="true" PassParams="false">'
                               f'<Titles><Title LCID="1033" Title="{esc(l)}" /></Titles></SubArea>')
                    continue
                out.append(f'<SubArea Id="lam_sa_{e}" Entity="{e}"><Titles><Title LCID="1033" Title="{esc(l)}" /></Titles></SubArea>')
            out.append("</Group>")
        out.append("</Area>")
    out.append("</SiteMap>")
    return "".join(out)


def presenter_sitemap(xml):
    updated, count = re.subn(r'(\bUrl=")\$webresource:lam_/html/presenter\.html(?:\?[^"]*)?(")',
                             lambda match: match[1] + esc(PRESENTER_URL) + match[2], xml)
    if not count:
        raise RuntimeError("The Lam sitemap has no Presenter entry; refusing to replace the navigation.")
    return updated


def refresh_presenter_navigation(api):
    maps = api.call("GET", f"sitemaps?$select=sitemapid,sitemapxml&$filter=sitemapnameunique eq '{SITEMAP}'",
                    solution=False)["value"]
    apps = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{APP}'", solution=False)["value"]
    if len(maps) != 1 or len(apps) != 1:
        raise RuntimeError("Expected one Lam app and sitemap before updating the Presenter link.")
    sitemap = maps[0]
    xml = presenter_sitemap(sitemap["sitemapxml"])
    if xml != sitemap["sitemapxml"]:
        api.call("PATCH", f"sitemaps({sitemap['sitemapid']})", {"sitemapxml": xml}, solution=False)
        publish(api, apps[0]["appmoduleid"], f"<sitemaps><sitemap>{sitemap['sitemapid']}</sitemap></sitemaps>")
    actual = api.call("GET", f"sitemaps({sitemap['sitemapid']})?$select=sitemapxml", solution=False)["sitemapxml"]
    if actual != xml:
        raise RuntimeError("Published Presenter navigation did not match the requested cache-busted links.")
    print("Presenter navigation uses the current release URL; other sitemap entries are unchanged.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--presenter-only", action="store_true", help="Refresh only existing Presenter URLs; preserve all other navigation")
    a = ap.parse_args()
    ps.SOLUTION = SOLUTION
    api = Api(a.org.rstrip("/"), False)
    if a.presenter_only:
        from webresource_release import validate_source
        validate_source(a.org, [])
        refresh_presenter_navigation(api)
        return

    pub = api.call("GET", "publishers?$select=publisherid&$filter=uniquename eq 'lamresearchdemo'", solution=False)["value"][0]
    if not api.call("GET", f"solutions?$select=solutionid&$filter=uniquename eq '{SOLUTION}'", solution=False)["value"]:
        api.call("POST", "solutions", {"uniquename": SOLUTION, "friendlyname": "Lam App", "version": "1.0.0.0",
                                       "description": "Lam Demo model-driven app + sitemap. Depends on LamCore, LamSales.",
                                       "publisherid@odata.bind": f"/publishers({pub['publisherid']})"}, solution=False)
        print("created solution", SOLUTION)

    present = {}
    for _, _, groups in AREAS:
        for _, _, subs in groups:
            for e, _ in subs:
                if e.startswith("$webresource:"):
                    continue
                table = URLS[e][0] if e in URLS else e
                try:
                    present[e] = api.call("GET", f"EntityDefinitions(LogicalName='{table}')?$select=MetadataId", solution=False)["MetadataId"]
                except RuntimeError:
                    print(f"  skip {e}: {table} not in this org")

    smxml = sitemap_xml(present)
    sm = api.call("GET", f"sitemaps?$select=sitemapid&$filter=sitemapnameunique eq '{SITEMAP}'", solution=False)["value"]
    if sm:
        smid = sm[0]["sitemapid"]
        api.call("PATCH", f"sitemaps({smid})", {"sitemapxml": smxml, "sitemapname": "Lam Demo"})
        print("updated sitemap")
    else:
        smid = gid("sitemap", SITEMAP)
        api.call("POST", "sitemaps", {"sitemapid": smid, "sitemapname": "Lam Demo", "sitemapnameunique": SITEMAP,
                                      "sitemapxml": smxml, "isappaware": True})
        print("created sitemap")

    app = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{APP}'", solution=False)["value"]
    if app:
        appid = app[0]["appmoduleid"]
        print("app exists", appid)
    else:
        appid = gid("app", APP)
        api.call("POST", "appmodules", {"appmoduleid": appid, "name": "Lam Demo", "uniquename": APP, "clienttype": 4, "formfactor": 1,
                                        "navigationtype": 0, "webresourceid": DEFAULT_ICON,
                                        "description": "Lam Research DT R2 POC: Sales -> Supply/Integration -> Service -> Field Service."})
        print("created app", appid)

    # A BPF must be an app component, otherwise the UCI cannot activate it and setActiveProcess reloads the form forever
    bpf = []
    for wid, ent in BPFS:
        try:
            api.call("GET", f"workflows({wid})?$select=workflowid", solution=False)
            mid = api.call("GET", f"EntityDefinitions(LogicalName='{ent}')?$select=MetadataId", solution=False)["MetadataId"]
            bpf += [{"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": wid},
                    {"@odata.type": f"Microsoft.Dynamics.CRM.{ent}", "businessprocessflowinstanceid": mid}]
        except RuntimeError:
            print(f"  skip BPF {ent}: run provision_processes.py first")

    comps = [{"@odata.type": "Microsoft.Dynamics.CRM.sitemap", "sitemapid": smid}]
    comps += [{"@odata.type": "Microsoft.Dynamics.CRM.entity", "entityid": mid} for mid in present.values()]
    api.call("POST", "AddAppComponents", {"AppId": appid, "Components": comps + bpf}, solution=False)
    publish(api, appid, f"<sitemaps><sitemap>{smid}</sitemap></sitemaps>")
    print(f"Published. Open: {a.org.rstrip('/')}/main.aspx?appid={appid}")

    # Lam opportunities are also opened from the OOB sales apps
    for name in OOB_SALES_APPS:
        for other in api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{name}'", solution=False)["value"]:
            if bpf:
                api.call("POST", "AddAppComponents", {"AppId": other["appmoduleid"], "Components": bpf}, solution=False)
                publish(api, other["appmoduleid"])
                print(f"added Lam BPFs to {name}")


def publish(api, appid, extra=""):
    v = api.call("GET", f"ValidateApp(AppModuleId={appid})", solution=False)
    for i in (v.get("AppValidationResponse") or {}).get("ValidationIssueList") or []:
        if i.get("ErrorType") == "Error":
            print("  validation:", i.get("Message"))
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><appmodules><appmodule>{appid}</appmodule></appmodules>"
                                    f"{extra}</importexportxml>"}, solution=False)


if __name__ == "__main__":
    main()
