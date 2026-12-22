# I3Agent 相对原 benchmark 的修改

本文位于 doc/，集中记录接入边界和兼容修复。原仓库保留在根目录四个 benchmark 文件夹，接入代码在 adapters/；不修改原生评分定义、数据答案和用户模拟器。

## 主实验选样与检查（2026-12-17）

- main 从冻结清单展开 Pi 角色、Vita 用户、MemPA 人物和 LifeSim 序列。Vita 各用户独立进程，保留用户内部任务顺序，避免跨人复用策略状态。MemPA 同步 persona_id，LifeSim 同步 sequence_id。原生任务内容、模拟器和打分函数未改。
- 四个检查器增加 main 分支。Vita 禁止 smoke 子任务裁剪并检查调用异常，LifeSim 要求完整事件数，Pi 复用已有任务与轨迹检验。MemPA 增加 1–108、非占位步骤、原生指标交叉核验与 scores.json 归档。检查失败不能列作正式完成。
- 证据范围限于 SLAI-PC 本地 Qwen3.5 合成请求和配套清单核对。未运行原生 benchmark、正式校准或真实评分，原生检查器待实测。见 [对照规约](engineering/comparison.md)。

## 历史审阅与待验事项（2026-12-08）

- 用户明确这轮只做单 case 接入 smoke。Vita `smoke_subtask_ids: [sub_U010122_1]` 在 I3Agent adapter 包装原 `vita.run.get_tasks` 返回值，以深拷贝只保留该原始 subtask；用户 profile、case 内历史、原始 subtask 字段不改，原 native runner/orchestrator/evaluator 继续执行。finally 恢复 loader。原数据不写回，记录选样与原文件 hash。验收器按选中一个 case 核对 native coverage/reward/schema。未配置该字段的完整实验不受影响。当前未运行测试或实验。
- 本轮 MemPA 从 1-15 缩为 1-1，LifeSim 一事件，Pi task_001；不再把 probe/演化/跨事件机制验证混入 smoke。

- smoke2 当前仅 SLAI-PC 四基准×四 baseline 16 格；ours 排除，native 仅可选诊断；原 `run_one.py` 和 LifeSim/Vita 验收器仅识别 experiment=smoke，本次静态扩展 experiment 白名单到 smoke2/local-smoke2，不改原覆盖、解析、评分或聚合逻辑。遵守暂停要求，未运行测试或实验。

- 接收 SLAI-PC 提交 `34a972e` 及其工作区修复，保留真实运行证据。Vita 的原生 actor/user completion 上限为 4096；规划分阶段限制为 1024/2048/4096，JSON schema 约束数量；length 时仅抢救完整可解析 JSON 前缀并记录警告，必要时单次重试。这些属于 I3Agent/模型兼容调整，不能称为原 benchmark 默认参数。
- STITCH 修复 UTF-8、embedding 编码及 intent 诊断，仍使用固定 upstream；可导入不等于端到端通过。
- MemPA 运维修复会在 disposable native 副本中把非 UTF-8 文本按 GBK/GB18030 解码，并删除 AppleDouble/.DS_Store。该转换尚无通过证据：WSL 优先使用原始 UTF-8 upstream；需要转换时必须列出文件、编码及转换前后哈希并证明内容一致，禁止把这批失败尝试当通过。Windows shim 位于未跟踪 vendor/win_shims，不能成为 Linux 必需依赖。
- smoke2 仅测单 case：Pi task_001、MemPA 1-1、Vita sub_U010122_1；不改原生 evaluator。LifeSim smoke2 接入缩为第 1 event × 2 rounds；两事件记忆链仍为原 E0/扩展检查，不能声称单事件验证了跨事件持久化。详见 doc/smoke-test2.md。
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

- 仅 I3Agent 工程结构改变：Python 命令移 tools，公开入口为 scripts/*.sh；Windows PowerShell 位于 scripts/windows，原计划任务旧路径需后续重建。根 AGENT.md 定义规则，PRD.md 和 TECH.md 分别保存方法与工程规约，doc 集中设计与任务记录。参考 rad_gym_final 的组织方式，未复制其业务逻辑。
- 新 worker/controller/transport/gateway/check 输出写根 logs；manifest 记录 logs_dir。原生结果、真实轨迹、评分和验收仍写 results。历史 attempt/logs 与 gateway 保持原位，读路径通过 methods/artifacts.py 兼容。
- LifeSim 原 sim_log 属于原 evaluator 输入，移新 attempt 的 native/lifesim 原层级；仍调用原 get_eval_dataset/eval/metric，checker 对历史路径保留兼容。不改原 benchmark 源文件、算法、工具或评分定义。
- 当前用户禁止运行：本次未执行测试、脚本、模型调用或真实 smoke。重构后的运行、WSL 环境与 Pi/MemPA 验收仍由后续运维验证；不得把本次静态修改称为跑通。

## 本机单 case smoke 实跑后的接入修复（2026-12-08，local-smoke2）

本轮按用户授权实际运行了本机 Qwen；以下修改由真实失败暴露，原 benchmark 数据、用户模拟器、评分定义与聚合未改。

- `methods/policy.py`：StateForge/STITCH 的单动作生成改为 `json_schema` 枚举 `Observation.capabilities`，要求非空 `text`，LifeSim 下要求 `diagnostics.intent`。原因：0.8B 会输出未提供的 `wait` 或空文本，原一次修复仍重复同一错误。影响仅限动作格式约束；合法性检查仍在 `validate_action`。
- `methods/voi.py`：`diagnostics.intent` 不再只给 ask，所有被选动作都补当前最高权重假设。原因：LifeSim 的原生 hook 对 respond 也要求 intent。REVOIR 继承同一路径。
- `methods/policy.py` 的 ACTION_SCHEMA 追加“原生系统若有结束 token，且请求已满足时原样写入 text”。原因：Vita 只在 assistant 文本含 `###STOP###` 时以 agent_stop 结束；0.8B 会持续调用工具直到 max_steps（原生按 premature 给 0，且不触发 judge）。该句不指定具体 token。
- `methods/core.py`：JSON 截断后的严格重试把指令并入已有首条 system，而不是再插一条 system。原因：Qwen chat template 拒绝第二条 system（HTTP 400）；真实暴露于 MemPA 与 Pi 的收尾记忆整理。
- `methods/gateway.py`：新增 `/v1/models` 列表（MemPABench preflight 必须先确认模型被服务）与 SSE 流式转发（MemPABench judge 只走 streaming）；统一凭据解析。流式调用仍逐条写 `gateway_call`，含 usage/finish/错误。
- `adapters/mempa.py`（仅 Windows 本机兼容，Linux 仍走原生）：用 Win32 `GetProcessTimes` 替代 POSIX `ps`；把 `httpx.Timeout` 桥接到 SDK 使用的 `httpx2.Timeout`；设置 `MEMPA_JUDGE_PIN` 说明固定网关；Windows 无法对目录 fsync，跳过热日志的父目录 fsync（文件本身仍 flush）。MemPA 的 ledger 才是通过依据，worker exit 0 不够。
- `adapters/pi.py`：选择的任务在原始 `task.yaml` 中确无 checklist objectives 时，允许原生 evaluator 跳过 COMP 并记录 `checklist_not_applicable`；PROC 仍必须为每个选中任务产出结果，有 checklist 的任务缺失仍失败。原因：`researcher_task_001` 原始数据没有 objectives，原实现把它误判为评测缺失。
- 新增 `tools/check_pi_smoke.py`、`tools/check_mempa_smoke.py`；`tools/run_one.py` 对 pi/mempa 也执行对应 checker。Pi checker 要求 native 任务非 ERROR/TIMEOUT、分数文件与轨迹可读、无 RPC/HTTP/截断错误；MemPA checker 要求 ledger 每步 completed、transcript 非空、judge 调用 200 且有 usage。
- 未测/边界：9B 仅作 native user 角色或本机高难 case 的 actor，LM Studio 同时加载 0.8B(131072/parallel2) 与 9B(65536/parallel2)；Windows 长路径通过缩短 experiment run id 与 model id 规避，未改系统 LongPaths 注册表。MemPA 仍是 `nanobot_file_memory`、score=false，不声称 full score。
- `methods/policy.py` 的动作 schema 进一步要求工具环境中的 `name` 属于 Observation.tools，并在 prompt 附上每个工具的 required 参数；`methods/base.py` 按工具 parameters 校验未知/缺失参数，失败进入一次 repair，避免把坏参数送进原生工具导致 TypeError。
- `methods/core.py` 新增 `normalize_messages`（仅在 `strict_chat_template: true` 的本机 profile 开启）：把迟到 system 合并到首条，并在没有 user turn 时补一条 “Continue the task.”，用于 MemPA/Pi 内部收尾调用；远程模型不受影响。
- `adapters/vita.py` 新增 `native_stop_guard`，只在 `config/experiments/local-smoke2/vita.yaml` 开启：当动作是 respond、已有 tool 结果、文本足够长且不含问号时，自动补原生 `###STOP###`。这是本机 smoke 的协议完成保护，完整实验默认关闭；不改变原生 evaluator。
- `tools/token_stats.py` 增加 per-run `wall_sec`/`wall_min`（来自 status.json），并支持 `--results-root logs/<experiment>` 只统计单个实验；预测表对缺失字段容错，不把 unknown 当 0 写入通过结论。

### Qwen4 v1

新增独立 FP8 模型、按卡分配的 12 小时窗口、原生种子与显式每组配置。Vita v1 在选择的子任务前切换助手调用计数，同时保留 tokens 台账；E2 在目标题公开历史加入指定用户发言，E3 仅在受控诊断合并相邻配送目录并在同一会话接续第二个请求，另存双步地址结果。常规主表沿用原生评分和工具，未启用 smoke 自动停止。实际 H100 吞吐、复合案例的双人语义核验及远程评分仍须在开发窗口验证。

Pi 的同一用户序列可含有检查清单和无清单的任务。按原生逐题输出核对适用题号、评分脚本和主动性覆盖，保留原生分数。已核对原始格式，待 H100 开发批执行验证。

## 2026-12-16 · 三部分策略与目录迁移

- 原 AGENT 目录改为 doc，保留根 AGENT.md。设计、变更、矩阵、任务和简报统一从 doc 访问。更新报告生成器、Windows 提示和调度文档路径，历史 logs、results 保留原样。
- 新增 ours_full 与 ours_partial，共用四个现有 adapter。保持原生任务、工具、用户模拟与评测器不变。MemPA 的 native_messages 只在新方法的内部视图中移除。旧 ours 和既有实验默认列表不变。
- 测试分 unit、e2e、regressive。离线控制器用例与原生 benchmark 的运行证据分开记录。新方法尚未做原生实验。

## 2026-12-17 运行兼容性与验收

依据 [SLAI-PC 历史记录](engineering/slai-pause.md) 统一 LM Studio 工具选择与聊天模板处理，补充动作修复回滚、四库连通检查证据核验和 Qwen4 窗口恢复约束。保留原库数据、评分逻辑与已产生的结果。暂停期间没有重跑。

## 2026-12-18 并发与 MemPA 诊断

- 同卡 LifeSim 限制每个进程的 OpenMP、BLAS、Torch 和检索线程。未修改原生事件、检索模型和判分。
- MemPA 原生计划目录中的 checkpoints 不作为独立 run。强制工具选择收紧至本轮原生指定函数，参数由当前 Actor 生成。Qwen3.8 的 live Judge 超时下限 180 秒，原生可恢复错误允许一次重试。单步连通验证仅限显式 development、score=false、acc_range=1-1。
- 队列用进程锁和心跳。过期标记必须核实对应作业退出后才可归档。失败保留原 attempt，以 --retry-failed 触发新编号。任务默认限时 39,600 秒，窗口最后十分钟停领。禁止用旧版诊断成绩填正式表。

## 12 月 22 日 · E1 主实验恢复

- 将现场 Pi 任务边界、反馈记录和控制器恢复逻辑同步到代码库。Pi 两种通道都在原生 set_runtime_identity 绑定任务号，相同任务重连不重置预算。避免所有题误用 setup 计数。结构化重试扩大输出预算但不绕过硬上限。Qwen38 上游请求先于本地 RPC 到期。
- STITCH 按卡共用常驻嵌入服务，缓存仅存文本哈希与归一化向量。保持官方六阶段算法、证据、权重和判分。上下文检索与事件标注分别记录开始、耗时和结束状态，超过无进展限制或总预算则中止本次失败链。REVOIR 保持预测和得分公式，对两个独立假设并行计算后按原序汇总。以上会改变运行时与部分采样顺序，存量和新版本需分开标注。
- 首次快照经原生 checks、种子、样本、worker 状态与方法核对，排除未停止的旧进程后生成新 run。监控器沿真实 results 路径定位日志，同时观察 STITCH 管线。历史 attempt 保留，不将旧 running 标志计入新任务。
- 云端 8 vCPU 离线环境 96 项测试通过。两条固定输入在旧进程和新服务上得到相同的 1024 维向量。6 个独立网关并发发起 12 条文本，合并为 7 条实际编码。该核验不代表模型全链评分成功。
