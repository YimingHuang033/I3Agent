# 四个 benchmark 的运行设计

[单张全景图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=9-3) 将四个环境的执行路径汇入同一个控制器。下文另附旧版分步详图。编号标出首次到达顺序，蓝线表示原生调用，青色回线表示真实反馈，橙色表示策略决策或控制器内的再取证，紫色虚线表示独立分支或提前结束。主干沿图标阅读，文件名紧邻使用它的步骤。Pi 画两条不同跨度的回路，Vita 以消息路由为中心，MemPA 分开主线与快照分支，LifeSim 从用户动作处分流。详图的底边列出验收证据与异常条件。

## 共享边界

[run_one.py](../../tools/run_one.py) 的 run_attempt 将 worker_config.json 传给独立 Python 进程。非 native 时，worker 的标准输出送入 [rpc.serve](../../methods/rpc.py)，标准输入接收响应。每次 act 在 [Controller](../../methods/base.py) 校验，非法动作修复一次。模型网关与动作 RPC 是两条通路。native 仍使用环境流程，但绕过方法控制器。只有选 ours_full 或 ours_partial 时才进入下述 A/B/C 循环。

A [archive.partition / retrieve](../../methods/i3/archive.py) 先隔离当前会话与档案，再按读档请求取原句。B [fold](../../methods/policy.py) 和 [revise](../../methods/i3/revision.py) 重算证据状态。C [choose](../../methods/i3/decision.py) 选 read 则内部回 A，选 ask 或 act 则退出控制器，真实回复或工具结果才成为下一轮输入。read 不占原生 turn。max_reads 按 act 限制，max_questions 按 initialize 限制。不要把一次模型调用、一次工具调用、一次用户交互和一个 case 混为同一计数。

以下表格为详图的节点、连线及验收定义。原生路径相对于各自上游仓库，版本取自 [upstream.lock.json](../../config/upstream.lock.json)。参数为当前 main 配置或 adapter 缺省值，并非所有实验固定值。

## 01 Pi-Bench · 任务与工具双循环

[Figma 详图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-235)

[接入代码](../../adapters/pi.py) · [main](../../config/experiments/main/pi.yaml) · [验收](../../tools/check_pi_smoke.py) · 4f545be

|层次|节点 1|节点 2|节点 3|回边或退出条件|
|---|---|---|---|---|
|任务调度|准备用户与工作区 / adapters/pi.py / _run_method|读取下一个任务 / src/runner/runner.py / BenchmarkRunner.run|发送初始消息 / _run_one_task / Channel.send|任务结束后 reset，仍有 pending_task 则取下一项|
|原生交互|处理入站消息 / nanobot/agent/loop.py / AgentLoop._process_message|构造公开观察 / MethodProvider.chat / messages + tools → rpc.act|执行或回复 / ToolCallRequest → 工具结果 / 文本 → source_reply|工具结果回 AgentLoop，用户 message 再次调用 send|
|收尾与评测|判定用户动作 / UserAgent.next_action / terminate 或 exit_benchmark|保存任务轨迹 / finish_task → rpc.finish / JsonStorageHook|核对覆盖 / src/evaluation/runner.py / TraceEvaluationRunner|proactiveness 覆盖全部，checklist 仅核对适用任务|

原生用户实现位于 src/user_agent/user_agent.py。一次任务先 send，再 wait_for_reply → next_action → _handle_action。message 继续，terminate 结束当前任务，exit_benchmark 退出整个队列。max_turns 缺省 30，turn_timeout 600 秒，内层工具迭代缺省 20。MAX_TURNS 单列，adapter 将 ERROR、TIMEOUT 视为失败。reset 先写 trace，再处理 /new 并 initialize。最终以 native_traces 为评测输入。注意断开连接和 runner 返回后还可能再次写同一 trace 路径，排查空轨迹时对照原生文件。

## 02 VitaBench 2.0 · 用户与子任务

[Figma 详图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-392)

[接入代码](../../adapters/vita.py) · [main](../../config/experiments/main/vita.yaml) · [验收](../../tools/check_vita_smoke.py) · f60169e

|层次|节点 1|节点 2|节点 3|回边或退出条件|
|---|---|---|---|---|
|子任务调度|载入用户任务 / adapters/vita.py / install_patch → vita.cli.main|切换领域与时间 / personalization_orchestrator.py / 遍历 task.subtasks|准备个性化记忆 / set_current_instruction / memory.read(query)|上一项有 TRACE 时先 finish，再 initialize 新子任务|
|原生交互|路由本步消息 / orchestrator.py / while not done → step|展开工具消息 / generate_next_message / state.messages → rpc.act|生成助手消息 / AssistantMessage / ToolCall 或文本|工具回传 MultiToolMessage，用户回复进入下一步|
|收尾与评测|结束本次对话 / AGENT_STOP 或 USER_STOP / 步数、错误及非法消息上限|按子任务评分 / _evaluate_subtask / evaluate_simulation|汇总并校验 / _aggregate_rewards / num_evaluated = num_subtasks|用户集合必须匹配，judge 解析失败也判失败|

两个 orchestrator 均在 src/vita/orchestrator/，接入对象为 src/vita/agent/personalization_agent.py。main 使用 rewrite、trajectory，max_steps 为 50。原生停止标记为 ###STOP###，仅显式启用 native_stop_guard 时可补标记。smoke_subtask_ids 才触发选样并写 selection.json。原始结果从 data/simulations/ 复制到 attempt/native/，剩余 TRACE 在收尾写入并 freeze。

## 03 MemPABench · 时间线与探测分支

[Figma 详图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-572)

[调度](../../adapters/mempa.py) · [会话 hook](../../adapters/mempa_hook.py) · [main](../../config/experiments/main/mempa.yaml) · [验收](../../tools/check_mempa_smoke.py) · 45dea87

|层次|节点 1|节点 2|节点 3|回边或退出条件|
|---|---|---|---|---|
|时间线调度|隔离工作副本 / adapters/mempa.py / _prepare → Gateway|生成运行计划 / mempabench/cli.py / run → scripts/run_locked.py|遍历 plan.steps / harness/orchestrator.py / ledger 决定运行或跳过|累积步骤进入主线，probe 暂存，之后从检查点分支执行|
|会话交互|恢复当前 session / adapters/mempa_hook.py / restore 或 initialize|循环调用策略 / pa/agent/runner.py / Provider.chat → rpc.act|保存会话快照 / rpc.checkpoint / session.metadata.i3agent|工具结果回 runner，循环退出后保存已有 session 并恢复 provider|
|收尾与评测|执行探测批次 / _run_probe_batch / 分支采证后回收|定位唯一计划 / native/runs/ / run_plan.yaml|按配置计分 / scripts/score_completed_run.py / metrics/llm__*.json|score 与 self_report 分别启用，不能把短 smoke 当全程得分|

main 的 persona 为 user_a，acc_range 为 1–108，probe 并发为 1。placeholder 不触发交互。原生步骤检查点用于切分时间线，session.metadata 的快照用于恢复方法状态，两者用途不同。AgentLoop._run_agent_loop 包裹原生循环，finally 恢复 provider。只有 rsi_enabled 才在该 hook 调 finish。短 smoke 校验 ledger.json 的状态、每步 transcript_jsonl 与 judge 调用，不要求通用 scores.json。

## 04 LifeSim · 事件与对话轮次

[Figma 详图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=8-775)

[接入代码](../../adapters/lifesim.py) · [main](../../config/experiments/main/lifesim.yaml) · [验收](../../tools/check_lifesim_smoke.py) · 44e3cb8

|层次|节点 1|节点 2|节点 3|回边或退出条件|
|---|---|---|---|---|
|事件调度|按 ID 选择序列 / adapters/lifesim.py / 校验 events 与序列长度|构造模拟器 / OfflineLifeEventEngine / ConversationSimulator|启动事件 / run_episode(index + 1) / start_event → initialize|每个事件结束后 reset，继续原序列，禁止人工补长|
|轮次交互|模拟用户先发言 / UserAgent.respond / 检查 END_CONVERSATION|仅传公开场景与对话 / AssistantBridge.respond / history → rpc.act|返回意图和回复 / diagnostics.intent + text / 仅 ask 或 respond|回复进入下一轮，用户结束则跳过助手，达到 n_rounds 也退出|
|收尾与评测|总结与记录 / summarize → pre_profile / sim_log.json|结束当前事件 / write_trace → rpc.finish / simulator.reset|原生评测 / eval.py → metric.py / IR、IC、NAT、COH、PA、EA、RR|评测输入事件数须匹配，judge 输出为空则失败|

原生主循环在 src/simulation/conversation_simulator.py。外层由 adapter 遍历事件，内层按轮次先用户后助手。每个事件写累计 dialogue_log，reset 会清空桥接层 messages。agent_state.json 在循环结束后保存，不能替代原始 sim_log.json。评测逐项运行 METRIC_RUNNERS，跳过已有指标文件，在 eval_input.json 中保留输入摘要。

## 产物与故障排查

|环境|输入|原生过程与状态|评测与结果|
|---|---|---|---|
|Pi|data/{user}/tasks/{id}/task.yaml · trace_history.yaml|workspace/ · native_traces/turn_*.json|native_run.json · native_outputs/ · scores.json|
|Vita|data/vita/domains/personalization/tasks.json|data/simulations/{save_name} · traces/{user}/{case}.jsonl|native/{文件名} · scores.json|
|MemPA|persona_id · acc_range · memory_condition|native/mempabench/ · native/runs/ · ledger.json|native_result.json · metrics/llm__*.json（可选）|
|LifeSim|events.jsonl · users.jsonl · language_templates.json|selection.json · native/lifesim/run/logs_0/sim_log.json|agent_state.json · eval_outputs/judge/run/ · eval_input.json · scores.json|

worker 通用输出为 worker_result.json，run_one 写 status.json。若进程非零先查 worker.log，再查 controller.jsonl、gateway.jsonl 和 transport.jsonl。仅指定 smoke 实验在 worker 成功后执行 tools/check_{benchmark}_smoke.py，检查器退出码影响最终状态。完成状态与任务奖励分别报告。
