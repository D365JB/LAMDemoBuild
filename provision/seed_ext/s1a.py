"""s1a seed (Scenario 1 sales gaps). Runs in reset step "gaps" after every other step, so ctx is primed. Idempotent; also the
demo reset for what the s1a scenes (1.7-1.9) and the Scene 1.6a insert create live. IDs do not overlap s1b (90002/90004/23457/23458/23471).

- 90001  per the workbook the strategic opportunity for every S1 and S2 transaction: 23460-23464 and VPA-5001 stay (are put back)
         under it. Its stored booked value is re-synced to the sum of its booked transaction/VPA children.
- 90006  synthetic second strategic opportunity for Customer 1, starts Tools-only at Qualification.
         Holds dedicated stage-gate transaction 23488, independently of the 90008 services demonstration.
- legacy strategic 90005 (retired) is deleted if present; any children go back to 90001 first.
- 23477  Tool B: first-of-kind configuration at Fab 2 (s1b's FAB-2) for a second buyer (synthetic C-5005), under 90008. Its quote
         400160_v1, the non-standard request NSR-3102 and the PLM target price are created live in Scene 1.8.
- 19876 / 400100_v1  the prior sale the Tool A target price comes from (synthetic).
- 400161_v1  ONE quote with the tool line and its service lines, each line linked to its transaction and covered tool.
- 400162_v1  Customer 4 (Prospect) customer quote on FID 23470 whose release is held until MDM activation.
- 23459  services transaction created live in Scene 1.9 (deleted on reset).
"""

import json
import math

PROC_STRAT, PROC_TXN = "lam_strategicopportunityprocess", "lam_transactionopportunityprocess"
STRATEGIC, TRANSACTION = 520000000, 520000002
STAGE = {"Research": 520000000, "Sizing": 520000001, "Resourcing": 520000002, "Qualification": 520000003, "DTOR": 520000004,
         "PTOR": 520000005, "Commercial / Negotiate": 520000006, "Ramp": 520000007}
OTYPE = {"Tools": 520000000, "Services": 520000001, "Tools and Services": 520000002}
VERSION = {"Configured": 520000000, "Customer": 520000001, "Accepted": 520000002}
MOVED = ["23460", "23461", "23462", "23464", "VPA-5001"]


def _opp(L, ctx, oid, body, parent=None, deal=None, fab=None, buyer=None, account="100245"):
    t = "opportunity"
    L.bind(body, t, "customerid", "accounts", ctx["acct"].get(account))
    L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(account))
    L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
    L.bind(body, t, "lam_functionallocation", "msdyn_functionallocations", ctx["fab"].get(fab))
    L.bind(body, t, "parentcontactid", "contacts", ctx["contact"].get(buyer))
    L.bind(body, t, "lam_parentopportunity", "opportunities", ctx["opp"].get(parent))
    L.bind(body, t, "lam_deal", "opportunities", ctx["opp"].get(deal))
    ctx["opp"][oid] = L.upsert(oid, t, "opportunities", "opportunityid", "lam_oppid", oid, body)
    return ctx["opp"][oid]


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


def _quote(L, ctx, vid, number, oid, account, vtype, lines, extra=None):
    body = {"name": f"Quote {vid}", "lam_quoteversionid": vid, "lam_versiontype": VERSION[vtype], "lam_isprimary": False, **(extra or {})}
    L.bind(body, "quote", "customerid", "accounts", ctx["acct"].get(account))
    L.bind(body, "quote", "opportunityid", "opportunities", ctx["opp"].get(oid))
    L.bind(body, "quote", "pricelevelid", "pricelevels", ctx.get("pricelist"))
    qid = L.upsert(vid, "quote", "quotes", "quoteid", "lam_quoteversionid", vid, body, create_only={"quotenumber": number})
    ctx["quote"][vid] = qid
    if not qid:
        return None
    keep = set()
    for ln in lines:
        n, sku = ln.pop("line"), ln.pop("sku")
        lopp, covers = ln.pop("opp", None), ln.pop("covers", None)
        pid = ctx["prod"].get(sku) or L.find("products", "productid", "productnumber", sku)
        b = {"lineitemnumber": n, "quantity": 1.0, "ispriceoverridden": True, **ln,
             "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({pid})", "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        L.bind(b, "quotedetail", "lam_lineopportunity", "opportunities", ctx["opp"].get(lopp))
        if covers:
            L.bind(b, "quotedetail", "lam_coveredquoteline", "quotedetails", ctx["qline"].get((vid, str(covers))))
        ctx["qline"][(vid, str(n))] = L.upsert_where(f"quote line {vid}/{n}", "quotedetails", "quotedetailid",
                                                    f"_quoteid_value eq {qid} and lineitemnumber eq {n}", b)
        keep.add(n)
    for ln in L.q(f"quotedetails?$select=quotedetailid,lineitemnumber&$filter=_quoteid_value eq {qid}"):
        if ln.get("lineitemnumber") not in keep:
            L.api.call("DELETE", f"quotedetails({ln['quotedetailid']})", solution=False)
    return qid


def reset_combined_proposal(L, ctx):
    rid = ctx["opp"].get("70001")
    if rid:
        L.soft_patch("reset PR-7001 saved quote versions", "opportunities", rid, {
            "lam_proposalid": "PR-7001", "lam_proposalround": 2,
            "lam_proposalquotes": "Quote 400123_v3; Quote 400124_v2",
            "lam_proposalreleased": None,
        })


def reset_stage_gate_transaction(L, ctx):
    """Keep the stage-gate example independent of the Tool B/services transaction."""
    for group, key in (("opp", "90006"), ("acct", "100245"), ("fab", "FAB-2"), ("contact", "C-5005")):
        if not ctx.get(group, {}).get(key):
            raise RuntimeError(f"Cannot restore stage-gate transaction 23488: missing {group} {key}")
    rid = _opp(L, ctx, "23488", {
        "name": "FID 23488 - Customer 1 Fab 2 stage-gate demonstration (synthetic)",
        "lam_oppid": "23488", "lam_opptype": TRANSACTION, "lam_transactiontype": 520000000,
        "lam_opportunitytype": OTYPE["Tools"], "lam_stage": STAGE["Sizing"],
        "estimatedvalue": 11800000, "lam_bookedvalue": 0,
        "lam_targetconfiguration": "Kiyo GX, L6, 6 PMs",
        "description": "Dedicated transaction under strategic opportunity 90006 for Scene 1.1b. "
                       "No quote, deal or booking is pre-created. Tool B FID 23477 and its recommended services remain under 90008.",
    }, parent="90006", fab="FAB-2", buyer="C-5005")
    if not rid:
        raise RuntimeError("Failed to restore stage-gate transaction 23488")
    L.api.call("PATCH", f"opportunities({rid})",
               {"lam_gatestatus": None, "lam_deal@odata.bind": None}, solution=False)
    return rid


def reset_first_kind(L, ctx):
    """Leave Tool B's quote and NSR to be created during Scene 1.1d."""
    rid = ctx.get("opp", {}).get("23477")
    if not rid:
        raise RuntimeError("Cannot reset Scene 1.1d: missing opportunity 23477")
    quotes = L.q("quotes?$select=quoteid,_opportunityid_value&$filter=lam_quoteversionid eq '400160_v1'")
    requests = L.q("incidents?$select=incidentid,_lam_opportunity_value&$filter=lam_caseid eq 'NSR-3102'")
    if any(row.get("_opportunityid_value") != rid for row in quotes) or any(
            row.get("_lam_opportunity_value") != rid for row in requests):
        raise RuntimeError("Scene 1.1d quote or NSR belongs to another opportunity; no records were reset")
    for row in L.q("opportunities?$select=opportunityid,lam_proposalquotes&$filter=contains(lam_proposalquotes,'400160_v1')"):
        parts = [part.strip() for part in (row.get("lam_proposalquotes") or "").split(";") if part.strip()]
        keep = [part for part in parts if (part[6:] if part[:6].lower() == "quote " else part).lower() != "400160_v1"]
        if keep != parts:
            L.api.call("PATCH", f"opportunities({row['opportunityid']})",
                       {"lam_proposalquotes": "; ".join(keep), "lam_proposalreleased": None}, solution=False)
    for row in requests:
        L.api.call("DELETE", f"incidents({row['incidentid']})", solution=False)
    for row in quotes:
        for log in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_quote_value eq {row['quoteid']}"
                       " and lam_system eq 520000004 and lam_operation eq 'TermsCheck'"):
            L.api.call("DELETE", f"lam_integrationlogs({log['lam_integrationlogid']})", solution=False)
        L.api.call("DELETE", f"quotes({row['quoteid']})", solution=False)
    ctx.get("quote", {}).pop("400160_v1", None)
    for key in list(ctx.get("qline", {})):
        if key[0] == "400160_v1":
            del ctx["qline"][key]
    if L.q("quotes?$select=quoteid&$filter=lam_quoteversionid eq '400160_v1'") or L.q(
            "incidents?$select=incidentid&$filter=lam_caseid eq 'NSR-3102'"):
        raise RuntimeError("Scene 1.1d reset did not remove the quote and NSR")
    print("  Scene 1.1d ready: raise NSR-3102, then create quote 400160_v1 live")


def reset_one_quote_terms(L, ctx):
    """Queue an actual quote-scoped Icertis call, never seed a successful response."""
    qid = ctx.get("quote", {}).get("400161_v1")
    if not qid:
        raise RuntimeError("Cannot check quoted-service terms: 400161_v1 is missing")
    quotes = L.q(f"quotes?$select=quoteid,lam_quoteversionid,paymenttermscode,_customerid_value&$filter=quoteid eq {qid}")
    if len(quotes) != 1 or quotes[0]["lam_quoteversionid"] != "400161_v1":
        raise RuntimeError("Cannot check quoted-service terms: quote is missing or ambiguous")
    quote = quotes[0]
    lines = L.q(f"quotedetails?$select=quotedetailid,lineitemnumber,quantity,priceperunit,lam_finalprice,"
                f"_lam_lineopportunity_value,_lam_coveredquoteline_value,lam_coveredtool,lam_servicelevel,lam_contractpriceterms"
                f"&$filter=_quoteid_value eq {qid}&$orderby=lineitemnumber")
    services = [line for line in lines if line.get("_lam_coveredquoteline_value")]
    if not services or any(line["_lam_coveredquoteline_value"] not in {row["quotedetailid"] for row in lines} for line in services):
        raise RuntimeError("Cannot check quoted-service terms: service coverage is missing")
    payment = quote.get("paymenttermscode")
    if payment is None:
        accounts = L.q(f"accounts?$select=paymenttermscode&$filter=accountid eq {quote.get('_customerid_value')}")
        if len(accounts) != 1:
            raise RuntimeError("Cannot check quoted-service terms: customer is missing or ambiguous")
        payment = accounts[0].get("paymenttermscode")
    terms = {1: "Net 30", 2: "2% 10, Net 30", 3: "Net 45", 4: "Net 60", 520000000: "Net 90"}
    if payment not in terms:
        raise RuntimeError("Cannot check quoted-service terms: record valid payment terms")
    details = []
    for line in services:
        price = line.get("lam_finalprice") if line.get("lam_finalprice") is not None else line.get("priceperunit")
        if (not isinstance(price, (int, float)) or not math.isfinite(price)
                or not isinstance(line.get("quantity"), (int, float)) or not math.isfinite(line["quantity"])):
            raise RuntimeError("Cannot check quoted-service terms: a service line has no valid price or quantity")
        details.append({"lineId": line["quotedetailid"], "lineNumber": line["lineitemnumber"],
                        "lineOpportunity": line.get("_lam_lineopportunity_value"), "coveredQuoteLine": line["_lam_coveredquoteline_value"],
                        "quantity": line["quantity"], "finalPrice": price, "serviceLevel": line.get("lam_servicelevel") or None,
                        "terms": line.get("lam_contractpriceterms") or None})
    request = {"quote": quote["lam_quoteversionid"], "contractType": "Service (Fixed Price)", "paymentTerms": terms[payment],
               "clauses": [], "value": sum(line["quantity"] * line["finalPrice"] for line in details),
               "tools": list(dict.fromkeys(line["lam_coveredtool"] for line in services if line.get("lam_coveredtool"))),
               "serviceLines": details}
    for log in L.q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request,lam_logstatus&$filter=_lam_quote_value eq {qid}"
                   " and lam_system eq 520000004 and lam_operation eq 'TermsCheck'"):
        if log.get("lam_request") and json.loads(log["lam_request"]) == request and log["lam_logstatus"] != 520000002:
            return log["lam_integrationlogid"]
    result = L.api.call("POST", "lam_integrationlogs", {
        "lam_name": "Icertis TermsCheck - quoted services 400161_v1", "lam_system": 520000004,
        "lam_operation": "TermsCheck", "lam_direction": 520000000, "lam_logstatus": 520000000, "lam_retrycount": 0,
        "lam_request": json.dumps(request),
        "lam_businessstate": "Check the actual quoted service lines and payment terms; no contract assembly, signature or activation.",
        "lam_quote@odata.bind": f"/quotes({qid})",
    }, prefer=True, solution=False)
    if not result or not result.get("lam_integrationlogid"):
        raise RuntimeError("Icertis quoted-service terms request was not created")
    return result["lam_integrationlogid"]


def load(L, ctx):
    api = L.api
    print("s1a: second buyer C-5005 (synthetic); Fab 2 is s1b's FAB-2")
    c = {"firstname": "Wei", "lastname": "Chen (synthetic)", "salutation": "Mr.", "emailaddress1": "wei.chen@customer.example", "jobtitle": "Buyer",
         "lam_contactid": "C-5005", "lam_language": "English", "lam_authorizedsites": "Fab 2"}
    L.bind(c, "contact", "parentcustomerid", "accounts", ctx["acct"].get("100245"))
    ctx["contact"]["C-5005"] = L.upsert("contact C-5005", "contact", "contacts", "contactid", "lam_contactid", "C-5005", c)
    if not ctx["fab"].get("FAB-2"):
        ctx["fab"]["FAB-2"] = L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", "FAB-2")

    print("s1a: workbook transactions stay under strategic 90001")
    for oid in MOVED:
        b = {}
        L.bind(b, "opportunity", "lam_parentopportunity", "opportunities", ctx["opp"].get("90001"))
        L.soft_patch(f"parent {oid} -> 90001", "opportunities", ctx["opp"].get(oid), b)
    for old in L.q("opportunities?$select=opportunityid&$filter=lam_oppid eq '90005'"):  # retired legacy strategic
        rid = old["opportunityid"]
        for k in L.q(f"opportunities?$select=opportunityid,lam_oppid&$filter=_lam_parentopportunity_value eq {rid}"):
            b = {}
            L.bind(b, "opportunity", "lam_parentopportunity", "opportunities", ctx["opp"].get("90001"))
            L.soft_patch(f"{k['lam_oppid']} parent 90005 -> 90001", "opportunities", k["opportunityid"], b)
        for es, key in (("lam_toolrequirements", "lam_toolrequirementid"), ("lam_integrationlogs", "lam_integrationlogid")):
            for r in L.q(f"{es}?$select={key}&$filter=_lam_opportunity_value eq {rid}"):
                api.call("DELETE", f"{es}({r[key]})", solution=False)
        for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {rid}"):
            api.call("DELETE", f"tasks({tk['activityid']})", solution=False)
        try:
            api.call("DELETE", f"opportunities({rid})", solution=False)
            print("  deleted legacy strategic 90005")
        except RuntimeError as e:
            L._failed("delete 90005", e)
    ctx["opp"].pop("90005", None)
    print("s1a: strategic 90006 - Tool B pursuit (stage gates)")
    _opp(L, ctx, "90006", {"name": "90006 - Customer 1 Fab 2 Tool B pursuit (synthetic)", "lam_oppid": "90006",
                           "lam_opptype": STRATEGIC, "lam_opportunitytype": OTYPE["Tools"], "lam_stage": STAGE["Qualification"],
                           "estimatedvalue": 11800000, "lam_node": "130 nm", "lam_application": "Conductor etch",
                           "description": "Second strategic opportunity for Customer 1 (POC gaps S1-5.1 / UC1.1 stage gates, UC1.2 reclassification). "
                                          "Starts Tools-only; dedicated transaction FID 23488 supports the stage-gate story independently of 90008."},
         fab="FAB-2" if ctx["fab"].get("FAB-2") else "FAB-1", buyer="C-5005")
    L.soft_patch("reset 90006", "opportunities", ctx["opp"]["90006"],
                 {"lam_bookedvalue": 0, "lam_gatestatus": None, "lam_opportunitytype": OTYPE["Tools"], "lam_stage": STAGE["Qualification"]})
    reset_stage_gate_transaction(L, ctx)

    print("s1a: dedicated recommended-services opportunity 90008")
    _opp(L, ctx, "90008", {"name": "90008 - Customer 1 Fab 2 recommended services", "lam_oppid": "90008",
                           "lam_opptype": STRATEGIC, "lam_opportunitytype": OTYPE["Tools"], "lam_stage": STAGE["Qualification"],
                           "estimatedvalue": 11800000, "lam_node": "130 nm", "lam_application": "Conductor etch",
                           "description": "Dedicated opportunity for first-of-kind Tool B FID 23477 ($11.8M); adding recommended services CID 23459 ($450K) raises the total to $12.25M."},
         fab="FAB-2" if ctx["fab"].get("FAB-2") else "FAB-1", buyer="C-5005")
    L.soft_patch("reset 90008", "opportunities", ctx["opp"]["90008"],
                 {"lam_bookedvalue": 0, "lam_gatestatus": None, "lam_opportunitytype": OTYPE["Tools"], "lam_stage": STAGE["Qualification"]})
    james = L.q("systemusers?$select=systemuserid&$filter=domainname eq 'jbowen@HSOUSCloud.com'")
    if james:
        L.soft_patch("owner 90008 James Bowen", "opportunities", ctx["opp"]["90008"],
                     {"ownerid@odata.bind": f"/systemusers({james[0]['systemuserid']})"})

    print("s1a: first-of-kind Tool B 23477")
    _opp(L, ctx, "23477", {"name": "(synthetic ID) FID 23477 - Tool B Kiyo GX, First of Kind configuration (Fab 2)", "lam_oppid": "23477",
                           "lam_opptype": TRANSACTION, "lam_transactiontype": 520000000, "lam_opportunitytype": OTYPE["Tools"],
                           "lam_stage": STAGE["Sizing"], "estimatedvalue": 11800000, "lam_targetconfiguration": "Kiyo GX, L6, 6 PMs",
                           "description": "Tool B first-of-kind configuration for Scene 1.1d: the product line manager sets the target price with Business Development. Also reused by the recommended-services demonstration under opportunity 90008."},
         parent="90008", fab="FAB-2" if ctx["fab"].get("FAB-2") else "FAB-1", buyer="C-5005")
    L.soft_patch("reset 23477", "opportunities", ctx["opp"]["23477"], {"lam_gatestatus": None, "lam_bookedvalue": 0})
    print("s1a: prior sale 19876 / 400100_v1 (Tool A target-price source)")
    _opp(L, ctx, "19876", {"name": "(synthetic ID) FID 19876 - Kiyo GX, L6, 6 PMs (prior sale, 2025)", "lam_oppid": "19876",
                           "lam_opptype": TRANSACTION, "lam_transactiontype": 520000000, "lam_opportunitytype": OTYPE["Tools"],
                           "lam_stage": STAGE["Ramp"], "estimatedvalue": 9900000, "lam_bookedvalue": 9900000}, fab="FAB-1", buyer="C-5001")
    _quote(L, ctx, "400100_v1", "400100", "19876", "100245", "Accepted",
           [{"line": 1, "sku": "CFG-KGX-L6-6PM", "priceperunit": 9900000, "lam_listprice": 12500000, "lam_finalprice": 9900000,
             "lam_offeredprice": 9900000, "lam_toolconfiguration": "Kiyo GX, L6, 6 PMs", "opp": "19876"}],
           {"lam_configuration": "Kiyo GX, L6, 6 PMs", "lam_approvedby": "Financial ADM", "lam_approveddate": "2025-06-12",
            "lam_releaseddate": "2025-06-12", "description": "(synthetic) Prior accepted sale of the same configuration to Customer 1."})
    src = "Last accepted price for the same customer and configuration: quote 400100_v1 (FID 19876, 2025) at $9,900,000"
    for v in ("400123_v2", "400123_v3"):
        L.soft_patch(f"target source {v}", "quotedetails", ctx["qline"].get((v, "1")) or L.find2(
            "quotedetails", "quotedetailid", f"_quoteid_value eq {ctx['quote'].get(v)} and lineitemnumber eq 1"), {"lam_targetpricesource": src})

    print("s1a: quote lines -> transactional opportunity")
    for v, oid in (("400123_v1", "23456"), ("400123_v2", "23456"), ("400123_v3", "23456"), ("400124_v1", "12345"), ("400124_v2", "12345"),
                   ("400130_v1", "23470")):
        if ctx["quote"].get(v) and ctx["opp"].get(oid):
            for ln in L.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {ctx['quote'][v]}"):
                b = {}
                L.bind(b, "quotedetail", "lam_lineopportunity", "opportunities", ctx["opp"][oid])
                L.soft_patch(f"line opp {v}", "quotedetails", ln["quotedetailid"], b)

    print("s1a: Prospect quote 400130_v1 remains Customer, not Accepted")
    q130 = ctx["quote"].get("400130_v1")
    if q130:
        L.soft_patch("reset 400130 to Customer", "quotes", q130,
                     {"lam_versiontype": VERSION["Customer"], "lam_isprimary": True,
                      "lam_releaseddate": None, "lam_quoteapproval": None, "lam_releasehold": None,
                      "lam_changesfromprevious": None})

    print("s1a: services txn 12345 covers tool txn 23456")
    b = {}
    L.bind(b, "opportunity", "lam_coveredtoolopp", "opportunities", ctx["opp"].get("23456"))
    L.soft_patch("12345 covers 23456", "opportunities", ctx["opp"].get("12345"), b)

    print("s1a: ONE quote 400161_v1 - tool + service lines")
    for old in L.q("quotes?$select=quoteid,lam_quoteversionid&$filter=startswith(lam_quoteversionid,'400161_v') and lam_quoteversionid ne '400161_v1'"):
        try:
            api.call("DELETE", f"quotes({old['quoteid']})", solution=False)
            print(f"  deleted live-created {old['lam_quoteversionid']}")
        except RuntimeError as e:
            print(f"  warn {old['lam_quoteversionid']}: {str(e)[:120]}")
    tool = "Kiyo GX, L6, 6 PMs - FID 23456 (Fab 1)"
    _quote(L, ctx, "400161_v1", "400161", "23456", "100245", "Customer",
           [{"line": 1, "sku": "CFG-KGX-L6-6PM", "priceperunit": 10000000, "lam_listprice": 12500000, "lam_targetprice": 9900000,
             "lam_offeredprice": 10000000, "lam_finalprice": 10000000, "lam_toolconfiguration": "Kiyo GX, L6, 6 PMs", "opp": "23456",
             "description": "Tool line"},
            {"line": 2, "sku": "SVC-SPARES-FCST", "priceperunit": 10000000, "lam_listprice": 10000000, "lam_finalprice": 10000000,
             "lam_coveredtool": tool, "opp": "12345", "covers": 1, "description": "Service line (attached at point of sale)"},
            {"line": 3, "sku": "SVC-F-UPTIME", "priceperunit": 30000, "lam_listprice": 30000, "lam_finalprice": 30000,
             "lam_coveredtool": tool, "opp": "12345", "covers": 1,
             "description": "Recommended service offering for this configuration (Tool uptime >90%, 12 months)"}],
           {"lam_configuration": "Kiyo GX, L6, 6 PMs", "lam_changesfromprevious": None,
            "description": "One quote for the package: tool line (FID 23456) and service lines (CID 12345), each linked to its transaction."})
    L.soft_patch("reset 400161 changes", "quotes", ctx["quote"].get("400161_v1"), {"lam_changesfromprevious": None, "lam_quoteapproval": None})
    reset_one_quote_terms(L, ctx)
    for n in L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {ctx['quote'].get('400161_v1')} and subject eq 'Service line removed'"):
        api.call("DELETE", f"annotations({n['annotationid']})", solution=False)
    if ctx["opp"].get("70001"):
        for n in L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {ctx['opp']['70001']} and subject eq 'PR-7001 released to customer'"):
            api.call("DELETE", f"annotations({n['annotationid']})", solution=False)

    print("s1a: Customer 4 (Prospect) customer quote 400162_v1 on FID 23470 - release held until MDM activation")
    _quote(L, ctx, "400162_v1", "400162", "23470", "100260", "Customer",
           [{"line": 1, "sku": "CFG-KGX-L6-6PM", "priceperunit": 9800000, "lam_listprice": 12500000, "lam_finalprice": 9800000,
             "lam_offeredprice": 9800000, "lam_toolconfiguration": "Kiyo GX, L6, 6 PMs", "opp": "23470"},
            {"line": 2, "sku": "SVC-F-PM", "priceperunit": 2000, "lam_listprice": 2000, "lam_finalprice": 2000,
             "lam_coveredtool": "Kiyo GX - FID 23470 (Customer 4 Fab S1)", "opp": "23470", "covers": 1,
             "description": "Recommended service offering for this configuration"}],
           {"lam_configuration": "Kiyo GX, L6, 6 PMs",
            "description": "Customer version for a Prospect customer: drafting is allowed, release to the customer waits for MDM activation."})
    L.soft_patch("reset 400162 release", "quotes", ctx["quote"].get("400162_v1"), {"lam_releasehold": None, "lam_releaseddate": None})
    for n in L.q(f"annotations?$select=annotationid&$filter=_objectid_value eq {ctx['quote'].get('400162_v1')}"):
        api.call("DELETE", f"annotations({n['annotationid']})", solution=False)
    for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {ctx['quote'].get('400162_v1')}"):
        api.call("DELETE", f"tasks({tk['activityid']})", solution=False)
    print("s1a: customer status rules - quote release")
    for r in L.q("lam_customerstatusrules?$select=lam_customerstatusruleid,lam_status"):
        L.soft_patch("status rule", "lam_customerstatusrules", r["lam_customerstatusruleid"],
                     {"lam_allowquoterelease": r.get("lam_status") == 520000001})

    print("s1a: demo reset - settings back to defaults, gate approvals, NSR-3102, Tool B quote")
    for d in L.q("environmentvariabledefinitions?$select=environmentvariabledefinitionid&$filter=schemaname eq 'lam_StageGateApprovers' "
                 "or schemaname eq 'lam_PriceMethod'"):
        for v in L.q(f"environmentvariablevalues?$select=environmentvariablevalueid&$filter=_environmentvariabledefinitionid_value eq "
                     f"{d['environmentvariabledefinitionid']}"):
            api.call("DELETE", f"environmentvariablevalues({v['environmentvariablevalueid']})", solution=False)
    for oid in ("90006", "90008", "23477", "23488"):
        rid = ctx["opp"].get(oid)
        if rid:
            for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {rid} and startswith(subject,'Gate approval')"):
                api.call("DELETE", f"tasks({tk['activityid']})", solution=False)
    reset_first_kind(L, ctx)
    reset_combined_proposal(L, ctx)
    for ln in L.q("opportunities?$select=opportunityid&$filter=lam_oppid eq '23459'"):  # services txn added live in Scene 1.9
        api.call("DELETE", f"opportunities({ln['opportunityid']})", solution=False)
        print("  deleted live-created services transaction 23459")

    _stage(L, ctx, "90006", PROC_STRAT, "Qualification")
    _stage(L, ctx, "23488", PROC_TXN, "Sizing")
    _stage(L, ctx, "90008", PROC_STRAT, "Qualification")
    _stage(L, ctx, "23477", PROC_TXN, "Sizing")
    _stage(L, ctx, "19876", PROC_TXN, "Ramp")

    print("s1a: strategic booked value = sum of booked transaction/VPA children (no double count)")
    for oid in ("90001", "90006", "90008"):
        rid = ctx["opp"].get(oid)
        if rid:
            kids = L.q(f"opportunities?$select=lam_bookedvalue,lam_opptype&$filter=_lam_parentopportunity_value eq {rid}")
            v = round(sum(k.get("lam_bookedvalue") or 0 for k in kids if k.get("lam_opptype") in (TRANSACTION, 520000004)), 2)
            L.soft_patch(f"booked {oid} = {v:,.0f}", "opportunities", rid, {"lam_bookedvalue": v})
    clean_twin(L, ctx)


TWIN = "90001-S"
TWIN_EVIDENCE = [
    ("Prior evidence: Customer 1 capacity plan, Fab 1 130 nm conductor etch (synthetic)",
     "Customer roadmap shared at the account review: two additional conductor etch tools at Fab 1 for 130 nm, demand from 2027-Q3. "
     "Owner Mr. John Doe. Strategic value 20,000,000 at PTOR. No transactional opportunity, quote or deal exists yet."),
    ("Prior evidence: installed base and prior sale (synthetic)",
     "Installed 21345 Kiyo GX L6 6PMs at Fab 1, original FID 19876, last accepted price 9,900,000: the repeat-configuration reference "
     "for Tool A. Tool B is a configuration not sold to this customer before (first of kind)."),
]


def clean_twin(L, ctx):
    """S1-5.2-01: clean-start twin of 90001 (same customer, fab, PTOR, 20,000,000, prior evidence) with no transactional opportunity,
    quote or deal, so Scene 1.1 shows the PDF 5.2 start and runs Create transactions on it live. The reset deletes what was created."""
    print(f"s1a: clean-start strategic {TWIN} (no transactions, quotes or deal)")
    rid = _opp(L, ctx, TWIN, {"name": f"{TWIN} - Customer 1 Fab 1 130 nm conductor etch (clean start)", "lam_oppid": TWIN,
                              "lam_opptype": STRATEGIC, "lam_opportunitytype": OTYPE["Tools and Services"], "lam_stage": STAGE["PTOR"],
                              "estimatedvalue": 20000000, "lam_node": "130 nm", "lam_application": "Conductor etch",
                              "description": "Owner: Mr. John Doe. Clean-start twin of 90001 for the POC 5.2 start: strategic opportunity and prior "
                                             "evidence only, no transactional opportunity, quote or deal. 90001 is the same strategy after it was worked."},
               fab="FAB-1")
    if not rid:
        return
    L.soft_patch(f"reset {TWIN}", "opportunities", rid, {"lam_bookedvalue": 0, "lam_gatestatus": None, "lam_stage": STAGE["PTOR"]})
    for k in L.q(f"opportunities?$select=opportunityid,name&$filter=_lam_parentopportunity_value eq {rid} or _lam_deal_value eq {rid}"):
        for qt in L.q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {k['opportunityid']}"):
            L.api.call("DELETE", f"quotes({qt['quoteid']})", solution=False)
        L.api.call("DELETE", f"opportunities({k['opportunityid']})", solution=False)
        print(f"  deleted live-created {k['name']}")
    for qt in L.q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {rid}"):
        L.api.call("DELETE", f"quotes({qt['quoteid']})", solution=False)
    # Create transactions run on 90001 itself by mistake: live-created children have no Lam ID and a "90001 - " name
    if ctx["opp"].get("90001"):
        for k in L.q(f"opportunities?$select=opportunityid,name&$filter=_lam_parentopportunity_value eq {ctx['opp']['90001']} "
                     "and lam_oppid eq null and startswith(name,'90001 - ')"):
            for qt in L.q(f"quotes?$select=quoteid&$filter=_opportunityid_value eq {k['opportunityid']}"):
                L.api.call("DELETE", f"quotes({qt['quoteid']})", solution=False)
            L.api.call("DELETE", f"opportunities({k['opportunityid']})", solution=False)
            print(f"  deleted live-created {k['name']} (under 90001)")
    for subj, text in TWIN_EVIDENCE:
        L.upsert_where(f"{TWIN} evidence", "annotations", "annotationid",
                       f"_objectid_value eq {rid} and subject eq '{subj.replace(chr(39), chr(39) * 2)}'",
                       {"subject": subj, "notetext": text, "objectid_opportunity@odata.bind": f"/opportunities({rid})"})
    _stage(L, ctx, TWIN, PROC_STRAT, "PTOR")
