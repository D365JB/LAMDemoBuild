# Lam DT R2 – Agent Blueprints

These blueprints cover every AI capability the Lam POC asks for (POC §4.1, §5.4–§9.5). Each one can be built in `lamdemo`
now. Each one can also be rebuilt in another tenant or org later. To rebuild, give the blueprint to GitHub Copilot (see
[Rebuild with GitHub Copilot](#rebuild-with-github-copilot)).

**Status (Nov 23):** Foundation deployed (gpt-5.4-mini, `AI_MODE=ai`). **A04 live**: 15/15 offline tests, all 10 seeded
emails on the AI path in lamdemo (1.4–2.4 s each, same business outcomes as the rules). **A05 live**: 6/6 offline tests
(English, German, Japanese, a price/date push); rules choose the questions, the model writes the email, and code checks
it (every question, part, order and ship-to present; no prices or dates; 170 words or fewer) or falls back to fixed text.
Customer emails are now **sent** (D4). **A01 live**: 13/13 offline tests; all 13 seeded POs read from the attached PDF on
the AI path in lamdemo (2.0–4.0 s each), code checks (PO number, qty × price, line total) passed on every one, and every
booking outcome matched the rules run. **A09 live**: 6/6 offline tests; EM-05 answered in lamdemo on the AI path (1.7 s,
confidence 0.98) citing KB-2005 only, with the caveat that the RF upgrade is not yet installed. **A12 service side live**:
`/api/kb/search` (access rules + retrieval, 11/11 live tests: right article cited, export-controlled and other-customer
articles filtered, escalation offered) and `/api/kb/escalate`; the Copilot Studio agent itself is built in the portal from
`A12-troubleshooting/studio-steps.md`. **A13 live**: the debrief knowledge draft and pass-down are written by the model from
the alarm, debrief, escalation and cited KB (4/4 offline, live on WO 34538 at confidence 0.97); code checks every step's
source and part numbers, and articles stay Draft for the validator. **A03 live**: the proposal tab on the quote is drafted by the model (3 s, 21/21
quote fields matched by code). Release is gated on an approved deal, and Copilot opportunity Q&A is configured from
`A03-deal-desk/oob-config.md`. **A02 live**: the quote's Spec Responses tab gives cited answers (12/12 offline; 8 s for
6 questions live). Code enforces access rules and number and citation checks, and flags anything unsupported for an
expert. Approved answers are reused on later quotes. **A07 live**: a Part Lifecycle Notice (LN-4402) reads the attached
PDF into one line per part (3/3 offline; 6 s live, 4 parts including a free-text addendum). Code checks the dates and
catalog, and shows the impact (open orders, quotes, forecasts, fitted tools). Nothing changes until the product manager
edits and approves; then products, order tasks and tool notes are updated.

**Status (Nov 24), rules + AI, verified live on forge-lam:** **A06**: contract rules decide coverage; the model explains
the decision (spares EM-01–07, case ALM-5001). **A08**: rules pick the resolution (hold, pricing workflow, lateral
transfer); the model writes the owner's recommended next step and the revised-commit draft. **A10**: the model reads the
procedure (KB-2001) into steps and dependencies; code validates them against the procedure and does the scheduling.
**A11**: the model drafts the work order from the alarm, KB-2002 and tool history, citing paragraphs; code checks parts,
hours and safety. All four log **AI Path = AI** to Agent Actions and fall back to the rules if the model is unavailable or
its answer fails validation. Screenshots: play-by-play Scene 4 steps 14–15, Scene 5.1 step 11, Scene 5.2 step 11.
Also confirmed on the AI path on forge: **A01** (all 13 POs, Scene 1.5 step 14), **A09** (EM-05 → KB-2005, logs as
agent *Resolution*, Scene 4 step 16) and **A13** (WO 34538 knowledge candidate, Scene 5.2 step 12).

## Design rules (every agent)

1. **Use built-in features first.** If a Dynamics 365 Copilot feature or Microsoft agent meets the POC requirement as
   written, use it. Build only what is missing. Each blueprint has an **OOB assessment** ("out of the box", meaning a
   built-in feature) with one of these decisions:
   - **Use**: the built-in feature is the agent.
   - **Use + extend**: the built-in feature does part of the job.
   - **Assist only**: the built-in feature helps the user but does not carry the demo step.
   - **Not available**: there is no built-in feature for it.
2. **The model handles language; code handles rules.** The model reads documents, answers questions with citations,
   and writes drafts. Prices, costs, coverage, approvals, holds and scheduling calculations stay in code and give the
   same result every time.
3. **People still decide.** Agents only propose. People accept, change or reject each proposal in the existing review
   bar. An agent never:
   - publishes knowledge
   - releases a schedule
   - sends a commitment to a customer
   - books an order above the approval threshold
4. **Every run is recorded** as a `lam_agentaction` row with the inputs, output, confidence, citations, path, model and
   latency. The path is either *AI* or *Rules fallback*. These rows feed the evidence pack (POC §4.1–4.2).
5. **Rules fallback.** Today's rule logic runs instead of the model if any of these happens:
   - the model call fails
   - the call times out
   - the output doesn't match the schema
   - confidence is below the threshold

   The agent card then shows *Rules fallback*. A failed model call can't break the demo.
6. **Everything lives in the repo.** Prompts, schemas, test sets, Bicep templates and solution files are stored here.
   Nothing exists only in a portal. Copilot Studio agents live in the `LamAgents` Dataverse solution, which is exported
   back to the repo.

## Technology patterns

| Pattern | What it does | Technology |
|---|---|---|
| **P1 Extract** | Reads a document or email into structured fields | Azure OpenAI in Foundry, called from the integration service with a fixed output schema; reads PDFs as images |
| **P2 Answer with citations** | Answers questions only from approved content | Copilot Studio over Dataverse knowledge when a user asks; Foundry with retrieved articles when it runs in the background |
| **P3 Draft** | Writes an email, proposal, knowledge article or plan for a person to review | Foundry, called from the integration service; output saved as a draft record |
| **P4 Rules + explanation** | Makes a fixed, rule-based decision and explains it in plain language | Existing Python rules; Foundry writes only the explanation |

## Agent index

| ID | Agent | POC | Pattern | Built-in support | Build | Effort |
|---|---|---|---|---|---|---|
| [00](00-foundation/BLUEPRINT.md) | **Shared foundation** | all | – | – | Bicep, `llm()` helper, test runner, solution | 1–1.5 d |
| [A01](A01-po-intake/BLUEPRINT.md) | PO intake and validation | 5.4, 6.4 | P1 | Not available | Foundry (reads PDFs as images), in the integration service | 2–3 d |
| [A02](A02-spec-response/BLUEPRINT.md) | Customer specification response suggester | 5.5 | P2 | Assist only (Sales Copilot information assistance) | Foundry, in the integration service | 2 d |
| [A03](A03-deal-desk/BLUEPRINT.md) | Deal desk: status Q&A and proposal | 7.4 | P2 + P3 | Use + extend (opportunity summary, Copilot Q&A) | Copilot Q&A + Foundry proposal | 2–3 d |
| [A04](A04-spares-intake/BLUEPRINT.md) | Spares intake | 8.4 (4.1, 4.2) | P1 | Assist only (Case Management Agent) | Foundry, in the integration service | 2–3 d |
| [A05](A05-clarification/BLUEPRINT.md) | Clarification email | 8.4 | P3 | Assist only (Copilot Draft emails) | Foundry, in the integration service | 1 d |
| [A06](A06-entitlement/BLUEPRINT.md) | Entitlement | 8.4 | P4 | Use (native entitlements) | Rules + explanation | 0.5 d |
| [A07](A07-change-assessment/BLUEPRINT.md) | Change assessment and lifecycle notice extraction | 8.4 (4.4) | P1 + P4 | Not available | Foundry, in the integration service | 2 d |
| [A08](A08-exception-resolution/BLUEPRINT.md) | Exception resolution (case to supply) | 8.4 (4.5) | P4 + P3 | Assist only (case summary, Draft emails) | Rules + Foundry customer update | 1 d |
| [A09](A09-technical-answer/BLUEPRINT.md) | Technical question answer with citations | 8.5 | P2 | Assist only (Ask a question) | Foundry answer from retrieved knowledge | 2 d |
| [A10](A10-micro-schedule/BLUEPRINT.md) | Install micro-schedule from procedure | 9.4 (5.1) | P1 + P4 | Not a fit (Scheduling Operations Agent) | Foundry turns procedure into tasks + existing sequencer | 2 d |
| [A11](A11-wo-from-alarm/BLUEPRINT.md) | Work order from alarm | 9.4 (5.2) | P1 + P4 | Use + extend (Connected Field Service alerts) | Foundry reads the alarm + existing rules | 1–2 d |
| [A12](A12-troubleshooting/BLUEPRINT.md) | Troubleshooting assistant and expert escalation | 9.4 (5.2) | P2 | Assist only (FS Copilot; Teams for escalation) | Copilot Studio agent on the WO + Teams | 3–4 d |
| [A13](A13-knowledge-drafting/BLUEPRINT.md) | Knowledge drafting | 9.4, 8.5 | P3 | Use + extend (Customer Knowledge Management Agent) | Built-in on cases; Foundry for WO debriefs | 1–2 d |
| [X01](X01-knowledge-in-flow/BLUEPRINT.md) | Knowledge in the flow (no search) | 4.1, x.5 | – | Use (knowledge search control) | Configuration | 1 d |

**Total: about 24–29 build days.** Copilot Studio work and integration service work can run at the same time.

## Decisions needed before building

| # | Decision | Recommendation |
|---|---|---|
| D1 | Scope for Dec 17 | Foundation + A04, A12, A01, A09, A13, A03. Others stay rules-based, labelled honestly. |
| D2 | Azure OpenAI region and quota | **Resolved:** gpt-4.1 has no quota in the demo subscription; `gpt-5.4-mini` GlobalStandard (200K TPM of 2,000K) deployed in Canada Central as `lamdemo-ai-pd6msb`. |
| D3 | Show *Rules fallback* on the cards? | Yes. Lam asked for honest classification (POC §1.4). |
| D4 | Clarification emails | **Decided:** sent automatically. For the demo every outbound customer email goes to `agardiner_jmb2@outlook.com` (env var `LAM_DEMO_MAILTO`). |
| D5 | Export-control access method | **Decided (Nov 23):** A12 Option B. The Copilot Studio agent calls the service's `/api/kb/search`, which applies the same access rules as A09 and the WO agents, so one rule applies everywhere. The demo logins are administrators, so Dataverse security (Option A) could not show the filtering. |
| D6 | Lam's expected-answer set | **Decided:** Lam won't provide one. Our own test sets (`agents/*/tests.jsonl`) are the evidence. |

## Recommended build order

1. **00 Foundation**: every agent depends on it.
2. **A04 Spares intake**: proves the P1 Extract pattern end to end on the 10 seeded emails.
3. **A12 Troubleshooting**, in parallel with step 2. It is Copilot Studio work and needs different skills.
4. **A01 PO intake**, which reuses the A04 extraction code. Then **A09**, **A05** and **A13**.
5. **A03 Deal desk** and **A02 Spec responses**.
6. **A07**, **A10**, **A11**, **A08**, **A06** and **X01**.
7. Run every agent's test set and record the results in the evidence pack.

**Freeze: Dec 10.** Any agent that hasn't met its acceptance criteria by then stays on the rules path. The capability
matrix then labels it *Simulated*.

## Prerequisites (lamdemo)

Each item is a blocker unless noted. Check them all before building starts.

- **Azure:** rights on the `lamdemo` resource group. The Container App is already deployed by `infra/deploy.ps1`.
- **Azure OpenAI quota:** a vision-capable GPT model with Responses API support (`gpt-5.4-mini` by default, GlobalStandard) in or near Canada Central.
- **Copilot Studio:** a licence and maker access in the lamdemo environment.
- **Copilot features:** turned on in the Customer Service and Field Service admin settings. Each blueprint lists the
  ones it needs.
- **Teams:** for the engineer and the product support engineer (A12).
- **Test data:** Lam's expected-answer set (POC §4.2) where Lam has issued one. Otherwise, the test set in each
  blueprint.

## Folder layout

```
agents/
  README.md                     this file
  00-foundation/BLUEPRINT.md    shared build
  A01-…/BLUEPRINT.md            one per agent
  A01-…/prompt.md               system prompt (created at build time)
  A01-…/schema.json             structured output schema (created at build time)
  A01-…/tests.jsonl             test cases with expected output (created at build time)
  eval/run_eval.py              runs each agent's tests and scores them (created by 00)
solutions/LamAgents/            unpacked Copilot Studio solution (pac solution unpack)
infra/main.bicep                + Foundry/OpenAI account, model deployment, role assignment (added by 00)
integration/lam_integration.py  + llm() helper and the AI path for each agent (added by each blueprint)
.github/prompts/build-agent.prompt.md   GitHub Copilot prompt that builds one blueprint
```

## Rebuild with GitHub Copilot

The repo is the source of truth. To build or rebuild an agent in any environment:

1. Clone the repo, open it in VS Code and switch GitHub Copilot to agent mode.
2. Set up the target environment:
   1. Run `infra/deploy.ps1`.
   2. Run the provision scripts in the order given in [05-Portability.md](../05-Portability.md).
   3. Run `load_seed.py`.
3. Run **/build-agent** (the prompt in `.github/prompts/build-agent.prompt.md`) with the agent ID, org URL and resource
   group. Example: `/build-agent A04 https://contoso.crm.dynamics.com rg-lam-demo`.
4. GitHub Copilot then:
   1. Reads `00-foundation/BLUEPRINT.md` and the agent's blueprint.
   2. Builds the foundation, or checks it if it already exists.
   3. Builds and deploys the agent.
   4. Runs the agent's tests and reports pass or fail against the acceptance criteria.
5. For Copilot Studio agents (A12, plus A03 Q&A only if its built-in check fails):
   1. The prompt imports `solutions/LamAgents` with `pac solution import` and sets the environment variables.
   2. It lists the manual steps for a person: connections, publishing and channels.

If the prompt file isn't available, paste the **GitHub Copilot build prompt** section from the agent's blueprint
instead.
