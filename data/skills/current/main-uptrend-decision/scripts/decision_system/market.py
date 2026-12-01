from __future__ import annotations

from typing import Any

from .text_tools import section


REVIEW_RISK_TERMS = ["单边下行", "跳水", "退潮", "破位", "弱修复", "分化", "炸板", "跌停", "兑现"]


def classify_market(market_data: dict[str, Any], mainlines: list[dict[str, Any]], review_text: str) -> dict[str, Any]:
    indexes = extract_index_lines(review_text)
    if not market_data.get("available"):
        return {
            "market_stage": "data_insufficient",
            "market_score": 0,
            "trend_channel": "unknown",
            "right_side": False,
            "risk_appetite": "low",
            "action_bias": "wait_data",
            "indexes": indexes,
            "evidence": [],
            "risk_points": ["缺少目标日强势股池/涨停股池/炸板股池数据，不从复盘持仓或股票池强行选股"],
            "invalidation": ["补齐市场池数据后重新判断"],
            "breadth": {},
            "data_status": market_data.get("coverage", {}),
        }

    current = market_data["current"]
    reference_date = market_data.get("reference_date") or market_data.get("target_date")
    is_reference = bool(market_data.get("is_reference"))
    rows = current.get("rows", [])
    pool_counts = current.get("pools", {})
    active_count = len(rows)
    qsgc_count = int(pool_counts.get("qsgc") or 0)
    limit_count = int(pool_counts.get("ztgc") or 0)
    bomb_count = int(pool_counts.get("zbgc") or 0)
    previous_active = [len(item.get("rows", [])) for item in market_data.get("snapshots", []) if item["date"] < reference_date and item.get("available")]
    previous_avg = sum(previous_active) / len(previous_active) if previous_active else 0.0
    active_delta = active_count - previous_avg
    bomb_ratio = bomb_count / max(limit_count + qsgc_count, 1)
    best_strength = max((item.get("strength", 0) for item in mainlines), default=0)
    review_risks = [term for term in REVIEW_RISK_TERMS if term in review_text[:2500]]

    breadth_score = min(active_count / 150 * 24, 24)
    limit_score = min(limit_count / 35 * 18, 18)
    qsgc_score = min(qsgc_count / 120 * 16, 16)
    slope_score = 12 if active_delta > 20 else (7 if active_delta > 0 else 0)
    mainline_score = min(best_strength / 100 * 24, 24)
    penalty = min(bomb_ratio * 35, 24) + min(len(review_risks) * 3, 15)
    score = int(max(0, min(100, round(20 + breadth_score + limit_score + qsgc_score + slope_score + mainline_score - penalty))))

    trend_channel = trend_channel_for(score, active_delta, limit_count, bomb_ratio, best_strength)
    stage, bias, appetite = stage_for(trend_channel, score)
    risk_points = []
    if bomb_ratio >= 0.45:
        risk_points.append(f"炸板压力偏高：炸板 {bomb_count}，涨停 {limit_count}，炸板/活跃比 {bomb_ratio:.2f}")
    if active_delta < 0:
        risk_points.append(f"活跃池较近期均值收缩：当前 {active_count}，近期均值 {previous_avg:.1f}")
    if trend_channel == "left_side_downtrend":
        risk_points.append("左侧下跌通道中，不适合激进开仓；激进者也只能等右侧重新转强")

    evidence = [
        f"活跃池 {active_count}，强势池 {qsgc_count}，涨停池 {limit_count}，炸板池 {bomb_count}",
        f"最佳主线强度 {best_strength}，活跃池较近期均值变化 {active_delta:.1f}",
    ]
    if is_reference:
        evidence.insert(0, f"目标日市场池缺失，使用 {reference_date} 已确认市场池作为今日参考基准")
    return {
        "market_stage": stage,
        "market_score": score,
        "trend_channel": trend_channel,
        "right_side": trend_channel in {"right_side_squeeze", "right_side_uptrend"},
        "risk_appetite": appetite,
        "action_bias": bias,
        "indexes": indexes,
        "evidence": evidence,
        "risk_points": risk_points,
        "invalidation": ["活跃池连续收缩", "炸板率继续抬升", "最强主线跌破强势池连续性"],
        "breadth": {
            "active_count": active_count,
            "strong_pool_count": qsgc_count,
            "limit_up_count": limit_count,
            "bomb_count": bomb_count,
            "bomb_ratio": round(bomb_ratio, 4),
            "active_delta_vs_recent_avg": round(active_delta, 2),
            "best_mainline_strength": best_strength,
            "reference_date": reference_date,
            "is_reference": is_reference,
        },
        "data_status": market_data.get("coverage", {}),
    }


def trend_channel_for(score: int, active_delta: float, limit_count: int, bomb_ratio: float, best_strength: int) -> str:
    if score >= 78 and active_delta >= 0 and limit_count >= 25 and bomb_ratio <= 0.35 and best_strength >= 70:
        return "right_side_squeeze"
    if score >= 65 and limit_count >= 14 and bomb_ratio <= 0.5 and best_strength >= 55:
        return "right_side_uptrend"
    if bomb_ratio >= 0.65 and score < 62:
        return "topping"
    if score < 45 or (active_delta < -25 and limit_count < 10):
        return "left_side_downtrend"
    return "range_repair"


def stage_for(trend_channel: str, score: int) -> tuple[str, str, str]:
    if trend_channel == "right_side_squeeze":
        return "main_uptrend", "mainline_attack", "high"
    if trend_channel == "right_side_uptrend":
        return ("main_uptrend" if score >= 75 else "early_uptrend", "light_trial", "medium")
    if trend_channel == "topping":
        return "late_cycle", "reduce", "low"
    if trend_channel == "left_side_downtrend":
        return "avoid", "reduce", "low"
    return "repair", "observe", "low"


def extract_index_lines(review_text: str) -> list[str]:
    market_text = section(review_text, "市场趋势")
    indexes = []
    for line in market_text.splitlines():
        clean = line.strip("- ").strip()
        if clean.startswith(("上证指数", "深证成指", "创业板指", "科创50")):
            indexes.append(clean)
    return indexes
