---
name: eastmoney-market-data
description: Maintain Eastmoney as the low-priority fallback and fast intraday snapshot source. Use when fetching or diagnosing Eastmoney all-A quotes, board lists, board constituents, stock or board daily K-lines, intraday trends, capital flow, sector capital flow, dragon-tiger list, announcements, fast news, global indices, cache freshness, stale-data warnings, or fallback behavior after Tushare and Zhitu fail.
---

# Eastmoney Market Data

Use Eastmoney only as the third source in the system-wide priority chain `Tushare > 知兔 > 东方财富`, except when the dataset is explicitly defined as a fast intraday public snapshot.

## Required Reading

- Read [references/eastmoney-data-source.md](references/eastmoney-data-source.md) before changing Eastmoney endpoints, cache TTL, stale-data checks, or fallback behavior.
- Read [../market-data-source-router/references/data-source-capability-map.md](../market-data-source-router/references/data-source-capability-map.md) before deciding whether Eastmoney may fill a field.

## Workflow

1. Confirm Tushare and Zhitu are unavailable, not applicable, or failed validation.
2. Select the existing backend adapter in `apps/backend/xiaoxie3/data_sources/providers/eastmoney.py`.
3. Validate trading date, cache age, source timestamp, field coverage, and market scope.
4. Mark source as Eastmoney and set lower confidence for fallback-derived formal data.
5. Keep Eastmoney intraday estimate data separate from official daily-K history.

## Boundaries

- Do not use Eastmoney逐股历史K线 as the full-market 756-day primary bootstrap path.
- Do not let stale cache enter today’s strategy, capital flow, heatmap, or crowding result.
- Do not silently substitute Eastmoney行业板块 for申万一级行业.
- Do not call Eastmoney directly from frontend pages; use backend adapters and cache.

## 中文功能摘要

维护东方财富作为低优先级兜底与快速盘中快照数据源，覆盖全A快照、板块、资金流、龙虎榜、公告、快讯、全球指数和少量历史K线补缺。

## 输入

- Tushare/知兔失败或不适用后的字段缺口。
- 东方财富公开接口、已有缓存、源更新时间、字段覆盖率和错误信息。
- 下游模块的盘中快照、资金流、公告快讯或兜底需求。

## 输出

- 东方财富可用字段、接口、缓存状态、兜底原因和低置信度标记。
- 过期缓存、跨日数据、口径不一致和禁止替代说明。

## 依赖

- `market-data-source-router`
- `skill-asset-registry`
- 后端适配器：`apps/backend/xiaoxie3/data_sources/providers/eastmoney.py`

## 适用场景

- 盘中快速刷新全A行情、热力图、板块资金、公告和快讯。
- Tushare 和知兔不可用后的最后一级补缺。
- 排查东方财富缓存过期、字段缺失或来源时间不一致。

## 资产治理字段

- id: eastmoney-market-data
- name: eastmoney-market-data
- title: Eastmoney Market Data
- summary: 维护东方财富作为低优先级兜底与快速盘中快照数据源，覆盖全A快照、板块、资金流、龙虎榜、公告、快讯、全球指数和少量历史K线补缺。
- purpose: Maintain Eastmoney as the low-priority fallback and fast intraday snapshot source. Use when fetching or diagnosing Eastmoney all-A quotes, board lists, board constituents, stock or board daily K-lines, intraday trends, capital flow, sector capital flow, dragon-tiger list, announcements, fast news, global indices, cache freshness, stale-data warnings, or fallback behavior after Tushare and Zhitu fail.
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: eastmoney-market-data/references/eastmoney-data-source.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

