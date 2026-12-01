---
name: market-crowding-monitor
description: Maintain and explain the A-share market-crowding-v1 monitor and theme-leadership-v1 calendar for the broad market, SW1 industries, canonical medium-grained themes, and user-selected stocks. Use when refreshing crowding or theme-calendar snapshots, initializing or repairing full-market daily-K history, changing the crowding watchlist, diagnosing missing coverage, adding or auditing Tushare/Zhitu/Eastmoney data-source priority, or modifying crowding, theme leadership, schedules, API contracts, and homepage presentation.
---

# Market Crowding Monitor

Use the backend implementation in `apps/backend/xiaoxie3/market_crowding.py` as the only formula source. Never copy scoring formulas into this Skill, a frontend component, or a command script.

## Required Reading

- Read [references/crowding-model.md](references/crowding-model.md) before changing factors, weights, thresholds, levels, side, or trend rules.
- Read [../market-data-source-router/references/data-source-capability-map.md](../market-data-source-router/references/data-source-capability-map.md) before changing data-source priority, adding a new field, diagnosing missing data, or deciding whether Tushare, Zhitu, or Eastmoney should fill a gap.
- Read [references/data-contract.md](references/data-contract.md) before changing storage, API fields, source precedence, coverage, or official/estimate separation.
- Read [references/watchlist-on-demand.md](references/watchlist-on-demand.md) before changing stock watchlist behavior, stock-level history backfill, stock refresh tasks, or stock crowding display states.
- Read [references/theme-leadership-calendar.md](references/theme-leadership-calendar.md) before changing topic filtering, attack/decline strength, leader/laggard ranking, the 60-day calendar, or its homepage presentation.
- Read [../tushare-market-data/references/tushare-data-source.md](../tushare-market-data/references/tushare-data-source.md) before adding or diagnosing Tushare token configuration, historical turnover, PE/PB, float market value, quota, rate-limit behavior, or AI-oriented Tushare access.
- Read [references/operations.md](references/operations.md) before initialization, catch-up, refresh, or recovery work.

## Workflow

1. Determine the requested operation: `bootstrap`, `catch-up`, `estimate`, `official`, or `recalculate`.
2. Preserve scope and time boundaries. Refresh only the broad market, SW1 industries, and concepts as `盘中估算` every 15 minutes; keep every stock item on the latest `正式日K`.
3. Fill every field by the source priority `Tushare > Zhitu > Eastmoney`, unless the higher-priority source has no comparable interface or fails validation.
4. Run `scripts/refresh_market_crowding.py --mode <mode>`. The script must call the shared backend and contain no business formula.
5. Inspect `runtime/market_crowding/bootstrap-progress.json`, the latest snapshot, coverage, source status, and warnings.
6. Do not convert missing factors to neutral scores. If effective factor weight or scope coverage misses its threshold, keep `score=null`.
7. Explain the overall score together with raw top-5% amount concentration, direction, five-day trend, factor contribution, and coverage. Do not turn crowding directly into a buy/sell or position instruction.
8. Keep `market-crowding-v1` and `theme-leadership-v1` separate. Never rank themes by crowding score; generate theme leadership only through the shared backend implementation.
9. Map source concepts to the canonical medium-grained theme dictionary before ranking. Never expose raw event, product, holiday, performance, or trading-style labels in the theme calendar.

## Operating Boundaries

- Use the prior 756 completed sessions as the historical baseline. Never include the current observation in its own percentile reference.
- Keep SW1 industries and concepts in separate rankings.
- Never calculate, store, or display a stock-level `盘中估算`; stock scores and history must use formal daily-K observations only.
- Mark reconstructed historical board membership as `当前成分回溯`.
- Limit the persisted stock watchlist to 30 valid ordinary A-share codes.
- Maintain stock-level crowding on demand for the persisted watchlist only. Do not backfill or calculate whole-market stock-level crowding; default stock history backfill is the latest 120 completed sessions.
- Keep runtime DuckDB, snapshots, and progress files under `runtime/market_crowding/`; never commit them.
- Report stale, backfilling, fallback, and insufficient-coverage states explicitly.
- Treat Tushare as the highest-priority structured data source, Zhitu as the high-priority A-share realtime/history supplement, and Eastmoney as the last fallback or fast intraday snapshot source.
- Exclude non-industry concept labels from the theme calendar and keep `watch` candidates visibly distinct from core themes.

## 中文功能摘要

维护 `market-crowding-v1` 的全市场日K仓库，量化并解释大盘、申万一级行业、概念板块与用户自选股拥挤度，并统一记录 Tushare、知兔和东方财富的数据能力与补缺优先级。

## 输入

- Tushare 股票基础、行情、每日指标、财务、资金流、行业/概念、指数、基金、期货期权、宏观和AI适配数据。
- 知兔股票清单、申万分类、实时行情、指数行情、历史K线、市场池、板块目录和成分。
- 东方财富全A盘中快照、逐股/板块K线、板块列表与成分、资金流、龙虎榜、公告和快讯兜底数据。
- `runtime/market_crowding/` 中的DuckDB、快照、进度和用户自选股。
- 用户指定的运行模式或最多30只六位A股代码。

## 输出

- 大盘与板块15分钟盘中估算、个股正式日K快照，以及对应历史曲线、因子贡献、覆盖率和告警。
- 可恢复的历史回补进度、来源状态、申万/概念分榜及个股跟踪结果。
- 字段级来源审计，说明每个缺口由 Tushare、知兔还是东方财富补齐。

## 依赖

- 后端唯一实现：`apps/backend/xiaoxie3/market_crowding.py`。
- 数据源总路由：`market-data-source-router`。
- 数据路由：Tushare、知兔、东方财富Provider与本地DuckDB。
- 资产登记与任务入口：`skill-asset-registry`、共享 `task_manifest.json`。

## 适用场景

- 用于初始化、补采、刷新、诊断或解释拥挤度，以及修改模型、接口、任务、主页展示和数据源优先级。
- 不用于把拥挤度单独转换为买卖指令或仓位，也不在主页请求中启动全量回补。

## 资产治理字段

- id: market-crowding-monitor
- name: market-crowding-monitor
- title: Market Crowding Monitor
- summary: 维护 `market-crowding-v1` 的全市场日K仓库，量化并解释大盘、申万一级行业、概念板块与用户自选股拥挤度，并统一记录 Tushare、知兔和东方财富的数据能力与补缺优先级。
- purpose: Maintain and explain the A-share market-crowding-v1 monitor and theme-leadership-v1 calendar for the broad market, SW1 industries, canonical medium-grained themes, and user-selected stocks. Use when refreshing crowding or theme-calendar snapshots, initializing or repairing full-market daily-K history, changing the crowding watchlist, diagnosing missing coverage, adding or auditing Tushare/Zhitu/Eastmoney data-source priority, or modifying crowding, theme leadership, schedules, API contracts, and homepage presentation.
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: market-crowding-monitor/scripts/refresh_market_crowding.py
- documents: market-crowding-monitor/references/crowding-model.md; market-crowding-monitor/references/data-contract.md; market-crowding-monitor/references/operations.md; market-crowding-monitor/references/theme-leadership-calendar.md; market-crowding-monitor/references/watchlist-on-demand.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: crowding, percentile, daily-k, duckdb, market, sector, stock, monitoring
- maintainerNotes: 公式只存在于统一后端；盘中估算不得覆盖正式日K；覆盖不足时score必须为null。

