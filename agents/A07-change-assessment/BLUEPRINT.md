# A07 – Change assessment and lifecycle notice extraction

| | |
|---|---|
| POC | §8.4: "In use case 4.4, an agent extracts the affected parts, dates, and disposition from the lifecycle notice, and a person approves them before they apply." §8.6 data includes "a part transition notice". Change assessment also covers order change and cancellation emails (4.2 and 4.4). |
| Pattern | P1 Extract + P4 Rules |
| Today | **Order change assessment exists** as rules: `SparesEmail.order_change()` with impact, a Kinaxis supply check and a revised commit. **Lifecycle notice extraction does not exist.** Products have `lam_lifecyclestatus`, `lam_supersededby`, `lam_alternates`. |
| Target | (a) Add a new lifecycle-notice agent that has a person approve its output. (b) Keep order change assessment as rules, with intent and quantities taken from A04. |

## 1. What Lam sees (4.4)

1. A part transition notice (PDF) arrives by email or is uploaded to a new **Lifecycle Notice** record.
2. The agent extracts each affected part with:
   - the new lifecycle status
   - the effective date and last-time-buy date
   - the replacement part
   - the disposition: use-up, scrap, rework, or replace on failure
3. It lists the impact: open orders, open quotes, installed tools and stock.
4. A product manager reviews each line on a grid, edits if needed, then selects **Approve**.
5. Only after approval does code update the products and raise tasks for the affected open orders.

## 2. Inputs and outputs

| | |
|---|---|
| Input | Notice PDF (annotation on `lam_lifecyclenotice`); product numbers for the context |
| Output | `{noticeId, issuer, issueDate, parts[{partNumber, newStatus, effectiveDate, lastTimeBuy\|null, replacement\|null, disposition, sourceText, page}], confidence, citations:[]}` |
| New table | `lam_lifecyclenotice`: name, status (Received → Extracted → Approved → Applied), approver, approved on. Child table `lam_lifecyclenoticeline`: product lookup, extracted values, edited values, accepted flag. |
| Applies (after approval) | `product.lam_lifecyclestatus`, `lam_supersededby`, `lam_alternates`; tasks on open `salesorder` lines and quotes for the affected parts; a note on affected assets |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| D365 product lifecycle (Draft/Active/Retired states, product families) | Native product state | No document extraction; no impact analysis | **Use** as the target fields |
| Supply Chain Management engineering change management | Full engineering change management | Not in scope (Lam uses Teamcenter and SAP) | Not applicable |
| Copilot inspection template creation (FS) | PDF to a draft template | Different purpose | Not applicable |

**Decision: custom (Foundry extraction) with native records and approval.** Label it *Custom + AI*.

## 4. Build design

1. Provision `lam_lifecyclenotice` and its line table, the forms, a ribbon **Approve** button and the views.
2. Operation `lifecycle.extract`:
   1. Read the PDF and call `llm("A07", ..., files=[pdf])`.
   2. Check every `partNumber` exists. Unknown parts become lines flagged *Not in catalog*.
   3. Create the line records with the impact counts calculated in code.
3. Operation `lifecycle.apply`, triggered by Approve:
   1. Apply only accepted lines.
   2. Write audit entries.
   3. Create tasks for the open orders.
4. **Seed:** create one synthetic transition notice PDF for the superseded part with alternates (from the §8.6 catalog),
   saved as `data/notices/PTN-001.pdf`, plus a reset step in `load_seed.py`.

## 5. Prompt rules

- Extract only. Every part must be quoted with its page.
- Map disposition wording to the enum. If unclear, use `Other` and include the text.
- Dates go to ISO format.
- Never invent replacements.

## 6. Human in the loop and audit

- Nothing changes on a product until a named person approves it. **This is the POC requirement.**
- `lam_agentaction` is written at extraction (path, model) and again at approval (human decision, changes made).

## 7. Fallback

If extraction fails, the notice stays *Received* and a task is created for manual entry. A demo-only "load expected
lines" button exists, labelled *Rules fallback*.

## 8. Test set and acceptance

| Measure | Bar |
|---|---|
| Parts extracted (PTN-001 plus 2 variants: table layout and free text) | 100% |
| Dates and dispositions correct | ≥ 95% |
| Products changed before approval | 0 (negative test) |

## 9. Rebuild in another environment

Run the foundation, then the provision tables (`provision_agents.py`), then the seed notice, then deploy.

## 10. GitHub Copilot build prompt

```
Build A07 per agents/A07-change-assessment/BLUEPRINT.md (foundation required).
Provision lam_lifecyclenotice + lam_lifecyclenoticeline (form, views, Approve command) idempotently; generate data/notices/PTN-001.pdf (synthetic, uses
the superseded part from data/seed/parts.csv) and add a load_seed step; implement lifecycle.extract and lifecycle.apply operations in lam_integration.py
per sections 4-6; prompt.md, schema.json, tests.jsonl. Leave SparesEmail.order_change() rules unchanged. Deploy, run_eval --agent A07, report section 8.
```

## As built (live)

- **Table choice:** the blueprint's `lam_lifecyclenotice` was not created. The notice header is the existing `lam_fieldchange` (Notice Type = Part Lifecycle Notice), with new columns `lam_noticestatus` (Received, Extracted, Approved, Applied, Failed), `lam_issuer`, `lam_noticeextract`, `lam_approvedby` and `lam_approvedon`. The lines are in the new table `lam_lifecyclenoticeline`.
- **Service:** `lifecycle.extract` and `lifecycle.apply` in `integration/lam_integration.py`. The integration log uses system "Lifecycle Notice Agent" (520000020); the agent action uses "Lifecycle Notice" (520000011).
  - **Extract** runs `ai_run("A07")` on the PDF attached to the notice. Code checks the output (part number format, ISO dates, an effective date on every line). If the checks fail, or the AI is unavailable, the service uses the stored `lam_noticeextract`, labelled *Rules fallback*. Every part is looked up in the catalog; unknown parts are marked *Not in Catalog* and unticked. Impact is computed in code from open order lines, open quote lines, spares forecast lines, and customer assets on work orders that use the part.
  - **Apply** works only on an Extracted notice. For each ticked line it sets the product's lifecycle status. A Superseded part with a catalog replacement gets the *Superseded By* link; otherwise the replacement is added to the alternates. Apply also creates a task on each affected order or quote and a note on each fitted tool. The human decision is *Modified* if any line differs from the AI extract, otherwise *Accepted*.
- **UI:** `webresources/lam_/html/lifecyclenotice.html`. `fieldchange.html` redirects lifecycle notices there. The page has Extract, an editable line grid that saves straight to Dataverse, and *Approve and apply*.
- **Seed and reset:** `load_seed --only fieldchanges` resets LN-4402 to Received:
  - re-attaches `data/notices/PTN-001.pdf` and stores the fallback extract (from `tests.jsonl`);
  - deletes the lines, agent actions, logs, and the tasks and notes the agent created;
  - restores the 5 products from `parts.csv`.
  - Order line 678678/20 (716-23455-121, qty 50) supplies the open-order impact.
- **Live test** (`files/test_a07.py all`):
  - Apply before Extract is refused.
  - Extract on the AI path took 6 s (confidence 0.94): 4 parts, with 716-77001-001 from the page 2 addendum marked Not in Catalog. Impact: order 678678/20, and tool 45643 via WO 34534. A note says replacement 716-99232-002 is not in the catalog.
  - All 5 products were unchanged before approval.
  - One edit was made (716-99232-001 effective date changed to 2027-03-01). Apply then updated 3 products and skipped 1, created 1 order task and 1 tool note, and recorded the decision as Modified.
  - Re-extract after Apply is refused.
