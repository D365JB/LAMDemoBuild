"""Morning readout: export the Lam solutions from forge, unpack them into solution/, and describe what changed (read-only on forge).

  1. Exports each solution in SOLUTIONS (unmanaged) and unpacks it with `pac solution unpack` into solution/<name>/
  2. Compares the result with the repository (git) and lists every changed component in plain words
  3. Lists who changed customizations in forge since the last accepted snapshot (solution/snapshot.json)

Nothing is committed here. The forge-readout workflow puts the changes on the forge-readout branch and opens a pull request with
the readout as its description; merging it accepts forge's changes into main, closing it rejects them.

Usage: python provision/snapshot_solutions.py --org https://<org>.crm.dynamics.com [--readout readout.md]
Prints changed=true|false (also to $GITHUB_OUTPUT when set).
"""
import argparse
import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict

from provision_schema import Api

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "solution")
STATE = os.path.join(OUT, "snapshot.json")
SOLUTIONS = ["LamCore", "LamSales", "LamApp", "LamIntegration", "LamAgents",
             "Scenario01", "Scenario02", "Scenario03", "Scenario04", "Scenario05"]
PIPELINE_USER = "GitHub id-lamdemo-github-deploy"
# (table, name column, extra column) for the "who changed what" list; forms have no modifiedby, only publishedon
WHO = [("savedqueries", "name", "returnedtypecode", "View"), ("workflows", "name", None, "Process / flow"),
       ("sitemaps", "sitemapname", None, "App menu (sitemap)"), ("appmodules", "name", None, "App"),
       ("webresourceset", "name", None, "Web resource"), ("roles", "name", None, "Security role"),
       ("msdyn_bookingrules", "msdyn_name", None, "Booking rule"), ("solutions", "uniquename", None, "Solution")]
MAX_ROWS = 60


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout


def export(api, tmp):
    versions = {}
    for name in SOLUTIONS:
        sol = api.call("GET", f"solutions?$select=version&$filter=uniquename eq '{name}'", solution=False)["value"]
        if not sol:
            print(f"  skip {name}: not in this org")
            continue
        versions[name] = sol[0]["version"]
        z = os.path.join(tmp, name + ".zip")
        r = api.call("POST", "ExportSolution", {"SolutionName": name, "Managed": False}, solution=False)
        with open(z, "wb") as f:
            f.write(base64.b64decode(r["ExportSolutionFile"]))
        dest = os.path.join(OUT, name)
        shutil.rmtree(dest, ignore_errors=True)
        p = subprocess.run(["pac", "solution", "unpack", "--zipfile", z, "--folder", dest, "--packagetype", "Unmanaged"],
                           capture_output=True, text=True, shell=sys.platform == "win32")
        if p.returncode:
            sys.exit(f"pac unpack failed for {name}:\n{p.stdout}\n{p.stderr}")
        # Environment variable values are per-environment and include the shared integration key: never commit them
        for d, _, fs in os.walk(dest):
            for f in fs:
                if f.lower() == "environmentvariablevalues.json":
                    os.remove(os.path.join(d, f))
        print(f"  {name} {versions[name]}")
    for d in os.listdir(OUT) if os.path.isdir(OUT) else []:
        if os.path.isdir(os.path.join(OUT, d)) and d not in versions:
            shutil.rmtree(os.path.join(OUT, d))
    return versions


def label_of(text):
    m = re.search(r'<LocalizedName description="([^"]+)"', text) or re.search(r'<(?:Name|name)>([^<]+)</', text)
    return m.group(1) if m else ""


def describe(path, status):
    """solution/LamSales/Entities/incident/FormXml/main/{id}.xml -> ("LamSales", "Form 'Case' on incident")"""
    parts = path.split("/")[1:]
    sol, rest = parts[0], parts[1:]
    text = ""
    try:
        text = git("show", f"HEAD:{path}") if status == "D" else open(os.path.join(ROOT, path), encoding="utf-8", errors="ignore").read()
    except OSError:
        pass
    name = label_of(text[:20000])
    kind = rest[0] if rest else ""
    if kind == "Entities" and len(rest) >= 3:
        ent, sub = rest[1], rest[2]
        what = {"FormXml": "Form", "SavedQueries": "View", "RibbonDiff.xml": "Command bar", "Entity.xml": "Table and columns",
                "Visualizations": "Chart", "Formulas": "Formula columns"}.get(sub, sub)
        return sol, f"{what}{' ' + repr(name) if name and sub in ('FormXml', 'SavedQueries', 'Visualizations') else ''} on {ent}"
    if kind == "WebResources":
        return sol, "Web resource " + "/".join(rest[1:]).replace(".data.xml", "")
    names = {"Workflows": "Process / flow", "AppModuleSiteMaps": "App menu (sitemap)", "AppModules": "App", "Roles": "Security role",
             "OptionSets": "Choice", "PluginAssemblies": "Plug-in", "SdkMessageProcessingSteps": "Plug-in step",
             "CanvasApps": "Canvas app", "environmentvariabledefinitions": "Environment variable", "Dashboards": "Dashboard"}
    if kind == "Other":
        return sol, {"Solution.xml": "Solution header (version, components list)", "Customizations.xml": "Solution-level settings"}.get(rest[-1], rest[-1])
    return sol, f"{names.get(kind, kind)} {name or '/'.join(rest[1:])}".strip()


def changed_files():
    git("add", "--intent-to-add", "--", "solution")
    rows = []
    for line in git("status", "--porcelain", "--untracked-files=all", "--", "solution").splitlines():
        st, path = line[:2].strip()[:1] or "M", line[3:].strip().strip('"')
        if path.endswith("snapshot.json"):
            continue
        rows.append(("A" if st in ("A", "?") else st, path))
    return rows


def who_changed(api, since):
    out, names = [], {}

    def user(uid):
        if uid and uid not in names:
            try:
                names[uid] = api.call("GET", f"systemusers({uid})?$select=fullname", solution=False)["fullname"]
            except RuntimeError:
                names[uid] = uid
        return names.get(uid, "?")

    for table, col, extra, kind in WHO:
        sel = ",".join(c for c in (col, extra, "modifiedon", "_modifiedby_value") if c)
        try:
            rows = api.call("GET", f"{table}?$select={sel}&$filter=modifiedon ge {since}&$orderby=modifiedon desc", solution=False)["value"]
        except RuntimeError as e:
            print(f"  who: {table} skipped ({str(e)[:80]})")
            continue
        for r in rows:
            out.append((r["modifiedon"], user(r.get("_modifiedby_value")), kind, r.get(col) or "", (r.get(extra) or "") if extra else ""))
    forms = api.call("GET", f"systemforms?$select=name,objecttypecode,publishedon&$filter=publishedon ge {since}", solution=False)["value"]
    out += [(f["publishedon"], "(not recorded)", "Form published", f["name"], f.get("objecttypecode") or "") for f in forms]
    return sorted(out, reverse=True)


def readout(versions, files, who, since, now):
    et = lambda iso: (dt.datetime.fromisoformat(iso.replace("Z", "+00:00")) - dt.timedelta(hours=5)).strftime("%a %d %b %H:%M")
    L = [f"## Forge readout: {now:%a %d %b %Y}", "",
         f"Changes made in **forge-lam** since the last accepted readout ({et(since)} ET). "
         "**Merge** this pull request to accept them into `main` (the master copy). **Close** it to reject them, then undo the change in forge "
         "or ask the person who made it to put it through the repository. Merging does not deploy anything; forge already has these changes.", ""]
    people = defaultdict(list)
    for when, by, kind, name, extra in who:
        people[by].append((when, kind, name, extra))
    direct = {p: v for p, v in people.items() if p not in (PIPELINE_USER, "SYSTEM")}
    L += ["### Who changed what", ""]
    if not who:
        L += ["No customization changes recorded in forge.", ""]
    for p in sorted(direct) + [p for p in (PIPELINE_USER, "SYSTEM") if p in people]:
        note = {PIPELINE_USER: " (the GitHub pipeline deploying `main`, expected)", "SYSTEM": " (Microsoft platform updates, expected)",
                "(not recorded)": " (forge does not record who publishes forms)"}.get(p, "")
        rows = people[p]
        L.append(f"**{p}**{note}: {len(rows)} change(s)")
        if p in (PIPELINE_USER, "SYSTEM"):
            L.append("")
            continue
        L += ["", "| When (ET) | What | Name | Table |", "|---|---|---|---|"]
        L += [f"| {et(w)} | {k} | {n} | {x} |" for w, k, n, x in rows[:MAX_ROWS]]
        if len(rows) > MAX_ROWS:
            L.append(f"| | ... and {len(rows) - MAX_ROWS} more | | |")
        L.append("")
    L += ["### What changed in the solutions", ""]
    if not files:
        L += ["No component changes in the exported solutions.", ""]
    by_sol = defaultdict(list)
    for st, path in files:
        sol, what = describe(path, st)
        by_sol[sol].append((st, what, path))
    verb = {"A": "Added", "M": "Changed", "D": "Removed"}
    for sol in sorted(by_sol):
        items = sorted(set((verb.get(st, st), what) for st, what, _ in by_sol[sol]))
        L += [f"**{sol}** {versions.get(sol, '')}: {len(items)} component(s)", ""]
        L += [f"- {v}: {w}" for v, w in items[:MAX_ROWS]]
        if len(items) > MAX_ROWS:
            L.append(f"- ... and {len(items) - MAX_ROWS} more (see Files changed)")
        L.append("")
    L += ["Solutions exported: " + ", ".join(f"{k} {v}" for k, v in versions.items())]
    return "\n".join(L)[:60000]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--readout", default=os.path.join(tempfile.gettempdir(), "forge-readout.md"))
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    since = state.get("taken") or (now - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    api = Api(a.org, False)
    os.makedirs(OUT, exist_ok=True)
    print("Exporting:")
    with tempfile.TemporaryDirectory() as tmp:
        versions = export(api, tmp)
    files = changed_files()
    who = who_changed(api, since)
    changed = bool(files)
    if changed:
        json.dump({"taken": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "solutions": versions}, open(STATE, "w"), indent=2)
    text = readout(versions, files, who, since, now)
    with open(a.readout, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"changed={str(changed).lower()}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={str(changed).lower()}\n")


if __name__ == "__main__":
    main()
