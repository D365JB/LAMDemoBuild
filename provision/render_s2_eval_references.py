"""Render disclosed reference panels for the evaluation deck; never calls forge.

Run from the repository root:
    python provision\\render_s2_eval_references.py --output .deck-s2-eval\\references

These are documentation schematics, not UI captures or proof of a live run.
The deck's editable slide text and presenter notes are maintained separately.
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SELECTED_POS = (
    "4500098765", "4500098766", "4500098768", "4500098769", "4500098770",
    "4500098771", "4500098772", "4500098773", "4500098778", "4500099120",
)


PANELS = {
    112: ("Strategic 90001 | live booked roll-up", [
        ("SCENE 1 | PRESERVED", "FID 23462 / EV-23462. Historical zero PO 4500099130 / BK-23462-01; buy-out PO 4500099120 / BK-23462-02 ($9.9M)."),
        ("READ THE LIVE TOTAL", "Sum contributing bookings once. Do not add deal values again. The total depends on which scenes have run."),
        ("SCENE 2 | SEPARATE CONTRIBUTION", "FID 23469 adds another $9.9M only when its own buy-out books. No reset between Scenarios 1 and 2."),
    ]),
    249: ("Strategic 90001 | commercial variants", [
        ("SAME STRATEGIC OPPORTUNITY", "Customer 100245 / Fab 1. Create each transaction from strategic 90001; read the live booked total, not a fixed cross-scenario amount."),
        ("DEDICATED SCENE 2 CHAINS", "Reliant 23468 / 400134_v1 ($6M). Evaluation buy-out 23469 / 400135_v1 ($9.9M), separate from Scene 1."),
        ("EVALUATION BRANCHES", "23464: $9.5M, extension / overdue. 23466: decline / return. 23469: buy-out adds $9.9M once. Other Scene 2 branches are unchanged."),
    ]),
    280: ("EV-23464 | keep this tool in evaluation", [
        ("ZERO-VALUE RELEASE", "PO 4500098775 / BK-23464-01: booking + validation + shipping approval release the no-charge evaluation order."),
        ("DO NOT CHANGE OUTCOME HERE", "23464 stays in evaluation for extension to 2027-07-31 and the overdue check in Scene 2.3b."),
        ("SEPARATE BRANCHES", "Use EV-23469 for buy-out and EV-23466 for failed-acceptance return. Do not consume the buy-out in Scene 2.3a."),
    ]),
    282: ("Evaluation branch map | Customer 100245", [
        ("EV-23464 | EXTENSION / OVERDUE", "Start on this Evaluation tab. Window ends 2027-06-30; later extend to 2027-07-31. Keep the outcome undecided."),
        ("EV-23466 | DECLINE / RETURN", "Existing branch: Upside, slotting and shipping Pending. Demonstrate gates in any order and failed-acceptance return."),
        ("EV-23469 | DEDICATED BUY-OUT", "400135_v1 Accepted, $9.9M. Historical 4500099135 / BK-23469-01 at $0; buy-out 4500099136 starts Received. Lam-owned."),
    ]),
    283: ("EV-23466 | Product Group declines slotting", [
        ("ACTION", "Product Group declines slotting > Confirm."),
        ("EXPECTED STATE", "FID 23466 moves from Upside to Lost. EVAL-AUTOCAT governs the forecast change."),
        ("BRANCH BOUNDARY", "This is the existing 23466 branch. It does not book the dedicated 23469 buy-out."),
    ]),
    284: ("FID 23466 | forecast reads the same record", [
        ("OPEN OPPORTUNITY", "Use Open Opportunity 23466 from the evaluation card header."),
        ("EXPECTED STATE", "Forecast Lost with the recorded slotting-decline risk."),
        ("TRACEABILITY", "The evaluation asset, opportunity and forecast share the same branch; no re-keying."),
    ]),
    285: ("EV-23466 | existing return-branch reset", [
        ("LOCAL BRANCH ACTION", "On EV-23466 only: Reset this evaluation > Confirm, as the existing return-branch demonstration requires."),
        ("EXPECTED STATE", "23466 returns to Upside, gates Pending, its PO back in the inbox. Acceptance / outcome / RMA are cleared."),
        ("NOT A SCENARIO RESET", "Never use Presenter Reset Scenario 2 or Reset demo mid-sequence: those broad resets rewind Scene 1."),
    ]),
    286: ("EV-23466 | shipping before booking", [
        ("ACTION", "Approve shipping > Confirm."),
        ("EXPECTED HOLD", "Shipping approved before booking. Release still waits; slotting Pending, forecast stays Upside."),
        ("RULES", "Separate slotting and shipping approvals; the missing gate is visible rather than bypassed."),
    ]),
    287: ("EV-23466 | zero-value intake", [
        ("ACTION", "PO Intake: 4500099132 > Confirm."),
        ("EXPECTED BOOKING", "BK-23466-01 booked at $0; not released yet."),
        ("RELEASE GATE", "REL-EVAL: slotting approval Pending. Shipping approval alone cannot release the tool."),
    ]),
    288: ("EV-23466 | final gate releases evaluation", [
        ("ACTION", "Approve slotting > Confirm."),
        ("EXPECTED ORDER", "Generated SAP evaluation order, $0, PO 4500099132, REL-EVAL. Read the resulting reference live."),
        ("GOVERNED RELEASE", "Booking, validation and shipping approval are all satisfied. AUTO-SLOTTING / AUTO-SHIPPING are configurable rules."),
    ]),
    289: ("EV-23466 | failed acceptance", [
        ("ACTION", "Tool fails acceptance: return (RMA) > Confirm."),
        ("EXPECTED STATE", "Acceptance Failed; outcome Return; forecast Lost."),
        ("RETURN REFERENCE", "Read the generated RMA live. Existing failed-acceptance branch remains on 23466."),
    ]),
    290: ("EV-23466 | return integration trail", [
        ("SAP EvalReturn", "Generated return order / RMA plus pickup and de-install task."),
        ("FORECAST PROPAGATION", "Kinaxis ForecastUpdate > Workday Adaptive ForecastPublish."),
        ("EVIDENCE", "Inspect Integration activity for actual run results and references. This panel is not execution evidence."),
    ]),
    291: ("EV-23464 | evaluation terms and ownership", [
        ("QUOTES", "400132_v1 / 400133_v1: existing $9.5M evaluation quotes."),
        ("TERMS", "Evaluation terms state that Lam Research retains ownership during evaluation."),
        ("OTHER BRANCH", "The dedicated buy-out uses EV-23469 / Accepted 400135_v1 ($9.9M), not these quotes."),
    ]),
    292: ("Quote 400132_v1 | configured as a new tool", [
        ("OPEN QUOTE", "Lam Version & Pricing on 400132_v1."),
        ("CONFIGURATION", "Kiyo GX, L6, 6 PMs. Existing 23464 evaluation branch."),
        ("PRICING", "List $12.5M > final $9.5M. No change to the 23464 branch."),
    ]),
    293: ("EV-23464 | extend the evaluation window", [
        ("ACTION", "Extend window to 2027-07-31 > Confirm."),
        ("EXPECTED RECORD", "Original window 2027-06-30; extension recorded to 2027-07-31."),
        ("KEEP THE BRANCH OPEN", "23464 stays in evaluation for the overdue demonstration. Buy-out runs separately on 23469."),
    ]),
    294: ("EV-23464 | overdue decision required", [
        ("ACTION", "Run overdue check (demo clock) > Confirm."),
        ("EXPECTED STATE", "Window ended 2027-07-31; demo clock 2027-08-15: 15 days overdue."),
        ("FOLLOW-UP", "Decision task created; forecast risk visible on the opportunity. No buy-out on 23464."),
    ]),
    295: ("EV-23469 | dedicated buy-out intake", [
        ("RECEIVED | BEFORE INTAKE", "PO 4500099136, Accepted 400135_v1, $9.9M. Passed / Buy-out; signed ACC-23469-01. Customer 100245 / Fab 1; Lam-owned."),
        ("ACTION > EXPECTED RESULT", "PO Intake: 4500099136 > Confirm. BKP-EVAL-2 checks certificate + buy-out PO; BK-23469-02 Released, $9.9M, ownership transfers."),
        ("HISTORICAL ZERO PASS", "PO 4500099135 / BK-23469-01 remains at $0. This separate chain leaves Scene 1 untouched."),
    ]),
    296: ("BK-23469-02 | sale and billing trail", [
        ("EXPECTED SAP RESULT", "System order under BKP-EVAL-2, quote 400135_v1, buy-out PO 4500099136."),
        ("GENERATED REFERENCES", "Read the SAP order and billing / debit-memo references from Integration activity. Do not reuse a historical order ID."),
        ("OWNERSHIP", "EV-23469 transfers from Lam to the customer only after the buy-out books."),
    ]),
    297: ("Already booked | no intake button is intentional", [
        ("AFTER SLIDE 295", "Evaluation card: PO 4500099136 Booked / BK-23469-02. Intentionally no intake action on this card."),
        ("PROVE IDEMPOTENCY FROM THE BOARD", "PO Intake Board > only PO 4500099136 > Run intake agent: already booked (BK-23469-02)."),
        ("NO SECOND PASS EFFECT", "No second booking, SAP order or roll-up increment. Do not reset or refresh the scene between slides 295 and 297."),
    ]),
    298: ("Generated order | linked to the dedicated buy-out", [
        ("OPEN THE LINKED ORDER", "Slots and SAP orders > generated System order for BK-23469-02. Use the actual reference shown."),
        ("VERIFY THE CHAIN", "FID 23469 / Accepted 400135_v1 / PO 4500099136 / BK-23469-02."),
        ("EXPECTED VALUE", "$9.9M on the order and transactional opportunity; no duplicate from the idempotency rerun."),
    ]),
    299: ("Strategic 90001 | another $9.9M, once", [
        ("LIVE ROLL-UP", "Read the current booked total and its contributing bookings. No fixed cross-scenario aggregate."),
        ("NEW CONTRIBUTION", "FID 23469 / BK-23469-02 contributes $9.9M once; historical BK-23469-01 contributes $0."),
        ("PRESERVED HISTORY", "Scene 1's existing buy-out remains booked. Re-running PO 4500099136 does not increase the strategic total."),
    ]),
    300: ("EV-23469 | acceptance, window and replay", [
        ("ACCEPTANCE AND WINDOW", "Passed / Buy-out; signed ACC-23469-01. Window 2027-06-30; extension 2027-07-31. REL-EVAL / BKP-EVAL-2."),
        ("TARGETED REPLAY | APPROVAL REQUIRED", "Presenter 2.3b > Refresh buy-out, or EV-23469 > Reset this evaluation: s2eval restores only its buy-out to Received / Lam-owned."),
        ("DO NOT USE A BROAD RESET", "Presenter Reset Scenario 2 / Reset demo rewinds Scene 1. CLI narrow replay: prepare_s2_eval.py --org <org> --reset --apply."),
    ]),
}


def render_selection(slide, output):
    image = Image.new("RGB", (1600, 945), "#F4F6FA")
    draw = ImageDraw.Draw(image)
    fonts = Path(r"C:\Windows\Fonts")
    label = ImageFont.truetype(str(fonts / "segoeuib.ttf"), 30)
    number = ImageFont.truetype(str(fonts / "segoeuib.ttf"), 50)
    body = ImageFont.truetype(str(fonts / "segoeui.ttf"), 32)
    small = ImageFont.truetype(str(fonts / "segoeui.ttf"), 25)
    draw.rectangle((0, 0, 1600, 108), fill="#0B1F3A")
    draw.text((42, 18), "REFERENCE SCHEMATIC | NOT A LIVE SCREENSHOT", font=label, fill="white")
    draw.text((42, 64), "Instructional selection only; no live intake executed for this visual.", font=small, fill="#CADCFC")
    draw.text((42, 145), "Scene 1 | select exactly these 10 POs", font=label, fill="#0B1F3A")
    for i, po in enumerate(SELECTED_POS):
        x = 40 + (i // 5) * 780
        y = 218 + (i % 5) * 102
        draw.rounded_rectangle((x, y, x + 740, y + 88), radius=12, fill="white", outline="#D6DCE6", width=2)
        draw.rounded_rectangle((x + 24, y + 22, x + 68, y + 66), radius=6, fill="#8B5CF6")
        draw.line((x + 34, y + 43, x + 43, y + 53, x + 59, y + 33), fill="white", width=5)
        draw.text((x + 100, y + 7), po, font=number, fill="#0B1F3A")
    draw.text((42, 758), "Leave 4500098767 and every later-scene PO unselected.", font=body, fill="#24354B")
    draw.text((42, 807), "Protect Scene 2: do not select 4500099136 or run all Received POs.", font=body, fill="#24354B")
    draw.text((42, 883), "Then: Run PO Intake Agent on this selection only.", font=label, fill="#0B1F3A")
    output.mkdir(parents=True, exist_ok=True)
    image.save(output / f"slide-{slide}-reference.png")


def render(slide, title, cards, output):
    image = Image.new("RGB", (1600, 945), "#F4F6FA")
    draw = ImageDraw.Draw(image)
    fonts = Path(r"C:\Windows\Fonts")
    header = ImageFont.truetype(str(fonts / "segoeuib.ttf"), 32)
    label = ImageFont.truetype(str(fonts / "segoeuib.ttf"), 27)
    body = ImageFont.truetype(str(fonts / "segoeui.ttf"), 32)
    small = ImageFont.truetype(str(fonts / "segoeui.ttf"), 23)
    draw.rectangle((0, 0, 1600, 108), fill="#0B1F3A")
    draw.text((42, 18), "REFERENCE SCHEMATIC | NOT A LIVE SCREENSHOT", font=label, fill="white")
    draw.text((42, 61), "Expected states only. No live approvals, intake or reset executed for this visual.", font=small, fill="#CADCFC")
    draw.text((42, 140), title, font=header, fill="#0B1F3A")
    for i, (heading, text) in enumerate(cards):
        y = 222 + i * 212
        draw.rounded_rectangle((40, y, 1560, y + 190), radius=16, fill="white", outline="#D6DCE6", width=2)
        draw.rounded_rectangle((60, y + 25, 115, y + 80), radius=12, fill="#8B5CF6")
        draw.text((77, y + 29), str(i + 1), font=header, fill="white")
        draw.text((140, y + 23), heading, font=label, fill="#0B1F3A")
        lines = []
        line = ""
        for word in text.split():
            candidate = f"{line} {word}".strip()
            if draw.textlength(candidate, font=body) > 1360 and line:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        if len(lines) > 3:
            raise ValueError(f"Slide {slide}: body exceeds card")
        for j, line in enumerate(lines):
            draw.text((140, y + 69 + j * 38), line, font=body, fill="#24354B")
    draw.text((42, 900), f"Slide {slide} | Documentation reference | Actual IDs and totals must be read from the live records.", font=small, fill="#526277")
    output.mkdir(parents=True, exist_ok=True)
    image.save(output / f"slide-{slide}-reference.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for slide in (91, 92):
        render_selection(slide, args.output)
    for slide, (title, cards) in PANELS.items():
        render(slide, title, cards, args.output)
    print(f"Rendered {len(PANELS) + 2} disclosed reference panels to {args.output}")


if __name__ == "__main__":
    main()
