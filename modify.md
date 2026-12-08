# I3Agent 相对原 benchmark 的修改

本文与根 README.md 同级，集中记录接入边界和兼容修复。原仓库保留在根目录四个 benchmark 文件夹，接入代码在 adapters/；不修改原生评分定义、数据答案和用户模拟器。

## 本次审阅与待验事项（2026-12-08）

- 用户明确这轮只做单 case 接入 smoke。Vita `smoke_subtask_ids: [sub_U010122_1]` 在 I3Agent adapter 包装原 `vita.run.get_tasks` 返回值，以深拷贝只保留该原始 subtask；用户 profile、case 内历史、原始 subtask 字段不改，原 native runner/orchestrator/evaluator 继续执行。finally 恢复 loader。原数据不写回，记录选样与原文件 hash。验收器按选中一个 case 核对 native coverage/reward/schema。未配置该字段的完整实验不受影响。当前未运行测试或实验。
- 本轮 MemPA 从 1-15 缩为 1-1，LifeSim 一事件，Pi task_001；不再把 probe/演化/跨事件机制验证混入 smoke。

- smoke2 当前仅 SLAI-PC 四基准×四 baseline 16 格；ours 排除，native 仅可选诊断；原 `run_one.py` 和 LifeSim/Vita 验收器仅识别 experiment=smoke，本次静态扩展 experiment 白名单到 smoke2/local-smoke2，不改原覆盖、解析、评分或聚合逻辑。遵守暂停要求，未运行测试或实验。

- 接收 SLAI-PC 提交 `34a972e` 及其工作区修复，保留真实运行证据。Vita 的原生 actor/user completion 上限为 4096；规划分阶段限制为 1024/2048/4096，JSON schema 约束数量；length 时仅抢救完整可解析 JSON 前缀并记录警告，必要时单次重试。这些属于 I3Agent/模型兼容调整，不能称为原 benchmark 默认参数。
- STITCH 修复 UTF-8、embedding 编码及 intent 诊断，仍使用固定 upstream；可导入不等于端到端通过。
- MemPA 运维修复会在 disposable native 副本中把非 UTF-8 文本按 GBK/GB18030 解码，并删除 AppleDouble/.DS_Store。该转换尚无通过证据：WSL 优先使用原始 UTF-8 upstream；需要转换时必须列出文件、编码及转换前后哈希并证明内容一致，禁止把这批失败尝试当通过。Windows shim 位于未跟踪 vendor/win_shims，不能成为 Linux 必需依赖。
- smoke2 仅测单 case：Pi task_001、MemPA 1-1、Vita sub_U010122_1；不改原生 evaluator。LifeSim smoke2 接入缩为第 1 event × 2 rounds；两事件记忆链仍为原 E0/扩展检查，不能声称单事件验证了跨事件持久化。详见 AGENT/smoke-test2.md。
- Pi/MemPA 标准 checks/scores、WSL 环境、原工具链仍待运维实际验收；本次没有执行测试或实验。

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
`tools/check_lifesim_smoke.py --attempt <attempt-directory>`.
The check uses the original parser and metric functions, verifies event coverage
and native-input provenance, rejects failed/truncated calls, recomputes scores,
and writes `checks.json` only after every check succeeds. Windows UTF-8 mode is
enabled automatically. Historical post-judge hashes are identified in the check
record and reconstructed using the original IC prompt.


---

# VitaBench 2.0 integration

```
Benchmark: VitaBench 2.0 | Commit: f60169e89f30499cb7883f3dad76bd03facc908d
Upstream Hook: src/vita/agent/personalization_agent.py:PersonalizationAgent.generate_next_message
Original Signature: (ValidAgentInputMessage, LLMAgentState) -> (AssistantMessage, LLMAgentState)
Decision Boundary: Assistant subclass replacement; tools/reset/process_interactions preserved
Visible Inputs: system prompt (including native memory), public messages, tool schemas, profile schema
Legal Outputs: ask | respond | tool
State Lifecycle: initialize at set_current_instruction boundary; finish at subtask boundary
Eval Reads: data/simulations JSON, per-subtask reward, user-level aggregation
```

## Hook

`adapters/vita.py` patches `generate_next_message` and
`set_current_instruction`. The latter is the stable subtask boundary; it calls
`finish` for the previous case and `initialize` for the next.

## Memory and feedback

- Native `memory_type=rewrite` for all main arms; `null` is a diagnostic and
  `groundtruth` is oracle-only.
- `process_interactions` is untouched: the native memory update still consumes
  the dataset's preset `interactions`.
- A separate trace collector records the actual public user/assistant/tool
  messages for RSI. It never merges them with preset interactions.

## First-version blockers

- `src/vita/models.yaml` is not checked in; run
  `cp src/vita/models.yaml.example src/vita/models.yaml`.
- For full gateway metering, set `VITA_MODEL_CONFIG_PATH` to a models.yaml whose
  `default.base_url` is the controller gateway URL. The first version leaves the
  native file as-is, so Vita's native user/judge calls are not gateway-metered.
- RSI calibration case IDs are `U010122_sub01`, `..._sub02`, etc., generated by
  `set_current_instruction` order.
- E2/E3 perturbation injection is not implemented; see
  `config/experiments/mechanisms/`.


---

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


---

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

## Shell 入口、日志分离与文档结构（2026-12-08）

- 仅 I3Agent 工程结构改变：Python 命令移 tools，公开入口为 scripts/*.sh；Windows PowerShell 位于 scripts/windows，原计划任务旧路径需后续重建。根 AGENT.md 定义规则，design.md 分 IDEA/工程规约，AGENT 仅保留当前任务/报告。参考 rad_gym_final 的组织方式，未复制其业务逻辑。
- 新 worker/controller/transport/gateway/check 输出写根 logs；manifest 记录 logs_dir。原生结果、真实轨迹、评分和验收仍写 results。历史 attempt/logs 与 gateway 保持原位，读路径通过 methods/artifacts.py 兼容。
- LifeSim 原 sim_log 属于原 evaluator 输入，移新 attempt 的 native/lifesim 原层级；仍调用原 get_eval_dataset/eval/metric，checker 对历史路径保留兼容。不改原 benchmark 源文件、算法、工具或评分定义。
- 当前用户禁止运行：本次未执行测试、脚本、模型调用或真实 smoke。重构后的运行、WSL 环境与 Pi/MemPA 验收仍由后续运维验证；不得把本次静态修改称为跑通。
