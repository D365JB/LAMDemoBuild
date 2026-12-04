# 00 – Shared foundation

Every agent depends on this. Build it once per environment. Running it again must be safe: it can run more than once
without creating duplicates or breaking anything.

## What it delivers

| # | Component | Where |
|---|---|---|
| F1 | Foundry (Azure AI Services) account with a `chat` deployment (`gpt-5.4-mini`) and a `text-embedding-3-small` deployment | `infra/main.bicep` |
| F2 | "Cognitive Services OpenAI User" role for the Container App's managed identity on that account | `infra/main.bicep` |
| F3 | Environment variables on the Container App: `AOAI_ENDPOINT`, `AOAI_DEPLOYMENT`, `AOAI_EMBED_DEPLOYMENT`, `AI_MODE` | `infra/main.bicep` |
| F4 | Shared Python helper `llm()` plus an agent pack (every agent's prompt and schema, bundled at deploy time) | `integration/lam_integration.py`, `infra/deploy.ps1` |
| F5 | Audit fields added to `lam_agentaction` | `provision/provision_agents.py` |
| F6 | Test runner | `agents/eval/run_eval.py` |
| F7 | `LamAgents` Dataverse solution (holds the Copilot Studio agents, environment variables and connection references) | `solutions/LamAgents/` |
| F8 | GitHub Copilot build prompt | `.github/prompts/build-agent.prompt.md` |

## F1–F3 Infrastructure (Bicep)

| Setting | Value |
|---|---|
| Resource | `Microsoft.CognitiveServices/accounts`, kind `AIServices`, SKU `S0` |
| Name | `${prefix}-ai` |
| Region | Same location as the resource group |
| Local auth | Turned off: `disableLocalAuth: true`, so there are no keys and only managed identity can sign in |
| Custom subdomain | `${prefix}-ai`, which managed identity sign-in requires |

**Model deployments** (`Microsoft.CognitiveServices/accounts/deployments`):

| Deployment | Model | Capacity | Notes |
|---|---|---|---|
| `chat` | `gpt-5.4-mini` (`2026-03-17`) | 200K TPM, `GlobalStandard` | Model, version and capacity are parameters. gpt-4.1 had no quota in the lamdemo subscription (Nov 2026); gpt-5.4-mini is GA there until Sep 2027. Check `az cognitiveservices usage list -l <region>` in a new subscription. |
| `embed` | `text-embedding-3-small` | 100K TPM, `GlobalStandard` | Needed only if A09/A12 use vector retrieval. |

**Role assignment:** give `app.identity.principalId` the role "Cognitive Services OpenAI User", role definition ID
`5e0bd9bd-7b93-4f28-af87-19fc36ad61bd`, scoped to the account.

**New parameters:** `aiLocation` (defaults to `location`), `chatModel`, `chatModelVersion`, `chatCapacity`, `aiMode`
(`ai`, `rules` or `shadow`), `aiReasoning` (default `low`) and `devPrincipalId` (the person running the tests locally
gets the same role; `deploy.ps1` passes the signed-in user). `deploy.ps1 -AiMode` sets the mode; when it's omitted, the
mode already on the app is kept.

**New outputs:** `aiEndpoint` and `aiName`.

**Endpoint:** `https://<aiName>.openai.azure.com`, called at `/openai/v1/responses`. GPT-5 family models don't take
`temperature`; the helper sends `reasoning.effort` (`AOAI_REASONING`) and drops it if a model rejects it.

`AI_MODE` controls how agents run:
- **`ai`**: use the model, with rules as the fallback.
- **`rules`**: today's behaviour, no model calls. Use this as a kill switch on the day.
- **`shadow`**: run both, use the rules result, and record what the model said. Use this for testing on live data.

## F4 `llm()` helper

**Deployment constraint.** The service is one Python file running on the stock `azurelinux/base/python:3.12` image,
with no `pip install`. `deploy.ps1` gzips `lam_integration.py` into `APP_CODE`, and Bicep loads `mocks.json` into
`LAM_FIXTURES`. The AI path must work within that, so it uses **only the standard library**.

```python
# integration/lam_integration.py (new section "AI foundation")
def llm(agent_id: str, inputs: dict, *, files: list[tuple[str, bytes]] | None = None,
        context: list[dict] | None = None, timeout: float = 25.0) -> LlmResult:
    """Looks up the agent's prompt and schema in AGENT_PACK, calls the Azure OpenAI Responses API with structured
    output, checks the result, returns LlmResult(ok, data, confidence, citations, model, latency_ms, error)."""
```

How it must behave:

- **Agent pack:** `agents/build_pack.py` (run by `deploy.ps1`) bundles every `agents/<ID>-*/prompt.md`, `schema.json`
  and optional `agent.json` (for example `{"nonempty": ["lines"], "threshold": 0.7}`) into `infra/agent-pack.json` as
  `{agentId: {prompt, schema, version, ...}}`, where `version` is a hash of the content. Bicep loads the file into the
  `AGENT_PACK` env var, the same way it loads mocks. Changing a prompt redeploys the service; nothing is edited in a
  portal.
- **Authentication:** a managed identity token from `IDENTITY_ENDPOINT`/`IDENTITY_HEADER`, using the same code that
  already gets the Dataverse token. Resource: `https://cognitiveservices.azure.com`. Cache the token until 5 minutes
  before it expires.
- **Call:** `urllib.request` POST to `{AOAI_ENDPOINT}openai/v1/responses` with:
  - `model`: `AOAI_DEPLOYMENT`
  - `temperature`: 0
  - `text.format`: `{type:"json_schema", name, schema, strict:true}`
- **Documents:** PDFs and images go in as `input_file` with base64 `file_data`. Vision models read both the text and
  the image of each page, so no PDF library is needed. Excel attachments are converted to CSV text in code before the
  call (`zipfile` + `xml`, standard library only; the code can already read the seed attachments).
- **`context`:** retrieved knowledge passages. Each one has an `id`, `title`, `text` and `url`.
- **Required output fields:** every schema must include `confidence` (0–1) and `citations` (a list of context `id`s,
  which can be empty).
- **Checks:** `strict` structured output guarantees the shape. The helper also checks:
  - required business fields aren't empty
  - every citation is in the supplied `context`. A made-up source sets `ok=False`.
- **One retry** on a 429 or 5xx error, then `ok=False`. It never raises; the caller always gets a result.
- **Prompt files:** use `{{placeholders}}`, filled with `str.replace`.

Every agent uses this same calling pattern:

```python
data, path, res = ai_run("A04", {...}, rules_fn=lambda: rules_impl(...), threshold=0.7, files=..., context=...)
agent_action(..., **ai_audit(path, res))
```

`ai_run()` applies `AI_MODE`: `rules` makes no call; `ai` uses the model when `ok` and confidence ≥ threshold, else
the rules result; `shadow` returns the rules result and records the model call. `ai_audit()` turns the outcome into
the `agent_action()` audit arguments.

## F5 Audit fields on `lam_agentaction`

Add these columns in `provision/provision_schema.py` (the `lam_agentaction` table definition), then run
`python provision/provision_schema.py --org <org> --only lam_agentaction`:

| Column | Type |
|---|---|
| `lam_path` | Choice: AI = 520000000, Rules fallback = 520000001, Shadow = 520000002 |
| `lam_model` | Text, 100 |
| `lam_latencyms` | Whole number |
| `lam_citations` | Multiline text, JSON |
| `lam_promptversion` | Text, 20 |

Also:
- Extend `agent_action()` in `lam_integration.py` with the matching optional keyword arguments.
- Show *AI* or *Rules fallback* on the agent card in `story.html` and on the review bar.

## F6 Test runner

`agents/eval/run_eval.py --agent A04 [--live]` reads `agents/A04-*/tests.jsonl`. Each line has `input`, `expected`
and `match`:

| `match` | How the output is scored |
|---|---|
| `exact` | Field-by-field comparison |
| `set` | Line items compared as a set |
| `cites` | The expected article IDs are a subset of the cited ones |
| `judge` | An LLM grader scores 1–5 against a rubric; 4 or above passes |

- **Offline mode** calls `llm()` directly. **`--live`** creates the starting records in Dataverse, runs the agent
  through the webhook and reads `lam_agentaction` back.
- **Output:** `agents/eval/results/<agent>-<timestamp>.json`, plus a summary line such as `A04 9/10 pass (90%), p50
  3.1s`. These numbers go straight into the evidence pack.

## F7 `LamAgents` solution

| Setting | Value |
|---|---|
| Publisher | `lam` (prefix `lam_`), matching the existing customizations |
| Environment variable | `lam_AgentServiceUrl`: the Container App base URL |
| Environment variable | `lam_TeamsExpertGroupId`: Teams group or channel for expert escalation (A12) |
| Connection reference | `lam_DataverseConnection` |
| Connection reference | `lam_TeamsConnection` |

**Source control:**
1. `pac solution export --name LamAgents --managed false`
2. `pac solution unpack --folder solutions/LamAgents`
3. Commit the unpacked folder.

**Import into a new environment:** `pac solution pack`, then `pac solution import --settings-file
solutions/LamAgents.settings.json`. The settings file holds the environment variable values and connection IDs for each
org.

## Acceptance

- `az deployment group what-if` shows only the additions.
- After deployment, `GET /api/health/ai` on the Container App returns `{model, ok:true, latency}` from a test call.
  This is a new endpoint.
- Setting `AI_MODE=rules` gives exactly today's behaviour, so the existing demo isn't affected.
- `run_eval.py --agent A04` runs. It can fail at this point because A04 isn't built yet.

## Portability notes

- No keys are stored anywhere: authentication uses managed identity only. The Bicep template works in any subscription
  that has model quota.
- Manual steps in a new tenant:
  1. Request model quota if needed.
  2. Enable Copilot features in D365 admin.
  3. Create the connections when importing the solution.

## GitHub Copilot build prompt

```
Implement agents/00-foundation/BLUEPRINT.md in this repo.
- Add F1–F3 to infra/main.bicep (keep existing resources unchanged; use parameters with defaults), update infra/deploy.ps1 to pass them.
- Add the F4 "AI foundation" section to integration/lam_integration.py (standard library only - the container has no pip),
  build infra/agent-pack.json in deploy.ps1 and load it into AGENT_PACK in main.bicep; add GET /api/health/ai.
- Extend agent_action() in integration/lam_integration.py with path, model, latency, citations, prompt_version kwargs (all optional).
- Create provision/provision_agents.py to add the F5 columns idempotently (follow provision/*.py conventions).
- Create agents/eval/run_eval.py per F6.
- Create .github/prompts/build-agent.prompt.md if missing.
Then: deploy with infra/deploy.ps1 -ResourceGroup <rg> -DataverseUrl <org>, run provision_agents.py, call /api/health/ai and report.
Do not change any agent behaviour; AI_MODE defaults to "rules" until an agent blueprint is built.
```
