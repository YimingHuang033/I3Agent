"""LifeSim worker: AssistantBridge over the native ConversationSimulator.

The bridge replaces only ``AssistantAgent.respond``. It keeps the native user
simulator, two-round setting, preference summary and eval/metric pipeline.
Every turn must return ``(intent, reply)`` so native IR/IC remains valid.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from methods.core import Model, dump, digest
from methods.rpc import RpcClient

from .base import (
    WorkerConfig,
    observation,
    run_worker,
    write_json,
    write_status,
    write_trace,
)


def load_native(root: Path) -> Path:
    sys.path.insert(0, str(root / "src"))
    return root


class AssistantBridge:
    """Replace only the assistant; hidden event/profile values never cross RPC."""

    def __init__(self, rpc: RpcClient, model: Model, dimensions: list[dict], out_dir: Path, user: str):
        self.rpc = rpc
        self.model = model
        self.dimensions = dimensions
        self.out_dir = out_dir
        self.user = user
        self.index = 0
        self.case_id = "event"
        self.messages: list[dict[str, str]] = []
        self.profile_dimensions: list[str] = []
        self.trace: list[dict[str, Any]] = []
        self.questions = 0

    def _build_user_profile(self, profile: Any) -> None:
        # The native preference prediction task discloses dimension names, not values.
        self.profile_dimensions = list(getattr(profile, "preferences_value", {}) or {})

    def start_event(self, event: dict[str, Any], case_id: str) -> None:
        self.index += 1
        self.case_id = case_id
        self.messages = []
        self.trace = []
        self.rpc.initialize(
            session_id=case_id,
            context={
                "benchmark": "lifesim",
                "dialogue_scene": event.get("dialogue_scene"),
                "user_can_correct": True,
                "visible_history_note": "Only current-event dialogue and public scene.",
            },
            capabilities=["ask", "respond"],
            tools=[],
        )

    def _build_system_prompt(self, event: dict[str, Any]) -> None:
        # The simulator calls this after it generates the public scene.
        self.start_event(event, self.case_id)

    def _public_history(self, user_input: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for index, message in enumerate(self.messages):
            rows.append({"id": f"e{index + 1:04d}", "role": message["role"], "content": message["content"]})
        rows.append({"id": f"e{len(rows) + 1:04d}", "role": "user", "content": user_input})
        return rows

    def respond(self, input: str, event: dict[str, Any], **kwargs: Any):
        history = self._public_history(input)
        obs = observation(
            tracker=_Tracker(history),
            native_ids={
                "user_id": self.user,
                "case_id": self.case_id,
                "turn_id": str(len(history)),
            },
            context={
                "benchmark": "lifesim",
                "dialogue_scene": event.get("dialogue_scene"),
                "user_can_correct": True,
            },
            tools=[],
            capabilities=["ask", "respond"],
        )
        response = self.rpc.act(obs)
        action = response["action"]
        if action["type"] == "tool":
            raise RuntimeError("LifeSim does not expose tools")
        intent = str((action.get("diagnostics") or {}).get("intent") or "")
        reply = str(action.get("text") or "")
        self.messages.append({"role": "user", "content": input})
        self.messages.append({"role": "assistant", "content": reply})
        self.trace.append(
            {
                "event_id": f"a{len(self.trace) + 1:04d}",
                "type": "action",
                "role": "assistant",
                "payload": action,
                "native_ref": f"lifesim/{self.user}/{self.case_id}",
            }
        )
        if action["type"] == "ask":
            self.questions += 1
        return intent, reply

    def summarize(self, event: dict[str, Any], dimensions: list[str], **kwargs: Any) -> list[dict[str, Any]]:
        from agents.prompts import ASSISTANT_PROFILE_SUMMARY_PROMPT
        from utils.utils import format_preferences, parse_json_dict_response

        by_name = {item["dimension"]: item for item in self.dimensions}
        description = ""
        for index, dimension in enumerate(dimensions):
            template = by_name[dimension]["template"]
            description += (
                f'Dimension {index + 1}: {dimension}\n'
                f'Value "high" means "{template["high"]}" '
                f'Value "middle" means "{template["middle"]}" '
                f'Value "low" means "{template["low"]}"\n'
            )
        prompt = ASSISTANT_PROFILE_SUMMARY_PROMPT.format(
            profile="",
            dialogue_scene=event["dialogue_scene"],
            conversation_context="\n".join(f"{message['role']}: {message['content']}" for message in self.messages),
            dimensions=description,
        )
        result = parse_json_dict_response(self.model.chat([{"role": "user", "content": prompt}]), [])
        return format_preferences(result, {dimension: None for dimension in dimensions})

    def reinit(self) -> None:
        self.messages = []

    def save(self, path: str | Path) -> None:
        dump(path, {"messages": self.messages, "trace": self.trace, "questions": self.questions})


class _Tracker:
    def __init__(self, events: list[dict[str, Any]]):
        self.events = events


class LifeSimModel(Model):
    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        # Native USER_MEMORY_PROMPT declares strings, and its parser calls lower().
        if self.role == "user" and '"need_store"' in str(messages[-1].get("content", "")):
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "user_memory",
                    "schema": {
                        "type": "object",
                        "properties": {
                            "need_store": {"type": "string", "enum": ["true", "false"]},
                            "query": {"type": "string"},
                            "response": {"type": "string"},
                        },
                        "required": ["need_store", "query", "response"],
                        "additionalProperties": False,
                    },
                },
            }
        return super().chat(messages, **kwargs)


def _model(config: dict[str, Any], role: str) -> Model:
    return LifeSimModel(config, None, role=role)


def _run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    import os
    threads = int(config.settings.get("embedding_cpu_threads", 1))
    if threads < 1:
        raise ValueError("embedding_cpu_threads must be positive")
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "RAYON_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[key] = str(threads)
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    root = load_native(config.native_root)
    from agents.assistant_agent import AssistantAgent
    from agents.user_agent import UserAgent
    from engine.event_engine import OfflineLifeEventEngine
    from profiles.profile_generator import UserProfileGenerator
    from simulation.conversation_simulator import ConversationSimulator

    settings = config.settings
    setting = settings.get("setting", "single_session")
    rows = [json.loads(line) for line in (root / "data" / setting / "events.jsonl").read_text().splitlines()]
    sequence_id = settings.get("sequence_id") or (config.cases[0] if config.cases else None)
    row = next((item for item in rows if item["id"] == sequence_id), None)
    if row is None:
        return {"status": "failed", "reason": f"unknown LifeSim sequence_id {sequence_id!r}"}
    n_events = int(settings.get("events", 1))
    if not 1 <= n_events <= len(row["events"]):
        raise ValueError(
            f"requested {n_events} events but original sequence has {len(row['events'])}; "
            "no synthetic extension is permitted"
        )
    user = config.user or str(row.get("user_id"))
    dump(
        config.out_dir / "selection.json",
        {
            "sequence_id": row["id"],
            "setting": setting,
            "event_count": n_events,
            "sequence_sha256": digest(row),
            "rounds": settings.get("rounds", 2),
        },
    )

    dimensions = json.loads((root / "data/language_templates.json").read_text())
    user_model = _model(settings["user"], "user")
    actor_model = _model(settings["actor"], "actor")
    embedding_path = Path(settings.get("embedding_path") or root / "vendor/models/Qwen3-Embedding-0.6B")
    retrieval = {
        "model_name": str(embedding_path),
        "max_length": 512,
        "embedding_dim": 1024,
        "persist_directory": str(config.out_dir / "chroma"),
        "device": "cpu",
        "logger_silent": True,
        "collection_name": "i3agent_user",
    }
    native_user = UserAgent(user_model, retrieval, alpha=0.5, logger_silent=True)
    if config.method == "native":
        assistant = AssistantAgent(
            actor_model,
            dimensions,
            logger_silent=True,
            retriever_config={**retrieval, "collection_name": "i3agent_assistant"},
        )
    else:
        assistant = AssistantBridge(rpc, actor_model, dimensions, config.out_dir, user)

    simulator = ConversationSimulator(
        UserProfileGenerator(str(root / "data" / setting / "users.jsonl"), random_state=1),
        OfflineLifeEventEngine(str(root / "data" / setting / "events.jsonl")),
        native_user,
        assistant,
        logger_silent=True,
    )
    simulator.init_env(row["id"])
    for index in range(n_events):
        case_id = f"{row['id']}#{index + 1}"
        if isinstance(assistant, AssistantBridge):
            assistant.case_id = case_id
        episode, _ = simulator.run_episode(
            event_index=index + 1,
            n_rounds=int(settings.get("rounds", 2)),
            user_config={"use_emotion_chain": True, "use_dynamic_memory": True},
            assistant_config={
                "use_profile_memory": bool(settings.get("use_profile_memory", True)),
                "use_key_info_memory": bool(settings.get("use_key_info_memory", False)),
            },
        )
        dump(
            config.out_dir / "native" / "lifesim" / "run" / "logs_0" / "sim_log.json",
            {
                "event_sequence_info": simulator.life_event_engine.get_current_sequence_info(),
                "dialogue_log": simulator.dialogue_log,
            },
        )
        if isinstance(assistant, AssistantBridge):
            write_trace(config.out_dir, user, case_id, assistant.trace)
            rpc.finish(
                public_trace=assistant.trace,
                case_id=case_id,
                calibration=case_id in set(settings.get("calibration_cases", [])),
            )
            if settings.get("freeze_after_case") == case_id:
                rpc.freeze()
        simulator.reset()
    assistant.save(config.out_dir / "agent_state.json")
    if isinstance(assistant, AssistantBridge) and settings.get("rsi_freeze"):
        rpc.freeze()
    return _evaluate(config, root, settings, user, assistant)


def _evaluate(
    config: WorkerConfig,
    root: Path,
    settings: dict[str, Any],
    user: str,
    assistant: Any,
) -> dict[str, Any]:
    sys.path.insert(0, str(root / "src/evaluation"))
    import eval as native_eval
    import metric as native_metric

    before = native_eval.get_eval_dataset("run", str(config.out_dir / "native" / "lifesim"))
    native_input_sha256 = digest(before)
    conversation = before[2]
    if len(conversation) != int(settings.get("events", 1)):
        raise RuntimeError("LifeSim evaluator did not receive the selected episodes")
    judge = _model(settings["judge"], "judge")
    eval_dir = config.out_dir / "eval_outputs" / "judge" / "run"
    eval_dir.mkdir(parents=True, exist_ok=True)
    for name, (function, filename) in native_eval.METRIC_RUNNERS.items():
        path = eval_dir / filename
        if path.exists():
            continue
        results = function(conversation, lambda: judge, max_workers=1)
        if any(not result.get("output") for result in results):
            raise RuntimeError(f"native judge failed: {name}")
        native_eval.write_jsonl_data(results, str(path))
    scores: dict[str, Any] = {}
    for function in [
        native_metric.compute_ir_ic,
        native_metric.compute_nat,
        native_metric.compute_coh,
        native_metric.compute_pa,
        native_metric.compute_ea,
        native_metric.compute_rr,
    ]:
        scores.update(function(str(config.out_dir / "eval_outputs"), "run", ["judge"]))
    dump(config.out_dir / "scores.json", scores)
    dump(
        config.out_dir / "eval_input.json",
        {
            "native_input_sha256": native_input_sha256,
            "native_input_hash_scope": "pre_judge",
            "evaluated_events": len(conversation),
            "scores": scores,
        },
    )
    return {"status": "completed", "scores": scores}


def run(config: WorkerConfig, rpc: RpcClient) -> dict[str, Any]:
    write_status(config.out_dir, stage="worker", status="running")
    result = _run(config, rpc)
    write_status(config.out_dir, stage="worker", status=str(result.get("status", "completed")))
    return result


if __name__ == "__main__":
    raise SystemExit(run_worker("lifesim", run))
