import time
wr()
fl = page.frame_locator("#FullPageWebResource0")
def runem(em):
    fl.locator(f'button[data-em="{em}"]').click(timeout=60000)
    t0 = time.time(); txt = ""
    while time.time() - t0 < 260:
        time.sleep(3)
        try:
            txt = fl.locator("#run").inner_text(timeout=5000)
        except Exception:
            continue
        if "Done" in txt or "Failed" in txt or "Still running" in txt:
            break
    print(em, round(time.time()-t0), "|", txt.replace("\n", " ")[:400])
    time.sleep(3)
for em in ["EM-%d" % i for i in range(27,33)]:
    runem(em)
    try: shot("s4_" + em.replace("-","").lower() + "_run")
    except Exception as e: print('shot fail', e)


