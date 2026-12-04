# A13 – Knowledge drafting

| | |
|---|---|
| POC | §9.4: "drafts knowledge candidates, with their sources, from the debrief, the pass-down, and the escalation resolution. The agent cannot publish; each candidate waits for a named person's validation, and every agent action is logged." §8.5: "The case resolution becomes a parts knowledge candidate with no separate article." Measured on candidates accepted without major rework. |
| Pattern | P3 Draft |
| Agent choice value | 520000008 (KB Draft) |
| Today | `fs_debrief()` creates a **templated** `knowledgearticle` draft with `lam_source = Debrief`, `lam_citations`, `lam_validator` ("must validate; the agent cannot publish"), linked to the WO and case, and an `agent_action`. The pass-down note is also templated. |
| Target | Built-in where it fits (cases); the model writes the draft from the real debrief, pass-down and escalation text for work orders. Publishing stays with the named validator. |

## 1. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| **Customer Knowledge Management Agent** (Customer Service) | After a case is closed, analyses it and creates or updates knowledge articles. Admin settings control sources and approval. | Works from **cases**, not WO debriefs or pass-downs. Must be checked against our `lam_` fields and validator rule. | **Use** for §8.5 (spares case resolution → candidate). Enable it in the Copilot Service admin center → Knowledge. Verify it in lamdemo. |
| Copilot "Generate knowledge draft" from a case | Rep-triggered draft on case resolution | Manual trigger | Use as backup for §8.5 |
| Knowledge article approval workflow (native states: Draft → Approved → Published; publish privilege) | Native control over publishing | – | **Use**: the agent's identity has no publish privilege. This is the proof that it "cannot publish". |

**Decision:**
- **§8.5 (case):** use the built-in feature.
- **§9.4 (WO debrief, pass-down, escalation):** custom Foundry draft in `fs_debrief()`.
- Both land as **Draft** knowledge articles that the validator must publish.
- Label: *Native (CS KM Agent) + Custom AI (FS)*.

## 2. Build design (FS custom part)

1. **Inputs:**
   - the debrief (WO notes, completed service tasks, parts used, labor)
   - the pass-down note
   - the escalation question and answer (`complete_escalation()` output on the case)
   - the alarm
   - the procedure and prior-resolution passages cited
2. `llm("A13", ..., context=passages)` returns `{title, symptom, cause, resolution, verification, safetyNotes[], appliesTo{model, config}, citations[], confidence}`.
3. Code renders the article HTML, keeps `lam_source`, `lam_citations` and `lam_validator`, and links the WO and case.
4. The **pass-down note** also comes from the model (a second small call) instead of the template.
5. **Security:** the Container App's application user role must **not** have the knowledge article Publish privilege.
   `provision_agents.py` checks this. This is the evidence that the agent cannot publish.
6. **Measure:** when the validator publishes, compare the published content with the draft (character-level diff ratio).
   Accepted without major rework means a diff below 20%. Record it on `lam_agentaction`.

## 3. Prompt rules

- Write only from the supplied debrief, escalation and cited passages.
- Every resolution step needs a source.
- Include safety notes only if a source has them.
- Use a neutral technical tone.
- No customer names.

## 4. Fallback, tests, acceptance

- **Fallback:** today's template, with path = *Rules fallback*.
- **Tests:** 3 debrief sets (turbo pump, RF match, chamber leak), each with an expected article written by a person.

| Measure | Bar |
|---|---|
| Judge score (rubric: accuracy, sources, completeness, safety) | ≥ 4/5 |
| Unsupported claims | 0 |
| Publish attempts by the agent | 0 (and the privilege is absent) |

## 5. Rebuild in another environment

- **Manual:** enable the Customer Knowledge Management Agent.
- **Code:** run the foundation, the security check in `provision_agents.py`, then deploy.

## 6. GitHub Copilot build prompt

```
Build A13 per agents/A13-knowledge-drafting/BLUEPRINT.md (foundation required). In fs_debrief() replace the templated article and pass-down with
llm("A13") outputs (validated, citations checked), keep lam_source/lam_citations/lam_validator and links. Add privilege check (no Publish on the
integration app user role) to provision_agents.py. Record draft-vs-published diff when the article is published. Write oob-config.md with exact
steps to enable the Customer Knowledge Management Agent. prompt.md, schema.json, tests.jsonl. Deploy; report section 4.
```

## 7. As built (Nov 24)

- **Evidence (code):** `_a13_draft()` builds the sources the model may cite:
  - ALARM: the case alarm code, the model and the as-maintained configuration.
  - DEBRIEF: the WO service tasks with their parts, safety and QC, the parts used, the labor, the engineer's notes and the open items.
    The engineer's notes are `DEBRIEF_NOTES` (scripted mobile entry) unless the Debrief log request carries `notes`.
  - ESCALATION: the PSE question and the expert's Teams answer, only when the case was answered.
  - KB passages: the WO's procedure article, plus any KB the task safety text cites (e.g. KB-2003 for the cobot lift).
- **Model:** `llm("A13")` (pack prompt ddc49b8f3a) returns the article fields and the pass-down `{done, open}` in one call.
  This replaces the planned second call.
- **Code checks** (`_a13_check`); if any fails, the template is used and the reason is logged:
  - Every resolution step ends with a source id.
  - No part number that the evidence does not contain.
  - No source id that wasn't supplied.
- **Output:**
  - A Draft `knowledgearticle` with `lam_source` = Debrief, the citations and the validator, linked to the WO and case.
  - An agent action recording the AI/Rules path, model, latency, prompt version, citations, the check result and the draft text.
  - The pass-down note, titled "drafted by Copilot" or "drafted by Copilot, template".
- **Never publishes.** `provision_agents.py` checks the app user for `prvPublishKnowledgeArticle`. In lamdemo it WARNs,
  because the app user is System Administrator; this is a known demo gap, see `oob-config.md`.
- **Measure:** run `measure.py --org …` after the validator publishes. It writes `publishedChange`
  (1 − difflib ratio vs. the draft) to the agent action. Under 20% counts as accepted.
- **Eval:** 4 debrief sets, judge ≥ 4 (the judge now sees the sources). 4/4 on consecutive runs. The sets:
  - turbo pump
  - RF match with an expert answer and an irrelevant KB
  - chamber leak with an unconfirmed cause
  - the live source layout with step order
- **Live (lamdemo, WO 34538):** AI path, confidence 0.97, checks passed.
  - LOTO and the cobot lift come before the replacement.
  - Cites KB-2002 and KB-2003.
  - The article stays Draft.
- **§8.5 (cases):** built-in Customer Knowledge Management Agent, set up manually per `oob-config.md`.
