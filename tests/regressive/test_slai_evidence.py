"""Offline reproductions of failure patterns in the SLAI-PC logs."""
import json
import os

import pytest

from methods.base import Controller, Method
from methods.core import normalize_tool_choice
from tools.collect import attempt_status
from tools.exp_v1_slai_qwen4 import record_timeout, reusable
from tools.worker_paths import worker_interpreter


def write(path, **data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf8")


def test_forced_tool_never_becomes_any_tool():
    def tool(name):
        return {"type": "function", "function": {"name": name}}

    config = {"tool_choice_as_required": True}
    payload = {"tools": [tool("read"), tool("send")], "tool_choice": tool("read")}
    normalize_tool_choice(payload, config)
    assert payload == {"tools": [tool("read")], "tool_choice": "required"}
    for offered in ([], [tool("send")], [tool("read")] * 2):
        with pytest.raises(ValueError):
            normalize_tool_choice({"tools": offered, "tool_choice": tool("read")}, config)


def test_invalid_action_does_not_spend_two_questions():
    class Retry(Method):
        def act(self, observation, repair=None):
            self.questions += 1
            if repair is None:
                return {"type": "ask", "text": " "}
            assert repair["bad_action"]["text"] == " "
            assert self.questions == 1
            return {"type": "ask", "text": "Which date?"}

    method = Retry(None)
    Controller(method).act({"observation": {"capabilities": ["ask"]}})
    assert method.questions == 1


def test_completed_worker_requires_successful_checks(tmp_path):
    write(tmp_path / "worker_result.json", status="completed")
    write(tmp_path / "scores.json", score=0)
    assert attempt_status(tmp_path, require_checks=True) == "unverified"
    write(tmp_path / "checks.json", status="failed")
    assert attempt_status(tmp_path, require_checks=True) == "checks_failed"
    write(tmp_path / "checks.json", status="passed")
    assert attempt_status(tmp_path, require_checks=True) == "completed"


def test_mempa_unscored_needs_native_evidence(tmp_path):
    native = tmp_path / "native/runs/one"
    rel = "steps/acc_001/transcript.jsonl"
    write(tmp_path / "worker_config.json", settings={"score": False})
    for name in ("worker_result.json", "native_result.json"):
        write(tmp_path / name, status="completed")
    write(tmp_path / "checks.json", status="passed", score=False, judge_calls=8,
          steps={"acc_001": "done"}, native_run_dir=r"native\runs\one",
          transcripts=[rel.replace("/", chr(92))])
    write(native / "ledger.json", steps={"acc_001": {
        "status": "done", "artifacts": {"transcript_jsonl": rel}}})
    write(native / rel, role="user")
    assert attempt_status(tmp_path, require_checks=True) == "incomplete_artifacts"
    smoke = dict(require_checks=True, unscored_mempa=True)
    assert attempt_status(tmp_path, **smoke) == "completed"
    (native / rel).unlink()
    assert attempt_status(tmp_path, **smoke) == "incomplete_artifacts"


def test_interpreter_override_preserves_explicit_path(tmp_path, monkeypatch):
    monkeypatch.setenv("I3_Q4_WORKERS", str(tmp_path / "external"))
    suffix = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    assert worker_interpreter(tmp_path, "pi") == tmp_path / "external/pi" / suffix
    assert worker_interpreter(tmp_path, "pi", "custom") == tmp_path / "custom"


def test_resume_rejects_partial_and_mismatched_scores(tmp_path):
    row = (0, "pi", "voi", "u", ["c"], {}, "run")
    record_timeout(tmp_path)
    assert attempt_status(tmp_path) == "interrupted"
    write(tmp_path / "status.json", stages={"worker": {"status": "completed"}})
    write(tmp_path / "worker_config.json", benchmark="pi", method="voi", user="u",
          cases=["c"], settings={}, seed=17)
    write(tmp_path / "worker_result.json", status="completed", scores={"score": 0})
    assert not reusable(tmp_path, row)
    write(tmp_path / "scores.json", score=1)
    assert not reusable(tmp_path, row)
    write(tmp_path / "scores.json", score=0)
    assert reusable(tmp_path, row)


def test_qwen38_go_roles_are_isolated(monkeypatch):
    from pathlib import Path
    import urllib.request
    import yaml
    from methods.gateway import Gateway

    roles = yaml.safe_load((Path(__file__).parents[2] / "config/models/qwen38-27b.yaml")
                           .read_text(encoding="utf8"))["roles"]
    assert roles["actor"]["key_env"] == "QWEN38_API_KEY"
    assert all(roles[r]["key_env"] == "OPENCODE_GO_API_KEY" for r in ("user", "judge", "live_judge"))
    with pytest.raises(ValueError):
        Gateway({"user": (dict(roles["user"], base_url="http://localhost"), "user")})
    routes = {r: (dict(c), r) for r, c in roles.items()}
    gateway = Gateway(routes)
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: req)
    try:
        sessions = set()
        for role in ("user", "judge", "live_judge"):
            config = routes[role][0]
            req = urllib.request.Request(config["base_url"] + "/chat/completions",
                                         headers={"Authorization": "Bearer dummy"})
            gateway._open(req, config)
            assert "Authorization" not in req.headers
            assert req.get_header("Authorization") == "Bearer dummy"
            sessions.add(req.get_header("X-opencode-session"))
        assert len(sessions) == 3 and None not in sessions
    finally:
        gateway._server.server_close()
