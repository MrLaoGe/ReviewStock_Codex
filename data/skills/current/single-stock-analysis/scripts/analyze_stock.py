from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

try:
    import numpy as np
except ImportError:  # pragma: no cover - the application declares numpy
    np = None  # type: ignore[assignment]


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[4]
BACKEND_DIR = REPO_ROOT / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from xiaoxie3.data_sources import DataSourcePolicy, get_data_source_router
    from xiaoxie3.paths import RUNTIME_DIR
except Exception:  # permits importing pure factor functions in a minimal test env
    DataSourcePolicy = None  # type: ignore[assignment]
    RUNTIME_DIR = REPO_ROOT / "runtime"
    get_data_source_router = None  # type: ignore[assignment]


WINDOWS = (5, 20, 60, 120, 250)
INDEX_CODES = {
    "上证指数": "000001.SH",
    "沪深300": "000300.SH",
    "中证500": "000905.SH",
    "中证1000": "000852.SH",
    "创业板指": "399006.SZ",
    "科创50": "000688.SH",
}

# Evidence that is specific to 000852.SZ and is not exposed by the daily quote
# router.  It is deliberately structured as dated evidence so an older
# ``--as-of`` run cannot accidentally use later disclosures.
COMPANY_EVIDENCE = {
    "000852.SZ": {
        "source": "石化机械2026年半年度报告",
        "url": "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12559829&stockid=000852",
        "published_date": "2026-08-28",
        "data_as_of": "2026-06-30",
        "main_business": "综合能源装备研发、制造和专业技术服务；业务覆盖油气开采高端装备、油气集输、加氢制氢装备及油气机械设备检测，形成油气装备为核心、新兴产业和服务业务为增长极的‘一体两极’布局。",
        "products": [
            {"name": "石油机械设备", "revenue": 1773473338.87, "revenue_share": 0.5679, "cost": 1518946915.54, "gross_margin": 0.1435, "yoy": -0.0972},
            {"name": "钻头及钻具", "revenue": 350854702.96, "revenue_share": 0.1123, "cost": 259009720.79, "gross_margin": 0.2619, "yoy": 0.0082},
            {"name": "油气钢管", "revenue": 648194074.55, "revenue_share": 0.2076, "cost": 637384492.75, "gross_margin": 0.0167, "yoy": 0.0831},
            {"name": "氢能装备", "revenue": 28082094.30, "revenue_share": 0.0090, "cost": 27880578.29, "gross_margin": 0.0072, "yoy": -0.4413},
            {"name": "其他", "revenue": 79389912.48, "revenue_share": 0.0254, "cost": 45008398.87, "gross_margin": 0.4335, "yoy": 0.0869},
        ],
        "regions": [
            {"name": "境内", "revenue": 2080426851.71, "revenue_share": 0.7440, "cost": 1786698981.77},
            {"name": "境外", "revenue": 799567271.45, "revenue_share": 0.2560, "cost": 701531124.47},
        ],
        "customer_structure": "2025年年报披露关联方收入31.33亿元、非关联方收入40.70亿元；前五大客户销售额44.56亿元，占营业收入61.85%。客户集中度和关联交易均需持续跟踪。",
        "orders": "2026年半年度报告期末已签订但尚未履行或尚未履行完毕的履约义务为57.89亿元，其中预计2026年下半年确认44.65亿元、2027年确认8.41亿元、2028年及以后确认4.83亿元。报告期新增物探装备订货1759万元、水下井口合同总额7144万元、LNG加气设备34台套订单5544万元。",
        "competitive_position": "公司年报自述为国内研发实力领先、产品门类齐全的综合能源装备企业；已形成‘四超’核心技术并出口43个国家和地区。该结论属于公司披露，不等同于独立市场份额排名。",
        "company_evidence_level": "A（公司定期报告）",
    }
}

OIL_CONTEXT = {
    "as_of": "2026-09-09",
    "facts": [
        {"topic": "Brent", "value": "约100.29美元/桶（盘中曾上破100美元）", "trend": "阶段上行，单日快速上涨", "published_date": "2026-09-09", "data_as_of": "2026-09-09", "source": "Associated Press", "url": "https://apnews.com/article/7538e6386a819bcdc2547d530ec3472e", "level": "B"},
        {"topic": "WTI", "value": "约94.77美元/桶", "trend": "阶段上行", "published_date": "2026-09-09", "data_as_of": "2026-09-09", "source": "Associated Press", "url": "https://apnews.com/article/7538e6386a819bcdc2547d530ec3472e", "level": "B"},
        {"topic": "OPEC+产量安排", "value": "七国会议决定维持2026年9月的必需产量安排，用于2026年10月；具体配额以公告表格为准", "trend": "供给端未因本次会议进一步快速增产", "published_date": "2026-09-06", "data_as_of": "2026-09-06", "source": "OPEC", "url": "https://www.opec.org/pr-detail/613-6-september-2026.html", "level": "A"},
        {"topic": "地缘政治与供应链", "value": "中东冲突、设施/船运风险推升运输和保险不确定性；油价上涨不等于设备订单立即增加", "trend": "供应链风险上升", "published_date": "2026-09-09", "data_as_of": "2026-09-09", "source": "Associated Press / ICIS", "url": "https://www.icis.com/explore/resources/news/2026/09/09/11232511/oil-jumps-amid-fresh-us-iran-strikes-in-mideast-brent-crude-at-above-99-bbl/", "level": "B"},
        {"topic": "中国石油勘探开发资本开支", "value": "2026年油气和新能源资本性支出预计2208亿元", "trend": "维持较高投入，需继续核对实际执行和设备招标", "published_date": "2026-03-20", "data_as_of": "2025-12-31/2026计划", "source": "中国石油2025年年报", "url": "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12034549&stockid=601857", "level": "A"},
        {"topic": "中国石化勘探开发资本开支", "value": "2026年计划勘探及开发资本支出723亿元；总资本支出1316亿至1486亿元", "trend": "上游资本开支计划明确，仍需拆解到招标和供应商订单", "published_date": "2026-03-20", "data_as_of": "2026计划", "source": "中国石化2025年度报告摘要", "url": "https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12009908&stockid=600028", "level": "A"},
    ],
    "transmission": [
        "油价上涨→油企预算：通常先影响预算重估、项目经济性和资本开支优先级，时间尺度为数周至数月。",
        "油企预算→设备招标：经过立项、技术方案、招标和供应商认证，通常滞后数月，且受油价持续性、库存和现金流约束。",
        "设备招标→石化机械收入：合同签订、生产交付、验收和收入确认继续滞后，可能跨季度至年度；本次油价上涨尚不能单独证明已传导至石化机械订单。",
    ],
    "conclusion": "油价是行业景气的外部催化，但截至报告时点没有将油价、资本开支计划与石化机械新增订单逐笔匹配的证据，因此‘油价上涨已传导至公司订单’暂判为未证实。",
}


def normalize_ts_code(value: Any) -> str:
    """Normalize a six-digit A-share code while preserving an explicit exchange."""
    text = str(value or "").strip().upper().replace(" ", "")
    match = re.search(r"(?<!\d)(\d{6})(?:\.(SH|SZ|BJ|SS))?", text)
    if not match:
        raise ValueError(f"无法识别 A 股代码：{value}")
    code, exchange = match.group(1), match.group(2)
    exchange = exchange or ("SH" if code.startswith(("5", "6", "688")) else "BJ" if code.startswith(("4", "8")) else "SZ")
    if exchange == "SS":
        exchange = "SH"
    return f"{code}.{exchange}"


def _number(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _date_text(value: Any) -> str:
    text = str(value or "").strip().replace("/", "-")
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10]


def _sorted_bars(rows: Any) -> list[dict[str, Any]]:
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        close = _number(row.get("close"))
        trade_date = _date_text(row.get("trade_date") or row.get("date"))
        if close is None or close <= 0 or not trade_date:
            continue
        result.append({**row, "trade_date": trade_date, "close": close})
    return sorted(result, key=lambda item: item["trade_date"])


def return_pct(closes: list[float], window: int) -> float | None:
    if len(closes) <= window or closes[-1 - window] in (None, 0):
        return None
    return closes[-1] / closes[-1 - window] - 1.0


def max_drawdown(closes: list[float], window: int | None = None) -> float | None:
    values = closes[-window:] if window and len(closes) >= window else closes
    if not values:
        return None
    peak = values[0]
    drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = min(drawdown, value / peak - 1.0)
    return drawdown


def percentile_rank(value: float | None, history: list[float]) -> float | None:
    values = [item for item in history if _number(item) is not None]
    if value is None or not values:
        return None
    return sum(item <= value for item in values) / len(values)


def log_trend(closes: list[float], window: int = 60) -> dict[str, float | None]:
    values = closes[-window:]
    if len(values) < max(20, window // 2) or any(item <= 0 for item in values) or np is None:
        return {"slope_per_day": None, "residual_volatility": None}
    x = np.arange(len(values), dtype=float)
    y = np.log(np.asarray(values, dtype=float))
    slope, intercept = np.polyfit(x, y, 1)
    residual = y - (slope * x + intercept)
    return {"slope_per_day": float(slope), "residual_volatility": float(np.std(residual))}


def relative_strength(stock_closes: list[float], benchmark_closes: list[float], windows: tuple[int, ...] = WINDOWS) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    limit = min(len(stock_closes), len(benchmark_closes))
    stock, benchmark = stock_closes[-limit:], benchmark_closes[-limit:]
    for window in windows:
        sr, br = return_pct(stock, window), return_pct(benchmark, window)
        result[f"{window}d"] = sr - br if sr is not None and br is not None else None
    return result


def trend_structure(closes: list[float]) -> dict[str, Any]:
    if len(closes) < 60:
        return {"high_low_state": "数据不足", "trend_days": None, "interruptions_120d": None}
    sample = closes[-120:]
    rising_days = sum(right > left for left, right in zip(sample, sample[1:]))
    direction = 1 if sample[-1] >= sample[-20] else -1
    trend_days = 0
    for index in range(len(sample) - 1, 0, -1):
        if (sample[index] - sample[index - 1]) * direction >= 0:
            trend_days += 1
        else:
            break
    interruptions = sum((sample[i] - sample[i - 1]) * direction < 0 for i in range(1, len(sample)))
    first_half, second_half = sample[: len(sample) // 2], sample[len(sample) // 2 :]
    high_low = "高低点抬高" if max(second_half) >= max(first_half) and min(second_half) >= min(first_half) else "高低点未同步抬高"
    return {"high_low_state": high_low, "trend_days": trend_days, "interruptions_120d": interruptions, "rising_days_120d": rising_days}


def price_behavior(bars: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [float(row["close"]) for row in bars]
    latest = closes[-1] if closes else None
    positions: dict[str, float | None] = {}
    ranges: dict[str, Any] = {}
    for window in (20, 60, 120, 250):
        if len(closes) < window or latest is None:
            positions[str(window)] = None
            ranges[str(window)] = None
            continue
        sample = closes[-window:]
        low, high = min(sample), max(sample)
        positions[str(window)] = (latest - low) / (high - low) if high > low else 0.5
        ranges[str(window)] = {"low": low, "high": high, "return_pct": return_pct(closes, window)}
    trend = log_trend(closes, 60)
    trend_250 = log_trend(closes, 250)
    volume = [_number(row.get("volume")) for row in bars]
    volume_values = [item for item in volume if item is not None]
    volume_ratio = None
    if len(volume_values) >= 20 and volume_values[-20] != 0:
        recent = volume_values[-5:]
        volume_ratio = sum(recent) / len(recent) / (sum(volume_values[-20:]) / 20)
    latest_bar = bars[-1] if bars else {}
    close_location = None
    if _number(latest_bar.get("high")) and _number(latest_bar.get("low")):
        high, low = float(latest_bar["high"]), float(latest_bar["low"])
        close_location = (latest - low) / (high - low) if high > low else 0.5
    return {
        "latest_close": latest,
        "returns": {f"{window}d": return_pct(closes, window) for window in WINDOWS},
        "drawdowns": {f"{window}d": max_drawdown(closes, window) for window in (20, 60, 120, 250)},
        "price_position": positions,
        "ranges": ranges,
        "log_trend_60d": trend,
        "log_trend_250d": trend_250,
        "structure": trend_structure(closes),
        "volume_ratio_5_to_20": volume_ratio,
        "close_location": close_location,
        "latest_change_pct": _number(latest_bar.get("change_pct")),
        "latest_amount": _number(latest_bar.get("amount")),
        "latest_turnover_rate": _number(latest_bar.get("turnover_rate")),
    }


def classify_phase(price: dict[str, Any], relative: dict[str, Any], financial: dict[str, Any], event_count: int = 0) -> tuple[str, str]:
    returns = price.get("returns") or {}
    position_60 = (price.get("price_position") or {}).get("60")
    position_250 = (price.get("price_position") or {}).get("250")
    slope = ((price.get("log_trend_60d") or {}).get("slope_per_day"))
    rel20 = (relative.get("market_excess") or {}).get("20d")
    rel60 = (relative.get("market_excess") or {}).get("60d")
    if price.get("latest_close") is None or returns.get("20d") is None:
        return "insufficient", "有效日线不足，无法判断阶段"
    if event_count and returns.get("20d") is not None and rel20 is None:
        return "event_pending", "存在近期事件线索，但行业/市场验证数据不足"
    if slope is not None and slope > 0 and (rel20 is None or rel20 >= 0) and (rel60 is None or rel60 >= 0) and (position_60 is None or position_60 >= 0.55):
        return "trend_up", "价格趋势、相对强弱和位置大体同步"
    if returns.get("20d", 0) > 0 and (position_250 is None or position_250 < 0.65):
        return "repair", "短期修复已出现，但长期位置或相对强弱尚未完成确认"
    if position_60 is not None and 0.25 <= position_60 <= 0.75 and abs(returns.get("20d") or 0) < 0.12:
        return "range", "价格位于中期区间，尚未形成持续方向"
    return "weakening", "价格趋势或相对强弱转弱，优先观察风险边界"


def _latest_before(rows: list[dict[str, Any]], as_of: str, date_key: str = "ann_date") -> dict[str, Any] | None:
    valid = [row for row in rows if _date_text(row.get(date_key) or row.get("trade_date")) <= as_of]
    return sorted(valid, key=lambda row: _date_text(row.get(date_key) or row.get("trade_date")))[-1] if valid else None


def _same_period_prior(history: list[dict[str, Any]], period: str) -> dict[str, Any] | None:
    """Find the prior-year comparable report period without using future rows."""
    if not period or len(period) < 10:
        return None
    prior = f"{int(period[:4]) - 1}{period[4:]}"
    return next((row for row in history if _date_text(row.get("period")) == _date_text(prior)), None)


def calculate_financial_metrics(history: list[dict[str, Any]], latest: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Recalculate ratios from statement amounts; provider ratios are audit evidence only."""
    rows: list[dict[str, Any]] = []
    for raw in history:
        revenue = _number(raw.get("revenue"))
        cost = _number(raw.get("operating_cost"))
        profit = _number(raw.get("net_profit"))
        ocf = _number(raw.get("operating_cash_flow"))
        prior = _same_period_prior(history, _date_text(raw.get("period")))
        prior_revenue = _number(prior.get("revenue")) if prior else None
        row = dict(raw)
        row["revenue_growth"] = revenue / prior_revenue - 1 if revenue is not None and prior_revenue not in (None, 0) else None
        row["gross_margin_calculated"] = 1 - cost / revenue if revenue is not None and cost is not None and revenue else None
        row["net_margin_calculated"] = profit / revenue if revenue is not None and profit is not None and revenue else None
        row["ocf_to_revenue_calculated"] = ocf / revenue if revenue is not None and ocf is not None and revenue else None
        rows.append(row)
    latest_row = rows[-1] if rows else {}
    calculated = {key: latest_row.get(key) for key in ("revenue_growth", "gross_margin_calculated", "net_margin_calculated", "ocf_to_revenue_calculated")}
    calculated["roe_calculated"] = latest.get("roe_calculated")
    return rows, calculated


def _try(call: Callable[[], Any], gaps: list[str], label: str) -> Any:
    try:
        return call()
    except Exception as exc:
        gaps.append(f"{label}不可用：{type(exc).__name__}")
        return None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else None
    except (OSError, ValueError):
        return None


def _load_runtime_snapshot(name: str, as_of: str) -> dict[str, Any] | None:
    candidates = [RUNTIME_DIR / name / "latest.json", RUNTIME_DIR / "data_sources" / name / "latest.json"]
    for path in candidates:
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        updated = _date_text(payload.get("as_of") or payload.get("updated_at") or "")
        if updated and updated > as_of:
            continue
        return payload
    return None


def _analysis_cache_path(kind: str, key: str) -> Path:
    path = RUNTIME_DIR / "single_stock_analysis" / kind
    path.mkdir(parents=True, exist_ok=True)
    return path / f"{key.replace('.', '_')}.json"


def _load_analysis_cache(kind: str, key: str) -> list[dict[str, Any]]:
    payload = _read_json(_analysis_cache_path(kind, key))
    return payload if isinstance(payload, list) else []


def _merge_dated_rows(cached: Any, fresh: Any, as_of: str) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in [*(cached if isinstance(cached, list) else []), *(fresh if isinstance(fresh, list) else [])]:
        if not isinstance(row, dict):
            continue
        key = _date_text(row.get("trade_date") or row.get("date"))
        if key and key <= as_of:
            merged[key] = row
    return [merged[key] for key in sorted(merged)]


def _save_analysis_cache(kind: str, key: str, rows: list[dict[str, Any]]) -> None:
    try:
        _analysis_cache_path(kind, key).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _query_financial(router: Any, ts_code: str, as_of: str, gaps: list[str]) -> tuple[dict[str, Any], list[str]]:
    if router is None or not hasattr(router, "tushare"):
        gaps.append("财务接口不可用")
        return {}, []
    calls = {
        "income": ("income", ["ts_code", "ann_date", "end_date", "revenue", "oper_cost", "n_income_attr_p", "total_profit", "operate_profit"]),
        "balancesheet": ("balancesheet", ["ts_code", "ann_date", "end_date", "total_assets", "total_liab", "total_hldr_eqy_exc_min_int", "total_cur_liab", "accounts_receiv", "inventories", "goodwill", "contract_liab"]),
        "cashflow": ("cashflow", ["ts_code", "ann_date", "end_date", "n_cashflow_act"]),
        "fina_indicator": ("fina_indicator", ["ts_code", "ann_date", "end_date", "grossprofit_margin", "netprofit_margin", "roe", "debt_to_assets", "ocf_to_profit", "rd_exp"]),
    }
    latest: dict[str, Any] = {}
    history: dict[str, list[dict[str, Any]]] = {}
    sources: list[str] = []
    for label, (api_name, fields) in calls.items():
        rows = _try(lambda api_name=api_name, fields=fields: router.tushare.api(api_name, {"ts_code": ts_code, "start_date": "20200101", "end_date": as_of.replace("-", "")}, fields)[0], gaps, label)
        valid_rows = [row for row in (rows or []) if _date_text(row.get("ann_date") or row.get("trade_date")) <= as_of]
        history[label] = sorted(valid_rows, key=lambda row: _date_text(row.get("end_date") or row.get("ann_date")))[-12:]
        row = _latest_before(rows or [], as_of)
        if row:
            latest[label] = row
            sources.append(f"Tushare:{api_name}")
    income, balance, cashflow, indicator = (latest.get(key) or {} for key in ("income", "balancesheet", "cashflow", "fina_indicator"))
    revenue = _number(income.get("revenue"))
    profit = _number(income.get("n_income_attr_p"))
    ocf = _number(cashflow.get("n_cashflow_act"))
    cost = _number(income.get("oper_cost"))
    equity = _number(balance.get("total_hldr_eqy_exc_min_int"))
    current_liabilities = _number(balance.get("total_cur_liab"))
    reported_roe = _number(indicator.get("roe"))
    calculated_roe = profit / equity if profit is not None and equity not in (None, 0) else None
    raw_history = [
        {
            "period": _date_text(row.get("end_date")),
            "announcement_date": _date_text(row.get("ann_date")),
            "revenue": _number(row.get("revenue")),
            "operating_cost": _number(row.get("oper_cost")),
            "net_profit": _number(row.get("n_income_attr_p")),
            "operating_cash_flow": _number(next((item.get("n_cashflow_act") for item in history.get("cashflow", []) if item.get("end_date") == row.get("end_date")), None)),
            "reported_gross_margin": _number(next((item.get("grossprofit_margin") for item in history.get("fina_indicator", []) if item.get("end_date") == row.get("end_date")), None)),
            "reported_net_margin": _number(next((item.get("netprofit_margin") for item in history.get("fina_indicator", []) if item.get("end_date") == row.get("end_date")), None)),
            "reported_roe": _number(next((item.get("roe") for item in history.get("fina_indicator", []) if item.get("end_date") == row.get("end_date")), None)),
        }
        for row in history.get("income", [])
    ]
    calculated_history, calculated = calculate_financial_metrics(raw_history, {"roe_calculated": calculated_roe})
    financial = {
        "latest_period": _date_text(income.get("end_date")),
        "announcement_date": _date_text(income.get("ann_date")),
        "revenue": revenue,
        "net_profit": profit,
        "operating_cash_flow": ocf,
        "operating_cost": cost,
        "equity_at_period_end": equity,
        "current_liabilities": current_liabilities,
        "gross_margin": _number(indicator.get("grossprofit_margin")),
        "net_margin": _number(indicator.get("netprofit_margin")),
        "roe": reported_roe,
        "debt_to_assets": _number(indicator.get("debt_to_assets")),
        "ocf_to_profit": _number(indicator.get("ocf_to_profit")),
        "rd_expense": _number(indicator.get("rd_exp")),
        "accounts_receivable": _number(balance.get("accounts_receiv")),
        "inventory": _number(balance.get("inventories")),
        "contract_liabilities": _number(balance.get("contract_liab")),
        "goodwill": _number(balance.get("goodwill")),
        "source_rows": latest,
        "history": calculated_history,
        "calculated": calculated,
        "roe_calculation_method": "简化ROE=当期归母净利润/期末归母权益；平均权益字段缺失时不等同完整年度ROE",
    }
    return financial, sources


def _fetch_bundle(ts_code: str, as_of_arg: str, router: Any) -> tuple[dict[str, Any], str, list[str], list[str]]:
    gaps: list[str] = []
    sources: list[str] = []
    code_only = ts_code.split(".")[0]
    basic: dict[str, Any] = {}
    if router is not None and hasattr(router, "tushare"):
        stock_basic_result = _try(lambda: router.tushare.stock_basic(), gaps, "股票基本资料")
        rows = stock_basic_result[0] if isinstance(stock_basic_result, tuple) else stock_basic_result or []
        match = next((row for row in rows if str(row.get("code") or "") == code_only or str(row.get("ts_code") or "").upper() == ts_code), None)
        if match:
            basic = match
            sources.append("Tushare:stock_basic")
    requested_end = datetime.now().date().isoformat() if as_of_arg == "latest" else _date_text(as_of_arg)
    cached_daily = _load_analysis_cache("daily", ts_code)
    daily_result = _try(lambda: router.tushare.stock_daily(ts_code, "20200101", requested_end) if router is not None else [], gaps, "个股日线")
    fresh_daily = daily_result[0] if isinstance(daily_result, tuple) else daily_result or []
    daily = _sorted_bars(_merge_dated_rows(cached_daily, fresh_daily, requested_end))
    _save_analysis_cache("daily", ts_code, daily)
    if daily:
        sources.append("Tushare:daily")
    actual_as_of = daily[-1]["trade_date"] if daily else requested_end
    index_bars: dict[str, list[dict[str, Any]]] = {}
    for name, index_code in INDEX_CODES.items():
        cached_index = _load_analysis_cache("index", index_code)
        index_result = _try(lambda index_code=index_code: router.tushare.index_daily(index_code, "20200101", actual_as_of) if router is not None else [], gaps, name)
        fresh_index = index_result[0] if isinstance(index_result, tuple) else index_result or []
        rows = _merge_dated_rows(cached_index, fresh_index, actual_as_of)
        index_bars[name] = _sorted_bars(rows)
        _save_analysis_cache("index", index_code, index_bars[name])
        if rows:
            sources.append(f"Tushare:index_daily:{index_code}")
    financial, financial_sources = _query_financial(router, ts_code, actual_as_of, gaps)
    sources.extend(financial_sources)
    basic_cap_result = _try(lambda: router.tushare.stock_daily_basic(ts_code, "20200101", actual_as_of) if router is not None else [], gaps, "估值与换手")
    basic_cap = basic_cap_result[0] if isinstance(basic_cap_result, tuple) else basic_cap_result or []
    basic_cap = sorted([row for row in basic_cap if _date_text(row.get("trade_date")) <= actual_as_of], key=lambda row: _date_text(row.get("trade_date")))
    if basic_cap:
        sources.append("Tushare:daily_basic")
    events: list[dict[str, Any]] = []
    flow_context: dict[str, Any] = {}
    industry_bars: list[dict[str, Any]] = []
    if router is not None:
        result = _try(lambda: router.get("event_news", policy=DataSourcePolicy(ttl_seconds=300) if DataSourcePolicy else None), gaps, "公告与新闻")
        rows = result.data if result is not None and hasattr(result, "data") else []
        for row in rows if isinstance(rows, list) else []:
            text = json.dumps(row, ensure_ascii=False)
            if code_only in text and _date_text(row.get("publish_time") or row.get("date")) <= actual_as_of:
                events.append(row)
        if events:
            sources.append("事件情报：公告/财联社/东方财富")
        try:
            flow_rows, flow_source, _flow_cached, _flow_age, _flow_raw = router.eastmoney.capital_flow(limit=6000, ttl_seconds=60)
            stock_flow = next((row for row in flow_rows if str(row.get("code") or "") == code_only), None) if isinstance(flow_rows, list) else None
            if stock_flow:
                flow_context["stock"] = stock_flow
                flow_context["stock_source"] = flow_source
            else:
                gaps.append("个股资金流未找到目标代码")
        except Exception as exc:
            gaps.append(f"个股资金流不可用：{type(exc).__name__}")
        try:
            sector_result = router.get("sector_capital_flow", policy=DataSourcePolicy(ttl_seconds=60) if DataSourcePolicy else None)
            categories = sector_result.data if sector_result is not None and hasattr(sector_result, "data") else {}
            sector_rows = categories.get("industry", []) if isinstance(categories, dict) else []
            candidates = ["化工机械", "专用设备", "机械设备", "石油石化"]
            proxy = next((row for name in candidates for row in sector_rows if str(row.get("name") or "") == name), None)
            if proxy:
                flow_context["industry"] = proxy
                flow_context["industry_source"] = getattr(sector_result, "source", "东方财富行业板块资金流")
                flow_context["industry_proxy_note"] = f"股票基本资料行业为‘{basic.get('industry') or '未识别'}’，未取得同名指数序列；采用‘{proxy.get('name')}’作为最近可观测板块代理，仅用于当前日涨跌与资金流观察。"
                try:
                    industry_bars, industry_source = router.eastmoney_board_daily_history(proxy.get("code"), "20200101", actual_as_of)
                    if industry_bars:
                        flow_context["industry_history_source"] = industry_source
                        sources.append(industry_source)
                except Exception as exc:
                    gaps.append("行业代理历史基准不可用：东方财富板块历史接口连接中断或未返回有效序列")
            else:
                gaps.append("行业板块资金流未找到可解释代理")
        except Exception as exc:
            gaps.append(f"行业板块资金流不可用：{type(exc).__name__}")
    return {"basic": basic, "daily": daily, "indexes": index_bars, "industry_bars": industry_bars, "financial": financial, "daily_basic": basic_cap, "events": events, "flow_context": flow_context}, actual_as_of, sources, gaps


def _market_context(indexes: dict[str, list[dict[str, Any]]], as_of: str, sources: list[str], gaps: list[str]) -> tuple[dict[str, Any], list[float]]:
    items: dict[str, Any] = {}
    benchmark: list[float] = []
    for name, rows in indexes.items():
        closes = [float(row["close"]) for row in rows if _number(row.get("close")) is not None]
        if closes:
            items[name] = {"latest": closes[-1], "returns": {f"{window}d": return_pct(closes, window) for window in (5, 20, 60, 120)}, "trade_date": rows[-1]["trade_date"]}
            if name == "中证500":
                benchmark = closes
        else:
            items[name] = None
    snapshot = _load_runtime_snapshot("market_risk_opportunity", as_of)
    breadth = _load_runtime_snapshot("market_breadth", as_of)
    effects = (snapshot or {}).get("market_effects") if snapshot else None
    context = {
        "as_of": as_of,
        "indices": items,
        "breadth": breadth.get("data") if isinstance(breadth, dict) else None,
        "risk_index": (snapshot or {}).get("risk_score"),
        "opportunity_index": (snapshot or {}).get("opportunity_score"),
        "market_stage": (snapshot or {}).get("market_stage"),
        "profit_index": (effects or {}).get("profit_index") if isinstance(effects, dict) else None,
        "loss_index": (effects or {}).get("loss_index") if isinstance(effects, dict) else None,
        "influence_on_stock": "大盘与宽度数据不足，个股动作上限待核实",
    }
    if context["risk_index"] is not None and context["opportunity_index"] is not None:
        context["influence_on_stock"] = "市场环境仅用于约束追涨和仓位，个股信号仍需行业与价格确认"
    if not any(items.values()):
        gaps.append("主要指数行情不足")
    return context, benchmark


def _fmt_pct(value: float | None) -> str:
    return "数据不足" if value is None else f"{value * 100:.2f}%"


def _make_actions(phase: str, price: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    close = price.get("latest_close")
    position = (price.get("price_position") or {}).get("60")
    level = f"当前收盘 {close:.2f}" if isinstance(close, (int, float)) else "当前价格数据不足"
    support = (price.get("ranges") or {}).get("20") or {}
    low, high = support.get("low"), support.get("high")
    boundary = f"20日区间 {low:.2f}-{high:.2f}" if isinstance(low, (int, float)) and isinstance(high, (int, float)) else "20日结构数据不足"
    if phase == "trend_up":
        holder = "持有者：持仓观察；以回踩不破和行业相对强度维持为确认，失效时降低风险。"
        non_holder = "非持有者：等待突破后的回踩确认，避免因单日上涨追入。"
    elif phase == "repair":
        holder = "持有者：减仓观察；修复未等同趋势反转，跌回区间下沿或相对弱势扩大时降低风险。"
        non_holder = "非持有者：等待突破确认或缩量回踩，未确认前只优先跟踪。"
    elif phase == "range":
        holder = "持有者：持仓观察；严格使用区间边界，放量破位时模型重置。"
        non_holder = "非持有者：等待区间方向选择，不在区间中部追价。"
    elif phase == "event_pending":
        holder = "持有者：等待修复；先核对事件原文和价格承接，不能用传闻替代确认。"
        non_holder = "非持有者：暂不参与，等待事件证实与行业扩散。"
    elif phase == "insufficient":
        holder = "持有者：降低风险；关键行情或财务数据不足，暂不扩大暴露。"
        non_holder = "非持有者：暂不参与，先补齐正式数据。"
    else:
        holder = "持有者：降低风险；收盘结构和相对强度未修复前，不扩大暴露。"
        non_holder = "非持有者：暂不参与，等待重新站回关键结构并获得行业确认。"
    action = {"对象": "当前持仓", "周期": "短线/波段", "触发": level, "确认": boundary, "失效": "放量跌破近期区间低点或行业相对强度转负", "最大风险": "市场与行业同步走弱", "观察期限": "5-20个交易日", "结论": holder}
    action2 = {"对象": "当前空仓", "周期": "短线/波段", "触发": "突破确认或缩量回踩", "确认": "价格、成交和行业扩散同步", "失效": "突破失败或放量破位", "最大风险": "追高后快速回撤", "观察期限": "5-20个交易日", "结论": non_holder}
    return [action], [action2]


def _period_stages(price: dict[str, Any], relative: dict[str, Any]) -> dict[str, dict[str, Any]]:
    returns = price.get("returns") or {}
    positions = price.get("price_position") or {}
    long_slope = (price.get("log_trend_250d") or {}).get("slope_per_day")
    short_return, mid_return = returns.get("5d"), returns.get("20d")
    long_return = returns.get("250d")
    stages = {
        "short": {"label": "数据不足", "basis": "至少需要5个交易日有效收盘价。", "return": short_return},
        "mid": {"label": "数据不足", "basis": "至少需要20个交易日有效收盘价。", "return": mid_return},
        "long": {"label": "数据不足", "basis": "至少需要250个交易日有效收盘价。", "return": long_return},
    }
    if short_return is not None:
        stages["short"] = {"label": "短线上涨" if short_return > 0.03 else "短线反弹" if short_return > 0 else "短线走弱", "basis": f"近5个交易日收盘收益为 {_fmt_pct(short_return)}。", "return": short_return}
    if mid_return is not None:
        mid_label = "中期修复" if mid_return > 0 and ((positions.get("120") or 0) < 0.65 or (returns.get("60d") or 0) < 0) else "中期上涨" if mid_return > 0 else "中期震荡" if abs(mid_return) < 0.08 else "中期走弱"
        stages["mid"] = {"label": mid_label, "basis": f"近20个交易日收盘收益为 {_fmt_pct(mid_return)}；120日位置为 {_fmt_pct(positions.get('120')) if positions.get('120') is not None else '数据不足'}。", "return": mid_return}
    if long_return is not None:
        long_label = "长期下降趋势" if long_return < 0 or (long_slope is not None and long_slope < 0) else "长期上行"
        stages["long"] = {"label": long_label, "basis": f"近250个交易日收盘收益为 {_fmt_pct(long_return)}；250日对数趋势斜率为 {_fmt_pct(long_slope) if long_slope is not None else '数据不足'}/日。", "return": long_return}
    return stages


def _relative_series(stock_bars: list[dict[str, Any]], market_bars: list[dict[str, Any]], industry_bars: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    def closes(rows: list[dict[str, Any]]) -> dict[str, float]:
        return {_date_text(row.get("trade_date") or row.get("date")): float(row["close"]) for row in rows if _number(row.get("close")) is not None}
    stock, market, industry = closes(stock_bars), closes(market_bars), closes(industry_bars or [])
    dates = sorted(set(stock) & set(market))
    if not dates:
        return []
    first_stock, first_market = stock[dates[0]], market[dates[0]]
    first_industry = industry.get(dates[0])
    output = []
    for day in dates[-160:]:
        item = {"date": day, "stock_vs_market": stock[day] / first_stock / (market[day] / first_market) - 1}
        item["stock_vs_industry"] = stock[day] / first_stock / (industry[day] / first_industry) - 1 if first_industry and day in industry else None
        output.append(item)
    return output


def _validate_data(financial: dict[str, Any], price: dict[str, Any], relative: dict[str, Any], as_of: str) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    latest = financial.get("history", [])[-1] if financial.get("history") else {}
    for label, calculated_key, reported_key, scale, unit_note in (
        ("毛利率", "gross_margin_calculated", "reported_gross_margin", 100, "Tushare返回为百分点，重算值为比例，披露值除以100后比较"),
        ("净利率", "net_margin_calculated", "reported_net_margin", None, "供应商原始值保留，但单位和口径无法由当前返回字段确认；不可转换为可比百分比"),
        ("ROE", "roe_calculated", "reported_roe", 100, "Tushare返回为百分点，重算值为比例，披露值除以100后比较"),
    ):
        calculated = _number(latest.get(calculated_key))
        reported = _number(latest.get(reported_key))
        # Net margin's provider unit is unresolved. Do not manufacture a
        # comparable value from a raw field whose sign already conflicts.
        reported_fraction = reported / scale if reported is not None and scale else None
        mismatch = calculated is not None and reported_fraction is not None and abs(calculated - reported_fraction) > 0.0005
        status = "矛盾" if mismatch or (label == "净利率" and calculated is not None and reported is not None) else "可核对" if calculated is not None and reported_fraction is not None else "数据不足"
        checks.append({"指标": label, "公式": "报表金额重算；净利率=归母净利润/营业收入，毛利率=(营业收入-营业成本)/营业收入，ROE=归母净利润/期末归母权益", "重算值": calculated, "供应商披露值": reported_fraction, "供应商可比值": reported_fraction, "供应商原始值": f"{reported:.4f}" if reported is not None else None, "单位状态": "未知/不可用" if label == "净利率" and reported is not None else "已确认", "单位说明": unit_note, "状态": status})
        if calculated is not None and reported_fraction is not None and abs(calculated - reported_fraction) > 0.0005:
            conflicts.append({"指标": label, "重算值": calculated, "供应商披露值": reported_fraction, "供应商原始值": f"{reported:.4f}" if reported is not None else None, "矛盾": "供应商披露指标与财务报表金额重算值差异超过0.05个百分点或方向不一致", "口径说明": unit_note, "处理": "暂停整体结论，保留两套数值等待口径复核"})
        elif label == "净利率" and calculated is not None and reported is not None:
            conflicts.append({"指标": label, "重算值": calculated, "供应商披露值": None, "供应商原始值": f"{reported:.4f}", "矛盾": "供应商净利率单位/口径无法确认，且不能与报表金额重算值建立可比关系", "口径说明": unit_note, "处理": "单位确认前不参与比较、估值或固定投资门槛；暂停整体结论"})
    required = {
        "日线": len(price.get("returns") or {}) >= 3 and price.get("latest_close") is not None,
        "营收": financial.get("revenue") is not None,
        "净利润": financial.get("net_profit") is not None,
        "经营现金流": financial.get("operating_cash_flow") is not None,
        "行业相对强弱": any(value is not None for value in (relative.get("industry_excess") or {}).values()),
    }
    return {"as_of": as_of, "checks": checks, "conflicts": conflicts, "has_conflict": bool(conflicts), "required_fields": required, "validation_status": "未发现矛盾" if not conflicts else "发现矛盾，结论暂停", "method": "逐项将同一报告期的报表金额重算值与供应商指标统一到比例口径比较；缺失不补零，差异超过0.05个百分点或方向不一致即标记矛盾"}


def _company_context(ts_code: str, as_of: str) -> dict[str, Any]:
    item = COMPANY_EVIDENCE.get(ts_code)
    if not item or _date_text(item.get("published_date")) > as_of:
        return {"main_business": "公司主营资料不足", "products": [], "regions": [], "customer_structure": "数据不足", "orders": "数据不足", "competitive_position": "数据不足", "evidence": []}
    context = {**item}
    products = [dict(row) for row in item.get("products", [])]
    main_business_total = sum(_number(row.get("revenue")) or 0 for row in products)
    if main_business_total > 0:
        for row in products:
            revenue = _number(row.get("revenue"))
            row["revenue_share"] = revenue / main_business_total if revenue is not None else None
    context["products"] = products
    context["product_denominator"] = f"主营业务分产品收入合计 {main_business_total:,.2f} 元；收入占比=各产品收入/该主营业务分产品合计，不是占合并营业收入。" if main_business_total > 0 else "数据不足"
    context["evidence"] = [{"source": item["source"], "published_date": item["published_date"], "data_as_of": item["data_as_of"], "url": item["url"], "level": item["company_evidence_level"]}, {"source": "石化机械2025年年度报告摘要", "published_date": "2026-04-24", "data_as_of": "2025-12-31", "url": "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12173755&stockid=000852", "level": "A（公司定期报告）"}]
    return context


def _flow_context(bundle: dict[str, Any], as_of: str) -> dict[str, Any]:
    context = dict(bundle.get("flow_context") or {})
    for key in ("stock", "industry"):
        row = context.get(key)
        if isinstance(row, dict):
            # 东方财富资金流接口返回涨跌幅/资金流占比的单位是百分点；
            # 报告内部统一使用比例，交给渲染器只格式化一次。
            for field, value in list(row.items()):
                if field == "change_pct" or field.endswith("_pct"):
                    number = _number(value)
                    if number is not None:
                        row[field] = number / 100
            row["data_as_of"] = _date_text(row.get("source_updated_at")) or as_of
            row["published_date"] = row["data_as_of"]
            row["level"] = "B（东方财富公开资金流，非公司公告）"
            row["unit_note"] = "东方财富原始涨跌幅/资金流占比为百分点；报告已换算为比例后展示"
    context["industry_history"] = _sorted_bars(bundle.get("industry_bars") or [])
    context["industry_history_available"] = bool(context["industry_history"])
    return context


def build_report(bundle: dict[str, Any], as_of: str, ts_code: str, sources: list[str], gaps: list[str]) -> dict[str, Any]:
    bars = _sorted_bars([row for row in (bundle.get("daily") or []) if _date_text(row.get("trade_date") or row.get("date")) <= as_of])
    basic = bundle.get("basic") or {}
    indexes = {
        name: _sorted_bars([row for row in (rows or []) if _date_text(row.get("trade_date") or row.get("date")) <= as_of])
        for name, rows in (bundle.get("indexes") or {}).items()
    }
    price = price_behavior(bars)
    market, benchmark = _market_context(indexes, as_of, sources, gaps)
    relative = {"market_excess": relative_strength([row["close"] for row in bars], benchmark) if benchmark else {f"{window}d": None for window in WINDOWS}, "industry_excess": {f"{window}d": None for window in WINDOWS}, "industry_name": basic.get("industry") or "未识别"}
    financial = dict(bundle.get("financial") or {})
    if isinstance(financial.get("history"), list):
        financial["history"] = [row for row in financial["history"] if _date_text(row.get("announcement_date") or row.get("period")) <= as_of]
    if isinstance(financial.get("source_rows"), dict):
        financial["source_rows"] = {
            name: row for name, row in financial["source_rows"].items()
            if _date_text(row.get("ann_date") or row.get("end_date")) <= as_of
        }
    latest_basic = (bundle.get("daily_basic") or [])[-1] if bundle.get("daily_basic") else {}
    valuation = {
        "trade_date": _date_text(latest_basic.get("trade_date")),
        "pe_ttm": _number(latest_basic.get("pe_ttm")),
        "pb": _number(latest_basic.get("pb")),
        "turnover_rate": _number(latest_basic.get("turnover_rate")),
        "float_market_cap": _number(latest_basic.get("float_market_cap")),
        "applicability": "PE仅在盈利为正且利润基数稳定时参考；亏损时不作估值结论",
        "conclusion": "数据不足，不输出孤立估值结论",
    }
    if valuation["pe_ttm"] is not None or valuation["pb"] is not None:
        valuation["conclusion"] = "估值仅作横向和历史分位的输入，需与盈利质量及行业口径联读"
    events = [row for row in (bundle.get("events") or []) if _date_text(row.get("publish_time") or row.get("date")) <= as_of]
    phase, phase_reason = classify_phase(price, relative, financial, len(events))
    holders, non_holders = _make_actions(phase, price)
    phase_labels = {"trend_up": "趋势上行", "repair": "趋势修复", "range": "区间震荡", "weakening": "趋势走弱", "event_pending": "事件驱动待验证", "insufficient": "数据不足"}
    gap_unique = list(dict.fromkeys(gaps + ([] if relative["industry_name"] != "未识别" else ["所属行业或行业基准缺失，无法计算行业相对收益"])) )
    coverage = {
        "market": round(sum(value is not None for value in market.get("indices", {}).values()) / max(1, len(INDEX_CODES)), 2),
        "price": round(min(len(bars) / 250, 1.0), 2),
        "financial": round(sum(value is not None for key, value in financial.items() if key != "source_rows") / max(1, len([key for key in financial if key != "source_rows"])), 2),
        "sector": 0.0 if relative["industry_name"] == "未识别" else 0.35,
    }
    overall = round(min(coverage.values()), 2)
    data_status = "正式收盘" if bars and bars[-1]["trade_date"] == as_of else "数据不足"
    summary = f"当前阶段：{phase_labels[phase]}。{phase_reason}"
    if phase in {"repair", "trend_up"} and financial.get("net_profit") is not None and financial.get("net_profit") < 0:
        summary += " 价格结构偏强，但盈利为负，仍需基本面兑现。"
    if not bars:
        summary = "缺少有效日线，当前不形成方向判断。"
    scenario_base = f"围绕当前价格与近20日结构运行；{phase_reason}。"
    scenarios = [
        {"情景": "强势情景", "触发": "收盘突破近20日高点并保持行业相对强度", "确认": "突破后回踩不破、成交有效而非单日脉冲", "目标观察区": "突破后的新平台", "失效": "突破失败并跌回区间", "动作": "优先跟踪，等待确认"},
        {"情景": "基准情景", "触发": "维持当前结构", "确认": scenario_base, "目标观察区": "近20日区间", "失效": "放量跌破区间下沿", "动作": "持仓观察或等待回踩"},
        {"情景": "弱势情景", "触发": "放量跌破近20日低点或行业转弱", "确认": "反抽不能收回破位位且相对收益继续恶化", "目标观察区": "下一历史支撑结构", "失效": "快速收回破位位并获行业确认", "动作": "降低风险，模型重置"},
    ]
    chart_limit = min(len(bars), 160)
    chart_bars = bars[-chart_limit:]
    report = {
        "schema_version": "2.0.0",
        "meta": {"as_of": as_of, "data_status": data_status, "analysis_mode": "多因子决策驾驶舱", "horizons": "短线1-10日 / 波段2-8周 / 趋势1-6个月", "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "sources": list(dict.fromkeys(sources))},
        "instrument": {"ts_code": ts_code, "name": basic.get("name") or "未知名称", "exchange": basic.get("exchange") or ts_code.split(".")[-1], "industry": basic.get("industry") or "未识别", "status": "正常交易" if basic.get("is_active", True) else "非正常交易"},
        "market_context": market,
        "sector_context": {"industry_name": relative["industry_name"], "role": "主线/分支角色数据不足", "relative_strength": relative, "diffusion": None, "capital_change": None, "sustainability": None},
        "business": {"main_business": basic.get("act_name") or "公司主营资料不足", "industry": basic.get("industry") or "未识别", "catalysts": "公告与可靠报道见事件清单；未验证传闻不升级为催化", "competitive_position": "数据不足"},
        "financial": financial,
        "valuation": valuation,
        "price_behavior": price,
        "capital_liquidity": {"volume_amount": {"latest_amount": price.get("latest_amount"), "volume_ratio_5_to_20": price.get("volume_ratio_5_to_20"), "turnover_rate": price.get("latest_turnover_rate")}, "price_volume_relation": "数据不足" if price.get("volume_ratio_5_to_20") is None else ("放量推进" if (price.get("latest_change_pct") or 0) > 0 else "放量承压"), "stock_capital_flow": None, "industry_capital_flow": None, "divergence": "资金流字段不足，未作方向解释"},
        "events": [{"title": row.get("title") or row.get("summary") or "事件线索", "publish_time": row.get("publish_time") or row.get("date"), "source": row.get("source") or "待核实", "evidence_level": "A" if row.get("type") in {"公司公告", "业绩财报"} else "B/C", "verification": "核对原文和价格反应"} for row in events[:20]],
        "risk": [{"type": "市场风险", "evidence": market.get("market_stage") or "市场阶段数据不足", "impact_horizon": "短线至波段", "invalidation": "市场宽度和主要指数重新改善"}, {"type": "行业风险", "evidence": "行业相对收益/扩散数据不足", "impact_horizon": "短线至波段", "invalidation": "行业成交、上涨比例和相对强度同步改善"}, {"type": "公司经营与财务风险", "evidence": "收入、利润、经营现金流和资产负债字段按公告日检查", "impact_horizon": "波段至趋势", "invalidation": "后续公告显示盈利与现金流同步改善"}],
        "decision": {"phase": phase, "phase_label": phase_labels[phase], "reason": phase_reason, "primary_action": holders[0]["结论"], "confidence": "低" if overall < 0.7 else "中"},
        "scenarios": scenarios,
        "holder_action": holders,
        "non_holder_action": non_holders,
        "data_quality": {"state": "完整" if overall >= 0.8 and not gap_unique else "部分可用" if bars else "不可用", "coverage": coverage, "overall_coverage": overall, "no_future_function": True, "financial_cutoff": as_of, "notes": "价格和财务均按报告时点截断；未使用 MACD 作为必需输入"},
        "data_gaps": gap_unique,
        "sources": list(dict.fromkeys(sources)),
        "charts": {"price_volume": [{"date": row["trade_date"], "open": row.get("open"), "high": row.get("high"), "low": row.get("low"), "close": row["close"], "volume": row.get("volume")} for row in chart_bars], "relative_strength": [{"window": key, "market_excess": value} for key, value in (relative.get("market_excess") or {}).items()], "financial_trend": financial.get("history") or []},
    }
    return report


def build_report(bundle: dict[str, Any], as_of: str, ts_code: str, sources: list[str], gaps: list[str]) -> dict[str, Any]:
    """Build the evidence-first V2.1 report.

    The old single-phase builder remains above for compatibility with archived
    imports, but this definition is the formal entry point used below.
    """
    bars = _sorted_bars([row for row in (bundle.get("daily") or []) if _date_text(row.get("trade_date") or row.get("date")) <= as_of])
    basic = bundle.get("basic") or {}
    indexes = {name: _sorted_bars([row for row in (rows or []) if _date_text(row.get("trade_date") or row.get("date")) <= as_of]) for name, rows in (bundle.get("indexes") or {}).items()}
    price = price_behavior(bars)
    market, benchmark = _market_context(indexes, as_of, sources, gaps)
    flow = _flow_context(bundle, as_of)
    industry_bars = flow.get("industry_history") or []
    industry_name = basic.get("industry") or "未识别"
    relative = {
        "market_excess": relative_strength([row["close"] for row in bars], benchmark) if benchmark else {f"{window}d": None for window in WINDOWS},
        "industry_excess": {f"{window}d": None for window in WINDOWS},
        "industry_proxy_excess": relative_strength([row["close"] for row in bars], [row["close"] for row in industry_bars]) if industry_bars else {f"{window}d": None for window in WINDOWS},
        "industry_name": industry_name,
        "industry_benchmark_available": False,
        "industry_proxy_available": bool(industry_bars),
    }
    financial = dict(bundle.get("financial") or {})
    financial["history"] = [row for row in (financial.get("history") or []) if _date_text(row.get("announcement_date") or row.get("period")) <= as_of]
    financial["history"], calculated = calculate_financial_metrics(financial["history"], financial)
    financial["calculated"] = calculated
    financial["source"] = "Tushare:income、balancesheet、cashflow、fina_indicator"
    if financial.get("net_profit") is not None and financial.get("equity_at_period_end") not in (None, 0):
        financial["calculated"]["roe_calculated"] = financial["net_profit"] / financial["equity_at_period_end"]
        if financial["history"]:
            financial["history"][-1]["roe_calculated"] = financial["calculated"]["roe_calculated"]
    latest_history = financial["history"][-1] if financial.get("history") else {}
    financial["display"] = {
        "最新报告期": financial.get("latest_period"),
        "公告日期": financial.get("announcement_date"),
        "营业收入": financial.get("revenue"),
        "归母净利润": financial.get("net_profit"),
        "经营现金流": financial.get("operating_cash_flow"),
        "重算营收增速": calculated.get("revenue_growth"),
        "重算毛利率": calculated.get("gross_margin_calculated"),
        "重算净利率": calculated.get("net_margin_calculated"),
        "重算ROE": calculated.get("roe_calculated"),
        "重算经营现金流/营收": calculated.get("ocf_to_revenue_calculated"),
        "供应商毛利率": f"{financial.get('gross_margin'):.4f}%（原始字段按百分点解释）" if isinstance(financial.get("gross_margin"), (int, float)) else None,
        "供应商净利率": f"{financial.get('net_margin'):.4f}（原始值；单位未知/不可用，不参与比较或估值）" if isinstance(financial.get("net_margin"), (int, float)) else None,
        "供应商ROE": f"{financial.get('roe'):.4f}%（原始字段按百分点解释）" if isinstance(financial.get("roe"), (int, float)) else None,
        "重算说明": "重算使用同一报告期报表金额；供应商净利率仅保留原始值，单位未知/不可用，不参与比较、估值或固定投资门槛。",
    }
    company = _company_context(ts_code, as_of)
    validation = _validate_data(financial, price, relative, as_of)
    period_stages = _period_stages(price, relative)
    relative_series = _relative_series(bars, indexes.get("中证500", []), industry_bars)
    latest_basic = (bundle.get("daily_basic") or [])[-1] if bundle.get("daily_basic") else {}
    latest_profit = _number(financial.get("net_profit"))
    latest_ocf = _number(financial.get("operating_cash_flow"))
    latest_net_margin = _number((financial.get("calculated") or {}).get("net_margin_calculated"))
    profit_not_usable = latest_profit is None or latest_profit <= 0 or (latest_net_margin is not None and abs(latest_net_margin) < 0.005)
    valuation = {
        "市盈率TTM": "N/M" if profit_not_usable else _number(latest_basic.get("pe_ttm")),
        "市净率": _number(latest_basic.get("pb")),
        "市销率": _number(latest_basic.get("ps")),
        "企业价值倍数": _number(latest_basic.get("ev_ebitda")),
        "经营现金流/净利润": "N/M" if profit_not_usable else (latest_ocf / latest_profit if latest_ocf is not None else None),
        "估值口径": "净利润为负或接近零，市盈率和经营现金流/净利润倍数均标记为 N/M；市净率仅作资产口径辅助证据。",
        "数据时点": _date_text(latest_basic.get("trade_date")) or as_of,
        "来源": "Tushare:daily_basic",
    }
    flow_source_records = []
    for key, label in (("stock", "个股资金流"), ("industry", "行业板块资金流")):
        row = flow.get(key)
        if isinstance(row, dict):
            flow_source_records.append({"source": flow.get(f"{key}_source") or "东方财富", "published_date": row.get("published_date"), "data_as_of": row.get("data_as_of"), "level": row.get("level"), "field": label})
    capital_context = {
        "volume_amount": {"latest_amount": price.get("latest_amount"), "volume_ratio_5_to_20": price.get("volume_ratio_5_to_20"), "turnover_rate": price.get("latest_turnover_rate")},
        "price_volume_relation": "数据不足" if price.get("volume_ratio_5_to_20") is None else ("放量推进" if (price.get("latest_change_pct") or 0) > 0 else "放量承压"),
        "stock_capital_flow": flow.get("stock"),
        "industry_capital_flow": flow.get("industry"),
        "industry_proxy_note": flow.get("industry_proxy_note") or "数据不足",
        "divergence": "资金流可用，但行业精确映射与历史序列仍需复核" if flow.get("industry") else "可靠资金流字段不足，未作方向解释",
        "source_records": flow_source_records,
    }
    investment_policy = {
        "scope": "双轨：中短线波段/趋势跟踪为主，固定投资仅作条件化观察；精确行业相对强弱基准补齐且覆盖率达到70%以上前，不得启动或加投。",
        "target_horizon": "交易：1-10个交易日、2-8周、1-6个月；固定投资复核：6-12个月",
        "frequency": "固定投资每月仅一次，在正式财务/订单数据更新后复核；不因盘中波动临时加投。",
        "plan_amount_formula": "计划总资金由用户预先设定为T；单次金额=min(T×5%，可用现金×5%)；未通过门槛时计划投入=0。",
        "initial_position": "启动前仓位0%；即使门槛通过，首期不超过T×5%，累计不超过T×20%；连续两次正式复核通过后才可提升上限。",
        "execution_window": "每月第一个A股交易日收盘后复核，在下一交易日开盘后至收盘前分批执行；不在盘中临时触发。",
        "single_contribution_cap": "单次投入不超过计划总资金5%；数据门槛未通过时累计仓位上限20%。",
        "valuation_range": "历史估值分位数据缺失，当前不设数值估值阈值；PE与经营现金流/净利润为N/M，PB仅记录当前观测值，不作为启动或加投依据。",
        "add_conditions": "精确行业相对强弱基准已补齐且覆盖率达到70%以上；数据校验无矛盾；最近两期归母净利润与经营现金流均为正；订单/履约义务未恶化。此前不得启动或加投。",
        "pause_conditions": "收盘价较固定投资平均成本回撤达到12%；或连续两期利润与经营现金流同时恶化；或行业/订单数据失真。",
        "exit_conditions": "固定投资风险复核线为平均成本回撤15%；或主营竞争地位、重大合同履约、监管/退市风险出现结构性破坏。执行前需重新核对公告，不构成自动卖出指令。",
        "max_drawdown_tolerance": "15%硬风险上限；12%触发暂停新增投入。默认值需结合个人资金承受能力校准。",
        "holder_branch": "已持有者：达到12%回撤暂停新增并复核；达到15%触发风险退出复核；不因单一油价新闻加仓。",
        "non_holder_branch": "未持有者：精确行业基准、净利率口径、最近两期利润/现金流和订单链路均通过后才可启动；否则仓位0%。",
        "pause_action": "达到12%后暂停全部新增，记录回撤并在下一次正式财务/订单数据发布后复核。",
        "exit_action": "达到15%后停止新增并执行退出复核；若同时出现基本面或订单结构性破坏，按个人账户纪律减仓或退出。",
        "current_status": "当前精确行业基准未补齐且财务校验有矛盾，计划金额=0，仓位=0%。",
    }
    events = [row for row in (bundle.get("events") or []) if _date_text(row.get("publish_time") or row.get("date")) <= as_of]
    event_rows = [{"title": row.get("title") or row.get("summary") or "事件线索", "publish_time": row.get("publish_time") or row.get("date"), "source": row.get("source") or "待核实", "evidence_level": "A" if row.get("type") in {"公司公告", "业绩财报"} else "B/C", "verification": "核对原文和价格反应"} for row in events[:20]]
    gaps_unique = list(dict.fromkeys(gaps))
    if not industry_bars:
        gaps_unique.append("所属行业缺少可审计历史基准序列，无法计算精确行业相对收益、扩散与持续性；仅保留最近可观测板块代理")
    if not company.get("products"):
        gaps_unique.append("主营产品收入占比和产品毛利率缺失")
    if financial.get("operating_cash_flow") is None:
        gaps_unique.append("经营现金流缺失")
    if validation["has_conflict"]:
        gaps_unique.append("供应商财务比率与报表金额重算值存在矛盾，等待口径复核")
    coverage = {
        "市场环境": round(sum(value is not None for value in market.get("indices", {}).values()) / max(1, len(INDEX_CODES)), 2),
        "价格行为": round(min(len(bars) / 250, 1.0), 2),
        "财务质量": round(sum(value is not None for value in (financial.get("revenue"), financial.get("net_profit"), financial.get("operating_cash_flow"), calculated.get("revenue_growth"), calculated.get("gross_margin_calculated"), calculated.get("net_margin_calculated"), calculated.get("roe_calculated"), calculated.get("ocf_to_revenue_calculated"))) / 8, 2),
        "行业相对强弱": 1.0 if industry_bars else 0.0,
        "行业资金流": 1.0 if isinstance(flow.get("industry"), dict) else 0.0,
        "个股资金流": 1.0 if isinstance(flow.get("stock"), dict) else 0.0,
        "主营与订单": 1.0 if company.get("products") and company.get("orders") else 0.0,
    }
    overall = round(sum(coverage.values()) / max(1, len(coverage)), 2)
    critical_missing = sum(not validation["required_fields"].get(key, False) for key in ("营收", "净利润", "经营现金流", "行业相对强弱"))
    observer_only = overall < 0.70 or validation["has_conflict"] or critical_missing >= 2
    short_label, mid_label, long_label = period_stages["short"]["label"], period_stages["mid"]["label"], period_stages["long"]["label"]
    latest_close = price.get("latest_close")
    ranges = price.get("ranges") or {}
    low20, high20 = (ranges.get("20") or {}).get("low"), (ranges.get("20") or {}).get("high")
    trigger = high20 * 1.005 if isinstance(high20, (int, float)) else None
    failure = low20 if isinstance(low20, (int, float)) else None
    trigger_text = f"收盘价达到或超过 {trigger:.2f} 元" if trigger is not None else "数据不足，无法给出触发价"
    failure_text = f"收盘跌破 {failure:.2f} 元" if failure is not None else "20日区间下沿数据不足"
    action_gate = "数据不足或校验未通过，仅观察，不输出买入、加仓或持仓结论" if observer_only else "按确认条件执行小仓位验证"
    scenarios = [
        {"情景": "强势情景", "触发": trigger_text, "确认": "连续2个交易日收盘站稳触发价，成交额不低于近20日均值，且行业相对收益序列恢复可核验", "目标观察区": "前高上方形成的新平台，不预设无证据目标价", "失效": failure_text + "或突破后2个交易日内收盘跌回区间", "动作": action_gate, "观察周期": "5-10个交易日", "最大风险": "假突破与高位放量回落"},
        {"情景": "基准情景", "触发": "价格维持20日区间", "确认": "短线涨幅逐步消化，成交额回落而价格不破区间中下部，财务与订单数据没有继续恶化", "目标观察区": f"20日区间 {low20:.2f}-{high20:.2f} 元" if isinstance(low20, (int, float)) and isinstance(high20, (int, float)) else "区间数据不足", "失效": failure_text, "动作": "观察，等待行业相对强弱和现金流同时改善", "观察周期": "2-8周", "最大风险": "基本面弱于价格表现导致修复失败"},
        {"情景": "弱势情景", "触发": failure_text + "或新增订单/履约义务明显低于预期", "确认": "反抽不能收回破位位，且行业和市场同步转弱", "目标观察区": "下一历史支撑结构，需新数据确认", "失效": "重新收回破位位并连续2日确认", "动作": "降低风险，模型重置", "观察周期": "5-20个交易日", "最大风险": "下跌趋势延续与流动性恶化"},
    ]
    if observer_only:
        holder_action = [{"对象": "持有者", "周期": "短线/波段", "触发": failure_text, "确认": "破位后不能在2个交易日内收回，或财务矛盾未解决", "失效": "重新收回破位位且校验通过", "最大风险": "数据缺口和盈利/现金流恶化", "观察期限": "5-20个交易日", "结论": "降低风险；在数据校验完成前不扩大暴露。"}]
        non_holder_action = [{"对象": "非持有者", "周期": "短线/波段", "触发": trigger_text, "确认": "连续2日站稳、量价有效、行业相对强弱可审计且核心财务矛盾消除", "失效": "突破失败或行业确认缺失", "最大风险": "追高后快速回撤", "观察期限": "5-10个交易日", "结论": "暂不参与，等待数据质量达标和结构确认。"}]
    else:
        holder_action, non_holder_action = _make_actions("repair", price)
    phase_label = f"短线：{short_label}；中线：{mid_label}；长线：{long_label}"
    conclusion_status = "结论暂停（指标矛盾）" if validation["has_conflict"] else "观察（数据覆盖率低于70%）" if observer_only else "可形成条件化结论"
    observed = [
        {"事实": f"最新收盘价为 {latest_close:.2f} 元" if isinstance(latest_close, (int, float)) else "最新收盘价数据不足", "来源": "Tushare:daily", "发布日期": as_of, "数据时点": as_of},
        {"事实": company.get("main_business"), "来源": company.get("source"), "发布日期": company.get("published_date"), "数据时点": company.get("data_as_of")} if company.get("source") else {"事实": "主营业务数据不足", "来源": "数据不足", "发布日期": None, "数据时点": None},
    ]
    derivations = [
        {"推导": "短线价格上涨不等于长期趋势反转", "依据": f"{short_label}；{mid_label}；{long_label}", "置信度": "中"},
        {"推导": OIL_CONTEXT["conclusion"], "依据": "油价、油企资本开支与公司订单未完成逐笔匹配", "置信度": "低"},
    ]
    hypotheses = ["油价上涨可能提高油气设备资本开支意愿，但需要设备招标、合同金额和公司订单逐笔核验。", "若2026年下半年履约义务按计划确认，收入可能改善，但利润率和经营现金流能否同步修复仍待验证。", "尚不能把油价上涨直接归因于石化机械订单：需补充对应油企、招标项目、合同金额、交付时间和公司收入确认依据。"]
    financial["calculated_display_note"] = "以下指标均由报表金额重算；收入、利润和经营现金流的图表采用首个有效点标准化，不共用原始金额坐标轴。"
    price_start = bars[-160]["trade_date"] if len(bars) >= 160 else bars[0]["trade_date"] if bars else "数据不足"
    price_end = bars[-1]["trade_date"] if bars else "数据不足"
    relative_start = relative_series[0]["date"] if relative_series else "数据不足"
    relative_end = relative_series[-1]["date"] if relative_series else "数据不足"
    financial_start = financial["history"][0]["period"] if financial.get("history") else "数据不足"
    financial_end = financial["history"][-1]["period"] if financial.get("history") else "数据不足"
    report = {
        "schema_version": "2.1.0",
        "meta": {"as_of": as_of, "data_status": "正式收盘" if bars and bars[-1]["trade_date"] == as_of else "数据不足", "analysis_mode": "多因子决策驾驶舱·证据校验版", "horizons": "短线1-10日 / 波段2-8周 / 趋势1-6个月", "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "sources": list(dict.fromkeys(sources)), "adjustment": "行情使用未复权收盘价，仅用于结构观察；财务按公告日截断"},
        "instrument": {"ts_code": ts_code, "name": basic.get("name") or "石化机械" if ts_code == "000852.SZ" else basic.get("name") or "未知名称", "exchange": basic.get("exchange") or ts_code.split(".")[-1], "industry": industry_name, "status": "正常交易" if basic.get("is_active", True) else "非正常交易"},
        "market_context": {**market, "evidence_layer": "已观察事实", "source_note": "指数为Tushare日线；每项指数的交易日为数据时点，来源为Tushare:index_daily；赚钱/亏钱指数和风险/机遇指数仅在本地正式快照可用时展示，缺失不以零补齐", "source_records": [{"source": f"Tushare:index_daily:{INDEX_CODES[name]}", "published_date": item.get("trade_date") if isinstance(item, dict) else None, "data_as_of": item.get("trade_date") if isinstance(item, dict) else None, "field": name} for name, item in (market.get("indices") or {}).items() if isinstance(item, dict)]},
        "sector_context": {"industry_name": industry_name, "role": "精确行业主线/分支/补涨/后排：数据不足；代理板块仅作当前日结构观察", "relative_strength": relative, "diffusion": "数据不足，未取得精确行业成员上涨比例", "capital_change": flow.get("industry"), "sustainability": "数据不足，代理板块仅有当前资金流/历史价格序列时才可观察持续性", "industry_proxy": flow.get("industry"), "industry_proxy_note": flow.get("industry_proxy_note") or "未取得可解释的行业代理", "source_note": "精确行业基准优先；若缺失，代理板块不替代精确行业超额收益。"},
        "business": {"main_business": company.get("main_business"), "products": company.get("products"), "product_denominator": company.get("product_denominator"), "regions": company.get("regions"), "customer_structure": company.get("customer_structure"), "orders": company.get("orders"), "competitive_position": company.get("competitive_position"), "evidence": company.get("evidence", [])},
        "financial": financial,
        "valuation": valuation,
        "price_behavior": price,
        "capital_liquidity": capital_context,
        "events": event_rows,
        "oil_context": {**(OIL_CONTEXT if _date_text(OIL_CONTEXT["as_of"]) <= as_of else {"facts": [], "transmission": [], "conclusion": "报告时点早于油价专题数据，未纳入"}), "order_linkage": {"oil_company": "中国石油、中国石化资本开支计划已披露，但未与本公司订单逐笔对应", "bid_projects": "公司披露物探装备、 水下井口、LNG加气设备等订单金额，未证明由本轮油价变动触发", "delivery_timing": "期末履约义务按2026年下半年、2027年及以后分期确认，具体收入仍受交付/验收影响", "revenue_recognition_basis": "以合同履约、交付/验收和客户确认等收入准则条件为依据；本报告未取得逐合同收入确认底稿", "status": "油价上涨已传导至订单：未证实"}},
        "risk": [{"type": "市场风险", "evidence": market.get("market_stage") or "主要市场阶段数据不足", "impact_horizon": "短线至波段", "invalidation": "主要指数和市场宽度同步改善"}, {"type": "行业退潮风险", "evidence": "行业基准序列缺失，无法确认行业扩散和持续性", "impact_horizon": "短线至波段", "invalidation": "行业基准、上涨比例、成交占比和资金方向同时可核验"}, {"type": "财务和现金流风险", "evidence": "最新净利润/经营现金流及其重算指标，详见校验表", "impact_horizon": "波段至趋势", "invalidation": "后续公告显示利润和经营现金流连续改善"}, {"type": "客户集中与履约风险", "evidence": company.get("customer_structure") or "数据不足", "impact_horizon": "波段至趋势", "invalidation": "前五大客户占比下降且履约义务按计划确认"}],
        "decision": {"phase": "multi_period", "phase_label": phase_label, "periods": period_stages, "status": conclusion_status, "reason": "先完成数据校验，再按短线、中线、长线分别判断；整体结论受覆盖率和矛盾门槛约束。", "primary_action": "观察，不输出无条件交易命令" if observer_only else "条件化跟踪", "confidence": "低" if observer_only else "中", "final_answers": {"基本面": "不确定" if validation["has_conflict"] or latest_profit is None else "待验证改善", "油价传导订单": "未证实", "交易属性": "等待观察" if observer_only else "趋势/事件待确认", "证伪数据": "后续半年报/季报利润与经营现金流、订单/履约义务确认、行业相对强弱、设备招标和油企资本开支执行"}},
        "investment_policy": investment_policy,
        "scenarios": scenarios,
        "holder_action": holder_action,
        "non_holder_action": non_holder_action,
        "observed_facts": observed,
        "calculation_results": {"financial": financial.get("calculated"), "period_stages": period_stages, "validation": validation},
        "analysis_derivations": derivations,
        "hypotheses_to_verify": hypotheses,
        "validation": validation,
        "data_quality": {"state": conclusion_status, "coverage": coverage, "overall_coverage": overall, "coverage_method": "总体覆盖率=市场环境、价格行为、财务质量、精确行业相对强弱、行业资金流、个股资金流、主营与订单七个模块可用率的简单平均；关键模块缺失或校验冲突仍强制观察。当前精确行业基准缺失，代理板块不计入精确行业相对强弱覆盖。", "critical_missing": [key for key in ("营收", "净利润", "经营现金流", "行业相对强弱") if not validation["required_fields"].get(key, False)], "no_future_function": True, "financial_cutoff": as_of, "threshold": "覆盖率低于70%或校验冲突时仅输出观察；缺失字段保持数据不足", "notes": "未使用MACD、均线交叉或其他单一技术指标作为阶段和动作触发器"},
        "data_gaps": gaps_unique,
        "sources": list(dict.fromkeys(sources)) + company.get("evidence", []) + OIL_CONTEXT.get("facts", []),
        "charts": {"price_volume": [{"date": row["trade_date"], "open": row.get("open"), "high": row.get("high"), "low": row.get("low"), "close": row["close"], "volume": row.get("volume")} for row in bars[-160:]], "relative_strength": relative_series, "financial_trend": financial.get("history") or [], "metadata": {"price_volume": {"title": "石化机械价格行为与成交量", "date_range": f"{price_start} 至 {price_end}", "unit": "价格/元；成交量/股", "series_mapping": "收盘价=close；成交量=volume（柱状）", "sample_count": len(bars[-160:]), "missing_count": sum(1 for row in bars[-160:] if any(row.get(key) is None for key in ("open", "high", "low", "close", "volume"))), "as_of_filter_rule": f"trade_date <= {as_of}；未复权", "source": "Tushare:daily", "adjustment": "未复权；成交量为原始日线口径"}, "relative_strength": {"title": "个股相对中证500与行业代理的超额收益", "date_range": f"{relative_start} 至 {relative_end}", "unit": "超额收益/%（曲线起点归一为0）", "series_mapping": "蓝线=个股相对中证500；绿线=个股相对行业代理；精确行业线=null", "sample_count": len(relative_series), "missing_count": sum(1 for row in relative_series if row.get("stock_vs_market") is None or row.get("stock_vs_industry") is None), "as_of_filter_rule": f"各序列交易日期交集且 <= {as_of}；未复权；精确行业基准不可用", "benchmark_scope": "精确行业缺失；行业代理=专用设备/BK0910，仅作辅助", "source": "个股/中证500：Tushare:daily；行业代理：东方财富板块历史日K；精确行业基准缺失时不作等同解释", "adjustment": "未复权，起点归一为0；行业线为空时显示数据不足"}, "financial_trend": {"title": "财务趋势标准化指数", "date_range": f"{financial_start} 至 {financial_end}", "unit": "标准化指数（无量纲）", "series_mapping": "蓝线=营业收入；红线=归母净利润；绿线=经营现金流；各序列首个有效点绝对值=100", "sample_count": len(financial.get("history") or []), "missing_count": sum(1 for row in financial.get("history") or [] if any(row.get(key) is None for key in ("revenue", "net_profit", "operating_cash_flow"))), "as_of_filter_rule": f"公告日期 <= {as_of}；报告期显示但不作为过滤条件", "standardization": "收入、利润、经营现金流分别独立标准化；负值保留符号；不共用原始金额坐标轴", "source": "Tushare:income/cashflow/fina_indicator", "adjustment": "不适用；财务金额按公告日截断"}}},
    }
    return report


def analyze_stock(code: str, as_of: str = "latest", output_dir: str | Path | None = None, router: Any = None, bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    ts_code = normalize_ts_code(code)
    router = router or (get_data_source_router() if get_data_source_router else None)
    if bundle is None:
        bundle, resolved_as_of, sources, gaps = _fetch_bundle(ts_code, as_of, router)
    else:
        rows = _sorted_bars(bundle.get("daily"))
        resolved_as_of = rows[-1]["trade_date"] if as_of == "latest" and rows else _date_text(as_of)
        sources, gaps = [], []
    report = build_report(bundle, resolved_as_of, ts_code, sources, gaps)
    if output_dir is not None:
        target = Path(output_dir)
        target.mkdir(parents=True, exist_ok=True)
        stem = f"{resolved_as_of}_{ts_code.replace('.', '')}"
        json_path = target / f"{stem}.json"
        html_path = target / f"{stem}.html"
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        from render_stock_analysis import render
        html_path.write_text(render(report), encoding="utf-8")
        report["output"] = {"json": str(json_path), "html": str(html_path)}
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a V2 multi-factor A-share stock analysis JSON and offline HTML report")
    parser.add_argument("--code", required=True)
    parser.add_argument("--as-of", default="latest")
    parser.add_argument("--output-dir", default=str(REPO_ROOT / "data" / "workspace" / "outputs" / "stock_analysis"))
    args = parser.parse_args()
    report = analyze_stock(args.code, args.as_of, args.output_dir)
    print(json.dumps({"schema_version": report["schema_version"], "decision": report["decision"], "output": report.get("output"), "data_quality": report["data_quality"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
