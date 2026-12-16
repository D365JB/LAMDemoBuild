"""Report where forge and this repository disagree (read-only).

  web resources : every file under webresources/ compared byte-for-byte with the published web resource in Dataverse
  integration   : the code hash deploy.ps1 would stamp (CODE_HASH) compared with the running container app's CODE_HASH
  Quick Find    : Lam Opportunity ID remains searchable and visible on Opportunity Quick Find

Usage: python provision/check_drift.py --org https://<org>.crm.dynamics.com [--rg rg-lamdemo-integration] [--skip-app]
Exit code 1 when anything differs, so a scheduled GitHub run shows as failed.
"""
import argparse
import base64
import glob
import hashlib
import os
import subprocess
import sys
import tempfile

import provision_schema as ps
from provision_schema import Api
from provision_ui import WR_DIR, WR_TYPES
from quick_find import opportunity_quick_find, quick_find_patch

ROOT = os.path.dirname(WR_DIR)
INFRA = os.path.join(ROOT, "infra")
# In the repo but intentionally not in forge: the Quote "Configure" tab (provision_cpq.py) only exists in the lamdemo org
FORGE_SKIP = {"lam_/html/configurator.html"}


def web_resources(api):
    local = {}
    for p in glob.glob(os.path.join(WR_DIR, "**", "*"), recursive=True):
        name = os.path.relpath(p, WR_DIR).replace("\\", "/")
        if os.path.isfile(p) and os.path.splitext(p)[1].lower() in WR_TYPES and name not in FORGE_SKIP:
            local[name] = p
    remote, url = {}, "webresourceset?$select=name,content&$filter=startswith(name,'lam_/')"
    while url:
        r = api.call("GET", url, solution=False)
        remote.update({w["name"]: w.get("content") or "" for w in r["value"]})
        url = r.get("@odata.nextLink", "").split("/api/data/v9.2/")[-1] or None
    changed = []
    for name, path in sorted(local.items()):
        if name not in remote:
            changed.append(("only in repo", name))
        elif base64.b64decode(remote[name]) != open(path, "rb").read():
            changed.append(("differs", name))
    changed += [("only in forge", n) for n in sorted(set(remote) - set(local)) if os.path.splitext(n)[1].lower() in WR_TYPES]
    return len(local), changed


PACK_MARKERS = ["delete_services_entitlement", "seed_scene_deal_approvals", "CUSTOMER_REQUEST_ADDRESS_FIELDS", "activitymimeattachments"]


def pack_safeguards(api):
    """Names of the reset-logic safeguards missing from the published reset pack."""
    import io
    import zipfile
    r = api.call("GET", "webresourceset?$select=content&$filter=name eq 'lam_/reset/resetpack.js'", solution=False)["value"]
    if not r:
        return PACK_MARKERS
    src = zipfile.ZipFile(io.BytesIO(base64.b64decode(r[0]["content"]))).read("provision/load_seed.py").decode("utf-8")
    return [m for m in PACK_MARKERS if m not in src]


def repo_code_hash():
    """Same recipe as infra/deploy.ps1: SHA256 of the five code parts + mocks.json + agent-pack.json, first 16 hex chars."""
    with tempfile.TemporaryDirectory() as tmp:
        parts = [os.path.join(tmp, f"p{i}") for i in range(5)]
        pack = os.path.join(tmp, "agent-pack.json")
        subprocess.run([sys.executable, os.path.join(INFRA, "pack_code.py"), *parts], check=True, capture_output=True)
        subprocess.run([sys.executable, os.path.join(ROOT, "agents", "build_pack.py"), pack], check=True, capture_output=True)
        files = parts + [os.path.join(ROOT, "integration", "mocks.json"), pack]
        return "".join(hashlib.sha256(open(f, "rb").read()).hexdigest().upper() for f in files)[:16]


def app_code_hash(rg):
    az = "az.cmd" if os.name == "nt" else "az"
    name = subprocess.run([az, "containerapp", "list", "-g", rg, "--query", "[?starts_with(name,'lamdemo-lamint-')].name | [0]", "-o", "tsv"],
                          capture_output=True, text=True).stdout.strip()
    if not name:
        return None, None
    h = subprocess.run([az, "containerapp", "show", "-g", rg, "-n", name, "--query",
                        "properties.template.containers[0].env[?name=='CODE_HASH'].value | [0]", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
    return name, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--rg", default="rg-lamdemo-integration")
    ap.add_argument("--skip-app", action="store_true", help="web resources and Quick Find only (no Azure read access needed)")
    a = ap.parse_args()
    ps.SOLUTION = "LamSales"
    drift = False

    api = Api(a.org, False)
    n, changed = web_resources(api)
    print(f"Web resources: {n} in repo, {len(changed)} out of line with forge")
    for kind, name in changed:
        print(f"  {kind:13} {name}")
    drift |= any(k != "only in forge" for k, _ in changed)

    missing = quick_find_patch(opportunity_quick_find(api))
    print("Opportunity Quick Find: " + ("OUT OF LINE: missing Lam Opportunity ID in " + ", ".join(missing)
                                        if missing else "Lam Opportunity ID searchable and visible"))
    drift |= bool(missing)

    lost = pack_safeguards(api)
    print("Reset pack: " + ("OUT OF LINE: missing safeguards " + ", ".join(lost) if lost else "entitlement, approval-history, NCR address and attachment safeguards present"))
    drift |= bool(lost)

    steps = api.call("GET", "sdkmessageprocessingsteps?$select=filteringattributes,statecode&$filter=name eq 'Lam Integration: Update of quote'",
                     solution=False)["value"]
    step_ok = any(s["statecode"] == 0 and {"paymenttermscode", "lam_isprimary"} <= set((s.get("filteringattributes") or "").split(","))
                  for s in steps)
    rule_ok = os.path.exists(os.path.join(ROOT, "integration", "ext", "zz_quote_terms.py"))
    print("Net 90 reopen rule: " + ("quote Update step enabled and rule in repo" if step_ok and rule_ok else
                                    "OUT OF LINE: " + ("quote Update step missing or disabled; " if not step_ok else "") +
                                    ("integration/ext/zz_quote_terms.py missing" if not rule_ok else "")))
    drift |= not (step_ok and rule_ok)

    if not a.skip_app:
        want = repo_code_hash()
        app, have = app_code_hash(a.rg)
        if not app:
            print(f"Integration service: could not read the container app in {a.rg} (no access?)")
            drift = True
        else:
            ok = have.upper() == want
            print(f"Integration service {app}: running {have or '(none)'}, repo {want} -> {'in line' if ok else 'OUT OF LINE'}")
            drift |= not ok

    sys.exit(1 if drift else 0)


if __name__ == "__main__":
    main()
