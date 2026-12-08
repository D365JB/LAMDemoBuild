"""Cross-cutting POC non-functionals (package `cross`, scenes C.1-C.5) - idempotent.

  security : child BU + restricted role + application-user persona + column (field) security on cost/margin/export fields
  agent    : lam_agentaction.lam_actingfor (the user an agent acted for)
  audit    : Dataverse table auditing on entitlement / approval / quote / sign-off / IB / integration / agent tables
  charts   : system charts + "Lam POC Measures (S1-S5)" dashboard (added to the Lam Demo app)
  share    : record shares for the persona (same as seed_ext/cross.py, re-run after a reset)

    python provision/gap_cross.py --org https://forge-lam.crm.dynamics.com [--only security,agent,audit,charts,share]
Field security is cleared for every user in the root business unit (its default team is a profile member), so only the
demo persona in the child business unit "Lam Sales - Restricted (demo)" loses the secured columns. Admins bypass it.
"""
import argparse
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provision_schema as ps  # noqa: E402
from provision_schema import Api, label  # noqa: E402

ps.SOLUTION = "LamSales"
APP_ID = "3a038ca4-194d-51e9-9ef4-2d3c08da98a2"
PERSONA_APPID = "e6c2fbf3-1eb5-47cf-b83b-6eb247033002"
CHILD_BU = "Lam Sales - Restricted (demo)"
ROLE = "Lam Restricted Sales - no export-controlled"
FSP = "Lam Cost, Margin and Export-Controlled (cleared)"
DASH = "Lam POC Measures (S1-S5)"

SECURED = {
    "product": ["lam_unitcost", "lam_unitcostlow", "lam_unitcosthigh", "lam_traderestriction"],
    "quotedetail": ["lam_linecost"],
    "opportunity": ["lam_margin", "lam_costatapproval", "lam_costsnapshot", "lam_costdifference"],
    "msdyn_customerasset": ["lam_exportcontrolclass"],
    "knowledgearticle": ["lam_exportcontrolclass"],
    "lam_integrationlog": ["lam_request", "lam_response"],
}
# privilege -> depth. Basic = own + shared records only; Global = reference data.
PRIVS = {**{f"prvRead{e}": "Basic" for e in ["Account", "Contact", "Opportunity", "Quote", "Order", "Invoice", "Incident",
                                             "KnowledgeArticle", "lam_booking", "msdyn_agreement", "msdyn_workorder"]},
         **{f"prvRead{e}": "Global" for e in ["Product", "TransactionCurrency", "User",
                                              "BusinessUnit", "Organization", "Team", "msdyn_customerasset",
                                              "msdyn_functionallocation", "Subject"]},
         **{p: "Basic" for p in ["prvCreatelam_integrationlog", "prvReadlam_integrationlog",
                                 "prvReadlam_agentaction", "prvCreatelam_agentaction", "prvWritelam_agentaction",
                                 "prvAppendlam_agentaction", "prvAppendlam_integrationlog", "prvReadAsyncOperation"]},
         **{p: "Basic" for p in ["prvAppendToAccount", "prvAppendToOpportunity", "prvAppendToQuote", "prvAppendToIncident"]}}
# integration log is org-owned (read is all-or-nothing and Create needs Read), so the persona keeps row read but loses write, and the
# raw SAP/Kinaxis request/response payload columns are column-secured. SUBMIT_FSP lets the persona create a request it can't read back.
REVOKE = ["prvWritelam_integrationlog"]
SUBMIT_FSP = "Lam Integration payloads - submit only (restricted)"
SUBMIT_PERMS = {("lam_integrationlog", "lam_request"): (0, 4, 0), ("lam_integrationlog", "lam_response"): (0, 0, 0)}
AUDIT_TABLES = ["lam_agentaction", "lam_integrationlog", "incident", "quote", "quotedetail", "entitlement", "opportunity",
                "salesorder", "salesorderdetail", "lam_booking", "msdyn_workorder", "msdyn_customerasset", "msdyn_agreement",
                "knowledgearticle", "product",
                # Scenario 5 (POC 9.7): approvals, IB changes and claims must be auditable
                "lam_ibchangereview", "lam_warrantyclaim", "lam_fieldchange", "lam_wocharge"]

PIE = ('<Chart Palette="None" PaletteCustomColors="16,124,16; 0,120,212; 202,80,16; 135,100,184; 196,49,75; 0,153,188; 255,185,0; 118,118,118;">'
       '<Series><Series ShadowOffset="0" IsValueShownAsLabel="true" Font="{0}, 9.5px" LabelForeColor="59, 59, 59" '
       'CustomProperties="PieLabelStyle=Inside, PieDrawingStyle=Default" ChartType="pie"><SmartLabelStyle Enabled="True" /></Series></Series>'
       '<ChartAreas><ChartArea><Area3DStyle Enable3D="false" /></ChartArea></ChartAreas><Legends><Legend Alignment="Center" LegendStyle="Table" '
       'Docking="right" Font="{0}, 11px" ShadowColor="0, 0, 0, 0" ForeColor="59, 59, 59" /></Legends><Titles><Title Alignment="TopLeft" '
       'DockingOffset="-3" Font="{0}, 13px" ForeColor="0, 0, 0" /></Titles></Chart>')
BAR = ('<Chart Palette="None" PaletteCustomColors="0,120,212; 16,124,16; 202,80,16; 135,100,184; 196,49,75; 0,153,188;"><Series>'
       '<Series ChartType="Bar" IsValueShownAsLabel="True" Font="{0}, 9.5px" LabelForeColor="59, 59, 59" '
       'CustomProperties="PointWidth=0.75, MaxPixelPointWidth=40"></Series></Series><ChartAreas><ChartArea BorderColor="White" '
       'BorderDashStyle="Solid"><AxisY LabelAutoFitMinFontSize="8" TitleForeColor="59, 59, 59" TitleFont="{0}, 10.5px" LineColor="165, 172, 181" '
       'IntervalAutoMode="VariableCount"><MajorGrid LineColor="239, 242, 246" /><MajorTickMark LineColor="165, 172, 181" /><LabelStyle '
       'Font="{0}, 10.5px" ForeColor="59, 59, 59" /></AxisY><AxisX LabelAutoFitMinFontSize="8" TitleForeColor="59, 59, 59" TitleFont="{0}, 10.5px" '
       'LineColor="165, 172, 181" IntervalAutoMode="VariableCount"><MajorTickMark LineColor="165, 172, 181" /><MajorGrid LineColor="Transparent" />'
       '<LabelStyle Font="{0}, 10.5px" ForeColor="59, 59, 59" /></AxisX></ChartArea></ChartAreas><Titles><Title Alignment="TopLeft" '
       'DockingOffset="-3" Font="{0}, 13px" ForeColor="0, 0, 0"></Title></Titles></Chart>')
# (name, entity, group-by column, kind, description)
CHARTS = [
    ("Lam POC - Integration calls by outcome", "lam_integrationlog", "lam_logstatus", PIE, "Completed / Retrying / Failed (held) across SAP, Kinaxis, Icertis and agents"),
    ("Lam POC - Integration calls by system", "lam_integrationlog", "lam_system", BAR, "Volume per external system and agent"),
    ("Lam POC - Agent decisions by human outcome", "lam_agentaction", "lam_humandecision", PIE, "Touchless vs accepted / modified / rejected (mandatory vs avoidable human decisions)"),
    ("Lam POC - Agent actions by agent", "lam_agentaction", "lam_agent", BAR, "Every AI decision, by agent"),
    ("Lam POC - PO intake by booking status", "lam_booking", "lam_bookingstatus", PIE, "Received / validating / held / booked / released / rejected"),
    ("Lam POC - Cases by Lam case type", "incident", "lam_casetype", BAR, "Spares, alarms, field parts, requests"),
]


class Prov:
    def __init__(self, org):
        self.api = Api(org, False)

    def q(self, path):
        return self.api.call("GET", path, solution=False).get("value", [])

    def one(self, path):
        r = self.q(path)
        return r[0] if r else None

    # ------------------------------------------------------------------ security
    def root_bu(self):
        return self.one("businessunits?$select=businessunitid&$filter=_parentbusinessunitid_value eq null")["businessunitid"]

    def child_bu(self):
        root = self.root_bu()
        b = self.one(f"businessunits?$select=businessunitid&$filter=name eq '{CHILD_BU}'")
        if b:
            return root, b["businessunitid"]
        bid = self.api.call("POST", "businessunits?$select=businessunitid", {
            "name": CHILD_BU, "description": "Demo persona BU for the POC security scene (C.1). Users here are NOT in the field-security cleared team.",
            "parentbusinessunitid@odata.bind": f"/businessunits({root})"}, solution=False, prefer=True)["businessunitid"]
        print("  created BU", CHILD_BU)
        return root, bid

    def role(self, root, child):
        r = self.one(f"roles?$select=roleid&$filter=name eq '{ROLE}' and _businessunitid_value eq {root}")
        if not r:
            rid = self.api.call("POST", "roles?$select=roleid", {"name": ROLE, "description":
                                "POC C.1: sales user without export-controlled / cost access. Reads only own and shared customer records; "
                                "cost, margin and export-control columns are secured.",
                                "businessunitid@odata.bind": f"/businessunits({root})"}, prefer=True)["roleid"]
            print("  created role", ROLE)
        else:
            rid = r["roleid"]
        have = {p["name"] for p in self.q(f"roles({rid})/roleprivileges_association?$select=name")}
        want = []
        for name, depth in PRIVS.items():
            if name in have:
                continue
            p = self.one(f"privileges?$select=privilegeid,canbebasic,canbeglobal&$filter=name eq '{name}'")
            if not p:
                print("  (no privilege", name, ")")
                continue
            if depth == "Basic" and not p["canbebasic"]:
                depth = "Global"  # organisation-owned table (e.g. integration log)
            want.append({"PrivilegeId": p["privilegeid"], "Depth": depth, "BusinessUnitId": root, "PrivilegeName": name})
        if want:
            self.api.call("POST", f"roles({rid})/Microsoft.Dynamics.CRM.AddPrivilegesRole", {"Privileges": want}, solution=False)
            print(f"  added {len(want)} privileges")
        ids = {p["name"]: p["privilegeid"] for p in self.q(f"roles({rid})/roleprivileges_association?$select=name,privilegeid")}
        for name in REVOKE:
            if name in ids:
                self.api.call("DELETE", f"roles({rid})/roleprivileges_association({ids[name]})/$ref", solution=False)
                print("  revoked", name)
        child_role = self.one(f"roles?$select=roleid&$filter=_parentrootroleid_value eq {rid} and _businessunitid_value eq {child}")
        return rid, child_role["roleid"]

    def persona(self, child, child_role):
        u = self.one(f"systemusers?$select=systemuserid,fullname,_businessunitid_value&$filter=applicationid eq {PERSONA_APPID}")
        if not u:
            uid = self.api.call("POST", "systemusers?$select=systemuserid", {
                "applicationid": PERSONA_APPID, "firstname": "Riley", "lastname": "Chen (Restricted Sales persona)",
                "internalemailaddress": "restricted.sales.persona@lam-demo.invalid",
                "businessunitid@odata.bind": f"/businessunits({child})"}, solution=False, prefer=True)["systemuserid"]
            print("  created persona app user", uid)
        else:
            uid = u["systemuserid"]
            if u["_businessunitid_value"] != child:
                self.api.call("PATCH", f"systemusers({uid})", {"businessunitid@odata.bind": f"/businessunits({child})"}, solution=False)
        roles = {r["roleid"] for r in self.q(f"systemusers({uid})/systemuserroles_association?$select=roleid")}
        if child_role not in roles:
            self.api.call("POST", f"systemusers({uid})/systemuserroles_association/$ref",
                          {"@odata.id": f"{self.api.base}roles({child_role})"}, solution=False)
            print("  assigned role to persona")
        return uid

    def field_security(self, root):
        changed = []
        for ent, cols in SECURED.items():
            for c in cols:
                path = f"EntityDefinitions(LogicalName='{ent}')/Attributes(LogicalName='{c}')"
                a = self.api.call("GET", path, solution=False)
                if a.get("IsSecured"):
                    continue
                t = a["@odata.type"].lstrip("#")
                full = self.api.call("GET", f"{path}/{t}", solution=False)
                full["IsSecured"] = True
                full["@odata.type"] = "#" + t
                self._put(path, full)
                changed.append(f"{ent}.{c}")
        if changed:
            print("  secured", changed)
            self.publish(list(SECURED))
        p = self.one(f"fieldsecurityprofiles?$select=fieldsecurityprofileid&$filter=name eq '{FSP}'")
        if not p:
            pid = self.api.call("POST", "fieldsecurityprofiles?$select=fieldsecurityprofileid", {
                "name": FSP, "description": "POC C.1: cleared to see cost, margin and export-control classification. Member: the root business "
                "unit team (every normal user). The restricted demo persona is not a member."}, prefer=True)["fieldsecurityprofileid"]
            print("  created field security profile")
        else:
            pid = p["fieldsecurityprofileid"]
        have = {(f["entityname"], f["attributelogicalname"]) for f in
                self.q(f"fieldpermissions?$select=entityname,attributelogicalname&$filter=_fieldsecurityprofileid_value eq {pid}")}
        for ent, cols in SECURED.items():
            for c in cols:
                if (ent, c) not in have:
                    self.api.call("POST", "fieldpermissions", {"entityname": ent, "attributelogicalname": c, "canread": 4, "cancreate": 4,
                                                               "canupdate": 4, "fieldsecurityprofileid@odata.bind": f"/fieldsecurityprofiles({pid})"})
        team = self.one(f"teams?$select=teamid&$filter=isdefault eq true and _businessunitid_value eq {root}")["teamid"]
        if not self.q(f"fieldsecurityprofiles({pid})/teamprofiles_association?$select=teamid&$filter=teamid eq {team}"):
            self.api.call("POST", f"fieldsecurityprofiles({pid})/teamprofiles_association/$ref", {"@odata.id": f"{self.api.base}teams({team})"}, solution=False)
            print("  root BU team cleared")
        return pid

    def submit_profile(self, uid):
        p = self.one(f"fieldsecurityprofiles?$select=fieldsecurityprofileid&$filter=name eq '{SUBMIT_FSP}'")
        pid = p["fieldsecurityprofileid"] if p else self.api.call("POST", "fieldsecurityprofiles?$select=fieldsecurityprofileid", {
            "name": SUBMIT_FSP, "description": "POC C.1: restricted persona may submit an agent request (create lam_request) but cannot read "
            "integration request/response payloads."}, prefer=True)["fieldsecurityprofileid"]
        have = {(f["entityname"], f["attributelogicalname"]) for f in
                self.q(f"fieldpermissions?$select=entityname,attributelogicalname&$filter=_fieldsecurityprofileid_value eq {pid}")}
        for (ent, c), (r, cr, u) in SUBMIT_PERMS.items():
            if (ent, c) not in have:
                self.api.call("POST", "fieldpermissions", {"entityname": ent, "attributelogicalname": c, "canread": r, "cancreate": cr,
                                                           "canupdate": u, "fieldsecurityprofileid@odata.bind": f"/fieldsecurityprofiles({pid})"})
        if not self.q(f"fieldsecurityprofiles({pid})/systemuserprofiles_association?$select=systemuserid&$filter=systemuserid eq {uid}"):
            self.api.call("POST", f"fieldsecurityprofiles({pid})/systemuserprofiles_association/$ref", {"@odata.id": f"{self.api.base}systemusers({uid})"}, solution=False)
            print("  persona added to", SUBMIT_FSP)

    def _put(self, path, full):
        import json as _j
        import urllib.error as _e
        import urllib.request as _u
        full.pop("@odata.context", None)
        req = _u.Request(self.api.base + path, data=_j.dumps(full).encode(), method="PUT",
                         headers={"Authorization": "Bearer " + self.api.token, "Content-Type": "application/json", "OData-Version": "4.0",
                                  "MSCRM.MergeLabels": "true", "MSCRM.SolutionUniqueName": ps.SOLUTION})
        for attempt in range(12):
            try:
                with _u.urlopen(req, timeout=300) as r:
                    r.read()
                return
            except _e.HTTPError as e:
                msg = e.read().decode()[:400]
                if e.code in (429, 503) or "another" in msg.lower():
                    import time as _t
                    _t.sleep(20)
                    req = _u.Request(req.full_url, data=req.data, method="PUT", headers=req.headers)
                    continue
                raise RuntimeError(f"PUT {path} -> {e.code}: {msg}")
        raise RuntimeError(f"PUT {path}: customization lock busy")

    def publish(self, ents):
        import time as _t
        for attempt in range(6):
            try:
                self.api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{e}</entity>" for e in ents)
                                                     + "</entities></importexportxml>"}, solution=False)
                return
            except RuntimeError as e:
                print("  publish busy:", str(e)[:120])
                _t.sleep(30)
        print("  WARNING: publish skipped (customization lock busy); re-run later to publish", ents)

    # ------------------------------------------------------------------ agent acting-for column
    def acting_for(self):
        if self.one("EntityDefinitions(LogicalName='lam_agentaction')/Attributes?$select=LogicalName&$filter=LogicalName eq 'lam_actingfor'"):
            return
        self.api.call("POST", "RelationshipDefinitions", {
            "@odata.type": "Microsoft.Dynamics.CRM.OneToManyRelationshipMetadata", "SchemaName": "lam_systemuser_lam_agentaction_actingfor",
            "ReferencedEntity": "systemuser", "ReferencingEntity": "lam_agentaction",
            "CascadeConfiguration": {"Assign": "NoCascade", "Delete": "RemoveLink", "Merge": "NoCascade", "Reparent": "NoCascade",
                                     "Share": "NoCascade", "Unshare": "NoCascade"},
            "Lookup": {"@odata.type": "Microsoft.Dynamics.CRM.LookupAttributeMetadata", "SchemaName": "lam_ActingFor",
                       "DisplayName": label("Acting for (user)"), "Description": label("The signed-in user the agent acted for; the agent only sees what this user may see."),
                       "RequiredLevel": {"Value": "None"}}})
        print("  created lam_agentaction.lam_actingfor")
        self.publish(["lam_agentaction"])

    # ------------------------------------------------------------------ auditing
    def audit(self):
        org = self.one("organizations?$select=organizationid,isauditenabled,isuseraccessauditenabled,auditretentionperiodv2")
        if not org["isauditenabled"]:
            self.api.call("PATCH", f"organizations({org['organizationid']})", {"isauditenabled": True}, solution=False)
        done = []
        for t in AUDIT_TABLES:
            path = f"EntityDefinitions(LogicalName='{t}')"
            e = self.api.call("GET", path + "?$select=LogicalName,IsAuditEnabled", solution=False)
            if e["IsAuditEnabled"]["Value"]:
                continue
            if not e["IsAuditEnabled"].get("CanBeChanged", True):
                print("  audit not changeable on", t)
                continue
            full = self.api.call("GET", path, solution=False)
            full["IsAuditEnabled"]["Value"] = True
            self._put(path, full)
            done.append(t)
        if done:
            self.publish(done)
            print("  audit enabled on", done)
        print("  org audit:", {k: org[k] for k in ("isauditenabled", "isuseraccessauditenabled", "auditretentionperiodv2")})

    # ------------------------------------------------------------------ charts + dashboard
    def charts(self):
        ids = []
        for name, ent, col, pres, desc in CHARTS:
            pk = f"{ent}id"
            data = (f'<datadefinition><fetchcollection><fetch mapping="logical" aggregate="true"><entity name="{ent}">'
                    f'<attribute groupby="true" alias="groupby_column" name="{col}" /><attribute alias="aggregate_column" name="{pk}" aggregate="count" />'
                    f'</entity></fetch></fetchcollection><categorycollection><category><measurecollection><measure alias="aggregate_column" />'
                    f'</measurecollection></category></categorycollection></datadefinition>')
            body = {"name": name, "description": desc, "primaryentitytypecode": ent, "datadescription": data, "presentationdescription": pres,
                    "isdefault": False}
            v = self.one(f"savedqueryvisualizations?$select=savedqueryvisualizationid&$filter=name eq '{name}'")
            if v:
                self.api.call("PATCH", f"savedqueryvisualizations({v['savedqueryvisualizationid']})", body)
                vid = v["savedqueryvisualizationid"]
            else:
                vid = self.api.call("POST", "savedqueryvisualizations?$select=savedqueryvisualizationid", body, prefer=True)["savedqueryvisualizationid"]
                print("  created chart", name)
            view = self.one(f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{ent}' and querytype eq 0 and isdefault eq true")
            ids.append((name, ent, vid, view["savedqueryid"]))
        self.publish(sorted({c[1] for c in CHARTS}))
        return ids

    def dashboard(self, charts):
        def cell(cid, title, inner, colspan=1, rowspan=10):
            return (f'<cell colspan="{colspan}" rowspan="{rowspan}" showlabel="true" id="{{{cid}}}" auto="false"><labels>'
                    f'<label description="{title}" languagecode="1033" /></labels>{inner}</cell>')

        def chart_ctl(i, ent, vid, view):
            return (f'<control id="chart_{i}" uniqueid="{{{uuid.uuid5(uuid.NAMESPACE_URL, "lamcross-chart" + str(i))}}}" '
                    f'classid="{{E7A81278-8635-4d9e-8D4D-59480B391C5B}}" indicationOfSubgrid="true"><parameters>'
                    f'<TargetEntityType>{ent}</TargetEntityType><ChartGridMode>Chart</ChartGridMode><EnableQuickFind>false</EnableQuickFind>'
                    f'<EnableViewPicker>false</EnableViewPicker><EnableJumpBar>false</EnableJumpBar><RecordsPerPage>10</RecordsPerPage>'
                    f'<ViewId>{{{view}}}</ViewId><IsUserView>false</IsUserView><ViewIds /><AutoExpand>Fixed</AutoExpand>'
                    f'<VisualizationId>{{{vid}}}</VisualizationId><IsUserChart>false</IsUserChart><EnableChartPicker>false</EnableChartPicker>'
                    f'<RelationshipName /></parameters></control>')
        wr = ('<control id="WebResource_kpi" uniqueid="{6b1f0d8e-3c35-4f7a-9d61-1c2a7b6c0c41}" classid="{9FDF5F91-88B1-47f4-AD53-C11EFC01A01D}">'
              '<parameters><Url>lam_/html/gap_cross_kpi.html</Url><PassParameters>false</PassParameters><Security>false</Security>'
              '<Scrolling>auto</Scrolling><Border>false</Border><WebResourceId /><ShowOnMobileClient>true</ShowOnMobileClient></parameters></control>')
        rows = ['<row>' + cell("0d8f3a52-6f1d-4b8b-9a5f-2a0e7d1c4b01", "POC measures by scenario (live from Dataverse)", wr, 3, 18) + '</row>'] + ['<row />'] * 17
        for k in range(0, len(charts), 3):
            row = "".join(cell(str(uuid.uuid5(uuid.NAMESPACE_URL, "lamcross-cell" + str(k + j))), c[0].replace("Lam POC - ", ""), chart_ctl(k + j, c[1], c[2], c[3]))
                          for j, c in enumerate(charts[k:k + 3]))
            rows += ['<row>' + row + '</row>'] + ['<row />'] * 9
        xml = ('<form><tabs><tab showlabel="false" verticallayout="true" id="{5a0c3b1e-9a7d-4c3f-8f61-0e2b6c1d7a10}"><labels><label description="Measures" '
               'languagecode="1033" /></labels><columns><column width="100%"><sections><section showlabel="false" showbar="false" columns="111" '
               'id="{7e2d4c6a-1b3f-4e5d-9c8a-2f1e0d3c4b50}"><labels><label description="Measures" languagecode="1033" /></labels><rows>'
               + "".join(rows) + '</rows></section></sections></column></columns></tab></tabs></form>')
        body = {"name": DASH, "description": "POC measures per scenario (S1-S5): cycle times, touchless rate, human-decision mix, integration "
                "reliability. Live from forge Dataverse; no Power BI.", "type": 0, "formxml": xml, "objecttypecode": "none", "istabletenabled": True}
        f = self.one(f"systemforms?$select=formid&$filter=type eq 0 and name eq '{DASH}'")
        if f:
            fid = f["formid"]
            self.api.call("PATCH", f"systemforms({fid})", {"formxml": xml, "description": body["description"]})
        else:
            fid = self.api.call("POST", "systemforms?$select=formid", body, prefer=True)["formid"]
            print("  created dashboard", fid)
        self.api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><dashboards><dashboard>{{{fid}}}</dashboard></dashboards></importexportxml>"},
                      solution=False)
        try:
            self.api.call("POST", "AddAppComponents", {"AppId": APP_ID, "Components": [{"@odata.type": "Microsoft.Dynamics.CRM.systemform", "formid": fid}]},
                          solution=False)
            self.api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml><appmodules><appmodule>{APP_ID}</appmodule></appmodules></importexportxml>"},
                          solution=False)
        except RuntimeError as e:
            print("  app component:", str(e)[:200])
        print("  dashboard", fid)
        return fid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default="https://forge-lam.crm.dynamics.com")
    ap.add_argument("--only", default="security,agent,audit,charts,share")
    a = ap.parse_args()
    steps = a.only.split(",")
    p = Prov(a.org)
    if "security" in steps:
        print("== security")
        root, child = p.child_bu()
        rid, crole = p.role(root, child)
        uid = p.persona(child, crole)
        p.field_security(root)
        p.submit_profile(uid)
        print("  persona systemuserid", uid)
    if "agent" in steps:
        print("== agent acting-for")
        p.acting_for()
    if "audit" in steps:
        print("== audit")
        p.audit()
    if "charts" in steps:
        print("== charts + dashboard")
        p.dashboard(p.charts())
    if "share" in steps:
        print("== shares")
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_ext"))
        import load_seed
        import importlib.util
        spec = importlib.util.spec_from_file_location("seed_ext_cross", os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_ext", "cross.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.load(load_seed.Loader(p.api), {})


if __name__ == "__main__":
    main()
