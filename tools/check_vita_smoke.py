#!/usr/bin/env python3
"""Verify complete native VitaBench smoke artifacts without rerunning evaluation."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__" and os.name == "nt" and not sys.flags.utf8_mode:
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.artifacts import attempt_logs, gateway_log
from methods.core import digest, dump


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_prefix(manifest, settings, tasks):
    ids = settings["smoke_subtask_ids"]
    scope = settings.get("selection_scope")
    if manifest["experiment"] != "exp_v1_slai_qwen3_8":
        require(manifest["experiment"] in {"smoke2", "local-smoke2"}, "Subtask smoke selection outside smoke2")
        require(isinstance(ids, list) and len(ids) == 1, "Expected exactly one smoke subtask")
        return
    require(manifest.get("development_uncalibrated") is True, "Only development prefixes allowed")
    require(manifest.get("method") in ("ours_full_scope", "ours_full_value", "native", "stateforge", "voi", "revoir", "stitch_official"), "Not a v1 method")
    users = manifest["cases"]
    require(len(users) == 1 and users[0] in ("A891207", "B471882", "B865629"), "Unknown V3 user")
    task = next(t for t in tasks if t["id"] == users[0])
    prefix_ids = [r["subtask_id"] for r in task["subtasks"]]
    require(isinstance(ids, list) and ids and ids == prefix_ids[:len(ids)], "Expected a sequential native prefix")
    if scope in ("history_diagnostic", "compound_scope"):
        require(len(ids) == {"A891207":16,"B471882":7,"B865629":11}[users[0]], "wrong user endpoint")
    if scope == "history_diagnostic":
        require(len(ids) in (7, 11, 16), "Unexpected E2 history endpoint")
        require(settings.get("memory_type") == "full_context" and settings.get("actor_calls_per_case") == 512,
                "Invalid E2 condition")
        require(isinstance(settings.get("history_condition"), str) and not settings.get("compound"),
                "Invalid E2 history condition")
        return
    if scope == "compound_scope":
        compound = settings.get("compound")
        require(isinstance(compound, dict) and len(ids) in (16, 7, 11), "Unexpected E3 endpoint")
        require(ids[-1] == compound.get("target"), "E3 target differs from prefix endpoint")
        require(compound.get("variant") in ("keep", "once", "persistent"), "Invalid E3 variant")
        require(all(str(compound.get(k) or "").strip() for k in ("feedback", "followup")), "Missing E3 branch input")
        require(compound.get("next") == prefix_ids[len(ids)], "incorrect second task")
        require(not settings.get("history_condition"), "E3 cannot mix history condition")
        return
    require((scope, settings.get("memory_type"), settings.get("actor_calls_per_case")) in {
        ("e8-reference", "rewrite", 512), ("e8-history", "full_context", 512),
        ("e8-budget", "rewrite", 1024)}, "Invalid E8 condition")
    require(len(ids) == 4, "Expected first four subtasks in source order")
    require(not settings.get("history_condition") and not settings.get("compound"), "Modified history")


def verify(attempt: Path):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    manifest = read(attempt.parent.parent / "manifest.json")
    require(manifest["experiment"] in {"smoke", "smoke2", "local-smoke2", "main", "exp_v1_slai_qwen3_8"} and manifest["benchmark"] == "vita", "Expected a VitaBench smoke")
    worker = read(attempt / "worker_result.json")
    require(worker["status"] == "completed", "Worker did not complete")
    filename = worker["native"].replace("\\", "/").rsplit("/", 1)[-1]
    native = read(attempt / "native" / filename)
    require(native == worker["scores"], "Native output and worker scores disagree")

    source = ROOT / "VitaBench-2.0"
    os.environ["VITA_MODEL_CONFIG_PATH"] = str(attempt / "vita-models.yaml")
    sys.path.insert(0, str(source / "src"))
    from vita.data_model.simulation import Results

    Results.model_validate(native)
    tasks = read(source / "data/vita/domains/personalization/tasks.json")
    expected = {task["id"]: len(task["subtasks"]) for task in tasks}
    selected_ids = (read(attempt / "worker_config.json").get("settings") or {}).get("smoke_subtask_ids")
    if selected_ids is not None:
        validate_prefix(manifest, read(attempt / "worker_config.json")["settings"], tasks)
        selected = [sub for task in tasks if task["id"] in manifest["cases"]
                    for sub in task["subtasks"] if sub["subtask_id"] in selected_ids]
        require({sub["subtask_id"] for sub in selected} == set(selected_ids), "Unknown selected subtask")
        selection = read(attempt / "selection.json")
        require(selection["subtask_ids"] == selected_ids, "Recorded selection differs from config")
        require(selection["source_tasks_sha256"] == digest(tasks), "Native source tasks changed")
        require(selection["selected_subtasks_sha256"] == digest(selected), "Selected original subtask changed")
        expected = {task["id"]: sum(sub["subtask_id"] in selected_ids for sub in task["subtasks"]) for task in tasks}
    simulations = native["simulations"]
    require(len(simulations) == len(manifest["cases"]), "Simulation count mismatch")
    require({run["task_id"] for run in simulations} == set(manifest["cases"]), "Selected users mismatch")
    coverage = {}
    for run in simulations:
        count = expected[run["task_id"]]
        reward = run["reward_info"]
        info = reward["info"]
        require(info["num_subtasks"] == info["num_evaluated"] == count, "Incomplete native subtask evaluation")
        breakdown = info["subtask_rewards"]
        require(set(breakdown) == {f"subtask_{index}_reward" for index in range(count)}, "Incomplete reward breakdown")
        values = [float(value) for value in breakdown.values()]
        require(all(math.isfinite(value) for value in values), "Non-finite native reward")
        require(info["aggregation"] == "average", "Unexpected native aggregation")
        require(math.isclose(float(reward["reward"]), sum(values) / count, rel_tol=1e-9, abs_tol=1e-9), "Native average reward mismatch")
        coverage[run["task_id"]] = count

    log = (attempt_logs(attempt) / "worker.log").read_text(encoding="utf-8")
    require("Failed to parse LLM response" not in log, "Native evaluator reported an unparsed judge response")
    calls = [json.loads(line) for line in gateway_log(attempt).read_text(encoding="utf-8").splitlines()]
    calls = [row for row in calls if row["kind"] == "gateway_call"]
    require(any(row["role"] == "judge" and row["status"] == 200 for row in calls), "No successful native judge call")
    warnings = [
        {"role": row["role"], "status": row["status"], "finish_reasons": row.get("finish_reasons", [])}
        for row in calls
        if row["status"] >= 400 or "length" in row.get("finish_reasons", [])
    ]
    native_retries = [line for line in log.splitlines() if "failed on attempt" in line]
    controller_log = attempt_logs(attempt) / "controller.jsonl"
    rpc_errors = 0
    if controller_log.exists():
        rpc_errors = sum(
            json.loads(line).get("kind") == "rpc_error"
            for line in controller_log.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    if manifest["experiment"] == "main":
        require(not rpc_errors and not warnings, "main has RPC errors or incomplete calls")
    score_path = attempt / "scores.json"
    copied_scores = not score_path.exists()
    if not copied_scores:
        require(read(score_path) == native, "Stored scores differ from original native output")
    else:
        # Older workers preserved the same original scores only inside worker_result.
        dump(score_path, native)
    checks = {
        "status": "passed", "run_id": manifest["run_id"], "verified_at": datetime.now().isoformat(),
        "subtask_coverage": coverage, "source_tasks_sha256": digest(tasks),
        "native_average_verified": True, "native_schema_verified": True,
        "copied_legacy_native_scores": copied_scores, "calls": len(calls), "warnings": warnings,
        "native_retry_warnings": native_retries, "controller_rpc_errors": rpc_errors,
    }
    settings = read(attempt / "worker_config.json")["settings"]
    if settings.get("selection_scope") == "compound_scope":
        proof = read(attempt / "scope_result.json")
        require(proof["case"] == settings["compound"]["target"], "wrong compound case")
        a, b = proof["expected"]
        correct = (proof["followup_reached"] and proof["first_addresses"] == [a]
                   and proof["second_addresses"] == [b])
        require(correct == proof["both_correct"], "inconsistent compound score")
        checks["both_correct"] = correct
    dump(attempt / "checks.json", checks)
    print(json.dumps(checks, ensure_ascii=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=Path, required=True)
    attempt = parser.parse_args().attempt.resolve()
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
