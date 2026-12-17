# 主实验的完整对照

## 分母如何确定

主实验只按 [comparison.yaml](../../config/experiments/main/comparison.yaml) 和 [cases](../../config/cases/) 的 main 样本生成。一个模型配置、一个种子下，默认面板如下。一个执行格可能包含多个连续任务。

|原生环境|每种方法的独立组|11 种方法合计|保持不变的内容|
|---|---:|---:|---|
|Pi|5|55|按角色读取 pi_main_*.yaml，保留任务顺序和依赖|
|Vita|55|605|按用户拆开运行，保留其全部子任务，禁止只选 smoke 子任务|
|MemPA|3|33|user_a、user_c、user_d 各自的 1–108 时间线，保留空位及探测约定|
|LifeSim|24|264|每条序列单独运行，用户与 sequence_id 同步，按配置取 10 个事件|
|共计|87|957|单个模型配置，seed 42|

八个对照入口分别为环境原生 native、直接交互 direct、官方管线 stitch_official、适配版 stitch、stateforge、voi、revoir 和 stateforge_revoir。最后一项先调用 StateForge 使用的 fold，再让 REVOIR 基于所得状态更新信念和动作。旧 ours 单列为 p3。ours_full 和 ours_partial 的默认组合是本轮两种新方法。两种 STITCH 独立报告，依赖缺失不互相替代。除标明官方或原生者外，其他实现按本项目适配口径解释。

主实验覆盖仓库选样，不能据此推断覆盖上游每条数据、每种基座、全部消融组合或多随机种子。历史 smoke2 仅作连通检查，Qwen4 v1 的两张排期仍是原有预算下的基线子集。新主实验不复用两者的成功格。

## 冻结校准

[calibrate_i3.py](../../tools/calibrate_i3.py) 读取独立标注的 JSONL。每行包含 split（固定 calibration）、benchmark、model（运行时的配置名）、method、user_id、correct_mass。correct_mass 是本次正确动作在规划日志 distribution.masses 的概率，未生成正确动作记 0。用与评测相同的模型、提示、策略和动作规范离线标注，禁止从正式评分回填。记录原始标注、配置版本和文件摘要。相同用户多步取最低正确质量，按用户计算非一致性分位数。alpha 为 0.1 时每组至少需要 9 名独立用户。数据不足时禁止复制记录凑数或用伪数据报告真实覆盖率。

输出按 benchmark/model/method 组织。主实验逐用户检查交叉污染。模版、模型或消融策略变化时重新拟合，禁止复用其他版本阈值。只有对应分布下的独立校准才有统计意义。没有留出数据可做未校准的开发排查，不能声称主实验合格。

## 运行与验收

以下是恢复实验授权、核实资源与预算后的命令。规划不传执行开关。完整调度需显式追加 `--execute --calibration <冻结文件>`。正式运行和规划使用不同的前缀，以免混淆证据。

```bash
python3 tools/calibrate_i3.py heldout.jsonl profiles.json
bash scripts/run_matrix.sh --experiment main --model local-wsl --run-prefix plan01
python3 tools/comparison.py results/main/matrix-plan01.json
```

未执行的计划会返回不完整和非零退出码。配置覆盖可用 [验收用例](../../tests/e2e/test_main_comparison.py) 核对。真实验收时传本次独立运行的 matrix 文件。工具重建分母，逐格核对方法、模型、种子、选样、预算、上游锁、原生设置和各角色配置的摘要，检查本次 attempt 的状态、checks 与 scores。缺失、重复、失败、跨配置混用及未校准均不能宣称齐全。各库保留原生评分单位。完整性检查不计算跨库平均分，也不证明某方法更优。

## 原生检查

- Pi 核对原生任务数、终止状态、执行轨迹和评分覆盖。adapter 另核对 checklist 适用集合和 proactiveness 全集。
- Vita 用原生结果模型反序列化，核对用户、全部子任务和奖励分解。主实验拒绝截断或 RPC 异常。
- MemPA 校验 persona、记忆条件、时间线、非空位步骤、会话轨迹和原生指标。只有原生指标与 worker 输出一致时写 scores.json。
- LifeSim 从原始日志恢复评分输入，检查事件数、每个 judge 输出和重算后的指标。

当前 [SLAI-PC 合成场景记录](qwen35-synthetic.md) 只用于排错，不进入正式结果。
