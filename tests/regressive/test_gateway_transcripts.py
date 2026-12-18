import json
import urllib.request

from methods.core import Journal
from methods.gateway import Gateway


def test_correlated_transcript_excludes_credentials(tmp_path):
    metadata = tmp_path / "gateway.jsonl"
    transcript = tmp_path / "transport.jsonl"
    gateway = Gateway(
        {"actor": ({"model": "upstream", "api_key": "UPSTREAM_SECRET"}, "actor")},
        Journal(metadata),
        transcripts=Journal(transcript),
    )
    gateway._forward = lambda config, path, payload: (
        200, {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]},
    )
    with gateway:
        request = urllib.request.Request(
            gateway.url + "/chat/completions",
            data=json.dumps({"model": "actor", "messages": [{"role": "user", "content": "hello"}]}).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer LOCAL_AUTH_SECRET"},
        )
        with urllib.request.urlopen(request) as response:
            assert response.status == 200
    event = json.loads(metadata.read_text())
    trace_text = transcript.read_text()
    trace = json.loads(trace_text)
    assert event["call_id"] == trace["call_id"]
    assert trace["request"]["model"] == "upstream"
    assert trace["response"]["choices"][0]["message"]["content"] == "ok"
    assert "UPSTREAM_SECRET" not in trace_text
    assert "LOCAL_AUTH_SECRET" not in trace_text


def test_go_timeout_retry_is_bounded_and_credential_not_logged(tmp_path, monkeypatch):
    from methods import gateway as module
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "private-test-only")
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    log = tmp_path / "gateway.jsonl"
    config = dict(base_url="https://opencode.ai/zen/go/v1", key_env="OPENCODE_GO_API_KEY",
                  timeout=600, model="test")
    calls = []
    def timeout(req, timeout):
        calls.append((req.get_header("X-opencode-session"), timeout))
        raise TimeoutError("test timeout")
    monkeypatch.setattr(urllib.request, "urlopen", timeout)
    with Gateway({"user": (config, "user")}, Journal(log)) as gateway:
        status, _ = gateway._forward(config, "/chat/completions", {})
    assert status == 500 and len(calls) == 2
    assert calls[0] == calls[1] and calls[0][1] == 90
    assert json.loads(log.read_text())["kind"] == "gateway_retry"
    assert "private-test-only" not in log.read_text()
