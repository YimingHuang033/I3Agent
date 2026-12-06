# MemPABench integration

```
Benchmark: MemPABench | Commit: 45dea874cc5cf9dad4bec5646cd2456eaab5bc3a
Upstream Hook: pa/agent/loop.py:AgentLoop._run_agent_loop; harness/pa_factory.py:RecordingPA
Original Signature: _run_agent_loop(initial_messages, ...); process_direct_message(user_message, session_key)
Decision Boundary: Provider wrapper; native IX_* contract and world tools preserved
Visible Inputs: native public messages, IX tool schemas, public tool returns
Legal Outputs: ask | respond | tool (IX_* settings via tool actions); wait maps to suppress
State Lifecycle: initialize per session; checkpoint/restore/discard per native probe; mainline commit
Eval Reads: probe transcripts, PSA/CS/PET/BRS/PRS, workspace and checkpoints
```

## Hook

`adapters/mempa_hook.py` wraps `AgentLoop._run_agent_loop`. It stores the
controller checkpoint in `session.metadata["i3agent"]`; the native checkpoint
clone carries it into probe branches. `RecordingPA.process_direct_message` is
the audited message boundary and must not be bypassed.

## Probe isolation

- Mainline: native `read_write`/`commit`.
- Probe: `read_only`, `skip_consolidation=True`, `discard`.
- `--probe-concurrency 1` in the first version because the controller is one
  stateful object.
- The adapter's disposable copy rewrites model transport URLs to the local
  gateway; it never edits the read-only snapshot.

## First-version blockers

- Full `99+33` scoring smoke takes roughly 21 hours (native session median);
  interaction smoke uses `--acc-range 1-15` and `score: false`.
- MemPA RSI is marked `blocked` in `config/experiments/rsi/mempa.yaml`: the
  first-version hook has no session-boundary update accumulator.
- `mem0`/`memos`/`simple_rag` require Docker services; the default is
  `nanobot_file_memory`.
