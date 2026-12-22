#!/usr/bin/env python3
"""Run one (experiment, benchmark, method, model) cell.

Default is a plan-only dry run: it writes the manifest/worker config and prints
the worker command without starting any benchmark. Pass ``--execute`` to spawn
the native worker and serve the controller RPC.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from methods.artifacts import attempt_logs
from methods.core import Journal, digest, dump  # noqa: E402
from methods.gateway import Gateway  # noqa: E402
from methods.i3 import V1_POLICIES, features, resolve
from tools.collect import attempt_status
from tools.worker_paths import worker_interpreter
from methods.rpc import serve  # noqa: E402
from methods.runtime import build_controller, load_yaml, merge  # noqa: E402
from methods.run_lock import attempt_lock, terminal_smoke_exit  # noqa: E402

BENCHMARK_DIRS = {
    "pi": "Pi-Bench",
    "vita": "VitaBench-2.0",
    "mempa": "MemPABench",
    "lifesim": "LifeSim",
}
ADAPTERS = {
    "pi": "adapters.pi",
    "vita": "adapters.vita",
    "mempa": "adapters.mempa",
    "lifesim": "adapters.lifesim",
}


def sanitize(value: str) -> str:
    return "".join(character if character.isalnum() or character in "._-" else "_" for character in value)


def resolve_env(value: Any) -> Any:
    if isinstance(value, str):
        if value.startswith("${") and value.endswith("}"):
            return os.environ.get(value[2:-1], value)
        return value
    if isinstance(value, dict):
        return {key: resolve_env(item) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_env(item) for item in value]
    return value


def load_layers(experiment: str, benchmark: str, method: str, model: str) -> dict[str, Any]:
    protocol = load_yaml(ROOT / "config/experiments/protocol.yaml")
    model_profile = load_yaml(ROOT / f"config/models/{model}.yaml")
    benchmark_config = load_yaml(ROOT / f"config/benchmarks/{benchmark}.yaml")
    method_config = load_yaml(ROOT / f"config/methods/{method}.yaml")
    experiment_config = load_yaml(ROOT / f"config/experiments/{experiment}/{benchmark}.yaml")
    merged = merge(protocol, model_profile, benchmark_config, method_config, experiment_config)
    merged = resolve_env(merged)
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one I3Agent cell")
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--benchmark", required=True, choices=sorted(BENCHMARK_DIRS))
    parser.add_argument("--method", required=True)
    parser.add_argument("--model", default="default")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--attempt-id", default="a01")
    parser.add_argument("--user", default=None, help="override config user/persona")
    parser.add_argument("--cases", default=None, help="override comma-separated case list")
    parser.add_argument("--settings-json", type=json.loads, default={}, help="per-run worker settings (JSON object)")
    parser.add_argument("--calibration", type=Path, help="held-out action profiles JSON")
    parser.add_argument("--initial-controller-state", type=Path, default=None,
                        help="restore theta/method checkpoint from an earlier feedback arm (E6/E7)")
    parser.add_argument("--disable", nargs="+", help="ours_partial mechanism IDs")
    parser.add_argument("--strategies", type=json.loads, help="ours_partial strategy overrides (JSON)")
    parser.add_argument("--seed", type=int, help="set the experiment and actor sampling seed")
    parser.add_argument("--execute", action="store_true", help="spawn the worker; default is dry run")
    parser.add_argument("--development", action="store_true",
                        help="uncalibrated development gate run; Qwen3.8 v1 only, never formal evidence")
    parser.add_argument("--timeout", type=int, default=None, help="worker timeout seconds")
    args = parser.parse_args(argv)

    v1 = args.experiment == "exp_v1_slai_qwen3_8"
    if v1 and (args.method not in {*V1_POLICIES, "native", "stateforge", "voi", "revoir", "stitch_official"} or args.model != "qwen38-27b"
               or args.seed not in (None, 17)):
        parser.error("Qwen3.8 v1 requires a v1 baseline or fixed Ours method, qwen38-27b, seed 17")
    if v1:
        args.seed = 17
    if args.development and not v1:
        parser.error("--development is only valid for exp_v1_slai_qwen3_8")
    config = load_layers(args.experiment, args.benchmark, args.method, args.model)
    if args.disable is not None and args.method != "ours_partial":
        parser.error("--disable requires ours_partial")
    if args.strategies is not None and (
        args.method != "ours_partial" or not isinstance(args.strategies, dict)
    ):
        parser.error("--strategies requires ours_partial and a JSON object")
    if args.method in {"ours_full", "ours_partial", *V1_POLICIES}:
        try:
            config["fixed_run"] = v1 or args.experiment == "main"
            config["disabled"] = args.disable or config.get("disabled", [])
            features(args.method, config["disabled"])
            if args.calibration:
                profiles = json.loads(args.calibration.read_text(encoding="utf8"))
                key = f"{args.benchmark}/{args.model}/{args.method}"
                if key not in profiles:
                    parser.error(f"missing calibration profile {key}")
                config["calibration"] = profiles[key]
            if args.execute and config["fixed_run"] and not config.get("calibration") and not args.development:
                parser.error("fixed runs require a method-specific --calibration profile")
            strategies = resolve(args.method, config.get("strategies", {}))
            config["strategies"] = resolve(args.method, {**strategies, **(args.strategies or {})})
        except ValueError as error:
            parser.error(str(error))
    if not isinstance(args.settings_json, dict):
        parser.error("--settings-json requires an object")
    if args.settings_json:
        config["experiment_settings"] = merge(config.get("experiment_settings") or {}, args.settings_json)
    if args.seed is not None:
        config["seed"] = args.seed
        actor = config["roles"]["actor"]
        actor.setdefault("extra_body", {})["seed"] = args.seed
    if args.user:
        config["user"] = args.user
    if args.cases:
        config["cases"] = [item.strip() for item in args.cases.split(",") if item.strip()]
    if not args.cases and config.get("cases_file"):
        case_path = Path(str(config["cases_file"]))
        if not case_path.is_absolute():
            case_path = ROOT / case_path
        if case_path.exists():
            payload = yaml.safe_load(case_path.read_text(encoding="utf-8")) or {}
            config["cases"] = list(payload.get("cases") or [])
            if payload.get("user"):
                config.setdefault("user", payload["user"])
    run_id = args.run_id or datetime.now().strftime("r%Y%m%d_%H%M%S")
    if config.get("calibration"):
        owners = (config.get("cases") or []) if args.benchmark == "vita" else [config.get("user")]
        if set(map(str, owners)).intersection(config["calibration"]["users"]):
            parser.error("calibration overlap with evaluated user")
    model_id = sanitize(str(config.get("model_id") or args.model))
    run_dir = ROOT / "results" / args.experiment / args.benchmark / args.method / model_id / run_id
    attempt_dir = run_dir / "attempts" / args.attempt_id
    attempt_dir.mkdir(parents=True, exist_ok=True)

    with attempt_lock(attempt_dir):
        if args.experiment == "main" and (attempt_dir / "worker_result.json").exists():
            print("main attempt already has results, choose a fresh run or attempt", file=sys.stderr)
            return 2
        if args.execute and args.experiment in {"smoke", "smoke2", "local-smoke2"} and args.benchmark in ADAPTERS:
            previous = terminal_smoke_exit(attempt_dir)
            if previous == 0 and attempt_status(
                attempt_dir, require_checks=True, unscored_mempa=args.benchmark == "mempa"
            ) != "completed":
                print("Incomplete smoke evidence, use a fresh attempt-id", file=sys.stderr)
                return 2
            if previous is not None:
                print(json.dumps({"status": "reused_terminal_attempt", "exit_code": previous, "run_dir": str(run_dir)}))
                return previous
        return run_attempt(args, config, run_dir, attempt_dir)


def stop_worker(process):
    if process.poll() is None:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
    return process.wait(timeout=5)


def stalled(gateway, started, now, idle):
    return now - max(started, gateway.last_success) >= idle


def run_attempt(args, config, run_dir, attempt_dir):
    logs = attempt_logs(attempt_dir)
    logs.mkdir(parents=True, exist_ok=True)
    run_id = run_dir.name
    model_id = run_dir.parent.name
    native_root = ROOT / BENCHMARK_DIRS[args.benchmark]
    if not native_root.exists():
        dump(
            run_dir / "manifest.json",
            {
                "experiment": args.experiment,
                "benchmark": args.benchmark,
                "method": args.method,
                "model_id": model_id,
                "run_id": run_id,
                "attempt_id": args.attempt_id,
                "created_at": datetime.now().isoformat(),
                "status": "blocked",
                "reason": f"benchmark checkout missing: {native_root}",
            },
        )
        dump(
            attempt_dir / "status.json",
            {
                "stages": {
                    "worker": {
                        "status": "blocked",
                        "detail": {"reason": f"benchmark checkout missing: {native_root}"},
                    }
                }
            },
        )
        print(f"benchmark checkout missing: {native_root}; run scripts/bootstrap_benchmarks.sh", file=sys.stderr)
        return 2

    roles = config.get("roles") or {}
    upstream_roles = {
        "actor": copy.deepcopy(roles.get("actor") or {}),
        "user": copy.deepcopy(roles.get("user") or {}),
        "judge": copy.deepcopy(roles.get("judge") or {}),
        "live_judge": copy.deepcopy(roles.get("live_judge") or roles.get("judge") or {}),
    }
    if not upstream_roles["actor"]:
        print("config/models/<profile>.yaml has no roles.actor; cannot build controller", file=sys.stderr)
        return 2

    gateway = None
    worker_roles = copy.deepcopy(upstream_roles)
    if args.execute:
        routes = {
            role: (role_config, role)
            for role, role_config in upstream_roles.items()
            if role_config.get("model")
        }
        if args.experiment == "exp_v1_slai_qwen3_8":
            for role, (route, _) in routes.items():
                key = route.get("key_env")
                if (key and not os.environ.get(key)) or not str(route.get("base_url", "")).startswith(("http://","https://")):
                    reason = f"missing runtime config for {role} (check endpoint and {key})"
                    dump(attempt_dir / "status.json", {"stages":{"worker":{"status":"blocked","detail":{"reason":reason}}}})
                    print(reason, file=sys.stderr)
                    return 2
        limit = (config.get("experiment_settings") or {}).get("actor_calls_per_case")
        gateway = Gateway(
            routes, Journal(logs / "gateway.jsonl"),
            transcripts=Journal(logs / "transport.jsonl"),
            case_budget=(attempt_dir / "active_case.txt", int(limit)) if limit is not None else None,
        )
        gateway.start()
        worker_roles = {
            role: {**config, "model": role, "base_url": gateway.url, "key_env": None, "api_key": "LOCAL_GATEWAY", "local_key": "LOCAL_GATEWAY"}
            for role, config in upstream_roles.items()
        }
    actor = worker_roles["actor"]
    user = worker_roles["user"]
    judge = worker_roles["judge"]
    live_judge = worker_roles["live_judge"]

    benchmark_settings = copy.deepcopy(config.get("settings") or {})
    settings = merge(
        benchmark_settings,
        {
            "actor": actor,
            "user": user,
            "judge": judge,
            "live_judge": live_judge,
            "run_id": run_id,
        },
        config.get("experiment_settings") or {},
    )
    cases = list(config.get("cases") or [])
    user_id = str(config.get("user") or (cases[0] if cases else ""))
    worker_config = {
        "benchmark": args.benchmark,
        "method": args.method,
        "out_dir": str(attempt_dir),
        "native_root": str(native_root),
        "user": user_id,
        "cases": cases,
        "settings": settings,
        "seed": int(config.get("seed", 42)),
    }
    worker_config_path = attempt_dir / "worker_config.json"
    dump(worker_config_path, worker_config)

    manifest = {
        "experiment": args.experiment,
        "benchmark": args.benchmark,
        "method": args.method,
        "model_id": model_id,
        "run_id": run_id,
        "attempt_id": args.attempt_id,
        "created_at": datetime.now().isoformat(),
        "native_root": str(native_root),
        "cases": cases,
        "repeat_count": int(config.get("repeat_count", 1)),
        "budgets": config.get("budget") or {},
        "config_digest": digest(config),
        "upstream_lock": load_yaml(ROOT / "config/upstream.lock.json"),
        "upstream_roles": upstream_roles,
        "gateway": {"url": gateway.url if gateway else None},
        "worker_config": str(worker_config_path),
        "logs_dir": str(logs),
    }
    if args.experiment == "exp_v1_slai_qwen3_8":
        manifest["development_uncalibrated"] = bool(args.development)
    if args.method in {"ours_full", "ours_partial", *V1_POLICIES}:
        manifest.update(strategies=config["strategies"], disabled=config["disabled"],
                        calibrated=bool(config.get("calibration")),
                        development_uncalibrated=bool(args.experiment == "exp_v1_slai_qwen3_8" and args.development and not config.get("calibration")),
                        calibration_digest=digest(config.get("calibration")))
    manifest.update(model_profile=args.model, seed=worker_config["seed"], user=user_id,
                    comparison_digest=digest([args.benchmark, user_id, cases, worker_config["seed"],
                        config.get("settings"), config.get("experiment_settings"), upstream_roles,
                        manifest["budgets"], manifest["upstream_lock"], manifest["repeat_count"]]))
    dump(run_dir / "manifest.json", manifest)

    worker_python = worker_interpreter(ROOT, args.benchmark, config.get("worker_python"))
    command = [str(worker_python), "-m", ADAPTERS[args.benchmark], "--config", str(worker_config_path)]
    dump(attempt_dir / "command.json", {"argv": command, "cwd": str(ROOT), "execute": args.execute})

    if not args.execute:
        print(json.dumps({"status": "planned", "run_dir": str(run_dir), "command": command}, ensure_ascii=False, indent=2))
        return 0

    if not worker_python.is_file() or not os.access(worker_python, os.X_OK):
        if gateway is not None:
            gateway.stop()
        dump(
            attempt_dir / "status.json",
            {"stages": {"worker": {"status": "blocked", "detail": {"reason": f"worker python missing: {worker_python}"}}}},
        )
        print(f"worker python missing: {worker_python}", file=sys.stderr)
        return 2

    controller = None
    if args.method != "native":
        controller = build_controller(
            method_id=args.method,
            method_config=config,
            model_config=actor,
            journal=Journal(logs / "controller.jsonl"),
            theta=config.get("theta"),
            enable_rsi=bool(
                config.get("rsi_enabled")
                or (config.get("settings") or {}).get("rsi_enabled")
                or (config.get("experiment_settings") or {}).get("rsi_enabled")
            ),
        )
        state_spec = args.initial_controller_state
        if state_spec is None:
            for blob in (config.get("settings") or {}, config.get("experiment_settings") or {}):
                if isinstance(blob, dict) and blob.get("initial_controller_state"):
                    state_spec = Path(str(blob["initial_controller_state"]))
                    break
        if state_spec is not None:
            state_path = state_spec if state_spec.is_absolute() else ROOT / state_spec
            initial_state = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(initial_state, dict):
                raise ValueError("initial controller state must be a JSON object")
            if config.get("clear_rsi_summary") or any(
                isinstance(b, dict) and b.get("clear_rsi_summary")
                for b in (config.get("settings") or {}, config.get("experiment_settings") or {})
            ):
                if isinstance(initial_state.get("rsi"), dict):
                    initial_state["rsi"] = {}
            if config.get("reset_theta") or any(
                isinstance(b, dict) and b.get("reset_theta")
                for b in (config.get("settings") or {}, config.get("experiment_settings") or {})
            ):
                initial_state.pop("theta", None)
                initial_state.pop("theta_hash", None)
            controller.restore({"snapshot": initial_state})
    if args.method == "stitch_official" and gateway is not None:
        gateway.embed = controller.method._encode
    log_path = logs / "worker.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for role_config in upstream_roles.values():
        if role_config.get("key_env"):
            env.pop(role_config["key_env"], None)
    env["PYTHONUTF8"] = "1"
    env["I3AGENT_RUN_ID"] = run_id
    env["I3AGENT_ATTEMPT_ID"] = args.attempt_id
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + str(native_root) + os.pathsep + env.get("PYTHONPATH", "")
    started = time.monotonic()
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.PIPE if controller is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE if controller is not None else log,
            stderr=log,
            text=True,
            encoding="utf-8",
            bufsize=1,
            start_new_session=os.name == "posix",
        )
        if controller is not None:
            def _serve_rpc():
                try:
                    serve(controller, reader=process.stdout, writer=process.stdin)
                except Exception as error:
                    log.write(f"\nRPC server error: {type(error).__name__}: {error}\n")
                    log.flush()

            threading.Thread(target=_serve_rpc, name="i3agent-rpc", daemon=True).start()
        timeout = args.timeout or int(config.get("budget", {}).get("wall_timeout_seconds") or 108000)
        stop = time.monotonic() + timeout
        timeout_reason = None
        stitch = controller.method if args.method == "stitch_official" else None
        while True:
            now = time.monotonic()
            if process.poll() is not None:
                code = process.returncode
                break
            if stitch and stitch.failed.is_set():
                timeout_reason = "fatal STITCH stage failure"
            elif now >= stop:
                timeout_reason = "allocation wall limit"
            elif (args.experiment == "exp_v1_slai_qwen3_8" and gateway is not None
                    and stalled(gateway, started, now, 240)):
                timeout_reason = "no successful model or embedding response for 240s"
            if timeout_reason:
                log.write(f"\nStopping worker: {timeout_reason}\n")
                code = stop_worker(process)
                if code == 0:
                    code = 124
                break
            try:
                code = process.wait(timeout=min(2,stop-now))
                break
            except subprocess.TimeoutExpired:
                continue
    if args.method == "stitch_official":
        controller.method.cancel_stage()
    if gateway is not None:
        gateway.stop()
    worker_code = code
    checker_code = None
    if code == 0 and args.experiment in {"smoke", "smoke2", "local-smoke2", "main", "exp_v1_slai_qwen3_8"} and args.benchmark in {"lifesim", "vita", "pi", "mempa"}:
        with (logs / "checks.log").open("w", encoding="utf-8") as check_log:
            try:
                verification = subprocess.run(
                    [str(worker_python), str(ROOT / "tools" / f"check_{args.benchmark}_smoke.py"),
                     "--attempt", str(attempt_dir)], timeout=120,
                    cwd=str(ROOT), env=env, stdout=check_log, stderr=subprocess.STDOUT,
                )
                checker_code = code = verification.returncode
            except subprocess.TimeoutExpired:
                timeout_reason = "checker exceeded 120s"
                check_log.write(timeout_reason + "\n")
                checker_code = code = 124
    if controller is not None:
        try:
            state = controller.checkpoint()
            dump(attempt_dir / "controller_state.json", state)
            if isinstance(state.get("snapshot"), dict):
                dump(attempt_dir / "method_snapshot.json", state["snapshot"])
        except Exception as state_error:
            with log_path.open("a", encoding="utf-8") as state_log:
                state_log.write(f"\ncontroller state persistence error: {type(state_error).__name__}: {state_error}\n")
    elapsed = time.monotonic() - started
    result_path = attempt_dir / "worker_result.json"
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
    status_path = attempt_dir / "status.json"
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = {}
    stages = status.setdefault("stages", {})
    worker = stages.setdefault("worker", {})
    final = "completed" if code == 0 else "failed"
    if worker_code != 0 and (worker.get("status") == "blocked" or result.get("status") == "blocked"):
        final = "blocked"
    # Retain the adapter traceback and distinguish a checker failure from a worker crash.
    worker.update(status=final, exit_code=code, worker_exit_code=worker_code,
                  elapsed_sec=elapsed, result=result)
    if timeout_reason:
        worker["stop_reason"] = timeout_reason
    if checker_code is not None:
        stages["verification"] = {"status": "passed" if checker_code == 0 else "failed",
                                  "exit_code": checker_code}
    status["updated_at"] = datetime.now().isoformat()
    dump(status_path, status)
    print(json.dumps({"status": final, "exit_code": code, "run_dir": str(run_dir)}, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
