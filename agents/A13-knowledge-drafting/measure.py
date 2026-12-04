"""A13 acceptance measure: how much did Product Support change the agent's draft before publishing?

  python agents/A13-knowledge-drafting/measure.py --org https://lamdemo.crm3.dynamics.com

For every Knowledge Drafter agent action, compares its draftText with the article's current content. When the article is
Published, the character-level change (1 - difflib ratio) is written back to the agent action's lam_output as
"publishedChange"; under 20% counts as accepted without major rework. Drafts still waiting for the validator are listed.
"""
import argparse
import difflib
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "provision"))
import provision_schema as ps  # noqa: E402

AGENT_KBDRAFT = 520000008
PUBLISHED = 3


def text(h):
    return re.sub(r"\n{2,}", "\n", html.unescape(re.sub(r"<[^>]+>", "\n", h or "")).replace("\xa0", " ")).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    api = ps.Api(ap.parse_args().org.rstrip("/"), False)
    g = lambda u: api.call("GET", u, solution=False)["value"]  # noqa: E731
    for a in g(f"lam_agentactions?$select=lam_agentactionid,lam_name,lam_output&$filter=lam_agent eq {AGENT_KBDRAFT}&$orderby=createdon desc"):
        try:
            out = json.loads(a.get("lam_output") or "")
        except ValueError:
            continue  # pre-A13 template rows
        if "draftText" not in out:
            continue
        art = g(f"knowledgearticles?$select=statecode,content,title&$filter=knowledgearticleid eq {out['articleId']}")
        if not art:
            print(f"{a['lam_name']}: article deleted")
            continue
        if art[0]["statecode"] != PUBLISHED:
            print(f"{a['lam_name']}: waiting for the validator")
            continue
        change = 1 - difflib.SequenceMatcher(None, out["draftText"], text(art[0]["content"])).ratio()
        out["publishedChange"] = round(change, 3)
        api.call("PATCH", f"lam_agentactions({a['lam_agentactionid']})", {"lam_output": json.dumps(out, indent=1)}, solution=False)
        print(f"{a['lam_name']}: published with {change:.0%} change ({'accepted' if change < 0.2 else 'major rework'})")


if __name__ == "__main__":
    main()
