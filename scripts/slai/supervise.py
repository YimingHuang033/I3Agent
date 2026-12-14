#!/usr/bin/env python3
"""Lane supervisor for the Qwen4 12h packing experiment (runs on SLAI-PC).

Keeps at most four lane jobs alive, one per (day, lane) slot, and refreshes the
progress ledger from a cheap 0-card sync job.  Dedupes by lane so a restart
never double-submits the same window.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SCO = os.environ.get("SCO_BIN", r"C:\Users\260010191\.sco\bin\sco.exe")
WORKSPACE = os.environ.get("SCO_WORKSPACE", "share-space")
AEC2 = os.environ.get("SCO_AEC2", "share-cluster")
IMAGE = "registry.cn-sh-01g.sensecore.cn/lepton-trainingjob/ngc-pytorch:25.06-cu12.9-py3.12-ubuntu24.04"
MOUNT = "01a04263-91e5-7603-bc01-c67e503da6b5:/data"
SPEC = "n6ls.iu.i40.1.4c64g"
SPEC_CPU = "n6ls.iu.i40.8c32g"
REPO = "/data/260010191/projects/i3agent_qwen4/repo"
STATE = Path(os.environ.get("Q4_STATE", Path.home() / "AppData/Local/hermes/cache/scratch/q4_supervisor_state.json"))
LIVE_STATES = {"RUNNING", "STARTING", "QUEUEING", "CREATING", "INIT", "RESTARTING", "RECOVERING", "SUSPENDING"}


def run(args, timeout=180):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def call(args, timeout=180):
    code, out, err = run([SCO, *args], timeout=timeout)
    if code != 0:
        raise RuntimeError(f"sco {' '.join(args)} failed: {err.strip()[:300]}")
    return out


def submit(name, command, spec=SPEC):
    out = call([
        "acp", "jobs", "create",
        f"--workspace-name={WORKSPACE}",
        f"--aec2-name={AEC2}",
        f"--job-name={name}",
        f"--container-image-url={IMAGE}",
        "--training-framework=pytorch",
        "--worker-nodes=1",
        f"--worker-spec={spec}",
        "--priority=NORMAL",
        f"--storage-mount={MOUNT}",
        f"--command=bash -lc '{command}'",
    ])
    m = re.search(r"(pt-[a-z0-9]+)", out)
    return m.group(1) if m else None


def list_jobs(prefix, state=None, page_size=100):
    """List recent workspace jobs and filter by name prefix locally."""
    args = ["acp", "jobs", "list", f"--workspace-name={WORKSPACE}",
            f"--page-size={page_size}", "--format=json"]
    if state:
        args.append(f"--state={state}")
    try:
        out = call(args)
    except Exception:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, list):
        items = data
    else:
        items = data.get("items") or data.get("jobs") or []
    rows = []
    for it in items:
        if not isinstance(it, dict):
            continue
        jid = it.get("name") or ""          # short id, e.g. pt-xxxx
        display = it.get("display_name") or jid
        if prefix and not (display.startswith(prefix) or jid.startswith(prefix)):
            continue
        rows.append({
            "id": jid,
            "name": display,
            "state": (it.get("state") or "").upper(),
            "create": it.get("create_time") or it.get("created_at") or "",
        })
    return rows


def lane_of(name):
    m = re.match(r"q4-d(\d)l(\d)-", name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text())
        except Exception:
            pass
    return {"lanes": {}, "sync": {}, "ledger": {}, "history": []}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1))


TERMINAL = {"SUCCEEDED", "FAILED", "SUSPENDED", "DELETED", "STOPPED", "CANCELLED"}


def parse_ledger(state):
    """Read the newest sync job's LEDGER_JSON line, then retire that job id."""
    job = state.get("sync") or {}
    jid = job.get("id")
    if not jid:
        return state.get("ledger") or {}
    try:
        out = call(["acp", "jobs", "describe", jid, f"--workspace-name={WORKSPACE}", "--format=json"], timeout=120)
        st = (json.loads(out).get("state") or "").upper()
    except Exception:
        return state.get("ledger") or {}
    try:
        logs = call(["acp", "jobs", "stream-logs", jid, f"--workspace-name={WORKSPACE}"], timeout=120)
    except Exception:
        logs = ""
    m = re.search(r"LEDGER_JSON (\{.*\})", logs)
    if m:
        try:
            state["ledger"] = json.loads(m.group(1))
            state["sync"] = {}
            save_state(state)
        except Exception:
            pass
    elif st in TERMINAL:
        # Job died before printing a ledger; drop it so the next cycle submits fresh.
        state["sync"] = {}
    return state.get("ledger") or {}


def main():
    state = load_state()
    live = []
    for st in ("RUNNING", "STARTING", "QUEUEING", "CREATING", "RESTARTING", "RECOVERING"):
        live.extend(list_jobs("q4-d", state=st))
    live = [j for j in live if j["state"] in LIVE_STATES]
    live_lanes = {lane_of(j["name"]) for j in live if lane_of(j["name"])}
    busy = len([j for j in live if lane_of(j["name"])])

    # Parse whatever sync job we already have BEFORE submitting a new one,
    # otherwise the fresh id always shadows the completed result.
    ledger = parse_ledger(state)
    sync_jobs = [j for j in list_jobs("q4-sync") if j["state"] in LIVE_STATES]
    if not sync_jobs and not (state.get("sync") or {}).get("id"):
        sid = submit("q4-sync-%d" % int(time.time() % 100000),
                     f"cd {REPO} && python3 scripts/slai/ledger.py --freeze; sleep 120", SPEC_CPU)
        state["sync"] = {"id": sid, "at": time.time()}

    pending = {}
    for key, slot in (ledger.get("lanes") or {}).items():
        m = re.match(r"d(\d)l(\d)", key)
        if not m:
            continue
        day, lane = int(m.group(1)), int(m.group(2))
        if slot.get("accepted", 0) < slot.get("total", 0):
            pending[(day, lane)] = slot["total"] - slot["accepted"]

    order = sorted(pending, key=lambda dl: (dl[0], dl[1]))
    ready = (ledger.get("ready") or {})
    # Only gate when the sync job actually reported readiness; an older ledger
    # (no "ready" key) must not block dispatch forever.
    gated = bool(ready) and (not ready.get("vllm4") or not ready.get("model"))
    submitted = []
    slots = 0 if gated else 4 - busy
    for dl in order:
        if slots <= 0:
            break
        if dl in live_lanes:
            continue
        day, lane = dl
        name = f"q4-d{day}l{lane}-{int(time.time()) % 100000}"
        job = submit(name, f"cd {REPO} && DAY={day} LANE={lane} bash scripts/slai/qwen4_lane.sh")
        if job:
            submitted.append({"job": job, "day": day, "lane": lane, "name": name})
            state.setdefault("history", []).append({"job": job, "day": day, "lane": lane, "at": time.time()})
            slots -= 1

    print(json.dumps({
        "accepted": ledger.get("accepted"),
        "total": ledger.get("total"),
        "ready": ready,
        "busy": busy,
        "live": [{"id": j["id"], "name": j["name"], "state": j["state"]} for j in live],
        "pending_lanes": {f"d{d}l{l}": n for (d, l), n in pending.items()},
        "submitted": submitted,
        "sync": state.get("sync"),
    }, indent=1, ensure_ascii=False))
    save_state(state)


if __name__ == "__main__":
    sys.exit(main())
