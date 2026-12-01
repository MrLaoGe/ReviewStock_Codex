---
name: tushare-market-data
description: Maintain Tushare as the highest-priority structured market data source. Use when configuring Tushare tokens, checking quota or permissions, selecting Tushare APIs, fetching A-share daily-K, daily_basic turnover/valuation/market-cap fields, stock basics, SW industries, concept/sector data, capital flow, limit-up data, announcements, indices, ETFs/funds, futures/options, macro data, or diagnosing Tushare missing fields and fallback reasons.
---

# Tushare Market Data

Use Tushare as the first source in the system-wide priority chain `Tushare > 知兔 > 东方财富` whenever it has a comparable interface and valid permission.

## Required Reading

- Read [references/tushare-data-source.md](references/tushare-data-source.md) before token, quota, AI/MCP, `daily_basic`, or permission work.
- Read [../market-data-source-router/references/data-source-capability-map.md](../market-data-source-router/references/data-source-capability-map.md) before deciding whether Tushare should fill a field or hand off to Zhitu/Eastmoney.

## Workflow

1. Identify the exact Tushare API and field list.
2. Verify token availability, permission tier, frequency, and per-API daily cap.
3. Query by batch-friendly keys when possible, especially `trade_date` for full-market daily snapshots.
4. Validate `trade_date`, field coverage, market scope, and empty-row behavior.
5. Record `source=tushare`, `api`, `collected_at`, `coverage`, permission status, and error summary.
6. If Tushare is unavailable or not applicable, return a clear fallback reason to `market-data-source-router`.
7. Use the backend HTTP Provider for scheduled and bulk jobs. Use MCP only for AI-assisted lookup and diagnostics.

## Boundaries

- Do not expose full token values in logs, docs, frontend, tests, or snapshots.
- Do not call Tushare from frontend pages.
- Do not treat Tushare quota as consumed per row; document API-level call behavior.
- Do not invent fields when permission is missing. Keep fields missing and lower downstream coverage.
- Do not launch thousands of per-stock fallbacks after a full-date batch failure; keep that date pending and retry the batch.

## 中文功能摘要

维护 Tushare 作为最高优先级结构化数据源，覆盖 A股基础、行情、每日指标、估值、市值、财务、资金流、行业概念、指数、ETF基金、期货期权、宏观和 AI 适配规则。

## 输入

- Tushare token、本地配置、官方接口文档、权限/积分说明。
- 下游模块需要的字段、交易日、股票代码、指数代码、行业/概念代码。
- Tushare接口响应、错误、限流、空数据和字段覆盖率。

## 输出

- Tushare字段取数方案、API选择、批量策略和权限判断。
- 可写入后端审计的来源状态、覆盖率、失败原因和降级建议。

## 依赖

- `market-data-source-router`
- `skill-asset-registry`
- 后端统一数据源适配层：`apps/backend/xiaoxie3/data_sources/`

## 适用场景

- 接入或排查 Tushare API。
- 回补历史换手率、PE/PB、市值、日K、申万分类、资金流等结构化数据。
- 判断 Tushare 是否可作为某个字段主源。

## 资产治理字段

- id: tushare-market-data
- name: tushare-market-data
- title: Tushare Market Data
- summary: 维护 Tushare 作为最高优先级结构化数据源，覆盖 A股基础、行情、每日指标、估值、市值、财务、资金流、行业概念、指数、ETF基金、期货期权、宏观和 AI 适配规则。
- purpose: Maintain Tushare as the highest-priority structured market data source. Use when configuring Tushare tokens, checking quota or permissions, selecting Tushare APIs, fetching A-share daily-K, daily_basic turnover/valuation/market-cap fields, stock basics, SW industries, concept/sector data, capital flow, limit-up data, announcements, indices, ETFs/funds, futures/options, macro data, or diagnosing Tushare missing fields and fallback reasons.
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: tushare-market-data/references/tushare-data-source.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

