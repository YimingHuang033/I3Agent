# smoke-test2：四 baseline × 四 benchmark，单 case 接入

**当前暂停运行，只允许代码/文档整理及 Git 同步；Mac 禁止实验。后续运维恢复后可自行 debug 接入并用新 run 复跑，记录原因与有效配置。** 规则见根 [AGENT.md](../AGENT.md)，实现与依赖见 [TECH.md](TECH.md)。

## 1. 范围

唯一必跑清单：[smoke2_matrix.json](smoke2_matrix.json)，共 16 格：StateForge、VoI、REVOIR、STITCH official 各在四个 benchmark 跑一个真实 case。ours 不在本轮；native 只作必要的故障诊断。

- Pi：researcher_task_001，无前置依赖；原 max_turns=30、tool_iterations=20、工具和 PROC/COMP。
- Vita：U010122 中的 **sub_U010122_1**；rewrite、trajectory、max_steps=50。adapter 仅选择这个原 case，保留原字段、case 内历史、原模拟与评测；不跑整用户十子任务。
- LifeSim：event_childcare_154910448 的第 1 event，原 2 rounds、profile memory 和七类评测。
- MemPA：user_a 的 acc_001，acc-range=1-1，nanobot_file_memory、score=false。原单会话/IX_* 与产物；不要求 probe、演化或全时间线评分。

配置在 config/experiments/smoke2。不要把科研效果、跨事件持久化、probe 回滚、RSI 或旧完整 24 格 E0 混入本轮。

## 2. 通过与证据

每格须有真实 baseline 决策、原生 case 正常结束、可读产物与轨迹、适用的原生评测结果。reward=0 不等于接入失败；异常、超时、工具协议错误或评测解析失败不能算通过。导入/单元测试/仅 HTTP 200 不算实际 case。

Vita 记录 selection.json 和原数据/单 case hash，核对一个子任务 coverage 与原生 reward；无此设置的完整实验仍按完整用户执行。MemPA 本轮不声称 full score 已过。Pi/MemPA 统一验收仍待运维补齐，不能手写 passed。

新结果在 results/<experiment>/...，进程/模型/验收输出在对应 logs/<experiment>/...；manifest 指向日志目录。旧结果不迁移，读取器兼容旧布局。路径与字段见 [产物索引](engineering/reference/layout.md)。

## 3. 现有证据与耗时

历史只读审阅：[快照](../logs/audits/slai-results-20261208.jsonl)。LifeSim 四 baseline 已有两事件通过记录；Vita StateForge/VoI 有完整十子任务通过记录。它们是旧版本/旧范围证据，不能宣称新单 case 配置已实测。

Vita VoI 4.66 小时是整用户十子任务，386 次上游调用、约 632.6 万 tokens；不代表一个 case 的耗时。缩为一个 case 后需重新实测，不能简单承诺十分之一耗时。当前单 case 代码未运行。

四小时是 SLAI-PC 全 16 格的阶段目标；到点报告已通过/未完成格，不删 baseline、不关闭规划机制凑通过。四卡只作后续辅助/分流候选；不能拿云端成功冒充本机通过。当前不登录四卡、不提交作业。

## 4. 运维后续准备与入口（现在不要执行）

- Qwen3.5-9B/context 65536，Judge 为现有 DeepSeek economy；思考模式/后端分组记录。LM Studio 历史 parallel=4 曾压缩单请求上下文，后来改为单 slot；未确认实际每请求上下文前串行。
- WSL2 Ubuntu 已安装，但 Linux venv、Docker/AppWorld、POSIX 依赖、gateway 与 Windows 模型网络仍须实际确认。保持 benchmark 位于工程根；Windows 与 Linux 环境分开。
- 本机 endpoint/worker 路径用 ignored 模型及实验配置覆盖。若使用 local-smoke2，保留本轮单 case 配置，报告按该变体定位结果；不改原 benchmark 数据/评分。凭据只经受保护环境变量，DPAPI 不直接交 Linux 解密。
- 先修复 owned worker 超时进程树清理问题；不杀 LM Studio、不重启 Windows、不整体恢复旧计划任务。Windows 启动器已移至 scripts/windows，旧任务路径需后续重建。

```bash
# WSL/Linux；按实际 controller 环境和本机配置替换。当前不要执行。
export I3AGENT_PYTHON=/path/to/controller/bin/python
bash scripts/run_one.sh --experiment local-smoke2 --benchmark vita --method voi \
  --model local-wsl --run-id smoke2_vita_voi_YYYYMMDD --execute
# 对全部 16 格逐项运行；完整矩阵入口为 scripts/smoke/run_smoke2.sh
```

Windows LifeSim/Vita 的显式单项入口是 scripts/windows/start_smoke.ps1；它不启动 WSL Pi/MemPA。Python 实现和 checker 在 tools，正常运维优先走 scripts 的 shell 入口。

## 5. 交付

- doc/smoke2_result.md：16 格本机 commit、case、模式、run/attempt、原生结果、checks、墙钟和未完成原因；区分旧证据复用与新版实跑。
- 更新 doc/min_stat.md：分当前 smoke、科研 subset 和全部实验，给实测来源/命令/退出码及低中高预算；本地 Qwen 与远程 Judge 分列，失败重试单列，缺失写 unknown，不把 reasoning/cache 重复累加。
- 机器明细写 results/accounting；诊断和运维记录写 logs。旧统计快照不等于新版单 case 预算；历史混模式/推断数字不一致/E7 缺配置等问题要说明，不以零值补空缺。
- 基准相对修改写doc/modify.md。当前只做静态修改和同步，尚未运行任何新检查、测试、实验或模型调用。
