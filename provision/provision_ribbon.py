"""Lam Research demo - command bar (ribbon) buttons for LamSales. Re-runnable and portable.

Exports the LamSales solution (unmanaged), writes RibbonDiffXml for each entity in RIBBONS into
customizations.xml, re-imports and publishes. The opportunity entity is added to LamSales
without subcomponents so only the ribbon diff travels with the solution.

Usage: python provision_ribbon.py --org https://<org>.crm.dynamics.com
"""
import argparse
import base64
import io
import json
import re
import time
import uuid
import zipfile

import provision_schema as ps
from provision_schema import Api
from xml.sax.saxutils import quoteattr

esc = lambda s: quoteattr(s)[1:-1]

ps.SOLUTION = "LamSales"
OPP_LIB = "$webresource:lam_/scripts/opportunity.js"
INT_LIB = "$webresource:lam_/scripts/integration.js"
QUOTE_LIB = "$webresource:lam_/scripts/quote.js"
S2_LIB = "$webresource:lam_/scripts/s2.js"

# entity -> buttons: (key, label, tooltip, library, function, enable-rule function, modern image)
BUTTONS = {
    "opportunity": [
        ("AddRecommendedServices", "Add recommended services",
         "Open the dedicated recommended-services view for opportunity 90008.",
         OPP_LIB, "Lam.Opportunity.openRecommendedServices", "Lam.Opportunity.canAddRecommendedServices", "Add"),
        ("CreateTransactions", "Create Transactional Opportunities",
         "Create Tool A, Tool B and Services opportunities under this strategic opportunity.",
         OPP_LIB, "Lam.Opportunity.createTransactions", "Lam.Opportunity.isStrategic", "New"),
        ("RequestSlot", "Request Slot (Kinaxis)",
         "Open a slot request for this transactional opportunity, pre-filled with its latest quote.",
         INT_LIB, "Lam.Integration.newSlotRequest", "Lam.Integration.isTransaction", "CalendarDays"),
        ("GetCost", "Get Cost (SAP S/4)",
         "Request current product cost from SAP S/4HANA. An approved deal is reopened if cost has moved.",
         INT_LIB, "Lam.Integration.getCost", "Lam.Integration.isDeal", "Refresh"),
        ("SubmitDeal", "Submit for Approval",
         "Route this deal to only the approvers whose approval rules fire (Power Automate Approvals).",
         INT_LIB, "Lam.Integration.submitDeal", "Lam.Integration.canSubmitDeal", "Send"),
        # Scenario 2 record pages (Phase 1 rework of the Scenario 2 console)
        ("S2DealRules", "Rules & Revisions",
         "Quote revisions on this deal next to the guardrail tolerances, material-change rules, the approval trail and the rules in force.",
         S2_LIB, "Lam.S2.openDealRules", "Lam.S2.isDeal", "CheckList"),
        ("S2NetToolReq", "Net Tool Requirement",
         "Tool requirement by quarter, application, node and fab, net of tools reused through Reliant opportunities.",
         S2_LIB, "Lam.S2.openNetToolReq", "Lam.S2.isStrategic", "CalendarDays"),
        ("S2Measures", "Scenario 2 Measures",
         "Scenario 2 variants: flow, configuration and measures.",
         S2_LIB, "Lam.S2.openMeasures", "Lam.S2.isStrategic", "Settings"),
        # Upgrades / Evaluation / Software from the opportunity: see the "Scenario 2" modern command in MODERN_COMMANDS.
    ],
    "lam_slotrequest": [
        ("SubmitSlot", "Submit to Kinaxis",
         "Submit this slot request to Kinaxis. The committed ship date and SAP sales order come back automatically.",
         INT_LIB, "Lam.Integration.submitSlot", "Lam.Integration.canSubmitSlot", "Send"),
    ],
    "quote": [
        ("RecommendedServices", "Recommended services",
         "Open the 400161 recommended-services removal view.",
         QUOTE_LIB, "Lam.Quote.openRecommendedServices", "Lam.Quote.canRecommendedServices", "Link"),
        ("ValidateConfig", "Validate Config (SAP VC)",
         "Check this configuration against SAP Variant Configuration rules. Invalid configurations hold the quote.",
         INT_LIB, "Lam.Integration.validateConfig", "Lam.Integration.isQuoteSaved", "CheckList"),
        ("NewVersion", "New Version",
         "Copy this quote and its lines into the next quote version (for example 400123_v3 -> 400123_v4).",
         QUOTE_LIB, "Lam.Quote.newVersion", "Lam.Quote.isSaved", "Copy"),
        ("SetPrimary", "Set as Primary",
         "Make this version the primary quote for its opportunity.",
         QUOTE_LIB, "Lam.Quote.setPrimary", "Lam.Quote.canSetPrimary", "Favorite"),
        ("SubmitRevision", "Submit Revision",
         "Compare this revision with the approved version. Inside the approved guardrails it is auto re-approved; "
         "otherwise only the affected approvers are asked.",
         INT_LIB, "Lam.Integration.submitRevision", "Lam.Integration.canSubmitRevision", "Send"),
        ("ConfigureService", "Configure Service",
         "Choose features, start date, co-terminus, payment terms and clauses; the Service Contract Engine prices each tool, "
         "checks terms in Icertis and the Deal Desk agent summarises the approval path.",
         INT_LIB, "Lam.Integration.configureService", "Lam.Integration.canConfigureService", "Settings"),
        ("AcceptService", "Accept & Send to Icertis",
         "Record customer acceptance of the approved deal: Icertis assembles and e-signs the contract, SAP creates the service order.",
         INT_LIB, "Lam.Integration.acceptService", "Lam.Integration.canAcceptService", "Accept"),
        ("S2RefurbUpgrade", "Refurb / Upgrade",
         "Reliant or upgrade facts for this quote, the slot request to Kinaxis, the SAP order and the rules applied.",
         S2_LIB, "Lam.S2.openRefurbUpgrade", "Lam.S2.isRefurbUpgradeQuote", "Settings"),
        ("S2AsMaintained", "As-maintained 3D",
         "Open the quoted tool's as-maintained 3D view with the proposed upgrades shown (fits / locked).",
         S2_LIB, "Lam.S2.openAsMaintained", "Lam.S2.isUpgradeQuote", "Search"),
        ("S2SoftwareQuote", "Software",
         "Software opportunity: discount tier approval, legal review, PO intake, SAP order, license keys, entitlement and renewal.",
         S2_LIB, "Lam.S2.openSoftwareQuote", "Lam.S2.isSoftwareQuote", "CheckList"),
    ],
    "msdyn_agreement": [
        ("ActivateContract", "Activate Contract",
         "Activate this contract: create entitlements per tool and mark the installed tools as covered.",
         INT_LIB, "Lam.Integration.activateContract", "Lam.Integration.canActivateContract", "Accept"),
        ("GenerateRenewal", "Generate Renewal",
         "Renewal window is open: size the renewal from tool health and usage, price it from the customer price list "
         "with the escalator, and create the renewal deal, CID and quote with an approval price band.",
         INT_LIB, "Lam.Integration.generateRenewal", "Lam.Integration.canGenerateRenewal", "Refresh"),
    ],
    "lam_booking": [
        ("RunIntake", "Run PO Intake Agent",
         "Extract, validate and book this purchase order touchlessly; exceptions are held with a task for the right owner.",
         INT_LIB, "Lam.Integration.runPoIntake", "Lam.Integration.canRunPoIntake", "Robot"),
        ("S2SoftwareBooking", "Software",
         "Software opportunity for this PO: why it is held, legal review, tier approval, SAP order, license keys, entitlement and renewal.",
         S2_LIB, "Lam.S2.openSoftwareBooking", "Lam.S2.isSoftwareBooking", "CheckList"),
    ],
    # The Bookings grid command is a modern command (see MODERN_COMMANDS): the classic grid button never reached the
    # Unified Interface command bar.
    "email": [
        ("RunSparesIntake", "Run Spares Intake Agent",
         "Read the selected spares emails in received order: match the sender, "
         "extract lines, resolve parts, apply the entitlement, create the case and the order, and hand off to SAP. Exceptions become tasks.",
         INT_LIB, "Lam.Integration.runSparesIntakeGrid", "Lam.Integration.isEmailSelection", "Robot", "grid"),
    ],
    # Email lists render with the Activity command bar in Unified Interface, which ignores classic RibbonDiff buttons.
    # The grid command for that bar is a modern command: see MODERN_COMMANDS.
    "lead": [
        ("SubmitMdm", "Submit to MDM",
         "Send this new customer request to Informatica MDM: duplicate check on name and aliases, then denied-party screening.",
         INT_LIB, "Lam.Integration.submitMdm", "Lam.Integration.canSubmitMdm", "Send"),
        ("ActivateMdm", "Activate Customer (MDM)",
         "Activate the prospect in MDM and create the SAP sold-to. Purchase orders held for this customer are re-run automatically.",
         INT_LIB, "Lam.Integration.activateMdm", "Lam.Integration.canActivateMdm", "Accept"),
    ],
    # Act V: Field Service agents
    "msdyn_workorder": [
        ("BuildMicroSchedule", "Build Micro-Schedule",
         "Field Service Agent: turn the install procedure into sequenced service tasks using kit supply (Kinaxis), step dependencies "
         "and the customer move-in date. Re-run after a date change to get a re-plan proposal.",
         INT_LIB, "Lam.Integration.buildMicroSchedule", "Lam.Integration.canBuildMicroSchedule", "CalendarDays"),
        ("ReleaseSchedule", "Release Schedule",
         "Release the reviewed micro-schedule: phase work orders, crew shift bookings and the field parts request.",
         INT_LIB, "Lam.Integration.releaseSchedule", "Lam.Integration.canReleaseSchedule", "Send"),
        ("AcceptWO", "Accept & Schedule",
         "Accept the proposed work order: pick the engineer by skill, export control, fab badge, availability and first-time-fix, "
         "book the cobot if the procedure needs it and request the parts.",
         INT_LIB, "Lam.Integration.acceptWo", "Lam.Integration.canAcceptWo", "Accept"),
        ("RecordCustomerPO", "Record Customer PO",
         "The customer authorised the estimate: record the PO, set the cost limit and schedule the visit.",
         INT_LIB, "Lam.Integration.recordCustomerPo", "Lam.Integration.canRecordCustomerPo", "Money"),
        ("ScopeChange", "Report Scope Change",
         "Engineer found more work on site: re-estimate; over the authorised limit it goes to the Service Manager and the customer.",
         INT_LIB, "Lam.Integration.scopeChange", "Lam.Integration.canScopeChange", "Edit"),
        ("Debrief", "Complete & Debrief",
         "Complete the visit: installed base change review, CQ failure record, SAP service confirmation and a knowledge article draft.",
         INT_LIB, "Lam.Integration.debrief", "Lam.Integration.canDebrief", "CheckList"),
    ],
    "incident": [
        ("ProposeWO", "Troubleshoot & Propose WO",
         "Troubleshooter and WO Generation agents: match knowledge for this tool, check entitlement on the event date, "
         "and propose the work order with tasks, parts and safety requirements.",
         INT_LIB, "Lam.Integration.proposeWo", "Lam.Integration.canProposeWo", "Robot"),
    ],
    "msdyn_customerasset": [
        ("SimulateAlarm", "Simulate EI Alarm",
         "Send an Equipment Intelligence alarm (and its duplicate) for this tool, as the EI server would.",
         INT_LIB, "Lam.Integration.simulateAlarm", "Lam.Integration.canSimulateAlarm", "Warning"),
    ],
    "lam_warrantyclaim": [
        ("ValidateClaim", "Validate Claim",
         "Field Service Agent: validate the claim against the WO, parts life and entitlement; raise the ComplianceQuest NCR.",
         INT_LIB, "Lam.Integration.validateClaim", "Lam.Integration.canValidateClaim", "CheckList"),
    ],
}


def ribbon_diff(entity, buttons):
    actions, commands, rules, locs = [], [], [], []
    for seq, (key, label, tip, lib, func, enable, image, *kind) in enumerate(buttons, start=5):
        p = f"lam.{entity}.{key}"
        grid = kind == ["grid"]
        loc = (f"Mscrm.HomepageGrid.{entity}.MainTab.Management.Controls._children" if grid
               else f"Mscrm.Form.{entity}.MainTab.Save.Controls._children")
        params = ('<CrmParameter Value="SelectedControlSelectedItemIds" /><CrmParameter Value="SelectedControl" />' if grid
                  else '<CrmParameter Value="PrimaryControl" />')
        rparams = ('<CrmParameter Value="SelectedControlSelectedItemIds" /><CrmParameter Value="SelectedEntityTypeName" />' if grid
                   else '<CrmParameter Value="PrimaryControl" />')
        # Unified Interface hides grid commands without a selection-count rule as soon as rows are selected
        selrule = '\n        <SelectionCountRule AppliesTo="SelectedEntity" Minimum="1" />' if grid else ""
        actions.append(f"""
    <CustomAction Id="{p}.CustomAction" Location="{loc}" Sequence="{seq}">
      <CommandUIDefinition>
        <Button Id="{p}.Button" Command="{p}.Command" LabelText="$LocLabels:{p}.Label" ToolTipTitle="$LocLabels:{p}.Label"
                ToolTipDescription="$LocLabels:{p}.Tip" ModernImage="{image}" TemplateAlias="o1" Sequence="{seq}" />
      </CommandUIDefinition>
    </CustomAction>""")
        commands.append(f"""
    <CommandDefinition Id="{p}.Command">
      <EnableRules><EnableRule Id="{p}.EnableRule" /></EnableRules>
      <DisplayRules />
      <Actions>
        <JavaScriptFunction Library="{lib}" FunctionName="{func}">{params}</JavaScriptFunction>
      </Actions>
    </CommandDefinition>""")
        rules.append(f"""
      <EnableRule Id="{p}.EnableRule">{selrule}
        <CustomRule Library="{lib}" FunctionName="{enable}" Default="false">{rparams}</CustomRule>
      </EnableRule>""")
        locs.append(f"""
    <LocLabel Id="{p}.Label"><Titles><Title description="{esc(label)}" languagecode="1033" /></Titles></LocLabel>
    <LocLabel Id="{p}.Tip"><Titles><Title description="{esc(tip)}" languagecode="1033" /></Titles></LocLabel>""")
    return (f"<RibbonDiffXml>\n  <CustomActions>{''.join(actions)}\n  </CustomActions>\n"
            f"  <Templates>\n    <RibbonTemplates Id=\"Mscrm.Templates\" />\n  </Templates>\n"
            f"  <CommandDefinitions>{''.join(commands)}\n  </CommandDefinitions>\n"
            f"  <RuleDefinitions>\n    <TabDisplayRules />\n    <DisplayRules />\n    <EnableRules>{''.join(rules)}\n    </EnableRules>\n  </RuleDefinitions>\n"
            f"  <LocLabels>{''.join(locs)}\n  </LocLabels>\n</RibbonDiffXml>")


RIBBONS = {entity: ribbon_diff(entity, b) for entity, b in BUTTONS.items()}


# Modern commands (appaction) for command bars that ignore classic RibbonDiff buttons.
# Parameter types: 24 = SelectedControlSelectedItemReferences, 12 = SelectedControl.
MODERN_COMMANDS = [
    {"uniquename": "lam_activitypointer_runsparesintake", "entity": "activitypointer", "location": 1,
     "label": "Run Spares Intake Agent",
     "tip": "Read the selected spares emails (or every open spares email when none are selected) in received order: match the sender, "
            "extract lines, resolve parts, apply the entitlement, create the case and the order, and hand off to SAP. Exceptions become tasks.",
     "webresource": "lam_/scripts/integration.js", "function": "Lam.Integration.runSparesIntakeGrid",
     "params": [{"type": 24, "value": None}, {"type": 12, "value": None}], "icon": "$webresource:lam_/icons/bot.svg", "sequence": 5,
     # Without a selection-count rule the grid hides the command as soon as rows are selected.
     # Custom rules are reserved for first-party solutions, so link the platform's own rule.
     "rule": "msdyn_Mscrm.SelectionCountAtLeastOne!0"},
    {"uniquename": "lam_lam_booking_runpointake", "entity": "lam_booking", "location": 1,
     "label": "Run PO Intake Agent",
     "tip": "Send the selected purchase orders to the PO Intake Agent: extract, validate and book; exceptions are held with a task for the right owner.",
     "webresource": "lam_/scripts/integration.js", "function": "Lam.Integration.runPoIntakeGrid",
     "params": [{"type": 24, "value": None}, {"type": 12, "value": None}], "icon": "$webresource:lam_/icons/bot.svg", "sequence": 5,
     "rule": "msdyn_Mscrm.SelectionCountAtLeastOne!0"},
]
# Modern commands are per app: the Bookings list is also opened from Sales Hub.
MODERN_COMMANDS.append(dict(MODERN_COMMANDS[-1], uniquename="lam_lam_booking_runpointake_saleshub", app="msdynce_saleshub"))
# The selection rule hides the command on an unselected list, which looked like it had disappeared. These twins
# show only when nothing is selected, so one "Run PO Intake Agent" is always on the bar.
# Grid commands with no rule at all never render here, so every grid command links a platform rule.
for _app, _suffix in (("lam_demo", ""), ("msdynce_saleshub", "_saleshub")):
    MODERN_COMMANDS.append(dict(MODERN_COMMANDS[1], uniquename="lam_lam_booking_runpointake_none" + _suffix, app=_app,
                                rule="msdyn_Mscrm.SelectionCountNoneOrOutlook!0",
                                tip="Select purchase orders in the list to send them to the PO Intake Agent."))
# Bookings list -> back to the HTML PO Intake Board (always visible, no selection needed)
MODERN_COMMANDS.append({"uniquename": "lam_lam_booking_viewintakeboard", "entity": "lam_booking", "location": 1,
                        "label": "View Intake Board", "tip": "Switch back to the PO Intake Board.",
                        "webresource": "lam_/scripts/s2.js", "function": "Lam.S2.openIntakeBoard", "params": [],
                        "icon": "$webresource:lam_/icons/bot.svg", "sequence": 6, "rule": "msdyn_Mscrm.NotOffline!0"})
MODERN_COMMANDS.append(dict(MODERN_COMMANDS[-1], uniquename="lam_lam_booking_viewintakeboard_saleshub", app="msdynce_saleshub"))
# Opportunity form -> Scenario 2 page for the opportunity's transaction type. New classic opportunity buttons
# (Upgrades / Evaluation / Software) never reached the Unified Interface command bar, and modern commands can only
# link platform rules, so one command routes by type in Lam.S2.openOppScenario2. Location 0 = form, parameter 5 = PrimaryControl.
for _app, _suffix in (("lam_demo", ""), ("msdynce_saleshub", "_saleshub")):
    MODERN_COMMANDS.append({"uniquename": "lam_opportunity_scenario2" + _suffix, "app": _app, "entity": "opportunity", "location": 0,
                            "label": "Scenario 2",
                            "tip": "Open this opportunity's Scenario 2 page: Upgrades (Upgrade), Evaluation (Evaluation), Software (Software), "
                                   "Refurb / Upgrade (Reliant), Rules & Revisions (deal) or Net Tool Requirement (strategic).",
                            "webresource": "lam_/scripts/s2.js", "function": "Lam.S2.openOppScenario2", "params": [{"type": 5, "value": None}],
                            "icon": "$webresource:lam_/icons/entity/commandcenter.svg", "sequence": 12, "rule": "msdyn_Mscrm.FormStateNotNew!0"})


def ensure_modern_commands(api):
    for c in MODERN_COMMANDS:
        app = api.call("GET", f"appmodules?$select=appmoduleid&$filter=uniquename eq '{c.get('app', 'lam_demo')}'",
                       solution=False)["value"][0]["appmoduleid"]
        ent = api.call("GET", f"entities?$select=entityid&$filter=logicalname eq '{c['entity']}'", solution=False)["value"][0]["entityid"]
        wr = api.call("GET", f"webresourceset?$select=webresourceid&$filter=name eq '{c['webresource']}'", solution=False)["value"][0]["webresourceid"]
        body = {
            "name": c["uniquename"], "buttonlabeltext": c["label"], "buttontooltiptitle": c["label"], "buttontooltipdescription": c["tip"],
            "buttonaccessibilitytext": c["label"], "context": 1, "contextvalue": c["entity"], "location": c["location"], "type": 0, "sequence": c["sequence"],
            "fonticon": c["icon"], "visibilitytype": 0, "hidden": False, "isdisabled": False, "onclickeventtype": 2,
            "onclickeventjavascriptfunctionname": c["function"], "onclickeventjavascriptparameters": json.dumps(c["params"]),
            "OnClickEventJavaScriptWebResourceId@odata.bind": f"/webresourceset({wr})",
            "ContextEntity@odata.bind": f"/entities({ent})", "AppModuleId@odata.bind": f"/appmodules({app})",
        }
        found = api.call("GET", f"appactions?$select=appactionid&$filter=uniquename eq '{c['uniquename']}'", solution=False)["value"]
        if c.get("rule"):
            body["visibilitytype"] = 2
        if found:
            aid = found[0]["appactionid"]
            api.call("PATCH", f"appactions({aid})", body)
        else:
            api.call("POST", "appactions", dict(body, uniquename=c["uniquename"]))
            aid = api.call("GET", f"appactions?$select=appactionid&$filter=uniquename eq '{c['uniquename']}'", solution=False)["value"][0]["appactionid"]
        if c.get("rule"):
            rid = api.call("GET", f"appactionrules?$select=appactionruleid&$filter=uniquename eq '{c['rule']}'", solution=False)["value"][0]["appactionruleid"]
            linked = api.call("GET", f"appactions({aid})/appaction_appactionrule_classicrules?$select=appactionruleid", solution=False)["value"]
            if not any(x["appactionruleid"] == rid for x in linked):
                api.call("POST", f"appactions({aid})/appaction_appactionrule_classicrules/$ref",
                         {"@odata.id": f"{api.base}appactionrules({rid})"}, solution=False)
        print(f"  modern command -> {c['entity']}: {c['label']}")


def ensure_entity_in_solution(api, entity):
    meta = api.call("GET", f"EntityDefinitions(LogicalName='{entity}')?$select=MetadataId", solution=False)
    api.call("POST", "AddSolutionComponent", {"ComponentId": meta["MetadataId"], "ComponentType": 1, "SolutionUniqueName": ps.SOLUTION,
                                              "AddRequiredComponents": False, "DoNotIncludeSubcomponents": True}, solution=False)


def inject(cust, entity, diff):
    # Case-sensitive on purpose: the outer </Entity> must not match the inner <EntityInfo><entity> close tag
    m = re.search(r"<Entity>\s*<Name[^>]*>(?i:" + entity + r")</Name>.*?</Entity>", cust, flags=re.S)
    if not m:
        raise RuntimeError(f"entity {entity} not found in customizations.xml")
    block = m.group(0)
    if re.search(r"<RibbonDiffXml\s*/>|<RibbonDiffXml>.*?</RibbonDiffXml>", block, flags=re.S):
        new = re.sub(r"<RibbonDiffXml\s*/>|<RibbonDiffXml>.*?</RibbonDiffXml>", lambda _: diff, block, count=1, flags=re.S)
    else:
        new = block.replace("</Entity>", diff + "</Entity>", 1)
    return cust[:m.start()] + new + cust[m.end():]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)

    for ent in RIBBONS:
        ensure_entity_in_solution(api, ent)
    print("Exporting LamSales...")
    r = api.call("POST", "ExportSolution", {"SolutionName": ps.SOLUTION, "Managed": False}, solution=False)
    src = zipfile.ZipFile(io.BytesIO(base64.b64decode(r["ExportSolutionFile"])))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "customizations.xml":
                cust = data.decode("utf-8-sig")
                for ent, diff in RIBBONS.items():
                    cust = inject(cust, ent, diff)
                    print(f"  ribbon diff -> {ent}")
                data = cust.encode("utf-8")
            dst.writestr(item, data)
    print("Importing...")
    job = str(uuid.uuid4())
    try:
        api.call("POST", "ImportSolution", {"CustomizationFile": base64.b64encode(out.getvalue()).decode(), "OverwriteUnmanagedCustomizations": True,
                                            "PublishWorkflows": True, "ImportJobId": job}, solution=False)
    except RuntimeError as e:
        # A client timeout makes the caller retry with the same job id; the first import keeps running server-side.
        if "duplicate import job id" not in str(e):
            raise
        print("  import still running server-side; waiting for the job...")
    for _ in range(120):
        j = api.call("GET", f"importjobs({job})?$select=progress,completedon", solution=False)
        if j.get("completedon"):
            break
        time.sleep(10)
    print(f"  import job {job}: progress {j.get('progress')}")
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{e}</entity>" for e in RIBBONS)
                                    + "</entities></importexportxml>"}, solution=False)
    print("Published.")
    ensure_modern_commands(api)


if __name__ == "__main__":
    main()
