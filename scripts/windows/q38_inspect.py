"""Sample an existing Linux allocation from SLAI-PC. Never submits a check job."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
import zlib

WORKSPACE = "--workspace-name=share-space"
CLI = str(Path.home()/".sco/bin/sco.exe")


def sco(*args):
    return subprocess.check_output([CLI, "acp", "jobs", *args, WORKSPACE], timeout=30)


def sample(job_id, release, prefixes):
    from winpty import PtyProcess
    job = json.loads(sco("describe", job_id, "--format=json"))
    if not job["display_name"].startswith("i3-q38-") or job["state"] != "RUNNING":
        raise RuntimeError("Select one running i3-q38 allocation")
    worker = re.search(rb"pt-[a-z0-9]+-worker-0", sco("get-workers", job_id))
    if not worker:
        raise RuntimeError("Cannot identify worker")
    marker = uuid.uuid4().hex
    command = f"""cd /data/260010191/projects/i3agent_q38_v1/releases/{release} && python3 - <<'SAMPLE'
import base64,json,re,subprocess,sys,time,urllib.request,zlib
from pathlib import Path
from tools.q38_progress import summarize
r=summarize(Path.cwd(),{prefixes!r})
r["time"]=time.time()
try:
    lines=urllib.request.urlopen("http://127.0.0.1:8100/metrics",timeout=3).read().decode().splitlines()
    keys=("num_requests_running","num_requests_waiting","kv_cache_usage_perc","num_preemptions_total","generation_tokens_total","request_queue_time_seconds_sum","request_queue_time_seconds_count")
    r["engine"]={{key:float(line.split()[-1]) for key in keys for line in lines if line.startswith("vllm:"+key+"{{")}}
except Exception as e:
    r["engine_error"]=type(e).__name__
try:
    r["gpu"]=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.used,memory.total,power.draw","--format=csv,noheader"],text=True).strip()
except Exception as e:
    r["gpu_error"]=type(e).__name__
print("{marker}="+base64.b64encode(zlib.compress(json.dumps(r).encode())).decode()+"=END")
SAMPLE
"""
    payload = base64.b64encode(command.encode()).decode()
    p = PtyProcess.spawn([CLI, "acp", "jobs", "exec", WORKSPACE,
                          "--worker-name="+worker.group().decode(), job_id], dimensions=(140,230))
    chunks = []
    def reader():
        try:
            while p.isalive():
                chunks.append(p.read(4096))
        except (EOFError, OSError):
            pass
    threading.Thread(target=reader, daemon=True).start()
    try:
        time.sleep(5)
        p.write("echo "+payload+" | base64 -d | bash\r")
        for _ in range(90):
            time.sleep(.5)
            text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", "".join(chunks))
            text = re.sub(r"[\x00-\x20]", "", text)
            match = re.search(marker+r"=([A-Za-z0-9+/=]+)=END", text)
            if match:
                report = json.loads(zlib.decompress(base64.b64decode(match[1])))
                return dict(job_id=job_id, **report)
        raise TimeoutError("No telemetry receipt. Try another running v1 card.")
    finally:
        if p.isalive():
            try:
                p.write("exit\r")
                time.sleep(.5)
            except OSError:
                pass
            if p.isalive():
                p.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id")
    parser.add_argument("release")
    parser.add_argument("prefixes", nargs="+")
    args = parser.parse_args()
    if any(not re.fullmatch("[A-Za-z0-9_-]+", x) for x in [args.job_id, args.release, *args.prefixes]):
        parser.error("Use simple identifiers only")
    print(json.dumps(sample(args.job_id, args.release, args.prefixes)))
