# 小蟹行情数据源地图

## 适用范围

这个文档只用于“行情、指数、分时、资金流、涨停池、公告和新闻入口”的快速定位。

3.0 正式取数入口是后端统一数据源适配层：`apps/backend/xiaoxie3/data_sources/`。

统一行情来源顺序固定为：`zhituapi-plus/zhituapi -> 同花顺 -> 东方财富及其他公开源`。每一层都必须先校验目标字段、交易日期和缓存年龄，未通过校验才进入下一层；不得仅因公开源响应更快而跳过知兔或同花顺。

智兔实时行情字段中，`pc` 是涨跌幅，`zf` 是振幅；页面、排序和报告必须使用 `pc`，缺失时可由 `p/yc` 重算，禁止把 `zf` 映射为 `change_pct`。

Web、任务中心和后续驾驶舱优先调用 `GET /api/data-sources/{data_id}`，其中 `data_id` 与数据可得性审计矩阵保持一致，例如 `realtime_quotes`、`minute_5m`、`index_quotes`、`market_breadth`、`capital_flow`、`sector_capital_flow`、`announcements`、`news`、`heatmap`。

`market_breadth` 与 `heatmap` 必须保持独立口径：前者负责全 A 涨跌家数、实时覆盖数和成交额，后者负责可视化节点。上一交易日成交额快照缺失时不得跨日期寻找旧样本并标注为“上一日”。

板块指数必须执行三层时间校验：提供方保留原始 `updated_at/cache_age`，聚合层按行业和概念分别判断交易日期，最终接口再次拒绝“数值存在但缺少原始时间”或“原始时间不属于当前交易日”的记录。跨日缓存只可用于恢复入口和诊断，不得进入今日涨跌幅、热度排行或策略报告。

智兔 `/hs/list/sectors` 当前可提供板块目录，`/hs/sectors/{板块指数名称}` 可提供成分，但没有可直接替代板块指数最新价、昨收和涨跌幅的正式接口。板块指数报价链因此为“智兔能力检查 -> 同花顺当日板块指数 -> 东方财富板块行情兜底”；智兔目录和成分不能标记为智兔板块指数行情。

智兔当前文档也没有可直接提供行业/概念完整资金排行的板块资金接口。`sector_capital_flow` 因此使用东方财富板块资金排名公开协议作为明确标注的兜底源，一次返回行业和概念两类完整排行，不允许用个股资金 Top 50 聚合代替。板块资金快照只有在来源时间属于当前交易日且数据发生变化时才归档；跨日缓存只能显示为诊断信息，不得进入当日曲线。后端交易时段默认每 30 秒采集，历史自功能部署运行后开始积累并固定保留最近 60 个交易日。

新闻时报主界面优先调用 `GET /api/news/radar`，盘前策略和旧任务可继续调用 `GET /api/news/timeline`。`/api/news/radar` 会从 SQLite 新闻情报库读取主题聚合、重点事件、LLM 状态和来源状态；`/api/news/timeline` 保持兼容，输出结构化 `NewsEvent`：`id/source/source_tier/publish_time/title/summary/url/type/scope/sentiment/horizon/confidence/market_state/related_codes/related_sectors/tags/ai_reading/raw_source`。

## 首选来源

| 数据项 | 首选来源 | 备注 |
| --- | --- | --- |
| 实时个股行情 | `zhituapi-plus` / `zhituapi` | 小蟹主路由，优先使用 |
| 5 分钟分时 | `zhituapi-plus` / `zhituapi` | 盘中 T、VWAP、分时趋势 |
| 指数行情 | `zhituapi-plus` / `zhituapi` | 上证、深证、创业板、科创等 |
| 板块指数 | 智兔能力检查后使用同花顺当日板块指数 | 智兔当前仅有目录/成分；同花顺失败后再用东方财富，并校验交易日期 |
| 市场宽度 | `zhituapi-plus` / `zhituapi` | 涨停池、炸板池、强势池、跌停池 |
| 个股/指数资金流 | `zhituapi-plus` / `zhituapi` | 个股和指数资金口径；按知兔实际接口能力校验 |
| 行业/概念板块资金流 | 东方财富板块资金排名公开协议 | `sector_capital_flow`；当前知兔文档无完整板块资金排行接口，必须标记实际来源并校验交易日期 |
| 龙虎榜 | `zhituapi-plus` / `zhituapi` | 交易日收盘后拉取 |
| 公告 | 东方财富公告池，后续补知兔结构化公告源 | 当前 3.0 已接入东方财富公开公告；公告等级 A |
| 新闻 | 东方财富快讯 + 财联社电报 + 同花顺7x24快讯，后续补知兔新闻窗 | 当前 3.0 已接入公开快讯；快讯等级 B；跨源相同/相似新闻需合并 |

## 兜底来源

| 数据项 | 兜底来源 | 适合场景 |
| --- | --- | --- |
| 实时行情 | 同花顺；再到东方财富、`easyquotation`、`Ashare` | 知兔失败后的分级回退，必须保留实际来源 |
| 历史分钟线 | 新浪 `CN_MarketDataService.getKLineData`（`Ashare` / `akshare` 同源封装） | 回测分时、10 个交易日级别做 T 回放；支持 `scale=1/5/15/30/60`、`datalen`，例如 `symbol=sh600160&scale=5&datalen=1970` |
| 当日分时/分钟线 | `Ashare`、`akshare`、腾讯 `minute/query`、东方财富 `trends2` | 盘中盯盘、快照回退；必须校验返回日期 |
| 资金流/公告/龙虎榜 | `akshare`、`adata` | 结构化补齐 |
| 通达信历史数据 | `mootdx`、`pytdx` | 本地历史验证、旧接口兼容 |

## 新闻情报雷达口径

- 原始源仍由 `DataSourceRouter` 管理，前端不得直连外部新闻或公告接口。
- `news` 路由合并东方财富快讯、财联社电报与同花顺7x24快讯；`announcements` 路由读取东方财富公告池。
- `/api/news/radar` 是新闻时报主接口，返回 `summary/topics/events/llm_status/source_status`。
- `/api/news/timeline` 是兼容接口，只返回结构化 `NewsEvent` 列表。
- 同步任务先写 `runtime/news/latest.json` 和归档快照，再写 SQLite 表 `news_intel_events/news_intel_insights/news_intel_topics`。
- LLM 只增强解读，不改变标题、来源、URL、发布时间等事实字段；缺配置、超时或失败时写规则兜底；通用配置、密钥边界和 OpenAI-compatible 网关规范归 `../llm-integration/SKILL.md` 维护。
- 新闻快照只保存摘要、链接、来源和结构化标签，不保存 token、密钥或大篇幅正文。
- 官方公告和政策源优先级高于财经快讯；快讯未验证前不得升级为确定结论。
- 同步脚本为 `news-intelligence/scripts/sync_news_events.py`，输出 `runtime/news/latest.json`、日期归档快照和 SQLite 情报表。
- 数据源失败时可回退本地快照，但必须标记过期和低置信度。

## 典型来源链路

- `easyquotation`：新浪 / 腾讯 / 集思录。
- `Ashare`：新浪 / 腾讯。
- `akshare`：东方财富 / 新浪 / 腾讯 / 公开网页接口聚合。
- `adata`：多源融合，按可用性切换。
- `mootdx` / `pytdx`：通达信本地数据。

## 历史分钟线回放口径

- 做 T、分时回测、禁止未来函数的历史回放，若知兔 `/hs/history/{code.market}/5m/n` 或 `/hs/latest/{code.market}/5m/n` 返回 `HTTP 400` 或无数据，优先降级到新浪 `CN_MarketDataService.getKLineData`。
- 新浪接口模板：`https://quotes.sina.cn/cn/api/jsonp_v2.php/=/CN_MarketDataService.getKLineData?symbol={sh|sz}{code}&scale={1|5|15|30|60}&ma=no&datalen={rows}`。
- `Ashare.get_price(..., frequency="5m")` 与 `akshare.stock_zh_a_minute(..., period="5")` 均使用同类新浪分钟 K 线口径，可作为实现参考；正式接入时可直接实现轻量 HTTP 适配，不必把外部项目整体作为运行依赖。
- 使用前必须校验首尾时间、交易日覆盖和字段：`day/open/high/low/close/volume/amount`。若只拿到日线或当日快照，不得用日内最高/最低倒推做 T 信号。

## 何时先读这里

- 需要判断一个数据项应该走哪个行情源。
- 需要给新接口补兜底来源。
- 需要做数据可得性审计或字段缺口说明。
- 需要确认新脚本是否应该接入统一适配层，而不是直接访问外部行情源。
