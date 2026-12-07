from __future__ import annotations

import json

import pytest

from methods.base import (
    Action,
    ContractError,
    Controller,
    Method,
    Observation,
    validate_action,
)


def obs(**overrides):
    payload = {
        "native_ids": {
            "run_id": "r1",
            "attempt_id": "a1",
            "user_id": "u1",
            "case_id": "c1",
            "turn_id": "1",
        },
        "context": {"benchmark": "test"},
        "history": [{"id": "e1", "role": "user", "content": "hello"}],
        "tools": [{"type": "function", "function": {"name": "search", "parameters": {}}}],
        "capabilities": ["ask", "respond", "tool"],
    }
    payload.update(overrides)
    return payload


def test_validate_ask():
    action = {"type": "ask", "text": "Which size?"}
    assert validate_action(action, obs()) == action


def test_reject_unknown_action_type():
    with pytest.raises(ContractError):
        validate_action({"type": "finish", "text": "done"}, obs())


def test_reject_tool_not_offered():
    with pytest.raises(ContractError):
        validate_action(
            {"type": "tool", "name": "delete", "arguments": {}},
            obs(),
        )


def test_reject_wait_when_not_offered():
    with pytest.raises(ContractError):
        validate_action({"type": "wait"}, obs())


def test_require_intent():
    with pytest.raises(ContractError):
        validate_action({"type": "respond", "text": "ok"}, obs(), require_intent=True)
    validate_action(
        {"type": "respond", "text": "ok", "diagnostics": {"intent": "find size"}},
        obs(),
        require_intent=True,
    )


class RepairMethod(Method):
    method_id = "repair"

    def __init__(self):
        super().__init__(model=None)
        self.calls = 0

    def act(self, observation, repair=None):
        self.calls += 1
        if repair is None:
            return {"type": "tool", "name": "missing", "arguments": {}}
        return {"type": "respond", "text": "fixed"}


def test_controller_repairs_once():
    controller = Controller(RepairMethod())
    result = controller.act({"observation": obs()})
    assert result["action"]["text"] == "fixed"
    assert controller.method.calls == 2


class BadMethod(Method):
    method_id = "bad"

    def act(self, observation, repair=None):
        return {"type": "tool", "name": "missing", "arguments": {}}


def test_controller_rejects_second_failure():
    controller = Controller(BadMethod(None))
    with pytest.raises(ContractError):
        controller.act({"observation": obs()})

def test_initialized_context_excludes_nested_judge_fields():
    method = BadMethod(None)
    controller = Controller(method)
    controller.initialize({"session_id": "s", "context": {"scene": [{"rubric": "secret", "time": "pm"}]}})
    assert method.context == {"scene": [{"time": "pm"}]}


def test_nested_action_type_reports_contract_error():
    with pytest.raises(ContractError, match="invalid action type"):
        validate_action({"type": {"type": "respond"}, "text": "hello"}, obs())
