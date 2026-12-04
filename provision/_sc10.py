page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entityrecord&etn=lam_fieldchange&id=de17fad0-89e7-f111-84ea-0022480b1d3e", 25)
fr = page.frame_locator("#WebResource_lam_fcsec_hero")
for i in range(20):
    t = fr.locator("body").inner_text()
    if "Affected open" in t and "Checking" not in t[t.find("Affected open"):][:300]: break
    time.sleep(2)
print(t[t.find("Affected open"):][:700])
try: fr.locator("#aff").evaluate("e=>e.scrollIntoView()")
except Exception as e: print("noscroll", e)
time.sleep(2)
shot("s48_ln4402_affected_cases")
