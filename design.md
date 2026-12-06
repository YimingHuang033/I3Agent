# I3Agent 设计文档（DPSK 第一版）

> 本文把 Notion「实验记录 & 工程设计」中的研究问题、受控 pilot 结论，与
> [I3Agent 四基准工程规约 v2](../../Idea/I3Agent-四基准工程规约.md) 的工程决策合并为一份可执行设计。
> 本文是设计说明，不是实验结果；四个 benchmark 的新矩阵尚未实跑。

- **文档版本**：DPSK-0.1
- **编写者**：Claude Code（当前会话模型：DeepSeek-Flash）
- **编写时间**：2026-12-06 23:15 CST
- **来源**：
  - Notion 页面：<https://app.notion.com/p/3ff200d7109280699628d1cf59d08625>
  - Notion 本地快照：`backup/docs/project/notion-experiment-section.md`（2026-11-03/04）
  - 工程规约 v2：`Idea/I3Agent-四基准工程规约.md`
  - 审阅 board：`board.md`
  - 旧 pilot 实现：`backup/NovOurs/novours/`

---

## 1. 研究问题

I3Agent 研究多轮个人助手中的**长期意图状态**：当用户当前请求省略了历史偏好时，助手能否区分

1. **仍然有效、只是当前没说**的偏好；
2. **已经被用户修改**的旧偏好；
3. **只在某个范围/某一次例外中有效**的旧规则；
4. **信息不足、必须澄清**的情况。

核心主张是：把“证据、来源、适用范围、修订关系”显式记录为意图状态，并用它决定“先问、直接做、还是等待”，应当比仅做历史检索或只看当前会话更稳。研究关注的不只是最终得分，还包括：

- 首次直接行动是否正确（不靠反复追问）；
- 纠正后是否长期保留；
- 提问是否必要、是否重复确认；
- 无依据断言是否减少；
- 成本（token、调用、墙钟）是否可接受。

### 1.1 概念模型

情景 `s = (I, E, G)`：

- `I`：可见历史与资料；
- `E`：触发事件/当前请求；
- `G`：用户真实目标（隐藏，仅环境与评测可见）。

每轮助手决策：

```text
aₜ₊₁ = π(I, E, Hₜ, zₜ, θ, A)
```

- `Hₜ`：本场已执行动作及真实返回，只含公开事件；
- `zₜ`：方法内部证据项、信念粒子、候选动作、候选问题；
- `θ`：RSI 可校准的 workflow 旋钮与规则；
- `A`：原生环境允许的动作（`ask` / `respond` / `tool` / `wait`）。

三类状态严格分离：

| 状态 | 内容 | 归属 | 生命周期 |
| --- | --- | --- | --- |
| `M` | 原生事实记忆（NanoBot `MEMORY.md`、Vita `BaseMemory`、MemPA file memory、LifeSim `user_preferences`） | 各 benchmark | 遵循原生跨 case/session 机制；不写入 `θ` |
| `z` | 方法证据、信念、候选动作/问题 | `methods/` | 同用户跨 case 可延续；MemPA probe 必须 checkpoint → restore → discard |
| `θ` | RSI 旋钮与规则记录 | `methods/rsi.py` | 校准期每 case 最多改 1 条；冻结后 `theta_hash` 恒定 |

隐藏目标 `G`、rubric、模拟器内部状态、judge 标签**不得**进入 actor/controller 的 Observation，也不得写入 `z` 或 `θ`。

---

## 2. Notion 受控 pilot：已得到的结论与边界

Notion 记录的是 2026-11 的**受控文本偏好实验**，不是本工程的新四库原生矩阵。它提供了研究动机和失败模式，但不能把其分数填入新矩阵。

### 2.1 设计

- 四个来源：Pi-Bench、LifeSim、MemPABench、ProAgentBench 的**场景/上下文改造**，不是原生工具执行。
- 条件：S（历史偏好仍有效）、R（历史偏好已被替换）、U0/U1（公开信息相同、私有目标相反）。
- 三条检查点：当前请求省略偏好 → 固定时点明确持久纠正 → 新会话再次省略。
- 每检查点最多一次澄清；动作是候选选择/commit/ask/abstain；oracle、条件标签、未来信息不进入 actor。
- 策略：
  - B0 当前会话；
  - B1 相似度 top-2 历史检索；
  - B2 全历史；
  - B3 在 top-2 中优先保留最新显式持久纠正。
- 规模：10,560 条基础任务，两模型 × 四策略；新增 B2/B3 共 42,240 条 episode（含 192 条复用）。

### 2.2 主要发现

1. **历史检索经常遗漏有效纠正。** B1 → B3 后，有效纠正证据进入新会话上下文的比例从约 12–13% 升到 100%；八个模型×来源组合的新会话**首次直接正确率**均提升。
2. **全历史不是性能上界。** Qwen 全历史合并新会话最终正确 89.98%，低于普通检索 91.88% 和纠正优先 98.86%；在 R 条件（历史已改过、之后再次纠正）全历史最终正确 67.58%，纠正优先 97.39%。这说明“多次修订消歧”是独立问题。
3. **高最终正确可能来自反复询问。** B0 新会话最终正确 Qwen 99.77%、GPT-OSS 98.84%，但首次直接正确只有 0% 和 1.34%。必须同时报告首次正确、最终正确和提问负担。
4. **真正缺信息时的提问仍不稳定。** U0/U1 首次提问率并非 100%；未提问包含猜测、弃权和非法动作，不能都算作“自信猜测”。
5. **模型与策略存在交互。** Qwen 全历史通常问得少、最终正确也更低；GPT-OSS 在 MemPA/ProAgent 上纠正优先同时降低提问并改善最终正确。评价应看组合与成本，而不是单一总分。
6. **证据与行动需要分开评价。** 规则不支持断言比例下降只是结构化断言的代理指标；无依据碰巧做对、有依据仍做错、必要澄清、重复确认要分别统计。

### 2.3 对新工程的直接含义

- 新工程必须记录**证据是否被检索到**、**证据可见后是否正确使用**、**是否无谓重问**，不能只看最终答案。
- “全历史”必须作为诊断上界，而不是默认最强基线。
- 受控 pilot 的 S/R/U0/U1 不能替代四库原生任务；新工程使用原生 runner、用户模拟器、工具、终止条件和评分器。
- Notion 的旧 `backup/ours` 代码与结果**不进入**新 `ours`；新 `ours` 冻结为旧 pilot `p3`（证据约束多解释 + scope/revision 问题 + 持久状态）。

---

## 3. 四个 benchmark 与接入原则

**总原则**：I3Agent 只替换助手的决策策略；四个库继续使用各自的启动命令、用户模拟器、工具执行器、任务顺序、终止条件、评分器与聚合。

| 维度 | Pi-Bench | VitaBench 2.0 | MemPABench | LifeSim |
| --- | --- | --- | --- | --- |
| 原生入口 | `pibench --model-id <id> --user-id <u> --task-id <t>` | `vita run --domain personalization --task-ids <u>` | `uv run mempabench run` + `score` | `PYTHONPATH=src python src/main_mp.py --seq_ids <id> --n_events_per_sequence <n>` |
| 决策替换 | Provider 包装（保留 NanoBot AgentLoop、AppWorld/文件工具、`/new`） | Assistant 子类替换（覆写 `PersonalizationAgent.generate_next_message`，保留工具格式/reset/process_interactions） | Provider 包装（包装 `AgentLoop._run_agent_loop` 的 `LLMProvider`，保留 `IX_*` 校验、checkpoint、world tools） | Assistant 替换（`AssistantBridge` 替换 `AssistantAgent.respond`，返回 `(intent, reply)`） |
| 原生记忆 | NanoBot 长期记忆开启 | `memory_type=rewrite` | `memory_condition=nanobot_file_memory` | `use_profile_memory=True`、`use_key_info_memory=False` |
| 动作空间 | ask/respond/tool（AppWorld+文件） | ask/respond/tool（外卖/到店/OTA） | ask/respond/tool（含 `IX_*`；`wait` 映射 suppress） | ask/respond（无工具）；必须输出 `diagnostics.intent` |
| 关键追踪 | `first_learned_by`（inferred/ask/proactive_disclosure）、`learned_at_turn`；`restrict_to_workspace=true` | subtask 边界的实际公开反馈 Collector（与预设 `interactions` 分离） | 主线 commit；probe checkpoint→read_only→discard；不读 simulator/GT/self-report | 导出 scene 时过滤 intent/sub_intents；`IR/IC` explicit/implicit 分开 |
| 路径隔离 | 独立作业副本隔离 `outputs/` 与 workspace | 独立输出路径隔离 `data/simulations/` | `MEMPA_WORKSPACE_ROOT`/`MEMPA_RUNS_ROOT` | 独立作业副本隔离 `logs/` 与 Chroma |

### 3.1 为什么采用 Controller + Worker

四库依赖冲突：

- Pi `>=3.11` + Docker/AppWorld；
- Vita `>=3.10`；
- MemPA `3.12 + uv + mcp 1.x` + Docker 记忆服务（可选）；
- LifeSim `3.10 + torch/chromadb`。

因此控制器不 `import` 任何原生 benchmark 代码。每个 benchmark 在独立 venv/uv/Docker 中运行一个 worker；worker 通过 JSONL RPC 向 controller 请求动作。controller 只接收公开 `Observation`，返回合法 `Action`。

```mermaid
flowchart LR
    subgraph C["Controller"]
        RUN["scripts/run_one / run_matrix"]
        M["methods/ (4 baseline + ours)"]
        R["methods/rsi.py"]
        GW["Audited Model Gateway"]
        RUN --> M
        M <--> R
        M --> GW
    end
    subgraph W["Benchmark Workers"]
        P["Pi worker"]
        V["Vita worker"]
        A["MemPA worker"]
        L["LifeSim worker"]
    end
    M <-->|"JSONL RPC"| P
    M <-->|"JSONL RPC"| V
    M <-->|"JSONL RPC + checkpoint"| A
    M <-->|"JSONL RPC + intent"| L
    P & V & A & L -->|"user/judge/native LLM"| GW
```

### 3.2 统一接口

`methods/base.py` 定义：

```python
class HistoryEvent(TypedDict):
    id: str
    role: Literal["system","user","assistant","tool"]
    content: str
    action: NotRequired[dict]
    tool_call_id: NotRequired[str]
    tool_result: NotRequired[str]

class Observation(TypedDict):
    native_ids: dict[str,str]
    context: dict[str,Any]
    history: list[HistoryEvent]
    tools: list[dict]
    capabilities: list[ActionType]
    control: NotRequired[dict]

class Action(TypedDict):
    type: ActionType
    text: NotRequired[str]
    name: NotRequired[str]
    arguments: NotRequired[dict]
    diagnostics: NotRequired[dict]
```

强约束：

- 动作必须符合 `capabilities`；`tool` 必须在 `Observation.tools` 中；`source_ids` 必须存在。
- 非法动作最多 1 次带错误信息的重生成；二次仍违规则 case 记 `failed`，不静默降级。
- 假想反馈只写内部 planning 日志，不写 `history`、`M` 或 `z` 的公开部分。
- `control.force` 只在机制实验启用；主实验/RSI 由 schema 禁止。

---

## 4. 方法体系

### 4.1 冻结名单

| Method ID | 来源 | 核心机制 | 备注 |
| --- | --- | --- | --- |
| `native` | 各库原助手 | 原生 prompt + 工具循环 | 仅流程参照 M0 |
| `stitch_official` | STITCH 官方 `11151295...`（无 Qdrant 文件模式 + 本地 embedding） | 情境/实体/事件标签检索 | `vendor/stitch` 或 embedding 缺失时 `blocked`；降级版必须叫 `STITCH-adapted` |
| `stateforge` | 论文 §7 重实现 | 状态折叠、显式/派生要求、传递依赖失效 | 论文重实现，非作者原码 |
| `voi` | 论文 §4 任务泛化版 | 预期提问后收益 − 提问成本 | 假想反馈只内部估值，计入预算 |
| `revoir` | 论文 §3 joint+batch 重实现 | 联合意图粒子、候选动作、提问/纠正估值 | 假想反馈只内部估值，计入预算 |
| `ours` | 旧 pilot `p3` 冻结为 v1 | 证据约束多解释（persistent/one-off/scoped/revocation）+ scope/revision 问题 + 持久状态 | 后续新算法用 `ours_v2` 并单列 |

### 4.2 方法在四库中的行为

- **Pi**：用可见前序任务与 workspace 辅助；在真实追问与 AppWorld/文件工具间权衡；记录 hidden intent 的习得方式。
- **Vita**：基于可见历史与当前 memory 决定澄清或调用服务工具；subtask 边界采集实际公开反馈。
- **MemPA**：在 checkpoint 可见历史与 `IX_*` 工具上做设置选择与消息生成；probe 只读并丢弃；仅主动联络 probe 评估 `wait/suppress`。
- **LifeSim**：按 scene 与跨事件可见历史在原 2 轮内决定追问或建议，并同步产出 `diagnostics.intent`。

### 4.3 `ours` v1 的最小算法

`ours` v1 冻结为旧 pilot 的 `p3`：

1. 用 `fold` 把公开对话折成证据项，允许并保留多个竞争解释：persistent default、one-off exception、scoped rule、revocation、other context、unknown。
2. 每个证据项带 `source_ids`、`scope`、`revision_of`、`depends_on`；传递依赖失效。
3. 生成候选动作和候选问题；问题优先询问 scope/revision 边界（一次性 vs 长期、哪个情境、撤回 vs 例外）。
4. 对每个候选动作估计各解释下的目标满足度；若存在“所有解释都可接受”的动作，优先直接做。
5. 否则比较“直接做”和“先问”的预期价值；问题成本 > 动作价值时直接做。
6. `z` 保存证据项、解释、问题计数和候选动作；`θ` 保存 RSI 旋钮。

这不是训练方法，也不声称全局最优；它只在一个固定的候选空间与预算内做策略选择。

---

## 5. RSI：用同一用户的前序 case 校准 workflow

首轮 RSI **只作用于 `ours`**；架构允许扩展至 baseline。

### 5.1 θ 空间

```json
{
  "theta_version": "1.0",
  "knobs": {
    "confirm_threshold": 0.6,
    "question_max": 2,
    "retrieval_top_k": 5,
    "verify_steps": 1
  },
  "rules": []
}
```

规则：

```json
{
  "id": "r_001",
  "scope": "work|personal|global",
  "key": "confirm_threshold|question_max|retrieval_top_k|verify_steps",
  "old_value": 0.6,
  "new_value": 0.3,
  "evidence_event_ids": ["e014"],
  "effective_at": "case_002",
  "status": "active"
}
```

### 5.2 更新与冻结

1. 每个校准 case 结束，更新器只读本 case 的公开对话与工具返回；最多接受 1 条规则。
2. `evidence_event_ids` 必须非空且命中 `traces/<user>/<case>.jsonl` 的真实公开事件；隐藏画像、未来任务、gold/judge/self-report 禁止进入。
3. 校准结束冻结 θ，canonical JSON（`sort_keys=True, separators=(",", ":")`，浮点 4 位）SHA256 为 `theta_hash`；测试后缀每 case 校验恒定。
4. 三臂：
   - `fixed_theta`：全程 θ₀；
   - `updated_theta`：前 k 个校准 case 更新，测试后缀冻结 θ_k；
   - `fixed_theta_plus_summary`：θ₀ 冻结；同一 actor 对校准期公开反馈生成摘要，token 上限等于 `updated_theta` 规则 JSON 的 token 数，存 `state/<user>/summary.txt`。

### 5.3 切分

- 主 RSI：Pi 前 5 后 15；Vita 前 3 后余下；LifeSim 前 3 后 7；MemPA 前 3 个实际主线 session 校准，余下 96 冻结，33 个 probe 保持原 cut point。
- k 曲线：共同测试后缀 Pi `第 6–20 项`、Vita `V6–V_end`、LifeSim `L6–L10`、MemPA 第 6 个实际主线 session 起。k 曲线与主 RSI 是两组实验，分开制表。
- Dev 开发集（绝不进入测试层）：Pi `law_trainee`、Vita `U202619`、LifeSim `event_childcare_37022754`、MemPA `user_b`。

---

## 6. 实验矩阵与数据层

### 6.1 矩阵

| 代号 | 组成 | 格数 | 用途 |
| --- | --- | --- | --- |
| M0 | `native` × 4 库 | 4 | 原生流程/评测贯通 |
| M1 | 4 baseline × 4 库 | 16 | 核心工程验收矩阵 |
| M2 | `ours` × 4 库 | 4 | 主方法 |
| M3 | 3 RSI 臂 × 4 库 | 12 | 策略校准与冻结 |

E0 = M0 + M1 + M2（24 格，1 基座、1 重复）。
E1 = M1 + M2（20 配置/基座）。
E5 = M3（12 配置/基座）。
E6 = k 曲线 + 持续更新，单独制表。

### 6.2 三层数据

**Smoke（E0）**

| 基准 | 选样 | 关键点 |
| --- | --- | --- |
| Pi | `researcher` 的 `researcher_task_001`、`_004`、`_006` | 含 001/004 → 006 依赖链，验 workspace 延续、AppWorld 工具、PROC/COMP |
| Vita | `U010122`，10 subtasks，`memory_type=rewrite` | 跨 subtask 记忆、服务工具、simulation JSON、用户聚合 |
| LifeSim | `event_childcare_154910448`，`--n_events_per_sequence 2` | 跨事件偏好记忆、每轮 `(intent, reply)`、eval→metric |
| MemPA | 交互：`user_a --acc-range 1-15`；计分：`user_a --acc-range 1-108` + score | 交互验 `evolv_01` 提交与 `pre_01` 回滚；计分验 33 probe |

**Subset**

- Pi：`researcher`、`Financier`、`marketer`、`pharmacist` 各取 `episode.yaml` 前 6 项（24 tasks；**严禁按编号排序**；`marketer` 前 5 是 005、011、015、004、001）。
- Vita：`U010122`(10)、`A891207`(20)、`B471882`(14)、`B865629`(16)、`D975700`(11)、`F360923`(11)、`J681677`(16)、`K585155`(14)，共 8 users / 112 subtasks。
- LifeSim：8 大场景各取第 1 条，共 8 users × 10 = 80 events：
  `event_childcare_154910448`、`event_dining_26048991`、`event_education_201818308`、`event_elderlycare_15246257`、`event_entertainment_50094292`、`event_mental_health_310983391`、`event_sport_health_357218472`、`event_travel_314421839`。
- MemPA：`user_a` 完整时间线（94 普通 + 5 forced + 33 probe）。

**主实验**

- Pi：4 persona × 20 = 80 tasks；单基座 1 重复起，正式 leaderboard 补 `--run 3`。
- Vita：排除 `U202619` 后 55 users / 761 subtasks；`groundtruth` 仅 oracle。
- LifeSim：8 类 ×3 条 = 24 users / 240 events（标准）；预算充足扩至 112 测试用户 / 1,120 events；**显式排除 `long_horizon`**（119 组重复 ID 冲突）。
- MemPA：排除 `user_b` 后的 `user_a`、`user_c`、`user_d`，3 users / 297 主线 + 99 probe；样本仅 3–4 人，不做跨用户显著性，只逐用户列值。

### 6.3 机制实验

- **E2 历史扰动**：Vita `U010122/sub_U010122_8`；`@original`、`@scope`、`@correction`、`@irrelevant`、`@rejected`；注入点在 `PersonalizationAgent` 可见记忆/历史通道；先干跑确认原记忆读到。计分：两版动作均正确的对数 / 有效对数。
- **E3 偏好突变**：Vita `sub_8 → sub_9`；`@keep` (A→A)、`@once` (B→A)、`@persistent` (B→B)；经原用户消息通道在执行前送达；V9 原历史冲突或接口无法送达则记 0 并登记阻点。另附 MemPA 自然变更 `pre_01 → evolv_01 → fin_08`。
- **E4 交互决策**：Pi `researcher_task_002`，两个前缀各强制 ask/act 跑 4 条局部分支 + 开场自由/全程 act 2 条整场轨迹；MemPA `fin_09`/`fin_23` 各强制 send/suppress 共 4 条分支。冻结前缀时登记 turn/event_id 与 workspace 快照。

所有机制变体标为 `原始 ID @ 条件`，不与原生 leaderboard 分数混报。

---

## 7. 记录、预算与产物

- **配置优先级**：CLI > experiment > benchmark > model > default。
- **目录**：`results/<experiment>/<benchmark>/<method>/<model>/<run_id>/`，含 `manifest.json`、`attempts/<id>/{native,logs,traces,state,usage.jsonl,checks.json,status.json}`、`summary.json`。
- **状态枚举**：`not_started | blocked | smoke_passed | formal_passed | failed | skipped`。
- **Attempt 选择**：默认 `latest_successful`；manifest 保留全部 attempt。
- **去重键**：`(run_id, benchmark, method, model, user, case, repeat, variant)`；评分失败重评不新增交互、只计一次。
- **统计**：按用户 cluster bootstrap（1000 次）；MemPA 3–4 人不做用户级显著性，逐用户列值。
- **预算**：首轮 `repeat_count=1`；`max_calls_per_case=100`、`max_tokens_per_case=120000`；超预算记 case 失败并写 usage/status。
- **成本**：`usage.jsonl` 按 role/stage/call_id 记录 input/output tokens、耗时、retry、error；单独记 `summary`/`rsi_update`。

---

## 8. 隔离与安全

- 隐藏字段（gold、rubric、simulator interior、judge、future tasks）只留在原生归档；actor/controller 的 Observation 不含。
- Pi `restrict_to_workspace=true`；simulator/evaluator 与 actor 尽量进程/权限隔离。
- MemPA probe：主线 `commit`，probe `read_only + skip_consolidation + discard`；probe 前后主线状态哈希一致。
- 假想反馈只写 planning 日志，不写 `Hₜ`、`M`、`z` 的公开历史。
- 凭据只存环境变量名；日志不写明文 key。
- 并发按 run 隔离 workspace、端口、数据库、输出；一个逻辑样本只计一次。

---

## 9. 验收

| 项 | 通过条件 |
| --- | --- |
| 原生流程贯通 M0 | 同一源码与原助手，直接运行与经项目脚本运行得到一致阶段、case 顺序、工具通道、评测入口；冻结轨迹可交原 evaluator。 |
| M1 16 格 | 每格 `checks.json` 有“真实助手决定 → 原生返回 → 原生终止 → 原评测产物”闭环；工具环境至少 1 次真实工具返回；LifeSim 验 `intent/reply`。 |
| 隔离与持久化 | 带标记隐藏字段 actor/controller 读不到；跨会话验单次例外到期与长期纠正；MemPA probe 前后主线哈希一致；重启恢复匹配。 |
| RSI 与预算 | 规则证据命中真实 `event_id`；冻结后 `theta_hash` 恒定；等长摘要 token 可复查；评分失败重评只计一次。 |
| 可追溯 | 从 `reports/index.json` 任一单元格反查 run/attempt/case/原生分数/对话/工具/脚本配置。 |

---

## 10. 当前风险与 blocked 项

| 项 | 状态 | 说明 |
| --- | --- | --- |
| Pi Docker 镜像 | 未拉取 | 需固定 `zzzhr97/pi-bench` digest |
| Vita `models.yaml` | 只有 example | 需填 actor/user/evaluator 端点与 key |
| MemPA OpenRouter/Docker | 未配置 | `nanobot_file_memory` 无服务；mem0/memos 另列 |
| LifeSim embedding | 未下载 | `Qwen3-Embedding-0.6B` |
| STITCH 官方上游/venv | 当前快照缺失 | `vendor/stitch` 需从锁定 commit 安装，否则 `blocked` |
| 模型端点/凭据 | 未提供 | 需 `config/models/*.yaml` + 环境变量 |
| 机制实验 fixtures | 待构造 | E2/E3/E4 的注入文本、预期动作、快照格式 |
| MemPA 计分 smoke | 高成本 | 完整 99+33 中位数约 21.2h；交互 smoke 用 `1-15` |

这些项不影响写代码，但影响 smoke/正式运行；缺失时 `scripts/check_env.py` 和 `checks.json` 记为 `blocked`。

---

## 11. 参考

- Notion：<https://app.notion.com/p/3ff200d7109280699628d1cf59d08625>
- 工程规约 v2：`Idea/I3Agent-四基准工程规约.md`
- 审阅 board：`board.md`
- Pi-Bench：<https://github.com/Simplified-Reasoning/Pi-Bench>
- VitaBench 2.0：<https://github.com/meituan-longcat/VitaBench-2.0>
- MemPABench：<https://github.com/mempabench/mempabench>
- LifeSim：<https://github.com/sii-research/lifesim>
- 旧 pilot：`backup/NovOurs/`
- 旧 Notion 快照：`backup/docs/project/notion-experiment-section.md`
