# SLAI-PC smoke 交接

**用户已要求暂停，由 SLAI-PC 运维接手。本机禁止 run；本助手在 SLAI-PC 也不再运行或验证。以下脚本和检查仅供运维后续使用。**

先读 [smoke_test.md](smoke_test.md)，当前冻结状态见 [STATUS.json](STATUS.json)。

新增运维交付：按 `smoke_test.md §8` 估算最小及全部实验的 API token 消耗，结果生成到 `AGENT/min_stat.md`。

- 仓库：`YimingHuang033/I3Agent-Benchmarks`，分支 `slai-pc/smoke`。
- 唯一当前运维项目：`$HOME/Projects/I3Agent`，来自 Git clone。
- 原运行与证据：`$HOME/Projects/backup/I3Agent-Benchmarks/results`，不要删除。
- 公用环境/基准/模型：`$HOME/Projects/I3Agent`，不要删除。
- `clone_on_slai.ps1` 仅 clone、连接已有资源及复制本机加密凭据，不启动实验。
- `start_smoke.ps1` 在运维明确接手后逐项手动提交；最多 4 项同时运行。

旧 `I3Agent-Benchmarks`、`I3Agent-Operator` 已移入 `$HOME/Projects/backup/`。当前只在 `I3Agent` 内使用 `git pull --ff-only` 更新；代码与本机同一仓库、分支及提交，环境/数据/凭据/结果为本机文件。

可交给接手 agent 的指令：

> 阅读 AGENT/smoke_test.md 和 STATUS.json，先解决 P0 检查，再按原生流程完成剩余 E0 smoke；保护已有服务、旧轨迹和通过证据。保持并发上限 4，每项用新 run，保存真实助手决定、原生工具返回、原评测文件及 checks；不要把预检查或旧缩小配置当作完整验收。
