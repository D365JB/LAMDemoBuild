"""Seed for package `s4` (Scenario 4 spares order to cash: scenes 4.6-4.9 and inserts into Scene 4). Runs in reset step `gaps`; idempotent.

Data: Spares Rules (lam_sparesconfig), contacts C-5006 (two-fab buyer) and C-5301 (Basic-tier Customer 4 buyer), notification
preferences, tools 88790 (not linked to its contract) and 88791 (only expired contract 80998), part flags (stock by plant, dormant,
cancellable, alternates), a blanket case for blanket order 678678 / PO 9909, and inbound emails EM-11..EM-32 (EM-11 with a real
PDF purchase order, EM-12 with a real .xlsx purchase order). TWD pricing (`twd_pricing`): customer price list "Customer 1 APAC
Ltd. - Customer Price List (TWD)" (853-55120-001 = NT$65,000) and order 8013896 in TWD on that list (re-created with the same
number/lines/shipment links if it is still in USD, because an order's currency can't be changed after create).
Reset: removes every S4 case/order/supply request/log the s4 handlers created and puts shipment 778700, cases 1234/1235 and the
touched order lines back to the seed.
"""
import datetime as _dt
import io
import json
import os
import re
import sys
import zipfile

M = sys.modules.get("__main__")
if not hasattr(M, "pricelist_for"):
    import load_seed as M  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "..", "data", "seed_ext", "s4")
SPARES_SIG = "Created by Spares Intake Agent"
S4SIG = SPARES_SIG + " (S4)"
BLANKET_TITLE = "Blanket order 678678 (PO 9909) - spares releases"
MY_DETECTORS = ("Carrier Monitor", "Spares Change Agent", "Supply Monitor", "Quality Rule Engine", "Spares Close-out")
MY_OPS = ("S4Run", "S4Action", "ExtendMaterial", "CreateReturn", "CreateInvoice", "CarrierEvent", "SupplyRequest", "SupplyUpdate",
          "TradeScreen", "CreditRelease", "ChangeOrder", "QualityBlock", "ExpediteQuote", "EntitlementLink", "SupplierQuote")

RULES = [  # name, area, value, description
    ("CASE_PER_REQUEST", "Case model", "Yes",
     "Every inbound request creates or updates a case. New order = new case; change, cancellation and blanket release = existing case; "
     "escalation = child case of the order case."),
    ("CASE_HIERARCHY", "Case model", "Order case > change / release / escalation child", "Parent/child case hierarchy used for spares."),
    ("DUPLICATE_POLICY", "Intake", "Link to open case; no new demand; window 14 days",
     "Same customer + ship-to + parts + quantities while a case is open = duplicate. Counted in intake, not in booking."),
    ("BLOCKING_RULES", "Validation", "Line: not-a-spare, trade, part-extension, quality -> line held; Order: credit hold -> whole order held",
     "Line-level findings hold only that line, the rest of the order proceeds. Order-level findings hold the whole order."),
    ("PRICE_TOLERANCE_PCT", "Validation", "2", "Customer-stated price vs contract price: a gap above this opens a reconciliation task on the line."),
    ("DEFAULT_TERMS_PREMIUM", "Entitlement", "Delivery within 3 days; priority 2; customer price; expedite allowed",
     "Lam default entitlement when no contract applies (Premium tier)."),
    ("DEFAULT_TERMS_BASIC", "Entitlement", "Delivery within 5 days; priority 3; customer price; expedite not included",
     "Lam default entitlement when no contract applies (Basic tier)."),
    ("SPARES_CONTRACT_TERMS", "Entitlement", "Signed spares contract applies from signature",
     "A spares forecast contract sold in Scenario 3 (signed, activation pending) governs price and service level from signature."),
    ("ENTITLEMENT_OVERLAP_RULE", "Entitlement", "Latest start date wins; tie -> most specific (fewest tools)",
     "When a tool matches two active service contracts."),
    ("ENTITLEMENT_TIERS", "Entitlement", "1 automated lookup; 2 Entitlement agent (contract + installed base); 3 account team",
     "Tiered resolution when the tool is not linked to a contract. Agent proposals below 0.90 confidence go to the account team."),
    ("EXPEDITE_ELIGIBLE_TIERS", "Entitlement", "Premium", "Expedite is part of the entitlement only for these tiers."),
    ("EXPEDITE_COST_THRESHOLD_USD", "Supply", "5000", "Lam pays up to this to expedite when the revised date meets the service level."),
    ("MACHINE_DOWN_QUALIFIER", "Priority", "Tool status Down in the installed base",
     "A machine-down claim on a tool that is Up goes to the Spares escalation lead for an override decision."),
    ("DATE_BASIS", "Dates", "Delivery date at the ship-to", "Commit and service-level dates are delivery dates at the customer dock."),
    ("CALENDAR", "Dates", "Mon-Fri; holidays 2026-12-25, 2027-01-01", "Business-day calendar used to add service-level days."),
    ("TIMEZONE", "Dates", "Asia/Taipei (UTC+8)", "Order receipt time is converted to the ship-to local date before adding days."),
    ("TRANSIT_DAYS", "Dates", "4100->TW:1; 4100->SG:2; 1100->TW:4", "Fixture transit days: ship date = delivery date - transit."),
    ("DATE_COMPARE_RULE", "Dates", "Meets SL if commit <= SL date (same local day counts)", "Configurable date comparison."),
    ("COMMIT_CHANGE_NOTIFY", "Notifications", "Auto if slip <= 2 days and customer opted in; otherwise review first",
     "Whether a commit-date change emails the customer automatically or is reviewed by the CSR first."),
    ("SHORTAGE_CONSOLIDATION", "Supply", "On: one supply request per part across customers",
     "Cases short of the same part link to one shortage record (supply request)."),
    ("DORMANT_MONTHS", "Supply", "24", "No order for this many months: stored lead time is not trusted; supplier verifies lead time and cost."),
    ("SUPPLY_716-23989-009", "Supply", "standard 21; expedite 8 @ 7200", "Simulated Kinaxis/supplier response (days from today, USD)."),
    ("SUPPLY_716-98900-001", "Supply", "standard 2; expedite 1 @ 900", "Simulated supply response."),
    ("SUPPLY_716-23455-121", "Supply", "standard 12; expedite 2 @ 2400", "Simulated supply response."),
    ("SUPPLY_815-348982-090", "Supply", "supplier verify: 40 @ 61500", "Simulated supplier quote for a dormant part."),
    ("TRADE_LICENCES", "Compliance", "100245: EAR licence L-2026-0042", "Restricted parts ship only to customers with a licence on file."),
    ("QUALITY_RULE_716-98900-001", "Quality", "QN-7781: hold open lines and returns; offer alternate none; notify customer",
     "Governed blocking rule for a confirmed quality issue."),
    ("CHANGE_FEES", "Change", "Earlier delivery: premium freight 1850 USD; fees need CSR approval",
     "Changes with a fee or concession are not eligible for automatic change."),
    ("CANCEL_RULE", "Change", "Not after pick/ship; not for non-cancellable parts",
     "Cancellation after pick/ship or on a non-cancellable part becomes an exception; shipped material -> return request."),
    ("CLOSE_RULES", "Closure", "Order: delivered + invoiced; Inquiry: answered; Change: applied; Cancellation: confirmed; "
     "Rejection: customer told; Duplicate: linked", "Closure criteria by transaction type."),
    ("KNOWLEDGE_CANDIDATE", "Closure", "Exception cases: resolution saved as a parts knowledge candidate", "No separate article is written."),
    ("NOTIFY_EVENTS", "Notifications", "Acknowledgment, shipped, delay, delivered, commit change",
     "Events that can reach the customer; each contact's preference decides which are sent."),
    ("DATA_PACK", "Evidence", "Lam POC data pack S4 v1.3; run sheet 2026-12-17 v2", "Recorded on every S4 run log."),
]

CONTACTS = [  # id, first, last, email, account mdm, sites, prefs
    ("C-5006", "Ana", "Lopez (synthetic)", "ana.lopez@customer1.example", "100245", "Fab 1;Fab 2", "Email: acknowledgment, shipped, delay, delivered"),
    ("C-5301", "Kenji", "Mori (synthetic)", "kenji.mori@customer4.example", "100260", "C4-FAB-S1 - Customer 4 Singapore fab",
     "Email: acknowledgment, delay"),
]
PREFS = {"C-5001": "Email: acknowledgment, shipped, delay, delivered, commit change",
         "C-5002": "Email: acknowledgment, shipped, delay, delivered, commit change",
         "C-5003": "Email: acknowledgment, commit change",
         "C-5101": "Email: acknowledgment, commit change",
         "C-5201": "Email: acknowledgment"}

PARTS = {  # productnumber: patch
    "853-55120-001": {"lam_cancellable": False, "lam_stockbyplant": "4100:1;1100:3"},
    "831-87374-086": {"lam_cancellable": True, "lam_stockbyplant": "4100:3;1100:1"},
    "716-23455-021": {"lam_cancellable": True, "lam_stockbyplant": "4100:60;1100:20", "lam_alternates": "716-23455-121"},
    "716-23455-121": {"lam_cancellable": True, "lam_stockbyplant": "4100:0;1100:0"},
    "716-99232-001": {"lam_cancellable": True, "lam_stockbyplant": "4100:40;1100:10"},
    "716-98900-001": {"lam_cancellable": True, "lam_stockbyplant": "4100:2;1100:0"},
    "716-23989-009": {"lam_cancellable": True, "lam_stockbyplant": "4100:0;1100:0"},
    "815-348982-090": {"lam_cancellable": False, "lam_stockbyplant": "4100:0;1100:0", "lam_lastorderdate": "2022-03-15",
                       "lam_leadtimedays": 30},
    "839-11220-001": {"lam_cancellable": True, "lam_stockbyplant": "1100:6", "lam_plants": "1100"},
    "853-40010-001": {"lam_stockbyplant": "1100:2"},
    "853-40010-901": {"lam_cancellable": True, "lam_stockbyplant": "4100:4"},
}

CPL_NAME = "Customer 1 APAC Ltd. - Customer Price List (TWD)"
CPL_ITEMS = {"853-55120-001": 65000}  # workbook: order 8013896 line 10, price source Customer Price, account currency TWD
CPL_ORDER = "8013896"


def twd_pricing(L, ctx):
    """Customer-specific TWD price list for Customer 1 (100245) and order 8013896 priced from it (S4-D-20, S4-4.1-17).
    Reuses the TWD transactioncurrency (created by load_seed / used by s1b); never creates or changes the exchange rate."""
    q = L.q
    cur = L.find("transactioncurrencies", "transactioncurrencyid", "isocurrencycode", "TWD")
    if not cur:
        print("  warn: no TWD currency in the org - customer price list skipped")
        return
    body = {"name": CPL_NAME, "description": "(synthetic) CPL-100245: customer-specific spares prices for Customer 1 APAC Ltd. in the account currency",
            "transactioncurrencyid@odata.bind": f"/transactioncurrencies({cur})"}
    pl = L.upsert("price list CPL-100245 (TWD)", "pricelevel", "pricelevels", "pricelevelid", "name", CPL_NAME, body)
    if not pl:
        return
    for pn, amt in CPL_ITEMS.items():
        pid = ctx["prod"].get(pn) or L.find("products", "productid", "productnumber", pn)
        if not pid:
            continue
        ex = q(f"productpricelevels?$select=productpricelevelid&$filter=_productid_value eq {pid} and _pricelevelid_value eq {pl}")
        if ex:
            L.soft_patch(f"CPL {pn}", "productpricelevels", ex[0]["productpricelevelid"], {"amount": float(amt)})
        else:
            try:
                L.api.call("POST", "productpricelevels", {"pricelevelid@odata.bind": f"/pricelevels({pl})", "productid@odata.bind": f"/products({pid})",
                                                         "uomid@odata.bind": f"/uoms({ctx['uom']})", "amount": float(amt)}, solution=False)
            except RuntimeError as e:
                L._failed(f"CPL {pn}", e)
    oid = L.find("salesorders", "salesorderid", "lam_sapsoid", CPL_ORDER)
    if not oid:
        return
    o = L.api.call("GET", f"salesorders({oid})", solution=False)
    if o.get("_transactioncurrencyid_value") != cur:
        # an order's currency cannot be changed after create: re-create the order in TWD with the same number, fields, lines and links
        keep = ("name", "ordernumber", "description", "lam_channel", "lam_ordertype", "lam_urgency", "lam_incoterms", "lam_orderstatus",
                "lam_customerpo", "lam_releaseddate", "lam_bookedtermsapplied", "lam_validityend", "paymenttermscode",
                "shipto_freighttermscode", "prioritycode", "msdyn_ordertype")
        body = {k: o[k] for k in keep if o.get(k) is not None}
        for attr, es in (("customerid", "accounts"), ("lam_case", "incidents"), ("lam_buyer", "contacts"), ("lam_shipto", "msdyn_functionallocations"),
                         ("opportunityid", "opportunities"), ("quoteid", "quotes")):
            L.bind(body, "salesorder", attr, es, o.get(f"_{attr}_value"))
        body["lam_sapsoid"] = CPL_ORDER
        body["pricelevelid@odata.bind"] = f"/pricelevels({pl})"
        body["transactioncurrencyid@odata.bind"] = f"/transactioncurrencies({cur})"
        lkeep = ("lineitemnumber", "quantity", "description", "requestdeliveryby", "lam_linestatus", "lam_commitdate", "lam_entitlementresult",
                 "lam_shiptoref", "lam_restriction")
        lines = q(f"salesorderdetails?$filter=_salesorderid_value eq {oid}&$orderby=lineitemnumber asc")
        refs = []
        for es, pk, attr, ent in (("lam_shipments", "lam_shipmentid", "lam_salesorder", "lam_shipment"),
                                  ("lam_bookings", "lam_bookingid", "lam_salesorder", "lam_booking")):
            for r in q(f"{es}?$select={pk}&$filter=_{attr}_value eq {oid}"):
                refs.append((es, r[pk], L.nav(ent, attr)))
                try:
                    L.api.call("DELETE", f"{es}({r[pk]})/{L.nav(ent, attr)}/$ref", solution=False)
                except RuntimeError as e:
                    print(f"  warn unlink {es}: {str(e)[:120]}")
        _delete(L, "salesorders", oid, f"order {CPL_ORDER} (USD)")
        try:
            oid = L.api.call("POST", "salesorders?$select=salesorderid", body, solution=False, prefer=True)["salesorderid"]
            L.ok += 1
        except RuntimeError as e:
            L._failed(f"order {CPL_ORDER} (TWD)", e)
            return
        ctx["order"][CPL_ORDER] = oid
        for ln in lines:
            lb = {k: ln[k] for k in lkeep if ln.get(k) is not None}
            lb.update({"ispriceoverridden": False, "lam_pricesource": M.ch("salesorderdetail", "lam_pricesource", "Customer Price"),
                       "salesorderid@odata.bind": f"/salesorders({oid})", "productid@odata.bind": f"/products({ln['_productid_value']})",
                       "uomid@odata.bind": f"/uoms({ln.get('_uomid_value') or ctx['uom']})"})
            try:
                L.api.call("POST", "salesorderdetails", lb, solution=False)
                L.ok += 1
            except RuntimeError as e:
                L._failed(f"{CPL_ORDER}/{ln['lineitemnumber']}", e)
        for es, rid, nav in refs:
            L.soft_patch(f"relink {es}", es, rid, {f"{nav}@odata.bind": f"/salesorders({oid})"})
    elif o.get("_pricelevelid_value") != pl:
        L.soft_patch(f"order {CPL_ORDER} -> CPL", "salesorders", oid, {"pricelevelid@odata.bind": f"/pricelevels({pl})"})
    for ln in q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {oid}"):
        L.soft_patch(f"{CPL_ORDER} line price from CPL", "salesorderdetails", ln["salesorderdetailid"],
                     {"ispriceoverridden": False, "lam_pricesource": M.ch("salesorderdetail", "lam_pricesource", "Customer Price")})
    print(f"  order {CPL_ORDER} on {CPL_NAME}")


# ---------------------------------------------------------------- attachments
def _pdf(title, header, rows):
    lines = [(16, title)] + [(10, h) for h in header] + [(10, "")]
    widths = [6, 16, 34, 6, 13, 8]
    for r in rows:
        lines.append((10, "".join(str(c).ljust(w) for c, w in zip(r, widths))))
    lines += [(10, ""), (10, "Terms: 30 Net. Please confirm delivery by return email."), (10, "(synthetic demo document)")]
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")  # noqa: E731
    y, ops = 780, ["BT"]
    for size, text in lines:
        font = "/F2" if size == 10 and text and text[0:4] in ("Item",) else "/F1"
        ops.append(f"{font} {size} Tf 1 0 0 1 50 {y} Tm ({esc(text)}) Tj")
        y -= size + 8
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def _xlsx(rows):
    def col(i):
        return chr(65 + i)
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    shared, idx = [], {}

    def si(v):
        if v not in idx:
            idx[v] = len(shared)
            shared.append(v)
        return idx[v]
    xml_rows = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = f"{col(c)}{r}"
            if r > 1 and re.fullmatch(r"\d+(\.\d+)?", str(v)) and c in (4, 5):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="s"><v>{si(str(v))}</v></c>')
        xml_rows.append(f'<row r="{r}">' + "".join(cells) + "</row>")
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             "<sheetData>" + "".join(xml_rows) + "</sheetData></worksheet>")
    sst = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
           f'count="{len(shared)}" uniqueCount="{len(shared)}">' + "".join(f"<si><t>{esc(s)}</t></si>" for s in shared) + "</sst>")
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="PO" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet, "xl/sharedStrings.xml": sst}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, c in files.items():
            z.writestr(n, c)
    return buf.getvalue()


# ---------------------------------------------------------------- reset
def _delete(L, es, rid, label):
    try:
        L.api.call("DELETE", f"{es}({rid})", solution=False)
    except RuntimeError as e:
        print(f"  warn delete {label}: {str(e)[:120]}")


def reset(L, ctx):
    q = L.q
    for c in q(f"incidents?$select=incidentid,lam_caseid&$filter=startswith(description,'{S4SIG}')"):
        cid = c["incidentid"]
        for es, pk, flt in [("lam_integrationlogs", "lam_integrationlogid", f"_lam_incident_value eq {cid}"),
                            ("lam_agentactions", "lam_agentactionid", f"_lam_incident_value eq {cid}"),
                            ("lam_shipments", "lam_shipmentid", f"_lam_case_value eq {cid}")]:
            for r in q(f"{es}?$select={pk}&$filter={flt}"):
                _delete(L, es, r[pk], es)
    for o in q(f"salesorders?$select=salesorderid,name&$filter=startswith(description,'{S4SIG}')"):
        for s in q(f"lam_shipments?$select=lam_shipmentid&$filter=_lam_salesorder_value eq {o['salesorderid']}"):
            _delete(L, "lam_shipments", s["lam_shipmentid"], "shipment")
        _delete(L, "salesorders", o["salesorderid"], o["name"])
    # child cases first (parent case delete is blocked while children exist)
    cases = q(f"incidents?$select=incidentid,lam_caseid,_parentcaseid_value&$filter=startswith(description,'{S4SIG}')")
    for c in sorted(cases, key=lambda c: 0 if c.get("_parentcaseid_value") else 1):
        _delete(L, "incidents", c["incidentid"], f"case {c['lam_caseid']}")
    print(f"  removed {len(cases)} S4 case(s)")
    for r in q("lam_supplyrequests?$select=lam_supplyrequestid"):
        _delete(L, "lam_supplyrequests", r["lam_supplyrequestid"], "supply request")
    ops = " or ".join(f"lam_operation eq '{o}'" for o in MY_OPS)
    for g in q(f"lam_integrationlogs?$select=lam_integrationlogid&$filter={ops}"):
        _delete(L, "lam_integrationlogs", g["lam_integrationlogid"], "log")
    for a in q("lam_agentactions?$select=lam_agentactionid&$filter=startswith(lam_regardingref,'S4 ')"):
        _delete(L, "lam_agentactions", a["lam_agentactionid"], "agent action")
    for e in q("emails?$select=activityid,lam_expectedclassification&$filter=startswith(lam_expectedclassification,'EM-')"):
        m = re.match(r"EM-(\d+)", e.get("lam_expectedclassification") or "")
        if m and int(m.group(1)) >= 11:
            _delete(L, "emails", e["activityid"], "email")
    det = " or ".join(f"lam_detectedby eq '{x}'" for x in MY_DETECTORS)
    for t in q(f"tasks?$select=activityid&$filter={det}"):
        _delete(L, "tasks", t["activityid"], "task")
    for e in q(f"emails?$select=activityid&$filter=startswith(lam_expectedclassification,'{S4SIG}')"):
        _delete(L, "emails", e["activityid"], "draft")
    # seed records the s4 actions touch
    for no in ("1234", "1235"):
        cid = ctx["case"].get(no)
        if not cid:
            continue
        L.soft_patch(f"reopen case {no}", "incidents", cid, {"statecode": 0, "statuscode": 1})
        L.soft_patch(f"reset case {no}", "incidents", cid, {"lam_fulfilmenthistory": None, "lam_closurecriteria": None,
                                                           "lam_validationresults": None, "lam_entitlementapplied": None})
    for s in q("lam_shipments?$select=lam_shipmentid&$filter=lam_name eq '778700'"):
        L.soft_patch("reset shipment 778700", "lam_shipments", s["lam_shipmentid"],
                     {"lam_shipmentstatus": 520000004, "lam_deliverydate": "2026-07-08", "lam_shipdate": "2026-07-06"})
    for no, status in (("8013896", 520000003), ("45635456", 520000004)):
        oid = ctx["order"].get(no) or L.find("salesorders", "salesorderid", "lam_sapsoid", no)
        if oid:
            for ln in q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {oid} and lineitemnumber eq 10"):
                L.soft_patch(f"reset {no}/10 status", "salesorderdetails", ln["salesorderdetailid"],
                             {"lam_linestatus": status, "lam_commitdate": "2026-07-08"})
    cid = ctx["case"].get("1235")
    if cid:
        L.soft_patch("reset case 1235 commit", "incidents", cid, {"lam_commitdate": "2026-07-08"})
    # credit hold on Customer 3 (released by the EM-18 decision)
    for a in q("accounts?$select=accountid&$filter=lam_mdmid eq '100247'"):
        L.soft_patch("Customer 3 credit hold", "accounts", a["accountid"], {"lam_creditstatus": 520000001})
    # blanket case: releases write logs, agent actions, tasks and drafts against it
    for b in q("incidents?$select=incidentid&$filter=lam_caseid eq 'BL-678678'"):
        bid = b["incidentid"]
        for es, pk, flt in [("lam_integrationlogs", "lam_integrationlogid", f"_lam_incident_value eq {bid}"),
                            ("lam_agentactions", "lam_agentactionid", f"_lam_incident_value eq {bid}"),
                            ("tasks", "activityid", f"_regardingobjectid_value eq {bid}"),
                            ("emails", "activityid", f"_regardingobjectid_value eq {bid}"),
                            ("lam_shipments", "lam_shipmentid", f"_lam_case_value eq {bid}")]:
            for r in q(f"{es}?$select={pk}&$filter={flt}"):
                _delete(L, es, r[pk], f"blanket {es}")
    for g in q("lam_integrationlogs?$select=lam_integrationlogid&$filter=lam_operation eq 'ProcessEmail' and startswith(lam_businessstate,'S4 ')"):
        _delete(L, "lam_integrationlogs", g["lam_integrationlogid"], "S4 ProcessEmail log")


# ---------------------------------------------------------------- load
def load(L, ctx):
    print("s4: spares order-to-cash gap data")
    api = L.api
    reset(L, ctx)
    acct = {r["lam_mdmid"]: r["accountid"] for r in L.q("accounts?$select=accountid,lam_mdmid&$filter=lam_mdmid ne null")}
    # rules
    for name, area, value, desc in RULES:
        L.upsert(f"rule {name}", "lam_sparesconfig", "lam_sparesconfigs", "lam_sparesconfigid", "lam_name", name,
                 {"lam_name": name, "lam_area": area, "lam_value": value, "lam_description": desc})
    # contacts + notification preferences
    for cid_, first, last, mail, mdm, sites, prefs in CONTACTS:
        body = {"firstname": first, "lastname": last, "emailaddress1": mail, "lam_contactid": cid_, "lam_authorizedsites": sites,
                "lam_notificationprefs": prefs, "parentcustomerid_account@odata.bind": f"/accounts({acct[mdm]})"}
        ctx["contact"][cid_] = L.upsert(f"contact {cid_}", "contact", "contacts", "contactid", "lam_contactid", cid_, body)
    for cid_, prefs in PREFS.items():
        if ctx["contact"].get(cid_):
            L.soft_patch(f"prefs {cid_}", "contacts", ctx["contact"][cid_], {"lam_notificationprefs": prefs})
    # parts
    for pn, patch in PARTS.items():
        pid = ctx["prod"].get(pn) or L.find("products", "productid", "productnumber", pn)
        if pid:
            L.soft_patch(f"part {pn}", "products", pid, {"lam_qualityblock": None, **patch})
    # expired contract 80998 + tools 88790 (unlinked) / 88791 (expired only)
    c2 = acct["100246"]
    t = "msdyn_agreement"
    body = {"msdyn_name": "80998", "lam_contractnumber": "80998", "msdyn_startdate": "2023-01-01", "msdyn_enddate": "2025-12-31",
            "lam_agreedstart": "2023-01-01", "lam_contracttype": M.ch(t, "lam_contracttype", "Service"), "lam_coveredtools": "88791",
            "lam_servicelevel": "(expired) parts within 2 days", "msdyn_description": "(synthetic) expired - tool 88791 uncovered"}
    L.bind(body, t, "msdyn_serviceaccount", "accounts", c2)
    L.bind(body, t, "msdyn_billingaccount", "accounts", c2)
    L.bind(body, t, "msdyn_pricelist", "pricelevels", M.pricelist_for(L, ctx, "100246"))
    agr = L.upsert("agreement 80998", t, "msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", "80998", body)
    L.soft_patch("80998 expired", "msdyn_agreements", agr, {"msdyn_systemstatus": 690970002})
    fab12a = L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", "FAB-12A")
    fab10 = L.find("msdyn_functionallocations", "msdyn_functionallocationid", "lam_code", "FAB-10")
    akara = L.q("msdyn_customerassets?$select=_msdyn_product_value&$filter=lam_equipmentid eq '324345'")[0]["_msdyn_product_value"]
    vantex = L.q("msdyn_customerassets?$select=_msdyn_product_value&$filter=lam_equipmentid eq '88743'")[0]["_msdyn_product_value"]
    for eq, fl, prod, ag, name in (("88790", fab12a, akara, None, "88790 - Akara BX"), ("88791", fab10, vantex, agr, "88791 - Vantex DX")):
        t = "msdyn_customerasset"
        body = {"msdyn_name": name, "lam_equipmentid": eq, "lam_serial": f"(synthetic) S4-{eq}", "lam_toolstatus": 520000000,
                "lam_installdate": "2024-05-01", "lam_warrantyend": "2025-05-01"}
        L.bind(body, t, "msdyn_account", "accounts", c2)
        L.bind(body, t, "msdyn_functionallocation", "msdyn_functionallocations", fl)
        L.bind(body, t, "msdyn_product", "products", prod)
        rid = L.upsert(f"asset {eq}", t, "msdyn_customerassets", "msdyn_customerassetid", "lam_equipmentid", eq, body)
        nav = L.nav(t, "lam_agreement")
        L.soft_patch(f"asset {eq} contract", "msdyn_customerassets", rid,
                     {f"{nav}@odata.bind": f"/msdyn_agreements({ag})"} if ag else {})
        if not ag and rid:
            try:
                api.call("DELETE", f"msdyn_customerassets({rid})/{nav}/$ref", solution=False)
            except RuntimeError:
                pass
    # blanket case for 678678
    # look up live: a PATCH on a stale id would upsert an empty order
    bo = L.find("salesorders", "salesorderid", "lam_sapsoid", "678678")
    c1 = acct["100245"]
    mei = ctx["contact"].get("C-5002")
    body = {"title": BLANKET_TITLE, "lam_caseid": "BL-678678", "ticketnumber": "BL-678678", "caseorigincode": 2, "lam_casetype": 520000000,
            "lam_intent": "Blanket order", "lam_urgency": 520000002, "prioritycode": 2,
            "description": "Blanket order case (seed): blanket 678678 / customer PO 9909. Releases against the blanket update this case.",
            "lam_fulfilmenthistory": "Blanket 678678 / PO 9909: line 10 831-87374-086 x1, line 20 716-23455-121 x50. Released so far: none.",
            "lam_sapsoid": None, "lam_commitdate": None, "lam_validationresults": None, "lam_entitlementapplied": None,
            "lam_closurecriteria": None,
            "customerid_account@odata.bind": f"/accounts({c1})", "primarycontactid@odata.bind": f"/contacts({mei})"}
    bcase = L.upsert("blanket case BL-678678", "incident", "incidents", "incidentid", "lam_caseid", "BL-678678", body)
    L.soft_patch("blanket case open", "incidents", bcase, {"statecode": 0, "statuscode": 1})
    if bo and bcase:
        L.soft_patch("678678 -> blanket case", "salesorders", bo, {"lam_case@odata.bind": f"/incidents({bcase})"})
    p121 = ctx["prod"].get("716-23455-121") or L.find("products", "productid", "productnumber", "716-23455-121")
    if bo and p121 and ctx.get("uom"):
        body = {"lineitemnumber": 20, "quantity": 50.0, "ispriceoverridden": True, "priceperunit": 2050.0,
                "lam_entitlementresult": "Blanket", "lam_linestatus": M.ch("salesorderdetail", "lam_linestatus", "Ordered"),
                "salesorderid@odata.bind": f"/salesorders({bo})", "productid@odata.bind": f"/products({p121})",
                "uomid@odata.bind": f"/uoms({ctx['uom']})"}
        L.upsert_where("blanket 678678/20", "salesorderdetails", "salesorderdetailid",
                       f"_salesorderid_value eq {bo} and lineitemnumber eq 20", body)
    # emails
    with open(os.path.join(DATA, "emails.json"), encoding="utf-8") as f:
        emails = json.load(f)
    today, now = _dt.date.today(), _dt.datetime.utcnow()

    def sub(s):
        return re.sub(r"\{d\+(\d+)\}", lambda m: (today + _dt.timedelta(days=int(m.group(1)))).isoformat(), s)

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    for i, e in enumerate(emails):
        html = "".join(f"<p>{esc(sub(x))}</p>" if x else "<p>&nbsp;</p>" for x in e["lines"])
        cid = ctx["contact"].get(e["contact"])
        body = {"subject": sub(e["subject"]), "description": html, "directioncode": False,
                "lam_expectedclassification": f"{e['id']}: {e['expected']}"[:100],
                "overriddencreatedon": (now - _dt.timedelta(minutes=2 * (len(emails) - i))).isoformat(timespec="seconds") + "Z",
                "email_activity_parties": [{"participationtypemask": 1, "partyid_contact@odata.bind": f"/contacts({cid})"}]}
        try:
            eid = api.call("POST", "emails?$select=activityid", body, solution=False, prefer=True)["activityid"]
            L.ok += 1
        except RuntimeError as ex:
            L._failed(e["id"], ex)
            continue
        att = None
        if e.get("pdf"):
            p = e["pdf"]
            att = (p["file"], "application/pdf", _pdf(p["title"], p["header"], [[sub(c) for c in r] for r in p["rows"]]))
        elif e.get("xlsx"):
            x = e["xlsx"]
            att = (x["file"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _xlsx([[sub(c) for c in r] for r in x["rows"]]))
        if att:
            import base64
            try:
                api.call("POST", "activitymimeattachments", {"filename": att[0], "mimetype": att[1], "subject": att[0],
                                                             "body": base64.b64encode(att[2]).decode(), "objecttypecode": "email",
                                                             "objectid_activitypointer@odata.bind": f"/activitypointers({eid})"}, solution=False)
                with open(os.path.join(DATA, att[0]), "wb") as fh:
                    fh.write(att[2])
            except RuntimeError as ex:
                L._failed(f"{e['id']} attachment", ex)
        print(f"  created {e['id']} {body['subject']}" + (f" + {att[0]}" if att else ""))
    twd_pricing(L, ctx)


# 4.3: the field engineer's parts request runs on its own WO, so Scenario 5's WOs (34534, 34560, ...) are never touched.
# Tool 98754 is NOT set Down: Scenario 3's coverage scan and opportunity step read its status. The WO carries the tool-down story.
WO43, WO43_TOOL, WO43_AGR = "34561", "98754", "456743"
WO43_SUMMARY = ("Chamber liner arcing on 98754 (Kiyo GX), tool down; replacement chamber liner FRU 853-40010-901 not on site. "
                "Coverage: Covered (Spares Forecast contract 456743).")


def field_wo(L, ctx):
    """Seed WO 34561 clean: drop its field parts case (with SAP order, logs, tasks) and the WO tree, then re-create it In Progress."""
    q, api = L.q, L.api
    for w in q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=msdyn_name eq '{WO43}'"):
        wid = w["msdyn_workorderid"]
        for c in q(f"incidents?$select=incidentid&$filter=contains(description,'field parts for WO {WO43}')"):
            for es, pk, col in (("salesorders", "salesorderid", "_lam_case_value"), ("lam_integrationlogs", "lam_integrationlogid", "_lam_incident_value"),
                                ("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value")):
                for x in q(f"{es}?$select={pk}&$filter={col} eq {c['incidentid']}"):
                    _delete(L, es, x[pk], f"WO {WO43} case {es}")
            _delete(L, "incidents", c["incidentid"], f"WO {WO43} field parts case")
        for es, pk, col in (("bookableresourcebookings", "bookableresourcebookingid", "_msdyn_workorder_value"),
                            ("msdyn_workorderproducts", "msdyn_workorderproductid", "_msdyn_workorder_value"),
                            ("lam_wocharges", "lam_wochargeid", "_lam_workorder_value"),
                            ("lam_agentactions", "lam_agentactionid", "_lam_workorder_value"),
                            ("lam_integrationlogs", "lam_integrationlogid", "_lam_workorder_value"),
                            ("annotations", "annotationid", "_objectid_value")):
            try:
                xs = q(f"{es}?$select={pk}&$filter={col} eq {wid}")
            except RuntimeError:
                xs = []
            for x in xs:
                _delete(L, es, x[pk], f"WO {WO43} {es}")
        _delete(L, "msdyn_workorders", wid, f"WO {WO43}")
    a = q("msdyn_customerassets?$select=msdyn_customerassetid,_msdyn_account_value,_msdyn_functionallocation_value"
          f"&$filter=lam_equipmentid eq '{WO43_TOOL}'")
    agr = ctx.get("agr", {}).get(WO43_AGR) or L.find("msdyn_agreements", "msdyn_agreementid", "lam_contractnumber", WO43_AGR)
    if not (a and agr):
        return L._failed(f"WO {WO43}", RuntimeError(f"missing tool {WO43_TOOL} or agreement {WO43_AGR}"))
    a = a[0]
    acct, fl = a["_msdyn_account_value"], a.get("_msdyn_functionallocation_value")
    pl = q(f"msdyn_agreements?$select=_msdyn_pricelist_value&$filter=msdyn_agreementid eq {agr}")[0].get("_msdyn_pricelist_value")
    cur = q(f"pricelevels?$select=_transactioncurrencyid_value&$filter=pricelevelid eq {pl}")[0]["_transactioncurrencyid_value"] if pl else None
    wot = L.find("msdyn_workordertypes", "msdyn_workordertypeid", "msdyn_name", "Corrective Maintenance")
    inc = L.find("msdyn_incidenttypes", "msdyn_incidenttypeid", "msdyn_name", "Corrective Maintenance")
    t = "msdyn_workorder"
    body = {"msdyn_name": WO43, "msdyn_workordersummary": WO43_SUMMARY, "msdyn_instructions": "Scenario 4 use case 4.3: field parts request",
            "lam_entitlementstatus": 520000000, "lam_billingbasis": 520000000, "lam_schedulestatus": 520000002,  # Covered, Entitled, Released
            "msdyn_timefrompromised": _dt.date.today().isoformat()}
    for attr, es, rid in (("msdyn_serviceaccount", "accounts", acct), ("msdyn_billingaccount", "accounts", acct), ("msdyn_pricelist", "pricelevels", pl),
                          ("transactioncurrencyid", "transactioncurrencies", cur), ("msdyn_workordertype", "msdyn_workordertypes", wot),
                          ("msdyn_primaryincidenttype", "msdyn_incidenttypes", inc),
                          ("msdyn_customerasset", "msdyn_customerassets", a["msdyn_customerassetid"]),
                          ("msdyn_functionallocation", "msdyn_functionallocations", fl), ("msdyn_agreement", "msdyn_agreements", agr)):
        L.bind(body, t, attr, es, rid)
    try:
        wid = api.call("POST", "msdyn_workorders?$select=msdyn_workorderid", body, solution=False, prefer=True)["msdyn_workorderid"]
    except RuntimeError as ex:
        return L._failed(f"WO {WO43}", ex)
    L.soft_patch(f"WO {WO43} In Progress", "msdyn_workorders", wid, {"msdyn_systemstatus": 690970002})
    ctx.setdefault("wo", {})[WO43] = wid
    L.ok += 1
    print(f"  WO {WO43} on {WO43_TOOL} (agreement {WO43_AGR}): Covered / Entitled, Released, no field parts case")
