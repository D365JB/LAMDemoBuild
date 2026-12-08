"""Check Opportunity Quick Find; --apply additively restores Lam Opportunity ID."""
import argparse
import xml.etree.ElementTree as ET


def opportunity_quick_find(api):
    rows = api.call(
        "GET", "savedqueries?$select=savedqueryid,name,fetchxml,layoutxml"
        "&$filter=returnedtypecode eq 'opportunity' and querytype eq 4", solution=False
    )["value"]
    if len(rows) != 1:
        raise RuntimeError(f"Expected one Opportunity Quick Find view, found {len(rows)}")
    return rows[0]


def quick_find_patch(view):
    fetch = ET.fromstring(view["fetchxml"])
    layout = ET.fromstring(view["layoutxml"])
    entity = fetch.find("entity[@name='opportunity']")
    row = layout.find("row[@id='opportunityid']")
    if entity is None or row is None:
        raise ValueError("Opportunity Quick Find has an unexpected FetchXML or layout")
    filters = entity.findall(".//filter[@isquickfindfields='1']")
    if len(filters) != 1 or filters[0].get("type") != "or":
        raise ValueError("Opportunity Quick Find must have one OR search filter")

    patch = {}
    if entity.find("attribute[@name='lam_oppid']") is None:
        ET.SubElement(entity, "attribute", name="lam_oppid")
        patch["fetchxml"] = ""
    search = filters[0]
    if not any(c.get("attribute") == "lam_oppid" and c.get("operator") == "like" and c.get("value") == "{0}"
               for c in search.findall("condition")):
        ET.SubElement(search, "condition", attribute="lam_oppid", operator="like", value="{0}")
        patch["fetchxml"] = ""
    if "fetchxml" in patch:
        patch["fetchxml"] = ET.tostring(fetch, encoding="unicode")
    if row.find("cell[@name='lam_oppid']") is None:
        row.insert(1, ET.Element("cell", name="lam_oppid", width="140"))
        patch["layoutxml"] = ET.tostring(layout, encoding="unicode")
    return patch


def apply_quick_find(api):
    view = opportunity_quick_find(api)
    changed = False
    # Publish result columns before validating or updating the generated FetchXML.
    for field in ("layoutxml", "fetchxml"):
        patch = quick_find_patch(view)
        if field in patch:
            api.call("PATCH", f"savedqueries({view['savedqueryid']})", {field: patch[field]})
            api.call("POST", "PublishXml", {
                "ParameterXml": "<importexportxml><entities><entity>opportunity</entity></entities></importexportxml>"
            }, solution=False)
            changed = True
            view = opportunity_quick_find(api)
    if quick_find_patch(view):
        raise RuntimeError("Opportunity Quick Find still lacks Lam Opportunity ID after publication")
    return changed


def main():
    from provision_schema import Api
    import provision_schema as ps

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--org", required=True)
    ap.add_argument("--apply", action="store_true", help="restore only the missing Lam Opportunity ID settings")
    args = ap.parse_args()
    ps.SOLUTION = "LamSales"
    api = Api(args.org, False)
    if args.apply:
        changed = apply_quick_find(api)
        print("Opportunity Quick Find: " + ("restored" if changed else "already protected"))
    else:
        missing = quick_find_patch(opportunity_quick_find(api))
        print("Opportunity Quick Find: " + ("OUT OF LINE: " + ", ".join(missing) if missing else "in line"))
        raise SystemExit(1 if missing else 0)


if __name__ == "__main__":
    main()
