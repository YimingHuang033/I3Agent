import json

from tools import collect


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_collect_discovers_run_without_preexisting_summary(tmp_path, monkeypatch):
    run = tmp_path / "results/smoke/vita/native/model/r1"
    attempt = run / "attempts/a01"
    attempt.mkdir(parents=True)
    write(run / "manifest.json", {"run_id": "r1", "experiment": "smoke", "benchmark": "vita", "method": "native", "model_id": "model", "cases": ["U010122"]})
    write(attempt / "status.json", {"stages": {"worker": {"status": "completed"}}})
    write(attempt / "worker_result.json", {"status": "completed"})
    write(attempt / "scores.json", {"reward": 0.1})
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    assert collect.main(["--experiment", "smoke"]) == 0
    summary = json.loads((run / "summary.json").read_text())
    assert summary["selected_attempt"] is None
    assert summary["selected_status"] == "unverified"
    write(attempt / "checks.json", {"status": "passed"})
    collect.main(["--experiment", "smoke"])
    summary = json.loads((run / "summary.json").read_text())
    assert summary["selected_attempt"] == "a01"
    assert summary["attempts"][0]["checks_status"] == "passed"
    write(attempt / "checks.json", {"status": "failed"})
    collect.main(["--experiment", "smoke"])
    summary = json.loads((run / "summary.json").read_text())
    assert summary["selected_attempt"] is None
    assert summary["selected_status"] == "checks_failed"


def test_verified_smoke_still_requires_score_artifact(tmp_path):
    write(tmp_path / "status.json", {"stages": {"worker": {"status": "completed"}}})
    write(tmp_path / "checks.json", {"status": "passed"})
    assert collect.attempt_status(tmp_path, require_checks=True) == "incomplete_artifacts"


def test_missing_worker_result_cannot_pass(tmp_path):
    write(tmp_path / "status.json", {"stages": {"worker": {"status": "completed"}}})
    write(tmp_path / "checks.json", {"status": "passed"})
    write(tmp_path / "scores.json", {"reward": 1})
    assert collect.attempt_status(tmp_path, require_checks=True) == "incomplete_artifacts"
