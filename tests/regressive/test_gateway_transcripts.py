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
