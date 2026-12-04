# Lam Research DT R2 – Demo Architecture & Integrations

Based on the "Dynamics 365 at the center of Release 2" concept. Under the POC rules (§3.2), **all Lam systems are simulated endpoints**. The demo must show each request, its response, and the resulting platform update, including failures and retries. A simulated success must never be keyed in manually.

## 1. Logical architecture

```mermaid
flowchart LR
  subgraph FOW["Flow of work · M365 Copilot · Teams · Outlook"]
    T[Teams / Outlook approvals<br/>Adaptive cards]
    M365[M365 Copilot + D365 agents]
  end

  subgraph SOR["Systems of record (simulated)"]
    SAP[SAP S/4HANA + VC + SM<br/>orders · ATP · cost · billing]
    KIN[Kinaxis<br/>forecast · slots · ship dates]
    MDM[Informatica MDM<br/>golden customer]
    ICE[Icertis<br/>terms · contract · e-sign]
    WDA[Workday Adaptive<br/>forecast · install capacity]
  end

  subgraph D365["Dynamics 365 · one Dataverse data model"]
    S[Sales & Forecasting<br/>strategic → transactional opp]
    Q[CPQ & Deal<br/>versions · guardrails · approvals]
    CS[Customer Service<br/>spares cases · entitlements · routing]
    FS[Field Service<br/>assets · agreements · RSO · mobile · debrief]
    PP[Power Pages · MyLam<br/>CIAM]
    AG[Copilot Studio agents<br/>PO intake · deal desk · spares · troubleshoot · KB draft]
    LOG[(Integration log<br/>request · response · retry)]
  end

  subgraph MCP["AI grounding · MCP"]
    TC[Siemens Teamcenter<br/>BOM · successors · procedures]
    CF[Contentful CMS<br/>cited knowledge]
    CQ[ComplianceQuest<br/>NCR · quality status]
    ES[Escalation Solver<br/>prior fixes]
  end

  subgraph EDGE["Signals, orders & demand"]
    EI[Equipment Intelligence<br/>alarms → Event Hub/IoT]
    EDI[EDI gateway + NICE CXOne<br/>POs · voice]
    SV[Servigistics<br/>spares supply · PM forecast]
    OC[Opcenter · phase 2]
  end

  FAB[(Fabric + Power BI<br/>Link to Fabric · KPIs)]

  FOW <--> D365
  SAP <--> D365
  KIN <--> D365
  MDM <--> D365
  ICE <--> D365
  D365 --> WDA
  MCP --> AG
  CQ <--> FS
  EI --> FS
  EDI --> CS
  SV <--> CS
  D365 <--> FAB
  OC -.-> FS
```

## 2. Integration pattern for the demo (as built)

```
D365 business event (slot request Submitted, "Get Cost" button, ...) ──► lam_integrationlog row (status Sent)
   └─ Dataverse webhook (async step, LamIntegration solution) ──► Lam integration service (Azure Container Apps)
         POST /api/dataverse/webhook ─► in-process work queue ─► orchestrator
             ├─ builds the request from D365 data (managed identity → Dataverse application user)
             ├─ POST /api/mock/{system}/{operation}  deterministic fixtures from the Lam data pack, seeded failures
             │    (Kinaxis SlotRequest fails once with 503 → visible retry with 2^n s backoff, max 4 attempts)
             ├─ writes every attempt to the log row: request, response, HTTP status, retry count, endpoint, duration,
             │    status Sent → Acknowledged → Retrying → Completed/Failed, and "business state while held"
             ├─ applies the result to D365 (slot committed, opportunity ship date, SAP SO number, deal reopened, ...)
             └─ chains the next call (Kinaxis commit → SAP CreateSalesOrder → slot Approved)
   Sweeper: any log row still Sent after 30 s is picked up again (missed webhook / restart).
The log is shown on each business record (Opportunity "Integrations" tab, Slot Request form); form scripts follow it live.
MCP servers (Container Apps) will expose Teamcenter, Contentful, CQ, Escalation Solver to Copilot Studio.
```

Why this pattern: Lam requires visible request/response, injectable failures, controlled retries and idempotency (POC §4.3).
Hosting note (11/20): the build subscription forces storage accounts to private network access and has no App Service quota,
so Azure Functions (Flex/B1) and APIM were replaced by one stdlib-only Python service on Container Apps. No registry, build or
storage: `infra/main.bicep` embeds `integration/lam_integration.py` + `integration/mocks.json` and runs them on the stock
Azure Linux Python image. Swapping a mock for a real Lam endpoint = change the URL the orchestrator calls for that operation.
Before the build starts, confirm whether Lam's sample payloads come in **OData, IDoc, or REST** format.

**Deal approvals (Scene 1.4/1.5, as built).** "Submit for Approval" (or a Get Cost reopen) queues a `SubmitDeal` log row
(system *Power Automate Approvals*). The service evaluates `lam_approvalrule` records against the deal (discount, margin,
deal value, payment terms, contract type) to get the approver roles. Each role "watches" the inputs of all its rules, and
`opportunity.lam_approvalsnapshot` stores what each role approved. After a change, only roles whose watched inputs moved
re-approve; the others are kept (e.g. a cost change moves Margin → only Financial ADM re-approves, Business development is kept).
Each approval is a `RequestApproval` log row → cloud flow **Lam Deal Approval** (HTTP trigger → *Start and wait for an
approval* → HTTP callback to `/api/approvals/callback`). The flow has no Dataverse connector and holds no secrets; its
trigger URL is environment variable `lam_ApprovalFlowUrl`. Approvals go to the deal owner (or `LAM_APPROVER_EMAIL`).

**VPA release exceptions (Scene 1.6c, as built).** When a PO release against a VPA is priced outside the agreed band, the
PO Intake Agent holds it and queues a `SubmitDeal` on the agreement with an `exception` block (PO, booking, unit price,
resulting discount and agreement value). The engine evaluates the rules on those exception-adjusted inputs, so the same
"only affected roles" logic applies (discount → Business development; value/margin → Financial ADM; Net 90 → Treasury kept).
The outcome is stored in `lam_approvalsnapshot.exceptions[<PO>]`. Approval re-queues the booking to the agent, which then
accepts that exact price; rejection keeps the agreement Approved and the PO Held.

**Guardrails and quote revisions (Scene 2.5, as built).** Approval keep/re-approve is a guardrail test, not exact
equality: a role's approval stands while each input it watches is no worse than what it approved (Discount ≤, Margin ≥,
Deal Value ≥, Payment Terms days ≤; other inputs must be unchanged). Quote ribbon **Submit Revision** (non-primary
versions) queues a `SubmitDeal` bound to the quote. The service compares the version with the primary version of the same
quote family (`400123_vN`), expresses the change as a `revision` block on the deal (value delta, max line discount,
payment terms) and binds the log to the deal. Inside the guardrails → auto re-approved; otherwise only the affected roles
are asked. On approval the deal takes the revised value/terms and the quote gets *Approved By* and a history line;
`lam_approvalsnapshot.quoteTotals` stops the same revision from being counted twice. A rejected revision leaves the approved deal in force.

**Act II variants (as built).** Evaluation (2.3): a zero-value PO books at 0, and release waits for the opportunity's
slotting and shipping approvals (webhook step on `opportunity`, filtered to the gate and outcome columns). Then SAP
`CreateSalesOrder` (ZEVL, no charge) runs, followed by `EvalConversion` (buy-out → new booking and D365 order) or
`EvalReturn` (RMA and de-install task). Software (2.4): the booking's SAP order chains `LicenseKeys` → keys on the
opportunity and a renewal opportunity created with the uplift.

**Packaging note.** `infra/deploy.ps1` ships `lam_integration.py` gzip+base64, split in two (`infra/app-code.gz.b64` and
`infra/app-code2.gz.b64`, two Container App secrets), because Bicep's `loadTextContent` caps a file at 131,072 characters.
The container joins and decompresses them at start-up.

## 3. Integration catalog

| # | System | Dir | Business events | D365 mechanism | Mock | Scenarios |
|---|---|---|---|---|---|---|
| 1 | SAP S/4HANA | ⇄ | Cost, tool SO at slot approval, service order/project, price/credit/ATP, spares order + commit/shipment, debrief labor/parts/billing, equipment | Power Automate → APIM; Service Bus callbacks. **Built (Act I–II):** `GetCost`, `CreateSalesOrder` (slot, booking, ZEVL evaluation), `EvalConversion`, `EvalReturn`, `LicenseKeys` (`mocks.json`). **Built (Act III):** `CreateServiceOrder` (S/4 service contract, service order, customer project) | Container Apps + fixtures | 1–5 |
| 2 | SAP S/4 Service Mgmt | → | Contract activation on start date, entitlement terms, billing plan | Flow on contract activation | Functions | 1,3,4,5 |
| 3 | SAP VC | ← | Config model, rules, option prices | **Built:** Quote ribbon "Validate Config" creates a `VCCheck` log bound to the quote, and the service checks `quote.lam_configuration` against the synthetic VC model (`mocks.json` → `sap.vccheck`). It sets `lam_configstatus` to Valid or Invalid and writes `lam_configresult` (errors plus option prices). An Invalid quote shows a "held" banner. Act II: Reliant refurbished/used pricing method (2.1) and upgrade compatibility against the Teamcenter as-maintained BOM, with an IB data-steward task when D365's installed base is out of date (2.2). | Container Apps rule engine on fixture JSON | 1,2 |
| 4 | Kinaxis | ⇄ | Forecast publish, slot request → committed ship date/slot/build location | **Built:** slot request flow (Scene 1.3); forecast change trigger = webhook step on `opportunity.msdyn_forecastcategory` → `ForecastUpdate` (demand by quarter, `mocks.json` → `kinaxis.forecastupdate`) | Container Apps, async | 1,2 |
| 5 | Informatica MDM | ⇄ | New customer request, dup/sanction result, prospect→active, sold-to/ship-to | **Built:** Lead ribbon "Submit to MDM" (`CustomerRequest`) and "Activate Customer (MDM)" (`ActivateCustomer`) create logs bound to the lead (`lam_integrationlog.lam_lead`). The mock matches name and aliases against `goldenRecords` and screens against `sanctionsWatch` (`mocks.json`). Apply writes request status, duplicate result and sanctions to the lead, creates or links the Prospect account, and on activation sets the account Active with `lam_sapsoldto` and re-queues Held bookings for that customer to the PO Intake Agent. | Container Apps (fixture JSON) | 1,4,5 |
| 6 | Icertis | ⇄ | Standard terms at quote, assembly, legal decision, e-sign, renewal window | Flow + status callback. **Built (Act III):** `TermsCheck` (clause / payment-term deviations routed to Legal or Treasury), `ContractAssembly` (e-sign → Field Service agreement) | Container Apps + fixtures | 1,3,4,5 |
| 7 | Workday Adaptive | → | Commercial forecast; install resource requirements | **Built (forecast):** chained after Kinaxis `ForecastUpdate` → `ForecastPublish` posts the opportunity value to Commit/Upside Revenue for the close quarter and stamps `lam_publishedcategory`. Install resource requirements not built yet. | Container Apps | 1,2,3,5 |
| 8 | Teamcenter | ← | BOM, successor parts, PCNs, procedures | MCP tool + API | MCP server on fixtures | 4,5 |
| 9 | Contentful | ← | Published knowledge with citations | MCP / Copilot Studio knowledge source | Fixtures or a Contentful trial space | All |
| 10 | ComplianceQuest | ⇄ | Part quality status; NCR from debrief → reference returned | MCP lookup + flow on debrief | Functions | 4,5 |
| 11 | Escalation Solver | ← | Similar prior fixes | MCP tool | Fixtures | 5 |
| 12 | Equipment Intelligence | → | Alarms, tool status | Connected Field Service (Event Hub / IoT) | Event replay script | 5 |
| 13 | EDI gateway / NICE CXOne | → | POs to intake agent; voice | Inbound to CS / agent | Sample files | 1,4 |
| 14 | Servigistics + Kinaxis spares | ⇄ | Supply position, commit dates, shortage requests | Flow from case | Functions | 4 |
| 15 | Lam pricing workflow | ⇄ | Missing/out-of-band price → decision, price, expiry | Typed task + flow | Functions | 4 |
| 16 | Software licensing | ⇄ | Software order → order ref + license keys | Flow at booking | Functions | 2 |
| 17 | Fabric + Power BI | ⇄ | KPIs, VPA, touchless %, knowledge-in-flow % | Link to Fabric | Real | All |
| 18 | Enterprise identity | — | Customer/site/product access attributes | Entra ID + Dataverse security/BU + Power Pages CIAM | Simulated attributes | All |
| P2 | Opcenter | → | As-built config → IB | Phase 2 – slide only | — | — |

## 4. D365 component map (fit and open decisions)

| Capability | Proposed component | Fit | Decision / risk |
|---|---|---|---|
| Strategic / transactional opp, gates | Opportunity + custom parent/child, BPF | C/X | Approach for rolling up booked value |
| Sales forecasting (native) | D365 Sales premium forecasting | N | Parent commit category is an open Lam question |
| **CPQ** (tools + services + software, versions, waterfall) | **Native D365 Sales** (product families, bundles, properties, price lists, quotes) + custom page configurator + simulated SAP VC check | C/X/S | **No Experlogix (11/20).** Version types, price waterfall (target → offered → final), combined proposal and service/software lines are built with `lam_` quote columns, BPF and Power Fx. **Built:** `quote.js` provides New Version (copies the quote and its lines as `<base>_v<n+1>`) and Set as Primary. On the quote line, the price method switch (Discount or Override) records negotiation rounds and requires an approver and reason for Override. `pricewaterfall.html` on the quote's "Lam Version & Pricing" tab shows list → target → rounds → final → credits → net against the opportunity margin target. |
| Deal & approvals, guardrails | Custom Deal table + Power Automate approvals + Teams cards | X | Re-approve only affected approvers: needs a rules table |
| Slot request | Custom table + Kinaxis mock | X | — |
| Booking / PO intake | Copilot Studio agent + AI Builder | X | Accuracy on the 10-PO batch, local language. **Built (v1):** `poagent.intake` in the Lam integration service (`lam_integration.py`), triggered by an Integration Log row (System = PO Intake Agent) from the Bookings "Run PO Intake Agent" button (form or multi-select grid). It validates against Dataverse (quote, opportunity, VPA, functional locations, MDM customer status), writes `lam_booking`, tasks, `lam_agentaction` and a SAP CreateSalesOrder log, which creates the D365 sales order. Extraction is a fixture (`lam_poextract`) until AI Builder is wired in. |
| Installed base | Field Service Customer Assets + Functional Locations (fab/site) | N | As-shipped vs. as-maintained BOM model |
| Service contracts / entitlements | Agreements + Entitlements; Icertis/S4 SM sync | N/C | Activation on start date; default entitlement |
| Spares cases | Customer Service cases, email intake, unified routing, SLA | N | Typed exception tasks |
| Scheduling | Schedule Board + RSO (skills, export control, badge, cobot as a resource crew) | N/C | Export control as a characteristic or resource restriction |
| Mobile offline | Field Service mobile offline profile | N | Stale-content conflict demo needs a seeded record |
| Warranty claim | Custom table on WO | X | Validation rules against the warranty fixture |
| Knowledge | D365 Knowledge + Contentful via MCP; Copilot cited answers | N/I | Access by customer/site/export control |
| Portal | Power Pages (MyLam) | N | CIAM demo identity |
| Analytics | Fabric (Link to Fabric) + Power BI | N | Measurement dashboards for §4.2 |

## 5. Environments
- **Dev, Demo (golden), and Demo-Reset** D365 environments. Reset from a backup or copy so branches with mutually exclusive outcomes can run (POC §3.1).
- One Azure resource group (`rg-lamdemo-integration`): Container Apps environment + Lam integration service (mocks + orchestrator), Log Analytics. Event Hub (Connected Field Service) and MCP servers are added to the same group later.
- The data pack is loaded with the Configuration Migration tool / Dataflows, and its version is recorded in the evidence.
