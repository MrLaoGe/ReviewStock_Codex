from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any


TZ = timezone(timedelta(hours=8))
INDEXES = {
    "shanghai": {
        "label": "上证",
        "indexCode": "000001.SH",
        "indexName": "上证综指",
        "eastmoneySecid": "1.000001",
        "tencentSymbol": "sh000001",
    },
    "shenzhen": {
        "label": "深证",
        "indexCode": "399001.SZ",
        "indexName": "深证成指",
        "eastmoneySecid": "0.399001",
        "tencentSymbol": "sz399001",
    },
    "chinext": {
        "label": "创业板",
        "indexCode": "399006.SZ",
        "indexName": "创业板指",
        "eastmoneySecid": "0.399006",
        "tencentSymbol": "sz399006",
    },
    "star50": {
        "label": "科创板",
        "indexCode": "000688.SH",
        "indexName": "科创50",
        "eastmoneySecid": "1.000688",
        "tencentSymbol": "sh000688",
    },
    "hs300": {
        "label": "沪深300",
        "indexCode": "000300.SH",
        "indexName": "沪深300",
        "eastmoneySecid": "1.000300",
        "tencentSymbol": "sh000300",
    },
}
PRIMARY_INDEX_ID = "shanghai"
PERIOD = 26
START_COMPACT = "20250101"
HOURLY_REFRESH_SLOTS = ("09:30", "10:30", "11:30", "13:30", "14:30", "15:00")


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


CANONICAL_REPO_ROOT = find_repo_root()
WORKSPACE = CANONICAL_REPO_ROOT / "data" / "workspace"
DAILY_DATA = WORKSPACE / "data" / "daily_data"
EMOTION_CACHE = WORKSPACE / "data" / "runtime" / "emotion_snapshots"
EMOTION_BOARD_CACHE = EMOTION_CACHE / "boards"
REPORT = WORKSPACE / "outputs" / "debug_outputs" / "market_emotion_refresh.json"

SHARED_API_CLIENT = Path(__file__).resolve().parents[2] / "_shared" / "scripts" / "api_client.py"
spec = importlib.util.spec_from_file_location("_reviewstock_shared_api_client", SHARED_API_CLIENT)
if spec is None or spec.loader is None:
    raise ImportError(f"Cannot load shared api_client at {SHARED_API_CLIENT}")
api_client = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = api_client
spec.loader.exec_module(api_client)


def require_repo() -> None:
    if not (WORKSPACE / "WORKSPACE.md").exists() or not (CANONICAL_REPO_ROOT / "data" / "stock" / "review_stock_pool.xlsx").exists():
        raise RuntimeError(f"ReviewStock repository root not found: {CANONICAL_REPO_ROOT}")


def compact(date_value: str) -> str:
    return date_value.replace("-", "")


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def row_date(row: dict[str, Any]) -> str | None:
    text = str(row.get("t") or row.get("date") or row.get("day") or "")
    if len(text) >= 10:
        candidate = text[:10]
        try:
            parse_date(candidate)
            return candidate
        except ValueError:
            return None
    return None


def now_china() -> datetime:
    return datetime.now(TZ)


def latest_refresh_slot(dt: datetime | None = None) -> str | None:
    current = (dt or now_china()).time()
    slot: str | None = None
    for text in HOURLY_REFRESH_SLOTS:
        hour, minute = (int(part) for part in text.split(":", 1))
        if current >= dtime(hour, minute):
            slot = text
    return slot


def today_value() -> str:
    return date.today().isoformat()


def normalize_history(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("data", "list", "items", "rows"):
            rows = data.get(key)
            if isinstance(rows, list):
                return [item for item in rows if isinstance(item, dict)]
        nested = data.get("data")
        if isinstance(nested, dict):
            for key in ("list", "items", "rows"):
                rows = nested.get(key)
                if isinstance(rows, list):
                    return [item for item in rows if isinstance(item, dict)]
    return []


def parse_float(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    if isinstance(value, str):
        value = value.replace(",", "").replace("%", "").strip()
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def scaled_price(value: Any) -> float | None:
    number = parse_float(value)
    if number is None:
        return None
    return number / 100 if abs(number) > 100000 else number


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def arbr_heat(value: float, cold: float, neutral: float, hot: float) -> float:
    if value <= neutral:
        return clamp((value - cold) / (neutral - cold) * 50, 0, 50)
    return 50 + clamp((value - neutral) / (hot - neutral) * 50, 0, 50)


def level_for_score(score: int) -> tuple[str, str]:
    if score >= 75:
        return "热", "hot"
    if score >= 60:
        return "强", "strong"
    if score >= 45:
        return "修复", "repair"
    if score >= 30:
        return "分歧", "split"
    return "冰点", "cold"


def compute_emotion(rows: list[dict[str, Any]], index_config: dict[str, str]) -> dict[str, Any] | None:
    rows = [row for row in rows if row.get("o") is not None and row.get("h") is not None and row.get("l") is not None]
    if len(rows) < PERIOD:
        return None
    window = rows[-PERIOD:]
    latest_row = rows[-1]
    ar_num = sum(float(row.get("h") or 0) - float(row.get("o") or 0) for row in window)
    ar_den = sum(float(row.get("o") or 0) - float(row.get("l") or 0) for row in window)
    br_num = sum(float(row.get("h") or 0) - float(row.get("pc") or 0) for row in window)
    br_den = sum(float(row.get("pc") or 0) - float(row.get("l") or 0) for row in window)
    if ar_den == 0 or br_den == 0:
        return None
    ar = ar_num / ar_den * 100
    br = br_num / br_den * 100
    score = round(arbr_heat(ar, 60, 100, 180) * 0.45 + arbr_heat(br, 40, 100, 400) * 0.55)
    score = max(0, min(100, score))
    level, tone = level_for_score(score)
    volume = parse_float(latest_row.get("v") or latest_row.get("volume") or latest_row.get("f5"))
    amount = parse_float(latest_row.get("a") or latest_row.get("amount") or latest_row.get("f6"))
    emotion = {
        "score": score,
        "level": level,
        "tone": tone,
        "ar": round(ar, 2),
        "br": round(br, 2),
        "period": PERIOD,
        "indexCode": index_config["indexCode"],
        "indexName": index_config["indexName"],
        "indexLabel": index_config["label"],
        "method": "ARBR",
        "summary": f"AR {ar:.2f} / BR {br:.2f} / N={PERIOD}",
    }
    if volume is not None:
        emotion["volume"] = volume
    if amount is not None:
        emotion["amount"] = amount
    return emotion


def raw_history_path(date_value: str, index_config: dict[str, str]) -> Path:
    return DAILY_DATA / date_value / "raw" / f"index_{index_config['indexCode']}_history.json"


def cache_path(date_value: str, index_id: str = PRIMARY_INDEX_ID) -> Path:
    if index_id == PRIMARY_INDEX_ID:
        return EMOTION_CACHE / f"{date_value}.json"
    return EMOTION_BOARD_CACHE / index_id / f"{date_value}.json"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_existing_history(date_value: str, index_config: dict[str, str]) -> list[dict[str, Any]]:
    path = raw_history_path(date_value, index_config)
    if not path.exists():
        return []
    try:
        return normalize_history(read_json(path))
    except json.JSONDecodeError:
        return []


def load_prior_history(date_value: str, index_config: dict[str, str]) -> list[dict[str, Any]]:
    for folder in sorted(DAILY_DATA.glob("????-??-??"), reverse=True):
        if folder.name >= date_value:
            continue
        rows = load_existing_history(folder.name, index_config)
        rows = [row for row in rows_until(rows, date_value)
                if row_date(row) and parse_date(row_date(row)).weekday() < 5]
        if len(rows) >= PERIOD:
            return rows
    return []


def load_cached_emotion(date_value: str, index_id: str = PRIMARY_INDEX_ID) -> dict[str, Any] | None:
    path = cache_path(date_value, index_id)
    if not path.exists():
        return None
    try:
        payload = read_json(path)
    except json.JSONDecodeError:
        return None
    emotion = payload.get("emotion") if isinstance(payload, dict) else None
    return emotion if isinstance(emotion, dict) and emotion.get("score") is not None else None


def load_cached_payload(date_value: str, index_id: str = PRIMARY_INDEX_ID) -> dict[str, Any] | None:
    path = cache_path(date_value, index_id)
    if not path.exists():
        return None
    try:
        payload = read_json(path)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def has_exact_row(rows: list[dict[str, Any]], date_value: str) -> bool:
    return any(str(row.get("t", ""))[:10] == date_value for row in rows)


def rows_until(rows: list[dict[str, Any]], date_value: str) -> list[dict[str, Any]]:
    return sorted([row for row in rows if str(row.get("t", ""))[:10] <= date_value], key=lambda row: str(row.get("t", "")))


def fetch_index_history(date_value: str, index_config: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pool = api_client.ApiTokenPool(CANONICAL_REPO_ROOT)
    api_path = f"hz/history/fsjy/{index_config['indexCode']}/d?st={START_COMPACT}&et={compact(date_value)}"
    data, meta = pool.request_zhitu(api_path)
    rows = normalize_history(data)
    return rows, {"source": meta.get("source"), "path": api_path, "rows": len(rows)}


def fetch_public_index_bar(date_value: str, index_config: dict[str, str]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    urls = [
        (
            "eastmoney",
            f"https://push2.eastmoney.com/api/qt/stock/get?secid={urllib.parse.quote(index_config['eastmoneySecid'])}&fields=f43,f44,f45,f46,f47,f48,f57,f58,f60,f86,f152",
        ),
        ("tencent", f"https://qt.gtimg.cn/q={urllib.parse.quote(index_config['tencentSymbol'])}"),
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://quote.eastmoney.com/",
    }
    errors = []
    for source, url in urls:
        try:
            req = urllib.request.Request(url, headers=headers)
            raw = urllib.request.urlopen(req, timeout=8).read()
            if source == "eastmoney":
                payload = json.loads(raw.decode("utf-8")).get("data") or {}
                quote_date = datetime.fromtimestamp(float(payload.get("f86") or 0), TZ).date().isoformat()
                divisor = 10 ** int(payload.get("f152", 2))
                row = {
                    "p": (parse_float(payload.get("f43")) or 0) / divisor,
                    "h": (parse_float(payload.get("f44")) or 0) / divisor,
                    "l": (parse_float(payload.get("f45")) or 0) / divisor,
                    "o": (parse_float(payload.get("f46")) or 0) / divisor,
                    "v": parse_float(payload.get("f47")),
                    "a": parse_float(payload.get("f48")),
                    "yc": (parse_float(payload.get("f60")) or 0) / divisor,
                }
            else:
                text = raw.decode("gbk", errors="ignore")
                values = text.split('"', 2)[1].split("~") if '"' in text else []
                quote_date = datetime.strptime(values[30][:8], "%Y%m%d").date().isoformat()
                row = {
                    "p": parse_float(values[3]) if len(values) > 3 else None,
                    "yc": parse_float(values[4]) if len(values) > 4 else None,
                    "o": parse_float(values[5]) if len(values) > 5 else None,
                    "v": parse_float(values[6]) if len(values) > 6 else None,
                    "h": parse_float(values[33]) if len(values) > 33 else None,
                    "l": parse_float(values[34]) if len(values) > 34 else None,
                    "a": (parse_float(values[37]) or 0) * 10000 if len(values) > 37 else None,
                }
            if quote_date != date_value or any(not row.get(key) or row[key] <= 0 for key in ("p", "o", "h", "l", "yc")):
                errors.append({"source": source, "error": "quote date mismatch or invalid OHLC"})
                continue
            close = row.get("p")
            if close is None:
                errors.append({"source": source, "error": "empty public quote"})
                continue
            open_price = row.get("o") if row.get("o") is not None else close
            high = row.get("h") if row.get("h") is not None else max(open_price, close)
            low = row.get("l") if row.get("l") is not None else min(open_price, close)
            return {
                "t": f"{date_value} 00:00:00",
                "o": open_price,
                "h": max(high, open_price, close),
                "l": min(low, open_price, close),
                "c": close,
                "pc": row.get("yc") if row.get("yc") is not None else open_price,
                "v": row.get("v"),
                "a": row.get("a"),
            }, {"source": source, "path": url.split("?", 1)[0]}
        except Exception as exc:
            errors.append({"source": source, "error": repr(exc)})
    return None, {"source": "public", "errors": errors}


def content_dates() -> list[str]:
    dates: set[str] = set()
    for folder, suffix in [
        (WORKSPACE / "outputs" / "daily_reviews", "_a_share_review.md"),
        (WORKSPACE / "inputs" / "premarket_plans", "_premarket_plan.md"),
    ]:
        for path in folder.glob(f"2026-*{suffix}"):
            dates.add(path.name[:10])
    today = date.today().isoformat()
    dates.add(today)
    return sorted(item for item in dates if item <= today)


def history_trading_dates(end_date: str, limit: int) -> list[str]:
    rows, _meta = fetch_index_history(end_date, INDEXES[PRIMARY_INDEX_ID])
    dates = sorted({item for item in (row_date(row) for row in rows) if item and item <= end_date})
    if end_date == today_value() and end_date not in dates:
        dates.append(end_date)
    return dates[-limit:]


def save_emotion(date_value: str, emotion: dict[str, Any], source: dict[str, Any], refresh_slot: str | None = None, index_id: str = PRIMARY_INDEX_ID) -> None:
    payload = {
        "date": date_value,
        "updatedAt": datetime.now(TZ).isoformat(),
        "indexId": index_id,
        "emotion": emotion,
        "source": source.get("source"),
        "path": source.get("path"),
    }
    if refresh_slot:
        payload["refreshSlot"] = refresh_slot
    write_json(cache_path(date_value, index_id), payload)


def refresh_index_date(index_id: str, date_value: str, force: bool = False) -> dict[str, Any]:
    index_config = INDEXES[index_id]
    today = today_value()
    if parse_date(date_value).weekday() >= 5:
        return {"indexId": index_id, "date": date_value, "status": "non_trading_day"}
    refresh_slot = latest_refresh_slot() if date_value == today else None
    cached_payload = load_cached_payload(date_value, index_id)
    cached = load_cached_emotion(date_value, index_id)
    if cached and not force and date_value == today and not refresh_slot:
        return {"indexId": index_id, "date": date_value, "status": "cached_before_first_slot", "emotion": cached}
    if not cached and not force and date_value == today and not refresh_slot:
        return {"indexId": index_id, "date": date_value, "status": "waiting_first_slot", "error": "before 09:30 refresh slot"}
    if cached and not force and date_value == today and refresh_slot and cached_payload and cached_payload.get("refreshSlot") == refresh_slot:
        return {"indexId": index_id, "date": date_value, "status": "cached_slot", "refreshSlot": refresh_slot, "emotion": cached}
    if cached and not force and date_value != today:
        return {"indexId": index_id, "date": date_value, "status": "cached", "emotion": cached}

    rows = load_existing_history(date_value, index_config)
    if rows and has_exact_row(rows, date_value) and not force and date_value != today:
        emotion = compute_emotion(rows_until(rows, date_value), index_config)
        if emotion:
            save_emotion(date_value, emotion, {"source": "daily_data", "path": str(raw_history_path(date_value, index_config))}, index_id=index_id)
            return {"indexId": index_id, "date": date_value, "status": "computed_from_existing_history", "emotion": emotion}

    try:
        rows, meta = fetch_index_history(date_value, index_config)
    except Exception:
        rows, meta = [], {"source": "history_unavailable"}
    if not rows:
        rows = load_prior_history(date_value, index_config)
        meta = {"source": "local_history"}
    source = meta
    if rows:
        rows = rows_until(rows, date_value)
    if rows and not has_exact_row(rows, date_value) and date_value == today:
        bar, bar_meta = fetch_public_index_bar(date_value, index_config)
        if bar:
            rows = [row for row in rows if str(row.get("t", ""))[:10] < date_value]
            rows.append(bar)
            source = bar_meta
    if rows:
        write_json(raw_history_path(date_value, index_config), rows)

    emotion = compute_emotion(rows_until(rows, date_value), index_config) if has_exact_row(rows, date_value) else None
    if emotion:
        save_emotion(date_value, emotion, source, refresh_slot=refresh_slot, index_id=index_id)
        return {"indexId": index_id, "date": date_value, "status": "refreshed", "refreshSlot": refresh_slot, "emotion": emotion, "source": source.get("source")}
    if cached:
        return {"indexId": index_id, "date": date_value, "status": "fallback_cached", "emotion": cached}
    return {"indexId": index_id, "date": date_value, "status": "missing", "error": "insufficient index history"}


def refresh_date(date_value: str, force: bool = False) -> dict[str, Any]:
    indexes: dict[str, Any] = {}
    for index_id in INDEXES:
        indexes[index_id] = refresh_index_date(index_id, date_value, force=force)
        time.sleep(0.03)
    primary = indexes[PRIMARY_INDEX_ID]
    return {
        **primary,
        "indexes": indexes,
    }


def run_site_generation() -> None:
    script = Path(__file__).with_name("generate_review_site.py")
    subprocess.run([sys.executable, str(script)], cwd=CANONICAL_REPO_ROOT, check=True)


def main() -> None:
    require_repo()
    parser = argparse.ArgumentParser(description="Refresh XiaoXie market emotion snapshots and optional site output.")
    parser.add_argument("--date", action="append", help="YYYY-MM-DD. Can be passed more than once. Defaults to all content dates <= today.")
    parser.add_argument("--last-trading-days", type=int, default=0, help="Refresh the latest N trading days through --end-date or today.")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD end date for --last-trading-days. Defaults to today.")
    parser.add_argument("--force", action="store_true", help="Refetch even if a cached emotion snapshot exists.")
    parser.add_argument("--site", action="store_true", help="Regenerate site after refreshing emotions.")
    args = parser.parse_args()

    targets = set(args.date or [])
    if args.last_trading_days:
        end_date = parse_date(args.end_date).isoformat() if args.end_date else today_value()
        targets.update(history_trading_dates(end_date, args.last_trading_days))
    if not targets:
        targets.update(content_dates())
    targets = sorted(targets)
    results = []
    for target in targets:
        results.append(refresh_date(target, force=args.force))
        time.sleep(0.05)

    payload = {
        "generatedAt": datetime.now(TZ).isoformat(),
        "targets": targets,
        "results": results,
        "missing": [item["date"] for item in results if item.get("status") == "missing"],
    }
    write_json(REPORT, payload)
    if args.site:
        run_site_generation()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
