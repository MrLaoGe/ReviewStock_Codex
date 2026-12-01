from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
SCRIPT_DIR = Path(__file__).resolve().parent


def mmdd_to_date(value: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    if re.fullmatch(r"\d{4}", value):
        return f"2026-{value[:2]}-{value[2:]}"
    raise ValueError("date must be YYYY-MM-DD or MMDD")


def display_date(value: str) -> str:
    return value[5:7] + value[8:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else value


def latest_review_date() -> str:
    reviews = sorted((WORKSPACE / "outputs" / "daily_reviews").glob("*_a_share_review.md"))
    if not reviews:
        raise RuntimeError("No daily review files found")
    return reviews[-1].name[:10]


def market_grade_path(date: str) -> Path:
    return WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade.json"


def ensure_market_grade(date: str, auto_update: bool) -> Path:
    path = market_grade_path(date)
    if path.exists():
        return path
    if not auto_update:
        raise FileNotFoundError(f"Market grade missing: {path}. Run 更新市场 first.")
    subprocess.run(
        [sys.executable, str(SCRIPT_DIR / "update_tail_close_market.py"), "--date", date],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def priority(factor: float) -> str:
    if factor >= 0.92:
        return "最高"
    if factor >= 0.78:
        return "核心"
    if factor >= 0.64:
        return "观察"
    return "剔除"


def gate_state_label(value: Any) -> str:
    return {
        "strong": "强势",
        "neutral": "中性",
        "avoid": "回避",
    }.get(str(value or ""), str(value or "-"))


def trend_state_label(value: Any) -> str:
    return {
        "main_uptrend": "主升",
        "constructive": "建设性",
        "weak": "偏弱",
        "normal": "常态",
    }.get(str(value or ""), str(value or "常态"))


def confidence(row: dict[str, Any], gate: dict[str, Any]) -> str:
    if gate.get("state") == "strong" and row.get("grade") == "重点关注" and row.get("buy_factor", 0) >= 0.78:
        return "高"
    if row.get("buy_factor", 0) >= 0.64:
        return "中"
    return "低"


def can_pick(row: dict[str, Any], gate: dict[str, Any]) -> bool:
    factor = float(row.get("buy_factor") or 0)
    if gate.get("state") == "avoid":
        return False
    if not row.get("executable", True):
        return False
    if not row.get("final_setup", False):
        return False
    if gate.get("state") == "neutral":
        return factor >= 0.88 and row.get("grade") == "重点关注"
    return factor >= 0.78 and row.get("grade") == "重点关注"


def dynamic_pick_limit(gate: dict[str, Any], tradeable_rows: list[dict[str, Any]], hard_max: int) -> int:
    hard_max = max(0, min(hard_max, 10))
    if gate.get("state") == "avoid" or not tradeable_rows or hard_max <= 0:
        return 0
    qualified = len(tradeable_rows)
    score = float(gate.get("score") or 0)
    best_strength = float(gate.get("best_mainline_strength") or 0)
    trend_state = gate.get("trend_state") or "normal"
    if gate.get("state") == "neutral":
        return min(2 if score >= 0.70 and qualified >= 2 else 1, qualified, hard_max)
    if trend_state == "main_uptrend":
        if score >= 0.88 and best_strength >= 0.66 and qualified >= 8:
            return min(10, qualified, hard_max)
        if score >= 0.86 and best_strength >= 0.62 and qualified >= 5:
            return min(5, qualified, hard_max)
        return min(3, qualified, hard_max)
    if trend_state == "constructive":
        if score >= 0.82 and best_strength >= 0.58 and qualified >= 5:
            return min(5, qualified, hard_max)
        return min(3, qualified, hard_max)
    if score >= 0.82 and best_strength >= 0.60 and qualified >= 4:
        return min(4, qualified, hard_max)
    return min(3, qualified, hard_max)


def risk_line(row: dict[str, Any]) -> str:
    pct = float(row.get("pct") or 0)
    if pct >= 9.5:
        return "涨停开板价/分时均价线"
    return "尾盘承接位或分时均价线"


def render_no_trade(payload: dict[str, Any], candidates: list[dict[str, Any]], reasons: list[str]) -> str:
    gate = payload.get("market_gate", {})
    lines = [
        f"# {payload.get('display_date') or display_date(payload['date'])} 尾盘隔夜超短",
        "",
        "## 今日尾盘不交易",
        "",
        f"- 市场门控：{gate_state_label(gate.get('state'))}，强度 {gate.get('score')}",
        f"- 主线强度：最佳主线强度 {gate.get('best_mainline_strength')}",
        f"- 候选质量：重点关注 {payload.get('grade_counts', {}).get('重点关注', 0)}，关注 {payload.get('grade_counts', {}).get('关注', 0)}",
    ]
    for reason in reasons:
        lines.append(f"- 阻断原因：{reason}")
    if candidates:
        top = candidates[0]
        lines.append(f"- 最高候选：{top.get('name')} {top.get('code')}，买入强度 {top.get('buy_factor'):.5f}，评级 {top.get('grade')}")
    lines.extend(["", "该结论用于模型验证和纪律训练，不构成投资建议。"])
    return "\n".join(lines) + "\n"


def render_selection(payload: dict[str, Any], picks: list[dict[str, Any]]) -> str:
    gate = payload.get("market_gate", {})
    lines = [
        f"# {payload.get('display_date') or display_date(payload['date'])} 尾盘隔夜超短",
        "",
        "## 市场门控",
        "",
        f"- 状态：{gate_state_label(gate.get('state'))}，强度 {gate.get('score')}",
        f"- 趋势档：{trend_state_label(gate.get('trend_state'))}",
        f"- 活跃候选：{gate.get('eligible_active_count')}，涨停 {gate.get('limit_up_count')}，炸板 {gate.get('bomb_count')}",
        "",
        "## 尾盘选股",
        "",
        "| 优先级 | 买入强度 | 股票 | 代码 | 市场评级 | 主线/生命周期 | 尾盘买入触发 | 确认条件 | 次日卖出触发 | 风险线 | 失效条件 | 数据可信度 |",
        "| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in picks:
        factor = float(row.get("buy_factor") or 0)
        lifecycle = []
        for key, value in (row.get("lifecycle") or {}).items():
            caution = "节奏留意" if value.get("fibonacci_caution") else "正常"
            lifecycle.append(f"{key}{value.get('days')}日/{caution}")
        mainline = "、".join(row.get("mainline_match") or []) or row.get("industry") or "-"
        if lifecycle:
            mainline = f"{mainline}；" + "，".join(lifecycle)
        lines.append(
            f"| {priority(factor)} | {factor:.5f} | {row.get('name')} | {row.get('code')} | {row.get('grade')} | "
            f"{mainline} | 14:30后站稳分时均价线并维持强势承接 | 收盘接近日内高位，板块核心不跳水，成交不是尾盘偷拉 | "
            "高开冲高无量/跌破开盘价/跌破分时均价线触发卖出 | "
            f"{risk_line(row)} | 指数跳水、板块核心跳水、个股尾盘压回 | {confidence(row, gate)} |"
        )
    lines.extend(["", "以上为条件信号，用于模型验证和纪律训练，不构成投资建议。"])
    return "\n".join(lines) + "\n"


def select_candidates(date: str, auto_update: bool, max_pick: int) -> dict[str, Any]:
    path = ensure_market_grade(date, auto_update)
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    gate = payload.get("market_gate", {})
    candidates = sorted(payload.get("candidates", []), key=lambda item: item.get("buy_factor", 0), reverse=True)
    reasons = []
    if gate.get("state") == "avoid":
        reasons.append("市场门控为回避，取消尾盘交易")
    tradeable_rows = [row for row in candidates if can_pick(row, gate)]
    picks = tradeable_rows[: dynamic_pick_limit(gate, tradeable_rows, max_pick)]
    if not picks and not reasons:
        reasons.append("没有候选达到买入强度阈值，不为数量补票")
    text = render_no_trade(payload, candidates, reasons) if not picks else render_selection(payload, picks)
    output = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_overnight_selection.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    return {
        "date": date,
        "display_date": display_date(date),
        "market_grade": str(path),
        "output": str(output),
        "market_gate": gate,
        "pick_count": len(picks),
        "picks": [{"code": row.get("code"), "name": row.get("name"), "buy_factor": row.get("buy_factor")} for row in picks],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Select 0-10 tail-close overnight candidates from market grade.")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD or MMDD; defaults to latest daily review")
    parser.add_argument("--auto-update", action="store_true", help="Run 更新市场 automatically if market grade is missing")
    parser.add_argument("--max-pick", type=int, default=10)
    args = parser.parse_args()
    date = mmdd_to_date(args.date) if args.date else latest_review_date()
    print(json.dumps(select_candidates(date, args.auto_update, max(0, min(args.max_pick, 10))), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
