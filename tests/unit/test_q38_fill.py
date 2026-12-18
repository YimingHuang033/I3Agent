import pytest
from tools.q38_fill import capacity, plan
from tools.check_vita_smoke import validate_prefix


def test_no_oversubscription():
    assert capacity(12, 9, 8, 0, .4) == 4
    assert capacity(8, 14, 8, 5, .4) == 0
    assert capacity(12, 9, 7, 0, .9) == 0


def test_paired_diagnostics_only():
    rows = list(plan())
    assert len({row[0] for row in rows}) == 18
    for _, user, method, settings in rows:
        manifest = dict(experiment="exp_v1_slai_qwen3_8", cases=[user],
                        development_uncalibrated=True, method=method)
        ids = settings["smoke_subtask_ids"]
        tasks = [{"id":user, "subtasks":[{"subtask_id": i} for i in ids]}]
        validate_prefix(manifest, settings, tasks)
        with pytest.raises(ValueError):
            validate_prefix(manifest, dict(settings, smoke_subtask_ids=ids[::-1]), tasks)
        with pytest.raises(ValueError):
            validate_prefix(dict(manifest, development_uncalibrated=False), settings, tasks)
