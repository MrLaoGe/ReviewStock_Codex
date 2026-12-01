---
name: market-heatmap
description: 用于构建、解释或接入 A 股市场热力图、大盘云图、行业热力图、市场宽度云图或小蟹首页市场地图模块，覆盖 treemap 数据契约、板块分组、颜色/面积语义、实时刷新、兜底快照和 wenyuanw/a-share-heatmap 的适配说明。
---

# 小蟹市场云图

## 中文功能摘要

- 构建和解释小蟹市场云图，用面积、颜色、宽度指标和快照展示 A 股市场结构。

## 工作流

- 按任务读取最小必要参考资料。
- 热力图正式数据必须通过 3.0 后端 `DataSourceRouter`、`/api/data-sources/heatmap`、`/api/realtime/heatmap` 或 `/api/realtime/market-monitor` 获取；前端和新脚本不得直接打外部行情源。
- 3.0 主导航页签名仍为 `热力大图`，但页面内容区不再重复渲染一级标题；市场监控首页只展示摘要、排行和跳转入口。热力图底部冗余来源条按用户要求保持隐藏，来源和缓存状态改由数据状态卡呈现。
- 保持用户可见输出为中文。
- 大盘热力图按用户筛选后的市值权重稳定排序，每个大行业最多展示前 50 只股票；完整股票池继续保留在数据源层，不能因页面截断影响市场宽度、新闻映射或历史快照。
- 大行业外层布局使用压缩权重和固定间距，避免单一行业占满画布；行业标题不得遮挡个股矩形，空间不足时降级或隐藏标签。
- 热力图画布高度应随可视区域动态测量并刷新，避免在大屏或缩放场景中被固定在单一高度档位。
- 市场监控的涨跌家数和成交额必须读取独立 `market_breadth` 契约，不得由热力图展示节点反推；实时覆盖不完整时显示覆盖数并降低置信度。
- 只在当前 3.0 边界内读写正式资源。
- 保留专有名词、脚本名、字段名、API 名和指标缩写。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。


## 输入

- 市场/行业/个股数据、云图数据契约、样本快照、站点接入需求和开源参考。

## 输出

- 云图设计、`MarketHeatmap` 数据结构、中文标签、统一数据源状态、市场监控摘要、兜底快照和站点接入说明。

## 脚本

- 无固定脚本；按参考资料和用户任务执行。

## 参考资料

- `references/a-share-heatmap-pattern.md`
- `references/data-source-map.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于首页市场云图、行业热力图和市场宽度可视化；只观察结构，不生成买卖指令。

## 资产治理字段

- id: market-heatmap
- name: market-heatmap
- title: 小蟹市场云图
- summary: 构建和解释小蟹市场云图，用面积、颜色、宽度指标和快照展示 A 股市场结构。
- purpose: 用于构建、解释或接入 A 股市场热力图、大盘云图、行业热力图、市场宽度云图或小蟹首页市场地图模块，覆盖 treemap 数据契约、板块分组、颜色/面积语义、实时刷新、兜底快照和 wenyuanw/a-share-heatmap 的适配说明。
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: market-heatmap/scripts/refresh_market_cap_cache.py
- documents: market-heatmap/references/a-share-heatmap-pattern.md; market-heatmap/references/data-source-map.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

