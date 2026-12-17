# 历史 smoke 与研究实验口径

[返回 TECH](../../TECH.md) · 这里保留原工程参考资料。历史实验的机型、模型、资源和执行范围只适用于对应批次，实际任务以当前任务单和有效配置为准。

### II.3 历史 16 格单 case smoke

该矩阵的必跑方法仅 `stateforge / voi / revoir / stitch_official`；ours 不在本轮，native 仅可选诊断。任务清单唯一来源为 `doc/smoke2_matrix.json`，操作说明为 `doc/smoke-test2.md`。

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

`scripts/` 主要提供 Bash 入口：公共根路径/Python 环境/调度日志统一在 common.sh，具体逻辑放 tools 或功能模块。Windows 特有入口只放 scripts/windows；不把命令实现、监控器或启动器放 doc。

run_one/run_matrix 默认 plan-only；显式 --execute 才启动 worker。当前暂停期间连计划生成、检查器和统计脚本也不代替用户执行。模板命令是给后续运维的，不是已验证可运行的承诺。

配置传参数，避免在脚本中硬编码数据、模型或 secret。记录开始/结束、exit code、耗时与机器；命令行不传明文凭据。中断重跑新 run/attempt，保留失败现场。现有 Windows timeout 只 kill launcher 的风险仍待修复，必须只清理本次 owned 进程树，不能杀模型服务或其他项目。

### II.7 验收、统计和报告

LifeSim/Vita 使用 tools 中的原生解析/分数核对器；Vita smoke 按选中的一个原 subtask 核对 coverage，完整实验仍按原完整用户。Pi 检查真实工具、原产物与 PROC/COMP；MemPA 本轮检查单会话、IX_* 和产物。Pi/MemPA 统一验收器仍待实际完善；不能手填 passed。

状态至少区分 not_started、blocked、running、completed、failed、interrupted、unverified；completed 不自动等于验收通过。汇总保留所有 attempts，选择 latest_successful，逻辑样本去重键包含 run/benchmark/method/model/user/case/repeat/variant。冻结轨迹复评不重复计交互样本。

统计从 logs/gateway 及历史结果日志读取，不因搬目录重复计数。按 benchmark/method/model/mode/role/stage 分项；远程 Judge 与本地 Qwen token 分列，reasoning/cache 子集不重复累加，usage 缺失写 unknown；失败、重试、调试成本单列。四小时是阶段目标，不是删格条件。

`doc/min_stat.md` 放面向负责人的简报；机器明细放 `results/accounting/`。当前报告是历史快照，不能当新版 16 格单 case 的实测；后续分别估算当前 smoke、科研 subset、全部实验，给实测来源和低/基准/高范围。配置缺失的 E7 不记零预算。

运维完成后写 `doc/smoke2_result.md`，逐格列本机 commit、mode、case、run/attempt、原生结果、checks、耗时和未完成原因。日志与原始轨迹默认不进 Git；固定的少量历史快照和 accounting 参考 JSON 是已跟踪例外。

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
