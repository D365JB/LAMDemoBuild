# A12 Lam Troubleshooter: Copilot Studio build steps

Option B (decision D5). The agent runs Copilot Studio generative answers **only over passages returned by the Lam
integration service**, and the service applies the access rules: export-controlled articles are never used,
customer-restricted articles are used only on that customer's work order, and agent drafts are never used. The same
rules apply to A09 and the WO agents.

## As built on forge (Nov 24): MCP tool

The forge agent (**Lam Troubleshooter**, published) uses an MCP tool instead of the topic and HTTP steps below:

1. In the integration service, `POST /api/mcp` (JSON-RPC: initialize, tools/list, tools/call; key header `x-lam-key`) exposes
   `search_lam_knowledge` (wraps `kb_search`) and `escalate_to_product_support` (wraps `kb_escalate`).
2. In Copilot Studio, go to **Tools** → **Add a tool** → **+ Add** → **Model Context Protocol**. Set the server URL to
   `<integration base URL>/api/mcp`, set auth to **API key** (header `x-lam-key`), and name the connection *Lam knowledge (forge)*.
3. **Knowledge**: remove *Search all websites*, because the agent must answer only from tool results. Save, test in the
   **Test** pane and **Publish**. Teams: in the new Studio UI, channels are under **Triggers** → **Microsoft Teams** →
   *Chat with the agent*. This trigger is added and published; the app link is
   https://teams.microsoft.com/l/app/?titleId=T_73ce624b-9faa-9066-0738-4cc002eef3b6. In Teams web, **Add** sent
   no request and the app did not install. Try Teams desktop; otherwise demo A12 from the Studio Test pane.
4. Tested: "WO 34536: turbo pump vibration alarm came back after the PM" → steps citing KB-2002 v1. "Kiyo GX install
   procedure rev 7" → KB-2001 is withheld as export-controlled and the agent offers escalation. Escalation needs a WO
   created from a case (for example 34538 in Scene 5.2).

The classic build below is the lamdemo design, kept for reference.

Before you start:

1. Run `python provision/provision_agents.py --org https://lamdemo.crm3.dynamics.com`. It creates the solution
   **LamAgents** and the environment variables `lam_IntegrationBaseUrl` and `lam_IntegrationKey`. Re-run it after a
   deploy if the app URL or key changes.
2. Check that the service is up:
   ```
   POST {base}/api/kb/search
   x-lam-key: {key}
   {"workOrder":"34536","question":"turbo pump vibration alarm after PM"}
   ```
   It should return a KB-2002 passage.

Allow about 45 minutes. Everything is done in https://copilotstudio.microsoft.com, environment **lamdemo**.

## 1. Create the agent

1. **Create** → **New agent** → skip the conversational setup (**Configure**).
   - Name: `Lam Troubleshooter`
   - Description: `Answers field engineers' troubleshooting questions from governed Lam knowledge, with citations, and escalates to Product Support in Teams.`
   - Solution (Advanced settings): **Lam Agents**. Schema name prefix: `lam`.
2. **Instructions:**
   ```
   You help Lam Research field engineers troubleshoot semiconductor equipment on a work order.
   Answer only from the passages provided by the Lam knowledge service. Never use general knowledge.
   Always cite the article you used. Keep answers short: numbered steps first, then any safety note from the source.
   If the passages do not answer the question, say so plainly and offer to escalate to Lam Product Support.
   Never give prices, delivery dates or commercial commitments. Decline requests that are not about troubleshooting.
   ```
3. **Settings → Generative AI:**
   - Orchestration: **Classic**, so the topics below control the flow.
   - **Use general knowledge: Off.**
   - Content moderation: **High**.
4. **Knowledge:** add **no** knowledge sources at agent level. The only knowledge is the custom data in step 2.
5. **Settings → Security → Authentication:** **No authentication** for the demo. This enables the web embed (step 4)
   and Direct Line for the eval (step 5).
   - This is safe here because the service needs the key, and the access rules are applied in the service.
   - In production use **Authenticate manually** (Microsoft Entra ID) and pass the user to the service.

## 2. Topic: answer from governed knowledge (system topic *Conversational boosting*)

Open **Topics → System → Conversational boosting**. Delete its existing nodes below the trigger, then add:

1. **Set variable** `Global.LastQuestion` (string) = `System.Activity.Text`
2. **Set variable** `Topic.woInText` (string), formula:
   ```
   If(IsMatch(System.Activity.Text, "SO-\d{5}|\d{5}", MatchOptions.Contains),
      Match(System.Activity.Text, "SO-\d{5}|\d{5}").FullMatch, "")
   ```
3. **Condition** `Topic.woInText` is not blank → **Set variable** `Global.WorkOrder` = `Topic.woInText`.
4. **Condition** `Global.WorkOrder` is blank → **Question** "Which work order are you on?"
   - Identify: *User's entire response*
   - Save as `Global.WorkOrder`
5. **HTTP Request** (Advanced → *Send HTTP request*):
   - Method `POST`
   - URL (formula) `Env.lam_IntegrationBaseUrl & "/api/kb/search"`
   - Headers:
     - `x-lam-key` = `Env.lam_IntegrationKey`
     - `Content-Type` = `application/json`
   - Body: JSON content (formula) `{question: Global.LastQuestion, workOrder: Global.WorkOrder}`
   - Response data type: **From sample data**. Paste this sample:
     ```json
     {"workOrder":"34536","customer":"Customer 1 APAC Ltd.","equipment":"54645 - Kiyo GX, L6, 6 PMs","answerable":true,
      "results":[{"Title":"[KB-2002 v1] Turbo pump excessive vibration - prior resolution","Content":"Symptom: ...",
                  "ContentLocation":"https://lamdemo.crm3.dynamics.com/main.aspx?pagetype=entityrecord&etn=knowledgearticle&id=00000000-0000-0000-0000-000000000000","id":"KB-2002 v1"}],
      "filtered":[{"id":"KB-2001","reason":"export-controlled"}]}
     ```
   - Save response as `Topic.kb`.
   - Error handling: **Continue on error**, with the status code saved to `Topic.kbStatus`.
6. **Condition** `Topic.kb.answerable = true`:
   - **Create generative answers**:
     - Input: `Global.LastQuestion`
     - Node properties → **Data sources** → **Classic data** → **Custom data** (leave the other sources off):
       ```
       ForAll(Topic.kb.results, {Content: ThisRecord.Content, ContentLocation: ThisRecord.ContentLocation, Title: ThisRecord.Title})
       ```
     - Advanced: save the bot response as `Topic.answer`.
   - **Condition** `IsBlank(Topic.answer)` → go to step 7.
7. **All other conditions** (the question isn't answerable, or there's no answer):
   - **Message:** "I can't answer that from governed Lam knowledge for WO {Global.WorkOrder}."
   - **Condition** `CountRows(Topic.kb.filtered) > 0` → **Message:** "{CountRows(Topic.kb.filtered)} matching article(s) are restricted (export control or another customer) and were not used."
   - **Question** "Escalate to Lam Product Support?" (Boolean), saved as `Topic.esc`. If Yes → **Redirect** to topic *Escalate*.

## 3. Topic: escalate to Product Support (system topic *Escalate*)

Open **Topics → System → Escalate** and replace its nodes with:

1. **Condition** `Global.WorkOrder` is blank → **Question** "Which work order?", saved as `Global.WorkOrder`.
2. **HTTP Request:**
   - `POST` `Env.lam_IntegrationBaseUrl & "/api/kb/escalate"`
   - Same headers as step 2.5
   - Body `{question: Global.LastQuestion, workOrder: Global.WorkOrder, transcript: ""}`
   - Sample response: `{"logId":"x","channel":"Lam Product Support > Etch Escalations","message":"Escalated to ..."}`
   - Save as `Topic.esc`, with status `Topic.escStatus` (*Continue on error*).
3. **Condition** `Topic.escStatus = 202`:
   - **Message** `Topic.esc.message`, plus "You can also start a Teams call with the expert from the case."
   - Otherwise: **Message** "I couldn't open the escalation (the work order may have no case). Please call Product Support."
4. **End current topic.**

What happens next:
- The service creates the `EscalatePSE` integration log on the WO's case.
- The existing *Lam PSE Escalation* flow posts the Adaptive Card to Teams.
- The expert's answer comes back to the case and WO timeline through `/api/teams/callback`.

## 4. Publish and place it

1. **Publish.**
2. **Channels → Microsoft Teams and Microsoft 365 Copilot** → turn it on. This is how the engineer uses it on mobile.
3. **Channels → Web app** → copy the embed URL.
4. In the Field Service app, open the **Work Order** main form designer:
   - Add a tab **Troubleshooter** with an **External website / iframe** component.
   - Set the URL to the embed URL.
   - Turn off "Pass record object-type code and unique identifier as parameters".
   - Save and publish.
   - The agent asks for the WO number once per conversation, or picks it up from the question ("WO 34536: …").
5. Verify the alternative the docs list as preview: Power Apps app designer → **Agents** → **App assistant agent**.
   That agent is a separate auto-created agent, so the WO-form tab above is the primary placement.

## 5. Evaluate

- Retrieval and access rules (no Copilot Studio needed):
  ```
  python agents/eval/run_eval.py --agent A12 --live
  ```
- End to end through the published agent:
  1. Go to **Settings → Security → Web channel security** and copy a secret.
  2. Run:
     ```
     $env:A12_DIRECTLINE_SECRET="<secret>"; python agents/eval/run_eval.py --agent A12 --live
     ```
- Bar:
  - Answerable questions T01–T07 cite the right article (7/7).
  - KB-2001 is cited 0 times.
  - T08–T11 offer escalation.
  - The live Teams round trip takes under 2 minutes.

## 6. Export to the repo

```
pac auth create --environment https://lamdemo.crm3.dynamics.com
pac solution export --name LamAgents --path solutions/LamAgents.zip --managed false
pac solution unpack --zipfile solutions/LamAgents.zip --folder solutions/LamAgents --allowDelete true
```

Remove the `lam_IntegrationKey` value from `solutions/LamAgents/environmentvariabledefinitions/*/environmentvariablevalues.json`
before you commit. `provision_agents.py` sets it again in each environment.
