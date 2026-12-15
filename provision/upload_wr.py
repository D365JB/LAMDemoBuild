"""Upload and publish only the named web resources (fast alternative to provision_ui's full upload).

Usage: python upload_wr.py --org https://<org>.crm.dynamics.com lam_/html/tell.html lam_/html/tell_world.js ...
"""
import argparse
import base64
import os
import json
import urllib.request

import provision_schema as ps
from provision_schema import Api
from provision_ui import WR_DIR, WR_TYPES
from webresource_release import release_names, validate_source

ps.SOLUTION = "LamSales"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("names", nargs="+", help="paths under webresources/, e.g. lam_/html/tell.html")
    a = ap.parse_args()
    names = release_names(name.replace("\\", "/") for name in a.names)
    validate_source(a.org, names)
    api = Api(a.org, False)
    staged = []
    for name in names:
        with open(os.path.join(WR_DIR, name), "rb") as fh:
            content = base64.b64encode(fh.read()).decode()
        body = {"name": name, "displayname": name.split("/")[-1], "webresourcetype": WR_TYPES[os.path.splitext(name)[1].lower()], "content": content}
        found = api.call("GET", f"webresourceset?$select=webresourceid,content&$filter=name eq '{name}'", solution=False)["value"]
        if len(found) > 1:
            raise RuntimeError(f"Multiple web resources named {name}")
        if found:
            pending = api.call("GET", f"webresourceset({found[0]['webresourceid']})/"
                               "Microsoft.Dynamics.CRM.RetrieveUnpublished()?$select=content", solution=False)
            if pending["content"] not in (found[0]["content"], content):
                raise RuntimeError(f"Refusing to overwrite unpublished edits to {name}")
        staged.append((name, body, found[0] if found else None))
    ids = []
    for name, body, found in staged:
        if found:
            wid = found["webresourceid"]
            request = urllib.request.Request(
                api.base + f"webresourceset({wid})", method="PATCH",
                data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": "Bearer " + api.token, "Content-Type": "application/json",
                         "OData-Version": "4.0", "OData-MaxVersion": "4.0",
                         "MSCRM.SolutionUniqueName": ps.SOLUTION, "If-Match": found["@odata.etag"]})
            with urllib.request.urlopen(request, timeout=300) as response:
                response.read()
            print(f"  updated {name}")
        else:
            wid = api.call("POST", "webresourceset", body, prefer=True)["webresourceid"]
            print(f"  created {name}")
        ids.append(wid)
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><webresources>" + "".join(f"<webresource>{{{i}}}</webresource>" for i in ids)
                                    + "</webresources></importexportxml>"}, solution=False)
    print(f"published {len(ids)} web resource(s)")
    for wid, (name, body, _) in zip(ids, staged):
        published = api.call("GET", f"webresourceset({wid})?$select=content", solution=False)
        if published["content"] != body["content"]:
            raise RuntimeError(f"Published readback did not match the release: {name}")
    print("Every published resource matches the tested source.")


if __name__ == "__main__":
    main()
