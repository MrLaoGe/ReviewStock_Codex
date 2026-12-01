---
name: strategy-report-workflow
description: 用于生成和维护小蟹 3.0 盘前决策、盘中验证、盘后复盘三段式策略报告，并让同一交易日的预测命题贯穿验证和结算。
---

# 三段式策略报告

## 中文功能摘要

- 以“盘前提出假设、盘中验证修正、盘后结算学习”为统一业务链生成结构化策略报告。

## 工作流

- 盘前生成 3-7 条带触发、验证、失效、权重和置信度的预测命题。
- 盘中在 10:00、11:30、14:00 生成快照，只更新盘前命题的状态和证据。
- 盘后先生成收盘初版，晚间补齐数据后生成终版并计算加权准确率。
- JSON 是页面和任务中心的正式数据源，Markdown 用于阅读和归档。
- 事实采集、状态判断和评分使用确定性规则；LLM 只允许整理表达，失败时保留规则结果。

## 规则

- 只读取和写入 3.0 边界内资源。
- 不直接请求新增外部站点，数据统一来自 3.0 数据适配层、本地快照、新闻雷达和股票池。
- 不输出自动交易、无条件买卖命令、真实仓位比例或收益承诺。
- 数据缺失时保留报告并标记数据质量，不用 LLM 补造事实。
- 同一日期、阶段和快照重复执行时幂等覆盖，不删除其他快照。

## 输入

- 交易日、报告阶段、快照时间、市场监控、新闻雷达、情绪、热力图和股票池。

## 输出

- `data/workspace/outputs/strategy_reports/YYYY-MM-DD/` 下的规范 JSON 和 Markdown。

## 脚本

- `scripts/generate_strategy_report.py`

## 参考资料

- `references/report-contract.md`

## 适用场景

- 适用于三段式策略报告生成、任务中心联动、历史报告兼容索引和盘前命题复盘。

## 资产治理字段

- id: strategy-report-workflow
- name: strategy-report-workflow
- title: 三段式策略报告
- summary: 以“盘前提出假设、盘中验证修正、盘后结算学习”为统一业务链生成结构化策略报告。
- purpose: 用于生成和维护小蟹 3.0 盘前决策、盘中验证、盘后复盘三段式策略报告，并让同一交易日的预测命题贯穿验证和结算。
- category: 未分类
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: strategy-report-workflow/scripts/generate_strategy_report.py
- documents: strategy-report-workflow/references/report-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 未分类, needs-review
- maintainerNotes: needs-review

## 依赖

- needs-review: 由 skill-asset-registry 统一登记脚本、文档和上游 Skill 关系。
