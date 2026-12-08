#!/usr/bin/env python3
"""Render AGENT/min_stat.md from the offline detail/forecast JSON.

The report is generated, not hand-written, so every number in it is traceable
to ``results/accounting/min_stat_detail.json`` and ``results/accounting/min_stat_forecast.json`` produced
by ``tools/token_stats.py``.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DETAIL = ROOT / "results" / "accounting" / "min_stat_detail.json"
FORECAST = ROOT / "results" / "accounting" / "min_stat_forecast.json"
OUT = ROOT / "AGENT" / "min_stat.md"

METHOD_LABEL = {
    "native": "native",
    "stateforge": "StateForge",
    "voi": "VoI",
    "revoir": "REVOIR",
    "ours": "ours",
    "stitch_official": "STITCH-official",
}


def fmt(n: float) -> str:
    return f"{round(n):,}"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def main() -> int:
    detail = json.loads(DETAIL.read_text(encoding="utf-8"))
    forecast = json.loads(FORECAST.read_text(encoding="utf-8"))
    scopes = forecast["scopes"]
    actual = forecast["actual"]

    valid = [r for r in detail["runs"] if r["checks_status"] == "passed"]
    valid_total = sum(r["total_tokens"] for r in valid)
    valid_calls = sum(r["calls"] for r in valid)
    valid_judge = sum(
        sum(a.get("total_tokens", 0) for role, a in r["by_role"].items() if role == "judge")
        for r in valid
    )
    all_total = detail["total_tokens_total"]
    all_calls = detail["calls_total"]
    reclaim = sum(
        sum(a.get("total_tokens", 0) for role, a in r["by_role"].items() if role == "judge")
        for r in detail["runs"]
    )

    run_rows = []
    for r in sorted(valid, key=lambda x: (x["benchmark"], x["method"], x["run"])):
        run_rows.append([
            r["benchmark"], METHOD_LABEL.get(r["method"], r["method"]), r["run"], r["model"],
            str(r["calls"]), fmt(r["prompt_tokens"]), fmt(r["completion_tokens"]),
            fmt(r["total_tokens"]), "passed",
        ])

    smoke = scopes["smoke_e0"]
    smoke_rows = []
    for c in smoke["cells"]:
        if c.get("status") == "blocked_or_not_applicable":
            continue
        smoke_rows.append([
            c["benchmark"], METHOD_LABEL.get(c["method"], c["method"]), str(c["units"]),
            str(c["calls"]), fmt(c["prompt_tokens"]), fmt(c["completion_tokens"]),
            fmt(c["total_tokens"]), fmt(c["judge_tokens"]), fmt(c["local_tokens"]), c["source"],
        ])

    scope_rows = []
    for name in ("smoke_e0", "subset", "main", "mechanisms", "rsi", "ablations"):
        t = scopes[name]["totals"]
        scope_rows.append([
            name, str(t["calls"]), fmt(t["prompt_tokens"]), fmt(t["completion_tokens"]),
            fmt(t["total_tokens"]), fmt(t["judge_tokens"]), fmt(t["local_tokens"]),
            fmt(t["low_total"]), fmt(t["high_total"]),
        ])

    # Remaining smoke increment: smoke estimate minus already passed Windows cells.
    remaining_rows = []
    for bench in ("lifesim", "vita", "pi", "mempa"):
        cells = [c for c in smoke["cells"] if c["benchmark"] == bench and c.get("status") != "blocked_or_not_applicable"]
        target = sum(c["total_tokens"] for c in cells)
        done = [r for r in valid if r["benchmark"] == bench and "nothinking" in r["model"]]
        done_total = sum(r["total_tokens"] for r in done)
        remaining_rows.append([bench, fmt(target), fmt(done_total), fmt(max(0, target - done_total))])

    md = f"""# I3Agent 最小与全部实验 token 统计（SLAI-PC 实测）

生成时间：{forecast['generated_at']}（UTC）
生成脚本：`tools/token_stats.py` → `tools/write_min_stat.py`
机器可读明细：`results/accounting/min_stat_detail.json`、`results/accounting/min_stat_forecast.json`

## 1. 运行环境与覆盖

- 机器：SLAI-PC（Windows，RTX 5060 8 GB，32 GB RAM）。
- 基座：LM Studio `qwen/qwen3.5-9b`，加载上下文 **65536**，`parallel=1`（曾以 parallel=4 运行，单请求上下文被压到 16384 并触发 `Context size has been exceeded`；已用 `lms load ... -c 65536 --parallel 1 -y` 重载）。
- 本轮新模式：`slai-pc-nothinking`（`reasoning_effort=none`），结果 ID `qwen3.5-9b-lmstudio-nothinking`，与旧 thinking 运行分开保存。
- Judge：远程 Ark `deepseek-v4.1-flash-economy`；本轮实际有成功 judge 调用。
- 代码：`d7dc679` + 本轮本地修复（`methods/policy.py` 的 utilities/scores 数量约束与 schema、`methods/core.py` 的 length 抢救、`methods/stitch_official.py` 的 UTF-8/诊断 intent、`adapters/vita.py` 的原生本地模型 completion 上限）。
- 数据覆盖：LifeSim 6/6 方法已按 2 events 完成；Vita native 已完成 10/10 subtasks；Vita 其余 5 方法仍在运行/复跑。Pi 与 MemPA 因 Windows 虚拟化/WSL2/Docker 不可用而阻塞（见 §6），其 token 为**假设值**，未冒充实测。

## 2. 已实测并验收通过的运行（本机真实 Qwen 调用）

本轮 `checks.json status=passed` 的 attempt：

{table(["benchmark","method","run","model_id","calls","prompt","completion","total","checks"], run_rows)}

合计：**{len(valid)}** 个通过 attempt，**{valid_calls:,}** 次真实上游调用，**{fmt(valid_total)}** total tokens（其中远程 judge 约 {fmt(valid_judge)}）。

> 旧台账中 `sampled01_lifesim_native` / `stateforge` 仅 1 event，不满足完整 E0；本报告只把它们作为历史实测样本，不计入 6 格 LifeSim 完成数。完整 LifeSim 以 `ops01/ops03/ops04/ops07` 为准。

## 3. 最小工程贯通（24 格 + MemPA native 全量计分 1 次）

按 `smoke_test.md` 的 24 格口径（LifeSim/Vita/Pi/MemPA × 6 方法）逐格估算。`measured` 表示用本机同 benchmark×method 的通过 cell 外推；`assumed` 表示 Pi/MemPA 无本机实测、按原生 step 数假设：

{table(["benchmark","method","units","calls","prompt","completion","total","judge","local","source"], smoke_rows)}

合计（含 MemPA full 108 steps 的 native 一次）：**{smoke['totals']['calls']:,} calls / {fmt(smoke['totals']['total_tokens'])} total**；
其中本地 Qwen 等效 {fmt(smoke['totals']['local_tokens'])}，远程 DeepSeek Judge {fmt(smoke['totals']['judge_tokens'])}；
三档：低 {fmt(smoke['totals']['low_total'])} / 基准 {fmt(smoke['totals']['total_tokens'])} / 高 {fmt(smoke['totals']['high_total'])}。

## 4. 最小科研包、全部必做实验、可选扩展

单位定义：LifeSim = 原生 eval event；Vita = 一个 10-subtask 用户；Pi = 一个 task；MemPA = 一个 step。

- 最小科研包 `subset`：LifeSim 8 用户×10 events，Vita 8 用户，Pi 5 persona×6 tasks，MemPA user_a 108 steps；每格 6 方法。
- 全部必做 `main`：LifeSim 24 用户×10 events，Vita 55 用户，Pi 5 persona×20 tasks，MemPA 3 用户×108 steps；每格 6 方法、1 重复。
- 机制 `mechanisms`：E2 5 个条件、E3 3 个分支、E4 Pi 4 分支 + MemPA 2 probe×2。
- RSI `rsi`：LifeSim/Vita/Pi 三臂（3 arms）；MemPA RSI 当前 blocked。
- 消融 E7：`config/experiments` 无 E7 配置，按“待补配置”计入，不能伪造数字。
- 可选扩展：多模型、额外 seed/重复、远程 actor/user 场景，未在当前协议中启用，未计入必做总量。

{table(["scope","calls","prompt","completion","total","judge","local","low","high"], scope_rows)}

## 5. 从零、已有消耗、可复用、剩余增量

- **从零重跑最小 smoke**：基准 {fmt(smoke['totals']['total_tokens'])} total（低/高见 §3）。
- **已有实际消耗（全部 attempt，含失败/中断/重试/旧 thinking 样本）**：{all_calls:,} calls，{fmt(all_total)} total；其中 judge 约 {fmt(reclaim)}。
- **可合法复用**：仅 `checks.json status=passed` 的 attempt，共 {len(valid)} 个，{fmt(valid_total)} total。旧 LifeSim 单事件记录不抵扣完整 E0。
- **剩余增量（按 benchmark 粗算）**：

{table(["benchmark","smoke 目标 total","本轮已完成","剩余增量"], remaining_rows)}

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
Set-Location C:\\Users\\260010191\\Projects\\I3Agent
.venvs\\lifesim\\Scripts\\python.exe tools/token_stats.py `
  --out results/accounting/min_stat_detail.json --forecast-out results/accounting/min_stat_forecast.json
.venvs\\lifesim\\Scripts\\python.exe tools/write_min_stat.py
```

统计只读 `logs/**/gateway.jsonl` 及历史 `results/**/gateway.jsonl`（本机新结果 + `backup/I3Agent-Benchmarks/results`），不调用模型、不启动 benchmark。输出：

- `results/accounting/min_stat_detail.json`：逐 run 的 calls/prompt/completion/reasoning/total、role 拆分、checks/status。
- `results/accounting/min_stat_forecast.json`：per-benchmark×method 的 per-unit profile、scope 单元数、低/基准/高。
- 本文件：`AGENT/min_stat.md`。

代表日志（可直接追溯）：

{chr(10).join(f"- `{r.get('gateway_log') or r['attempt_dir'] + '/gateway.jsonl'}`" for r in sorted(valid, key=lambda x: (x['benchmark'], x['method']))[:12])}

## 8. 结论

- 本机能够完成并已完成的 Windows 部分：**LifeSim 6/6 格 + Vita native 10/10 subtasks**，均有真实 Qwen 网关调用、原生评分与 `checks.json passed`。
- Vita 其余 5 格仍在实际运行（非模拟），完成后本报告用同一脚本重算即可。
- Pi 与 MemPA 是硬件/平台阻塞，不是数据或代码可以绕过；在用户允许启用固件虚拟化并重启 Windows 之前，不能声称完成。
"""
    OUT.write_text(md, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
