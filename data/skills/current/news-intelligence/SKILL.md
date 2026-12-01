---
name: news-intelligence
description: 用于小蟹 3.0 新闻情报雷达：维护财联社电报和东方财富公告来源，同步结构化 NewsEvent，SQLite 入库去重，实体映射，确定性评分，主题聚合，LLM 文字解读，忽略标星，智能排序、搜索、分页展示和失败回退。Use when updating the news board, news data sources, news LLM reading, news sync task, or premarket news inputs.
---

# 新闻情报雷达

## 核心目标

- 把新闻快讯、公告和后续扩展数据源整理为可筛选、可追踪来源、可入库去重、可被投资者快速解读的新闻情报事件。
- 正式链路以 3.0 `DataSourceRouter` 为唯一取数入口，前端和任务脚本不得绕过路由直接拼外部新闻接口。
- 当前正式来源收窄为财联社电报和东方财富公告；东方财富快讯、同花顺7x24快讯暂不进入正式抓取链路。
- 排序分、风险分、催化分和可操作性由确定性规则产生；自动同步只运行规则分析，OpenAI-compatible LLM 仅在用户明确点击“生成 AI 解读”后调用。
- 新闻只服务复盘、盘前策略、盘中观察和纪律训练，不输出自动交易命令或无条件买卖建议。

## 必读引用

- 需要改后端契约、数据库、API 或前端字段时，读取 `references/architecture.md`。
- 需要新增新闻源、维护公告源、排查缓存/同步/回退时，读取 `references/sources-and-sync.md`。
- 需要配置、测试或调整 LLM 解读时，先读取 `../llm-integration/SKILL.md`，再读取新闻消费方说明 `references/llm-reading.md`。
- 需要运行任务、验证链路、排查故障或交接维护时，读取 `references/maintenance-runbook.md`。
- 新闻作为盘前策略输入时，同时读取 `../premarket-trading-plan/references/news-scope.md`。
- 新闻源和数据审计口径变化时，同时读取 `../zhitu-market-data/references/data-source-map.md`。

## 工作流

1. 通过 `DataSourceRouter` 读取 `news` 和 `announcements`。
2. 在 `news_intelligence.py` 归一化为 `NewsEvent`，按标题、URL、发布时间生成稳定 ID 和去重键。
3. 在 `news_store.py` 写入 SQLite 表 `news_intel_events`、`news_intel_insights`、`news_intel_topics`，并同步维护 `news_intel_event_targets` 个股新闻倒排索引。
4. 在 `news_entities.py` 使用数据源层已有的全 A 热力图快照补充股票代码、行业板块和受控业务关键词。
5. 在 `news_radar.py` 确定性计算来源等级、新鲜度、风险/催化/优先级分，按股票、板块、事件类型聚合主题。
6. 自动同步以 `use_llm=false` 写入规则解读；用户调用 `/api/news/enrich` 后，`news_llm.py` 才尝试增强文字字段。缺配置、超时、HTTP 异常、非 JSON 或字段校验失败时保留规则结果，LLM 不得覆盖规则分数。
6. 前端新闻时报读取 `/api/news/radar`，旧任务和审计入口保留 `/api/news/timeline`。
7. 同步任务继续写入 `runtime/news/latest.json` 和日期归档，SQLite 是情报雷达的主持久层。

## 核心接口

- `GET /api/news/timeline`：兼容旧页面和旧任务的结构化事件流。
- `GET /api/news/radar`：新闻情报雷达摘要、主题、SQL 分页事件、智能/最新排序、统一搜索和来源状态。
- `GET /api/news/events/{event_id}`：单条新闻完整解读和所属主题。
- `PATCH /api/news/events/{event_id}/mark`：忽略、取消忽略、标星。
- `POST /api/news/sync`：规则-only 同步、入库和聚合，不调用 LLM。
- `POST /api/news/enrich`：用户明确触发 AI 文字解读，最多处理配置允许的候选数量。
- `GET /api/data-sources/news`、`GET /api/data-sources/announcements`：原始来源审计入口。

## 维护规则

- 不保存、不输出 token、API Key 或大篇幅新闻正文；`config.local.json` 和 `token.json` 保持本机私有。
- 用户可调配置统一写入 `config/config.local.json`；新闻同步间隔和高/中优先级阈值位于 `news` 节点，LLM 条数、并发、中转站地址或模型名位于 `llm` 节点。
- 新闻页面定时器只允许在新闻页为当前活动页且浏览器可见时运行；自动任务、脚本和定时器不得传入 `use_llm=true`。
- 官方公告和政策源优先级高于财经快讯；快讯未验证前不得升级为确定结论。
- 低置信度、过期缓存和 LLM 失败内容必须带状态，不得包装成确定判断。
- `.github/` 下外部项目只作为设计参考，不成为正式运行依赖。
- 修改实体映射或评分后先运行 `reindex_news_events.py --dry-run`，确认分布后再执行 `news-reindex`；新闻链路还要运行后端单测、`news-sync`、Skill 校验和前端构建。
- 个股新闻溯源和详情时间线必须走 `news_intel_event_targets`，不得在详情接口里全库 `list_events` 后按代码过滤；旧库首次使用索引时允许一次性 backfill，后续同步必须增量维护索引。

## 中文功能摘要

把财联社电报和东方财富公告整理为新闻情报雷达，提供结构化事件流、SQLite 入库去重、股票/板块/关键词映射、个股倒排索引、确定性评分、主题聚合、LLM 文字解读、智能排序、统一搜索、忽略标星、分页展示和失败回退。

## 输入

- `GET /api/data-sources/news`：财联社电报的统一路由结果。
- `GET /api/data-sources/announcements`：东方财富公告池的统一路由结果。
- `llm-integration` Skill 管理的共享 LLM 配置、调用契约和安全边界。
- `config/config.local.json` 的 `llm`、`news` 等用户长期配置节点；`XIAOXIE3_LLM_*` 只作临时覆盖。
- `runtime/news/latest.json`、`runtime/data_sources/**/latest.json` 等本地快照。
- `runtime/xiaoxie3.sqlite3` 中的新闻情报表。

## 输出

- `/api/news/timeline`：兼容旧页面和任务的结构化 `NewsEvent` 列表。
- `/api/news/radar`：雷达摘要、主题聚合、分页事件、LLM 状态和来源状态。
- `/api/news/events/{event_id}`：单条事件详情、解读和所属主题。
- `/api/news/events/{event_id}/mark`：忽略、取消忽略、标星状态。
- `runtime/news/latest.json` 和 `runtime/news/history/YYYY-MM-DD/HH-MM-SS.json`。
- `news_intel_events`、`news_intel_insights`、`news_intel_topics`、`news_intel_event_targets` SQLite 记录。

## 依赖

- 后端：`news_intelligence.py`、`news_entities.py`、`news_store.py`、`news_radar.py`、`news_reindex.py`、`news_llm.py`、`contracts.py`、`database.py`、`data_sources/`。
- 前端：`apps/frontend/src/App.tsx`、`apps/frontend/src/api.ts`、`apps/frontend/src/styles.css`。
- 任务：`news-intelligence/scripts/sync_news_events.py`、`reindex_news_events.py`，以及任务清单中的 `news-sync`、`news-reindex`。
- 共享文档：`llm-integration/SKILL.md`、`zhitu-market-data/references/data-source-map.md`、`premarket-trading-plan/references/news-scope.md`。

## 适用场景

- 隔夜信息收集、盘中信息刷新、晚间数据补拉。
- 新闻时报/新闻情报雷达页面维护。
- 公告风险排查、题材催化梳理、海外映射和资金机构新闻跟踪。
- 盘前策略、策略报告、纪律训练中的新闻输入。
- 新增新闻源、调整 LLM 解读、排查同步失败或缓存回退。

## 资产治理字段

- id: news-intelligence
- name: news-intelligence
- title: 新闻情报雷达
- summary: 把财联社电报和东方财富公告整理为新闻情报雷达，提供结构化事件流、SQLite 入库去重、股票/板块/关键词映射、个股倒排索引、确定性评分、主题聚合、LLM 文字解读、智能排序、统一搜索、忽略标星、分页展示和失败回退。
- purpose: 用于小蟹 3.0 新闻情报雷达：维护财联社电报和东方财富公告来源，同步结构化 NewsEvent，SQLite 入库去重，实体映射，确定性评分，主题聚合，LLM 文字解读，忽略标星，智能排序、搜索、分页展示和失败回退。Use when updating the news board, news data sources, news LLM reading, news sync task, or premarket news inputs.
- category: 数据情报
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: news-intelligence/scripts/reindex_news_events.py; news-intelligence/scripts/sync_news_events.py
- documents: news-intelligence/references/architecture.md; news-intelligence/references/llm-reading.md; news-intelligence/references/maintenance-runbook.md; news-intelligence/references/sources-and-sync.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: news, intelligence, radar, sqlite, llm, fallback, cailianshe, eastmoney
- maintainerNotes: 不接入自动交易，不输出无条件买卖建议；LLM 可增强解读但不得覆盖来源事实。

