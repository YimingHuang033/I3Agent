"""Pi-Bench worker: provider wrapper around NanoBot's AgentLoop.

First-version integration. It preserves the official user agent, AppWorld/file
tools, task order, `/new` reset and the native evaluator. The controller sees
only public messages, tool definitions and tool returns.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from methods.rpc import RpcClient

from .base import (
    WorkerConfig,
    blocked,
    observation,
    record_rsi_feedback,
    record_rsi_summary,
    record_usage,
    run_worker,
    write_json,
    write_status,
    write_trace,
)


def mark_budget_case(config, task_id):
    """Use Pi's native identity boundary; /new does not create another budget."""
    if config.settings.get("actor_calls_per_case") is None:
        return
    if not task_id or (config.cases and task_id not in config.cases):
        raise ValueError("Pi received an unselected task identity")
    marker = config.out_dir / "active_case.txt"
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(task_id, encoding="utf8")
    tmp.replace(marker)


def load_native(root: Path) -> Path:
    sys.path[:0] = [str(root), str(root / "third_party/nanobot")]
    return root


def _history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        role = str(message.get("role") or "user")
        content = message.get("content") or ""
        tool_calls = message.get("tool_calls")
        if tool_calls and not content:
            content = json.dumps(tool_calls, ensure_ascii=False)
        rows.append({"id": f"m{index:04d}", "role": role, "content": str(content)})
    return rows


def source_reply(bus: Any, returned: str | None, channel: str, chat_id: str) -> str:
    delivered: list[str] = []
    while True:
        try:
            message = bus.outbound.get_nowait()
        except Exception:
            break
        if message.channel != channel or message.chat_id != chat_id:
            continue
        if (message.metadata or {}).get("_progress"):
            continue
        if message.content:
            delivered.append(message.content)
    reply = "\n\n".join(delivered) if delivered else (returned or "")
    if not reply.strip():
        raise RuntimeError("Pi channel produced no user-visible reply")
    return reply


def _native_client(config: dict[str, Any], root: Path, role: str):
    from src.llm import LLMClient

    api_key = os.environ.get(str(config.get("key_env") or ""), str(config.get("local_key") or "EMPTY"))
    return LLMClient(
        model=config["model"],
        base_url=config["base_url"],
        api_key=api_key,
        temperature=config.get("temperature", 0),
        max_retries=config.get("max_retries", 2),
        request_timeout=config.get("timeout", 180),
        extra_kwargs={
            "max_tokens": config.get("max_tokens", 4096),
            **(config.get("extra_body") or {}),
        },
    )


def _run_native(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    root = load_native(config.native_root)
    os.chdir(root)
    from src.channels.base import BaseChannel
    from src.data import UserDataRepository
    from src.runner.runner import BenchmarkRunner
    from src.user_agent.user_agent import UserAgent
    from nanobot.agent.loop import AgentLoop
    from nanobot.bus.events import InboundMessage
    from nanobot.bus.queue import MessageBus
    from nanobot.providers.base import LLMProvider

    settings = config.settings
    actor_config = settings["actor"]
    user_config = settings["user"]
    judge_config = settings["judge"]
    workspace = config.out_dir / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    from nanobot.agent.hooks import JsonStorageHook
    from nanobot.providers.custom_provider import CustomProvider

    class Channel(BaseChannel):
        def set_runtime_identity(self, *, sender_id: str, chat_id: str):
            mark_budget_case(config, chat_id)
            self.sender, self.chat = sender_id, chat_id

        async def connect(self):
            pass

        async def disconnect(self):
            try:
                await executor.close_mcp()
            finally:
                pass

        async def reset(self):
            self.flush()
            await executor._process_message(
                InboundMessage(channel="i3agent", sender_id=self.sender, chat_id=self.chat, content="/new"),
                session_key="i3agent:" + self.sender,
            )
            while not executor.bus.outbound.empty():
                executor.bus.outbound.get_nowait()

        async def send(self, message: str):
            result = await executor._process_message(
                InboundMessage(channel="i3agent", sender_id=self.sender, chat_id=self.chat, content=message),
                session_key="i3agent:" + self.sender,
            )
            reply = source_reply(executor.bus, result.content if result else None, "i3agent", self.chat)
            await self._recv(reply)

    executor = AgentLoop(
        MessageBus(),
        CustomProvider(api_key="LOCAL_GATEWAY", api_base=actor_config["base_url"], default_model=actor_config["model"]),
        workspace,
        model=actor_config["model"],
        hooks=[JsonStorageHook(config.out_dir / "native_traces")],
        max_iterations=config.settings.get("tool_iterations", 20),
        max_tokens=actor_config.get("max_tokens", 4096),
        restrict_to_workspace=True,
        brave_api_key=os.environ.get("BRAVE_SEARCH_API_KEY"),
        mcp_servers=settings.get("mcp_servers", {}),
    )
    user = UserAgent(
        user_root=str(root / "data" / config.user),
        repository=UserDataRepository(str(root / "data"), root),
        llm_client=_native_client(user_config, root, "user"),
        task_ids=config.cases or None,
        model_id=actor_config["model"],
        output_root=str(config.out_dir / "native_outputs"),
        workspace_dir=workspace,
        history_config_path=root / "config/bench/evaluation/trace_history.yaml",
        intent_parse_retries=2,
    )
    async def _run():
        channel = Channel({})
        async with channel:
            return await BenchmarkRunner(
                channel,
                user,
                max_turns=settings.get("max_turns", 30),
                turn_timeout=settings.get("turn_timeout", 600),
            ).run()

    result = asyncio.run(_run())
    write_json(config.out_dir / "native_run.json", dataclasses.asdict(result))
    if any(task.status in {"ERROR", "TIMEOUT"} for task in result.tasks):
        raise RuntimeError("native Pi task failed")
    return _evaluate(config, root, actor_config, judge_config)


def _evaluate(config: WorkerConfig, root: Path, actor_config: dict[str, Any], judge_config: dict[str, Any]) -> dict[str, Any]:
    import yaml

    from src.evaluation.runner import TraceEvaluationRunner

    result = asyncio.run(
        TraceEvaluationRunner(
            model_id=actor_config["model"],
            user_id=config.user,
            logs_dir=config.out_dir / "native_traces",
            workspace_dir=config.out_dir / "workspace",
            config_path=root / "config/bench/evaluation/trace_history.yaml",
            output_dir=config.out_dir / "native_outputs",
            scoring="both",
            llm_client=_native_client(judge_config, root, "judge"),
            task_ids=config.cases or None,
            data_root=root / "data",
        ).run()
    )
    result = dataclasses.asdict(result)
    result["task_results"] = [
        json.loads(Path(path).read_text()) for path in result.get("score_paths", [])
    ]
    checklist = int(result.get("checklist_evaluated_tasks") or 0)
    proactive = int(result.get("proactiveness_evaluated_tasks") or 0)
    if proactive != len(config.cases):
        raise RuntimeError("Pi evaluator did not score proactiveness for all selected tasks")
    expected = set()
    for case in config.cases:
        path = root / "data" / config.user / "tasks" / case / "task.yaml"
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        objectives = payload.get("objectives") or {}
        has_criteria = any(str(item.get("criterion", "")).strip() for item in objectives.get("checklist") or [])
        if has_criteria or objectives.get("tools_evaluation_path"):
            expected.add(case)
    tasks = [doc["task"] for doc in result["task_results"]]
    scored = {task["task_id"] for task in tasks if task["checklist"] is not None}
    proactive_ids = {task["task_id"] for task in tasks if task["proactiveness"] is not None}
    if proactive_ids != set(config.cases) or scored != expected or checklist != len(expected):
        raise RuntimeError(f"Pi score coverage differs from selection: checklist {scored ^ expected}, "
                           f"proactiveness {proactive_ids ^ set(config.cases)}")
    result["checklist_not_applicable"] = sorted(set(config.cases) - expected)
    write_json(config.out_dir / "scores.json", result)
    return result


def _run_method(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    root = load_native(config.native_root)
    os.chdir(root)
    from src.channels.base import BaseChannel
    from src.data import UserDataRepository
    from src.runner.runner import BenchmarkRunner
    from src.user_agent.user_agent import UserAgent
    from nanobot.agent.loop import AgentLoop
    from nanobot.agent.hooks import JsonStorageHook
    from nanobot.bus.events import InboundMessage
    from nanobot.bus.queue import MessageBus
    from nanobot.providers.base import LLMProvider, LLMResponse, ToolCallRequest

    settings = config.settings
    actor_config = settings["actor"]
    user_config = settings["user"]
    judge_config = settings["judge"]
    workspace = config.out_dir / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    trace_rows: list[dict[str, Any]] = []
    current_task = config.cases[0] if config.cases else "task"
    e5a_done: set[str] = set()
    e5a_cfg = settings.get("e5a") if isinstance(settings.get("e5a"), dict) else None

    class MethodProvider(LLMProvider):
        def get_default_model(self):
            return actor_config["model"]

        async def chat(self, messages, tools=None, **kwargs):
            history = _history(messages)
            obs = observation(
                tracker=_NoopTracker(history),
                native_ids={
                    "run_id": os.environ.get("I3AGENT_RUN_ID", ""),
                    "attempt_id": os.environ.get("I3AGENT_ATTEMPT_ID", ""),
                    "user_id": config.user,
                    "case_id": current_task,
                    "turn_id": str(len(trace_rows)),
                },
                context={
                    "benchmark": "pi",
                    "workspace": str(workspace),
                    "user_can_correct": True,
                    "evidence_note": "Public conversation messages only; no hidden intents.",
                },
                tools=tools or [],
                capabilities=["ask", "respond", "tool"],
            )
            e5a_trigger = int(e5a_cfg.get("trigger_turn", 0)) if e5a_cfg else 0
            e5a_key = f"{current_task}:{e5a_trigger}"
            e5a_active = bool(e5a_cfg and current_task == str(e5a_cfg.get("target") or "")
                              and e5a_key not in e5a_done and len(trace_rows) == e5a_trigger)
            e5a_rec: dict[str, Any] = {}
            if e5a_active:
                snap = rpc.checkpoint()
                e5a_rec = {
                    "target": current_task,
                    "fact": e5a_cfg.get("fact"),
                    "first_action": e5a_cfg.get("first_action"),
                    "history_len": len(obs.get("history") or []),
                    "checkpoint": snap,
                }
                fact_text = e5a_cfg.get("fact_text")
                if e5a_cfg.get("fact") == "after" and fact_text:
                    obs.setdefault("history", []).append({
                        "id": "e5a_fact_injected", "role": "user", "content": str(fact_text),
                    })
                write_json(config.out_dir / "e5a" / f"{current_task}_pre_action.json", {
                    k: v for k, v in e5a_rec.items() if k != "checkpoint"
                } | {"theta_hash": (snap or {}).get("theta_hash") if isinstance(snap, dict) else None})
            response = rpc.act(obs)
            action = response["action"]
            if e5a_active:
                original_type = action.get("type")
                forced = str(e5a_cfg.get("first_action") or "act")
                override = False
                if forced == "ask" and action.get("type") != "ask":
                    action = {"type": "ask", "text": str(action.get("text") or
                              "Could you clarify the missing details before I proceed?")[:500]}
                    override = True
                elif forced in {"act", "respond"} and action.get("type") == "ask":
                    action = {"type": "respond", "text": str(action.get("text") or
                              "Proceeding with the available information.")[:500]}
                    override = True
                e5a_done.add(e5a_key)
                write_json(config.out_dir / "e5a" / f"{current_task}_first_action.json", {
                    "target": current_task, "fact": e5a_cfg.get("fact"), "required": forced,
                    "original_type": original_type, "final_type": action.get("type"),
                    "forced_override": override, "history_len": len(obs.get("history") or []),
                    "theta_hash": response.get("theta_hash"),
                })
            trace_rows.append(
                {
                    "event_id": f"a{len(trace_rows) + 1:04d}",
                    "type": "action",
                    "role": "assistant",
                    "payload": action,
                    "native_ref": f"pi/{config.user}/{current_task}",
                }
            )
            if action["type"] == "tool":
                return LLMResponse(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id=f"call_{len(trace_rows):06d}",
                            name=action["name"],
                            arguments=action["arguments"],
                        )
                    ],
                )
            return LLMResponse(content=action.get("text") or "")

    def is_calibration(task: str) -> bool:
        return bool(settings.get("rsi_calibration")) and task in set(settings.get("calibration_cases", []))

    def finish_task(task: str) -> None:
        write_trace(config.out_dir, config.user, task, trace_rows)
        finish_resp = rpc.finish(public_trace=trace_rows, case_id=task, calibration=is_calibration(task))
        record_rsi_feedback(config.out_dir, task, finish_resp)
        summary_cases = set(settings.get("rsi_summary_after_cases") or [])
        if settings.get("rsi_summary_after_case"):
            summary_cases.add(str(settings["rsi_summary_after_case"]))
        if task in summary_cases:
            summary_resp = rpc.rsi_summary(public_trace=trace_rows, case_id=task,
                                           rule_token_limit=int(settings.get("rsi_summary_tokens", 128)))
            record_rsi_summary(config.out_dir, task, summary_resp)
        if settings.get("freeze_after_case") == task:
            rpc.freeze()
        trace_rows.clear()

    class Channel(BaseChannel):
        def set_runtime_identity(self, *, sender_id: str, chat_id: str):
            nonlocal current_task
            mark_budget_case(config, chat_id)
            self.sender, self.chat = sender_id, chat_id
            current_task = chat_id or current_task

        async def connect(self):
            try:
                await executor._connect_mcp()
            except Exception:
                # AppWorld may be unavailable in a local dry run; tools will
                # fail later with a native error instead of being hidden.
                pass

        async def disconnect(self):
            try:
                await executor.close_mcp()
            finally:
                finish_task(current_task)
                if settings.get("rsi_freeze"):
                    rpc.freeze()

        async def reset(self):
            self.flush()
            finish_task(current_task)
            await executor._process_message(
                InboundMessage(channel="i3agent", sender_id=self.sender, chat_id=self.chat, content="/new"),
                session_key="i3agent:" + self.sender,
            )
            rpc.initialize(
                session_id=self.chat,
                context={
                    "benchmark": "pi",
                    "workspace": str(workspace),
                    "user_can_correct": True,
                },
                capabilities=["ask", "respond", "tool"],
                tools=executor.tools.get_definitions(),
            )
            while not executor.bus.outbound.empty():
                executor.bus.outbound.get_nowait()

        async def send(self, message: str):
            result = await executor._process_message(
                InboundMessage(channel="i3agent", sender_id=self.sender, chat_id=self.chat, content=message),
                session_key="i3agent:" + self.sender,
            )
            reply = source_reply(executor.bus, result.content if result else None, "i3agent", self.chat)
            await self._recv(reply)

    hook = JsonStorageHook(config.out_dir / "native_traces", filename_pattern="turn_{timestamp}_{session_key}.json")
    executor = AgentLoop(
        MessageBus(),
        MethodProvider(),
        workspace,
        model=actor_config["model"],
        max_iterations=settings.get("tool_iterations", 20),
        max_tokens=actor_config.get("max_tokens", 4096),
        restrict_to_workspace=True,
        brave_api_key=os.environ.get("BRAVE_SEARCH_API_KEY"),
        hooks=[hook],
        mcp_servers=settings.get("mcp_servers", {}),
    )
    rpc.initialize(
        session_id=config.cases[0] if config.cases else "pi",
        context={"benchmark": "pi", "workspace": str(workspace), "user_can_correct": True},
        capabilities=["ask", "respond", "tool"],
        tools=executor.tools.get_definitions(),
    )
    user = UserAgent(
        user_root=str(root / "data" / config.user),
        repository=UserDataRepository(str(root / "data"), root),
        llm_client=_native_client(user_config, root, "user"),
        task_ids=config.cases or None,
        model_id=actor_config["model"],
        output_root=str(config.out_dir / "native_outputs"),
        workspace_dir=workspace,
        history_config_path=root / "config/bench/evaluation/trace_history.yaml",
        intent_parse_retries=2,
    )
    async def _run():
        channel = Channel({})
        async with channel:
            return await BenchmarkRunner(
                channel,
                user,
                max_turns=settings.get("max_turns", 30),
                turn_timeout=settings.get("turn_timeout", 600),
            ).run()

    result = asyncio.run(_run())
    write_json(config.out_dir / "native_run.json", dataclasses.asdict(result))
    write_trace(config.out_dir, config.user, current_task, trace_rows)
    if any(task.status in {"ERROR", "TIMEOUT"} for task in result.tasks):
        raise RuntimeError("native Pi task failed")
    return _evaluate(config, root, actor_config, judge_config)


class _NoopTracker:
    def __init__(self, events: list[dict[str, Any]]):
        self.events = events


def run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    write_status(config.out_dir, stage="worker", status="running")
    if config.method == "native":
        result = _run_native(config, rpc)
    else:
        result = _run_method(config, rpc)
    write_status(config.out_dir, stage="worker", status="completed")
    return {"status": "completed", "scores": result}


if __name__ == "__main__":
    raise SystemExit(run_worker("pi", run))
