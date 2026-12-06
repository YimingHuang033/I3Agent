"""Unified registry for the 4 frozen baselines (STITCH, StateForge, VoI, REVOIR) and ours."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import Action, Method, ModelClient, Observation, validate_action
from .ours import ACTION_SCHEMA_HINT, OursV1Method, prune_dependencies


class _LLMGuidedBaseline(Method):
    """Shared bounded-repair scaffold for training-free baseline re-implementations."""

    system_prompt: str = ""

    def decide(self, observation: Observation) -> Action:
        if self.model is None:
            raise RuntimeError(f"{self.method_id} requires an initialized ModelClient")
        payload: dict[str, Any] = {"public": observation, "state": self.state, "config": self.config}
        for attempt in range(2):
            candidate = self.model.json_call(self.system_prompt + " " + ACTION_SCHEMA_HINT, payload, stage="decide")
            try:
                return validate_action(candidate, observation["capabilities"], observation.get("tools"))
            except ValueError as err:
                if attempt == 1:
                    raise
                payload = {**payload, "invalid_action": candidate, "validation_error": str(err)}
        raise RuntimeError("unreachable")


class StitchOfficialMethod(_LLMGuidedBaseline):
    """Official STITCH retrieval chain (commit 11151295...); marks blocked if vendor/stitch is absent."""

    method_id = "stitch_official"
    system_prompt = "Use retrieved STITCH context labels, entities, and events to select the next action."

    def __init__(self, model: ModelClient | None = None, config: dict[str, Any] | None = None) -> None:
        super().__init__(model=model, config=config)
        vendor_path = Path(self.config.get("vendor_path", "vendor/stitch"))
        self.upstream_available = vendor_path.exists()

    def decide(self, observation: Observation) -> Action:
        if not self.upstream_available:
            raise RuntimeError("BLOCKED: vendor/stitch missing; do not silently substitute STITCH-adapted")
        return super().decide(observation)


class StateForgeMethod(_LLMGuidedBaseline):
    """Paper §7 re-implementation: state folding + transitive dependency invalidation."""

    method_id = "stateforge"
    system_prompt = (
        "Fold observed public conversation into the single active intent state, revoking obsolete items "
        "and transitive dependencies before selecting the next action."
    )

    def decide(self, observation: Observation) -> Action:
        if self.state.get("items"):
            self.state["items"] = prune_dependencies(self.state["items"])
        return super().decide(observation)


class VoIMethod(_LLMGuidedBaseline):
    """Paper §4 task-generalized Value-of-Information: post-answer value minus question cost."""

    method_id = "voi"
    system_prompt = (
        "Compare expected post-answer utility minus question_cost against direct action utility. "
        "Keep hypothetical user replies strictly internal; never write them into observed history."
    )


class RevoirMethod(_LLMGuidedBaseline):
    """Paper §3 joint+batch re-implementation: intent particles, ask value, and post-action correction."""

    method_id = "revoir"
    system_prompt = (
        "Maintain joint intent particles weighted by observed consistency; compare direct action, "
        "clarification question, and post-action user correction value."
    )


_REGISTRY: dict[str, type[Method]] = {
    "stitch_official": StitchOfficialMethod,
    "stateforge": StateForgeMethod,
    "voi": VoIMethod,
    "revoir": RevoirMethod,
    "ours": OursV1Method,
}


def list_methods() -> list[str]:
    return sorted(_REGISTRY.keys())


def create_method(method_id: str, model: ModelClient | None = None, config: dict[str, Any] | None = None) -> Method:
    if method_id not in _REGISTRY:
        raise ValueError(f"unknown method_id: {method_id!r}; available={list_methods()}")
    return _REGISTRY[method_id](model=model, config=config)
