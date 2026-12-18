"""MemPABench worker: native harness + provider hook.

The harness runs on the host; only optional memory databases run in Docker.
This adapter copies the native checkout to a disposable work directory, routes
model calls through the audited gateway, and optionally installs the provider
hook. Probe concurrency must be 1 in the first version because the controller
is one stateful object.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from methods.artifacts import mempa_plans
from methods.core import Journal
from methods.gateway import Gateway
from methods.rpc import RpcClient

from .base import (
    WorkerConfig,
    run_worker,
    write_json,
    write_status,
)


TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".jsonl", ".toml", ".cfg", ".ini"}


def _normalize_text_encodings(native: Path) -> None:
    """Re-encode legacy GBK fixtures in the disposable native copy to UTF-8."""
    converted = 0
    for path in native.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        raw = path.read_bytes()
        try:
            raw.decode("utf-8")
            continue
        except UnicodeDecodeError:
            pass
        for encoding in ("gbk", "gb18030"):
            try:
                text = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            path.write_text(text, encoding="utf-8")
            converted += 1
            break
    if converted:
        print(f"normalized {converted} legacy text file(s) to UTF-8 under {native}")


def _prepare(config: WorkerConfig) -> Path:
    source = config.native_root
    native = config.out_dir / "native" / "mempabench"
    if native.exists():
        shutil.rmtree(native)
    shutil.copytree(
        source,
        native,
        ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "workspace", "memory_raw_repos"),
    )
    _normalize_text_encodings(native)
    for junk in list(native.rglob("._*")) + list(native.rglob(".DS_Store")):
        if junk.is_file():
            junk.unlink()
    # Optional lazy imports: do not force mem0/memos when file memory is used.
    registry = native / "memory/registry.py"
    if registry.exists():
        text = registry.read_text(encoding="utf-8")
        replacements = [
            ("    from memory.backends.mem0_adapter import Mem0Adapter\n", ""),
            ("    from memory.backends.memos_adapter import MemOSAdapter\n", ""),
            (
                '    reg.register("mem0", Mem0Adapter, kind="backend")',
                '    reg.register("mem0", lambda **kw: __import__("memory.backends.mem0_adapter", fromlist=["Mem0Adapter"]).Mem0Adapter(**kw), kind="backend")',
            ),
            (
                '    reg.register("memos", MemOSAdapter, kind="backend")',
                '    reg.register("memos", lambda **kw: __import__("memory.backends.memos_adapter", fromlist=["MemOSAdapter"]).MemOSAdapter(**kw), kind="backend")',
            ),
        ]
        for old, new in replacements:
            text = text.replace(old, new)
        registry.write_text(text, encoding="utf-8")
    return native


def _rewrite_urls(native: Path, gateway_url: str) -> None:
    for path in native.rglob("*.py"):
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            # Some upstream fixtures are GBK; leave them byte-for-byte intact.
            continue
        updated = text.replace("https://openrouter.ai/api/v1", gateway_url)
        updated = re.sub(r"http://127\.0\.0\.1:\d+/v1", gateway_url, updated)
        if updated != text:
            path.write_text(updated, encoding="utf-8")


def _update_model_policies(native: Path, model_names: list[str]) -> None:
    import yaml

    path = native / "configs/model_request_policies.yaml"
    if not path.exists():
        return
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    models = [item for item in data.get("models", []) if item.get("model") not in set(model_names)]
    for name in model_names:
        models.append(
            {
                "provider_name": "openrouter",
                "model": name,
                "temperature": "send",
                "completion_tokens_parameter": "max_tokens",
                "reasoning_effort": "omit",
                "supports_tools": True,
                "supports_forced_tool_choice": True,
                "validated_roles": ["pa", "consolidation"],
            }
        )
    data["models"] = models
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _gateway_routes(settings: dict[str, Any]) -> dict[str, tuple[dict[str, Any], str]]:
    routes: dict[str, tuple[dict[str, Any], str]] = {}
    for role in ("actor", "user", "judge"):
        config = settings[role]
        routes[str(config["model"])] = (config, role)
    live = settings.get("live_judge") or settings["judge"]
    routes[str(live["model"])] = (live, "live_judge")
    return routes


def _install_windows_process_start() -> None:
    """MemPABench's process identity uses POSIX ``ps``; Windows has none.

    The value is only compared for PID-reuse detection, so the Win32 creation
    time is an equivalent identity. Benchmark source stays untouched.
    """
    import ctypes
    import ctypes.wintypes as wintypes

    from harness import runtime_activity

    process_query_limited_information = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE

    def process_start(pid: int) -> str | None:
        handle = kernel32.OpenProcess(process_query_limited_information, False, int(pid))
        if not handle:
            return None
        try:
            creation = wintypes.FILETIME()
            exit_time = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            if not kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                return None
            value = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
            return str(value)
        finally:
            kernel32.CloseHandle(handle)

    runtime_activity.process_start = process_start


def _install_httpx_timeout_bridge() -> None:
    """MemPABench providers pass ``httpx.Timeout`` to OpenAI's AsyncOpenAI.

    The installed OpenAI SDK talks ``httpx2`` (its async HTTP fork); the two
    Timeout classes are distinct, so AsyncOpenAI rejects the value. Alias the
    class the providers construct onto the SDK's HTTP package.
    """
    try:
        import httpx
        import httpx2
    except Exception:
        return
    if httpx.Timeout is not httpx2.Timeout:
        httpx.Timeout = httpx2.Timeout


def _install_windows_fs_shims() -> None:
    """Skip directory fsync, which Windows cannot open as a file.

    MemPABench's turn journal fsyncs the parent directory after creating a new
    file (POSIX durability). Windows raises PermissionError on that open; the
    file itself is still flushed, so the smoke run keeps its content.
    """
    try:
        from memory import turn_journal
    except Exception:
        return
    if hasattr(turn_journal, "TurnJournal"):
        turn_journal.TurnJournal._fsync_parent = lambda self: None


def _run_native(config: WorkerConfig, rpc: RpcClient, native: Path, gateway: Gateway) -> dict[str, Any]:
    _install_httpx_timeout_bridge()
    if os.name == "nt":
        _install_windows_process_start()
        _install_windows_fs_shims()
    from mempabench.cli import main as mempa_main

    settings = config.settings
    argv = [
        "mempabench",
        "run",
        "--run-id",
        settings.get("run_id", "i3agent"),
        "--persona-id",
        settings.get("persona_id", config.user or "user_a"),
        "--acc-range",
        settings.get("acc_range", "1-108"),
        "--memory-condition",
        settings.get("memory_condition", "nanobot_file_memory"),
        "--pa-model",
        settings["actor"]["model"],
        "--consolidation-model",
        settings["actor"]["model"],
        "--simulator-model",
        settings["user"]["model"],
        "--probe-concurrency",
        "1",
    ]
    if settings.get("score"):
        # A full timeline is required by the native scorer.
        pass
    old_argv = sys.argv
    sys.argv = argv
    try:
        mempa_main()
    except SystemExit as error:
        if error.code not in (0, None):
            raise
    finally:
        sys.argv = old_argv

    plans = mempa_plans(config.out_dir)
    if len(plans) != 1:
        return {"status": "failed", "reason": f"expected exactly one native run_plan.yaml, found {len(plans)}"}
    run_dir = plans[0].parent
    if run_dir.name != settings.get("run_id", "i3agent"):
        return {"status": "failed", "reason": "unexpected native MemPA run id"}
    ledger = json.loads((run_dir / "ledger.json").read_text(encoding="utf8"))
    steps = ledger.get("steps") or {}
    errors = {k: v.get("error") or v.get("failure_kind") or v.get("status")
              for k, v in steps.items() if v.get("error") or v.get("failure_kind")
              or v.get("status") not in ("done", "completed", "skipped")}
    if errors or not steps:
        return {"status": "failed", "reason": "native MemPA ledger incomplete",
                "step_errors": errors, "run_dir": str(run_dir)}
    result: dict[str, Any] = {"status": "completed", "run_dir": str(run_dir)}
    if settings.get("score"):
        score_argv = ["mempabench", "score", "--run-dir", str(run_dir)]
        sys.argv = score_argv
        try:
            mempa_main()
        except SystemExit as error:
            if error.code not in (0, None):
                raise
        finally:
            sys.argv = old_argv
        metrics = list((run_dir / "metrics").glob("llm__*.json"))
        result["metrics"] = {str(path.name): json.loads(path.read_text(encoding="utf-8")) for path in metrics}
    if settings.get("self_report"):
        report_argv = ["mempabench", "self-report", "--run-dir", str(run_dir)]
        sys.argv = report_argv
        try:
            mempa_main()
        except SystemExit as error:
            if error.code not in (0, None):
                raise
        finally:
            sys.argv = old_argv
    return result


def _run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    native = _prepare(config)
    gateway = Gateway(_gateway_routes(config.settings), Journal(config.out_dir / "usage.jsonl"))
    gateway.start()
    try:
        _rewrite_urls(native, gateway.url)
        _update_model_policies(
            native,
            [
                str(config.settings["actor"]["model"]),
                str(config.settings["user"]["model"]),
                str(config.settings["judge"]["model"]),
                str((config.settings.get("live_judge") or config.settings["judge"])["model"]),
            ],
        )
        os.chdir(native)
        sys.path.insert(0, str(native))
        shim = Path(__file__).resolve().parents[1] / "vendor" / "win_shims"
        if os.name == "nt" and shim.exists():
            sys.path.insert(0, str(shim))
        env = dict(os.environ)
        env.update(
            {
                "OPENROUTER_API_KEY": "LOCAL_GATEWAY",
                "MEMPA_WORKSPACE_ROOT": str(config.out_dir / "native"),
                "MEMPA_RUNS_ROOT": str(config.out_dir / "native" / "runs"),
                "MEMPA_JUDGE": "live",
                "MEMPA_JUDGE_URL": gateway.url,
                "MEMPA_JUDGE_PIN": "i3agent local smoke2 audited gateway",
                "MEMPA_JUDGE_API_KEY": "LOCAL_GATEWAY",
                "MEMPA_JUDGE_MODEL": str((config.settings.get("live_judge") or config.settings["judge"])["model"]),
                "MEMPA_JUDGE_RETRIES": str(config.settings.get("judge_retries", 0)),
                "MEMPA_JUDGE_DEADLINE_S": str(config.settings.get("judge_deadline_s", 60)),
                "MEMPA_JUDGE_POOL_ROUNDS": "1",
                "PYTHONPATH": str(native) + os.pathsep + str(shim) + os.pathsep + str(Path(__file__).resolve().parents[1]),
            }
        )
        os.environ.update(env)
        if config.method != "native":
            # Install the hook after the native checkout is on sys.path and
            # after MEMPA_* env vars are set.
            from .mempa_hook import install

            payload = {
                "actor": config.settings["actor"],
                "persona_id": config.settings.get("persona_id", config.user or "user_a"),
                "agent": {
                    "calibration_cases": config.settings.get("calibration_cases", []),
                    "rsi_enabled": bool(config.settings.get("rsi_enabled", False)),
                },
            }
            install(payload, rpc, out_dir=str(config.out_dir))
        result = _run_native(config, rpc, native, gateway)
        if config.method != "native" and config.settings.get("rsi_freeze"):
            rpc.freeze()
        write_json(config.out_dir / "native_result.json", result)
        return result
    finally:
        gateway.stop()


def run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    write_status(config.out_dir, stage="worker", status="running")
    result = _run(config, rpc)
    write_status(config.out_dir, stage="worker", status=str(result.get("status", "completed")))
    return result


if __name__ == "__main__":
    raise SystemExit(run_worker("mempa", run))
