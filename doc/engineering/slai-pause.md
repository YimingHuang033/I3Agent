# SLAI-PC 暂停与历史运行复盘

2026-12-17 暂停本机 I3Agent 调度。Windows 任务中 31 个由就绪改为禁用，另 19 个原已禁用。Hermes 的 Qwen4 监督任务另行暂停。本机已卸载空闲的 Qwen3.5-9B。保留工作树、模型文件、LM Studio 服务、日志和结果。未取消云端作业。

## 如何读历史数据

| 证据 | 观察 | 解释 |
| --- | --- | --- |
| `results/local-smoke2` 下 57 份 status.json | 19 完成、37 失败、1 中断 | 以 attempt 计数，同一任务可以多次出现 |
| 19 份完成记录与同目录 checks.json 对齐 | 16 通过，四库各 4 次。MemPA 两次和 Pi 一次未通过 | 进程结束后仍需核验。不能据此比较策略分数 |
| 4 份通过的 MemPA 连通检查 | 配置关闭评分，保留 ledger、transcript 和 judge 调用 | 可认定连通，不能计入正式分数 |
| 52 份 gateway.jsonl | 21 次对象型 tool_choice 被拒、3 次 system 消息顺序错误、15 次 fetch failed，另见 18694 超过 16384 的上下文错误 | 计数单位为请求，一次执行可产生多个错误 |
| Qwen4 监督日志 12:13:09 | science 阶段 23/152 已验收，129 待处理，8 条通道均标为停滞，当轮没有提交 | 历史快照。无法单凭此项判定根因或当前云端状态，与 local-smoke2 分开统计 |

## 如何定位一次失败

1. 在同一 run 的同一 attempt 对照 worker.log、status.json 和 worker_result.json。核对 worker_exit_code 及 verification 阶段，保留原生异常。若 worker 成功但 checks 失败，先看 checks.log 和 checks.json，禁止手改通过标记。
2. 网关请求按角色与 call_id 对照。LM Studio 的强制工具选择只允许唯一同名函数，拒绝不存在或重名的选项。流式与普通请求共用转换。模板适配只对启用该配置的角色生效。网络失败和上下文溢出单独归类，未自动重试或裁切轨迹。
3. LifeSim 曾出现空文本、未开放的 wait 和缺少 intent。Vita 出现多余参数，Pi 缺 arguments，MemPA 缺 query 或 path。候选生成收紧单动作约束，最终按当前观察校验。失败后恢复方法快照，只允许一次修复。仍失败须保留失败记录。
4. 汇总先核对检查状态和运行标识，再选编号最新的合格 attempt。无评分 MemPA 连通检查另查原生步骤、轨迹与 judge 计数。main 不允许免评分。

## 恢复边界

- 暂停前启用的任务清单保存在 SLAI-PC 项目下 `logs/dispatch/pause_20261217_121343/enabled.json`。恢复需另行安排，不能批量启用全部 50 项。
- 两端同名分支已分叉。先备份 PC 上独有的提交、工作区修改与未跟踪脚本，再核对调度器和环境配置。不要强制覆盖。
- Qwen4 启动模型前检查选中通道的 worker 解释器。复用时比对已冻结任务和产物，计分任务核对两份分数，无评分积累任务核对原生计划与账本。窗口超时记为中断并换新 attempt。先核实云端状态，避免重复提交。
- 本次依据历史文件与源码修订。新增用例见 [回归检查](../../tests/regressive/test_slai_evidence.py)，暂停期间未执行。没有新增实验成绩。
