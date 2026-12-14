import json
from types import SimpleNamespace

from methods.core import digest
from methods.stitch_official import StitchOfficialMethod


def test_retrieval_retains_native_system_memory_and_current_tool_result(tmp_path, monkeypatch):
    method = StitchOfficialMethod(SimpleNamespace(config={"model": "actor"}))
    method.root = tmp_path
    method.upstream = tmp_path / "upstream"
    config_dir = method.upstream / "sample_config_files"
    config_dir.mkdir(parents=True)
    for name in ["dataset_description", "segment_level_note_maintainer", "event_type_labeler", "turn_level_note_generator", "label_based_context_retrieval"]:
        value = {f"{name}_config": {}} if name in {"dataset_description", "event_type_labeler"} else {}
        (config_dir / f"{name}_config.json").write_text(json.dumps(value))
    monkeypatch.setattr(method, "_require", lambda: None)
    monkeypatch.setattr("methods.stitch_official.subprocess.run", lambda *args, **kwargs: None)
    public = {
        "history": [
            {"id": "sys", "role": "system", "content": "Native memory: choose Korean food within 2 km."},
            {"id": "old", "role": "user", "content": "Find a restaurant."},
            {"id": "current", "role": "tool", "content": "Restaurant search results."},
        ],
        "context": {"benchmark": "vita"}, "tools": [{"name": "search"}],
    }
    out = tmp_path / "results/stitch" / digest(public["history"])[:16]
    out.mkdir(parents=True)
    selected = [{"id": "old", "content": "Find a restaurant."}]
    (out / "label_based_retrieval.json").write_text(json.dumps({"question_results": [{"node_selected_turn_details": selected}]}))
    view, _ = method.retrieve(public, {})
    assert [event["id"] for event in view["history"]] == ["sys", "current"]
    assert view["history"][0]["content"] == public["history"][0]["content"]
    assert view["retrieved_memories"] == selected
    assert view["tools"] == public["tools"]
    assert len(public["history"]) == 3
