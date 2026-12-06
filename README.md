# I3Agent

面向 **Pi-Bench**、**VitaBench 2.0**、**MemPABench**、**LifeSim** 四个个人助手基准的统一决策策略框架与自动化评测工程。详细架构、接口契约、实验矩阵与分层数据集见 [design.md](./design.md)，自动化运维与监控手册见 [agent_ops/OPS_PLAN.md](./agent_ops/OPS_PLAN.md)。

> **当前状态**：工程框架、配置 Schema、方法/适配器契约与运维计划已编写就绪（`GEMINI` worktree）；尚未在本地安装四库运行依赖或执行真实模型评测。

---

## 1. 目录结构

```text
.
├── design.md                   系统设计文档（Notion 方案 + 四基准工程规约）
├── README.md                   依赖、配置与运行说明（本文件）
├── agent_ops/                  Agent 自动运行监控计划、配置、状态与运维日志
├── config/
│   ├── upstream.lock.json      四仓 commit、数据/bundle 哈希与镜像锁
│   ├── models/default.yaml     actor / user / judge / retrieval 模型端点配置
│   └── experiments/            protocol.yaml、smoke.yaml、subset.yaml、main.yaml
├── methods/                    核心契约、JSONL RPC、4 baseline、ours(v1=p3)、RSI 更新器
├── adapters/                   Pi / Vita / MemPA / LifeSim 适配器与公开观测过滤
├── scripts/                    check_env / run_one / run_matrix / collect / report
└── tests/                      契约单测（动作校验、隐藏字段隔离、RSI 冻结、RPC）
```

---

## 2. 环境与依赖准备

本工程采用 **Controller 进程 + 四库独立 Worker 环境** 隔离依赖，避免版本冲突：

### 2.1 核心控制器环境（Controller）

- **Python**：`>= 3.11`
- **基础依赖**：`pyyaml`、`pytest`（标准库已覆盖 `json`、`hashlib`、`urllib`、`subprocess`、`selectors`）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pyyaml pytest
```

### 2.2 准备四个原生基准仓库

从只读核验快照 `../../resource/benchmarks/` 复制（保留 `.git` 以便回滚，不修改只读快照）：

```bash
for repo in Pi-Bench VitaBench-2.0 MemPABench LifeSim; do
  cp -a "../../resource/benchmarks/${repo}" "./${repo}"
done
```

### 2.3 四库各自独立运行环境

| 基准 | Python / 工具链 | 额外依赖与注意点 |
| --- | --- | --- |
| **Pi-Bench** | Python `>= 3.11` + Docker | 拉取并锁定 `zzzhr97/pi-bench:latest` digest；AppWorld `data-0.2.0.bundle` 已在快照中解包 |
| **VitaBench 2.0** | Python `>= 3.10` | 在 `VitaBench-2.0/src/vita/` 从 `models.yaml.example` 生成 `models.yaml` |
| **MemPABench** | `uv` + Python `3.12` + `mcp 1.x` | 默认使用 `nanobot_file_memory`（无需 Docker）；如启用 mem0/memos 需另起 Qdrant/MemOS 容器 |
| **LifeSim** | Python `3.10` + `torch` / `chromadb` | 下载本地 embedding 模型 `Qwen3-Embedding-0.6B` 并配置路径 |
| **STITCH（可选）** | 独立 venv (`vendor/stitch`) | 锁定提交 `1115129590410e90cb7fe84c57098f9d404c56a9`；缺失时 `stitch_official` 自动标 `blocked` |

### 2.4 模型与凭据配置

**禁止在仓库内写入明文 API Key**。在运行终端加载环境变量（与 `config/models/default.yaml` 对应）：

```bash
export ACTOR_BASE_URL="http://127.0.0.1:8012/v1"
export ACTOR_MODEL="Qwen3-8B"
export ACTOR_API_KEY="EMPTY"

export USER_BASE_URL="https://api.example.com/v1"
export USER_MODEL="deepseek-chat"
export USER_API_KEY="<your-key>"

export JUDGE_BASE_URL="https://api.example.com/v1"
export JUDGE_MODEL="deepseek-chat"
export JUDGE_API_KEY="<your-key>"

export LIFESIM_EMBEDDING_PATH="/path/to/Qwen3-Embedding-0.6B"
```

---

## 3. 运行方式

> **注意**：在未完成环境就绪检查前，严禁启动批量付费实验。

### 3.1 契约单测与环境预检（不调用模型）

```bash
# 1. 运行核心契约测试（动作校验、隐藏字段隔离、RSI 哈希冻结、RPC）
python3 -m pytest tests/test_contracts.py -v

# 2. 检查四库仓库、凭据环境变量、Docker/Embedding/STITCH 就绪状态
python3 scripts/check_env.py --lock config/upstream.lock.json --models config/models/default.yaml
```

### 3.2 单项运行与矩阵调度

```bash
# 1. 运行单个组合（支持 --dry-run 仅校验配置与输出解析后的原生命令）
python3 scripts/run_one.py \
  --experiment smoke \
  --benchmark pi \
  --method ours \
  --model-config config/models/default.yaml \
  --dry-run

# 2. 按层展开矩阵（smoke / subset / main）
python3 scripts/run_matrix.py \
  --experiment config/experiments/smoke.yaml \
  --model-config config/models/default.yaml \
  --dry-run
```

### 3.3 产物归档与汇总报告

```bash
# 1. 归档并校验 checks.json / summary.json（自动去重，不重复计分）
python3 scripts/collect.py --results-dir results/smoke

# 2. 生成机器可读 index.json 与 Markdown 主表
python3 scripts/report.py --results-dir results/smoke --output results/smoke/reports
```

---

## 4. 已有原生单测参考

在对应原仓根目录及其独立 venv 中运行：

- **Pi-Bench**：`python -m pytest tests/test_runner_channel.py tests/test_nanobot_memory.py tests/test_docker_launcher.py`
- **VitaBench 2.0**：`python -m pytest tests/test_personalization_instruction.py tests/test_memory_read_query.py tests/test_memory_config.py tests/test_config_interpolation.py`
- **MemPABench**：`python -m pytest tests/test_probe_overlay_effective.py tests/test_run_with_resume.py tests/test_run_exit_code.py`
- **LifeSim**：核对 `single_session` SHA256 后走 `check_env.py` 与 Smoke 端到端验证。
