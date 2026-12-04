"""Upload and publish only the named web resources (fast alternative to provision_ui's full upload).

Usage: python upload_wr.py --org https://<org>.crm.dynamics.com lam_/html/tell.html lam_/html/tell_world.js ...
"""
import argparse
import base64
import os

import provision_schema as ps
from provision_schema import Api
from provision_ui import WR_DIR, WR_TYPES

ps.SOLUTION = "LamSales"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("names", nargs="+", help="paths under webresources/, e.g. lam_/html/tell.html")
    a = ap.parse_args()
    api = Api(a.org, False)
    ids = []
    for name in a.names:
        name = name.replace("\\", "/")
        with open(os.path.join(WR_DIR, name), "rb") as fh:
            content = base64.b64encode(fh.read()).decode()
        body = {"name": name, "displayname": name.split("/")[-1], "webresourcetype": WR_TYPES[os.path.splitext(name)[1].lower()], "content": content}
        found = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)["value"]
        if found:
            wid = found[0]["webresourceid"]
            api.call("PATCH", f"webresourceset({wid})", body)
            print(f"  updated {name}")
        else:
            wid = api.call("POST", "webresourceset", body, prefer=True)["webresourceid"]
            print(f"  created {name}")
        ids.append(wid)
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><webresources>" + "".join(f"<webresource>{{{i}}}</webresource>" for i in ids)
                                    + "</webresources></importexportxml>"}, solution=False)
    print(f"published {len(ids)} web resource(s)")


if __name__ == "__main__":
    main()
