"""MemPABench provider hook.

The native ``AgentLoop`` still owns the IX contract, checkpoints, world tools
and probe branches. The hook only replaces the model call with a controller
``act`` and stores the controller checkpoint in the native session metadata so
probe clones restore the same ``z``/``theta``.

Probe runs must use ``--probe-concurrency 1`` in the first version: the
controller is a single stateful object. The native branch copy is what keeps
the mainline intact.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from typing import Any

from methods.rpc import RpcClient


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


def install(config: dict[str, Any], rpc: RpcClient, *, out_dir: str) -> None:
    from pa.agent.loop import AgentLoop
    from pa.providers.base import LLMProvider, LLMResponse, ToolCallRequest

    original = AgentLoop._run_agent_loop
    calibration_cases = set(config.get("agent", {}).get("calibration_cases", []))

    async def wrapped(self, initial_messages, *args, **kwargs):
        session_key = kwargs.get("session_key") or kwargs.get("script_session_id") or "session"
        session = self.sessions.get(session_key)
        checkpoint = None
        if session is not None:
            checkpoint = (session.metadata or {}).get("i3agent")
        if checkpoint is not None:
            try:
                rpc.restore(checkpoint)
            except Exception:
                rpc.initialize(
                    session_id=session_key,
                    context={"benchmark": "mempa", "session_key": session_key, "user_can_correct": True},
                    capabilities=["ask", "respond", "tool"],
                    tools=[],
                )
        else:
            rpc.initialize(
                session_id=session_key,
                context={"benchmark": "mempa", "session_key": session_key, "user_can_correct": True},
                capabilities=["ask", "respond", "tool"],
                tools=[],
            )

        trace_rows: list[dict[str, Any]] = []

        class Provider(LLMProvider):
            def get_default_model(self):
                return config["actor"]["model"]

            async def chat(self, messages, tools=None, **kw):
                offered = tools or []
                caps = ["ask", "respond", "tool"]
                pin = kw.get("tool_choice")
                if isinstance(pin, dict):
                    target = (pin.get("function") or {}).get("name")
                    offered = [t for t in offered if t.get("function", {}).get("name") == target]
                    if pin.get("type") != "function" or not target or len(offered) != 1:
                        raise ValueError("MemPA pinned tool is unavailable or ambiguous")
                    caps = ["tool"]
                observation = {
                    "native_ids": {
                        "user_id": config.get("persona_id", "user_a"),
                        "case_id": session_key,
                        "turn_id": str(len(trace_rows)),
                    },
                    "context": {
                        "benchmark": "mempa",
                        "session_key": session_key,
                        "native_messages": messages,
                        "user_can_correct": True,
                        "required_tool_choice": kw.get("tool_choice"),
                    },
                    "history": _history(messages),
                    "tools": offered,
                    "capabilities": caps,
                }
                response = await asyncio.to_thread(rpc.act, observation)
                action = response["action"]
                trace_rows.append(
                    {
                        "event_id": f"a{len(trace_rows) + 1:04d}",
                        "type": "action",
                        "role": "assistant",
                        "payload": action,
                        "native_ref": f"mempa/{config.get('persona_id')}/{session_key}",
                    }
                )
                if action["type"] == "tool":
                    return LLMResponse(
                        content=None,
                        tool_calls=[
                            ToolCallRequest(
                                id="call_" + uuid.uuid4().hex[:12],
                                name=action["name"],
                                arguments=action["arguments"],
                            )
                        ],
                    )
                return LLMResponse(content=action.get("text") or "")

        previous = self.runner.provider
        self.runner.provider = Provider()
        try:
            result = await original(self, initial_messages, *args, **kwargs)
            if session is not None:
                snapshot = await asyncio.to_thread(rpc.checkpoint)
                session.metadata = dict(session.metadata or {})
                session.metadata["i3agent"] = copy.deepcopy(snapshot)
                self.sessions.save(session)
            # First version: a MemPA "case" is a session, not a single
            # _run_agent_loop turn. Disable RSI updates here by default rather
            # than updating once per turn. A session-boundary hook (or a
            # controller-side accumulator) is required for E5/E6.
            if config.get("agent", {}).get("rsi_enabled"):
                calibration = bool(calibration_cases) and session_key in calibration_cases
                await asyncio.to_thread(
                    rpc.finish,
                    public_trace=trace_rows,
                    case_id=session_key,
                    calibration=calibration,
                )
            return result
        finally:
            self.runner.provider = previous

    AgentLoop._run_agent_loop = wrapped
