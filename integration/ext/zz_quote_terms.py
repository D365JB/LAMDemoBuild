_quote_terms_previous_process = process


def quote_terms_service_check(quote_id, quote, terms):
    if not quote.get("lam_serviceconfig"):
        return
    config = json.loads(quote["lam_serviceconfig"])
    if not isinstance(config.get("input"), dict):
        raise RuntimeError("The service quote has no valid configuration inputs.")
    if config["input"].get("paymentTerms") != terms:
        config["input"]["paymentTerms"] = terms
        dv("PATCH", f"quotes({quote_id})", {"lam_serviceconfig": json.dumps(config, indent=1),
                                          "lam_icertisresult": None, "lam_quoterelease": S3_QREL["Not released"]})
    elif quote.get("lam_icertisresult"):
        return
    request = BUILDERS["icertis.termscheck"]({"_lam_quote_value": quote_id})
    request["paymentTerms"] = terms
    for log in _q("lam_integrationlogs?$select=lam_request,lam_logstatus"
                  f"&$filter=_lam_quote_value eq {quote_id} and lam_operation eq 'TermsCheck'"
                  "&$orderby=createdon desc&$top=100"):
        if log.get("lam_logstatus") == LOG["Failed"]:
            continue
        if not log.get("lam_request") and log.get("lam_logstatus") in (LOG["Sent"], LOG["Acknowledged"], LOG["Retrying"]):
            return
        if log.get("lam_request") and json.loads(log["lam_request"]) == request:
            return
    new_log("Icertis", "TermsCheck", {"lam_quote": ("quotes", quote_id)}, request=request,
            state=f"Checking the primary service quote's saved payment terms: {terms}.")


@_serialize_deal_action
def quote_terms_changed(quote_id):
    """Re-evaluate approval guardrails from the saved primary quote, not the edit dialog."""
    q = dv("GET", f"quotes({quote_id})?$select=lam_quoteversionid,lam_isprimary,paymenttermscode,_opportunityid_value,statecode,"
                 "lam_serviceconfig,lam_icertisresult")
    if not q.get("lam_isprimary") or q.get("statecode") == 3 or not q.get("paymenttermscode"):
        return {"changed": False, "reason": "Not a current primary quote with payment terms."}
    oid = q.get("_opportunityid_value")
    if not oid:
        raise RuntimeError("The primary quote has no opportunity.")
    owner = dv("GET", f"opportunities({oid})?$select=lam_opptype,_lam_deal_value")
    deal_id = owner.get("_lam_deal_value") or (oid if owner.get("lam_opptype") == OPPTYPE["Deal"] else None)
    if not deal_id:
        return {"changed": False, "reason": "The quote opportunity has no deal."}
    d = dv("GET", f"opportunities({deal_id})?$select=opportunityid,{DEAL_COLS}")
    if d.get("lam_dealstatus") not in (DEAL["Approved"], DEAL["Reopened"]):
        return {"changed": False, "reason": "The deal is not approved or reopened."}
    terms = next((name for name, value in PAYTERMS.items() if value[0] == q["paymenttermscode"]), None)
    terms = terms or fv(q, "paymenttermscode")
    if not terms:
        raise RuntimeError(f"Unknown payment terms on {q.get('lam_quoteversionid')}.")
    if terms == d.get("lam_paymentterms"):
        quote_terms_service_check(quote_id, q, terms)
        return {"changed": False, "reason": "The deal already carries these payment terms."}
    if not d.get("lam_paymentterms"):
        raise RuntimeError("The approved deal has no payment-terms baseline.")
    snap = load_snapshot(d)
    before = deal_inputs(d)
    candidate = dict(d, lam_paymentterms=terms)
    after = deal_inputs(candidate)
    affected = []
    for role in required_roles(candidate, after):
        if "Payment Terms" not in role["inputs"]:
            continue
        prior = (snap["roles"].get(role["role"]) or {}).get("inputs") or before
        if "Payment Terms" in approval_changes(prior, {"Payment Terms": after["Payment Terms"]}):
            affected.append(role["role"])
    reason = (f"Primary quote {q.get('lam_quoteversionid')}: payment terms "
              f"{d['lam_paymentterms']} -> {terms}.")
    patch = {"lam_paymentterms": terms}
    if affected:
        patch.update(lam_dealstatus=DEAL["Reopened"],
                     lam_gatestatus=f"{reason} Reopened; submit for approval ({', '.join(affected)})."[:400])
    dv("PATCH", f"opportunities({deal_id})", patch)
    quote_terms_service_check(quote_id, q, terms)
    return {"changed": True, "deal": d.get("lam_oppid"), "quote": q.get("lam_quoteversionid"),
            "previousTerms": d["lam_paymentterms"], "paymentTerms": terms,
            "reopened": bool(affected), "affectedRoles": affected, "reason": reason}


def dealdesk_quote_terms_changed(log_id, log):
    quote_id = log.get("_lam_quote_value")
    if not quote_id:
        raise RuntimeError("QuoteTermsChanged requires a quote.")
    result = quote_terms_changed(quote_id)
    if result.get("deal"):
        outcome = (result["reason"] + (" Deal reopened; submit for approval. Affected: "
                   + ", ".join(result["affectedRoles"]) if result["reopened"] else " Approval guardrails remain satisfied."))
    else:
        outcome = result["reason"]
    _done(log_id, outcome, result)


def process(message):
    if message.get("entity") == "quote":
        new_log("Deal Desk Agent", "QuoteTermsChanged", {"lam_quote": ("quotes", message["id"])},
                state="Checking the saved primary quote's payment terms against deal approval rules.")
        return
    return _quote_terms_previous_process(message)


INTERNAL["dealdesk.quotetermschanged"] = dealdesk_quote_terms_changed
