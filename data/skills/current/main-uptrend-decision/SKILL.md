---
name: main-uptrend-decision
description: 用于小蟹决策的一体化 A 股主升判断任务：市场阶段识别、主线/题材识别、主线股票筛选、定制化入场/风险/目标计划，以及行情后段的逃顶或风险预警。
---

# 主升决策系统

## 中文功能摘要

- 编排市场阶段、主线识别、主线股票筛选、交易计划和逃顶风险，输出一体化主升决策报告。

## 工作流

- 按任务读取最小必要参考资料。
- 保持用户可见输出为中文。
- 只在当前 3.0 边界内读写正式资源。
- 保留专有名词、脚本名、字段名、API 名和指标缩写。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。


## 输入

- 目标日期、每日复盘、盘前计划、知兔市场池、本地市场池缓存和交易模型参考。

## 输出

- 决策系统 Markdown 报告和 JSON 结构化结果。

## 脚本

- `scripts/decision_system/__init__.py`
- `scripts/decision_system/financial_filters.py`
- `scripts/decision_system/inputs.py`
- `scripts/decision_system/mainlines.py`
- `scripts/decision_system/market.py`
- `scripts/decision_system/market_data.py`
- `scripts/decision_system/paths.py`
- `scripts/decision_system/pipeline.py`
- `scripts/decision_system/plans.py`
- `scripts/decision_system/renderer.py`
- `scripts/decision_system/stocks.py`
- `scripts/decision_system/text_tools.py`
- `scripts/decision_system/top_risk.py`
- `scripts/generate_decision_report.py`

## 参考资料

- `references/mainline-contract.md`
- `references/market-cycle-contract.md`
- `references/stock-selection-contract.md`
- `references/top-risk-contract.md`
- `references/trade-plan-contract.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于判断市场是否进入主升、选择主线候选、生成条件计划和风险预警；市场不满足时必须允许空候选。

## 资产治理字段

- id: main-uptrend-decision
- name: main-uptrend-decision
- title: 主升决策系统
- summary: 编排市场阶段、主线识别、主线股票筛选、交易计划和逃顶风险，输出一体化主升决策报告。
- purpose: 用于小蟹决策的一体化 A 股主升判断任务：市场阶段识别、主线/题材识别、主线股票筛选、定制化入场/风险/目标计划，以及行情后段的逃顶或风险预警。
- category: 主升/交易模型
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: main-uptrend-decision/scripts/decision_system/__init__.py; main-uptrend-decision/scripts/decision_system/financial_filters.py; main-uptrend-decision/scripts/decision_system/inputs.py; main-uptrend-decision/scripts/decision_system/mainlines.py; main-uptrend-decision/scripts/decision_system/market.py; main-uptrend-decision/scripts/decision_system/market_data.py; main-uptrend-decision/scripts/decision_system/paths.py; main-uptrend-decision/scripts/decision_system/pipeline.py; main-uptrend-decision/scripts/decision_system/plans.py; main-uptrend-decision/scripts/decision_system/renderer.py; main-uptrend-decision/scripts/decision_system/stocks.py; main-uptrend-decision/scripts/decision_system/text_tools.py; main-uptrend-decision/scripts/decision_system/top_risk.py; main-uptrend-decision/scripts/generate_decision_report.py
- documents: main-uptrend-decision/references/mainline-contract.md; main-uptrend-decision/references/market-cycle-contract.md; main-uptrend-decision/references/stock-selection-contract.md; main-uptrend-decision/references/top-risk-contract.md; main-uptrend-decision/references/trade-plan-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 主升/交易模型, needs-review
- maintainerNotes: needs-review

