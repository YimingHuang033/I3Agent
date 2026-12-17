#!/usr/bin/env python3
"""Verify a completed LifeSim smoke using its native parser and metrics."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# Native LifeSim loaders use the process default text encoding.
if __name__ == "__main__" and os.name == "nt" and not sys.flags.utf8_mode:
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import gateway_log, lifesim_native_logs
from methods.core import digest, dump


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(attempt: Path):
    sys.path.insert(0, str(ROOT / "LifeSim" / "src"))
    sys.path.insert(0, str(ROOT / "LifeSim" / "src" / "evaluation"))
    import eval as native_eval
    import metric as native_metric
    from utils.utils import parse_json_dict_response, find_closest_str_match

    def read(name):
        return json.loads((attempt / name).read_text(encoding="utf-8"))

    result = read("worker_result.json")
    scores = read("scores.json")
    selection = read("selection.json")
    recorded = read("eval_input.json")
    manifest = json.loads((attempt.parent.parent / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["experiment"] in {"smoke", "smoke2", "local-smoke2", "main", "exp_v1_slai_qwen3_8"} and manifest["benchmark"] == "lifesim", "Expected a LifeSim smoke")
    require(result["status"] == "completed", "Worker did not complete")
    require(scores == recorded["scores"] == result["scores"], "Stored scores disagree")
    inputs = native_eval.get_eval_dataset("run", str(lifesim_native_logs(attempt)))
    input_hash_scope = recorded.get("native_input_hash_scope", "pre_judge")
    if digest(inputs) != recorded["native_input_sha256"] and "native_input_hash_scope" not in recorded:
        # Older workers hashed after the original IR/IC runners added this field.
        for row in inputs[2]:
            row["input"] = native_eval.IC_PROMPT.format(
                user_profile=row["user_profile"], dialogue_scene=row["dialogue_scene"],
                conversation=row["conv"],
                checklist="\n".join(f"- {item['description']}" for item in row["sub_intents"]),
            )
        input_hash_scope = "legacy_post_judge_prompt_mutation"
    require(digest(inputs) == recorded["native_input_sha256"], "Native evaluation input changed")
    require(len(inputs[2]) == recorded["evaluated_events"] == selection["event_count"], "Event coverage mismatch")
    require(manifest["cases"] == [selection["sequence_id"]], "Selected sequence mismatch")
    if manifest["experiment"] == "main":
        require(selection["event_count"] == read("worker_config.json")["settings"]["events"],
                "incomplete selected event timeline")
    outputs = attempt / "eval_outputs" / "judge" / "run"
    for name, (_, filename) in native_eval.METRIC_RUNNERS.items():
        rows = [json.loads(line) for line in (outputs / filename).read_text(encoding="utf-8").splitlines()]
        require(len(rows) == selection["event_count"], f"{name} coverage mismatch")
        for row in rows:
            parsed = parse_json_dict_response(row["output"], [])
            if isinstance(parsed, list):
                parsed = parsed[0] if parsed else {}
            require(isinstance(parsed, dict) and bool(parsed), f"{name} judge output is unparseable")
            if name in {"ir", "ic", "pa"}:
                labels = row["conv"]["user_preferences"] if name == "pa" else [item["description"] for item in row["sub_intents"]]
                for label in labels:
                    key = find_closest_str_match(label, list(parsed))
                    require(key is not None and int(parsed[key]) in (0, 1), f"{name} missing binary score for {label}")
            else:
                field = "rigid_reasoning" if name == "rr" else "rating"
                value = float(parsed[field])
                require(value in (0, 1) if name == "rr" else 1 <= value <= 5, f"{name} invalid rating")
    recomputed = {}
    for function in (native_metric.compute_ir_ic, native_metric.compute_nat, native_metric.compute_coh,
                     native_metric.compute_pa, native_metric.compute_ea, native_metric.compute_rr):
        recomputed.update(function(str(attempt / "eval_outputs"), "run", ["judge"]))
    require(recomputed == scores and all(math.isfinite(float(value)) for value in scores.values()), "Native score recomputation mismatch")
    calls = [json.loads(line) for line in gateway_log(attempt).read_text(encoding="utf-8").splitlines()]
    calls = [row for row in calls if row["kind"] == "gateway_call"]
    truncated = [row for row in calls if "length" in (row.get("finish_reasons") or [])]
    require(calls and all(row["status"] == 200 for row in calls), "Failed model call")
    if manifest.get("experiment") != "exp_v1_slai_qwen3_8":
        require(not truncated, "Truncated model call")
    checks = {
        "status": "passed", "run_id": manifest["run_id"], "verified_at": datetime.now().isoformat(),
        "sequence_id": selection["sequence_id"], "evaluated_events": recorded["evaluated_events"],
        "judge_metrics": list(native_eval.METRIC_RUNNERS), "calls": len(calls),
        "truncated_calls": len(truncated),
        "native_input_hash_scope": input_hash_scope,
        "native_scores_recomputed": True, "judge_outputs_parsed": True, "scores": scores,
    }
    dump(attempt / "checks.json", checks)
    print(json.dumps(checks, ensure_ascii=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=Path, required=True)
    args = parser.parse_args()
    attempt = args.attempt.resolve()
    try:
        return verify(attempt)
    except Exception as error:
        if attempt.is_dir():
            dump(attempt / "checks.json", {
                "status": "failed", "verified_at": datetime.now().isoformat(),
                "error": f"{type(error).__name__}: {error}",
            })
        raise


if __name__ == "__main__":
    raise SystemExit(main())
