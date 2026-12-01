from __future__ import annotations

from .data_sources import DataSourceRouter, DataSourceResult, get_data_source_router
from .data_sources.utils import code_only as _code_only
from .data_sources.utils import code_with_exchange, eastmoney_secid, safe_float as _safe_float, safe_int as _safe_int, sina_symbol


MarketDataSourceService = DataSourceRouter


def get_market_data_service() -> DataSourceRouter:
    return get_data_source_router()


__all__ = [
    "DataSourceResult",
    "MarketDataSourceService",
    "_code_only",
    "_safe_float",
    "_safe_int",
    "code_with_exchange",
    "eastmoney_secid",
    "get_market_data_service",
    "sina_symbol",
]
