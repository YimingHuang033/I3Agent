#!/usr/bin/env python3
"""Cron wrapper: run the lane supervisor, print only when something changed.

Silent ticks send nothing (empty stdout), so the chat is not spammed while the
four lanes simply keep running.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAST = Path.home() / "AppData/Local/hermes/cache/scratch/q4_cron_last.json"
LOG = Path.home() / "AppData/Local/hermes/cache/scratch/q4_supervisor.log"


def main():
    proc = subprocess.run([sys.executable, str(HERE / "supervise.py")], capture_output=True, text=True, timeout=600)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(proc.stdout + proc.stderr)
    if proc.returncode != 0:
        print("supervisor failed:\n" + (proc.stderr or proc.stdout)[-800:])
        return 0
    try:
        snap = json.loads(proc.stdout)
    except Exception:
        print(proc.stdout[-800:])
        return 0
    prev = {}
    if LAST.exists():
        try:
            prev = json.loads(LAST.read_text())
        except Exception:
            prev = {}
    LAST.write_text(json.dumps(snap, ensure_ascii=False))
    moved = snap.get("accepted") != prev.get("accepted")
    acted = bool(snap.get("submitted"))
    if not (moved or acted):
        return 0
    lines = [f"Qwen4 进度 {snap.get('accepted')}/{snap.get('total')} 已验收；在跑 {snap.get('busy')} 条 lane"]
    for s in snap.get("submitted") or []:
        lines.append(f"  续投 d{s['day']}l{s['lane']} → {s['job']}")
    if moved:
        lines.append(f"  验收数 {prev.get('accepted')} → {snap.get('accepted')}")
    pend = snap.get("pending_lanes") or {}
    if pend:
        lines.append("  待办：" + ", ".join(f"{k}:{v}" for k, v in sorted(pend.items())[:8]))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
