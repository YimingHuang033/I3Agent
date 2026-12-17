"""Qwen3.8-27B v1 queue: plan the two fixed Ours methods and run them on one card.

Only ours_full_scope / ours_full_value, qwen38-27b, seed 17. Baselines, old ours,
ours_full, ours_partial and ablations are rejected. Claims are atomic files on the
shared queue with a renewable lease; completed evidence stays under shared results.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = "exp_v1_slai_qwen3_8"
MODEL = "qwen38-27b"
METHODS = ("ours_full_scope", "ours_full_value")
USERS = """A891207 B471882 B865629 D975700 E057330 F360923 J681677 K585155
B048564 E941775 J365414 J528498 L725289 M793481 N453690 O309411
P581430 P722245 P978297 Q089190""".split()
PERSONAS = ("researcher", "Financier", "marketer", "pharmacist")
MEMPA = (("user_a", 36), ("user_c", 31), ("user_d", 45))
DEV_VITA = "U010122"
DEV_PI = ("law_trainee", ["law_trainee_task_001", "law_trainee_task_004", "law_trainee_task_007"])
DEV_LIFE = ("154910448", "event_childcare_154910448", {"events": 2})


def rows():
    out = []
    for method in METHODS:
        # Experiment 0 development gate chains (6 total). Never main-table evidence.
        for bench, user, cases, settings in (
            ("vita", DEV_VITA, [DEV_VITA], {}),
            ("pi", DEV_PI[0], list(DEV_PI[1]), {}),
            ("lifesim", DEV_LIFE[0], [DEV_LIFE[1]], dict(DEV_LIFE[2])),
        ):
            out.append(dict(id=f"dev-{bench}-{method}", group="dev", benchmark=bench,
                            method=method, user=user, cases=cases, settings=settings,
                            run_id=f"{NAME}-dev-{bench}-{user}-{method}", priority=1))
        # Main table: 27 independent mainlines per method.
        for user in USERS:
            out.append(dict(id=f"main-vita-{user}-{method}", group="main", benchmark="vita",
                            method=method, user=user, cases=[user], settings={},
                            run_id=f"{NAME}-main-vita-{user}-{method}", priority=2))
        for persona in PERSONAS:
            cases = yaml.safe_load((ROOT / f"config/cases/pi_main_{persona}.yaml").read_text(encoding="utf8"))["cases"]
            out.append(dict(id=f"main-pi-{persona}-{method}", group="main", benchmark="pi",
                            method=method, user=persona, cases=list(cases), settings={},
                            run_id=f"{NAME}-main-pi-{persona}-{method}", priority=2))
        for user, end in MEMPA:
            out.append(dict(id=f"main-mempa-{user}-{method}", group="main", benchmark="mempa",
                            method=method, user=user, cases=[user],
                            settings={"persona_id": user},
                            run_id=f"{NAME}-main-mempa-{user}-{method}", priority=2))
    return out


def command(row, root: Path, execute: bool, development: bool, calibration: str | None):
    argv = [sys.executable, str(root / "tools/run_one.py"), "--experiment", NAME,
            "--model", MODEL, "--benchmark", row["benchmark"], "--method", row["method"],
            "--seed", "17", "--run-id", row["run_id"], "--attempt-id", "a01",
            "--user", row["user"], "--cases", ",".join(row["cases"]),
            "--settings-json", json.dumps(row["settings"])]
    if development:
        argv.append("--development")
    if calibration:
        argv += ["--calibration", calibration]
    if execute:
        argv.append("--execute")
    return argv


def attempt_dir(root: Path, row: dict) -> Path:
    return (root / "results" / NAME / row["benchmark"] / row["method"] / MODEL /
            row["run_id"] / "attempts" / "a01")


def verified(root: Path, row: dict) -> bool:
    path = attempt_dir(root, row)
    try:
        status = json.loads((path / "status.json").read_text(encoding="utf8"))
        result = json.loads((path / "worker_result.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return False
    worker = status.get("stages", {}).get("worker", {})
    verification = status.get("stages", {}).get("verification", {})
    return (worker.get("status") == "completed" and result.get("status") == "completed"
            and verification.get("status") == "passed")


def claim(queue: Path, worker: str, row: dict, stale_seconds: float = 180.0):
    """Atomically claim one row; reclaim only leases older than stale_seconds."""
    queue.mkdir(parents=True, exist_ok=True)
    lock = queue / f"{row['id']}.claim"
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf8") as handle:
                json.dump({"worker": worker, "run_id": row["run_id"], "time": time.time()}, handle)
            return lock
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime < stale_seconds:
                    return None
                lock.rename(queue / f"{row['id']}.stale.{int(time.time())}")
            except FileNotFoundError:
                continue
    return None


def worker(args):
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    root = Path(args.release).resolve()
    queue = Path(args.queue).resolve()
    plan = [r for r in rows() if args.group in ("all", r["group"])]
    deadline = time.monotonic() + 3600 * args.hours
    pending_plan = [r for r in sorted(plan, key=lambda r: r["priority"]) if not verified(root, r)]

    def execute(row):
        lock = claim(queue, args.worker_id, row)
        if lock is None:
            return None
        try:
            argv = command(row, root, args.execute, args.group != "main" or args.development, args.calibration)
            if not args.execute:
                print(json.dumps({"argv": argv}, ensure_ascii=False), flush=True)
                return row["id"]
            print(json.dumps({"start": row["id"], "run_id": row["run_id"]}), flush=True)
            timeout = int(max(1, min(deadline - time.monotonic(), args.task_timeout)))
            env = dict(os.environ, QWEN38_BASE_URL=args.actor_url,
                       QWEN38_API_KEY=os.environ.get("QWEN38_API_KEY", "local-i3agent-v1"))
            code = subprocess.run(argv, cwd=root, env=env, timeout=timeout).returncode
            ok = code == 0 and verified(root, row)
            (queue / "results").mkdir(exist_ok=True)
            (queue / "results" / f"{row['id']}.json").write_text(json.dumps(
                {"id": row["id"], "run_id": row["run_id"], "exit_code": code,
                 "verified": ok, "time": time.time()}, ensure_ascii=False), encoding="utf8")
            print(json.dumps({"done": row["id"], "exit_code": code, "verified": ok}), flush=True)
            return row["id"]
        finally:
            try:
                data = json.loads(lock.read_text(encoding="utf8"))
                if data.get("worker") == args.worker_id:
                    lock.unlink()
            except (OSError, ValueError):
                pass

    slots = max(1, int(getattr(args, "concurrency", 1)))
    with ThreadPoolExecutor(max_workers=slots) as pool:
        active = set()
        while pending_plan or active:
            if time.monotonic() + 300 > deadline and not active:
                return 75
            while pending_plan and len(active) < slots and time.monotonic() + 300 < deadline:
                row = pending_plan.pop(0)
                if verified(root, row):
                    continue
                active.add(pool.submit(execute, row))
            if not active:
                break
            done, active = wait(active, timeout=1, return_when=FIRST_COMPLETED)
            for future in done:
                try:
                    future.result()
                except Exception as error:
                    print(json.dumps({"worker_error": str(error)}), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--group", choices=("dev", "main", "all"), default="all")
    plan.add_argument("--out", type=Path, required=True)
    plan.add_argument("--execute", action="store_true")
    plan.add_argument("--calibration", default=None)
    work = sub.add_parser("worker")
    work.add_argument("--release", required=True)
    work.add_argument("--queue", required=True)
    work.add_argument("--worker-id", required=True)
    work.add_argument("--actor-url", default="http://127.0.0.1:8100/v1")
    work.add_argument("--group", choices=("dev", "main", "all"), default="dev")
    work.add_argument("--hours", type=float, default=11.5)
    work.add_argument("--task-timeout", type=int, default=7200)
    work.add_argument("--calibration", default=None)
    work.add_argument("--development", action="store_true")
    work.add_argument("--execute", action="store_true")
    work.add_argument("--concurrency", type=int, default=1)
    args = parser.parse_args()
    if args.cmd == "plan":
        selected = [r for r in rows() if args.group in ("all", r["group"])]
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf8") as handle:
            for row in selected:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        for row in selected:
            print(json.dumps({"id": row["id"], "argv": command(row, ROOT, False,
                              args.group != "main" or False, args.calibration)}, ensure_ascii=False))
        print(f"planned {len(selected)} rows", file=sys.stderr)
        return 0
    if os.name != "posix":
        parser.error("worker runs on the Linux cloud allocation only")
    if args.execute and args.group == "main" and not args.calibration:
        parser.error("main table requires --calibration")
    return worker(args)


if __name__ == "__main__":
    raise SystemExit(main())
