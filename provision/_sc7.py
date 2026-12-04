exec(open("_caselib.py", encoding="utf-8-sig").read())
page.set_viewport_size({"width": 1600, "height": 2300})
go("pagetype=entitylist&etn=incident", 6)
shots = [("SP-4008","s47_sp4008_other_continues"),("SP-4011","s47_sp4011_md_override")] or [("SP-4002","s46_sp4002_xlsx_ext_price"),("BL-678678","s46_bl678678_blanket"),("SP-4003","s46_sp4003_multishipto"),
 ("SP-4004","s47_sp4004_unlinked"),("SP-4005","s47_sp4005_overlap"),("SP-4006","s47_sp4006_expired"),("SP-4007","s47_sp4007_credithold"),
 ("SP-4008","s47_sp4008_other_continues"),("SP-4009","s47_sp4009_trade"),("SP-4010","s47_sp4010_expedite_rejected"),("SP-4011","s47_sp4011_md_override"),
 ("SP-4012","s47_sp4012_date_rule"),("1234","s48_1234_cancel_change_shipped"),("1235","s48_1235_noncancel_fee"),("SP-4013","s48_sp4013_shortage"),
 ("SP-4015","s48_sp4015_shared_shortage"),("SP-4016","s48_sp4016_routine_supply"),("SP-4017","s48_sp4017_dormant"),("SP-4018","s48_sp4018_expedite")]
import io
out = io.open("_casetext.txt", "a", encoding="utf-8")
for c, n in shots:
    try:
        fr = opencase(c)
        txt = fr.locator("body").inner_text()
        out.write("\n\n===== " + c + "\n" + txt); out.flush()
        shot(n)
    except Exception as e:
        print("FAIL", c, e)
out.close()


