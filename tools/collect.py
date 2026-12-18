#!/usr/bin/env python3
"""Collect attempt artifacts into run-level summary.json files."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def mempa_evidence(attempt: Path, checks: dict) -> bool:
    """Short, unscored MemPA runs prove connectivity with a ledger and transcripts."""
    worker = read_json(attempt / "worker_config.json")
    if (worker.get("settings", {}).get("score") is not False or checks.get("score") is not False
            or read_json(attempt / "native_result.json").get("status") != "completed"
            or type(checks.get("judge_calls")) is not int or checks["judge_calls"] < 1):
        return False
    steps = checks.get("steps")
    files = checks.get("transcripts")
    if not isinstance(steps, dict) or not steps or not isinstance(files, list) or len(files) != len(steps):
        return False
    base = (attempt / str(checks.get("native_run_dir", "")).replace("\\", "/")).resolve()
    if not base.is_relative_to((attempt / "native").resolve()):
        return False
    ledger = read_json(base / "ledger.json").get("steps") or {}
    if not isinstance(ledger, dict) or set(ledger) != set(steps):
        return False
    for step, status in steps.items():
        row = ledger[step]
        if (not isinstance(row, dict) or not isinstance(row.get("artifacts"), dict)
                or status not in ("done", "completed") or row.get("status") != status
                or row.get("error") or row.get("failure_kind")):
            return False
        relative = (row.get("artifacts") or {}).get("transcript_jsonl")
        if not isinstance(relative, str) or relative.replace("\\", "/") not in {
            str(f).replace("\\", "/") for f in files
        }:
            return False
        path = (base / relative.replace("\\", "/")).resolve()
        if not path.is_relative_to(base) or not path.is_file() or not path.stat().st_size:
            return False
    return True


def attempt_status(attempt: Path, *, require_checks: bool = False, unscored_mempa=False) -> str:
    status = read_json(attempt / "status.json")
    stages = status.get("stages") or {}
    worker = stages.get("worker") or {}
    state = str(worker.get("status") or "")
    result_file = attempt / "worker_result.json"
    if result_file.exists():
        result_state = read_json(result_file).get("status")
        if not result_state:
            return "incomplete_artifacts"
        if not state or (state == "completed" and result_state != "completed"):
            state = str(result_state)
    elif require_checks and state == "completed":
        return "incomplete_artifacts"
    state = state or "not_started"
    if (stages.get("verification") or {}).get("status") == "failed":
        return "checks_failed"
    if state in {"completed", "smoke_passed", "formal_passed"}:
        checks = read_json(attempt / "checks.json")
        if checks.get("status") == "failed":
            return "checks_failed"
        if (require_checks and checks.get("run_id")
                and checks["run_id"] != attempt.parent.parent.name):
            return "checks_mismatch"
        if require_checks and checks.get("status") != "passed":
            return "unverified"
        if require_checks and unscored_mempa and checks.get("score") is False:
            if not mempa_evidence(attempt, checks):
                return "incomplete_artifacts"
        elif require_checks and not read_json(attempt / "scores.json"):
            return "incomplete_artifacts"
    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment", default=None)
    args = parser.parse_args(argv)
    summaries = []
    pattern = "results/*/*/*/*/*/manifest.json"
    for manifest_path in ROOT.glob(pattern):
        if args.experiment and manifest_path.parts[-6] != args.experiment:
            continue
        run_dir = manifest_path.parent
        summary_path = run_dir / "summary.json"
        manifest = read_json(manifest_path)
        experiment = manifest_path.parts[-6]
        require_checks = experiment in {"main", "local-smoke2", "exp_v1_slai_qwen3_8"} or experiment.startswith("smoke")
        unscored = experiment in {"smoke", "smoke2", "local-smoke2"} and manifest_path.parts[-5] == "mempa"
        attempts = []
        for attempt in sorted((run_dir / "attempts").glob("*")):
            if not attempt.is_dir():
                continue
            attempts.append(
                {
                    "attempt_id": attempt.name,
                    "status": attempt_status(attempt, require_checks=require_checks, unscored_mempa=unscored),
                    "updated_at": datetime.fromtimestamp(attempt.stat().st_mtime).isoformat(),
                    "scores": str(attempt / "scores.json") if (attempt / "scores.json").exists() else None,
                    "worker_result": str(attempt / "worker_result.json") if (attempt / "worker_result.json").exists() else None,
                    "checks": str(attempt / "checks.json") if (attempt / "checks.json").exists() else None,
                    "checks_status": read_json(attempt / "checks.json").get("status"),
                }
            )
        successful = [item for item in attempts if item["status"] in {"completed", "smoke_passed", "formal_passed"}]
        selected = max(successful, key=lambda item: item["updated_at"]) if successful else None
        # A check can finish after a retry. Directory mtime is not execution order.
        if successful and all(a["attempt_id"][1:].isdigit() for a in successful):
            selected = max(successful, key=lambda item: int(item["attempt_id"][1:]))
        summary = {
            "run_id": manifest.get("run_id"),
            "experiment": manifest.get("experiment"),
            "benchmark": manifest.get("benchmark"),
            "method": manifest.get("method"),
            "strategies": manifest.get("strategies"),
            "development_uncalibrated": manifest.get("development_uncalibrated"),
            "disabled": manifest.get("disabled"),
            "calibrated": manifest.get("calibrated"),
            "model_id": manifest.get("model_id"),
            "cases": manifest.get("cases"),
            "attempts": attempts,
            "selected_attempt": selected["attempt_id"] if selected else None,
            "selected_status": selected["status"] if selected else (attempts[-1]["status"] if attempts else "not_started"),
            "dedupe_key": {
                "run_id": manifest.get("run_id"),
                "benchmark": manifest.get("benchmark"),
                "method": manifest.get("method"),
                "model": manifest.get("model_id"),
            },
            "missing_reason": None if selected else "no successful attempt",
            "updated_at": datetime.now().isoformat(),
        }
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        summaries.append(summary)
    print(json.dumps({"collected": len(summaries)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
