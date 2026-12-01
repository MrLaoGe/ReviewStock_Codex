from __future__ import annotations

import importlib.util
import json
import re
import time
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

from .paths import REPO_ROOT, WORKSPACE

POOL_NAMES = ("qsgc", "ztgc", "zbgc")
CACHE_DIR = WORKSPACE / "data" / "main_uptrend_decision" / "active_pools"
TAIL_CACHE_DIR = WORKSPACE / "data" / "daily_data" / "tail_close_universe" / "range_backtest" / "active_pools"

LABEL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "AI硬件": ("AI硬件", "算力", "数据中心", "服务器", "液冷", "CPO", "光模块", "光通信", "通信设备", "PCB", "元件"),
    "PCB": ("PCB", "印制电路", "覆铜板", "元件"),
    "CPO": ("CPO", "光模块", "光器件"),
    "光通信": ("光通信", "光模块", "通信设备", "通信服务"),
    "半导体": ("半导体", "芯片", "集成电路", "先进封装", "存储芯片", "封测"),
    "机器人": ("机器人", "通用设备", "减速器", "伺服", "工业母机"),
    "商业航天": ("商业航天", "航天", "卫星", "航空装备"),
    "军工": ("军工", "国防军工", "航空装备", "航天"),
    "储能": ("储能", "电池", "电力设备", "新能源", "光伏", "锂电"),
    "有色金属": ("有色", "小金属", "稀土", "金属", "锂矿", "铜", "铝"),
    "电力": ("电力", "火电", "水电", "绿电", "电网"),
}


def recent_review_dates(target_date: str, lookback: int = 5) -> list[str]:
    review_dates = {path.name[:10] for path in (WORKSPACE / "outputs" / "daily_reviews").glob("*_a_share_review.md")}
    cache_dates = {path.stem[:10] for path in CACHE_DIR.glob("*.json")} | {path.stem[:10] for path in TAIL_CACHE_DIR.glob("*.json")}
    dates = sorted((review_dates | cache_dates))
    dates = [item for item in dates if item <= target_date]
    if target_date not in dates:
        dates.append(target_date)
        dates = sorted(set(dates))
    return dates[-lookback:]


def load_market_data(target_date: str, lookback: int = 5, fetch_missing: bool = True, allow_small_cap: bool = False) -> dict[str, Any]:
    dates = recent_review_dates(target_date, lookback=lookback)
    snapshots = []
    fetch_errors: list[dict[str, Any]] = []
    api_pool = None
    for item_date in dates:
        raw_pools, source, errors = load_active_pools(item_date)
        if not raw_pools and fetch_missing and item_date == target_date:
            if api_pool is None:
                api_pool = load_zhitu_pool()
            raw_pools, source, errors = fetch_active_pools(api_pool, item_date)
        fetch_errors.extend(errors)
        rows = normalize_pool_rows(raw_pools, allow_small_cap=allow_small_cap)
        snapshots.append(
            {
                "date": item_date,
                "source": source,
                "pools": {name: len(raw_pools.get(name, [])) for name in POOL_NAMES},
                "rows": rows,
                "available": any(raw_pools.get(name) for name in POOL_NAMES),
            }
        )

    target_snapshot = next((item for item in reversed(snapshots) if item["date"] == target_date), None)
    reference_snapshot = next((item for item in reversed(snapshots) if item.get("available")), None)
    current = target_snapshot if target_snapshot and target_snapshot.get("available") else reference_snapshot
    target_available = bool(target_snapshot and target_snapshot.get("available"))
    reference_date = current.get("date") if current else None
    available_count = sum(1 for item in snapshots if item.get("available"))
    return {
        "target_date": target_date,
        "reference_date": reference_date,
        "target_available": target_available,
        "is_reference": bool(current and reference_date != target_date),
        "dates": dates,
        "snapshots": snapshots,
        "current": current,
        "available": bool(current and current.get("available")),
        "coverage": {
            "available_days": available_count,
            "requested_days": len(dates),
            "missing_dates": [item["date"] for item in snapshots if not item.get("available")],
            "target_available": target_available,
            "reference_date": reference_date,
            "is_reference": bool(current and reference_date != target_date),
        },
        "fetch_errors": fetch_errors[:12],
        "data_source": current.get("source") if current else "none",
    }


def load_active_pools(target_date: str) -> tuple[dict[str, list[dict[str, Any]]], str, list[dict[str, Any]]]:
    for path, source in (
        (CACHE_DIR / f"{target_date}.json", "workspace:data/main_uptrend_decision/active_pools"),
        (TAIL_CACHE_DIR / f"{target_date}.json", "workspace:tail_close_active_pools"),
    ):
        if not path.exists():
            continue
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        pools = {name: raw.get(name, []) if isinstance(raw.get(name, []), list) else [] for name in POOL_NAMES}
        if any(pools.values()):
            return pools, source, []
    return {}, "none", []


def fetch_active_pools(api_pool: Any, target_date: str) -> tuple[dict[str, list[dict[str, Any]]], str, list[dict[str, Any]]]:
    pools: dict[str, list[dict[str, Any]]] = {}
    errors: list[dict[str, Any]] = []
    for name in POOL_NAMES:
        data, meta = request_zhitu_limited(api_pool, f"hs/pool/{name}/{target_date}", timeout=6)
        if isinstance(data, list):
            pools[name] = data
        else:
            pools[name] = []
        for item in meta.get("errors", []):
            errors.append(redact_error({"pool": name, **item}))
    if any(pools.values()):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{target_date}.json").write_text(json.dumps(pools, ensure_ascii=False), encoding="utf-8")
        return pools, "zhituapi:hs/pool/qsgc+ztgc+zbgc", errors
    return pools, "zhituapi:empty", errors


def request_zhitu_limited(api_pool: Any, path: str, timeout: int = 6) -> tuple[Any, dict[str, Any]]:
    errors = []
    source = "zhituapi"
    for index, token in enumerate((api_pool.tokens.get(source) or [])[:2]):
        sep = "&" if "?" in path else "?"
        url = f"https://api.zhituapi.com/{path}{sep}token={token}"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(request, timeout=timeout).read().decode("utf-8")
            data = json.loads(raw)
            if data not in (None, [], {}):
                return data, {"source": source, "token_index": index, "errors": errors}
            errors.append({"source": source, "token_index": index, "error": "empty response"})
        except Exception as exc:
            errors.append({"source": source, "token_index": index, "error": repr(exc)})
        time.sleep(0.03)
    return None, {"source": "zhituapi", "token_index": None, "errors": errors}


def load_zhitu_pool() -> Any:
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTokenPool(REPO_ROOT)


def normalize_pool_rows(raw_pools: dict[str, list[dict[str, Any]]], *, allow_small_cap: bool = False) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for pool_name, rows in raw_pools.items():
        for row in rows or []:
            code = code_text(row)
            if not code:
                continue
            target = merged.setdefault(
                code,
                {
                    "code": code,
                    "stock": row.get("mc") or row.get("name") or "",
                    "industry": row.get("hy") or row.get("industry") or "",
                    "pools": [],
                    "raw_text": "",
                    "market_cap_yi": market_cap_yi(row),
                    "pct": 0.0,
                    "amount": 0.0,
                    "turnover": 0.0,
                    "limit_count": 0,
                },
            )
            if pool_name not in target["pools"]:
                target["pools"].append(pool_name)
            target["stock"] = target["stock"] or row.get("mc") or row.get("name") or ""
            target["industry"] = target["industry"] or row.get("hy") or row.get("industry") or ""
            target["market_cap_yi"] = target["market_cap_yi"] or market_cap_yi(row)
            target["pct"] = max(float(target.get("pct") or 0), num(row.get("zf") or row.get("zdf") or row.get("pct")) or 0.0)
            target["amount"] = max(float(target.get("amount") or 0), num(row.get("cje") or row.get("amount")) or 0.0)
            target["turnover"] = max(float(target.get("turnover") or 0), num(row.get("hs") or row.get("turnover")) or 0.0)
            target["limit_count"] = max(int(target.get("limit_count") or 0), parse_limit_count(row.get("tj") or row.get("limit_count")))
            target["raw_text"] += " " + row_text(row)

    for item in merged.values():
        item["labels"] = sorted(row_labels(item))
        item["pools"] = sorted(item["pools"])
        item["amount_yi"] = round(float(item.get("amount") or 0) / 100000000, 3)
        item["reject_reason"] = candidate_reject_reason(item, allow_small_cap=allow_small_cap)
    return list(merged.values())


def row_labels(row: dict[str, Any]) -> set[str]:
    text = f"{row.get('stock') or ''} {row.get('industry') or ''} {row.get('raw_text') or ''}"
    labels = {label for label, keys in LABEL_KEYWORDS.items() if any(key in text for key in keys)}
    if not labels and row.get("industry"):
        labels.add(str(row["industry"])[:12])
    return labels


def candidate_reject_reason(row: dict[str, Any], *, allow_small_cap: bool = False) -> str:
    code = row.get("code") or ""
    name = str(row.get("stock") or "").upper()
    if code.startswith("688"):
        return "科创板默认排除"
    if code.startswith(("300", "301")):
        return "创业板默认排除"
    if "ST" in name or "退" in name:
        return "ST/退市风险"
    cap = row.get("market_cap_yi")
    if not allow_small_cap and cap is not None and float(cap) < 100:
        return "市值小于100亿"
    return ""


def label_rows_by_date(market_data: dict[str, Any]) -> dict[str, dict[str, list[dict[str, Any]]]]:
    out: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for snapshot in market_data.get("snapshots", []):
        for row in snapshot.get("rows", []):
            for label in row.get("labels", []):
                out[label][snapshot["date"]].append(row)
    return out


def code_text(row: dict[str, Any]) -> str:
    raw = re.sub(r"\D", "", str(row.get("dm") or row.get("code") or row.get("stock_code") or ""))
    return raw[:6] if len(raw) >= 6 else ""


def row_text(row: dict[str, Any]) -> str:
    return " ".join(str(value or "") for value in row.values() if not isinstance(value, (dict, list)))


def num(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def market_cap_yi(row: dict[str, Any]) -> float | None:
    value = num(row.get("zsz") or row.get("total_mv") or row.get("market_cap"))
    if value is None:
        return None
    return round(value / 100000000, 2) if value > 1000000 else round(value, 2)


def parse_limit_count(value: Any) -> int:
    match = re.search(r"(\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


def redact_error(item: dict[str, Any]) -> dict[str, Any]:
    clean = {}
    for key, value in item.items():
        text = str(value)
        text = re.sub(r"token=[^&\s]+", "token=***", text)
        clean[key] = text
    return clean
