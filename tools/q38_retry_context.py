"""Prepare length-specific retry plans from terminal context failures only."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.q38_watchdog import next_context, classify

EXP = "exp_v1_slai_qwen3_8"


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def retries(root, plan, ceiling, output_budget=8192):
    requests = {}
    for path in (root / "logs/watchdog").glob("*/context_requests/*.json"):
        data = read(path)
        key = data.get("run")
        if key and data.get("time",0) > requests.get(key,{}).get("time",0):
            requests[key] = data
    by_id = {r["id"]:r for r in plan}
    for key, data in requests.items():
        rid, _, att = key.rpartition(".")
        if rid not in by_id or not att.startswith("a") or not att[1:].isdigit():
            continue
        row = by_id[rid]
        if any(Path(value).name != value or value in ("", ".", "..")
               for value in [row["benchmark"],row["method"],rid]):
            raise ValueError("invalid run path")
        base = Path(EXP, row["benchmark"], row["method"], "qwen38-27b")
        result = root / "results" / base / rid
        manifest = read(result / "manifest.json")
        if manifest.get("attempt_id") != att or manifest.get("run_id") != rid:
            continue
        if any(read(d/"worker_result.json").get("status") == "completed"
               for d in (result/"attempts").glob("a*")):
            continue
        worker = read(result/"attempts"/att/"status.json").get("stages",{}).get("worker",{})
        if worker.get("status") != "failed":
            continue
        log = root / "logs" / base / rid / "attempts" / att / "gateway.jsonl"
        if not log.exists():
            continue
        last_actor = None
        with log.open(encoding="utf8") as fp:
            for line in fp:
                try:
                    call = json.loads(line)
                except ValueError:
                    continue
                if call.get("role") == "actor" and call.get("kind") == "gateway_call":
                    last_actor = call
        if not last_actor or classify(last_actor)[0] != "context":
            continue
        budget = max(output_budget, manifest.get("upstream_roles",{}).get("actor",{}).get("max_tokens",0))
        target = next_context(data["current"],ceiling,data.get("prompt",0),budget)
        if not target:
            yield dict(row, requires_review="exceeds_native_limit", min_context=None)
            continue
        new = f"{rid}-ctx{target}"
        if (root/"results"/base/new).exists():
            continue
        yield dict(row,id=new,run_id=new,parent_run=rid,parent_attempt=att,min_context=target)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--native-limit", type=int, required=True)
    ap.add_argument("--engine-context", type=int)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    plan = [json.loads(line) for line in args.plan.read_text(encoding="utf8").splitlines() if line.strip()]
    groups = {}
    for row in retries(args.root, plan, args.native_limit):
        groups.setdefault(row["min_context"],[]).append(row)
    args.out.mkdir(parents=True, exist_ok=True)
    for size, rows in groups.items():
        if args.engine_context and size and size > args.engine_context:
            print(f"hold {len(rows)} runs for a {size} token allocation")
            continue
        name = f"ctx-{size}.jsonl" if size else "review-only.jsonl"
        with (args.out/name).open("x", encoding="utf8") as f:
            for row in rows:
                f.write(json.dumps(row,ensure_ascii=False)+"\n")
        print(name, len(rows))


if __name__ == "__main__":
    main()
