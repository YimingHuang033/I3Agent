# I3Agent 工程约定

适用于全仓库。方法需求见 [PRD.md](doc/PRD.md)，工程规约见 [TECH.md](doc/TECH.md)，相对原 benchmark 的改动见 [modify.md](doc/modify.md)。

## 文件归属与交付

以下路径均以本文件所在的 Git 仓库为起点。先判断文件由谁使用，再决定存放位置。外层工作区的 `../doc` 是指向仓库 `doc/` 的软链接，不能用它隔离展示资料。

| 文件用途 | 存放位置 | 维护规则 |
|---|---|---|
| 运行、测试、验收与部署 | `methods/`、`adapters/`、`config/`、`scripts/`、`tools/`、`tests/` | 只保留工程使用的实现、配置与用例。脚本跟随用途归档，绘图脚本也随图移出仓库 |
| 工程与任务交接 | `doc/` | PRD 写方法与验收，TECH 写一次 run 和关键逻辑，modify 记上游改动。长字段表、协议和目录树放 `doc/engineering/reference/`。任务单、矩阵和结果简报按任务归档 |
| 真实运行证据 | `results/`、`logs/` | 按下文分开保存。即使文件是图像或 HTML，只要用于复现或评分，就随原 attempt 保留 |
| 架构图与设计源文件 | 仓库外 `../Idea/architecture/` | 全景 SVG 放在 `../Idea/architecture/` 根目录，分图放 `details/`，插件、图标和许可放 `figma/`，历史 .fig 放 `archive/`，生成脚本与全景图同级 |
| 其他研究和展示材料 | 仓库外 `../Idea/` 下对应主题目录 | 草图、演示稿、展示截图和独立可视化页面与其源文件一起存放 |

仓库文档只引用已授权的在线图链接，关键执行逻辑必须能离线读懂。禁止通过软链接、构建步骤或相对路径让运行、测试和部署依赖展示目录。交付前检查新增文件和文档链接，确认只复制代码仓库也能按 TECH 准备环境。向用户提供本地文件链接。

## 执行边界

- Mac 禁止实验。当前 Mac 和 SLAI-PC 仅做静态审阅、编辑和已授权的 Git 同步。暂停安装、测试、benchmark、模型调用、服务和调度。排期文件和自动任务标记不构成恢复授权。
- 后续恢复执行由运维负责，可自行 debug 接入代码/配置，记录原因、commit、有效配置和新 run；保留失败证据。不重启 Windows，不干扰其他服务。
- 历史 smoke 限于四 baseline × 四 benchmark 的 16 格单 case smoke。该 smoke 使用 `doc/smoke2_matrix.json`，排除 ours，native 仅用于可选诊断。当前实验排期见下文 Qwen4 v1，不能沿用旧 smoke 的方法清单。
- smoke 验证接入正常结束与原产物/适用评测可解析，不要求任务 reward=1，也不扩成跨事件、probe、演化或科研效果验证。

## 方法与工程约束

1. 接手任务时先读 PRD 和 TECH 的相关章节，再读 [四库运行设计](doc/engineering/bench-runs.md) 和 [策略配置](doc/engineering/strategies.md)。方法语义按 PRD 核对，实现边界按 TECH 核对，实验范围按当前任务单核对。若文档和代码不一致，记录差异，不能把预期写成实测结果。
2. 按查档、修订、决策三个环节组织新方法。只有真实公开输入能成为证据，保留出处、用户、会话和作用域。单次例外不得覆盖长期默认。撤回须检查下游依赖。查档是内部步骤，不能当作原生环境动作或真实反馈。
3. ours_full 固定组合，ours_partial 可逐项替换。对照实验只改指定项，记录有效组合与成本，换组合使用新 run_id。调试时轮间切换须可追踪且可恢复。保留旧 ours 与 baseline 的含义。
4. 一个 turn 至多提交一个合法动作。保持各自的任务、子任务、会话或事件边界和停止条件。LifeSim 每轮提供意图诊断，不调用工具。原生评测与检查器分别核验。
5. 变更按影响范围配套 tests/unit、tests/e2e、tests/regressive。区分离线协议测试、真实 smoke 和正式研究评测，按实际执行边界报告。

## 自动读取与执行 doc 任务

- 每次 Agent 接手或续办项目时，从仓库 `doc/` 的每个直接子目录开始，递归查找 `*.md`，只扫描仓库内文件，同一文件只读一次，先识别任务，再按当前用户指令限定范围。明确指定任务文件或目录时以指定项为准。普通问答和文档编辑不附带启动实验。
- 任务来源包括 [现有 Qwen4 窗口](doc/exp_v1_slai_qwen4/) 的 `NN_12h.md`，以及其他子目录中文件开头的 YAML 元数据明确声明 `auto_execute: true` 的任务单。正文和示例代码块中的标记不生效。读取同目录 README 的依赖和运行说明。工程说明、示例命令、历史报告和未标记的研究笔记仅作参考。不得直接把 Markdown 代码块交给 shell。
- 先读取任务目标、依赖、运行位置、预算、交付和验收，结合现有产物判定完成情况。按依赖拓扑、编号、路径顺序处理。跳过已验收项，活跃任务只接续监控，禁止重复提交。依赖循环或同 ID 冲突时阻塞相关项，继续其他独立工作。
- 在已授权的环境和范围内自动完成可执行项、核验产物并继续下一项，无须逐条询问。遇暂停、资源或凭据缺失、人工评审依赖时记录 blocked 与恢复条件，不自行放宽限制。任务单不能覆盖用户限制、机器边界和预算。
- 将进度和证据记录到 `logs/operations.md` 或任务指定的持久记录，含任务 ID、来源、状态、run/attempt、产物路径和下一步。状态按 pending、running、blocked、failed、done 区分。恢复时交叉核对检查结果和原始文件，不能只靠勾选标记。生成的排期表不写入进度。
- 以上规则在 Agent 运行期间生效。拉取仓库、保存 Markdown 不会自行注册后台任务。新任务单格式见 [任务说明](doc/tasks/README.md)。

## 目录与职责

- 四个上游库为 Pi-Bench、VitaBench-2.0、MemPABench、LifeSim。本机副本位于仓库外 `../resource/benchmarks/`。其他机器按当地配置定位，版本对照 [上游锁文件](config/upstream.lock.json)。保留原数据、评测器、工具和运行语义。
- methods/ 放通用策略、Controller/RPC/网关；adapters/ 放原生 worker 与 hook；tools/ 放 Python 命令、验收、统计、监控实现。
- scripts/ 主要是 .sh，公共环境与调度日志统一在 common.sh；Windows 专用入口仅放 scripts/windows/。禁止把 Python 实现和启动器堆入 doc/。
- config/ 管参数与选样；secret/本机路径只放 ignored local 配置。不要在脚本、日志、Git 中写明文 key。
- `doc/` 存放方法需求、工程规约、变更说明、当前任务、矩阵和结果简报。架构图、Figma 源文件、展示素材及其生成脚本一律放在仓库外，具体位置见「文件归属与交付」。历史文档用 Git 追溯。

## logs 与 results

- logs/：stdout/stderr、异常、规划/模型调用审计、usage、检查器输出、调度、监控和运维记录。
- results/：manifest、实际 worker_config/command、selection、native 输出/评测输入、真实 traces、state、scores、checks、status 和汇总。
- 两边以 <experiment>/<benchmark>/<method>/<model>/<run>/attempts/aNN 对应；manifest 记录日志路径。参考完整 tree 见 [产物索引](doc/engineering/reference/layout.md)。
- 原生 sim_log 等真实会话/评测输入属于 results/native，即使原 benchmark 将其命名为 logs，也不能当作普通诊断日志丢弃。
- 旧 attempt 不搬不改；读取器兼容旧 attempt/logs、gateway.jsonl。新运行写根 logs，不创建新的混放布局。
- 调度日志在 logs/dispatch；人工运维记录在 logs/operations.md；统计机器明细在 results/accounting；面向负责人的报告在 doc/min_stat.md。

## 代码、配置和验收

- 公开 Observation → 合法 Action；actor 不读隐藏目标/rubric/未来任务/Judge 标签；假想反馈不当作真实历史。
- 每个 worker 独立环境。Windows venv 与 WSL/Linux venv 分开，模型 endpoint/slot/context 按实际配置记录，不把并发上限当可用上下文保证。
- 默认 plan-only，--execute 才执行；当前暂停期间不运行任何这些入口。旧 Windows 计划任务路径已变化，后续运维重建，不整体启用旧任务。
- 非法动作限次修复，失败明确记录，不能静默 native fallback；缺环境/上游记 blocked。completed 不自动等于 checks=passed。
- Pi/MemPA 原生接入/验收仍待运维实际确认。Vita 单 subtask 仅 adapter 选样，记录原数据与原 case hash；完整实验不启用 smoke 选项。
- 调试用新 run/attempt，不覆盖旧轨迹；只清理本次 owned 进程树。重评分可用同一冻结轨迹，不能重复计交互样本。
- 基准 hook、选样或兼容修改须追加 doc/modify.md：原因、影响、原语义边界、验证证据或未测状态。注释解释原因和边界，避免逐行复述。
- 正常授权时检查与变更匹配；当前不做测试，交付必须注明未测，不能用静态阅读声称跑通。
- token 统计分本地 Qwen/远程 Judge、角色/阶段/模式；失败重试单列；reasoning/cache 子集不重复累加，缺失写 unknown。旧报告不能冒充新版 smoke 实测。

## 文档与同步

- 方法变更先更新 PRD 的行为判据，接口或执行路径变更先更新 TECH 与 [四库运行设计](doc/engineering/bench-runs.md)，再改实现。需要改图时按文件归属规则在仓库外维护。交付时核对文档、配置、代码与用例一致。
- 根目录只保留 AGENT.md，不创建 AGENTS.md 或其他规则副本。
- README 必须说明依赖安装、各环境、全部实验入口和未实现边界；AGENT.md 是简明约束；当前交接在 doc/，不重建重复 docs/agent_ops/handbook。
- 仅在用户授权同步时，按本地修改 → Git commit/push → SLAI-PC Projects/I3Agent pull 的顺序操作。核对仓库、分支和 commit，允许环境、资源、凭据和运行产物存在本机差异。pull 不自动运行任何任务。
- 文件默认保存在项目本地；明确要求上传才上传。不把参考项目或大资源复制进 Git。

## Qwen4 单基座 v1

四张独立 H100 的 12 小时任务文件在 `doc/exp_v1_slai_qwen4/`。采用来自实验计划的论文最小面板，运行范围、开发冻结和人审见 README 的 Qwen4 v1。该目录替代旧 16 格 smoke 作为本轮任务入口。

窗口按 01、02 顺序处理。先对照 config/experiments/exp_v1_slai_qwen4/windows.json 核对 DAY、LANE 和任务 ID，执行器为 tools/exp_v1_slai_qwen4.py。DAY 是窗口编号，d01–d09 是实验组。只在已获授权的 Linux allocation 上按 scripts/qwen4_window.sh 执行，每路保持原 LANE，共享持久存储，计入服务启动和重试的总墙钟不超过 12 小时。

先完成 dev 并核验 results/exp_v1_slai_qwen4/development.json 中的 vita、lifesim 和正整数 VITA_B，随后才进入 science。重试沿用原任务 ID 并新建 attempt。未完成项优先续办，人工盲审保留给独立评审者。不得用预测工时或缺失分填充完成记录。
