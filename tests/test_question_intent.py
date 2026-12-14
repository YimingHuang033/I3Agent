from types import SimpleNamespace

import pytest

from methods import ours, voi
from methods.base import Controller
from methods.revoir import RevoirMethod


@pytest.mark.parametrize("module,method_class", [(voi, voi.VoiMethod), (voi, RevoirMethod), (ours, ours.OursMethod)])
def test_native_lifesim_question_reports_posterior_intent(monkeypatch, module, method_class):
    belief = [{"text": "persistent preference", "weight": 0.2}, {"text": "one-off request", "weight": 0.8}]
    monkeypatch.setattr(module, "beliefs", lambda *args: belief)
    action = {"type": "respond", "text": "A choice", "diagnostics": {"intent": "one-off request"}}
    monkeypatch.setattr(module, "best_action", lambda *args: ((0.1, action, []), []))
    monkeypatch.setattr(module, "lookahead", lambda *args, **kwargs: (0.0 if kwargs.get("correction") else 0.9, []))
    if module is ours:
        monkeypatch.setattr(module, "fold", lambda *args, **kwargs: {"items": [], "interpretations": []})
    model = SimpleNamespace(json=lambda *args, **kwargs: {"questions": ["Does this apply just today?"]})
    method = method_class(model, {"question_cost": 0.1})
    controller = Controller(method)
    context = {"benchmark": "lifesim", "user_can_correct": True}
    controller.initialize({"session_id": "s", "context": context, "capabilities": ["ask", "respond"]})
    observation = {"context": context, "capabilities": ["ask", "respond"], "history": [{"id": "e1", "role": "user", "content": "Help me choose."}], "tools": [], "native_ids": {}}
    result = controller.act({"observation": observation})
    assert result["action"] == {"type": "ask", "text": "Does this apply just today?", "diagnostics": {"intent": "one-off request"}}
    assert method.state["questions"] == 1
    assert method.state["last_decision"]["act_value"] == pytest.approx(0.1)
    assert method.state["last_decision"]["ask_value"] == pytest.approx(0.8)
