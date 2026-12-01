# 市场事件数据与接口契约

## 正式资产

| 用途 | 路径 |
| --- | --- |
| 事件主表 | `data/market_events/major_events.json` |
| 长期监控对象 | `data/market_events/source_watchlist.json` |
| 自动候选快照 | `runtime/market_events/latest_candidates.json` |
| 候选归档 | `runtime/market_events/history/YYYY-MM-DD/HH-MM-SS.json` |
| 后端加载与分组 | `apps/backend/xiaoxie3/market_events.py` |
| API 模型 | `apps/backend/xiaoxie3/contracts.py` |
| API 路由 | `apps/backend/xiaoxie3/app.py` 的 `/api/market-events` |
| 前端类型与页面 | `apps/frontend/src/api.ts`、`apps/frontend/src/App.tsx` |
| 后端测试 | `apps/backend/tests/test_market_events.py` |

## JSON 根结构

```json
{
  "schema_version": "1.1.0",
  "updated_at": "ISO-8601+08:00",
  "maintenance": {
    "timezone": "Asia/Shanghai",
    "display_horizon_days": 180,
    "retain_completed_days": 30
  },
  "events": []
}
```

## 事件记录

| 字段组 | 必填字段 |
| --- | --- |
| 标识 | `id`、`title`、`category`、`event_type` |
| 日期 | `date_start`、`date_end`、`date_precision`、`display_date` |
| 状态 | `status`、`verification_status`、`certainty`、`importance` |
| 影响 | `affected_sectors`、`expected_impact`、`watch_points`、`risk_note` |
| 来源 | `source_name`、`source_url`、`source_published_at`、`verified_at` |

可选的关联字段是 `claim_type` 与 `related_event_id`。`tbd` 必须使用空日期；`exact` 和 `window` 必须同时提供 `date_start`、`date_end`。

## API 分组

`GET /api/market-events` 返回：

| 字段 | 条件 | 页面标签 |
| --- | --- | --- |
| `confirmed` | `verification_status=confirmed` 且不是 `status=completed` | 已确认消息 |
| `rumors` | `verification_status=rumor`、`status=pending` | 市场流言（未确认） |
| `completed` | `status=completed` 且仍在保留期内 | 已结束 |

响应同时返回 `confirmed_count`、`rumor_count`、`completed_count`。完成事件按完成日期倒序；进行中已确认和流言按日期与重要性排序。`cancelled` 不进入三组。

所有组都受未来展示周期限制；已结束事件只保留最近 `retain_completed_days` 天。没有日期的记录在 `verified_at` 超过 30 天后不展示。

响应 `maintenance` 同时披露自动续核时间、候选数、来源状态和超过 7 天未续核的进行中记录数。候选记录以 `rumor` 合并展示，且只能来自带 URL 的公开新闻；不会持久化成确认事实。调用方传入测试或回放的自定义事件表路径时，不合并运行时候选，以确保历史回放可复现。

## 变更清单

修改数据分组或生命周期时，同步更新：

1. `MarketEventCalendarResponse`。
2. `load_market_event_calendar`。
3. `MarketEventCalendarResponse` 前端类型和 `MarketEventCalendar` 标签页。
4. `apps/backend/tests/test_market_events.py`。
5. 本文件、`SKILL.md` 与资产注册表。
