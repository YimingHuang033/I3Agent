#!/usr/bin/env python3
"""Expand and optionally execute an experiment matrix."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_one  # noqa: E402


def cells_from_config(experiment: str, benchmarks: list[str], methods: list[str], model: str) -> list[dict]:
    matrix_path = ROOT / "config/experiments" / experiment / "matrix.yaml"
    if matrix_path.exists():
        data = yaml.safe_load(matrix_path.read_text(encoding="utf-8")) or {}
        cells = list(data.get("cells") or [])
        if cells:
            return cells
    return [
        {"benchmark": benchmark, "method": method, "model": model}
        for benchmark in benchmarks
        for method in methods
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--benchmarks", default="pi,vita,mempa,lifesim")
    parser.add_argument("--methods", default=None)
    parser.add_argument("--model", default="default")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--run-prefix", default=None)
    args = parser.parse_args(argv)

    benchmarks = [item.strip() for item in args.benchmarks.split(",") if item.strip()]
    default_methods = "stateforge,voi,revoir,stitch_official" if args.experiment in {"smoke2", "local-smoke2"} else "native,stitch_official,stateforge,voi,revoir,ours"
    methods = [item.strip() for item in (args.methods or default_methods).split(",") if item.strip()]
    if args.experiment in {"smoke2", "local-smoke2"} and "ours" in methods:
        parser.error("ours is outside the current baseline-only smoke2 scope")
    cells = cells_from_config(args.experiment, benchmarks, methods, args.model)
    prefix = args.run_prefix or datetime.now().strftime("m%Y%m%d_%H%M%S")
    results = []
    for index, cell in enumerate(cells):
        cell = dict(cell)
        benchmark = cell.pop("benchmark")
        method = cell.pop("method")
        model = cell.pop("model", args.model)
        run_id = cell.pop("run_id", f"{prefix}_{index:03d}")
        user = cell.pop("user", None)
        cases = cell.pop("cases", None)
        argv_one = [
            "--experiment", args.experiment,
            "--benchmark", benchmark,
            "--method", method,
            "--model", model,
            "--run-id", run_id,
        ]
        if user:
            argv_one += ["--user", str(user)]
        if cases:
            argv_one += ["--cases", ",".join(str(item) for item in cases)]
        if args.execute:
            argv_one.append("--execute")
        code = run_one.main(argv_one)
        results.append({"benchmark": benchmark, "method": method, "model": model, "run_id": run_id, "exit_code": code})
    out = ROOT / "results" / args.experiment / "matrix.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"experiment": args.experiment, "cells": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"experiment": args.experiment, "cells": len(results), "matrix": str(out)}, ensure_ascii=False))
    return 0 if all(item["exit_code"] == 0 for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
