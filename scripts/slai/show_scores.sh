#!/usr/bin/env bash
# Print the numeric score fields of one finished attempt directory.
set -uo pipefail
RUN=${1:?usage: show_scores.sh <attempt dir>}

python3 - "$RUN" <<'PY'
import json, os, sys

run = sys.argv[1]
print("dir:", run)
for name in ("status.json", "worker_result.json", "scores.json"):
    path = os.path.join(run, name)
    if not os.path.exists(path):
        print(f"{name}: missing")
        continue
    if name == "scores.json":
        data = json.load(open(path))
        print("scores.json numeric fields:")
        def walk(node, prefix=""):
            if isinstance(node, dict):
                for key, val in node.items():
                    if isinstance(val, bool):
                        continue
                    if isinstance(val, (int, float)) and any(t in key.lower() for t in ("score", "reward", "pass", "success", "rate")):
                        print(f"  {prefix}{key} = {val}")
                    else:
                        walk(val, prefix + key + ".")
            elif isinstance(node, list):
                for idx, val in enumerate(node[:8]):
                    walk(val, prefix + f"[{idx}].")
        walk(data)
    else:
        data = json.load(open(path))
        stages = data.get("stages", {})
        print(f"{name}: " + ", ".join(f"{k}={v.get('status')}" for k, v in stages.items()))
PY
