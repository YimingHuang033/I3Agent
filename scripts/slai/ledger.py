#!/usr/bin/env python3
"""Task ledger for the Qwen4 12h packing experiment.

Scans the results tree against the packed window schedule and reports, per
task: benchmark, method, model, attempt state, native metric and artifacts.
Prints a compact JSON summary on stdout and writes the full ledger to AFS.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "exp_v1_slai_qwen4"
RESULTS = ROOT / "results" / NAME
SCHEDULE = json.loads((ROOT / "config/experiments" / NAME / "windows.json").read_text())


def numeric(node, prefix="", depth=0):
    """Flatten numeric fields whose name looks like a score."""
    out = {}
    if depth > 4:
        return out
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)) and any(
                t in k.lower() for t in ("score", "reward", "success", "pass_rate", "accuracy")
            ):
                out[f"{prefix}{k}"] = v
            elif isinstance(v, (dict, list)):
                out.update(numeric(v, f"{prefix}{k}.", depth + 1))
    elif isinstance(node, list):
        for i, v in enumerate(node[:12]):
            out.update(numeric(v, f"{prefix}[{i}].", depth + 1))
    return out


def vita_metric(scores):
    sims = scores.get("simulations") or []
    if not sims:
        return None
    vals = [s.get("reward") for s in sims if isinstance(s.get("reward"), (int, float))]
    return round(sum(vals) / len(vals), 4) if vals else None


def task_state(row):
    model_id = os.environ.get("MODEL_ID", "qwen4-35b-a3b-fp8")
    run = RESULTS / row["benchmark"] / row["method"] / model_id / row["id"]
    attempts = sorted((run / "attempts").glob("a*")) if (run / "attempts").exists() else []
    state = {
        "id": row["id"],
        "day": row["day"],
        "lane": row["lane"],
        "group": row["group"],
        "benchmark": row["benchmark"],
        "method": row["method"],
        "model": model_id,
        "attempts": len(attempts),
        "status": "missing",
        "metric": None,
        "scores_path": None,
    }
    for att in reversed(attempts):
        state["last_attempt"] = att.name
        status_file = att / "status.json"
        worker_file = att / "worker_result.json"
        if status_file.exists():
            try:
                st = json.loads(status_file.read_text())
                w = (st.get("stages") or {}).get("worker") or {}
                state["status"] = w.get("status") or st.get("status") or "unknown"
            except Exception:
                state["status"] = "unreadable"
        if worker_file.exists():
            scores_file = att / "scores.json"
            if scores_file.exists():
                state["scores_path"] = str(scores_file.relative_to(RESULTS))
                try:
                    scores = json.loads(scores_file.read_text())
                except Exception:
                    scores = {}
                if row["benchmark"] == "vita":
                    state["metric"] = vita_metric(scores)
                if state["metric"] is None:
                    flat = numeric(scores)
                    state["metric_fields"] = flat
                    if flat:
                        state["metric"] = round(sum(flat.values()) / len(flat), 4)
            if state["status"] == "completed" and state["metric"] is None:
                state["status"] = "completed_no_metric"
            break
    if state["status"] in ("completed",) and state["metric"] is not None:
        state["accepted"] = True
    else:
        state.setdefault("accepted", False)
    return state


def readiness():
    """Report whether the shared prerequisites can serve a lane right now."""
    import subprocess

    venv = ROOT.parent / "venv-vllm4" / "bin" / "python"
    py = str(venv) if venv.exists() else "python3"
    probe = (
        "import vllm\n"
        "from vllm.model_executor.models.registry import ModelRegistry\n"
        "print('Qwen4MoeForConditionalGeneration' in set(ModelRegistry.get_supported_archs()))\n"
    )
    vllm_ok = False
    try:
        r = subprocess.run([py, "-c", probe], capture_output=True, text=True, timeout=180)
        vllm_ok = r.stdout.strip().endswith("True")
    except Exception:
        vllm_ok = False
    envs = {b: (ROOT / ".venvs" / b / "bin" / "python").exists() for b in ("vita", "lifesim", "mempa", "pi")}
    benches = {d: (ROOT / d).exists() for d in ("VitaBench-2.0", "LifeSim", "MemPABench", "Pi-Bench")}
    model = Path(os.environ.get("MODEL_DIR", "/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms"))
    cfg = model / "config.json"
    model_ok = False
    if cfg.exists():
        try:
            model_ok = json.loads(cfg.read_text()).get("model_type") == "qwen4_moe"
        except Exception:
            model_ok = False
    return {"vllm4": vllm_ok, "model": model_ok, "envs": envs, "checkouts": benches}


def main():
    freeze = "--freeze" in sys.argv
    tasks = []
    for day_idx, window in enumerate(SCHEDULE, start=1):
        for row in window:
            r = dict(row)
            r["day"] = day_idx
            tasks.append(task_state(r))
    os.makedirs(RESULTS, exist_ok=True)
    (RESULTS / "ledger.json").write_text(json.dumps(tasks, indent=1))

    dev = [t for t in tasks if t["group"] == 1]
    # development.json needs only the Vita and LifeSim development winners.
    core = [t for t in dev if t["benchmark"] in ("vita", "lifesim")]
    if freeze and core and all(t["accepted"] for t in core):
        devfile = RESULTS / "development.json"
        if not devfile.exists():
            picks = {}
            for bench in ("vita", "lifesim"):
                cands = [t for t in core if t["benchmark"] == bench and t["metric"] is not None]
                if cands:
                    best = max(cands, key=lambda t: t["metric"])
                    picks[bench] = best["method"]
            if len(picks) == 2:
                picks["VITA_B"] = 512
                devfile.write_text(json.dumps(picks, indent=1))
                print("FREEZE_WRITTEN " + json.dumps(picks))

    per_lane = {}
    for t in tasks:
        key = f"d{t['day']}l{t['lane']}"
        slot = per_lane.setdefault(key, {"total": 0, "accepted": 0, "running": 0})
        slot["total"] += 1
        if t["accepted"]:
            slot["accepted"] += 1
        elif t["attempts"]:
            slot["running"] += 1
    summary = {
        "total": len(tasks),
        "accepted": sum(1 for t in tasks if t["accepted"]),
        "lanes": per_lane,
        "ready": readiness(),
        "pending_ids": [t["id"] for t in tasks if not t["accepted"]][:400],
    }
    print("LEDGER_JSON " + json.dumps(summary, separators=(",", ":")))


if __name__ == "__main__":
    sys.exit(main())
