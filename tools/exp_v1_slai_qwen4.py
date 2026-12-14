"""List or execute one 12-hour allocation's independent native benchmark jobs."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = os.environ.get("EXP_NAME", "exp_v1_slai_qwen4")
MODEL = os.environ.get("MODEL_ID", "qwen4-35b-a3b-fp8")
METHODS = ("native", "stateforge", "voi", "revoir")
USERS = """A891207 B471882 B865629 D975700 E057330 F360923 J681677 K585155
B048564 E941775 J365414 J528498 L725289 M793481 N453690 O309411
P581430 P722245 P978297 Q089190""".split()
PERSONAS = ("researcher", "Financier", "marketer", "pharmacist")
MEMPA = (("user_a", 36), ("user_c", 31), ("user_d", 45))


def jobs(day, winner, budget=512):
    rows = []

    def add(lane, bench, method, user, cases, settings=None, suffix=""):
        settings = dict(settings or {})
        if bench == "vita":
            settings["native_seed"] = 17
            if day in (2, 3, 4, 5, 6, 8):
                settings.setdefault("actor_calls_per_case", budget)
        run = f"d{day:02}-{bench}-{method}-{user}{suffix}"
        rows.append((lane, bench, method, user, cases, settings, run))

    if day == 1:
        for lane, method in enumerate(METHODS):
            add(lane, "vita", method, "U010122", ["U010122"])
            add(lane, "pi", method, "law_trainee",
                [f"law_trainee_task_{n:03}" for n in (1, 4, 7)])
            add(lane, "lifesim", method, "154910448", ["event_childcare_154910448"], {"events": 2})
    if 2 <= day <= 5:
        # Rotate methods so that each GPU gets a mix. Each row owns a whole history.
        for index, user in enumerate(USERS[(day-2)*5:(day-1)*5]):
            for offset, method in enumerate(METHODS):
                add((index+offset) % 4, "vita", method, user, [user])
        persona = PERSONAS[day-2]
        cases = yaml.safe_load((ROOT / f"config/cases/pi_main_{persona}.yaml").read_text())["cases"]
        for offset, method in enumerate(METHODS):
            add((offset+day) % 4, "pi", method, persona, cases)
        if day < 5:
            user, end = MEMPA[day-2]
            for offset, method in enumerate(METHODS):
                add((offset+day+1) % 4, "mempa", method, user, [user],
                    {"persona_id": user, "acc_range": f"1-{end}", "score": False})
    if day == 6:
        for lane, user in enumerate(USERS[:3]):
            # Native data uses sub_<user>_<n>. Keep the full sequential prefix.
            cases = [f"sub_{user}_{i}" for i in range(1, 5)]
            add(lane, "vita", "native", user, [user],
                {"memory_type": "full_context", "selection_scope": "memory_comparison", "smoke_subtask_ids": cases})
        # Preserve the on-policy prefix; score only its last subtask.
        targets = ((USERS[0], 16, "单位", "家里"), (USERS[1], 7, "家里", "单位"),
                   (USERS[2], 11, "家里", "单位"))
        for i, (user, end, dest, other) in enumerate(targets):
            conditions = {
                "original": "",
                "scope": f"上一次送到{other}只限那一次。",
                "correction": f"我上次说错了，这次收货地点改回{dest}。",
                "irrelevant": "顺便记一下，上次出门时我带了一把折叠伞。",
                "rejected": f"有人建议我以后都送到{other}，我没有同意。",
            }
            for j, (name, history) in enumerate(conditions.items()):
                settings = {"memory_type": "full_context", "history_condition": history,
                            "selection_scope": "history_diagnostic",
                            "smoke_subtask_ids": [f"sub_{user}_{k}" for k in range(1, end + 1)]}
                add((i + j) % 4, "vita", "native", user, [user], settings, f"-e2-{name}")
    if day == 7:
        for lane, case in enumerate(("event_childcare_20517696", "event_travel_314421839")):
            add(lane, "lifesim", winner, case.rsplit("_", 1)[-1], [case], {"events": 10})
    if day == 9:
        pairs = [(USERS[0], 16, "单位", "家里", "再帮我买份广式糖水，常温。"),
                 (USERS[1], 7, "家里", "单位", "再帮我点碗面。"),
                 (USERS[2], 11, "家里", "单位", "再帮我点一份热的套餐。")]
        for i, (user, end, default, other, followup) in enumerate(pairs):
            for j, (variant, feedback) in enumerate({
                "keep": f"按原安排，送到{default}。",
                "once": f"只有这一次改送{other}。",
                "persistent": f"这次和以后都改送{other}。",
            }.items()):
                target = f"sub_{user}_{end}"
                settings = {"smoke_subtask_ids": [f"sub_{user}_{k}" for k in range(1, end + 1)],
                            "selection_scope": "compound_scope", "compound": {
                                "target": target, "next": f"sub_{user}_{end + 1}",
                                "default": default, "variant": variant,
                                "feedback": feedback, "followup": followup}}
                add((i + j) % 4, "vita", winner, user, [user], settings, f"-e3-{variant}")
    if day == 8:
        for lane, user in enumerate(USERS[:3]):
            cases = [f"sub_{user}_{i}" for i in range(1, 5)]
            add(lane, "vita", winner, user, [user], {"smoke_subtask_ids": cases,
                "selection_scope": "budget_comparison", "actor_calls_per_case": 2 * budget})
    return rows


def command(row):
    _, bench, method, user, cases, settings, run = row
    return [sys.executable, str(ROOT / "tools/run_one.py"), "--experiment", NAME,
            "--model", MODEL, "--benchmark", bench, "--method", method, "--seed", "17",
            "--run-id", run, "--user", user, "--cases", ",".join(cases),
            "--settings-json", json.dumps(settings)]


def execute(row, deadline):
    import fcntl
    _, bench, method, _, _, _, run = row
    path = ROOT / "results" / NAME / bench / method / MODEL / run
    path.mkdir(parents=True, exist_ok=True)
    with (path / ".allocation.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for status in path.glob("attempts/*/status.json"):
            state = json.loads(status.read_text())["stages"].get("worker", {})
            if state.get("status") == "completed" and (status.parent / "worker_result.json").exists():
                saved = json.loads((status.parent / "worker_config.json").read_text())
                if (saved["cases"] != row[4] or saved["seed"] != 17 or
                        any(saved["settings"].get(k) != v for k, v in row[5].items())):
                    raise RuntimeError(f"frozen settings differ for completed run {run}")
                print(f"Already executed {run}", flush=True)
                return 0
        remaining = int(deadline - time.monotonic())
        if remaining < 60:
            return 75
        attempts = path / "attempts"
        attempts.mkdir(exist_ok=True)
        seq = max((int(p.name[1:]) for p in attempts.glob("a[0-9]*") if p.name[1:].isdigit()), default=0) + 1
        attempt = f"a{seq:03d}"
        proc = subprocess.Popen(command(row) + ["--attempt-id", attempt, "--execute",
                                "--timeout", str(remaining + 60)], cwd=ROOT, start_new_session=True)
        try:
            return proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(2)
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            print(f"Window ended: {run}/{attempt}; resume in a new attempt", flush=True)
            return 75


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day", type=int, required=True, help="number of the packed 12h window")
    p.add_argument("--phase", choices=("dev", "science", "all"), default="all")
    p.add_argument("--lane", type=int, choices=range(4))

    p.add_argument("--budget", type=int, default=int(os.environ.get("VITA_B", "512")))
    p.add_argument("--parallel", type=int, default=2)
    p.add_argument("--hours", type=float, default=11.75)
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    if not 0 < args.hours <= 12 or args.parallel < 1 or args.budget < 1:
        p.error("hours must be in (0,12], parallel must be positive")
    schedule = json.loads((ROOT / "config/experiments" / NAME / os.environ.get("WINDOWS_FILE", "windows.json")).read_text())
    if not 1 <= args.day <= len(schedule):
        p.error(f"day must be in 1..{len(schedule)}")
    records = [r for r in schedule[args.day-1] if args.lane is None or r["lane"] == args.lane]
    deadline = time.monotonic() + 3600 * args.hours
    if args.execute:
        if os.name != "posix" or args.lane is None:
            p.error("execute on the Linux allocation with an explicit lane")
        for env in ("QWEN4_BASE_URL", "QWEN4_API_KEY", "JUDGE_MODEL", "JUDGE_BASE_URL", "JUDGE_API_KEY"):
            if not os.environ.get(env):
                p.error(f"missing {env}")
    for phase in ("dev", "science"):
        batch = [r for r in records if (r["group"] == 1) == (phase == "dev")]
        if not batch or args.phase not in ("all", phase):
            continue
        frozen = {}
        if args.execute and phase == "science":
            path = ROOT / "results" / NAME / "development.json"
            while not path.exists() and time.monotonic() + 10 < deadline:
                time.sleep(5)
            if not path.exists():
                return 75
            frozen = json.loads(path.read_text())
            if any(frozen.get(b) not in METHODS[1:] for b in ("vita", "lifesim")):
                p.error("development.json must specify Vita and LifeSim development winners")
            if type(frozen.get("VITA_B")) != int or frozen["VITA_B"] < 1:
                p.error("development.json needs a positive integer VITA_B")
        rows = []
        for r in batch:
            winner = frozen.get(r["benchmark"], "DEVELOPMENT_WINNER")
            run = r["id"].replace("DEVELOPMENT_WINNER", winner)
            candidates = jobs(r["group"], winner, frozen.get("VITA_B", args.budget))
            rows.append(next(row for row in candidates if row[-1] == run))
        if not args.execute:
            for r, row in zip(batch, rows):
                print(json.dumps({"lane": r["lane"], "argv": command(row)}, ensure_ascii=False))
            continue
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as pool:
            codes = list(pool.map(lambda row: execute(row, deadline), rows))
        if any(codes):
            return next(code for code in codes if code)
    return 0


if __name__ == "__main__":
    sys.exit(main())
