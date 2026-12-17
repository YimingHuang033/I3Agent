"""CLI through plan artifacts, using an empty temporary checkout and no worker."""
import json

from tools import run_one


def test_partial_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(run_one, "ROOT", tmp_path)
    (tmp_path / "Pi-Bench").mkdir()
    model = tmp_path / "config/models/default.yaml"
    model.parent.mkdir(parents=True)
    model.write_text("roles:\n  actor:\n    model: offline\n")
    code = run_one.main(["--experiment", "main", "--benchmark", "pi",
                         "--method", "ours_partial", "--run-id", "trial",
                         "--strategies", '{"retrieval":"none","revision":"flat"}'])
    assert code == 0
    manifest_path, = tmp_path.rglob("manifest.json")
    manifest = json.loads(manifest_path.read_text())
    assert manifest["strategies"] == {
        "retrieval": "none", "revision": "flat", "decision": "scope"}
    command_path, = tmp_path.rglob("command.json")
    assert not json.loads(command_path.read_text())["execute"]
