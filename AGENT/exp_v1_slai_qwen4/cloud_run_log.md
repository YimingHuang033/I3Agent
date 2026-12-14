# Qwen4 四卡窗口 · 云上实测记录（2026-12-09）

## 平台约束（实测）

| 项 | 实测 |
|---|---|
| 4 卡整机 | share-cluster 无空位：4 卡 ACP 作业长期 Pending，4 卡 CCI 实例 0/1 PROGRESSING 20 分钟以上 |
| 配额 | 该成员总共 4 卡；4 卡 CCI 一旦提交就占满配额，其它作业报 `MEMBER_QUOTA_EXCEEDED` |
| ACP 作业寿命 | NORMAL 优先级作业约 35 分钟后被平台挂起（SUSPENDED），无法 `start` 复用（workspace 禁 restart） |
| 优先级 | 无 HIGH/HIGHEST 权限 |
| 命令长度 | `--command` 超过约 350 字符会被截断，作业直接 FAILED；复杂逻辑必须落成仓库脚本 |
| 持久化 | 只有 AFS `/data/260010191` 持久；`/root`、`/opt` 每次作业重置 |
| 网络 | `github.com`、`pypi.org`、`hf-mirror.com`、ModelScope、`ark.cn-beijing.volces.com` 可达；`huggingface.co` DNS 不可达 |
| CCI SSH | `sco eip dnat create` 恒返回 500，无法给 CCI 实例开 22 端口映射，SSH 路线不可用 |

## 已完成的云上准备

- 代码：本地 `git bundle` → filebin → 云端 `git pull`（GitHub 为私有仓，本机 key 无权限）。云端仓库 `/data/260010191/projects/i3agent_qwen4/repo`，分支 `exp_v1_slai_qwen4`。
- 控制器环境：`venv-controller`（Python 3.12.3，PyYAML 6.0.4）。
- 模型：`Qwen/Qwen4-35B-A3B-FP8` 经 ModelScope 下载到 `/data/260010191/resource/models/Qwen4-35B-A3B-FP8-ms`（33 个分片，约 51 GB）。
  HF 直连在集群内 DNS 不通；hf-mirror 下到 18% 后限速卡死。
- 推理引擎：官方 PyPI `vllm 0.35.0` **不支持** Qwen4（registry 只有 `Qwen4Exp*`，且 transformers 不认 `qwen4_moe`）。
  必须用 nightly wheel：`vllm-0.35.0rc1.dev571+g168833ef8`（registry 含 `Qwen4MoeForConditionalGeneration`，transformers 5.26.0 可解析配置）。
  镜像内 `PIP_CONSTRAINT` 把 torch 钉在 2.8，需 `env -u PIP_CONSTRAINT` 绕过；最新 vLLM 依赖 torch 2.14。
- 脚本：`scripts/slai/{bootstrap,trial_local,diag,diag2,diag3,trial_nightly,lane}.sh`。

## 单卡试跑结果（1×H100 80GB，vLLM nightly dev571）

启动参数：`--max-model-len 65536 --max-num-seqs 32 --gpu-memory-utilization 0.90 --trust-remote-code --enable-prefix-caching --tool-call-parser qwen3_coder`

- 模型加载：约 6.5 分钟（权重在 AFS 上）
- KV cache：1,331,089 tokens；65536 上下文时最大并发 20.31×；KV 32.2 GiB
- bench（16 并发，6500 输入 / 400 输出）：

| 指标 | 实测 | 计划假设 |
|---|---:|---:|
| 输出吞吐 | 834.9 tok/s | 400 tok/s |
| 总吞吐 | 13,942 tok/s | 6500 tok/s（仅输入） |
| 请求吞吐 | 2.09 req/s | — |
| Mean TTFT | 2,489 ms | — |
| Mean TPOT | 12.87 ms | — |

→ 单卡实际吞吐约为计划假设的 2 倍，原 12h 装箱有富余，可提高 `WORKERS` 或并发；仍建议按实测重跑 `tools/plan_qwen4_windows.py --prefill/--decode/--efficiency`。

- 工具调用：`--tool-call-parser qwen3_coder` 可用，返回合法 `tool_calls`（`get_weather {"city":"Beijing"}`）。nightly build 中**没有** `qwen4` parser，官方 recipe 的 `--tool-call-parser qwen4` 需要官方 `vllm/vllm-openai:qwen4` 镜像。

## 尚未打通（12h 窗口的前置）

1. **作业寿命**：35 分钟上限 ⇒ 12h 窗口必须由外部监督者按 lane 续投作业；`exp_v1_slai_qwen4.py` 已支持 attempt 续跑与已完成跳过。
2. **Judge 凭据**：`JUDGE_BASE_URL/MODEL/KEY` 需要注入；本机 key 只在 Windows DPAPI 中，云端作业 spec 对 workspace 可见，需决定注入方式。
3. **四库 worker 环境**：Vita/LifeSim/Pi/MemPA 的 Linux 环境尚未在 AFS 构建；Pi 还需 Docker + AppWorld。
4. **开发冻结**：dev 阶段结束后需人工写 `results/exp_v1_slai_qwen4/development.json`（vita/lifesim 胜者 + VITA_B）。
