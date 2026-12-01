"""Causal daily-close replay for the market risk/opportunity model.

The replay uses point-in-time index bars, full-market breadth, daily turnover,
ARBR and industry mapping.  Daily turnover is a close proxy, not a substitute
for the live intraday same-time turnover input; the report makes that boundary
explicit instead of manufacturing an intraday history.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .contracts import MarketMonitorIndexQuote
from .market_crowding import MarketCrowdingStore, get_market_crowding_service
from .market_risk_opportunity import (
    CYCLE_INDEX_WEIGHTS,
    OPPORTUNITY_FACTOR_WEIGHTS,
    PRIMARY_INDEX_CODE,
    RISK_FACTOR_WEIGHTS,
    _bootstrap_spearman,
    _breadth_inputs,
    _cycle_inputs,
    _emotion_inputs,
    _factor,
    _liquidity_inputs,
    _number,
    _record,
    _spearman_correlation,
    _weighted_score,
)
from .paths import WORKSPACE


START_DATE = "2020-01-01"
BENCHMARK_CODE = "000985.CSI"
AUDIT_METHOD_VERSION = "market-risk-opportunity-core-replay-v1"
HORIZONS = (1, 3, 5, 10, 20)
REPORT_DIR = WORKSPACE / "outputs" / "market_model_audit"


def _rows(cursor: Any) -> list[dict[str, Any]]:
    names = [item[0] for item in cursor.description or []]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _load_json(value: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _date(value: Any) -> str:
    return str(value or "")[:10]


def _round(value: float | None, digits: int = 6) -> float | None:
    return round(float(value), digits) if value is not None and math.isfinite(float(value)) else None


def _positive_ci_lower(metric: dict[str, Any]) -> bool:
    ci = metric.get("ci95")
    lower = _number(ci[0]) if isinstance(ci, list) and ci else None
    return lower is not None and lower > 0


def _audit_summary(results: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    """Publish only the historical claims whose bootstrap interval supports them."""
    replayed_rows = int(diagnostics.get("replayed_rows") or 0)
    risk_metric = _record(_record(results.get("20")).get("risk_vs_drawdown"))
    risk_ci = risk_metric.get("ci95") if isinstance(risk_metric.get("ci95"), list) else []
    lower = _number(risk_ci[0]) if risk_ci else None
    risk_supported = replayed_rows >= 100 and lower is not None and lower > 0
    if replayed_rows < 100:
        status = "数据不足"
        risk_conclusion = "日终可重放样本不足，不能判断风险指数的历史有效范围。"
    elif risk_supported:
        status = "中期风险参考"
        risk_conclusion = (
            f"日终重放中，风险指数与未来20日最大回撤呈弱正相关"
            f"（IC {float(risk_metric.get('ic') or 0):.3f}，95% CI [{float(risk_ci[0]):.3f}, {float(risk_ci[1]):.3f}]），"
            "仅适合作为中期风险暴露参考。"
        )
    else:
        status = "研究观察"
        risk_conclusion = "风险指数未在日终重放中通过未来20日最大回撤的方向检验，仅作研究观察。"

    supported_opportunity_horizons = [
        horizon
        for horizon in HORIZONS
        if _positive_ci_lower(_record(_record(results.get(str(horizon))).get("opportunity_vs_return")))
    ]
    if supported_opportunity_horizons:
        joined = "、".join(str(horizon) for horizon in supported_opportunity_horizons)
        opportunity_conclusion = (
            f"机遇指数仅在未来{joined}日收益上通过日终重放方向检验；"
            "仍须完成独立样本和持仓成本回测，不能单独作为短线加仓依据。"
        )
    else:
        opportunity_conclusion = (
            "机遇指数对未来1、3、5、10、20日收益均未通过Bootstrap方向检验，"
            "不能作为短线收益预测或单独加仓依据。"
        )
    position_conclusion = (
        "建议仓位尚未完成同口径、含交易成本的持仓回测；只能作为宏观情景下的风险预算参考，"
        "不能当作短线买卖点。"
    )
    return {
        "method_version": AUDIT_METHOD_VERSION,
        "status": status,
        "replayed_rows": replayed_rows,
        "risk_reference_horizon_days": 20 if risk_supported else None,
        "risk_drawdown_ic": _round(_number(risk_metric.get("ic"))),
        "risk_drawdown_ci95": [_round(_number(item)) for item in risk_ci[:2]],
        "risk_conclusion": risk_conclusion,
        "opportunity_conclusion": opportunity_conclusion,
        "position_conclusion": position_conclusion,
    }


def load_latest_market_model_audit_summary() -> dict[str, Any] | None:
    """Read the durable audit conclusion without rerunning an expensive replay."""
    try:
        payload = _load_json((REPORT_DIR / "latest.json").read_text(encoding="utf-8-sig"))
        summary = _record(payload.get("summary"))
        if not summary:
            return None
        summary.setdefault("method_version", str(payload.get("method_version") or AUDIT_METHOD_VERSION))
        summary.setdefault("generated_at", payload.get("generated_at"))
        return summary
    except OSError:
        return None


def _mean(values: list[float]) -> float | None:
    return _round(statistics.fmean(values)) if values else None


def _quintile_spread(values: list[float], targets: list[float]) -> dict[str, float | None]:
    if len(values) < 20 or len(values) != len(targets):
        return {"low": None, "high": None, "spread": None}
    pairs = sorted(zip(values, targets, strict=True), key=lambda item: item[0])
    bucket = max(1, len(pairs) // 5)
    low = _mean([target for _score, target in pairs[:bucket]])
    high = _mean([target for _score, target in pairs[-bucket:]])
    return {
        "low": low,
        "high": high,
        "spread": _round(high - low) if low is not None and high is not None else None,
    }


def _targets(closes: dict[str, float], horizons: tuple[int, ...] = HORIZONS) -> dict[int, dict[str, tuple[float, float]]]:
    dates = sorted(closes)
    output: dict[int, dict[str, tuple[float, float]]] = {horizon: {} for horizon in horizons}
    for horizon in horizons:
        for index, trade_date in enumerate(dates):
            if index + horizon >= len(dates):
                continue
            base = closes[trade_date]
            path = [closes[item] for item in dates[index + 1:index + horizon + 1]]
            if base <= 0 or not path:
                continue
            future_return = (path[-1] / base - 1.0) * 100.0
            peak = base
            drawdowns: list[float] = []
            for close in path:
                peak = max(peak, close)
                drawdowns.append((1.0 - close / peak) * 100.0)
            max_drawdown = max(drawdowns, default=0.0)
            output[horizon][trade_date] = (future_return, max_drawdown)
    return output


def _breadth_row(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    metrics = _load_json(row.get("metrics_json"))
    pool_status = _load_json(row.get("pool_status_json"))
    universe = int(_number(row.get("universe_count")) or 0)
    advance = int(round(float(_number(metrics.get("advance_ratio")) or 0.0) * universe))
    decline = int(round(float(_number(metrics.get("decline_ratio")) or 0.0) * universe))
    flat = max(universe - advance - decline, 0)
    pools = {}
    for pool_type in ("ztgc", "dtgc", "qsgc", "zbgc"):
        state = pool_status.get(pool_type)
        state = state if isinstance(state, dict) else {}
        pools[pool_type] = {"coverage": float(_number(state.get("coverage")) or 0.0)}
    breadth = {
        "advance_count": advance,
        "flat_count": flat,
        "decline_count": decline,
        "priced_stock_count": universe,
        "stock_count": universe,
        "limit_up_count": _number(metrics.get("limit_up_count")),
        "limit_down_count": _number(metrics.get("limit_down_count")),
        "strong_pool_count": _number(metrics.get("strong_count")),
        "broken_limit_count": _number(metrics.get("broken_count")),
        "pool_status": pools,
    }
    return breadth, metrics


def _metric(values: list[float], targets: list[float], *, seed: int, inverse: bool = False) -> dict[str, Any]:
    directed = [-value for value in targets] if inverse else targets
    result = _bootstrap_spearman(values, directed, seed)
    spread = _quintile_spread(values, directed)
    return {
        "samples": len(values),
        "ic": result.get("ic"),
        "ci95": result.get("ci95"),
        **spread,
    }


def _lag_profile(
    rows: list[dict[str, Any]],
    benchmark: dict[str, float],
    *,
    score_key: str,
    target_horizon: int = 5,
    max_lag: int = 10,
    inverse: bool = False,
) -> dict[str, Any]:
    """Measure whether a level signal is early, timely, or only useful later.

    For lag k, the target starts after k intervening sessions and runs for the
    requested horizon.  The signal itself remains fixed at t, so this cannot
    use information after the signal timestamp.
    """
    dates = sorted(benchmark)
    index = {date: position for position, date in enumerate(dates)}
    profiles: list[dict[str, Any]] = []
    for lag in range(max_lag + 1):
        values: list[float] = []
        targets: list[float] = []
        for row in rows:
            score = _number(row.get(score_key))
            position = index.get(row["trade_date"])
            if score is None or position is None or position + lag + target_horizon >= len(dates):
                continue
            base = benchmark[dates[position + lag]]
            future = benchmark[dates[position + lag + target_horizon]]
            if base <= 0:
                continue
            values.append(float(score))
            targets.append((future / base - 1.0) * 100.0)
        profiles.append({
            "lag_sessions": lag,
            "target_horizon": target_horizon,
            "metric": _metric(values, targets, seed=20268000 + lag, inverse=inverse),
        })
    usable = [item for item in profiles if item["metric"].get("ic") is not None]
    best = max(usable, key=lambda item: item["metric"]["ic"]) if usable else None
    return {"profiles": profiles, "best_lag_sessions": best["lag_sessions"] if best else None}


def _screen_metric(values: list[float], targets: list[float], *, inverse: bool = False) -> dict[str, float | int | None]:
    directed = [-value for value in targets] if inverse else targets
    spread = _quintile_spread(values, directed)
    return {
        "samples": len(values),
        "ic": _round(_spearman_correlation(values, directed)),
        "spread": spread["spread"],
    }


def _fast_cycle_scores(cycle: dict[str, Any]) -> dict[str, float | None]:
    """Candidate with an explicit five-day shock component.

    The live v8.2 cycle uses a 20-day fall-speed term.  This candidate is only
    evaluated here first; it is not automatically promoted to the live model.
    """
    metrics = cycle.get("metrics") if isinstance(cycle.get("metrics"), dict) else {}
    available = [
        (code, item)
        for code, item in metrics.items()
        if code in CYCLE_INDEX_WEIGHTS and isinstance(item, dict) and item.get("available")
    ]
    if not available:
        return {"risk_score": None, "opportunity_score": None}

    def clamp(value: float) -> float:
        return max(0.0, min(100.0, value))

    risk_values: list[tuple[float, float]] = []
    opportunity_values: list[tuple[float, float]] = []
    for code, item in available:
        return5 = float(item.get("return_5") or 0.0)
        return20 = float(item.get("return_20") or 0.0)
        fall5 = clamp((-return5 - 0.01) / 0.06 * 100)
        fall20 = clamp((-return20 - 0.02) / 0.10 * 100)
        fast_fall = 0.65 * fall5 + 0.35 * fall20
        volatility = clamp((float(item.get("volatility_20") or 0.0) - 0.12) / 0.20 * 100)
        risk = (
            0.40 * (100.0 - float(item["short_score"]))
            + 0.25 * fast_fall
            + 0.20 * volatility
            + 0.15 * (100.0 - float(item["long_score"]))
        )
        recent5 = clamp(50.0 + return5 * 700.0)
        recent20 = clamp(50.0 + return20 * 400.0)
        opportunity = (
            0.20 * float(item["low_position_score"]) * float(item["right_side_confirmation"]) / 100.0
            + 0.30 * float(item["short_score"])
            + 0.25 * float(item["long_score"])
            + 0.10 * recent20
            + 0.15 * recent5
        )
        weight = CYCLE_INDEX_WEIGHTS[code]
        risk_values.append((weight, clamp(risk)))
        opportunity_values.append((weight, clamp(opportunity)))
    total = sum(weight for weight, _value in risk_values)
    return {
        "risk_score": sum(weight * value for weight, value in risk_values) / total,
        "opportunity_score": sum(weight * value for weight, value in opportunity_values) / total,
    }


def _early_warning_cycle_scores(cycle: dict[str, Any]) -> dict[str, float | None]:
    """Candidate that separates high-position heat from post-breakdown risk."""
    metrics = cycle.get("metrics") if isinstance(cycle.get("metrics"), dict) else {}
    available = [
        (code, item)
        for code, item in metrics.items()
        if code in CYCLE_INDEX_WEIGHTS and isinstance(item, dict) and item.get("available")
    ]
    if not available:
        return {"risk_score": None, "opportunity_score": None}

    def clamp(value: float) -> float:
        return max(0.0, min(100.0, value))

    risks: list[tuple[float, float]] = []
    opportunities: list[tuple[float, float]] = []
    for code, item in available:
        position_heat = clamp((float(item["composite_position"]) - 60.0) / 30.0 * 100.0)
        return5 = float(item.get("return_5") or 0.0)
        fall5 = clamp((-return5 - 0.01) / 0.06 * 100.0)
        volatility = clamp((float(item.get("volatility_20") or 0.0) - 0.12) / 0.20 * 100.0)
        risk = (
            0.25 * position_heat
            + 0.25 * fall5
            + 0.20 * volatility
            + 0.15 * (100.0 - float(item["short_score"]))
            + 0.15 * (100.0 - float(item["long_score"]))
        )
        low_position = clamp(100.0 - float(item["composite_position"]))
        right_side = float(item["right_side_confirmation"])
        recent5 = clamp(50.0 + return5 * 700.0)
        opportunity = (
            0.25 * low_position * right_side / 100.0
            + 0.30 * float(item["short_score"])
            + 0.20 * float(item["long_score"])
            + 0.10 * clamp(50.0 + float(item.get("return_20") or 0.0) * 400.0)
            + 0.15 * recent5
        )
        weight = CYCLE_INDEX_WEIGHTS[code]
        risks.append((weight, clamp(risk)))
        opportunities.append((weight, clamp(opportunity)))
    total = sum(weight for weight, _value in risks)
    return {
        "risk_score": sum(weight * value for weight, value in risks) / total,
        "opportunity_score": sum(weight * value for weight, value in opportunities) / total,
    }


class MarketModelAuditService:
    """Replay only fields whose historical inputs are present in DuckDB."""

    def __init__(self, store: MarketCrowdingStore | None = None) -> None:
        self.store = store or get_market_crowding_service().store
        self._source_errors: list[str] = []

    def _daily_rows(self) -> list[dict[str, Any]]:
        try:
            with self.store.connect() as conn:
                return _rows(conn.execute(
                    """
                    SELECT trade_date, universe_count, bar_coverage, pool_coverage,
                           match_coverage, metrics_json, pool_status_json
                    FROM market_effect_daily
                    WHERE trade_date>=? AND status='正式冻结'
                    ORDER BY trade_date
                    """,
                    [START_DATE],
                ))
        except Exception as exc:
            self._source_errors.append(f"market_effect_daily:{type(exc).__name__}")
            return []

    def _index_series(self) -> dict[str, dict[str, float]]:
        codes = (*CYCLE_INDEX_WEIGHTS.keys(), BENCHMARK_CODE)
        placeholders = ", ".join("?" for _ in codes)
        try:
            with self.store.connect() as conn:
                rows = _rows(conn.execute(
                    f"""
                    SELECT trade_date, code, close
                    FROM market_effect_index_daily
                    WHERE code IN ({placeholders}) AND trade_date>=? AND close IS NOT NULL
                    ORDER BY trade_date, code
                    """,
                    [*codes, START_DATE],
                ))
        except Exception as exc:
            self._source_errors.append(f"market_effect_index_daily:{type(exc).__name__}")
            return {}
        series: dict[str, dict[str, float]] = defaultdict(dict)
        for row in rows:
            close = _number(row.get("close"))
            if close is not None and close > 0:
                series[str(row["code"])][_date(row["trade_date"])] = float(close)
        return dict(series)

    def _index_ohlcv(self) -> dict[str, dict[str, dict[str, float]]]:
        codes = (*CYCLE_INDEX_WEIGHTS.keys(), BENCHMARK_CODE)
        placeholders = ", ".join("?" for _ in codes)
        try:
            with self.store.connect() as conn:
                rows = _rows(conn.execute(
                    f"""
                    SELECT trade_date, code, open, high, low, close, pre_close, volume, amount
                    FROM market_effect_index_daily
                    WHERE code IN ({placeholders}) AND trade_date>=?
                    ORDER BY trade_date, code
                    """,
                    [*codes, START_DATE],
                ))
        except Exception as exc:
            self._source_errors.append(f"market_effect_index_daily_ohlcv:{type(exc).__name__}")
            return {}
        result: dict[str, dict[str, dict[str, float]]] = defaultdict(dict)
        fields = ("open", "high", "low", "close", "pre_close", "volume", "amount")
        for row in rows:
            values = {field: _number(row.get(field)) for field in fields}
            if values["close"] is not None and values["close"] > 0:
                result[str(row["code"])][_date(row["trade_date"])] = {
                    key: float(value) for key, value in values.items() if value is not None
                }
        return dict(result)

    def _daily_market_inputs(self) -> tuple[dict[str, dict[str, Any]], dict[str, list[float]]]:
        """Aggregate only same-day bars and point-in-time industry intervals."""
        market: dict[str, dict[str, Any]] = {}
        industry: dict[str, list[float]] = defaultdict(list)
        try:
            with self.store.connect() as conn:
                market_rows = _rows(conn.execute(
                    """
                    SELECT trade_date, SUM(amount) AS total_amount, COUNT(*) AS amount_count
                    FROM daily_bars
                    WHERE trade_date>=? AND close>0 AND amount>0
                    GROUP BY trade_date ORDER BY trade_date
                    """,
                    [START_DATE],
                ))
                industry_rows = _rows(conn.execute(
                    """
                    WITH matched AS (
                        SELECT d.trade_date, d.code, d.change_pct, d.amount,
                               COALESCE(NULLIF(d.total_market_cap, 0), NULLIF(d.float_market_cap, 0), 1.0) AS weight,
                               m.board_name,
                               ROW_NUMBER() OVER (
                                   PARTITION BY d.trade_date, d.code
                                   ORDER BY m.valid_from DESC NULLS LAST
                               ) AS membership_rank
                        FROM daily_bars d
                        JOIN board_membership_intervals m
                          ON m.board_type='industry' AND m.stock_code=d.code
                         AND (m.valid_from IS NULL OR m.valid_from<=d.trade_date)
                         AND (m.valid_to IS NULL OR m.valid_to>=d.trade_date)
                        WHERE d.trade_date>=? AND d.close>0 AND d.amount>0
                              AND d.change_pct IS NOT NULL AND m.board_name<>''
                    ), grouped AS (
                        SELECT trade_date, board_name,
                               SUM(change_pct * weight) / NULLIF(SUM(weight), 0) AS change_pct
                        FROM matched
                        WHERE membership_rank=1
                        GROUP BY trade_date, board_name
                    )
                    SELECT trade_date, change_pct FROM grouped
                    ORDER BY trade_date, board_name
                    """,
                    [START_DATE],
                ))
        except Exception as exc:
            self._source_errors.append(f"daily_bars_market_inputs:{type(exc).__name__}")
            return {}, {}
        previous_amount: float | None = None
        previous_date: str | None = None
        for row in market_rows:
            trade_date = _date(row["trade_date"])
            amount = _number(row.get("total_amount"))
            market[trade_date] = {
                "turnover_amount": amount,
                "previous_turnover_amount": previous_amount,
                "previous_turnover_reference_date": previous_date,
            }
            if amount is not None and amount > 0:
                previous_amount = amount
                previous_date = trade_date
        for row in industry_rows:
            trade_date = _date(row["trade_date"])
            change = _number(row.get("change_pct"))
            if change is not None:
                industry[trade_date].append(change)
        return market, dict(industry)

    @staticmethod
    def _arbr_score(rows: list[dict[str, float]], period: int = 26) -> int | None:
        valid = [
            row for row in rows
            if all(row.get(key) is not None for key in ("open", "high", "low", "pre_close"))
        ]
        if len(valid) < period:
            return None
        window = valid[-period:]
        ar_num = sum(row["high"] - row["open"] for row in window)
        ar_den = sum(row["open"] - row["low"] for row in window)
        br_num = sum(row["high"] - row["pre_close"] for row in window)
        br_den = sum(row["pre_close"] - row["low"] for row in window)
        if ar_den == 0 or br_den == 0:
            return None

        def heat(value: float, cold: float, hot: float) -> float:
            if value <= 100:
                return max(0.0, min(50.0, (value - cold) / (100.0 - cold) * 50.0))
            return 50.0 + max(0.0, min(50.0, (value - 100.0) / (hot - 100.0) * 50.0))

        ar = ar_num / ar_den * 100.0
        br = br_num / br_den * 100.0
        return max(0, min(100, round(heat(ar, 60.0, 180.0) * 0.45 + heat(br, 40.0, 400.0) * 0.55)))

    def _historical_emotion(self, index_ohlcv: dict[str, dict[str, dict[str, float]]]) -> dict[str, dict[str, Any]]:
        mapping = {"shanghai": PRIMARY_INDEX_CODE, "chinext": "399006.SZ", "star50": "000688.SH"}
        component_scores: dict[str, dict[str, int]] = defaultdict(dict)
        component_inputs: dict[str, dict[str, dict[str, float]]] = defaultdict(dict)
        for index_id, code in mapping.items():
            rows = index_ohlcv.get(code, {})
            dates = sorted(rows)
            for position, trade_date in enumerate(dates):
                history = [rows[item] for item in dates[:position + 1]]
                score = self._arbr_score(history)
                if score is not None:
                    component_scores[trade_date][index_id] = score
                latest = rows[trade_date]
                if latest.get("volume", 0) > 0:
                    component_inputs[trade_date][index_id] = {"volume": latest["volume"]}
                elif latest.get("amount", 0) > 0:
                    component_inputs[trade_date][index_id] = {"amount": latest["amount"]}
        output: dict[str, dict[str, Any]] = {}
        for trade_date, scores in component_scores.items():
            if set(scores) != set(mapping):
                continue
            volume = {key: value["volume"] for key, value in component_inputs.get(trade_date, {}).items() if "volume" in value}
            amount = {key: value["amount"] for key, value in component_inputs.get(trade_date, {}).items() if "amount" in value}
            if len(volume) == 3:
                values = volume
                basis = "volume"
            elif len(amount) == 3:
                values = amount
                basis = "amount"
            else:
                values = {key: 1.0 for key in mapping}
                basis = "equal"
            total = sum(values.values())
            score = round(sum(scores[key] * values[key] / total for key in mapping))
            output[trade_date] = {"score": score, "basis": basis, "components": scores}
        dates = sorted(output)
        for position, trade_date in enumerate(dates):
            output[trade_date]["previous_score"] = output[dates[position - 1]]["score"] if position else None
        return output

    @staticmethod
    def _replay_liquidity(breadth: dict[str, Any]) -> dict[str, Any]:
        return _liquidity_inputs(breadth)

    @staticmethod
    def _replay_emotion(payload: dict[str, Any] | None) -> dict[str, Any]:
        if not payload or payload.get("score") is None:
            return _emotion_inputs({})
        return _emotion_inputs({
            "composite_latest": {"score": payload.get("score")},
            "composite_previous": {"score": payload.get("previous_score")}
            if payload.get("previous_score") is not None else {},
        })

    def replay_core(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        daily_rows = self._daily_rows()
        index_series = self._index_series()
        index_ohlcv = self._index_ohlcv()
        market_inputs, industry_changes = self._daily_market_inputs()
        emotion_history = self._historical_emotion(index_ohlcv)
        index_dates = {
            code: sorted(series)
            for code, series in index_series.items()
            if code != BENCHMARK_CODE
        }
        positions = {
            code: {trade_date: index for index, trade_date in enumerate(dates)}
            for code, dates in index_dates.items()
        }
        daily_by_date = {_date(row["trade_date"]): row for row in daily_rows}
        history_metrics: list[dict[str, Any]] = []
        replayed: list[dict[str, Any]] = []
        skipped = {"index_history": 0, "index_missing": 0, "breadth": 0}

        for trade_date in sorted(daily_by_date):
            row = daily_by_date[trade_date]
            if any(trade_date not in positions.get(code, {}) for code in CYCLE_INDEX_WEIGHTS):
                skipped["index_missing"] += 1
                history_metrics.append(_load_json(row.get("metrics_json")))
                continue
            closes: dict[str, list[float]] = {}
            for code in CYCLE_INDEX_WEIGHTS:
                position = positions[code][trade_date]
                dates = index_dates[code][:position + 1]
                closes[code] = [index_series[code][item] for item in dates]
            if len(closes.get(PRIMARY_INDEX_CODE, [])) < 250:
                skipped["index_history"] += 1
                history_metrics.append(_load_json(row.get("metrics_json")))
                continue
            quotes = [
                MarketMonitorIndexQuote(code=code, latest=values[-1], source="Tushare历史重放")
                for code, values in closes.items()
            ]
            cycle = _cycle_inputs(quotes, Path("."), closes)
            breadth, metrics = _breadth_row(row)
            breadth_inputs = _breadth_inputs(breadth, [], history_metrics[-120:])
            history_metrics.append(metrics)
            if not cycle.get("available") or not breadth_inputs.get("available"):
                skipped["breadth"] += 1
                continue
            historical_breadth = {
                **breadth,
                **market_inputs.get(trade_date, {}),
            }
            liquidity = self._replay_liquidity(historical_breadth)
            emotion = self._replay_emotion(emotion_history.get(trade_date))
            daily_industry_changes = industry_changes.get(trade_date, [])
            if daily_industry_changes:
                breadth_inputs = _breadth_inputs(
                    breadth,
                    daily_industry_changes,
                    history_metrics[-121:-1],
                )

            risk_factors = [
                _factor("cycle_position", "周期", cycle.get("risk_score"), RISK_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放", ""),
                _factor("breadth_tail", "宽度尾部", breadth_inputs.get("breadth_risk"), RISK_FACTOR_WEIGHTS["breadth_tail"], breadth_inputs.get("tail_coverage", 0), "重放", ""),
                _factor("growth_divergence", "成长背离", cycle.get("growth_risk"), RISK_FACTOR_WEIGHTS["growth_divergence"], cycle.get("coverage", 0), "重放", ""),
            ]
            opportunity_factors = [
                _factor("cycle_position", "周期", cycle.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放", ""),
                _factor("breadth", "上涨宽度", breadth_inputs.get("stock_breadth_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["breadth"], breadth_inputs.get("coverage", 0), "重放", ""),
                _factor("growth_confirmation", "成长确认", cycle.get("growth_confirmation"), OPPORTUNITY_FACTOR_WEIGHTS["growth_confirmation"], cycle.get("coverage", 0), "重放", ""),
            ]
            risk, risk_coverage = _weighted_score(risk_factors)
            opportunity, opportunity_coverage = _weighted_score(opportunity_factors)
            if risk is None or opportunity is None:
                continue
            fast_cycle = _fast_cycle_scores(cycle)
            early_warning_cycle = _early_warning_cycle_scores(cycle)
            full_risk_factors = [
                _factor("cycle_position", "周期", cycle.get("risk_score"), RISK_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放", ""),
                _factor("breadth_tail", "宽度尾部", breadth_inputs.get("breadth_risk"), RISK_FACTOR_WEIGHTS["breadth_tail"], breadth_inputs.get("tail_coverage", 0), "重放", ""),
                _factor("liquidity", "日终流动性代理", liquidity.get("risk_score"), RISK_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "日线成交额", ""),
                _factor("emotion", "ARBR", emotion.get("risk_score"), RISK_FACTOR_WEIGHTS["emotion"], emotion.get("coverage", 0), "指数OHLC重放", ""),
                _factor("industry_structure", "行业结构", breadth_inputs.get("industry_risk"), RISK_FACTOR_WEIGHTS["industry_structure"], breadth_inputs.get("industry_coverage", 0), "历史行业映射", ""),
                _factor("growth_divergence", "成长背离", cycle.get("growth_risk"), RISK_FACTOR_WEIGHTS["growth_divergence"], cycle.get("coverage", 0), "重放", ""),
            ]
            full_opportunity_factors = [
                _factor("cycle_position", "周期", cycle.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放", ""),
                _factor("breadth", "上涨宽度", breadth_inputs.get("stock_breadth_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["breadth"], breadth_inputs.get("coverage", 0), "重放", ""),
                _factor("industry_diffusion", "行业扩散", breadth_inputs.get("industry_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["industry_diffusion"], breadth_inputs.get("industry_coverage", 0), "历史行业映射", ""),
                _factor("profit_effect", "赚钱代理", breadth_inputs.get("profit_effect"), OPPORTUNITY_FACTOR_WEIGHTS["profit_effect"], breadth_inputs.get("profit_coverage", 0), "重放", ""),
                _factor("liquidity", "日终流动性代理", liquidity.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "日线成交额", ""),
                _factor("growth_confirmation", "成长确认", cycle.get("growth_confirmation"), OPPORTUNITY_FACTOR_WEIGHTS["growth_confirmation"], cycle.get("coverage", 0), "重放", ""),
            ]
            full_risk, full_risk_coverage = _weighted_score(full_risk_factors)
            full_opportunity, full_opportunity_coverage = _weighted_score(full_opportunity_factors)
            factor_scores = {
                "risk_cycle": cycle.get("risk_score"),
                "risk_breadth_tail": breadth_inputs.get("breadth_risk"),
                "risk_liquidity": liquidity.get("risk_score"),
                "risk_emotion": emotion.get("risk_score"),
                "risk_industry_structure": breadth_inputs.get("industry_risk"),
                "risk_growth_divergence": cycle.get("growth_risk"),
                "opportunity_cycle": cycle.get("opportunity_score"),
                "opportunity_breadth": breadth_inputs.get("stock_breadth_opportunity"),
                "opportunity_industry_diffusion": breadth_inputs.get("industry_opportunity"),
                "opportunity_profit_proxy": breadth_inputs.get("profit_effect"),
                "opportunity_liquidity": liquidity.get("opportunity_score"),
                "opportunity_growth_confirmation": cycle.get("growth_confirmation"),
            }
            def candidate_full_scores(candidate_cycle: dict[str, float | None]) -> tuple[float | None, float | None]:
                candidate_risk_factors = [
                    _factor("cycle_position", "周期", candidate_cycle.get("risk_score"), RISK_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放候选", ""),
                    _factor("breadth_tail", "宽度尾部", breadth_inputs.get("breadth_risk"), RISK_FACTOR_WEIGHTS["breadth_tail"], breadth_inputs.get("tail_coverage", 0), "重放", ""),
                    _factor("liquidity", "日终流动性代理", liquidity.get("risk_score"), RISK_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "日线成交额", ""),
                    _factor("emotion", "ARBR", emotion.get("risk_score"), RISK_FACTOR_WEIGHTS["emotion"], emotion.get("coverage", 0), "指数OHLC重放", ""),
                    _factor("industry_structure", "行业结构", breadth_inputs.get("industry_risk"), RISK_FACTOR_WEIGHTS["industry_structure"], breadth_inputs.get("industry_coverage", 0), "历史行业映射", ""),
                    _factor("growth_divergence", "成长背离", cycle.get("growth_risk"), RISK_FACTOR_WEIGHTS["growth_divergence"], cycle.get("coverage", 0), "重放", ""),
                ]
                candidate_opportunity_factors = [
                    _factor("cycle_position", "周期", candidate_cycle.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "重放候选", ""),
                    _factor("breadth", "上涨宽度", breadth_inputs.get("stock_breadth_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["breadth"], breadth_inputs.get("coverage", 0), "重放", ""),
                    _factor("industry_diffusion", "行业扩散", breadth_inputs.get("industry_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["industry_diffusion"], breadth_inputs.get("industry_coverage", 0), "历史行业映射", ""),
                    _factor("profit_effect", "赚钱代理", breadth_inputs.get("profit_effect"), OPPORTUNITY_FACTOR_WEIGHTS["profit_effect"], breadth_inputs.get("profit_coverage", 0), "重放", ""),
                    _factor("liquidity", "日终流动性代理", liquidity.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "日线成交额", ""),
                    _factor("growth_confirmation", "成长确认", cycle.get("growth_confirmation"), OPPORTUNITY_FACTOR_WEIGHTS["growth_confirmation"], cycle.get("coverage", 0), "重放", ""),
                ]
                candidate_risk, _ = _weighted_score(candidate_risk_factors)
                candidate_opportunity, _ = _weighted_score(candidate_opportunity_factors)
                return candidate_risk, candidate_opportunity
            fast_risk, fast_opportunity = candidate_full_scores(fast_cycle)
            early_risk, early_opportunity = candidate_full_scores(early_warning_cycle)
            replayed.append({
                "trade_date": trade_date,
                "risk_score": full_risk,
                "opportunity_score": full_opportunity,
                "core_risk_score": risk,
                "core_opportunity_score": opportunity,
                "fast_risk_score": fast_risk,
                "fast_opportunity_score": fast_opportunity,
                "early_warning_risk_score": early_risk,
                "early_warning_opportunity_score": early_opportunity,
                "risk_coverage": full_risk_coverage,
                "opportunity_coverage": full_opportunity_coverage,
                **{key: _round(_number(value), 4) for key, value in factor_scores.items()},
            })
        diagnostics = {
            "formal_daily_rows": len(daily_rows),
            "replayed_rows": len(replayed),
            "skipped": skipped,
            "source_errors": sorted(set(self._source_errors)),
            "date_range": [_date(daily_rows[0]["trade_date"]) if daily_rows else None, _date(daily_rows[-1]["trade_date"]) if daily_rows else None],
            "average_coverage": {
                "bar": _mean([float(_number(row.get("bar_coverage")) or 0.0) for row in daily_rows]),
                "pool": _mean([float(_number(row.get("pool_coverage")) or 0.0) for row in daily_rows]),
                "match": _mean([float(_number(row.get("match_coverage")) or 0.0) for row in daily_rows]),
            },
            "index_series": {
                code: {"start": min(series) if series else None, "end": max(series) if series else None, "rows": len(series)}
                for code, series in index_series.items()
            },
            "replay_proxies": ["流动性使用日终成交额同比，非盘中同刻成交额", "行业使用有效区间映射与日终市值权重", "ARBR使用指数OHLC的26日公式"],
        }
        return replayed, diagnostics

    def run(self) -> dict[str, Any]:
        replayed, diagnostics = self.replay_core()
        indexes = self._index_series()
        benchmark = indexes.get(BENCHMARK_CODE, {})
        targets = _targets(benchmark)
        results: dict[str, Any] = {}
        for horizon in HORIZONS:
            pairs = [
                row for row in replayed
                if row["trade_date"] in targets[horizon]
            ]
            returns = [targets[horizon][row["trade_date"]][0] for row in pairs]
            drawdowns = [targets[horizon][row["trade_date"]][1] for row in pairs]
            risk = [float(row["risk_score"]) for row in pairs]
            opportunity = [float(row["opportunity_score"]) for row in pairs]
            results[str(horizon)] = {
                "risk_vs_negative_return": _metric(risk, returns, seed=20260904 + horizon, inverse=True),
                "risk_vs_drawdown": _metric(risk, drawdowns, seed=20261004 + horizon),
                "opportunity_vs_return": _metric(opportunity, returns, seed=20261104 + horizon),
                "opportunity_vs_negative_drawdown": _metric(opportunity, drawdowns, seed=20261204 + horizon, inverse=True),
            }

        by_year: dict[str, dict[str, Any]] = {}
        five_day = targets[5]
        for year in sorted({_date(row["trade_date"])[:4] for row in replayed}):
            pairs = [row for row in replayed if row["trade_date"].startswith(year) and row["trade_date"] in five_day]
            returns = [five_day[row["trade_date"]][0] for row in pairs]
            drawdowns = [five_day[row["trade_date"]][1] for row in pairs]
            risk = [float(row["risk_score"]) for row in pairs]
            opportunity = [float(row["opportunity_score"]) for row in pairs]
            by_year[year] = {
                "samples": len(pairs),
                "risk_vs_negative_return": _metric(risk, returns, seed=20262000 + int(year), inverse=True),
                "risk_vs_drawdown": _metric(risk, drawdowns, seed=20263000 + int(year)),
                "opportunity_vs_return": _metric(opportunity, returns, seed=20264000 + int(year)),
                "opportunity_vs_negative_drawdown": _metric(opportunity, drawdowns, seed=20265000 + int(year), inverse=True),
            }

        feature_groups = {
            "risk": [
                "risk_cycle", "risk_breadth_tail", "risk_liquidity", "risk_emotion",
                "risk_industry_structure", "risk_growth_divergence",
            ],
            "opportunity": [
                "opportunity_cycle", "opportunity_breadth", "opportunity_industry_diffusion",
                "opportunity_profit_proxy", "opportunity_liquidity", "opportunity_growth_confirmation",
            ],
        }
        screen_periods = {
            "train_2020_2023": lambda date: "2020-01-01" <= date <= "2023-12-31",
            "validation_2024_2025": lambda date: "2024-01-01" <= date <= "2025-12-31",
            "test_2026": lambda date: date >= "2026-01-01",
        }
        feature_screen: dict[str, Any] = {}
        for period_name, predicate in screen_periods.items():
            selected = [row for row in replayed if predicate(row["trade_date"]) and row["trade_date"] in five_day]
            returns = [five_day[row["trade_date"]][0] for row in selected]
            drawdowns = [five_day[row["trade_date"]][1] for row in selected]
            metrics: dict[str, Any] = {}
            for direction, feature_names in feature_groups.items():
                for feature in feature_names:
                    pairs = [(float(row[feature]), index) for index, row in enumerate(selected) if row.get(feature) is not None]
                    values = [value for value, _index in pairs]
                    selected_returns = [returns[index] for _value, index in pairs]
                    selected_drawdowns = [drawdowns[index] for _value, index in pairs]
                    metrics[feature] = {
                        "vs_return": _screen_metric(values, selected_returns, inverse=direction == "risk"),
                        "vs_drawdown": _screen_metric(values, selected_drawdowns, inverse=False),
                    }
            feature_screen[period_name] = metrics

        def variant_metrics(rows: list[dict[str, Any]], risk_key: str, opportunity_key: str, seed_base: int) -> dict[str, Any]:
            pairs = [row for row in rows if row["trade_date"] in five_day]
            returns = [five_day[row["trade_date"]][0] for row in pairs]
            drawdowns = [five_day[row["trade_date"]][1] for row in pairs]
            risk = [float(row[risk_key]) for row in pairs if row.get(risk_key) is not None]
            opportunity = [float(row[opportunity_key]) for row in pairs if row.get(opportunity_key) is not None]
            if len(risk) != len(pairs) or len(opportunity) != len(pairs):
                return {"samples": 0}
            return {
                "samples": len(pairs),
                "risk_vs_negative_return": _metric(risk, returns, seed=seed_base + 1, inverse=True),
                "risk_vs_drawdown": _metric(risk, drawdowns, seed=seed_base + 2),
                "opportunity_vs_return": _metric(opportunity, returns, seed=seed_base + 3),
                "opportunity_vs_negative_drawdown": _metric(opportunity, drawdowns, seed=seed_base + 4, inverse=True),
            }

        periods = {
            "train_2020_2023": lambda date: "2020-01-01" <= date <= "2023-12-31",
            "validation_2024_2025": lambda date: "2024-01-01" <= date <= "2025-12-31",
            "test_2026": lambda date: date >= "2026-01-01",
        }
        variants: dict[str, dict[str, Any]] = {}
        for name, risk_key, opportunity_key in (
            ("current_core", "risk_score", "opportunity_score"),
            ("fast_cycle_candidate", "fast_risk_score", "fast_opportunity_score"),
            ("early_warning_candidate", "early_warning_risk_score", "early_warning_opportunity_score"),
        ):
            variants[name] = {
                period_name: variant_metrics(
                    [row for row in replayed if predicate(row["trade_date"])],
                    risk_key,
                    opportunity_key,
                    20267000 + index * 100 + period_index * 10,
                )
                for period_index, (period_name, predicate) in enumerate(periods.items())
                for index in [0 if name == "current_core" else 1]
            }

        def passes_directional_gate(metrics: dict[str, Any]) -> bool:
            keys = (
                "risk_vs_negative_return",
                "risk_vs_drawdown",
                "opportunity_vs_return",
                "opportunity_vs_negative_drawdown",
            )
            return all(
                isinstance(metrics.get(key, {}).get("ci95"), list)
                and metrics[key]["ci95"][0] is not None
                and metrics[key]["ci95"][0] > 0
                for key in keys
            )

        candidate_pass = all(
            passes_directional_gate(variants["fast_cycle_candidate"].get(period_name, {}))
            for period_name in ("validation_2024_2025", "test_2026")
        )

        five_day_result = results["5"]
        lag_profiles = {
            "risk_vs_negative_return": _lag_profile(
                replayed, benchmark, score_key="risk_score", inverse=True,
            ),
            "opportunity_vs_return": _lag_profile(
                replayed, benchmark, score_key="opportunity_score",
            ),
        }
        all_lower_positive = all(
            isinstance(item.get("ci95"), list) and item["ci95"][0] is not None and item["ci95"][0] > 0
            for item in five_day_result.values()
        )
        result = {
            "method_version": AUDIT_METHOD_VERSION,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "scope": "按日终可得数据重放周期、全A宽度、强弱池、成交额、ARBR与行业扩散；盘中同刻成交额无法由日线替代。",
            "diagnostics": diagnostics,
            "horizons": results,
            "lag_profiles": lag_profiles,
            "five_day_by_year": by_year,
            "five_day_feature_screen": feature_screen,
            "variant_evaluations": variants,
            "conclusion": {
                "five_day_directional_ci_pass": all_lower_positive,
                "fast_cycle_candidate_pass": candidate_pass,
                "model_change_allowed": False,
                "reason": "当前核心方向检验未通过，快速响应候选也未在验证集和2026独立样本同时通过；且完整实时模型尚无足量同口径历史快照，不改写实时总权重或建议仓位。",
            },
        }
        result["summary"] = _audit_summary(results, diagnostics)
        self._write_report(result)
        return result

    @staticmethod
    def _write_report(result: dict[str, Any]) -> None:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        latest = REPORT_DIR / "latest.json"
        latest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        lines = [
            "# 市场风险/机遇模型核心重放审计",
            "",
            f"- 方法：`{result['method_version']}`",
            f"- 生成时间：{result['generated_at']}",
            f"- 范围：{result['scope']}",
            f"- 正式日终记录：{result['diagnostics']['formal_daily_rows']}；可重放记录：{result['diagnostics']['replayed_rows']}",
            "",
            "## 历史可用范围",
            "",
            f"- 状态：{result['summary']['status']}。",
            f"- 风险指数：{result['summary']['risk_conclusion']}",
            f"- 机遇指数：{result['summary']['opportunity_conclusion']}",
            f"- 建议仓位：{result['summary']['position_conclusion']}",
            "",
            "## 各预测期限的方向检验",
            "",
            "| 期限 | 指标 | 样本 | IC | 95% CI | 高低分组差 |",
            "| --- | --- | ---: | ---: | --- | ---: |",
        ]
        labels = {
            "risk_vs_negative_return": "风险 vs 负收益",
            "risk_vs_drawdown": "风险 vs 最大回撤",
            "opportunity_vs_return": "机遇 vs 收益",
            "opportunity_vs_negative_drawdown": "机遇 vs 负回撤",
        }
        for horizon, metrics in result["horizons"].items():
            for key, metric in metrics.items():
                ci = metric.get("ci95") or [None, None]
                lines.append(
                    f"| {horizon}日 | {labels[key]} | {metric.get('samples', 0)} | "
                    f"{metric.get('ic')} | [{ci[0]}, {ci[1]}] | {metric.get('spread')} |"
                )
        lines.extend([
            "",
            "## 领先期限检查",
            "",
            f"- 风险指数相对未来5日负收益的最佳滞后：{result['lag_profiles']['risk_vs_negative_return'].get('best_lag_sessions')}个交易日。",
            f"- 机遇指数相对未来5日收益的最佳滞后：{result['lag_profiles']['opportunity_vs_return'].get('best_lag_sessions')}个交易日。",
            "- 最佳滞后只用于诊断，不把未来数据回填到信号日，也不自动改变线上公式。",
            "",
            "## 候选公式对照（5日）",
            "",
            "| 版本 | 验证集风险IC | 验证集机遇IC | 2026风险IC | 2026机遇IC | 是否通过四项方向门槛 |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ])
        gate_keys = ("risk_vs_negative_return", "risk_vs_drawdown", "opportunity_vs_return", "opportunity_vs_negative_drawdown")
        for name, variant in result.get("variant_evaluations", {}).items():
            validation = variant.get("validation_2024_2025", {})
            test = variant.get("test_2026", {})
            passed = all(
                isinstance(bucket.get(key, {}).get("ci95"), list)
                and bucket[key]["ci95"][0] is not None
                and bucket[key]["ci95"][0] > 0
                for bucket in (validation, test)
                for key in gate_keys
            )
            lines.append(
                f"| {name} | {validation.get('risk_vs_negative_return', {}).get('ic')} | "
                f"{validation.get('opportunity_vs_return', {}).get('ic')} | "
                f"{test.get('risk_vs_negative_return', {}).get('ic')} | "
                f"{test.get('opportunity_vs_return', {}).get('ic')} | {'是' if passed else '否'} |"
            )
        lines.extend([
            "",
            "## 结论",
            "",
            f"- 5日四项方向区间均为正：{'是' if result['conclusion']['five_day_directional_ci_pass'] else '否'}。",
            f"- 快速周期候选是否通过验证集+独立样本：{'是' if result['conclusion']['fast_cycle_candidate_pass'] else '否'}。",
            f"- 是否允许据此修改实时总权重/仓位：否。{result['conclusion']['reason']}",
            "- 日终重放代理：" + "；".join(result["diagnostics"]["replay_proxies"]) + "。",
        ])
        (REPORT_DIR / f"{AUDIT_METHOD_VERSION}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_market_model_audit() -> dict[str, Any]:
    return MarketModelAuditService().run()
