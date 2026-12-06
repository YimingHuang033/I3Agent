# I3Agent 运维日志 (`agent_ops/ops_log.md`)

> 本文件按时间倒序或正序追加记录每次自动化巡检、阶段放行、异常熔断与人工干预。严禁写入明文凭据。

## 阶段汇总表

| 阶段 | 实验 | 状态 | 进度 (完成/计划) | 阻塞/异常说明 | 更新时间 (CST) |
| --- | --- | --- | --- | --- | --- |
| Stage 0 预检 | `check_env` + `pytest` | `not_started` | 0 / 2 | 仅完成代码与运维计划初始化，未运行 | 2026-12-06 23:12 |
| Stage 1 Smoke | `E0` (M0+M1+M2) | `not_started` | 0 / 24 | 待完成四库环境部署与 Stage 0 预检 | 2026-12-06 23:12 |
| Stage 2 Subset | `E1-Subset` / `E2–E6` | `not_started` | 0 / 67 | 等待 Gate 1 放行 | 2026-12-06 23:12 |
| Stage 3 主实验 | `E1-Main` / `E5-Main` | `not_started` | 0 / 32 | 等待 Gate 2 与人工预算确认 | 2026-12-06 23:12 |

---

## 运维事件记录

### [2026-12-06 23:12 CST] BOOTSTRAP — 初始化 `GEMINI` Worktree 与运维框架
- **操作者**：Agent (`GEMINI` worktree)
- **动作**：
  1. 在 `I3Agent/I3Agent` 初始化 Git 仓库（`main`）并创建独立 worktree `GEMINI`。
  2. 编写 `design.md`、`README.md`、核心 `methods/`、`adapters/`、`config/`、`scripts/` 与 `tests/`。
  3. 初始化 `agent_ops/` 监控计划、熔断配置、结构化事件流与状态快照。
- **运行状态**：`dry_run_only`（未执行任何依赖安装、Docker 拉取或模型 API 调用）。
- **下一步人工/运维待办**：
  - [ ] 从 `resource/benchmarks/` `cp -a` 四个基准原仓并补齐各自 venv / Docker / Embedding。
  - [ ] 配置模型环境变量并运行 `python3 scripts/check_env.py` 与 `pytest tests/test_contracts.py`。
  - [ ] 确认 Stage 0 全绿后，将 `monitor_config.yaml` 的 `mode` 改为 `active` 启动 `E0` Smoke。
