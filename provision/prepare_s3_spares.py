"""Create only the isolated Scene 3.3a chain; never reset an existing rehearsal."""
import argparse

from load_seed import Api, Loader, finalize_opportunities
from seed_ext.s3_spares import CID, DEAL, QUOTE, records, seed


def prepare(api, apply=False):
    loader = Loader(api)
    existing = records(loader)
    if all(existing.values()):
        quote = loader.q(f"quotes?$select=_opportunityid_value&$filter=quoteid eq {existing[QUOTE]}")[0]
        cid = loader.q(f"opportunities?$select=_lam_deal_value&$filter=opportunityid eq {existing[CID]}")[0]
        if quote.get("_opportunityid_value") != existing[CID] or cid.get("_lam_deal_value") != existing[DEAL]:
            raise RuntimeError("Scene 3.3a exists with conflicting links; inspect before continuing")
        lines = loader.q(f"quotedetails?$select=quotedetailid&$filter=_quoteid_value eq {existing[QUOTE]}")
        tools = loader.q(f"opportunityproducts?$select=opportunityproductid&$filter=_opportunityid_value eq {existing[CID]}")
        if not lines or len(tools) != 2:
            raise RuntimeError("Scene 3.3a has incomplete lines; inspect before continuing")
        print("Scene 3.3a already exists; no records changed.")
        return
    if any(existing.values()):
        raise RuntimeError("Partial Scene 3.3a setup exists; inspect before retrying. No existing records were changed.")
    print(f"Create only Deal {DEAL}, CID {CID}, quote {QUOTE}, and their lines; no broad reset.")
    if apply:
        ctx = {key: {} for key in ("acct", "fab", "prod", "opp", "quote")}
        seed(loader, ctx)
        finalize_opportunities(loader)
        if loader.fail:
            raise RuntimeError(f"Scene 3.3a preparation failed: {loader.fail}")
    else:
        print("Dry run only. Add --apply to create the new chain.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    prepare(Api(args.org.rstrip("/"), False), args.apply)
