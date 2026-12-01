from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, Iterable, Literal

from .database import (
    CapitalFlowBoardModel,
    CapitalFlowDailyModel,
    CapitalFlowHistoryBatchModel,
    CapitalFlowStockIndustryModel,
    get_session,
)
from .industry_classification import normalize_industry_name


DailyCategory = Literal["industry", "subindustry"]
MONEY_FIELDS = (
    "main_net_inflow",
    "super_large_net_inflow",
    "large_net_inflow",
    "medium_net_inflow",
    "small_net_inflow",
)


def canonical_board_key(category: DailyCategory, name: str) -> str:
    return f"{category}:{normalize_industry_name(name)}"


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def upsert_daily_rows(
    category: DailyCategory,
    trade_date: str,
    rows: Iterable[dict[str, Any]],
    *,
    source: str,
    source_api: str,
    collected_at: datetime | None = None,
    is_final: bool = True,
) -> int:
    timestamp = collected_at or datetime.now()
    prepared: dict[str, dict[str, Any]] = {}
    for original in rows:
        name = normalize_industry_name(original.get("name"))
        if not name:
            continue
        item = dict(original)
        item["name"] = name
        prepared[canonical_board_key(category, name)] = item
    if not prepared:
        return 0

    with get_session() as session:
        existing = {
            row.board_key: row
            for row in session.query(CapitalFlowDailyModel).filter(
                CapitalFlowDailyModel.trade_date == trade_date,
                CapitalFlowDailyModel.category == category,
                CapitalFlowDailyModel.board_key.in_(prepared),
            )
        }
        for board_key, item in prepared.items():
            row = existing.get(board_key)
            if row is None:
                row = CapitalFlowDailyModel(
                    trade_date=trade_date,
                    category=category,
                    board_key=board_key,
                    board_name=item["name"],
                    collected_at=timestamp,
                )
                session.add(row)
            row.board_code = str(item.get("code") or item.get("ts_code") or "")
            row.board_name = item["name"]
            row.source = source
            row.source_api = source_api
            row.collected_at = timestamp
            row.is_final = is_final
            row.change_pct = _number(item.get("change_pct"))
            row.main_net_inflow = _number(item.get("main_net_inflow"))
            row.main_net_inflow_pct = _number(item.get("main_net_inflow_pct"))
            row.super_large_net_inflow = _number(item.get("super_large_net_inflow"))
            row.large_net_inflow = _number(item.get("large_net_inflow"))
            row.medium_net_inflow = _number(item.get("medium_net_inflow"))
            row.small_net_inflow = _number(item.get("small_net_inflow"))
        session.commit()
    return len(prepared)


def upsert_board_definitions(category: DailyCategory, rows: Iterable[dict[str, Any]], *, source: str) -> int:
    prepared: dict[str, dict[str, Any]] = {}
    for original in rows:
        name = normalize_industry_name(original.get("name"))
        if name:
            prepared[canonical_board_key(category, name)] = {**original, "name": name}
    if not prepared:
        return 0
    with get_session() as session:
        existing = {
            row.board_key: row
            for row in session.query(CapitalFlowBoardModel).filter(
                CapitalFlowBoardModel.category == category,
                CapitalFlowBoardModel.board_key.in_(prepared),
            )
        }
        for board_key, item in prepared.items():
            row = existing.get(board_key)
            if row is None:
                row = CapitalFlowBoardModel(category=category, board_key=board_key)
                session.add(row)
            row.board_code = str(item.get("code") or "")
            row.board_name = item["name"]
            row.parent_code = str(item.get("parent_code") or "")
            row.parent_name = normalize_industry_name(item.get("parent_name"))
            row.source = source
            row.active = bool(item.get("active", True))
            row.updated_at = datetime.now()
        session.commit()
    return len(prepared)


def board_definitions(category: DailyCategory) -> dict[str, dict[str, Any]]:
    with get_session() as session:
        rows = session.query(CapitalFlowBoardModel).filter(
            CapitalFlowBoardModel.category == category,
            CapitalFlowBoardModel.active.is_(True),
        ).order_by(CapitalFlowBoardModel.board_code).all()
    return {
        row.board_key: {
            "code": row.board_code,
            "name": row.board_name,
            "parent_code": row.parent_code,
            "parent_name": row.parent_name,
            "source": row.source,
        }
        for row in rows
    }


def upsert_stock_industries(rows: Iterable[dict[str, Any]], *, source: str) -> int:
    prepared: dict[str, dict[str, Any]] = {}
    for original in rows:
        stock_code = str(original.get("stock_code") or original.get("ts_code") or "").split(".", 1)[0]
        if stock_code:
            prepared[stock_code] = dict(original)
    if not prepared:
        return 0
    with get_session() as session:
        existing = {
            row.stock_code: row
            for row in session.query(CapitalFlowStockIndustryModel).filter(
                CapitalFlowStockIndustryModel.stock_code.in_(prepared),
            )
        }
        for stock_code, item in prepared.items():
            row = existing.get(stock_code)
            if row is None:
                row = CapitalFlowStockIndustryModel(stock_code=stock_code)
                session.add(row)
            row.l1_code = str(item.get("l1_code") or "")
            row.l1_name = normalize_industry_name(item.get("l1_name"))
            row.l2_code = str(item.get("l2_code") or "")
            row.l2_name = normalize_industry_name(item.get("l2_name"))
            row.source = source
            row.updated_at = datetime.now()
        session.commit()
    return len(prepared)


def aggregate_realtime_stock_flows(rows: Iterable[dict[str, Any]]) -> dict[DailyCategory, list[dict[str, Any]]]:
    definitions = {category: board_definitions(category) for category in ("industry", "subindustry")}
    with get_session() as session:
        memberships = {
            row.stock_code: row
            for row in session.query(CapitalFlowStockIndustryModel).all()
        }
    grouped: dict[str, dict[str, dict[str, Any]]] = {"industry": {}, "subindustry": {}}
    present: dict[tuple[str, str], set[str]] = defaultdict(set)
    for stock in rows:
        stock_code = str(stock.get("code") or stock.get("ts_code") or stock.get("f12") or "").split(".", 1)[0]
        membership = memberships.get(stock_code)
        if membership is None:
            continue
        source_updated_at = str(stock.get("source_updated_at") or stock.get("updated_at") or "")
        if not source_updated_at:
            source_timestamp = _number(stock.get("f124"))
            source_updated_at = datetime.fromtimestamp(source_timestamp).isoformat() if source_timestamp else ""
        for category, name, code in (
            ("industry", membership.l1_name, membership.l1_code),
            ("subindustry", membership.l2_name, membership.l2_code),
        ):
            board_key = canonical_board_key(category, name) if name else ""
            if not board_key or board_key not in definitions[category]:
                continue
            item = grouped[category].setdefault(
                board_key,
                {
                    "category": category,
                    "code": definitions[category][board_key].get("code") or code,
                    "name": name,
                    "change_pct": None,
                    "main_net_inflow_pct": None,
                    "source_updated_at": source_updated_at,
                },
            )
            item["source_updated_at"] = max(
                str(item.get("source_updated_at") or ""),
                source_updated_at,
            )
            for field in MONEY_FIELDS:
                value = _number(stock.get(field))
                if value is None and field == "main_net_inflow":
                    value = _number(stock.get("f62"))
                if value is not None:
                    item[field] = float(item.get(field) or 0.0) + value
                    present[(category, board_key)].add(field)
    for category in ("industry", "subindustry"):
        for board_key, item in grouped[category].items():
            for field in MONEY_FIELDS:
                if field not in present[(category, board_key)]:
                    item[field] = None
    return {
        "industry": list(grouped["industry"].values()),
        "subindustry": list(grouped["subindustry"].values()),
    }


def record_history_batch(
    trade_date: str,
    *,
    source: str,
    source_api: str,
    status: str,
    raw_count: int = 0,
    industry_count: int = 0,
    subindustry_count: int = 0,
    message: str = "",
) -> None:
    with get_session() as session:
        row = session.query(CapitalFlowHistoryBatchModel).filter(
            CapitalFlowHistoryBatchModel.trade_date == trade_date,
            CapitalFlowHistoryBatchModel.source_api == source_api,
        ).one_or_none()
        if row is None:
            row = CapitalFlowHistoryBatchModel(trade_date=trade_date, source_api=source_api)
            session.add(row)
        row.source = source
        row.status = status
        row.raw_count = raw_count
        row.industry_count = industry_count
        row.subindustry_count = subindustry_count
        row.message = message[:1000]
        row.updated_at = datetime.now()
        session.commit()


def daily_rows_by_board(category: DailyCategory, end_date: str, limit_days: int = 120) -> dict[str, list[dict[str, Any]]]:
    with get_session() as session:
        recent_dates = [
            item[0]
            for item in session.query(CapitalFlowDailyModel.trade_date).filter(
                CapitalFlowDailyModel.category == category,
                CapitalFlowDailyModel.trade_date <= end_date,
                CapitalFlowDailyModel.is_final.is_(True),
            ).distinct().order_by(CapitalFlowDailyModel.trade_date.desc()).limit(limit_days).all()
        ]
        if not recent_dates:
            return {}
        rows = session.query(CapitalFlowDailyModel).filter(
            CapitalFlowDailyModel.category == category,
            CapitalFlowDailyModel.trade_date >= min(recent_dates),
            CapitalFlowDailyModel.trade_date <= end_date,
            CapitalFlowDailyModel.is_final.is_(True),
        ).order_by(CapitalFlowDailyModel.trade_date.desc()).all()

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        items = grouped[row.board_key]
        if len(items) >= limit_days:
            continue
        items.append(
            {
                "trade_date": row.trade_date,
                "code": row.board_code,
                "name": row.board_name,
                "source": row.source,
                "source_api": row.source_api,
                "main_net_inflow": row.main_net_inflow,
                "super_large_net_inflow": row.super_large_net_inflow,
                "large_net_inflow": row.large_net_inflow,
                "medium_net_inflow": row.medium_net_inflow,
                "small_net_inflow": row.small_net_inflow,
            }
        )
    return {key: list(reversed(items)) for key, items in grouped.items()}
