"""ours v1: frozen from pilot p3 (evidence-grounded applicability + scope/revision questioning)."""
from __future__ import annotations

import copy
from typing import Any

from .base import Action, Method, Observation, validate_action

ACTION_SCHEMA_HINT = (
    'Return one JSON action: {"type":"ask|respond|tool|wait","text":"...",'
    '"name":"tool name if type=tool","arguments":{},"diagnostics":{"intent":"..."}}.'
)


def prune_dependencies(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Transitively deactivate derived items whose prerequisite was revoked."""
    copied = copy.deepcopy(items)
    changed = True
    while changed:
        active = {x["id"] for x in copied if x.get("active", True)}
        changed = False
        for item in copied:
            if item.get("active", True) and any(dep not in active for dep in item.get("depends_on", [])):
                item["active"] = False
                changed = True
    return copied


class OursV1Method(Method):
    """I3Agent ours v1 (frozen p3): evidence-grounded multi-interpretation folding + scope/revision VoI."""

    method_id = "ours"

    def _apply_control_override(self, observation: Observation) -> Action | None:
        control = observation.get("control") or {}
        forced = control.get("force")
        if not forced:
            return None
        if forced == "suppress":
            return {"type": "wait", "text": "", "diagnostics": {"intent": "forced_suppress"}}
        return None

    def decide(self, observation: Observation) -> Action:
        override = self._apply_control_override(observation)
        if override is not None:
            return override
        if self.model is None:
            raise RuntimeError("OursV1Method requires an initialized ModelClient")

        visible_ids = sorted({ev["id"] for ev in observation["history"] if ev.get("id")})
        fold_prompt = (
            "Track evidence-grounded applicability explanations: persistent default, one-off exception, "
            "scoped rule, revocation, or unknown. Cite ONLY allowed_source_ids from observed public history; "
            "never cite hypothetical replies. Return {\"items\":[...],\"interpretations\":[...]}."
        )
        folded = self.model.json_call(
            fold_prompt,
            {
                "public": observation,
                "previous": self.state.get("representation", {}),
                "allowed_source_ids": visible_ids,
            },
            stage="decide",
        )
        folded["items"] = prune_dependencies(folded.get("items", []))
        self.state["representation"] = folded

        decide_prompt = (
            "Given the grounded applicability interpretations and offered capabilities/tools, "
            "either ask one targeted scope/revision clarification question (if within question_max) "
            "or execute the best safe action. " + ACTION_SCHEMA_HINT
        )
        request_payload: dict[str, Any] = {
            "public": observation,
            "representation": folded,
            "questions_asked": self.state.get("questions_this_session", 0),
            "question_max": self.config.get("max_questions", 2),
        }
        for attempt in range(2):
            candidate = self.model.json_call(decide_prompt, request_payload, stage="decide")
            try:
                return validate_action(candidate, observation["capabilities"], observation.get("tools"))
            except ValueError as err:
                if attempt == 1:
                    raise
                request_payload = {
                    **request_payload,
                    "invalid_action": candidate,
                    "validation_error": str(err),
                    "instruction": "Regenerate one valid action obeying offered capabilities and tool schemas.",
                }
        raise RuntimeError("unreachable")
