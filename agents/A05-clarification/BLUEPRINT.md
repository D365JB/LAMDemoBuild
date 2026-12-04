# A05 – Clarification

| | |
|---|---|
| POC | §8.4 clarification agent (use cases 4.1 and 4.2) |
| Pattern | P3 Draft |
| Agent choice value | 520000003 (Clarify) |
| Today | In `SparesEmail.run()` and `run_clarify_change()`, missing data produces fixed-text questions. The case goes to *Waiting for Details* with "N question(s) sent". |
| Target | The question list is still decided by code. The model writes the customer email: polite, specific, in the sender's language, and quoting what they wrote. |

## 1. What Lam sees

- The case is set to *Waiting for Details*.
- The email to the buyer reads naturally, for example: "You asked for 3 edge rings for tool 54645, but didn't give a
  ship-to. Which of these docks should we use: 4410 Fab 2 Dock A or 4411 Fab 2 Dock B?"
- The agent card lists the questions and the facts they came from.
- When the buyer replies on the thread, A04 picks up the reply and the order continues.

## 2. Inputs and outputs

| | |
|---|---|
| Input (code) | `questions[{field, reason, options[]}]` decided by the rules (missing ship-to, unknown part, unknown order, missing quantity, sender scope); the original email excerpt; the contact name; the language detected by A04 |
| Output | `{subject, bodyHtml, questions[], language, confidence, citations:[]}` |
| Writes | An outgoing `email` regarding the case. Status: see §6. |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Copilot Draft emails (Customer Service) | A rep drafts a reply from case context with predefined prompts | Needs a person to open the case. Not triggered by the intake rules. | **Assist only.** Show it as the rep's tool for follow-up. |
| Case Management Agent follow-up | Follows up on and closes cases | Generic follow-up, not data-specific questions | Not used |

**Decision: custom (Foundry).** Label it *Custom + AI*.

## 4. Build design

1. Change the existing clarification branch to build a structured `questions` list instead of text.
2. Call `llm("A05", ...)`.
3. Check the result:
   - every question appears in `bodyHtml`
   - no new commitments: no dates, prices or "we will ship"
   - the language matches
4. Create the email using the existing email creation code.

## 5. Prompt rules

- Ask only the questions given, in the order given.
- Offer the options supplied.
- Quote the customer's own words.
- Make no promises about price, stock or dates.
- Write in `language`.
- Keep it under 120 words.

## 6. Human in the loop and audit

- **Default: sent automatically.** The questions are fixed by rules, and the text is checked as above.
- **Optional (Lam may ask):** create the email as a draft for the rep to send. This is controlled by environment
  variable `CLARIFY_SEND=auto|draft`.
- `lam_agentaction` records the questions and the email text.

## 7. Fallback

Today's fixed-text questions, with path = *Rules fallback*.

## 8. Test set and acceptance

| Measure | Bar |
|---|---|
| Clarification cases in the seed: all questions present | 100% |
| Commitments in the text | 0 |
| Local-language case written in the sender's language | Yes |
| Rubric score (judge, 1–5) | ≥ 4 |

## 9. Rebuild in another environment

Code only. Depends on the foundation and A04.

## 10. GitHub Copilot build prompt

```
Build agent A05 per agents/A05-clarification/BLUEPRINT.md (requires 00 and A04).
Refactor the clarification branches in SparesEmail (run, run_clarify_change) to produce a structured questions list; add llm("A05") with
validation per section 4; env var CLARIFY_SEND (auto|draft). Create prompt.md, schema.json, tests.jsonl. Deploy, run_eval --agent A05, report section 8.
```

## As built (Nov 23)

- Rules build `questions[{field, ask, options, mustMention}]` (unknown part, missing part, ship-to with the contact's authorised docks, order not found). `llm("A05")` returns `language, greeting, paragraphs[], questionsAsked[]` (language comes first in the schema so the model picks it before writing).
- Code checks before the text is used: question count matches, each question appears in the text, every mustMention (part / order number, ship-to codes) is present, no commitment words (price, cost, stock, USD/EUR/$, dates, "we will ship/deliver", "within N days"), 170 words or fewer. On any failure: fixed text, path "Rules fallback", [WARN] note.
- Subject is fixed by code (carries the case number). Signature added by code.
- Sent automatically via `SendEmail` to `LAM_DEMO_MAILTO` (agardiner_jmb2@outlook.com) from `LAM_EMAIL_FROM`, with a demo-routing line naming the real contact. Mailbox setup: `provision/provision_email.py`.
- Tests: `tests.jsonl` 6 judge tests (EM-09, order not found, German, no part, price/date push, Japanese): 6/6 twice. The code checks also pass on all 6 outputs.
- A04 fix found in the live run: the model once classified EM-10 (order change while the tool is down) as Machine Down. The prompt now says a change to an existing order stays Change, and code overrides to Change/Cancellation when the text names an order number plus change words.
