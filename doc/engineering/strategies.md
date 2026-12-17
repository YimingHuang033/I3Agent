# 策略选择与复现

[架构图](https://www.figma.com/design/eCQSGyFw69qH9iF2wTc5HK/I3Agent?node-id=9-3) · [单次 run](../TECH.md) · [Notion 方法](https://www.notion.so/3ff200d7109280699628d1cf59d08625)

## 如何只改一项

`ours` 仍对应旧版 p3。新方法共用 [FullMethod.act](../../methods/i3/__init__.py)。完整版锁定下表第二列。部分版默认只将 decision 改为 scope，可在 [YAML](../../config/methods/ours_partial.yaml) 中修改，或用单次 CLI 覆盖任意子集。正式比较时一次 run 内保持固定，切换组合时换 run_id，避免混用日志与 checkpoint。

|环节|完整版|部分版还可选|
|---|---|---|
|retrieval|targeted 按缺失参数检索原句及相邻回应|stitch 使用适配版稠密检索，recent 最近一批，all 首次读档取全部，none 禁止读档|
|revision|scoped 保留竞争解释、证据范围和修订关系|stateforge 使用单一状态折叠并传入允许保留的上一表示，flat 单轮单一状态，none 跳过状态抽取|
|decision|value 比较一步净收益|scope 优先查档再问，ask_first 优先提问，direct 有可行动作即执行，voi 和 revoir 复用基线决策器|

以下为运维恢复后的规划示例，缺省不启动 worker。已有实验清单不会自动增加新方法。

```bash
bash scripts/run_one.sh --experiment main --benchmark pi --method ours_full --run-id full01
bash scripts/run_one.sh --experiment main --benchmark pi --method ours_partial --run-id scope01
bash scripts/run_one.sh --experiment main --benchmark pi --method ours_partial --run-id recent01 \
  --strategies '{"retrieval":"recent","decision":"value"}'
```

第三行与第一行只差取证方式。CLI 传给控制器，不能用 worker 的 --settings-json 替代。查看 manifest.strategies 与 planning 的 choice、scores、sources 和 read_count。旧 ours.yaml 的 ablate 字段只属于 p3。

三段共有 5 × 4 × 6 种配置。选用基线决策器会替代 C 段。stitch 需要本地 embedding 权重，与完整基线 stitch_official 分开。部分版可传 `--disable A2 B6 C3` 关闭对应机制。机制编号见 [验收表](i3-contract.md)。调试可用 `rpc.configure(revision="flat", disabled=["B6"])`，disabled 是完整关闭列表，传空列表恢复。main 和冻结后拒绝热切换。

交互调试时可以在相邻两次 act 之间调用 `controller.method.configure(revision="flat", decision="value")`。仅部分版提供该接口。未指定的环节、公开档案和提问计数保留，派生表示会重建。checkpoint 恢复当时的组合，journal 记录 strategy_change。manifest 仅代表启动配置。

## 一次决策

1. [partition](../../methods/i3/archive.py) 以 benchmark、user_id 隔离用户，case_id 区分事件。首次观察以最后一条 user 消息为当前请求起点，后续保留追加的澄清和工具结果。system 约束、公开场景、工具始终可见。切换 case 时用前缀区分重复消息 ID。只重用原始公开消息，不重用上轮预测。无用户 ID 时不跨 case 带入旧记录。
2. [fold](../../methods/policy.py) 抽取有出处的解释。模型判断说话人、接受范围、触发条件、时效及是否受限。[revise](../../methods/i3/revision.py) 校验来源角色，区分永久替代 retired 与临时遮盖 shadowed，再递归停用失去前提的项。旧订单的一次性指令不参与新订单。原句保留供重建。
3. 将每个解释投影到具体动作，工具按名字和参数合并，文本按去首尾空白后的内容合并。校准集合大小决定是否需要继续查证。问法用动作熵减除以总成本排序，选中后使用该问法的后验价值。没有可用信息源时不得臆造必填参数。作用域策略优先读档，价值策略比较一步净收益。只有真实返回才更新状态。
4. 每次内部查档默认最多取 4 条，单 turn 最多查 2 次，重新提取证据与决策。all 不限每批条数。对用户提问会结束本轮，每次 initialize 默认最多 2 问。只有通过动作校验才写状态和扣提问预算。工具执行与用户回应由环境推进。

## 验证边界

- [单元测试](../../tests/unit/test_i3.py) 检查费用、分支、预算与配置。[回归测试](../../tests/regressive/test_i3_history.py) 对比“只这次送家”和“以后送家”，并检查用户隔离与撤回传播。[离线端到端](../../tests/e2e/test_i3_rpc.py) 用脚本模型经 JSONL 走 initialize、act、checkpoint、finish，覆盖四种能力配置和两种方法。
- 模型提供的概率和效用是一步估计。[正式对照](comparison.md) 需要独立留出用户校准。当前尚无正式校准或真实完成率。语义识别依赖模型，代码无法证明引用的原话一定支持结论。
- 档案来自已有 worker 的公开消息。当前实现会遍历候选文本做词项排序，模型只看到选中的原句。read_count 是本轮选中条数，不包含 CPU 扫描量、重复推理 token 或外部检索。未接入额外私有档案，也不代表已完成 Notion 里的整套消融实验。

## 方法边界

- 条件、场景、同意、受限选择等语义由模型提取。程序按事件 ID、来源角色、作用域和触发集合筛选。B6 在本轮可见记录中按选择事件去重，以最近相同方向的连续次数形成支持度，至少三次标为持续趋势。它不会自动取代明确约定。
- A2 用抽取式短句做定位摘要，A1 最多评估三个候选片段。读量与耗时成本系数是配置初值。C3 用每种解释下的预测回答标签分组。给定动作解释后每种问法使用一个预测标签，随后用真实回答更新。
- 无补证路径时只允许说明信息不足。在未校准的纯文本调试中可回到原句摘录，引用必须存在于用户原文，旧记录还需有生效依据。工具调用不能走该补救分支。查看 [合成验证记录](qwen35-synthetic.md)。
