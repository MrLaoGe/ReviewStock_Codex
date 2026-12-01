# 数据与接口契约

## 本地仓库

DuckDB 固定为 `runtime/market_crowding/market_crowding.duckdb`，保存股票主表、正式日K、Tushare基础指标、盘中行情、板块成分快照、拥挤度结果、字段来源审计和用户自选股。运行时文件不提交Git。

`theme_leadership_daily` 保存细分题材每日五因子结果、领涨/领跌排名、核心/观察资格、数据覆盖、核心个股、成分回溯模式和模型版本。正式与盘中快照使用独立主键，不互相覆盖。

历史初始化读取816个完整交易日，其中最近756日作为经验分位基线，之前60日用于MA、波动率和多周期因子预热。

数据源优先级固定为字段级补缺：

`Tushare > 知兔 > 东方财富`

如果高优先级源没有对应接口、权限不足、字段缺失、覆盖不足或日期校验失败，才进入下一源。每次降级必须记录 `fallback_reason`。

## 来源审计字段

每个入库数据批次至少记录：

- `source`：`tushare`、`zhitu`、`eastmoney`
- `api`：具体接口名或路径
- `trade_date`
- `collected_at`
- `coverage`
- `fallback_reason`
- `confidence`
- `message`：字段覆盖、权限或失败摘要，不保存token

## 正式字段口径

- 股票基础和上市状态：Tushare优先，知兔补清单，东方财富补当日名称和市场快照。
- 申万行业：Tushare申万口径优先；知兔一级行业可补缺；东方财富行业板块不得冒充申万一级。
- 申万成分：保存Tushare调入、调出有效期；历史回算按当日有效成员连接，不用当前成员替代。
- 历史OHLCVA：Tushare日线/复权行情优先，知兔历史K线补缺，东方财富逐股K线只做少量兜底。
- 换手率、PE/PB、市值、自由流通股本：Tushare `daily_basic` 优先；东方财富只能兜底缺口；缺失时不得填0。
- 资金流、涨跌停、龙虎榜、概念题材：Tushare优先，知兔按能力补，东方财富可用于盘中或展示兜底。

详细能力表见 [data-source-capability-map.md](../../market-data-source-router/references/data-source-capability-map.md)。

## 正式与估算

- `正式日K` 只写 `daily_bars`、日频基础表、来源审计表和 `official-latest.json`。
- `盘中估算` 只写 `intraday_quotes`、大盘/申万一级/概念板块估算分数和 `estimate-latest.json`。
- 个股拥挤度只使用最近完整交易日的正式日K，不计算、不保存个股盘中估算；自选股历史接口也只返回 `正式日K`。
- 盘中估算不得覆盖同日正式结果；主页优先显示有效期内的估算，否则回退最新正式快照。
- 大盘与板块交易时段每15分钟刷新一次；主页允许20分钟有效窗口以容纳采集与计算耗时，超过后回退最新正式快照并标记状态。
- 混合快照中，顶层日期和时间描述大盘与板块；每只个股必须使用自身的 `snapshot_type`、`trade_date` 和 `as_of` 标明正式日K日期。
- 过期、回补中、回退或覆盖不足必须进入 `warnings`。
- 15:20后若Tushare覆盖不足，不写正式快照；任务每10分钟重试至16:00。

## API

- `GET /api/crowding/overview`
- `GET /api/crowding/history?scope_type=<market|board_industry|board_concept|stock>&scope_id=<id>&days=60`
- `GET /api/theme-calendar?days=60&end_date=YYYY-MM-DD`，一次返回领涨和领跌数据，正式结果优先，最多60个交易日。
- `PATCH /api/crowding/watchlist`，请求体 `{"codes":["600000"]}`，最多30只。
- `POST /api/crowding/refresh`，只基于已有正式行情重算，不启动全量回补。

每个结果包含 `method_version`、`trade_date`、`as_of`、`snapshot_type`、`score`、`raw_concentration`、`level`、`side`、`trend`、`coverage`、`factor_coverage`、`components`、`source_status` 和 `warnings`。顶层另含 `update_policy`，声明大盘/板块更新频率和个股日K口径。数据不足时 `score=null`，禁止用0替代。

题材日历条目必须包含 `theme_id`、`theme_name`、`rank`、`score`、五项原始指标、`qualification`、`leader_stocks` 和 `data_quality`。`qualification` 仅允许 `core|watch|missing`。
