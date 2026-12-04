"""One-time cleanup: remove custom tables replaced by OOB tables (see 04-Data-Model.md).

Deletes lookups that point at retired tables, then the tables themselves.
Usage: python provision/cleanup_retired_tables.py --org https://lamdemo.crm3.dynamics.com [--dry-run]
"""
import argparse
import sys

from provision_schema import Api

RETIRED = ["lam_customerrequest", "lam_fab", "lam_strategicopp", "lam_stagegate", "lam_deal", "lam_approvalstep",
           "lam_proposal", "lam_nonstdrequest", "lam_servicefeature", "lam_part", "lam_sparesline",
           "lam_exceptiontask", "lam_microschedule", "lam_microtask", "lam_passdown", "lam_knowledgecandidate"]
# Columns whose type changed in v0.2 (re-created by provision_schema.py)
RETIRED_COLS = [("lam_specresponse", "lam_product"), ("lam_sparesforecastline", "lam_partnumber")]
# Choice columns whose option lists changed to Lam vocabulary in v0.3 (recreated by provision_schema.py)
RECREATE_CHOICES = [("account", "lam_creditstatus"), ("opportunity", "lam_dealtype"), ("opportunity", "lam_transactiontype"),
                    ("quote", "lam_versiontype"), ("msdyn_agreement", "lam_contracttype"), ("product", "lam_contracttype"),
                    ("msdyn_workorder", "lam_billingbasis"), ("opportunity", "lam_opptype"), ("product", "lam_producttype"),
                    ("lam_slotrequest", "lam_slotstatus"), ("lam_shipment", "lam_shipmentstatus"), ("task", "lam_exceptiontype")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--recreate-choices", action="store_true",
                    help="drop choice columns listed in RECREATE_CHOICES (data in them is lost; reload seed after)")
    a = ap.parse_args()
    api = Api(a.org, a.dry_run)
    present = [t for t in RETIRED if api.exists(f"EntityDefinitions(LogicalName='{t}')?$select=LogicalName")]
    print("retired tables present:", present)

    for t, c in RETIRED_COLS:
        path = f"EntityDefinitions(LogicalName='{t}')/Attributes(LogicalName='{c}')"
        if api.exists(path + "?$select=AttributeType"):
            attr = api.call("GET", path + "?$select=AttributeType", solution=False)
            if attr.get("AttributeType") != "Lookup":
                api.call("DELETE", path, solution=False)
                print(f"deleted column {t}.{c}")
    if a.recreate_choices:
        for t, c in RECREATE_CHOICES:
            path = f"EntityDefinitions(LogicalName='{t}')/Attributes(LogicalName='{c}')"
            if api.exists(path + "?$select=LogicalName"):
                api.call("DELETE", path, solution=False)
                print(f"dropped choice {t}.{c} (re-run provision_schema.py)")

    # Custom lookups on surviving tables that point at a retired table
    for t in present:
        rels = api.call("GET", f"EntityDefinitions(LogicalName='{t}')/OneToManyRelationships"
                               "?$select=SchemaName,ReferencingEntity,IsCustomRelationship", solution=False)["value"]
        for r in rels:
            if r["IsCustomRelationship"] and r["ReferencingEntity"] not in present:
                print(f"delete relationship {r['SchemaName']} ({r['ReferencingEntity']} -> {t})")
                api.call("DELETE", f"RelationshipDefinitions(SchemaName='{r['SchemaName']}')", solution=False)

    # Delete tables; repeat passes so inter-dependent retired tables clear in any order
    remaining, errors = list(present), {}
    for _ in range(len(present) + 1):
        if not remaining:
            break
        for t in list(remaining):
            try:
                api.call("DELETE", f"EntityDefinitions(LogicalName='{t}')", solution=False)
                print("deleted", t)
                remaining.remove(t)
            except RuntimeError as e:
                errors[t] = str(e)[:300]
    if remaining:
        for t in remaining:
            print("FAILED", t, errors.get(t))
        sys.exit(1)
    print("cleanup complete")


if __name__ == "__main__":
    main()
