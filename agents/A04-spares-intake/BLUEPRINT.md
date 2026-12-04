# A04 – Spares intake

| | |
|---|---|
| POC | §8.4 intake agent on use cases 4.1, 4.2, 4.4 and 4.5. §8.6 email set: PDF and spreadsheet POs, orders typed in the body, a part described without its part number, a reply on a thread, changes and cancellations, a duplicate, a blanket release, exceptions, and each email's expected classification and outcome. |
| Pattern | P1 Extract (understanding the email), then the existing rules |
| Agent choice value | 520000002 (Spares Intake) |
| Today | The `SparesEmail` class in `lam_integration.py`: `intent()`, `parse_lines()`, `need_date()`, `find_shipto()`, `find_asset()` and `described_part()` are **regular expressions**. Contact matching, `resolve_part()`, duplicates, `sender_scope()`, `entitlement()`, pricing, `place_order()` and the SAP hand-off are rules. |
| Target | The model replaces the regex reading of the email and its attachments. All business rules stay. |

## 1. What Lam sees

- The inbound spares emails are processed in order. For each email, the agent card shows:
  - intent, urgency, lines, ship-to clue, equipment ID, need date and described part, each quoted from the email text
    or attachment it came from
  - the path, *AI*
  - the existing outcome: case, order, task, clarification or answer
- **Messy-input proof points:**
  - a spreadsheet attachment
  - a reply quoting an earlier thread
  - "change 4 to 6 on order 1234567"
  - "need 3 edge rings for tool 54645"

## 2. Trigger, inputs, outputs

| | |
|---|---|
| Trigger | Unchanged: `spares_intake()` takes open incoming emails in received order |
| Input | Email subject and body (thread quotes marked); attachments (PDF via `input_file`; XLSX converted to CSV text in code); sender's account name and tier (context only) |
| Output schema | `{intent: enum[Order, Change, Cancellation, Expedite, Machine Down, Technical Question, Blanket Release, Other], urgency, orderRef, lines[{partNumber\|null, description, qty\|null, uom, needDate\|null, sourceText}], shipToClue{partnerId\|null, fabCode\|null, text}, equipmentId\|null, describedPart\|null, question\|null, isReplyTo\|null, missing[], confidence, citations:[]}` |
| Writes | No direct writes. The output fills the `SparesEmail` attributes that the regex methods filled before; `self.note()` findings show `sourceText`. |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Case Management Agent (Customer Service) | Creates and updates cases from incoming email and fills case fields with AI | Doesn't create order lines, resolve part numbers or supersession, check entitlement, price, or hand off to SAP. Running it as well would create duplicate cases. | **Assist only.** Leave it off for the spares queue. Mention it as the built-in option for general service email. |
| Customer Intent Agent / intent-driven routing | Intent discovery and routing | Built for conversations (chat or voice), not email order lines | Not used |
| Copilot "Summarize a case" / Draft emails | Helps the rep | Not extraction | Assist only: available to the rep on the case |
| AI Builder entity extraction | Custom entities | Needs training; weak on tables and attachments | Not used |

**Decision: custom (Foundry model called from the integration service).** Label it *Custom + AI*. The case, entitlement
and order records are native D365 records.

## 4. Build design

1. Add `SparesEmail.understand()`:
   1. Build the input: the subject, plus the body with quoted thread text marked using `>`, plus the attachment text or
      files.
   2. Call `llm("A04", ...)`.
2. Make `intent()`, `parse_lines()`, `need_date()`, `find_shipto()`, `find_asset()` and `described_part()` read from
   `self.ai` when it is present and valid. Otherwise they run today's regex as the fallback. Keep the method signatures
   the same so `run()` doesn't change.
3. **Rules that keep the final say:**
   - A part number is accepted only if `PART_RE` matches and the part exists in `products`.
   - A described part is resolved through the existing configuration lookup.
   - `fabCode` goes through the existing fab-to-ship-to rule.
4. **Missing information:** fields in `missing[]` go to A05 (Clarification).
5. **Attachments:** read the email's `activitymimeattachment` rows. If the seed has none, add the 4.1 PDF and spreadsheet
   attachments to `spares_emails.json` and `load_seed.py`.

## 5. Prompt rules

- Extract only. Never invent part numbers. Quote `sourceText` exactly as written.
- Ignore quoted earlier messages unless the new text refers to them.
- A quantity change must state both the old and the new values, for example "change 4 to 6".
- Dates go to ISO format; relative dates ("next Friday") are resolved against the email's received date, which is
  provided.
- If the email asks a question and contains no order, set `intent = Technical Question`.

## 6. Human in the loop and audit

- Unchanged: exceptions become typed tasks, and the person who owns the task decides.
- `lam_agentaction` records the AI extraction next to the final outcome. In shadow mode it also records the difference
  from the regex result.

## 7. Fallback

| Condition | Result |
|---|---|
| A field fails a check | The regex result is used for that field only |
| The whole call fails | Full regex path; path = *Rules fallback* |

## 8. Test set and acceptance

- **Test data:** `tests.jsonl` built from `data/seed/spares_emails.json`, where each email has
  `lam_expectedclassification`, plus 5 paraphrased variants to show it isn't overfitted to the wording.

| Measure | Bar |
|---|---|
| Intent correct | 100% on the seeded set |
| Line sets correct (part, qty) | ≥ 95% |
| Final outcomes matching the expected outcome (live) | 100% |
| Paraphrase set: intent correct | ≥ 4/5 (the regex is expected to fail several of these; that contrast is the demo point) |

## 9. Rebuild in another environment

Run the foundation, then `load_seed.py --only services` (emails and attachments), then deploy and run the tests.

## 10. GitHub Copilot build prompt

```
Build agent A04 per agents/A04-spares-intake/BLUEPRINT.md (foundation 00 required).
Create prompt.md, schema.json, tests.jsonl (from data/seed/spares_emails.json plus 5 paraphrases you write).
In integration/lam_integration.py add SparesEmail.understand() and make intent/parse_lines/need_date/find_shipto/find_asset/described_part
prefer self.ai with per-field validation, falling back to the existing regex. Do not change run(), place_order(), entitlement() or pricing.
Attachment text: read activitymimeattachment; XLSX via zipfile+xml (stdlib only). Deploy, run run_eval.py --agent A04 and --live; report section 8.
```

## As built (Nov 23)

- Files: `prompt.md`, `schema.json` (strict), `agent.json` (threshold 0.6), `tests.jsonl` (EM-01..EM-10 + 5 paraphrases).
- Code: `SparesEmail.understand()` calls `ai_run("A04", {received, subject, body})` right after `load()`. `intent`, `parse_lines`,
  `need_date`, `find_shipto`, `find_asset`, `described_part`, the PO number and the `order_change` order/line/quantity prefer the
  model output, and every value is checked first: part numbers must match `PART_RE` and appear in the email; IDs, order numbers and
  fab codes must appear in the email; dates must parse. Anything that fails a check uses the regex. Change/Cancellation without an
  order number seen in the email become Order. `finish()` writes `lam_path`, `lam_model`, `lam_latencyms`, `lam_promptversion`.
- Attachments: the seeded emails carry attachment text inline, so no file is sent to the model. Real XLSX/PDF attachments are a
  follow-up (send PDFs as `input_file`; convert XLSX to text).
- Results: offline 15/15 (p50 2.3 s). Live in lamdemo, all 10 emails on the AI path with unchanged outcomes. Only visible
  difference: EM-09 ("as soon as you can") is now Expedite. Paraphrases the regex gets wrong and the model gets right:
  "hard down" (Machine Down), a compatibility question that names a part (Technical Question), "Not a machine down" (Expedite).
- Kill switch: `.\infra\deploy.ps1 -DataverseUrl <org> -AiMode rules`.
