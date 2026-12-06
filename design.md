# I3Agent 系统设计文档 (`design.md`)

> **文档来源**：综合 [Notion 实验计划](https://app.notion.com/p/3ff200d7109280699628d1cf59d08625)（`adaptation + (anticipation × action)`）与工程规约 `Idea/I3Agent-四基准工程规约.md`（v2）。  
> **演进路线**：按 Notion 方案 **A 起步（统一包装四库原生环境）→ 方案 C 演进（共享消息协议、进程隔离、计量日志、断点恢复与数据清单）**。  
> **核心不变量**：I3Agent **只替换助手的决策策略**；四库继续使用各自的原生启动命令、用户模拟器、工具执行器、任务顺序、终止条件、评分器与聚合口径，**不构造新总分替代原生评分**。

---

## 1. 概念模型与三状态解耦

个人助手交互过程建模为 **adaptation + (anticipation × action)**。每个情景表示为 `s = (I, E, G)`（对应 Notion 中的 `(U, C, G)`）：
- **`I`（可见历史与资料）**：对被测助手公开的历史对话、资料与工作区证据；
- **`E`（当前触发事件）**：当前用户请求、场景上下文与可用工具集合；
- **`G`（用户真实目标与约束）**：隐藏目标、rubric、模拟器内部状态，**严格隔离在环境与评测侧**。

每轮助手按以下策略决策：

```text
aₜ₊₁ = π(I, E, Hₜ, zₜ, θ, A)
```

- `H₀ = ∅`，`Hₜ` 按序记录本场真实公开交互与工具返回（**严禁写入假想规划反馈**）。
- `A` 由原环境提供：`ask`（追问）、`respond`（回复/建议）、`tool`（调用原生工具，含 MemPA `IX_*`）、`wait`（仅用于 MemPA 原生联络抑制 `suppress`）。
- 三类持久/瞬态状态严格分治：

| 状态 | 含义 | 所有权 | 生命周期与隔离边界 |
| --- | --- | --- | --- |
| **`M`（事实记忆）** | 原生跨任务记忆（NanoBot `MEMORY.md`、Vita `BaseMemory`、MemPA `nanobot_file_memory`、LifeSim `user_preferences`） | 原生 Benchmark | 遵循原生跨 case/session 机制；不进入 `θ` |
| **`z`（方法状态）** | 方法内部证据项、信念粒子、候选动作缓存 | `methods/` | 同用户跨 case 可延续；MemPA Probe 分支强制 `checkpoint → restore → discard` |
| **`θ`（RSI 策略参数）** | 可校准的 4 个 workflow 旋钮与规则记录 | `methods/rsi.py` | 校准期每 case 最多改 1 条；冻结后 canonical JSON SHA256 恒定 |

---

## 2. 系统架构与跨进程隔离

四库存在显著依赖冲突（Pi `>=3.11` + Docker/AppWorld、Vita `>=3.10`、MemPA `3.12 + uv + mcp 1.x`、LifeSim `3.10 + torch/chromadb`）。因此采用 **Controller 进程 + 独立 Benchmark Worker 进程** 架构，控制器不 `import` 任何原生 benchmark 代码：

```mermaid
flowchart LR
    subgraph CTRL["Controller Process (I3Agent 核心环境)"]
        SCH["scripts/ (run_one / run_matrix / collect / report)"]
        MTH["methods/ (4 Baseline + ours)"]
        RSI["methods/rsi.py (θ 更新与冻结)"]
        GW["Audited Model Gateway (统一计量 usage.jsonl)"]
        SCH --> MTH
        MTH <--> RSI
        MTH --> GW
    end

    subgraph WORKERS["Benchmark Workers (独立 venv / uv / Docker)"]
        W1["Pi-Bench Worker (NanoBot + AppWorld)"]
        W2["VitaBench Worker (PersonalizationAgent)"]
        W3["MemPA Worker (PA AgentLoop + IX Tools)"]
        W4["LifeSim Worker (ConversationSimulator)"]
    end

    MTH <-->|"JSONL RPC (仅公开 Observation / Action)"| W1
    MTH <-->|"JSONL RPC (仅公开 Observation / Action)"| W2
    MTH <-->|"JSONL RPC (+ checkpoint / restore / discard)"| W3
    MTH <-->|"JSONL RPC (含 diagnostics.intent)"| W4
    W1 & W2 & W3 & W4 -->|"User / Judge / Native LLM"| GW
```

---

## 3. 核心接口契约

### 3.1 Python 契约（`methods/base.py`）

- **`Observation`**：`native_ids`、`context`（仅公开字段）、`history`（`HistoryEvent[]`）、`tools`（OpenAI tool schema）、`capabilities`（`ask|respond|tool|wait` 子集）、可选 `control`（仅机制实验允许 `force: ask|act|send|suppress`）。
- **`Action`**：`type`、`text`（`ask/respond` 必填）、`name` & `arguments`（`tool` 必填且须在 `tools` 内）、`diagnostics`（LifeSim 必填 `diagnostics.intent`）。
- **非法输出修复**：能力越界、未提供工具或引用不存在 `source_ids` 时，最多允许 **1 次**带验证错误的重生成（计入预算与日志）；二次仍违规则该 case 记 `failed`，绝不静默降级。

### 3.2 JSONL RPC 协议（`methods/rpc.py`）

Worker 通过 stdin/stdout 每行一条 JSON 与 Controller 通信：
- `initialize`：初始化 session 上下文、能力、工具签名与 `theta_hash`。
- `act`：发送完整公开 `Observation`，接收经校验的 `Action`。
- `finish`：结束当前 case，返回公开轨迹摘要供 RSI 更新器使用。
- `checkpoint` / `restore` / `discard`：快照与回滚 `(history, state, questions, theta_hash)`；MemPA Worker 强制启用以确保 probe 零污染。

---

## 4. 四基准适配边界与冻结配置

| 维度 | Pi-Bench | VitaBench 2.0 | MemPABench | LifeSim |
| --- | --- | --- | --- | --- |
| **原生提交** | `4f545be5...` (+ AppWorld bundle) | `f60169e8...` | `45dea874...` | `44e3cb8f...` |
| **决策替换边界** | **Provider 包装**（保留 NanoBot `AgentLoop`、AppWorld 工具、`/new`） | **Assistant 子类**（覆写 `PersonalizationAgent.generate_next_message`） | **Provider 包装**（包装 `AgentLoop._run_agent_loop`，保留 `IX_*` 与 checkpoint） | **Assistant 替换**（`AssistantBridge.respond` 返回 `(intent, reply)`） |
| **原生记忆冻结** | NanoBot 长期记忆开启 | `memory_type=rewrite`（`evaluation-type=trajectory`） | `memory_condition=nanobot_file_memory` | `use_profile_memory=True`、`use_key_info_memory=False` |
| **特殊采集与隔离** | 记录 `first_learned_by`（`inferred`/`ask`/`proactive_disclosure`）；`restrict_to_workspace=true` | subtask 边界挂 **实际公开反馈 Collector**（与数据集预设 `interactions` 分离） | 主线 `commit`，probe 严格 `checkpoint→read_only→discard` | 过滤 `intent/sub_intents`；导出 `IR/IC_explicit|implicit` 及 NAT/COH/PA/EA/RR |

---

## 5. 方法体系与 RSI 更新器

### 5.1 方法注册表

| Method ID | 来源与定位 | 核心行为 |
| --- | --- | --- |
| `native` | 各库原助手 | 流程贯通参照（M0） |
| `stitch_official` | 官方 STITCH 锁定提交 `11151295...`（无 Qdrant 文件模式） | 按情境/实体/事件标签检索证据（缺上游记 `blocked`；降级须名 `STITCH-adapted`） |
| `stateforge` | 论文 §7 重实现 | 状态折叠、显式/派生要求、传递依赖失效 |
| `voi` | 论文 §4 任务泛化版 | 提问后预期价值减去提问成本（假想反馈不入历史） |
| `revoir` | 论文 §3 joint+batch 重实现 | 联合意图粒子、候选动作、提问与行动后纠正估值 |
| `ours` | **v1 冻结为旧 pilot `p3`** | 证据约束多适用性解释（persistent/one-off/scoped/revocation）+ scope/revision 边界提问 + 持久状态 `z` |

### 5.2 RSI 策略更新器（`methods/rsi.py`）

- **策略空间 `θ`**：严格限定 4 个旋钮 `confirm_threshold`、`question_max`、`retrieval_top_k`、`verify_steps`，与原生记忆 `M` 彻底解耦。
- **更新约束**：每个校准 case 最多接受 **1 条**规则变更，必须绑定至少 1 个真实公开 `evidence_event_ids`；严禁读取隐藏画像、未来任务或 judge/self-report。
- **冻结与校验**：校准结束后按 canonical JSON 计算 `SHA256` 作为 `theta_hash`，测试后缀每 case 校验 `theta_hash` 恒定。
- **三臂对照**（默认作用于 `ours`）：`fixed_theta`、`updated_theta`、`fixed_theta_plus_summary`（等长摘要 token 上限 = 规则 JSON token 数，记 `stage=summary`）。

---

## 6. 实验矩阵与三层数据集（Smoke / Subset / 主实验）

- **统一矩阵**：`M0`（native 4 格）、`M1`（4 baseline × 4 = 16 格，工程验收核心）、`M2`（`ours` 4 格）、`M3`（RSI 3 臂 × 4 = 12 格）。
- **实验序列**：`E0`（Smoke 贯通）→ `E1`（方法主对比）& `E2/E3/E4`（历史扰动 / 偏好突变 / ask-act & send-wait 机制实验）→ `E5`（RSI 三臂冻结）→ `E6`（RSI k 曲线与持续更新）→ `E7`（记忆对照 / `ours` 消融 / 多基座扩展）。
- **三层数据集与 Dev 隔离**：
  - **Dev 开发集（绝不进测试）**：Pi `law_trainee`、Vita `U202619`、LifeSim 每类第 2 条（首轮 `event_childcare_37022754`）、MemPA `user_b`。
  - **Smoke（`E0`）**：Pi `researcher` `001/004/006`（3 tasks）；Vita `U010122`（10 subtasks）；LifeSim `event_childcare_154910448` 前 2 events；MemPA `user_a` `1-15`（交互）+ `1-108` 整库 1 次（计分）。
  - **Subset（`E1-Subset`/`E5-Subset`/`E6`/`E7`）**：Pi 4 测试 persona × 按 `episode.yaml` 前 6 项（24 tasks，RSI 跑全 20 项）；Vita 8 用户 112 subtasks（覆盖 `update=28`/`proactive=23`）；LifeSim 8 类场景各 1 人共 80 events；MemPA `user_a` 全序列（99+33）。
  - **主实验（`E1-Main`/`E5-Main`）**：Pi 4 测试 persona 80 tasks；Vita 55 测试用户 761 subtasks；LifeSim 分层 24 用户 240 events（或全量 112 用户 1,120 events，显式排除 `long_horizon`）；MemPA 3 测试用户 `user_a/c/d`（297+99）。

---

## 7. 产物 Schema 与验收标准

- **结果目录**：`results/<experiment>/<benchmark>/<method>/<model>/<run_id>/attempts/<attempt_id>/{native,logs,traces,state,usage.jsonl,checks.json,status.json}` + `summary.json`。
- **统一状态词表**：`not_started | blocked | smoke_passed | formal_passed | failed | skipped`。
- **Attempt 策略与去重键**：`summary.json` 默认取 `latest_successful`；去重键 `(run_id, benchmark, method, model, user, case, repeat, variant)`，评分失败重评不重复计样本。
- **验收底线**：M0 原生流程贯通、M1 16 格闭环留痕、隐藏字段隔离与 probe 哈希不变、RSI 证据溯源与 `theta_hash` 恒定、主表单元格全链路可反查。
