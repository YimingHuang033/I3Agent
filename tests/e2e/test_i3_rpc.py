"""Offline protocol boundary. No benchmark packages, model servers or credentials."""
import io
import json

import pytest

from methods.base import Controller
from methods.rpc import serve
from methods.runtime import METHODS, load_yaml


class Script:
    def __init__(self):
        self.reads = []

    def json(self, instruction, value, *, schema, **kwargs):
        assert "secret-marker" not in json.dumps(value)
        if "needs_history" in schema["properties"]:
            return {"needs_history": True, "transfer": True, "proxy_quote": ""}
        if "items" in schema["properties"]:
            return {"items": [], "interpretations": []}
        self.reads.append(value["archive_ids"])
        done = bool(value["archive_ids"])
        def outcome(v):
            return [{"outcome": "ok", "p": 1, "value": v}]
        return dict(action={"type": "respond", "text": "office"}, ready=done,
                    query="address", question="Where?", intent="repeat order",
                    questions=[], act=[dict(outcome(int(done))[0], action={"type":"respond","text":"office"})], read=outcome(1), ask=outcome(0.5))


@pytest.mark.parametrize("bench", ["pi", "vita", "lifesim", "mempa"])
@pytest.mark.parametrize("method", ["ours_full", "ours_partial"])
def test_offline_turn(bench, method):
    model = Script()
    config = load_yaml(f"config/methods/{method}.yaml")
    controller = Controller(METHODS[method](model, config))
    obs = dict(native_ids={"user_id": "u", "case_id": "2"}, tools=[],
               context=dict(benchmark=bench, rubric="secret-marker", native_messages=["secret-marker"]),
               history=[dict(id="a", role="user", content="default address office"),
                        dict(id="b", role="user", content="repeat order")],
               capabilities=["respond", "ask"] + ([] if bench == "lifesim" else ["tool"]))
    calls = [("initialize", {"session_id": "s"}), ("act", {"observation": obs}),
             ("checkpoint", {}), ("finish", {})]
    lines = [json.dumps(dict(id=i, version=1, method=k, params=v)) for i, (k, v) in enumerate(calls)]
    output = io.StringIO()
    serve(controller, io.StringIO("\n".join(lines)), output)
    replies = [json.loads(line) for line in output.getvalue().splitlines()]
    assert len(replies) == 4 and all(r["error"] is None for r in replies)
    assert model.reads == [[], ["a"]]
    action = replies[1]["result"]["action"]
    assert action["text"] == "office"
    if bench == "lifesim":
        assert action["diagnostics"]["intent"] == "repeat order"
