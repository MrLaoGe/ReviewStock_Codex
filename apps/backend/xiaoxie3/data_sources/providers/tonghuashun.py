from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from ..cache import DataSourceCache
from ..utils import http_text, now, safe_float, same_trading_day


THS_INDEX_SYMBOLS = {
    "000001.SH": "1A0001",
    "399001.SZ": "399001",
    "399006.SZ": "399006",
    "000680.SH": "1B0680",
}


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _publish_time(value: Any) -> str:
    text = _clean_text(value)
    match = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})\s+(\d{1,2}:\d{2})(?::\d{2})?", text)
    if not match:
        return text
    year, month, day, clock = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d} {clock}:00"


def _stock_codes(*values: Any) -> list[str]:
    codes: list[str] = []
    for value in values:
        if value in (None, ""):
            continue
        if isinstance(value, list):
            raw_values = value
        else:
            raw_values = re.split(r"[,，;；\s]+", str(value))
        for raw in raw_values:
            match = re.search(r"(?<!\d)([036]\d{5})(?!\d)", str(raw))
            if match:
                codes.append(match.group(1))
    return list(dict.fromkeys(codes))


def _extract_items(script: str) -> list[dict[str, Any]]:
    match = re.search(r"\bitem\s*:\s*\[", script)
    if not match:
        return []
    start = match.end() - 1
    depth = 0
    in_string = False
    escaped = False
    end = -1
    for index in range(start, len(script)):
        char = script[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end <= start:
        return []
    try:
        payload = json.loads(script[start:end])
    except json.JSONDecodeError:
        return []
    return [item for item in payload if isinstance(item, dict)]


def _jsonp_object(script: str) -> dict[str, Any]:
    start = script.find("{")
    end = script.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("同花顺行情响应不包含 JSON 对象")
    payload = json.loads(script[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("同花顺行情响应结构无效")
    return payload


def _normalize_market_quote_payload(code: str, key: str, current_script: str, minute_script: str) -> dict[str, Any]:
    current = _jsonp_object(current_script).get(key)
    minute = _jsonp_object(minute_script).get(key)
    if not isinstance(current, dict) or not isinstance(minute, dict):
        raise ValueError(f"同花顺行情 {code} 缺少行情主体")

    trade_date = str(current.get("1") or "").strip()
    minute_date = str(minute.get("date") or "").strip()
    latest = safe_float(current.get("11"))
    previous_close = safe_float(minute.get("pre"))
    if len(trade_date) != 8 or trade_date != minute_date:
        raise ValueError(f"同花顺行情 {code} 的日线与分时日期不一致")
    if latest is None or latest <= 0 or previous_close is None or previous_close <= 0:
        raise ValueError(f"同花顺行情 {code} 缺少有效现价或昨收")

    update_clock = str(current.get("dt") or "1500").strip().zfill(4)[-4:]
    updated_at = datetime.strptime(f"{trade_date}{update_clock}", "%Y%m%d%H%M")
    return {
        "updated_at": now().isoformat(),
        "quote": {
            "code": code,
            "name": str(current.get("name") or minute.get("name") or code).strip(),
            "latest": latest,
            "previous_close": previous_close,
            "change_pct": round((latest / previous_close - 1) * 100, 2),
            "volume": safe_float(current.get("13")),
            "amount": safe_float(current.get("19")),
            "trade_date": datetime.strptime(trade_date, "%Y%m%d").strftime("%Y-%m-%d"),
            "updated_at": updated_at.isoformat(),
        },
    }


def _normalize_concept_index_payload(index_code: str, current_script: str, minute_script: str) -> dict[str, Any]:
    payload = _normalize_market_quote_payload(index_code, f"48_{index_code}", current_script, minute_script)
    payload["quote"]["index_code"] = index_code
    return payload


def _normalize_board_breadth_html(html: str) -> dict[str, Any]:
    match = re.search(
        r"<dt>\s*涨跌家数\s*</dt>\s*<dd>.*?"
        r'class="arr-rise-s"[^>]*>\s*(\d+)\s*</span>.*?'
        r'class="arr-fall-s"[^>]*>\s*(\d+)\s*</span>',
        html,
        flags=re.DOTALL,
    )
    if not match:
        raise ValueError("同花顺板块详情页缺少涨跌家数")
    advance_count = int(match.group(1))
    decline_count = int(match.group(2))
    priced_count = advance_count + decline_count
    return {
        "advance_count": advance_count,
        "decline_count": decline_count,
        "breadth_ratio": round(advance_count / priced_count * 100, 1) if priced_count else None,
        "updated_at": now().isoformat(),
    }


def _normalize_minute_rows(code: str, key: str, minute_script: str) -> dict[str, Any]:
    minute = _jsonp_object(minute_script).get(key)
    if not isinstance(minute, dict):
        raise ValueError(f"同花顺分时行情 {code} 缺少行情主体")
    trade_date = str(minute.get("date") or "").strip()
    if len(trade_date) != 8:
        raise ValueError(f"同花顺分时行情 {code} 缺少交易日期")

    buckets: dict[str, list[dict[str, float]]] = {}
    for raw_row in str(minute.get("data") or "").split(";"):
        fields = raw_row.split(",")
        if len(fields) < 5 or len(fields[0]) != 4:
            continue
        price = safe_float(fields[1])
        amount = safe_float(fields[2], 0) or 0
        volume = safe_float(fields[4], 0) or 0
        if price is None or price <= 0:
            continue
        hour = int(fields[0][:2])
        minute_value = int(fields[0][2:])
        bucket_minute = (minute_value // 5) * 5
        bucket_key = f"{trade_date} {hour:02d}:{bucket_minute:02d}:00"
        buckets.setdefault(bucket_key, []).append({"price": price, "amount": amount, "volume": volume})

    rows: list[dict[str, Any]] = []
    for bucket_key in sorted(buckets):
        part = buckets[bucket_key]
        rows.append(
            {
                "time": datetime.strptime(bucket_key, "%Y%m%d %H:%M:%S").isoformat(sep=" "),
                "open": part[0]["price"],
                "high": max(item["price"] for item in part),
                "low": min(item["price"] for item in part),
                "close": part[-1]["price"],
                "volume": sum(item["volume"] for item in part),
                "amount": sum(item["amount"] for item in part),
            }
        )
    return {
        "updated_at": now().isoformat(),
        "trade_date": datetime.strptime(trade_date, "%Y%m%d").strftime("%Y-%m-%d"),
        "rows": rows,
    }


class TonghuashunProvider:
    def __init__(self, cache: DataSourceCache) -> None:
        self.cache = cache

    def real_time_news(self) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        url = "http://stock.10jqka.com.cn/thsgd/realtimenews.js"
        payload, cached, age = self.cache.cache_or_fetch(
            "news",
            "tonghuashun_realtimenews_latest.js.json",
            300,
            lambda: http_text(url, timeout=15, encoding="gbk", referer="https://news.10jqka.com.cn/realtimenews.html"),
        )
        script = str(payload or "")
        normalized: list[dict[str, Any]] = []
        for row in _extract_items(script):
            title = _clean_text(row.get("title"))
            content = _clean_text(row.get("content"))
            if not title and content:
                title = content[:48] + ("..." if len(content) > 48 else "")
            if not title:
                continue
            item_url = _clean_text(row.get("url") or row.get("curl"))
            seq = _clean_text(row.get("seq"))
            if not item_url and seq:
                item_url = f"https://news.10jqka.com.cn/field/{seq}.shtml"
            normalized.append(
                {
                    "publish_time": _publish_time(row.get("pubDate")),
                    "title": title,
                    "summary": content or title,
                    "url": item_url or "https://news.10jqka.com.cn/realtimenews.html",
                    "source": _clean_text(row.get("source")) or "同花顺7x24快讯",
                    "related_codes": _stock_codes(row.get("stockCode"), row.get("stocks"), title, content),
                    "related_sectors": [],
                    "external_id": seq,
                }
            )
        return normalized, "同花顺7x24快讯缓存" if cached else "同花顺7x24快讯", cached, age, script

    def concept_index_quote(
        self,
        index_code: str,
        ttl_seconds: int = 60,
    ) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean_code = str(index_code or "").strip()
        if not re.fullmatch(r"8\d{5}", clean_code):
            raise ValueError("同花顺概念指数代码必须是 8 开头的六位代码")

        def fetch() -> dict[str, Any]:
            referer = "https://q.10jqka.com.cn/gn/"
            current_script = http_text(
                f"https://d.10jqka.com.cn/v6/line/48_{clean_code}/01/today.js",
                timeout=18,
                referer=referer,
            )
            minute_script = http_text(
                f"https://d.10jqka.com.cn/v6/time/48_{clean_code}/last.js",
                timeout=18,
                referer=referer,
            )
            return _normalize_concept_index_payload(clean_code, current_script, minute_script)

        payload, cached, age = self.cache.cache_or_fetch(
            "board_index_quotes",
            f"tonghuashun_concept_index_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        quote = payload.get("quote") if isinstance(payload, dict) else None
        source = "同花顺概念指数当日行情缓存" if cached else "同花顺概念指数当日行情"
        if not isinstance(quote, dict) or not same_trading_day(str(quote.get("trade_date") or "")):
            return None, source, cached, age, payload
        return quote, source, cached, age, payload

    def board_breadth(
        self,
        detail_code: str,
        category: str = "concept",
        ttl_seconds: int = 60,
    ) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean_code = re.sub(r"\D", "", str(detail_code or ""))[-6:]
        if not re.fullmatch(r"\d{6}", clean_code):
            raise ValueError("同花顺板块详情代码必须是六位数字")
        if category not in {"concept", "industry"}:
            raise ValueError("同花顺板块类型必须是 concept 或 industry")

        section = "gn" if category == "concept" else "thshy"

        def fetch() -> dict[str, Any]:
            referer = f"https://q.10jqka.com.cn/{section}/"
            html = http_text(
                f"https://q.10jqka.com.cn/{section}/detail/code/{clean_code}/",
                timeout=18,
                encoding="gbk",
                referer=referer,
            )
            return _normalize_board_breadth_html(html)

        payload, cached, age = self.cache.cache_or_fetch(
            "board_breadth",
            f"tonghuashun_{category}_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        breadth = payload if isinstance(payload, dict) else None
        source = "同花顺板块涨跌家数缓存" if cached else "同花顺板块涨跌家数"
        return breadth, source, cached, age, payload

    def stock_quote(
        self,
        code: str,
        ttl_seconds: int = 30,
    ) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean_code = re.sub(r"\D", "", str(code or ""))[-6:]
        if not re.fullmatch(r"\d{6}", clean_code):
            raise ValueError("同花顺股票代码必须是六位数字")

        def fetch() -> dict[str, Any]:
            key = f"hs_{clean_code}"
            referer = f"https://stockpage.10jqka.com.cn/{clean_code}/"
            current_script = http_text(
                f"https://d.10jqka.com.cn/v6/line/{key}/01/today.js",
                timeout=18,
                referer=referer,
            )
            minute_script = http_text(
                f"https://d.10jqka.com.cn/v6/time/{key}/last.js",
                timeout=18,
                referer=referer,
            )
            return _normalize_market_quote_payload(clean_code, key, current_script, minute_script)

        payload, cached, age = self.cache.cache_or_fetch(
            "realtime_quotes",
            f"tonghuashun_stock_quote_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        quote = payload.get("quote") if isinstance(payload, dict) else None
        source = "同花顺个股当日行情缓存" if cached else "同花顺个股当日行情"
        if not isinstance(quote, dict) or not same_trading_day(str(quote.get("trade_date") or "")):
            return None, source, cached, age, payload
        return quote, source, cached, age, payload

    def index_quote(
        self,
        code: str,
        ttl_seconds: int = 30,
    ) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean_code = str(code or "").strip().upper()
        symbol = THS_INDEX_SYMBOLS.get(clean_code)
        if not symbol:
            return None, "同花顺指数行情", False, None, {}

        def fetch() -> dict[str, Any]:
            key = f"zs_{symbol}"
            current_script = http_text(
                f"https://d.10jqka.com.cn/v4/line/{key}/01/today.js",
                timeout=18,
                referer="https://q.10jqka.com.cn/zs/",
            )
            minute_script = http_text(
                f"https://d.10jqka.com.cn/v4/time/{key}/last.js",
                timeout=18,
                referer="https://q.10jqka.com.cn/zs/",
            )
            return _normalize_market_quote_payload(clean_code, key, current_script, minute_script)

        payload, cached, age = self.cache.cache_or_fetch(
            "index_quotes",
            f"tonghuashun_index_quote_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        quote = payload.get("quote") if isinstance(payload, dict) else None
        source = "同花顺指数当日行情缓存" if cached else "同花顺指数当日行情"
        if not isinstance(quote, dict) or not same_trading_day(str(quote.get("trade_date") or "")):
            return None, source, cached, age, payload
        return quote, source, cached, age, payload

    def stock_minute_5m(
        self,
        code: str,
        ttl_seconds: int = 30,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        clean_code = re.sub(r"\D", "", str(code or ""))[-6:]
        if not re.fullmatch(r"\d{6}", clean_code):
            raise ValueError("同花顺股票代码必须是六位数字")

        def fetch() -> dict[str, Any]:
            key = f"hs_{clean_code}"
            minute_script = http_text(
                f"https://d.10jqka.com.cn/v6/time/{key}/last.js",
                timeout=18,
                referer=f"https://stockpage.10jqka.com.cn/{clean_code}/",
            )
            return _normalize_minute_rows(clean_code, key, minute_script)

        payload, cached, age = self.cache.cache_or_fetch(
            "minute_5m",
            f"tonghuashun_stock_minute_5m_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        source = "同花顺当日分时缓存" if cached else "同花顺当日分时"
        if not isinstance(payload, dict) or not same_trading_day(str(payload.get("trade_date") or "")):
            return [], source, cached, age, payload
        rows = payload.get("rows")
        return ([row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []), source, cached, age, payload
