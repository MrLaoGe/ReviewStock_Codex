from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any


def now() -> datetime:
    return datetime.now()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "-", "--"):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    number = safe_float(value)
    if number is None:
        return default
    return int(number)


def code_only(value: Any) -> str:
    text = str(value or "").strip().upper()
    for suffix in (".SH", ".SZ", ".BJ", ".SS"):
        text = text.replace(suffix, "")
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[-6:] if len(digits) >= 6 else digits


def code_with_exchange(code: str) -> str:
    upper = str(code or "").strip().upper()
    if any(ch.isalpha() for ch in upper) and not upper.endswith((".SH", ".SS", ".SZ", ".BJ")):
        return upper.lstrip("^")
    clean = code_only(code)
    if upper.endswith(".SH") or upper.endswith(".SS"):
        return f"{clean}.SH"
    if upper.endswith(".SZ"):
        return f"{clean}.SZ"
    if upper.endswith(".BJ"):
        return f"{clean}.BJ"
    if clean.startswith("92"):
        return f"{clean}.BJ"
    if clean.startswith(("6", "9")):
        return f"{clean}.SH"
    if clean.startswith(("8", "4")):
        return f"{clean}.BJ"
    return f"{clean}.SZ"


def eastmoney_secid(code: str) -> str:
    clean = code_only(code)
    upper = str(code or "").strip().upper()
    if any(ch.isalpha() for ch in upper) and not upper.endswith((".SH", ".SS", ".SZ", ".BJ")):
        return f"100.{upper.lstrip('^')}"
    if upper.endswith(".SH") or clean.startswith(("6", "9")):
        return f"1.{clean}"
    if upper.endswith(".BJ") or clean.startswith(("8", "4")):
        return f"0.{clean}"
    return f"0.{clean}"


def sina_symbol(code: str) -> str:
    clean = code_only(code)
    upper = str(code or "").strip().upper()
    global_symbols = {
        "IXIC": "int_nasdaq",
        "N225": "int_nikkei",
    }
    if upper.lstrip("^") in global_symbols:
        return global_symbols[upper.lstrip("^")]
    if upper.endswith(".SH") or upper.endswith(".SS"):
        return f"sh{clean}"
    if upper.endswith(".SZ"):
        return f"sz{clean}"
    if clean.startswith(("6", "9")):
        return f"sh{clean}"
    return f"sz{clean}"


def is_heatmap_excluded_stock(row: dict[str, Any]) -> bool:
    name = str(row.get("f14") or "").strip().upper()
    industry = str(row.get("f100") or "").strip()
    if not name:
        return True
    if industry in {"", "-", "--", "—", "未分类"}:
        return True
    if "退" in name or "退市" in industry:
        return True
    return name.startswith(("ST", "*ST", "SST", "S*ST"))


def same_trading_day(value: str) -> bool:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date() == now().date()
    except ValueError:
        return False


def http_json(url: str, timeout: int = 12, encoding: str = "utf-8", referer: str = "https://quote.eastmoney.com/", user_agent: str = "Mozilla/5.0 (compatible; XiaoXie3/1.0)") -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Referer": referer,
            "Accept": "application/json,text/plain,*/*",
        },
    )
    raw = urllib.request.urlopen(request, timeout=timeout).read().decode(encoding, errors="ignore")
    return json.loads(raw)


def http_text(url: str, timeout: int = 12, encoding: str = "utf-8", referer: str = "https://finance.sina.com.cn/") -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; XiaoXie3/1.0)",
            "Referer": referer,
            "Accept": "text/plain,*/*",
        },
    )
    return urllib.request.urlopen(request, timeout=timeout).read().decode(encoding, errors="ignore")


def normalize_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "list", "items", "rows"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [item for item in rows if isinstance(item, dict)]
        nested = payload.get("data")
        if isinstance(nested, dict):
            for key in ("list", "items", "rows"):
                rows = nested.get(key)
                if isinstance(rows, list):
                    return [item for item in rows if isinstance(item, dict)]
    return []


def extract_news_rows(payload: Any) -> list[dict[str, Any]]:
    candidates: list[Any] = []
    if isinstance(payload, dict):
        candidates.extend([payload.get("data"), payload.get("items"), payload.get("list"), payload.get("ywad")])
        data = payload.get("data")
        if isinstance(data, dict):
            candidates.extend([data.get("list"), data.get("items"), data.get("data"), data.get("zhibo")])
        result = payload.get("result")
        if isinstance(result, dict):
            result_data = result.get("data")
            if isinstance(result_data, dict):
                candidates.extend([result_data.get("zhibo"), result_data.get("focus"), result_data.get("list")])
    for candidate in candidates:
        if isinstance(candidate, list):
            rows = [item for item in candidate if isinstance(item, dict)]
            if rows:
                return rows
    return []


def payload_shape(payload: Any) -> str:
    if isinstance(payload, list):
        sample = payload[0] if payload else None
        if isinstance(sample, dict):
            return f"list[{len(payload)}] fields={','.join(list(sample)[:8])}"
        return f"list[{len(payload)}]"
    if isinstance(payload, dict):
        return f"dict fields={','.join(list(payload)[:8])}"
    return type(payload).__name__


def raw_field_summary(payload: Any) -> list[str]:
    if isinstance(payload, dict):
        return list(payload)[:30]
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return list(payload[0])[:30]
    return []


def safe_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    message = repr(exc)
    return re.sub(r"token=[^&'\"\s>]+", "token=***", message)
