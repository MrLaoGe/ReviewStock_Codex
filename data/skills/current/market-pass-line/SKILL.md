---
name: market-pass-line
description: 维护小蟹“今日及格收益线”能力：从全A实时行情中剔除无成交和涨跌幅达到正负10%的极端样本，计算市场中位收益参考值，并处理覆盖率、30秒刷新、上一有效值回退、前端展示、测试和蓝图登记。涉及市场平均收益、今日及格线、收益率参考值、市场宽度联动或该模块故障排查时使用。
---

# 今日及格收益线

## 中文功能摘要

- 计算剔除无成交与极端涨跌样本后的全A市场中位收益率，作为“今天做到多少收益才算及格”的客观盘中参考。
- 维护数据覆盖、来源状态、实时刷新、过期回退和市场宽度页面展示，不输出个股买卖指令。

## 工作流

1. 先读取 `references/methodology.md`，确认样本过滤、统计量和版本口径。
2. 再读取 `references/data-contract.md`，确认 `market_breadth` 输入、输出字段和来源状态。
3. 通过后端 `DataSourceRouter` 获取全A快照；前端不得直接请求外部行情源。
4. 运行或修改 `apps/backend/xiaoxie3/market_pass_line.py`，保持方法版本和字段命名稳定。
5. 覆盖不足时保留上一有效值并标记“过期”；不得用0、均值或人工默认值冒充有效结果。
6. 修改算法或接入链路后，执行 Skill 校验、及格线单元测试、市场监控测试和 Skill 图谱刷新。

## 核心边界

- 当前方法版本为 `market-pass-line-v1.0.0`。
- 统计对象是全A实时快照中的有效股票，不是热力图展示节点。
- 过滤规则为：无有效涨跌幅剔除；成交额为空或小于等于0剔除；涨跌幅 `<= -10` 或 `>= 10` 剔除。
- 默认统计量是剩余收益率的中位数，结果保留两位小数。
- 实时覆盖率低于90%时不得发布为“有效”；可以展示上一有效值，但必须标记“过期”。
- 该指标只作为市场收益参考，不改写风险指数、机遇指数、建议仓位、AR/BR情绪或交易评分。

## 输入

- `market_breadth` 全A实时行情快照，至少包含涨跌幅、成交额、来源时间和覆盖率信息。
- `total_stock_count` 全A底座股票数量。
- 当前行情快照时间和上一有效市场宽度缓存。

## 输出

- `pass_return_pct`：今日及格收益率，或数据不足时为 `null`。
- 样本数、报价数、覆盖率、过滤数量、更新时间、方法版本、刷新周期和过期状态。
- 市场宽度页面的“今日及格线”展示及数据质量提示。

## 依赖

- `../market-data-source-router/SKILL.md`
- `../eastmoney-market-data/SKILL.md`
- `../market-heatmap/SKILL.md`
- `../../_shared/references/task_manifest.json`
- 后端 `apps/backend/xiaoxie3/market_pass_line.py`
- 后端 `apps/backend/xiaoxie3/data_sources/router.py`

## 适用场景

- 解释或修改市场宽度顶部的“今日及格线”。
- 排查平均收益参考值为空、跳变、过期或刷新过慢。
- 修改全A样本过滤、极端涨跌处理、覆盖率阈值或中位数口径。
- 需要把今日及格线接入报告、页面、任务中心或 Skill 蓝图。

## 运行入口

- 单元测试：`python -m pytest apps/backend/tests/test_market_pass_line.py -q`
- 相关市场监控测试：`python -m pytest apps/backend/tests/test_market_monitor_fast.py -q`
- 数据源任务：`market-monitor-fast` 通过 `DataSourceRouter` 刷新 `market_breadth`，及格线随市场宽度结果生成。
- 蓝图任务：`market-pass-line-refresh` 登记本 Skill 的能力入口。
- 蓝图页面：打开维护板块的 `Skill蓝图`，刷新后按“今日及格收益线”或 `market-pass-line` 搜索。

## 资源

- 算法与统计口径：`references/methodology.md`
- 输入输出字段契约：`references/data-contract.md`
- 运行、故障与回滚：`references/operations.md`

## 资产治理字段

- id: market-pass-line
- name: market-pass-line
- title: 今日及格收益线
- summary: 计算剔除无成交与极端涨跌样本后的全A市场中位收益率，作为“今天做到多少收益才算及格”的客观盘中参考。
- purpose: 维护小蟹“今日及格收益线”能力：从全A实时行情中剔除无成交和涨跌幅达到正负10%的极端样本，计算市场中位收益参考值，并处理覆盖率、30秒刷新、上一有效值回退、前端展示、测试和蓝图登记。涉及市场平均收益、今日及格线、收益率参考值、市场宽度联动或该模块故障排查时使用。
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: market-pass-line/references/data-contract.md; market-pass-line/references/methodology.md; market-pass-line/references/operations.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: market-breadth, pass-line, average-return, median, realtime, coverage
- maintainerNotes: 算法只存在于统一后端；覆盖不足时必须保留数据不足或过期状态；不得用默认收益率冒充实时值。
