exec(open("_caselib.py", encoding="utf-8-sig").read())
def act(fr, sel):
    fr.locator(sel).first.click()
    for i in range(160):
        t = fr.locator("#run").inner_text() if fr.locator("#run").count() else ""
        if any(k in t for k in ("Done", "Failed", "Still running")): break
        time.sleep(1.5)
    print("   RUN:", t.replace("\n", " | ")[:500])
    time.sleep(6)
    return t
page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entitylist&etn=incident", 8)
plan = [("SP-4007","s47_sp4007_credit_approved"),("SP-4009","s47_sp4009_trade_cleared"),("SP-4011","s47_sp4011_md_approved"),
        ("SP-4004","s47_sp4004_link_approved"),("SP-4001","s46_sp4001_fru_approved"),("1235","s48_1235_fee_approved"),
        ("SP-4014","s48_sp4014_escalation_decided"),("SP-4017","s48_sp4017_supplier_decided")]
for cs, nm in plan:
    print("==", cs)
    try:
        fr = opencase(cs)
        n = fr.locator("button[data-a='1']").count()
        print("  approvals:", n)
        if n: act(fr, "button[data-a='1']")
        shot(nm)
    except Exception as e: print("  ERR", e)

