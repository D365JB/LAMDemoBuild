# A02 – Customer specification response suggester

| | |
|---|---|
| POC | §5.5 Knowledge in the flow, Scenario 1: "suggested responses to customer specifications during quotation, record approved responses for future reuse" |
| Pattern | P2 Answer with citations |
| Today | The `lam_specresponse` table exists (`lam_question`, `lam_answer`, `lam_sourcereference`, `lam_customerscoped`, product) and is shown on the story page. **No suggestion logic exists.** |
| Target | On a quote, the agent suggests an answer for each customer specification question. Each answer cites prior approved responses or knowledge articles. The seller accepts or edits it, and accepted answers are saved as new approved responses. |

## 1. What Lam sees

- The quote shows the customer's specification questions, for example on facilities, power or gas.
- The seller selects **Suggest responses**. Each row then shows:
  - the suggested answer
  - the citations: prior approved response IDs and KB article IDs
  - the confidence
  - Accept, Edit and Reject actions
- Accepting saves a `lam_specresponse` marked approved, scoped to the customer and product.
- A second quote for the same product shows the newly approved response first.

## 2. Trigger, inputs, outputs

| | |
|---|---|
| Trigger | New integration operation `spec.suggest` (button on the quote → `lam_integrationlog`), following the existing ribbon pattern |
| Input | The quote's specification questions. **Data decision needed:** either `lam_specresponse` rows linked to the quote with an empty answer (recommended, no new table), or lines from a spreadsheet attachment |
| Retrieval (code) | Approved `lam_specresponse` rows for the same product (customer-scoped rows only if they belong to this customer), plus `knowledgearticles` filtered by product and access restriction. Top 5 by keyword overlap; embeddings are optional. |
| Output per question | `answer`, `citations[]` (IDs from the supplied context only), `confidence`, `needsExpert` (bool) |
| Writes | `lam_specresponse.lam_answer` (draft), `lam_sourcereference` (citations), status = Suggested; a `lam_agentaction` row |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Copilot in D365 Sales: Information assistance (SharePoint) | Answers questions from SharePoint documents in the sales flow | No reuse loop into Dataverse. Can't restrict sources to approved responses per customer. Answers one question at a time, not per specification line. | Assist only: it can be shown as a side-pane talk track |
| Copilot Studio agent with Dataverse knowledge | Cited answers over the `lam_specresponse` table | Conversational, not per line. Writing back approved answers needs a topic plus a flow. | Possible alternative |
| Microsoft 365 Copilot Sales agent | Finds information across M365 | Not grounded on approved responses only | Not suitable |

**Decision: custom (Foundry model called from the integration service).** The POC asks for suggestions per specification
plus capture for reuse, which is a batch write-back job. Label it *Custom + AI*.

## 4. Build design

1. **Data:**
   1. Add `lam_specstatus` to `lam_specresponse` with values Suggested, Approved and Rejected.
   2. Add a lookup to the quote.
   3. Seed six customer specification questions on the Scenario 1 quote. Three should have earlier approved answers and
      three should not.
2. **Service:** add `spec_suggest(log_id, log)`. For each open question it retrieves context, calls `llm("A02", ...)`,
   and writes the draft and citations.
3. **UI:**
   1. Add a subgrid on the quote form.
   2. Add Accept and Reject ribbon buttons. Accept sets the status to Approved, stamps the approver, and logs the human
      decision on the agent action.
4. **Reuse:** code ranks Approved responses for the same product first in retrieval. That reuse is what Lam needs to see.

## 5. Prompt and schema

- **Prompt rules:**
  - Answer only from the supplied context.
  - Cite every claim.
  - If the context doesn't answer the question, return `needsExpert: true` and leave the answer empty.
  - Never commit to performance figures that aren't in the sources.
  - Use the customer's terminology.
- **Schema:** `{answer: string|null, citations: string[], confidence: number, needsExpert: boolean}`.

## 6. Human in the loop and audit

- Nothing reaches the customer without the seller accepting it.
- Rejected suggestions are kept as Rejected for measurement.
- `lam_agentaction` holds the question, the context IDs, the answer and the decision.

## 7. Fallback

If AI fails, show the best keyword-matched prior approved response unchanged, with path = *Rules fallback*. If there is
no match, set `needsExpert`.

## 8. Test set and acceptance

- **Test data:** 6 seeded questions plus 6 held-out paraphrases.
- **Scoring:** expected citation IDs (`cites`), plus a `judge` rubric for whether the answer matches the approved
  response.

| Measure | Bar |
|---|---|
| Questions with a correct citation | ≥ 5/6 |
| Made-up citations | 0 |
| Out-of-scope questions answered with `needsExpert` instead of an answer | 3/3 |

### As built

- **UI:** a **Spec Responses** tab on the quote (`webresources/lam_/html/specresponses.html`) instead of a subgrid plus
  ribbon buttons. It has a "Suggest responses" button and, for each question, an editable draft with Accept and Reject.
  Provisioned by `provision_ui.py`.
- **Schema:** `lam_specresponse` gains `lam_specstatus` (Open / Suggested / Needs Expert / Approved / Rejected),
  `lam_quote`, `lam_account`, `lam_suggestion`, `lam_specconfidence`, `lam_specpath` and `lam_approvedby`. The draft is
  held in `lam_suggestion`. `lam_answer` is written only when a seller approves it.
- **Operations:** `spec.suggest` drafts every open question on the quote in parallel (6 workers). `spec.decide` handles
  accept, accept-with-edit or reject, and updates the agent action's human decision.
- **AI vs code:** the model (`llm("A02")`) writes the answer from the context it is given. Code does the rest:
  - **Retrieval:** approved responses for the product, excluding other customers' scoped answers, plus knowledge
    articles, excluding export-controlled articles and articles restricted to another customer.
  - **Checks:** every citation must be in the context, an answer must have citations, and every number must appear in
    the cited text.
  - **Fallback:** when there is no context or a check fails, code copies the best approved answer if it overlaps well;
    otherwise the question is flagged for an expert. This is labelled "Rules fallback".
- **Reuse:** an accepted answer becomes an approved response for the product. It is customer-scoped if any of its
  sources was.
- **Offline eval:** 12/12 at 5/5.
- **Live test (Nov 23, lamdemo):**
  - 400123_v3: 4 cited suggestions in 8 s. Power, PCW and footprint cite SR-100x; the liner question cites KB-2005,
    which is restricted to Customer 1. Uniformity (the only figure is export-controlled) and SEMI S2/S8 were flagged for
    an expert.
  - Accept SQ-400123-01, and accept SQ-400123-06 with an expert's answer.
  - 400130_v1 (Customer 4): power cites SR-1001, SEMI S2/S8 reuses SQ-400123-06, and the liner question needs an expert
    (KB-2005 is not visible to this customer).
  - Agent actions were recorded with their human decisions. Reset: `load_seed.py --only specs`.

## 9. Rebuild in another environment

Run the foundation, then the provision columns and buttons (`provision_agents.py`), then the seed questions, then deploy.

## 10. GitHub Copilot build prompt

```
Build agent A02 per agents/A02-spec-response/BLUEPRINT.md (foundation 00 required).
1. Extend provision/provision_agents.py: lam_specresponse.lam_specstatus choice, lookup to quote; quote form subgrid; Accept/Reject ribbon commands following existing ribbon provisioning conventions.
2. Add seed rows for six specification questions on the Scenario 1 quote to data/seed and load_seed.py (idempotent).
3. Create prompt.md, schema.json, tests.jsonl. Implement spec_suggest() and the spec.suggest operation in lam_integration.py with retrieval in code and llm("A02").
4. Deploy, run run_eval.py --agent A02, and report the section 8 table.
```
