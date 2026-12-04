# A09 – Technical question answer with citations (in the customer reply)

| | |
|---|---|
| POC | §8.5: "cited answers to the customer's technical question and only that customer's entitled content. The case resolution becomes a parts knowledge candidate with no separate article." §4.1: knowledge with citations and access rules, including export control. |
| Pattern | P2 Answer with citations |
| Agent choice value | 520000004 (Resolution) |
| Today | `SparesEmail.answer_question()`: keyword-overlap retrieval over `knowledgearticles`, with filters for `lam_accessrestriction` (Customer → must match `_lam_restrictedaccount_value`; Export Control → excluded). It **copies the first 4 paragraphs** of the best article into a draft email with one citation. |
| Target | Access filtering stays in code. The model writes an actual answer to the question using only the allowed passages, with a citation for each passage used, applied to the customer's tool configuration. |

## 1. What Lam sees

- The customer emails: "Is the 839-xxxx liner compatible with our tool 54645 after the RF upgrade?"
- A draft reply on the case answers the question directly, refers to the tool's as-maintained configuration, and has
  inline citations such as [KB-0123 v2].
- The agent card shows which articles were **filtered out and why**: another customer's article, and an export-controlled
  one. This is the access-rule proof.
- When the case is resolved, the resolution becomes a knowledge candidate (A13).

## 2. Inputs and outputs

| | |
|---|---|
| Retrieval (code) | Same filters as today, then the top 5 allowed articles split into passages (paragraphs). Optional: embedding ranking with the foundation `embed` deployment. |
| Context | Passages `{id: "KB-0123#p2", title, text, version}`; asset `{equipmentId, configAsMaintained, installedUpgrades}` |
| Output | `{answerHtml, citations[], appliesToConfig: bool, caveats[], needsExpert: bool, confidence}` |
| Writes | A draft email (existing `draft_email()`), `incident.lam_escalation`, and `lam_agentaction` with both the filtered and the used article IDs |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Copilot "Ask a question" (Customer Service) | Answers grounded on knowledge articles, with citations, for the rep | Rep-facing. It doesn't apply our per-customer and export-control rules. It doesn't write the customer reply. | **Assist only.** Demo it as the rep's research tool on the same case. Verify that the knowledge source is set to D365 knowledge. |
| Copilot Draft emails | Drafts a reply from case context | Not restricted to allowed content | Assist only |
| Knowledge search control on the case form | Suggested articles while the case is open | No answer generation | **Use** (see X01) |
| Knowledge article access: native `knowledgearticle` with custom access fields | – | Native D365 has no per-customer access restriction on articles. Ours is custom (`lam_accessrestriction`). | Custom (already built) |

**Decision: custom (Foundry retrieval-grounded answer in the service).** Built-in Copilot is shown as rep assist. Label
it *Custom + AI*.

## 4. Build design

1. Refactor `answer_question()`:
   1. Keep the filters.
   2. Build the passages.
   3. Call `llm("A09", ..., context=passages)`.
   4. The citation check in the foundation rejects any made-up IDs.
2. If `needsExpert` or confidence < 0.6, route to Product Support (the existing branch).
3. Render the citations as `[KB-xxxx vN] Title` at the end of the email and inline.
4. A footer states: "Drafted from governed knowledge for review."

## 5. Prompt rules

- Answer only from the passages.
- Every factual sentence needs a citation.
- If the passages don't answer the question, set `needsExpert`.
- Say whether the answer depends on the installed configuration.
- No pricing. No commitments.

## 6. Human in the loop and audit

The reply is a **draft**: a rep reviews and sends it, as today. The agent action logs the allowed, used and filtered
articles.

## 7. Fallback

Today's paragraph-copy behaviour, with path = *Rules fallback*.

## 8. Test set and acceptance

- **Test data:** the seeded technical question emails (§8.6), plus 2 questions whose answer is only in another customer's
  article or an export-controlled article.

| Measure | Bar |
|---|---|
| Seeded questions answered correctly with a correct citation | 100% |
| Restricted content used | 0 |
| Expected outcome for the restricted-only questions | `needsExpert` |

## 9. Rebuild in another environment

Run the foundation, then `load_seed.py` (knowledge articles with access fields), then deploy.

## 10. GitHub Copilot build prompt

```
Build A09 per agents/A09-technical-answer/BLUEPRINT.md (foundation required). Refactor SparesEmail.answer_question(): keep access filters, build
paragraph passages, call llm("A09", context=passages), route needsExpert/low confidence to the existing Product Support branch, record filtered
and cited articles. prompt.md, schema.json, tests.jsonl incl. two restricted-only questions. Deploy; report section 8.
```

## As built (Nov 23)

- **Where:** `SparesEmail.answer_question()` → `ai_answer()` in `integration/lam_integration.py`. Retrieval is unchanged
  (keyword score ≥ 2 plus the existing access filters: Export Control and customer-restricted articles are removed before
  the model sees anything). The model gets the top 3 allowed articles as passages `KB-xxxx#pN` and the asset
  (model, configuration, installed upgrades).
- **Output:** `{language, needsExpert, greeting, paragraphs[], configNote, appliesToConfig, caveats[], confidence, citations[]}`.
- **Code checks (any failure → the old paragraph-copy answer, path *Rules fallback*):** every part number appears in a
  passage; inline ids are only passage ids; at least one citation unless `needsExpert`; no money or dates; 200 words or fewer.
- **needsExpert:** Product Support task created, no customer email. Price and timing questions never set it.
- **Email:** `[KB-2005#p2]` is rendered as `[KB-2005 v1]` plus a Sources list; sent through `draft_email` (demo routing).
- **Logged:** agent action (Resolution, 520000004) with path, model, prompt version, latency and citations.
- **Tests:** 6/6 offline twice (EM-05, superseded part, turbo pump, customer-restricted, export-controlled, German with a price push).
- **Live:** EM-05 → AI path, 1.7 s, confidence 0.98, cites KB-2005 only, caveat "depends on the RF upgrade being installed".
