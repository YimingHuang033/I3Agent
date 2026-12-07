# LifeSim integration

```
Benchmark: LifeSim | Commit: 44e3cb8fa26d296a9a29c663035ea7d2f7370272
Upstream Hook: src/agents/assistant_agent.py:AssistantAgent.respond
Original Signature: respond(input: str, event: dict, **kwargs) -> (intent, reply)
Decision Boundary: Assistant replacement via AssistantBridge; native UserAgent and 2-round setting preserved
Visible Inputs: dialogue_scene, public dialogue history; hidden intent/sub_intents filtered
Legal Outputs: ask | respond; diagnostics.intent required
State Lifecycle: initialize per event; finish per event; method z persists across events
Eval Reads: simulation logs; IR/IC explicit+implicit; NAT/COH/PA/EA/RR
```

## Hook

`adapters/lifesim.py` uses the old pilot's `AssistantBridge` shape: it calls the
controller for `(intent, reply)` and lets the native `ConversationSimulator`,
`UserAgent`, summarizer and evaluator run unchanged.

## Memory

- All arms use `use_profile_memory=True`, `use_key_info_memory=False`.
- `use_profile_memory=False` is **not** a strict no-memory control; the native
  code still generates, saves and uses the profile summary. A strict control
  needs an explicit ablate, not just this flag.

## First-version blockers

- `sentence-transformers` and `Qwen3-Embedding-0.6B` are required.
- The adapter runs one sequence per worker; use
  `config/cases/lifesim_subset_cells.yaml` / `lifesim_main_cells.yaml` for
  multi-user matrices.
- `long_horizon` is excluded from main experiments because of 119 duplicate ID
  conflicts; if enabled, use the 1,071 conflict-free IDs.

## Smoke verification

Run the worker environment Python with
`scripts/check_lifesim_smoke.py --attempt <attempt-directory>`.
The check uses the original parser and metric functions, verifies event coverage
and native-input provenance, rejects failed/truncated calls, recomputes scores,
and writes `checks.json` only after every check succeeds. Windows UTF-8 mode is
enabled automatically. Historical post-judge hashes are identified in the check
record and reconstructed using the original IC prompt.
