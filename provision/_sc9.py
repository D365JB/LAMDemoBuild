page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entityrecord&etn=lam_fieldchange&id=de17fad0-89e7-f111-84ea-0022480b1d3e", 12)
fr = page.frame_locator("#WebResource_lam_fcsec_hero")
fr.locator("#ext").click()
for i in range(60):
    time.sleep(4)
    t = fr.locator("body").inner_text()
    if "Approve and apply" in t and "Checking open orders" not in t: break
time.sleep(4)
print(fr.locator("body").inner_text()[-2500:])
shot("s48_ln4402_affected_cases")
