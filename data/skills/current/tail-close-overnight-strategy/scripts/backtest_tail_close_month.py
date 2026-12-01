from __future__ import annotations

import argparse
import importlib.util
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


FIB_DAYS = {1, 2, 3, 5, 8, 13, 21}
TRADEABLE_LIFECYCLE_DAYS = {3, 6}
MAX_PICK = 10
MIN_TRADE_FACTOR = 0.78


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
CACHE_DIR = WORKSPACE / "data" / "tail_close_month_backtest_cache"


def load_zhitu_pool() -> Any:
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTokenPool(REPO_ROOT)


ZHITU = load_zhitu_pool()


def display_date(value: str) -> str:
    return value[5:7] + value[8:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else value


def normalize_date(value: Any) -> str:
    text = str(value or "")[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def code_with_exchange(code: str) -> str:
    return f"{code}.SH" if code.startswith("6") else f"{code}.SZ"


def fetch_json_cache(name: str, path: str, timeout: int = 20) -> Any:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{name}.json"
    if cache.exists():
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached not in (None,):
            return cached
        cache.unlink(missing_ok=True)
    attempts = 3 if name.startswith("kline_") else 2
    for attempt in range(attempts):
        data, _meta = ZHITU.request_zhitu(path, timeout=timeout, pause=0.04)
        if data is not None:
            cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return data
        time.sleep(0.2 * (attempt + 1))
    if name.startswith(("qsgc_", "ztgc_", "zbgc_", "kline_")):
        return []
    raise RuntimeError(f"Zhitu returned null for {path}")


def fetch_index_dates(start: str, end: str) -> list[str]:
    data = fetch_json_cache(
        f"index_000001_{start}_{end}",
        f"hz/history/fsjy/000001.SH/d?st={start.replace('-', '')}&et={end.replace('-', '')}",
    )
    rows = data if isinstance(data, list) else []
    return [normalize_date(item.get("t")) for item in rows if isinstance(item, dict)]


def fetch_pool(pool_name: str, date: str) -> list[dict[str, Any]]:
    data = fetch_json_cache(f"{pool_name}_{date}", f"hs/pool/{pool_name}/{date}")
    return data if isinstance(data, list) else []


def num(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def code_text(row: dict[str, Any]) -> str:
    return re.sub(r"\D", "", str(row.get("dm") or ""))[:6].zfill(6)


def market_cap_yi(row: dict[str, Any]) -> float | None:
    value = num(row.get("zsz"))
    return None if value is None else value / 100000000


def hard_reject(row: dict[str, Any]) -> str | None:
    code = code_text(row)
    name = str(row.get("mc") or "").upper()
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


def parse_limit_count(value: Any) -> int:
    match = re.search(r"(\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


def normalize_pool_rows(date: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    raw_pools = {name: fetch_pool(name, date) for name in ("qsgc", "ztgc", "zbgc")}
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
                    "date": date,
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


def infer_mainline_industries(rows: list[dict[str, Any]]) -> list[str]:
    score: Counter[str] = Counter()
    for row in rows:
        industry = str(row.get("industry") or "")
        if not industry:
            continue
        weight = 1.0
        pools = set(row.get("pools") or [])
        if "ztgc" in pools:
            weight += 1.7
        if "qsgc" in pools:
            weight += 1.0
        if "zbgc" in pools:
            weight -= 0.6
        weight += min(float(row.get("amount") or 0) / 2000000000, 0.8)
        score[industry] += max(weight, 0)
    return [name for name, _value in score.most_common(8)]


def lifecycle_days(industry: str, date: str, mainline_history: dict[str, list[str]], dates: list[str]) -> int:
    count = 0
    for item in reversed([d for d in dates if d <= date]):
        if industry in mainline_history.get(item, []):
            count += 1
        else:
            break
    return count


def visible_history_for_date(
    date: str, mainline_history: dict[str, list[str]], dates: list[str]
) -> tuple[dict[str, list[str]], list[str]]:
    visible_dates = [item for item in dates if item <= date]
    visible_history = {item: mainline_history[item] for item in visible_dates if item in mainline_history}
    future_dates = [item for item in visible_history if item > date]
    if future_dates:
        raise RuntimeError(f"Future data leak in decision history for {date}: {future_dates[:3]}")
    return visible_history, visible_dates


def lifecycle_factor(days: int) -> float:
    if days <= 0:
        return 0.0
    if days in (1, 2):
        return 0.84
    if days == 3:
        return 0.72
    if days == 5:
        return 0.62
    if days >= 8:
        return 0.45
    return 0.68


def mainline_stats(rows: list[dict[str, Any]], date: str, mainlines: list[str], mainline_history: dict[str, list[str]], dates: list[str]) -> dict[str, dict[str, Any]]:
    out = {}
    for industry in mainlines:
        matched = [row for row in rows if row.get("industry") == industry]
        zt = [row for row in matched if "ztgc" in row["pools"]]
        qsg = [row for row in matched if "qsgc" in row["pools"]]
        zb = [row for row in matched if "zbgc" in row["pools"]]
        days = lifecycle_days(industry, date, mainline_history, dates)
        concentration = min(len(matched) / max(len(rows), 1) * 5.0, 1.0)
        limit_quality = min(len(zt) / 5.0, 1.0)
        strong_quality = min(len(qsg) / 9.0, 1.0)
        bomb_penalty = min(len(zb) / max(len(zt) + len(qsg), 1), 0.35)
        avg_pct = sum(float(row.get("pct") or 0) for row in matched) / len(matched) if matched else 0.0
        limit_density = len(zt) / max(len(matched), 1)
        bomb_ratio = len(zb) / max(len(zt) + len(qsg), 1)
        strength = clamp(
            0.32 * concentration
            + 0.26 * limit_quality
            + 0.24 * strong_quality
            + 0.18 * lifecycle_factor(days)
            - bomb_penalty,
            0,
            0.99999,
        )
        out[industry] = {
            "keyword": industry,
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
    return out


def market_gate(rows: list[dict[str, Any]], stats: dict[str, dict[str, Any]]) -> dict[str, Any]:
    best_strength = max((item["strength"] for item in stats.values()), default=0.0)
    limit_count = sum(1 for row in rows if "ztgc" in row["pools"])
    bomb_count = sum(1 for row in rows if "zbgc" in row["pools"])
    breadth_score = min(len(rows) / 110.0, 1.0)
    limit_score = min(limit_count / 26.0, 1.0)
    bomb_penalty = min(bomb_count / max(limit_count + 1, 1) * 0.28, 0.28)
    score = clamp(0.42 * best_strength + 0.26 * breadth_score + 0.24 * limit_score - bomb_penalty + 0.10, 0, 0.99999)
    state = "strong" if score >= 0.58 and best_strength >= 0.42 else "neutral"
    if score < 0.42 or best_strength < 0.24 or limit_count < 6:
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


def is_consecutive_limit_break(row: dict[str, Any]) -> bool:
    pools = set(row.get("pools") or [])
    try:
        limit_count = int(row.get("limit_count") or 0)
    except (TypeError, ValueError):
        limit_count = parse_limit_count(row.get("limit_count"))
    return "zbgc" in pools and limit_count >= 2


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
    if 4 <= pct < 9.5:
        return 0.74
    if 1 <= pct < 4:
        return 0.50
    if pct > 10.2:
        return 0.30
    return 0.22


def volume_quality_score(row: dict[str, Any]) -> float:
    amount = float(row.get("amount") or 0)
    turnover = float(row.get("turnover") or 0)
    amount_score = min(amount / 1800000000, 1.0)
    turnover_score = min(turnover / 12.0, 1.0)
    if turnover > 28:
        turnover_score -= 0.18
    return clamp(0.55 * amount_score + 0.45 * turnover_score, 0, 1)


def risk_penalty(row: dict[str, Any], stat: dict[str, Any] | None) -> float:
    penalty = 0.0
    if "zbgc" in row["pools"]:
        penalty += 0.12
    if is_consecutive_limit_break(row):
        penalty += 0.20
    if not executable_tail_candidate(row):
        penalty += 0.18
    if stat and stat.get("fibonacci_caution") and stat.get("strength", 0) < 0.55:
        penalty += 0.08
    if float(row.get("turnover") or 0) > 30:
        penalty += 0.08
    if float(row.get("pct") or 0) > 9.7 and "ztgc" not in row["pools"]:
        penalty += 0.08
    return min(penalty, 0.45)


def healthy_mainline_heat(stat: dict[str, Any] | None) -> bool:
    if not stat:
        return False
    avg_pct = float(stat.get("avg_pct") or 0)
    limit_up_count = int(stat.get("limit_up_count") or 0)
    limit_density = float(stat.get("limit_density") or 0)
    bomb_ratio = float(stat.get("bomb_ratio") or 0)
    return (avg_pct >= 5.2 or limit_up_count >= 5 or limit_density >= 0.18) and bomb_ratio <= 0.26


def mainline_heat_bonus(row: dict[str, Any], stat: dict[str, Any] | None) -> float:
    if not stat or not executable_tail_candidate(row):
        return 0.0
    if str(row.get("industry") or "") != str(stat.get("keyword") or ""):
        return 0.0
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


def tradeable_final_setup(row: dict[str, Any], stat: dict[str, Any] | None) -> bool:
    return not final_setup_reject_reason(row, stat, "normal")


def final_setup_reject_reason(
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
    if is_consecutive_limit_break(row) or not executable_tail_candidate(row):
        return "not_executable"
    pct = float(row.get("pct") or 0)
    turnover = float(row.get("turnover") or 0)
    main_strength = float(stat.get("strength") or 0)
    days = int(stat.get("lifecycle_days") or 0)
    if trend_state == "main_uptrend":
        pct_low, pct_high = 5.0, 9.35
        turn_low, turn_high = 4.0, 18.0
        lower_strength = 0.50
        upper_strength = 0.78 if healthy_mainline_heat(stat) else 0.74
        tradeable_days = TRADEABLE_LIFECYCLE_DAYS | {2, 4}
    elif trend_state == "constructive":
        pct_low, pct_high = 5.0, 9.1
        turn_low, turn_high = 4.5, 16.5
        lower_strength = 0.50
        upper_strength = 0.76 if healthy_mainline_heat(stat) else 0.72
        tradeable_days = TRADEABLE_LIFECYCLE_DAYS | {4}
    else:
        pct_low, pct_high = 5.0, 8.8
        turn_low, turn_high = 5.0, 15.0
        lower_strength = 0.50
        upper_strength = 0.78 if healthy_mainline_heat(stat) else 0.72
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


def grade_rows(rows: list[dict[str, Any]], stats: dict[str, dict[str, Any]], gate: dict[str, Any]) -> list[dict[str, Any]]:
    graded = []
    for row in rows:
        stat = stats.get(str(row.get("industry") or ""))
        main_strength = float(stat.get("strength") if stat else 0.0)
        days = int(stat.get("lifecycle_days") if stat else 0)
        market_component = {"strong": 0.90, "neutral": 0.58, "avoid": 0.20}[gate["state"]]
        executable = executable_tail_candidate(row)
        limit_break_risk = is_consecutive_limit_break(row)
        reject_reason = final_setup_reject_reason(row, stat, gate.get("trend_state", "normal"), float(gate.get("score") or 0))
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
            + 0.10 * lifecycle_factor(days)
            + 0.18 * stock_role_score(row)
            + 0.16 * price_structure_score(row)
            + 0.10 * volume_quality_score(row)
            + 0.12 * tail_readiness
            + mainline_heat_bonus(row, stat)
            - risk_penalty(row, stat)
        )
        factor = clamp((raw_factor - 0.34) / 0.44, 0, 0.99999)
        label = "符合条件"
        if factor >= 0.78 and gate["state"] == "strong" and final_setup:
            label = "重点关注"
        elif factor >= 0.64 and gate["state"] in {"strong", "neutral"} and stat and executable:
            label = "关注"
        graded.append(
            {
                **row,
                "mainline_match": [row.get("industry")] if stat else [],
                "mainline_strength": round(main_strength, 5),
                "buy_factor": round(factor, 5),
                "raw_factor": round(raw_factor, 5),
                "grade": label,
                "executable": executable,
                "execution_note": "" if executable else "涨停不可买入",
                "limit_break_risk": limit_break_risk,
                "final_setup": final_setup,
                "final_setup_reject_reason": reject_reason,
                "lifecycle_days": days,
                "fibonacci_caution": days in FIB_DAYS,
            }
        )
    graded.sort(key=lambda item: (item["buy_factor"], item["amount"]), reverse=True)
    return graded


def can_pick(row: dict[str, Any], gate: dict[str, Any]) -> bool:
    factor = float(row.get("buy_factor") or 0)
    if gate["state"] == "avoid":
        return False
    if not row.get("executable", True):
        return False
    if not row.get("final_setup", False):
        return False
    if gate["state"] == "neutral":
        return factor >= 0.88 and row.get("grade") == "重点关注"
    return factor >= MIN_TRADE_FACTOR and row.get("grade") == "重点关注"


def dynamic_pick_limit(gate: dict[str, Any], tradeable_rows: list[dict[str, Any]]) -> int:
    if gate["state"] == "avoid" or not tradeable_rows:
        return 0
    qualified = len(tradeable_rows)
    score = float(gate.get("score") or 0)
    best_strength = float(gate.get("best_mainline_strength") or 0)
    trend_state = gate.get("trend_state") or "normal"
    if gate["state"] == "neutral":
        return min(2 if score >= 0.70 and qualified >= 2 else 1, qualified, MAX_PICK)
    if trend_state == "main_uptrend":
        if score >= 0.88 and best_strength >= 0.66 and qualified >= 8:
            return min(10, qualified, MAX_PICK)
        if score >= 0.86 and best_strength >= 0.62 and qualified >= 5:
            return min(5, qualified, MAX_PICK)
        return min(3, qualified, MAX_PICK)
    if trend_state == "constructive":
        if score >= 0.82 and best_strength >= 0.58 and qualified >= 5:
            return min(5, qualified, MAX_PICK)
        return min(3, qualified, MAX_PICK)
    if score >= 0.82 and best_strength >= 0.60 and qualified >= 4:
        return min(4, qualified, MAX_PICK)
    return min(3, qualified, MAX_PICK)


def fetch_kline(code: str, start: str, end: str) -> list[dict[str, Any]]:
    data = fetch_json_cache(
        f"kline_{code}_{start}_{end}",
        f"hs/history/{code_with_exchange(code)}/d/n?st={start.replace('-', '')}&et={end.replace('-', '')}",
    )
    rows = []
    for item in data or []:
        if not isinstance(item, dict):
            continue
        try:
            rows.append(
                {
                    "date": normalize_date(item.get("t")),
                    "open": float(item["o"]),
                    "close": float(item["c"]),
                    "high": float(item["h"]),
                    "low": float(item["l"]),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return rows


def next_month_buffer(end: str) -> str:
    dt = datetime.strptime(end, "%Y-%m-%d")
    return (dt.replace(day=28) + timedelta(days=12)).replace(day=10).strftime("%Y-%m-%d")


def backtest(start: str, end: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    month_dates = fetch_index_dates(start, end)
    if not month_dates:
        raise RuntimeError("No trading dates returned for month")
    history_end = next_month_buffer(end)
    all_trade_dates = fetch_index_dates(start, history_end)
    if len(all_trade_dates) <= len(month_dates):
        all_trade_dates = month_dates
    all_rows: dict[str, list[dict[str, Any]]] = {}
    mainline_history: dict[str, list[str]] = {}
    for date in month_dates:
        rows, _rejects = normalize_pool_rows(date)
        all_rows[date] = rows
        mainline_history[date] = infer_mainline_industries(rows)
        time.sleep(0.02)

    trades = []
    day_rows = []
    kline_cache: dict[str, list[dict[str, Any]]] = {}
    for date in month_dates:
        next_candidates = [item for item in all_trade_dates if item > date]
        if not next_candidates:
            continue
        next_date = next_candidates[0]
        rows = all_rows[date]
        mainlines = mainline_history[date]
        visible_history, visible_dates = visible_history_for_date(date, mainline_history, month_dates)
        stats = mainline_stats(rows, date, mainlines, visible_history, visible_dates)
        gate = market_gate(rows, stats)
        graded = grade_rows(rows, stats, gate)
        tradeable_rows = [row for row in graded if can_pick(row, gate)]
        picks = tradeable_rows[: dynamic_pick_limit(gate, tradeable_rows)]
        day_rows.append(
            {
                "date": date,
                "next_date": next_date,
                "gate": gate["state"],
                "gate_score": gate["score"],
                "eligible": gate["eligible_active_count"],
                "limit_up": gate["limit_up_count"],
                "bomb": gate["bomb_count"],
                "best_mainline_strength": gate["best_mainline_strength"],
                "mainlines": "、".join(mainlines[:5]),
                "pick_count": len(picks),
                "top_factor": graded[0]["buy_factor"] if graded else 0,
            }
        )
        if not picks:
            continue
        weight = round(1 / len(picks), 4)
        for pick in picks:
            code = pick["code"]
            if code not in kline_cache:
                kline_cache[code] = fetch_kline(code, start, history_end)
                time.sleep(0.03)
            rows_by_date = {row["date"]: row for row in kline_cache[code]}
            if date not in rows_by_date or next_date not in rows_by_date:
                continue
            buy_price = rows_by_date[date]["close"]
            sell_price = rows_by_date[next_date]["open"]
            ret = (sell_price / buy_price - 1) * 100
            trades.append(
                {
                    "buy_date": date,
                    "sell_date": next_date,
                    "stock": pick["name"],
                    "code": code,
                    "industry": pick["industry"],
                    "grade": pick["grade"],
                    "buy_factor": pick["buy_factor"],
                    "market_cap_yi": round(float(pick.get("market_cap_yi") or 0), 2),
                    "pct": pick["pct"],
                    "turnover": pick["turnover"],
                    "mainline_strength": pick["mainline_strength"],
                    "lifecycle_days": pick["lifecycle_days"],
                    "fibonacci_caution": "是" if pick["fibonacci_caution"] else "否",
                    "weight": weight,
                    "buy_price": buy_price,
                    "sell_price": sell_price,
                    "return_pct": ret,
                    "weighted_return_pct": ret * weight,
                    "win": ret > 0,
                    "pools": "、".join(sorted(set(pick["pools"]))),
                }
            )
    summary = summarize(trades, day_rows)
    return trades, day_rows, summary


def summarize(trades: list[dict[str, Any]], day_rows: list[dict[str, Any]]) -> dict[str, Any]:
    traded_days = sorted({trade["buy_date"] for trade in trades})
    day_returns = []
    for day in traded_days:
        day_returns.append(sum(trade["weighted_return_pct"] for trade in trades if trade["buy_date"] == day))
    wins = [trade for trade in trades if trade["win"]]
    return {
        "calendar_trade_days": len(day_rows),
        "traded_day_count": len(traded_days),
        "no_trade_day_count": len(day_rows) - len(traded_days),
        "trade_count": len(trades),
        "win_count": len(wins),
        "loss_count": len(trades) - len(wins),
        "win_rate": len(wins) / len(trades) * 100 if trades else 0,
        "avg_trade_return": sum(trade["return_pct"] for trade in trades) / len(trades) if trades else 0,
        "avg_day_return": sum(day_returns) / len(day_returns) if day_returns else 0,
        "total_compound_return": compound(day_returns),
        "best_trade": max((trade["return_pct"] for trade in trades), default=0),
        "worst_trade": min((trade["return_pct"] for trade in trades), default=0),
        "strong_days": sum(1 for day in day_rows if day["gate"] == "strong"),
        "neutral_days": sum(1 for day in day_rows if day["gate"] == "neutral"),
        "avoid_days": sum(1 for day in day_rows if day["gate"] == "avoid"),
    }


def compound(day_returns: list[float]) -> float:
    value = 1.0
    for ret in day_returns:
        value *= 1 + ret / 100
    return (value - 1) * 100


def write_excel(path: Path, trades: list[dict[str, Any]], day_rows: list[dict[str, Any]], summary: dict[str, Any], start: str, end: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "回测汇总"
    rows = [
        ("回测名称", "尾盘隔夜超短 新规范4月诊断回测"),
        ("回测区间", f"{display_date(start)} 至 {display_date(end)}"),
        ("数据来源", "知兔 API：指数日线、强势股池、涨停股池、炸板股池、个股日线"),
        ("决策数据截止", "每个买入日仅使用T日及以前数据；T+1及以后K线只用于卖出结算和绩效统计"),
        ("选股范围", "全市场活跃池，非自选池"),
        ("硬过滤", "去除科创、创业、ST、总市值小于100亿"),
        ("选股数量", "每日0-3只，不强行交易"),
        ("买入价格", "当日收盘价近似尾盘买入"),
        ("卖出价格", "次日开盘价近似早盘卖出"),
        ("4月可评估交易日", summary["calendar_trade_days"]),
        ("实际交易日", summary["traded_day_count"]),
        ("空仓日", summary["no_trade_day_count"]),
        ("交易笔数", summary["trade_count"]),
        ("胜率", f"{summary['win_rate']:.2f}%"),
        ("平均单笔收益", f"{summary['avg_trade_return']:.2f}%"),
        ("平均单日组合收益", f"{summary['avg_day_return']:.2f}%"),
        ("区间复利收益", f"{summary['total_compound_return']:.2f}%"),
        ("最好单笔", f"{summary['best_trade']:.2f}%"),
        ("最差单笔", f"{summary['worst_trade']:.2f}%"),
        ("市场门控", f"strong {summary['strong_days']} / neutral {summary['neutral_days']} / avoid {summary['avoid_days']}"),
        ("风险说明", "日线近似回测，不能替代14:30后分钟级真实尾盘确认；仅用于模型验证和纪律训练，不构成投资建议。"),
    ]
    for row in rows:
        ws.append(row)
    style_sheet(ws)

    detail = wb.create_sheet("交易明细")
    headers = [
        "买入日",
        "卖出日",
        "股票",
        "代码",
        "行业主线",
        "市场评级",
        "买入强度",
        "总市值亿",
        "当日涨幅%",
        "换手%",
        "主线强度",
        "主线连续日",
        "Fibo留意",
        "分仓",
        "买入价",
        "卖出价",
        "收益率%",
        "加权收益%",
        "是否盈利",
        "来源池",
    ]
    detail.append(headers)
    for trade in trades:
        detail.append(
            [
                display_date(trade["buy_date"]),
                display_date(trade["sell_date"]),
                trade["stock"],
                trade["code"],
                trade["industry"],
                trade["grade"],
                trade["buy_factor"],
                trade["market_cap_yi"],
                round(trade["pct"], 2),
                round(trade["turnover"], 2),
                trade["mainline_strength"],
                trade["lifecycle_days"],
                trade["fibonacci_caution"],
                trade["weight"],
                trade["buy_price"],
                trade["sell_price"],
                round(trade["return_pct"], 2),
                round(trade["weighted_return_pct"], 2),
                "是" if trade["win"] else "否",
                trade["pools"],
            ]
        )
    style_sheet(detail)

    days = wb.create_sheet("每日门控")
    days.append(["日期", "次日", "市场门控", "门控强度", "有效活跃", "涨停", "炸板", "最佳主线强度", "推断主线", "选股数", "最高买入强度"])
    for row in day_rows:
        days.append(
            [
                display_date(row["date"]),
                display_date(row["next_date"]),
                row["gate"],
                row["gate_score"],
                row["eligible"],
                row["limit_up"],
                row["bomb"],
                row["best_mainline_strength"],
                row["mainlines"],
                row["pick_count"],
                row["top_factor"],
            ]
        )
    style_sheet(days)
    wb.save(path)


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
        width = min(max(max((len(value) for value in values), default=8) + 2, 10), 44)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest tail-close overnight scalp by month.")
    parser.add_argument("--start", default="2026-04-01")
    parser.add_argument("--end", default="2026-04-30")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tail_close_overnight_backtest_0401_0430.xlsx")
    args = parser.parse_args()
    trades, day_rows, summary = backtest(args.start, args.end)
    write_excel(args.output, trades, day_rows, summary, args.start, args.end)
    print(json.dumps({"output": str(args.output), **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
