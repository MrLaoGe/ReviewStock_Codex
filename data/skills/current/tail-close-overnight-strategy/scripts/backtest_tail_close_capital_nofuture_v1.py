from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import openpyxl


MODEL_RULE = "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold_nofuture_v1"


def load_capital_module() -> Any:
    script = Path(__file__).resolve().with_name("backtest_tail_close_capital.py")
    spec = importlib.util.spec_from_file_location("tail_close_capital_nofuture_source", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load capital backtest module: {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


C = load_capital_module()
REPO_ROOT = C.REPO_ROOT
INITIAL_CAPITAL = C.INITIAL_CAPITAL
COMMISSION_RATE = C.COMMISSION_RATE
STAMP_DUTY_RATE = C.STAMP_DUTY_RATE


def output_name(start: str, end: str) -> str:
    return f"tail_close_overnight_capital_backtest_{C.M.display_date(start)}_{C.M.display_date(end)}_nofuture_v1.xlsx"


def write_nofuture_metadata(path: Path) -> None:
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    ws.append(("模型版本", MODEL_RULE))
    ws.append(("版本说明", "独立 nofuture_v1 入口；原始回测脚本不改动。"))
    ws.append(("决策数据边界", "T 日买入决策只使用 T 日及以前的活跃池、主线历史和市场门控。"))
    ws.append(("未来数据用途", "T+1 及以后 K 线仅用于卖出结算、涨停续持和绩效统计。"))
    C.style_sheet(ws)
    wb.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="No-future v1 capital backtest for tail-close overnight scalp.")
    parser.add_argument("--start", default="2025-06-01")
    parser.add_argument("--end", default="2026-06-01")
    parser.add_argument("--capital", type=float, default=INITIAL_CAPITAL)
    parser.add_argument("--commission-rate", type=float, default=COMMISSION_RATE)
    parser.add_argument("--stamp-duty-rate", type=float, default=STAMP_DUTY_RATE)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    output = args.output or (REPO_ROOT / output_name(args.start, args.end))
    output.parent.mkdir(parents=True, exist_ok=True)
    trades, candidates, ledger, summary = C.run_backtest(
        args.start,
        args.end,
        args.capital,
        args.commission_rate,
        args.stamp_duty_rate,
    )
    C.write_excel(output, trades, candidates, ledger, summary, args.start, args.end)
    write_nofuture_metadata(output)
    payload = {
        "output": str(output),
        "model_rule": MODEL_RULE,
        "no_future_guard": {
            "decision_data_cutoff": "T-day and earlier only",
            "future_kline_usage": "settlement, limit-up hold, and performance measurement only",
        },
        **summary,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
