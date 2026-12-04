"""s2 (Scenario 2 variants: refurb, upgrade, evaluation, software, revisions): schema additions. Idempotent; no form,
view, sitemap or ribbon edits (the Variant Console web resource lam_/html/gap_s2_variants.html shows the new data).

  python gap_s2.py --org https://forge-lam.crm.dynamics.com
"""
import argparse

from provision_schema import Api, ensure_column, ensure_table

TABLES = {
    "lam_variantrule": dict(display="Variant Rule", plural="Variant Rules", primary="Name", ownership="UserOwned", cols=[
        ("lam_ruletype", "choice", "Rule type", ["Release", "Booking Pass", "Entitlement Check", "Eval Auto-Category",
                                                 "Automated Check", "Guardrail", "Material Change", "Software Tier",
                                                 "Booking Threshold", "Demo Clock", "Transaction Type"]),
        ("lam_ordertype", "text", "Order / transaction type", None),
        ("lam_trigger", "text", "Trigger", None),
        ("lam_requirement", "memo", "Requirement", None),
        ("lam_setting", "text", "Setting", None),
        ("lam_active", "bool", "Active", None),
        ("lam_sequence", "int", "Sequence", None),
        ("lam_approverrole", "text", "Approver role", None),
        ("lam_threshold", "decimal", "Threshold", None),
        ("lam_watchedinput", "text", "Watched input", None),
        ("lam_comparator", "text", "Comparator", None)]),
    "lam_toolrequirement": dict(display="Tool Requirement", plural="Tool Requirements", primary="Name", ownership="UserOwned", cols=[
        ("lam_opportunity", "lookup", "Strategic opportunity", "opportunity"),
        ("lam_application", "text", "Application", None),
        ("lam_node", "text", "Node", None),
        ("lam_fab", "text", "Fab", None),
        ("lam_quarter", "text", "Quarter", None),
        ("lam_required", "int", "Tools required", None),
        ("lam_reused", "int", "Reused tools", None),
        ("lam_net", "int", "Net new tools", None),
        ("lam_source", "memo", "Source", None)]),
    "lam_legalreview": dict(display="Legal Review", plural="Legal Reviews", primary="Name", ownership="UserOwned", cols=[
        ("lam_opportunity", "lookup", "Opportunity", "opportunity"),
        ("lam_quote", "lookup", "Quote", "quote"),
        ("lam_reviewer", "text", "Reviewer", None),
        ("lam_decision", "choice", "Decision", ["Pending", "Approved", "Approved with changes", "Rejected"]),
        ("lam_approvedversion", "text", "Approved version", None),
        ("lam_terms", "memo", "Custom terms under review", None),
        ("lam_reapproval", "text", "Commercial re-approval", None),
        ("lam_decidedon", "date", "Decided on", None)]),
}

COLUMNS = {
    "opportunity": [("lam_toolownership", "text", "Tool ownership", None),
                    ("lam_ownershipdate", "date", "Ownership transfer date", None),
                    ("lam_evaloverdue", "bool", "Evaluation overdue", None),
                    ("lam_forecastrisk", "text", "Forecast risk", None),
                    ("lam_originalapplication", "text", "Original application", None),
                    ("lam_originalnode", "text", "Original node", None),
                    ("lam_originalfab", "text", "Original fab", None),
                    ("lam_newfab", "text", "New fab", None),
                    ("lam_extensionnote", "memo", "Extension request", None)],
    "quote": [("lam_orderreference", "text", "Order reference (SAP)", None),
              ("lam_licensekeys", "memo", "License keys", None),
              ("lam_evalterms", "memo", "Evaluation terms", None),
              ("lam_ownership", "text", "Tool ownership", None),
              ("lam_ibhold", "text", "Installed-base hold", None)],
    "salesorder": [("lam_quoteversion", "text", "Quote version", None),
                   ("lam_releaserule", "text", "Release rule applied", None),
                   ("lam_billingref", "text", "Billing order / debit memo", None)],
    "msdyn_customerasset": [("lam_upgradestatus", "text", "Upgrade status", None)],
    "lam_booking": [("lam_requireddocs", "memo", "Required documents", None),
                    ("lam_billingref", "text", "Billing order / debit memo", None)],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org, False)
    for t, spec in TABLES.items():
        ensure_table(api, t, spec)
        for c in spec["cols"]:
            print(t, c[0], ensure_column(api, t, c))
    for table, cols in COLUMNS.items():
        for c in cols:
            print(table, c[0], ensure_column(api, table, c))
    ents = list(TABLES) + list(COLUMNS)
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{t}</entity>" for t in ents)
                                    + "</entities></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
