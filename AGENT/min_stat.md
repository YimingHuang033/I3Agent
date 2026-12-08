# I3Agent 最小与全部实验 token 统计（SLAI-PC 实测）

> 历史运维统计快照：部分状态/预算已过时，新增 smoke2 范围、最新 ours 通过记录及统计修正要求见 smoke-test2.md。本次只取回保存，未重新执行统计；不作为最终总量承诺。

生成时间：2026-12-08T02:02:52+00:00（UTC）
生成脚本：`scripts/token_stats.py` → `scripts/write_min_stat.py`
机器可读明细：`AGENT/min_stat_detail.json`、`AGENT/min_stat_forecast.json`

## 1. 运行环境与覆盖

- 机器：SLAI-PC（Windows，RTX 5060 8 GB，32 GB RAM）。
- 基座：LM Studio `qwen/qwen3.5-9b`，加载上下文 **65536**，`parallel=1`（曾以 parallel=4 运行，单请求上下文被压到 16384 并触发 `Context size has been exceeded`；已用 `lms load ... -c 65536 --parallel 1 -y` 重载）。
- 本轮新模式：`slai-pc-nothinking`（`reasoning_effort=none`），结果 ID `qwen3.5-9b-lmstudio-nothinking`，与旧 thinking 运行分开保存。
- Judge：远程 Ark `deepseek-v4.1-flash-economy`；本轮实际有成功 judge 调用。
- 代码：`d7dc679` + 本轮本地修复（`methods/policy.py` 的 utilities/scores 数量约束与 schema、`methods/core.py` 的 length 抢救、`methods/stitch_official.py` 的 UTF-8/诊断 intent、`adapters/vita.py` 的原生本地模型 completion 上限）。
- 数据覆盖：LifeSim 6/6 方法已按 2 events 完成；Vita native 已完成 10/10 subtasks；Vita 其余 5 方法仍在运行/复跑。Pi 与 MemPA 因 Windows 虚拟化/WSL2/Docker 不可用而阻塞（见 §6），其 token 为**假设值**，未冒充实测。

## 2. 已实测并验收通过的运行（本机真实 Qwen 调用）

本轮 `checks.json status=passed` 的 attempt：

| benchmark | method | run | model_id | calls | prompt | completion | total | checks |
|---|---|---|---|---|---|---|---|---|
| lifesim | native | ops01_lifesim_native | qwen3.5-9b-lmstudio-nothinking | 32 | 28,392 | 43,465 | 71,857 | passed |
| lifesim | native | sampled01_lifesim_native | qwen3.5-9b-lmstudio | 16 | 13,248 | 44,542 | 57,790 | passed |
| lifesim | ours | ops04_lifesim_ours | qwen3.5-9b-lmstudio-nothinking | 54 | 44,940 | 51,000 | 95,940 | passed |
| lifesim | REVOIR | ops03_lifesim_revoir | qwen3.5-9b-lmstudio-nothinking | 166 | 132,691 | 53,472 | 186,163 | passed |
| lifesim | StateForge | ops01_lifesim_stateforge | qwen3.5-9b-lmstudio-nothinking | 44 | 30,840 | 41,225 | 72,065 | passed |
| lifesim | StateForge | sampled01_lifesim_stateforge | qwen3.5-9b-lmstudio | 20 | 13,405 | 53,652 | 67,057 | passed |
| lifesim | STITCH-official | ops07_lifesim_stitch_official | qwen3.5-9b-lmstudio-nothinking | 96 | 65,013 | 67,087 | 132,100 | passed |
| lifesim | VoI | ops03_lifesim_voi | qwen3.5-9b-lmstudio-nothinking | 88 | 64,487 | 50,359 | 114,846 | passed |
| vita | native | ops01_vita_native | qwen3.5-9b-lmstudio-nothinking | 124 | 1,394,103 | 106,876 | 1,500,979 | passed |
| vita | native | sampled01_vita_native | qwen3.5-9b-lmstudio | 142 | 1,673,360 | 141,861 | 1,815,221 | passed |
| vita | StateForge | ops14_vita_stateforge | qwen3.5-9b-lmstudio-nothinking | 250 | 2,462,274 | 102,171 | 2,564,445 | passed |
| vita | VoI | ops15_vita_voi | qwen3.5-9b-lmstudio-nothinking | 386 | 6,210,350 | 115,465 | 6,325,815 | passed |

合计：**12** 个通过 attempt，**1,418** 次真实上游调用，**13,004,278** total tokens（其中远程 judge 约 1,197,814）。

> 旧台账中 `sampled01_lifesim_native` / `stateforge` 仅 1 event，不满足完整 E0；本报告只把它们作为历史实测样本，不计入 6 格 LifeSim 完成数。完整 LifeSim 以 `ops01/ops03/ops04/ops07` 为准。

## 3. 最小工程贯通（24 格 + MemPA native 全量计分 1 次）

按 `smoke_test.md` 的 24 格口径（LifeSim/Vita/Pi/MemPA × 6 方法）逐格估算。`measured` 表示用本机同 benchmark×method 的通过 cell 外推；`assumed` 表示 Pi/MemPA 无本机实测、按原生 step 数假设：

| benchmark | method | units | calls | prompt | completion | total | judge | local | source |
|---|---|---|---|---|---|---|---|---|---|
| lifesim | native | 2 | 32 | 27,444 | 66,274 | 93,718 | 48,822 | 44,896 | measured |
| lifesim | StateForge | 2 | 42 | 28,825 | 74,264 | 103,090 | 47,504 | 55,586 | measured |
| lifesim | VoI | 2 | 88 | 64,487 | 50,359 | 114,846 | 58,305 | 56,541 | measured |
| lifesim | REVOIR | 2 | 166 | 132,691 | 53,472 | 186,163 | 55,410 | 130,753 | measured |
| lifesim | ours | 2 | 54 | 44,940 | 51,000 | 95,940 | 55,153 | 40,787 | measured |
| lifesim | STITCH-official | 2 | 96 | 65,013 | 67,087 | 132,100 | 73,236 | 58,864 | measured |
| vita | native | 10 | 133 | 1,533,731 | 124,369 | 1,658,100 | 200,258 | 1,457,842 | measured |
| vita | StateForge | 10 | 250 | 2,462,274 | 102,171 | 2,564,445 | 185,905 | 2,378,540 | measured |
| vita | VoI | 10 | 386 | 6,210,350 | 115,465 | 6,325,815 | 221,183 | 6,104,632 | measured |
| vita | REVOIR | 10 | 250 | 2,462,274 | 115,465 | 2,564,445 | 200,258 | 2,364,187 | inferred_from_benchmark |
| vita | ours | 10 | 250 | 2,462,274 | 115,465 | 2,564,445 | 200,258 | 2,364,187 | inferred_from_benchmark |
| vita | STITCH-official | 10 | 250 | 2,462,274 | 115,465 | 2,564,445 | 200,258 | 2,364,187 | inferred_from_benchmark |
| pi | native | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| pi | StateForge | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| pi | VoI | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| pi | REVOIR | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| pi | ours | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| pi | STITCH-official | 3 | 180 | 1,260,000 | 72,000 | 1,332,000 | 120,000 | 1,212,000 | assumed |
| mempa | native | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | StateForge | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | VoI | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | REVOIR | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | ours | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | STITCH-official | 15 | 45 | 292,500 | 13,500 | 306,000 | 0 | 306,000 | assumed |
| mempa | native | 108 | 324 | 2,106,000 | 97,200 | 2,203,200 | 0 | 2,203,200 | assumed (native full 1-108) |

合计（含 MemPA full 108 steps 的 native 一次）：**3,671 calls / 30,998,752 total**；
其中本地 Qwen 等效 28,732,202，远程 DeepSeek Judge 2,266,550；
三档：低 18,599,252 / 基准 30,998,752 / 高 52,697,876。

## 4. 最小科研包、全部必做实验、可选扩展

单位定义：LifeSim = 原生 eval event；Vita = 一个 10-subtask 用户；Pi = 一个 task；MemPA = 一个 step。

- 最小科研包 `subset`：LifeSim 8 用户×10 events，Vita 8 用户，Pi 5 persona×6 tasks，MemPA user_a 108 steps；每格 6 方法。
- 全部必做 `main`：LifeSim 24 用户×10 events，Vita 55 用户，Pi 5 persona×20 tasks，MemPA 3 用户×108 steps；每格 6 方法、1 重复。
- 机制 `mechanisms`：E2 5 个条件、E3 3 个分支、E4 Pi 4 分支 + MemPA 2 probe×2。
- RSI `rsi`：LifeSim/Vita/Pi 三臂（3 arms）；MemPA RSI 当前 blocked。
- 消融 E7：`config/experiments` 无 E7 配置，按“待补配置”计入，不能伪造数字。
- 可选扩展：多模型、额外 seed/重复、远程 actor/user 场景，未在当前协议中启用，未计入必做总量。

| scope | calls | prompt | completion | total | judge | local | low | high |
|---|---|---|---|---|---|---|---|---|
| smoke_e0 | 3671 | 29,377,577 | 1,661,056 | 30,998,752 | 2,266,550 | 28,732,202 | 18,599,252 | 52,697,876 |
| subset | 44016 | 243,517,416 | 24,908,672 | 268,107,040 | 30,402,176 | 237,704,864 | 160,864,224 | 455,781,968 |
| main | 182737 | 1,301,140,735 | 97,506,416 | 1,396,453,665 | 131,058,248 | 1,265,395,417 | 837,872,199 | 2,373,971,232 |
| mechanisms | 452 | 3,727,819 | 191,972 | 3,909,156 | 320,206 | 3,588,950 | 2,345,494 | 6,645,565 |
| rsi | 2460 | 14,360,922 | 1,471,395 | 15,792,435 | 2,028,069 | 13,764,366 | 9,475,461 | 26,847,140 |
| ablations | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## 5. 从零、已有消耗、可复用、剩余增量

- **从零重跑最小 smoke**：基准 30,998,752 total（低/高见 §3）。
- **已有实际消耗（全部 attempt，含失败/中断/重试/旧 thinking 样本）**：3,898 calls，33,897,155 total；其中 judge 约 1,727,361。
- **可合法复用**：仅 `checks.json status=passed` 的 attempt，共 12 个，13,004,278 total。旧 LifeSim 单事件记录不抵扣完整 E0。
- **剩余增量（按 benchmark 粗算）**：

| benchmark | smoke 目标 total | 本轮已完成 | 剩余增量 |
|---|---|---|---|
| lifesim | 725,857 | 672,971 | 52,886 |
| vita | 18,241,695 | 10,391,239 | 7,850,456 |
| pi | 7,992,000 | 0 | 7,992,000 |
| mempa | 4,039,200 | 0 | 4,039,200 |

Vita 5 个非 native 方法仍在跑；其完成后从上表 Vita 剩余中扣除。Pi/MemPA 的剩余数全部属于外部阻塞项，不是“已完成”。

## 6. 阻塞与不确定性

1. **Pi-Bench**：需要 Linux Docker/NanoBot/AppWorld；本机 `docker` 不存在，WSL2 因固件虚拟化未开启且 `VirtualMachinePlatform` 未生效，无法启动。当前没有 Pi 的真实网关日志，故 §3/§4 的 Pi 行全部是 `assumed`。
2. **MemPABench**：POSIX `fcntl`、probe 隔离与 native `run_plan.yaml` 依赖 Linux；同样无法在本机执行。MemPA 行全部是 `assumed`，MemPA full 未运行。
3. **上下文**：并行 4 时 LM Studio 将单请求上下文压到 16384，导致 `Context size has been exceeded`（stateforge/voi/revoir/stitch 的早期 attempt 因此失败或中断）。parallel=1 + 65536 已修复；失败 evidence 保留。
4. **Truncation**：nothinking 下曾出现 `finish_reason=length`（voi ops06 一次 27 分钟、16384 tokens 的跑飞），已加入 JSON 前缀抢救和 2048–4096 token 的规划调用上限；LifeSim 通过运行没有 length。
5. **外推公式**：`tokens = units × tokens_per_unit`；`units` 来自 `config/experiments|config/cases` 的明确计数。低/高分别按 0.6×/1.7× 基准，覆盖 prompt 增长、分支数、重试率和长度假设。Pi/MemPA 的 per-unit 假设：Pi 60 calls × 7k prompt/task；MemPA 3 calls × 6.5k prompt/step，均未实测。
6. **缺失/重复计数**：只统计 `kind=gateway_call` 的 JSONL 行；缺 usage 的记 `usage_missing`，不按 0 累加。reasoning tokens 是 completion 的子集，单列不重复加总。每个上游请求只计一次；旧 attempt 没有 response id，无法做缓存去重，已作为已知限制记录。

## 7. 复现命令与输出

```powershell
Set-Location C:\Users\260010191\Projects\I3Agent
.venvs\lifesim\Scripts\python.exe scripts/token_stats.py `
  --out AGENT/min_stat_detail.json --forecast-out AGENT/min_stat_forecast.json
.venvs\lifesim\Scripts\python.exe scripts/write_min_stat.py
```

统计只读 `results/**/gateway.jsonl`（本机新结果 + `backup/I3Agent-Benchmarks/results`），不调用模型、不启动 benchmark。输出：

- `AGENT/min_stat_detail.json`：逐 run 的 calls/prompt/completion/reasoning/total、role 拆分、checks/status。
- `AGENT/min_stat_forecast.json`：per-benchmark×method 的 per-unit profile、scope 单元数、低/基准/高。
- 本文件：`AGENT/min_stat.md`。

代表日志（可直接追溯）：

- `C:\Users\260010191\Projects\backup\I3Agent-Benchmarks\results\smoke\lifesim\native\qwen3.5-9b-lmstudio\sampled01_lifesim_native\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\native\qwen3.5-9b-lmstudio-nothinking\ops01_lifesim_native\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\ours\qwen3.5-9b-lmstudio-nothinking\ops04_lifesim_ours\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\revoir\qwen3.5-9b-lmstudio-nothinking\ops03_lifesim_revoir\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\backup\I3Agent-Benchmarks\results\smoke\lifesim\stateforge\qwen3.5-9b-lmstudio\sampled01_lifesim_stateforge\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\stateforge\qwen3.5-9b-lmstudio-nothinking\ops01_lifesim_stateforge\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\stitch_official\qwen3.5-9b-lmstudio-nothinking\ops07_lifesim_stitch_official\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\lifesim\voi\qwen3.5-9b-lmstudio-nothinking\ops03_lifesim_voi\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\backup\I3Agent-Benchmarks\results\smoke\vita\native\qwen3.5-9b-lmstudio\sampled01_vita_native\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\vita\native\qwen3.5-9b-lmstudio-nothinking\ops01_vita_native\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\vita\stateforge\qwen3.5-9b-lmstudio-nothinking\ops14_vita_stateforge\attempts\a01/gateway.jsonl`
- `C:\Users\260010191\Projects\I3Agent\results\smoke\vita\voi\qwen3.5-9b-lmstudio-nothinking\ops15_vita_voi\attempts\a01/gateway.jsonl`

## 8. 结论

- 本机能够完成并已完成的 Windows 部分：**LifeSim 6/6 格 + Vita native 10/10 subtasks**，均有真实 Qwen 网关调用、原生评分与 `checks.json passed`。
- Vita 其余 5 格仍在实际运行（非模拟），完成后本报告用同一脚本重算即可。
- Pi 与 MemPA 是硬件/平台阻塞，不是数据或代码可以绕过；在用户允许启用固件虚拟化并重启 Windows 之前，不能声称完成。
