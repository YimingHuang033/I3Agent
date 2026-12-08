# I3Agent

I3Agent 在四个原生个人助手 benchmark 上接入通用决策策略。Controller 只替换助手决策；原用户模拟、工具、终止和评测保留。

**当前暂停新运行，Mac 禁止实验。当前 smoke 仅四 baseline × 四 benchmark，每格一个真实 case；不跑 ours，不要求最小科研实验成立。**

## 文档入口

- [AGENT.md](AGENT.md)：编码与运维必须遵守的简明约定。
- [design.md](design.md)：第一部分 IDEA（纯概念/数学/模型限定），第二部分工程规约。
- [modify.md](modify.md)：相对原 benchmark 的 hook、选样、兼容修改和待验事项。
- [AGENT/smoke-test2.md](AGENT/smoke-test2.md)：当前单 case smoke 任务。
- [AGENT/smoke2_matrix.json](AGENT/smoke2_matrix.json)：唯一的 16 格必跑清单。
- [AGENT/min_stat.md](AGENT/min_stat.md)：历史 token 报告；新范围尚未实测。

## 工程结构

```text
I3Agent/
├── AGENT.md / AGENTS.md         简明规则与自动发现入口
├── design.md / modify.md        设计、详细规约、基准差异
├── methods/                     策略、Controller、RPC、模型网关
├── adapters/                    四基准原生 worker/hook
├── tools/                       Python 命令、验收、统计和监控实现
├── scripts/                     .sh 启动与编排；windows/ 为 PowerShell
├── config/                      模型、方法、基准、case、实验设置
├── AGENT/                       当前任务、矩阵、统计/结果简报
├── logs/                        进程输出、调用审计、调度、监控、运维记录
├── results/                     配置快照、native、traces、state、评分/验收
├── tests/                       工程测试
├── Pi-Bench/                    本地原基准副本
├── VitaBench-2.0/                本地原基准副本
├── MemPABench/                  本地原基准副本
├── LifeSim/                     本地原基准副本
├── vendor/                      STITCH/embedding 等本地依赖
└── .venvs/                      各自独立的运行环境
```

原 benchmark、环境、模型、凭据及运行产物默认不进 Git。少量已有历史审阅/统计参考快照已跟踪，位置为 logs/audits 和 results/accounting；不是自动提交实时日志。

## 后续运维入口（当前不要执行）

```bash
# Linux/WSL：先准备独立环境与 ignored 本机配置
export I3AGENT_PYTHON=/path/to/controller/bin/python
bash scripts/check_env.sh
bash scripts/run_one.sh --experiment smoke2 --benchmark vita --method voi --model local-wsl
bash scripts/smoke/run_smoke2.sh --model local-wsl
# 默认 plan-only；执行须在恢复授权后显式加 --execute
bash scripts/check_smoke.sh vita --attempt /path/to/attempt
bash scripts/collect.sh --experiment smoke2
bash scripts/report.sh --experiment smoke2
bash scripts/token_stats.sh
```

Windows 启动器位于 scripts/windows/；仅 LifeSim/Vita 支持现有 Windows 调度路径。Pi/MemPA 使用 WSL/Linux，不能将 Windows venv 当作 Linux 环境。具体依赖、默认路径覆盖、模型角色、旧结果兼容和暂停边界见 design.md 第二部分。

当前 Git 分支 slai-pc/smoke；SLAI-PC 唯一运行项目为用户目录 Projects/I3Agent。旧 clone 在 Projects/backup；Git pull 只同步代码，不启动作业。

目录组织参考 rad_gym_final 的 shell/功能实现分离；未复制其训练、模型或评测配置。
