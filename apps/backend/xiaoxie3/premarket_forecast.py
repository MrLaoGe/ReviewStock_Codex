from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any

from .contracts import (
    ForecastEvidenceRef,
    ForecastIndexPrediction,
    ForecastMarketStructure,
    ForecastScenario,
    ForecastSectorPrediction,
    PremarketForecast,
)


TZ = timezone(timedelta(hours=8))
RUN_MODE_0850 = "PRE_OPEN_0850"
RESERVED_RUN_MODE_0926 = "AUCTION_0926"
METHOD_VERSION = "premarket-forecast-v1"
FACTOR_LABELS = {
    "overseas": "隔夜海外",
    "a_share_structure": "A股结构",
    "funds": "资金状态",
    "policy_events": "政策事件",
    "industry_fundamentals": "行业基本面",
}
INDEX_WEIGHTS: dict[str, dict[str, Any]] = {
    "000001.SH": {"name": "上证指数", "weights": [15, 35, 25, 15, 10]},
    "000300.SH": {"name": "沪深300", "weights": [20, 30, 25, 15, 10]},
    "399006.SZ": {"name": "创业板指", "weights": [25, 30, 15, 15, 15]},
    "000688.SH": {"name": "科创50", "weights": [30, 25, 15, 10, 20]},
    "000852.SH": {"name": "中证1000", "weights": [15, 40, 20, 15, 10]},
}
FACTOR_KEYS = tuple(FACTOR_LABELS)
KEY_SECTORS = ("半导体", "CPO", "PCB", "AI算力", "机器人", "消费", "金融", "周期", "红利")


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    for candidate in (text, text.replace("/", "-")):
        try:
            parsed = datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=TZ)
            return parsed.astimezone(TZ)
        except ValueError:
            continue
    return None


def forecast_cutoff(trading_date: str) -> datetime:
    return datetime.combine(date.fromisoformat(trading_date), dtime(8, 50), tzinfo=TZ)


def direction_from_score(score: float | None, coverage: float) -> str:
    if score is None or coverage < 0.50:
        return "数据不足"
    if score >= 35:
        return "强偏多"
    if score >= 15:
        return "偏多"
    if score <= -35:
        return "强偏空"
    if score <= -15:
        return "偏空"
    return "中性"


def confidence_from_coverage(coverage: float, agreement: float) -> str:
    if coverage < 0.50:
        return "数据不足"
    if coverage >= 0.80 and agreement >= 0.70:
        return "高"
    if coverage >= 0.65:
        return "中"
    return "低"


def _explicit_factor(context: dict[str, Any], key: str) -> float | None:
    configured = _as_dict(context.get("forecast_factors")).get(key)
    if isinstance(configured, dict):
        configured = configured.get("value")
    value = _number(configured)
    return _clamp(value) if value is not None else None


def _index_change_map(monitor: dict[str, Any]) -> dict[str, float]:
    result: dict[str, float] = {}
    for raw in _as_list(monitor.get("indexes")):
        row = _as_dict(raw)
        value = _number(row.get("change_pct"))
        code = str(row.get("code") or "")
        if code and value is not None:
            result[code] = value
    return result


def _infer_overseas(monitor: dict[str, Any]) -> float | None:
    changes = _index_change_map(monitor)
    values = [changes[code] for code in ("IXIC", "N225", "KS11") if code in changes]
    if not values:
        return None
    return _clamp(sum(values) / len(values) / 2.0)


def _infer_a_share_structure(monitor: dict[str, Any]) -> float | None:
    breadth = _as_dict(monitor.get("breadth"))
    advance = _number(breadth.get("advance_count"))
    decline = _number(breadth.get("decline_count"))
    breadth_signal = None
    if advance is not None and decline is not None and advance + decline > 0:
        breadth_signal = (advance - decline) / (advance + decline)
    changes = _index_change_map(monitor)
    domestic = [changes[code] for code in INDEX_WEIGHTS if code in changes]
    index_signal = _clamp(sum(domestic) / len(domestic) / 2.0) if domestic else None
    available = [value for value in (breadth_signal, index_signal) if value is not None]
    return _clamp(sum(available) / len(available)) if available else None


def _find_flow_number(value: Any) -> float | None:
    if isinstance(value, dict):
        for key in ("main_net_inflow", "net_inflow", "net_amount", "main_net_amount", "value"):
            candidate = _number(value.get(key))
            if candidate is not None:
                return candidate
        for nested in value.values():
            candidate = _find_flow_number(nested)
            if candidate is not None:
                return candidate
    if isinstance(value, list):
        candidates = [_find_flow_number(item) for item in value]
        values = [item for item in candidates if item is not None]
        return sum(values) if values else None
    return None


def _infer_funds(monitor: dict[str, Any]) -> float | None:
    value = _find_flow_number(monitor.get("capital_flow"))
    if value is None:
        return None
    if value == 0:
        return 0.0
    return 0.5 if value > 0 else -0.5


def _sentiment_value(value: str) -> float:
    return {"利好": 1.0, "利空": -1.0, "分歧": 0.0, "中性": 0.0}.get(value, 0.0)


def _within_cutoff(value: Any, cutoff: datetime) -> bool:
    parsed = _parse_datetime(value)
    return parsed is None or parsed <= cutoff


def _news_evidence(context: dict[str, Any], cutoff: datetime, captured_at: datetime) -> tuple[list[ForecastEvidenceRef], list[str]]:
    refs: list[ForecastEvidenceRef] = []
    warnings: list[str] = []
    for raw in _as_list(_as_dict(context.get("news")).get("events")):
        row = _as_dict(raw)
        published = str(row.get("publish_time") or "")
        if not _within_cutoff(published, cutoff):
            warnings.append(f"已排除截止时间后的新闻：{str(row.get('title') or '')[:40]}")
            continue
        url = str(row.get("url") or "").strip()
        if url and not url.startswith(("http://", "https://")):
            url = ""
        tier = str(row.get("source_tier") or "C")
        confidence = "高" if tier == "A" else "中" if tier == "B" else "低"
        refs.append(ForecastEvidenceRef(
            id=str(row.get("id") or f"news-{len(refs) + 1}"),
            title=str(row.get("title") or "未命名新闻"),
            publisher=str(row.get("source") or ""),
            published_at=published,
            captured_at=captured_at.isoformat(),
            confidence=confidence,
            url=url,
            verification_status="confirmed",
        ))
    events = _as_dict(context.get("market_events"))
    for verification, key in (("confirmed", "confirmed"), ("rumor", "rumors")):
        for raw in _as_list(events.get(key)):
            row = _as_dict(raw)
            published = str(row.get("source_published_at") or "")
            if not _within_cutoff(published, cutoff):
                warnings.append(f"已排除截止时间后的事件：{str(row.get('title') or '')[:40]}")
                continue
            refs.append(ForecastEvidenceRef(
                id=str(row.get("id") or f"event-{len(refs) + 1}"),
                title=str(row.get("title") or "未命名事件"),
                publisher=str(row.get("source_name") or ""),
                published_at=published,
                captured_at=captured_at.isoformat(),
                confidence="高" if verification == "confirmed" else "低",
                url=str(row.get("source_url") or ""),
                verification_status=verification,
            ))
    for sector, raw_rows in _as_dict(context.get("key_sector_market")).items():
        for raw in _as_list(raw_rows):
            row = _as_dict(raw)
            code = str(row.get("code") or "")
            trading_date = str(row.get("trading_date") or "")
            refs.append(ForecastEvidenceRef(
                id=f"board-daily-{code}-{trading_date.replace('-', '')}",
                title=f"{trading_date}{row.get('name') or sector}板块日K",
                publisher="东方财富",
                published_at=f"{trading_date}T15:00:00+08:00" if trading_date else "",
                captured_at=captured_at.isoformat(),
                confidence="中",
                url=(
                    "https://push2his.eastmoney.com/api/qt/stock/kline/get"
                    f"?secid=90.{code}&klt=101&fqt=1&beg={trading_date.replace('-', '')}"
                    f"&end={trading_date.replace('-', '')}&fields1=f1,f2,f3,f4,f5,f6"
                    "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
                ),
                verification_status="market-data",
            ))
    return refs, warnings


def _infer_policy_events(context: dict[str, Any], cutoff: datetime) -> float | None:
    values: list[float] = []
    for raw in _as_list(_as_dict(context.get("news")).get("events")):
        row = _as_dict(raw)
        if not _within_cutoff(row.get("publish_time"), cutoff):
            continue
        tier_weight = {"A": 1.0, "B": 0.7, "C": 0.4}.get(str(row.get("source_tier") or "C"), 0.4)
        values.append(_sentiment_value(str(row.get("sentiment") or "中性")) * tier_weight)
    events = _as_dict(context.get("market_events"))
    for raw in _as_list(events.get("confirmed")):
        row = _as_dict(raw)
        text = f"{row.get('expected_impact', '')} {row.get('risk_note', '')}"
        values.append(-0.35 if any(word in text for word in ("利空", "压力", "风险")) else 0.35)
    for raw in _as_list(events.get("rumors")):
        row = _as_dict(raw)
        text = f"{row.get('expected_impact', '')} {row.get('risk_note', '')}"
        values.append(-0.10 if any(word in text for word in ("利空", "压力", "风险")) else 0.10)
    return _clamp(sum(values) / len(values)) if values else None


def _configured_sector_rows(context: dict[str, Any]) -> list[dict[str, Any]]:
    configured = context.get("key_sectors")
    if isinstance(configured, dict):
        return [{"name": key, **(_as_dict(value) if isinstance(value, dict) else {"signal": value})} for key, value in configured.items()]
    return [_as_dict(item) for item in _as_list(configured)]


def _infer_industry_fundamentals(context: dict[str, Any]) -> float | None:
    values = [_number(row.get("signal")) for row in _configured_sector_rows(context)]
    available = [_clamp(value) for value in values if value is not None]
    return sum(available) / len(available) if available else None


def _key_sector_rows(context: dict[str, Any], cutoff: datetime) -> list[dict[str, Any]]:
    configured = _configured_sector_rows(context)
    configured_by_name = {str(row.get("name") or ""): row for row in configured if row.get("name")}
    aliases = {
        "半导体": ("半导体", "芯片", "存储", "晶圆"),
        "CPO": ("CPO", "光模块", "光通信", "800G", "1.6T"),
        "PCB": ("PCB", "印制电路", "覆铜板"),
        "AI算力": ("AI算力", "算力", "服务器", "数据中心"),
        "机器人": ("机器人", "人形机器人", "减速器"),
        "消费": ("消费", "食品饮料", "家电", "零售"),
        "金融": ("金融", "银行", "证券", "保险"),
        "周期": ("周期", "铜", "铝", "黄金", "原油", "煤炭", "碳酸锂"),
        "红利": ("红利", "高股息", "央企"),
    }
    grouped: dict[str, list[tuple[float, dict[str, Any]]]] = {name: [] for name in KEY_SECTORS}
    for raw in _as_list(_as_dict(context.get("news")).get("events")):
        row = _as_dict(raw)
        if not _within_cutoff(row.get("publish_time"), cutoff):
            continue
        text = " ".join([str(row.get("title") or ""), *[str(item) for item in _as_list(row.get("related_sectors"))]])
        tier_weight = {"A": 1.0, "B": 0.7, "C": 0.4}.get(str(row.get("source_tier") or "C"), 0.4)
        value = _sentiment_value(str(row.get("sentiment") or "中性")) * tier_weight
        for name, keywords in aliases.items():
            if any(keyword.lower() in text.lower() for keyword in keywords):
                grouped[name].append((value, row))
    rows: list[dict[str, Any]] = []
    market_rows = _as_dict(context.get("key_sector_market"))
    for name, matches in grouped.items():
        basket = [_as_dict(item) for item in _as_list(market_rows.get(name))]
        basket_changes = [value for value in (_number(item.get("change_pct")) for item in basket) if value is not None]
        if basket_changes:
            average_change = sum(basket_changes) / len(basket_changes)
            signal = _clamp(average_change / 4.0)
            component_text = "、".join(
                f"{item.get('name') or item.get('code')} {float(item['change_pct']):+.2f}%"
                for item in basket
                if _number(item.get("change_pct")) is not None
            )
            rows.append({
                "name": name,
                "signal": signal,
                "reasons": [f"上一交易日可验证板块篮子平均涨跌幅 {average_change:+.2f}%：{component_text}"],
                "risks": ["板块日K只确认昨日相对强弱，开盘后仍需用宽度、成交与核心股验证延续性"],
                "evidence_ids": [
                    f"board-daily-{item.get('code')}-{str(item.get('trading_date') or '').replace('-', '')}"
                    for item in basket if item.get("code")
                ],
            })
            continue
        if not matches:
            rows.append({"name": name})
            continue
        signal = _clamp(sum(value for value, _row in matches) / len(matches))
        rows.append({
            "name": name,
            "signal": signal,
            "reasons": [f"消息映射：{str(row.get('title') or '')[:48]}" for _value, row in matches[:2]],
            "risks": ["当前仅有消息映射，必须由板块宽度、成交和核心股确认"],
            "evidence_ids": [str(row.get("id") or "") for _value, row in matches if row.get("id")],
        })
    merged = [{**row, **configured_by_name.get(str(row.get("name") or ""), {})} for row in rows]
    known_names = {str(row.get("name") or "") for row in merged}
    merged.extend(row for row in configured if str(row.get("name") or "") not in known_names)
    return merged


def build_evidence_snapshot(
    trading_date: str,
    context: dict[str, Any],
    *,
    captured_at: datetime | None = None,
    status: str = "live",
) -> dict[str, Any]:
    captured = (captured_at or datetime.now(TZ)).astimezone(TZ)
    cutoff = forecast_cutoff(trading_date)
    monitor = _as_dict(context.get("monitor"))
    inferred = {
        "overseas": _infer_overseas(monitor),
        "a_share_structure": _infer_a_share_structure(monitor),
        "funds": _infer_funds(monitor),
        "policy_events": _infer_policy_events(context, cutoff),
        "industry_fundamentals": _infer_industry_fundamentals(context),
    }
    factors: dict[str, dict[str, Any]] = {}
    for key in FACTOR_KEYS:
        explicit = _explicit_factor(context, key)
        value = explicit if explicit is not None else inferred[key]
        factors[key] = {
            "label": FACTOR_LABELS[key],
            "value": round(value, 4) if value is not None else None,
            "available": value is not None,
            "origin": "explicit" if explicit is not None else "derived" if value is not None else "missing",
        }
    refs, warnings = _news_evidence(context, cutoff, captured)
    sw_rows = []
    for raw in _as_list(context.get("sw_industries")):
        row = _as_dict(raw)
        if str(row.get("standard") or row.get("classification") or "") == "SW1":
            sw_rows.append(row)
        else:
            warnings.append(f"已排除非申万一级行业：{row.get('name') or '未命名'}")
    missing = [FACTOR_LABELS[key] for key, row in factors.items() if not row["available"]]
    if not sw_rows:
        missing.append("申万一级行业")
    return {
        "schema_version": "1.0.0",
        "trading_date": trading_date,
        "run_mode": RUN_MODE_0850,
        "as_of": cutoff.isoformat(),
        "captured_at": captured.isoformat(),
        "status": status,
        "method_version": METHOD_VERSION,
        "factors": factors,
        "sw_industries": sw_rows,
        "key_sectors": _key_sector_rows(context, cutoff),
        "monitor": monitor,
        "news": _as_dict(context.get("news")),
        "market_events": _as_dict(context.get("market_events")),
        "evidence_refs": [item.model_dump(mode="json") for item in refs],
        "missing": list(dict.fromkeys(missing)),
        "warnings": list(dict.fromkeys([*warnings, *[str(item) for item in _as_list(context.get("errors"))]])),
    }


def build_unavailable_evidence(trading_date: str, *, captured_at: datetime | None = None) -> dict[str, Any]:
    return build_evidence_snapshot(
        trading_date,
        {"errors": ["08:50 证据快照不存在，禁止使用截止时间后的实时数据补造盘前预测"]},
        captured_at=captured_at,
        status="replay-unavailable",
    )


def _factor_side(value: float | None, positive: str, negative: str, neutral: str) -> str:
    if value is None:
        return ""
    if value >= 0.15:
        return positive
    if value <= -0.15:
        return negative
    return neutral


def _index_narrative(code: str, available: dict[str, float | None]) -> tuple[list[str], list[str]]:
    overseas = available["overseas"]
    structure = available["a_share_structure"]
    policy = available["policy_events"]
    fundamentals = available["industry_fundamentals"]
    if code == "000001.SH":
        drivers = [
            _factor_side(structure, "市场宽度改善，支撑沪市多数个股", "市场宽度转弱，压制沪市多数个股", "沪市宽度未形成明确方向"),
            _factor_side(policy, "政策信号为沪市权重提供托底", "政策事件对沪市权重形成约束", "政策事件对沪市影响中性"),
            _factor_side(overseas, "隔夜外盘为高开提供助力", "隔夜外盘下跌限制高开弹性", "隔夜外盘影响中性"),
        ]
        risks = ["银行、石化等沪市权重未跟随市场宽度", "指数与全A上涨家数持续背离"]
    elif code == "000300.SH":
        drivers = [
            _factor_side(structure, "全A结构改善，为核心资产提供支撑", "全A结构走弱，核心资产承接不足", "核心资产缺少市场结构助力"),
            _factor_side(overseas, "海外风险偏好有利于大盘成长权重", "海外压力压制大盘成长权重", "海外市场对核心资产影响中性"),
            _factor_side(policy, "政策信号有利于机构权重稳定", "政策事件不利于机构权重", "政策信号未改变权重定价"),
        ]
        risks = ["金融、消费与核心资产同步弱于全A", "海外压力继续向大盘成长权重扩散"]
    elif code == "399006.SZ":
        drivers = [
            _factor_side(structure, "市场宽度改善，为成长股提供修复条件", "市场宽度恶化，成长股修复基础不足", "成长股缺少宽度确认"),
            _factor_side(overseas, "海外成长风格形成正向映射", "海外成长风格承压，限制创业板弹性", "海外成长映射中性"),
            _factor_side(fundamentals, "成长行业基本面提供增量", "成长行业基本面尚未提供增量", "成长行业基本面影响中性"),
        ]
        risks = ["宁德时代等权重未跟随成长股宽度修复", "科技与新能源同步走弱，由分化转为共振下行"]
    elif code == "000688.SH":
        drivers = [
            _factor_side(overseas, "海外科技风险偏好改善，利于科创权重", "海外科技风险偏好回落，直接压制科创权重", "海外科技映射中性"),
            _factor_side(fundamentals, "硬科技基本面形成支撑", "硬科技基本面偏弱，缺少独立支撑", "硬科技基本面影响中性"),
            _factor_side(structure, "A股宽度改善提供局部对冲", "A股宽度走弱放大科创压力", "A股宽度未提供额外支撑"),
        ]
        risks = ["半导体设备与芯片权重不能率先止跌", "科创50继续显著弱于创业板与全A"]
    else:
        drivers = [
            _factor_side(structure, "中证1000对市场宽度最敏感，普涨结构构成主要支撑", "小盘宽度收缩，直接压制中证1000", "小盘宽度未形成明确方向"),
            _factor_side(policy, "政策偏多改善中小盘风险偏好", "政策事件压制中小盘风险偏好", "政策事件对中小盘影响中性"),
            _factor_side(overseas, "隔夜外盘增强小盘风险偏好", "隔夜外盘构成次要拖累", "隔夜外盘对小盘影响中性"),
        ]
        risks = ["上涨家数快速收缩，小盘成交承接弱于大盘权重", "高位题材亏钱效应向中小盘扩散"]
    return [item for item in drivers if item], risks


def _score_index(code: str, factors: dict[str, Any]) -> ForecastIndexPrediction:
    definition = INDEX_WEIGHTS[code]
    weights = dict(zip(FACTOR_KEYS, definition["weights"], strict=True))
    available = {key: _number(_as_dict(factors.get(key)).get("value")) for key in FACTOR_KEYS}
    available_weight = sum(weights[key] for key, value in available.items() if value is not None)
    coverage = available_weight / 100.0
    score = None
    agreement = 0.0
    if available_weight:
        score = sum((available[key] or 0.0) * weights[key] for key in FACTOR_KEYS if available[key] is not None) / available_weight * 100
        sign = 1 if score > 0 else -1 if score < 0 else 0
        agreeing_weight = sum(
            weights[key]
            for key, value in available.items()
            if value is not None and (sign == 0 and abs(value) < 0.15 or sign != 0 and value * sign > 0)
        )
        agreement = agreeing_weight / available_weight
    drivers, risks = _index_narrative(code, available)
    return ForecastIndexPrediction(
        code=code,
        name=str(definition["name"]),
        direction=direction_from_score(score, coverage),
        rule_score=round(score, 2) if score is not None else None,
        up_probability=None,
        expected_range=None,
        probability_status="样本不足" if coverage >= 0.50 else "数据缺失",
        confidence=confidence_from_coverage(coverage, agreement),
        feature_coverage=round(coverage, 4),
        factor_agreement=round(agreement, 4),
        drivers=drivers,
        risks=risks,
    )


def _direction_from_signal(value: Any) -> str:
    signal = _number(value)
    return direction_from_score(signal * 100 if signal is not None else None, 1.0 if signal is not None else 0.0)


def _sector_predictions(evidence: dict[str, Any], standard: str) -> list[ForecastSectorPrediction]:
    rows = _as_list(evidence.get("sw_industries" if standard == "SW1" else "key_sectors"))
    if standard == "重点方向":
        configured = {str(_as_dict(row).get("name") or ""): _as_dict(row) for row in rows}
        rows = [{"name": name, **configured.get(name, {})} for name in KEY_SECTORS]
    predictions: list[ForecastSectorPrediction] = []
    for raw in rows:
        row = _as_dict(raw)
        direction = str(row.get("direction") or "")
        if direction not in {"强偏多", "偏多", "中性", "偏空", "强偏空", "数据不足"}:
            direction = _direction_from_signal(row.get("signal"))
        predictions.append(ForecastSectorPrediction(
            name=str(row.get("name") or "未命名"),
            standard=standard,
            direction=direction,
            up_probability=None,
            probability_status="样本不足" if direction != "数据不足" else "数据缺失",
            impact_horizon=str(row.get("impact_horizon") or "上午"),
            reasons=[str(item) for item in _as_list(row.get("reasons"))],
            risks=[str(item) for item in _as_list(row.get("risks"))],
            evidence_ids=[str(item) for item in _as_list(row.get("evidence_ids"))],
        ))
    return predictions


def _market_structure(indexes: list[ForecastIndexPrediction]) -> ForecastMarketStructure:
    usable = {item.code: item for item in indexes if item.direction != "数据不足"}
    if len(usable) < 3:
        return ForecastMarketStructure(primary="数据不足", secondary=[], rationale=["有效指数不足3个"])
    positive = {"偏多", "强偏多"}
    negative = {"偏空", "强偏空"}
    positive_count = len([item for item in usable.values() if item.direction in positive])
    negative_count = len([item for item in usable.values() if item.direction in negative])
    large_positive = any(usable.get(code) and usable[code].direction in positive for code in ("000001.SH", "000300.SH"))
    growth_positive = any(usable.get(code) and usable[code].direction in positive for code in ("399006.SZ", "000688.SH", "000852.SH"))
    large_negative = all(not usable.get(code) or usable[code].direction in negative for code in ("000001.SH", "000300.SH"))
    growth_negative = all(not usable.get(code) or usable[code].direction in negative for code in ("399006.SZ", "000688.SH", "000852.SH"))
    if positive_count >= 4:
        primary = "普涨"
    elif negative_count >= 4:
        primary = "普跌"
    elif large_positive and growth_negative:
        primary = "权重行情"
    elif growth_positive and large_negative:
        primary = "题材行情"
    else:
        primary = "震荡分化"
    secondary: list[str] = []
    if large_positive and growth_negative:
        secondary.extend(["高低切换", "价值占优"])
    elif growth_positive and large_negative:
        secondary.append("成长占优")
    if primary == "震荡分化":
        secondary.append("震荡分化")
    if not secondary:
        secondary.append("无")
    return ForecastMarketStructure(
        primary=primary,
        secondary=secondary,
        rationale=[f"五指数中偏多 {positive_count} 个、偏空 {negative_count} 个", "主状态与辅助状态分开记录"],
    )


def _summary(indexes: list[ForecastIndexPrediction], structure: ForecastMarketStructure) -> str:
    usable = [item for item in indexes if item.direction != "数据不足"]
    if not usable:
        return "08:50证据不足，今日方向、概率与区间均不输出，开盘后仅按观察条件验证。"
    positive = len([item for item in usable if item.direction in {"偏多", "强偏多"}])
    negative = len([item for item in usable if item.direction in {"偏空", "强偏空"}])
    text = f"规则模型倾向{structure.primary}；五指数中偏多{positive}个、偏空{negative}个。历史校准未启用，当前只显示开盘前规则方向。"
    return text[:100]


def _scenarios(structure: ForecastMarketStructure) -> list[ForecastScenario]:
    return [
        ForecastScenario(
            name="基准情景",
            probability=None,
            probability_status="样本不足",
            description=f"市场呈现{structure.primary}，方向以开盘后宽度和成交承接确认。",
            confirmation=["主要指数与市场宽度同向", "领先方向成交与核心股同步"],
            invalidation=["指数与上涨家数明显背离", "领先方向只有单只个股异动"],
        ),
        ForecastScenario(
            name="乐观情景",
            probability=None,
            probability_status="样本不足",
            description="指数、宽度和板块扩散共同增强，形成有效共振。",
            confirmation=["上涨家数占比超过60%", "板块成交放大且龙头中军同步"],
            invalidation=["高开后15分钟快速回落", "成交明显低于近期同时间水平"],
        ),
        ForecastScenario(
            name="悲观情景",
            probability=None,
            probability_status="样本不足",
            description="外围或内部风险扩散，指数与宽度同步转弱。",
            confirmation=["下跌家数持续扩张", "高位股、核心股与指数共弱"],
            invalidation=["跌幅快速收窄且新方向形成扩散", "权重与小盘同时恢复承接"],
        ),
    ]


def build_premarket_forecast(evidence: dict[str, Any]) -> PremarketForecast:
    factors = _as_dict(evidence.get("factors"))
    indexes = [_score_index(code, factors) for code in INDEX_WEIGHTS]
    structure = _market_structure(indexes)
    sw_industries = _sector_predictions(evidence, "SW1")
    key_sectors = _sector_predictions(evidence, "重点方向")
    status = "无法回放" if evidence.get("status") == "replay-unavailable" else "调试样品" if evidence.get("status") == "debug" else "可用" if all(item.feature_coverage >= 0.80 for item in indexes) else "部分可用"
    coverage = sum(item.feature_coverage for item in indexes) / len(indexes)
    missing = [str(item) for item in _as_list(evidence.get("missing"))]
    counter = [
        "开盘后15分钟指数方向与市场宽度背离",
        "领先板块仅龙头上涨、板块上涨家数不足60%",
        "成交承接显著弱于近期同时间水平",
    ]
    if missing:
        counter.append("关键缺失数据恢复后与当前规则倾向相反")
    return PremarketForecast(
        run_mode=RUN_MODE_0850,
        as_of=str(evidence.get("as_of") or ""),
        method_version=METHOD_VERSION,
        status=status,
        summary=_summary(indexes, structure),
        feature_coverage=round(coverage, 4),
        indexes=indexes,
        sw_industries=sw_industries,
        key_sectors=key_sectors,
        market_structure=structure,
        scenarios=_scenarios(structure),
        opening_observations=[
            "开盘后15分钟上涨家数占比：超过60%支持普涨，低于40%否定普涨",
            "五大指数方向一致性：多数同向支持基准情景，明显分化则转为结构行情",
            "全市场成交承接：不低于近期同时间水平支持预测，显著缩量则降级",
            "领先板块扩散度：上涨家数超过60%且龙头中军同步才算有效共振",
            "高位股与跌停扩散：亏钱效应未扩散支持基准情景，快速扩散则触发悲观情景",
        ],
        counter_evidence=counter,
        evidence_refs=[ForecastEvidenceRef.model_validate(item) for item in _as_list(evidence.get("evidence_refs"))],
        missing=missing,
        warnings=[str(item) for item in _as_list(evidence.get("warnings"))],
    )


def scenario_probabilities_valid(scenarios: list[ForecastScenario]) -> bool:
    calibrated = [item for item in scenarios if item.probability_status == "已校准"]
    if not calibrated:
        return all(item.probability is None for item in scenarios)
    return len(calibrated) == len(scenarios) and abs(sum(item.probability or 0 for item in scenarios) - 1.0) < 1e-9


def settle_premarket_forecast_payload(
    forecast: PremarketForecast,
    monitor: dict[str, Any],
    *,
    settled_at: datetime | None = None,
) -> dict[str, Any]:
    changes = _index_change_map(monitor)
    rows: list[dict[str, Any]] = []
    direction_scores: list[float] = []
    interval_scores: list[float] = []
    brier_scores: list[float] = []
    for item in forecast.indexes:
        actual = changes.get(item.code)
        hit = None
        if actual is not None and item.direction != "数据不足":
            if item.direction in {"偏多", "强偏多"}:
                hit = actual > 0
            elif item.direction in {"偏空", "强偏空"}:
                hit = actual < 0
            else:
                hit = abs(actual) < 0.2
            direction_scores.append(1.0 if hit else 0.0)
        interval_hit = None
        if actual is not None and item.expected_range and len(item.expected_range) == 2:
            interval_hit = item.expected_range[0] <= actual <= item.expected_range[1]
            interval_scores.append(1.0 if interval_hit else 0.0)
        brier = None
        if actual is not None and item.up_probability is not None:
            brier = (item.up_probability - (1.0 if actual > 0 else 0.0)) ** 2
            brier_scores.append(brier)
        rows.append({
            "code": item.code,
            "name": item.name,
            "predicted_direction": item.direction,
            "actual_change_pct_1130": actual,
            "direction_hit": hit,
            "interval_hit": interval_hit,
            "brier_score": round(brier, 6) if brier is not None else None,
        })
    return {
        "schema_version": "1.0.0",
        "trading_date": forecast.as_of[:10],
        "run_mode": forecast.run_mode,
        "method_version": forecast.method_version,
        "settled_at": (settled_at or datetime.now(TZ)).astimezone(TZ).isoformat(),
        "settlement_definition": "11:30 相对昨收涨跌幅",
        "indexes": rows,
        "sectors": {"status": "数据缺失", "rows": [], "definition": "绝对涨跌与相对全A表现"},
        "metrics": {
            "direction_accuracy": round(sum(direction_scores) / len(direction_scores), 6) if direction_scores else None,
            "interval_coverage": round(sum(interval_scores) / len(interval_scores), 6) if interval_scores else None,
            "brier_score": round(sum(brier_scores) / len(brier_scores), 6) if brier_scores else None,
            "data_completeness": round(len([value for value in changes if value in INDEX_WEIGHTS]) / len(INDEX_WEIGHTS), 6),
        },
    }
