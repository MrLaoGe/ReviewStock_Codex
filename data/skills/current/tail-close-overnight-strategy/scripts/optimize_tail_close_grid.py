from __future__ import annotations

import argparse
import csv
import importlib.util
import itertools
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def load_capital_module() -> Any:
    script = Path(__file__).resolve().with_name("backtest_tail_close_capital.py")
    spec = importlib.util.spec_from_file_location("tail_close_capital", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load capital backtest module: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


C = load_capital_module()
M = C.M
REPO_ROOT = M.REPO_ROOT
DEFAULT_WINDOWS = [
    ("2025H2", "2025-06-01", "2025-12-31"),
    ("2026YTD", "2026-01-01", "2026-05-30"),
    ("2026Main", "2026-03-24", "2026-05-13"),
]


@dataclass(frozen=True)
class GridConfig:
    name: str
    base_days: tuple[int, ...]
    main_extra_days: tuple[int, ...]
    constructive_extra_days: tuple[int, ...]
    day2_gate: float
    day4_gate: float
    min_factor: float
    pct_low: float
    normal_pct_high: float
    main_pct_high: float
    constructive_pct_high: float
    normal_turn_low: float
    normal_turn_high: float
    main_turn_low: float
    main_turn_high: float
    constructive_turn_low: float
    constructive_turn_high: float
    strength_low: float
    normal_strength_high: float
    healthy_strength_high: float
    main_strength_high: float
    constructive_strength_high: float
    max_pick: int
    main_expand_score: float
    main_expand_strength: float
    main_core_pick: int
    main_pick_mid: int
    main_pick_high: int
    constructive_expand_score: float
    constructive_expand_strength: float
    constructive_pick_high: int


@dataclass
class WindowResult:
    window: str
    total_return_pct: float
    win_rate: float
    trade_count: int
    traded_day_count: int
    avg_trade_return: float
    worst_trade: float
    final_capital: float


@dataclass
class PreparedWindow:
    label: str
    start: str
    end: str
    month_dates: list[str]
    all_trade_dates: list[str]
    history_end: str
    all_rows: dict[str, list[dict[str, Any]]]
    mainline_history: dict[str, list[str]]
    kline_cache: dict[str, list[dict[str, Any]]]


def preset_current() -> GridConfig:
    return GridConfig(
        name="current_v6",
        base_days=(3, 6),
        main_extra_days=(2, 4),
        constructive_extra_days=(4,),
        day2_gate=0.85,
        day4_gate=0.78,
        min_factor=0.78,
        pct_low=5.0,
        normal_pct_high=8.8,
        main_pct_high=9.35,
        constructive_pct_high=9.1,
        normal_turn_low=5.0,
        normal_turn_high=15.0,
        main_turn_low=4.0,
        main_turn_high=18.0,
        constructive_turn_low=4.5,
        constructive_turn_high=16.5,
        strength_low=0.50,
        normal_strength_high=0.72,
        healthy_strength_high=0.78,
        main_strength_high=0.78,
        constructive_strength_high=0.76,
        max_pick=10,
        main_expand_score=0.82,
        main_expand_strength=0.58,
        main_core_pick=3,
        main_pick_mid=5,
        main_pick_high=10,
        constructive_expand_score=0.76,
        constructive_expand_strength=0.52,
        constructive_pick_high=5,
    )


def patch_model(config: GridConfig) -> None:
    M.TRADEABLE_LIFECYCLE_DAYS = set(config.base_days)
    M.MIN_TRADE_FACTOR = config.min_factor
    M.MAX_PICK = config.max_pick

    def tuned_final_setup(
        row: dict[str, Any],
        stat: dict[str, Any] | None,
        trend_state: str = "normal",
        gate_score: float | None = None,
    ) -> str:
        if not stat:
            return "no_mainline_stat"
        pools = set(row.get("pools") or [])
        if "qsgc" not in pools:
            return "not_strong_pool"
        if "ztgc" in pools or "zbgc" in pools:
            return "limit_or_bomb_pool"
        if M.is_consecutive_limit_break(row) or not M.executable_tail_candidate(row):
            return "not_executable"
        pct = float(row.get("pct") or 0)
        turnover = float(row.get("turnover") or 0)
        main_strength = float(stat.get("strength") or 0)
        days = int(stat.get("lifecycle_days") or 0)
        healthy_heat = M.healthy_mainline_heat(stat)
        if trend_state == "main_uptrend":
            pct_low, pct_high = config.pct_low, config.main_pct_high
            turn_low, turn_high = config.main_turn_low, config.main_turn_high
            lower_strength = config.strength_low
            upper_strength = config.main_strength_high if healthy_heat else min(config.main_strength_high, config.normal_strength_high + 0.02)
            tradeable_days = set(config.base_days) | set(config.main_extra_days)
        elif trend_state == "constructive":
            pct_low, pct_high = config.pct_low, config.constructive_pct_high
            turn_low, turn_high = config.constructive_turn_low, config.constructive_turn_high
            lower_strength = config.strength_low
            upper_strength = config.constructive_strength_high if healthy_heat else config.normal_strength_high
            tradeable_days = set(config.base_days) | set(config.constructive_extra_days)
        else:
            pct_low, pct_high = config.pct_low, config.normal_pct_high
            turn_low, turn_high = config.normal_turn_low, config.normal_turn_high
            lower_strength = config.strength_low
            upper_strength = config.healthy_strength_high if healthy_heat else config.normal_strength_high
            tradeable_days = set(config.base_days)
        if not (pct_low <= pct <= pct_high):
            return "pct_range"
        if not (turn_low <= turnover <= turn_high):
            return "turnover_range"
        if not (lower_strength <= main_strength <= upper_strength):
            return "main_strength_range"
        if days not in tradeable_days:
            return "lifecycle_day"
        if days == 2 and gate_score is not None and gate_score < config.day2_gate:
            return "lifecycle_gate_score"
        if days == 4 and gate_score is not None and gate_score < config.day4_gate:
            return "lifecycle_gate_score"
        return ""

    M.final_setup_reject_reason = tuned_final_setup

    def tuned_pick_limit(gate: dict[str, Any], tradeable_rows: list[dict[str, Any]]) -> int:
        if gate["state"] == "avoid" or not tradeable_rows:
            return 0
        qualified = len(tradeable_rows)
        score = float(gate.get("score") or 0)
        best_strength = float(gate.get("best_mainline_strength") or 0)
        trend_state = gate.get("trend_state") or "normal"
        if gate["state"] == "neutral":
            return min(2 if score >= 0.70 and qualified >= 2 else 1, qualified, config.max_pick)
        if trend_state == "main_uptrend":
            if score >= 0.86 and best_strength >= 0.62 and qualified >= config.main_pick_high:
                return min(config.main_pick_high, qualified, config.max_pick)
            if score >= config.main_expand_score and best_strength >= config.main_expand_strength and qualified >= config.main_pick_mid:
                return min(config.main_pick_mid, qualified, config.max_pick)
            return min(config.main_core_pick, qualified, config.max_pick)
        if trend_state == "constructive":
            if score >= config.constructive_expand_score and best_strength >= config.constructive_expand_strength and qualified >= config.constructive_pick_high:
                return min(config.constructive_pick_high, qualified, config.max_pick)
            return min(3, qualified, config.max_pick)
        if score >= 0.76 and best_strength >= 0.55 and qualified >= 4:
            return min(4, qualified, config.max_pick)
        return min(3, qualified, config.max_pick)

    M.dynamic_pick_limit = tuned_pick_limit


def prepare_windows(windows: list[tuple[str, str, str]]) -> list[PreparedWindow]:
    prepared: list[PreparedWindow] = []
    for label, start, end in windows:
        month_dates, all_trade_dates, history_end = C.trading_dates(start, end)
        all_rows: dict[str, list[dict[str, Any]]] = {}
        mainline_history: dict[str, list[str]] = {}
        for date in month_dates:
            rows, _rejects = M.normalize_pool_rows(date)
            all_rows[date] = rows
            mainline_history[date] = M.infer_mainline_industries(rows)
            time.sleep(0.005)
        prepared.append(
            PreparedWindow(
                label=label,
                start=start,
                end=end,
                month_dates=month_dates,
                all_trade_dates=all_trade_dates,
                history_end=history_end,
                all_rows=all_rows,
                mainline_history=mainline_history,
                kline_cache={},
            )
        )
    return prepared


def run_prepared_window(window: PreparedWindow) -> WindowResult:
    cash = C.INITIAL_CAPITAL
    locked_cash: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []

    for date in window.month_dates:
        released_today = [item for item in locked_cash if item["sell_date"] == date]
        for item in released_today:
            cash += item["sell_net"]
            item["record"]["capital_after_sell"] = cash
            item["record"]["cumulative_return_pct"] = (cash / C.INITIAL_CAPITAL - 1) * 100
        locked_cash = [item for item in locked_cash if item["sell_date"] != date]

        next_candidates = [item for item in window.all_trade_dates if item > date]
        if not next_candidates:
            continue
        sell_date = next_candidates[0]
        start_capital = cash
        rows = window.all_rows[date]
        mainlines = window.mainline_history[date]
        visible_history, visible_dates = M.visible_history_for_date(date, window.mainline_history, window.month_dates)
        stats = M.mainline_stats(rows, date, mainlines, visible_history, visible_dates)
        gate = M.market_gate(rows, stats)
        graded = M.grade_rows(rows, stats, gate)
        tradeable_rows = [row for row in graded if M.can_pick(row, gate)]
        picks = tradeable_rows[: M.dynamic_pick_limit(gate, tradeable_rows)]
        allocations = C.allocation_plan(picks, start_capital, gate)
        allocation = sum(allocations) / len(allocations) if allocations else 0.0
        executed: list[dict[str, Any]] = []
        skipped: list[str] = []

        for pick, allocation in zip(picks, allocations):
            code = pick["code"]
            if code not in window.kline_cache:
                window.kline_cache[code] = M.fetch_kline(code, window.start, window.history_end)
                time.sleep(0.005)
            rows_by_date = {row["date"]: row for row in window.kline_cache[code]}
            if date not in rows_by_date or sell_date not in rows_by_date:
                reason = "缺少买卖日K线"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(C.empty_candidate_record(date, sell_date, pick, gate, allocation, "跳过", reason))
                continue
            buy_row = rows_by_date[date]
            buy_price = float(buy_row["close"])
            actual_sell_date, sell_time, sell_price, hold_days, exit_rule = C.resolve_sell_after_limit_hold(
                rows_by_date, window.all_trade_dates, sell_date, window.history_end
            )
            if sell_price <= 0:
                reason = "缺少续持卖出K线"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(
                    C.empty_candidate_record(
                        date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, None, actual_sell_date, sell_time, hold_days, exit_rule
                    )
                )
                continue
            if C.is_limit_up_unbuyable(pick, buy_price, buy_row):
                reason = "涨停不可买入"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(
                    C.empty_candidate_record(
                        date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule
                    )
                )
                continue
            quantity = C.round_lot_quantity(allocation / (1 + C.COMMISSION_RATE), buy_price)
            if quantity <= 0:
                reason = "分配资金不足一手"
                skipped.append(f"{pick['name']}{reason}")
                candidates.append(
                    C.empty_candidate_record(
                        date, sell_date, pick, gate, allocation, "跳过", reason, buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule
                    )
                )
                continue
            buy_amount = quantity * buy_price
            buy_commission = buy_amount * C.COMMISSION_RATE
            buy_total_cost = buy_amount + buy_commission
            sell_amount = quantity * sell_price
            sell_commission = sell_amount * C.COMMISSION_RATE
            stamp_duty = sell_amount * C.STAMP_DUTY_RATE
            gross_profit = sell_amount - buy_amount
            net_profit = sell_amount - sell_commission - stamp_duty - buy_total_cost
            record = C.empty_candidate_record(
                date, sell_date, pick, gate, allocation, "成交", "", buy_price, sell_price, actual_sell_date, sell_time, hold_days, exit_rule
            )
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
        cumulative_return = (cash / C.INITIAL_CAPITAL - 1) * 100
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
        item["record"]["cumulative_return_pct"] = (cash / C.INITIAL_CAPITAL - 1) * 100

    summary = C.summarize(trades, candidates, ledger, C.INITIAL_CAPITAL, cash, C.COMMISSION_RATE, C.STAMP_DUTY_RATE)
    return WindowResult(
        window=window.label,
        total_return_pct=float(summary["total_return_pct"]),
        win_rate=float(summary["win_rate"]),
        trade_count=int(summary["trade_count"]),
        traded_day_count=int(summary["traded_day_count"]),
        avg_trade_return=float(summary["avg_trade_return"]),
        worst_trade=float(summary["worst_trade"]),
        final_capital=float(summary["final_capital"]),
    )


def run_config(config: GridConfig, windows: list[PreparedWindow]) -> tuple[list[WindowResult], dict[str, float]]:
    patch_model(config)
    results = [run_prepared_window(window) for window in windows]
    metrics = score_results(results)
    return results, metrics


def score_results(results: list[WindowResult]) -> dict[str, float]:
    returns = [item.total_return_pct for item in results]
    win_rates = [item.win_rate for item in results]
    trade_counts = [item.trade_count for item in results]
    worst_trades = [item.worst_trade for item in results]
    avg_return = sum(returns) / len(returns)
    min_return = min(returns)
    avg_win = sum(win_rates) / len(win_rates)
    avg_trades = sum(trade_counts) / len(trade_counts)
    worst_trade = min(worst_trades)
    dispersion = max(returns) - min(returns)
    score = (
        avg_return * 1.00
        + min_return * 0.75
        + avg_win * 0.08
        + min(avg_trades, 45) * 0.05
        + worst_trade * 0.60
        - dispersion * 0.08
    )
    if min_return < 10:
        score -= 25
    if avg_trades < 10:
        score -= 8
    return {
        "score": score,
        "avg_return": avg_return,
        "min_return": min_return,
        "avg_win_rate": avg_win,
        "avg_trade_count": avg_trades,
        "worst_trade": worst_trade,
        "return_dispersion": dispersion,
    }


def candidate_grid(limit: int | None = None) -> list[GridConfig]:
    base = preset_current()
    variants: list[GridConfig] = [base]
    raw = itertools.product(
        [(3, 6), (2, 3, 6), (3, 4, 6)],
        [(2, 4), (2, 3, 4), (2, 4, 6)],
        [(4,), (3, 4), ()],
        [0.82, 0.84, 0.85, 0.86],
        [0.76, 0.78, 0.80],
        [0.76, 0.78, 0.80],
        [5.0, 5.2],
        [8.8, 9.1],
        [9.2, 9.35, 9.5],
        [4.0, 4.5, 5.0],
        [15.0, 16.5, 18.0],
        [0.50, 0.52],
        [0.72, 0.74],
        [0.76, 0.78],
        [6, 8, 10],
        [0.80, 0.82, 0.84],
        [0.56, 0.58, 0.60],
        [3, 4],
        [5, 6, 8],
        [8, 10],
        [0.74, 0.76],
        [0.50, 0.52],
        [4, 5, 6],
    )
    seen = {json.dumps(asdict(base), sort_keys=True, ensure_ascii=False)}
    for idx, (
        base_days,
        main_extra_days,
        constructive_extra_days,
        day2_gate,
        day4_gate,
        min_factor,
        pct_low,
        normal_pct_high,
        main_pct_high,
        turn_low,
        turn_high,
        strength_low,
        normal_strength_high,
        main_strength_high,
        max_pick,
        main_expand_score,
        main_expand_strength,
        main_core_pick,
        main_pick_mid,
        main_pick_high,
        constructive_expand_score,
        constructive_expand_strength,
        constructive_pick_high,
    ) in enumerate(raw, start=1):
        if main_pick_mid > main_pick_high or main_pick_high > max_pick:
            continue
        if main_core_pick > main_pick_mid:
            continue
        config = GridConfig(
            name=f"grid_{idx:05d}",
            base_days=base_days,
            main_extra_days=main_extra_days,
            constructive_extra_days=constructive_extra_days,
            day2_gate=day2_gate,
            day4_gate=day4_gate,
            min_factor=min_factor,
            pct_low=pct_low,
            normal_pct_high=normal_pct_high,
            main_pct_high=main_pct_high,
            constructive_pct_high=max(normal_pct_high, min(main_pct_high, 9.1)),
            normal_turn_low=turn_low,
            normal_turn_high=min(turn_high, 16.5),
            main_turn_low=max(4.0, turn_low - 1.0),
            main_turn_high=turn_high,
            constructive_turn_low=max(4.5, turn_low - 0.5),
            constructive_turn_high=min(turn_high, 16.5),
            strength_low=strength_low,
            normal_strength_high=normal_strength_high,
            healthy_strength_high=max(main_strength_high, normal_strength_high),
            main_strength_high=main_strength_high,
            constructive_strength_high=min(main_strength_high, 0.76),
            max_pick=max_pick,
            main_expand_score=main_expand_score,
            main_expand_strength=main_expand_strength,
            main_core_pick=main_core_pick,
            main_pick_mid=main_pick_mid,
            main_pick_high=main_pick_high,
            constructive_expand_score=constructive_expand_score,
            constructive_expand_strength=constructive_expand_strength,
            constructive_pick_high=constructive_pick_high,
        )
        key = json.dumps(asdict(config) | {"name": ""}, sort_keys=True, ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        variants.append(config)
        if limit and len(variants) >= limit:
            break
    return variants


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = result_fieldnames()
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def append_csv(path: Path, row: dict[str, Any], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def load_existing_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def result_fieldnames(windows: list[tuple[str, str, str]] = DEFAULT_WINDOWS) -> list[str]:
    fields = [f"cfg_{key}" for key in asdict(preset_current()).keys()]
    fields.extend(["score", "avg_return", "min_return", "avg_win_rate", "avg_trade_count", "worst_trade", "return_dispersion"])
    for label, _start, _end in windows:
        fields.extend(
            [
                f"{label}_return",
                f"{label}_win_rate",
                f"{label}_trade_count",
                f"{label}_traded_day_count",
                f"{label}_avg_trade_return",
                f"{label}_worst_trade",
                f"{label}_final_capital",
            ]
        )
    return fields


def flatten(config: GridConfig, results: list[WindowResult], metrics: dict[str, float]) -> dict[str, Any]:
    row: dict[str, Any] = {f"cfg_{key}": value for key, value in asdict(config).items()}
    row.update(metrics)
    for result in results:
        prefix = result.window
        row[f"{prefix}_return"] = result.total_return_pct
        row[f"{prefix}_win_rate"] = result.win_rate
        row[f"{prefix}_trade_count"] = result.trade_count
        row[f"{prefix}_traded_day_count"] = result.traded_day_count
        row[f"{prefix}_avg_trade_return"] = result.avg_trade_return
        row[f"{prefix}_worst_trade"] = result.worst_trade
        row[f"{prefix}_final_capital"] = result.final_capital
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description="Grid-search tail-close overnight parameters without future leakage.")
    parser.add_argument("--limit", type=int, default=240, help="Maximum configs to evaluate, including current baseline.")
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument(
        "--output",
        default=str(REPO_ROOT / "data" / "workspace" / "outputs" / "debug_outputs" / "tail_close_optimization" / "grid_search_results.csv"),
    )
    args = parser.parse_args()
    output = Path(args.output)
    existing_rows = load_existing_rows(output)
    done_names = {str(row.get("cfg_name")) for row in existing_rows}
    windows = prepare_windows(DEFAULT_WINDOWS)
    rows: list[dict[str, Any]] = existing_rows[:]
    fieldnames = result_fieldnames()
    start_time = time.time()
    for index, config in enumerate(candidate_grid(args.limit), start=1):
        if config.name in done_names:
            continue
        results, metrics = run_config(config, windows)
        row = flatten(config, results, metrics)
        rows.append(row)
        done_names.add(config.name)
        append_csv(output, row, fieldnames)
        print(
            json.dumps(
                {
                    "index": index,
                    "name": config.name,
                    "score": round(metrics["score"], 4),
                    "avg_return": round(metrics["avg_return"], 4),
                    "min_return": round(metrics["min_return"], 4),
                    "avg_win_rate": round(metrics["avg_win_rate"], 4),
                    "avg_trade_count": round(metrics["avg_trade_count"], 2),
                },
                ensure_ascii=False,
            )
        )
    rows.sort(key=lambda item: float(item["score"]), reverse=True)
    write_csv(output, rows)
    top_rows = rows[: args.top]
    top_output = output.with_name(output.stem + "_top.json")
    top_output.write_text(json.dumps(top_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "top_output": str(top_output),
                "evaluated": len(rows),
                "elapsed_sec": round(time.time() - start_time, 2),
                "best": top_rows[0] if top_rows else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
