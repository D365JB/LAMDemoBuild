"""Seed for fix-round package `zzz_fix3` (Scenario 3 PDF gaps). Runs after s3.py in reset step `gaps`; idempotent.

- Strategic services-only opportunity 90007 (Customer 1 APAC, Fab 1): Lam strategic process at Commercial / Negotiate, with the
  Lam stage gates in the description. No equipment lines (services only).
- CID 12360: the Fleet Matching year-1 services opportunity under 90007 (parent link), so a services CID can be shown being
  created from a services-only strategic opportunity.
- CID 12361: a spares forecast services opportunity for the Scenario 1 new customer (Customer 4 Foundry, Singapore fab ship-to).
  Deliberately not linked to S1's strategic 90004, so S1 roll-ups are unchanged.
"""
import sys

M = sys.modules.get("__main__")
if not hasattr(M, "ch"):
    import load_seed as M  # noqa: E402

T = "opportunity"
GATES = ("Lam services strategic process (services only, no equipment lines). Gates: Research - account plan and installed-base "
         "review done; Sizing - 3-year services TAM USD 18M (Fleet Matching on 6 tools, spares forecast); Resourcing - Services BD "
         "and FSE coverage assigned; Qualification - customer sponsor and budget confirmed; DTOR / PTOR - demo and pilot of Fleet "
         "Matching on 23435 passed; Commercial / Negotiate - year-1 CID 12360 quoted; Ramp - contract activation per fab.")
OPPS = [
    {"oppid": "90007", "name": "90007 - Customer 1 Fab 1 services program (Fleet Matching + spares, 3 years)", "account": "100245",
     "opptype": "Strategic", "opportunitytype": "Services", "stage": "Commercial / Negotiate", "value": 18000000, "fab": "FAB-1",
     "shipto": "F1-DOCK2", "forecast": "Upside", "description": GATES},
    {"oppid": "12360", "name": "CID 12360 - Fleet Matching year 1 (from strategic 90007)", "account": "100245", "opptype": "Transaction",
     "txntype": "Services", "opportunitytype": "Services", "value": 6000000, "fab": "FAB-1", "shipto": "F1-DOCK2", "forecast": "Forecast",
     "parent": "90007", "serviceproduct": "SVC-FLEET-MATCH", "contracttype": "Service", "contractstart": "2027-01-01", "months": 12,
     "description": "Services CID created from the services-only strategic opportunity 90007 (no equipment, no sales order)."},
    {"oppid": "12361", "name": "CID 12361 - Spares Forecast Contract (Customer 4 Singapore fab ramp)", "account": "100260",
     "opptype": "Transaction", "txntype": "Services", "opportunitytype": "Services", "value": 1200000, "fab": "C4-FAB-S1",
     "shipto": "C4-FAB-S1", "forecast": "Upside", "serviceproduct": "SVC-SPARES-FCST", "contracttype": "Spares Forecast",
     "contractstart": "2027-07-01", "months": 12,
     "description": "Scenario 1 new customer (Customer 4 Foundry, MDM 100260): spares forecast for the Singapore 40 nm ramp."},
]


def _acct(L, ctx, mdm):
    return ctx["acct"].get(mdm) or L.find("accounts", "accountid", "lam_mdmid", mdm)


def _fab(L, ctx, code):
    return ctx["fab"].get(code) or L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", code)


def _stage(L, ctx, oid, uname, stage):
    from provision_processes import PROCESSES, gid
    names = [s for s, _ in next(p for p in PROCESSES if p["uniquename"] == uname)["stages"]]
    path = [gid(uname, s) for s in names[:names.index(stage) + 1]]
    rid, es = ctx["opp"].get(oid), uname + "es"
    if not rid:
        return
    try:
        L.api.call("POST", "SetProcess", {"Target": {"@odata.type": "Microsoft.Dynamics.CRM.opportunity", "opportunityid": rid},
                                          "NewProcess": {"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": gid(uname)}},
                   solution=False)
        inst = L.find2(es, "businessprocessflowinstanceid", f"_bpf_opportunityid_value eq {rid}")
        body = {"activestageid@odata.bind": f"/processstages({path[-1]})", "traversedpath": ",".join(path)}
        if inst:
            L.api.call("PATCH", f"{es}({inst})", body, solution=False)
        else:
            L.api.call("POST", es, {**body, "bpf_opportunityid@odata.bind": f"/opportunities({rid})"}, solution=False)
        print(f"  {oid} -> {uname} @ {stage}")
    except RuntimeError as e:
        L._failed(f"process {oid}", e)


def load(L, ctx):
    print("zzz_fix3: services-only strategic 90007, CIDs 12360 / 12361")
    for o in OPPS:
        fc = M.FORECAST.get(o["forecast"])
        body = {"name": o["name"], "lam_oppid": o["oppid"], "lam_opptype": M.ch(T, "lam_opptype", o["opptype"]),
                "lam_transactiontype": M.ch(T, "lam_transactiontype", o.get("txntype")),
                "lam_opportunitytype": M.ch(T, "lam_opportunitytype", o["opportunitytype"]),
                "lam_stage": M.ch(T, "lam_stage", o.get("stage")), "estimatedvalue": float(o["value"]),
                "msdyn_forecastcategory": fc, "lam_publishedcategory": M.PUBLISHED.get(fc),
                "lam_contracttype": M.ch(T, "lam_contracttype", o.get("contracttype")),
                "lam_contractstart": o.get("contractstart"), "lam_contractmonths": o.get("months"),
                "lam_newrenewal": M.ch(T, "lam_newrenewal", "New") if o.get("serviceproduct") else None,
                "lam_includesservices": True, "description": o["description"]}
        acct = _acct(L, ctx, o["account"])
        L.bind(body, T, "customerid", "accounts", acct)
        L.bind(body, T, "parentaccountid", "accounts", acct)
        L.bind(body, T, "pricelevelid", "pricelevels", ctx.get("pricelist"))
        L.bind(body, T, "lam_functionallocation", "msdyn_functionallocations", _fab(L, ctx, o["fab"]))
        L.bind(body, T, "lam_shipto", "msdyn_functionallocations", _fab(L, ctx, o["shipto"]))
        L.bind(body, T, "lam_serviceproduct", "products", ctx["prod"].get(o.get("serviceproduct"))
               or L.find("products", "productid", "productnumber", o.get("serviceproduct")))
        ctx["opp"][o["oppid"]] = L.upsert(o["oppid"], T, "opportunities", "opportunityid", "lam_oppid", o["oppid"], body)
    for o in OPPS:
        if o.get("parent") and ctx["opp"].get(o["oppid"]):
            body = {}
            L.bind(body, T, "lam_parentopportunity", "opportunities", ctx["opp"].get(o["parent"]))
            L.soft_patch(f"parent {o['oppid']}", "opportunities", ctx["opp"][o["oppid"]], body)
    _stage(L, ctx, "90007", "lam_strategicopportunityprocess", "Commercial / Negotiate")
    _shipto(L, ctx)


SHIPTO_BY_FAB = {"FAB-1": "F1-DOCK2"}  # Customer 1 Fab 1 ships to dock 2 (partner 300145); other fabs ship to the fab itself


def _shipto(L, ctx):
    """Fill the ship-to on S3 services CIDs that only carry a fab (67891 seeded; 12350-12353 if the demo already created them)."""
    fl = L.api.call("GET", "msdyn_functionallocations?$select=msdyn_functionallocationid,lam_code", solution=False)["value"]
    code = {f["msdyn_functionallocationid"]: f.get("lam_code") for f in fl}
    flt = " or ".join(f"lam_oppid eq '{o}'" for o in ("67891", "12350", "12351", "12352", "12353"))
    for o in L.api.call("GET", "opportunities?$select=opportunityid,lam_oppid,_lam_shipto_value,_lam_functionallocation_value&$filter="
                        + flt, solution=False)["value"]:
        fab = o.get("_lam_functionallocation_value")
        if o.get("_lam_shipto_value") or not fab:
            continue
        ship = _fab(L, ctx, SHIPTO_BY_FAB.get(code.get(fab), "")) if code.get(fab) in SHIPTO_BY_FAB else fab
        body = {}
        L.bind(body, T, "lam_shipto", "msdyn_functionallocations", ship)
        L.soft_patch(f"ship-to {o['lam_oppid']}", "opportunities", o["opportunityid"], body)
