# Agent Ops

This folder is the operational layer for autonomous I3Agent runs. It is written
for an agent (or a human operator acting like one) that launches, watches,
recovers and reports experiment cells without changing the research protocol.

Historical initialization text follows; current evidence and execution pause are in smoke-test2.md. The initialization log is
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

Operations may debug adapters, prompts, configuration and retries after execution resumes, recording commit/config/run IDs. Keep native evaluators and dependency order intact. The authorized reduced scope is defined in smoke-test2.md; it does not replace full E0. Current pause overrides all launch commands here.
