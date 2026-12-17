import pytest

from methods.base import ContractError
from methods.i3 import FULL, resolve
from methods.i3.archive import retrieve
from methods.i3.decision import choose, estimate


def forecast(value):
    return [{"p": 1, "value": value}]


@pytest.mark.parametrize("read,ask,now,expected", [
    (0.95, 0.7, 0.5, "read"), (0.55, 1, 0.5, "ask"),
    (1, 1, 0.85, "act"), (0.5, 0.5, 0.5, "act"),
])
def test_information_value(read, ask, now, expected):
    plan = dict(act=forecast(now), read=forecast(read), ask=forecast(ask),
                query="address", question="Home?", ready=True)
    assert choose(plan, "value", True, True, {})[0] == expected


def test_missing_slot_and_exhaustion():
    plan = dict(act=forecast(1), ask=forecast(0.1), ready=False, question="Where?", query="")
    assert choose(plan, "value", False, True, {})[0] == "ask"
    with pytest.raises(ContractError):
        choose(plan, "value", False, False, {})


@pytest.mark.parametrize("branches", [[], [{"p": 0.3, "value": 1}, {"p": 0.3, "value": 0}], forecast(float("nan"))])
def test_bad_forecasts(branches):
    with pytest.raises(ContractError):
        estimate(branches)


def test_composition_is_independent():
    for key, alternative in zip(("retrieval", "revision", "decision"), ("recent", "flat", "direct")):
        assert resolve("ours_partial", dict(FULL, **{key: alternative})) == {
            **FULL, key: alternative}
        with pytest.raises(ValueError):
            resolve("ours_full", {key: alternative})
    with pytest.raises(ValueError):
        resolve("ours_partial", {"retrival": "targeted"})


def test_original_and_adjacent_reply():
    rows = [{"content": x} for x in ("改地址到家？", "只限今天", "无关")]
    assert retrieve(rows, "地址", 2) == rows[:2]


def test_between_turn_switch_and_restore():
    from methods.i3 import PartialMethod

    policy = PartialMethod(None)
    policy.questions = 1
    before = policy.checkpoint()
    policy.configure(decision="value", retrieval="recent")
    assert policy.strategies == dict(FULL, retrieval="recent")
    with pytest.raises(ValueError):
        policy.configure(revision="bad")
    assert policy.strategies["revision"] == "scoped"
    policy.restore(before)
    assert policy.strategies == dict(FULL, decision="scope")
    assert policy.questions == 1


@pytest.mark.parametrize("method,mode", [
    ("ours_full_scope", "scope"), ("ours_full_value", "value")
])
def test_both_notion_candidates_are_fixed(method, mode):
    from methods.i3 import FEATURES, features
    from methods.runtime import METHODS
    policy = METHODS[method](None)
    assert policy.strategies == dict(FULL, decision=mode)
    assert policy.enabled == FEATURES and len(FEATURES) == 14
    with pytest.raises(ValueError):
        resolve(method, {"decision": "direct"})
    with pytest.raises(ValueError):
        features(method, ["C2"])


def test_scope_checks_evidence_and_value_compares_net_gain():
    plan = dict(act=forecast(.4), read=forecast(.6), ask=forecast(.95),
                query="accepted address", question="Where?", ready=False, prefer="ask")
    assert choose(plan, "scope", True, True, {"policy_id": "ours_full_scope"})[0] == "read"
    assert choose(plan, "value", True, True, {"policy_id": "ours_full_value"})[0] == "ask"
    plan.update(ready=True, explicit_actions=True, act=forecast(.9))
    assert choose(plan, "value", True, True, {"policy_id": "ours_full_value"})[0] == "act"
