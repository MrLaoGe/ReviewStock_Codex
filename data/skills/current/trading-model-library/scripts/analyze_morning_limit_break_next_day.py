from __future__ import annotations

import importlib.util
import json
import math
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


START_DATE = "2026-01-01"
END_DATE = "2026-06-01"
EARLY_LIMIT_CUTOFF = "103000"
MIN_MARKET_CAP_YI = 0
MIN_AMOUNT_YI = 0


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "README.md").exists() and (parent / "data" / "skills" / "current").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
OUT_DIR = WORKSPACE / "outputs" / "debug_outputs"
CACHE_DIR = REPO_ROOT / "runtime" / "model_research" / "morning_limit_break_cache"


def load_zhitu_pool() -> Any:
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTokenPool(REPO_ROOT)


ZHITU = load_zhitu_pool()


def code_with_exchange(code: str) -> str:
    return f"{code}.SH" if code.startswith("6") else f"{code}.SZ"


def normalize_date(value: Any) -> str:
    text = str(value or "")[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def compact(date: str) -> str:
    return date.replace("-", "")


def fetch_cached(name: str, path: str, timeout: int = 20) -> Any:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{name}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    data, meta = ZHITU.request_zhitu(path, timeout=timeout, pause=0.04)
    payload = {"data": data, "meta": meta}
    cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    time.sleep(0.04)
    return payload


def fetch_index_dates(start: str, end: str) -> list[str]:
    payload = fetch_cached(
        f"index_dates_{start}_{end}",
        f"hz/history/fsjy/000001.SH/d?st={compact(start)}&et={compact(end)}",
    )
    rows = payload.get("data") or []
    return [normalize_date(row.get("t")) for row in rows if isinstance(row, dict)]


def fetch_pool(pool: str, date: str) -> list[dict[str, Any]]:
    payload = fetch_cached(f"{pool}_{date}", f"hs/pool/{pool}/{date}")
    data = payload.get("data") or []
    return data if isinstance(data, list) else []


def fetch_kline(code: str, start: str, end: str) -> list[dict[str, Any]]:
    payload = fetch_cached(
        f"kline_{code}_{start}_{end}",
        f"hs/history/{code_with_exchange(code)}/d/n?st={compact(start)}&et={compact(end)}",
    )
    rows = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        try:
            rows.append(
                {
                    "date": normalize_date(item.get("t")),
                    "open": float(item["o"]),
                    "high": float(item["h"]),
                    "low": float(item["l"]),
                    "close": float(item["c"]),
                    "prev_close": float(item.get("pc") or 0),
                    "amount": float(item.get("a") or 0),
                    "volume": float(item.get("v") or 0),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return rows


def pct(new: float, base: float) -> float | None:
    if not base:
        return None
    return (new / base - 1) * 100


def num(value: Any) -> float:
    try:
        if value in (None, "", "-"):
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def is_early_break(row: dict[str, Any]) -> bool:
    fbt = str(row.get("fbt") or "")
    if not fbt or len(fbt) < 6:
        return False
    if fbt > EARLY_LIMIT_CUTOFF:
        return False
    if "退" in str(row.get("mc") or "") or "ST" in str(row.get("mc") or "").upper():
        return False
    if num(row.get("cje")) / 100000000 < MIN_AMOUNT_YI:
        return False
    if num(row.get("zsz")) / 100000000 < MIN_MARKET_CAP_YI:
        return False
    # zdf is close pct, ztp is limit price. zbgc already means touched limit but failed to seal.
    return True


def bucket(value: float | None) -> str:
    if value is None:
        return "NA"
    if value >= 5:
        return ">=+5%"
    if value >= 2:
        return "+2~+5%"
    if value >= 0:
        return "0~+2%"
    if value >= -2:
        return "-2~0%"
    if value >= -5:
        return "-5~-2%"
    return "<-5%"


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def pct_rate(values: list[float], pred) -> float:
    return sum(1 for v in values if pred(v)) / len(values) * 100 if values else 0.0


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    end_plus = (datetime.strptime(END_DATE, "%Y-%m-%d") + timedelta(days=14)).strftime("%Y-%m-%d")
    dates = fetch_index_dates(START_DATE, end_plus)
    dates = [d for d in dates if START_DATE <= d <= end_plus]
    next_date = {d: dates[i + 1] for i, d in enumerate(dates[:-1])}

    candidates: list[dict[str, Any]] = []
    codes: set[str] = set()
    for date in dates:
        if date > END_DATE:
            continue
        for row in fetch_pool("zbgc", date):
            if not is_early_break(row):
                continue
            nxt = next_date.get(date)
            if not nxt:
                continue
            code = str(row.get("dm") or "").zfill(6)[:6]
            codes.add(code)
            close_pct = num(row.get("zdf"))
            candidates.append(
                {
                    "date": date,
                    "next_date": nxt,
                    "code": code,
                    "name": row.get("mc") or "",
                    "industry": row.get("hy") or "",
                    "first_limit_time": str(row.get("fbt") or ""),
                    "break_count": row.get("zbc"),
                    "close_pct": close_pct,
                    "close_price": num(row.get("p")),
                    "limit_price": num(row.get("ztp")),
                    "amount_yi": num(row.get("cje")) / 100000000,
                    "market_cap_yi": num(row.get("zsz")) / 100000000,
                    "turnover": num(row.get("hs")),
                    "amplitude": num(row.get("zf")),
                    "theme_strength": row.get("tj"),
                    "raw": row,
                }
            )

    start_for_k = START_DATE
    end_for_k = end_plus
    kmap: dict[str, dict[str, dict[str, Any]]] = {}
    for i, code in enumerate(sorted(codes), 1):
        rows = fetch_kline(code, start_for_k, end_for_k)
        kmap[code] = {r["date"]: r for r in rows}
        if i % 80 == 0:
            print(f"kline {i}/{len(codes)}")

    enriched: list[dict[str, Any]] = []
    miss = 0
    for item in candidates:
        today = kmap.get(item["code"], {}).get(item["date"])
        nxt = kmap.get(item["code"], {}).get(item["next_date"])
        if not today or not nxt:
            miss += 1
            continue
        base = today["close"]
        item.update(
            {
                "t_open": today["open"],
                "t_high": today["high"],
                "t_low": today["low"],
                "t_close": today["close"],
                "next_open_pct": pct(nxt["open"], base),
                "next_high_pct": pct(nxt["high"], base),
                "next_low_pct": pct(nxt["low"], base),
                "next_close_pct": pct(nxt["close"], base),
                "next_open": nxt["open"],
                "next_high": nxt["high"],
                "next_low": nxt["low"],
                "next_close": nxt["close"],
                "next_amount_yi": nxt["amount"] / 100000000,
            }
        )
        enriched.append(item)

    close_values = [x["next_close_pct"] for x in enriched if x.get("next_close_pct") is not None]
    open_values = [x["next_open_pct"] for x in enriched if x.get("next_open_pct") is not None]
    high_values = [x["next_high_pct"] for x in enriched if x.get("next_high_pct") is not None]
    low_values = [x["next_low_pct"] for x in enriched if x.get("next_low_pct") is not None]

    by_industry: dict[str, dict[str, Any]] = {}
    grouped = defaultdict(list)
    for x in enriched:
        grouped[x["industry"]].append(x)
    for industry, rows in sorted(grouped.items(), key=lambda kv: len(kv[1]), reverse=True):
        vals = [r["next_close_pct"] for r in rows if r.get("next_close_pct") is not None]
        if len(rows) < 5:
            continue
        by_industry[industry] = {
            "count": len(rows),
            "next_close_mean": mean(vals),
            "next_close_median": median(vals),
            "next_close_positive_rate": pct_rate(vals, lambda v: v > 0),
            "next_intraday_red_rate": pct_rate([r["next_high_pct"] for r in rows], lambda v: v > 0),
        }

    by_first_time = defaultdict(list)
    for x in enriched:
        fbt = str(x["first_limit_time"])
        if fbt <= "093000":
            key = "09:25-09:30"
        elif fbt <= "100000":
            key = "09:31-10:00"
        else:
            key = "10:01-10:30"
        by_first_time[key].append(x)

    time_summary = {}
    for key, rows in by_first_time.items():
        vals = [r["next_close_pct"] for r in rows]
        time_summary[key] = {
            "count": len(rows),
            "next_close_mean": mean(vals),
            "next_close_median": median(vals),
            "positive_rate": pct_rate(vals, lambda v: v > 0),
            "next_high_positive_rate": pct_rate([r["next_high_pct"] for r in rows], lambda v: v > 0),
        }

    distribution = Counter(bucket(v) for v in close_values)
    top_winners = sorted(enriched, key=lambda x: x.get("next_close_pct") or -999, reverse=True)[:20]
    top_losers = sorted(enriched, key=lambda x: x.get("next_close_pct") or 999)[:20]
    similar_to_002046 = [
        x
        for x in enriched
        if x["market_cap_yi"] >= 200
        and x["amount_yi"] >= 5
        and x["first_limit_time"] <= "100000"
        and x["close_pct"] >= 2
    ]
    similar_values = [x["next_close_pct"] for x in similar_to_002046]

    result = {
        "definition": {
            "range": f"{START_DATE} 至 {END_DATE}",
            "sample": "知兔炸板股池：当日曾触及涨停但未封死收盘",
            "early_limit": f"首次封板时间 fbt <= {EARLY_LIMIT_CUTOFF}",
            "next_day_metrics_base": "以 T 日收盘价为基准，统计 T+1 开盘/最高/最低/收盘涨跌幅",
            "limitations": "无法用历史5分钟分时确认“尾盘开始跳水”的精确分钟；本统计以炸板池+首次封板时间近似早盘封板尾盘未封住案例。",
        },
        "counts": {
            "candidates": len(candidates),
            "enriched": len(enriched),
            "missing_kline": miss,
            "unique_codes": len(codes),
        },
        "overall": {
            "next_open_mean": mean(open_values),
            "next_open_median": median(open_values),
            "next_close_mean": mean(close_values),
            "next_close_median": median(close_values),
            "next_high_mean": mean(high_values),
            "next_low_mean": mean(low_values),
            "next_open_positive_rate": pct_rate(open_values, lambda v: v > 0),
            "next_intraday_red_rate": pct_rate(high_values, lambda v: v > 0),
            "next_close_positive_rate": pct_rate(close_values, lambda v: v > 0),
            "next_close_down_2_rate": pct_rate(close_values, lambda v: v <= -2),
            "next_close_down_5_rate": pct_rate(close_values, lambda v: v <= -5),
        },
        "distribution_next_close": dict(distribution),
        "by_first_limit_time": time_summary,
        "by_industry_min5": by_industry,
        "similar_to_002046_filter": {
            "filter": "市值>=200亿、成交额>=5亿、首次封板<=10:00、T日收盘仍涨>=2%",
            "count": len(similar_to_002046),
            "next_close_mean": mean(similar_values),
            "next_close_median": median(similar_values),
            "next_close_positive_rate": pct_rate(similar_values, lambda v: v > 0),
            "next_intraday_red_rate": pct_rate([x["next_high_pct"] for x in similar_to_002046], lambda v: v > 0),
        },
        "top_winners": top_winners,
        "top_losers": top_losers,
        "similar_to_002046_cases": similar_to_002046[:80],
    }
    (OUT_DIR / "2026-01-01_to_2026-06-01_morning_limit_break_next_day.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    md = []
    md.append("# 2026-01-01 至 2026-06-01 早盘封板后炸板案例次日表现")
    md.append("")
    md.append("## 样本定义")
    for key, value in result["definition"].items():
        md.append(f"- {key}: {value}")
    md.append("")
    md.append("## 总体结论")
    md.append(f"- 样本数：{len(enriched)}，涉及股票：{len(codes)} 只。")
    md.append(f"- 次日开盘均值：{result['overall']['next_open_mean']:.2f}%，中位数：{result['overall']['next_open_median']:.2f}%，红开率：{result['overall']['next_open_positive_rate']:.1f}%。")
    md.append(f"- 次日盘中给红盘机会率：{result['overall']['next_intraday_red_rate']:.1f}%。")
    md.append(f"- 次日收盘均值：{result['overall']['next_close_mean']:.2f}%，中位数：{result['overall']['next_close_median']:.2f}%，收红率：{result['overall']['next_close_positive_rate']:.1f}%。")
    md.append(f"- 次日收盘跌超2%比例：{result['overall']['next_close_down_2_rate']:.1f}%，跌超5%比例：{result['overall']['next_close_down_5_rate']:.1f}%。")
    md.append("")
    md.append("## 按首次封板时间")
    md.append("| 首次封板时间 | 样本 | 次日收盘均值 | 次日收盘中位数 | 次日收红率 | 次日盘中红盘机会 |")
    md.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for key in ["09:25-09:30", "09:31-10:00", "10:01-10:30"]:
        row = time_summary.get(key, {})
        md.append(f"| {key} | {row.get('count', 0)} | {row.get('next_close_mean', 0):.2f}% | {row.get('next_close_median', 0):.2f}% | {row.get('positive_rate', 0):.1f}% | {row.get('next_high_positive_rate', 0):.1f}% |")
    md.append("")
    md.append("## 类国机精工过滤")
    sim = result["similar_to_002046_filter"]
    md.append(f"- 过滤条件：{sim['filter']}")
    md.append(f"- 样本数：{sim['count']}。次日收盘均值 {sim['next_close_mean']:.2f}%，中位数 {sim['next_close_median']:.2f}%，收红率 {sim['next_close_positive_rate']:.1f}%，盘中红盘机会率 {sim['next_intraday_red_rate']:.1f}%。")
    md.append("")
    md.append("## 行业样本 Top")
    md.append("| 行业 | 样本 | 次日收盘均值 | 中位数 | 收红率 | 盘中红盘机会 |")
    md.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for industry, row in list(by_industry.items())[:15]:
        md.append(f"| {industry} | {row['count']} | {row['next_close_mean']:.2f}% | {row['next_close_median']:.2f}% | {row['next_close_positive_rate']:.1f}% | {row['next_intraday_red_rate']:.1f}% |")
    md.append("")
    md.append("## 类国机精工案例明细（前80条）")
    md.append("| 日期 | 股票 | 行业 | 首封 | T日收盘涨幅 | T+1开盘 | T+1最高 | T+1收盘 | 成交额 | 市值 |")
    md.append("| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for x in similar_to_002046[:80]:
        md.append(f"| {x['date']} | {x['name']} {x['code']} | {x['industry']} | {x['first_limit_time']} | {x['close_pct']:.2f}% | {x['next_open_pct']:.2f}% | {x['next_high_pct']:.2f}% | {x['next_close_pct']:.2f}% | {x['amount_yi']:.1f}亿 | {x['market_cap_yi']:.0f}亿 |")
    (OUT_DIR / "2026-01-01_to_2026-06-01_morning_limit_break_next_day.md").write_text(
        "\n".join(md),
        encoding="utf-8",
    )
    print(json.dumps(result["counts"], ensure_ascii=False))
    print(json.dumps(result["overall"], ensure_ascii=False))
    print(json.dumps(result["similar_to_002046_filter"], ensure_ascii=False))


if __name__ == "__main__":
    main()
