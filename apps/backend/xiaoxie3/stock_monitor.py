from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from threading import RLock
from typing import Any

from .contracts import (
    ActionLevel,
    NotificationItem,
    Priority,
    StockMonitorAlert,
    StockMonitorCreate,
    StockMonitorItem,
    StockMonitorResponse,
    StockMonitorUpdate,
)
from .data_sources import DataSourcePolicy, get_data_source_router
from .database import NotificationModel, StockMonitorAlertModel, StockMonitorModel, get_session
from .notifications import create_notification


OWNER_KEY = "local"
MAX_MONITORS = 30
ALERT_RETENTION_DAYS = 30
PAIR_FIELD_LABELS = {
    "open_price": "开盘价",
    "high_price": "最高价",
    "low_price": "最低价",
    "latest": "最新价",
}
PAIR_FIELDS = tuple(PAIR_FIELD_LABELS)
_REFRESH_LOCK = RLock()
logger = logging.getLogger(__name__)


def normalize_stock_code(value: str) -> str:
    code = re.sub(r"\D", "", str(value or ""))[-6:]
    if not re.fullmatch(r"[03648]\d{5}", code):
        raise ValueError("请输入有效的六位沪深A股代码")
    return code


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _change_percent(quote: dict[str, Any], latest: float | None) -> float | None:
    """Read a daily change percentage without treating a flat 0% as missing."""
    for key in ("change_pct", "pct_chg", "pc", "change_percent"):
        try:
            value = float(quote.get(key))
        except (TypeError, ValueError):
            continue
        if value == value and abs(value) != float("inf"):
            return round(value, 2)
    previous_close = next(
        (_number(quote.get(key)) for key in ("previous_close", "pre_close", "yc", "yclose") if _number(quote.get(key)) is not None),
        None,
    )
    if latest is None or previous_close is None:
        return None
    return round((latest / previous_close - 1) * 100, 2)


def _price_text(value: Any) -> str | None:
    number = _number(value)
    if number is None:
        return None
    try:
        decimal_value = Decimal(str(number)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return f"{decimal_value:.2f}"


def is_pair_number(value: Any) -> bool:
    """Match repeated decimals or an integer's last two digits repeated after the dot."""
    text = _price_text(value)
    if not text:
        return False
    integer_part, fraction_part = text.split(".", 1)
    if fraction_part[0] == fraction_part[1]:
        return True
    return len(integer_part) >= 2 and integer_part[-2:] == fraction_part


def _json_dict(value: str | None) -> dict[str, Any]:
    try:
        payload = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _json_list(value: str | None) -> list[str]:
    try:
        payload = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [str(item) for item in payload if item]


def _quote_payload(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    quote = data.get("quote")
    return quote if isinstance(quote, dict) else data


def _row_date(row: dict[str, Any]) -> str:
    value = str(row.get("time") or row.get("trade_date") or "")
    return value[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", value) else ""


def _trade_date(quote: dict[str, Any], minute_rows: list[dict[str, Any]]) -> str:
    quote_date = str(quote.get("trade_date") or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", quote_date):
        return quote_date
    row_dates = [_row_date(row) for row in minute_rows if _row_date(row)]
    return row_dates[0] if row_dates else date.today().isoformat()


def _is_usable(result: Any) -> bool:
    return str(getattr(result, "status", "")) in {"可用", "部分可用", "回退"}


def _snapshot_from_stored(row: StockMonitorModel, status: str, warnings: list[str]) -> dict[str, Any]:
    snapshot = _json_dict(row.last_snapshot_json)
    snapshot.update({
        "data_status": status or row.last_data_status or "不可用",
        "source": row.last_source,
        "updated_at": row.last_success_at or row.updated_at or datetime.now(),
        "warnings": [*snapshot.get("warnings", []), *warnings],
    })
    return snapshot


def _distance(latest: float | None, target: float | None, direction: str) -> tuple[float | None, float | None]:
    if latest is None or target is None or target <= 0:
        return None, None
    difference = target - latest if direction == "pressure" else latest - target
    return round(difference, 2), round(difference / target * 100, 2)


def _threshold_status(latest: float | None, target: float | None, direction: str) -> str:
    if target is None:
        return "未设置"
    if latest is None:
        return "等待行情"
    if direction == "pressure":
        return "已突破" if latest >= target else "未突破"
    return "已跌破" if latest <= target else "未跌破"


def _calculate_pair_fields(snapshot: dict[str, Any]) -> list[str]:
    fields = [field for field in PAIR_FIELDS if is_pair_number(snapshot.get(field))]
    if "open_price" in fields:
        # Opening price is the canonical display whenever it is also a pair
        # number; do not report the intraday extremes alongside it.
        return ["open_price"]
    return fields


def _previous_close(quote: dict[str, Any], latest: float | None, change_pct: float | None) -> float | None:
    for key in ("previous_close", "pre_close", "yc", "yclose"):
        value = _number(quote.get(key))
        if value is not None:
            return value
    if latest is None or change_pct is None or 1 + change_pct / 100 <= 0:
        return None
    return round(latest / (1 + change_pct / 100), 4)


def _augment_intraday_rows(router: Any, code: str, minute_result: Any, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Use the higher-resolution public feed to avoid losing a brief intraday extreme."""
    source = str(getattr(minute_result, "source", "") or "")
    if "同花顺" not in source:
        return rows, source
    provider = getattr(router, "eastmoney", None)
    if provider is None or not hasattr(provider, "trends_5m"):
        return rows, source
    try:
        eastmoney_rows, _cached, _age, _raw = provider.trends_5m(code)
    except Exception as exc:
        logger.warning("个股监控东方财富日内高低点校核失败 %s: %s", code, exc)
        return rows, source
    if not eastmoney_rows:
        return rows, source
    return [*rows, *[item for item in eastmoney_rows if isinstance(item, dict)]], f"{source} + 东方财富日内校核"


def _base_item(row: StockMonitorModel, snapshot: dict[str, Any] | None = None) -> StockMonitorItem:
    snapshot = snapshot or _json_dict(row.last_snapshot_json)
    pressure_distance, pressure_distance_pct = _distance(snapshot.get("latest"), row.pressure_price, "pressure")
    stop_distance, stop_distance_pct = _distance(snapshot.get("latest"), row.stop_price, "stop")
    return StockMonitorItem(
        id=row.id,
        code=row.code,
        name=row.name,
        tag=row.tag or "",
        pressure_price=row.pressure_price,
        stop_price=row.stop_price,
        enabled=row.enabled,
        latest=snapshot.get("latest"),
        previous_close=snapshot.get("previous_close"),
        open_price=snapshot.get("open_price"),
        high_price=snapshot.get("high_price"),
        low_price=snapshot.get("low_price"),
        change_pct=snapshot.get("change_pct"),
        distance_to_pressure=pressure_distance,
        distance_to_pressure_pct=pressure_distance_pct,
        distance_to_stop=stop_distance,
        distance_to_stop_pct=stop_distance_pct,
        pressure_status=snapshot.get("pressure_status") or _threshold_status(snapshot.get("latest"), row.pressure_price, "pressure"),
        stop_status=snapshot.get("stop_status") or _threshold_status(snapshot.get("latest"), row.stop_price, "stop"),
        pair_status="" if not snapshot.get("pair_fields") else "已发现对子数",
        pair_fields=snapshot.get("pair_fields") or [],
        data_status=snapshot.get("data_status") or row.last_data_status or "不可用",
        source=snapshot.get("source") or row.last_source,
        updated_at=snapshot.get("updated_at") or row.updated_at,
        warnings=snapshot.get("warnings") or [],
    )


def _alert(row: StockMonitorModel, alert_type: str, trigger_field: str, trigger_basis: str, trigger_price: float | None, message: str) -> tuple[StockMonitorAlertModel, NotificationItem]:
    field_label = PAIR_FIELD_LABELS.get(trigger_field, trigger_field)
    title = {
        "突破压力位": f"{row.name or row.code} 突破压力位",
        "跌破支撑位": f"{row.name or row.code} 跌破支撑位",
        "跌破止损位": f"{row.name or row.code} 跌破止损位",
        "对子数提醒": f"{row.name or row.code} 出现对子数",
    }[alert_type]
    full_message = f"{field_label}{message}" if alert_type == "对子数提醒" else message
    model = StockMonitorAlertModel(
        monitor_id=row.id,
        owner_key=OWNER_KEY,
        code=row.code,
        name=row.name,
        alert_type=alert_type,
        trigger_field=trigger_field,
        trigger_basis=trigger_basis,
        trigger_price=trigger_price,
        title=title,
        message=full_message,
        created_at=datetime.now(),
    )
    notification = NotificationItem(
        priority=Priority.high if alert_type in {"突破压力位", "跌破支撑位", "跌破止损位"} else Priority.medium,
        category="个股监控",
        title=title,
        body=full_message,
        code=row.code,
        action_level=ActionLevel.retreat if alert_type in {"跌破支撑位", "跌破止损位"} else ActionLevel.wait,
        reason="用户设置的个股监控条件触发",
    )
    return model, notification


def _fetch_snapshot(row: StockMonitorModel) -> tuple[dict[str, Any], list[tuple[str, str, str, float | None, str]]]:
    router = get_data_source_router()
    quote_result = router.get("realtime_quotes", {"code": row.code}, DataSourcePolicy(ttl_seconds=10))
    quote = _quote_payload(quote_result.data)
    latest = _number(quote.get("latest"))
    if not _is_usable(quote_result) or latest is None:
        return _snapshot_from_stored(row, str(getattr(quote_result, "status", "不可用")), list(getattr(quote_result.metadata, "warnings", []) or []) + [getattr(quote_result, "message", "行情不可用")]), []

    minute_result = router.get("minute_5m", {"code": row.code}, DataSourcePolicy(ttl_seconds=20))
    raw_rows = minute_result.data if isinstance(minute_result.data, list) else []
    minute_available = _is_usable(minute_result) and bool(raw_rows)
    quote_warnings = list(getattr(quote_result.metadata, "warnings", []) or [])
    minute_warnings = list(getattr(minute_result.metadata, "warnings", []) or [])
    if not minute_available:
        # A missing intraday feed must not erase a valid current quote. Build a
        # one-row intraday view from the quote and expose the degraded status.
        # This keeps the card current while making the missing minute data
        # visible to the user and preserves the stored-snapshot fallback only
        # for an unavailable realtime quote.
        minute_warnings.append(getattr(minute_result, "message", "当日分钟行情不足") or "当日分钟行情不足")
        raw_rows = [{
            "time": f"{str(quote.get('trade_date') or date.today().isoformat())[:10]} 00:00:00",
            "name": quote.get("name"),
            "open": quote.get("open"),
            "high": quote.get("high"),
            "low": quote.get("low"),
            "close": latest,
        }]
        minute_source = ""
        snapshot_status = "部分可用"
    else:
        raw_rows, minute_source = _augment_intraday_rows(router, row.code, minute_result, raw_rows)
        snapshot_status = str(quote_result.status)
    trade_date = _trade_date(quote, raw_rows)
    if trade_date != date.today().isoformat():
        warnings = quote_warnings + minute_warnings + ["仅使用当前交易日行情，已忽略过期数据"]
        return _snapshot_from_stored(row, "过期", warnings), []
    minute_rows = [row_data for row_data in raw_rows if isinstance(row_data, dict) and (not _row_date(row_data) or _row_date(row_data) == trade_date)]
    open_price = _number(quote.get("open"))
    high_price = _number(quote.get("high"))
    low_price = _number(quote.get("low"))
    if minute_rows:
        open_price = open_price or _number(minute_rows[0].get("open"))
        highs = [_number(item.get("high")) for item in minute_rows]
        lows = [_number(item.get("low")) for item in minute_rows]
        high_price = max([item for item in [high_price, *highs] if item is not None], default=None)
        low_price = min([item for item in [low_price, *lows] if item is not None], default=None)

    pressure_status = _threshold_status(latest, row.pressure_price, "pressure")
    stop_status = _threshold_status(latest, row.stop_price, "stop")
    previous_snapshot = _json_dict(row.last_snapshot_json)
    is_new_trade_date = bool(previous_snapshot.get("trade_date") and previous_snapshot.get("trade_date") != trade_date)
    previous_pressure = "未设置" if is_new_trade_date else row.pressure_state
    previous_stop = "未设置" if is_new_trade_date else row.stop_state
    previous_high = None if is_new_trade_date else _number(previous_snapshot.get("high_price"))
    previous_low = None if is_new_trade_date else _number(previous_snapshot.get("low_price"))
    if is_new_trade_date:
        row.pressure_extreme_alert_date = ""
        row.stop_extreme_alert_date = ""
    pair_fields = _calculate_pair_fields({"open_price": open_price, "high_price": high_price, "low_price": low_price, "latest": latest})
    previous_pair_date = row.pair_alert_date
    previous_pair_fields = set(_json_list(row.pair_alert_fields)) if previous_pair_date == trade_date else set()
    triggered: list[tuple[str, str, str, str, float | None, str]] = []

    # Crossing creates a pending alert first. The role is changed only when the
    # user acknowledges that alert, so the configured threshold remains visible
    # while the reminder is waiting for confirmation.
    transitioned = False
    if row.pressure_price is not None:
        threshold = row.pressure_price
        crossed_by_latest = latest >= threshold and previous_pressure != "已突破"
        crossed_by_high = high_price is not None and high_price >= threshold and (previous_high is None or previous_high < threshold) and previous_pressure != "已突破"
        if crossed_by_latest or crossed_by_high:
            trigger_field = "latest" if crossed_by_latest else "high_price"
            trigger_basis = "现价" if crossed_by_latest else "日内最高价"
            trigger_price = latest if crossed_by_latest else high_price
            detail = "现价" if crossed_by_latest else "日内最高价"
            triggered.append(("突破压力位", trigger_field, trigger_basis, trigger_price, f"{detail} {trigger_price:.2f} 已突破压力位 {threshold:.2f}，确认提醒后该位置将转为支撑位。"))
            row.pressure_state = "已突破"
            transitioned = True

    if not transitioned and row.stop_price is not None:
        threshold = row.stop_price
        crossed_by_latest = latest <= threshold and previous_stop != "已跌破"
        crossed_by_low = low_price is not None and low_price <= threshold and (previous_low is None or previous_low > threshold) and previous_stop != "已跌破"
        if crossed_by_latest or crossed_by_low:
            trigger_field = "latest" if crossed_by_latest else "low_price"
            trigger_basis = "现价" if crossed_by_latest else "日内最低价"
            trigger_price = latest if crossed_by_latest else low_price
            detail = "现价" if crossed_by_latest else "日内最低价"
            triggered.append(("跌破支撑位", trigger_field, trigger_basis, trigger_price, f"{detail} {trigger_price:.2f} 已跌破支撑位 {threshold:.2f}，确认提醒后该位置将转为压力位。"))
            row.stop_state = "已跌破"
            transitioned = True

    if not transitioned:
        if row.pressure_price is not None:
            row.pressure_state = "已突破" if latest >= row.pressure_price else "未突破"
        if row.stop_price is not None:
            row.stop_state = "已跌破" if latest <= row.stop_price else "未跌破"

    pressure_status = _threshold_status(latest, row.pressure_price, "pressure")
    stop_status = _threshold_status(latest, row.stop_price, "stop")

    if previous_pair_date != trade_date:
        row.pair_alert_date = trade_date
        row.pair_alert_fields = "[]"
        previous_pair_fields = set()
    for field in pair_fields:
        if field not in previous_pair_fields:
            value = _number({"open_price": open_price, "high_price": high_price, "low_price": low_price, "latest": latest}.get(field))
            price_text = _price_text(value) or ""
            triggered.append(("对子数提醒", field, "价格数字匹配", value, f"出现对子数 {price_text}。"))
            previous_pair_fields.add(field)
    row.pair_alert_fields = json.dumps(sorted(previous_pair_fields), ensure_ascii=False)
    name_from_minute = next((str(item.get("name") or "").strip() for item in minute_rows if str(item.get("name") or "").strip()), "")
    name_candidates = (quote.get("name"), name_from_minute, row.name)
    row.name = next(
        (str(candidate).strip() for candidate in name_candidates if str(candidate or "").strip() and str(candidate).strip() != row.code),
        row.code,
    )
    row.pressure_state = pressure_status
    row.stop_state = stop_status
    row.last_data_status = snapshot_status
    row.last_source = str(quote_result.source or "")
    row.last_success_at = datetime.now()
    row.updated_at = datetime.now()
    change_pct = _change_percent(quote, latest)
    snapshot = {
        "latest": latest,
        "previous_close": _previous_close(quote, latest, change_pct),
        "open_price": open_price,
        "high_price": high_price,
        "low_price": low_price,
        "change_pct": change_pct,
        "pressure_status": pressure_status,
        "stop_status": stop_status,
        # The API state reflects only the prices in the current snapshot.
        # `pair_alert_fields` remains the separate same-day deduplication set.
        "pair_fields": sorted(pair_fields),
        "trade_date": trade_date,
        "data_status": snapshot_status,
        "source": " / ".join(item for item in (str(quote_result.source or ""), minute_source) if item),
        "updated_at": datetime.now(),
        "warnings": quote_warnings + minute_warnings,
    }
    return snapshot, triggered


def _response_alerts(session: Any) -> list[StockMonitorAlert]:
    rows = session.query(StockMonitorAlertModel).filter(
        StockMonitorAlertModel.owner_key == OWNER_KEY,
        StockMonitorAlertModel.acknowledged.is_(False),
    ).order_by(StockMonitorAlertModel.created_at.desc()).limit(50).all()
    return [StockMonitorAlert.model_validate(row, from_attributes=True) for row in rows]


def _cleanup_old_alerts(session: Any) -> None:
    cutoff = datetime.now() - timedelta(days=ALERT_RETENTION_DAYS)
    old_alert_ids = [row.id for row in session.query(StockMonitorAlertModel.id).filter(StockMonitorAlertModel.created_at < cutoff).all()]
    if old_alert_ids:
        session.query(StockMonitorAlertModel).filter(StockMonitorAlertModel.id.in_(old_alert_ids)).delete(synchronize_session=False)
    session.query(NotificationModel).filter(NotificationModel.category == "个股监控", NotificationModel.created_at < cutoff).delete(synchronize_session=False)


def refresh_stock_monitors() -> StockMonitorResponse:
    notifications: list[NotificationItem] = []
    with _REFRESH_LOCK:
        with get_session() as session:
            rows = session.query(StockMonitorModel).filter(StockMonitorModel.owner_key == OWNER_KEY).order_by(StockMonitorModel.id.asc()).all()
            items: list[StockMonitorItem] = []
            for row in rows:
                if not row.enabled:
                    items.append(_base_item(row, {**_json_dict(row.last_snapshot_json), "data_status": row.last_data_status or "未刷新", "source": row.last_source, "warnings": []}))
                    continue
                snapshot, triggered = _fetch_snapshot(row)
                row.last_snapshot_json = json.dumps(snapshot, ensure_ascii=False, default=str)
                for alert_type, trigger_field, basis, trigger_price, message in triggered:
                    alert_model, notification = _alert(row, alert_type, trigger_field, basis, trigger_price, message)
                    session.add(alert_model)
                    notifications.append(notification)
                items.append(_base_item(row, snapshot))
            _cleanup_old_alerts(session)
            session.commit()
            response = StockMonitorResponse(items=items, alerts=_response_alerts(session), updated_at=datetime.now())
    for notification in notifications:
        try:
            create_notification(notification, desktop=True)
        except Exception:
            logger.exception("个股监控通知写入失败：%s", notification.title)
    return response


def list_stock_monitors(refresh: bool = True) -> StockMonitorResponse:
    if refresh:
        return refresh_stock_monitors()
    with get_session() as session:
        rows = session.query(StockMonitorModel).filter(StockMonitorModel.owner_key == OWNER_KEY).order_by(StockMonitorModel.id.asc()).all()
        return StockMonitorResponse(items=[_base_item(row) for row in rows], alerts=_response_alerts(session), updated_at=datetime.now())


def add_stock_monitor(payload: StockMonitorCreate) -> StockMonitorResponse:
    code = normalize_stock_code(payload.code)
    if payload.pressure_price is None and payload.stop_price is None:
        raise ValueError("压力位和止损位至少填写一个")
    if payload.pressure_price is not None and payload.stop_price is not None and payload.stop_price >= payload.pressure_price:
        raise ValueError("止损位必须低于压力位")
    with get_session() as session:
        existing = session.query(StockMonitorModel).filter(StockMonitorModel.owner_key == OWNER_KEY, StockMonitorModel.code == code).first()
        if existing is None:
            count = session.query(StockMonitorModel).filter(StockMonitorModel.owner_key == OWNER_KEY).count()
            if count >= MAX_MONITORS:
                raise ValueError(f"最多同时监控 {MAX_MONITORS} 只股票")
            session.add(StockMonitorModel(owner_key=OWNER_KEY, code=code, tag=payload.tag.strip(), pressure_price=payload.pressure_price, stop_price=payload.stop_price, enabled=payload.enabled, updated_at=datetime.now()))
        else:
            existing.tag = payload.tag.strip()
            existing.pressure_price = payload.pressure_price
            existing.stop_price = payload.stop_price
            existing.enabled = payload.enabled
            existing.pressure_state = "未设置"
            existing.stop_state = "未设置"
            existing.pressure_extreme_alert_date = ""
            existing.stop_extreme_alert_date = ""
            existing.pair_alert_date = ""
            existing.pair_alert_fields = "[]"
            existing.updated_at = datetime.now()
        session.commit()
    # Configuration writes should not wait for the full multi-source quote
    # refresh. The client can render the persisted row immediately and refresh
    # live data independently in the background.
    return list_stock_monitors(refresh=False)


def update_stock_monitor(monitor_id: int, payload: StockMonitorUpdate) -> StockMonitorResponse:
    with get_session() as session:
        row = session.query(StockMonitorModel).filter(StockMonitorModel.id == monitor_id, StockMonitorModel.owner_key == OWNER_KEY).first()
        if row is None:
            raise KeyError(monitor_id)
        pressure = payload.pressure_price if "pressure_price" in payload.model_fields_set else row.pressure_price
        stop = payload.stop_price if "stop_price" in payload.model_fields_set else row.stop_price
        if pressure is None and stop is None:
            raise ValueError("压力位和止损位至少保留一个")
        if pressure is not None and stop is not None and stop >= pressure:
            raise ValueError("止损位必须低于压力位")
        if pressure != row.pressure_price:
            row.pressure_state = "未设置"
            row.pressure_extreme_alert_date = ""
        if stop != row.stop_price:
            row.stop_state = "未设置"
            row.stop_extreme_alert_date = ""
        row.pressure_price = pressure
        row.stop_price = stop
        if "tag" in payload.model_fields_set:
            row.tag = (payload.tag or "").strip()
        if "enabled" in payload.model_fields_set:
            row.enabled = bool(payload.enabled)
        row.updated_at = datetime.now()
        session.commit()
    # Keep save latency independent from the potentially slow quote providers.
    return list_stock_monitors(refresh=False)


def delete_stock_monitor(monitor_id: int) -> None:
    with get_session() as session:
        row = session.query(StockMonitorModel).filter(StockMonitorModel.id == monitor_id, StockMonitorModel.owner_key == OWNER_KEY).first()
        if row is None:
            raise KeyError(monitor_id)
        session.delete(row)
        session.query(StockMonitorAlertModel).filter(StockMonitorAlertModel.monitor_id == monitor_id).delete(synchronize_session=False)
        session.commit()


def acknowledge_stock_monitor_alert(alert_id: int) -> bool:
    with get_session() as session:
        row = session.query(StockMonitorAlertModel).filter(StockMonitorAlertModel.id == alert_id, StockMonitorAlertModel.owner_key == OWNER_KEY).first()
        if row is None:
            return False
        if not row.acknowledged and row.alert_type in {"突破压力位", "跌破支撑位"}:
            monitor = session.query(StockMonitorModel).filter(
                StockMonitorModel.id == row.monitor_id,
                StockMonitorModel.owner_key == OWNER_KEY,
            ).first()
            if monitor is not None:
                if row.alert_type == "突破压力位" and monitor.pressure_price is not None:
                    threshold = monitor.pressure_price
                    monitor.pressure_price = None
                    monitor.stop_price = threshold
                    monitor.pressure_state = "已突破"
                    monitor.stop_state = "未跌破"
                    monitor.pressure_extreme_alert_date = ""
                    monitor.stop_extreme_alert_date = ""
                elif row.alert_type == "跌破支撑位" and monitor.stop_price is not None:
                    threshold = monitor.stop_price
                    monitor.stop_price = None
                    monitor.pressure_price = threshold
                    monitor.stop_state = "已跌破"
                    monitor.pressure_state = "未突破"
                    monitor.pressure_extreme_alert_date = ""
                    monitor.stop_extreme_alert_date = ""
                monitor.updated_at = datetime.now()
        row.acknowledged = True
        session.commit()
        return True


def run_stock_monitor_task() -> dict[str, Any]:
    response = refresh_stock_monitors()
    return {"status": "成功", "monitor_count": len(response.items), "alert_count": len(response.alerts), "updated_at": response.updated_at.isoformat()}
