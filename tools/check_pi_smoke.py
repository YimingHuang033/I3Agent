#!/usr/bin/env python3
"""Verify a completed Pi-Bench smoke using only its stored native artifacts."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__" and os.name == "nt" and not sys.flags.utf8_mode:
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import attempt_logs, gateway_log
from methods.core import dump


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(attempt: Path):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    manifest = read(attempt.parent.parent / "manifest.json")
    require(manifest["experiment"] in {"smoke", "smoke2", "local-smoke2", "main", "exp_v1_slai_qwen3_8"} and manifest["benchmark"] == "pi", "Expected a Pi smoke")
    require(manifest["cases"], "Pi selection is empty")

    worker = read(attempt / "worker_result.json")
    require(worker.get("status") == "completed", "Worker did not complete")
    native = read(attempt / "native_run.json")
    require(native.get("status") in {"COMPLETED", "EXITED_BY_USER"}, "Native Pi run did not end normally")
    tasks = native.get("tasks") or []
    require(len(tasks) == len(manifest["cases"]), "Native task count differs from selection")
    require(all(task.get("status") in {"SUCCESS", "MAX_TURNS", "EXITED_BY_USER"} for task in tasks), "Native Pi task ended in ERROR/TIMEOUT")

    scores = read(attempt / "scores.json")
    require(scores == worker.get("scores"), "Stored scores disagree")
    score_paths = scores.get("score_paths") or []
    require(score_paths, "Native evaluator produced no score file")
    for path in score_paths:
        payload = read(Path(path))
        require(payload.get("task_count", 0) >= 1, "Evaluation result has no task")

    traces = list((attempt / "native_traces").rglob("*.json"))
    require(traces, "No native trace produced")
    evidence = attempt / "native_outputs"
    require(evidence.exists(), "No native evaluation outputs")

    log = (attempt_logs(attempt) / "worker.log").read_text(encoding="utf-8")
    require("RPC server error" not in log, "Controller RPC server error")
    rpc_errors = 0
    controller = attempt_logs(attempt) / "controller.jsonl"
    if controller.exists():
        rpc_errors = sum(
            json.loads(line).get("kind") == "rpc_error"
            for line in controller.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    require(rpc_errors == 0, "Controller recorded RPC errors")

    calls = [json.loads(line) for line in gateway_log(attempt).read_text(encoding="utf-8").splitlines()]
    calls = [row for row in calls if row.get("kind") == "gateway_call"]
    require(calls, "No gateway calls recorded")
    require(all(row.get("status") == 200 for row in calls), "Failed model call")
    truncated = [row for row in calls if "length" in (row.get("finish_reasons") or [])]
    if manifest.get("experiment") != "exp_v1_slai_qwen3_8":
        require(not truncated, "Model response truncated at token limit")

    checks = {
        "status": "passed",
        "run_id": manifest["run_id"],
        "verified_at": datetime.now().isoformat(),
        "cases": manifest["cases"],
        "native_task_statuses": {task.get("task_id"): task.get("status") for task in tasks},
        "checklist_evaluated_tasks": scores.get("checklist_evaluated_tasks"),
        "proactiveness_evaluated_tasks": scores.get("proactiveness_evaluated_tasks"),
        "checklist_not_applicable": scores.get("checklist_not_applicable", []),
        "calls": len(calls),
        "truncated_calls": len(truncated),
        "truncation_roles": sorted({row.get("role", "") for row in truncated}),
        "trace_files": len(traces),
        "controller_rpc_errors": rpc_errors,
    }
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
