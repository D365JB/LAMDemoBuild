exec(open("_caselib.py", encoding="utf-8-sig").read())
def act(fr, sel):
    fr.locator(sel).first.click()
    for i in range(160):
        t = fr.locator("#run").inner_text() if fr.locator("#run").count() else ""
        if any(k in t for k in ("Done", "Failed", "Still running")): break
        time.sleep(1.5)
    print("   RUN:", t.replace("\n", " | ")[:600])
    time.sleep(6)
    return t
page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entitylist&etn=incident", 8)
fr = opencase("1235")
print(fr.locator("text=Decisions").first.locator("xpath=..").inner_text()[:800])
if fr.locator("button[data-a='1']").count(): act(fr, "button[data-a='1']")
shot("s48_1235_fee_approved")
fr = opencase("SP-4002")
for k in range(3):
    if not fr.locator("button[data-a='1']").count(): break
    act(fr, "button[data-a='1']"); fr = opencase("SP-4002")
shot("s46_sp4002_extend_price_approved")
fr = opencase("1234")
for ev, nm in (("intransit","s49_778700_intransit"),("delay","s49_778700_delay"),("delivered","s49_778700_delivered")):
    sel = "button[data-s='778700'][data-e='%s']" % ev
    if fr.locator(sel).count(): act(fr, sel); fr = opencase("1234"); shot(nm)
    else: print("no btn", ev)
fr = opencase("SP-4018")
act(fr, "#ship"); fr = opencase("SP-4018"); shot("s49_sp4018_shipped")
act(fr, "#close"); fr = opencase("SP-4018"); shot("s49_sp4018_closed")
fr = opencase("1234"); act(fr, "#close"); fr = opencase("1234"); shot("s49_1234_close_blocked")
