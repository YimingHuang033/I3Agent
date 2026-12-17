# 自动任务单

根 [AGENT.md](../../AGENT.md) 定义扫描、执行与续办规则。每项任务使用单独的 Markdown 文件，放入 doc 下的相应项目子目录。任务 ID 在仓库内唯一，依赖写其他任务的 ID。以下是格式示例，默认关闭。准备好任务后将 auto_execute 改为 true。

```yaml
---
id: review-architecture
auto_execute: false
depends_on: []
environment: local
budget_minutes: 15
---
```

## 目标

逐项核对四张运行图的文件名、动作能力与终止条件。

## 执行与验收

读取 TECH 和对应 adapter，按原生版本锁检查。记录发现的差异、涉及文件和验证范围。不得启动 benchmark。

## 交付

在任务指定的本地报告中列出四库各自的核查结果。已有报告只有在对应代码版本和验收条件均满足时才能复用。
