"""Load the Lam demo seed data (data/seed/*.csv) into a Dataverse org.

Seed values follow Lam's POC attribute workbook v1.0 (see 06-Lam-Attribute-Mapping.md).
Re-runnable: every record is matched on a business key (customer ID, fab code / partner ID, product number,
Lam opportunity ID, quote version ID, SAP SO, case ID, equipment ID, contract number, WO number, ...)
and updated if found, created if not. No GUIDs are stored, so the same command works against any org
that has the LamCore solution installed.

Usage: python provision/load_seed.py --org https://<org>.crmN.dynamics.com [--only accounts,products]
Order: config -> accounts -> fabs -> contacts -> products -> leads -> agreements -> assets -> opportunities
       -> quotes -> cases -> orders -> bookings -> entitlements -> resources -> workorders -> fieldchanges -> knowledge
"""
import argparse
import base64
import csv
import json
import os
import sys
import time

from provision_schema import Api, STD_COLS, T

SEED = os.path.join(os.path.dirname(__file__), "..", "data", "seed")
UNIT_GROUP, PRICE_LIST = "Lam Units", "Lam Demo Price List"
SHIPMENT_WO = "34536"  # Scenario 5.1 install WO: created by the SAP shipment confirmation, never by the seed

# OOB option values (Lam label -> D365 value)
FORECAST = {"Commit": 100000003, "Committed": 100000003, "Upside": 100000002, "Forecast": 100000001}  # msdyn_forecastcategory
PUBLISHED = {100000001: "Pipeline", 100000002: "Upside", 100000003: "Commit"}  # as last published to Kinaxis / Workday Adaptive
PAYTERMS = {"Net 30": 1, "2% 10, Net 30": 2, "Net 45": 3, "Net 60": 4}                              # paymenttermscode
ORIGIN = {"Phone": 1, "Contact Center": 1, "Email": 2, "Portal": 3, "Web": 3, "IoT": 700610000}      # caseorigincode
AGR_STATUS = {"Estimate": 690970000, "Active": 690970001, "Expired": 690970002, "Cancelled": 690970003}
WO_STATUS = {"Open": 690970000, "Closed": 690970003}                                                 # Unscheduled / Completed
TIMEZONE_TAIPEI = 220


def rows(name):
    path = os.path.join(SEED, name + ".csv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# choice label -> value, derived from the schema definition so the two never drift
CHOICES = {}
for _t, _cols in [(n, s["cols"]) for n, s in T.items()] + list(STD_COLS.items()):
    for _c in _cols:
        if _c[1] == "choice":
            CHOICES[(_t, _c[0])] = {o: 520000000 + i for i, o in enumerate(_c[3])}


def ch(table, col, text):
    if not text:
        return None
    opts = CHOICES[(table, col)]
    if text in opts:
        return opts[text]
    for o, v in opts.items():  # tolerate seed labels like "EXW: Ex works" -> "EXW"
        if o.lower() == text.lower() or text.lower().startswith(o.lower()) or o.lower().startswith(text.lower()):
            return v
    raise KeyError(f"{table}.{col}: no choice '{text}'")


def yes(v):
    return str(v).strip().lower() in ("yes", "true", "1", "y")


def num(v):
    return float(v) if str(v).strip() not in ("", "None") else None


def d(v):
    return v or None


def g_cfg(r):
    """Quotes driven by the Configure System tab (Mach IQ, BRD config-rule demo)."""
    return (r.get("config") or "").startswith("Mach IQ")


class Loader:
    def __init__(self, api):
        self.api, self.nav_cache, self.ok, self.fail = api, {}, 0, []
        self.opportunity_ids = set()

    def q(self, path):
        return self.api.call("GET", path, solution=False).get("value", [])

    def find(self, entityset, pk, field, value):
        if value in (None, ""):
            return None
        v = str(value).replace("'", "''")
        r = self.q(f"{entityset}?$select={pk}&$filter={field} eq '{v}'&$top=1")
        return r[0][pk] if r else None

    def find2(self, entityset, pk, flt):
        r = self.q(f"{entityset}?$select={pk}&$filter={flt}&$top=1")
        return r[0][pk] if r else None

    def nav(self, table, attr, target=None):
        """Single-valued navigation property name for a lookup (case differs across OOB tables)."""
        key = (table, attr, target)
        if key not in self.nav_cache:
            flt = f"ReferencingAttribute eq '{attr}'" + (f" and ReferencedEntity eq '{target}'" if target else "")
            r = self.q(f"EntityDefinitions(LogicalName='{table}')/ManyToOneRelationships"
                       f"?$select=ReferencingEntityNavigationPropertyName&$filter={flt}")
            self.nav_cache[key] = r[0]["ReferencingEntityNavigationPropertyName"] if r else attr
        return self.nav_cache[key]

    def bind(self, body, table, attr, entityset, rid, target=None):
        if rid:
            target = target or {"accounts": "account", "contacts": "contact"}.get(entityset)
            body[f"{self.nav(table, attr, target)}@odata.bind"] = f"/{entityset}({rid})"

    def upsert(self, label, table, entityset, pk, field, value, body, create_only=None):
        body = {k: v for k, v in body.items() if v is not None and v != ""}
        try:
            rid = self.find(entityset, pk, field, value) if field else None
            return self._write(label, entityset, pk, rid, body, create_only)
        except RuntimeError as e:
            return self._failed(label, e)

    def upsert_where(self, label, entityset, pk, flt, body, create_only=None):
        body = {k: v for k, v in body.items() if v is not None and v != ""}
        try:
            return self._write(label, entityset, pk, self.find2(entityset, pk, flt), body, create_only)
        except RuntimeError as e:
            return self._failed(label, e)

    def _write(self, label, entityset, pk, rid, body, create_only):
        if rid:
            self.api.call("PATCH", f"{entityset}({rid})", body, solution=False)
            print(f"  updated {label}")
        else:
            body = {**body, **{k: v for k, v in (create_only or {}).items() if v not in (None, "")}}
            rid = self.api.call("POST", f"{entityset}?$select={pk}", body, solution=False, prefer=True).get(pk)
            print(f"  created {label}")
        self.ok += 1
        if entityset == "opportunities" and rid:
            self.opportunity_ids.add(rid)
        return rid

    def _failed(self, label, e):
        self.fail.append((label, str(e)[:400]))
        print(f"  FAILED {label}: {str(e)[:200]}")
        return None

    def soft_patch(self, label, entityset, rid, body):
        """State/status changes that may be rejected by platform rules: warn, don't fail the load."""
        if not rid:
            return
        try:
            self.api.call("PATCH", f"{entityset}({rid})", body, solution=False)
            if entityset == "opportunities" and {"lam_stage", "lam_transactiontype", "lam_dealstatus"} & body.keys():
                self.opportunity_ids.add(rid)
        except RuntimeError as e:
            print(f"  warn {label}: {str(e)[:160]}")

    def by_name(self, entityset, pk, name, create_body):
        rid = self.find(entityset, pk, "name" if "msdyn_" not in pk else "msdyn_name", name)
        if not rid:
            rid = self.api.call("POST", f"{entityset}?$select={pk}", create_body, solution=False, prefer=True).get(pk)
        return rid


# ------------------------------------------------------------------ steps
def load_config(L, ctx):
    print("config")
    rules = [("Prospect", True, False, False), ("Active", True, True, True),
             ("Blocked", False, False, False), ("Inactive", False, False, False)]
    for s, q, b, sp in rules:
        L.upsert(f"status rule {s}", "lam_customerstatusrule", "lam_customerstatusrules", "lam_customerstatusruleid",
                 "lam_name", f"Status: {s}",
                 {"lam_name": f"Status: {s}", "lam_status": ch("lam_customerstatusrule", "lam_status", s),
                  "lam_allowquote": q, "lam_allowbooking": b, "lam_allowspares": sp})
    approvals = [("Discount above guardrail", "Discount", 20, "Business development", 1, "Tool"),
                 ("Margin below floor", "Margin", 35, "Financial ADM", 2, "Tool"),
                 ("Deal below $50M - Financial ADM", "Deal Value", 50000000, "Financial ADM", 3, "Tool"),
                 ("Payment terms over 60 days", "Payment Terms", 60, "Treasury", 4, "Tool"),
                 ("Non-standard legal terms", "Legal", 0, "Legal", 5, "Tool"),
                 ("Services Finance review", "Deal Value", 0, "Services Finance", 1, "Services"),
                 ("Services BD Executive", "Deal Value", 0, "Services Business Development Executive", 2, "Services"),
                 # S3 3.2 Lam rule: threshold = low-case margin % at or above which a results-based deal is auto-approved; 0 = always route
                 ("Results-based contract", "Contract Type", 10, "Services Operations", 3, "Services"),
                 ("Services margin below floor", "Margin", 35, "Services Finance", 1, "Services"),
                 # S3 3.4: threshold = % a renewal rate may sit outside the band generated from the customer price list
                 ("Renewal price outside band", "Price Band", 0, "Services Finance", 1, "Services"),
                 ("Non-standard legal terms (services)", "Legal", 0, "Legal", 4, "Services"),
                 ("Payment terms over 60 days (services)", "Payment Terms", 60, "Treasury", 5, "Services"),
                 ("Non-standard request", "Discount", 0, "Product group (product line manager)", 6, "Tool"),
                 ("Software tier change", "Software Tier", 0, "Software Product Manager", 1, "Software")]
    for name, dim, thr, role, seq, applies in approvals:
        L.upsert(f"approval rule {name}", "lam_approvalrule", "lam_approvalrules", "lam_approvalruleid", "lam_name", name,
                 {"lam_name": name, "lam_dimension": ch("lam_approvalrule", "lam_dimension", dim), "lam_threshold": thr,
                  "lam_approverrole": role, "lam_sequence": seq,
                  "lam_appliesto": ch("lam_approvalrule", "lam_appliesto", applies)})


def currency(L, ctx, iso):
    if iso not in ctx["cur"]:
        rid = L.find("transactioncurrencies", "transactioncurrencyid", "isocurrencycode", iso)
        if not rid and iso == "TWD":
            try:
                rid = L.api.call("POST", "transactioncurrencies?$select=transactioncurrencyid",
                                 {"currencyname": "New Taiwan Dollar", "isocurrencycode": "TWD", "currencysymbol": "NT$",
                                  "exchangerate": 32.0, "currencyprecision": 0}, solution=False, prefer=True)["transactioncurrencyid"]
            except RuntimeError as e:
                print(f"  warn currency TWD: {str(e)[:160]}")
        ctx["cur"][iso] = rid
    return ctx["cur"][iso]


def pricelist_for(L, ctx, acct):
    """Field Service requires the price list currency to match the account currency."""
    iso = ctx["acctcur"].get(acct) or "USD"
    if iso == "USD" or not currency(L, ctx, iso):
        return ctx.get("pricelist")
    key = f"pricelist_{iso}"
    if key not in ctx:
        name = f"{PRICE_LIST} ({iso})"
        ctx[key] = L.find("pricelevels", "pricelevelid", "name", name) or L.api.call(
            "POST", "pricelevels?$select=pricelevelid",
            {"name": name, "transactioncurrencyid@odata.bind": f"/transactioncurrencies({currency(L, ctx, iso)})"},
            solution=False, prefer=True)["pricelevelid"]
    return ctx[key]


def territory(L, ctx, name):
    if name and name not in ctx["terr"]:
        try:
            ctx["terr"][name] = L.by_name("territories", "territoryid", name, {"name": name})
        except RuntimeError as e:
            print(f"  warn territory {name}: {str(e)[:160]}")
            ctx["terr"][name] = None
    return ctx["terr"].get(name)


def load_accounts(L, ctx):
    print("accounts")
    t = "account"
    for r in rows("accounts"):
        body = {"name": r["name"], "accountnumber": r["key"], "lam_mdmid": r["key"],
                "lam_customerstatus": ch(t, "lam_customerstatus", r["status"]),
                "lam_customertier": ch(t, "lam_customertier", r["tier"]),
                "lam_tier": ch(t, "lam_tier", r["servicetier"]),
                "lam_creditstatus": ch(t, "lam_creditstatus", r["credit"]),
                "paymenttermscode": PAYTERMS.get(r.get("paymentterms")),
                "lam_incoterms": ch(t, "lam_incoterms", r.get("incoterms")),
                "lam_warrantyterms": r.get("warrantyterms"), "lam_docsrequired": r.get("docsrequired"),
                "lam_bookingruleseffective": d(r.get("rules_effective")), "address1_country": r.get("country"),
                "description": f"Account owner: {r['owner']}. {r['note']}"}
        L.bind(body, t, "territoryid", "territories", territory(L, ctx, r["region"]))
        L.bind(body, t, "transactioncurrencyid", "transactioncurrencies", currency(L, ctx, r["currency"]))
        ctx["acctcur"][r["key"]] = r["currency"]
        ctx["acct"][r["key"]] = L.upsert(r["name"], t, "accounts", "accountid", "lam_mdmid", r["key"], body)
        if r["status"] != "Active" and ctx["acct"][r["key"]]:  # Scene 1.6 activation sets these; reset re-arms the demo
            L.soft_patch(f"reset sold-to {r['key']}", "accounts", ctx["acct"][r["key"]], {"lam_sapsoldto": None})
    for r in rows("accounts"):  # global parent needs both records
        if r["parent"] and ctx["acct"].get(r["key"]) and ctx["acct"].get(r["parent"]):
            body = {}
            L.bind(body, t, "parentaccountid", "accounts", ctx["acct"][r["parent"]])
            L.soft_patch(f"parent {r['key']}", "accounts", ctx["acct"][r["key"]], body)


def load_fabs(L, ctx):
    print("fabs + partner records -> functional locations")
    t = "msdyn_functionallocation"
    for r in rows("fabs"):
        body = {"msdyn_name": r["name"], "lam_code": r["code"], "lam_partnerid": r["partnerid"],
                "lam_partnerfunction": ch(t, "lam_partnerfunction", r["function"]), "lam_node": r["node"],
                "lam_region": ch(t, "lam_region", r["region"]), "lam_badgerequired": yes(r["badge"]),
                "lam_exportcontrolclass": ch(t, "lam_exportcontrolclass", r["exportclass"]),
                "lam_servingplant": r["plant"], "msdyn_address1": r["addr"], "msdyn_city": r["city"],
                "msdyn_postalcode": r["postal"], "msdyn_country": r["country"]}
        L.bind(body, t, "lam_account", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "msdyn_parentfunctionallocation", "msdyn_functionallocations", ctx["fab"].get(r["parent"]))
        rid = L.upsert(f"fl {r['code']} ({r['partnerid']})", t, "msdyn_functionallocations",
                       "msdyn_functionallocationid", "lam_code", r["code"], body)
        ctx["fab"][r["code"]] = ctx["fab"][r["partnerid"]] = rid


def load_contacts(L, ctx):
    print("contacts")
    for r in rows("contacts"):
        first, _, last = r["name"].partition(" ")
        body = {"firstname": first, "lastname": last or first, "salutation": r["salutation"], "emailaddress1": r["email"],
                "jobtitle": r["role"], "lam_contactid": r["contactid"], "lam_language": r["language"],
                "lam_authorizedsites": r["sites"]}
        L.bind(body, "contact", "parentcustomerid", "accounts", ctx["acct"].get(r["account"]))
        ctx["contact"][r["contactid"]] = L.upsert(r["name"], "contact", "contacts", "contactid", "lam_contactid", r["contactid"], body)
    emails = {r["contactid"]: r["email"] for r in rows("contacts")}
    for acct, cid in ACCOUNT_PRIMARY_CONTACT.items():  # buyer contact shown on the account and used for PO correspondence
        if ctx["acct"].get(acct) and ctx["contact"].get(cid):
            body = {"emailaddress1": emails[cid]}
            L.bind(body, "account", "primarycontactid", "contacts", ctx["contact"][cid])
            L.soft_patch(f"primary contact {acct}", "accounts", ctx["acct"][acct], body)


ACCOUNT_PRIMARY_CONTACT = {"100245": "C-5001"}


def ensure_price_setup(L, ctx):
    print("unit group / price list")
    api = L.api
    sid = L.find("uomschedules", "uomscheduleid", "name", UNIT_GROUP)
    if not sid:
        sid = api.call("POST", "uomschedules?$select=uomscheduleid", {"name": UNIT_GROUP, "baseuomname": "Each"},
                       solution=False, prefer=True)["uomscheduleid"]
    ctx["uomschedule"] = sid
    ctx["uom"] = L.q(f"uoms?$select=uomid&$filter=_uomscheduleid_value eq {sid} and isschedulebaseuom eq true")[0]["uomid"]
    cur = L.q("organizations?$select=_basecurrencyid_value")[0]["_basecurrencyid_value"]
    ctx["pricelist"] = L.find("pricelevels", "pricelevelid", "name", PRICE_LIST) or api.call(
        "POST", "pricelevels?$select=pricelevelid",
        {"name": PRICE_LIST, "transactioncurrencyid@odata.bind": f"/transactioncurrencies({cur})"},
        solution=False, prefer=True)["pricelevelid"]


def load_products(L, ctx):
    print("products (tools, configurations, upgrade kits, software, service products/features) + parts")
    ensure_price_setup(L, ctx)
    t = "product"
    items = []
    for r in rows("products"):
        extra = {"lam_serviceproducttype": ch(t, "lam_serviceproducttype", r.get("svctype")),
                 "lam_contracttype": ch(t, "lam_contracttype", r.get("contracttype")),
                 "lam_commercialmodel": ch(t, "lam_commercialmodel", r.get("model")),
                 "lam_featurekind": ch(t, "lam_featurekind", r.get("featurekind")),
                 "lam_standardfeatures": r.get("std"), "lam_optionalfeatures": r.get("opt"), "lam_servicelevel": r.get("sl"),
                 "lam_unitduration": r.get("unit"), "lam_materialnumber": r.get("material"), "lam_configrules": r.get("rules"),
                 "lam_compatibleconfigs": r.get("compat"), "lam_kitprocedure": r.get("kitproc"),
                 "lam_qtyperyear": int(r["qtyyear"]) if r.get("qtyyear") else None,
                 "lam_unitcostlow": num(r.get("costlow")), "lam_unitcosthigh": num(r.get("costhigh")),
                 "lam_valuemodel": r.get("valuemodel") or None, "description": r.get("costmodel") or None,
                 "lam_lifecyclestatus": ch(t, "lam_lifecyclestatus", r.get("lifecycle")) if r.get("lifecycle") else None,
                 "validtodate": d(r.get("validto")) if r.get("validto") else None}
        items.append((r["sku"], r["name"], r["type"], r["list_price"], r["cost"], extra))
    for r in rows("parts"):
        items.append((r["part"], r["desc"], "Part", r["price"], r["cost"], {
            "lam_alternates": r["alternates"], "lam_spareeligible": yes(r["spare_eligible"]), "lam_plants": r["plants"],
            "lam_lifecyclestatus": ch(t, "lam_lifecyclestatus", r["lifecycle"]), "lam_leadtimedays": int(r["leadtime"]) if r.get("leadtime") else None,
            "lam_traderestriction": r.get("trade"), "description": r["note"]}))
    for sku, name, ptype, price, cost, extra in items:
        body = {"name": name, "productnumber": sku, "quantitydecimal": 2 if ptype == "Service Product" else 0,
                "lam_producttype": ch(t, "lam_producttype", ptype),
                "msdyn_fieldserviceproducttype": {"Part": 690970000, "Service Product": 690970002}.get(ptype, 690970001),
                "lam_unitcost": num(cost), "standardcost": num(cost), "price": num(price), **extra,
                "defaultuomscheduleid@odata.bind": f"/uomschedules({ctx['uomschedule']})",
                "defaultuomid@odata.bind": f"/uoms({ctx['uom']})"}
        pid = L.upsert(f"product {sku}", t, "products", "productid", "productnumber", sku, body)
        ctx["prod"][sku] = pid
        if not pid:
            continue
        try:  # products are created in Draft; publish so they can be quoted
            L.api.call("POST", f"products({pid})/Microsoft.Dynamics.CRM.PublishProductHierarchy", {}, solution=False)
        except RuntimeError:
            pass
        # every product needs a price list item (0 when negotiated) or order lines price to zero even when overridden
        if not L.q(f"productpricelevels?$select=productpricelevelid&$filter=_productid_value eq {pid}"
                   f" and _pricelevelid_value eq {ctx['pricelist']}"):
            try:
                L.api.call("POST", "productpricelevels", {
                    "pricelevelid@odata.bind": f"/pricelevels({ctx['pricelist']})",
                    "productid@odata.bind": f"/products({pid})", "uomid@odata.bind": f"/uoms({ctx['uom']})",
                    "amount": num(price) or 0}, solution=False)
            except RuntimeError as e:
                L.fail.append((f"price {sku}", str(e)[:300]))
    # self-references need both products to exist
    for r in rows("products"):
        if r.get("toolmodel") and ctx["prod"].get(r["sku"]):
            body = {}
            L.bind(body, t, "lam_toolmodel", "products", ctx["prod"].get(r["toolmodel"]))
            if r.get("supersededby"):
                L.bind(body, t, "lam_supersededby", "products", ctx["prod"].get(r["supersededby"]))
            L.soft_patch(f"tool model {r['sku']}", "products", ctx["prod"][r["sku"]], body)
    for r in rows("parts"):
        body = {}
        L.bind(body, t, "lam_supersededby", "products", ctx["prod"].get(r["supersededby"]))
        L.bind(body, t, "lam_fru", "products", ctx["prod"].get(r["fru"]))
        if body:
            L.soft_patch(f"part links {r['part']}", "products", ctx["prod"].get(r["part"]), body)


CUSTOMER_REQUEST_ADDRESS_FIELDS = (
    "address1_name", "address1_line1", "address1_city", "address1_postalcode",
    "address2_name", "address2_line1", "address2_city", "address2_postalcode", "address2_country",
)


def load_leads(L, ctx):
    print("new customer requests -> leads")
    t = "lead"
    for r in rows("customer_requests"):
        body = {"subject": f"New customer request {r['key']}: {r['name']}", "companyname": r["name"], "lastname": "Requestor",
                "address1_country": r["country"], "lam_aliases": r["aliases"],
                "lam_requeststatus": ch(t, "lam_requeststatus", r["status"]), "lam_mdmrequestid": r["key"],
                "lam_requestedby": r["requestedby"], "lam_requesteddate": d(r["requested"]),
                "lam_duplicatecheckresult": r["dupresult"], "lam_sanctionsresult": ch(t, "lam_sanctionsresult", r["sanctions"]),
                "lam_currentapprover": r["approver"], "description": r["note"]}
        body.update({field: r.get(field) or None for field in CUSTOMER_REQUEST_ADDRESS_FIELDS})
        L.bind(body, t, "lam_duplicateof", "accounts", ctx["acct"].get(r["duplicateof"]))
        L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(r["resulting"]))
        lid = L.upsert(r["key"], t, "leads", "leadid", "lam_mdmrequestid", r["key"], body)
        if lid:
            for log in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_lead_value eq {lid}"
                           " and (lam_operation eq 'CustomerRequest' or lam_operation eq 'ActivateCustomer')"):
                L.api.call("DELETE", f"lam_integrationlogs({log['lam_integrationlogid']})", solution=False)
                print(f"  deleted prior-run MDM result for {r['key']}")
    # Requests raised live in Scene 1.6 (not in the seed) are removed, with any prospect account MDM created for them.
    # A live request saved without a Request ID still has a request status, so match on either.
    keys = {r["key"] for r in rows("customer_requests")}
    seeded = {r["key"] for r in rows("accounts")}
    gone = set()
    for ld in L.q("leads?$select=leadid,lam_mdmrequestid,_parentaccountid_value&$filter=lam_mdmrequestid ne null or lam_requeststatus ne null"):
        if ld.get("lam_mdmrequestid") in keys:
            continue
        ld["lam_mdmrequestid"] = ld.get("lam_mdmrequestid") or f"(no request ID) {ld['leadid']}"
        aid = ld.get("_parentaccountid_value")
        try:
            L.api.call("DELETE", f"leads({ld['leadid']})", solution=False)
            print(f"  deleted live request {ld['lam_mdmrequestid']}")
            if aid and aid not in gone:  # several live requests can share one prospect
                a = L.api.call("GET", f"accounts({aid})?$select=lam_mdmid,name", solution=False)
                if a.get("lam_mdmid") not in seeded:
                    L.api.call("DELETE", f"accounts({aid})", solution=False)
                    gone.add(aid)
                    print(f"  deleted live prospect account {a.get('name')}")
        except Exception as e:  # keep the reset going
            L._failed(f"delete {ld['lam_mdmrequestid']}", e)


def load_agreements(L, ctx):
    print("contracts -> agreements")
    t = "msdyn_agreement"
    for r in rows("agreements"):
        aid = ctx["acct"].get(r["account"])
        body = {"msdyn_name": r["contract"], "lam_contractnumber": r["contract"],
                "msdyn_startdate": r["start"] or "2026-01-01", "msdyn_enddate": r["end"] or "2030-12-31",
                "lam_agreedstart": r["start"] or "2026-01-01", "lam_contracttype": ch(t, "lam_contracttype", r["type"]),
                "lam_commercialmodel": ch(t, "lam_commercialmodel", r["model"]), "lam_coveredtools": r["tools"],
                "lam_paymentterms": r.get("paymentterms"), "lam_signoffrequired": yes(r.get("signoff")),
                "lam_servicelevel": r.get("sl"), "lam_renewalwindowstart": d(r.get("renewal")),
                "msdyn_description": r.get("note")}
        L.bind(body, t, "msdyn_serviceaccount", "accounts", aid)
        L.bind(body, t, "msdyn_billingaccount", "accounts", aid)
        L.bind(body, t, "msdyn_pricelist", "pricelevels", pricelist_for(L, ctx, r["account"]))
        L.bind(body, t, "lam_serviceproduct", "products", ctx["prod"].get(r["product"]))
        rid = L.upsert(r["contract"], t, "msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", r["contract"], body)
        ctx["agr"][r["contract"]] = rid
        if r["status"] in AGR_STATUS and r["status"] != "Estimate":
            L.soft_patch(f"agreement {r['contract']} status", "msdyn_agreements", rid, {"msdyn_systemstatus": AGR_STATUS[r["status"]]})


def load_assets(L, ctx):
    print("installed tools -> customer assets")
    t = "msdyn_customerasset"
    names = {r["sku"]: r["name"] for r in rows("products")}
    for r in rows("assets"):
        body = {"msdyn_name": f"{r['equipmentid']} - {names.get(r['model'], r['model'])}", "lam_equipmentid": r["equipmentid"],
                "lam_serial": r["serial"], "lam_configasshipped": r.get("cfg_shipped"), "lam_configasmaintained": r.get("cfg_maint"),
                "lam_asmaintainedbom": r.get("bom"), "lam_installedupgrades": r.get("upgrades"), "lam_installdate": d(r.get("install")),
                "lam_warrantyend": d(r.get("warranty_end")), "lam_toolstatus": ch(t, "lam_toolstatus", r.get("status")),
                "lam_originalfid": r.get("fid"), "lam_application": r.get("application")}
        L.bind(body, t, "msdyn_account", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get(r["fab"]))
        L.bind(body, t, "msdyn_product", "products", ctx["prod"].get(r["model"]))
        L.bind(body, t, "lam_agreement", "msdyn_agreements", ctx["agr"].get(r.get("contract")))
        ctx["asset"][r["equipmentid"]] = L.upsert(f"asset {r['equipmentid']}", t, "msdyn_customerassets", "msdyn_customerassetid",
                                                  "lam_equipmentid", r["equipmentid"], body)


def scene_deal_approval_baseline(r):
    """The pre-demo approvals for Deal 70001, not decisions made during the demo."""
    value, cost, discount = num(r.get("approvedvalue")), num(r.get("costatapproval")), num(r.get("discountmax"))
    if not value or value <= 0 or cost is None or discount is None:
        raise RuntimeError(f"Cannot seed approvals for deal {r['oppid']}: approved value/cost/discount missing")
    inputs = {
        "Business development": {"Discount": discount},
        "Financial ADM": {"Deal Value": value, "Margin": round((value - cost) / value * 100, 2)},
    }
    return {"roles": {role: {"inputs": watched, "approvedOn": None,
                            "approver": f"{role} (seeded demo baseline)"} for role, watched in inputs.items()},
            "pending": [], "reason": "Previously approved before the demo (seeded baseline)"}


def seed_scene_deal_approval_history(L, rid, r):
    """Restore the visible pre-demo history without changing the current deal approval."""
    if not rid:
        raise RuntimeError(f"Cannot seed approvals for deal {r['oppid']}: opportunity missing")
    snapshot = scene_deal_approval_baseline(r)
    for role, approval in snapshot["roles"].items():
        name = f"Seeded approval {r['oppid']} - {role}"
        summary = "; ".join(f"{key}: {value:g}%" if key in ("Discount", "Margin") else f"{key}: ${value:,.0f}"
                            for key, value in approval["inputs"].items())
        body = {"lam_name": name, "lam_operation": "RequestApproval",
                "lam_system": ch("lam_integrationlog", "lam_system", "Power Automate Approvals"),
                "lam_direction": ch("lam_integrationlog", "lam_direction", "Outbound"),
                "lam_logstatus": ch("lam_integrationlog", "lam_logstatus", "Completed"),
                "lam_opportunity@odata.bind": f"/opportunities({rid})",
                "lam_endpoint": "Seeded pre-demo baseline; no approval flow sent",
                "lam_request": json.dumps({"role": role, "inputs": approval["inputs"], "changed": [],
                                           "source": "Seeded pre-demo baseline"}, indent=1),
                "lam_response": json.dumps({"outcome": "Approve", "source": "Seeded pre-demo baseline",
                                            "comments": "Historical demo state, not a new approval or a named person's decision."}, indent=1),
                "lam_businessstate": f"Approved before demo (seeded baseline) - {role}. {summary}"}
        escaped = name.replace("'", "''")
        log_id = L.upsert_where(name, "lam_integrationlogs", "lam_integrationlogid",
                                f"_lam_opportunity_value eq {rid} and lam_name eq '{escaped}'", body)
        if not log_id:
            raise RuntimeError(f"Could not seed approval history for deal {r['oppid']}: {role}")
    return snapshot


def seed_scene_deal_approvals(L, rid, r):
    """Restore visible history and the matching role snapshots without sending approvals."""
    snapshot = seed_scene_deal_approval_history(L, rid, r)
    L.api.call("PATCH", f"opportunities({rid})", {
        "lam_approvalsnapshot": json.dumps(snapshot, indent=1),
        "lam_approvalroute": " -> ".join(snapshot["roles"]),
        "lam_gatestatus": "Previously approved by Business development (discount) and Financial ADM (value and margin); seeded demo baseline.",
    }, solution=False)


def reset_scene_deal(L, rid, r):
    """Restore the Scene 1 deal approval baseline, including prior-run history."""
    if not rid:
        raise RuntimeError(f"Cannot reset scene deal {r['oppid']}: opportunity missing")
    body = {key: num(r.get(col)) for key, col in (
        ("estimatedvalue", "value"), ("lam_approveddealvalue", "approvedvalue"), ("lam_margin", "margin"),
        ("lam_costsnapshot", "costsnapshot"), ("lam_costatapproval", "costatapproval"),
        ("lam_costdifference", "costdifference"), ("lam_discountmax", "discountmax"))}
    body.update(lam_paymentterms=r.get("paymentterms"), lam_approvalroute=r.get("approvalroute"),
                lam_dealstatus=ch("opportunity", "lam_dealstatus", r["dealstatus"]),
                lam_approvalsnapshot=None, lam_gatestatus=None, lam_bookedvalue=None, lam_dealdesksummary=None)
    L.api.call("PATCH", f"opportunities({rid})", body, solution=False)
    ops = " or ".join(f"lam_operation eq '{op}'" for op in ("GetCost", "SubmitDeal", "RequestApproval", "Decide"))
    for log in L.q("lam_integrationlogs?$select=lam_integrationlogid&$filter="
                   f"_lam_opportunity_value eq {rid} and ({ops} or startswith(lam_operation,'S1B'))"):
        L.api.call("DELETE", f"lam_integrationlogs({log['lam_integrationlogid']})", solution=False)
    for es, pk, col, flt in (
        ("annotations", "annotationid", "_objectid_value", "contains(subject,'added to deal')"),
        ("tasks", "activityid", "_regardingobjectid_value", "startswith(subject,'FYI')"),
    ):
        for row in L.q(f"{es}?$select={pk}&$filter={col} eq {rid} and {flt}"):
            L.api.call("DELETE", f"{es}({row[pk]})", solution=False)
    seed_scene_deal_approvals(L, rid, r)


def load_opps(L, ctx):
    print("opportunities (strategic, deal, FID/CID transactions, placeholder, VPA)")
    t = "opportunity"
    data = rows("opportunities")
    for r in data:
        g = r.get
        body = {"name": r["name"], "lam_oppid": r["oppid"], "lam_opptype": ch(t, "lam_opptype", r["opptype"]),
                "lam_transactiontype": ch(t, "lam_transactiontype", g("txntype")),
                "lam_opportunitytype": ch(t, "lam_opportunitytype", g("opportunitytype")),
                "lam_stage": ch(t, "lam_stage", g("stage")), "lam_node": g("node"), "lam_application": g("application"),
                "estimatedvalue": num(g("value")), "closeprobability": int(g("probability")) if g("probability") else None,
                "msdyn_forecastcategory": FORECAST.get(g("forecast")), "lam_publishedcategory": PUBLISHED.get(FORECAST.get(g("forecast"))),
                "lam_bookedvalue": num(g("bookedvalue")),
                "lam_committedvolume": int(g("committedvolume")) if g("committedvolume") else None,
                "lam_bookedvolume": int(g("bookedvolume")) if g("bookedvolume") else None,
                "lam_remainingvolume": int(g("remainingvolume")) if g("remainingvolume") else None,
                "lam_dealtype": ch(t, "lam_dealtype", g("dealtype")), "lam_dealstatus": ch(t, "lam_dealstatus", g("dealstatus")),
                "lam_approveddealvalue": num(g("approvedvalue")), "lam_margin": num(g("margin")),
                "lam_approvalroute": g("approvalroute"), "lam_paymentterms": g("paymentterms"),
                "lam_costsnapshot": num(g("costsnapshot")), "lam_costatapproval": num(g("costatapproval")),
                "lam_costdifference": num(g("costdifference")),
                "lam_proposalid": g("proposalid"), "lam_proposalround": int(g("proposalround")) if g("proposalround") else None,
                "lam_proposalquotes": g("proposalquotes"), "lam_proposalreleased": d(g("proposalreleased")),
                "lam_customerrequesteddate": d(g("reqdate")), "lam_committedshipdate": d(g("shipdate")),
                "lam_contractref": g("contractref"), "lam_contractstart": d(g("contractstart")),
                "lam_contractmonths": int(g("contractmonths")) if g("contractmonths") else None,
                "lam_newrenewal": ch(t, "lam_newrenewal", g("newrenewal")), "lam_forecastperiod": g("period"),
                "lam_region": ch(t, "lam_region", g("region")), "lam_contracttype": ch(t, "lam_contracttype", g("contracttype")),
                "lam_pricemin": num(g("pricemin")), "lam_pricemax": num(g("pricemax")),
                "lam_discountmin": num(g("discountmin")), "lam_discountmax": num(g("discountmax")),
                "lam_margintarget": num(g("margintarget")), "lam_termstart": d(g("termstart")), "lam_termend": d(g("termend")),
                "lam_refurbished": ch(t, "lam_refurbished", g("refurbished")), "lam_originalappnodefab": g("originalappnodefab"),
                "lam_productbu": g("productbu"), "lam_targetconfiguration": g("targetconfig"),
                "lam_withconfiguration": ch(t, "lam_withconfiguration", g("withconfig")),
                "lam_upgradelocation": ch(t, "lam_upgradelocation", g("upgradelocation")),
                "lam_evaluationterms": g("evalterms"), "lam_acceptancewindowend": d(g("acceptanceend")),
                "lam_extensionend": d(g("extensionend")), "lam_slottingapproval": ch(t, "lam_slottingapproval", g("slotting")),
                "lam_shippingapproval": ch(t, "lam_shippingapproval", g("shipping")),
                "lam_acceptanceresult": ch(t, "lam_acceptanceresult", g("acceptance")),
                "lam_evaloutcome": ch(t, "lam_evaloutcome", g("outcome")), "lam_buyoutpo": g("buyoutpo"),
                "lam_subscriptionmonths": int(g("subscriptionmonths")) if g("subscriptionmonths") else None,
                "lam_orderreference": g("orderref"), "lam_licensekeys": g("licensekeys"),
                "lam_renewaluplift": num(g("renewaluplift")), "lam_discounttier": g("discounttier"),
                "description": f"Owner: {g('owner')}" if g("owner") else None}
        L.bind(body, t, "customerid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "parentaccountid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
        L.bind(body, t, "lam_functionallocation", "msdyn_functionallocations", ctx["fab"].get(g("fab")))
        L.bind(body, t, "lam_shipto", "msdyn_functionallocations", ctx["fab"].get(g("shipto")))
        L.bind(body, t, "parentcontactid", "contacts", ctx["contact"].get(g("buyer")))
        L.bind(body, t, "lam_installedasset", "msdyn_customerassets", ctx["asset"].get(g("installed")))
        L.bind(body, t, "lam_existingagreement", "msdyn_agreements", ctx["agr"].get(g("existing")))
        L.bind(body, t, "lam_serviceproduct", "products", ctx["prod"].get(g("serviceproduct")))
        if g("txntype") == "Evaluation":  # clear the outcome first so the webhook never sees "Buy-out" with acceptance reset (stray guard task)
            for ex in L.q(f"opportunities?$select=opportunityid&$filter=lam_oppid eq '{r['oppid']}' and lam_evaloutcome ne null"):
                L.soft_patch(f"pre-reset eval {r['oppid']}", "opportunities", ex["opportunityid"], {"lam_evaloutcome": None})
        ctx["opp"][r["oppid"]] = L.upsert(r["oppid"], t, "opportunities", "opportunityid", "lam_oppid", r["oppid"], body)
        if g("forecast"):  # demo reset: clear the Scene 1.6b publication history
            L.soft_patch(f"reset forecast publication {r['oppid']}", "opportunities", ctx["opp"][r["oppid"]], {"lam_forecastpublished": None})
        if r["oppid"] == "70001":
            reset_scene_deal(L, ctx["opp"][r["oppid"]], r)
        elif r["opptype"] in ("Deal", "Volume Purchase Agreement"):  # demo reset: approval engine state is not in the CSV, so clear it explicitly
            L.soft_patch(f"reset approvals {r['oppid']}", "opportunities", ctx["opp"][r["oppid"]],
                         {"lam_approvalsnapshot": None, "lam_gatestatus": None})
        if g("txntype") in ("Evaluation", "Software"):  # demo reset (Act II 2.3/2.4): clear what the integration service writes back
            clear = {c: None for c, k in (("lam_evaloutcome", "outcome"), ("lam_buyoutpo", "buyoutpo"), ("lam_returnref", "returnref"),
                                          ("lam_licensekeys", "licensekeys"), ("lam_orderreference", "orderref")) if not g(k)}
            if not g("renewal"):
                clear["lam_renewalopportunity@odata.bind"] = None
            L.soft_patch(f"reset eval/software {r['oppid']}", "opportunities", ctx["opp"][r["oppid"]], clear)
            for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {ctx['opp'][r['oppid']]} and startswith(subject,'Eval ')"):
                L.api.call("DELETE", f"tasks({tk['activityid']})", solution=False)
    seeded = {r["oppid"] for r in data}
    for o in L.q("opportunities?$select=opportunityid,lam_oppid&$filter=startswith(name,'Software renewal')"):
        if o.get("lam_oppid") not in seeded:  # renewal opportunities created at software booking (Scene 2.4)
            L.api.call("DELETE", f"opportunities({o['opportunityid']})", solution=False)
            print(f"  deleted service-created renewal {o.get('lam_oppid')}")
    for r in data:  # links between opportunities need both ends
        body = {}
        L.bind(body, t, "lam_parentopportunity", "opportunities", ctx["opp"].get(r.get("parent")))
        L.bind(body, t, "lam_deal", "opportunities", ctx["opp"].get(r.get("deal")))
        L.bind(body, t, "lam_renewalopportunity", "opportunities", ctx["opp"].get(r.get("renewal")))
        if body:
            L.soft_patch(f"opp links {r['oppid']}", "opportunities", ctx["opp"].get(r["oppid"]), body)
    print("opportunity toolset lines")
    prices = {r["sku"]: r["list_price"] for r in rows("products")}
    for r in rows("opportunity_lines"):
        oid, pid = ctx["opp"].get(r["oppid"]), ctx["prod"].get(r["product"])
        if not (oid and pid):
            continue
        body = {"quantity": float(r["qty"]), "ispriceoverridden": True, "priceperunit": num(prices.get(r["product"])) or 0,
                "lam_toolset": int(r["toolset"]), "lam_equipmentids": r["equipmentids"],
                "lam_toolconfiguration": r["config"], "lam_application": r["application"],
                "opportunityid@odata.bind": f"/opportunities({oid})", "productid@odata.bind": f"/products({pid})",
                "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        L.upsert_where(f"opp line {r['oppid']}/{r['toolset']}", "opportunityproducts", "opportunityproductid",
                       f"_opportunityid_value eq {oid} and lam_toolset eq {int(r['toolset'])}", body)


def load_slot_requests(L, ctx):
    """Restore the seeded examples and remove prior-run slots only on their opportunities."""
    data = rows("slot_requests")
    keep = {r["id"] for r in data}
    for oppid in dict.fromkeys(r["oppid"] for r in data):
        oid = ctx["opp"].get(oppid)
        if not oid:
            raise RuntimeError(f"Cannot reset slot requests: opportunity {oppid} is missing.")
        for slot in L.q(f"lam_slotrequests?$select=lam_slotrequestid,lam_name&$filter=_lam_opportunity_value eq {oid}"):
            if slot.get("lam_name") in keep:
                continue
            sid = slot["lam_slotrequestid"]
            for es, pk, lookup in (("lam_integrationlogs", "lam_integrationlogid", "_lam_slotrequest_value"),
                                   ("tasks", "activityid", "_regardingobjectid_value"),
                                   ("annotations", "annotationid", "_objectid_value")):
                for child in L.q(f"{es}?$select={pk}&$filter={lookup} eq {sid}"):
                    L.api.call("DELETE", f"{es}({child[pk]})", solution=False)
            # The quote relationship's RemoveLink delete rule also handles read-only, closed quotes.
            L.api.call("DELETE", f"lam_slotrequests({sid})", solution=False)
            print(f"  deleted prior-run slot {slot.get('lam_name')} on {oppid}")
    t = "lam_slotrequest"
    for r in data:
        body = {"lam_name": r["id"], "lam_requesteddate": d(r["reqdate"]), "lam_committedshipdate": d(r["shipdate"]),
                "lam_buildlocation": r["location"], "lam_slotstatus": ch(t, "lam_slotstatus", r["status"]),
                "lam_approveddate": d(r["approved"])}
        L.bind(body, t, "lam_opportunity", "opportunities", ctx["opp"].get(r["oppid"]))
        L.bind(body, t, "lam_quote", "quotes", ctx["quote"].get(r["quote"]))
        sid = L.upsert(r["id"], t, "lam_slotrequests", "lam_slotrequestid", "lam_name", r["id"], body)
        for v in ("400123_v1", "400123_v2", "400123_v3"):
            b = {}
            L.bind(b, "quote", "lam_slotrequest", "lam_slotrequests", sid)
            L.soft_patch(f"slot on {v}", "quotes", ctx["quote"].get(v), b)


def load_quotes(L, ctx):
    print("quotes (versions) + lines + spares forecast lines + slot request")
    t = "quote"
    # The CPQ configurator schema (lam_cfgdata, config status Incomplete) is only in orgs where provision_cpq.py ran
    cpq = L.api.exists("EntityDefinitions(LogicalName='quote')/Attributes(LogicalName='lam_cfgdata')")
    for r in rows("quotes"):
        g = r.get
        if g("cfgdata") and not cpq:
            continue
        body = {"name": f"Quote {r['version']}", "lam_quoteversionid": r["version"],
                "lam_versiontype": ch(t, "lam_versiontype", r["versiontype"]), "lam_isprimary": yes(r["primary"]),
                "lam_configuration": g("config"), "lam_approvedby": g("approvedby"), "lam_approveddate": d(g("approved")),
                "lam_releaseddate": d(g("released")), "lam_changesfromprevious": g("changes"),
                "effectivefrom": d(g("start")), "effectiveto": d(g("end")),
                "lam_contractmonths": int(g("months")) if g("months") else None, "lam_serviceorderno": g("serviceorder"),
                "lam_configstatus": ch(t, "lam_configstatus", "Incomplete" if g("cfgdata") else "Not Checked"),
                "description": g("note")}
        L.bind(body, t, "customerid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "opportunityid", "opportunities", ctx["opp"].get(r["oppid"]))
        L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
        L.bind(body, t, "lam_agreement", "msdyn_agreements", ctx["agr"].get(g("contract")))
        ctx["quote"][r["version"]] = L.upsert(r["version"], t, "quotes", "quoteid", "lam_quoteversionid", r["version"], body,
                                              create_only={"quotenumber": r["number"] if r["rev"] == "1" else f"{r['number']}-{r['rev']}",
                                                           "overriddencreatedon": g("createdon")})
        L.soft_patch(f"reset VC result {r['version']}", "quotes", ctx["quote"][r["version"]],
                     {"lam_configresult": None, "paymenttermscode": None, **({"lam_cfgdata": g("cfgdata") or None} if cpq else {})})
    from seed_ext.s3_spares import QUOTE as S3_SPARES_QUOTE
    seeded_q = set(ctx["quote"]) | {S3_SPARES_QUOTE}
    for q in L.q("quotes?$select=quoteid,lam_quoteversionid,statecode&$filter=lam_quoteversionid ne null"):
        if q["lam_quoteversionid"] not in seeded_q and q.get("statecode") == 0:  # versions made in the demo (New Version, Scene 2.5)
            try:
                L.api.call("DELETE", f"quotes({q['quoteid']})", solution=False)
                print(f"  deleted demo quote version {q['lam_quoteversionid']}")
            except RuntimeError as e:
                print(f"  WARN could not delete {q['lam_quoteversionid']}: {str(e)[:150]}")
    t = "quotedetail"
    for r in rows("quote_lines"):
        g = r.get
        qid, pid = ctx["quote"].get(r["version"]), ctx["prod"].get(r["product"])
        if not (qid and pid):
            continue
        body = {"lineitemnumber": int(r["line"]), "quantity": float(r["qty"]), "ispriceoverridden": True, "priceperunit": num(r["price"]),
                "lam_listprice": num(r["listprice"]),
                "lam_targetprice": num(g("target")), "lam_targetpricesource": g("targetsource"), "lam_pricerounds": g("rounds"),
                "lam_offeredprice": num(g("offered")), "lam_finalprice": num(g("final")), "lam_discountpct": num(g("discountpct")),
                "lam_overrideapprover": g("overrideapprover"), "lam_pricereason": g("reason"),
                "lam_pricemethod": ch(t, "lam_pricemethod", "Override") if g("overrideapprover") else None,
                "lam_creditamount": num(g("credit")), "lam_credittype": g("credittype"), "lam_coveredtool": g("coveredtool"),
                "lam_commercialmodel": ch(t, "lam_commercialmodel", g("model")), "lam_standardfeatures": g("std"),
                "lam_optionalfeatures": g("opt"), "lam_servicelevel": g("sl"), "lam_contractpriceterms": g("contractprice"),
                "lam_toolset": int(g("toolset")) if g("toolset") else None, "lam_equipmentids": g("equipmentids"),
                "lam_toolconfiguration": g("config"), "lam_application": g("application"),
                "description": f"List price {r['listprice']}",
                "quoteid@odata.bind": f"/quotes({qid})", "productid@odata.bind": f"/products({pid})",
                "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        ctx["qline"][(r["version"], r["line"])] = L.upsert_where(
            f"quote line {r['version']}/{r['line']}", "quotedetails", "quotedetailid",
            f"_quoteid_value eq {qid} and lineitemnumber eq {int(r['line'])}", body)
        clear = {"lam_refurbished": yes(g("refurb"))}  # demo reset: SAP VC check (Act II) writes these
        if not g("target"):
            clear.update(lam_targetprice=None, lam_targetpricesource=None)
        if not g("discountpct"):
            clear["lam_discountpct"] = None
        L.soft_patch(f"reset VC fields {r['version']}/{r['line']}", "quotedetails", ctx["qline"][(r["version"], r["line"])], clear)
    # Configure System tab (Mach IQ quotes) writes its own lines on Apply; drop them so the quote returns to its seeded lines
    for v in {r["version"] for r in rows("quotes") if g_cfg(r)}:
        keep = {int(r["line"]) for r in rows("quote_lines") if r["version"] == v}
        if ctx["quote"].get(v):
            for ln in L.q(f"quotedetails?$select=quotedetailid,lineitemnumber&$filter=_quoteid_value eq {ctx['quote'][v]}"):
                if ln.get("lineitemnumber") not in keep:
                    L.api.call("DELETE", f"quotedetails({ln['quotedetailid']})", solution=False)
                    print(f"  deleted configured line {v}/{ln.get('lineitemnumber')}")
    for r in rows("quotes"):  # IB data steward tasks raised by the upgrade check (Scene 2.2)
        oid = ctx["opp"].get(r["oppid"])
        if oid:
            for tk in L.q(f"tasks?$select=activityid&$filter=_regardingobjectid_value eq {oid} and startswith(subject,'IB data steward')"):
                L.api.call("DELETE", f"tasks({tk['activityid']})", solution=False)
    t = "lam_sparesforecastline"
    for r in rows("spares_forecast_lines"):
        name = f"{r['quote']} {r['part']}"
        body = {"lam_name": name, "lam_historyqty": int(r["history"]), "lam_forecastqty": int(r["forecast"]),
                "lam_currentprice": num(r["current"]), "lam_contractprice": num(r["contract"]), "lam_unitcost": num(r["cost"]),
                "lam_onsiteconsignment": yes(r["consignment"])}
        L.bind(body, t, "lam_quote", "quotes", ctx["quote"].get(r["quote"]))
        L.bind(body, t, "lam_product", "products", ctx["prod"].get(r["part"]))
        L.bind(body, t, "lam_shipto", "msdyn_functionallocations", ctx["fab"].get(r["shipto"]))
        L.bind(body, t, "lam_asset", "msdyn_customerassets", ctx["asset"].get(r["asset"]))
        L.upsert(name, t, "lam_sparesforecastlines", "lam_sparesforecastlineid", "lam_name", name, body)
    load_slot_requests(L, ctx)

    from seed_ext.s3_spares import seed as seed_s3_spares
    seed_s3_spares(L, ctx)


def load_cases(L, ctx):
    print("cases (spares, NSR, alarm)")
    t = "incident"
    for r in rows("cases"):
        g = r.get
        body = {"title": r["title"], "lam_caseid": r["caseid"], "lam_casetype": ch(t, "lam_casetype", r["type"]),
                "lam_urgency": ch(t, "lam_urgency", r["urgency"]), "caseorigincode": ORIGIN.get(r["channel"]),
                "lam_intent": g("intent"), "lam_approver": g("approver"), "lam_approvedprice": num(g("approvedprice")),
                "lam_approvalstatus": ch(t, "lam_approvalstatus", g("approval")), "lam_alarmid": g("alarmid"),
                "lam_alarmcode": g("alarmcode"), "lam_alarmtime": g("alarmtime"), "lam_serviceassets": g("serviceassets"),
                "description": f"Raised by: {g('raised')}" if g("raised") else None}
        L.bind(body, t, "customerid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "primarycontactid", "contacts", ctx["contact"].get(g("contact")))
        L.bind(body, t, "lam_asset", "msdyn_customerassets", ctx["asset"].get(g("asset")))
        L.bind(body, t, "lam_opportunity", "opportunities", ctx["opp"].get(g("oppid")))
        if r["caseid"] == "NSR-3101":
            L.bind(body, t, "lam_quotedetail", "quotedetails", ctx["qline"].get(("400123_v3", "2")))
        ctx["case"][r["caseid"]] = L.upsert(f"case {r['caseid']}", t, "incidents", "incidentid", "lam_caseid", r["caseid"], body,
                                            create_only={"ticketnumber": r["caseid"]})


def load_orders(L, ctx):
    print("orders (tool SO, spares, blanket) + lines + shipments + order changes")
    t = "salesorder"
    for r in rows("orders"):
        g = r.get
        body = {"name": f"Order {r['order']}", "lam_sapsoid": r["order"], "lam_ordertype": ch(t, "lam_ordertype", r["type"]),
                "lam_orderstatus": ch(t, "lam_orderstatus", g("status")), "lam_bookedtermsapplied": yes(g("termsapplied")),
                "lam_releaseddate": d(g("released")), "lam_channel": ch(t, "lam_channel", g("channel")),
                "lam_urgency": ch(t, "lam_urgency", g("urgency")), "lam_incoterms": ch(t, "lam_incoterms", g("incoterms")),
                "paymenttermscode": PAYTERMS.get(g("paymentterms")), "lam_customerpo": g("customerpo"),
                "lam_validityend": d(g("validity")), "description": g("note")}
        L.bind(body, t, "customerid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "pricelevelid", "pricelevels", ctx.get("pricelist"))
        L.bind(body, t, "opportunityid", "opportunities", ctx["opp"].get(g("oppid")))
        L.bind(body, t, "quoteid", "quotes", ctx["quote"].get(g("quote")))
        L.bind(body, t, "lam_shipto", "msdyn_functionallocations", ctx["fab"].get(g("shipto")))
        L.bind(body, t, "lam_case", "incidents", ctx["case"].get(g("case")))
        L.bind(body, t, "lam_buyer", "contacts", ctx["contact"].get(g("buyer")))
        ctx["order"][r["order"]] = L.upsert(f"order {r['order']}", t, "salesorders", "salesorderid", "lam_sapsoid", r["order"], body,
                                            create_only={"ordernumber": r["order"]})
    t = "salesorderdetail"
    for r in rows("order_lines"):
        oid, pid = ctx["order"].get(r["order"]), ctx["prod"].get(r["part"])
        if not (oid and pid):
            continue
        body = {"lineitemnumber": int(r["line"]), "quantity": float(r["qty"]), "ispriceoverridden": True, "priceperunit": num(r["price"]),
                "requestdeliveryby": d(r["requested"]), "lam_commitdate": d(r["commit"]),
                "lam_pricesource": ch(t, "lam_pricesource", r["pricesource"]), "lam_entitlementresult": r["entitlement"],
                "lam_linestatus": ch(t, "lam_linestatus", r["status"]),
                "salesorderid@odata.bind": f"/salesorders({oid})", "productid@odata.bind": f"/products({pid})",
                "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        L.bind(body, t, "lam_agreement", "msdyn_agreements", ctx["agr"].get(r["contract"]))
        L.upsert_where(f"order line {r['order']}/{r['line']}", "salesorderdetails", "salesorderdetailid",
                       f"_salesorderid_value eq {oid} and lineitemnumber eq {int(r['line'])}", body)
    t = "lam_shipment"
    for r in rows("shipments"):
        body = {"lam_name": r["id"], "lam_fromlocation": r["fromloc"], "lam_carrier": r["carrier"], "lam_tracking": r["tracking"],
                "lam_shipdate": d(r["shipdate"]), "lam_deliverydate": d(r["delivery"]),
                "lam_shipmentstatus": ch(t, "lam_shipmentstatus", r["status"])}
        L.bind(body, t, "lam_salesorder", "salesorders", ctx["order"].get(r["order"]))
        L.bind(body, t, "lam_shipto", "msdyn_functionallocations", ctx["fab"].get(r["shipto"]))
        L.upsert(f"shipment {r['id']}", t, "lam_shipments", "lam_shipmentid", "lam_name", r["id"], body)
    t = "task"
    for r in rows("order_changes"):
        subj = f"Order change {r['order']} line {r['line']}"
        body = {"subject": subj, "lam_exceptiontype": ch(t, "lam_exceptiontype", "Order Change"),
                "lam_changetype": ch(t, "lam_changetype", r["changetype"]), "lam_orderline": r["line"], "lam_impact": r["impact"],
                "lam_fees": ch(t, "lam_fees", r["fees"]), "lam_approval": ch(t, "lam_approval", r["approval"]),
                "lam_resolution": f"Status: {r['status']}"}
        L.bind(body, t, "regardingobjectid", "salesorders", ctx["order"].get(r["order"]), target="salesorder")
        L.upsert(subj, t, "tasks", "activityid", "subject", subj, body)


def load_bookings(L, ctx):
    """PO intake inbox (Scene 1.5). One booking per PO in Received status with the extracted PO data and the PO PDF.
    Re-running this step is the demo reset: it removes everything the PO intake agent produced and clears booked rollups."""
    print("PO intake inbox: bookings from po_documents.json (+ reset agent output)")
    path = os.path.join(SEED, "po_documents.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        docs = json.load(f)
    api, t = L.api, "lam_booking"
    pdfdir = os.path.join(os.path.dirname(__file__), "..", "data", "po")

    def delete_where(es, pk, flt):
        for r in L.q(f"{es}?$select={pk}&$filter={flt}"):
            try:
                api.call("DELETE", f"{es}({r[pk]})", solution=False)
            except RuntimeError as e:
                print(f"  warn delete {es}: {str(e)[:120]}")

    pos = {p["po"] for p in docs}
    for so in L.q("salesorders?$select=salesorderid,lam_customerpo,description&$filter=startswith(description,'Created from evaluation')"):
        api.call("DELETE", f"salesorders({so['salesorderid']})", solution=False)
        print(f"  deleted eval conversion order for PO {so.get('lam_customerpo')}")
    for b in L.q("lam_bookings?$select=lam_bookingid,lam_ponumber"):
        if b.get("lam_ponumber") not in pos:  # e.g. evaluation buy-out booking created by the SAP conversion (Scene 2.3)
            delete_where("lam_integrationlogs", "lam_integrationlogid", f"_lam_booking_value eq {b['lam_bookingid']}")
            api.call("DELETE", f"lam_bookings({b['lam_bookingid']})", solution=False)
            print(f"  deleted service-created booking for PO {b.get('lam_ponumber')}")
    for so in L.q("salesorders?$select=salesorderid,lam_customerpo,description&$filter=lam_customerpo ne null"):
        if so.get("lam_customerpo") in pos:
            if (so.get("description") or "").startswith("Created from PO intake"):
                api.call("DELETE", f"salesorders({so['salesorderid']})", solution=False)
                print(f"  deleted agent-created order for PO {so['lam_customerpo']}")
            else:
                api.call("PATCH", f"salesorders({so['salesorderid']})", {"lam_customerpo": None}, solution=False)
    for p in docs:
        for b in L.q(f"lam_bookings?$select=lam_bookingid&$filter=lam_ponumber eq '{p['po']}'"):
            bid = b["lam_bookingid"]
            delete_where("tasks", "activityid", f"_regardingobjectid_value eq {bid}")
            delete_where("lam_agentactions", "lam_agentactionid", f"_lam_booking_value eq {bid}")
            delete_where("lam_integrationlogs", "lam_integrationlogid", f"_lam_booking_value eq {bid}")
            delete_where("annotations", "annotationid", f"_objectid_value eq {bid}")
            api.call("DELETE", f"lam_bookings({bid})", solution=False)
    note_nav = L.nav("annotation", "objectid", "lam_booking")
    # Build the PO PDFs in memory from the seed: the copies in data/po sit in a OneDrive folder that can be mid-sync.
    sys.path.insert(0, pdfdir)
    import io
    from make_po_pdfs import cjk_font, render
    font = cjk_font()
    for p in docs:
        body = {"lam_name": f"PO {p['po']}", "lam_ponumber": p["po"], "lam_bookingstatus": ch(t, "lam_bookingstatus", "Received"),
                "lam_intakechannel": ch(t, "lam_intakechannel", p["channel"]), "lam_language": p["language"],
                "lam_poamount": p["total"], "lam_poquoteref": p.get("quoteRef") or p.get("vpaRef") or None,
                "lam_pooppref": p.get("oppRef") or None, "lam_poshipto": p.get("shipTo") or None,
                "lam_poextract": json.dumps(p, indent=1, ensure_ascii=False)}
        bid = L.upsert(f"PO {p['po']}", t, "lam_bookings", "lam_bookingid", "lam_ponumber", p["po"], body)
        if bid:
            buf = io.BytesIO()
            render(p, font, buf)
            api.call("POST", "annotations", {"subject": f"Customer PO {p['po']}", "filename": f"PO-{p['po']}.pdf",
                                             "mimetype": "application/pdf", "documentbody": base64.b64encode(buf.getvalue()).decode(),
                                             "notetext": f"Received via {p['channel']} ({p['format']}) from {p.get('buyer')}",
                                             f"{note_nav}@odata.bind": f"/lam_bookings({bid})"}, solution=False)
    print("  reset booked rollups, agreement volume and warranty entitlements")
    for r in rows("opportunities"):
        oid = ctx["opp"].get(r["oppid"])
        if not oid:
            continue
        body = {"lam_bookedvalue": num(r.get("bookedvalue"))}
        if r.get("bookedvolume"):
            body.update(lam_bookedvolume=int(r["bookedvolume"]), lam_remainingvolume=int(r["remainingvolume"]))
        L.soft_patch(f"reset {r['oppid']}", "opportunities", oid, body)
    for r in rows("entitlements"):
        eid = ctx["ent"].get(r["name"])
        if eid and r["type"] == "Warranty":
            L.soft_patch(f"draft {r['name']}", "entitlements", eid, {"statecode": 0, "statuscode": 0})


def load_entitlements(L, ctx):
    print("entitlements")
    t = "entitlement"
    for r in rows("entitlements"):
        body = {"name": r["name"], "startdate": r["start"], "enddate": r["end"], "description": r["coverage"],
                "lam_entitlementtype": ch(t, "lam_entitlementtype", r["type"]), "lam_servicelevel": r["sl"],
                "lam_includedlaborparts": r["included"]}
        L.bind(body, t, "customerid", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "lam_asset", "msdyn_customerassets", ctx["asset"].get(r["asset"]))
        L.bind(body, t, "lam_agreement", "msdyn_agreements", ctx["agr"].get(r["contract"]))
        L.soft_patch(f"draft {r['name']}", "entitlements", ctx["ent"].get(r["name"]), {"statecode": 0, "statuscode": 0})  # active rows are read-only
        ctx["ent"][r["name"]] = L.upsert(r["name"], t, "entitlements", "entitlementid", "name", r["name"], body,
                                         create_only={"allocationtypecode": 0, "decreaseremainingon": 0, "totalterms": 100})


def characteristic(L, ctx, name, ctype):
    if name not in ctx["char"]:
        try:
            ctx["char"][name] = L.by_name("characteristics", "characteristicid", name, {"name": name, "characteristictype": ctype})
        except RuntimeError as e:
            L.fail.append((f"characteristic {name}", str(e)[:300]))
            ctx["char"][name] = None
    return ctx["char"][name]


def load_resources(L, ctx):
    print("engineers / service assets -> bookable resources + characteristics")
    t = "bookableresource"
    for r in rows("resources"):
        body = {"name": r["name"], "lam_resourcekey": r["key"], "lam_resourcerole": ch(t, "lam_resourcerole", r["role"]),
                "lam_assettype": r.get("assettype"), "lam_location": r["location"], "timezone": TIMEZONE_TAIPEI}
        rid = L.upsert(f"resource {r['key']}", t, "bookableresources", "bookableresourceid", "lam_resourcekey", r["key"], body,
                       create_only={"resourcetype": 1})
        ctx["res"][r["key"]] = rid
        if not rid:
            continue
        chars = [(s, 1) for s in r["skills"].split(";") if s] + [(f"Badge-{b}", 2) for b in r["badges"].split(";") if b]
        if r["exportclass"]:
            chars.append((f"ExportControl-{r['exportclass']}", 2))
        for name, ctype in chars:
            cid = characteristic(L, ctx, name, ctype)
            if cid:
                L.upsert_where(f"  {r['key']} {name}", "bookableresourcecharacteristics", "bookableresourcecharacteristicid",
                               f"_resource_value eq {rid} and _characteristic_value eq {cid}",
                               {"name": f"{r['name']} - {name}", "Resource@odata.bind": f"/bookableresources({rid})",
                                "Characteristic@odata.bind": f"/characteristics({cid})"})


def load_workorders(L, ctx):
    print("work orders + parts + engineer bookings + warranty claims")
    t = "msdyn_workorder"
    for r in rows("work_orders"):
        g = r.get
        if r["wo"] == SHIPMENT_WO:
            continue
        try:
            wot = L.by_name("msdyn_workordertypes", "msdyn_workordertypeid", r["type"],
                            {"msdyn_name": r["type"], "msdyn_incidentrequired": False})
            L.soft_patch(f"wo type {r['type']}", "msdyn_workordertypes", wot, {"msdyn_incidentrequired": False})
            inc = L.by_name("msdyn_incidenttypes", "msdyn_incidenttypeid", r["type"],
                            {"msdyn_name": r["type"], "msdyn_defaultworkordertype@odata.bind": f"/msdyn_workordertypes({wot})"})
        except RuntimeError as e:
            L.fail.append((f"wo type {r['type']}", str(e)[:300]))
            continue
        body = {"msdyn_name": r["wo"], "lam_serviceorderno": g("serviceorder"), "lam_servicelevel": g("sl"),
                "lam_billingbasis": ch(t, "lam_billingbasis", g("billing")), "lam_otherexpenses": num(g("expenses")),
                "lam_customersignoff": ch(t, "lam_customersignoff", g("signoff")), "lam_committedshipdate": d(g("shipdate")),
                "lam_moveindate": d(g("movein")), "lam_procedureref": g("procedure"), "lam_partshortages": g("shortages"),
                "lam_lamstatus": ch(t, "lam_lamstatus", g("status")), "msdyn_workordersummary": g("summary"),
                "msdyn_timefrompromised": d(g("start")), "msdyn_datewindowend": d(g("target")),
                "msdyn_instructions": g("note"),
                "msdyn_workordertype@odata.bind": f"/msdyn_workordertypes({wot})"}
        L.bind(body, t, "msdyn_primaryincidenttype", "msdyn_incidenttypes", inc)
        L.bind(body, t, "msdyn_serviceaccount", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "msdyn_billingaccount", "accounts", ctx["acct"].get(r["account"]))
        L.bind(body, t, "msdyn_pricelist", "pricelevels", pricelist_for(L, ctx, r["account"]))
        L.bind(body, t, "transactioncurrencyid", "transactioncurrencies", currency(L, ctx, ctx["acctcur"].get(r["account"]) or "USD"))
        L.bind(body, t, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get(g("fab")))
        L.bind(body, t, "msdyn_customerasset", "msdyn_customerassets", ctx["asset"].get(g("asset")))
        L.bind(body, t, "msdyn_agreement", "msdyn_agreements", ctx["agr"].get(g("contract")))
        L.bind(body, t, "lam_entitlement", "entitlements", ctx["ent"].get(g("entitlement")))
        L.bind(body, t, "msdyn_servicerequest", "incidents", ctx["case"].get(g("case")))
        rid = L.upsert(f"WO {r['wo']}", t, "msdyn_workorders", "msdyn_workorderid", "msdyn_name", r["wo"], body)
        ctx["wo"][r["wo"]] = rid
        if g("status") == "Closed":
            L.soft_patch(f"WO {r['wo']} status", "msdyn_workorders", rid, {"msdyn_systemstatus": WO_STATUS["Closed"]})
    for r in rows("work_order_parts"):
        if r["wo"] == SHIPMENT_WO:
            continue
        wid, pid = ctx["wo"].get(r["wo"]), ctx["prod"].get(r["part"])
        if wid and pid:
            L.upsert_where(f"WO part {r['wo']} {r['part']}", "msdyn_workorderproducts", "msdyn_workorderproductid",
                           f"_msdyn_workorder_value eq {wid} and _msdyn_product_value eq {pid}",
                           {"msdyn_name": r["part"], "msdyn_quantity": float(r["qty"]), "msdyn_estimatequantity": float(r["qty"]),
                            "msdyn_linestatus": 690970000, "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})",
                            "msdyn_product@odata.bind": f"/products({pid})", "msdyn_unit@odata.bind": f"/uoms({ctx['uom']})"})
    status = {}
    for s in ("Scheduled", "Completed"):
        status[s] = L.find("bookingstatuses", "bookingstatusid", "name", s)
    wos = {r["wo"]: r for r in rows("work_orders")}
    for r in rows("work_order_labor"):
        if r["wo"] == SHIPMENT_WO:
            continue
        wid, res = ctx["wo"].get(r["wo"]), ctx["res"].get(r["engineer"])
        if not (wid and res):
            continue
        start = wos[r["wo"]]["start"]
        hours = float(r["hours"])
        name = f"{r['wo']} {r['role']} {r['engineer']}"
        body = {"name": name, "starttime": f"{start}T01:00:00Z", "endtime": f"{start}T{1 + int(hours):02d}:00:00Z",
                "duration": int(hours * 60), "msdyn_actualtravelduration": int(float(r["travel"]) * 60),
                "Resource@odata.bind": f"/bookableresources({res})", "msdyn_workorder@odata.bind": f"/msdyn_workorders({wid})"}
        bs = status["Completed" if wos[r["wo"]]["status"] == "Closed" else "Scheduled"]
        if bs:
            body["BookingStatus@odata.bind"] = f"/bookingstatuses({bs})"
        L.upsert(f"booking {name}", "bookableresourcebooking", "bookableresourcebookings", "bookableresourcebookingid", "name", name, body)
    t = "lam_warrantyclaim"
    for r in rows("warranty_claims"):
        body = {"lam_name": r["id"], "lam_parts": r["parts"], "lam_failurecontext": r["failure"], "lam_laborhours": num(r["labor"]),
                "lam_decision": ch(t, "lam_decision", r["decision"]), "lam_decisionowner": r["owner"],
                "lam_claimstatus": ch(t, "lam_claimstatus", r["status"])}
        L.bind(body, t, "lam_workorder", "msdyn_workorders", ctx["wo"].get(r["wo"]))
        L.bind(body, t, "lam_asset", "msdyn_customerassets", ctx["asset"].get(r["asset"]))
        L.upsert(r["id"], t, "lam_warrantyclaims", "lam_warrantyclaimid", "lam_name", r["id"], body)


def load_fieldchanges(L, ctx):
    print("field changes / lifecycle notices")
    t = "lam_fieldchange"
    for r in rows("field_changes"):
        body = {"lam_name": r["id"], "lam_pcn": r["pcn"], "lam_noticetype": ch(t, "lam_noticetype", r["type"]),
                "lam_affectedtools": r["tools"], "lam_affectedparts": r["parts"], "lam_effectivedate": d(r.get("effective")),
                "lam_disposition": r.get("disposition"), "lam_customertiming": r.get("timing"),
                "lam_fcstatus": ch(t, "lam_fcstatus", r["status"]), "lam_criteria": r.get("note")}
        L.upsert(r["id"], t, "lam_fieldchanges", "lam_fieldchangeid", "lam_name", r["id"], body)
    # 5.6 reset: drop the campaign the agent built (WOs, agent actions, logs) and put PCN-6001 back to Draft with no scope
    api = L.api
    for r in rows("field_changes"):
        if r["type"] != "Product Change Notice":
            continue
        fid = L.find("lam_fieldchanges", "lam_fieldchangeid", "lam_name", r["id"])
        if not fid:
            continue
        for w in L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name,msdyn_systemstatus&$filter=_lam_fieldchange_value eq {fid}"):
            wid = w["msdyn_workorderid"]
            if w.get("msdyn_systemstatus") == 690970004:  # verified campaign WOs are posted; step back to Completed so they can be deleted
                L.soft_patch(f"campaign WO {w['msdyn_name']} unpost", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970003})
            try:  # a WO left here is retried by seed_ext/s5b (PCN-6001), which records any failure
                for es, pk, col in (("bookableresourcebookings", "bookableresourcebookingid", "_msdyn_workorder_value"),
                                    ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid", "_msdyn_workorder_value"),
                                    ("msdyn_workorderproducts", "msdyn_workorderproductid", "_msdyn_workorder_value"),
                                    ("lam_agentactions", "lam_agentactionid", "_lam_workorder_value"),
                                    ("msdyn_actuals", "msdyn_actualid", "_msdyn_workorder_value")):
                    for x in L.q(f"{es}?$select={pk}&$filter={col} eq {wid}"):
                        api.call("DELETE", f"{es}({x[pk]})", solution=False)
                api.call("DELETE", f"msdyn_workorders({wid})", solution=False)
                print(f"  deleted campaign WO {w['msdyn_name']}")
            except RuntimeError as e:
                print(f"  warn campaign WO {w['msdyn_name']} not deleted: {str(e)[:160]}")
        for es, pk in (("lam_agentactions", "lam_agentactionid"), ("lam_integrationlogs", "lam_integrationlogid")):
            for x in L.q(f"{es}?$select={pk}&$filter=_lam_fieldchange_value eq {fid}"):
                api.call("DELETE", f"{es}({x[pk]})", solution=False)
        api.call("PATCH", f"lam_fieldchanges({fid})", {"lam_affectedtools": r["tools"] or None, "lam_compliancepct": None,
                                                       "lam_criteria": r.get("note") or None}, solution=False)
        print(f"  reset {r['id']} to {r['status']}")
    reset_lifecycle_notice(L, ctx)


LN_DEMO, LN_PDF = "LN-4402", "PTN-001.pdf"


def reset_lifecycle_notice(L, ctx):
    """A07 reset: LN-4402 back to Received with the PTN-001 PDF attached; undo product, task and note changes from Apply."""
    api, t = L.api, "lam_fieldchange"
    fid = L.find("lam_fieldchanges", "lam_fieldchangeid", "lam_name", LN_DEMO)
    if not fid:
        return
    root = os.path.join(os.path.dirname(__file__), "..")
    test = json.loads(open(os.path.join(root, "agents", "A07-change-assessment", "tests.jsonl"), encoding="utf-8").readline())
    stored = dict(test["expected"], issuer="Lam Research Global Products Group (synthetic)")
    ref = stored["noticeId"]
    for es, pk, flt in (("lam_lifecyclenoticelines", "lam_lifecyclenoticelineid", f"_lam_fieldchange_value eq {fid}"),
                        ("lam_agentactions", "lam_agentactionid", f"_lam_fieldchange_value eq {fid}"),
                        ("lam_integrationlogs", "lam_integrationlogid", f"_lam_fieldchange_value eq {fid}"),
                        ("annotations", "annotationid", f"_objectid_value eq {fid}"),
                        ("tasks", "activityid", f"startswith(subject,'Lifecycle {ref}:') or startswith(subject,'Lifecycle notice {LN_DEMO}')"),
                        ("annotations", "annotationid", f"startswith(subject,'Part lifecycle notice {ref}')")):
        for x in L.q(f"{es}?$select={pk}&$filter={flt}"):
            api.call("DELETE", f"{es}({x[pk]})", solution=False)
    parts = {r["part"]: r for r in rows("parts")}
    for pn in {p["partNumber"] for p in stored["parts"]} | {p["replacement"] for p in stored["parts"] if p.get("replacement")}:
        r, pid = parts.get(pn), ctx["prod"].get(pn)
        if not (r and pid):
            continue
        api.call("PATCH", f"products({pid})", {"lam_lifecyclestatus": ch("product", "lam_lifecyclestatus", r["lifecycle"]),
                                               "lam_alternates": r["alternates"] or None}, solution=False)
        if r["supersededby"] and ctx["prod"].get(r["supersededby"]):
            api.call("PATCH", f"products({pid})", {"lam_supersededby@odata.bind": f"/products({ctx['prod'][r['supersededby']]})"}, solution=False)
        elif L.q(f"products?$select=productid&$filter=productid eq {pid} and _lam_supersededby_value ne null"):
            api.call("DELETE", f"products({pid})/lam_supersededby/$ref", solution=False)
    api.call("PATCH", f"lam_fieldchanges({fid})", {"lam_noticestatus": ch(t, "lam_noticestatus", "Received"), "lam_pcn": None, "lam_issuer": None,
                                                   "lam_affectedparts": None, "lam_effectivedate": None, "lam_approvedby": None, "lam_approvedon": None,
                                                   "lam_fcstatus": ch(t, "lam_fcstatus", "Draft"),
                                                   "lam_noticeextract": json.dumps(stored, indent=1)}, solution=False)
    pdf = open(os.path.join(root, "data", "notices", LN_PDF), "rb").read()
    api.call("POST", "annotations", {"subject": f"Part lifecycle notice {ref} (PDF)", "filename": LN_PDF, "mimetype": "application/pdf",
                                     "documentbody": base64.b64encode(pdf).decode(), "notetext": "Received from Lam Global Products by email",
                                     f"{L.nav('annotation', 'objectid', 'lam_fieldchange')}@odata.bind": f"/lam_fieldchanges({fid})"}, solution=False)
    print(f"  reset {LN_DEMO} to Received with {LN_PDF}; products restored")


KB_CONTENT = {
    "KB-2001": ["Kiyo GX install procedure, revision 7 (synthetic demo content). Applies to configuration L6, 6 PMs.",
                "Each step: Step n | title | skill | headcount | hours | parts | safety | quality check.",
                "Step 1 | Site readiness and move-in inspection | Install Lead | 1 | 4 | none | Badge and site induction; fab escort | Floor load, power and exhaust signed off by the customer",
                "Step 2 | Uncrate, position and level | Mechanical Install | 2 | 6 | none | Two-person lift; crane plan | Level within 0.1 mm/m; shock logger reviewed",
                "Step 3 | Facilities hook-up | Facilities Hook-up | 2 | 8 | none | LOTO on all energy sources; gas line purge | Helium leak check below 1e-9 mbar l/s",
                "Step 4 | Install process module kits | Mechanical Install | 2 | 10 | 716-98900-001 x 6 | Confined space permit for PM bay | Torque record per PM",
                "Step 5 | Pump-down and leak check | Vacuum Specialist | 1 | 6 | none | Vacuum hazard; pump exhaust routed | Base pressure and rate of rise within spec",
                "Step 6 | RF and software configuration | RF Specialist | 1 | 6 | none | RF interlock test; LOTO for RF | Software version and recipe set confirmed",
                "Step 7 | Process qualification | Process Engineer | 1 | 12 | none | Chemical handling for test wafers | Etch rate within 0.5% and uniformity within 0.25%",
                "Step 8 | Customer acceptance and sign-off | Install Lead | 1 | 3 | none | none | Customer acceptance certificate signed"],
    "KB-2002": ["Turbo pump excessive vibration: prior resolution (synthetic).",
                "Symptom: turbo pump vibration alarm (TP-VIB-HIGH) with rising bearing temperature.",
                "Cause found in 7 of 9 prior cases: bearing wear on turbo pump 853-55120-001 after about 18 months of service.",
                "Resolution: replace the turbo pump (853-55120-001), check the mounting dampers and run a 2-hour vibration soak. Typical repair 6 hours, 1 engineer, vacuum skill."],
    "KB-2003": ["Confined-space parts install and Dextro Cobot chamber lift safety (synthetic).",
                "Chamber lifts above 25 kg use the Dextro Cobot (COBOT-01) operated by a cobot-certified engineer. Confined-space permit required; two-person rule."],
    "KB-2004": ["716-23455-020 superseded by 716-23455-021 (Teamcenter change notice, synthetic).",
                "The prior revision edge ring 716-23455-020 is superseded by 716-23455-021, fit-form-function compatible. Orders for -020 are fulfilled with -021. "
                "716-23455-121 is an approved alternate source."],
    "KB-2005": ["Kiyo GX RF upgrade applicability and chamber liner compatibility (synthetic, customer-specific).",
                "After the RF upgrade is installed on a Kiyo GX in configuration L6, 6 PMs, the compatible chamber liner kit is the chamber liner FRU 853-40010-901.",
                "The chamber body weldment 853-40010-001 is not sold as a spare; order the FRU 853-40010-901 instead.",
                "Order the liner kit with the RF upgrade so both are fitted in the same maintenance window."],
}


def load_knowledge(L, ctx):
    print("knowledge articles (draft)")
    t = "knowledgearticle"
    for r in rows("knowledge"):
        paras = KB_CONTENT.get(r["id"]) or [f"{r['title']} (synthetic demo content, source: {r['source']})."]
        body = {"title": r["title"], "lam_articleid": r["id"], "lam_articletype": ch(t, "lam_articletype", r["type"]),
                "lam_applicableconfig": r["config"], "lam_accessrestriction": ch(t, "lam_accessrestriction", r["access"]),
                "lam_exportcontrolclass": ch(t, "lam_exportcontrolclass", r["exportclass"]),
                "keywords": f"{r['type']};{r['access']}", "description": f"{r['id']} v{r['version']} | source {r['source']}",
                "content": "".join(f"<p>{p}</p>" for p in paras)}
        L.bind(body, t, "lam_product", "products", ctx["prod"].get(r["product"]))
        L.bind(body, t, "lam_restrictedaccount", "accounts", ctx["acct"].get(r.get("account")))
        rid = L.find("knowledgearticles", "knowledgearticleid", "lam_articleid", r["id"])
        if rid and L.api.call("GET", f"knowledgearticles({rid})?$select=statecode", solution=False)["statecode"] == 3:
            print(f"  kept {r['id']} (published by provision_knowledge.py; published articles are read-only)")
            continue
        L.upsert(r["id"], t, "knowledgearticles", "knowledgearticleid", "lam_articleid", r["id"], body)


SPEC_LIBRARY = [  # A02: prior approved responses (synthetic facilities data)
    ("SR-1001", "What electrical power does the Kiyo GX require?",
     "The Kiyo GX in configuration L6, 6 PMs needs a 208 VAC, 3-phase, 50/60 Hz main supply on a 400 A main breaker, "
     "plus a dedicated 60 A feed for each process module.", None),
    ("SR-1002", "What process cooling water (PCW) does the Kiyo GX require?",
     "Process cooling water: supply temperature 18 to 22 C, supply pressure 60 to 80 psi, total flow 40 L/min for the mainframe "
     "and 6 process modules, and return pressure below 25 psi.", None),
    ("SR-1003", "What are the Kiyo GX footprint and floor loading requirements?",
     "The footprint is 4.2 m x 3.6 m including service clearances. The tool weighs 5,800 kg and the floor must support a "
     "distributed load of 1,200 kg/m2.", None),
    ("SR-1004", "Can our existing exhaust abatement units be used with the Kiyo GX?",
     "Yes. The Fab 1 point-of-use abatement units confirmed in the site survey meet the Kiyo GX exhaust abatement requirement; "
     "no additional Lam abatement unit is needed.", "100245"),
]
SPEC_QUESTIONS = [  # A02: open customer specification questions (quote version, id, question)
    ("400123_v3", "SQ-400123-01", "Confirm the main electrical supply and breaker size needed for the Kiyo GX at our Fab 1 bay."),
    ("400123_v3", "SQ-400123-02", "What PCW temperature, pressure and flow range must we provide?"),
    ("400123_v3", "SQ-400123-03", "Provide the tool footprint with service clearance and the floor loading we must support."),
    ("400123_v3", "SQ-400123-04", "After the RF upgrade, which chamber liner kit is compatible with our tool?"),
    ("400123_v3", "SQ-400123-05", "Please guarantee etch-rate uniformity better than 1% on our gate-etch recipe."),
    ("400123_v3", "SQ-400123-06", "Is the Kiyo GX certified to SEMI S2 and SEMI S8?"),
    ("400130_v1", "SQ-400130-01", "What electrical power feed does the Kiyo GX need?"),
    ("400130_v1", "SQ-400130-02", "Which chamber liner kit is compatible after the RF upgrade?"),
    ("400130_v1", "SQ-400130-03", "Does the Kiyo GX meet SEMI S2 and S8?"),
]


def load_specs(L, ctx):
    print("spec responses (A02 library + open questions)")
    t, prod = "lam_specresponse", ctx["prod"].get("KIYO-GX")
    for sid, q, a, acct in SPEC_LIBRARY:
        body = {"lam_name": sid, "lam_question": q, "lam_answer": a, "lam_specstatus": ch(t, "lam_specstatus", "Approved"),
                "lam_customerscoped": bool(acct), "lam_sourcereference": "Facilities guide FG-KGX rev 3 (synthetic)" if not acct else "Site survey (synthetic)",
                "lam_approvedby": "Lam Product Marketing", "lam_suggestion": None, "lam_specconfidence": None, "lam_specpath": None}
        L.bind(body, t, "lam_product", "products", prod)
        L.bind(body, t, "lam_account", "accounts", ctx["acct"].get(acct))
        rid = L.upsert(sid, t, "lam_specresponses", "lam_specresponseid", "lam_name", sid, body)
        L.soft_patch(f"reset {sid}", "lam_specresponses", rid, {"lam_suggestion": None, "lam_specconfidence": None, "lam_specpath": None})
    for ver, sid, q in SPEC_QUESTIONS:
        quote = ctx["quote"].get(ver)
        acct = next((r["account"] for r in rows("quotes") if r["version"] == ver), None)
        body = {"lam_name": sid, "lam_question": q, "lam_specstatus": ch(t, "lam_specstatus", "Open")}
        L.bind(body, t, "lam_product", "products", prod)
        L.bind(body, t, "lam_quote", "quotes", quote)
        L.bind(body, t, "lam_account", "accounts", ctx["acct"].get(acct))
        rid = L.upsert(sid, t, "lam_specresponses", "lam_specresponseid", "lam_name", sid, body)
        L.soft_patch(f"reset {sid}", "lam_specresponses", rid, {"lam_answer": None, "lam_suggestion": None, "lam_sourcereference": None,
                                                              "lam_customerscoped": False, "lam_specconfidence": None, "lam_specpath": None,
                                                              "lam_approvedby": None})
    for a in L.q("lam_agentactions?$select=lam_agentactionid&$filter=startswith(lam_name,'Spec Response:')"):
        L.api.call("DELETE", f"lam_agentactions({a['lam_agentactionid']})", solution=False)


DEAL_STAGE = {"Draft": "Draft", "In Approval": "Approval", "Approved": "Approved", "Reopened": "Deal Analysis", "Rejected": "Approval"}


def load_processes(L, ctx):
    """Put each opportunity on its Lam BPF (strategic / transactional / deal) at the stage in the seed data."""
    print("opportunity business process flows (stage gates)")
    from provision_processes import PROCESSES, process_for_type, stage_for_process, gid
    defs = {p["uniquename"]: p for p in PROCESSES}
    for r in rows("opportunities"):
        oid, uname = ctx["opp"].get(r["oppid"]), process_for_type(r["opptype"], r.get("txntype"))
        if not (oid and uname):
            continue
        names = [s for s, _ in defs[uname]["stages"]]
        stage = DEAL_STAGE.get(r.get("dealstatus"), "Draft") if uname == "lam_dealprocess" else stage_for_process(uname, (r.get("stage") or "Research").strip())
        if stage not in names:
            print(f"  warn {r['oppid']}: stage {stage!r} not in {uname}; using {names[0]}")
            stage = names[0]
        path = [gid(uname, s) for s in names[:names.index(stage) + 1]]
        es = uname + "es"
        try:
            L.api.call("POST", "SetProcess", {"Target": {"@odata.type": "Microsoft.Dynamics.CRM.opportunity", "opportunityid": oid},
                                              "NewProcess": {"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": gid(uname)}},
                       solution=False)
            inst = L.find2(es, "businessprocessflowinstanceid", f"_bpf_opportunityid_value eq {oid}")
            body = {"activestageid@odata.bind": f"/processstages({path[-1]})", "traversedpath": ",".join(path)}
            if inst:
                L.api.call("PATCH", f"{es}({inst})", body, solution=False)
            else:
                L.api.call("POST", es, {**body, "bpf_opportunityid@odata.bind": f"/opportunities({oid})"}, solution=False)
            L.opportunity_ids.add(oid)
            L.ok += 1
            print(f"  {r['oppid']} -> {defs[uname]['name']} @ {stage}")
        except RuntimeError as e:
            L._failed(f"process {r['oppid']}", e)


def delete_services_entitlement(L, entitlement):
    """Retry the transient Dataverse transaction failure without deleting its parent contract."""
    eid = entitlement["entitlementid"]
    if entitlement.get("statecode") != 0:
        L.api.call("PATCH", f"entitlements({eid})", {"statecode": 0, "statuscode": 0}, solution=False)
    for attempt in range(3):
        try:
            L.api.call("DELETE", f"entitlements({eid})", solution=False)
            break
        except RuntimeError as ex:
            if "0x80040251" not in str(ex) or attempt == 2:
                raise
            time.sleep(15)
    if L.q(f"entitlements?$select=entitlementid&$filter=entitlementid eq {eid}"):
        raise RuntimeError(f"Entitlement {entitlement['name']} remains after deletion")


def clear_services_reset_leftovers(L, opportunity_ids):
    """Retire generated services requests and remove proven orphan entitlements from older resets."""
    for e in L.q("entitlements?$select=entitlementid,name,description,statecode&$filter=_lam_agreement_value eq null"
                 " and lam_entitlementtype eq 520000001"):
        contract = (e.get("description") or "").partition(" from contract ")[2].partition(" (SAP S/4 ")[0]
        if not contract.isdigit() or not (e.get("name") or "").startswith(f"ENT-{contract}-"):
            continue
        if L.q(f"msdyn_agreements?$select=msdyn_agreementid&$filter=lam_contractnumber eq '{contract}'&$top=1"):
            continue
        delete_services_entitlement(L, e)
        print(f"  removed orphan entitlement {e['name']}")
    scope = " or ".join(["_lam_opportunity_value eq null"] +
                        [f"_lam_opportunity_value eq {oid}" for oid in opportunity_ids])
    for log in L.q("lam_integrationlogs?$select=lam_integrationlogid,lam_request,lam_response,_lam_opportunity_value"
                   "&$filter=lam_operation eq 'RequestApproval' and lam_logstatus ne 520000004"
                   f" and lam_logstatus ne 520000002 and ({scope})"):
        request = json.loads(log.get("lam_request") or "{}")
        title = (request.get("title") or "").lower()
        if not log.get("_lam_opportunity_value") and not (
                title.startswith("deal approval (") and
                ((request.get("role") or "").startswith("Services ") or " services" in title or " renewal of " in title)):
            continue
        response = json.loads(log.get("lam_response") or "{}")
        response.update(outcome="Superseded", reason="Scenario 3 reset retired the associated services deal.")
        L.api.call("PATCH", f"lam_integrationlogs({log['lam_integrationlogid']})",
                   {"lam_logstatus": 520000004,
                    "lam_businessstate": "Superseded by Scenario 3 reset; this services approval request is no longer actionable.",
                    "lam_response": json.dumps(response, indent=2)}, solution=False)
        print(f"  retired services approval request {log['lam_integrationlogid']}")


def load_services(L, ctx):
    """Demo reset for Act III 3.1: remove what Account 360 / Icertis / activation created, clear asset coverage."""
    print("services reset (Account 360 coverage, services deals, Icertis contracts, entitlements)")
    api = L.api
    generated = "(startswith(description,'Created from Account 360') or startswith(description,'Created from renewal'))"
    opps = L.q(f"opportunities?$select=opportunityid,lam_oppid,_lam_deal_value&$filter={generated}")
    clear_services_reset_leftovers(L, [o["opportunityid"] for o in opps])
    made = L.q("msdyn_agreements?$select=msdyn_agreementid,lam_contractnumber,msdyn_systemstatus&$filter=startswith(msdyn_description,'Created from Icertis')")
    for g in made:
        try:
            for e in L.q(f"entitlements?$select=entitlementid,name,statecode&$filter=_lam_agreement_value eq {g['msdyn_agreementid']}"):
                delete_services_entitlement(L, e)
            if g.get("msdyn_systemstatus") == AGR_STATUS["Active"]:
                L.soft_patch(f"cancel {g['lam_contractnumber']}", "msdyn_agreements", g["msdyn_agreementid"], {"msdyn_systemstatus": AGR_STATUS["Cancelled"]})
            for attempt in range(4):  # Field Service finishes the cancel asynchronously; the delete fails until it has
                try:
                    api.call("DELETE", f"msdyn_agreements({g['msdyn_agreementid']})", solution=False)
                    break
                except RuntimeError:
                    if attempt == 3:
                        raise
                    time.sleep(15)
            print(f"  deleted contract {g['lam_contractnumber']}")
        except RuntimeError as ex:
            L._failed(f"delete contract {g['lam_contractnumber']}", ex)
    for q in L.q(f"quotes?$select=quoteid,lam_quoteversionid,statecode&$filter={generated}"):
        try:
            if q.get("statecode") not in (0, None):
                L.soft_patch(f"revise {q['lam_quoteversionid']}", "quotes", q["quoteid"], {"statecode": 0, "statuscode": 1})
            api.call("DELETE", f"quotes({q['quoteid']})", solution=False)
            print(f"  deleted services quote {q['lam_quoteversionid']}")
        except RuntimeError as ex:
            L._failed(f"delete quote {q['lam_quoteversionid']}", ex)
    for o in sorted(opps, key=lambda o: o.get("_lam_deal_value") is None):  # CIDs before their deal
        try:
            api.call("DELETE", f"opportunities({o['opportunityid']})", solution=False)
            print(f"  deleted services opportunity {o.get('lam_oppid')}")
        except RuntimeError as ex:
            L._failed(f"delete opportunity {o.get('lam_oppid')}", ex)
    for a in L.q("lam_agentactions?$select=lam_agentactionid&$filter=startswith(lam_name,'Deal Desk:')"):
        api.call("DELETE", f"lam_agentactions({a['lam_agentactionid']})", solution=False)
    # 3.2: put the seeded results-based deal (70002, CIDs 67891 / 78689) and quote 400125_v1 back to their seed figures
    seed = {r["oppid"]: r for r in rows("opportunities")}
    for oppid in ("70002", "67891", "78689"):
        o = L.q(f"opportunities?$select=opportunityid&$filter=lam_oppid eq '{oppid}'")
        if o and oppid in seed:
            r = seed[oppid]
            L.soft_patch(f"reset {oppid}", "opportunities", o[0]["opportunityid"], {
                "estimatedvalue": num(r.get("value")), "lam_margin": None, "lam_marginlow": None, "lam_marginhigh": None,
                "lam_costsnapshot": None, "lam_approvalsnapshot": None, "lam_dealdesksummary": None, "lam_gatestatus": None,
                "lam_dealstatus": ch("opportunity", "lam_dealstatus", r.get("dealstatus")),
                "lam_approvalroute": r.get("approvalroute") or None})
    for q in L.q("quotes?$select=quoteid&$filter=lam_quoteversionid eq '400125_v1'"):
        L.soft_patch("reset 400125_v1", "quotes", q["quoteid"], {"lam_serviceconfig": None, "lam_icertisresult": None})
        for ln in L.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {q['quoteid']}"):
            L.soft_patch("reset 400125_v1 line", "quotedetails", ln["quotedetailid"], {
                "quantity": 1000000, "priceperunit": 0.25, "lam_linecost": None, "lam_waterfall": None})
    # Scene 3.3a owns its working chain; never reset the Scenario 1 quote family here.
    from seed_ext.s3_spares import seed as seed_s3_spares
    seed_s3_spares(L, ctx)
    contract = {r["equipmentid"]: r.get("contract") for r in rows("assets")}
    for eq, aid in ctx["asset"].items():
        if not aid:
            continue
        body = {"lam_coveragestatus": None, "lam_coveragenote": None, "lam_coverageend": None}
        agr = ctx["agr"].get(contract.get(eq))
        body["lam_agreement@odata.bind"] = f"/msdyn_agreements({agr})" if agr else None
        L.soft_patch(f"reset coverage {eq}", "msdyn_customerassets", aid, body)


SPARES_SIG = "Created by Spares Intake Agent"


def load_spares(L, ctx, scoped=False):
    """Act IV inbox + demo reset: remove everything the Spares Intake agent produced, put order 8013896 and the quartz window
    price back to the seed, then create the ten inbound spares emails (EM-01..EM-10) in received order.
    scoped=True (the Scenario 4-only reset) leaves other scenarios' spares-style records alone: only SP-/BL- cases and their
    orders go, so the Command Center drill (DRILL-9503) and Scenario 5's field parts (FP-) cases and orders survive."""
    print("spares intake reset + inbound emails" + (" (Scenario 4 only)" if scoped else ""))
    api = L.api
    import datetime as _dt

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            L._failed(f"delete {label}", ex)

    cases = L.q(f"incidents?$select=incidentid,lam_caseid,statecode&$filter=startswith(description,'{SPARES_SIG}')")
    if scoped:
        cases = [c for c in cases if (c.get("lam_caseid") or "").startswith(("SP-", "BL-"))]
    mine = {c["incidentid"] for c in cases}
    for o in L.q(f"salesorders?$select=salesorderid,name,_lam_case_value&$filter=startswith(description,'{SPARES_SIG}')"):
        if scoped and o.get("_lam_case_value") not in mine:
            continue
        for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
            delete("lam_shipments", s["lam_shipmentid"], "shipment")
        delete("salesorders", o["salesorderid"], o["name"])
        print(f"  deleted {o['name']}")
    for c in cases:
        for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_case_value eq {c['incidentid']}"):
            delete("lam_shipments", s["lam_shipmentid"], "shipment")
        delete("incidents", c["incidentid"], f"case {c['lam_caseid']}")
        print(f"  deleted case {c['lam_caseid']}")
    # Scenario 5 logs SupplyCheck and agent actions against work orders; the scoped reset keeps those.
    wo = " and _lam_workorder_value eq null" if scoped else ""
    agents = " or ".join(f"lam_agent eq {520000000 + i}" for i in (2, 3, 4))
    for a in L.q(f"lam_agentactions?$select=lam_agentactionid&$filter=({agents}){wo}"):
        delete("lam_agentactions", a["lam_agentactionid"], "agent action")
    ops = " or ".join(f"lam_operation eq '{o}'" for o in ("Intake", "ProcessEmail", "CreateSparesOrder", "PriceRequest", "SupplyCheck"))
    for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=({ops}){wo}"):
        delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
    for e in L.q(f"emails?$select=activityid&$filter=startswith(lam_expectedclassification,'EM-') or "
                 f"startswith(lam_expectedclassification,'{SPARES_SIG}')"):
        delete("emails", e["activityid"], "email")
    for tk in L.q("tasks?$select=activityid&$filter=lam_detectedby eq 'Spares Intake Agent'"):
        delete("tasks", tk["activityid"], "task")
    # 4.4: order 8013896 line 10 back to 2 units and the seed commit; only the seeded shipments
    seed_line = next(r for r in rows("order_lines") if r["order"] == "8013896")
    seed_ships = {r["id"] for r in rows("shipments")}
    oid = ctx["order"].get("8013896")
    if oid:
        for ln in L.q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {oid} and lineitemnumber eq 10"):
            L.soft_patch("reset 8013896/10", "salesorderdetails", ln["salesorderdetailid"],
                         {"quantity": float(seed_line["qty"]), "lam_commitdate": seed_line["commit"]})
        for s in L.q(f"lam_shipments?$select=lam_shipmentid,lam_name&$filter=_lam_salesorder_value eq {oid}"):
            if s["lam_name"] not in seed_ships:
                delete("lam_shipments", s["lam_shipmentid"], s["lam_name"])
    if ctx["case"].get("1235"):
        L.soft_patch("reset case 1235", "incidents", ctx["case"]["1235"], {"lam_commitdate": None})
    # 4.2: the quartz window has no price until the pricing workflow sets one
    pid = ctx["prod"].get("716-23460-001")
    if pid:
        L.soft_patch("reset 716-23460-001 price", "products", pid, {"price": None})
        for p in L.q(f"productpricelevels?$select=productpricelevelid&$filter=_productid_value eq {pid}"):
            L.soft_patch("reset 716-23460-001 price list item", "productpricelevels", p["productpricelevelid"], {"amount": 0})
    with open(os.path.join(SEED, "spares_emails.json"), encoding="utf-8") as f:
        emails = json.load(f)
    today, now = _dt.date.today(), _dt.datetime.utcnow()

    def sub(s):
        return __import__("re").sub(r"\{d\+(\d+)\}", lambda m: (today + _dt.timedelta(days=int(m.group(1)))).isoformat(), s)

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    for i, e in enumerate(emails):
        html = "".join(f"<p>{esc(sub(x))}</p>" if x else "<p>&nbsp;</p>" for x in e.get("lines", []))
        if e.get("table"):
            html += "<table border='1' cellpadding='4' style='border-collapse:collapse'>" + "".join(
                "<tr>" + "".join(f"<{'th' if j == 0 else 'td'}>{esc(sub(c))}</{'th' if j == 0 else 'td'}>" for c in row) + "</tr>"
                for j, row in enumerate(e["table"])) + "</table>"
        html += "".join(f"<p>{esc(sub(x))}</p>" if x else "<p>&nbsp;</p>" for x in e.get("after", []))
        cid = ctx["contact"].get(e["contact"])
        body = {"subject": sub(e["subject"]), "description": html, "directioncode": False,
                "lam_expectedclassification": f"{e['id']}: {e['expected']}"[:100],
                "overriddencreatedon": (now - _dt.timedelta(minutes=5 * (len(emails) - i))).isoformat(timespec="seconds") + "Z",
                "email_activity_parties": [{"participationtypemask": 1, "partyid_contact@odata.bind": f"/contacts({cid})"}]}
        try:
            r = api.call("POST", "emails?$select=activityid", body, solution=False, prefer=True)
            if e.get("attachment") and r.get("activityid"):
                with open(os.path.join(SEED, e["attachment"]), "rb") as f:
                    data = __import__("base64").b64encode(f.read()).decode()
                api.call("POST", "activitymimeattachments", {
                    "objecttypecode": "email", "objectid_activitypointer@odata.bind": f"/activitypointers({r['activityid']})",
                    "filename": e["attachment"], "body": data,
                    "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}, solution=False)
            L.ok += 1
            print(f"  created {e['id']} {body['subject']}")
        except RuntimeError as ex:
            L._failed(e["id"], ex)


FS_SIG = "Created by Field Service Agent"


def load_fieldservice(L, ctx):
    """Act V demo reset: remove everything the Field Service agents produced (micro-schedule, alarm cases / WOs, debrief,
    warranty validation), delete WO 34536 and its tree (the SAP shipment button creates it), put asset 21345 / claim WC-5501 back to the
    seed and (re)create portal case SR-5301."""
    print("field service reset (Act V)")
    api = L.api

    def delete(es, rid, label):
        try:
            api.call("DELETE", f"{es}({rid})", solution=False)
        except RuntimeError as ex:
            L._failed(f"delete {label}", ex)

    def drop_wo(wid, label):
        # Posted WOs (and their lines) can't be deleted: step back to Completed first
        cur = L.q(f"msdyn_workorders?$select=msdyn_systemstatus&$filter=msdyn_workorderid eq {wid}")
        if cur and cur[0].get("msdyn_systemstatus") == 690970004:
            L.soft_patch(f"{label} unpost", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970003})
        for b in L.q(f"bookableresourcebookings?$select=bookableresourcebookingid&$filter=_msdyn_workorder_value eq {wid}"):
            delete("bookableresourcebookings", b["bookableresourcebookingid"], f"{label} booking")
        for es, pk in (("msdyn_actuals", "msdyn_actualid"), ("msdyn_workorderservicetasks", "msdyn_workorderservicetaskid"),
                       ("msdyn_workorderproducts", "msdyn_workorderproductid")):
            for x in L.q(f"{es}?$select={pk}&$filter=_msdyn_workorder_value eq {wid}"):
                delete(es, x[pk], f"{label} line")
        for es, pk in (("lam_agentactions", "lam_agentactionid"), ("lam_ibchangereviews", "lam_ibchangereviewid")):
            for x in L.q(f"{es}?$select={pk}&$filter=_lam_workorder_value eq {wid}"):
                delete(es, x[pk], f"{label} {es}")
        delete("msdyn_workorders", wid, label)
        print(f"  deleted WO {label}")

    # 5.1: the install WO 34536 is created live by the SAP shipment confirmation; the reset removes it with its whole tree
    drop = L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=startswith(msdyn_name,'{SHIPMENT_WO}-')")
    drop += L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=msdyn_name eq '{SHIPMENT_WO}'")
    for w in drop:
        wid = w["msdyn_workorderid"]
        for es, pk, col in (("annotations", "annotationid", "_objectid_value"), ("lam_integrationlogs", "lam_integrationlogid", "_lam_workorder_value")):
            for x in L.q(f"{es}?$select={pk}&$filter={col} eq {wid}"):
                delete(es, x[pk], f"{w['msdyn_name']} {es}")
        drop_wo(wid, w["msdyn_name"])
    ctx["wo"].pop(SHIPMENT_WO, None)
    # 5.2 / 5.3: agent-created WOs and the seeded 34537 (the live alarm demo creates its own)
    wos = L.q(f"msdyn_workorders?$select=msdyn_workorderid,msdyn_name&$filter=startswith(msdyn_instructions,'{FS_SIG}') or msdyn_name eq '34537'")
    for w in wos:
        drop_wo(w["msdyn_workorderid"], w["msdyn_name"])
    cases = L.q(f"incidents?$select=incidentid,lam_caseid&$filter=startswith(description,'{FS_SIG}') or lam_alarmid eq 'ALM-5001' "
                f"or lam_caseid eq 'ALM-5001' or lam_caseid eq 'SR-5301' or startswith(lam_alarmid,'ALM-')")
    for c in cases:
        for o in L.q(f"salesorders?$select=salesorderid,name&$filter=_lam_case_value eq {c['incidentid']}"):
            for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
                delete("lam_shipments", s["lam_shipmentid"], "shipment")
            delete("salesorders", o["salesorderid"], o["name"])
        for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_case_value eq {c['incidentid']}"):
            delete("lam_shipments", s["lam_shipmentid"], "shipment")
        for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=_lam_incident_value eq {c['incidentid']}"):
            delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
        delete("incidents", c["incidentid"], f"case {c['lam_caseid']}")
        print(f"  deleted case {c['lam_caseid']}")
    # BK: the hero alarm's IoT Alerts on 21345 (ALM-5001 and its duplicate ALM-5001-DUP), duplicates first
    if ctx["asset"].get("21345"):
        alerts = L.q(f"msdyn_iotalerts?$select=msdyn_iotalertid,msdyn_description,_msdyn_parentalert_value&$filter=_msdyn_customerasset_value eq "
                     f"{ctx['asset']['21345']} and startswith(msdyn_description,'ALM-')")
        for x in sorted(alerts, key=lambda x: x.get("_msdyn_parentalert_value") is None):
            delete("msdyn_iotalerts", x["msdyn_iotalertid"], f"IoT Alert {x['msdyn_description']}")
    for o in L.q(f"salesorders?$select=salesorderid,name&$filter=startswith(description,'{FS_SIG}')"):
        for s in L.q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
            delete("lam_shipments", s["lam_shipmentid"], "shipment")
        delete("salesorders", o["salesorderid"], o["name"])
    for s in L.q("lam_shipments?$select=lam_shipmentid,lam_name&$filter=_lam_salesorder_value eq null and _lam_case_value eq null"):
        delete("lam_shipments", s["lam_shipmentid"], f"orphan shipment {s.get('lam_name')}")
    agents = " or ".join(f"lam_agent eq {520000000 + i}" for i in (5, 6, 7, 8))
    for a in L.q(f"lam_agentactions?$select=lam_agentactionid&$filter={agents}"):
        delete("lam_agentactions", a["lam_agentactionid"], "agent action")
    ops = ("MicroSchedule", "ReleaseSchedule", "Alarm", "ProposeWO", "AcceptWO", "CustomerAuth", "ScopeChange", "Debrief",
           "ValidateWarranty", "CreateNCR", "FailureRecord", "ServiceConfirmation", "EscalatePSE")
    flt = " or ".join(f"lam_operation eq '{o}'" for o in ops)
    for g in L.q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter=({flt}) or (lam_operation eq 'SupplyCheck' and _lam_workorder_value ne null)"):
        delete("lam_integrationlogs", g["lam_integrationlogid"], "log")
    for x in L.q("lam_ibchangereviews?$select=lam_ibchangereviewid"):
        delete("lam_ibchangereviews", x["lam_ibchangereviewid"], "IB change review")
    for k in L.q("knowledgearticles?$select=knowledgearticleid,title&$filter=lam_source eq 520000000 and lam_articleid eq null"):
        delete("knowledgearticles", k["knowledgearticleid"], f"KB draft {k['title']}")
    for tk in L.q("tasks?$select=activityid&$filter=lam_detectedby eq 'Field Service Agent'"):
        delete("tasks", tk["activityid"], "task")
    for e in L.q("emails?$select=activityid&$filter=startswith(subject,'Authorisation needed before work starts') or startswith(subject,'Scope change on WO')"):
        delete("emails", e["activityid"], "email")
    # tool 21345 back up; claim WC-5501 back to submitted
    aid = ctx["asset"].get("21345")
    if aid:
        L.soft_patch("asset 21345 up", "msdyn_customerassets", aid, {"lam_toolstatus": 520000000})
    c = next(r for r in rows("warranty_claims") if r["id"] == "WC-5501")
    t = "lam_warrantyclaim"
    L.upsert("reset WC-5501", t, "lam_warrantyclaims", "lam_warrantyclaimid", "lam_name", "WC-5501",
             {"lam_failurecontext": c["failure"], "lam_decision": ch(t, "lam_decision", c["decision"]),
              "lam_claimstatus": ch(t, "lam_claimstatus", c["status"])})
    cid = L.find("lam_warrantyclaims", "lam_warrantyclaimid", "lam_name", "WC-5501")
    if cid:
        L.soft_patch("WC-5501 NCR", "lam_warrantyclaims", cid, {"lam_cqncrid": None})
    # 5.3: the customer's portal request (not covered -> billable)
    t = "incident"
    body = {"title": "Flex HX 12545 down: wafer de-chuck failure, ESC helium leak alarm on PM3", "lam_caseid": "SR-5301",
            "lam_casetype": ch(t, "lam_casetype", "Service Request"), "lam_urgency": ch(t, "lam_urgency", "Machine Down"),
            "caseorigincode": 3,
            "description": ("Raised by: Lin Wu (customer portal). PM3 on Flex HX 12545 throws ESC helium leak alarms and wafers stick on "
                            "de-chuck since this morning. Please send an engineer; we will issue a PO for the visit.")}
    L.bind(body, t, "customerid", "accounts", ctx["acct"].get("100245"))
    L.bind(body, t, "primarycontactid", "contacts", ctx["contact"].get("C-5004"))
    L.bind(body, t, "lam_asset", "msdyn_customerassets", ctx["asset"].get("12545"))
    L.bind(body, t, "msdyn_functionallocation", "msdyn_functionallocations", ctx["fab"].get("F1-DOCK2"))
    ctx["case"]["SR-5301"] = L.upsert("case SR-5301", t, "incidents", "incidentid", "lam_caseid", "SR-5301", body,
                                      create_only={"ticketnumber": "SR-5301"})


STEPS = [("config", load_config), ("accounts", load_accounts), ("fabs", load_fabs), ("contacts", load_contacts),
         ("products", load_products), ("leads", load_leads), ("services", load_services), ("agreements", load_agreements), ("assets", load_assets),
         ("opportunities", load_opps), ("processes", load_processes), ("quotes", load_quotes), ("cases", load_cases), ("orders", load_orders),
         ("bookings", load_bookings), ("entitlements", load_entitlements), ("resources", load_resources),
         ("workorders", load_workorders), ("fieldchanges", load_fieldchanges), ("knowledge", load_knowledge), ("specs", load_specs), ("spares", load_spares),
         ("fieldservice", load_fieldservice)]


def load_gaps(L, ctx, only=None):
    """Seed for the POC-gap builds: every provision/seed_ext/*.py with a load(L, ctx) function, in file-name order
    (or only the extensions named in `only`). One failing extension is recorded and the rest still run."""
    import glob
    import importlib.util
    for p in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_ext", "*.py"))):
        name = os.path.splitext(os.path.basename(p))[0]
        if name.startswith("_") or (only is not None and name not in only):
            continue
        print(f"== seed_ext {name}")
        try:
            spec = importlib.util.spec_from_file_location(f"seed_ext_{name}", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.load(L, ctx)
        except Exception as e:
            L.fail.append(("seed_ext", name, repr(e)[:300]))
            print(f"  seed_ext {name} FAILED: {e!r}")


STEPS.append(("gaps", load_gaps))


def load_s5(L, ctx):
    """Scenario 5-only reset: the Scenario 5 seed extensions, without the other scenarios' ones that `gaps` also runs.
    Also deletes install WO 34536 and its tree (seed_ext/s5a.py, BA); `gaps` leaves that to the fieldservice reset."""
    ctx["s5_reset"] = True
    try:
        load_gaps(L, ctx, only=("s5a", "s5b"))
    finally:
        ctx.pop("s5_reset", None)


STEPS.append(("s5", load_s5))


def load_s2eval(L, ctx):
    """Replay only the isolated evaluation buy-out, preserving Scene 1 and other Scenario 2 branches."""
    from prepare_s2_eval import seed_chain
    seed_chain(L.api, ctx, reset=True)


STEPS.append(("s2eval", load_s2eval))


def load_s4wo(L, ctx):
    """Scenario 4.3 only: drop and re-create WO 34561 (seed_ext/s4.py field_wo). Not part of gaps or a full reset."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("seed_ext_s4", os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_ext", "s4.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.field_wo(L, ctx)


STEPS.append(("s4wo", load_s4wo))


def load_s4(L, ctx):
    """Scenario 4-only reset: the spares inbox (EM-01..EM-10), the Scenario 4 seed extensions (s4, zzz_fix4) and 4.3's WO 34561,
    without the other scenarios' seed extensions that `gaps` also runs."""
    load_spares(L, ctx, scoped=True)
    load_gaps(L, ctx, only=("s4", "zzz_fix4"))
    load_s4wo(L, ctx)


STEPS.append(("s4", load_s4))
# s5, s4 and s2eval re-run steps a full reset already covers (spares + gaps); s4wo (inside s4) runs only when named.
NAMED_ONLY = {"s5", "s2eval", "s4wo", "s4"}


def prime(L, ctx):
    """Resolve lookups from what is already in the org, so partial (--only) runs still bind correctly.
    Batched: one query per 25 keys instead of one per key (prime ran ~7 min key by key)."""
    def bulk(es, pk, field, keys):
        keys, found = [k for k in dict.fromkeys(keys) if k not in (None, "")], {}
        for i in range(0, len(keys), 25):
            flt = " or ".join(f"{field} eq '{str(k).replace(chr(39), chr(39) * 2)}'" for k in keys[i:i + 25])
            for r in L.q(f"{es}?$select={pk},{field}&$filter={flt}"):
                found.setdefault(str(r.get(field)).lower(), r[pk])
        return {k: found.get(str(k).lower()) for k in keys}

    def fill(bucket, keys, es, pk, field):
        miss = [k for k in keys if k and k not in ctx[bucket]]
        ctx[bucket].update(bulk(es, pk, field, miss))
    fill("acct", [r["key"] for r in rows("accounts")], "accounts", "accountid", "lam_mdmid")
    fabs = bulk("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", [r["code"] for r in rows("fabs")])
    for r in rows("fabs"):
        ctx["fab"][r["code"]] = ctx["fab"][r["partnerid"]] = fabs.get(r["code"])
    fill("contact", [r["contactid"] for r in rows("contacts")], "contacts", "contactid", "lam_contactid")
    fill("prod", [r["sku"] for r in rows("products")] + [r["part"] for r in rows("parts")], "products", "productid", "productnumber")
    fill("agr", [r["contract"] for r in rows("agreements")], "msdyn_agreements", "msdyn_agreementid", "lam_contractnumber")
    fill("asset", [r["equipmentid"] for r in rows("assets")], "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid")
    fill("opp", [r["oppid"] for r in rows("opportunities")], "opportunities", "opportunityid", "lam_oppid")
    fill("quote", [r["version"] for r in rows("quotes")], "quotes", "quoteid", "lam_quoteversionid")
    fill("case", [r["caseid"] for r in rows("cases")], "incidents", "incidentid", "lam_caseid")
    fill("order", [r["order"] for r in rows("orders")], "salesorders", "salesorderid", "lam_sapsoid")
    fill("ent", [r["name"] for r in rows("entitlements")], "entitlements", "entitlementid", "name")
    fill("res", [r["key"] for r in rows("resources")], "bookableresources", "bookableresourceid", "lam_resourcekey")
    fill("wo", [r["wo"] for r in rows("work_orders")], "msdyn_workorders", "msdyn_workorderid", "msdyn_name")
    ctx["pricelist"] = L.find("pricelevels", "pricelevelid", "name", PRICE_LIST)
    sid = L.find("uomschedules", "uomscheduleid", "name", UNIT_GROUP)
    if sid:
        u = L.q(f"uoms?$select=uomid&$filter=_uomscheduleid_value eq {sid} and isschedulebaseuom eq true")
        ctx["uomschedule"], ctx["uom"] = sid, (u[0]["uomid"] if u else None)


def finalize_opportunities(L):
    """Run after the selected seed steps, including extensions, and only on records they wrote."""
    from opportunity_state import STATE_COLUMNS, opportunity_plan, opportunity_apply
    for oid in sorted(L.opportunity_ids):
        found = L.q(f"opportunities?$select={STATE_COLUMNS}&$filter=opportunityid eq {oid}")
        if not found:  # an earlier extension may have intentionally deleted a generated record
            continue
        plan = opportunity_plan(L.api.call, found[0], baseline=True)
        if plan:
            opportunity_apply(L.api.call, plan)
            print(f"  aligned {plan['oppid']}: {plan['fields']}, {plan['process']}")
    L.opportunity_ids.clear()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--only", default="", help="comma-separated step names: " + ",".join(s for s, _ in STEPS))
    a = ap.parse_args()
    only = {s.strip() for s in a.only.split(",") if s.strip()}
    L = Loader(Api(a.org, False))
    ctx = {k: {} for k in ("acctcur", "acct", "fab", "contact", "prod", "agr", "asset", "opp", "quote", "qline", "case", "order",
                           "booking", "ent", "res", "wo", "char", "cur", "terr")}
    ctx["acctcur"].update({r["key"]: r["currency"] for r in rows("accounts")})
    prime(L, ctx)
    for name, fn in STEPS:
        if name in only or (not only and name not in NAMED_ONLY):
            fn(L, ctx)
    finalize_opportunities(L)
    print(f"\n{L.ok} records upserted, {len(L.fail)} failures")
    for f in L.fail:
        print("  FAIL", *f)
    sys.exit(1 if L.fail else 0)


if __name__ == "__main__":
    main()
