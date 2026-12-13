"""Build the demo reset pack and upload it to the org as web resource lam_/reset/resetpack.js.

The integration service (INTERNAL "democontrol.reset") downloads this pack, unzips it and runs load_seed's steps in-process,
so the Presenter "Reset demo data" button works without a laptop, az CLI or Python. Re-run this after any change to
load_seed.py, provision_schema.py, provision_processes.py or data/seed. No container redeploy is needed.

The PO PDFs are pre-rendered here (reportlab and the CJK fonts are not on the container); the pack carries a stub
make_po_pdfs module that returns those bytes.

    python provision/build_reset_pack.py --org https://lamdemo.crm3.dynamics.com
"""
import argparse
import base64
import glob
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, HERE)
from provision_schema import Api  # noqa: E402

NAME = "lam_/reset/resetpack.js"
FILES = ["provision/load_seed.py", "provision/provision_schema.py", "provision/provision_processes.py", "provision/opportunity_state.py", "provision/reset_s1_package.py",
         "provision/prepare_s2_eval.py",
         "agents/A07-change-assessment/tests.jsonl"] + \
        [os.path.relpath(p, ROOT).replace("\\", "/") for p in glob.glob(os.path.join(ROOT, "data", "seed", "*"))] + \
        [os.path.relpath(p, ROOT).replace("\\", "/") for p in glob.glob(os.path.join(ROOT, "provision", "seed_ext", "*.py"))] + \
        [os.path.relpath(p, ROOT).replace("\\", "/") for p in glob.glob(os.path.join(ROOT, "data", "seed_ext", "**", "*"), recursive=True)
         if os.path.isfile(p)] + \
        [os.path.relpath(p, ROOT).replace("\\", "/") for p in glob.glob(os.path.join(ROOT, "data", "notices", "*.pdf"))]
STUB = '''"""Reset-pack stub: returns the PO PDFs pre-rendered by build_reset_pack.py."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))


def cjk_font():
    return None


def render(p, font, out):
    with open(os.path.join(HERE, "rendered", f"PO-{p['po']}.pdf"), "rb") as f:
        out.write(f.read())
'''


def build():
    sys.path.insert(0, os.path.join(ROOT, "data", "po"))
    from make_po_pdfs import cjk_font, render
    docs = json.load(open(os.path.join(ROOT, "data", "seed", "po_documents.json"), encoding="utf-8"))
    docs += json.load(open(os.path.join(ROOT, "data", "seed_ext", "s1b", "po_s1b.json"), encoding="utf-8"))
    sys.path.insert(0, os.path.join(HERE, "seed_ext"))
    import s2
    import zzz_fix2
    docs += list(s2.POS) + [zzz_fix2.PO]
    font = cjk_font()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in FILES:
            z.write(os.path.join(ROOT, f), f)
        z.writestr("data/po/make_po_pdfs.py", STUB)
        for p in docs:
            pdf = io.BytesIO()
            render(p, font, pdf)
            z.writestr(f"data/po/rendered/PO-{p['po']}.pdf", pdf.getvalue())
    print(f"pack: {len(FILES)} files + {len(docs)} PO PDFs, {len(buf.getvalue()) // 1024} KB")
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    data = build()
    api = Api(a.org, False)
    body = {"content": base64.b64encode(data).decode(), "displayname": "Demo reset pack (zip, base64)",
            "description": "load_seed + seed data for the Presenter Reset button. Built by provision/build_reset_pack.py."}
    found = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{NAME}'", solution=False)["value"]
    if found:
        wid = found[0]["webresourceid"]
        api.call("PATCH", f"webresourceset({wid})", body, solution=False)
    else:
        wid = api.call("POST", "webresourceset", {**body, "name": NAME, "webresourcetype": 3}, prefer=True)["webresourceid"]
    api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><webresources><webresource>{{{wid}}}</webresource></webresources></importexportxml>"},
             solution=False)
    print(f"uploaded {NAME} ({wid}) to {a.org}")


if __name__ == "__main__":
    main()
