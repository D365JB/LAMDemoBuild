"""Agent test runner (agents/00-foundation/BLUEPRINT.md F6).

  python agents/eval/run_eval.py --agent A04            # offline: calls llm() directly with the local agent pack
  python agents/eval/run_eval.py --agent A04 --live     # end to end: agents/A04-*/live.py run(test) drives Dataverse + the webhook
  python agents/eval/run_eval.py --agent A12 --live     # A12: /api/kb/search, or Copilot Studio over Direct Line if A12_DIRECTLINE_SECRET is set

tests.jsonl, one object per line:
  {"id": "t1", "input": {...}, "files": ["data/po/PO-1.pdf"], "context": [{"id","title","text"}],
   "expected": {...}, "match": "exact|set|cites|judge", "rubric": "for judge only"}
match: exact = every expected field equal (lists in order); set = lists compared ignoring order;
       cites = expected["citations"] subset of cited ids; judge = model grades 1-5 against rubric, >= 4 passes;
       access = expected {cites, forbid, escalate} (A12 access rules).
Offline mode needs AOAI_ENDPOINT (read from infra/deploy-output.json) and the "Cognitive Services OpenAI User" role (deploy.ps1 grants it).
Results: agents/eval/results/<agent>-<timestamp>.json plus a one-line summary for the evidence pack.
"""
import argparse
import datetime as dt
import glob
import importlib.util
import json
import os
import statistics
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "agents"))
import build_pack  # noqa: E402

JUDGE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["score", "reason", "confidence", "citations"],
                "properties": {"score": {"type": "integer"}, "reason": {"type": "string"}, "confidence": {"type": "number"},
                               "citations": {"type": "array", "items": {"type": "string"}}}}
JUDGE_PROMPT = ("You grade an AI agent's output for a Lam Research demo. Score 1-5 against the rubric "
                "(5 = fully meets it, 4 = minor issues, 3 or less = a reviewer would have to fix it). "
                "Return score, a one-sentence reason, confidence=1, citations=[]. A fact stated in SOURCES is supported, even if EXPECTED omits it."
                "\n\nRUBRIC:\n{{rubric}}\n\nEXPECTED (may be partial):\n{{expected}}\n\nSOURCES the agent was given:\n{{sources}}\n\nOUTPUT:\n{{output}}")


def load_service():
    out = os.environ.get("LAM_DEPLOY_OUTPUT") or os.path.join(ROOT, "infra", "deploy-output.json")
    if not os.environ.get("AOAI_ENDPOINT") and os.path.isfile(out):
        os.environ["AOAI_ENDPOINT"] = json.load(open(out, encoding="utf-8-sig")).get("aiEndpoint") or ""
    spec = importlib.util.spec_from_file_location("lam_integration", os.path.join(ROOT, "integration", "lam_integration.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.AGENT_PACK = build_pack.build()
    return mod


def norm(v):
    if isinstance(v, str):
        return " ".join(v.lower().split())
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 4)
    return v


def same(exp, act, ordered):
    if isinstance(exp, dict):
        return isinstance(act, dict) and all(same(v, act.get(k), ordered) for k, v in exp.items())
    if isinstance(exp, list):
        if not isinstance(act, list) or len(exp) != len(act):
            return False
        if ordered:
            return all(same(e, a, ordered) for e, a in zip(exp, act))
        left = list(act)
        for e in exp:
            hit = next((i for i, a in enumerate(left) if same(e, a, ordered)), None)
            if hit is None:
                return False
            left.pop(hit)
        return True
    return norm(exp) == norm(act)


def score(svc, test, output, citations):
    m, exp = test.get("match", "exact"), test.get("expected") or {}
    if m in ("exact", "set"):
        return same(exp, output, m == "exact"), None
    if m == "cites":
        want = set(exp.get("citations", []))
        return want <= set(citations or []), f"cited {sorted(citations or [])}"
    if m == "access":  # A12: must cite these, must never cite forbidden (export-controlled / other customer), escalation offered or not
        got = set(citations or [])
        ok = set(exp.get("cites", [])) <= got and not (got & set(exp.get("forbid", []))) and bool(output.get("escalate")) == exp.get("escalate", False)
        return ok, f"cited {sorted(got)}, escalate {bool(output.get('escalate'))}"
    if m == "judge":
        sources = [{"id": "INPUT", "text": json.dumps(test.get("input", {}), ensure_ascii=False)}] + \
                  [{"id": c["id"], "text": c["text"]} for c in test.get("context", [])]
        r = svc.llm("judge", {"rubric": test.get("rubric", ""), "expected": exp, "sources": sources, "output": output},
                    prompt=JUDGE_PROMPT, schema=JUDGE_SCHEMA, timeout=60)
        if not r.ok and not (r.data and str(r.error).startswith("cited unknown")):  # the judge's own citations don't matter
            return False, f"judge failed: {r.error}"
        return r.data["score"] >= 4, f"judge {r.data['score']}/5: {r.data['reason']}"
    raise ValueError(f"unknown match '{m}'")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--only", help="comma-separated test ids")
    a = ap.parse_args()
    folders = glob.glob(os.path.join(ROOT, "agents", f"{a.agent}-*"))
    if not folders:
        sys.exit(f"no agents/{a.agent}-* folder")
    folder = folders[0]
    tests_file = os.path.join(folder, "tests.jsonl")
    if not os.path.isfile(tests_file):
        sys.exit(f"{os.path.relpath(tests_file, ROOT)} not found (agent not built yet)")
    tests = [json.loads(line) for line in open(tests_file, encoding="utf-8") if line.strip()]
    if a.only:
        tests = [t for t in tests if t.get("id") in a.only.split(",")]
    svc = load_service()
    live = None
    if a.live:
        lp = os.path.join(folder, "live.py")
        if not os.path.isfile(lp):
            sys.exit(f"--live needs {os.path.relpath(lp, ROOT)} with run(test) -> {{'output', 'citations', 'latency_ms', 'path'}}")
        spec = importlib.util.spec_from_file_location("live", lp)
        live = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(live)
    rows = []
    for t in tests:
        if live:
            r = live.run(t)
            out, cites, ms, path, err = r.get("output"), r.get("citations"), r.get("latency_ms"), r.get("path"), r.get("error")
        else:
            files = [(os.path.basename(p), open(os.path.join(ROOT, p), "rb").read()) for p in t.get("files", [])]
            res = svc.llm(a.agent, t.get("input", {}), files=files or None, context=t.get("context"), timeout=90)
            out, cites, ms, path, err = res.data, res.citations, res.latency_ms, "AI" if res.ok else "Rules fallback", res.error
        ok, note = (False, err) if out is None else score(svc, t, out, cites)
        rows.append({"id": t.get("id"), "pass": bool(ok), "path": path, "latencyMs": ms, "note": note, "output": out})
        print(f"  {'PASS' if ok else 'FAIL'} {t.get('id')}  {ms or '-'}ms  {note or ''}", flush=True)
    passed = sum(r["pass"] for r in rows)
    lat = [r["latencyMs"] for r in rows if r["latencyMs"]]
    summary = (f"{a.agent} {passed}/{len(rows)} pass ({100 * passed // max(len(rows), 1)}%)"
               f"{', p50 %.1fs' % (statistics.median(lat) / 1000) if lat else ''} [{'live' if live else 'offline'}, {svc.AOAI_DEPLOYMENT}]")
    os.makedirs(os.path.join(ROOT, "agents", "eval", "results"), exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(ROOT, "agents", "eval", "results", f"{a.agent}-{stamp}.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "pack": svc.AGENT_PACK.get(a.agent, {}).get("version"), "results": rows}, f, indent=1, ensure_ascii=False, default=str)
    print(summary)
    sys.exit(0 if passed == len(rows) else 1)


if __name__ == "__main__":
    main()
