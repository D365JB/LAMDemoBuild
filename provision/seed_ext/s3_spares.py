"""Isolated Scene 3.3a working quote. Used by services, quotes and gaps resets."""
import load_seed as M

DEAL, CID, QUOTE = "70033", "12363", "400144_v1"
MARKER = "Scene 3.3a isolated SAP consumption forecast"
TOOLS = "21345 23435 64567 567658 12545"


def records(L):
    found = {}
    for key, es, pk, col, desc in (
        (DEAL, "opportunities", "opportunityid", "lam_oppid", "description"),
        (CID, "opportunities", "opportunityid", "lam_oppid", "description"),
        (QUOTE, "quotes", "quoteid", "lam_quoteversionid", "description"),
    ):
        rows = L.q(f"{es}?$select={pk},{desc}&$filter={col} eq '{key}'")
        if len(rows) > 1 or any(r.get(desc) != MARKER for r in rows):
            raise RuntimeError(f"Scene 3.3a business key {key} is already used by another record; no reset performed")
        found[key] = rows[0][pk] if rows else None
    return found


def seed(L, ctx):
    existing = records(L)
    account = ctx["acct"].get("100245") or L.find("accounts", "accountid", "lam_mdmid", "100245")
    fab = ctx["fab"].get("FAB-1") or L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", "FAB-1")
    ship = ctx["fab"].get("F1-DOCK2") or L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_partnerid", "300145")
    product = ctx["prod"].get("SVC-SPARES-FCST") or L.find("products", "productid", "productnumber", "SVC-SPARES-FCST")
    price = ctx.get("pricelist") or L.find("pricelevels", "pricelevelid", "name", M.PRICE_LIST)
    products = L.q(f"products?$select=_defaultuomid_value&$filter=productid eq {product}") if product else []
    unit = products[0].get("_defaultuomid_value") if products else None
    tool_products = {sku: ctx["prod"].get(sku) or L.find("products", "productid", "productnumber", sku)
                     for sku in ("KIYO-GX", "FLEX-HX")}
    required = {"Customer 1 (100245)": account, "Fab 1 (FAB-1)": fab, "ship-to 300145": ship,
                "SVC-SPARES-FCST": product, M.PRICE_LIST: price, "spares product default unit": unit,
                **tool_products}
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError("Scene 3.3a prerequisites missing or inaccessible: " + ", ".join(missing))

    def write(es, pk, rid, body):
        if rid:
            L.api.call("PATCH", f"{es}({rid})", body, solution=False)
            return rid
        return L.api.call("POST", f"{es}?$select={pk}", body, solution=False, prefer=True)[pk]

    def bind(body, table, attr, es, rid):
        body[L.nav(table, attr, {"accounts": "account", "opportunities": "opportunity"}.get(es)) + "@odata.bind"] = f"/{es}({rid})" if rid else None

    def delete(es, pk, flt):
        for row in L.q(f"{es}?$select={pk}&$filter={flt}"):
            L.api.call("DELETE", f"{es}({row[pk]})", solution=False)

    # Scope cleanup to this CID, including revisions made during the exercise.
    if existing[CID]:
        for q in L.q(f"quotes?$select=quoteid,lam_quoteversionid,statecode&$filter=_opportunityid_value eq {existing[CID]}"):
            qid = q["quoteid"]
            if q.get("statecode") != 0:
                L.api.call("PATCH", f"quotes({qid})", {"statecode": 0, "statuscode": 1}, solution=False)
            for es, pk, col in (("lam_sparesforecastlines", "lam_sparesforecastlineid", "_lam_quote_value"),
                                 ("lam_integrationlogs", "lam_integrationlogid", "_lam_quote_value"),
                                 ("annotations", "annotationid", "_objectid_value")):
                delete(es, pk, f"{col} eq {qid}")
            delete("quotedetails", "quotedetailid", f"_quoteid_value eq {qid}")
            if qid != existing[QUOTE]:
                L.api.call("DELETE", f"quotes({qid})", solution=False)
    for key in (CID, DEAL):
        if existing[key]:
            delete("lam_integrationlogs", "lam_integrationlogid", f"_lam_opportunity_value eq {existing[key]}")
            delete("lam_agentactions", "lam_agentactionid", f"startswith(lam_regardingref,'Deal {key} / ')")
            delete("tasks", "activityid", f"_regardingobjectid_value eq {existing[key]}")

    for key, kind in ((DEAL, "Deal"), (CID, "Transaction")):
        body = {
            "name": f"{'Deal' if key == DEAL else 'CID'} {key} - Scene 3.3a SAP spares forecast",
            "lam_oppid": key, "lam_opptype": M.ch("opportunity", "lam_opptype", kind),
            "lam_opportunitytype": M.ch("opportunity", "lam_opportunitytype", "Services"),
            "lam_contracttype": M.ch("opportunity", "lam_contracttype", "Spares Forecast"),
            "lam_includesservices": True, "estimatedvalue": 0, "lam_bookedvalue": None,
            "lam_margin": None, "lam_costsnapshot": None, "lam_approvalsnapshot": None, "lam_gatestatus": None,
            "lam_dealdesksummary": None, "lam_paymentterms": "Net 30", "description": MARKER,
            "lam_dealstatus": M.ch("opportunity", "lam_dealstatus", "Draft") if key == DEAL else None,
            "lam_parentopportunity@odata.bind": None,
        }
        bind(body, "opportunity", "customerid", "accounts", account)
        bind(body, "opportunity", "parentaccountid", "accounts", account)
        bind(body, "opportunity", "pricelevelid", "pricelevels", price)
        if key == DEAL:
            body["lam_dealtype"] = M.ch("opportunity", "lam_dealtype", "Services Only")
        else:
            body.update(lam_transactiontype=M.ch("opportunity", "lam_transactiontype", "Services"),
                        lam_contractstart="2027-01-01", lam_contractmonths=12,
                        lam_newrenewal=M.ch("opportunity", "lam_newrenewal", "New"),
                        msdyn_forecastcategory=M.FORECAST["Forecast"], lam_publishedcategory="Pipeline",
                        lam_forecastpublished=None, lam_contractref=None)
            bind(body, "opportunity", "lam_deal", "opportunities", ctx["opp"][DEAL])
            bind(body, "opportunity", "lam_serviceproduct", "products", product)
            bind(body, "opportunity", "lam_functionallocation", "msdyn_functionallocations", fab)
            bind(body, "opportunity", "lam_shipto", "msdyn_functionallocations", ship)
        ctx["opp"][key] = write("opportunities", "opportunityid", existing[key], body)
        if hasattr(L, "opportunity_ids"):
            L.opportunity_ids.add(ctx["opp"][key])

    qbody = {
        "name": f"Quote {QUOTE}", "lam_quoteversionid": QUOTE, "lam_versiontype": M.ch("quote", "lam_versiontype", "Configured"),
        "lam_isprimary": True, "description": MARKER, "effectivefrom": "2027-01-01", "effectiveto": "2027-12-31",
        "lam_contractmonths": 12, "paymenttermscode": 1, "lam_serviceconfig": None, "lam_configuration": None,
        "lam_configresult": None, "lam_configstatus": M.ch("quote", "lam_configstatus", "Not Checked"),
        "lam_quoterelease": 520000000, "lam_quotereleasedby": None, "lam_quotereleasedon": None,
        "lam_proposalstatus": 520000000, "lam_proposaldata": None, "lam_propsummary": None, "lam_propscope": None,
        "lam_propvalue": None, "lam_propassumptions": None, "lam_icertisresult": None,
        "lam_serviceorderno": None, "lam_customerproject": None,
    }
    for attr, es, rid in (("customerid", "accounts", account), ("opportunityid", "opportunities", ctx["opp"][CID]),
                          ("pricelevelid", "pricelevels", price), ("lam_agreement", "msdyn_agreements", None),
                          ("lam_priorquote", "quotes", None)):
        bind(qbody, "quote", attr, es, rid)
    if not existing[QUOTE]:
        qbody["quotenumber"] = QUOTE.split("_")[0]
    qid = write("quotes", "quoteid", existing[QUOTE], qbody)
    ctx["quote"][QUOTE] = qid
    line = {
        "lineitemnumber": 1, "quantity": 1, "ispriceoverridden": True, "priceperunit": 0,
        "lam_listprice": 0, "lam_finalprice": 0, "lam_equipmentids": TOOLS,
        "lam_commercialmodel": M.ch("quotedetail", "lam_commercialmodel", "Transactional Spares Pricing"),
        "lam_toolconfiguration": "N/A", "lam_toolset": 1,
        "lam_standardfeatures": "1) On-site consignment for select parts",
        "lam_optionalfeatures": "EI with Parts Tracking Application",
        "lam_servicelevel": "Parts availability service level: 98% within 3 days",
        "description": "Build forecast from SAP consumption history to price this working quote",
        "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({product})", "uomid@odata.bind": f"/uoms({unit})",
    }
    write("quotedetails", "quotedetailid", None, line)
    delete("opportunityproducts", "opportunityproductid", f"_opportunityid_value eq {ctx['opp'][CID]}")
    for toolset, sku, equipment in ((1, "KIYO-GX", "21345 23435 64567"), (2, "FLEX-HX", "567658 12545")):
        pid = tool_products[sku]
        write("opportunityproducts", "opportunityproductid", None, {
            "opportunityid@odata.bind": f"/opportunities({ctx['opp'][CID]})", "productid@odata.bind": f"/products({pid})",
            "uomid@odata.bind": f"/uoms({unit})", "quantity": len(equipment.split()), "priceperunit": 0, "ispriceoverridden": True,
            "lam_toolset": toolset, "lam_equipmentids": equipment, "lam_toolconfiguration": "N/A", "lam_application": "N/A",
        })
    from seed_ext.zzz_fix3 import _stage
    _stage(L, ctx, DEAL, "lam_dealprocess", "Draft")
    _stage(L, ctx, CID, "lam_transactionopportunityprocess", "Research")
    print(f"  Scene 3.3a ready: Deal {DEAL} / CID {CID} / {QUOTE}; Scenario 1 is unchanged")


def load(L, ctx):
    seed(L, ctx)
