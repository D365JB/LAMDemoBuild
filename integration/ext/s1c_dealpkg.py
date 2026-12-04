# s1c_dealpkg: dynamic deal packaging from any strategic opportunity (Deal desk, lam_/html/dealdesk.html).
# Runs inside lam_integration's globals after s1b.py (reuses its _s1b_* helpers). Generic: works on any strategic / deal, not only
# the scripted 70001/70012 records.
#
# Deal Desk Agent operations:
#   CreateDeal       (logged on the strategic) new Deal under the strategic; selected transactions validated and joined, terms inherited,
#                    value summed; SAP S/4 GetCost requested so the deal is ready to submit for approval
#   SendDealPackage  (logged on the deal) approved deal only: customer-facing package (all primary quotes, terms, totals; no cost, margin
#                    or committed ship dates) as an HTML document on the deal + email to the customer contact with it attached

DP_FIRST_DEAL = 70013


def _dp_disc(oid):
    q = _s1b_primary_quote(oid)
    lines = _s1b_qlines(q["quoteid"]) if q else []
    return q, lines, max([l.get("lam_discountpct") or 0 for l in lines] or [0])


def dp_create_deal(log_id, log):
    rq, sid = _s1b_req(log), log["_lam_opportunity_value"]
    s = dv("GET", f"opportunities({sid})?$select={S1B_OPP_COLS},_transactioncurrencyid_value")
    if s.get("lam_opptype") != OPPTYPE["Strategic"]:
        _done(log_id, "Deals are created from a strategic opportunity.", failed=True)
        return
    ids = [i for i in (rq.get("transactions") or []) if i]
    if not ids:
        _done(log_id, "Select at least one transactional opportunity for the deal.", failed=True)
        return
    picked, problems = [], []
    for tid in ids:
        t = dv("GET", f"opportunities({tid})?$select={S1B_OPP_COLS},statecode")
        q, lines, disc = _dp_disc(tid)
        why = []
        if t.get("lam_opptype") not in (OPPTYPE["Transaction"], OPPTYPE["VPA"]):
            why.append("not a transactional opportunity")
        if t.get("statecode") != 0:
            why.append("not open")
        if t.get("_customerid_value") != s.get("_customerid_value"):
            why.append("different customer")
        if why:
            problems.append(f"{t.get('lam_oppid')}: {', '.join(why)}")
        else:
            picked.append((t, q, lines, disc))
    if not picked:
        _done(log_id, "No transaction could join the deal: " + "; ".join(problems), failed=True, response={"problems": problems})
        return
    maxdisc = rq.get("discountmax")
    maxdisc = float(maxdisc) if maxdisc not in (None, "") else max(p[3] for p in picked)
    over = [p for p in picked if p[3] > maxdisc + 1e-9]
    for t, q, _, d in over:
        problems.append(f"{t['lam_oppid']}: quote {q and q.get('lam_quoteversionid')} discount {d:g}% is above the deal maximum {maxdisc:g}%")
    picked = [p for p in picked if p not in over]
    if not picked:
        _done(log_id, "No transaction could join the deal: " + "; ".join(problems), failed=True, response={"problems": problems})
        return
    terms = rq.get("paymentterms") or s.get("lam_paymentterms") or "Net 60"
    num = str(_next_free("opportunities", "lam_oppid", DP_FIRST_DEAL))
    value = round(sum(p[0].get("estimatedvalue") or 0 for p in picked), 2)
    name = (rq.get("name") or f"Deal {num} - {fv(s, '_customerid_value') or 'customer'}").strip()
    if not name.startswith(f"Deal {num}"):
        name = f"Deal {num} - {name}"
    body = {"name": name[:300], "lam_oppid": num, "lam_opptype": OPPTYPE["Deal"], "lam_dealstatus": DEAL["Draft"],
            "lam_paymentterms": terms, "lam_discountmax": maxdisc, "estimatedvalue": value, "lam_bookedvalue": 0,
            "lam_parentopportunity@odata.bind": f"/opportunities({sid})",
            "customerid_account@odata.bind": f"/accounts({s['_customerid_value']})",
            "lam_gatestatus": f"Draft deal created from strategic {s.get('lam_oppid')} with {len(picked)} transaction(s). "
                              "Get SAP S/4 cost, then submit for approval."}
    if s.get("_transactioncurrencyid_value"):
        body["transactioncurrencyid@odata.bind"] = f"/transactioncurrencies({s['_transactioncurrencyid_value']})"
    if s.get("_ownerid_value"):
        body["ownerid@odata.bind"] = f"/systemusers({s['_ownerid_value']})"
    try:
        did = dv("POST", "opportunities?$select=opportunityid", body)["opportunityid"]
    except RuntimeError:
        body.pop("ownerid@odata.bind", None)
        did = dv("POST", "opportunities?$select=opportunityid", body)["opportunityid"]
    joined, moved = [], []
    for t, q, _, d in picked:
        prev = t.get("_lam_deal_value")
        if prev:
            pd = dv("GET", f"opportunities({prev})?$select=lam_oppid,estimatedvalue")
            dv("PATCH", f"opportunities({prev})", {"estimatedvalue": max(round((pd.get("estimatedvalue") or 0) - (t.get("estimatedvalue") or 0), 2), 0),
                                                   "lam_gatestatus": f"{t['lam_oppid']} moved to deal {num} on {dt.date.today()}."})
            moved.append(f"{t['lam_oppid']} (from {pd.get('lam_oppid')})")
        dv("PATCH", f"opportunities({t['opportunityid']})", {
            "lam_deal@odata.bind": f"/opportunities({did})", "lam_paymentterms": terms, "lam_discountmax": maxdisc,
            "lam_gatestatus": f"Joined deal {num}: terms inherited ({terms}, max discount {maxdisc:g}%)."})
        joined.append(f"{t['lam_oppid']} {t.get('estimatedvalue') or 0:,.0f}" + (f" (quote {q['lam_quoteversionid']}, discount {d:g}%)" if q else " (no primary quote yet)"))
        if prev:
            rollup_booked(prev)
    _s1b_deal_booked(did)
    cost_log = _s1b_log("SAP S/4HANA", "GetCost", {"lam_opportunity": ("opportunities", did)},
                        state=f"Deal {num} created: getting the standard cost from SAP S/4 for the deal analysis.")
    _s1b_note("opportunity", "opportunities", did, f"Deal {num} created from strategic {s.get('lam_oppid')}",
              "\n".join([f"Transactions ({len(joined)}):", *[f"- {j}" for j in joined],
                         f"Deal value {value:,.0f}; payment terms {terms}; max discount {maxdisc:g}%.",
                         *([f"Moved from another deal: {', '.join(moved)}"] if moved else []),
                         *([f"Not added: {'; '.join(problems)}"] if problems else [])]))
    _done(log_id, f"Deal {num} created with {len(joined)} transaction(s), value {value:,.0f}, {terms}, max discount {maxdisc:g}%."
                  + (f" Not added: {'; '.join(problems)}." if problems else "") + " SAP S/4 cost requested.",
          response={"dealId": did, "deal": num, "value": value, "joined": joined, "moved": moved, "problems": problems, "costLog": cost_log})


def _dp_contact(aid):
    a = dv("GET", f"accounts({aid})?$select=name,lam_incoterms,_primarycontactid_value")
    c = None
    if a.get("_primarycontactid_value"):
        c = dv("GET", f"contacts({a['_primarycontactid_value']})?$select=contactid,fullname,emailaddress1")
    if not c or not c.get("emailaddress1"):
        r = _q(f"contacts?$select=contactid,fullname,emailaddress1&$filter=_parentcustomerid_value eq {aid} and emailaddress1 ne null"
               "&$orderby=fullname&$top=1")
        c = r[0] if r else c
    return a, c


def _dp_h(v):
    return _html.escape(str(v if v is not None else ""))


def dp_send_package(log_id, log):
    did = log["_lam_opportunity_value"]
    d = dv("GET", f"opportunities({did})?$select={S1B_OPP_COLS},lam_approveddealvalue")
    if d.get("lam_dealstatus") != DEAL["Approved"]:
        _done(log_id, f"Deal {d.get('lam_oppid')} is {fv(d, 'lam_dealstatus') or 'not approved'}: only an approved deal can be sent to the customer.",
              failed=True)
        return
    kids = _q(f"opportunities?$select=opportunityid,lam_oppid,name,estimatedvalue,lam_customerrequesteddate,lam_opptype"
              f"&$filter=_lam_deal_value eq {did} and statecode eq 0&$orderby=lam_oppid")
    if not kids:
        _done(log_id, f"Deal {d.get('lam_oppid')} has no open transactions to package.", failed=True)
        return
    a, c = _dp_contact(d["_customerid_value"])
    inco = fv(a, "lam_incoterms") or "EXW"
    today = dt.date.today()
    secs, total, quoted, pending = [], 0.0, [], []
    for k in kids:
        q = _s1b_primary_quote(k["opportunityid"])
        if not q:
            pending.append(k["lam_oppid"])
            secs.append(f"<h3>{_dp_h(k['name'])}</h3><p class='m'>Quotation to follow.</p>")
            continue
        rows, sub = [], 0.0
        for i, l in enumerate(_s1b_qlines(q["quoteid"]), 1):
            p = l.get("productid") or {}
            qty, unit = l.get("quantity") or 1, l.get("lam_finalprice") or l.get("priceperunit") or 0
            sub += qty * unit
            rows.append(f"<tr><td>{i}</td><td>{_dp_h(p.get('productnumber'))}</td><td>{_dp_h(p.get('name'))}</td>"
                        f"<td class='n'>{qty:g}</td><td class='n'>{unit:,.2f}</td><td class='n'>{qty * unit:,.2f}</td></tr>")
        total += sub
        quoted.append(q["lam_quoteversionid"])
        secs.append(f"<h3>{_dp_h(k['name'])}</h3><p class='m'>Quotation {_dp_h(q['lam_quoteversionid'])} &middot; requested delivery "
                    f"{_dp_h(k.get('lam_customerrequesteddate') or 'to be agreed')}</p>"
                    "<table><tr><th>#</th><th>Item</th><th>Description</th><th class='n'>Qty</th><th class='n'>Unit price (USD)</th>"
                    f"<th class='n'>Amount (USD)</th></tr>{''.join(rows)}<tr class='t'><td colspan='5'>Subtotal</td><td class='n'>{sub:,.2f}</td></tr></table>")
    ver = 1 + len(_q(f"annotations?$select=annotationid&$filter=_objectid_value eq {did} and startswith(filename,'Lam-Deal-Package-')"))
    ref = f"{d['lam_oppid']}-v{ver}"
    who = (c or {}).get("fullname") or "Customer"
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Lam Research deal package {ref}</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;color:#1b1f24;max-width:900px;margin:24px auto;padding:0 24px}}
.hd{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #0b5cab;padding-bottom:10px}}
.lg{{font-size:26px;font-weight:700;color:#0b5cab;letter-spacing:.5px}} .m{{color:#5b6570;font-size:13px}}
h2{{margin:22px 0 6px}} h3{{margin:20px 0 2px;font-size:16px}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}} th{{text-align:left;color:#5b6570;border-bottom:1px solid #d6d9dd;padding:5px}}
td{{padding:5px;border-top:1px solid #eef0f2}} .n{{text-align:right;white-space:nowrap}} tr.t td{{font-weight:600;border-top:2px solid #d6d9dd}}
.sum{{display:grid;grid-template-columns:200px 1fr;gap:4px 12px;font-size:14px;background:#f4f7fb;padding:12px 14px;border-radius:8px}}
.gt{{font-size:20px;font-weight:700;text-align:right;margin-top:16px}} .ft{{margin-top:28px;font-size:11px;color:#8a929b}}
@media print{{body{{margin:0}}}}</style></head><body>
<div class="hd"><div><div class="lg">LAM RESEARCH</div><div class="m">Commercial proposal &middot; deal package</div></div>
<div class="m">Reference {_dp_h(ref)}<br>Date {today.isoformat()}<br>Valid until {(today + dt.timedelta(days=30)).isoformat()}</div></div>
<h2>{_dp_h(a.get('name'))}</h2><p class="m">Prepared for {_dp_h(who)}</p>
<div class="sum"><div>Deal</div><div>{_dp_h(d['name'])}</div><div>Included quotations</div><div>{len(quoted)} ({_dp_h(', '.join(quoted) or '-')})</div>
<div>Payment terms</div><div>{_dp_h(d.get('lam_paymentterms') or 'per agreement')}</div><div>Incoterms</div><div>{_dp_h(inco)}</div>
<div>Package total</div><div><b>USD {total:,.2f}</b></div></div>
{''.join(secs)}
<div class="gt">Package total: USD {total:,.2f}</div>
<p class="m">Prices are valid for 30 days and subject to the terms of the governing agreement. Delivery dates are confirmed with the order
acknowledgement. To order, issue one purchase order per quotation referencing its quotation number, or submit it on MyLam.</p>
<div class="ft">Lam Research demo &middot; synthetic data</div></body></html>"""
    fname = f"Lam-Deal-Package-{ref}.html"
    b64 = base64.b64encode(doc.encode("utf-8")).decode("ascii")
    dv("POST", "annotations", {"subject": f"Deal package {ref} sent to {who}", "filename": fname, "mimetype": "text/html", "documentbody": b64,
                               "notetext": f"Customer deal package: {len(quoted)} quotation(s), total USD {total:,.0f}, {d.get('lam_paymentterms')}. "
                                           "Not included: cost, margin, committed ship dates.",
                               f"{_s1b_nav('annotation', 'objectid', 'opportunity')}@odata.bind": f"/opportunities({did})"})
    em = {"subject": f"Lam Research proposal {ref}: {d['name']}", "directioncode": True,
          "description": (f"Dear {_dp_h(who)},<br><br>Please find attached our proposal {ref} for {_dp_h(a.get('name'))}: "
                          f"{len(quoted)} quotation(s) ({_dp_h(', '.join(quoted))}), package total USD {total:,.0f}, payment terms "
                          f"{_dp_h(d.get('lam_paymentterms'))}, Incoterms {_dp_h(inco)}.<br>The proposal is valid until "
                          f"{(today + dt.timedelta(days=30)).isoformat()}. Purchase orders can reference each quotation number or be submitted on MyLam."
                          "<br><br>Kind regards,<br>Lam Research account team"),
          f"{regarding_nav('email', 'opportunity')}@odata.bind": f"/opportunities({did})"}
    if c and c.get("contactid"):
        em["email_activity_parties"] = [{"partyid_contact@odata.bind": f"/contacts({c['contactid']})", "participationtypemask": 2}]
    try:
        eid = dv("POST", "emails?$select=activityid", em)["activityid"]
    except RuntimeError:
        em.pop("email_activity_parties", None)
        eid = dv("POST", "emails?$select=activityid", em)["activityid"]
    try:
        dv("POST", "activitymimeattachments", {"objectid_activitypointer@odata.bind": f"/activitypointers({eid})", "objecttypecode": "email",
                                               "filename": fname, "mimetype": "text/html", "body": b64})
    except RuntimeError:
        logging.exception("dealpkg: email attachment failed")
    try:
        dv("PATCH", f"emails({eid})", {"statecode": 1, "statuscode": 2})
    except RuntimeError:
        pass
    dv("PATCH", f"opportunities({did})", {"lam_gatestatus": f"Deal package {ref} sent to {who} on {today}: {len(quoted)} quotation(s), "
                                                            f"USD {total:,.0f}."[:400]})
    _done(log_id, f"Deal package {ref} sent to {who} ({(c or {}).get('emailaddress1') or 'no email on file'}): {len(quoted)} quotation(s), "
                  f"total USD {total:,.0f}, {d.get('lam_paymentterms')}. Document and email are on the deal Timeline."
                  + (f" Quotation to follow for {', '.join(pending)}." if pending else ""),
          response={"reference": ref, "file": fname, "quotes": quoted, "total": total, "to": (c or {}).get("emailaddress1"),
                    "excludedInternalFields": ["cost", "margin", "committed ship date", "approval route"]})


INTERNAL.update({"dealdesk.createdeal": dp_create_deal, "dealdesk.senddealpackage": dp_send_package})
