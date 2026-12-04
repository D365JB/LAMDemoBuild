# X01 – Knowledge in the flow (no search)

| | |
|---|---|
| POC | §4.1 (cross-cutting): knowledge in the flow of work without a search, with citations and access rules including export control, measured across all scenarios. Per-scenario sections: §5.5, §6.5, §7.5, §8.5, §9.5. |
| Pattern | Configuration (no model) |
| Today | Story tabs and agent cards show cited articles. There's no built-in knowledge panel on the forms. |

## 1. Built-in features used

| Where | Built-in feature | Configuration |
|---|---|---|
| Case form (spares, alarm) | **Knowledge search control** with automatic suggestions from case fields (title, product, asset) | Add it to the case form and turn on "auto-suggest from field values". Filter by product. |
| Work order form | Knowledge search control or the knowledge articles subgrid; FS mobile knowledge tab | Add it to the WO form and the mobile form; filter by incident type and product |
| Quote and opportunity | Copilot "Information assistance" (SharePoint collateral) + the `lam_specresponse` subgrid (A02) | Enable it in Sales Copilot settings and point it to the collateral library |
| All | Copilot side pane | Already enabled; verify on the custom app |

## 2. Access rules

- **Use Dataverse security:** see A12 Option A. Export-controlled and customer-restricted articles are only readable by
  allowed teams. The built-in search, suggestions and Copilot all respect it, so there's one rule everywhere.

## 3. Measuring "without a search" (evidence pack)

- For each scene, count how many pieces of knowledge are shown automatically (suggestions, agent citations) out of the
  number needed.
- Agent citations come from `lam_agentaction.lam_citations`. Built-in suggestions are counted during the rehearsal (from
  the run sheet).

## 4. Rebuild in another environment

All of this is form and setting configuration. Export it in the main Lam solution. `oob-config.md` lists the admin
toggles.

## 5. GitHub Copilot build prompt

```
Implement X01 per agents/X01-knowledge-in-flow/BLUEPRINT.md: add the knowledge search control (auto-suggest from field values) to the case and
work order main forms via provision scripts (FormXml), add knowledge to the FS mobile WO form, and write oob-config.md with the admin settings.
Do not change existing form sections. Verify in the browser and report.
```
