import pytest

from methods.artifacts import mempa_plans
from methods.i3 import ScopeMethod, ValueMethod


def test_snapshot_does_not_count_as_a_second_run(tmp_path):
    root = tmp_path / "native/runs/actor/memory/persona/id"
    child = root / "checkpoints/acc_001/run_plan.yaml"
    child.parent.mkdir(parents=True)
    child.touch()
    assert mempa_plans(tmp_path) == []
    main = root / "run_plan.yaml"
    main.touch()
    assert mempa_plans(tmp_path) == [main]
    child2 = root.parent / "other/run_plan.yaml"
    child2.parent.mkdir()
    child2.touch()
    assert set(mempa_plans(tmp_path)) == {main, child2}


@pytest.mark.parametrize("policy", [ScopeMethod, ValueMethod])
def test_forced_ix_uses_offered_schema(monkeypatch, policy):
    import methods.i3 as i3
    monkeypatch.setattr(i3, "fold", lambda *args, **kw: {})
    monkeypatch.setattr(i3, "adjudicate", lambda *args: None)
    monkeypatch.setattr(i3, "gate_archive", lambda *args: args[3].update(gate={"personal": True}) or [])
    name = "IX_render_process_visibility"
    class Model:
        def json(self, instruction, view, schema, **kwargs):
            assert schema["required"] == ["completion_message"]
            return {"completion_message": "Saved."}
    observation = dict(native_ids={"user_id":"u", "case_id":"c"}, history=[],
                       context={"benchmark":"mempa", "required_tool_choice":{
                           "type":"function", "function":{"name":name}}},
                       capabilities=["tool"], tools=[{"type":"function","function":{
                           "name":name, "parameters":{"type":"object","properties":{
                               "completion_message":{"type":"string"}},
                               "required":["completion_message"]}}}])
    assert policy(Model()).act(observation) == dict(
        type="tool", name=name, arguments={"completion_message":"Saved."})
