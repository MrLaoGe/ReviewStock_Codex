---
name: daily-analysis-pipeline
description: 用于理解、重构或调试小蟹复盘/个股分析全链路，特别是借鉴 ZhuLinsen/daily_stock_analysis 的数据源回退、上下文打包、模型结构化输出、报告渲染、任务队列、诊断流、API 或通知链路。
---

# 小蟹日线分析全链路

## 中文功能摘要

- 沉淀小蟹日线分析全链路的工程模式，指导数据回退、上下文打包、结构化模型输出、报告渲染和诊断流。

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

- 小蟹现有复盘/个股分析链路、外部 daily_stock_analysis 参考、数据源和任务队列设计需求。

## 输出

- 链路设计建议、接入边界、数据质量要求、诊断流程和工程改造方案。

## 脚本

- 无固定脚本；按参考资料和用户任务执行。

## 参考资料

- `references/daily-stock-analysis-pattern.md`
- `references/data-source-map.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于重构、调试或扩展复盘/个股分析链路；外部项目只作参考，不覆盖小蟹正式口径。

## 资产治理字段

- id: daily-analysis-pipeline
- name: daily-analysis-pipeline
- title: 小蟹日线分析全链路
- summary: 沉淀小蟹日线分析全链路的工程模式，指导数据回退、上下文打包、结构化模型输出、报告渲染和诊断流。
- purpose: 用于理解、重构或调试小蟹复盘/个股分析全链路，特别是借鉴 ZhuLinsen/daily_stock_analysis 的数据源回退、上下文打包、模型结构化输出、报告渲染、任务队列、诊断流、API 或通知链路。
- category: 复盘生成
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: daily-analysis-pipeline/references/daily-stock-analysis-pattern.md; daily-analysis-pipeline/references/data-source-map.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 复盘生成, needs-review
- maintainerNotes: needs-review

