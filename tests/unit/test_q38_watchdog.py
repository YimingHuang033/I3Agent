import json

from tools.q38_watchdog import classify, events, next_context


def test_context_growth_bounds():
    assert next_context(49152, 262144, 49153) == 65536
    assert next_context(65536, 262144, 77200) == 98304
    assert next_context(98304, 262144, 100000) == 131072
    assert next_context(131072, 131072, 131073) is None
    assert next_context(65536, 131072, 127000) is None


def test_separate_output_and_input_limits():
    assert classify({"error": "prompt 49153 exceeds maximum context length"}) == ("context", 49153)
    assert classify({"finish_reasons": ["length"], "usage": {"prompt_tokens": 45}}) == ("output_limit", 45)
    assert classify({"status": 503}) == ("transport", 0)


def test_partial_writes_do_not_lose_event(tmp_path):
    p = tmp_path / "gateway.jsonl"
    p.write_text('{"status":200}\n{"status":40')
    [(pos, row)] = list(events(p, 0))
    assert row == {"status": 200}
    with p.open("a") as out:
        out.write("0}\n")
    assert list(events(p, pos)) == [(p.stat().st_size, {"status":400})]


def test_all_experiments_are_indexed():
    import csv
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    folder = root / "doc/exp_v1_slai_qwen3_8"
    with (folder / "required.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(set(r["id"] for r in rows)) == 390
    assert sum(int(r["steps"]) for r in rows) == 3654
    assert {r["experiment"].rstrip("ab") for r in rows} == {f"E{i}" for i in range(1,11)}
    assert {r["id"] for r in rows if r["experiment"] != "E1"} == {
        json.loads(l)["id"] for l in (folder / "auxiliary.jsonl").read_text().splitlines()}


def test_only_failed_oversize_requests_are_migrated(tmp_path):
    from tools.q38_retry_context import retries, EXP
    from pathlib import Path
    row = dict(id="x",benchmark="pi",method="voi")
    base = Path(EXP, "pi", "voi", "qwen38-27b", "x")
    def write(p, data):
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(data))
    write(tmp_path/"logs/watchdog/card0/context_requests/x.a01.json",
          dict(run="x.a01",time=1,prompt=66000,current=65536))
    result = tmp_path/"results"/base
    att = result/"attempts/a01"
    write(result/"manifest.json", dict(attempt_id="a01",run_id="x"))
    write(tmp_path/"logs"/base/"attempts/a01/gateway.jsonl",
          dict(role="actor", kind="gateway_call", failure_kind="context_overflow"))
    write(att/"status.json", dict(stages=dict(worker=dict(status="running"))))
    assert list(retries(tmp_path,[row],131072)) == []
    write(att/"status.json", dict(stages=dict(worker=dict(status="failed"))))
    retry, = retries(tmp_path,[row],131072)
    assert retry["min_context"] == 98304 and retry["parent_run"] == "x"
    write(att/"worker_result.json",dict(status="completed"))
    assert list(retries(tmp_path,[row],131072)) == []


def test_stale_heartbeat_and_context_ticket(tmp_path):
    from tools.q38_progress import monitors
    d = tmp_path / "logs/watchdog/card0"
    (d/"context_requests").mkdir(parents=True)
    (d/"heartbeat.json").write_text('{"time": 10,"context":65536}')
    (d/"events.jsonl").write_text('{"time":60,"kind":"context"}\n{')
    (d/"context_requests/a.json").write_text('{"suggested":98304}')
    result = monitors(tmp_path,80)["card0"]
    assert result["stale"] and result["recent_events"] == {"context":1}
    assert result["context_requests"] == {"98304":1}
