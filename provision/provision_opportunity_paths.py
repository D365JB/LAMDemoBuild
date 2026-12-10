"""Publish additive Software/Services paths and migrate only eligible open opportunities. Never runs a reset."""
import argparse

import provision_schema as ps
from provision_app import APP, OOB_SALES_APPS
from provision_processes import (
    PROCESSES, SHORT_PROCESS_FOR_TYPE, gid, process_for_type,
    provision, set_opportunity_process,
)

TYPES = {520000000: "Strategic", 520000002: "Transaction"}
TRANSACTIONS = {520000001: "Services", 520000005: "Software"}
STAGES = ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"]


def migrate(api, row):
    oid, typ = row["opportunityid"], TYPES[row["lam_opptype"]]
    txn = TRANSACTIONS.get(row.get("lam_transactiontype"))
    if row.get("lam_oppid") == "90007" and txn is None:
        txn = "Services"
    uname = process_for_type(typ, txn)
    if uname not in SHORT_PROCESS_FOR_TYPE.values():
        raise ValueError("Refusing to migrate a non-Software/Services opportunity")
    stage = STAGES[row["lam_stage"] - 520000000] if row.get("lam_stage") is not None else "Research"
    # Prefer the currently active native process stage to a stale/missing Lam stage field.
    processes = api.call("GET", f"RetrieveProcessInstances(EntityId={oid},EntityLogicalName='opportunity')",
                         solution=False)["value"]
    if processes:
        active = processes[0].get("processstageid")
        known = {gid(p["uniquename"], name): name for p in PROCESSES for name, _ in p["stages"]}
        if active:
            if active in known:
                stage = known[active]
            else:
                native = api.call("GET", f"processstages({active})?$select=stagename", solution=False)
                if (native.get("stagename", "").lower() != "qualify"
                        or native.get("_processid_value") != processes[0].get("_processid_value")):
                    raise RuntimeError(f"Unrecognized current stage on {oid}; refusing to reset it to Research")
                print(f"Using Lam stage {stage} for the standard initial Qualify stage on {row.get('lam_oppid') or oid}")
        if (processes[0].get("_processid_value") == gid(uname)
                and row.get("lam_stage") == 520000000 + STAGES.index(stage)
                and row.get("lam_transactiontype") in TRANSACTIONS):
            print(f"Already on {uname}: {row.get('lam_oppid') or oid} at {stage}")
            return
    mapped = set_opportunity_process(api, oid, uname, stage)
    body = {"lam_stage": 520000000 + STAGES.index(mapped), "lam_gatestatus": None}
    if row.get("lam_oppid") == "90007" and row.get("lam_transactiontype") is None:
        body["lam_transactiontype"] = 520000001
    api.call("PATCH", f"opportunities({oid})", body, solution=False)
    print(f"Migrated {row.get('lam_oppid') or oid}: {stage} -> {mapped} ({uname})")


def deploy(api):
    short = [p for p in PROCESSES if p["uniquename"] in SHORT_PROCESS_FOR_TYPE.values()]
    provision(api, processes=short)
    components = []
    expected = set()
    for p in short:
        uname = p["uniquename"]
        mid = api.call("GET", f"EntityDefinitions(LogicalName='{uname}')?$select=MetadataId", solution=False)["MetadataId"]
        components.extend([{"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": gid(uname)},
                           {"@odata.type": f"Microsoft.Dynamics.CRM.{uname}", "businessprocessflowinstanceid": mid}])
        expected.update({(29, gid(uname)), (1, mid)})
    for name in [APP] + OOB_SALES_APPS:
        apps = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{name}'", solution=False)["value"]
        if name == APP and len(apps) != 1:
            raise RuntimeError("The Lam Demo app must exist before publishing opportunity paths")
        for app in apps:
            appid = app["appmoduleid"]
            api.call("POST", "AddAppComponents", {"AppId": appid, "Components": components}, solution=False)
            api.call("POST", "PublishXml", {"ParameterXml":
                     f"<importexportxml><appmodules><appmodule>{appid}</appmodule></appmodules></importexportxml>"},
                     solution=False)
            published = api.call("GET", f"RetrieveAppComponents(AppModuleId={appid})", solution=False)["value"]
            missing = expected - {(c["componenttype"], c["objectid"]) for c in published}
            if missing:
                raise RuntimeError(f"Published app {name} is missing opportunity-path components: {sorted(missing)}")
    rows = api.call("GET", "opportunities?$select=opportunityid,lam_oppid,lam_opptype,lam_transactiontype,lam_stage"
                    "&$filter=statecode eq 0 and (lam_opptype eq 520000000 or lam_opptype eq 520000002)"
                    " and (lam_transactiontype eq 520000001 or lam_transactiontype eq 520000005 or lam_oppid eq '90007')",
                    solution=False)["value"]
    for row in rows:
        migrate(api, row)
    print(f"Published two five-stage processes; migrated {len(rows)} open opportunities. No reset or business-agent actions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    args = parser.parse_args()
    deploy(ps.Api(args.org, False))
