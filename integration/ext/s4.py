# Package s4 - Scenario 4 spares order to cash (scenes 4.6-4.9 and inserts into Scene 4).
# Exec'd in lam_integration's globals. Adds:
#  * base patches: the spares contract sold in Scenario 3 (456743, signed) is the entitlement for Customer 1 (98% within 3 days,
#    contract prices); entitlement + validation results written on every spares case; spares.intake defaults to EM-01..EM-10.
#  * spares.s4run    - S4 intake engine for EM-11..EM-32 (PDF/xlsx attachments, blanket release, multi ship-to, credit hold,
#                      tiered entitlement, not-a-spare/FRU, part extension, trade, quality, dormant part, stock/supply/expedite,
#                      expedite rejection, machine-down qualification, date rules, change/cancel exceptions).
#  * spares.s4action - follow-on events and decisions: task decisions, carrier events, delivery + invoice + close-out,
#                      supply slip, quality events, closure by transaction type.
# Every rule value comes from the Spares Rules table (lam_sparesconfig). Synthetic: the SAP/Kinaxis/MDM/carrier/CQ responses.
import base64 as _s4_b64
import zipfile as _s4_zip
import io as _s4_io
import zlib as _s4_zlib
import xml.etree.ElementTree as _s4_ET

S4SIG = SPARES_SIG + " (S4)"
S4PEND = "S4PENDING:"
S4_TL = threading.local()
S4_TASK = {"Missing Price": 520000000, "Price Discrepancy": 520000001, "Credit Hold": 520000002, "Trade Restriction": 520000003,
           "Part Extension": 520000004, "Entitlement Review": 520000005, "Sender Scope": 520000006, "Order Change": 520000007,
           "Supply Shortage": 520000008, "Not Sold as Spare": 520000012, "Quality Block": 520000013, "Cancellation": 520000014,
           "Return Request": 520000015, "Priority Override": 520000016, "Transit Delay": 520000017, "Fee Approval": 520000018,
           "Supplier Verification": 520000019, "Supply Slip": 520000020, "Expedite Rejected": 520000021, "Spares Escalation": 520000022}
S4_LINE = {"New": 520000000, "Validated": 520000001, "Exception": 520000002, "Ordered": 520000003, "Shipped": 520000004,
           "Delivered": 520000005, "Rejected": 520000006}
S4_SHIP = {"Planned": 520000000, "Shipped": 520000001, "Delayed": 520000002, "Delivered": 520000003, "In Transit": 520000004}
S4_ORD_BLANKET_RELEASE = 520000006
S4_CREDIT_HOLD = 520000001
S4_DEFAULT_TYPE = 520000005


# ------------------------------------------------------------------ helpers
def _s4_rules():
    return {r["lam_name"]: r.get("lam_value") or "" for r in _q("lam_sparesconfigs?$select=lam_name,lam_value")}


def _s4_now():
    return dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")


def _s4_hist(case_id, text, field="lam_fulfilmenthistory"):
    old = dv("GET", f"incidents({case_id})?$select={field}").get(field) or ""
    dv("PATCH", f"incidents({case_id})", {field: (old + ("\n" if old else "") + f"{_s4_now()} UTC  {text}")[-3990:]})


def _s4_case(no):
    r = _q(f"incidents?$select=incidentid,lam_caseid,title,statecode,statuscode,_primarycontactid_value,_customerid_value,lam_intent,"
           f"lam_urgency,_parentcaseid_value,lam_sapsoid&$filter=lam_caseid eq '{_s(no)}'&$top=1")
    return r[0] if r else None


def _s4_draft(case_id, contact_id, subject, lines, kind):
    eid = draft_email(case_id, contact_id, subject, lines, kind)
    dv("PATCH", f"emails({eid})", {"lam_expectedclassification": f"{S4SIG}: {kind}"[:100]})
    return eid


def _s4_prefs(contact_id):
    if not contact_id:
        return "", set()
    t = dv("GET", f"contacts({contact_id})?$select=lam_notificationprefs").get("lam_notificationprefs") or ""
    body = re.sub(r"\(.*?\)", "", t.split(":", 1)[-1])
    ev = {x.strip().lower() for x in body.split(",") if x.strip()}
    return t, ev


def _s4_notify(case_id, contact_id, event, subject, lines, kind=None):
    """Customer update governed by the contact's notification preferences. Returns text for the case history."""
    t, ev = _s4_prefs(contact_id)
    who = dv("GET", f"contacts({contact_id})?$select=fullname")["fullname"] if contact_id else "customer"
    if event.lower() in ev:
        _s4_draft(case_id, contact_id, subject, [f"Dear {who},", ""] + lines + ["", "Lam Research Spares"], kind or event.title())
        return f"'{event}' update to {who} drafted for send (preference: {t})"
    return f"'{event}' update NOT sent to {who}: not in the contact's notification preferences ({t or 'none'})"


def _s4_task(case_id, subject, ttype, owner, desc, pending=None, hours=24, priority=1, detected="Spares Intake Agent", resolved=None):
    d = desc + (f"\n\n{S4PEND}{json.dumps(pending, default=str)}" if pending else "")
    return case_task(case_id, subject, S4_TASK[ttype], owner, d, hours=hours, priority=priority, resolved=resolved, detected=detected)


def _s4_close_task(tid, resolution):
    dv("PATCH", f"tasks({tid})", {"lam_resolution": resolution[:2000]})
    dv("PATCH", f"tasks({tid})", {"statecode": 1, "statuscode": 5})


def _s4_stock(p):
    out = {}
    for part in (p.get("lam_stockbyplant") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            try:
                out[k.strip()] = int(v)
            except ValueError:
                pass
    return out


def _s4_holidays(rules):
    return {dt.date.fromisoformat(x) for x in re.findall(r"20\d\d-\d\d-\d\d", rules.get("CALENDAR", ""))}


def _s4_bd_add(d, n, hol):
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            n -= 1
    return d


def _s4_bd_sub(d, n, hol):
    while n > 0:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            n -= 1
    return d


def _s4_transit(rules, plant, fl):
    ctry = "SG" if fl and ("singapore" in (fl.get("msdyn_name") or "").lower() or (fl.get("lam_partnerid") or "").startswith("C4-")) else "TW"
    m = re.search(rf"{plant}->{ctry}:(\d+)", rules.get("TRANSIT_DAYS", ""))
    return (int(m.group(1)) if m else 1), ctry


def _s4_tz_hours(rules):
    m = re.search(r"UTC([+-]\d+)", rules.get("TIMEZONE", ""))
    return int(m.group(1)) if m else 0


def _s4_sl_days(g, default):
    m = re.search(r"within\s+(\d+)\s*(hour|day)", (g or {}).get("lam_servicelevel") or "", re.I)
    if not m:
        return default, None
    return (1 if m.group(2).lower() == "hour" else int(m.group(1))), g.get("lam_servicelevel")


AGR_COLS = ("msdyn_agreementid,msdyn_name,lam_contractnumber,lam_contracttype,msdyn_systemstatus,msdyn_startdate,msdyn_enddate,"
            "lam_coveredtools,lam_servicelevel")


def _s4_agreements(aid):
    return _q(f"msdyn_agreements?$select={AGR_COLS}&$filter=_msdyn_serviceaccount_value eq {aid}")


def _s4_spares_contract(aid, today):
    cands = [g for g in _s4_agreements(aid)
             if g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"] and g.get("msdyn_systemstatus") in (AGR_STATUS["Active"], AGR_STATUS["Estimate"])
             and _d(g.get("msdyn_enddate")) and _d(g["msdyn_enddate"]) >= today]
    # the signed (Active) contract wins; otherwise the workbook's (lowest) contract number
    cands.sort(key=lambda g: (g.get("msdyn_systemstatus") != AGR_STATUS["Active"], g.get("lam_contractnumber") or ""))
    return cands[0] if cands else None


def _s4_contract_prices(aid):
    """Contract prices from the Scenario 3 spares forecast (quote lines of this customer)."""
    quotes = {q["quoteid"] for q in _q(f"quotes?$select=quoteid&$filter=_customerid_value eq {aid}")}
    out = {}
    for r in _q("lam_sparesforecastlines?$select=_lam_product_value,lam_contractprice,_lam_quote_value,lam_name"):
        if r.get("_lam_quote_value") in quotes and r.get("lam_contractprice"):
            out[r["_lam_product_value"]] = float(r["lam_contractprice"])
    return out


def _s4_live(g, today):
    s, e = _d(g.get("msdyn_startdate")), _d(g.get("msdyn_enddate"))
    return g.get("msdyn_systemstatus") == AGR_STATUS["Active"] and s and e and s <= today <= e


# ------------------------------------------------------------------ base patches (EM-01..EM-10 and the portal use the base agent)
_s4_base_price_item = _price_item


def _price_item(pid, pl):
    cp = (getattr(S4_TL, "prices", None) or {}).get(pid)
    if cp:
        return {"productpricelevelid": None, "amount": cp}
    return _s4_base_price_item(pid, pl)


_s4_base_entitlement = SparesEmail.entitlement


def _s4_entitlement(self, today):
    g = _s4_spares_contract(self.acct["accountid"], today) if self.acct else None
    if not g:
        r = _s4_base_entitlement(self, today)
        self._ent_text = f"{r[1]}: delivery within {r[2]} days at customer price (no spares contract applies)"
        return r
    tier = fv(self.acct, "lam_tier") or "Basic"
    days, sl = _s4_sl_days(g, SL_DAYS.get(tier, 5))
    S4_TL.prices = _s4_contract_prices(self.acct["accountid"])
    status = fv(g, "msdyn_systemstatus") or "?"
    text = (f"Contract {g['lam_contractnumber']} (spares contract sold in Scenario 3, {status}, signed; {sl or 'service level'}): "
            f"delivery within {days} days, contract prices")
    self.note("OK", f"Entitlement: spares contract {g['lam_contractnumber']} ({status}, term {str(g.get('msdyn_startdate'))[:10]}..{str(g.get('msdyn_enddate'))[:10]}; "
                    f"SPARES_CONTRACT_TERMS: a signed contract applies from signature) -> {sl or ''} -> delivery within {days} days at contract price")
    agent_action(f"Entitlement: {self.ref} -> contract {g['lam_contractnumber']}", AGENT_ENTITLEMENT,
                 {"customer": self.acct["name"], "contract": g["lam_contractnumber"], "status": status, "serviceLevel": g.get("lam_servicelevel"),
                  "contractPrices": len(S4_TL.prices)}, text, 0.96, human=None, ref=f"S4 {self.ref}")
    self._ent_text = text
    return g, f"Contract {g['lam_contractnumber']}", days


SparesEmail.entitlement = _s4_entitlement
_s4_base_finish = SparesEmail.finish


def _s4_finish(self, case, intent, outcome, *a, **k):
    r = _s4_base_finish(self, case, intent, outcome, *a, **k)
    S4_TL.prices = {}
    if not outcome.startswith("Duplicate"):
        try:
            body = {"lam_validationresults": "\n".join(self.findings)[-3990:]}
            if getattr(self, "_ent_text", None):
                body["lam_entitlementapplied"] = self._ent_text[:3990]
            dv("PATCH", f"incidents({case['incidentid']})", body)
        except Exception as e:  # noqa: BLE001 - the case is already created; the summary fields are best effort
            logging.warning("s4: case summary fields not written: %s", e)
    return r


SparesEmail.finish = _s4_finish
_s4_base_field_parts = _field_parts


def _s4_fp_entitlement(cno):
    """Field parts (FS) get the same entitlement check as customer spares orders: spares contract -> service level + contract prices."""
    c = _s4_case(cno)
    if not c:
        return
    cid, aid, today = c["incidentid"], c["_customerid_value"], dt.date.today()
    acct = dv("GET", f"accounts({aid})?$select=accountid,name,lam_tier")
    tier = fv(acct, "lam_tier") or "Basic"
    g = _s4_spares_contract(aid, today)
    prices = _s4_contract_prices(aid) if g else {}
    if g:
        days, sl = _s4_sl_days(g, SL_DAYS.get(tier, 5))
        status = fv(g, "msdyn_systemstatus") or "?"
        text = (f"Contract {g['lam_contractnumber']} (spares contract sold in Scenario 3, {status}, signed; {sl or 'service level'}): "
                f"delivery within {days} days, contract prices")
        src = f"Contract {g['lam_contractnumber']}"
    else:
        days = SL_DAYS.get(tier, 5)
        text = f"{tier} tier default: delivery within {days} days at list price (no spares contract applies)"
        src = f"{tier} tier default"
    found = []
    for so in _q(f"salesorders?$select=salesorderid&$filter=_lam_case_value eq {cid}"):
        for ln in _q(f"salesorderdetails?$select=salesorderdetailid,_productid_value,quantity,priceperunit,lam_commitdate"
                     f"&$filter=_salesorderid_value eq {so['salesorderid']}"):
            body = {"lam_entitlementresult": src[:100]}
            if g:
                body["lam_agreement@odata.bind"] = f"/msdyn_agreements({g['msdyn_agreementid']})"
            cp = prices.get(ln["_productid_value"])
            if cp:
                body.update({"priceperunit": cp, "lam_pricesource": PSRC["Contract"]})
            dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", body)
            found.append(f"{fv(ln, '_productid_value')} x{int(ln.get('quantity') or 0)} at {cp or ln.get('priceperunit')} "
                         f"({'contract' if cp else 'list'} price), commit {str(ln.get('lam_commitdate') or '')[:10]}")
    val = [f"Entitlement: {text}", "Validation: account active, ship-to is the tool's dock, parts sellable as spares"] + \
          [f"Line {x}" for x in found] + ["Orchestration: SAP S/4HANA CreateSparesOrder queued (same path as customer spares orders)"]
    dv("PATCH", f"incidents({cid})", {"lam_entitlementapplied": text[:3990], "lam_validationresults": "\n".join(val)[-3990:]})
    agent_action(f"Entitlement: field parts {cno} -> {src}", AGENT_ENTITLEMENT,
                 {"customer": acct.get("name"), "tier": tier, "contract": g.get("lam_contractnumber") if g else None,
                  "contractPrices": len(prices), "lines": len(found)}, text, 0.96, case_id=cid, human=None, ref=f"FS {cno}")


def _field_parts(w, parts, urgency, need, why):
    cno, made = _s4_base_field_parts(w, parts, urgency, need, why)
    if made:
        try:
            _s4_fp_entitlement(cno)
        except Exception as e:  # noqa: BLE001 - the case and order exist; entitlement fields are best effort
            logging.warning("s4: field parts entitlement not written for %s: %s", cno, e)
    return cno, made
_s4_base_intake = INTERNAL.get("spares.intake", spares_intake)


def _s4_intake(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    if not req.get("emailIds"):
        ids = []
        for e in _q("emails?$select=activityid,lam_expectedclassification&$filter=directioncode eq false and statecode eq 0 and "
                    "startswith(lam_expectedclassification,'EM-')"):
            m = re.match(r"EM-(\d+)", e.get("lam_expectedclassification") or "")
            if m and int(m.group(1)) <= 10:
                ids.append(e["activityid"])
        req["emailIds"] = ids or ["00000000-0000-0000-0000-000000000000"]
        log = dict(log, lam_request=json.dumps(req))
    return _s4_base_intake(log_id, log)


INTERNAL["spares.intake"] = _s4_intake


# ------------------------------------------------------------------ attachments
def _s4_pdf_rows(data):
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        s = m.group(1)
        try:
            s = _s4_zlib.decompress(s)
        except Exception:  # noqa: BLE001 - uncompressed stream
            pass
        for t in re.findall(rb"\(((?:\\.|[^\\)])*)\)\s*Tj", s):
            texts.append(re.sub(rb"\\(.)", rb"\1", t).decode("latin-1"))
    return [" | ".join(c for c in re.split(r"\s{2,}", t.strip()) if c) for t in texts]


def _s4_xlsx_rows(data):
    z = _s4_zip.ZipFile(_s4_io.BytesIO(data))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in _s4_ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    rows = []
    for r in _s4_ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter("{%s}row" % ns["m"]):
        vals = []
        for c in r.findall("m:c", ns):
            v = c.find("m:v", ns)
            v = v.text if v is not None else ""
            vals.append(shared[int(v)] if c.get("t") == "s" else re.sub(r"\.0$", "", v))
        rows.append(" | ".join(vals))
    return rows


def _s4_table_lines(rows):
    """Header-mapped purchase-order table -> lines (part, qty, need, shipTo, unitPrice)."""
    out, hdr = [], None
    for raw in rows:
        cells = [c.strip() for c in raw.split("|")]
        low = [c.lower() for c in cells]
        if any("part" in c for c in low) and any(c.startswith("qty") or c == "quantity" for c in low):
            hdr = {}
            for i, c in enumerate(low):
                for key, pat in (("part", r"part"), ("qty", r"^(qty|quantity)"), ("need", r"need|deliver"), ("shipTo", r"ship"),
                                 ("price", r"price"), ("desc", r"desc")):
                    if re.search(pat, c) and key not in hdr:
                        hdr[key] = i
            continue
        if hdr and len(cells) > hdr.get("part", 99) and PART_RE.fullmatch(cells[hdr["part"]]):
            g = lambda k: cells[hdr[k]] if k in hdr and hdr[k] < len(cells) else None  # noqa: E731
            q = re.search(r"\d+", g("qty") or "")
            out.append({"part": g("part"), "qty": int(q.group(0)) if q else None,             "need": DATE_RE.search(g("need")).group(1) if g("need") and DATE_RE.search(g("need")) else None, "shipTo": g("shipTo"),
                        "unitPrice": float(re.sub(r"[^\d.]", "", g("price"))) if g("price") and re.search(r"\d", g("price")) else None,
                        "source": raw[:160]})
    return out


# ------------------------------------------------------------------ S4 intake engine
class S4Email(SparesEmail):
    def signature(self, lines):
        # desk demand is deduplicated only against desk cases, never against the 4.1a inbox cases
        return super().signature(lines) + "|S4"

    def load(self):
        super().load()
        self.ref = "S4 " + self.ref
        self.rules = _s4_rules()
        self.hol = _s4_holidays(self.rules)
        self.attach_note = None
        self.order_holds, self.post = [], []

    def new_case(self, title, ctype, intent, urgency, sig="", status=None):
        r = super().new_case(title, ctype, intent, urgency, sig, status)
        d = dv("GET", f"incidents({r['incidentid']})?$select=description")["description"] or ""
        dv("PATCH", f"incidents({r['incidentid']})", {"description": d.replace(SPARES_SIG, S4SIG, 1)})
        return r

    def receipt(self):
        c = dt.datetime.fromisoformat((self.e.get("createdon") or dt.datetime.utcnow().isoformat())[:19])
        local = c + dt.timedelta(hours=_s4_tz_hours(self.rules))
        return local.date(), local

    # attachments (PDF / spreadsheet) -> lines
    def attachment_lines(self):
        atts = _q(f"activitymimeattachments?$select=filename,mimetype,body&$filter=_objectid_value eq {self.eid}")
        for a in atts:
            data = _s4_b64.b64decode(a.get("body") or "")
            fn = a.get("filename") or ""
            if fn.lower().endswith(".pdf"):
                rows, kind = _s4_pdf_rows(data), "PDF"
            elif fn.lower().endswith(".xlsx"):
                rows, kind = _s4_xlsx_rows(data), "spreadsheet"
            else:
                continue
            lines = _s4_table_lines(rows)
            self.attach_text = "\n".join(rows)
            if lines:
                self.note("OK", f"Attachment {fn} ({kind}, {len(data):,} bytes) read: {len(rows)} text row(s), PO table with "
                                f"{len(lines)} line(s) - " + "; ".join(f"{ln['part']} x{ln['qty']}" for ln in lines))
                self.attach_note = f"{fn} ({kind})"
                po = re.search(r"(?:PURCHASE ORDER|PO)\s*(?:Number)?\s*\|?\s*(\d{6,10})", self.attach_text, re.I)
                self.att_po = po.group(1) if po else None
                return lines
        return []

    def body_lines(self):
        out, seen = [], set()
        for raw in self.body.splitlines():
            for m in PART_RE.finditer(raw):
                pn = m.group(1)
                if pn in seen:
                    continue
                seen.add(pn)
                rest = raw[m.end():]
                q = re.search(r"(?:\bx\s*|qty[:\s]*|quantity[:\s]*)(\d{1,4})\b(?!-)", rest, re.I)
                st = re.search(r"ship[- ]?to\s*:?\s*([A-Z0-9][\w-]{2,12})", rest, re.I)
                pr = re.search(r"(?:@|at USD|USD)\s*([\d,]+(?:\.\d+)?)", rest, re.I)
                need = DATE_RE.search(rest)
                out.append({"part": pn, "qty": int(q.group(1)) if q else None, "need": need.group(1) if need else None,
                            "shipTo": st.group(1) if st else None, "unitPrice": float(pr.group(1).replace(",", "")) if pr else None,
                            "source": raw.strip()[:160]})
        return out

    def site_shipto(self):
        m = re.search(r"\bfab\s*(\d+[a-z]?)\b", self.text, re.I)
        if m:
            site = _fl(f"lam_code eq 'FAB-{_s(m.group(1).upper())}'")
            if site:
                self.note("OK", f"'{site['msdyn_name']}' mentioned; the site has no separate dock records -> ship to the site itself "
                                f"({site['lam_partnerid']})", 0.02)
                return site
        return None

    def line_shipto(self, code):
        fl = _fl(f"lam_partnerid eq '{_s(code)}'")
        if not fl:
            self.note("WARN", f"Ship-to {code} is not a known partner record", 0.2)
        return fl

    # ---- entitlement with the installed base (linked / overlapping / unlinked / expired) and the spares contract
    def s4_entitlement(self, today, urgency):
        tier = fv(self.acct, "lam_tier") or "Basic"
        aid = self.acct["accountid"]
        agrs = [g for g in _s4_agreements(aid) if g.get("lam_contracttype") != S4_DEFAULT_TYPE]
        spares = _s4_spares_contract(aid, today)
        prices = _s4_contract_prices(aid) if spares else {}
        ent = {"tier": tier, "agr": spares, "days": SL_DAYS.get(tier, 5), "source": f"{tier} tier default terms", "prices": prices,
               "priority": 2 if tier == "Premium" else 3, "billing": "customer price", "hold": None, "sl": None}
        dflt = self.rules.get(f"DEFAULT_TERMS_{tier.upper()}", "")
        decision = {"customer": self.acct["name"], "eventDate": today.isoformat(), "tier": tier, "steps": []}
        if spares:
            d, sl = _s4_sl_days(spares, ent["days"])
            ent.update(days=d, sl=sl, source=f"Contract {spares['lam_contractnumber']} (Scenario 3 spares contract)", billing="contract price",
                       priority=2)
            decision["steps"].append(f"Spares contract {spares['lam_contractnumber']} ({fv(spares, 'msdyn_systemstatus')}, signed) -> {sl}; contract prices "
                                     f"for {len(prices)} part(s) [SPARES_CONTRACT_TERMS]")
        if self.asset:
            eq = self.asset["lam_equipmentid"]
            a = dv("GET", f"msdyn_customerassets({self.asset['msdyn_customerassetid']})?$select=_lam_agreement_value,lam_toolstatus,"
                          "_msdyn_functionallocation_value,_msdyn_product_value")
            self.asset.update(a)
            # the spares contract is applied above; only service contracts decide service-level coverage of the tool
            covering = [g for g in agrs if eq in (g.get("lam_coveredtools") or "").split() and g.get("lam_contracttype") != AGR_TYPE["Spares Forecast"]]
            live = [g for g in covering if _s4_live(g, today)]
            decision["steps"].append(f"Tier 1 automated lookup: tool {eq} linked to "
                                     f"{next((g['lam_contractnumber'] for g in agrs if g['msdyn_agreementid'] == a.get('_lam_agreement_value')), 'no contract')}; "
                                     f"contracts listing the tool: {', '.join(g['lam_contractnumber'] for g in covering) or 'none'}")
            # a signed (Active) spares contract that lists the tool applies from signature and competes in the overlap rule
            signed = [spares] if spares and spares.get("msdyn_systemstatus") == AGR_STATUS["Active"] \
                and eq in (spares.get("lam_coveredtools") or "").split() else []
            if len(live) + len(signed) > 1:
                cands = live + signed
                rule = self.rules.get("ENTITLEMENT_OVERLAP_RULE", "Latest start date wins")
                pick = sorted(cands, key=lambda g: (g.get("msdyn_startdate") or "", -len((g.get("lam_coveredtools") or "").split())), reverse=True)[0]
                d, sl = _s4_sl_days(pick, ent["days"])
                txt = (f"Tool {eq} matches {len(cands)} active contracts: " +
                       "; ".join(f"{g['lam_contractnumber']} ({fv(g, 'lam_contracttype') or 'contract'}) {str(g['msdyn_startdate'])[:10]}..{str(g['msdyn_enddate'])[:10]}"
                                 for g in cands) +
                       f" -> ENTITLEMENT_OVERLAP_RULE '{rule}' -> {pick['lam_contractnumber']}")
                self.note("OK", txt)
                decision["steps"].append(txt)
                others = ", ".join(g["lam_contractnumber"] for g in cands if g is not pick)
                self._overlap_hist = (f"Entitlement resolved automatically: {txt}. Chosen {pick['lam_contractnumber']} (rule '{rule}'); "
                                      f"also matched and recorded: {others}")
                src = (f"Contract {pick['lam_contractnumber']} (Scenario 3 spares contract; overlap rule over {others})" if pick is spares
                       else ent["source"] + f"; service contract {pick['lam_contractnumber']} (overlap rule)")
                ent.update(days=min(d, ent["days"]) if spares else d, svc=None if pick is spares else pick, source=src, priority=2)
                agent_action(f"Entitlement: {self.ref} overlap -> {pick['lam_contractnumber']}", AGENT_ENTITLEMENT, decision, txt, 0.95,
                             human=None, ref=self.ref)
            elif len(live) == 1:
                d, sl = _s4_sl_days(live[0], ent["days"])
                ent.update(days=min(d, ent["days"]), svc=live[0], sl=sl or ent["sl"], source=ent["source"] if spares else
                           f"Service contract {live[0]['lam_contractnumber']} ({sl or 'tier service level'})", priority=2)
                self.note("OK", f"Tool {eq} covered by service contract {live[0]['lam_contractnumber']} ({live[0].get('lam_servicelevel') or 'tier service level'})")
            elif covering and not live:
                ended = all(_d(g.get("msdyn_enddate")) and _d(g["msdyn_enddate"]) < today for g in covering)
                why = "; ".join(f"{g['lam_contractnumber']} {fv(g, 'msdyn_systemstatus')} "
                                f"(term {str(g.get('msdyn_startdate'))[:10]}..{str(g.get('msdyn_enddate'))[:10]})" for g in covering)
                state = "expired" if ended else "not in force"
                if spares:
                    txt = (f"Tool {eq}: service contract(s) {why} {state} -> spares contract {spares['lam_contractnumber']} governs delivery and price")
                    self.note("OK", txt)
                    decision["steps"].append(txt)
                else:
                    txt = f"Tool {eq}: only {state} contract(s) {why} -> Lam DEFAULT entitlement governs ({dflt}); no exception raised"
                    self.note("OK", txt)
                    decision["steps"].append(txt)
                    agent_action(f"Entitlement: {self.ref} {state} -> default terms", AGENT_ENTITLEMENT, decision, txt, 0.95, human=None, ref=self.ref)
                    ent["source"] = f"{tier} tier default terms (contract {covering[0]['lam_contractnumber']} {state})"
            elif not covering and not spares:
                # tier 2: Entitlement agent searches contracts + installed base for the same model at the same site
                cands = []
                for g in agrs:
                    if not _s4_live(g, today):
                        continue
                    for t in (g.get("lam_coveredtools") or "").split():
                        o = _q(f"msdyn_customerassets?$select=lam_equipmentid,_msdyn_product_value,_msdyn_functionallocation_value&$filter=lam_equipmentid eq '{t}'&$top=1")
                        if o and o[0].get("_msdyn_product_value") == a.get("_msdyn_product_value"):
                            same_site = o[0].get("_msdyn_functionallocation_value") == a.get("_msdyn_functionallocation_value")
                            cands.append((g, t, same_site))
                decision["steps"].append("Tier 1: no contract found for the tool's serial/equipment ID")
                if cands:
                    g, t, same = sorted(cands, key=lambda c: not c[2])[0]
                    conf = 0.72 if same else 0.55
                    thr = re.search(r"below (0\.\d+)", self.rules.get("ENTITLEMENT_TIERS", "")) or re.match("(0.90)", "0.90")
                    prop = (f"Entitlement agent (tier 2): tool {eq} is the same model as tool {t}{' at the same site' if same else ''}, which contract "
                            f"{g['lam_contractnumber']} covers ({g.get('lam_servicelevel') or 'service contract'}). Proposed link: {eq} -> "
                            f"{g['lam_contractnumber']} (confidence {conf:.2f}, below {thr.group(1)}) -> tier 3: account team confirms")
                    self.note("EXCEPTION", prop, 0.2)
                    decision["steps"].append(prop)
                    agent_action(f"Entitlement: {self.ref} tool {eq} unlinked -> propose {g['lam_contractnumber']}", AGENT_ENTITLEMENT, decision,
                                 prop, conf, human=None, ref=self.ref)
                    ent["hold"] = {"kind": "entitlement_link", "asset": self.asset["msdyn_customerassetid"], "equipment": eq,
                                   "agreement": g["msdyn_agreementid"], "contract": g["lam_contractnumber"], "text": prop}
                else:
                    self.note("OK", f"Tool {eq}: no contract in tiers 1-2 -> {tier} default terms ({dflt})")
        if urgency == "Machine Down":
            ent["priority"] = 1
        ent["text"] = (f"{ent['source']}: delivery within {ent['days']} business days{(' (' + ent['sl'] + ')') if ent.get('sl') else ''}; "
                       f"priority {ent['priority']}; billing {ent['billing']}" + (f". PENDING: {ent['hold']['text']}" if ent["hold"] else ""))
        self._ent_text = ent["text"]
        self.note("OK", f"Entitlement applied: {ent['text']}")
        return ent

    # ---- line validation
    def check_line(self, i, ln, p, ent, urgency, today, recv):
        """-> line dict for the order + list of post-create actions."""
        r = self.rules
        sp = self.shipto_of(ln)
        plant = re.search(r"plant (\d{4})", (sp or {}).get("lam_servingplant") or "") or re.match("(4100)", "4100")
        plant = plant.group(1)
        plants = [x.strip() for x in (p.get("lam_plants") or "").split(";") if x.strip()]
        qty = ln["qty"] or 1
        L = {"i": i, "ln": ln, "p": p, "qty": qty, "shipto": sp, "status": "Validated", "notes": [], "post": [], "restriction": None,
             "commit": None, "price": None, "src": None}
        # price
        cp = ent["prices"].get(p["productid"])
        if self.blanket_line and self.blanket_line.get("_productid_value") == p["productid"]:
            L["price"], L["src"] = float(self.blanket_line["priceperunit"]), "Contract"
            L["notes"].append(f"price {L['price']:,.0f} from blanket 678678 line {self.blanket_line['lineitemnumber']}")
        elif cp:
            L["price"], L["src"] = cp, "Contract"
            L["notes"].append(f"contract price {cp:,.0f} ({ent['agr']['lam_contractnumber']})")
        else:
            pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")[0]["pricelevelid"]
            pli = _s4_base_price_item(p["productid"], pl)
            price = float(pli["amount"]) if pli and pli.get("amount") else (float(p["price"]) if p.get("price") else None)
            L["price"], L["src"] = price, "Customer Price"
            L["notes"].append(f"customer price {price:,.0f}" if price else "no price")
        tol = float(r.get("PRICE_TOLERANCE_PCT") or 2)
        if ln.get("unitPrice") and L["price"]:
            gap = (ln["unitPrice"] - L["price"]) / L["price"] * 100
            if abs(gap) > tol:
                txt = (f"{p['productnumber']}: PO price {ln['unitPrice']:,.0f} vs {L['src'].lower()} price {L['price']:,.0f} ({gap:+.1f}%, "
                       f"tolerance {tol:g}%) -> reconciliation task on this line; line proceeds at {L['price']:,.0f} (BLOCKING_RULES: price is not blocking)")
                self.note("EXCEPTION", txt, 0.05)
                L["post"].append(("task", "Price Discrepancy", "Spares pricing analyst", f"Price discrepancy: {p['productnumber']} line {(i + 1) * 10}", txt,
                                  {"kind": "price_discrepancy", "part": p["productnumber"], "poPrice": ln["unitPrice"], "price": L["price"]}))
        # superseded part -> successor proposed, line held until approved
        if ln.get("superseded"):
            alts = p.get("lam_alternates") or "none"
            txt = (f"{ln['superseded']} is superseded -> successor {p['productnumber']} {p['name']} proposed "
                   f"({L['price']:,.0f} each); approved alternates: {alts} -> line held until the successor is approved, then ordered"
                   if L["price"] else f"{ln['superseded']} is superseded -> successor {p['productnumber']} proposed; approved alternates: {alts}")
            self.note("EXCEPTION", txt, 0.05)
            L.update(status="Exception", restriction=f"Superseded {ln['superseded']} - successor {p['productnumber']} pending approval")
            L["post"].append(("task", "Lifecycle Notice", "Spares CSR", f"Superseded part: {ln['superseded']} -> {p['productnumber']}", txt,
                              {"kind": "supersede", "from": ln["superseded"], "toNo": p["productnumber"], "alternates": alts}))
            return L
        # not sold as a spare -> FRU, line held
        if p.get("lam_spareeligible") is False:
            fru = dv("GET", f"products({p['_lam_fru_value']})?$select=productid,productnumber,name,price") if p.get("_lam_fru_value") else None
            txt = (f"{p['productnumber']} {p['name']} is not sold as a spare (Teamcenter/MDM flag) -> line held"
                   + (f"; FRU {fru['productnumber']} {fru['name']} proposed" if fru else "") + " -> spares product manager")
            self.note("EXCEPTION", txt, 0.15)
            L.update(status="Exception", restriction=f"Not a spare - FRU {fru['productnumber'] if fru else 'n/a'} proposed")
            L["post"].append(("task", "Not Sold as Spare", "Spares product manager", f"Not sold as a spare: {p['productnumber']} -> FRU", txt,
                              {"kind": "fru", "fru": fru and fru["productid"], "fruNo": fru and fru["productnumber"], "fruPrice": fru and fru.get("price")}))
            return L
        # serving plant extension
        if plants and plant not in plants:
            txt = (f"{p['productnumber']} is not extended to serving plant {plant} (extended to {', '.join(plants)}) -> part-extension workflow: "
                   f"MDM extension request; line held until extended, then processing resumes")
            self.note("EXCEPTION", txt, 0.1)
            L.update(status="Exception", restriction=f"Not extended to plant {plant} - MDM extension requested")
            L["post"].append(("task", "Part Extension", "Master data steward", f"Extend {p['productnumber']} to plant {plant}", txt,
                              {"kind": "extend", "plant": plant, "part": p["productnumber"], "productId": p["productid"]}))
            L["post"].append(("log", "Informatica MDM", "ExtendMaterial", {"material": p["productnumber"], "plant": plant, "requestedBy": "Spares Intake Agent"},
                              {"status": "REQUESTED", "changeRequest": f"CR-{stable_num(p['productnumber'], plant, digits=5):05d}"},
                              f"MDM extension requested: {p['productnumber']} -> plant {plant}"))
            return L
        # trade / export restriction
        if p.get("lam_traderestriction"):
            lic = r.get("TRADE_LICENCES", "")
            mdm = self.acct.get("lam_mdmid")
            if mdm and mdm in lic:
                L["notes"].append(f"{p['lam_traderestriction']}: cleared - licence on file ({lic})")
                L["restriction"] = f"{p['lam_traderestriction']} - cleared ({lic.split(':', 1)[-1].strip()})"
            else:
                txt = (f"{p['productnumber']}: {p['lam_traderestriction']} - no licence on file for {self.acct['name']} ({mdm}) and ship-to "
                       f"{(sp or {}).get('lam_partnerid')} -> line held, routed to Trade Compliance; the rest of the order proceeds")
                self.note("EXCEPTION", txt, 0.1)
                L.update(status="Exception", restriction=f"{p['lam_traderestriction']} - held for Trade Compliance")
                L["post"].append(("task", "Trade Restriction", "Trade Compliance", f"Trade screen: {p['productnumber']} to {(sp or {}).get('lam_partnerid')}", txt,
                                  {"kind": "trade", "part": p["productnumber"]}))
                L["post"].append(("log", "ComplianceQuest", "TradeScreen", {"material": p["productnumber"], "soldTo": mdm, "shipTo": (sp or {}).get("lam_partnerid")},
                                  {"result": "HOLD", "reason": "no export licence on file"}, f"Trade screen HOLD: {p['productnumber']}"))
                return L
        # confirmed quality block
        if p.get("lam_qualityblock"):
            txt = f"{p['productnumber']}: confirmed quality issue {p['lam_qualityblock']} with a governed blocking rule -> line held"
            self.note("EXCEPTION", txt, 0.1)
            L.update(status="Exception", restriction=f"Quality block {p['lam_qualityblock']}")
            return L
        # dates
        days = 1 if urgency == "Machine Down" else ent["days"]
        sl_date = _s4_bd_add(recv, days, self.hol)
        transit, ctry = _s4_transit(r, plant, sp)
        need = _d(ln.get("need") or self.need_date())
        L["sl"] = sl_date
        # dormant part
        lod = _d(p.get("lam_lastorderdate"))
        dm = int(r.get("DORMANT_MONTHS") or 24)
        if lod and (today - lod).days > dm * 30.4:
            quote = r.get(f"SUPPLY_{p['productnumber']}", "")
            txt = (f"{p['productnumber']} is dormant (last order {lod}, > {dm} months): the stored lead time ({p.get('lam_leadtimedays') or '?'} days) is "
                   f"NOT used for a commit; supplier lead time and cost requested first -> no commit date yet")
            self.note("EXCEPTION", txt, 0.1)
            L.update(status="New", restriction="Dormant - supplier verification pending")
            L["post"].append(("task", "Supplier Verification", "Spares supply planner", f"Verify supplier lead time/cost: {p['productnumber']}", txt,
                              {"kind": "supplier", "part": p["productnumber"], "quote": quote, "transit": transit}))
            L["post"].append(("log", "Kinaxis", "SupplierQuote", {"material": p["productnumber"], "qty": qty, "needDate": str(need)},
                              {"status": "QUOTE REQUESTED", "supplier": "(synthetic) Heater supplier"}, f"Supplier quote requested: {p['productnumber']}"))
            return L
        # commit vs need vs SL (date rules)
        if need and need > sl_date:
            commit = need
            L["notes"].append(f"need {need} after SL date {sl_date}: commit = need date")
        else:
            commit = sl_date
            if need and need < sl_date:
                txt = (f"Requested {need} is earlier than the entitlement service-level date {sl_date} ({days} business days from receipt "
                       f"{recv} {r.get('TIMEZONE', '')}, calendar {r.get('CALENDAR', '')}); commit {sl_date} meets the entitlement "
                       f"[{r.get('DATE_COMPARE_RULE', '')}] -> proceeds as a standard order, no exception")
                self.note("OK", txt)
        # stock by plant + allocation
        stock = _s4_stock(p)
        alloc = 0
        for o in _q(f"salesorderdetails?$select=quantity&$filter=_productid_value eq {p['productid']} and lam_linestatus eq {S4_LINE['Ordered']}"
                    f" and createdon ge {(today - dt.timedelta(days=30)).isoformat()}"):
            alloc += int(o.get("quantity") or 0)
        avail = max(stock.get(plant, 0) - (alloc if urgency != "Machine Down" else 0), 0)
        L["notes"].append(f"stock {plant}:{stock.get(plant, 0)} (allocated to open orders {alloc}; "
                          f"{'machine-down priority allocates first' if urgency == 'Machine Down' else 'allocation by priority ' + str(ent['priority'])})")
        if self.blanket_line:
            L["notes"].append("supply reserved for blanket 678678")
        elif qty <= avail:
            L["strategy"] = f"Ship complete from plant {plant}"
        else:
            other = {k: v for k, v in stock.items() if k != plant and v > 0}
            if avail + sum(other.values()) >= qty:
                k = sorted(other, key=lambda x: -other[x])[0]
                lt, _ = _s4_transit(r, k, sp)
                earliest = _s4_bd_add(recv, lt + 1, self.hol)
                L["strategy"] = (f"Split: {avail} from plant {plant} + {qty - avail} lateral from plant {k} (transit {lt}d)" if avail else
                                 f"Lateral from plant {k} (transit {lt}d)")
                if earliest > commit:
                    commit = earliest
                self.note("OK", f"{p['productnumber']}: {L['strategy']}; commit {commit}")
            else:
                short = qty - avail
                L["short"] = short
                sup = r.get(f"SUPPLY_{p['productnumber']}", "")
                ms, me = re.search(r"standard (\d+)", sup), re.search(r"expedite (\d+) @ (\d+)", sup)
                std = recv + dt.timedelta(days=int(ms.group(1)) + transit) if ms else None
                exp = (recv + dt.timedelta(days=int(me.group(1)) + transit), float(me.group(2))) if me else None
                thr = float(r.get("EXPEDITE_COST_THRESHOLD_USD") or 5000)
                head = (f"{p['productnumber']} x{qty}: available {avail} at {plant}, none elsewhere -> short {short}; entitled SL date {sl_date} "
                        f"(need {need or '-'}).")
                sr = {"part": p, "qty": short, "need": need or commit, "std": std, "exp": exp}
                target = max(sl_date, need) if need else sl_date
                if std and std <= target:
                    txt = (head + f" Routine supply request: supply commit {std} still meets {target} -> no exception "
                                  f"[{r.get('DATE_COMPARE_RULE', '')}]")
                    self.note("OK", txt)
                    commit = max(commit, std)
                    sr.update(status="Committed (routine)", commit=std)
                elif exp and exp[0] <= target and exp[1] <= thr:
                    txt = (head + f" Standard supply {std} misses; expedite {exp[0]} at {exp[1]:,.0f} USD meets the SL within the "
                                  f"{thr:,.0f} USD threshold -> expedite approved automatically, case stays in the automated flow")
                    self.note("OK", txt)
                    commit = max(commit, exp[0])
                    sr.update(status="Expedite approved (auto)", commit=exp[0], cost=exp[1])
                    L["post"].append(("log", "Kinaxis", "ExpediteQuote", {"material": p["productnumber"], "qty": short, "needDate": str(target)},
                                      {"expediteDate": str(exp[0]), "cost": exp[1], "decision": "AUTO (meets SL, under threshold)"},
                                      f"Expedite {p['productnumber']}: {exp[0]} at {exp[1]:,.0f} USD (auto)"))
                else:
                    why = (f"expedite {exp[0]} at {exp[1]:,.0f} USD " + ("misses the SL" if exp[0] > target else "") +
                           (" and " if exp[0] > target and exp[1] > thr else "") + (f"exceeds the {thr:,.0f} USD threshold" if exp[1] > thr else "")) if exp else "no expedite option"
                    txt = (head + f" Expedite not recovered ({why}) -> supply shortage: supply request to supply chain, back-order in SAP "
                                  f"at the supply date {std}, spares escalations specialist decides")
                    self.note("EXCEPTION", txt, 0.15)
                    commit = max(commit, std or commit)
                    sr.update(status="Back-order / escalated", commit=std, cost=exp[1] if exp else None, escalate=txt)
                L["sr"] = sr
        L["commit"], L["ship"] = commit, _s4_bd_sub(commit, transit, self.hol)
        L["notes"].append(f"delivery {commit} at {ctry} dock = ship {L['ship']} + {transit}d transit [{r.get('DATE_BASIS', '')}]")
        return L

    def shipto_of(self, ln):
        return ln.get("_fl") or self.shipto

    def _base_run(self):
        """Not an S4 pattern (no lines, unknown sender, ...): hand over to the standard intake agent."""
        self.findings, self.conf, self.shipto, self.asset, self.lines = [], 0.97, None, None, []
        return SparesEmail.run(self)

    # ---- the run
    def run(self):
        self.load()
        if self.e.get("statecode") != 0:
            return {"email": self.ref, "outcome": "already processed"}
        self.ai, self.ai_path = None, "Rules fallback"
        today = dt.date.today()
        recv, recv_dt = self.receipt()
        self.note("OK", f"Received {recv_dt:%Y-%m-%d %H:%M} local ({self.rules.get('TIMEZONE', 'UTC')}) - "
                        f"rules: Spares Rules table; data pack: {self.rules.get('DATA_PACK', '')}")
        self.blanket_line = None
        intent = self.intent()
        if intent not in ("Change", "Cancellation") and re.search(r"\border\s*(?:no\.?|number|#)?\s*\d{6,10}\b", self.subject + " " + self.text, re.I) \
                and re.search(r"\b(earlier|later|reschedule|change|quantity|move)\b", self.text, re.I) and not re.search(r"\bblanket\b", self.text, re.I):
            intent = "Change"
        self.note("OK", f"Intent: {intent}")
        self.asset = self.find_asset()
        if intent in ("Change", "Cancellation"):
            return self.s4_change(intent)
        self.lines = self.attachment_lines() or self.body_lines()
        if not self.lines:
            return self._base_run()
        # ship-to per line, then header
        for ln in self.lines:
            ln["qty"] = ln["qty"] or 1
            ln["_fl"] = self.line_shipto(ln["shipTo"]) if ln.get("shipTo") else None
        self.shipto = next((ln["_fl"] for ln in self.lines if ln.get("_fl")), None) or self.find_shipto() or self.site_shipto()
        tos = {ln["_fl"]["lam_partnerid"] for ln in self.lines if ln.get("_fl")}
        for ln in self.lines:
            self.note("OK", f"Line: {ln['part']} x{ln['qty']}" + (f" need {ln['need']}" if ln.get("need") else "") +
                      (f" ship-to {ln['_fl']['lam_partnerid']}" if ln.get("_fl") else "") + (f" @ {ln['unitPrice']:,.0f}" if ln.get("unitPrice") else "")
                      + f" (from: {ln['source'][:70]})")
        if len(tos) > 1:
            sites = (self.contact or {}).get("lam_authorizedsites") or ""
            self.note("OK", f"Lines for {len(tos)} ship-tos ({', '.join(sorted(tos))}); buyer authorised for {sites} -> one consolidated order, "
                            f"ship-to kept per line")
        scope = self.sender_scope()
        if scope or not self.shipto:
            return self._base_run()
        urgency = "Machine Down" if intent == "Machine Down" else ("Expedite" if intent == "Expedite" else "Standard")
        # blanket release
        bm = re.search(r"blanket\s+(?:order\s+)?(\d{6,10})", self.text, re.I)
        blanket = None
        if bm:
            b = _q(f"salesorders?$select=salesorderid,lam_sapsoid,lam_customerpo,_lam_case_value&$filter=lam_sapsoid eq '{bm.group(1)}'&$top=1")
            blanket = b[0] if b else None
        resolved = []
        for ln in self.lines:
            pr = _q(f"products?$select={PROD_COLS},lam_stockbyplant,lam_lastorderdate,lam_leadtimedays,lam_cancellable,lam_qualityblock"
                    f"&$filter=productnumber eq '{_s(ln['part'])}'&$top=1")
            if not pr:
                self.note("EXCEPTION", f"{ln['part']}: not a Lam part number", 0.3)
                continue
            p = pr[0]
            if p.get("_lam_supersededby_value"):
                s = dv("GET", f"products({p['_lam_supersededby_value']})?$select={PROD_COLS},lam_stockbyplant,lam_lastorderdate,lam_leadtimedays,"
                              "lam_cancellable,lam_qualityblock")
                self.note("OK", f"{p['productnumber']} superseded -> {s['productnumber']}; approved alternates: {s.get('lam_alternates') or 'none'}")
                ln["superseded"] = p["productnumber"]
                p = s
            resolved.append((ln, p))
        if not resolved:
            return self._base_run()
        ent = self.s4_entitlement(today, urgency)
        # expedite eligibility
        if urgency == "Expedite":
            elig = self.rules.get("EXPEDITE_ELIGIBLE_TIERS", "Premium")
            if ent["tier"] not in elig:
                self.exp_reject = (f"Expedite requested but not covered: {self.acct['name']} is {ent['tier']} tier; EXPEDITE_ELIGIBLE_TIERS = {elig} "
                                   f"(DEFAULT_TERMS_{ent['tier'].upper()}: {self.rules.get('DEFAULT_TERMS_' + ent['tier'].upper(), '')}) -> expedite "
                                   f"REJECTED with reason EXP-NOT-ENTITLED; order proceeds as a standard order")
                self.note("EXCEPTION", self.exp_reject, 0.05)
                urgency = "Standard"
        # machine-down qualification
        md_review = None
        if urgency == "Machine Down":
            st = (self.asset or {}).get("lam_toolstatus")
            if self.asset and st != TOOL_DOWN:
                md_review = (f"Machine down claimed for tool {self.asset['lam_equipmentid']} but the installed base shows status "
                             f"{'Up' if st == 520000000 else st} [{self.rules.get('MACHINE_DOWN_QUALIFIER', '')}] -> not qualifying: "
                             f"urgent review by the Spares escalation lead for an override; order created, held until the decision")
                self.note("EXCEPTION", md_review, 0.1)
            elif self.asset:
                self.note("OK", f"Machine down validated: tool {self.asset['lam_equipmentid']} status Down")
        # credit
        if fv(self.acct, "lam_creditstatus") and self.acct.get("lam_creditstatus") == S4_CREDIT_HOLD:
            self.order_holds.append(("Credit Hold", f"{self.acct['name']} ({self.acct.get('lam_mdmid')}) is on CREDIT HOLD in SAP -> whole order held "
                                                    f"[BLOCKING_RULES: order-level]; hold-release workflow to Credit Management"))
            self.note("EXCEPTION", self.order_holds[-1][1], 0.2)
        else:
            self.note("OK", f"Credit: {self.acct['name']} {fv(self.acct, 'lam_creditstatus') or 'Clear'} (SAP credit check)")
        if blanket:
            bl = _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber,quantity,priceperunit,_productid_value&$filter=_salesorderid_value eq "
                    f"{blanket['salesorderid']}")
            self.blanket_line = next((x for x in bl if x["_productid_value"] == resolved[0][1]["productid"]), None)
            if not self.blanket_line:
                self.note("WARN", f"Blanket {blanket['lam_sapsoid']} has no line for {resolved[0][1]['productnumber']}: processed as a standard order")
                blanket = None
        if ent["hold"]:
            self.order_holds.append(("Entitlement Review", ent["hold"]["text"]))
        if md_review:
            self.order_holds.append(("Priority Override", md_review))
        lines = [self.check_line(i, ln, p, ent, urgency if not md_review else "Standard", today, recv) for i, (ln, p) in enumerate(resolved)]
        return self.s4_place(intent, urgency, lines, ent, blanket, md_review, today)

    # ---- create case + order, post-create work, SAP
    def s4_place(self, intent, urgency, lines, ent, blanket, md_review, today):
        pl = _q(f"pricelevels?$select=pricelevelid&$filter=name eq '{PRICE_LIST}'&$top=1")[0]["pricelevelid"]
        po = getattr(self, "att_po", None)
        if not po:
            m = re.search(r"\b(?:PO|purchase order)\b\s*(?:no\.?|number|#)?\s*[:#|]?\s*(\d{4,10}|[A-Z0-9]{1,4}-\d{3,10})\b", self.text, re.I)
            po = m.group(1) if m else None
        if blanket:
            case = dv("GET", f"incidents({blanket['_lam_case_value']})?$select=incidentid,lam_caseid,ticketnumber,title")
            po = blanket.get("lam_customerpo") or po
            self.note("OK", f"Blanket release against {blanket['lam_sapsoid']} (PO {po}) -> existing case {case['lam_caseid']} updated; no new case "
                            f"[CASE_PER_REQUEST]")
        else:
            title = (f"{'MACHINE DOWN - ' if urgency == 'Machine Down' else ''}Spares order: " +
                     ", ".join(f"{L['p']['productnumber']} x{L['qty']}" for L in lines) + f" to {self.shipto['lam_partnerid']}")
            case = self.new_case(title, "Spares Order", intent, urgency if not md_review else "Machine Down",
                                 self.signature([{"part": L["p"]["productnumber"], "qty": L["qty"]} for L in lines]))
        cid, cno = case["incidentid"], case["lam_caseid"]
        details = []
        for L in lines:
            p = L["p"]
            body = {"lineitemnumber": (L["i"] + 1) * 10, "quantity": L["qty"], "ispriceoverridden": True, "priceperunit": L["price"] or 0,
                    "lam_pricesource": PSRC.get(L["src"]) if L["price"] else None, "lam_entitlementresult": ent["source"][:100],
                    "lam_linestatus": S4_LINE[L["status"]], "lam_commitdate": L["commit"].isoformat() if L.get("commit") else None,
                    "requestdeliveryby": L["ln"].get("need"), "lam_restriction": (L["restriction"] or "")[:100] or None,
                    "lam_shiptoref": (L["shipto"] or {}).get("lam_partnerid"),
                    "productid@odata.bind": f"/products({p['productid']})", "uomid@odata.bind": f"/uoms({p['_defaultuomid_value']})"}
            if ent.get("agr"):
                body["lam_agreement@odata.bind"] = f"/msdyn_agreements({ent['agr']['msdyn_agreementid']})"
            details.append({k: v for k, v in body.items() if v is not None})
            self.note("OK", f"Line {(L['i'] + 1) * 10} {p['productnumber']} x{L['qty']}: {L['status']}; " + "; ".join(L["notes"]) +
                      (f"; strategy: {L['strategy']}" if L.get("strategy") else "") + (f"; commit {L['commit']}" if L.get("commit") else ""))
        so = {"name": f"Spares {'release' if blanket else 'order'} (pending SAP) - case {cno}",
              "lam_ordertype": S4_ORD_BLANKET_RELEASE if blanket else ORD_STANDARD, "lam_orderstatus": ORD_CREATED,
              "lam_channel": CHANNEL_EMAIL, "lam_urgency": URG[urgency if not md_review else "Standard"], "lam_customerpo": po,
              "description": f"{S4SIG}: {self.ref} '{self.subject}'" + (f" [attachment {self.attach_note}]" if self.attach_note else ""),
              "customerid_account@odata.bind": f"/accounts({self.acct['accountid']})", "pricelevelid@odata.bind": f"/pricelevels({pl})",
              "lam_case@odata.bind": f"/incidents({cid})",
              "lam_shipto@odata.bind": f"/msdyn_functionallocations({self.shipto['msdyn_functionallocationid']})",
              "lam_buyer@odata.bind": f"/contacts({self.contact['contactid']})", "order_details": details}
        if blanket:
            so["lam_blanketorder@odata.bind"] = f"/salesorders({blanket['salesorderid']})"
        sid = dv("POST", "salesorders?$select=salesorderid", {k: v for k, v in so.items() if v is not None})["salesorderid"]
        ids = {x["lineitemnumber"]: x["salesorderdetailid"] for x in
               _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber&$filter=_salesorderid_value eq {sid}")}
        dv("PATCH", f"incidents({cid})", {"lam_entitlementapplied": ent["text"][:3990]})
        if getattr(self, "_overlap_hist", None):
            _s4_hist(cid, self._overlap_hist)
            self._overlap_hist = None
        open_tasks = []
        for L in lines:
            lid = ids.get((L["i"] + 1) * 10)
            for act in L["post"]:
                if act[0] == "task":
                    _, ttype, owner, subj, desc, pend = act
                    pend = dict(pend, line=lid, order=sid, case=cno)
                    open_tasks.append(ttype)
                    _s4_task(cid, f"{subj} (case {cno})", ttype, owner, desc, pend, hours=8, priority=2)
                else:
                    _, system, op, req, res, outcome = act
                    audit_log(system, op, {"lam_incident": ("incidents", cid)}, req, res, f"Case {cno}: {outcome}")
            if L.get("sr"):
                self.supply_request(case, L, lid, sid)
                if L["sr"].get("escalate"):
                    open_tasks.append("Spares Escalation")
        for kind, text in self.order_holds:
            pend = {"kind": {"Credit Hold": "credit", "Entitlement Review": "entitlement_link", "Priority Override": "md_override"}[kind],
                    "order": sid, "case": cno}
            owner = {"Credit Hold": "Credit Management (SAP)", "Entitlement Review": "Account team (John Doe)",
                     "Priority Override": "Spares escalation lead"}[kind]
            if kind == "Entitlement Review":
                pend.update({k: v for k, v in self.order_holds_ent().items()})
            if kind == "Priority Override":
                text += "\n\nCases this override would displace (allocation queue for the same parts):\n" + self.displaced(lines, sid)
            if kind == "Credit Hold":
                audit_log("SAP S/4HANA", "CreditCheck", {"lam_incident": ("incidents", cid)},
                          {"soldTo": self.acct.get("lam_mdmid"), "orderValue": sum((L["price"] or 0) * L["qty"] for L in lines)},
                          {"creditStatus": "BLOCKED", "reason": "credit hold on account"}, f"Case {cno}: SAP credit check BLOCKED")
            _s4_task(cid, f"{kind}: case {cno}", kind, owner, text, pend, hours=4, priority=2 if kind != "Priority Override" else 1)
            open_tasks.append(kind)
        if getattr(self, "exp_reject", None):
            tid = _s4_task(cid, f"Expedite rejected: case {cno}", "Expedite Rejected", "Customer Service rep", self.exp_reject,
                           resolved=f"Rejected automatically - reason EXP-NOT-ENTITLED: {self.exp_reject}")
            _s4_draft(cid, self.contact["contactid"], f"RE: {self.subject} (case {cno})",
                      [f"Dear {self.contact['fullname']},", "", f"Thank you for your order (case {cno}).",
                       f"Your entitlement ({ent['tier']} tier) does not include expedited delivery, so we cannot expedite this order "
                       f"(reason EXP-NOT-ENTITLED). It is being processed as a standard order with delivery within {ent['days']} business days.",
                       "Please contact your account manager if you would like to discuss premium service.", "", "Lam Research Spares"],
                      "Expedite rejected")
        if blanket:
            rem = int(self.blanket_line["quantity"]) - sum(L["qty"] for L in lines)
            _s4_hist(cid, f"Release {self.ref[3:]} (PO {po}): " + ", ".join(f"{L['p']['productnumber']} x{L['qty']}" for L in lines) +
                     f" against blanket line {self.blanket_line['lineitemnumber']} - remaining {rem} of {int(self.blanket_line['quantity'])}")
        held_order = bool(self.order_holds)
        if held_order:
            dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["On Hold"]})
            outcome = f"On hold: {', '.join(k for k, _ in self.order_holds)} -> case {cno}; order not released to SAP"
        else:
            sent = _s4_sap_send(cid, sid, urgency, ent)
            outcome = (f"{'Blanket release' if blanket else 'Order'} case {cno}: {sent}" +
                       (f"; open: {', '.join(sorted(set(open_tasks)))}" if open_tasks else "; touchless"))
        _s4_hist(cid, f"{self.ref[3:]}: {outcome}")
        return self.finish(case, intent, outcome, human=None if (held_order or open_tasks) else NO_HUMAN)

    def displaced(self, lines, sid):
        out = []
        for L in lines:
            for d in _q(f"salesorderdetails?$select=quantity,lam_commitdate,_salesorderid_value&$filter=_productid_value eq {L['p']['productid']} "
                        f"and (lam_linestatus eq {S4_LINE['Ordered']} or lam_linestatus eq {S4_LINE['Validated']}) and _salesorderid_value ne {sid}"):
                o = dv("GET", f"salesorders({d['_salesorderid_value']})?$select=lam_sapsoid,name,_lam_case_value,lam_urgency")
                c = dv("GET", f"incidents({o['_lam_case_value']})?$select=lam_caseid,title") if o.get("_lam_case_value") else {}
                out.append(f"- {L['p']['productnumber']} x{int(d['quantity'])}: order {o.get('lam_sapsoid') or o['name']}, case {c.get('lam_caseid', '-')} "
                           f"({URG_NAME.get(o.get('lam_urgency'), 'Standard')}), commit {d.get('lam_commitdate') or '-'} -> moves back if stock runs short")
        return "\n".join(out) or "- none: stock covers all open demand (no case displaced)"

    def supply_request(self, case, L, lid, sid):
        r, p, sr = self.rules, L["p"], L["sr"]
        cid, cno = case["incidentid"], case["lam_caseid"]
        cons = (r.get("SHORTAGE_CONSOLIDATION", "On").lower().startswith("on"))
        ex = _q(f"lam_supplyrequests?$select=lam_supplyrequestid,lam_name,lam_qty,lam_cases,lam_history,lam_supplycommitdate&$filter="
                f"_lam_product_value eq {p['productid']}&$top=1") if cons else []
        line = f"{cno}: {p['productnumber']} x{sr['qty']} need {sr['need']} ({self.acct['name']})"
        if ex:
            x = ex[0]
            srid = x["lam_supplyrequestid"]
            dv("PATCH", f"lam_supplyrequests({srid})", {"lam_qty": int(x.get("lam_qty") or 0) + sr["qty"],
                                                        "lam_cases": ((x.get("lam_cases") or "") + "\n" + line).strip(),
                                                        "lam_history": ((x.get("lam_history") or "") + f"\n{_s4_now()} {cno} linked (shared shortage; "
                                                                                                         f"SHORTAGE_CONSOLIDATION on)").strip()})
            self.note("OK", f"Shared shortage: {cno} linked to existing supply request {x['lam_name']} for {p['productnumber']} "
                            f"(now {int(x.get('lam_qty') or 0) + sr['qty']} units) [SHORTAGE_CONSOLIDATION]")
            first = False
            name = x["lam_name"]
        else:
            name = f"SR-{p['productnumber']}"
            body = {"lam_name": name, "lam_qty": sr["qty"], "lam_needdate": str(sr["need"]), "lam_supplycommitdate": str(sr.get("commit") or ""),
                    "lam_srstatus": sr["status"], "lam_supplier": "(synthetic) Kinaxis supply plan / supplier",
                    "lam_expeditecost": sr.get("cost"), "lam_cases": line,
                    "lam_history": f"{_s4_now()} created by {cno}: {sr['status']}; standard {sr.get('std')}; expedite "
                                   f"{sr['exp'][0] if sr.get('exp') else '-'} @ {sr['exp'][1] if sr.get('exp') else '-'}",
                    f"{nav_of('lam_supplyrequest', 'lam_product')}@odata.bind": f"/products({p['productid']})"}
            srid = dv("POST", "lam_supplyrequests?$select=lam_supplyrequestid", {k: v for k, v in body.items() if v not in (None, "")})["lam_supplyrequestid"]
            first = True
            audit_log("Kinaxis", "SupplyRequest", {"lam_incident": ("incidents", cid)},
                      {"material": p["productnumber"], "qty": sr["qty"], "needDate": str(sr["need"]), "caseId": cno},
                      {"supplyRequest": name, "standardDate": str(sr.get("std")), "expedite": sr.get("exp") and {"date": str(sr["exp"][0]), "cost": sr["exp"][1]},
                       "status": sr["status"]}, f"Case {cno}: supply request {name} - {sr['status']}")
        dv("PATCH", f"incidents({cid})", {f"{nav_of('incident', 'lam_supplyrequest')}@odata.bind": f"/lam_supplyrequests({srid})"})
        _s4_hist(cid, f"Supply request {name}: need {sr['need']}, supply commit {sr.get('commit') or '-'}, status {sr['status']}")
        if sr.get("escalate"):
            if first:
                child = self.new_case(f"Spares escalation: {p['productnumber']} shortage (from {cno})", "Spares Order", "Escalation", "Expedite")
                dv("PATCH", f"incidents({child['incidentid']})", {"parentcaseid@odata.bind": f"/incidents({cid})",
                                                                  "lam_escalation": "Spares escalations specialist",
                                                                  f"{nav_of('incident', 'lam_supplyrequest')}@odata.bind": f"/lam_supplyrequests({srid})"})
                _s4_task(child["incidentid"], f"Spares escalation: {p['productnumber']} short for {cno}", "Spares Escalation",
                         "Spares escalations specialist", sr["escalate"] + "\nOptions: (A) pay expedite " +
                         (f"{sr['exp'][1]:,.0f} USD for {sr['exp'][0]}" if sr.get("exp") else "n/a") + f"; (B) keep back-order at {sr.get('std')}.",
                         {"kind": "escalation", "sr": srid, "case": cno, "child": child["lam_caseid"], "line": lid, "order": sid,
                          "expDate": str(sr["exp"][0]) if sr.get("exp") else None, "cost": sr["exp"][1] if sr.get("exp") else None},
                         hours=4, priority=1)
                _s4_hist(cid, f"Escalated to the spares escalations specialist: child case {child['lam_caseid']}")
                self.note("ACTION", f"Child case {child['lam_caseid']} opened for the spares escalations specialist (parent {cno})")
            else:
                _s4_task(cid, f"Supply shortage: {p['productnumber']} (shared, case {cno})", "Supply Shortage", "Spares supply planner",
                         f"{cno} is short {sr['qty']} x {p['productnumber']}; linked to the shared supply request {name}, which is already with the "
                         f"spares escalations specialist. Back-order at {sr.get('std')}.", hours=8, priority=2)


def _s4_sap_send(cid, sid, urgency=None, ent=None):
    """Send the releasable lines of an S4 order to SAP (create, or change when the SAP order exists)."""
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,lam_urgency,lam_entitlementapplied")
    so = dv("GET", f"salesorders({sid})?$select=salesorderid,lam_sapsoid,lam_customerpo,_lam_shipto_value,_customerid_value,_lam_buyer_value,lam_urgency")
    a = dv("GET", f"accounts({so['_customerid_value']})?$select=lam_sapsoldto,lam_mdmid")
    ship = dv("GET", f"msdyn_functionallocations({so['_lam_shipto_value']})?$select=lam_partnerid")
    lines = _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber,quantity,priceperunit,lam_commitdate,lam_linestatus,lam_shiptoref,"
               f"_productid_value&$filter=_salesorderid_value eq {sid}&$orderby=lineitemnumber")
    items, ids, held = [], [], []
    for ln in lines:
        if ln.get("lam_linestatus") != S4_LINE["Validated"]:
            if ln.get("lam_linestatus") in (S4_LINE["Exception"], S4_LINE["New"]):
                held.append(ln["lineitemnumber"])
            continue
        p = dv("GET", f"products({ln['_productid_value']})?$select=productnumber,lam_plants")
        items.append({"item": ln["lineitemnumber"], "material": p["productnumber"], "qty": int(ln["quantity"]), "netPrice": ln["priceperunit"],
                      "commitDate": ln.get("lam_commitdate"), "plants": p.get("lam_plants") or "4100", "shipTo": ln.get("lam_shiptoref") or ship.get("lam_partnerid")})
        ids.append(ln["salesorderdetailid"])
    if not items:
        return "no releasable lines (" + (f"held: {', '.join(map(str, held))}" if held else "nothing to send") + ")"
    urg = urgency or URG_NAME.get(so.get("lam_urgency"), "Standard")
    req = {"caseId": c["lam_caseid"], "orderType": "ZSPR spares", "soldTo": a.get("lam_sapsoldto") or a.get("lam_mdmid"),
           "shipTo": ship.get("lam_partnerid"), "poNumber": so.get("lam_customerpo"), "urgency": urg,
           "priority": {"Machine Down": "01 Machine down", "Expedite": "02 Expedite"}.get(urg, "03 Standard"),
           "serviceLevel": (c.get("lam_entitlementapplied") or "")[:200], "items": items,
           "_d365": {"orderId": sid, "lineIds": ids, "buyerId": so.get("_lam_buyer_value"), "shipToId": so["_lam_shipto_value"]}}
    if so.get("lam_sapsoid"):
        sono = so["lam_sapsoid"]
        text = []
        for it, lid in zip(items, ids):
            d = it["commitDate"] or str(_s4_bd_add(dt.date.today(), 3, _s4_holidays(_s4_rules())))
            dv("PATCH", f"salesorderdetails({lid})", {"lam_linestatus": S4_LINE["Ordered"], "lam_commitdate": d})
            dv("POST", "lam_shipments", {"lam_name": f"{sono}-{it['item']}-1", "lam_fromlocation": PLANTS["4100"],
                                         "lam_shipdate": str(max(dt.date.today(), _d(d) - dt.timedelta(days=1))), "lam_deliverydate": d,
                                         "lam_shipmentstatus": SHIP_PLANNED, "lam_salesorder@odata.bind": f"/salesorders({sid})",
                                         "lam_case@odata.bind": f"/incidents({cid})", "lam_shipto@odata.bind": f"/msdyn_functionallocations({so['_lam_shipto_value']})"})
            text.append(f"{it['material']} x{it['qty']} delivery {d}")
        audit_log("SAP S/4HANA", "ChangeSparesOrder", {"lam_incident": ("incidents", cid)}, req, {"SalesOrder": sono, "addedItems": [i["item"] for i in items]},
                  f"Case {c['lam_caseid']}: SAP order {sono} changed - added " + "; ".join(text))
        out = f"SAP order {sono} changed: added " + "; ".join(text)
    else:
        code, res = mock_sap_createsparesorder(req, {})
        out = apply_sap_createsparesorder({"_lam_incident_value": cid}, req, res)
        sono = res["SalesOrder"]
        audit_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", cid)}, req, res, out)
        for e in _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and lam_expectedclassification eq '{SPARES_SIG}: Acknowledgment'"):
            dv("PATCH", f"emails({e['activityid']})", {"lam_expectedclassification": f"{S4SIG}: Acknowledgment"})
        # per-line ship-to on the shipments (multi ship-to orders)
        for it in items:
            if it["shipTo"] != ship.get("lam_partnerid"):
                fl = _fl(f"lam_partnerid eq '{_s(it['shipTo'])}'")
                for s in _q(f"lam_shipments?$select=lam_shipmentid&$filter=startswith(lam_name,'{sono}-{it['item']}-')"):
                    dv("PATCH", f"lam_shipments({s['lam_shipmentid']})", {"lam_shipto@odata.bind": f"/msdyn_functionallocations({fl['msdyn_functionallocationid']})"})
                out += f" Line {it['item']} ships to {it['shipTo']}."
    if held:
        dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["On Hold"]})
    _s4_hist(cid, f"SAP: {out[:300]}" + (f" (held lines: {', '.join(map(str, held))})" if held else ""))
    return out[:300] + (f" (lines {', '.join(map(str, held))} held)" if held else "")


# ---- change / cancellation on existing orders (4.4 exceptions)
def _s4_change(self, intent):
    m = re.search(r"order\s*(?:no\.?|number|#)?\s*(\d{6,10})", self.text, re.I)
    so = _q(f"salesorders?$select=salesorderid,name,lam_sapsoid,lam_urgency,_lam_case_value,_lam_shipto_value&$filter=lam_sapsoid eq '{m.group(1)}'&$top=1") if m else []
    if not so:
        return self._base_run()
    so = so[0]
    lno = int((re.search(r"line\s*(\d+)", self.text, re.I) or re.match("(10)", "10")).group(1))
    ln = _q(f"salesorderdetails?$select=salesorderdetailid,quantity,priceperunit,lam_commitdate,lam_linestatus,_productid_value&$filter="
            f"_salesorderid_value eq {so['salesorderid']} and lineitemnumber eq {lno}")[0]
    prod = dv("GET", f"products({ln['_productid_value']})?$select=productnumber,name,lam_cancellable")
    case = dv("GET", f"incidents({so['_lam_case_value']})?$select=incidentid,lam_caseid,ticketnumber,title,_primarycontactid_value")
    cid, cno = case["incidentid"], case["lam_caseid"]
    self.note("OK", f"{intent} for order {so['lam_sapsoid']} line {lno} ({prod['productnumber']} {prod['name']}) -> existing case {cno} "
                    f"('{case['title']}'), same thread, no new case")
    st = ln.get("lam_linestatus")
    shipped = st in (S4_LINE["Shipped"], S4_LINE["Delivered"])
    shp = _q(f"lam_shipments?$select=lam_name,lam_carrier,lam_tracking,lam_shipmentstatus&$filter=_lam_salesorder_value eq {so['salesorderid']}&$top=1")
    ship_txt = f"shipment {shp[0]['lam_name']} ({shp[0].get('lam_carrier')} {shp[0].get('lam_tracking')})" if shp else "shipment"
    rule = self.rules.get("CANCEL_RULE", "")
    who = (self.contact or {}).get("contactid")
    det = "Spares Change Agent"
    if intent == "Cancellation":
        if shipped:
            rma = f"RMA-{6100000 + stable_num(so['lam_sapsoid'], lno, digits=5)}"
            txt = (f"Cancellation requested after the material shipped ({ship_txt}) [CANCEL_RULE: {rule}] -> exception: cannot cancel; "
                   f"return request {rma} created in SAP and linked to case {cno}")
            self.note("EXCEPTION", txt, 0.1)
            _s4_task(cid, f"Cancellation after shipment: order {so['lam_sapsoid']}/{lno}", "Cancellation", "Customer Service rep", txt,
                     detected=det, priority=2)
            audit_log("SAP S/4HANA", "CreateReturn", {"lam_incident": ("incidents", cid)},
                      {"salesOrder": so["lam_sapsoid"], "item": lno, "material": prod["productnumber"], "qty": int(ln["quantity"]), "reason": "Customer cancellation after shipment"},
                      {"ReturnOrder": rma, "status": "OPEN", "returnTo": "Lam APAC spares hub, plant 4100"}, f"Case {cno}: return {rma} created")
            _s4_task(cid, f"Return request {rma} for order {so['lam_sapsoid']}", "Return Request", "Returns coordinator",
                     f"Return {rma} for {prod['productnumber']} x{int(ln['quantity'])}: collect from the customer, credit on receipt.",
                     detected=det, resolved=f"Return request {rma} created in SAP and linked to case {cno}")
            dv("PATCH", f"incidents({cid})", {"lam_escalation": f"Return {rma} (cancellation after shipment)"})
            _s4_hist(cid, f"{self.ref[3:]}: cancellation after shipment -> return {rma} linked")
            _s4_draft(cid, who, f"RE: {self.subject} (case {cno})",
                      [f"Dear {self.contact['fullname']},", "", f"Order {so['lam_sapsoid']} has already shipped ({ship_txt}), so it can no longer be cancelled.",
                       f"We have opened return {rma} for you; you will receive the collection details separately and a credit once the part is received.",
                       "", "Lam Research Spares"], "Cancellation exception")
            out = f"Cancellation exception (shipped): return {rma} linked to case {cno}"
        elif prod.get("lam_cancellable") is False:
            txt = (f"{prod['productnumber']} {prod['name']} cannot be cancelled (non-cancellable part) [CANCEL_RULE: {rule}] -> exception "
                   f"routed to the customer service rep; line stays on order")
            self.note("EXCEPTION", txt, 0.1)
            _s4_task(cid, f"Non-cancellable line: order {so['lam_sapsoid']}/{lno}", "Cancellation", "Customer Service rep", txt,
                     {"kind": "noncancel", "case": cno}, detected=det, priority=2)
            _s4_hist(cid, f"{self.ref[3:]}: cancellation of non-cancellable {prod['productnumber']} -> exception")
            out = f"Cancellation exception (non-cancellable part) on case {cno}"
        else:
            dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_linestatus": S4_LINE["Rejected"]})
            audit_log("SAP S/4HANA", "ChangeOrder", {"lam_incident": ("incidents", cid)}, {"salesOrder": so["lam_sapsoid"], "item": lno, "action": "reject"},
                      {"status": "OK"}, f"Case {cno}: line {lno} cancelled")
            out = f"Line {lno} cancelled on case {cno}"
    else:
        if shipped:
            txt = (f"Change requested after the material shipped ({ship_txt}) -> exception: the order cannot be changed; CSR contacts the "
                   f"customer (new order or return)")
            self.note("EXCEPTION", txt, 0.1)
            _s4_task(cid, f"Change after shipment: order {so['lam_sapsoid']}/{lno}", "Order Change", "Customer Service rep", txt,
                     detected=det, priority=2)
            _s4_hist(cid, f"{self.ref[3:]}: change after shipment -> exception")
            out = f"Change exception (shipped) on case {cno}"
        else:
            need = self.need_date() or (DATE_RE.search(self.body).group(1) if DATE_RE.search(self.body) else None)
            fees = self.rules.get("CHANGE_FEES", "")
            fm = re.search(r"([\d,]+)\s*USD", fees)
            fee = float(fm.group(1).replace(",", "")) if fm and need else 0
            old = ln.get("lam_commitdate")
            assess = {"price": f"unchanged ({float(ln['priceperunit']):,.0f} per unit)",
                      "delivery": f"commit {old} -> requested {need}",
                      "serviceLevel": "earlier than the entitled date: needs premium freight",
                      "fees": f"premium freight {fee:,.0f} USD [CHANGE_FEES]" if fee else "none",
                      "credit": "within limit (Clear)"}
            txt = ("Change assessment: " + "; ".join(f"{k}: {v}" for k, v in assess.items()) +
                   (" -> NOT eligible for automatic change (fee) -> CSR approval" if fee else " -> eligible, applied automatically"))
            self.note("EXCEPTION" if fee else "OK", txt, 0.05)
            agent_action(f"Change assessment: {self.ref} order {so['lam_sapsoid']}/{lno}", AGENT_SPARES, {"email": self.ref[3:], "order": so["lam_sapsoid"],
                         "line": lno, "request": self.body[:600]}, txt, 0.9, case_id=cid, human=None, ref=self.ref)
            if fee:
                _s4_task(cid, f"Fee approval: earlier delivery order {so['lam_sapsoid']}/{lno} ({fee:,.0f} USD)", "Fee Approval", "Customer Service rep",
                         txt, {"kind": "fee", "line": ln["salesorderdetailid"], "newDate": need, "oldDate": old, "fee": fee, "case": cno,
                               "order": so["lam_sapsoid"]}, detected=det, priority=2)
                out = f"Change needs approval (fee {fee:,.0f} USD) on case {cno}"
            else:
                out = f"Change applied on case {cno}"
            _s4_hist(cid, f"{self.ref[3:]}: {out}")
    return self.finish(case, intent, out, human=None)


S4Email.s4_change = _s4_change


# entitlement-link details for the account-team task
def _s4_holds_ent(self):
    h = next((t for k, t in self.order_holds if k == "Entitlement Review"), None)
    return getattr(self, "_s4_ent_hold", {}) if h else {}


S4Email.order_holds_ent = _s4_holds_ent
_s4_prev_s4ent = S4Email.s4_entitlement


def _s4_ent_wrap(self, today, urgency):
    ent = _s4_prev_s4ent(self, today, urgency)
    if ent.get("hold"):
        self._s4_ent_hold = {k: v for k, v in ent["hold"].items() if k != "text"}
    return ent


S4Email.s4_entitlement = _s4_ent_wrap


# ------------------------------------------------------------------ handlers
def _s4_emails(refs):
    out = []
    for e in _q("emails?$select=activityid,lam_expectedclassification,statecode&$filter=directioncode eq false and "
                "startswith(lam_expectedclassification,'EM-')&$orderby=createdon asc"):
        m = re.match(r"(EM-\d+)", e.get("lam_expectedclassification") or "")
        if m and (m.group(1) in refs if refs else int(m.group(1)[3:]) >= 11):
            out.append((m.group(1), e["activityid"], e["statecode"]))
    return sorted(out, key=lambda x: refs.index(x[0]) if refs and x[0] in refs else int(x[0][3:]))


def spares_s4run(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    refs = [r.strip().upper() for r in req.get("refs") or []]
    rows = _s4_emails(refs)
    results = []
    with _spares_lock:
        for ref, eid, st in rows:
            if st != 0:
                results.append({"email": ref, "outcome": "already processed"})
                continue
            try:
                results.append(S4Email(eid).run())
            except Exception as e:  # noqa: BLE001
                logging.exception("s4 email %s", ref)
                results.append({"email": ref, "outcome": f"failed: {e}"[:300]})
            finally:
                S4_TL.prices = {}
    rules = _s4_rules()
    _done(log_id, f"S4 intake ({rules.get('DATA_PACK', '')}): {len(results)} email(s). " +
          " | ".join(f"{r['email'].replace('S4 ', '')}: {r['outcome']}" for r in results), {"results": results, "dataPack": rules.get("DATA_PACK")})


# ---- task decisions
def _s4_pending(t):
    m = re.search(re.escape(S4PEND) + r"(\{.*\})", t.get("description") or "", re.S)
    return json.loads(m.group(1)) if m else {}


def _s4_task_case(t):
    cid = t.get("_regardingobjectid_value")
    return cid, dv("GET", f"incidents({cid})?$select=incidentid,lam_caseid,_primarycontactid_value,lam_urgency,statuscode")


def _s4_order_of(cid):
    so = _q(f"salesorders?$select=salesorderid,lam_sapsoid,lam_urgency&$filter=_lam_case_value eq {cid} and startswith(description,'{S4SIG}')"
            "&$orderby=createdon desc&$top=1")
    return so[0] if so else None


def _s4_release_if_clear(cid, urgency=None):
    open_holds = [x for x in _q(f"tasks?$select=activityid,description&$filter=_regardingobjectid_value eq {cid} and statecode eq 0 and "
                                f"(lam_exceptiontype eq {S4_TASK['Credit Hold']} or lam_exceptiontype eq {S4_TASK['Entitlement Review']} or "
                                f"lam_exceptiontype eq {S4_TASK['Priority Override']})") if x["activityid"] != _S4_DECIDING.get("id")]
    if open_holds:
        return f"order still held by {len(open_holds)} open hold task(s)"
    so = _s4_order_of(cid)
    if not so:
        return "no S4 order on the case"
    return _s4_sap_send(cid, so["salesorderid"], urgency)


_S4_DECIDING = {}


def _s4_inbox_release(cid, cno):
    so = _q(f"salesorders?$select=salesorderid&$filter=_lam_case_value eq {cid} and startswith(description,'{SPARES_SIG}:')&$orderby=createdon desc&$top=1")
    if not so:
        return "no spares order on the case"
    left = _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {so[0]['salesorderid']} and lam_linestatus eq {S4_LINE['Exception']}")
    if left:
        return f"{len(left)} line(s) still have an open exception"
    dv("PATCH", f"incidents({cid})", {"statuscode": CASE_STATUS["In Progress"]})
    new_log("SAP S/4HANA", "CreateSparesOrder", {"lam_incident": ("incidents", cid)}, state=f"Case {cno}: successor approved, creating the SAP spares order.")
    return "SAP S/4HANA order creation queued"


def _s4_decide(t, approve, note):
    _S4_DECIDING["id"] = t["activityid"]
    pend = _s4_pending(t)
    kind = pend.get("kind")
    cid, case = _s4_task_case(t)
    cno = case["lam_caseid"]
    who = case.get("_primarycontactid_value")
    today = dt.date.today()
    rules = _s4_rules()
    res = ""
    if kind == "credit":
        if approve:
            so = _s4_order_of(cid)
            acct = dv("GET", f"salesorders({so['salesorderid']})?$select=_customerid_value")["_customerid_value"]
            dv("PATCH", f"accounts({acct})", {"lam_creditstatus": 520000000})
            audit_log("SAP S/4HANA", "CreditRelease", {"lam_incident": ("incidents", cid)}, {"case": cno, "decision": "release"},
                      {"creditStatus": "RELEASED", "releasedBy": "Credit Management"}, f"Case {cno}: credit hold released in SAP")
            res = "Credit hold released in SAP -> " + _s4_release_if_clear(cid)
        else:
            res = "Credit hold kept: order stays on hold; customer asked to settle the open balance"
    elif kind == "entitlement_link":
        if approve:
            nav = nav_of("msdyn_customerasset", "lam_agreement")
            dv("PATCH", f"msdyn_customerassets({pend['asset']})", {f"{nav}@odata.bind": f"/msdyn_agreements({pend['agreement']})"})
            g = dv("GET", f"msdyn_agreements({pend['agreement']})?$select={AGR_COLS}")
            days, sl = _s4_sl_days(g, 3)
            so = _s4_order_of(cid)
            ent = f"Service contract {g['lam_contractnumber']} ({sl}) - link confirmed by the account team: delivery within {days} business day(s); priority 2; billing contract"
            for ln in _q(f"salesorderdetails?$select=salesorderdetailid,lam_commitdate&$filter=_salesorderid_value eq {so['salesorderid']}"):
                dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_entitlementresult": f"Contract {g['lam_contractnumber']}",
                                                                              "lam_agreement@odata.bind": f"/msdyn_agreements({g['msdyn_agreementid']})"})
            dv("PATCH", f"incidents({cid})", {"lam_entitlementapplied": ent})
            audit_log("Icertis", "EntitlementLink", {"lam_incident": ("incidents", cid)}, {"equipment": pend.get("equipment"), "contract": g["lam_contractnumber"]},
                      {"status": "LINKED"}, f"Case {cno}: tool {pend.get('equipment')} linked to contract {g['lam_contractnumber']}")
            res = f"Tool {pend.get('equipment')} linked to contract {g['lam_contractnumber']}; entitlement resolved ({ent}) -> " + _s4_release_if_clear(cid)
        else:
            res = "Link rejected: default terms apply -> " + _s4_release_if_clear(cid)
    elif kind == "md_override":
        so = _s4_order_of(cid)
        if approve:
            hol = _s4_holidays(rules)
            nd = _s4_bd_add(today, 1, hol)
            dv("PATCH", f"salesorders({so['salesorderid']})", {"lam_urgency": URG["Machine Down"]})
            dv("PATCH", f"incidents({cid})", {"lam_urgency": URG["Machine Down"], "prioritycode": 1})
            for ln in _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {so['salesorderid']} and lam_linestatus eq {S4_LINE['Validated']}"):
                dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_commitdate": nd.isoformat()})
            res = f"Override APPROVED: machine-down priority, next-day delivery {nd}; displaced cases reviewed -> " + _s4_release_if_clear(cid, "Machine Down")
        else:
            dv("PATCH", f"incidents({cid})", {"lam_urgency": URG["Standard"], "prioritycode": 2})
            res = "Override REJECTED: processed at entitled (standard) priority -> " + _s4_release_if_clear(cid, "Standard")
    elif kind == "supersede":
        if approve:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Validated"],
                                                               "lam_restriction": f"Successor {pend['toNo']} approved (replaces {pend['from']})",
                                                               "lam_commitdate": _s4_bd_add(today, 3, _s4_holidays(rules)).isoformat()})
            res = f"Successor {pend['toNo']} approved in place of {pend['from']} -> " + (_s4_inbox_release(cid, cno) if pend.get("inbox") else _s4_release_if_clear(cid))
        else:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Rejected"]})
            res = f"Successor {pend['toNo']} rejected; line not ordered, customer told {pend['from']} is discontinued (alternates: {pend.get('alternates')})"
    elif kind == "fru":
        if approve and pend.get("fru"):
            fru = dv("GET", f"products({pend['fru']})?$select=productid,productnumber,price,_defaultuomid_value")
            dv("PATCH", f"salesorderdetails({pend['line']})", {"productid@odata.bind": f"/products({fru['productid']})",
                                                               "priceperunit": float(fru.get("price") or 0), "lam_linestatus": S4_LINE["Validated"],
                                                               "lam_restriction": f"FRU {fru['productnumber']} accepted",
                                                               "lam_commitdate": _s4_bd_add(today, 3, _s4_holidays(rules)).isoformat()})
            res = f"FRU {fru['productnumber']} accepted for the line -> " + _s4_release_if_clear(cid)
        else:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Rejected"]})
            res = "Line rejected (not a spare); customer told"
    elif kind == "extend":
        if approve:
            p = dv("GET", f"products({pend['productId']})?$select=lam_plants,productnumber")
            plants = ";".join(sorted(set((p.get("lam_plants") or "").split(";") + [pend["plant"]]) - {""}))
            dv("PATCH", f"products({pend['productId']})", {"lam_plants": plants})
            audit_log("Informatica MDM", "ExtendMaterial", {"lam_incident": ("incidents", cid)}, {"material": p["productnumber"], "plant": pend["plant"]},
                      {"status": "EXTENDED", "plants": plants, "syncedTo": "SAP S/4HANA material master"},
                      f"Case {cno}: {p['productnumber']} extended to plant {pend['plant']} (MDM -> SAP)")
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Validated"], "lam_restriction": f"Extended to plant {pend['plant']}",
                                                               "lam_commitdate": _s4_bd_add(today, 3, _s4_holidays(rules)).isoformat()})
            res = f"{p['productnumber']} extended to plant {pend['plant']} in MDM (lasting master-data fix) -> processing resumed -> " + _s4_release_if_clear(cid)
        else:
            res = "Extension declined; line stays held"
    elif kind == "trade":
        if approve:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Validated"], "lam_restriction": "Trade: licence obtained (synthetic) - cleared"})
            audit_log("ComplianceQuest", "TradeScreen", {"lam_incident": ("incidents", cid)}, {"material": pend.get("part"), "decision": "clear"},
                      {"result": "CLEARED"}, f"Case {cno}: trade screen cleared {pend.get('part')}")
            res = "Trade Compliance cleared the line -> " + _s4_release_if_clear(cid)
        else:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Rejected"], "lam_restriction": "Trade: not permitted - line rejected"})
            res = "Trade Compliance rejected the line; customer told; the rest of the order continues"
    elif kind == "supplier":
        q = re.search(r"(\d+) @ (\d+)", pend.get("quote") or "")
        if approve and q:
            hol = _s4_holidays(rules)
            commit = today + dt.timedelta(days=int(q.group(1)) + int(pend.get("transit") or 1))
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_linestatus": S4_LINE["Validated"], "lam_commitdate": commit.isoformat(),
                                                               "lam_restriction": f"Supplier verified: {q.group(1)} days, cost {int(q.group(2)):,} USD"})
            res = (f"Supplier verified lead time {q.group(1)} days and cost {int(q.group(2)):,} USD -> commit {commit} (not the stored lead time) -> "
                   + _s4_release_if_clear(cid))
            res += "; " + _s4_notify(cid, who, "commit change", f"Commit date for your order (case {cno})",
                                     [f"Your order line {pend.get('part')} now has a confirmed delivery date of {commit}."], "Commit change")
        else:
            res = "Supplier quote not accepted; line stays pending"
    elif kind == "escalation":
        child = _s4_case(pend.get("child")) if pend.get("child") else None
        sr = dv("GET", f"lam_supplyrequests({pend['sr']})?$select=lam_name,lam_cases,lam_history,lam_supplycommitdate")
        if approve and pend.get("expDate"):
            nd = pend["expDate"]
            dv("PATCH", f"lam_supplyrequests({pend['sr']})", {"lam_supplycommitdate": nd, "lam_srstatus": "Expedite approved (specialist)",
                                                             "lam_expeditecost": pend.get("cost"),
                                                             "lam_history": (sr.get("lam_history") or "") + f"\n{_s4_now()} specialist approved expedite {pend.get('cost'):,.0f} USD -> {nd}"})
            for c in re.findall(r"^(SP-\d+):", sr.get("lam_cases") or "", re.M):
                cc = _s4_case(c)
                if not cc:
                    continue
                so = _s4_order_of(cc["incidentid"])
                for ln in _q(f"salesorderdetails?$select=salesorderdetailid,_productid_value&$filter=_salesorderid_value eq {so['salesorderid']}"):
                    dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_commitdate": nd})
                dv("PATCH", f"incidents({cc['incidentid']})", {"lam_commitdate": nd})
                _s4_hist(cc["incidentid"], f"Spares escalation decision (child {pend.get('child')}): expedite approved -> commit revised to {nd}")
                _s4_notify(cc["incidentid"], cc.get("_primarycontactid_value"), "commit change", f"Revised delivery date (case {c})",
                           [f"Good news: we have expedited supply for your order. Your revised delivery date is {nd}."], "Commit change")
            res = f"Specialist decision: pay expedite {pend.get('cost'):,.0f} USD -> supply {nd}; commitments revised on {sr.get('lam_cases', '').count(chr(10)) + 1} case(s); customers told per preferences"
        else:
            res = f"Specialist decision: keep back-order at {sr.get('lam_supplycommitdate')}; customers told"
        if child:
            dv("PATCH", f"incidents({child['incidentid']})", {"lam_closurecriteria": f"Escalation decided: {res[:300]}"})
            _s4_close_case(child["incidentid"], f"Escalation decided: {res[:180]}")
    elif kind == "fee":
        if approve:
            dv("PATCH", f"salesorderdetails({pend['line']})", {"lam_commitdate": pend["newDate"]})
            audit_log("SAP S/4HANA", "ChangeOrder", {"lam_incident": ("incidents", cid)},
                      {"salesOrder": pend.get("order"), "item": 10, "newDeliveryDate": pend["newDate"], "surcharge": pend["fee"]},
                      {"status": "CHANGED", "revalidation": "price OK, credit OK, entitlement OK, stock OK (premium freight)"},
                      f"Case {cno}: change applied, commit {pend['oldDate']} -> {pend['newDate']}, fee {pend['fee']:,.0f} USD; line revalidated")
            dv("PATCH", f"incidents({cid})", {"lam_commitdate": pend["newDate"]})
            _s4_draft(cid, who, f"Change confirmed - order {pend.get('order')} (case {cno})",
                      ["Dear customer,", "", f"Your change is confirmed: order {pend.get('order')} line 10 will now be delivered by {pend['newDate']} "
                       f"(previously {pend['oldDate']}).", f"Premium freight of {pend['fee']:,.0f} USD applies as agreed; all other terms are unchanged.",
                       "", "Lam Research Spares"], "Change confirmation")
            res = f"Fee approved: commit {pend['oldDate']} -> {pend['newDate']}; SAP changed; line revalidated; confirmation drafted"
        else:
            res = "Fee/concession rejected: change not applied; customer told the original commit stands"
    elif kind == "quality":
        if approve:
            res = _s4_apply_quality(pend, cid)
        else:
            res = "Disposition rejected: nothing blocked"
    elif kind == "slip":
        if approve:
            res = _s4_notify(cid, who, "commit change", f"Revised delivery date (case {cno})",
                             [f"Our supplier has moved the supply date. Your revised delivery date is {pend.get('newDate')} (previously {pend.get('oldDate')}).",
                              "We are monitoring the supply and will tell you of any further change."], "Commit change")
        else:
            res = "CSR held the update (customer not told yet)"
    elif kind == "price_discrepancy":
        res = f"Reconciled: contract price {pend.get('price'):,.0f} stands (PO said {pend.get('poPrice'):,.0f}); customer asked to correct the PO" if approve else "PO price accepted as a concession"
    elif kind == "noncancel":
        res = "Customer told the part cannot be cancelled; order unchanged" if approve else "Cancellation exception: concession requested"
    else:
        res = "Decision recorded"
    resolution = f"{'APPROVED' if approve else 'REJECTED'} by {note or 'reviewer'} {_s4_now()} UTC: {res}"
    _s4_close_task(t["activityid"], resolution)
    agent_action(f"Decision: {t.get('subject', '')[:60]}", AGENT_EXCEPTION, {"task": t.get("subject"), "pending": pend, "approve": approve},
                 resolution, 0.99, case_id=cid, human=520000001 if approve else 520000002, ref=f"S4 {cno}")
    _s4_hist(cid, f"Decision on '{t.get('subject', '')[:80]}': {res[:300]}")
    return f"{cno}: {res}"


def _s4_apply_quality(pend, cid):
    part = pend["part"]
    p = _q(f"products?$select=productid&$filter=productnumber eq '{_s(part)}'")[0]
    dv("PATCH", f"products({p['productid']})", {"lam_qualityblock": pend.get("qn")})
    told, n = [], 0
    for ln in pend.get("lines") or []:
        dv("PATCH", f"salesorderdetails({ln['line']})", {"lam_linestatus": S4_LINE["Exception"], "lam_restriction": f"Quality block {pend.get('qn')}"})
        n += 1
        if ln.get("case"):
            cc = _s4_case(ln["case"])
            if cc:
                _s4_hist(cc["incidentid"], f"Quality block {pend.get('qn')} applied to {part} line (governed rule)")
                told.append(_s4_notify(cc["incidentid"], cc.get("_primarycontactid_value"), "delay", f"Hold on your order line {part} (case {ln['case']})",
                                       [f"A confirmed quality issue ({pend.get('qn')}) affects part {part}. We have held your order line until a "
                                        "replacement lot is released and will confirm a new delivery date."], "Quality hold"))
    return f"Quality block {pend.get('qn')} applied to {n} open line(s) and returns of {part}; " + " | ".join(told)


def _s4_close_case(cid, text):
    try:
        dv("POST", "CloseIncident", {"IncidentResolution": {"subject": text[:200], "incidentid@odata.bind": f"/incidents({cid})"}, "Status": 5})
    except Exception as e:  # noqa: BLE001
        logging.warning("s4 close %s: %s", cid, e)


def _s4_carrier(shipment, event, days=2):
    s = _q(f"lam_shipments?$select=lam_shipmentid,lam_name,lam_carrier,lam_tracking,lam_deliverydate,lam_shipdate,_lam_salesorder_value,_lam_case_value"
           f"&$filter=lam_name eq '{_s(shipment)}'&$top=1")[0]
    so = dv("GET", f"salesorders({s['_lam_salesorder_value']})?$select=lam_sapsoid,_lam_case_value,_lam_buyer_value")
    cid = s.get("_lam_case_value") or so.get("_lam_case_value")
    case = dv("GET", f"incidents({cid})?$select=lam_caseid,_primarycontactid_value")
    cno, who = case["lam_caseid"], case.get("_primarycontactid_value") or so.get("_lam_buyer_value")
    trk = f"{s.get('lam_carrier') or 'UPS'} {s.get('lam_tracking') or ''}".strip()
    if event == "intransit":
        dv("PATCH", f"lam_shipments({s['lam_shipmentid']})", {"lam_shipmentstatus": S4_SHIP["In Transit"]})
        txt = f"Carrier event: shipment {s['lam_name']} in transit ({trk}), ETA {s.get('lam_deliverydate')}"
        note = _s4_notify(cid, who, "shipped", f"Shipment {s['lam_name']} is on its way (case {cno})",
                          [f"Shipment {s['lam_name']} for order {so.get('lam_sapsoid')} is in transit with {trk}.", f"Expected delivery: {s.get('lam_deliverydate')}."], "Shipped")
    elif event == "delay":
        old = s.get("lam_deliverydate")
        new = (_d(old) + dt.timedelta(days=days)).isoformat()
        dv("PATCH", f"lam_shipments({s['lam_shipmentid']})", {"lam_shipmentstatus": S4_SHIP["Delayed"], "lam_deliverydate": new})
        dv("PATCH", f"incidents({cid})", {"lam_commitdate": new})
        facts = {"case": cno, "shipment": s["lam_name"], "carrier": trk, "oldDelivery": old, "newDelivery": new, "delayDays": days}
        opts = [{"option": "Inform the customer of the revised date", "detail": "carrier delay, no recovery possible in transit"},
                {"option": "Re-ship from another plant", "detail": "only if the revised date breaks the entitlement"}]
        rec, upd, path, xres = resolve_exception("Transit Delay", facts, opts, "Inform the customer of the revised date", allow_update=True)
        txt = f"Carrier event: shipment {s['lam_name']} DELAYED {days} day(s) ({trk}): delivery {old} -> {new}; routed to case {cno}"
        _s4_task(cid, f"Transit delay: shipment {s['lam_name']} (case {cno})", "Transit Delay", "Customer Service rep",
                 txt + f"\n\nRecommended next step (Exception Resolution agent, {path}): {rec}", detected="Carrier Monitor",
                 resolved=f"Revised commitment {new} communicated per the customer's preferences")
        lines = ([*upd["paragraphs"]] if upd else [f"Shipment {s['lam_name']} ({trk}) for order {so.get('lam_sapsoid')} has been delayed in transit by the carrier.",
                                                    f"The revised delivery date is {new} (previously {old}). We are tracking it and will confirm delivery."])
        note = _s4_notify(cid, who, "delay", f"Delivery update - shipment {s['lam_name']} (case {cno})", lines, "Transit delay")
        agent_action(f"Exception Resolution: transit delay {s['lam_name']} (case {cno})", AGENT_EXCEPTION, facts, rec, 0.9, case_id=cid,
                     human=None, ref=f"S4 {cno}", **ai_audit(path, xres))
    elif event == "delivered":
        dv("PATCH", f"lam_shipments({s['lam_shipmentid']})", {"lam_shipmentstatus": S4_SHIP["Delivered"]})
        for ln in _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {s['_lam_salesorder_value']}"):
            dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_linestatus": S4_LINE["Delivered"]})
        txt = f"Carrier event: shipment {s['lam_name']} DELIVERED ({trk}) - proof of delivery recorded on case {cno}"
        note = _s4_notify(cid, who, "delivered", f"Delivered - shipment {s['lam_name']} (case {cno})",
                          [f"Shipment {s['lam_name']} for order {so.get('lam_sapsoid')} was delivered ({trk})."], "Delivered")
    else:
        raise ValueError(f"unknown carrier event {event}")
    audit_log("SAP S/4HANA", "CarrierEvent", {"lam_incident": ("incidents", cid)}, {"shipment": s["lam_name"], "event": event, "tracking": trk},
              {"status": event.upper()}, txt[:380])
    _s4_hist(cid, f"{txt}. {note}")
    return f"{cno}: {txt}. {note}"


def _s4_ship_case(cno):
    case = _s4_case(cno)
    cid = case["incidentid"]
    out = []
    for i, s in enumerate(_q(f"lam_shipments?$select=lam_shipmentid,lam_name,lam_deliverydate,_lam_shipto_value&$filter=_lam_case_value eq {cid} and "
                             f"lam_shipmentstatus eq {S4_SHIP['Planned']}&$orderby=lam_name")):
        trk = f"1Z{stable_num(s['lam_name'], digits=8):08d}"
        dv("PATCH", f"lam_shipments({s['lam_shipmentid']})", {"lam_shipmentstatus": S4_SHIP["Shipped"], "lam_carrier": "UPS", "lam_tracking": trk})
        to = dv("GET", f"msdyn_functionallocations({s['_lam_shipto_value']})?$select=lam_partnerid")["lam_partnerid"] if s.get("_lam_shipto_value") else "-"
        n = _s4_notify(cid, case.get("_primarycontactid_value"), "shipped", f"Shipment {s['lam_name']} shipped (case {cno})",
                       [f"Partial shipment {i + 1}: {s['lam_name']} to ship-to {to} shipped with UPS, tracking {trk}.",
                        f"Expected delivery {s.get('lam_deliverydate')}. Other lines on your order follow separately."], "Shipped")
        out.append(f"{s['lam_name']} -> {to} UPS {trk}: {n}")
    for ln in _q(f"salesorderdetails?$select=salesorderdetailid&$filter=_salesorderid_value eq {_s4_order_of(cid)['salesorderid']} and lam_linestatus eq {S4_LINE['Ordered']}"):
        dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_linestatus": S4_LINE["Shipped"]})
    txt = f"SAP shipment events: {len(out)} shipment(s) shipped - " + " | ".join(out)
    audit_log("SAP S/4HANA", "CarrierEvent", {"lam_incident": ("incidents", cid)}, {"case": cno, "event": "shipped"}, {"shipments": out}, txt[:380])
    _s4_hist(cid, txt)
    return f"{cno}: {txt}"


def _s4_closeout(cno, ctype=None):
    """Close by transaction type with closure criteria; order cases are invoiced first; exception cases leave a knowledge candidate."""
    case = _s4_case(cno)
    cid = case["incidentid"]
    rules = _s4_rules()
    so = _q(f"salesorders?$select=salesorderid,lam_sapsoid,totalamount,_customerid_value&$filter=_lam_case_value eq {cid}&$orderby=createdon desc&$top=1")
    tasks = _q(f"tasks?$select=subject,lam_resolution,statecode,lam_exceptiontype&$filter=_regardingobjectid_value eq {cid}")
    open_t = [t for t in tasks if t["statecode"] == 0]
    intent = (case.get("lam_intent") or "").lower()
    ctype = ctype or ("Cancellation" if "cancel" in intent else "Change" if "change" in intent else "Inquiry" if "question" in intent
                      else "Duplicate" if "duplicate" in intent else "Order")
    crit = dict(x.strip().split(":", 1) for x in rules.get("CLOSE_RULES", "").split(";") if ":" in x)
    linked = []
    if ctype == "Order":
        if not so:
            return f"{cno}: no order on the case"
        so = so[0]
        ships = _q(f"lam_shipments?$select=lam_name,lam_shipmentstatus&$filter=_lam_salesorder_value eq {so['salesorderid']}")
        if any(s["lam_shipmentstatus"] != S4_SHIP["Delivered"] for s in ships):
            for s in ships:
                if s["lam_shipmentstatus"] != S4_SHIP["Delivered"]:
                    _s4_carrier(s["lam_name"], "delivered")
        inv = f"INV-{9000000 + stable_num(so.get('lam_sapsoid'), digits=6)}"
        amt = float(so.get("totalamount") or 0)
        audit_log("SAP S/4HANA", "CreateInvoice", {"lam_incident": ("incidents", cid)}, {"salesOrder": so.get("lam_sapsoid"), "billingType": "F2"},
                  {"BillingDocument": inv, "amount": amt, "terms": "30 Net"}, f"Case {cno}: invoice {inv} ({amt:,.0f}) posted in SAP")
        criteria = f"Order: delivered ({len(ships)} shipment(s) POD) + invoiced ({inv}, {amt:,.0f}, 30 Net) [{crit.get('Order', '').strip()}]"
    else:
        criteria = f"{ctype}: {crit.get(ctype, crit.get('Rejection', 'resolved')).strip()}"
    if open_t:
        linked = [t["subject"] for t in open_t]
        criteria += f". Continuing linked work: {len(linked)} open task(s) - " + "; ".join(linked)[:500]
    exc = [t for t in tasks if t.get("lam_exceptiontype")]
    if exc and rules.get("KNOWLEDGE_CANDIDATE"):
        cand = ("Parts knowledge candidate (not an article): " + "; ".join(f"{t['subject']} -> {t.get('lam_resolution') or 'open'}" for t in exc))[:1900]
        agent_action(f"Parts knowledge candidate from case {cno}", AGENT_RESOLUTION, {"case": cno, "exceptions": [t["subject"] for t in exc]},
                     cand, 0.8, case_id=cid, human=None, ref=f"S4 {cno} knowledge candidate")
        criteria += ". Resolution saved as a parts knowledge candidate"
    dv("PATCH", f"incidents({cid})", {"lam_closurecriteria": criteria[:3990]})
    _s4_hist(cid, f"Closed - {criteria[:300]}")
    if linked:
        return f"{cno}: closure criteria recorded; case stays open for linked work ({len(linked)} task(s))"
    _s4_close_case(cid, f"{ctype} closed: {criteria[:150]}")
    return f"{cno}: CLOSED ({ctype}) - {criteria[:300]}"


def _s4_slip(part, days):
    rules = _s4_rules()
    p = _q(f"products?$select=productid&$filter=productnumber eq '{_s(part)}'")[0]
    sr = _q(f"lam_supplyrequests?$select=lam_supplyrequestid,lam_name,lam_supplycommitdate,lam_cases,lam_history&$filter=_lam_product_value eq {p['productid']}&$top=1")
    if not sr:
        return f"no supply request for {part}"
    sr = sr[0]
    old = sr.get("lam_supplycommitdate")
    new = (_d(old) + dt.timedelta(days=days)).isoformat()
    dv("PATCH", f"lam_supplyrequests({sr['lam_supplyrequestid']})", {"lam_supplycommitdate": new, "lam_srstatus": "Slipped" if days > 0 else "Improved",
                                                                     "lam_history": (sr.get("lam_history") or "") + f"\n{_s4_now()} supply commit {old} -> {new} (Kinaxis)"})
    audit_log("Kinaxis", "SupplyUpdate", {"lam_regardingid": ("lam_supplyrequest", sr["lam_supplyrequestid"])}, {"material": part, "supplyRequest": sr["lam_name"]},
              {"oldCommit": old, "newCommit": new}, f"Supply {sr['lam_name']}: commit {old} -> {new}")
    rule = rules.get("COMMIT_CHANGE_NOTIFY", "")
    lim = int((re.search(r"<= (\d+)", rule) or re.match("(2)", "2")).group(1))
    out = []
    for c in re.findall(r"^(SP-\d+):", sr.get("lam_cases") or "", re.M):
        cc = _s4_case(c)
        if not cc:
            continue
        cid = cc["incidentid"]
        so = _s4_order_of(cid)
        for ln in _q(f"salesorderdetails?$select=salesorderdetailid,lam_commitdate&$filter=_salesorderid_value eq {so['salesorderid']} and _productid_value eq {p['productid']}"):
            oc = ln.get("lam_commitdate")
            nc = (_d(oc) + dt.timedelta(days=days)).isoformat() if oc else new
            dv("PATCH", f"salesorderdetails({ln['salesorderdetailid']})", {"lam_commitdate": nc})
            dv("PATCH", f"incidents({cid})", {"lam_commitdate": nc})
            _, ev = _s4_prefs(cc.get("_primarycontactid_value"))
            if abs(days) <= lim and "commit change" in ev:
                n = _s4_notify(cid, cc.get("_primarycontactid_value"), "commit change", f"Revised delivery date (case {c})",
                               [f"Your delivery date has changed from {oc} to {nc} because the supply date moved."], "Commit change")
                out.append(f"{c}: commit {oc} -> {nc}, auto-notified ({n})")
            else:
                if days > 0:
                    facts = {"case": c, "part": part, "oldCommit": oc, "newCommit": nc, "slipDays": days}
                    rec, _, path, xres = resolve_exception("Supply Slip", facts, [{"option": "Tell the customer the revised date", "detail": "after CSR review"}],
                                                           "Tell the customer the revised date")
                    _s4_task(cid, f"Supply slip: {part} commit {oc} -> {nc} (case {c})", "Supply Slip", "Customer Service rep",
                             f"Supply commit slipped {days} day(s) after the customer commitment: risk to the commitment. COMMIT_CHANGE_NOTIFY: "
                             f"'{rule}' -> CSR reviews before the customer is told.\nRecommended next step ({path}): {rec}",
                             {"kind": "slip", "oldDate": oc, "newDate": nc, "case": c}, detected="Supply Monitor", priority=2)
                out.append(f"{c}: commit {oc} -> {nc}, slip > {lim} days -> CSR review task (customer not told yet)")
            _s4_hist(cid, f"Supply {sr['lam_name']} commit {old} -> {new}: customer commit {oc} -> {nc}")
    return f"Supply {sr['lam_name']} {old} -> {new}: " + " | ".join(out)


def _s4_quality(part):
    rules = _s4_rules()
    rule = rules.get(f"QUALITY_RULE_{part}")
    p = _q(f"products?$select=productid,name&$filter=productnumber eq '{_s(part)}'")[0]
    lines = []
    for ln in _q(f"salesorderdetails?$select=salesorderdetailid,lineitemnumber,quantity,_salesorderid_value,lam_linestatus&$filter=_productid_value eq "
                 f"{p['productid']} and (lam_linestatus eq {S4_LINE['Validated']} or lam_linestatus eq {S4_LINE['Ordered']} or lam_linestatus eq {S4_LINE['New']})"):
        o = dv("GET", f"salesorders({ln['_salesorderid_value']})?$select=lam_sapsoid,name,_lam_case_value")
        c = dv("GET", f"incidents({o['_lam_case_value']})?$select=lam_caseid") if o.get("_lam_case_value") else {}
        lines.append({"line": ln["salesorderdetailid"], "order": o.get("lam_sapsoid") or o["name"], "item": ln["lineitemnumber"], "qty": int(ln["quantity"]),
                      "case": c.get("lam_caseid")})
    if not rule:
        txt = (f"ComplianceQuest: confirmed quality issue on {part} - NO governed blocking rule in the Spares Rules -> nothing blocked automatically; "
               f"{len(lines)} open line(s) continue; quality engineer informed")
        audit_log("ComplianceQuest", "QualityBlock", {}, {"material": part, "event": "confirmed issue"}, {"rule": None, "blocked": 0}, txt[:380])
        return txt
    qn = rule.split(":")[0].strip()
    case = _s4_case(lines[0]["case"]) if lines and lines[0].get("case") else None
    txt = (f"ComplianceQuest: confirmed quality issue {qn} on {part} -> governed rule QUALITY_RULE_{part}: '{rule}'. Proposed disposition: hold "
           f"{len(lines)} open line(s) and open returns; notify customers. A person must approve before it is applied.\nAffected:\n" +
           "\n".join(f"- order {x['order']} line {x['item']} x{x['qty']} (case {x['case'] or '-'})" for x in lines))
    audit_log("ComplianceQuest", "QualityBlock", {}, {"material": part, "event": "confirmed issue", "qn": qn}, {"rule": rule, "proposed": len(lines)}, txt[:380])
    target = case["incidentid"] if case else None
    if target:
        _s4_task(target, f"Quality disposition {qn}: {part} ({len(lines)} open lines)", "Quality Block", "Quality engineer",
                 txt, {"kind": "quality", "part": part, "qn": qn, "lines": lines}, detected="Quality Rule Engine", priority=1)
    return txt


def spares_s4action(log_id, log):
    req = json.loads(log.get("lam_request") or "{}")
    a = req.get("action")
    if a == "decide":
        t = dv("GET", f"tasks({req['taskId']})?$select=activityid,subject,description,_regardingobjectid_value,statecode")
        if t.get("statecode") != 0:
            return _done(log_id, "Task already decided")
        out = _s4_decide(t, bool(req.get("approve", True)), req.get("by"))
    elif a == "carrier":
        out = _s4_carrier(req.get("shipment", "778700"), req.get("event", "delay"), int(req.get("days", 2)))
    elif a == "ship":
        out = _s4_ship_case(req["case"])
    elif a == "close":
        out = _s4_closeout(req["case"], req.get("type"))
    elif a == "slip":
        out = _s4_slip(req.get("part", "716-23989-009"), int(req.get("days", 6)))
    elif a == "quality":
        out = _s4_quality(req.get("part", "716-98900-001"))
    else:
        raise ValueError(f"unknown action {a}")
    _done(log_id, out[:400], {"action": a, "result": out})


INTERNAL.update({"spares.s4run": spares_s4run, "spares.s4action": spares_s4action})
