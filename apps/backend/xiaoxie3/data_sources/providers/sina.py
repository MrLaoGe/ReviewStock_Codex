from __future__ import annotations

import time
from typing import Any

from ..cache import DataSourceCache
from ..utils import code_only, code_with_exchange, http_text, safe_float, same_trading_day, sina_symbol, now


SINA_BATCH_SIZE = 600


class SinaProvider:
    def __init__(self, cache: DataSourceCache) -> None:
        self.cache = cache

    def realtime_quotes(self, codes: list[str], ttl_seconds: int = 30) -> tuple[dict[str, dict[str, Any]], str, bool, int | None, Any]:
        clean_codes = [code_only(code) for code in codes]
        clean_codes = [code for code in clean_codes if code and not code.startswith(("4", "8"))]
        if not clean_codes:
            return {}, "新浪实时行情", False, None, {}
        cache_name = f"sina_realtime_quotes_{abs(hash(tuple(clean_codes))) % 100000000}.json"

        def fetch() -> Any:
            rows: dict[str, dict[str, Any]] = {}
            for start in range(0, len(clean_codes), SINA_BATCH_SIZE):
                batch = clean_codes[start : start + SINA_BATCH_SIZE]
                symbols = ",".join(sina_symbol(code) for code in batch)
                text = http_text(f"https://hq.sinajs.cn/list={symbols}", timeout=18, encoding="gbk")
                for line in text.splitlines():
                    if "hq_str_" not in line or "=" not in line:
                        continue
                    symbol = line.split("hq_str_", 1)[1].split("=", 1)[0]
                    code = code_only(symbol)
                    payload = line.split('"', 1)[1].rsplit('"', 1)[0] if '"' in line else ""
                    fields = payload.split(",")
                    if len(fields) < 32 or not fields[0].strip():
                        continue
                    prev_close = safe_float(fields[2])
                    latest = safe_float(fields[3])
                    amount = safe_float(fields[9], 0) or 0
                    quote_date = fields[30].strip()
                    quote_time = fields[31].strip()
                    if not latest or not prev_close or not same_trading_day(quote_date):
                        continue
                    rows[code] = {
                        "f2": latest,
                        "f3": round((latest / prev_close - 1) * 100, 2),
                        "f4": round(latest - prev_close, 2),
                        "f5": safe_float(fields[8], 0) or 0,
                        "f6": amount,
                        "f15": safe_float(fields[4]),
                        "f16": safe_float(fields[5]),
                        "f17": safe_float(fields[1]),
                        "f18": prev_close,
                        "sina_time": f"{quote_date} {quote_time}",
                    }
                time.sleep(0.03)
            return {"updated_at": now().isoformat(), "rows": rows}

        payload, cached, age = self.cache.cache_or_fetch("realtime_quotes", cache_name, ttl_seconds, fetch)
        rows = payload.get("rows") or {}
        return rows, "新浪实时行情缓存" if cached else "新浪实时行情", cached, age, payload

    def index_quote(self, code: str, ttl_seconds: int = 20) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        normalized_code = code_with_exchange(code)
        cache_name = f"sina_index_{normalized_code}.json"

        def fetch() -> Any:
            text = http_text(f"https://hq.sinajs.cn/list={sina_symbol(normalized_code)}", timeout=18, encoding="gbk")
            payload = ""
            for line in text.splitlines():
                if "hq_str_" in line and "=" in line and '"' in line:
                    payload = line.split('"', 1)[1].rsplit('"', 1)[0]
                    break
            return {"updated_at": now().isoformat(), "fields": payload.split(",") if payload else []}

        payload, cached, age = self.cache.cache_or_fetch("index_quotes", cache_name, ttl_seconds, fetch)
        fields = payload.get("fields") or []
        if len(fields) < 32 or not fields[0].strip():
            return None, "新浪指数行情缓存" if cached else "新浪指数行情", cached, age, payload
        prev_close = safe_float(fields[2])
        latest = safe_float(fields[3])
        quote_date = str(fields[30]).strip()
        quote_time = str(fields[31]).strip()
        if not latest or not prev_close or not same_trading_day(quote_date):
            return None, "新浪指数行情缓存" if cached else "新浪指数行情", cached, age, payload
        return {
            "code": normalized_code,
            "name": str(fields[0]).strip(),
            "latest": latest,
            "change_pct": round((latest / prev_close - 1) * 100, 2),
            "volume": safe_float(fields[8]),
            "amount": safe_float(fields[9]),
            "updated_at": f"{quote_date} {quote_time}",
        }, "新浪指数行情缓存" if cached else "新浪指数行情", cached, age, payload

    def tencent_global_index_quote(self, code: str, ttl_seconds: int = 20) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean = str(code or "").strip().upper().lstrip("^")
        symbol_map = {
            "IXIC": "usIXIC",
        }
        symbol = symbol_map.get(clean)
        if not symbol:
            return None, "腾讯全球指数", False, None, {}
        cache_name = f"tencent_global_index_{clean}.json"

        def fetch() -> Any:
            text = http_text(f"https://qt.gtimg.cn/q={symbol}", timeout=18, encoding="gbk", referer="https://gu.qq.com/")
            payload = ""
            for line in text.splitlines():
                if line.startswith(f"v_{symbol}=") and '"' in line:
                    payload = line.split('"', 1)[1].rsplit('"', 1)[0]
                    break
            return {"updated_at": now().isoformat(), "fields": payload.split("~") if payload else []}

        payload, cached, age = self.cache.cache_or_fetch("index_quotes", cache_name, ttl_seconds, fetch)
        fields = payload.get("fields") or []
        if len(fields) < 33:
            return None, "腾讯全球指数缓存" if cached else "腾讯全球指数", cached, age, payload
        latest = safe_float(fields[3])
        change_pct = safe_float(fields[32])
        if latest is None:
            return None, "腾讯全球指数缓存" if cached else "腾讯全球指数", cached, age, payload
        return {
            "code": clean,
            "name": str(fields[1] or clean),
            "latest": latest,
            "change_pct": change_pct,
            "volume": safe_float(fields[6]),
            "amount": safe_float(fields[6]),
            "updated_at": str(fields[30] or payload.get("updated_at") or now().isoformat()),
        }, "腾讯全球指数缓存" if cached else "腾讯全球指数", cached, age, payload

