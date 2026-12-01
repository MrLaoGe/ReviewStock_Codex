---
name: stock-pool-management
description: 用于读取或更新 review_stock_pool.xlsx、同步已知代码、移动股票池列，或按板块和策略筛选候选。
---

# 股票池管理

## 中文功能摘要

- 维护根目录股票池，处理股票跨池移动、代码映射、板块筛选和候选晋级前的硬过滤。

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

- review_stock_pool.xlsx、股票名称/代码、板块范围、财务数据、代码映射和筛选规则。

## 输出

- 更新后的股票池、代码映射、候选清单和需要人工复核的数据缺口。

## 脚本

- `scripts/select_tau_law_stocks.py`

## 参考资料

- `references/code-map-contract.md`
- `references/excel-contract.md`
- `references/selection-contract.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于股票池维护、个股归类、板块候选筛选和代码同步；不覆盖当前仓位，除非用户明确要求。

## 资产治理字段

- id: stock-pool-management
- name: stock-pool-management
- title: 股票池管理
- summary: 维护根目录股票池，处理股票跨池移动、代码映射、板块筛选和候选晋级前的硬过滤。
- purpose: 用于读取或更新 review_stock_pool.xlsx、同步已知代码、移动股票池列，或按板块和策略筛选候选。
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: stock-pool-management/scripts/select_tau_law_stocks.py
- documents: stock-pool-management/references/code-map-contract.md; stock-pool-management/references/excel-contract.md; stock-pool-management/references/selection-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

