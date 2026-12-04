# s1a: Scenario 1 sales gaps (POC gap package s1a).
# Runs inside lam_integration's globals (exec'd by infra/pack_code.py). Wraps the MDM activation result handler: when a
# Prospect becomes Active, customer quotes whose release was held for the customer status (lam_releasehold '... until MDM ...',
# set by lam_/html/gap_s1a.html; other packages' holds are left alone) are released, a note is written on each
# quote and the quote owner gets a task (S1-UC1.2-E05/E06).

_s1a_prev_activate = APPLY.get("mdm.activatecustomer")


def _s1a_release_held_quotes(customer_id):
    acct = _q(f"accounts?$select=accountid,name&$filter=lam_mdmid eq '{_s(customer_id)}'&$top=1")
    if not acct:
        return ""
    aid = acct[0]["accountid"]
    held = _q(f"quotes?$select=quoteid,name,lam_quoteversionid,_ownerid_value&$filter=_customerid_value eq {aid} and contains(lam_releasehold,'until MDM')")
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    for q in held:
        dv("PATCH", f"quotes({q['quoteid']})", {"lam_releasehold": None, "lam_releaseddate": today})
        dv("POST", "annotations", {"subject": "Quote released to customer (MDM activation)",
                                   "notetext": f"{acct[0]['name']} ({customer_id}) is Active in MDM; the held release of "
                                               f"{q.get('lam_quoteversionid')} went out automatically on {today}.",
                                   "objectid_quote@odata.bind": f"/quotes({q['quoteid']})"})
        task = {"subject": f"Quote {q.get('lam_quoteversionid')} released: {acct[0]['name']} is now Active",
                "description": "The customer was activated in MDM, so the quote release that was held for a Prospect customer has gone out.",
                "regardingobjectid_quote@odata.bind": f"/quotes({q['quoteid']})"}
        if q.get("_ownerid_value"):
            task["ownerid@odata.bind"] = f"/systemusers({q['_ownerid_value']})"
        try:
            dv("POST", "tasks", task)
        except Exception:
            task.pop("ownerid@odata.bind", None)
            dv("POST", "tasks", task)
    if not held:
        return ""
    return f" Released {len(held)} held quote(s) to the customer: " + ", ".join(q.get("lam_quoteversionid") or q["name"] for q in held) + "."


def _s1a_apply_activate(log, req, res):
    out = _s1a_prev_activate(log, req, res)
    if res.get("status") == "ACTIVE":
        try:
            out = (out or "") + _s1a_release_held_quotes(res.get("customerId"))
        except Exception as e:
            logging.exception("s1a: held quote release failed")
            out = (out or "") + f" (Held quote release failed: {e})"
    return out


if _s1a_prev_activate:
    APPLY.update({"mdm.activatecustomer": _s1a_apply_activate})
