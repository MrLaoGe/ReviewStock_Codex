from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def jq_code(code: str) -> str:
    text = str(code).strip().upper()
    if "." in text and len(text.split(".", 1)[0]) == 6:
        return text
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) != 6:
        raise ValueError(f"Invalid A-share code: {code}")
    suffix = "XSHG" if digits.startswith("6") else "XSHE"
    return f"{digits}.{suffix}"


def normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    out = dict(spec)
    out.setdefault("strategy_name", "tail_close_overnight")
    out.setdefault("model_node", "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold")
    out.setdefault("benchmark", "000300.XSHG")
    out.setdefault("max_candidates", 10)
    out.setdefault("safe_weight", 0.55)
    out.setdefault("attack_weight", 0.45)
    signals_by_date: dict[str, list[dict[str, Any]]] = {}
    for date, rows in (out.get("signals_by_date") or {}).items():
        normalized_rows = []
        for row in rows or []:
            item = dict(row)
            item["code"] = jq_code(str(item.get("code") or item.get("security") or ""))
            item.setdefault("name", item["code"])
            item.setdefault("buy_factor", 0)
            item.setdefault("safe_weight", out["safe_weight"])
            item.setdefault("attack_weight", out["attack_weight"])
            normalized_rows.append(item)
        signals_by_date[str(date)] = normalized_rows[: int(out["max_candidates"])]
    out["signals_by_date"] = signals_by_date
    return out


def py_literal(value: Any) -> str:
    return repr(value).replace("True", "True").replace("False", "False").replace("None", "None")


def render_strategy(spec: dict[str, Any], source: str) -> str:
    signals = py_literal(spec["signals_by_date"])
    model_node = spec["model_node"]
    benchmark = spec["benchmark"]
    safe_weight = float(spec["safe_weight"])
    attack_weight = float(spec["attack_weight"])
    strategy_name = spec["strategy_name"]
    return f'''# -*- coding: utf-8 -*-
# Generated for JoinQuant.
# Strategy: {strategy_name}
# Model node: {model_node}
# Source signal spec: {source}
#
# Notes:
# - This is a static-signal replay adapter for Codex-generated signals.
# - It does not call local Zhitu APIs or token.json.
# - Conservative/aggressive sleeves are tracked in g.open_sleeves for accounting.

from __future__ import division
import jqdata


MODEL_SIGNALS = {signals}


def initialize(context):
    g.model_node = "{model_node}"
    g.safe_weight = {safe_weight:.6f}
    g.attack_weight = {attack_weight:.6f}
    g.signals_by_date = MODEL_SIGNALS
    g.open_sleeves = {{}}

    set_benchmark("{benchmark}")
    set_option('use_real_price', True)
    set_order_cost(OrderCost(
        open_tax=0,
        close_tax=0.001,
        open_commission=0.0003,
        close_commission=0.0003,
        close_today_commission=0,
        min_commission=5
    ), type='stock')
    set_slippage(PriceRelatedSlippage(0.002))
    log.set_level('order', 'error')

    run_daily(open_sell, time='09:30')
    run_daily(tail_buy, time='14:50')
    run_daily(aggressive_tail_sell, time='14:50')


def today_key(context):
    return context.current_dt.strftime('%Y-%m-%d')


def current_price(security):
    cur = get_current_data()[security]
    price = getattr(cur, 'last_price', None)
    if price is None or price != price:
        hist = attribute_history(security, 1, '1m', ['close'], df=False)
        price = hist['close'][-1]
    return price


def is_unbuyable(security):
    cur = get_current_data()[security]
    if getattr(cur, 'paused', False):
        return True
    if getattr(cur, 'is_st', False):
        return True
    price = current_price(security)
    high_limit = getattr(cur, 'high_limit', None)
    if high_limit is not None and high_limit == high_limit and price >= high_limit * 0.997:
        return True
    return False


def round_lot(value):
    amount = int(value / 100) * 100
    return max(amount, 0)


def tail_buy(context):
    date_key = today_key(context)
    signals = g.signals_by_date.get(date_key, [])
    if not signals:
        log.info('No Codex tail-close signal for %s', date_key)
        return

    cash = context.portfolio.available_cash
    if cash <= 0:
        log.info('No available cash for tail buy')
        return

    per_candidate_cash = cash / max(len(signals), 1)
    for row in signals:
        security = row['code']
        if security in context.portfolio.positions and context.portfolio.positions[security].total_amount > 0:
            log.info('Skip existing position %s', security)
            continue
        if is_unbuyable(security):
            log.info('Skip unbuyable security %s', security)
            continue

        price = current_price(security)
        safe_value = per_candidate_cash * float(row.get('safe_weight', g.safe_weight))
        attack_value = per_candidate_cash * float(row.get('attack_weight', g.attack_weight))
        total_value = safe_value + attack_value
        planned_amount = round_lot(total_value / price)
        if planned_amount <= 0:
            log.info('Planned amount too small for %s', security)
            continue

        order_value(security, total_value)
        safe_amount = round_lot(planned_amount * float(row.get('safe_weight', g.safe_weight)))
        attack_amount = max(planned_amount - safe_amount, 0)
        g.open_sleeves[security] = {{
            'buy_date': date_key,
            'buy_ref': price,
            'safe_amount': safe_amount,
            'attack_amount': attack_amount,
            'name': row.get('name', security),
            'buy_factor': row.get('buy_factor', 0),
        }}
        log.info('Tail buy signal %s amount=%s ref=%.3f safe=%s attack=%s',
                 security, planned_amount, price, safe_amount, attack_amount)
        record(tail_buy_count=len(g.open_sleeves))


def open_sell(context):
    for security in list(g.open_sleeves.keys()):
        plan = g.open_sleeves[security]
        pos = context.portfolio.positions[security]
        price = current_price(security)
        cur = get_current_data()[security]
        high_limit = getattr(cur, 'high_limit', None)
        at_limit_up = high_limit is not None and high_limit == high_limit and price >= high_limit * 0.997

        if at_limit_up:
            log.info('Limit-up hold %s at open', security)
            continue

        sold_safe = sell_amount_with_context(context, security, plan.get('safe_amount', 0), 'safe_open_sell')
        plan['safe_amount'] = max(int(plan.get('safe_amount', 0)) - sold_safe, 0)

        if price > float(plan.get('buy_ref', 0)):
            sold_attack = sell_amount_with_context(context, security, plan.get('attack_amount', 0), 'attack_gap_open_sell')
            plan['attack_amount'] = max(int(plan.get('attack_amount', 0)) - sold_attack, 0)
        else:
            log.info('Aggressive sleeve hold to tail %s price=%.3f buy_ref=%.3f',
                     security, price, float(plan.get('buy_ref', 0)))

        cleanup_plan(security)


def aggressive_tail_sell(context):
    for security in list(g.open_sleeves.keys()):
        plan = g.open_sleeves[security]
        if plan.get('buy_date') == today_key(context):
            continue
        amount = int(plan.get('attack_amount', 0))
        if amount <= 0:
            cleanup_plan(security)
            continue
        sold = sell_amount_with_context(context, security, amount, 'attack_tail_sell')
        plan['attack_amount'] = max(amount - sold, 0)
        cleanup_plan(security)


def sell_amount_with_context(context, security, amount, reason):
    if amount <= 0:
        return 0
    if security not in context.portfolio.positions:
        return 0
    pos = context.portfolio.positions[security]
    closeable = int(pos.closeable_amount)
    real_amount = min(int(amount), closeable)
    if real_amount <= 0:
        log.info('No closeable amount for %s reason=%s', security, reason)
        return 0
    order(security, -real_amount)
    log.info('Sell %s amount=%s reason=%s', security, real_amount, reason)
    return real_amount


def cleanup_plan(security):
    plan = g.open_sleeves.get(security)
    if not plan:
        return
    if int(plan.get('safe_amount', 0)) <= 0 and int(plan.get('attack_amount', 0)) <= 0:
        del g.open_sleeves[security]
'''


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a JoinQuant strategy from Codex signal JSON.")
    parser.add_argument("--spec", required=True, help="JSON spec using references/codex-to-joinquant.md schema")
    parser.add_argument("--output", required=True, help="Output .py path")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    spec = normalize_spec(json.loads(spec_path.read_text(encoding="utf-8-sig")))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_strategy(spec, str(spec_path)), encoding="utf-8")
    print(json.dumps({"output": str(output), "dates": sorted(spec["signals_by_date"].keys())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
