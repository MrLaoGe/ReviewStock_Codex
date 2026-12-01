from __future__ import annotations

from typing import Any


RISK_TERMS = ["高开低走", "放量滞涨", "炸板", "退潮", "分化", "破位", "兑现", "后排"]


def detect_top_risk(market: dict[str, Any], mainlines: list[dict[str, Any]], market_data: dict[str, Any], review_text: str) -> dict[str, Any]:
    hits = [term for term in RISK_TERMS if term in review_text]
    level = "normal"
    action = "hold"
    reasons = hits[:8]

    if market.get("market_stage") == "data_insufficient":
        return {
            "top_risk_level": "unknown",
            "reason": ["市场池数据不足，无法判断是否见顶，只能暂停选股"],
            "affected_mainlines": [],
            "affected_stocks": [],
            "required_action": "wait_data",
            "avoid_sectors": [],
        }

    breadth = market.get("breadth") or {}
    bomb_ratio = float(breadth.get("bomb_ratio") or 0)
    active_delta = float(breadth.get("active_delta_vs_recent_avg") or 0)
    if market.get("trend_channel") == "left_side_downtrend":
        level = "exit"
        action = "exit_or_reset"
        reasons.append("市场进入左侧走弱/下跌通道")
    elif market.get("trend_channel") == "topping" or bomb_ratio >= 0.55:
        level = "reduce"
        action = "reduce_on_rebound"
        reasons.append("炸板率抬升，出现见顶压力")
    elif market.get("trend_channel") == "right_side_squeeze" and bomb_ratio <= 0.35 and active_delta >= 0:
        level = "normal"
        action = "hold"
        reasons = []
    elif len(hits) >= 3 or active_delta < -20 or any(item.get("phase") in ("divergence", "late") for item in mainlines):
        level = "caution"
        action = "stop_adding"
        if active_delta < -20:
            reasons.append("活跃池明显收缩")

    return {
        "top_risk_level": level,
        "reason": reasons,
        "affected_mainlines": [item["name"] for item in mainlines if item.get("phase") in ("divergence", "late", "fade")],
        "affected_stocks": [],
        "required_action": action,
        "avoid_sectors": avoid_sectors(mainlines),
    }


def avoid_sectors(mainlines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in mainlines:
        if item.get("phase") in {"late", "fade", "divergence"} or item.get("bomb_count", 0) > item.get("limit_up_count", 0):
            out.append(
                {
                    "name": item["name"],
                    "reason": "主线分歧/炸板/收缩压力，需要规避后排追高",
                    "strength": item.get("strength"),
                }
            )
    return out[:8]
