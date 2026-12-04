"""Seed for package `s3` (Scenario 3: sell and activate service contracts). Runs in reset step `gaps`; idempotent.

- Customer price list (lam_customerprice): negotiated prices with a validity window and an approval band. The Fleet Match
  price for Customer 1 APAC steps from 20,000 (2027) to 20,600 (2028) so the 3.8 renewal sweep re-prices the renewed lines;
  Customer 2 APAC's CoC Optimization price of 0.25/RF-minute came from contract 345345 and expires with it on 2026-12-31,
  the follow-on price is 0.245 (band 0.24-0.26).
- Value collateral knowledge articles (type Value Collateral) shown on the quote's Proposal tab.
  Customer 1's Uptime Guarantee option has a 2,000 customer price (band 1,900-2,200) from contract 86501.
- Regional approval rules (APAC above $5M, EMEA above $10M) for services deals.
- Spares contract 456743 (signed and activated live by Scene 3.7) back to its seeded Estimate values.
- Scenario 3 demo settings back to their defaults (as-of date, gates, renewal lead days, pricing steps).
"""
PRICES = [
    # name, account MDM, product, unit, from, expiry, source contract, list, customer, band min, band max
    ("CP-100245-FLEET-2027", "100245", "SVC-FLEET-MATCH", "per PM per month", "2027-01-01", "2027-12-31", "86501", 20000, 20000, 19000, 21000),
    ("CP-100245-FLEET-2028", "100245", "SVC-FLEET-MATCH", "per PM per month", "2028-01-01", "2028-12-31", None, 20600, 20600, 19500, 21500),
    ("CP-100245-UPTIME-2027", "100245", "SVC-F-UPTIME", "per PM per month", "2027-01-01", "2027-12-31", "86501", 2500, 2000, 1900, 2200),
    ("CP-100246-COC-2026", "100246", "SVC-COC-OPT", "per RF minute", "2026-01-01", "2026-12-31", "345345", 0.25, 0.25, 0.24, 0.26),
    ("CP-100246-COC-2027", "100246", "SVC-COC-OPT", "per RF minute", "2027-01-01", "2027-12-31", None, 0.25, 0.245, 0.24, 0.26),
]

COLLATERAL_TYPE = 520000005
COLLATERAL = [
    ("KB-3101", "SVC-FLEET-MATCH", "Fleet Match value case study: 2.1 points of uptime on a 6-PM Kiyo fleet", [
        "Customer profile: 300 mm logic fab, 14 Kiyo etch tools on Fleet Match with Etch Rate Matching and Uptime Guarantee options (synthetic case study).",
        "Result after 12 months: tool availability up from 92.4% to 94.5%, chamber-to-chamber etch rate spread down 38%, unscheduled PM events down 27%.",
        "Value model: each point of availability on a 6-PM tool is worth about 1,050 wafer starts per year; at the customer's margin per wafer the uptime gain "
        "paid back the contract in 7 months.",
        "Use: attach to Fleet Match proposals where the customer asks for an uptime commitment or is comparing T&M support."]),
    ("KB-3102", "SVC-COC-OPT", "CoC Optimization value model: cost per RF minute vs. consumables spend", [
        "Results-based pricing: the customer pays per RF minute actually run (0.24-0.26 USD per minute band), Lam carries the chamber consumables risk.",
        "Value model inputs: annual RF minutes per tool (telemetry), historical consumables spend (SAP consumption history), target cost-of-consumables reduction.",
        "Typical outcome (synthetic): 12-18% lower consumables cost per wafer, flat monthly invoice tied to utilisation, no stock-outs of critical parts.",
        "Eligibility: tools with at least 6 PMs of RF-minute telemetry; tools already on a results-based contract are excluded."]),
    ("KB-3103", "SVC-SPARES-FCST", "Spares forecast contract: consignment and committed-forecast savings", [
        "A committed 12-month spares forecast lets Lam position consignment stock at the fab and price the forecast at a contract discount.",
        "Value model: contract discount on forecast parts, avoided expedite fees (historically 6% of unplanned spend) and fewer machine-down hours waiting for parts.",
        "Typical outcome (synthetic): 9% lower spares spend and 40% fewer expedited orders in the first year."]),
]

S3_STEPS = ('[{"key": "list", "label": "List price", "seq": 1}, {"key": "proration", "label": "Co-terminus proration", "seq": 2}, '
            '{"key": "volume", "label": "Volume discount", "seq": 3}, {"key": "requested", "label": "Requested discount", "seq": 4}, '
            '{"key": "net", "label": "Net price", "seq": 9}]')
S3_SETTINGS = {"lam_S3AsOfDate": "2026-12-17", "lam_S3QuoteApproverGate": "on", "lam_S3BookingGate": "on", "lam_S3RenewalLeadDays": "120",
               "lam_S3PricingSteps": S3_STEPS}

# Regional approval thresholds (lam_region): a services deal above the region's value threshold adds the regional VP.
REGION_DIM, SERVICES = 520000005, 520000001
REGION_RULES = [("Services deal above $5M (APAC)", 5000000, "Services VP APAC", "APAC"),
                ("Services deal above $10M (EMEA)", 10000000, "Services VP EMEA", "EMEA")]


def region_rules(L):
    for name, thr, role, region in REGION_RULES:
        body = {"lam_name": name, "lam_dimension": REGION_DIM, "lam_threshold": thr, "lam_approverrole": role, "lam_sequence": 3,
                "lam_appliesto": SERVICES, "lam_region": region}
        L.upsert(name, "lam_approvalrule", "lam_approvalrules", "lam_approvalruleid", "lam_name", name, body)


def prices(L, ctx):
    for name, mdm, prod, unit, frm, exp, src, lst, cust, bmin, bmax in PRICES:
        body = {"lam_name": name, "lam_productnumber": prod, "lam_unit": unit, "lam_effectivefrom": frm, "lam_expiry": exp,
                "lam_sourcecontract": src, "lam_listprice": lst, "lam_customerprice": cust, "lam_contractprice": cust if src else None,
                "lam_bandmin": bmin, "lam_bandmax": bmax}
        acct = ctx["acct"].get(mdm) or L.find("accounts", "accountid", "lam_mdmid", mdm)
        prid = ctx["prod"].get(prod) or L.find("products", "productid", "productnumber", prod)
        L.bind(body, "lam_customerprice", "lam_account", "accounts", acct)
        L.bind(body, "lam_customerprice", "lam_product", "products", prid, "product")
        L.upsert(name, "lam_customerprice", "lam_customerprices", "lam_customerpriceid", "lam_name", name, body)


def collateral(L, ctx):
    t = "knowledgearticle"
    for aid, prod, title, paras in COLLATERAL:
        body = {"title": title, "lam_articleid": aid, "lam_articletype": COLLATERAL_TYPE, "keywords": "value collateral; " + prod,
                "description": f"{aid} | value collateral for {prod} proposals (synthetic)", "content": "".join(f"<p>{p}</p>" for p in paras)}
        L.bind(body, t, "lam_product", "products", ctx["prod"].get(prod) or L.find("products", "productid", "productnumber", prod), "product")
        rid = L.find("knowledgearticles", "knowledgearticleid", "lam_articleid", aid)
        if rid and L.api.call("GET", f"knowledgearticles({rid})?$select=statecode", solution=False)["statecode"] == 3:
            print(f"  kept {aid} (published)")
            continue
        L.upsert(aid, t, "knowledgearticles", "knowledgearticleid", "lam_articleid", aid, body)


def settings(L):
    for name, val in S3_SETTINGS.items():
        d = L.q(f"environmentvariabledefinitions?$select=environmentvariabledefinitionid&$filter=schemaname eq '{name}'")
        if not d:
            print(f"  setting {name} not provisioned (run provision/gap_s3.py)")
            continue
        did = d[0]["environmentvariabledefinitionid"]
        for v in L.q(f"environmentvariablevalues?$select=environmentvariablevalueid&$filter=_environmentvariabledefinitionid_value eq {did}"):
            L.api.call("DELETE", f"environmentvariablevalues({v['environmentvariablevalueid']})", solution=False)
        L.api.call("PATCH", f"environmentvariabledefinitions({did})", {"defaultvalue": val}, solution=False)
    print("  Scenario 3 settings reset: " + ", ".join(f"{k}={v}" for k, v in S3_SETTINGS.items()))


SPARES_NO = "456743"
# base seed values (data/seed/agreements.csv, entitlements.csv) that the 3.7 spares deal overwrites when it signs 456743
SPARES_AGR = {"msdyn_systemstatus": 690970000, "msdyn_startdate": "2027-01-01", "msdyn_enddate": "2028-01-01", "lam_agreedstart": "2027-01-01",
              "lam_coveredtools": "21345 23435 64567 567658 12545 98754", "lam_paymentterms": "30 Net", "lam_signoffrequired": False,
              "lam_servicelevel": "Parts availability service level: 98% within 3 days", "lam_renewalwindowstart": "2027-10-03",
              "msdyn_description": None, "lam_nonstandardclauses": None, "lam_legalreview": None, "lam_renewalleaddays": None,
              "lam_icertisid": None, "lam_icertisstatus": None, "lam_icertisevents": None, "lam_activationtrigger": None,
              "lam_activationstatus": None, "lam_activatedon": None, "lam_bookingchecklist": None, "lam_s4contract": None,
              "lam_ponumber": None, "lam_pocontractref": None, "lam_poamount": None, "lam_quote@odata.bind": None}
SPARES_ENT = {"startdate": "2027-01-01", "enddate": "2028-01-01", "description": "Spares forecast pricing",
              "lam_servicelevel": "Delivery Service Level: 98% within 3 days", "lam_includedlaborparts": "Parts per contract price list",
              "lam_approvedexceptions": None}
S37_OPS = ("ContractAssembly", "CreateServiceOrder", "ReceivePO", "ContractSettings", "BookingCheck", "Activate", "ActivateContract",
           "NegotiatedChange", "Execute")


def spares_contract(L):
    """Scene 3.7 signs and activates the pre-seeded spares contract 456743: put it back to the seeded Estimate record."""
    g = L.q(f"msdyn_agreements?$select=msdyn_agreementid,msdyn_systemstatus&$filter=lam_contractnumber eq '{SPARES_NO}'")
    if not g:
        print(f"  {SPARES_NO} not found (base seed)")
        return
    gid = g[0]["msdyn_agreementid"]
    for e in L.q(f"entitlements?$select=entitlementid,name,statecode&$filter=_lam_agreement_value eq {gid}"):
        if e.get("statecode") != 0:
            L.soft_patch(f"draft {e['name']}", "entitlements", e["entitlementid"], {"statecode": 0, "statuscode": 0})
        if e["name"] == f"ENT-{SPARES_NO}-SPARES":
            L.soft_patch(f"reset {e['name']}", "entitlements", e["entitlementid"], SPARES_ENT)
        else:
            L.api.call("DELETE", f"entitlements({e['entitlementid']})", solution=False)
    for lg in L.q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_operation&$filter=_lam_agreement_value eq {gid}"):
        if lg.get("lam_operation") in S37_OPS:
            L.api.call("DELETE", f"lam_integrationlogs({lg['lam_integrationlogid']})", solution=False)
    L.api.call("PATCH", f"msdyn_agreements({gid})", {k: v for k, v in SPARES_AGR.items() if not k.endswith("@odata.bind")}, solution=False)
    try:
        L.api.call("DELETE", f"msdyn_agreements({gid})/lam_quote/$ref", solution=False)
    except RuntimeError:
        pass
    print(f"  spares contract {SPARES_NO} back to Estimate (seed values, ENT-{SPARES_NO}-SPARES draft)")


def clear_answers(L):
    """Approved answers captured live on the Proposal tab (KA-...) are demo output: remove the draft ones on reset."""
    for k in L.q("knowledgearticles?$select=knowledgearticleid,lam_articleid,statecode&$filter=startswith(lam_articleid,'KA-')"):
        if k.get("statecode") == 0:
            L.api.call("DELETE", f"knowledgearticles({k['knowledgearticleid']})", solution=False)
            print(f"  removed captured answer {k['lam_articleid']}")


def load(L, ctx):
    prices(L, ctx)
    collateral(L, ctx)
    clear_answers(L)
    spares_contract(L)
    region_rules(L)
    settings(L)
