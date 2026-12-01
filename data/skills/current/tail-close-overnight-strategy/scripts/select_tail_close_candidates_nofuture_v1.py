from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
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


def load_original_select() -> Any:
    script = SCRIPT_DIR / "select_tail_close_candidates.py"
    spec = importlib.util.spec_from_file_location("tail_close_select_original", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load select helper: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = load_original_select()


def mmdd_to_date(value: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    if re.fullmatch(r"\d{4}", value):
        return f"2026-{value[:2]}-{value[2:]}"
    raise ValueError("date must be YYYY-MM-DD or MMDD")


def display_date(value: str) -> str:
    return value[5:7] + value[8:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else value


def market_grade_path(date: str) -> Path:
    return WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade_nofuture_v1.json"


def ensure_market_grade(date: str, auto_update: bool) -> Path:
    path = market_grade_path(date)
    if path.exists():
        return path
    if not auto_update:
        raise FileNotFoundError(f"No-future market grade missing: {path}")
    subprocess.run(
        [sys.executable, str(SCRIPT_DIR / "update_tail_close_market_nofuture_v1.py"), "--date", date],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def render_selection(payload: dict[str, Any], picks: list[dict[str, Any]]) -> str:
    if not picks:
        candidates = sorted(payload.get("candidates", []), key=lambda item: item.get("buy_factor", 0), reverse=True)
        reasons = []
        gate = payload.get("market_gate", {})
        if gate.get("state") == "avoid":
            reasons.append("市场门控为 avoid，取消尾盘交易")
        else:
            reasons.append("没有候选达到 nofuture_v1 买入强度阈值，不为数量补票")
        text = S.render_no_trade(payload, candidates, reasons)
    else:
        text = S.render_selection(payload, picks)
    return text.replace("尾盘隔夜超短", "尾盘隔夜超短 nofuture_v1", 1)


def select_candidates(date: str, auto_update: bool, max_pick: int) -> dict[str, Any]:
    path = ensure_market_grade(date, auto_update)
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    gate = payload.get("market_gate", {})
    candidates = sorted(payload.get("candidates", []), key=lambda item: item.get("buy_factor", 0), reverse=True)
    tradeable_rows = [row for row in candidates if S.can_pick(row, gate)]
    picks = tradeable_rows[: S.dynamic_pick_limit(gate, tradeable_rows, max_pick)]
    text = render_selection(payload, picks)
    output = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_overnight_selection_nofuture_v1.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    return {
        "date": date,
        "display_date": display_date(date),
        "model_rule": payload.get("model_rule", MODEL_RULE),
        "market_grade": str(path),
        "output": str(output),
        "market_gate": gate,
        "pick_count": len(picks),
        "picks": [{"code": row.get("code"), "name": row.get("name"), "buy_factor": row.get("buy_factor")} for row in picks],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Select no-future v1 tail-close overnight candidates.")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD or MMDD")
    parser.add_argument("--auto-update", action="store_true")
    parser.add_argument("--max-pick", type=int, default=10)
    args = parser.parse_args()
    date = mmdd_to_date(args.date)
    print(json.dumps(select_candidates(date, args.auto_update, max(0, min(args.max_pick, 10))), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
