from __future__ import annotations

import math
from datetime import datetime
from statistics import median
from typing import Any, Iterable


METHOD_VERSION = "market-pass-line-v1.0.0"
MIN_SOURCE_COVERAGE = 0.90
REFRESH_SECONDS = 30


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def calculate_market_pass_line(
    rows: Iterable[dict[str, Any]],
    *,
    total_stock_count: int | None = None,
    updated_at: datetime | str | None = None,
) -> dict[str, Any]:
    """Return the median daily return after removing no-trade and +/-10% tails."""
    materialized = list(rows)
    total_count = max(int(total_stock_count or len(materialized)), len(materialized), 0)
    priced_count = 0
    eligible_returns: list[float] = []
    extreme_excluded_count = 0
    no_trade_excluded_count = 0

    for row in materialized:
        change_pct = _finite_number(row.get("f3", row.get("change_pct")))
        if change_pct is None:
            continue
        priced_count += 1
        amount = _finite_number(row.get("f6", row.get("amount", row.get("turnover_amount"))))
        if amount is None or amount <= 0:
            no_trade_excluded_count += 1
            continue
        if change_pct <= -10 or change_pct >= 10:
            extreme_excluded_count += 1
            continue
        eligible_returns.append(change_pct)

    coverage = priced_count / total_count if total_count else 0.0
    sufficient = coverage >= MIN_SOURCE_COVERAGE and bool(eligible_returns)
    reference = round(float(median(eligible_returns)), 2) if sufficient else None
    timestamp = updated_at.isoformat() if isinstance(updated_at, datetime) else str(updated_at or datetime.now().isoformat())
    return {
        "pass_return_pct": reference,
        "pass_return_sample_count": len(eligible_returns),
        "pass_return_priced_count": priced_count,
        "pass_return_coverage": round(coverage, 4),
        "pass_return_status": "有效" if sufficient else "数据不足",
        "pass_return_is_stale": False,
        "pass_return_method_version": METHOD_VERSION,
        "pass_return_percentile": 50,
        "pass_return_refresh_seconds": REFRESH_SECONDS,
        "pass_return_updated_at": timestamp,
        "pass_return_extreme_excluded_count": extreme_excluded_count,
        "pass_return_no_trade_excluded_count": no_trade_excluded_count,
    }
