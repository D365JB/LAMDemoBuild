# A10 – Install micro-schedule from the published procedure

| | |
|---|---|
| POC | §9.4 (5.1): "generated from the published install procedure, re-sequenced around part shortages, and released only after the install team lead reviews it". Measured on the share of tasks released without change. |
| Pattern | P1 Extract (procedure → task graph) + P4 Rules (sequencing) |
| Agent choice value | 520000005 (Micro) |
| Today | `fs_microschedule()` loads the procedure article (`lam_procedureref`) and **parses steps with `_steps(kb)`**, a fixed format. It checks Kinaxis kit supply, re-sequences around shortages, and writes `msdyn_workorderservicetask` rows. `fs_releaseschedule()` releases after review. Reviewer changes are kept (`lam_changedbyreviewer`). |
| Target | The model turns any procedure layout into a structured task graph. The existing sequencer and shortage logic stay unchanged. The model also writes a short "why this order" explanation for the team lead. |

## 1. What Lam sees

1. On the install WO, the presenter selects **Generate micro-schedule**.
2. The tasks appear with durations, dependencies, required kits, skills and safety holds. Each task cites a procedure
   step, for example "PRC-INST-2300 §4.2".
3. Two tasks are moved later because of a part shortage, with the reason shown.
4. The team lead edits one duration and selects **Release**.
5. The measure is shown as: tasks released without change, X/Y.

## 2. Inputs and outputs

| | |
|---|---|
| Input | Procedure article HTML; the tool model; site constraints (move-in date, shift hours) |
| Output | `{tasks[{n, name, procedureRef, hours, dependsOn[], part\|null, qty\|null, skill\|null, safetyHold: bool}], confidence, citations[]}` |
| Then (code, unchanged) | Kinaxis supply check → shortage re-sequencing → service task records |
| Optional second call | `llm("A10-explain", plan)` returns a 3–5 bullet explanation for the team lead |

## 3. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Scheduling Operations Agent (Field Service, preview) | Optimises **resource** schedules on the schedule board | Doesn't build task sequences from a procedure | Not a fit (could be shown for crew booking) |
| Resource Scheduling Optimization | Optimises bookings | Same | Not a fit |
| Copilot inspection template creation | PDF → inspection template | Different artefact | Not a fit |
| Incident types and service task types (native) | Task templates for each incident type | Fixed lists. Not generated from the procedure and not re-sequenced around shortages. | **Use** as the task record type |

**Decision: custom (Foundry turns the procedure into tasks) plus the existing sequencing code.** Label it *Custom + AI*.
Lam explicitly includes planning algorithms in scope, so the sequencer stays visible.

## 4. Build design

1. Add `_steps_ai(kb)`, which calls `llm("A10", ...)` with the procedure HTML. Check:
   - task numbers are unique
   - `dependsOn` has no cycles
   - every `procedureRef` exists in the procedure text
   - hours are between 0.25 and 24
2. `fs_microschedule()` uses `_steps_ai`, falling back to `_steps`. Everything after it is unchanged.
3. Write the explanation to the WO pass-down note.

## 5. Human in the loop and audit

- **Release** stays with the team lead (`fs_releaseschedule`).
- When the schedule is released, record the changed and unchanged task counts on `lam_agentaction`. This is the POC
  measure.

## 6. Fallback

`_steps(kb)` (today's parser), with path = *Rules fallback*.

## 7. Test set and acceptance

- **Test data:** the published install procedure, plus a second layout variant of the same procedure (table instead of
  numbered list).

| Measure | Bar |
|---|---|
| Task graph equal to the expected graph (both layouts) | Yes |
| Tasks released without change (live rehearsal) | ≥ 80% |

## 8. Rebuild in another environment

Code only, plus the seeded procedure article.

## 9. GitHub Copilot build prompt

```
Build A10 per agents/A10-micro-schedule/BLUEPRINT.md (foundation required). Add _steps_ai() with validation (unique n, acyclic dependsOn,
procedureRef present, hours bounds) and use it in fs_microschedule() before _steps(); add optional explanation call; record released-unchanged
counts in fs_releaseschedule(). prompt.md, schema.json, tests.jsonl with a second procedure layout. Deploy; report section 7.
```
