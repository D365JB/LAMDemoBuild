# A08 – Exception resolution (case to supply)

| | |
|---|---|
| POC | §8.4 exception-resolution agent (use case 4.5); §8.3 exceptions: missing price, sender scope, supply shortage, dormant part, supply commit slip, credit hold, quality block, trade restriction |
| Pattern | P4 Rules + P3 Draft |
| Agent choice value | 520000004 (Resolution) |
| Today | `SparesEmail.place_order()` and `order_change()` detect each exception with rules. They create typed tasks (`TASK` values) and choose expedite options (`EXPEDITE`: Lateral Sourcing, Faster Transport, Allocation) against the cost-to-expedite threshold. |
| Target | Detection, options and thresholds stay as rules. The model: (1) writes a recommendation that explains the options to the task owner, and (2) drafts the customer update when a commitment changes (for example, a supply commit slip). |

## 1. What Lam sees

- **Task owner:** the exception task shows a recommendation, for example: "Lateral source 2 units from plant 2100: +$480,
  under the $1,000 threshold, arrives 1 day after the need date. Faster transport alone misses the date."
- **Customer:** when a supply commit slips, a draft update email is waiting on the case for the rep to send.

## 2. Built-in feature assessment

| Feature | Covers | Decision |
|---|---|---|
| Copilot case summary / Ask a question | The rep understands the case | Assist only |
| Copilot Draft emails | The rep drafts the customer update by hand | **Assist**: the same outcome by hand. The agent pre-drafts it. |
| Supply chain / Kinaxis | The source of options (mocked) | Integrated (simulated) |

**Decision: rules plus a Foundry explanation and draft.** Label it *Custom rules + AI draft*.

## 3. Build design

1. Make each exception branch return `{exceptionType, facts{}, options[{name, cost, eta, meetsNeed}], ruleChoice}`.
2. Call `llm("A08", ...)` and get back `{recommendation, customerUpdate{subject, bodyHtml}|null, confidence, citations:[]}`.
   The recommendation must name `ruleChoice` and must not pick a different option. This is checked in code.
3. Write the recommendation into the task description. Create the customer update as a **draft** email regarding the case.
   It's never sent automatically, because it changes a commitment.

## 4. Prompt rules

- Explain; don't decide.
- Use only the numbers in `facts` and `options`.
- In the customer update, state the new date and the reason in plain language. Don't name internal plants or systems.

## 5. Fallback, test and acceptance

- **Fallback:** today's task text, with no customer draft. The rep can use Copilot Draft emails instead.
- **Tests:** one per §8.3 exception.

| Measure | Bar |
|---|---|
| Recommendation names the rule's choice | 100% |
| Numbers in the text that aren't in `facts` | 0 |
| Customer drafts that pass the judge rubric | ≥ 90% |

## 6. Rebuild in another environment

Code only.

## 7. GitHub Copilot build prompt

```
Build A08 per agents/A08-exception-resolution/BLUEPRINT.md. Refactor exception branches in SparesEmail.place_order()/order_change() to emit the
structured object in section 3.1 without changing outcomes; add llm("A08") with validation; write recommendation to the task and a draft email
(never sent) for commitment changes. prompt.md, schema.json, tests.jsonl; deploy; report section 5.
```
