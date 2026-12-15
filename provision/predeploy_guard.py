"""Block a deployment that would overwrite live-only edits (read-only).

For every web resource this run is about to publish, the live copy must equal the file at the previous main commit (--base)
or at this commit (--head). Anything else means someone changed it in Dataverse without committing, so publishing would
silently revert that change. The reset pack is checked the same way for its load_seed.py member.

Usage: python provision/predeploy_guard.py --org URL --base SHA --head SHA [--pack]
Exit code 1 when a deployment would overwrite uncommitted live changes.
"""
import argparse
import base64
import io
import os
import subprocess
import sys
import zipfile

from provision_schema import Api
from provision_ui import WR_DIR, WR_TYPES

ROOT = os.path.dirname(WR_DIR)
PACK = "lam_/reset/resetpack.js"
PACK_MEMBERS = ["provision/load_seed.py", "provision/reset_s1_package.py", "data/seed/customer_requests.csv"]


def git_show(rev, path):
    r = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, cwd=ROOT)
    return r.stdout if r.returncode == 0 else None


def norm(b):
    return b.replace(b"\r\n", b"\n") if b is not None else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--pack", action="store_true", help="also guard the reset pack members")
    a = ap.parse_args()
    api = Api(a.org, False)
    prefix = os.path.relpath(WR_DIR, ROOT).replace("\\", "/") + "/"
    diff = subprocess.run(["git", "diff", "--name-only", a.base, a.head, "--", prefix], capture_output=True, text=True, cwd=ROOT).stdout.split()
    bad = []
    for path in diff:
        name = path[len(prefix):]
        if os.path.splitext(name)[1].lower() not in WR_TYPES:
            continue
        r = api.call("GET", f"webresourceset?$select=content&$filter=name eq '{name}'", solution=False)["value"]
        if not r:
            continue
        live = norm(base64.b64decode(r[0].get("content") or ""))
        if live not in (norm(git_show(a.base, path)), norm(git_show(a.head, path))):
            bad.append(name)
    if a.pack:
        r = api.call("GET", f"webresourceset?$select=content&$filter=name eq '{PACK}'", solution=False)["value"]
        if r:
            z = zipfile.ZipFile(io.BytesIO(base64.b64decode(r[0]["content"])))
            for m in PACK_MEMBERS:
                live = norm(z.read(m)) if m in z.namelist() else None
                if live not in (norm(git_show(a.base, m)), norm(git_show(a.head, m))):
                    bad.append(f"{PACK}:{m}")
    print(f"Checked {len(diff)} changed file(s); {len(bad)} would overwrite live-only edits")
    for b in bad:
        print(f"  LIVE-ONLY EDIT: {b}")
    if bad:
        print("::error::Commit the live version to main first (or deliberately re-save it), then re-run.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
