"""Prevent stale Forge checkouts and incomplete UI bundles from being published."""
import subprocess
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
BUNDLES = (
    {"lam_/html/presenter.html", "lam_/html/tell.html", "lam_/html/tell_content.js"},
    {"lam_/html/gap_zzz_fix1_evidence.html", "lam_/html/gap_s1a.html", "lam_/html/proposal_evidence.js"},
)


def release_names(names):
    names = set(names)
    for bundle in BUNDLES:
        if names & bundle:
            names.update(bundle)
    return sorted(names)


def validate_source(org, names):
    if urlparse(org).hostname != "forge-lam.crm.dynamics.com":
        return
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()
    remote = subprocess.run(["git", "-C", str(ROOT), "ls-remote", "--exit-code", "origin", "refs/heads/main"],
                            check=True, capture_output=True, text=True).stdout.split()
    if not remote or head != remote[0]:
        raise RuntimeError("Refusing to publish Forge from stale source. Use a clean checkout of origin/main.")
    paths = ["webresources/" + name for name in names] + [
        "provision/webresource_release.py", "provision/upload_wr.py", "provision/provision_ui.py",
        "provision/publish_changed.py", "provision/provision_app.py", ".github/workflows/forge-sync.yml",
        "tests/presenter.test.js", "tests/evidence.test.js", "tests/fixtures",
    ]
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *paths],
                           check=True, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise RuntimeError("Refusing to publish uncommitted web-resource release files:\n" + dirty)
    subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", "--",
                    *["webresources/" + name for name in names]], check=True, capture_output=True)
    if any(set(names) & bundle for bundle in BUNDLES):
        subprocess.run(["node", "--test", "tests/presenter.test.js", "tests/evidence.test.js"],
                       cwd=ROOT, check=True)
