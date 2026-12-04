import json
def cid(caseid):
    r = page.evaluate("""async (c) => { const r = await fetch("/api/data/v9.2/incidents?$select=incidentid&$filter=lam_caseid eq '" + c + "'"); return (await r.json()).value; }""", caseid)
    return r[0]["incidentid"]
def opencase(caseid):
    go("pagetype=entityrecord&etn=incident&id=" + cid(caseid), 10)
    page.get_by_role("tab", name="Spares Fulfilment").click()
    fr = page.frame_locator("#WebResource_gaps4_console")
    try: fr.locator("text=Validation results").first.wait_for(timeout=45000)
    except Exception: print("slow console", caseid)
    time.sleep(2)
    return fr


