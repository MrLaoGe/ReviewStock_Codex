from __future__ import annotations

import argparse
import importlib.util
import json
import time
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


INITIAL_CAPITAL = 1_000_000.0
COMMISSION_RATE = 0.000086
STAMP_DUTY_RATE = 0.0005
BUY_TIME = "14:55-15:00 收盘价近似"
SELL_TIME = "09:30 开盘价近似"
HOLD_SELL_TIME = "封板打开后次日09:30或区间末开盘价近似"
CORE_PICK_COUNT = 3


def load_month_module() -> Any:
    script = Path(__file__).resolve().with_name("backtest_tail_close_month.py")
    spec = importlib.util.spec_from_file_location("tail_close_month", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load month backtest module: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = load_month_module()
REPO_ROOT = M.REPO_ROOT


def output_name(start: str, end: str) -> str:
    return f"tail_close_overnight_capital_backtest_{M.display_date(start)}_{M.display_date(end)}.xlsx"


def pick_for_date(
    date: str,
    rows: list[dict[str, Any]],
    mainline_history: dict[str, list[str]],
    month_dates: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any], list[str], list[dict[str, Any]]]:
    mainlines = mainline_history[date]
    visible_history, visible_dates = M.visible_history_for_date(date, mainline_history, month_dates)
    stats = M.mainline_stats(rows, date, mainlines, visible_history, visible_dates)
    gate = M.market_gate(rows, stats)
    graded = M.grade_rows(rows, stats, gate)
    tradeable_rows = [row for row in graded if M.can_pick(row, gate)]
    picks = tradeable_rows[: M.dynamic_pick_limit(gate, tradeable_rows)]
    return picks, gate, mainlines, graded


def trading_dates(start: str, end: str) -> tuple[list[str], list[str], str]:
    month_dates = M.fetch_index_dates(start, end)
    if not month_dates:
        raise RuntimeError("No trading dates returned")
    history_end = M.next_month_buffer(end)
    all_trade_dates = M.fetch_index_dates(start, history_end)
    if len(all_trade_dates) <= len(month_dates):
        all_trade_dates = month_dates
    return month_dates, all_trade_dates, history_end


def round_lot_quantity(cash: float, price: float) -> int:
    if price <= 0:
        return 0
    return int(cash // (price * 100)) * 100


def satellite_capital_share(gate: dict[str, Any], pick_count: int) -> float:
    if pick_count <= CORE_PICK_COUNT:
        return 0.0
    score = float(gate.get("score") or 0)
    best_strength = float(gate.get("best_mainline_strength") or 0)
    trend_state = gate.get("trend_state") or "normal"
    if trend_state == "main_uptrend" and score >= 0.86 and best_strength >= 0.62 and pick_count >= 8:
        return 0.30
    if trend_state == "main_uptrend" and score >= 0.82 and best_strength >= 0.58:
        return 0.22
    if trend_state == "constructive" and score >= 0.76 and best_strength >= 0.52:
        return 0.18
    return 0.12


def allocation_plan(picks: list[dict[str, Any]], capital: float, gate: dict[str, Any]) -> list[float]:
    if not picks:
        return []
    pick_count = len(picks)
    if pick_count <= CORE_PICK_COUNT:
        return [capital / pick_count for _ in picks]
    core_count = min(CORE_PICK_COUNT, pick_count)
    satellite_count = pick_count - core_count
    satellite_share = satellite_capital_share(gate, pick_count)
    core_share = 1.0 - satellite_share
    core_allocation = capital * core_share / core_count
    satellite_allocation = capital * satellite_share / satellite_count
    return [core_allocation] * core_count + [satellite_allocation] * satellite_count


def is_limit_up_unbuyable(pick: dict[str, Any], buy_price: float, date_row: dict[str, Any]) -> bool:
    pools = set(pick.get("pools") or [])
    if "ztgc" in pools:
        return True
    pct = float(pick.get("pct") or 0)
    high = float(date_row.get("high") or 0)
    if pct >= 9.7 and high > 0 and buy_price >= high * 0.995:
        return True
    return False


def is_limit_up_day(row: dict[str, Any], previous_row: dict[str, Any] | None = None) -> bool:
    close_price = float(row.get("close") or 0)
    high = float(row.get("high") or 0)
    if close_price <= 0 or high <= 0:
        return False
    if close_price < high * 0.995:
        return False
    if previous_row:
        previous_close = float(previous_row.get("close") or 0)
        if previous_close > 0:
            return close_price >= previous_close * 1.097
    open_price = float(row.get("open") or 0)
    low = float(row.get("low") or 0)
    return open_price > 0 and low > 0 and abs(open_price - close_price) / close_price <= 0.003 and abs(low - close_price) / close_price <= 0.003


def previous_trade_date(all_trade_dates: list[str], date: str) -> str | None:
    prior = [item for item in all_trade_dates if item < date]
    return prior[-1] if prior else None


def resolve_sell_after_limit_hold(
    rows_by_date: dict[str, dict[str, Any]],
    all_trade_dates: list[str],
    first_sell_date: str,
    history_end: str,
) -> tuple[str, str, float, int, str]:
    hold_days = 0
    for date in [item for item in all_trade_dates if item >= first_sell_date and item <= history_end]:
        row = rows_by_date.get(date)
        if row is None:
            continue
        prior_date = previous_trade_date(all_trade_dates, date)
        previous_row = rows_by_date.get(prior_date) if prior_date else None
        if is_limit_up_day(row, previous_row):
            hold_days += 1
            continue
        sell_price = float(row["open"])
        if hold_days:
            return date, HOLD_SELL_TIME, sell_price, hold_days, "次日封板续持，开板日早盘卖出"
        return date, SELL_TIME, sell_price, hold_days, "次日早盘卖出"
    row = rows_by_date.get(history_end)
    if row is not None:
        return history_end, HOLD_SELL_TIME, float(row["open"]), hold_days, "区间末仍封板，按区间末开盘价近似卖出"
    return first_sell_date, SELL_TIME, 0.0, hold_days, "缺少续持卖出K线"


def empty_candidate_record(
    date: str,
    sell_date: str,
    pick: dict[str, Any],
    gate: dict[str, Any],
    allocation: float,
    status: str,
    reason: str,
    buy_price: float | None = None,
    sell_price: float | None = None,
    actual_sell_date: str | None = None,
    sell_time: str | None = None,
    hold_days: int = 0,
    exit_rule: str = "",
) -> dict[str, Any]:
    return {
        "status": status,
        "skip_reason": reason,
        "buy_date": date,
        "buy_time": BUY_TIME,
        "sell_date": actual_sell_date or sell_date,
        "sell_time": sell_time or SELL_TIME,
        "planned_sell_date": sell_date,
        "hold_days": hold_days,
        "exit_rule": exit_rule,
        "stock": pick.get("name"),
        "code": pick.get("code"),
        "industry": pick.get("industry"),
        "market_gate": gate.get("state"),
        "gate_score": gate.get("score"),
        "grade": pick.get("grade"),
        "buy_factor": pick.get("buy_factor"),
        "market_cap_yi": round(float(pick.get("market_cap_yi") or 0), 2),
        "day_pct": pick.get("pct"),
        "turnover": pick.get("turnover"),
        "mainline_strength": pick.get("mainline_strength"),
        "lifecycle_days": pick.get("lifecycle_days"),
        "fibonacci_caution": "是" if pick.get("fibonacci_caution") else "否",
        "limit_break_risk": "是" if pick.get("limit_break_risk") else "否",
        "final_setup": "是" if pick.get("final_setup") else "否",
        "allocated_cash": allocation,
        "buy_price": buy_price,
        "quantity": 0,
        "buy_amount": 0.0,
        "buy_commission": 0.0,
        "buy_total_cost": 0.0,
        "sell_price": sell_price,
        "sell_amount": 0.0,
        "sell_commission": 0.0,
        "stamp_duty": 0.0,
        "gross_profit": 0.0,
        "net_profit": 0.0,
        "return_pct": 0.0,
        "capital_before_day": None,
        "cash_after_buy": None,
        "capital_after_sell": None,
        "cumulative_return_pct": None,
        "pools": "、".join(sorted(set(pick.get("pools") or []))),
    }


def run_backtest(start: str, end: str, initial_capital: float, commission_rate: float, stamp_duty_rate: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    month_dates, all_trade_dates, history_end = trading_dates(start, end)
    all_rows: dict[str, list[dict[str, Any]]] = {}
    mainline_history: dict[str, list[str]] = {}
    for date in month_dates:
        rows, _rejects = M.normalize_pool_rows(date)
        all_rows[date] = rows
        mainline_history[date] = M.infer_mainline_industries(rows)
        time.sleep(0.02)

    cash = initial_capital
    locked_cash: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    kline_cache: dict[str, list[dict[str, Any]]] = {}

    for date in month_dates:
        released_today = [item for item in locked_cash if item["sell_date"] == date]
        for item in released_today:
            cash += item["sell_net"]
            item["record"]["capital_after_sell"] = cash
            item["record"]["cumulative_return_pct"] = (cash / initial_capital - 1) * 100
        locked_cash = [item for item in locked_cash if item["sell_date"] != date]
        next_candidates = [item for item in all_trade_dates if item > date]
        if not next_candidates:
            continue
        sell_date = next_candidates[0]
        start_capital = cash
        picks, gate, mainlines, graded = pick_for_date(date, all_rows[date], mainline_history, month_dates)
        allocations = allocation_plan(picks, start_capital, gate)
        allocation = sum(allocations) / len(allocations) if allocations else 0.0
        executed: list[dict[str, Any]] = []
        skipped: list[str] = []

        for pick, allocation in zip(picks, allocations):
            code = pick["code"]
            if code not in kline_cache:
                kline_cache[code] = M.fetch_kline(code, start, history_end)
                time.sleep(0.03)
            rows_by_date = {row["date"]: row for row in kline_cache[code]}
            if date not in rows_by_date or sell_date not in rows_by_date:
                reason = "缺少买卖日K线"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(empty_candidate_record(date, sell_date, pick, gate, allocation, "跳过", reason))
                continue
            buy_row = rows_by_date[date]
            buy_price = float(buy_row["close"])
            actual_sell_date, sell_time, sell_price, hold_days, exit_rule = resolve_sell_after_limit_hold(rows_by_date, all_trade_dates, sell_date, history_end)
            if sell_price <= 0:
                reason = "缺少续持卖出K线"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(empty_candidate_record(date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, None, actual_sell_date, sell_time, hold_days, exit_rule))
                continue
            if is_limit_up_unbuyable(pick, buy_price, buy_row):
                reason = "涨停不可买入"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(empty_candidate_record(date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule))
                continue
            quantity = round_lot_quantity(allocation / (1 + commission_rate), buy_price)
            if quantity <= 0:
                reason = "分配资金不足一手"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(empty_candidate_record(date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule))
                continue
            buy_amount = quantity * buy_price
            buy_commission = buy_amount * commission_rate
            buy_total_cost = buy_amount + buy_commission
            sell_amount = quantity * sell_price
            sell_commission = sell_amount * commission_rate
            stamp_duty = sell_amount * stamp_duty_rate
            gross_profit = sell_amount - buy_amount
            net_profit = sell_amount - sell_commission - stamp_duty - buy_total_cost
            record = empty_candidate_record(date, sell_date, pick, gate, allocation, "成交", "", buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule)
            record.update(
                {
                    "quantity": quantity,
                    "buy_amount": buy_amount,
                    "buy_commission": buy_commission,
                    "buy_total_cost": buy_total_cost,
                    "sell_amount": sell_amount,
                    "sell_commission": sell_commission,
                    "stamp_duty": stamp_duty,
                    "gross_profit": gross_profit,
                    "net_profit": net_profit,
                    "return_pct": net_profit / buy_total_cost * 100 if buy_total_cost else 0.0,
                }
            )
            executed.append(record)
            candidates.append(record)

        total_buy_cost = sum(item["buy_total_cost"] for item in executed)
        cash_after_buy = start_capital - total_buy_cost
        same_day_settled = [item for item in executed if item["sell_date"] == sell_date]
        deferred_settled = [item for item in executed if item["sell_date"] != sell_date]
        for item in deferred_settled:
            locked_cash.append(
                {
                    "buy_date": item["buy_date"],
                    "sell_date": item["sell_date"],
                    "stock": item["stock"],
                    "sell_net": item["sell_amount"] - item["sell_commission"] - item["stamp_duty"],
                    "record": item,
                }
            )
        total_sell_net = sum(item["sell_amount"] - item["sell_commission"] - item["stamp_duty"] for item in same_day_settled)
        total_fees = sum(item["buy_commission"] + item["sell_commission"] + item["stamp_duty"] for item in executed)
        gross_profit = sum(item["gross_profit"] for item in executed)
        net_profit = sum(item["net_profit"] for item in executed)
        end_capital = cash_after_buy + total_sell_net
        cash = end_capital
        cumulative_return = (cash / initial_capital - 1) * 100
        day_return = net_profit / start_capital * 100 if start_capital else 0.0

        for item in executed:
            item.update(
                {
                    "capital_before_day": start_capital,
                    "cash_after_buy": cash_after_buy,
                    "capital_after_sell": end_capital if item["sell_date"] == sell_date else None,
                    "cumulative_return_pct": cumulative_return if item["sell_date"] == sell_date else None,
                }
            )
            trades.append(item)

        no_trade_reason = ""
        if not picks:
            no_trade_reason = "市场门控或买入强度不足"
        elif not executed:
            no_trade_reason = "候选全部未成交"
        if skipped:
            no_trade_reason = (no_trade_reason + "；" if no_trade_reason else "") + "；".join(skipped)
        ledger.append(
            {
                "buy_date": date,
                "sell_date": sell_date,
                "market_gate": gate["state"],
                "gate_score": gate["score"],
                "eligible": gate["eligible_active_count"],
                "limit_up": gate["limit_up_count"],
                "bomb": gate["bomb_count"],
                "best_mainline_strength": gate["best_mainline_strength"],
                "mainlines": "、".join(mainlines[:5]),
                "top_factor": graded[0]["buy_factor"] if graded else 0.0,
                "planned_pick_count": len(picks),
                "actual_trade_count": len(executed),
                "skipped_count": len(picks) - len(executed),
                "start_capital": start_capital,
                "allocated_cash_each": allocation,
                "total_buy_cost": total_buy_cost,
                "cash_after_buy": cash_after_buy,
                "total_sell_net": total_sell_net,
                "deferred_sell_net": sum(item["sell_amount"] - item["sell_commission"] - item["stamp_duty"] for item in deferred_settled),
                "released_sell_net": sum(item["sell_net"] for item in released_today),
                "open_locked_cash": sum(item["sell_net"] for item in locked_cash),
                "gross_profit": gross_profit,
                "total_fees": total_fees,
                "net_profit": net_profit,
                "day_return_pct": day_return,
                "end_capital": end_capital,
                "cumulative_return_pct": cumulative_return,
                "no_trade_reason": no_trade_reason,
            }
        )

    for item in sorted(locked_cash, key=lambda value: value["sell_date"]):
        cash += item["sell_net"]
        item["record"]["capital_after_sell"] = cash
        item["record"]["cumulative_return_pct"] = (cash / initial_capital - 1) * 100

    summary = summarize(trades, candidates, ledger, initial_capital, cash, commission_rate, stamp_duty_rate)
    return trades, candidates, ledger, summary


def summarize(
    trades: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    initial_capital: float,
    final_capital: float,
    commission_rate: float,
    stamp_duty_rate: float,
) -> dict[str, Any]:
    wins = [trade for trade in trades if trade["net_profit"] > 0]
    losses = [trade for trade in trades if trade["net_profit"] <= 0]
    traded_days = [row for row in ledger if row["actual_trade_count"] > 0]
    total_fees = sum(row["total_fees"] for row in ledger)
    skipped = [row for row in candidates if row["status"] != "成交"]
    return {
        "initial_capital": initial_capital,
        "final_capital": final_capital,
        "profit": final_capital - initial_capital,
        "total_return_pct": (final_capital / initial_capital - 1) * 100 if initial_capital else 0.0,
        "calendar_trade_days": len(ledger),
        "traded_day_count": len(traded_days),
        "no_trade_day_count": len(ledger) - len(traded_days),
        "candidate_count": len(candidates),
        "trade_count": len(trades),
        "skipped_count": len(skipped),
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate": len(wins) / len(trades) * 100 if trades else 0.0,
        "avg_trade_return": sum(trade["return_pct"] for trade in trades) / len(trades) if trades else 0.0,
        "best_trade": max((trade["return_pct"] for trade in trades), default=0.0),
        "worst_trade": min((trade["return_pct"] for trade in trades), default=0.0),
        "hold_trade_count": sum(1 for trade in trades if int(trade.get("hold_days") or 0) > 0),
        "max_hold_days": max((int(trade.get("hold_days") or 0) for trade in trades), default=0),
        "strong_days": sum(1 for row in ledger if row["market_gate"] == "strong"),
        "neutral_days": sum(1 for row in ledger if row["market_gate"] == "neutral"),
        "avoid_days": sum(1 for row in ledger if row["market_gate"] == "avoid"),
        "commission_rate": commission_rate,
        "stamp_duty_rate": stamp_duty_rate,
        "total_fees": total_fees,
    }


def write_excel(
    path: Path,
    trades: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    summary: dict[str, Any],
    start: str,
    end: str,
) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "资金回测汇总"
    summary_rows = [
        ("回测名称", "尾盘隔夜超短 资金回测"),
        ("回测区间", f"{M.display_date(start)} 至 {M.display_date(end)}"),
        ("初始本金", round(summary["initial_capital"], 2)),
        ("期末本金", round(summary["final_capital"], 2)),
        ("总盈利", round(summary["profit"], 2)),
        ("总收益率", f"{summary['total_return_pct']:.2f}%"),
        ("佣金", f"买卖双边 {summary['commission_rate']:.6f}"),
        ("印花税", f"卖出单边 {summary['stamp_duty_rate']:.6f}"),
        ("总费用", round(summary["total_fees"], 2)),
        ("涨停处理", "涨停股池或收盘近涨停价视为不可买入，记录为跳过"),
        ("数据来源", "知兔 API：指数日线、强势股池、涨停股池、炸板股池、个股日线"),
        ("决策数据截止", "每个买入日仅使用T日及以前数据；T+1及以后K线只用于卖出结算和绩效统计"),
        ("选股范围", "全市场活跃池，非自选池"),
        ("硬过滤", "去除科创、创业、ST、总市值小于100亿"),
        ("选股数量", "每日0-10只，动态扩容，不为数量补票"),
        ("仓位规则", "1-3只等权；超过3只使用核心+卫星仓，前3只为核心仓，额外票小仓分散风险，按100股一手向下取整"),
        ("买入时间", BUY_TIME),
        ("卖出时间", f"{SELL_TIME}；若次日封板则续持至开板日早盘"),
        ("可评估买入日", summary["calendar_trade_days"]),
        ("实际交易日", summary["traded_day_count"]),
        ("空仓日", summary["no_trade_day_count"]),
        ("候选笔数", summary["candidate_count"]),
        ("成交笔数", summary["trade_count"]),
        ("跳过笔数", summary["skipped_count"]),
        ("次日封板续持笔数", summary["hold_trade_count"]),
        ("最长续持交易日", summary["max_hold_days"]),
        ("胜率", f"{summary['win_rate']:.2f}%"),
        ("平均单笔净收益率", f"{summary['avg_trade_return']:.2f}%"),
        ("最好单笔", f"{summary['best_trade']:.2f}%"),
        ("最差单笔", f"{summary['worst_trade']:.2f}%"),
        ("市场门控", f"strong {summary['strong_days']} / neutral {summary['neutral_days']} / avoid {summary['avoid_days']}"),
        ("风险说明", "日线近似回测，不能替代14:30后分钟级真实尾盘确认；仅用于模型验证和纪律训练，不构成投资建议。"),
    ]
    for row in summary_rows:
        ws.append(row)
    style_sheet(ws)

    write_detail_sheet(wb, "逐笔成交", trades, include_status=False)
    write_detail_sheet(wb, "候选执行明细", candidates, include_status=True)
    write_ledger_sheet(wb, ledger)
    wb.save(path)


def detail_headers(include_status: bool) -> list[str]:
    headers = []
    if include_status:
        headers.extend(["执行状态", "跳过原因"])
    headers.extend(
        [
            "序号",
            "买入日期",
            "买入时间",
            "计划卖出日期",
            "卖出日期",
            "卖出时间",
            "封板续持天数",
            "退出规则",
            "股票",
            "代码",
            "行业主线",
            "市场门控",
            "门控强度",
            "市场评级",
            "买入强度",
            "总市值亿",
            "当日涨幅%",
            "换手%",
            "主线强度",
            "主线连续日",
            "Fibo留意",
            "连板开板降分",
            "二版硬闸门",
            "分配资金",
            "买入价格",
            "持有量",
            "买入金额",
            "买入佣金",
            "买入总成本",
            "卖出价格",
            "卖出金额",
            "卖出佣金",
            "印花税",
            "毛盈亏",
            "净盈亏",
            "净收益率%",
            "买入前本金",
            "买入后现金",
            "卖出后本金",
            "累计收益率%",
            "来源池",
        ]
    )
    return headers


def write_detail_sheet(wb: openpyxl.Workbook, title: str, rows: list[dict[str, Any]], include_status: bool) -> None:
    ws = wb.create_sheet(title)
    ws.append(detail_headers(include_status))
    for index, row in enumerate(rows, start=1):
        values = []
        if include_status:
            values.extend([row["status"], row["skip_reason"]])
        values.extend(
            [
                index,
                M.display_date(row["buy_date"]),
                row["buy_time"],
                M.display_date(row["planned_sell_date"]),
                M.display_date(row["sell_date"]),
                row["sell_time"],
                row["hold_days"],
                row["exit_rule"],
                row["stock"],
                row["code"],
                row["industry"],
                row["market_gate"],
                row["gate_score"],
                row["grade"],
                row["buy_factor"],
                row["market_cap_yi"],
                round(float(row["day_pct"] or 0), 2),
                round(float(row["turnover"] or 0), 2),
                row["mainline_strength"],
                row["lifecycle_days"],
                row["fibonacci_caution"],
                row["limit_break_risk"],
                row["final_setup"],
                round(float(row["allocated_cash"] or 0), 2),
                row["buy_price"],
                row["quantity"],
                round(float(row["buy_amount"] or 0), 2),
                round(float(row["buy_commission"] or 0), 2),
                round(float(row["buy_total_cost"] or 0), 2),
                row["sell_price"],
                round(float(row["sell_amount"] or 0), 2),
                round(float(row["sell_commission"] or 0), 2),
                round(float(row["stamp_duty"] or 0), 2),
                round(float(row["gross_profit"] or 0), 2),
                round(float(row["net_profit"] or 0), 2),
                round(float(row["return_pct"] or 0), 2),
                maybe_round(row["capital_before_day"]),
                maybe_round(row["cash_after_buy"]),
                maybe_round(row["capital_after_sell"]),
                maybe_round(row["cumulative_return_pct"]),
                row["pools"],
            ]
        )
        ws.append(values)
    style_sheet(ws)


def maybe_round(value: Any) -> float | None:
    return None if value is None else round(float(value), 2)


def write_ledger_sheet(wb: openpyxl.Workbook, ledger: list[dict[str, Any]]) -> None:
    ws = wb.create_sheet("本金流水")
    headers = [
        "买入日期",
        "卖出日期",
        "市场门控",
        "门控强度",
        "有效活跃",
        "涨停",
        "炸板",
        "最佳主线强度",
        "推断主线",
        "最高买入强度",
        "计划选股数",
        "实际成交数",
        "跳过数",
        "期初本金",
        "单股分配资金",
        "总买入成本",
        "买入后现金",
        "卖出到账净额",
        "延期卖出到账",
        "当日释放到账",
        "未释放冻结资金",
        "毛盈亏",
        "总费用",
        "净盈亏",
        "当日净收益率%",
        "卖出后本金",
        "累计收益率%",
        "空仓/跳过原因",
    ]
    ws.append(headers)
    for row in ledger:
        ws.append(
            [
                M.display_date(row["buy_date"]),
                M.display_date(row["sell_date"]),
                row["market_gate"],
                row["gate_score"],
                row["eligible"],
                row["limit_up"],
                row["bomb"],
                row["best_mainline_strength"],
                row["mainlines"],
                row["top_factor"],
                row["planned_pick_count"],
                row["actual_trade_count"],
                row["skipped_count"],
                round(row["start_capital"], 2),
                round(row["allocated_cash_each"], 2),
                round(row["total_buy_cost"], 2),
                round(row["cash_after_buy"], 2),
                round(row["total_sell_net"], 2),
                round(row.get("deferred_sell_net", 0), 2),
                round(row.get("released_sell_net", 0), 2),
                round(row.get("open_locked_cash", 0), 2),
                round(row["gross_profit"], 2),
                round(row["total_fees"], 2),
                round(row["net_profit"], 2),
                round(row["day_return_pct"], 2),
                round(row["end_capital"], 2),
                round(row["cumulative_return_pct"], 2),
                row["no_trade_reason"],
            ]
        )
    style_sheet(ws)


def style_sheet(ws) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    if ws.max_row >= 1:
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for col in range(1, ws.max_column + 1):
        values = [str(ws.cell(row, col).value or "") for row in range(1, min(ws.max_row, 80) + 1)]
        width = min(max(max((len(value) for value in values), default=8) + 2, 10), 46)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"


def main() -> None:
    parser = argparse.ArgumentParser(description="Capital backtest for tail-close overnight scalp.")
    parser.add_argument("--start", default="2025-06-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--capital", type=float, default=INITIAL_CAPITAL)
    parser.add_argument("--commission-rate", type=float, default=COMMISSION_RATE)
    parser.add_argument("--stamp-duty-rate", type=float, default=STAMP_DUTY_RATE)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    output = args.output or (REPO_ROOT / output_name(args.start, args.end))
    trades, candidates, ledger, summary = run_backtest(args.start, args.end, args.capital, args.commission_rate, args.stamp_duty_rate)
    write_excel(output, trades, candidates, ledger, summary, args.start, args.end)
    print(json.dumps({"output": str(output), **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
