"""Lam Research demo - main forms and views for the Lam custom tables (LamCore). Re-runnable and portable.

Dataverse gives new tables a bare form (Name + Owner) and views with Name + Created On only.
This rebuilds, from the schema spec in provision_schema.T:
  * the main "Information" form: Details tab (all Lam columns), Related tab (subgrids of Lam child tables),
    Timeline tab; integration-heavy tables get the integration log on the Details tab.
  * the Active view and the Associated view (subgrid) with meaningful columns.
Form/section/cell IDs are deterministic (uuid5).

Usage: python provision/provision_forms.py --org https://<org>.crmN.dynamics.com [--only lam_slotrequest,...]
"""
import argparse
import uuid

import provision_schema as ps
from provision_schema import Api
from provision_story import keep_story

ps.SOLUTION = "LamCore"
NS = uuid.UUID("0b8e1f7a-6d3c-4f25-9e41-5c7a2b9d8e10")
CLASS = {"text": "{4273EDBD-AC1D-40d3-9FB2-095C621B552D}", "choice": "{3EF39988-22BB-4f0b-BBBE-64B5A3748AEE}",
         "lookup": "{270BD3DB-D9AF-4782-9025-509E298DEC0A}", "money": "{533B9E00-756B-4312-95A0-DC888637AC78}",
         "memo": "{E0DECE4B-6FC8-4a8f-A065-082708572369}", "int": "{C6D124CA-7EDA-4a60-AEA9-7FB8D318B68F}",
         "decimal": "{C3EFE0C3-0EC6-42be-8349-CBD9079DFD8E}", "date": "{5B773807-9FB2-42db-97C3-7A91EFF8ADFF}",
         "bool": "{67FAC785-CD58-4f9f-ABB3-4B7DDC6ED5ED}", "subgrid": "{E7A81278-8635-4d9e-8D4D-59480B391C5B}",
         "timeline": "{06375649-c143-495e-a496-c962e5b4488e}"}

# Optional per-table view columns (default: primary name + first 6 non-memo columns)
VIEW_COLS = {
    "lam_integrationlog": ["lam_name", "lam_system", "lam_operation", "lam_logstatus", "lam_retrycount", "lam_httpstatus",
                           "lam_businessstate", "createdon"],
    "lam_slotrequest": ["lam_name", "lam_slotstatus", "lam_requesteddate", "lam_committedshipdate", "lam_buildlocation",
                        "lam_kinaxisref", "lam_opportunity", "lam_quote"],
    "lam_booking": ["lam_name", "lam_ponumber", "lam_bookingstatus", "lam_intakechannel", "lam_language", "lam_account",
                    "lam_poamount", "lam_bookedvalue", "lam_touchless", "lam_salesorder", "createdon"],
    "lam_agentaction": ["lam_name", "lam_agent", "lam_confidence", "lam_humandecision", "lam_booking", "createdon"],
}
NEWEST_FIRST = {"lam_integrationlog", "lam_agentaction"}
# Tables whose Details tab shows their integration log directly (the story's "show request / response / retry")
INLINE_LOG = {"lam_slotrequest", "lam_booking"}


def gid(*parts):
    return "{" + str(uuid.uuid5(NS, "|".join(parts))) + "}"


def esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def labels(text):
    return f'<labels><label description="{esc(text)}" languagecode="1033" /></labels>'


def field(table, name, display, typ):
    rows = ' rowspan="4" auto="false"' if typ == "memo" else ""
    return (f'<cell id="{gid(table, "cell", name)}" showlabel="true" locklevel="0"{rows}>{labels(display)}'
            f'<control id="{name}" classid="{CLASS.get(typ, CLASS["text"])}" datafieldname="{name}" disabled="false" /></cell>')


def grid(table, cid, display, child, view_id, rel, rows=8):
    return (f'<cell id="{gid(table, "cell", cid)}" showlabel="true" colspan="1" rowspan="{rows}" auto="false" locklevel="0">{labels(display)}'
            f'<control id="{cid}" classid="{CLASS["subgrid"]}" indicationOfSubgrid="true"><parameters>'
            f'<TargetEntityType>{child}</TargetEntityType><ViewId>{{{view_id}}}</ViewId><RelationshipName>{rel}</RelationshipName>'
            f'<RecordsPerPage>{rows}</RecordsPerPage><AutoExpand>Fixed</AutoExpand><EnableQuickFind>false</EnableQuickFind>'
            f'<EnableViewPicker>false</EnableViewPicker><EnableJumpBar>false</EnableJumpBar><ChartGridMode>Grid</ChartGridMode>'
            f'<VisualizationId /><IsUserView>false</IsUserView><IsUserChart>false</IsUserChart><ViewIds /></parameters></control></cell>')


def section(table, name, display, cells, columns=1):
    # A lone subgrid already shows its own title; showing the section title too duplicates the header.
    show = "false" if len(cells) == 1 and CLASS["subgrid"] in cells[0] and 'showlabel="true"' in cells[0] else "true"
    return (f'<section name="{name}" showlabel="{show}" showbar="false" id="{gid(table, "section", name)}" IsUserDefined="0" '
            f'columns="{columns}" labelwidth="140" celllabelalignment="Left" celllabelposition="Left" locklevel="0">{labels(display)}<rows>'
            + "".join(f"<row>{c}</row>" for c in cells) + "</rows></section>")


def tab(table, name, display, columns):
    widths = {1: ["100%"], 2: ["50%", "50%"], 3: ["33%", "33%", "34%"]}[len(columns)]
    return (f'<tab name="{name}" verticallayout="true" id="{gid(table, "tab", name)}" IsUserDefined="0" expanded="true" locklevel="0" '
            f'showlabel="true">{labels(display)}<columns>'
            + "".join(f'<column width="{w}"><sections>{"".join(c)}</sections></column>' for w, c in zip(widths, columns))
            + "</columns></tab>")


def build_form(table, spec, children, views):
    primary = ("lam_name", spec["primary"], "text")
    cols = [primary] + [(c[0], c[2], c[1]) for c in spec["cols"]] + [("ownerid", "Owner", "lookup")] * (spec["ownership"] == "UserOwned")
    memos = [c for c in cols if c[2] == "memo"]
    plain = [c for c in cols if c[2] != "memo"]
    half = (len(plain) + 1) // 2
    left = section(table, "lam_details_a", "Details", [field(table, *c) for c in plain[:half]])
    right = section(table, "lam_details_b", "More", [field(table, *c) for c in plain[half:]])
    tabs = []
    details_right = [right]
    if memos:
        details_right.append(section(table, "lam_details_text", "Text", [field(table, *c) for c in memos]))
    log = next((c for c in children if c[0] == "lam_integrationlog"), None)
    if table in INLINE_LOG and log:
        details_right.append(section(table, "lam_details_log", "Integration Log (request / response / retries)",
                                     [grid(table, "lam_grid_log", "Integration Log", log[0], views[log[0]], log[1], 6)]))
    tabs.append(tab(table, "lam_tab_details", "Details", [[left], details_right]))
    rel_cells = [grid(table, f"lam_grid_{child}_{attr}", label, child, views[child], rel)
                 for child, rel, attr, label in children if not (table in INLINE_LOG and child == "lam_integrationlog")]
    if rel_cells:
        tabs.append(tab(table, "lam_tab_related", "Related", [[section(table, "lam_related", "Related", rel_cells)]]))
    timeline = (f'<cell id="{gid(table, "cell", "timeline")}" showlabel="false" rowspan="15" auto="false">{labels("Timeline")}'
                f'<control id="notescontrol" classid="{CLASS["timeline"]}"><parameters><DefaultTabId>NotesTab</DefaultTabId></parameters></control></cell>')
    tabs.append(tab(table, "lam_tab_timeline", "Timeline", [[section(table, "lam_timeline", "Timeline", [timeline])]]))
    return "<form><tabs>" + "".join(tabs) + "</tabs></form>"


def view_xml(table, spec, otc, cols, sqid):
    pk = table + "id"
    order = '<order attribute="createdon" descending="true" />' if table in NEWEST_FIRST else '<order attribute="lam_name" descending="false" />'
    fetch = (f'<fetch version="1.0" mapping="logical"><entity name="{table}"><attribute name="{pk}" />'
             + "".join(f'<attribute name="{c}" />' for c in cols) + order
             + '<filter type="and"><condition attribute="statecode" operator="eq" value="0" /></filter></entity></fetch>')
    width = {"lam_name": 200, "lam_businessstate": 300, "lam_operation": 140}
    layout = (f'<grid name="resultset" object="{otc}" jump="lam_name" select="1" icon="1" preview="1"><row name="result" id="{pk}">'
              + "".join(f'<cell name="{c}" width="{width.get(c, 130)}" />' for c in cols) + "</row></grid>")
    return fetch, layout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--only", help="comma separated table names")
    a = ap.parse_args()
    api = Api(a.org.rstrip("/"), False)
    tables = [t for t in ps.T if not a.only or t in a.only.split(",")]

    # associated view per Lam table (subgrids use it)
    assoc = {}
    for t in ps.T:
        v = api.call("GET", f"savedqueries?$select=savedqueryid&$filter=returnedtypecode eq '{t}' and querytype eq 2 and isdefault eq true", solution=False)["value"]
        if v:
            assoc[t] = v[0]["savedqueryid"]

    for t in tables:
        spec = ps.T[t]
        meta = api.call("GET", f"EntityDefinitions(LogicalName='{t}')?$select=ObjectTypeCode&$expand=OneToManyRelationships($select=SchemaName,ReferencingEntity,ReferencingAttribute)", solution=False)
        children = []
        for r in meta["OneToManyRelationships"]:
            child = r["ReferencingEntity"]
            if child in ps.T and child in assoc:
                lbl = next((c[2] for c in ps.T[child]["cols"] if c[0] == r["ReferencingAttribute"]), "")
                name = ps.T[child]["plural"] + (f" ({lbl})" if child == t else "")
                children.append((child, r["SchemaName"], r["ReferencingAttribute"], name))
        form = api.call("GET", f"systemforms?$select=formid,formxml&$filter=objecttypecode eq '{t}' and type eq 2", solution=False)["value"]
        for f in form:
            xml = keep_story(f["formxml"], build_form(t, spec, children, assoc), f["formid"])
            api.call("PATCH", f"systemforms({f['formid']})", {"formxml": xml})
        cols = VIEW_COLS.get(t) or (["lam_name"] + [c[0] for c in spec["cols"] if c[1] != "memo"][:6])
        views = api.call("GET", f"savedqueries?$select=savedqueryid,querytype,name&$filter=returnedtypecode eq '{t}' and (querytype eq 0 or querytype eq 2) and isdefault eq true", solution=False)["value"]
        for v in views:
            fetch, layout = view_xml(t, spec, meta["ObjectTypeCode"], cols, v["savedqueryid"])
            api.call("PATCH", f"savedqueries({v['savedqueryid']})", {"fetchxml": fetch, "layoutxml": layout})
        print(f"{t}: form x{len(form)}, {len(children)} related grids, views x{len(views)}")

    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{t}</entity>" for t in tables)
                                    + "</entities></importexportxml>"}, solution=False)
    print("Published.")


if __name__ == "__main__":
    main()
