#!/usr/bin/env python3
"""Verify a completed MemPABench smoke from its native ledger and transcripts."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

if __name__ == "__main__" and os.name == "nt" and not sys.flags.utf8_mode:
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import attempt_logs, gateway_log, mempa_plans
from methods.core import dump


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_cut(plan, config):
    """Native plans describe ranges in steps, not necessarily in acc_range."""
    user = config["user"]
    require(plan["persona_id"] == config["settings"]["persona_id"] == user, "persona mismatch")
    require(plan["memory_condition"] == config["settings"]["memory_condition"], "memory mismatch")
    end = int(config["settings"]["acc_range"].split("-")[1])
    steps = plan["steps"]
    actual = [s["acc_num"] for s in steps if s["kind"] in ("accumulation", "forced_event")]
    require(actual == list(range(1, end + 1)), "unexpected native timeline")
    require(len({s["step_id"] for s in steps}) == len(steps), "duplicate step")
    probes = [s["before_acc_num"] for s in steps if s["kind"] == "pre_event_probe"]
    require(probes == list(range(15, end + 1, 15)), "unexpected probe times")
    require(not any(s["kind"] == "final_probe" for s in steps), "unexpected final probe")
    if end > 1:
        counts = {"user_a":35, "user_c":30, "user_d":43}
        require(sum(not s.get("placeholder") and s["kind"] != "pre_event_probe"
                    for s in steps) == counts[user], "interaction count mismatch")


def verify(attempt: Path):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    manifest = read(attempt.parent.parent / "manifest.json")
    require(manifest["experiment"] in {"smoke", "smoke2", "local-smoke2", "main", "exp_v1_slai_qwen3_8"} and manifest["benchmark"] == "mempa", "Expected a MemPA smoke")
    worker = read(attempt / "worker_result.json")
    require(worker.get("status") == "completed", "Worker did not complete")

    plans = mempa_plans(attempt)
    require(len(plans) == 1, f"expected exactly one run_plan.yaml, found {len(plans)}")
    run_dir = plans[0].parent
    plan = yaml.safe_load(plans[0].read_text(encoding="utf-8")) or {}
    config = read(attempt / "worker_config.json")
    diagnostic = (manifest["experiment"] == "exp_v1_slai_qwen3_8"
                  and manifest.get("development_uncalibrated") is True
                  and config["settings"].get("score") is False
                  and (config["settings"].get("acc_range") == "1-1"
                       or (str(config.get("user")) in {"user_a", "user_c", "user_d"}
                           and config["settings"].get("acc_range") ==
                           {"user_a": "1-36", "user_c": "1-31", "user_d": "1-45"}[str(config.get("user"))])))
    formal = manifest["experiment"] in {"main", "exp_v1_slai_qwen3_8"} and not diagnostic
    if formal:
        require(config["settings"]["score"] and config["settings"]["acc_range"] == "1-108",
                "main requires the scored timeline")
        require(plan["persona_id"] == config["user"] == config["settings"]["persona_id"],
                "MemPA persona mismatch")
        require(plan["memory_condition"] == config["settings"]["memory_condition"], "memory mismatch")
        numbers = {s["acc_num"] for s in plan["steps"] if s["kind"] == "accumulation"}
        require(numbers == set(range(1,109)), "incomplete accumulation plan")
        metrics = {f.name: read(f) for f in (run_dir / "metrics").glob("llm__*.json")}
        require(metrics and all(metrics.values()) and metrics == worker.get("metrics")
                == read(attempt / "native_result.json").get("metrics"), "missing or mismatched native metrics")
    elif diagnostic:
        validate_cut(plan, config)
    else:
        require(str(plan.get("acc_range") or "1-1") == str(config["settings"].get("acc_range") or "1-1"),
                "Unexpected accumulation range")

    ledger = read(run_dir / "ledger.json")
    steps = ledger.get("steps") or {}
    require(steps, "Ledger has no steps")
    if formal or diagnostic:
        expected = {s["step_id"] for s in plan["steps"] if not s.get("placeholder")}
        require(expected and expected <= steps.keys(), "ledger is missing planned steps")
        steps = {k: steps[k] for k in expected}
    failed = {
        step_id: row.get("error") or row.get("failure_kind") or row.get("status")
        for step_id, row in steps.items()
        if row.get("status") not in {"done", "completed"} or row.get("error") or row.get("failure_kind")
    }
    require(not failed, f"Native steps did not complete: {failed}")

    transcripts = []
    for step_id, row in steps.items():
        artifacts = row.get("artifacts") or {}
        transcript = run_dir / artifacts.get("transcript_jsonl", "")
        require(transcript.is_file() and transcript.stat().st_size > 0, f"missing transcript for {step_id}")
        require(transcript.read_text(encoding="utf-8").strip(), f"empty transcript for {step_id}")
        transcripts.append(str(transcript.relative_to(run_dir)))

    calls = [json.loads(line) for line in gateway_log(attempt).read_text(encoding="utf-8").splitlines()]
    calls = [row for row in calls if row.get("kind") == "gateway_call"]
    require(calls, "No gateway calls recorded")
    require(all(row.get("status") == 200 for row in calls), "Failed model call")
    judge_calls = [row for row in calls if row.get("role") in {"judge", "live_judge"}]
    require(judge_calls, "No native judge call")
    require(all(row.get("usage") for row in judge_calls), "Judge usage missing")

    log = (attempt_logs(attempt) / "worker.log").read_text(encoding="utf-8")
    require("JudgeUnavailable" not in log, "Judge was unavailable")
    require("Traceback (most recent call last)" not in log, "Worker raised an exception")

    checks = {
        "status": "passed",
        "run_id": manifest["run_id"],
        "verified_at": datetime.now().isoformat(),
        "persona_id": plan.get("persona_id"),
        "acc_range": config["settings"].get("acc_range"),
        "memory_condition": plan.get("memory_condition"),
        "native_run_dir": str(run_dir.relative_to(attempt)),
        "steps": {step_id: row.get("status") for step_id, row in steps.items()},
        "transcripts": transcripts,
        "calls": len(calls),
        "judge_calls": len(judge_calls),
        "score": formal,
        "score_note": "native timeline metrics verified" if formal else "unscored connectivity diagnostic only",
    }
    if formal:
        dump(attempt / "scores.json", metrics)
    dump(attempt / "checks.json", checks)
    print(json.dumps(checks, ensure_ascii=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=Path, required=True)
    attempt = parser.parse_args().attempt.resolve()
    try:
        return verify(attempt)
    except Exception as error:
        if attempt.is_dir():
            dump(attempt / "checks.json", {
                "status": "failed",
                "verified_at": datetime.now().isoformat(),
                "error": f"{type(error).__name__}: {error}",
            })
        raise


if __name__ == "__main__":
    raise SystemExit(main())
