#!/usr/bin/env python3
"""Single-cell runner resolving native CLI argv, manifest, and attempt directories."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters import create_adapter
from methods.base import atomic_write_json

REPO_DIR_BY_BENCHMARK = {
    "pi": "Pi-Bench",
    "vita": "VitaBench-2.0",
    "mempa": "MemPABench",
    "lifesim": "LifeSim",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one (benchmark, method) cell")
    parser.add_argument("--experiment", required=True, choices=["smoke", "subset", "main"])
    parser.add_argument("--benchmark", required=True, choices=sorted(REPO_DIR_BY_BENCHMARK))
    parser.add_argument("--method", required=True)
    parser.add_argument("--model-id", default="default-actor")
    parser.add_argument("--model-config", default="config/models/default.yaml")
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S"))
    parser.add_argument("--dry-run", action="store_true", help="Resolve manifest and native argv without executing")
    args = parser.parse_args()

    repo_root = ROOT / REPO_DIR_BY_BENCHMARK[args.benchmark]
    adapter = create_adapter(args.benchmark, str(repo_root))
    run_dir = ROOT / "results" / args.experiment / args.benchmark / args.method / args.model_id / args.run_id
    attempt_dir = run_dir / "attempts" / "attempt_001"

    default_spec = {
        "pi": {"model_id": args.model_id, "user_id": "researcher", "task_ids": ["researcher_task_001", "researcher_task_004", "researcher_task_006"]},
        "vita": {"domain": "personalization", "task_ids": ["U010122"]},
        "mempa": {"run_id": args.run_id, "persona_id": "user_a", "acc_range": "1-15" if args.experiment == "smoke" else "1-108"},
        "lifesim": {"seq_ids": ["event_childcare_154910448"], "n_events_per_sequence": 2 if args.experiment == "smoke" else 10},
    }[args.benchmark]

    argv = adapter.build_native_command(default_spec, attempt_dir)
    manifest = {
        "experiment": args.experiment,
        "benchmark": args.benchmark,
        "method": args.method,
        "model_id": args.model_id,
        "run_id": args.run_id,
        "decision_boundary": adapter.decision_boundary,
        "frozen_memory_config": adapter.frozen_memory_config,
        "native_cwd": str(repo_root),
        "native_argv": argv,
        "dry_run": args.dry_run,
    }

    if args.dry_run:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0

    atomic_write_json(run_dir / "manifest.json", manifest)
    atomic_write_json(attempt_dir / "status.json", {"run": "not_started", "score": "not_started", "archive": "not_started"})
    raise RuntimeError("Live execution disabled until check_env.py reports ready and native workers are configured.")


if __name__ == "__main__":
    raise SystemExit(main())
