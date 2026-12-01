from __future__ import annotations

import argparse
import importlib.util
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


MODEL_RULE = "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold_nofuture_v1"


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
SCRIPT_DIR = Path(__file__).resolve().parent


def load_month_module() -> Any:
    script = SCRIPT_DIR / "backtest_tail_close_month.py"
    spec = importlib.util.spec_from_file_location("tail_close_month_nofuture_source", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load no-future source module: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = load_month_module()


def mmdd_to_date(value: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    if re.fullmatch(r"\d{4}", value):
        return f"2026-{value[:2]}-{value[2:]}"
    raise ValueError("date must be YYYY-MM-DD or MMDD")


def display_date(value: str) -> str:
    return value[5:7] + value[8:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else value


def default_date() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def history_start(date: str, lookback_days: int = 45) -> str:
    dt = datetime.strptime(date, "%Y-%m-%d")
    return (dt - timedelta(days=lookback_days)).strftime("%Y-%m-%d")


def visible_market_history(date: str) -> tuple[dict[str, list[str]], list[str]]:
    dates = M.fetch_index_dates(history_start(date), date)
    dates = [item for item in dates if item <= date]
    if date not in dates:
        dates.append(date)
        dates.sort()
    history: dict[str, list[str]] = {}
    for item in dates:
        rows, _rejects = M.normalize_pool_rows(item)
        history[item] = M.infer_mainline_industries(rows)
    visible_history, visible_dates = M.visible_history_for_date(date, history, dates)
    return visible_history, visible_dates


def update_market(date: str) -> dict[str, Any]:
    rows, reject_counts = M.normalize_pool_rows(date)
    visible_history, visible_dates = visible_market_history(date)
    mainlines = visible_history.get(date) or M.infer_mainline_industries(rows)
    stats = M.mainline_stats(rows, date, mainlines, visible_history, visible_dates)
    gate = M.market_gate(rows, stats)
    graded = M.grade_rows(rows, stats, gate)
    grade_counts: dict[str, int] = {}
    for row in graded:
        label = str(row.get("grade") or "")
        grade_counts[label] = grade_counts.get(label, 0) + 1
        row["model_rule"] = MODEL_RULE
    payload = {
        "date": date,
        "display_date": display_date(date),
        "model_rule": MODEL_RULE,
        "no_future_guard": {
            "decision_data_cutoff": "T日及以前强势池/涨停池/炸板池；不读取T日日终复盘文本",
            "mainline_source": "T日及以前活跃池行业推断",
            "future_kline_usage": "本市场分级文件不读取T+1 K线",
        },
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "market_gate": gate,
        "mainlines": mainlines,
        "mainline_stats": stats,
        "grade_counts": grade_counts,
        "reject_counts": reject_counts,
        "candidates": graded,
    }
    output = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade_nofuture_v1.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="No-future v1 tail-close market update.")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD or MMDD; defaults to today")
    args = parser.parse_args()
    date = mmdd_to_date(args.date) if args.date else default_date()
    payload = update_market(date)
    print(
        json.dumps(
            {
                "date": payload["date"],
                "model_rule": MODEL_RULE,
                "output": str(WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade_nofuture_v1.json"),
                "market_gate": payload["market_gate"],
                "grade_counts": payload["grade_counts"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
