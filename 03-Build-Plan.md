# Lam Research DT R2 – Build Plan (Nov 19 → Dec 17, 2026)

## Date check
The RFP (§6.1) says **proposals are due Wed Dec 2, 5:00 PM PT**, **oral and POC presentations run Dec 7–11**, and the decision comes by Jan 15, 2027. The demo target here is **Thu Dec 17**. We will not contact Lam. Plan to Dec 17, but keep the **compressed plan** (§5) ready in case Lam's session notice falls in Dec 7–11. Until Lam's data pack and run sheet arrive through the formal RFP channel, build on our own synthetic data shaped from the POC Scenarios document.

## 1. Workstreams & owners (fill in)

| WS | Scope | Owner |
|---|---|---|
| A. Platform & data | Environments, Dataverse model, data pack load, security (customer/site/export control), reset | |
| B. Sales & CPQ | S1/S2: strategic/transactional opps, gates, forecasting, CPQ, deal, slot, booking | |
| C. Service contracts | S3: services opp, config, waterfall, approvals, agreements/entitlements, renewal | |
| D. Customer Service / spares | S4: email intake, cases, exceptions, supply | |
| E. Field Service | S5: install project, RSO, mobile offline, debrief, warranty, field change, IoT | |
| F. Integration mocks | APIM + Functions + Service Bus + integration log; MCP servers | |
| G. AI agents | PO intake, deal desk, spares intake/clarify/resolve, micro-schedule, troubleshooter, KB drafter | |
| H. Story, evidence & rehearsal | Script, run sheet mapping, evidence pack, measures dashboard, dry runs | |

## 2. Week-by-week plan

| Week | Dates | Goals | Exit gate |
|---|---|---|---|
| **0** | Thu 11/19 – Tue 11/24 | Lock the storyline and architecture. **CPQ fit-gap on native D365 Sales (no Experlogix).** Provision Dev, Demo, and Azure. Design the Dataverse schema and integration log. Run an agent factory pilot (§4). | Signed-off schema + native CPQ fit-gap |
| 1 | Wed 11/25 – Tue 12/1 (Thanksgiving) | Core records: account 360, opps/BPF, assets/functional locations, agreements/entitlements, cases. First 6 mocks (SAP, Kinaxis, MDM, Icertis, CQ, pricing). PO intake agent v1. | S1 happy path end to end on fixtures |
| 2 | Wed 12/2 – Tue 12/8 | S3 + S4 happy paths. FS install + alarm → WO + RSO constraints. Mobile offline profile. Spares and troubleshooting agents. Load the **Lam data pack**. | All 5 happy paths linked (golden thread) |
| 3 | Wed 12/9 – Mon 12/14 | Exceptions per use case. S2 variants. Micro-schedule + KB drafting agents. Field change. Fabric/Power BI measures. Evidence capture. | Every use case + exception has a demo step |
| 4 | Tue 12/15 – Thu 12/17 | **Code freeze 12/15.** Two full dress rehearsals with timing. Reset drill. Backup recordings (backup only: Lam says recordings don't count). | Demo on 12/17 |

## 3. Critical path & risks

| Risk | Impact | Mitigation |
|---|---|---|
| Native CPQ coverage (VC rules, version types, waterfall, combined proposals) | S1/S2/S3 | **No Experlogix (11/20).** Configuration and pricing use native D365 Sales: product families/bundles/properties, the price list, quotes and quote lines. VC rule checks are a simulated SAP VC call (Azure Function) that returns validity and option prices, with request/response in the integration log. Version types, waterfall and combined proposal use the `lam_` quote columns, a custom page and Power Fx. In the AI checklist, label config as **custom + simulated**. Map each S1–S3 CPQ requirement by 11/24. |
| Data pack arrives late | All | Build on our own synthetic copies with the same shapes. Swap in the pack when it lands. |
| Agent accuracy (10-PO batch, cited answers) | Scored separately | Build an evaluation set from the run sheet early. Iterate daily. |
| Offline + stale-content live demo | S5 required extra | Test on the exact device Lam allows by week 2 |
| Scope (5 scenarios, 24 use cases, ~80 exceptions) | Time | Prioritize with the matrix in the requirements workbook. Have a fallback narration for low-weight exceptions. |
| Rehearsal state | Mutually exclusive branches | Scripted environment reset + cloned snapshots |

## 4. Agent Factory skills: worth using?
The package (`agentfactory-skills-v5`) has 15 skills built for **one named use case → demo kit**. Our POC is already fully specified by Lam, so the analysis skills add little. A few build skills match our needs directly:

| Skill | Use for Lam? | Where it helps |
|---|---|---|
| `retrieve-360` | **Yes, pilot first** | Account 360 (S1, S3) with Dataverse + Fabric read live |
| `model-driven-app` | **Yes** | Custom tables, forms, PCF, plug-ins (Deal, Slot Request, Warranty Claim, Integration Log) |
| `solution-infra` | **Likely** | Azure + Dataverse estate (APIM/Functions/Service Bus) |
| `solution-orchestrator` / `solution-status` | Maybe | Run 8 workstreams as a dependency graph with a status card |
| `call-experience` | Optional | NICE CXOne voice → D365 screen pop (not in POC scope; extra wow) |
| `hero-demo` | Optional | Teaser/backup film for orals (not POC evidence) |
| `change-request-triage` | Later | Turning Lam feedback into config tasks |
| `use-case-catalog` / `-analyst` / `customer-voice` / `workspace-setup` | No | Scenarios are already defined by Lam |

**Recommendation:** run a **half-day timeboxed pilot in Week 0**. Install with `python install.py --dry-run`, then `--repo` into this workspace. Point `retrieve-360` at the Customer A Account 360. Keep the skills only if their output fits our Dataverse schema without rework. They assume their own `solution.json` and estate conventions, which could clash with a single shared data model across 5 scenarios.

## 5. Compressed plan (if the session is Dec 7–11)
- Code freeze **12/3**, dress rehearsals **12/4**.
- Lead with the golden thread (S1 → S3 → S4 → S5 happy paths plus every AI capability). Cover S2 variants and low-weight exceptions as narrated configuration.
- Proposal (due 12/2) and demo build compete for the same people, so split the team.
