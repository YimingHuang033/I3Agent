"""Pack the single-backbone v1 workload by predicted H100 time, not experiment number."""
import argparse
import json
from statistics import median

from exp_v1_slai_qwen4 import METHODS, NAME, ROOT, USERS, jobs

COUNTS = dict(zip(USERS, (20, 14, 16, 11, 13, 11, 16, 14, 16, 14, 11, 14, 12, 11, 11, 12, 15, 11, 14, 14)))
CONFIG = ROOT / "config/experiments" / NAME
DOCS = ROOT / "AGENT" / NAME


def coefficients():
    data = json.loads((ROOT / "results/accounting/smoke2_detail.json").read_text())
    rates = {}
    for r in data["runs"]:
        if r.get("checks_status") != "passed" or r["method"] not in METHODS:
            continue
        roles = [v for k,v in r["by_role"].items() if k in ("actor", "user")]
        rates[r["benchmark"], r["method"]] = [sum(v[k] for v in roles)
                                               for k in ("prompt_tokens", "completion_tokens")]
    return rates


def count(group, row):
    _, bench, _, user, cases, settings, _ = row
    if bench == "vita":
        selected = settings.get("smoke_subtask_ids")
        units = len(selected) if selected else COUNTS.get(user, 10)
        return units + int(group == 9)
    if bench == "mempa":
        return {"user_a":37, "user_c":32, "user_d":46}[user]
    if bench == "lifesim":
        return settings.get("events", 10)
    return len(cases)


def build(prefill, decode, efficiency):
    rates = coefficients()
    windows = []
    used = []
    # Each calendar window reserves 15 min for launch/drain on each device.
    def open_window():
        used.append([0.25] * 4)
        windows.append([])
    open_window()
    for group in (1,2,3,4,5,6,7,8,9):
        work = []
        for row in jobs(group, "DEVELOPMENT_WINNER"):
            _, bench, method, user, cases, settings, run = row
            units = count(group, row)
            samples = [v for (b,m),v in rates.items() if b == bench]
            if method == "DEVELOPMENT_WINNER":
                # Until the winner is known reserve the slowest eligible method.
                pin, pout = max(samples, key=lambda v:v[0]/prefill + v[1]/decode)
            elif method == "native":
                pin, pout = [median(v[i] for v in samples) for i in (0,1)]
            else:
                pin, pout = rates[bench, method]
            # MemPA preliminary questions lack their own measured unit. Reserve
            # one ordinary session per question. Full-context prefix costs count.
            hours = units * (pin/prefill + pout/decode) / 3600 / efficiency
            if hours > 11.75:
                raise ValueError(f"{run}: {hours:.1f}h requires native checkpoint slicing before scheduling")
            work.append((hours, {"group":group, "id":run, "benchmark":bench, "method":method,
                                  "user":user,"units":units,"input":int(pin*units),"output":int(pout*units)}))
        for hours, record in sorted(work, key=lambda item:-item[0]):
            for index, loads in enumerate(used):
                lane = min(range(4), key=loads.__getitem__)
                if loads[lane] + hours <= 12:
                    break
            else:
                open_window()
                index, lane = len(used)-1, 0
            used[index][lane] += hours
            record.update(lane=lane, hours=round(hours,4))
            windows[index].append(record)
        if group == 1:
            # Development acceptance is a barrier on the first four allocations.
            wall = max(used[0])
            used[0] = [wall]*4
    return windows, used


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prefill", type=float, default=6500)
    p.add_argument("--decode", type=float, default=400)
    p.add_argument("--efficiency", type=float, default=.70)
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    if min(a.prefill, a.decode, a.efficiency)<=0 or a.efficiency>1:
        p.error("positive rates and efficiency in (0,1] required")
    windows, used = build(a.prefill, a.decode, a.efficiency)
    print("H100 hours incl. startup and development barrier:", [list(map(lambda x:round(x,2),r)) for r in used])
    if not a.write:
        return
    CONFIG.mkdir(parents=True,exist_ok=True)
    DOCS.mkdir(parents=True,exist_ok=True)
    (CONFIG/"windows.json").write_text(json.dumps(windows,indent=2)+"\n",encoding="utf-8")
    for day, (rows, hours) in enumerate(zip(windows,used),1):
        text = [f"# 窗口 {day:02} · 四张 H100 80GB × 12 小时",
                f"四卡同期开机，资源上限 48 H100·h。预计四路分别 {', '.join(f'{x:.2f}' for x in hours)} h，当窗墙钟约 {max(hours):.2f} h。输入 {sum(x['input'] for x in rows):,}、输出 {sum(x['output'] for x in rows):,} tokens（助手＋模拟用户）。",
                f"排期假设为单卡批处理输入 {a.prefill:g} tokens/s、输出 {a.decode:g} tokens/s，端到端有效利用率 {a.efficiency:.0%}。按完整用户序列分配，表内工时为该行占用的单卡等效时间。详细验收和断点规则见[运行说明](../../README.md#qwen4-v1)。",
                f"在每份单卡 allocation 中使用同一个 DAY={day} 和不同 LANE=0/1/2/3 启动 scripts/qwen4_window.sh。单机四卡分别设置 CUDA_VISIBLE_DEVICES。先用 python tools/exp_v1_slai_qwen4.py --day {day} 查看全部命令。"]
        if day == 1:
            text.append("开窗先运行开发任务（--phase dev）。比较并记录开发分、合法完成率、费用，冻结 Vita/LifeSim 胜者和 B；随后在同一 12 小时配额内进入 --phase science。四卡用同一份持久目录。")
        text.append("任务组速查：d01 开发验收及冻结胜者；d02–05 三库主表；d06 原始/范围/纠正/无关/已拒历史及完整记忆；d07 跨生活场景；d08 双倍调用预算；d09 一次性/持久改口。完整判分规则、方法和各组计数见运行说明。I3Agent：　。")
        for lane in range(4):
            text += ["", f"## H100 {lane}", "", "| 实验任务 ID | 数据集 | 方法 | 原始执行单位（含前缀） | 单卡小时 |","|---|---|---|---:|---:|"]
            for r in rows:
                if r["lane"]==lane:
                    text.append(f"| {r['id']} | {r['benchmark']} | {r['method']} | {r['units']} | {r['hours']:.2f} |")
        text.extend(["", "## 本窗交付", ""])
        text.append("保存逐 attempt 的 manifest、原始轨迹、原生评分、worker 状态、每角色 usage 和失败分母。按队列清单核对每一路，未完成项下一次 allocation 优先续办。")
        if day==len(windows):
            text.append("完成实验 4 的 7 个自然改口核验（d:15→40 可看保持），并完成实验 10 的三库各 6 条盲审、36 次人工独立判断及 18 次独立模型复评。实验 5–7 的最小方法栏留空。汇总实验 0–10，列出缺失分、未投递凭据和各方法每案例的真实 token 成本。尾窗剩余时间留给复核和失败续办。")
        (DOCS/f"{day:02}_12h.md").write_text("\n\n".join(text[:4])+"\n\n"+"\n".join(text[4:])+"\n",encoding="utf-8")
    for f in DOCS.glob("[0-9][0-9]_12h.md"):
        if int(f.name[:2])>len(windows):
            f.unlink()


if __name__ == "__main__":
    main()
