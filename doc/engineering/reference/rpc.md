# RPC 与状态字段

[TECH](../../TECH.md) · [协议实现](../../../methods/rpc.py) · [控制器](../../../methods/base.py)

## 传输

每行一个 JSON 对象，version 为整数 1。id 是同一客户端的递增整数。请求带 method、params，响应回显同一 id，带 result 和 error。下例只展示一次调用，不含真实实验数据。

```json
{"version":1,"id":7,"method":"act","params":{"observation":{"native_ids":{"user_id":"u","case_id":"c"},"context":{"benchmark":"lifesim"},"history":[{"id":"e1","role":"user","content":"再订一次"}],"capabilities":["ask","respond"],"tools":[]}}}
```

|方法|主要输入|返回与副作用|
|---|---|---|
|initialize|session_id、context、capabilities、tools、theta|session_id、theta_hash，重置问题计数|
|act|observation|action、theta_hash，最多一次控制器级修复|
|finish|public_trace、case_id、calibration、scope|metadata、theta、theta_hash、theta_updated|
|checkpoint|空对象|snapshot、theta、theta_hash|
|restore|snapshot|恢复方法现场并返回 theta_hash|
|discard|空对象|调用方法 discard，返回 discarded|
|freeze|空对象|返回冻结的 theta_hash|

RpcClient 的锁只包围序号分配，调用为同步读写。不要假定同一管道能多路并发匹配响应。协议错误、流关闭和响应 id 不一致都会抛出 RpcError。timeout 字段不等于每次 readline 自带超时，外层由 run_one 等待进程并执行墙钟限制。

## 观察与动作

- history 的 id 必须稳定，role 区分 system、user、assistant、tool。引用指向真实事件。context 只包含本次可公开的场景。native_ids 用于定位用户、case 和轮次。control 不进入 public_view。
- ask 和 respond 要求非空 text。tool 要求已声明的 name 与对象类型 arguments。wait 只有显式提供才合法，四个当前适配器均未开放。LifeSim 要求 diagnostics.intent。
- 部分版 checkpoint 单独保存 strategies。state 中 prior、rows 用于恢复原始消息，representation 为派生表示，last_decision 含预测分支，不能并回 history。
- 最新策略选择以实际生效记录为准。manifest.strategies 是启动值。策略切换检查 strategy_change，规划事件检查 scores、sources、choice、read_count。每个来源 ID 必须能映射回对应用户和会话。

### 分段策略切换

仅开放给非 main、未 freeze 的 ours_partial。两个 act 之间传入增量策略，disabled 为完整关闭列表。未提供的字段保留原值。错误组合必须在修改状态前被拒绝。恢复 checkpoint 后以其中的策略和关闭列表为准。切换不会重置提问预算。

```json
{"version":1,"id":7,"method":"configure","params":{"retrieval":"recent","revision":"flat","decision":"value","disabled":["A2","B6"]}}
```

关闭单项不代表能在替换整个阶段后强制执行其他内部步骤。例如 decision 为 revoir 时，C 段由 REVOIR 接管。正式比较中跨组合使用不同 run_id。
