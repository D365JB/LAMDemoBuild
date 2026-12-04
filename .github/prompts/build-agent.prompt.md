---
mode: agent
description: Build or rebuild one Lam demo agent from its blueprint in agents/
---

# Build a Lam agent from its blueprint

Arguments: `${input:agentId:Agent ID, e.g. A04}` `${input:orgUrl:Dataverse org URL}` `${input:resourceGroup:Azure resource group}`

Do the following in order. Stop and report if any step fails.

1. Read `agents/README.md` (the design rules are mandatory) and `agents/00-foundation/BLUEPRINT.md`.
2. Check the foundation is in place in this repo and environment:
   - `llm()`, `AGENT_PACK` and `/api/health/ai` exist in `integration/lam_integration.py`
   - the AI resources exist in `infra/main.bicep`
   - the F5 columns exist (run `provision/provision_agents.py --check`)

   If anything is missing, build the foundation first by following its "GitHub Copilot build prompt".
3. Read `agents/<agentId>-*/BLUEPRINT.md`. Follow its "GitHub Copilot build prompt" section, using the design in the
   other sections. Constraints:
   - The integration service is a single Python file that uses the **standard library only** (no pip on the container).
   - Keep the rules fallback and `AI_MODE=rules` behaviour exactly as it is today.
   - Don't change existing entities, columns or option values. Only add new ones.
   - Code calculates every number, price, date and decision. The model reads, explains and drafts.
   - Every run writes `lam_agentaction` with the path, model, latency, citations and prompt version.
4. Deploy:

   ```powershell
   infra/deploy.ps1 -ResourceGroup ${input:resourceGroup} -DataverseUrl ${input:orgUrl}
   ```

   Then run any provision or seed steps the blueprint names.
5. Validate:

   ```powershell
   python agents/eval/run_eval.py --agent ${input:agentId}
   ```

   Then run it with `--live`, if the blueprint supports it.
6. Report:
   - the files changed
   - the acceptance table from the blueprint, with actual results
   - any manual steps still needed: licences, connections, admin toggles, Copilot Studio publishing

   Do not mark the agent done unless every acceptance bar is met.
