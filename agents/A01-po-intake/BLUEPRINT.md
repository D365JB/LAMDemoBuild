# A01 – PO intake and validation

| | |
|---|---|
| POC | §5.4 (10-PO batch, Scenario 1), §6.4 (variant POs, Scenario 2), §5.5 (customer booking rules) |
| Pattern | P1 Extract, then the existing rules |
| Agent choice value | `lam_agent` = 520000000 (PO Intake) |
| Today | `po_intake()` in `lam_integration.py` validates `lam_booking.lam_poextract`. That field is **pre-filled by `load_seed.py` from `data/seed/po_documents.json`**, so no document is actually read. |
| Target | The agent reads the PO PDF attached to the booking (or the portal form for portal entries), writes `lam_poextract` itself, and then the existing validation runs unchanged. |

## As built (Nov 23)

- `extract_po()` in `lam_integration.py` reads the booking's `PO-<po>.pdf` note and sends it to the model as a file
  (`prompt.md`, `schema.json`; threshold 0.7). Portal and EDI POs also have a PDF in the demo, so every PO takes the same path.
- Code then cleans the read ("-" and "N/A" become blank, "Quote " is removed from the quote reference, the Incoterm is
  removed from the payment terms) and checks it: the PO number matches the booking, each line's qty × unit price equals
  its amount, and the line amounts add up to the total. A header-only PO may have no lines.
- If the checks pass, the model values overwrite the stored extract (channel, format and original wording are kept) and are
  written to `lam_poextract`, so the SAP order is built from what the model read. If they fail, or there is no PDF, the
  stored extract is used and a `[WARN]` note says why.
- The PO Intake agent action records path, model, latency and prompt version. Its output starts with an `[AI]` note
  (time, confidence, lines, total) and an `[INFO]` note if any field differs from the stored extract.
- Not built: the separate `lam_poextract_seed` column. A booking reset (`load_seed.py --only bookings`) restores the stored
  extract instead. The loader now builds the PDFs in memory from the seed, so a reset does not depend on OneDrive-synced files.
- Results: 13/13 offline tests (twice). In lamdemo, all 13 POs were on the AI path in 2.0–4.0 s, and every booking outcome
  was the same as the rules run.

## 1. What Lam sees

- The PO Intake Board shows 10 received POs. The presenter selects **Run intake**.
- Each booking's agent card shows:
  - the extracted header and lines, with the source page
  - the language detected and the translation, for the local-language PO
  - the disposition: Booked, Held, Escalated or Rejected
  - the reason for each intervention
  - the path, *AI*
- Touchless rate is shown as a count, for example 5/10, with each of the other five explained.

## 2. Trigger, inputs, outputs

| | |
|---|---|
| Trigger | `lam_integrationlog` for operation `po.intake` reaches *Sent* → webhook → `po_intake()` (unchanged) |
| Input | `annotation` on the `lam_booking` with `mimetype=application/pdf`; booking fields `lam_intakechannel`, `lam_language`; for portal entries, the portal header fields |
| Context passed to model | Customer booking rules for the sold-to account; accepted quote numbers and versions for that account (IDs only) |
| Output | JSON in the same shape as `po_documents.json`: `po, channel, format, language, poDate, buyer, soldTo, shipTo, quoteRef, oppRef, vpaRef, requisition, currency, total, lines[{line, partOrSku, description, qty, uom, unitPrice, amount, requestedDate}]` plus `translatedFrom`, `fieldEvidence[{field, page, text}]`, `confidence`, `citations` |
| Writes | `lam_booking.lam_poextract` (AI output), `lam_poamount`, `lam_poquoteref`, `lam_pooppref`, `lam_poshipto`; then the existing flow writes status, tasks and the `lam_agentaction` row |

## 3. Built-in feature assessment

| Feature checked | Covers | Gap | Decision |
|---|---|---|---|
| D365 Sales Copilot / Sales agents | Lead, opportunity and account research | No PO document intake or booking validation | Not available |
| AI Builder document processing (Power Automate) | Extracts fields from a fixed-layout form | Needs a trained model for each layout. Weak on local-language and free-form POs. Runs outside the existing audit trail. | Not used (noted as an alternative) |
| Azure AI Content Understanding / Document Intelligence | Strong OCR and layout extraction | Another resource to manage. The `chat` model with PDF input already covers 13 short POs. | Optional upgrade if accuracy is below the bar |
| Business Central Sales Order Agent | Email to sales order | A different product; not D365 Sales | Not applicable |

**Decision: custom build (Foundry model called from the integration service).** Label it *Custom + AI* in the capability
matrix.

## 4. Build design

1. Add `extract_po(booking)` to `lam_integration.py`:
   1. Load the PDF annotation.
   2. If AI mode is on, call `llm("A01", {...}, files=[("po.pdf", bytes)])`.
   3. Normalise the result: dates to ISO, and numbers to decimals.
2. Edit `po_intake()`:
   1. If AI mode is `ai` or `shadow`, call `extract_po` first.
   2. In `ai` mode, write `lam_poextract` from the AI result. Keep the seeded value in a new `lam_poextract_seed` column as
      the expected answer for evaluation.
   3. In `shadow` mode, keep the seed and record the difference in the agent action.
   4. If AI fails, fall back to the seeded extract and set path = *Rules fallback*.
3. **Portal header-only entry:** there's no PDF. Pass the portal fields as text. The model must return `lines: []`, and
   the existing rule "header only → not booked" fires.
4. **Local-language PO:** the model returns the original text and English values, with `language` and `translatedFrom`
   set. The validation uses the English values.
5. **Fab code as the ship-to:** the model returns the literal string it found. Code then resolves the fab code to a
   functional location (existing rule) and raises the exception. The model must not guess an address.
6. **Wrong opportunity and duplicates:** detected by the existing code, not the model.
7. **Customer booking rules:** passed as context so the model can flag violations in `notes`. Code still enforces them.
8. `load_seed.py --only bookings` clears `lam_poextract` and copies the seed into `lam_poextract_seed` when the env var
   `AI_MODE` isn't `rules`.

## 5. Prompt and schema

- **`prompt.md` rules:**
  - Extract only what is printed.
  - Never infer prices, quantities or addresses.
  - Use `null` when a value is absent.
  - Record the page and source text for every header field.
  - Translate non-English text to English, but keep the PO number and part numbers exactly as printed.
  - Return `confidence` below 0.7 if a page is unreadable.
- **`schema.json`:** the shape in §2, with `strict: true`. `lines[].qty` and the prices are numbers or `null`.

## 6. Human in the loop and audit

- No change to the existing gates. Exceptions create typed tasks for the owner role, such as the sales rep for the wrong
  opportunity.
- `lam_agentaction` records the path, model, latency and `fieldEvidence`, so the evidence pack can show where each value
  came from.

## 7. Fallback

| Condition | Result |
|---|---|
| Model fails, schema check fails or confidence < 0.7 | Use the seeded extract; path = *Rules fallback* |
| `AI_MODE=rules` | Today's behaviour exactly |

## 8. Test set and acceptance

- **Test data:** `tests.jsonl` has 13 cases, one per PDF in `data/po/`. The expected output is the matching row in
  `data/seed/po_documents.json`.
- **Scoring:** header fields `exact`; lines `set`, on `partOrSku`, `qty` and `unitPrice`.
- **Acceptance:**

| Measure | Bar |
|---|---|
| Header fields correct | ≥ 98% |
| Line sets matching | 100% on the 10 batch POs |
| Dispositions | 10/10 identical to the rules run |
| Latency | p50 < 8 s per PO |

- **Live check:** `run_eval.py --agent A01 --live` runs the batch through the board. Touchless count and reasons must
  match the run sheet.

## 9. Rebuild in another environment

1. Run the foundation (00).
2. Run `load_seed.py --only bookings`, which uploads the PDFs as annotations.
3. Deploy.
4. Run `run_eval.py --agent A01`.

No manual steps beyond the foundation.

## 10. GitHub Copilot build prompt

```
Build agent A01 per agents/A01-po-intake/BLUEPRINT.md. Foundation 00 must already be in place (verify llm() and AGENT_PACK exist; stop if not).
1. Create agents/A01-po-intake/prompt.md and schema.json per sections 2 and 5.
2. Create agents/A01-po-intake/tests.jsonl from data/po/*.pdf and data/seed/po_documents.json (input = pdf path + channel, expected = seed row).
3. In integration/lam_integration.py add extract_po() and the AI/shadow/rules branch in po_intake() per section 4; do not change the Intake validation class.
4. Add column lam_poextract_seed (multiline text) via provision/provision_agents.py and update load_seed.py bookings step per section 4.8.
5. Redeploy with infra/deploy.ps1, run agents/eval/run_eval.py --agent A01, then --live, and report the acceptance table from section 8.
```
