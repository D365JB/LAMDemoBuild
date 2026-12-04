"""s1a (Scenario 1 sales: stage gates, one quote tool+service, Tool B / NSR, MDM guard): schema, settings and account form guard.
Idempotent.

  python gap_s1a.py --org https://forge-lam.crm.dynamics.com

- quotedetail.lam_lineopportunity  transaction opportunity a line belongs to (one quote across tool + service transactions)
- quote.lam_quoteapproval          internal quote approval status (blocked while a non-standard request is open)
- quote.lam_releasehold            reason a customer quote release is held (customer status rule), cleared by MDM activation
- lam_customerstatusrule.lam_allowquoterelease  may a customer quote be released at this status
- env vars lam_StageGateApprovers (JSON per BPF stage) and lam_PriceMethod (Override | Discount)
- account create guard (lam_/scripts/gap_s1a_account.js) on the main and quick create account forms
"""
import argparse
import json
import re

import provision_ui as ui
from gaplock import lock
from provision_schema import Api, ensure_column

COLUMNS = {
    "quotedetail": [("lam_lineopportunity", "lookup", "Line opportunity", "opportunity")],
    "quote": [("lam_quoteapproval", "text", "Quote approval", None),
              ("lam_releasehold", "text", "Release hold", None)],
    "lam_customerstatusrule": [("lam_allowquoterelease", "bool", "Allow quote release", None)],
}

GATES = {
    "lam_strategicopportunityprocess": {
        "Research": {"approver": "Account manager", "approval": False},
        "Sizing": {"approver": "Account manager", "approval": False},
        "Resourcing": {"approver": "Sales manager", "approval": False},
        "Qualification": {"approver": "Sales Director (strategic accounts)", "approval": True},
        "DTOR": {"approver": "Sales Director (strategic accounts)", "approval": True},
        "PTOR": {"approver": "Product line manager", "approval": False},
        "Commercial / Negotiate": {"approver": "Deal desk", "approval": False},
        "Ramp": {"approver": "Account manager", "approval": False},
    },
    "lam_transactionopportunityprocess": {
        "Research": {"approver": "Account manager", "approval": False},
        "Sizing": {"approver": "Account manager", "approval": False},
        "DTOR": {"approver": "Sales manager", "approval": False},
        "PTOR": {"approver": "Product line manager", "approval": False},
    },
}
ENV = [
    ("lam_StageGateApprovers", "Stage gate approvers",
     "Per BPF stage: who approves the gate and whether moving past it needs a recorded approval (POC gap s1a).", json.dumps(GATES)),
    ("lam_PriceMethod", "Quote price method", "Override | Discount - the price method sellers use on quote lines (configurable).", "Override"),
]

LIB, HANDLER = "lam_/scripts/gap_s1a_account.js", "Lam.S1aAccount.onLoad"
ACCOUNT_FORMS = ["ff49442f-8c60-4877-bdae-8fe51e6f4636", "a72c7955-442b-4ea4-9499-b10cd18b4256", "74da4947-5d1d-4400-9f99-c6ed578211bb",
                 "cb430327-bcc1-416d-959d-db7592e685af", "8448b78f-8f42-454e-8e2a-f8196b0419af",
                 "c9e7ec2d-efca-4e4c-b3e3-f63c4bba5e4b", "e40cb98a-e5a5-4d22-93fd-7d1f0c0cf060"]


def ensure_env(api, schema, display, desc, default):
    found = api.call("GET", f"environmentvariabledefinitions?$select=environmentvariabledefinitionid,defaultvalue&$filter=schemaname eq '{schema}'",
                     solution=False)["value"]
    if found:
        if found[0].get("defaultvalue") != default:
            api.call("PATCH", f"environmentvariabledefinitions({found[0]['environmentvariabledefinitionid']})", {"defaultvalue": default},
                     solution=False)
            return "default updated"
        return "exists"
    api.call("POST", "environmentvariabledefinitions", {"schemaname": schema, "displayname": display, "type": 100000000,
                                                        "defaultvalue": default, "description": desc})
    return "created"


def add_lib(xml, form_key):
    if f'<Library name="{LIB}"' not in xml:
        lib_xml = f'<Library name="{LIB}" libraryUniqueId="{{{ui.gid("lib", LIB)}}}" />'
        if "<formLibraries>" in xml:
            xml = xml.replace("</formLibraries>", lib_xml + "</formLibraries>", 1)
        elif "<formLibraries />" in xml:
            xml = xml.replace("<formLibraries />", f"<formLibraries>{lib_xml}</formLibraries>", 1)
        else:
            xml = xml.replace("</form>", f"<formLibraries>{lib_xml}</formLibraries></form>", 1)
    if f'functionName="{HANDLER}"' in xml:
        return xml
    handler = (f'<Handler functionName="{HANDLER}" libraryName="{LIB}" handlerUniqueId="{{{ui.gid("handler", LIB, form_key, "onload")}}}" '
               f'enabled="true" parameters="" passExecutionContext="true" />')
    m = re.search(r'<event name="onload"[^>]*>.*?</event>', xml, flags=re.S)
    if m:
        ev = m.group(0)
        ev2 = (ev.replace("</Handlers>", handler + "</Handlers>", 1) if "<Handlers>" in ev
               else ev.replace("<Handlers />", f"<Handlers>{handler}</Handlers>", 1) if "<Handlers />" in ev
               else ev.replace("</event>", f"<Handlers>{handler}</Handlers></event>", 1))
        return xml[:m.start()] + ev2 + xml[m.end():]
    ev = f'<event name="onload" application="false" active="false"><Handlers>{handler}</Handlers></event>'
    if "<events>" in xml:
        return xml.replace("<events>", "<events>" + ev, 1)
    return xml.replace("</form>", f"<events>{ev}</events></form>", 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org, False)
    for table, cols in COLUMNS.items():
        for c in cols:
            print(table, c[0], ensure_column(api, table, c))
    for e in ENV:
        print(e[0], ensure_env(api, *e))
    with lock("form-account"):
        for fid in ACCOUNT_FORMS:
            f = api.call("GET", f"systemforms({fid})?$select=formxml,name", solution=False)
            new = add_lib(f["formxml"] or "", fid)
            if new != f["formxml"]:
                api.call("PATCH", f"systemforms({fid})", {"formxml": new}, solution=False)
                print("  guard added:", f["name"])
            else:
                print("  guard present:", f["name"])
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{t}</entity>" for t in [*COLUMNS, "account"])
                                    + "</entities></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
