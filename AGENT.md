# I3Agent 工程约定

适用于全仓库。详细设计见 [design.md](design.md)，相对原 benchmark 的改动见 [modify.md](modify.md)。

## 执行边界

- Mac 禁止实验。当前 SLAI-PC 也暂停新运行：只读审阅、编辑和 Git 同步；不启动测试、benchmark、模型调用/服务或计划任务。
- 后续恢复执行由运维负责，可自行 debug 接入代码/配置，记录原因、commit、有效配置和新 run；保留失败证据。不重启 Windows，不干扰其他服务。
- 当前只做四 baseline × 四 benchmark 的 16 格单 case smoke。ours 不在本轮，native 仅可选诊断；唯一清单为 AGENT/smoke2_matrix.json。
- smoke 验证接入正常结束与原产物/适用评测可解析，不要求任务 reward=1，也不扩成跨事件、probe、演化或科研效果验证。

## 目录与职责

- 四个原 benchmark 在根 Pi-Bench/、VitaBench-2.0/、MemPABench/、LifeSim/；原数据、评测器、工具和运行语义不改。
- methods/ 放通用策略、Controller/RPC/网关；adapters/ 放原生 worker 与 hook；tools/ 放 Python 命令、验收、统计、监控实现。
- scripts/ 主要是 .sh，公共环境与调度日志统一在 common.sh；Windows 专用入口仅放 scripts/windows/。禁止把 Python 实现和启动器堆入 AGENT/。
- config/ 管参数与选样；secret/本机路径只放 ignored local 配置。不要在脚本、日志、Git 中写明文 key。
- AGENT/ 仅留当前任务、矩阵、统计/结果简报。重复规则、旧快照、机器明细不放这里；历史文档用 Git 追溯。

## logs 与 results

- logs/：stdout/stderr、异常、规划/模型调用审计、usage、检查器输出、调度、监控和运维记录。
- results/：manifest、实际 worker_config/command、selection、native 输出/评测输入、真实 traces、state、scores、checks、status 和汇总。
- 两边以 <experiment>/<benchmark>/<method>/<model>/<run>/attempts/aNN 对应；manifest 记录日志路径。参考完整 tree 见 design.md II.6。
- 原生 sim_log 等真实会话/评测输入属于 results/native，即使原 benchmark 将其命名为 logs，也不能当作普通诊断日志丢弃。
- 旧 attempt 不搬不改；读取器兼容旧 attempt/logs、gateway.jsonl。新运行写根 logs，不创建新的混放布局。
- 调度日志在 logs/dispatch；人工运维记录在 logs/operations.md；统计机器明细在 results/accounting；面向负责人的报告在 AGENT/min_stat.md。

## 代码、配置和验收

- 公开 Observation → 合法 Action；actor 不读隐藏目标/rubric/未来任务/Judge 标签；假想反馈不当作真实历史。
- 每个 worker 独立环境。Windows venv 与 WSL/Linux venv 分开，模型 endpoint/slot/context 按实际配置记录，不把并发上限当可用上下文保证。
- 默认 plan-only，--execute 才执行；当前暂停期间不运行任何这些入口。旧 Windows 计划任务路径已变化，后续运维重建，不整体启用旧任务。
- 非法动作限次修复，失败明确记录，不能静默 native fallback；缺环境/上游记 blocked。completed 不自动等于 checks=passed。
- Pi/MemPA 原生接入/验收仍待运维实际确认。Vita 单 subtask 仅 adapter 选样，记录原数据与原 case hash；完整实验不启用 smoke 选项。
- 调试用新 run/attempt，不覆盖旧轨迹；只清理本次 owned 进程树。重评分可用同一冻结轨迹，不能重复计交互样本。
- 基准 hook、选样或兼容修改须追加 modify.md：原因、影响、原语义边界、验证证据或未测状态。注释解释原因和边界，避免逐行复述。
- 正常授权时检查与变更匹配；当前不做测试，交付必须注明未测，不能用静态阅读声称跑通。
- token 统计分本地 Qwen/远程 Judge、角色/阶段/模式；失败重试单列；reasoning/cache 子集不重复累加，缺失写 unknown。旧报告不能冒充新版 smoke 实测。

## 文档与同步

- design.md 严格两大部分：IDEA 只写数学公式、概念流程图、概念及模型限定；工程规约写实现、目录、运行、验收与实验工程。
- 根目录只保留 AGENT.md，不创建 AGENTS.md 或其他规则副本。
- README 必须说明依赖安装、各环境、全部实验入口和未实现边界；AGENT.md 是简明约束；当前交接在 AGENT/，不重建重复 docs/agent_ops/handbook。
- 本地改 → Git commit/push → SLAI-PC Projects/I3Agent pull；同仓库/分支/commit，环境、资源、凭据和运行产物允许本机差异。pull 不自动运行任何任务。
- 文件默认保存在项目本地；明确要求上传才上传。本轮已授权 Git/SLAI-PC 同步；不把参考项目或大资源复制进 Git。

## Qwen4 单基座 v1

四张独立 H100 的 12 小时任务文件在 `AGENT/exp_v1_slai_qwen4/`。采用来自实验计划的论文最小面板，运行范围、开发冻结和人审见 README 的 Qwen4 v1。该目录替代旧 16 格 smoke 作为本轮任务入口。
