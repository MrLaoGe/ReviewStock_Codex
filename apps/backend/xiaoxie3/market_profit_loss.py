from __future__ import annotations

import json
import math
import os
import random
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .contracts import MarketEffectMetric, MarketProfitLossEffects
from .data_sources import get_data_source_router
from .market_crowding import MarketCrowdingStore, get_market_crowding_service, is_duckdb_file_lock_error
from .paths import WORKSPACE


METHOD_VERSION = "market-profit-loss-v1"
START_DATE = "2020-01-01"
BENCHMARK_CODE = "000985.CSI"
INDEX_CODES = ("000001.SH", "399006.SZ", "000688.SH", BENCHMARK_CODE)
ROLLING_DAYS = 120
POOL_TYPES = ("ztgc", "dtgc", "qsgc", "zbgc")
POOL_COVERAGE_MIN = 0.95
BAR_COVERAGE_MIN = 0.97
MATCH_COVERAGE_MIN = 0.99
BOOTSTRAP_SEED = 20260904
REPORT_DIR = WORKSPACE / "outputs" / "market_profit_loss"


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _rows(cursor: Any) -> list[dict[str, Any]]:
    names = [item[0] for item in cursor.description or []]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _load_json(value: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _safe_mean(values: Iterable[float]) -> float | None:
    values = [item for item in values if math.isfinite(item)]
    return round(sum(values) / len(values), 6) if values else None


def _safe_median(values: Iterable[float]) -> float | None:
    values = [item for item in values if math.isfinite(item)]
    return round(float(statistics.median(values)), 6) if values else None


def _rank_percentile(value: float | None, history: list[float]) -> float | None:
    if value is None or len(history) < ROLLING_DAYS:
        return None
    return sum(item <= value for item in history) / len(history)


def _score_level(score: float | None, *, loss: bool = False) -> str:
    if score is None:
        return "数据不足"
    if loss:
        return "高" if score >= 70 else "中" if score >= 40 else "低"
    return "强" if score >= 70 else "中" if score >= 40 else "弱"


class MarketProfitLossService:
    """Persisted, causal market-effect research. It never changes v8 by itself."""

    def __init__(self, store: MarketCrowdingStore | None = None) -> None:
        self.store = store or get_market_crowding_service().store
        self.router = get_data_source_router()
        self.ensure_schema()

    def ensure_schema(self) -> None:
        with self.store.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS market_effect_pool_members (
                    trade_date DATE, pool_type VARCHAR, code VARCHAR, source VARCHAR,
                    api VARCHAR, collected_at TIMESTAMP, coverage DOUBLE,
                    fallback_reason VARCHAR,
                    PRIMARY KEY (trade_date, pool_type, code)
                );
                CREATE TABLE IF NOT EXISTS market_effect_daily (
                    trade_date DATE PRIMARY KEY, status VARCHAR, universe_count INTEGER,
                    bar_coverage DOUBLE, pool_coverage DOUBLE, match_coverage DOUBLE,
                    source_summary VARCHAR, metrics_json VARCHAR, pool_status_json VARCHAR,
                    warnings_json VARCHAR, updated_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS market_effect_index_daily (
                    trade_date DATE, code VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE,
                    close DOUBLE, pre_close DOUBLE, volume DOUBLE, amount DOUBLE, source VARCHAR,
                    PRIMARY KEY (trade_date, code),
                    updated_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS market_effect_bar_audit (
                    trade_date DATE PRIMARY KEY, expected_count INTEGER, actual_count INTEGER,
                    coverage DOUBLE, source VARCHAR, status VARCHAR, error VARCHAR,
                    updated_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS market_effect_backtest_runs (
                    run_id VARCHAR PRIMARY KEY, method_version VARCHAR, created_at TIMESTAMP,
                    train_start DATE, train_end DATE, validation_start DATE, validation_end DATE,
                    test_start DATE, test_end DATE, data_coverage DOUBLE, model_enabled BOOLEAN,
                    validation_status VARCHAR, config_json VARCHAR, result_json VARCHAR
                );
                CREATE INDEX IF NOT EXISTS idx_market_effect_pool_date ON market_effect_pool_members(trade_date, pool_type);
                """
            )
            # Older builds keyed this table by date alone, which silently replaced
            # the other three index series on every same-day insert.
            index_schema = conn.execute("PRAGMA table_info('market_effect_index_daily')").fetchall()
            primary_key = [str(row[1]) for row in index_schema if bool(row[5])]
            if primary_key != ["trade_date", "code"]:
                conn.execute(
                    """
                    CREATE TABLE market_effect_index_daily_migrated (
                        trade_date DATE, code VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE,
                        close DOUBLE, pre_close DOUBLE, volume DOUBLE, amount DOUBLE, source VARCHAR,
                        updated_at TIMESTAMP,
                        PRIMARY KEY (trade_date, code)
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO market_effect_index_daily_migrated
                    (trade_date, code, close, source, updated_at)
                    SELECT trade_date, code, close, source, updated_at
                    FROM market_effect_index_daily
                    """
                )
                conn.execute("DROP TABLE market_effect_index_daily")
                conn.execute("ALTER TABLE market_effect_index_daily_migrated RENAME TO market_effect_index_daily")
            for statement in (
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS open DOUBLE",
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS high DOUBLE",
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS low DOUBLE",
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS pre_close DOUBLE",
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS volume DOUBLE",
                "ALTER TABLE market_effect_index_daily ADD COLUMN IF NOT EXISTS amount DOUBLE",
            ):
                conn.execute(statement)

    def _latest_trade_date(self) -> str | None:
        with self.store.connect() as conn:
            row = conn.execute("SELECT max(trade_date) FROM daily_bars").fetchone()
        return str(row[0]) if row and row[0] else None

    def breadth_history(self, before_date: str, limit: int = 120) -> list[dict[str, Any]]:
        """Return only completed, pre-date breadth observations for causal normalization."""
        with self.store.connect() as conn:
            rows = _rows(conn.execute(
                """
                SELECT metrics_json
                FROM market_effect_daily
                WHERE trade_date>=? AND trade_date<? AND status='正式冻结'
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                [START_DATE, before_date, max(1, int(limit))],
            ))
        return [_load_json(row.get("metrics_json")) for row in reversed(rows)]

    def _trading_dates(self, start_date: str, end_date: str) -> list[str]:
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT trade_date FROM market_effect_index_daily
                WHERE trade_date>=? AND trade_date<=?
                ORDER BY trade_date
                """,
                [start_date, end_date],
            ).fetchall()
        return [str(row[0]) for row in rows]

    def _store_pool(self, trade_date: str, pool_type: str, snapshot: dict[str, Any]) -> None:
        rows = snapshot.get("rows") if isinstance(snapshot.get("rows"), list) else []
        coverage = float(snapshot.get("coverage") or 0)
        source = str(snapshot.get("source") or "")
        api = str(snapshot.get("api") or "")
        fallback_reason = str(snapshot.get("fallback_reason") or "")
        now = datetime.now()
        values = []
        for row in rows:
            code = str(row.get("code") or "").strip()[:6]
            if code.isdigit() and len(code) == 6:
                values.append((trade_date, pool_type, code, source, api, now, coverage, fallback_reason))
        with self.store.connect() as conn:
            # A failed retry must clear the previous snapshot.  Otherwise a
            # transient source failure silently reuses stale pool members.
            conn.execute("DELETE FROM market_effect_pool_members WHERE trade_date=? AND pool_type=?", [trade_date, pool_type])
            if coverage > 0 and values:
                conn.executemany(
                    "INSERT OR REPLACE INTO market_effect_pool_members VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    values,
                )

    def collect_pools(self, trade_date: str) -> dict[str, Any]:
        snapshots: dict[str, Any] = {}
        # Historical pools are Tushare-first.  If Tushare lacks the field, the router
        # permits only a same-date Eastmoney fallback; Zhitu is intentionally excluded.
        pool_types = ("ztgc", "dtgc", "zbgc")
        with ThreadPoolExecutor(max_workers=len(pool_types), thread_name_prefix="market-effect-pool") as executor:
            futures = {executor.submit(self.router.historical_market_pool, pool_type, trade_date): pool_type for pool_type in pool_types}
            raw = {}
            for future in as_completed(futures):
                pool_type = futures[future]
                try:
                    raw[pool_type] = future.result()
                except Exception as exc:
                    raw[pool_type] = {
                        "rows": [], "coverage": 0.0, "source": "数据源失败", "api": "error",
                        "fallback_reason": type(exc).__name__, "warnings": [type(exc).__name__],
                    }
        for pool_type in pool_types:
            snapshot = raw[pool_type]
            self._store_pool(trade_date, pool_type, snapshot)
            snapshots[pool_type] = {
                "source": snapshot.get("source", ""),
                "api": snapshot.get("api", ""),
                "coverage": float(snapshot.get("coverage") or 0),
                "fallback_reason": snapshot.get("fallback_reason", ""),
                "rows": len(snapshot.get("rows") or []),
                "warnings": list(snapshot.get("warnings") or []),
            }
        # Eastmoney's strong-pool endpoint is accepted only for the current date
        # after the router validates qdate. Historical strong pools remain a
        # reproducible Tushare daily-bar derivation.
        strong_snapshot: dict[str, Any] = {}
        if trade_date == datetime.now().date().isoformat():
            strong_snapshot = self.router.historical_market_pool("qsgc", trade_date)
        if float(strong_snapshot.get("coverage") or 0) <= 0:
            strong_snapshot = self._derive_tushare_strong_pool(trade_date)
        self._store_pool(trade_date, "qsgc", strong_snapshot)
        snapshots["qsgc"] = {
            "source": strong_snapshot.get("source", ""),
            "api": strong_snapshot.get("api", ""),
            "coverage": float(strong_snapshot.get("coverage") or 0),
            "fallback_reason": strong_snapshot.get("fallback_reason", ""),
            "rows": len(strong_snapshot.get("rows") or []),
            "warnings": list(strong_snapshot.get("warnings") or []),
        }
        return snapshots

    def _derive_tushare_strong_pool(self, trade_date: str) -> dict[str, Any]:
        dates = self._trading_dates(START_DATE, trade_date)
        if trade_date not in dates:
            return {
                "rows": [], "source": "tushare_derived", "api": "daily_bars+limit_list_d",
                "coverage": 0.0, "fallback_reason": "交易日不在指数日历中", "warnings": ["交易日不在指数日历中"],
            }
        current_index = dates.index(trade_date)
        previous_60 = dates[max(0, current_index - 60):current_index]
        recent_20 = dates[max(0, current_index - 19):current_index + 1]
        if len(previous_60) < 60:
            return {
                "rows": [], "source": "tushare_derived", "api": "daily_bars+limit_list_d",
                "coverage": 0.0, "fallback_reason": "不足60个交易日，暂不派生强势池", "warnings": ["不足60个交易日，暂不派生强势池"],
            }
        with self.store.connect() as conn:
            today_rows = _rows(conn.execute(
                "SELECT code, high, close FROM daily_bars WHERE trade_date=? AND close IS NOT NULL AND close>0",
                [trade_date],
            ))
            prev_rows = _rows(conn.execute(
                f"SELECT code, max(high) AS max_high FROM daily_bars WHERE trade_date IN ({','.join(['?'] * len(previous_60))}) GROUP BY code",
                previous_60,
            ))
            limit_rows = _rows(conn.execute(
                f"SELECT code, count(DISTINCT trade_date) AS limit_days FROM market_effect_pool_members WHERE pool_type='ztgc' AND trade_date IN ({','.join(['?'] * len(recent_20))}) GROUP BY code",
                recent_20,
            ))
        prev_high = {str(row["code"]): _number(row.get("max_high")) for row in prev_rows}
        limit_days = {str(row["code"]): int(row.get("limit_days") or 0) for row in limit_rows}
        rows = []
        for row in today_rows:
            code = str(row.get("code") or "")
            high = _number(row.get("high"))
            prior_high = prev_high.get(code)
            is_new_high = high is not None and prior_high is not None and high >= prior_high
            is_recent_limit_strong = limit_days.get(code, 0) >= 2
            if is_new_high or is_recent_limit_strong:
                reason = "60日新高" if is_new_high else "近20日多次涨停"
                if is_new_high and is_recent_limit_strong:
                    reason = "60日新高且近20日多次涨停"
                rows.append({"code": code, "trade_date": trade_date, "name": "", "reason": reason})
        return {
            "rows": rows,
            "source": "tushare_derived",
            "api": "daily_bars+limit_list_d",
            "coverage": 1.0,
            "fallback_reason": "Tushare无强势池原生接口，按60日新高或近20日两次及以上涨停派生",
            "warnings": ["强势池为Tushare日线与涨停历史派生口径"],
        }

    def _bars_for_day(self, trade_date: str) -> dict[str, dict[str, float | None]]:
        with self.store.connect() as conn:
            rows = _rows(conn.execute(
                """
                SELECT code, open, close, change_pct FROM daily_bars
                WHERE trade_date=? AND close IS NOT NULL AND close>0
                """,
                [trade_date],
            ))
        return {
            str(row["code"]): {
                "open": _number(row.get("open")),
                "close": _number(row.get("close")),
                "change_pct": _number(row.get("change_pct")),
            }
            for row in rows
        }

    def _bar_audit(self, trade_date: str) -> dict[str, Any]:
        with self.store.connect() as conn:
            rows = _rows(conn.execute("SELECT * FROM market_effect_bar_audit WHERE trade_date=?", [trade_date]))
        return rows[0] if rows else {}

    def _backfill_daily_bars(self, trade_date: str) -> dict[str, Any]:
        """Fetch one unadjusted official daily cross-section and audit it atomically."""
        try:
            rows, source, _endpoint, _payload = self.router.tushare.daily(trade_date)
            expected = len(rows)
            prepared = [
                {
                    **row,
                    "source": "market-effect-history",
                    "source_status": "正式回补" if expected else "缺失",
                    "ohlcv_source": "tushare:daily",
                }
                for row in rows
            ]
            actual = self.store.upsert_daily_bars(prepared)
            coverage = min(1.0, actual / expected) if expected else 0.0
            status = "完成" if coverage >= BAR_COVERAGE_MIN else "部分完成"
            error = "" if expected else "daily:empty"
        except Exception as exc:
            expected = actual = 0
            coverage = 0.0
            source = "tushare"
            status = "失败"
            error = type(exc).__name__
        for attempt in range(6):
            try:
                with self.store.connect() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO market_effect_bar_audit VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                        [trade_date, expected, actual, coverage, source, status, error],
                    )
                break
            except Exception as exc:
                if not is_duckdb_file_lock_error(exc) or attempt == 5:
                    raise
                time.sleep(5 * (attempt + 1))
        return {"trade_date": trade_date, "expected": expected, "actual": actual, "coverage": coverage, "status": status, "error": error}

    def _write_bootstrap_progress(self, payload: dict[str, Any]) -> None:
        path = self.store.db_path.with_name("market-effect-bootstrap-progress.json")
        temporary = Path(f"{path}.tmp")
        temporary.write_text(_json(payload), encoding="utf-8")
        temporary.replace(path)

    def _read_bootstrap_progress(self) -> dict[str, Any]:
        path = self.store.db_path.with_name("market-effect-bootstrap-progress.json")
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _next_trade_date(self, trade_date: str) -> str | None:
        with self.store.connect() as conn:
            row = conn.execute("SELECT min(trade_date) FROM daily_bars WHERE trade_date>?", [trade_date]).fetchone()
        return str(row[0]) if row and row[0] else None

    def _pool_codes(self, trade_date: str) -> dict[str, set[str]]:
        with self.store.connect() as conn:
            rows = _rows(conn.execute(
                "SELECT pool_type, code FROM market_effect_pool_members WHERE trade_date=?", [trade_date]
            ))
        result = {pool_type: set() for pool_type in POOL_TYPES}
        for row in rows:
            pool_type = str(row.get("pool_type") or "")
            if pool_type in result:
                result[pool_type].add(str(row.get("code") or ""))
        return result

    @staticmethod
    def _pool_return(codes: set[str], today: dict[str, dict[str, float | None]], next_day: dict[str, dict[str, float | None]]) -> tuple[dict[str, float | None], int, int]:
        close_to_open: list[float] = []
        close_to_close: list[float] = []
        for code in codes:
            close = _number(today.get(code, {}).get("close"))
            next_open = _number(next_day.get(code, {}).get("open"))
            next_close = _number(next_day.get(code, {}).get("close"))
            if close is None or close <= 0:
                continue
            if next_open is not None and next_open > 0:
                close_to_open.append((next_open / close - 1) * 100)
            if next_close is not None and next_close > 0:
                close_to_close.append((next_close / close - 1) * 100)
        valid = len(close_to_close)
        return {
            "open_return": _safe_mean(close_to_open),
            "close_return": _safe_mean(close_to_close),
            "win_rate": round(sum(item > 0 for item in close_to_close) / valid, 6) if valid else None,
            "median_return": _safe_median(close_to_close),
        }, valid, len(codes)

    def calculate_day(self, trade_date: str, pool_status: dict[str, Any] | None = None) -> dict[str, Any]:
        today = self._bars_for_day(trade_date)
        next_date = self._next_trade_date(trade_date)
        next_day = self._bars_for_day(next_date) if next_date else {}
        pools = self._pool_codes(trade_date)
        if pool_status is None:
            pool_status = {pool: {"coverage": 1.0 if pools[pool] else 0.0, "rows": len(pools[pool])} for pool in POOL_TYPES}
        universe = len(today)
        bar_audit = self._bar_audit(trade_date)
        bar_coverage = float(bar_audit.get("coverage") or 0.0)
        pool_coverages: list[float] = []
        for pool in POOL_TYPES:
            payload = pool_status.get(pool, {})
            coverage = _number(payload.get("coverage")) if isinstance(payload, dict) else None
            pool_coverages.append(float(coverage) if coverage is not None else 0.0)
        pool_coverage = _safe_mean(pool_coverages) or 0.0
        up = pools["ztgc"]
        down = pools["dtgc"]
        strong = pools["qsgc"]
        broken = pools["zbgc"]
        up_returns, up_matched, up_total = self._pool_return(up, today, next_day)
        down_returns, down_matched, down_total = self._pool_return(down, today, next_day)
        matched_total = up_matched + down_matched
        source_total = up_total + down_total
        match_coverage = matched_total / source_total if source_total else 0.0
        changes = [_number(item.get("change_pct")) for item in today.values()]
        changes = [item for item in changes if item is not None]
        metrics = {
            "limit_up_count": len(up),
            "limit_down_count": len(down),
            "strong_count": len(strong),
            "broken_count": len(broken),
            "advance_ratio": round(sum(item > 0 for item in changes) / universe, 6) if universe else None,
            "decline_ratio": round(sum(item < 0 for item in changes) / universe, 6) if universe else None,
            "limit_up_rate": round(len(up) / universe, 8) if universe else None,
            "limit_down_rate": round(len(down) / universe, 8) if universe else None,
            "net_limit_rate": round((len(up) - len(down)) / universe, 8) if universe else None,
            "strong_rate": round(len(strong) / universe, 8) if universe else None,
            "broken_rate": round(len(broken) / max(len(up) + len(broken), 1), 8),
            "crash_breadth": round(sum(item <= -5 for item in changes) / universe, 8) if universe else None,
            "limit_up_open_return": up_returns["open_return"],
            "limit_up_close_return": up_returns["close_return"],
            "limit_up_win_rate": up_returns["win_rate"],
            "limit_up_median_return": up_returns["median_return"],
            "limit_down_open_return": down_returns["open_return"],
            "limit_down_close_return": down_returns["close_return"],
            "limit_down_win_rate": down_returns["win_rate"],
            "limit_down_median_return": down_returns["median_return"],
            "next_trade_date": next_date,
        }
        complete = bar_coverage >= BAR_COVERAGE_MIN and pool_coverage >= POOL_COVERAGE_MIN and (source_total == 0 or match_coverage >= MATCH_COVERAGE_MIN)
        warnings = []
        if bar_coverage < BAR_COVERAGE_MIN:
            warnings.append(f"日线覆盖率 {bar_coverage:.1%} 低于 {BAR_COVERAGE_MIN:.0%}")
        if pool_coverage < POOL_COVERAGE_MIN:
            warnings.append(f"市场池覆盖率 {pool_coverage:.1%} 低于 {POOL_COVERAGE_MIN:.0%}")
        if source_total and match_coverage < MATCH_COVERAGE_MIN:
            warnings.append(f"次日价格匹配率 {match_coverage:.1%} 低于 {MATCH_COVERAGE_MIN:.0%}")
        payload = {
            "trade_date": trade_date,
            "status": "正式冻结" if complete else "部分可用",
            "universe_count": universe,
            "bar_coverage": bar_coverage,
            "pool_coverage": pool_coverage,
            "match_coverage": match_coverage,
            "metrics": metrics,
            "pool_status": pool_status,
            "warnings": warnings,
        }
        source_names = sorted({str(item.get("source") or "") for item in pool_status.values() if str(item.get("source") or "")})
        source_summary = " + ".join(source_names) or "Tushare/东方财富情绪池不可用"
        with self.store.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO market_effect_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                [trade_date, payload["status"], universe, bar_coverage, pool_coverage, match_coverage,
                 source_summary, _json(metrics), _json(pool_status), _json(warnings)],
            )
        return payload

    def refresh_official(self, trade_date: str | None = None, *, collect: bool = True) -> dict[str, Any]:
        target = trade_date or self._latest_trade_date()
        if not target:
            return {"ok": False, "message": "本地正式日线不足，无法冻结赚钱/亏钱指数"}
        pools = self.collect_pools(target) if collect else None
        result = self.calculate_day(target, pools)
        return {"ok": True, **result}

    def _backfill_indexes(self, start_date: str, end_date: str) -> dict[str, Any]:
        results: dict[str, Any] = {}
        for code in INDEX_CODES:
            try:
                rows_by_date: dict[str, dict[str, Any]] = {}
                sources: set[str] = set()
                cursor = datetime.strptime(start_date, "%Y-%m-%d").date()
                finish = datetime.strptime(end_date, "%Y-%m-%d").date()
                while cursor <= finish:
                    chunk_end = min(datetime(cursor.year, 12, 31).date(), finish)
                    rows, source, _endpoint, _payload = self.router.tushare.index_daily(
                        code,
                        cursor.isoformat(),
                        chunk_end.isoformat(),
                    )
                    sources.add(str(source))
                    for row in rows:
                        trade_date = str(row.get("trade_date") or "")
                        if trade_date:
                            rows_by_date[trade_date] = row
                    cursor = chunk_end + timedelta(days=1)
                with self.store.connect() as conn:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO market_effect_index_daily
                        (trade_date, code, open, high, low, close, pre_close, volume, amount, source, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        """,
                        [(
                            trade_date, code, row.get("open"), row.get("high"), row.get("low"),
                            row.get("close"), row.get("pre_close"), row.get("volume"), row.get("amount"),
                            "+".join(sorted(sources)),
                        ) for trade_date, row in rows_by_date.items()],
                    )
                results[code] = {"ok": True, "rows": len(rows_by_date), "source": "+".join(sorted(sources))}
            except Exception as exc:
                results[code] = {"ok": False, "rows": 0, "error": type(exc).__name__}
        return results

    def _backfill_index(self, start_date: str, end_date: str) -> dict[str, Any]:
        """Backward-compatible benchmark-only wrapper for older callers."""
        try:
            rows_by_date: dict[str, dict[str, Any]] = {}
            sources: set[str] = set()
            cursor = datetime.strptime(start_date, "%Y-%m-%d").date()
            finish = datetime.strptime(end_date, "%Y-%m-%d").date()
            while cursor <= finish:
                chunk_end = min(datetime(cursor.year, 12, 31).date(), finish)
                rows, source, _endpoint, _payload = self.router.tushare.index_daily(
                    BENCHMARK_CODE,
                    cursor.isoformat(),
                    chunk_end.isoformat(),
                )
                sources.add(str(source))
                for row in rows:
                    trade_date = str(row.get("trade_date") or "")
                    if trade_date:
                        rows_by_date[trade_date] = row
                cursor = chunk_end + timedelta(days=1)
        except Exception as exc:
            return {"ok": False, "message": f"中证全指历史获取失败：{type(exc).__name__}"}
        with self.store.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO market_effect_index_daily
                (trade_date, code, open, high, low, close, pre_close, volume, amount, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                [(
                    trade_date, BENCHMARK_CODE, row.get("open"), row.get("high"), row.get("low"),
                    row.get("close"), row.get("pre_close"), row.get("volume"), row.get("amount"),
                    "+".join(sorted(sources)),
                ) for trade_date, row in rows_by_date.items()],
            )
        return {"ok": True, "rows": len(rows_by_date), "source": "+".join(sorted(sources))}

    def bootstrap(self, *, start_date: str = START_DATE, end_date: str | None = None, max_days: int | None = None) -> dict[str, Any]:
        end = end_date or self._latest_trade_date()
        if not end:
            return {"ok": False, "message": "本地正式日线不足，无法启动历史回补"}
        index_result = self._backfill_indexes(start_date, end)
        dates = self._trading_dates(start_date, end)
        if max_days is not None:
            dates = dates[:max(0, int(max_days))]
        prior_progress = self._read_bootstrap_progress()
        resume_date = str(prior_progress.get("current_trade_date") or "")
        processed_dates = set(str(item) for item in prior_progress.get("processed_trade_dates", []) if item)
        if (
            max_days is None
            and prior_progress.get("status") == "回补中"
            and prior_progress.get("phase") == "市场池与收益结算"
            and resume_date
        ):
            if processed_dates:
                dates = [trade_date for trade_date in dates if trade_date not in processed_dates]
            elif resume_date:
                processed_dates = {trade_date for trade_date in dates if trade_date <= resume_date}
                dates = [trade_date for trade_date in dates if trade_date > resume_date]
        daily_completed = 0
        daily_errors: list[str] = []
        for index, trade_date in enumerate(dates, start=1):
            audit = self._bar_audit(trade_date)
            if float(audit.get("coverage") or 0.0) >= BAR_COVERAGE_MIN:
                daily_completed += 1
                continue
            result = self._backfill_daily_bars(trade_date)
            if result["status"] == "完成":
                daily_completed += 1
            else:
                daily_errors.append(f"{trade_date}:{result['error'] or result['status']}")
            self._write_bootstrap_progress({
                "status": "回补中", "phase": "未复权日线", "current_trade_date": trade_date,
                "completed_days": daily_completed, "requested_days": len(dates), "processed_days": index,
                "errors": daily_errors[-20:], "updated_at": datetime.now().isoformat(),
            })

        completed = 0
        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="market-effect-day") as executor:
            futures = {executor.submit(self._process_effect_day, trade_date): trade_date for trade_date in dates}
            for index, future in enumerate(as_completed(futures), start=1):
                trade_date, error = future.result()
                if error:
                    errors.append(f"{trade_date}:{error}")
                else:
                    completed += 1
                self._write_bootstrap_progress({
                    "status": "回补中", "phase": "市场池与收益结算", "current_trade_date": trade_date,
                    "completed_days": completed, "requested_days": len(dates), "processed_days": index,
                    "daily_bar_completed": daily_completed, "errors": [*daily_errors, *errors][-20:],
                    "processed_trade_dates": sorted([*processed_dates, trade_date]),
                    "updated_at": datetime.now().isoformat(),
                })
                processed_dates.add(trade_date)
        result = {
            "ok": completed > 0, "start_date": start_date, "end_date": end,
            "completed_days": completed, "daily_bar_completed": daily_completed,
            "requested_days": len(dates), "index": index_result,
            "errors": [*daily_errors, *errors][:20],
        }
        self._write_bootstrap_progress({"status": "已完成", **result, "updated_at": datetime.now().isoformat()})
        return result

    def _daily_row(self, trade_date: str) -> dict[str, Any] | None:
        with self.store.connect() as conn:
            rows = _rows(conn.execute("SELECT * FROM market_effect_daily WHERE trade_date=?", [trade_date]))
        return rows[0] if rows else None

    def _process_effect_day(self, trade_date: str) -> tuple[str, str | None]:
        existing = self._daily_row(trade_date)
        if existing and existing.get("status") == "正式冻结":
            return trade_date, None
        try:
            pools = self.collect_pools(trade_date)
            self.calculate_day(trade_date, pools)
            return trade_date, None
        except Exception as exc:
            return trade_date, type(exc).__name__

    def _daily_rows(self) -> list[dict[str, Any]]:
        with self.store.connect() as conn:
            rows = _rows(conn.execute("SELECT * FROM market_effect_daily WHERE trade_date>=? ORDER BY trade_date", [START_DATE]))
        for row in rows:
            row["trade_date"] = str(row["trade_date"])
            row["metrics"] = _load_json(row.pop("metrics_json", "{}"))
            row["warnings"] = json.loads(str(row.pop("warnings_json", "[]")) or "[]")
        return rows

    @staticmethod
    def _factor_values(metrics: dict[str, Any], kind: str) -> dict[str, float | None]:
        direct = {
            "profit": {
                "打板次日收盘收益": metrics.get("limit_up_close_return"),
                "打板胜率": metrics.get("limit_up_win_rate"),
                "打板中位数收益": metrics.get("limit_up_median_return"),
                "净涨停率": metrics.get("net_limit_rate"),
                "强势池率": metrics.get("strong_rate"),
            },
            "loss": {
                "涨停负溢价": None if _number(metrics.get("limit_up_close_return")) is None else -float(metrics["limit_up_close_return"]),
                "跌停延续亏损": None if _number(metrics.get("limit_down_close_return")) is None else -float(metrics["limit_down_close_return"]),
                "跌停率": metrics.get("limit_down_rate"),
                "炸板率": metrics.get("broken_rate"),
                "极端下跌广度": metrics.get("crash_breadth"),
            },
        }
        return {key: _number(value) for key, value in direct[kind].items()}

    @staticmethod
    def _spearman_corr(series: pd.Series, target: pd.Series) -> float | None:
        ranked_series = series.rank(method="average")
        ranked_target = target.rank(method="average")
        score = ranked_series.corr(ranked_target)
        if score is None or not math.isfinite(float(score)):
            return None
        return float(score)

    @staticmethod
    def _bootstrap_ic(values: list[float], targets: list[float], seed: int) -> tuple[float | None, float | None, float | None, float | None]:
        if len(values) < 50:
            return None, None, None, None
        series = pd.Series(values)
        target = pd.Series(targets)
        ic = MarketProfitLossService._spearman_corr(series, target)
        if ic is None:
            return None, None, None, None
        rng = random.Random(seed)
        samples: list[float] = []
        n = len(values)
        for _ in range(300):
            indexes: list[int] = []
            while len(indexes) < n:
                start = rng.randrange(n)
                indexes.extend((start + offset) % n for offset in range(5))
            selection = indexes[:n]
            score = MarketProfitLossService._spearman_corr(
                series.iloc[selection].reset_index(drop=True),
                target.iloc[selection].reset_index(drop=True),
            )
            if score is not None:
                samples.append(score)
        if not samples:
            return float(ic), None, None, None
        samples.sort()
        lower = samples[max(0, int(len(samples) * 0.025) - 1)]
        upper = samples[min(len(samples) - 1, int(len(samples) * 0.975))]
        deviation = statistics.pstdev(samples)
        icir = float(ic) / deviation if deviation > 0 else None
        return float(ic), lower, upper, icir

    def _benchmark_targets(self) -> dict[str, tuple[float, float]]:
        series = self._benchmark_series()
        dates = list(series)
        closes = [series[date][0] for date in dates]
        targets: dict[str, tuple[float, float]] = {}
        for index, date in enumerate(dates[:-5]):
            base = closes[index]
            future = closes[index + 5]
            path = closes[index + 1:index + 6]
            if base > 0 and path:
                targets[date] = ((future / base - 1) * 100, max((1 - close / base) * 100 for close in path))
        return targets

    def _benchmark_series(self) -> dict[str, tuple[float, float | None]]:
        with self.store.connect() as conn:
            rows = _rows(conn.execute(
                "SELECT trade_date, close FROM market_effect_index_daily WHERE code=? AND trade_date>=? ORDER BY trade_date",
                [BENCHMARK_CODE, START_DATE],
            ))
        closes = [float(row["close"]) for row in rows if _number(row.get("close"))]
        dates = [str(row["trade_date"]) for row in rows if _number(row.get("close"))]
        result: dict[str, tuple[float, float | None]] = {}
        for index, date in enumerate(dates):
            next_return = None
            if index + 1 < len(closes) and closes[index] > 0:
                next_return = closes[index + 1] / closes[index] - 1
            result[date] = (closes[index], next_return)
        return result

    @staticmethod
    def _metric_summary(
        selected: list[dict[str, Any]],
        targets: dict[str, tuple[float, float]],
        kind: str,
        target_index: int,
    ) -> dict[str, Any]:
        pairs = [
            (float(row[f"{kind}_score"]), float(targets[row["trade_date"]][target_index]))
            for row in selected
            if _number(row.get(f"{kind}_score")) is not None and row["trade_date"] in targets
        ]
        values = [item[0] for item in pairs]
        target_values = [item[1] for item in pairs]
        ic, lower, upper, icir = MarketProfitLossService._bootstrap_ic(
            values,
            target_values,
            BOOTSTRAP_SEED + target_index + (17 if kind == "loss" else 0),
        )
        if not pairs:
            return {
                "samples": 0, "ic": None, "ci95": [None, None], "icir": None,
                "directional_hit_rate": None, "low": None, "high": None, "spread": None,
                "annual": [],
            }
        ordered = sorted(pairs, key=lambda item: item[0])
        bucket = max(1, len(ordered) // 5)
        low_mean = _safe_mean(item[1] for item in ordered[:bucket])
        high_mean = _safe_mean(item[1] for item in ordered[-bucket:])
        score_median = statistics.median(values)
        target_median = statistics.median(target_values)
        directional_hits = [
            (score >= score_median) == (target >= target_median)
            for score, target in pairs
        ]

        annual: list[dict[str, Any]] = []
        years = sorted({str(row["trade_date"])[:4] for row in selected})
        for year in years:
            year_rows = [row for row in selected if str(row["trade_date"])[:4] == year]
            year_pairs = [
                (float(row[f"{kind}_score"]), float(targets[row["trade_date"]][target_index]))
                for row in year_rows
                if _number(row.get(f"{kind}_score")) is not None and row["trade_date"] in targets
            ]
            year_values = [item[0] for item in year_pairs]
            year_targets = [item[1] for item in year_pairs]
            year_ic, year_lower, year_upper, year_icir = MarketProfitLossService._bootstrap_ic(
                year_values,
                year_targets,
                BOOTSTRAP_SEED + int(year),
            )
            year_hit = None
            if year_pairs:
                year_score_median = statistics.median(year_values)
                year_target_median = statistics.median(year_targets)
                year_hit = _safe_mean([
                    float((score >= year_score_median) == (target >= year_target_median))
                    for score, target in year_pairs
                ])
            annual.append({
                "year": year,
                "samples": len(year_pairs),
                "ic": year_ic,
                "ci95": [year_lower, year_upper],
                "icir": year_icir,
                "directional_hit_rate": round(year_hit, 6) if year_hit is not None else None,
            })
        return {
            "samples": len(pairs),
            "ic": ic,
            "ci95": [lower, upper],
            "icir": icir,
            "directional_hit_rate": round(sum(directional_hits) / len(directional_hits), 6),
            "low": low_mean,
            "high": high_mean,
            "spread": None if low_mean is None or high_mean is None else round(high_mean - low_mean, 6),
            "annual": annual,
        }

    @staticmethod
    def _position_replay(
        scored: list[dict[str, Any]],
        benchmark: dict[str, tuple[float, float | None]],
    ) -> dict[str, Any]:
        rows: list[tuple[str, float, float]] = []
        for row in scored:
            date = str(row.get("trade_date") or "")
            profit = _number(row.get("profit_score"))
            loss = _number(row.get("loss_score"))
            next_return = benchmark.get(date, (0.0, None))[1]
            if not date or profit is None or loss is None or next_return is None:
                continue
            position = max(0.0, min(100.0, (profit + (100.0 - loss)) / 2.0))
            rows.append((date, position, float(next_return)))
        if not rows:
            return {"samples": 0, "costs": {}}
        results: dict[str, Any] = {"samples": len(rows), "costs": {}}
        for cost_bps in (0, 10, 20):
            equity = 1.0
            peak = equity
            max_drawdown = 0.0
            daily_returns: list[float] = []
            turnover: list[float] = []
            previous_position = 0.0
            for _date, position, next_return in rows:
                turn = abs(position - previous_position) / 100.0
                cost = turn * cost_bps / 10_000.0
                net_return = position / 100.0 * next_return - cost
                equity *= 1.0 + net_return
                peak = max(peak, equity)
                max_drawdown = min(max_drawdown, equity / peak - 1.0)
                daily_returns.append(net_return)
                turnover.append(turn)
                previous_position = position
            mean_return = statistics.fmean(daily_returns)
            deviation = statistics.pstdev(daily_returns)
            results["costs"][str(cost_bps)] = {
                "total_return": round((equity - 1.0) * 100, 6),
                "annualized_return": round(((equity ** (252 / len(rows))) - 1.0) * 100, 6) if equity > 0 else None,
                "max_drawdown": round(max_drawdown * 100, 6),
                "sharpe": round(mean_return / deviation * math.sqrt(252), 6) if deviation > 0 else None,
                "average_daily_turnover": round(statistics.fmean(turnover) * 100, 6),
            }
        return results

    def run_backtest(self) -> dict[str, Any]:
        rows = [row for row in self._daily_rows() if row["trade_date"] >= START_DATE]
        targets = self._benchmark_targets()
        joined = [row for row in rows if row["trade_date"] in targets and row.get("status") == "正式冻结"]
        train = [row for row in joined if START_DATE <= row["trade_date"] <= "2023-12-31"]
        validation = [row for row in joined if "2024-01-01" <= row["trade_date"] <= "2025-12-31"]
        test = [row for row in joined if row["trade_date"] >= "2026-01-01"]
        factor_result: dict[str, Any] = {}
        weights: dict[str, dict[str, float]] = {"profit": {}, "loss": {}}
        for kind, target_index in (("profit", 0), ("loss", 1)):
            candidates = list(self._factor_values({}, kind))
            for factor in candidates:
                pairs = []
                for row in train:
                    value = self._factor_values(row["metrics"], kind).get(factor)
                    target = targets[row["trade_date"]][target_index]
                    if value is not None:
                        pairs.append((value, target))
                ic, lower, upper, icir = self._bootstrap_ic([item[0] for item in pairs], [item[1] for item in pairs], BOOTSTRAP_SEED + len(factor))
                accepted = bool(lower is not None and lower > 0 and icir is not None and icir > 0)
                factor_result[f"{kind}:{factor}"] = {"samples": len(pairs), "ic": ic, "ci95": [lower, upper], "icir": icir, "accepted": accepted}
                if accepted:
                    weights[kind][factor] = float(icir)
            total = sum(weights[kind].values())
            if total:
                weights[kind] = {key: round(value / total, 8) for key, value in weights[kind].items()}
        scored = self._score_history(joined, weights)
        by_date = {row["trade_date"]: row for row in scored}

        def scored_population(population: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                by_date[row["trade_date"]]
                for row in population
                if row["trade_date"] in by_date
            ]

        validation_scored = scored_population(validation)
        test_scored = scored_population(test)
        validation_result = {
            "profit": self._metric_summary(validation_scored, targets, "profit", 0),
            "loss": self._metric_summary(validation_scored, targets, "loss", 1),
        }
        test_result = {
            "profit": self._metric_summary(test_scored, targets, "profit", 0),
            "loss": self._metric_summary(test_scored, targets, "loss", 1),
        }
        coverage = _safe_mean([min(float(row["bar_coverage"] or 0), float(row["pool_coverage"] or 0), float(row["match_coverage"] or 0)) for row in joined]) or 0.0
        directional_pass = all(
            _number(result.get("ic")) is not None
            and isinstance(result.get("ci95"), list)
            and result["ci95"][0] is not None
            and float(result["ci95"][0]) > 0
            and (_number(result.get("directional_hit_rate")) or 0) >= 0.50
            for result in (
                validation_result["profit"], validation_result["loss"],
                test_result["profit"], test_result["loss"],
            )
        )
        # Historical v8 factor snapshots do not contain the raw daily inputs needed for
        # an honest comparison.  Keep the new model disabled until that replay exists.
        v8_comparison = {"available": False, "passed": False, "reason": "缺少可重放的历史v8原始因子快照"}
        position_replay = self._position_replay(scored, self._benchmark_series())
        model_enabled = False
        if coverage < POOL_COVERAGE_MIN:
            validation_status = "研究观察"
        elif not directional_pass:
            validation_status = "研究观察"
        else:
            # A positive spread is necessary but not sufficient.  The release
            # gate also requires an honest historical v8 comparison and a
            # position/cost replay; until those exist, this remains research.
            validation_status = "研究观察" if not v8_comparison.get("passed") else "通过"
        bar_coverage = _safe_mean([float(row.get("bar_coverage") or 0) for row in rows]) or 0.0
        pool_coverage = _safe_mean([float(row.get("pool_coverage") or 0) for row in rows]) or 0.0
        match_coverage = _safe_mean([float(row.get("match_coverage") or 0) for row in rows]) or 0.0
        result = {
            "method_version": METHOD_VERSION,
            "coverage": coverage,
            "bar_coverage": bar_coverage,
            "pool_coverage": pool_coverage,
            "match_coverage": match_coverage,
            "formal_days": len(joined),
            "joined_days": len(joined),
            "data_gate_reason": (
                "市场池覆盖率低于95%或池成员次日价格匹配率低于99%"
                if coverage < POOL_COVERAGE_MIN
                else v8_comparison.get("reason", "未满足v8对照与仓位成本回放发布门槛")
                if not v8_comparison.get("passed")
                else "无"
            ),
            "weights": weights,
            "factors": factor_result,
            "validation": validation_result,
            "test": test_result,
            "position_replay": position_replay,
            "v8_comparison": v8_comparison,
            "model_enabled": model_enabled,
            "validation_status": validation_status,
            "splits": {"train": [START_DATE, "2023-12-31"], "validation": ["2024-01-01", "2025-12-31"], "test": ["2026-01-01", "latest"]},
        }
        run_id = f"{METHOD_VERSION}-{uuid.uuid4().hex[:12]}"
        with self.store.connect() as conn:
            conn.execute(
                "INSERT INTO market_effect_backtest_runs VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [run_id, METHOD_VERSION, START_DATE, "2023-12-31", "2024-01-01", "2025-12-31", "2026-01-01", None,
                 coverage, model_enabled, validation_status, _json({"benchmark": BENCHMARK_CODE, "rolling_days": ROLLING_DAYS, "seed": BOOTSTRAP_SEED}), _json(result)],
            )
        self._write_report(run_id, result)
        return {"run_id": run_id, **result}

    @staticmethod
    def _write_report(run_id: str, result: dict[str, Any]) -> None:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        report = [
            "# A股赚钱/亏钱指数回测报告",
            "",
            f"- 运行：`{run_id}`",
            f"- 方法：`{METHOD_VERSION}`",
            f"- 数据覆盖：{float(result.get('coverage') or 0):.1%}",
            f"- 验证状态：{result.get('validation_status') or '未回测'}",
            f"- 是否纳入风险/机遇/仓位：{'是' if result.get('model_enabled') else '否'}",
            "",
            "## 数据质量",
            "",
            f"- 日线有效覆盖：{float(result.get('bar_coverage') or 0):.1%}（门槛 {BAR_COVERAGE_MIN:.0%}）",
            f"- 市场池交易日覆盖：{float(result.get('pool_coverage') or 0):.1%}（门槛 {POOL_COVERAGE_MIN:.0%}）",
            f"- 池成员次日价格匹配：{float(result.get('match_coverage') or 0):.1%}（门槛 {MATCH_COVERAGE_MIN:.0%}）",
            f"- 正式冻结日：{int(result.get('formal_days') or 0)}；有效回测日：{int(result.get('joined_days') or 0)}",
            f"- 阻断原因：{result.get('data_gate_reason') or '无'}",
            "",
            "## 时间切分",
            "",
            f"- 训练：{START_DATE} 至 2023-12-31",
            "- 因子选择：2024-01-01 至 2025-12-31",
            "- 独立样本：2026-01-01 至最新完整交易日",
            "",
            "## 因子权重",
            "",
            "```json",
            json.dumps(result.get("weights") or {}, ensure_ascii=False, indent=2),
            "```",
            "",
            "## 验证结果",
            "",
            "```json",
            json.dumps({"validation": result.get("validation"), "test": result.get("test"), "v8_comparison": result.get("v8_comparison")}, ensure_ascii=False, indent=2),
            "```",
            "",
            "## 仓位与成本回放",
            "",
            "仓位规则：`(赚钱指数 + (100 - 亏钱指数)) / 2`，范围限制为0%至100%；信号在收盘形成，作用于下一交易日中证全指收盘收益。成本按仓位变动比例计入。",
            "",
            "```json",
            json.dumps(result.get("position_replay") or {}, ensure_ascii=False, indent=2),
            "```",
            "",
            "本报告只用于研究与复盘。次日收盘收益不代表涨停价可成交；未完成 v8 历史重放对照时，模型必须保持研究观察。",
        ]
        encoded = "\n".join(report) + "\n"
        (REPORT_DIR / f"{run_id}.md").write_text(encoded, encoding="utf-8")
        (REPORT_DIR / "latest.md").write_text(encoded, encoding="utf-8")

    def _score_history(self, rows: list[dict[str, Any]], weights: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
        history: dict[str, dict[str, list[float]]] = {"profit": {}, "loss": {}}
        output = []
        for row in rows:
            scored = {"trade_date": row["trade_date"]}
            for kind in ("profit", "loss"):
                values = self._factor_values(row["metrics"], kind)
                components: dict[str, float | None] = {}
                active_weight = 0.0
                score_total = 0.0
                for factor, weight in weights[kind].items():
                    value = values.get(factor)
                    percentile = _rank_percentile(value, history[kind].setdefault(factor, [])[-ROLLING_DAYS:])
                    components[factor] = None if percentile is None else round(percentile * 100, 2)
                    if percentile is not None:
                        score_total += weight * percentile * 100
                        active_weight += weight
                scored[f"{kind}_score"] = round(score_total / active_weight, 2) if active_weight > 0 else None
                scored[f"{kind}_components"] = components
                for factor, value in values.items():
                    if value is not None:
                        history[kind].setdefault(factor, []).append(value)
            output.append(scored)
        return output

    def estimate_intraday_effects(self, breadth: dict[str, Any] | None = None, captured: datetime | None = None) -> MarketProfitLossEffects:
        """Estimate current-session effects from the live market breadth snapshot.

        Official next-session pool returns remain frozen in ``latest_effects``.
        This estimate is display-only and never enables the v9 model.
        """
        official = self.latest_effects()
        data = breadth if isinstance(breadth, dict) else {}
        advance = _number(data.get("advance_count"))
        decline = _number(data.get("decline_count"))
        flat = _number(data.get("flat_count")) or 0.0
        total = _number(data.get("stock_count")) or sum(value or 0.0 for value in (advance, decline, flat))
        if total <= 0 or advance is None or decline is None:
            return official

        advance_ratio = max(0.0, min(1.0, advance / total))
        decline_ratio = max(0.0, min(1.0, decline / total))
        limit_up = _number(data.get("limit_up_count"))
        limit_down = _number(data.get("limit_down_count"))
        broken = _number(data.get("broken_limit_count"))
        components: dict[str, float | None] = {
            "上涨广度": round(advance_ratio * 100, 2),
            "下跌广度": round(decline_ratio * 100, 2),
            "涨停率": round(limit_up / total * 100, 4) if limit_up is not None else None,
            "跌停率": round(limit_down / total * 100, 4) if limit_down is not None else None,
            "炸板率": round(broken / max((limit_up or 0.0) + broken, 1.0) * 100, 2) if broken is not None else None,
        }
        breadth_profit = max(0.0, min(100.0, (advance_ratio - 0.35) / 0.35 * 100))
        breadth_loss = max(0.0, min(100.0, (decline_ratio - 0.25) / 0.50 * 100))
        profit_parts = [breadth_profit]
        loss_parts = [breadth_loss]
        if limit_up is not None:
            profit_parts.append(max(0.0, min(100.0, (limit_up / total - 0.005) / 0.015 * 100)))
        if limit_down is not None:
            loss_parts.append(max(0.0, min(100.0, (limit_down / total) / 0.01 * 100)))
        if broken is not None and limit_up is not None:
            broken_rate = broken / max(limit_up + broken, 1.0)
            profit_parts.append(max(0.0, min(100.0, 100.0 - broken_rate / 0.50 * 100)))
            loss_parts.append(max(0.0, min(100.0, (broken_rate - 0.10) / 0.50 * 100)))
        profit_score = round(sum(profit_parts) / len(profit_parts), 2)
        loss_score = round(sum(loss_parts) / len(loss_parts), 2)
        coverage = max(0.0, min(1.0, (_number(data.get("coverage")) or 1.0)))
        as_of = captured or datetime.now()
        source = "实时全A宽度 + 涨跌停/炸板快照"
        evidence = f"盘中 {as_of.astimezone().strftime('%Y-%m-%d %H:%M:%S')} · 有效样本 {int(total)} · 覆盖 {coverage:.0%}"
        warnings = list(official.warnings or [])
        warnings.append("当前为盘中估算；次日收益与正式市场池结算后才形成正式冻结值。")
        return MarketProfitLossEffects(
            method_version=official.method_version,
            as_of=as_of,
            data_status="盘中估算",
            model_enabled=False,
            validation_status=official.validation_status,
            profit=MarketEffectMetric(
                score=profit_score, previous_score=official.profit.score, level=_score_level(profit_score),
                status="盘中估算", coverage=coverage, sample_size=int(total), components=components,
                source=source, evidence=evidence,
            ),
            loss=MarketEffectMetric(
                score=loss_score, previous_score=official.loss.score, level=_score_level(loss_score, loss=True),
                status="盘中估算", coverage=coverage, sample_size=int(total), components=components,
                source=source, evidence=evidence,
            ),
            warnings=warnings,
        )
    def latest_effects(self) -> MarketProfitLossEffects:
        rows = self._daily_rows()
        if not rows:
            return MarketProfitLossEffects(warnings=["尚未完成赚钱/亏钱指数历史冻结。"])
        with self.store.connect() as conn:
            run = _rows(conn.execute("SELECT * FROM market_effect_backtest_runs ORDER BY created_at DESC LIMIT 1"))
        if not run:
            return MarketProfitLossEffects(
                data_status="数据不足",
                validation_status="未回测",
                warnings=["历史池与日线已开始积累，尚未形成可复跑回测。"],
            )
        result = _load_json(run[0].get("result_json"))
        weights = result.get("weights") if isinstance(result.get("weights"), dict) else {"profit": {}, "loss": {}}
        scored = self._score_history(rows, weights)
        scoreable_indexes = [
            index for index, (row, item) in enumerate(zip(rows, scored))
            if row.get("status") == "正式冻结" and (item.get("profit_score") is not None or item.get("loss_score") is not None)
        ]
        if not scoreable_indexes:
            latest_row = rows[-1]
            coverage = min(float(latest_row.get("bar_coverage") or 0), float(latest_row.get("pool_coverage") or 0), float(latest_row.get("match_coverage") or 0))
            return MarketProfitLossEffects(
                method_version=METHOD_VERSION,
                as_of=datetime.fromisoformat(f"{latest_row['trade_date']}T15:30:00"),
                data_status="数据不足",
                model_enabled=False,
                validation_status=str(result.get("validation_status") or "未回测"),
                profit=MarketEffectMetric(status="数据不足", coverage=coverage, sample_size=int(latest_row.get("universe_count") or 0)),
                loss=MarketEffectMetric(status="数据不足", coverage=coverage, sample_size=int(latest_row.get("universe_count") or 0)),
                warnings=list(latest_row.get("warnings") or []) + ["不足120个交易日历史分位，暂不生成正式分数。"],
            )
        latest_index = scoreable_indexes[-1]
        previous_index = scoreable_indexes[-2] if len(scoreable_indexes) > 1 else None
        latest = scored[latest_index]
        previous = scored[previous_index] if previous_index is not None else {}
        latest_row = rows[latest_index]
        status = "正式冻结" if latest_row.get("status") == "正式冻结" else "数据不足"
        model_enabled = bool(result.get("model_enabled"))
        if not model_enabled and latest.get("profit_score") is not None:
            status = "研究观察"
        source = str(latest_row.get("source_summary") or "Tushare/东方财富情绪池")
        evidence = f"{latest_row['trade_date']} · 有效样本 {latest_row.get('universe_count') or 0} · 覆盖 {min(float(latest_row.get('bar_coverage') or 0), float(latest_row.get('pool_coverage') or 0), float(latest_row.get('match_coverage') or 0)):.0%}"
        coverage = min(float(latest_row.get("bar_coverage") or 0), float(latest_row.get("pool_coverage") or 0), float(latest_row.get("match_coverage") or 0))
        warnings = list(latest_row.get("warnings") or [])
        if rows[-1].get("trade_date") != latest_row.get("trade_date"):
            warnings.append(f"{rows[-1]['trade_date']} 尚未形成可评分正式效应，当前展示最新已冻结日 {latest_row['trade_date']}。")
        if not model_enabled:
            warnings.append("未完成v8历史重放对照，不纳入风险、机遇和仓位模型。")
        return MarketProfitLossEffects(
            method_version=METHOD_VERSION,
            as_of=datetime.fromisoformat(f"{latest_row['trade_date']}T15:30:00"),
            data_status=status,
            model_enabled=model_enabled,
            validation_status=str(result.get("validation_status") or "未回测"),
            profit=MarketEffectMetric(
                score=latest.get("profit_score"), previous_score=previous.get("profit_score"),
                level=_score_level(latest.get("profit_score")), status=status, coverage=coverage,
                sample_size=int(latest_row.get("universe_count") or 0), components=latest.get("profit_components") or {}, source=source, evidence=evidence,
            ),
            loss=MarketEffectMetric(
                score=latest.get("loss_score"), previous_score=previous.get("loss_score"),
                level=_score_level(latest.get("loss_score"), loss=True), status=status, coverage=coverage,
                sample_size=int(latest_row.get("universe_count") or 0), components=latest.get("loss_components") or {}, source=source, evidence=evidence,
            ),
            warnings=warnings,
        )


def get_market_profit_loss_service() -> MarketProfitLossService:
    return MarketProfitLossService()


def refresh_market_profit_loss(trade_date: str | None = None) -> dict[str, Any]:
    service = get_market_profit_loss_service()
    result = service.refresh_official(trade_date)
    if result.get("ok"):
        result["backtest"] = service.run_backtest()
    return result
