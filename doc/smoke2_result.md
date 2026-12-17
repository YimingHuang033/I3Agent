# smoke2 本机单 case 执行结果（local-smoke2）

执行日期：2026-12-08（CST）。机器：SLAI-PC，Windows + RTX 5060 8 GB + 32 GB RAM。
代码基线：`8f8c44d` 加本轮本机接入修复（见`doc/modify.md` 与 `logs/operations.md`）。
本轮 16 格全部为新跑，不复用旧 `results/smoke` 证据；旧 LifeSim/Vita 通过记录只作为历史背景，未计入本表。

## 1. 运行配置

- 唯一清单：`doc/smoke2_matrix.json`，四 baseline × 四 benchmark，ours 不跑。
- case：Pi `researcher_task_001`；Vita `sub_U010122_1`；MemPA `user_a` acc 1-1；LifeSim `event_childcare_154910448` 第 1 event × 2 rounds。
- 模型：LM Studio 本机 Qwen。actor 0.8B 用于快速规划；native user/复杂 PA 用 9B。实测 LM Studio `qwen3.5-0.8b` 以 `-c 131072 --parallel 2` 加载，单请求可接受 50,016 token prompt；`qwen/qwen3.5-9b` 以 `-c 65536 --parallel 2` 加载（单请求 32,768 token），满足“至少 32k、并发≥2”。两模型同时加载时显存约 7.8 GB。
- judge：远程 Ark `deepseek-v4.1-flash-economy`，`reasoning_effort=none`，避免 reasoning 吃空答案。
- 配置：`config/experiments/local-smoke2/*.yaml`、`config/models/{q08,hybrid,v9}.yaml`（均被 Git ignore）。q08=0.8B；hybrid=0.8B actor + 9B user；v9=9B actor+user。

## 2. 16 格结果

“原生结果”列只记录原 benchmark 产物：LifeSim 原生七项指标；Vita 原生 reward 与 coverage；Pi 原生任务状态与 evaluator 文件；MemPA 原生 ledger/transcript。`score=false` 的 MemPA 不声称 full score。

| benchmark | method | run / attempt | 模型 | 原生结果 | checks | 墙钟 | calls | total tokens |
|---|---|---|---|---|---:|---:|---:|---:|
| lifesim | StateForge | `s2_lsf2` / a01 | q08 | 1 event；IR/IC 0；NAT 20 COH 20 PA 14.3 EA 60 RR 100 | passed | 179.8 s | 20 | 27,748 |
| lifesim | VoI | `s2_lvoi` / a01 | q08 | 1 event；IR/IC 0；NAT 40 COH 40 PA 42.9 EA 60 RR 100 | passed | 175.0 s | 45 | 38,257 |
| lifesim | REVOIR | `s2_lrv` / a01 | q08 | 1 event；IR/IC 0；NAT 20 COH 20 PA 14.3 EA 40 RR 100 | passed | 349.6 s | 59 | 47,903 |
| lifesim | STITCH official | `s2_lst2` / a01 | q08 | 1 event；IR/IC 0；NAT 40 COH 20 PA 14.3 EA 20 RR 100 | passed | 252.7 s | 80 | 58,122 |
| vita | StateForge | `s2_vsf` / a01 | q08 | agent_stop；1/1 subtask；reward 0.0 | passed | 46.7 s | 6 | 36,543 |
| vita | VoI | `s2_vvoi6` / a01 | q08 | agent_stop；1/1 subtask；reward 0.0 | passed | 542.0 s | 49 | 294,962 |
| vita | REVOIR | `s2_vrv3` / a01 | q08 | agent_stop；1/1 subtask；reward 0.0 | passed | 388.4 s | 74 | 420,088 |
| vita | STITCH official | `s2_vst2` / a01 | v9 | user_stop；1/1 subtask；reward 0.0；1 条 actor length 警告 | passed | 4,686.9 s | 470 | 1,283,581 |
| mempa | StateForge | `m1` / a19 | v9 | ledger acc_001=done；2 beats；score=false | passed | 259.5 s | 28 | 270,164 |
| mempa | VoI | `m2b` / a01 | v9 | ledger acc_001=done；score=false | passed | 1,332.9 s | 98 | 1,740,065 |
| mempa | REVOIR | `m3` / a01 | v9 | ledger acc_001=done；score=false | passed | 2,367.8 s | 142 | 2,373,238 |
| mempa | STITCH official | `m4` / a01 | v9 | ledger acc_001=done；score=false | passed | 2,487.0 s | 180 | 345,254 |
| pi | StateForge | `s2_ph` / a02 | q08u9 | native SUCCESS；evaluator 产出 1 task；PROC/COMP 空（task_001 无 objectives） | passed | 231.9 s | 46 | 99,556 |
| pi | VoI | `s2_pv` / a02 | q08u9 | native SUCCESS；evaluator 产出 1 task；PROC/COMP 空 | passed | 290.9 s | 126 | 452,214 |
| pi | REVOIR | `s2_prv` / a01 | q08u9 | native SUCCESS；evaluator 产出 1 task；PROC/COMP 空 | passed | 421.2 s | 153 | 517,012 |
| pi | STITCH official | `s2_pst5` / a01 | v9 | native SUCCESS；evaluator 产出 1 task；PROC/COMP 空 | passed | 1,142.8 s | 160 | 153,585 |

合计：**16/16 格通过**，1,736 次真实上游调用，8,158,292 total tokens（远程 judge 192,732，其余为本机 Qwen），墙钟合计 **15,155 s ≈ 4 h 12.6 min**。逐格 calls/tokens/wall 的机器明细在 `results/accounting/smoke2_detail.json`（含 `wall_sec`、`wall_min`、role 拆分）。

## 3. checks 口径

- LifeSim：`tools/check_lifesim_smoke.py` 用原 eval/metric 重算七项指标，核对 native input hash、event 覆盖、judge 输出可解析、无 HTTP/截断错误。
- Vita：`tools/check_vita_smoke.py` 核对原生 Results schema、选中 subtask coverage、reward breakdown 与平均、原生 judge 是否有成功调用、无评测解析失败。`s2_vst2` 有 1 条 actor `length` 警告，已记录在 `checks.json` 的 `warnings`，不隐藏。
- Pi：新增 `tools/check_pi_smoke.py`。核对 native 任务非 ERROR/TIMEOUT、`scores.json` 与 native evaluator 文件可读、无 RPC/HTTP/截断错误；task_001 原数据没有 checklist objectives，记录 `checklist_not_applicable`，不伪造 COMP 分数。
- MemPA：新增 `tools/check_mempa_smoke.py`。核对唯一 `run_plan.yaml`、ledger 每步 done/completed、transcript 非空、judge 调用 200 且有 usage、worker 无异常。`score=false` 时明确写“不声称 full score”。

## 4. 失败与重试（保留原 attempt）

本轮真实失败均保留在 `results/local-smoke2/**/attempts/aNN`，没有覆盖旧轨迹。主要类别：

- 动作契约：0.8B 输出未提供的 `wait`、空 text、缺 diagnostics.intent；已改为受约束 JSON schema + intent 补齐。失败样例：`s2_pi_stateforge` a01、`s2_lifesim_stateforge` a01、`s2_lifesim_voi` a01。
- Vita 停止：0.8B 给出完整推荐但漏 `###STOP###`，原生以 max_steps 结束并跳过 judge；`s2_vvoi`、`s2_vvoi2`、`s2_vvoi4`、`s2_vvoi5`、`s2_vrv` 等失败。`local-smoke2` 仅为 smoke 打开 `native_stop_guard`（最终实质回复且无问号时补原生 token），`s2_vvoi6`、`s2_vrv3` 通过；完整实验默认关闭。
- 工具协议：Vita 工具参数缺 required 或带未知键（如 `range`、`diagnostics`）曾使原生工具抛 TypeError；已加参数 schema 校验，失败进入一次 repair。MemPA 工具缺 `path/query` 也按此失败。
- MemPA Windows 兼容：`ps`、目录 fsync、`httpx`/`httpx2` Timeout、judge pin、LM Studio 不接受对象 tool_choice、Qwen 要求首条 system/至少一条 user；逐项在 `modify.md` 记录。a01–a18 是这些问题的失败证据；有效配置为 v9 + 上述 shim，a19 通过。
- 截断：Pi/STITCH 的 0.8B 曾把 JSON 写飞；严格重试改为扩大 token 预算并合并 system，而不是再插 system。Pi stitch 的 0.8B 还因 `dataset_description.txt` JSON 非法失败；最终用 v9 通过，墙钟 1,142.8 s。
- 超时/人为停止：`s2_pst4` 35 min 墙钟超时；`s2_vst` 在 78 min 无完整 turn 后由运维停止（status 已按 `status-reconciliation.json` 记为 interrupted，未计通过）。

## 5. 边界

- 这是单 case 接入 smoke，不是科研效果结论；reward=0 的 Vita 格按规则仍算接入通过，因为原生 case 正常结束、coverage 1/1、原生评测/产物可读。
- Pi `researcher_task_001` 原始数据没有 checklist objectives，COMP 无法计算；PROC evaluator 产出空均分。不把空值写成 0，也不声称 PROC/COMP 已达标。
- MemPA 只跑 acc 1-1、`nanobot_file_memory`、`score=false`；没有 probe/演化/全时间线评分。
- Vita 单 subtask 只由 adapter 选样，原数据、原模拟、原 evaluator 未改；selection hash 在 `selection.json` 和 checks 中。
- 本机 Windows 路径长度、显存和模型能力限制导致大量重试；有效配置与失败配置均已记录，未把云端结果当本机通过。
