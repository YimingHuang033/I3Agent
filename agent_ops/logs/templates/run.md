## <YYYY-MM-DD HH:MM TZ> — <launch|retry|resume|score|collect|report>
- actor: <agent/human>
- cell: <experiment>/<benchmark>/<method>/<model>/<run_id>/<attempt_id>
- status before/after: <state> -> <state>
- signal: <status mtime, log delta, calls/tokens, probe count>
- action: <command or recovery action>
- evidence: <status.json / worker.log / usage.jsonl / checks.json>
- next: <next action>
