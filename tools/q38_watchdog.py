"""Linux per-allocation observer for I3Agent. Never submits a GPU job."""
import argparse
import fcntl
import json
import os
import re
import signal
import time
import urllib.request
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from methods.artifacts import attempt_logs

LEVELS = (65536, 98304, 131072, 196608, 262144)
BASE = "http://127.0.0.1:8100"


def next_context(current, limit, prompt=0, reserve=8192):
    target = max(current + 1, prompt + reserve + 2048, LEVELS[0])
    return next((n for n in sorted(set(LEVELS + (limit,))) if target <= n <= limit), None)


def put(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, sort_keys=True) + "\n")
    tmp.replace(path)


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=3) as resp:
        return resp.read().decode()


def sample():
    keep = {"num_requests_running", "num_requests_waiting", "kv_cache_usage_perc",
            "num_preemptions_total", "generation_tokens_total", "prompt_tokens_total",
            "request_success_total"}
    result = {}
    for line in get("/metrics").splitlines():
        name = line.split("{", 1)[0].removeprefix("vllm:")
        if name in keep:
            result[name] = result.get(name, 0) + float(line.split()[-1])
    if "num_requests_running" not in result or "generation_tokens_total" not in result:
        raise ValueError("missing engine counters")
    return result


def workers():
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = path.read_bytes().decode().split("\0")
            if not any(a.endswith("tools/run_one.py") for a in args) or "--execute" not in args:
                continue
            def arg(key, default=""):
                return args[args.index(key)+1] if key in args else default
            if arg("--experiment") != "exp_v1_slai_qwen3_8" or arg("--model") != "qwen38-27b":
                continue
            parts = [arg("--benchmark"), arg("--method"), "qwen38-27b", arg("--run-id"),
                     "attempts", arg("--attempt-id", "a01")]
            if not all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", v) for v in parts):
                continue
            cwd = (path.parent/"cwd").resolve(strict=True)
            yield int(path.parent.name), cwd, Path(arg("--experiment"), *parts)
        except (ValueError, IndexError, OSError):
            continue


def changed(files):
    stamps = []
    for file in files:
        try:
            stamps.append(file.stat().st_mtime)
        except OSError:
            pass
    return max(stamps, default=0)


def events(path, offset):
    if not path.exists():
        return
    with path.open("rb") as src:
        if src.seek(0, 2) >= offset:
            src.seek(offset)
        else:
            src.seek(0)
        while True:
            line = src.readline()
            if not line.endswith(b"\n"):
                return
            try:
                row = json.loads(line)
            except ValueError:
                row = {}
            yield src.tell(), row


def classify(row):
    error = str(row.get("error", ""))
    kind = row.get("failure_kind")
    if kind == "context_overflow" or re.search(
            r"context.length|maximum context|max.model.len|prompt.{0,80}(?:too long|exceed)|context window", error, re.I):
        m = re.search(r"(?:prompt|input|requested|given|contains|has)[^0-9]{0,40}([0-9]{4,})", error, re.I)
        return "context", int(m[1]) if m else 0
    if "length" in (row.get("finish_reasons") or []):
        return "output_limit", (row.get("usage") or {}).get("prompt_tokens", 0)
    if row.get("status") in (429, 500, 502, 503, 504):
        return "transport", 0
    return None, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--native-limit", type=int, default=131072)
    ap.add_argument("--reserve", type=int, default=8192)
    ap.add_argument("--interval", type=int, default=15)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--isolate", action="store_true")
    args = ap.parse_args()
    folder = args.dir
    folder.mkdir(parents=True, exist_ok=True)
    requests = folder/"context_requests"
    requests.mkdir(exist_ok=True)
    guard = (folder/"monitor.lock").open("a")
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    seen, emitted = {}, {}
    start = progress = time.time()
    failures = 0
    signature = context = None
    while True:
        now = time.time()
        metric, active, alerts = {}, [], []
        def alert(kind, key="engine", **details):
            if now-emitted.get((kind, key), 0) < 300:
                return
            emitted[kind, key] = now
            item = dict(time=now, kind=kind, key=key, **details)
            alerts.append(item)
            with (folder/"events.jsonl").open("a") as out:
                out.write(json.dumps(item)+"\n")
        try:
            if not context or failures:
                context = int(json.loads(get("/v1/models"))["data"][0]["max_model_len"])
            metric = sample()
            failures = 0
        except (ValueError, TypeError, IndexError, KeyError, OSError):
            failures += 1
            if failures >= 3 and (signature is not None or now-max(start, changed([folder.parent.parent / f"vllm-{folder.name}.log"])) > 240):
                alert("engine_unresponsive")
        busy = metric.get("num_requests_running", 0)+metric.get("num_requests_waiting", 0)
        if metric:
            last = tuple(metric.get(k) for k in ("generation_tokens_total","prompt_tokens_total","request_success_total"))
            if last != signature or not busy:
                progress = now
            signature = last
            if busy and now-progress > 150:
                alert("engine_stalled", seconds=int(now-progress))
        for pid, root, rel in workers():
            key = rel.parts[-3]+"."+rel.name
            result = root/"results"/rel
            logs = attempt_logs(result)
            files = [logs/name for name in ("gateway.jsonl","controller.jsonl","worker.log","checks.log")]
            files += [result/"status.json", result/"native_result.json", result/"worker_result.json"]
            if (logs/"stitch").is_dir():
                files.extend((logs/"stitch").glob("*/pipeline.log"))
            state = seen.setdefault((pid,key), {"last":now,"offset":0,"idle_samples":0})
            try:
                state["last"] = max(state["last"], changed(files))
                for pos,row in events(files[0], state["offset"]):
                    state["offset"] = pos
                    kind, prompt = classify(row)
                    if not kind:
                        continue
                    role = row.get("role")
                    if kind == "context" and role == "actor" and context:
                        suggested = next_context(context, args.native_limit, prompt, args.reserve)
                        put(requests/(key+".json"), dict(run=key, time=now, current=context,
                            prompt=prompt, suggested=suggested, native_limit=args.native_limit))
                    alert(kind,key,role=role,context=context,prompt=prompt)
            except (OSError, TypeError, ValueError, AttributeError):
                alert("read_error",key)
            age = int(max(0,now-state["last"]))
            active.append(dict(pid=pid,run=key,idle=age))
            state["idle_samples"] = state["idle_samples"]+1 if metric and not busy and age>=90 else 0
            if age >= 90:
                alert("worker_quiet",key,seconds=age)
            if age >= 240 and state["idle_samples"] >= 4:
                alert("worker_stalled",key,seconds=age)
                if (args.isolate and logs.is_dir() and files[0].is_file()
                        and (pid, root, rel) in workers() and not state.get("stopped")):
                    # Stop only the worker child. Keep run_one alive to record exit and logs.
                    try:
                        for child in Path(f"/proc/{pid}/task/{pid}/children").read_text().split():
                            argv = Path(f"/proc/{child}/cmdline").read_bytes().decode().split("\0")
                            if ("adapters."+rel.parts[1] in argv and "--config" in argv and
                                Path(argv[argv.index("--config")+1]).resolve() == (result/"worker_config.json").resolve()):
                                os.kill(int(child), signal.SIGTERM)
                                state["stopped"] = True
                                alert("isolated",key)
                    except (OSError, ValueError, IndexError):
                        alert("isolation_error",key)
        put(folder/"heartbeat.json", dict(time=now, context=context, failures=failures,
            metrics=metric, progress=progress, workers=active, alerts=alerts))
        if args.once:
            return
        time.sleep(max(1,args.interval-(time.time()-now)))


if __name__ == "__main__":
    main()
