# 代码目录与产物索引

[返回 TECH](../../TECH.md) · 这里保留原工程参考资料。历史实验的机型、模型、资源和执行范围只适用于对应批次，实际任务以当前任务单和有效配置为准。

### II.1 目录职责与代码边界

```text
I3Agent/
├── README.md                 工程导航与后续执行示例
├── AGENT.md                  编码/运维必须遵守的简明规则
├── doc/PRD.md                方法目标、研究模型与行为验收
├── doc/TECH.md               运行路径、工程规约与文件索引
├── doc/modify.md                 相对原 benchmark 的修改、理由、影响和待验项
├── methods/                  通用策略、Controller、RPC、模型网关、产物路径
├── adapters/                 四个原 benchmark 的 worker 与决策 hook
├── tools/                    Python 命令实现、验收、统计和监控
├── scripts/                  面向运维的 .sh 入口；windows/ 仅 PowerShell 兼容
├── config/                   模型、方法、benchmark、选样和实验配置
├── doc/                    当前 smoke 任务、16 格清单、统计报告
├── logs/                     进程/模型/诊断/调度/运维日志
├── results/                  配置快照、原生输出、真实轨迹、状态、评分和验收
├── tests/                    工程契约测试，不与 smoke 混称
├── Pi-Bench/                 原 benchmark 本地工作副本
├── VitaBench-2.0/             原 benchmark 本地工作副本
├── MemPABench/                原 benchmark 本地工作副本
├── LifeSim/                   原 benchmark 本地工作副本
├── vendor/                   锁定的 STITCH、embedding 等本地依赖
└── .venvs/                   独立的运行环境
```

四个原 benchmark 始终位于 I3Agent 根下；Mac 外层 `resource/benchmarks` 是原始资源来源，不是另一个运行工程。SLAI-PC 唯一项目是 `Projects/I3Agent`，旧 clone 位于 `Projects/backup`。不覆盖其他机器上的旧同名研究项目。

`methods/` 不直接导入四库；各 worker 在独立环境执行，通过公开 Observation/合法 Action 的 JSONL RPC 与 Controller 通信。隐藏目标、rubric、模拟器内部状态、未来任务与 Judge 标签不能进入 actor 的公开输入或策略状态。

### II.6 logs 与 results 严格分离

两边使用同一 experiment/benchmark/method/model/run/attempt 键关联：

```text
logs/<experiment>/<benchmark>/<method>/<model>/<run>/attempts/aNN/
├── worker.log                 stdout/stderr、阶段和异常
├── controller.jsonl           内部决策与规划事件
├── transport.jsonl            模型传输审计
├── gateway.jsonl              调用 usage、耗时、角色与错误
└── checks.log                 验收器 stdout/stderr

results/<experiment>/<benchmark>/<method>/<model>/<run>/
├── manifest.json              配置摘要、cases、上游锁定、日志路径
├── summary.json               收集后生成的 attempt 汇总
└── attempts/aNN/
    ├── worker_config.json     最终执行配置
    ├── command.json           worker argv/cwd
    ├── selection.json         原 case 的选样与 hash（适用时）
    ├── native/                原 benchmark 结果及其评分输入
    ├── traces/                实际公开对话、执行动作、工具返回
    ├── state/                 策略状态、theta、branch/checkpoint 证据
    ├── scores.json            适用的原生评分
    ├── checks.json            验收结论、断言、证据、失败原因
    ├── worker_result.json     worker 返回
    └── status.json            原子阶段状态
```

logs/dispatch 存 shell/Windows 调度输出；logs/operations.md 存简短运维记录；logs/audits 保存明确标为历史的审阅快照。原 benchmark 自己名为 logs 的文件若是评测输入/真实会话产物，归 results/native，保留原内部层级和解析逻辑。

历史 attempt 不搬、不改。`methods/artifacts.py` 优先读取旧 attempt/logs、旧 gateway.jsonl；新运行写根 logs，checker/monitor/accounting 同时理解新旧布局。同步代码不表示旧结果已由新版本回归。
