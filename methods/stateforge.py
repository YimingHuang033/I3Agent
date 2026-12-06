"""StateForge baseline: paper §7 reimplementation (not author code)."""

from __future__ import annotations

from typing import Any

from .base import Action, Method, Observation, public_view
from .policy import ACTION_SCHEMA, fold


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
        action = self.model.json("Execute the current request using relevant valid information. Return one action. " + ACTION_SCHEMA, view)
        formats = self.model.json(
            "Track currently required output format using only actual conversation. "
            'Return {"constraints":["..."]}.',
            public,
        )
        check = self.model.json(
            "Check this action text against requested output conventions. "
            'Return {"valid":true,"issues":[]}.',
            {"format": formats, "action": action},
        )
        if not check.get("valid", False):
            action = self.model.json(
                "Regenerate one action to satisfy the specified output conventions. " + ACTION_SCHEMA,
                {"public": view, "action": action, "format": formats, "issues": check.get("issues", [])},
            )
            final = self.model.json(
                "Check format. Return {\"valid\":true}.",
                {"format": formats, "action": action},
            )
            if not final.get("valid", False):
                raise ValueError("format gate failed after regeneration")
        state["format"] = formats
        return action  # type: ignore[return-value]
