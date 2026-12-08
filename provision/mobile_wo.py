"""What the "Work Order - Mobile" form (FS Mobile app) needs on top of what provision_ui / gap_s5b / gap_offline build.

Live in forge-lam since 2026-12-04 (LamSales). Each of those scripts calls mobile_wo_extras() on this form right before its PATCH,
so the form comes out the same whichever runs last:
- the Overview and Field desk tabs and the agent / integration log sections are hidden on the phone: they read lam_agentaction /
  lam_integrationlog, which are not in the offline profile, so they fail offline;
- "Procedure feedback (works offline)" (scene 5.A): feedback subgrid on the lam_workorder_feedback relationship, first column of
  lam_wotab_fs after lam_wosec_offline (or lam_wosec_plan).
"""
import re

WO_MOBILE_FORM = "f25cecf6-2f00-4eab-aeef-d773af32e027"
PHONE_OFF = (("tab", "lam_wotab_hero"), ("tab", "s5btab_field"), ("section", "lam_wosec_agent"), ("section", "lam_wosec_log"))
FEEDBACK_SECTION = (
    '<section name="lam_wosec_feedback" id="{f7a25234-8b5d-4daf-ae21-405709d64657}" columns="1" showlabel="true" showbar="false" '
    'IsUserDefined="0" labelwidth="115"><labels><label description="Procedure feedback (works offline)" languagecode="1033" /></labels>'
    '<rows><row><cell id="{ddc9d1e9-3ce6-4734-9995-1b5d6701b6ee}" showlabel="true" rowspan="10"><labels>'
    '<label description="Procedure feedback" languagecode="1033" /></labels><control id="lam_wofeedback" '
    'classid="{E7A81278-8635-4d9e-8D4D-59480B391C5B}"><parameters><TargetEntityType>feedback</TargetEntityType>'
    '<ViewId>{e649ad11-2bf0-f111-a5ed-0022480b182b}</ViewId><ViewIds>{e649ad11-2bf0-f111-a5ed-0022480b182b}</ViewIds>'
    '<RelationshipName>lam_workorder_feedback</RelationshipName><EnableQuickFind>false</EnableQuickFind>'
    '<EnableViewPicker>true</EnableViewPicker><RecordsPerPage>10</RecordsPerPage></parameters></control></cell></row></rows></section>')


# Work order forms embedded in the FS Mobile booking form, which shows only the first tab of an embedded form. They are
# configured by hand in forge-lam (2026-12-07): no lam_* tab may be added, and "Work Order - Service" keeps its sections
# lam_wosec_feedback_svc / lam_wosec_signoff_svc (with lam_customercomments) on tab fstab_service. Provision scripts skip them.
EMBEDDED_WO_FORMS = {
    "c0ebdf20-f27f-4acc-8c9f-a9a202a5e917": "Work Order - Customer",
    "613513a1-322d-4ecc-81bd-bd65640d834c": "Work Order - Service",
    "7fac7159-31a5-4869-8f2f-ee88dd6c0f3a": "Work Order - Notes",
}


def is_mobile_wo(formid):
    return str(formid or "").strip("{}").lower() == WO_MOBILE_FORM


def is_embedded_wo(formid, name=""):
    fid = str(formid or "").strip("{}").lower()
    return fid in EMBEDDED_WO_FORMS or name in EMBEDDED_WO_FORMS.values()


def _phone_off(xml, kind, name):
    m = re.search(rf'<{kind}\b[^>]*\bname="{name}"[^>]*>', xml)
    if not m:
        print(f"  mobile_wo: {kind} {name} not on the form; phone flag skipped")
        return xml
    tag = re.sub(r'\s+availableforphone="[^"]*"', "", m.group(0))
    return xml[:m.start()] + tag[:-1] + ' availableforphone="false">' + xml[m.end():]


def _add_feedback(xml):
    if 'name="lam_wosec_feedback"' in xml:
        return xml
    tab = re.search(r'<tab\b[^>]*\bname="lam_wotab_fs".*?</tab>', xml, re.S)
    if not tab:
        print("  mobile_wo: tab lam_wotab_fs not on the form; feedback section skipped")
        return xml
    for anchor in ("lam_wosec_offline", "lam_wosec_plan"):
        m = re.search(rf'<section\b[^>]*\bname="{anchor}".*?</section>', tab.group(0), re.S)
        if m:
            at = tab.start() + m.end()
            return xml[:at] + FEEDBACK_SECTION + xml[at:]
    print("  mobile_wo: no lam_wosec_offline / lam_wosec_plan in lam_wotab_fs; feedback section skipped")
    return xml


def mobile_wo_extras(xml):
    """Idempotent: phone flags + procedure feedback section on the Work Order - Mobile formxml."""
    for kind, name in PHONE_OFF:
        xml = _phone_off(xml, kind, name)
    return _add_feedback(xml)
