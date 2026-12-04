# A11 – Work order from alarm

| | |
|---|---|
| POC | §9.4 (5.2): "the work order is generated from the parsed tool alarm data and created only after the service coordinator reviews and accepts it". Measured on generated WOs accepted without change. |
| Pattern | P1 Extract (alarm → symptom and likely cause) + P4 Rules |
| Agent choice value | 520000006 (WO Gen); troubleshooter diagnosis 520000007 |
| Today | `ei_alarm()`: asset lookup, duplicate suppression (same tool and code within 10 minutes), `coverage_at()`, Machine Down case. `fs_proposewo()`: `_kb_match()` keyword match to a prior resolution; proposes a WO (Corrective Maintenance, `lam_procedureref`, parts, skills); `fs_acceptwo()` creates it after the coordinator accepts. |
| Target | The model reads the alarm payload and tool history and writes the WO description, symptom, probable cause and suggested parts and skills, citing knowledge. Duplicates, coverage, export class, resource exclusions and creation-on-accept stay as rules. |

## 1. What Lam sees

1. An Equipment Intelligence alarm arrives.
2. A Machine Down case opens, and the duplicate alarm is suppressed (rules).
3. The proposed WO shows:
   - a readable problem statement
   - a probable cause with citations (a prior resolution and an FCO)
   - suggested parts and skills
   - the coverage
4. The coordinator selects **Accept**, and the WO is created.
5. The measure is shown as: accepted without change, Yes/No.

## 2. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Connected Field Service (IoT alerts → case/WO rules) | Native IoT alert → case → WO path | Rule-based conversion. No AI-written diagnosis. The demo uses Event Hub plus a custom path today. | **Use + extend**: talk track. Optionally store alarms as `msdyn_iotalert` if time allows. |
| Copilot work order summary (FS web and mobile) | Summarises the created WO | After creation, not proposal | **Use**: enable it and show it on the accepted WO |
| Field Service Copilot form-fill assistance | Suggests field values | Manual, field by field | Assist only |
| Agent feed (Field Service) | Supervises agent-generated tasks | Built-in agents only, for now | Mention only; to verify |

**Decision: custom (Foundry) for the proposal; built-in for the summary.** Label it *Custom + AI / Native summary*.

## 3. Build design

1. `fs_proposewo()`:
   1. Retrieve the candidate articles with `_kb_match` (keep the access filter) plus the tool's last 5 WOs.
   2. Call `llm("A11", {alarm, asset, history}, context=passages)`.
   3. Get back `{title, problem, probableCause, citations[], suggestedParts[], suggestedSkills[], procedureRef|null, confidence}`.
2. **Code checks:**
   - parts must exist and be valid for the tool model
   - skills must exist as `characteristic`
   - `procedureRef` must be one of the cited articles
3. Coverage, priority and incident type stay as rules.
4. The troubleshooter diagnosis (`AGENT_TROUBLE` action) uses the same output.

## 4. Human in the loop, fallback, tests

- **Human in the loop:** the coordinator accepts (unchanged). Record whether the proposal was accepted unchanged, by
  comparing the WO fields at accept time with the proposal.
- **Fallback:** today's `_kb_match` proposal, with path = *Rules fallback*.
- **Tests:** seeded alarms (`data/seed/alarms.csv`), with the duplicate and an alarm with no knowledge match.

| Measure | Bar |
|---|---|
| Correct probable-cause citation | ≥ 90% |
| Duplicates suppressed (rules) | 100% |
| Accepted without change in rehearsal | Yes |

## 5. Rebuild in another environment

Code only. Enable Copilot work order summary in the Field Service settings (manual).

## 6. GitHub Copilot build prompt

```
Build A11 per agents/A11-wo-from-alarm/BLUEPRINT.md (foundation required). In fs_proposewo() add llm("A11") over alarm, asset, recent WO
history and _kb_match passages; validate parts/skills/procedureRef in code; keep ei_alarm() dedup and coverage rules unchanged; record
accepted-unchanged in fs_acceptwo(). prompt.md, schema.json, tests.jsonl from data/seed/alarms.csv. Deploy; report section 4.
Also list the manual admin step to enable Copilot work order summary.
```
