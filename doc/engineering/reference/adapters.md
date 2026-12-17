# 原生依赖与兼容约束

[返回 TECH](../../TECH.md) · 这里保留原工程参考资料。历史实验的机型、模型、资源和执行范围只适用于对应批次，实际任务以当前任务单和有效配置为准。

### II.2 四基准的原生流程与接入

- **Pi-Bench**：Python 3.11+、NanoBot、Docker/AppWorld；原入口 `pibench`。Provider 包装保留 TestChannel、AgentLoop、`/new`、workspace 与 AppWorld/文件工具；保留 PROC/COMP。`restrict_to_workspace=true`，记录偏好获得方式与回合。任务依赖沿原 `episode.yaml`，不能按编号重排。
- **VitaBench 2.0**：Python 3.10+；原入口 `vita run --domain personalization`。助手决策 hook 保留工具格式、reset、原用户模拟、`process_interactions` 和原生 evaluator/聚合。真实公开交互与预设 interactions 分开。当前单 case smoke 在 adapter 选原始 subtask 深拷贝，不改原文件与 case 字段，记录 ID/hash；完整实验不启用该选项。
- **MemPABench**：Python 3.12、uv、POSIX；原 `run`/`score` 与 RecordingPA/AgentLoop、IX_*、world tools 保留。完整实验主线 commit，probe checkpoint→read_only/skip_consolidation→restore/discard，probe 并发 1。单会话 smoke 不要求 probe；不能把缺少 probe 的运行说成机制验收。
- **LifeSim**：原项目 Python 3.10 起；I3Agent 共享契约使用 typing.NotRequired，因此接入 worker 需 Python 3.11+，原依赖兼容另验、原 ConversationSimulator/UserAgent 与 eval→metric；AssistantBridge 返回 intent/reply，过滤隐藏 intent/sub_intents。profile memory 开启，key-info memory 关闭；原 2 rounds。原生 sim_log 是 evaluator 输入，放 results/native，不和 worker stdout 混淆。

固定原 upstream commits 与数据版本，见 `config/upstream.lock.json`；TO_FILL 明确为待核验。记录镜像 digest、post-unpack hash、embedding hash。STITCH official 使用锁定官方代码与 embedding，缺失即 blocked；不能静默换成 `stitch.py` 的 adapted 版本。

### II.9 变更与文档维护

基准 hook、选样、模型参数兼容与输出格式变化追加 doc/modify.md，说明原因、影响、是否改变原始语义、验证证据或尚未验证状态。复杂逻辑注释解释约束与原因，不复制函数逐行行为。

README 负责依赖、安装、全部实验入口与实现状态；PRD 定义方法和行为验收，TECH 规定工程实现；AGENT.md 是短规则入口；doc 集中设计与任务记录，不建立重复 handbook/schema/runbook。旧文档从 Git 历史追溯，不在活跃目录反复留副本。

参考来源：既有 Notion 研究记录与原工程规约，以及本地参考项目 rad_gym_final 的 shell 启动/功能模块分离。参考其组织方式，不复制其训练、模型和评测参数。原项目来源与具体接入版本见 modify.md、config/upstream.lock.json。
