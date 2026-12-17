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
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def attempt_status(attempt: Path, *, require_checks: bool = False) -> str:
    status = read_json(attempt / "status.json")
    stages = status.get("stages") or {}
    worker = stages.get("worker") or {}
    state = str(worker.get("status") or "")
    if not state and (attempt / "worker_result.json").exists():
        state = str(read_json(attempt / "worker_result.json").get("status") or "completed")
    state = state or "not_started"
    if state in {"completed", "smoke_passed", "formal_passed"}:
        checks = read_json(attempt / "checks.json")
        if checks.get("status") == "failed":
            return "checks_failed"
        if require_checks and checks.get("status") != "passed":
            return "unverified"
        if require_checks and not (attempt / "scores.json").exists():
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
        require_checks = (manifest.get("experiment") == "main" or
                          str(manifest.get("experiment") or "").startswith("smoke"))
        attempts = []
        for attempt in sorted((run_dir / "attempts").glob("*")):
            if not attempt.is_dir():
                continue
            attempts.append(
                {
                    "attempt_id": attempt.name,
                    "status": attempt_status(attempt, require_checks=require_checks),
                    "updated_at": datetime.fromtimestamp(attempt.stat().st_mtime).isoformat(),
                    "scores": str(attempt / "scores.json") if (attempt / "scores.json").exists() else None,
                    "worker_result": str(attempt / "worker_result.json") if (attempt / "worker_result.json").exists() else None,
                    "checks": str(attempt / "checks.json") if (attempt / "checks.json").exists() else None,
                    "checks_status": read_json(attempt / "checks.json").get("status"),
                }
            )
        successful = [item for item in attempts if item["status"] in {"completed", "smoke_passed", "formal_passed"}]
        selected = max(successful, key=lambda item: item["updated_at"]) if successful else None
        summary = {
            "run_id": manifest.get("run_id"),
            "experiment": manifest.get("experiment"),
            "benchmark": manifest.get("benchmark"),
            "method": manifest.get("method"),
            "strategies": manifest.get("strategies"),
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
