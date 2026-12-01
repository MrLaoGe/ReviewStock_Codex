---
name: daily-review-report
description: 用于 A 股每日复盘和生成复盘任务：从缓存、API、股票池、盘前计划、盘中笔记、涨停数据、龙虎榜和公告中生成 daily_reviews Markdown。
---

# 每日复盘生成

## 中文功能摘要

- 整合市场、持仓、关注池、盘前预测评估、分时量能和模型学习，生成正式每日复盘。

## 工作流

- 确定目标日期，读取 `data/stock/review_stock_pool.xlsx`、同日盘前计划和盘中笔记。
- 优先读取 `workspace/data/daily_data/YYYY-MM-DD/` 缓存，只补取缺失数据。
- 对当前持有和重点关注股票补齐 5 分钟分时量价，概括早盘、午盘、尾盘量能行为。
- 新增或重构后端复盘取数时，行情、指数、资金流、龙虎榜、公告和新闻优先调用 3.0 统一数据源适配层，不再在新模块中直接拼外部行情接口。
- 3.0 `策略报告` 页面只索引和预览本地报告，后端入口为 `/api/reports/strategy`；复盘报告输出后应落在 `data/workspace/outputs/` 下，供该页面扫描。
- 每日复盘继续作为详细盘后材料；三段式盘后报告由 `strategy-report-workflow` 读取同日证据并输出收盘初版和晚间终版，不覆盖原 `daily_reviews` 文件。
- 构建市场、涨停、龙虎榜、公告、分时量能、持仓、重点关注和持续关注模块。
- 同日盘前计划存在 `## 盘前预测命题` 时，收盘后评估命题，并在复盘内写紧凑的 `## 盘前策略评估`。
- 写入 `workspace/outputs/daily_reviews/YYYY-MM-DD_a_share_review.md`，必要时保存调试明细和衍生摘要。

## 规则

- 遵守 `../_shared/references/base-tags.md`。
- 正式输出只写在当前 3.0 仓库边界内。
- 股票范围只能来自 `data/stock/review_stock_pool.xlsx`；盘中记录、日内 T JSON 和主升候选不得改写复盘股票池模块。
- 不要因为文案变化重复拉取数据，必须先读缓存。
- 复盘正文不得输出 `premarket_plans验证`，有盘前命题时必须输出 `## 盘前策略评估`。
- 当前持有和重点关注必须包含 `## 分时量能复核`，数据缺失时标明缺口口径。
- 持仓模块深于关注表，必须在 `#### 今日数据` 上方包含 `#### 目标策略`。
- 重点关注和持续关注表保留次日优先级，但不放 `支撑证据` 列。
- 数据源失败时说明缺口口径，并在安全时使用统一适配层返回的缓存、回退来源或低置信数据继续。
- 除非用户明确要求选股，否则不输出策略选股章节。
- 使用 RSI/RIS、KDJ、成交量、VP、DT、EMA、LHM 或 VWAP 时，必须读取技术指标手册并标注不可用指标。


## 输入

- 目标日期、3.0 独立股票池、盘前计划、盘中笔记、行情缓存、涨停/龙虎榜/公告数据。

## 输出

- 每日复盘 Markdown、盘前预测评估明细、缓存摘要、策略报告索引可读摘要和必要调试文件。

## 脚本

- `scripts/generate_daily_review.py`：通用复盘入口，支持 `--date`、`--prev-date`、`--force`。
- `scripts/market_data.py`：行情、股票池、缓存和衍生摘要构建器。
- `scripts/review_renderer.py`：持仓、涨停、龙虎榜、公告和选股展示的渲染工具。
- `scripts/api_client.py`：复盘数据请求辅助。

## 参考资料

- `../_shared/references/base-tags.md`
- `references/review-contract.md`
- `references/decision-model-learning.md`
- `references/holding-target-price.md`
- `references/data-contract.md`
- `references/market-emotion.md`
- `../trading-model-library/references/premarket-prediction-model.md`
- `../trading-model-library/references/scoring-and-backtest.md`
- `../_shared/references/technical-indicator-playbook.md`
- `../daily-analysis-pipeline/references/daily-stock-analysis-pattern.md`

## 依赖

- `../strategy-report-workflow/SKILL.md`
- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于收盘后复盘、补生成复盘、验证盘前预测、沉淀盘中案例和支撑 3.0 策略报告索引；不用于自动买卖命令或临时选股，除非用户明确要求。

## 资产治理字段

- id: daily-review-report
- name: daily-review-report
- title: 每日复盘生成
- summary: 整合市场、持仓、关注池、盘前预测评估、分时量能和模型学习，生成正式每日复盘。
- purpose: 用于 A 股每日复盘和生成复盘任务：从缓存、API、股票池、盘前计划、盘中笔记、涨停数据、龙虎榜和公告中生成 daily_reviews Markdown。
- category: 复盘生成
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: daily-review-report/scripts/api_client.py; daily-review-report/scripts/generate_daily_review.py; daily-review-report/scripts/market_data.py; daily-review-report/scripts/review_renderer.py
- documents: daily-review-report/references/data-contract.md; daily-review-report/references/decision-model-learning.md; daily-review-report/references/holding-target-price.md; daily-review-report/references/market-emotion.md; daily-review-report/references/review-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 复盘生成, needs-review
- maintainerNotes: needs-review

