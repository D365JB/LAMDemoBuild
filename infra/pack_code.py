"""Package the integration service for main.bicep: lam_integration.py plus every integration/ext/*.py module.

Extension modules run inside the service's globals (they can use dv(), new_log(), LOG, ... and register handlers with
INTERNAL.update / MOCKS.update / BUILDERS.update / APPLY.update). Each one is compiled here first; a module that does
not compile is skipped with a warning so one broken extension cannot take the service down. At start-up each module
is exec'd inside try/except for the same reason.

    python infra/pack_code.py <out1> <out2> ... <outN> [--combined path]
"""
import base64
import glob
import gzip
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "integration", "lam_integration.py")
EXT = os.path.join(HERE, "..", "integration", "ext")
MARK = 'if __name__ == "__main__":'
LIMIT = 120000


def combined():
    main = open(SRC, encoding="utf-8").read()
    mods = {}
    policy = os.path.join(HERE, "..", "provision", "opportunity_state.py")
    mods["00_opportunity_state.py"] = open(policy, encoding="utf-8").read()
    compile(mods["00_opportunity_state.py"], policy, "exec")
    for p in sorted(glob.glob(os.path.join(EXT, "*.py"))):
        name = os.path.basename(p)
        src = open(p, encoding="utf-8").read()
        try:
            compile(src, name, "exec")
        except SyntaxError as e:
            print(f"WARNING: skipping integration/ext/{name}: {e}", file=sys.stderr)
            continue
        mods[name] = src
    loader = ("\n# ---- extension modules (integration/ext, embedded by infra/pack_code.py)\n"
              f"_EXT_SRC = {mods!r}\n"
              "EXT_LOADED, EXT_FAILED = [], {}\n"
              "for _ext_name, _ext_src in sorted(_EXT_SRC.items()):\n"
              "    try:\n"
              "        exec(compile(_ext_src, 'ext/' + _ext_name, 'exec'), globals())\n"
              "        EXT_LOADED.append(_ext_name)\n"
              "    except Exception as _ext_err:\n"
              "        EXT_FAILED[_ext_name] = repr(_ext_err)\n"
              "        logging.exception('extension %s failed to load', _ext_name)\n\n\n")
    i = main.rindex(MARK)
    return main[:i] + loader + main[i:], list(mods)


def main():
    args = sys.argv[1:]
    if "--combined" in args:
        i = args.index("--combined")
        comb, args = args[i + 1], args[:i] + args[i + 2:]
    else:
        comb = None
    outs = args
    code, mods = combined()
    if comb:
        open(comb, "w", encoding="utf-8").write(code)
    compile(code, "lam_integration.py", "exec")
    b = base64.b64encode(gzip.compress(code.encode("utf-8"), 9, mtime=0)).decode()
    n = -(-len(b) // len(outs))
    assert n < LIMIT, f"package too large ({len(b)} chars)"
    for k, o in enumerate(outs):
        open(o, "w").write(b[k * n:(k + 1) * n])
    print(f"packaged lam_integration.py + {len(mods)} extension(s) {mods}: {len(b)} chars in {len(outs)} parts (limit {len(outs) * LIMIT})")


if __name__ == "__main__":
    main()
