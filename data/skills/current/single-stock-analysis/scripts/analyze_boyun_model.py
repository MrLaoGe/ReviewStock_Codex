import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

SHARED_SCRIPTS = Path(__file__).resolve().parents[2] / "_shared" / "scripts"
if str(SHARED_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SHARED_SCRIPTS))

from api_client import ApiTokenPool


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "WORKSPACE.md").exists():
            return parent
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent / "data" / "workspace"
    raise RuntimeError("Cannot locate ReviewStock workspace root")


ROOT = find_workspace()
START = "20251226"
END = "20260413"
CODE = "002297.SZ"
NAME = "博云新材"
OUT_DIR = ROOT / "data" / "daily_data" / "model_research" / "boyun_002297_20251226_20260413"
RAW_PATH = OUT_DIR / "raw_daily.json"
SUMMARY_PATH = OUT_DIR / "summary.json"
TZ = timezone(timedelta(hours=8))


def to_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def normalize_rows(rows):
    normalized = []
    for row in rows:
        normalized.append(
            {
                "date": str(row.get("d") or row.get("date") or row.get("t") or "")[:10],
                "open": to_float(row.get("o")),
                "high": to_float(row.get("h")),
                "low": to_float(row.get("l")),
                "close": to_float(row.get("c")),
                "volume": to_float(row.get("v")),
                "amount": to_float(row.get("a")),
                "pct": to_float(row.get("zf") or row.get("pct")),
            }
        )
    return [row for row in normalized if row["date"] and row["close"]]


def ma(values, n):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def fetch_rows():
    if RAW_PATH.exists():
        return json.loads(RAW_PATH.read_text(encoding="utf-8"))["data"], {"source": "local_cache"}
    pool = ApiTokenPool(ROOT)
    path = f"hs/history/{CODE}/d/n?st={START}&et={END}"
    data, meta = pool.request_zhitu(path, timeout=25, pause=0.2)
    if not data:
        raise RuntimeError(f"failed to fetch {CODE}: {meta}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_PATH.write_text(
        json.dumps(
            {
                "stock": NAME,
                "code": CODE,
                "start": START,
                "end": END,
                "meta": {**meta, "fetched_at": datetime.now(TZ).isoformat()},
                "data": data,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    time.sleep(0.2)
    return data, meta


def trade_days(rows, start, end):
    return [row for row in rows if start <= row["date"] <= end]


def avg(rows, key):
    values = [row[key] for row in rows if row[key]]
    return sum(values) / len(values) if values else 0


def pct(a, b):
    return (b - a) / a * 100 if a else 0


def main():
    raw, meta = fetch_rows()
    rows = normalize_rows(raw)
    closes = []
    for row in rows:
        closes.append(row["close"])
        row["ma5"] = ma(closes, 5)
        row["ma7"] = ma(closes, 7)
        row["ma21"] = ma(closes, 21)
        row["ma55"] = ma(closes, 55)

    box_rows = trade_days(rows, "2025-12-26", "2026-03-16")
    breakdown_rows = trade_days(rows, "2026-03-17", "2026-04-10")
    recovery_rows = trade_days(rows, "2026-04-10", "2026-04-13")
    full_rows = trade_days(rows, "2025-12-26", "2026-04-13")

    box_high = max(row["high"] for row in box_rows)
    box_low = min(row["low"] for row in box_rows)
    min_row = min(breakdown_rows, key=lambda row: row["low"])
    breakdown_start = next(row for row in rows if row["date"] == "2026-03-17")
    stabilize = next(row for row in rows if row["date"] == "2026-04-10")
    confirm = next((row for row in rows if row["date"] == "2026-04-13"), None)

    pullback = breakdown_rows
    before_break = trade_days(rows, "2026-03-03", "2026-03-16")
    after_low = trade_days(rows, min_row["date"], "2026-04-10")

    summary = {
        "stock": NAME,
        "code": CODE,
        "range": "2025-12-26 至 2026-04-13",
        "source": meta.get("source"),
        "trading_days": len(full_rows),
        "box": {
            "range": "2025-12-26 至 2026-03-16",
            "trading_days": len(box_rows),
            "high": round(box_high, 2),
            "low": round(box_low, 2),
            "height_pct_from_low": round((box_high - box_low) / box_low * 100, 2),
        },
        "breakdown_to_stabilize": {
            "range": "2026-03-17 至 2026-04-10",
            "trading_days": len(breakdown_rows),
            "breakdown_date": breakdown_start["date"],
            "breakdown_close": round(breakdown_start["close"], 2),
            "lowest_date": min_row["date"],
            "lowest_low": round(min_row["low"], 2),
            "stabilize_date": stabilize["date"],
            "stabilize_close": round(stabilize["close"], 2),
            "box_bottom_to_low_pct": round((min_row["low"] - box_low) / box_low * 100, 2),
            "breakdown_close_to_low_pct": round((min_row["low"] - breakdown_start["close"]) / breakdown_start["close"] * 100, 2),
            "low_to_stabilize_close_pct": round((stabilize["close"] - min_row["low"]) / min_row["low"] * 100, 2),
        },
        "volume_amount": {
            "pre_break_10d_avg_amount_yi": round(avg(before_break, "amount") / 1e8, 2),
            "breakdown_to_low_avg_amount_yi": round(avg(trade_days(rows, "2026-03-17", min_row["date"]), "amount") / 1e8, 2),
            "low_to_stabilize_avg_amount_yi": round(avg(after_low, "amount") / 1e8, 2),
            "pullback_avg_amount_yi": round(avg(pullback, "amount") / 1e8, 2),
        },
        "key_rows": [
            row
            for row in rows
            if row["date"] in {"2026-03-16", "2026-03-17", min_row["date"], "2026-04-10", "2026-04-13"}
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(repr(exc), file=sys.stderr)
        raise
