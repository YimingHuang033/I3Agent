"""Qwen3.8-27B v1 queue: plan two Ours methods and five baselines and run them on one card.

Use qwen38-27b, seed 17. Old ours,
ours_full, ours_partial and ablations are rejected. Claims are atomic files on the
shared queue with a renewable lease; completed evidence stays under shared results.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import threading
from contextlib import contextmanager
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = "exp_v1_slai_qwen3_8"
MODEL = "qwen38-27b"
OURS = ("ours_full_scope", "ours_full_value")
BASELINES = ("native", "stateforge", "voi", "revoir", "stitch_official")
METHODS = OURS + BASELINES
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
        # Experiment 0 development gate chains (21 total). Never main-table evidence.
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
                            method=method, user=user, cases=[user], settings={"actor_calls_per_case": 512, "native_seed": 17},
                            run_id=f"{NAME}-main-vita-{user}-{method}", priority=2))
        for persona in PERSONAS:
            cases = yaml.safe_load((ROOT / f"config/cases/pi_main_{persona}.yaml").read_text(encoding="utf8"))["cases"]
            out.append(dict(id=f"main-pi-{persona}-{method}", group="main", benchmark="pi",
                            method=method, user=persona, cases=list(cases), settings={},
                            run_id=f"{NAME}-main-pi-{persona}-{method}", priority=2))
        for user, end in MEMPA:
            out.append(dict(id=f"main-mempa-{user}-{method}", group="main", benchmark="mempa",
                            method=method, user=user, cases=[user],
                            settings={"persona_id": user, "acc_range": f"1-{end}", "score": False},
                            run_id=f"{NAME}-main-mempa-{user}-{method}", priority=2))
    # Interleave the seven methods for each user instead of exhausting one first.
    return sorted(out, key=lambda r: (r["priority"], r["benchmark"], r["user"], r["method"]))


def command(row, root: Path, execute: bool, development: bool, calibration: str | None):
    argv = [sys.executable, str(root / "tools/run_one.py"), "--experiment", NAME,
            "--model", MODEL, "--benchmark", row["benchmark"], "--method", row["method"],
            "--seed", "17", "--run-id", row["run_id"], "--attempt-id", row.get("attempt_id", "a01"),
            "--user", row["user"], "--cases", ",".join(row["cases"]),
            "--settings-json", json.dumps(row["settings"])]
    if development:
        argv.append("--development")
    if calibration:
        argv += ["--calibration", calibration]
    if execute:
        argv.append("--execute")
    return argv


def attempts(root: Path, row: dict) -> Path:
    return root / "results" / NAME / row["benchmark"] / row["method"] / MODEL / row["run_id"] / "attempts"


def verified(root: Path, row: dict) -> bool:
    folder = attempts(root, row)
    try:
        def read(f):
            return json.loads(f.read_text(encoding="utf8"))
        manifest = read(folder.parent / "manifest.json")
        attempt = manifest["attempt_id"]
        if row.get("attempt_id", attempt) != attempt:
            return False
        path = folder / attempt
        stages = read(path / "status.json")["stages"]
        checks = read(path / "checks.json")
        saved = read(path / "worker_config.json")
        return (stages["worker"]["status"] == "completed"
                and stages["verification"]["status"] == "passed"
                and read(path / "worker_result.json")["status"] == "completed"
                and checks["status"] == "passed" and checks["run_id"] == row["run_id"]
                and manifest["run_id"] == row["run_id"]
                and manifest["model_profile"] == MODEL and manifest["seed"] == 17
                and all(saved[k] == row[k] for k in ("method", "user", "cases", "benchmark"))
                and all(saved["settings"].get(k) == v for k, v in row["settings"].items())
                and (row["group"] != "main" or
                     ((row["method"] in BASELINES or manifest.get("calibrated")) and not manifest.get("development_uncalibrated")))
                and bool(read(path / "scores.json")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


@contextmanager
def claim(queue, worker_id, row):
    import fcntl
    queue.mkdir(parents=True, exist_ok=True)
    marker = queue / (row["id"] + ".claim")
    # Never unlink the inode used for locking. A fresh inode permits double claims.
    with marker.with_suffix(".lock").open("a+b") as file:
        try:
            fcntllock = fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(file, fcntllock)
        except BlockingIOError:
            yield False
            return
        if marker.exists():
            # A crashed job or an earlier dispatcher may still own child processes.
            # Only the supervisor may clear this marker after checking the platform.
            yield False
            return
        with marker.open("x") as out:
            json.dump(dict(worker=worker_id, run_id=row["run_id"], time=time.time()), out)
        stop = threading.Event()

        def renew():
            while not stop.wait(30):
                os.utime(marker, None)

        thread = threading.Thread(target=renew, daemon=True)
        thread.start()
        try:
            yield True
        finally:
            stop.set()
            thread.join()
            marker.unlink(missing_ok=True)


def run_group(argv, root, env, timeout):
    proc = subprocess.Popen(argv, cwd=root, env=env, start_new_session=True)
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            if sig == signal.SIGTERM:
                time.sleep(2)
        proc.wait()
        return 75


def worker(args):
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    root = Path(args.release).resolve()
    queue = Path(args.queue).resolve()
    plan = [r for r in rows() if args.group in ("all", r["group"])
            and r["method"] in getattr(args, "methods", METHODS)
            and r["benchmark"] in getattr(args, "benchmarks", ("vita","pi","lifesim","mempa"))]
    if args.development:
        for r in plan:
            if r["group"] == "main":
                r.update(group="diagnostic", id="diagnostic-" + r["id"],
                         run_id="diagnostic-" + r["run_id"])
    deadline = time.monotonic() + 3600 * args.hours
    pending_plan = [r for r in sorted(plan, key=lambda r: r["priority"]) if not verified(root, r)]

    failed = threading.Event()

    def execute(row):
        is_dev = row["group"] != "main"
        if not args.execute:
            print(json.dumps({"argv": command(row, root, False, is_dev, args.calibration)}))
            return
        with claim(queue, args.worker_id, row) as held:
            if not held or verified(root, row):
                return
            folder = attempts(root, row)
            seq = max((int(d.name[1:]) for d in folder.glob("a*") if d.name[1:].isdigit()), default=0)
            if seq and not args.retry_failed:
                print(json.dumps({"needs_review": row["id"]}), flush=True)
                failed.set()
                return
            row = dict(row, attempt_id=f"a{seq+1:02d}")
            argv = command(row, root, True, is_dev, args.calibration)
            timeout = int(min(deadline - time.monotonic() - 30, args.task_timeout))
            if timeout < 60:
                failed.set()
                return
            env = dict(os.environ, QWEN38_BASE_URL=args.actor_url,
                       QWEN38_API_KEY=os.environ.get("QWEN38_API_KEY", "EMPTY"))
            print(json.dumps({"start": row["id"], "attempt": row["attempt_id"]}), flush=True)
            code = run_group(argv, root, env, timeout)
            ok = code == 0 and verified(root, row)
            if not ok:
                failed.set()
            report = dict(id=row["id"], run_id=row["run_id"], attempt=row["attempt_id"],
                          exit_code=code, verified=ok, time=time.time())
            dest = queue / "results" / (row["id"] + ".json")
            dest.parent.mkdir(exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(report), encoding="utf8")
            tmp.replace(dest)
            print(json.dumps(report), flush=True)

    slots = max(1, int(getattr(args, "concurrency", 1)))
    with ThreadPoolExecutor(max_workers=slots) as pool:
        active = set()
        while pending_plan or active:
            if time.monotonic() + 600 > deadline and not active:
                return 75
            while pending_plan and len(active) < slots and time.monotonic() + 600 < deadline:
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
                    failed.set()
                    print(json.dumps({"worker_error": str(error)}), flush=True)
    return 1 if failed.is_set() else 0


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
    work.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    work.add_argument("--benchmarks", nargs="+", choices=("vita","pi","lifesim","mempa"), default=("vita","pi","lifesim","mempa"))
    work.add_argument("--worker-id", required=True)
    work.add_argument("--actor-url", default="http://127.0.0.1:8100/v1")
    work.add_argument("--group", choices=("dev", "main", "all"), default="dev")
    work.add_argument("--hours", type=float, default=11.5)
    work.add_argument("--task-timeout", type=int, default=39600)
    work.add_argument("--calibration", default=None)
    work.add_argument("--retry-failed", action="store_true", help="only after confirming old workers have exited")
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
                              row["group"] == "dev", args.calibration)}, ensure_ascii=False))
        print(f"planned {len(selected)} rows", file=sys.stderr)
        return 0
    if os.name != "posix":
        parser.error("worker runs on the Linux cloud allocation only")
    if not 0 < args.hours <= 12 or args.concurrency < 1 or args.task_timeout <= 0:
        parser.error("invalid window, concurrency or timeout")
    if args.execute and args.group in ("all", "main") and set(args.methods).intersection(OURS) and not args.development and not args.calibration:
        parser.error("main table requires --calibration")
    return worker(args)


if __name__ == "__main__":
    raise SystemExit(main())
