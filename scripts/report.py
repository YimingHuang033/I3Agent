#!/usr/bin/env python3
"""Aggregate run summaries into a machine-readable index and Markdown table."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def score_value(summary: dict[str, Any], attempt_id: str | None) -> Any:
    if not attempt_id:
        return None
    run_dir = None
    for path in ROOT.glob("results/*/*/*/*/summary.json"):
        data = read_json(path)
        if data.get("run_id") == summary.get("run_id"):
            run_dir = path.parent
            break
    if run_dir is None:
        return None
    scores = read_json(run_dir / "attempts" / attempt_id / "scores.json")
    return scores or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment", required=True)
    args = parser.parse_args(argv)
    summaries = [
        read_json(path)
        for path in (ROOT / "results" / args.experiment).glob("*/*/*/*/summary.json")
    ]
    summaries = [item for item in summaries if item.get("run_id")]
    counts = Counter(item.get("selected_status") or "not_started" for item in summaries)
    rows = []
    for item in sorted(summaries, key=lambda row: (row.get("benchmark", ""), row.get("method", ""), row.get("model_id", ""))):
        rows.append(
            {
                "benchmark": item.get("benchmark"),
                "method": item.get("method"),
                "model": item.get("model_id"),
                "run_id": item.get("run_id"),
                "attempt_id": item.get("selected_attempt"),
                "status": item.get("selected_status"),
                "cases": item.get("cases"),
            }
        )
    report_dir = ROOT / "results" / args.experiment / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    index = {
        "experiment": args.experiment,
        "generated_at": datetime.now().isoformat(),
        "counts": dict(counts),
        "cells": rows,
    }
    (report_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"# {args.experiment} report",
        "",
        f"Generated: {index['generated_at']}",
        "",
        "| benchmark | method | model | run | attempt | status | cases |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['benchmark']} | {row['method']} | {row['model']} | {row['run_id']} | "
            f"{row['attempt_id'] or ''} | {row['status']} | {len(row['cases'] or [])} |"
        )
    lines += ["", "## Status counts", ""]
    for status, count in sorted(counts.items()):
        lines.append(f"- {status}: {count}")
    (report_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"experiment": args.experiment, "cells": len(rows), "reports": str(report_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
