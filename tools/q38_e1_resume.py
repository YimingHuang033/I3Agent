"""Construct a fresh E1-only plan from native evidence after stopping old allocations."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from exp_v1_slai_qwen3_8 import rows, NAME


def read(p):
    try:
        return json.loads(p.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def good(attempt, row):
    checks = read(attempt / "checks.json")
    worker = read(attempt / "worker_config.json")
    status = read(attempt / "status.json").get("stages", {})
    manifest = read(attempt.parents[1]/"manifest.json")
    if (checks.get("status") != "passed" or checks.get("run_id") != attempt.parents[1].name
            or manifest.get("model_profile") != "qwen38-27b" or manifest.get("seed") != 17
            or manifest.get("attempt_id") != attempt.name
            or status.get("worker", {}).get("status") != "completed"
            or status.get("verification", {}).get("status") != "passed"
            or read(attempt/"worker_result.json").get("status") != "completed"
            or any(worker.get(k) != row[k] for k in ("benchmark","method","user","cases"))):
        return False
    if row["benchmark"] == "vita":
        return (worker["settings"].get("memory_type") == "rewrite"
                and not worker["settings"].get("smoke_subtask_ids")
                and checks.get("subtask_coverage", {}).get(row["user"]) == row["expected"])
    if row["benchmark"] == "pi":
        return checks.get("proactiveness_evaluated_tasks") == 20
    return bool(read(attempt/"preference_score.json").get("verified"))


def make_plan(root, previous):
    required = root/"doc/exp_v1_slai_qwen3_8/required.csv"
    with required.open(encoding="utf-8-sig") as f:
        expected = {r["id"]:int(r["steps"]) for r in csv.DictReader(f) if r["experiment"] == "E1"}
    if len(expected) != 189 or sum(expected.values()) != 3255:
        raise ValueError("invalid E1 index")
    covered, pending = [], []
    for row in rows():
        if row["group"] != "main":
            continue
        key = row["id"]
        row["expected"] = expected[key]
        b, m, u = row["benchmark"], row["method"], row["user"]
        found = None
        for release in previous:
            path = release/"results"/NAME/b/m/"qwen38-27b"
            for attempt in sorted(path.glob("*/attempts/a*"), reverse=True):
                rid = attempt.parents[1].name
                if u not in rid or not rid.startswith(("diagB-vita-", "n18-main-", "r19-", "r20-", "fix22-")):
                    continue
                if good(attempt, row):
                    found = str(attempt)
                    break
            if found:
                break
        if found:
            covered.append(dict(source_id=key, attempt=found))
            continue
        settings = row["settings"]
        if b == "vita":
            settings.clear()
            settings.update(memory_type="rewrite", evaluation_type="trajectory", max_steps=50, max_concurrency=1)
        if b == "pi":
            settings["actor_calls_per_case"] = 512
        rid = "fix22-" + key
        row.update(id=rid, run_id=rid, source_id=key)
        if b == "mempa" and m in ("voi","revoir"):
            row["min_context"] = 131072
        pending.append(row)
    # Cycle through groups; cap STITCH in the filler, never occupy a whole card with one isolated row.
    buckets = {}
    for row in pending:
        buckets.setdefault((row["benchmark"],row["method"]), []).append(row)
    queue = []
    while any(buckets.values()):
        for bucket in buckets.values():
            if bucket:
                queue.append(bucket.pop(0))
    if len(covered)+len(queue) != 189:
        raise ValueError("coverage mismatch")
    return covered, queue


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    covered, todo = make_plan(Path(__file__).resolve().parents[1], args.previous)
    for path, items in [(args.out.with_suffix(".accepted.jsonl"), covered),(args.out,todo)]:
        with path.open("x",encoding="utf8") as f:
            for r in items:
                print(json.dumps(r, ensure_ascii=False),file=f)
    print(len(covered),len(todo),Counter((r["benchmark"],r["method"]) for r in todo))
