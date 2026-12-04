"""Field Service Asset maintenance (preview) for the Kiyo GX fleet on forge.

Creates PM incident types, the "Kiyo GX PM program" template (calendar, RF-hour milestone and consumables sequence),
30 days of Lam EI meter readings per tool (SMU = RF-hours; wafer count carried on each reading's integration id),
applies the template to every Kiyo GX tool and forecasts service events. Intervals and readings are synthetic.

  python provision_maintenance.py [--org URL]            build (rebuilds plans/readings, keeps incident types)
  python provision_maintenance.py --reset                remove plans, readings and the template
Work orders are released only for RELEASE_TOOLS (not the hero tool 21345, which other scenes depend on).
"""
import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fs_maint_api as m  # noqa: E402

TEMPLATE = "Kiyo GX PM program"
PRODUCT = "Kiyo GX"
TOOLS = {"21345": 18.0, "98754": 19.5, "77001": 17.2, "23435": 16.0, "64567": 15.0}  # RF-hours/day (synthetic)
WAFERS_PER_RF_HOUR = 55
RELEASE_TOOLS = {"98754"}
TZ_PACIFIC = 4
LEAD, HORIZON = 14, 120
INCIDENTS = {"Kiyo GX quarterly PM": 480, "Kiyo GX annual PM": 1440, "Kiyo GX chamber wet clean": 360,
             "Kiyo GX edge ring replacement": 120, "Kiyo GX consumables kit swap": 240}
TODAY = dt.date.today()
PROGRAM_START = TODAY  # synthetic: PM program goes live today; rerun the day before the demo to refresh dates


def one(s, path):
    v = m._get_all(s, path)
    return v[0] if v else None


def q(x):
    return x.replace("'", "''")


def incident_type(s, name, minutes):
    r = one(s, f"msdyn_incidenttypes?$select=msdyn_incidenttypeid&$filter=msdyn_name eq '{q(name)}'")
    if r:
        return r["msdyn_incidenttypeid"]
    return m._create(s, "msdyn_incidenttypes", {"msdyn_name": name, "msdyn_estimatedduration": minutes,
                     "msdyn_description": "Synthetic Lam PM task for the demo"})["msdyn_incidenttypeid"]


def tools(s):
    out = []
    for code in TOOLS:
        a = one(s, "msdyn_customerassets?$select=msdyn_customerassetid,msdyn_name,lam_installdate,_msdyn_account_value,"
                   f"_msdyn_product_value&$filter=lam_equipmentid eq '{code}' and statecode eq 0")
        if not a:
            raise SystemExit(f"tool {code} not found")
        out.append(a | {"code": code})
    return out


def reset(s, assets):
    for a in assets:
        for p in m.plans_for_asset(s, a["msdyn_customerassetid"]):
            wos = {o["_msdyn_workorderid_value"] for o in m.occurrences(s, p) if o.get("_msdyn_workorderid_value")}
            m.delete_plan(s, p)
            for w in wos:
                m._delete(s, "msdyn_workorders", w)
            if wos:
                print(f"  reset {a['code']}: PM work orders removed {len(wos)}")
        n = m.delete_smu_readings(s, a["msdyn_customerassetid"])
        print(f"  reset {a['code']}: readings removed {n}")
    for t in m._get_all(s, "msdyn_maintenanceplantemplates?$select=msdyn_maintenanceplantemplateid"
                           f"&$filter=msdyn_name eq '{TEMPLATE}'"):
        m.delete_template(s, t["msdyn_maintenanceplantemplateid"])
        print("  template removed")


def smu_at(a, d):
    days = (d - dt.date.fromisoformat(a["lam_installdate"][:10])).days
    return round(TOOLS[a["code"]] * days + (days % 7) * 0.9, 1)


def readings(a, rate):
    return [(d, smu_at(a, d)) for d in (TODAY - dt.timedelta(days=b) for b in range(30, -1, -3))]


def build(s, assets):
    wot = one(s, "msdyn_workordertypes?$select=msdyn_workordertypeid&$filter=msdyn_name eq 'Preventative Maintenance'") \
        or one(s, "msdyn_workordertypes?$select=msdyn_workordertypeid&$filter=contains(msdyn_name,'Maint')")
    pl = one(s, "pricelevels?$select=pricelevelid&$filter=name eq 'Lam Demo Price List (TWD)'")  # matches account/WO currency
    it = {n: incident_type(s, n, mins) for n, mins in INCIDENTS.items()}
    sv = lambda n, svc: {"name": svc, "incidenttype_id": it[n], "workordertype_id": wot["msdyn_workordertypeid"]}  # noqa: E731
    h = assets[0]
    t = m.create_template(s, TEMPLATE, "Synthetic Lam PM program for Kiyo GX etch tools (demo). SMU = RF-hours from "
                          "Lam EI. Intervals are illustrative.",
                          service_account_id=h["_msdyn_account_value"], price_list_id=pl["pricelevelid"])
    m.add_calendar_schedule(s, t, "Quarterly PM", [sv("Kiyo GX quarterly PM", "Quarterly PM"),
                            sv("Kiyo GX annual PM", "Annual PM")], "monthly", 3, steps=[0, 0, 0, 1],
                            lead_days=LEAD, horizon_days=365)
    m.add_usage_schedule(s, t, "Chamber wet clean every 1,000 RF-hours",
                         sv("Kiyo GX chamber wet clean", "Chamber wet clean"), every_smu=1000,
                         lead_days=LEAD, horizon_days=HORIZON)
    m.add_sequential_schedule(s, t, "Consumables: edge ring x2 then kit",
                              [sv("Kiyo GX edge ring replacement", "Edge ring replacement"),
                               sv("Kiyo GX consumables kit swap", "Consumables kit swap")],
                              [(0, 0), (0, 400), (1, 400)], recurring=True, cycle_smu=400,
                              lead_days=LEAD, horizon_days=HORIZON)
    print(f"  template {t}")
    for a in assets:
        aid, rate = a["msdyn_customerassetid"], TOOLS[a["code"]]
        rows = readings(a, rate)
        m.add_smu_readings(s, aid, rows, "Lam EI RF-hours")
        m._check(s.patch(m._url(s, f"msdyn_maintenanceplantemplates({t})"),
                         json={"msdyn_serviceaccount@odata.bind": f"/accounts({a['_msdyn_account_value']})"}))
        p = m.apply_template(s, aid, t, PROGRAM_START, TZ_PACIFIC, in_service_smu=None,
                             plan_name=f"{a['msdyn_name']} PM plan")
        m.recalc_and_generate(s, p, release_work_orders=False)
        if a["code"] in RELEASE_TOOLS:
            m.generate(s, p, release_work_orders=True)
        occ = m.occurrences(s, p)
        nxt = occ[:6]
        wos = sum(1 for o in occ if o.get("_msdyn_workorderid_value"))
        print(f"  {a['code']}: RF {rows[-1][1]:,.0f} h, plan {p}, {len(occ)} events, {wos} WOs; next: "
              + "; ".join(f"{o['due'][:10]} {ascii(o['msdyn_name'])} [{o['status']}]" for o in nxt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default=m.ORG)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--no-release", action="store_true", help="forecast only; create no work orders")
    a = ap.parse_args()
    if a.no_release:
        RELEASE_TOOLS.clear()
    s = m.session(a.org)
    assets = tools(s)
    reset(s, assets)
    if not a.reset:
        build(s, assets)


if __name__ == "__main__":
    main()
