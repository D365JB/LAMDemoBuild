# Shared rules are embedded by pack_code.py before the service extensions.
_opportunity_previous_dv = dv


def dv(method, path, body=None):
    match = re.fullmatch(r"opportunities(?:\(([0-9a-fA-F-]{36})\))?(?:\?.*)?", path)
    watched = {"lam_opptype", "lam_transactiontype", "lam_opportunitytype", "lam_stage", "lam_dealstatus", "lam_bookedvalue"}
    if not match or method not in ("POST", "PATCH") or not isinstance(body, dict) or not watched.intersection(body):
        return _opportunity_previous_dv(method, path, body)
    row = _opportunity_previous_dv("GET", f"opportunities({match[1]})?$select={STATE_COLUMNS}") if match[1] else {}
    row.update(body)
    fields = opportunity_fields(row, seed_defaults=False)
    result = _opportunity_previous_dv(method, path, {**body, **fields})
    oid = match[1] or result["opportunityid"]
    row.update(fields)
    row.update(opportunityid=oid, statecode=row.get("statecode", 0))

    def call(verb, url, data=None, **kwargs):
        return _opportunity_previous_dv(verb, url, data)

    plan = opportunity_plan(call, row, baseline=True, seed_defaults=False)
    if plan:
        opportunity_apply(call, plan)
    return result
