"""Fill available slots on an already running v1 GPU with independent E8 diagnostics."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
EXP = "exp_v1_slai_qwen3_8"


def plan():
    for user in ("A891207", "B471882", "B865629"):
        for arm, memory, budget in (("reference", "rewrite", 512), ("history", "full_context", 512),
                                    ("budget", "rewrite", 1024)):
            for method in ("ours_full_scope", "ours_full_value"):
                settings = dict(memory_type=memory, actor_calls_per_case=budget, native_seed=17,
                                selection_scope="e8-"+arm,
                                smoke_subtask_ids=[f"sub_{user}_{i}" for i in range(1, 5)])
                yield f"e8paired-{user}-{arm}-{method}", user, method, settings


def capacity(slots, workers, running, waiting, kv):
    if kv >= .85 or waiting >= 3:
        return 0
    return max(0, min(4, slots + 5 - workers, slots + 2 - running - waiting))


def room(slots):
    with urllib.request.urlopen("http://127.0.0.1:8100/metrics", timeout=5) as response:
        metrics = {s.split("{")[0]: float(s.split()[-1]) for s in response.read().decode().splitlines()
                   if s.startswith(("vllm:num_requests_running{", "vllm:num_requests_waiting{",
                                    "vllm:kv_cache_usage_perc{"))}
    workers = 0
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if any(a.endswith(b"tools/run_one.py") for a in p.read_bytes().split(b"\0")):
                workers += 1
        except OSError:
            continue
    return capacity(slots, workers, int(metrics["vllm:num_requests_running"]),
                    int(metrics["vllm:num_requests_waiting"]), metrics["vllm:kv_cache_usage_perc"])


def fill(card, slots, until):
    queue = ROOT / "logs" / "e8paired-dispatch"
    queue.mkdir(parents=True, exist_ok=True)
    jobs = {}
    errors = 0
    while True:
        for run, proc in list(jobs.items()):
            rc = proc.poll()
            if rc is not None:
                print(time.time(), run, "exit", rc, flush=True)
                errors += int(rc != 0)
                del jobs[run]
        todo = [r for r in plan() if not (queue/r[0]).exists()]
        if not todo or time.time() > until-3600 or (queue/"PAUSE").exists() or errors >= 2:
            break
        try:
            available = room(slots)
        except (OSError, KeyError, ValueError):
            break
        for run, user, method, settings in todo:
            if available <= 0:
                break
            claim = queue/run
            try:
                claim.mkdir()
            except FileExistsError:
                continue
            (claim/"card").write_text(card)
            if (ROOT/"results"/EXP/"vita"/method/"qwen38-27b"/run).exists():
                continue
            cmd = [sys.executable, "tools/run_one.py", "--experiment", EXP, "--benchmark", "vita",
                   "--method", method, "--model", "qwen38-27b", "--user", user, "--cases", user,
                   "--run-id", run, "--settings-json", json.dumps(settings), "--development",
                   "--execute", "--timeout", str(int(until-time.time()-60))]
            with (claim/"out").open("x") as out:
                jobs[run] = subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
            print(time.time(), run, "start", jobs[run].pid, flush=True)
            available -= 1
        time.sleep(12)
    for run, proc in jobs.items():
        print(time.time(), run, "exit", proc.wait(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card")
    parser.add_argument("slots", type=int)
    parser.add_argument("until", type=int)
    args = parser.parse_args()
    if not 0 < args.until-time.time() <= 43200 or args.slots not in (8, 12, 16):
        parser.error("invalid window or slot limit")
    fill(args.card, args.slots, args.until)
