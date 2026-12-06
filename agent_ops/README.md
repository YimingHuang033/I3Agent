# Agent Ops

This folder is the operational layer for autonomous I3Agent runs. It is written
for an agent (or a human operator acting like one) that launches, watches,
recovers and reports experiment cells without changing the research protocol.

**No benchmark has been executed by this folder yet.** The initialization log is
in [`logs/ops-log.md`](logs/ops-log.md); it records setup only.

## Contents

| File | Purpose |
| --- | --- |
| `ops_plan.md` | Monitoring plan, cadence, signals, thresholds, escalation, safety rules |
| `runbook.md` | Per-benchmark launch/recovery commands and common failures |
| `log_schema.md` | JSONL and human log schemas |
| `monitor.py` | Read-only checker for run status/usage/artifacts |
| `logs/ops-log.md` | Human-readable operational log |
| `logs/templates/` | Run and incident entry templates |

## Operating rule

The agent may **observe, retry, resume, re-score and report**. It may not edit
the research protocol, the benchmark data, the method definitions or the test
case list. Any protocol change is a human decision recorded in the ops log with
a reason and a new attempt ID.
