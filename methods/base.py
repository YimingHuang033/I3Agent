"""Core Python contracts for Observation, Action, ModelClient, and Method."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

ActionType = Literal["ask", "respond", "tool", "wait"]
VALID_ACTION_TYPES: frozenset[str] = frozenset({"ask", "respond", "tool", "wait"})


class HistoryEvent(TypedDict):
    id: str
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    action: NotRequired[dict[str, Any]]
    tool_call_id: NotRequired[str]
    tool_result: NotRequired[str]


class Observation(TypedDict):
    native_ids: dict[str, str]
    context: dict[str, Any]
    history: list[HistoryEvent]
    tools: list[dict[str, Any]]
    capabilities: list[ActionType]
    control: NotRequired[dict[str, Any]]


class Action(TypedDict):
    type: ActionType
    text: NotRequired[str]
    name: NotRequired[str]
    arguments: NotRequired[dict[str, Any]]
    diagnostics: NotRequired[dict[str, Any]]


def canonical_digest(value: Any) -> str:
    """Compute canonical SHA256 digest with sorted keys and compact separators."""
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def atomic_write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    tmp.replace(target)


def validate_action(
    action: dict[str, Any],
    capabilities: list[str],
    tools: list[dict[str, Any]] | None = None,
) -> Action:
    """Strictly validate an Action against offered capabilities and tool schemas."""
    if not isinstance(action, dict):
        raise ValueError("action must be a dict")
    action_type = action.get("type")
    if action_type not in VALID_ACTION_TYPES:
        raise ValueError(f"invalid action type: {action_type!r}")
    if action_type not in capabilities:
        raise ValueError(f"unsupported action type for environment: {action_type!r}")
    if action_type in {"ask", "respond"} and not isinstance(action.get("text"), str):
        raise ValueError(f"action type {action_type!r} requires string 'text'")
    if action_type == "tool":
        name = action.get("name")
        args = action.get("arguments")
        if not isinstance(name, str) or not isinstance(args, dict):
            raise ValueError("tool action requires string 'name' and dict 'arguments'")
        offered = {t.get("function", t).get("name") for t in (tools or [])}
        if offered and name not in offered:
            raise ValueError(f"unoffered tool requested: {name!r}")
    return action  # type: ignore[return-value]


class UsageJournal:
    """Thread-safe append-only JSONL usage logger."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, **fields: Any) -> None:
        entry = {"ts": time.time(), **fields}
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


class ModelClient:
    """Shared OpenAI-compatible HTTP client with hard call/token budget enforcement."""

    def __init__(self, config: dict[str, Any], journal: UsageJournal | None = None, role: str = "actor") -> None:
        self.config = config
        self.journal = journal
        self.role = role
        self.calls = 0
        self.tokens = 0
        self._lock = threading.Lock()

    def request(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        stage: str = "decide",
        **overrides: Any,
    ) -> dict[str, Any]:
        cfg = self.config
        with self._lock:
            if self.calls >= cfg.get("max_calls", 100):
                raise RuntimeError(f"{self.role}: call budget exhausted")
            if self.tokens >= cfg.get("max_tokens_budget", 120000):
                raise RuntimeError(f"{self.role}: token budget exhausted")
            self.calls += 1
            call_id = f"{self.role}_{self.calls:04d}"

        base_url = cfg.get("base_url") or os.environ.get(cfg.get("base_url_env", ""), "")
        model_name = cfg.get("model") or os.environ.get(cfg.get("model_env", ""), "")
        key_env = cfg.get("key_env")
        api_key = os.environ.get(key_env, "") if key_env else cfg.get("local_key", "EMPTY")
        if key_env and not api_key:
            raise RuntimeError(f"missing credential environment variable: {key_env}")
        if not base_url or not model_name:
            raise RuntimeError(f"{self.role}: base_url and model must be configured")

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": copy.deepcopy(messages),
            "temperature": cfg.get("temperature", 0.0),
            "max_tokens": cfg.get("max_tokens", 4096),
        }
        if tools:
            payload["tools"] = tools
        payload.update({k: v for k, v in overrides.items() if v is not None})

        req = urllib.request.Request(
            base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=cfg.get("timeout", 180)) as resp:
                data = json.load(resp)
            usage = data.get("usage", {})
            with self._lock:
                self.tokens += int(usage.get("total_tokens", 0))
            if self.journal:
                self.journal.record(
                    role=self.role,
                    stage=stage,
                    call_id=call_id,
                    input_tokens=usage.get("prompt_tokens", 0),
                    output_tokens=usage.get("completion_tokens", 0),
                    elapsed_sec=round(time.monotonic() - start, 3),
                    retry=0,
                    error=None,
                )
            if data["choices"][0].get("finish_reason") == "length":
                raise RuntimeError(f"{self.role}: truncated response (finish_reason=length)")
            return data
        except Exception as exc:
            if self.journal:
                self.journal.record(
                    role=self.role,
                    stage=stage,
                    call_id=call_id,
                    elapsed_sec=round(time.monotonic() - start, 3),
                    error=type(exc).__name__,
                )
            raise

    def json_call(self, instruction: str, value: Any, stage: str = "decide") -> dict[str, Any]:
        resp = self.request(
            [
                {"role": "system", "content": instruction + "\nReturn one valid JSON object only."},
                {"role": "user", "content": json.dumps(value, ensure_ascii=False)},
            ],
            stage=stage,
            response_format={"type": "json_object"},
        )
        content = resp["choices"][0]["message"].get("content") or "{}"
        return json.loads(content)


class Method(ABC):
    """Base interface shared by all 4 baselines and ours."""

    method_id: str = "base"

    def __init__(self, model: ModelClient | None = None, config: dict[str, Any] | None = None) -> None:
        self.model = model
        self.config = config or {}
        self.state: dict[str, Any] = {}
        self.history: list[HistoryEvent] = []
        self.questions: int = 0
        self.theta_hash: str | None = None

    def begin(
        self,
        session_id: str,
        context: dict[str, Any],
        capabilities: list[ActionType],
        tools: list[dict[str, Any]] | None = None,
        theta_hash: str | None = None,
    ) -> None:
        self.state["session_id"] = session_id
        self.state["questions_this_session"] = 0
        self.theta_hash = theta_hash

    @abstractmethod
    def decide(self, observation: Observation) -> Action:
        """Produce one legal Action from public Observation only."""

    def act(self, observation: Observation) -> Action:
        action = self.decide(observation)
        validated = validate_action(action, observation["capabilities"], observation.get("tools"))
        if validated["type"] == "ask":
            self.questions += 1
            self.state["questions_this_session"] = self.state.get("questions_this_session", 0) + 1
        return validated

    def checkpoint(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "history": self.history,
                "state": self.state,
                "questions": self.questions,
                "theta_hash": self.theta_hash,
            }
        )

    def restore(self, snapshot: dict[str, Any]) -> None:
        snap = copy.deepcopy(snapshot)
        self.history = snap.get("history", [])
        self.state = snap.get("state", {})
        self.questions = int(snap.get("questions", 0))
        self.theta_hash = snap.get("theta_hash")

    def discard(self) -> None:
        """No-op hook invoked after probe branch teardown."""

    def end(self) -> dict[str, Any]:
        return self.checkpoint()
