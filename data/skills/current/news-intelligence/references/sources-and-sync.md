# 新闻来源与同步

## 当前正式来源

| 数据 | 路由 ID | 提供方 | 刷新/缓存口径 | 来源等级 | 置信度默认 |
| --- | --- | --- | --- | --- | --- |
| 财联社电报 | `news` | 财联社电报 `https://www.cls.cn/telegraph` | TTL 约 300 秒 | B | 中 |
| 公告 | `announcements` | 东方财富公告池 | TTL 约 1800 秒 | A | 高 |
| 本地快照 | `runtime/data_sources/**/latest.json` | DataSourceCache | 源不可用时回退 | C | 低 |

前端、任务脚本和新闻智能层都必须通过 `DataSourceRouter` 获取 `news` 和 `announcements`，不得在页面或脚本里直接请求外部网站。

## 同步入口

- 任务中心：`python data\skills\current\_shared\scripts\task.py news-sync`
- 脚本：`data/skills/current/news-intelligence/scripts/sync_news_events.py`
- 后端手动接口：`POST /api/news/sync`
- 前端自动同步：新闻情报雷达读取 `/api/news/radar` 返回的 `sync_interval_seconds`，默认每 60 秒触发一次 `/api/news/sync`；手动接口保留，页面不显示手动按钮。

自动同步间隔配置：

- 配置文件：`config/config.local.json` 的 `news.sync_interval_seconds`。
- 环境变量：`XIAOXIE3_NEWS_SYNC_INTERVAL_SECONDS`。
- 单位：秒；当前后端校验范围为 10-3600 秒。

`news-sync` 同时服务：

- 隔夜信息收集
- 盘中信息刷新
- 晚间数据补拉
- 公告风险排查
- 盘前策略和策略报告的新闻输入

## 同步流程

1. `DataSourceRouter.get("news")` 获取财联社电报；东方财富快讯和同花顺7x24快讯按当前业务策略暂停正式抓取。
2. `DataSourceRouter.get("announcements")` 获取东方财富公告池。
3. `news_intelligence.build_news_events()` 归一化原始行，按标题/URL/发布时间生成事件 ID。
4. `runtime/news/latest.json` 写入规范化 `NewsEvent` 列表，`runtime/news/history/YYYY-MM-DD/HH-MM-SS.json` 写入归档。
5. `news_radar.sync_news_radar()` upsert 到 SQLite。
6. 规则层生成风险、催化、优先级和可操作性；只对高优先级事件生成 LLM 文字解读。
7. 重新构建主题聚合并返回雷达摘要。

## 分类与映射规则

分类先使用本地规则，后续可增强，但必须保持枚举稳定。

- 公告源：先判断 `业绩财报`、`风险事件`，否则归入 `公司公告`。
- 政策词：国务院、央行、财政部、发改委、证监会、降准、降息、PMI、CPI、PPI 等归入宏观政策。
- 产业词：政策、规划、补贴、标准、试点、产业、部委等归入产业政策。
- 海外词：美股、纳指、英伟达、特斯拉、苹果、美元、美联储、港股、中概等归入海外映射。
- 风险词：减持、处罚、诉讼、调查、事故、违约、暴雷、风险、问询、立案等归入风险事件或提升风险分。
- 资金词：龙虎榜、主力、资金、机构、券商、基金、ETF 等归入资金机构。

股票映射：

- 从 `related_codes`、`code`、`stock_code`、`security_code` 和标题/摘要中的 6 位 A 股代码提取。
- 板块映射先使用数据源层已有的全 A 热力图快照补充股票行业，再合并受控主题关键词；快照不可用时只保留显式代码，不猜测名称。

## 回退与过期

- 数据源失败时，`DataSourceRouter` 会尝试读取 `runtime/data_sources/{data_id}/latest.json`。
- 回退结果必须标记 `过期`，`metadata.is_fallback=true`，置信度降为低。
- `news_intelligence` 在没有实时事件时读取 `runtime/news/latest.json`，并将事件降级为待验证。
- 不得用过期快照伪装成实时新闻；页面和 API 必须保留状态提示。

## 新增来源步骤

1. 在 `apps/backend/xiaoxie3/data_sources/providers/` 增加 provider，或扩展现有 provider。
2. 在 `DataSourceRouter._news()` 或 `_announcements()` 中接入，保留缓存、状态、证据摘要和错误脱敏。
3. 把原始字段归一到 `title/summary/url/publish_time/source/related_codes/related_sectors`。
4. 更新 `zhitu-market-data/references/data-source-map.md` 和本文件。
5. 运行 `python -m compileall xiaoxie3`。
6. 运行 `python data\skills\current\_shared\scripts\task.py news-sync`。
7. 检查 `/api/news/radar`、SQLite 计数、前端新闻页。

## 来源质量注意事项

- 公告链接必须指向具体公告页面，例如 `https://data.eastmoney.com/notices/detail/{code}/{art_code}.html`，不得只给公告首页。
- 财经快讯是提醒线索，不是最终事实；公告和监管/官方源优先。
- 不保存付费正文、不绕过登录、不抓取需要授权的全文内容。
- 财联社电报、东方财富快讯、同花顺7x24快讯等公开源可能调整网页/API 结构，失败时先看 `runtime/data_sources/news/latest.json` 和 provider 缓存。
- 同花顺快讯当前从 `stock.10jqka.com.cn/thsgd/realtimenews.js` 解析 `thsRss.item`，页面地址用于 Referer 和人工核对。
- 去重键不能只用标题；URL 和发布时间也要参与，跨新闻源还要用标题指纹、代码重叠、摘要相似度做合并，避免同一快讯被多源重复推送。
