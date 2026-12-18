import json
from types import SimpleNamespace

from tools import exp_v1_slai_qwen3_8 as q


def test_claim_rejects_live_and_abandoned(tmp_path):
    row = q.rows()[0]
    with q.claim(tmp_path, "one", row) as held:
        assert held
        with q.claim(tmp_path, "two", row) as duplicate:
            assert not duplicate
    marker = tmp_path / (row["id"] + ".claim")
    marker.write_text("{}")
    with q.claim(tmp_path, "three", row) as abandoned:
        assert not abandoned


def test_dispatch_pairs_all_cases():
    plan = q.rows()
    assert len(plan) == 210
    for i in range(0, len(plan), 7):
        batch = plan[i:i+7]
        assert len({(r["benchmark"], r["user"], tuple(r["cases"])) for r in batch}) == 1
        assert {r["method"] for r in batch} == set(q.METHODS)


def test_failure_does_not_drop_other_jobs_or_overwrite_attempts(tmp_path, monkeypatch):
    plan = q.rows()[:2]
    monkeypatch.setattr(q, "rows", lambda: plan)
    args = SimpleNamespace(release=tmp_path, queue=tmp_path/"queue", worker_id="card",
                           actor_url="http://127.0.0.1:8100/v1", group="dev", development=False,
                           calibration=None, execute=True, concurrency=2, hours=1, task_timeout=600,
                           retry_failed=True)
    q.attempts(tmp_path, plan[0]).joinpath("a01").mkdir(parents=True)
    calls = []
    def fail(argv, *unused):
        calls.append(argv[argv.index("--attempt-id") + 1])
        return 75
    monkeypatch.setattr(q, "run_group", fail)
    assert q.worker(args) == 1
    assert sorted(calls) == ["a01", "a02"]
    assert all(json.loads(p.read_text())["exit_code"] == 75 for p in
               (args.queue/"results").glob("*.json"))


def test_progress_separates_idle_and_diagnostic(tmp_path):
    from tools.q38_progress import summarize
    root = tmp_path / "results" / q.NAME / "vita/ours_full_scope/qwen38-27b/batch-vita"
    att = root / "attempts/a01"
    att.mkdir(parents=True)
    (att/"status.json").write_text('{"stages":{"worker":{"status":"running"}}}')
    result = summarize(tmp_path, ["batch-"], now=att.stat().st_mtime+1000)
    assert result["groups"]["vita"]["idle"] == 1
    assert not summarize(tmp_path, ["old-"])["groups"]
    (att/"status.json").write_text('{"stages":{"worker":{"status":"completed"},"verification":{"status":"passed"}}}')
    (att/"worker_result.json").write_text('{"status":"completed"}')
    (att/"checks.json").write_text('{"status":"passed","run_id":"batch-vita"}')
    (root/"manifest.json").write_text('{"attempt_id":"a01","run_id":"batch-vita","development_uncalibrated":true}')
    result = summarize(tmp_path, ["batch-"])
    assert result["groups"]["vita"]["diagnostics_passed"] == 1
    assert "calibrated_passed" not in result["groups"]["vita"]
