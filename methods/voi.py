"""VoI baseline: expected post-answer value minus current value minus question cost.

This is the task-generalized variant from the old pilot, not a line-by-line
reproduction of the flight-booking experiments.
"""

from __future__ import annotations

import math
from typing import Any

from .base import Action, Method, Observation, public_view
from .policy import beliefs, best_action, lookahead


class VoiMethod(Method):
    method_id = "voi"
    use_revoir = False

    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        public = public_view(observation)
        if repair:
            public["repair"] = repair
        state = self.state
        belief = beliefs(self.model, public, state.get("belief", []), self.config)
        state["belief"] = belief
        (act_value, action, _utilities), all_actions = best_action(self.model, public, belief, self.config)

        if self.use_revoir and public.get("context", {}).get("user_can_correct", False):
            future, action_branches = lookahead(
                self.model, public, belief, action, self.config, correction=True
            )
            act_value += future
        else:
            action_branches = []

        ask_value = -math.inf
        question: dict[str, Any] | None = None
        ask_branches: list[dict[str, Any]] = []
        if "ask" in public.get("capabilities", []) and state.get("questions", 0) < int(self.config.get("max_questions", 4)):
            questions = self.model.json(
                "Generate questions about missing goal attributes that can change the action. "
                f'Return {{"questions":["question text"]}} with at most {int(self.config.get("questions", 2))} concise questions.',
                {"public": public, "belief": belief},
                schema={
                    "type": "object",
                    "properties": {
                        "questions": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": int(self.config.get("questions", 2)),
                            "items": {"type": "string"},
                        }
                    },
                    "required": ["questions"],
                    "additionalProperties": False,
                },
                max_tokens=1024,
            )["questions"][: int(self.config.get("questions", 2))]
            for text in questions:
                candidate = {"type": "ask", "text": text}
                future, branches = lookahead(self.model, public, belief, candidate, self.config)
                value = future - float(self.config.get("question_cost", 0.1))
                if value > ask_value:
                    ask_value, question, ask_branches = value, candidate, branches

        selected = question if (question is not None and ask_value > act_value) else action
        if selected["type"] == "ask":
            state["questions"] = state.get("questions", 0) + 1
        # LifeSim requires (estimated intent, reply) on every assistant turn,
        # including plain responses and questions. Keep a model-supplied intent
        # only when it is a non-empty string.
        diagnostics = selected.get("diagnostics")
        if not isinstance(diagnostics, dict):
            diagnostics = {}
        if not str(diagnostics.get("intent") or "").strip() and belief:
            diagnostics["intent"] = max(belief, key=lambda item: item["weight"])["text"]
            selected["diagnostics"] = diagnostics
        state["last_decision"] = {
            "act_value": act_value,
            "ask_value": ask_value if math.isfinite(ask_value) else None,
            "action_branches": action_branches,
            "ask_branches": ask_branches,
            "selected": selected,
            "candidates": all_actions,
        }
        if self.journal is not None:
            self.journal.add(
                "planning",
                method=self.method_id,
                session=self.session_id,
                decision=state["last_decision"],
            )
        return selected  # type: ignore[return-value]

    def finish(self, public_trace: list[dict[str, Any]]) -> dict[str, Any] | None:
        return {"method": self.method_id, "questions": self.state.get("questions", 0)}
