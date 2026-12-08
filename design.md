# I3Agent：IDEA 与工程规约

本文分为两部分。第一部分只定义研究概念、数学模型与模型限定；第二部分定义实现与实验工程。研究设计不等于已实现或已验证的结论。当前任务是四 baseline 的接入 smoke，ours/RSI 设计保留，但不属于本轮运行范围。

## 第一部分：IDEA

### I.1 问题与可观测边界

个人助手需要区分：历史偏好仍有效、偏好被持久修改、一次性例外、情境限定，以及证据不足。研究目标是让助手依据公开证据维护意图状态，并在直接行动、澄清与等待之间决策。

设情景为 \(s=(I,E,G)\)，其中 \(I\) 为公开历史和资料，\(E\) 为当前事件，\(G\) 为不可直接观测的真实目标。时刻 \(t\) 的公开信息为

\[
x_t=(I,E,H_t),\qquad H_t=\{(a_\tau,o_{\tau+1})\}_{\tau<t}.
\]

\(o\) 仅包含真实公开反馈。真实目标、未来反馈和评价标签不属于决策可见信息。

\[
a_t=\pi(x_t,M_t,z_t;\theta),\qquad a_t\in\mathcal A(x_t).
\]

\(\mathcal A\) 为环境允许的行动集合，可以包含澄清、回答、工具行动或等待。是否支持某类动作由情景决定。

### I.2 三类状态

- \(M_t\)：事实和历史偏好的记忆。
- \(z_t\)：当前策略对证据、适用范围和竞争解释的内部表示。
- \(\theta\)：控制检索、澄清和验证强度的策略参数。

三者语义分离：用户事实不直接当作策略参数；策略参数变化不等于用户偏好发生变化。

证据项定义为

\[
e_i=(v_i,S_i,\sigma_i,\rho_i,D_i),
\]

其中 \(v_i\) 为主张，\(S_i\) 为公开支持证据，\(\sigma_i\) 为适用范围，\(\rho_i\) 为修订关系，\(D_i\) 为依赖证据。可用性由支持、范围和修订共同决定：

\[
\operatorname{valid}(e_i,x_t)=
\operatorname{supported}(S_i,H_t)\land
\operatorname{inScope}(\sigma_i,x_t)\land
\neg\operatorname{superseded}(e_i,H_t).
\]

依赖失效需要向派生主张传播；一次性例外不能自动改写长期默认规则。

### I.3 多解释与行动选择

对同一公开历史保留多个解释，例如持久偏好、一次性例外、局部规则、撤回和未知。用有限加权解释集合表示：

\[
B_t=\{(g_j,w_j)\}_{j=1}^{K},\qquad
w_j\ge0,\quad\sum_jw_j=1.
\]

解释由公开证据更新：

\[
z_{t+1}=F(z_t,x_t,a_t,o_{t+1};\theta).
\]

\(w_j\) 是规划权重，不默认是校准后的真实后验概率。令 \(\widehat u(a,g_j)\) 为规划中的目标满足度估计，则

\[
V_t(a)=\sum_jw_j\widehat u(a,g_j)-c(a).
\]

对所有保留解释都可接受的候选行动，定义

\[
\mathcal A_{\rm robust}=\{a:\min_j\widehat u(a,g_j)\ge\eta\}.
\]

I3Agent 的候选策略优先考虑此类行动；不存在时，再比较直接行动与澄清的预期价值。该优先规则是方法设计，不构成普遍最优性保证。

### I.4 澄清价值与假想反馈

对于候选问题 \(q\)，用假想回复 \(y\) 近似信息带来的行动价值：

\[
V_t(q)=\mathbb E_{y\sim\widehat P(\cdot\mid q,x_t,B_t)}
\left[\max_aV_{t+1}(a\mid y)\right]-c(q).
\]

只有当问题带来的价值超过当前直接行动价值时，才选择澄清。问题可以区分一次性与持久变化、适用情境以及撤回与例外。

假想回复仅服务于内部估值，不能当作真实用户证据：

\[
\widehat y\notin H_t,\qquad
\widehat y\not\Rightarrow\text{用户事实被确认}.
\]

### I.5 概念流程

```mermaid
flowchart TD
    X[公开历史与当前事件] --> E[提取证据与来源]
    E --> S[判断范围、修订与依赖]
    S --> B[维护竞争性意图解释]
    B --> A[产生合法行动与澄清候选]
    A --> V[估计直接行动与澄清价值]
    V --> R{是否有跨解释可接受的行动}
    R -->|有| D[选择直接行动]
    R -->|无| Q[比较行动收益与澄清成本]
    Q --> D
    Q --> C[提出澄清]
    D --> O[获得真实公开反馈]
    C --> O
    O --> E
```

### I.6 RSI：有限策略校准

RSI 在这里指同一用户前序交互对策略的有限校准。参数空间包含确认阈值、问题上限、检索范围和验证强度：

\[
\theta=(\tau_{\rm confirm},n_{\rm question},k_{\rm retrieve},n_{\rm verify},\mathcal R).
\]

每个校准情景至多接受一项有公开证据支持的规则变化：

\[
\theta_{i+1}=U(\theta_i,\mathcal E_i),\qquad
\|\Delta\mathcal R_i\|_0\le1.
\]

校准结束后，对共同测试后缀冻结参数：

\[
\theta_i=\theta_k\quad(i>k).
\]

比较固定策略、校准后冻结策略、固定策略加等信息预算摘要，以区分策略变化与额外上下文的影响。这是有限工作流参数与规则的校准，不是模型权重训练，也不等同于开放式自我改写。

### I.7 模型限定与研究判据

- 只在有限解释集合、候选行动和计算预算内决策；估值与假想回复可能有误差。
- 公开信息相同而真实目标不同的情景，无法保证仅靠历史推断正确；需要澄清或保守行动。
- 记住证据不等于正确使用证据；最终成功也可能由重复追问补救。需要区分首次行动、最终完成、修订保持、澄清负担和证据支持程度。
- 范围识别、修订消歧与长期保持是待验证能力，不因为显式记录这些概念就自动成立。
- 历史受控文本偏好试验只提供研究动机，不证明真实工具环境中的收益。

## 第二部分：工程规约

### II.1 目录职责与代码边界

```text
I3Agent/
├── README.md                 工程导航与后续执行示例
├── AGENT.md                  编码/运维必须遵守的简明规则
├── design.md                 本文：IDEA 与工程规约
├── modify.md                 相对原 benchmark 的修改、理由、影响和待验项
├── methods/                  通用策略、Controller、RPC、模型网关、产物路径
├── adapters/                 四个原 benchmark 的 worker 与决策 hook
├── tools/                    Python 命令实现、验收、统计和监控
├── scripts/                  面向运维的 .sh 入口；windows/ 仅 PowerShell 兼容
├── config/                   模型、方法、benchmark、选样和实验配置
├── AGENT/                    当前 smoke 任务、16 格清单、统计报告
├── logs/                     进程/模型/诊断/调度/运维日志
├── results/                  配置快照、原生输出、真实轨迹、状态、评分和验收
├── tests/                    工程契约测试，不与 smoke 混称
├── Pi-Bench/                 原 benchmark 本地工作副本
├── VitaBench-2.0/             原 benchmark 本地工作副本
├── MemPABench/                原 benchmark 本地工作副本
├── LifeSim/                   原 benchmark 本地工作副本
├── vendor/                   锁定的 STITCH、embedding 等本地依赖
└── .venvs/                   独立的运行环境
```

四个原 benchmark 始终位于 I3Agent 根下；Mac 外层 `resource/benchmarks` 是原始资源来源，不是另一个运行工程。SLAI-PC 唯一项目是 `Projects/I3Agent`，旧 clone 位于 `Projects/backup`。不覆盖其他机器上的旧同名研究项目。

`methods/` 不直接导入四库；各 worker 在独立环境执行，通过公开 Observation/合法 Action 的 JSONL RPC 与 Controller 通信。隐藏目标、rubric、模拟器内部状态、未来任务与 Judge 标签不能进入 actor 的公开输入或策略状态。

### II.2 四基准的原生流程与接入

- **Pi-Bench**：Python 3.11+、NanoBot、Docker/AppWorld；原入口 `pibench`。Provider 包装保留 TestChannel、AgentLoop、`/new`、workspace 与 AppWorld/文件工具；保留 PROC/COMP。`restrict_to_workspace=true`，记录偏好获得方式与回合。任务依赖沿原 `episode.yaml`，不能按编号重排。
- **VitaBench 2.0**：Python 3.10+；原入口 `vita run --domain personalization`。助手决策 hook 保留工具格式、reset、原用户模拟、`process_interactions` 和原生 evaluator/聚合。真实公开交互与预设 interactions 分开。当前单 case smoke 在 adapter 选原始 subtask 深拷贝，不改原文件与 case 字段，记录 ID/hash；完整实验不启用该选项。
- **MemPABench**：Python 3.12、uv、POSIX；原 `run`/`score` 与 RecordingPA/AgentLoop、IX_*、world tools 保留。完整实验主线 commit，probe checkpoint→read_only/skip_consolidation→restore/discard，probe 并发 1。单会话 smoke 不要求 probe；不能把缺少 probe 的运行说成机制验收。
- **LifeSim**：原项目 Python 3.10 起；I3Agent 共享契约使用 typing.NotRequired，因此接入 worker 需 Python 3.11+，原依赖兼容另验、原 ConversationSimulator/UserAgent 与 eval→metric；AssistantBridge 返回 intent/reply，过滤隐藏 intent/sub_intents。profile memory 开启，key-info memory 关闭；原 2 rounds。原生 sim_log 是 evaluator 输入，放 results/native，不和 worker stdout 混淆。

固定原 upstream commits 与数据版本，见 `config/upstream.lock.json`；TO_FILL 明确为待核验。记录镜像 digest、post-unpack hash、embedding hash。STITCH official 使用锁定官方代码与 embedding，缺失即 blocked；不能静默换成 `stitch.py` 的 adapted 版本。

### II.3 当前只做 16 格单 case smoke

当前必跑方法仅 `stateforge / voi / revoir / stitch_official`；ours 不在本轮，native 仅可选诊断。任务清单唯一来源为 `AGENT/smoke2_matrix.json`，操作说明为 `AGENT/smoke-test2.md`。

- Pi：`researcher_task_001`；无前置依赖；max_turns=30、tool_iterations=20。
- Vita：`U010122 / sub_U010122_1`；rewrite、trajectory、max_steps=50；保留其原 case 内历史，不扩为十子任务用户。
- LifeSim：`event_childcare_154910448` 第 1 event，2 rounds。
- MemPA：`user_a / acc_001`，acc-range=1-1，nanobot_file_memory，score=false。

每个 baseline 分别真实完成该 case。正常终止、实际调用链与原产物可读、适用的原评测执行且可解析即可；奖励为 0 不等于接入失败。不得用导入、静态检查、HTTP 200、ours/native 或云端结果替代本机 baseline 证据。

不要求本轮验证跨事件记忆、修订保持、probe/演化或科研效果。MemPA 全量 scorer 要完整时间线，其 full score 不属于单 case smoke。不得为了降低成本篡改评分器或关闭 baseline 核心机制。

### II.4 配置与环境

配置优先级按实际合并顺序：CLI > experiment > method > benchmark > model > protocol。`tools/run_one.py` 保存最终 worker_config 与 config_digest；配置及外层预算实际生效值须可追溯，不只记录 CLI 声明。

模型 actor/user 为 Qwen3.5-9B，context 65536；Judge/live_judge 继续 DeepSeek economy。思考/非思考、推理后端与有效采样配置分别记录。并发 4 是上限，不能当作每请求拥有 65536 上下文的证明；LM Studio 实际 slot 未确认前按单推理 cell。

WSL2 Ubuntu 已安装，但 Docker/AppWorld、POSIX 依赖、Linux venv 与模型网络仍须运维实际核验。Windows 与 Linux 环境分开；WSL 不执行 Windows venv 充当 Linux 环境。endpoint、凭据、本机 worker_python 放 ignored local 配置；禁止将 DPAPI 当 Linux 可直接读取的 secret。不得输出明文 key。

Mac 禁止实验；当前 SLAI-PC 也暂停新运行。本次只整理代码/文档并 Git 同步，不启动实验、测试、模型服务或调度任务；后续运维恢复后可以自行 debug、记录修改并用新 run 重试。暂不重启 Windows、不干扰其他服务。

### II.5 scripts 与 tools

`scripts/` 主要提供 Bash 入口：公共根路径/Python 环境/调度日志统一在 common.sh，具体逻辑放 tools 或功能模块。Windows 特有入口只放 scripts/windows；不把命令实现、监控器或启动器放 AGENT。

run_one/run_matrix 默认 plan-only；显式 --execute 才启动 worker。当前暂停期间连计划生成、检查器和统计脚本也不代替用户执行。模板命令是给后续运维的，不是已验证可运行的承诺。

配置传参数，避免在脚本中硬编码数据、模型或 secret。记录开始/结束、exit code、耗时与机器；命令行不传明文凭据。中断重跑新 run/attempt，保留失败现场。现有 Windows timeout 只 kill launcher 的风险仍待修复，必须只清理本次 owned 进程树，不能杀模型服务或其他项目。

### II.6 logs 与 results 严格分离

两边使用同一 experiment/benchmark/method/model/run/attempt 键关联：

```text
logs/<experiment>/<benchmark>/<method>/<model>/<run>/attempts/aNN/
├── worker.log                 stdout/stderr、阶段和异常
├── controller.jsonl           内部决策与规划事件
├── transport.jsonl            模型传输审计
├── gateway.jsonl              调用 usage、耗时、角色与错误
└── checks.log                 验收器 stdout/stderr

results/<experiment>/<benchmark>/<method>/<model>/<run>/
├── manifest.json              commit/配置摘要、cases、上游锁定、日志路径
├── summary.json               收集后生成的 attempt 汇总
└── attempts/aNN/
    ├── worker_config.json     最终执行配置
    ├── command.json           worker argv/cwd
    ├── selection.json         原 case 的选样与 hash（适用时）
    ├── native/                原 benchmark 结果及其评分输入
    ├── traces/                实际公开对话、执行动作、工具返回
    ├── state/                 策略状态、theta、branch/checkpoint 证据
    ├── scores.json            适用的原生评分
    ├── checks.json            验收结论、断言、证据、失败原因
    ├── worker_result.json     worker 返回
    └── status.json            原子阶段状态
```

logs/dispatch 存 shell/Windows 调度输出；logs/operations.md 存简短运维记录；logs/audits 保存明确标为历史的审阅快照。原 benchmark 自己名为 logs 的文件若是评测输入/真实会话产物，归 results/native，保留原内部层级和解析逻辑。

历史 attempt 不搬、不改。`methods/artifacts.py` 优先读取旧 attempt/logs、旧 gateway.jsonl；新运行写根 logs，checker/monitor/accounting 同时理解新旧布局。同步代码不表示旧结果已由新版本回归。

### II.7 验收、统计和报告

LifeSim/Vita 使用 tools 中的原生解析/分数核对器；Vita smoke 按选中的一个原 subtask 核对 coverage，完整实验仍按原完整用户。Pi 检查真实工具、原产物与 PROC/COMP；MemPA 本轮检查单会话、IX_* 和产物。Pi/MemPA 统一验收器仍待实际完善；不能手填 passed。

状态至少区分 not_started、blocked、running、completed、failed、interrupted、unverified；completed 不自动等于验收通过。汇总保留所有 attempts，选择 latest_successful，逻辑样本去重键包含 run/benchmark/method/model/user/case/repeat/variant。冻结轨迹复评不重复计交互样本。

统计从 logs/gateway 及历史结果日志读取，不因搬目录重复计数。按 benchmark/method/model/mode/role/stage 分项；远程 Judge 与本地 Qwen token 分列，reasoning/cache 子集不重复累加，usage 缺失写 unknown；失败、重试、调试成本单列。四小时是阶段目标，不是删格条件。

`AGENT/min_stat.md` 放面向负责人的简报；机器明细放 `results/accounting/`。当前报告是历史快照，不能当新版 16 格单 case 的实测；后续分别估算当前 smoke、科研 subset、全部实验，给实测来源和低/基准/高范围。配置缺失的 E7 不记零预算。

运维完成后写 `AGENT/smoke2_result.md`，逐格列本机 commit、mode、case、run/attempt、原生结果、checks、耗时和未完成原因。日志与原始轨迹默认不进 Git；固定的少量历史快照和 accounting 参考 JSON 是已跟踪例外。

### II.8 后续科研实验：不属于当前 smoke

保留原配置用于后续研究，不能混入当前 smoke 必做范围：

- 原完整 E0：native+四 baseline+ours × 四库，共 24 格。Pi 001/004/006 依赖链；Vita U010122 完整十子任务；LifeSim 两事件；MemPA 1-15 probe/演化，并另 native 1-108 完整评分。
- Subset：Pi 四测试 persona（researcher/Financier/marketer/pharmacist）各按原 episode 前六项；Vita 八用户 U010122/A891207/B471882/B865629/D975700/F360923/J681677/K585155；LifeSim 八类各一用户十事件；MemPA user_a 完整时间线。精确 ID 见 config/cases，配置与历史统计口径冲突须列出，不能盲用旧五 persona 预算。
- Main：Pi 四 persona 各二十任务；Vita 排除 U202619 后 55 用户；LifeSim 标准 24 用户、240 events，排除 long_horizon 重复 ID 冲突；MemPA user_a/user_c/user_d 逐用户报告，不对极少用户宣称显著性。
- E2 历史扰动：Vita sub_U010122_8，original/scope/correction/irrelevant/rejected，真实可见通道注入与成对比较。
- E3 偏好突变：Vita sub_8→sub_9，keep/once/persistent；MemPA pre_01→evolv_01→fin_08 为另组自然变化，不能与前者挤为同一试验。
- E4 交互决策：Pi researcher_task_002 的冻结前缀 ask/act 分支；MemPA fin_09/fin_23 的 send/suppress 分支；原 ID@条件，单独报告变体，不混原 leaderboard。
- RSI：固定、更新后冻结、固定加等 token 摘要三臂。Pi 前5/后15、Vita 前3/余下、LifeSim 前3/后7；k 曲线使用共同后缀，不能与主 RSI 混算。MemPA 缺 session accumulator，仍 blocked。
- 开发集：Pi law_trainee、Vita U202619、LifeSim event_childcare_37022754、MemPA user_b；不混入正式测试。E7 配置待补，不能声称已实现。

旧 pilot 为受控文本偏好实验，来源和评分与四库原生矩阵不同。它支持研究动机，不填入新结果表。ours.py 是旧 p3 冻结实现，不代表 IDEA 全部已经落地。机制 fixtures、MemPA RSI、Pi/MemPA 验收与本机环境缺项均需保留待办证据。

### II.9 变更与文档维护

基准 hook、选样、模型参数兼容与输出格式变化追加根 modify.md，说明原因、影响、是否改变原始语义、验证证据或尚未验证状态。复杂逻辑注释解释约束与原因，不复制函数逐行行为。

README 负责依赖、安装、全部实验入口与实现状态；design 是设计与详细规约；AGENT.md 是短规则入口；AGENT 只保留当前交接任务/结果，不建立重复 handbook/schema/runbook。旧文档从 Git 历史追溯，不在活跃目录反复留副本。

参考来源：既有 Notion 研究记录与原工程规约，以及本地参考项目 rad_gym_final 的 shell 启动/功能模块分离。参考其组织方式，不复制其训练、模型和评测参数。原项目来源与具体接入版本见 modify.md、config/upstream.lock.json。
