from __future__ import annotations

from typing import Any

from .market_data import label_rows_by_date


def identify_mainlines(market_data: dict[str, Any], required_labels: set[str] | None = None) -> list[dict[str, Any]]:
    if not market_data.get("available"):
        return []

    current_date = market_data.get("reference_date") or market_data["target_date"]
    label_map = label_rows_by_date(market_data)
    mainlines: list[dict[str, Any]] = []
    for label, rows_by_date in label_map.items():
        current_rows = rows_by_date.get(current_date, [])
        if not current_rows:
            continue
        previous_dates = [date for date in market_data.get("dates", []) if date < current_date]
        previous_counts = [len(rows_by_date.get(date, [])) for date in previous_dates]
        previous_avg = sum(previous_counts) / len(previous_counts) if previous_counts else 0.0
        qsgc = [row for row in current_rows if "qsgc" in row.get("pools", [])]
        ztgc = [row for row in current_rows if "ztgc" in row.get("pools", [])]
        zbgc = [row for row in current_rows if "zbgc" in row.get("pools", [])]
        amount_yi = sum(float(row.get("amount_yi") or 0) for row in current_rows)
        avg_pct = sum(float(row.get("pct") or 0) for row in current_rows) / len(current_rows)
        persistence_days = sum(1 for date in market_data.get("dates", []) if rows_by_date.get(date))
        count_growth = len(current_rows) - previous_avg
        bomb_ratio = len(zbgc) / max(len(ztgc) + len(qsgc), 1)
        strength = (
            min(len(current_rows) * 5.0, 28.0)
            + min(len(qsgc) * 4.0, 20.0)
            + min(len(ztgc) * 5.0, 18.0)
            + min(amount_yi / 10.0, 14.0)
            + min(persistence_days * 4.0, 12.0)
            + (8.0 if count_growth > 0 else 0.0)
            - min(bomb_ratio * 30.0, 22.0)
        )
        strength = int(max(0, min(100, round(strength))))
        phase = phase_for(persistence_days, count_growth, bomb_ratio, strength)
        role = "main_attack" if strength >= 65 and phase in {"confirm", "main-rise", "divergence"} else ("rotation" if strength >= 45 else "noise")
        risk_evidence = []
        if bomb_ratio >= 0.35:
            risk_evidence.append(f"炸板占比偏高 {bomb_ratio:.2f}")
        if previous_avg and len(current_rows) < previous_avg * 0.65:
            risk_evidence.append(f"活跃股数量较近期均值收缩 {len(current_rows)}/{previous_avg:.1f}")
        mainlines.append(
            {
                "name": label,
                "strength": strength,
                "phase": phase,
                "lifecycle_day": persistence_days,
                "role": role,
                "current_active_count": len(current_rows),
                "strong_count": len(qsgc),
                "limit_up_count": len(ztgc),
                "bomb_count": len(zbgc),
                "amount_yi": round(amount_yi, 2),
                "avg_pct": round(avg_pct, 2),
                "persistence_days": persistence_days,
                "capital_proxy": "active_pool_amount",
                "core_evidence": [
                    f"当前活跃 {len(current_rows)} 只，强势池 {len(qsgc)} 只，涨停池 {len(ztgc)} 只，炸板池 {len(zbgc)} 只",
                    f"活跃成交额代理 {amount_yi:.2f} 亿，平均涨幅 {avg_pct:.2f}%，近 {len(market_data.get('dates', []))} 个样本日出现 {persistence_days} 日",
                ],
                "risk_evidence": risk_evidence,
                "failure_signal": ["强势池连续收缩", "炸板占比继续上升", "核心高开低走且次日不修复"],
            }
        )
    ranked = sorted(mainlines, key=lambda item: (item["strength"], item["amount_yi"]), reverse=True)
    if not required_labels:
        return ranked[:8]
    selected = ranked[:8]
    selected_names = {str(item.get("name") or "") for item in selected}
    selected.extend(item for item in ranked if str(item.get("name") or "") in required_labels and str(item.get("name") or "") not in selected_names)
    return selected


def phase_for(persistence_days: int, count_growth: float, bomb_ratio: float, strength: int) -> str:
    if strength < 35:
        return "fade"
    if bomb_ratio >= 0.55:
        return "late"
    if count_growth < -2:
        return "divergence"
    if persistence_days <= 1:
        return "launch"
    if persistence_days <= 3:
        return "confirm"
    return "main-rise"
