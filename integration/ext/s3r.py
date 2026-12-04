# Services portfolio bundle rules (S3-D-06), enforced by the Service Contract Engine as well as the Configure service dialog.
#   BR-Q3: a tool uptime guarantee (SVC-F-UPTIME) requires EI analytics.
#   BR-Q4: on-site consignment in a spares forecast contract requires an active service plan on the account.
# Loaded after ext/s3.py, so these wrap its handlers.

_br_prev_configure = services_configure
_br_prev_spares = services_sparesforecast


def services_configure(log_id, log):
    rq = json.loads(log.get("lam_request") or "{}")
    if "SVC-F-UPTIME" in (rq.get("options") or []) and rq.get("eiTier") == "none":
        _done(log_id, "Bundle rule BR-Q3: the tool uptime guarantee requires EI analytics. Add EI analytics or remove the uptime guarantee.",
              failed=True)
        return
    _br_prev_configure(log_id, log)


def _br_active_plans(aid):
    return [g for g in _agreements(aid) if g.get("msdyn_systemstatus") == AGR_STATUS["Active"]
            and g.get("lam_contracttype") != AGR_TYPE["Default"]]


def services_sparesforecast(log_id, log):
    blocked = False
    try:
        rq = json.loads(log.get("lam_request") or "{}")
        aid = dv("GET", f"quotes({log['_lam_quote_value']})?$select=_customerid_value").get("_customerid_value")
        plans = _br_active_plans(aid) if aid else []
        if plans:
            rq["servicePlan"] = plans[0].get("lam_contractnumber") or plans[0].get("msdyn_name")
        else:
            blocked = True
            rq["consignmentMinQty"] = 10 ** 9
            rq["consignmentBlocked"] = "BR-Q4: no active service plan"
        log = dict(log, lam_request=json.dumps(rq))
    except Exception:
        logging.exception("BR-Q4 service plan check failed")
    _br_prev_spares(log_id, log)
    if blocked:
        try:
            st = dv("GET", f"lam_integrationlogs({log_id})?$select=lam_businessstate").get("lam_businessstate") or ""
            dv("PATCH", f"lam_integrationlogs({log_id})", {"lam_businessstate": ("Bundle rule BR-Q4: no active service plan, so on-site consignment is off. " + st)[:400]})
        except Exception:
            logging.exception("BR-Q4 note failed")


INTERNAL.update({"services.configure": services_configure, "services.sparesforecast": services_sparesforecast})
