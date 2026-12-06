# Pi-Bench integration

```
Benchmark: Pi-Bench | Commit: 4f545be5d289b28ff022d2904d455007358ed3b7
Upstream Hook: src/channels/test.py (TestChannel) -> src/runner/runner.py; src/agent loop / NanoBot AgentLoop
Original Signature: BaseChannel.send/reset/wait_for_reply; LLMProvider.chat(messages, tools)
Decision Boundary: Provider Wrapper (NanoBot AgentLoop, AppWorld/file tools, /new preserved)
Visible Inputs: public user/assistant/tool messages, tool definitions, workspace reference
Legal Outputs: ask | respond | tool; diagnostics optional
State Lifecycle: initialize per task; finish at task boundary; method z persists per user
Eval Reads: native traces, workspace artifacts, PROC and COMP result files
```

## Hook

`adapters/pi.py` wraps NanoBot's `LLMProvider`. The official `TestChannel` is
still the runner-facing channel; the adapter's in-process channel is used when
the container boundary makes a custom provider easier. This is recorded as an
integration deviation, not a change to the native runner.

## Isolation

- `restrict_to_workspace: true`.
- The method receives no hidden intents, rubric, future tasks or judge traces.
- `first_learned_by` (`inferred` / `ask` / `proactive_disclosure`) and
  `learned_at_turn` are recorded in the Pi trace.

## First-version blockers

- Docker image `zzzhr97/pi-bench:latest` and AppWorld services must be present.
- The container vs in-process channel decision must be exercised by a smoke;
  the adapter code supports the in-process path first.
- AppWorld bundle extraction makes the working tree dirty; `upstream.lock.json`
  records the bundle hash and a post-unpack tree hash placeholder.
