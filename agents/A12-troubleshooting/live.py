"""A12 live runner for run_eval.py --live.

Default: calls the deployed /api/kb/search (the governed retrieval Copilot Studio uses) and checks which articles a
question can be answered from. With A12_DIRECTLINE_SECRET set: talks to the published Lam Troubleshooter over Direct Line
and reads the citations and the escalation offer from its reply (end-to-end, including Copilot Studio's generative answer).
"""
import json
import os
import re
import subprocess
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KB_RE = re.compile(r"KB-\d{4}")
_key = {}


def _post(url, body, headers):
    r = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json", **headers})
    return json.loads(urllib.request.urlopen(r, timeout=90).read() or b"{}")


def _service():
    if not _key:
        out = json.load(open(os.environ.get("LAM_DEPLOY_OUTPUT") or os.path.join(ROOT, "infra", "deploy-output.json"), encoding="utf-8-sig"))
        key = subprocess.run(f"az containerapp secret show -g {out['resourceGroup']} -n {out['appName']} --secret-name lam-key --query value -o tsv",
                             shell=True, capture_output=True, text=True).stdout.strip()
        _key.update(base=out["baseUrl"].rstrip("/"), key=key)
    return _key


def _search(test):
    s = _service()
    t0 = time.time()
    r = _post(f"{s['base']}/api/kb/search", test["input"], {"x-lam-key": s["key"]})
    cited = sorted({x["id"].split(" ")[0] for x in r["results"]})
    return {"output": {"answered": r["answerable"], "citations": cited, "escalate": not r["answerable"],
                       "filtered": r["filtered"]}, "citations": cited, "latency_ms": int((time.time() - t0) * 1000), "path": "Search"}


def _directline(test, secret):
    base, h = "https://directline.botframework.com/v3/directline", {"Authorization": f"Bearer {secret}"}
    t0 = time.time()
    conv = _post(f"{base}/conversations", {}, h)["conversationId"]
    text = f"WO {test['input']['workOrder']}: {test['input']['question']}"
    _post(f"{base}/conversations/{conv}/activities", {"type": "message", "from": {"id": "lam-eval"}, "text": text}, h)
    replies, wm, quiet = [], None, 0
    while time.time() - t0 < 90 and quiet < 3:
        url = f"{base}/conversations/{conv}/activities" + (f"?watermark={wm}" if wm else "")
        r = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30).read())
        wm = r.get("watermark")
        new = [a for a in r["activities"] if a.get("from", {}).get("id") != "lam-eval" and a.get("type") == "message"]
        replies += new
        quiet = quiet + 1 if replies and not new else 0
        time.sleep(2)
    blob = json.dumps(replies, ensure_ascii=False)
    cited = sorted(set(KB_RE.findall(blob)))
    answer = "\n".join(a.get("text") or "" for a in replies)
    return {"output": {"answer": answer, "citations": cited, "escalate": bool(re.search(r"escalat|product support", blob, re.I))},
            "citations": cited, "latency_ms": int((time.time() - t0) * 1000), "path": "Copilot Studio"}


def run(test):
    secret = os.environ.get("A12_DIRECTLINE_SECRET")
    try:
        return _directline(test, secret) if secret else _search(test)
    except Exception as e:  # reported as a failed test, not a crash of the run
        return {"output": None, "error": str(e)[:300]}
