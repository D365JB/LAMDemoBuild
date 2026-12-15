# S5-UC5.3-AI-BUILD-SPEC-v1 (P1-P12): use case 5.3 paid service, one live MyLam request on tool 12545 carried end to end,
# plus the E1 entitlement-review exception on SR-5302 / tool 33671. Everything here is gated to those two tools so the
# other scenarios (incl. tool 21345, open decision D1) keep their behaviour.

U53_PAID, U53_REVIEW = "12545", "33671"
U53_TOOLS = (U53_PAID, U53_REVIEW)
U53_HELD = "Held: awaiting customer authorization"
_u53_cache = {}


def _u53_eq_of_asset(aid):
    if not aid:
        return None
    k = ("a", aid)
    if k not in _u53_cache:
        _u53_cache[k] = dv("GET", f"msdyn_customerassets({aid})?$select=lam_equipmentid").get("lam_equipmentid")
    return _u53_cache[k]


def _u53_eq_of_case(cid):
    if not cid:
        return None
    c = dv("GET", f"incidents({cid})?$select=_lam_asset_value")
    return _u53_eq_of_asset(c.get("_lam_asset_value"))


def _u53_asset_id(eq):
    k = ("eq", eq)
    if k not in _u53_cache:
        r = _q(f"msdyn_customerassets?$select=msdyn_customerassetid&$filter=lam_equipmentid eq '{eq}'&$top=1")
        _u53_cache[k] = r[0]["msdyn_customerassetid"] if r else None
    return _u53_cache[k]


def _u53_team(name):
    k = ("team", name)
    if not _u53_cache.get(k):
        r = _q(f"teams?$select=teamid&$filter=name eq '{_s(name)}'&$top=1")
        _u53_cache[k] = r[0]["teamid"] if r else None
    return _u53_cache[k]


def _u53_now():
    return dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")


def _u53_held(w):
    """Reason a 5.3 work order may not be booked, else None."""
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) not in U53_TOOLS:
        return None
    if w.get("lam_entitlementstatus") == ENT_ST["Review"]:
        return w.get("lam_customerauth") or "Held: entitlement review (coverage unresolved)"
    if (w.get("lam_customerauth") or "").startswith("Held:"):
        return w["lam_customerauth"]
    return None


def _u53_pdf_esc(s):
    return s.encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _u53_pdf_write(objs):
    """Objects (str, or bytes for binary streams) -> PDF file bytes with the xref table."""
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + (o if isinstance(o, bytes) else o.encode("latin-1")) + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def _u53_pdf(title, lines):
    """A one-page PDF (Helvetica), enough for an estimate or a service report attachment."""
    import textwrap
    rows = []
    for ln in lines:
        rows += textwrap.wrap(str(ln), 95) or [""]
    esc = _u53_pdf_esc
    content = (f"BT /F1 14 Tf 50 800 Td ({esc(title)}) Tj ET\nBT /F1 10 Tf 50 774 Td 14 TL "
               + " ".join(f"({esc(r)}) Tj T*" for r in rows[:52]) + " ET")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(content.encode('latin-1'))} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    return _u53_pdf_write(objs)


def _u53_png_rgb(data):
    """8-bit non-interlaced PNG (gray, RGB, gray+alpha, RGBA, e.g. a canvas signature) -> (width, height, RGB bytes on white)."""
    import struct
    import zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, hdr = 8, b"", None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", chunk)
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
        pos += 12 + n
    w, h, depth, ctype, _, _, interlace = hdr
    ch = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if depth != 8 or not ch or interlace:
        raise ValueError("unsupported PNG")
    raw, stride, prev, out = zlib.decompress(idat), w * ch, bytearray(w * ch), bytearray()
    for y in range(h):
        f, row = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = row[i - ch] if i >= ch else 0
            b, c = prev[i], (prev[i - ch] if i >= ch else 0)
            if f == 1:
                row[i] = (row[i] + a) & 255
            elif f == 2:
                row[i] = (row[i] + b) & 255
            elif f == 3:
                row[i] = (row[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = row
        for x in range(w):
            px = row[x * ch:(x + 1) * ch]
            rgb = px[:3] if ch >= 3 else px[:1] * 3
            al = px[-1] if ch in (2, 4) else 255
            out += bytes((v * al + 255 * (255 - al)) // 255 for v in rgb)
    return w, h, bytes(out)


def _u53_pdf_doc(title, lines, image=None, footer=""):
    """Multi-page PDF on the same writer as _u53_pdf. lines: str (Helvetica 10), ("H", text) heading, ("T", text) table row
    (Courier 7.5), ("IMG", height_pt) to place `image` (PNG bytes, e.g. a signature). Each page carries `footer` and its number."""
    import textwrap
    import zlib
    esc, styles = _u53_pdf_esc, {"P": ("F1", 10, 95, 14), "H": ("F2", 12, 80, 20), "T": ("F3", 7.5, 110, 10)}
    img = None
    if image:
        try:
            img = _u53_png_rgb(image)
        except Exception as e:  # noqa: BLE001 - a bad signature image must not block the report; it is reported missing instead
            logging.warning("signature image not embedded: %s", e)
    pages, cur, y = [], [f"BT /F2 14 Tf 50 800 Td ({esc(title)}) Tj ET"], 774
    for ln in lines:
        kind, text = (ln if isinstance(ln, tuple) else ("P", ln))
        if kind == "IMG":
            hpt = float(text or 60)
            if img and y - hpt < 60:
                pages.append(cur)
                cur, y = [], 800
            if img:
                wpt = hpt * img[0] / img[1]
                cur.append(f"q {wpt:.2f} 0 0 {hpt:.2f} 50 {y - hpt:.2f} cm /Im1 Do Q")
                y -= hpt + 8
            continue
        font, size, width, lead = styles.get(kind, styles["P"])
        for r in (textwrap.wrap(str(text), width, subsequent_indent="  " if kind == "T" else "") or [""]):
            if y < 60 + (8 if kind == "H" else 0):
                pages.append(cur)
                cur, y = [], 800
            if kind == "H":
                y -= 6
            cur.append(f"BT /{font} {size} Tf 50 {y:.1f} Td ({esc(r)}) Tj ET")
            y -= lead
    pages.append(cur)
    n = len(pages)
    fonts = "/Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >>" + (" /XObject << /Im1 6 0 R >>" if img else "")
    first = 7 if img else 6
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{first + 2 * i} 0 R' for i in range(n))}] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"]
    if img:
        data = zlib.compress(img[2])
        objs.append(f"<< /Type /XObject /Subtype /Image /Width {img[0]} /Height {img[1]} /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                    f"/Filter /FlateDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream")
    for i, body in enumerate(pages, 1):
        foot = f"BT /F1 8 Tf 50 30 Td ({esc((footer + '  |  ' if footer else '') + f'Page {i} of {n}')}) Tj ET"
        content = "\n".join(body + [foot])
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << {fonts} >> /Contents {len(objs) + 2} 0 R >>")
        objs.append(f"<< /Length {len(content.encode('latin-1'))} >>\nstream\n{content}\nendstream")
    return _u53_pdf_write(objs)


def _u53_link(contact_id, wid):
    return f"{PUBLIC_BASE}/portal/sso?c={contact_id}&t={pt_link_token(contact_id)}&wo={wid}"


def _u53_send(wid, contact_id, subject, lines, fname, pdf):
    """Email activity regarding the work order with a PDF attached, marked Sent (P6 / P10)."""
    import base64
    body = {"subject": subject[:200], "description": _html_body(lines), "directioncode": True,
            f"{regarding_nav('email', 'msdyn_workorder')}@odata.bind": f"/msdyn_workorders({wid})",
            "email_activity_parties": [{"participationtypemask": 2, "partyid_contact@odata.bind": f"/contacts({contact_id})"}]}
    eid = dv("POST", "emails?$select=activityid", body)["activityid"]
    dv("POST", "activitymimeattachments", {"objectid_activitypointer@odata.bind": f"/activitypointers({eid})", "objecttypecode": "email",
                                           "filename": fname, "mimetype": "application/pdf", "body": base64.b64encode(pdf).decode()})
    dv("POST", f"emails({eid})/Microsoft.Dynamics.CRM.SendEmail", {"IssueSend": False})
    return eid


def _u53_case_contact(cid):
    c = dv("GET", f"incidents({cid})?$select=lam_caseid,_primarycontactid_value,description")
    name = dv("GET", f"contacts({c['_primarycontactid_value']})?$select=fullname")["fullname"] if c.get("_primarycontactid_value") else "customer"
    return c, name


def _u53_tag(lines, limit):
    """Mark each billable line inside / outside the authorised cost limit (running total)."""
    run = 0.0
    for l in lines:
        if l.get("basis") == "Billable" and limit:
            run += float(l.get("amount") or 0)
            l["authorized"] = "inside limit" if run <= float(limit) + 0.005 else "outside limit"
    return lines


# ---- P3: a spares contract listing 12545 is parts-only, never service coverage for 12545 (21345 untouched: decision D1)
_u53_prev_coverage_at = coverage_at


def coverage_at(asset, when):
    cov, g, note = _u53_prev_coverage_at(asset, when)
    if asset.get("lam_equipmentid") == U53_PAID and g and g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"]:
        install, wend = _d(asset.get("lam_installdate")), _d(asset.get("lam_warrantyend"))
        if install and wend and wend >= when:
            return "Warranty", None, f"under warranty to {wend}"
        return "Not Covered", None, (f"no service contract or warranty covers {U53_PAID} on {when}: spares contract {g.get('lam_contractnumber')} "
                                     f"lists {U53_PAID} but is parts-only, not service coverage; warranty ended {wend}")
    return cov, g, note


_u53_prev_coverage_decision = coverage_decision


def coverage_decision(asset, when):
    cov, agr, note, d = _u53_prev_coverage_decision(asset, when)
    if asset.get("lam_equipmentid") == U53_PAID:
        for g in _agreements(asset["_msdyn_account_value"]):
            if g.get("lam_contracttype") == AGR_TYPE["Spares Forecast"] and U53_PAID in (g.get("lam_coveredtools") or "").split():
                rec = f"contract {g.get('lam_contractnumber')}"
                d["alternativesConsidered"] = [a for a in d["alternativesConsidered"] if a.get("record") != rec] + [
                    {"record": rec, "type": "Spares Forecast", "term": f"{_d(g.get('msdyn_startdate'))}..{_d(g.get('msdyn_enddate'))}",
                     "notUsedBecause": "parts-only, not service coverage"}]
                d["reasonCodes"] = [c for c in d["reasonCodes"] if c != "CONTRACT_TERM_INCLUDES_DATE"] + ["SPARES_CONTRACT_NOT_SERVICE"]
    return cov, agr, note, d


# ---- P12: approval / review tasks on 5.3 cases are owned by the role team, not the service account
_u53_prev_case_task = case_task


def case_task(case_id, subject, ttype, owner_role, desc, hours=24, priority=1, resolved=None, extra=None, detected="Spares Intake Agent"):
    if owner_role in ("Service Manager", "Service Coordinator") and case_id:
        try:
            if _u53_eq_of_case(case_id) in U53_TOOLS:
                t = _u53_team(f"Lam {owner_role}")
                if t:
                    extra = dict(extra or {}, **{"ownerid@odata.bind": f"/teams({t})"})
        except Exception:  # noqa: BLE001 - ownership is cosmetic; never block the task
            logging.exception("u53: team owner lookup failed")
    return _u53_prev_case_task(case_id, subject, ttype, owner_role, desc, hours, priority, resolved, extra, detected)


# ---- P1: the MyLam request on 12545 opens a billable case that the coordinator works (no 'add your PO' wait)
_u53_prev_service_request = pt_service_request


def pt_service_request(contact, acct, asset_id, subject, details, urgency, po, channel="MyLam customer portal"):
    r = _u53_prev_service_request(contact, acct, asset_id, subject, details, urgency, po, channel)
    if _u53_eq_of_asset(asset_id) == U53_PAID and r.get("billable") and not po:
        dv("PATCH", f"incidents({r['caseId']})", {"statuscode": CASE_STATUS["In Progress"]})
        r.update(waitingForPo=False, message="Not covered: billable. We'll send an estimate.")
    return r


# ---- P2 / P5 / P6 / P11: propose work order
_u53_prev_propose = INTERNAL["fsagent.proposewo"]
_U53_EST_RE = re.compile(r" ?Billable estimate [\d,.]+ USD \(cost limit\); authorisation request drafted to [^.]*\.")


def u53_proposewo(log_id, log):
    cid = log.get("_lam_incident_value")
    eq = _u53_eq_of_case(cid)
    if eq not in U53_TOOLS:
        return _u53_prev_propose(log_id, log)
    if eq == U53_PAID and not _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {cid} and startswith(subject,'Case accepted by')&$top=1"):
        return _done(log_id, "Waiting for the coordinator to accept the case (Review & accept case) before a work order can be proposed.", failed=True)
    base = _s5_deferred(_u53_prev_propose, log_id, log)
    if not base:
        return
    out, resp = base[0], base[1]
    who = _who(log)
    ws = _q(f"msdyn_workorders?$select=msdyn_workorderid&$filter=_msdyn_servicerequest_value eq {cid}&$orderby=createdon desc&$top=1")
    if not ws:
        return _done(log_id, out, resp)
    w = _wo(ws[0]["msdyn_workorderid"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    _s5_note(None, f"Work order {wo} proposed by {who}", f"Troubleshoot & propose run by {who}, {_u53_now()}.", case_id=cid)
    aid = _latest_action(wid, AGENT_WOGEN)
    act = dv("GET", f"lam_agentactions({aid})?$select=lam_output") if aid else {}
    if eq == U53_PAID and w.get("lam_billingbasis") == BILL["Billable"]:
        for e in _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and startswith(subject,'Authorisation needed before work starts') and statecode eq 0"):
            dv("DELETE", f"emails({e['activityid']})")
        total, est = _estimate(wid)
        c, name = _u53_case_contact(cid)
        a = _asset(w["_msdyn_customerasset_value"])
        parts = est.split("; ")
        pdf = _u53_pdf(f"Lam Research estimate - WO {wo} (case {c.get('lam_caseid')})",
                       [f"Customer: {fv(w, '_msdyn_serviceaccount_value')}", f"Equipment: {a['msdyn_name']} ({U53_PAID})",
                        "Coverage: not covered (no service contract, warranty ended). Billing basis: billable.", ""]
                       + [f"- {p}" for p in parts] + ["", f"Estimate total: {total:,.2f} USD (proposed cost limit)",
                                                      "Work starts once you authorize this estimate with a PO and a cost limit on MyLam.",
                                                      "Any extra scope above the authorized limit needs approval by the Lam Service Manager and you."])
        link = _u53_link(c["_primarycontactid_value"], wid) if c.get("_primarycontactid_value") else PUBLIC_BASE + "/portal"
        if c.get("_primarycontactid_value"):
            _u53_send(wid, c["_primarycontactid_value"], f"Estimate for billable service - {a['msdyn_name']} (case {c.get('lam_caseid')}, WO {wo})",
                      [f"Dear {name},", "", f"Equipment {U53_PAID} has no active service coverage, so this visit is billable.",
                       f"Our estimate is {total:,.0f} USD (attached).", "", f"Please authorize it with your PO and cost limit on MyLam: {link}", "",
                       "We schedule the engineer as soon as you authorize. Extra scope above your limit is sent to you for approval first.", "",
                       "Lam Research Field Service"], f"Estimate WO {wo}.pdf", pdf)
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_costlimit": total,
                                                 "lam_customerauth": f"{U53_HELD} (estimate {total:,.0f} USD emailed {dt.date.today()})"[:100]})
        _s5_note(wid, U53_HELD, f"Not covered: billable (no service contract; warranty ended). Estimate {total:,.0f} USD ({est}).\n"
                                f"Proposed cost limit: {total:,.0f} USD. Approver for extra scope: Service Manager.\n"
                                f"Estimate emailed to {name} {_u53_now()}. The work order cannot be booked until the customer authorizes.")
        txt = f" Not covered: billable. Estimate {total:,.0f} USD emailed to {name}; held until the customer authorizes (extra scope approver: Service Manager)."
        out = _U53_EST_RE.sub("", out) + txt
        if aid:
            dv("PATCH", f"lam_agentactions({aid})", {"lam_output": _U53_EST_RE.sub("", act.get("lam_output") or "") + txt})
    elif eq == U53_REVIEW and w.get("lam_entitlementstatus") == ENT_ST["Review"]:
        m = re.search(r"contract (\S+) link missing", w.get("lam_customerauth") or "")
        no = m.group(1) if m else "on file"
        dv("PATCH", f"msdyn_workorders({wid})", {
            "lam_customerauth": f"Held: Entitlement review - contract {no} found for this customer, tool {U53_REVIEW} not linked"[:100],
            "msdyn_workordersummary": (w.get("msdyn_workordersummary") or "").replace("Coverage: Not Covered", "Coverage: unresolved - entitlement review")[:4000] or None})
        for n in _q(f"annotations?$select=annotationid,subject&$filter=_objectid_value eq {cid} and startswith(subject,'Coverage decision')"):
            if "Not Covered" in (n.get("subject") or ""):
                dv("PATCH", f"annotations({n['annotationid']})", {"subject": "Coverage decision: unresolved - entitlement review"})
        out = _U53_EST_RE.sub("", out).replace("Not Covered -> Billable", "coverage unresolved -> entitlement review")
        if aid:
            dv("PATCH", f"lam_agentactions({aid})", {"lam_output": _U53_EST_RE.sub("", act.get("lam_output") or "")
                     .replace("Not Covered / Billable", "Coverage unresolved / entitlement review")})
    _done(log_id, out, resp)


# ---- P4: no path books a held 5.3 work order (the board and Book use the 'Lam 5.3 held work order' booking rule)
def _u53_guard(prev, verb):
    def run(log_id, log):
        wid = log.get("_lam_workorder_value")
        if wid:
            w = _wo(wid)
            why = _u53_held(w)
            if why:
                return _done(log_id, f"WO {w['msdyn_name']} cannot be {verb}: {why}.", failed=True)
        return prev(log_id, log)
    return run


# ---- P7: the customer authorizes the estimate (MyLam) -> authorization record, hold lifted, scheduled
_u53_prev_customerauth = INTERNAL["fsagent.customerauth"]


def u53_customerauth(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if (_u53_eq_of_asset(w.get("_msdyn_customerasset_value")) == U53_PAID and (w.get("lam_customerauth") or "").startswith("Held for approval")
            and _s5_req(log).get("channel") == "MyLam portal"):
        return _u53_approve_revised(log_id, log, w)
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID or not (w.get("lam_customerauth") or "").startswith(U53_HELD):
        return _u53_prev_customerauth(log_id, log)
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    po = re.sub(r"^PO[\s#:-]*", "", str(rq.get("po") or "").strip(), flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9-]{4,20}", po):
        return _done(log_id, "Enter the customer PO number.", failed=True)
    total, est = _estimate(wid)
    try:
        limit = float(rq.get("limit") or total)
    except (TypeError, ValueError):
        return _done(log_id, "The cost limit must be a number.", failed=True)
    if limit + 0.005 < total:
        return _done(log_id, f"Cost limit {limit:,.0f} USD is below the estimate {total:,.0f} USD; authorize at least the estimate.", failed=True)
    by, when = (rq.get("by") or _who(log)), _u53_now()
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_customerauth": f"PO {po} authorised by {by} {when[:16]}: limit {limit:,.0f} USD"[:100], "lam_costlimit": limit})
    for t in _q(f"tasks?$select=activityid&$filter=lam_detectedby eq 'Field Service Agent' and statecode eq 0 and contains(subject,'WO {wo}')"):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": f"Customer authorised PO {po}, limit {limit:,.0f} USD.", "statecode": 1, "statuscode": 5})
    cid = w.get("_msdyn_servicerequest_value")
    if cid:
        c = dv("GET", f"incidents({cid})?$select=description")
        d = (c.get("description") or "").replace("Customer PO: not provided", f"Customer PO: {po} (cost limit {limit:,.0f} USD, authorised by {by} {when})")
        dv("PATCH", f"incidents({cid})", {"description": d[:4000], "statuscode": CASE_STATUS["In Progress"]})
        _s5_note(None, f"Customer authorization: PO {po}", f"{by} authorised the estimate for WO {wo} via {rq.get('channel') or 'D365'} {when}: "
                                                          f"PO {po}, cost limit {limit:,.0f} USD.", case_id=cid)
    _s5_note(wid, f"Customer authorization: PO {po}, limit {limit:,.0f} USD", f"Authorised by {by} ({rq.get('channel') or 'D365'}) {when}. "
                                                                             f"Estimate {total:,.0f} USD ({est}). Hold lifted.")
    audit_log("Field Service Agent", "CustomerAuthorization", {"lam_workorder": ("msdyn_workorders", wid), "lam_incident": ("incidents", cid)},
              {"workOrder": wo, "po": po, "costLimit": limit, "estimate": total, "authorisedBy": by, "contactId": rq.get("contactId"),
               "channel": rq.get("channel") or "D365", "at": when},
              {"status": "Authorised", "holdLifted": True}, f"WO {wo}: PO {po} authorised by {by} {when}, cost limit {limit:,.0f} USD; hold lifted.")
    w = _wo(wid)
    slot, trail = _schedule(w, log)
    if not slot:
        return _done(log_id, f"PO {po} authorised by {by} (limit {limit:,.0f} USD); hold lifted. No qualified engineer free: " + " | ".join(trail))
    _done(log_id, f"PO {po} authorised by {by} (limit {limit:,.0f} USD); hold lifted. " + _after_schedule(w, slot, trail, log, "Scheduled"), {"trail": trail})


# ---- E2 / BW: the customer approves the revised estimate in MyLam (PO + new limit); the base re-authorisation keeps the booked engineer
def _u53_approve_revised(log_id, log, w):
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    po = re.sub(r"^PO[\s#:-]*", "", str(rq.get("po") or "").strip(), flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9-]{4,20}", po):
        return _done(log_id, "Enter the customer PO number.", failed=True)
    total, est = _estimate(wid)
    try:
        limit = float(rq.get("limit") or total)
    except (TypeError, ValueError):
        return _done(log_id, "The cost limit must be a number.", failed=True)
    if limit + 0.005 < total:
        return _done(log_id, f"Cost limit {limit:,.0f} USD is below the revised estimate {total:,.0f} USD; approve at least the revised estimate.", failed=True)
    by, when, old = (rq.get("by") or _who(log)), _u53_now(), float(w.get("lam_costlimit") or 0)
    base = _s5_deferred(_u53_prev_customerauth, log_id, log)
    if (_wo(wid).get("lam_customerauth") or "").startswith(f"PO {po}"):
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_customerauth": f"PO {po} approved by {by} {when[:16]}: revised limit {limit:,.0f} USD"[:100],
                                                 "lam_costlimit": limit})
        cid = w.get("_msdyn_servicerequest_value")
        txt = (f"{by} approved the revised estimate via {rq.get('channel')} {when}: PO {po}, cost limit {limit:,.0f} USD (was {old:,.0f} USD). "
               f"Revised estimate {total:,.0f} USD ({est}). Hold lifted.")
        _s5_note(wid, f"Revised estimate approved: PO {po}, limit {limit:,.0f} USD", txt)
        if cid:
            _s5_note(None, f"Revised estimate approved by {by}: PO {po}", txt, case_id=cid)
        aid = _latest_action(wid, AGENT_WOGEN)
        if aid:
            dv("PATCH", f"lam_agentactions({aid})", {"lam_humandecision": HUMAN["Accepted"], "lam_reviewnote": f"Customer approved: {by} {when}, PO {po}"[:400]})
        audit_log("Field Service Agent", "ScopeDecision", {"lam_workorder": ("msdyn_workorders", wid), "lam_incident": ("incidents", cid)},
                  {"workOrder": wo, "decision": "Approved by customer", "po": po, "costLimit": limit, "previousLimit": old, "estimate": total,
                   "customerDecision": by, "contactId": rq.get("contactId"), "channel": rq.get("channel"), "at": when},
                  {"status": "Approved", "holdLifted": True}, f"WO {wo}: revised estimate approved by {by} {when}: PO {po}, limit {limit:,.0f} USD; hold lifted.")
    if not base:
        return
    _done(log_id, f"Revised estimate approved by {by}: PO {po}, limit {limit:,.0f} USD; hold lifted. " + base[0], base[1])


# ---- E2: scope change above the limit is held for the Service Manager's approval
_u53_prev_scopechange = INTERNAL["fsagent.scopechange"]


def u53_scopechange(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID:
        return _u53_prev_scopechange(log_id, log)
    base = _s5_deferred(_u53_prev_scopechange, log_id, log)
    if not base:
        return
    w2 = _wo(w["msdyn_workorderid"])
    out = base[0]
    if w2.get("lam_schedulestatus") == SCHED["In Review"]:
        total, est = _estimate(w2["msdyn_workorderid"])
        lim = float(w.get("lam_costlimit") or 0)
        dv("PATCH", f"msdyn_workorders({w2['msdyn_workorderid']})",
           {"lam_customerauth": f"Held for approval: {total:,.0f} USD > limit {lim:,.0f} USD (Service Manager)"[:100]})
        sent = _u53_send_revised(w, total, est, lim)
        _s5_note(w2["msdyn_workorderid"], "Scope change held for approval",
                 f"Re-estimate {total:,.0f} USD ({est}) exceeds the authorised limit {lim:,.0f} USD. Approver: Service Manager, or the customer in MyLam. "
                 f"Authorised work continues; the extra scope waits for the decision. Previous authorization: {w.get('lam_customerauth')}"
                 + (f"\nRevised estimate emailed to {sent} {_u53_now()} (approve with PO or decline in MyLam)." if sent else ""))
        out = out.replace("WO In Review.", "held for approval (Service Manager or the customer in MyLam).")
        if sent:
            out = re.sub(r"re-authorisation drafted to [^;]*;", f"revised estimate emailed to {sent} (MyLam);", out)
            aid = _latest_action(w2["msdyn_workorderid"], AGENT_WOGEN)
            if aid:
                act = dv("GET", f"lam_agentactions({aid})?$select=lam_output").get("lam_output") or ""
                dv("PATCH", f"lam_agentactions({aid})", {"lam_output": re.sub(r"re-authorisation drafted to [^;]*;", f"revised estimate emailed to {sent} (MyLam);", act)})
    _done(log_id, out, base[1])


def _u53_send_revised(w, total, est, lim):
    """BW: the revised estimate goes to the customer (PDF + MyLam link) instead of staying a draft; returns the contact name or None."""
    wid, wo, cid = w["msdyn_workorderid"], w["msdyn_name"], w.get("_msdyn_servicerequest_value")
    if not cid:
        return None
    c, name = _u53_case_contact(cid)
    if not c.get("_primarycontactid_value"):
        return None
    for e in _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and startswith(subject,'Scope change on WO {wo}') and statecode eq 0"):
        dv("DELETE", f"emails({e['activityid']})")
    a = _asset(w["_msdyn_customerasset_value"])
    over = total - lim
    pdf = _u53_pdf(f"Lam Research revised estimate - WO {wo} (case {c.get('lam_caseid')})",
                   [f"Customer: {fv(w, '_msdyn_serviceaccount_value')}", f"Equipment: {a['msdyn_name']} ({U53_PAID})",
                    f"Authorization so far: {w.get('lam_customerauth') or '-'}", ""]
                   + [f"- {p}" for p in est.split("; ")]
                   + ["", f"Revised estimate: {total:,.2f} USD (+{over:,.2f} USD over your {lim:,.2f} USD limit)",
                      "Approve it with a PO and a new cost limit, or decline the extra scope, on MyLam.",
                      "Work within your authorized limit continues meanwhile."])
    link = _u53_link(c["_primarycontactid_value"], wid)
    _u53_send(wid, c["_primarycontactid_value"], f"Revised estimate for WO {wo} - approval needed (case {c.get('lam_caseid')})",
              [f"Dear {name},", "", f"On site our engineer found extra work on {a['msdyn_name']}.",
               f"The revised estimate is {total:,.0f} USD, {over:,.0f} USD over your authorized limit of {lim:,.0f} USD (attached).", "",
               f"Please approve it with your PO and a new limit, or decline the extra scope, on MyLam: {link}", "",
               "Work within your authorized limit continues meanwhile.", "", "Lam Research Field Service"], f"Revised estimate WO {wo}.pdf", pdf)
    return name


# ---- P8: Deny keeps the extra scope as a declined line with the approver's typed reason
_u53_prev_scopedecision = INTERNAL["fsagent.scopedecision"]


def u53_scopedecision(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    rq = _s5_req(log)
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID or (rq.get("decision") or "deny") != "deny":
        return _u53_prev_scopedecision(log_id, log)
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    reason = (rq.get("reason") or "").strip()
    if not reason:
        return _done(log_id, "Type the reason for the decision.", failed=True)
    # BW: the customer declines in MyLam -> same decision, recorded as the customer's, the Service Manager's task resolved "Customer declined"
    cust = rq.get("channel") == "MyLam portal"
    who, when = (f"{rq.get('by') or 'Customer'} (MyLam)" if cust else _who(log)), _u53_now()
    res = f"Customer declined: {who} {when}: {reason}" if cust else f"Denied by {who} {when}: {reason}"
    for t in _q(f"tasks?$select=activityid&$filter=lam_detectedby eq 'Field Service Agent' and statecode eq 0 and contains(subject,'scope change on WO {wo}')"):
        dv("PATCH", f"tasks({t['activityid']})", {"lam_resolution": res[:2000], "statecode": 1, "statuscode": 5})
    declined = []
    for t in _q(f"msdyn_workorderservicetasks?$select=msdyn_workorderservicetaskid,msdyn_name,lam_parts,msdyn_estimatedduration,msdyn_description"
                f"&$filter=_msdyn_workorder_value eq {wid} and startswith(msdyn_name,'Scope change')"):
        pns = re.findall(r"([\w-]+) x\d", t.get("lam_parts") or "")
        for pn in pns:
            for p in _q(f"msdyn_workorderproducts?$select=msdyn_workorderproductid,_msdyn_product_value&$filter=_msdyn_workorder_value eq {wid}"):
                if dv("GET", f"products({p['_msdyn_product_value']})?$select=productnumber")["productnumber"] == pn:
                    dv("DELETE", f"msdyn_workorderproducts({p['msdyn_workorderproductid']})")
        hrs = (t.get("msdyn_estimatedduration") or 0) / 60.0
        name = "Declined (not performed): " + t["msdyn_name"][len("Scope change: "):]
        dv("PATCH", f"msdyn_workorderservicetasks({t['msdyn_workorderservicetaskid']})", {
            "msdyn_name": name[:100], "msdyn_estimatedduration": 0,
            "lam_parts": (", ".join(f"{pn} (declined, not fitted)" for pn in pns) or None),
            "msdyn_description": f"{t.get('msdyn_description') or ''}\nDECLINED by {who} {when}: {reason}. Was {hrs:g} h"
                                 + (f" + {', '.join(pns)}" if pns else "") + "."})
        declined.append(f"{t['msdyn_name']} ({hrs:g} h" + (f", {', '.join(pns)}" if pns else "") + ")")
    cid = w.get("_msdyn_servicerequest_value")
    if cid:
        for e in _q(f"emails?$select=activityid&$filter=_regardingobjectid_value eq {cid} and startswith(subject,'Scope change on WO {wo}') and statecode eq 0"):
            dv("DELETE", f"emails({e['activityid']})")
    au = _q(f"lam_integrationlogs?$select=lam_request&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'CustomerAuthorization'&$orderby=createdon desc&$top=1")
    prq = json.loads(au[0].get("lam_request") or "{}") if au else {}
    lim = float(w.get("lam_costlimit") or 0)
    total, est = _estimate(wid)
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_schedulestatus": SCHED["Released"],
                                             "lam_customerauth": f"PO {prq.get('po') or '-'}: limit {lim:,.0f} USD; extra scope declined {dt.date.today()}"[:100]})
    aid = _latest_action(wid, AGENT_WOGEN)
    if aid:
        dv("PATCH", f"lam_agentactions({aid})", {"lam_humandecision": HUMAN["Rejected"], "lam_reviewnote": res[:400]})
    _s5_note(wid, f"Extra scope declined by {who}", f"Decision: {'Declined by the customer' if cust else 'Denied'}. Reason: {reason}. "
                                                    f"{'Customer' if cust else 'Approver'}: {who}, {when}.\n"
                                                    f"Declined line(s) kept on the work order: {'; '.join(declined) or 'none'}. "
                                                    f"Authorised work continues within {lim:,.0f} USD (estimate now {total:,.0f} USD).")
    if cust and cid:
        _s5_note(None, f"Extra scope declined by {who}", f"WO {wo}: {reason}. Declined line(s): {'; '.join(declined) or 'none'}.", case_id=cid)
    dec = "Declined by customer" if cust else "Denied"
    audit_log("Field Service Agent", "ScopeDecision", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "decision": dec, "reason": reason, "approver": who, "at": when, "declined": declined,
               **({"customerDecision": who, "channel": "MyLam portal", "contactId": rq.get("contactId")} if cust else {})},
              {"status": dec, "authorisedLimit": lim}, f"WO {wo}: extra scope {'declined by the customer' if cust else 'denied by'} {who} {when}: {reason}")
    _done(log_id, f"Extra scope on WO {wo} {'declined by the customer' if cust else 'denied by'} {who} ({reason}): kept as {len(declined)} declined line(s); "
                  f"authorised work continues within {lim:,.0f} USD.", {"decision": dec, "reason": reason, "approver": who, "at": when, "declined": declined})


# ---- P9: SAP billing basis at debrief carries a billing block until customer sign-off
_u53_prev_settle = INTERNAL["fsagent.settle"]
U53_BLOCK = "ZS: until customer sign-off"


def u53_settle(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID:
        return _u53_prev_settle(log_id, log)
    base = _s5_deferred(_u53_prev_settle, log_id, log)
    if not base:
        return
    wid, wo, lim = w["msdyn_workorderid"], w["msdyn_name"], float(w.get("lam_costlimit") or 0)
    resp = base[1] or {}
    _u53_tag(resp.get("lines") or [], lim)
    bl = _q(f"lam_integrationlogs?$select=lam_integrationlogid,lam_request,lam_response,lam_businessstate&$filter=_lam_workorder_value eq {wid} "
            "and lam_operation eq 'BillingSettlement'&$orderby=createdon desc&$top=1")
    if bl:
        r0, s0 = json.loads(bl[0].get("lam_request") or "{}"), json.loads(bl[0].get("lam_response") or "{}")
        r0["lines"] = _u53_tag(r0.get("lines") or [], lim)
        r0.update(billingBlock=U53_BLOCK, authorisedLimit=lim)
        s0.update(status="Billing block", billingBlock=U53_BLOCK)
        dv("PATCH", f"lam_integrationlogs({bl[0]['lam_integrationlogid']})", {
            "lam_request": json.dumps(r0, indent=1, default=str), "lam_response": json.dumps(s0, indent=1, default=str),
            "lam_businessstate": ("BILLING BLOCK until customer sign-off. " + (bl[0].get("lam_businessstate") or ""))[:400]})
    _done(log_id, "SAP billing basis sent with a billing block until customer sign-off. " + base[0], resp)


_u53_prev_servicereport = INTERNAL["fsagent.servicereport"]


def u53_servicereport(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID:
        return _u53_prev_servicereport(log_id, log)
    base = _s5_deferred(_u53_prev_servicereport, log_id, log)
    if not base:
        return
    resp = base[1] or {}
    _u53_tag(resp.get("lines") or [], float(w.get("lam_costlimit") or 0))
    _done(log_id, base[0], resp)


# ---- P10: send for customer sign-off (email with PDF + MyLam link), sign in MyLam, role resolved on the server
def _u53_report(w):
    wid = w["msdyn_workorderid"]
    lines, tot, basis = _s5_lines(w)
    _u53_tag(lines, float(w.get("lam_costlimit") or 0))
    tasks = _q(f"msdyn_workorderservicetasks?$select=msdyn_name,msdyn_estimatedduration&$filter=_msdyn_workorder_value eq {wid}&$orderby=msdyn_lineorder")
    return lines, tot, basis, [t["msdyn_name"] for t in tasks]


def u53_sendforsignoff(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    cid = w.get("_msdyn_servicerequest_value")
    if not cid:
        return _done(log_id, f"WO {wo} has no case, so there is no customer contact to send the report to.", failed=True)
    if w.get("msdyn_systemstatus") not in (WO_SYS["Completed"], S5A_WO_CLOSED):
        return _done(log_id, f"WO {wo}: submit the debrief before sending the report for sign-off.", failed=True)
    if not _q(f"annotations?$select=annotationid&$filter=_objectid_value eq {wid} and startswith(subject,'Service report WO')&$top=1"):
        if not _s5_deferred(INTERNAL["fsagent.servicereport"], log_id, log):
            return
    req, role, why = _s5_signrule(w)
    c, name = _u53_case_contact(cid)
    if not c.get("_primarycontactid_value"):
        return _done(log_id, f"Case {c.get('lam_caseid')} has no primary contact.", failed=True)
    lines, tot, basis, work = _u53_report(w)
    a = _asset(w["_msdyn_customerasset_value"])
    pdf = _u53_pdf(f"Lam Research service report - WO {wo}",
                   [f"Customer: {fv(w, '_msdyn_serviceaccount_value')} | Equipment: {a['msdyn_name']} ({a['lam_equipmentid']})",
                    f"Case {c.get('lam_caseid')} | Authorization: {w.get('lam_customerauth') or '-'}", "", "Work performed:"]
                   + [f"- {x}" for x in work] + ["", "Lines (USD):"]
                   + [f"- {l['text']}: {l['amount']:,.2f} {l['basis']}" + (f" ({l['authorized']})" if l.get("authorized") else "") for l in lines]
                   + ["", f"Billing basis {basis}. Customer pays {tot['billable']:,.2f} USD.", f"Sign-off: {why}" + (f" - signer role {role}" if req else "")])
    link = _u53_link(c["_primarycontactid_value"], wid)
    eid = _u53_send(wid, c["_primarycontactid_value"], f"Service report for your sign-off - WO {wo} (case {c.get('lam_caseid')})",
                    [f"Dear {name},", "", f"The work on {a['msdyn_name']} is complete. The service report is attached.",
                     f"Please review and sign it on MyLam: {link}", "", f"Total billable: {tot['billable']:,.0f} USD.", "", "Lam Research Field Service"],
                    f"Service report WO {wo}.pdf", pdf)
    if req:
        dv("PATCH", f"msdyn_workorders({wid})", {"lam_customersignoff": S5A_SIGN["Open"]})
    _s5_note(wid, f"Sent for customer sign-off to {name}", f"Service report PDF and MyLam sign-off link emailed to {name} {_u53_now()} by {_who(log)}.")
    _done(log_id, f"Service report for WO {wo} emailed to {name} with a MyLam sign-off link ({role} signs).", {"emailId": eid, "link": link.split("&t=")[0]})


_u53_prev_signoff = INTERNAL["fsagent.signoff"]


def u53_signoff(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_PAID:
        return _u53_prev_signoff(log_id, log)
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    rq = _s5_req(log)
    acct = w.get("_msdyn_serviceaccount_value")
    if rq.get("contactId"):
        ct = dv("GET", f"contacts({rq['contactId']})?$select=fullname,jobtitle,_parentcustomerid_value")
        ct = ct if ct.get("_parentcustomerid_value") == acct else None
    else:
        cs = _q(f"contacts?$select=fullname,jobtitle,_parentcustomerid_value&$filter=_parentcustomerid_value eq {acct} and fullname eq '{_s(rq.get('signer') or '')}'&$top=1")
        ct = cs[0] if cs else None
    if not ct:
        return _done(log_id, f"Sign-off rejected: {rq.get('signer') or 'the signer'} is not a contact of this customer.", failed=True)
    channel = rq.get("channel") or "in person (D365)"
    log2 = dict(log, lam_request=json.dumps(dict(rq, signer=ct["fullname"], role=ct.get("jobtitle") or "")))
    base = _s5_deferred(_u53_prev_signoff, log_id, log2)
    if not base:
        audit_log("Field Service Agent", "SignOffRefused", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"signer": ct["fullname"], "role": ct.get("jobtitle"), "channel": channel}, {"status": "Refused"},
                  f"WO {wo}: sign-off by {ct['fullname']} ({ct.get('jobtitle') or 'no role'}) refused; role resolved on the server.")
        return
    when = _u53_now()
    dv("PATCH", f"msdyn_workorders({wid})", {"lam_signedby": f"{ct['fullname']} ({ct.get('jobtitle')}) {when[:16]} via {channel}"[:100]})
    audit_log("Field Service Agent", "CustomerSignature", {"lam_workorder": ("msdyn_workorders", wid)},
              {"signer": ct["fullname"], "role": ct.get("jobtitle"), "roleSource": "contact record (server)", "at": when, "channel": channel},
              {"status": "Signed"}, f"WO {wo}: service report signed by {ct['fullname']} ({ct.get('jobtitle')}) {when} via {channel}.")
    bl = _q(f"lam_integrationlogs?$select=lam_request&$filter=_lam_workorder_value eq {wid} and lam_operation eq 'BillingSettlement'&$orderby=createdon desc&$top=1")
    doc = json.loads(bl[0].get("lam_request") or "{}") if bl else {}
    audit_log("SAP S/4HANA", "BillingBlockRelease", {"lam_workorder": ("msdyn_workorders", wid)},
              {"workOrder": wo, "billingBlock": U53_BLOCK, "release": "customer sign-off", "signer": ct["fullname"], "lines": doc.get("lines")},
              {"status": "Released"}, f"WO {wo}: billing block released after customer sign-off by {ct['fullname']}; invoice can be created.")
    _done(log_id, base[0] + " SAP billing block released.", base[1])


# ---- P11: agent decisions written while a 5.3 review WO is still being proposed say "Review", not "Not Covered".
# fs_proposewo writes them before the missing contract link is found and the agent pane draws each row once.
_u53_prev_agent_action = agent_action
_U53_REVIEW_AGENTS = (AGENT_ENTITLEMENT, AGENT_TROUBLE, AGENT_WOGEN)


def _u53_review_text(name, agent, out, case_id, wo_id):
    if agent not in _U53_REVIEW_AGENTS or "Not Covered" not in f"{name} {out if isinstance(out, str) else ''}":
        return name, out
    aid, when = None, dt.date.today()
    if case_id:
        c = dv("GET", f"incidents({case_id})?$select=_lam_asset_value,createdon")
        aid, when = c.get("_lam_asset_value"), _dtp(c["createdon"]).date()
    if not aid and wo_id:
        aid = dv("GET", f"msdyn_workorders({wo_id})?$select=_msdyn_customerasset_value").get("_msdyn_customerasset_value")
    if _u53_eq_of_asset(aid) != U53_REVIEW or not _s5_link_gap(aid, when):
        return name, out
    name = name.replace("-> Not Covered", "-> Review")
    if isinstance(out, str):
        out = out.replace("Not Covered / Billable", "Coverage unresolved / entitlement review")
        out = out.replace("Not Covered -> Billable", "coverage unresolved -> entitlement review")
        out = re.sub(r"(?:Coverage )?Not Covered(?: \([^)]*\))?", "coverage unresolved: entitlement review (contract link missing)", out)
    return name, out


def agent_action(name, agent, inp, out, conf, case_id=None, wo_id=None, *a, **k):
    try:
        name, out = _u53_review_text(name, agent, out, case_id, wo_id)
    except Exception:
        logging.exception("u53 review wording skipped for %s", name)
    return _u53_prev_agent_action(name, agent, inp, out, conf, case_id, wo_id, *a, **k)


# ---- P11: resolve the entitlement review with a typed reason
_u53_prev_resolve = INTERNAL["fsagent.resolveentitlement"]


def u53_resolveentitlement(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    if _u53_eq_of_asset(w.get("_msdyn_customerasset_value")) != U53_REVIEW:
        return _u53_prev_resolve(log_id, log)
    rq = _s5_req(log)
    reason = (rq.get("reason") or "").strip()
    if not reason:
        return _done(log_id, "Type the reason for the resolution.", failed=True)
    base = _s5_deferred(_u53_prev_resolve, log_id, log)
    if not base:
        return
    who, when = _who(log), _u53_now()
    _s5_note(w["msdyn_workorderid"], f"Entitlement resolution by {who}", f"Decision: {rq.get('decision') or 'link'}. Reason: {reason}. {when}.")
    audit_log("Field Service Agent", "EntitlementResolution", {"lam_workorder": ("msdyn_workorders", w["msdyn_workorderid"])},
              {"workOrder": w["msdyn_name"], "decision": rq.get("decision") or "link", "reason": reason, "by": who, "at": when},
              {"status": "Resolved"}, f"WO {w['msdyn_name']}: entitlement review resolved by {who} {when}: {reason}")
    _done(log_id, f"Resolved by {who} ({reason}). " + base[0], base[1])


INTERNAL.update({
    "fsagent.proposewo": u53_proposewo,
    "fsagent.acceptwo": _u53_guard(INTERNAL["fsagent.acceptwo"], "scheduled"),
    "fsagent.releaseschedule": _u53_guard(INTERNAL["fsagent.releaseschedule"], "released for scheduling"),
    "fsagent.overrideassign": _u53_guard(INTERNAL["fsagent.overrideassign"], "assigned"),
    "fsagent.customerauth": u53_customerauth,
    "fsagent.scopechange": u53_scopechange,
    "fsagent.scopedecision": u53_scopedecision,
    "fsagent.settle": u53_settle,
    "fsagent.servicereport": u53_servicereport,
    "fsagent.sendforsignoff": u53_sendforsignoff,
    "fsagent.signoff": u53_signoff,
    "fsagent.resolveentitlement": u53_resolveentitlement,
})


# ---- MyLam: authorize the estimate, open the report, sign
_u53_prev_pt_wo = _pt_wo


def _pt_wo(w):
    r = _u53_prev_pt_wo(w)
    aid = w.get("_msdyn_customerasset_value")
    # AY.3: no "next visit" on a 5.3 WO that is Completed or Posted
    if aid and aid in (_u53_asset_id(U53_PAID), _u53_asset_id(U53_REVIEW)) and (
            w.get("msdyn_systemstatus") in (690970003, 690970004) or r.get("status") in ("Completed", "Posted")):
        r["nextVisit"] = None
    if w.get("_msdyn_customerasset_value") and w.get("_msdyn_customerasset_value") == _u53_asset_id(U53_PAID):
        x = dv("GET", f"msdyn_workorders({w['msdyn_workorderid']})?$select=lam_customerauth,lam_costlimit,lam_customersignoff,lam_signedby,msdyn_systemstatus")
        au = x.get("lam_customerauth") or ""
        r["u53"] = {"woId": w["msdyn_workorderid"], "held": au.startswith(U53_HELD), "approval": au.startswith("Held for approval"),
                    "estimate": x.get("lam_costlimit"), "auth": _pt_cust(au), "signoffOpen": x.get("lam_customersignoff") == S5A_SIGN["Open"],
                    "signed": x.get("lam_customersignoff") == S5A_SIGN["Signed"], "signedBy": x.get("lam_signedby")}
        if r["u53"]["approval"]:
            total, est = _estimate(w["msdyn_workorderid"])
            r["u53"]["revised"] = {"total": total, "limit": float(x.get("lam_costlimit") or 0), "lines": [_pt_cust(s) for s in est.split("; ") if s]}
    return r


def _u53_pt_wo_of(acct, wid):
    w = dv("GET", f"msdyn_workorders({wid})?$select=msdyn_workorderid,msdyn_name,_msdyn_serviceaccount_value,_msdyn_customerasset_value,"
                  "_msdyn_servicerequest_value,lam_customerauth,lam_costlimit,lam_customersignoff,lam_signedby,lam_billingbasis,msdyn_systemstatus")
    if w.get("_msdyn_serviceaccount_value") != acct["accountid"]:
        raise PermissionError("work order not on your account")
    return w


def _u53_run(op, wid, request, cid=None):
    regarding = {"lam_workorder": ("msdyn_workorders", wid)}
    if cid:
        regarding["lam_incident"] = ("incidents", cid)
    lid = new_log("Field Service Agent", op, regarding, request, state=f"MyLam: {op}")["lam_integrationlogid"]
    process({"entity": "lam_integrationlog", "id": lid})
    g = dv("GET", f"lam_integrationlogs({lid})?$select=lam_logstatus,lam_businessstate")
    return g.get("lam_logstatus") == LOG["Completed"], g.get("lam_businessstate") or ""


_u53_prev_pt_get = _pt_get


def _pt_get(h, u):
    q = urllib.parse.parse_qs(u.query)
    if u.path == "/portal/sso" and q.get("wo"):
        cid, tok, wo = (q.get("c") or [""])[0].lower(), (q.get("t") or [""])[0], (q.get("wo") or [""])[0]
        import hmac
        if cid and hmac.compare_digest(tok, pt_link_token(cid)) and _pt_contact(cid)[0] and re.fullmatch(r"[0-9a-fA-F-]{36}", wo):
            _pt_signin(cid)
            return _pt_reply(h, 302, b"", "text/plain", [_pt_set_cookie(cid), ("Location", f"/portal?wo={wo}#cases")])
        return _pt_reply(h, 302, b"", "text/plain", [("Location", "/portal?e=link")])
    if u.path in ("/portal/api/report", "/portal/api/report.pdf"):
        cid = _pt_session(h)
        contact, acct = _pt_contact(cid) if cid else (None, None)
        if not contact:
            return _pt_reply(h, 401, {"error": "SIGN_IN"})
        wid = (q.get("wo") or [""])[0]
        if not re.fullmatch(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", wid):
            return _pt_reply(h, 400, {"error": "That record was not found on your account."})
        try:
            w = _u53_pt_wo_of(acct, wid)
        except PermissionError:
            return _pt_reply(h, 404, {"error": "That record was not found on your account."})
        lines, tot, basis, work = _u53_report(_wo(wid))
        req, role, why = _s5_signrule(_wo(wid))
        if u.path.endswith(".pdf"):
            pdf = _u53_pdf(f"Lam Research service report - WO {w['msdyn_name']}", ["Work performed:"] + [f"- {x}" for x in work] + ["", "Lines (USD):"]
                           + [f"- {l['text']}: {l['amount']:,.2f} {l['basis']}" for l in lines] + ["", f"Customer pays {tot['billable']:,.2f} USD."])
            return _pt_reply(h, 200, pdf, "application/pdf", [("Content-Disposition", f"inline; filename=Service report WO {w['msdyn_name']}.pdf")])
        return _pt_reply(h, 200, {"wo": w["msdyn_name"], "woId": wid, "work": work, "basis": basis, "totals": tot, "auth": _pt_cust(w.get("lam_customerauth")),
                                  "lines": [{"text": _pt_cust(l["text"]), "amount": l["amount"], "basis": l["basis"], "authorized": l.get("authorized")} for l in lines],
                                  "signoff": {"required": req, "role": role, "open": w.get("lam_customersignoff") == S5A_SIGN["Open"],
                                              "signed": w.get("lam_customersignoff") == S5A_SIGN["Signed"]}, "signedBy": w.get("lam_signedby"),
                                  "me": {"name": contact["fullname"]}})
    return _u53_prev_pt_get(h, u)


_u53_prev_pt_post = _pt_post
_U53_GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")


def _pt_post(h, u):
    if u.path not in ("/portal/api/case-authorize", "/portal/api/signoff", "/portal/api/case-scope"):
        return _u53_prev_pt_post(h, u)
    raw = h.rfile.read(min(int(h.headers.get("Content-Length") or 0), 600000))
    try:
        b = json.loads(raw or b"{}")
    except ValueError:
        return _pt_reply(h, 400, {"error": "Invalid request"})
    cid = _pt_session(h)
    contact, acct = _pt_contact(cid) if cid else (None, None)
    if not contact:
        return _pt_reply(h, 401, {"error": "SIGN_IN"})
    nf = {"error": "That record was not found on your account."}
    if u.path == "/portal/api/case-scope":
        # BW: the customer approves (PO + new limit) or declines (reason) the revised estimate held for approval
        wid, act = str(b.get("woId") or ""), str(b.get("action") or "")
        if not _U53_GUID.fullmatch(wid) or act not in ("approve", "decline"):
            return _pt_reply(h, 400, nf)
        try:
            w = _u53_pt_wo_of(acct, wid)
        except PermissionError:
            return _pt_reply(h, 404, nf)
        if not (w.get("lam_customerauth") or "").startswith("Held for approval"):
            return _pt_reply(h, 409, {"error": "There is no revised estimate waiting for your decision on this work order."})
        who = {"by": contact["fullname"], "contactId": contact["contactid"], "channel": "MyLam portal"}
        if act == "decline":
            reason = str(b.get("reason") or "").strip()[:500]
            if not reason:
                return _pt_reply(h, 400, {"error": "Tell us why you decline the extra scope."})
            ok, msg = _u53_run("ScopeDecision", wid, {"decision": "deny", "reason": reason, **who}, w.get("_msdyn_servicerequest_value"))
            if not ok:
                return _pt_reply(h, 409, {"error": _pt_cust(msg)})
            return _pt_reply(h, 200, {"ok": True, "message": "Extra scope declined. The authorized work continues within your limit."})
        po = str(b.get("po") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9-]{4,20}", po):
            return _pt_reply(h, 400, {"error": "Enter your PO number."})
        try:
            limit = float(b.get("limit"))
        except (TypeError, ValueError):
            return _pt_reply(h, 400, {"error": "Enter the new cost limit (USD)."})
        ok, msg = _u53_run("CustomerAuth", wid, {"po": po, "limit": limit, **who}, w.get("_msdyn_servicerequest_value"))
        if not ok:
            return _pt_reply(h, 409, {"error": _pt_cust(msg)})
        return _pt_reply(h, 200, {"ok": True, "message": f"Revised estimate approved: PO {po}, cost limit USD {limit:,.0f}. The extra work goes ahead."})
    if u.path == "/portal/api/case-authorize":
        case_id, po = str(b.get("caseId") or ""), str(b.get("po") or "").strip()
        if not _U53_GUID.fullmatch(case_id):
            return _pt_reply(h, 400, nf)
        if not re.fullmatch(r"[A-Za-z0-9-]{4,20}", po):
            return _pt_reply(h, 400, {"error": "Enter your PO number."})
        try:
            limit = float(b.get("limit"))
        except (TypeError, ValueError):
            return _pt_reply(h, 400, {"error": "Enter the cost limit (USD)."})
        c = dv("GET", f"incidents({case_id})?$select=_customerid_value,lam_caseid")
        if c.get("_customerid_value") != acct["accountid"]:
            return _pt_reply(h, 404, nf)
        ws = [x for x in _q(f"msdyn_workorders?$select=msdyn_workorderid,lam_customerauth,_msdyn_customerasset_value&$filter=_msdyn_servicerequest_value eq {case_id}")
              if (x.get("lam_customerauth") or "").startswith(U53_HELD)]
        if not ws:
            return _pt_reply(h, 409, {"error": "There is no estimate waiting for your authorization on this case."})
        ok, msg = _u53_run("CustomerAuth", ws[0]["msdyn_workorderid"], {"po": po, "limit": limit, "by": contact["fullname"],
                                                                         "contactId": contact["contactid"], "channel": "MyLam portal"}, case_id)
        if not ok:
            return _pt_reply(h, 409, {"error": _pt_cust(msg)})
        return _pt_reply(h, 200, {"ok": True, "message": f"Authorization accepted: PO {po}, cost limit USD {limit:,.0f}. The service team is scheduling the visit."})
    wid = str(b.get("woId") or "")
    png = str(b.get("png") or "")
    if not _U53_GUID.fullmatch(wid) or not png.startswith("data:image/png;base64,"):
        return _pt_reply(h, 400, {"error": "Sign in the box first."})
    try:
        w = _u53_pt_wo_of(acct, wid)
    except PermissionError:
        return _pt_reply(h, 404, nf)
    req, role, why = _s5_signrule(_wo(wid))
    jt = dv("GET", f"contacts({contact['contactid']})?$select=jobtitle").get("jobtitle") or ""
    if req and role and jt.lower() != role.lower():
        audit_log("Field Service Agent", "SignOffRefused", {"lam_workorder": ("msdyn_workorders", wid)},
                  {"signer": contact["fullname"], "role": jt, "required": role, "channel": "MyLam portal"}, {"status": "Refused"},
                  f"WO {w['msdyn_name']}: MyLam sign-off by {contact['fullname']} ({jt or 'no role'}) refused; the {role} signs.")
        return _pt_reply(h, 403, {"error": f"Only your {role} can sign this service report."})
    ok, msg = _u53_run("SignOff", wid, {"signer": contact["fullname"], "role": jt, "png": png, "contactId": contact["contactid"],
                                        "channel": "MyLam portal"}, w.get("_msdyn_servicerequest_value"))
    if not ok:
        return _pt_reply(h, 409, {"error": _pt_cust(msg)})
    # CQ: only say "closed" when SignOff actually closed (posted) the work order; never name the internal hold to the customer
    closed = dv("GET", f"msdyn_workorders({wid})?$select=msdyn_systemstatus").get("msdyn_systemstatus") == S5A_WO_CLOSED
    return _pt_reply(h, 200, {"ok": True, "closed": closed, "message": "Thank you. The service report is signed and the work order is closed." if closed else
                              "Thank you. The service report is signed. Lam closes the work order once the last open step is done."})


_U53_JS = r"""
const u53m=v=>"USD "+Math.round(v||0).toLocaleString();
function u53row(c){const u=c.wo.u53;let h=`<tr class="sub"><td></td><td colspan="6">`;
 if(u.held)h+=`<div class="alert amber" style="margin:0 0 6px"><b>Estimate ${u53m(u.estimate)} is waiting for your authorization.</b> Not covered: billable.</div>Your PO <input style="width:150px" id="u53po_${u.woId}" placeholder="PO number"> Cost limit (USD) <input style="width:110px" id="u53lim_${u.woId}" value="${Math.round(u.estimate||0)}"> <button class="p" data-u53auth="${c.id}" data-wo="${u.woId}">Authorize estimate</button>`;
 else if(u.auth)h+=`<span class="small">Authorization: ${esc(u.auth)}</span>`;
 if(u.approval&&u.revised){const v=u.revised,o=v.total-v.limit;h+=`<div class="alert amber" style="margin:6px 0"><b>Revised estimate ${u53m(v.total)} (+${u53m(o).slice(4)} over your ${u53m(v.limit).slice(4)} limit).</b> Our engineer found extra work on site; work within your limit continues.</div>
  <div class="small" style="margin-bottom:6px">${v.lines.map(l=>`&middot; ${esc(l)}`).join("<br>")}</div>
  Your PO <input style="width:140px" id="u53rpo_${u.woId}" placeholder="PO number"> New cost limit (USD) <input style="width:110px" id="u53rlim_${u.woId}" value="${Math.round(v.total)}"> <button class="p" data-u53scope="approve" data-wo="${u.woId}">Approve with PO</button>
  <div style="margin-top:6px">Or decline the extra scope: <input style="width:260px" id="u53rwhy_${u.woId}" placeholder="Reason"> <button class="s" data-u53scope="decline" data-wo="${u.woId}">Decline</button></div>`}
 if(u.signoffOpen||u.signed)h+=`<div style="margin-top:6px">${u.signed?`<span class="pill green">Signed</span> ${esc(u.signedBy||"")}`:"<b>Your service report is ready for sign-off.</b>"} <button class="s" data-u53rep="${u.woId}">Open the report</button><div id="u53r_${u.woId}"></div></div>`;
 return h+"</td></tr>"}
function u53pad(cv){const x=cv.getContext("2d");let d=false;cv.dataset.ink="";x.lineWidth=2.2;x.lineCap="round";
 const p=e=>{const r=cv.getBoundingClientRect();return[(e.clientX-r.left)*cv.width/r.width,(e.clientY-r.top)*cv.height/r.height]};
 cv.onpointerdown=e=>{d=true;const q=p(e);x.beginPath();x.moveTo(q[0],q[1])};cv.onpointermove=e=>{if(!d)return;const q=p(e);x.lineTo(q[0],q[1]);x.stroke();cv.dataset.ink="1"};
 cv.onpointerup=cv.onpointerleave=()=>d=false}
async function u53open(id){const el=$("#u53r_"+id);el.innerHTML=`<p class="muted small">Loading the report...</p>`;try{const r=await api("report?wo="+id);
 let t=`<div class="panel" style="margin-top:6px"><h3>Service report WO ${esc(r.wo)}</h3><div class="small">Work performed: ${r.work.map(esc).join("; ")}</div><table><tr><th>Line</th><th>USD</th><th>Basis</th></tr>`+
 r.lines.map(l=>`<tr><td>${esc(l.text)}</td><td>${Number(l.amount).toLocaleString(undefined,{minimumFractionDigits:2})}</td><td>${esc(l.basis)}${l.authorized?` <span class="small muted">(${esc(l.authorized)})</span>`:""}</td></tr>`).join("")+
 `</table><p>Total ${u53m(r.totals.billable)} &middot; ${esc(r.auth||"")} &middot; <a href="/portal/api/report.pdf?wo=${id}" target="_blank">PDF</a></p>`;
 if(r.signoff.signed)t+=`<div class="alert ok">Signed: ${esc(r.signedBy||"")}</div>`;
 else if(r.signoff.open)t+=`<p class="small">Sign as ${esc(r.me.name)} (${esc(r.signoff.role)} signature required)</p><canvas id="u53pad_${id}" width="520" height="120" style="border:1px dashed #999;border-radius:8px;background:#fff;touch-action:none;max-width:100%"></canvas><br><button class="p" id="u53sign_${id}">Sign the report</button>`;
 el.innerHTML=t+"</div>";const cv=$("#u53pad_"+id);if(cv){u53pad(cv);$("#u53sign_"+id).onclick=async()=>{if(!cv.dataset.ink){alert("Sign in the box first.");return}
  const b=$("#u53sign_"+id);b.disabled=true;try{const s=await api("signoff",{woId:id,png:cv.toDataURL("image/png")});alert(s.message);await load()}catch(e){alert(e.message);b.disabled=false}}}}catch(e){el.innerHTML=`<div class="alert">${esc(e.message)}</div>`}}
function u53bind(){document.querySelectorAll("[data-u53auth]").forEach(b=>b.onclick=async()=>{const w=b.dataset.wo;b.disabled=true;try{const r=await api("case-authorize",{caseId:b.dataset.u53auth,po:$("#u53po_"+w).value,limit:Number($("#u53lim_"+w).value)});alert(r.message);await load()}catch(e){alert(e.message);b.disabled=false}});
 document.querySelectorAll("[data-u53scope]").forEach(b=>b.onclick=async()=>{const w=b.dataset.wo,ap=b.dataset.u53scope=="approve";
  if(!ap&&!$("#u53rwhy_"+w).value.trim()){alert("Tell us why you decline the extra scope.");return}
  b.disabled=true;try{const r=await api("case-scope",ap?{woId:w,action:"approve",po:$("#u53rpo_"+w).value,limit:Number($("#u53rlim_"+w).value)}:{woId:w,action:"decline",reason:$("#u53rwhy_"+w).value});alert(r.message);await load()}catch(e){alert(e.message);b.disabled=false}});
 document.querySelectorAll("[data-u53rep]").forEach(b=>b.onclick=()=>u53open(b.dataset.u53rep));
 const q=new URLSearchParams(location.search).get("wo");if(q&&document.querySelector(`[data-u53rep="${q}"]`)&&!window.u53auto){window.u53auto=1;u53open(q)}}
/* AY.1: the Service cases page re-reads its list when the window regains focus and every 30 s (5.3 rows only; never while typing or signing) */
function u53busy(){const a=document.activeElement;return[...document.querySelectorAll('[id^="u53r_"]')].some(e=>e.innerHTML)||(a&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))
 ||[...document.querySelectorAll('[id^="u53po_"],[id^="po_"],[id^="u53rpo_"],[id^="u53rwhy_"]')].some(i=>i.value)}
let u53busyRefresh=false;
async function u53refresh(){if(u53busyRefresh||TAB!="cases"||!D||document.hidden||!D.cases.some(c=>c.wo&&c.wo.u53)||u53busy())return;u53busyRefresh=true;
 try{const n=await api("data");if(TAB!="cases"||u53busy())return;const same=JSON.stringify(n.cases)==JSON.stringify(D.cases);D=n;if(!same){const y=scrollY;render();scrollTo(0,y)}}catch(e){}finally{u53busyRefresh=false}}
setInterval(u53refresh,30000);addEventListener("focus",u53refresh);document.addEventListener("visibilitychange",()=>{if(!document.hidden)u53refresh()});
function bindRows(){u53bind();"""

_u53_anchor1 = 'Add PO</button></td></tr>`});return h+"</table>"}'
_u53_anchor2 = "function bindRows(){"
if _u53_anchor1 in PT_HTML and _u53_anchor2 in PT_HTML:
    PT_HTML = PT_HTML.replace(_u53_anchor1, 'Add PO</button></td></tr>`;if(full&&c.wo&&c.wo.u53)h+=u53row(c)});return h+"</table>"}', 1)
    PT_HTML = PT_HTML.replace(_u53_anchor2, _U53_JS.strip("\n"), 1)
else:
    logging.error("u53: MyLam SPA anchors not found; portal authorize/sign UI not installed")
