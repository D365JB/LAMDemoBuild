"""s5a (Scenario 5 install / break-fix / T&M close-out): schema additions. Idempotent; no form, view, sitemap or ribbon edits.

  python gap_s5a.py --org https://forge-lam.crm.dynamics.com
"""
import argparse

from provision_schema import Api, ensure_column

COLUMNS = {
    "msdyn_agreement": [("lam_signoffsignerrole", "text", "Sign-off signer role", None)],
    "msdyn_workorder": [("lam_corereturn", "text", "Core return", None),
                        ("lam_signedby", "text", "Signed off by", None),
                        ("lam_travelhours", "decimal", "Travel hours", None)],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    api = Api(a.org, False)
    for table, cols in COLUMNS.items():
        for c in cols:
            print(table, c[0], ensure_column(api, table, c))
    api.call("POST", "PublishXml", {"ParameterXml": "<importexportxml><entities>" + "".join(f"<entity>{t}</entity>" for t in COLUMNS)
                                    + "</entities></importexportxml>"})
    print("published")


if __name__ == "__main__":
    main()
