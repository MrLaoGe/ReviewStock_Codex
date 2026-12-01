from __future__ import annotations

from typing import Any


def _position_mode(stock: dict[str, Any], market: dict[str, Any], risk: dict[str, Any]) -> str:
    if risk["top_risk_level"] in ("reduce", "exit"):
        return "reduce_only" if stock["grade"] != "avoid" else "no_trade"
    if not market.get("right_side"):
        return "no_trade"
    if stock["grade"] == "avoid":
        return "no_trade"
    if stock["grade"] == "A":
        return "standard" if market["market_stage"] == "main_uptrend" else "light_trial"
    if stock["grade"] == "B":
        return "light_trial"
    return "watch"


def build_trade_plans(stocks: list[dict[str, Any]], market: dict[str, Any], risk: dict[str, Any]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    for stock in stocks[:10]:
        mode = _position_mode(stock, market, risk)
        if mode == "reduce_only":
            failure_action = "反抽减压，跌破风险线后重置模型"
        elif mode == "no_trade":
            failure_action = "保持观察，等风险解除后重新建模"
        else:
            failure_action = "跌破风险线或主线退潮时降级/退出/重置模型"
        plans.append(
            {
                "stock": stock["stock"],
                "code": stock["code"],
                "setup": stock["setup"],
                "observation_zone": "主线强势股池延续、个股分时承接位、前高/箱体上沿压力区",
                "entry_trigger": stock["entry_trigger"],
                "confirmation": ["所属主线强势池不收缩", "放量不滞涨", "收盘站稳关键位"],
                "risk_line": stock["risk_line"],
                "target_zone_1": "前高、涨停价附近或箱体上沿压力区",
                "target_zone_2": "主线继续扩散后的趋势延伸区，需用次日市场池复核",
                "position_mode": mode,
                "holding_assumption": "swing",
                "failure_action": failure_action,
            }
        )
    return plans
