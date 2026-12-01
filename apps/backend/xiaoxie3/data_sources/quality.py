from __future__ import annotations

from typing import Any

from .models import DataSourceFields
from .utils import raw_field_summary


REQUIRED_FIELDS: dict[str, list[str]] = {
    "realtime_quotes": ["code", "name", "latest", "change_pct", "volume", "amount", "updated_at"],
    "minute_5m": ["time", "open", "high", "low", "close", "volume", "amount"],
    "index_quotes": ["code", "name", "latest", "change_pct", "volume", "amount", "updated_at"],
    "market_breadth": ["advance_count", "flat_count", "decline_count", "limit_up_count", "limit_down_count", "turnover_amount"],
    "capital_flow": ["code", "name", "main_net_inflow", "main_net_inflow_pct", "rank", "updated_at"],
    "sector_capital_flow": ["industry", "concept"],
    "dragon_tiger": ["trade_date", "code", "name", "reason", "buy_amount", "sell_amount", "net_amount"],
    "announcements": ["publish_time", "title", "url", "source", "related_codes"],
    "news": ["publish_time", "title", "url", "source", "related_codes"],
    "heatmap": ["code", "name", "industry", "price", "change_pct", "turnover_amount", "weight", "market_cap_yi", "board"],
    "stock_pool": ["code", "name", "pool", "position", "notes"],
    "trade_actions": ["trade_date", "trade_time", "code", "direction", "price", "shares"],
}


def inspect_fields(data_id: str, data: Any, raw_payload: Any = None) -> DataSourceFields:
    required = REQUIRED_FIELDS.get(data_id, [])
    candidates: list[dict[str, Any]] = []
    if isinstance(data, dict):
        candidates.append(data)
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        candidates.append(data[0])
    present = [field for field in required if any(field in candidate for candidate in candidates)]
    missing = [field for field in required if field not in present]
    return DataSourceFields(
        required=required,
        present=present,
        missing=missing,
        raw_summary=raw_field_summary(raw_payload if raw_payload is not None else data),
    )
