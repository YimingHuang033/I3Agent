"""Core contract tests: action validation, hidden-field isolation, RSI freeze hash, and RPC."""
from __future__ import annotations

import unittest

from adapters.base import strip_hidden_fields
from methods.base import Method, Observation, validate_action
from methods.rpc import handle_rpc_request
from methods.rsi import RSIUpdater, ThetaPolicy


class _DummyMethod(Method):
    method_id = "dummy"

    def decide(self, observation: Observation):
        return {"type": "respond", "text": "ok", "diagnostics": {"intent": "test"}}


class ContractTests(unittest.TestCase):
    def test_validate_action_enforces_capabilities_and_tools(self) -> None:
        tools = [{"type": "function", "function": {"name": "order_juice"}}]
        validate_action({"type": "tool", "name": "order_juice", "arguments": {"qty": 1}}, ["tool"], tools)
        with self.assertRaises(ValueError):
            validate_action({"type": "tool", "name": "unoffered", "arguments": {}}, ["tool"], tools)
        with self.assertRaises(ValueError):
            validate_action({"type": "wait"}, ["ask", "respond"])

    def test_strip_hidden_fields_removes_simulator_secrets(self) -> None:
        raw = {
            "dialogue_scene": "office",
            "hidden_intents": ["secret"],
            "nested": {"rubric": "gold", "visible": "keep"},
        }
        cleaned = strip_hidden_fields(raw)
        self.assertNotIn("hidden_intents", cleaned)
        self.assertNotIn("rubric", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["visible"], "keep")

    def test_rsi_freeze_and_evidence_grounding(self) -> None:
        policy = ThetaPolicy()
        updater = RSIUpdater(policy)
        with self.assertRaises(ValueError):
            updater.apply_candidate_rule(
                case_id="case_001",
                scope="work",
                key="confirm_threshold",
                new_value=0.4,
                evidence_event_ids=["e999"],
                observed_public_event_ids={"e001"},
            )
        rule = updater.apply_candidate_rule(
            case_id="case_001",
            scope="work",
            key="confirm_threshold",
            new_value=0.4,
            evidence_event_ids=["e001"],
            observed_public_event_ids={"e001", "e002"},
        )
        self.assertEqual(rule["id"], "r_001")
        frozen_hash = policy.freeze()
        policy.verify_frozen_invariant()
        self.assertEqual(frozen_hash, policy.compute_hash())
        with self.assertRaises(RuntimeError):
            updater.apply_candidate_rule(
                case_id="case_002",
                scope="work",
                key="question_max",
                new_value=1,
                evidence_event_ids=["e002"],
                observed_public_event_ids={"e002"},
            )

    def test_rpc_checkpoint_and_restore(self) -> None:
        m = _DummyMethod()
        init = handle_rpc_request(m, {"id": 1, "method": "initialize", "params": {"session_id": "s1"}})
        self.assertIsNone(init["error"])
        cp = handle_rpc_request(m, {"id": 2, "method": "checkpoint", "params": {}})["result"]
        m.questions = 99
        handle_rpc_request(m, {"id": 3, "method": "restore", "params": {"checkpoint": cp}})
        self.assertEqual(m.questions, 0)


if __name__ == "__main__":
    unittest.main()
