"""Coloured nav icons for the Lam Demo Home-area pages, matching Command Center / PO Intake Board.

Uses the msft_/icons/nav/*.svg web resources already in the org; pages whose icon is missing in the org are skipped.
Idempotent; only touches Icon/VectorIcon on these SubAreas.

  python provision/gap_nav_icons.py --org https://forge-lam.crm.dynamics.com
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from provision_schema import Api  # noqa: E402
from provision_app import SITEMAP, APP, publish  # noqa: E402

ICONS = {
    "lam_sa_commandcenter": "grid_purple",
    "lam_sa_pointake": "clipboard_cyan",
    "lam_sa_gap_s1b_cockpit": "cart_green",
    "lam_sa_gap_s2_variants": "layers_indigo",
    "lam_sa_gap_s3_desk": "handshake_navy",
    "lam_sa_gap_s4_console": "box_brown",
    "lam_sa_gap_s5a_macro": "calendar_teal",
    "lam_sa_gap_cross_kpi": "chart_bar_purple",
    "lam_sa_gap_fix4_measures": "gauge_orange",
    "lam_sa_gap_fix4_case": "headset_red",
    "lam_sa_gap_fix5_measures": "wrench_indigo",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    have = {w["name"] for w in api.call("GET", "webresourceset?$select=name&$filter=startswith(name,'msft_/icons/nav/')",
                                        solution=False)["value"]}
    sm = api.call("GET", f"sitemaps?$select=sitemapid,sitemapxml&$filter=sitemapnameunique eq '{SITEMAP}'", solution=False)["value"][0]
    xml = new = sm["sitemapxml"]
    for sid, icon in ICONS.items():
        wr = f"msft_/icons/nav/{icon}.svg"
        m = re.search(rf'<SubArea Id="{sid}"[^>]*>', new)
        if not m or wr not in have:
            print(f"  skip    {sid}" + ("" if m else " (not in sitemap)"))
            continue
        tag = re.sub(r'\s(?:Vector)?Icon="[^"]*"', "", m.group(0))
        tag = tag.replace(f'Id="{sid}"', f'Id="{sid}" Icon="$webresource:{wr}" VectorIcon="$webresource:{wr}"', 1)
        new = new[:m.start()] + tag + new[m.end():]
        print(f"  icon    {sid} -> {icon}")
    if new == xml:
        print("sitemap icons already set")
        return
    api.call("PATCH", f"sitemaps({sm['sitemapid']})", {"sitemapxml": new})
    appid = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{APP}'", solution=False)["value"][0]["appmoduleid"]
    publish(api, appid, f"<sitemaps><sitemap>{sm['sitemapid']}</sitemap></sitemaps>")
    print("published (hard refresh the browser)")


if __name__ == "__main__":
    main()
