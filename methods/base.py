"""Shared Python-level contract for I3Agent methods and workers.

Everything here is public: an Observation may contain only what the native
benchmark already exposes to the assistant. Hidden intents, rubrics, judge
labels, simulator state and future tasks must never cross this boundary.
"""

from __future__ import annotations

import copy
import json
from abc import ABC, abstractmethod
from typing import Any, Literal, NotRequired, TypedDict

ActionType = Literal["ask", "respond", "tool", "wait"]


class HistoryEvent(TypedDict):
    """One public event in H_t.

    ``id`` is stable and is the only thing methods may cite as evidence.
    ``action`` is present on assistant events that selected a native action.
    """

    id: str
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    action: NotRequired[dict[str, Any]]
    tool_call_id: NotRequired[str]
    tool_result: NotRequired[str]


class Observation(TypedDict):
    """The only payload a worker may send to the controller."""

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


class ContractError(RuntimeError):
    """The controller or a method violated the public action contract."""


class BlockedError(RuntimeError):
    """A required upstream/runtime dependency is missing.

    This is intentionally not a generic failure: the experiment should register
    the cell as ``blocked`` rather than silently falling back to native behavior.
    """


class Method(ABC):
    """Base class for one decision policy.

    Implementations keep their own ``state`` (``z``) and may keep ``theta``.
    The worker sends the full public history on every ``act``; methods must not
    assume the worker appended anything on their behalf.
    """

    method_id: str = "base"
    requires_intent: bool = False

    def __init__(self, model: Any, config: dict[str, Any] | None = None, journal: Any = None):
        self.model = model
        self.config = config or {}
        self.journal = journal
        self.session_id: str | None = None
        self.context: dict[str, Any] = {}
        self.capabilities: list[ActionType] = ["ask", "respond"]
        self.tools: list[dict[str, Any]] = []
        self.theta: dict[str, Any] = {}
        self.state: dict[str, Any] = {}
        self.history: list[HistoryEvent] = []
        self.questions = 0

    # -- lifecycle ---------------------------------------------------------
    def begin(
        self,
        session_id: str,
        context: dict[str, Any],
        capabilities: list[ActionType],
        tools: list[dict[str, Any]] | None = None,
        theta: dict[str, Any] | None = None,
    ) -> None:
        """Start a new native task/session without discarding ``state``.

        ``state`` intentionally survives across cases for the same user. Call
        :meth:`reset_state` only at an explicit experiment boundary.
        """

        self.session_id = session_id
        self.context = copy.deepcopy(context)
        self.capabilities = list(capabilities)
        self.tools = copy.deepcopy(tools or [])
        if theta is not None:
            self.theta = copy.deepcopy(theta)
        self.questions = 0
        # A system event is public context, not hidden benchmark state.
        self.append_event(
            "system",
            "New public session context: " + json.dumps(self.context, ensure_ascii=False),
        )

    def append_event(self, role: str, content: str, **extra: Any) -> str:
        event_id = f"e{len(self.history) + 1:04d}"
        event: HistoryEvent = {"id": event_id, "role": role, "content": content}  # type: ignore[typeddict-item]
        event.update(extra)  # type: ignore[typeddict-item]
        self.history.append(event)
        return event_id

    def reset_state(self) -> None:
        self.state = {}
        self.history = []
        self.questions = 0

    # -- decision ----------------------------------------------------------
    @abstractmethod
    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        """Return one legal action for ``observation``."""

    def finish(self, public_trace: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Optional end-of-case hook; return metadata for RSI, never hidden state."""

        return None

    # -- checkpointing -----------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        return {
            "method_id": self.method_id,
            "session_id": self.session_id,
            "context": copy.deepcopy(self.context),
            "capabilities": list(self.capabilities),
            "tools": copy.deepcopy(self.tools),
            "state": copy.deepcopy(self.state),
            "history": copy.deepcopy(self.history),
            "questions": self.questions,
            "theta": copy.deepcopy(self.theta),
        }

    def checkpoint(self) -> dict[str, Any]:
        return self.snapshot()

    def restore(self, snapshot: dict[str, Any]) -> None:
        if snapshot.get("method_id") not in (None, self.method_id):
            raise ContractError(
                f"checkpoint method mismatch: {snapshot.get('method_id')} != {self.method_id}"
            )
        self.session_id = snapshot.get("session_id")
        self.context = copy.deepcopy(snapshot.get("context") or {})
        self.capabilities = list(snapshot.get("capabilities") or [])
        self.tools = copy.deepcopy(snapshot.get("tools") or [])
        self.state = copy.deepcopy(snapshot.get("state") or {})
        self.history = copy.deepcopy(snapshot.get("history") or [])
        self.questions = int(snapshot.get("questions") or 0)
        self.theta = copy.deepcopy(snapshot.get("theta") or {})

    def discard(self) -> None:
        """Drop a probe branch. The caller restores the mainline snapshot."""

        self.history = []
        self.questions = 0


def tool_names(observation: Observation) -> set[str]:
    names: set[str] = set()
    for tool in observation.get("tools") or []:
        if isinstance(tool, dict):
            function = tool.get("function") if tool.get("type") == "function" else tool
            if isinstance(function, dict) and isinstance(function.get("name"), str):
                names.add(function["name"])
    return names


def tool_parameters(observation: Observation, name: str) -> dict[str, Any] | None:
    for tool in observation.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function") if tool.get("type") == "function" else tool
        if isinstance(function, dict) and function.get("name") == name:
            parameters = function.get("parameters")
            return parameters if isinstance(parameters, dict) else None
    return None


def validate_action(
    action: Any,
    observation: Observation,
    *,
    require_intent: bool = False,
) -> Action:
    """Validate one action against the observation's capabilities/tools.

    Raises :class:`ContractError` with a human-readable message. The RPC layer
    turns that into a single repair attempt, never a silent fallback.
    """

    if not isinstance(action, dict):
        raise ContractError("action must be a JSON object")
    action_type = action.get("type")
    capabilities = list(observation.get("capabilities") or [])
    if not isinstance(action_type, str) or action_type not in {"ask", "respond", "tool", "wait"}:
        raise ContractError(f"invalid action type: {action_type!r}")
    if action_type not in capabilities:
        raise ContractError(
            f"action type {action_type!r} not in capabilities {capabilities!r}"
        )

    if action_type in {"ask", "respond"}:
        text = action.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ContractError(f"{action_type} requires non-empty text")
    if action_type == "tool":
        name = action.get("name")
        arguments = action.get("arguments")
        if not isinstance(name, str) or not name:
            raise ContractError("tool action requires a name")
        if not isinstance(arguments, dict):
            raise ContractError("tool action requires an arguments object")
        allowed = tool_names(observation)
        if name not in allowed:
            raise ContractError(f"tool {name!r} is not in Observation.tools ({sorted(allowed)!r})")
        parameters = tool_parameters(observation, name) or {}
        properties = parameters.get("properties")
        if isinstance(properties, dict) and parameters.get("additionalProperties") is not True:
            unknown = sorted(set(arguments) - set(properties))
            if unknown:
                raise ContractError(
                    f"tool {name!r} does not accept arguments {unknown!r}"
                )
        missing = [
            key for key in (parameters.get("required") or [])
            if key not in arguments
        ]
        if missing:
            raise ContractError(f"tool {name!r} requires arguments {missing!r}")
    if action_type == "wait":
        # Wait means "suppress this turn" only on a native branch that exposes it.
        if "wait" not in capabilities:
            raise ContractError("wait is not offered by this environment")

    diagnostics = action.get("diagnostics")
    if diagnostics is not None and not isinstance(diagnostics, dict):
        raise ContractError("diagnostics must be an object")
    if require_intent:
        intent = (diagnostics or {}).get("intent")
        if not isinstance(intent, str) or not intent.strip():
            raise ContractError("this environment requires diagnostics.intent")

    return action  # type: ignore[return-value]


def public_view(observation: Observation) -> dict[str, Any]:
    """The method-facing view of an observation."""

    return {
        "history": observation.get("history") or [],
        "context": observation.get("context") or {},
        "capabilities": list(observation.get("capabilities") or []),
        "tools": observation.get("tools") or [],
        "native_ids": observation.get("native_ids") or {},
    }


FORBIDDEN_HIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "hidden_intent",
        "hidden_intents",
        "intent",
        "sub_intents",
        "gold_profile",
        "gold_preferences",
        "rubric",
        "rubrics",
        "resolved_gt",
        "simulator_prompt",
        "emotion",
        "memory_similarity",
        "eval_result",
    }
)


def strip_hidden_fields(payload: Any) -> Any:
    """Recursively remove forbidden simulator/evaluator hidden fields before exposing to Controller."""
    if isinstance(payload, dict):
        return {
            k: strip_hidden_fields(v)
            for k, v in payload.items()
            if k not in FORBIDDEN_HIDDEN_KEYS
        }
    if isinstance(payload, list):
        return [strip_hidden_fields(item) for item in payload]
    return copy.deepcopy(payload)


class Controller:
    """Method + RSI state shared by the RPC server and tests.

    The controller never imports a native benchmark. It only accepts
    :class:`Observation` and returns :class:`Action`.
    """

    def __init__(
        self,
        method: Method,
        *,
        rsi_updater: Any = None,
        theta: dict[str, Any] | None = None,
        journal: Any = None,
    ):
        self.method = method
        self.rsi_updater = rsi_updater
        self.theta = copy.deepcopy(theta or {})
        self.journal = journal
        self._frozen_theta_hash: str | None = None

    # -- RPC entry points --------------------------------------------------
    def initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        theta = params.get("theta") or self.theta
        self.theta = copy.deepcopy(theta)
        self.method.begin(
            session_id=params["session_id"],
            context=strip_hidden_fields(params.get("context") or {}),
            capabilities=params.get("capabilities") or ["ask", "respond"],
            tools=params.get("tools") or [],
            theta=self.theta,
        )
        return {"session_id": params["session_id"], "theta_hash": self.theta_hash()}

    def act(self, params: dict[str, Any]) -> dict[str, Any]:
        observation: Observation = dict(params["observation"])
        observation["context"] = strip_hidden_fields(observation.get("context") or {})
        initial = self.method.checkpoint()
        require_intent = (observation["context"].get("benchmark") == "lifesim"
                          or getattr(self.method, "requires_intent", False))
        repair = None
        for attempt in range(2):
            action = None
            try:
                action = self.method.act(observation, repair=repair)
                validate_action(action, observation, require_intent=require_intent)
                return {"action": action, "theta_hash": self.theta_hash()}
            except ContractError as error:
                self.method.restore(initial)
                if attempt:
                    raise
                repair = {"error": str(error), "bad_action": action}
            except Exception:
                self.method.restore(initial)
                raise
        raise AssertionError("unreachable")

    def finish(self, params: dict[str, Any]) -> dict[str, Any]:
        trace = params.get("public_trace") or []
        metadata = self.method.finish(trace) or {}
        updated = None
        if self.rsi_updater is not None and params.get("calibration"):
            updated = self.rsi_updater.update(
                public_trace=trace,
                theta=self.theta,
                case_id=params.get("case_id") or self.method.session_id or "case",
                scope=params.get("scope") or "global",
            )
            if updated is not None:
                self.theta = updated
        return {
            "metadata": metadata,
            "theta": self.theta,
            "theta_hash": self.theta_hash(),
            "theta_updated": updated is not None,
        }

    def checkpoint(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "snapshot": self.method.checkpoint(),
            "theta": copy.deepcopy(self.theta),
            "theta_hash": self.theta_hash(),
            "rsi": {
                "summary_text": self.method.config.get("rsi_summary_text"),
                "summary_case": self.method.config.get("rsi_summary_case"),
            },
        }

    def restore(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = (params or {}).get("snapshot") or {}
        self.method.restore(payload.get("snapshot") or payload)
        if "theta" in payload:
            self.theta = copy.deepcopy(payload["theta"])
        rsi_state = payload.get("rsi") if isinstance(payload, dict) else None
        if isinstance(rsi_state, dict):
            if "summary_text" in rsi_state:
                self.method.config["rsi_summary_text"] = rsi_state.get("summary_text")
            if "summary_case" in rsi_state:
                self.method.config["rsi_summary_case"] = rsi_state.get("summary_case")
        return {"theta_hash": self.theta_hash()}

    def discard(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.method.discard()
        return {"discarded": True}

    def freeze(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.rsi_updater is not None:
            self._frozen_theta_hash = self.rsi_updater.freeze(self.theta)
        else:
            self._frozen_theta_hash = self.theta_hash()
        return {"theta_hash": self._frozen_theta_hash}

    def rsi_summary(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Build an equal-budget public feedback summary for E6-style arms."""
        if self.rsi_updater is None:
            raise ContractError("rsi summary requires an enabled RSI updater")
        params = params or {}
        trace = params.get("public_trace") or []
        limit = max(1, int(params.get("rule_token_limit") or 128))
        text = str(self.rsi_updater.summary(public_trace=trace, rule_token_limit=limit) or "").strip()
        self.method.config["rsi_summary_text"] = text
        self.method.config["rsi_summary_case"] = str(params.get("case_id") or "")
        try:
            from .core import count_tokens
            tokens = int(count_tokens(text))
        except Exception:
            tokens = len(text.split())
        return {
            "summary": text,
            "token_count": tokens,
            "rule_token_limit": limit,
            "case_id": str(params.get("case_id") or ""),
            "theta_hash": self.theta_hash(),
        }

    def theta_hash(self) -> str:
        if self._frozen_theta_hash is not None:
            return self._frozen_theta_hash
        if self.rsi_updater is not None:
            return self.rsi_updater.theta_hash(self.theta)
        # Deterministic fallback for methods without RSI.
        payload = json.dumps(self.theta, sort_keys=True, separators=(",", ":"), default=str)
        import hashlib

        return hashlib.sha256(payload.encode()).hexdigest()

    # -- convenience -------------------------------------------------------
    def configure(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.method.method_id != "ours_partial" or self._frozen_theta_hash is not None:
            raise ContractError("strategy changes require an unfrozen partial method")
        return self.method.configure(**params)

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        handler = {
            "initialize": self.initialize,
            "configure": self.configure,
            "act": self.act,
            "finish": self.finish,
            "checkpoint": self.checkpoint,
            "restore": self.restore,
            "discard": self.discard,
            "freeze": self.freeze,
            "rsi_summary": self.rsi_summary,
        }.get(method)
        if handler is None:
            raise ContractError(f"unknown RPC method: {method!r}")
        return handler(params)
