import sys, importlib.util
sys.path.insert(0, ".")
from load_seed import *
import load_seed as LS
L = LS.Loader(LS.Api("https://forge-lam.crm.dynamics.com", False))
ctx = {k: {} for k in ("acctcur", "acct", "fab", "contact", "prod", "agr", "asset", "opp", "quote", "qline", "case", "order",
                       "booking", "ent", "res", "wo", "char", "cur", "terr")}
ctx["acctcur"].update({r["key"]: r["currency"] for r in LS.rows("accounts")})
LS.prime(L, ctx)
spec = importlib.util.spec_from_file_location("s5a_ext", "seed_ext/s5a.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.load(L, ctx)
print(L.ok, "ok", len(L.fail), "fail"); [print(f) for f in L.fail]
