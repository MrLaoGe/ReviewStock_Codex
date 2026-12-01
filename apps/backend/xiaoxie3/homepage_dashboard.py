from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .contracts import (
    HomepageAlertSummary,
    HomepageDashboardSummary,
    HomepageDailyPlanSummary,
    HomepageMarketStatusSummary,
    HomepageWatchlistItem,
    HomepageWatchlistSummary,
    MarketMonitorOverview,
)
from .data_sources import get_data_source_router
from .homepage_cache import get_or_build
from .market_monitor import get_market_monitor_overview
from .news_radar import get_news_radar
from .repository import WorkbenchRepository


def _safe_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _safe_int(value: object) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _as_record(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _trading_phase(now: datetime | None = None) -> str:
    current = now or datetime.now()
    hm = current.hour * 100 + current.minute
    if hm < 915:
        return "盘前准备"
    if hm < 1131:
        return "早盘交易"
    if hm < 1300:
        return "午间观察"
    if hm < 1501:
        return "午后交易"
    if hm < 1900:
        return "收盘复盘"
    return "晚间整理"


def _market_pulse(emotion_score: int | None, emotion_delta: int | None, advance: int | None, decline: int | None) -> str:
    if emotion_score is None or advance is None or decline is None:
        return "数据待补齐"
    breadth_bias = advance - decline
    if emotion_score >= 65 and breadth_bias > 300:
        return "强势推进"
    if emotion_score >= 50 and (emotion_delta or 0) >= 0 and breadth_bias > -100:
        return "分歧修复"
    if emotion_score < 35 and breadth_bias < -300:
        return "退潮防守"
    if (emotion_delta or 0) < 0 and breadth_bias < 0:
        return "情绪走弱"
    return "震荡观察"


def _market_status_summary(overview: MarketMonitorOverview | None = None) -> HomepageMarketStatusSummary:
    overview = overview or get_market_monitor_overview()
    breadth = _as_record(overview.breadth)
    emotion = _as_record(overview.emotion_summary)
    latest = _as_record(emotion.get("composite_latest")) or _as_record(emotion.get("latest"))
    previous = _as_record(emotion.get("composite_previous"))
    emotion_score = _safe_int(latest.get("score"))
    previous_score = _safe_int(previous.get("score"))
    emotion_delta = emotion_score - previous_score if emotion_score is not None and previous_score is not None else None
    index_up_count = sum(1 for item in overview.indexes if (item.change_pct or 0) > 0)
    index_down_count = sum(1 for item in overview.indexes if (item.change_pct or 0) < 0)
    index_flat_count = max(len(overview.indexes) - index_up_count - index_down_count, 0)
    advance_count = _safe_int(breadth.get("advance_count"))
    decline_count = _safe_int(breadth.get("decline_count"))
    return HomepageMarketStatusSummary(
        trading_phase=_trading_phase(),
        market_pulse=_market_pulse(emotion_score, emotion_delta, advance_count, decline_count),
        index_up_count=index_up_count,
        index_down_count=index_down_count,
        index_flat_count=index_flat_count,
        emotion_score=emotion_score,
        emotion_delta=emotion_delta,
        turnover_amount=_safe_float(breadth.get("turnover_amount")),
        updated_at=overview.updated_at,
    )


def _notification_alerts() -> list[HomepageAlertSummary]:
    rows = WorkbenchRepository().list_notifications(limit=3, include_acknowledged=False)
    alerts: list[HomepageAlertSummary] = []
    for row in rows:
        alerts.append(
            HomepageAlertSummary(
                id=f"notification-{row.id or row.created_at.isoformat()}",
                type=row.category or "系统提醒",
                priority=row.priority,
                title=row.title,
                target=row.code or "",
                trigger_time=row.created_at.isoformat(),
                reason=row.body or row.reason or "",
                status=row.action_level,
                tick_signal="待接入",
                order_book_signal="待接入",
                seal_signal="待接入",
            )
        )
    return alerts


def _news_alerts() -> list[HomepageAlertSummary]:
    radar = get_news_radar(limit=6, offset=0, force_no_sync=True)
    alerts: list[HomepageAlertSummary] = []
    for event in radar.events:
        score = event.insight.priority_score if event.insight else 0
        if score < 65:
            continue
        alerts.append(
            HomepageAlertSummary(
                id=f"news-{event.id}",
                type=event.type,
                priority="高" if score >= 80 else "中",
                title=event.title,
                target=(event.related_codes[0] if event.related_codes else event.related_sectors[0] if event.related_sectors else event.scope),
                trigger_time=event.publish_time,
                reason=(event.insight.investor_note if event.insight and event.insight.investor_note else event.summary)[:120],
                status=event.sentiment,
                tick_signal="待接入",
                order_book_signal="待接入",
                seal_signal="待接入",
            )
        )
        if len(alerts) >= 3:
            break
    return alerts


def _synthetic_alerts(summary: HomepageMarketStatusSummary) -> list[HomepageAlertSummary]:
    alerts: list[HomepageAlertSummary] = []
    if summary.emotion_delta is not None and summary.emotion_delta <= -8:
        alerts.append(
            HomepageAlertSummary(
                id="synthetic-emotion-down",
                type="市场异动",
                priority="高",
                title="综合情绪明显回落",
                target="全市场",
                trigger_time=summary.updated_at.isoformat(),
                reason=f"情绪值回落 {summary.emotion_delta} 点，当前处于 {summary.market_pulse}。",
                status="关注",
                tick_signal="待接入",
                order_book_signal="待接入",
                seal_signal="待接入",
            )
        )
    if summary.index_down_count >= max(summary.index_up_count + 2, 4):
        alerts.append(
            HomepageAlertSummary(
                id="synthetic-index-pressure",
                type="指数异动",
                priority="中",
                title="主要指数偏弱",
                target="指数群",
                trigger_time=summary.updated_at.isoformat(),
                reason=f"下跌指数 {summary.index_down_count} 个，上涨指数 {summary.index_up_count} 个。",
                status="观察",
                tick_signal="待接入",
                order_book_signal="待接入",
                seal_signal="待接入",
            )
        )
    return alerts


def _top_alerts_summary(summary: HomepageMarketStatusSummary) -> list[HomepageAlertSummary]:
    alerts = _notification_alerts()
    if len(alerts) < 3:
        alerts.extend(_news_alerts())
    if len(alerts) < 3:
        alerts.extend(_synthetic_alerts(summary))
    seen: set[str] = set()
    unique: list[HomepageAlertSummary] = []
    for item in alerts:
        if item.id in seen:
            continue
        seen.add(item.id)
        unique.append(item)
        if len(unique) >= 3:
            break
    return unique


def _watchlist_summary() -> HomepageWatchlistSummary:
    router = get_data_source_router()
    result = router.get("stock_pool")
    rows = result.data if isinstance(result.data, list) else []
    filtered_rows = [row for row in rows if isinstance(row, dict) and str(row.get("code") or "").strip()]
    seen_codes: set[str] = set()
    candidates: list[dict[str, object]] = []
    position_count = 0
    watch_count = 0
    for row in filtered_rows:
        code = str(row.get("code") or "").strip()
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        pool = str(row.get("pool") or row.get("sheet") or "观察池")
        is_position = any(keyword in pool for keyword in ("持仓", "仓位", "账户"))
        position_count += 1 if is_position else 0
        watch_count += 0 if is_position else 1
        candidates.append(row)
        if len(candidates) >= 6:
            break

    with ThreadPoolExecutor(max_workers=min(max(len(candidates), 1), 6)) as executor:
        quote_results = list(executor.map(lambda row: router.get("realtime_quotes", {"code": str(row.get("code") or "").strip()}), candidates))

    items: list[HomepageWatchlistItem] = []
    triggered_count = 0
    for row, quote in zip(candidates, quote_results, strict=False):
        code = str(row.get("code") or "").strip()
        pool = str(row.get("pool") or row.get("sheet") or "观察池")
        data = _as_record(quote.data)
        change_pct = _safe_float(data.get("change_pct"))
        if change_pct is None:
            intraday_bias = "待接入"
            trigger_status = "待观察"
        elif change_pct >= 3:
            intraday_bias = "走强"
            trigger_status = "异动触发"
            triggered_count += 1
        elif change_pct <= -3:
            intraday_bias = "转弱"
            trigger_status = "风险关注"
            triggered_count += 1
        elif change_pct >= 0:
            intraday_bias = "偏强震荡"
            trigger_status = "跟踪中"
        else:
            intraday_bias = "偏弱震荡"
            trigger_status = "观察中"
        items.append(
            HomepageWatchlistItem(
                code=code,
                name=str(row.get("name") or code),
                pool=pool,
                latest=_safe_float(data.get("latest")),
                change_pct=change_pct,
                intraday_bias=intraday_bias,
                trigger_status=trigger_status,
                note=str(row.get("notes") or row.get("raw") or "")[:80],
                has_abnormal_tick=False,
                has_orderbook_shift=False,
                has_big_order=False,
            )
        )
    return HomepageWatchlistSummary(
        position_count=position_count,
        watch_count=watch_count,
        triggered_count=triggered_count,
        pending_l2_count=len(items),
        items=items,
    )


def _daily_plan_summary() -> HomepageDailyPlanSummary:
    return HomepageDailyPlanSummary(
        focus_label="今日跟踪",
        highlights=["查看市场监控与资金流状态", "跟踪新闻时报高优先级线索", "收盘后进入复盘链路核对信号"],
        pending_items=["分时成交监控待接入", "盘口挂单监控待接入", "盘中异常规则待补充"],
    )


def _build_homepage_dashboard_summary() -> HomepageDashboardSummary:
    overview = get_market_monitor_overview()
    market_summary = _market_status_summary(overview)
    return HomepageDashboardSummary(
        market_status_summary=market_summary,
        top_alerts_summary=_top_alerts_summary(market_summary),
        watchlist_summary=_watchlist_summary(),
        daily_plan_summary=_daily_plan_summary(),
    )


def get_homepage_dashboard_summary() -> HomepageDashboardSummary:
    return get_or_build("homepage_dashboard_summary", 5, _build_homepage_dashboard_summary)
