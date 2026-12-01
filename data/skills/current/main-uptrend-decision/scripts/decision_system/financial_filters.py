from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from .market_data import load_zhitu_pool
from .paths import WORKSPACE

CACHE_DIR = WORKSPACE / "data" / "main_uptrend_decision" / "financial_filters"
NET_PROFIT_KEYS = (
    "归属于上市公司股东的净利润",
    "归属于母公司所有者的净利润",
    "归母净利润",
    "净利润",
    "jlr",
    "net_profit",
    "netprofit",
    "parent_net_profit",
    "np_parent_company_owners",
    "net_profit_parent_company",
    "net_profit_atsopc",
    "n_income_attr_p",
    "net_profit_excl_min_int_inc",
)
DATE_KEYS = (
    "报告期",
    "报告日期",
    "截止日期",
    "公告日期",
    "end_date",
    "report_date",
    "date",
    "rq",
    "bgq",
    "year",
    "ann_date",
    "f_ann_date",
)
ANNUAL_WORDS = ("年报", "年度", "12-31", "1231")


def apply_consecutive_loss_filter(
    market_data: dict[str, Any],
    mainlines: list[dict[str, Any]],
    target_date: str,
    fetch_missing: bool = True,
) -> dict[str, Any]:
    """Mutate current market-pool rows with the consecutive-loss hard filter."""
    current = market_data.get("current") or {}
    rows = current.get("rows") or []
    mainline_labels = {item.get("name") for item in mainlines if item.get("role") in {"main_attack", "rotation"}}
    summary = {"checked": 0, "excluded": 0, "data_gap": 0, "errors": []}
    api_pool = None

    for row in rows:
        if row.get("reject_reason"):
            continue
        if not (set(row.get("labels") or []) & mainline_labels):
            continue
        if api_pool is None and fetch_missing:
            api_pool = load_zhitu_pool()
        result = consecutive_loss_status(row.get("code") or "", target_date, api_pool=api_pool, fetch_missing=fetch_missing)
        row["financial_filter"] = result
        if result.get("status") == "checked":
            summary["checked"] += 1
        elif result.get("status") in {"insufficient_data", "fetch_failed", "cache_only_miss"}:
            summary["data_gap"] += 1
        if result.get("consecutive_loss"):
            row["reject_reason"] = "连续两年亏损"
            summary["excluded"] += 1
        if result.get("error"):
            summary["errors"].append({"code": row.get("code"), "error": result.get("error")})

    summary["errors"] = summary["errors"][:12]
    return summary


def consecutive_loss_status(
    code: str,
    target_date: str,
    api_pool: Any = None,
    fetch_missing: bool = True,
) -> dict[str, Any]:
    code = re.sub(r"\D", "", str(code or ""))[:6]
    if not code:
        return {"status": "insufficient_data", "consecutive_loss": False, "reason": "缺少股票代码"}

    cached = read_cache(code)
    if cached:
        return cached
    if not fetch_missing or api_pool is None:
        return {"status": "cache_only_miss", "consecutive_loss": False, "reason": "未找到财务缓存"}

    try:
        data, meta = api_pool.request_zhitu(income_path(code, target_date), timeout=10, pause=0.05)
    except Exception as exc:
        return {
            "status": "fetch_failed",
            "consecutive_loss": False,
            "reason": "财务数据获取失败",
            "error": redact_error(repr(exc)),
        }

    rows = flatten_rows(data)
    result = parse_consecutive_loss(rows)
    result["source"] = "zhituapi:hs/fin/income"
    result["code"] = code
    result["generated_at"] = datetime.now(timezone.utc).isoformat()
    errors = [redact_error(item.get("error", "")) for item in (meta or {}).get("errors", [])]
    if errors and result.get("status") != "checked":
        result["error"] = "; ".join(errors[:3])
    write_cache(code, result)
    return result


def parse_consecutive_loss(rows: list[dict[str, Any]]) -> dict[str, Any]:
    annual: dict[int, dict[str, Any]] = {}
    for row in rows:
        year = row_year(row)
        if year is None or not is_annual_row(row):
            continue
        profit, key = row_net_profit(row)
        if profit is None:
            continue
        annual[year] = {"year": year, "net_profit": profit, "field": key}

    latest = [annual[year] for year in sorted(annual, reverse=True)[:2]]
    if len(latest) < 2:
        return {
            "status": "insufficient_data",
            "consecutive_loss": False,
            "years": latest,
            "reason": "最近两年年度净利润数据不足",
        }
    consecutive = all(float(item["net_profit"]) < 0 for item in latest)
    return {
        "status": "checked",
        "consecutive_loss": consecutive,
        "years": latest,
        "reason": "连续两年年度净利润为负" if consecutive else "最近两年未连续亏损",
    }


def income_path(code: str, target_date: str) -> str:
    year = int(str(target_date)[:4])
    start = f"{year - 4}0101"
    end = re.sub(r"\D", "", target_date)[:8]
    return f"hs/fin/income/{code_with_exchange(code)}?st={start}&et={end}"


def code_with_exchange(code: str) -> str:
    if code.startswith("6"):
        return f"{code}.SH"
    if code.startswith(("0", "2", "3")):
        return f"{code}.SZ"
    if code.startswith(("8", "9")):
        return f"{code}.BJ"
    return code


def flatten_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("data", "list", "items", "result", "rows"):
            rows = flatten_rows(data.get(key))
            if rows:
                return rows
        return [data]
    return []


def row_year(row: dict[str, Any]) -> int | None:
    text = " ".join(str(row.get(key) or "") for key in DATE_KEYS)
    text = text or " ".join(str(value or "") for value in row.values() if not isinstance(value, (dict, list)))
    match = re.search(r"(20\d{2})", text)
    return int(match.group(1)) if match else None


def is_annual_row(row: dict[str, Any]) -> bool:
    text = " ".join(str(value or "") for value in row.values() if not isinstance(value, (dict, list)))
    return any(word in text for word in ANNUAL_WORDS)


def row_net_profit(row: dict[str, Any]) -> tuple[float | None, str]:
    for expected in NET_PROFIT_KEYS:
        for key, value in row.items():
            key_text = str(key)
            key_lower = key_text.lower()
            expected_lower = expected.lower()
            if expected_lower == key_lower or expected_lower in key_lower or expected in key_text:
                parsed = parse_number(value)
                if parsed is not None:
                    return parsed, key_text
    for key, value in row.items():
        key_text = str(key)
        if "净利润" in key_text and not any(skip in key_text for skip in ("率", "同比", "增长")):
            parsed = parse_number(value)
            if parsed is not None:
                return parsed, key_text
    return None, ""


def parse_number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    text = str(value).strip().replace(",", "")
    negative = text.startswith("(") and text.endswith(")") or "亏损" in text
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    number = float(match.group(0))
    if "亿" in text:
        number *= 100000000
    elif "万" in text:
        number *= 10000
    if negative and number > 0:
        number = -number
    return number


def read_cache(code: str) -> dict[str, Any] | None:
    path = CACHE_DIR / f"{code}.json"
    if not path.exists():
        return None
    try:
        cached = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return None
    return cached if isinstance(cached, dict) else None


def write_cache(code: str, payload: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{code}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def redact_error(text: str) -> str:
    return re.sub(r"token=[^&\s]+", "token=***", str(text))
