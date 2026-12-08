# I3Agent：剩余 smoke 任务与接手规范

> 已有新版 [smoke-test2.md](smoke-test2.md)：本文件为完整 E0 历史交接；2026-12-08 当前暂停运行要求及新版调度顺序优先。

> 2026-12-08 用户更正：**禁止在 Mac 本地做实验；运维应在 SLAI-PC 实际运行 Qwen3.5-9B，看真实结果，并可自行 debug、调整和重跑。** 本助手负责维护和同步交接文档，实际运行由 SLAI-PC 运维执行。运维需要基于真实运行数据完成统计估算，生成 `Projects/I3Agent/AGENT/min_stat.md`。

### 运维执行授权与顺序

1. 在 SLAI-PC 使用现有 **`qwen/qwen3.5-9b`** 实际跑代表样本和剩余 smoke，查看真实模型回复、结构化输出、原生工具调用/返回、终止及 Judge 评分，不能仅凭静态阅读、导入或单元测试判断跑通。
2. **运维可自行 debug 和调整**适配代码、接口/提示词格式、运行配置、超时预算、采样及思考模式等；常规调试调整无需逐项等待负责人确认。每次调整记录原因、代码提交与有效配置，使用新 run 复跑并根据真实结果继续修复，直到达到验收条件或明确记录外部阻点。
3. 保持 Qwen3.5-9B 基座和既定 DeepSeek economy Judge，保留原生 benchmark 评估、完整选样、依赖顺序及运行流程；修复不得以缩小数据、跳过机制或改评分制造通过。不同模型模式/配置的结果分开保存，失败和中断证据保留。
4. 用实际跑出的调用次数和 usage 统计最小与全部实验的 token 需求，完成 `AGENT/min_stat.md`；调试额外消耗单列。此前“暂不重启 Windows”的要求仍保留，不能因可自行 debug 就影响其他项目服务。

本节是最新运维授权；旧说明中的“等待模式选择”“常规调整逐项确认”等表述以本节为准。

## 1. 暂停现场

2026-12-07 23:18（北京时间）的交接快照：smoke 进程为 **0**，19 个旧 `I3Agent*` 计划任务均已禁用。这是当时的停止状态，**不限制运维按本任务启动新的 SLAI-PC 作业**。LM Studio 当时仍服务 Qwen3.5-9B，加载上下文 **65536**。用户此前要求**暂不重启 Windows**；本次更正没有撤销这一要求。

本次是停止进程并保留文件，不是挂起内存后原地续跑。未完成运行统一标为 `interrupted`；用新 run 重跑。证据位于原 clone：

`results/smoke/handoff/20261207_231533/`（任务 XML、停前进程及 `handoff-state.json`）；四个 attempt 各有 `handoff-pause.json`。

旧任务包括 Sampled01、Parallel4、CandidateRecovery、IntentRecovery 和历史 Fix/Smoke 任务。**不要整体重新启用**，否则旧队列会重复启动。按本目录的单项启动器新建任务。

## 2. 验收口径与已完成部分

原工程规约 `Idea/I3Agent-四基准工程规约.md §5.3.1` 要求 **4 基准 × 6 方法 = 24 格**：`native / stateforge / voi / revoir / ours / stitch_official`，同一基座、1 重复。另有 **1 次 MemPA native 全量计分 smoke**，不是每方法再跑一次。

当前 **仅 Vita native 完整满足原 E0 选样**，因此还需 **23 格 + MemPA 全量计分 1 次**。

保留的三份通过记录均在原 clone 的 `results/smoke/<benchmark>/<method>/qwen3.5-9b-lmstudio/<run>/attempts/a01/`：

- Vita native：`sampled01_vita_native`，`U010122` 的 10/10 subtasks，原生 reward `0.1`。142 次 HTTP 200；3 次 actor `length` 警告已保留。原生 schema、完整子任务奖励、原 average 聚合均通过；不能说成零截断。
- LifeSim native：`sampled01_lifesim_native`，7 项原评测及分数复算通过，16 次调用无截断；**仅 1 event**。
- LifeSim StateForge：`sampled01_lifesim_stateforge`，7 项原评测及分数复算通过，20 次调用无截断；**仅 1 event**。

两项 LifeSim 是桥接预检查证据，**不满足规约的 2 events**，需要完整补跑。旧 Pi 配置曾只选 `researcher_task_002`，也不满足规约；交接版配置已恢复正确三任务和 LifeSim 两事件。旧 `checks.json` 不删、不改成失败；汇总脚本的历史 `completed=3` 不等于 E0 已完成 3 格。

此次中断、不能计入通过的四项：

- LifeSim REVOIR：`sampled01_lifesim_revoir`，停前 46 次调用。
- LifeSim VoI：`candidate02_lifesim_voi`，停前 23 次调用。
- Vita StateForge：`sampled01_vita_stateforge`，停前 44 次调用。
- Vita VoI：`sampled01_vita_voi`，停前 23 次调用。

四项均无完整 `checks.json`；HTTP 没报错不能代替任务完成。

## 3. 精确剩余清单与数据 ID

### LifeSim：6 项全部补完整 E0

`native, stateforge, voi, revoir, ours, stitch_official`。

固定 `single_session / event_childcare_154910448`，用户 `154910448`，**前 2 events，每 event 2 rounds**，原 profile memory 开启。沿原 `ConversationSimulator → eval.py → metric.py`；跨事件偏好记忆必须实际延续。

### VitaBench：5 项

`stateforge, voi, revoir, ours, stitch_official`；已有完整 native 可保留。若运维另选模型思考模式，结果另列，不能与旧模式混成同一比较。

固定 `personalization / U010122`，`memory_type=rewrite`、`evaluation_type=trajectory`、`max_steps=50`，**完整 10 subtasks**：

```text
sub_U010122_1  sub_U010122_2  sub_U010122_3  sub_U010122_4  sub_U010122_5
sub_U010122_6  sub_U010122_7  sub_U010122_8  sub_U010122_9  sub_U010122_10
```

这些是数据 ID；适配器内部 `U010122_sub01` 等是边界别名，不要混用。必须保留原生用户交互、工具、跨 subtask 的 `process_interactions` 记忆更新与用户级聚合。

### Pi-Bench：6 项

`native, stateforge, voi, revoir, ours, stitch_official`。

persona `researcher`，任务 **`researcher_task_001`, `researcher_task_004`, `researcher_task_006`**。`006` 依赖 `004` 和 `001`，按原 `episode.yaml` 顺序跑，共用原 workspace；不把三项拆成独立重置的用户。保留原 TestChannel/NanoBot/AppWorld 与 `PROC/COMP` 双评分。

### MemPABench：6 项交互 + 1 项全量计分

- 交互：六方法逐一跑 `user_a / --acc-range 1-15 / nanobot_file_memory`，`score=false`。原计划规模 `14+1+1`，核验 `evolv_01` 提交与 `pre_01` probe 分叉回滚，实际 step ID 以原 `run_plan.yaml` 为准。
- 计分：仅 `native` 再跑一次 `smoke_full`，`user_a / --acc-range 1-108 / score=true`，验原完整 `99+33` 评分链路和 33 probes。交互 smoke 不替代这一项。
- 保留 `RecordingPA`、IX_* 工具、mainline commit，以及 probe checkpoint/restore/discard、read-only/skip-consolidation；probe 并发固定 1。

## 4. 运维启动前的 P0

1. **Linux 环境未就绪**：WSL MSI/Windows 功能已安装但要求重启；用户已暂缓。Pi 的 Linux Docker/AppWorld、MemPA 的 POSIX `fcntl` 仍阻塞，不能标为已部署完成。Windows `.venvs/*/Scripts/python.exe` 不可当 Linux venv 使用。条件允许后在 Linux 独立建环境，验证 Windows LM Studio 的实际网络可达性，不默认 WSL 的 `127.0.0.1` 就是 Windows。
2. **预算与清理**：VoI 首次实际决策约 50 分钟，原外层预算 Pi 1h、Vita/LifeSim 6h、MemPA 交互 2h、full 30h 可能不足。给新 run 选择足够的外层预算并写入配置/日志，保留原数据、轮次、max_steps 和 evaluator。旧 attempt 预算不改。`run_one.py --timeout` 尚未同步写回 manifest budget，不能仅凭它声称预算已完整记录。
3. **Windows 超时子进程**：当前 `run_one.py` 超时分支只 `process.kill()`；venv launcher 下面另有真实 CPython 子进程。长跑前需确认/补齐按本次 worker PID 清理自有进程树的行为，不能杀 LM Studio 或其他项目服务。
4. **Pi/MemPA 仍需真实接入调试**：尚未完成端到端，不保证首次就跑通。Pi 必须核验原通道/容器边界、AppWorld 返回与双评分。MemPA 必须核验实际 IX_* 调用、原生 run/score 及 probe 隔离；当前 MemPA 指标在 `native_result.json`/原生 metrics，尚未统一标准 `scores.json` 和 `checks.json`。二者均需补验收器，不能直接手写 `passed`。
5. **锁定项未填完**：`config/upstream.lock.json` 的 Pi image digest / post-unpack hash、LifeSim embedding hash 还有 `TO_FILL`。按实际资源补证据，保留原 upstream commits；不要偷偷升级原仓库、模型或评分器。

最近 **Mac 本地 Python 测试 31 项通过**；可选配置经过层合并对比，既有 PowerShell 启动器经过 AST 解析。Windows 工作 venv 尚未预装 pytest/pip；要复验先准备测试环境。这些检查不等于真实 smoke 已通过。原工程已有检查（在各自基准根目录执行，当前阶段未在 SLAI-PC 宣称跑完）：

```text
Pi:   python -m pytest tests/test_runner_channel.py tests/test_nanobot_memory.py tests/test_docker_launcher.py
Vita: python -m pytest tests/test_personalization_instruction.py tests/test_memory_read_query.py tests/test_memory_config.py tests/test_config_interpolation.py
MemPA: python -m pytest tests/test_probe_overlay_effective.py tests/test_run_with_resume.py tests/test_run_exit_code.py
I3Agent 根目录: python -m pytest -q; python scripts/check_env.py
```

LifeSim 无独立测试目录，检查数据哈希、simulator/eval/metric 导入、embedding 编码及完整真实 smoke。

## 5. 配置与已修问题

- 默认 `--model slai-pc`：actor/user 为 `http://127.0.0.1:1234/v1` 的 `qwen/qwen3.5-9b`，思考开启，输出上限 16384；上下文 65536。采样见 `config/models/slai-pc.yaml`，不要只改一个方法。
- Judge/live_judge：Ark coding endpoint，`deepseek-v4.1-flash-economy`，输出上限 32768，凭据名 `JUDGE_API_KEY`。
- 备选 `slai-pc-nothinking` 仅增加 actor/user 的 `reasoning_effort=none`，独立 model/result ID；此前仅预备、未切换。按用户最新授权，运维可自行选择并实跑思考/非思考配置，依据真实输出 debug，记录模式与变更，结果分开保存。
- 已修：RPC 响应解码、Windows Python 路径/UTF-8、角色别名路由、原生完整输出来回日志、LifeSim memory 的字符串 `need_store`、评测前输入哈希、Vita AssistantMessage role、嵌套 action/source ID 类型、VoI 候选 actions 数组约束、fold 依赖字符串 ID、追问的 posterior intent、STITCH 原系统记忆保留。
- 旧中断进程加载过较旧实现，重新运行要使用交接版代码。STITCH 仅完成依赖导入、离线 1024 维 CPU embedding、5 份实际配置加载器和输入读取预检；完整 pipeline 仍未验。
- 细节见 `AGENT/logs/ops-log.md`、`modify.md` 和 `config/upstream.lock.json`。没有跑完的机制/RSI/主实验不能借 smoke 的名字算作完成；MemPA RSI 当前另有 blocked 标记。

## 6. clone 与运行

SLAI-PC 唯一当前 Git checkout 为 `$HOME/Projects/I3Agent`，代码来自 Git clone，与本机同一仓库/分支/提交。`.venvs`、四个基准目录、`vendor`、`config/local`、`results` 属于本机资源。旧 `I3Agent-Benchmarks`、`I3Agent-Operator` 已整体移到 `$HOME/Projects/backup/`；历史通过证据在 `backup/I3Agent-Benchmarks/results` 查询，旧 manifest 内的绝对路径按归档位置映射，不重写原分数或轨迹。新 results 独立保存。

```powershell
# 已部署目录的日常更新。
Set-Location "$HOME/Projects/I3Agent"
& "$HOME/Projects/tools/mingit/cmd/git.exe" pull --ff-only origin slai-pc/smoke
# 仅首次创建其他全新目录时，才使用 AGENT/clone_on_slai.ps1。

# 运维接手、完成 P0 后，逐项提交；同时最多 4 项。
./AGENT/start_smoke.ps1 -Benchmark lifesim -Method native -Prefix ops01
./AGENT/start_smoke.ps1 -Benchmark lifesim -Method stateforge -Prefix ops01
./AGENT/start_smoke.ps1 -Benchmark vita -Method stateforge -Prefix ops01
./AGENT/start_smoke.ps1 -Benchmark vita -Method voi -Prefix ops01
```

启动器默认仍用 `slai-pc`，每个计划任务只跑一个 cell；按序提交，不并行调用启动器。等空出槽位，再提交其他清单项。STITCH 自动用 LifeSim controller Python + `vendor/stitch-venv`，embedding 在 CPU。不要一次启用所有旧任务。

使用原 Windows 账户 `260010191`：本机 Git 位于 `$HOME/Projects/tools/mingit/cmd/git.exe`，已有只读 GitHub deploy key。脚本复用原 clone 的 origin/SSH 配置。不同账户需自行取得 Git/Judge 访问，不能假定可解密别人的 DPAPI。

`config/local/judge.dpapi` 仅本机加密存储、不进 Git；需要新建时由运维安全输入：

```powershell
Read-Host 'Judge API key' -AsSecureString | ConvertFrom-SecureString |
  Set-Content config/local/judge.dpapi
```

Linux 就绪后用各自 Linux Python 运行 `scripts/run_one.py`，独立配置可达的 model profile；不能直接使用 Windows 专用启动器。MemPA full 的命令形状：

```bash
python scripts/run_one.py --experiment smoke_full --benchmark mempa --method native --model <linux-profile> --run-id ops_full_mempa_native --execute
```

## 7. 监控、故障与交付

- 并发上限 **4 个不同实验 cell**。Windows venv launcher 与真实 CPython 不重复计数；同 run 等锁的进程也不算额外实验。模型内部原生流程/probe 的限制保持原样。
- `results/<experiment>/<benchmark>/<method>/<model_id>/<run>/attempts/<attempt>/` 保存配置、status、scores、native artifacts、`gateway.jsonl`、`logs/controller.jsonl`、`logs/transport.jsonl`、`logs/worker.log`、`logs/checks.log`、`checks.json`。transport 用 call_id 对应真实请求/返回，不记录授权头；早期运行覆盖不完整，不能补造。
- 检查真实进程 + 新日志 + 原生终止/评分产物。SSH 断开、观察超时或 status 长时间未刷新，不足以判定进程已死；先核对 PID/任务。进程退出 0、HTTP 200 或 Python 单测通过，也不等于 smoke 通过。
- LifeSim：匹配选择的 **2 events**，两事件原始 intent/reply 与偏好延续，7 项 judge 输出可解析，原 metric 复算一致，输入哈希合法，调用无失败/截断。已有 `scripts/check_lifesim_smoke.py --attempt <path>`。
- Vita：选中用户原数据 10/10 subtasks，原 Results schema、每项 reward 与原 average 一致，无未解析 judge；截断/原生重试/RPC 错误写入 checks。已有 `scripts/check_vita_smoke.py --attempt <path>`。这两个 smoke 成功后会自动跑验收器。
- Pi/MemPA：按第 4 节补齐真实原生检查；每项至少有“助手真实决定 → 原生返回 → 原生终止 → 原评测/交互产物”闭环。MemPA probe 前后主线状态哈希一致。
- 同 attempt 有锁；旧通过需 `checks=passed` 才复用，failed/interrupted 不会自动覆盖。失败保留证据，修复后新 prefix/attempt；评分失败优先从同一冻结轨迹复评，不重跑交互、不重复计逻辑样本。
- 汇总：`python scripts/collect.py --experiment smoke`，再 `python scripts/report.py --experiment smoke`。历史报告含旧缩小配置，须另核对本文件的完整 24 格覆盖。
- 交付必须列出：每格 run/attempt/case ID、模型模式、代码版本、原生分数文件、checks、真实对话/工具结果、token/耗时/重试，以及仍 blocked/failed 的原因。没有证据的格子保留未完成。

## 8. 运维新增任务：API token 消耗估算

**执行地点：SLAI-PC。运维必须实际运行 Qwen3.5-9B 查看结果，再在机上跑完统计与估算程序，生成 `Projects/I3Agent/AGENT/min_stat.md`。** 现有日志可复用；新采样和 smoke 要取得真实调用、回复、工具返回与 usage，必要时自行 debug 后重跑，不能只读旧日志或写理论估计。实验及采样并发上限仍为 4，保持原生评估和流程；Mac 不承担这些运行。全部实验的预算可据实测代表样本外推，不要求先把全部正式实验跑完。

### 8.1 明确最小与全部实验范围

- 最小工程贯通：本文件完整 E0 的 **24 格 + 1 次 MemPA native 全量计分**，同时列出从零重跑总量、已有消耗和剩余任务增量；旧 LifeSim 单事件记录不抵扣完整 E0。
- 最小科研实验包：根据原工程规约、Notion 实验计划及 `config/experiments/`、`config/cases/` 列清最低可交付组合，不能默认把它等同于 smoke。分别统计 subset 主对比、机制实验、RSI 和消融所需的最少用户、case、条件、方法及重复数。
- 全部实验：覆盖计划内 main、机制 E2/E3/E4、RSI E5/E6、消融 E7，以及指定的多模型/重复；可选扩展与必做项分列。列出精确数据 ID 或对应清单文件、数量、校准/测试切分、变体数、基座数、重复数和原生评分次数。
- 原计划与当前配置不一致时列明差异，以原计划为目标，缺失配置也纳入待估工作；范围或来源缺失时明确列出待确认项和条件估算，不自行缩小“全部实验”。

### 8.2 统计与外推口径

- 按 **benchmark × method × experiment × model/mode × role/stage** 拆分调用数、输入 tokens、输出 tokens及总量。覆盖 actor 决策、belief/fold、候选动作、utility、lookahead、用户模拟、记忆/摘要、Judge/live_judge、RSI 更新和检索 embedding。
- **远程计费 API 与本地模型等效 tokens 分列**：当前 Qwen actor/user 在 LM Studio，本地用量不能混称远程 API 消耗；DeepSeek Judge 单列。若计划改用远程 actor/user，再单列相应场景。embedding 单列，不与生成 tokens 直接混加。
- 优先用实际 `usage.prompt_tokens/completion_tokens`；reasoning tokens、缓存输入通常是其子集，单列但不重复累加。缺失 usage 不记作 0；可用相应模型 tokenizer 估算并标注来源与可信度。
- 同一次真实上游调用只计一次：用 `call_id`/响应 ID 关联 `gateway.jsonl`、controller/transport 日志，避免多层 gateway 重复计数。历史失败、中断、重试与正式有效样本分别核算；缓存复用不重复计入新增消耗。
- 各方法分别外推，不用 native 的平均消耗代替 VoI/REVOIR/ours/STITCH。计入规划分支、历史增长、跨事件/子任务记忆、RSI 校准与冻结后调用、原生评测，以及 MemPA probe 与全量评分；中断前缀或 LifeSim 单事件不能直接当完整样本均值。
- 给出低/基准/高三档，分别注明长度、分支数、调用次数、重试率和缺失数据假设。并发 4 影响耗时，不会把总 tokens 除以 4。所有外推公式和样本 run/attempt 路径应可追溯。

### 8.3 `min_stat.md` 必须包含

1. 日期、代码提交、计划/配置来源、模型及思考模式、数据覆盖与尚缺资料。
2. 最小工程 smoke、最小科研包、全部必做实验、可选扩展的分项清单和三档总量；每项列调用数、输入/输出/总 tokens，并分别汇总远程 API 与本地等效用量。
3. 从零预算、已有实际消耗（含失败/中断/重试）、可合法复用部分、剩余增量；不同模式与数据范围分开，不能混算抵扣。
4. 每类代表样本的原始日志位置、计算公式、缺失/重复计数处理与不确定性；注明哪些用量已实测、哪些是外推。
5. SLAI-PC 实际执行的统计脚本/命令、运行时间、退出码、输出摘要及机器可读明细路径。结果正文必须保留在 `AGENT/min_stat.md`；只提交任务说明、脚本或“待估算”占位不算完成。

本项由 SLAI-PC 运维执行并交付实际结果。禁止的是 Mac 本地实验，不是远端运维运行；历史暂停快照不能作为不执行本项的理由。本助手不代替运维启动这些作业。
