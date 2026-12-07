# SLAI-PC smoke 交接

**用户已要求暂停，由 SLAI-PC 运维接手。不要因读取本目录自动开跑。**

先读 [AGENT_TEST.md](AGENT_TEST.md)，当前冻结状态见 [STATUS.json](STATUS.json)。

- 仓库：`YimingHuang033/I3Agent-Benchmarks`，分支 `slai-pc/smoke`。
- 运维新 clone：`$HOME/Projects/I3Agent-Operator`。
- 原运行与证据：`$HOME/Projects/I3Agent-Benchmarks/results`，不要删除。
- 公用环境/基准/模型：`$HOME/Projects/I3Agent`，不要删除。
- `clone_on_slai.ps1` 仅 clone、连接已有资源及复制本机加密凭据，不启动实验。
- `start_smoke.ps1` 在运维明确接手后逐项手动提交；最多 4 项同时运行。

SLAI-PC 的首次 clone 已完成。现有 `I3Agent-Operator` 后续使用 `git pull --ff-only` 更新；clone 脚本仅用于首次创建其他新目录。

可交给接手 agent 的指令：

> 阅读 AGENTS/AGENT_TEST.md 和 STATUS.json，先解决 P0 检查，再按原生流程完成剩余 E0 smoke；保护已有服务、旧轨迹和通过证据。保持并发上限 4，每项用新 run，保存真实助手决定、原生工具返回、原评测文件及 checks；不要把预检查或旧缩小配置当作完整验收。
