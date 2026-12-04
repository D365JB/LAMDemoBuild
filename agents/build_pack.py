"""Bundles every agents/<ID>-*/prompt.md + schema.json (+ optional agent.json) into one JSON file for the AGENT_PACK env var.

  python agents/build_pack.py [out=infra/agent-pack.json]

Output: {"A04": {"prompt": str, "schema": dict, "version": "<10-char content hash>", ...agent.json keys}}.
agent.json is optional, e.g. {"nonempty": ["lines"], "threshold": 0.7}.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def build():
    pack = {}
    for d in sorted(os.listdir(HERE)):
        folder = os.path.join(HERE, d)
        prompt, schema = os.path.join(folder, "prompt.md"), os.path.join(folder, "schema.json")
        if not (os.path.isdir(folder) and os.path.isfile(prompt) and os.path.isfile(schema)):
            continue
        text = open(prompt, encoding="utf-8").read().strip()
        raw = open(schema, encoding="utf-8").read()
        entry = {"prompt": text, "schema": json.loads(raw)}
        extra = os.path.join(folder, "agent.json")
        if os.path.isfile(extra):
            entry.update(json.load(open(extra, encoding="utf-8")))
        entry["version"] = hashlib.sha256((text + raw + json.dumps(entry.get("nonempty"))).encode()).hexdigest()[:10]
        pack[d.split("-")[0]] = entry
    return pack


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "infra", "agent-pack.json")
    pack = build()
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pack, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"agent pack: {', '.join(f'{k}@{v['version']}' for k, v in pack.items()) or '(empty)'} -> {os.path.normpath(out)}")
