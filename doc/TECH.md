# I3Agent 工程规约

I3Agent 让四个原生环境共用同一套助手决策。环境负责出题、模拟用户、执行工具、决定何时停止并给出评分。控制器每次只回答一个问题——根据此刻可见的信息，助手下一步做什么？

[方法目标和行为验收](PRD.md) · [四库逐步运行设计](engineering/bench-runs.md) · [策略配置](engineering/strategies.md) · [代码和产物索引](engineering/reference/layout.md)

[Figma 单张全景图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=9-3)

## 1. 先确定一次运行的边界

**一个 run 固定一套实验条件。** 实验、环境、方法、模型以及 run ID 一起定位一组结果。一个 run 可以包含同一用户的多个任务。某次尝试超时后，用新 attempt 保留原始证据。更换模型、策略组合、数据范围或实验条件时，换 run ID。相同轨迹交给不同评审模型复评时保留原轨迹标识，避免多算一次交互。

|层次|何时进入|何时结束|排查入口|
|---|---|---|---|
|run|解析实验与选样|汇总各次尝试|manifest.json|
|attempt|获得本次目录锁|worker 退出，完成适用检查|command.json、status.json|
|会话|环境初始化任务或恢复快照|任务切换、事件结束或保存会话|各库的原生记录|
|turn|接收一次公开观察|交回一个合法动作|controller.jsonl 与原生消息|
|内部推理|取证、修订、估值或修复|继续推理或选定动作|gateway.jsonl、transport.jsonl|

同一次用户发言可以触发多次工具调用。每次工具结果都可能带来新的观察。一次观察内部又可能多次调用模型。统计交互轮数时以环境原生记录为准，统计成本时按网关实际请求计数。

## 2. 从命令到 worker

### 2.1 配置怎样生效

从 [scripts/run_one.sh](../scripts/run_one.sh) 进入 [tools/run_one.py](../tools/run_one.py)。批量入口 [run_matrix.py](../tools/run_matrix.py) 展开组合，单格仍由 run_one 管理。排查某一格先找单格命令，再反查矩阵如何生成它。

`load_layers` 依次合并协议、模型、环境、方法、实验五层 YAML。后层覆盖前层同名值，嵌套字典递归合并，列表整体替换。解析环境变量后应用命令行参数。显式 cases 优先于选样文件，user 可以单独覆盖。模型配置中的采样种子也要核对，不能仅看任务序列种子。

**两个容易混淆的入口。** `--settings-json` 进入 worker 的实验设置，控制原生运行行为。`--strategies` 只接受 ours_partial 的三项策略覆盖。比如想比较最近几条消息和按需查档，应保持修订与决策相同，同时检查 manifest 中的最终组合。部分版默认决策为 scope，完整版为 value，直接比较两份默认配置只改变决策。

### 2.2 哪一步真正启动实验

`main` 建立 attempt 路径并取得 [attempt_lock](../methods/run_lock.py)。同一 attempt 的写入会串行化。锁只保护这次尝试，不保护不同 attempt 同时改写同一个 run 的 manifest。不同机器或不同 lane 不应并发复用同一个 run ID。

`run_attempt` 先找上游工作副本和 actor 配置，再准备角色、worker 参数与命令。默认规划模式也可能建目录、写文件或因缺上游而返回 blocked。看到 command.json 只说明已经生成命令，不能据此判断启动过进程。执行模式需要显式启用，当前机器与任务许可见 [AGENT.md](../AGENT.md)。

运行时由主进程启动模型网关，并根据方法创建 [Controller](../methods/runtime.py)。原生助手直接由 worker 驱动。其他方法在主进程实例化，由独立解释器执行对应 adapter。这样四库可以分别维护依赖，控制器无须导入各库的模拟器和工具。

### 2.3 动作和模型调用走不同通道

- **动作通道**。worker 将一行 JSON 写到标准输出，主进程的 [serve](../methods/rpc.py) 分派请求并把响应写回 worker 的标准输入。普通日志转入 stderr。一行混入协议的调试输出就可能导致 JSON 解析失败。
- **模型通道**。[Gateway](../methods/gateway.py) 按角色转发模型请求。actor、模拟用户、judge 与 live_judge 使用各自的路由。评审器可以访问的标签不能放入助手输入。网关返回成功只说明请求成功，仍要核对模型输出能否被环境解析。
- **调用预算**。启用 actor_calls_per_case 时，网关读取 active_case.txt 并按 case 预留 actor 请求。缺少标记时归到 setup。用户模拟和评分请求另计。外层墙钟、原生步数、策略提问次数和模型调用上限分别约束不同过程。

## 3. 跟踪一次策略决策

先读 [A1–C3 机制与对照验收](engineering/i3-contract.md)。完整路径依次处理读写许可、候选证据、适用条件、动作分布、校准与问法选择。模型负责从公开原句提取语义和预测，代码核验引用、约束和成本。未提交的预测只留在诊断中。部分版在两次 act 之间接受 configure RPC，恢复时核对策略和机制开关。正式矩阵禁用中途切换。

正式校准按 benchmark 和模型分别冻结，校准用户不得进入评测。main 矩阵按相同样本展开各方法，按方法与样本逐格检查结果。不得以默认单个 persona、单条序列或计划成功代表全量通过。

假设用户说“再订一次”，上一单送到家，常用地址在公司。最重要的是找到用户当时对送货地址的限定。下面按代码实际经过的顺序跟踪这次请求。

### 3.1 哪些证据能看见

adapter 提供消息、上下文、工具定义、能力列表与原生标识。[Controller.act](../methods/base.py) 过滤 context 中的隐藏字段。adapter 在构造消息时就要控制内容，按键名过滤无法清除已拼入自然语言的答案。MemPA 另含原生消息副本，新方法在查档前去除该副本。

[partition](../methods/i3/archive.py) 按环境与用户隔离记录，按 case 区分前后任务。首次观察用最后一条 user 消息划分当前请求，保留系统约束和当前对话。此后追加的澄清和工具结果在本轮可见。切换任务时给旧消息加前缀，避免两次都从 e0001 开始导致引用冲突。没有稳定用户 ID 时不跨 case 复用档案。

### 3.2 何时查档，怎样撤销旧规则

[FullMethod.act](../methods/i3/__init__.py) 从尚未选择的旧记录开始。控制器先依据当前可见信息生成行动与补证方案。取证按查询抽取最多 120 字的句段作为定位摘要，按词项匹配和时间顺序选取片段。若选 read，就回到实际原文与相邻回应，再重新执行状态抽取。默认每批最多四条，每次 act 最多两次扩读。all 在首次读档取全部。read_count 记录选中的条目数，完整扫描和重复提示的开销另计。

[fold](../methods/policy.py) 检查引用的事件 ID 是否存在。[revise](../methods/i3/revision.py) 进一步核对来源角色、范围、替代和依赖。如果原话是“仅这次送家”，本次遮盖公司地址，下一单重建时恢复公司。如果原话是“以后都送家”，公司规则被替代，依赖它的路线也失效。助手建议、沉默和受限的工具结果不足以独立确认长期偏好。

这套约束能检查来源和结构。原句到底指向哪项规则，仍由模型解释。回归测试要同时检查最后动作、来源 ID、被遮盖或被撤销的条目，以及下一单的重建结果。

### 3.3 查、问、执行如何比较

[choose](../methods/i3/decision.py) 接收同一候选动作在不同解释下的效用，以及读档、询问后的预测价值。先检查概率质量。按解释对应的动作聚合概率，有校准文件时先按分位数筛选。只剩一个动作且可行时提交，多个则优先问，空集则优先回查。否则完整版选净价值最高的可用选项，平分时优先执行。

|选项|默认计算|提交后发生什么|
|---|---|---|
|执行|当前动作的概率加权效用|返回 respond 或合法工具调用|
|查档|读后期望效用减基础成本 0.03、字节与延迟成本|读取真实记录并在控制器内部重算|
|询问|回答后期望效用减基础成本 0.10、理解、回答和纠错成本|交还环境，等待真实用户回答|

缺少必要参数时移除立即动作。不能继续读档或询问时，请求修复为安全说明。预测分支可进入规划审计，不能成为下一轮的用户发言。正式运行所需的独立校准和分母核对见 [对照规约](engineering/comparison.md)。0.8 仅用于关闭显式动作比较后的兼容路径。模型与场景变化后要记录新值。

### 3.4 校验失败时谁负责重试

[validate_action](../methods/base.py) 检查动作类型、当前 capability、非空文本、工具名、必填参数及不允许的额外参数。LifeSim 还要求有非空的意图估计。完整工具语义仍由原环境检查。新方法先校验再更新状态和问题计数，以免坏动作耗掉用户预算。

Controller 捕获 ContractError 后带错误信息重试一次，再失败则通过 RPC 报错。状态抽取内部的格式修复与这一轮动作修复是两个过程。核对模型成本时要计入两者。禁止静默切换到原生助手完成失败样本。

## 4. 四个环境如何推进

四个入口都能接收一次助手动作，但**谁发起下一步、哪里算一次完成**各不相同。下图展示非 native 的接入方式，橙色策略循环只属于两个新方法。详见 [逐文件调用与退出条件](engineering/bench-runs.md)。

### 4.1 Pi-Bench 的一次发言可以触发多次工具调用

[Pi 运行图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-235)

[pi.py](../adapters/pi.py) 在工作区创建 AgentLoop。BenchmarkRunner 依任务依赖取出下一项，Channel.send 把用户消息交给 AgentLoop。MethodProvider.chat 每次收到本轮消息与可用工具时请求控制器。工具结果回到内层循环，只有产生面向用户的回复后，外层 UserAgent 才判断继续、结束任务还是退出整个 benchmark。

一次任务结束会清理通道并处理 /new。先查 native_run.json 是否出现 ERROR 或 TIMEOUT，再用原生轨迹核对每个任务的主动性评分。只有声明了有效检查项或工具判据的任务才要求相应 checklist。不能把不适用项计成零分。

### 4.2 VitaBench 的记忆随用户延续，交互按子任务切换

[Vita 运行图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-392)

[vita.py](../adapters/vita.py) 在原生助手生成消息的位置接管决策。每个子任务先切换环境、领域和时间，再按当前 instruction 检索记忆。切换指令时，先前有轨迹才写出并 finish，随后为新子任务 initialize。工具批量返回时先展开消息，再生成下一步观察。

原生路由负责用户停止、助手停止、步数和错误上限。只在显式开启时才使用 smoke 停止标记修补。验收先比对用户集合，再逐用户核对已评子任务数与应评数，最后排查 judge 解析失败。一个可读的模拟文件可能只覆盖了部分子任务。

### 4.3 MemPABench 同时存在两种检查点

[MemPA 运行图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-572)

[mempa.py](../adapters/mempa.py) 在 attempt 下创建独立上游副本，按 persona 和累积范围生成计划。主线逐步推进，空位与已完成步骤按规则跳过，probe 先排队。主线正常结束后，探测从指定快照建立独立分支，收集证据并回收分支。

[会话 hook](../adapters/mempa_hook.py) 另从 session.metadata 恢复控制器快照。恢复失败会初始化，因此调查记忆丢失时应先确认会话键和快照。原生循环完成后，已有会话才保存快照，finally 恢复原 provider。该 hook 默认不逐轮调用 finish。它和主线分支检查点不能混用。

短 smoke 查唯一运行计划、ledger 步骤状态、真实对话与 judge 调用。完整时间线另按配置调用 scorer。没有请求 score 时不能凭缺少通用 scores.json 判失败。

### 4.4 LifeSim 由用户决定本轮助手是否出场

[LifeSim 运行图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-775)

[lifesim.py](../adapters/lifesim.py) 先核对序列 ID 和真实事件数。每个事件开始时清空当前消息与轨迹，控制器只接收公开场景和对话。模拟用户每轮先发言，若决定结束对话，就直接进入总结。这条分支不会产生助手动作。否则桥接层返回意图估计与回复文本，禁止工具调用。

事件结束后保存累计 sim_log.json、写本事件轨迹、finish，再重置双方对话。最后的 agent_state.json 可能已清空消息，复核原生评测必须使用累计日志。评测前核对事件数，再检查每项 judge 输出和指标文件。

## 5. 状态恢复和实验可比性

initialize 建立会话并重置提问计数。显式重置、跨任务保留原文和恢复 checkpoint 是三个不同操作。checkpoint 保存方法标识、上下文、当前状态、历史、计数和策略参数。恢复时检查方法是否匹配。部分版还保存当时的组合。调试时可轮间切换，保留公开信息并重建派生表示。正式比较时一组策略使用独立 run。

只有开启 RSI 且本次 finish 标为校准时，控制器才尝试更新参数。freeze 固定校准后的参数标识。报告跨会话改善时要记录开发和测试分界、参数摘要与可见历史。不能仅凭生成了快照推断策略已学习或测试已通过。

## 6. 如何判断一次 run 是否可用

先核对选择了哪些 case，再核对 worker 是否真正完成，最后查看原生评测与适用的检查器。三步都能追溯到本次 attempt，才适合把结果纳入对应汇总。任务奖励为零也可能是一次有效交互。

|遇到的现象|先查哪里|下一步判断|
|---|---|---|
|只生成了命令|command.json 的 execute|区分规划与实际启动|
|出现 blocked|manifest 和 status|核对上游目录、worker Python 及环境|
|第一轮就断开|worker.log 与 RPC 错误|排查导入失败、协议污染、ID 不匹配|
|模型有返回却没有动作|controller.jsonl 与 transport.jsonl|核对结构、能力、修复失败和预算|
|进程退出但没有得分|worker_result 与原生结果|核对评分开关、覆盖、终止原因和 judge 解析|
|重试后费用显著增加|各 attempt 的 gateway.jsonl|失败重试也计费用，同一交互只计一次样本|

[run_worker](../adapters/base.py) 正常返回时写 worker_result.json，返回 failed 或 blocked 时退出码为 2，未捕获异常写错误状态并返回 1。父进程等待外层时限，到期会终止 worker。main 和适用的 smoke 在退出码为零后追加检查，检查器退出码会影响最终 status。父进程可能重写阶段状态，异常细节需结合 worker.log 查看。

运行结果与诊断日志按相同的实验、模型、run 和 attempt 对齐。原生评测依赖的 sim_log 等文件即使名字带 logs 也属于结果。旧尝试按原布局读取。共享盘恢复时优先核对原始轨迹与检查结果，再决定续跑。失败尝试、调试请求和复评成本单列，缺失的 usage 记为 unknown。

## 7. 改代码、接任务和维护文档

- 改方法先核对 [PRD](PRD.md) 中的行为验收，再更新 [策略说明](engineering/strategies.md)、实现和回归用例。改 hook、选样或兼容行为时在 [modify.md](modify.md) 说明影响和验证范围。
- 离线测试分 [unit](../tests/unit/)、[e2e](../tests/e2e/) 与 [regressive](../tests/regressive/)。脚本模型覆盖控制器和 JSONL，真实运行还需核对各库上游依赖与评分。运行许可与机器限制以根工程约定和当前用户指令为准。
- 当前 [Qwen3.8-27B 任务单](exp_v1_slai_qwen3_8/v1.md) 由用户指定的 Hermes 会话 I3Agent1217 提交和续办。按卡共享队列，禁止用 Docker 或旧 Qwen4 调度入口。进度和证据单独写到运行目录。
- 查精确字段时打开 [RPC 与状态参考](engineering/reference/rpc.md)。长目录树和旧布局见 [文件索引](engineering/reference/layout.md)，原库依赖见 [兼容约束](engineering/reference/adapters.md)，历史运行方案见 [实验口径](engineering/reference/protocols.md)。

## 8. 历史故障与续跑约束

- LM Studio 的本机 Qwen 配置在网关处理聊天模板与工具选择。强制指定工具时只转发对应的那个函数，并要求调用。找不到指定函数就明确报错，不能放宽到其他工具。控制器内部校验仍拒绝空白回复、漏参及越权动作。
- 动作修复使用失败动作与真实校验错误。失败时回滚本轮方法状态和提问计数，避免重复消耗用户预算。已经发生的模型调用、日志和费用不能回滚。
- local-smoke2 与 smoke2 均要求 checks 通过。只有显式关闭评分、检查器确认无需评分且有完整原生执行证据的 MemPA 连通检查，才可以没有 scores.json。正式 main 不适用例外。
- Qwen4 排期按冻结后的实际方法定位运行目录。断点复用必须匹配用户、方法、样本、种子和设置，并核对原生输出。外部 worker 环境由 I3_Q4_WORKERS 指定，只替换默认虚拟环境路径。每次窗口执行前先检查所需解释器，禁止静默使用其他环境。窗口截止时保留中断记录，下一次使用新的 attempt。暂停和恢复记录见 [SLAI-PC 复盘](engineering/slai-pause.md)。

## 9. Qwen3.8 v1 方法约束

本轮派发五个最小档基线及 [两套固定 Ours](exp_v1_slai_qwen3_8/v1.md)。run_one 只允许任务单内七法，拒绝其他方法、基座和种子，禁用可变策略与消融。两种方法分别校准，参数只从独立样本获得。共识可行时直接执行，旧约定适用性决策先查后问，净收益决策须比较所有可行选项，校准偏好不得代替比较。每次选择记录候选、代价、出处和决策。当前任务不用旧矩阵入口。

Qwen3.8 v1 的模拟用户、Judge、live Judge 从同一 OPENCODE_GO_API_KEY 取凭据。网关仅向指定 Go 接口发送该凭据，每个 run 按角色保留稳定的 x-opencode-session。Actor 单独读取 QWEN38_API_KEY。Worker 只持有回环网关占位符。Cron 正常回报和失败通知均配置 local,qqbot，私聊仅报告脱敏状态。

Qwen3.8 v1 实验 0 开发门禁允许 `run_one.py --development` 在缺少独立校准 profile 时执行，manifest 记 `development_uncalibrated: true`；该模式只用于开发门禁诊断，不进入正式配对表，正式运行仍必须提供 --calibration。

v1 开发排障约束：B8 绑定只提供 active=true 的 live commitment，非活跃项不再作为候选；计划输出字段加 `maxLength` 并明确 JSON 预算（1500 tokens）；`core.json` 截断重试保持原 max_tokens 且温度 0，不再 4 倍放大；`methods/i3/archive.compact` 限制 actor 输入行内容与历史总长（5000/32000 字符）避免上下文超限；Pi 原生 intent 解析增加兼容 JSON/属性块与近似 content 的保守回退（仍校验 idx/YES-NO）；`check_pi_smoke.py` 与 `check_lifesim_smoke.py` 对 exp_v1_slai_qwen3_8 只记录 gateway 截断计数与角色，main 保持严格失败规则。

## 10. 多进程诊断与原生约束

LifeSim 同卡运行时限制每个 worker 的 CPU 数学库和检索线程。原生 Embedding、数据及评分不变。按每分钟新增事件、完成轨迹和排队情况调整并发，不能只看 GPU 使用率。

MemPA 只读取当前 run 根目录的计划，排除 checkpoints 中的副本，拒绝多个根计划。在评分前检查原生 ledger，失败、漏步和带错误的跳过必须保留。原生引擎强制某个 IX 函数时，只允许该函数，参数由 Actor 根据当前证据和原生 schema 生成，不能伪造成功回执。延长 Judge 等待并只在原生允许的瞬时错误上重试一次，保留全部调用证据。单轮无分诊断不能计入正式成绩。

队列只调度当前清单中允许的两种方法。开发、未校准诊断和正式执行分开命名。领取时对每个任务加跨进程锁，运行中每 30 秒更新租约，不能仅凭文件年龄抢占仍持锁的任务。重试使用递增 attempt。窗口截止时回收本次进程组，保留超时证据。正式执行须配置校准文件，并核对 worker、checks、分数和清单。按照用户与条件交错排列两种方法供空闲槽领取。

普通 OpenCode Go 角色只在尚未交付结果时重试一次网络超时、断连、429 或临时上游错误。每次读取等待上限 90 秒，记录重试角色、原因、耗时与未知费用，不重试参数和权限错误。流式 Judge 交由 MemPA 的原生重试，避免重复输出。

### 在已分配的卡上补任务

tools/q38_fill.py 仅在现有授权作业内运行，不申请新卡。按本卡正在运行的 Worker 数、引擎槽位和排队量补充实验 8 的独立短链。共享目录原子领取，保留失败和中断证据，已有 run 不覆盖。模型服务退出或距离窗口结束不足以完成新任务时停止领取。Vita 检查器只接受已冻结的 V3、两种完整方法、前三个预算与记忆条件及原始顺序的前四题，原有评分和哈希核验保持不变。

### 夜间最小档验收

主表七种方法各 27 条链。实验 2–10 逐项核对 [辅助清单](exp_v1_slai_qwen3_8/auxiliary.jsonl)，其中胜者占位名须先由开发证据解析，不能直接送进 run_one。官方 STITCH 使用本次 attempt 独立的索引、提示及缓存，保留虚拟环境解释器路径，不能把同一用户的旧产物作为其他运行的输入。

### 卡内实时监测与上下文升级

每张卡由 tools/q38_watchdog.py 在现有作业内部独立采样，不新增 GPU 或 Windows 计划任务。每 15 秒从本地 vLLM 读取健康状态、累计推理进度、等待和 KV，同时检查每条 run_one 的 PID、attempt 及轨迹更新时间。首次加载与运行中无响应分别判定。单链无输出 5 分钟告警，连续 20 分钟没有任何任务进度且引擎没有在途请求时才允许隔离该链。引擎在有负载时连续 10 分钟计数不变或就绪后连续 3 次不可达须排查。前台监测不从单次 GPU 利用率推断死锁。

输入超限立即写入 context_requests 目录。按原生上限、输入长度、输出预留和安全余量选择下一档。已有 vLLM 实例不热改最大长度，长链切到新启动的长上下文实例并写新 attempt。服务端与调用端参数均要核对。输出长度耗尽与网络失败另报，不能用扩大上下文掩盖其他故障。异常与心跳写入 logs/watchdog；正常汇报仍由 Hermes 每 15 分钟执行。

tools/q38_retry_context.py 按实际失败 attempt 和监控请求筛选长度升级任务。只对真实上下文失败生成增大窗口的候选清单，状态尚在运行、已有完成记录、连接失败或输出截断不得按输入溢出补交。按目标长度分卡，保留原始 run、种子、方法与条件映射。用 --engine-context 核对待领清单，不得让短窗口引擎领取长请求。
