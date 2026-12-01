from __future__ import annotations

from typing import Any


def rank_stocks_from_market_pool(
    market_data: dict[str, Any],
    mainlines: list[dict[str, Any]],
    market: dict[str, Any],
    target_mainline: str | None = None,
) -> list[dict[str, Any]]:
    if not market_data.get("available") or not market.get("right_side"):
        return []

    mainline_index = {item["name"]: item for item in mainlines if item.get("role") in {"main_attack", "rotation"} or (target_mainline and str(item.get("name") or "") == target_mainline)}
    current = market_data.get("current") or {}
    is_reference = bool(market_data.get("is_reference"))
    reference_date = market_data.get("reference_date") or market_data.get("target_date")
    results: list[dict[str, Any]] = []
    for row in current.get("rows", []):
        if row.get("reject_reason"):
            continue
        labels = [label for label in row.get("labels", []) if label in mainline_index]
        if not labels:
            continue
        primary = max(labels, key=lambda label: mainline_index[label].get("strength", 0))
        setup = setup_for(row)
        score = selection_score(row, mainline_index[primary], market)
        grade = grade_for(score, row, market)
        if is_reference and grade == "A":
            grade = "B"
        role = role_for(row, mainline_index[primary])
        results.append(
            {
                "stock": row.get("stock") or "",
                "code": row.get("code") or "",
                "mainline": primary,
                "labels": labels,
                "role": role,
                "setup": setup,
                "selection_score": score,
                "grade": grade,
                "entry_trigger": entry_trigger_for(row, market),
                "risk_line": risk_line_for(row),
                "avoid_reason": avoid_reason_for(row, market),
                "reference_note": f"参考 {reference_date} 市场池，需用目标日盘中承接确认" if is_reference else "",
                "market_data": {
                    "pools": row.get("pools", []),
                    "pct": row.get("pct"),
                    "amount_yi": row.get("amount_yi"),
                    "turnover": row.get("turnover"),
                    "market_cap_yi": row.get("market_cap_yi"),
                    "limit_count": row.get("limit_count"),
                },
            }
        )
    return sorted(results, key=lambda item: item["selection_score"], reverse=True)[:15]


def selection_score(row: dict[str, Any], mainline: dict[str, Any], market: dict[str, Any]) -> int:
    pools = set(row.get("pools") or [])
    pct = float(row.get("pct") or 0)
    amount_yi = float(row.get("amount_yi") or 0)
    turnover = float(row.get("turnover") or 0)
    score = 10
    score += min(float(mainline.get("strength") or 0) * 0.22, 22)
    if "qsgc" in pools:
        score += 14
    if "ztgc" in pools:
        score += 4
    if "zbgc" in pools:
        score -= 25
    if 3.0 <= pct <= 8.8:
        score += 16
    elif 1.5 <= pct < 3.0:
        score += 8
    elif 8.8 < pct < 9.7:
        score += 6
    elif pct >= 9.7:
        score -= 10
    if amount_yi >= 80:
        score += 12
    elif amount_yi >= 30:
        score += 10
    elif amount_yi >= 10:
        score += 8
    elif amount_yi >= 3:
        score += 5
    if 4 <= turnover <= 15:
        score += 10
    elif 2 <= turnover <= 20:
        score += 5
    elif turnover > 28:
        score -= 8
    if float(row.get("market_cap_yi") or 0) >= 250:
        score += 4
    if market.get("trend_channel") == "right_side_squeeze":
        score += 6
    elif market.get("trend_channel") == "right_side_uptrend":
        score += 4
    return int(max(0, min(100, round(score))))


def grade_for(score: int, row: dict[str, Any], market: dict[str, Any]) -> str:
    pools = set(row.get("pools") or [])
    if market.get("market_stage") in {"avoid", "distribution", "data_insufficient"}:
        return "avoid"
    if "zbgc" in pools or float(row.get("pct") or 0) >= 9.7:
        return "C" if score >= 65 else "avoid"
    if score >= 78:
        return "A"
    if score >= 62:
        return "B"
    if score >= 48:
        return "C"
    return "avoid"


def role_for(row: dict[str, Any], mainline: dict[str, Any]) -> str:
    pools = set(row.get("pools") or [])
    amount_yi = float(row.get("amount_yi") or 0)
    if "ztgc" in pools and "qsgc" in pools:
        return "core_leader"
    if amount_yi >= 15 or float(row.get("market_cap_yi") or 0) >= 300:
        return "trend_anchor"
    if "qsgc" in pools:
        return "elastic_front" if mainline.get("phase") in {"confirm", "main-rise"} else "low_position_confirming"
    return "satellite"


def setup_for(row: dict[str, Any]) -> str:
    pools = set(row.get("pools") or [])
    pct = float(row.get("pct") or 0)
    if "zbgc" in pools:
        return "limit_break_risk"
    if "ztgc" in pools:
        return "limit_up_core"
    if "qsgc" in pools and 4.5 <= pct <= 8.8:
        return "right_side_trend_push"
    if "qsgc" in pools:
        return "trend_holding"
    return "watch_only"


def entry_trigger_for(row: dict[str, Any], market: dict[str, Any]) -> list[str]:
    if market.get("trend_channel") == "right_side_squeeze":
        return ["主线强势池继续扩容", "个股不追涨停，等分时承接或次日回踩不破"]
    return ["主线强势池维持", "个股放量但不滞涨，分时回踩均价线承接"]


def risk_line_for(row: dict[str, Any]) -> list[str]:
    if "zbgc" in set(row.get("pools") or []):
        return ["炸板日低点或次日无法反包"]
    return ["跌破分时均价线后不能收回", "跌出强势股池且所属主线同步收缩"]


def avoid_reason_for(row: dict[str, Any], market: dict[str, Any]) -> list[str]:
    reasons = []
    if market.get("market_stage") in {"avoid", "data_insufficient"}:
        reasons.append("市场门控不允许新开仓")
    if "zbgc" in set(row.get("pools") or []):
        reasons.append("炸板池风险")
    if float(row.get("pct") or 0) >= 9.7:
        reasons.append("接近涨停，追价不可执行")
    return reasons
