"""Publish the web resources that changed between two commits (used by .github/workflows/forge-sync.yml).

    python provision/publish_changed.py --org https://forge-lam.crm.dynamics.com --base <sha> --head <sha>
    python provision/publish_changed.py --org https://forge-lam.crm.dynamics.com --all
    python provision/publish_changed.py --org https://forge-lam.crm.dynamics.com --base <sha> --include lam_/html/oppoverview.html

Deleted files are reported, not removed from the org (a form may still reference them).
"""
import argparse
import os
import subprocess
import sys

from check_drift import FORGE_SKIP
from provision_ui import WR_DIR, WR_TYPES

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True, text=True).stdout.split("\n")


def wanted(name):
    return os.path.splitext(name)[1].lower() in WR_TYPES and name not in FORGE_SKIP


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--include", nargs="*", default=[], help="Dependent web resources to publish even when their files are unchanged")
    a = ap.parse_args()
    if a.all:
        names = [os.path.relpath(os.path.join(d, f), WR_DIR).replace("\\", "/") for d, _, fs in os.walk(WR_DIR) for f in fs]
        deleted = []
    else:
        base = a.base
        if not base or set(base) == {"0"} or subprocess.run(["git", "-C", ROOT, "cat-file", "-e", base + "^{commit}"]).returncode:
            base = a.head + "~1"
        rows = [r.split("\t") for r in git("diff", "--name-status", "--no-renames", base, a.head, "--", "webresources/") if r]
        names = [p[len("webresources/"):] for s, p in rows if s != "D"]
        deleted = [p for s, p in rows if s == "D"]
    names = sorted({n for n in names + a.include if wanted(n)})
    for d in deleted:
        print(f"::warning::{d} was deleted in the repo; it stays in forge until someone removes it there")
    if not names:
        print("No web resources to publish")
        return
    print(f"Publishing {len(names)} web resource(s) to {a.org}")
    sys.exit(subprocess.run([sys.executable, os.path.join(HERE, "upload_wr.py"), "--org", a.org, *names]).returncode)


if __name__ == "__main__":
    main()
