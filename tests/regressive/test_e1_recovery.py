import json
import os
import sys
import time
from pathlib import Path

import pytest

from methods import policy
from methods.artifacts import attempt_logs
from methods.stitch_encoder import BatchEncoder
from methods.stitch_official import StitchOfficialMethod
from tools.q38_night_fill import capacity, load_plan, preflight


def test_batch_order_cache_and_duplicate_inputs():
    batches = []
    def encode(texts):
        batches.append(texts)
        return [[len(t)] for t in texts]
    service = BatchEncoder(encode, delay=.05)
    a, b = service.submit(["a", "a", "bb"]), service.submit(["ccc", "a"])
    assert a.result(timeout=2) == [[1],[1],[2]]
    assert b.result(timeout=2) == [[3],[1]]
    assert service.submit(["a"]).result(timeout=2) == [[1]]
    assert batches == [["a", "bb", "ccc"]]


def test_dynamic_plan_and_capacity(tmp_path):
    p = tmp_path/"plan"
    row = dict(id="retry01", method="voi", benchmark="vita",settings={})
    p.write_text(json.dumps(row))
    assert len(load_plan(p,65536)) == 1
    p.write_text(json.dumps(row)+"\n"+json.dumps(dict(row,id="retry02",min_context=98304)))
    assert len(load_plan(p,65536)) == 1
    assert len(load_plan(p,98304)) == 2
    assert capacity(12, 1, 1, 0, .2) == 4
    assert not capacity(12, 1, 1, 7, .3)
    assert not capacity(12, 1, 1, 0, .95)


def test_missing_actor_config_fails_before_claim(monkeypatch):
    monkeypatch.setenv("QWEN38_BASE_URL", "http://127.0.0.1:8100/v1")
    monkeypatch.delenv("QWEN38_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="QWEN38_API_KEY"):
        preflight()


def test_watchdog_resolves_linked_results(tmp_path, monkeypatch):
    pytest.importorskip("fcntl")
    from tools import q38_watchdog as wd
    root = tmp_path/"release"
    root.mkdir()
    real = tmp_path/"prev/results"
    real.mkdir(parents=True)
    (root/"results").symlink_to(real)
    rel = Path("e/vita/voi/model/r/attempts/a01")
    logs = attempt_logs(root/"results"/rel)
    assert logs == tmp_path/"prev/logs"/rel
    logs.mkdir(parents=True)
    (logs/"gateway.jsonl").write_text(json.dumps(dict(kind="gateway_call", role="actor",
        error="prompt 68000 exceeds maximum context length"))+"\n")
    monkeypatch.setattr(wd, "get", lambda _: '{"data":[{"max_model_len":65536}]}')
    monkeypatch.setattr(wd, "sample", lambda: {"num_requests_running":0})
    monkeypatch.setattr(wd, "workers", lambda:[(777,root,rel)])
    monkeypatch.setattr(sys,"argv",["watch","--dir",str(root/"mon"),"--once"])
    wd.main()
    assert json.loads((root/"mon/context_requests/r.a01.json").read_text())["suggested"] == 98304


def test_stalled_stage_exits_before_total_deadline(tmp_path):
    m = StitchOfficialMethod(None, {"stage_idle_seconds":.25})
    m.python = Path(sys.executable)
    m.upstream = tmp_path
    start = time.monotonic()
    with (tmp_path/"pipeline.log").open("w") as log:
        with pytest.raises(TimeoutError, match="no_progress"):
            m._run_stage("test", ["-c","import time;time.sleep(20)"], dict(os.environ), log, start+8)
    assert time.monotonic() - start < 4 and m.failed.is_set() and m._stage is None


def test_ordered_hypotheses():
    class Model:
        def json(self, prompt, args, **kwargs):
            label = args["hypothetical_intent"]
            time.sleep(.03 if label == "first" else 0)
            return {"reply":label, "terminate":True}
    h = [dict(text=t, weight=.5) for t in ("first","second")]
    args = Model(), {}, h, {}
    assert policy.lookahead(*args, {"lookahead_workers":2},correction=True) == policy.lookahead(*args, {},correction=True)


def test_pi_budget_is_per_task_not_per_user(tmp_path):
    from adapters.pi import mark_budget_case
    from methods.gateway import Gateway
    from types import SimpleNamespace
    cfg = SimpleNamespace(settings={"actor_calls_per_case":2}, cases=["first","second"],out_dir=tmp_path)
    with Gateway({"actor":({}, "actor")},case_budget=(tmp_path/"active_case.txt",2)) as g:
        mark_budget_case(cfg,"first")
        assert g.reserve_case_call("actor") and g.reserve_case_call("actor")
        mark_budget_case(cfg,"first")
        assert not g.reserve_case_call("actor")
        mark_budget_case(cfg,"second")
        assert g.reserve_case_call("actor")
        assert g.case_calls == {"first":2,"second":1}
        with pytest.raises(ValueError):
            mark_budget_case(cfg,"foreign")


def test_truncation_retry_increases_budget_once(monkeypatch):
    from methods.core import Model
    m = Model({"model":"actor","retry_max_tokens":12288})
    limits = []
    def chat(messages, **kwargs):
        limits.append(kwargs["max_tokens"])
        if len(limits)==1:
            raise RuntimeError("actor: model response truncated at token limit")
        return '{"valid":true}'
    monkeypatch.setattr(m,"chat",chat)
    assert m.json("Continue", {}, max_tokens=8192)["valid"]
    assert limits == [8192,12288]


def test_only_success_extends_worker_idle_budget():
    from tools.run_one import stalled
    from types import SimpleNamespace
    gateway = SimpleNamespace(last_success=0)
    assert not stalled(gateway, 100, 339, 240)
    assert stalled(gateway, 100, 340, 240)
    gateway.last_success = 339
    assert not stalled(gateway, 100, 340, 240)


def test_qwen_timeout_is_bounded(monkeypatch):
    from methods.gateway import Gateway
    import urllib.request
    from pathlib import Path
    import yaml
    profile = Path(__file__).parents[2]/"config/models/qwen38-27b.yaml"
    roles = yaml.safe_load(profile.read_text())["roles"]
    monkeypatch.setattr(urllib.request, "urlopen", lambda _,timeout:timeout)
    with Gateway({}) as gateway:
        assert gateway._open(None, roles["actor"]) == 150
    assert roles["user"]["attempt_timeout"] == 60
    assert roles["live_judge"]["upstream_timeout"] == 75


@pytest.mark.skipif(os.name!="posix", reason="worker group isolation runs on Linux")
def test_worker_group_cleanup():
    import subprocess
    from tools.run_one import stop_worker
    proc = subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"], start_new_session=True)
    assert stop_worker(proc) != 0
    assert proc.poll() is not None
