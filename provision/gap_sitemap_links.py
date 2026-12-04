"""Add Lam console web resources (gap_*) to the live Lam Demo sitemap without touching other entries. Idempotent."""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from provision_schema import Api  # noqa: E402
from gaplock import lock  # noqa: E402
from provision_app import SITEMAP, APP, publish  # noqa: E402

LINKS = [
    ("lam_home_home", "lam_/html/gap_s1b_cockpit.html", "Order cockpit (S1)"),
    ("lam_home_home", "lam_/html/gap_s3_desk.html", "Contract Desk (S3)"),
    ("lam_home_home", "lam_/html/gap_s4_console.html", "Spares desk (S4)"),
    ("lam_home_home", "lam_/html/gap_s5a_macro.html", "Install macro-schedule (S5)"),
    ("lam_home_home", "lam_/html/gap_cross_kpi.html", "POC measures"),
]
# Unlinked from the nav but kept in the solution as a fallback (Scenario 2 now runs from its records).
RETIRED = ["lam_/html/gap_s2_variants.html"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    with lock("sitemap"):
        sm = api.call("GET", f"sitemaps?$select=sitemapid,sitemapxml&$filter=sitemapnameunique eq '{SITEMAP}'", solution=False)["value"][0]
        xml = sm["sitemapxml"]
        groups = re.findall(r'<Group Id="([^"]+)"', xml)
        target = next((g for g in groups if "home" in g.lower()), groups[0])
        added = []
        for wr in RETIRED:
            m = re.search(r'<SubArea [^>]*Url="\$webresource:' + re.escape(wr) + r'".*?</SubArea>', xml, re.S)
            if m:
                xml = xml[:m.start()] + xml[m.end():]
                added.append("removed " + wr)
        for _, wr, label in LINKS:
            grp = target
            url = "$webresource:" + wr
            if url in xml:
                continue
            sid = "lam_sa_" + wr.split("/")[-1].split(".")[0]
            sub = (f'<SubArea Id="{sid}" Url="{url}" AvailableOffline="false" PassParams="false">'
                   f'<Titles><Title LCID="1033" Title="{label}" /></Titles></SubArea>')
            anchor = f'<Group Id="{grp}"'
            i = xml.index(anchor)
            j = xml.index("</Group>", i)
            xml = xml[:j] + sub + xml[j:]
            added.append(label)
        if not added:
            print("sitemap already has all links; groups:", groups)
            return
        api.call("PATCH", f"sitemaps({sm['sitemapid']})", {"sitemapxml": xml})
        appid = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{APP}'", solution=False)["value"][0]["appmoduleid"]
        publish(api, appid, f"<sitemaps><sitemap>{sm['sitemapid']}</sitemap></sitemaps>")
        print(f"changed {target}:", ", ".join(added))


if __name__ == "__main__":
    main()
