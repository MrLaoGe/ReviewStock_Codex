# 新闻情报雷达架构

## 总览

新闻板块由“原始来源层、结构化事件层、持久化情报层、解读聚合层、前端雷达层”组成。

```text
DataSourceRouter
  news: 财联社电报
  announcements: 东方财富公告池
        |
        v
news_intelligence.py
  normalize_news_row -> NewsEvent
        |
        v
news_entities.py
  heatmap cache -> stock / industry / keyword mapping
        |
        v
news_store.py / SQLite
  news_intel_events
  news_intel_insights
  news_intel_topics
  news_intel_event_targets
        |
        v
news_radar.py + news_llm.py
  scoring / topic clustering / LLM or rule insight
        |
        v
FastAPI + React
  /api/news/timeline
  /api/news/radar
  details / mark / sync
```

## 关键后端文件

- `apps/backend/xiaoxie3/contracts.py`：定义 `NewsEvent`、`NewsInsight`、`NewsRadarEvent`、`NewsTopicCluster`、`NewsRadarResponse`。
- `apps/backend/xiaoxie3/news_intelligence.py`：读取 `DataSourceRouter`，归一化、分类、打标签，写运行快照。
- `apps/backend/xiaoxie3/news_entities.py`：只读数据源层热力图快照，建立股票名称、代码和行业索引，并识别受控业务关键词。
- `apps/backend/xiaoxie3/news_store.py`：SQLite upsert、去重、查询、忽略、标星、个股新闻倒排索引。
- `apps/backend/xiaoxie3/news_radar.py`：评分、主题聚合、规则兜底解读、雷达响应。
- `apps/backend/xiaoxie3/news_llm.py`：OpenAI-compatible LLM 调用、JSON 提取、重试、错误脱敏。
- `apps/backend/xiaoxie3/data_sources/`：统一数据源路由和提供方适配器。
- `apps/frontend/src/App.tsx`、`apps/frontend/src/styles.css`：新闻时报/新闻情报雷达 UI。

## NewsEvent 契约

固定字段：

`id/source/source_tier/publish_time/title/summary/url/type/scope/sentiment/horizon/confidence/market_state/related_codes/related_sectors/tags/ai_reading/raw_source`

枚举口径：

- `type`：`宏观政策`、`产业政策`、`公司公告`、`业绩财报`、`市场异动`、`题材催化`、`海外映射`、`风险事件`、`资金机构`、`交易日历`
- `scope`：`全市场`、`指数`、`行业`、`个股`、`海外`、`未知`
- `sentiment`：`利好`、`利空`、`中性`、`分歧`
- `horizon`：`短线催化`、`中线逻辑`、`长期趋势`、`事件跟踪`
- `confidence`：`高`、`中`、`低`
- `market_state`：`未反映`、`已反映`、`过度反应`、`需验证`

## NewsInsight 契约

字段：

`event_id/generated_by/llm_status/llm_model/impact_path/affected_targets/evidence/watch_conditions/invalid_conditions/actionability/investor_note/risk_score/catalyst_score/priority_score/updated_at`

口径：

- `generated_by` 只能是 `llm` 或 `rule`。
- `llm_status` 只能是 `可用`、`缺配置`、`失败`、`超时`、`规则兜底`。
- `actionability` 只能是 `高优先级跟踪`、`需要确认`、`仅观察`。
- 分数范围 0-100；不得把分数解释成买卖命令。

## SQLite 表

- `news_intel_events`：事件本体、去重键、来源、URL、分类、关联股票/板块、忽略/标星状态、最后出现时间。
- `news_intel_insights`：LLM/规则解读、影响路径、观察条件、失效条件、风险分、催化分、优先级分、脱敏原始调用摘要。
- `news_intel_topics`：主题聚合结果、关联事件、关联股票/板块、主题投资者速读。
- `news_intel_event_targets`：个股时间线倒排索引，字段为 `target_type/target_key/event_id/publish_time`，用于 `stock_code -> event_id[]`、`company_name -> event_id[]` 的快速查询。同步写入 `news_intel_events` 时必须同事务更新该表；旧库首次查询会一次性 backfill 并写入 meta 标记，后续不得在详情接口中通过全库 `list_events` 过滤同股新闻。

SQLite 默认路径：`runtime/xiaoxie3.sqlite3`。

## API 行为

- `/api/news/timeline` 保持旧 schema，直接返回结构化 `NewsEvent` 列表，用于兼容旧页面、任务和审计。
- `/api/news/radar` 返回 `summary/topics/events/llm_status/source_status/source_state/source_message`；支持 `sort=smart|latest` 和 `q` 统一搜索。
- `/api/news/events/{event_id}` 返回单条事件、所属主题和 `related_events`；`related_events` 必须通过 `news_intel_event_targets` 索引查询同股新闻时间线，不应全库扫描。
- `/api/news/events/{event_id}/mark` 持久化 `ignored/starred`。
- `/api/news/sync` 只执行规则同步；任务中心 `news-sync` 也使用该规则-only 链路。
- `/api/news/enrich` 是唯一的新闻 LLM 入口，只能由用户明确操作触发，并跳过已有 LLM 解读的事件。

## 前端行为

- 顶部显示高优先级事件、风险事件、公告事件、主题聚合、AI 解读状态、最近同步时间；默认智能排序，可切换最新时间流，并提供显式“生成 AI 解读”命令。
- 定时同步仅在新闻页为活动页且浏览器可见时运行，离开新闻页立即清理定时器；自动同步不得使用 `force=true`，也不得调用 LLM。
- 主区显示主题卡；下方保留分页事件流。
- 筛选维度：类型、方向、范围、置信度、优先级、是否显示已忽略；搜索覆盖标题、摘要、代码、板块和受控关键词。
- 首次无数据、筛选无结果、来源失败、缓存回退、同步中和分页失败使用不同状态文案。
- 新闻大卡片和主题卡打开详情；原文链接只打开 `event.url`，不得退化成泛化来源首页。
- 公告集合卡片先按公司/代码聚合，再按 `同股票或公司名 + 归一化标题` 合并同公告；不同渠道抓到的同一公告只显示一个公告节点，并用“合并 N 条来源”提示保留来源证据。
- 情绪颜色：利好红色，中性蓝色，利空绿色，分歧使用独立提示色；外层容器不要用厚重彩色边框。

## 设计边界

- 结构化和聚合可以升级，但 `NewsEvent` 和旧 `/api/news/timeline` 不应破坏兼容。
- LLM 是解读增强层，不是事实源；事实以 `source/url/raw_source/publish_time` 为准。
- 不因 LLM 结论改变原始新闻标题、来源、发布时间和 URL。
- 不把 `.github/` 外部项目引入运行依赖，只吸收设计模式。
- 新闻量增长时优先新增索引表或查询方法，不拆分 SQLite 文件；只有当单库写入锁、备份体积或多业务隔离成为明确瓶颈时，才考虑拆库。个股新闻溯源必须走 `news_intel_event_targets`。
