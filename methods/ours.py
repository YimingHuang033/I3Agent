"""``ours`` v1: frozen old-pilot ``p3`` behavior.

Evidence-constrained multiple interpretations + scope/revision questions +
persistent state. This is a documented adaptation, not a trained model.
"""

from __future__ import annotations

import math
from typing import Any

from .base import Action, Method, Observation, public_view
from .policy import beliefs, best_action, fold, lookahead, reward


class OursMethod(Method):
    method_id = "ours"

    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        public = public_view(observation)
        if repair:
            public["repair"] = repair
        state = self.state
        representation = fold(
            self.model,
            public,
            state,
            applicability=True,
            ablate=tuple(self.config.get("ablate", [])),
        )
        state["representation"] = representation
        view = dict(public)
        view["active_state"] = representation

        belief = beliefs(self.model, view, state.get("belief", []), self.config)
        state["belief"] = belief
        (act_value, action, _utilities), all_actions = best_action(self.model, view, belief, self.config)

        # If every supported interpretation accepts a common action, prefer it.
        interpretations = representation.get("interpretations") or []
        common_actions: list[dict[str, Any]] = []
        if interpretations:
            interpretation_belief = [
                {"text": item["text"], "weight": 1.0 / len(interpretations)}
                for item in interpretations
            ]
            threshold = float(self.config.get("acceptable_threshold", 0.8))
            for _value, candidate, _utilities in all_actions:
                _score, utilities = reward(self.model, view, interpretation_belief, candidate)
                if min(utilities) >= threshold:
                    common_actions.append(candidate)
        if common_actions:
            selected = common_actions[0]
            if self.journal is not None:
                self.journal.add(
                    "ours_common_action",
                    session=self.session_id,
                    selected=selected,
                    interpretations=interpretations,
                )
            return selected  # type: ignore[return-value]

        # Otherwise compare acting now with asking a scope/revision question.
        ask_value = -math.inf
        question: dict[str, Any] | None = None
        ask_branches: list[dict[str, Any]] = []
        if "ask" in view.get("capabilities", []) and state.get("questions", 0) < int(self.config.get("max_questions", 4)):
            questions = self.model.json(
                "Generate questions about scope/revision boundaries distinguishing the supported "
                "explanations: one-off versus persistent, which context, withdrawal versus exception. "
                f'Return {{"questions":["question text"]}} with at most {int(self.config.get("questions", 2))} concise questions.',
                {"public": view, "belief": belief},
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
                future, branches = lookahead(self.model, view, belief, candidate, self.config)
                value = future - float(self.config.get("question_cost", 0.1))
                if value > ask_value:
                    ask_value, question, ask_branches = value, candidate, branches

        selected = question if (question is not None and ask_value > act_value) else action
        if selected["type"] == "ask":
            state["questions"] = state.get("questions", 0) + 1
            # Report the existing posterior estimate; do not query judge labels.
            selected["diagnostics"] = {"intent": max(belief, key=lambda item: item["weight"])["text"]}
        state["last_decision"] = {
            "act_value": act_value,
            "ask_value": ask_value if math.isfinite(ask_value) else None,
            "ask_branches": ask_branches,
            "selected": selected,
            "representations": interpretations,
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
        return {
            "method": self.method_id,
            "questions": self.state.get("questions", 0),
            "representation_items": len(self.state.get("representation", {}).get("items", [])),
        }
