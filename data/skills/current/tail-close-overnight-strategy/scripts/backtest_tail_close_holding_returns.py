from __future__ import annotations

import argparse
import importlib.util
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def load_module(name: str) -> Any:
    script = Path(__file__).resolve().with_name(name)
    spec = importlib.util.spec_from_file_location(script.stem, script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = load_module("backtest_tail_close_month.py")
C = load_module("backtest_tail_close_capital.py")
REPO_ROOT = M.REPO_ROOT
OUT_DIR = REPO_ROOT / "data" / "workspace" / "outputs" / "debug_outputs" / "tail_close_optimization"


def pct(new_value: float | None, base_value: float | None) -> float | None:
    if new_value is None or base_value is None or base_value <= 0:
        return None
    return round((new_value / base_value - 1) * 100, 4)


def fmt_pct(value: float | None) -> str:
    return "缺失" if value is None else f"{value:.2f}%"


def next_trade_dates(all_trade_dates: list[str], date: str, count: int = 3) -> list[str]:
    return [item for item in all_trade_dates if item > date][:count]


def kline_by_date(code: str, start: str, history_end: str) -> dict[str, dict[str, Any]]:
    return {row["date"]: row for row in M.fetch_kline(code, start, history_end)}


def summarize_values(values: list[float | None]) -> dict[str, Any]:
    usable = [value for value in values if value is not None]
    wins = [value for value in usable if value > 0]
    if not usable:
        return {"count": 0, "avg": None, "median": None, "win_rate": None, "best": None, "worst": None}
    return {
        "count": len(usable),
        "avg": round(sum(usable) / len(usable), 4),
        "median": round(statistics.median(usable), 4),
        "win_rate": round(len(wins) / len(usable) * 100, 4),
        "best": round(max(usable), 4),
        "worst": round(min(usable), 4),
    }


def run_backtest(start: str, end: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    decision_dates, all_trade_dates, history_end = C.trading_dates(start, end)
    all_rows: dict[str, list[dict[str, Any]]] = {}
    mainline_history: dict[str, list[str]] = {}

    for date in decision_dates:
        rows, _rejects = M.normalize_pool_rows(date)
        all_rows[date] = rows
        mainline_history[date] = M.infer_mainline_industries(rows)
        time.sleep(0.02)

    trades: list[dict[str, Any]] = []
    day_rows: list[dict[str, Any]] = []
    kline_cache: dict[str, dict[str, dict[str, Any]]] = {}

    for date in decision_dates:
        picks, gate, mainlines, graded = C.pick_for_date(date, all_rows[date], mainline_history, decision_dates)
        day_rows.append(
            {
                "date": date,
                "market_gate": gate.get("state"),
                "trend_state": gate.get("trend_state"),
                "gate_score": gate.get("score"),
                "eligible_active_count": gate.get("eligible_active_count"),
                "limit_up_count": gate.get("limit_up_count"),
                "bomb_count": gate.get("bomb_count"),
                "best_mainline_strength": gate.get("best_mainline_strength"),
                "mainlines": "、".join(mainlines[:5]),
                "pick_count": len(picks),
                "top_factor": graded[0].get("buy_factor") if graded else 0,
            }
        )
        if not picks:
            continue

        horizons = next_trade_dates(all_trade_dates, date, 3)
        for rank, pick in enumerate(picks, start=1):
            code = str(pick.get("code") or "")
            if code not in kline_cache:
                kline_cache[code] = kline_by_date(code, start, history_end)
                time.sleep(0.02)

            rows_by_date = kline_cache[code]
            buy_row = rows_by_date.get(date)
            buy_price = float(buy_row["close"]) if buy_row else None
            next_open_return = None
            if horizons:
                next_row = rows_by_date.get(horizons[0])
                if next_row and buy_price:
                    next_open_return = pct(float(next_row["open"]), buy_price)

            record: dict[str, Any] = {
                "buy_date": date,
                "rank": rank,
                "stock": pick.get("name"),
                "code": code,
                "industry": pick.get("industry"),
                "market_gate": gate.get("state"),
                "trend_state": gate.get("trend_state"),
                "gate_score": gate.get("score"),
                "buy_factor": pick.get("buy_factor"),
                "grade": pick.get("grade"),
                "buy_price": buy_price,
                "next_open_return_pct": next_open_return,
                "day_pct": pick.get("pct"),
                "turnover": pick.get("turnover"),
                "mainline_strength": pick.get("mainline_strength"),
                "lifecycle_days": pick.get("lifecycle_days"),
                "pools": "、".join(sorted(set(pick.get("pools") or []))),
            }

            for index in range(3):
                horizon = index + 1
                target_date = horizons[index] if index < len(horizons) else None
                target_row = rows_by_date.get(target_date) if target_date else None
                close_price = float(target_row["close"]) if target_row else None
                record[f"t{horizon}_date"] = target_date
                record[f"t{horizon}_close"] = close_price
                record[f"t{horizon}_return_pct"] = pct(close_price, buy_price)

            trades.append(record)

    summary = build_summary(start, end, decision_dates, all_trade_dates, history_end, trades, day_rows)
    return trades, day_rows, summary


def build_summary(
    start: str,
    end: str,
    decision_dates: list[str],
    all_trade_dates: list[str],
    history_end: str,
    trades: list[dict[str, Any]],
    day_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    traded_days = {trade["buy_date"] for trade in trades}
    summary: dict[str, Any] = {
        "start": start,
        "end": end,
        "actual_start": decision_dates[0] if decision_dates else "",
        "actual_end": decision_dates[-1] if decision_dates else "",
        "history_end": history_end,
        "calendar_trade_days": len(decision_dates),
        "all_trade_days_with_buffer": len(all_trade_dates),
        "signal_days": len(traded_days),
        "no_signal_days": len(day_rows) - len(traded_days),
        "trade_count": len(trades),
        "strong_days": sum(1 for day in day_rows if day["market_gate"] == "strong"),
        "neutral_days": sum(1 for day in day_rows if day["market_gate"] == "neutral"),
        "avoid_days": sum(1 for day in day_rows if day["market_gate"] == "avoid"),
    }
    for horizon in (1, 2, 3):
        summary[f"t{horizon}"] = summarize_values([trade.get(f"t{horizon}_return_pct") for trade in trades])
    summary["next_open"] = summarize_values([trade.get("next_open_return_pct") for trade in trades])
    return summary


def autosize(ws) -> None:
    for col_idx, column in enumerate(ws.columns, start=1):
        max_length = 10
        for cell in column:
            max_length = max(max_length, len(str(cell.value or "")))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_length + 2, 34)


def style_sheet(ws) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    autosize(ws)


def write_excel(path: Path, trades: list[dict[str, Any]], day_rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = "汇总"
    ws.append(["项目", "数值"])
    rows = [
        ("回测名称", "尾盘买入策略 1/2/3交易日累计涨幅诊断"),
        ("回测区间", f"{summary['start']} 至 {summary['end']}"),
        ("实际交易日起止", f"{summary['actual_start']} 至 {summary['actual_end']}"),
        ("未来K线缓冲截止", summary["history_end"]),
        ("统计口径", "按T日收盘价近似尾盘买入，按T+N收盘价统计累计涨幅；不含费用、滑点和盘中可成交性修正"),
        ("决策数据截止", "每个买入日只使用T日及以前强势池/涨停池/炸板池数据；T+1以后K线只用于结果统计"),
        ("区间交易日", summary["calendar_trade_days"]),
        ("有信号交易日", summary["signal_days"]),
        ("空仓交易日", summary["no_signal_days"]),
        ("信号笔数", summary["trade_count"]),
        ("市场门控", f"strong {summary['strong_days']} / neutral {summary['neutral_days']} / avoid {summary['avoid_days']}"),
        ("次日开盘平均涨幅", fmt_pct(summary["next_open"]["avg"])),
        ("T+1收盘平均累计涨幅", fmt_pct(summary["t1"]["avg"])),
        ("T+1收盘胜率", fmt_pct(summary["t1"]["win_rate"])),
        ("T+2收盘平均累计涨幅", fmt_pct(summary["t2"]["avg"])),
        ("T+2收盘胜率", fmt_pct(summary["t2"]["win_rate"])),
        ("T+3收盘平均累计涨幅", fmt_pct(summary["t3"]["avg"])),
        ("T+3收盘胜率", fmt_pct(summary["t3"]["win_rate"])),
    ]
    for row in rows:
        ws.append(row)
    style_sheet(ws)

    detail = wb.create_sheet("逐笔1-3日累计涨幅")
    headers = [
        "买入日",
        "排名",
        "股票",
        "代码",
        "行业",
        "市场门控",
        "趋势状态",
        "门控分",
        "买入强度",
        "买入价(T收盘)",
        "次日开盘涨幅%",
        "T+1日期",
        "T+1收盘",
        "T+1累计涨幅%",
        "T+2日期",
        "T+2收盘",
        "T+2累计涨幅%",
        "T+3日期",
        "T+3收盘",
        "T+3累计涨幅%",
        "当日涨幅%",
        "换手%",
        "主线强度",
        "生命周期",
        "来源池",
    ]
    detail.append(headers)
    for trade in trades:
        detail.append(
            [
                trade.get("buy_date"),
                trade.get("rank"),
                trade.get("stock"),
                trade.get("code"),
                trade.get("industry"),
                trade.get("market_gate"),
                trade.get("trend_state"),
                trade.get("gate_score"),
                trade.get("buy_factor"),
                trade.get("buy_price"),
                trade.get("next_open_return_pct"),
                trade.get("t1_date"),
                trade.get("t1_close"),
                trade.get("t1_return_pct"),
                trade.get("t2_date"),
                trade.get("t2_close"),
                trade.get("t2_return_pct"),
                trade.get("t3_date"),
                trade.get("t3_close"),
                trade.get("t3_return_pct"),
                trade.get("day_pct"),
                trade.get("turnover"),
                trade.get("mainline_strength"),
                trade.get("lifecycle_days"),
                trade.get("pools"),
            ]
        )
    style_sheet(detail)

    days = wb.create_sheet("每日信号")
    days.append(
        [
            "日期",
            "市场门控",
            "趋势状态",
            "门控分",
            "可参与活跃数",
            "涨停池数量",
            "炸板池数量",
            "最强主线强度",
            "主线",
            "信号数量",
            "最高买入强度",
        ]
    )
    for day in day_rows:
        days.append(
            [
                day.get("date"),
                day.get("market_gate"),
                day.get("trend_state"),
                day.get("gate_score"),
                day.get("eligible_active_count"),
                day.get("limit_up_count"),
                day.get("bomb_count"),
                day.get("best_mainline_strength"),
                day.get("mainlines"),
                day.get("pick_count"),
                day.get("top_factor"),
            ]
        )
    style_sheet(days)

    by_stock = wb.create_sheet("按股票汇总")
    by_stock.append(["股票", "代码", "出现次数", "T+1均值%", "T+1胜率%", "T+2均值%", "T+2胜率%", "T+3均值%", "T+3胜率%"])
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for trade in trades:
        grouped[(str(trade.get("stock") or ""), str(trade.get("code") or ""))].append(trade)
    for (stock, code), rows in sorted(grouped.items(), key=lambda item: (-len(item[1]), item[0][0])):
        t1 = summarize_values([row.get("t1_return_pct") for row in rows])
        t2 = summarize_values([row.get("t2_return_pct") for row in rows])
        t3 = summarize_values([row.get("t3_return_pct") for row in rows])
        by_stock.append([stock, code, len(rows), t1["avg"], t1["win_rate"], t2["avg"], t2["win_rate"], t3["avg"], t3["win_rate"]])
    style_sheet(by_stock)

    wb.save(path)


def write_markdown(path: Path, summary: dict[str, Any], trades: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    best_t3 = sorted(
        [trade for trade in trades if trade.get("t3_return_pct") is not None],
        key=lambda item: item["t3_return_pct"],
        reverse=True,
    )[:10]
    worst_t3 = sorted(
        [trade for trade in trades if trade.get("t3_return_pct") is not None],
        key=lambda item: item["t3_return_pct"],
    )[:10]

    lines = [
        "# 尾盘买入策略 1/2/3交易日累计涨幅回测",
        "",
        f"- 回测区间：{summary['start']} 至 {summary['end']}（实际交易日 {summary['actual_start']} 至 {summary['actual_end']}）",
        "- 统计口径：T日收盘价近似尾盘买入，T+1/T+2/T+3收盘价计算累计涨幅；不含费用、滑点和盘中成交修正。",
        f"- 区间交易日：{summary['calendar_trade_days']}，有信号交易日：{summary['signal_days']}，信号笔数：{summary['trade_count']}。",
        f"- 市场门控：strong {summary['strong_days']} / neutral {summary['neutral_days']} / avoid {summary['avoid_days']}。",
        "",
        "## 核心统计",
        "",
        "| 指标 | 样本数 | 平均累计涨幅 | 中位数 | 胜率 | 最好 | 最差 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, key in [("次日开盘", "next_open"), ("T+1收盘", "t1"), ("T+2收盘", "t2"), ("T+3收盘", "t3")]:
        item = summary[key]
        lines.append(
            f"| {label} | {item['count']} | {fmt_pct(item['avg'])} | {fmt_pct(item['median'])} | {fmt_pct(item['win_rate'])} | {fmt_pct(item['best'])} | {fmt_pct(item['worst'])} |"
        )

    lines.extend(["", "## T+3最好样本", "", "| 买入日 | 股票 | 代码 | 行业 | T+3累计涨幅 |", "| --- | --- | --- | --- | ---: |"])
    for trade in best_t3:
        lines.append(f"| {trade['buy_date']} | {trade['stock']} | {trade['code']} | {trade['industry']} | {fmt_pct(trade['t3_return_pct'])} |")

    lines.extend(["", "## T+3最弱样本", "", "| 买入日 | 股票 | 代码 | 行业 | T+3累计涨幅 |", "| --- | --- | --- | --- | ---: |"])
    for trade in worst_t3:
        lines.append(f"| {trade['buy_date']} | {trade['stock']} | {trade['code']} | {trade['industry']} | {fmt_pct(trade['t3_return_pct'])} |")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest tail-close picks and report T+1/T+2/T+3 cumulative close returns.")
    parser.add_argument("--start", default="2025-06-01")
    parser.add_argument("--end", default="2026-05-30")
    parser.add_argument("--output", type=Path, default=OUT_DIR / "tail_close_holding_returns_20250601_20260530.xlsx")
    parser.add_argument("--markdown", type=Path, default=OUT_DIR / "tail_close_holding_returns_20250601_20260530.md")
    args = parser.parse_args()

    trades, day_rows, summary = run_backtest(args.start, args.end)
    write_excel(args.output, trades, day_rows, summary)
    write_markdown(args.markdown, summary, trades)
    print(f"output={args.output}")
    print(f"markdown={args.markdown}")
    print(f"trade_count={summary['trade_count']}")
    print(f"signal_days={summary['signal_days']}")
    print(f"t1_avg={fmt_pct(summary['t1']['avg'])}, t2_avg={fmt_pct(summary['t2']['avg'])}, t3_avg={fmt_pct(summary['t3']['avg'])}")


if __name__ == "__main__":
    main()
