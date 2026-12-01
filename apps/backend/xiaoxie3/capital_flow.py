from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
from datetime import date, datetime, time
from typing import Any, Literal

import exchange_calendars as xcals
from sqlalchemy import delete, or_

from .config import get_settings, update_local_config
from .contracts import (
    CapitalFlowBoardPoint,
    CapitalFlowConstituentPoint,
    CapitalFlowConstituentsResponse,
    CapitalFlowHistoryResponse,
    CapitalFlowLatestResponse,
    CapitalFlowSeries,
    CapitalFlowSeriesPoint,
    CapitalFlowSettingsResponse,
    CapitalFlowStockBoard,
    CapitalFlowStockResponse,
)
from .database import CapitalFlowPointModel, CapitalFlowSnapshotModel, get_session
from .data_sources import DataSourcePolicy, get_data_source_router
from .capital_flow_history import (
    aggregate_realtime_stock_flows,
    board_definitions,
    canonical_board_key,
    daily_rows_by_board,
    record_history_batch,
    upsert_daily_rows,
)
from .industry_classification import LEVEL_ONE_INDUSTRY_NAMES, normalize_capital_flow_rows, normalize_industry_name


logger = logging.getLogger(__name__)
Category = Literal["industry", "subindustry", "concept"]
VALID_CATEGORIES = {"industry", "subindustry", "concept"}
STOCK_CATEGORIES = {"industry", "subindustry"}
MAX_SELECTED_BOARDS = 20
MAX_STOCK_BOARDS = 200
STOCK_WINDOWS = (120, 60, 20, 10, 5)
MIN_FORMAL_INDUSTRY_REFRESH_SECONDS = 10
PREPARE_CURRENT_DAY_AT = time(9, 15)
TRADING_WINDOWS = ((time(9, 30), time(11, 30)), (time(13, 0), time(15, 0)))
CAPITAL_FLOW_MONEY_FIELDS = (
    "main_net_inflow",
    "super_large_net_inflow",
    "large_net_inflow",
    "medium_net_inflow",
    "small_net_inflow",
)

_refresh_lock = threading.Lock()
_state_lock = threading.Lock()
_collector_stop: asyncio.Event | None = None
_collector_task: asyncio.Task[None] | None = None
_collector_state: dict[str, Any] = {
    "collector_status": "等待启动",
    "last_attempt_at": None,
    "last_success_at": None,
    "last_message": "",
}


def _set_state(**updates: Any) -> None:
    with _state_lock:
        _collector_state.update(updates)


def capital_flow_settings() -> CapitalFlowSettingsResponse:
    settings = get_settings().capital_flow
    with _state_lock:
        state = dict(_collector_state)
    return CapitalFlowSettingsResponse(
        refresh_interval_seconds=settings.refresh_interval_seconds,
        retention_trading_days=settings.retention_trading_days,
        **state,
    )


def update_capital_flow_settings(refresh_interval_seconds: int) -> CapitalFlowSettingsResponse:
    update_local_config({"capital_flow": {"refresh_interval_seconds": refresh_interval_seconds}})
    _set_state(last_message=f"刷新间隔已更新为 {refresh_interval_seconds} 秒")
    return capital_flow_settings()


def _formal_industry_refresh_seconds(interval_seconds: int) -> int:
    return max(MIN_FORMAL_INDUSTRY_REFRESH_SECONDS, int(interval_seconds))


def _is_exchange_session(current: datetime) -> bool:
    try:
        return bool(xcals.get_calendar("XSHG").is_session(current.date().isoformat()))
    except Exception as exc:
        logger.warning("板块资金采集暂停：交易日历不可用，异常：%s", type(exc).__name__)
        return False


def should_prepare_current_day(moment: datetime | None = None) -> bool:
    current = moment or datetime.now()
    return current.time() >= PREPARE_CURRENT_DAY_AT and _is_exchange_session(current)


def is_trading_session(moment: datetime | None = None) -> bool:
    current = moment or datetime.now()
    if not any(start <= current.time() <= end for start, end in TRADING_WINDOWS):
        return False
    return _is_exchange_session(current)


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fresh_flow_rows(rows: list[dict[str, Any]], captured_at: datetime) -> list[dict[str, Any]]:
    # Collection time cannot establish freshness of a cached quote.
    fresh = []
    for row in rows:
        timestamp = _parse_datetime(row.get("source_updated_at") or row.get("updated_at"))
        if timestamp is None and row.get("f124"):
            timestamp = datetime.fromtimestamp(float(row["f124"]))
        if timestamp is None:
            continue
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone().replace(tzinfo=None)
        age = (captured_at - timestamp).total_seconds()
        if timestamp.date() == captured_at.date() and -60 <= age <= 180:
            fresh.append(row)
    return fresh


def _point_from_row(category: Category, row: dict[str, Any]) -> CapitalFlowBoardPoint:
    return CapitalFlowBoardPoint(category=category, **{key: value for key, value in row.items() if key not in {"category", "source_updated_at"}})


def _fingerprint(category: Category, rows: list[dict[str, Any]]) -> str:
    values = [
        [
            row.get("code"),
            row.get("main_net_inflow"),
            row.get("main_net_inflow_pct"),
            row.get("change_pct"),
            row.get("source_updated_at"),
        ]
        for row in sorted(rows, key=lambda item: str(item.get("code") or ""))
    ]
    raw = json.dumps([category, values], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _save_category_snapshot(
    category: Category,
    rows: list[dict[str, Any]],
    *,
    captured_at: datetime,
    source: str,
    status: str,
    is_fallback: bool,
    warning: str,
) -> tuple[bool, str]:
    source_times = [_parse_datetime(row.get("source_updated_at")) for row in rows]
    valid_source_times = [item for item in source_times if item is not None]
    if not valid_source_times:
        return False, "来源缺少更新时间，未写入历史"
    source_updated_at = max(valid_source_times)
    if source_updated_at.date() != captured_at.date():
        return False, f"来源日期为 {source_updated_at.date().isoformat()}，未写入当日历史"
    fingerprint = _fingerprint(category, rows)
    with get_session() as session:
        existing = (
            session.query(CapitalFlowSnapshotModel)
            .filter(CapitalFlowSnapshotModel.category == category, CapitalFlowSnapshotModel.fingerprint == fingerprint)
            .first()
        )
        if existing:
            return False, "数据未变化"
        snapshot = CapitalFlowSnapshotModel(
            trading_date=captured_at.date().isoformat(),
            category=category,
            captured_at=captured_at,
            source_updated_at=source_updated_at,
            source=source,
            status=status,
            is_fallback=is_fallback,
            warning=warning,
            fingerprint=fingerprint,
            board_count=len(rows),
        )
        session.add(snapshot)
        session.flush()
        for row in rows:
            point = _point_from_row(category, row)
            session.add(
                CapitalFlowPointModel(
                    snapshot_id=snapshot.id,
                    trading_date=snapshot.trading_date,
                    category=category,
                    captured_at=captured_at,
                    board_code=point.code,
                    board_name=point.name,
                    change_pct=point.change_pct,
                    main_net_inflow=point.main_net_inflow,
                    main_net_inflow_pct=point.main_net_inflow_pct,
                    super_large_net_inflow=point.super_large_net_inflow,
                    super_large_net_inflow_pct=point.super_large_net_inflow_pct,
                    large_net_inflow=point.large_net_inflow,
                    large_net_inflow_pct=point.large_net_inflow_pct,
                    medium_net_inflow=point.medium_net_inflow,
                    medium_net_inflow_pct=point.medium_net_inflow_pct,
                    small_net_inflow=point.small_net_inflow,
                    small_net_inflow_pct=point.small_net_inflow_pct,
                    leading_stock=point.leading_stock,
                    leading_stock_code=point.leading_stock_code,
                )
            )
        session.commit()
    return True, f"写入 {len(rows)} 个板块"


def cleanup_old_snapshots(retention_days: int | None = None) -> int:
    keep_days = retention_days or get_settings().capital_flow.retention_trading_days
    with get_session() as session:
        dates = [
            value[0]
            for value in session.query(CapitalFlowSnapshotModel.trading_date)
            .distinct()
            .order_by(CapitalFlowSnapshotModel.trading_date.desc())
            .all()
        ]
        expired_dates = dates[keep_days:]
        if not expired_dates:
            return 0
        point_count = session.query(CapitalFlowPointModel).filter(CapitalFlowPointModel.trading_date.in_(expired_dates)).count()
        session.execute(delete(CapitalFlowPointModel).where(CapitalFlowPointModel.trading_date.in_(expired_dates)))
        session.execute(delete(CapitalFlowSnapshotModel).where(CapitalFlowSnapshotModel.trading_date.in_(expired_dates)))
        session.commit()
        return point_count


def collect_capital_flow(*, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
    captured_at = now or datetime.now()
    if not force and not is_trading_session(captured_at):
        _set_state(collector_status="等待交易时段", last_message="当前不在 A 股交易时段")
        return {"ok": True, "status": "skipped", "message": "当前不在 A 股交易时段", "saved": []}
    if not _refresh_lock.acquire(blocking=False):
        return {"ok": True, "status": "busy", "message": "已有资金流刷新正在运行", "saved": []}
    _set_state(collector_status="采集中", last_attempt_at=captured_at, last_message="正在刷新一级和二级板块资金流")
    try:
        interval = get_settings().capital_flow.refresh_interval_seconds
        formal_interval = _formal_industry_refresh_seconds(interval)
        router = get_data_source_router()
        result = router.get(
            "sector_capital_flow",
            policy=DataSourcePolicy(ttl_seconds=interval, archive=False),
        )
        data = result.data if isinstance(result.data, dict) else {}
        formal_rows: dict[str, list[dict[str, Any]]] = {}
        formal_warning = ""
        try:
            try:
                stock_rows, stock_source, stock_cached, stock_age, _payload = router.eastmoney.capital_flow(
                    limit=6000,
                    ttl_seconds=formal_interval,
                )
            except Exception:
                stock_rows, stock_source, stock_cached, stock_age, _payload = router.eastmoney.all_a_quotes(
                    ttl_seconds=formal_interval,
                )
            candidate = aggregate_realtime_stock_flows(_fresh_flow_rows(stock_rows, captured_at))
            candidate_times = [
                _parse_datetime(row.get("source_updated_at"))
                for row in candidate["industry"]
            ]
            latest_candidate_time = max((item for item in candidate_times if item is not None), default=None)
            if (
                len(candidate["industry"]) >= 31
                and len(candidate["subindustry"]) >= 120
                and latest_candidate_time is not None
                and latest_candidate_time.date() == captured_at.date()
            ):
                formal_rows = candidate
                formal_warning = f"全A个股资金流按SW2021成分聚合；{stock_source}"
                if stock_cached and stock_age is not None:
                    formal_warning += f"（缓存约 {stock_age} 秒）"
        except Exception as exc:
            logger.warning("全A个股资金流行业聚合不可用：%s", type(exc).__name__)
        fresh_board_rows = _fresh_flow_rows(data.get("industry") or [], captured_at)
        has_rows = bool(formal_rows.get("industry") or fresh_board_rows)
        if result.status == "过期" and not formal_rows:
            age_text = ""
            if result.metadata.cache_age_seconds is not None:
                age_text = f"（缓存约 {result.metadata.cache_age_seconds} 秒）"
            stale_message = f"实时资金流未更新，当前仅返回过期缓存{age_text}；请检查东方财富资金流源或稍后重试"
            if result.metadata.warnings:
                stale_message += "；" + "；".join(result.metadata.warnings)
            _set_state(collector_status="警告", last_message=stale_message)
            logger.warning("板块资金流实时源未更新：%s", stale_message)
            return {"ok": False, "status": result.status, "message": stale_message, "saved": [], "details": [stale_message]}
        saved: list[str] = []
        messages: list[str] = []
        warning = formal_warning or "；".join(result.metadata.warnings)
        for category in ("industry", "subindustry"):
            rows = formal_rows.get(category) or fresh_board_rows
            rows = normalize_capital_flow_rows(category, rows)
            if not formal_rows:
                expected_rows = normalize_capital_flow_rows(category, data.get("industry") or [])
                definitions = board_definitions(category)
                if definitions:
                    allowed_names = {normalize_industry_name(item["name"]) for item in definitions.values()}
                    rows = [row for row in rows if row["name"] in allowed_names]
                    expected_rows = [row for row in expected_rows if row["name"] in allowed_names]
                missing_names = {row["name"] for row in expected_rows} - {row["name"] for row in rows}
                if missing_names:
                    messages.append(f"{category}: {len(missing_names)} 个板块来源已过期或缺少时间，保留旧快照")
                    continue
            if not rows:
                messages.append(f"{category} 无新鲜数据，保留旧快照")
                continue
            did_save, message = _save_category_snapshot(
                category,  # type: ignore[arg-type]
                rows,
                captured_at=captured_at,
                source="东方财富全A个股资金流 + 本地SW2021成分" if formal_rows else result.source,
                status="可用" if formal_rows else result.status,
                is_fallback=True if formal_rows else result.metadata.is_fallback,
                warning=warning,
            )
            messages.append(f"{category}: {message}")
            if did_save:
                saved.append(category)
        if saved:
            cleanup_old_snapshots()
            _set_state(collector_status="运行中", last_success_at=captured_at, last_message="；".join(messages))
            logger.info("后端数据更新：板块资金流，%s", "；".join(messages))
        elif has_rows and all(message.endswith("数据未变化") for message in messages):
            _set_state(collector_status="运行中", last_success_at=captured_at, last_message="；".join(messages))
            logger.info("后端数据更新：板块资金流，数据未变化")
        else:
            _set_state(collector_status="警告", last_message="；".join(messages) or result.message)
            logger.warning("板块资金流未产生新快照：%s", "；".join(messages) or result.message)
        succeeded = bool(saved) or (bool(messages) and all(message.endswith("数据未变化") for message in messages))
        return {"ok": succeeded, "status": result.status if succeeded else "过期", "message": result.message if succeeded else "；".join(messages), "saved": saved, "details": messages}
    except Exception as exc:
        _set_state(collector_status="异常", last_message=f"采集失败：{type(exc).__name__}")
        logger.error("板块资金流采集异常：%s", type(exc).__name__)
        return {"ok": False, "status": "error", "message": f"采集失败：{type(exc).__name__}", "saved": []}
    finally:
        _refresh_lock.release()


def _row_to_point(row: CapitalFlowPointModel) -> CapitalFlowBoardPoint:
    return CapitalFlowBoardPoint(
        category=row.category,  # type: ignore[arg-type]
        code=row.board_code,
        name=row.board_name,
        change_pct=row.change_pct,
        main_net_inflow=row.main_net_inflow,
        main_net_inflow_pct=row.main_net_inflow_pct,
        super_large_net_inflow=row.super_large_net_inflow,
        super_large_net_inflow_pct=row.super_large_net_inflow_pct,
        large_net_inflow=row.large_net_inflow,
        large_net_inflow_pct=row.large_net_inflow_pct,
        medium_net_inflow=row.medium_net_inflow,
        medium_net_inflow_pct=row.medium_net_inflow_pct,
        small_net_inflow=row.small_net_inflow,
        small_net_inflow_pct=row.small_net_inflow_pct,
        leading_stock=row.leading_stock,
        leading_stock_code=row.leading_stock_code,
    )


def _snapshot_response(snapshot: CapitalFlowSnapshotModel | None, response_category: Category | None = None) -> CapitalFlowLatestResponse:
    if snapshot is None:
        return CapitalFlowLatestResponse(category="industry", status="暂无数据")
    with get_session() as session:
        rows = (
            session.query(CapitalFlowPointModel)
            .filter(CapitalFlowPointModel.snapshot_id == snapshot.id)
            .order_by(CapitalFlowPointModel.main_net_inflow.desc())
            .all()
        )
    raw_rows = [_row_to_point(row).model_dump() for row in rows]
    category = response_category or snapshot.category
    normalized_rows = normalize_capital_flow_rows(category, raw_rows)
    if category == "subindustry":
        definitions = board_definitions("subindustry")
        if definitions:
            allowed_names = {normalize_industry_name(item["name"]) for item in definitions.values()}
            normalized_rows = [row for row in normalized_rows if row["name"] in allowed_names]
    warnings = [snapshot.warning] if snapshot.warning else []
    if "东方财富" in snapshot.source and "SW2021" not in snapshot.source:
        warnings.append("东方财富行业板块兜底；名称按层级筛选，成分口径不等同于申万正式行业")
    return CapitalFlowLatestResponse(
        category=category,  # type: ignore[arg-type]
        trading_date=snapshot.trading_date,
        captured_at=snapshot.captured_at,
        source_updated_at=snapshot.source_updated_at,
        source=snapshot.source,
        status=snapshot.status,
        is_fallback=snapshot.is_fallback,
        warnings=warnings,
        rows=[CapitalFlowBoardPoint(**row) for row in normalized_rows],
    )


def latest_capital_flow(category: Category, trading_date: str | None = None) -> CapitalFlowLatestResponse:
    requested_date = trading_date
    if requested_date is None and should_prepare_current_day():
        requested_date = datetime.now().date().isoformat()
    with get_session() as session:
        query = session.query(CapitalFlowSnapshotModel).filter(CapitalFlowSnapshotModel.category == category)
        if requested_date:
            query = query.filter(CapitalFlowSnapshotModel.trading_date == requested_date)
        snapshot = query.order_by(CapitalFlowSnapshotModel.captured_at.desc()).first()
        if snapshot is None and category == "subindustry":
            fallback_query = session.query(CapitalFlowSnapshotModel).filter(CapitalFlowSnapshotModel.category == "industry")
            if requested_date:
                fallback_query = fallback_query.filter(CapitalFlowSnapshotModel.trading_date == requested_date)
            snapshot = fallback_query.order_by(CapitalFlowSnapshotModel.captured_at.desc()).first()
        if snapshot:
            session.expunge(snapshot)
    if snapshot is None:
        return CapitalFlowLatestResponse(category=category, trading_date=requested_date or "", status="暂无数据")
    response = _snapshot_response(snapshot, category)
    current = datetime.now()
    freshness_cutoff = current
    if time(11, 30) <= current.time() < time(13):
        freshness_cutoff = current.replace(hour=11, minute=30, second=0, microsecond=0)
    check_freshness = is_trading_session(current) or (
        current.weekday() < 5 and time(11, 30) <= current.time() < time(13)
    )
    if (
        response.trading_date == current.date().isoformat()
        and check_freshness
        and (response.source_updated_at is None or (freshness_cutoff - response.source_updated_at).total_seconds() > 180)
    ):
        response.status = "过期"
        response.warnings.append("实时资金流未更新，当前展示旧快照；请检查采集状态")
    return response


def list_capital_flow_dates() -> list[str]:
    with get_session() as session:
        return [
            value[0]
            for value in session.query(CapitalFlowSnapshotModel.trading_date)
            .distinct()
            .order_by(CapitalFlowSnapshotModel.trading_date.desc())
            .all()
        ]


def _default_codes(rows: list[CapitalFlowBoardPoint]) -> list[str]:
    ranked = sorted(rows, key=lambda item: item.main_net_inflow if item.main_net_inflow is not None else float("-inf"), reverse=True)
    inflow = [item.code for item in ranked[:10]]
    outflow = [item.code for item in reversed(ranked[-10:])]
    return list(dict.fromkeys([*inflow, *outflow]))[:MAX_SELECTED_BOARDS]


def capital_flow_history(trading_date: str, category: Category, board_codes: list[str] | None = None) -> CapitalFlowHistoryResponse:
    latest = latest_capital_flow(category, trading_date)
    storage_category = category
    available_codes = {row.code for row in latest.rows}
    requested_codes = list(dict.fromkeys(board_codes or _default_codes(latest.rows)))
    selected_codes = [code for code in requested_codes if code in available_codes][:MAX_SELECTED_BOARDS]
    if not selected_codes and latest.rows:
        selected_codes = _default_codes(latest.rows)
    with get_session() as session:
        snapshots = (
            session.query(CapitalFlowSnapshotModel)
            .filter(CapitalFlowSnapshotModel.trading_date == trading_date, CapitalFlowSnapshotModel.category == storage_category)
            .order_by(CapitalFlowSnapshotModel.captured_at.asc())
            .all()
        )
        if category == "subindustry" and not snapshots:
            storage_category = "industry"
            snapshots = (
                session.query(CapitalFlowSnapshotModel)
                .filter(CapitalFlowSnapshotModel.trading_date == trading_date, CapitalFlowSnapshotModel.category == storage_category)
                .order_by(CapitalFlowSnapshotModel.captured_at.asc())
                .all()
            )
    point_map: dict[str, list[CapitalFlowSeriesPoint]] = {code: [] for code in selected_codes}
    name_map = {row.code: row.name for row in latest.rows}
    selected_name_map = {row.code: row.name for row in latest.rows if row.code in selected_codes}
    if storage_category == "industry":
        snapshot_ids = [snapshot.id for snapshot in snapshots]
        points = (
            session.query(CapitalFlowPointModel)
            .filter(CapitalFlowPointModel.snapshot_id.in_(snapshot_ids))
            .order_by(CapitalFlowPointModel.snapshot_id.asc(), CapitalFlowPointModel.captured_at.asc())
            .all()
            if snapshot_ids
            else []
        )
        points_by_snapshot: dict[int, list[CapitalFlowPointModel]] = {}
        for point in points:
            points_by_snapshot.setdefault(point.snapshot_id, []).append(point)
        for snapshot in snapshots:
            raw_rows = [_row_to_point(point).model_dump() for point in points_by_snapshot.get(snapshot.id, [])]
            normalized = {row["code"]: row for row in normalize_capital_flow_rows(category, raw_rows)}
            normalized_by_name = {str(row.get("name") or ""): row for row in normalized.values()}
            for code in selected_codes:
                row = normalized.get(code) or normalized_by_name.get(selected_name_map.get(code, ""))
                if row is None:
                    continue
                point_map[code].append(CapitalFlowSeriesPoint(captured_at=snapshot.captured_at, value=row.get("main_net_inflow")))
                name_map[code] = str(row.get("name") or code)
    else:
        code_by_name = {name: code for code, name in selected_name_map.items() if name}
        selected_names = list(code_by_name)
        points = (
            session.query(CapitalFlowPointModel)
            .filter(
                CapitalFlowPointModel.trading_date == trading_date,
                CapitalFlowPointModel.category == storage_category,
                or_(
                    CapitalFlowPointModel.board_code.in_(selected_codes),
                    CapitalFlowPointModel.board_name.in_(selected_names),
                ),
            )
            .order_by(CapitalFlowPointModel.captured_at.asc())
            .all()
        )
        for point in points:
            code = point.board_code if point.board_code in point_map else code_by_name.get(point.board_name)
            if not code:
                continue
            point_map[code].append(CapitalFlowSeriesPoint(captured_at=point.captured_at, value=point.main_net_inflow))
            name_map[code] = selected_name_map.get(code) or point.board_name
    return CapitalFlowHistoryResponse(
        date=trading_date,
        category=category,
        selected_codes=selected_codes,
        available_boards=latest.rows,
        snapshot_times=[snapshot.captured_at for snapshot in snapshots],
        series=[CapitalFlowSeries(code=code, name=name_map.get(code, code), points=point_map.get(code, [])) for code in selected_codes],
    )


def capital_flow_constituents(category: Category, board_code: str) -> CapitalFlowConstituentsResponse:
    clean_code = str(board_code or "").strip().upper()
    latest = latest_capital_flow(category)
    board = next((row for row in latest.rows if row.code.upper() == clean_code), None)
    board_name = board.name if board else clean_code
    if not clean_code:
        return CapitalFlowConstituentsResponse(category=category, board_code="", status="暂无数据", warnings=["缺少板块代码"])
    if clean_code.startswith("L1:"):
        return CapitalFlowConstituentsResponse(
            category=category,
            board_code=clean_code,
            board_name=board_name,
            status="暂不支持",
            warnings=["当前为合成一级板块，暂不支持直接展开成分股；请选择二级板块查看更细资金曲线。"],
        )
    router = get_data_source_router()
    try:
        rows, source, cached, age, _payload = router.eastmoney.board_constituents(clean_code, ttl_seconds=30)
    except Exception as exc:
        logger.warning("板块成分资金获取失败：%s %s", clean_code, type(exc).__name__)
        if category != "industry":
            return CapitalFlowConstituentsResponse(
                category=category,
                board_code=clean_code,
                board_name=board_name,
                source="东方财富板块成分",
                status="不可用",
                warnings=[f"板块成分获取失败：{type(exc).__name__}"],
            )
        target_names = set(board.component_names if board else [])
        if board_name and board_name != clean_code:
            target_names.add(board_name)
        try:
            all_rows, source = router.eastmoney_all_a_quotes(page_limit=80, ttl_seconds=30)
        except Exception as fallback_exc:
            return CapitalFlowConstituentsResponse(
                category=category,
                board_code=clean_code,
                board_name=board_name,
                source="东方财富全A公开行情",
                status="不可用",
                warnings=[f"板块成分获取失败：{type(exc).__name__}", f"全A兜底失败：{type(fallback_exc).__name__}"],
            )
        rows = [row for row in all_rows if str(row.get("f100") or "") in target_names]
        cached = False
        age = None
        if not rows:
            return CapitalFlowConstituentsResponse(
                category=category,
                board_code=clean_code,
                board_name=board_name,
                source=source,
                status="不可用",
                warnings=[f"板块成分获取失败：{type(exc).__name__}", "全A行业字段未匹配到成分股"],
            )
        source = f"{source}（行业字段兜底）"
    normalized: list[CapitalFlowConstituentPoint] = []
    latest_time: datetime | None = None
    for row in rows:
        code = str(row.get("f12") or "").strip()
        name = str(row.get("f14") or "").strip()
        if not code or not name:
            continue
        source_timestamp = _safe_float(row.get("f124"))
        source_updated_at = datetime.fromtimestamp(source_timestamp) if source_timestamp else None
        if source_updated_at and (latest_time is None or source_updated_at > latest_time):
            latest_time = source_updated_at
        normalized.append(
            CapitalFlowConstituentPoint(
                code=code,
                name=name,
                price=_safe_float(row.get("f2")),
                change_pct=_safe_float(row.get("f3")),
                amount=_safe_float(row.get("f6")),
                turnover_rate=_safe_float(row.get("f8")),
                pe_ttm=_safe_float(row.get("f9")),
                main_net_inflow=_safe_float(row.get("f62")),
                main_net_inflow_pct=_safe_float(row.get("f184")),
                super_large_net_inflow=_safe_float(row.get("f66")),
                super_large_net_inflow_pct=_safe_float(row.get("f69")),
                large_net_inflow=_safe_float(row.get("f72")),
                large_net_inflow_pct=_safe_float(row.get("f75")),
                medium_net_inflow=_safe_float(row.get("f78")),
                medium_net_inflow_pct=_safe_float(row.get("f81")),
                small_net_inflow=_safe_float(row.get("f84")),
                small_net_inflow_pct=_safe_float(row.get("f87")),
                industry=str(row.get("f100") or ""),
                source_updated_at=source_updated_at,
            )
        )
    normalized.sort(key=lambda item: item.main_net_inflow if item.main_net_inflow is not None else float("-inf"), reverse=True)
    status = "过期" if cached and age is not None and age > 30 else "可用"
    return CapitalFlowConstituentsResponse(
        category=category,
        board_code=clean_code,
        board_name=board_name,
        captured_at=latest_time or datetime.now(),
        source=source,
        status=status,
        is_fallback=bool(cached and age is not None and age > 30),
        warnings=[f"使用缓存约 {age} 秒"] if cached and age else [],
        rows=normalized,
    )


def capital_flow_snapshot(trading_date: str, category: Category, time_text: str) -> CapitalFlowLatestResponse | None:
    try:
        parsed_time = datetime.strptime(time_text, "%H:%M:%S").time()
    except ValueError:
        try:
            parsed_time = datetime.strptime(time_text, "%H:%M").time()
        except ValueError:
            return None
    target = datetime.combine(date.fromisoformat(trading_date), parsed_time)
    storage_categories = [category]
    if category == "subindustry":
        storage_categories.append("industry")
    with get_session() as session:
        snapshot = None
        for storage_category in storage_categories:
            snapshot = (
                session.query(CapitalFlowSnapshotModel)
                .filter(
                    CapitalFlowSnapshotModel.trading_date == trading_date,
                    CapitalFlowSnapshotModel.category == storage_category,
                    CapitalFlowSnapshotModel.captured_at <= target,
                )
                .order_by(CapitalFlowSnapshotModel.captured_at.desc())
                .first()
            )
            if snapshot is not None:
                break
        if snapshot is None:
            for storage_category in storage_categories:
                snapshot = (
                    session.query(CapitalFlowSnapshotModel)
                    .filter(CapitalFlowSnapshotModel.trading_date == trading_date, CapitalFlowSnapshotModel.category == storage_category)
                    .order_by(CapitalFlowSnapshotModel.captured_at.asc())
                    .first()
                )
                if snapshot is not None:
                    break
        if snapshot:
            session.expunge(snapshot)
    return _snapshot_response(snapshot, category) if snapshot else None


def _sum_recent(rows: list[dict[str, Any]], field: str, days: int) -> float | None:
    selected = rows[-days:]
    if len(selected) < days:
        return None
    values = [_safe_float(row.get(field)) for row in selected]
    if any(value is None for value in values):
        return None
    return float(sum(value for value in values if value is not None))


def _sum_available(rows: list[dict[str, Any]], field: str) -> float | None:
    values = [_safe_float(row.get(field)) for row in rows]
    usable = [value for value in values if value is not None]
    return float(sum(usable)) if usable else None


def _history_with_current(
    history_rows: list[dict[str, Any]],
    current: CapitalFlowBoardPoint,
    trading_date: str,
) -> list[dict[str, Any]]:
    by_date = {str(row.get("trade_date") or ""): dict(row) for row in history_rows if row.get("trade_date")}
    if trading_date:
        current_row = {"trade_date": trading_date}
        for field in CAPITAL_FLOW_MONEY_FIELDS:
            current_row[field] = getattr(current, field)
        by_date[trading_date] = current_row
    return [by_date[key] for key in sorted(by_date)]


def finalize_capital_flow_daily(trading_date: str | None = None) -> dict[str, Any]:
    target_date = trading_date or date.today().isoformat()
    counts: dict[str, int] = {}
    messages: list[str] = []
    source = ""
    for category in ("industry", "subindustry"):
        latest = latest_capital_flow(category, target_date)
        if not latest.rows or latest.trading_date != target_date:
            counts[category] = 0
            messages.append(f"{category} 缺少 {target_date} 收盘快照")
            continue
        source = latest.source
        normalized_rows = [row.model_dump() for row in latest.rows]
        counts[category] = upsert_daily_rows(
            category,
            target_date,
            normalized_rows,
            source=latest.source,
            source_api="capital_flow_close_snapshot",
            collected_at=latest.captured_at,
            is_final=True,
        )
    total = sum(counts.values())
    status = "成功" if all(counts.get(item, 0) for item in STOCK_CATEGORIES) else "部分成功" if total else "失败"
    record_history_batch(
        target_date,
        source=source or "本地收盘快照",
        source_api="capital_flow_close_snapshot",
        status=status,
        raw_count=total,
        industry_count=counts.get("industry", 0),
        subindustry_count=counts.get("subindustry", 0),
        message="；".join(messages),
    )
    return {"status": status, "trade_date": target_date, "counts": counts, "messages": messages}


def capital_flow_stock(
    category: Literal["industry", "subindustry"] = "industry",
    *,
    end_date: str | None = None,
    window_days: int = 120,
    limit: int = MAX_STOCK_BOARDS,
) -> CapitalFlowStockResponse:
    if category not in STOCK_CATEGORIES:
        raise ValueError("category必须是industry或subindustry")
    safe_window = max(120, min(int(window_days or 120), 250))
    safe_limit = max(1, min(int(limit or MAX_STOCK_BOARDS), MAX_STOCK_BOARDS))
    if end_date:
        try:
            date.fromisoformat(end_date)
        except ValueError as exc:
            raise ValueError("date格式必须为 YYYY-MM-DD") from exc
    live_latest = latest_capital_flow(category)
    target_date = end_date or live_latest.trading_date or date.today().isoformat()
    include_live = bool(live_latest.rows and live_latest.trading_date == target_date)
    history_by_key = daily_rows_by_board(category, target_date, safe_window)
    definitions_by_key = board_definitions(category)
    live_by_key = {
        canonical_board_key(category, row.name): row
        for row in live_latest.rows
    } if include_live else {}
    roster_keys = list(dict.fromkeys([*definitions_by_key, *live_by_key, *history_by_key]))
    if category == "industry":
        roster_keys = [key for key in roster_keys if key.split(":", 1)[-1] in LEVEL_ONE_INDUSTRY_NAMES]
    if not roster_keys:
        return CapitalFlowStockResponse(
            category=category,
            trading_date=target_date,
            status="暂无数据",
            warnings=["本地历史库与当日资金流快照均无可用板块数据"],
        )

    rows: list[CapitalFlowStockBoard] = []
    warnings: list[str] = []
    covered = 0
    for board_key in roster_keys:
        history_rows = history_by_key.get(board_key, [])
        live_board = live_by_key.get(board_key)
        if live_board:
            merged = _history_with_current(history_rows, live_board, target_date)
            board_name = live_board.name
            board_code = live_board.code
            current_value = live_board.main_net_inflow
        else:
            merged = history_rows
            tail = merged[-1] if merged else definitions_by_key.get(board_key, {})
            board_name = str(tail.get("name") or board_key.split(":", 1)[-1])
            board_code = str(tail.get("code") or f"{category}:{normalize_industry_name(board_name)}")
            current_value = None
        complete_windows = {str(days): min(1.0, len(merged) / days) for days in STOCK_WINDOWS}
        if len(merged) >= max(STOCK_WINDOWS):
            covered += 1
        board_warnings = [] if len(merged) >= 5 else ["历史不足5个交易日"]
        sources = list(dict.fromkeys(str(item.get("source") or "") for item in history_rows if item.get("source")))
        if not sources and board_key in definitions_by_key:
            sources.append(str(definitions_by_key[board_key].get("source") or ""))
        if live_board:
            sources.append(live_latest.source)
        rows.append(
            CapitalFlowStockBoard(
                category=category,
                code=board_code,
                name=board_name,
                trade_date=str(merged[-1].get("trade_date") or target_date) if merged else target_date,
                source=" + ".join(dict.fromkeys(sources)),
                history_days=len(merged),
                current_main_net_inflow=current_value,
                stock_5d=_sum_recent(merged, "main_net_inflow", 5),
                stock_10d=_sum_recent(merged, "main_net_inflow", 10),
                stock_20d=_sum_recent(merged, "main_net_inflow", 20),
                stock_60d=_sum_recent(merged, "main_net_inflow", 60),
                stock_120d=_sum_recent(merged, "main_net_inflow", 120),
                stock_all=_sum_available(merged, "main_net_inflow"),
                super_large_stock_20d=_sum_recent(merged, "super_large_net_inflow", 20),
                large_stock_20d=_sum_recent(merged, "large_net_inflow", 20),
                medium_stock_20d=_sum_recent(merged, "medium_net_inflow", 20),
                small_stock_20d=_sum_recent(merged, "small_net_inflow", 20),
                window_coverage=complete_windows,
                latest_points=[],
                warnings=board_warnings,
            )
        )

    def sort_value(item: CapitalFlowStockBoard) -> float:
        return item.stock_20d if item.stock_20d is not None else float("-inf")

    rows.sort(key=sort_value, reverse=True)
    rows = rows[:safe_limit]
    covered = sum(1 for item in rows if item.history_days >= max(STOCK_WINDOWS))
    coverage = covered / len(rows) if rows else 0.0
    if include_live and live_latest.is_fallback:
        warnings.append("今日实时增量来自兜底或缓存来源")
    if rows and coverage < 1:
        warnings.append("不足窗口的数据保持为空，不使用短周期数值冒充长周期累计")
    status = "可用" if coverage >= 0.80 else "部分可用" if rows else "暂无数据"
    return CapitalFlowStockResponse(
        category=category,
        trading_date=target_date,
        as_of=live_latest.captured_at if include_live else None,
        source="本地日级历史库 + 当日资金流快照" if include_live else "本地日级历史库",
        status=status,
        coverage=round(coverage, 4),
        history_window_days=safe_window,
        baseline_days=max((row.history_days for row in rows), default=0),
        warnings=warnings[:5],
        rows=rows,
    )


async def _collector_loop(stop_event: asyncio.Event) -> None:
    _set_state(collector_status="运行中", last_message="板块资金流采集器已启动")
    while not stop_event.is_set():
        if is_trading_session():
            await asyncio.to_thread(collect_capital_flow)
        else:
            _set_state(collector_status="等待交易时段", last_message="当前不在 A 股交易时段")
        interval = get_settings().capital_flow.refresh_interval_seconds
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
    _set_state(collector_status="已停止", last_message="板块资金流采集器已停止")


def start_capital_flow_collector() -> None:
    global _collector_stop, _collector_task
    if _collector_task and not _collector_task.done():
        return
    _collector_stop = asyncio.Event()
    _collector_task = asyncio.create_task(_collector_loop(_collector_stop), name="capital-flow-collector")


async def stop_capital_flow_collector() -> None:
    global _collector_stop, _collector_task
    if _collector_stop:
        _collector_stop.set()
    if _collector_task:
        try:
            await _collector_task
        except asyncio.CancelledError:
            pass
    _collector_stop = None
    _collector_task = None
