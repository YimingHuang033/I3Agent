#!/usr/bin/env python3
"""Per-card shared queue filler for overnight Qwen3.8-27B v1 runs.

Each card runs one long-lived process; tasks are claimed atomically in the shared
release queue and launched with independent tools/run_one.py processes.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from methods.stitch_encoder import EncoderProcess

EXP = "exp_v1_slai_qwen3_8"


def metrics():
    with urllib.request.urlopen("http://127.0.0.1:8100/metrics", timeout=5) as response:
        out = {}
        for line in response.read().decode().splitlines():
            if line.startswith(("vllm:num_requests_running{", "vllm:num_requests_waiting{",
                                "vllm:kv_cache_usage_perc{")):
                key = line.split("{")[0].split(":")[1]
                out[key] = float(line.split()[-1])
        return out


def proc_counts():
    workers = lifesim = 0
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = p.read_bytes().split(b"\0")
        except OSError:
            continue
        if any(a.endswith(b"tools/run_one.py") for a in args):
            workers += 1
            joined = b" ".join(args)
            if b"--benchmark" in joined and b"lifesim" in joined:
                lifesim += 1
    return workers, lifesim


def capacity(slots, workers, running, waiting, kv):
    if kv >= .85 or waiting >= max(3, slots//2):
        return 0
    # Admit extra environment workers only while model capacity is available.
    return max(0, min(4, slots + max(4, slots//2) - workers,
                      slots + 2 - running - waiting))


def dependency_ready(row):
    settings = row.get("settings") or {}
    requires = settings.get("requires_file")
    if requires:
        path = Path(str(requires))
        if not path.is_absolute():
            path = ROOT / path
        if not (path.is_file() and path.stat().st_size > 0):
            return False
    spec = settings.get("initial_controller_state")
    if not spec:
        return True
    path = Path(str(spec))
    if not path.is_absolute():
        path = ROOT / path
    return path.is_file() and path.stat().st_size > 0


def room(slots):
    m = metrics()
    workers, lifesim = proc_counts()
    return (capacity(slots, workers, int(m["num_requests_running"]),
                     int(m["num_requests_waiting"]), m["kv_cache_usage_perc"]), lifesim)


def load_plan(path, context):
    # Supervisors publish immutable snapshots via rename; never read a partial line.
    rows = []
    for line in path.read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["benchmark"] not in ("vita", "pi", "mempa", "lifesim"):
            raise ValueError("unknown benchmark")
        if r["method"] not in ("native", "stateforge", "revoir", "voi", "stitch_official",
                               "ours_full_scope", "ours_full_value"):
            raise ValueError("unknown method")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", r["id"]):
            raise ValueError("invalid run id")
        limit = r.get("min_context") or r["settings"].get("min_context") or (
            98304 if "ctx98304" in r["id"] else 0)
        if int(limit) <= context:
            rows.append(r)
    return rows


def preflight():
    for k in ("QWEN38_BASE_URL", "QWEN38_API_KEY", "OPENCODE_GO_API_KEY"):
        if not os.getenv(k):
            raise RuntimeError("Missing allocation variable: " + k)
    if os.environ["QWEN38_BASE_URL"].rstrip("/") != "http://127.0.0.1:8100/v1":
        raise RuntimeError("Expected the allocation-local vLLM endpoint")
    with urllib.request.urlopen("http://127.0.0.1:8100/v1/models", timeout=5) as resp:
        models = json.load(resp)["data"]
    return int(next(m["max_model_len"] for m in models if m["id"] == "qwen3.8-27b"))


def fill(card, slots, until, plan_path):
    from concurrent.futures import ThreadPoolExecutor
    context = preflight()
    queue = ROOT / "logs/night-dispatch"
    queue.mkdir(parents=True, exist_ok=True)
    active = queue / "active"
    active.mkdir(exist_ok=True)
    jobs = {}
    errors = 0
    empty_since = None
    encoder = EncoderProcess(ROOT/".venvs/lifesim/bin/python", ROOT/"vendor/models/Qwen3-Embedding-0.6B",
                             queue/f"{card}-embedding.log")
    warm = None
    disabled = False
    misses = 0
    pool = ThreadPoolExecutor(1)
    try:
        while True:
            for rid, (proc, lock, method) in list(jobs.items()):
                rc = proc.poll()
                if rc is None:
                    continue
                print(time.time(), card, rid, "exit", rc, flush=True)
                (queue/rid/"exit").write_text(str(rc))
                lock.rmdir()
                del jobs[rid]
                errors += int(rc != 0)
            if (queue/"PAUSE").exists() or time.time() >= until-900:
                break
            try:
                rows = load_plan(plan_path, context)
                ready = [r for r in rows if not (queue/r["id"]).exists() and dependency_ready(r)]
                free, life = room(slots)
                misses = 0
            except (OSError, KeyError, ValueError) as exc:
                misses += 1
                print("queue or metrics unavailable", type(exc).__name__, misses, flush=True)
                if misses >= 6:
                    raise RuntimeError("No usable queue or engine after six probes") from exc
                time.sleep(10)
                continue
            if not disabled and any(r["method"] == "stitch_official" for r in ready):
                if warm is None:
                    warm = pool.submit(encoder.start)
                if warm.done() and warm.exception():
                    print("encoder blocked", type(warm.exception()).__name__, flush=True)
                    disabled = True
            if jobs:
                empty_since = None
            else:
                empty_since = empty_since or time.monotonic()
                if time.monotonic()-empty_since > 240:
                    print("no compatible unclaimed work for four minutes", flush=True)
                    break
            stitches = sum(m == "stitch_official" for _,_,m in jobs.values())
            for r in ready:
                if free <= 0 or time.time() >= until-900:
                    break
                rid, method, bench = r["id"], r["method"], r["benchmark"]
                if bench == "lifesim" and life >= 4:
                    continue
                env = dict(os.environ)
                if method == "stitch_official":
                    if disabled or warm is None or not warm.done() or stitches >= 3:
                        continue
                    if encoder.proc.poll() is not None:
                        warm = pool.submit(encoder.start)
                        break
                    env["I3_STITCH_ENDPOINT"] = str(warm.result())
                key = r.get("source_id") or rid
                if not re.fullmatch(r"[A-Za-z0-9_-]+",key):
                    raise ValueError("invalid source id")
                # One source per attempt generation. An explicitly reviewed retry
                # must use a fresh generation ID after reconciling old evidence.
                lock = active / key
                try:
                    lock.mkdir()
                except FileExistsError:
                    continue
                claim = queue/rid
                try:
                    claim.mkdir()
                except FileExistsError:
                    lock.rmdir()
                    continue
                (claim/"card").write_text(card)
                (claim/"row.json").write_text(json.dumps(r))
                if (ROOT/"results"/EXP/bench/method/"qwen38-27b"/rid).exists():
                    lock.rmdir()
                    continue
                cmd = [sys.executable, "tools/run_one.py", "--experiment", EXP,
                       "--benchmark", bench, "--method", method, "--model", "qwen38-27b",
                       "--seed", "17", "--run-id", rid, "--attempt-id", "a01",
                       "--user", str(r["user"]), "--cases", ",".join(r["cases"]),
                       "--settings-json", json.dumps(r["settings"]), "--development",
                       "--execute", "--timeout", str(min(42300, int(until-time.time()-90)))]
                try:
                    with (claim/"out").open("x") as out:
                        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, env=env)
                except Exception:
                    lock.rmdir()
                    raise
                jobs[rid] = proc, lock, method
                print(time.time(), card, rid, "start", proc.pid, flush=True)
                free -= 1
                life += bench == "lifesim"
                stitches += method == "stitch_official"
            time.sleep(10)
    finally:
        for rid, (proc, lock, _) in jobs.items():
            rc = proc.wait()
            (queue/rid/"exit").write_text(str(rc))
            lock.rmdir()
            errors += int(rc != 0)
        pool.shutdown()
        encoder.close()
    print(time.time(), card, "FILL_DONE errors", errors, flush=True)
    return int(errors > 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("card")
    ap.add_argument("slots", type=int)
    ap.add_argument("until", type=int)
    ap.add_argument("--plan", type=Path, required=True)
    a = ap.parse_args()
    if not 0 < a.until-time.time() <= 43200 or not 1 <= a.slots <= 64:
        ap.error("invalid allocation")
    sys.exit(fill(a.card, a.slots, a.until, a.plan))
