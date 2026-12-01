from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .financial_filters import apply_consecutive_loss_filter
from .inputs import resolve_inputs
from .mainlines import identify_mainlines
from .market import classify_market
from .market_data import load_market_data
from .paths import OUT_DIR, REPO_ROOT
from .plans import build_trade_plans
from .renderer import render_markdown
from .stocks import rank_stocks_from_market_pool
from .top_risk import detect_top_risk


def build_decision_payload(target_date: str | None = None, fetch_missing: bool = True, target_mainline: str | None = None, allow_small_cap: bool = False) -> dict[str, Any]:
    inputs = resolve_inputs(target_date)
    market_data = load_market_data(inputs.target_date, fetch_missing=fetch_missing, allow_small_cap=allow_small_cap)
    all_mainlines = identify_mainlines(market_data, required_labels={target_mainline} if target_mainline else None)
    mainlines = [item for item in all_mainlines if not target_mainline or str(item.get("name") or "") == target_mainline]
    market = classify_market(market_data, all_mainlines, inputs.review_text)
    financial_filter = apply_consecutive_loss_filter(
        market_data,
        mainlines,
        inputs.target_date,
        fetch_missing=fetch_missing,
    )
    stocks = rank_stocks_from_market_pool(market_data, mainlines, market, target_mainline=target_mainline)
    risk = detect_top_risk(market, mainlines, market_data, inputs.review_text)
    plans = build_trade_plans(stocks, market, risk)
    return {
        "date": inputs.target_date,
        "source": {
            "review": str(inputs.review_path.relative_to(REPO_ROOT)),
            "premarket": str(inputs.premarket_path.relative_to(REPO_ROOT)) if inputs.premarket_path else None,
            "intraday_notes": [str(path.relative_to(REPO_ROOT)) for path in inputs.intraday_paths],
            "market_data": market_data.get("data_source"),
            "market_data_coverage": market_data.get("coverage"),
        },
        "selection_scope": {"target_mainline": target_mainline or "全部主线", "allow_small_cap": allow_small_cap},
        "market": market,
        "mainlines": mainlines,
        "stocks": stocks,
        "plans": plans,
        "top_risk": risk,
        "cycle_discipline": {
            "current_assumption": "2026-06-22 老蟹盘后观点：本轮逼空行情开始，主攻大科技及上下游。",
            "base_node": "2026-06-12 为第 55 个交易日",
            "emotion_watch": "7 月中旬若情绪接近 80，开始大幅降风险，只保留小仓位试错。",
            "variation_window": "7 月底附近关注第 88/89 个交易日变盘窗口，变盘线之前执行清仓规避风险纪律。",
            "validation": ["大科技主线持续扩散", "核心中军承接不破", "情绪仍低于买盘枯竭区", "炸板压力不快速恶化"],
            "failure": ["情绪提前接近 80", "核心高开低走且次日不修复", "炸板率快速抬升", "主线从科技扩散到后排弱补涨"],
        },
        "data_quality": {
            "market_pool_available": market_data.get("available"),
            "fetch_errors": market_data.get("fetch_errors", []),
            "financial_filter": financial_filter,
            "rule": "候选股只来自知兔市场池/本地市场池缓存；不从 review_stock_pool.xlsx、持仓复盘表或每日复盘表格生成候选；确认连续两年亏损的股票硬过滤排除。",
            "market_cap_rule": "本次按用户要求不限制市值" if allow_small_cap else "默认排除市值小于100亿",
        },
    }


def write_decision_outputs(payload: dict[str, Any]) -> dict[str, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target_date = payload["date"]
    json_path = OUT_DIR / f"{target_date}_main_uptrend_decision.json"
    md_path = OUT_DIR / f"{target_date}_main_uptrend_decision.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return {"markdown": md_path, "json": json_path}
