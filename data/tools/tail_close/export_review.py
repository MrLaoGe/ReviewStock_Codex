from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def f(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except Exception:
        return default


def money(value: Any) -> float:
    return round(f(value), 2)


def pct(value: Any) -> float:
    return round(f(value), 4)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def max_drawdown(values: list[float]) -> float:
    peak = values[0] if values else 0
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        if peak:
            worst = min(worst, (value / peak - 1) * 100)
    return round(worst, 4)


def month_range(start_month: str, end_month: str) -> list[str]:
    year, month = [int(part) for part in start_month.split("-")]
    end_year, end_m = [int(part) for part in end_month.split("-")]
    months: list[str] = []
    while (year, month) <= (end_year, end_m):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return months


def autosize(ws: Any) -> None:
    for row_cells in ws.iter_rows():
        for cell in row_cells:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "A2"
    for col in range(1, ws.max_column + 1):
        values = [str(ws.cell(row, col).value or "") for row in range(1, min(ws.max_row, 80) + 1)]
        width = min(max(max((len(item) for item in values), default=8) + 2, 10), 34)
        ws.column_dimensions[get_column_letter(col)].width = width


def style_header(ws: Any, color: str = "1F4E78") -> None:
    fill = PatternFill("solid", fgColor=color)
    font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font


def build_review_exports(base: Path, start_month: str, end_month: str, initial_capital: float) -> dict[str, Any]:
    trades = read_csv(base / "trades.csv")
    ledger = read_csv(base / "ledger.csv")
    summary_path = base / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}

    detail_csv = base / "trades_review_detail_cn.csv"
    by_stock_csv = base / "trades_review_by_stock_cn.csv"
    review_xlsx = base / "tail_close_dd7_20250601_20260601_review.xlsx"

    sleeve_name = {
        "safe_v2_core": "保守单 safe_v2_core",
        "attack_v2_gap0_hold": "激进单 attack_v2_gap0_hold",
    }
    headers = [
        "序号",
        "买入日期",
        "买入时间",
        "卖出日期",
        "卖出时间",
        "计划卖出日",
        "持仓天数",
        "股票代码",
        "股票名称",
        "行业",
        "单子类型",
        "状态",
        "买入价",
        "买入数量",
        "买入金额",
        "买入佣金",
        "买入总成本",
        "卖出价",
        "卖出金额",
        "卖出佣金",
        "印花税",
        "毛利润",
        "净利润",
        "单笔收益率%",
        "账户日初权益",
        "单笔仓位%",
        "同名总仓位%",
        "卖出后账户资金",
        "累计收益率%",
        "市场门控",
        "市场分数",
        "评级",
        "买入强度",
        "T日涨幅%",
        "换手率%",
        "主线强度",
        "生命周期天数",
        "斐波那契谨慎",
        "涨停/开板风险",
        "最终形态通过",
        "退出规则",
        "股票池",
    ]
    detail_rows: list[dict[str, Any]] = []
    for index, row in enumerate(trades, start=1):
        detail_rows.append(
            {
                "序号": index,
                "买入日期": row.get("buy_date", ""),
                "买入时间": row.get("buy_time", ""),
                "卖出日期": row.get("sell_date", ""),
                "卖出时间": row.get("sell_time", ""),
                "计划卖出日": row.get("planned_sell_date", ""),
                "持仓天数": int(f(row.get("hold_days"))),
                "股票代码": row.get("code", ""),
                "股票名称": row.get("stock", ""),
                "行业": row.get("industry", ""),
                "单子类型": sleeve_name.get(row.get("sleeve", ""), row.get("sleeve", "")),
                "状态": row.get("status", ""),
                "买入价": money(row.get("buy_price")),
                "买入数量": int(f(row.get("quantity"))),
                "买入金额": money(row.get("buy_amount")),
                "买入佣金": money(row.get("buy_commission")),
                "买入总成本": money(row.get("buy_total_cost")),
                "卖出价": money(row.get("sell_price")),
                "卖出金额": money(row.get("sell_amount")),
                "卖出佣金": money(row.get("sell_commission")),
                "印花税": money(row.get("stamp_duty")),
                "毛利润": money(row.get("gross_profit")),
                "净利润": money(row.get("net_profit")),
                "单笔收益率%": pct(row.get("return_pct")),
                "账户日初权益": money(row.get("account_equity_before_day") or row.get("capital_before_day")),
                "单笔仓位%": pct(row.get("position_share_of_equity")),
                "同名总仓位%": pct(row.get("name_total_position_share_of_equity")),
                "卖出后账户资金": money(row.get("capital_after_sell")),
                "累计收益率%": pct(row.get("cumulative_return_pct")),
                "市场门控": row.get("market_gate", ""),
                "市场分数": pct(row.get("gate_score")),
                "评级": row.get("grade", ""),
                "买入强度": pct(row.get("buy_factor")),
                "T日涨幅%": pct(row.get("day_pct")),
                "换手率%": pct(row.get("turnover")),
                "主线强度": pct(row.get("mainline_strength")),
                "生命周期天数": int(f(row.get("lifecycle_days"))),
                "斐波那契谨慎": row.get("fibonacci_caution", ""),
                "涨停/开板风险": row.get("limit_break_risk", ""),
                "最终形态通过": row.get("final_setup", ""),
                "退出规则": row.get("exit_rule", ""),
                "股票池": row.get("pools", ""),
            }
        )
    write_csv(detail_csv, headers, detail_rows)

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in detail_rows:
        groups[(str(row["买入日期"]), str(row["股票代码"]), str(row["卖出日期"]))].append(row)
    group_headers = [
        "序号",
        "买入日期",
        "卖出日期",
        "股票代码",
        "股票名称",
        "行业",
        "包含单子类型",
        "买入均价",
        "总买入数量",
        "总买入金额",
        "总买入成本",
        "卖出均价",
        "总卖出金额",
        "总费用",
        "总净利润",
        "股票级收益率%",
        "账户日初权益",
        "同名总仓位%",
        "卖出后账户资金",
        "累计收益率%",
        "市场门控",
        "买入强度最高",
        "退出规则",
    ]
    group_rows: list[dict[str, Any]] = []
    for index, ((buy_date, code, sell_date), rows) in enumerate(sorted(groups.items()), start=1):
        buy_amount = sum(f(row["买入金额"]) for row in rows)
        buy_cost = sum(f(row["买入总成本"]) for row in rows)
        sell_amount = sum(f(row["卖出金额"]) for row in rows)
        quantity = sum(f(row["买入数量"]) for row in rows)
        fees = sum(f(row["买入佣金"]) + f(row["卖出佣金"]) + f(row["印花税"]) for row in rows)
        net_profit = sum(f(row["净利润"]) for row in rows)
        group_rows.append(
            {
                "序号": index,
                "买入日期": buy_date,
                "卖出日期": sell_date,
                "股票代码": code,
                "股票名称": rows[0]["股票名称"],
                "行业": rows[0]["行业"],
                "包含单子类型": " / ".join(row["单子类型"] for row in rows),
                "买入均价": round(buy_amount / quantity, 4) if quantity else 0,
                "总买入数量": int(quantity),
                "总买入金额": round(buy_amount, 2),
                "总买入成本": round(buy_cost, 2),
                "卖出均价": round(sell_amount / quantity, 4) if quantity else 0,
                "总卖出金额": round(sell_amount, 2),
                "总费用": round(fees, 2),
                "总净利润": round(net_profit, 2),
                "股票级收益率%": round(net_profit / buy_cost * 100, 4) if buy_cost else 0,
                "账户日初权益": rows[0]["账户日初权益"],
                "同名总仓位%": max(f(row["同名总仓位%"]) for row in rows),
                "卖出后账户资金": max(f(row["卖出后账户资金"]) for row in rows),
                "累计收益率%": max(f(row["累计收益率%"]) for row in rows),
                "市场门控": rows[0]["市场门控"],
                "买入强度最高": max(f(row["买入强度"]) for row in rows),
                "退出规则": " / ".join(sorted(set(str(row["退出规则"]) for row in rows))),
            }
        )
    write_csv(by_stock_csv, group_headers, group_rows)

    months = month_range(start_month, end_month)
    ledger_by_month = {month: [] for month in months}
    trades_by_month = {month: [] for month in months}
    for row in ledger:
        month = row.get("buy_date", "")[:7]
        if month in ledger_by_month:
            ledger_by_month[month].append(row)
    for row in detail_rows:
        month = str(row["买入日期"])[:7]
        if month in trades_by_month:
            trades_by_month[month].append(row)
    monthly_headers = ["月份", "月收益率%", "胜率%", "交易次数", "最大回撤%", "月初权益", "月末权益"]
    monthly_rows: list[dict[str, Any]] = []
    previous_end = initial_capital
    for month in months:
        ledger_rows = ledger_by_month[month]
        trade_rows = trades_by_month[month]
        values = [previous_end]
        for item in ledger_rows:
            values.append(f(item.get("end_equity") or item.get("end_capital"), values[-1]))
        end_value = values[-1]
        wins = [row for row in trade_rows if f(row["净利润"]) > 0]
        monthly_rows.append(
            {
                "月份": month,
                "月收益率%": round((end_value / previous_end - 1) * 100, 4) if previous_end else 0,
                "胜率%": round(len(wins) / len(trade_rows) * 100, 4) if trade_rows else 0,
                "交易次数": len(trade_rows),
                "最大回撤%": max_drawdown(values),
                "月初权益": round(previous_end, 2),
                "月末权益": round(end_value, 2),
            }
        )
        previous_end = end_value

    wb = Workbook()
    for index, (sheet_name, sheet_headers, rows) in enumerate(
        [
            ("逐笔交易明细", headers, detail_rows),
            ("同股同日汇总", group_headers, group_rows),
            ("月度统计", monthly_headers, monthly_rows),
        ]
    ):
        ws = wb.active if index == 0 else wb.create_sheet(sheet_name)
        ws.title = sheet_name
        ws.append(sheet_headers)
        for row in rows:
            ws.append([row.get(header, "") for header in sheet_headers])
        style_header(ws)
        autosize(ws)

    summary_ws = wb.create_sheet("回测摘要", 0)
    summary_rows = [
        ("策略节点", summary.get("case", "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold")),
        ("区间", "2025-06-01 至 2026-06-01"),
        ("初始资金", initial_capital),
        ("期末资金", round(f(summary.get("final_capital")), 2)),
        ("总收益率%", round(f(summary.get("total_return_pct")), 4)),
        ("净利润", round(f(summary.get("profit")), 2)),
        ("交易次数", int(f(summary.get("trade_count")))),
        ("胜率%", round(f(summary.get("win_rate")), 4)),
        ("平均单笔收益%", round(f(summary.get("avg_trade_return")), 4)),
        ("最差单笔收益%", round(f(summary.get("worst_trade")), 4)),
        ("最大回撤%", round(f(summary.get("max_drawdown_pct")), 4)),
        ("最大同名仓位%", round(f(summary.get("max_position_share_pct")), 4)),
        ("最大单笔订单仓位%", round(f(summary.get("max_single_order_position_share_pct")), 4)),
        ("保守单交易次数", int(f(summary.get("safe_trades")))),
        ("保守单胜率%", round(f(summary.get("safe_win_rate")), 4)),
        ("保守单净利润", round(f(summary.get("safe_net_profit")), 2)),
        ("激进单交易次数", int(f(summary.get("attack_trades")))),
        ("激进单胜率%", round(f(summary.get("attack_win_rate")), 4)),
        ("激进单净利润", round(f(summary.get("attack_net_profit")), 2)),
        ("总费用", round(f(summary.get("total_fees")), 2)),
    ]
    for row in summary_rows:
        summary_ws.append(row)
    style_header(summary_ws, "7030A0")
    summary_ws.column_dimensions["A"].width = 26
    summary_ws.column_dimensions["B"].width = 70
    wb.save(review_xlsx)

    return {
        "detail_csv": str(detail_csv),
        "by_stock_csv": str(by_stock_csv),
        "review_xlsx": str(review_xlsx),
        "detail_rows": len(detail_rows),
        "by_stock_rows": len(group_rows),
        "monthly_rows": len(monthly_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Chinese review tables for tail-close typed-sleeve backtest.")
    parser.add_argument("--base", type=Path, required=True, help="Case artifact directory containing trades.csv/ledger.csv/summary.json.")
    parser.add_argument("--start-month", default="2025-06")
    parser.add_argument("--end-month", default="2026-06")
    parser.add_argument("--capital", type=float, default=600000)
    args = parser.parse_args()
    print(json.dumps(build_review_exports(args.base, args.start_month, args.end_month, args.capital), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
