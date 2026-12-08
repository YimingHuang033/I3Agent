# I3Agent smoke-test2：四小时优先贯通与四卡分流

> 2026-12-08。**当前只整理和同步，禁止启动任何实验、测试、模型调用或调度任务。** 下述命令是运维后续执行清单。Mac 始终不做实验；“本地四小时”指 SLAI-PC。运维恢复执行后可自行 debug、调整并用新 run 重试，保留证据；不要重启机器或现有模型服务。

## 1. 已有结果：以实际 artifacts 为准

只读采集源：SLAI-PC `Projects/I3Agent/results/smoke/`，快照在 [reviews/slai-results-20261208.jsonl](reviews/slai-results-20261208.jsonl)。审阅了已有 status/checks 和统计文件，没有重跑验收器；`passed` 指原运行生成的检查结果，不表示本次独立复验。以下均为 `qwen3.5-9b-lmstudio-nothinking`、`a01`。

- LifeSim 六方法均完成 **2 events × 2 rounds**，原生七类评测和分数复算通过：native `ops01_lifesim_native` 13.4 分钟；StateForge `ops01_lifesim_stateforge` 14.7 分钟；VoI `ops03_lifesim_voi` 24.7 分钟；REVOIR `ops03_lifesim_revoir` 36.0 分钟；ours `ops04_lifesim_ours` 27.0 分钟；STITCH `ops07_lifesim_stitch_official` 30.4 分钟。单轮合计约 **146 分钟**，不含安装、失败重试。
- Vita `U010122` **10/10 subtasks** 通过：native `ops01_vita_native` 1.45 小时；StateForge `ops14_vita_stateforge` 3.14 小时；VoI `ops15_vita_voi` 4.66 小时；ours `ops18_vita_ours` **5.82 小时**。不能承诺本机四小时从零跑完 Vita 六方法。
- Vita REVOIR `ops21_vita_revoir`、STITCH `ops20_vita_stitch_official` 的 status 仍写 `running`，但没有通过 checks；**不等于进程仍存活**。STITCH 另有 `ops17` 六小时超时；运维接手应关联 PID/心跳判定遗留状态，不能仅凭 status 自动重复提交。
- MemPA native `ops22`–`ops26` 均约 6–9 秒失败，无通过检查；Pi 无本次完整贯通证据。WSL 已安装，本次 `wsl --list --verbose` 显示 **Ubuntu-24.04 / Running / version 2**，但这不证明 Docker/AppWorld、Linux venv、网络或 MemPA 已能运行。
- 当前完整 E0 覆盖 **10/24**（LifeSim 6、Vita native/StateForge/VoI/ours 共 4），剩余 **14 格**：Vita 2、Pi 6、MemPA 6，另 MemPA native full 1 次。旧单事件 LifeSim 不重复抵扣。

`AGENT/min_stat.md` 是运维历史交付，正文尚未包含最新 ours 完成记录，其 Pi/MemPA 仍为假设。不得将其粗估当作四小时保证；后续更新同时保留统计口径和原始明细。

## 2. 新版范围：先补缺，不全量重跑

smoke2 是**工程快速贯通**，独立于原 `smoke` 24 格和 `smoke_full`，不替代主实验、机制实验或 RSI。原 24 格目标和原配置保留，不把缩小范围标成完整 E0。

### SLAI-PC 四小时窗口：已有证据复用 + 4 个新 cell

1. 复用上述 LifeSim 六方法、Vita 四方法通过证据，逐项列明原 commit、模式、范围和 config hash；这是旧版本证据，不能声称新提交已回归通过。若相关接口改动必须新跑，先以 LifeSim native/ours 作回归，计入同一四小时预算并相应分流其余 cell。
2. **Pi：native、ours 各 1 cell**。persona `researcher`，数据 ID **`researcher_task_001`**，它在原三任务依赖链中最先执行；不选依赖 `001/004` 的 `006` 单独跑。保留原 NanoBot/TestChannel/AppWorld、`/new`、workspace、工具格式和 PROC/COMP 双评分，`max_turns=30`、tool iterations 20 不缩短。
3. **MemPA：native、ours 各 1 cell**。`user_a / acc-range 1-15 / nanobot_file_memory / score=false / probe-concurrency=1`，保留原顺序、`evolv_01` 主线提交、`pre_01` probe 与 checkpoint/restore/discard，主线 read_write、probe read_only + skip_consolidation。原 run_plan 为实际 step ID/数量依据；先导出清单，若 1-15 未覆盖上述边界，标为部分覆盖并转完整任务，不删前置记录凑范围。**不再缩成纯导入或单条对话**。
4. MemPA 此窗口验真实 IX_* 和 probe 隔离，不宣称 full 原评分已通过；全量 `99+33` 与 33 probes 另排。Pi/MemPA 必须生成可追溯 checks；目前统一验收器不完整，运维先补齐并记录真实命令，不得手写 `passed`。

新版配置在 `config/experiments/smoke2/{pi,mempa,lifesim,vita}.yaml`。LifeSim/Vita 保持完整事件/子任务配置作为回归/四卡入口；SLAI-PC 不默认对这两项提交全方法矩阵。新结果写 `results/smoke2/`，禁止与旧 smoke 结果混算。

### 四小时预算（总墙钟，不是每项四小时）

- WSL 环境、网络、凭据与 native 工具准备：最多 **30 分钟**。
- Pi native/ours：各最多 **35 分钟**，合计 70 分钟。
- MemPA native/ours：各最多 **45 分钟**，合计 90 分钟。
- debug/一次针对性重试预留 **30 分钟**；整理产物 **20 分钟**。合计 **240 分钟**。

这是调度预算，Pi/MemPA 尚无实测吞吐，**不是完成时间保证**。准备超过 30 分钟、任一 cell 超额或需额外回归时，记录 blocker 并将剩余 cell 转四卡队列，不靠压低 turns/steps、截断上下文或跳过 evaluator 强行通过。阶段到点不再提交新任务；运行中的任务只在安全边界停止，超时按 owned worker PID 清理进程树，保留日志与 interrupted 状态，不能杀 LM Studio/其他项目服务。外层强制停止须先修复当前 Windows 只 kill launcher 的问题；WSL 用独立进程组。

## 3. 模型与 WSL 约束

- 继续 `qwen/qwen3.5-9b`，Judge/live_judge 继续现有 Ark `deepseek-v4.1-flash-economy`。快速工程 smoke 优先用现有 `slai-pc-nothinking`，其他模式独立记录。
- 历史运维报告：LM Studio 并发 4 曾把单请求上下文变成 16384 并报 exceeded；随后切为 **parallel=1、context=65536**。本次没有调用模型 API 独立确认。后续先确认实际服务参数；**未证明每请求 65536 前按 1 个推理 cell 串行**，不直接恢复旧四路调度。实验上限 4 与模型 slot 数不是同一概念。
- WSL 内独立建 Linux 环境，例如 `.venvs/linux/{controller,pi,mempa,vita,lifesim,stitch}`；不要执行 Windows `Scripts/python.exe` 充当 Linux worker。benchmark 本体仍位于 I3Agent 根目录四个文件夹；WSL 挂载/原生 ext4 路径、venv、Docker socket 都记入 machine-local 配置。涉及 symlink/junction 的 Windows 路径先验证 Linux 解释结果。
- WSL 到 Windows LM Studio 的 IP/路由按实际 networking 配置决定，不能默认 localhost；gateway 必须对 native worker 可达。Pi 容器还需能反向连 controller/gateway，AppWorld service readiness、volume/workspace、native tool 返回必须实际检查。
- Judge 凭据不落 Git；Windows DPAPI 文件不能在 Linux 直接解密。由同账户 Windows 读取后经受保护的环境变量传入，禁止记录明文。模型下载、embedding/STITCH 依赖和 Pi image digest 属安装准备，缺失不算 benchmark 失败或通过。
- `config/models/slai-pc*.yaml` 是 Windows loopback 模板。WSL 使用新的 ignored `config/models/local-wsl.yaml`，覆盖 actor/user URL，保留 Judge、采样、输出上限并给唯一 model_id。Linux worker 路径经 ignored `config/experiments/local-smoke2/<benchmark>.yaml` 覆盖，完整复制 smoke2 范围并记录 resolved config；不得把 Windows launcher 指向 WSL worker。

## 4. 四卡分流：先排队，当前不提交

**优先队列**：Vita REVOIR/STITCH，各完整 `U010122`；其后 Pi/MemPA 四个 baseline（StateForge、VoI、REVOIR、STITCH），以及 SLAI-PC 四小时未完成的 native/ours。即使单任务能跑，整体预计超出剩余窗口也应转移。MemPA native full 单独长任务，`user_a/1-108/score=true`，不能挤入四小时窗口。

- Vita 十个数据 ID：`sub_U010122_1` 至 `sub_U010122_10`，原顺序、rewrite、trajectory、max_steps=50。不要截前两个 subtasks或裁记忆让 smoke 变快；只改 native completion cap 的行为见根 `modify.md`。
- Pi 四卡完整 E0：`researcher_task_001 → researcher_task_004 → researcher_task_006`，保持依赖共享 workspace。smoke2 的单 `001` 不抵扣完整三任务格子。
- MemPA baseline 交互仍为 `user_a/1-15`；full native 为 `user_a/1-108`。LifeSim 若回归为 `event_childcare_154910448` 前 2 events，每 event 2 rounds。
- 四卡指用户已有 **BBQCard2 候选资源**，本次未登录、不预设空闲/显存/调度目录/推理服务。届时新建独立 clone/分支，不能覆盖该节点旧 I3Agent 项目或复用其结果。运维先盘点，不影响其他项目；若采用其他四卡节点，按同样约束登记。
- 四卡实际执行前使用与 SLAI-PC 相同 Git commit，原四基准版本/数据 hash，Qwen 权重、tokenizer、chat template、非思考模式、上下文至少 65536，Judge 与采样保持一致。记录推理后端差异和硬件；不同后端结果分组，不能视为严格同分布复用。
- 依据实际显存选择每卡副本或 tensor parallel；**4 卡不代表一定可开 4 个 65536 slot**。先小样本实测再估耗时，保留重试/排队开销；目前不承诺云端完成时间。
- 不共享可写 workspace/probe 状态。同一 persona/用户的依赖步骤串行；并行粒度是独立方法 cell。运行后由运维把结果汇总到 SLAI-PC `results/smoke2/` 或登记只读远端 URI/校验清单，不向 Git 上传巨量轨迹。

## 5. 运维后续执行入口（现在不要执行）

WSL 在正确 Linux controller 环境、模型配置与 worker 路径准备后，用以下模板。`local-smoke2` 是上一节要求运维生成的本机覆盖配置，当前不提供假可运行占位文件：

```bash
# WSL / I3Agent 根目录；逐项执行，下一项先确认总预算余额
.venvs/linux/controller/bin/python scripts/run_one.py \
  --experiment local-smoke2 --benchmark pi --method native \
  --model local-wsl --run-id smoke2_pi_native_YYYYMMDD --execute
# 再 pi/ours、mempa/native、mempa/ours；每项使用新的 run-id
```

因 CLI 的 experiment 同时决定结果目录，上述输出实际在 `results/local-smoke2/`；运维需在报告显式登记为 smoke2 的 machine-local 配置变体，汇总同时扫描两目录。不要只移动目录破坏绝对产物引用；若改用共享配置 `--experiment smoke2`，须先使 worker_python/endpoint 分层支持 Linux，并记录改动。

Windows LifeSim/Vita 如后续需要回归，可用 `AGENT/start_smoke.ps1 -Experiment smoke2 -Benchmark lifesim -Method native -Prefix <new> -ModelProfile slai-pc-nothinking`；它仍只适用于 Windows 两基准，**不会启动 WSL Pi/MemPA**。旧启动器默认 smoke，不能整批重新启用历史计划任务。

## 6. 验收、统计与交付

- 每格记录机器、commit、upstream/data hash、case IDs、原生阶段、有效配置、模式/slot/context、run/attempt ID；原始失败/length/抢救/重试不能删除。真实消息、工具动作与返回、评分输入及结果必须闭环。
- LifeSim/Vita 继续原有 `scripts/check_*_smoke.py` 与原聚合；Pi 要 PROC+COMP、实际工具/工作目录证据；MemPA 要主线/probe 前后状态 hash、只读/回滚/commit 证据。partial/blocked/interrupted/failed 与 full_pass 分开。
- 运行产物：`results/<experiment>/<benchmark>/<method>/<model_id>/<run>/attempts/aNN/`，保留 manifest、worker_config、command、native、logs、traces、state、gateway/usage、scores、checks、status。运行代码仍在 scripts/adapters/methods，运维说明/日志/审阅统一在 AGENT，原基准差异统一根 modify.md。
- 运维完成后生成 `AGENT/smoke2_result.md`：新 4 格和复用 10 格逐项列结果；列真实墙钟、安装/调试开销、尚缺的 baseline 与完整 E0 覆盖；不能将快速贯通的 4 格算作原完整格全部通过。
- 更新 `AGENT/min_stat.md` 及其机器明细：**新增 smoke2 四小时包、原完整 E0、最小科研包、全部实验分开估算**；按 benchmark×method×模式×role/stage 去重实际调用，远程 Judge 和本地 Qwen tokens 分列，失败调试单列。原报告混合 thinking/nothinking profile、推断方法的 prompt+completion 不等 total、E7=0 但配置缺失等问题要明确修正；缺失写 unknown，不作为零成本。不能用总 token 粗减已完成 token 得到严格剩余 cell 预算。
- 工程修复与现有通过证据的版本差异写 `AGENT/logs/ops-log.md`；基准相对修改追加根 `modify.md`。不靠改 evaluator、丢弃 dependencies、减少方法内部关键分支制造通过。

## 7. 本次交付状态

已完成：只读结果审阅、保留运维修复与历史统计、smoke2 范围/配置、AGENT 目录整合及根 modify.md。未做：任何新测试、实验、模型调用、WSL 安装、四卡提交或后台调度。本文件取代旧 smoke_test.md 的默认执行顺序；旧文件保留完整 E0 和统计口径。用户当前暂停运行要求优先，后续由运维获准恢复后执行。
