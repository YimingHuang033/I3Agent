# I3Agent

在 Pi-Bench、VitaBench 2.0、MemPABench、LifeSim 上接入通用决策策略，保留原生用户模拟、工具、终止与评测。

**当前暂停安装、测试、实验、模型调用/服务和调度任务；Mac 禁止实验。本文所有命令均为后续运维恢复后的操作说明，本次未执行。** 当前任务仅四 baseline × 四 benchmark 的 16 格单 case smoke；后文完整实验是后续范围，不属于本轮必跑清单。

## 1. 文档和目录

- [AGENT.md](AGENT.md)：唯一的根工程规范文件，不另建 AGENTS.md。
- [design.md](design.md)：第一部分纯 IDEA/数学/概念流程/模型限定，第二部分工程规约。
- [modify.md](modify.md)：相对原 benchmark 的接入、选样、兼容变更与验证边界。
- [当前 smoke 说明](AGENT/smoke-test2.md)、[16 格清单](AGENT/smoke2_matrix.json)、[历史 token 报告](AGENT/min_stat.md)。

```text
I3Agent/
├── README.md / AGENT.md / design.md / modify.md
├── pyproject.toml / requirements.txt  Controller 依赖声明与安装入口
├── methods/                          策略、Controller、RPC、网关
├── adapters/                         四基准原生 worker/hook
├── tools/                            Python 命令、验收、统计、监控实现
├── scripts/                          .sh 入口；windows/ 为 PowerShell
├── config/                           模型、方法、基准、case 与实验配置
├── AGENT/                            当前任务、矩阵、统计/结果简报
├── logs/                             进程、模型审计、调度和运维记录
├── results/                          配置、native、traces、state、评分/验收
├── tests/                            工程契约测试
├── Pi-Bench/ / VitaBench-2.0/ / MemPABench/ / LifeSim/
├── vendor/                           STITCH upstream、embedding 等本地资源
└── .venvs/                           各自独立的 Python 环境
```

原基准、权重、环境、secret 和运行产物默认不进 Git；少量历史审阅与 accounting 参考 JSON 是已跟踪例外。SLAI-PC 唯一项目是 `Projects/I3Agent`，分支 `slai-pc/smoke`；旧 clone 在 `Projects/backup`。

## 2. 依赖与安装

### 2.1 系统与环境分层

Linux/WSL2 为 Pi/MemPA 的运行环境；Pi 还需 Docker 与原 AppWorld 服务。Windows 原生入口仅供现有 LifeSim/Vita 调度。Bash 入口使用 `bash scripts/...sh`；资源准备脚本使用关联数组，需 Bash 4+。不要用 Mac 自带 Bash 3 承担运行部署。

Controller 使用 **Python 3.11+**。共享契约直接使用 `typing.NotRequired`，因此目前接入 worker 也应选 3.11+；MemPA 按 upstream 的 **Python 3.12 / uv.lock**。LifeSim/Vita 原项目允许更早 Python，不表示这份接入层已经兼容 Python 3.10。不要复用 Windows `Scripts/python.exe` 充当 Linux venv。

Controller、每个 benchmark、官方 STITCH 各自独立环境；不把原 benchmark 的依赖全并入根 requirements。

### 2.2 Controller：requirements.txt / pyproject.toml

`requirements.txt` 使用 editable 安装本项目，实际依赖以 `pyproject.toml` 为准：

- 核心：`PyYAML>=6.0.2`；模型 HTTP/RPC 等使用 Python 标准库。
- `stitch` extra：`sentence-transformers>=3.0`，用于 Controller 中的 embedding；会引入其自身依赖，不包含官方 STITCH 子进程环境。
- `rsi` extra：`tiktoken`，用于 token 计数。正式等 token 摘要比较须记录实际 tokenizer；未安装时现有近似 fallback 不能当精确匹配。
- `dev` extra：`pytest>=8.0`，用于工程测试。

```bash
# Linux/WSL，工程根目录；后续恢复后再执行
python3.11 -m venv .venvs/controller
.venvs/controller/bin/python -m pip install -r requirements.txt
# 四 baseline 包含官方 STITCH 时，Controller 还需要 embedding 依赖
.venvs/controller/bin/python -m pip install -e '.[stitch]'
# 仅后续需要 RSI/工程测试时
.venvs/controller/bin/python -m pip install -e '.[rsi,dev]'
export I3AGENT_PYTHON="$PWD/.venvs/controller/bin/python"
```

这不是跨机器锁定文件，也不是已验证安装清单；未安装依赖或生成伪 uv.lock。需要严格复现时，运维从各自实际成功环境导出版本清单到 `results/<experiment>/...`，并保留 upstream lock 与模型版本。

### 2.3 原 benchmark 副本

```bash
bash scripts/bootstrap_benchmarks.sh /path/to/resource/benchmarks
```

脚本按锁定版本把四个原仓库放在 I3Agent 根下；已有目录不覆盖。SLAI-PC 已有资源时直接使用，不重复复制。源码/数据 hash、Pi image digest、embedding hash 见 `config/upstream.lock.json`；TO_FILL 仍是待核验。

### 2.4 四个 worker 的原始依赖

以下为新 Linux 环境的准备模板，已有环境不重建；每项须遵循对应 upstream 的 manifest/lock，安装失败记环境 blocker，不改原 requirements 绕过。

```bash
# Pi：原项目依赖 + NanoBot + 原 AppWorld 安装流程
python3.11 -m venv .venvs/pi
.venvs/pi/bin/python -m pip install -e ./Pi-Bench
.venvs/pi/bin/python -m pip install -e ./Pi-Bench/third_party/nanobot
# AppWorld 原脚本需要在 Pi 环境下运行
export PATH="$PWD/.venvs/pi/bin:$PATH"
(cd Pi-Bench && bash scripts/setup_appworld.sh)
# Docker 由运维按 upstream 配置准备并锁定 image digest，不直接升级 latest

# Vita：使用原 pyproject 的依赖
python3.11 -m venv .venvs/vita
.venvs/vita/bin/python -m pip install -e ./VitaBench-2.0

# LifeSim：保留原 requirements；兼容性须在目标平台核验
python3.11 -m venv .venvs/lifesim
.venvs/lifesim/bin/python -m pip install -r LifeSim/requirements.txt

# MemPA：在原仓库中依原 uv.lock 建自己的 Python 3.12 环境
(cd MemPABench && uv sync --locked --python 3.12)
```

`uv` 需由运维预先提供；本仓库不自动安装系统工具。MemPA 的实际 Python 在 `MemPABench/.venv/bin/python`，而默认 benchmark 配置为 `.venvs/mempa/bin/python`，必须在本机实验配置覆盖 `worker_python`；不能照抄命令后假定路径已匹配。默认 `nanobot_file_memory` 不要求外部 memory 服务；mem0/memos/simple_rag 所需服务另外部署，不能静默替换 memory condition。

原 benchmark 配置如 Vita `src/vita/models.yaml`、MemPA `.env`，仅在 ignored 本机资源中准备；先读各原仓库说明。Vita adapter 运行时会生成 attempt 专用的模型配置，勿改共享文件让并发任务互相覆盖。

### 2.5 官方 STITCH 与检索模型

除 Controller 的 `[stitch]` extra 外，还需要：

```text
vendor/stitch/                         锁定的官方源码
vendor/stitch-venv/bin/python          官方流水线的独立 Python 环境
vendor/models/Qwen3-Embedding-0.6B/     本地完整 embedding/tokenizer 文件
```

源码 commit 见 `config/methods/stitch_official.yaml`；在 `vendor/stitch-venv` 中按该源码自带的 requirements/pyproject 安装依赖（包括其实际使用的 DSPy 等），不要把 Controller extra 当作官方环境已就绪。LifeSim 同样使用上述 embedding 路径。缺源码/环境/权重时该格 blocked，不能退回 `stitch.py` adapted 实现。

### 2.6 模型、凭据和本机覆盖配置

模型模板是 `config/models/default.yaml`、`slai-pc.yaml`、`slai-pc-nothinking.yaml`。actor/user 使用 Qwen3.5-9B；Judge/live_judge 继续现有 DeepSeek economy，凭据名 `JUDGE_API_KEY`。不要在命令行、Git 或日志写明文 key。

```bash
cp config/models/slai-pc-nothinking.yaml config/models/local-wsl.yaml
# 编辑 local-wsl：actor/user base_url 改为 WSL 真正可达的 Windows LM Studio 地址
# 保留 judge、sampling、context/输出上限，指定独立 model_id
export I3AGENT_PYTHON="$PWD/.venvs/controller/bin/python"
# JUDGE_API_KEY 等 secret 由运维通过受保护环境注入，不写在 README 命令中
```

WSL 不默认用 localhost 访问 Windows；Pi 容器还需能访问 Controller/gateway。context=65536 与 slot 数以实际服务为准，未确认多 slot 每请求上下文前串行，不擅自重载模型。

本机实验配置放 `config/experiments/local-<scope>/<benchmark>.yaml`，**复制对应 scope 的完整配置再覆盖**，避免丢选样/预算。示例：

```bash
mkdir -p config/experiments/local-smoke2
cp config/experiments/smoke2/*.yaml config/experiments/local-smoke2/
# 每个 YAML：experiment 改为 local-smoke2；worker_python 改为该 Linux 环境实际路径
# MemPA 例如 worker_python: MemPABench/.venv/bin/python
```

local 模型/实验配置已 gitignore。CLI 的 experiment 名同时决定结果目录：local-smoke2 输出到 `results/local-smoke2`，日志对应 `logs/local-smoke2`，收集和报告也使用这个名字。

## 3. 通用运行约定

所有命令从工程根目录执行。`scripts/` 是 shell 入口，`tools/` 是 Python 实现；`common.sh` 统一根路径、`I3AGENT_PYTHON`、PYTHONPATH 与调度日志。安装原环境、选择 case、运行、验收、收集和报告是不同阶段。

```bash
bash scripts/check_env.sh
bash scripts/select_cases.sh --benchmark all
# 默认 plan-only：写 manifest/worker_config/command，不启动 worker
bash scripts/run_one.sh --experiment local-smoke2 --benchmark vita --method voi \
  --model local-wsl --run-id <unique-run-id>
# 仅运维恢复执行后，给同一命令显式加 --execute
```

重复尝试使用新 run-id/attempt，不覆盖旧轨迹。`--timeout` 是外层保护，不能替代配置预算记录；旧 Windows timeout 进程树清理问题仍待修复。异常、缺资源、截断、重试按实际记录，不以 HTTP 200 或 completed 代替 checks。原生 max_steps/turns、工具和 evaluator 不为凑通过而删减。

## 4. 当前单 case smoke：16 格

配置为 `config/experiments/smoke2/*.yaml`。方法仅 `stateforge,voi,revoir,stitch_official`，不跑 ours；native 仅可选故障对照。

- Pi：researcher_task_001。
- Vita：U010122 下 sub_U010122_1；不是完整十子任务。
- LifeSim：event_childcare_154910448 第一个 event，原两轮。
- MemPA：user_a / acc_001，acc-range=1-1，score=false；不要求 probe 或全评分。

```bash
# 有效本机配置准备好后，四基准×四 baseline；以下仍为 plan-only
bash scripts/run_matrix.sh --experiment local-smoke2 \
  --benchmarks pi,vita,mempa,lifesim --methods stateforge,voi,revoir,stitch_official \
  --model local-wsl --run-prefix smoke2_YYYYMMDD
# 使用共享 smoke2 配置且默认 worker 路径均已有效时，也可用：
bash scripts/smoke/run_smoke2.sh --model local-wsl --run-prefix smoke2_YYYYMMDD
```

恢复授权后加 `--execute`。每格一个真实 case 正常结束、产物及适用原评测可解析即为接入 smoke；reward 不必等于 1。四小时是目标，不删 baseline。原配置名/本机配置名不要混在一起统计。

Windows LifeSim/Vita 使用以下兼容入口，Pi/MemPA 不走它：

```powershell
# 此命令会创建并启动任务；当前不要执行
powershell -File scripts/windows/start_smoke.ps1 -Experiment smoke2 `
  -Benchmark vita -Method voi -Prefix smoke2_YYYYMMDD -ModelProfile slai-pc-nothinking
```

旧计划任务引用原路径，后续由运维重建，不整体重新启用。

## 5. 原完整 smoke / E0 与 MemPA full（后续范围）

原 `smoke` 是 native+四 baseline+ours × 四库，共 24 格，不是当前 16 格单 case smoke。Pi 001/004/006 依赖链、Vita 完整用户、LifeSim 两事件、MemPA 1-15 交互；配置见 `config/experiments/smoke/`。

```bash
bash scripts/run_matrix.sh --experiment smoke --benchmarks pi,vita,mempa,lifesim \
  --methods native,stateforge,voi,revoir,stitch_official,ours --model local-wsl
# MemPA 原完整 scorer：另一次 native 全时间线，不是每方法再跑一次
bash scripts/run_one.sh --experiment smoke_full --benchmark mempa --method native \
  --model local-wsl --run-id mempa_full_YYYYMMDD
```

上述仍为计划；执行时需对应有效 worker 配置并加 --execute。MemPA full 使用 1-108、score=true，耗时显著更长，不属于当前四小时窗口。

## 6. Subset / 主实验 E1

配置：`config/experiments/subset/` 和 `main/`。当前 baseline 比较显式指定四方法；未来加入 ours 另作研究范围，不能默认为当前任务。

```bash
bash scripts/run_matrix.sh --experiment subset --benchmarks pi,vita,mempa,lifesim \
  --methods stateforge,voi,revoir,stitch_official --model local-wsl --run-prefix subset_YYYYMMDD
bash scripts/run_matrix.sh --experiment main --benchmarks pi,vita,mempa,lifesim \
  --methods stateforge,voi,revoir,stitch_official --model local-wsl --run-prefix main_YYYYMMDD
```

**这两个命令只展开当前 experiment YAML 的默认选择，不自动等于全部研究用户。** Vita 的 cases_file 可含多用户；Pi 默认 researcher，LifeSim 默认一个 sequence，MemPA 默认 user_a。完整覆盖须按 config/cases 清单展开，不可只跑默认项就声称 main 全部完成。

- Pi：为各 persona 建独立 local-subset/local-main 配置，覆盖 user 与 cases_file；沿 episode 顺序保留依赖。
- LifeSim：每个 sequence 单独配置，user、cases、settings.sequence_id 一起改，不能只传 --user。
- MemPA：user_a/user_c/user_d 各独立配置，user、cases、settings.persona_id 一起改；正式研究排除开发用户 user_b。
- Vita：按 subset/main 的 cases_file；完整研究不携带 smoke_subtask_ids。

`config/cases/*_cells.yaml` 是选样描述，缺方法字段时不能原样当作可执行矩阵。`run_matrix` 只自动读取 `config/experiments/<experiment>/matrix.yaml`，每 cell 要明确 benchmark/method/model/cases/user；它不会展开 cell 内任意 settings 或自动修正 persona/sequence。跨用户需先生成有效逐用户实验配置，再逐项 run_one；全部数据与方法数以有效配置和 manifest 核算。

科研多重复不能只改 repeat_count 就宣称已跑重复：当前 runner 主要将其写入 manifest，尚无完整 repeat 调度。需要每次独立 run/seed/有效配置并汇总，先补实现再作多 seed 实验。

## 7. 机制实验 E2 / E3 / E4：当前未实现完整运行

这三组配置是**设计与 fixture 说明**，不是 run_one 可直接执行的 `<benchmark>.yaml`。不要编造 `--experiment mechanisms` 命令冒充可运行入口。

- E2 历史扰动：`config/experiments/mechanisms/e2_history.yaml`；Vita sub_U010122_8，original/scope/correction/irrelevant/rejected。待实现可见历史注入、native memory 读取验证、成对选择/评分及 driver。
- E3 偏好突变：`e3_mutation.yaml`；Vita sub_8→sub_9，keep/once/persistent。待实现原消息通道注入和分支构建；MemPA 自然变化是另组完整时间线检查。
- E4 交互决策：`e4_interaction.yaml`；Pi researcher_task_002 的 ask/act 分支，MemPA fin_09/fin_23 的 send/suppress 分支。待实现冻结前缀、独立 workspace/状态分叉、原生分支执行与汇总。

三者当前均 `implemented:false / fixtures_pending`。后续补 driver、真实 fixture 和有效配置后，再补 scripts 下独立 .sh 入口与验证证据；保留原 evaluator，结果用原 ID@条件，不与原始 leaderboard 混报。

## 8. RSI E5 / E6：更新原型与完整对照分开

RSI 非当前 baseline smoke。已有 `methods/rsi.py` 更新/冻结原型，`config/experiments/rsi/{pi,vita,lifesim}.yaml` 打开 rsi_enabled；以历史 ours 实现为方法入口的原型示例：

```bash
bash scripts/run_one.sh --experiment rsi --benchmark pi --method ours \
  --model local-wsl --run-id rsi_pi_updated_YYYYMMDD
# Vita/LifeSim 同理，替换 benchmark；仍默认 plan-only，且未证明完整三臂实验已完成
```

E5 需要 fixed_theta、updated_theta、fixed_theta_plus_summary 三臂；目前 CLI 没有 `--arm`，固定臂及等 token 摘要的完整数据流/配置/调度仍需补齐，不能连跑三次同一命令当三臂。E6 的共同后缀 k 曲线、持续更新及汇总同样没有专用完整 runner，不提供假命令。

Pi 前5校准/后15冻结、Vita 前3/余下、LifeSim 前3/后7；更新只用真实公开证据。MemPA RSI 因缺 session-boundary accumulator 明确 blocked；其 YAML 的 rsi_enabled=false 不能作为 RSI 运行成功。runner 尚未统一阻止所有带 blocked/fixtures_pending 的配置，运维必须先读状态，不盲目 --execute。

## 9. 消融 E7、额外模型与重复

E7 当前没有完整配置和 driver；`ours.yaml` 的 ablate 字段不代表各消融已经实现。先定义每个变体的有效配置与实现、独立 run/variant，再补运行入口。统计中记待实现/unknown，不记零成本或已完成。

多模型按 `config/models/<profile>.yaml` 分别定义并用 --model；不同思考模式/后端使用不同 model_id。模型、重复和 variant 都须独立标识，不能复用旧 run 名覆盖结果。当前仅一基座一次重复接入 smoke，额外模型/RSI/消融都不自动进入当前 16 格。

## 10. 验收、报告、日志与 token 统计

```bash
# 使用对应 benchmark 环境；I3AGENT_PYTHON 指向该 worker Python
I3AGENT_PYTHON="$PWD/.venvs/vita/bin/python" \
  bash scripts/check_smoke.sh vita --attempt <absolute-attempt-dir>
I3AGENT_PYTHON="$PWD/.venvs/lifesim/bin/python" \
  bash scripts/check_smoke.sh lifesim --attempt <absolute-attempt-dir>
# Pi/MemPA 尚缺统一 checker，按原工具链与实际产物验收，禁止手填 passed

bash scripts/collect.sh --experiment local-smoke2
bash scripts/report.sh --experiment local-smoke2
bash scripts/monitor.sh --results-root results --json
# 默认扫描根 logs + 历史 results；统计明细在 results/accounting
bash scripts/token_stats.sh
```

收集/报告将写结果；监控只读；验收会重读原生解析与计算并写 checks。当前暂停期间这些命令也不执行。LifeSim/Vita 自动 checker 针对 smoke/smoke2/local-smoke2；正式 main/subset/RSI 验收仍要补对应条件，不能用单 case checker 声称正式实验已全部过。

- `logs/<experiment>/<benchmark>/<method>/<model>/<run>/attempts/aNN/`：worker/controller/transport/gateway/checks 输出。
- `results/.../<run>/`：manifest/summary，attempt 内 worker_config/command/selection/native/traces/state/scores/checks/status；manifest 记录 logs_dir。
- 原生会话/评测输入属于 results/native，即便原项目叫 sim_log，也不能当普通诊断日志丢弃。旧混放路径保留读取兼容，不迁移旧产物。
- token 报告在 AGENT/min_stat.md，明细在 results/accounting。当前统计生成器仍包含旧实验范围/假设，运维须更新当前 16 格单 case 的 scope/模式/去重口径后再交付，单纯运行脚本不等于估算已正确。
- 本地 Qwen 与远程 Judge 分列；reasoning/cache 子集不重复加总，失败重试单列。最新改动未经运行验证，不能把旧 checks 当新提交回归。

## 11. 工程测试（当前不执行）

```bash
.venvs/controller/bin/python -m pip install -e '.[dev]'
.venvs/controller/bin/python -m pytest -q
```

这是工程契约测试，不启动 benchmark，也不能替代真实 smoke。各原 benchmark 测试按其锁定版本和独立环境运行；当前没有执行安装、pytest 或原工程测试。

Git 同步顺序：本地改 → commit/push → SLAI-PC Projects/I3Agent pull；pull 不启动任务。依赖安装、系统服务、模型 serve 与实验执行由后续运维负责。

<a id="qwen4-v1"></a>
## Qwen4 v1 · 四张 H100 的 12 小时排期

入口是 [四卡任务文件夹](AGENT/exp_v1_slai_qwen4/)。每个编号文件代表四张 H100 80GB 同时工作 12 个墙钟小时，四个独立模型服务各占一卡。v1 执行 exp_plan2 的**论文最小档在一个 Qwen4 基座上的基线部分**，原报告中的三基座最终档留给后续轮次。启用 native、StateForge、VoI、REVOIR。I3Agent 行留空；STITCH 暂不调度。文件中的 d01…d09 是稳定的任务组编号，实际运行日期和卡号以该文件的窗口、LANE 为准。

| 任务组 | v1 工作 | 单位与验收 |
|---|---|---|
| d01，实验 0 | 开发集 U010122 的 10 个任务，法律实习生 001→004→007（007 有完成清单），育儿开发序列最先 2 个事件。四方法都跑，用于冻结基线 | 60 次，含在原 15 次门禁外新增的 45 次开发对照；核对 Vita 非地板分、Pi 有效分、工具成功、LifeSim 有对话和原生评分 |
| d02–05，实验 1 | 20 个 Vita 用户的原顺序 270 题；Pi 四角色各 20 题（总 43 项有清单）；MemPA 三人截到编号 36/31/45 | 465 个不同 (I,E,G) ×4 方法×1 模型×1 次＝1,860 次。每条时间线独立。Vita 用户配对；Pi 列真实 PROC/COMP 分母；MemPA 记录 108 次交互、7 道测题、a 007/029 未投递、c 019/024 与 d 023/027 实际投递。短时间线单列诊断分 |
| d06，实验 2 和 8a | 实验 2 为 A891207 第 16 题、B471882 第 7 题、B865629 第 11 题；每题跑原历史、限定范围、后续纠正、无关、已拒五种条件，native 读完整历史。实验 8a 在前三人各前四题比较完整历史与主表摘要 | 实验 2 共 15 个终点评价，运行 170 个原生步骤以建立独立前缀；只读取各运行最后一题计效果。实验 8a 新增 12 步、12 个评价；原摘要 B 档从主表读取 |
| d09，实验 3 | 同三人相邻两题的配送语义，原安排／只改这单／以后都改。用开发集 Vita 胜者，9 个复合案例各做两次行动。固定用户确认、可选地址和合并后的同一原生商品目录，第二个请求在同一段对话到达 | 9 次案例运行、18 个评价步骤；连前缀共 111 步。先双人检查地址/商品/第二请求，记录条件文本与目录哈希；从 scope_result.json 检查两单真实地址、是否走到第二步。未走到第二步计失败；原生 reward 单列 |
| 实验 4、5、6、7 | 4 从主表提取 a/c/d 的 2/2/3 次自然改口，保持只核验 d:15→40。5 问/做和发/安静、6 固定/更新/等长摘要、7 反馈量曲线的论文最小档均仅 I3Agent | 实验 4 新增推理 0。5–7 本轮方法栏为空，保留其输入题号、动作与后续对照定义见设计源；MemPA 主表自由行动照常记录 |
| d08，实验 8b | 三人各前四题，Vita 胜者在 2B 档重做，同方法同题 B 档从主表读取 | 12 步。B 的单位为每个子任务允许的助手上游模型调用，包括记忆、规划、候选、修复；同时报告全部角色的真实 tokens。预案 B=512，按开发集冻结；超额记录并返回错误。该对照支持调用次数预算曲线 |
| d07，实验 9 | LifeSim 开发集胜者，育儿 20517696、旅行 314421839 各走 10 件事 | 20 次。分别报告 IC、PA、IR；I3Agent 比较行留空 |
| 实验 10 | 固定种子抽 Vita/MemPA/Pi 各 6 条，覆盖成败和发送/安静；两人独立盲评，第三人裁决分歧，另一评分模型复评 | 18 条已有轨迹，36 次独立人判、18 次远端复评，额外助手生成 0。记录第一处错误、评分分歧、私有目标提前泄露和真实打扰 |

**预算与复算。** 每项每方法的输入和输出取 SLAI-PC 通过的 smoke2 原始账本，合计 actor + user；远程 judge 不占 H100。native 缺同轮实测，按该库三个现有基线的输入、输出中位数；待选最强基线按耗时最大的候选预留。MemPA 早中晚历史、外部评分时延、长上下文和新模型的输出长度均可能改变结果。单卡容量模型为 `(输入/6500 + 输出/400) / 3600 / 0.70` 小时，6500/400 是满并发时每卡聚合的预填充/生成规划速率；0.70 为端到端效率假设。每窗每卡另留 15 分钟启动与收尾。开发首批需通过后才能扩量，排期含等待最慢开发卡的屏障。两窗合计约 1.207B 输入和 8.20M 输出，是单基座四方法、含前缀的工作量估计，**未取得本项目 H100 实测吞吐**。单卡 FP8 可部署性有公开依据。[模型](https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8) · [vLLM 部署配方](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B) · [单 H100 配置](https://huggingface.co/blog/qwen4)

**部署。** 在持久项目目录使用当前分支，安装四库原生环境和锁定数据（见上文 bootstrap）；持久挂载 results、logs、HF 缓存、LifeSim embedding。四个 allocation 共享结果目录。选支持 qwen4 parser 的 vLLM 镜像（官方示例 vllm/vllm-openai:qwen4，运维记录实际 digest），提前缓存模型 revision。固定用户模拟器为同一版 Qwen4、固定远端评分模型；配置 JUDGE_BASE_URL、JUDGE_MODEL、JUDGE_API_KEY，仅使用环境变量。默认 65,536 上下文、32 个服务序列、4 个并发 benchmark worker/卡，GPU 显存目标 90%。启动先验证模型列表、真实原生工具调用返回、JSON 与长请求；开发样本查截断、上下文和评测分母。单卡测 WORKERS=2/4/8 和 QWEN4_SEQS=16/32，记录吞吐、排队、KV 占用、OOM 与失败。选择实测吞吐最高且完整通过的配置；并发加到不再增益即停止。长序列只能在开发阶段统一调整上下文，四方法固定。四路允许不同节点，单用户任务不会分散到不同服务。

Linux 节点从仓库根目录执行。分开提交时由平台分别申请 **1×H100 80GB，12 小时**，同一窗口使用 LANE 0 至 3。若分配同一台四卡节点，在四个进程分别设置 CUDA_VISIBLE_DEVICES=0 至 3。以下示例给一份 allocation；脚本管理该服务的启动、端口和 12 小时时限。

```bash
DAY=1 LANE=0 WORKERS=4 scripts/qwen4_window.sh
```

同一窗口其他三路分别使用 LANE=1、2、3。Slurm 站点可使用 `sbatch --array=0-3 --gres=gpu:h100:1 --time=12:00:00 --export=ALL,DAY=1 --wrap='LANE=$SLURM_ARRAY_TASK_ID scripts/qwen4_window.sh'`。次窗设 DAY=2；保留平台指定的 CUDA_VISIBLE_DEVICES。单个窗口默认先跑 dev 再进入 science；若分开启动两个阶段，在同一个 12h allocation 内先开服务，分别用 Python 入口及 --phase dev/science、--hours 剩余小时数执行。禁止给同一卡重复启动第二个服务。

**冻结开发选择。** 按每库开发集原生主指标、合法完成率、总 tokens 依次选出 StateForge/VoI/REVOIR 中的胜者。运行记录和选择依据放在 `results/exp_v1_slai_qwen4/`；将选出的配置原子写成 development.json。文件字段为 `vita`、`lifesim`（合法方法 ID）、`VITA_B`（正整数）。同一文件供全部卡读取，默认启动器在开发任务结束后等待它，等待计入该窗口。不同基线若发生地板分或主评分为空，按原始失败记录修复后再开主表。MemPA a/c 的首次主表任务兼作发送与安静验收。

**任务日历与重排。** `python tools/exp_v1_slai_qwen4.py --day 1 --lane 0` 只列命令。jobs 清单与 Markdown 由同一装箱器生成，稳定 ID 用于去重。把首窗本地 actor/user 实际输入、输出和 H100 墙钟代回计时公式；已知吞吐时可运行 `python tools/plan_qwen4_windows.py --prefill 实测输入速率 --decode 实测输出速率 --efficiency 实测系数 --write` 重排所有同一 ID 的任务。已经完成的 attempt 跳过调度，验收须另查原生输出；运行失败、超时或中断都保留既有 attempt。超时的时间线从新 attempt 重做，已测失败与重试要另计。如果单条时间线估计超过 12 小时，先用原生可恢复检查点拆分，当前装箱器会显式报错。窗口清单为预估排程，实测后可以跨窗续排。

**交付。** 使用各 run 下 `manifest.json`、`attempts/*/worker_config.json`、原生分数、工具／投递记录和 logs 下对应的 gateway.jsonl。成功退出只表示完成执行，另核对每库 case ID、分母、原生评分适用性及失败项。按模型、方法、案例、重复号统计 I/E、可见动作、累计输入/输出和每轮交互，区分用户、助手与评分；每个复合案例单列动作数。所有科学打分使用独立真实轨迹，保留研究诊断与原生结果的来源区别。
