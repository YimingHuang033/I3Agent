# I3Agent 自动运行与监控运维计划 (`agent_ops/OPS_PLAN.md`)

> **适用范围**：面向无人值守 / Agent 托管执行 `E0`（Smoke）→ `E1`（Subset / 主实验）→ `E2–E4`（机制实验）→ `E5–E6`（RSI）→ `E7`（消融与多基座）的自动化调度、健康监控、熔断恢复与审计记录。  
> **当前状态**：运维计划与日志体系已初始化，**尚未启动任何真实模型调用**。

---

## 1. 运维红线（不可违反）

1. **禁止擅自修改已冻结配置/数据**：开跑后的 `manifest.json`、四库原仓数据与 `upstream.lock.json` 严禁就地改动；任何变更必须开启新 `run_id`。
2. **凭据零泄漏**：禁止 `set -x`、`cat *.env.sh` 或将环境变量全文写入 `ops_log.md` / `events.jsonl`；日志中仅记录变量名存在性。
3. **禁止静默降级或伪造通过**：缺 Docker/API/Embedding/STITCH 一律记 `blocked`；缺评测产物记 `failed`；绝不把 `STITCH-adapted` 混称为 `stitch_official`，绝不把旧 pilot 成绩填入新矩阵。
4. **逻辑样本不重复计分**：评分失败时仅用已有 `native/` 产物重评，不新增交互 attempt；同一去重键 `(run_id, benchmark, method, model, user, case, repeat, variant)` 最终只计一次。
5. **未过前序闸门不放行下一层**：`E0`（Smoke）未通过前，严禁自动放行 `Subset` 或 `主实验` 批量任务。

---

## 2. 分阶段自动执行与放行闸门（Gated Pipeline）

```mermaid
flowchart TD
    G0["Gate 0: 环境预检 (check_env.py + pytest)"] -->|全绿| E0["Stage 1: E0 Smoke (24 格)"]
    G0 -->|缺依赖| BLK["登记 blocked 并通知人工"]
    E0 --> G1{"Gate 1: M0+M1+M2 checks.json 全通过?"}
    G1 -->|否| FIX["定位日志 -> 单格重跑 / 熔断暂停"]
    G1 -->|是| SUB["Stage 2: E1-Subset + E2/E3/E4 + E5-Subset + E6"]
    SUB --> G2{"Gate 2: 无泄漏 / theta_hash 恒定 / 预算在阈值内?"}
    G2 -->|是| MAIN["Stage 3: 主实验全量 + E7 多基座扩展"]
    G2 -->|否| ESC["暂停队列并输出诊断报告给人工"]
    MAIN --> REP["Stage 4: collect.py + report.py 归档交付"]
```

| 阶段 | 触发条件 | 自动监控动作 | 放行下一阶段条件 |
| --- | --- | --- | --- |
| **Stage 0 预检** | 启动前自动执行 | 跑 `tests/test_contracts.py` 与 `scripts/check_env.py`，写入 `events.jsonl` | 单测 100% 通过；目标库环境状态非 `blocked` |
| **Stage 1 Smoke (`E0`)** | Stage 0 通过 | 串行或每库并发 1 跑 `T0`；每 60s 巡检进程存活、stdout 活跃时间与 `usage.jsonl` | `checks.json` 全项通过；确认真实工具返回与原评分产物 |
| **Stage 2 Subset (`E1/E2-E6`)** | Gate 1 通过 | 先跑 `E1-Subset`（复用 `E0` 产物），再并行放行机制实验与 `E5-Subset`（先校验 Dev 集无交叉） | 无隐藏字段泄漏告警；RSI 测试后缀 `theta_hash` 100% 恒定；失败率 `< 10%` |
| **Stage 3 主实验 (`E1/E5-Main`)** | Gate 2 通过 + 人工确认预算 | 按用户切片分批调度，支持断点续跑；MemPA 单独走长耗时监控通道（30h 上限） | 所有计划样本处于 `formal_passed` 或已登记明确缺失原因 |

---

## 3. 自动化监控项与熔断策略

监控配置由 [monitor_config.yaml](./monitor_config.yaml) 驱动，Agent 巡检周期覆盖四类信号：

| 监控维度 | 检查指标 | 警告阈值 | 熔断 / 自动处置动作 |
| --- | --- | --- | --- |
| **进程与心跳** | Worker 进程退出码、`logs/` 最新修改时间 | 连续 `600s` 无日志输出（MemPA 除外：`1800s`） | 标记 `stalled` → 抓取最后 100 行日志 → 终止僵尸进程 → 新建 `attempt` 重试（最多 1 次） |
| **模型与 API 健康** | `usage.jsonl` 中 HTTP 429/5xx、超时、截断（`finish_reason=length`） | 单 run 连续 3 次 API 错误 | 自动退避暂停 `120s`；连续 5 次同端点错误则**整队列熔断暂停**并通知人工 |
| **预算与成本** | 单 case token / 调用数、整批次累计 token | 单 case 达预算 `80%` 预警 | 达 `100%` 立即 `fail_case`（不静默截断）；批次累计超硬上限则冻结新任务派发 |
| **契约与状态完整性** | `theta_hash` 漂移、MemPA probe 前后主线哈希不一致、非法动作二次违规 | 出现任意 1 次 | **立即中止该 run**，记 `failed` 并写入高优先级告警事件，禁止自动重试掩盖 |

---

## 4. 失败分级与断点续跑规程

- **Class A（环境/外部服务故障）**：如 vLLM 挂起、Docker 守护进程异常、API 余额不足 → 记 `blocked`，不计入模型能力失败，等待修复后用同一 `run_id` 新建 `attempt`。
- **Class B（仅评分阶段失败）**：`status.json` 显示 `run=done, score=failed` → 严禁重跑对话，直接调用原 evaluator 对 `native/` 重评，保证去重键唯一。
- **Class C（交互/契约失败）**：非法动作二次违规、预算耗尽、Worker 崩溃 → 保留完整失败 `attempt` 现场，记录 `failure_reason`，超重试上限则跳过并继续队列中其他独立用户。
- **断点续跑**：重启调度器前读取 `agent_ops/run_state.json` 与各 `results/.../status.json`，只派发 `not_started` 或已批准重试的单元。

---

## 5. 日志与状态文件约定

- [agent_ops/ops_log.md](./ops_log.md)：人工可读运维流水账（每次状态变更、异常处置、人工决策追加一条）。
- [agent_ops/events.jsonl](./events.jsonl)：机器可读结构化事件流（供监控脚本/看板解析）。
- [agent_ops/run_state.json](./run_state.json)：当前 campaign 各矩阵格（M0/M1/M2/M3）实时状态快照，与 `results/` 原子同步。
