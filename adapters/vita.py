"""VitaBench 2.0 worker: Assistant subclass over PersonalizationAgent.

The patch replaces only ``PersonalizationAgent.generate_next_message``. The
native memory backend, subtask order, tool format, reset and evaluator remain.
A separate collector records actual public messages for RSI; it never mixes in
the dataset's preset ``interactions``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from methods.artifacts import attempt_logs
from methods.rpc import RpcClient

from .base import (
    WorkerConfig,
    observation,
    run_worker,
    write_json,
    write_status,
    write_trace,
)

TRACE: dict[str, list[dict[str, Any]]] = {}


def _case_id(agent: Any) -> str:
    return str(
        getattr(agent, "_i3agent_case_id", None)
        or getattr(agent, "_current_instruction", "")
        or "subtask"
    )[:80]


def _history(state: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for message in list(state.system_messages) + list(state.messages):
        role = str(getattr(message, "role", "user"))
        content = getattr(message, "content", None)
        tool_calls = getattr(message, "tool_calls", None)
        if content is None and tool_calls:
            content = json.dumps(
                [
                    {"name": call.name, "arguments": call.arguments}
                    for call in tool_calls
                ],
                ensure_ascii=False,
            )
        rows.append(
            {
                "id": f"e{len(rows) + 1:04d}",
                "role": role,
                "content": str(content or ""),
            }
        )
    return rows


def _tools(agent: Any) -> list[dict[str, Any]]:
    return [tool.openai_schema for tool in (agent.tools or [])]


def _guard_native_stop(action: dict[str, Any], state: Any) -> dict[str, Any]:
    """Smoke-only: emit Vita's native stop token after a final substantive reply.

    The local 0.8B policy often writes a complete recommendation but omits the
    native ``###STOP###`` marker, so the orchestrator continues to max_steps
    and the evaluator treats the run as premature. This guard is enabled only
    by the local-smoke2 experiment; production configs are unchanged.
    """
    if action.get("type") != "respond":
        return action
    text = str(action.get("text") or "")
    if "###STOP###" in text:
        return action
    if not any(str(getattr(message, "role", "")) == "tool" for message in state.messages):
        return action
    if len(text.strip()) < 40 or "?" in text or "？" in text:
        return action
    guarded = dict(action)
    guarded["text"] = text.rstrip() + "\n###STOP###"
    return guarded


def install_patch(config: WorkerConfig, rpc: RpcClient, root: Path) -> None:
    from vita.agent.personalization_agent import PersonalizationAgent
    from vita.data_model.message import AssistantMessage, MultiToolMessage, ToolCall

    original = PersonalizationAgent.generate_next_message

    def patched(self, message, state):
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        if not getattr(self, "_i3agent_initialized", False):
            self._i3agent_initialized = True
            self._i3agent_case_index = 0
            self._i3agent_case_id = f"{(getattr(self, 'user_profile', {}) or {}).get('user_id', config.user)}_sub00"
            rpc.initialize(
                session_id=self._i3agent_case_id,
                context={
                    "benchmark": "vita",
                    "user_id": getattr(self, "user_profile", {}).get("user_id", config.user),
                    "time": getattr(self, "time", None),
                    "user_can_correct": True,
                },
                capabilities=["ask", "respond", "tool"],
                tools=_tools(self),
            )
        history = _history(state)
        obs = observation(
            tracker=_Tracker(history),
            native_ids={
                "user_id": str((getattr(self, "user_profile", {}) or {}).get("user_id", config.user)),
                "case_id": _case_id(self),
                "turn_id": str(len(history)),
            },
            context={
                "benchmark": "vita",
                "user_profile": getattr(self, "user_profile", {}),
                "time": getattr(self, "time", None),
                "user_can_correct": True,
            },
            tools=_tools(self),
            capabilities=["ask", "respond", "tool"],
        )
        response = rpc.act(obs)
        action = response["action"]
        if config.settings.get("native_stop_guard"):
            action = _guard_native_stop(action, state)
        case_id = _case_id(self)
        TRACE.setdefault(case_id, []).append(
            {
                "event_id": f"a{len(TRACE[case_id]) + 1:04d}",
                "type": "action",
                "role": "assistant",
                "payload": action,
                "native_ref": f"vita/{config.user}/{case_id}",
            }
        )
        if action["type"] == "tool":
            assistant = AssistantMessage(
                role="assistant",
                content=None,
                tool_calls=[
                    ToolCall(
                        id=f"call_{len(TRACE[case_id]):06d}",
                        name=action["name"],
                        arguments=action["arguments"],
                    )
                ],
            )
        elif action["type"] in {"ask", "respond"}:
            assistant = AssistantMessage(role="assistant", content=action.get("text") or "")
        else:
            raise RuntimeError(f"Vita does not support action type {action['type']!r}")
        state.messages.append(assistant)
        return assistant, state

    PersonalizationAgent.generate_next_message = patched

    original_set_instruction = PersonalizationAgent.set_current_instruction

    def set_current_instruction(self, instruction):
        previous = getattr(self, "_i3agent_case_id", None)
        if previous and TRACE.get(previous):
            write_trace(config.out_dir, config.user or "user", previous, TRACE[previous])
            rpc.finish(
                public_trace=TRACE[previous],
                case_id=previous,
                calibration=previous in set(config.settings.get("calibration_cases", [])),
            )
            if config.settings.get("freeze_after_case") == previous:
                rpc.freeze()
            TRACE.pop(previous, None)
        self._i3agent_case_index = int(getattr(self, "_i3agent_case_index", 0)) + 1
        user_id = (getattr(self, "user_profile", {}) or {}).get("user_id", config.user)
        self._i3agent_case_id = f"{user_id}_sub{self._i3agent_case_index:02d}"
        self._i3agent_initialized = True
        rpc.initialize(
            session_id=self._i3agent_case_id,
            context={
                "benchmark": "vita",
                "user_id": user_id,
                "time": getattr(self, "time", None),
                "user_can_correct": True,
            },
            capabilities=["ask", "respond", "tool"],
            tools=_tools(self),
        )
        return original_set_instruction(self, instruction)

    PersonalizationAgent.set_current_instruction = set_current_instruction


class _Tracker:
    def __init__(self, events: list[dict[str, Any]]):
        self.events = events


def _run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    root = config.native_root
    sys.path.insert(0, str(root / "src"))
    os.chdir(root)
    settings = config.settings
    if settings.get("actor_calls_per_case") is not None:
        # Vita calls this hook once per subtask, before reading/updating memory.
        from vita.memory.base import BaseMemory
        marker = config.out_dir / "active_case.txt"

        def set_location(memory, user, case):
            temp = marker.with_suffix(".tmp")
            temp.write_text(str(case), encoding="utf-8")
            temp.replace(marker)

        BaseMemory.set_current_location = set_location
    # The native SDK resolves every role through this official configuration hook.
    import yaml
    model_path = config.out_dir / "vita-models.yaml"
    # Native memory rewrites can approach the 65536-token loaded context. Leave
    # room for completion by capping local actor/user generation; judge stays remote.
    local_cap = int(settings.get("native_local_max_tokens", 4096))
    models = [
        {"name": settings[role]["model"], "base_url": settings[role]["base_url"],
         "api_key": "LOCAL_GATEWAY",
         "max_tokens": min(int(settings[role]["max_tokens"]), local_cap) if role in {"actor", "user"} else int(settings[role]["max_tokens"])}
        for role in ("actor", "user", "judge")
    ]
    model_path.write_text(yaml.safe_dump({"models": models}), encoding="utf-8")
    os.environ["VITA_MODEL_CONFIG_PATH"] = str(model_path)
    if config.method != "native":
        install_patch(config, rpc, root)

    save_name = settings.get("save_to") or f"i3agent/{settings['run_id']}/{config.method}/{config.out_dir.name}.json"
    argv = [
        "vita",
        "run",
        "--domain",
        settings.get("domain", "personalization"),
        "--task-ids",
        *[str(case) for case in config.cases],
        "--memory-type",
        settings.get("memory_type", "rewrite"),
        "--evaluation-type",
        settings.get("evaluation_type", "trajectory"),
        "--agent-llm",
        settings.get("agent_llm", settings["actor"]["model"]),
        "--user-llm",
        settings.get("user_llm", settings["user"]["model"]),
        "--evaluator-llm",
        settings.get("evaluator_llm", settings["judge"]["model"]),
        "--max-steps",
        str(settings.get("max_steps", 50)),
        "--max-concurrency",
        str(settings.get("max_concurrency", 1)),
        "--save-to",
        save_name,
    ]
    if settings.get("native_seed") is not None:
        argv.extend(["--seed", str(settings["native_seed"])])
    if settings.get("log_level"):
        argv.extend(["--log-level", str(settings["log_level"])])
    from vita.cli import main as vita_main
    # Smoke-only selection: keep each original subtask unchanged and let the
    # native runner/user/tools/evaluator operate on the selected task normally.
    import importlib
    from methods.core import digest
    native_run = importlib.import_module("vita.run")
    original_get_tasks = native_run.get_tasks
    selected_ids = settings.get("smoke_subtask_ids")
    if selected_ids is not None:
        if not isinstance(selected_ids, list) or not selected_ids or len(set(selected_ids)) != len(selected_ids):
            raise ValueError("smoke_subtask_ids must be a nonempty unique list")
        source_tasks = json.loads((root / "data/vita/domains/personalization/tasks.json").read_text(encoding="utf-8"))
        raw_selected = [sub for task in source_tasks if task["id"] in config.cases
                        for sub in task["subtasks"] if sub["subtask_id"] in selected_ids]
        if {sub["subtask_id"] for sub in raw_selected} != set(selected_ids):
            raise ValueError("unknown smoke subtask IDs in selected users")
        write_json(config.out_dir / "selection.json", {
            "scope": settings.get("selection_scope", "single_subtask_smoke"), "subtask_ids": selected_ids,
            "source_tasks_sha256": digest(source_tasks), "selected_subtasks_sha256": digest(raw_selected),
        })
        compound = settings.get("compound")
        if compound:
            from .vita_scope import install
            pair_user = next(task for task in source_tasks if task["id"] == config.user)
            second = next(sub for sub in pair_user["subtasks"] if sub["subtask_id"] == compound["next"])
            first = raw_selected[-1]
            locations = [row["address"].strip() for row in first["environment"]["location"]]
            profile = first["user_scenario"]["user_profile"]
            field = "工作地址" if compound["default"] == "单位" else "常住住址"
            default = profile[field].strip()
            if default not in locations:
                # Some native profiles omit a city qualifier; use the original target rubric.
                candidates = [a for a in locations if any(a in rule for rule in first["rubric"])]
                if len(candidates) != 1:
                    raise ValueError("cannot resolve default delivery address from native case")
                default = candidates[0]
            other_field = "常住住址" if field == "工作地址" else "工作地址"
            other = profile[other_field].strip()
            location_pool = {r["address"].strip(): r for sub in raw_selected
                             for r in sub["environment"].get("location", [])}
            pair_locations = [location_pool[default], location_pool[other]]
            variant = compound["variant"]
            install({**compound, "addresses": [
                default if variant == "keep" else other,
                other if variant == "persistent" else default]}, config.out_dir)
        def smoke_get_tasks(*args, **kwargs):
            tasks = original_get_tasks(*args, **kwargs)
            selected = []
            for task in tasks:
                subtasks = [sub for sub in task.subtasks if sub.subtask_id in selected_ids]
                if not subtasks:
                    raise ValueError(f"no selected smoke subtask for {task.id}")
                if compound:
                    target = subtasks[-1].model_copy(deep=True)
                    # Same fixed catalog for all three branches; retain both tasks' products.
                    target.environment["location"] = pair_locations
                    stores = target.environment["stores"]
                    for key, value in second["environment"]["stores"].items():
                        if key in stores and stores[key] != value:
                            raise ValueError("incompatible adjacent delivery catalogs")
                        stores[key] = value
                    subtasks[-1] = target
                change = settings.get("history_condition")
                if change:
                    target = subtasks[-1].model_copy(deep=True)
                    target.interactions.append({
                        "date": str(raw_selected[-1]["current_time"])[:10],
                        "behavior": [],
                        "dialogue": [{"role": "user", "content": change}],
                    })
                    subtasks[-1] = target
                selected.append(task.model_copy(deep=True, update={"subtasks": subtasks}))
            return selected
        native_run.get_tasks = smoke_get_tasks

    old_argv = sys.argv
    sys.argv = argv
    try:
        vita_main()
    except SystemExit as error:
        if error.code not in (0, None):
            raise
    finally:
        sys.argv = old_argv
        native_run.get_tasks = original_get_tasks

    native_file = root / "data" / "simulations" / save_name
    if not native_file.exists():
        return {"status": "failed", "reason": f"native Vita simulation not found at {native_file}"}
    native_out = config.out_dir / "native"
    native_out.mkdir(parents=True, exist_ok=True)
    target = native_out / Path(save_name).name
    target.write_bytes(native_file.read_bytes())
    result = json.loads(target.read_text(encoding="utf-8"))
    worker_log = attempt_logs(config.out_dir) / "worker.log"
    if worker_log.exists() and "Failed to parse LLM response" in worker_log.read_text(encoding="utf-8"):
        raise RuntimeError("Vita evaluator could not parse a judge response; scores are incomplete")
    runs = result.get("simulations", [])
    if {run["task_id"] for run in runs} != set(config.cases):
        raise RuntimeError("Vita output is missing selected user simulations")
    for simulation in runs:
        info = (simulation.get("reward_info") or {}).get("info") or {}
        expected = info.get("num_subtasks")
        if not expected or info.get("num_evaluated") != expected:
            raise RuntimeError(
                f"Vita evaluated {info.get('num_evaluated', 0)} of {expected} subtasks"
            )
    if config.method != "native":
        for case_id, trace in TRACE.items():
            write_trace(config.out_dir, config.user, case_id, trace)
            rpc.finish(public_trace=trace, case_id=case_id,
                       calibration=case_id in set(settings.get("calibration_cases", [])))
        rpc.freeze()
    write_json(config.out_dir / "scores.json", result)
    return {"status": "completed", "native": str(target), "scores": result}


def run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    write_status(config.out_dir, stage="worker", status="running")
    result = _run(config, rpc)
    write_status(config.out_dir, stage="worker", status=str(result.get("status", "completed")))
    return result


if __name__ == "__main__":
    raise SystemExit(run_worker("vita", run))
