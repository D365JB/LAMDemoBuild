# Lam Research DT R2 – End-to-End Demo Storyline (Sales → Service)

**Platform:** Dynamics 365 Sales, Customer Service, Field Service on one Dataverse data model, with Copilot Studio agents, Power Pages (MyLam), Fabric + Power BI
**Source:** *Lam Research DT R2 Platform RFP – POC Scenarios v1.0 (Nov 2, 2026)*. Scenario and use-case numbers follow that document.
**Demo date:** Dec 17, 2026 (see the date note in [03-Build-Plan.md](./03-Build-Plan.md): the RFP lists POC sessions for Dec 7–11)

---

## 1. Story in one sentence
> *"One customer, one tool, one record. From the first fab signal to the engineer's signature, Customer A's tool moves through D365 without re-keying. SAP, Kinaxis, Icertis, and the other Lam systems are used where they are the authority, and AI agents do the intake, triage, and drafting work while a person makes every decision."*

## 2. Golden thread (how the scenarios link)

```
Strategic Opp (Customer A, new node) ─► Transactional Opps (Tool A repeat, Tool B first-of-kind, Services)
   └─► CPQ quote ─► Slot request (Kinaxis) ─► Deal approval ─► PO intake agent ─► Booking ─► SAP SO ─► Warranty entitlement      [S1]
         └─► Variants: refurb, upgrade, eval, software, quote revision                                                         [S2]
Account 360 ─► Services opp ─► Service contract (Icertis + S/4 SM) ─► Entitlements active on start date ─► Renewal                [S3]
Email / EDI / portal / WO parts request ─► Spares case ─► Intake agent ─► Entitlement + price ─► S/4 order ─► Supply resolution     [S4]
Shipment ─► Install project + AI micro-schedule ─► Alarm ─► AI work order ─► Mobile + Copilot ─► One debrief ─► IB, CQ, finance   [S5]
```

## 3. Cast (demo personas → D365 role / app)

| Persona | D365 surface | Scenes |
|---|---|---|
| Sales Rep / Account Manager | Sales Hub, Copilot in Sales, Teams | 1, 2, 3 |
| Business Development / Product Line Mgr | CPQ, Deal workspace | 1, 2 |
| Deal Approver / Finance / Services Finance | Teams and Outlook adaptive-card approvals, Approvals app | 1, 3 |
| Operations Scheduling | Kinaxis (mock) → slot status back in D365 | 1 |
| Master Data Steward | Informatica MDM (mock) | 1 |
| Order Manager / Order Approver | Order Validation workspace (model-driven) | 1 |
| Contract Manager / Legal | Icertis (mock) + Contract record in D365 | 3 |
| Customer Service Rep / Spares Escalations | Customer Service workspace, Copilot in CS | 4 |
| Service Coordinator / Field Service Mgr | Field Service, Schedule Board, RSO | 5 |
| Field Service Engineer | Field Service mobile (offline), Copilot in Field Service | 5 |
| Product Support Engineer / SME / Knowledge Owner | Teams swarming, Knowledge workspace | 5 |
| Customer buyer | MyLam (Power Pages) and email | 4, 5 |
| AI agents | Copilot Studio agents: PO Intake, Deal Desk, Spares Intake/Clarify/Resolve, Troubleshooter, Knowledge Drafter, Micro-schedule | All |

## 4. Run of show (suggested 120 minutes; adjust when Lam issues the agenda)

| # | Act / Scene | Min | POC refs |
|---|---|---|---|
| 0 | Opening: architecture, one data model, "Copilot in the flow of work" | 5 | RFP §2.4 |
| 1 | **Act I – Win the deal** | 35 | S1 (1.1–1.5), 5.4 agent |
| 2 | **Act II – Variants in the same flow** (lightning round) | 15 | S2 (2.1–2.5) |
| 3 | **Act III – Sell and activate service** | 20 | S3 (3.1–3.4) |
| 4 | **Act IV – Keep the fab running: spares** | 20 | S4 (4.1–4.5) |
| 5 | **Act V – Install and service the tool** | 25 | S5 (5.1–5.5), offline, field change |
| 6 | Close: Fabric/Power BI KPIs (touchless %, knowledge-in-flow %), AI governance | 5 | §4.2 measures |

---

## 5. Scene-by-scene script

Legend for build type (required by POC §1.4): **N** = native · **C** = configuration · **X** = custom (low-code/pro-code) · **I** = integrated product · **S** = simulated endpoint

### ACT I – Win the deal (Scenario 1)

**Scene 1.1: Account 360 and the strategic opportunity** (Sales Rep)
- Open Customer A in Account 360: fabs, installed tools, open orders, entitlements, service contracts, and a Fabric-fed KPI tile. *(N/C)*
- Show the strategic opportunity's 8-stage business process flow (Research → … → Ramp). Show gate configuration: required fields and approver per stage. *(C)*
- **Exception (gate not met):** try to advance without required data. The BPF blocks the move and Copilot lists what is missing. *(C)*
- *Talk track:* "Lam owns the stages and gates as configuration, not code."

**Scene 1.2: Transactional opportunities and the combined proposal** (Sales Rep, BD/PLM)
- One click creates transactional opportunities for Tool A (repeat config, Fab 2), Tool B (first-of-kind), and Services, each inheriting customer, fab, and node. *(X: Power Automate/plug-in)*
- CPQ: configure both tools. Configuration rules come from **SAP VC**, mocked. Target price for Tool A is pulled from the last accepted price. Tool B's target price is set once by PLM. *(I/S)*
- Show target → offered → final prices over two rounds, either as an override or as a discount (a configurable switch), with approver and reason recorded. *(C)*
- **Customer spec:** Copilot proposes answers from approved past responses, with citations and no cross-customer leakage. Approved answers are saved back for reuse. *(X: Copilot Studio + Dataverse knowledge)*
- **Non-standard request** raised before a quote exists links to the quote line, and quote approval is blocked until it closes. *(C)*

**Scene 1.3: Slotting** (Sales Rep → Ops Scheduling)
- Submit a slot request from the configured quote to **Kinaxis (S)**. The committed ship date comes back. **SAP S/4 (S)** creates the sales order, linked to the quote and opportunity.
- **Show the integration log** for each call: request, response, retry on a seeded failure, and the business state while held (required by POC §4.3).

**Scene 1.4: Deal approval in the flow of work** (Deal Approver, Finance)
- Cost is pulled from S/4 (S). Deal approval runs as an adaptive card in Teams and Outlook (or on the in-app approval card via **Review & decide** on the opportunity Overview), and approvers can ask Copilot for a deal summary. *(C/X)*
- **Exception (cost change):** S/4 cost changes, the deal reopens, and only the affected approvers re-approve.

**Scene 1.5: PO intake agent and booking** **[AI moment]** (Order Manager)
- Run a batch of **10 synthetic POs**. The **PO Intake agent** matches each one to its accepted quote version. Five pass straight through. The other five raise the seeded exceptions: wrong opportunity (sent to the Sales Rep), duplicate, header-only portal PO, fab code in place of ship-to, and a local-language PO. *(X: Copilot Studio + AI Builder doc processing)*
- Booking returns booked value to the transactional and strategic opportunities with no double count. Account 360 shows the booked order and the **warranty entitlement**, which was generated, not keyed. *(X)*
- Live KPI tile: % touchless, with a reason recorded for each intervention.
- **Built (11/20):** Lam Demo app → **Home → PO Intake Board** (classic: **Bookings**). Each "PO 45000…" row is a received PO with the PDF attached (timeline) and the extracted data in *PO Data (Extracted)*. Select **exactly** the 10 Scene 1.5 POs: **4500098765, 4500098766, 4500098768, 4500098769, 4500098770, 4500098771, 4500098772, 4500098773, 4500098778, 4500099120** → **Run PO Intake Agent** (also on the form). Never run all Received POs: leave Scene 2's **4500099136** and other later-scene POs alone. The agent runs in the Lam integration service. It checks customer status (MDM), lines/price/qty vs. the primary quote, duplicates, the opportunity reference, VPA terms and the ship-to mapping. Then it books (`BK-<opp>-<nn>`), creates or links the D365/SAP sales order (booking → Released), rolls booked value up the opportunity hierarchy, and activates the tool warranty entitlement. Every decision is in *Agent Findings*, an Agent Action row and the Integration Log. Outcomes:

  | PO | Outcome | Why |
  |---|---|---|
  | 4500098765 | Released (touchless) | Quote 400123_v3 / FID 23456; links SAP SO 1020045678; credits netted (9.85M); warranty ENT-54645-WAR activated (Waiting until coverage start) |
  | 4500098766 | Released (touchless) | Spares contract 400124_v2 / CID 12345 → new SAP SO |
  | 4500098767 | **Held** | Customer 4 Foundry is a Prospect in MDM (quote allowed, booking not); released by MDM activation in Scene 1.6 |
  | 4500098768 | Released (touchless) | Portal PO, Customer 2, FAB-10 service site |
  | 4500098769 | Released (touchless) | VPA-5001 release #2 (price inside the agreement band, volume 2 of 3) |
  | 4500098770 | **Held** → Sales Rep task | Wrong opportunity (FID 23456 on a 78689 quote) |
  | 4500098771 | **Rejected** | Duplicate of 4500098765 (same requisition REQ-7731) |
  | 4500098772 | **Held** → Order Manager task | Header-only portal PO |
  | 4500098773 | Released (touchless) | Fab code F1-DOCK2 mapped to ship-to 300145; auto-resolved booking-issue task kept for audit |
  | 4500099120 | Released (touchless) | Traditional Chinese buy-out PO for evaluation tool 23462 |

  Touchless = 6 / 10; each intervention has a reason. *Honest note:* PDF extraction and translation are pre-extracted fixtures in `data/seed/po_documents.json` today. AI Builder document processing / Copilot Studio replaces that step, and the validation and booking logic stays the same. Reset for a re-run: `python provision/load_seed.py --org <url> --only bookings`. Presenter click path: [07-Demo-Runbook.md](./07-Demo-Runbook.md).

**Scene 1.6: Quick hits** (1.3 / 1.4 / 1.5)
- **New Customer B:** request goes to **Informatica MDM (S)**. Shows the duplicate alias block, a quote held until status allows, then prospect → active.
  - **Built (11/20):** new customer requests are D365 **Leads** (Lam Demo → Customers → Leads, tab *New Customer Request (MDM)*). **Submit to MDM** runs `mdm.customerrequest`: a duplicate check on name and aliases against the golden records, then denied-party screening. NCR-2002 is blocked on its alias *Customer 1 APAC Ltd.* (Rejected, Duplicate Of 100245). A clean request creates a Prospect account. Customer 4 Foundry (NCR-2003, 100260) is a Prospect: quote 400130_v1 exists (quote allowed) but its PO 4500098767 is held by the PO agent (booking not allowed). **Activate Customer (MDM)** runs `mdm.activatecustomer`: account → Active with an SAP sold-to, request → Active, and every PO held for that customer is re-queued to the PO Intake Agent, so PO 767 books touchless. Click path: [07-Demo-Runbook.md](./07-Demo-Runbook.md#scene-16a--new-customer-through-mdm-duplicate-block-prospect-activation-releases-the-held-po-master-data--order-manager).
- **Deal change in flight:** an upside → commit change appears in **D365 Sales forecasting** and is published to **Kinaxis / Workday Adaptive (S)**.
  - **Built (11/20):** a Dataverse webhook step on *Update of opportunity* (filtered to `msdyn_forecastcategory`) calls the integration service whenever the category differs from `lam_publishedcategory`. It chains **Kinaxis `ForecastUpdate`** (firm or forecast demand by quarter into the consensus demand scenario) → **Workday Adaptive `ForecastPublish`** (revenue to Commit/Upside Revenue for the quarter). Both are logged; the opportunity's Lam tab keeps *Last Published Category* and a timestamped history. Demo on CID 78689 (Best case → Committed). Native Sales forecast grid: one-time configuration in Sales Hub (see runbook). Click path: [07-Demo-Runbook.md](./07-Demo-Runbook.md#scene-16b--forecast-change-published-to-kinaxis-and-workday-adaptive-sales-rep--sales-ops).
- **VPA deal:** an agreement-level deal is approved with no opportunity. A third tool outside the agreed discount is held, and only the affected approvers are routed.
  - **Built (11/20):** VPA-5001 (3 × Kiyo GX, 30M, 16–24% discount, Net 90) is Approved at agreement level. PO 4500098774 (third tool at 9.2M = 26.4% off) is held by the PO Intake Agent, which raises a **release exception** on the agreement (a *SubmitDeal* with the PO's discount and resulting value). The approval engine from Scene 1.4 re-routes only Business development (discount) and Financial ADM (value/margin); Treasury keeps its approval (Net 90 unchanged). On the last approval the exception is recorded on the agreement and the PO is re-queued and books against the VPA. Rejection keeps the agreement Approved and the PO Held. Click path: [07-Demo-Runbook.md](./07-Demo-Runbook.md#scene-16c--vpa-release-outside-the-agreed-discount-hold-and-targeted-exception-approval-order-manager--approvers).

### ACT II – Variants in the same flow (Scenario 2): lightning round
- **2.1 Refurbished tool:** same configurator, the "refurbished" attribute drives the pricing method.
  - **Built (11/21):** opportunity 23460 (Reliant, *Refurbished*), quote 400127_v1. **Validate Config (SAP VC)** returns a consistent configuration plus the Reliant pricing method from the `sap.vccheck` fixture (refurbished = 50% of new list 11.8M + 100K recertification = 6.0M; used = 40%). The quote line price, list, target price and target-price source are written back.
- **2.2 Upgrade:** configured against the *as-maintained* installed base. An incompatible option is locked with the reason shown, and an out-of-date IB record is routed to the IB data steward.
  - **Built (11/21):** opportunity 23461 (Upgrade on installed tool 21345), quote 400128_v1 (UPG-KGX-RF2 420K, UPG-KGX-HTESC 180K). SAP VC compares each upgrade with the Teamcenter as-maintained BOM (fixture): RF2 OK; HTESC **LOCKED** (needs Kiyo GX_4) → quote Invalid/held. The D365 IB record (BOM rev C, no upgrades) differs from Teamcenter (rev D, liner kit FCO-2026-114), so a task *"IB data steward: update equipment 21345 as-maintained record"* is created.
- **2.3 Evaluation tool:** zero-value PO. Release waits for booking + validation + shipping approval. Separate records prove extension/overdue, buy-out and return; no reset between Scenarios 1 and 2.
  - **Scene 2.3a:** opportunity 23464 (Evaluation, 9.5M), PO 4500098775 (zero value). The PO Intake Agent books it at 0 (BK-23464-01) and holds release until slotting and shipping approvals are Approved, then creates the SAP evaluation order (ZEVL, no charge). Keep 23464 in evaluation for extension/overdue in Scene 2.3b; 23466 retains the failed-acceptance return branch.
  - **Dedicated Scene 2.3b buy-out:** FID **23469**, asset **EV-23469**, accepted quote **400135_v1 ($9.9M)**, customer **100245**, **Fab 1**, strategic **90001**. Historical zero-value PO **4500099135 / BK-23469-01** stays historical; new buy-out PO **4500099136** starts **Received**, with signed certificate **ACC-23469-01**, acceptance **Passed**, outcome **Buy-out**, window **2027-06-30**, extension **2027-07-31**, Lam-owned before booking. Intake creates **BK-23469-02** and the generated SAP sale/billing references, transfers ownership and adds another **$9.9M** to the live roll-up without touching Scene 1's **23462 / EV-23462 / 4500099130 / 4500099120 / BK-23462-01/-02**.
  - After slide **295**, slide **297** intentionally has **no intake button** on the booked evaluation card. Re-run only PO **4500099136** from the **PO Intake Board** to prove idempotency: no second booking, order or roll-up increment. The **targeted EV-23469 → Reset this evaluation** (`s2eval`) restores only its buy-out PO to Received and leaves Scene 1 records unchanged. **Presenter Reset Scenario 2 / Reset demo remains broad and rewinds Scene 1: never use it mid-sequence.** One-time preparation: `python provision\prepare_s2_eval.py --org https://forge-lam.crm.dynamics.com` (preview); add `--apply` only with shared-instance approval. Replaying a used chain requires the explicit narrow `--reset --apply` option, with the same approval. Deck evaluation visuals are labelled reference schematics, not fresh live-run evidence.
- **2.4 Software:** subscription term and uplift, license keys returned, renewal opportunity created at booking.
  - **Built (11/21):** opportunity 23463 (Software, 12 months, 5% uplift, Tier 2), quote 400129_v1, portal PO 4500098776 (ship-to is a fab code → "no physical shipment"). Booking → SAP sales order → SAP `LicenseKeys` → keys and order reference on 23463, and renewal opportunity **24567** created and linked (157,500 = +5%, closes 60 days before term end, contract starts the day after).
- **2.5 Quote revision:** a change inside the guardrails is auto re-approved. A change outside them re-engages only the affected approvers.
  - **Built (11/21):** quote command **Submit Revision** (non-primary versions) compares the version with the primary version of the same quote and submits the change to deal 70001's approval engine. The engine now uses guardrails: a role's approval stands while every input it watches is no worse than approved (discount ≤, margin ≥, value ≥, payment days ≤). A price increase is auto re-approved. *Payment Terms* = Net 90 (new option on the quote) re-engages only Treasury; on approval the deal carries the revised value and terms and the quote records the approver. Click paths for 2.1–2.5: [07-Demo-Runbook.md](./07-Demo-Runbook.md#act-ii--variants-in-the-same-flow-lightning-round-about-15-minutes).

### ACT III – Sell and activate service (Scenario 3)
**Scene 3.1: From Account 360 to service contract** (Account Manager, Services Finance, Legal, Contract Manager)
- Account 360 lists tools coming off warranty and tools with no coverage. Create a services opportunity linked to those tools. *(C)*
- Guided service configuration: standard features preselected, optional features added, co-terminus end date with proration. *(X)*
- Price waterfall from list to net, with margin guidance. Standard terms from **Icertis (S)**, and non-standard clauses flagged for Legal.
- Approvals in order: Services Finance → Business → Quote Approver (configurable sequence).
- On acceptance: Icertis contract assembly and e-sign, plus a service order and project in **S/4 (S)**. Activation on the **agreed start date** creates **Field Service agreements + entitlements**, visible in Field Service, Customer Service, MyLam, and Account 360. *(N/C)*
- **Deal desk agent** **[AI]** summarizes margin and risk, and proposes the approval path.
- **Built (11/21):** Account → tab *Service Coverage (Account 360)* → **Scan coverage** (`services.CoverageScan`: warranty, Active service/results-based contracts, spares-forecast contracts that are *not* coverage, renewal-due notice, tool Down/not installed) → **Create services opportunity** (refuses Down and not-installed tools; creates Deal 70003, CID 12350 linked to the tools, quote 400131_v1). Quote → **Configure Service** dialog (Fleet Match + priced optional features, agreed start, co-term, payment terms, extra discount, clauses) prices each tool per PM-month, co-terms to the latest Active contract end (2028-01-01), starts a tool the day after its current contract ends (no double coverage), applies a volume discount and writes the waterfall. It chains **Icertis `TermsCheck`** (clause and payment-term deviations → Legal / Treasury) and the **Deal Desk agent** (`dealdesk.Summarize`: margin vs floor, risks, proposed path, Agent Action). The services approval rules (Services Finance, Services BD Executive, Legal, Treasury) run on the Scene 1.4 engine, including guardrail re-approval after a change. **Accept & Send to Icertis** → **Icertis `ContractAssembly`** (e-sign) creates the Field Service agreement in Estimate → **SAP `CreateServiceOrder`** (S/4 contract, service order, customer project). Agreement → **Activate Contract** creates one entitlement per tool (Waiting until its agreed start) and marks the tools Covered. Click path: [07-Demo-Runbook.md](./07-Demo-Runbook.md#scene-31--from-account-360-to-service-contract-account-manager--services-finance--legal--treasury--contract-manager).
- **3.2 Results-based contract:** feature cost model and low / likely / high margin sensitivity.
  - **Built (11/21):** quote 400125_v1 (deal 70002, Customer 2, tools 45643/88743) → **Configure Service** opens in results mode (volume, rate per RF-min, optional features, low/high volume %). `services.CostModel` prices each feature from its product cost (PM consumables, PM labour, Dextro cobot, optional CM and non-consumable parts) with a low–high cost range, writes the feature table and Low / Most likely / High scenarios to the Price Waterfall, and rolls margin, margin low and margin high up to the deal. Lam approval rule *Results-based contract* (threshold = minimum low-case margin, default 10%): at or above it the deal is auto-approved; below it (or threshold 0) it routes Services Finance → Services BD Executive → Services Operations. Auto-approvals are recorded so a later change never re-uses them.
- **3.3 Spares forecast contract:** parts list from consumption history, forecast quantity = history × 1.2, price = current price × 0.95.
  - **Built (11/21):** quote 400124_v1 (CID 12345) → **Configure Service** opens in spares mode (history months, uplift %, contract discount %, consignment threshold). `services.SparesForecast` → **SAP `ConsumptionHistory`** (goods issues per part and tool) → supersession rolled into the successor (716-23455-020 → -021), non-spare parts flagged with their FRU, parts without a price sent to the pricing workflow. Writes one Spares Forecast Line per part (history, forecast, current/contract price, cost, consignment, ship-to, top tool), the contract price terms and the per-part waterfall: 1000 × $2,000 + 10 × $96,000 = 2.96M at 43.6%.
- **3.4 Renewal:** generated from contract data and tool health.
  - **Built (11/21):** Agreement **345345** → **Generate Renewal** (visible when Active and the renewal window is open) → `services.GenerateRenewal`: sizes the renewal from tool health / usage (45643 560k RF-min at 97.1% uptime, 88743 520k with ESC wear, so 1.08M, +8%), prices it from the customer price list plus a 3% escalator ($0.2575), and creates Deal / Renewal CID (linked to 345345, Price Range Min/Max = approval band $0.24–$0.28) / quote for the next term. The 3.2 cost model then prices it, followed by Icertis and the Deal Desk. New Lam rule *Renewal price outside band* (dimension Price Band → Services Finance): in band with low case ≥ 10% = auto-approved; at $0.22 (8.3% below the band) it routes. A second generate is refused.

### ACT IV – Keep the fab running: spares (Scenario 4)
**Scene 4.1: Email to order with no touch** **[AI moment]** (Spares Intake agent)
- Five inbound emails: PDF PO, Excel PO, lines in the email body, a part described without its number, and a "which part do I need?" question. Each becomes a **case** through Customer Service email intake + agent. *(N/X)*
- The sender is matched to customer and site, and the entitlement tier (basic or premium) is applied. The part is resolved, including supersession and alternates via **Teamcenter MCP (S)**. The technical question is answered **with a citation**.
- Order created in **S/4 (S)**. Acknowledgment and commit date are emailed, and status is mirrored in **MyLam**.
- Exceptions: duplicate email, machine-down priority, expired contract → default entitlement, incomplete request → the **Clarification agent** emails the buyer.
- **Built (11/21):** Lam Demo → Service → **Inbound Emails**. Select the spares emails, then **Run Spares Intake Agent** (or leave none selected to process every open spares email). `spares.Intake` runs one `ProcessEmail` per email. The agent reads the intent and parses lines from a PO table, plain text or an Excel attachment. It matches the sender to the contact, account and ship-to (dock partner number, or the tool's dock), and checks sender scope. It resolves the part: number, supersession (716-23455-020 → -021), or description plus tool configuration ("hot edge ring for PM 2 on 21345" → 716-23455-021). It applies the entitlement tier and dedupes by PO or signature. It then creates a **Case** (SP-4xxx, Spares Order type, urgency) and an **Order** with lines and commit dates, sends **SAP `CreateSparesOrder`** (81xxxxx SO, shipments per plant), and drafts an acknowledgment email for review. Ten fixture emails (EM-01..EM-10): 4 touchless orders (PO table, Excel with superseded part, part from description, machine-down split across plants 4100 + Livermore), 1 technical answer citing **KB-2005** (and noting 21345 has no RF upgrade yet), 1 duplicate linked to SP-4001, 1 held for sender scope (Customer 3 contact ordering for a Customer 1 dock), 1 **Clarification agent** question set, 1 order change (see 4.4–4.5), 1 missing price (see 4.2). Each step writes an Agent Action and an Integration Log.

**Scene 4.2: Missing price → typed exception → auto-resume**
- A price exception task (owner, priority, SLA) goes to the Lam pricing workflow (S). The price comes back and the case resumes **automatically**. Case history shows how long the exception was open.
- **Built (11/21):** EM-03 (716-23460-001 x10, no list price) → case SP-4003 *On hold* + task *"Missing price: 716-23460-001 x10"* (Missing Price type, owner role *Spares pricing analyst*, high priority, 4-hour SLA) → **Pricing `PriceRequest`** (PRW-xxxxx: cost-plus 40%, 900 → **1,500 USD**, valid 90 days) → the task is completed with the price, the line is priced, and the case resumes into SAP `CreateSparesOrder` and the acknowledgment with no touch.

**Scene 4.4–4.5: Change and supply**
- A change email links to the existing case. The agent assesses impact. A shortage is sent to **Servigistics/Kinaxis (S)**, and the revised commit date goes to the customer.
- **Built (11/21):** EM-10 (*"RE: Turbo pump order 8013896 - quantity change"*, 2 → 3) is linked to machine-down case **1235** and order **8013896**. The agent runs **Kinaxis `SupplyCheck`**: there is no free stock until 2026-12-09, so it proposes **Lateral Sourcing** from plant 2100 (Singapore) delivering 2026-11-25. The change is auto-approved under the machine-down policy. Line 10 goes to qty 3 with a new commit date, a shipment 8013896-10-X1 is added, the case commit date is updated, and a *"revised commit"* email is drafted to the buyer.

### ACT V – Install and service the tool (Scenario 5)
**Scene 5.1: Install the Scenario 1 tool** **[AI moment]**
- The confirmed shipment creates an install project with entitlement from the warranty. **AI micro-schedule** is built from the published install procedure: tasks, skills, parts, safety steps, quality checkpoints. The install lead reviews and releases it. *(X: Copilot Studio + Field Service)*
- Parent and child work orders are generated. A part shortage triggers re-sequencing and a spares request. A customer date change produces a coordinated shift on the **Schedule Board / RSO**.
- **Built (11/21):** WO **34536** → **Build Micro-Schedule**. The Field Service agent reads install procedure **KB-2001 v7** and creates 8 service tasks on 10-hour shifts from move-in (skills, headcount, parts, safety, QC, planned window, procedure step). **Kinaxis `SupplyCheck`** finds kit 716-98900-001 x6 short until 2027-01-15, so step 6 is pulled ahead of kitted step 4 (1 > 2 > 3 > 6 > 4 > 5 > 7 > 8, finish 2027-01-18). Status *AI Draft* → the install lead clicks **Release Schedule**: child WOs **34536-1/-2/-3** (phases), 18 shift bookings for Joseph Aurore + Matt Kolb, placeholders cancelled, and field parts case **FP-5101** → SAP `CreateSparesOrder`. On the WO **Overview** the same steps are **Build micro-schedule** and **Release schedule**. A move-in change to 2027-01-12 + **Build Micro-Schedule** (Overview: **Re-plan**) gives *Re-plan Proposed* with the moved tasks; a second **Release Schedule** (Overview: **Approve re-plan**) shifts the phase WOs and bookings, reusing the parts case.

**Scene 5.2: Alarm → covered break-fix** **[AI moment]**
- An **Equipment Intelligence** alarm arrives via Event Hub / IoT. A duplicate alarm still creates only one case. The coordinator accepts the case, then **AI proposes the work order** and the coordinator accepts it. *(N: Connected Field Service + X)*
- Scheduling: the best-ranked engineer is filtered out for **export-control** reasons and another for missing **site badge**. The cobot is booked with the engineer as one assignment. *(C/X: RSO constraints)*
- **Mobile (offline):** work package includes as-maintained BOM, history, procedures, and safety content. **Copilot troubleshooting** answers only from governed knowledge, with citations. The engineer escalates in Teams to a product support engineer with full context. Copilot drafts the shift pass-down.
- **Field parts request** (shared run with 4.3) enters the spares flow with machine-down urgency.
- **One debrief** updates the installed base (with the steward review exception), **ComplianceQuest (S)**, **S/4 finance (S)**, and PLM. The **Knowledge Drafting agent** creates candidates that it cannot publish.
- **Built (11/21):** Tool **21345** → **Simulate EI Alarm** sends two inbound EI `Alarm` logs 5 s apart. The first creates case **ALM-5001** (Machine Down, coverage at alarm time: contract 456743) and marks the tool Down; the duplicate is linked with no new case. Case → **Troubleshoot & Propose WO** (case **Story** tab: **Troubleshoot & propose work order**; the Story also carries **Accept & schedule** and **Debrief**): the Troubleshooter cites **KB-2002 v1** (replace turbo pump 853-55120-001) and the WO Generation agent proposes an Entitled WO with the cobot-lift safety step (32 kg part). WO → **Accept & Schedule**: Kenji Mori is excluded (export control EC-2), Ana Silva (no Fab 1 badge), Joseph Aurore is busy on the install → **Priya Nair + Dextro Cobot COBOT-01** in one slot, and a machine-down field parts case → SAP. WO → **Complete & Debrief**: bookings completed, **IB change review** for the data steward, **CQ `FailureRecord`**, **SAP `ServiceConfirmation`** (entitled, no invoice), a **knowledge draft** citing KB-2002 (cannot publish), a pass-down note, and the tool back Up. *Not built:* offline mobile, Copilot on mobile, Teams escalation.

**Scene 5.3 / 5.5: Paid work and warranty**
- Portal request with no contract → billable basis plus customer authorization before work starts. A scope change goes to approval.
- Premature failure → warranty claim validated on actuals (covered / partial / not covered). A non-conformance event goes to **ComplianceQuest (S)**.
- **Built (11/21) 5.3:** Portal case **SR-5301** (tool 12545, no contract) → **Troubleshoot & Propose WO** → **Billable** WO, estimate **3,600 USD** (6 h × 350 + 1,500 call-out) as the cost limit, authorisation email drafted to Lin Wu. **Accept & Schedule** (WO ribbon; the Story and Overview hide it until the PO exists) is held until **Record Customer PO**, which authorises and schedules Priya Nair. **Report Scope Change** (+4 h, ESC chuck P-10001) → 53,000 USD exceeds the limit → WO *In Review*, approval task to the Service Manager, re-authorisation draft; a new PO re-authorises, re-schedules at 10 h with the cobot and orders the chuck.
- **Built (11/21) 5.5:** Claim **WC-5501** → **Validate Claim** checks actuals (EI RF-hours, WO 34534 parts and bookings, entitlements): HER failed at 380/1,200 RF-hours → covered 8,500; quartz rings are PM consumables under ENT-345345-PMC → not claimable; 4 of 8 h labor covered (1,400) → **Partially Covered, credit 9,900 USD**. **ComplianceQuest `CreateNCR`** opens an NCR (decon, return to factory) and an EHS near-miss event.

**Required live extras:** real **offline** disconnect, then sync with no duplicates, plus a stale-content conflict. **Field change:** a product change notice finds affected tools in the installed base, and bulk work orders are created and tracked to closure.

---

## 6. AI capability checklist (each must be demonstrated, per POC §4.1)

| Scenario | Agent / capability | D365 implementation |
|---|---|---|
| S1 | PO intake & validation (10-PO batch) | Copilot Studio agent + AI Builder document processing + Dataverse |
| S1 | Customer spec suggested answers | Copilot Studio over the approved response library (Dataverse) |
| S2 | Per §6.4 (booking intake for variants) | Reuse the PO intake agent |
| S3 | Deal desk agent | Copilot Studio + Sales deal summary |
| S4 | Intake, clarification, resolution agents | Customer Service email intake, Copilot Studio agents, Copilot in CS |
| S5 | Micro-schedule, WO from alarm, cited troubleshooting, KB drafting | Copilot in Field Service + Copilot Studio + Contentful/Escalation Solver via MCP |
| All | Knowledge in the flow, with citations and access control | D365 Knowledge + Contentful (MCP), access by customer, site, and export control |
