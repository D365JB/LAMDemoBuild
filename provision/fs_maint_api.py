"""Programmatic driver for Dynamics 365 Field Service "Asset maintenance (preview)".

Mirrors what the shipped client code does (MaintenanceScheduleManagerControl, MaintenanceTemplateApplyControl,
MaintenancePlan.Library.js):
  * templates are plain msdyn_maintenanceplantemplate rows;
  * schedules/services/positions are written ONLY through msdyn_FSA_SaveMaintenanceScheduleGraph (mutationIntent);
  * "Apply template" = msdyn_FSA_ValidateTemplateSelection + msdyn_FSA_ApplyTemplate (server copies the template graph
    into msdyn_maintenanceschedule/-service/-scheduleposition rows of a new msdyn_maintenanceplan);
  * forecasting = msdyn_FSA_GenerateMaintenanceOccurrences (the plan ribbon "Generate" button).
Every custom API takes one string parameter `Request` (JSON) and returns string `Result` (JSON).

    s = session(org)                      # bearer token via az (AZURE_CONFIG_DIR=~/.azure-forge)
    t = create_template(s, "My template", "desc")
"""
import datetime as _dt
import json
import os
import subprocess
import uuid

import requests

ORG = "https://forge-lam.crm.dynamics.com"

# Option-set values used inside the schedule graph (from the control bundle enums)
MODE_CALENDAR, MODE_MILESTONES, MODE_SEQUENCE = 192350010, 192350011, 192350012
POS_SERVICE, POS_NO_SERVICE = 192350100, 192350101
TRIG_USAGE, TRIG_TIME, TRIG_EARLIEST = 192350060, 192350061, 192350062
MS_ONE_TIME, MS_UNBOUNDED, MS_COUNT = 192350090, 192350091, 192350092      # milestone repeat policy
REP_UNBOUNDED, REP_COUNT, REP_END_DATE = 192350030, 192350031, 192350032   # recurrence / sequence repeat policy
FREQ = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly", "yearly": "Yearly"}
OCC_STATUS = {192350050: "Forecasted", 192350051: "Due", 192350052: "WorkOrderCreated", 192350053: "InProgress",
              192350054: "Completed", 192350055: "Skipped", 192350056: "Canceled"}


class MaintApiError(RuntimeError):
    pass


def session(org=ORG, token=None):
    """requests.Session with bearer auth; .base is the Web API root."""
    if token is None:
        env = dict(os.environ)
        env.setdefault("AZURE_CONFIG_DIR", os.path.expanduser("~/.azure-forge"))
        token = subprocess.check_output(
            f"az account get-access-token --resource {org} --query accessToken -o tsv",
            shell=True, text=True, env=env).strip()
    s = requests.Session()
    s.headers.update({"Authorization": "Bearer " + token, "Accept": "application/json",
                      "Content-Type": "application/json", "OData-Version": "4.0", "OData-MaxVersion": "4.0"})
    s.base = org.rstrip("/") + "/api/data/v9.2"
    return s


# ---------------------------------------------------------------- low-level helpers
def _url(s, path):
    return s.base + "/" + path.lstrip("/")


def _check(r):
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except ValueError:
            msg = r.text
        raise MaintApiError(f"HTTP {r.status_code}: {msg}")
    return r


def call_api(s, name, request):
    """Invoke an msdyn_FSA_* custom API (Request/Result JSON-string contract)."""
    r = _check(s.post(_url(s, name), data=json.dumps({"Request": json.dumps(request)}), timeout=300))
    res = r.json().get("Result") if r.content else None
    return json.loads(res) if res else None


def _create(s, entityset, body):
    r = _check(s.post(_url(s, entityset), data=json.dumps(body), headers={"Prefer": "return=representation"}))
    return r.json()


def _get_all(s, path):
    out, url = [], _url(s, path)
    while url:
        j = _check(s.get(url, headers={"Prefer": "odata.maxpagesize=500"})).json()
        out += j["value"]
        url = j.get("@odata.nextLink")
    return out


def _delete(s, entityset, rid):
    r = s.delete(_url(s, f"{entityset}({rid})"))
    if r.status_code not in (204, 404):
        _check(r)


def _gid():
    return str(uuid.uuid4())


def _day(d):
    return d.isoformat()[:10] if isinstance(d, (_dt.date, _dt.datetime)) else str(d)[:10]


# ---------------------------------------------------------------- templates
def create_template(s, name, description=None, model_product_id=None, service_account_id=None, price_list_id=None,
                    **extra):
    """Plain table insert (the template form has no custom API). A service account is REQUIRED before adding services
    whose work order type has msdyn_serviceaccountrequired=true (save fails with serviceAccountRequiredByWorkOrderType).
    extra = raw column values (e.g. msdyn_istaxable)."""
    body = {"msdyn_name": name}
    if description:
        body["msdyn_description"] = description
    if model_product_id:
        body["msdyn_model@odata.bind"] = f"/products({model_product_id})"
    if service_account_id:
        body["msdyn_serviceaccount@odata.bind"] = f"/accounts({service_account_id})"
    if price_list_id:
        body["msdyn_pricelist@odata.bind"] = f"/pricelevels({price_list_id})"
    body.update(extra)
    return _create(s, "msdyn_maintenanceplantemplates", body)["msdyn_maintenanceplantemplateid"]


def _service_mutations(services, incidenttype_id=None, workordertype_id=None):
    """services: list of dicts {name, incidenttype_id, workordertype_id, description?}. Returns (keys, mutations)."""
    keys, muts = [], []
    for sv in services:
        k = _gid()
        keys.append(k)
        muts.append({"entityType": "service", "clientKey": k, "recordId": k, "operation": "create", "fields": {
            "name": sv["name"],
            "description": sv.get("description"),
            "primaryIncidentTypeId": sv.get("incidenttype_id", incidenttype_id),
            "workOrderTypeId": sv.get("workordertype_id", workordertype_id)}})
    return keys, muts


_POS_NULLS = ("milestoneTriggerCombination", "milestoneDayValue", "milestoneLifetimeUsage", "milestoneRepeatPolicy",
              "milestoneTotalOccurrenceCount", "milestoneRepeatTriggerCombination", "milestoneRepeatDayInterval",
              "milestoneRepeatLifetimeUsageInterval", "sequenceTriggerCombination", "sequenceDayValue",
              "sequenceLifetimeUsage")


def _position(service_key, name, order, **fields):
    k = _gid()
    f = {"serviceClientKey": service_key, "positionKind": POS_SERVICE, "name": name, "positionOrder": order}
    f.update({n: None for n in _POS_NULLS})
    f.update(fields)
    return {"entityType": "position", "clientKey": k, "recordId": k, "operation": "create", "fields": f}


def _schedule(name, mode, lead_days, horizon_days, **fields):
    k = _gid()
    f = {"name": name, "scheduleMode": mode, "workOrderCreationLeadTimeDays": int(lead_days),
         "forecastHorizonDays": None if horizon_days is None else int(horizon_days)}
    f.update(fields)
    return k, {"entityType": "schedule", "clientKey": k, "recordId": k, "operation": "create", "fields": f}


def save_graph(s, parent_type, parent_id, schedule_id, mutations, deletions=(), **request_extra):
    """Save a schedule graph mutation set. parent_type: 'template' | 'plan'. For plan edits that touch existing
    forecasts the editor first calls msdyn_FSA_AnalyzeMaintenanceScheduleChange and may pass
    requestedEffectiveBoundary / expectedAnalysisFingerprint via request_extra; new schedules don't need it."""
    req = {"parentType": parent_type, "parentId": parent_id, "scheduleId": schedule_id,
           "mutationIntent": {"mutations": list(mutations), "deletions": list(deletions)}}
    req.update(request_extra)
    res = call_api(s, "msdyn_FSA_SaveMaintenanceScheduleGraph", req)
    if not res or "success" not in res:
        raise MaintApiError("SaveMaintenanceScheduleGraph failed: " + json.dumps(res))
    return res["success"]


def get_graph(s, parent_type, parent_id, schedule_id):
    return call_api(s, "msdyn_FSA_GetMaintenanceScheduleGraph",
                    {"parentType": parent_type, "parentId": parent_id, "scheduleId": schedule_id})


def get_overview(s, parent_type, parent_id):
    return call_api(s, "msdyn_FSA_GetMaintenanceScheduleOverview", {"parentType": parent_type, "parentId": parent_id})


def add_calendar_schedule(s, template_id, name, services, frequency="monthly", interval=3, steps=None,
                          lead_days=14, horizon_days=365, repeat_count=None, by=None, parent_type="template"):
    """Calendar recurrence. steps = service index per rotation slot (default [0]); one occurrence per slot per
    recurrence tick, rotating. by = extra rule parts, e.g. {'bymonthday': '1'} or {'byday': 'MO'} (weekly)."""
    keys, muts = _service_mutations(services)
    steps = steps or [0]
    rec = {"freq": FREQ[frequency.lower()], "interval": int(interval),
           "repeatPolicy": REP_COUNT if repeat_count else REP_UNBOUNDED}
    if repeat_count:
        rec["repeatCount"] = int(repeat_count) * len(steps)
    if by is None:
        by = {"weekly": {"byday": "MO"}, "monthly": {"bymonthday": "1"},
              "yearly": {"bymonth": "1", "bymonthday": "1"}}.get(frequency.lower(), {})
    rec.update(by)
    sid, smut = _schedule(name, MODE_CALENDAR, lead_days, horizon_days, recurrence=rec)
    pos = [_position(keys[i], services[i]["name"], n) for n, i in enumerate(steps)]
    return save_graph(s, parent_type, template_id, sid, [smut] + muts + pos) | {"scheduleId": sid}


def add_usage_schedule(s, template_id, name, service, every_smu, every_days=None, lead_days=14, horizon_days=365,
                       first_smu=None, first_days=None, parent_type="template"):
    """Asset-life milestone ('total life'), repeating unbounded every `every_smu` lifetime SMU (and/or every_days,
    whichever is earliest). First milestone defaults to the repeat interval."""
    keys, muts = _service_mutations([service])
    trig = TRIG_EARLIEST if every_days else TRIG_USAGE
    pos = _position(keys[0], service["name"], 0,
                    milestoneTriggerCombination=trig,
                    milestoneLifetimeUsage=float(first_smu if first_smu is not None else every_smu),
                    milestoneDayValue=int(first_days or every_days) if every_days else None,
                    milestoneRepeatPolicy=MS_UNBOUNDED,
                    milestoneRepeatTriggerCombination=trig,
                    milestoneRepeatLifetimeUsageInterval=float(every_smu),
                    milestoneRepeatDayInterval=int(every_days) if every_days else None)
    sid, smut = _schedule(name, MODE_MILESTONES, lead_days, horizon_days)
    return save_graph(s, parent_type, template_id, sid, [smut] + muts + [pos]) | {"scheduleId": sid}


def add_sequential_schedule(s, template_id, name, services, positions, recurring=True, cycle_smu=None,
                            lead_days=14, horizon_days=365, stop_cycles=None, parent_type="template"):
    """Maintenance sequence on usage basis. positions = [(service_index, smu_interval_from_previous_step), ...];
    interval of the first step is ignored (it starts the sequence). cycle_smu = usage from last step back to step 1
    (default = last step's interval)."""
    keys, muts = _service_mutations(services)
    pos = []
    for n, (si, smu) in enumerate(positions):
        extra = {} if n == 0 else {"sequenceTriggerCombination": TRIG_USAGE, "sequenceLifetimeUsage": float(smu)}
        pos.append(_position(keys[si], services[si]["name"], n, **extra))
    seq = {"sequenceInitialTriggerCombination": TRIG_TIME, "sequenceInitialDayValue": 0,
           "sequenceInitialLifetimeUsage": None,
           "sequenceRepeatPolicy": (REP_COUNT if stop_cycles else REP_UNBOUNDED) if recurring else REP_COUNT,
           "sequenceRepeatCount": (int(stop_cycles) if stop_cycles else None) if recurring else 1,
           "sequenceCycleTriggerCombination": TRIG_USAGE if recurring else None,
           "sequenceCycleDayValue": None,
           "sequenceCycleLifetimeUsage": float(cycle_smu if cycle_smu is not None else positions[-1][1])
           if recurring else None,
           "sequenceStopDayValue": None, "sequenceStopLifetimeUsage": None}
    sid, smut = _schedule(name, MODE_SEQUENCE, lead_days, horizon_days, **seq)
    return save_graph(s, parent_type, template_id, sid, [smut] + muts + pos) | {"scheduleId": sid}


# ---------------------------------------------------------------- SMU readings
def add_smu_readings(s, asset_id, readings, name_prefix="SMU"):
    """readings: [(date|datetime|'YYYY-MM-DD', total_lifetime_value), ...] -> list of msdyn_assetsmuhistory ids.
    Elastic table (partitionid = asset id); the server rewrites msdyn_name to '<date> - <value>'."""
    ids = []
    for d, v in readings:
        when = d if isinstance(d, str) and "T" in d else _day(d) + "T12:00:00Z"
        body = {"msdyn_name": f"{name_prefix} {_day(d)}", "msdyn_asset@odata.bind": f"/msdyn_customerassets({asset_id})",
                "msdyn_smudate": when, "msdyn_smutotalvalue": float(v), "msdyn_enabled": True}
        ids.append(_create(s, "msdyn_assetsmuhistories", body)["msdyn_assetsmuhistoryid"])
    return ids


# ---------------------------------------------------------------- plans
def apply_template(s, asset_id, template_id, in_service_date, timezone_code, in_service_smu=None, plan_name=None):
    """Exactly what the 'Apply template' control does: ValidateTemplateSelection then ApplyTemplate.
    The plan's in-service SMU is server-owned (derived from SMU history); if in_service_smu is given, an SMU reading
    with that value is recorded on the in-service date first."""
    v = call_api(s, "msdyn_FSA_ValidateTemplateSelection", {"TemplateId": template_id, "AssetId": asset_id})
    if not v.get("IsEligible"):
        raise MaintApiError(f"Template not eligible: {v.get('ReasonCode')} {v.get('UserMessage')}")
    if in_service_smu is not None:
        add_smu_readings(s, asset_id, [(in_service_date, in_service_smu)], "In-service SMU")
    req = {"ClientOperationId": _gid(), "TemplateId": template_id, "AssetId": asset_id,
           "InServiceDate": _day(in_service_date), "MaintenanceTimeZoneCode": int(timezone_code)}
    if plan_name:
        req["PlanName"] = plan_name
    res = call_api(s, "msdyn_FSA_ApplyTemplate", req)
    if not res or not res.get("MaintenancePlanId"):
        raise MaintApiError("ApplyTemplate returned no plan: " + json.dumps(res))
    return res["MaintenancePlanId"]


def generate(s, plan_id, release_work_orders=False, as_of=None):
    """Plan ribbon 'Generate': forecast occurrences. release_work_orders=True also creates work orders for
    occurrences already inside each schedule's work-order lead time (the ribbon passes True)."""
    as_of = as_of or _dt.datetime.now(_dt.timezone.utc)
    return call_api(s, "msdyn_FSA_GenerateMaintenanceOccurrences",
                    {"asOfUtc": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "planId": plan_id,
                     "releaseWorkOrders": bool(release_work_orders)})


def recalc_smu_per_day(s, plan_id):
    return call_api(s, "msdyn_FSA_RecalculateMaintenancePlanSmuPerDay", {"planId": plan_id})


def recalc_and_generate(s, plan_id, release_work_orders=False):
    out = {}
    try:
        out["recalc"] = recalc_smu_per_day(s, plan_id)
    except MaintApiError as e:
        out["recalc_error"] = str(e)
    out["generate"] = generate(s, plan_id, release_work_orders)
    return out


def occurrences(s, plan_id):
    """Occurrences ('service events') of a plan; adds 'due' = the effective due date. Calendar/milestone rows carry
    msdyn_calculatedduedate (+ msdyn_projectedduedate for usage); sequence rows carry msdyn_forecastduedate
    (except the current, already-due step)."""
    rows = _get_all(s, "msdyn_maintenanceoccurrences?$select=msdyn_name,msdyn_forecastduedate,msdyn_calculatedduedate,"
                       "msdyn_projectedduedate,msdyn_overriddenduedate,msdyn_forecastduelifetimeusage,"
                       "msdyn_calculatedduelifetimeusage,msdyn_occurrencestatus,_msdyn_workorderid_value,"
                       "msdyn_cycleordinal,msdyn_selectedpositionorder,_msdyn_maintenancescheduleid_value"
                       f"&$filter=_msdyn_maintenanceplanid_value eq {plan_id}")
    for r in rows:
        r["due"] = (r.get("msdyn_overriddenduedate") or r.get("msdyn_forecastduedate")
                    or r.get("msdyn_calculatedduedate"))
        r["status"] = OCC_STATUS.get(r.get("msdyn_occurrencestatus"))
    return sorted(rows, key=lambda r: r["due"] or "")


# ---------------------------------------------------------------- reset
def _children(s, entityset, idcol, filt):
    return [r[idcol] for r in _get_all(s, f"{entityset}?$select={idcol}&$filter={filt}")]


def delete_plan(s, plan_id):
    """Occurrences can't be deleted directly ('managed by the scheduling service'). Like the schedule editor,
    delete each plan schedule record: the server removes its occurrences/state/services/positions. Then the plan
    (plan->schedule is Restrict)."""
    for sid in _children(s, "msdyn_maintenanceschedules", "msdyn_maintenancescheduleid",
                         f"_msdyn_maintenanceplanid_value eq {plan_id}"):
        _delete(s, "msdyn_maintenanceschedules", sid)
    _delete(s, "msdyn_maintenanceplans", plan_id)


def delete_template(s, template_id):
    """Template schedules/services/positions cascade. Fails (Restrict) while a plan still references the template."""
    _delete(s, "msdyn_maintenanceplantemplates", template_id)


def delete_smu_readings(s, asset_id):
    """msdyn_assetsmuhistory is an elastic table partitioned by asset id: deletes need ?partitionId=<asset>
    (without it Dataverse answers 404 and the row survives, even after the asset itself is deleted)."""
    ids = _children(s, "msdyn_assetsmuhistories", "msdyn_assetsmuhistoryid", f"_msdyn_asset_value eq {asset_id}")
    for x in ids:
        _check(s.delete(_url(s, f"msdyn_assetsmuhistories({x})?partitionId={asset_id}")))
    return len(ids)


def plans_for_asset(s, asset_id):
    return _children(s, "msdyn_maintenanceplans", "msdyn_maintenanceplanid", f"_msdyn_asset_value eq {asset_id}")
