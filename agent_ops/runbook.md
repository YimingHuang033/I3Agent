# Ops runbook

All commands run from the repository root (the DPSK worktree). Start with a dry
run: `run_one.py` defaults to plan-only and writes `manifest.json`,
`worker_config.json` and `command.json` without starting a benchmark.

## 0. Preflight

```bash
python scripts/check_env.py
python scripts/bootstrap_benchmarks.sh        # only if checkouts are missing
python scripts/select_cases.py --benchmark all
```

`check_env.py` reports `blocked` for missing Docker/model/embedding/STITCH.
Do not launch a cell with a blocked dependency; write a `blocked` attempt.

## 1. Smoke

### Pi-Bench

```bash
python scripts/run_one.py --experiment smoke --benchmark pi --method native --model default --run-id smoke_pi_native
python scripts/run_one.py --experiment smoke --benchmark pi --method ours --model default --run-id smoke_pi_ours
# add --execute only after the plan looks right
```

### VitaBench

```bash
python scripts/run_one.py --experiment smoke --benchmark vita --method native --model default --run-id smoke_vita_native
python scripts/run_one.py --experiment smoke --benchmark vita --method ours --model default --run-id smoke_vita_ours
```

### LifeSim

```bash
python scripts/run_one.py --experiment smoke --benchmark lifesim --method native --model default --run-id smoke_lifesim_native
python scripts/run_one.py --experiment smoke --benchmark lifesim --method ours --model default --run-id smoke_lifesim_ours
```

### MemPABench

Interaction smoke (cheap; `acc 1-15`, `pre_01` only, no score):

```bash
python scripts/run_one.py --experiment smoke --benchmark mempa --method native --model default --run-id smoke_mempa_native
```

Full scoring smoke (one per benchmark, not per method):

```bash
python scripts/run_one.py --experiment smoke_full --benchmark mempa --method native --model default --run-id smoke_mempa_full
```

## 2. Subset / main

```bash
python scripts/run_matrix.py --experiment subset --benchmarks pi,vita,mempa,lifesim --methods native,ours
python scripts/run_matrix.py --experiment main --benchmarks pi --methods ours
```

For LifeSim/Pi personas, use the generated cells:

```bash
python scripts/run_matrix.py --experiment subset --benchmarks lifesim --methods ours
```

The matrix file `config/cases/lifesim_subset_cells.yaml` is the source for
per-sequence cells; edit `config/experiments/subset/matrix.yaml` to point at it
in a future version.

## 3. Score / collect / report

```bash
python scripts/collect.py --experiment smoke
python scripts/report.py --experiment smoke
```

If a worker finished but scoring failed, re-score from the same native artifact;
do not re-run the interaction. If the native artifact is missing, open a new
attempt.

## 4. Common failures

### `A-PROVIDER`: 429/5xx/timeout

- Check `logs/worker.log` and `usage.jsonl`.
- Retry the same command once (the benchmark may resume).
- After 3 failures, mark `blocked`; do not switch model silently.

### `A-BUDGET`

- Inspect `usage.jsonl` by role/stage.
- The case is failed at the budget limit. Do not raise the limit mid-run;
  record a new protocol/attempt if the human approves.

### `A-ARTIFACT`: evaluator did not read the trace

- Pi: confirm `native_outputs` and `native_traces` exist.
- Vita: confirm `data/simulations/<save_to>` exists and was copied.
- MemPA: confirm `run_plan.yaml` and the 33 probe dirs exist.
- LifeSim: confirm `logs/run/logs_0/sim_log.json` exists.
- Re-score from the same native artifact before re-running.

### `A-ISOLATION`: hidden field or probe hash

- Stop the cell immediately.
- Preserve the attempt directory.
- Write an incident entry with the field/path and the before/after hash.
- Ask a human; do not “fix” by deleting the trace.

### `A-ENV`: Docker/disk/port/credential

- Missing Docker image: `docker pull zzzhr97/pi-bench:latest` and pin digest.
- Missing credential: export the env var named in `config/models/default.yaml`;
  never write it to a file.
- Disk <20 GB: archive logs, pause MemPA full runs.
- Port collision: stop the second job; allocate a new port.

## 5. Resume

- Pi: use the native cached-repeat behavior; re-run the same command.
- Vita: re-run the same `--save-to` only if the native runner resumes; otherwise
  a new attempt.
- MemPA: repeat the original `mempabench run` command unchanged; completed steps
  are skipped. If a probe exhausted attempts, use the native
  `--not-applicable-exhausted` only with human approval.
- LifeSim: re-run from the same sequence; there is no native checkpoint, so a
  crash before `save` means a new attempt.

## 6. Do not

- Do not edit `results/*/manifest.json` or `summary.json` by hand.
- Do not change `cases`, `cases_file`, model, memory setting or budget in an
  existing attempt.
- Do not copy a score from one attempt into another.
- Do not run on the test set to tune a method.
