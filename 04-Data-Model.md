# Lam Research DT R2 ? Dataverse Data Model (v0.3)

## v0.3 changes (aligned to Lam POC attribute workbook; full mapping in `06-Lam-Attribute-Mapping.md`)

**Tables**
- No new custom tables; there are still 12 `lam_` tables.
- New OOB tables are extended:
  - `contact`: Lam contact ID
  - `opportunityproduct`: toolsets
  - `productpricelevel`: approval band, contract price
  - `email`: spares classification
  - `entitlement`
  - `bookableresource`: engineers and service assets (cobot, EI)

**Opportunity**
- All variants are opportunity rows, keyed on `lam_oppid`:
  - Strategic (90001)
  - FID/CID transactions (23456 / 12345)
  - Deal (70001, which carries proposal PR-7001)
  - Planning placeholder
  - VPA (VPA-5001)
  - Reliant, Upgrade, Evaluation and Software opportunities
- Links:
  - `lam_parentopportunity` points to the strategic opportunity.
  - `lam_deal` points to the deal record.
  - `lam_renewalopportunity` links a renewal.
- New columns:
  - `lam_stage`: Lam's eight stages, held as data.
  - `lam_opportunitytype`
  - Deal approval fields
  - Evaluation, Reliant, Upgrade and Software fields
- Uses OOB `msdyn_forecastcategory`, `closeprobability` and `estimatedvalue`.
- `lam_txnstage` is deprecated.

**Account**
- Account has these new columns:
  - `lam_customertier` (T1/T2/T3)
  - Customer booking rules: `paymenttermscode`, `lam_incoterms`, `lam_warrantyterms`, `lam_docsrequired`, `lam_bookingruleseffective`
- Region maps to `territoryid` and currency to `transactioncurrencyid`.

**Sites and partners**
- Sold-to, bill-to and ship-to records are `msdyn_functionallocation` rows that are children of the fab.
- They use these new columns: `lam_partnerid`, `lam_partnerfunction`, `lam_servingplant`.

**Quotes**
- One quote per version, keyed on `lam_quoteversionid` (for example `400123_v3`).
- `quotenumber` and `revisionnumber` are OOB.
- Services quote lines carry the features, service level, commercial model and toolset columns.

**Assets, agreements and work orders**
- Customer asset: `lam_equipmentid`.
- Agreement: `lam_contractnumber`.
- Work order: `msdyn_name` holds the Lam WO / service order number.

**Choice lists**
- Choice lists now use Lam's vocabulary.
- Existing columns with changed lists must be dropped and recreated; see the README / final notes.

**Alternate keys added:**
- `account.lam_mdmid`
- `contact.lam_contactid`
- `lead.lam_mdmrequestid`
- `msdyn_functionallocation.lam_partnerid`
- `opportunity.lam_oppid`
- `quote.lam_quoteversionid`
- `salesorder.lam_sapsoid`
- `incident.lam_caseid`
- `msdyn_customerasset.lam_equipmentid`
- `msdyn_agreement.lam_contractnumber`
- `msdyn_workorder.msdyn_name`
- `bookableresource.lam_resourcekey`
- `lam_booking.lam_name`
- `lam_slotrequest.lam_name`
- `lam_shipment.lam_name`

**Seed data**
- Seed data uses the workbook's IDs: Customer 1/2/3, Fab 1, Fab 10 and Fab 12A, Kiyo GX, Flex HX, Vantex DX and Akara BX, and the equipment, contract, quote, SO, case and WO numbers.
- The POC exception cases are kept and re-skinned to Lam IDs.
- The loader also loads quotes, orders, cases, entitlements, resources and work orders.

Principles
- **Out-of-the-box first.** Use standard D365 Sales, Customer Service and Field Service tables (no ISV CPQ: configuration and pricing are native D365 Sales). Create a custom `lam_` table **only** when D365 has no equivalent. Where an OOB table fits, add `lam_` columns to it rather than creating a new table.
- **Use platform features instead of tables:**
  - Stage gates are **Business Process Flow** stages.
  - Approvals run on **Power Automate Approvals**, driven by `lam_approvalrule`.
  - Shift pass-downs are **Notes** on the Work Order timeline.
- **Systems of record keep their keys.** Mirrored records store the external ID (`lam_mdmid`, `lam_sapsoid`, `lam_icertisid`, `lam_kinaxisref`) and link to `lam_integrationlog` through a correlation ID.
- **Publisher and solutions:** publisher prefix **`lam_`**. Solutions are `LamCore` (schema), `LamSales`, `LamService`, `LamFieldService`, `LamIntegration` and `LamAgents`.

## 1. Entity map

```mermaid
erDiagram
  LEAD ||--o| ACCOUNT : "customer request -> MDM account"
  ACCOUNT ||--o{ MSDYN_FUNCTIONALLOCATION : "fabs (lam_account)"
  ACCOUNT ||--o{ OPPORTUNITY : "strategic opp (lam_opptype=Strategic)"
  OPPORTUNITY ||--o{ OPPORTUNITY : "lam_parentopportunity: strategic -> deal -> transaction"
  OPPORTUNITY ||--o{ QUOTE : "quote versions"
  QUOTE ||--o{ QUOTEDETAIL : lines
  QUOTE ||--o| LAM_SLOTREQUEST : "slot (Kinaxis)"
  QUOTE ||--o{ LAM_BOOKING : "PO / booking"
  LAM_BOOKING ||--o| SALESORDER : "SAP SO mirror"
  PRODUCT ||--o{ QUOTEDETAIL : "tool / part / service feature"
  SALESORDER ||--o{ MSDYN_CUSTOMERASSET : "shipped tool"
  MSDYN_AGREEMENT ||--o{ ENTITLEMENT : "terms -> entitlements"
  INCIDENT ||--o{ SALESORDER : "spares order"
  SALESORDER ||--o{ SALESORDERDETAIL : "spares lines"
  INCIDENT ||--o{ TASK : "typed exceptions"
  INCIDENT ||--o{ LAM_SHIPMENT : shipments
  INCIDENT ||--o{ MSDYN_WORKORDER : "case -> WO"
  MSDYN_WORKORDER ||--o{ MSDYN_WORKORDERSERVICETASK : "micro-tasks"
  MSDYN_WORKORDER ||--o{ LAM_WARRANTYCLAIM : claims
  MSDYN_WORKORDER ||--o{ ANNOTATION : "pass-downs"
  MSDYN_WORKORDER ||--o{ KNOWLEDGEARTICLE : "draft knowledge"
  LAM_FIELDCHANGE ||--o{ MSDYN_WORKORDER : "FC work orders"
```

## 2. Requirement ? table mapping

| Lam concept | D365 table | Type | Lam additions |
|---|---|---|---|
| Customer request (MDM onboarding) | `lead` | OOB | aliases, `lam_requeststatus`, current approver, duplicate-of account, MDM request ID |
| Customer | `account` | OOB | `lam_mdmid`, SAP sold-to, customer status, tier, credit status. Created only from MDM. |
| Fab / site | `msdyn_functionallocation` | OOB (FS) | account, `lam_code`, node, region, badge required, export class |
| Authorized buyer | `contact` | OOB | role, link to fabs |
| Strategic opportunity / deal (VPA) / transaction | `opportunity` | OOB | `lam_opptype`, `lam_parentopportunity`, fab, volumes, deal guardrails, margin and discount range, term, cost snapshot, transaction type, covered tool opp, installed asset |
| Stage gates | Business Process Flow | Platform | No table. Gate rules live in the BPF and flows. |
| Approval routing | `lam_approvalrule` + Power Automate Approvals | Custom config + platform | Re-approve only the affected approvers. |
| Proposal / quote versions | `quote` / `quotedetail` + product properties (`dynamicproperty`) | OOB | version type, primary flag, slot request; target, offered and final price, price method, covered line |
| Non-standard request | `incident` (case type = Non-Standard Request) | OOB | opportunity and quote line lookups |
| Spec response library | `lam_specresponse` | **Custom** | No OOB equivalent. |
| Manufacturing slot | `lam_slotrequest` | **Custom** | Kinaxis slot. Not a resource booking. |
| PO booking | `lam_booking` | **Custom** | PO intake and validation state before the SAP sales order. |
| Tools, parts, service features | `product` | OOB | `lam_producttype`, superseded by, alternates, spare eligible, plants, unit cost, service-feature cost model |
| Spares forecast | `lam_sparesforecastline` | **Custom** | History and forecast qty per part for each contract quote. |
| Service contract | `msdyn_agreement` + `entitlement` | OOB | contract type, agreed start, Icertis and S/4 IDs, renewal window |
| Spares request | `incident` | OOB | case type, urgency, SAP SO, commit date. FS adds functional location and asset. |
| Spares lines | `salesorder` / `salesorderdetail` | OOB | case, ship-to fab; price source, entitlement result, restriction, line status |
| Exception tasks | `task` | OOB | exception type, urgency, resolution. Due date = scheduled end. |
| Shipment / partial delivery | `lam_shipment` | **Custom** | No OOB sales shipment table. |
| Installed base | `msdyn_customerasset` | OOB (FS) | serial, as-shipped/as-maintained BOM, software version, warranty end, export class |
| IB change review | `lam_ibchangereview` | **Custom** | Steward review of proposed IB changes. |
| Install micro-schedule | `msdyn_workorder` + `msdyn_workorderservicetask` | OOB (FS) | WO: procedure, schedule status, released by. Task: skills, headcount, parts, safety, QC, changed by reviewer |
| Shift pass-down | `annotation` (Note) | OOB | AI draft confirmed by the engineer. |
| Warranty claim | `lam_warrantyclaim` | **Custom** | No current OOB claims table. |
| Field change (PCN) | `lam_fieldchange` | **Custom** | Campaign header that drives the work orders. |
| Knowledge candidate | `knowledgearticle` (Draft) | OOB | source, citations, validator, source case/WO. **Agents never publish.** |
| Engineers / cobot | `bookableresource` + characteristics | OOB | skills, `ExportControl-*`, `Badge-<fab>` |
| Customer status rules | `lam_customerstatusrule` | **Custom config** | Status ? allowed transactions. |
| Agent audit | `lam_agentaction` | **Custom** | Required by the POC rules. |
| Integration log | `lam_integrationlog` | **Custom** | Request, response, retry for every simulated call. |

**Custom tables: 12.** This is down from 28 in v0.1. Retired tables are removed with `provision/cleanup_retired_tables.py`.

## 3. Security model
- Business units by region. Access teams per account. Column security for cost and margin.
- `lam_exportcontrolclass` on fab, asset, and knowledge; matching characteristic on the engineer.
- **Customer C** exists only to show that a Customer A buyer or engineer cannot see C's records (portal and app).

## 4. Seed data
See [data/](./data/). Synthetic data modelled on the POC Scenarios document. Replace it with Lam's data pack when it arrives.
