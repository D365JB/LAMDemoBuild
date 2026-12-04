# A13 – Built-in part: Customer Knowledge Management Agent (§8.5, cases)

The built-in Customer Service agent covers the **spares case resolution → knowledge candidate** step (§8.5). The custom
Foundry draft in `fs_debrief()` covers field service (§9.4). Both produce **Draft** articles that a named person publishes.

Source: [Manage Customer Knowledge Management Agent](https://learn.microsoft.com/dynamics365/customer-service/administer/admin-km-agent).

## Manual setup in lamdemo (about 10 minutes, admin)

1. Copilot Service admin center → **Support experience** → **Knowledge** → **Customer Knowledge Management Agent** → **Manage**.
2. **Case** tab → **Real-time creation** → select *Let Copilot use information from current case to create knowledge articles*.
3. **Manage rules** → **New**, rule name `Lam spares technical cases`, with conditions:
   - Case type = *Spares* (or Origin = Email)
   - Case has a technical answer (`lam_escalation` contains data)

   This keeps order-status cases out of the knowledge base.
4. **Case attributes**: keep title, description, resolution and notes. Add *Email* (the A09 answer is the resolution email).
5. Leave historical (bulk) creation **off** for the demo, so that only the live case creates an article.
6. Optional backup: in the case resolution step, keep *propose a knowledge article* selected. The rep can then use
   **Generate knowledge draft** from the case.

## Who can publish

- Articles land in the native knowledge review and publish workflow as **Draft**.
- The demo validator is Product Support (Dr. Elena Rossi).
- She publishes from Knowledge articles → Draft → **Publish**.

## Verify

1. Resolve the EM-05 case (CAS-…, liner after the RF upgrade).
2. Within a few minutes, a new Draft article appears under Knowledge articles, created by the Customer Knowledge
   Management Agent.
3. Confirm it is not published, and that it does not repeat KB-2005 verbatim. The agent compares the case with existing
   articles first, so it may decide no new article is needed. That outcome is valid; show the decision.

## Honest labelling

- **Spares case to article:** *Native (CS KM Agent)*. Microsoft's agent, configured, not built.
- **Work order debrief to article and pass-down:** *Custom AI (A13)*. Foundry gpt-5.4-mini, with code checks and a
  template fallback.
- **Publish control:** in lamdemo the integration app user is **System Administrator**, so it technically holds
  `prvPublishKnowledgeArticle`.
  - The service code only ever creates Draft articles.
  - `provision_agents.py` reports this as a WARN.
  - In production, the service runs under a role without that privilege.
