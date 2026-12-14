"""RSI workflow updater.

``theta`` is deliberately tiny so the three arms (fixed, updated, fixed +
equal-length summary) are auditable. Only public trace events may be cited as
evidence; hidden labels never enter this module.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

from .core import Journal, Model, canonical_json, count_tokens, truncate_to_tokens

DEFAULT_KNOBS: dict[str, Any] = {
    "confirm_threshold": 0.6,
    "question_max": 2,
    "retrieval_top_k": 5,
    "verify_steps": 1,
}

KNOB_SPECS: dict[str, tuple[str, float, float, float]] = {
    # key: (kind, min, max, step)
    "confirm_threshold": ("float", 0.0, 1.0, 0.05),
    "question_max": ("int", 0.0, 4.0, 1.0),
    "retrieval_top_k": ("int", 1.0, 20.0, 1.0),
    "verify_steps": ("int", 0.0, 2.0, 1.0),
}

ALLOWED_SCOPES = {"work", "personal", "global"}


def initial_theta() -> dict[str, Any]:
    return {
        "theta_version": "1.0",
        "knobs": copy.deepcopy(DEFAULT_KNOBS),
        "rules": [],
    }


def validate_theta(theta: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(theta, dict):
        raise ValueError("theta must be an object")
    knobs = theta.get("knobs")
    if not isinstance(knobs, dict):
        raise ValueError("theta.knobs must be an object")
    for key, (kind, low, high, _step) in KNOB_SPECS.items():
        if key not in knobs:
            raise ValueError(f"theta.knobs missing {key}")
        value = knobs[key]
        if kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{key} must be an integer")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be a number")
            value = float(value)
        if not low <= float(value) <= high:
            raise ValueError(f"{key} out of range [{low}, {high}]: {value}")
    rules = theta.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError("theta.rules must be a list")
    for rule in rules:
        _validate_rule(rule)
    return theta


def _validate_rule(rule: dict[str, Any]) -> None:
    if not isinstance(rule, dict):
        raise ValueError("rule must be an object")
    required = {"id", "scope", "key", "old_value", "new_value", "evidence_event_ids", "effective_at"}
    missing = required - set(rule)
    if missing:
        raise ValueError(f"rule missing fields: {sorted(missing)}")
    if rule["scope"] not in ALLOWED_SCOPES:
        raise ValueError(f"invalid scope: {rule['scope']!r}")
    if rule["key"] not in KNOB_SPECS:
        raise ValueError(f"invalid knob: {rule['key']!r}")
    if not isinstance(rule["evidence_event_ids"], list) or not rule["evidence_event_ids"]:
        raise ValueError("rule.evidence_event_ids must be a non-empty list")
    if not all(isinstance(x, str) for x in rule["evidence_event_ids"]):
        raise ValueError("rule.evidence_event_ids must contain strings")


def theta_hash(theta: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(theta).encode("utf-8")).hexdigest()


def _coerce_value(key: str, value: Any) -> Any:
    kind, low, high, step = KNOB_SPECS[key]
    if kind == "int":
        value = int(round(float(value)))
    else:
        value = round(float(value), 4)
    value = max(low, min(high, value))
    if step:
        value = round(value / step) * step
        value = max(low, min(high, value))
    return int(value) if kind == "int" else round(float(value), 4)


class RsiUpdater:
    def __init__(
        self,
        model: Model,
        config: dict[str, Any] | None = None,
        journal: Journal | None = None,
    ):
        self.model = model
        self.config = config or {}
        self.journal = journal

    # -- public API --------------------------------------------------------
    def theta_hash(self, theta: dict[str, Any]) -> str:
        return theta_hash(theta)

    def freeze(self, theta: dict[str, Any]) -> str:
        validate_theta(theta)
        frozen = copy.deepcopy(theta)
        frozen["rules"] = [rule for rule in frozen.get("rules", []) if rule.get("status") == "active"]
        return theta_hash(frozen)

    def update(
        self,
        *,
        public_trace: list[dict[str, Any]],
        theta: dict[str, Any],
        case_id: str,
        scope: str = "global",
    ) -> dict[str, Any] | None:
        """Propose and apply at most one rule; return None if nothing is accepted."""

        validate_theta(theta)
        evidence = self._visible_evidence(public_trace)
        if not evidence:
            return None
        proposal = self._propose(theta, evidence, case_id, scope)
        if not proposal:
            return None
        return self._apply(theta, proposal, evidence, case_id, scope)

    def summary(self, *, public_trace: list[dict[str, Any]], rule_token_limit: int) -> str:
        """Equal-length control: same actor, same public trace, token-capped."""

        evidence = self._visible_evidence(public_trace)
        text = self.model.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "Summarize only the public interaction feedback below for a future "
                        "assistant. Do not invent facts, hidden goals or scores. Keep it "
                        "compact and action-oriented."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(evidence, ensure_ascii=False, default=str),
                },
            ]
        )
        return truncate_to_tokens(text.strip(), rule_token_limit)

    def rule_token_count(self, theta: dict[str, Any]) -> int:
        return count_tokens(canonical_json(theta.get("rules", [])))

    # -- internals ---------------------------------------------------------
    @staticmethod
    def _visible_evidence(public_trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
        visible: list[dict[str, Any]] = []
        for event in public_trace:
            if not isinstance(event, dict):
                continue
            if event.get("hidden") or event.get("private"):
                continue
            event_id = event.get("event_id") or event.get("id")
            if not event_id:
                continue
            visible.append(
                {
                    "event_id": str(event_id),
                    "role": event.get("role") or event.get("type") or "unknown",
                    "content": str(event.get("content") or event.get("payload") or "")[:4000],
                }
            )
        return visible

    def _propose(
        self,
        theta: dict[str, Any],
        evidence: list[dict[str, Any]],
        case_id: str,
        scope: str,
    ) -> dict[str, Any] | None:
        instruction = (
            "You update at most ONE workflow knob from public feedback. "
            "Allowed knobs: confirm_threshold (0..1), question_max (0..4), "
            "retrieval_top_k (1..20), verify_steps (0..2). "
            "Return {\"rule\": null} if there is no actionable evidence. "
            "Otherwise return {\"rule\": {\"scope\": \"work|personal|global\", "
            "\"key\": \"...\", \"new_value\": ..., \"evidence_event_ids\": [\"e...\"], "
            "\"reason\": \"...\"}}. Cite only event_id values present in the evidence. "
            "Never cite hidden labels, future tasks, gold, judge or self-report."
        )
        request = {
            "case_id": case_id,
            "scope": scope if scope in ALLOWED_SCOPES else "global",
            "current_theta": theta,
            "evidence": evidence,
        }
        result = self.model.json(instruction, request)
        rule = (result or {}).get("rule")
        if not rule:
            return None
        if not isinstance(rule, dict):
            raise ValueError("RSI proposal rule must be an object or null")
        key = rule.get("key")
        if key not in KNOB_SPECS:
            raise ValueError(f"RSI proposal has invalid knob: {key!r}")
        event_ids = rule.get("evidence_event_ids")
        if not isinstance(event_ids, list) or not event_ids:
            raise ValueError("RSI proposal must cite evidence_event_ids")
        allowed_ids = {item["event_id"] for item in evidence}
        if not set(event_ids) <= allowed_ids:
            raise ValueError(f"RSI proposal cites non-public event ids: {sorted(set(event_ids) - allowed_ids)}")
        rule["scope"] = rule.get("scope") if rule.get("scope") in ALLOWED_SCOPES else "global"
        rule["new_value"] = _coerce_value(str(key), rule.get("new_value"))
        return rule

    def _apply(
        self,
        theta: dict[str, Any],
        proposal: dict[str, Any],
        evidence: list[dict[str, Any]],
        case_id: str,
        scope: str,
    ) -> dict[str, Any]:
        updated = copy.deepcopy(theta)
        key = str(proposal["key"])
        old_value = updated["knobs"][key]
        new_value = _coerce_value(key, proposal["new_value"])
        if old_value == new_value:
            return updated
        rule = {
            "id": f"r_{len(updated.get('rules', [])) + 1:03d}",
            "scope": proposal.get("scope") or scope,
            "key": key,
            "old_value": old_value,
            "new_value": new_value,
            "evidence_event_ids": list(proposal["evidence_event_ids"]),
            "effective_at": case_id,
            "status": "active",
        }
        _validate_rule(rule)
        updated["knobs"][key] = new_value
        updated.setdefault("rules", []).append(rule)
        if self.journal is not None:
            self.journal.add(
                "rsi_update",
                case_id=case_id,
                rule=rule,
                evidence_count=len(evidence),
                theta_hash=theta_hash(updated),
            )
        return updated
