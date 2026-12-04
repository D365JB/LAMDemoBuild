# A06 – Entitlement

| | |
|---|---|
| POC | §8.4 entitlement agent; §8.6 data: expired contract, a tool not linked to its contract, two overlapping contracts, default entitlement terms |
| Pattern | P4 Rules + explanation |
| Today | `SparesEmail.entitlement()` (spares) and `coverage_at()` (alarms and work orders) are rules over native `entitlement` and agreement records. |
| Target | The decision stays in rules, so it gives the same answer every time and can be audited. The model writes a short explanation of the decision for the case. |

## 1. Recommendation

**Use the built-in records and keep the rules. Add the AI explanation only if there's time.** An entitlement decision is
contractual: Lam will expect the same answer every time and a clear trace. Using a model here adds risk and no value. The
POC wording "entitlement agent" is met by an automated agent step that applies native entitlements and records its
reasoning.

## 2. Built-in feature assessment

| Feature | Covers | Decision |
|---|---|---|
| Customer Service entitlements (native), applied to cases | Entitlement records, terms and decrementing; picks the default entitlement for the case | **Use**: already the data model |
| Field Service agreements and customer assets | Coverage for each tool | **Use** |
| Copilot case summary | Can mention the entitlement on the case | Assist only |

## 3. Build design

1. Make sure every rule outcome produces a structured `decision`:

   ```
   {coverage, source_record, rule_applied, alternatives_considered[], reason_codes[]}
   ```

   It must cover:
   - expired contract → default terms
   - tool not linked to its contract → resolved by serial number from the installed base
   - two overlapping contracts → most specific first, then the latest start date
2. **Optional (0.5 day):** `llm("A06", decision)` writes a two-sentence `explanation`, saved to the case's entitlement
   note. Check that it mentions the `source_record` name and adds no numbers that aren't in `decision`.
3. Label it *Configured + Custom rules* in the capability matrix. If the explanation is added, label it *+ AI
   explanation*.

## 4. Fallback, test and acceptance

- **Fallback:** a template sentence built from `reason_codes`.
- **Tests:** the 4 §8.6 entitlement cases.

| Measure | Bar |
|---|---|
| Decisions correct | 4/4 (rules) |
| Explanations accurate (judge) | 4/4 |

## 5. Rebuild in another environment

Code only.

## 6. GitHub Copilot build prompt

```
Build A06 per agents/A06-entitlement/BLUEPRINT.md. Make entitlement() and coverage_at() return a structured decision object per section 3.1
without changing outcomes (verify with the four 8.6 cases). Optionally add llm("A06") explanation with validation. Report section 4.
```
