"""Read-only AFS progress. Use exact batch prefixes to exclude old attempts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import gateway_log, mempa_plans
from tools.collect import read_json

EXP = "exp_v1_slai_qwen3_8"


def monitors(root, now):
    result = {}
    for hb in (root / "logs/watchdog").glob("*/heartbeat.json"):
        h = read_json(hb)
        age = int(now - h.get("time", 0))
        stats = h.get("metrics", {})
        issues = Counter()
        events = hb.with_name("events.jsonl")
        if events.is_file():
            with events.open(encoding="utf8", errors="replace") as f:
                for line in f:
                    try:
                        event = json.loads(line)
                        if now - event["time"] <= 1800:
                            issues[event["kind"]] += 1
                    except (ValueError, KeyError, TypeError):
                        continue
        targets = Counter()
        for request in (hb.parent / "context_requests").glob("*.json"):
            row = read_json(request)
            targets[str(row.get("suggested") or "review")] += 1
        result[hb.parent.name] = dict(age_s=age, stale=age>60, context=h.get("context"),
            workers=len(h.get("workers", [])), running=stats.get("num_requests_running"),
            waiting=stats.get("num_requests_waiting"), preemptions=stats.get("num_preemptions_total"),
            seconds_without_engine_progress=int(now-h.get("progress",now)),
            recent_events=dict(issues), context_requests=dict(targets))
    return result


def summarize(root, prefixes, now=None, idle=600):
    now = time.time() if now is None else now
    groups = defaultdict(Counter)
    stale = []
    for folder in (root / "results" / EXP).glob("*/*/*/*/attempts"):
        run = folder.parent
        if not run.name.startswith(tuple(prefixes)):
            continue
        latest = max((p for p in folder.glob("a*") if p.is_dir() and p.name[1:].isdigit()),
                     key=lambda p: int(p.name[1:]), default=None)
        if latest is None:
            continue
        bench = run.parents[2].name
        group = groups[bench]
        stages = read_json(latest / "status.json").get("stages", {})
        state = stages.get("worker", {}).get("status", "unknown")
        group[state] += 1
        calls = gateway_log(latest)
        last = latest.stat().st_mtime
        if calls.exists():
            last = max(last, calls.stat().st_mtime)
            with calls.open(encoding="utf8", errors="replace") as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("kind") != "gateway_call":
                        continue
                    group["requests"] += 1
                    if row.get("status") != 200:
                        group["http_errors"] += 1
                    if row.get("time", 0) >= now - 300:
                        group["calls_5m"] += 1
        for trace in (latest / "traces").glob("*/*.jsonl"):
            if trace.stat().st_size:
                group["trace_files"] += 1
                at = trace.stat().st_mtime
                last = max(last, at)
                if at >= now - 300:
                    group["traces_5m"] += 1
        if bench == "mempa":
            plans = mempa_plans(latest)
            if len(plans) == 1:
                ledger = plans[0].with_name("ledger.json")
                if ledger.exists():
                    last = max(last, ledger.stat().st_mtime)
                for step in read_json(ledger).get("steps", {}).values():
                    if step.get("failure_kind") or step.get("error"):
                        group["error_" + str(step.get("failure_kind") or "other")] += 1
                    elif step.get("status") in ("done", "completed"):
                        group["steps_done"] += 1
        if state == "running" and now-last > idle:
            stale.append([run.name, latest.name, int(now-last)])
            group["idle"] += 1
        if state != "completed" or stages.get("verification", {}).get("status") != "passed":
            continue
        check = read_json(latest / "checks.json")
        if check.get("status") != "passed" or check.get("run_id") != run.name:
            continue
        manifest = read_json(run / "manifest.json")
        if manifest.get("attempt_id") != latest.name or manifest.get("run_id") != run.name:
            continue
        if read_json(latest / "worker_result.json").get("status") != "completed":
            continue
        if manifest.get("development_uncalibrated") is True:
            group["diagnostics_passed"] += 1
        elif manifest.get("calibrated") and read_json(latest / "scores.json"):
            group["calibrated_passed"] += 1
    return {"groups": dict(groups), "idle_attempts": sorted(stale), "watchdogs": monitors(root, now)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefixes", nargs="+")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--idle", type=int, default=600)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root, args.prefixes, idle=args.idle), sort_keys=True))
