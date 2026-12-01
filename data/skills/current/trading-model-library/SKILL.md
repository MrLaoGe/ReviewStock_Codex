---
name: trading-model-library
description: 用于应用、解释、审计、回测、优化或记录小蟹决策交易模型，覆盖 A 股盘前策略、盘前预测、每日复盘回测、模型准确率跟踪、盘中笔记、个股分析、持仓跟踪、风控、主线推断、N 字反包、深蹲起跳、趋势抱团、破箱风控、目标价纪律，以及 RSI/RIS、KDJ、成交量、VP、DT、EMA、LHM、VWAP 等技术指标。
---

# 小蟹交易模型库

## 中文功能摘要

- 统一管理小蟹交易模型、技术指标、盘前命题、复盘评分、个股形态、持仓纪律和失败原因沉淀。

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

- 市场环境、个股结构、盘前命题、复盘结果、技术指标、模型参考和失败案例。

## 输出

- 条件化模型判断、评分/回测模板、模型修正规则和中文纪律建议。

## 脚本

- `scripts/premarket_prediction_backtest.py`
- `scripts/analyze_morning_limit_break_next_day.py`

## 参考资料

- `references/individual-stock-models.md`
- `references/mainline-models.md`
- `references/model-index.md`
- `references/position-risk-models.md`
- `references/premarket-prediction-model.md`
- `references/scoring-and-backtest.md`
- `references/technical-indicator-playbook.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于解释、应用、审计或改进交易模型；所有输出必须是条件判断，不是投资建议或收益承诺。

## 资产治理字段

- id: trading-model-library
- name: trading-model-library
- title: 小蟹交易模型库
- summary: 统一管理小蟹交易模型、技术指标、盘前命题、复盘评分、个股形态、持仓纪律和失败原因沉淀。
- purpose: 用于应用、解释、审计、回测、优化或记录小蟹决策交易模型，覆盖 A 股盘前策略、盘前预测、每日复盘回测、模型准确率跟踪、盘中笔记、个股分析、持仓跟踪、风控、主线推断、N 字反包、深蹲起跳、趋势抱团、破箱风控、目标价纪律，以及 RSI/RIS、KDJ、成交量、VP、DT、EMA、LHM、VWAP 等技术指标。
- category: 主升/交易模型
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: trading-model-library/scripts/analyze_morning_limit_break_next_day.py; trading-model-library/scripts/premarket_prediction_backtest.py
- documents: trading-model-library/references/individual-stock-models.md; trading-model-library/references/mainline-models.md; trading-model-library/references/model-index.md; trading-model-library/references/position-risk-models.md; trading-model-library/references/premarket-prediction-model.md; trading-model-library/references/scoring-and-backtest.md; trading-model-library/references/technical-indicator-playbook.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 主升/交易模型, needs-review
- maintainerNotes: needs-review

