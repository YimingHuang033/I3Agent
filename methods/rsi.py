"""RSI (Recursive Self-Improvement) policy θ schema, freeze hash, and 4-knob updater."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .base import canonical_digest

ALLOWED_KNOBS: dict[str, tuple[type, float, float]] = {
    "confirm_threshold": (float, 0.0, 1.0),
    "question_max": (int, 0, 5),
    "retrieval_top_k": (int, 1, 20),
    "verify_steps": (int, 0, 3),
}


@dataclass
class ThetaPolicy:
    """Explicit workflow policy θ, strictly separated from native factual memory M."""

    theta_version: str = "1.0"
    knobs: dict[str, Any] = field(
        default_factory=lambda: {
            "confirm_threshold": 0.6,
            "question_max": 2,
            "retrieval_top_k": 5,
            "verify_steps": 1,
        }
    )
    rules: list[dict[str, Any]] = field(default_factory=list)
    frozen: bool = False
    frozen_hash: str | None = None

    def normalized_dict(self) -> dict[str, Any]:
        norm_knobs = {
            k: round(float(v), 4) if isinstance(v, float) else v
            for k, v in sorted(self.knobs.items())
        }
        return {
            "theta_version": self.theta_version,
            "knobs": norm_knobs,
            "rules": copy.deepcopy(self.rules),
        }

    def compute_hash(self) -> str:
        return canonical_digest(self.normalized_dict())

    def freeze(self) -> str:
        self.frozen = True
        self.frozen_hash = self.compute_hash()
        return self.frozen_hash

    def verify_frozen_invariant(self) -> None:
        if not self.frozen or self.frozen_hash is None:
            raise RuntimeError("ThetaPolicy is not frozen")
        current = self.compute_hash()
        if current != self.frozen_hash:
            raise RuntimeError(f"theta_hash drift detected: expected {self.frozen_hash}, got {current}")


class RSIUpdater:
    """Applies at most one evidence-grounded rule change per calibration case."""

    def __init__(self, policy: ThetaPolicy) -> None:
        self.policy = policy

    def apply_candidate_rule(
        self,
        *,
        case_id: str,
        scope: str,
        key: str,
        new_value: Any,
        evidence_event_ids: list[str],
        observed_public_event_ids: set[str],
    ) -> dict[str, Any]:
        if self.policy.frozen:
            raise RuntimeError("cannot update frozen ThetaPolicy")
        if key not in ALLOWED_KNOBS:
            raise ValueError(f"unsupported RSI knob: {key!r}")
        if not evidence_event_ids or not set(evidence_event_ids) <= observed_public_event_ids:
            raise ValueError("RSI rule must cite non-empty observed public event IDs")

        expected_type, low, high = ALLOWED_KNOBS[key]
        coerced = expected_type(new_value)
        if not (low <= coerced <= high):
            raise ValueError(f"knob {key!r} value {coerced} out of range [{low}, {high}]")

        old_value = self.policy.knobs[key]
        rule = {
            "id": f"r_{len(self.policy.rules) + 1:03d}",
            "scope": scope,
            "key": key,
            "old_value": old_value,
            "new_value": coerced,
            "evidence_event_ids": sorted(set(evidence_event_ids)),
            "effective_at": case_id,
            "status": "active",
        }
        self.policy.knobs[key] = coerced
        self.policy.rules.append(rule)
        return rule
