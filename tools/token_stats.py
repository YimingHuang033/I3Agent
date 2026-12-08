#!/usr/bin/env python3
"""Offline token accounting for I3Agent smoke / experiment estimates.

Reads existing gateway logs under logs/ and legacy results/ trees.  Never calls a
model, never starts a benchmark and never writes into a run directory.

Usage (PowerShell, from the repo root):
    python tools/token_stats.py --results-root <results dir> ^
        --out results/accounting/min_stat_detail.json
    bash scripts/token_stats.sh

The gateway log line shape consumed here is the one already produced by the
audited gateway:

    {"kind": "gateway_call", "time": ..., "role": "actor", "model": "actor",
     "upstream_model": "qwen/qwen3.5-9b", "status": 200, "elapsed": 91.1,
     "finish_reasons": ["stop"],
     "usage": {"prompt_tokens": ..., "completion_tokens": ...,
               "total_tokens": ...,
               "completion_tokens_details": {"reasoning_tokens": ...}}}

Rules applied (see AGENT/min_stat.md §3):
* one JSONL line == one real upstream call, counted once (there is one audited
  gateway layer in these logs); duplicates would need an explicit response id,
  which older runs do not store, so this is recorded as a known limitation;
* reasoning tokens are reported separately and are not added to total again
  (they are already part of completion_tokens);
* missing usage is counted as ``null`` -> excluded from sums and reported as
  ``usage_missing``, never silently as 0.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results-root", action="append", default=[],
                   help="results directory to scan (repeatable). Defaults to the archived clone.")
    p.add_argument("--out", default="results/accounting/min_stat_detail.json",
                   help="machine-readable per-run detail JSON")
    p.add_argument("--forecast-out", default="results/accounting/min_stat_forecast.json",
                   help="machine-readable scope/extrapolation JSON")
    return p.parse_args(argv)


def default_roots() -> list[Path]:
    here = Path(__file__).resolve().parent.parent
    return [
        here / "logs",
        here / "results",
        Path.home() / "Projects" / "backup" / "I3Agent-Benchmarks" / "results",
    ]


def split_path(path: Path, root: Path) -> dict[str, str] | None:
    rel = path.relative_to(root)
    parts = rel.parts
    # <experiment>/<benchmark>/<method>/<model>/<run>/attempts/<attempt>/gateway.jsonl
    if len(parts) < 8 or parts[-1] != "gateway.jsonl" or parts[-3] != "attempts":
        return None
    if len(parts) != 8:
        return None
    return {
        "experiment": parts[0],
        "benchmark": parts[1],
        "method": parts[2],
        "model": parts[3],
        "run": parts[4],
        "attempt": parts[6],
    }


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def scan(root: Path) -> tuple[list[dict], int]:
    runs: list[dict] = []
    files = 0
    if not root.exists():
        return runs, files
    logs_root = root if root.name == "logs" else (root.parent if root.parent.name == "logs" else None)
    for gw in sorted(root.rglob("gateway.jsonl")):
        base = logs_root or root
        meta = split_path(gw, base)
        if meta is None:
            continue
        if logs_root is not None and root.name != "logs" and meta["experiment"] != root.name:
            continue
        files += 1
        attempt_dir = base.parent / "results" / gw.parent.relative_to(base) if logs_root is not None else gw.parent
        role_acc: dict[str, dict] = defaultdict(lambda: {
            "calls": 0, "ok": 0, "errors": 0, "prompt_tokens": 0,
            "completion_tokens": 0, "reasoning_tokens": 0,
            "total_tokens": 0, "elapsed_sec": 0.0, "usage_missing": 0,
        })
        finish = Counter()
        errors = Counter()
        for lineno, line in enumerate(gw.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                errors["bad_json_line"] += 1
                continue
            if rec.get("kind") != "gateway_call":
                continue
            role = str(rec.get("role") or "unknown")
            agg = role_acc[role]
            agg["calls"] += 1
            if rec.get("status") == 200:
                agg["ok"] += 1
            else:
                agg["errors"] += 1
                errors[str(rec.get("status"))] += 1
            for r in rec.get("finish_reasons") or []:
                finish[str(r)] += 1
            if rec.get("elapsed") is not None:
                agg["elapsed_sec"] += float(rec["elapsed"])
            usage = rec.get("usage") or {}
            if not usage or usage.get("prompt_tokens") is None or usage.get("completion_tokens") is None:
                agg["usage_missing"] += 1
                continue
            agg["prompt_tokens"] += int(usage["prompt_tokens"])
            agg["completion_tokens"] += int(usage["completion_tokens"])
            agg["total_tokens"] += int(usage.get("total_tokens") or
                                         int(usage["prompt_tokens"]) + int(usage["completion_tokens"]))
            details = usage.get("completion_tokens_details") or {}
            if details.get("reasoning_tokens") is not None:
                agg["reasoning_tokens"] += int(details["reasoning_tokens"])

        checks = load_json(attempt_dir / "checks.json")
        manifest = load_json(attempt_dir.parent.parent / "manifest.json")
        status = load_json(attempt_dir / "status.json")
        worker = (status.get("stages") or {}).get("worker") or {}
        command = load_json(attempt_dir / "command.json")
        cases = manifest.get("cases") or manifest.get("case_ids") or []
        run = {
            **meta,
            "root": str(root),
            "attempt_dir": str(attempt_dir),
            "gateway_log": str(gw),
            "calls": sum(a["calls"] for a in role_acc.values()),
            "ok_calls": sum(a["ok"] for a in role_acc.values()),
            "error_calls": sum(a["errors"] for a in role_acc.values()),
            "prompt_tokens": sum(a["prompt_tokens"] for a in role_acc.values()),
            "completion_tokens": sum(a["completion_tokens"] for a in role_acc.values()),
            "reasoning_tokens": sum(a["reasoning_tokens"] for a in role_acc.values()),
            "total_tokens": sum(a["total_tokens"] for a in role_acc.values()),
            "elapsed_sec": round(sum(a["elapsed_sec"] for a in role_acc.values()), 1),
            "usage_missing": sum(a["usage_missing"] for a in role_acc.values()),
            "finish_reasons": dict(finish),
            "errors": dict(errors),
            "by_role": {k: {**v, "elapsed_sec": round(v["elapsed_sec"], 1)} for k, v in sorted(role_acc.items())},
            "checks_status": checks.get("status"),
            "checks_calls": checks.get("calls"),
            "checks_evaluated_events": checks.get("evaluated_events"),
            "checks_subtasks": sum((checks.get("subtask_coverage") or {}).values()) or None,
            "manifest_cases": cases,
            "manifest_settings": manifest.get("settings"),
            "status_stage": worker.get("status"),
            "status_exit_code": worker.get("exit_code"),
            "wall_sec": round(float(worker.get("elapsed_sec") or 0.0), 1),
            "wall_min": round(float(worker.get("elapsed_sec") or 0.0) / 60.0, 2),
            "command_target": command.get("target") or command.get("benchmark") or command.get("args"),
        }
        runs.append(run)
    return runs, files


def non_200(run: dict) -> int:
    return sum(v for k, v in run["errors"].items() if k not in ("bad_json_line",))


def valid_attempt(run: dict) -> bool:
    if run["checks_status"] == "passed":
        return True
    return run["status_stage"] == "completed" and run["status_exit_code"] == 0 and non_200(run) == 0


def aggregate(runs: list[dict]) -> dict[str, dict]:
    agg: dict[tuple[str, str, str, str], dict] = {}
    for r in runs:
        key = (r["experiment"], r["benchmark"], r["method"], r["model"])
        cell = agg.setdefault(key, {
            "experiment": key[0], "benchmark": key[1], "method": key[2], "model": key[3],
            "runs": 0, "valid_runs": 0, "calls": 0, "ok_calls": 0, "error_calls": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
            "total_tokens": 0, "elapsed_sec": 0.0, "usage_missing": 0,
            "by_role": defaultdict(lambda: {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
                                            "reasoning_tokens": 0, "total_tokens": 0}),
            "run_ids": [],
        })
        cell["runs"] += 1
        if valid_attempt(r):
            cell["valid_runs"] += 1
        for f in ("calls", "ok_calls", "error_calls", "prompt_tokens", "completion_tokens",
                  "reasoning_tokens", "total_tokens", "usage_missing"):
            cell[f] += r[f]
        cell["elapsed_sec"] += r["elapsed_sec"]
        cell["run_ids"].append(r["run"])
        for role, a in r["by_role"].items():
            d = cell["by_role"][role]
            for f in ("calls", "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
                d[f] += a[f]
    out = {}
    for key, cell in agg.items():
        cell["elapsed_sec"] = round(cell["elapsed_sec"], 1)
        cell["by_role"] = {k: v for k, v in sorted(cell["by_role"].items())}
        out["/".join(key)] = cell
    return dict(sorted(out.items()))


def per_call(role_agg: dict) -> dict:
    calls = role_agg["calls"] or 0
    if not calls:
        return {"calls": 0, "prompt": 0, "completion": 0, "total": 0}
    return {
        "calls": calls,
        "prompt": round(role_agg["prompt_tokens"] / calls, 1),
        "completion": round(role_agg["completion_tokens"] / calls, 1),
        "total": round(role_agg["total_tokens"] / calls, 1),
    }


def measured_units(runs: list[dict]) -> dict:
    """Per completed run: calls and tokens per logical case unit."""
    out = {}
    for r in runs:
        if not valid_attempt(r):
            continue
        units = 1
        note = "one cell"
        if r["benchmark"] == "lifesim":
            ev = r["checks_evaluated_events"] or 1
            units = ev
            note = f"{ev} evaluated event(s)"
        elif r["benchmark"] == "vita":
            units = r["checks_subtasks"] or (10 if "sampled01_vita_native" in r["run"] else 1)
            note = f"{units} subtask(s) per user case"
        key = f"{r['benchmark']}/{r['method']}/{r['run']}"
        out[key] = {
            "calls": r["calls"], "units": units, "unit_kind": note,
            "calls_per_unit": round(r["calls"] / units, 2),
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "reasoning_tokens": r["reasoning_tokens"],
            "total_tokens": r["total_tokens"],
            "tokens_per_unit": round(r["total_tokens"] / units, 1),
            "elapsed_sec": r["elapsed_sec"],
            "by_role": {k: per_call(v) for k, v in r["by_role"].items()},
        }
    return out


def role_profile(runs: list[dict], benchmark: str) -> dict:
    """Median per-call token shape across all observed calls of a benchmark."""
    roles: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        if r["benchmark"] != benchmark:
            continue
        for role, a in r["by_role"].items():
            if a["calls"]:
                roles[role].append(per_call(a))
    out = {}
    for role, rows in sorted(roles.items()):
        out[role] = {
            "calls": sum(x["calls"] for x in rows),
            "prompt_median": statistics.median(x["prompt"] for x in rows),
            "completion_median": statistics.median(x["completion"] for x in rows),
            "total_median": statistics.median(x["total"] for x in rows),
            "prompt_mean": round(statistics.mean(x["prompt"] for x in rows), 1),
            "completion_mean": round(statistics.mean(x["completion"] for x in rows), 1),
            "total_mean": round(statistics.mean(x["total"] for x in rows), 1),
        }
    return out


MEASURED_BENCHMARKS = {"lifesim", "vita", "pi", "mempa"}
METHODS = ["native", "stateforge", "voi", "revoir", "ours", "stitch_official"]


def _measured_profiles(detail: dict) -> dict:
    """Median measured calls/tokens per natural unit for each benchmark/method."""
    per: dict[str, list[dict]] = {}
    for run in detail["runs"]:
        if not valid_attempt(run):
            continue
        bench = run["benchmark"]
        if bench == "lifesim":
            units = run["checks_evaluated_events"] or 0
        elif bench == "vita":
            units = run["checks_subtasks"] or 0
        else:
            units = 1
        if not units:
            continue
        key = f"{bench}/{run['method']}"
        per.setdefault(key, []).append({
            "calls": run["calls"] / units,
            "prompt_tokens": run["prompt_tokens"] / units,
            "completion_tokens": run["completion_tokens"] / units,
            "total_tokens": run["total_tokens"] / units,
            "judge_tokens": sum(a.get("total_tokens", 0) for r, a in run["by_role"].items() if r == "judge") / units,
            "run": run["run"],
            "units": units,
        })
    out = {}
    for key, rows in per.items():
        out[key] = {
            "calls_per_unit": round(statistics.median(r["calls"] for r in rows), 2),
            "prompt_tokens_per_unit": round(statistics.median(r["prompt_tokens"] for r in rows), 1),
            "completion_tokens_per_unit": round(statistics.median(r["completion_tokens"] for r in rows), 1),
            "total_tokens_per_unit": round(statistics.median(r["total_tokens"] for r in rows), 1),
            "judge_tokens_per_unit": round(statistics.median(r["judge_tokens"] for r in rows), 1),
            "samples": [{"run": r["run"], "units": r["units"]} for r in rows],
        }
    return out


def _unmeasured_profile(benchmark: str) -> dict:
    """Assumed per-unit shape for benchmarks with no live usage on this host.

    Pi and MemPA are Linux/Docker blockers on SLAI-PC (no WSL2: firmware
    virtualisation is disabled), so they have no real gateway usage here.
    These numbers are planning assumptions derived from their native step
    counts; every table using them is marked ``assumed``.
    """
    if benchmark == "pi":
        return {
            "calls_per_unit": 60.0,
            "prompt_tokens_per_unit": 420_000.0,
            "completion_tokens_per_unit": 24_000.0,
            "total_tokens_per_unit": 444_000.0,
            "judge_tokens_per_unit": 40_000.0,
        }
    if benchmark == "mempa":
        return {
            "calls_per_unit": 3.0,
            "prompt_tokens_per_unit": 19_500.0,
            "completion_tokens_per_unit": 900.0,
            "total_tokens_per_unit": 20_400.0,
            "judge_tokens_per_unit": 0.0,
        }
    return {}


def _scope_units() -> dict:
    """Number of natural units per scope, by benchmark.

    lifesim: native eval-event units; vita: user cases (each 10 subtasks);
    pi: task units; mempa: step units.
    """
    return {
        "smoke_e0": {
            "lifesim": {"native": 2, "stateforge": 2, "voi": 2, "revoir": 2, "ours": 2, "stitch_official": 2},
            "vita": {m: 10 for m in METHODS},
            "pi": {m: 3 for m in METHODS},
            "mempa": {m: 15 for m in METHODS},
        },
        "subset": {
            "lifesim": {m: 80 for m in METHODS},
            "vita": {m: 8 * 10 for m in METHODS},
            "pi": {m: 30 for m in METHODS},
            "mempa": {m: 108 for m in METHODS},
        },
        "main": {
            "lifesim": {m: 240 for m in METHODS},
            "vita": {m: 55 * 10 for m in METHODS},
            "pi": {m: 100 for m in METHODS},
            "mempa": {m: 324 for m in METHODS},
        },
        "mechanisms": {
            "vita": {"ours": 5 + 3},
            "pi": {"ours": 4},
            "mempa": {"ours": 4},
        },
        "rsi": {
            "lifesim": {"ours": 30},
            "vita": {"ours": 3 * 10},
            "pi": {"ours": 15},
            "mempa": {"ours": 0},
        },
        "ablations": {},
    }


def build_forecast(detail: dict) -> dict:
    profiles = _measured_profiles(detail)
    scopes = _scope_units()
    methods = METHODS

    def profile(bench: str, method: str) -> tuple[dict, str]:
        measured = profiles.get(f"{bench}/{method}")
        if measured:
            return measured, "measured"
        siblings = [p for key, p in profiles.items() if key.split("/")[0] == bench]
        if siblings:
            fields = ("calls_per_unit", "prompt_tokens_per_unit", "completion_tokens_per_unit",
                      "total_tokens_per_unit", "judge_tokens_per_unit")
            return ({f: statistics.median(p.get(f, 0.0) for p in siblings) for f in fields},
                    "inferred_from_benchmark")
        return _unmeasured_profile(bench), "assumed"

    plans = {}
    for scope, benches in scopes.items():
        cells = []
        for bench, by_method in benches.items():
            for method, units in by_method.items():
                prof, source = profile(bench, method)
                if not units:
                    cells.append({"benchmark": bench, "method": method, "units": 0,
                                  "status": "blocked_or_not_applicable", "source": source})
                    continue
                calls = units * prof.get("calls_per_unit", 0.0)
                prompt = units * prof.get("prompt_tokens_per_unit", 0.0)
                completion = units * prof.get("completion_tokens_per_unit", 0.0)
                total = units * prof.get("total_tokens_per_unit", 0.0)
                judge = units * prof.get("judge_tokens_per_unit", 0.0)
                local = max(0.0, total - judge)
                cells.append({
                    "benchmark": bench, "method": method, "units": units,
                    "calls": round(calls), "prompt_tokens": round(prompt),
                    "completion_tokens": round(completion), "total_tokens": round(total),
                    "judge_tokens": round(judge), "local_tokens": round(local),
                    "source": source,
                    "low_total": round(total * 0.6), "high_total": round(total * 1.7),
                })
        plans[scope] = {
            "cells": cells,
            "totals": {
                "calls": sum(c.get("calls", 0) for c in cells),
                "prompt_tokens": sum(c.get("prompt_tokens", 0) for c in cells),
                "completion_tokens": sum(c.get("completion_tokens", 0) for c in cells),
                "total_tokens": sum(c.get("total_tokens", 0) for c in cells),
                "judge_tokens": sum(c.get("judge_tokens", 0) for c in cells),
                "local_tokens": sum(c.get("local_tokens", 0) for c in cells),
                "low_total": sum(c.get("low_total", 0) for c in cells),
                "high_total": sum(c.get("high_total", 0) for c in cells),
            },
        }

    if "mempa" in plans["smoke_e0"]:
        pass
    # Add the one-off MemPA native full scoring smoke (99+33, 108 steps).
    mempa_full, source = profile("mempa", "native")
    units = 108
    full = {
        "benchmark": "mempa", "method": "native", "units": units,
        "calls": round(units * mempa_full["calls_per_unit"]),
        "prompt_tokens": round(units * mempa_full["prompt_tokens_per_unit"]),
        "completion_tokens": round(units * mempa_full["completion_tokens_per_unit"]),
        "total_tokens": round(units * mempa_full["total_tokens_per_unit"]),
        "judge_tokens": round(units * mempa_full["judge_tokens_per_unit"]),
        "source": source + " (native full 1-108)",
    }
    full["local_tokens"] = full["total_tokens"] - full["judge_tokens"]
    full["low_total"] = round(full["total_tokens"] * 0.6)
    full["high_total"] = round(full["total_tokens"] * 1.7)
    plans["smoke_e0"]["cells"].append(full)
    for key in ("calls", "prompt_tokens", "completion_tokens", "total_tokens", "judge_tokens", "local_tokens", "low_total", "high_total"):
        plans["smoke_e0"]["totals"][key] += full[key]

    actual = {
        "all_attempts": {
            "calls": detail["calls_total"],
            "prompt_tokens": detail["prompt_tokens_total"],
            "completion_tokens": detail["completion_tokens_total"],
            "reasoning_tokens": detail["reasoning_tokens_total"],
            "total_tokens": detail["total_tokens_total"],
            "runs": len(detail["runs"]),
            "valid_runs": detail["valid_attempts"],
        },
        "valid_cells": {},
    }
    for cell in detail["cells"].values():
        if cell.get("valid_runs"):
            actual["valid_cells"]["/".join((cell["benchmark"], cell["method"]))] = {
                "valid_runs": cell["valid_runs"],
                "calls": cell["calls"],
                "total_tokens": cell["total_tokens"],
                "judge_tokens": cell["by_role"].get("judge", {}).get("total_tokens", 0),
            }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": "tools/token_stats.py",
        "profiles": profiles,
        "unmeasured_profiles": {"pi": _unmeasured_profile("pi"), "mempa": _unmeasured_profile("mempa")},
        "scopes": plans,
        "actual": actual,
        "notes": [
            "low/high are 0.6x/1.7x of base, covering prompt growth, branch count and retries.",
            "pi/mempa are 'assumed' because WSL2/Docker are unavailable on SLAI-PC (virtualisation disabled in firmware).",
            "local_tokens are Qwen actor/user/retrieval calls; judge_tokens are the remote DeepSeek economy judge.",
            "LifeSim units are native eval events; Vita units are 10-subtask user cases; Pi units are tasks; MemPA units are steps.",
        ],
    }


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    roots = [Path(p).expanduser().resolve() for p in args.results_root] or default_roots()
    runs: list[dict] = []
    scanned = []
    for root in roots:
        found, files = scan(root)
        if files:
            runs.extend(found)
            scanned.append({"root": str(root), "gateway_files": files})
    runs.sort(key=lambda r: (r["experiment"], r["benchmark"], r["method"], r["model"], r["run"], r["attempt"]))
    detail = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": "tools/token_stats.py",
        "mode": "offline; no model or benchmark calls",
        "source_roots": scanned,
        "gateway_files": sum(s["gateway_files"] for s in scanned),
        "calls_total": sum(r["calls"] for r in runs),
        "prompt_tokens_total": sum(r["prompt_tokens"] for r in runs),
        "completion_tokens_total": sum(r["completion_tokens"] for r in runs),
        "reasoning_tokens_total": sum(r["reasoning_tokens"] for r in runs),
        "total_tokens_total": sum(r["total_tokens"] for r in runs),
        "valid_attempts": sum(1 for r in runs if valid_attempt(r)),
        "runs": runs,
        "cells": aggregate(runs),
        "measured_units": measured_units(runs),
    }
    forecast = build_forecast(detail)
    detail["forecast_note"] = "Forecast tables live in --forecast-out and AGENT/min_stat.md."
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(args.forecast_out).write_text(json.dumps(forecast, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"roots: {[s['root'] for s in scanned]}")
    print(f"gateway files: {detail['gateway_files']}  runs: {len(runs)}  calls: {detail['calls_total']}")
    print(f"prompt={detail['prompt_tokens_total']:,} completion={detail['completion_tokens_total']:,} "
          f"reasoning={detail['reasoning_tokens_total']:,} total={detail['total_tokens_total']:,}")
    print("\nrun                                                   calls   prompt  completion  total   checks        stage")
    for r in runs:
        print(f"{r['benchmark']:<8} {r['method']:<14} {r['run']:<30} {r['calls']:>6} {r['prompt_tokens']:>8} "
              f"{r['completion_tokens']:>11} {r['total_tokens']:>8}  {str(r['checks_status']):<12} {r['status_stage']}")
    print("\nmeasured units (valid attempts only):")
    for k, v in detail["measured_units"].items():
        print(f"  {k}: {v['calls']} calls / {v['units']} unit(s) = {v['calls_per_unit']} calls/unit, "
              f"{v['total_tokens']:,} tokens")
    print(f"\nwrote {args.out} and {args.forecast_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
