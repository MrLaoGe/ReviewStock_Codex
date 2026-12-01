from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


FIB_DAYS = {1, 2, 3, 5, 8, 13, 21}
TRADEABLE_LIFECYCLE_DAYS = {3, 6}
MAINLINE_KEYWORDS = [
    "AI硬件",
    "数据中心",
    "商业航天",
    "光通信",
    "光模块",
    "机器人",
    "通用设备",
    "电力设备",
    "电网设备",
    "储能",
    "军工",
    "PCB",
    "CPO",
    "算力",
    "新材料",
    "锂矿",
    "稀土",
    "半导体",
    "元件",
    "通信",
    "电力",
    "芯片",
    "金属材料",
]
POSITIVE_REVIEW_WORDS = ("增强", "扩散", "回流", "主线", "承接", "活跃", "继续")
CAUTION_REVIEW_WORDS = ("分化", "震荡", "退潮", "跳水", "兑现", "冲高回落", "弱修复", "破位", "谨慎")


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"


def load_zhitu_pool() -> Any:
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTokenPool(REPO_ROOT)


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


def read_review(date: str) -> str:
    path = WORKSPACE / "outputs" / "daily_reviews" / f"{date}_a_share_review.md"
    if path.exists():
        return path.read_text(encoding="utf-8-sig", errors="ignore")
    fallback_parts: list[str] = []
    fallback_paths = [
        WORKSPACE / "inputs" / "premarket_plans" / f"{date}_premarket_plan.md",
        WORKSPACE / "inputs" / "intraday_notes" / f"{date}_intraday_notes.md",
    ]
    for fallback_path in fallback_paths:
        if fallback_path.exists():
            fallback_parts.append(fallback_path.read_text(encoding="utf-8-sig", errors="ignore"))
    return "\n\n".join(fallback_parts)


def recent_review_dates(date: str, lookback: int = 21) -> list[str]:
    reviews = sorted(path.name[:10] for path in (WORKSPACE / "outputs" / "daily_reviews").glob("*_a_share_review.md"))
    reviews = [item for item in reviews if item <= date]
    return reviews[-lookback:]


def token_set(text: str) -> set[str]:
    return {keyword for keyword in MAINLINE_KEYWORDS if keyword in text}


def extract_mainlines(date: str) -> list[str]:
    text = read_review(date)
    if not text:
        return []
    found: list[str] = []
    for keyword in MAINLINE_KEYWORDS:
        if keyword in text:
            found.append(keyword)
    return found[:12]


def lifecycle_days(keyword: str, date: str) -> int:
    count = 0
    for item in reversed(recent_review_dates(date)):
        if keyword in read_review(item):
            count += 1
        else:
            break
    return count


def fetch_pool(pool: Any, name: str, date: str) -> list[dict[str, Any]]:
    data, _meta = pool.request_zhitu(f"hs/pool/{name}/{date}", timeout=20, pause=0.04)
    return data if isinstance(data, list) else []


def code_text(row: dict[str, Any]) -> str:
    return re.sub(r"\D", "", str(row.get("dm") or row.get("code") or ""))[:6].zfill(6)


def hard_reject(row: dict[str, Any]) -> str | None:
    code = code_text(row)
    name = str(row.get("mc") or row.get("name") or "").upper()
    if not code or code == "000000":
        return "缺少代码"
    if code.startswith("688"):
        return "科创板"
    if code.startswith(("300", "301")):
        return "创业板"
    if "ST" in name or "退" in name:
        return "ST/退市风险"
    cap = market_cap_yi(row)
    if cap is None:
        return "缺少市值"
    if cap < 100:
        return "市值小于100亿"
    return None


def num(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def market_cap_yi(row: dict[str, Any]) -> float | None:
    value = num(row.get("zsz"))
    if value is None:
        return None
    return value / 100000000


def normalize_pool_rows(raw_pools: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    merged: dict[str, dict[str, Any]] = {}
    reject_counts: Counter[str] = Counter()
    for pool_name, rows in raw_pools.items():
        for row in rows:
            reason = hard_reject(row)
            if reason:
                reject_counts[reason] += 1
                continue
            code = code_text(row)
            target = merged.setdefault(
                code,
                {
                    "code": code,
                    "name": row.get("mc") or "",
                    "industry": row.get("hy") or "",
                    "pools": [],
                    "raw": {},
                },
            )
            target["pools"].append(pool_name)
            target["raw"].update({key: row.get(key) for key in row})
            target["market_cap_yi"] = market_cap_yi(row)
            target["pct"] = num(row.get("zf") or row.get("zdf")) or 0.0
            target["amount"] = num(row.get("cje")) or 0.0
            target["turnover"] = num(row.get("hs")) or 0.0
            target["limit_count"] = parse_limit_count(row.get("tj"))
    return list(merged.values()), dict(reject_counts)


def parse_limit_count(value: Any) -> int:
    text = str(value or "")
    match = re.search(r"(\d+)", text)
    return int(match.group(1)) if match else 0


def row_tokens(row: dict[str, Any]) -> set[str]:
    text = " ".join(str(row.get(key) or "") for key in ("name", "industry"))
    raw = row.get("raw") or {}
    text += " " + " ".join(str(raw.get(key) or "") for key in ("hy", "rx"))
    return token_set(text)


def mainline_stats(rows: list[dict[str, Any]], date: str, mainlines: list[str]) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = {}
    for keyword in mainlines:
        matched = [row for row in rows if keyword in row_tokens(row) or keyword in str(row.get("industry") or "")]
        zt = [row for row in matched if "ztgc" in row["pools"]]
        zb = [row for row in matched if "zbgc" in row["pools"]]
        qsg = [row for row in matched if "qsgc" in row["pools"]]
        days = lifecycle_days(keyword, date)
        concentration = min(len(matched) / max(len(rows), 1) * 4.0, 1.0)
        limit_quality = min(len(zt) / 6.0, 1.0)
        strong_quality = min(len(qsg) / 12.0, 1.0)
        bomb_penalty = min(len(zb) / max(len(zt) + len(qsg), 1), 0.35)
        avg_pct = sum(float(row.get("pct") or 0) for row in matched) / len(matched) if matched else 0.0
        limit_density = len(zt) / max(len(matched), 1)
        bomb_ratio = len(zb) / max(len(zt) + len(qsg), 1)
        review_text = read_review(date)
        review_bonus = 0.08 if any(word in review_text for word in POSITIVE_REVIEW_WORDS) else 0.0
        review_penalty = 0.10 if any(word in review_text for word in CAUTION_REVIEW_WORDS) else 0.0
        lifecycle_factor = lifecycle_factor_for_days(days)
        strength = clamp(
            0.28 * concentration
            + 0.24 * limit_quality
            + 0.24 * strong_quality
            + 0.16 * lifecycle_factor
            + review_bonus
            - review_penalty
            - bomb_penalty,
            0,
            0.99999,
        )
        stats[keyword] = {
            "keyword": keyword,
            "eligible_count": len(matched),
            "limit_up_count": len(zt),
            "strong_count": len(qsg),
            "bomb_count": len(zb),
            "avg_pct": round(avg_pct, 5),
            "limit_density": round(limit_density, 5),
            "bomb_ratio": round(bomb_ratio, 5),
            "lifecycle_days": days,
            "fibonacci_caution": days in FIB_DAYS,
            "strength": round(strength, 5),
        }
    return stats


def lifecycle_factor_for_days(days: int) -> float:
    if days <= 0:
        return 0.0
    if days in (1, 2):
        return 0.82
    if days == 3:
        return 0.72
    if days == 5:
        return 0.62
    if days >= 8:
        return 0.45
    return 0.68


def market_gate(date: str, rows: list[dict[str, Any]], stats: dict[str, dict[str, Any]]) -> dict[str, Any]:
    review_text = read_review(date)
    caution_hits = [word for word in CAUTION_REVIEW_WORDS if word in review_text]
    best_strength = max((item["strength"] for item in stats.values()), default=0.0)
    limit_count = sum(1 for row in rows if "ztgc" in row["pools"])
    bomb_count = sum(1 for row in rows if "zbgc" in row["pools"])
    breadth_score = min(len(rows) / 120.0, 1.0)
    limit_score = min(limit_count / 30.0, 1.0)
    bomb_penalty = min(bomb_count / max(limit_count + 1, 1) * 0.35, 0.35)
    caution_penalty = min(len(caution_hits) * 0.04, 0.24)
    score = clamp(0.35 * best_strength + 0.25 * breadth_score + 0.25 * limit_score - bomb_penalty - caution_penalty + 0.10, 0, 0.99999)
    state = "strong" if score >= 0.68 and best_strength >= 0.45 else "neutral"
    if score < 0.48 or best_strength < 0.22 or ("单边下" in review_text and "修复" not in review_text):
        state = "avoid"
    trend_state = market_trend_state(score, len(rows), limit_count, bomb_count, best_strength)
    return {
        "state": state,
        "trend_state": trend_state,
        "score": round(score, 5),
        "eligible_active_count": len(rows),
        "limit_up_count": limit_count,
        "bomb_count": bomb_count,
        "best_mainline_strength": round(best_strength, 5),
        "review_caution_hits": caution_hits,
    }


def market_trend_state(score: float, eligible_count: int, limit_count: int, bomb_count: int, best_strength: float) -> str:
    bomb_ratio = bomb_count / max(limit_count + 1, 1)
    if score >= 0.76 and eligible_count >= 120 and limit_count >= 20 and best_strength >= 0.58 and bomb_ratio <= 0.55:
        return "main_uptrend"
    if score >= 0.64 and eligible_count >= 90 and limit_count >= 14 and best_strength >= 0.48 and bomb_ratio <= 0.70:
        return "constructive"
    if score < 0.42 or limit_count < 6 or best_strength < 0.24:
        return "weak"
    return "normal"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-value))


def is_consecutive_limit_break(row: dict[str, Any]) -> bool:
    pools = set(row.get("pools") or [])
    try:
        limit_count = int(row.get("limit_count") or 0)
    except (TypeError, ValueError):
        limit_count = parse_limit_count(row.get("limit_count"))
    return "zbgc" in pools and limit_count >= 2


def executable_tail_candidate(row: dict[str, Any]) -> bool:
    if "ztgc" in set(row.get("pools") or []):
        return False
    pct = float(row.get("pct") or 0)
    raw = row.get("raw") or {}
    price = num(raw.get("p"))
    limit_price = num(raw.get("ztp"))
    if pct >= 9.7:
        return False
    if price and limit_price and price >= limit_price * 0.995:
        return False
    return True


def healthy_mainline_heat(stat: dict[str, Any] | None) -> bool:
    if not stat:
        return False
    avg_pct = float(stat.get("avg_pct") or 0)
    limit_up_count = int(stat.get("limit_up_count") or 0)
    limit_density = float(stat.get("limit_density") or 0)
    bomb_ratio = float(stat.get("bomb_ratio") or 0)
    return (avg_pct >= 5.2 or limit_up_count >= 5 or limit_density >= 0.18) and bomb_ratio <= 0.26


def mainline_heat_bonus(row: dict[str, Any], matched_stats: list[dict[str, Any]]) -> float:
    if not matched_stats or not executable_tail_candidate(row):
        return 0.0
    stat = max(matched_stats, key=lambda item: float(item.get("strength") or 0))
    bonus = 0.0
    avg_pct = float(stat.get("avg_pct") or 0)
    limit_up_count = int(stat.get("limit_up_count") or 0)
    limit_density = float(stat.get("limit_density") or 0)
    bomb_ratio = float(stat.get("bomb_ratio") or 0)
    strength = float(stat.get("strength") or 0)
    if avg_pct >= 5.2:
        bonus += 0.035
    if avg_pct >= 6.4:
        bonus += 0.025
    if limit_up_count >= 5 or limit_density >= 0.18:
        bonus += 0.045
    if limit_up_count >= 8:
        bonus += 0.020
    if bomb_ratio > 0.26 or strength > 0.84:
        bonus *= 0.4
    return min(bonus, 0.10)


def tradeable_final_setup(row: dict[str, Any], matched_stats: list[dict[str, Any]]) -> bool:
    return not final_setup_reject_reason(row, matched_stats, "normal")


def final_setup_reject_reason(
    row: dict[str, Any],
    matched_stats: list[dict[str, Any]],
    trend_state: str = "normal",
    gate_score: float | None = None,
) -> str:
    if not matched_stats:
        return "no_mainline_stat"
    pools = set(row.get("pools") or [])
    if "qsgc" not in pools:
        return "not_strong_pool"
    if "ztgc" in pools or "zbgc" in pools:
        return "limit_or_bomb_pool"
    if is_consecutive_limit_break(row) or not executable_tail_candidate(row):
        return "not_executable"
    pct = float(row.get("pct") or 0)
    turnover = float(row.get("turnover") or 0)
    main_strength = max((float(item.get("strength") or 0) for item in matched_stats), default=0.0)
    days = max((int(item.get("lifecycle_days") or 0) for item in matched_stats), default=0)
    healthy_heat = any(healthy_mainline_heat(item) for item in matched_stats)
    if trend_state == "main_uptrend":
        pct_low, pct_high = 5.0, 9.35
        turn_low, turn_high = 4.0, 18.0
        lower_strength = 0.50
        upper_strength = 0.78 if healthy_heat else 0.74
        tradeable_days = TRADEABLE_LIFECYCLE_DAYS | {2, 4}
    elif trend_state == "constructive":
        pct_low, pct_high = 5.0, 9.1
        turn_low, turn_high = 4.5, 16.5
        lower_strength = 0.50
        upper_strength = 0.76 if healthy_heat else 0.72
        tradeable_days = TRADEABLE_LIFECYCLE_DAYS | {4}
    else:
        pct_low, pct_high = 5.0, 8.8
        turn_low, turn_high = 5.0, 15.0
        lower_strength = 0.50
        upper_strength = 0.78 if healthy_heat else 0.72
        tradeable_days = TRADEABLE_LIFECYCLE_DAYS
    if not (pct_low <= pct <= pct_high):
        return "pct_range"
    if not (turn_low <= turnover <= turn_high):
        return "turnover_range"
    if not (lower_strength <= main_strength <= upper_strength):
        return "main_strength_range"
    if days not in tradeable_days:
        return "lifecycle_day"
    if days == 2 and gate_score is not None and gate_score < 0.85:
        return "lifecycle_gate_score"
    if days == 4 and gate_score is not None and gate_score < 0.78:
        return "lifecycle_gate_score"
    return ""


def stock_role_score(row: dict[str, Any]) -> float:
    score = 0.16
    pools = set(row["pools"])
    pct = float(row.get("pct") or 0)
    limit_count = int(row.get("limit_count") or 0)
    if "qsgc" in pools and executable_tail_candidate(row):
        score += 0.34
    elif "qsgc" in pools:
        score += 0.14
    if "ztgc" in pools:
        score += 0.10
    if "zbgc" in pools:
        score -= 0.18
    if limit_count >= 2 and "zbgc" not in pools:
        score += 0.04
    if is_consecutive_limit_break(row):
        score -= 0.16
    if executable_tail_candidate(row) and 3.0 <= pct <= 8.8:
        score += 0.16
    return clamp(score, 0, 1)


def price_structure_score(row: dict[str, Any]) -> float:
    pct = float(row.get("pct") or 0)
    if 5.0 <= pct <= 8.8:
        return 0.92
    if 3.0 <= pct < 5.0:
        return 0.78
    if 8.8 < pct < 9.7:
        return 0.72
    if 9.7 <= pct <= 10.2:
        return 0.35
    if 1 <= pct < 3:
        return 0.50
    if pct > 10.2:
        return 0.30
    return 0.22


def volume_quality_score(row: dict[str, Any]) -> float:
    amount = float(row.get("amount") or 0)
    turnover = float(row.get("turnover") or 0)
    amount_score = min(amount / 1500000000, 1.0)
    turnover_score = min(turnover / 12.0, 1.0)
    if turnover > 28:
        turnover_score -= 0.20
    return clamp(0.55 * amount_score + 0.45 * turnover_score, 0, 1)


def risk_penalty(row: dict[str, Any], matched_stats: list[dict[str, Any]]) -> float:
    penalty = 0.0
    if "zbgc" in row["pools"]:
        penalty += 0.12
    if is_consecutive_limit_break(row):
        penalty += 0.20
    if not executable_tail_candidate(row):
        penalty += 0.18
    if any(item.get("fibonacci_caution") and item.get("strength", 0) < 0.55 for item in matched_stats):
        penalty += 0.08
    if float(row.get("turnover") or 0) > 30:
        penalty += 0.08
    if float(row.get("pct") or 0) > 9.7 and "ztgc" not in row["pools"]:
        penalty += 0.08
    return min(penalty, 0.45)


def grade_rows(rows: list[dict[str, Any]], stats: dict[str, dict[str, Any]], gate: dict[str, Any]) -> list[dict[str, Any]]:
    graded = []
    for row in rows:
        tokens = row_tokens(row)
        matched = [stats[keyword] for keyword in tokens if keyword in stats]
        main_strength = max((item["strength"] for item in matched), default=0.0)
        lifecycle = max((lifecycle_factor_for_days(item["lifecycle_days"]) for item in matched), default=0.0)
        market_component = {"strong": 0.90, "neutral": 0.58, "avoid": 0.20}[gate["state"]]
        executable = executable_tail_candidate(row)
        reject_reason = final_setup_reject_reason(row, matched, gate.get("trend_state", "normal"), float(gate.get("score") or 0))
        final_setup = not reject_reason
        if executable and "qsgc" in row["pools"]:
            tail_readiness = 0.84
        elif "ztgc" in row["pools"]:
            tail_readiness = 0.38
        else:
            tail_readiness = 0.46
        raw_factor = (
            0.18 * market_component
            + 0.18 * main_strength
            + 0.10 * lifecycle
            + 0.18 * stock_role_score(row)
            + 0.16 * price_structure_score(row)
            + 0.10 * volume_quality_score(row)
            + 0.12 * tail_readiness
            + mainline_heat_bonus(row, matched)
            - risk_penalty(row, matched)
        )
        factor = clamp((raw_factor - 0.34) / 0.44, 0, 0.99999)
        label = "符合条件"
        if factor >= 0.78 and gate["state"] == "strong" and final_setup:
            label = "重点关注"
        elif factor >= 0.64 and gate["state"] in {"strong", "neutral"} and matched and executable:
            label = "关注"
        graded.append(
            {
                "code": row["code"],
                "name": row["name"],
                "industry": row.get("industry") or "",
                "market_cap_yi": round(float(row.get("market_cap_yi") or 0), 2),
                "pct": round(float(row.get("pct") or 0), 2),
                "amount": round(float(row.get("amount") or 0), 2),
                "turnover": round(float(row.get("turnover") or 0), 2),
                "pools": sorted(set(row["pools"])),
                "mainline_match": sorted(tokens & set(stats)),
                "mainline_strength": round(main_strength, 5),
                "buy_factor": round(factor, 5),
                "raw_factor": round(raw_factor, 5),
                "grade": label,
                "executable": executable,
                "execution_note": "" if executable else "涨停不可买入",
                "limit_break_risk": is_consecutive_limit_break(row),
                "final_setup": final_setup,
                "final_setup_reject_reason": reject_reason,
                "lifecycle": {
                    item["keyword"]: {
                        "days": item["lifecycle_days"],
                        "fibonacci_caution": item["fibonacci_caution"],
                    }
                    for item in matched
                },
            }
        )
    graded.sort(key=lambda item: (item["buy_factor"], item["amount"]), reverse=True)
    return graded


def update_market(date: str) -> dict[str, Any]:
    pool = load_zhitu_pool()
    raw_pools = {
        "qsgc": fetch_pool(pool, "qsgc", date),
        "ztgc": fetch_pool(pool, "ztgc", date),
        "zbgc": fetch_pool(pool, "zbgc", date),
    }
    rows, reject_counts = normalize_pool_rows(raw_pools)
    mainlines = extract_mainlines(date)
    stats = mainline_stats(rows, date, mainlines)
    gate = market_gate(date, rows, stats)
    graded = grade_rows(rows, stats, gate)
    payload = {
        "date": date,
        "display_date": display_date(date),
        "data_source": "zhituapi: hs/pool/qsgc + hs/pool/ztgc + hs/pool/zbgc",
        "market_gate": gate,
        "mainlines": mainlines,
        "mainline_stats": stats,
        "reject_counts": reject_counts,
        "grade_counts": dict(Counter(item["grade"] for item in graded)),
        "candidates": graded,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    output = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"output": str(output), **{key: payload[key] for key in ("date", "display_date", "market_gate", "grade_counts")}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Update full-market grading for tail-close overnight scalp.")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD or MMDD; defaults to latest daily review")
    args = parser.parse_args()
    date = mmdd_to_date(args.date) if args.date else latest_review_date()
    print(json.dumps(update_market(date), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
