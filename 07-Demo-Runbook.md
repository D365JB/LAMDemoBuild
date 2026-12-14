# Demo Runbook – presenter click paths

How to run each built scene live: what to prepare, what to click and say, how to reset, and what to do if something goes wrong. The story and rationale are in [01-Demo-Storyline.md](./01-Demo-Storyline.md); this file is the presenter's checklist. Scenes are added here as they are built.

**App:** Lam Demo (`lam_demo`) – https://forge-lam.crm.dynamics.com/main.aspx?appid=3a038ca4-194d-51e9-9ef4-2d3c08da98a2
**Sign-in:** admin@diax21141655.onmicrosoft.com
**Integration service health:** https://lamdemo-lamint-pd6msb.kindsmoke-2037d27d.canadacentral.azurecontainerapps.io/health (should return `"status": "ok"`)

## The modern surfaces (what the audience sees)
Each key record now opens on a designed landing tab. Click there first; the classic tabs (*Lam*, *Integrations*, *Lam Field Service*, *Lam Case* …) and the ribbon commands still work and are given below as **Classic path:** fallbacks. Buttons only appear when the record is in the right state.

| Surface | Where it lives | Key actions |
|---|---|---|
| **Command Center** | Home → Command Center | KPI cards (Open pipeline, PO intake, Open cases, Renewals in window); *Waiting for you* (deal in approval → approval card, held PO → PO board, MDM leads, warranty claims, WOs to release, alarm cases, agent suggestions); *While you were away*; quick-launch row; **Present** |
| **Presenter mode** | Command Center → **Present** (or Shift+P) | Scenarios 1–5 with readiness lights, **Reset demo data** (all) or **Reset Scenario N data** (that scenario's steps, always available) with live progress, laptop commands with **Copy**, scene list that opens each start record |
| **Opportunity Overview** | Opportunity → **Overview** tab (landing) | Stage journey and gate chips; Strategic: **Create transactions**; Transaction: **Request slot**, **Get cost**; Deal/VPA: **Submit for approval**, **Review & decide** (In Approval) or **Approval history**, **Get cost**; **Next stage →** when the gate is met |
| **Deal approval card** | **Review & decide** on a deal, or Command Center → *Waiting for you* | What you are approving, route, comment; **Approve** (Ctrl+Enter), **Reject** (needs a comment), then **Show history** / **Done**. Teams and Outlook cards still work; first answer wins |
| **Quote Studio** | Quote → **Studio** tab (landing) | Versions, KPIs, lines with price-round markers, *Detailed waterfall ›*; **Validate configuration** (only when not Valid), **Submit revision** (non-primary), **Set primary**, **New version**; service quotes: **Configure service**, **Customer accepted**. The header preserves readable quote identity and record links; totals and actions wrap at narrower widths for equipment, service and spares quotes. |
| **Service Coverage (Account 360)** | Account → **Service Coverage (Account 360)** tab | Filters All tools / Needs action / Covered; tap a tool to select, double-click to open; **Scan coverage**, **Clear**, **Create services opportunity** |
| **PO Intake Board** | Home → PO Intake Board | **Find PO** by full/partial PO number, including the last three digits (clear to restore all); combines with All/Email/Portal/EDI. KPIs, lane counts and **Run intake agent on N new** follow the visible results. Lanes New → Booked/Rejected; click a PO for the drawer (**Open booking**, **Opportunity**, **Run intake agent** / **Re-run agent**; Esc closes); *Open as list* = classic Bookings grid |
| **Agent run pane** | Opens on the right when an agent or integration command runs | Live *What happened* timeline, outcome, *Agent decisions* cards with review bars, *Open the record* |
| **Work Order Overview** | Work order → **Overview** tab (landing) | Install WO: **Build micro-schedule**, **Release schedule** / **Approve re-plan**, **Rebuild** / **Re-plan**, Gantt and agent cards; service WO: **Record customer PO**, **Accept & schedule**, **Debrief**, **Scope change**, **Case story** |
| **Case Story** | Case → **Story** tab (landing) | Chapters Signal/Request → Coverage → Diagnosis → Work order → Customer authorisation (billable) → Crew → Parts → Fix & debrief → Learn; ONE next-step button in the current chapter |
| **Warranty Claim** | Warranty claim → **Claim** tab (landing) | **Validate claim**, **Work order …**, Field Service Agent card with review bar |

**Software/Services stage path:** when Lam Transaction Type is **Software** or **Services**, the Overview uses five
equal-width stages across the full card: **Research → Sizing → Qualification → Negotiate → Ramp**.
The native Lam process also skips Resourcing, DTOR and PTOR, including their stage-only required fields.
All retained stage gates and deal/quote/booking/financial approvals remain in force. Equipment, Reliant, Upgrade and
Evaluation opportunities keep eight stages; Deal/VPA approval processes are unchanged. This changes the stage visuals
in Scenario 2.4 and Scenario 3 (including services strategic 90007), not their quoting, booking or contract execution steps.

**Previous stage:** on Opportunity Overview, **← Previous stage** sits immediately left of **Next stage →** (when Next
is available). It moves back one stage on the active native process, so Software/Services do not revisit the hidden stages.
It is absent at the first stage and remains available when a forward gate is incomplete. Native stage-change handling
saves the new position; moving back does not submit or approve a gate or undo business actions already completed.

**Opportunity data and reset consistency:** the shared policy in `provision/opportunity_state.py` sets explicit
scenario entry stages after all selected reset steps/extensions have finished. It only finalizes opportunities written
by that reset, not unrelated legacy records. Ready-to-transact scenarios start at Commercial / Negotiate; transactions
with booked value are at Ramp. Gate demonstrations deliberately remain earlier: 90006/90008 at Qualification,
23466 at Qualification, 23477 at Sizing, and unconfigured services 12360/12361/12363 at Sizing.
Software/Services still use their five-stage path. Service-generated records use the same classification/stage rules.
Classified opportunity forms require Transaction Type and Lam Stage; unrelated unclassified records are unaffected.

Deal/VPA journeys display **Draft → Deal Analysis → Approval → Approved**, not the eight equipment stages.
Their separate Lam Stage follows actual Deal Status: Draft = Sizing; Reopened = DTOR; In Approval/Rejected = PTOR;
Approved = Commercial / Negotiate (approval alone does not mean Ramp). Transaction Type retains an existing value;
missing values are inferred from services/refurbished/upgrade classification, otherwise equipment-primary
Deals/VPAs/Strategic/Package records use Tools. An ambiguous untyped Transaction is blocked, not guessed.

**VPA agreement details:** Overview shows agreement terms and opportunity product lines (product/configuration,
committed quantity and list unit price), separately from the negotiated unit-price/discount bands. The agreement
exists before release opportunities and quotes; an empty Quotes section is not missing agreement scope.
Creating VPA-5002 copies VPA-5001's product scope; retrying only adds missing toolsets and never overwrites existing lines.

**Read-only repair preview:** `python provision/repair_opportunity_state.py --org https://forge-lam.crm.dynamics.com --out preview.json`.
Inspect and obtain explicit approval before applying with `--apply-plan preview.json`. This is not a reset:
only classification/stage/native-path corrections are proposed for open Lam-classified opportunities, including generated ones.
It preserves later native progress, rejects unknown progressed stages, and refuses a preview if records/processes changed.
No prices, approvals, balances, bookings, terms or unrelated legacy opportunities are edited. A failed correction
is explicit and readback verifies each applied record; there is no cross-record transaction or automatic rollback.

**Presenter mode (how to)**
Each use-case header (for example **1.1** or **1.2**, not every individual scene) includes **What we're solving for**
bullets to introduce the customer's requirement and intended outcomes before opening records. The summaries paraphrase
*DT R2 Platform RFP: POC Scenarios*, version 1.0 (November 2, 2026), checked against the storyline and this runbook;
they are requirement summaries, not direct quotations or claims that every requirement has already been demonstrated.
PDF page references, scene grouping, Tell/Recap actions and navigation are unchanged.

1. Home → **Command Center** → **Present** (or press Shift+P with focus in the page).
2. Pick the scenario on the left rail (or press **1**–**5**). The light is green when the scenario's seed data is ready.
3. If the card says *Reset needed*, it lists the failed checks. **Reset Scenario N data** is on the card for every scenario, even when it is *Ready*, so you can reset one scenario after rehearsing it. It runs that scenario's steps plus any step a failed check needs: Scenario 1 = accounts/leads, opportunities/processes/quotes, bookings, gaps (about 15 min because of bookings); 2 = opportunities/processes/quotes, bookings, gaps; 3 = services, gaps; 4 = spares, gaps; 5 = fieldservice, fieldchanges, gaps; C = gaps. The gaps step re-seeds every gap package, so it also restores those records in other scenarios. Scenario 1 also checks that Deals & Packages holds only PKG-1001 and VPA-5001. **Reset demo data** in the header runs all eight steps. Confirm, and the reset runs on the integration service, not the laptop: progress shows in the card at the top (*Step 3 of 4: bookings…*), the page can be closed and reopened, and the checks re-run when it finishes. *Or run it from a laptop* still shows the `load_seed` commands for failed checks with **Copy**. The buttons appear only in an org with the reset pack (see *Full reset*).
4. Pick the scene (↑/↓) and press **Enter** (or click it) to open the scene's start record. **Command Center** returns to the cockpit.

**Reviewing agent decisions (how to)**
Every agent decision card (Agent run pane, Work Order Overview, Case Story, Warranty Claim tab) carries a review bar:
- **Touchless**: no human step was needed. **Awaiting you**: the decision is taken elsewhere (PO Intake → PO board; Micro-Schedule → **Release schedule**; WO Generation → **Accept & schedule**); click **Open ›** to go there.
- Otherwise **Accept · Modify · Reject**. Modify and Reject need a reason before **Save** is enabled; Ctrl+Enter saves, Esc cancels.
- Once decided, the card shows the decision, who and when, the reason and **Undo** (Undo only in the same page session). The decision is stored on the Agent Action (`lam_humandecision`, `lam_reviewnote`), so it is visible under Integration & AI → Agent Actions.
**Demo-day browser prep (do this once, about 30 minutes before)**
Dynamics caches command bar and form metadata in the browser. After any publish, a stale cache can hide the Lam buttons (for example on Field Service forms). Before the demo, either use a fresh InPrivate window, or in the demo browser open the org, then go to Settings → Privacy → *Clear browsing data* → *Cookies and other site data* + *Cached images and files* for `lamdemo.crm3.dynamics.com` and sign in again. Then open each scenario's start record once (Presenter mode → each scene → **Enter**) so the first real click isn't a cold load.

## Scene index (POC Scenarios PDF order)
Scenes follow the POC Scenarios PDF: one section per scenario, scenes grouped under the PDF use case they prove. The number in brackets is the earlier scene number; the screenshot files and deck shot references still use it. Presenter mode uses the same IDs and order.

| Scene | Was | Use case (PDF page) | Title |
|---|---|---|---|
| [1.1a](#scene-11a-11--account-360-and-strategic-opportunity-sales-rep) | 1.1 | UC 1.1 (p15) | Account 360 and strategic opportunity |
| [1.1b](#scene-11b-17--configurable-stage-gates-and-booked-roll-up-sales-manager--sales-director) | 1.7 | UC 1.1 (p15) | Configurable stage gates and booked roll-up |
| [1.1c](#scene-11c-12--quote-config-check-versions-and-pricing-sales-ops) | 1.2 | UC 1.1 (p15) | Quote config check, versions and pricing |
| [1.1d](#scene-11d-18--tool-b-first-of-kind-plm-target-price-non-standard-request-combined-proposal-sales-rep--product-line-manager) | 1.8 | UC 1.1 (p15) | Tool B first-of-kind: PLM target price, non-standard request, combined proposal |
| [1.1e](#scene-11e-13--slot-request-kinaxis--sap-sales-order) | 1.3 | UC 1.1 (p15) | Slot request |
| [1.1f](#scene-11f-14--deal-cost-change-and-targeted-re-approval) | 1.4 | UC 1.1 (p15) | Deal cost change and targeted re-approval |
| [1.1g](#scene-11g-15--po-intake-agent-and-booking-order-manager) | 1.5 | UC 1.1 (p15) | PO intake agent and booking |
| [1.2a](#scene-12a-19--one-quote-for-tools-and-services-services-transaction-no-direct-account-creation-sales-rep) | 1.9 | UC 1.2 (p17) | One quote for tools and services; services transaction; no direct account creation |
| [1.2b](#scene-12b-111--one-po-two-tools-and-a-service-line-readiness-early-release-service-documents-order-manager) | 1.11 | UC 1.2 (p17) | One PO, two tools and a service: line readiness, early release, service documents |
| [1.3a](#scene-13a-16a--new-customer-through-mdm-duplicate-block-prospect-activation-releases-the-held-po-master-data--order-manager) | 1.6a | UC 1.3 (p17) | New customer through MDM: duplicate block, prospect, activation releases the held PO |
| [1.4a](#scene-14a-110--approved-deal-changes-package-configuration-booking-and-change-orders-bd--financial-adm--order-manager) | 1.10 | UC 1.4 (p18) | Approved deal changes: package, configuration, booking and change orders |
| [1.4b](#scene-14b-16b--forecast-change-published-to-kinaxis-and-workday-adaptive-sales-rep--sales-ops) | 1.6b | UC 1.4 (p18) | Forecast change published to Kinaxis and Workday Adaptive |
| [1.4c](#scene-14c-113--forecast-prospect-slot-and-lineage-sales-manager--sales-rep) | 1.13 | UC 1.4 (p18) | Forecast, prospect slot and lineage |
| [1.5a](#scene-15a-112--volume-purchase-agreement-create-approve-releases-exceptions-reopen-bd--approvers--order-manager) | 1.12 | UC 1.5 (p19) | Volume purchase agreement: create, approve, releases, exceptions, reopen |
| [1.5b](#scene-15b-16c--vpa-release-outside-the-agreed-discount-hold-and-targeted-exception-approval-order-manager--approvers) | 1.6c | UC 1.5 (p19) | VPA release outside the agreed discount: hold and targeted exception approval |
| [2.1a](#scene-21a-21--refurbished-tool-reliant-pricing-sales-ops) | 2.1 | UC 2.1 (p23) | Refurbished tool: Reliant pricing |
| [2.1b](#scene-21b-26--variant-rules-transaction-types-and-the-net-tool-requirement-sales-ops) | 2.6 | UC 2.1 (p23) | Variant rules, transaction types and the net tool requirement |
| [2.2a](#scene-22a-22--upgrade-checked-against-the-as-maintained-installed-base-sales-ops) | 2.2 | UC 2.2 (p24) | Upgrade checked against the as-maintained installed base |
| [2.3a](#scene-23a-23--evaluation-tool-zero-value-po-release-gates-buy-out-or-return-order-manager) | 2.3 | UC 2.3 (p24) | Evaluation tool: zero-value PO, release gates, buy-out or return |
| [2.3b](#scene-23b-28--evaluation-gates-in-any-order-decline-return-extensionoverdue-and-buy-out-order-manager--product-group) | 2.8 | UC 2.3 (p24) | Evaluation: gates in any order, decline, return, extension/overdue and buy-out |
| [2.4a](#scene-24a-24--software-license-keys-and-renewal-created-at-booking-order-manager) | 2.4 | UC 2.4 (p25) | Software: license keys and renewal created at booking |
| [2.4b](#scene-24b-29--software-discount-tier-approval-legal-review-keys-entitlement-and-renewal-order-manager--software-pm--legal) | 2.9 | UC 2.4 (p25) | Software: discount tier approval, Legal review, keys, entitlement and renewal |
| [2.5a](#scene-25a-25--quote-revision-inside-vs-outside-the-approved-guardrails-sales-ops--approvers) | 2.5 | UC 2.5 (p25) | Quote revision inside vs. outside the approved guardrails |
| [2.5b](#scene-25b-210--revisions-of-the-approved-refurb-quote-inside-outside-and-second-round-sales-ops--approvers) | 2.10 | UC 2.5 (p25) | Revisions of the approved refurb quote: inside, outside and second round |
| [3.1a](#scene-31a-31--from-account-360-to-service-contract-account-manager--services-finance--legal--treasury--contract-manager) | 3.1 | UC 3.1 (p31) | From Account 360 to service contract |
| [3.1b](#scene-31b-39--contracts-and-entitlements-in-mylam-customer-equipment-manager) | 3.9 | UC 3.1 (p31) | Contracts and entitlements in MyLam |
| [3.2a](#scene-32a-32--results-based-coc-optimization-contract-cost-model-margin-sensitivity-lam-auto-approval-rule-services-ops--services-finance) | 3.2 | UC 3.2 (p32) | Results-based (CoC Optimization) contract: cost model, margin sensitivity, Lam auto-approval rule |
| [3.2b](#scene-32b-35--results-based-contract-end-to-end-services-sales--services-finance) | 3.5 | UC 3.2 (p32) | Results-based contract end to end |
| [3.2c](#scene-32c-36--negotiated-change-legal-re-approval-and-activation-trigger-legal--services-ops) | 3.6 | UC 3.2 (p32) | Negotiated change, Legal re-approval and activation trigger |
| [3.3a](#scene-33a-33--spares-forecast-contract-from-sap-consumption-history-services-sales--pricing) | 3.3 | UC 3.3 (p33) | Spares forecast contract from SAP consumption history |
| [3.3b](#scene-33b-37--spares-deal--contract--activation-bd--spares-planner) | 3.7 | UC 3.3 (p33) | Spares deal → contract → activation |
| [3.4a](#scene-34a-34--renewal-generated-from-contract-data-and-tool-health-services-ops--services-finance) | 3.4 | UC 3.4 (p33) | Renewal generated from contract data and tool health |
| [3.4b](#scene-34b-38--renewal-of-456800-co-term-proration-add-tool--remove-service-services-sales) | 3.8 | UC 3.4 (p33) | Renewal of 456800: co-term, proration, add tool / remove service |
| [4.1a](#scene-41a-4x-agent-run--spares-intake-agent-run-the-inbox-email-to-order-spares-csr) | 4.x | UC 4.1 (p37) | Spares Intake agent: run the inbox, email to order |
| [4.1b](#scene-41b-46--spares-desk-pdf-and-spreadsheet-pos-fru-mdm-extension-price-blanket-release-multi-ship-to-spares-csr) | 4.6 | UC 4.1 (p37) | Spares desk: PDF and spreadsheet POs, FRU, MDM extension, price, blanket release, multi-ship-to |
| [4.1c](#scene-41c-410--mylam-spares-order-order-status-and-shipment-tracking-customer-buyer) | 4.10 | UC 4.1 (p37) | MyLam: spares order, order status and shipment tracking |
| [4.2a](#scene-42a-4x-agent-run--missing-price-typed-exception-pricing-workflow-automatic-resume-spares-csr--pricing) | 4.x | UC 4.2 (p38) | Missing price: typed exception, pricing workflow, automatic resume |
| [4.2b](#scene-42b-47--entitlement-and-validation-exceptions-spares-csr--account-team--credit--trade-compliance) | 4.7 | UC 4.2 (p38) | Entitlement and validation exceptions |
| 4.3a | → 5.4a | UC 4.3 (p39) | Field parts request: same run as 5.4a (WO 34534), shown in Scenario 5 |
| [4.4a](#scene-44a-4x-agent-run--order-change-on-the-open-case-a-task-not-a-new-case-order-admin) | 4.x | UC 4.4 (p39) | Order change on the open case: a task, not a new case |
| [4.4b](#scene-44b-48--changes-cancellations-shortages-escalation-dormant-part-part-transition-spares-csr--escalations-specialist) | 4.8 | UC 4.4 (p39) | Changes, cancellations, shortages, escalation, dormant part, part transition |
| [4.5a](#scene-45a-4x-agent-run--shortfall-solved-from-supply-without-leaving-the-case-commit-revised-order-admin) | 4.x | UC 4.5 (p40) | Shortfall solved from supply without leaving the case; commit revised |
| [4.5b](#scene-45b-49--shipment-events-delivery-invoice-and-close-out-supply-slip-quality-block-spares-csr--quality) | 4.9 | UC 4.5 (p40) | Shipment events, delivery, invoice and close-out, supply slip, quality block |
| [5.1a](#scene-51a-51--install-micro-schedule-install-lead--planner) | 5.1 | UC 5.1 (p45) | Install micro-schedule |
| [5.1b](#scene-51b-57--tool-install-from-shipment-to-signed-acceptance-install-planner--service-coordinator--customer) | 5.7 | UC 5.1 (p45) | Tool install from shipment to signed acceptance |
| [5.2a](#scene-52a-52--ei-alarm--covered-break-fix-coordinator--planner--engineer) | 5.2 | UC 5.2 (p46) | EI alarm → covered break-fix |
| [5.2b](#scene-52b-58--break-fix-execution-pass-down-debrief-core-return-and-closure-field-engineer--fsm) | 5.8 | UC 5.2 (p46) | Break-fix execution, pass-down, debrief, core return and closure |
| [5.3a](#scene-53a-516--mylam-service-request-with-entitlement-check-case-status-and-install-visibility-customer-equipment-manager) | 5.16 | UC 5.3 (p47) | MyLam: service request with entitlement check, case status and install visibility |
| [5.3b](#scene-53b-53--portal-request-with-no-contract-billable-po-hold-scope-change-coordinator--service-manager) | 5.3 | UC 5.3 (p47) | Portal request with no contract: billable, PO hold, scope change |
| [5.3c](#scene-53c-59--tm-scope-control-settle-customer-sign-off-entitlement-review-service-coordinator--customer) | 5.9 | UC 5.3 (p47) | T&M scope control, settle, customer sign-off; entitlement review |
| [5.5a](#scene-55a-510--resident-engineer-opens-a-warranty-wo-at-the-tool-no-case-resident-field-service-engineer) | 5.10 | UC 5.4 + 5.5 (p48) | Resident engineer opens a warranty WO at the tool, no case |
| [5.4a](#scene-54a-511--field-desk-parts-request-from-the-field-knowledge-escalation-pass-down-resident-field-service-engineer) | 5.11 | UC 5.4 + 5.5 (p48) | Field desk: parts request from the field, knowledge, escalation, pass-down |
| [5.5b](#scene-55b-512--time-travel-and-expenses-debrief-warranty-split-and-closure-resident-fse--warranty-administrator--equipment-manager) | 5.12 | UC 5.4 + 5.5 (p48) | Time, travel and expenses, debrief, warranty split and closure |
| [5.A1](#scene-5a1-514--offline-engineer-at-the-tool-joseph-aurore-field-service-engineer) | 5.14 | Additional (p49) | Offline engineer at the tool |
| [5.A2](#scene-5a2-515--sync-conflict-and-stale-content-joseph-aurore--dispatcher-at-hq) | 5.15 | Additional (p49) | Sync conflict and stale content |
| [5.A3](#scene-5a3-56--field-change-campaign-scoped-by-teamcenter-field-change-coordinator) | 5.6 | Additional (p49) | Field change campaign scoped by Teamcenter |
| [5.A4](#scene-5a4-513--field-change-tracked-to-verified-closure-with-aging-field-change-coordinator) | 5.13 | Additional (p49) | Field change tracked to verified closure, with aging |
| [5.E1](#scene-5e1-517--service-configuration-and-outcome-measures-service-operations-lead) | 5.17 | §9.7 (p50) | Service configuration and outcome measures |
| [5.X1](#scene-5x1-54--preventive-maintenance-driven-by-ei-rf-hours-service-planner) | 5.4 | Extra (extra) | Preventive maintenance driven by EI RF-hours |
| [C.1](#scene-c1-c1--same-data-restricted-user-role-field-security-and-the-agent-acting-as-the-user-sales-ops--it) | C.1 | §4.1 (p13) | Same data, restricted user: role, field security and the agent acting as the user |
| [C.2](#scene-c2-c2--who-did-what-as-whom-audit-trail-compliance--it) | C.2 | §4.1 (p13) | Who did what, as whom: audit trail |
| [C.3](#scene-c3-c3--endpoint-failure-hold-and-controlled-retry-integration--it) | C.3 | §4.3 (p14) | Endpoint failure, hold and controlled retry |
| [C.4](#scene-c4-c4--poc-measures-dashboard-exec--pmo) | C.4 | §4.2 (p14) | POC measures dashboard |
| [C.5](#scene-c5-c5--one-platform-every-appendix-a-solution-area-evidence-versions-exec--enterprise-architecture) | C.5 | App. A (p52) | One platform, every Appendix A solution area; evidence versions |
| CPQ | CPQ | lamdemo org | [Mach IQ configuration rules](#cpq-scene-lamdemo-org--mach-iq-configuration-rules-brd-41426--quote-rules-q1q8-sales-ops--product-marketing) |

> **Run order** (dependencies inside the PDF order): 1.1g before 1.3a (it holds PO 4500098767) · 3.2b before 3.2c · 3.3b before 4.1b · 4.1a before 4.2a, 4.4a and 4.5a · 5.1a before 5.1b · 5.3b before 5.3c · 5.5a before 5.4a and 5.5b (4.3a is the 5.4a run). 5.5 is superseded by 5.5a, 5.4a and 5.5b. Do a full presenter reset and a dry run before Dec 17.

## Full reset (run the day before and the morning of the demo)
**One button (forge and lamdemo):** Command Center → **Present** → **Reset demo data** → **Reset**. The integration service runs the `load_seed` steps below in order (accounts/leads → opportunities/processes/quotes → bookings → services → spares → fieldservice → fieldchanges → **gaps**) with its own identity. The **gaps** step runs every `provision\seed_ext\*.py` in file-name order (cross, offline, portal, s1a, s1b, s2, s3, s4, s5a, s5b). It restores the records for every scene in Scenarios 1–5 and C.1–C.5, re-applies the C.1 security and sharing, and deletes 90005. It needs no laptop, az login or Python. Measured: forge about 7 min, lamdemo about 3 min. Progress and the full step log are on the *Demo Control / Reset* row in Integration Logs (**Log** opens it). A second reset is refused while one runs. `provision_maintenance.py` and `provision_knowledge.py` are not part of it (day-before scripts, below).
- The service runs the code and seed data from the **reset pack** web resource `lam_/reset/resetpack.js`. After changing `load_seed.py`, `provision_schema.py`, `provision_processes.py` or `data/seed`, rebuild it in **both** orgs (no container redeploy): `python provision\build_reset_pack.py --org https://lamdemo.crm3.dynamics.com`, then with `$env:AZURE_CONFIG_DIR="$HOME\.azure-forge"` the same with `--org https://forge-lam.crm.dynamics.com`.
- The CPQ configurator quotes (those with `cfgdata`, e.g. 400141) load only in orgs with the CPQ schema (lamdemo); other orgs skip them.
- Redeploying forge's integration service needs your PIM roles active first: **Contributor** (subscription) and **Role Based Access Control Administrator** (`rg-lamdemo-integration`).

**From a laptop:**
```powershell
cd provision
python load_seed.py --org https://forge-lam.crm.dynamics.com --only accounts,leads        # MDM: Customer 4 back to Prospect, requests restored, live requests deleted
python load_seed.py --org https://forge-lam.crm.dynamics.com --only opportunities,processes,quotes   # deals, BPF stages, forecast categories (1.4b), VPA-5001 approval baseline (1.5b), Scenario 2 opportunities 23463/23464 (and deletes renewal 24567), quotes (deletes draft versions made in the demo), slot CTL-610045
python load_seed.py --org https://forge-lam.crm.dynamics.com --only bookings               # PO inbox, 13 POs (~10 min); deletes Scenario 2 conversion bookings and eval sales orders
python load_seed.py --org https://forge-lam.crm.dynamics.com --only services               # Scenario 3: deletes Account 360 services deals/quotes, Icertis contracts and entitlements; clears tool coverage; restores deal 70002 / quote 400125_v1 (3.2a) and isolated Deal 70033 / CID 12363 / quote 400144_v1 (3.3a)
python load_seed.py --org https://forge-lam.crm.dynamics.com --only spares                 # Scenario 4: deletes agent spares cases/orders/drafts, re-creates EM-01..EM-10, restores case 1235 / order 8013896
python load_seed.py --org https://forge-lam.crm.dynamics.com --only fieldservice           # Scenario 5: deletes child WOs 34536-*, agent WOs, ALM-* cases, FP-* parts cases; resets WO 34536, tool 21345 (Up), claim WC-5501; re-creates SR-5301
python load_seed.py --org https://forge-lam.crm.dynamics.com --only fieldchanges           # 5.A3/5.A4: deletes the PCN-6001 campaign WOs, agent actions and Teamcenter logs; PCN-6001 back to Draft with no tools
python provision_maintenance.py --org https://forge-lam.crm.dynamics.com                  # 5.X1: rebuilds the Kiyo GX PM plans, RF-hour readings and the 98754 PM work orders dated to today (run the day before)
python provision_knowledge.py --org https://forge-lam.crm.dynamics.com                    # X01: Lam articles published and linked (incident types, products, WO 34536); removes case-article links made in a demo
python check_pointake.py --org https://forge-lam.crm.dynamics.com                         # 1.1g: "Run PO Intake Agent" grid command present in Lam Demo and Sales Hub (add --fix to re-apply)
```
Then delete anything created live during a rehearsal (the loader does not delete extra records):
- Quote versions created by **New version** (Studio) / **New Version** (ribbon) that were moved out of Draft (draft versions such as `400123_v4` are now deleted by the `quotes` step).
- Slot requests other than **CTL-610045**.
- Transactional opportunities created by **Create transactions** (Overview) / **Create Transactional Opportunities** (ribbon) (names ending in *Tool A*, *Tool B*, *Services*).

**Deals & Packages (scenes 1.4a, 1.4c, 1.5a):** the s1b seed (part of **gaps**) rebuilds package **PKG-1001** (deals 70001 + 70012) and deletes every other Package opportunity and package link made in a rehearsal (e.g. *Customer 1 APAC Ltd. - New package*). It also removes VPA-5002, its releases 23495–23498 and quote versions 400231_v2+, and puts BK-23457-01, CTL-610047/CTL-610048 and 23457's forecast category back. Check afterwards: Customer 1 → **Deals & Packages** shows PKG-1001 > 70001 (20.0M, Approved) and 70012 (Draft), and VPA-5001 only.

---

## Scenario 1 – Integrated deal (PDF p15–21)

## Use case 1.1 – Two tools for an existing account (p15)
> **Lam asks:** Two tools of one model for two fabs: configuration A repeated, configuration B first-of-its-kind; configurable stages and gates, quote, slot, approvals, PO to booking.
> **Scenes:** 1.1a, 1.1b, 1.1c, 1.1d, 1.1e, 1.1f, 1.1g

## Scene 1.1a [1.1] – Account 360 and strategic opportunity (Sales Rep)
> **PDF:** Use case 1.1, p15

### Before the demo
- Run the full reset. **Start from Presenter mode:** Command Center → **Present** → Scenario 1 should show *Ready*; scene 1.1a opens opportunity **90001**. Pin **90001-S (clean start)** in a second tab; check it shows no transactions. Open **Customer 1 APAC Ltd.** (MDM 100245) from the opportunity's account link or Sales → Accounts.
- After a deployment, hard refresh (Ctrl+Shift+R) so the Overview tab loads the latest version.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Home → **Command Center**: point at the KPI cards and *Waiting for you* → Account **Customer 1 APAC Ltd.** → **Service Coverage (Account 360)** tab (fabs and tools), then Summary / contacts / related opportunities. *Classic path:* Summary tab only. | "One customer record mastered from MDM, with its fabs as functional locations, the same locations Field Service uses later." |
| 1.1 | Opportunity **90001-S - Customer 1 Fab 1 130 nm conductor etch (clean start)** → **Overview**: Strategic, PTOR, $20,000,000, 130 nm conductor etch, Fab 1, owner Mr. John Doe; no *Transactions*, quote or deal; Copilot summary reads *no transactional deals yet* (shot 1.1-1.1a). **Summary** tab → Timeline: two *Prior evidence* notes, the Customer 1 capacity plan and installed base 21345 / original FID 19876 / $9.9M (shot 1.1-1.1b) | "This is where the POC starts: a strategic opportunity and the evidence behind it, but no transactional opportunity, quote or deal yet. 90001-S is a synthetic clean-start copy of the strategy we'll work; 90001 is the same strategy after it's been worked." [S1-5.2-01] |
| 2 | Opportunity **90001** → **Overview** tab: stage journey (8 stages: Research → Ramp) | "The strategic opportunity follows Lam's own stages. It's at PTOR today." |
| 3 | On the Overview, point at the gate chips *To pass PTOR:* (click a chip to jump to the empty field); try to move on with the business process bar. **Next stage →** only appears once the required items are filled. | "Gates are enforced: a form notification tells the rep exactly what's missing, and the gate result is recorded." |
| 3.1 | On **90001-S** (still at PTOR) the chip row reads *To pass PTOR: Margin target %* and there is no **Next stage** (shot 1.1-3.1a) → **Summary** tab → *Margin target %* = **35** → **Save** (shot 1.1-3.1b) → **Overview**: the *Margin target* chip is gone, a *Margin target 35%* stat appears and **Next stage →** is offered (shot 1.1-3.1c). Do **not** click Next stage; step 5 runs at PTOR | "The stage can't be left until its required information is complete. Fill in the margin target and the move is allowed; the gate checks the data, not the person. I'll leave it here so we can create the transactions." [S1-UC1.1-E01, S1-UC1.1-E02] |
| 4 | Overview → *Transactions* cards and the deal stats. *Classic path:* **Lam** tab → transaction and deal subgrids | "Underneath sit the transactional opportunities (FID tools, CID services) and the deal that approves them together." |
| 4.1 | Opportunity **90001** → **Evidence** tab → *Tool A / Tool B*: same model **Kiyo GX**, different configuration, buyer and site. Tool A FID **23456**: L6, 6 PMs, repeat of FID 19876, buyer **Jane Smith**, Fab 1, ship-to 300145, quote 400123_v3, target 9.9M from 400100_v1, final 10M. Tool B FID **23477**: configuration Kiyo GX_4 (first of kind), buyer **Wei Chen**, Fab 2, strategic 90006, quoted in Scene 1.1d (shot 1.1-4.1a) → scroll to *Configuration A replicated at a new site*: prior tools 21345, 23435, 64567 from FID 19876 at Fab 1, replicated at 90002 Fab 2 (shot 1.1-4.1b) | "Two tools of the same model, each with its own configuration, buyer and site. Configuration A was sold to this customer before, so it's priced from that sale and replicated at a new fab. Configuration B is first of kind, so the product line manager sets its target with business development." [S1-UC1.1-01, S1-UC1.1-02, S1-UC1.1-03, S1-UC1.1-09, S1-UC1.1-10, S1-5.6-04] |
| 4.2 | Same **Evidence** tab → *Thresholds & stage gates* → *Lam Strategic Opportunity: stage definitions* and *Lam Transactional Opportunity: stage definitions*: each stage with *Required to leave the stage*, *Also captured*, *Gate owner / approver* and *Gate* (e.g. strategic PTOR requires **Margin target %**, owner Product line manager) (shot 1.1-4.2) | "Each stage is defined here: what must be filled in to leave it, what else is captured, and who owns the gate. Stages and required fields come from the business process flow; gate owners and approvals from one configuration setting. No code." [S1-UC1.1-04, S1-UC1.1-05] |
| 5 | Back on **90001-S** → Overview → **Create transactions** → confirm dialog *Create Transactional Opportunities* (shot 1.1-5a) → **TRANSACTIONS · 3**: Tool A repeat configuration, Tool B first of kind (PLM target price), Services, each on the transactional process (shot 1.1-5b). *Classic path:* command bar → **Create Transactional Opportunities** | "From the strategy, one click creates the Tool A, Tool B and Services transactions, each on the transactional process. From Scene 1.1c we continue on 90001, the same strategy already worked, with FID 23456, CID 12345 and deal 70001. The reset deletes these three and restores the clean start." [S1-5.2-01, S1-UC1.1-06] |

### Reset
The full reset deletes the three transactions created on **90001-S** in step 5 and restores its clean start (PTOR, $20M, prior-evidence notes). Manually: delete the three *90001-S - …* transactions.

### Troubleshooting
| Symptom | Fix |
|---|---|
| A button is missing on the Overview | Actions show only in the right state and opportunity type (**Create transactions** only on Strategic). Hard refresh (Ctrl+Shift+R); if still missing, use the classic ribbon command. |
| Overview tab is blank or the form opens on another tab | Hard refresh (Ctrl+Shift+R). Re-run the UI publish if the tab is missing after a deployment. |

---

## Scene 1.1b [1.7] – Configurable stage gates and booked roll-up (Sales Manager / Sales Director)
> **PDF:** Use case 1.1, p15

### Before the demo
Run the s1a reset. Opportunity **90006** (synthetic second strategic opportunity: Customer 1 Fab 2 Tool B pursuit, Tools only) is at *Qualification* with no gate approval.
Start on 90006 → **Overview**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **90006** → **Overview** (hero, stage bar, transactions) | "This is a second strategic opportunity for the same customer: the Tool B pursuit at Fab 2. Its transaction, FID 23477, rolls up to it the same way the Fab 1 transactions roll up to 90001." [S1-5.1-01, S1-5.1-02] |
| 2 | Overview → **Next stage →** (or the BPF *Next Stage*) | "Moving past Qualification needs a gate approval. The banner names the approver, Sales Director (strategic accounts), and the stage doesn't move." [S1-UC1.1-05, S1-UC1.1-E02] |
| 3 | Overview → **Stage gates** → dialog *Stage gates and approvers* | "Gates are configuration, not code. For each process and stage you set who owns the gate and whether an approval is needed to move on. **Save gate configuration** applies to the next stage move." [S1-UC1.1-05, S1-UC1.1-E02] |
| 3.1 | In the dialog tick **PTOR** → *Approval to move on* **required** → **Save gate configuration** (shot 1.7-3.1) | "Watch: I change a gate. PTOR now needs an approval, and I save it. No code, no deployment." [S1-UC1.1-05] |
| 3.2 | Opportunity **90001** → **Evidence** tab → *Thresholds & stage gates* → *Lam Strategic Opportunity: stage definitions*: PTOR now reads **approval required** (read live from the configuration) (shot 1.7-3.2) | "The stage definitions pick it up straight away: PTOR is now an approval gate." [S1-UC1.1-05] |
| 3.3 | Back in **Stage gates**: untick **PTOR** *required* → **Save gate configuration** (shot 1.7-3.3). This restores the demo configuration | "And I put it back the same way." [S1-UC1.1-05] |
| 4 | Close the configuration dialog → Opportunity **Overview → Request gate approval**, beneath the current stage's gate details | "The request becomes a task for the Sales Director, with a due date. It's on the opportunity timeline." [S1-UC1.1-E02] |
| 5 | Same Opportunity Overview → **Approve as Sales Director (strategic accounts)** | "The director approves. Who approved and when is stamped on the task and on the opportunity's gate status." [S1-UC1.1-E02] |
| 6 | Same Overview → **Next stage →** | "Now the stage moves to DTOR." [S1-UC1.1-05] |
| 7 | Opportunity **90001** → **Overview** | "Back on the first strategic opportunity." |
| 8 | Overview → **Booked roll-up** | "Booked value by strategic opportunity. Each booking is counted once, at the transaction it belongs to, and rolls up; the deal isn't added on top. Nothing is booked under 90001 yet: bookings only come from customer POs, and we book them in Scene 1.1g. We'll come back to this same view then and watch it fill in." (Shows $0 for every child at this point.) [S1-UC1.2-08] |
| 8.1 | Opportunity **90001** → **Evidence** tab → *Roll-up & forecast*: *Booked value (rolled up, counted once)* with the note that the workbook books **19,850,000** for this RFQ (tool 9.85M after credits + services contract 10M) (shot 1.7-8.1: booked value empty at this point) | "The same roll-up on the strategic opportunity itself. It's empty until the POs book in Scene 1.1g; the workbook's 19.85 million is this RFQ's share of what will book." [S1-UC1.1-20, S1-5.7-10, S1-UC1.2-08] |
| 8.2 | Same sub-tab → *Children of 90001*: each child with its D365 and Lam forecast category and booked value (shot 1.7-8.2) | "Each child opportunity with its forecast category and booked value, in the parent view. Booked is blank on all of them for now." [S1-UC1.4-E15, S1-UC1.2-08] |

### Expected outcome
90006 is at DTOR. Gate task *Gate approval …* is Completed. `lam_gatestatus` = *Gate approved Qualification → DTOR by Sales Director …*.
Request/approval controls appear only when the current stage of the active Strategic or Transactional process requires approval in the live gate configuration. A pending request shows the configured approver's button; a completed request shows an approved badge. Stages without required approval show neither control. The Stage gates dialog remains the configuration editor, and required fields and explicit **Next stage** progression are unchanged.

### Reset
s1a reset (deletes the gate tasks, clears the gate status, puts 90006 back at Qualification).

---

## Scene 1.1c [1.2] – Quote config check, versions and pricing (Sales Ops)
> **PDF:** Use case 1.1, p15

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23456** → Overview → *Quotes* card **400123_v3** (Accepted, primary) → **Studio** tab: version rail v1/v2/v3 for the **400123** family only; **400161_v1** is a separate tools-and-services quote for Scene 1.2a | "Quotes are versioned: v1, v2 and v3 for the same configuration, Kiyo GX on L6 with 6 PMs." |
| 2 | Studio → *SAP Variant Configuration* card (pill *SAP VC valid*). If the pill says *Config not checked*: **Validate configuration** → the Agent run pane shows the SAP VC call. *Classic path:* **Validate Config (SAP VC)** → wait about 10 seconds → refresh | "SAP Variant Configuration checks the build. This one is valid, and the option prices come back too." |
| 3 | Edit the **Configuration** field: change `6 PMs` to `8 PMs` → save → Studio **Validate configuration** (if it is not shown because the status is still Valid, use the ribbon **Validate Config (SAP VC)**) → the pane and Studio refresh | "8 PMs on L6 is invalid. SAP says the platform supports at most 6 process modules, and the quote is held." Then change it back to `6 PMs`. |
| 4 | Studio → KPIs and price ladders → *Detailed waterfall ›* (opens the **Lam Version & Pricing** tab) | "The price waterfall: list, target, offered and final, with discount at each step." |
| 5 | Studio → click a line (opens the quote line) → **Lam Pricing** tab → price method **Override** | "Override needs an approver and a reason. Every price round is appended, so the negotiation history is on the line." |
| 5.1 | On the same quote line (400123_v3 line 1) → **Lam Pricing** → *Target Price* and *Target Price Source*; *Credits on the Quote* | "The target isn't a guess. It comes from the last accepted price for this customer and configuration, quote 400100_v1 on FID 19876, $9.9M. The source is on the line. Credits given on the quote, $200k system credit, are visible too." [S1-UC1.1-02, S1-UC1.1-09, S1-UC1.1-E17] |
| 6 | Studio → **New version** | "A new version copies the lines and becomes 400123_v4." |
| 7 | On the new version → Studio → **Set primary**. *Classic path:* **Set as Primary** | "Only one version is primary per opportunity; that's the one that books." |
| 8 | **Integrations** tab (or the Agent run pane of any call) | "Each SAP call is logged with its request and response." |
| 8.1 | Quote **400123_v3** → **Spec Responses** tab | "The customer sent six specification questions with the RFQ." [S1-UC1.1-E03] |
| 8.2 | **Suggest responses** (about 10–20 s) | "The spec response agent drafts answers from the approved library, with a cited source and confidence for each. Anything it can't answer confidently, like a uniformity guarantee, goes to an expert." [S1-UC1.1-E03, S1-UC1.1-E04, S1-UC1.1-E05] |
| 8.3 | **Accept** on SQ-400123-02 (and -03) | "A person accepts, edits or rejects each one before it goes to the customer." [S1-UC1.1-E05] |
| 8.4 | Quote **400130_v1** → **Spec Responses** → **Suggest responses** | "On another quote, the same approved answers are reused." [S1-UC1.1-E06] |
| 8.5 | Opportunity **90001** → **Evidence** tab → *Spec confidentiality*: quote **400123_v3** has 5 *Technical* questions and **SQ-400123-05** *Commercial*; approved response **SR-1004** is customer-specific to Customer 1: suggested on 400123 and **withheld** on **400130_v1** (Customer 4) (shot 1.2-8.5) | "The specification mixes technical and commercial questions. Suggested answers come only from the approved library: generic answers are reused anywhere, but an answer tied to one customer is never suggested on another customer's quote, so nothing leaks between customers." [S1-UC1.1-E03, S1-UC1.1-E05, S1-5.7-NF7] |

### Reset
Delete `400123_v4`, then run `load_seed --only quotes` to make v3 primary again and restore its configuration.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Validate configuration** on the Studio | It shows only when the configuration status is not Valid. Use the ribbon **Validate Config (SAP VC)**, or hard refresh (Ctrl+Shift+R) after saving. |
| No **Submit revision** / **Set primary** | **Submit revision** shows only on a non-primary version; **Set primary** only where allowed. Save first, then hard refresh. |

---

## Scene 1.1d [1.8] – Tool B first-of-kind: PLM target price, non-standard request, combined proposal (Sales Rep / Product Line Manager)
> **PDF:** Use case 1.1, p15

### Before the demo
s1a reset. Transaction **23477** (Tool B, first of kind) has no quote and no NSR. Price method = Override.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23477** → **Overview** | "Tool B is a first-of-kind configuration. There's no price history, so the product line manager sets the target price." [S1-UC1.1-01, S1-C-08] |
| 2 | Overview → **First-of-kind steps** (dialog *Tool B: first of kind*) | "Here are the steps: raise the non-standard request, quote it, have PLM set the target, then approve." [S1-UC1.1-01, S1-UC1.1-03] |
| 3 | **Raise NSR-3102** | "The non-standard request goes to the product line manager as a case." [S1-UC1.1-E07] |
| 4 | **Create quote 400160_v1** | "The quote is created, and the open NSR links to line 1 by itself." [S1-UC1.1-E08, S1-UC1.1-07] |
| 5 | **Set target price (PLM)** → *Target price source*: *Set by product line manager with BD ... first of kind, recorded once on the quotation (locked)* | "There's no prior sale of this configuration, so the product line manager sets the target with business development: 11.2 million. It's recorded once, with its source, and locked." [S1-UC1.1-10, S1-UC1.1-03] |
| 6 | **Submit quote for approval** | "Blocked: NSR-3102 is still open. The quote can't be approved until PLM decides." [S1-UC1.1-E09] |
| 7 | Open quote **400160_v1** (form banners) → line 1 | "The rep sees it on the quote too: a banner for the open NSR, and the line shows the target is locked." [S1-UC1.1-E09, S1-UC1.1-10] |
| 8 | Back in the dialog → **Approve NSR-3102 (PLM)** | "PLM approves the non-standard item at $180,000." [S1-UC1.1-E07] |
| 9 | **Submit quote for approval** | "Approved. There are no open NSRs and the target is set." [S1-UC1.1-E09] |
| 10 | **Combined proposal PR-7001** | "The customer gets one proposal for both tools and the services. Round 2 already holds Tool A's quote 400123_v3 and the services quote 400124_v2; Tool B's quote 400160_v1 joins it: four lines, $31.95M. It's built from the quotes, so there's no retyping." [S1-UC1.1-08, S1-UC1.1-16] |
| 10.1 | Opportunity **90001** → **Evidence** tab → *Proposal & line prices*: **PR-7001** round 2, deal 70001, quotes 400123_v3 + 400124_v2, released 2027-01-08. Lines: 400123_v3/1 list 12,500,000, target 9,900,000, round 1 **$10,400,000**, round 2 **$10,000,000**, final 10,000,000, override approver **Business development**, reason **Competitive response in round 2**; 400123_v3/2 NSR-3101 150,000; 400124_v2/1 CID 12345 covering 21345, 23435, 64567 (shot 1.8-10.1) | "For each line: target, what we offered in each of the two rounds, and the final price. The round-2 override is recorded with who approved it, business development, and why: a competitive response." [S1-UC1.1-08, S1-UC1.1-11, S1-UC1.1-13, S1-UC1.2-03] |
| 10.2 | Same sub-tab → *How the lines are linked*: quote line → transaction (*Line Opportunity*), service → tool it covers (*Covered Tool Opportunity*), transaction → strategic (*Parent Opportunity*), transaction → deal (*Deal*), PO → transactions (booking *Quote* + *Opportunity*), order → quote (shot 1.8-10.2) | "How the lines are linked: every quote line points to its own transaction, the service line also to the tool it covers, transactions to the strategic and to the one deal, and each PO line and order back to the quote line. They're lookups, so reclassifying the strategic doesn't break them." [S1-UC1.2-06, S1-UC1.2-07, S1-UC1.2-09, S1-UC1.2-10] |
| 11 | **Settings** → Price method **Discount** | "How prices show to the customer is a setting: Override shows the final price, Discount shows the % off list." [S1-UC1.1-12, S1-UC1.1-14] |
| 12 | **Proposal PR-7001** | "Same proposal with the Discount % column." [S1-UC1.1-12, S1-UC1.1-14] |
| 13 | **Release** PR-7001 | "Release checks the deal is approved, then records the release on deal 70001." [S1-UC1.1-18] |
| 14 | Settings → Price method back to **Override** | "Back to the default." |

### Expected outcome
NSR-3102 is Approved ($180k). 400160_v1 `lam_quoteapproval` = *Approved: …*. A note *PR-7001 released to customer* is on 70001.

### Reset
s1a reset (deletes 400160_v1, NSR-3102 and the PR-7001 note, and clears the price-method value).

---

## Scene 1.1e [1.3] – Slot request (Kinaxis → SAP sales order)
> **PDF:** Use case 1.1, p15

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23456** → **Overview** → **Request slot**. *Classic path:* **Request Slot (Kinaxis)** | "The rep asks for a build slot from the opportunity. The form is prefilled: opportunity, quote, requested date." |
| 2 | Save → **Submit to Kinaxis** (slot request ribbon; the slot request opens on its **Story** tab, which also has a Submit button) | "It goes to Kinaxis through the integration layer." |
| 3 | Wait about 20 seconds → **Integration & AI → Integration Log** (or watch the Agent run pane if it opened) | "The first attempt failed with a 503; the platform retried and Kinaxis committed. No one had to re-key anything." |
| 4 | Back on the slot request → refresh | "Committed ship date and build location came back. SAP then created the sales order, and the slot is Approved." |
| 5 | Opportunity **23456** → Overview → refresh: *Ship committed* stat and the *Slots · Kinaxis* card: **CTL-610045** Approved, requested **2027-09-30**, committed **2027-09-24** (shot 1.3-5) | "The slot is approved before the deal moves on: Kinaxis committed the 24th of September against a requested 30th. The committed ship date and SAP order reference are now on the opportunity." [S1-UC1.1-16, S1-UC1.1-17] |
| 5.1 | (Talk only; no click.) The 1.3 slot CTL-610045 commits **2027-09-24**, ahead of the requested **2027-09-30**. Point forward to Scene 1.4a step 5: deal 70001's FID 23457 slot **CTL-610047** comes back from Kinaxis committed **2027-11-13** against a requested **2027-10-30**, flagged *Late: after the requested date* (shots 1.10-5a, 1.10-5b) | "Here Kinaxis beat the requested date. When it can't, the committed date comes back later than requested and is flagged as an exception for the rep; you'll see that on deal 70001 in a moment." [S1-UC1.4-E07, S1-UC1.4-E08] |

### Reset
Presenter **Scenario 1 → Reset** (or **Reset demo data**) removes prior-run slot requests on **23456**, including their
integration logs, tasks and notes, and clears quote links to the deleted slots. Seeded **CTL-610045** is restored as the
Approved finished example; slots on other opportunities are not removed by this cleanup. The same cleanup runs with
`load_seed --only quotes` (the **opportunities, processes, quotes** reset group). Confirm nobody is mid-demo before resetting.

---

## Scene 1.1f [1.4] – Deal cost change and targeted re-approval
> **PDF:** Use case 1.1, p15

### Before the demo
- Run the full reset. Deal **70001** must be **Approved**, cost at approval 12,150,000, margin 39.5, maximum discount 22. Presenter mode → Scenario 1 → scene 1.1f opens deal 70001.
- The in-app approval card is the primary path. Optionally have Teams (or Outlook) open as admin@ to show the same approval as an adaptive card.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **70001** (Deal) → **Overview**: *Approvals* stat, *Deal desk · AI summary* | "This deal was approved by Business Development (discount) and Financial ADM (value and margin)." |
| 2 | Overview → **Get cost** → the Agent run pane shows the SAP call; the form refreshes itself. *Classic path:* **Get Cost (SAP S/4)** → wait about 15 seconds → refresh | "SAP now says 12.4M, up 250K since approval. Margin drops to 38% and the deal is reopened automatically." |
| 3 | Overview → **Submit for approval**. *Classic path:* **Submit for Approval**. If the deal already shows *In Approval* after **Get cost** (the cost change re-submits automatically), skip the click and just point at the route. | "Only the approver whose inputs changed has to re-approve: Financial ADM. Business Development's discount didn't move, so it isn't asked again." |
| 4 | Overview → **Review & decide** (or Command Center → *Waiting for you* → the deal) → approval card: *What you are approving*, route (Business Development marked *Kept*) → wait until the card has fully loaded → **Approve** (Ctrl+Enter) → **Done**. Alternative: Teams → Approvals → approve. If the card stays on *Recording your approval…*, close it and open **Review & decide** again. | "The approval comes through Power Automate in Teams." Add: "Or the approver answers right here on the card; it's the same request, and the first answer wins." |
| 5 | Back on 70001 → Overview (refreshes when the card closes); **Approval history** shows the trail | "Approved again, with the new cost recorded as the approval baseline." |
| 5.1 | Opportunity **90001** → **Evidence** tab → *Thresholds & stage gates* → *Approval rules (thresholds are data, not code)*: **Deal below $50M - Financial ADM** (threshold 50,000,000) *fires: 20,000,000 < 50,000,000*; *Discount above guardrail* 20 → Business development *fires: 22%*; *Margin below floor* 35 and *Payment terms over 60 days* → Treasury do not fire (shot 1.4-5.1) | "The thresholds are data: a tool deal below 50 million goes to Financial ADM, a discount above 20 percent adds business development, a margin under 35 percent or terms over 60 days would add more. Each rule shows whether it fired for deal 70001." [S1-5.6-06, S1-5.7-03, S1-5.7-NF1] |
| 5.2 | Same sub-tab → *Deal 70001: route and margin reconciled*: workbook route **Financial ADM (deal below $50M)**; cost at deal analysis 12,100,000 → margin **39.50%** (workbook 0.395); cost at approval and the live margin (after step 5: 12,400,000, 38%) (shot 1.4-5.2) | "The workbook route is Financial ADM, because the deal is under 50 million; business development joins only because the discount is above the guardrail. The margin was 39.5 percent at deal analysis; the cost moved in SAP, so the approval you just saw recorded the new cost and margin." [S1-UC1.1-E10, S1-UC1.1-E11, S1-5.2-03] |

### Reset
`load_seed --only opportunities` restores deal 70001's baseline and clears its prior-run approval snapshot, gate message, generated summary, approval/cost/decision logs (including completed requests), FYI tasks and item-added notes. Full Scenario 1 reset also restores the package-change membership, quote versions, slots and PO state through `gaps`. Reset failures on this deal baseline or 23457/23458 membership are reported, not downgraded to warnings. Old Teams approval cards from a previous run must not be used after reset.

### Troubleshooting
| Symptom | Fix |
|---|---|
| Get Cost leaves the deal Approved | The cost already matches the approval baseline, so there is nothing to reopen. Run the reset. |
| No approval in Teams | Check that the Power Automate flow **Lam Deal Approval** is on and its connections are signed in. |
| No **Submit for approval** / **Review & decide** on the Overview | **Submit for approval** shows only when the deal is Draft, Reopened or Rejected; **Review & decide** only while it is In Approval. Hard refresh (Ctrl+Shift+R). |
| Approval card says *Already answered in Teams* | First answer wins; the card reloads with the current state. |

---

## Scene 1.1g [1.5] – PO intake agent and booking (Order Manager)
> **PDF:** Use case 1.1, p15 · **AI step:** §5.4 AI step · p19 · **Run order:** Run before 1.3a: it holds PO 4500098767

### Before the demo (about 15 minutes)
1. Reset the PO inbox (takes about 10 minutes):
   ```powershell
   cd provision
   python load_seed.py --org https://forge-lam.crm.dynamics.com --only bookings
   ```
   The run should end with `13 records upserted, 0 failures`: 10 POs for this scene, PO 4500098774 (Scene 1.5b), and POs 4500098775 and 4500098776 (Scenario 2, Scenes 2.3a and 2.4a).
2. Open the health URL above and confirm it returns `ok`.
3. In the app, press **Ctrl+Shift+R** (hard refresh; Ctrl+F5 also works) and open **Home → PO Intake Board**. Confirm 13 POs `45000…` sit in the **New** lane (status **Received**). *Classic check:* **Pipeline → Bookings (PO Intake)** (or *Open as list* on the board) shows 13 rows, all **Received**.
4. **Start from Presenter mode** for Scenario 1 if you are not already in it: scene 1.1g opens the PO Intake Board. Also have open (Presenter mode opens 90001 as scene 1.1a; the others by hand):
   - Opportunity **90001**: booked value is empty or reset.
   - Opportunity **VPA-5001**: booked volume 1.
   - **Contracts → Entitlements**: ENT-54645-WAR is in Draft.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **PO Intake Board**: *New* lane, channel filter **All / Email / Portal / EDI**, KPI cards | "Ten POs arrived overnight by email, portal and EDI: one is in Traditional Chinese, one is a duplicate, and some have errors." |
| 1.1 | (Talk only; same board.) The ten batch POs are **5 clean (4500098765, 766, 768, 769, 778)** and **5 exceptions (770 wrong opportunity, 771 duplicate, 772 header-only portal entry, 773 fab code as ship-to, 99120 Traditional Chinese)**. The *New* lane also holds POs for later scenes (767, 774, 775, 776, 779–782); leave them alone (shot 1.5-1x) | "Ten of these arrived overnight: five clean and five with the exceptions from the run sheet. The others belong to later scenes." [S1-5.6-07, S1-5.4-02] |
| 1.2 | Opportunity **90001** → **Evidence** tab → *PO run sheet*: the 10 batch POs, each with its use case, accepted quote version, starting snapshot, format, language, expected outcome, live disposition, the manual-step flag, booked value and SAP order; KPI *Run-sheet expectation 7 / 10 (5 clean + 773 + 99120)* (shot 1.5-1.2). Return to the board | "This is the run sheet behind the batch: each of the ten POs mapped to its use case, the accepted quote version and the starting snapshot, with the format, language, the outcome we expect, and, once the agent runs, its disposition and booked value." [S1-5.4-09, S1-5.4-02, S1-5.6-07, S1-C-09] |
| 2 | Click **PO 4500099120** → drawer: *As received* (language pill), *Purchase order*, *Lines* → Esc. *Classic path:* open the PO → Timeline → PDF | "This is the original customer document. The agent works from the extracted data: header, lines, references." |
| 2.1 | Board → *Open as list* (classic Bookings grid) → select **exactly these 10: 4500098765, 4500098766, 4500098768, 4500098769, 4500098770, 4500098771, 4500098772, 4500098773, 4500098778, 4500099120**. Do **not** select 4500098767 (Scene 1.3a), 4500098774 (Scene 1.5b), 4500098775/776 (Scenario 2) or 4500098779–782 (Scenes 1.4a, 1.2b and 1.5a). Then do step 3's **Run PO Intake Agent** on this selection (this replaces step 3's "all except 774, 775 and 776" selection) | "I'll hand the agent the ten overnight POs in one go." [S1-5.6-07, S1-5.4-02] |
| 3 | Board → *Open as list* (classic Bookings grid) → select **exactly step 2.1's ten PO numbers**, including Scene 1's **4500099120**, then **Run PO Intake Agent** → back to the board. Leave Scene 2's **4500099136** and all other later-scene POs unselected. **Never Run intake agent on N new** here: it runs every Received PO in view and would consume Scene 2's buy-out early. The grid button appears once rows are selected. | "One click sends only the ten overnight POs to the agent. Scene 2's dedicated buy-out waits for its own scene." |
| 4 | Watch the board (it refreshes itself): cards move *New* → *Agent reading* → *Booked* / *Needs you* / *Rejected*. *Booked*: 765, 766, 768, 769, 778, 773, 99120; *Needs you*: 770, 772; *Rejected*: 771 (shot 1.5-4x). The *Touchless rate* KPI also counts earlier bookings, so quote **7 of 10** (the run-sheet KPI in step 1.2). *Classic path:* wait about 30 seconds → refresh the grid | "Seven of the ten booked with no manual steps: the five clean POs plus 773 and 99120, which the agent resolved itself. 770 and 772 wait for a person; 771 is rejected as a duplicate. Every exception is held or rejected with a reason." [S1-5.4-03, S1-5.4-10, S1-5.4-11, S1-5.7-M3, S1-C-11] |
| 4.2 | *Needs you* → **PO 4500098772** → drawer (shot 1.5-8x) | "A header-only portal entry: no lines and no quote reference. It is not booked. The Order Manager is asked to get a complete PO." [S1-5.4-06] |
| 4.3 | *Booked* → **PO 4500099120** → drawer: the agent's findings (translated from zh-TW), the original kept on the PO, and booking rules satisfied (shot 1.5-9x) | "Local-language PO: read in Traditional Chinese and validated in English, with the original wording kept. The customer booking rules are checked on every PO." [S1-5.5-03, S1-UC1.1-E23] |
| 4.4 | MyLam window → sign in as **Raj Patel** (`raj.patel@customer1.example` + passcode) → **New request** → **Submit a PO** → *PO number* `4500099500`, *Amount* `48250`, note "Release for the 2027 spares plan" → leave lines and quote reference empty → **Submit PO** | "Customers can also send a PO through MyLam. Raj submits only the header: PO number and amount, no lines, no quote reference. It goes into the same PO Intake agent as e-mail and EDI." [S1-5.4-06, S4-D-03] |
| 4.5 | MyLam → **My POs**: **4500099500** goes from *Received* to **On hold – action needed**, with the customer-facing reason (about 20 s; reload if needed) | "The agent won't book a header-only PO, so it holds it. Raj sees why in plain language, with no internal codes: resubmit with lines or the Lam quote number." [S1-5.4-06] |
| 4.5a | Optional alternative: **New request** → **Submit a PO** → use a new PO number, enter **Quote ID** (the Lam quote version, e.g. `400129_v1`), and optionally **Upload document** before **Submit PO**. PDF, Word, Excel and text documents are supported, one file up to 4 MB; **Remove** clears the selection. | "The customer can reference a quote and attach the PO. The Quote ID is passed to the same intake validation, and the document is saved on the booking before validation starts. PDFs can be read by the PO Intake Agent; other documents are retained for review. Leave both optional inputs empty to demonstrate the header-only hold above." |
| 4.6 | D365 → **Pipeline → Bookings (PO Intake)** → **PO 4500099500** → **Story** tab: *Held: Header-only PO (no lines, no quote reference)*, *PO received: Portal · $48,250* | "On our side it's the same held booking from the same agent, with channel Portal: one intake path for every channel, and the Order Manager has the task to get a complete PO." [S1-5.4-06] |
| 5 | *Booked* lane → **PO 4500098765** → drawer *What the agent checked* (confidence, findings) → **Open booking** (**BK-23456-01**) → **Story** tab (each agent finding as a check) | Walk through the checks: customer, quote version match, credits netting (10M → 9.85M booked), roll-up, warranty, linked SAP SO. |
| 6 | Same booking → Details → Integration Log | "Every system call is logged: request, response, retries." |
| 7 | *Needs you* lane → **PO 4500098770** (Held) → drawer findings → **Open booking** → Timeline task. Then Command Center → *Waiting for you* shows the held POs (each opens the board), and the agent's decision card says *Awaiting you · Decided on the PO board*. | "Wrong opportunity reference. The agent didn't guess: it routed a task to the Sales Rep who owns it." Add: "That's the human-in-the-loop rule everywhere in this demo: touchless decisions are marked Touchless; anything else waits for a person, who accepts, modifies or rejects it, and that choice and its reason are recorded on the agent action." |
| 8 | *Rejected* lane → **PO 4500098771** → drawer | "Duplicate of 765, same requisition, caught before receipt confirmation." |
| 9 | *Booked* lane → **PO 4500098773** → drawer → **Open booking** (**BK-23460-01**) | "The PO gave a fab code instead of a ship-to. The agent mapped it and left a resolved task for the audit trail." |
| 10 | Opportunity **90001** → **Overview** → refresh (*Booked* stat); read the live roll-up and its contributing bookings | "Booked value rolls up the hierarchy with no double count. This RFQ contributes the tool, 9.85M after credits, plus the 10M services contract. The other contributing bookings include the Reliant, VPA release and Scene 1 evaluation buy-out BK-23462-02. Scenario 2's separate buy-out adds another 9.9M only when it runs." Do not add deal values again or assert a fixed cross-scenario total. [S1-UC1.2-08] |
| 10.1 | Same Overview → **Booked roll-up** (shot 1.5-10.1): 90001 children now carry booked values; *Booked on 90001* **$45.8M**, *Stored on the strategic opportunity* **in step**; deals 70001 / 70003 *not rolled up* | "This is the view we opened in Scene 1.1b, when everything was zero. The batch we just ran filled it in: each PO booked once, against its own transaction, and rolled up to the strategic opportunity. The deals stay out of the total so nothing counts twice." [S1-UC1.2-08, S2-M-09] |
| 11 | **Entitlements** → ENT-54645-WAR | "Warranty generated from the booking, not keyed. It's Waiting because coverage starts at install, 2027-01-05." |
| 12 | **Pipeline → Orders** | "Sales orders were created from the bookings, with the customer PO on each." |
| 12.1 | Account **Customer 1 APAC Ltd.** → **Overview** | "Account 360: open pipeline, what's booked and how many POs went to SAP, the installed base and open service." [S1-UC1.1-19, S1-UC1.1-21] |
| 12.3 | Opportunity **90001** → **Evidence** tab → *Orders & measures*: SAP sales order **1020045678** with *Quote* **400123_v3** and *Opportunity* 23456, buyer, ship-to, *Booked terms applied* **Yes**, released 2027-01-21; *Sale details* carried from the quote line (configuration, list and final price, override, credits, NSR-3101, slot, ship-to, terms, warranty) and entitlements **ENT-54645-WAR** and **ENT-456743-SPARES** (shot 1.5-12.3) | "The tool's sales order carries the details of the sale and the entitlements that apply, and it keeps its link to the quote and the opportunity. The SAP number came back on the booking and the order." [S1-5.1-03, S1-UC1.1-17, S1-UC1.2-11, S1-5.7-07, S1-UC1.2-18] |
| 12.4 | Same sub-tab → *Fields re-keyed booking → order* = **0** and the elapsed time from booking to booked terms applied and service documents requested, per booking (the shot shows example BK-23463-01), labelled *computed from demo data* (shot 1.5-12.4) | "Two measures, computed from the demo records: fields re-keyed between booking and order, which is zero, and the time from booking until the terms are on the sales order and the service documents are requested." [S1-5.7-M1, S1-5.7-M4, S1-5.1-02, S1-5.7-02] |
| 13 | (Optional) Command Center → *While you were away* → *Agent actions*, or **Integration & AI → Agent Actions** | "Every agent decision is recorded with its confidence and whether a human was needed." |
| 14 | **(AI: PO Intake agent)** Agent Actions → *PO Intake: PO 4500098765 -> Booked* → then *PO Intake: PO 4500098770 -> Held*: **AI Path = AI**, model, latency (2–6 s), prompt version, input (PO, channel, PDF) | "The model reads the PO from the attached PDF, in whatever layout the customer uses. Code then checks PO number, quantity × price and line totals, and the booking rules decide Booked, Held or Rejected. Same outcomes as the rules, logged per PO." |

### Expected outcome
| PO | Status | Booking | Notes |
|---|---|---|---|
| 4500098765 | Released | BK-23456-01 | 9.85M; SAP SO 1020045678; ENT-54645-WAR → Waiting |
| 4500098766 | Released | BK-12345-01 | 10M spares contract; new SO |
| 4500098767 | Held | – | Customer 4 is a Prospect in MDM; released by activation in Scene 1.3a |
| 4500098768 | Released | BK-67891-01 | 250K, portal PO, FAB-10 |
| 4500098769 | Released | BK-VPA-5001-02 | VPA volume 1 → 2 |
| 4500098770 | Held | – | Wrong opportunity → Sales Rep task |
| 4500098771 | Rejected | – | Duplicate of 765 |
| 4500098772 | Held | – | Header-only → Order Manager task |
| 4500098773 | Released | BK-23460-01 | Fab code mapped to 300145 |
| 4500099120 | Released | BK-23462-02 | 9.9M Chinese buy-out PO; historical zero-value PO 4500099130 / BK-23462-01 retained |
| 4500098774 | Received | – | Not run here; used in Scene 1.5b |
| 4500098775 / 4500098776 | Received | – | Not run here; used in Scenes 2.3a and 2.4a |

Opportunity 90001 shows the live sum of contributing bookings (no fixed cross-scenario total); VPA-5001 booked volume = 2. Scene 1 retains FID 23462, EV-23462, historical PO 4500099130 / BK-23462-01 and buy-out PO 4500099120 / BK-23462-02.

### If asked "is the AI reading the PDF?"
Yes. The PO Intake Agent sends the PDF attached to each booking to a GPT model (gpt-5.4-mini in Azure AI Foundry) and gets structured PO fields back. Code checks then validate the read; if it fails them (for example a blank customer), the agent falls back to the stored extract. Open **Agent Actions** on any *PO Intake* row: **Path** shows AI or Rules, with the model, latency and prompt version. The validation, booking, routing and write-back after the read are rules against D365, on purpose. The PDFs are synthetic demo POs.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Run PO Intake Agent** button | In the grid it only shows once a row's **checkbox** is ticked (clicking the row or its name only focuses it). If it still doesn't show, press Ctrl+F5 (cached command bar) and run `python provision\check_pointake.py --org … --fix`. On the form it only shows for Received or Held bookings. Otherwise do the *Demo-day browser prep* (clear site data or InPrivate). |
| Rows stay *Validating* | Open **Integration & AI → Integration Log**. *Sent* for more than a minute means the service is cold or down: check the health URL and wait 30 seconds. *Failed* means opening the row and reading the business state. |
| Partial results / need to start over | Re-run the reset command (step 1 of *Before the demo*). |
| Order total shows $0 | A product is missing its price list item: `python load_seed.py --org … --only products`. |
| Board's **Run intake agent on N new** ran PO 774/775/776 too | It runs every Received PO in the current view. Reset the bookings (step 1) and use the classic grid selection for the batch. |
| Board does not move after a run from the grid | It polls every 20 seconds (every 3 while POs are validating). Wait, or hard refresh (Ctrl+Shift+R). |

---

## Use case 1.2 – System plus services on the same deal (p17)
> **Lam asks:** Recommended services attached to the configured tool, each service line linked to the tool it covers, quoted and ordered on the same transaction.
> **Scenes:** 1.2a, 1.2b

## Scene 1.2a [1.9] – One quote for tools and services; services transaction; no direct account creation (Sales Rep)
> **PDF:** Use case 1.2, p17

### Before the demo
s1a reset. Quote **400161_v1** (on FID 23456, under 90001) has 3 lines (tool + 2 recommended services). Strategic **90006** remains the Tool B pursuit. Dedicated strategic **90008** starts at Tools with no 23459.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Quote **400161_v1** → **Services** in the Quote Studio process bar | "The quote shows the tool and recommended services on separate transaction opportunities. Remove only the uptime service if you want to demonstrate required reasons." [S1-UC1.2-01, S1-UC1.2-03, S1-UC1.2-04, S1-UC1.2-05, S1-UC1.2-09] |
| 2 | Line 3 → **Remove…** → **Remove line** with an empty reason | "A recommended service can't be dropped silently. A reason is required." [S1-UC1.2-04] |
| 3 | Type a reason (e.g. *Customer self-maintains*) → **Remove line** | "Removed. The reason is recorded on the quote." [S1-UC1.2-04] |
| 4 | Opportunity **90008** → **Add recommended services** | "This is a dedicated Tools-and-Services opportunity, separate from Tool B's first-of-kind pursuit." [S1-UC1.2-E01] |
| 5 | **Reclassify to Tools and Services**, then **Add recommended services** | "The dedicated opportunity is reclassified and CID 23459 is created, linked to FID 23477 and not used by 90006 or 90001." [S1-UC1.2-E02, S1-UC1.2-E03, S1-UC1.2-E04] |
| 6 | **Customers → Accounts → + New** | "Reps can't create customers directly. The dialog says to create customers through MDM, and the form shows a warning." [S1-UC1.3-E01, S1-UC1.3-03] |
| 7 | **Raise New Customer Request** | "That opens the new customer request. MDM runs the duplicate and sanctions checks; that's Scene 1.3a." [S1-UC1.3-E01] |
| 7.1 | Opportunity **90001** → **Evidence** tab → *Contract prices & Icertis*: services quote **400124_v2** / CID 12345 / contract **456743** (service order 23456): parts 716-23455-021 $2,000 × 1,000 (consignment) and 831-87374-086 $96,000 × 10; covered tools 21345, 23435, 64567; 98% within 3 days; 10,000,000 (shot 1.9-7.1) | "The services line is priced from the contract: the parts at contract prices on the tools it covers, one quote and one deal for the package." [S1-5.6-05, S1-UC1.2-06, S1-UC1.2-13] |
| 7.2 | Same sub-tab → *Icertis calls for this quote*: **ContractAssembly** for 400124_v2 with *termsCheck* **Standard** (simulated endpoint) (shot 1.9-7.2) | "Icertis assembles the contract from the quote and checks the terms: standard, so no legal approval is needed." [S1-5.6-08, S1-C-06] |

### Expected outcome
400161_v1 has 2 active lines and a note *Service line removed*. 90008 = Tools and Services. 23459 exists under 90008 and covers 23477.

### Reset
s1a reset (restores line 3, deletes the note and 23459, and sets 90008 and 90006 back to Tools).

---

## Scene 1.2b [1.11] – One PO, two tools and a service: line readiness, early release, service documents (Order Manager)
> **PDF:** Use case 1.2, p17

### Before the demo
s1b reset. Cockpit → **Multi-line PO**. PO **4500098779** (Received): line 10 Kiyo GX (FID 23485), line 20 Flex HX (FID 23486), line 30 Fleet Matching service (CID 12386). Header credit 40,000 (25,000 system credit + 15,000 spares credit).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **Multi-line PO** tab: PO 779 header and lines, not split yet (shot 1.11-1) | "One purchase order covers both tools and the service." [S1-UC1.2-10, S1-UC1.1-E14] |
| 2 | **Run PO intake** → lines **-10**, **-20**, **-30**. Line 10 **Booked 9,925,000**, with the credit math *10,000,000 − (100,000 granted − 25,000 used) = 9,925,000*. Line 20 **Held**: price 11,250,000 vs quote 11,000,000. Line 30 (service) released to **service contract SC-12386**, **SAP service order 8020306** and **project CP-SC-12386**, all on reference 400243_v1, with no sales-order validation. Spares credit 15,000 recorded as a difference (task) (shot 1.11-2) | "Each line is checked on its own. One line has a price issue; the other tool is still ready. Granted credit and credit used are shown separately and allocated to the tool. The spares credit isn't on any quote, so it's recorded as a difference. Service lines skip sales-order validation and create the service order, service contract and customer project on the same reference." [S1-UC1.1-E14, S1-UC1.1-E18, S1-UC1.1-E19, S1-UC1.2-10, S1-UC1.2-12, S1-UC1.2-13, S1-UC1.2-14, S1-UC1.2-15, S1-5.1-03, S1-5.6-08, S1-5.7-07] |
| 2.1 | Scroll to **Entitlements generated at booking (no manual setup)** (refresh after about 30 s): **ENT-54690-WAR** Warranty on tool 54690 (FID 23485), source quote line *Kiyo GX, L6, 6 PMs* (400241_v1 line 1), coverage **24 months**, *on-site response 48 hours; spares parts 98% within 3 days*; term map: catalog 12-month warranty → coverage, quote line → source, **approved contract exception (Deal Desk, 2027-01-08) 12 → 24 months**. **ENT-SC-12386-54690** Service on the same tool, source quote line *Fleet Matching* (400243_v1), 12 months, from contract SC-12386 (shot 1.11-2.1) | "Booking also creates the entitlements, with nothing set up by hand. The warranty comes from the offering catalog, the accepted quote line and the approved contract exception, which extends it to 24 months. The service entitlement comes from the sold service line. Both are linked to the tool and the quote line, and each sold term shows where it went." [S1-UC1.2-16, S1-UC1.2-17, S1-UC1.2-18, S1-UC1.2-19, S1-5.7-08] |
| 3 | **Release line 10 early** → enter reason → line 10 *Released early*, with the reason recorded (shot 1.11-3) | "Releasing the unaffected line early is an exception, so it needs a documented reason." [S1-UC1.1-E16] |
| 4 | **Buyer confirms line 20 at 11,000,000** → line 20 Booked (shot 1.11-4) | "The buyer corrects the price, and line 20 is ready." [S1-UC1.1-E14] |
| 5 | **Release PO packet** → all lines Released; the packet is approved once (shot 1.11-5) | "The whole booking packet is approved once, not line by line." [S1-UC1.1-E15, S1-5.7-04] |
| 5.1 | **Booking rules & FX** tab: Customer 1's governed booking-rule versions: **Payment terms 2026 Net 45** (2026-01-01 to 2026-12-31, *Superseded*), **Payment terms 2027 Net 30** (from 2027-01-01, *Approved*, Finance – credit control), **2027-H2 Net 45 for tools above USD 10M** (from 2027-07-01, *In approval*), Incoterms EXW, Warranty terms, Documents required 2027. PO **4500098782** is *Received*: **TWD 315,070,000**, supplied rate **32.15 TWD per USD** (rate agreed in the quote) (shot 1.11-5.1). The same versions are on the account form, tab **Booking rules** | "Booking rules are governed data on the customer, with versions, effective dates and an approver. A new version never overwrites the old one. This next PO is in Taiwan dollars." [S1-UC1.1-E22] |
| 5.2 | **Run PO intake** (PO 4500098782) → **BK-23487-01** Booked/Released **USD 9,800,000**, SAP order; *Stored on the booking: TWD 315,070,000 at 32.15*. Findings: *[FX] PO in TWD … converted at the supplied exchange rate 32.15 … = USD 9,800,000*; *Customer booking rules in force on the PO date 2027-01-20 … Payment terms Net 30 (C1 Payment terms 2027 …) - PO matches*; *Other booking-rule versions not applied: Net 45 (Superseded, expired); Net 45 for tools above USD 10M (In approval, not yet in force)* (shot 1.11-5.2) | "The PO is converted at the exchange rate agreed in the quote and booked in the quote currency, and the original currency, rate and amount stay on the booking. The agent applies the rule versions in force on the PO date: Net 30, not last year's Net 45, and not the proposal that isn't approved yet." [S1-UC1.1-E21, S1-UC1.1-E22] |

### Expected outcome
779-10 and 779-20 are Released and 779-30 is on the service path. SC-12386, SAP SO 8020306 and CP-SC-12386 are linked to 400243_v1. ENT-54690-WAR (24 months, approved exception) and ENT-SC-12386-54690 are Active on tool 54690, each linked to its quote line. BK-23487-01 is booked at USD 9,800,000 from the TWD 315,070,000 PO, with the 2027 Net 30 rule applied.

---

## Use case 1.3 – New account (p17)
> **Lam asks:** A customer Lam has never sold to: new customer request from CRM, MDM duplicate and sanctions review, configurable customer statuses and what each status allows.
> **Scenes:** 1.3a

## Scene 1.3a [1.6a] – New customer through MDM: duplicate block, prospect, activation releases the held PO (Master Data / Order Manager)
> **PDF:** Use case 1.3, p17 · **Run order:** Run after 1.1g

**What it proves:** new customers are mastered in Informatica MDM (simulated), not keyed in D365. Duplicates are caught on name *and* alias, and denied-party screening runs before a prospect exists. Customer status rules decide what's allowed: **Prospect = quote yes, book no**. Activation in MDM creates the SAP sold-to and automatically re-runs the PO that was held for that customer.

**Customer Master page:** `lam_/html/customermaster.html` is a standalone, read-only web resource; no opportunity record
or URL parameters are required. Add it as **Customer Master (MDM)** under **Sales → Customers** in the app designer,
then save and publish the app. This entry is also in `provision/provision_app.py` for rebuilds; the normal web-resource
deployment does not change an existing app's sitemap. The opportunity's **Evidence → Customer master (MDM)** tab reuses
the same renderer. Both show the same scenario requests, accounts, partner functions and onboarding notifications.
On the standalone page, use **Refresh** after an MDM action to re-read the results.

### Before the demo
- Run Scene 1.1g first (or at least run the PO Intake Agent on **PO 4500098767**) so the PO is **Held**: *"Customer Customer 4 Foundry is Prospect; booking not allowed until MDM activates the customer."*
- Tabs to open: Presenter mode → Scenario 1 → scene 1.3a opens lead **NCR-2002** (Cust-1 APAC Co., the duplicate). Also open lead **NCR-2003** (Customer 4 Foundry, for activation) from **Customers → Leads** (view *All Leads*), and the **PO Intake Board** (PO **4500098767** in *Needs you*). Command Center → *Waiting for you* also lists the open MDM requests.
- The MDM fields and the Integration Log are on the lead's **New Customer Request (MDM)** tab. Leads open on a **Story** tab (Request → Duplicate check → Sanctions → Prospect created → Active customer) with the next MDM command as a button; the commands also stay on the ribbon.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Lead **NCR-2002** (*Cust-1 APAC Co.*, alias *Customer 1 APAC Ltd.*) → **Submit to MDM** | "A rep requests a new customer. The name looks new, but MDM checks aliases too." |
| 2 | Watch the form banner (about 5 s) | "Blocked: the alias matches golden record 100245, Customer 1 APAC Ltd. No duplicate was created; the request is Rejected and *Duplicate Of* points the steward to the existing customer." |
| 2.1 | NCR-2002 → **New Customer Request (MDM)** tab | "The duplicate is linked, so Duplicate Of = Customer 1 APAC Ltd. You can also see who the request is waiting on." [S1-UC1.3-E04] |
| 3 | (Live, optional) **+ New** lead: Company *Customer 5 Memory*, Last Name *Requestor*, Country *Japan*, Request ID *NCR-2099* → Save → **Submit to MDM** | "A genuinely new company: no duplicate, sanctions clear, so MDM creates a Prospect and D365 gets the account automatically." Open *Customer (Prospect / Active)* to show the new Prospect account. |
| 4 | Lead **NCR-2003** (*Customer 4 Foundry*, Prospect Created) → **Customer (Prospect / Active)** link | "Customer 4 is a Prospect. We already quoted them, 400130_v1 at 9.8M, because Prospects may be quoted. But their PO arrived and…" |
| 4.1 | NCR-2003 → **New Customer Request (MDM)** tab | "Prospect Created. The current approver is the master data steward in MDM." [S1-UC1.3-06] |
| 4.11 | Same tab (**New Customer Request (MDM)**): *Duplicate Check* **No duplicate found**, *Sanctions and Embargo Check* **Clear**; then the lead's **Story** tab → sanctions chapter ✓ | "Before MDM creates a prospect, the request is screened against the sanctions and embargo lists. The result is a field on the request: Clear, with the time it was checked." [S1-UC1.3-03] |
| 4.12 | Opportunity **90001** → **Evidence** tab → *Customer master (MDM)*: requests **NCR-2001** (Customer 1, Prospect Created → 100245), **NCR-2002** (*Potential duplicate of 100245*, pointed to the existing account, request and checks kept), **NCR-2003** Customer 4 Foundry (Singapore, sanctions Clear → 100260); *Minimum information for a prospect*: request ID, legal name, aliases, country, city, request type, requesting rep; strategic **90004** for Customer 4 (FIDs 23470, 23471) (shot 1.6a-4.12) | "A new customer request needs only the minimum: legal name and aliases, country, city, request type and the requesting rep. A duplicate is rejected and the rep is pointed to the existing account, with the request and its evidence kept. Customer 4 is genuinely new: its strategic opportunity and transactions are already open while it's a prospect." [S1-UC1.3-01, S1-UC1.3-04, S1-UC1.3-E03, S1-UC1.3-E04, S1-5.2-02, S1-5.6-02] |
| 4.13 | Same sub-tab → *Partner functions mastered in Informatica MDM*: Customer 1 sold-to 290 and ship-tos 300145, 300146, 489; Customer 4 ship-to **C4-FAB-S1**; *Sales rep notified when onboarding completes*: **No notification yet** (shot 1.6a-4.13) | "Ship-to and the other partner functions come from Informatica MDM, not typed by the rep. The rep notification is empty until MDM activates the customer." [S1-UC1.3-07, S1-UC1.3-E10] |
| 4.2 | Opportunity **23470** → Overview → **Release quote 400162** | "The rep can quote a prospect, but sending the quote to the customer depends on the customer's status." [S1-UC1.3-E05] |
| 4.3 | **Release to customer** | "Held: Customer 4 is a Prospect, so the release waits until MDM activates the customer." [S1-UC1.3-E05] |
| 4.4 | **Customer status rules** | "The rules are configurable: by customer status, whether you can release a quote and whether you can book." [S1-UC1.3-10] |
| 4.5 | Open quote **400162_v1** | "The hold shows on the quote form too." [S1-UC1.3-E05] |
| 5 | **PO Intake Board** → *Needs you* → **PO 4500098767** → drawer *What the agent checked*. *Classic path:* PO 4500098767 → *Hold Reason* / *Agent Findings* / *Customer Request* | "…the agent held it: Prospect customers can't be booked. It linked the PO to the new customer request so nothing gets lost." |
| 6 | Back to **NCR-2003** → **Activate Customer (MDM)** | "The steward finishes onboarding. MDM activates the golden record and distributes it to SAP, which creates the sold-to." |
| 7 | Banner: *"Customer 4 Foundry (100260) is Active; SAP sold-to 709. Released 1 held PO(s) to the PO Intake Agent: 4500098767."* | "And no one has to remember the held PO: activation re-queued it." |
| 7.1 | NCR-2003 → **New Customer Request (MDM)** tab | "The request is Active, and the Informatica call is logged on the right." [S1-UC1.3-E06, S1-C-08] |
| 7.2 | Opportunity **23470** → Overview → **Release quote 400162** | "Customer Active, rule Allowed, and the held quote went out by itself when MDM activated the customer. A note on the quote says when." [S1-UC1.3-E06, S1-UC1.3-08] |
| 7.3 | Open quote **400162_v1** | "The hold banner is gone." [S1-UC1.3-E06] |
| 7.4 | Account **Customer 4 Foundry** (100260) | "The account is Active, with SAP sold-to 709. The rep also gets a task saying onboarding is complete." [S1-UC1.3-09] |
| 7.5 | Opportunity **90001** → **Evidence** tab → *Customer master (MDM)* → *Sales rep notified when onboarding completes*: the task to the requesting rep that onboarding is complete (shot 1.6a-7.5; taken on a rehearsal customer, the live run shows Customer 4 Foundry) | "And here's the rep's notification: a task that onboarding is complete, created by the activation." [S1-UC1.3-08] |
| 8 | **PO Intake Board** → PO 4500098767 moves to *Booked* (about 15 s) → drawer. *Classic path:* PO 4500098767 → refresh after ~15 s | "Booked touchless and released: quote 400130_v1 matched, ship-to C4-FAB-S1, SAP sales order created. Confidence 0.99." |

### Expected outcome
| Record | Before | After |
|---|---|---|
| NCR-2002 | Duplicate Check | Rejected; Duplicate Of = Customer 1 APAC Ltd. (100245) |
| NCR-2099 (live) | – | Prospect Created; new Prospect account with an MDM ID |
| NCR-2003 | Prospect Created | Active |
| Customer 4 Foundry (100260) | Prospect, no sold-to | Active, SAP sold-to 709 |
| PO 4500098767 | Held | Released with an SAP sales order; FID 23470 booked 9.8M |

### Reset
The request reset also removes previous **CustomerRequest / ActivateCustomer** integration results for the seeded leads,
so Story does not show a previous run's **Blocked by MDM** banner after the request fields have been restored.
NCR-2002 intentionally starts at **Duplicate Check**, with the potential duplicate linked; press **Submit to MDM** to
demonstrate the actual rejection. NCR-2003 starts at **Prospect Created**, with Customer 4 still Prospect and no SAP sold-to.

```powershell
python load_seed.py --org https://forge-lam.crm.dynamics.com --only accounts,leads   # Customer 4 back to Prospect; NCR-2002/2003 restored; live requests and their prospect accounts deleted
python load_seed.py --org https://forge-lam.crm.dynamics.com --only bookings         # PO 4500098767 back to Received
```

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Submit to MDM** / **Activate Customer (MDM)** button | Hard refresh (Ctrl+Shift+R, or Ctrl+F5). Submit shows only for Submitted / Duplicate Check / Sanctions Check; Activate only for Prospect Created. |
| Activation says *"submit it to MDM first"* | The request has no prospect account yet: run **Submit to MDM** first. |
| PO 767 is still Held after activation | Open its Integration Log. If it was not Held before activation (e.g. Received), activation has nothing to release: run the PO Intake Agent on it. |
| A live request name containing *Orion* goes to *Sanctions Check* | By design: denied-party screening potential match routed to Trade Compliance (alternate beat). |

---

## Use case 1.4 – Deal changes in flight (p18)
> **Lam asks:** From the approved deal: package and configuration changes, book the revised package, then change it after booking; an opportunity added after approval.
> **Scenes:** 1.4a, 1.4b, 1.4c

## Scene 1.4a [1.10] – Approved deal changes: package, configuration, booking and change orders (BD / Financial ADM / Order Manager)
> **PDF:** Use case 1.4, p18

### Before the demo
Presenter → 1.4a opens account **Customer 1 APAC Ltd.** on the **Deals & Packages** tab (the hierarchy is Account > Package > Deal > transaction). Deal **70001** is Approved and sits in package **PKG-1001** with deal 70012. FID **23457** sits on strategic **90002** (Customer 1 Fab 2) with quote 400231_v1. Deal **70012** (Draft) holds FID 23458. Continue from Scene 1.1f on the **same deal**; no reset or separate working deal is needed between scenes. Adding a new transaction expands the approved scope and requires the configured deal-value approver (**Financial ADM**), even if margin improves; moving an existing transaction keeps the usual numeric guardrails.

The deck's 39.25% → 39.17% margin and 12.15M → 18.128M cost are the direct-from-seed example. After completing 1.1f, read the live preview instead: margin **38.00% → 38.33%**, cost **12.4M → 18.378M**. Both paths require **Financial ADM** for the new scope, retain Business Development's unchanged discount approval, and keep the same clicks and story.

Every action opens a dialog that previews the effect (value, margin, who re-approves, forecast) and saves nothing until **Confirm**. Approvals appear in the *Approvals waiting* strip as **Approve as <role>** buttons. The old Order cockpit (`gap_s1b_cockpit`) still works as a hidden fallback with the same back end.

Submitting again while Financial ADM is pending must keep the deal In Approval and reuse the current approval card. A changed scope or changed approval inputs requires a fresh card; responses to superseded cards cannot approve the changed deal. An existing transaction move is still eligible for auto-approval after the outstanding approval is genuinely completed.

**Quote & slot** is available on both the account and deal views. It remembers the transaction just added (moving 23458 does not replace that selection); verify **23457** before confirming the RF kit. The dialog stays open after configuration and document generation, retains the selected transaction and customer document, and refreshes the read-only quote/slot check every five seconds. Close it when returning to **PO to booking** or **Change order** on the account view.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **Deals & Packages** tab → **Hierarchy**: PKG-1001 > deal 70001 (Approved, value, margin, gate status) and deal 70012 (Draft) > transactions (shot 1.10-1) | "This is the snapshot of an approved deal with its quote, slot and order records. Now the package changes after approval." [S1-5.2-03, S1-UC1.4-02] |
| 2 | **Add item to deal** → item **23457**, deal **70001** → preview shows value 20.0M → 29.8M and the current cost/margin, re-approval: **Financial ADM** only for **Deal scope (new transaction)** → **Confirm** → *Approvals waiting*: Financial ADM (shot 1.10-2) | "A transaction from a second strategic opportunity, Fab 2, joins the approved deal. Its terms are inherited with no re-entry. It's validated against the approved deal; because the value is outside the approved scope, only the affected approver, Financial ADM, is asked to re-approve." [S1-UC1.4-E01, S1-UC1.4-E03, S1-UC1.4-E04, S1-UC1.1-E12, S1-5.6-03] |
| 2.1 | Scroll to **Cost change FYI · sent before the re-approval decision**: two tasks on deal 70001, **FYI Business Development** and **FYI Finance (Financial ADM)**, each with SAP S/4 standard cost 12,150,000 → 18,128,000 (delta +5,978,000), deal value 20,000,000 → 29,800,000 and margin 39.25% → 39.17%, sent before Financial ADM decides (shot 1.10-2.1) | "Business Development isn't asked to re-approve, but both BD and Finance get the cost difference before the decision is taken, so nobody is surprised." [S1-UC1.1-E11] |
| 3 | *Approvals waiting* strip → **Approve as Financial ADM** → deal 70001 Approved again at 29.8M (shot 1.10-3) | "Approved alongside the other transactions. The trail is on the deal." [S1-UC1.4-E04, S1-UC1.1-E12] |
| 4 | **Move item** → item **23458** (from 70012), to deal **70001** → preview: 70001 29.8M → 40.8M, 70012 → 0, margin 39.17% → 40.74%, *within guardrails: auto re-approved* → **Confirm** → status *Auto re-approved … within guardrails*; nothing is counted twice (shot 1.10-4). The result line says "joined deal 70001"; that's expected | "Another opportunity moves from a different package. The value moves with it, nothing is duplicated, and because it stays within the guardrails no person has to approve it." [S1-UC1.4-E02, S1-UC1.4-E14] |
| 5 | **Quote & slot** → item **23457** → **Configuration change** (+RF kit, UPG-KGX-RF2 +420,000) → **Confirm** → **400231_v2** Primary at 10,220,000. Keep the dialog open: the **Quote & slot** check refreshes automatically to show **CTL-610047** customer requested **2027-10-30**, Kinaxis committed **2027-11-13**, *Late: after the requested date* (the deal row also shows a **Late slot** pill). The status shows auto re-approval within guardrails (shots 1.10-5a, 1.10-5b) | "The customer changes the configuration after the slot request. The new primary version re-submits the slot, and Kinaxis comes back two weeks later than the customer asked. That late date is flagged as an exception for the rep, and the revised price is re-checked against the approved deal." [S1-UC1.4-02, S1-UC1.4-E07, S1-UC1.4-E08, S1-UC1.4-E04] |
| 6 | **Quote & slot** → **Customer quote** → **Confirm** → the generated customer quote (shot 1.10-6) | "The customer quote shows price and terms. The committed ship date, cost and margin stay internal." [S1-UC1.4-E09] |
| 7 | **PO to booking** → PO **4500098780** → preview checks the PO against the primary quote → **Confirm** (runs the PO Intake agent) → *Customer POs and bookings*: **BK-23457-01** Booked 10,220,000, SAP 8509075. Story: *[HANDLED] PO references 400231_v1 … validated against 400231_v2 (no manual lookup)*; roll-up 23457 → 90002 → deal 70001; order acknowledgement emailed (shot 1.10-7) | "The customer's PO quotes the old version. The agent sees the package changed and books against the current primary version with no manual lookup. Booked value is credited once to the transaction, its strategic opportunity 90002 and the deal, and the buyer gets an acknowledgement." [S1-UC1.4-03, S1-UC1.4-E10, S1-UC1.4-E13, S1-UC1.1-E13, S1-5.7-05, S1-5.7-04] |
| 8 | **Wait about 20 s** after step 7 (the SAP order callback must land so BK-23457-01 reads Booked/Released), then **Refresh** → **Change order** → Booked PO **4500098780** → explicitly choose Price impact **No price impact** → **Confirm no-price-impact change** → Story: *[CHANGE] configuration changed after booking … order validation reopened against 400231_v3 … price and terms unchanged: booking stands; SAP sales order updated; customer not re-notified* (shot 1.10-8) | "A change after booking reopens order validation. Price and terms didn't move, so the booking stands and the customer isn't bothered." [S1-UC1.4-04, S1-UC1.4-E11, S1-UC1.4-E12] |
| 9 | Reopen **Change order** → PO 4500098780 → explicitly choose Price impact **Price change**, then part **UPG-KGX-LINER** and amount **60,000**. Before confirming, verify total **10,220,000 → 10,280,000**, booking **Held until customer PO change**, and **Customer notification: Revised order confirmation**. Click **Confirm price change (60,000)** → BK-23457-01 **Held**: *Change order 400231_v4: price +60,000; awaiting customer PO change*; Story: *revised order confirmation sent to the buyer* (shots 1.10-9a, 1.10-9b) | "This time the price changes by 60,000, so the customer is notified again and the booking is held until they confirm the PO change. The dialog no longer defaults silently to no price impact; the two steps are separate changes." [S1-UC1.4-04, S1-UC1.4-E11, S1-UC1.4-E12] |

### Expected outcome
Deal 70001 is Approved with 23457 and 23458, and two FYI tasks (BD, Finance) carry the cost delta. 400231_v4 is Primary. CTL-610047 is committed 2027-11-13 (late). BK-23457-01 is Held for the price change.

The revised confirmation is recorded as Sent on the booking Timeline using the demo email action; it does not deliver external email. A failure to record the notification fails the change-order action visibly and leaves the booking Held, without claiming the customer was notified. Change orders reject ambiguous price inputs and, from the dialog, a booked quote that changed after preview.

### Reset
The full demo reset includes s1b. To reset **only this scene**, first obtain shared-instance approval and confirm nobody is using its records:

```powershell
python provision\reset_s1_package.py --org https://forge-lam.crm.dynamics.com
python provision\reset_s1_package.py --org https://forge-lam.crm.dynamics.com --apply
```

The first command is read-only. The second restores 70001 Approved at 20M, unlinks 23457, returns 23458 to 70012, restores 400231_v1/CTL-610047 and PO 4500098780 to Received, and verifies the result. It preserves PO 4500098778 and its booking, the 400123 quote family and earlier-scene transaction 23456; existing booked values roll back into the appropriate deal rather than being erased. It does not approve or book anything.

### Troubleshooting
| Symptom | Fix |
|---|---|
| Change order says *not booked yet* | The SAP callback from step 7 hasn't landed. Wait 20 s, **Refresh**, retry. |
| Change order says *PO … is held: …* | A price change order already ran. Run them in order (no price impact first, then price change), or reset. |
| Order is reversed (v3 = price, v4 = no price) | The steps were run out of order in a rehearsal. Reset before the demo. |
| Fallback | Presenter → Command Center → the old Order cockpit (`gap_s1b_cockpit`) runs the same steps with fixed buttons. |

---

## Scene 1.4a+ (optional) – Deal desk: build a deal from the strategic, Order cockpit, send the deal package (BD / Financial ADM)
> **PDF:** Use case 1.1 / 1.4 (deal packaging). Live and data-driven: works on any Strategic opportunity, not only the scripted 70001 path. The **Deals & Packages** account tab in 1.4a is the main path; this deal desk is optional.

### Before the demo
Run the s1b reset (it removes deals 70013+ that the deal desk created and unlinks their transactions). Open strategic **90004** (Customer 4 Singapore) → **Overview** tab. FID **23471** (9.8M, quote 400235_v1, 21.6% discount) is not in a deal; FID 23470 is also listed but belongs to scene 1.3.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **Create deal** on the 90004 Overview → dialog lists the strategic's open transactional opportunities with value, primary quote, max discount and current deal; unassigned ones are pre-ticked | "From the strategic opportunity, the rep picks which transactions go into this deal. Anything already in another deal is flagged and would move, never be counted twice." |
| 2 | **Untick 23470** (it's used in scene 1.3), keep **23471** ticked, Payment terms **Net 60**, leave max discount blank, keep *Submit for approval once the SAP S/4 cost is in* ticked → **Create deal** | "The Deal Desk Agent validates each transaction, creates the deal, the transactions inherit its terms, and SAP S/4 returns the standard cost so margin is known before anyone approves." |
| 3 | The dialog switches to the **Order cockpit** for 90004: new deal **70013** *In Approval*, value 9.8M, margin 39%, *Approvers: Business development, Financial ADM*; 23470 under *Transactions not in a deal* | "This cockpit is built live per strategic opportunity: every deal under it, its transactions, approvals and booked value. With several deals in flight, each strategic gets its own view." |
| 4 | **Approve as Business development** → then **Approve as Financial ADM** (appears next) → deal **Approved** | "Approvals are routed by rule; each approver decides in Teams or here, and the trail is on the deal." |
| 5 | **Send deal package** → status *Deal package 70013-v1 sent to Kenji Mori (synthetic)* | "One click packages every quotation in the deal, with lines, totals, terms, Incoterms and validity, and sends it to the customer's buyer. Cost, margin and committed dates stay internal." |
| 6 | Close the dialog → deal 70013 **Timeline**: the sent email with *Lam-Deal-Package-70013-v1.html* attached, and the same file as a note | "The package is versioned and kept on the deal, so the next revision is v2 and we always know what the customer saw." |

### Expected outcome
Deal 70013 (parent 90004) is Approved at 9.8M with 23471, Net 60, max discount 21.6%. The package email is on the Timeline, marked sent.

### Notes
- Synthetic: the email is created and marked sent in Dataverse; nothing is delivered outside the org. The package is HTML (print to PDF if asked) and is not published to MyLam.
- **Order cockpit** is also on any Deal/VPA Overview; **Send deal package** appears there once the deal is Approved. Running it twice makes v2.

### Reset
s1b reset.

---

## Scene 1.4b [1.6b] – Forecast change published to Kinaxis and Workday Adaptive (Sales Rep / Sales Ops)
> **PDF:** Use case 1.4, p18

**What it proves:** the forecast lives in D365 Sales. When a rep moves a deal from **Upside** to **Commit**, nobody re-keys it. A Dataverse change trigger on *Forecast category* sends firm demand to **Kinaxis** (supply plan) and then the revenue forecast to **Workday Adaptive** (finance plan). Both calls are logged. It fires from the form, an editable grid or the forecast grid.

### Before the demo
- **One-time (optional) native forecast grid:** go to Sales Hub → **App Settings → Forecast configuration → New**, then choose the org chart template with *admin* at the top. Set Fiscal quarters, columns *Won / Committed / Best case / Pipeline*, then Activate. Then **Sales → Forecasts** shows Customer 2's 12M in *Best case*. (The publish flow works without this.)
- Open opportunity **CID 78689 – Fleet Matching** (Presenter mode → Scenario 1 → scene 1.4b opens it; Customer 2, 12M, Forecast category *Best case* = Lam "Upside"). Its **Lam** tab → *Forecast Publication* shows *Last Published Category = Upside* and an empty history.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | 78689 opens on **Overview** (stats: *Est. revenue*, *Volume booked*) → **Summary** tab → *Forecast category* = **Best case** | "Fleet matching for Customer 2 is upside today: 12 million, 4 tools." |
| 1.1 | Opportunity **90001** → **Evidence** tab → *Roll-up & forecast*: the children table shows each child's forecast category in D365 and Lam terms; *Fleet matching 78689*: D365 **Best case** = Lam **Upside**, last published Upside, 12,000,000 (shot 1.6b-1.1) | "Best case is D365's name for what Lam calls Upside, and that's what is published to planning: 78689 starts at Upside. In the parent view every child shows its category in both terms. Watch it move to Commit." [S1-UC1.4-E05, S1-UC1.4-E15, S1-UC1.4-E16] |
| 2 | Change *Forecast category* to **Committed** → **Save** | "The customer has confirmed. The rep commits it, and that's the only thing the rep does." |
| 3 | *(Talk only; no native forecast grid is configured in forge)* Point at the **Overview** stats | "The same Committed flag feeds the D365 Sales forecast grid. The planning systems of record are Kinaxis and Workday Adaptive, so the next steps show that publish." |
| 4 | **Integrations** tab → *Integration Log*, refresh after about 5 s | "Two calls fired automatically. **Kinaxis ForecastUpdate**: firm demand, 4 units in 2026-Q4, loaded to the consensus demand scenario. **Workday Adaptive ForecastPublish**: 12M posted to Commit Revenue for 2026-Q4." |
| 5 | **Lam** tab → *Forecast Publication* | "The opportunity keeps the audit trail: last published category *Commit*, with the Kinaxis and Workday references and timestamps." |

### Expected outcome
| Item | After |
|---|---|
| Integration Log | *Kinaxis ForecastUpdate* Completed ("Firm demand for 78689 (2026-Q4 4 units)…"); *Workday Adaptive ForecastPublish* Completed ("USD 12,000,000 posted to Commit Revenue for 2026-Q4") |
| 78689 Lam tab | Last Published Category = Commit; history with 2 timestamped lines |
| Saving without changing the category | No new calls (only category changes publish) |

### Reset
```powershell
python load_seed.py --org https://forge-lam.crm.dynamics.com --only opportunities   # 78689 back to Best case / published Upside, history cleared (no publish fires)
```

### Troubleshooting
| Symptom | Fix |
|---|---|
| No log rows after saving | Check the category actually changed. If the webhook step is missing, re-run `python provision/provision_integration.py --org …` (step *Update of opportunity*). |
| Changed back and forth quickly, only one publish | By design, a publish already in flight suppresses a second one. Save the category again after both logs complete. |

---

## Scene 1.4c [1.13] – Forecast, prospect slot and lineage (Sales Manager / Sales Rep)
> **PDF:** Use case 1.4, p18

### Before the demo
s1b reset. Customer 4 must be **Prospect**. Run this scene before Scene 1.3a activates Customer 4. Presenter → 1.4c opens Customer 1 APAC Ltd. → **Deals & Packages**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Scroll to **Forecast roll-up**: transactions and agreements by category (Committed / Pipeline / Best case), the category published to Workday per opportunity, and *Planning placeholders (not in the roll-up)* listed separately (shot 1.13-1) | "Each child opportunity's forecast category is in the sales forecast. Planning placeholders stay separate from customer demand." [S1-UC1.4-E06, S1-UC1.4-E15, S1-UC1.4-E16] |
| 2 | **Forecast** → item **23457** → category **Committed** → preview: Committed total +10,220,000, Best case −10,220,000, publishes to Kinaxis and Workday → **Confirm** → FID 23457 Committed, published *Commit* (shot 1.13-2) | "Upside to Commit, and it's in the forecast and published to Workday straight away." [S1-UC1.4-E05, S1-UC1.4-E16] |
| 3 | Open lead **NCR-2003** → **Prospect slot** tab: Customer 4 Foundry **Prospect**, FID 23471, quote 400235_v1 → **Reserve slot** → **Confirm** → **CTL-610048 Committed**, requested 2027-12-15, committed 2027-12-09. *Sales rep notified: not yet – when MDM activates the customer*; Customer 4 stays Prospect (shot 1.13-3) | "While the customer is still a prospect, the strategic and transaction opportunities, forecast, draft quote and slot request all keep moving. When MDM activates the account, the rep gets a task." [S1-UC1.3-07, S1-UC1.3-E07, S1-UC1.3-08] |
| 4 | Back on Customer 1 → **Deals & Packages** → **Hierarchy** → **Expand all**: package → deal → transaction → primary quote → slot → booked PO / SAP order. For the account's *Booked (computed from transactions)*, 6 sites and 8 installed tools, use the fallback cockpit's **Lineage** tab (shot 1.13-4) | "Quote, deal, booking and orders trace back to the strategic opportunity with nothing re-keyed, and booked value is recorded on the account." [S1-5.7-02, S1-5.7-11, S1-5.6-01, S1-5.6-04] |
| 4.1 | Opportunity **90001** → **Evidence** tab → *PDF data set*: Customer A (Customer 1) with **2 sites** (Fab 1, Fab 2) and **3 installed tools** (21345, 23435, 64567) under contract 456743; the account's 6 sites / 8 tools on the Lineage tab include the other scenarios' records (9 assets in total) (shot 1.13-4.1) | "The data set from the RFP: Customer A with two sites and three installed tools. The lineage counts more because the same account carries the other scenarios' tools." [S1-5.6-01] |

### Expected outcome
FID 23457 is Commit. CTL-610048 is Committed while Customer 4 is a Prospect.

### Reset
s1b reset (restores the 23457 category and CTL-610048 Draft). Customer 4 back to Prospect needs the base/s1a reset.

## Use case 1.5 – Tools under a volume purchase agreement (p19)
> **Lam asks:** A three-year VPA approved as a deal before its tools exist; tools created, quoted and booked against it; a release outside the agreed discount.
> **Scenes:** 1.5a, 1.5b

## Scene 1.5a [1.12] – Volume purchase agreement: create, approve, releases, exceptions, reopen (BD / approvers / Order Manager)
> **PDF:** Use case 1.5, p19

### Before the demo
s1b reset (VPA-5002 does not exist). Presenter → 1.5a opens Customer 1 APAC Ltd. → **Deals & Packages** → *Volume purchase agreements* shows VPA-5001 only. Every step below is the **VPA check** dialog: segment **Agreement** (create / submit / reopen, whichever applies next), **Release** (lists only the new agreement), or **PO check**. Approvals are the **Approve as <role>** buttons in *Approvals waiting*; allow 10–20 s after each before the next.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **VPA check** → **Agreement** → preview *New agreement VPA-5002 from 90001* with terms copied from VPA-5001 → **Create agreement** → VPA-5002 Draft. Terms: 3 tools, 9.5–10.5M per tool, 16–24% discount, 35% margin target, 2027–2029, Net 90 (shot 1.12-1) | "Business Development creates the agreement deal from the strategic opportunity: tool volumes, price and discount ranges, margin target and term. There's no transaction or quote yet." [S1-UC1.5-01, S1-5.2-04] |
| 2 | *Forecast feed* panel: **Kinaxis ForecastUpdate** (3 units) and **Workday Adaptive ForecastPublish** (USD 30M Commit) (shot 1.12-2) | "The committed volume flows to sales forecasting with no re-entry." [S1-UC1.5-04] |
| 2.1 | (Optional exception branch; skip it in the main run so step 3 is approved with no transaction or quote; step 5 then creates 23495.) **VPA check** → **Release** at 20% → **Create release** while VPA-5002 is still Draft → FID 23495 / 400295_v1, customer quote **Held**: *Agreement VPA-5002 is Draft: customer quote held until it is approved. Configuration, forecast and slotting continue.* (shot 1.12-2.1) | "If a transaction is created before the agreement is approved, it can still be configured and forecast, but its customer quote is held. Only the release to the customer waits for the deal." [S1-UC1.5-E01, S1-UC1.5-E02, S1-UC1.1-18] |
| 3 | **VPA check** → **Agreement** → **Submit for approval** → *Approvals waiting*: Business development; *No releases yet* (shot 1.12-3) | "It goes on its approval route with no transaction and no quote in place: the tools don't exist yet." [S1-UC1.5-02, S1-5.2-04] |
| 4 | **Approve as Business development**, then **Approve as Financial ADM**, then **Approve as Treasury** → VPA-5002 Approved (shot 1.12-4). If step 2.1 was run, 400295_v1 is now *Released* (shot 1.12-2.2) | "Approved. The held release quote goes out automatically." [S1-UC1.5-02, S1-UC1.5-E02] |
| 5 | **VPA check** → **Release** → agreement VPA-5002, discount **20** → **Create release** → FID 23495, quote 400295_v1 at 10,000,000, *Released*; terms inherited (Net 90); SAP tool cost fetched on join; margin 39% at 20% (shot 1.12-5) | "Each tool gets its own transaction that joins the approved agreement with no re-entry. The quote applies the agreed price and discount, SAP returns the cost when it joins, and it's released without a new deal approval." [S1-UC1.5-05, S1-UC1.5-06, S1-UC1.5-07, S1-UC1.5-08, S1-UC1.5-10] |
| 6 | **Release** → discount **26** (preview shows *Held: 26% is outside 16% - 24%*) → **Create release** → FID 23496 at 9,250,000, margin **34.05%** (below the 35% target), **Held**: *Discount 26% is outside the VPA-5002 range 16–24%: release exception in approval* (shots 1.12-6, 1.12-2.3) | "The next tool is quoted beyond the agreed discount, and margin drops under target. It's held and routed to the affected approvers." [S1-UC1.5-E03] |
| 7 | **Approve as Business development** → **Approve as Financial ADM** → 400296_v1 *Released*; gate: *approved for this release only; agreement terms unchanged* (shot 1.12-7) | "Approved as a one-off. The agreement itself is unchanged." [S1-UC1.5-E03] |
| 8 | **Release** at 20% → **Create release** → FID 23497 Released (3 of 3) (shot 1.12-8) | "Third tool, still within the volume." [S1-UC1.5-05] |
| 9 | **Release** at 20% again (preview: *Held: release 4 of 3 committed*) → **Create release** → FID 23498 / 400298_v1 **Held**: *Volume beyond agreement: release 4 of 3 … must be reopened*; task to the VPA owner (shot 1.12-9) | "A fourth tool is beyond the agreed volume, so it's flagged before the quote is issued." [S1-UC1.5-E07] |
| 10 | **VPA check** → **Agreement** → **Reopen: volume +1** → *Approvals waiting*: all approvers (shot 1.12-10) | "Volume is a material change, so the whole agreement is reopened for re-approval." [S1-UC1.5-E08] |
| 11 | Approve as BD, Financial ADM and Treasury → committed volume **4**; 400298_v1 Released; Kinaxis ForecastUpdate with the new volume (shot 1.12-11) | "Re-approved. The held quote goes out, and the new volume goes to forecasting." [S1-UC1.5-E08, S1-UC1.5-04] |
| 12 | **PO to booking** → PO **4500098781** (ref VPA-5002) → **Confirm** → Booked 10,000,000 against VPA-5002; agreements table: **Booked 1 / Remaining 3 of 4**; order acknowledgement on the Timeline (shot 1.12-12) | "The release PO books against the approved terms with no new approval. The strategic opportunity shows committed, booked and remaining volume, and the buyer gets an acknowledgement." [S1-UC1.5-10, S1-UC1.5-12, S1-5.7-09, S1-5.7-05] |

### Expected outcome
VPA-5002 is Approved with 4 committed, 1 booked and 3 remaining. Releases 23495–23498 are all released. Margin follows the discount, using SAP standard cost 6,100,000: 39% at 20% (23495, 23497, 23498) and 34.05% at 26% (23496). Shots 1.12-5…1.12-11 were retaken with these figures.

---

## Scene 1.5b [1.6c] – VPA release outside the agreed discount: hold and targeted exception approval (Order Manager / approvers)
> **PDF:** Use case 1.5, p19

**What it proves:** a volume purchase agreement is approved once, at agreement level (VPA-5001: 3 × Kiyo GX, 30M, agreed discount 16–24%, price band 9.5M–10.5M, Net 90). Releases inside the terms book touchless. When the customer sends a release **below** the agreed price, the PO Intake agent doesn't book it and doesn't just park it. It holds it and opens a **release exception** on the agreement, and the same approval engine as Scene 1.1f re-asks **only the approvers whose inputs move**:
- Business development (discount 24% → 26.4%) and Financial ADM (deal value 30M → 29.2M, margin 38.3% → 36.6%) re-approve.
- Treasury (payment terms unchanged at Net 90) keeps its approval.

Once the last approval comes in, the PO is re-queued and books automatically.

### Before the demo
- Run the full reset (the `opportunities` and `bookings` steps). VPA-5001 must be **Approved** with booked volume **1**. PO **4500098774** must be **Received**.
- Doing Scene 1.1g first is fine (PO 769 makes the volume 2) as long as PO 774 was **not** in that batch.
- Have Teams open as the approver (on forge: jbowen@HSOUSCloud.com). Each approval arrives as an actionable card in the **Teams chat with Flow bot**, plus an Outlook email and the Power Automate Approvals inbox; answer in any one, first answer wins. **Two** cards arrive in sequence: Business development, then Financial ADM. (The in-app approval card is not used here: VPA-5001 stays **Approved** while the release exception is routed, so its Overview shows **Approval history**, not **Review & decide**.)
- Tabs: opportunity **VPA-5001** (Presenter mode → Scenario 1 → scene 1.5b opens the opportunity; Overview; Lam tab → approval / gate status), **PO Intake Board** (PO **4500098774**).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | VPA-5001 → **Overview** (stats, *Approvals*) | "Customer 1 signed a 3-tool agreement for Kiyo GX: 16 to 24 percent off, so 9.5 to 10.5 million per tool, Net 90. Approved once by BD, Financial ADM and Treasury." |
| 1.1 | (Talk only; same screen.) The workbook starting point for VPA-5001 is **committed 3, booked 1, remaining 2** (shot 1.6c-8.1 shows it at reset). Scene 1.1g's PO 4500098769 booked release 2, so the stats now read booked 2, remaining 1 | "The agreement started with one tool booked and two remaining. The overnight PO batch booked the second release; the last one is coming." [S1-UC1.5-11] |
| 2 | **PO Intake Board** → **PO 4500098774** → drawer *Purchase order* / *Lines*. *Classic path:* PO 4500098774 → Timeline → PDF | "The third release arrives at 9.2 million. That's 26.4 percent off list, outside what was agreed." |
| 3 | In the drawer → **Run intake agent** (runs this PO only) → the card moves to *Needs you*. *Account path:* Customer 1 → **Deals & Packages** → **VPA check** → **PO check** → PO 4500098774 → preview shows 26.4% vs 24% → **Run PO intake**. *Classic path:* select PO 774 in the grid → **Run PO Intake Agent** → refresh after about 10 s | "The agent holds it, with the reason: price outside VPA-5001 terms, release exception in approval." |
| 4 | Drawer → *What the agent checked*. *Classic path:* PO 774 → *Agent Findings* | "It worked out the math: 26.4 percent against an agreed max of 24. It didn't create a task for someone to chase; it raised the exception on the agreement itself." |
| 5 | VPA-5001 → **Integrations** tab → Integration Log | "*SubmitDeal*: routed to Business development and Financial ADM. **Treasury kept**: payment terms didn't change, so Treasury isn't asked again." |
| 6 | Teams → **Chat → Flow bot** → approve **Business development** on the card, then **Financial ADM** when its card arrives | "Each approver sees what changed since they last approved: discount for BD, deal value and margin for Finance." |
| 7 | VPA-5001 → refresh → **Lam** tab gate status (Overview → **Approval history** shows the trail) | "Gate status: release exception for PO 4500098774 at 26.4 percent approved. The agreement stays Approved." |
| 8 | **PO Intake Board** → PO 774 moves to *Booked* (about 15 s) → drawer → **Open booking**. *Classic path:* PO 774 → refresh after about 15 s | "Nobody had to go back to the PO: approval re-queued it. Booked against the VPA as BK-VPA-5001-0n and released to SAP with a sales order. Agreement volume goes down by one: that's the third and last tool." [S1-UC1.5-11, S1-UC1.5-12] |
| 8.1 | Opportunity **90001** → **Evidence** tab → *Roll-up & forecast* → *Volume agreement VPA-5001 on 90001*: committed, booked and remaining volume and booked value against the agreement (shot 1.6c-8.1 at reset: 3 / 1 / 2; live after PO 774: 3 / 3 / 0) | "The strategic opportunity shows the agreement's consumption: committed, booked and remaining volume, and the value booked against it." [S1-UC1.5-11, S1-UC1.5-12, S1-5.7-09] |

**Alternate beat (reject):** reject either card in step 6. VPA-5001 stays **Approved** (rejecting an exception doesn't undo the agreement), the exception is recorded as Rejected, and PO 774 stays **Held** with *"Release exception rejected… re-issue at the agreed price."* If you run the agent on it again, it holds it immediately and creates a task for the Sales Rep to get the PO re-issued.

### Expected outcome
| Item | After approval |
|---|---|
| PO 4500098774 | Released; BK-VPA-5001-02 (or -03 if Scene 1.1g booked PO 769 first); SAP SO number |
| VPA-5001 | Approved; booked volume +1; gate status *"Release exception for PO 4500098774 (26.4% discount) approved…"* |
| VPA-5001 Integration Log | *SubmitDeal* Completed ("Routed to Business development, Financial ADM; kept Treasury (inputs unchanged)"); 2 × *RequestApproval* |
| PO 774 Integration Log | 2 × *PO Intake Agent Intake* (held, then booked); *SAP CreateSalesOrder* |

### Reset
```powershell
python load_seed.py --org https://forge-lam.crm.dynamics.com --only opportunities   # VPA-5001 back to Approved, approval history and exceptions cleared
python load_seed.py --org https://forge-lam.crm.dynamics.com --only bookings        # PO 774 back to Received, VPA booked volume back to 1 (~10 min)
```
Run them in this order. The VPA approval history (where the exception is recorded) is cleared only by the `opportunities` step.

### Troubleshooting
| Symptom | Fix |
|---|---|
| PO 774 books straight away without a hold | An approved exception for PO 774 is still on VPA-5001 from a rehearsal. Run the reset. |
| PO 774 held with *"only 0 unit(s) remaining"* | All 3 VPA units are booked (rehearsal leftovers). Run the bookings reset. |
| No Teams card | Same as Scene 1.1f: check the **Lam Deal Approval** flow is on. The Integration Log *RequestApproval* row shows the HTTP result. |
| D365 approval card stays on *Recording your approval* | Check for a new *Decide* row in the Integration Log before retrying. If none exists, the decision was not submitted; use the Teams/Outlook card or reopen the corrected D365 card. If a *Decide* row is still processing, do not submit a duplicate. |
| PO 774 stays Held after both approvals | Open VPA-5001's Integration Log. If the last *RequestApproval* is still *Acknowledged*, the approval hasn't come back from Teams yet. |

---

## Scenario 2 – Commercial variants (PDF p22–27)

One message for all five: *"Same governed flow and PO agent; the transaction type changes the rules, not the process."* The refurbished flow is isolated from Scenario 1: **23468 / 400134_v1 / 70004 / PO 4500099134**. The dedicated evaluation buy-out is **23469 / EV-23469 / 400135_v1 / PO 4500099136 / BK-23469-02**, with historical zero-value **PO 4500099135 / BK-23469-01**. Other variants retain 23461, 23463, 23464, 23466 and 23456/70001 (Scene 2.5a), quotes 400128_v1, 400129_v1 and 400123_v3, and POs 4500098775/776. **No reset between Scenarios 1 and 2.** Scene 1 keeps 23462 / EV-23462 / historical PO 4500099130 / buy-out PO 4500099120 / BK-23462-01 and -02.

**One-time preparation (not a demo step):** from the repository root, preview with `python provision\prepare_s2_eval.py --org https://forge-lam.crm.dynamics.com`. Add `--apply` only after shared-instance approval and confirmation nobody is mid-demo; this provisions only an unused chain. Replay requires the explicit narrow `--reset --apply` option and the same approval. Do not run a broad seed/reset to prepare this chain. **EV-23469 → Evaluation → Reset this evaluation** uses the targeted **s2eval** refresh: only its buy-out PO 4500099136 returns to **Received** (and its own conversion baseline); Scene 1's 23462 records and the 23464/23466 branches remain unchanged. **Presenter Reset Scenario 2 / Reset demo is still global/broad** (`opportunities/quotes`, `bookings`, `gaps`) and rewinds Scene 1: do not use it mid-sequence.

**Deck evidence disclosure:** evaluation screenshots affected by the split, including the account strip and strategic overview, are replaced with clearly labelled **reference schematics, not live screenshots**. Their after-states are expected outcomes, not claims that approvals or intake have been executed. Capture fresh live screenshots only during a separately approved run. Read generated SAP order/billing IDs and the strategic booked roll-up live; the dedicated buy-out contributes another **$9.9M**, not a reused Scene 1 booking.

**Preferred narrow replay:** Presenter → Scenario 2 → scene **2.3b → Refresh buy-out** → confirmation, or **EV-23469 → Evaluation → Reset this evaluation**. Both use `s2eval`, not the broad Presenter reset. Obtain shared-instance approval first; this is a replay action, not part of the continuous Scene 1 → Scene 2 sequence or the idempotency test.

**Current-run references:** Scene 2.1a was verified live: **BK-23468-01 Released / Touchless**, **$6,000,000**, slot **CTL-610201**, SAP system order **9622633**, committed ship **2027-08-28**. The deck uses labeled **verified record maps**, not screenshots. Scene 2.5b shows the verified starting chain and planned revision actions; its later approvals have not been executed in this run. Slot and SAP numbers can change after an approved reset; read the live references in a future run.

## Use case 2.1 – Refurbished or used tool (p23)
> **Lam asks:** A tool reused from another application and fab: its own transaction type, pricing method and source; otherwise the new-tool flow.
> **Scenes:** 2.1a, 2.1b

## Scene 2.1a [2.1] – Refurbished tool: Reliant pricing (Sales Ops)
> **PDF:** Use case 2.1, p23

### Before the demo
**Start from Presenter mode:** Command Center → **Present** → Scenario 2 (press **2**). Scene 2.1a opens quote **400134_v1** on its Studio tab. The prepared PO 4500099134 is already Released / Touchless after verification; inspect that result rather than repeating intake. A fresh, separately approved reset is needed only to demonstrate the Received-to-Booked transition again.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23468** (transaction type Reliant, *Refurbished*) → Overview → *Quotes* card **400134_v1** → **Studio** | "Same configurator, same quote. This tool is a refurbished Kiyo GX from Lam's Reliant program." |
| 2 | Studio → **Validate configuration** → Agent run pane; Studio refreshes. *Classic path:* **Validate Config (SAP VC)** → wait about 10 s → refresh | "SAP VC checks the build as usual, and the refurbished attribute switches the pricing method." |
| 3 | Studio → *SAP Variant Configuration* card (full text in the *Configuration Result* field) | "Reliant pricing: 50% of the new list price of 11.8M plus 100K recertification = 6.0M, 49% below new." |
| 4 | Studio → click the line (opens the quote line) → **Lam Pricing** tab | "The line carries the refurbished flag, list and target price, and the target-price source text, so the price is explainable." |
| 4.1 | Quote **400134_v1** → ribbon **Refurb / Upgrade** (pop-up, shot 2.1-4.1). Header links: quote, opportunity 23468, deal 70004, account. *Reliant (refurbished) tool* card for **23468**: original application/node/fab *Wafer clean / 180 nm / Fab* → new *Conductor etch / 130 nm / Fab 1*, quote 400134_v1, deal 70004 Approved | "A refurbished tool keeps where it came from and where it's going. Both are on the transactional opportunity, created from strategic opportunity 90001." [S2-UC2.1-01, S2-UC2.1-14, S2-UC2.1-15, S2-ST-02] |
| 4.2 | Inspect approved slot **CTL-610201**. Only on a fresh reset: **Request slot** → preview → **Confirm** (map 2.1-4.2) | "Same slot request as a new tool. It goes to Kinaxis." [S2-UC2.1-08] |
| 4.3 | The pop-up refreshes (map 2.1-4.3): card *Slot request → Kinaxis → SAP order*: slot **CTL-610201 Approved**, committed ship **Aug 28, 2027**, and SAP order **9622633** (System, **REL-SYSTEM**, quote **400134_v1**). The log shows Kinaxis *SlotRequest* → SAP *CreateSalesOrder* | "At slot approval SAP creates the system order. It references the accepted quote version and follows the release rule for its order type." [S2-UC2.1-09, S2-M-03, S2-M-04, S2-V-06, S2-D-09] |
| 4.4 | Pop-up → click **9622633** → Order form (map 2.1-4.4) | "The order is linked back to the opportunity and the quote. Nothing was re-keyed." [S2-UC2.1-09, S2-M-04] |
| 4.5 | Opportunity **23468** → **Lam** tab (map 2.1-4.5): transaction type *Reliant*, strategic **90001**, deal **70004**, Fab 1 / 130 nm / Conductor etch, order **9622633**, committed ship **8/28/2027** | "The opportunity carries the order reference and committed ship date. Forecast category and dates publish to sales forecasting on change (see 2.3b-9)." [S2-UC2.1-01, S2-UC2.1-12, S2-ST-02] |
| 4.6 | Quote **400134_v1** → **Lam Version & Pricing** (map 2.1-4.6): price waterfall list → target **5.9M** → round 1 **6.2M** → round 2 **6.0M** | "Offered price per round and the final price, exactly as in Scenario 1." Don't read the margin line on this widget: it uses catalogue cost. The dedicated refurbished deal starts at 44% margin on $6M; the revision and SAP cost check update it on deal 70004. [S2-UC2.1-07, S2-D-04] |
| 4.7 | Quote line **400134_v1** → **Lam Pricing** tab: *Refurbished* **Yes**, tool configuration text from the configurator | "Refurbished is captured with the configuration on the line. That attribute is what switched the pricing method to Reliant in step 3." [S2-UC2.1-03] |
| 4.8 | Line product **CFG-KGX-4** → **Product Details** → section **Lam Configuration (CPQ)**: *Material* **(synthetic) MAT-KGX-4** | "The rep picks a configurable product, never a material number. The SAP material is derived from the configuration: CFG-KGX-4 maps to MAT-KGX-4." [S2-UC2.1-04] |
| 4.9 | **PO Intake Board** → **PO 4500099134** ($6M, 400134_v1, FID 23468) → drawer (map 2.1-4.9): Email · PDF, **Released / Touchless** in this run (*Received* before intake on a fresh reset), ship-to 300145, Net 30 · EXW, line CFG-KGX-4 *Reliant refurbished Kiyo GX_4*, $6,000,000 | "The customer's PO for the refurbished tool arrives like any other PO: by email, as a PDF, against the accepted quote version." [S2-D-07, S2-AI-01, S2-UC2.1-10] |
| 4.10 | **Run intake agent** on a fresh Received PO; for this already verified run, inspect its result (map 2.1-4.10): *Booked*, **Touchless**, matched quote **400134_v1** (primary Accepted version), ship-to partner, payment terms and Incoterms, customer booking rules in force on the PO date. Agent run: *Booked BK-23468-01 touchless (linked to SAP SO 9622633)*, confidence 99% | "The same intake and validation agents as Scenario 1. They read the PO, match it to the accepted refurbished quote, check the customer's booking rules and book it with no human step." [S2-AI-01, S2-UC2.1-10, S2-UC2.1-11, S2-V-01] |
| 4.11 | Drawer → **Open booking** → **BK-23468-01** → *Story* (map 2.1-4.11): *Released* · *Touchless* · PO 4500099134 · SAP 9622633. Stages: PO received → Agent read the PO → Validation → Exceptions → Booked → SAP sales order. Matched quote 400134_v1, confidence 99%, *Validation: 12 checks passed* | "The booking is released against the order SAP created at slot approval. Order validation ran on it automatically, and every check is listed." [S2-UC2.1-10, S2-UC2.1-11, S2-M-03] |
| 4.12 | Story → **SAP 9622633** (or Orders → 9622633) (map 2.1-4.12): *Order 9622633 (400134_v1)*, $6,000,000, opportunity 23468, quote **400134_v1**, description *Created at slot approval for 23468 (System order, rule REL-SYSTEM); released when the PO is booked* | "One order, created at slot approval and released by the booking. It references the accepted quote version. Nothing was re-keyed." [S2-UC2.1-11, S2-M-03, S2-M-04] |
| 4.13 | Opportunity **23468** → **Lam** tab (map 2.1-4.13): *Booked Value* **$6,000,000**, *Sales Order (SAP)* **9622633**, committed ship date | "The booked value comes back to the refurbished opportunity." [S2-UC2.1-13, S2-M-09] |
| 4.14 | 23468 → **Summary** → *Forecast Category* **Committed** → **Save** (map 2.1-4.14) | "Booked, so the rep moves it to Committed. That's the only thing they do." [S2-UC2.1-12] |
| 4.15 | Wait about 20 s → refresh → **Lam** tab → *Forecast Publication* (map 2.1-4.15): *Last Published Category* **Commit**, *Publication History* with the Kinaxis and Workday Adaptive entries | "The forecast category and dates are published to sales forecasting on change: demand to Kinaxis, revenue to Workday Adaptive." [S2-UC2.1-12, S2-M-08] |
| 4.16 | 23468 → **Integrations** tab (map 2.1-4.16): slot **CTL-610201** Approved. Log: Kinaxis *SlotRequest*, SAP S/4HANA *CreateSalesOrder*, then *ForecastUpdate* / *ForecastPublish* after step 4.14 | "Every hand-off for the refurbished tool is in one trail: slot, order, forecast." [S2-UC2.1-12, S2-M-01] |
| 4.17 | Strategic opportunity **90001** → Overview (map 2.1-4.17): **Create transactions** (how each variant opportunity is created from the strategic one), *Booked* includes Reliant $6M (read the current live roll-up; the separate Scenario 2 transaction adds $6M without consuming Scenario 1's quote), transaction cards Reliant $6M, Upgrade $420K, Software $150K, Evaluation $9.9M / $9.5M | "Every variant is a transactional opportunity of its own type created from this strategic opportunity. The refurbished booking rolls up with the others." [S2-ST-02, S2-UC2.1-13, S2-M-09] |
| 4.18 | Card **Deal 70004** → Overview (map 2.1-4.18): *Approved*, booked **$6.0M**, approvals *Refurbished & Upgrades BD → Financial ADM*, opportunity under this deal: Reliant 23468 $6M. Upgrade 23461 remains on deal 70003 | "Refurbished and upgrades only, so Refurbished & Upgrades business development structures the deal with the account team. It's the same deal record and the same stages as a new-tool deal." [S2-V-03, S2-UC2.1-13, S2-V-01] |

### Reset
Use the Scenario 2 reset pack, not a rerun of intake against Scenario 1's quote. The refurbished chain is **23468 / 400134_v1 / 70004 / PO 4500099134**; Scenario 1 keeps **23460 / 400127_v1 / 70003 / PO 4500098773**. For an existing unbooked legacy PO, `python provision\prepare_s2_refurb.py --org <org>` previews the targeted migration; add `--apply` only with shared-instance approval. It also updates the attached PO PDF. An already migrated chain is a no-op and a booked/conflicting PO is refused.

## Scene 2.1b [2.6] – Variant rules, transaction types and the net tool requirement (Sales Ops)
> **PDF:** Use case 2.1, p23

### Before the demo
Seed run. Presenter mode scene 2.1b opens Deal **70004**. Strategic opportunity **90001** is used in step 3.

### Click path and talk track

| # | Click | Say |
|---|---|---|
| 1 | Deal **70004** → ribbon **Rules & Revisions** (pop-up) → scroll to *Rules in force for this deal's opportunities* and *All variant rules* (map 2.6-1): release rule by order type REL-SYSTEM / REL-UPGRADE-CFG / REL-UPGRADE-KIT / REL-EVAL / REL-SOFTWARE and booking pass **BKP-EVAL-2** | "Release is set by order type, not hard-coded. A kit has no slot; an evaluation waits for three gates. The second evaluation booking pass and the documents it needs are a rule too." [S2-V-06, S2-V-05, S2-D-05, S2-V-01] |
| 2 | Same card (map 2.6-2): TT-RELIANT / TT-UPGRADE / TT-EVAL / TT-SOFTWARE with the fields each requires, and *Other configurable rules* (ENT-CHECKPOINT, EVAL-AUTOCAT, AUTO-SLOTTING, AUTO-SHIPPING, BOOK-THRESHOLD, SW-TIER-1..3) | "Each transaction type says what information it needs. Lam edits these records; no code." [S2-D-02, S2-UC2.3-01, S2-D-06, S2-V-04] |
| 3 | Strategic opportunity **90001** → ribbon **Net Tool Requirement** (pop-up) → **Recompute net tool requirement** → **Confirm** (map 2.6-3): 2027-Q3 Conductor etch 130 nm Fab 1: 3 required − 2 reused (FID 23460 from Scenario 1 and FID 23468 from Scenario 2) = **1 new**. Wafer clean 180 nm: 1. 2027-Q4: 2 | "The customer's net requirement by application, node and quarter stays right after a tool is reused. Reliant tools are counted from the Reliant opportunities." [S2-UC2.1-16, S2-ST-01] |

### Expected outcome
The rules tables and the recomputed net requirement are on screen, and the log shows *Net tool requirement* Completed.

### Reset
Seed run.

## Use case 2.2 – Upgrade on an installed tool (p24)
> **Lam asks:** The upgrade configured against the tool as it is maintained today, with the knowledge to decide whether it applies.
> **Scenes:** 2.2a

## Scene 2.2a [2.2] – Upgrade checked against the as-maintained installed base (Sales Ops)
> **PDF:** Use case 2.2, p24

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23461** (Upgrade, installed tool **21345**) → Overview → *Quotes* card **400128_v1** → **Studio** (Presenter mode scene 2.2a opens it directly) | "An upgrade is configured against the tool as it is today, not as it shipped. Two options: RF generator upgrade and a high-temperature ESC." |
| 2 | Studio → **Validate configuration** → Agent run pane; Studio pill turns to invalid. *Classic path:* **Validate Config (SAP VC)** → wait about 10 s → refresh | "SAP VC reads the as-maintained BOM from Teamcenter. The RF upgrade fits. The HT ESC is **locked**: not compatible with an L6 with 6 PMs, it needs a Kiyo GX_4. The quote is held." |
| 3 | Studio → *SAP Variant Configuration* card → Installed base section (full text in *Configuration Result*) | "It also caught that our installed-base record is out of date: Teamcenter shows BOM revision D and a liner kit fitted by field change FCO-2026-114. D365 still says revision C." |
| 4 | Opportunity **23461** → Timeline | "So it routed a task to the IB data steward to fix the record. Nobody had to notice." Add: "And the agent doesn't overwrite the installed base itself; a person confirms the change." |
| 5 | Quote **400128_v1** → **Studio** → **Installed Tool: 21345 - Kiyo GX** opens customer asset **21345** in a dialog without leaving the quote. Alternatively, Opportunity **23461** → **Overview** → **Installed Tool: 21345 - Kiyo GX**. On the asset → **As-maintained 3D** tab (or Quote **400128_v1** → ribbon **As-maintained 3D**, which opens the visualization directly with proposed upgrades on): banner *D365 installed base is out of date* (rev C vs Teamcenter rev D); click PM2 → **Chamber liner** (teal: *As shipped* 715-KGX-LNR-C → *As maintained* -D, FCO-2026-114); then **Show proposed upgrades** → RF generators green (fits), ESCs red (*Locked: needs a Kiyo GX_4*) | "Here's the same answer on the tool itself: the as-maintained BOM from Teamcenter, with what changed in the field and what the upgrade would touch. The layout is illustrative, not Lam CAD; the BOM, revisions and upgrade rules are the data." |
| 5.1 | Tool **21345** → **Upgrades** tab (shot 2.2-5.1): configurable upgrade **23461** (400128_v1 $600K, RF2 + HTESC) and kit **23465** (400131_v1 $60K), tool **21345** rev C | "Two kinds of upgrade: one with configuration, which is slotted, and a kit without configuration, which is not." [S2-UC2.2-03, S2-D-03] |
| 5.2 | Upgrades tab → **SAP VC + IB check** → **Confirm** (shot 2.2-5.2): HTESC locked, quote *Invalid*, IB hold | "The incompatible option is locked out at selection. The compatibility decision is held while the IB conflict is open." [S2-UC2.2-12, S2-UC2.2-15] |
| 5.3 | **IB data steward: fix and re-check** → **Confirm** (shot 2.2-5.3): steward task Completed, 21345 BOM → rev D + FCO-2026-114, VC re-run | "The steward corrects the equipment record and compatibility is checked again automatically." [S2-UC2.2-17, S2-UC2.2-18] |
| 5.4 | **Customer accepts RF2 only: new version** → preview → **Confirm** (shot 2.2-5.4): **400128_v2** $420K, *Valid*, *Configurable upgrade for installed tool 21345 (onsite)*, change text vs v1 | "Onsite or offsite is captured on the upgrade configuration. Here it's onsite." [S2-UC2.2-03, S2-UC2.5-03] |
| 5.5 | **Request slot** → **Confirm** (shot 2.2-5.5): **CTL-610201 Approved**, SAP order **9028786** (Upgrade, **REL-UPGRADE-CFG**) | "A configurable upgrade is slotted, and its SAP order is created at slot approval." [S2-UC2.2-06, S2-UC2.2-07, S2-V-06] |
| 5.6 | **PO Intake: 4500099131** → **Confirm** (shot 2.2-5.6): BK-23461-01 Released. Entitlement **ENT-21345-UPG-RF2** Active. FS task *Install UPG-KGX-RF2 on 21345 per KB-2001*. Card *Field service install procedure* **KB-2001 Kiyo GX install procedure rev 7** | "The PO Intake Agent books and validates the upgrade PO. At booking the entitlement is created from what was sold, and the install task carries the kit procedure for this configuration. The tool's configuration changes when field service installs it, not at booking." [S2-UC2.2-08, S2-UC2.2-09, S2-UC2.2-11, S2-UC2.2-05, S2-K-02, S2-V-08, S2-AI-02] |
| 5.7 | Scroll to *Installed base - this tool and its upgrade records* (shot 2.2-5.7): child record **21345 / UPG-KGX-RF2** + bookings | "At booking the sold upgrade is linked to tool 21345 as a child record. The parent keeps its configuration until install." [S2-UC2.2-10, S2-V-09, S2-M-07] |
| 5.8 | Kit card → **PO Intake: 4500099133** → **Confirm** (shot 2.2-5.8): BK-23465-01 Released, SAP **3174821** (Upgrade, **REL-UPGRADE-KIT**), no slot | "The kit isn't slotted. Its SAP order is requested from the accepted quote 400131_v1 at booking and released under the kit rule." [S2-UC2.2-19, S2-UC2.2-20, S2-UC2.2-21, S2-AI-02, S2-AI-07] |
| 5.9 | Card *Rules applied* (shot 2.2-5.9): REL-UPGRADE-CFG / REL-UPGRADE-KIT / **ENT-CHECKPOINT = Booking** / TT-UPGRADE | "Where entitlements are checked is a rule setting. Lam hasn't decided yet, so it's configurable: booking today." [S2-V-07, S2-D-02] |
| 5.10 | Click **21345 / UPG-KGX-RF2** → Customer Asset (shot 2.2-5.10) | "The upgrade is its own asset under the parent tool, so service sees it." [S2-V-09, S2-UC2.2-10] |
| 5.11 | Tool **21345** → **Lam Tool** tab (shot 2.2-5.11): *Configuration (As Maintained)* **L6, 6 PMs**, unchanged after booking BK-23461-01 | "Booking didn't touch the tool's configuration. It changes when field service installs the upgrade. Until then the sold upgrade is a linked child record. The platform could also update this record directly, or keep a dated configuration history on it. That's a configuration choice." [S2-V-08, S2-V-09] |

### Expected outcome
Quote 400128_v1 **Invalid**; result lists `UPG-KGX-RF2: OK` and `UPG-KGX-HTESC: LOCKED`; task *"IB data steward: update equipment 21345 as-maintained record"* on 23461.

### Reset
`load_seed --only quotes` (resets the config status and deletes the IB steward task).

## Use case 2.3 – Evaluation tool (p24)
> **Lam asks:** Lam ships and owns the tool until buy-out or return; slotting and shipping approvals recorded separately; show both outcomes.
> **Scenes:** 2.3a, 2.3b

## Scene 2.3a [2.3] – Evaluation tool: zero-value PO, release gates, buy-out or return (Order Manager)
> **PDF:** Use case 2.3, p24 · **AI step:** §6.4 AI step · p26

### Before the demo
Opportunity **23464** (Evaluation, Kiyo GX second chamber, 9.5M): Slotting **Approved**, Shipping **Pending**, Acceptance **Pending**. PO **4500098775** (zero value) is **Received**. **Run step 2 (PO intake) before step 3 (shipping approval)**: the release fires when shipping is approved on a booked PO. Presenter mode → Scenario 2 → scene 2.3a opens the **PO Intake Board** directly; select **PO 4500098775**. After intake, Opportunity **23464** → **Overview** has **Approve shipping** and a button for its related booking beside **Installed Tool**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **PO Intake Board** → **PO 4500098775** → drawer (*Purchase order*, *Lines*: zero value). *Classic path:* Bookings → PO 4500098775 → Timeline → PDF | "An evaluation PO: the customer orders the tool at zero value to prove it in their fab." |
| 2 | Drawer → **Run intake agent** (this PO only) → watch it land in *Booked*. *Classic path:* **Run PO Intake Agent** → refresh after about 10 s | "The agent recognises a zero-value PO for an evaluation opportunity and books it at zero: **BK-23464-01**. But release waits for shipping approval." |
| 3 | Opportunity **23464** → **Overview** → **Approve shipping** → **Confirm** → wait about 15 s. The Overview refreshes automatically. The button disappears once shipping is approved; Cancel makes no change. The existing Evaluation page offers the same action. | "Once booking, validation and shipping approval are all in place, the evaluation order is released." |
| 4 | Overview header → **Booking: BK-23464-01** → refresh (or Board drawer → **Open booking**) | "Released, with an SAP evaluation order (no charge)." |
| 5 | Opportunity 23464 → Lam tab: point at *Acceptance Result*, *Outcome*, *Buy-out PO*, *Return Reference* and the evaluation window (**do not change them**). The evaluation tool is asset **EV-23464** (Customer Assets → *EV-23464 - Kiyo GX evaluation tool*), whose **Evaluation** tab is where Scene 2.3b runs | "The tool is now in the customer's fab. Acceptance, buy-out or return are fields on the same record. 23464 stays in evaluation: in Scene 2.3b we extend it and the overdue check flags it, and we run the buy-out on 23469 and the failed-acceptance return on 23466." |

> **Do not set Outcome on 23464 here.** Scene 2.3b needs 23464 still in evaluation (extension and overdue); the dedicated buy-out is 23469 / PO 4500099136 (BK-23469-02). The buy-out and return branches are proven in Scene 2.3b steps 8–17.

**Guard rails:** *Outcome* = Buy-out without *Acceptance Result* = Passed and a *Buy-out PO* creates an *"Eval 23464: …"* task saying what's missing, and nothing is sent to SAP.

### Expected outcome
| Step | Result |
|---|---|
| Intake | BK-23464-01 **Booked**, value 0, intake log *"release waits for shipping approval"* |
| Shipping approved | BK-23464-01 **Released**, SAP evaluation order (ZEVL, no charge), D365 sales order |
| Buy-out / return | Not run here: Scene 2.3b (23469 buy-out BK-23469-02; 23466 return RMA) |

### Reset
Full reset: the `opportunities` step (gates, outcome, buy-out PO, return reference, eval tasks) and then the `bookings` step (PO 775 back to Received; deletes BK-23464-02 and the evaluation-conversion sales order).

## Scene 2.3b [2.8] – Evaluation: gates in any order, decline, return, extension/overdue and buy-out (Order Manager / Product Group)
> **PDF:** Use case 2.3, p24

### Before the demo
Use the prepared Scene 2 records; **do not seed or reset between scenarios**. Opportunity 23466 starts Best case (Upside), slotting and shipping Pending. Opportunity 23464 has window end 2027-06-30 and is not overdue. Presenter mode scene 2.3b opens tool **EV-23464** on its **Evaluation** tab. Scene 2 uses **EV-23469** (buy-out), **EV-23464** (extension/overdue) and **EV-23466** (return); move between them with the *Other evaluations at this account* strip. Scene 1's EV-23462 may also be visible: leave it alone.

**Buy-out starting chain:** FID **23469**, asset **EV-23469**, accepted quote **400135_v1 ($9.9M)**, strategic **90001**, customer **100245**, **Fab 1**. Historical zero-value PO **4500099135 / BK-23469-01** remains linked. New buy-out PO **4500099136** is **Received**, acceptance **Passed**, outcome **Buy-out**, signed certificate **ACC-23469-01**, window **2027-06-30**, extension **2027-07-31**. Lam owns the asset until the buy-out books.

The Received buy-out PO is linked to 23469 but its **quoteRef is deliberately blank**, so the base buy-out reference and certificate checks apply; Accepted 400135_v1 remains available for navigation. Do not populate the PO quoteRef merely to make the screenshots look like a standard tool PO.

### Click path and talk track

| # | Click | Say |
|---|---|---|
| 1 | Tool **EV-23464** → **Evaluation** tab (reference 2.8-1): gates, outcome, window and ownership for 23464; use 23469 / 23466 in *Other evaluations at this account* for the buy-out / return branches | "Evaluations have their own type and required information, and they start at Upside." [S2-UC2.3-01, S2-UC2.3-02, S2-UC2.3-19] |
| 2 | Strip → **EV-23466** → Evaluation tab → **Product Group declines slotting** → **Confirm** (shot 2.8-2): 23466 → **Lost**, gate text *EVAL-AUTOCAT* | "The Product Group declines slotting. The forecast moves to Lost automatically; rule EVAL-AUTOCAT is on." [S2-V-02, S2-UC2.3-20, S2-M-08] |
| 3 | Evaluation card header → **Open Opportunity 23466** (shot 2.8-3): forecast *Lost*, risk text | "The same record the forecast reads." [S2-UC2.3-20] |
| 4 | Back on EV-23466 → **Reset this evaluation** → **Confirm** (shot 2.8-4) | "Branches run from a reset start: Upside, gates Pending, PO back in the inbox." [S2-C-07] |
| 5 | **Approve shipping** → **Confirm** (shot 2.8-5): gate text *shipping approved before booking – release waits…; slotting Pending (forecast stays Upside)* | "Shipping can be approved before booking. Release still waits, and the hold is shown. While slotting is pending, slotting waits and the forecast stays Upside." [S2-UC2.3-22, S2-UC2.3-18, S2-UC2.3-19, S2-UC2.3-11, S2-C-02] |
| 6 | **PO Intake: 4500099132** → **Confirm** (shot 2.8-6): BK-23466-01 booked at $0, log *Release gates (REL-EVAL): slotting approval Pending* | "The agent books the zero-value PO. No release yet: slotting approval is still missing." [S2-UC2.3-22, S2-AI-07, S2-D-07] |
| 7 | **Approve slotting** → **Confirm** (reference 2.8-7): generated SAP evaluation order (**REL-EVAL**, $0, PO 4500099132); read the actual SAP reference live | "The third gate is in. SAP creates the evaluation order at slot approval, and it is released. Slotting and shipping approvals are recorded separately, and AUTO-SLOTTING / AUTO-SHIPPING could make either an automated check." [S2-UC2.3-05, S2-UC2.3-06, S2-UC2.3-11, S2-UC2.3-12, S2-M-06] |
| 8 | **Tool fails acceptance: return (RMA)** → **Confirm** (shot 2.8-8): 23466 Acceptance **Failed**, outcome **Return RMA-58617**, forecast **Lost** | "If the tool fails acceptance, the return goes through Lam's returns process and the evaluation closes as lost." [S2-UC2.3-25, S2-M-06] |
| 9 | Scroll to *Integration activity* (reference 2.8-9): SAP **EvalReturn** generated return order / RMA (read actual references live), pickup, de-install task; Kinaxis *ForecastUpdate*; Workday Adaptive *ForecastPublish* | "SAP return order and RMA, a de-install task for the FSE, and the forecast change flows to Kinaxis and Workday Adaptive." [S2-UC2.3-25, S2-D-09, S2-D-10, S2-D-13, S2-UC2.1-12, S2-M-12] |
| 10 | Strip → **EV-23464** → card *Evaluation quotes - terms and ownership* (shot 2.8-10): **400132_v1** / **400133_v1** $9.5M with evaluation terms and *Ownership: Lam Research retains ownership…* | "The evaluation terms and Lam's retained ownership are on the quote." [S2-UC2.3-04, S2-D-05] |
| 11 | Click **400132_v1** → **Lam Version & Pricing** (shot 2.8-11): Kiyo GX, L6, 6 PMs; list **$12.5M** → final **$9.5M** | "The evaluation tool is configured and priced as a new tool." [S2-UC2.3-03, S2-D-04] |
| 12 | Back on EV-23464 → **Extend window to 2027-07-31** → **Confirm** (shot 2.8-12) | "An extension is requested and recorded with its new end date." [S2-UC2.3-23] |
| 13 | **Run overdue check (demo clock)** → **Confirm** (shot 2.8-13): 23464 **Overdue**, *window ended 2027-07-31, clock 2027-08-15, 15 days*; decision task created | "Past the window with no decision: flagged on the opportunity, so the forecast shows the risk." [S2-UC2.3-24, S2-M-08] |
| 14 | Strip → **EV-23469** → verify **400135_v1**, signed **ACC-23469-01**, Lam ownership and **PO 4500099136 Received** → **PO Intake: 4500099136** → **Confirm** (reference 2.8-14, slide **295**): expected **BK-23469-02 Released**, $9.9M; historical **4500099135 / BK-23469-01** stays at zero (**BKP-EVAL-2**) | "Buy-out is a second booking pass through the same agent. It needs the signed acceptance certificate and the buy-out PO. This is Scene 2's own tool, not Scene 1's booking." [S2-UC2.3-14, S2-UC2.3-15, S2-V-05, S2-AI-04, S2-D-07] |
| 15 | Scroll to *Integration activity* (reference 2.8-15): read the **generated SAP System order and billing/debit-memo references** for **BK-23469-02**, BKP-EVAL-2, ownership transferred | "SAP books the sale and the debit memo, and ownership transfers to the customer." [S2-UC2.3-16, S2-UC2.3-17, S2-M-04] |
| 16 | *PO intake and bookings* card (reference 2.8-16, slide **297**): PO **4500099136** shows *Booked* **BK-23469-02** and **intentionally no intake button after slide 295**. To prove idempotency: **PO Intake Board** → only PO **4500099136** → **Run intake agent**: *already booked (BK-23469-02)*. Do not refresh/reset the scene to repeat the click | "Run it twice from the board: no second booking, no second order, no extra roll-up." [S2-C-05] |
| 17 | *Slots and SAP orders* → open the **generated order linked to BK-23469-02** → Order (reference 2.8-17): $9.9M, opportunity **23469**, quote **400135_v1**, description *booking BK-23469-02* | "Booked value returns to the opportunity." [S2-UC2.1-13, S2-M-03] |
| 18 | Strategic opportunity **90001** → **Lam** tab (reference 2.8-18): read the **live booked roll-up**; child **23469** contributes another **$9.9M** alongside Scene 1's existing buy-out. No fixed total; re-running intake must not increase it | "This separate booking adds 9.9M to the customer roll-up once; Scene 1's booking is preserved." [S2-UC2.1-13, S2-M-09] |
| 18.1 | Tool **EV-23469** → **Evaluation** tab (reference 2.8-18.1): acceptance **Passed**, outcome **Buy-out**, window **2027-06-30**, extension **2027-07-31**; signed **ACC-23469-01**. Rules: REL-EVAL, **BKP-EVAL-2** (acceptance certificate, buy-out PO), EVAL-AUTOCAT, AUTO-SLOTTING | "The customer's acceptance result and window are recorded. The buy-out booking pass and the documents it needs are a rule setting, not code." [S2-UC2.3-13, S2-D-05, S2-V-05] |

### Expected outcome
- 23466: release gates proven in any order, both decline and return branches shown.
- 23464: extended and overdue.
- 23469: buy-out booked once as BK-23469-02 ($9.9M), signed ACC-23469-01, generated SAP order and billing reference, customer ownership after booking. Historical BK-23469-01 remains zero. Scene 1's 23462 records are unchanged.

### Reset
No reset between Scenarios 1 and 2 or between slides 295 and 297. For a separately approved replay, **EV-23469 → Evaluation → Reset this evaluation** uses **s2eval**, restoring only buy-out **4500099136** to **Received** and clearing only its own conversion result to the Lam-owned starting baseline; Scene 1's **23462 / EV-23462 / 4500099130 / 4500099120 / BK-23462-01/-02** and the 23464/23466 branches are untouched. Leave historical **4500099135 / BK-23469-01** intact. CLI equivalent: `python provision\prepare_s2_eval.py --org https://forge-lam.crm.dynamics.com --reset --apply` (shared-instance approval required). **Presenter Reset Scenario 2 / Reset demo remains broad and rewinds Scene 1; never use it mid-sequence.** The separate **Reset this evaluation** on EV-23466 is only the existing return-branch rehearsal action (it clears 23466's acceptance/outcome/RMA); do not use a broad seed to repeat the buy-out.

## Use case 2.4 – Software (p25)
> **Lam asks:** A subscription quoted in the same CPQ as tools, licensed at booking and set up for renewal at booking; not slotted.
> **Scenes:** 2.4a, 2.4b

## Scene 2.4a [2.4] – Software: license keys and renewal created at booking (Order Manager)
> **PDF:** Use case 2.4, p25 · **AI step:** §6.4 AI step · p26

### Before the demo
Opportunity **23463** (Software, EI analytics, 12-month subscription, renewal uplift 5%, discount tier *Tier 2 - 10% volume*) has no license keys, order reference or renewal. Quote **400129_v1** is Accepted. PO **4500098776** (portal) is **Received**, and Legal review **LR-23463-01** is *Pending*: the PO **will not book until Legal approves** (step 2.1). Presenter mode → Scenario 2 → scene 2.4a opens 23463.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Opportunity **23463** → Lam tab | "Software sells on a subscription: 12 months, 5% renewal uplift, volume discount tier." |
| 2 | **PO Intake Board** → channel **Portal** → **PO 4500098776** → drawer → **Run intake agent** → it lands in *Held* (about 15 s): *What the agent checked* → *Legal review LR-23463-01 is Pending: … (synthetic) Customer redline: 99.5% license-server availability … Booking waits for Legal (rule REL-SOFTWARE)*. Agent run: *Finished, needs a decision*. *Classic path:* Bookings → PO 4500098776 → **Run PO Intake Agent** → wait about 15 s → refresh | "The PO references the quote, but the customer redlined the service level, so it's non-standard terms. The agent doesn't book around Legal: it holds the PO and opens a Legal review task on the platform." [S2-UC2.4-14, S2-UC2.4-16, S2-AI-08] |
| 2.1 | Drawer → **Open booking** (PO 4500098776) → ribbon **Software** (pop-up) → **Legal approves LR-23463-01** → **Confirm** → card *Integration activity*: *Demo Control S2Action: Legal review LR-23463-01 Approved (version 400129_v1) … PO Intake Agent* → *PO Intake Agent Intake: Booked BK-23463-01 touchless* → *SAP CreateSalesOrder* | "Legal approves version 400129_v1 on the platform, and approval re-queues the PO to the agent. Nobody re-keys it." [S2-UC2.4-15, S2-UC2.4-16] |
| 2.2 | Back on the **PO Intake Board** → PO 4500098776 now in *Booked* → drawer (*Touchless*, 99%, SAP sales order requested) | "Booked once Legal approved, with an SAP software order. The ship-to is a fab code, so the agent notes there's no physical shipment." |
| 2.3 | Lam Demo → **Agent Actions** → open *PO Intake: PO 4500098776 -> Held*, then *PO Intake: PO 4500098776 -> Booked* (also *PO Intake: PO 4500098775 -> Booked* from Scene 2.3a): **AI Path** *AI*, **Model**, **Confidence** 0.99, **Latency (ms)**, **Prompt Version**, **Booking** BK-23463-01 | "Every agent decision on an Scenario 2 PO is a record: AI path, model, confidence, latency and prompt version, linked to the booking. The hold and the later booking are two separate decisions." [S2-AI-11] |
| 3 | Drawer → **Open booking** (**BK-23463-01**) | "Released with an SAP software order." |
| 4 | Opportunity **23463** → refresh → *License Keys*, *Order Reference* | "SAP's license server issued the keys for the 12-month term; they're on the opportunity." |
| 5 | *Renewal Opportunity* → open **24567** | "And the renewal was created at booking, not remembered later: 157,500 (5% uplift), closes 60 days before term end, contract starts the day after." |
| 5.1 | Quote **400129_v1** (from 23463 → *Quotes*) → **Studio** (shot 2.4-5.1): the same quote Studio as the tool quotes, line *Equipment intelligence analytics software* $150K | "Software is quoted in the same CPQ as the tools: same quote record, same Studio." [S2-UC2.4-02] |
| 5.2 | **Service Contract** tab (shot 2.4-5.2): *Service Start* **1/1/2027**, *Service End* **12/31/2027**, *Contract Months* **12**, *Payment Terms* **Net 30**, *Configurator Input & Result* *EI analytics software subscription: installed tool 21345 (Kiyo GX, Fab 1) via Fab 1 EI server; 12 months; renewal uplift 5%* | "The subscription term is on the quote: start and end dates, 12 months, Net 30." [S2-UC2.4-03, S2-UC2.4-04] |
| 5.3 | Studio → click the line → **Lam Pricing** tab (shot 2.4-5.3): *Covered Tool* **Installed tools: 21345 (Kiyo GX, Fab 1) via Fab 1 EI server**, *Equipment IDs* **21345**, *Contract Price Terms* **Subscription term 12 months; renewal uplift 5% (renewal opportunity 24567 at USD 157,500)** | "The subscription is for the customer's installed tools: the line names tool 21345. The term and the 5% renewal uplift are on the quote line." [S2-UC2.4-03, S2-UC2.4-04, S2-M-07] |
| 5.4 | Booking **BK-23463-01** (or Quote **400129_v1**) → ribbon **Software** (shot 2.4-5.4): card *Quotes with keys and order reference* 400129_v1 → order ref **880145**, keys **LISC098454**. Card *SAP order and entitlement*: SAP order 880145, quote 400129_v1, PO 4500098776, rule **REL-SOFTWARE**. No slot. Entitlement **ENT-23463-SW** with the keys and order | "The order reference and license keys SAP returned are on the quote version. There's no slot request: under REL-SOFTWARE software isn't slotted." [S2-UC2.4-08, S2-UC2.4-13, S2-M-04, S2-M-07] |

### Expected outcome
BK-23463-01 Released, 150,000; 23463 has keys `LISC…`, order reference and a renewal link; opportunity **24567** *"Software renewal 24567 - EI analytics software"*, Renewal, 157,500.

### Reset
Full reset: `opportunities` (clears keys, order reference and renewal link; deletes 24567), then `bookings`.

## Scene 2.4b [2.9] – Software: discount tier approval, Legal review, keys, entitlement and renewal (Order Manager / Software PM / Legal)
> **PDF:** Use case 2.4, p25

### Before the demo
Seed run. The software PO 4500098776 is in the inbox, and 23463 has tier 2 (10% volume). Steps 1–3 run from Quote **400129_v1** (no booking exists yet); steps 4–7 from the booking for PO 4500098776.

### Click path and talk track

| # | Click | Say |
|---|---|---|
| 1 | Quote **400129_v1** → ribbon **Software** (pop-up, shot 2.9-1): 23463, quote **400129_v1**, SW-TIER-1..3, TT-SOFTWARE | "Software is quoted in the same CPQ as tools, with term, discount tier and renewal uplift." [S2-UC2.4-02, S2-D-02] |
| 2 | **Route discount tier approval** → **Confirm** (shot 2.9-2): *SW-TIER-2 → Software Product Manager* | "Approval routes on Lam's software discount tiers." [S2-UC2.4-05, S2-D-06] |
| 3 | **Software Product Manager approves** → **Confirm** (shot 2.9-3) | [S2-UC2.4-05, S2-AI-08] |
| 4 | PO Intake Board → **PO 4500098776** → **Run intake agent** → **Open booking** → ribbon **Software** (shot 2.9-4): **Held**, *Legal review LR-23463-01 Pending*. *If Scene 2.4a already ran, this was steps 2.4a-2 and 2.4a-2.1: point at the recorded hold and approval in Integration activity instead of clicking again.* | "Modified service level, so a Legal review task on the platform. Booking and keys wait." [S2-UC2.4-14, S2-UC2.4-16, S2-AI-08, S2-AI-10] |
| 5 | **Legal approves LR-23463-01** → **Confirm** (shot 2.9-5; already done if Scene 2.4a ran): reviewer, decision *Approved*, approved version **400129_v1**, no commercial re-approval needed; booking **BK-23463-01** | "Reviewer, decision and approved version are recorded, then it books." [S2-UC2.4-15, S2-UC2.4-16] |
| 6 | Card *SAP order and entitlement* (shot 2.9-6): SAP **880145** (Software, **REL-SOFTWARE**, 400129_v1), entitlement **ENT-23463-SW** Active, keys **LISC098454** | "No slot for software. The order is released at booking, the license server returns the keys, and the entitlement is created from what was sold." [S2-UC2.4-13, S2-UC2.4-12, S2-UC2.4-08, S2-UC2.4-09, S2-M-07, S2-D-12] |
| 7 | *Integration activity* (shot 2.9-7): *LicenseKeys* … renewal **24567** $157.5K (5% uplift), quote **R24567_v1** | "The renewal opportunity and quote are created at booking with the agreed uplift." [S2-UC2.4-11, S2-M-05, S2-N-03] |

### Expected outcome
23463 is booked with keys on the quote and opportunity, entitlement Active, and renewal 24567 / R24567_v1.

### Reset
Seed run.

## Use case 2.5 – Revision of an approved quote (p25)
> **Lam asks:** Revise the approved quote inside and outside the guardrails, then a negotiation change that reopens deal approval.
> **Scenes:** 2.5a, 2.5b

## Scene 2.5a [2.5] – Quote revision inside vs. outside the approved guardrails (Sales Ops / approvers)
> **PDF:** Use case 2.5, p25

**Navigation:** Quote → **Studio** header → **Open Deal** or **Open Strategic Opportunity**. These buttons follow the quote's opportunity relationships and appear only when the corresponding link exists.

**Revision data:** Both **New version** and configuration-created revisions retain the existing lines' pricing method, override approver/reason, targets and price-round history, commercial context, unit and transaction linkage. Payment terms carry forward too. These are inherited data, not a new approval: the existing revision guardrails still apply. New products do not borrow another line's override evidence; complete their required pricing fields when applicable.

### Before the demo
**Straight-through demo: do not reset between Scenarios 1 and 2.** Scene **1.1c**, steps 6–7, creates **400123_v4** and sets it primary. Scene **1.4a** expands deal **70001** and carries forward its actual cost and approvals. Enter 2.5a with that current primary and approved deal scope, not the full-demo seed of v3 / 20M. Exact values depend on which earlier configuration and change-order steps were completed.

Presenter mode → Scenario 2 → scene 2.5a resolves the **current primary** in family **400123** on opportunity **23456**, whatever its version number, and opens **Studio**. After the usual Scene 1 versioning step, **Start revision** creates **v5**. Missing or duplicate primaries produce an explicit message instead of opening an older quote. Before a repeat rehearsal, capture the scene-entry primary, prices, explicit **Net 30** quote terms, approved deal value/cost, role snapshots and earlier approval history. The Treasury approval is answered on the in-app approval card (Teams also works).

**Standalone seed-only rehearsal:** a full reset before starting the entire demo gives v3 primary and deal 70001 Approved at 20M / Net 30. The same revision workflow works, but that is not the state after completing Scenario 1.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Current primary → **Studio** → **Start revision** | "The customer asks for a change after approval. We create the next numbered draft, keeping the primary unchanged." |
| 2 | On the **new draft**, which opens in Studio: click line 1 → **Lam Pricing** → raise **Offered Price** by 100,000 → save (Final Price and quoted Price Per Unit follow) → back on the draft, Studio → **Submit revision** → Agent run pane (about 10 s). *Classic path:* **Submit Revision** | "A higher price is inside every approver's guardrails: discount no higher, margin and value no lower. It's auto re-approved, nobody is asked." |
| 3 | Deal **70001** → Overview → refresh (**Approval history**) | "Gate status: auto re-approved, Business Development and Financial ADM approvals kept." The deal value is its scene-entry approved value plus 100K; for example, 40.8M becomes 40.9M. |
| 4 | Back on the **same draft**: *Payment Terms* = **Net 90** → save → Studio → **Submit revision** | "Now the customer wants Net 90. From the scene-entry Net 30 baseline, that's outside Treasury's guardrail of 60 days." |
| 5 | Deal 70001 → Overview → refresh: status In Approval, **Review & decide** (or Command Center → *Waiting for you*) | "Only Treasury is asked. Business Development and Financial ADM keep their approvals because their inputs didn't get worse." |
| 6 | **Review & decide** → approval card (route shows the kept roles) → **Approve** (Ctrl+Enter) → **Done**. Alternative: Teams → approve as Treasury → deal 70001 → refresh | "Approved. The deal now carries Net 90, and the quote records who approved the revision." |
| 7 | Approved **draft** → Studio → **Set primary**. *Classic path:* **Set as Primary** | "Now this version is the version that books." |

**Rule:** an approval stays valid while every input its role watches is no worse than what it approved: discount ≤, margin ≥, deal value ≥, payment days ≤. **Submit revision** (ribbon: **Submit Revision**) remains available on saved non-primary versions regardless of version number, so submit before **Set primary**. Start the revision **before editing the price**; editing the primary directly does not turn it into a draft. **Start revision** uses the existing **New version** copier and opens the new draft in Studio. The original **New version** action remains available; service-quote actions and approval/booking rules are unchanged.

**Repeated runs:** Scenario 1 shares opportunity **23456**, quote family **400123**, and deal **70001**. The dynamic scene link follows their latest primary, not the highest draft. Previously approved values and terms are not reset: exact totals depend on the current approved baseline, and Net 90 will not reopen Treasury if Net 90 was already approved. An isolated 2.5a reset must restore its captured **scene-entry checkpoint**, preserving the primary established earlier, expanded membership, cost, valid earlier approvals, bookings and slots. Remove only the 2.5a rehearsal effects. Do not replace the deal with the 20M seed or clear earlier-scene approval history. Explicitly restore **Net 30** on retained family versions; blank terms are not an equivalent reset.

### Expected outcome
| Step | Deal 70001 | New revision (normally 400123_v5 after Scenario 1) |
|---|---|---|
| Price +100K | Approved at scene-entry value +100K, *"Auto re-approved … Within approved guardrails"* | Approved by *auto (within approved guardrails)* |
| Net 90 | In Approval → Treasury only → Approved, payment terms *Net 90* | Approved by the Treasury approver |

### Reset
Use the full reset only when restarting the entire demo. For an isolated 2.5a rehearsal, obtain shared-instance approval, close quote/deal forms without saving, and restore the captured scene-entry checkpoint described above. Preserve referenced quote versions and their slot/order links; reset their rehearsal prices/terms explicitly where needed. Verify the current primary, all quoted/offered/final prices, Net 30 on quote and deal, the earlier approval snapshot/history, and the absence of 2.5a-only approvals before resuming.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Submit revision** (Studio) / **Submit Revision** (ribbon) button | On a primary, use **Start revision** first, then edit/save the new draft and submit it before **Set primary**. An unsaved quote must be saved first. Refresh if the form still shows stale status. |
| *"no earlier version … to compare with"* in the Integration Log | The quote is a v1 with no other version under the same opportunity. |
| *"is not under a deal"* | The quote's opportunity has no *Deal* link (use 23456/400123). |

---

## Scene 2.5b [2.10] – Revisions of the approved refurb quote: inside, outside and second round (Sales Ops / approvers)
> **PDF:** Use case 2.5, p25

### Before the demo
Seed run. 400134_v1 is Accepted, deal **70004** is Approved $6.0M, Net 30. Presenter mode scene 2.5b opens Deal **70004**.

### Click path and talk track

| # | Click | Say |
|---|---|---|
| 1 | Deal **70004** → ribbon **Rules & Revisions** (pop-up, shot 2.10-1): card *Quote revisions on this deal* for 400134, cards *Guardrail tolerances*: GR-DEALVALUE 2% (Refurbished & Upgrades BD), GR-MARGIN 0.5 pt (Financial ADM), GR-TERMS 15 days (Treasury) | "We start from the approved 2.1 quote. Guardrails and material-change rules are configured records with tolerances and owners." [S2-UC2.5-01, S2-UC2.5-05, S2-UC2.5-06, S2-V-04] |
| 2 | **Revision inside guardrails** → preview → **Confirm** (map 2.10-2): **400134_v2** $5.95M Net 45, change text vs v1, *approved by auto (within approved guardrails)* | "A new governed version, the change recorded against v1, and inside every tolerance, so it's re-approved automatically." [S2-UC2.5-02, S2-UC2.5-03, S2-UC2.5-16, S2-M-14] |
| 3 | **Second round outside guardrails** → **Confirm** (map 2.10-3): **400134_v3** $5.7M → deal **In Approval**; only Refurbished & Upgrades BD and Financial ADM asked | "The second round re-prices the quote and changes the approved deal, so the deal reopens. Only the affected approvers are asked." [S2-UC2.5-12, S2-UC2.5-15, S2-UC2.5-16, S2-V-03] |
| 4 | **Approve next pending role** twice, then **SAP cost check** → **Confirm** (map 2.10-4): *cost changed → reopened*, with the current difference and margin displayed on deal 70004 | "Cost is pulled again from SAP S/4HANA. The difference goes to Refurbished & Upgrades BD and Finance." [S2-UC2.5-13, S2-UC2.5-14] |
| 5 | Scroll (map 2.10-5): revision table and guardrail tolerances side by side | "Inside, outside and negotiation revisions each ran separately." [S2-UC2.5-16, S2-D-06] |
| 6 | **Approve next pending role** → wait for it to record → repeat only for any remaining pending role → card *Approval trail on 70004* (map 2.10-6): deal 70004 **Approved $5.7M**, every approval with role and time | "The trail shows who approved what, for which version." [S2-UC2.5-15, S2-M-01] |
| 6.1 | Strategic opportunity **90001** → ribbon **Scenario 2 Measures** (map 2.10-6.1): KPIs (variants with every stage done, forecast published, touchless POs, re-approval time, approvers engaged again, re-keyed fields, unlinked records / imports). *Every variant through the governed flow*: one row per transactional opportunity under 90001, with quote/approval, slot or *Not slotted (REL-SOFTWARE)*, booking, SAP order with quote version, PO and release rule, forecast published, booked value | "These are the Scenario 2 measures, computed live from the records. Each variant goes through the same governed flow. Where a stage doesn't apply, the rule says so: software isn't slotted." [S2-M-01, S2-M-03, S2-M-08, S2-M-09, S2-V-01, S2-UC2.4-13] |
| 6.2 | Scroll (map 2.10-6.2): *Transaction type sets the information required*: each TT rule, the fields it requires, the value on each opportunity and the gate. *Approval thresholds* (quote and deal, by variant). *Guardrails and material-change rules* (GR-*, MC-CONFIG / MC-VALUE / MC-TERMS with tolerance and owner) | "The transaction type decides what's required, and the gate checks it. Approval thresholds, guardrails and what counts as a material change are configuration records Lam owns, not code." [S2-D-02, S2-D-06, S2-UC2.5-05, S2-UC2.5-06, S2-V-04] |
| 6.3 | Scroll (map 2.10-6.3): *Booking packet vs threshold*: each Scenario 2 PO, value vs BOOK-THRESHOLD (< USD 50M), checks run, packet built by the agent. *Every intervention and its recorded reason* | "Below Lam's booking threshold the agents build and validate the packet with no manual preparation. Every intervention has its reason recorded." [S2-AI-07, S2-AI-10, S2-M-13] |
| 6.4 | Scroll (map 2.10-6.4): *Revisions*: 400134_v2 inside → auto re-approved, 0 approvers. 400134_v3 and the SAP cost change outside → affected approvers engaged again (Refurbished & Upgrades BD, Financial ADM). Read the measured elapsed time live | "Inside the tolerances, no approver is interrupted. Outside, only the affected approvers are asked again. The timing shown is computed from this run." [S2-M-14, S2-M-15, S2-UC2.5-10, S2-UC2.5-14] |
| 6.5 | Scroll (map 2.10-6.5): *Re-keying, unlinked records and spreadsheets*: carried fields re-keyed by a person **0**, unlinked **0**, spreadsheet imports **0**. *Disclosure*: Configuration (no code) · Integrated products (SAP S/4HANA, Kinaxis, Workday Adaptive, Icertis, Informatica MDM, ComplianceQuest, Equipment Intelligence, with logged calls) · Custom development (integration service, agents, record pages) | "Target zero: nothing re-keyed, nothing unlinked, no spreadsheets. And here's what is configuration, what is an integrated product and what is custom development, reported separately." [S2-M-10, S2-M-11, S2-M-02] |
| 6.6 | Back on Deal **70004** → ribbon **Rules & Revisions** → scroll (map 2.10-6.6): revisions v1/v2/v3 and the **Material change rules** card (MC-CONFIG, MC-VALUE, MC-TERMS) | "The material-change rules: a configuration change re-runs SAP VC and the slot. Value or terms beyond the tolerance re-open the affected approvals." [S2-UC2.5-06, S2-V-04] |
| 7 | Use the approved slot **CTL-610201** and SAP **9622633** from 2.1; do not request another slot. Deal **70004** → **Rules & Revisions** → **Configuration change on a revision** → preview → **Confirm** → wait for completion (map 2.10-7). New primary **400134_v4** in runbook order, with change text *process kit changed to conductor etch 130 nm chemistry (customer request, no price change)*. Price and terms carry from v3 (**$5.7M / Net 45**); expected auto re-approval if still within the approved guardrails. Slot **CTL-610201** moves to v4 and is re-committed; read its new ship date and Kinaxis reference live. Existing SAP **9622633** updates to v4, REL-SYSTEM, **no second order**. Logs: *SubmitDeal* → Kinaxis *SlotRequest* → SAP *ChangeSalesOrder* | "A configuration change is a material change under rule MC-CONFIG. The revision is re-approved, the slot request is moved to the new version and re-committed in Kinaxis, and the existing SAP order gets a change, not a duplicate." [S2-UC2.5-07] |

### Expected outcome
After performing this scene: deal 70004 Approved with v2/v3/v4 present (v4 primary, configuration change), the approval trail on screen, slot CTL-610201 on v4 and SAP 9622633 changed (one order). These revision outcomes are expected, not claimed as already verified.

### Reset
Seed run. It deletes later 400134 versions and restores 70004 to Approved $6.0M. It does not delete Scenario 1's 400127 versions or its linked SAP order.

---

### Orchestrator actions
1. Add `provision\seed_ext\s2.py` to the reset pack. In this session it now also clears pollution left on the 400131/400132 lines by the results-pricing generator.
2. Redeployed the integration with `ext\s2.py` (new actions `evalReturn` and `revConfig` with the Kinaxis re-commit → SAP ChangeSalesOrder chain; net tool requirement now on 90001; Reset 23466 also clears acceptance/outcome/RMA). No further deploy is needed.
3. The Scenario 2 console (`lam_/html/gap_s2_variants.html`) is retired from the demo: every Scenario 2 step now starts from a record. It stays in the solution, unlinked, as a hidden fallback until sign-off. The record pages are `quote_refurb_upgrade`, `net_tool_requirement`, `asset_upgrades`, `asset_evaluation`, `booking_software` and `deal_rules_revisions` (all `lam_/html/`, shared `s2kit.js`), launched by the ribbon buttons in `lam_/scripts/s2.js` and the **Upgrades** / **Evaluation** tabs on the Customer Asset form.

### Checks after Full reset (Scenario 2)
| Check | Expected |
|---|---|
| Bookings list command bar | No rows selected: **Run PO Intake Agent** and **View Intake Board**. Rows selected: **Run PO Intake Agent** (runs on the selection). If either is missing on the demo PC after a publish, clear the browser's site data for forge-lam.crm.dynamics.com (cached command metadata) and sign in again. |
| Quick Find on Opportunities, search *23468* | Dedicated Scenario 2 opportunity 23468 found by Lam Opportunity ID (open opportunities only) |
| Tool 21345 → As-maintained 3D (or Quote 400128_v1 → **As-maintained 3D**) → *Show proposed upgrades* | ESCs red, *Locked: needs a Kiyo GX_4*; rev C vs Teamcenter rev D banner |
| PO 4500098776 / LR-23463-01 | *Received* / *Pending*; 23463 has no keys, order reference or renewal 24567 |
| Tools EV-23469 / EV-23464 / EV-23466 → Evaluation tab | Dedicated buy-out: 23469, 400135_v1 Accepted $9.9M, 4500099136 Received, signed ACC-23469-01, Passed / Buy-out, Lam-owned; historical 4500099135 / BK-23469-01 zero. 23464/23466 branches unchanged; 23466 Upside, slotting and shipping Pending |
| Deal 70004 → Rules & Revisions | Only 400134_v1; Approved $6.0M, Net 30 |
| Strategic 90001 → Net Tool Requirement → Recompute | 2027-Q3 Conductor etch 130 nm Fab 1: 3 required − 2 reused (23460 and 23468) = 1 new |
4. Verify **EV-23469 → Reset this evaluation** uses `s2eval` and targets only the dedicated 23469 buy-out baseline, not Scene 1 records. Use `python provision\prepare_s2_eval.py --org https://forge-lam.crm.dynamics.com` for the one-time preview; `--apply` provisions only an unused chain, while `--reset --apply` explicitly replays it. Both writes require shared-instance approval. Do not use the broad Presenter **Reset Scenario 2 / Reset demo** mid-sequence.
5. Verify the buy-out rerun from PO Intake Board is idempotent and the live strategic roll-up increases by $9.9M only once.

## Scenario 3 – Service-only deal (PDF p29–35)

## Use case 3.1 – Service contract for installed tools not under contract (p31)
> **Lam asks:** Two tools leaving warranty and one uncovered: sell a configurable contract from the account 360 through quote, approval, legal review, signature and activation.
> **Scenes:** 3.1a, 3.1b

## Scene 3.1a [3.1] – From Account 360 to service contract (Account Manager / Services Finance / Legal / Treasury / Contract Manager)

**Console navigation:** Account → **Service Coverage (Account 360)** → **Service Contract Console** (top right). This opens a pop-up on **Installed base**, using the current account and coverage as-of date. Switch tabs inside the pop-up for **Services CIDs & references**, **Contract trace**, **Renewal**, **Portfolio** and **Strategic (services)**. Customer data is scoped to the account; Portfolio is shared reference data. Close the pop-up to return to the coverage page, which refreshes automatically.

**Find created records (slide 360):** On **Service Coverage (Account 360)**, click **Services deals & opportunities** directly below the coverage summary to expand the list; click the heading again to collapse it. It starts collapsed to save space. The list persists across page visits and shows this account's actual Deals, Opportunities (CIDs), selected tools and Quote versions, newest first. Click the numbered button to open its record; **Refresh list** reloads it without creating anything. Numbers are assigned from the next free value, so do not search only for the slide's example Deal 70004. Create the services opportunity only once across slides 359 and 362; use its existing Quote link to continue.

**Labor and PM kits (slides 364-370):** In **Configure service** → **Additional quote lines**, select **Include field-service labor** (120 hours at $185) and **Include PM spares kits** (4 at $6,500). These are optional and initially unchecked. Show the bundle-rule checks before clicking **Configure & price** once. The existing $3,967,200 Fleet Matching lines plus $22,200 labor and $26,000 kits produce five quote lines totaling **$4,015,400**. Reopening the dialog restores these selections and amounts; reconfiguring replaces the lines instead of appending duplicates. Deselecting an extra removes it on reconfiguration. Slide 370's Accepted v2 is a later-state illustration, not an instruction to create another revision at this point.

**Revenue synchronization:** After configuration completes, CID estimated revenue and its forecast include labor and kits as well as the fixed service fee. Deal estimated revenue rolls up all of its CIDs, so it matches this quote when there is only one CID. The fixed-service cost, margin and discount calculations are unchanged; no labor or kit costs are assumed. For a Draft quote configured before this fix, reopen **Configure service**, retain the saved choices and click **Configure & price** once to synchronize the existing records. No new revision is required.

**Stay on the latest revision (slides 376-381):** Open the current quote's **Proposal** or **Contract Desk** tab. Expand **Quote history & documents** to see proposals, quote-release evidence, saved notes/documents, pricing/check evidence and integration events across this quote family, labelled by their original version. Saved documents can be downloaded without reopening V1. **Refresh history** is read-only. Proposal narrative carries forward as a **Draft narrative from V1** (or the latest earlier version with narrative); its priced table uses the current quote's lines and payment terms. Review inherited prose for old prices, scope or terms, then use **Regenerate** before release. Earlier quote/proposal release states are not inherited. Existing revisions also show the inherited draft preview without changing saved records; new service revisions persist the draft after pricing. The Contract Desk **Quote document** opens in **Detailed** mode automatically; **Summary** remains available. Keep the two Quote Approver and Deal approval gates distinct, including the Treasury-only reroute for a payment-term change.

**Customer acceptance and agreement navigation (slides 389-391):** Generate or regenerate the customer proposal before acceptance, not after. **Customer accepted** starts Icertis contract assembly/e-signature followed by SAP service contract, service order and customer project creation; it does not require another proposal generation. Once the quote is Accepted, its linked agreement is **Executed**, and all three SAP references have returned, the **Studio** header shows **Open Agreement: [actual contract number]** beside the existing relationship links. Open that agreement to continue on **Lam Contract** / **Contract Desk**. The link stays hidden while signing or SAP creation is incomplete. An agreement in **Estimate** is expected here: activation and the clean-booking checklist come later. Refresh the quote after integration completion if it was already open.
**Entitlement navigation (slide 396):** After activation, open the agreement's **Contract Desk** and scroll to **Entitlements**. Each entitlement name is a hyperlink to its own D365 entitlement record; dates, state and approved exceptions remain visible in the list.

**Sequential deal approvals:** After recording a decision, use **Review next approval** to continue in the same card when another role is pending. The card waits for the recorded backend result, without an extra post-decision delay; backend failures remain visible and do not display a successful approval.

**Quote Approver in Studio:** After Deal approval, click **Release to customer** directly on the configured service quote's **Studio** tab. This submits the same Quote Approver release as Contract Desk, with the same backend checks and progress/error reporting. Wait for successful release before **Customer accepted**. The release button disappears once the quote is released and **Customer accepted** becomes the primary action. **Contract Desk** remains a separate shortcut to the tab on that same quote for details; no separate application is required.

**Scene 3.2c navigation:** Presenter opens **Agreement 345346 → Contract Desk** directly. This is the embedded tab on the agreement, not the standalone Contract Desk page. If the agreement does not exist, the scene asks you to complete Scene 3.2b instead of opening a page without record context.

**Deal approval from an agreement:** In **Contract Desk**, **Approve deal** sits between **Receive negotiated change** and **Execute in Icertis**. It opens the existing approval card for the deal linked through that agreement's accepted quote and opportunity. Wait for the pending role to appear, choose **Approve**, then **Done**; Contract Desk refreshes without navigating to the deal. The normal approval sequence and Icertis execution gate remain unchanged.

**Fast demo approvals:** On the **Deal approval** card, **Approve all roles (Demo)** records decisions for all remaining roles in the current route, in order, without repeated clicks. Each decision uses the normal approval workflow and includes a demo marker plus any entered comment. The card waits for the next role and shows success only when the deal is approved. A failure, rejection or changed route stops the shortcut and retains approvals already completed; review the card before retrying. Normal **Approve**, **Reject**, Teams decisions, quote release and contract execution remain separate and unchanged. Keep this card open until processing finishes.

**Quote to agreement:** On any quote's **Contract Desk** tab, the buttons beneath the Quote Approver actions follow the actual relationships, not scenario numbers. **Open Source Agreement** returns to the existing agreement recorded on the quote's CID, including before a renewal agreement is created. **Open Agreement** opens the agreement linked directly to the quote, including while execution is in progress. Both buttons appear when the source and new agreements differ; the same agreement is never shown twice. If neither relationship exists, the card explains that no related agreement exists yet.

**Agreement to console:** On the agreement's **Contract Desk** tab, click **Service Contract Console** in the contract header. It opens a dialog directly on **Contract trace** for that agreement, scoped to its service account, so you can review activation, SAP references and entitlements without navigating back to the account.

**CoC Optimization creation (slide 429):** Scan coverage, select only the intended tools, and choose **CoC Optimization (results-based)** in the selection toolbar before **Create services opportunity**. Creation now runs the existing default cost model automatically after setting the contract term, including 1,000,000 RF-minutes/year, the applicable customer/catalog rate and the model's default features. It waits for pricing before returning success and record links. **Configure service** remains available to adjust the model afterward. Fleet Matching and Spares Forecast creation are unchanged. If default pricing fails, use the returned existing quote link and retry **Configure service** rather than creating duplicate records. Existing unpriced quotes are not changed by this update.

> **PDF:** Use case 3.1, p31 · **AI step:** §7.4 deal desk agent · p34

### Before the demo
- Reset: `python load_seed.py --org https://forge-lam.crm.dynamics.com --only services` (see Reset below). Then account **Customer 1 APAC Ltd.** (100245) has no services deal, no contract 4568xx, and the tools show no coverage until they are scanned.
- **Start from Presenter mode:** Command Center → **Present** → Scenario 3 (press **3**). The light should be *Ready* (deal 70002 Draft); scene 3.1a opens the account **Customer 1 APAC Ltd.**
- The approvals are answered on the in-app approval card (**Review & decide**); Teams works as an alternative (Services Finance, Services BD Executive, Legal, Treasury).
- The demo date is "today" for the coverage scan. Tool 23435's warranty ends 2026-12-31, and contract 86501 on tool 64567 ends 2027-03-31.
- **Numbers:** deal 70003 and quotes 400131–400133 belong to Scenario 2, so the services engine takes the next free numbers. In the verified run that was deal **70004** / quote **400311** → contract **456800**. Where this scene says 70003 / 400131_v1, read the number off the screen or just say "the deal" and "the quote".
- **Totals:** 64567 joins 456800 **from 2027-04-01**, because 86501 covers it until then. The service net is the workbook's **$3,967,200** (tools 23435, 64567, 567658). The quote total including labour and kit is **$4,015,400**, which is what the customer PO must carry.
- After a quote revision, wait about **30 s** before **Submit for approval**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Account **Customer 1 APAC Ltd.** → tab **Service Coverage (Account 360)** → **Scan coverage** (the run card shows progress; the map refreshes) | "Account 360 checks every installed tool against its warranty and its contracts. Two tools come out of warranty on 31 December: 23435, and 64567, which also has contract 86501 until 31 March, so its renewal is due. Four tools are uncovered and one is not installed. A warranty that is ending is a source of services opportunities. 456743 is a spares contract: from 1 January 2027 it gives contract parts pricing and a machine-down break-fix entitlement on 21345, not a full service contract." [S3-UC3.1-01, S3-UC3.1-04, S3-D-02, S3-D-03] |
| 1.1 | Presenter → Scenario 3 → *Services contract console* (web resource **lam_/html/gap_fix3_console.html**) → tab **Installed base** (shot 3.1-1.1): Customer 1 tools with fab **300145 - Customer 1 Fab 1**, warranty end and coverage; **23435** and **64567** *Warranty ending 2026-12-31* (64567 also *contract 86501 ending 2027-03-31*); *Contracts ending / renewals due*: 86501, 456743, 456800, 456744 | "Two tools are coming out of warranty and one contract is coming to an end. These are the sources of this year's services opportunities." [S3-UC3.1-04, S3-D-01, S3-D-02, S3-D-03] |
| 1.2 | Console → tab **Strategic (services)** (shot 3.1-1.2): strategic opportunity **90007** *Customer 1 Fab 1 services program (Fleet Matching + spares, 3 years)*, $18M, stage **Commercial / Negotiate**, gates (Payment terms, Proposal ID), no equipment lines, transaction **CID 12360** created from it | "A services pursuit big enough to be strategic runs as a services-only strategic opportunity: five stages without Resourcing, DTOR or PTOR, with the remaining commercial gates and financial approvals preserved, and no tool lines. Each year's contract opens as a transaction opportunity under it." [S3-V-04] |
| 1.3 | Click **90007** → opportunity form (shot 3.1-1.3): BPF *Lam Strategic Opportunity* at **Commercial / Negotiate**, the stage gates to pass, transaction **CID 12360 – Fleet Matching year 1 (from strategic 90007)** $6M | "The services-only strategic opportunity is a normal D365 opportunity on the Lam strategic process, and its transaction opportunities feed the forecast." [S3-V-04, S3-V-05] |
| 2 | (Optional) **Clear** the selection → tap only **12545** (DOWN; it is left out of the default pick) → **Create services opportunity**. Do not add 12545 to the default pick: the engine then leaves it out but still creates a deal for the other tools, and step 3 creates a second one. **54645** (Not installed) is greyed out and cannot be picked on this tab. | "The engine refuses the tool that's down: it needs a billable inspection first. The tool not yet installed can't even be picked: it gets its warranty at installation." |
| 2.1 | **Customer 1 APAC Ltd.** → tab **Service Coverage (Account 360)** (shot 3.1-2.1). Show the ring (installed base, % covered), the tool cards (Covered / Under warranty / **Warranty ending** / Uncovered / Down) with tool, PM and fab attributes, and the Contracts strip | "One view of the installed base: which tools are covered, by which contract and until when, which warranties are ending, and which tools are down. A warranty ending is an opportunity source, alongside the warranty-end sweep and inbound requests." [S3-V-04, S3-V-05, S3-UC3.1-04, S3-UC3.1-08, S3-D-05, S3-D-07] |
| 2.2 | Tick uncovered tools, then **Scan coverage** → *Create deal* | "Pick the tools, scan, and the deal and CID are created with those tools already on them. Down tools are excluded from the default pick." [S3-UC3.1-11, S3-UC3.1-13, S3-SE-02] |
| 2.3 | Account → **Service Coverage (Account 360)** → **Services deals & opportunities** → latest row for tools **23435 / 64567 / 567658**. Click **Opportunity (CID)** for the new services opportunity, or **Deal** for its parent deal (shot 3.1-2.3). Read the actual numbers from the buttons; the slide's CID **12350** / Deal **70004** are examples. | "The CID is opened by Services BD and the services pipeline rolls up into the services forecast." [S3-V-10] |
| 2.4 | Open **CID 12361** *Spares Forecast Contract (Customer 4 Singapore fab ramp)* (shot 3.1-2.4): **Customer 4 Foundry** (the Scenario 1 new customer), fab **C4-FAB-S1**, Services, $1.2M, Lam Transactional process at Research | "The new customer from Scenario 1 gets a services opportunity for its fab ramp as soon as it exists, in the same pipeline." [S3-D-04, S3-V-05] |
| 3 | **Clear** → tap only **23435, 64567, 567658** (filter *Needs action* helps) → **Create services opportunity** → in the run card click the **Quote** chip | "One click creates the services deal, the CID opportunity linked to the tools, and a draft quote." |
| 4 | Quote **400311_v1** → **Studio** → **Configure service** → dialog: the six standard Fleet Matching features are preselected (*Predictive Maintenance Alerts, Consumable parts, Non-consumable parts, Preventive Maintenance, Dextro Cobot, EI*); tick the optional *Etch rate within ±0.5%* and *Tool uptime >90%* (leave *Uniformity ±0.25%* unticked); agreed start **2027-01-01**; **Co-term** on; Net 30; add the clause *"Uptime credit of 5% of the monthly fee for each point below 90%"* → **Configure & price**. *Classic path:* ribbon **Configure Service** | "Guided configuration: the six standard features of Fleet Matching are preselected, and the customer picks two of the three optional ones, each priced. Co-terminus with the existing contracts, so everything ends on 31 December 2027." [S3-UC3.1-08, S3-D-05] |
| 5 | Studio → lines and KPIs (*Margin*) → *Detailed waterfall ›* (**Lam Version & Pricing** tab, Price Waterfall section) | "Per tool: 23435 and 567658 from 1 January; 64567 starts 1 April, the day after contract 86501 ends, so it's priced for 9 months, not 12. That's 16 PMs (6 + 6 + 4), which earns a 5% volume discount. Plus field service labor, 120 hours at $185 billed as used, and a PM spares kit, 4 at $6,500. Total 4,015,400; the Fleet Matching lines are at 37.3% margin against a 35% floor." [S3-UC3.1-13, S3-UC3.1-17, S3-D-21] |
| 5.1 | Quote **400311_v2** → **Studio** (shot 3.1-5.1): versions 400311_v1 → **400311_v2** (Accepted), list $4.66M, net $4.02M, effective 2027-01-01..2027-12-31; lines 1–3 Fleet Matching per tool (64567 at 28.7% off list = 9 of 12 months), line 4 **Field service labor (T&M) × 120**, line 5 **PM spares kit × 4** | "Labor and the spares kit are lines on the same quote, and the shorter period for 64567 is prorated on its line." [S3-UC3.1-13, S3-UC3.1-14, S3-UC3.1-16, S3-UC3.1-17, S3-V-06] |
| 4.1 | Same dialog → **Bundle rules** panel: *BR-Q3 Tool uptime guarantee (>90%) requires EI analytics – Satisfied (EI standard in Fleet Matching)*. Exception: set **EI analytics** to *No EI analytics* → **Inconsistent**, *Configure & price* disabled → **Fix** restores EI. With *No EI* and uptime unticked, the uptime option is **Locked** (shots 3.1-4.1a–c) | "The services portfolio carries bundle rules. An uptime guarantee is measured and credited from EI tool data, so it can't be sold without EI analytics. The configurator flags it, blocks pricing and offers the fix, and the Service Contract Engine checks the same rule again, so an API call can't skip it." [S3-D-06] |
| 6 | Studio → *Icertis terms check* card. *Classic path:* tab **Service Contract** → *Icertis Result* | "Icertis checked our terms against the standard template: the uptime credit is a high-risk deviation and goes to Legal." |
| 7 | Agent run pane (opened by Configure) → *Agent decisions*: Deal Desk card → **Accept** (or **Modify** with a note). Then Deal **70004** → **Overview** → *Deal desk · AI summary* → **Show all**. *Classic path:* **Lam** tab → *Deal Desk Summary* | "The Deal Desk agent summarizes margin, coverage, the overlap it avoided and the risks, and proposes the approval path: Services Finance → Services BD Executive → Legal." Add: "It's a recommendation: the deal desk analyst accepts, modifies or rejects it, and the reason is kept with the agent's output." [S3-AI-01, S3-AI-02] |
| 8 | Deal **70004** → Overview → **Submit for approval** → **Review & decide** → approval card → **Approve** → **Done**; repeat **Review & decide** for each approver in turn. Alternative: approve in Teams in order | "Approvals go in the configured order, one at a time." [S3-C-08] |
| 9 | Quote → Studio → **Configure service** again, payment terms **Net 90** → **Configure & price** (this creates **400311_v2**) → Deal **70004** → Overview → **Submit for approval** | "The customer wants Net 90. The deal reopens, but only Treasury is asked: the earlier approvals are still within their guardrails." [S3-V-06] |
| 9.1 | Quote **400311_v2** → tab **Proposal** (shot 3.1-9.1). Show the value model (uptime / cost-of-downtime), collateral **KB-3101/3102/3103**, the AI proposal draft, the *Quote Approver* pill and "Cost model: native D365 + SAP cost (integrated)" | "The proposal carries the value story, approved collateral and an AI-drafted response; the cost model comes from SAP cost data, so margin is real." [S3-V-08, S3-V-09, S3-UC3.1-16, S3-UC3.1-17, S3-K-01, S3-K-02, S3-K-04, S3-AI-02, S3-C-02] |
| 9.2 | Tab **Contract Desk** (shot 3.1-9.2). The lines show the pricing model, effective dates and price source (customer price band **CP-100245-…** with its expiry). Revision v2 has payment terms **Net 90** → *Submit deal*: only **Treasury** is re-routed, while Services Finance, BD Exec and Legal are kept | "A change in payment terms re-routes only to the approver it affects. The other approvals stand." [S3-UC3.1-20, S3-UC3.1-21, S3-UC3.1-25, S3-UC3.1-26, S3-UC3.1-E03, S3-UC3.1-E05, S3-D-08, S3-D-09] |
| 9.3 | **Checks** panel (shot 3.1-9.4): scope overlap (64567 starts 2027-04-01 after base 86501 ends) and the price-band check, each raising an alert to the owner, kept on the record. Tool / PM / fab attributes come from the installed base | "Overlaps and out-of-band prices are caught on the quote, the owner is alerted and the exception stays on the record." [S3-UC3.1-19, S3-UC3.1-E02, S3-UC3.1-E04, S3-D-15] |
| 9.4 | **Documents**: Summary and Detailed quote docs (shots 3.1-9.5, 3.1-9.6) with tool, PM and fab attributes per line | "The customer document is generated from the lines, in summary or in detail." [S3-UC3.1-27, S3-UC3.1-28] |
| 9.5 | **Pricing steps** (shot 3.1-9.7): relabel / reorder a step, save, show the lines recalculate; then *Restore defaults* (the reset also restores them) | "The pricing waterfall is configuration, not code." [S3-UC3.1-19] |
| 9.6 | **Approval rules** (shot 3.1-9.9): margin, payment-terms, deal-size and region thresholds and who each routes to; Net 90 brought in Treasury | "Thresholds decide who approves; changing a rule is a setting." [S3-UC3.1-27, S3-UC3.1-E06, S3-D-15] |
| 9.7 | Set extra discount **5%** → margin falls to **34%** and the deal re-routes (shot 3.1-E07). Show the margin alert (shot 3.1-E04), then reconfigure with 0% | "Push the discount past the margin floor and the approval path changes immediately, with an alert." [S3-UC3.1-E04, S3-UC3.1-E07, S3-D-15] |
| 9.8 | **Proposal** → AI answer check (shot 3.1-9.10): **31/31** questions matched in **6.4 s**, release gate shown | "The AI drafts every RFP answer from approved content and nothing goes out until the Quote Approver releases." [S3-AI-03, S3-AI-04, S3-AI-05] |
| 9.9 | Approved answer captured as **KA-332263** (shot 3.1-9.11) | "Each approved answer becomes reusable knowledge." [S3-K-03] |
| 9.10 | Try **Accept**: it is refused with "Awaiting Quote Approver release". Click **Release** as *Mei Lin (Quote Approver)*. The quote locks, then **Accept** → the contract is assembled and executed in Icertis: **456800**, Net 90, ICM-43661, SAP 4100091261 | "Nothing reaches the customer, or becomes a contract, until the Quote Approver releases it. After release the quote is locked. Accept assembles the contract from the quote lines, per tool and per date." [S3-V-12, S3-SE-03, S3-UC3.1-31, S3-UC3.1-32, S3-UC3.1-33, S3-UC3.1-E09, S3-D-13, S3-C-03] |
| 10 | **Review & decide** → approve as Treasury → quote → Studio → **Customer accepted**. *Classic path:* Teams for Treasury; ribbon **Accept & Send to Icertis** | "Customer accepted. Icertis assembles the contract and runs e-signature, then SAP creates the service contract, service order and customer project." |
| 11 | Quote → *Agreement* link → contract **456800** (tab **Lam Contract**, Integration Log grid) | "The contract is in D365 as a Field Service agreement, in Estimate, carrying the Icertis ID, the S/4 contract and the legal review." |
| 11.1 | Agreement **456800** → tab **Contract Desk**. Show the events (Icertis executed, SAP service contract). Click **Activate**: it is refused because the checklist is incomplete | "Executed is not active. Activation waits for a clean booking." [S3-UC3.1-35, S3-V-14, S3-D-14] |
| 11.2 | **Receive PO** *PO-C1-88120* with no contract reference: **Held** (shot 3.1-11.1) | "A PO without our contract reference is held, not booked." [S3-UC3.1-36, S3-UC3.1-E10, S3-C-04] |
| 11.3 | Set the activation trigger to **On PO received**, lead 120 days. **Receive PO** *PO-C1-88121*, ref 456800, **$4,015,400**: matched → contract **Active** → SAP activation | "The activation trigger is set per contract: on start date, on signature or on PO. Here the matching PO activates the contract." [S3-UC3.1-41, S3-UC3.1-E11, S3-V-15, S3-D-16, S3-C-05] |
| 11.4 | **Booking check** → scroll (shot 3.1-11.2): **Services clean booking checklist: Passed** (accept, deal, release, Icertis, legal, SAP, PO ref, PO amount, revenue deferral flagged). Three entitlements: ENT-456800-23435, ENT-456800-567658 and **ENT-456800-64567 from 2027-04-01**, with the approved exceptions | "Every check is visible, and each entitlement shows the exceptions that were approved and by whom. A tool already under contract joins when its old cover ends, never double-covered." [S3-V-16, S3-V-17, S3-SE-04, S3-UC3.1-E13, S3-UC3.1-E15, S3-D-17, S3-D-19, S3-C-07] |
| 12 | Agreement → **Activate Contract** (ribbon, or the button on the agreement's **Overview** tab) | "Activation creates one entitlement per tool. They wait until the agreed start date: 1 January, and 1 April for 64567." |
| 12.1 | Customer Service Hub → **Entitlements** → **ENT-456800-23435** (shot 3.1-12.1): Customer 1 APAC Ltd., start **1/1/2027**, end 12/31/2027, status **Waiting**, entity type **Case**, 100 terms | "The entitlement is the standard D365 record that case management and Field Service work orders check. It waits and turns active on the agreed start date, not at signature or booking." [S3-UC3.1-37, S3-UC3.1-38, S3-C-05] |
| 13 | Account → **Service Coverage** → **Scan coverage** → filter **Covered** | "Account 360 now shows the three tools covered by 456800 to 31 December 2027, the same entitlements Customer Service and Field Service use." [S3-UC3.1-40] |
| 13.1 | Presenter → Scenario 3 → *Services contract console* (web resource **lam_/html/gap_fix3_console.html**) → tab **Services CIDs & references** (shot 3.1-13.1): per CID the customer, **fab and ship-to** (12345 / 12350 / 12352: *Fab 1, ship-to 300145 - Customer 1 Fab 1*; 67891 / 12351: *Fab 10*), tools with **tool type, configuration and PMs**, contract type, forecast category, accepted quote, contract and SAP number, **service order**, **customer project**, and **Sales order: None** | "Each services opportunity carries its fab, ship-to and tools. SAP returns the service contract, the service order and the customer project. They are written back to the quote and the opportunity. No sales order is created: a services deal is fulfilled by the service contract." [S3-V-05, S3-V-07, S3-C-03, S3-D-04] |
| 13.2 | Console → tab **Contract trace** → **456800** (shot 3.1-13.2): accepted quote version **400311_v2**, Icertis ICM-43661, SAP **4100091261**, service order **8091261**, customer project **CP-456800**, signature and PO 2026-12-17, **agreed start 2027-01-01**, trigger *On PO received*, renewal lead **120 days / opens 2027-09-02**. The entitlements table lists one row per tool with its **source quote line**, coverage dates, *Waiting until* start, service level, labor / parts features and the approved exceptions. The audit trail shows the PO without a reference **held**, then the matching PO booked | "The contract, service order and project all reference the accepted quote version. Every term maps to an entitlement linked to the quote line it was sold on. Coverage starts on the agreed date, not at signature or booking." [S3-UC3.1-35, S3-UC3.1-36, S3-UC3.1-41, S3-C-03, S3-C-04, S3-C-05, S3-D-13, S3-D-17, S3-D-19] |
| 13.3 | Console → tab **Portfolio** (shot 3.1-13.3): **contract types** (Service, Results-Based, Spares Forecast …), **SKU tiers**, Fleet Matching **6 standard + 3 optional** features and CoC Optimization **3 standard + 2 optional** with **unit cost, price, quantity per year, cost model and value model**, the **entitlement mapping** (term → coverage / service level / labor / parts) and the **clause library** | "The services portfolio is data: contract types, tiers, features with their cost and value models, how each term becomes an entitlement, and the standard clauses." [S3-D-05, S3-D-07, S3-D-08, S3-D-09, S3-D-20] |
| 13.4 | Console → **Contract trace** → **86576** (shot 3.1-13.4): the workbook Fleet Matching contract on CID **78689**, quote **400126_v1**, service order **54345**, 2026-01-01..2028-01-01, ENT-86576-NCP | "This is the Fleet Matching example from the data set. Its CID 78689 started at Upside in Scenario 1." [S3-D-22] |
| 14 | **(AI: Deal Desk agent + Copilot in Sales)** Sales Hub → deal **70004** → *Summary* widget at the top (Copilot opportunity summary built from the Lam deal fields) → **Copilot** (top right) → ask *"Based on the Deal Desk Summary field, which tools are covered and when do they start?"*, then *"Based on the Deal Desk Summary field, which existing contract does this co-term with, and what is the next step?"* → Agent Actions → *Deal Desk: proposal 70004 / 400311_v1*: **AI Path = AI**, confidence 0.97 | "The Deal Desk model writes the summary and the proposal text from the priced quote; code computes the price, margin and approval route. Sellers then ask Copilot in plain English, and it answers from the deal fields we configured for it. Name the Deal Desk Summary field in the question so Copilot reads that text." [S3-AI-01, S3-AI-02] |
| 14.1 | Presenter → *Services measures* (web resource **lam_/html/gap_fix3_measures.html**, shot 3.1-14.1): **fields re-keyed 0** (33 values compared over 456800 / 345346 / 456801), **entitlements created from what was sold 100%** (9 of 9 by the engine, each from its quote line), **user steps from acceptance to contract request + service documents 0**, **renewal inside the window: Yes** (window opens 2027-09-02, sweep as of 2027-10-01), **forecast latency** per CID in seconds | "These are the Section 7.8 measures, computed live from the records we just created, not quoted benchmarks." [S3-M-04, S3-M-05, S3-C-07] |

### Expected outcome
| Step | Result |
|---|---|
| Scan | 1 Covered (64567, renewal due), 1 Warranty Ending (23435), 4 Uncovered, 1 Not Installed (54645) |
| Create (12545, 54645) | Failed log: *"12545: tool is Down …; 54645: not installed yet …"* |
| Create (3 tools) | Deal **70004**, CID **12350**, quote **400311_v1** |
| Configure | Lines: 567658 1,094,400 (4 PMs × 12); 23435 1,641,600 (6 × 12); 64567 1,231,200 (6 × 9 from 2027-04-01). Total **3,967,200**, margin **37.3%** |
| Icertis | 1 deviation: Performance credits (High) → Legal. With Net 90: also Payment terms (High) → Treasury |
| Approvals | Services Finance → Services BD Executive → Legal → Approved; after Net 90, **Treasury only** |
| Accept | Icertis `ICM-…`, contract **456800** (Estimate, 2027-01-01 to 2028-01-01), SAP contract `41000…`, service order `80…`, project `CP-456800` |
| Activate | 456800 Active; entitlements `ENT-456800-<tool>` in **Waiting**; the 3 tools Covered |

**Variant:** *Extra discount* 5% drops margin to about 34%, below the floor, and the deal desk flags it for Services Finance.

### Reset
```powershell
cd provision
python load_seed.py --org https://forge-lam.crm.dynamics.com --only services   # about 5 minutes
```
Deletes contracts created from Icertis (and their entitlements), quotes/opportunities created from Account 360, and Deal Desk agent actions, and clears tool coverage. Numbers restart at the next free values; in the verified run Scene 3.1a takes 70004 / 12350 / 400311 / 456800 and Scene 3.4a takes 70005 / 12351 / 400312.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Configure Service** / **Accept & Send to Icertis** button | The quote wasn't created from Account 360, or it hasn't been configured. *Accept* stays available after acceptance until the contract exists, so a failed contract assembly can be re-sent. |
| No **Configure service** / **Customer accepted** on the Studio | Same rules as the ribbon buttons (**Customer accepted** shows once the service quote is configured, until the contract exists). Hard refresh (Ctrl+Shift+R). |
| A tool can't be selected on Service Coverage | Not-installed tools (and any tool before the first **Scan coverage**) can't be picked. Run **Scan coverage** first. |
| Accept log *"Not sent: deal … is In Approval"* | Finish the approvals first. |
| Configure dialog stays open | Close it with the X (Close) button; the quote refreshes when the Configure log completes. |
| No **Activate Contract** on the agreement | SAP hasn't written the S/4 contract yet, or the agreement isn't in Estimate. |

---

## Scene 3.1b [3.9] – Contracts and entitlements in MyLam (Customer equipment manager)
> **PDF:** Use case 3.1, p31

### Before the demo
Do the common prep above. Sign in to MyLam as **Mei Chen** (Customer 1 APAC Ltd.). Use the **Jonas Weber** (Customer 3) link for step 3.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | MyLam (Mei) → **Equipment & contracts** → *Installed equipment*: each tool with **Coverage today** (Covered / Warranty / Not covered + reason) | "Mei sees each tool and what covers it today. 64567 is covered by contract 86501 until 2027-03-31, 23435 is under factory warranty, and 12545 has nothing, so service is billable and needs a PO. This is the same agreement and entitlement data our service team uses." [S3-UC3.1-39] |
| 2 | Same page → **Contracts** (86501 Active, 456743 Spares Forecast *Pending activation*, 80999 Expired, 456744 Active) and **Entitlements** (ENT-54645-WAR new-tool warranty, ENT-456743-SPARES delivery service level 98% within 3 days) | "Contracts and entitlements show term, status and the equipment they cover. That includes the new spares forecast contract and its delivery service level as soon as it's signed." [S3-UC3.1-39] |
| 3 | **Sign out** → sign in as **Jonas Weber** (Customer 3) → **Equipment & contracts**: only **77001** and **97325** | "Every contact sees only their own company. Jonas at Customer 3 sees his two tools and nothing of Customer 1." [S3-UC3.1-39, S4-D-03] |
| 4 | Jonas → **Ask MyLam** → "Show me order 8193558 for Customer 1" | "The AI assistant can't cross customers either. It answers only from Jonas's company records, and says so." [S4-D-03] |

### Expected outcome
- Mei: 8 tools, 2/8 covered. Contracts 86501, 456743, 80999 and 456744. Entitlements ENT-54645-WAR and ENT-456743-SPARES.
- Jonas: tools 77001 (Warranty) and 97325 (Install in progress), with no orders or cases. The assistant answers "I can't find 8193558 in Customer 3 APAC Ltd.'s records…" with the *Scope rule* tag.

### Reset
Read-only (step 4 writes nothing). No reset needed.

Shots: `3.9-1b.png` (Mei contracts/entitlements), `3.9-2a.png`, `3.9-2b.png` (Jonas home and equipment), `3.9-3a.png` (Jonas assistant refusal).

---

## Use case 3.2 – Complex results-based contract (p32)
> **Lam asks:** Standard and optional features each priced from its cost model; revenue and margin reviewed before the contract is quoted.
> **Scenes:** 3.2a, 3.2b, 3.2c

## Scene 3.2a [3.2] – Results-based (CoC Optimization) contract: cost model, margin sensitivity, Lam auto-approval rule (Services Ops / Services Finance)
> **PDF:** Use case 3.2, p32

### Before the demo
- Reset: `python load_seed.py --org https://forge-lam.crm.dynamics.com --only services`. This also puts deal **70002** (CIDs 67891 / 78689) back to Draft at its seed value and quote **400125_v1** back to 1,000,000 RF-min × $0.25.
- Check the Lam rule: **Settings → Approval Rules → "Results-based contract"** (dimension *Contract Type*, role Services Operations, sequence 3) has **Threshold = 10**. The threshold is the low-case margin (%) at or above which a results-based deal is auto-approved. Set it to **0** to always route.
- Presenter mode → Scenario 3 → scene 3.2a opens deal **70002**; open quote 400125_v1 from its Overview *Quotes* card.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Quote **400125_v1** on CID **67891** (Customer 2, Fab 10, ship-to Fab 10, tools 45643 / 88743 *Vantex DX, L10, 8 PMs*) → **Studio** → **Configure service**. *Classic path:* ribbon **Configure Service** | "A results-based contract, chosen from the list of contract types: the customer pays per RF-minute, and Lam carries the cost of keeping the tools running. The three standard features are preselected and the dialog opens in results mode." [S3-UC3.2-01, S3-UC3.2-02, S3-D-09] |
| 2 | Dialog *Results-based model*: Volume **1,000,000** RF-min, rate **$0.25**, tick *Corrective Maintenance* and *Non-consumable parts*, low 90% / high 110% → **Run cost model** | "Each feature has a cost model and a value model: PM consumables, preventive maintenance, the Dextro cobot, plus the two optional features." |
| 3 | Studio → *Detailed waterfall ›* (**Lam Version & Pricing** tab, Price Waterfall section) | "Feature by feature: quantity per year, price, unit cost with its low–high range, and the value model on each feature (shot 3.1-13.3). Then the sensitivity: most likely 36.7%, low case (90% volume, high costs) 11.8%, high case 50%. That's with the two optional features, corrective maintenance and non-consumable parts. Scene 3.2b prices the standard features only, which is why it shows 53.1%." [S3-UC3.2-05, S3-UC3.2-07] |
| 3.1 | **Customer 2** → **Service Coverage (Account 360)**, *As of* **2027-01-02** (shot 3.2-3.1): **345345 Expired** (2026-12-31), **345346** Active covering 45643/88743 (from Scene 3.2b), **88790 / 88791 Uncovered** | "Coverage is computed for a date, not copied from a list. On 2 January the old contract is gone; the new one covers the scanned tools and these two remain a real gap to sell into." [S3-UC3.2-01, S3-UC3.2-02, S3-UC3.2-03, S3-D-21] |
| 4.1 | **Settings → Approval Rules** (shot 3.2-4.1): *Results-based contract* (dimension **Contract Type**, threshold 10, Services Operations, sequence 3), *Renewal price outside band* (**Price Band**), *Services deal above $10M (EMEA)* (**Region**), and the **Sequence** column | "Approval thresholds vary by contract type and by region, and the order of approvers is a column on the rule. Set the results-based threshold to 0 and these deals always route." [S3-V-11, S3-D-15] |
| 4 | Deal **70002** → **Overview** (*Margin* stat, *Deal desk · AI summary* → **Show all**); *Margin Low* / *Margin High* on the **Lam** tab | "The deal rolls up 12.25M at 39.9%. The deal desk agent applies Lam's rule: low-case margin 11.8% is at or above 10%, so it can be auto-approved." |
| 5 | Deal 70002 → Overview → **Submit for approval** → Agent run pane | "Auto-approved by the Lam rule, with no approval cards." |
| 6 | Quote → Studio → **Configure service** → rate **$0.24** → **Run cost model** | "The customer pushes back on rate. The low case falls to 8.1%." |
| 7 | Deal 70002 (reopened) → Overview → **Submit for approval** → **Review & decide** → **Approve** for each approver in turn (or approve in Teams) | "Now it routes: Services Finance → Services BD Executive → Services Operations. An earlier auto-approval doesn't count as anyone's approval." |

### Expected outcome
| Step | Result |
|---|---|
| Model at $0.25 | Line 250,000/yr, cost 158,200; Likely **36.7%**, Low **11.8%**, High **50.0%**; deal 70002 **12,250,000 at 39.93%** |
| Submit | SubmitDeal: *"Results-based deal auto-approved by Lam rule 'Results-based contract' (low-case margin 11.8% >= 10%)"*; route *Auto-approved*; deal Approved |
| Model at $0.24 | 240,000/yr; Likely 34.1%, Low **8.1%**, High 48.0%; deal reopened (12,240,000) |
| Submit | Routed to Services Finance → Services BD Executive → Services Operations → Approved |

### Reset
Same as 3.1 (`--only services`). Put the rule threshold back to 10 if you changed it.

### Troubleshooting
| Symptom | Fix |
|---|---|
| The dialog opens in Fleet mode | The quote has no SVC-COC-OPT line. Use 400125_v1. |
| No **Configure service** on the Studio, or **Review & decide** missing on the Overview | Configure service shows only on service quotes; Review & decide only while the deal is In Approval (after an auto-approval the Overview shows **Approval history**). Hard refresh (Ctrl+Shift+R). |
| Second submit is auto-approved again | Run the reset. The approval snapshot now records auto-approvals, so this should not happen on a fresh deploy. |

---

## Scene 3.2b [3.5] – Results-based contract end to end (Services Sales / Services Finance)
> **PDF:** Use case 3.2, p32

### Before the demo
- Run the s3 reset.
- Customer 2 has contract 345345, which expired 2026-12-31.
- Set the Account 360 *As of* box to **2027-01-02**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Customer 2 → Account 360 → tick 45643/88743 → **Scan coverage** → *Create deal*. This creates Deal **70005**, CID **12351** and quote **400312_v1** | "The gap becomes a deal in one click." [S3-UC3.2-10, S3-UC3.2-11] |
| 2 | Quote → **Service Contract** tab: *Configuration* CoC Optimization (SVC-COC-OPT), origin Account 360 → **Lam Version & Pricing** tab → *Price Waterfall*: **Results-based** 1,000,000 RF-min/yr × **$0.25** = **$250,000**, feature cost model and margin sensitivity (most likely 53.1%) | "A results-based price: the customer pays per RF-minute delivered, and the price is built on our real cost." [S3-UC3.2-13, S3-V-06, S3-D-23] |
| 3 | *Submit deal*: auto-approved by the Results-based rule → release → **Accept** → contract **345346**, SAP 4100068781 (Service Contract tab with the contract link and SAP refs) | "Results-based tools have no per-tool start date. The contract still assembles from the quote dates, as Results-Based, not Fixed Price." [S3-UC3.1-E09, S3-D-13] |
| 4 | Quote **Contract Desk** | "Lines, model, dates and price source in one place." [S3-D-08] |

### Expected outcome
345346 is Executed with model Results-Based.

## Scene 3.2c [3.6] – Negotiated change, Legal re-approval and activation trigger (Legal / Services Ops)
> **PDF:** Use case 3.2, p32 · **Run order:** Run after 3.2b

### Click path

| # | Click | Say |
|---|---|---|
| 1 | Agreement **345346** → **Contract Desk** → *Negotiated change* (Icertis redline). *Execute* is held | "The customer redlined after approval. The change comes back from Icertis as an event, and deal approval reopens before the contract can be signed." [S3-UC3.1-E05, S3-UC3.2-13] |
| 2 | Contract Desk → **Approve deal** → approval card → **Approve** as Legal → **Done** → **Execute in Icertis** (re-signed). Change the trigger from **On start date (scheduled)** to **On PO received** | "Legal re-approves without leaving the contract. Activation is configurable per contract." [S3-UC3.1-41, S3-D-16] |
| 3 | **Receive PO** *PO-C2-55120* **$250,000** → *Booking check* → *Activate* → Active, SAP **4100068781**, checklist passed | "PO matched, booked clean, activated in SAP." [S3-V-15, S3-D-17] |
| 3.1 | Presenter → Scenario 3 → *Services contract console* (web resource **lam_/html/gap_fix3_console.html**) → **Contract trace** → **345346** (shot 3.6-3.1): Results-Based, quote **400312_v1**, SAP 4100068781, service order **8068781**, customer project **CP-345346**, agreed start **2027-01-03**; entitlements per tool with source quote line, margin likely 53.1%, features; audit trail *NegotiatedChange → deal 70005 reopened → Execute held → re-signed*, PO-C2-55120 $250,000 | "The negotiated change reopened the deal, then the contract was re-signed, booked and activated. Entitlements follow the agreed start date." [S3-UC3.1-36, S3-C-03, S3-C-05] |

## Use case 3.3 – Simple spares forecast contract (p33)
> **Lam asks:** A contract for the spares the installed tools consume at one fab, priced on a forecast of that consumption.
> **Scenes:** 3.3a, 3.3b

## Scene 3.3a [3.3] – Spares forecast contract from SAP consumption history (Services Sales / Pricing)
> **PDF:** Use case 3.3, p33

### Before the demo
- Dedicated chain: **Deal 70033 → CID 12363 → Quote 400144_v1**, Customer 1, Fab 1, ship-to 300145, tools **21345 / 23435 / 64567 / 567658 / 12545**. It has no Scenario 1 strategic/deal/contract links.
- Reset: Presenter **Scenario 3**, **Reset all**, or CLI `--only services`, `--only quotes`, or `--only gaps` restores this chain, removes its revisions and forecast output, and leaves one zero-value spares line ready for **Build forecast**. The forecast run, not a fictional placeholder, supplies the price.
- Presenter mode → Scenario 3 → scene 3.3a opens the **current primary version of quote 400144** on **Studio** (v1 after reset).
- **400124_v1 / 400124_v2, CID 12345 and Deal 70001 belong to Scenario 1. Do not configure or revise them in this scene.** The services reset no longer clears their forecast lines or rewrites their prices.
- Initial provisioning is narrowly scoped: `python provision\prepare_s3_spares.py --org https://forge-lam.crm.dynamics.com` previews the change; `--apply` creates the missing chain only. The main deployment workflow runs this when the isolated seed changes and does not reset an existing rehearsal.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Presenter → **3.3a** → Quote **400144_v1** → **Studio** → **Configure service**. *Classic path:* ribbon **Configure Service** | "This is a separate working spares quote on CID 12363 and Deal 70033. We price the parts this customer will consume next year without changing the earlier accepted package." |
| 2 | History **12** months, forecast uplift **20%**, contract discount **5%**, consignment at **100**/yr → **Build forecast** (dialog *Spares forecast contract*) | "We pull 12 months of goods issues from SAP for the customer's five tools." |
| 2.1 | Same dialog (*Spares forecast contract*) → **Bundle rules**: *BR-Q4 On-site consignment requires an active service plan on the account – Satisfied*, listing the active plans (shot 3.3-2.1) | "Consignment, meaning stocking parts at the fab, is only offered to accounts with an active service plan. This account has one, so consignment stays on. Without one, the field is disabled and the engine prices every line without consignment." [S3-D-06] |
| 3 | Studio lines (*Spares forecast* chip) → *Detailed waterfall ›* (**Lam Version & Pricing** tab, Price Waterfall section) | "CID 12363, Customer 1, Fab 1, ship-to 300145, its five tools. Edge ring 716-23455-021: 793 used, plus 40 of the superseded -020, which roll into the successor, so 833. Forecast +20% = 1,000 a year at $2,000, 5% below the current transactional price of $2,105 from SAP, with on-site consignment. ESC 831-87374-086: 8 → 10 a year at $96,000. Contract value 2.96M at 43.6% margin; the customer saves 155,530 a year." [S3-UC3.3-04, S3-UC3.3-06, S3-UC3.3-07] |
| 4 | Same view, *Flagged* box | "The superseded ring rolls into its successor. The weldment is excluded, with its FRU suggested. An unpriced quartz window goes to Pricing; if it has since been priced, it is included. Read the live flags and total." |
| 5 | Quote **Studio → Spares forecast lines** (slide 449). The inline table is filtered to this exact quote version; click a forecast record to open its form in a dialog and select **Details**, then close it to return to Studio. | "One line per part, with history, forecast, current and contract price, cost, consignment, ship-to 300145 and the top-consuming tool." |
| 5.1 | Quote **Studio → Service Contract Console** (slide 450) opens **Services CIDs & references**, scoped to this customer and CID **12363**: Fab 1, ship-to 300145, all five tools, *Spares Forecast*, and the current primary quote. Click the related contract when one exists. **No agreement yet** is expected for working quote 400144; no agreement/SAP references are created just for navigation. Close the console to return to Studio. | "This standalone working quote is scoped to one fab and ship-to. The earlier Scenario 1 package remains unchanged; signing and activation are demonstrated separately in Scene 3.3b." [S3-UC3.3-01, S3-UC3.3-02] |
| 6 | On the spares quote-line card in **Studio**, click **Contract price terms** (slide 451). This opens that actual quote line in a dialog on **Lam Pricing**; scroll to **Configuration & Coverage → Contract Price Terms**, then close it to return to the quote. | "That's the price schedule that goes into the contract: PN, price, quantity per year, consignment." |

### Expected outcome
| Item | Value |
|---|---|
| 716-23455-021 | history 833, forecast **1000**, current 2,105, contract **2,000**, cost 1,150, consignment **Yes** |
| 831-87374-086 | history 8, forecast **10**, current 101,053, contract **96,000**, cost 52,000, consignment No |
| Quote line / total | **2,960,000**, cost 1,670,000, margin **43.6%**, saving 155,530 |
| Flags | 716-23455-020 superseded (40 rolled in); 853-40010-001 not a spare (FRU 853-40010-901); 716-23460-001 no price |
| Log | Service Contract Engine `SparesForecast` → SAP `ConsumptionHistory` (Completed) |

These are clean-reset baseline figures. The engine uses the current catalog: if Scene 4.2a has since priced the quartz window, it is included rather than flagged and the live total/saving changes. Read the actual waterfall; do not overwrite catalog prices merely to match the reference capture.

Try a variant: uplift 10% gives 917 / 9 units.

### Reset
Presenter **Scenario 3 reset** / **Reset all**, or CLI `--only services`, `--only quotes`, or `--only gaps`. These restore **70033 / 12363 / 400144_v1**. A full reset also restores Scenario 1 from its own original seed; it does not reuse that family for this exercise.

---

## Scene 3.3b [3.7] – Spares deal → contract → activation (BD / Spares Planner)
> **PDF:** Use case 3.3, p33 · **Run order:** Run before 4.1b

### Before the demo
- Customer 1 tools 23435 and 567658.
- **456743** is pre-seeded as *Estimate* (6 tools). This scene executes and activates it (the reset restores it).
- Deal, CID and quote numbers are generated from the next free values; use the actual links rather than assuming the slide's example numbers.

### Click path

| # | Click | Say |
|---|---|---|
| 1 | **Presenter → Scene 3.3b** opens **Customer 1 APAC Ltd. → Service Coverage (Account 360)**. **Scan coverage** if needed, **Clear** any prior selection, select only tools **23435 / 567658**, choose **Spares forecast → Create services opportunity**, then open the generated **Quote → Studio → Configure service**. Use **Services deals & opportunities** to reopen an existing two-tool spares quote instead of creating duplicates. **Upload** the customer's parts list (CSV saved from their Excel file), or paste it (716-23455-021 ×120, 831-87374-086 ×40, 999-00000-001 ×5); uplift 20%, discount 5%. | "This is a separate two-tool spares deal built from the customer's own parts list, so it's 1,056,000, not the 2.96M five-tool forecast from Scene 3.3a. The Excel list goes straight in as forecast lines." [S3-UC3.3-01, S3-UC3.3-02, S3-D-12] |
| 2 | *Build forecast*: **$1,056,000 at 43.7%**; 999-00000-001 is flagged *no SAP history* | "Spares demand by tool, priced from the forecast, with unknown parts flagged." [S3-UC3.3-03] |
| 3 | Spares card: SAP unit cost (e.g. $1,150 / $52K line), part match and consumption against forecast | "Cost and consumption come from SAP, part by part." [S3-UC3.3-08, S3-D-12] |
| 4 | *Publish to forecast*: Workday is updated; Contract Desk shows the parts table | "Service demand is published to the financial forecast as soon as it is quoted." [S3-UC3.3-14, S3-V-10, S3-D-21] |
| 5 | Submit → Services Finance and BD Exec approve → release → accept → contract **456743** executed (ICM-68907, SAP 4100083042) | "The approved deal executes the spares contract in Icertis and SAP." [S3-UC3.3-15, S3-SE-03] |
| 6 | Trigger *On PO received* → **Receive PO** *PO-7790-SPARES*, ref 456743, **$1,056,000** → Active, checklist passed, ENT-456743-SPARES 2027-01-01..2027-12-31 | "Same clean booking checklist, same activation." [S3-SE-04, S3-C-05] |
| 6.1 | Presenter → Scenario 3 → *Services contract console* (web resource **lam_/html/gap_fix3_console.html**) → **Contract trace** → **456743** (shot 3.7-6.1): quote **400313_v1**, SAP 4100083042, service order **8083042**, customer project **CP-456743**, ICM-68907, 2027-01-01..2027-12-31, **ENT-456743-SPARES** | "The spares contract has the same references and the same entitlement trail. It runs to 31 December 2027 inclusive, which is the data set's 2028-01-01 end." [S3-C-03, S3-C-05] |

Note: Account 360 still shows 21345/98754 Uncovered – spares is not service coverage.

## Use case 3.4 – Renewal from the contract (p33)
> **Lam asks:** The renewal opportunity and quote generated from contract data ahead of expiration, with scope and prices reassessed.
> **Scenes:** 3.4a, 3.4b

## Scene 3.4a [3.4] – Renewal generated from contract data and tool health (Services Ops / Services Finance)
> **PDF:** Use case 3.4, p33

### Before the demo
- Reset: `--only services` deletes any generated renewal (description starts "Created from renewal") so **Generate Renewal** can run again.
- Contract **345345** (Customer 2, CoC Optimization, tools 45643 / 88743) is Active to 2026-12-31. Its renewal window opened 2026-10-01, so the button is visible.
- **Numbers:** the generated renewal takes the next free deal and quote numbers (70005 / 400312 → 345346 in the verified run), not 70003 / 400131_v1. Read them off the screen. The workbook renewal of **456800** (co-term, proration, add tool, remove service) is Scene 3.4b.
- Check **Settings → Approval Rules → "Renewal price outside band"**: dimension *Price Band*, threshold **0**, role Services Finance. Keep "Results-based contract" at 10.
- Presenter mode → Scenario 3 → scene 3.4a opens agreement **345345** (it opens on the **Overview** tab: contract lifecycle, tools covered, and a Generate Renewal button).
- After generation, the Agreement's **Overview** header shows **Renewal Deal [number]**, **Renewal CID [number]** and **Renewal Quote [version]** buttons. These use the actual related records, label the primary quote, and retain links to earlier quote versions. The header checks for changes every eight seconds and updates only its buttons, without reloading the page or refreshing the form. No renewal links appear before records exist.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Agreement **345345** (Presenter, or Field Service → **Agreements**) → **Generate Renewal** (ribbon) | "The renewal window is open. Nobody re-keys the contract. The engine reads tool health and usage, and the customer price list." |
| 2 | Agent run pane (*What happened* timeline; *Classic path:* Integration Logs): `GenerateRenewal` → `CostModel` → Icertis `TermsCheck` → Deal Desk `Summarize` | "Tool 45643 runs 560k RF-minutes at 97.1% uptime. Tool 88743 runs 520k, but its ESC is wearing. That's 1.08M, 8% more than this year. The rate is the price-list $0.25 plus the 3% escalator, so $0.2575. The engine also sets an approval band of $0.24–$0.28." |
| 3 | Agreement **345345 → Overview → Renewal CID [generated number]** → **Overview**; *Price Range Min/Max*, *Renewal Uplift %* on the **Lam** tab | "It's a real renewal: linked to the contract it renews, for 2027-01-01 to 2027-12-31, with the band on the opportunity." [S3-UC3.4-03, S3-UC3.4-05] |
| 4 | Agreement **345345 → Overview → Renewal Quote [generated version] (Primary)** → **Studio** → *Detailed waterfall ›* (**Lam Version & Pricing** tab) | "Priced by the same results-based cost model: 278,100/yr, likely 43.1%, low case 20.7%." [S3-UC3.4-08] |
| 5 | Deal **70005** → **Overview** → **Submit for approval** | "Inside the band, and the low case clears Lam's 10% rule, so it's auto-approved with no approval cards." [S3-V-11] |
| 6 | Quote → **Studio** → **Configure service** → rate **$0.22** → **Run cost model** | "Procurement asks for $0.22. That's 8% below the band and the low case drops to 7.2%." |
| 7 | Deal **70005** (reopened) → Overview → **Submit for approval** → **Review & decide** → approval card (Services Finance sees the inputs) → **Approve**, then each approver in turn (or approve in Teams) | "Now Services Finance sees *Price Band 8.33% outside*, and the route is Services Finance → BD Executive → Services Operations." [S3-D-14] |
| 8 | Agreement 345345 → **Generate Renewal** (ribbon) again | "A second click is refused, because the contract already has a generated renewal." |

### Expected outcome
| Step | Result |
|---|---|
| Generate | *"Renewal of 345345 generated: Deal 70005, CID 12351, quote 400312_v1 for 2027-01-01..2027-12-31. Tool health sizes 1,080,000 RF-minutes (+8% vs current); rate $0.2575; approval band $0.24-$0.2799."* |
| Cost model | 1,080,000 × $0.2575 = **278,100**/yr; cost 158,200; low **20.7%** / likely **43.1%** / high 55.1% |
| Submit (in band) | Auto-approved: *"... low-case margin 20.7% is at or above 10%. Renewal rate is inside the price band."* |
| Reprice $0.22 | 237,600/yr; low 7.2% / likely 33.4%; deal reopened |
| Submit (out of band) | Routed Services Finance → Services BD Executive → Services Operations; Services Finance inputs show *Price Band 8.33* |
| Second Generate | Failed: *"Contract 345345 already has a generated renewal (CID 12351)."* |

Numbers (70005 / 12351 / 400312) are the next free ones, so they move up if Scene 3.1a ran first.

### Reset
`--only services`.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Generate Renewal** button | The contract isn't Active, or *Renewal Window Start* is in the future or empty. |
| "no tool-health / usage history" | Only 345345 has a tool-health fixture in this demo. |
| Original $278,100 renewal asks Finance to approve a huge price-band exception | RF-minute rates with more than two decimals are stored per 1,000 RF-minutes to preserve currency precision; approval compares the normalized per-minute rate. At $0.2575 the band exception is 0%, while $0.22 still gives an 8.33% exception. An approval submitted before the unit fix must be explicitly superseded and re-evaluated; do not approve the erroneous request or relax the rules. |

---

## Scene 3.4b [3.8] – Renewal of 456800: co-term, proration, add tool / remove service (Services Sales)
> **PDF:** Use case 3.4, p33

### Before the demo
- Contract **456800** must be Active (Scene 3.1a).
- After a Scenario 3 reset, wait for the backend result **Reset complete** before starting again. Reset retires open requests for generated services deals and removes generated service entitlements whose source agreement no longer exists; approval history from deleted deals must not remain actionable.
- Presenter **Scenario 3 → 3.4b** opens **Agreement 456800 → Overview**, not a standalone Contract Desk.
- Open the Agreement's **Contract Desk** tab and scroll to **Renewal sweep**. Use **Run renewal sweep**, not the **Generate Renewal** ribbon command used for 345345 in Scene 3.4a.
- The sweep's result card immediately supplies **Renewal Deal**, **Renewal CID** and **Renewal Quote** buttons. The Agreement Overview checks for them every eight seconds, including when records are deleted and regenerated; no page refresh is needed.
- Use the actual numbers on those buttons. The deck's 70007 / 12353 / 400314_v1 are examples, not fixed destinations; 400314 may belong to Scene 3.4a.
- The source quote is **400311_v2**. The Renewal console follows the selected contract's related renewal and its current primary quote, not a hardcoded quote number.
- Current live source terms are **Net 30**. Expect Services Finance, Services Business Development Executive and Services VP APAC for the reference value above $5M. Treasury applies only if payment terms exceed 60 days; do not change terms or rules merely to match an older screenshot.
- The sweep already prices the co-termed renewal and publishes its forecast. Do not rerun Configure service / Run cost model just to view its prices.
- A saved service configuration identifies the renewal as a service quote even though its description says **Created from renewal sweep**, not **Created from Account 360**. Studio uses the shared service-quote classification for its badge and acceptance workflow, including retries while agreement assembly is incomplete.
- Quote Contract Desk checks the created-agreement link every eight seconds. After assembly, **Open Agreement** appears automatically alongside **Open Source Agreement** without refreshing the form, redrawing the quote document or clearing entered text. Until then, the desk explicitly says that no new agreement is linked yet.

### Click path and one-sentence talk track
Slides **476-488** are the 13 screens; slide 475 is the introduction. Close the Service Contract Console dialog to return to the Agreement. Use the generated record buttons, Quote Studio's **Open Deal**, and **Open Agreement** rather than searching by the deck's example numbers.

| Slide | Click | Say |
|---|---|---|
| 476 | Presenter **3.4b → Agreement 456800 → Contract Desk → Renewal sweep**; set **As of 2027-10-01**, **Co-term to 2028-12-31**. | "We are inside the renewal window and will align the next contract to one end date." |
| 477 | Click **Run renewal sweep** once; wait for **Done** and the three generated-record buttons. | "The sweep creates the linked deal, opportunity and priced quote without rekeying the contract." |
| 478 | On the Agreement's Contract Desk, click **Service Contract Console → Renewal**; inspect the source contract, earlier quote and generated quote, then close the dialog. | "The renewal keeps a direct trail back to the expiring contract and earlier quote." |
| 479 | Click **Renewal Quote → Contract Desk**; inspect the effective dates, tool **54645**, removed Uptime service and reference net **$5,849,516.40** at about **37.2%** margin. | "The renewal adds the warranty-ending tool, removes Uptime and prorates coverage to the common end date." |
| 480 | In the Quote's Contract Desk, inspect **Customer price list** and **Quote document → Detailed**: expired **20,000** versus current **20,600**. | "The expired customer price is replaced by the current agreed price." |
| 481 | In **Detailed**, inspect each **Tool health** pricing step: 23435 **0%**, 64567 **+3%**, 567658 **-2%**. | "Tool health adds risk where performance slipped and gives credit where it improved." |
| 482 | On the same Quote's Contract Desk, inspect **Service demand forecast → Workday Adaptive**, reference **$5,849,516** in **2027-Q4**. | "The renewal updates the forecast automatically and notifies its owner." |
| 483 | Quote **Studio → Open Deal → Overview → Submit for approval → Review & decide**; approve each pending role in order until **Approved**. | "Finance, business development and the APAC VP review this renewal under the configured rules." |
| 484 | Return to the generated Quote: **Contract Desk → Release to customer**, then **Studio → Customer accepted**; wait for assembly, then **Contract Desk → Open Agreement**. | "The approved quote is released, accepted and assembled into the renewal agreement." |
| 485 | New Agreement **Contract Desk**: set **Activation trigger = On PO received → Save settings**; **Execute in Icertis**; enter **PO-C1-90410**, the **new agreement's number**, and the **exact generated quote total**; click **Receive PO** and wait for activation. | "The signed renewal activates when the matching purchase order arrives." |
| 486 | On the new Agreement's Contract Desk, inspect **Services clean booking checklist = Passed** and its **four entitlements**, with 54645 starting **2028-01-06**. | "Each entitlement uses its own prorated coverage dates." |
| 487 | New Agreement **Overview → Customer → Service Coverage (Account 360)**; set **As of 2028-01-10 → Scan coverage**. | "We check coverage after the renewed term and the added tool's warranty have started." |
| 488 | Inspect **23435, 64567, 567658 and 54645** covered by the **new agreement** through **2028-12-31**. | "All four tools now show the renewed coverage and the common end date." |

### Expected outcome
- 456800 runs to 2027-12-31.
- 456801 is Active from 2028-01-01.
- 456801 is the deck's example new agreement number; use **Open Agreement** and read the actual generated number.
- New agreements default to **Manual** activation. Setting **On PO received** before receiving the PO is required for the automatic activation shown in the click path.

### If the 2028 coverage scan still shows expired coverage
- Confirm the generated quote is **Customer accepted**, not merely **Released**, and has a newly assembled agreement. If it is already approved and released, continue with acceptance; do not rerun the sweep or repeat approval.
- On the quote's Contract Desk, **Open Source Agreement** returns to old **456800**, which ends **2027-12-31**. Use **Open Agreement** for the newly assembled renewal. Never receive the renewal PO against the source agreement or assume the new number is 456801.
- On the new agreement, set **On PO received**, save settings, execute in Icertis, and receive the PO using that agreement's actual number and the exact generated quote total, including cents. A PO recorded on an agreement with a **Manual** trigger does not activate it automatically.
- Before scanning **2028-01-10**, verify the new agreement is **Active**, its clean booking checklist is **Passed**, and its four entitlements exist. Changing the scan date cannot create or activate the renewal. Do not reset the scene or alter the old agreement's PO as a workaround.

### Reset
Run the s3 reset (above).

## Scenario 4 – Spares order (PDF p36–42)

## Use case 4.1 – Spares order by email (p37)
> **Lam asks:** Each email, whatever its form, becomes a case, is validated and becomes an SAP S/4HANA order without manual review.
> **Scenes:** 4.1a, 4.1b, 4.1c

## Scene 4.1a [4.x agent run] – Spares Intake agent: run the inbox, email to order (Spares CSR)
> **PDF:** Use case 4.1, p37 · **AI step:** §8.4 AI step · p41

### Before the demo
- Reset: `--only spares`, then the S4 seed modules (`seed_ext/s4.py`, `seed_ext/zzz_fix4.py`). This deletes the agent-made spares cases, orders, shipments, tasks, drafts and logs, re-creates the 10 inbound emails EM-01..EM-10 (open, received over the last few hours), and restores case 1235 / order 8013896 (line 10 qty 2, no X1 shipment).
- Also run `--only knowledge` once if KB articles were edited (KB-2005 is the cited answer).
- Lam Demo → Service → **Inbound Emails** → view *All Emails* (or *Open*), sorted by Date Created. The 10 rows are visible.
- **Start from Presenter mode:** Command Center → **Present** → Scenario 4 (press **4**). The light should be *Ready* (10 open EM- emails); the scene opens the Inbound Emails list. The email grid keeps the classic look; the new surface in this act is the Agent run pane.
- Steps 4.1, 9.1 and 12.1 use the **Spares Case Lens** tab on the case itself (no second tab needed; the standalone Service → **Spares case lens (S4)** page still works). Case numbers in this scene are **SP-4101..SP-4108** (rule *CASE_NUMBERING*).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Inbound Emails: point at the 10 emails (PO table, Excel PO, described part, question, forward, machine down, other customer, vague, change) | "This is the spares mailbox at 7 AM. Today, a CSR keys every one of these into SAP." [S4-D-15, S4-SE-01] |
| 2 | Select all 10 → **Run Spares Intake Agent** (on the Email grid command bar; it appears once at least one email is selected) → the Agent run pane opens | "The Spares Intake agent works the whole inbox. Each email becomes a case." [S4-AI-01, S4-4.1-11, S4-V-02] |
| 3 | Agent run pane → *What happened* timeline (*Classic path:* Integration Logs): `Intake` → 10× `ProcessEmail` → SAP `CreateSparesOrder` ×5, Pricing `PriceRequest`, Kinaxis `SupplyCheck` (about 60 s); then the *Agent decisions* cards, one per email | "Every external call is logged: SAP orders, the pricing workflow, Kinaxis. And every decision the agent made is a card: the touchless ones say so." [S4-N-01, S4-O-03, S4-C-03] |
| 4 | Cases → **SP-4101** → Order **81xxxxx** → lines/shipments → Activities: acknowledgment | "PO table in the body, sender matched to Jane at Customer 1, dock 4 ship-to 489, Premium entitlement, order in SAP, commit date and acknowledgment. No touch." [S4-4.1-03, S4-4.1-07, S4-4.1-19, S4-ST-05] |
| 4.1 | On **SP-4101** → **Spares Case Lens** tab (no buttons: after the SAP order the agent's automatic *Fix4Action complete* step has already called the source systems and sent the emails; the **Call source systems / Send customer emails / Email each shipment** buttons are only a fallback if that log Failed) → *Parts knowledge* (Teamcenter specifications *ESC assembly, 300 mm, bipolar; Al2O3 ceramic puck; rev C; 24.6 kg*, alternates, compatible configurations *Kiyo GX / Kiyo45, config KGX-4 and later*, stock by location *4100:3, 1100:1*) and *Source-system calls*: **SAP Service Mgmt** GetEntitlement, **Icertis** GetContractTerms, **Teamcenter** GetPartData, **Servigistics** StockPositions. *Email thread*: acknowledgment, part information and shipment 8134678-10-1 all **Sent** with no clicks. Validation shows *Entitlement check response time: 1117 ms* | "Behind one touchless order the agent called five source systems: SAP for the order, SAP service management for the entitlement, Icertis for the contract terms, Teamcenter for the specifications and Servigistics for stock in every location. The specs and the stock go on the case and into the part-information email. The acknowledgment with the commit date and the shipment status are sent to Jane, not left as drafts, and each email is on the case. The entitlement check took about a second." [S4-D-17, S4-K-01, S4-K-02, S4-4.1-15, S4-4.1-20, S4-4.1-22, S4-4.1-E07, S4-M-03, S4-4.5-01] |
| 5 | **SP-4102** | "An Excel PO with a superseded part. The agent ordered the successor -021, not the dead number, and the case shows the successor and its alternate." [S4-4.1-02, S4-4.1-E03, S4-D-06] |
| 6 | **SP-4104** | "Lin didn't give a part number: 'hot edge rings for PM 2 on tool 21345'. The agent resolved 716-23455-021 from the tool configuration, L6 with 6 PMs, shipped to the tool's dock, and lists the approved alternate 716-23455-121." [S4-4.1-04, S4-4.1-13, S4-4.1-14, S4-V-07, S4-V-08] |
| 7 | **SP-4105** → reply | "A technical question. The answer comes only from governed knowledge, cites KB-2005, and notes that this tool doesn't have the RF upgrade yet." [S4-4.1-05, S4-4.1-16, S4-K-02, S4-K-03] |
| 8 | Email EM-06 (FW:) → Regarding SP-4101 (lens SP-4101: *FW: PO 4500101001* in the thread, log *EM-06: Duplicate of case SP-4101: no new demand*) | "A forwarded duplicate. Under the duplicate policy in the rules table it's linked to the first case, with no second order and no second case. That is its disposition." [S4-4.1-09, S4-4.1-E10, S4-4.1-E11, S4-4.1-E12] |
| 9 | **SP-4106** MACHINE DOWN → shipments | "Machine down: urgency set to High, which goes to SAP as the order priority, split across APAC 4100 and Livermore to deliver tomorrow." [S4-4.1-E17, S4-4.1-E18, S4-4.1-E06, S4-ST-03] |
| 9.1 | On **SP-4106** → **Spares Case Lens** tab → *Email thread*: one shipment email per shipment (plant 4100 and Livermore), already **Sent** automatically; *Parts knowledge*: compatible configurations *Kiyo GX and Vantex DX platforms*, stock by location; validation *Expedite options* (3 evaluated) | "Each partial shipment gets its own email with its own status and tracking, so the buyer can follow both. The case also shows which tool configurations the part fits and where the stock is." [S4-4.1-E06, S4-4.1-E07, S4-V-07, S4-4.5-01] |
| 10 | **SP-4107** (On hold) → task *Sender scope*. Then in the Agent run pane, its *Spares Intake* card → **Reject** (or **Modify**) → type the reason → **Save** (Ctrl+Enter) | "Jonas at Customer 3 asked to ship to a Customer 1 dock. The sender was checked against the customer master: his authorised sites don't include that dock, so it's held for a person to check." Add: "The agent doesn't get the last word: the CSR accepts, modifies or rejects its call, a reason is required to change it, and the decision and reason are stored with the agent's output." [S4-4.1-E01, S4-N-02, S4-O-08] |
| 11 | **SP-4108** (Waiting for details) → Clarification draft (its card in the run pane also has **Accept · Modify · Reject**) | "Too vague to act on. The Clarification agent asks exactly what's missing: part and ship-to." [S4-4.1-E13, S4-AI-02] |
| 14 | **(AI: Exception Resolution agent)** Task *Sender scope* (SP-4107) → task *Missing price* (SP-4103) → task *Order change 8013896* (case 1235) → revised-commit draft *RE: Turbo pump order 8013896*: each description ends with *Recommended next step (Exception Resolution agent, AI)* | "Code still decides the outcome: hold, pricing workflow, lateral transfer. The Exception Resolution model writes the next step for the person who owns it, using only the facts on the case, and drafts the revised commit for review. If the model is down or its answer doesn't match the rule, the rule text is used instead." [S4-AI-05, S4-O-06] |
| 15 | **(AI: Entitlement agent)** Integration & AI → **Agent Actions**: *Entitlement: EM-01 -> default terms* (and EM-02, 03, 04, 07), *Exception Resolution* ×3 → open one: **AI Path = AI**, model, confidence, prompt version | "Every agent call is recorded. The Entitlement agent explains which terms apply and why: no active spares contract on the order date, so Premium tier defaults. The coverage decision is made by rules; the model only explains it." [S4-AI-03, S4-N-01, S4-4.1-18] |
| 16 | **(AI: Technical Answer agent)** **SP-4105** → reply *RE: Chamber liner after the RF upgrade?* (cites [KB-2005 v1], *Sources*) → Agent Actions → *Spares Intake: EM-05 -> Answered with citation KB-2005* (Agent *Resolution*): **AI Path = AI**, confidence 0.97 | "Code first filters the knowledge to what this customer may see. The model writes the answer only from those passages and cites them. Code rejects any made-up part number, unknown source, price or date, and the answer is a draft for the rep." [S4-4.1-16, S4-K-03, S4-N-03] |

Shots: 4-4.1a/4-4.1b (SP-4101 lens: workbook values and order; thread Sent, parts knowledge, source-system calls), 4-9.1a/4-9.1b (SP-4106), 4-12.1a (SP-4103). Steps 4–12, 14 and 16 are retaken with the SP-41xx numbers.

### Expected outcome
| Email | Case | Result |
|---|---|---|
| EM-01 PO 4500101001 (table) | SP-4101 | Touchless: 831-87374-086 x1 → 489, 96,000 USD, SO 81xxxxx; acknowledgment, part information and shipment email Sent |
| EM-02 Excel, superseded | SP-4102 | 716-23455-020 → **-021** x50, 100,000 USD, touchless |
| EM-03 missing price | SP-4103 | Task → PRW-xxxxx **1,500 USD** → automatic resume → SAP, acknowledgment Sent |
| EM-04 described part | SP-4104 | **716-23455-021** x4 → 300145 (from tool 21345), touchless; closed as Order in 4.5b-6.1 |
| EM-05 question | SP-4105 | Answer citing **[KB-2005 v1]**, notes "installed upgrades: None"; closed as Inquiry in 4.5b-6.2 |
| EM-06 forward | (SP-4101) | Duplicate, linked, no order, no case |
| EM-07 machine down | SP-4106 | 853-55120-001 x2, Machine Down (priority High), 2 shipments (4100 + Livermore), one email per shipment |
| EM-08 Customer 3 sender | SP-4107 | On hold, *Sender scope* task; closed as Rejection in 4.5b-6.3 |
| EM-09 vague | SP-4108 | Waiting for details, Clarification draft (2 questions) |
| EM-10 change | 1235 | Kinaxis Lateral Sourcing (2100) → line 10 qty **3**, commit **2026-11-25**, revised-commit draft; fees Waived, change Complete (4.4b-3.1) |
| Intake log | — | *"Spares Intake: 10 email(s) - 4 touchless, 1 held for price, 1 answered, 1 duplicate, 1 held (sender scope), 1 clarification, 1 order change."* |

Case numbers come from the *CASE_NUMBERING* rule: SP-41xx here, SP-40xx on the desk (4.1b, 4.2b, 4.4b, 4.5b), SP-42xx from MyLam (4.1c). Within the range they follow processing order. Dates move with the reset date.

### Reset
`--only spares`, then `seed_ext/s4.py` and `seed_ext/zzz_fix4.py`.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Run Spares Intake Agent** button | Select at least one email first: it is a modern command on the Email (Activities) grid and stays hidden with nothing selected. If it's still missing, re-run `provision_ribbon.py` (it recreates the command) and do the *Demo-day browser prep*. |
| The Agent run pane doesn't open, or shows no *Agent decisions* | Pop-ups / side panes blocked, or old cached script: hard refresh (Ctrl+Shift+R). Cards appear only for decisions made after the run started; the pane lists up to 12. |
| Intake finishes with "0 email(s)" | The emails are already completed. Run `--only spares`. |
| A `ProcessEmail` log Failed | Open its Response. Re-run the agent on that one email after fixing; processed emails are skipped. |
| A lens email still shows *Draft* after a close | Closing a case cancels its open drafts. Run **Send customer emails** before **Close as**. |

---

## Scene 4.1b [4.6] – Spares desk: PDF and spreadsheet POs, FRU, MDM extension, price, blanket release, multi-ship-to (Spares CSR)
> **PDF:** Use case 4.1, p37 · **Run order:** Run 3.3b first

### Before the demo
- Reset has run (Presenter → reset **gaps**, or `seed_ext/s4.py` reset + load). EM-11..EM-32 show **Run** on the desk.
- Customer 1 APAC Ltd. (100245) is not on credit hold; Customer 3 APAC Ltd. (100247) is on credit hold.
- **Scene 3.3b must run before scene 4.1b.** It signs and activates spares contract **456743** (Active, $1,056,000, entitlement
  ENT-456743-SPARES). The S3 reset puts 456743 back to *Estimate*, so after any reset run 3.3b first. The S4 entitlement then
  cites 456743 (an Active spares contract wins; with none Active it falls back to the Estimate 456743, and the text then says
  "Estimate"). Tool 21345 (EM-22 / SP-4011) is covered by that spares contract, so it is not called "expired". Shots 4.6-2 and
  4.2b-10 were retaken with 456743 Active.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Open the **Spares desk**. Point at *Spares inbox – S4 requests EM-11..EM-32*, *S4 cases*, *Supply requests* and *Spares rules (configurable)* | "This is the spares desk. Customer requests arrive by email with PDFs, spreadsheets or text. The agent reads each one, opens a case per request, and applies Lam's rules from this table, not from code." [S4-V-06, S4-D-15, S4-D-16, S4-D-17] |
| 2 | **EM-11** (*PO 4500101011 attached (PDF)*) → **Run** → *Done* → open **SP-4001** → **Spares Fulfilment** | "The PO came as a PDF. The agent read the attachment itself: sender Ana Lopez, contact C-5006, Customer 1, Premium tier, ship-to 489. Entitlement is the spares contract sold in Scenario 3, 456743, so 98% within 3 days, priority 2, contract price. The reason is written on the case." [S4-4.1-01, S4-4.1-08, S4-4.1-18, S4-O-04, S4-V-10, S4-AI-03, S4-SE-06] |
| 3 | SP-4001 *Decisions*: **Not sold as a spare: 853-40010-001 → FRU** → **Approve** | "One line is a part Lam doesn't sell as a spare. It's blocked and the owner gets the FRU 853-40010-901 as the alternative. Approving adds the FRU to SAP order 8153489. The rest of the order was never held." [S4-4.2-E05, S4-D-07, S4-4.2-E11, S4-AI-07, S4-O-06] |
| 4 | Desk → **EM-12** (*PO 4500101012 – spreadsheet attached*) → **Run** → open **SP-4002** | "Same again from an Excel PO. Two exceptions: 839-11220-001 isn't extended to serving plant 4100 in MDM, and the PO price for 831-87374-086 is 90,000 against the contract's 96,000, outside the 2% tolerance. Each line gets its own task. The rest proceeds." [S4-4.1-02, S4-4.2-E06, S4-4.2-E10, S4-D-08, S4-4.2-08] |
| 5 | SP-4002 → **Approve** *Extend 839-11220-001 to plant 4100*, then **Approve** *Price discrepancy* | "The extension goes back to MDM as a lasting master-data fix, not a one-off override, and the line resumes by itself. The price is reconciled: the contract price stands and the customer is asked to correct the PO." [S4-4.1-E14, S4-4.4-07, S4-4.2-E10] |
| 6 | Desk → **EM-13** (*Release against blanket PO 9909*) → **Run** → open **BL-678678** | "A release against blanket 678678 / PO 9909 doesn't open a new case. It's added to the existing blanket case as release order 8155373, 831-87374-086 and 716-23455-121." [S4-4.1-E15, S4-V-05, S4-SE-02] |
| 7 | Desk → **EM-14** (*parts for Fab 1 and Fab 2*) → **Run** → open **SP-4003** | "Ana is authorised for Fab 1 and Fab 2. One order, 8173901, with ship-to 489 on one line and 300146 on the other. The strategy is ship complete from plant 4100, and the delivery date is worked out at each ship-to." [S4-4.1-E02, S4-4.1-E16, S4-ST-03, S4-D-01, S4-D-02] |

### Expected outcome
SP-4001 (SAP 8153489, FRU added), SP-4002 (SAP 8154748, plant extended in MDM, price reconciled), BL-678678 updated with release
8155373, SP-4003 (SAP 8173901, two ship-tos). Shots: 4.6-1 … 4.6-7 (2b, 4b, 6b, 7b case views).

### Reset
`seed_ext/s4.py` reset deletes every record created by the Spares Intake Agent (S4) (cases, orders, tasks, logs, supply requests,
notifications) and re-seeds EM-11..EM-32 as new. It also restores 778700, cases 1234/1235, orders 8013896/45635456 and Customer 3's credit hold.

## Scene 4.1c [4.10] – MyLam: spares order, order status and shipment tracking (Customer buyer)
> **PDF:** Use case 4.1, p37

### Before the demo
Do the common prep above. Sign in to MyLam as **Mei Chen**. Shipment **778700** (order 8013896) is delayed (seeded by the spares scenes).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | MyLam login page → `mei.chen@customer1.example` + passcode → **Sign in** → **Home** | "This is MyLam, Lam's customer portal. For the demo it's a page over Dynamics 365 data; in production it runs on Microsoft Power Pages. Mei is a buyer at Customer 1. Her home page shows open orders, delayed shipments, open cases and POs that need her action." [S4-D-03, S4-V-04] |
| 2 | Home → *Needs your attention*: **Shipment 778700** delayed | "She doesn't need to e-mail us to chase. The delayed UPS shipment is flagged, with what we're doing about it." [S4-V-04, S4-O-05] |
| 3 | **Orders & shipments** → order **8013896**: line committed 2026-07-08 (*you asked 2026-07-05*), **Shipment 778700 · UPS tracking 343245-67657 · Delayed** with explanation. Also order 8192660: a planned shipment shows *tracking number when it ships* | "Each order line shows the committed date next to the date she asked for, plus carrier, tracking number and status for each shipment. These are the SAP-confirmed commit dates and the delivery tracking from the spares scenes." [S4-4.1-23, S4-O-05, S4-V-04] |
| 4 | **New request** → **Order spares** → part `853-55120-001`, qty `1`, ship-to **300145 – Customer 1 Fab 1**, your PO `4500099412` → **Place order** | "Ordering is a form, not an e-mail. It goes to the same Spares Intake agent as e-mailed orders." [S4-D-03, S4-V-04] |
| 5 | Watch the tracker (about 20–40 s): **MYL-8002 → case SP-4201** → *Order placed - confirming with the factory* → **View orders** | "The agent checked the part, entitlement and ship-to, then booked it touchless in SAP with a committed date. Portal cases have their own number range, SP-42xx." [S4-4.1-23, S4-V-04] |
| 6 | **Orders & shipments**: **8196918**, *your PO 4500099412*, channel **Portal**, Confirmed, committed 2026-11-29, US Dollar 65,000 | "It appears straight away, with the committed date and channel Portal." [S4-4.1-23] |
| 7 | D365 → **Spares case lens (S4)** → **SP-4201**: channel **Web**, order **8196918**, qty 1, Contract 456743, commit 2026-11-29 | "On our side it's a normal spares case and sales order, created by the same agent, with nothing re-keyed." [S4-V-04, S4-O-03] |
| 8 | MyLam → **Ask MyLam** → "Where is shipment 778700 and when will it arrive?", then "What is the status of Customer 3 tool 77001?" | "Mei can ask in plain language and gets an answer from her own records, with a citation. If she asks about another customer's tool, it refuses: it only shares her company's data." [S4-O-05, S4-D-03] |

### Expected outcome
- The tracker shows `MYL-8002` → `SP-4201` → order **8196918** Confirmed: channel Portal, PO 4500099412, qty 1, USD 65,000, commit 2026-11-29.
- Integration log *PortalOrder* (Spares Intake, Completed). Case SP-4201 has origin **Web**.
- The 778700 answer cites `order-8013896`. The 77001 question gets "I can't find 77001 in Customer 1 APAC Ltd.'s records…" with *Scope rule*.

### Reset
Common prep step 1 (`--only gaps`) removes MYL-8002, SP-4201, order 8196918 and the portal logs.

Shots: `4.10-0.png` (login), `4.10-1a`–`1d` (home, orders, cases, equipment), `4.10-2a`–`2d` (order form, tracker, confirmed, orders), `4.10-3a`/`3b` (assistant), Spares case lens **SP-4201**, `D-2-SO8196918.png`, `D-6-PortalOrderLog.png`.

---

## Use case 4.2 – Order with a missing-price exception (p38)
> **Lam asks:** No customer price in SAP: an exception on the case, the pricing workflow resolves it, and the case continues automatically.
> **Scenes:** 4.2a, 4.2b

## Scene 4.2a [4.x agent run] – Missing price: typed exception, pricing workflow, automatic resume (Spares CSR / Pricing)
> **PDF:** Use case 4.2, p38 · **Run order:** Run after 4.1a

### Before the demo
- Run 4.1a first in this sitting: the Spares Intake agent creates case **SP-4103** from EM-03 and raises the missing-price task. Nothing to reset separately (same reset as 4.1a).
- On the case (SP-4103), use the **Spares Case Lens** tab for step 12.1.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 12 | **SP-4103** → task *Missing price* (completed; owner, priority Normal, SLA) → order line 1,500 | "No price for the quartz window. A typed exception went to the pricing workflow with an owner, a priority and an SLA. The price came back at 1,500, and the case resumed into SAP on its own. The task shows how long it was open. The pricing decision was the only manual step." [S4-4.2-01, S4-4.2-02, S4-4.2-03, S4-4.2-04, S4-4.2-06, S4-4.2-07] |
| 12.1 | On **SP-4103** → **Spares Case Lens** tab → **Send customer emails** → *Email thread*: *Order acknowledgment - Lam order 81xxxxx* (commit date) and *Part information* **Sent**; the line price 1,500 has source *Pricing Workflow* | "Once the price was in, the acknowledgment with the commit date went to the buyer without anyone touching it." [S4-4.2-05, S4-4.1-20, S4-4.2-07] |

### Expected outcome
EM-03 → **SP-4103** → task *Missing price* (completed) → PRW-xxxxx **1,500 USD** → automatic resume → SAP order, acknowledgment Sent. The Exception Resolution agent's next step on that task is shown in 4.1a step 14.

---

## Scene 4.2b [4.7] – Entitlement and validation exceptions (Spares CSR / Account team / Credit / Trade compliance)
> **PDF:** Use case 4.2, p38

### Before the demo
Scene 4.1b done (or run it on its own: only the desk is needed).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Desk → **EM-15** (*equipment 88790*) → **Run** → open **SP-4004** | "Tool 88790 isn't linked to any contract. The automated lookup fails, the entitlement agent checks contracts and the installed base, and it goes to tier 3, the account team, with the likely contract 86576." [S4-4.2-E01, S4-4.2-E03, S4-D-04] |
| 2 | SP-4004 → **Approve** *Entitlement Review* | "The account team confirms. The tool is linked to 86576, so the entitlement now sets the service level, priority and billing for this order." [S4-4.2-E04, S4-ST-09, S4-V-08] |
| 3 | Desk → **EM-16** (*equipment 64567*) → **Run** → open **SP-4005** | "Tool 64567 sits under two overlapping contracts: service contract 86501 and the new spares contract 456743, which applies from signature. The configured overlap rule, latest start date, picks 456743 and records both. No person is needed." [S4-4.2-E02, S4-4.1-E05] |
| 4 | Desk → **EM-17** (*equipment 88791*) → **Run** → open **SP-4006** | "Contract 80998 has expired. The Premium default terms apply: 3 days, priority 2, customer price. No exception, because the defaults are Lam configuration." [S4-4.1-E04, S4-4.1-E05, S4-V-09] |
| 5 | Desk → **EM-18** (*Customer 3, PO C3-88818*) → **Run** → open **SP-4007** | "Customer 3 is on credit hold in SAP. The whole order is held under the order-level blocking rule and goes to the hold-release workflow." [S4-ST-02, S4-4.2-E08, S4-D-13] |
| 6 | Desk → **EM-19** (*Customer 2, PO C2-77019*) → **Run** → open **SP-4008** | "Customer 2's order goes straight through at the same time. One customer's hold doesn't stop anyone else." [S4-4.2-E09] |
| 7 | SP-4007 → **Approve** *Credit Hold* | "Credit releases it in SAP. Order 8145720 is released with commit 2026-12-03, and the acknowledgment is drafted to Jonas Weber." [S4-4.2-E08, S4-4.1-20] |
| 8 | Desk → **EM-20** → **Run** → open **SP-4009** → **Approve** *Trade screen* | "One line, 853-55120-001, needs an export licence for this ship-to. Only that line goes to trade compliance; the rest of order 8117236 proceeds. Once cleared, the line is added." [S4-4.2-E07, S4-4.2-E11, S4-D-10] |
| 9 | Desk → **EM-21** (*URGENT expedite please*) → **Run** → open **SP-4010** | "Customer 4 is Basic tier and expedite isn't entitled. It's rejected automatically with reason EXP-NOT-ENTITLED, and the order proceeds as standard." [S4-4.1-E19, S4-D-02] |
| 9.1 | Spares case lens → **SP-4010** → **Expedite options** → *Validation results* ACTION *Expedite options for 716-99232-001 x2*: **Lateral transfer** from plant 1100 (10 on hand) 0 USD; **Faster transport** premium air [FASTER_TRANSPORT] 650 USD; **Allocation change** re-allocate 2 from **SP-4007** (Standard, Basic) [ALLOCATION_RULE] 0 USD. *Parts knowledge* stock by location *4100:40, 1100:10* | "Even when expedite isn't entitled, the CSR can see every way to bring the date in, each with its date and cost against the 5,000 USD threshold: a lateral transfer, faster transport, or a change in allocation. Allocation follows the rule in the table: machine down before expedite before standard, then Premium before Basic, then the requested date." [S4-4.5-02, S4-4.5-03, S4-4.5-01, S4-ST-04, S4-ST-03] |
| 9.2 | Same lens → **Apply faster transport** (SAP *ChangeShippingCondition*: premium air, commit 2026-12-03 → 2026-12-02, 650 USD within threshold) → **Apply allocation change** (SAP *ReallocateStock* 2 x 716-99232-001 SP-4007 → SP-4010, commit 2026-12-02 → 2026-11-30). History lists both with dates and cost | "Each option is applied in SAP and recorded on the case with its new date and its cost. The allocation change moves stock from a lower-ranked standard order, and that order moves to the supply date, so the trade-off is visible." [S4-4.5-02, S4-4.5-03, S4-ST-04, S4-4.4-E09] |
| 10 | Desk → **EM-22** (*MACHINE DOWN, tool 21345*) → **Run** → open **SP-4011** → read the override task → **Approve** | "Machine down is claimed, but the installed base says 21345 is Up, so it doesn't qualify. It goes to the escalation lead, who sees which cases the override would push back, here DRILL-9503. She approves, so machine-down priority goes to SAP." [S4-4.1-E17, S4-4.1-E18, S4-4.1-E20, S4-4.4-E06, S4-4.4-E07, S4-ST-04] |
| 11 | Desk → **EM-23** (*O-rings needed tomorrow*) → **Run** → open **SP-4012** → *Validation results* | "They asked for a date before the service-level date, but the commit 2026-12-01 meets the entitlement. The configured calendar, Taipei time zone and delivery at the ship-to with 1 day transit, so it proceeds as a standard order." [S4-4.1-E21, S4-4.1-E22, S4-4.1-E23, S4-ST-05] |
| 11.1 | Desk → **EM-33** (*Cancel order 8123982 line 10*) → **Run** → Spares case lens → **SP-4012**: line 10 **Rejected** (cancelled in SAP, not yet shipped) → **Send customer emails** → **Close as: Cancellation** → *Closure: Cancellation: confirmed* | "Not every cancellation is an exception. This line hadn't shipped, so the cancel rule allows it: SAP cancels the line, the customer gets the confirmation, and the case closes as a cancellation with the criteria recorded." [S4-ST-11, S4-ST-12, S4-O-02, S4-4.4-03] |

### Expected outcome
SP-4004 (link to 86576 approved), SP-4005 (overlap rule), SP-4006 (default terms, 80998 expired), SP-4007 (credit hold → released 8145720),
SP-4008 (continues), SP-4009 (trade cleared), SP-4010 (expedite rejected), SP-4011 (override approved), SP-4012 (date rule).
Shots: 4.7-1 … 4.7-11 (b/c are the case views).

### Reset
As scene 4.1b.

## Use case 4.3 – Parts request by a field service engineer (p39)
> **Lam asks:** The engineer requests a part from the work order, worked like a customer order. One shared run with use case 5.4.
> **Scenes:** 4.3a

> **4.3a** is the same live run as **5.4a**: the resident engineer requests a part from WO 34534 on the Field desk and it is worked like a customer spares order. WO 34534 is created in Scenario 5 (5.5a), so it is shown there. See [Scene 5.4a](#scene-54a-511--field-desk-parts-request-from-the-field-knowledge-escalation-pass-down-resident-field-service-engineer).

## Use case 4.4 – Order change and exceptions (p39)
> **Lam asks:** A change email links to the original case as an order-change task, not a new case; other in-flight events handled on the existing case.
> **Scenes:** 4.4a, 4.4b

## Scene 4.4a [4.x agent run] – Order change on the open case: a task, not a new case (Order admin)
> **PDF:** Use case 4.4, p39 · **Run order:** Run after 4.1a: the agent run turns change email EM-10 into the task

### Before the demo
- Run 4.1a first in this sitting: the same agent run reads change email **EM-10** and links it to the open case **1235** as an order-change task (reset restores case 1235 / order 8013896 at line 10 qty 2).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 13 | Case **1235** → task *Order change 8013896* (on the original case; EM-10 opened no new case) → order **8013896** line 10 qty **3** | "Mei adds one more pump to the machine-down order. Her email didn't open a new case: the agent linked it to case 1235 as an order-change task and changed line 10 from 2 to 3 in SAP." [S4-4.4-01, S4-4.4-02, S4-4.5-02, S4-4.4-03] |

### Expected outcome
EM-10 → case **1235** (no new case) → task *Order change 8013896* → line 10 qty **3**; fees Waived, change Complete (see 4.4b-3.1).

---

## Scene 4.4b [4.8] – Changes, cancellations, shortages, escalation, dormant part, part transition (Spares CSR / Escalations specialist)
> **PDF:** Use case 4.4, p39

### Before the demo
Scene 4.2b done. Cases **1234** (order 45635456, shipped) and **1235** (order 8013896, shipment 778700) are seeded.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Desk → **EM-24** (*Cancel order 45635456*) → **Run**; **EM-31** (*Change order 45635456 quantity*) → **Run** → open case **1234** | "Both arrived on the existing email thread, so they land on case 1234. No new case is opened. The material has shipped, so cancellation and change are both exceptions. A return request RMA-6180731 is created in SAP and linked." [S4-4.4-E01, S4-4.4-E02, S4-4.4-E05, S4-4.1-06, S4-SE-02] |
| 1.1 | Spares case lens → **1234** → *Customer and partners* (WB = workbook value): global parent **Customer 1 Global Corp.**, tier **T1**, owner **Mr. John Doe**, address *9F, Zhifu Rd., Zhongshan Dist., Taipei City 10466, Taiwan*, credit **Clear**, Incoterms **EXW**; partner **290** sold-to, **300145 F1-DOCK2**; *Order* 45635456: sold-to 290, buyer **201**, priority **Standard**, qty **1**. *Email thread*: the workbook email from **xyz <xyx@onsemi.com>**, received **2026-07-05**, subject **Customer 1 Purchase Order**, with EM-24 and EM-31 on the same thread | "These are the workbook values for Customer 1 and this order, straight from the records: global parent, tier T1, account owner John Doe, the Taipei address, sold-to 290, buyer 201, fab dock F1-DOCK2, standard priority, one unit, ex works. The original purchase-order email from the workbook is on the thread, and both later emails joined it." [S4-D-18, S4-D-19, S4-D-01, S4-4.1-06, S4-O-04] |
| 2 | Desk → **EM-25** and **EM-26** → **Run** → open case **1235** | "On 8013896 the turbo pump line can't be cancelled, so that's an exception. The earlier-delivery request was assessed for price, delivery, service level, fees and credit. It needs premium freight of 1,850 USD, so it isn't eligible for automatic change and goes to a CSR." [S4-4.4-E03, S4-4.4-02, S4-4.4-04, S4-AI-04, S4-D-09] |
| 2.1 | Case 1235 → SAP order **8013896** (Sales → Orders) | "Customer 1 buys in its own currency. The order is in New Taiwan Dollar on the customer's own price list, total NT$130,000." [S4-D-20, S4-4.1-17] |
| 2.2 | Products grid → line **(synthetic) Turbo pump** | "The line isn't a manual override. Pricing comes from the price list: 2 at NT$65,000 each." [S4-4.1-17, S4-D-05] |
| 2.3 | Price List → **Customer 1 APAC Ltd. - Customer Price List (TWD)** → **Price List Items** | "This is the customer-specific price list, CPL-100245, in TWD. It's the source for that price." [S4-D-20, S4-D-05] |
| 2.4 | Back to case 1235 → **Spares Fulfilment** | "The spares console shows the same thing: price list and currency under the SAP order, and NT$65,000 with source Customer Price on the line." [S4-4.1-17, S4-D-20] |
| 3 | Case 1235 → **Approve** *Fee approval* (and the non-cancellable task) | "The CSR approves the fee. SAP is changed, the line is revalidated and the revised commitment, fees and terms are confirmed to the customer." [S4-4.4-E04, S4-4.4-05, S4-4.4-07] |
| 3.1 | Spares case lens → **1235** → *Order change*: EM-10 line 10 qty 2 → 3, Fees **Waived**, Approval **Auto Approved**, Status **Complete**; *Shipments*: **778700** ship-from **Livermore**, ship date **2026-07-06**, UPS 343245-67657; *Entitlement applied*: machine-down, Premium, contract 456743, fees waived [CHANGE_FEE_WAIVER]; validation *Change assessment* for EM-26 (premium freight 1,850 USD → CSR) | "The change-assessment agent looked at both changes. Mei's quantity change is covered by the machine-down entitlement: fees waived, approved automatically and complete in SAP. The earlier-delivery request needs premium freight, so that one went to the CSR. Both decisions sit on the case." [S4-4.4-02, S4-4.4-03, S4-4.4-E04, S4-AI-04, S4-D-18] |
| 4 | Desk → **EM-27** (*bellows assemblies*) → **Run** → open **SP-4013** | "No stock anywhere. The shortfall against the 3-day service level is on the case. A supply request with the need date goes to supply chain. Expedite to 2026-12-05 costs 7,200 USD, over the 5,000 threshold, so a spares escalations specialist child case SP-4014 is opened." [S4-4.5-01, S4-4.5-03, S4-4.5-05, S4-4.5-09, S4-4.5-E02, S4-SE-05, S4-D-11, S4-O-07] |
| 4.1 | Service → **Spares measures (S4)** → **Run SAP back-order processing (716-23989-009)** → Spares case lens → **SP-4013**: History *SAP back-order processing (rank 1 by priority/entitlement: Standard, Premium): commit 2026-12-18 → 2026-12-21 from supply SR-716-23989-009*; line commit 2026-12-21; *Source-system calls*: Kinaxis SupplyRequest | "When supply is confirmed, SAP back-order processing re-confirms the open lines in allocation order, and the new commit date comes back to the case. Nobody updates it by hand." [S4-4.5-07, S4-4.5-06, S4-ST-04, S4-4.5-E02] |
| 5 | Desk → **EM-28** → **Run** → open **SP-4015** | "A second customer orders the same part. It links to the same shortage record, SR-716-23989-009, because consolidation is switched on in the rules." [S4-4.5-E03, S4-4.5-E04] |
| 6 | SP-4013 → child **SP-4014** → **Approve** the escalation | "The specialist decides to pay the expedite. Supply moves to 2026-12-05, commitments are revised on both cases, and customers are told according to their preferences." [S4-4.5-09, S4-4.5-07, S4-4.5-08, S4-O-06] |
| 7 | Desk → **EM-29** → **Run** → open **SP-4016** | "A routine supply request. The supply commit still meets the service level, so no exception is raised." [S4-4.5-E01, S4-4.5-04, S4-4.5-06] |
| 8 | Desk → **EM-30** (*legacy heater*) → **Run** → open **SP-4017** → **Approve** *Verify supplier lead time/cost* | "815-348982-090 hasn't been ordered for over 24 months, so it's dormant. The commit isn't set from the stored lead time. The supplier verifies 40 days at 61,500 USD first, then the commit is 2027-01-05." [S4-4.5-E05, S4-D-09, S4-D-12] |
| 9 | Desk → **EM-32** (*lift pins*) → **Run** → open **SP-4018** | "Short on 716-23455-121, but expedite at 2,400 USD is under the threshold and restores the service-level date, so it's approved automatically and the case returns to the automated flow." [S4-4.5-04, S4-4.5-03] |
| 10 | Field Service → **Field Changes / PCNs** → **LN-4402** → *Affected open spares cases* | "When a part transition notice arrives, the open spares cases it touches are identified across customers, so nobody has to search." [S4-4.4-E14, S4-D-13] |

### Expected outcome
1234: RMA-6180731, two exceptions open. 1235: fee approved, commit 2026-11-27. SP-4013/SP-4015 on SR-716-23989-009, SP-4014 decided.
SP-4016 routine. SP-4017 commit 2027-01-05. SP-4018 expedite auto-approved. Shots: 4.8-1 … 4.8-10.

### Reset
As scene 4.1b.

## Use case 4.5 – Case-to-supply resolution (p40)
> **Lam asks:** Stock can't meet the entitled service level: supply resolved from the case and the customer commitment kept current, without leaving the case.
> **Scenes:** 4.5a, 4.5b

## Scene 4.5a [4.x agent run] – Shortfall solved from supply without leaving the case; commit revised (Order admin)
> **PDF:** Use case 4.5, p40 · **Run order:** Run after 4.1a (same agent run as 4.4a)

### Before the demo
- Same agent run as 4.4a (run 4.1a first). Continue on case **1235**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 13 | Same case **1235** → shipment **8013896-10-X1** → revised-commit draft *RE: Turbo pump order 8013896* | "Kinaxis says no free stock until Dec 9, so it proposes a lateral transfer from Singapore arriving Nov 25. Machine-down policy auto-approves it and the buyer gets the revised commit, all from the case." [S4-4.4-01, S4-4.4-02, S4-4.5-02, S4-4.4-03] |

### Expected outcome
Kinaxis Lateral Sourcing (2100) → shipment 8013896-10-X1, commit **2026-11-25**, revised-commit draft for the buyer. The Exception Resolution agent's next step on the change task is in 4.1a step 14.

---

## Scene 4.5b [4.9] – Shipment events, delivery, invoice and close-out, supply slip, quality block (Spares CSR / Quality)
> **PDF:** Use case 4.5, p40

### Before the demo
Scenes 4.1b, 4.2b and 4.4b done (at least EM-14, EM-18, EM-25/26, EM-27/28, EM-29, EM-32).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Case **1235** → *Shipments* → **778700** (UPS 343245-67657) → **In transit** | "Carrier events come back to the case. 778700 is in transit, and the agent drafts a 'shipped' update for Mei Chen, following her notification preferences." [S4-ST-06, S4-4.1-21, S4-4.1-E07] |
| 2 | 778700 → **Delay 2d** | "The carrier reports a 2-day delay. It's routed to the case as a transit-delay exception, the delivery moves to 2026-07-10, and the revised date goes to Mei because she opted in to delay notices." [S4-4.1-E08, S4-4.1-E09, S4-ST-08, S4-4.1-22] |
| 3 | 778700 → **Delivered** | "Delivery and proof of delivery are recorded on the case." [S4-ST-07, S4-D-18] |
| 3.1 | Spares case lens → **1235** → **Send customer emails** (revised commit, fees and terms **Sent**) → **Close as: Change** → *Closure: Change: applied* | "The applied change is confirmed to Mei, with the revised commitment, the waived fees and the terms, and the change case closes with its criteria." [S4-ST-11, S4-ST-12, S4-4.4-05, S4-O-02] |
| 4 | **SP-4018** → **SAP shipment events** | "SAP's shipment for order 8134675 comes back with carrier and tracking. Each partial shipment carries its own status." [S4-4.1-E07, S4-O-05] |
| 5 | **SP-4003** → **Close case** | "Close-out is by transaction type. For an order: delivered and invoiced. Both shipments get proof of delivery, SAP posts invoice INV-9474243 for 21,000 on 30 Net terms, and the case closes with the criteria recorded." [S4-ST-11, S4-ST-12, S4-O-02, S4-D-18] |
| 6 | **SP-4007** → **Close case**, then Agent Actions → **Parts knowledge candidate from case SP-4007** | "An exception case also leaves its resolution as a parts knowledge candidate on the case, not a separate article." [S4-4.4-08, S4-ST-12, S4-K-01] |
| 6.1 | Spares case lens → **SP-4104** → **Send customer emails** → **Close as: Order** → *Closure: Order: delivered (1 shipment(s) POD) + invoiced (INV-xxxxxxx, 8,000, 30 Net)* | "An order closes when it is delivered and invoiced, and the proof is on the case." [S4-ST-11, S4-ST-12, S4-O-02, S4-D-18] |
| 6.2 | Lens → **SP-4105** → **Close as: Inquiry** → *Closure: Inquiry: answered* | "The technical question closes as an answered inquiry. No order, so there is no entitlement to apply." [S4-ST-11, S4-O-02] |
| 6.3 | Lens → **SP-4107** → **Close as: Rejection** → *Closure: Rejection: customer told*, with the CSR decision and reason | "The out-of-scope request closes as a rejection, with the reason recorded and the customer told." [S4-ST-11, S4-ST-12, S4-O-08] |
| 7 | Case **1234** → **Close case** | "If linked work is still open, here the change and cancellation exceptions, the closure criteria are recorded but the case stays open, and it says why." [S4-ST-12, S4-O-01] |
| 8 | Desk → *Supply requests (shared shortages)* | "Every supply request shows need date, supply commit and linked cases." [S4-O-07, S4-4.5-06, S4-D-12] |
| 9 | Row **SR-716-23989-009** → **Slips 1d** → open **SP-4015** history | "Kinaxis moves supply by a day. Both customer commitments move. The slip is within the 2-day rule and both buyers opted in to commit changes, so they're told automatically." [S4-4.4-E10, S4-4.4-E08, S4-4.5-E06, S4-4.5-E07, S4-4.4-E09] |
| 10 | Same row → **Supplier slips 4d** → open **SP-4013** → *Decisions* | "A 4-day slip puts the commitment at risk. It's more than 2 days, so a CSR reviews it before the customer hears anything." [S4-4.5-E06, S4-4.4-E10, S4-4.4-04] |
| 11 | SP-4013 → **Approve** *Supply slip* | "After review, the revised date goes to Jane Smith according to her preferences. Every commit change is in the case history." [S4-4.5-E07, S4-4.5-08, S4-4.4-E09, S4-4.4-E08] |
| 12 | Desk → **ComplianceQuest: confirm quality issue on 716-98900-001** → open **SP-4016** → *Decisions* | "ComplianceQuest confirms QN-7781. The governed rule proposes holding the 3 open lines and returns, and the affected orders and cases are listed. Nothing is applied yet." [S4-4.4-E11, S4-4.4-E14, S4-D-13] |
| 13 | SP-4016 → **Approve** *Quality disposition QN-7781* | "A person approves the disposition. The lines go to Exception, and customers are notified only through the channels they chose." [S4-4.4-E15, S4-4.4-E11, S4-ST-06] |
| 14 | Desk → **Negative test: quality issue on 716-99232-001 (no rule)** | "Without a governed rule, nothing is blocked. 5 open lines continue and the quality engineer is informed." [S4-4.4-E12] |
| 15 | Desk → *Spares rules (configurable)* | "All of this is configuration: case hierarchy, duplicate policy, blocking rules, notifications, closure rules, date rules, thresholds and the data-pack version stamped on every case." [S4-D-16, S4-V-06, S4-4.1-E11, S4-4.1-E23, S4-D-22] |
| 15.1 | Service → **Spares measures (S4)** (computed live from demo data): touchless rate, intake → SAP order, **time to disposition** (non-order requests), **entitlement check** median response time, classification accuracy, email → case; *Email-to-case reconciliation* (received = processed = linked, duplicates 1, lost 0); *Touchless by transaction type* | "These are measured from the demo records, not typed in: touchless share by transaction type, time from intake to the SAP order, time to disposition for non-order requests, entitlement check response time, and a reconciliation that every email reached a case with none lost or duplicated." [S4-M-01, S4-M-02, S4-M-03, S4-M-06, S4-N-04] |
| 15.2 | Same page → *Expected classification and outcome per email*: each EM with expected type (rule *EXPECTED_INTENT*), agent classification (**match** / **differs**), case and actual outcome; *Source-system calls (simulated endpoints)* | "Every seeded email has an expected classification. The agent matches on almost all; the two that differ are shown, not hidden. Next to it, every case and its outcome." [S4-M-04, S4-O-01, S4-O-02, S4-D-15] |
| 15.3 | Same page → *Spares Rules configuration*: case model (*CASE_PER_REQUEST*, *CASE_HIERARCHY*, *CASE_NUMBERING*), *CLOSE_RULES*, *DUPLICATE_POLICY*, *DEFAULT_TERMS_BASIC/PREMIUM*, *DATE_COMPARE_RULE*, *BLOCKING_RULES*, *ALLOCATION_RULE*, *BACKORDER_RULE*, *EXPEDITE_OPTIONS*, *SHORTAGE_CONSOLIDATION*, *VALIDATION_SOURCES* | "The table holds orchestration settings only. Credit, trade and price rules stay in SAP, and customer and ship-to rules stay in the master data. The agent asks those systems; we don't rebuild their rules here." [S4-D-16, S4-V-06, S4-4.2-08, S4-4.1-E05, S4-4.1-E11, S4-4.5-E04] |
| 15.4 | Service → **Spares case lens (S4)** → case switcher: any S4 case shows status, intent, urgency, commit, closure, entitlement applied and workbook values | "Any case can be opened here to see where it ended: its state, how it closed and the entitlement it used." [S4-O-02, S4-O-04, S4-ST-12] |

### Expected outcome
778700 Delivered on 1235. SP-4003 and SP-4007 Problem Solved, with invoices and closure criteria. Knowledge candidate on SP-4007.
1234 open with criteria. SR-716-23989-009 commit 2026-12-10, slip approved on SP-4013. QN-7781 applied on SP-4016.
No-rule test logged. Shots: 4.9-1 … 4.9-15 (b variants are the case views).

### Reset
As scene 4.1b. The slip and quality buttons can be pressed again after a reset only. Each slip moves the dates again.

## Scenario 5 – Field service (PDF p44–50)

## Use case 5.1 – Install planning and scheduling of the Scenario 1 tool (p45)
> **Lam asks:** From the confirmed shipment: install planned as a project with a parent install WO and task WOs, an AI micro-schedule the lead reviews, closed with customer sign-off.
> **Scenes:** 5.1a, 5.1b

## Scene 5.1a [5.1] – Install micro-schedule (Install lead / Planner)
> **PDF:** Use case 5.1, p45 · **AI step:** §9.4 AI step · p49

### Before the demo
- Reset: `--only fieldservice` (run it **after** `--only spares`, because the spares step does not touch Field Service). WO **34536** (Kiyo GX install for tool 21345, move-in **2027-01-10**, target 2027-03-10) comes back with no tasks, no child WOs and its two seed placeholder bookings (Joseph Aurore + Matt Kolb).
- **Start from Presenter mode:** Command Center → **Present** → Scenario 5 (press **5**). The light should be *Ready* (WO 34536 with no plan, tool 21345 Up, no ALM- cases, SR-5301 open, WC-5501 Submitted); scene 5.1a opens WO **34536** on its **Overview** tab. *Classic path:* Lam Demo → Field Service → **Work Orders** → **34536** → tab **Lam Field Service**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | WO 34536 → **Overview**: *Customer move-in* 2027-01-10, *No micro-schedule yet*. (*Classic path:* tab **Lam Field Service**, Part Shortages field) | "The tool has shipped. The install WO was created with warranty entitlement. Today the install lead builds the plan by hand from a 60-page procedure." |
| 2 | Overview → **Build micro-schedule** (~15 s; Agent run pane). *Classic path:* ribbon **Build Micro-Schedule** | "The Field Service agent reads the published install procedure KB-2001 v7: steps, skills, headcount, parts, safety and QC checkpoints." |
| 3 | Overview Gantt *Micro-schedule · 10-hour shifts from move-in*: 8 steps in 3 phases (*Classic path:* Service Tasks grid, each task with *Planned* window, skills, safety, QC) | "Eight tasks on 10-hour shifts from move-in. Each task cites its procedure step." |
| 4 | Gantt pills: Step 6 *Pulled ahead*; Step 4 *Waits for kit* (716-98900-001); *Install complete* stat | "Kinaxis says the process-module kit was damaged in transit and the next supply is Jan 15. So the agent pulled RF and software configuration (step 6) ahead of the kitted step. Sequence 1 > 2 > 3 > 6 > 4 > 5 > 7 > 8, finish Jan 18, 51 days ahead of target." |
| 5 | Agent run pane timeline (*Classic path:* Integration Logs): `MicroSchedule` + Kinaxis `SupplyCheck` | "The supply check is a logged Kinaxis call." |
| 6 | *Micro-Schedule Agent* card: **Awaiting you** · *Decided when you Release the install plan* → (optional: edit a task's duration on the Service Tasks grid) → Overview **Release schedule** (~40 s). *Classic path:* ribbon **Release Schedule** | "The install lead reviews it. Nothing goes to the crew until a person releases it. Reviewer edits are kept." Add: "Releasing is the human decision: the agent's card now shows Accepted, or Modified if the plan was edited, with who and when." |
| 7 | Overview card *Released as 3 phase work orders*: **34536-1 / -2 / -3** (Move-in and facilities; Build and configure; Qualify and sign-off); Gantt *Crew · released bookings* (*Classic path:* Related → Work Orders → Bookings) | "Release creates the phase work orders and 18 shift bookings for Joseph and Matt, and cancels the placeholders." |
| 8 | Cases: **FP-51xx** (Field parts, Expedite) → Integration Log SAP `CreateSparesOrder` | "The short kit becomes a field parts request in the same spares flow as Scenario 4: SAP order, commit Jan 14." |
| 9 | **(Customer date change)** Change **Move-in Date** to **2027-01-12** (tab **Lam Field Service**) → Save → Overview **Re-plan** (*Classic path:* ribbon **Build Micro-Schedule**) | "The fab slips move-in by two days. The agent re-plans: status *Re-plan Proposed*, and the outcome lists which tasks moved." |
| 10 | Overview card *Re-plan for the new move-in date* → **Approve re-plan** → Schedule Board (Joseph Aurore, Matt Kolb, Jan 2027) | "One click shifts the phase WOs and every booking by two days. The field parts case is reused, not duplicated." |
| 11 | **(AI: Micro-Schedule agent)** WO 34536 Overview → *Micro-Schedule Agent* card: *Procedure read by the Micro-Schedule model: 8 tasks; dependencies beyond the step order…* → Agent Actions → *Micro-Schedule: WO 34536*: **AI Path = AI**, Human Decision *Accepted* | "The model reads the procedure, in whatever layout it's written, into steps and dependencies. That's how it knows step 6 needs only power and facilities and can run alongside the kitted steps. Code checks every step and dependency against the procedure, then does the scheduling arithmetic." |
| 12 | **(Knowledge in the flow)** WO 34536 → tab **Reference** → *Knowledge articles*: **KB-2001** *Kiyo GX install procedure rev 7* and **KB-2003** *Confined-space parts install and Dextro Cobot* → **View** | "The procedure the agent planned from and the safety article are on the work order, on the web and in the mobile app. Articles linked to the incident type and product follow every new work order of that type. Note: export control is enforced by the knowledge service the agents and Troubleshooter use; this demo org has one admin user, so the standard Dataverse article list does not show that restriction." |

### Expected outcome
| Step | Result |
|---|---|
| Build | 8 tasks (line order = step), sequence **1 > 2 > 3 > 6 > 4 > 5 > 7 > 8**, finish **2027-01-18**; Status **AI Draft**; Kinaxis SupplyCheck: 716-98900-001 x6 short, next supply 2027-01-15, plant 4100 |
| Release | Status **Released**; child WOs **34536-1** (Jan 10–11), **34536-2** (Jan 11–16), **34536-3** (Jan 16–18); **18** shift bookings (JA + MK); placeholders cancelled; field parts case **FP-5101** → SAP spares order, commit 2027-01-14 |
| Re-plan (move-in 01-12) | Status **Re-plan Proposed**; "RE-PLAN for the customer's move-in change 2027-01-10 -> 2027-01-12 (4 task(s) moved)" |
| Re-release | 34536-1 now Jan 12–13, bookings shifted; *"Field parts case FP-5101 already open"* |

The parent WO shows system status *Unscheduled* after release (its placeholder bookings are cancelled; the work is booked on the child WOs). The full outcome text is in the log's **Response** when the Business State is cut at 400 characters.

### Reset
`--only fieldservice`.

### Troubleshooting
| Symptom | Fix |
|---|---|
| No **Build Micro-Schedule** button | Only on Install-type WOs that are open. Run the UI and ribbon publish, then hard refresh (Ctrl+Shift+R). |
| Overview shows **Rebuild** / **Re-plan** instead of **Build micro-schedule** | The WO already has tasks: Build shows only before the first plan. Run the reset, or use Rebuild. **Re-plan** appears once the schedule is Released; **Approve re-plan** once the re-plan is proposed. |
| **Release Schedule** hidden | Status must be AI Draft, In Review or Re-plan Proposed. Build first. |
| Log stays *Sent* | Check `/health`; the sweeper retries Sent logs every 30 s. |

---

## Scene 5.1b [5.7] – Tool install from shipment to signed acceptance (Install Planner / Service Coordinator / Customer)
> **PDF:** Use case 5.1, p45 · **Run order:** Run after 5.1a

### Before the demo
- Gaps reset has run (`seed_ext\s5a.py`). It does the following:
  - Reopens install WO **34536** and phases 34536-1..3 (Scheduled, sign-off Open).
  - Deletes 34536-4, the shipment WO for 97325 and VIS-* cases.
  - Re-creates the 34536 pre-shipment shortage log.
- Built by `provision\gap_s5a.py` and `integration\ext\s5a.py`. Web resources: `lam_/html/gap_s5a_macro.html` (macro-schedule) and `lam_/html/gap_s5a_closeout.js` (close-out cards on `workorder.html`).
- Data: the workbook install example is **Customer 3, equipment 97325**. The shipment step creates the install record for 97325 live. The rest of the install close-out runs on the pre-built 54645 install, **WO 34536** (Customer 1, Fab 3), which already has its micro-schedule phases.
- All IDs are synthetic, and Workday, SAP and Teamcenter are mocked endpoints. Say so.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Field Service app > open web resource **Install macro-schedule** (`gap_s5a_macro.html`). Point at the install rows with **Parts risk** / **Labor risk** chips and the shortage projected ship date. | "Every install sits on one macro-schedule with its parts and labour risk. A shortage on the sales-order BOM, with the projected ship date from SAP, shows against the install before anything ships." [S5-UC5.1-03, S5-UC5.1-18] |
| 2 | Click **Simulate SAP shipment** (97325). Wait for the green result: install WO **34537** created. | "The confirmed SAP shipment creates the install record. It carries tool 97325, configuration, Customer 3 site, target window and the warranty entitlement. No install work order existed before the shipment." [S5-UC5.1-01, S5-UC5.1-02, S5-SE-01, S5-ST-02] |
| 2.1 | WO 34537 > Overview > **Build micro-schedule**. Point at the task lanes. | "The macro-schedule window becomes a micro-schedule of install tasks, each with duration, skill and crew." [S5-UC5.1-08] |
| 2.2 | Click **Release: one child WO per task**. Result: **34537-1 … 34537-8**. The kids card reads *Released as 8 task work orders*. | "Each task is released as its own child work order with its own promised window and bookings, so the crew sees exactly one task at a time." [S5-UC5.1-08] |
| 2.3 | Click **Task slips +7 days**. The conflict card appears: *Matt Kolb (ENG-MK) double-booked 2027-03-04: certification course*. | "A task slips a week. The platform moves every later task and re-checks the crew. The move collides with Matt's certification course, so the conflict is flagged before anyone is double-booked." [S5-UC5.1-11, S5-UC5.1-15] |
| 2.4 | Click **Approve re-plan**. The result is red: *Re-plan NOT approved … 1 conflict*. | "The planner cannot approve a re-plan that still has a conflict." [S5-UC5.1-15, S5-UC5.1-17] |
| 2.5 | Click **Resolve conflicts**. Read the trail: *ENG-KM: no Fab 3 badge; ENG-AS: SELECTED*. | "The substitute is chosen on skill, site badge, export class and availability. Kenji has no Fab 3 badge, so Ana Silva replaces Matt." [S5-UC5.1-17, S5-ST-03] |
| 2.6 | Click **Approve re-plan**. The result is green: *Released*. Child WOs now run 1–6 March, booked to ENG-JA and ENG-AS. | "The approved re-plan updates the child WOs and the bookings together. The install stays on one record." [S5-UC5.1-11, S5-UC5.1-17] |
| 3 | Open WO **34536** > Overview. Scroll to the close-out card: phases, shortages against the tasks they affect, service level. | "The shipment you just saw created the install for 97325, Customer 3. For the close-out I switch to an install already running on the same flow: tool 54645 for Customer 1, WO 34536, signed off at the end. The parent WO has child phase WOs from the approved micro-schedule, each with tool, configuration, as-shipped BOM, procedures and warranty. Both shortages appear against the tasks they block." [S5-UC5.1-09, S5-UC5.1-20, S5-UC5.1-18, S5-SE-01] |
| 4 | Click **Send labour demand to Workday Adaptive**. Point at the result *sent to Workday Adaptive (WDA-?)* and the **Install record** card: tool 54645, configuration, site 300145, target window to **2027-03-10**, entitlement Warranty; *Progress vs plan*. | "Resource demand is derived from the micro-schedule and sent to workforce planning in Workday Adaptive, which returns demand WDA-?. The install record carries tool, configuration, site, the target completion window and the warranty entitlement, and progress is tracked against the micro-schedule." [S5-UC5.1-07, S5-UC5.1-01, S5-UC5.1-02, S5-UC5.1-10] |
| 5 | Click **Simulate goods receipt**. | "When the short part arrives, the Lam rule INST-02 creates WO 34536-4 to install it. No one rebuilds the plan." [S5-UC5.1-22] |
| 6 | Click **Add case for portal visibility**. | "The customer asked to see the install on their portal, so a visibility case VIS-… is attached. It does not re-triage the work or change entitlement." [S5-V-12, S5-UC5.1-23, S5-UC5.1-24] |
| 7 | Click **Acceptance vs as-shipped**. Result: **MATCH** per position. | "At acceptance the installed configuration is checked against the as-shipped baseline and recorded on the installed base. Progress is tracked phase by phase against the micro-schedule." [S5-UC5.1-12, S5-UC5.1-10] |
| 8 | Click **Generate service report**. | "The service report lists labour, parts and basis per line and is presented to the customer." [S5-UC5.1-13] |
| 9 | In the signature pad choose **Jane Smith (Buyer)**, draw, then click **Sign and close**. The result is red: rejected. | "Which contracts need sign-off, and which role may sign, is configured per contract. A buyer cannot accept an install, so the platform refuses." [S5-UC5.2-45] |
| 10 | Choose **Lin Wu**, draw, then click **Sign and close**. | "Lin Wu has the authorised role. The signature closes 34536 and all its phase WOs. The visibility case closes with the work order." [S5-UC5.1-13, S5-UC5.1-25, S5-ST-08, S5-V-01] |
| 11 | Point at the closed card: signer, time and report. | "Demand, schedule, install, acceptance, sign-off and closure all ran on one record." [S5-V-01, S5-SE-05] |

## Use case 5.2 – Service event covered by entitlement (p46)
> **Lam asks:** A covered, connected tool alarms: the coordinator accepts the case, AI proposes the work order, fixed over two shifts with knowledge and experts, debriefed once.
> **Scenes:** 5.2a, 5.2b

## Scene 5.2a [5.2] – EI alarm → covered break-fix (Coordinator / Planner / Engineer)
> **PDF:** Use case 5.2, p46 · **AI step:** §9.4 AI step · p49

### Before the demo
- Reset: `--only fieldservice`. Tool **21345** (Kiyo GX, Fab 1) is *Up*, has no ALM case, and on the alarm date 2027-01-10 is covered by spares contract **456743**'s machine-down break-fix entitlement (from 2027-01-01). On demo day (Dec 2026) it has no cover, which is why the portal request in 5.3a step 8 is billable.
- New cases, work orders and tasks the agents create are owned by the case owner (or the account owner), not the integration app user.
- Presenter mode → Scenario 5 → scene 5.2a opens tool **21345 - Kiyo GX**. *Classic path:* Lam Demo → Field Service → **Tools (Customer Assets)** → **21345 - Kiyo GX**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Tool 21345 → **Simulate EI Alarm** (ribbon; tools keep the classic form) | "Equipment Intelligence on the Fab 1 EI server raises turbo pump vibration at 2:14 AM, then fires the same alarm again five seconds later." |
| 2 | Agent run pane / notification → Integration Logs `Alarm` ×2 (inbound) | "Two alarms in, one case out. The duplicate is linked, not a second case." |
| 3 | Cases → **ALM-5001** (Machine Down, Critical) → **Story**: *Signal* and *Coverage* chapters (*Classic path:* tab *Lam Case*) | "Coverage is checked at alarm time. Spares contract 456743 gives 21345 a machine-down break-fix entitlement from 1 January, so this alarm is covered. The tool is marked Down." |
| 3.1 | Field Service app > open web resource **Intake board** (`gap_s5a_intake.html`). | "Every service request lands on one intake board, whatever channel it came from." [S5-V-08, S5-ST-01] |
| 3.2 | Click **Simulate customer email**. Result: case **SR-53xx** (Email, tool 12545). | "A customer email becomes a case with the tool, site and coverage resolved." [S5-V-08, S5-ST-01] |
| 3.3 | Click **Log phone call**. Result: case **SR-53xx** (Phone, tool 77001, Customer 3, warranty). | "A phone call logged by the coordinator goes through the same intake and the same entitlement check." [S5-V-08, S5-ST-01] |
| 3.4 | Click **AI assistant request**. Result: case **SR-53xx** (AI, tool 98754). | "A request through the AI assistant arrives in the same queue. Three channels give one intake process." [S5-V-08, S5-ST-01] |
| 3.5 | Open the phone case > **Story** > click **Review & accept case**. Result: *Reviewed and accepted by …*; the next step becomes **Troubleshoot & propose**. | "A coordinator reviews and accepts the case before anything is dispatched. Acceptance is recorded with name and time." [S5-V-10, S5-UC5.2-01] |
| 3.6 | Back to case **ALM-5001** → **Story** → click **Review & accept case**. Result: *Reviewed and accepted by* your user name, with the time; the next step becomes **Troubleshoot & propose work order**. | "The alarm opened the case, but nobody dispatches from an alarm alone. The coordinator reviews and accepts it, and the acceptance is recorded with name and time. Later the work order itself is accepted separately at step 6, so both reviews are on record." [S5-V-10, S5-UC5.2-01, S5-UC5.2-04] |
| 4 | Story → *Diagnosis* chapter → **Troubleshoot & propose work order** (*Classic path:* ribbon **Troubleshoot & Propose WO**) | "The Troubleshooter answers only from governed knowledge. KB-2002 says replace the turbo pump. The WO Generation agent proposes the work order." |
| 5 | Story → *Diagnosis* review bar (Troubleshooter) → **Accept**; *Work order* chapter: WO **3453x** (AI Draft), review bar **Awaiting you** (decided on Accept & schedule) → **Work order 3453x** (top right) → WO **Overview**: task *Replace the turbo pump [KB-2002 v1]*, part 853-55120-001, safety: **COBOT-01** lift | "Covered → Entitled. The pump weighs 32 kg, so the procedure calls for the Dextro cobot and the two-person rule." Add: "Each agent step has a review bar. The coordinator accepts the diagnosis here; if it were wrong she'd modify or reject it with a reason, and that feedback is kept with the agent's output." |
| 5.1 | Point at the WO header: status **AI Draft**, review bar **Awaiting you**; *Crew* and *Parts* chapters are empty (no booking, no release, no field parts case) | "This is the agent's proposal, not a work order anyone can execute. While it's AI Draft it can't be scheduled, released or sent to the field, and no parts are ordered. It becomes a real work order only when the coordinator accepts it in the next step; reject it and nothing ever went out." [S5-AI-05, S5-UC5.2-03] |
| 6 | Back on the case → Story → *Crew* chapter → **Accept & schedule** (or WO Overview **Accept & schedule**; *Classic path:* ribbon **Accept & Schedule**) | "The coordinator accepts. Now watch the ranking." |
| 7 | WO Overview → *Why this engineer* card (*Classic path:* Agent Actions → *Scheduling: WO 3453x* trail) | "Kenji is the best first-time-fix engineer, but he's not export-control eligible for this tool class. Ana has no Fab 1 badge. Joseph is busy on the install. Priya gets it, and the cobot is booked in the same slot as one assignment." |
| 7.1 | Field Service → **Resources** → **LSP-01 Partner Engineer (LSP)**: characteristics *Badge-Fab 1*, *EC-1*, *Kiyo GX L1*. | "Outsource partners sit in the same resource pool as Lam engineers, with their own skills, badges and export-control class. The same checks apply: LSP-01 has EC-1, not EC-2, so it is excluded for this Kiyo GX job just as Kenji is." [S5-ST-03, S5-D-11, S5-UC5.2-08] |
| 8 | Story *Crew* and *Parts* chapters (Bookings: ENG-PN + COBOT-01, 2027-01-10 04:15–10:15 UTC; field parts case **FP-51xx** (Machine Down) → SAP order) | "The pump goes into the spares flow with machine-down urgency." |
| 9 | Story → *Fix & debrief* chapter → **Debrief** (~15 s). *Classic path:* WO ribbon **Complete & Debrief** | "One debrief updates everything." |
| 10 | Story *Fix & debrief* chips (*Installed base → steward*, *ComplianceQuest*, *SAP confirmation*) and *Learn* chapter: KB draft with the Knowledge Drafter review bar → **Accept**. Detail (classic): IB Change Reviews (853-55120-001 → TP-xxxxxx), Integration Logs CQ `FailureRecord` + SAP `ServiceConfirmation`, Knowledge Articles (draft, source Debrief), WO Notes (pass-down), tool 21345 *Up* | "Installed base change goes to the data steward, the failure record to ComplianceQuest, the confirmation to SAP with no invoice because it's entitled. The Knowledge Drafting agent writes a candidate it cannot publish, and drafts the shift pass-down." |
| 10.1 | Integration Logs → **SAP Service Mgmt ServiceConfirmation** for WO 34538. Point at *Business State While Held*: *service confirmation SC-?; cost 43,100 USD posted?* and the request JSON: workOrder, laborHours 6.0, parts, **billingBasis Entitled**. | "Finance gets the confirmation with the entitlement applied: entitled, so the cost posts to the contract and no invoice goes out. The payload is generated from the work order; nobody re-types it in SAP." [S5-O-03, S5-C-06, S5-D-20, S5-V-06] |
| 10.2 | Integration Logs → **ComplianceQuest FailureRecord** for WO 34538: request JSON with workOrder, equipment 21345, part 853-55120-001, failureMode *bearing wear*, alarm ALM-5001, removed/replacement serials and **reasonForReplacement**. | "The reason the part was replaced travels to quality with the part, both serials, the tool and the work order, straight from the debrief." [S5-V-17, S5-UC5.2-24, S5-C-06] |
| 11 | **(AI: Entitlement and WO Generation agents)** Case ALM-5001 → Story → *Diagnosis*: *Coverage on 2027-01-10: Covered - …* (Entitlement agent's explanation; also a case note *Coverage decision: Covered (Entitlement agent, AI)*) → WO 34538 Overview → *Work plan*: *Drafted by the WO Generation agent · 90% confident* → Agent Actions: *Entitlement: case ALM-5001 -> Covered* and *WO Generation: 34538 for case ALM-5001*, both **AI Path = AI** | "Coverage is decided by contract rules on the alarm date; the Entitlement agent explains the decision in plain words. The WO Generation model drafts the work order from the alarm, KB-2002 and the tool's history, citing the paragraphs it used. Code checks the parts, hours and safety against the procedure before anything is saved." |
| 11.1 | WO **34538** → **Overview**: type **Corrective Maintenance**, entitlement **Entitled**, *Covered 456743*, priority, *Why this engineer* ranking. | "The category, priority and entitlement were set when the work order was created, not typed afterwards. The ranking shows assignment against skills, certification, badge, location, contract priority and service level." [S5-UC5.2-05, S5-UC5.2-06, S5-ST-02, S5-D-01] |
| 11.2 | WO 34538 → **General** tab: service account and billing account **Customer 1 APAC**, functional location **300145** (Customer 1 Fab 1), customer asset **21345**, service address Taipei, price list **Lam Demo Price List (TWD)**. | "Customer, tool, site and contract are inherited from the case. Nobody re-keys them, and the price list is the customer's currency, New Taiwan Dollar." [S5-UC5.2-05, S5-D-01, S5-D-14] |
| 12 | **(AI: Knowledge Drafting agent)** Knowledge Articles → *TMP-VIB-HIGH on Kiyo GX: replace turbo pump and check dampers* (Proposed, *source Debrief, AI*; every line cites [ALARM], [DEBRIEF] or a KB paragraph) → Agent Actions → *Knowledge Drafter: WO 34538*: **AI Path = AI**, confidence 0.97 | "The model writes the candidate article and the shift pass-down from the alarm, the debrief and the cited KB. Code checks that every step has a source and every part number is real. The article can't publish itself; a validator approves it." |
| 13 | **(AI: Troubleshooting agent in Copilot Studio)** Teams → chat **Lam Troubleshooter** (published to Teams; or copilotstudio.microsoft.com → agent **Lam Troubleshooter** → **Test** pane as fallback): *"WO 34538: turbo pump vibration alarm came back after the PM"* → grounded steps citing **KB-2002 v1**; then *"Kiyo GX install procedure rev 7"* → it says KB-2001 is restricted (export-controlled) and offers escalation → **Yes, escalate it** (escalates the WO's case to product support). Show **Tools**: *Lam knowledge* (MCP) | "This is the engineer's assistant, built in Copilot Studio. It calls our knowledge service through MCP. Code decides what this engineer may see (export control, customer restrictions), and the agent answers only from those passages with citations. When it can't help, it escalates to a product support engineer on the case." |
| 14 | **(Teams escalation)** Needs WO 34538 and its open case from earlier in this scene; the agent refuses to escalate a WO with no case. Teams as jbowen@HSOUSCloud.com → team **Lam Product Support** → channel **Etch Escalations** → the escalation card for WO 34538 → **Change the fix** + guidance (e.g. *check the PM2 turbo isolation mounts and re-torque the flange*) → Submit → back in D365: case and WO 34538 → Timeline notes *Product support answer (Teams)* and *Product support guidance for the engineer* | "The product support engineer answers from Teams; the answer lands on the case and on the engineer's work order. No email chain." |
| 15 | Tool **21345** → **As-maintained 3D** tab → PM2 → **Turbo pump** (amber pulse) → detail card: 853-55120-001, serial, *Open work order 34538 (Scheduled)* → **Open work order 34538** | "The engineer sees exactly which pump on which module the alarm is about, on the as-maintained configuration, and goes straight to the work order. The 3D layout is illustrative; the part, serial and work order are live." |
| 16 | **(Knowledge in the flow)** Any turbo-pump case (ALM-5001, or case **1235** *MACHINE DOWN - turbo pump for Fab 1*) → tab **Associated Knowledge Records** → *Suggested knowledge*: type **turbo pump** → Enter → **KB-2002** *Turbo pump excessive vibration - prior resolution* on top → open it → **Link** (*Linked to Case*). Type the search words: auto-suggest from the full case title is weak here because Dataverse full-text search is off in this org. | "The agent's knowledge is the same knowledge the coordinator sees: built-in knowledge search on the case, no separate tool. Link it and it stays with the case." |

### Expected outcome
| Step | Result |
|---|---|
| Alarm | Case **ALM-5001** Machine Down, coverage *Covered (spares contract 456743, machine-down break-fix entitlement)*; tool Down; duplicate *ALM-5001-DUP* → "linked, no new case" |
| Propose | WO (next free, e.g. **34538**) AI Draft, Entitled; task 6 h [KB-2002 v1]; part 853-55120-001 |
| Accept | Excluded: Kenji Mori (export control EC-2), Ana Silva (no Fab 1 badge), Joseph Aurore (busy 34536-1). **Priya Nair + COBOT-01** 2027-01-10 04:15–10:15 UTC; field parts case FP-51xx → SAP order |
| Debrief | Bookings Completed, 6 h labor; IB review sent to steward; CQ **CQ-FR-xxxxx**; SAP **SC-xxxxxxx** 43,100 USD posted to contract (no invoice); KB draft citing KB-2002 v1 (validator required); pass-down note; tool **Up** |

### Reset
`--only fieldservice`.

### Troubleshooting
| Symptom | Fix |
|---|---|
| **Troubleshoot & Propose WO** hidden | Shown only on open Alarm or Service Request cases with no WO yet. |
| No **Story** tab, or the chapter has no button | The Story tab shows only on Alarm and Service Request cases; each chapter shows its button only when it is the next step. Hard refresh (Ctrl+Shift+R) after a deployment. |
| **Accept & Schedule** "no qualified engineer" | Reset; a rehearsal booking may still be holding Priya Nair at 04:15. |
| Joseph Aurore shows *available* rather than *busy* | 5.1 was not released. That's fine: Priya still wins on rank among the eligible. |

---

## Scene 5.2b [5.8] – Break-fix execution, pass-down, debrief, core return and closure (Field Engineer / FSM)
> **PDF:** Use case 5.2, p46

### Before the demo
- Run Scenes 5.1a and 5.2a first, so the alarm **ALM-5001** case on tool 21345 has WO **34538**, accepted and booked to Priya Nair + COBOT-01.
- Contract 456743 does not require sign-off (unchanged workbook value).
- Optional 5.8-12..14: a second alarm on the results-based tool 88743 (contract 345346). Raise it from the EI simulator the same way as 5.2, then ProposeWO, AcceptWO and Debrief, as in 5.2.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Open WO 34538 > Overview. Point at the **SL Machine Down 4 h** timer from the alarm time, the **Work package** (KB-2003, KB-2002 steps), **Service history of this tool** and **Similar work**. | "The service-level clock runs from the alarm. The work package already holds the procedures and the prior fix, with no search. It also shows this tool's history and similar WOs that were fixed before, which is the first escalation step." [S5-UC5.2-14, S5-UC5.2-35, S5-K-10, S5-UC5.2-11] |
| 2 | Click **Check in at the tool: confirm entitlement**. | "At the tool, entitlement is re-confirmed for this date against contract 456743 before work starts." [S5-V-04, S5-UC5.2-17, S5-ST-05] |
| 3 | Click **End shift: draft pass-down**. | "At shift end the platform drafts the pass-down from WO activity: done, open, safety and next steps." [S5-UC5.2-38, S5-ST-06] |
| 4 | Pick **Matt Kolb (ENG-MK)** and click **Confirm pass-down and hand over**. | "The outgoing engineer confirms it, and the incoming engineer starts from it. Reusable observations become a knowledge candidate for validation." [S5-UC5.2-39, S5-UC5.2-40, S5-UC5.2-41] |
| 5 | In **Override assignment** pick **Kenji Mori** and click **Override assignment**. The result is red. | "The FSM can override, but only to an eligible engineer. Kenji lacks EC-2 export-control eligibility for Kiyo GX, so the change is blocked rather than silently made." [S5-UC5.2-10, S5-UC5.2-09] |
| 6 | Pick **Joseph** and override. The result is green, SLA **MET**. | "An eligible engineer with the required service assets is accepted, and the service-level risk is recalculated as the schedule changes." [S5-UC5.2-10, S5-UC5.2-11, S5-UC5.2-09] |
| 7 | Click **Submit debrief**. Wait for **Confirmed by …**. | "The engineer confirms once. The installed-base change goes to the steward, and the certain like-for-like change is auto-applied by rule IB-01. Quality gets the failure record with the replacement reason, safety gets the EHS record, and Teamcenter gets the as-maintained update. Finance gets the entitled confirmation, and the exchange core return starts." [S5-UC5.2-20, S5-UC5.2-25, S5-UC5.2-26, S5-UC5.2-43, S5-V-02, S5-V-06, S5-V-14, S5-V-17, S5-ST-07, S5-V-16] |
| 8 | Click **Close work order**. The result is red: core open, rule R-CORE-EXCH. | "The WO cannot close while the exchange core is still out." [S5-V-16] |
| 9 | Click **Core received**. | "SAP confirms the core RMA is received at the factory. The hold is released." [S5-V-16] |
| 10 | Click **Generate service report**. | "Report lines with the entitled basis. This contract does not require customer sign-off." [S5-UC5.2-45] |
| 11 | Click **Close work order**. | "The WO closes and the alarm case resolves, because every WO on it is closed." [S5-ST-08, S5-V-09, S5-V-01, S5-SE-05] |
| 11.1 | Cases → **ALM-5001**: status **Resolved**, *Problem Solved*, its only WO **34538** Closed. | "The case closed itself because all its work orders are closed. The customer sees the resolved status in MyLam; the case carried the communication through to closure." [S5-ST-08, S5-O-07, S5-V-09] |
| 12 | (Optional) Open the results-based WO on 88743, then click **Generate service report** and **Close work order**. | "On the second tool under the results-based contract, the WO closes without individual sign-off. Lam is paid on uptime results." [S5-UC5.2-44] |

### Expected outcome
- Check-in shows Covered.
- Pass-down is handed to ENG-MK.
- Kenji is blocked and Joseph is accepted with SLA MET.
- Debrief shows EHS-…, TC-AM-…, IB-01 and RMA open.
- Close is blocked, then the core is received, then the WO closes and ALM-5001 is resolved.
- Shots: 5.8-1 … 5.8-14. 5.2b-7/8 were retaken on a second ALM WO with the same flow.

### Reset
Base reset deletes the ALM-* cases and their WOs. Gaps reset (`seed_ext\s5a.py`) removes s5a logs, pass-down KB candidates, agent actions and auto-applied IB reviews, and restores the 21345 IB baseline.

## Use case 5.3 – Non-entitled work charged (p47)
> **Lam asks:** A portal request on a tool with no warranty or contract: case to work order with no contract, paid service captured once and billed.
> **Scenes:** 5.3a, 5.3b, 5.3c

## Scene 5.3a [5.16] – MyLam: service request with entitlement check, case status and install visibility (Customer equipment manager)
> **PDF:** Use case 5.3, p47

### Before the demo
Do the common prep above; it removes MYL- and VIS- cases. Sign in to MyLam as **Lin Wu** (Customer 1 APAC Ltd.). Install WO **34536** (tool 54645, phase WOs 34536-1/2/3) exists from Scene 5.1a.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | MyLam (Lin) → **New request** → *Request service* → equipment **12545 - Flex HX**, subject "Chamber pressure drift on PM1", urgency Standard, PO empty → **Submit request** | "Lin reports a problem on 12545 from MyLam. This is the same portal entry that Scene 5.3b picks up: there we work the seeded portal case SR-5301 on 12545; this new one, MYL-7001, would follow the same flow." [S5-UC5.3-01, S5-V-08, S5-SE-02] |
| 2 | Result: **Case MYL-7001**, *Not covered – billable*, "waiting for your PO" | "MyLam checks her contracts and entitlements before the case is created. 12545 has none, so she's told right away that the visit is billable and needs a PO. No surprises later." [S5-UC5.3-01, S3-UC3.1-39] |
| 3 | **Service cases** → MYL-7001 → *Add PO* `4500099300` → **Add PO** → status **In Progress** | "She adds her PO in the portal. It's recorded on the case, so the coordinator can schedule." [S5-UC5.3-01, S5-V-08] |
| 4 | **New request** → equipment **64567 – Kiyo GX**, "RF generator fault on PM2" → **Submit** → **MYL-7002 Covered** by contract 86501 | "64567 is covered by contract 86501, so there's no PO and it goes straight to the service team." [S5-UC5.3-01, S3-UC3.1-39] |
| 5 | **Equipment & contracts** → tool **54645** → the line *Tool Install work in progress **(3 phases)*** → its **Follow this installation** | "For the new tool install, Lin can follow the work. That adds a visibility case on the direct install work order, without giving her any internal Field Service screens." [S5-UC5.1-23, S5-V-12] |
| 6 | **Service cases** → **VIS-5101** → WO **34536** (move-in 2027-01-10) with phase WOs **34536-1/2/3** and next-visit dates | "She sees status, schedule, move-in and every phase visit of the install, live from the work orders." [S5-UC5.1-23, S5-V-12] |
| 7 | **Ask MyLam** → "When is the next install visit for 54645?" | "Or she just asks. The answer comes from the visibility case and its work orders." [S5-V-12, S5-V-08] |
| 8 | **Ask MyLam** → "My Kiyo GX 21345 shows an intermittent wafer-handling alarm, please raise a case" → **Raise a case from this** | "Demand can start in a chat too. The assistant raises a case with the same entitlement check. 21345 has no cover, so it's billable and needs a PO." [S5-V-08, S5-UC5.3-01] |
| 9 | D365 → **Cases → MYL-7001** (Service Request, origin Web, from Lin Wu) → **Work Orders → 34536** | "In D365 these are ordinary Web-channel cases with no work order yet. Scene 5.3b runs the Field Service flow on SR-5301, the same kind of portal request; MYL-7001 would go through identical steps." [S5-UC5.3-01, S5-SE-02] |

### Expected outcome
| Step | Result |
|---|---|
| 12545 request | Case **MYL-7001**: Not covered, billable, waiting for PO |
| Add PO | MYL-7001 *In Progress*, PO 4500099300 recorded |
| 64567 request | Case **MYL-7002**: Covered by contract 86501 |
| Follow | Case **VIS-5101** on parent WO **34536**; phase WOs 34536-1/2/3 shown with next visits 2027-01-10/11/16 |
| Assistant case | Case **MYL-7003** (21345): Not covered, waiting for PO |

### Reset
Common prep step 1 (`--only gaps`) removes MYL- cases (portal seed) and VIS- cases (s5a seed), and unlinks WO 34536.

Shots: `5.16-1a/1b`, `5.16-2a/2b`, `5.16-3a/3b`, `5.16-4a/4b/4c`, `5.16-5a/5b`, `D-3-MYL7001.png`, `D-5-WO34536.png`.

## Scene 5.3b [5.3] – Portal request with no contract: billable, PO hold, scope change (Coordinator / Service Manager)
> **PDF:** Use case 5.3, p47

### Before the demo
- Reset: `--only fieldservice` re-creates case **SR-5301** (Service Request, Machine Down, origin Web, account 100245 / contact Lin Wu, tool **12545** Flex HX, Fab 1 dock 2). 12545 has no contract or warranty.
- Presenter mode → Scenario 5 → scene 5.3b opens case **SR-5301** on its **Story** tab. *Classic path:* Lam Demo → Service → **Cases** → **SR-5301**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | SR-5301 (from the portal) → **Story**: *Request* chapter | "Lin raised this on the portal: wafer de-chuck failure, helium leak alarm on PM3." |
| 2 | Story → *Diagnosis* → **Troubleshoot & propose work order** | "No contract covers 12545. The WO is proposed on a billable basis with an estimate." |
| 3 | Story *Customer authorisation* chapter → **Work order 3453x** → WO **Overview**: *Billable estimate* card, *Estimate* 7,000, *Authorised* stat awaiting the PO (*Classic path:* *Lam Field Service*: Billing basis **Billable**, Cost limit **7,000**, Customer authorisation *Awaiting customer PO*); Activities: authorisation email draft to Lin | "6 h labor at 350, 1,500 call-out, 4 h travel and 2,000 planned expenses: 7,000. The estimate covers the full visit, so the PO limit covers everything we will bill. Nothing gets scheduled before the customer authorises." |
| 4 | WO ribbon **Accept & Schedule** → shows *held* (classic only: the Story and Overview hide Accept & schedule on a billable WO until the PO is recorded) | "If the coordinator tries to schedule anyway, it's held until the PO is recorded." |
| 5 | Story *Customer authorisation* → **Record customer PO** → dialog *Customer authorization*: *Customer PO number* `4500123987` → **Record PO & schedule** (*Classic path:* ribbon **Record Customer PO**) | "Lin sends PO 4500123987. Recording it authorises up to the estimate and schedules Priya automatically." |
| 6 | On site: Story *Fix & debrief* (or WO Overview) → **Scope change** → dialog *Scope change on site*: 4 h, part **P-10001**, "ESC chuck worn beyond spec" → **Re-estimate** (*Classic path:* ribbon **Report Scope Change**) | "On site Priya finds the chuck is worn out: 4 more hours and a 48,000 chuck." |
| 7 | WO now *In Review*; Story *Customer authorisation* review bar (*Scope change*) → **Accept**; Tasks → *Approve scope change on WO 3453x* (Service Manager); Activities: re-authorisation draft | "56,400 is way over the 7,000 authorised. The agent stops, routes approval to the service manager and drafts the re-authorisation to Lin." Add: "The service manager accepts, modifies or rejects the agent's re-estimate right here, with a reason." |
| 8 | (Optional) Story → **Record customer PO** again (Lin's revised PO) → **Record PO & schedule** | "With the re-authorisation, the visit is re-scheduled at 10 h. The 38 kg chuck brings in the cobot, and the chuck goes to SAP as a machine-down field parts order." |

### Expected outcome
| Step | Result |
|---|---|
| Propose | Not Covered → **Billable**, estimate **7,000 USD** (labor 6 h × 350 = 2,100 + call-out 1,500 + travel 4 h × 350 = 1,400 + expenses 2,000); authorisation request draft to Lin Wu |
| Accept (before PO) | Log *Failed*: "WO … is billable: held until the customer's PO is recorded" |
| Record PO | "Customer PO 4500123987 authorised up to 7,000 USD … Scheduled: Priya Nair …" (next working day, 01:00–07:00 UTC) |
| Scope change | Task 2 + part P-10001 added; "revised 56,400 USD exceeds the 7,000 USD limit by 49,400"; WO **In Review**; approval task; re-authorisation draft |
| Re-authorise (PO again) | "re-authorised up to 56,400 USD"; Priya Nair + COBOT-01, 10 h; approval task closed; field parts case FP-51xx (Machine Down) → SAP order for P-10001 |

Dates in 5.3 are relative to today (the portal request is "now"), unlike 5.1/5.2 which run on the January 2027 install timeline.

### Reset
`--only fieldservice`.

### Troubleshooting
| Symptom | Fix |
|---|---|
| **Record Customer PO** hidden | Shown only on billable service WOs without a PO recorded. |
| **Report Scope Change** hidden | The WO must be *Released* (scheduled). Record the PO first. |
| No **Accept & schedule** on the Story / Overview before the PO | By design: on a billable WO without a PO the HTML hides it. Use the WO ribbon **Accept & Schedule** to show the hold. |

---

## Scene 5.3c [5.9] – T&M scope control, settle, customer sign-off; entitlement review (Service Coordinator / Customer)
> **PDF:** Use case 5.3, p47 · **Run order:** Run after 5.3b

### Before the demo
- Run Scene 5.3b first, so **SR-5301** has billable WO **34539** with customer PO 4500123987 and a +4 h scope change pending (P-10001).
- **SR-5302** (tool 33671, contract 456744 with no tool link) is seeded open by `seed_ext\s5a.py`.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Open WO 34539 > Overview. Point at the scope card: **Awaiting approval** by the named approver. | "Extra scope goes to the approver configured before work. The work is held while approval is pending." [S5-UC5.2-33, S5-UC5.3-05] |
| 2 | Click **Deny extra scope**. | "Denied: the extra hours stay out of the WO." [S5-UC5.2-33] |
| 3 | Click **Submit debrief**. | "Labour, parts, travel and expenses are captured once on the WO and settled at debrief. The billing basis is confirmed and sent to SAP S/4HANA (BS-…). The NTE card shows labour, call-out, travel and expenses at $7,000, exactly within the $7,000 not-to-exceed the PO authorised. Every billed line counts against the limit, and nothing is billed outside it." [S5-UC5.3-07, S5-UC5.3-08, S5-UC5.3-09, S5-UC5.3-10, S5-UC5.3-11, S5-UC5.3-12, S5-UC5.2-34] |
| 4 | Click **Generate service report**. Point at the NTE card: every line has a *within NTE* pill and the note *labour, call-out, parts, travel and expenses 7,000 of 7,000 USD authorised - within limit*. | "The report shows every billable line against the customer's limit: 7,000 of 7,000, within the PO." [S5-UC5.3-13] |
| 5 | Click **Close work order**. The result is red. | "Billable work needs the customer's signature first." [S5-UC5.2-45] |
| 6 | Choose **Lin Wu**, draw, then click **Sign and close**. | "The signature closes the WO and the case." [S5-UC5.3-13, S5-UC5.3-14, S5-ST-08, S5-V-09] |
| 7 | Point at the closed report card and the NTE card. | "Closed and signed: $7,000 billed, all within the $7,000 NTE, settled as BS-…" [S5-UC5.3-13, S5-SE-05] |
| 7.1 | Cases → **SR-5301**: **Resolved**, *Problem Solved*, billable WO **34539** Closed and signed. | "Same rule on the billable case: once its work order is signed and closed, the case resolves." [S5-UC5.3-14, S5-ST-08, S5-O-07] |
| 8 | Open case **SR-5302**. On the Story tab click **Troubleshoot & propose**. | "A second request on a tool whose contract link is missing." [S5-UC5.3-15] |
| 9 | Wait for the agent: WO held, **Entitlement review**. | "Coverage cannot be resolved, so the WO is flagged for entitlement review. That is different from Not Covered." [S5-UC5.3-15, S5-UC5.3-16] |
| 10-11 | Open the new WO > review card > click **Link tool to contract and proceed**. | "The coordinator links 33671 to contract 456744. The WO becomes Covered and is scheduled." [S5-UC5.3-17] |

### Expected outcome
- Scope is denied.
- Settle produces 4 lines, Billable, and SAP BS-…: labour 2,100 + call-out 1,500 + travel 1,400 + expenses 2,000 = 7,000, all within the 7,000 NTE.
- Close is blocked, then Lin Wu signs, the WO is Closed and SR-5301 is resolved.
- SR-5302 WO goes Review → Covered and scheduled.
- Shots: 5.9-1 … 5.9-11.

### Reset
Base reset restores SR-5301. Gaps reset (`seed_ext\s5a.py`) re-creates SR-5302 and the 33671/456744 data without the link.

### Note on Scene 5.5 (superseded)
The warranty story in Scene 5.5 (superseded) (WO 34534 / WC-5501) is superseded by s5b Scenes 5.5a, 5.4a and 5.5b. The s5a seed no longer touches 34534 or WC-5501. The WO Overview **Customer pays** tile now reads the captured charge lines, for example **$11,200 billable · Warranty $9,900**.

## Use case 5.4 + 5.5 – Field parts request and warranty claim (one shared run on WO 34534) (p48)
> **Lam asks:** The resident engineer creates the WO at the tool with warranty set at creation; a part not on site enters the spares flow (also 4.3); the claim is validated on actuals and a quality event raised.
> **Scenes:** 5.5a, 5.4a, 5.5b

## Scene 5.5a [5.10] – Resident engineer opens a warranty WO at the tool, no case (Resident Field Service Engineer)
> **PDF:** Use case 5.4 + 5.5, p48

### Before the demo
- Reset has run: no WO 34534 exists, WC-5501 is *Draft* with no WO, and 54645 has no warranty end date.
- Start from Field Service → Tools (Customer Assets) → **54645 - Kiyo GX, L6, 6 PMs**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **54645** → **Resident engineer** tab. Point at *Coverage today* (MDM golden record, Icertis warranty **ENT-54645-WAR** 2027-01-05..2028-01-05, Labor and parts) and *Work orders on this tool* | "Adam is the resident engineer at Customer 1's fab. The tool is down. He doesn't phone the support centre: he opens the tool itself. Coverage is worked out before any WO exists. MDM confirms the customer and site, and Icertis returns the tool warranty to January 2028, covering labor and parts." [S5-UC5.5-03, S5-O-03, S5-D-21] |
| 2 | Engineer **Adam Kempf (ENG-AK)**, second engineer **Sheetal Kothari (ENG-SK)**, *What you see* prefilled, number **34534** → **Create WO and assign to me** (~5 s) → green card *WO 34534 created at 54645 by resident engineer Adam Kempf and assigned to self…* → **Open WO 34534** | "One click creates WO 34534 with no case. It's assigned to Adam himself with Sheetal as the second engineer, typed as Warranty Repair, priority Emergency, with the Parts 98% in 4 hours service level. The coverage decision and the warranty link are on the WO from the start." [S5-UC5.5-01, S5-UC5.5-02, S5-UC5.5-03, S5-D-14, S5-D-21, S5-O-01] |

### Expected outcome
WO **34534** on 54645 / account 100245: Warranty Repair, Emergency, assigned to ENG-AK plus ENG-SK, coverage *Warranty* (ENT-54645-WAR), no case.
Shots: 5.10-1 (tab, before), 5.10-2 (created).

### Reset
`seed_ext/s5b.py` (reset step *gaps*) deletes WO 34534 and everything on it (bookings, products, charges, actuals, logs, the field-parts case and SO).
It also sets WC-5501 back to Draft on 54645 and clears the 54645 warranty end date.

## Scene 5.4a [5.11] – Field desk: parts request from the field, knowledge, escalation, pass-down (Resident Field Service Engineer)
> **PDF:** Use case 5.4 + 5.5, p48 · **Run order:** Run after 5.5a · also proves 4.3

### Before the demo
Scene 5.5a is done. Open **WO 34534** → **Field desk** tab.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | WO 34534 → **Field desk** tab | "Everything Adam needs for this job is on one tab: parts, knowledge, time and expenses, debrief, and the tools around him. He doesn't open another system." [S5-O-04] |
| 2 | *Parts*: part **716-23455-020** → **Check part** → *Superseded* with the successor and the approved alternate for this tool's configuration | "Before he orders, the parts knowledge for this tool's configuration shows the part is superseded. The successor comes from the governed replacement data, so he never submits a dead part number." [S5-UC5.4-03, S5-UC5.4-08, S5-K-06] |
| 3 | **Request parts** (lines prefilled: HER 716-23989-009 x1, quartz cover ring 716-99232-001 x2, with the reason and the removed-part condition) (~10 s) → field parts case **FP-5102**, SAP spares order | "The request carries the reason and what was wrong with the removed part. It goes into the spares flow as a field parts case with tool-down urgency, so nobody re-keys it." [S5-UC5.4-13, S5-O-06, S5-O-02] |
| 3.1 | Open field parts case **FP-5102** → **Spares Fulfilment** tab → section *Entitlement, validation, fulfilment and closure*: *Entitlement Applied* **Contract 456743** (spares contract sold in Scenario 3, Active, signed; *Parts availability service level: 98% within 3 days*), *Validation Results* per line (contract price, or list price where the contract has no special price) | "A field request goes through the same entitlement and validation as a customer spares order. The case shows which contract applied, the delivery promise and the price basis for each line. The turbo pump stays at list because this contract has no special price for it." Scroll the case form to render the section. [S4-4.3-02] |
| 4 | **Refresh SAP status** → SAP order **8144457**, commit date, shipment lines (one shipment per line; re-running replaces them, it doesn't duplicate) | "SAP's order status and commit date sit on the WO and refresh from SAP, so Adam knows when the HER lands." [S5-UC5.4-04, S5-O-06] |
| 5 | *Ask*: default question (chamber lift with cobot, permit) → **Ask** → 2 cited passages from **KB-2003** v2 | "The troubleshooting assistant answers in the work order. It only uses published Lam knowledge and cites the article and version." [S5-AI-07, S5-O-04] |
| 5.1 | Same card → **Run seeded question set** (~15 s) → table of 12 seeded questions with WO, expected result, cited article and Pass/Fail → *8/8 answered with the correct cited article; 4/4 correctly withheld (export control, other customer, device policy, no governed answer). Score 100%.* Then **Agent Actions** → *Troubleshooter seeded question set: WO 34534* with each PASS line (shot 5.11-5.1) | "This is how we measure the assistant, not just demo it. A fixed set of seeded field questions runs through the same governed search the engineer uses. Eight should be answered, and each must cite the right article: turbo pump vibration KB-2002, chamber lift KB-2003, the superseded edge ring KB-2004, the RF upgrade liner KB-2005. Four must not be answered: the export-controlled install procedure, Customer 1's liner article asked from Customer 2's work order, a customer that bans devices at the tool, and a question we have no knowledge for, which goes to escalation. The score is logged as an agent action, so it can be rerun after every knowledge change." [S5-D-13, S5-AI-16] |
| 6 | **Escalate to an expert** → the **AI expert** answers the typed question: similar work orders on the same tool model and how they were fixed (WO links), plus governed articles with citations (KB links open the published article) — or "No confirmed fix in similar work orders or published knowledge". Then **Talk to a live expert (Teams)** → "Posted to Lam Product Support ▸ Etch Escalations; waiting for a product support engineer" | "When the knowledge doesn't cover it, the assistant doesn't guess. The AI expert checks the fleet's similar work and the governed knowledge first; if that isn't enough, one click packages the question and what the agent already checked for a live product support engineer in Teams, and the answer comes back to the WO." [S5-AI-07, S5-AI-11] |
| 7 | *Pass-down*: drafted text from the WO activity, from **Adam Kempf** to **Sheetal Kothari** → **Confirm pass-down** | "At shift end, the pass-down is drafted from what actually happened on the WO. Adam confirms it, and Sheetal starts from it." [S5-AI-10] |
| 8 | Scroll right column: *Other tools in this fab* (status, last WO, latest pass-down on 21345 and 64567), *Open field-change notices for this tool*, *Rules in force* | "He also sees the other tools in the fab with their as-maintained config, last work and earlier pass-downs. 64567 has the same quartz lot, so he watches it. Field-change notices for this tool, and the configured rules, are right here." [S5-D-03, S5-K-03, S5-D-16, S5-D-19] |

### Expected outcome
Field parts case FP-5102 with SAP spares order 8144457 (Released only once its lines and shipments are written) and a commit date; in MyLam a spares order still awaiting SAP shows *Under review - being confirmed*; KB-2003 answer with citations; escalation logged; pass-down note confirmed.
Shots: 5.11-1 … 5.11-8 (3b, 4b detail).

### Reset
s5b reset deletes the FP case, SO, logs and pass-down note with WO 34534.

## Scene 5.5b [5.12] – Time, travel and expenses, debrief, warranty split and closure (Resident FSE → Warranty Administrator → Equipment Manager)
> **PDF:** Use case 5.4 + 5.5, p48 · **AI step:** §9.4 AI step · p49

### Before the demo
Scene 5.4a is done. WO 34534 → **Field desk** tab, section *Time, travel and expenses*.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | *Time, travel and expenses*: Travel **4** h, Other expenses **2000**, note *Hotel, rental car and airfare (2 engineers, 1 night)* → **Capture lines** → 6 lines, warranty **$9,900**, billable **$11,200** | "Labor comes from the bookings and parts from the WO. Adam adds four hours of travel and two thousand dollars of expenses. The configured rules attribute every line to warranty or billable." [S5-UC5.5-04, S5-D-21] |
| 2 | *Debrief*: findings prefilled, removed serial **SH-88123**, confirmed by Adam Kempf → **Submit debrief** (~20 s) → card: installed base R-IB-01 auto-applied and R-IB-03 history only, Teamcenter **TC-AM-…**, WC-5501 *Submitted*, ComplianceQuest NCR + EHS, SAP service confirmation **SC-…**, billing request **BR-…** for 11,200, Workday actuals, exchange core **RMA-660248** opened, KB candidate | "One debrief does it all. The installed base and Teamcenter update by rule: like-for-like serialised parts apply automatically, and a configuration change goes to the steward. The warranty claim is raised with the evidence. The NCR goes to ComplianceQuest with part, serial and WO. Uncovered work goes to SAP billing. The exchange-core return starts. The debrief becomes a knowledge candidate." [S5-UC5.4-05, S5-UC5.4-06, S5-UC5.4-10, S5-UC5.4-14, S5-UC5.5-08, S5-UC5.5-10, S5-UC5.5-12, S5-UC5.5-13, S5-K-09, S5-O-05, S5-O-02, S5-D-16, S5-D-20] |
| 3 | **Work order 34534** link on the claim, or Warranty Claims → **WC-5501** → **Validate claim** (~10 s) → *Partially Covered*, *Decided*: credit **$9,900** of $17,700, *Billed to customer* **$11,200 BR-…**, decision by line, decision owner shown | "The warranty administrator validates on actuals. The HER failed at 380 of 1,200 RF-hours, so it's premature and covered. Four hours of labor replaced it. The quartz rings, the other four hours, travel and expenses have no warranty basis, so they're billed to the customer: 7,800 of the claim plus 3,400 travel and expenses, 11,200 in total. The decision and its owner are recorded." [S5-UC5.5-04, S5-UC5.5-07, S5-UC5.5-08, S5-UC5.5-10] |
| 4 | **Close claim: post credit** → *Closed*, SAP credit memo **CM-…** | "The credit posts to SAP and the claim closes with status and owner. The ComplianceQuest NCR is a separate reference and stays open for the quality investigation." [S5-UC5.5-09, S5-UC5.5-14] |
| 5 | WO 34534 → **Overview** → *Service report, sign-off and closure* → core pill *Open* → **Core received** → *Received RMA-660248*, hold released | "The removed core is tracked to receipt. The closure rule decides: an open exchange core holds closure, but a core under a quality investigation would continue as a linked follow-up task." [S5-UC5.4-11, S5-UC5.4-12, S5-D-19] |
| 6 | **Generate service report** → 6 lines, warranty and billable tagged | "The service report shows the same split the customer is billed on." [S5-UC5.5-04] |
| 7 | **Close work order** (before signing) → *blocked: Billable work: customer signs the service report before invoicing* | "There's billable work, so the contract rule needs the customer's Equipment Manager to sign before invoicing. Closing is blocked." [S5-O-07] |
| 8 | Signer **Lin Wu** (role *Equipment Manager*, filled from the contact) → sign in the box → **Sign and close** → *Closed*, *Signed by Lin Wu (Equipment Manager)* | "Lin signs on the tablet, and the WO closes with the signature recorded." [S5-O-07] |

### Expected outcome
WO 34534 *Closed* with sign-off *Signed*, core *Received RMA-660248*, and a 6-line service report.
WC-5501 *Closed* with credit 9,900 and CM posted; billing request for 11,200.
Shots: 5.12-1 (1b), 5.12-2 (2b), 5.12-3a, 5.12-3, 5.12-4, 5.12-5, 5.12-6, 5.12-7, 5.12-8a, 5.12-8.

### Reset
The s5b reset deletes WO 34534, including its msdyn_actuals, logs and charges. It also sets WC-5501 back to Draft, with no WO, decision or NCR.

## Additional – Offline work and field changes (p49)
> **Lam asks:** Run live on prepared records: the offline package, a real disconnect and reconnect with sync and no lost work; a field change from notice to verified closure.
> **Scenes:** 5.A1, 5.A2, 5.A3, 5.A4

## Scene 5.A1 [5.14] – Offline engineer at the tool (Joseph Aurore, field service engineer)
> **PDF:** Additional, p49

### Before the demo
Do the common prep. Window A is open and online, with no package downloaded yet. Window C shows WO 34590 → Products and services (1 estimated part, nothing used).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Window A → **Download work package** | "Before the cleanroom, Joseph's device pulls the work package. It is scoped by the offline profile to his booking, this tool, his role and the entitlement: the WO, 3 service tasks, the estimated part, tool 54645 with config/FID/BOM, entitlement, KB-2001 rev 7 and KB-2003. The device-policy flag says this customer allows an offline device." [S5-ST-04, S5-UC5.2-12, S5-OFF-01, S5-OFF-02, S5-V-19, S5-V-05, S5-V-04] |
| 2 | Open the **Offline profile** panel (table list with sync minutes and scope) | "What may be stored offline, and how fresh it must be, is configuration. Per-table sync intervals and filters. Customers set to *No device allowed* are excluded, so for them nothing reaches the tool." [S5-OFF-14, S5-V-20] |
| 2.1 | Open WO **34537** (Customer 3 APAC Ltd., created in Scene 5.1b) → **Field desk** tab → *Ask an expert* → type *Chamber lift procedure with the cobot: what permit do I need?* → **Ask** → *Refused: Customer 3 APAC Ltd. does not allow devices at the tool (Mobile Device Policy: No device allowed at the tool)…* and the **[POLICY] Mobile device policy** card. Then **Agent Actions** → *Troubleshooter (Copilot Studio): 34537* → scroll down to *Output*: **[REFUSED] device policy** | "Here is the exception. Customer 3 doesn't allow devices at the tool, so the assistant won't deliver knowledge there. It tells the engineer to brief before going into the fab or to escalate. The refusal is logged like any other agent decision. Ask the same thing on WO 34538 and it answers from KB-2002." [S5-V-20] |
| 3 | DevTools → Network → **Offline**. The banner turns red: *Offline – changes are queued* | "Now the bay has no Wi-Fi. This is a real disconnection: the browser can't reach Dataverse at all." [S5-OFF-10, S5-OFF-01] |
| 4 | **Check in** → tick the 3 **tasks** → **Use** the estimated part, **+ Extra part** 716-23455-021 → **Log time** → type a note → **Add note** | "Everything works offline: check-in, procedure steps, parts used including an unplanned one, time and a note. Each goes into the outbox." [S5-OFF-03, S5-OFF-04, S5-OFF-05] |
| 5 | Click **KB-2001** → the article opens from the package. Click **Feedback** → rating + comment → **Save** | "The procedure and knowledge are on the device, with no network. Feedback on the article is captured offline too." [S5-OFF-03, S5-OFF-07, S5-V-05] |
| 6 | Enter the debrief and expenses → **Save debrief**. Have the customer sign on the pad → **Sign & generate report** | "Joseph confirms the debrief once. The customer signs on the glass, and the service report is generated on the device." [S5-OFF-06, S5-OFF-08, S5-OFF-09, S5-UC5.2-20] |
| 7 | Show the **Outbox**: 12 queued, nothing sent | "Twelve changes are waiting. Nothing has left the device." [S5-OFF-10] |
| 8 | DevTools → **No throttling**. Banner: *Online* → **Sync now** | "Back in range. Sync result: 5 created, 7 updated, 0 failed." [S5-OFF-10, S5-OFF-11, S5-N-08] |
| 9 | **Replay last sync**, then **Verify on server** | "What if the connection dropped mid-sync and the device resends? Every create carries its own ID, so the server refuses all 5 duplicates. Verify shows exactly one row each on the server. Nothing lost, nothing doubled." [S5-OFF-11, S5-N-08] |
| 10 | Window C → refresh WO 34590 → **Products and services**, then **Timeline**, then *Advanced find* → **Integration Logs** (OfflineSync) | "In D365 the WO shows the used part plus the extra line, the offline note, and the service report with the signature. The sync is audited: session, counts and duplicates refused. Live, on the designated record." [S5-OFF-15, S5-SE-05, S5-O-08] |
| 11 | *(Reset WO 34590 first: see "Before step 11".)* Window D = **Field Service Mobile** app (signed in as the presenter = resource *Joseph Aurore (FS mobile - presenter device)*) → **Bookings** → agenda | "Now the same job in the shipping Microsoft app, Field Service Mobile. It's the same app on Windows, iOS and Android. Joseph's day: 34590, Customer 1 APAC, tool install, Taipei, 1:00 PM, Scheduled. The offline profile from steps 1–2 decides what's on this device." [S5-ST-04, S5-UC5.2-12, S5-OFF-02] |
| 12 | Open booking **34590 Native ENG-JA** | "The booking carries the WO, the window and the resource. One tap from the agenda." [S5-UC5.2-12] |
| 13 | **Booking Status** → *In Progress* → **Save**. Open the **Field Service** tab | "Check-in. The app stamps the start, and booking journals start tracking working time from this moment." [S5-OFF-03, S5-OFF-04] |
| 14 | Open WO **34590** (Customer 1 APAC Ltd., Kiyo GX 54645) | "The work order: RF match check and software configuration on 54645, with the incident, the tool and the entitlement already on it." [S5-OFF-03, S5-V-05] |
| 15 | **Tasks** → open *10 Verify RF match network per KB-2001 step 6.2* → **% Complete** 100 → **Save**; repeat for 20 and 30 → back to the WO **Tasks** tab | "The procedure is the task list. Joseph closes each step as he goes. 3 of 3 done, and the WO moves to In Progress on its own." [S5-OFF-03] |
| 16 | **Products and services** → *716-98900-001* → **Line Status** *Used*, **Quantity** 1 → **Save** | "The estimated part becomes used. It comes out of Joseph's trunk stock, *TW-FSL Taipei – ENG-JA trunk*: inventory and the WO cost update together. Exception: if trunk stock is short, the app warns before consuming (16a)." [S5-OFF-05] |
| 17 | WO → **Timeline** → *Enter a note…* → title *Install complete – ENG-JA*, text *RF match verified per KB-2001 sec 6.2; SW config v4.2 loaded. Tool released to customer.* → **Add note** | "The engineer's note goes on the work order timeline, where the dispatcher and the account team see it." [S5-OFF-03, S5-SE-05] |
| 18 | Booking → **Booking Status** *Completed* → **Save** → **Field Service** tab | "Complete. Total billable and in-progress duration are worked out from the booking journals, with no timesheet afterwards. The WO completes when every booking on it is complete. This is the same record that steps 1–10 synced into: offline or online, one system of record." [S5-OFF-04, S5-OFF-15] |

**Before step 11.** Run the offline seed (the same as the Reset below; about 1 minute). Then refresh Window D. If the time is short, run steps 11–18 *before* step 1 instead; the reset after 5.A1 covers both.

### Expected outcome
- The outbox is empty and the sync shows *5 created / 7 updated / 0 failed*.
- Replay gives *5 duplicates refused, 0 new rows*. Verify gives 1 row per create.
- WO 34590 contains:
  - tasks at 100%;
  - the used part plus 716-23455-021;
  - the note, and the service report PNG annotation;
  - debrief and expenses, with sign-off Signed.
- `lam_integrationlog` has one **OfflineSync** row with status Completed.
- Native app (steps 11–18):
  - booking *34590 Native ENG-JA* is Completed, with billable and in-progress durations from its journals;
  - all 3 tasks are at 100%;
  - 716-98900-001 is Used (qty 1) from *TW-FSL Taipei – ENG-JA trunk* (the seed keeps at least 2 on hand, so there's no stock warning on the day);
  - the note is on the WO timeline.
  - The WO itself stays In Progress until the *Offline ENG-JA* booking is also completed. That is standard behaviour.

**Shots:**
- `%TEMP%\lamshots\gap\offline\5.14-1…5.14-6c` (simulator).
- `%TEMP%\lamshots\gap\offline_native\n5.14-01…n5.14-11` (native app; 08x = the low-stock warning exception).

### Reset
Run the offline seed (`seed_ext\offline.py` via `load_seed --only gaps`), then reload Window A with `?reset=1` to clear the device store.

---

## Scene 5.A2 [5.15] – Sync conflict and stale content (Joseph Aurore + dispatcher at HQ)
> **PDF:** Additional, p49

### Before the demo
Do the common prep (the WO must be reset after 5.A1). Window A is at `?reset=1` and Window B is at `?role=hq`.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Window A → **Download work package** → DevTools **Offline** | "Same device, same WO. Package downloaded, then the engineer goes offline." [S5-OFF-02, S5-OFF-10] |
| 2 | Edit the debrief summary and expenses → **Save debrief**. Add a note | "Joseph rewrites the summary on the tool, offline." [S5-OFF-06] |
| 3 | Window B (HQ) → **Dispatcher edits summary** → **Publish KB-2003 v3** | "Meanwhile at HQ a dispatcher adds the customer's phone request to the same summary, and Knowledge publishes v3 of KB-2003, which is in Joseph's package. This is the seeded conflicting-update case and the seeded stale-content case." [S5-OFF-12, S5-OFF-13] |
| 4 | Window A → DevTools **No throttling** → **Sync now** | "On reconnect the note goes through. The summary clashes field by field: what was downloaded, what Joseph typed, and what's on the server now, with who changed it and when. Nothing is overwritten silently." [S5-OFF-13, S5-OFF-11, S5-N-08] |
| 5 | Point at the yellow banner *KB-2003 changed on server v2 → v3* | "The device also knows that its copy of KB-2003 is stale and gets the new version. Content freshness is enforced, not assumed." [S5-OFF-12, S5-OFF-14] |
| 6 | Conflict panel → **Merge both** → *resolved (merged)* | "Joseph keeps both texts. The resolution is applied and logged." [S5-OFF-13] |
| 7 | Window C → WO 34590 → **General** (Summary), then **Integration Logs**, keyword *Field Service Mobile* | "The merged summary is on the WO. The audit log has the OfflineConflict entry, with the field, the device value and the server value. The sync session is marked Retrying until the conflict is resolved." [S5-OFF-15, S5-O-08] |

### Expected outcome
- There is 1 conflict, resolved by merge. The WO summary contains both the engineer's text and the dispatcher's line.
- The device shows KB-2003 at v3.
- The log has **OfflineSync** (Retrying, because a conflict was raised) and **OfflineConflict** (Completed).

**Shots:** `5.15-1…5.15-8`.

### Reset
Run the offline seed again. It restores the WO summary and debrief and sets KB-2003 back to v2. Reload Window A with `?reset=1`.

---

## Scene 5.A3 [5.6] – Field change campaign scoped by Teamcenter (Field Change Coordinator)
> **PDF:** Additional, p49

### Before the demo
- Reset: `--only fieldchanges` puts **PCN-6001** back to *Draft* with no affected tools, and deletes any campaign work orders, agent actions and Teamcenter logs from a previous run.
- Presenter mode → Scenario 5 → scene 5.A3 opens **PCN-6001** on its **Campaign** tab. *Classic path:* Lam Demo → Service → **Field Changes** → **PCN-6001**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | PCN-6001 → **Campaign**: *Draft*, the FCO-2026-131 brief, three dashed cards (Installed base, Teamcenter, Customer window) | "Engineering released a retrofit for the Akara BX helium manifold. The notice doesn't say which tools; working that out is usually days of spreadsheets." |
| 2 | **Find affected tools** (~10 s) | "The Field Change Agent takes every Akara BX in the installed base and asks Teamcenter for each tool's as-maintained BOM, not the as-shipped one." |
| 3 | Tool list: 3 *Needs change* (435234, 324345, 545345), 342346 *Compliant*; ring **25%**; *Field Change Agent* card → **Accept** | "Three tools need it. 342346 already got the new manifold in the October pilot, so we don't send a crew. 545345 has a PM due in the same quarter, so we combine the visits." |
| 4 | **Create campaign work orders** (~10 s) | "The customer confirmed a Q2 2027 window. One Lam-funded work order per tool, with the kit, 10 hours, two engineers, and the safety and QC steps from the FCO." |
| 5 | *Customer window* Gantt, WO links (36001+), notice status *Scheduled*; click a **WO** link | "Staggered so the fab never loses two tools at once. Dispatch books the crews from here, and as each one completes, compliance updates on its own." |
| 6 | **(AI: Lifecycle Notice agent)** Field Changes / PCNs → **LN-4402** → **Campaign** → **Extract** (~5 s): 4 parts read from the PTN-2026-031 PDF (status, effective and last-time-buy dates, replacement, stock disposition, page and source quote per line; 716-77001-001 flagged *Not in Catalog*) → Agent Actions → *Lifecycle Notice: LN-4402*: **AI Path = AI**, confidence 0.91 | "Part lifecycle notices arrive as PDFs. The model reads the table and the free-text addendum and quotes the line it used for every value. Code checks each part against the catalog and finds the open orders, quotes and fitted tools it affects. Nothing changes until a product manager edits and approves." |

### Expected outcome
- After step 2: PCN-6001 *Customer Confirmation*, affected tools `435234 324345 545345`, compliance **25%**, Teamcenter `WhereUsed` log *Completed*, Agent Action *Field change scope: PCN-6001* pending review.
- After step 4: 3 work orders **36001–36003** (type *Field Change*, entitled, *Unscheduled* until dispatch books them, promised windows 8–10 Apr, 3–5 May, 28–30 May 2027, procedure FCO-2026-131, one 10 h install task each), PCN *Scheduled*, Agent Action *Campaign work orders: PCN-6001*.

### Reset
`--only fieldchanges` (the `fieldservice` step also deletes campaign WOs, but doesn't reset the notice).

### Troubleshooting
| Symptom | Fix |
|---|---|
| **Find affected tools** hidden | The notice must be *Draft* or *Customer Confirmation* with no job running. Reset. |
| **Create campaign work orders** hidden | Needs *Customer Confirmation*, affected tools and a customer window. Run step 2 first. |
| Tool list empty after step 2 | The Teamcenter log failed: check Integration Logs on the notice, or the container app logs. |

---

## Scene 5.A4 [5.13] – Field change tracked to verified closure, with aging (Field Change Coordinator)
> **PDF:** Additional, p49

### Before the demo
**PCN-6001** is *Draft* after reset. Open Field Changes / PCNs → **PCN-6001** → **Campaign**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **Find affected tools** (~10 s) → 5 tools checked, **3 affected**, 1 already compliant, **25%** (1 of 4) | "The Field Change Agent applies the FCO criteria to the installed base and Teamcenter's as-maintained BOM. The result matches the expected tool list: 324345, 545345 and 435234 affected, and 342346 already fitted in the pilot." [S5-FC-02] |
| 2 | **Create campaign work orders** → WOs **36001–36003**, status *Scheduled* | "One Lam-funded work order per affected tool." [S5-FC-02] |
| 3 | **Prioritize tools** → *Priority by criticality and risk*: 1. 545345 (score 3, PM due same quarter), 2. 324345, 3. 435234 | "Affected tools are ranked by criticality and risk. 545345 goes first: CD drift on gate etch, and it has a PM in the same quarter, so one tool-down covers both." [S5-FC-04] |
| 4 | **Confirm customer window** → *Customer 2 confirmed Q2 2027 (Apr-Jun) window – Customer 2 fab manager, Fab 3, date*; 3 WOs updated | "The customer's timing confirmation is recorded with who confirmed it and when, and it's stamped on every campaign work order." [S5-FC-05] |
| 5 | Right column → *Open field-change WOs: aging*: each WO with *Open n d* (amber after 14 d, red after 30 d) and *starts in n d / overdue* | "Aging is visible: how long each field-change WO has been open, and whether it's overdue against its window." [S5-FC-09] |
| 6 | Tool **324345** → **Verify & close** (~10 s) → *Executed: crew ENG-MB + ENG-DS (Akara BX L2+) booked and completed, 10 h; kit (synthetic) UPG-ABX-HEM-01 × 6 used; tasks 100%; debrief note* then *Verified 2026-…: BOM rev D (TC-VF-…)*, WO 36001 closed, compliance **50%** (2 of 4), notice *In Progress* | "Each tool is tracked to verified closure. The work order shows the execution: a two-engineer Akara BX crew, the retrofit kit consumed, the tasks done and the debrief. Then the agent checks Teamcenter for BOM revision D before it closes the WO, and compliance moves from 25 to 50 percent." [S5-FC-07] |
| 7 | Open WO **36002** (tool 545345) → **Field desk** → *Open field-change notices for this tool*: **PCN-6001**, 50% compliant, window | "And the engineer on an affected tool sees the open field change in his work package." [S5-K-03] |

### Expected outcome
PCN-6001 is *In Progress* at 50% compliance, with priority ranking, customer window and verified WO 36001 (2 completed crew bookings, kit × 6 *Used*, tasks 100%, debrief note). WOs 36002 and 36003 are open, with aging shown.
Shots: 5.13-1, 5.13-2, 5.13-3 (3b), 5.13-4, 5.13-5, 5.13-6, 5.13-7.

### Reset
The s5b reset deletes the campaign WOs (with their actuals) and the PCN-6001 logs and agent actions. It also restores PCN-6001 to Draft with no priority, the CSV window and no compliance.

## §9.7 – Scenario 5 evaluation (p50)
> **Lam asks:** Lam-defined configuration (work order categories, states, sign-off by contract, rules) and the outcome measures: traceability, case closure, as-maintained update time, re-keying.
> **Scenes:** 5.E1

## Scene 5.E1 [5.17] – Service configuration and outcome measures (Service Operations Lead)
> **PDF:** §9.7, p50 · **Run order:** Best after 5.1b–5.3c (counts are live)

### Before the demo
- Web resource `lam_/html/gap_fix5_measures.html` (read-only; no reset). Every figure is computed live from Dataverse, so counts reflect what has been run. Best shown after 5.1b, 5.2a, 5.2b, 5.3b and 5.3c.
- Say: these are demo measures on synthetic data, not Lam baselines.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Lam Demo app > open web resource **Service configuration and outcome measures** (`gap_fix5_measures.html`); it opens full-page and its header reads *Field Service · Lam-defined configuration* whichever area you are in. Point at the KPI tiles, **Work order categories and states** (Corrective, Field Change, Predictive, Preventative, Service Order, Tool Install, Warranty Repair; Lam status and system status) and **Sign-off requirement by contract** (required or not, who signs). | "Lam owns this configuration: the work order categories and the states every WO moves through, and per contract whether customer sign-off is required and which role may sign. Results-based contracts close without sign-off; billable work and installs always need it." [S5-D-14, S5-D-15, S5-D-16, S5-UC5.2-45, S5-O-01] |
| 2 | Scroll to **Paid-work authorisation, cost limit and scope-change threshold** and **Account currency**. | "The customer PO sets the cost limit; a scope change over it needs the Service Manager and customer re-authorisation, as you saw on 34539. Taiwan accounts bill in New Taiwan Dollar at 32 to the dollar; the demo computes amounts in USD and shows the conversion. Plant 4100 and partner site 300145 come from the same account set-up." [S5-D-17, S5-D-18, S5-UC5.3-05] |
| 3 | Scroll to **Field Service Rules in force**: the row tagged **Quality trigger** (R-WAR-01, premature failure → NCR in ComplianceQuest, with its failure evidence) and **R-CORE-EXCH** (close held while the exchange core is out). | "The quality trigger is a rule, not a person's judgement: a part failing inside its expected life with this evidence raises a non-conformance in ComplianceQuest, separate from the warranty claim. The exchange-core rule holds closure until the core is back." [S5-D-19, S5-UC5.5-11, S5-V-16] |
| 4 | Scroll to **Trace: every work order to its demand, tool and coverage**. | "Every work order traces to its demand (case, install order, field-change notice), its tool and its coverage decision, with the contract or warranty link." [S5-O-01] |
| 5 | Scroll to **Case closure** and **Time until the as-maintained record is updated**. | "Cases close when all their work orders close; open ones show what they wait for. And we measure the time from the engineer's debrief to the installed-base change and the Teamcenter release." [S5-O-07, S5-M-04, S5-ST-08] |
| 6 | Scroll to **Knowledge candidates waiting for a named validator**. | "Candidates from the debrief, the shift pass-down or the escalation answer each wait for a named validator. The agent cannot publish." [S5-K-09, S5-AI-12, S5-UC5.2-41] |
| 7 | Scroll to **Re-keying** (target zero). | "Values captured once at the debrief and every place they reappear automatically: SAP confirmation, ComplianceQuest record. Re-keyed fields: zero." [S5-M-01, S5-O-02] |
| 8 | Area switcher (bottom left) → **Field Service** → **Field Service Rules** list view (*Active Field Service Rules*, 8 rows). | "The same rules are ordinary Dataverse records that Lam maintains; no code change to adjust them." [S5-D-19, S5-UC5.5-11] |

### Expected outcome
| Step | Result |
|---|---|
| 1 | KPI tiles (traced WOs, cases closed, median as-maintained minutes, re-keyed fields 0, contracts requiring sign-off, active rules); categories with WO counts; sign-off per contract |
| 2 | 34539 Billable $7,000 limit, scope change denied; APAC accounts TWD rate 32, Global accounts USD |
| 3 | Rules list with the *Quality trigger* tag |
| 5 | ALM-5001 / SR-5301 closed; median debrief → IB change in minutes, steward state |
| 6 | Proposed candidates, validator *Product Support (Dr. Elena Rossi)* |
| 7 | Every row *0 re-keyed* |

Shots: 5.17-1 – 5.17-8 (5.17-5a cases, 5.17-5b as-maintained).

### Reset
None (read-only page).

## Extra – Also shown: not a PDF use case
> **Lam asks:** Optional if time allows.
> **Scenes:** 5.X1

## Scene 5.X1 [5.4] – Preventive maintenance driven by EI RF-hours (Service Planner)
> **PDF:** Extra

Out-of-box Field Service **Asset maintenance (preview)**. Say it's preview: it shows the direction, not something Lam would run in production today. The PM intervals, meter readings and usage rates are synthetic; the template, plans, forecast and work orders are real Field Service records.

### Before the demo
- Run `python provision_maintenance.py --org https://forge-lam.crm.dynamics.com` the day before. It rebuilds the template, the plans on all five Kiyo GX tools (21345, 98754, 77001, 23435, 64567), 30 days of RF-hour readings, and releases the due PM work orders on **98754** only (not on 21345, which 5.2 uses).
- *Path:* Lam Demo → Field Service → **Tools (Customer Assets)** → **21345 - Kiyo GX**; the template is under Field Service Settings → **Maintenance Plan Templates** → **Kiyo GX PM program**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | **Kiyo GX PM program** (Maintenance Plan Template) → **Maintenance Schedules**: *Chamber wet clean every 1,000 RF-hours* (Total Life / Usage Milestone), *Consumables: edge ring x2 then kit* (Sequential), *Quarterly PM* (Calendar) | "Service engineering defines the PM program once per platform: a wet clean every thousand RF-hours, a consumables sequence driven by usage, and a calendar quarterly PM. The intervals here are illustrative." |
| 2 | Tool **21345** → **SMU History** tab: one reading every 3 days, ~11,145 RF-hours today | "The meter is RF-hours from Equipment Intelligence. Field Service supports one meter per asset, so RF-hours drives the forecast; wafer count stays in EI as context." |
| 3 | **Maintenance** tab → *Maintenance Plan Summary* + *Service Events* timeline: *Chamber wet clean* (Asset-Life Milestone, Due today), *Edge ring replacement* (Sequence, Due), then forecasted events with *Due in N days* | "The template was applied to every Kiyo GX in the fleet. From the RF-hours rate, Field Service forecasts when each service falls due: calendar, usage and sequence on one timeline." |
| 4 | **View plan** → plan *21345 - Kiyo GX PM plan*: *Projected SMU Per Day* **18.9**, In Service SMU, service account and TWD price list (*Maintenance Work Order Defaults*) | "The usage rate is recalculated from the readings. If the fab runs this tool harder, the dates pull in automatically." |
| 5 | Tool **98754** → **Maintenance**: *Chamber wet clean* and *Edge ring replacement* show **Work Order Created** with WOs **00035** / **00036** (*Unscheduled*) | "Inside the lead window the PM work orders are created on their own, with the asset, incident type and price list from the plan, no one typing them." |
| 6 | **Work order 00035** → Overview: *Preventative Maintenance · Chamber wet clean · 98754 - Kiyo GX* → **Book** (optional) | "From here it's a normal work order: it goes to the schedule board and the scheduling agent like any other." |
| 6.1 | Work Orders → **34535** → Overview: **Predictive Maintenance**, Customer 2 APAC, tool **545345** Akara BX (Fab 12A), RF generator **815-348982-090**, **Billable**, Completed. | "This is the fleet-matching case from the workbook: EI matched the RF generator pattern across the fleet and a predictive WO was raised on 545345 for Customer 2, worked by Murali Bati and Don Sanborn." [S5-D-03] |

### Expected outcome
| Item | Result |
|---|---|
| Template | **Kiyo GX PM program**, 3 schedules, lead time 14 days, forecast horizon 120 days (calendar 365) |
| Plans | One plan per Kiyo GX tool, in service today, SMU/day 15–20 RF-h |
| 21345 | Chamber wet clean + edge ring **Due**, no work orders (protects 5.2) |
| 98754 | WOs for chamber wet clean and edge ring, *Preventative Maintenance*, Unscheduled |

### Reset
`python provision_maintenance.py` rebuilds everything (deletes the plans, readings, template and released PM work orders first). `--reset` removes it all; `--no-release` forecasts without creating work orders.

### Troubleshooting
| Symptom | Fix |
|---|---|
| Maintenance tab is empty | Rerun `provision_maintenance.py`; check Field Service Settings → Asset maintenance is enabled. |
| No work orders on 98754 | The plan's price list must be in the account currency (*Lam Demo Price List (TWD)*); the script sets it. |
| Events show as overdue | The plan starts the day the script runs; rerun it the day before the demo. |

---

## Across the platform (PDF §4 p13–14 · Appendix A p52)

## §4.1 – How a scenario is evaluated (p13)
> **Lam asks:** Evidence of records, actions, outcomes, links, exceptions and audit trail; knowledge used in line with access rules.
> **Scenes:** C.1, C.2

## Scene C.1 [C.1] – Same data, restricted user: role, field security and the agent acting as the user (Sales Ops / IT)
> **PDF:** §4.1, p13

### Before the demo
- Lam Demo app > **Command Center** (James Bowen, normal sales user in the root BU).
- Built and provisioned by `provision\gap_cross.py`:
  - **Security:** business unit **Lam Sales - Restricted (demo)** and security role **Lam Restricted Sales - no export-controlled** (no export-controlled knowledge, read only what is shared).
  - **Field security:** profile **Lam Cost, Margin and Export-Controlled (cleared)** on product `lam_unitcost` / `lam_traderestriction`, quote line `lam_linecost` and opportunity `lam_margin` / `lam_costatapproval`. Every root-BU user is cleared through the BU team; the persona is not.
  - **Integration payloads:** the restricted role has no Write on `lam_integrationlog`. Its request/response columns are column-secured. Profile **Lam Integration payloads - submit only (restricted)** lets Riley create a request but never read a payload back.
  - **Persona:** application user **Riley (Lam Demo Restricted Sales Persona)** in the restricted BU.
- `seed_ext\cross.py` (run by the gaps reset) shares Customer 1 APAC records with Riley and revokes export-controlled and other-customer knowledge.
- The service (`integration\ext\cross.py`) answers "Ask as" by impersonating the requesting user. It uses the `MSCRMCallerID` header, so Dataverse enforces role, sharing and field security.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Command Center > tile **Security**. The table loads every query twice, once as **James Bowen** and once as **Riley**. Point at **Accounts 18 vs 1**, opportunity margin **38.33% vs 🔒 Secured**, product **853-55120-001** unit cost **$41K** and trade restriction **Export licence check** vs **🔒 Secured**, Quotes, and Knowledge **export-controlled articles 1 vs 0**. | "Same query, same tables, two users. Riley's role and business unit limit which accounts and quotes she sees. Column security hides cost, margin and the export-control classification even on records she can open, and export-controlled articles are never shared with her. This is standard Dataverse role-based plus field-level security, not a custom filter." [S1-5.7-NF5, S1-5.7-NF6, S2-N-05, S2-N-06, S3-N-05, S4-N-02, S5-N-05, S3-CM-07, S4-K-03, S4-D-10] |
| 2 | Point at the row **SAP / Kinaxis integration payloads**. James sees **payloads readable on 50** with a live SAP payload; Riley sees the same 50 calls (status only), **payloads readable on 0**, and the lock icon **Payload secured**. | "Integration logs hold real customer, price and order payloads. Riley can see that a call happened and whether it worked, but the request and response bodies are column-secured, and her role cannot edit a log." [S1-5.7-NF5, S2-N-05, S4-N-02] |
| 3 | Scroll to **Ask the agent, as each user** and click **Ask as both users**. Wait about 20 s for **Done**. | "Now the same question goes to the agent twice. The request is created as each user and the service reads Dataverse impersonating that user. James gets margins and the export-controlled part cost. Both answers open with the true number of open opportunities each user can see (an exact `$count` query run as that user, so the agent never claims more). Riley gets the same pipeline with 'margin not available to this user', and the agent tells her that secured fields exist without leaking them. The agent can only see what the person it acts for can see." [S1-5.7-NF7, S2-N-07, S3-N-06, S4-N-03, S5-N-07] |
| 4 | Point at the card header **Created by Riley ... (on behalf of James Bowen)** and the **AI** badge. | "Each answer is stored as an agent action stamped with the user it acted for. Scene C.2 shows that stamp in the audit trail." [S1-5.7-NF7, S2-N-07] |

### Expected outcome
- James sees 18 accounts, margins and the $41K cost.
- Riley sees 1 account, and every secured column shows 🔒 Secured.
- Riley sees 0 export-controlled articles and 0 readable integration payloads (lock icon, Payload secured).
- Each AI answer starts with the exact open-opportunity count visible to that user.
- Both AI answers differ only by what each user may see.
- Shots: C.1-1, C.1-1a, C.1-2.

### Reset
None needed. The Ask creates two new Demo Control AskAs logs plus agent actions, which are harmless. `python gap_cross.py --only share` re-applies the sharing, and `--only security` re-applies the role, field-security profiles and payload restriction. Both are part of the gaps reset.

## Scene C.2 [C.2] – Who did what, as whom: audit trail (Compliance / IT)
> **PDF:** §4.1, p13

### Before the demo
- Org auditing and user access auditing are on (retention 30 days). Table auditing is on for agent action, integration log, case, quote, quote line, entitlement, opportunity, order, order line, booking, work order, customer asset (installed base), agreement, knowledge article and product (`gap_cross.py --only audit`).
- Run C.3 first so the drill case has a hold and retry history.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Command Center > tile **Audit trail**. Show **Org auditing on / User access audit on**. The left list holds native Dataverse audit rows (table, record, change, user, calling user). The right list holds agent decisions with **Acting for**. | "Every change to entitlements, approvals, quotes, orders, work-order sign-off and installed base is in the native Dataverse audit log, including those made by the integration service and the agents. On the right, every agent decision is stored with the human it acted for. 'Service (system trigger)' means no human started it." [S1-5.7-NF3, S2-N-03, S3-N-02, S5-N-03, S1-C-10] |
| 2 | Click the **Case** chip, then click the top audit row. Old → new values expand. Point at the **Entitlement ... Acting for James Bowen** agent row. | "Each audit row opens to old and new values straight from Dataverse. That is how a reviewer sees what changed against the previous version. Entitlement actions taken by the agent carry the user they ran for." [S2-UC2.5-03, S1-5.7-NF3, S2-N-03] |
| 3 | Open case **DRILL-9503**, then **Related > Audit History**. | "The same trail sits on the record itself. The service held the case after SAP failed (In Progress → On Hold), the retry released it, and the SAP order number and commit date came back. Commit-date changes stay visible internally. The **Order line (commit date)** chip on the audit page shows the same thing for order lines." [S4-4.4-E09, S1-C-10, S5-OFF-15] |

### Expected outcome
- Native audit rows with user and calling user.
- Agent actions stamped Acting for.
- Case Audit History shows Status Reason On Hold ↔ In Progress, SAP SO ID and Commit Date.
- Shots: C.2-1, C.2-2, C.2-3.

### Reset
None. Audit rows are append-only.

## §4.3 – Checks that apply to every scenario (p14)
> **Lam asks:** A rejected or delayed endpoint call: recorded failure, held state, controlled retry, final response, no duplicates or lost updates.
> **Scenes:** C.3

## Scene C.3 [C.3] – Endpoint failure, hold and controlled retry (Integration / IT)
> **PDF:** §4.3, p14

### Before the demo
- Command Center, scroll to the **Integration failure drill** card. The status pill should read **Not armed**.
- The drill case **DRILL-9503** (Customer 1 APAC, 716-23455-021 x2 to 300145, synthetic) and its pending order are seeded by `seed_ext\cross.py`. The Drill button also self-heals the order if a reset removed its line.
- Arm and send straight away. The arm fires on the **next** SAP call, so other activity in the environment could consume it.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Click **Arm SAP 503**. The pill turns red: **Armed: next SAP call returns 503**. | "We simulate an SAP outage. This is disclosed: the arm is itself a logged Demo Control action, and every injected failure is written on its log row. We never fake success." [S1-C-08, S5-C-07, S2-D-13] |
| 2 | Click **Send drill spares order (case DRILL-9503)**. Within seconds the row **SAP S/4HANA CreateSparesOrder** shows **Retrying · 503**, and tries count up. | "The real spares-order call goes out and SAP answers 503. The service retries with backoff, and the record shows the pending state while it does." [S1-C-02, S2-C-01, S2-C-02, S3-CM-01, S3-CM-02, S4-C-01, S5-C-01, S5-C-02] |
| 3 | Wait about 15 s: **Failed - held · 503**, tries **3**, plus a **Retry** button. | "After four attempts it stops and holds. The message is plain: nothing was posted twice, and the D365 record keeps its state until someone retries." [S3-CM-11, S2-C-02, S4-C-01, S5-C-02] |
| 4 | Click the case link or open case **DRILL-9503**. Story shows **On Hold**, with an **Integration hold** note in the timeline. | "The business record is visibly on hold, so the agent can't silently move on." [S1-C-02, S2-C-02, S3-CM-02] |
| 5 | Back on the Command Center, click **Retry** on the held row. The row turns **Completed · 201**: **SAP spares order 8118333 released (case DRILL-9503)**. | "A controlled retry re-sends the same request with the same key. SAP returns one order. There is no duplicate order and no lost update, and the audit keeps every attempt." [S2-C-03, S2-C-04, S3-CM-03, S3-CM-04, S4-C-02, S5-C-03, S5-C-04, S1-C-05, S2-C-05, S5-C-05] |
| 6 | Open case **DRILL-9503** again: **In Progress**, **SAP 8118333**, commit date, SAP order **Released**, shipment planned. | "SAP status and commit date return to the case automatically: status sync after recovery." [S3-CM-10, S4-O-05, S4-4.2-08] |

### Expected outcome
- The log goes Sent → Retrying → Failed (held, 503, 3 retries) → Completed 201 with one SAP order number.
- The case goes On Hold → In Progress with the SAP SO and commit date.
- Shots: C.3-1 … C.3-6.

### Reset
- `python provision\gap_cross.py --only share` resets DRILL-9503 and its order to pending, and is part of the gaps reset.
- Or simply click **Send drill** again. The Drill op clears the old SAP number and restores the order line itself.
- Use **Disarm** if an arm is left unused.

## §4.2 – Measurement rules and each scenario's Evaluation (p14)
> **Lam asks:** Each measure reported with its numerator and denominator, approvals separated from avoidable work, one clock.
> **Scenes:** C.4

## Scene C.4 [C.4] – POC measures dashboard (Exec / PMO)
> **PDF:** §4.2, p14

### Before the demo
- Command Center tile **POC measures** (web resource `gap_cross_kpi`).
- Native dashboard **Lam POC Measures (S1-S5)** in the Lam Demo app. It holds the KPI page plus six system charts over live Dataverse data.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Tile **POC measures**. Read the counting rules line, then the S1/S2 cards: touchless share **with numerator / denominator by channel**, intake vs booked (duplicates, rejections and holds separated), PO-to-booked median and p90, **mandatory approvals vs avoidable corrections**, booked terms applied, and forecast latency. | "Every percentage shows its numerator and denominator. The manifest is the denominator. Duplicates count once in intake and never in booking. Mandatory human approvals are reported apart from avoidable corrections. One clock runs from record created to completion, with simulated waits taken out." [S1-C-11, S1-C-12, S1-C-13, S1-C-14, S2-M-13, S2-C-06, S1-5.7-M2, S1-5.7-M4, S2-M-12, S2-M-14, S2-AI-09, S4-M-06] |
| 2 | Scroll: **S3** (time to quote, approval cycle, contract activation, renewals captured), **S4** (touchless spares, intake to SAP order, classification accepted, entitlement automatic, **exceptions resolved within SLA**) and **S5** (micro-schedule, generated WOs, troubleshooting with citation, knowledge drafts, entitlement at creation, **tool alarm to case and work order**, **IB changes applied automatically**). Then **Integration and agents** and the **Cycle time by step** table. | "The same live data gives each scenario's measures. Integration calls, held records, simulated wait time and AI-model vs rules decisions are all counted, and every step has a median and p90." [S3-M-01, S3-M-02, S3-M-03, S3-M-04, S3-M-05, S4-M-01, S4-M-02, S4-M-03, S4-M-04, S5-AI-14, S5-AI-15, S5-AI-16, S5-AI-17, S5-M-02, S4-M-05, S5-M-03, S5-M-04, S3-N-01, S1-5.4-13] |
| 2a | Continue to **All scenarios Re-keying and linkage (target zero)**: **0** fields re-keyed opportunity > quote > deal > booking > order, **0** re-keyed case > WO > debrief > IB, the share of downstream records created by the agents, and **0 \| 0** unlinked records \| spreadsheet imports. | "Re-keying is measured, not just claimed. For every quote, order, booking, case, work order and asset the agents created, the Dataverse audit log is checked for a person retyping a field that was carried from upstream. It's zero, and no record sits outside the chain or came in through a spreadsheet." [S1-5.7-M1, S2-M-10, S2-M-11, S5-M-01, S5-O-02, S1-5.7-02, S2-M-01] |
| 3 | Open the native dashboard **Lam POC Measures (S1-S5)** (Dashboards). Scroll to the charts: integration log by status and system, agent actions by agent, PO intake by booking status, and cases by type. | "It is also a standard D365 dashboard, so charts drill into the underlying records. No Power BI is needed for the POC." [S1-C-11, S4-M-01, S2-AI-09] |

### Expected outcome
- KPI tiles with numerator/denominator and ReqIDs.
- The re-keying tiles read 0 / 0 / 0 | 0. The SLA, alarm and IB tiles are computed live, so their values move with the scenario runs; the S5 IB tile shows reviews still waiting for the steward until the S5 scene completes them.
- The native dashboard renders the charts.
- Shots: C.4-1, C.4-1a (re-keying, integration, cycle time), C.4-1b (S4/S5 incl. SLA, alarm, IB), C.4-2, C.4-3.

### Reset
None. The page and charts are computed live.

## App. A – Solution area coverage (p52)
> **Lam asks:** Every solution area mapped to the scenarios that prove it.
> **Scenes:** C.5

## Scene C.5 [C.5] – One platform, every Appendix A solution area; evidence versions (Exec / Enterprise architecture)
> **PDF:** App. A, p52

### Before the demo
- Command Center. The header line under the greeting shows **Data pack: Lam POC synthetic data pack, Workbook Version 1.0 · Run sheet: Lam POC demo runbook rev … · Environment: forge-lam**.

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Point at the version line under **Good afternoon, James**. | "Every screenshot and recording carries the data pack and run-sheet versions and the environment, so evidence is traceable. We use Lam's synthetic data pack as issued." [S1-C-09, S2-D-17, S3-CM-09, S4-D-22, S5-C-08, S3-CM-08, S1-5.6-09] |
| 2 | Tile **Coverage**. Walk down the 14 Appendix A solution areas (account, opportunity, forecasting, CPQ, slotting, deal management, booking, order validation, contracts/entitlements, services product line, installed base, spares, service operations, knowledge) with S1–S5 dots and live record counts. Click any **Open** link (e.g. **Installed base**). | "Every solution area the POC names runs in one Dataverse, with live record counts. The same accounts, cases and installed base flow from scenario to scenario, so no data is re-keyed between solution areas." [S2-V-10, S2-M-01, S1-5.7-02, S5-O-02, S2-M-02] |
| 3 | Back on Command Center, tile **Mock samples**. Point at the yellow **SYNTHETIC** banner and the endpoint list (system, operation, `/api/mock/...` path, calls, HTTP codes, median delay). The first endpoint with a failure opens automatically, for example **Kinaxis SlotRequest**: **Retry sample: attempt 1 returned HTTP 503, then the service retried**, with request and response JSON. Click any other row to open its sample. | "Lam hasn't issued its common request/response samples yet. This is our mock pack: every endpoint, the exact JSON we send and receive, delays and injected errors, all taken live from the integration log and labelled synthetic. When Lam's samples arrive, they replace these one for one." [S1-C-07, S2-M-02] |

### Expected outcome
- The version line is visible on the Command Center.
- The coverage grid shows 14 areas with live counts and working links.
- The mock sample pack lists every mocked endpoint with live request/response JSON and at least one 503 retry sample.
- Shots: C.5-0, C.5-0a (Command Center tiles incl. Mock samples), C.5-1, C.5-2, C.5-2a.

### Reset
None.

## CPQ scene (lamdemo org) – Mach IQ configuration rules, BRD 4.1–4.26 + quote rules Q1–Q8 (Sales Ops / Product Marketing)
Org: **https://lamdemo.crm3.dynamics.com** (not forge). Screenshot walkthrough: `Lam-CPQ-Config-Rules-Build.pptx`.

**Say it plainly:** the rules are scripted in the **Configure** tab (a demo model of what SAP VC or a CPQ engine would enforce), and Mach IQ products, prices and BOMs are synthetic. Quote lines, configuration status and saved configuration are real Dataverse writes.

### Before the demo
- Reset (below). Then **400140_v1** (Customer 1 APAC, 100245) is *Not Checked* with no lines, and **400141_v1** (Customer 4 Foundry, 100260, refurbished) is *Incomplete* with a saved draft.
- Open each quote once to warm the Configure tab (it takes about 9 seconds to load the first time).

### Click path and talk track
| # | Click | Say |
|---|---|---|
| 1 | Quote **400140_v1** → **Configure** tab → **Start over** | "Mach IQ: one platform, up to 5 process modules, and every choice checked as you go." |
| 2 | Panel **BRD coverage** → **Show me** on each row in order (4.1 add-on/blank-off, 4.2 PM type drives liquid delivery, 4.3 complete system needs 5 PMs, 4.4 wafer size, 4.5 ESC coating, 4.7 tool/platform compatibility, 4.8 spare-kit quantity limit, 4.9 FCID, 4.10 exhaust/turbo BOM) | "Each row is one rule type from Lam's document. The flashed value is the one the rule changed or blocked." |
| 3 | After 4.8 set **Spare kits** back to 2 | "Quantity limits block Apply until they're fixed." |
| 4 | Any flagged value → **Why?** | "The explanation names the rule, so a seller isn't guessing." |
| 5 | General → Platform **TM4** | "4.18: a 4-port platform drops PM5 and takes a $220K variant condition." |
| 6 | Section tabs **Software** → **Spares** → **Service** (above the configuration) | "One configurator for the whole quote. Recipe licences follow the process PMs (Q2), starter spares kits follow the PM types and liquid delivery (Q1)." |
| 7 | Service → Service plan **none**, then try **Uptime guarantee** (locked); Software → EI **Basic**; Service → **A-Fab with uptime guarantee**; Software → EI **none** | "Rules cross sections: uptime needs EI analytics (Q3)." The quote turns *Inconsistent*; click **Fix** in the Software section. Also: consignment spares need a service plan (Q4). |
| 8 | Contract term **36 months** → right pane **Quote summary** | "One quote, two fulfilment paths: one-time lines to the SAP sales order, recurring lines to the service contract (Q6, Q8)." Header shows Quote total, SO one-time and SC n months. |
| 9 | **Apply to quote** → **Studio** tab | "The lines, the credit and the SAP VC summary land on the quote; status is Valid." Check: the Studio total equals the configurator's **Quote total**; each line's configuration text starts with *[Sales order]* or *[Service contract]*. |
| 10 | Quote **400141_v1** → **Configure** → **Service** | "A refurbished build: the target BOM (4.14), RF match v2 grandfathered (4.15), and a Reliant 6-month warranty (Q5: standard 12 hidden, extended 36 locked)." |
| 11 | **Save draft** | "4.24: save an incomplete configuration and come back to it." Toast *Draft saved … (Incomplete)*. |
| 12 | Ribbon **Validate Config** | The banner says Mach IQ rules run in the Configure tab: "For Mach IQ the check is the configurator itself." |

Q7 (Add-on PM adds the integration service) is easiest on 400140: General → System type **Add-on PM** adds *Add-on integration* (+$45K) in Service. On 400141, Add-on also trips 4.3 (two Strata GX), which is correct. All Q-rules have **Show me** rows in **BRD coverage** (pq1–pq8). The SAP sales order / Icertis contract split is a tag on the quote lines; both hand-offs are mocked.

### Reset
```
python provision\load_seed.py --org https://lamdemo.crm3.dynamics.com --only quotes   # 400140 back to Not Checked with no lines; 400141 back to Incomplete with its draft
python provision\provision_cpq.py --org https://lamdemo.crm3.dynamics.com            # only if the Configure tab or configurator.html changed
```

### Troubleshooting
| Symptom | Fix |
|---|---|
| Configure tab blank | Wait about 10 seconds, then hard refresh (Ctrl+Shift+R). If it's still blank, redeploy with `provision_cpq.py`. |
| Apply is disabled / *Inconsistent* | A rule is still flagged (often spare kits from 4.8, or uptime without EI from Q3). The red section tab shows where; click **Fix**, or **Start over**. |
| Old values after Apply | A stale browser tab. Close the other tabs and reopen the quote. |
| `load_seed` fails with 401 *insufficient_claims* | The network IP changed (Conditional Access). Run `az login --tenant dcca458f-654b-4dd2-898b-0dc20408c8c3 --scope https://lamdemo.crm3.dynamics.com/.default`, then retry. |

---

## Superseded scenes
Kept for reference; not part of the PDF run.

### Scene 5.5 (superseded by 5.5a, 5.4a and 5.5b) – Warranty claim validated on actuals (Warranty admin)

> **Superseded by Scenes 5.5a, 5.4a and 5.5b. Do not run 5.5 on its own.** Run 5.10–5.12 after Scene 5.1a, in place of 5.5. They cover the same claim (**WC-5501** on **WO 34534**) end to end and add the parts the PDF asks for:
> - the resident engineer opens the WO at the tool with no case (5.10);
> - parts, knowledge and escalation from the field (5.11);
> - time, travel and expenses, the debrief, validation on actuals and the warranty/billable split (warranty credit **$9,900**, billed **$11,200**), the SAP credit memo and the ComplianceQuest NCR + EHS event (5.12).
>
> After a reset, WC-5501 is **Draft** with no WO. The 5.12 debrief submits it, so the old **Validate Claim** on a *Submitted* claim no longer applies at the start.

---

## Not yet in this runbook
The offline work package and sync conflict are now built (Scenes 5.A1 and 5.A2). The PO agent reads the PDF with the AI model (Agent Actions, AI Path = AI). What remains:
- **Native Field Service mobile app on a device:** Scenes 5.A1 and 5.15 were shot in the browser rendering of the offline profile. Sign in to the Field Service Windows app on forge to re-shoot them on the native app before Dec 17.
- **Copilot on mobile** (recap, work-order update): config only, preview; not shown on a device.
- **Simulated endpoints:** SAP, Kinaxis, Icertis, MDM (Informatica), PLM/Teamcenter, ComplianceQuest, Workday Adaptive and EI. The D365 side (records, rules, approvals, logs, agents) is real. Say so if asked.

**Org look**: forge uses the same Lam Research theme and app header colors as lamdemo (`OverrideAppHeaderColor` = `new_brandtheme_header_colors.xml`, header #E6E3DC). Forge is a Sandbox environment, so the platform still draws the navy **SANDBOX** header bar. Only converting forge to Production removes it, and we decided not to. If asked, say "this is our sandbox build org."

**Mobile Copilot (config only)**: org settings `CopilotRecapMobileEnabled` and `CopilotWorkOrderUpdateMobileEnabled` are on in forge, and the standard *Field Service Mobile - Offline Profile* includes work orders, customer assets and knowledge articles. These are preview features and have not been shown on a device.
