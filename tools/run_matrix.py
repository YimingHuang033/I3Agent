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
import comparison


def cells_from_config(experiment: str, benchmarks: list[str], methods: list[str], model: str) -> list[dict]:
    if experiment == "main":
        return comparison.expand(ROOT, benchmarks, methods, model)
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
    parser.add_argument("--calibration", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--run-prefix", default=None)
    args = parser.parse_args(argv)

    if args.experiment == "exp_v1_slai_qwen3_8":
        parser.error("Use the dedicated two-policy queue in doc/exp_v1_slai_qwen3_8/v1.md")
    benchmarks = [item.strip() for item in args.benchmarks.split(",") if item.strip()]
    default_methods = "stateforge,voi,revoir,stitch_official" if args.experiment in {"smoke2", "local-smoke2"} else "native,stitch_official,stateforge,voi,revoir,ours"
    if args.experiment == "main":
        default_methods = ",".join(comparison.methods(ROOT))
    methods = [item.strip() for item in (args.methods or default_methods).split(",") if item.strip()]
    if args.experiment in {"smoke2", "local-smoke2"} and {"ours", "ours_full", "ours_partial", "ours_full_scope", "ours_full_value"}.intersection(methods):
        parser.error("ours is outside the current baseline-only smoke2 scope")
    if args.experiment == "main":
        if not methods or not benchmarks:
            parser.error("empty selection")
        if not set(benchmarks) <= set(comparison.panel(ROOT)["benchmarks"]):
            parser.error("unknown main benchmark")
        if not set(methods) <= set(comparison.methods(ROOT)):
            parser.error("unknown main method")
        if len(methods) != len(set(methods)) or len(benchmarks) != len(set(benchmarks)):
            parser.error("duplicate methods or benchmarks")
        if args.execute and set(methods).intersection(comparison.panel(ROOT)["candidates"]):
            if not args.calibration:
                parser.error("provide --calibration before starting the main comparison")
            profiles = json.loads(args.calibration.read_text(encoding="utf8"))
            for b in benchmarks:
                for method in set(methods).intersection(comparison.panel(ROOT)["candidates"]):
                    key = f"{b}/{args.model}/{method}"
                    if not profiles.get(key, {}).get("users"):
                        parser.error(f"missing profile {key}")
                    for sample in comparison.samples(ROOT, b):
                        owners = sample["cases"] if b == "vita" else [sample["user"]]
                        if set(owners).intersection(profiles[key]["users"]):
                            parser.error(f"calibration overlap for {key}")
    cells = cells_from_config(args.experiment, benchmarks, methods, args.model)
    prefix = args.run_prefix or datetime.now().strftime("m%Y%m%d_%H%M%S")
    if args.experiment == "main":
        if run_one.sanitize(prefix) != prefix:
            parser.error("use only letters, numbers, dot, hyphen or underscore in the prefix")
        target = ROOT / "results/main" / f"matrix-{prefix}.json"
        if target.exists():
            parser.error("main prefix already recorded, use a new run prefix")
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
        if cell.get("settings"):
            argv_one += ["--settings-json", json.dumps(cell["settings"])]
        if cell.get("seed") is not None:
            argv_one += ["--seed", str(cell["seed"])]
        if args.calibration and method in ("ours_full", "ours_partial"):
            argv_one += ["--calibration", str(args.calibration)]
        if args.execute:
            argv_one.append("--execute")
        try:
            code = run_one.main(argv_one)
        except Exception as exc:
            if args.experiment != "main":
                raise
            print(f"main cell {run_id} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            code = 1
        results.append({"user": user, "cases": cases, "benchmark": benchmark, "method": method, "model": model, "run_id": run_id, "exit_code": code})
    out = ROOT / "results" / args.experiment / "matrix.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(dict(experiment=args.experiment, model=args.model, execute=args.execute,
                              cells=results), ensure_ascii=False, indent=2) + "\n"
    out.write_text(payload, encoding="utf-8")
    if args.experiment == "main":
        out = out.with_name(f"matrix-{prefix}.json")
        out.write_text(payload, encoding="utf-8")
    print(json.dumps({"experiment": args.experiment, "cells": len(results), "matrix": str(out)}, ensure_ascii=False))
    return 0 if all(item["exit_code"] == 0 for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
