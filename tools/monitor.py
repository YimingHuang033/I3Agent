#!/usr/bin/env python3
"""Read-only run monitor.

Scans results/ attempt status, logs and usage, then prints alerts. It never
starts, stops or edits a run. Intended for the agent ops loop (or a human
watching the same files).
"""

from __future__ import annotations

import sys
import argparse
import json
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import attempt_logs, gateway_log


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def read_usage(path: Path) -> dict[str, Any]:
    calls = tokens = errors = 0
    if not path.exists():
        return {"calls": 0, "tokens": 0, "errors": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get("role") == "actor" and row.get("stage") != "summary":
            calls += 1
        usage = row.get("usage") or {}
        tokens += int(row.get("input_tokens") or usage.get("prompt_tokens") or 0)
        tokens += int(row.get("output_tokens") or usage.get("completion_tokens") or 0)
        if row.get("error"):
            errors += 1
    return {"calls": calls, "tokens": tokens, "errors": errors}


def scan(results_root: Path, stale_minutes: int) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    now = time.time()
    for status_path in results_root.glob("*/*/*/*/*/attempts/*/status.json"):
        attempt = status_path.parent
        status = read_json(status_path)
        stages = status.get("stages") or {}
        worker = stages.get("worker") or {}
        state = worker.get("status") or "not_started"
        activity_paths = [
            status_path, gateway_log(attempt), attempt_logs(attempt) / "worker.log",
            attempt_logs(attempt) / "controller.jsonl",
        ]
        last_activity = max(path.stat().st_mtime for path in activity_paths if path.exists())
        age_min = (now - last_activity) / 60
        usage_path = attempt / "usage.jsonl"
        if not usage_path.exists():
            usage_path = gateway_log(attempt)
        usage = read_usage(usage_path)
        scores = (attempt / "scores.json").exists()
        checks = (attempt / "checks.json").exists()
        cell = "/".join(status_path.parts[-8:-3])
        if state == "running" and age_min > stale_minutes:
            alerts.append({"alert": "A-LIVENESS", "cell": cell, "age_min": round(age_min, 1), "evidence": str(status_path)})
        if state == "blocked":
            alerts.append({"alert": "A-ENV", "cell": cell, "evidence": str(status_path)})
        if state == "failed":
            alerts.append({"alert": "A-PROVIDER", "cell": cell, "evidence": str(status_path)})
        if state == "completed" and not scores:
            alerts.append({"alert": "A-ARTIFACT", "cell": cell, "detail": "completed without scores.json", "evidence": str(attempt)})
        if usage["errors"]:
            alerts.append({"alert": "A-PROVIDER", "cell": cell, "detail": f"usage errors={usage['errors']}", "evidence": str(usage_path)})
        if checks:
            data = read_json(attempt / "checks.json")
            if isinstance(data, dict) and data.get("status") == "failed":
                alerts.append({"alert": "A-ARTIFACT", "cell": cell, "detail": "checks.json failed", "evidence": str(attempt / "checks.json")})
    return alerts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-root", default=str(ROOT / "results"))
    parser.add_argument("--stale-minutes", type=int, default=30)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    alerts = scan(Path(args.results_root), args.stale_minutes)
    if args.json:
        print(json.dumps({"alerts": alerts}, ensure_ascii=False, indent=2))
    else:
        if not alerts:
            print("no alerts")
        for item in alerts:
            print(f"{item['alert']:>12}  {item.get('cell','')}  {item.get('detail','')}  {item.get('evidence','')}")
    return 1 if alerts else 0


if __name__ == "__main__":
    raise SystemExit(main())
