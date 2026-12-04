exec(open("_caselib.py", encoding="utf-8-sig").read())
page.set_default_navigation_timeout(90000)
def act(fr, sel):
    fr.locator(sel).first.click()
    for i in range(160):
        t = fr.locator("#run").inner_text() if fr.locator("#run").count() else ""
        if any(k in t for k in ("Done", "Failed", "Still running")): break
        time.sleep(1.5)
    print("   RUN:", t.replace("\n", " | ")[:600])
    time.sleep(6)
page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entitylist&etn=incident", 8)
fr = opencase("1235"); shot("s49_778700_delay")
act(fr, "button[data-s='778700'][data-e='delivered']"); fr = opencase("1235"); shot("s49_778700_delivered")
fr = opencase("SP-4018"); act(fr, "#close"); fr = opencase("SP-4018"); shot("s49_sp4018_closed")
fr = opencase("SP-4013"); act(fr, "#close"); fr = opencase("SP-4013"); shot("s49_sp4013_close_blocked")
