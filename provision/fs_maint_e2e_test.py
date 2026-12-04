import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fs_maint_api as m  # noqa: E402

ACC = "148dee26-88e7-f111-84ea-70a8a5b246f4"
PL = "bf10ab42-88e7-f111-84ea-7ced8d6f7afa"
IT = "f680e994-89e7-f111-84ea-70a8a5b246f4"
WOT = "f380e994-89e7-f111-84ea-70a8a5b246f4"
PROTECTED_ASSET = "acbb99a8-88e7-f111-84ea-70a8a5b246f4"
s = m.session()


def count(es, filt):
    return len(m._get_all(s, f"{es}?$select=createdon&$filter={filt}"))


def counts():
    return {
        "templates": count("msdyn_maintenanceplantemplates", "startswith(msdyn_name,'TEST-ZZ')"),
        "template_schedules": count("msdyn_maintenancetemplateschedules", "startswith(msdyn_name,'TEST-ZZ')"),
        "template_services": count("msdyn_maintenancetemplateservices", "startswith(msdyn_name,'TEST-ZZ')"),
        "assets": count("msdyn_customerassets", "startswith(msdyn_name,'TEST-ZZ')"),
        "plans": count("msdyn_maintenanceplans", "startswith(msdyn_name,'TEST-ZZ')"),
        "plan_schedules": count("msdyn_maintenanceschedules", "startswith(msdyn_name,'TEST-ZZ')"),
        "plan_services": count("msdyn_maintenanceservices", "startswith(msdyn_name,'TEST-ZZ')"),
        "all_occurrences": count("msdyn_maintenanceoccurrences", "createdon ne null"),
        "all_schedule_states": count("msdyn_maintenanceschedulestates", "createdon ne null"),
        "all_template_positions": count("msdyn_maintenancetemplatepositions", "createdon ne null"),
        "all_plan_positions": count("msdyn_maintenanceschedulepositions", "createdon ne null"),
        "all_smu_rows": count("msdyn_assetsmuhistories", "createdon ne null"),
        "workorders_on_test_assets": sum(count("msdyn_workorders", f"_msdyn_customerasset_value eq {a['msdyn_customerassetid']}")
                                         for a in m._get_all(s, "msdyn_customerassets?$select=msdyn_customerassetid&$filter=startswith(msdyn_name,'TEST-ZZ')")),
        "plans_on_21345": len(m.plans_for_asset(s, PROTECTED_ASSET)),
    }


def cleanup():
    for a in m._get_all(s, "msdyn_customerassets?$select=msdyn_customerassetid&$filter=startswith(msdyn_name,'TEST-ZZ')"):
        aid = a["msdyn_customerassetid"]
        for p in m.plans_for_asset(s, aid):
            m.delete_plan(s, p)
        m.delete_smu_readings(s, aid)
        m._delete(s, "msdyn_customerassets", aid)
    for t in m._get_all(s, "msdyn_maintenanceplantemplates?$select=msdyn_maintenanceplantemplateid&$filter=startswith(msdyn_name,'TEST-ZZ')"):
        m.delete_template(s, t["msdyn_maintenanceplantemplateid"])


def run():
    sv = lambda n: {"name": n, "incidenttype_id": IT, "workordertype_id": WOT}  # noqa: E731
    t = m.create_template(s, "TEST-ZZ maint api", "throwaway", service_account_id=ACC, price_list_id=PL)
    r1 = m.add_calendar_schedule(s, t, "TEST-ZZ quarterly", [sv("TEST-ZZ PM-A"), sv("TEST-ZZ PM-B")],
                                 "monthly", 3, steps=[0, 1], lead_days=14, horizon_days=365)
    r2 = m.add_usage_schedule(s, t, "TEST-ZZ every 500 SMU", sv("TEST-ZZ 500 SMU service"), every_smu=500,
                              lead_days=14, horizon_days=365)
    r3 = m.add_sequential_schedule(s, t, "TEST-ZZ sequence", [sv("TEST-ZZ minor"), sv("TEST-ZZ major")],
                                   [(0, 0), (0, 250), (1, 250)], recurring=True, cycle_smu=250,
                                   lead_days=14, horizon_days=365)
    print("schedules created:", [(r["scheduleId"], r["createdCount"]) for r in (r1, r2, r3)])
    aid = m._create(s, "msdyn_customerassets", {"msdyn_name": "TEST-ZZ maint asset",
                                                "msdyn_account@odata.bind": f"/accounts({ACC})"})["msdyn_customerassetid"]
    today = dt.date.today()
    m.add_smu_readings(s, aid, [(today - dt.timedelta(days=15), 1150), (today, 1300)], "TEST-ZZ SMU")
    p = m.apply_template(s, aid, t, today - dt.timedelta(days=30), 4, in_service_smu=1000)
    plan = s.get(s.base + f"/msdyn_maintenanceplans({p})?$select=msdyn_name,msdyn_inservicedate,msdyn_inservicesmu").json()
    print("plan", p, ascii(plan["msdyn_name"]), plan["msdyn_inservicedate"], plan["msdyn_inservicesmu"])
    res = m.recalc_and_generate(s, p, release_work_orders=False)
    g = res["generate"]
    print("smu/day", res.get("recalc", {}).get("SmuPerDay"), "| generate:",
          {k: g[k] for k in ("schedulesProcessed", "positionsEvaluated", "occurrencesCreated")})
    occ = m.occurrences(s, p)
    for o in occ:
        print("  ", o["due"], o["status"], ascii(o["msdyn_name"]),
              o.get("msdyn_forecastduelifetimeusage") or o.get("msdyn_calculatedduelifetimeusage") or "",
              "WO" if o["_msdyn_workorderid_value"] else "")
    print("occurrences:", len(occ), "with due date:", sum(1 for o in occ if o["due"]),
          "Due-now:", sum(1 for o in occ if o["status"] == "Due"))
    print("counts mid-test:", json.dumps(counts()))


if __name__ == "__main__":
    print("counts before:", json.dumps(counts()))
    cleanup()
    if "--cleanup-only" not in sys.argv:
        try:
            run()
        finally:
            cleanup()
    print("counts after cleanup:", json.dumps(counts()))

