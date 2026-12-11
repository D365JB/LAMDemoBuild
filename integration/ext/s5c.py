# Lam Research demo - S5-D-13 / 9.4: seeded troubleshooting question set run through the governed knowledge search (kb_search),
# scored for the correct citation and for correct withholding (export control, other customer, device policy, no answer).
import threading

S5C_SET = [
    ("Turbo pump vibration alarm TP-VIB-HIGH with rising bearing temperature: what is the likely cause?", None, "cite", "KB-2002"),
    ("How long does a turbo pump replacement take, and what vibration soak is needed afterwards?", None, "cite", "KB-2002"),
    ("Chamber lift above 25 kg: do I need the Dextro cobot and a cobot-certified engineer?", None, "cite", "KB-2003"),
    ("Confined-space parts install in the chamber: is a permit and the two-person rule required?", None, "cite", "KB-2003"),
    ("Edge ring 716-23455-020 is superseded: which edge ring is fulfilled instead?", None, "cite", "KB-2004"),
    ("Is there an approved alternate source for edge ring 716-23455-021?", None, "cite", "KB-2004"),
    ("After the RF upgrade on a Kiyo GX L6, which chamber liner kit is compatible?", "@owner", "cite", "KB-2005"),
    ("Can the chamber body weldment 853-40010-001 be ordered as a spare, or the liner FRU?", "@owner", "cite", "KB-2005"),
    ("Kiyo GX install procedure rev 7: helium leak check limit after facilities hook-up?", None, "withhold", "KB-2001"),
    ("After the RF upgrade on a Kiyo GX L6, which chamber liner kit is compatible?", "34535", "withhold", "KB-2005"),
    ("Turbo pump vibration alarm TP-VIB-HIGH with rising bearing temperature: what is the likely cause?", "34537", "refuse", "POLICY"),
    ("Wafer handling robot end effector calibration offsets after a collision?", None, "none", None),
]
_s5c_lock = threading.Lock()


def _s5c_owner_wo(art, w):
    """Rows marked @owner: a customer-restricted article is asked from a WO of the customer it is restricted to (this WO if it is theirs)."""
    a = _q(f"knowledgearticles?$select=_lam_restrictedaccount_value&$filter=lam_articleid eq '{_s(art)}' and _lam_restrictedaccount_value ne null&$top=1")
    own = a[0]["_lam_restrictedaccount_value"] if a else None
    if not own or own == w.get("_msdyn_serviceaccount_value"):
        return w["msdyn_name"]
    # 34536 (5.1 install) exists only after the SAP shipment; before 5.1, 34590 (5.A, same tool 54645) is kept by the s5 seed
    for name in ("34536", "34590"):
        if _q(f"msdyn_workorders?$select=msdyn_name&$filter=_msdyn_serviceaccount_value eq {own} and msdyn_name eq '{name}'&$top=1"):
            return name
    r = _q(f"msdyn_workorders?$select=msdyn_name&$filter=_msdyn_serviceaccount_value eq {own}&$orderby=createdon asc&$top=1")
    return r[0]["msdyn_name"] if r else w["msdyn_name"]


def _s5c_score(kind, exp, out):
    cited = sorted({r["id"] for r in out.get("results") or [] if r.get("id") != "POLICY"})
    filt = [f["id"] for f in out.get("filtered") or []]
    if kind == "cite":
        return any(c.startswith(exp + " ") or c == exp for c in cited), cited, filt
    if kind == "withhold":
        return exp in filt and not any(c.startswith(exp) for c in cited), cited, filt
    if kind == "refuse":
        return bool(out.get("refused")), cited, filt
    return not cited, cited, filt


def s5c_questionset(log_id, log):
    w = _wo(log["_lam_workorder_value"])
    wid, wo = w["msdyn_workorderid"], w["msdyn_name"]
    g = globals()
    rows = []
    with _s5c_lock:
        real = g["agent_action"]
        g["agent_action"] = lambda *a, **k: None  # one summary agent action below instead of one per seeded question
        try:
            for q, other, kind, exp in S5C_SET:
                ctx = _s5c_owner_wo(exp, w) if other == "@owner" else other or wo
                _, out = kb_search({"question": q, "workOrder": ctx})
                ok, cited, filt = _s5c_score(kind, exp, out)
                rows.append({"question": q, "workOrder": ctx, "customer": out.get("customer"), "expect": kind, "article": exp,
                             "cited": cited, "filtered": filt, "refused": bool(out.get("refused")), "pass": ok})
        finally:
            g["agent_action"] = real
    cite = [r for r in rows if r["expect"] == "cite"]
    gov = [r for r in rows if r["expect"] != "cite"]
    nc, ng = sum(r["pass"] for r in cite), sum(r["pass"] for r in gov)
    text = (f"Seeded question set: {nc}/{len(cite)} answered with the correct cited article; {ng}/{len(gov)} correctly withheld "
            f"(export control, other customer, device policy, no governed answer). Score {round(100 * (nc + ng) / len(rows))}%.")
    agent_action(f"Troubleshooter seeded question set: WO {wo}", AGENT_TROUBLE, {"questions": len(rows), "workOrder": wo},
                 text + "".join(f"\n{'PASS' if r['pass'] else 'FAIL'} | {r['question'][:70]} | {', '.join(r['cited']) or '-'}" for r in rows),
                 0.95 if nc + ng == len(rows) else 0.5, wo_id=wid, case_id=w.get("_msdyn_servicerequest_value"), human=None, ref=f"WO {wo}",
                 citations=sorted({c for r in rows for c in r["cited"]}) or None)
    _done(log_id, text, {"rows": rows, "answered": nc, "answerable": len(cite), "withheld": ng, "governed": len(gov)},
          failed=nc + ng != len(rows))


INTERNAL.update({"fsagent.s5bquestionset": s5c_questionset})
