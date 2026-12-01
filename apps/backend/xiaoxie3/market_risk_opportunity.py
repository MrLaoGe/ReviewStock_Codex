from __future__ import annotations

import json
import math
import random
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Iterable

from .contracts import (
    MarketCyclePosition,
    MarketModelAuditSummary,
    MarketMonitorIndexQuote,
    MarketProfitLossEffects,
    MarketRiskOpportunityFactor,
    MarketRiskOpportunitySnapshot,
    MarketThemeSignal,
    MarketThemeState,
)
from .config import get_settings
from .paths import RUNTIME_DIR, WORKSPACE


METHOD_VERSION = "market-risk-opportunity-v8.2"
V9_METHOD_VERSION = "market-risk-opportunity-v9"
MIGRATABLE_METHOD_VERSIONS = {"market-risk-opportunity-v6", "market-risk-opportunity-v7", "market-risk-opportunity-v8"}
TZ = timezone(timedelta(hours=8))
SNAPSHOT_DIR = RUNTIME_DIR / "market_risk_opportunity"
LATEST_SNAPSHOT = SNAPSHOT_DIR / "latest.json"
HISTORY_ROOT = WORKSPACE / "data" / "daily_data"
PRIMARY_INDEX_CODE = "000001.SH"
AUXILIARY_INDEX_CODES = ("399006.SZ", "000688.SH")
CYCLE_INDEX_WEIGHTS = {PRIMARY_INDEX_CODE: 0.70, "399006.SZ": 0.15, "000688.SH": 0.15}
RISK_FACTOR_WEIGHTS = {
    "cycle_position": 40,
    "breadth_tail": 30,
    "liquidity": 10,
    "emotion": 5,
    "industry_structure": 10,
    "growth_divergence": 5,
}
OPPORTUNITY_FACTOR_WEIGHTS = {
    "cycle_position": 35,
    "breadth": 15,
    "industry_diffusion": 20,
    "profit_effect": 15,
    "liquidity": 10,
    "growth_confirmation": 5,
}
CYCLE_STAGES = ("底部筑底", "复苏启动", "主升浪", "高位狂热", "见顶分歧", "下跌回落", "恐慌杀跌")
THEME_STATES = ("无主线", "题材启动", "结构性主升", "题材分歧", "题材退潮")
MIN_CYCLE_HISTORY_DAYS = 250
SNAPSHOT_INTERVAL_MINUTES = 5
NORMALIZATION_HISTORY_DAYS = 120
MODEL_VALIDATION_MIN_SNAPSHOTS = 120
MODEL_VALIDATION_MIN_SETTLED_SAMPLES = 100
MODEL_VALIDATION_HORIZON_DAYS = 5
MODEL_VALIDATION_BOOTSTRAP_SAMPLES = 500
MODEL_VALIDATION_BOOTSTRAP_SEED = 20260904
MODEL_VALIDATION_BOOTSTRAP_BLOCK_DAYS = 5
_WRITE_LOCK = Lock()


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _number(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _current_portfolio_fields(recommended_position: int) -> dict[str, Any]:
    portfolio = get_settings().portfolio
    current_own_capital = int(portfolio.own_capital_position)
    current_financing = int(portfolio.financing_position)
    current_total_position = int(portfolio.total_position)
    current_position_note = "未配置"
    if current_total_position > 0:
        current_position_note = f"{current_own_capital}%本金+{current_financing}%融资"
    return {
        "current_own_capital_position": current_own_capital,
        "current_financing_position": current_financing,
        "current_total_position": current_total_position,
        "current_position_note": current_position_note,
        "position_gap": current_total_position - recommended_position,
    }


def _sync_snapshot_portfolio(snapshot: MarketRiskOpportunitySnapshot) -> MarketRiskOpportunitySnapshot:
    update = _current_portfolio_fields(snapshot.recommended_position)
    if snapshot.method_version in MIGRATABLE_METHOD_VERSIONS:
        update["method_version"] = METHOD_VERSION
    return snapshot.model_copy(update=update)


def _as_market_time(value: datetime | None = None) -> datetime:
    captured = value or datetime.now(TZ)
    if captured.tzinfo is None:
        return captured.replace(tzinfo=TZ)
    return captured.astimezone(TZ)


def _slot(dt: datetime) -> str:
    minute = dt.minute - dt.minute % SNAPSHOT_INTERVAL_MINUTES
    return dt.replace(minute=minute, second=0, microsecond=0).isoformat()


def _is_trading_session(dt: datetime) -> bool:
    minute_of_day = dt.hour * 60 + dt.minute
    return 9 * 60 + 30 <= minute_of_day <= 11 * 60 + 30 or 13 * 60 <= minute_of_day <= 15 * 60 + 5


def _mean(values: Iterable[float]) -> float | None:
    rows = list(values)
    return sum(rows) / len(rows) if rows else None


def _moving_average(values: list[float], size: int, offset: int = 0) -> float | None:
    end = len(values) - offset if offset else len(values)
    start = end - size
    if start < 0 or end <= 0:
        return None
    return sum(values[start:end]) / size


def _history_closes(code: str, root: Path) -> list[float]:
    if not root.exists():
        return []
    # A newly-created daily directory can contain a validly formatted but empty
    # history file when one provider is delayed.  Fall back to the latest complete
    # history rather than silently reducing a multi-year cycle to one quote.
    candidates = sorted(root.glob(f"*/raw/index_{code}_history.json"), reverse=True)
    best: list[float] = []
    for path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(payload, list):
            continue
        closes = [
            float(close)
            for row in payload
            if (close := _number(_record(row).get("c"))) is not None and close > 0
        ]
        if len(closes) >= MIN_CYCLE_HISTORY_DAYS:
            return closes
        if len(closes) > len(best):
            best = closes
    return best


def _period_return(values: list[float], period: int) -> float | None:
    if len(values) <= period or values[-period - 1] <= 0:
        return None
    return values[-1] / values[-period - 1] - 1


def _range_position(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    window = values[-period:]
    low = min(window)
    high = max(window)
    return 50.0 if high <= low else _clamp((values[-1] - low) / (high - low) * 100)


def _index_cycle_metrics(
    code: str,
    latest: float | None,
    history_root: Path,
    closes_override: list[float] | None = None,
) -> dict[str, Any]:
    closes = list(closes_override) if closes_override is not None else _history_closes(code, history_root)
    if latest is not None and (not closes or abs(closes[-1] - latest) / max(latest, 1) > 1e-8):
        closes.append(latest)
    if len(closes) < MIN_CYCLE_HISTORY_DAYS:
        return {"available": False, "history_days": len(closes), "code": code}

    current = closes[-1]
    ma20 = _moving_average(closes, 20)
    ma60 = _moving_average(closes, 60)
    ma120 = _moving_average(closes, 120)
    ma250 = _moving_average(closes, 250)
    ma20_previous = _moving_average(closes, 20, offset=5)
    ma60_previous = _moving_average(closes, 60, offset=20)
    if not all((ma20, ma60, ma120, ma250, ma20_previous, ma60_previous)):
        return {"available": False, "history_days": len(closes), "code": code}

    return20 = _period_return(closes, 20) or 0.0
    return60 = _period_return(closes, 60) or 0.0
    return120 = _period_return(closes, 120) or 0.0
    return250 = _period_return(closes, 250) or 0.0
    position60 = _range_position(closes, 60) or 0.0
    position120 = _range_position(closes, 120) or 0.0
    position250 = _range_position(closes, 250) or 0.0
    composite_position = 0.50 * position60 + 0.30 * position120 + 0.20 * position250
    daily_returns = [closes[index] / closes[index - 1] - 1 for index in range(len(closes) - 20, len(closes))]
    volatility20 = statistics.pstdev(daily_returns) * math.sqrt(252) if len(daily_returns) >= 2 else 0.0

    short_score = (
        0.45 * _clamp(50 + (current / ma20 - 1) * 800)
        + 0.30 * _clamp(50 + (ma20 / ma60 - 1) * 1000)
        + 0.25 * _clamp(50 + (ma20 / ma20_previous - 1) * 1500)
    )
    medium_score = (
        0.40 * _clamp(50 + (current / ma60 - 1) * 600)
        + 0.35 * _clamp(50 + (ma60 / ma120 - 1) * 1000)
        + 0.25 * _clamp(50 + return120 * 250)
    )
    long_score = (
        0.45 * _clamp(50 + (current / ma250 - 1) * 500)
        + 0.30 * _clamp(50 + (ma120 / ma250 - 1) * 500)
        + 0.25 * _clamp(50 + return250 * 150)
    )
    trend_score = 0.50 * short_score + 0.35 * medium_score + 0.15 * long_score
    volatility_score = _clamp((volatility20 - 0.12) / 0.20 * 100)
    fall_speed = _clamp((-return20 - 0.02) / 0.10 * 100)
    risk_score = (
        0.40 * (100 - short_score)
        + 0.25 * fall_speed
        + 0.20 * volatility_score
        + 0.15 * (100 - long_score)
    )
    low_position_score = 100 - composite_position
    short_trend_confirmation = _clamp((short_score - 25) / 50 * 100)
    right_side_confirmation = _clamp(
        0.65 * short_trend_confirmation
        + 0.20 * (100 - fall_speed)
        + 0.15 * _clamp(50 + return20 * 400)
    )
    opportunity_score = (
        0.25 * low_position_score * right_side_confirmation / 100
        + 0.35 * short_score
        + 0.25 * long_score
        + 0.15 * _clamp(50 + return20 * 400)
    )

    return {
        "available": True,
        "code": code,
        "history_days": len(closes),
        "latest": current,
        "ma20": ma20,
        "ma60": ma60,
        "ma120": ma120,
        "ma250": ma250,
        "position_60": position60,
        "position_120": position120,
        "position_250": position250,
        "composite_position": composite_position,
        "return_5": _period_return(closes, 5) or 0.0,
        "return_20": return20,
        "return_60": return60,
        "return_120": return120,
        "return_250": return250,
        "drawdown_60": current / max(closes[-60:]) - 1,
        "drawdown_120": current / max(closes[-120:]) - 1,
        "drawdown_250": current / max(closes[-250:]) - 1,
        "volatility_20": volatility20,
        "short_score": _clamp(short_score),
        "medium_score": _clamp(medium_score),
        "long_score": _clamp(long_score),
        "trend_score": _clamp(trend_score),
        "risk_score": _clamp(risk_score),
        "opportunity_score": _clamp(opportunity_score),
        "low_position_score": _clamp(low_position_score),
        "right_side_confirmation": right_side_confirmation,
        "ma20_slope_score": _clamp(50 + (ma20 / ma20_previous - 1) * 1500),
        "ma60_slope_score": _clamp(50 + (ma60 / ma60_previous - 1) * 1000),
    }


def _cycle_inputs(
    indexes: list[MarketMonitorIndexQuote],
    history_root: Path,
    historical_closes: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    quotes = {item.code: item for item in indexes if item.code in CYCLE_INDEX_WEIGHTS}
    metrics: dict[str, dict[str, Any]] = {}
    for code in CYCLE_INDEX_WEIGHTS:
        quote = quotes.get(code)
        metrics[code] = _index_cycle_metrics(
            code,
            _number(quote.latest if quote else None),
            history_root,
            (historical_closes or {}).get(code),
        )

    primary = metrics[PRIMARY_INDEX_CODE]
    effective_weight = sum(CYCLE_INDEX_WEIGHTS[code] for code, item in metrics.items() if item.get("available"))
    coverage = effective_weight
    if not primary.get("available"):
        return {
            "available": False,
            "coverage": coverage,
            "primary": primary,
            "metrics": metrics,
            "evidence": f"上证指数历史仅{primary.get('history_days', 0)}日，少于250日",
        }

    def weighted(key: str) -> float:
        return sum(
            float(item[key]) * CYCLE_INDEX_WEIGHTS[code]
            for code, item in metrics.items()
            if item.get("available")
        ) / max(effective_weight, 1e-9)

    auxiliary_scores = [
        float(metrics[code]["trend_score"])
        for code in AUXILIARY_INDEX_CODES
        if metrics[code].get("available")
    ]
    growth_confirmation = _mean(auxiliary_scores)
    long_cycle_state = "长期中性"
    latest = float(primary["latest"])
    ma250 = float(primary["ma250"])
    if latest >= ma250 * 1.03 and float(primary["return_250"]) > 0:
        long_cycle_state = "长期上行"
    elif latest <= ma250 * 0.97 and float(primary["return_250"]) < 0:
        long_cycle_state = "长期下行"

    return {
        "available": True,
        "coverage": coverage,
        "primary": primary,
        "metrics": metrics,
        "trend_score": weighted("trend_score"),
        "risk_score": weighted("risk_score"),
        "opportunity_score": weighted("opportunity_score"),
        "growth_confirmation": growth_confirmation,
        "growth_risk": 100 - growth_confirmation if growth_confirmation is not None else None,
        "long_cycle_state": long_cycle_state,
        "evidence": (
            f"上证权重70%，创业板/科创50各15%；上证60/120/250日位置分别为"
            f"{float(primary['position_60']):.0f}%/{float(primary['position_120']):.0f}%/{float(primary['position_250']):.0f}%"
        ),
    }


def _historical_percentile(value: float | None, history: list[float]) -> float | None:
    valid = [item for item in history if math.isfinite(item)]
    if value is None or len(valid) < NORMALIZATION_HISTORY_DAYS:
        return None
    return _clamp(sum(item <= value for item in valid) / len(valid) * 100)


def _pool_coverage(breadth: dict[str, Any], pool_type: str, value: float | None) -> float:
    status = _record(_record(breadth.get("pool_status")).get(pool_type))
    coverage = _number(status.get("coverage"))
    if coverage is not None:
        return _clamp(coverage, 0, 1)
    return 1.0 if value is not None else 0.0


def _weighted_components(components: list[tuple[float, float | None, float]]) -> tuple[float | None, float]:
    total_weight = sum(weight for weight, _score, _coverage in components)
    active = [(weight, score, _clamp(coverage, 0, 1)) for weight, score, coverage in components if score is not None and coverage > 0]
    effective_weight = sum(weight * coverage for weight, _score, coverage in active)
    if total_weight <= 0 or effective_weight <= 0:
        return None, 0.0
    score = sum(weight * coverage * float(score) for weight, score, coverage in active) / effective_weight
    return _clamp(score), _clamp(effective_weight / total_weight, 0, 1)


def _breadth_inputs(
    breadth: dict[str, Any],
    industry_changes: list[float],
    breadth_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    advance = _number(breadth.get("advance_count"))
    flat = _number(breadth.get("flat_count")) or 0.0
    decline = _number(breadth.get("decline_count"))
    priced = _number(breadth.get("priced_stock_count"))
    stock_count = _number(breadth.get("stock_count"))
    if advance is None or decline is None or advance + flat + decline <= 0:
        return {"available": False, "coverage": 0.0}
    total = advance + flat + decline
    advance_ratio = advance / total
    decline_ratio = decline / total
    quote_coverage = _clamp((priced or total) / stock_count, 0, 1) if stock_count else 1.0

    limit_up = _number(breadth.get("limit_up_count"))
    limit_down = _number(breadth.get("limit_down_count"))
    broken = _number(breadth.get("broken_limit_count"))
    strong = _number(breadth.get("strong_pool_count"))
    limit_up_rate = limit_up / total if limit_up is not None else None
    limit_down_rate = limit_down / total if limit_down is not None else None
    strong_rate = strong / total if strong is not None else None
    broken_rate = broken / max((limit_up or 0.0) + broken, 1.0) if broken is not None else None
    limit_up_coverage = _pool_coverage(breadth, "ztgc", limit_up)
    limit_down_coverage = _pool_coverage(breadth, "dtgc", limit_down)
    strong_coverage = _pool_coverage(breadth, "qsgc", strong)
    broken_coverage = _pool_coverage(breadth, "zbgc", broken)
    decline_score = _clamp((decline_ratio - 0.25) / 0.50 * 100)
    limit_down_score = _clamp(limit_down_rate / 0.01 * 100) if limit_down_rate is not None else None
    broken_score = _clamp((broken_rate - 0.10) / 0.50 * 100) if broken_rate is not None else None

    valid_industries = [value for value in industry_changes if math.isfinite(value)]
    industry_coverage = _clamp(len(valid_industries) / 30, 0, 1)
    industry_positive_ratio = (
        len([value for value in valid_industries if value > 0]) / len(valid_industries)
        if valid_industries
        else None
    )
    industry_dispersion = statistics.pstdev(valid_industries) if len(valid_industries) >= 2 else 0.0
    industry_risk = None
    industry_opportunity = None
    if industry_positive_ratio is not None:
        industry_risk = _clamp(50 + (0.50 - industry_positive_ratio) * 140 + max(industry_dispersion - 2.5, 0) * 8)
        industry_opportunity = _clamp((industry_positive_ratio - 0.35) / 0.40 * 100)

    stock_breadth_opportunity = _clamp((advance_ratio - 0.35) / 0.35 * 100)
    limit_up_score = _clamp((limit_up_rate - 0.005) / 0.015 * 100) if limit_up_rate is not None else None
    strong_score = _clamp((strong_rate - 0.04) / 0.12 * 100) if strong_rate is not None else None
    history = breadth_history or []
    history_values = {
        key: [
            float(parsed)
            for item in history
            if (parsed := _number(_record(item).get(key))) is not None
        ]
        for key in ("decline_ratio", "limit_down_rate", "broken_rate", "advance_ratio", "limit_up_rate", "strong_rate")
    }
    percentiles = {
        "decline_ratio": _historical_percentile(decline_ratio, history_values["decline_ratio"][-NORMALIZATION_HISTORY_DAYS:]),
        "limit_down_rate": _historical_percentile(limit_down_rate, history_values["limit_down_rate"][-NORMALIZATION_HISTORY_DAYS:]),
        "broken_rate": _historical_percentile(broken_rate, history_values["broken_rate"][-NORMALIZATION_HISTORY_DAYS:]),
        "advance_ratio": _historical_percentile(advance_ratio, history_values["advance_ratio"][-NORMALIZATION_HISTORY_DAYS:]),
        "limit_up_rate": _historical_percentile(limit_up_rate, history_values["limit_up_rate"][-NORMALIZATION_HISTORY_DAYS:]),
        "strong_rate": _historical_percentile(strong_rate, history_values["strong_rate"][-NORMALIZATION_HISTORY_DAYS:]),
    }
    def normalized(key: str, fallback: float | None) -> float | None:
        return percentiles[key] if percentiles[key] is not None else fallback

    breadth_risk, tail_component_coverage = _weighted_components([
        (0.55, normalized("decline_ratio", decline_score), 1.0),
        (0.25, normalized("limit_down_rate", limit_down_score), limit_down_coverage),
        (0.20, normalized("broken_rate", broken_score), broken_coverage),
    ])
    profit_effect, profit_component_coverage = _weighted_components([
        (0.35, normalized("limit_up_rate", limit_up_score), limit_up_coverage),
        (0.30, normalized("strong_rate", strong_score), strong_coverage),
        (0.20, None if normalized("broken_rate", broken_score) is None else 100 - float(normalized("broken_rate", broken_score)), broken_coverage),
        (0.15, None if normalized("limit_down_rate", limit_down_score) is None else 100 - float(normalized("limit_down_rate", limit_down_score)), limit_down_coverage),
    ])
    stock_breadth_opportunity = normalized("advance_ratio", stock_breadth_opportunity)
    breadth_opportunity = stock_breadth_opportunity
    if industry_opportunity is not None and breadth_opportunity is not None:
        breadth_opportunity = 0.75 * breadth_opportunity + 0.25 * industry_opportunity
    present_percentiles = [value for key, value in percentiles.items() if key in {"decline_ratio", "advance_ratio"} or _number({
        "limit_down_rate": limit_down_rate,
        "broken_rate": broken_rate,
        "limit_up_rate": limit_up_rate,
        "strong_rate": strong_rate,
    }.get(key)) is not None]
    usable_percentiles = [value for value in present_percentiles if value is not None]
    normalization_mode = (
        "rolling_percentile_120d" if present_percentiles and len(usable_percentiles) == len(present_percentiles)
        else "mixed_rolling_percentile_120d" if usable_percentiles
        else "rate_fallback"
    )
    pool_status = _record(breadth.get("pool_status"))
    pool_evidence = []
    for pool_type, label, value in (
        ("ztgc", "涨停", limit_up),
        ("dtgc", "跌停", limit_down),
        ("zbgc", "炸板", broken),
        ("qsgc", "强势池", strong),
    ):
        state = str(_record(pool_status.get(pool_type)).get("status") or ("可用" if value is not None else "缺失"))
        if value is None:
            pool_evidence.append(f"{label}缺失")
        elif state == "阈值估算":
            pool_evidence.append(f"{label}{int(value)}(估算)")
        else:
            pool_evidence.append(f"{label}{int(value)}")
    return {
        "available": quote_coverage >= 0.80 and breadth_risk is not None,
        "coverage": quote_coverage,
        "tail_coverage": quote_coverage * tail_component_coverage,
        "profit_coverage": quote_coverage * profit_component_coverage,
        "advance_ratio": advance_ratio,
        "decline_ratio": decline_ratio,
        "limit_up": int(limit_up) if limit_up is not None else None,
        "limit_down": int(limit_down) if limit_down is not None else None,
        "broken": int(broken) if broken is not None else None,
        "strong": int(strong) if strong is not None else None,
        "limit_up_rate": limit_up_rate,
        "limit_down_rate": limit_down_rate,
        "strong_rate": strong_rate,
        "breadth_risk": breadth_risk,
        "stock_breadth_opportunity": stock_breadth_opportunity,
        "breadth_opportunity": breadth_opportunity,
        "profit_effect": profit_effect,
        "industry_risk": industry_risk,
        "industry_opportunity": industry_opportunity,
        "industry_coverage": industry_coverage,
        "industry_positive_ratio": industry_positive_ratio,
        "hard_risk": bool(limit_down_rate is not None and (limit_down_rate >= 0.009 or (decline_ratio >= 0.80 and limit_down_rate >= 0.004))),
        "normalization_mode": normalization_mode,
        "evidence": f"上涨{int(advance)}、下跌{int(decline)}、{'、'.join(pool_evidence)}；全A覆盖{quote_coverage:.1%}",
        "industry_evidence": f"{len(valid_industries)}个行业中上涨占比{industry_positive_ratio:.1%}" if industry_positive_ratio is not None else "行业扩散数据缺失",
    }


def _theme_state_inputs(
    industries: list[dict[str, Any]],
    breadth: dict[str, Any],
    *,
    captured: datetime,
    previous: MarketRiskOpportunitySnapshot | None,
    hard_risk: bool,
) -> MarketThemeState:
    valid: list[dict[str, Any]] = []
    for raw in industries:
        row = _record(raw)
        name = str(row.get("name") or "").strip()
        stock_count = int(_number(row.get("stock_count")) or 0)
        advance = int(_number(row.get("advance_count")) or 0)
        flat = int(_number(row.get("flat_count")) or 0)
        decline = int(_number(row.get("decline_count")) or 0)
        change_pct = _number(row.get("change_pct"))
        turnover = _number(row.get("turnover_amount")) or 0.0
        priced = advance + flat + decline
        if not name or stock_count < 8 or priced <= 0 or change_pct is None:
            continue
        valid.append(
            {
                "name": name,
                "stock_count": stock_count,
                "advance": advance,
                "priced": priced,
                "change_pct": change_pct,
                "turnover": max(turnover, 0.0),
            }
        )

    if len(valid) < 10:
        return MarketThemeState(
            state="数据不足",
            candidate="数据不足",
            coverage=_clamp(len(valid) / 30, 0, 1),
            reasons=[f"仅取得{len(valid)}个可计算行业，禁止生成题材状态"],
        )

    total_stocks = sum(row["stock_count"] for row in valid)
    total_turnover = sum(row["turnover"] for row in valid)
    market_change = sum(row["change_pct"] * row["stock_count"] for row in valid) / max(total_stocks, 1)
    market_stock_count = _number(breadth.get("stock_count"))
    coverage = min(
        _clamp(len(valid) / 30, 0, 1),
        _clamp(total_stocks / market_stock_count, 0, 1) if market_stock_count else 1.0,
    )
    market_advance_ratio = _number(breadth.get("advance_count"))
    market_decline = _number(breadth.get("decline_count"))
    market_flat = _number(breadth.get("flat_count")) or 0.0
    if market_advance_ratio is not None and market_decline is not None:
        market_advance_ratio /= max(market_advance_ratio + market_flat + market_decline, 1)
    else:
        market_advance_ratio = None

    if market_advance_ratio is None:
        market_context = "数据不足"
    elif market_advance_ratio >= 0.55:
        market_context = "普涨共振"
    elif market_advance_ratio <= 0.35:
        market_context = "风险逆势"
    else:
        market_context = "结构性行情"

    signals: list[MarketThemeSignal] = []
    for row in valid:
        breadth_ratio = row["advance"] / row["priced"]
        relative_strength = row["change_pct"] - market_change
        turnover_share = row["turnover"] / total_turnover if total_turnover > 0 else 0.0
        stock_share = row["stock_count"] / max(total_stocks, 1)
        attention_ratio = turnover_share / stock_share if stock_share > 0 and total_turnover > 0 else None
        breadth_score = _clamp((breadth_ratio - 0.45) / 0.25 * 100)
        relative_score = _clamp(50 + relative_strength * 20)
        absolute_score = _clamp(50 + row["change_pct"] * 12.5)
        attention_score = _clamp(50 + ((attention_ratio or 1.0) - 1) * 50)
        score = 0.40 * breadth_score + 0.30 * relative_score + 0.20 * absolute_score + 0.10 * attention_score
        signals.append(
            MarketThemeSignal(
                name=row["name"],
                score=round(score, 2),
                change_pct=round(row["change_pct"], 2),
                relative_strength=round(relative_strength, 2),
                breadth_ratio=round(breadth_ratio, 4),
                turnover_share=round(turnover_share, 6),
                attention_ratio=round(attention_ratio, 2) if attention_ratio is not None else None,
                stock_count=row["stock_count"],
                reasons=[
                    f"内部上涨宽度{breadth_ratio:.1%}",
                    f"相对全行业均值{relative_strength:+.2f}pct",
                    f"成交关注度{attention_ratio:.2f}倍" if attention_ratio is not None else "成交关注度数据缺失",
                ],
            )
        )
    signals.sort(key=lambda item: item.score, reverse=True)

    strong = [
        item
        for item in signals
        if item.score >= 65 and item.breadth_ratio >= 0.60 and item.relative_strength >= 0.50 and item.change_pct > 0
    ]
    moderate = [
        item
        for item in signals
        if item.score >= 48 and item.breadth_ratio >= 0.48 and item.relative_strength >= 0
    ]
    previous_theme = previous.theme_state if previous else None
    previous_active = previous_theme is not None and previous_theme.state in {"题材启动", "结构性主升", "题材分歧"}

    confirmation_dates: list[str] = []
    candidate = "无主线"
    state = "无主线"
    leaders = strong[:3] if strong else moderate[:3]
    if len(strong) >= 2:
        candidate = "结构性主升"
        current_names = {item.name for item in strong[:5]}
        previous_names = {item.name for item in previous_theme.leaders} if previous_theme else set()
        if previous_active and current_names & previous_names:
            confirmation_dates = list(previous_theme.confirmation_dates[-4:])
        today = captured.date().isoformat()
        if today not in confirmation_dates:
            confirmation_dates.append(today)
        confirmation_dates = confirmation_dates[-3:]
        state = "结构性主升" if len(confirmation_dates) >= 3 and not hard_risk else "题材启动"
    elif previous_active:
        confirmation_dates = list(previous_theme.confirmation_dates[-3:]) if previous_theme else []
        if moderate:
            candidate = "题材分歧"
            state = "题材分歧"
        else:
            candidate = "题材退潮"
            state = "题材退潮"

    leader_text = "、".join(item.name for item in leaders) if leaders else "无"
    reasons = [
        f"{len(valid)}个行业可计算，题材覆盖率{coverage:.1%}",
        f"全A上涨宽度{market_advance_ratio:.1%}，判定为{market_context}" if market_advance_ratio is not None else "全A上涨宽度缺失",
        f"领先行业：{leader_text}",
    ]
    if hard_risk and candidate == "结构性主升":
        reasons.append("市场硬风险已触发，题材只保留启动观察，不确认结构性主升")
    return MarketThemeState(
        state=state,
        candidate=candidate,
        market_context=market_context,
        coverage=round(coverage, 4),
        confirmation_days=len(confirmation_dates),
        confirmation_dates=confirmation_dates,
        leaders=leaders,
        reasons=reasons,
    )


def _liquidity_inputs(breadth: dict[str, Any]) -> dict[str, Any]:
    current = _number(breadth.get("turnover_amount"))
    previous = _number(breadth.get("previous_turnover_amount"))
    reference_date = str(breadth.get("previous_turnover_reference_date") or "")
    if current is None or previous is None or current <= 0 or previous <= 0:
        return {"available": False, "coverage": 0.0, "evidence": "缺少上一交易日同一时刻成交额"}
    delta = current / previous - 1
    bounded_delta = math.tanh(delta / 0.20)
    return {
        "available": True,
        "coverage": 1.0,
        "risk_score": _clamp(50 - bounded_delta * 35),
        "opportunity_score": _clamp(50 + bounded_delta * 35),
        "delta": delta,
        "evidence": f"成交额较{reference_date or '上一交易日同刻'}变化{delta:+.1%}",
    }


def _emotion_inputs(emotion_summary: dict[str, Any]) -> dict[str, Any]:
    latest = _record(emotion_summary.get("composite_latest")) or _record(emotion_summary.get("latest"))
    previous = _record(emotion_summary.get("composite_previous"))
    score = _number(latest.get("score"))
    previous_score = _number(previous.get("score"))
    if score is None:
        return {"available": False, "coverage": 0.0, "evidence": "综合ARBR情绪快照缺失"}
    delta = score - previous_score if previous_score is not None else 0.0
    risk = _clamp(50 + (45 - score) * 0.8 + max(-delta, 0) * 3 - max(delta, 0) * 1.5)
    opportunity = _clamp(50 + (score - 45) * 1.2 + delta * 2 - max(score - 80, 0) * 3)
    return {
        "available": True,
        "coverage": 1.0 if previous_score is not None else 0.8,
        "risk_score": risk,
        "opportunity_score": opportunity,
        "score": score,
        "delta": delta,
        "evidence": f"综合ARBR {score:.0f}，较前值{delta:+.0f}",
    }


def _factor(
    factor_id: str,
    label: str,
    score: float | None,
    weight: float,
    coverage: float,
    source: str,
    evidence: str,
) -> MarketRiskOpportunityFactor:
    available = score is not None and coverage > 0
    return MarketRiskOpportunityFactor(
        id=factor_id,
        label=label,
        score=round(_clamp(score), 2) if score is not None else None,
        weight=weight,
        coverage=round(_clamp(coverage, 0, 1), 4),
        available=available,
        source=source,
        evidence=evidence,
    )


def _weighted_score(factors: list[MarketRiskOpportunityFactor]) -> tuple[float | None, float]:
    effective_weights = [item.weight * item.coverage for item in factors if item.available and item.score is not None]
    total = sum(effective_weights)
    if total <= 0:
        return None, 0.0
    score = sum(
        (item.score or 0) * item.weight * item.coverage
        for item in factors
        if item.available and item.score is not None
    ) / total
    return round(_clamp(score), 2), round(_clamp(total / sum(item.weight for item in factors), 0, 1), 4)


def _risk_level(score: float | None) -> str:
    if score is None:
        return "数据不足"
    if score <= 25:
        return "低风险"
    if score <= 45:
        return "正常"
    if score <= 65:
        return "风险升温"
    if score <= 80:
        return "高风险"
    return "极端风险"


def _opportunity_level(score: float | None) -> str:
    if score is None:
        return "数据不足"
    if score < 30:
        return "机会稀缺"
    if score < 50:
        return "观察"
    if score < 70:
        return "机会积累"
    if score < 85:
        return "主升机会"
    return "强主升机会"


def _round_position(value: float) -> int:
    return int(round(_clamp(value, 0, 200) / 5) * 5)


def _confidence(coverage: float) -> str:
    if coverage >= 0.90:
        return "高"
    if coverage >= 0.80:
        return "中"
    if coverage >= 0.60:
        return "低"
    return "数据不足"


def _validation_default(method_version: str) -> dict[str, Any]:
    return {
        "method_version": method_version,
        "status": "数据积累中",
        "formal_snapshots": 0,
        "settled_samples": 0,
        "evidence": (
            f"{method_version}正式收盘快照0/{MODEL_VALIDATION_MIN_SNAPSHOTS}；"
            "达到样本门槛前不调整总权重或仓位。"
        ),
        "metrics": {},
    }


def _with_model_validation(
    snapshot: MarketRiskOpportunitySnapshot,
    validation: dict[str, Any],
    historical_audit: MarketModelAuditSummary | None = None,
) -> MarketRiskOpportunitySnapshot:
    update: dict[str, Any] = {
        "validation_status": str(validation.get("status") or "数据积累中"),
        "validation_samples": int(validation.get("formal_snapshots") or 0),
        "validation_evidence": str(validation.get("evidence") or ""),
    }
    if historical_audit is not None:
        update["historical_audit"] = historical_audit
    return snapshot.model_copy(update=update)


def _load_historical_model_audit() -> MarketModelAuditSummary | None:
    """Keep an unavailable or malformed audit from affecting the live model."""
    try:
        from .market_model_audit import load_latest_market_model_audit_summary

        payload = load_latest_market_model_audit_summary()
        return MarketModelAuditSummary.model_validate(payload) if payload else None
    except Exception:
        return None


def _average_ranks(values: list[float]) -> list[float]:
    """Average-tie ranks without making scipy a runtime dependency."""
    ordered = sorted(enumerate(values), key=lambda item: item[1])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(ordered):
        end = position + 1
        while end < len(ordered) and ordered[end][1] == ordered[position][1]:
            end += 1
        rank = (position + 1 + end) / 2
        for index, _value in ordered[position:end]:
            ranks[index] = rank
        position = end
    return ranks


def _spearman_correlation(left: list[float], right: list[float]) -> float | None:
    if len(left) != len(right) or len(left) < 3:
        return None
    left_ranks = _average_ranks(left)
    right_ranks = _average_ranks(right)
    left_mean = sum(left_ranks) / len(left_ranks)
    right_mean = sum(right_ranks) / len(right_ranks)
    covariance = sum((x - left_mean) * (y - right_mean) for x, y in zip(left_ranks, right_ranks, strict=True))
    left_scale = math.sqrt(sum((x - left_mean) ** 2 for x in left_ranks))
    right_scale = math.sqrt(sum((y - right_mean) ** 2 for y in right_ranks))
    if left_scale <= 0 or right_scale <= 0:
        return None
    return covariance / (left_scale * right_scale)


def _bootstrap_spearman(left: list[float], right: list[float], seed: int) -> dict[str, float | list[float] | None]:
    point = _spearman_correlation(left, right)
    if point is None:
        return {"ic": None, "ci95": [None, None]}
    generator = random.Random(seed)
    samples: list[float] = []
    for _ in range(MODEL_VALIDATION_BOOTSTRAP_SAMPLES):
        # Future five-day targets overlap on adjacent dates.  Moving blocks retain
        # that local dependence instead of treating every daily target as iid.
        indexes: list[int] = []
        while len(indexes) < len(left):
            start = generator.randrange(len(left))
            indexes.extend((start + offset) % len(left) for offset in range(MODEL_VALIDATION_BOOTSTRAP_BLOCK_DAYS))
        indexes = indexes[:len(left)]
        estimate = _spearman_correlation([left[index] for index in indexes], [right[index] for index in indexes])
        if estimate is not None:
            samples.append(estimate)
    if not samples:
        return {"ic": round(point, 6), "ci95": [None, None]}
    samples.sort()
    lower = samples[max(0, math.floor((len(samples) - 1) * 0.025))]
    upper = samples[min(len(samples) - 1, math.ceil((len(samples) - 1) * 0.975))]
    return {"ic": round(point, 6), "ci95": [round(lower, 6), round(upper, 6)]}


def _market_validation_targets(index_rows: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    clean = [
        (str(row.get("trade_date"))[:10], _number(row.get("close")))
        for row in index_rows
        if _number(row.get("close")) is not None
    ]
    targets: dict[str, tuple[float, float]] = {}
    for index in range(max(0, len(clean) - MODEL_VALIDATION_HORIZON_DAYS)):
        trade_date, base = clean[index]
        future = clean[index + MODEL_VALIDATION_HORIZON_DAYS][1]
        path = [item[1] for item in clean[index + 1:index + MODEL_VALIDATION_HORIZON_DAYS + 1]]
        if base is None or future is None or base <= 0 or not path:
            continue
        return_5d = (future / base - 1) * 100
        max_drawdown_5d = max((1 - float(value) / base) * 100 for value in path if value is not None)
        targets[trade_date] = (return_5d, max_drawdown_5d)
    return targets


def market_risk_opportunity_validation(method_version: str, *, store: Any | None = None) -> dict[str, Any]:
    """Evaluate only frozen snapshots whose subsequent five trading days are known.

    This does not tune live weights.  It records whether the fixed method has
    accumulated enough independent, post-snapshot evidence to even consider a
    future controlled version comparison.
    """
    state = _validation_default(method_version)
    try:
        if store is None:
            from .market_crowding import get_market_crowding_service

            store = get_market_crowding_service().store
        with store.connect() as conn:
            snapshot_rows = conn.execute(
                """
                SELECT trade_date, risk_score, opportunity_score
                FROM market_risk_opportunity_daily
                WHERE method_version=? AND data_coverage>=0.80
                ORDER BY trade_date
                """,
                [method_version],
            )
            snapshot_columns = [item[0] for item in snapshot_rows.description or []]
            snapshots = [dict(zip(snapshot_columns, row)) for row in snapshot_rows.fetchall()]
            try:
                benchmark_rows = conn.execute(
                    """
                    SELECT trade_date, close
                    FROM market_effect_index_daily
                    WHERE code='000985.CSI'
                    ORDER BY trade_date
                    """
                )
                benchmark_columns = [item[0] for item in benchmark_rows.description or []]
                benchmark = [dict(zip(benchmark_columns, row)) for row in benchmark_rows.fetchall()]
            except Exception:
                benchmark = []
    except Exception as exc:
        state["evidence"] = f"{method_version}验证库暂不可用：{type(exc).__name__}；不调整总权重或仓位。"
        return state

    formal_count = len(snapshots)
    targets = _market_validation_targets(benchmark)
    settled = [
        (row, targets[str(row.get("trade_date"))[:10]])
        for row in snapshots
        if str(row.get("trade_date"))[:10] in targets
        and _number(row.get("risk_score")) is not None
        and _number(row.get("opportunity_score")) is not None
    ]
    state.update({"formal_snapshots": formal_count, "settled_samples": len(settled)})
    if formal_count < MODEL_VALIDATION_MIN_SNAPSHOTS or len(settled) < MODEL_VALIDATION_MIN_SETTLED_SAMPLES:
        state["evidence"] = (
            f"{method_version}正式收盘快照{formal_count}/{MODEL_VALIDATION_MIN_SNAPSHOTS}；"
            f"已结算5日样本{len(settled)}/{MODEL_VALIDATION_MIN_SETTLED_SAMPLES}，"
            "达到门槛前不调整总权重或仓位。"
        )
        return state

    risk = [float(_number(row.get("risk_score")) or 0) for row, _target in settled]
    opportunity = [float(_number(row.get("opportunity_score")) or 0) for row, _target in settled]
    returns = [float(target[0]) for _row, target in settled]
    drawdowns = [float(target[1]) for _row, target in settled]
    metrics = {
        "risk_vs_negative_return": _bootstrap_spearman(risk, [-value for value in returns], MODEL_VALIDATION_BOOTSTRAP_SEED + 1),
        "risk_vs_drawdown": _bootstrap_spearman(risk, drawdowns, MODEL_VALIDATION_BOOTSTRAP_SEED + 2),
        "opportunity_vs_return": _bootstrap_spearman(opportunity, returns, MODEL_VALIDATION_BOOTSTRAP_SEED + 3),
        "opportunity_vs_negative_drawdown": _bootstrap_spearman(opportunity, [-value for value in drawdowns], MODEL_VALIDATION_BOOTSTRAP_SEED + 4),
    }
    directional_pass = all(
        isinstance(result.get("ci95"), list) and result["ci95"][0] is not None and float(result["ci95"][0]) > 0
        for result in metrics.values()
    )
    state["metrics"] = metrics
    state["status"] = "研究观察" if directional_pass else "未通过"
    signal_state = "四项方向检验通过" if directional_pass else "至少一项方向检验未通过"
    state["evidence"] = (
        f"{method_version}正式收盘快照{formal_count}，已结算5日样本{len(settled)}；{signal_state}。"
        "未完成版本对照与仓位成本回放，禁止自动调整总权重或仓位。"
    )
    return state


def _is_formal_model_snapshot(snapshot: MarketRiskOpportunitySnapshot) -> bool:
    captured = _as_market_time(snapshot.as_of)
    minute_of_day = captured.hour * 60 + captured.minute
    return (
        captured.weekday() < 5
        and 15 * 60 <= minute_of_day <= 15 * 60 + 10
        and snapshot.data_coverage >= 0.80
        and snapshot.risk_score is not None
        and snapshot.opportunity_score is not None
    )


def archive_formal_market_risk_opportunity(
    snapshot: MarketRiskOpportunitySnapshot,
    *,
    store: Any | None = None,
) -> dict[str, Any]:
    """Persist one idempotent official close per method and trading day."""
    if not _is_formal_model_snapshot(snapshot):
        return {"archived": False, "reason": "非正式收盘快照或覆盖率不足80%"}
    try:
        if store is None:
            from .market_crowding import get_market_crowding_service

            store = get_market_crowding_service().store
        captured = _as_market_time(snapshot.as_of)
        payload = json.dumps(snapshot.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
        with store.connect() as conn:
            conn.execute(
                """
                INSERT INTO market_risk_opportunity_daily (
                    trade_date, method_version, as_of, risk_score, opportunity_score,
                    recommended_position, data_coverage, hard_risk, snapshot_json,
                    validation_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(trade_date, method_version) DO UPDATE SET
                    as_of=excluded.as_of,
                    risk_score=excluded.risk_score,
                    opportunity_score=excluded.opportunity_score,
                    recommended_position=excluded.recommended_position,
                    data_coverage=excluded.data_coverage,
                    hard_risk=excluded.hard_risk,
                    snapshot_json=excluded.snapshot_json,
                    validation_status=excluded.validation_status,
                    created_at=excluded.created_at
                """,
                [
                    captured.date().isoformat(), snapshot.method_version, captured,
                    snapshot.risk_score, snapshot.opportunity_score, snapshot.recommended_position,
                    snapshot.data_coverage, snapshot.hard_risk, payload, snapshot.validation_status,
                ],
            )
        return {"archived": True, "trade_date": captured.date().isoformat(), "method_version": snapshot.method_version}
    except Exception as exc:
        return {"archived": False, "reason": f"{type(exc).__name__}: {exc}"}


def _classify_cycle_stage(
    cycle: dict[str, Any],
    breadth: dict[str, Any],
    emotion: dict[str, Any],
    *,
    hard_risk: bool,
) -> tuple[str, dict[str, float], list[str]]:
    primary = _record(cycle.get("primary"))
    if not primary.get("available"):
        return "数据不足", {stage: 0.0 for stage in CYCLE_STAGES}, ["上证指数250日历史不足，禁止输出正式周期阶段"]

    latest = float(primary["latest"])
    ma20 = float(primary["ma20"])
    ma60 = float(primary["ma60"])
    position60 = float(primary["position_60"])
    position120 = float(primary["position_120"])
    position250 = float(primary["position_250"])
    composite_position = float(primary["composite_position"])
    return5 = float(primary["return_5"])
    return20 = float(primary["return_20"])
    return60 = float(primary["return_60"])
    short_score = float(primary["short_score"])
    medium_score = float(primary["medium_score"])
    trend_score = float(primary["trend_score"])
    slope_score = float(primary["ma20_slope_score"])
    breadth_score = float(breadth.get("breadth_opportunity") or 0.0)
    breadth_risk = float(breadth.get("breadth_risk") or 50.0)
    advance_ratio = float(breadth.get("advance_ratio") or 0.5)
    profit_effect = float(breadth.get("profit_effect") or 50.0)
    emotion_score = float(emotion.get("score") or 50.0)
    growth_score = float(cycle.get("growth_confirmation") or 50.0)
    near_ma20 = latest >= ma20 * 0.995
    breadth_is_strong = breadth_score >= 55 and advance_ratio >= 0.55
    breadth_is_weak = breadth_score < 45 or advance_ratio < 0.45 or breadth_risk >= 50
    fall_speed = _clamp((-return20 - 0.02) / 0.10 * 100)
    extension = _clamp((latest / ma20 - 1 - 0.03) / 0.08 * 100)
    weakening = _clamp(0.45 * (100 - short_score) + 0.35 * breadth_risk + 0.20 * max(-return5 * 1000, 0))

    stage_scores = {
        "底部筑底": _clamp(0.55 * (100 - composite_position) + 0.20 * (100 - fall_speed) + 0.15 * (100 - breadth_risk) + 0.10 * (100 - short_score)),
        "复苏启动": _clamp(0.30 * (100 - abs(composite_position - 35) * 2) + 0.30 * short_score + 0.20 * breadth_score + 0.10 * slope_score + 0.10 * growth_score),
        "主升浪": _clamp(0.35 * trend_score + 0.20 * short_score + 0.15 * medium_score + 0.15 * breadth_score + 0.15 * growth_score),
        "高位狂热": _clamp(0.35 * composite_position + 0.20 * extension + 0.20 * emotion_score + 0.25 * profit_effect),
        "见顶分歧": _clamp(0.35 * composite_position + 0.30 * weakening + 0.20 * breadth_risk + 0.15 * max(-return5 * 1000, 0)),
        "下跌回落": _clamp(0.35 * (100 - short_score) + 0.25 * (100 - medium_score) + 0.20 * fall_speed + 0.20 * breadth_risk),
        "恐慌杀跌": _clamp(0.30 * fall_speed + 0.25 * breadth_risk + 0.20 * (100 - emotion_score) + 0.15 * (100 - composite_position) + 0.10 * max(-return5 * 1000, 0)),
    }

    panic_condition = hard_risk or (return20 <= -0.10 and advance_ratio <= 0.30) or (return5 <= -0.05 and int(breadth.get("limit_down") or 0) >= 30)
    if panic_condition:
        candidate = "恐慌杀跌"
    elif composite_position >= 80 and latest > ma20 and return20 >= 0.08 and (emotion_score >= 70 or profit_effect >= 75):
        candidate = "高位狂热"
    elif composite_position >= 70 and (latest < ma20 or return5 < 0 or breadth_score < 45):
        candidate = "见顶分歧"
    elif composite_position >= 40 and latest > ma20 > ma60 and slope_score >= 55 and return60 > 0.03 and (growth_score >= 55 or breadth_score >= 55):
        candidate = "主升浪"
    elif composite_position <= 60 and near_ma20 and return20 >= 0 and (slope_score >= 50 or breadth_score >= 45):
        candidate = "复苏启动"
    elif composite_position <= 30 and position60 <= 35:
        candidate = "底部筑底"
    elif latest < ma20 and (ma20 < ma60 or return20 < -0.02) and (return5 < 0 or breadth_is_weak or not near_ma20 or not breadth_is_strong):
        candidate = "下跌回落"
    else:
        candidate = max(stage_scores, key=stage_scores.get)

    relation = "上方" if latest >= ma20 else "下方"
    reasons = [
        f"上证60/120/250日位置{position60:.0f}%/{position120:.0f}%/{position250:.0f}%，综合阶段位置{composite_position:.0f}%",
        f"上证位于20日均线{relation}，20日涨跌{return20:+.1%}，60日涨跌{return60:+.1%}",
        f"创业板与科创50趋势确认{growth_score:.0f}分，市场上涨宽度{advance_ratio:.1%}",
    ]
    return candidate, {key: round(value, 2) for key, value in stage_scores.items()}, reasons


def calculate_market_risk_opportunity(
    *,
    indexes: list[MarketMonitorIndexQuote],
    breadth: dict[str, Any],
    emotion_summary: dict[str, Any],
    industry_changes: list[float] | None = None,
    industries: list[dict[str, Any]] | None = None,
    as_of: datetime | None = None,
    previous: MarketRiskOpportunitySnapshot | None = None,
    comparison_previous: MarketRiskOpportunitySnapshot | None = None,
    market_effects: Any | None = None,
    breadth_history: list[dict[str, Any]] | None = None,
    model_validation: dict[str, Any] | None = None,
    historical_audit: MarketModelAuditSummary | None = None,
    method_version: str | None = None,
    history_root: Path | None = None,
    historical_closes: dict[str, list[float]] | None = None,
) -> MarketRiskOpportunitySnapshot:
    captured = _as_market_time(as_of)
    active_method_version = method_version or METHOD_VERSION
    validation = model_validation or _validation_default(active_method_version)
    cycle = _cycle_inputs(indexes, history_root or HISTORY_ROOT, historical_closes)
    industry_rows = industries or []
    effective_industry_changes = industry_changes or [
        value
        for value in (_number(_record(row).get("change_pct")) for row in industry_rows)
        if value is not None
    ]
    breadth_inputs = _breadth_inputs(breadth, effective_industry_changes, breadth_history)
    liquidity = _liquidity_inputs(breadth)
    emotion = _emotion_inputs(emotion_summary)
    effects_enabled = bool(market_effects and getattr(market_effects, "model_enabled", False))
    effect_profit = _number(getattr(getattr(market_effects, "profit", None), "score", None)) if effects_enabled else None
    effect_loss = _number(getattr(getattr(market_effects, "loss", None), "score", None)) if effects_enabled else None
    model_breadth_inputs = dict(breadth_inputs)
    if effect_profit is not None:
        model_breadth_inputs["profit_effect"] = effect_profit
    if effect_loss is not None:
        model_breadth_inputs["breadth_risk"] = effect_loss

    risk_factors = [
        _factor("cycle_position", "60/120/250日周期位置与趋势", cycle.get("risk_score"), RISK_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "上证指数、创业板指、科创50历史行情", cycle.get("evidence", "")),
        _factor("loss_effect" if effects_enabled else "breadth_tail", "亏钱指数" if effects_enabled else "市场宽度与尾部风险", model_breadth_inputs.get("breadth_risk"), RISK_FACTOR_WEIGHTS["breadth_tail"], breadth_inputs.get("coverage", 0) if effects_enabled else model_breadth_inputs.get("tail_coverage", 0), "历史市场池与全A正式日线" if effects_enabled else "全A实时行情与强弱池", getattr(getattr(market_effects, "loss", None), "evidence", "") if effects_enabled else breadth_inputs.get("evidence", "")),
        _factor("liquidity", "同时段流动性", liquidity.get("risk_score"), RISK_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "全市场成交额", liquidity.get("evidence", "")),
        _factor("emotion", "ARBR情绪趋势", emotion.get("risk_score"), RISK_FACTOR_WEIGHTS["emotion"], emotion.get("coverage", 0), "综合ARBR快照", emotion.get("evidence", "")),
        _factor("industry_structure", "行业扩散与分化", breadth_inputs.get("industry_risk"), RISK_FACTOR_WEIGHTS["industry_structure"], breadth_inputs.get("industry_coverage", 0), "热力图行业聚合", breadth_inputs.get("industry_evidence", "")),
        _factor("growth_divergence", "成长指数背离", cycle.get("growth_risk"), RISK_FACTOR_WEIGHTS["growth_divergence"], cycle.get("coverage", 0), "创业板指与科创50历史行情", cycle.get("evidence", "")),
    ]
    opportunity_factors = [
        _factor("cycle_position", "低位机会与右侧趋势", cycle.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["cycle_position"], cycle.get("coverage", 0), "上证指数、创业板指、科创50历史行情", cycle.get("evidence", "")),
        _factor("breadth", "全A上涨宽度", breadth_inputs.get("stock_breadth_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["breadth"], breadth_inputs.get("coverage", 0), "全A实时行情", breadth_inputs.get("evidence", "")),
        _factor("industry_diffusion", "行业上涨扩散", breadth_inputs.get("industry_opportunity"), OPPORTUNITY_FACTOR_WEIGHTS["industry_diffusion"], breadth_inputs.get("industry_coverage", 0), "热力图行业聚合", breadth_inputs.get("industry_evidence", "")),
        _factor("profit_effect", "赚钱指数" if effects_enabled else "涨停与强势池赚钱指数", model_breadth_inputs.get("profit_effect"), OPPORTUNITY_FACTOR_WEIGHTS["profit_effect"], breadth_inputs.get("coverage", 0) if effects_enabled else model_breadth_inputs.get("profit_coverage", 0), "历史市场池与全A正式日线" if effects_enabled else "涨停/跌停/炸板/强势池", getattr(getattr(market_effects, "profit", None), "evidence", "") if effects_enabled else breadth_inputs.get("evidence", "")),
        _factor("liquidity", "同时段增量成交", liquidity.get("opportunity_score"), OPPORTUNITY_FACTOR_WEIGHTS["liquidity"], liquidity.get("coverage", 0), "全市场成交额", liquidity.get("evidence", "")),
        _factor("growth_confirmation", "成长指数确认", cycle.get("growth_confirmation"), OPPORTUNITY_FACTOR_WEIGHTS["growth_confirmation"], cycle.get("coverage", 0), "创业板指与科创50历史行情", cycle.get("evidence", "")),
    ]
    raw_risk, risk_coverage = _weighted_score(risk_factors)
    raw_opportunity, opportunity_coverage = _weighted_score(opportunity_factors)
    coverage = min(
        risk_coverage,
        opportunity_coverage,
        float(cycle.get("coverage") or 0.0),
        float(breadth_inputs.get("coverage") or 0.0),
    )

    hard_risk = bool(breadth_inputs.get("hard_risk")) or (raw_risk is not None and raw_risk >= 85)
    risk = raw_risk
    opportunity = raw_opportunity
    effective_previous = previous if previous and previous.method_version == active_method_version else None
    minute_of_day = captured.hour * 60 + captured.minute
    intraday_estimate = _is_trading_session(captured) and minute_of_day < 15 * 60
    if effective_previous and effective_previous.as_of.date() == captured.date() and intraday_estimate:
        def blend(current: float | None, previous_value: float | None) -> float | None:
            if current is None or previous_value is None:
                return current
            change = abs(current - previous_value)
            alpha = 0.35 if change <= 5 else 0.60 if change <= 15 else 0.80
            return alpha * current + (1 - alpha) * previous_value

        if not hard_risk:
            risk = blend(risk, effective_previous.risk_score)
        opportunity = blend(opportunity, effective_previous.opportunity_score)
    risk = round(_clamp(risk), 2) if risk is not None else None
    opportunity = round(_clamp(opportunity), 2) if opportunity is not None else None

    stage_candidate, stage_scores, stage_reasons = _classify_cycle_stage(
        cycle,
        model_breadth_inputs,
        emotion,
        hard_risk=hard_risk,
    )
    if stage_candidate == "主升浪" and coverage >= 0.80 and not hard_risk:
        if effective_previous and effective_previous.stage_candidate == "主升浪":
            stage_confirmation_dates = list(effective_previous.stage_confirmation_dates[-4:])
        else:
            stage_confirmation_dates = []
        today = captured.date().isoformat()
        if today not in stage_confirmation_dates:
            stage_confirmation_dates.append(today)
        stage_confirmation_dates = stage_confirmation_dates[-3:]
        confirmation_count = len(stage_confirmation_dates)
        market_stage = "主升浪" if confirmation_count >= 3 else "复苏启动"
    else:
        stage_confirmation_dates = []
        confirmation_count = 0
        market_stage = stage_candidate

    theme_state = _theme_state_inputs(
        industry_rows,
        breadth,
        captured=captured,
        previous=effective_previous,
        hard_risk=hard_risk,
    )

    if market_stage == "主升浪" and risk is not None and opportunity is not None:
        opportunity_multiplier = _clamp((opportunity - 65) / 20, 0, 1)
        risk_multiplier = _clamp((55 - risk) / 30, 0, 1)
        market_strategic_position = _round_position(70 + 20 * opportunity_multiplier * risk_multiplier)
    elif market_stage == "复苏启动" and opportunity is not None:
        market_strategic_position = _round_position(35 + 15 * _clamp((opportunity - 45) / 30, 0, 1))
    elif market_stage == "高位狂热":
        market_strategic_position = 50
    elif market_stage == "见顶分歧":
        market_strategic_position = 30
    elif market_stage == "下跌回落":
        market_strategic_position = 15
    elif market_stage == "恐慌杀跌":
        market_strategic_position = 10
    else:
        market_strategic_position = 30
    strategic_position = market_strategic_position
    if market_stage in {"底部筑底", "复苏启动"} and not hard_risk and (risk is None or risk < 65):
        if theme_state.state == "题材启动":
            strategic_position = max(strategic_position, 35)
        elif theme_state.state == "结构性主升":
            if market_stage == "底部筑底":
                strategic_position = max(strategic_position, 40)
            else:
                strategic_position = max(strategic_position, 45)
    theme_position_adjustment = max(strategic_position - market_strategic_position, 0)
    if hard_risk:
        risk_cap = 20
    elif risk is None:
        risk_cap = 40
    elif risk < 65:
        risk_cap = 200
    elif risk < 75:
        risk_cap = 60
    elif risk < 80:
        risk_cap = 40
    else:
        risk_cap = 20
    if coverage >= 0.80:
        data_cap = 200
    elif coverage >= 0.70:
        data_cap = 100
    elif coverage >= 0.60:
        data_cap = 60
    else:
        data_cap = 40
    recommended = _round_position(min(strategic_position, risk_cap, data_cap))
    own_capital = min(recommended, 100)
    financing = max(recommended - 100, 0) if market_stage == "主升浪" else 0
    if market_stage != "主升浪":
        recommended = own_capital

    current_portfolio = _current_portfolio_fields(recommended)

    warnings: list[str] = []
    if coverage < 0.80:
        warnings.append("核心数据覆盖率低于80%，禁止新增融资仓位")
    if _number(breadth_inputs.get("coverage")) is not None and float(breadth_inputs.get("coverage")) < 0.90:
        warnings.append("全A实时行情覆盖率低于90%，宽度结论已降级")
    if not liquidity.get("available"):
        warnings.append("缺少上一交易日同刻成交额，流动性因子未参与计算")
    if hard_risk:
        warnings.append("尾部风险触发，风险分数不执行平滑")
    if not cycle.get("available"):
        warnings.append("上证指数250日历史不足，周期阶段仅作降级观察")
    if stage_candidate == "主升浪" and market_stage != "主升浪":
        warnings.append(f"大盘主升候选已确认{confirmation_count}/3个交易日，确认前保持复苏启动仓位")
    if theme_state.candidate == "结构性主升" and theme_state.state != "结构性主升":
        warnings.append(f"题材主升候选已确认{theme_state.confirmation_days}/3个交易日，当前按题材启动处理")
    if market_effects is not None and not effects_enabled:
        warnings.append("赚钱/亏钱指数处于研究观察，未纳入风险、机遇和仓位模型")
    if active_method_version == METHOD_VERSION:
        warnings.append(str(validation.get("evidence") or "模型验证证据不足，暂不调整总权重或仓位。"))
    if historical_audit is not None and historical_audit.position_conclusion:
        warnings.append(historical_audit.position_conclusion)

    primary = _record(cycle.get("primary"))
    cycle_position = None
    if primary.get("available"):
        cycle_position = MarketCyclePosition(
            latest=round(float(primary["latest"]), 2),
            history_days=int(primary["history_days"]),
            ma20=round(float(primary["ma20"]), 2),
            ma60=round(float(primary["ma60"]), 2),
            ma120=round(float(primary["ma120"]), 2),
            ma250=round(float(primary["ma250"]), 2),
            position_60=round(float(primary["position_60"]), 2),
            position_120=round(float(primary["position_120"]), 2),
            position_250=round(float(primary["position_250"]), 2),
            composite_position=round(float(primary["composite_position"]), 2),
            return_20=round(float(primary["return_20"]) * 100, 2),
            return_60=round(float(primary["return_60"]) * 100, 2),
            return_120=round(float(primary["return_120"]) * 100, 2),
            return_250=round(float(primary["return_250"]) * 100, 2),
            drawdown_60=round(float(primary["drawdown_60"]) * 100, 2),
            drawdown_120=round(float(primary["drawdown_120"]) * 100, 2),
            drawdown_250=round(float(primary["drawdown_250"]) * 100, 2),
            long_cycle_state=str(cycle.get("long_cycle_state") or "数据不足"),
            growth_confirmation_score=round(float(cycle["growth_confirmation"]), 2) if cycle.get("growth_confirmation") is not None else None,
            stage_scores=stage_scores,
            reasons=stage_reasons,
        )

    return MarketRiskOpportunitySnapshot(
        method_version=active_method_version,
        as_of=captured,
        slot=_slot(captured),
        previous_as_of=comparison_previous.as_of if comparison_previous else None,
        previous_risk_score=comparison_previous.risk_score if comparison_previous else None,
        previous_opportunity_score=comparison_previous.opportunity_score if comparison_previous else None,
        previous_recommended_position=comparison_previous.recommended_position if comparison_previous else None,
        risk_score=risk,
        risk_level=_risk_level(risk),
        opportunity_score=opportunity,
        opportunity_level=_opportunity_level(opportunity),
        market_stage=market_stage,
        stage_candidate=stage_candidate,
        stage_confirmation_count=confirmation_count,
        stage_confirmation_dates=stage_confirmation_dates,
        theme_state=theme_state,
        market_strategic_position=market_strategic_position,
        theme_position_adjustment=theme_position_adjustment,
        strategic_position=strategic_position,
        risk_cap=risk_cap,
        data_cap=data_cap,
        recommended_position=recommended,
        own_capital_position=own_capital,
        financing_position=financing,
        current_own_capital_position=current_portfolio["current_own_capital_position"],
        current_financing_position=current_portfolio["current_financing_position"],
        current_total_position=current_portfolio["current_total_position"],
        current_position_note=current_portfolio["current_position_note"],
        position_gap=current_portfolio["position_gap"],
        data_coverage=coverage,
        confidence=_confidence(coverage),
        validation_status=str(validation.get("status") or "数据积累中"),
        validation_samples=int(validation.get("formal_snapshots") or 0),
        validation_evidence=str(validation.get("evidence") or ""),
        historical_audit=historical_audit,
        hard_risk=hard_risk,
        main_confirmation_count=confirmation_count,
        cycle_position=cycle_position,
        market_effects=market_effects,
        risk_factors=risk_factors,
        opportunity_factors=opportunity_factors,
        warnings=warnings,
    )


def load_latest_market_risk_opportunity() -> MarketRiskOpportunitySnapshot | None:
    if not LATEST_SNAPSHOT.exists():
        return None
    try:
        payload = json.loads(LATEST_SNAPSHOT.read_text(encoding="utf-8-sig"))
        snapshot = _sync_snapshot_portfolio(MarketRiskOpportunitySnapshot.model_validate(payload))
        if snapshot.market_effects is not None:
            snapshot = snapshot.model_copy(update={
                "market_effects": _with_previous_close_effects(
                    snapshot.market_effects,
                    load_previous_trading_day_market_risk_opportunity(snapshot.as_of),
                )
            })
        # The fast homepage path reads a frozen snapshot directly.  Attach the
        # latest durable audit here too, so it cannot silently omit the model's
        # verified usage boundary while the full path includes it.
        historical_audit = _load_historical_model_audit()
        if historical_audit is not None:
            snapshot = snapshot.model_copy(update={"historical_audit": historical_audit})
        return snapshot
    except Exception:
        return None


def load_previous_trading_day_market_risk_opportunity(captured: datetime) -> MarketRiskOpportunitySnapshot | None:
    if not SNAPSHOT_DIR.exists():
        return None
    captured_date = _as_market_time(captured).date()
    candidate_days = sorted(
        (path for path in SNAPSHOT_DIR.iterdir() if path.is_dir() and path.name < captured_date.isoformat()),
        key=lambda path: path.name,
    )
    for day_dir in reversed(candidate_days):
        snapshot_files = sorted(
            (path for path in day_dir.glob("*.json") if path.name != "latest.json"),
            key=lambda path: path.stem,
        )
        if not snapshot_files:
            continue
        try:
            payload = json.loads(snapshot_files[-1].read_text(encoding="utf-8-sig"))
            return _sync_snapshot_portfolio(MarketRiskOpportunitySnapshot.model_validate(payload))
        except Exception:
            continue
    return None


def _with_previous_close_effects(
    effects: MarketProfitLossEffects,
    previous: MarketRiskOpportunitySnapshot | None,
) -> MarketProfitLossEffects:
    if effects.data_status != "盘中估算":
        return effects
    closed = None
    if previous is not None:
        previous_date = _as_market_time(previous.as_of).date()
        day_dir = SNAPSHOT_DIR / previous_date.isoformat()
        # A later after-hours refresh can replace the 15:00 estimate with an
        # older formal score; scan the close-hour snapshots for same-day data.
        for path in sorted(day_dir.glob("15-*.json"), reverse=True):
            try:
                candidate = MarketRiskOpportunitySnapshot.model_validate_json(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            value = candidate.market_effects
            value_time = _as_market_time(value.as_of) if value and value.as_of else None
            if (
                value_time is not None
                and value_time.date() == previous_date
                and value_time.hour == 15
                and value.data_status in {"盘中估算", "正式冻结", "研究观察"}
            ):
                closed = value
                break
    return effects.model_copy(update={
        "profit": effects.profit.model_copy(update={
            "previous_score": closed.profit.score if closed else None
        }),
        "loss": effects.loss.model_copy(update={
            "previous_score": closed.loss.score if closed else None
        }),
    })


def align_previous_close_effects(effects: MarketProfitLossEffects, captured: datetime) -> MarketProfitLossEffects:
    return _with_previous_close_effects(effects, load_previous_trading_day_market_risk_opportunity(captured))


def save_market_risk_opportunity(snapshot: MarketRiskOpportunitySnapshot) -> None:
    payload = snapshot.model_dump(mode="json")
    captured = snapshot.as_of.astimezone(TZ)
    slot_time = _as_market_time(datetime.fromisoformat(snapshot.slot)) if snapshot.slot else captured
    day_dir = SNAPSHOT_DIR / slot_time.date().isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = day_dir / f"{slot_time.strftime('%H-%M')}.json"
    encoded = json.dumps(payload, ensure_ascii=False, indent=2)
    with _WRITE_LOCK:
        temp_latest = LATEST_SNAPSHOT.with_suffix(".tmp")
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        snapshot_path.write_text(encoded, encoding="utf-8")
        temp_latest.write_text(encoded, encoding="utf-8")
        temp_latest.replace(LATEST_SNAPSHOT)


def get_or_calculate_market_risk_opportunity(
    *,
    indexes: list[MarketMonitorIndexQuote],
    breadth: dict[str, Any],
    emotion_summary: dict[str, Any],
    industry_changes: list[float] | None = None,
    industries: list[dict[str, Any]] | None = None,
    as_of: datetime | None = None,
    force: bool = False,
) -> MarketRiskOpportunitySnapshot:
    captured = _as_market_time(as_of)
    breadth_history: list[dict[str, Any]] = []
    try:
        from .market_profit_loss import get_market_profit_loss_service

        effect_service = get_market_profit_loss_service()
        market_effects = effect_service.latest_effects()
        if _is_trading_session(captured) and isinstance(breadth, dict) and _number(breadth.get("advance_count")) is not None and _number(breadth.get("decline_count")) is not None:
            estimate = getattr(effect_service, "estimate_intraday_effects", None)
            if callable(estimate):
                market_effects = estimate(breadth, captured)
        load_history = getattr(effect_service, "breadth_history", None)
        if callable(load_history):
            breadth_history = load_history(captured.date().isoformat(), NORMALIZATION_HISTORY_DAYS)
    except Exception:
        market_effects = None
    live_breadth_available = isinstance(breadth, dict) and _number(breadth.get("advance_count")) is not None and _number(breadth.get("decline_count")) is not None
    active_method_version = V9_METHOD_VERSION if market_effects and market_effects.model_enabled else METHOD_VERSION
    model_validation = market_risk_opportunity_validation(active_method_version)
    historical_audit = _load_historical_model_audit()
    previous = load_latest_market_risk_opportunity()
    comparison_previous = load_previous_trading_day_market_risk_opportunity(captured)
    if market_effects is not None:
        market_effects = _with_previous_close_effects(market_effects, comparison_previous)
    if not _is_trading_session(captured):
        if previous is not None and previous.method_version == active_method_version:
            previous = _with_model_validation(previous, model_validation, historical_audit)
            if market_effects is not None and previous.market_effects != market_effects:
                warnings = list(previous.warnings or [])
                notice = "赚钱/亏钱指数处于研究观察，未纳入风险、机遇和仓位模型"
                if not getattr(market_effects, "model_enabled", False) and notice not in warnings:
                    warnings.append(notice)
                previous = previous.model_copy(update={"market_effects": market_effects, "warnings": warnings})
                save_market_risk_opportunity(previous)
            return previous
        if previous is not None:
            frozen_validation = market_risk_opportunity_validation(previous.method_version)
            previous = _with_model_validation(previous, frozen_validation, historical_audit)
            warnings = list(previous.warnings or [])
            notice = f"当前展示{previous.method_version}已冻结快照；{active_method_version}将在下一交易日首个实时槽位生成。"
            if notice not in warnings:
                warnings.append(notice)
            return previous.model_copy(update={"warnings": warnings})
        raise RuntimeError("非交易时段缺少可复用的市场风险机遇快照")
    if not force and previous and previous.method_version == active_method_version and previous.slot == _slot(captured):
        if previous.previous_as_of is not None or comparison_previous is None:
            # Keep the model slot frozen, but refresh market effects immediately.
            if live_breadth_available and market_effects is not None and previous.market_effects != market_effects:
                warnings = list(previous.warnings or [])
                notice = "赚钱/亏钱指数已按最新盘中数据刷新，风险机遇与仓位仍按当前槽位冻结"
                if notice not in warnings:
                    warnings.append(notice)
                refreshed = previous.model_copy(update={"market_effects": market_effects, "warnings": warnings})
                save_market_risk_opportunity(refreshed)
                return refreshed
            return _with_model_validation(previous, model_validation, historical_audit)
    snapshot = calculate_market_risk_opportunity(
        indexes=indexes,
        breadth=breadth,
        emotion_summary=emotion_summary,
        industry_changes=industry_changes,
        industries=industries,
        as_of=captured,
        previous=previous,
        comparison_previous=comparison_previous,
        market_effects=market_effects,
        breadth_history=breadth_history,
        model_validation=model_validation,
        historical_audit=historical_audit,
        method_version=active_method_version,
    )
    save_market_risk_opportunity(snapshot)
    return snapshot


def refresh_market_risk_opportunity() -> dict[str, Any]:
    from .homepage_cache import invalidate
    from .market_monitor import get_market_monitor_overview

    invalidate("market_monitor_overview")
    overview = get_market_monitor_overview()
    snapshot = overview.risk_opportunity
    archive = archive_formal_market_risk_opportunity(snapshot) if snapshot else {"archived": False, "reason": "快照不可用"}
    if snapshot and archive.get("archived"):
        validation = market_risk_opportunity_validation(snapshot.method_version)
        snapshot = _with_model_validation(snapshot, validation)
        save_market_risk_opportunity(snapshot)
        archive = archive_formal_market_risk_opportunity(snapshot)
    return {
        "ok": snapshot is not None,
        "snapshot": snapshot.model_dump(mode="json") if snapshot else None,
        "archive": archive,
    }
