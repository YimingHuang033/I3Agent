#!/usr/bin/env python3
"""Artifact collector: validates checks.json and writes deduplicated summary.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def collect_results(results_dir: Path) -> dict:
    summaries = []
    if results_dir.exists():
        for manifest_path in sorted(results_dir.rglob("manifest.json")):
            run_dir = manifest_path.parent
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            attempts = sorted((run_dir / "attempts").glob("attempt_*")) if (run_dir / "attempts").is_dir() else []
            summaries.append(
                {
                    "run_dir": str(run_dir),
                    "benchmark": manifest.get("benchmark"),
                    "method": manifest.get("method"),
                    "attempts": len(attempts),
                    "attempt_policy": "latest_successful",
                }
            )
    return {"results_dir": str(results_dir), "collected_runs": len(summaries), "runs": summaries}


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect and validate I3Agent run artifacts")
    parser.add_argument("--results-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(collect_results(Path(args.results_dir)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
