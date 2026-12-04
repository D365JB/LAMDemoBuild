# A03 – Deal desk: status Q&A and proposal generator

| | |
|---|---|
| POC | §7.4, Scenario 3 services deal: "answers status questions on the services deal and generates the customer proposal on demand from the approved deal and the quote; released only when the deal is approved. Measured on matching approved deal and quote without manual correction, and time to produce." |
| Pattern | P2 (status Q&A) + P3 (proposal draft) |
| Agent choice value | 520000001 (Deal Desk) |
| Today | `dealdesk_summarize()` in `lam_integration.py` builds a rule-based summary from code-calculated numbers. There is no proposal document and no Q&A. |

## 1. What Lam sees

- **Q&A.** On the services opportunity, the presenter asks, for example, "What is blocking approval?" or "Which tools
  are not covered?". The answers come from record data and name the records used.
- **Proposal.**
  1. While the deal is not yet approved, **Generate proposal** creates a watermarked DRAFT, and **Release** is disabled.
  2. Once the deal is approved, the proposal is regenerated and released.
  3. A comparison panel shows that every price, term and tool in the proposal matches the quote: X/X fields matching.
     It also shows the time taken.

## 2. Q&A: built-in features first

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Copilot opportunity summary widget (Sales) | Summary on the form. Fields are configurable in Copilot for Sales settings. | Must include the `lam_` custom fields: deal status, approvals, coverage gaps | **Use**: configure the summary fields |
| Copilot side pane "Ask a question" / recent changes | Natural-language Q&A over the record and related records | Custom table reach must be verified in lamdemo | **Use**, then verify |
| Sales Research Agent | Analytical Q&A over sales data | Preview. Aggregate questions, not deal-specific status. | Not needed |
| Copilot Studio agent with Dataverse knowledge | Q&A over named tables | Only if the built-in Q&A can't reach the `lam_` tables | Fallback option |

**Q&A decision: built-in, configured.** The steps (all recorded in `agents/A03-deal-desk/oob-config.md` at build time):

1. In the Sales Hub app settings, open Copilot → Summaries → Opportunity. Add `lam_dealstatus`, `estimatedvalue`,
   approval stage, coverage summary and next approver.
2. Enable the side pane in the custom Lam app.
3. **Test:** ask the 8 seeded status questions in §8. If 6 or more are answered correctly, the built-in Q&A is enough.
   Otherwise, build the Copilot Studio fallback: a `LamDealDesk` agent in the `LamAgents` solution, with knowledge on
   `opportunity`, `quote`, `quotedetail`, `lam_approval*` and `lam_coverage*`.

## 3. Proposal: custom build (P3)

| Feature | Gap | Decision |
|---|---|---|
| Word templates / Document templates in D365 | Fill-in fields only. No narrative. No check against the approved deal. | **Use** as the renderer; AI fills the narrative fields |
| Copilot email assist | Writes an email, not a proposal | Not suitable |

**Proposal decision: custom.** The model writes the narrative sections. Every number is filled in by code, never by the
model.

1. **Trigger:** operation `dealdesk.proposal` (button on the opportunity).
2. **Inputs (code):**
   - approved quote lines (SKU, tier, tools, term, price)
   - the cost model output from `services_costmodel`
   - the value model
   - Icertis clause IDs from `apply_icertis_contractassembly`
   - the customer name and sites
3. **Model output:** `{executiveSummary, scopeNarrative, valueNarrative, assumptions[], citations[]}`. It has **no
   numeric fields**. A table of prices and tools is rendered by code from the quote.
4. **Assembly:**
   1. Code writes the narrative into new quote text fields: `lam_propsummary`, `lam_propscope`, `lam_propvalue` and
      `lam_propassumptions`.
   2. A **D365 Word template** on the quote (built-in document generation) renders those fields together with the quote
      lines table. Numbers come straight from the quote.
   3. Code sets `lam_proposalstatus` to Draft, or to Released once `lam_dealstatus` is Approved.
   4. The template is exported to `agents/A03-deal-desk/LamProposal.docx` and imported by the provision script.
5. **Match check (code):** compare the quote lines and totals in the template data with the approved quote, and check
   that the narrative fields contain no digits apart from cited IDs. Record matched and total fields, plus the elapsed
   time, in `lam_agentaction`.
6. **Release gate:** the Release button is enabled only when the deal is Approved. This is enforced in code as well as
   on the ribbon.

## 4. Prompt and schema (proposal)

- **Prompt rules:**
  - Write in the voice of a professional services proposal for a semiconductor fab.
  - Use only the facts supplied.
  - Never state a price, percentage, date or quantity. Write `[[TABLE]]` where the pricing table belongs.
  - Cite the value-model and collateral IDs.
- **Schema:** as in §3 step 3.

## 5. Human in the loop and audit

- Release always needs an approved deal and a person selecting **Release**.
- Each generation creates a `lam_agentaction` row with the match score and time.

## 6. Fallback

The existing `dealdesk_summarize()` text fills the narrative, with path = *Rules fallback*. The numbers table is
unchanged because it is always produced by code.

## 7. Test set and acceptance

| Measure | Bar |
|---|---|
| Status questions answered correctly (8 seeded: blockers, approver, coverage gaps, value, term, missing data, renewal, next step) | ≥ 7/8 |
| Proposal fields matching the quote | 100%, so no manual correction is needed |
| Time to generate | < 60 s |
| Release possible before approval | Never (negative test) |

### As built

**Changes from this blueprint**
1. **Renderer:** the proposal renders in a **Proposal** tab on the quote (`lam_/html/proposal.html`), not a Word template. It shows a DRAFT watermark, a match panel, and a priced table built from the live quote lines. Reason: hand-mapping Word template XML close to the freeze was too risky.
2. **Fallback:** the rules fallback is a customer-safe templated narrative (`_a03_rules`). It does not use `dealdesk_summarize()`, because that text contains internal margin.

**AI or rules:** the narrative comes from AI (`ai_run("A03")`, gpt-5.4-mini). The following are code, not AI:
- the priced table and the match check (total, payment terms, line count, and per line equipment, product, start, end and price)
- the number guard (`_a03_check`): every number must come from SOURCES, `[[TABLE]]` must appear exactly once, and every equipment ID must be named
- the release gate

If any check fails, the proposal uses the rules fallback.

**Gates:** status is always Draft after Generate. Release is refused unless all of these are true: the deal is Approved, a proposal exists, and the snapshot still matches the quote. Reconfiguring the quote clears the proposal.

**Offline eval:** 3/3 tests passed at 5/5 on the judge. `_a03_check` passed on all 3 model outputs.

**Live test (Nov 23, lamdemo, Deal 70004 / 400132_v1):**
- The first run fell back to rules: the source regex did not match the live Icertis text "against Lam A-Fab Service
  Agreement (synthetic template LAM-SVC-2026.2):". Fixed: the parser now reads the `template` ID first, and every rules
  regex falls back safely.
- Retest: the proposal was drafted on the AI path in 3 s, with 21/21 fields matching the quote.
- Release was refused while the deal was a draft. After Services Finance and the BD Executive approved it, the proposal
  released with 18/18 quote fields matching.
- Reset: `test_act3.py reset`.

## 8. Rebuild in another environment

- **Manual:** enable Copilot in Sales and configure the summary fields (`oob-config.md`).
- **Code:** run the foundation, add the proposal columns and buttons, and deploy.
- **If the Copilot Studio fallback was used:** import the `LamAgents` solution.

## 9. GitHub Copilot build prompt

```
Build agent A03 per agents/A03-deal-desk/BLUEPRINT.md (foundation 00 required).
Q&A: write agents/A03-deal-desk/oob-config.md with exact admin steps for lamdemo; do not build Copilot Studio unless told the OOB test failed.
Proposal: add lam_proposalstatus and lam_prop* narrative fields to quote, Generate/Release ribbon commands, and a quote Word template (LamProposal.docx) imported by provisioning;
create prompt.md, schema.json (no numeric fields), tests.jsonl; implement dealdesk_proposal() in lam_integration.py
(llm("A03") writes narrative fields, code match-check, release gate). Standard library only in the service.
Deploy, run run_eval.py --agent A03 and report the section 7 table.
```
