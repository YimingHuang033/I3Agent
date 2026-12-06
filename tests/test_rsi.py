from __future__ import annotations

import pytest

from methods.rsi import (
    RsiUpdater,
    initial_theta,
    theta_hash,
    validate_theta,
)


class FakeModel:
    def __init__(self, proposal):
        self.proposal = proposal

    def json(self, instruction, value, **kwargs):
        return {"rule": self.proposal}

    def chat(self, messages, **kwargs):
        return "summary"


def test_initial_theta_roundtrip():
    theta = initial_theta()
    validate_theta(theta)
    assert theta_hash(theta) == theta_hash(initial_theta())


def test_rule_requires_public_evidence():
    updater = RsiUpdater(FakeModel({
        "scope": "global",
        "key": "question_max",
        "new_value": 1,
        "evidence_event_ids": ["e999"],
    }))
    theta = initial_theta()
    with pytest.raises(ValueError):
        updater.update(
            public_trace=[{"event_id": "e1", "role": "user", "content": "fewer questions"}],
            theta=theta,
            case_id="case_1",
        )


def test_rule_applies_once():
    updater = RsiUpdater(FakeModel({
        "scope": "global",
        "key": "question_max",
        "new_value": 1,
        "evidence_event_ids": ["e1"],
    }))
    theta = initial_theta()
    updated = updater.update(
        public_trace=[{"event_id": "e1", "role": "user", "content": "please ask less"}],
        theta=theta,
        case_id="case_1",
    )
    assert updated is not None
    assert updated["knobs"]["question_max"] == 1
    assert len(updated["rules"]) == 1
    assert updated["rules"][0]["evidence_event_ids"] == ["e1"]


def test_freeze_ignores_inactive_rules():
    theta = initial_theta()
    theta["rules"].append(
        {
            "id": "r_001",
            "scope": "global",
            "key": "question_max",
            "old_value": 2,
            "new_value": 1,
            "evidence_event_ids": ["e1"],
            "effective_at": "case_1",
            "status": "inactive",
        }
    )
    updater = RsiUpdater(FakeModel(None))
    active = theta_hash({**theta, "rules": []})
    assert updater.freeze(theta) == active


def test_theta_hash_is_canonical():
    left = initial_theta()
    right = initial_theta()
    right["knobs"] = dict(reversed(list(right["knobs"].items())))
    assert theta_hash(left) == theta_hash(right)
