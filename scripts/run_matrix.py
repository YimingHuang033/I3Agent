#!/usr/bin/env python3
"""Matrix scheduler expanding Smoke / Subset / Main experiments into run_one jobs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MATRIX_PRESETS = {
    "smoke": {
        "methods": ["native", "stitch_official", "stateforge", "voi", "revoir", "ours"],
        "benchmarks": ["pi", "vita", "mempa", "lifesim"],
    },
    "subset": {
        "methods": ["stitch_official", "stateforge", "voi", "revoir", "ours"],
        "benchmarks": ["pi", "vita", "mempa", "lifesim"],
    },
    "main": {
        "methods": ["stitch_official", "stateforge", "voi", "revoir", "ours"],
        "benchmarks": ["pi", "vita", "mempa", "lifesim"],
    },
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Expand I3Agent experiment matrix")
    parser.add_argument("--experiment", required=True, help="Experiment tier (smoke/subset/main) or YAML path")
    parser.add_argument("--model-config", default="config/models/default.yaml")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    tier = Path(args.experiment).stem if args.experiment.endswith(".yaml") else args.experiment
    preset = MATRIX_PRESETS.get(tier)
    if preset is None:
        raise SystemExit(f"Unsupported tier: {tier!r}")

    plan = [
        {"tier": tier, "benchmark": b, "method": m, "status": "not_started"}
        for m in preset["methods"]
        for b in preset["benchmarks"]
    ]
    print(json.dumps({"tier": tier, "total_cells": len(plan), "cells": plan}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
