#!/usr/bin/env python3
"""Report generator: emits machine-readable index.json and traceable Markdown tables."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from collect import collect_results


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate I3Agent index.json and Markdown reports")
    parser.add_argument("--results-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    collected = collect_results(Path(args.results_dir))
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.json").write_text(json.dumps(collected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "summary.md").write_text(
        f"# I3Agent Report\n\n- Results Dir: `{args.results_dir}`\n- Collected Runs: `{collected['collected_runs']}`\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(out_dir), "collected_runs": collected["collected_runs"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
