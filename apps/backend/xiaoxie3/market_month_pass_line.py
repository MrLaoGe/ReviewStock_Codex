"""Monthly aggregation for the market pass line."""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import exchange_calendars as xcals

from .homepage_cache import get_or_build
from .paths import RUNTIME_DIR


MONTHLY_CACHE_SECONDS = 30
MARKET_BREADTH_HISTORY_DIR = RUNTIME_DIR / "data_sources" / "market_breadth" / "history"


def _trading_days_in_month(reference_date: date) -> list[date]:
    month_start = reference_date.replace(day=1)
    try:
        calendar = xcals.get_calendar("XSHG")
        sessions = calendar.sessions_in_range(
            f"{month_start.isoformat()} 00:00",
            f"{reference_date.isoformat()} 23:59",
        )
        return [session.date() for session in sessions]
    except Exception:
        # A weekday fallback keeps the page usable if the calendar package is
        # unavailable; holidays remain visible as missing coverage.
        days: list[date] = []
        current = month_start
        while current <= reference_date:
            if current.weekday() < 5:
                days.append(current)
            current = date.fromordinal(current.toordinal() + 1)
        return days


def _parse_datetime(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            pass
    return fallback


def _is_valid_pass_line(payload: dict[str, Any]) -> bool:
    value = payload.get("pass_return_pct")
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and payload.get("pass_return_status") == "有效"
        and not bool(payload.get("pass_return_is_stale"))
        and not bool(payload.get("is_stale"))
    )


def _latest_valid_snapshot(day_directory: Path) -> dict[str, Any] | None:
    latest_payload: dict[str, Any] | None = None
    latest_at: datetime | None = None
    for path in day_directory.glob("*.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(document, dict) and document.get("status") == "过期":
            continue
        payload = document.get("data") if isinstance(document, dict) else None
        if not isinstance(payload, dict) or not _is_valid_pass_line(payload):
            continue
        try:
            modified_at = datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            modified_at = datetime.min
        captured_at = _parse_datetime(
            payload.get("pass_return_updated_at")
            or payload.get("source_updated_at")
            or payload.get("updated_at"),
            modified_at,
        )
        if latest_at is None or captured_at >= latest_at:
            latest_payload = payload
            latest_at = captured_at
    return latest_payload


def build_monthly_market_pass_line(
    *,
    reference_at: datetime | None = None,
    history_dir: Path | None = None,
    include_current_history: bool = True,
) -> dict[str, Any]:
    """Sum one latest valid pass-line value for each trading day in the month."""
    reference_at = reference_at or datetime.now()
    reference_date = reference_at.date()
    expected_days = _trading_days_in_month(reference_date)
    expected_day_set = {item.isoformat() for item in expected_days}
    source_dir = history_dir or MARKET_BREADTH_HISTORY_DIR
    values: list[float] = []

    if source_dir.exists():
        for day_directory in source_dir.glob(f"{reference_at:%Y-%m}-*"):
            if not day_directory.is_dir() or day_directory.name not in expected_day_set:
                continue
            if not include_current_history and day_directory.name == reference_date.isoformat():
                continue
            snapshot = _latest_valid_snapshot(day_directory)
            if snapshot is not None:
                values.append(float(snapshot["pass_return_pct"]))

    sample_day_count = len(values)
    expected_trading_day_count = len(expected_days)
    pass_return_pct = round(sum(values), 2) if values else None
    if not values:
        status = "数据不足"
    elif sample_day_count == expected_trading_day_count:
        status = "有效"
    else:
        status = "部分可用"

    return {
        "month": reference_at.strftime("%Y-%m"),
        "pass_return_pct": pass_return_pct,
        "sample_day_count": sample_day_count,
        "expected_trading_day_count": expected_trading_day_count,
        "coverage": round(sample_day_count / expected_trading_day_count, 4)
        if expected_trading_day_count
        else 0.0,
        "status": status,
        "is_stale": False,
        "updated_at": reference_at,
        "refresh_seconds": MONTHLY_CACHE_SECONDS,
    }


def get_monthly_market_pass_line(
    current_breadth: dict[str, Any] | None = None,
    *,
    reference_at: datetime | None = None,
    history_dir: Path | None = None,
) -> dict[str, Any]:
    """Use cached history and overlay the current live value when valid."""
    reference_at = reference_at or datetime.now()
    source_dir = history_dir or MARKET_BREADTH_HISTORY_DIR
    cache_key = (
        f"market_month_pass_line:{source_dir.resolve()}:{reference_at:%Y-%m}:"
        f"{reference_at.date().isoformat()}"
    )
    summary = dict(get_or_build(
        cache_key,
        MONTHLY_CACHE_SECONDS,
        lambda: build_monthly_market_pass_line(
            reference_at=reference_at,
            history_dir=source_dir,
            include_current_history=False,
        ),
    ))

    expected_days = _trading_days_in_month(reference_at.date())
    if (
        reference_at.date() not in set(expected_days)
        or not isinstance(current_breadth, dict)
        or not _is_valid_pass_line(current_breadth)
    ):
        return summary

    previous_count = int(summary["sample_day_count"])
    previous_total = float(summary["pass_return_pct"] or 0)
    sample_day_count = previous_count + 1
    expected_count = int(summary["expected_trading_day_count"])
    summary.update(
        {
            "pass_return_pct": round(previous_total + float(current_breadth["pass_return_pct"]), 2),
            "sample_day_count": sample_day_count,
            "coverage": round(sample_day_count / expected_count, 4) if expected_count else 0.0,
            "status": "有效" if sample_day_count == expected_count else "部分可用",
            "updated_at": _parse_datetime(
                current_breadth.get("pass_return_updated_at"),
                reference_at,
            ),
        }
    )
    return summary
