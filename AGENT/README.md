# I3Agent 运维入口

**当前暂停运行：只整理与同步，不启动实验/测试/模型调用/调度。** 最新计划见 [smoke-test2.md](smoke-test2.md)，旧 [smoke_test.md](smoke_test.md) 保留完整 E0 口径。

目录：`schema.md` 配置/产物规范；`modify.md` 位于根目录，记录原基准差异；`operations.md`、`ops_plan.md`、`runbook.md` 为运维参考；`monitor.py` 为只读工具；`logs/` 为运维记录；`reviews/` 为只读审阅证据。历史文档若与新版冲突，以 smoke-test2.md 为准。


**Mac 本地禁止实验；运维在 SLAI-PC 实际跑 Qwen3.5-9B 看结果，可自行 debug、调整并复跑。本助手维护交接文档，实际作业由运维执行。**

先读新版；STATUS.json 中旧计数是历史快照，不能作为实时状态。

新增运维交付：按 `smoke_test.md §8` 在 SLAI-PC 实际跑完最小及全部实验的 API token 统计估算，结果生成到 `AGENT/min_stat.md`，并附执行命令与输出依据；不是仅补一份估算计划。

- 仓库：`YimingHuang033/I3Agent-Benchmarks`，分支 `slai-pc/smoke`。
- 唯一当前运维项目：`$HOME/Projects/I3Agent`，来自 Git clone。
- 原运行与证据：`$HOME/Projects/backup/I3Agent-Benchmarks/results`，不要删除。
- 公用环境/基准/模型：`$HOME/Projects/I3Agent`，不要删除。
- `clone_on_slai.ps1` 仅 clone、连接已有资源及复制本机加密凭据，不启动实验。
- `start_smoke.ps1` 在运维明确接手后逐项手动提交；实验上限 4；LM Studio 未证明多 slot 均有 65536 上下文前按 1 项串行。

旧 `I3Agent-Benchmarks`、`I3Agent-Operator` 已移入 `$HOME/Projects/backup/`。当前只在 `I3Agent` 内使用 `git pull --ff-only` 更新；代码与本机同一仓库、分支及提交，环境/数据/凭据/结果为本机文件。

可交给接手 agent 的指令：

> 先读 AGENT/smoke-test2.md。目前禁止启动任何运行；负责人恢复后，在 SLAI-PC 完成四基准×四 baseline 16 格单 case 接入 smoke；可复用未受改动影响的旧证据，但不得省略 baseline 或用四卡结果代替本机覆盖。ours 不在本轮，native 仅可选故障诊断；必跑清单为 smoke2_matrix.json。每格一个真实 case；不要求跨事件/probe/演化或科研实验成立。四小时是目标，不是删格条件。运维可自行 debug，保持原生 eval，更新 smoke2_result.md 与 min_stat.md。Mac 禁止实验。
