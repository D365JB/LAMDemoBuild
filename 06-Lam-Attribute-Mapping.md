# Lam POC Attribute Workbook → D365 Mapping (v1.0)

Source: Lam POC attribute workbook, tabs Scenario 1.c – 5.c. Target: schema in `provision/provision_schema.py` (data model v0.3).
Native D365 Sales CPQ only (no Experlogix). Business keys only, no GUIDs.

**Status legend:** **OOB** = out-of-box column · **New** = lam_ column added in v0.3 · **Exist** = lam_ column from v0.2 · **NM** = not modeled (reason given) · **Proc** = handled by a process or another system, not a column.

Objects repeat across tabs, so each table below covers an object once. The **Sc** column lists the scenarios that use it.

## 1. Opportunity family (table `opportunity`, variant in `lam_opptype`)

| Object / type (Sc) | Lam attribute | D365 column | Status |
|---|---|---|---|
| Strategic opp (1,2) | Strategic opp ID 90001 | opportunity.lam_oppid (alt key) | New |
| | Account / Customer | customerid, parentaccountid → account | OOB |
| | Fab | lam_functionallocation → msdyn_functionallocation | Exist |
| | Technology node / Application | lam_node / lam_application | Exist / New |
| | Opportunity type (tools…upgrade) | lam_opportunitytype (choice) | New |
| | Stage (Research…Ramp) | lam_stage (choice). The OOB BPF stage is not used because Lam's stages are business data. | New |
| | Gate status / missing info | lam_gatestatus | New |
| | Owner | ownerid (demo: Owner in description) | OOB |
| | Expected value | estimatedvalue | OOB |
| | Link to transactional opps | child opps' lam_parentopportunity | Exist |
| | Deal ID | lam_deal → deal opportunity | New |
| | Agreement volume committed/booked/remaining | lam_committedvolume / lam_bookedvolume / lam_remainingvolume | Exist / Exist / New |
| | Booked value | lam_bookedvalue | Exist |
| Tools transactional FID (1,2) | Opportunity ID (FID 23456) | lam_oppid | New |
| | Strategic opportunity | lam_parentopportunity | Exist |
| | Ship-to | lam_shipto → functional location | New |
| | Toolset n: equipment type, equipment IDs, configuration, application | opportunityproduct (productid, lam_toolset, lam_equipmentids, lam_toolconfiguration, lam_application) | OOB + New |
| | Stage | lam_stage | New |
| | Forecast category | msdyn_forecastcategory (Commit→Committed, Upside→Best case, Forecast→Pipeline) | OOB |
| | Probability | closeprobability | OOB |
| | Customer requested / committed ship date | lam_customerrequesteddate / lam_committedshipdate | New |
| | Buyer | parentcontactid → contact | OOB |
| | Quote number | quote.opportunityid (reverse link) | OOB |
| | Contract reference / start / months | lam_contractref / lam_contractstart / lam_contractmonths | New |
| | Slot request | lam_slotrequest.lam_opportunity (reverse link) | Exist |
| | Sales order number | salesorder.opportunityid (reverse link) | OOB |
| Services transactional CID (1,3) | New or renewal / existing contract no. | lam_newrenewal / lam_existingagreement → msdyn_agreement | New |
| | Service product type / service product | lam_serviceproduct → product (type held on product.lam_serviceproducttype) | New |
| | Contract type, region (services deal) | lam_contracttype / lam_region | New |
| Planning placeholder (1) | Tool model & qty / period / forecast category | opportunityproduct / lam_forecastperiod / msdyn_forecastcategory | OOB + New |
| Reliant (2) | Original app/node/fab; new app/node/fab; tool type; BU; target config | lam_originalappnodefab; lam_node + lam_application + lam_functionallocation; line product; lam_productbu; lam_targetconfiguration | New |
| | Refurbished or used | lam_refurbished (choice) | New |
| Upgrade (2) | Installed tool (equipment ID) | lam_installedasset → msdyn_customerasset | Exist |
| | Upgrade kit | opportunityproduct (product type Upgrade Kit) | OOB |
| | With/without configuration; onsite/offsite | lam_withconfiguration / lam_upgradelocation | New |
| Evaluation (2) | Terms, acceptance window end, extension end | lam_evaluationterms / lam_acceptancewindowend / lam_extensionend | New |
| | Slotting / shipping approval; acceptance result; outcome | lam_slottingapproval / lam_shippingapproval / lam_acceptanceresult / lam_evaloutcome | New |
| | Buy-out PO / return reference | lam_buyoutpo / lam_returnref | New |
| Software (2) | Software product | opportunityproduct (product type Software) | OOB |
| | Subscription term, discount tier, renewal uplift | lam_subscriptionmonths / lam_discounttier / lam_renewaluplift | New |
| | Order reference 880145 / license keys / renewal opp 24567 | lam_orderreference / lam_licensekeys / lam_renewalopportunity | New |
| VPA (1) | Product/configuration | opportunityproduct | OOB |
| | Committed / booked / remaining volume | lam_committedvolume / lam_bookedvolume / lam_remainingvolume | Exist / Exist / New |
| | Price range / discount range / margin target | lam_pricemin+max / lam_discountmin+max / lam_margintarget | New / Exist |
| | Term start / end | lam_termstart / lam_termend | Exist |

## 2. Deal, approval, proposal (1,2,3) — deal = `opportunity` with lam_opptype=Deal, lam_oppid 70001

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Deal | Deal ID | opportunity.lam_oppid | New |
| | Name / customer / strategic opps | name / customerid / lam_parentopportunity | OOB / Exist |
| | Deal type (4 values) | lam_dealtype | Exist, **options changed** |
| | Member opps (FID/CID) | member opps' lam_deal | New |
| | Approved deal value / scope / margin | lam_approveddealvalue / lam_approvedscope / lam_margin | New |
| | Payment terms / approval route / status | lam_paymentterms / lam_approvalroute / lam_dealstatus | New / New / Exist |
| Approval step | Step, approvers, decision, date, reason | Power Automate Approvals (approval history) + lam_approvalrule matrix | Proc |
| Cost review | Cost at deal analysis / at approval / difference | lam_costsnapshot / lam_costatapproval / lam_costdifference | Exist / New / New |
| Services deal (3) | Contract type / region | lam_contracttype / lam_region | New |
| Customer proposal (1,3) | Proposal ID PR-7001, round, quotes, released date | on deal: lam_proposalid / lam_proposalround / lam_proposalquotes / lam_proposalreleased. Only the latest round is kept; earlier rounds are in the timeline. | New |

## 3. Account, sites, contacts, new customer request (all)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Customer account | Customer ID 100245 | account.lam_mdmid (alt key), accountnumber | Exist / OOB |
| | Legal name | name | OOB |
| | Global parent | parentaccountid | OOB |
| | Status | lam_customerstatus | Exist |
| | Tier T1/T2/T3 | lam_customertier | New |
| | Service tier basic/premium | lam_tier | Exist |
| | Region | territoryid | OOB |
| | Currency | transactioncurrencyid (TWD) | OOB |
| | Credit status | lam_creditstatus | Exist, **options changed** |
| | Account owner and team | ownerid + access team | OOB |
| Site and ship-to | Partner ID (300145, 290, 489) | msdyn_functionallocation.lam_partnerid (alt key) | New |
| | Function sold/bill/ship-to | lam_partnerfunction | New |
| | Site/fab | msdyn_parentfunctionallocation → fab FL | OOB |
| | Address / country | msdyn_address1, msdyn_city, msdyn_postalcode, msdyn_country | OOB |
| | Customer fab code F1-DOCK2 | lam_code (alt key) | Exist |
| | Serving plant 4100 | lam_servingplant | New |
| Contact | Contact ID | contact.lam_contactid (alt key) | New |
| | Role / name / email | jobtitle / firstname+lastname+salutation / emailaddress1 | OOB |
| | Language / authorized sites | lam_language / lam_authorizedsites | New |
| New customer request (1) | Request ID | lead.lam_mdmrequestid (alt key) | New |
| | Requested name / country | companyname / address1_country | OOB |
| | Requested by / date | lam_requestedby / lam_requesteddate | New |
| | Duplicate / sanctions result | lam_duplicatecheckresult / lam_sanctionsresult | New |
| | Current approver / status | lam_currentapprover / lam_requeststatus | Exist |
| | Resulting customer ID | parentaccountid → account (the account holds 100245) | OOB |
| Customer booking rule (1,2) | Payment terms | account.paymenttermscode | OOB |
| | Incoterms / warranty / documents | lam_incoterms / lam_warrantyterms / lam_docsrequired | New |
| | Effective from | lam_bookingruleseffective | New |

## 4. Quotes and price (1,2,3,4)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Tools quote | Quote number 400123 / version 3 | quotenumber / revisionnumber; lam_quoteversionid "400123_v3" (alt key) | OOB / New |
| | Version type configured/customer/accepted | lam_versiontype | Exist, **label changed** |
| | Primary version | lam_isprimary | Exist |
| | Transactional opp | opportunityid | OOB |
| | Configuration | lam_configuration | New |
| | Status | statecode/statuscode (Draft/Active/Won) | OOB |
| | Approved by & date / released date / changes | lam_approvedby / lam_approveddate / lam_releaseddate / lam_changesfromprevious | New |
| Quote line | Line number / item / list price | lineitemnumber / productid / product price list | OOB |
| | Covered tool | lam_coveredtool | New |
| | Target price and source | lam_targetprice / lam_targetpricesource | Exist / New |
| | Offered price per round | lam_pricerounds (text); lam_offeredprice holds the latest round | New / Exist |
| | Final price / discount | lam_finalprice (+ priceperunit) / lam_discountpct | Exist / New |
| | Override approver and reason | lam_overrideapprover / lam_pricereason | New / Exist |
| | Credits | lam_creditamount / lam_credittype | New |
| Services quote | Contract no. | quote.lam_agreement → msdyn_agreement | New |
| | Service product type / product | line productid (product.lam_serviceproducttype) | OOB |
| | Standard / optional features, service level, commercial model | quotedetail.lam_standardfeatures / lam_optionalfeatures / lam_servicelevel / lam_commercialmodel | New |
| | Toolsets (type, IDs, config, application) | quotedetail.lam_toolset / lam_equipmentids / lam_toolconfiguration / lam_application | New |
| | Contract start / months / end | effectivefrom / lam_contractmonths / effectiveto | OOB / New / OOB |
| | Contract price (part list) | lam_sparesforecastline rows + quotedetail.lam_contractpriceterms | Exist / New |
| Non-standard request (1) | Request ID NSR-3101 | incident.lam_caseid, lam_casetype=Non-Standard Request | New |
| | Transactional opp / quote line | lam_opportunity / lam_quotedetail | Exist |
| | Raised by and date / approver / approved price / status | description + createdon / lam_approver / lam_approvedprice / lam_approvalstatus | New |
| Customer price list (3,4) | List / customer-specific / contract price | productpricelevel.amount (per-customer price list) / lam_contractprice | OOB / New |
| | Effective from / expiry | pricelevel.begindate / enddate | OOB |
| | Approval band | productpricelevel.lam_approvalband | New |
| Price request (3,4) | Request ID, part, customer, decision, approved price, expiry | task with lam_exceptiontype=Price Request: regarding, lam_approval, lam_approvedprice, lam_priceexpiry | New |
| Product configuration (1,2) | Tool model / options & qty / option prices | product (Tool Configuration) lam_toolmodel; options in product bundle (productassociation) | New / OOB |
| | Rules / material number | lam_configrules / lam_materialnumber | New |
| Upgrade kit (2) | Compatible configs / kit procedure | lam_compatibleconfigs / lam_kitprocedure | New |
| Service SKU (1,3) | Offer, tier, std/optional, model, unit & duration, list price | product name, lam_servicelevel, lam_featurekind, lam_commercialmodel, lam_unitduration, price list | New / OOB |
| | Applicable tools / bundle rules / entitlement terms / standard terms | lam_applicabletools / lam_bundlerules / lam_entitlementterms / lam_standardterms | New |

## 5. Orders, booking, shipments (1,2,3,4)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Slot request CTL-610045 | ID / opp / source quote v1 | lam_slotrequest.lam_name (alt key) / lam_opportunity / lam_quote | Exist |
| | Requested / committed date / build location / status / approved date | lam_requesteddate / lam_committedshipdate / lam_buildlocation / lam_slotstatus (+Approved) / lam_approveddate | Exist / New |
| Tool SO 1020045678 | SO number | salesorder.ordernumber + lam_sapsoid (alt key) | OOB / Exist |
| | Order type / opp / accepted quote | lam_ordertype / opportunityid / quoteid | Exist / OOB |
| | Created / status / terms applied / released | createdon / lam_orderstatus / lam_bookedtermsapplied / lam_releaseddate | OOB / New |
| Service order & project | Tool ID / contract / service order no. / WO status | msdyn_workorder (SO-23456): msdyn_customerasset / msdyn_agreement / lam_serviceorderno / msdyn_systemstatus | OOB / New |
| Booking 23456-01 | PO / unit / PO amount / exchange rate | lam_booking.lam_ponumber / lam_bookingunit / lam_poamount / exchangerate | Exist / OOB |
| | Credits / usage / booked / status / approver / date | lam_grantedcredits / lam_creditusage / lam_bookedvalue / lam_bookingstatus / lam_approver / lam_bookeddate | Exist / New |
| Booking issue | Type / unit / detected by / owner / due / resolution / status | task: lam_exceptiontype / regarding booking / lam_detectedby / ownerid / scheduledend / lam_resolution / statecode | Exist / OOB |
| Spares order (4) | Order type standard/blanket | salesorder.lam_ordertype | Exist |
| | Case 1234 / sold-to 290 / ship-to 489 / buyer 201 | lam_case / customerid + sold-to FL / lam_shipto / lam_buyer | Exist / New |
| | Channel / priority | lam_channel / lam_urgency | New |
| | Part / qty / price | salesorderdetail productid / quantity / priceperunit | OOB |
| | Covering contract / entitlement applied | lam_agreement / lam_entitlementresult | New / Exist |
| | Requested / commit / line status | requestdeliveryby / lam_commitdate / lam_linestatus | OOB / Exist / New |
| | Payment terms / Incoterms | paymenttermscode / lam_incoterms | OOB / New |
| Shipment 778700 | No. / order / from / carrier / tracking / dates / status | lam_shipment.* (lam_shipmentstatus +In Transit) | Exist |
| Order change | Type / order / line 10 / impact / fees / approval / status | task: lam_changetype / regarding / lam_orderline / lam_impact / lam_fees / lam_approval / statecode | Exist / New |
| Blanket order 9909 | Blanket PO / part / qty / validity / releases | salesorder(lam_ordertype=Blanket) lam_customerpo / lines / lam_validityend; releases link via lam_blanketorder | New |
| Spares email (4) | Sender / received / subject / thread / attachment | email OOB (from, createdon, subject, conversation, attachment) | OOB |
| | Request type / sites mentioned / expected classification | email.lam_requesttype / lam_sitesmentioned / lam_expectedclassification | New |

## 6. Install base, contracts, entitlements (all)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Installed tool | Equipment ID 21345 | msdyn_customerasset.lam_equipmentid (alt key) | New |
| | Serial KGX-21-0457 | lam_serial (alt key) | Exist |
| | Customer / ship-to / tool model | msdyn_account / msdyn_functionallocation / msdyn_product | OOB |
| | Config shipped/maintained / BOM / upgrades | lam_configasshipped / lam_configasmaintained / lam_asmaintainedbom / lam_installedupgrades | New / Exist / New |
| | Install date / warranty end / status up-down | lam_installdate / lam_warrantyend / lam_toolstatus | New / Exist / New |
| | Coverage/contract / original FID 19876 | lam_agreement / lam_originalfid | New |
| | Service / pass-down history | work order + case timeline | OOB |
| Service contract | Contract no. 345345 | msdyn_agreement.lam_contractnumber (alt key), msdyn_name | New |
| | Customer / type / covered tools / model | msdyn_serviceaccount / lam_contracttype / lam_coveredtools + asset.lam_agreement / lam_commercialmodel | OOB / Exist / New |
| | Payment terms / clauses+legal review | lam_paymentterms / lam_nonstandardclauses + lam_legalreview | New |
| | Start / end / status / renewal / sign-off | lam_agreedstart + msdyn_startdate / msdyn_enddate / msdyn_systemstatus / lam_renewalwindowstart / lam_signoffrequired | Exist / OOB / New |
| Entitlement | ID / type / tool / coverage / SL / incl. labor & parts | entitlement.name / lam_entitlementtype / lam_asset / description / lam_servicelevel / lam_includedlaborparts | OOB / New |
| | Start / end / source quote line | startdate / enddate / lam_sourcequoteline | OOB / New |
| Results-based feature (3) | Feature / std-opt / unit cost / price / qty-yr / cost L-M-H / value model | product (Service Feature): lam_featurekind / lam_unitcost / price list / lam_qtyperyear / lam_unitcostlow+high / lam_valuemodel | Exist |
| | Revenue per year / margin | calculated in the quote | NM: derived value |
| Spares forecast line (3) | Part / fab & ship-to / tool / history / forecast / price / cost / contract price | lam_sparesforecastline.* | Exist |
| Consumption & tool health (3) | Tool / period / consumption / health | Fabric / EI telemetry, not stored in Dataverse | NM: analytical data |

## 7. Parts, stock, quality, knowledge (3,4,5)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Part | Part number / description | product.productnumber / name | OOB |
| | Lifecycle / superseded / alternates / spare / FRU | lam_lifecyclestatus / lam_supersededby / lam_alternates / lam_spareeligible / lam_fru | New / Exist / Exist / Exist / New |
| | Extended to plant / last order / cancellable / trade restr. / lead time / cost | lam_plants / lam_lastorderdate / lam_cancellable / lam_traderestriction / lam_leadtimedays / lam_unitcost | Exist / New |
| Lifecycle notice (4) | Notice ID / parts / effective / disposition | lam_fieldchange (lam_noticetype=Lifecycle Notice) lam_affectedparts / lam_effectivedate / lam_disposition | Exist / New |
| Stock (4) | Location / qty available | msdyn_productinventory (warehouse) | OOB (not seeded) |
| Supply request (4) | ID / part / qty / need / commit / status | task lam_exceptiontype=Supply Request: lam_needdate / lam_supplycommitdate | New |
| Expedite (4) | Option / revised date / cost | task: lam_expediteoption / lam_reviseddate / lam_expeditecost | New |
| Quality event (4,5) | Part / serial / failure / WO / blocking rule / status | ComplianceQuest is the system of record → lam_integrationlog; block flag in product.lam_qualityblock | NM table (Proc) / New |
| Knowledge article | Article ID / type / title / product / config / version / status / access | knowledgearticle.lam_articleid (alt key) / lam_articletype / title / lam_product / lam_applicableconfig / OOB versioning / statecode / lam_accessrestriction + lam_exportcontrolclass + lam_restrictedaccount | New / OOB |

## 8. Cases and work orders (4,5)

| Object | Lam attribute | D365 column | Status |
|---|---|---|---|
| Case | Case ID 1234 | incident.lam_caseid (alt key) + ticketnumber | New / OOB |
| | Type / customer / contact / channel | lam_casetype / customerid / primarycontactid / caseorigincode | Exist / OOB |
| | Thread / intent / urgency / duplicate | email conversation / lam_intent / lam_urgency / lam_duplicateof | OOB / New / Exist / New |
| | Status / priority / owner / opened / closed / resolution | statuscode / prioritycode (+lam_urgency) / ownerid / createdon / incidentresolution | OOB |
| | Linked orders / WOs / entitlement / equipment ID | salesorder.lam_case / msdyn_workorder.msdyn_servicerequest / entitlementid / msdyn_customerasset | OOB / Exist |
| Spares exception (4) | Reason / raised on / owner / SLA / resolution / status | task lam_exceptiontype + lam_reasoncode / regarding / ownerid / lam_urgency / lam_resolution / statecode | Exist |
| Work order | WO ID / type (PM, Predictive, Install, Corrective) | msdyn_name (alt key) / msdyn_workordertype | OOB |
| | Case / equipment / customer / fab | msdyn_servicerequest / msdyn_customerasset / msdyn_serviceaccount / msdyn_functionallocation | OOB |
| | Contract / entitlement / service level | msdyn_agreement / lam_entitlement / lam_servicelevel | OOB / New |
| | Primary / secondary engineer, labor hours, travel | bookableresourcebooking (resource, duration, msdyn_actualtravelduration) | OOB |
| | Start date / status | msdyn_timefrompromised / msdyn_systemstatus + lam_lamstatus | OOB / New |
| | Parts ordered | msdyn_workorderproduct | OOB |
| | Other expenses / billable vs entitled | lam_otherexpenses / lam_billingbasis | New / Exist, **label changed** |
| | Debrief / service report / sign-off | msdyn_workordersummary / Field Service report / lam_customersignoff | OOB / New |
| Install (5) | Committed ship / move-in / target / procedure / shortages | lam_committedshipdate / lam_moveindate / msdyn_datewindowend / lam_procedureref / lam_partshortages | New / New / OOB / Exist / New |
| | Parent and child WOs | msdyn_parentworkorder | OOB |
| | Tasks: parts, headcount, skills, safety, QC | msdyn_workorderservicetask lam_parts / lam_headcount / lam_skills / lam_safety / lam_qccheckpoint | Exist |
| | As-shipped BOM | msdyn_customerasset.lam_asshippedbom | Exist |
| Corrective (5) | Alarm / symptom / pass-down / escalation / service assets | incident lam_alarmid+code+time / title / WO timeline note / lam_escalation / lam_serviceassets | New / OOB / OOB / Exist / New |
| Warranty claim (5) | Claim ID / parts / failure / labor / decision / owner / status | lam_warrantyclaim.* (+lam_cqncrid) | Exist |
| Field change (5) | PCN / tools / timing / status | lam_fieldchange.* | Exist |
| Exchange return (5) | Part & serial / status / return ref | msdyn_rma / msdyn_rmaproduct | OOB (not seeded) |
| Engineer (5) | Engineer ID / skills / certs / badging / export-control | bookableresource.lam_resourcekey (alt key) + characteristics (skills, certs, Badge-*, ExportControl-*) | New / OOB |
| | Location / availability | lam_location + timezone / work hours calendar | New / OOB |
| Service asset (5) | Asset ID / type / location / availability (cobot, EI) | bookableresource (lam_resourcerole=Service Asset, lam_assettype) | New |

## 9. Pick lists (Lam bracketed values → choice columns)

| Lam list | D365 column | Options (in order) |
|---|---|---|
| Opportunity type | opportunity.lam_opportunitytype | Tools, Services, Tools and Services, Reliant, Upgrade |
| Stage | opportunity.lam_stage | Research, Sizing, Resourcing, Qualification, DTOR, PTOR, Commercial / Negotiate, Ramp |
| Forecast category | msdyn_forecastcategory (OOB) | Forecast→Pipeline, Upside→Best case, Commit/Committed→Committed |
| Deal type | opportunity.lam_dealtype | Single Product Group, Across Product Groups, Services Only, Refurbished and Upgrades Only |
| Order type (tool) | opportunity.lam_transactiontype / salesorder.lam_ordertype | Tools, Services, Reliant, Upgrade, Evaluation, Software / System, Upgrade, Evaluation, Software, Standard, Blanket, Blanket Release |
| Quote version type | quote.lam_versiontype | Configured, Customer, Accepted |
| Tier | account.lam_customertier | T1, T2, T3 |
| Service tier | account.lam_tier | Basic, Premium |
| Credit status | account.lam_creditstatus | Clear, On Hold |
| Partner function | msdyn_functionallocation.lam_partnerfunction | Sold-to, Bill-to, Ship-to, Site |
| Service product type | product.lam_serviceproducttype | Forecast Contracts, Enablement Contracts, Results-Based Contracts, Standard Service, Software |
| Commercial model | product/quotedetail/agreement.lam_commercialmodel | Transactional Spares Pricing, Variable Pricing, Fixed Price, Results-Based |
| Contract type | msdyn_agreement.lam_contracttype | Service, Results-Based, Spares Forecast, Warranty, Software, Default |
| Entitlement type | entitlement.lam_entitlementtype | Warranty, Service, Upgrade, Software |
| New/renewal | opportunity.lam_newrenewal | New, Renewal |
| With/without config; onsite/offsite | lam_withconfiguration / lam_upgradelocation | With / Without configuration; Onsite / Offsite |
| Eval outcome | opportunity.lam_evaloutcome | Buy-out, Return |
| Priority | lam_urgency (case, order) | Standard, Expedite, Machine Down |
| Channel | salesorder.lam_channel, case caseorigincode | Email, Chat, Contact Center, Portal |
| Incoterms | lam_incoterms | EXW, FCA, CPT, CIP, DAP, DDP |
| Email request type | email.lam_requesttype | Order, Change, Cancellation, Expedite, Machine Down, Technical Question |
| Order change type / fees / approval | task.lam_changetype / lam_fees / lam_approval | Change, Cancellation / Charged, Waived / Auto Approved, Approved, Rejected, Pending |
| Tool status | msdyn_customerasset.lam_toolstatus | Up, Down |
| WO billing | msdyn_workorder.lam_billingbasis | Entitled, Warranty, Billable, Mixed |
| Warranty decision | lam_warrantyclaim.lam_decision | Covered, Partially Covered, Not Covered |
| Knowledge type | knowledgearticle.lam_articletype | Procedure, Prior Resolution, Parts Knowledge, Safety Content, Specification Answer |
| Access restriction | knowledgearticle.lam_accessrestriction | None, Customer, Export Control |

Labels follow `provision_schema.py`, which is authoritative.

## 10. Cross-scenario linked IDs (seed)

| ID | Record (table) | Used in |
|---|---|---|
| Customer 1 / 100245 (parent Customer 1 Global Corp. 100200) | account | S1–S5 |
| Customer 2 / 100246 (parent 100201) | account | S3, S5 |
| Customer 3 / 100247 (access test, credit On Hold) | account | access tests |
| Fab 1 (SITE-FAB-1); ship-to 300145 / F1-DOCK2; sold-to 290; ship-to 489 | msdyn_functionallocation | S1, S2, S4, S5 |
| Fab 10, Fab 12A | msdyn_functionallocation | S3, S5 |
| Ms. Jane Smith (buyer), buyer 201 | contact | S1, S2, S4 |
| Strategic opp 90001 | opportunity (Strategic) | S1, S2 |
| FID 23456 (tools), CID 12345 (services), CID for CoC renewal | opportunity (Transaction) | S1, S2, S3 |
| Deal 70001; proposal PR-7001 (round 2) | opportunity (Deal) | S1–S3 |
| VPA-5001; placeholder PH-9001; Reliant / upgrade / eval / software opps; renewal 24567 | opportunity | S1, S2 |
| Quote 400123 v1/v2/v3 (400123_v3 accepted); 400124 v2 (services) | quote | S1–S3 |
| NSR-3101 (quote 400123 line 2) | incident | S1 |
| Slot CTL-610045 | lam_slotrequest | S1, S2 |
| SO 1020045678; PO 4500098765; booking 23456-01 | salesorder, lam_booking | S1, S2 |
| Equipment 21345, 23435, 64567 (Kiyo GX); 567658, 12545 (Flex HX); 45643, 88743 (Vantex DX); 435234, 324345, 545345, 342346 (Akara BX); 54645 (install) | msdyn_customerasset | S1, S3, S5 |
| Contracts 456743 (spares forecast), 345345 (CoC Optimization), 86576 (Fleet Matching) | msdyn_agreement | S1, S3, S5 |
| Service orders 23456, 34985 | msdyn_workorder (SO-*) | S1, S3 |
| Case 1234; spares order 8013896 (line 10 change); blanket 9909; shipments 778700/778701 | incident, salesorder, lam_shipment | S4 |
| Parts 831-87374-086, 716-23455-021 (supersedes -020), 716-23989-009, 716-99232-001, 815-348982-090 | product (Part) | S3–S5 |
| Engineers Adam Kempf, Sheetal Kothari, Murali Bati, Don Sanborn | bookableresource | S5 |

## 11. Not modeled / open questions

**Not modeled:**
- Approval steps: handled by Power Automate Approvals.
- Quality events: ComplianceQuest is the system of record.
- Consumption and tool health: Fabric / EI telemetry.
- Results-based revenue and margin: derived values.
- Exchange return and stock: OOB, but not seeded.
- Proposal history before the latest round: kept on the timeline only.

**Open questions:**
1. Account 1 vs Customer 1: are they distinct records, or a sold-to and its customer?
2. Fab 10 / CoC Optimization belongs to Customer 2 in S3 but Customer 1 in S5.
3. Is "Fleet Matching" the same as "Fleet Management" ("Feet Matching" in S5)?
4. What is contract reference 86501?
5. FID 23456's covered tools duplicate CID 12345's.
6. Install equipment ID: 97325 or 54645?
7. Ship-to 300145 or 489, and how does sold-to 290 relate to customer 100245?
8. The S1 installed tool lists "On Semi" as customer.
9. S2 uses the legal name "ABC Apac Ltd."
10. IDs for the Reliant, Upgrade, Evaluation and Software opportunities.
