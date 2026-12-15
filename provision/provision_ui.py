"""Lam Research demo - UI customisations for LamSales (re-runnable, portable).

1. Uploads web resources from ../webresources (name = path under that folder, e.g. lam_/scripts/opportunity.js).
2. Patches the OOB Opportunity main form: Lam script library + onload handler and a "Lam" tab
   (classification, gate status, volumes, child transactional opportunities, opportunities under a deal).
3. Patches every active OOB Quote main form ("Lam Version & Pricing" + "Integrations" tabs, quote.js)
   and Quote Line main form ("Lam Pricing" tab, price method switch).
4. Adds the components to the LamSales solution and publishes.

Usage: python provision_ui.py --org https://<org>.crm.dynamics.com [--dry-run]
"""
import argparse
import base64
import os
import re
import uuid

import provision_schema as ps
from provision_schema import Api
from mobile_wo import is_embedded_wo

ps.SOLUTION = "LamSales"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WR_DIR = os.path.join(ROOT, "webresources")
NS = uuid.UUID("5d0b6f1e-4c11-4b8e-9a51-1a2b3c4d5e6f")
OPP_FORM = "a837e4a7-01b8-4f82-a475-be9abd67e667"  # OOB Opportunity "Opportunity" main form (same id in every org)
OPP_ASSOC_VIEW = "00000000-0000-0000-00aa-000010001203"  # OOB Opportunity Associated View
WR_TYPES = {".js": 3, ".html": 1, ".htm": 1, ".css": 2, ".xml": 4, ".png": 5, ".jpg": 6, ".gif": 7, ".svg": 11, ".resx": 12}

CLASS = {"String": "{4273EDBD-AC1D-40d3-9FB2-095C621B552D}", "Picklist": "{3EF39988-22BB-4f0b-BBBE-64B5A3748AEE}",
         "Lookup": "{270BD3DB-D9AF-4782-9025-509E298DEC0A}", "Money": "{533B9E00-756B-4312-95A0-DC888637AC78}",
         "Memo": "{E0DECE4B-6FC8-4a8f-A065-082708572369}", "Integer": "{C6D124CA-7EDA-4a60-AEA9-7FB8D318B68F}",
         "Decimal": "{C3EFE0C3-0EC6-42be-8349-CBD9079DFD8E}", "DateTime": "{5B773807-9FB2-42db-97C3-7A91EFF8ADFF}",
         "Boolean": "{67FAC785-CD58-4f9f-ABB3-4B7DDC6ED5ED}", "SubGrid": "{E7A81278-8635-4d9e-8D4D-59480B391C5B}"}

LAM_TAB = {
    "name": "lam_tab", "label": "Lam",
    "sections": [
        ("lam_sec_class", "Classification", [
            ("lam_oppid", "Lam Opportunity ID"), ("lam_opptype", "Lam Opportunity Type"),
            ("lam_transactiontype", "Transaction Type"), ("lam_stage", "Lam Stage"),
            ("lam_parentopportunity", "Strategic Opportunity"), ("lam_deal", "Deal"),
            ("lam_functionallocation", "Fab"), ("lam_node", "Technology Node"),
            ("lam_application", "Application"), ("lam_region", "Region")]),
        ("lam_sec_gate", "Gates & Commitments", [
            ("lam_gatestatus", "Gate Status"), ("lam_margintarget", "Margin Target %"),
            ("lam_committedvolume", "Committed Volume"), ("lam_bookedvolume", "Booked Volume"),
            ("lam_remainingvolume", "Remaining Volume"), ("lam_bookedvalue", "Booked Value"),
            ("lam_committedshipdate", "Committed Ship Date"), ("lam_orderreference", "Sales Order (SAP)")]),
        ("lam_sec_fcst", "Forecast Publication (Kinaxis / Workday Adaptive)", [
            ("lam_forecastperiod", "Period"), ("lam_publishedcategory", "Last Published Category"),
            ("lam_forecastpublished", "Publication History")]),
        ("lam_sec_dealdesk", "Deal Approval & Deal Desk (services)", [
            ("lam_dealstatus", "Deal Status"), ("lam_approvalroute", "Approval Route"), ("lam_margin", "Margin %"),
            ("lam_marginlow", "Margin % (Low Case)"), ("lam_marginhigh", "Margin % (High Case)"),
            ("lam_paymentterms", "Payment Terms"), ("lam_nonstandardclauses", "Non-standard Clauses"),
            ("lam_dealdesksummary", "Deal Desk Summary (agent)")]),
    ],
    "grids": [
        ("lam_transactions", "Transactional Opportunities (children)", "lam_opportunity_parentopportunity"),
        ("lam_dealopps", "Opportunities under this Deal", "lam_opportunity_deal"),
    ],
}

# Second tab: Lam system integrations for this opportunity (target table, relationship)
INT_TAB = {
    "name": "lam_tab_int", "label": "Integrations",
    "grids": [
        ("lam_slots", "Slot Requests (Kinaxis)", "lam_slotrequest", "lam_slotrequest_opportunity"),
        ("lam_intlog", "Integration Log (SAP / Kinaxis / MDM)", "lam_integrationlog", "lam_integrationlog_opportunity"),
    ],
}


def gid(*parts):
    return str(uuid.uuid5(NS, "|".join(parts)))


def upload_webresources(api, dry):
    if not dry:
        from webresource_release import validate_source
        validate_source(api.org, [
            os.path.relpath(os.path.join(base, f), WR_DIR).replace("\\", "/")
            for base, _, files in os.walk(WR_DIR) for f in files
            if os.path.splitext(f)[1].lower() in WR_TYPES
        ])
    names = []
    for base, _, files in os.walk(WR_DIR):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in WR_TYPES:
                continue
            path = os.path.join(base, f)
            name = os.path.relpath(path, WR_DIR).replace("\\", "/")
            with open(path, "rb") as fh:
                content = base64.b64encode(fh.read()).decode()
            body = {"name": name, "displayname": name.split("/")[-1], "webresourcetype": WR_TYPES[ext], "content": content}
            found = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{name}'", solution=False)
            if dry:
                print(f"  [dry] web resource {name}")
            elif found and found["value"]:
                wid = found["value"][0]["webresourceid"]
                api.call("PATCH", f"webresourceset({wid})", body)
                print(f"  updated {name}")
            else:
                api.call("POST", "webresourceset", body)
                print(f"  created {name}")
            names.append(name)
    return names


def attr_types(api, entity):
    r = api.call("GET", f"EntityDefinitions(LogicalName='{entity}')/Attributes?$select=LogicalName,AttributeType", solution=False)
    return {a["LogicalName"]: a["AttributeType"] for a in r["value"]}


def esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def field_cell(field, label, types, cid=None):
    t = types[field]
    cls = CLASS.get(t, CLASS["String"])
    return (f'<cell id="{{{gid("cell", cid or field)}}}" showlabel="true" locklevel="0"><labels><label description="{esc(label)}" languagecode="1033" /></labels>'
            f'<control id="{cid or field}" classid="{cls}" datafieldname="{field}" disabled="false" /></cell>')


def grid_cell(cid, label, rel, target="opportunity", view=OPP_ASSOC_VIEW):
    return (f'<cell id="{{{gid("cell", cid)}}}" showlabel="true" colspan="1" rowspan="8" auto="false" locklevel="0">'
            f'<labels><label description="{esc(label)}" languagecode="1033" /></labels>'
            f'<control id="{cid}" classid="{CLASS["SubGrid"]}" indicationOfSubgrid="true"><parameters>'
            f'<TargetEntityType>{target}</TargetEntityType><ViewId>{{{view}}}</ViewId>'
            f'<RelationshipName>{rel}</RelationshipName><RecordsPerPage>6</RecordsPerPage><AutoExpand>Fixed</AutoExpand>'
            f'<EnableQuickFind>false</EnableQuickFind><EnableViewPicker>false</EnableViewPicker><EnableJumpBar>false</EnableJumpBar>'
            f'<ChartGridMode>Grid</ChartGridMode><VisualizationId /><IsUserView>false</IsUserView><IsUserChart>false</IsUserChart>'
            f'<ViewIds /></parameters></control></cell>')


def section(name, label, rows):
    # A lone subgrid already shows its own title; showing the section title too duplicates the header.
    show = "false" if len(rows) == 1 and CLASS["SubGrid"] in rows[0] and 'showlabel="true"' in rows[0] else "true"
    return (f'<section name="{name}" showlabel="{show}" showbar="false" id="{{{gid("section", name)}}}" IsUserDefined="0" columns="1" '
            f'labelwidth="115" celllabelalignment="Left" celllabelposition="Left" locklevel="0">'
            f'<labels><label description="{esc(label)}" languagecode="1033" /></labels><rows>'
            + "".join(f"<row>{c}</row>" for c in rows) + "</rows></section>")


def build_tab(types):
    t = LAM_TAB
    cols = []
    for name, label, fields in t["sections"]:
        cols.append(section(name, label, [field_cell(f, l, types) for f, l in fields if f in types]))
    cols = [cols[0], "".join(cols[1:])]  # Gates and any later sections share the middle column
    grids = section("lam_sec_related", "Related Opportunities", [grid_cell(c, l, r) for c, l, r in t["grids"]])
    cols.append(grids)
    width = ["33%", "33%", "34%"]
    return (f'<tab name="{t["name"]}" verticallayout="true" id="{{{gid("tab", t["name"])}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{t["label"]}" languagecode="1033" /></labels><columns>'
            + "".join(f'<column width="{w}"><sections>{c}</sections></column>' for w, c in zip(width, cols))
            + "</columns></tab>")


def build_int_tab(views):
    t = INT_TAB
    cols = [section(f"lam_sec_{c}", l, [grid_cell(c, l, r, target, views[target])]) for c, l, target, r in t["grids"]]
    return (f'<tab name="{t["name"]}" verticallayout="true" id="{{{gid("tab", t["name"])}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{t["label"]}" languagecode="1033" /></labels><columns>'
            + "".join(f'<column width="{w}"><sections>{c}</sections></column>' for w, c in zip(["40%", "60%"], cols))
            + "</columns></tab>")


def build_hero_tab(wrid, tab="lam_tab_hero", label="Overview", sec_name="lam_osec_hero", wr="lam_/html/oppoverview.html"):
    cell = webres_cell("WebResource_" + sec_name, wr, wrid, label, rowspan=30)
    sec = (f'<section name="{sec_name}" showlabel="false" showbar="false" id="{{{gid("section", sec_name)}}}" IsUserDefined="0" '
           f'columns="1" labelwidth="115" celllabelalignment="Left" celllabelposition="Left" locklevel="0">'
           f'<labels><label description="{esc(label)}" languagecode="1033" /></labels><rows><row>{cell}</row></rows></section>')
    return (f'<tab name="{tab}" verticallayout="true" id="{{{gid("tab", tab)}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc(label)}" languagecode="1033" /></labels><columns>'
            f'<column width="100%"><sections>{sec}</sections></column></columns></tab>')


def patch_form(xml, lib, types, views, hero_wrid=None):
    # Idempotent: strip prior Lam additions first
    xml = re.sub(r'<tab name="lam_tab(_int|_hero)?".*?</tab>(?=<tab |</tabs>)', "", xml, flags=re.S)
    xml = re.sub(r'<Library name="lam_[^"]*"[^>]*/>', "", xml)
    xml = re.sub(r'<Handler functionName="Lam\.[^"]*"[^>]*/>', "", xml)
    tab = build_tab(types) + build_int_tab(views)
    i = xml.find('<tab name="Product_Line_Items"')
    if i < 0:
        i = xml.find("</tabs>")
    xml = xml[:i] + tab + xml[i:]
    if hero_wrid:
        # Overview is the landing tab: the OOB Summary moves to second place
        j = xml.find("<tabs>") + len("<tabs>")
        xml = xml[:j] + build_hero_tab(hero_wrid) + xml[j:]
    libs = [lib, "lam_/scripts/integration.js"]  # integration.js: the Overview's buttons call Lam.Integration on this form
    lib_xml = "".join(f'<Library name="{n}" libraryUniqueId="{{{gid("lib", n)}}}" />' for n in libs)
    xml = xml.replace("</formLibraries>", lib_xml + "</formLibraries>", 1)
    handler = (f'<Handler functionName="Lam.Opportunity.onLoad" libraryName="{lib}" handlerUniqueId="{{{gid("handler", lib, "onload")}}}" '
               f'enabled="true" parameters="" passExecutionContext="true" />')
    m = re.search(r'<event name="onload"[^>]*>.*?</event>', xml, flags=re.S)
    ev = m.group(0)
    if "<Handlers>" in ev:
        ev2 = ev.replace("</Handlers>", handler + "</Handlers>", 1)
    else:
        ev2 = ev.replace("</event>", f"<Handlers>{handler}</Handlers></event>", 1)
    return xml[:m.start()] + ev2 + xml[m.end():]


# Quote / quote line (native CPQ, Scene 1.2): every active main form of the entity is patched (OOB Sales + Field Service forms).
WEBRES_CLASS = "{9FDF5F91-88B1-47f4-AD53-C11EFC01A01D}"
QUOTE_LIB = "lam_/scripts/quote.js"
QUOTE_UI = {
    "quote": {
        "handler": "Lam.Quote.onLoad",
        # Studio is the landing tab; integration.js lets its buttons run the Lam.Integration commands on this form
        "hero": ("lam_qtab_studio", "Studio", "lam_qsec_studio", "lam_/html/quotestudio.html"),
        "extra_libs": ["lam_/scripts/integration.js"],
        "tabs": [
            {"name": "lam_qtab", "label": "Lam Version & Pricing", "columns": [
                ("lam_qsec_version", "Quote Version", [
                    ("lam_quoteversionid", "Quote Version ID"), ("lam_versiontype", "Version Type"), ("lam_isprimary", "Primary Version"),
                    ("lam_changesfromprevious", "Changes from Previous Version"), ("lam_approvedby", "Approved By"),
                    ("lam_approveddate", "Approved Date"), ("lam_releaseddate", "Released to Customer"),
                    ("lam_configuration", "Configuration"), ("lam_configstatus", "Configuration Check (SAP VC)"),
                    ("lam_configresult", "SAP VC Result"), ("lam_slotrequest", "Slot Request")]),
                ("lam_qsec_waterfall", "Price Waterfall", "webresource:lam_/html/pricewaterfall.html")]},
            {"name": "lam_qtab_int", "label": "Integrations", "columns": [
                ("lam_qsec_slots", "Slot Requests (Kinaxis)", "grid:lam_qslots|lam_slotrequest|lam_slotrequest_quote"),
                ("lam_qsec_log", "Integration Log (SAP VC / Kinaxis / SAP SO)", "grid:lam_qintlog|lam_integrationlog|lam_integrationlog_quote")]},
            {"name": "lam_qtab_svc", "label": "Service Contract", "columns": [
                ("lam_qsec_svc", "Service Configuration", [
                    ("lam_configuration", "Configuration"), ("effectivefrom", "Service Start"), ("effectiveto", "Service End"),
                    ("lam_contractmonths", "Contract Months"), ("paymenttermscode", "Payment Terms"), ("description", "Origin"),
                    ("lam_serviceconfig", "Configurator Input & Result")]),
                ("lam_qsec_contract", "Icertis & SAP", [
                    ("lam_icertisresult", "Icertis Terms Check"), ("lam_icertisid", "Icertis Contract"), ("lam_agreement", "Contract"),
                    ("lam_serviceorderno", "SAP Service Order"), ("lam_customerproject", "SAP Customer Project")])]},
            {"name": "lam_qtab_prop", "label": "Proposal", "columns": [
                ("lam_qsec_prop", "Customer Proposal (Deal Desk agent)", "webresource:lam_/html/proposal.html"),
                ("lam_qsec_propf", "Proposal Fields (editable before release)", [
                    ("lam_proposalstatus", "Proposal Status"), ("lam_propsummary", "Executive Summary"), ("lam_propscope", "Scope"),
                    ("lam_propvalue", "Value"), ("lam_propassumptions", "Assumptions"), ("lam_proposaldata", "Priced Snapshot (code)")])]},
            {"name": "lam_qtab_spec", "label": "Spec Responses", "columns": [
                ("lam_qsec_spec", "Customer Specification Questions (Spec Response agent)", "webresource:lam_/html/specresponses.html")]},
        ]},
    "quotedetail": {
        "handler": "Lam.QuoteLine.onLoad",
        "tabs": [
            {"name": "lam_qltab", "label": "Lam Pricing", "columns": [
                ("lam_qlsec_price", "Target -> Offered -> Final", [
                    ("lam_listprice", "List Price"), ("lam_targetprice", "Target Price"), ("lam_targetpricesource", "Target Price Source"),
                    ("lam_pricemethod", "Price Method"), ("lam_discountpct", "Discount % vs List"), ("lam_offeredprice", "Offered Price"),
                    ("lam_pricerounds", "Offered Price (Each Round)"), ("lam_finalprice", "Final Price"),
                    ("lam_overrideapprover", "Override Approver"), ("lam_pricereason", "Override Reason"),
                    ("lam_creditamount", "Credits on the Quote"), ("lam_credittype", "Credit Type")]),
                ("lam_qlsec_cfg", "Configuration & Coverage", [
                    ("lam_toolconfiguration", "Tool Configuration"), ("lam_refurbished", "Refurbished/Used"), ("lam_onsite", "Upgrade Location"),
                    ("lam_coveredtool", "Covered Tool"), ("lam_coveredquoteline", "Covered Quote Line"),
                    ("lam_commercialmodel", "Commercial Model"), ("lam_standardfeatures", "Standard Features"),
                    ("lam_optionalfeatures", "Optional Features"), ("lam_servicelevel", "Service Level"),
                    ("lam_contractpriceterms", "Contract Price Terms"), ("lam_equipmentids", "Equipment IDs")])]},
        ]},
    "lead": {
        "lib": "lam_/scripts/integration.js", "handler": None,
        "tabs": [
            {"name": "lam_ltab_mdm", "label": "New Customer Request (MDM)", "columns": [
                ("lam_lsec_req", "Request", [
                    ("lam_mdmrequestid", "Request ID"), ("companyname", "Company"), ("lam_aliases", "Aliases"),
                    ("address1_country", "Country"), ("lam_requestedby", "Requested By"), ("lam_requesteddate", "Requested Date"),
                    ("lam_requeststatus", "Request Status"), ("lam_currentapprover", "Current Approver")]),
                ("lam_lsec_checks", "MDM Checks", [
                    ("lam_duplicatecheckresult", "Duplicate Check Result"), ("lam_duplicateof", "Duplicate Of"),
                    ("lam_sanctionsresult", "Sanctions and Embargo Check"), ("parentaccountid", "Customer (Prospect / Active)")]),
                ("lam_lsec_log", "Integration Log (Informatica MDM)", "grid:lam_lintlog|lam_integrationlog|lam_integrationlog_lead")]},
        ]},
    "account": {
        "lib": "lam_/scripts/integration.js", "handler": None,
        "tabs": [
            {"name": "lam_atab_svc", "label": "Service Coverage (Account 360)", "columns": [
                ("lam_asec_cov", "Service Coverage", "webresource:lam_/html/servicecoverage.html")]},
        ]},
    "msdyn_agreement": {
        "lib": "lam_/scripts/integration.js", "handler": None,
        "tabs": [
            {"name": "lam_agtab", "label": "Lam Contract", "columns": [
                ("lam_agsec_terms", "Contract Terms", [
                    ("lam_contractnumber", "Contract Number"), ("lam_contracttype", "Contract Type"), ("lam_commercialmodel", "Commercial Model"),
                    ("lam_serviceproduct", "Service Product"), ("lam_coveredtools", "Covered Tools"), ("lam_agreedstart", "Agreed Start"),
                    ("lam_paymentterms", "Payment Terms"), ("lam_servicelevel", "Service Level"), ("lam_renewalwindowstart", "Renewal Window Start")]),
                ("lam_agsec_legal", "Icertis & SAP", [
                    ("lam_icertisid", "Icertis Contract"), ("lam_legalreview", "Legal Review"), ("lam_nonstandardclauses", "Non-standard Clauses"),
                    ("lam_signoffrequired", "Sign-off Required"), ("lam_s4contract", "SAP Service Contract"), ("lam_quote", "Source Quote")]),
                ("lam_agsec_log", "Integration Log (Icertis / SAP / Activation)", "grid:lam_agintlog|lam_integrationlog|lam_integrationlog_agreement")]},
        ]},
    # Act V: what the Field Service agents read and write, next to the agent / integration trail. The hero tabs are HTML pages that
    # run the Act V commands in place (onLoadHero hands them the form context).
    "msdyn_workorder": {
        "lib": "lam_/scripts/integration.js", "handler": "Lam.Integration.onLoadHero",
        "hero": ("lam_wotab_hero", "Overview", "lam_wosec_hero", "lam_/html/workorder.html"),
        "tabs": [
            {"name": "lam_wotab_fs", "label": "Lam Field Service", "columns": [
                ("lam_wosec_plan", "Micro-Schedule & Coverage", [
                    ("lam_schedulestatus", "Micro-Schedule Status"), ("lam_releasedby", "Released By"), ("lam_moveindate", "Customer Move-in Date"),
                    ("lam_procedureref", "Procedure"), ("lam_partshortages", "Part Shortages"), ("lam_entitlementstatus", "Entitlement Status"),
                    ("lam_billingbasis", "Billable or Entitled"), ("lam_costlimit", "Approved Cost Limit"),
                    ("lam_customerauth", "Customer Authorization"), ("lam_entitlement", "Entitlement")]),
                ("lam_wosec_agent", "Agent Actions", "grid:lam_woagent|lam_agentaction|lam_agentaction_workorder"),
                ("lam_wosec_log", "Integration Log (Kinaxis / SAP / CQ)", "grid:lam_wointlog|lam_integrationlog|lam_integrationlog_workorder")]},
        ]},
    "incident": {
        "lib": "lam_/scripts/integration.js", "handler": "Lam.Integration.onLoadHero",
        "hero": ("lam_ctab_story", "Story", "lam_csec_story", "lam_/html/alarmfix.html"),
        "tabs": [
            {"name": "lam_ctab_lam", "label": "Lam Case", "columns": [
                ("lam_csec_case", "Lam Case & Alarm", [
                    ("lam_caseid", "Lam Case ID"), ("lam_casetype", "Lam Case Type"), ("lam_urgency", "Priority (Lam)"),
                    ("lam_asset", "Tool"), ("lam_alarmid", "Tool Alarm ID"), ("lam_alarmcode", "Alarm Code"), ("lam_alarmtime", "Alarm Time (UTC)"),
                    ("lam_serviceassets", "Service Assets"), ("lam_escalation", "Escalation")]),
                ("lam_csec_agent", "Agent Actions", "grid:lam_cagent|lam_agentaction|lam_agentaction_incident"),
                ("lam_csec_log", "Integration Log (EI / SAP)", "grid:lam_cintlog|lam_integrationlog|lam_integrationlog_incident")]},
        ]},
    "msdyn_customerasset": {
        "lib": "lam_/scripts/integration.js", "handler": None,
        "tabs": [
            {"name": "lam_attab_tool", "label": "Lam Tool", "columns": [
                ("lam_atsec_tool", "Tool", [
                    ("lam_equipmentid", "Equipment ID"), ("lam_toolstatus", "Tool Status"), ("lam_exportcontrolclass", "Export Control Class"),
                    ("lam_coveragestatus", "Coverage Status"), ("lam_coveragenote", "Coverage Note"),
                    ("lam_configasmaintained", "Configuration (As Maintained)"), ("lam_installdate", "Install Date"), ("lam_warrantyend", "Warranty End")]),
                ("lam_atsec_ib", "Installed Base Change Reviews", "grid:lam_atib|lam_ibchangereview|lam_ibchangereview_asset")]},
        ]},
    "lam_warrantyclaim": {
        "lib": "lam_/scripts/integration.js", "handler": "Lam.Integration.onLoadHero",
        "hero": ("lam_wctab_hero", "Claim", "lam_wcsec_hero", "lam_/html/warranty.html"),
        # the Claim page's buttons read these through the form context, so they must be on the form
        "tabs": [
            {"name": "lam_wctab_det", "label": "Claim Details", "columns": [
                ("lam_wcsec_det", "Claim", [
                    ("lam_claimstatus", "Claim Status"), ("lam_workorder", "Work Order"), ("lam_asset", "Asset"),
                    ("lam_laborhours", "Warranty labor hours"), ("lam_parts", "Covered Parts / Serials")]),
                ("lam_wcsec_dec", "Decision", [
                    ("lam_decision", "Decision"), ("lam_decisionowner", "Decision Owner"), ("lam_cqncrid", "ComplianceQuest NCR ID"),
                    ("lam_failurecontext", "Failure Context")])]},
        ]},
    "lam_fieldchange": {
        "lib": "lam_/scripts/integration.js", "handler": "Lam.Integration.onLoadHero",
        "hero": ("lam_fctab_hero", "Campaign", "lam_fcsec_hero", "lam_/html/fieldchange.html"),
        "tabs": [
            {"name": "lam_fctab_det", "label": "Notice Details", "columns": [
                ("lam_fcsec_det", "Notice", [
                    ("lam_fcstatus", "Status"), ("lam_noticetype", "Notice Type"), ("lam_pcn", "PCN"),
                    ("lam_effectivedate", "Effective Date"), ("lam_customertiming", "Customer Timing Confirmation"), ("lam_compliancepct", "Compliance %")]),
                ("lam_fcsec_scope", "Scope", [
                    ("lam_affectedtools", "Affected Tools"), ("lam_affectedparts", "Affected Parts"), ("lam_disposition", "Disposition"),
                    ("lam_criteria", "Criteria")])]},
        ]},
}


WEBRES_ROWS = {"lam_/html/servicecoverage.html": 34}  # full-height pages; others keep the 18-row default


def webres_cell(cid, name, wrid, label="Price Waterfall", rowspan=18):
    return (f'<cell id="{{{gid("cell", cid)}}}" showlabel="false" colspan="1" rowspan="{rowspan}" auto="false" locklevel="0">'
            f'<labels><label description="{esc(label)}" languagecode="1033" /></labels>'
            f'<control id="{cid}" classid="{WEBRES_CLASS}"><parameters><Url>{name}</Url><PassParameters>true</PassParameters>'
            f'<Security>false</Security><Scrolling>auto</Scrolling><Border>false</Border><WebResourceId>{{{wrid}}}</WebResourceId>'
            f'</parameters></control></cell>')


def build_generic_tab(t, types, views, wrids):
    cols = []
    for name, label, content in t["columns"]:
        if isinstance(content, list):
            cells = [field_cell(f, l, types, None if f.startswith("lam_") else f"{f}_lam") for f, l in content if f in types]
        elif content.startswith("webresource:"):
            wr = content.split(":", 1)[1]
            cells = [webres_cell("WebResource_" + name, wr, wrids[wr], label, rowspan=WEBRES_ROWS.get(wr, 18))]
        else:
            cid, target, rel = content.split(":", 1)[1].split("|")
            cells = [grid_cell(cid, label, rel, target, views[target])]
        cols.append(section(name, label, cells))
    width = f"{100 // len(cols)}%"
    return (f'<tab name="{t["name"]}" verticallayout="true" id="{{{gid("tab", t["name"])}}}" IsUserDefined="0" expanded="true" '
            f'locklevel="0" showlabel="true"><labels><label description="{esc(t["label"])}" languagecode="1033" /></labels><columns>'
            + "".join(f'<column width="{width}"><sections>{c}</sections></column>' for c in cols) + "</columns></tab>")


def patch_generic(xml, lib, handler_fn, tabs_xml, form_key, hero_xml="", extra_libs=()):
    from provision_story import keep_story  # lazy: provision_story imports this module
    from mobile_wo import is_mobile_wo, mobile_wo_extras
    xml = keep_story(xml, _patch_generic(xml, lib, handler_fn, tabs_xml, form_key, hero_xml, extra_libs), form_key)
    # the lam_* tabs were just rebuilt: put back the phone flags and procedure feedback section made live on the mobile WO form
    return mobile_wo_extras(xml) if is_mobile_wo(form_key) else xml


def _patch_generic(xml, lib, handler_fn, tabs_xml, form_key, hero_xml="", extra_libs=()):
    xml = re.sub(r'<tab name="lam_[a-z_]+".*?</tab>(?=<tab |</tabs>)', "", xml, flags=re.S)
    xml = re.sub(r'<Library name="lam_[^"]*"[^>]*/>', "", xml)
    xml = re.sub(r'<Handler functionName="Lam\.[^"]*"[^>]*/>', "", xml)
    i = xml.find("</tab>")
    i = i + len("</tab>") if i >= 0 else xml.find("</tabs>")
    xml = xml[:i] + tabs_xml + xml[i:]
    if hero_xml:
        mt = re.search(r"<tabs(?:\s[^>]*)?>", xml)
        if mt:
            xml = xml[:mt.end()] + hero_xml + xml[mt.end():]
    if handler_fn is None:
        return xml
    lib_xml = "".join(f'<Library name="{n}" libraryUniqueId="{{{gid("lib", n)}}}" />' for n in [lib, *extra_libs])
    if "<formLibraries>" in xml:
        xml = xml.replace("</formLibraries>", lib_xml + "</formLibraries>", 1)
    elif "<formLibraries />" in xml:
        xml = xml.replace("<formLibraries />", f"<formLibraries>{lib_xml}</formLibraries>", 1)
    else:
        xml = xml.replace("</form>", f"<formLibraries>{lib_xml}</formLibraries></form>", 1)
    handler = (f'<Handler functionName="{handler_fn}" libraryName="{lib}" handlerUniqueId="{{{gid("handler", lib, form_key, "onload")}}}" '
               f'enabled="true" parameters="" passExecutionContext="true" />')
    m = re.search(r'<event name="onload"[^>]*>.*?</event>', xml, flags=re.S)
    if m:
        ev = m.group(0)
        ev2 = (ev.replace("</Handlers>", handler + "</Handlers>", 1) if "<Handlers>" in ev
               else ev.replace("<Handlers />", f"<Handlers>{handler}</Handlers>", 1) if "<Handlers />" in ev
               else ev.replace("</event>", f"<Handlers>{handler}</Handlers></event>", 1))
        return xml[:m.start()] + ev2 + xml[m.end():]
    ev = (f'<event name="onload" application="false" active="false"><Handlers>{handler}</Handlers></event>')
    if "<events>" in xml:
        return xml.replace("<events>", "<events>" + ev, 1)
    return xml.replace("</form>", f"<events>{ev}</events></form>", 1)


def patch_quote_forms(api, dry, wrids):
    for entity, cfg in QUOTE_UI.items():
        types = attr_types(api, entity)
        views = {}
        for t in cfg["tabs"]:
            for _, _, content in t["columns"]:
                if isinstance(content, str) and content.startswith("grid:"):
                    target = content.split("|")[1]
                    v = api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{target}' and querytype eq 2 and isdefault eq true", solution=False)
                    views[target] = v["value"][0]["savedqueryid"]
        tabs = "".join(build_generic_tab(t, types, views, wrids) for t in cfg["tabs"])
        hero = cfg.get("hero")
        hero_xml = build_hero_tab(wrids[hero[3]], *hero) if hero else ""
        forms = api.call("GET", f"systemforms?$select=formid,name,formxml&$filter=objecttypecode eq '{entity}' and type eq 2 and formactivationstate eq 1", solution=False)["value"]
        for f in forms:
            if not re.search(r"<tabs[\s>]", f["formxml"] or ""):
                print(f"  skipped {entity} '{f['name']}' (no tabs)")
                continue
            if is_embedded_wo(f["formid"], f["name"]):
                print(f"  skipped {entity} '{f['name']}' (embedded in the FS Mobile booking form; configured in forge, kept as is)")
                continue
            xml = patch_generic(f["formxml"], cfg.get("lib", QUOTE_LIB), cfg["handler"], tabs, f["formid"], hero_xml, cfg.get("extra_libs", ()))
            if dry:
                print(f"  [dry] {entity} '{f['name']}' {len(xml)} chars")
                continue
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml})
            add_component(api, f["formid"], 60, dry)
            print(f"  patched {entity} '{f['name']}' ({len(xml)} chars)")


def add_component(api, cid, ctype, dry):
    if dry:
        return
    api.call("POST", "AddSolutionComponent", {"ComponentId": cid, "ComponentType": ctype, "SolutionUniqueName": ps.SOLUTION,
                                              "AddRequiredComponents": False, "DoNotIncludeSubcomponents": False}, solution=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), a.dry_run)

    print("Web resources")
    names = upload_webresources(api, a.dry_run)
    for n in names:
        r = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{n}'", solution=False)
        if r and r["value"]:
            add_component(api, r["value"][0]["webresourceid"], 61, a.dry_run)

    print("Opportunity main form")
    wrids = {}
    for n in names:
        r = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{n}'", solution=False)
        if r and r["value"]:
            wrids[n] = r["value"][0]["webresourceid"]
    form = api.call("GET", f"systemforms({OPP_FORM})?$select=formxml,name", solution=False)
    views = {}
    for _, _, target, _ in INT_TAB["grids"]:
        v = api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{target}' and querytype eq 2 and isdefault eq true", solution=False)
        views[target] = v["value"][0]["savedqueryid"] if v else "00000000-0000-0000-0000-000000000000"
    xml = patch_form(form["formxml"], "lam_/scripts/opportunity.js", attr_types(api, "opportunity"), views,
                     wrids.get("lam_/html/oppoverview.html"))
    if a.dry_run:
        print(f"  [dry] form xml {len(xml)} chars")
    else:
        api.call("PATCH", f"systemforms({OPP_FORM})", {"formxml": xml})
        add_component(api, OPP_FORM, 60, a.dry_run)
        print(f"  patched '{form['name']}' ({len(xml)} chars)")

    print("Quote / quote line main forms")
    patch_quote_forms(api, a.dry_run, wrids)

    if not a.dry_run:
        api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{e}</entity>" for e in ["opportunity"] + list(QUOTE_UI))
                                        + "</entities>"
                                        "<webresources>" + "".join(f"<webresource>{{{api.call('GET', f'webresourceset?$select=webresourceid&$filter=name eq {chr(39)}{n}{chr(39)}', solution=False)['value'][0]['webresourceid']}}}</webresource>" for n in names)
                                        + "</webresources></importexportxml>"}, solution=False)
        print("Published.")


if __name__ == "__main__":
    main()
