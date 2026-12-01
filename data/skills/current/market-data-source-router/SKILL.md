---
name: market-data-source-router
description: Maintain the unified A-share data-source capability map and fallback priority for Tushare, Zhitu, and Eastmoney. Use when deciding which provider should supply a market, daily-K, valuation, turnover, capital-flow, sector, concept, announcement, event, index, fund, futures, macro, or realtime field; diagnosing missing data; adding a new provider field; or auditing source priority and fallback reasons.
---

# Market Data Source Router

This Skill defines the system-wide market data source map. Use it before wiring data into crowding, risk-opportunity, premarket forecast, heatmap, capital flow, news, event calendar, or any other market module.

## Required Reading

- Read [references/data-source-capability-map.md](references/data-source-capability-map.md) before choosing or changing any data provider.
- Read [../zhitu-market-data/references/zhitu-api-map.md](../zhitu-market-data/references/zhitu-api-map.md) when implementing or debugging Zhitu endpoints.
- Read [../tushare-market-data/references/tushare-data-source.md](../tushare-market-data/references/tushare-data-source.md) when using Tushare token, quota, `daily_basic`, or AI/MCP adaptation rules.
- Read [../eastmoney-market-data/references/eastmoney-data-source.md](../eastmoney-market-data/references/eastmoney-data-source.md) when using Eastmoney fallback, cache freshness, capital flow, announcements, news, or intraday snapshots.

## Workflow

1. Identify the exact field or dataset being requested.
2. Look up the field in the capability map.
3. Try sources in the fixed priority `Tushare > 知兔 > 东方财富`.
4. Validate trading date, field coverage, market scope, and口径 before accepting a source.
5. If falling back, record `fallback_reason`, `source`, `api`, `trade_date`, `collected_at`, `coverage`, and `confidence`.
6. Keep missing fields as missing. Never fill missing values with 0, averages, or neutral scores unless the downstream model explicitly defines that transformation.

## Boundaries

- Treat the priority as field-level, not provider-level dogma. If Tushare has no comparable interface for a field, immediately mark it `not_applicable` and continue to Zhitu.
- Do not let frontend pages call external providers directly. All provider access goes through the backend adapter layer.
- Do not store or print full tokens.
- Do not mix口径 silently. For example, Eastmoney行业板块 cannot masquerade as申万一级行业.

## 中文功能摘要

统一维护 Tushare、知兔、东方财富三套数据源的可获取数据、字段口径、优先级和补缺规则，是小蟹行情数据接入前必须先查的总入口。

## 输入

- 用户或业务模块提出的数据字段、行情模块、历史回补、实时刷新、资金流、公告、事件或模型因子需求。
- Tushare、知兔、东方财富已有 Provider、官方文档、缓存快照、字段覆盖率和错误信息。
- 下游 Skill 的数据缺口或来源冲突。

## 输出

- 字段级数据源选择结论。
- `Tushare > 知兔 > 东方财富` 的补缺链路。
- 来源审计字段、缺失原因、置信度和禁止混用的口径说明。

## 依赖

- `zhitu-market-data`
- `tushare-market-data`
- `eastmoney-market-data`
- `skill-asset-registry`
- 后端统一数据源适配层：`apps/backend/xiaoxie3/data_sources/`

## 适用场景

- 新增或调整任意市场数据字段前。
- 诊断数据不足、过期缓存、来源冲突、字段口径不一致时。
- 需要决定 Tushare、知兔、东方财富谁作为主源、谁作为兜底时。

## 资产治理字段

- id: market-data-source-router
- name: market-data-source-router
- title: Market Data Source Router
- summary: 统一维护 Tushare、知兔、东方财富三套数据源的可获取数据、字段口径、优先级和补缺规则，是小蟹行情数据接入前必须先查的总入口。
- purpose: Maintain the unified A-share data-source capability map and fallback priority for Tushare, Zhitu, and Eastmoney. Use when deciding which provider should supply a market, daily-K, valuation, turnover, capital-flow, sector, concept, announcement, event, index, fund, futures, macro, or realtime field; diagnosing missing data; adding a new provider field; or auditing source priority and fallback reasons.
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: market-data-source-router/references/data-source-capability-map.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

