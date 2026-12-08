"""StateForge baseline: paper §7 reimplementation (not author code)."""

from __future__ import annotations

from typing import Any

from .base import Action, Method, Observation, public_view
from .policy import ACTION_SCHEMA, action_schema, fold, stop_hint, tool_requirements


class StateForgeMethod(Method):
    method_id = "stateforge"

    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        public = public_view(observation)
        if repair:
            public["repair"] = repair
        state = self.state
        representation = fold(
            self.model,
            public,
            state,
            applicability=False,
            ablate=tuple(self.config.get("ablate", [])),
        )
        state["representation"] = representation
        view = dict(public)
        view["active_state"] = representation
        action = self.model.json(
            "Execute the current request using relevant valid information. Return one action. " + ACTION_SCHEMA
            + stop_hint(view)
            + tool_requirements(view),
            view,
            schema=action_schema(view),
            max_tokens=2048,
        )
        formats = self.model.json(
            "Track currently required output format using only actual conversation. "
            'Return {"constraints":["..."]} with at most 8 short constraints.',
            public,
            schema={
                "type": "object",
                "properties": {
                    "constraints": {
                        "type": "array",
                        "maxItems": 8,
                        "items": {"type": "string"},
                    }
                },
                "required": ["constraints"],
                "additionalProperties": False,
            },
            max_tokens=1024,
        )
        check = self.model.json(
            "Check this action text against requested output conventions. "
            'Return {"valid":true,"issues":[]} with at most 8 short issues.',
            {"format": formats, "action": action},
            schema={
                "type": "object",
                "properties": {
                    "valid": {"type": "boolean"},
                    "issues": {"type": "array", "maxItems": 8, "items": {"type": "string"}},
                },
                "required": ["valid", "issues"],
                "additionalProperties": False,
            },
            max_tokens=1024,
        )
        if not check.get("valid", False):
            action = self.model.json(
                "Regenerate one action to satisfy the specified output conventions. " + ACTION_SCHEMA,
                {"public": view, "action": action, "format": formats, "issues": check.get("issues", [])},
                schema=action_schema(view),
                max_tokens=2048,
            )
            final = self.model.json(
                "Check format. Return {\"valid\":true}.",
                {"format": formats, "action": action},
                schema={
                    "type": "object",
                    "properties": {"valid": {"type": "boolean"}},
                    "required": ["valid"],
                    "additionalProperties": False,
                },
                max_tokens=512,
            )
            if not final.get("valid", False):
                raise ValueError("format gate failed after regeneration")
        state["format"] = formats
        return action  # type: ignore[return-value]
