"""Re-runnable Dataverse schema provisioning for the Lam DT R2 demo.

Auth: uses your Azure CLI sign-in (az login). No secrets stored.
Usage:
  python provision/provision_schema.py --org https://lamdemo.crm3.dynamics.com            # create/update
  python provision/provision_schema.py --org ... --dry-run                                # print plan only
Creates publisher 'lam', solution 'LamCore', custom tables, columns, choices and lookups.
Existing items are skipped (idempotent).
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LANG = 1033
PREFIX = "lam"
SOLUTION = "LamCore"


def label(text):
    return {"@odata.type": "Microsoft.Dynamics.CRM.Label",
            "LocalizedLabels": [{"@odata.type": "Microsoft.Dynamics.CRM.LocalizedLabel", "Label": text, "LanguageCode": LANG}]}


# ---------------------------------------------------------------- schema
# column spec: (name, type, display, extra)
#   types: text, memo, int, money, decimal, date, bool, choice(options list), lookup(target table)
T = {}


def table(name, display, plural, primary="Name", cols=(), ownership="UserOwned"):
    T[name] = dict(display=display, plural=plural, primary=primary, cols=list(cols), ownership=ownership)


EXT = [("lam_correlationid", "text", "Correlation ID", None)]
# Lam POC attribute workbook v1.0 (Nov 6 2026) vocabulary. Choice values = 520000000 + index: ORDER MATTERS.
STAGES = ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"]
REGIONS = ["Americas", "EMEA", "APAC"]
URGENCY = ["Machine Down", "Expedite", "Standard"]
INCOTERMS = ["EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"]
COMMERCIAL = ["Transactional Spares Pricing", "Variable Pricing", "Fixed Price"]
SVC_PRODUCT_TYPES = ["Forecast Contracts", "Enablement Contracts", "A-Fab Contracts"]
CONTRACT_TYPES = ["Service", "Results-Based", "Spares Forecast", "Warranty", "Software", "Default"]
APPROVAL = ["Pending", "Approved", "Rejected", "Auto Approved"]
EC = ["EC-1", "EC-2", "EC-3"]

# Design rule: use OOB tables first (Lead, Opportunity, Quote, Product, Order, Task, Case,
# Functional Location, Work Order, Service Task, Knowledge Article, Agreement, Entitlement, Bookable Resource).
# Custom tables only where D365 has no equivalent. Stage gates = Business Process Flow; approvals = Power Automate
# Approvals; pass-downs = Notes on the Work Order timeline. Field mapping: 06-Lam-Attribute-Mapping.md.

# Config
table("lam_customerstatusrule", "Customer Status Rule", "Customer Status Rules", cols=[
    ("lam_status", "choice", "Status", ["Prospect", "Active", "Blocked", "Inactive"]),
    ("lam_allowquote", "bool", "Allow Quote", None),
    ("lam_allowbooking", "bool", "Allow Booking", None),
    ("lam_allowspares", "bool", "Allow Spares", None)])
table("lam_approvalrule", "Approval Rule", "Approval Rules", cols=[
    ("lam_dimension", "choice", "Dimension", ["Discount", "Margin", "Deal Value", "Payment Terms", "Contract Type", "Region", "Software Tier", "Legal", "Price Band"]),
    ("lam_threshold", "decimal", "Threshold", None),
    ("lam_approverrole", "text", "Approver Role", None),
    ("lam_sequence", "int", "Sequence", None),
    ("lam_appliesto", "choice", "Applies To", ["Tool", "Services", "Software", "Refurb/Used", "Upgrade", "Evaluation"])])

# Sales
table("lam_specresponse", "Spec Response", "Spec Responses", cols=[
    ("lam_question", "memo", "Question", None),
    ("lam_answer", "memo", "Approved Answer", None),
    ("lam_product", "lookup", "Product", "product"),
    ("lam_sourcereference", "text", "Source Reference", None),
    ("lam_customerscoped", "bool", "Customer Scoped", None),
    # A02 spec response suggester
    ("lam_specstatus", "choice", "Status", ["Open", "Suggested", "Needs Expert", "Approved", "Rejected"]),
    ("lam_quote", "lookup", "Quote", "quote"),
    ("lam_account", "lookup", "Customer", "account"),
    ("lam_suggestion", "memo", "Suggested Answer", None),
    ("lam_specconfidence", "decimal", "Confidence", None),
    ("lam_specpath", "text", "AI Path", None),
    ("lam_approvedby", "text", "Approved By", None)])
table("lam_slotrequest", "Slot Request", "Slot Requests", primary="Slot Request ID", cols=[
    ("lam_quote", "lookup", "Source Quote Version", "quote"),
    ("lam_opportunity", "lookup", "Transactional Opportunity", "opportunity"),
    ("lam_requesteddate", "date", "Customer Requested Date", None),
    ("lam_committedshipdate", "date", "Committed Ship Date", None),
    ("lam_slotstatus", "choice", "Status", ["Draft", "Submitted", "Committed", "Changed", "Rejected", "Approved"]),
    ("lam_buildlocation", "text", "Planned Build Location", None),
    ("lam_kinaxisref", "text", "Kinaxis Ref", None),
    ("lam_approveddate", "date", "Approved Date", None)] + EXT)
table("lam_booking", "Booking", "Bookings", primary="Booking ID", cols=[
    ("lam_ponumber", "text", "Customer PO Number", None),
    ("lam_account", "lookup", "Account", "account"),
    ("lam_quote", "lookup", "Accepted Quote", "quote"),
    ("lam_opportunity", "lookup", "Opportunity", "opportunity"),
    ("lam_salesorder", "lookup", "Order", "salesorder"),
    ("lam_bookingstatus", "choice", "Booking Status", ["Received", "Validating", "Held", "Booked", "Released", "Rejected"]),
    ("lam_holdreason", "memo", "Hold Reason", None),
    ("lam_intakechannel", "choice", "Intake Channel", ["Email", "Portal", "EDI"]),
    ("lam_language", "text", "Language", None),
    ("lam_duplicateof", "lookup", "Duplicate Of", "lam_booking"),
    ("lam_bookedvalue", "money", "Booked Amount", None),
    ("lam_sapsoid", "text", "SAP SO ID", None),
    ("lam_touchless", "bool", "Touchless", None),
    ("lam_bookingunit", "text", "Booking Unit (FCID / CID)", None),
    ("lam_poamount", "money", "PO Amount", None),
    ("lam_grantedcredits", "money", "Granted Credits", None),
    ("lam_creditusage", "money", "Credit Usage", None),
    ("lam_approver", "text", "Approver", None),
    ("lam_bookeddate", "date", "Booked Date", None),
    # PO intake agent: what the PO says (extracted), what the agent found, and what it resolved to
    ("lam_poquoteref", "text", "Quote / Agreement Ref on PO", None),
    ("lam_pooppref", "text", "Opportunity Ref on PO", None),
    ("lam_poshipto", "text", "Ship-To on PO", None),
    ("lam_shipto", "lookup", "Ship-To", "msdyn_functionallocation"),
    ("lam_customerrequest", "lookup", "New Customer Request", "lead"),
    ("lam_agentfindings", "memo", "Agent Findings", None),
    ("lam_poextract", "memo", "PO Data (Extracted)", None)] + EXT)

# Service contracts / spares
table("lam_sparesforecastline", "Spares Forecast Line", "Spares Forecast Lines", cols=[
    ("lam_quote", "lookup", "Quote", "quote"),
    ("lam_product", "lookup", "Part", "product"),
    ("lam_historyqty", "int", "Consumption Qty (History)", None),
    ("lam_forecastqty", "int", "Forecast Qty / Year", None),
    ("lam_currentprice", "money", "Transactional Price", None),
    ("lam_contractprice", "money", "Contract Price", None),
    ("lam_unitcost", "money", "Unit Cost", None),
    ("lam_onsiteconsignment", "bool", "On-site Consignment", None),
    ("lam_shipto", "lookup", "Fab / Ship-To", "msdyn_functionallocation"),
    ("lam_asset", "lookup", "Tool", "msdyn_customerasset")])
table("lam_shipment", "Shipment", "Shipments", primary="Shipment Number", cols=[
    ("lam_case", "lookup", "Case", "incident"),
    ("lam_salesorder", "lookup", "Order", "salesorder"),
    ("lam_carrier", "text", "Carrier", None),
    ("lam_tracking", "text", "Tracking Number", None),
    ("lam_fromlocation", "text", "Ship-From Location", None),
    ("lam_shipmentstatus", "choice", "Shipment Status", ["Planned", "Shipped", "Delayed", "Delivered", "In Transit"]),
    ("lam_shipto", "lookup", "Ship-To", "msdyn_functionallocation"),
    ("lam_shipdate", "date", "Ship Date", None),
    ("lam_deliverydate", "date", "Delivery Date", None)])

# Field service
table("lam_ibchangereview", "IB Change Review", "IB Change Reviews", cols=[
    ("lam_asset", "lookup", "Asset", "msdyn_customerasset"),
    ("lam_workorder", "lookup", "Work Order", "msdyn_workorder"),
    ("lam_proposedchange", "memo", "Proposed Change", None),
    ("lam_conflict", "memo", "Conflict", None),
    ("lam_reviewstatus", "choice", "Review Status", ["Pending", "Accepted", "Corrected", "Rejected"])])
table("lam_warrantyclaim", "Warranty Claim", "Warranty Claims", primary="Claim ID", cols=[
    ("lam_workorder", "lookup", "Work Order", "msdyn_workorder"),
    ("lam_asset", "lookup", "Asset", "msdyn_customerasset"),
    ("lam_parts", "memo", "Covered Parts / Serials", None),
    ("lam_failurecontext", "memo", "Failure Context", None),
    ("lam_laborhours", "decimal", "Labor Hours", None),
    ("lam_decision", "choice", "Decision", ["Pending", "Covered", "Partially Covered", "Not Covered"]),
    ("lam_decisionowner", "text", "Decision Owner", None),
    ("lam_cqncrid", "text", "ComplianceQuest NCR ID", None),
    ("lam_claimstatus", "choice", "Claim Status", ["Draft", "Submitted", "Decided", "Closed"])])
# Product change notice (field change) AND part lifecycle notice (S4 4.4) share this header table
table("lam_fieldchange", "Field Change", "Field Changes", primary="Notice ID", cols=[
    ("lam_pcn", "text", "PCN", None),
    ("lam_criteria", "memo", "Criteria", None),
    ("lam_compliancepct", "decimal", "Compliance %", None),
    ("lam_noticetype", "choice", "Notice Type", ["Product Change Notice", "Part Lifecycle Notice"]),
    ("lam_affectedtools", "memo", "Affected Tools", None),
    ("lam_affectedparts", "memo", "Affected Parts", None),
    ("lam_effectivedate", "date", "Effective Date", None),
    ("lam_disposition", "text", "Disposition", None),
    ("lam_customertiming", "text", "Customer Timing Confirmation", None),
    ("lam_fcstatus", "choice", "Status", ["Draft", "Customer Confirmation", "Scheduled", "In Progress", "Complete"]),
    # A07 lifecycle notice extraction (part lifecycle notices only)
    ("lam_noticestatus", "choice", "Lifecycle Notice Status", ["Received", "Extracted", "Approved", "Applied", "Failed"]),
    ("lam_issuer", "text", "Issuer", None),
    ("lam_noticeextract", "memo", "Notice Data (Stored Extract)", None),
    ("lam_approvedby", "text", "Approved By", None),
    ("lam_approvedon", "date", "Approved On", None)])
table("lam_lifecyclenoticeline", "Lifecycle Notice Line", "Lifecycle Notice Lines", primary="Part Number", cols=[
    ("lam_fieldchange", "lookup", "Lifecycle Notice", "lam_fieldchange"),
    ("lam_product", "lookup", "Product", "product"),
    ("lam_newstatus", "choice", "New Lifecycle Status", ["Active", "Superseded", "Obsolete", "Dormant"]),
    ("lam_effectivedate", "date", "Effective Date", None),
    ("lam_lasttimebuy", "date", "Last-Time-Buy Date", None),
    ("lam_replacement", "text", "Replacement Part", None),
    ("lam_disposition", "choice", "Disposition", ["Use-up", "Scrap", "Rework", "Replace on failure", "Other"]),
    ("lam_sourcetext", "memo", "Source Text", None),
    ("lam_page", "int", "Page", None),
    ("lam_impact", "memo", "Impact", None),
    ("lam_extracted", "memo", "Extracted Values", None),
    ("lam_accepted", "bool", "Accepted", None),
    ("lam_linestatus", "choice", "Line Status", ["Extracted", "Not in Catalog", "Applied", "Skipped"])])

# AI / integration audit
table("lam_agentaction", "Agent Action", "Agent Actions", cols=[
    ("lam_agent", "choice", "Agent", ["PO Intake", "Deal Desk", "Spares Intake", "Clarification", "Resolution", "Micro-Schedule", "WO Generation", "Troubleshooter",     "Knowledge Drafter", "Field Change", "Spec Response", "Lifecycle Notice", "Entitlement", "Exception Resolution"]),
    ("lam_input", "memo", "Input", None),
    ("lam_output", "memo", "Output", None),
    ("lam_confidence", "decimal", "Confidence", None),
    ("lam_humandecision", "choice", "Human Decision", ["None Required", "Accepted", "Modified", "Rejected"]),
    ("lam_reviewnote", "memo", "Reviewer Note", None),
    ("lam_regardingref", "text", "Regarding", None),
    ("lam_booking", "lookup", "Booking", "lam_booking"),
    ("lam_incident", "lookup", "Case", "incident"),
    ("lam_workorder", "lookup", "Work Order", "msdyn_workorder"),
    ("lam_fieldchange", "lookup", "Field Change", "lam_fieldchange"),
    # AI audit (agents/00-foundation F5)
    ("lam_path", "choice", "AI Path", ["AI", "Rules fallback", "Shadow"]),
    ("lam_model", "text", "Model", None),
    ("lam_latencyms", "int", "Latency (ms)", None),
    ("lam_citations", "memo", "Citations", None),
    ("lam_promptversion", "text", "Prompt Version", None)] + EXT)
table("lam_integrationlog", "Integration Log", "Integration Logs", ownership="OrganizationOwned", cols=[
    ("lam_system", "choice", "System", ["SAP S/4HANA", "SAP Service Mgmt", "Kinaxis", "Informatica MDM", "Icertis", "Workday Adaptive", "Teamcenter", "ComplianceQuest", "Servigistics", "Pricing Workflow",     "Software Licensing", "Equipment Intelligence", "EDI Gateway", "Power Automate Approvals", "PO Intake Agent",
                                         "Service Contract Engine", "Deal Desk Agent", "Spares Intake Agent", "Field Service Agent", "Spec Response Agent", "Lifecycle Notice Agent", "Demo Control"]),
    ("lam_operation", "text", "Operation", None),
    ("lam_direction", "choice", "Direction", ["Outbound", "Inbound"]),
    ("lam_request", "memo", "Request", None),
    ("lam_response", "memo", "Response", None),
    ("lam_logstatus", "choice", "Status", ["Sent", "Acknowledged", "Failed", "Retrying", "Completed"]),
    ("lam_retrycount", "int", "Retry Count", None),
    ("lam_regardingtable", "text", "Regarding Table", None),
    ("lam_regardingid", "text", "Regarding ID", None),
    # Lookups so each business record can show its integration log in a subgrid
    ("lam_opportunity", "lookup", "Opportunity", "opportunity"),
    ("lam_quote", "lookup", "Quote", "quote"),
    ("lam_slotrequest", "lookup", "Slot Request", "lam_slotrequest"),
    ("lam_account", "lookup", "Account", "account"),
    ("lam_incident", "lookup", "Case", "incident"),
    ("lam_workorder", "lookup", "Work Order", "msdyn_workorder"),
    ("lam_booking", "lookup", "Booking", "lam_booking"),
    ("lam_lead", "lookup", "New Customer Request", "lead"),
    ("lam_agreement", "lookup", "Contract", "msdyn_agreement"),
    ("lam_warrantyclaim", "lookup", "Warranty Claim", "lam_warrantyclaim"),
    ("lam_fieldchange", "lookup", "Field Change", "lam_fieldchange"),
    ("lam_endpoint", "text", "Endpoint", None),
    ("lam_httpstatus", "int", "HTTP Status", None),
    ("lam_durationms", "int", "Duration (ms)", None),
    ("lam_businessstate", "text", "Business State While Held", None)] + EXT)

TOOLSET = [("lam_toolset", "int", "Toolset #", None), ("lam_equipmentids", "text", "Covered Tools (Equipment IDs)", None),
           ("lam_toolconfiguration", "text", "Equipment Configuration", None), ("lam_application", "text", "Application", None)]

# Columns added to OOB tables
STD_COLS = {
    # lam_mdmid holds Lam's Customer ID (e.g. 100245); parentaccountid = global parent; territoryid = region
    "account": [("lam_mdmid", "text", "Customer ID (MDM)", None), ("lam_sapsoldto", "text", "SAP Sold-To", None),
                ("lam_customerstatus", "choice", "Customer Status", ["Prospect", "Active", "Blocked", "Inactive"]),
                ("lam_tier", "choice", "Service Tier", ["Basic", "Premium"]),
                ("lam_creditstatus", "choice", "Credit Status", ["Clear", "On Hold"]),
                ("lam_customertier", "choice", "Tier", ["T1", "T2", "T3"]),
                # customer booking rules (payment terms = OOB paymenttermscode)
                ("lam_incoterms", "choice", "Incoterms", INCOTERMS),
                ("lam_warrantyterms", "text", "Warranty Terms", None),
                ("lam_docsrequired", "text", "Documents Required", None),
                ("lam_bookingruleseffective", "date", "Booking Rules Effective From", None)],
    "contact": [("lam_contactid", "text", "Contact ID", None), ("lam_language", "text", "Language", None),
                ("lam_authorizedsites", "text", "Authorized Sites", None)],
    # New customer request (MDM onboarding)
    "lead": [("lam_aliases", "text", "Aliases", None),
             ("lam_requeststatus", "choice", "Request Status", ["Submitted", "Duplicate Check", "Sanctions Check", "Prospect Created", "Active", "Rejected"]),
             ("lam_currentapprover", "text", "Current Approver", None),
             ("lam_duplicateof", "lookup", "Duplicate Of", "account"),
             ("lam_mdmrequestid", "text", "Request ID", None),
             ("lam_requestedby", "text", "Requested By", None),
             ("lam_requesteddate", "date", "Requested Date", None),
             ("lam_duplicatecheckresult", "text", "Duplicate Check Result", None),
             ("lam_sanctionsresult", "choice", "Sanctions and Embargo Check", ["Pending", "Clear", "Potential Match", "Blocked"])],
    # Fab (site) and sold-to / bill-to / ship-to partner records; ship-to is a child of its fab
    "msdyn_functionallocation": [("lam_account", "lookup", "Account", "account"),
                                 ("lam_code", "text", "Fab Code / Customer Fab Code", None), ("lam_node", "text", "Node", None),
                                 ("lam_region", "choice", "Region", REGIONS),
                                 ("lam_badgerequired", "bool", "Badge Required", None),
                                 ("lam_exportcontrolclass", "choice", "Export Control Class", EC),
                                 ("lam_partnerid", "text", "Partner ID", None),
                                 ("lam_partnerfunction", "choice", "Function", ["Site / Fab", "Sold-To", "Bill-To", "Ship-To"]),
                                 ("lam_servingplant", "text", "Serving Plant", None)],
    # Strategic / Deal / Transaction / Planning Placeholder / VPA are all Opportunity, distinguished by lam_opptype
    "opportunity": [("lam_opptype", "choice", "Lam Opportunity Type", ["Strategic", "Deal", "Transaction", "Planning Placeholder", "Volume Purchase Agreement", "Package"]),
                    ("lam_parentopportunity", "lookup", "Strategic Opportunity", "opportunity"),
                    ("lam_functionallocation", "lookup", "Fab", "msdyn_functionallocation"),
                    ("lam_node", "text", "Technology Node", None),
                    ("lam_includesservices", "bool", "Includes Services", None),
                    ("lam_committedvolume", "int", "Committed Volume", None),
                    ("lam_bookedvolume", "int", "Booked Volume", None),
                    ("lam_bookedvalue", "money", "Booked Value", None),
                    ("lam_dealtype", "choice", "Deal Type", ["Single Product Group", "Across Product Groups", "Services Only", "Refurbished and Upgrades Only"]),
                    ("lam_dealstatus", "choice", "Deal Status", ["Draft", "In Approval", "Approved", "Reopened", "Rejected"]),
                    ("lam_guardrails", "memo", "Guardrails (JSON)", None),
                    ("lam_margintarget", "decimal", "Margin Target %", None),
                    ("lam_discountmin", "decimal", "Discount Min %", None),
                    ("lam_discountmax", "decimal", "Discount Max %", None),
                    ("lam_agreedvolume", "int", "Agreed Volume", None),
                    ("lam_termstart", "date", "Term Start", None),
                    ("lam_termend", "date", "Term End", None),
                    ("lam_costsnapshot", "money", "Cost at Deal Analysis", None),
                    ("lam_dealversion", "int", "Deal Version", None),
                    ("lam_transactiontype", "choice", "Transaction Type", ["Tools", "Services", "Reliant", "Upgrade", "Evaluation", "Software"]),
                    ("lam_txnstage", "choice", "Transaction Stage (deprecated)", ["Open", "Quoting", "Slotting", "Verification", "Ordering"]),
                    ("lam_skippedstages", "text", "Skipped Stages", None),
                    ("lam_coveredtoolopp", "lookup", "Covered Tool Opportunity", "opportunity"),
                    ("lam_installedasset", "lookup", "Installed Tool", "msdyn_customerasset"),
                    # v0.3 (Lam workbook)
                    ("lam_oppid", "text", "Lam Opportunity ID (Strategic / FID / CID / Deal)", None),
                    ("lam_opportunitytype", "choice", "Opportunity Type", ["Tools", "Services", "Tools and Services", "Reliant", "Upgrade"]),
                    ("lam_stage", "choice", "Stage", STAGES),
                    ("lam_application", "text", "Application", None),
                    ("lam_gatestatus", "memo", "Gate Status / Missing Info", None),
                    ("lam_deal", "lookup", "Deal", "opportunity"),
                    ("lam_shipto", "lookup", "Ship-To", "msdyn_functionallocation"),
                    ("lam_remainingvolume", "int", "Remaining Volume", None),
                    ("lam_customerrequesteddate", "date", "Customer Requested Date", None),
                    ("lam_committedshipdate", "date", "Committed Ship Date", None),
                    ("lam_contractref", "text", "Contract Reference", None),
                    ("lam_contractstart", "date", "Contract Start Date", None),
                    ("lam_contractmonths", "int", "Contract Duration (Months)", None),
                    ("lam_newrenewal", "choice", "New or Renewal", ["New", "Renewal"]),
                    ("lam_existingagreement", "lookup", "Existing Contract (Renewal)", "msdyn_agreement"),
                    ("lam_serviceproduct", "lookup", "Service Product", "product"),
                    ("lam_forecastperiod", "text", "Period", None),
                    ("lam_publishedcategory", "text", "Last Published Forecast Category", None),
                    ("lam_forecastpublished", "memo", "Forecast Publication (Kinaxis / Workday Adaptive)", None),
                    ("lam_approveddealvalue", "money", "Approved Deal Value", None),
                    ("lam_approvedscope", "memo", "Approved Scope", None),
                    ("lam_margin", "decimal", "Margin %", None),
                    ("lam_paymentterms", "text", "Payment Terms", None),
                    ("lam_approvalroute", "text", "Approval Route", None),
                    ("lam_approvalsnapshot", "memo", "Approval Snapshot (JSON)", None),
                    ("lam_costatapproval", "money", "Cost at Financial Approval", None),
                    ("lam_costdifference", "money", "Cost Difference", None),
                    ("lam_region", "choice", "Region", REGIONS),
                    ("lam_contracttype", "choice", "Contract Type", CONTRACT_TYPES[:3]),
                    ("lam_pricemin", "money", "Price Range Min", None),
                    ("lam_pricemax", "money", "Price Range Max", None),
                    ("lam_proposalid", "text", "Proposal ID", None),
                    ("lam_proposalround", "int", "Proposal Round", None),
                    ("lam_proposalquotes", "text", "Quote Versions Included", None),
                    ("lam_proposalreleased", "date", "Proposal Released Date", None),
                    # Reliant / upgrade / evaluation / software
                    ("lam_refurbished", "choice", "Refurbished or Used", ["Refurbished", "Used"]),
                    ("lam_originalappnodefab", "text", "Original Application, Node and Fab", None),
                    ("lam_productbu", "text", "Business Unit", None),
                    ("lam_targetconfiguration", "text", "Target Tool Configuration", None),
                    ("lam_withconfiguration", "choice", "With or Without Configuration", ["With Configuration", "Without Configuration"]),
                    ("lam_upgradelocation", "choice", "Onsite or Offsite", ["Onsite", "Offsite"]),
                    ("lam_evaluationterms", "memo", "Evaluation Terms", None),
                    ("lam_acceptancewindowend", "date", "Acceptance Window End", None),
                    ("lam_extensionend", "date", "Extension End Date", None),
                    ("lam_slottingapproval", "choice", "Slotting Approval Status", APPROVAL[:3]),
                    ("lam_shippingapproval", "choice", "Shipping Approval Status", APPROVAL[:3]),
                    ("lam_acceptanceresult", "choice", "Acceptance Result", ["Pending", "Passed", "Failed"]),
                    ("lam_evaloutcome", "choice", "Outcome", ["Buy-out", "Return"]),
                    ("lam_buyoutpo", "text", "Buy-out PO", None),
                    ("lam_returnref", "text", "Return Reference", None),
                    ("lam_subscriptionmonths", "int", "Subscription Term (Months)", None),
                    ("lam_discounttier", "text", "Discount Tier", None),
                    ("lam_renewaluplift", "decimal", "Renewal Uplift %", None),
                    ("lam_orderreference", "text", "Order Reference", None),
                    ("lam_licensekeys", "text", "License Keys", None),
                    ("lam_renewalopportunity", "lookup", "Renewal Opportunity", "opportunity"),
                    # Act III services deal
                    ("lam_nonstandardclauses", "memo", "Non-standard Clauses", None),
                    ("lam_dealdesksummary", "memo", "Deal Desk Summary", None),
                    # Act III 3.2 results-based sensitivity (low / high case margin of the results-based CID)
                    ("lam_marginlow", "decimal", "Margin % (Low Case)", None),
                    ("lam_marginhigh", "decimal", "Margin % (High Case)", None)],
    # Toolset lines (equipment type = product, quantity = tool count)
    "opportunityproduct": list(TOOLSET),
    "quote": [("lam_versiontype", "choice", "Version Type", ["Configured", "Customer", "Accepted"]),
              ("lam_isprimary", "bool", "Primary Version", None),
              ("lam_slotrequest", "lookup", "Slot Request", "lam_slotrequest"),
              ("lam_quoteversionid", "text", "Quote Version ID", None),
              ("lam_configuration", "text", "Configuration", None),
              ("lam_approvedby", "text", "Approved By", None),
              ("lam_approveddate", "date", "Approved Date", None),
              ("lam_releaseddate", "date", "Released to Customer Date", None),
              ("lam_changesfromprevious", "memo", "Changes from Previous Version", None),
              ("lam_agreement", "lookup", "Contract", "msdyn_agreement"),
              ("lam_contractmonths", "int", "Contract Duration (Months)", None),
              ("lam_serviceorderno", "text", "Service Order No.", None),
              ("lam_customerproject", "text", "Customer Project", None),
              ("lam_configstatus", "choice", "Configuration Check (SAP VC)", ["Not Checked", "Valid", "Invalid", "Incomplete"]),
              ("lam_configresult", "memo", "SAP VC Result", None),
              # Configure System tab (BRD "Configuration Rule complexity"): saved characteristic values, incl. partial drafts
              ("lam_cfgdata", "memo", "Configuration (JSON)", None),
              ("lam_serviceconfig", "memo", "Service Configuration (JSON)", None),
              ("lam_icertisresult", "memo", "Icertis Terms Check", None),
              ("lam_icertisid", "text", "Icertis Contract ID", None),
              # A03 proposal: narrative written by the Deal Desk agent; numbers are rendered by code from the quote lines
              ("lam_proposalstatus", "choice", "Proposal Status", ["Draft", "Released"]),
              ("lam_propsummary", "memo", "Proposal: Executive Summary", None),
              ("lam_propscope", "memo", "Proposal: Scope", None),
              ("lam_propvalue", "memo", "Proposal: Value", None),
              ("lam_propassumptions", "memo", "Proposal: Assumptions", None),
              ("lam_proposaldata", "memo", "Proposal: Priced Snapshot (JSON)", None)],
    "quotedetail": [("lam_listprice", "money", "List Price", None),
                    ("lam_targetprice", "money", "Target Price", None), ("lam_offeredprice", "money", "Offered Price", None),
                    ("lam_finalprice", "money", "Final Price", None),
                    ("lam_pricemethod", "choice", "Price Method", ["Override", "Discount"]),
                    ("lam_pricereason", "memo", "Override Reason", None),
                    ("lam_coveredquoteline", "lookup", "Covered Quote Line", "quotedetail"),
                    ("lam_refurbished", "bool", "Refurbished/Used", None),
                    ("lam_onsite", "choice", "Upgrade Location", ["Onsite", "Offsite"]),
                    ("lam_targetpricesource", "text", "Target Price Source", None),
                    ("lam_pricerounds", "memo", "Offered Price (Each Round)", None),
                    ("lam_discountpct", "decimal", "Discount % vs Reference", None),
                    ("lam_overrideapprover", "text", "Override Approver", None),
                    ("lam_creditamount", "money", "Credits on the Quote", None),
                    ("lam_credittype", "text", "Credit Type", None),
                    ("lam_coveredtool", "text", "Covered Tool", None),
                    ("lam_standardfeatures", "memo", "Standard Features", None),
                    ("lam_optionalfeatures", "memo", "Optional Features", None),
                    ("lam_servicelevel", "memo", "Service Level", None),
                    ("lam_commercialmodel", "choice", "Commercial Model", COMMERCIAL),
                    ("lam_contractpriceterms", "memo", "Contract Price", None),
                    ("lam_waterfall", "memo", "Price Waterfall (JSON)", None),
                    ("lam_linecost", "money", "Line Cost", None),
                    ("lam_servicestart", "date", "Service Start", None),
                    ("lam_serviceend", "date", "Service End", None)] + TOOLSET,
    # Tools, tool configurations, upgrade kits, service products/features, parts, software
    "product": [("lam_producttype", "choice", "Lam Product Type", ["Tool", "Part", "Service Feature", "Software", "Tool Configuration", "Upgrade Kit", "Service Product",
                                                                 "Configuration Option"]),
                ("lam_supersededby", "lookup", "Superseded By", "product"),
                ("lam_alternates", "text", "Alternates", None),
                ("lam_spareeligible", "bool", "Sold as a Spare", None),
                ("lam_plants", "text", "Extended to Plants", None),
                ("lam_unitcost", "money", "Unit Cost", None),
                ("lam_contracttype", "choice", "Contract Type", CONTRACT_TYPES[:3]),
                ("lam_featurekind", "choice", "Standard or Optional", ["Standard", "Optional"]),
                ("lam_unitcostlow", "money", "Cost Low", None),
                ("lam_unitcosthigh", "money", "Cost High", None),
                ("lam_qtyperyear", "int", "Qty per Year", None),
                ("lam_valuemodel", "memo", "Value Model", None),
                ("lam_serviceproducttype", "choice", "Service Product Type", SVC_PRODUCT_TYPES),
                ("lam_commercialmodel", "choice", "Commercial Model", COMMERCIAL),
                ("lam_standardfeatures", "memo", "Standard Features", None),
                ("lam_optionalfeatures", "memo", "Optional Features", None),
                ("lam_servicelevel", "memo", "Service Level", None),
                ("lam_unitduration", "text", "Unit and Duration", None),
                ("lam_applicabletools", "text", "Applicable Tools", None),
                ("lam_bundlerules", "memo", "Bundle Rules", None),
                ("lam_entitlementterms", "memo", "Entitlement Terms", None),
                ("lam_standardterms", "memo", "Standard Terms", None),
                ("lam_toolmodel", "lookup", "Tool Model", "product"),
                ("lam_configrules", "memo", "Rules (Compatibility, Quantity)", None),
                ("lam_materialnumber", "text", "Configurator Material Number", None),
                ("lam_compatibleconfigs", "text", "Compatible Configurations", None),
                ("lam_kitprocedure", "text", "Kit Procedure", None),
                ("lam_lifecyclestatus", "choice", "Lifecycle Status", ["Active", "Superseded", "Obsolete", "Dormant"]),
                ("lam_fru", "lookup", "Field-Replaceable Alternative", "product"),
                ("lam_lastorderdate", "date", "Last Order Date", None),
                ("lam_cancellable", "bool", "Can Be Cancelled", None),
                ("lam_traderestriction", "text", "Trade Restrictions", None),
                ("lam_leadtimedays", "int", "Supplier Lead Time (Days)", None),
                ("lam_qualityblock", "text", "Quality Blocking Rule", None)],
    "productpricelevel": [("lam_approvalband", "text", "Approval Band", None),
                          ("lam_contractprice", "money", "Contract Price", None)],
    # Tool sales orders and spares orders (ordernumber = Lam order number; lam_sapsoid = same, keyed)
    "salesorder": [("lam_case", "lookup", "Spares Case", "incident"), ("lam_sapsoid", "text", "SAP SO ID", None),
                   ("lam_shipto", "lookup", "Ship-To", "msdyn_functionallocation"),
                   ("lam_ordertype", "choice", "Order Type", ["System", "Upgrade", "Evaluation", "Software", "Standard", "Blanket", "Blanket Release"]),
                   ("lam_orderstatus", "choice", "Lam Order Status", ["Created", "Released", "Shipped", "Closed", "Cancelled"]),
                   ("lam_bookedtermsapplied", "bool", "Booked Terms Applied", None),
                   ("lam_releaseddate", "date", "Released Date", None),
                   ("lam_channel", "choice", "Channel", ["Email", "Portal", "EDI", "Chat", "Contact Center"]),
                   ("lam_buyer", "lookup", "Buyer", "contact"),
                   ("lam_urgency", "choice", "Priority", URGENCY),
                   ("lam_incoterms", "choice", "Incoterms", INCOTERMS),
                   ("lam_customerpo", "text", "Customer / Blanket PO Number", None),
                   ("lam_blanketorder", "lookup", "Blanket Order", "salesorder"),
                   ("lam_validityend", "date", "Validity End", None)],
    "salesorderdetail": [("lam_pricesource", "choice", "Price Source", ["Customer Price", "Contract", "Pricing Workflow", "List"]),
                         ("lam_entitlementresult", "text", "Entitlement Applied", None),
                         ("lam_restriction", "text", "Restriction", None),
                         ("lam_linestatus", "choice", "Line Status", ["New", "Validated", "Exception", "Ordered", "Shipped", "Delivered", "Rejected"]),
                         ("lam_commitdate", "date", "Commit Date", None),
                         ("lam_agreement", "lookup", "Covering Contract", "msdyn_agreement")],
    # Exceptions, booking issues, order changes, price requests, supply requests
    "task": [("lam_exceptiontype", "choice", "Exception Type", ["Missing Price", "Price Discrepancy", "Credit Hold", "Trade Restriction", "Part Extension", "Entitlement Review", "Sender Scope", "Order Change", "Supply Shortage", "Booking Issue", "Price Request", "Lifecycle Notice"]),
             ("lam_urgency", "choice", "Urgency", URGENCY),
             ("lam_resolution", "memo", "Resolution", None),
             ("lam_reasoncode", "text", "Reason Code", None),
             ("lam_detectedby", "text", "Detected By", None),
             ("lam_changetype", "choice", "Change Type", ["Change", "Cancellation"]),
             ("lam_orderline", "text", "Order Line Impacted", None),
             ("lam_impact", "text", "Impact on Price, Delivery and Fees", None),
             ("lam_fees", "choice", "Fees", ["Charged", "Waived"]),
             ("lam_approval", "choice", "Approval / Decision", APPROVAL),
             ("lam_approvedprice", "money", "Approved Price", None),
             ("lam_priceexpiry", "date", "Price Expiry", None),
             ("lam_needdate", "date", "Need Date", None),
             ("lam_supplycommitdate", "date", "Supply Commit Date", None),
             ("lam_expediteoption", "choice", "Expedite Option", ["Lateral Sourcing", "Faster Transport", "Allocation"]),
             ("lam_reviseddate", "date", "Revised Date", None),
             ("lam_expeditecost", "money", "Cost to Expedite", None)],
    "email": [("lam_requesttype", "choice", "Request Type", ["Order", "Change", "Cancellation", "Expedite", "Machine Down", "Technical Question"]),
              ("lam_sitesmentioned", "text", "Sites and Ship-Tos Mentioned", None),
              ("lam_expectedclassification", "text", "Expected Classification", None)],
    # Case (FS already adds Functional Location + Customer Asset)
    "incident": [("lam_casetype", "choice", "Lam Case Type", ["Spares Order", "Order Change", "Field Parts", "Service Request", "Install Visibility", "Alarm", "Non-Standard Request"]),
                 ("lam_urgency", "choice", "Priority (Lam)", URGENCY),
                 ("lam_sapsoid", "text", "SAP SO ID", None), ("lam_commitdate", "date", "Commit Date", None),
                 ("lam_opportunity", "lookup", "Opportunity", "opportunity"),
                 ("lam_quotedetail", "lookup", "Quote Line", "quotedetail"),
                 ("lam_caseid", "text", "Lam Case / Request ID", None),
                 ("lam_intent", "text", "Intent", None),
                 ("lam_duplicateof", "lookup", "Duplicate Of", "incident"),
                 ("lam_asset", "lookup", "Tool", "msdyn_customerasset"),
                 ("lam_approver", "text", "Approver", None),
                 ("lam_approvedprice", "money", "Approved Price", None),
                 ("lam_approvalstatus", "choice", "Approval Status", APPROVAL[:3]),
                 ("lam_alarmid", "text", "Tool Alarm ID", None),
                 ("lam_alarmcode", "text", "Alarm Code", None),
                 ("lam_alarmtime", "text", "Alarm Time (UTC)", None),
                 ("lam_escalation", "memo", "Escalation: Expert and Resolution", None),
                 ("lam_serviceassets", "text", "Service Assets Required", None)],
    "msdyn_customerasset": [("lam_serial", "text", "Serial Number", None),
                            ("lam_asshippedbom", "memo", "As-Shipped BOM", None), ("lam_asmaintainedbom", "memo", "As-Maintained BOM", None),
                            ("lam_softwareversion", "text", "Software Version", None), ("lam_warrantyend", "date", "Warranty End", None),
                            ("lam_exportcontrolclass", "choice", "Export Control Class", EC),
                            ("lam_equipmentid", "text", "Equipment ID", None),
                            ("lam_configasshipped", "text", "Configuration (As Shipped)", None),
                            ("lam_configasmaintained", "text", "Configuration (As Maintained)", None),
                            ("lam_installedupgrades", "text", "Installed Upgrades", None),
                            ("lam_installdate", "date", "Install Date", None),
                            ("lam_agreement", "lookup", "Coverage / Contract", "msdyn_agreement"),
                            ("lam_toolstatus", "choice", "Tool Status", ["Up", "Down"]),
                            ("lam_originalfid", "text", "Original Opportunity (FID)", None),
                            ("lam_application", "text", "Application", None),
                            ("lam_coveragestatus", "choice", "Coverage Status", ["Covered", "Under Warranty", "Warranty Ending", "Uncovered", "Not Installed"]),
                            ("lam_coveragenote", "text", "Coverage Note", None),
                            ("lam_coverageend", "date", "Covered Until", None)],
    "msdyn_agreement": [("lam_contracttype", "choice", "Contract Type", CONTRACT_TYPES),
                        ("lam_agreedstart", "date", "Agreed Start", None), ("lam_icertisid", "text", "Icertis ID", None),
                        ("lam_s4contract", "text", "S/4 Contract", None), ("lam_renewalwindowstart", "date", "Renewal Window Start", None),
                        ("lam_contractnumber", "text", "Contract No.", None),
                        ("lam_serviceproduct", "lookup", "Service Product", "product"),
                        ("lam_commercialmodel", "choice", "Commercial Model", COMMERCIAL),
                        ("lam_coveredtools", "text", "Covered Tools (Equipment IDs)", None),
                        ("lam_paymentterms", "text", "Payment Terms", None),
                        ("lam_nonstandardclauses", "memo", "Non-standard Clauses", None),
                        ("lam_legalreview", "choice", "Legal Review", ["Not Required", "Pending", "Approved"]),
                        ("lam_signoffrequired", "bool", "Sign-off Required", None),
                        ("lam_servicelevel", "memo", "Service Level", None),
                        ("lam_quote", "lookup", "Source Quote", "quote")],
    "entitlement": [("lam_entitlementtype", "choice", "Type", ["Warranty", "Service", "Upgrade", "Software"]),
                    ("lam_asset", "lookup", "Tool", "msdyn_customerasset"),
                    ("lam_agreement", "lookup", "Contract", "msdyn_agreement"),
                    ("lam_servicelevel", "text", "Service Level", None),
                    ("lam_includedlaborparts", "text", "Included Labor and Parts", None),
                    ("lam_sourcequoteline", "lookup", "Source Quote Line", "quotedetail")],
    # Work Order also carries the micro-schedule header; msdyn_name = Lam work order ID
    "msdyn_workorder": [("lam_entitlementstatus", "choice", "Entitlement Status", ["Covered", "Not Covered", "Review", "Warranty"]),
                        ("lam_billingbasis", "choice", "Billable or Entitled", ["Entitled", "Warranty", "Billable", "Mixed"]),
                        ("lam_costlimit", "money", "Approved Cost Limit", None), ("lam_customerauth", "text", "Customer Authorization", None),
                        ("lam_signoffrequired", "bool", "Sign-off Required", None), ("lam_fieldchange", "lookup", "Field Change", "lam_fieldchange"),
                        ("lam_procedureref", "text", "Install Procedure Ref", None),
                        ("lam_schedulestatus", "choice", "Micro-Schedule Status", ["AI Draft", "In Review", "Released", "Re-plan Proposed"]),
                        ("lam_releasedby", "text", "Released By", None),
                        ("lam_serviceorderno", "text", "SAP Service Order No.", None),
                        ("lam_entitlement", "lookup", "Entitlement", "entitlement"),
                        ("lam_servicelevel", "text", "Service Level", None),
                        ("lam_otherexpenses", "money", "Other Billable Expenses", None),
                        ("lam_customersignoff", "choice", "Customer Sign-off", ["Not Required", "Open", "Signed"]),
                        ("lam_committedshipdate", "date", "Manufacturing Committed Ship Date", None),
                        ("lam_moveindate", "date", "Customer Move-in Date", None),
                        ("lam_partshortages", "memo", "Part Shortages", None),
                        # 5.A offline customer sign-off (on "Work Order - Service", section lam_wosec_signoff_svc)
                        ("lam_customercomments", "memo", "Customer Comments", 2000),
                        ("lam_lamstatus", "choice", "Work Order Status (Lam)", ["Open", "Closed"])],
    # Micro-tasks
    "msdyn_workorderservicetask": [("lam_skills", "text", "Skills", None), ("lam_headcount", "int", "Headcount", None),
                                   ("lam_parts", "text", "Parts", None), ("lam_safety", "memo", "Safety Steps", None),
                                   ("lam_qccheckpoint", "text", "QC Checkpoint", None),
                                   ("lam_changedbyreviewer", "bool", "Changed by Reviewer", None)],
    # Engineers, partners and service assets (cobot, EI server); skills/badges/export = characteristics
    "bookableresource": [("lam_resourcekey", "text", "Engineer / Asset ID", None),
                         ("lam_resourcerole", "choice", "Role", ["Employee", "Partner", "Service Asset"]),
                         ("lam_assettype", "text", "Asset Type", None),
                         ("lam_location", "text", "Location", None)],
    # Knowledge; candidates = draft Knowledge Articles
    "knowledgearticle": [("lam_source", "choice", "Source", ["Debrief", "Pass-Down", "Escalation", "Case Resolution"]),
                         ("lam_citations", "memo", "Citations", None), ("lam_validator", "text", "Validator", None),
                         ("lam_case", "lookup", "Source Case", "incident"),
                         ("lam_workorder", "lookup", "Source Work Order", "msdyn_workorder"),
                         ("lam_articleid", "text", "Article ID", None),
                         ("lam_articletype", "choice", "Type", ["Procedure", "Prior Resolution", "Parts Knowledge", "Safety Content", "Specification Answer"]),
                         ("lam_product", "lookup", "Product / Tool Model", "product"),
                         ("lam_applicableconfig", "text", "Applicable Configuration", None),
                         ("lam_accessrestriction", "choice", "Access Restriction", ["None", "Customer", "Export Control"]),
                         ("lam_exportcontrolclass", "choice", "Export Control Class", EC),
                         ("lam_restrictedaccount", "lookup", "Restricted to Customer", "account")],
}


# Options added to out-of-the-box choice columns: (table, column, value, label)
OOB_OPTIONS = [("quote", "paymenttermscode", 520000000, "Net 90")]

# Alternate keys: portable upsert/match keys (no GUIDs across orgs). table -> [(key name, [columns])]
KEYS = {
    "account": [("lam_key_mdmid", ["lam_mdmid"])],
    "contact": [("lam_key_email", ["emailaddress1"]), ("lam_key_contactid", ["lam_contactid"])],
    "lead": [("lam_key_requestid", ["lam_mdmrequestid"])],
    "msdyn_functionallocation": [("lam_key_fabcode", ["lam_code"]), ("lam_key_partnerid", ["lam_partnerid"])],
    "product": [("lam_key_productnumber", ["productnumber"])],
    "opportunity": [("lam_key_oppid", ["lam_oppid"])],
    "quote": [("lam_key_quoteversion", ["lam_quoteversionid"])],
    "salesorder": [("lam_key_sapsoid", ["lam_sapsoid"])],
    "incident": [("lam_key_caseid", ["lam_caseid"])],
    "msdyn_customerasset": [("lam_key_serial", ["lam_serial"]), ("lam_key_equipmentid", ["lam_equipmentid"])],
    "msdyn_agreement": [("lam_key_contractnumber", ["lam_contractnumber"])],
    "msdyn_workorder": [("lam_key_woname", ["msdyn_name"])],
    "knowledgearticle": [],  # articles are versioned (several rows per Article ID) -> no unique key
    "bookableresource": [("lam_key_resourcekey", ["lam_resourcekey"])],
    "lam_booking": [("lam_key_ponumber", ["lam_ponumber"]), ("lam_key_bookingid", ["lam_name"])],
    "lam_slotrequest": [("lam_key_slotid", ["lam_name"])],
    "lam_shipment": [("lam_key_shipmentno", ["lam_name"])],
}


# ---------------------------------------------------------------- web api
class Api:
    def __init__(self, org, dry):
        self.org = org.rstrip("/")
        self.base = self.org + "/api/data/v9.2/"
        self.dry = dry
        self.token = None if dry else self._token()

    def _token(self):
        r = subprocess.run(["az", "account", "get-access-token", "--resource", self.org, "--query", "accessToken", "-o", "tsv"],
                           capture_output=True, text=True, shell=sys.platform == "win32")
        if r.returncode:
            sys.exit("Token failed. Run: az login --scope " + self.org + "/.default\n" + r.stderr)
        return r.stdout.strip()

    def call(self, method, path, body=None, solution=True, prefer=False):
        if self.dry:
            print(f"  [dry] {method} {path}")
            return {}
        h = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "Accept": "application/json",
             "OData-Version": "4.0", "OData-MaxVersion": "4.0"}
        if prefer:
            h["Prefer"] = "return=representation"
        if solution:
            h["MSCRM.SolutionUniqueName"] = SOLUTION
        data = json.dumps(body).encode() if body is not None else None
        url = self.base + urllib.parse.quote(path, safe="/()=?&$',@:")
        for attempt in range(5):
            req = urllib.request.Request(url, data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=300) as resp:
                    txt = resp.read().decode()
                    return json.loads(txt) if txt else {}
            except urllib.error.HTTPError as e:
                msg = e.read().decode()
                if e.code == 401 and attempt < 4:
                    self.token = self._token()
                    h["Authorization"] = "Bearer " + self.token
                    continue
                busy = e.code in (429, 503) or ("in progress" in msg.lower())
                if busy:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise RuntimeError(f"{method} {path} -> {e.code}: {msg[:500]}")
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                time.sleep(15 * (attempt + 1))
        raise RuntimeError(f"{method} {path} retries exhausted")

    def exists(self, path):
        if self.dry:
            return False
        try:
            self.call("GET", path, solution=False)
            return True
        except RuntimeError as e:
            if "-> 404" in str(e):
                return False
            raise


def ensure_solution(api):
    if api.dry:
        print("[dry] ensure publisher 'lam' + solution LamCore")
        return
    q = "publishers?$select=publisherid&$filter=uniquename eq 'lamresearchdemo'"
    pubs = api.call("GET", q, solution=False)["value"]
    if not pubs:
        api.call("POST", "publishers", {"uniquename": "lamresearchdemo", "friendlyname": "Lam Research Demo",
                                        "customizationprefix": PREFIX, "customizationoptionvalueprefix": 52000}, solution=False)
        pubs = api.call("GET", q, solution=False)["value"]
        print("created publisher")
    pid = pubs[0]["publisherid"]
    sols = api.call("GET", f"solutions?$select=solutionid&$filter=uniquename eq '{SOLUTION}'", solution=False)["value"]
    if not sols:
        api.call("POST", "solutions", {"uniquename": SOLUTION, "friendlyname": "Lam Core", "version": "1.0.0.0",
                                       "publisherid@odata.bind": f"/publishers({pid})"}, solution=False)
        print("created solution", SOLUTION)


def attr_body(name, typ, display, extra):
    base = {"SchemaName": name, "DisplayName": label(display), "RequiredLevel": {"Value": "None"}}
    if typ == "text":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", "MaxLength": 400, "FormatName": {"Value": "Text"}}
    if typ == "memo":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.MemoAttributeMetadata", "MaxLength": extra if isinstance(extra, int) else 100000,
                "Format": "TextArea"}
    if typ == "int":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.IntegerAttributeMetadata", "MinValue": -2147483648, "MaxValue": 2147483647, "Format": "None"}
    if typ == "decimal":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.DecimalAttributeMetadata", "MinValue": -100000000000, "MaxValue": 100000000000, "Precision": 2}
    if typ == "money":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.MoneyAttributeMetadata", "MinValue": -922337203685477, "MaxValue": 922337203685477, "Precision": 2, "PrecisionSource": 2}
    if typ == "date":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.DateTimeAttributeMetadata", "Format": "DateOnly", "DateTimeBehavior": {"Value": "DateOnly"}}
    if typ == "bool":
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.BooleanAttributeMetadata", "DefaultValue": False,
                "OptionSet": {"TrueOption": {"Value": 1, "Label": label("Yes")}, "FalseOption": {"Value": 0, "Label": label("No")}}}
    if typ == "choice":
        opts = [{"Value": 520000000 + i, "Label": label(o)} for i, o in enumerate(extra)]
        return {**base, "@odata.type": "Microsoft.Dynamics.CRM.PicklistAttributeMetadata",
                "OptionSet": {"@odata.type": "Microsoft.Dynamics.CRM.OptionSetMetadata", "IsGlobal": False, "OptionSetType": "Picklist", "Options": opts}}
    raise ValueError(typ)


def ensure_table(api, name, spec):
    if api.exists(f"EntityDefinitions(LogicalName='{name}')?$select=LogicalName"):
        print(f"table {name}: exists")
        return
    body = {"@odata.type": "Microsoft.Dynamics.CRM.EntityMetadata", "SchemaName": name,
            "DisplayName": label(spec["display"]), "DisplayCollectionName": label(spec["plural"]),
            "OwnershipType": spec["ownership"], "IsActivity": False, "HasActivities": True, "HasNotes": True,
            "Attributes": [{"@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", "SchemaName": f"{PREFIX}_name",
                            "IsPrimaryName": True, "MaxLength": 200, "FormatName": {"Value": "Text"},
                            "RequiredLevel": {"Value": "ApplicationRequired"}, "DisplayName": label(spec["primary"])}]}
    api.call("POST", "EntityDefinitions", body)
    print(f"table {name}: created")


def sync_options(api, table_name, name, labels):
    """Append choice options added to the spec after the column was created (values stay positional)."""
    md = api.call("GET", f"EntityDefinitions(LogicalName='{table_name}')/Attributes(LogicalName='{name}')/"
                         "Microsoft.Dynamics.CRM.PicklistAttributeMetadata?$select=LogicalName&$expand=OptionSet($select=Options)",
                  solution=False)
    have = {o["Value"] for o in md["OptionSet"]["Options"]}
    added = 0
    for i, o in enumerate(labels):
        if 520000000 + i not in have:
            api.call("POST", "InsertOptionValue", {"EntityLogicalName": table_name, "AttributeLogicalName": name,
                                                   "Value": 520000000 + i, "Label": label(o), "SolutionUniqueName": SOLUTION})
            added += 1
    return "created" if added else "exists"


def ensure_column(api, table_name, col):
    name, typ, display, extra = col
    if api.exists(f"EntityDefinitions(LogicalName='{table_name}')/Attributes(LogicalName='{name}')?$select=LogicalName"):
        if typ == "choice" and not api.dry:
            return sync_options(api, table_name, name, extra)
        return "exists"
    if typ == "lookup":
        short = table_name.replace(PREFIX + "_", "").replace("msdyn_", "")
        rel = f"{PREFIX}_{short}_{name.replace(PREFIX + '_', '')}"[:90]
        body = {"@odata.type": "Microsoft.Dynamics.CRM.OneToManyRelationshipMetadata", "SchemaName": rel,
                "ReferencedEntity": extra, "ReferencingEntity": table_name,
                "CascadeConfiguration": {"Assign": "NoCascade", "Delete": "RemoveLink", "Merge": "NoCascade",
                                         "Reparent": "NoCascade", "Share": "NoCascade", "Unshare": "NoCascade"},
                "Lookup": {"@odata.type": "Microsoft.Dynamics.CRM.LookupAttributeMetadata", "SchemaName": name,
                           "DisplayName": label(display), "RequiredLevel": {"Value": "None"}}}
        api.call("POST", "RelationshipDefinitions", body)
    else:
        api.call("POST", f"EntityDefinitions(LogicalName='{table_name}')/Attributes", attr_body(name, typ, display, extra))
    return "created"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="comma-separated table names")
    a = ap.parse_args()
    api = Api(a.org, a.dry_run)
    only = set(a.only.split(",")) if a.only else None
    ensure_solution(api)
    for n, s in T.items():
        if not only or n in only:
            ensure_table(api, n, s)
    targets = [(n, s["cols"]) for n, s in T.items()] + list(STD_COLS.items())
    failures, skipped = [], []
    present = {}

    def has_table(t):
        if t not in present:
            present[t] = api.dry or t in T or api.exists(f"EntityDefinitions(LogicalName='{t}')?$select=LogicalName")
        return present[t]

    for n, cols in targets:
        if only and n not in only:
            continue
        if not has_table(n):
            skipped.append(f"{n} (table not installed)")
            continue
        created = 0
        for c in cols:
            if c[1] == "lookup" and not has_table(c[3]):
                skipped.append(f"{n}.{c[0]} -> {c[3]} (target not installed)")
                continue
            try:
                if ensure_column(api, n, c) == "created":
                    created += 1
            except RuntimeError as e:
                failures.append((n, c[0], str(e)[:300]))
        print(f"columns {n}: {created} created / {len(cols)}", flush=True)
    for tbl, kname, attrs in [(t, k, a_) for t, ks in KEYS.items() for k, a_ in ks]:
        if (only and tbl not in only) or not has_table(tbl):
            continue
        try:
            q = f"EntityDefinitions(LogicalName='{tbl}')/Keys?$select=LogicalName&$filter=LogicalName eq '{kname}'"
            if not a.dry_run and api.call("GET", q, solution=False)["value"]:
                continue
            api.call("POST", f"EntityDefinitions(LogicalName='{tbl}')/Keys",
                     {"SchemaName": kname, "DisplayName": label(kname), "KeyAttributes": attrs})
            print(f"key {tbl}.{kname}: created", flush=True)
        except RuntimeError as e:
            failures.append((tbl, kname, str(e)[:300]))
    for tbl, attr, val, text in OOB_OPTIONS:
        if (only and tbl not in only) or a.dry_run:
            continue
        md = api.call("GET", f"EntityDefinitions(LogicalName='{tbl}')/Attributes(LogicalName='{attr}')/"
                             "Microsoft.Dynamics.CRM.PicklistAttributeMetadata?$select=LogicalName&$expand=OptionSet($select=Options)",
                      solution=False)
        if val not in {o["Value"] for o in md["OptionSet"]["Options"]}:
            api.call("POST", "InsertOptionValue", {"EntityLogicalName": tbl, "AttributeLogicalName": attr, "Value": val,
                                                   "Label": label(text), "SolutionUniqueName": SOLUTION})
            print(f"option {tbl}.{attr} {text}: created", flush=True)
    if not a.dry_run:
        api.call("POST", "PublishAllXml", {}, solution=False)
        print("published")
    if skipped:
        print("\nSKIPPED (re-run after installing Field Service):")
        for s in skipped:
            print(" ", s)
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(" ", *f)
        sys.exit(1)


if __name__ == "__main__":
    main()
