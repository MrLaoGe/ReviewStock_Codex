---
name: market-event-calendar
description: 维护小蟹 3.0 独立“近期大事件”日历及其网页模块。用于收集、核验、新增、改期、延期、完成、取消国内重要市场事件；严格分离已确认事实、未确认市场线索和已结束事件；或修改事件数据、API、前端展示、校验脚本与测试时使用。
---

# 市场事件日历

## 中文功能摘要

维护近期大事件的确认、流言和已结束三分组，以及可追溯的来源核验、生命周期与网页展示。

## 输入

- `references/event-policy.md`、`references/calendar-contract.md`、`data/market_events/major_events.json` 和 `data/market_events/source_watchlist.json`。
- 政府、监管、交易所、主办方、央企、上市公司和重点产业公司的直达公开信息。
- 可追溯的权威交叉信息或未确认市场线索，以及相关 API、页面和测试实现。

## 输出

- 更新后的 `data/market_events/major_events.json`、长期监控表、`runtime/market_events/latest_candidates.json` 及按日归档候选快照。
- `/api/market-events` 的进行中已确认、市场流言和已结束三分组响应。
- 与接口一致的网页“近期大事件”模块、测试和资产注册表记录。

## 依赖

- `references/event-policy.md`：事件准入、来源分级、日期精度与生命周期规则。
- `references/calendar-contract.md`：JSON 字段、API 三分组和前后端实现边界。
- `../news-intelligence/SKILL.md`：新闻检索和来源核验支持。

## 适用场景

- 每日核验未来重要市场事件，处理新增、改期、延期、完成、取消和流言升级。
- 排查事件重复、日期精度、来源质量或三分组展示异常。
- 修改市场事件数据、API、前端页面、校验脚本或测试。

## 工作流

1. 先读取政策、技术契约和事件主表，查重并确认现有状态。
2. 优先核验政府、监管、交易所、主办方、央企、上市公司及重点产业公司的直达公开信息；对商业航天检查公司任务准备、试验、正式发射和结果公告。
3. 为同一主体复用原事件 ID；仅在未确认的日期、参数、参与方或结果属于不同主张时新增关联流言记录。
4. 先运行 `refresh_market_events.py`：它抓取财联社和东方财富快讯，按长期监控对象归集为候选线索；候选不会自动成为已确认消息。
5. 仅将官方或高置信交叉核验的主体事实写为 `verification_status=confirmed` 和 `certainty=official/high`。
6. 将可追溯但未获确认的高关注线索写为 `verification_status=rumor`、`status=pending`、`certainty=medium/low`；明确来源性质和未确认范围。
7. 只使用来源明确披露的日期：精确日期为 `exact`，时间范围为 `window`，没有可靠日期为 `tbd`。不得猜测日期。
8. 对改期、延期、完成或取消更新原记录；完成事件由 API 归入“已结束”，而不是“已确认消息”。
9. 更新顶层 `updated_at`，并在事实核验或状态变化时更新该记录的 `verified_at`。超过 7 天未续核的进行中事件会在页面显式提示。

## 内容约束

- 每条记录都必须有 HTTPS 直达来源、来源发布日期和 `verified_at`。
- `expected_impact` 只描述传导路径；`watch_points` 只写可验证节点；`risk_note` 明确未确认或未兑现部分。
- 已确认主体的关联流言必须填写 `related_event_id` 与合适的 `claim_type`；不得将同一未来事项同时放入已确认和流言分组。
- 不写无条件买卖建议，也不写入盘前、盘中或盘后报告。

## 网页与接口变更

- 后端契约、加载逻辑、前端类型、前端标签页和后端测试必须同步修改。
- API 分为进行中已确认、市场流言和已结束三组；完成事件保留期由 `maintenance.retain_completed_days` 控制。
- 兼容短暂前后端版本不一致：前端对新增可选字段提供安全空值回退，但不得把流言回退到已确认。

## 验证

```powershell
python data/skills/current/market-event-calendar/scripts/manage_market_events.py
python data/skills/current/market-event-calendar/scripts/refresh_market_events.py
python -m unittest apps.backend.tests.test_market_events
Push-Location apps/frontend
npm.cmd run build
Pop-Location
python data/skills/current/_shared/scripts/govern_skill_assets.py
python data/skills/current/_shared/scripts/verify.py --repository
```

## 资源

- `references/event-policy.md`：核验与录入政策。
- `references/calendar-contract.md`：持久化数据、API 响应和网页实现契约。
- `scripts/manage_market_events.py`：事件表结构、枚举和关联关系校验。
- `scripts/refresh_market_events.py`：运行独立候选采集与续核快照；数据源为财联社电报和东方财富快讯，长期监控对象由 `source_watchlist.json` 控制。

## 资产治理字段

- id: market-event-calendar
- name: market-event-calendar
- title: 市场事件日历
- summary: 维护近期大事件的确认、流言和已结束三分组，以及可追溯的来源核验、生命周期与网页展示。
- purpose: 维护小蟹 3.0 独立“近期大事件”日历及其网页模块。用于收集、核验、新增、改期、延期、完成、取消国内重要市场事件；严格分离已确认事实、未确认市场线索和已结束事件；或修改事件数据、API、前端展示、校验脚本与测试时使用。
- category: 市场事件
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: market-event-calendar/scripts/manage_market_events.py; market-event-calendar/scripts/refresh_market_events.py
- documents: market-event-calendar/references/calendar-contract.md; market-event-calendar/references/event-policy.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: market-event, calendar, verification, confirmed, rumor, linked-claim, high-attention, web-module
- maintainerNotes: 已确认事实与未确认流言必须隔离；高关注流言可关联已确认主体，但不得进入正式报告或被改写为确定事实。

