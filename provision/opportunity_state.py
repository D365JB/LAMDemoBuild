"""Shared opportunity consistency rules for reset, repair and service-created records."""
import uuid

OPPORTUNITY_STAGES = ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"]
DEAL_STAGES = ["Draft", "Deal Analysis", "Approval", "Approved"]
DEAL_NATIVE = {520000000: "Draft", 520000001: "Approval", 520000002: "Approved",
               520000003: "Deal Analysis", 520000004: "Approval"}
DEAL_LAM = {520000000: 520000001, 520000001: 520000005, 520000002: 520000006,
            520000003: 520000004, 520000004: 520000005}
STATE_NS = uuid.UUID("5d0b6f1e-4c11-4b8e-9a51-1a2b3c4d5e6f")
STATE_COLUMNS = ("opportunityid,lam_oppid,name,lam_opptype,lam_transactiontype,lam_opportunitytype,lam_stage,"
                 "lam_dealtype,lam_dealstatus,lam_bookedvalue,statecode")

# Explicit entry points: do not infer a demonstration's starting gate from forecast alone.
SEED_STAGE = {
    "90001": "PTOR", "90001-S": "PTOR", "90002": "PTOR", "90004": "Commercial / Negotiate",
    "90006": "Qualification", "90008": "Qualification", "90007": "Commercial / Negotiate",
    "19876": "Ramp", "23456": "PTOR", "23457": "PTOR", "23477": "Sizing", "23488": "Sizing",
    "23460": "Commercial / Negotiate", "23468": "Commercial / Negotiate",
    "23461": "Commercial / Negotiate", "23465": "Commercial / Negotiate",
    "23462": "Ramp", "23464": "Commercial / Negotiate", "23469": "Commercial / Negotiate",
    "23466": "Qualification", "23463": "Commercial / Negotiate", "23470": "Commercial / Negotiate",
    "23471": "Sizing", "23480": "Commercial / Negotiate", "23481": "Qualification",
    "23458": "Commercial / Negotiate", "23485": "Commercial / Negotiate", "23486": "Commercial / Negotiate",
    "23487": "Commercial / Negotiate", "12345": "Commercial / Negotiate", "12386": "Commercial / Negotiate",
    "67891": "Commercial / Negotiate", "78689": "Commercial / Negotiate",
    "12360": "Sizing", "12361": "Sizing", "12363": "Sizing",
}


def opportunity_gid(*parts):
    return str(uuid.uuid5(STATE_NS, "/".join(parts)))


def opportunity_fields(row, *, baseline=False, seed_defaults=True):
    kind = row.get("lam_opptype")
    if kind not in range(520000000, 520000006):
        return {}
    transaction = row.get("lam_transactiontype")
    if transaction is None:
        if row.get("lam_dealtype") == 520000002 or row.get("lam_opportunitytype") == 520000001:
            transaction = 520000001
        elif row.get("lam_dealtype") == 520000003:
            transaction = 520000002
        elif row.get("lam_opportunitytype") == 520000003:
            transaction = 520000002
        elif row.get("lam_opportunitytype") == 520000004:
            transaction = 520000003
        elif row.get("lam_opportunitytype") in (520000000, 520000002):
            transaction = 520000000
        elif kind == 520000002:
            raise ValueError(f"{row.get('lam_oppid') or row.get('name')}: cannot infer Transaction Type")
        else:
            transaction = 520000000
    if transaction not in range(520000000, 520000006):
        raise ValueError(f"{row.get('lam_oppid') or row.get('name')}: unknown Transaction Type {transaction!r}")
    stage = row.get("lam_stage")
    if kind in (520000001, 520000004):
        status = row.get("lam_dealstatus")
        if status not in DEAL_LAM:
            raise ValueError(f"{row.get('lam_oppid') or row.get('name')}: missing or unknown Deal Status")
        stage = DEAL_LAM[status]
    else:
        expected = SEED_STAGE.get(row.get("lam_oppid")) if seed_defaults else None
        if expected and (baseline or stage is None or stage < 520000000 + OPPORTUNITY_STAGES.index(expected)):
            stage = 520000000 + OPPORTUNITY_STAGES.index(expected)
        if stage is None:
            stage = 520000001
        if kind == 520000002 and (row.get("lam_bookedvalue") or 0) > 0:
            stage = 520000007
        if transaction in (520000001, 520000005):
            stage = {520000002: 520000003, 520000004: 520000006, 520000005: 520000006}.get(stage, stage)
    if stage not in range(520000000, 520000008):
        raise ValueError(f"Unknown Lam Stage {stage!r}")
    return {key: value for key, value in {"lam_transactiontype": transaction, "lam_stage": stage}.items()
            if row.get(key) != value}


def opportunity_process(row):
    kind, transaction = row["lam_opptype"], row["lam_transactiontype"]
    if kind in (520000001, 520000004):
        return "lam_dealprocess", DEAL_STAGES, DEAL_NATIVE[row["lam_dealstatus"]]
    if kind not in (520000000, 520000002):
        return None
    short = transaction in (520000001, 520000005)
    names = [name for name in OPPORTUNITY_STAGES if not short or name not in ("Resourcing", "DTOR", "PTOR")]
    name = ("lam_servicesstrategicprocess" if kind == 520000000 else "lam_servicestransactionprocess") if short else (
        "lam_strategicopportunityprocess" if kind == 520000000 else "lam_transactionopportunityprocess")
    return name, names, OPPORTUNITY_STAGES[row["lam_stage"] - 520000000]


def opportunity_plan(call, row, *, baseline=False, seed_defaults=True):
    if row.get("lam_opptype") not in range(520000000, 520000006) or row.get("statecode") != 0:
        return None
    fields = opportunity_fields(row, baseline=baseline, seed_defaults=seed_defaults)
    spec = opportunity_process({**row, **fields})
    process = None
    if spec:
        name, names, stage = spec
        native = call("GET", f"RetrieveProcessInstances(EntityId={row['opportunityid']},EntityLogicalName='opportunity')",
                      solution=False)["value"]
        current = native[0] if native else {}
        known_stages = {opportunity_gid(p, n) for p in ("lam_strategicopportunityprocess", "lam_transactionopportunityprocess",
                                                       "lam_servicesstrategicprocess", "lam_servicestransactionprocess")
                        for n in OPPORTUNITY_STAGES}
        if not baseline and row["lam_opptype"] in (520000000, 520000002) and current.get("processstageid") not in known_stages | {None}:
            unknown = call("GET", f"processstages({current['processstageid']})?$select=stagename", solution=False)
            if unknown.get("stagename", "").lower() != "qualify":
                raise ValueError(f"{row.get('lam_oppid')}: unrecognized progressed native stage; inspect before repair")
        if current.get("_processid_value") != opportunity_gid(name) or current.get("processstageid") != opportunity_gid(name, stage):
            # Keep genuine later progress during a live repair, but not during an explicitly scoped reset.
            if not baseline and row["lam_opptype"] in (520000000, 520000002):
                current_name = next((n for n in OPPORTUNITY_STAGES
                                     for p in ("lam_strategicopportunityprocess", "lam_transactionopportunityprocess",
                                               "lam_servicesstrategicprocess", "lam_servicestransactionprocess")
                                     if current.get("processstageid") == opportunity_gid(p, n)), None)
                if current_name and OPPORTUNITY_STAGES.index(current_name) > OPPORTUNITY_STAGES.index(stage):
                    stage_value = 520000000 + OPPORTUNITY_STAGES.index(current_name)
                    desired = {**row, "lam_stage": stage_value}
                    desired.update(opportunity_fields(desired, seed_defaults=seed_defaults))
                    fields = {key: desired[key] for key in ("lam_transactiontype", "lam_stage") if desired[key] != row.get(key)}
                    spec = opportunity_process(desired)
                    name, names, stage = spec
            if current.get("_processid_value") != opportunity_gid(name) or current.get("processstageid") != opportunity_gid(name, stage):
                process = {"name": name, "stage": stage, "previousStageId": current.get("processstageid"),
                           "previousProcessId": current.get("_processid_value")}
    if not fields and not process:
        return None
    return {"id": row["opportunityid"], "oppid": row.get("lam_oppid"), "etag": row.get("@odata.etag"),
            "fields": fields, "before": {key: row.get(key) for key in fields}, "process": process}


def opportunity_apply(call, plan):
    oid, process = plan["id"], plan["process"]
    if process:
        es = process["name"] + "es"
        check = call("GET", f"{es}?$select=businessprocessflowinstanceid&$filter=_bpf_opportunityid_value eq {oid}",
                     solution=False)["value"]
        if len(check) > 1:
            raise RuntimeError(f"Multiple {process['name']} instances on {oid}; refusing to choose one")
    if plan["fields"]:
        call("PATCH", f"opportunities({oid})", plan["fields"], solution=False)
    if process:
        name, stage = process["name"], process["stage"]
        names = DEAL_STAGES if name == "lam_dealprocess" else (
            [n for n in OPPORTUNITY_STAGES if n not in ("Resourcing", "DTOR", "PTOR")]
            if name in ("lam_servicesstrategicprocess", "lam_servicestransactionprocess") else OPPORTUNITY_STAGES)
        path = [opportunity_gid(name, n) for n in names[:names.index(stage) + 1]]
        call("POST", "SetProcess", {
            "Target": {"@odata.type": "Microsoft.Dynamics.CRM.opportunity", "opportunityid": oid},
            "NewProcess": {"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": opportunity_gid(name)}}, solution=False)
        es = name + "es"
        rows = call("GET", f"{es}?$select=businessprocessflowinstanceid&$filter=_bpf_opportunityid_value eq {oid}",
                    solution=False)["value"]
        if len(rows) > 1:
            raise RuntimeError(f"Multiple {name} instances on {oid}; refusing to choose one")
        body = {"activestageid@odata.bind": f"/processstages({path[-1]})", "traversedpath": ",".join(path)}
        if rows:
            call("PATCH", f"{es}({rows[0]['businessprocessflowinstanceid']})", body, solution=False)
        else:
            call("POST", es, {**body, "bpf_opportunityid@odata.bind": f"/opportunities({oid})"}, solution=False)
