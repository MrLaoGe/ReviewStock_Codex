from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean
from typing import Any, Iterable

from .constants import MIN_VALID_STOCK_SOURCES, MIN_VALID_THREADS

SCORE_FIELDS = ("newbie_score", "greed_score", "fear_score", "buy_intent", "sell_intent")


def clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, float(value)))


def blend_scores(rule: dict[str, Any], llm: dict[str, Any] | None) -> dict[str, Any]:
    result = dict(rule)
    usable = bool(llm and float(llm.get("confidence") or 0) >= 0.7)
    for field in SCORE_FIELDS:
        rule_value = float(rule.get(field) or 0)
        llm_value = float((llm or {}).get(field) or 0)
        result[field] = round(clamp(rule_value * 0.4 + llm_value * 0.6), 2) if usable else round(clamp(rule_value), 2)
    result["sentiment_extreme"] = max(result["greed_score"], result["fear_score"])
    result["analysis_source"] = "rule_llm" if usable else "rule"
    result["llm_used"] = usable
    return result


def comment_weight(valid_comment_count: int) -> float:
    count = max(0, int(valid_comment_count or 0))
    if count == 0:
        return 0.0
    return min(0.3, 0.3 * math.log1p(count) / math.log(101))


def merge_thread(post: dict[str, Any], comments: list[dict[str, Any]]) -> dict[str, Any]:
    valid_comments = [item for item in comments if not item.get("is_spam") and float(item.get("behavior_weight", 1)) > 0]
    weight = comment_weight(len(valid_comments))
    result = dict(post)
    if valid_comments:
        for field in SCORE_FIELDS:
            comment_average = mean(float(item.get(field) or 0) for item in valid_comments)
            result[field] = round(float(post.get(field) or 0) * (1 - weight) + comment_average * weight, 2)
    result["sentiment_extreme"] = max(float(result.get("greed_score") or 0), float(result.get("fear_score") or 0))
    result["comment_weight"] = round(weight, 4)
    result["valid_comment_count"] = len(valid_comments)
    result["llm_used"] = bool(post.get("llm_used")) or any(bool(item.get("llm_used")) for item in valid_comments)
    return result


def percentile_rank(value: float, baseline: Iterable[float]) -> float:
    values = sorted(float(item) for item in baseline if item is not None)
    if not values:
        return 50.0 if value > 0 else 0.0
    below = sum(item < value for item in values)
    equal = sum(item == value for item in values)
    return round(clamp((below + equal * 0.5) / len(values) * 100), 2)


def acceleration_score(current: dict[str, float], previous: dict[str, float]) -> float:
    growth: list[float] = []
    for key in ("posts", "comments", "participants"):
        now_value = float(current.get(key) or 0)
        before = float(previous.get(key) or 0)
        growth.append((now_value - before) / max(before, 1.0))
    return round(clamp(50 + 50 * math.tanh(mean(growth) / 2)), 2)


def _weighted_average(rows: list[dict[str, Any]], field: str, weight_field: str = "behavior_weight") -> float:
    weighted = [(float(row.get(field) or 0), max(0.0, float(row.get(weight_field, 1) or 0))) for row in rows]
    denominator = sum(weight for _value, weight in weighted)
    if denominator <= 0:
        return 0.0
    return sum(value * weight for value, weight in weighted) / denominator


def behavior_indices(threads: list[dict[str, Any]]) -> dict[str, float | int]:
    valid = [row for row in threads if not row.get("is_spam") and float(row.get("behavior_weight", 1)) > 0]
    newbie = [row for row in valid if float(row.get("newbie_score") or 0) >= 20]
    pure = [row for row in valid if float(row.get("newbie_score") or 0) >= 50]
    newbie_ratio = len(newbie) / len(valid) * 100 if valid else 0.0
    newbie_strength = _weighted_average(newbie, "newbie_score") if newbie else 0.0
    extreme = _weighted_average(newbie, "sentiment_extreme") if newbie else 0.0
    pure_ratio = len(pure) / len(newbie) * 100 if newbie else 0.0
    mom_index = newbie_ratio * 0.40 + newbie_strength * 0.25 + extreme * 0.20 + pure_ratio * 0.15

    buy = [row for row in newbie if float(row.get("buy_intent") or 0) > float(row.get("sell_intent") or 0)]
    sell = [row for row in newbie if float(row.get("sell_intent") or 0) > float(row.get("buy_intent") or 0)]
    buy_ratio = len(buy) / len(newbie) * 100 if newbie else 0.0
    sell_ratio = len(sell) / len(newbie) * 100 if newbie else 0.0
    buy_score = buy_ratio * 0.50 + (_weighted_average(buy, "newbie_score") if buy else 0) * 0.30 + (_weighted_average(buy, "buy_intent") if buy else 0) * 0.20
    sell_score = sell_ratio * 0.50 + (_weighted_average(sell, "newbie_score") if sell else 0) * 0.30 + (_weighted_average(sell, "sell_intent") if sell else 0) * 0.20
    return {
        "sample_count": len(valid),
        "newbie_count": len(newbie),
        "pure_newbie_count": len(pure),
        "newbie_ratio": round(newbie_ratio, 2),
        "newbie_strength": round(newbie_strength, 2),
        "sentiment_extreme": round(extreme, 2),
        "pure_newbie_ratio": round(pure_ratio, 2),
        "mom_index": round(clamp(mom_index), 2),
        "buy_index": round(clamp(buy_score), 2),
        "sell_index": round(clamp(sell_score), 2),
        "greed_index": round(clamp(_weighted_average(newbie, "greed_score") if newbie else 0), 2),
        "fear_index": round(clamp(_weighted_average(newbie, "fear_score") if newbie else 0), 2),
    }


def aggregate_sources(source_rows: dict[str, dict[str, Any]], source_types: dict[str, str]) -> dict[str, Any]:
    board_keys = [key for key, value in source_types.items() if value == "board" and key in source_rows]
    stock_keys = [key for key, value in source_types.items() if value == "stock" and key in source_rows]
    board_valid = [key for key in board_keys if int(source_rows[key].get("sample_count") or 0) > 0]
    stock_valid = [key for key in stock_keys if int(source_rows[key].get("sample_count") or 0) > 0]
    available: list[tuple[str, float]] = []
    if board_valid:
        available.append((board_valid[0], 0.4))
    if stock_valid:
        each = 0.6 / len(stock_valid)
        available.extend((key, each) for key in stock_valid)
    weight_total = sum(weight for _key, weight in available)
    output: dict[str, Any] = {}
    for field in ("mom_index", "buy_index", "sell_index", "greed_index", "fear_index"):
        output[field] = round(sum(float(source_rows[key].get(field) or 0) * weight for key, weight in available) / weight_total, 2) if weight_total else 0.0
    output["sample_count"] = sum(int(row.get("sample_count") or 0) for row in source_rows.values())
    output["valid_board_sources"] = len(board_valid)
    output["valid_stock_sources"] = len(stock_valid)
    output["coverage"] = round((len(board_valid) + len(stock_valid)) / max(1, len(board_keys) + len(stock_keys)), 4)
    output["source_ready"] = bool(board_valid and len(stock_valid) >= MIN_VALID_STOCK_SOURCES)
    output["sample_ready"] = output["sample_count"] >= MIN_VALID_THREADS
    output["data_status"] = "ready" if output["source_ready"] and output["sample_ready"] else "insufficient"
    return output


def propagation_breadth(active_sources: int, total_sources: int, participant_score: float, cross_source_cluster_ratio: float) -> float:
    source_coverage = active_sources / max(1, total_sources) * 100
    return round(clamp(source_coverage * 0.45 + participant_score * 0.35 + clamp(cross_source_cluster_ratio * 100) * 0.20), 2)


def comprehensive_heat(discussion: float, propagation: float, mom_index: float, resonance: float, acceleration: float) -> float:
    return round(clamp(discussion * 0.35 + propagation * 0.25 + mom_index * 0.20 + resonance * 0.10 + acceleration * 0.10), 2)


def cross_source_cluster_ratio(rows: list[dict[str, Any]]) -> float:
    clusters: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        key = str(row.get("near_text_key") or "")
        source = str(row.get("source_id") or "")
        if key and source:
            clusters[key].add(source)
    if not clusters:
        return 0.0
    spread = sum(1 for sources in clusters.values() if len(sources) >= 2)
    return spread / len(clusters)
