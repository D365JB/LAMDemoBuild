"""
Provision Lam business process flows (stage gates) into the LamSales solution.

Lam's 8 opportunity stages (Research ... Ramp) become BPF stages. Gate fields per stage are BPF steps;
"required" steps block the move to the next stage (Scene 1.1 exception: gate not met).
GUIDs are deterministic (uuid5), so re-running against any org produces the same process/stage IDs.

Usage: python provision/provision_processes.py --org https://<org>.crmN.dynamics.com [--force]
  --force  deactivate, rewrite and reactivate processes that already exist
"""
import argparse
import json
import uuid
from xml.sax.saxutils import quoteattr

import provision_schema as ps

SOLUTION = "LamSales"
NS = uuid.UUID("5d0b6f1e-4c11-4b8e-9a51-1a2b3c4d5e6f")

# OOB stage categories: 0 Qualify, 1 Develop, 2 Propose, 3 Close, 4 Identify, 5 Research
STAGE_CAT = {"Research": 5, "Sizing": 4, "Resourcing": 1, "Qualification": 0, "DTOR": 1, "PTOR": 2,
             "Commercial / Negotiate": 2, "Ramp": 3, "Draft": 0, "Deal Analysis": 1, "Approval": 2, "Approved": 3}

# Which process each Lam opportunity type runs (used by load_seed and the opportunity form script)
PROCESS_FOR_TYPE = {"Strategic": "lam_strategicopportunityprocess", "Transaction": "lam_transactionopportunityprocess",
                    "Deal": "lam_dealprocess", "Volume Purchase Agreement": "lam_dealprocess"}

# (field, label, required)
PROCESSES = [
    {"uniquename": "lam_strategicopportunityprocess", "name": "Lam Strategic Opportunity", "entity": "opportunity", "order": 1,
     "description": "Strategic opportunity at a customer fab. Tool and service opportunities roll up to it (S1, S2).",
     "stages": [
         ("Research", [("parentaccountid", "Account", True), ("lam_functionallocation", "Fab", True),
                       ("lam_node", "Technology node", False), ("lam_application", "Application", False)]),
         ("Sizing", [("lam_opportunitytype", "Opportunity type", True), ("estimatedvalue", "Expected value", True),
                     ("lam_committedvolume", "Committed volume", False)]),
         ("Resourcing", [("lam_region", "Region", False), ("lam_productbu", "Business unit", False),
                         ("lam_includesservices", "Includes services", False)]),
         ("Qualification", [("estimatedclosedate", "Est. close date", False), ("closeprobability", "Probability", False)]),
         ("DTOR", [("lam_deal", "Deal", True), ("lam_approvalroute", "Approval route", False)]),
         ("PTOR", [("lam_margintarget", "Margin target %", True), ("lam_gatestatus", "Gate status / missing info", False)]),
         ("Commercial / Negotiate", [("lam_paymentterms", "Payment terms", False), ("lam_proposalid", "Proposal ID", False)]),
         ("Ramp", [("lam_bookedvalue", "Booked value", False), ("lam_bookedvolume", "Booked volume", False),
                   ("lam_remainingvolume", "Remaining volume", False)]),
     ]},
    {"uniquename": "lam_transactionopportunityprocess", "name": "Lam Transactional Opportunity", "entity": "opportunity", "order": 2,
     "description": "Tool / service / Reliant / upgrade / evaluation / software transaction, from forecast to booking (S1-S3).",
     "stages": [
         ("Research", [("parentaccountid", "Account", True), ("lam_parentopportunity", "Strategic opportunity", True),
                       ("lam_functionallocation", "Fab", False)]),
         ("Sizing", [("lam_transactiontype", "Transaction type", True), ("estimatedvalue", "Expected value", False)]),
         ("Resourcing", [("lam_shipto", "Ship-to", False), ("lam_customerrequesteddate", "Customer requested date", False)]),
         ("Qualification", [("msdyn_forecastcategory", "Forecast category", False), ("closeprobability", "Probability", False)]),
         ("DTOR", [("lam_deal", "Deal", True)]),
         ("PTOR", [("lam_committedshipdate", "Committed ship date (Kinaxis)", True), ("lam_gatestatus", "Gate status / missing info", False)]),
         ("Commercial / Negotiate", [("lam_orderreference", "Sales order (SAP)", False), ("lam_costatapproval", "Cost at approval", False)]),
         ("Ramp", [("lam_bookedvalue", "Booked value", False)]),
     ]},
    {"uniquename": "lam_dealprocess", "name": "Lam Deal", "entity": "opportunity", "order": 3,
     "description": "Deal (pricing guardrails across tools and services) from draft to approval (S1 use case 1.4, S3).",
     "stages": [
         ("Draft", [("lam_parentopportunity", "Strategic opportunity", False), ("lam_dealtype", "Deal type", True),
                    ("lam_committedvolume", "Committed volume", False)]),
         ("Deal Analysis", [("lam_costsnapshot", "Cost at deal analysis (SAP S/4)", True), ("lam_margin", "Margin %", True),
                            ("lam_discountmin", "Discount min %", False), ("lam_discountmax", "Discount max %", False)]),
         ("Approval", [("lam_approvalroute", "Approval route", True), ("lam_dealstatus", "Deal status", False)]),
         ("Approved", [("lam_approveddealvalue", "Approved deal value", True), ("lam_approvedscope", "Approved scope", False),
                       ("lam_costatapproval", "Cost at financial approval", False)]),
     ]},
]

SHORT_PROCESS_FOR_TYPE = {"Strategic": "lam_servicesstrategicprocess", "Transaction": "lam_servicestransactionprocess"}
SKIPPED_STAGES = {"Resourcing": "Qualification", "DTOR": "Commercial / Negotiate", "PTOR": "Commercial / Negotiate"}
for base in list(PROCESSES[:2]):
    PROCESSES.append({
        **base, "uniquename": SHORT_PROCESS_FOR_TYPE[next(k for k, v in PROCESS_FOR_TYPE.items() if v == base["uniquename"])],
        "name": base["name"] + " - Software and Services", "order": base["order"] + 3,
        "description": "Software and Services path: Research, Sizing, Qualification, Commercial / Negotiate, Ramp.",
        "stages": [(name, steps) for name, steps in base["stages"] if name not in SKIPPED_STAGES],
    })


def process_for_type(opportunity_type, transaction_type=None):
    if transaction_type in ("Software", "Services") and opportunity_type in SHORT_PROCESS_FOR_TYPE:
        return SHORT_PROCESS_FOR_TYPE[opportunity_type]
    return PROCESS_FOR_TYPE.get(opportunity_type)


def stage_for_process(uname, stage):
    stage = stage or "Research"
    if uname in SHORT_PROCESS_FOR_TYPE.values():
        stage = SKIPPED_STAGES.get(stage, stage)
    names = [name for name, _ in next(p for p in PROCESSES if p["uniquename"] == uname)["stages"]]
    if stage not in names:
        raise ValueError(f"Unknown stage {stage!r} for {uname}")
    return stage


def set_opportunity_process(api, oid, uname, stage):
    stage = stage_for_process(uname, stage)
    names = [name for name, _ in next(p for p in PROCESSES if p["uniquename"] == uname)["stages"]]
    path = [gid(uname, name) for name in names[:names.index(stage) + 1]]
    api.call("POST", "SetProcess", {
        "Target": {"@odata.type": "Microsoft.Dynamics.CRM.opportunity", "opportunityid": oid},
        "NewProcess": {"@odata.type": "Microsoft.Dynamics.CRM.workflow", "workflowid": gid(uname)}}, solution=False)
    es = uname + "es"
    instances = api.call("GET", f"{es}?$select=businessprocessflowinstanceid&$filter=_bpf_opportunityid_value eq {oid}",
                         solution=False)["value"]
    if len(instances) > 1:
        raise RuntimeError(f"Multiple {uname} instances on {oid}; inspect before changing stages")
    body = {"activestageid@odata.bind": f"/processstages({path[-1]})", "traversedpath": ",".join(path)}
    if instances:
        api.call("PATCH", f"{es}({instances[0]['businessprocessflowinstanceid']})", body, solution=False)
    else:
        api.call("POST", es, {**body, "bpf_opportunityid@odata.bind": f"/opportunities({oid})"}, solution=False)
    return stage

CLASS_ID = {"Lookup": "270BD3DB-D9AF-4782-9025-509E298DEC0A", "Customer": "270BD3DB-D9AF-4782-9025-509E298DEC0A",
            "Owner": "270BD3DB-D9AF-4782-9025-509E298DEC0A", "Picklist": "3EF39988-22BB-4F0B-BBBE-64B5A3748AEE",
            "State": "3EF39988-22BB-4F0B-BBBE-64B5A3748AEE", "Status": "3EF39988-22BB-4F0B-BBBE-64B5A3748AEE",
            "Money": "533B9E00-756B-4312-95A0-DC888637AC78", "Boolean": "67FAC785-CD58-4F9F-ABB3-4B7DDC6ED5ED",
            "Memo": "E0DECE4B-6FC8-4A8F-A065-082708572369", "String": "4273EDBD-AC1D-40D3-9FB2-095C621B552D",
            "DateTime": "5B773807-9FB2-42DB-97C3-7A91EFF8ADFF", "Integer": "C6D124CA-7EDA-4A60-AEA9-7FB8D318B68F",
            "Decimal": "C3EFE0C3-0EC6-42BE-8349-CBD9079DFD8E", "Double": "0D2C745A-E5A8-4C8F-BA63-C6D3BB604660"}

AQN = "Microsoft.Crm.Workflow.Activities.{}, Microsoft.Crm.Workflow, Version=6.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"
HEADER = """<?xml version="1.0" encoding="utf-8"?>
<Activity x:Class="XrmWorkflow00000000000000000000000000000000" xmlns="http://schemas.microsoft.com/netfx/2009/xaml/activities" xmlns:mcwb="clr-namespace:Microsoft.Crm.Workflow.BusinessProcessFlowActivities;assembly=Microsoft.Crm.Workflow, Version=6.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35" xmlns:mcwo="clr-namespace:Microsoft.Crm.Workflow.ObjectModel;assembly=Microsoft.Crm, Version=6.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35" xmlns:mva="clr-namespace:Microsoft.VisualBasic.Activities;assembly=System.Activities, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35" xmlns:mxs="clr-namespace:Microsoft.Xrm.Sdk;assembly=Microsoft.Xrm.Sdk, Version=6.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35" xmlns:mxswa="clr-namespace:Microsoft.Xrm.Sdk.Workflow.Activities;assembly=Microsoft.Xrm.Sdk.Workflow, Version=6.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35" xmlns:scg="clr-namespace:System.Collections.Generic;assembly=mscorlib, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089" xmlns:sco="clr-namespace:System.Collections.ObjectModel;assembly=mscorlib, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089" xmlns:srs="clr-namespace:System.Runtime.Serialization;assembly=System.Runtime.Serialization, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089" xmlns:this="clr-namespace:" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml">
  <x:Members>
    <x:Property Name="InputEntities" Type="InArgument(scg:IDictionary(x:String, mxs:Entity))" />
    <x:Property Name="CreatedEntities" Type="InArgument(scg:IDictionary(x:String, mxs:Entity))" />
  </x:Members>
  <this:XrmWorkflow00000000000000000000000000000000.InputEntities>
    <InArgument x:TypeArguments="scg:IDictionary(x:String, mxs:Entity)" />
  </this:XrmWorkflow00000000000000000000000000000000.InputEntities>
  <this:XrmWorkflow00000000000000000000000000000000.CreatedEntities>
    <InArgument x:TypeArguments="scg:IDictionary(x:String, mxs:Entity)" />
  </this:XrmWorkflow00000000000000000000000000000000.CreatedEntities>
  <mva:VisualBasic.Settings>Assembly references and imported namespaces for internal implementation</mva:VisualBasic.Settings>
  <mxswa:Workflow>
"""


def gid(*parts):
    return str(uuid.uuid5(NS, "/".join(parts)))


def slug(text):
    return "".join(c for c in text.lower() if c.isalnum())


def build(p, types):
    """Return (xaml, clientdata, stage_ids) for a process definition."""
    n = [1]

    def nxt():
        n[0] += 1
        return n[0]

    wf_id = gid(p["uniquename"])
    ent = p["entity"]
    x = [HEADER, f'    <mxswa:ActivityReference AssemblyQualifiedName="{AQN.format("EntityComposite")}" DisplayName="EntityStep1: {ent}">\n'
                 '      <mxswa:ActivityReference.Properties>\n        <sco:Collection x:TypeArguments="Variable" x:Key="Variables" />\n'
                 '        <sco:Collection x:TypeArguments="Activity" x:Key="Activities">\n']
    cd_stages, stage_ids = [], {}
    for sname, steps in p["stages"]:
        s_num, s_id = nxt(), gid(p["uniquename"], sname)
        stage_ids[sname] = s_id
        x.append(f'          <mxswa:ActivityReference AssemblyQualifiedName="{AQN.format("StageComposite")}" DisplayName={quoteattr(f"StageStep{s_num}: {slug(sname)}")}>\n'
                 '            <mxswa:ActivityReference.Properties>\n              <sco:Collection x:TypeArguments="Variable" x:Key="Variables" />\n'
                 '              <sco:Collection x:TypeArguments="Activity" x:Key="Activities">\n')
        cd_steps = []
        for field, lbl, req in steps:
            if field not in types:
                print(f"  skip step {field}: not on {ent}")
                continue
            st_num, c_num, st_id, cls = nxt(), nxt(), gid(p["uniquename"], sname, field), CLASS_ID[types[field]]
            x.append(f'                <mxswa:ActivityReference AssemblyQualifiedName="{AQN.format("StepComposite")}" DisplayName="StepStep{st_num}: {slug(lbl)}">\n'
                     '                  <mxswa:ActivityReference.Properties>\n                    <sco:Collection x:TypeArguments="Variable" x:Key="Variables" />\n'
                     '                    <sco:Collection x:TypeArguments="Activity" x:Key="Activities">\n'
                     f'                      <Sequence DisplayName="ControlStep{c_num}">\n'
                     f'                        <mcwb:Control ClassId="{cls}" ControlDisplayName="{field}" ControlId="{field}" DataFieldName="{field}" IsSystemControl="False" SystemStepType="0">\n'
                     '                          <mcwb:Control.Parameters>\n                            <InArgument x:TypeArguments="x:String">\n'
                     '                              <Literal x:TypeArguments="x:String" Value="" />\n                            </InArgument>\n'
                     '                          </mcwb:Control.Parameters>\n                        </mcwb:Control>\n                      </Sequence>\n'
                     '                    </sco:Collection>\n                    <sco:Collection x:TypeArguments="mcwo:StepLabel" x:Key="StepLabels">\n'
                     f'                      <mcwo:StepLabel Description={quoteattr(lbl)} LabelId="{st_id.upper()}" LanguageCode="1033" />\n'
                     '                    </sco:Collection>\n'
                     f'                    <x:String x:Key="ProcessStepId">{st_id.upper()}</x:String>\n'
                     f'                    <x:Boolean x:Key="IsProcessRequired">{req}</x:Boolean>\n'
                     '                  </mxswa:ActivityReference.Properties>\n                </mxswa:ActivityReference>\n')
            cd_steps.append({"__class": "StepStep:#Microsoft.Crm.Workflow.ObjectModel", "id": f"StepStep{st_num}", "description": slug(lbl),
                             "name": None, "stepLabels": {"list": [{"labelId": st_id, "languageCode": 1033, "description": lbl}]},
                             "steps": {"list": [{"__class": "ControlStep:#Microsoft.Crm.Workflow.ObjectModel", "id": f"ControlStep{c_num}",
                                                 "description": "", "name": f"Step_{c_num}", "stepLabels": {"list": []}, "controlId": field,
                                                 "classId": cls, "dataFieldName": field, "systemStepType": "None", "isSystemControl": False,
                                                 "parameters": "", "controlDisplayName": field, "isUnbound": False, "controlType": "0"}]},
                             "stepStepId": st_id, "isProcessRequired": req, "isHidden": False})
        cat = STAGE_CAT.get(sname, 1)
        x.append('              </sco:Collection>\n              <sco:Collection x:TypeArguments="mcwo:StepLabel" x:Key="StepLabels">\n'
                 f'                <mcwo:StepLabel Description={quoteattr(sname)} LabelId="{s_id.upper()}" LanguageCode="1033" />\n'
                 '              </sco:Collection>\n'
                 f'              <x:String x:Key="StageId">{s_id.upper()}</x:String>\n'
                 f'              <x:String x:Key="StageCategory">{cat}</x:String>\n'
                 '            </mxswa:ActivityReference.Properties>\n          </mxswa:ActivityReference>\n')
        cd_stages.append({"__class": "StageStep:#Microsoft.Crm.Workflow.ObjectModel", "id": f"StageStep{s_num}", "description": slug(sname),
                          "name": f"Step_{s_num}", "stepLabels": {"list": [{"labelId": s_id, "languageCode": 1033, "description": sname}]},
                          "steps": {"list": cd_steps}, "stageId": s_id, "nextStageId": None, "stageCategory": str(cat)})
    x.append('        </sco:Collection>\n        <x:Null x:Key="RelationshipName" />\n        <x:Null x:Key="AttributeName" />\n'
             '        <x:Boolean x:Key="IsClosedLoop">False</x:Boolean>\n      </mxswa:ActivityReference.Properties>\n'
             '    </mxswa:ActivityReference>\n  </mxswa:Workflow>\n</Activity>')
    cd = {"__class": "WorkflowStep:#Microsoft.Crm.Workflow.ObjectModel", "id": "WorkflowStep0", "description": p["description"],
          "name": "Step_0", "stepLabels": {"list": []},
          "steps": {"list": [{"__class": "EntityStep:#Microsoft.Crm.Workflow.ObjectModel", "id": "EntityStep1", "description": ent,
                              "name": "Step_1", "stepLabels": {"list": []}, "steps": {"list": cd_stages},
                              "relationshipName": None, "attributeName": None, "isClosedLoop": False}]},
          "primaryEntityName": ent, "nextStepIndex": str(nxt()), "isCrmUIWorkflow": True, "category": "4",
          "businessProcessType": "0", "mode": "0", "title": p["name"], "workflowEntityId": wf_id, "formId": None,
          "argumentsArray": [], "variables": [], "inputs": []}
    return "".join(x), json.dumps(cd), stage_ids


def attr_types(api, entity):
    r = api.call("GET", f"EntityDefinitions(LogicalName='{entity}')/Attributes?$select=LogicalName,AttributeType", solution=False)
    return {a["LogicalName"]: a["AttributeType"] for a in r["value"]}


def ensure_solution(api):
    pub = api.call("GET", "publishers?$select=publisherid&$filter=uniquename eq 'lamresearchdemo'", solution=False)["value"][0]
    if not api.call("GET", f"solutions?$select=solutionid&$filter=uniquename eq '{SOLUTION}'", solution=False)["value"]:
        api.call("POST", "solutions", {"uniquename": SOLUTION, "friendlyname": "Lam Sales", "version": "1.0.0.0",
                                       "description": "Lam sales processes: BPF stage gates, quote versioning, approvals. Depends on LamCore.",
                                       "publisherid@odata.bind": f"/publishers({pub['publisherid']})"}, solution=False)
        print("created solution", SOLUTION)


def provision(api, processes=None, force=False):
    ps.SOLUTION = SOLUTION
    ensure_solution(api)
    for p in PROCESSES if processes is None else processes:
        print(f"process {p['name']}")
        xaml, cd, stages = build(p, attr_types(api, p["entity"]))
        wid = gid(p["uniquename"])
        cur = api.call("GET", f"workflows?$select=workflowid,statecode&$filter=workflowid eq {wid} and type eq 1", solution=False)["value"]
        body = {"name": p["name"], "description": p["description"], "xaml": xaml, "clientdata": cd, "processorder": p["order"]}
        if cur and not force:
            print("  exists (use --force to rewrite)")
            continue
        if cur:
            if cur[0]["statecode"] == 1:
                api.call("PATCH", f"workflows({wid})", {"statecode": 0, "statuscode": 1})
            api.call("PATCH", f"workflows({wid})", body)
            print("  updated")
        else:
            api.call("POST", "workflows", {**body, "workflowid": wid, "uniquename": p["uniquename"], "category": 4, "type": 1,
                                           "primaryentity": p["entity"], "businessprocesstype": 0, "mode": 0, "scope": 4,
                                           "runas": 1, "ondemand": False, "subprocess": False})
            print("  created")
        api.call("PATCH", f"workflows({wid})", {"statecode": 1, "statuscode": 2})
        print("  activated; stages: " + ", ".join(f"{k}={v}" for k, v in stages.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    provision(ps.Api(a.org, False), force=a.force)


if __name__ == "__main__":
    main()
