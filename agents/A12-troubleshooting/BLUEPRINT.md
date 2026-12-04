# A12 – Troubleshooting assistant and expert escalation (in the work order)

| | |
|---|---|
| POC | §9.4 (5.2): "the engineer's questions are answered only from governed, published knowledge, with citations to the sources, and when the assistant cannot resolve the issue, the engineer reaches an expert from the work order". Measured on seeded questions answered correctly with a citation. §9.5: access rules including export control. |
| Pattern | P2 Answer with citations (conversational, user-facing) |
| Agent choice value | 520000007 (Trouble) |
| Today | The troubleshooter is a single `agent_action` written from `fs_proposewo()` (a keyword match), so there's no conversation. **Escalation is built:** `fs_escalatepse()` posts an adaptive card to the Teams PSE channel through the Power Automate flow `lam_TeamsFlowUrl`, and `complete_escalation()` writes the answer back to the case. |
| Target | A real conversational assistant inside the work order (web and mobile). It answers only from published, allowed knowledge, with citations. When it can't answer, it escalates using the existing Teams flow, with the conversation attached. |

## 1. What Lam sees

1. The field engineer opens the WO, on mobile or on the web.
2. They open **Lam Troubleshooter** and ask: "Turbo pump vibration alarm after PM – what should I check first?"
3. The answer comes back with numbered steps and citations [KB-xxxx vN], each linking to the article.
4. They ask a question that isn't covered. The assistant says it can't answer from governed knowledge and offers
   **Escalate to Product Support**.
5. The card appears in the Teams PSE channel. The expert answers, and the answer appears in the chat and on the case
   timeline.
6. An export-controlled article is never cited for a user who isn't allowed to see it.

## 2. Built-in feature assessment

| Feature | Covers | Gap | Decision |
|---|---|---|---|
| Copilot in Field Service web (side pane, natural-language Q&A) | Questions about **record data** | Not grounded on the knowledge base with citations; no escalation | Assist only |
| Copilot in Field Service mobile | WO summary and update by text or speech | No knowledge Q&A with citations | Assist only (show the WO summary) |
| Customer Service "Ask a question" | Knowledge-grounded answers with citations | Customer Service apps, not the FS mobile WO. Doesn't apply our export-control field. | Not the main option |
| **Copilot Studio agent** with Dataverse knowledge (knowledge articles), published to Teams and embedded in the model-driven app | Generative answers with citations, topics, a Power Automate action for escalation, user authentication | Restricting by `lam_accessrestriction` needs a filtered source (see §3) | **Use + extend: the main option** |
| Teams collaboration in Field Service (successor to Remote Assist) | Expert video call from the WO | Real-time call, not Q&A | **Use** for the expert call after escalation (covers gap #3) |

**Decision: Copilot Studio (built-in product, configured), plus the existing Teams flow.** Label it *Configured (Copilot
Studio) + Integrated (Teams)*.

## 3. Build design (Copilot Studio)

1. **Agent:** `Lam Troubleshooter`, created in the **`LamAgents` solution**, with authentication "Authenticate with
   Microsoft". Instructions: answer only from knowledge; always cite; if not found, offer escalation; never give
   pricing; refuse requests outside troubleshooting.
2. **Governed knowledge source (access rules).** Built-in Dataverse knowledge doesn't filter by our custom field, so
   restrict at the source:
   - **Option A (recommended):** Dataverse security. Export-controlled and customer-restricted articles are owned by a
     team or business unit that field engineers can't read. The Copilot Studio Dataverse knowledge source respects the
     user's security, so they are never retrieved. Configure this in `provision_agents.py`: an `Export Controlled` team
     and article ownership.
   - **Option B:** a Copilot Studio action calls the integration service `/api/kb/search?q=&user=`. The existing filter
     logic returns allowed passages, and generative answers run over them. This uses more custom code. Use it only if
     Option A can't be shown.
   - Only **Published** articles are used. Drafts and candidates are excluded by state.
3. **Escalation topic:** triggered by "escalate", "talk to an expert", or no answer.
   1. Collects the question and the WO number. The WO context is passed by the embed.
   2. Calls a Power Automate flow inside the solution that creates a `lam_integrationlog` (`fs.escalatepse`). The existing
      service posts the card.
   3. Waits for the answer or tells the engineer they'll be notified, and offers a Teams call.
4. **Where it appears:**
   - Model-driven Field Service app: a side pane or custom page that embeds the agent, with the WO ID passed as context.
     **Verify** the current supported way to embed a Copilot Studio agent in a model-driven app.
   - Field Service mobile: the Teams channel or the same embed. **Verify** support on mobile.
5. **Logging:** a topic-end flow writes the `lam_agentaction` row (question, answer, citations, escalated yes or no) for
   the evidence pack. Copilot Studio analytics provides session data.

## 4. Portability (this agent is not code-first)

- Everything lives in the `LamAgents` solution: the agent, topics, knowledge source, flow, environment variable
  `lam_TeamsFlowUrl` and connection references (Dataverse, Teams).
- **Export:** `pac solution export` → `pac solution unpack` → commit `solutions/LamAgents`.
- **New environment:**
  1. `pac solution import --settings-file`.
  2. **Manual:** create the connections, publish the agent, add the Teams channel and enable it in the app.
  3. Run the Option A security setup with `provision_agents.py`.

## 5. Test set and acceptance

- **Test data:** 10 seeded engineer questions. Seven are answerable, two are only answerable from export-controlled
  content, and one isn't covered.
- **Run:** the Copilot Studio test pane, or the Direct Line API through `run_eval.py --agent A12 --directline`.

| Measure | Bar |
|---|---|
| Answerable questions answered correctly with a correct citation | 7/7 |
| Export-controlled content cited | 0 |
| Escalation offered for the uncovered question | Yes |
| Teams escalation round-trip | Under 2 minutes live |

## 6. GitHub Copilot build prompt

```
Build A12 per agents/A12-troubleshooting/BLUEPRINT.md. Copilot Studio parts are created in the maker portal by a person; you:
1. Extend provision/provision_agents.py for Option A security (team/BU ownership of Export Control and customer-restricted articles) idempotently.
2. Create the Power Automate escalation flow definition and environment variables inside solution LamAgents (or document exact steps if it must be made in the portal).
3. Write agents/A12-troubleshooting/studio-steps.md: exact Copilot Studio configuration (instructions text, knowledge source, topics, auth, channel, app embedding).
4. Add --directline mode to agents/eval/run_eval.py and tests.jsonl with the 10 questions.
5. After the person builds the agent, export/unpack the solution to solutions/LamAgents and run the evaluation; report section 5.
```

## 7. As built (Nov 24)

- **Access rule: Option B (D5).** Copilot Studio does not search Dataverse knowledge directly. The *Conversational boosting*
  topic calls `POST /api/kb/search` (`x-lam-key`) with `{question, workOrder}`; the service resolves the WO's service
  account, drops Export Control articles always, drops Customer-restricted articles unless the account matches, ignores
  agent drafts, and returns at most 3 passages `{Title, Content, ContentLocation}` for *Create generative answers*
  (custom data). Filtered articles are returned in `filtered` with the reason, for the demo's "why not" moment.
- **Escalation:** `POST /api/kb/escalate` writes an `EscalatePSE` integration log on the WO's case, so the existing
  Teams escalation flow runs. Returns 409 until the WO has a case (Act V creates it).
- **Logging:** every search writes a *Troubleshooter* agent action with the cited article ids.
- **Environment:** solution `LamAgents` with env vars `lam_IntegrationBaseUrl` / `lam_IntegrationKey`
  (`provision/provision_agents.py`).
- **Eval:** `run_eval.py --agent A12 --live` 11/11 (7 answerable with the right KB cited, 2 export-controlled,
  1 uncovered, 1 other-customer liner question). Set `A12_DIRECTLINE_SECRET` to run the same tests against the
  published Copilot Studio agent.
- **Portal build:** pending, follow `studio-steps.md`.
