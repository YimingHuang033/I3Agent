# I3Agent autonomous-run operations plan

- **Owner of this plan**: agent operator (DPSK worktree)
- **Created by**: Claude Code (current session model: DeepSeek-Flash)
- **Created at**: 2026-12-06 23:20 CST
- **Scope**: E0–E7 runs in `docs/schema.md` and `design.md`
- **Status**: plan only; no run has been started

---

## 1. Objectives

1. Keep every experiment cell moving through a known state without silently
   changing the protocol.
2. Detect stalls, budget exhaustion, provider failures, probe isolation errors
   and artifact gaps before they become unusable results.
3. Recover by retrying only the failed stage (worker, score, collect), never by
   rewriting a successful attempt.
4. Leave an auditable log that ties every reported number to a run, attempt,
   case and native artifact.

## 2. Roles

| Role | Responsibility | May change protocol? |
| --- | --- | --- |
| Scheduler | Expands `run_matrix.py` into cell commands | No |
| Watcher | Polls status/usage/logs and emits alerts | No |
| Recovery agent | Retries, resumes, re-scores, opens new attempts | No |
| Reporter | Runs `collect.py` and `report.py` | No |
| Human operator | Approves blocked cells, credential changes, protocol changes | Yes |

The agent can be scheduler + watcher + recovery + reporter. It must stop and
ask a human when a decision changes the experiment.

## 3. Run lifecycle

```
planned
  -> queued
  -> running_worker
  -> evaluating
  -> collecting
  -> summarized
  -> reported

Any stage may become: blocked | failed | skipped
```

State is read from `results/<experiment>/<benchmark>/<method>/<model>/<run_id>/attempts/<attempt_id>/status.json`.
A stage is complete only after its artifact is atomically written.

## 4. Monitoring cadence

| Situation | Interval | Checks |
| --- | --- | --- |
| Active worker | every 5–10 min | process, status mtime, log growth, usage errors, wall clock |
| Active scoring/probe | every 10 min | probe count, score log, metrics files |
| Queue idle | every 30 min | pending cells, blocked cells, disk, credentials |
| Daily | once | aggregate report, failure taxonomy, cost, staleness |
| Incident | immediate | follow `runbook.md`, write incident entry |

Polling must be cheap and read-only. Do not run a benchmark inside the monitor.

## 5. Signals and thresholds

### 5.1 Liveness

| Signal | Healthy | Warning | Action |
| --- | --- | --- | --- |
| Worker process | alive | missing with `status=running` | inspect `logs/worker.log`; resume or new attempt |
| `status.json` mtime | < 15 min | 15–30 min | check log growth; if no growth, alert |
| `worker.log` size | growing | unchanged 20 min | inspect last 50 lines; possible model stall |
| Native output dir | growing | unchanged 30 min | inspect native runner/probe state |

### 5.2 Progress

| Benchmark | Progress signal | Expected shape |
| --- | --- | --- |
| Pi | task dirs under `native/outputs/<model>/<user>/` | one per task, ordered |
| Vita | subtask count in simulation JSON | equals requested user's subtasks |
| LifeSim | event logs / dialogue count | equals `n_events` per sequence |
| MemPA | `run_plan.yaml` steps, probe dirs, checkpoint count | 99 mainline + 33 probe at full range |

A progress signal that stops advancing for 2 intervals is a warning; 3
intervals is an incident.

### 5.3 Budget

| Signal | Threshold | Action |
| --- | --- | --- |
| `max_calls_per_case` | 90% | warn; 100% -> `failed` per protocol |
| `max_tokens_per_case` | 90% | warn; 100% -> `failed` |
| Wall clock | 80% of config | warn; 100% -> terminate and mark failed |
| Run-level cost | daily cap | pause queue; human approval |
| API error rate | > 10% over 15 min | inspect provider; retry once; then blocked |

Budget exhaustion is a **case failure**, not a silent truncation. The worker
must write the reason to `status.json` and `usage.jsonl`.

### 5.4 Environment

| Check | Warning | Action |
| --- | --- | --- |
| Docker daemon/image | missing | mark Pi/MemPA blocked |
| Disk free | < 20 GB | pause new MemPA full runs; archive logs |
| Memory | > 85% | reduce concurrency; do not kill a probe mid-branch |
| Port collision | duplicate | stop the second job; allocate a new port |
| Credential env | missing | blocked; never write a key to a log |
| Provider 5xx/429 | burst | retry with backoff; after 3 failures, blocked |

### 5.5 Research integrity

| Check | Pass condition |
| --- | --- |
| Hidden-field isolation | marked hidden field never appears in `traces/` or `state/` |
| MemPA probe isolation | mainline state hash before/after probe equal |
| RSI freeze | `theta_hash` constant for every test-suffix case |
| RSI evidence | every `evidence_event_ids` entry exists in the public trace |
| Equal-length summary | summary token count <= rule JSON token count |
| Dedupe | one logical sample counted once across retries/rescores |

Any integrity failure is an **incident**, not a retry. Preserve artifacts and
escalate.

## 6. Alert taxonomy

| Code | Meaning | First action |
| --- | --- | --- |
| `A-LIVENESS` | worker/status stalled | inspect log, retry once |
| `A-PROGRESS` | progress not advancing | inspect native artifact, resume |
| `A-BUDGET` | calls/tokens/time near/over limit | stop at limit, mark failed |
| `A-PROVIDER` | API 5xx/429/timeout | retry with backoff, then blocked |
| `A-ENV` | Docker/disk/port/credential | blocked; human |
| `A-ARTIFACT` | missing scores/checks/native file | re-score or re-collect |
| `A-ISOLATION` | hidden/probe/theta violation | stop; human |
| `A-PROTOCOL` | config/case hash changed | stop; human |

## 7. Escalation policy

1. **Automatic**: one bounded retry for transient liveness/provider failures.
2. **Automatic**: resume from the latest native checkpoint where the benchmark
   supports it (MemPA `run_with_resume`, Pi cached repeats).
3. **Automatic**: re-score from existing native artifacts; never re-interact.
4. **New attempt**: only when the previous attempt is unusable (crash before
   checkpoint, corrupted output). Keep the old attempt.
5. **Blocked**: missing dependency, protocol ambiguity, isolation failure.
6. **Human**: credential changes, test-set changes, baseline selection, any
   deletion, any claim of a formal result.

Never delete a run directory, native output or log to “clean up” a failure.
Archive it and start a new attempt.

## 8. Concurrency and scheduling

- One controller process per cell; one worker process per benchmark env.
- Global cap: `N_CPU` cells for LifeSim/Pi; MemPA full runs are serialized per
  host because the controller is stateful and probes need isolated state.
- MemPA `--probe-concurrency 1` in the first version.
- Do not run two cells that share the same `workspace/runs` root or Docker
  memory database.
- Pin provider rate limits; if 429s rise, reduce concurrency before retrying.

## 9. Credentials and data

- Credentials live only in environment variables referenced by
  `config/models/*.yaml` (`key_env`).
- The monitor may report “missing `ACTOR_API_KEY`”; it must never print the
  value.
- Native artifacts may contain user text; keep them in the local results tree.
- Do not upload results or traces anywhere without explicit human approval.

## 10. Artifacts and retention

| Path | Keep | Notes |
| --- | --- | --- |
| `results/.../attempts/.../native/` | until report sign-off | needed to re-score |
| `logs/worker.log` | 30 days | compress after 7 days |
| `usage.jsonl` | permanent | cost/audit |
| `traces/` | permanent for reported cells | may contain user text |
| `state/` | until report sign-off | RSI/probe audit |
| `agent_ops/logs/runtime/` | 30 days | monitor snapshots |
| Temporary caches (`chroma`, `workspace`) | per attempt | delete only after archiving |

## 11. Daily report

The reporter writes:

1. cells planned / started / completed / scored / reported / blocked / failed;
2. one row per cell with run, attempt, case count and native score file;
3. failure taxonomy counts by alert code;
4. cost by role/stage;
5. integrity checks and any incident;
6. next queue items and pending human decisions.

## 12. Agent loop (pseudocode)

```text
while queue not empty:
    cell = next_queued_cell()
    if not preflight(cell): mark_blocked(cell); continue
    launch(cell)
    while cell.running:
        snapshot = read_status_usage_logs(cell)
        alerts = evaluate(snapshot)
        if alerts: handle(alerts, cell)
        if cell.finished: break
        sleep(cadence)
    if cell.worker_ok:
        score(cell)
    if cell.score_ok:
        collect(cell)
    if cell.collect_ok:
        report(cell)
    write_ops_log(cell)
```

## 13. Stop conditions

Stop the whole queue and ask a human if any of these occurs:

- a hidden field appears in a public trace;
- a MemPA probe changes the mainline hash;
- `theta_hash` changes during the frozen test suffix;
- the case list or config digest differs from `manifest.json`;
- a credential is missing in a way that would require writing it to a file;
- a formal result is about to be reported without `checks.json`.

## 14. First-version limitations

- MemPA RSI is `blocked` until a session-boundary accumulator is added.
- Mechanism fixtures E2/E3/E4 are not constructed yet; their cells must be
  `blocked`, not silently skipped.
- The controller is a single stateful object; MemPA probe concurrency is 1.
- Runtime dependencies (Docker, model keys, embedding, STITCH vendor) are not
  provisioned in the current snapshot.
