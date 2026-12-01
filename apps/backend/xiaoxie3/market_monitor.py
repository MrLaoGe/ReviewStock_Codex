from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import math
from typing import Any

from .board_indices import build_selected_board_index_quotes, build_selected_board_index_quotes_snapshot
from .contracts import (
    EmotionBoardSnapshot,
    EmotionTrendComponent,
    EmotionTrendStage,
    EmotionTimelinePoint,
    HeatmapIndustry,
    HeatmapNode,
    MarketMonitorDataStatus,
    MarketMonitorIndexQuote,
    MarketMonitorOverview,
    MarketMonitorRankItem,
)
from .data_sources import DataResult, DataSourceMetadata, DataSourcePolicy, get_data_source_router
from .homepage_cache import get_or_build
from .market_emotion import list_emotion_boards, list_emotion_timeline
from .market_heatmap import get_market_heatmap
from .market_month_pass_line import get_monthly_market_pass_line
from .market_risk_opportunity import (
    METHOD_VERSION as RISK_OPPORTUNITY_METHOD_VERSION,
    align_previous_close_effects,
    get_or_calculate_market_risk_opportunity,
    load_latest_market_risk_opportunity,
)


INDEX_CODES = (
    ("000001.SH", "上证指数"),
    ("399006.SZ", "创业板指"),
    ("000688.SH", "科创50"),
    ("KS11", "韩国综合"),
    ("N225", "日经指数"),
    ("IXIC", "纳斯达克"),
)
COMPOSITE_EMOTION_IDS = ("shanghai", "chinext", "star50")
EMOTION_TREND_METHOD_VERSION = "market-emotion-trend-stage-v1"
COMPOSITE_EMOTION_INDEX_CODES = {
    "000001.SH": "shanghai",
    "399006.SZ": "chinext",
    "000688.SH": "star50",
}
COMPOSITE_EMOTION_QUOTE_CODES = {
    "shanghai": ("000001.SH", "上证指数"),
    "chinext": ("399006.SZ", "创业板指"),
    "star50": ("000688.SH", "科创50"),
}
COMPOSITE_INDEX_CODES = tuple(
    (code, name)
    for code, name in INDEX_CODES
    if code in COMPOSITE_EMOTION_INDEX_CODES
)


def _brief(data_id: str, name: str, result: DataResult) -> MarketMonitorDataStatus:
    return MarketMonitorDataStatus(
        data_id=data_id,
        name=name,
        status=result.status,
        source=result.source,
        message=result.message,
        updated_at=result.metadata.updated_at,
        cache_hit=result.metadata.cache_hit,
        cache_age_seconds=result.metadata.cache_age_seconds,
        confidence=result.metadata.confidence,
        warnings=result.metadata.warnings,
        error=result.error,
    )


def _as_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _index_cache_status(age_seconds: int | None, stale_after_seconds: int = 60) -> str:
    if age_seconds is not None and age_seconds > stale_after_seconds:
        return "过期"
    return "回退"


def _snapshot_data_status(status: str, age_seconds: int | None, stale_after_seconds: int) -> str:
    if age_seconds is not None and age_seconds > stale_after_seconds and status == "可用":
        return "过期"
    return status


def _snapshot_warning(age_seconds: int | None) -> str:
    if age_seconds is None:
        return "首页首屏快照模式：优先使用本地缓存，完整实时聚合将在后台补齐。"
    return f"首页首屏快照模式：优先使用本地缓存，缓存年龄 {age_seconds} 秒，完整实时聚合将在后台补齐。"


def _latest_snapshot_payload(router: Any, data_id: str) -> tuple[Any | None, int | None]:
    payload, age_seconds = router.cache.load_stale_json(data_id, "latest.json")
    if not isinstance(payload, dict):
        return None, age_seconds
    if payload.get("data") in (None, [], {}):
        return None, age_seconds
    if payload.get("status") in {"不可用", "缺凭证", "不支持", "未验证"}:
        return None, age_seconds
    return payload, age_seconds


def _cached_data_result(
    router: Any,
    data_id: str,
    source_name: str,
    stale_after_seconds: int = 300,
) -> DataResult:
    payload, age_seconds = _latest_snapshot_payload(router, data_id)
    if isinstance(payload, dict):
        try:
            result = DataResult.model_validate(payload)
            warnings = list(result.metadata.warnings)
            warnings.append(_snapshot_warning(age_seconds))
            result.status = _snapshot_data_status(result.status, age_seconds, stale_after_seconds)  # type: ignore[assignment]
            result.source = f"{result.source}（首页快照）"
            result.metadata.cache_hit = True
            result.metadata.cache_age_seconds = age_seconds
            result.metadata.is_fallback = True
            if result.status == "过期":
                result.metadata.confidence = "低"
            result.metadata.warnings = list(dict.fromkeys(warnings))
            return result
        except Exception as exc:
            return DataResult(
                data_id=data_id,
                status="不可用",
                source=source_name,
                message="本地快照解析失败，等待完整实时聚合补齐。",
                metadata=DataSourceMetadata(confidence="低", warnings=[str(exc)]),
                error=str(exc),
            )
    return DataResult(
        data_id=data_id,
        status="不可用",
        source=source_name,
        message="暂无可用本地快照，等待完整实时聚合补齐。",
        metadata=DataSourceMetadata(confidence="低", warnings=["首页首屏快照未命中本地缓存。"]),
    )


def _result_from_cached_index_payload(
    code: str,
    fallback_name: str,
    payload: Any,
    age_seconds: int | None,
    source: str,
    endpoint_family: str,
) -> DataResult | None:
    if not isinstance(payload, dict):
        return None

    clean = str(code or "").strip().upper().lstrip("^")
    data: dict[str, Any] | None = None
    if isinstance(payload.get("quote"), dict):
        quote = dict(payload["quote"])
        data = {
            "code": str(quote.get("code") or clean),
            "name": str(quote.get("name") or fallback_name),
            "latest": _as_float(quote.get("latest")),
            "change_pct": _as_float(quote.get("change_pct")),
            "volume": _as_float(quote.get("volume")),
            "amount": _as_float(quote.get("amount")),
            "updated_at": quote.get("updated_at") or payload.get("updated_at"),
        }
    elif isinstance((payload.get("data") or {}).get("diff"), list):
        rows = (payload.get("data") or {}).get("diff") or []
        row = rows[0] if rows else {}
        row_code = str(row.get("f12") or clean).upper()
        if row_code == clean or row_code == clean.split(".", 1)[0]:
            updated_at = None
            try:
                timestamp = int(row.get("f124") or 0)
                if timestamp > 0:
                    updated_at = datetime.fromtimestamp(timestamp).isoformat()
            except (TypeError, ValueError, OSError):
                updated_at = None
            data = {
                "code": clean,
                "name": str(row.get("f14") or fallback_name),
                "latest": _as_float(row.get("f2")),
                "change_pct": _as_float(row.get("f3")),
                "volume": _as_float(row.get("f5")),
                "amount": _as_float(row.get("f6")),
                "updated_at": updated_at or payload.get("updated_at"),
            }
    elif isinstance(payload.get("fields"), list):
        fields = payload.get("fields") or []
        if endpoint_family == "tencent_global" and len(fields) >= 33:
            data = {
                "code": clean,
                "name": str(fields[1] or fallback_name),
                "latest": _as_float(fields[3]),
                "change_pct": _as_float(fields[32]),
                "volume": _as_float(fields[6]),
                "amount": _as_float(fields[6]),
                "updated_at": str(fields[30] or payload.get("updated_at") or ""),
            }
        elif len(fields) >= 32 and str(fields[0]).strip():
            prev_close = _as_float(fields[2])
            latest = _as_float(fields[3])
            data = {
                "code": clean,
                "name": str(fields[0]).strip() or fallback_name,
                "latest": latest,
                "change_pct": round((latest / prev_close - 1) * 100, 2) if latest is not None and prev_close else None,
                "volume": _as_float(fields[8]),
                "amount": _as_float(fields[9]),
                "updated_at": f"{fields[30]} {fields[31]}".strip() if len(fields) > 31 else payload.get("updated_at"),
            }

    if not data or data.get("latest") is None:
        return None

    status = _index_cache_status(age_seconds)
    return DataResult(
        data_id="index_quotes",
        status=status,  # type: ignore[arg-type]
        source=source,
        message="首页首屏快照读取本地指数行情缓存，后台完整聚合会刷新实时值。",
        data=data,
        evidence_summary="指数行情本地缓存已归一化为首页卡片。",
        metadata=DataSourceMetadata(
            endpoint=clean,
            cache_hit=True,
            cache_age_seconds=age_seconds,
            endpoint_family=endpoint_family,
            is_fallback=True,
            confidence="低" if status == "过期" else "中",
            warnings=[_snapshot_warning(age_seconds)],
        ),
    )


def _cached_index_result(router: Any, code: str, fallback_name: str) -> DataResult:
    latest_payload, latest_age = _latest_snapshot_payload(router, "index_quotes")
    if isinstance(latest_payload, dict):
        try:
            latest_result = DataResult.model_validate(latest_payload)
            data = latest_result.data if isinstance(latest_result.data, dict) else {}
            cached_code = str(data.get("code") or "").strip().upper().lstrip("^")
            requested = str(code or "").strip().upper().lstrip("^")
            if cached_code == requested or cached_code == requested.split(".", 1)[0]:
                latest_result.status = _index_cache_status(latest_age)  # type: ignore[assignment]
                latest_result.source = f"{latest_result.source}（首页快照）"
                latest_result.metadata.cache_hit = True
                latest_result.metadata.cache_age_seconds = latest_age
                latest_result.metadata.is_fallback = True
                latest_result.metadata.warnings = list(dict.fromkeys([
                    *latest_result.metadata.warnings,
                    _snapshot_warning(latest_age),
                ]))
                return latest_result
        except Exception:
            pass

    clean = str(code or "").strip().upper().lstrip("^")
    homepage_payload, homepage_age = router.cache.load_stale_json(
        "index_quotes", f"homepage_{clean}.json"
    )
    if isinstance(homepage_payload, dict):
        try:
            homepage_result = DataResult.model_validate(homepage_payload)
            cached_code = str(homepage_result.data.get("code") or "").strip().upper().lstrip("^") if isinstance(homepage_result.data, dict) else ""
            if cached_code == clean or cached_code == clean.split(".", 1)[0]:
                homepage_result.status = _index_cache_status(homepage_age)  # type: ignore[assignment]
                homepage_result.source = f"{homepage_result.source}（首页快照）"
                homepage_result.metadata.cache_hit = True
                homepage_result.metadata.cache_age_seconds = homepage_age
                homepage_result.metadata.is_fallback = True
                homepage_result.metadata.warnings = list(dict.fromkeys([
                    *homepage_result.metadata.warnings,
                    _snapshot_warning(homepage_age),
                ]))
                return homepage_result
        except Exception:
            pass

    domestic_names = (
        f"tonghuashun_index_quote_{clean}.json",
        f"eastmoney_index_{clean}.json",
        f"sina_index_{clean}.json",
    )
    global_names = (
        f"eastmoney_global_index_{clean}.json",
        f"tencent_global_index_{clean}.json",
    )
    names = global_names if clean in {"IXIC", "KS11", "N225"} else domestic_names
    for name in names:
        payload, age_seconds = router.cache.load_stale_json("index_quotes", name)
        family = "tencent_global" if name.startswith("tencent") else "eastmoney_global" if "global" in name else "tonghuashun" if name.startswith("tonghuashun") else "eastmoney" if name.startswith("eastmoney") else "sina"
        source = {
            "tencent_global": "腾讯全球指数本地缓存",
            "eastmoney_global": "东方财富全球指数本地缓存",
            "tonghuashun": "同花顺指数本地缓存",
            "eastmoney": "东方财富指数本地缓存",
            "sina": "新浪指数本地缓存",
        }[family]
        result = _result_from_cached_index_payload(code, fallback_name, payload, age_seconds, source, family)
        if result is not None:
            return result

    return DataResult(
        data_id="index_quotes",
        status="不可用",
        source="指数行情本地快照",
        message="暂无该指数的本地快照，等待完整实时聚合补齐。",
        data={"code": clean, "name": fallback_name},
        metadata=DataSourceMetadata(endpoint=clean, confidence="低", warnings=["首页首屏快照未命中该指数缓存。"]),
    )


def _save_homepage_index_snapshot(router: Any, result: DataResult) -> None:
    data = result.data if isinstance(result.data, dict) else {}
    code = str(data.get("code") or "").strip().upper().lstrip("^")
    if not code or result.status not in {"可用", "回退"}:
        return
    try:
        router.cache.save_json(
            "index_quotes",
            f"homepage_{code}.json",
            result.model_dump(mode="json"),
        )
    except OSError:
        # The live response remains usable even when the optional first-paint
        # snapshot cannot be persisted.
        return


def _live_index_results(router: Any) -> list[DataResult]:
    policy = DataSourcePolicy(archive=False)
    router_get = getattr(router, "get", None)
    if not callable(router_get):
        return [
            DataResult(
                data_id="index_quotes",
                status="不可用",
                source="实时指数行情",
                message="实时指数路由未就绪，回退本地快照。",
                data={"code": code, "name": name},
                metadata=DataSourceMetadata(confidence="低", warnings=["实时指数路由未就绪"]),
            )
            for code, name in INDEX_CODES
        ]
    with ThreadPoolExecutor(max_workers=len(INDEX_CODES)) as executor:
        futures = [
            executor.submit(router_get, "index_quotes", {"code": code}, policy)
            for code, _name in INDEX_CODES
        ]
        results: list[DataResult] = []
        for future, (code, name) in zip(futures, INDEX_CODES, strict=False):
            try:
                result = future.result()
            except Exception as exc:
                result = DataResult(
                    data_id="index_quotes",
                    status="不可用",
                    source="实时指数行情",
                    message="实时指数请求失败，回退本地快照。",
                    data={"code": code, "name": name},
                    metadata=DataSourceMetadata(confidence="低", warnings=[str(exc)]),
                    error=str(exc),
                )
            _save_homepage_index_snapshot(router, result)
            results.append(result)
    return results


def _board_index_status(items: list[MarketMonitorIndexQuote]) -> MarketMonitorDataStatus | None:
    if not items:
        return None
    unavailable = [item.name or item.code for item in items if item.status in {"过期", "不可用"}]
    valid_count = len(items) - len(unavailable)
    timestamps: list[datetime] = []
    for item in items:
        if not item.updated_at:
            continue
        try:
            timestamps.append(datetime.fromisoformat(item.updated_at))
        except ValueError:
            continue
    sources = list(dict.fromkeys(item.source for item in items if item.source))
    return MarketMonitorDataStatus(
        data_id="board_indices",
        name="自选板块指数",
        status="可用" if not unavailable else "部分可用",
        source=" | ".join(sources) or "板块指数适配器",
        message=f"{valid_count} 个板块可用，{len(unavailable)} 个板块因跨日缓存或缺少时间已停止展示数值。",
        updated_at=max(timestamps) if timestamps else None,
        cache_hit=any(item.status == "缓存" for item in items),
        confidence="高" if not unavailable else "中",
        warnings=[f"过期或不可用：{'、'.join(unavailable)}"] if unavailable else [],
    )


def _index_card(code: str, fallback_name: str, result: DataResult) -> MarketMonitorIndexQuote:
    data = result.data if isinstance(result.data, dict) else {}
    return MarketMonitorIndexQuote(
        code=str(data.get("code") or code),
        name=str(data.get("name") or fallback_name),
        category=str(data.get("category") or ""),
        latest=_as_float(data.get("latest")),
        change_pct=_as_float(data.get("change_pct")),
        volume=_as_float(data.get("volume")),
        amount=_as_float(data.get("amount")),
        updated_at=str(data.get("updated_at") or "") or None,
        source=result.source,
        status=result.status,
        message=result.message,
    )


def _rank_from_node(node: HeatmapNode, value: float | None = None) -> MarketMonitorRankItem:
    return MarketMonitorRankItem(
        code=node.code,
        name=node.name,
        industry=node.industry,
        value=value,
        change_pct=node.change_pct,
        amount=node.turnover_amount,
        extra=node.board,
        source=node.source,
    )


def _rank_from_industry(industry: HeatmapIndustry, value: float | None = None) -> MarketMonitorRankItem:
    return MarketMonitorRankItem(
        name=industry.name,
        value=value,
        change_pct=industry.change_pct,
        amount=industry.turnover_amount,
        extra=f"{industry.stock_count} 只",
    )


def _flatten_heatmap_nodes(industries: list[HeatmapIndustry]) -> list[HeatmapNode]:
    nodes: list[HeatmapNode] = []
    for industry in industries:
        nodes.extend(industry.children)
    return nodes


def _positive_float(value: Any) -> float | None:
    number = _as_float(value)
    if number is None or number <= 0:
        return None
    return number


def _normalize_composite_weights(values: dict[str, float]) -> dict[str, float]:
    total = sum(values.get(index_id, 0) for index_id in COMPOSITE_EMOTION_IDS)
    if total <= 0:
        equal_weight = 1 / len(COMPOSITE_EMOTION_IDS)
        return {index_id: equal_weight for index_id in COMPOSITE_EMOTION_IDS}
    return {index_id: values.get(index_id, 0) / total for index_id in COMPOSITE_EMOTION_IDS}


def _composite_weight_inputs(points: dict[str, EmotionTimelinePoint]) -> tuple[dict[str, float], str, dict[str, float]]:
    volume_values: dict[str, float] = {}
    amount_values: dict[str, float] = {}
    for index_id in COMPOSITE_EMOTION_IDS:
        point = points[index_id]
        volume = _positive_float(point.volume)
        amount = _positive_float(point.amount)
        if volume is not None:
            volume_values[index_id] = volume
        if amount is not None:
            amount_values[index_id] = amount

    if len(volume_values) == len(COMPOSITE_EMOTION_IDS):
        return _normalize_composite_weights(volume_values), "volume_snapshot", volume_values
    if len(amount_values) == len(COMPOSITE_EMOTION_IDS):
        return _normalize_composite_weights(amount_values), "amount_snapshot", amount_values

    equal_values = {index_id: 1.0 for index_id in COMPOSITE_EMOTION_IDS}
    return _normalize_composite_weights(equal_values), "equal_snapshot", equal_values


def _composite_method_label(weight_basis: str) -> str:
    if weight_basis == "volume_snapshot":
        return "XQ Composite ARBR v2 成交量快照权重"
    if weight_basis == "amount_snapshot":
        return "XQ Composite ARBR v2 成交额快照兜底"
    return "XQ Composite ARBR v2 等权快照兜底"


def _composite_level(score: int) -> str:
    if score >= 75:
        return "热"
    if score >= 60:
        return "强"
    if score >= 45:
        return "修复"
    if score >= 30:
        return "分歧"
    return "冰点"


def _composite_tone(score: int) -> str:
    if score >= 75:
        return "hot"
    if score >= 60:
        return "strong"
    if score >= 45:
        return "repair"
    if score >= 30:
        return "divergence"
    return "cold"


def _build_composite_emotion_timeline(
    main_timeline: list[EmotionTimelinePoint],
    boards: list[EmotionBoardSnapshot],
) -> list[dict[str, Any]]:
    board_by_id = {board.index_id: board for board in boards}
    timelines = {
        "shanghai": board_by_id.get("shanghai").timeline if board_by_id.get("shanghai") and board_by_id["shanghai"].timeline else main_timeline,
        "chinext": board_by_id.get("chinext").timeline if board_by_id.get("chinext") else [],
        "star50": board_by_id.get("star50").timeline if board_by_id.get("star50") else [],
    }
    point_maps = {
        index_id: {point.date: point for point in timelines[index_id]}
        for index_id in COMPOSITE_EMOTION_IDS
    }
    dates = [
        point.date
        for point in timelines["shanghai"]
        if all(point.date in point_maps[index_id] for index_id in COMPOSITE_EMOTION_IDS)
    ]
    composite_points: list[dict[str, Any]] = []
    for date in dates:
        points = {index_id: point_maps[index_id][date] for index_id in COMPOSITE_EMOTION_IDS}
        components = {index_id: points[index_id].score for index_id in COMPOSITE_EMOTION_IDS}
        weights, weight_basis, weight_inputs = _composite_weight_inputs(points)
        score = round(sum(components[index_id] * weights[index_id] for index_id in COMPOSITE_EMOTION_IDS))
        base = points["shanghai"].model_dump(mode="json")
        base.update({
            "score": score,
            "level": _composite_level(score),
            "tone": _composite_tone(score),
            "index_id": "composite-arbr",
            "index_code": "SH+CYB+STAR",
            "index_name": "全市场综合ARBR",
            "index_label": "全市场",
            "method": _composite_method_label(weight_basis),
            "component_scores": components,
            "weights": weights,
            "weight_basis": weight_basis,
            "weight_inputs": weight_inputs,
        })
        composite_points.append(base)
    return composite_points


def _latest_composite_weight_overrides() -> dict[str, dict[str, float | None]]:
    router = get_data_source_router()
    index_policy = DataSourcePolicy(archive=False)
    results = [
        router.get("index_quotes", {"code": code}, index_policy)
        for code, _name in COMPOSITE_INDEX_CODES
    ]
    indexes = [
        _index_card(code, name, result)
        for (code, name), result in zip(COMPOSITE_INDEX_CODES, results, strict=False)
    ]
    return _composite_weight_overrides_from_indexes(indexes, COMPOSITE_INDEX_CODES)


def get_composite_emotion_timeline(
    start: str | None = None,
    end: str | None = None,
) -> list[EmotionTimelinePoint]:
    timeline = list_emotion_timeline(start=start, end=end)
    boards = list_emotion_boards(start=start, end=end, limit=0)
    composite_timeline = _build_composite_emotion_timeline(timeline, boards)
    return [EmotionTimelinePoint.model_validate(point) for point in composite_timeline]


def get_current_composite_emotion_timeline(start: str | None = None, end: str | None = None) -> list[EmotionTimelinePoint]:
    return get_composite_emotion_timeline(start=start, end=end)


def _round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def _emotion_percentile(scores: list[int], percentile: float) -> int:
    ordered = sorted(max(0, min(100, score)) for score in scores)
    index = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * percentile) - 1))
    return ordered[index]


def _emotion_thresholds(timeline: list[EmotionTimelinePoint]) -> tuple[int, int] | None:
    recent = timeline[-365:]
    if not recent:
        return None
    scores = [point.score for point in recent]
    highest = max(scores)
    lowest = min(scores)
    selected_indexes: set[int] = set()
    for index, score in enumerate(scores):
        if score != highest:
            continue
        selected_indexes.update(range(max(0, index - 5), min(len(scores), index + 6)))
    risk = _round_half_up(sum(scores[index] for index in selected_indexes) / len(selected_indexes))
    cold_tail = _emotion_percentile(scores, 0.1)
    opportunity = _round_half_up(lowest * 0.45 + cold_tail * 0.55)
    return min(max(opportunity, 20), 38), risk


def _emotion_direction(delta: int) -> str:
    if delta > 0:
        return "上涨"
    if delta < 0:
        return "下降"
    return "不动"


def _price_direction(change_pct: float | None) -> str:
    if change_pct is None:
        return "数据不足"
    if change_pct > 0:
        return "上涨"
    if change_pct < 0:
        return "下降"
    return "不动"


def _emotion_trend_component(board: EmotionBoardSnapshot, price_change_pct: float | None = None) -> EmotionTrendComponent | None:
    timeline = board.timeline[-365:]
    if len(timeline) < 2:
        return None
    thresholds = _emotion_thresholds(timeline)
    if thresholds is None:
        return None
    latest = timeline[-1]
    previous = timeline[-2]
    opportunity_line, risk_line = thresholds
    recent_scores = [point.score for point in timeline[-5:]]
    delta = latest.score - previous.score
    return EmotionTrendComponent(
        index_id=board.index_id,
        index_label=board.index_label,
        score=latest.score,
        previous_score=previous.score,
        delta=delta,
        direction=_emotion_direction(delta),
        price_change_pct=price_change_pct,
        price_direction=_price_direction(price_change_pct),
        opportunity_line=opportunity_line,
        risk_line=risk_line,
        local_bottom=latest.score <= min(recent_scores),
        local_top=latest.score >= max(recent_scores),
    )


def _classify_emotion_trend_stage(
    composite_timeline: list[EmotionTimelinePoint],
    components: list[EmotionTrendComponent],
) -> EmotionTrendStage:
    if len(composite_timeline) < 2 or len(components) != len(COMPOSITE_EMOTION_IDS):
        return EmotionTrendStage(
            method_version=EMOTION_TREND_METHOD_VERSION,
            stage="数据不足",
            evidence=["综合情绪或三大指数缺少连续两个有效交易日，无法判断趋势阶段。"],
        )

    latest = composite_timeline[-1]
    previous = composite_timeline[-2]
    delta = latest.score - previous.score
    direction = _emotion_direction(delta)
    directions = [component.direction for component in components]
    price_directions = [component.price_direction for component in components]
    has_price_guard = all(item != "数据不足" for item in price_directions)
    price_context = "；".join(
        f"{component.index_label}{component.price_change_pct:+.2f}%"
        for component in components
        if component.price_change_pct is not None
    )

    all_cold = all(
        component.score <= component.opportunity_line
        and (component.local_bottom or component.direction == "下降")
        for component in components
    )
    all_hot = all(
        component.score >= component.risk_line
        and (component.local_top or component.direction == "上涨")
        for component in components
    )
    if all_cold:
        stage = "冰点"
        reason = "三大指数均低于各自机遇线，且处于局部底部或下降趋势。"
    elif all_hot:
        stage = "高潮"
        reason = "三大指数均高于各自风险线，且处于局部顶部或上升趋势。"
    elif all(item == "上涨" for item in directions):
        stage = "升温"
        reason = "上证、创业板和科创板情绪值同步上涨。"
    elif all(item == "下降" for item in directions):
        stage = "降温"
        reason = "上证、创业板和科创板情绪值同步下降。"
    elif direction == "不动" and all(item == "不动" for item in directions):
        stage = "震荡"
        reason = "综合情绪及三大指数情绪值均与前一有效交易日持平。"
    else:
        stage = "分化"
        reason = "三大指数情绪方向不一致，未形成同步升温、降温或震荡。"

    if stage == "升温" and has_price_guard and all(item == "下降" for item in price_directions):
        stage = "分化"
        reason = "ARBR情绪值同步改善，但三大指数当日价格同步下跌，按价格方向保护降为分化。"
    elif stage == "降温" and has_price_guard and all(item == "上涨" for item in price_directions):
        stage = "分化"
        reason = "ARBR情绪值同步回落，但三大指数当日价格同步上涨，按价格方向保护降为分化。"

    component_evidence = "；".join(
        f"{component.index_label}{component.previous_score}→{component.score}（{component.direction}）"
        for component in components
    )
    evidence = [reason, f"综合情绪{previous.score}→{latest.score}（{direction}）", component_evidence]
    if price_context:
        evidence.append(f"当日指数涨跌：{price_context}")
    return EmotionTrendStage(
        method_version=EMOTION_TREND_METHOD_VERSION,
        stage=stage,
        score=latest.score,
        previous_score=previous.score,
        delta=delta,
        direction=direction,
        components=components,
        evidence=evidence,
    )


def _current_composite_price_changes() -> dict[str, float | None]:
    router = get_data_source_router()
    policy = DataSourcePolicy(archive=False)
    changes: dict[str, float | None] = {}
    for index_id, (code, _name) in COMPOSITE_EMOTION_QUOTE_CODES.items():
        try:
            result = router.get("index_quotes", {"code": code}, policy)
            data = result.data if isinstance(result.data, dict) else {}
            changes[index_id] = _as_float(data.get("change_pct"))
        except Exception:
            changes[index_id] = None
    return changes


def get_emotion_trend_stage(end: str | None = None) -> EmotionTrendStage:
    boards = list_emotion_boards(end=end, limit=365)
    board_map = {board.index_id: board for board in boards}
    price_changes: dict[str, float | None] = {}
    if end in (None, date.today().isoformat()):
        price_changes = _current_composite_price_changes()
    components: list[EmotionTrendComponent] = []
    for index_id in COMPOSITE_EMOTION_IDS:
        board = board_map.get(index_id)
        if board is None:
            continue
        component = _emotion_trend_component(board, price_changes.get(index_id))
        if component is not None:
            components.append(component)
    return _classify_emotion_trend_stage(get_current_composite_emotion_timeline(end=end), components)


def _emotion_summary() -> dict[str, Any]:
    timeline = list_emotion_timeline()
    boards = list_emotion_boards(limit=365)
    latest = timeline[-1] if timeline else None
    board_latest = [item.latest for item in boards if item.latest]
    composite_timeline = [
        point.model_dump(mode="json")
        for point in get_composite_emotion_timeline()
    ]
    composite_latest = composite_timeline[-1] if composite_timeline else None
    composite_previous = composite_timeline[-2] if len(composite_timeline) > 1 else None
    average = None
    if board_latest:
        average = round(sum(item.score for item in board_latest) / len(board_latest), 1)
    return {
        "latest": latest.model_dump(mode="json") if latest else None,
        "composite_latest": composite_latest,
        "composite_previous": composite_previous,
        "board_average_score": average,
        "board_count": len([item for item in boards if item.latest]),
        "updated_at": (composite_latest or {}).get("updated_at") or (latest.updated_at.isoformat() if latest and latest.updated_at else None),
        "source": (composite_latest or {}).get("source") or (latest.source if latest else "情绪快照"),
        "status": "可用" if composite_latest or latest or board_latest else "不可用",
        "message": "综合情绪快照已接入。" if composite_latest else "情绪快照已接入。" if latest or board_latest else "暂无可用情绪快照。",
    }


def _composite_weight_overrides_from_indexes(
    indexes: list[MarketMonitorIndexQuote],
    index_codes: tuple[tuple[str, str], ...] = INDEX_CODES,
) -> dict[str, dict[str, float | None]]:
    overrides: dict[str, dict[str, float | None]] = {}
    for (code, _name), quote in zip(index_codes, indexes, strict=False):
        index_id = COMPOSITE_EMOTION_INDEX_CODES.get(code)
        if not index_id:
            continue
        overrides[index_id] = {"volume": quote.volume, "amount": quote.amount}
    return overrides


def _breadth_from_heatmap(heatmap: Any, router: Any) -> DataResult:
    turnover_amount = _as_float(getattr(heatmap.summary, "turnover_amount", None))
    data: dict[str, Any] = {
        "advance_count": getattr(heatmap.summary, "advance_count", 0),
        "flat_count": getattr(heatmap.summary, "flat_count", 0),
        "decline_count": getattr(heatmap.summary, "decline_count", 0),
        "limit_up_count": getattr(heatmap.summary, "limit_up_count", 0),
        "limit_down_count": getattr(heatmap.summary, "limit_down_count", 0),
        "turnover_amount": turnover_amount,
        "pass_return_pct": getattr(heatmap.summary, "pass_return_pct", None),
        "pass_return_sample_count": getattr(heatmap.summary, "pass_return_sample_count", 0),
        "pass_return_coverage": getattr(heatmap.summary, "pass_return_coverage", 0),
        "pass_return_status": getattr(heatmap.summary, "pass_return_status", "数据不足"),
        "pass_return_is_stale": getattr(heatmap.summary, "pass_return_is_stale", True),
        "pass_return_method_version": getattr(heatmap.summary, "pass_return_method_version", "market-pass-line-v1.0.0"),
        "pass_return_refresh_seconds": getattr(heatmap.summary, "pass_return_refresh_seconds", 30),
        "pass_return_updated_at": (
            getattr(heatmap.summary, "pass_return_updated_at", None).isoformat()
            if getattr(heatmap.summary, "pass_return_updated_at", None)
            else None
        ),
        "stock_count": getattr(heatmap, "stock_count", 0),
        "updated_at": getattr(heatmap, "updated_at", datetime.now()).isoformat(),
        "source_updated_at": getattr(heatmap, "updated_at", datetime.now()).isoformat(),
        "cache_hit": getattr(heatmap.summary, "snapshot_type", "") == "缓存",
        "is_stale": getattr(heatmap.summary, "snapshot_type", "") in {"缓存", "兜底"},
    }
    previous_turnover = getattr(router, "_market_breadth_previous_turnover", None)
    if callable(previous_turnover):
        data.update(
            previous_turnover(
                current_reference_at=getattr(heatmap, "updated_at", None),
                current_turnover_amount=turnover_amount,
            )
        )
    source = f"{getattr(heatmap, 'source', '热力图')} 派生"
    return DataResult(
        data_id="market_breadth",
        status="可用" if getattr(heatmap, "stock_count", 0) else "过期",
        source=source,
        message="市场宽度由本次热力图全 A 样本派生，避免首页重复拉取全 A 行情。",
        data=data,
        evidence_summary=f"热力图样本 {getattr(heatmap, 'stock_count', 0)} 只。",
        metadata=DataSourceMetadata(
            endpoint_family="heatmap-derived",
            confidence="中",
            warnings=["首页性能模式：市场宽度复用热力图样本。"],
        ),
    )


def _homepage_heatmap_result(router: Any) -> DataResult:
    cached_payload, age = router.cache.load_latest_result_payload("heatmap")
    if isinstance(cached_payload, dict) and cached_payload.get("data") not in (None, [], {}):
        try:
            cached = DataResult.model_validate(cached_payload)
            if age is None or age > 60:
                refreshed = router.get("heatmap")
                if refreshed.data not in (None, [], {}) and refreshed.status not in {"不可用", "缺凭证"}:
                    return refreshed
            warnings = list(cached.metadata.warnings)
            if age is not None:
                warnings.append(f"首页首屏优先使用热力图本地快照，缓存年龄 {age} 秒。")
            cached.status = "过期" if age is not None and age > 60 else cached.status
            cached.source = f"{cached.source}（首页快照）"
            cached.metadata.cache_hit = True
            cached.metadata.cache_age_seconds = age
            cached.metadata.is_fallback = True
            cached.metadata.confidence = "低" if cached.status == "过期" else cached.metadata.confidence
            cached.metadata.warnings = list(dict.fromkeys(warnings))
            return cached
        except Exception:
            pass
    return router.get("heatmap")


def _heatmap_summary_payload(heatmap: Any) -> dict[str, Any]:
    return {
        "stock_count": heatmap.stock_count,
        "industry_count": heatmap.industry_count,
        "advance_count": heatmap.summary.advance_count,
        "flat_count": heatmap.summary.flat_count,
        "decline_count": heatmap.summary.decline_count,
        "limit_up_count": heatmap.summary.limit_up_count,
        "limit_down_count": heatmap.summary.limit_down_count,
        "turnover_amount": heatmap.summary.turnover_amount,
        "pass_return_pct": heatmap.summary.pass_return_pct,
        "pass_return_sample_count": heatmap.summary.pass_return_sample_count,
        "pass_return_coverage": heatmap.summary.pass_return_coverage,
        "pass_return_status": heatmap.summary.pass_return_status,
        "pass_return_is_stale": heatmap.summary.pass_return_is_stale,
        "pass_return_method_version": heatmap.summary.pass_return_method_version,
        "pass_return_refresh_seconds": heatmap.summary.pass_return_refresh_seconds,
        "pass_return_updated_at": heatmap.summary.pass_return_updated_at.isoformat() if heatmap.summary.pass_return_updated_at else None,
        "snapshot_type": heatmap.summary.snapshot_type,
        "source": heatmap.source,
        "updated_at": heatmap.updated_at.isoformat(),
        "warnings": heatmap.summary.warnings,
    }


def _heatmap_rankings_payload(heatmap: Any) -> tuple[dict[str, list[MarketMonitorRankItem]], dict[str, list[MarketMonitorRankItem]]]:
    nodes = _flatten_heatmap_nodes(heatmap.industries)
    gainers = sorted(nodes, key=lambda item: item.change_pct, reverse=True)[:10]
    losers = sorted(nodes, key=lambda item: item.change_pct)[:10]
    amount_rank = sorted(nodes, key=lambda item: item.turnover_amount, reverse=True)[:10]

    strong_industries = sorted(heatmap.industries, key=lambda item: item.change_pct, reverse=True)[:8]
    weak_industries = sorted(heatmap.industries, key=lambda item: item.change_pct)[:8]
    amount_industries = sorted(heatmap.industries, key=lambda item: item.turnover_amount, reverse=True)[:8]
    return (
        {
            "gainers": [_rank_from_node(item, item.change_pct) for item in gainers],
            "losers": [_rank_from_node(item, item.change_pct) for item in losers],
            "amount": [_rank_from_node(item, item.turnover_amount) for item in amount_rank],
        },
        {
            "strong": [_rank_from_industry(item, item.change_pct) for item in strong_industries],
            "weak": [_rank_from_industry(item, item.change_pct) for item in weak_industries],
            "amount": [_rank_from_industry(item, item.turnover_amount) for item in amount_industries],
        },
    )


def _snapshot_mode_status() -> MarketMonitorDataStatus:
    return MarketMonitorDataStatus(
        data_id="market_monitor_snapshot",
        name="首页首屏加载模式",
        status="可用",
        source="本地快照 + 后台完整聚合",
        message="首页先返回本地快照，避免等待指数行情、市场宽度和自选板块等慢源；完整实时数据会在后台补齐。",
        updated_at=datetime.now(),
        cache_hit=True,
        confidence="中",
        warnings=["自选板块先读取本地配置与缓存，完整实时聚合返回后刷新行情。"],
    )


def _build_market_monitor_overview_fast() -> MarketMonitorOverview:
    router = get_data_source_router()
    statuses: list[MarketMonitorDataStatus] = [_snapshot_mode_status()]

    index_results = []
    # Fast mode is the first-paint path. Do not wait for external providers
    # here; the full mode refresh below is responsible for live index data.
    for code, name in INDEX_CODES:
        index_results.append(_cached_index_result(router, code, name))
    indexes = [
        _index_card(code, name, result)
        for (code, name), result in zip(INDEX_CODES, index_results, strict=False)
    ]

    # The first-paint path must never call a live provider.  Even a bounded
    # timeout still makes the browser wait for a slow network source, while
    # the full refresh below will replace this snapshot shortly afterwards.
    breadth = _cached_data_result(router, "market_breadth", "市场宽度本地快照", stale_after_seconds=300)
    capital = _cached_data_result(router, "capital_flow", "资金流本地快照", stale_after_seconds=7200)
    heatmap_result = _cached_data_result(router, "heatmap", "热力图本地快照", stale_after_seconds=300)
    emotion_summary = _emotion_summary()
    custom_board_indexes = build_selected_board_index_quotes_snapshot()

    statuses.extend(_brief("index_quotes", "指数行情", result) for result in index_results)
    statuses.append(_brief("market_breadth", "市场宽度", breadth))
    statuses.append(_brief("capital_flow", "资金流", capital))
    statuses.append(_brief("heatmap", "热力图", heatmap_result))
    board_status = _board_index_status(custom_board_indexes)
    if board_status:
        statuses.append(board_status)

    heatmap_summary: dict[str, Any] = {}
    stock_rankings: dict[str, list[MarketMonitorRankItem]] = {}
    industry_rankings: dict[str, list[MarketMonitorRankItem]] = {}
    if heatmap_result.data not in (None, [], {}):
        try:
            heatmap = get_market_heatmap(data_result=heatmap_result)
            heatmap_summary = _heatmap_summary_payload(heatmap)
            stock_rankings, industry_rankings = _heatmap_rankings_payload(heatmap)
        except Exception as exc:
            statuses.append(
                MarketMonitorDataStatus(
                    data_id="heatmap_rankings",
                    name="热力图榜单",
                    status="不可用",
                    source="热力图本地快照",
                    message="本地热力图快照解析失败，等待完整聚合补齐。",
                    confidence="低",
                    warnings=[str(exc)],
                    error=str(exc),
                )
            )

    capital_data = capital.data
    if isinstance(capital_data, list):
        capital_data = capital_data[:10]

    risk_opportunity = load_latest_market_risk_opportunity()
    if risk_opportunity is not None:
        try:
            from .market_profit_loss import get_market_profit_loss_service

            effect_service = get_market_profit_loss_service()
            latest_effects = effect_service.estimate_intraday_effects(
                breadth.data if isinstance(breadth.data, dict) else {}, datetime.now()
            )
            latest_effects = align_previous_close_effects(latest_effects, datetime.now())
            if latest_effects != risk_opportunity.market_effects:
                risk_opportunity = risk_opportunity.model_copy(update={"market_effects": latest_effects})
        except Exception:
            pass
    statuses.append(
        MarketMonitorDataStatus(
            data_id="market_risk_opportunity",
            name="风险机遇与仓位模型",
            status="缓存" if risk_opportunity else "不可用",
            source=RISK_OPPORTUNITY_METHOD_VERSION,
            message="首屏读取最近快照，赚钱/亏钱指数按最新盘中数据刷新。" if risk_opportunity else "暂无可用风险机遇快照，等待完整聚合补齐。",
            updated_at=risk_opportunity.as_of if risk_opportunity else None,
            cache_hit=True,
            confidence=risk_opportunity.confidence if risk_opportunity else "低",
            warnings=risk_opportunity.warnings if risk_opportunity else ["首页首屏快照未命中风险机遇模型。"],
        )
    )
    return MarketMonitorOverview(
        updated_at=datetime.now(),
        indexes=indexes,
        custom_board_indexes=custom_board_indexes,
        breadth=breadth.data if isinstance(breadth.data, dict) else None,
        monthly_pass_line=get_monthly_market_pass_line(
            breadth.data if isinstance(breadth.data, dict) else None
        ),
        capital_flow=capital_data if capital_data not in ({}, []) else None,
        heatmap_summary=heatmap_summary,
        emotion_summary=emotion_summary,
        stock_rankings=stock_rankings,
        industry_rankings=industry_rankings,
        data_status=statuses,
        risk_opportunity=risk_opportunity,
    )


def _build_market_monitor_overview() -> MarketMonitorOverview:
    router = get_data_source_router()
    statuses: list[MarketMonitorDataStatus] = []

    index_policy = DataSourcePolicy(archive=False)
    with ThreadPoolExecutor(max_workers=9) as executor:
        index_futures = [
            executor.submit(router.get, "index_quotes", {"code": code}, index_policy)
            for code, _name in INDEX_CODES
        ]
        capital_future = executor.submit(router.get, "capital_flow")
        breadth_future = executor.submit(router.get, "market_breadth")
        heatmap_future = executor.submit(_homepage_heatmap_result, router)
        custom_board_future = executor.submit(build_selected_board_index_quotes)

        index_results = [future.result() for future in index_futures]
        for result in index_results:
            _save_homepage_index_snapshot(router, result)
        capital = capital_future.result()
        breadth = breadth_future.result()
        heatmap_result = heatmap_future.result()
        custom_board_indexes = custom_board_future.result()

    indexes = [
        _index_card(code, name, result)
        for (code, name), result in zip(INDEX_CODES, index_results, strict=False)
    ]
    emotion_summary = _emotion_summary()
    heatmap = get_market_heatmap(data_result=heatmap_result)

    risk_breadth = breadth.data if isinstance(breadth.data, dict) else {}
    if not risk_breadth:
        fallback_breadth = _breadth_from_heatmap(heatmap, router)
        risk_breadth = fallback_breadth.data if isinstance(fallback_breadth.data, dict) else {}

    statuses.extend(_brief("index_quotes", "指数行情", result) for result in index_results)
    statuses.append(_brief("market_breadth", "市场宽度", breadth))
    statuses.append(_brief("capital_flow", "资金流", capital))
    statuses.append(_brief("heatmap", "热力图", heatmap_result))
    board_status = _board_index_status(custom_board_indexes)
    if board_status:
        statuses.append(board_status)

    stock_rankings, industry_rankings = _heatmap_rankings_payload(heatmap)

    capital_data = capital.data
    if isinstance(capital_data, list):
        capital_data = capital_data[:10]

    try:
        risk_opportunity = get_or_calculate_market_risk_opportunity(
            indexes=indexes,
            breadth=risk_breadth,
            emotion_summary=emotion_summary,
            industry_changes=[item.change_pct for item in heatmap.industries],
            industries=[item.model_dump(mode="python") for item in heatmap.industries],
        )
    except Exception as exc:
        risk_opportunity = load_latest_market_risk_opportunity()
        if risk_opportunity is not None and risk_opportunity.method_version != RISK_OPPORTUNITY_METHOD_VERSION:
            risk_opportunity = None
        statuses.append(
            MarketMonitorDataStatus(
                data_id="market_risk_opportunity",
                name="风险机遇与仓位模型",
                status="缓存" if risk_opportunity else "不可用",
                source=RISK_OPPORTUNITY_METHOD_VERSION,
                message="实时计算失败，已回退最近快照。" if risk_opportunity else "实时计算失败且没有可用快照。",
                confidence="低",
                warnings=[str(exc)],
                error=str(exc),
            )
        )
    else:
        statuses.append(
            MarketMonitorDataStatus(
                data_id="market_risk_opportunity",
                name="风险机遇与仓位模型",
                status="可用" if risk_opportunity.data_coverage >= 0.80 else "部分可用",
                source=risk_opportunity.method_version,
                message=f"核心数据覆盖率 {risk_opportunity.data_coverage:.0%}，每5分钟更新一次。",
                updated_at=risk_opportunity.as_of,
                confidence=risk_opportunity.confidence,
                warnings=risk_opportunity.warnings,
            )
        )
    if risk_opportunity is not None:
        try:
            from .market_profit_loss import get_market_profit_loss_service

            latest_effects = get_market_profit_loss_service().estimate_intraday_effects(risk_breadth, datetime.now())
            latest_effects = align_previous_close_effects(latest_effects, datetime.now())
            if latest_effects.data_status == "盘中估算" and latest_effects != risk_opportunity.market_effects:
                risk_opportunity = risk_opportunity.model_copy(update={"market_effects": latest_effects})
        except Exception:
            pass

    return MarketMonitorOverview(
        updated_at=datetime.now(),
        indexes=indexes,
        custom_board_indexes=custom_board_indexes,
        breadth=breadth.data if isinstance(breadth.data, dict) else None,
        monthly_pass_line=get_monthly_market_pass_line(
            breadth.data if isinstance(breadth.data, dict) else None
        ),
        capital_flow=capital_data if capital_data not in ({}, []) else None,
        heatmap_summary=_heatmap_summary_payload(heatmap),
        emotion_summary=emotion_summary,
        stock_rankings=stock_rankings,
        industry_rankings=industry_rankings,
        data_status=statuses,
        risk_opportunity=risk_opportunity,
    )


def get_market_monitor_overview_fast() -> MarketMonitorOverview:
    return get_or_build("market_monitor_overview_fast", 10, _build_market_monitor_overview_fast)


def get_market_monitor_overview() -> MarketMonitorOverview:
    return get_or_build("market_monitor_overview", 5, _build_market_monitor_overview)
