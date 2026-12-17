"""Fit per-benchmark, per-model, per-policy profiles from independent labelled JSONL."""
import argparse
import json
import sys
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from methods.i3.calibration import fit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--alpha", type=float, default=.1)
    args = parser.parse_args()
    groups = defaultdict(list)
    for line in args.input.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row.get("split") != "calibration" or not row.get("user_id"):
            raise ValueError("only independent identified calibration users allowed")
        groups["/".join(row[k] for k in ("benchmark", "model", "method"))].append(row)
    if not groups:
        raise ValueError("empty dataset")
    profiles = {k: fit(rows, args.alpha) for k, rows in groups.items()}
    with args.output.open("x", encoding="utf8") as out:
        json.dump(profiles, out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
