# Ops log schema

Two logs are used:

1. a human-readable daily log: `agent_ops/logs/ops-log.md`;
2. a machine-readable JSONL log: `agent_ops/logs/runtime/ops.jsonl` (gitignored).

## Human entry

```markdown
## 2026-12-06 23:25 CST — <event>
- actor: <agent/human>
- cell: <experiment>/<benchmark>/<method>/<model>/<run_id>/<attempt_id>
- status before/after: <state> -> <state>
- signal: <what was observed>
- action: <what was done>
- evidence: <path to status.json / worker.log / usage.jsonl>
- next: <next action>
```

## JSONL entry

```jsonc
{
  "ts": "2026-12-06T23:25:00+08:00",
  "actor": "claude-code/DPSK",
  "event": "monitor|launch|retry|resume|score|collect|report|incident|human",
  "cell": {
    "experiment": "smoke",
    "benchmark": "pi",
    "method": "ours",
    "model": "default",
    "run_id": "r...",
    "attempt_id": "a01"
  },
  "status_before": "running_worker",
  "status_after": "failed",
  "alert": "A-BUDGET|null",
  "signal": {
    "status_mtime_age_sec": 1200,
    "log_bytes_delta": 0,
    "calls": 98,
    "max_calls": 100,
    "tokens": 118000,
    "max_tokens": 120000
  },
  "action": "terminate_and_mark_failed",
  "evidence": ["results/.../status.json", "results/.../logs/worker.log"],
  "note": "human-readable summary; never contains credentials"
}
```

## Alert codes

`A-LIVENESS`, `A-PROGRESS`, `A-BUDGET`, `A-PROVIDER`, `A-ENV`,
`A-ARTIFACT`, `A-ISOLATION`, `A-PROTOCOL`.

## Required integrity fields

When an incident involves research integrity, include:

```jsonc
{
  "integrity": {
    "hidden_field_markers": ["HIDDEN_MARKER_..."],
    "mainline_hash_before": "...",
    "mainline_hash_after": "...",
    "theta_hash_before": "...",
    "theta_hash_after": "...",
    "public_trace_path": "..."
  }
}
```

## Rotation

- Human log: one file per month (`ops-log-YYYY-MM.md`); keep the current month
  plus the previous month.
- JSONL: rotate daily; gzip after 7 days; keep 30 days.
- Never delete an entry that records a formal result, incident or human decision.

## Attempt model transcripts

- `gateway.jsonl` records native and controller call usage, status, finish reason
  and timing. `call_id` joins each new record to its full transport transcript.
- `logs/transport.jsonl` stores the actual upstream JSON request and response for
  each chat call, including native user and judge calls. HTTP authentication
  headers and route credentials are excluded.
- `logs/controller.jsonl` stores method model calls, planning events and RPC
  exception traces. Original benchmark dialogue/tool traces remain in native
  outputs and adapter `traces/` files.
- Existing attempts retain their original logging coverage. The full transport
  transcript starts with workers launched after this logging change.
