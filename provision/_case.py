import json
def cid(caseid):
    r = page.evaluate("""async (c) => { const r = await fetch("/api/data/v9.2/incidents?$select=incidentid&$filter=lam_caseid eq '" + c + "'"); return (await r.json()).value; }""", caseid)
    return r[0]["incidentid"]
def opencase(caseid):
    go("pagetype=entityrecord&etn=incident&id=" + cid(caseid), 10)
    page.get_by_role("tab", name="Spares Fulfilment").click()
    time.sleep(8)
    return page.frame_locator("#WebResource_gaps4_console")
go("pagetype=entitylist&etn=incident", 5)
c = opencase("SP-4001")
print(c.locator("body").inner_text()[:3000])
shot("s46_sp4001_case")
