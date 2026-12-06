# Config and result schemas

## Config precedence

`CLI > experiment > benchmark > method > model > protocol/default`

`scripts/run_one.py` deep-merges YAML layers and resolves `${ENV_VAR}`
placeholders in model configs. Credentials are never written to files.

## `config/upstream.lock.json`

Required keys per benchmark: `commit`, data revision/hash or bundle hash,
submodule commits, Docker image digest (Pi), embedding model hash (LifeSim).
Use `TO_FILL` only for a field that has not been verified yet; `check_env.py`
reports it as a warning, not a silent success.

## `config/models/*.yaml`

```yaml
roles:
  actor: {provider, base_url, model, key_env, temperature, max_tokens, timeout, seed}
  user: {...}
  judge: {...}
  live_judge: {...}
  retrieval: {model_name, device, max_length}
```

## `config/benchmarks/<benchmark>.yaml`

```yaml
benchmark: pi|vita|mempa|lifesim
native_dir: <repo directory>
worker_python: .venvs/<benchmark>/bin/python
user: <default user/persona>
settings: <benchmark-specific free-form settings>
```

## `config/methods/<method>.yaml`

```yaml
method_id: stitch_official|stateforge|voi|revoir|ours
implementation: <source/provenance>
prompt_version: <string>
<method-specific knobs>
```

## `config/experiments/<experiment>/<benchmark>.yaml`

```yaml
experiment: smoke|smoke_full|subset|main|rsi|mechanisms
benchmark: pi|vita|mempa|lifesim
user: <user/persona>
cases: [<case id>...]          # or cases_file: config/cases/<file>.yaml
repeat_count: 1
rsi_enabled: false
settings: {rsi_calibration, calibration_cases, freeze_after_case, rsi_freeze, ...}
budget: {wall_timeout_seconds, max_calls_per_case, max_tokens_per_case}
```

## `results/.../manifest.json`

Snapshot of experiment/benchmark/method/model, run/attempt IDs, case list,
repeat count, budget, config digest and upstream lock summary.

## `results/.../attempts/<id>/`

- `worker_config.json`: exact worker payload.
- `command.json`: worker argv/cwd.
- `native/`: original benchmark artifacts.
- `logs/worker.log`: stdout/stderr and stage timestamps.
- `traces/<user>/<case>.jsonl`: public events.
- `state/<user>/`: `z`, `theta`, `theta_hash`, `summary.txt`, branch relations.
- `usage.jsonl`: role/stage/call_id token and wall-clock accounting.
- `checks.json`: check_id, command, exit_code, assertion, artifact_path, status,
  failure_reason.
- `status.json`: stage-level atomic status.
- `worker_result.json`: worker summary.

`summary.json` selects `latest_successful` by default. The logical sample
dedupe key is `(run_id, benchmark, method, model, user, case, repeat, variant)`.
