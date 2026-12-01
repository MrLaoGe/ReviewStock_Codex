from __future__ import annotations

import json
from http.client import RemoteDisconnected
import time
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from ..cache import DataSourceCache
from ..utils import code_only, eastmoney_secid, extract_news_rows, http_json, safe_float, now


EASTMONEY_UT = "bd1d9ddb04089700cf9c27f6f7426281"
EASTMONEY_FS_ALL_A = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
EASTMONEY_FS_BOARD_INDUSTRY = "m:90+t:2+f:!50"
EASTMONEY_FS_BOARD_CONCEPT = "m:90+t:3+f:!50"


def _clist_json(url: str, timeout: int = 18) -> Any:
    # A dropped connection is intermittent on the public quote endpoint. Retry
    # once on the same host before falling back; HTTP errors still propagate.
    for attempt in range(2):
        try:
            return http_json(url, timeout=timeout, user_agent="Mozilla/5.0")
        except RemoteDisconnected:
            if attempt:
                raise
            time.sleep(0.2)


def _pick(row: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", "-", "--"):
            return value
    return default


def _related_codes(value: Any) -> list[str]:
    if isinstance(value, list):
        codes: list[str] = []
        for item in value:
            if isinstance(item, dict):
                code = str(_pick(item, "stock_code", "code", "SECURITY_CODE", default="")).strip()
                if code:
                    codes.append(code)
            elif item:
                codes.append(str(item).strip())
        return [code for code in codes if code]
    if isinstance(value, str):
        return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]
    return []


class EastmoneyProvider:
    def __init__(self, cache: DataSourceCache) -> None:
        self.cache = cache

    def ulist(
        self,
        secids: list[str],
        fields: list[str],
        cache_name: str,
        ttl_seconds: int = 15,
        data_id: str = "eastmoney",
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "secids": ",".join(secids),
                    "ut": EASTMONEY_UT,
                    "fltt": "2",
                    "invt": "2",
                    "fields": ",".join(fields),
                }
            )
            return http_json(f"https://push2.eastmoney.com/api/qt/ulist.np/get?{params}")

        payload, cached, age = self.cache.cache_or_fetch(data_id, cache_name, ttl_seconds, fetch)
        rows = (((payload or {}).get("data") or {}).get("diff") or [])
        source = "东方财富公开行情缓存" if cached else "东方财富公开行情"
        return [row for row in rows if isinstance(row, dict)], source, cached, age, payload

    def all_a_quotes(
        self,
        page_size: int = 100,
        page_limit: int = 80,
        ttl_seconds: int = 900,
        data_id: str = "market_breadth",
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        def fetch() -> Any:
            rows: list[dict[str, Any]] = []
            total = 0
            fields = "f12,f13,f14,f2,f3,f4,f5,f6,f8,f9,f15,f16,f17,f18,f20,f21,f23,f62,f100,f124"
            for page in range(1, page_limit + 1):
                params = urllib.parse.urlencode(
                    {
                        "pn": page,
                        "pz": page_size,
                        "po": "1",
                        "np": "1",
                        "ut": EASTMONEY_UT,
                        "fltt": "2",
                        "invt": "2",
                        "fid": "f3",
                        "fs": EASTMONEY_FS_ALL_A,
                        "fields": fields,
                    }
                )
                payload = None
                last_error: Exception | None = None
                for host in ("push2delay.eastmoney.com", "push2.eastmoney.com", "17.push2.eastmoney.com"):
                    try:
                        payload = _clist_json(f"https://{host}/api/qt/clist/get?{params}", timeout=18)
                        break
                    except Exception as exc:
                        last_error = exc
                if payload is None and last_error is not None:
                    raise last_error
                data = (payload or {}).get("data") or {}
                page_rows = data.get("diff") or []
                total = int(data.get("total") or total or 0)
                rows.extend(row for row in page_rows if isinstance(row, dict))
                if not page_rows or (total and len(rows) >= total):
                    break
                time.sleep(0.03)
            return {"updated_at": now().isoformat(), "total": total, "rows": rows}

        payload, cached, age = self.cache.cache_or_fetch(data_id, "eastmoney_all_a_quotes.json", ttl_seconds, fetch)
        source = "东方财富全A缓存" if cached else "东方财富全A公开行情"
        return payload.get("rows") or [], source, cached, age, payload

    def stock_daily_history(
        self,
        code: str,
        start_date: str,
        end_date: str,
        ttl_seconds: int = 86_400,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        """Return forward-adjusted daily bars with turnover for one A-share stock."""
        clean_code = str(code or "").strip().upper()
        compact_start = str(start_date or "").replace("-", "")
        compact_end = str(end_date or "").replace("-", "")

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "secid": eastmoney_secid(clean_code),
                    "klt": "101",
                    "fqt": "1",
                    "beg": compact_start,
                    "end": compact_end,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                }
            )
            return http_json(f"https://push2his.eastmoney.com/api/qt/stock/kline/get?{params}", timeout=20)

        payload, cached, age = self.cache.cache_or_fetch(
            "market_crowding_history",
            f"eastmoney_stock_daily_{clean_code}_{compact_start}_{compact_end}.json",
            ttl_seconds,
            fetch,
        )
        data = (payload or {}).get("data") or {}
        rows: list[dict[str, Any]] = []
        for line in data.get("klines") or []:
            parts = str(line).split(",")
            if len(parts) < 11:
                continue
            rows.append(
                {
                    "code": clean_code,
                    "name": str(data.get("name") or clean_code),
                    "trade_date": parts[0],
                    "open": safe_float(parts[1]),
                    "close": safe_float(parts[2]),
                    "high": safe_float(parts[3]),
                    "low": safe_float(parts[4]),
                    "volume": safe_float(parts[5]),
                    "amount": safe_float(parts[6]),
                    "change_pct": safe_float(parts[8]),
                    "turnover_rate": safe_float(parts[10]),
                }
            )
        source = "东方财富前复权日K缓存" if cached else "东方财富前复权日K"
        return rows, source, cached, age, payload

    def market_pool(
        self,
        pool_type: str,
        trade_date: str,
        ttl_seconds: int = 300,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        """Return Eastmoney limit/strong/broken pools for the exact returned date.

        The public endpoint can echo the latest market date even when an older
        date is requested. Callers must inspect the payload date before treating
        it as historical coverage.
        """
        compact_date = str(trade_date or "").replace("-", "")[:8]
        endpoints = {
            "ztgc": ("getTopicZTPool", "fbt:asc", "10000"),
            "dtgc": ("getTopicDTPool", "fund:asc", "10000"),
            "qsgc": ("getTopicQSPool", "zdp:desc", "5000"),
            "zbgc": ("getTopicZBPool", "fbt:asc", "5000"),
        }
        endpoint_name, sort, page_size = endpoints.get(str(pool_type or ""), ("", "", ""))
        if not endpoint_name or not compact_date:
            return [], "东方财富情绪池", False, None, {"error": "unsupported_pool"}

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "ut": "7eea3edcaed734bea9cbfc24409ed989",
                    "dpt": "wz.ztzt",
                    "Pageindex": "0",
                    "pagesize": page_size,
                    "sort": sort,
                    "date": compact_date,
                }
            )
            return http_json(
                f"https://push2ex.eastmoney.com/{endpoint_name}?{params}",
                timeout=18,
                referer="https://quote.eastmoney.com/ztb/",
            )

        payload, cached, age = self.cache.cache_or_fetch(
            "historical_market_pool",
            f"eastmoney_market_pool_{pool_type}_{compact_date}.json",
            ttl_seconds,
            fetch,
        )
        data = (payload or {}).get("data") if isinstance(payload, dict) else {}
        rows: list[dict[str, Any]] = []
        for item in (data or {}).get("pool") or []:
            if not isinstance(item, dict):
                continue
            code = code_only(_pick(item, "c", "code", "SECURITY_CODE", default=""))
            if not code:
                continue
            rows.append(
                {
                    "code": code,
                    "trade_date": compact_date,
                    "name": str(_pick(item, "n", "name", "SECURITY_NAME_ABBR", default="")),
                    "qdate": str((data or {}).get("qdate") or ""),
                    "pool_type": pool_type,
                }
            )
        source = "东方财富情绪池缓存" if cached else "东方财富情绪池"
        return rows, source, cached, age, payload

    def board_constituents(
        self,
        code: str,
        ttl_seconds: int = 604_800,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        """Return the current constituents for an Eastmoney industry/concept board."""
        clean_code = str(code or "").strip().upper()

        def fetch() -> Any:
            rows: list[dict[str, Any]] = []
            total = 0
            for page in range(1, 80):
                params = urllib.parse.urlencode(
                    {
                        "pn": page,
                        "pz": 100,
                        "po": "1",
                        "np": "1",
                        "ut": EASTMONEY_UT,
                        "fltt": "2",
                        "invt": "2",
                        "fid": "f3",
                        "fs": f"b:{clean_code}+f:!50",
                        "fields": "f12,f13,f14,f2,f3,f5,f6,f8,f9,f20,f21,f23,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87,f100,f124",
                    }
                )
                last_error: Exception | None = None
                page_payload = None
                for host in ("push2delay.eastmoney.com", "push2.eastmoney.com", "17.push2.eastmoney.com", "79.push2.eastmoney.com"):
                    try:
                        page_payload = _clist_json(f"https://{host}/api/qt/clist/get?{params}", timeout=20)
                        break
                    except Exception as exc:
                        last_error = exc
                if page_payload is None and last_error is not None:
                    raise last_error
                data = (page_payload or {}).get("data") or {}
                page_rows = data.get("diff") or []
                total = int(data.get("total") or total or 0)
                rows.extend(row for row in page_rows if isinstance(row, dict))
                if not page_rows or (total and len(rows) >= total):
                    break
                time.sleep(0.03)
            return {"updated_at": now().isoformat(), "total": total, "rows": rows}

        payload, cached, age = self.cache.cache_or_fetch(
            "market_crowding_membership",
            f"eastmoney_board_members_{clean_code}.json",
            ttl_seconds,
            fetch,
        )
        source = "东方财富板块成分缓存" if cached else "东方财富板块成分"
        return [row for row in (payload or {}).get("rows") or [] if isinstance(row, dict)], source, cached, age, payload

    def board_list(
        self,
        category: str,
        ttl_seconds: int = 900,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        fs = EASTMONEY_FS_BOARD_CONCEPT if category == "concept" else EASTMONEY_FS_BOARD_INDUSTRY
        cache_name = f"eastmoney_board_list_{category}.json"
        data_id = f"board_list_{category}"
        hosts = ("push2delay.eastmoney.com", "push2.eastmoney.com", "17.push2.eastmoney.com", "79.push2.eastmoney.com")

        def fetch() -> Any:
            rows: list[dict[str, Any]] = []
            total = 0
            page_size = 100
            fields = "f12,f14,f2,f3,f4,f5,f6,f8,f20,f104,f105,f106,f128,f136,f152"
            for page in range(1, 12):
                params = urllib.parse.urlencode(
                    {
                        "pn": page,
                        "pz": page_size,
                        "po": "1",
                        "np": "1",
                        "ut": EASTMONEY_UT,
                        "fltt": "2",
                        "invt": "2",
                        "fid": "f3",
                        "fs": fs,
                        "fields": fields,
                    }
                )
                payload = None
                last_error: Exception | None = None
                for host in hosts:
                    try:
                        payload = _clist_json(f"https://{host}/api/qt/clist/get?{params}", timeout=18)
                        break
                    except Exception as exc:
                        last_error = exc
                if payload is None:
                    if last_error is not None:
                        raise last_error
                    raise RuntimeError("东方财富板块列表请求失败")
                data = (payload or {}).get("data") or {}
                page_rows = data.get("diff") or []
                total = int(data.get("total") or total or 0)
                rows.extend(row for row in page_rows if isinstance(row, dict))
                if not page_rows or (total and len(rows) >= total):
                    break
                time.sleep(0.05)
            return {"updated_at": now().isoformat(), "total": total, "rows": rows}

        payload, cached, age = self.cache.cache_or_fetch(data_id, cache_name, ttl_seconds, fetch)
        rows = (payload or {}).get("rows")
        if not isinstance(rows, list):
            rows = (((payload or {}).get("data") or {}).get("diff") or [])
        source = "东方财富板块列表缓存" if cached else "东方财富板块列表"
        return [row for row in rows if isinstance(row, dict)], source, cached, age, payload

    def board_daily_quote(
        self,
        code: str,
        trading_date: str,
        ttl_seconds: int = 86_400,
    ) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        """Return one completed board daily bar without depending on the live quote cache."""
        clean_code = str(code or "").strip().upper()
        compact_date = str(trading_date or "").replace("-", "")

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "secid": f"90.{clean_code}",
                    "klt": "101",
                    "fqt": "1",
                    "beg": compact_date,
                    "end": compact_date,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                }
            )
            return http_json(f"https://push2his.eastmoney.com/api/qt/stock/kline/get?{params}", timeout=18)

        payload, cached, age = self.cache.cache_or_fetch(
            "board_daily_history",
            f"eastmoney_board_daily_{clean_code}_{compact_date}.json",
            ttl_seconds,
            fetch,
        )
        data = (payload or {}).get("data") or {}
        klines = data.get("klines") or []
        if not klines:
            return None, "东方财富板块历史日K", cached, age, payload
        parts = str(klines[-1]).split(",")
        if len(parts) < 11 or parts[0].replace("-", "") != compact_date:
            return None, "东方财富板块历史日K", cached, age, payload
        return {
            "code": clean_code,
            "name": str(data.get("name") or clean_code),
            "trading_date": parts[0],
            "open": safe_float(parts[1]),
            "close": safe_float(parts[2]),
            "high": safe_float(parts[3]),
            "low": safe_float(parts[4]),
            "volume": safe_float(parts[5]),
            "amount": safe_float(parts[6]),
            "amplitude_pct": safe_float(parts[7]),
            "change_pct": safe_float(parts[8]),
            "turnover_rate": safe_float(parts[10]),
        }, "东方财富板块历史日K缓存" if cached else "东方财富板块历史日K", cached, age, payload

    def board_daily_history(
        self,
        code: str,
        start_date: str,
        end_date: str,
        ttl_seconds: int = 86_400,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        """Return a board daily close series for relative-strength research."""
        clean_code = str(code or "").strip().upper()
        if not clean_code.startswith("BK"):
            raise ValueError(f"不支持的板块代码：{code}")
        begin = str(start_date or "").replace("-", "")
        finish = str(end_date or "").replace("-", "")

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "secid": f"90.{clean_code}",
                    "klt": "101",
                    "fqt": "1",
                    "beg": begin,
                    "end": finish,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                }
            )
            return http_json(f"https://push2his.eastmoney.com/api/qt/stock/kline/get?{params}", timeout=20)

        payload, cached, age = self.cache.cache_or_fetch(
            "board_daily_history_series",
            f"eastmoney_board_daily_series_{clean_code}_{begin}_{finish}.json",
            ttl_seconds,
            fetch,
        )
        data = (payload or {}).get("data") or {}
        rows: list[dict[str, Any]] = []
        for raw in data.get("klines") or []:
            parts = str(raw or "").split(",")
            if len(parts) < 7:
                continue
            close = safe_float(parts[2])
            if close is None or close <= 0:
                continue
            rows.append({
                "trade_date": parts[0],
                "close": close,
                "open": safe_float(parts[1]),
                "high": safe_float(parts[3]),
                "low": safe_float(parts[4]),
                "volume": safe_float(parts[5]),
                "amount": safe_float(parts[6]),
                "code": clean_code,
                "name": str(data.get("name") or clean_code),
            })
        source = "东方财富板块历史日K序列缓存" if cached else "东方财富板块历史日K序列"
        return rows, source, cached, age, payload

    def quote(self, code: str, data_id: str) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        rows, source, cached, age, payload = self.ulist(
            [eastmoney_secid(code)],
            ["f12", "f14", "f2", "f3", "f5", "f6", "f18", "f124"],
            f"eastmoney_quote_{code}.json",
            ttl_seconds=10,
            data_id=data_id,
        )
        if not rows:
            return None, source, cached, age, payload
        row = rows[0]
        return {
            "code": str(row.get("f12") or code),
            "name": str(row.get("f14") or ""),
            "latest": safe_float(row.get("f2")),
            "previous_close": safe_float(row.get("f18")),
            "change_pct": safe_float(row.get("f3")),
            "volume": safe_float(row.get("f5")),
            "amount": safe_float(row.get("f6")),
            "updated_at": now().isoformat(),
        }, source, cached, age, payload

    def index_quote(self, code: str, data_id: str) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        rows, source, cached, age, payload = self.ulist(
            [eastmoney_secid(code)],
            ["f12", "f14", "f2", "f3", "f5", "f6", "f124"],
            f"eastmoney_index_{code}.json",
            ttl_seconds=20,
            data_id=data_id,
        )
        if not rows:
            return None, source, cached, age, payload
        row = rows[0]
        return {
            "code": code,
            "name": str(row.get("f14") or ""),
            "latest": safe_float(row.get("f2")),
            "change_pct": safe_float(row.get("f3")),
            "volume": safe_float(row.get("f5")),
            "amount": safe_float(row.get("f6")),
            "updated_at": now().isoformat(),
        }, source, cached, age, payload

    def global_index_quote(self, code: str, data_id: str) -> tuple[dict[str, Any] | None, str, bool, int | None, Any]:
        clean = str(code or "").strip().upper().lstrip("^")
        fields = "f12,f14,f2,f3,f5,f6,f124"

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "secids": f"100.{clean}",
                    "ut": EASTMONEY_UT,
                    "fltt": "2",
                    "invt": "2",
                    "fields": fields,
                }
            )
            urls = [
                f"https://push2.eastmoney.com/api/qt/ulist.np/get?{params}",
                f"https://push2delay.eastmoney.com/api/qt/ulist.np/get?{params}",
            ]
            last_error: Exception | None = None
            for _attempt in range(2):
                for url in urls:
                    try:
                        return http_json(url, timeout=18)
                    except Exception as exc:
                        last_error = exc
                        time.sleep(0.12)
            if last_error:
                raise last_error
            return {}

        payload, cached, age = self.cache.cache_or_fetch(data_id, f"eastmoney_global_index_{clean}.json", 20, fetch)
        rows = (((payload or {}).get("data") or {}).get("diff") or [])
        source = "东方财富全球指数缓存" if cached else "东方财富全球指数"
        if not rows:
            return None, source, cached, age, payload
        row = rows[0]
        if str(row.get("f12") or "").upper() != clean:
            return None, source, cached, age, payload
        return {
            "code": clean,
            "name": str(row.get("f14") or clean),
            "latest": safe_float(row.get("f2")),
            "change_pct": safe_float(row.get("f3")),
            "volume": safe_float(row.get("f5")),
            "amount": safe_float(row.get("f6")),
            "updated_at": now().isoformat(),
        }, source, cached, age, payload

    def trends_5m(self, code: str) -> tuple[list[dict[str, Any]], bool, int | None, Any]:
        def fetch() -> Any:
            params = (
                f"secid={eastmoney_secid(code)}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11"
                "&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&iscca=0&ndays=1"
                "&ut=fa5fd1943c7b386f172d6893dbfba10b"
            )
            return http_json(f"https://push2.eastmoney.com/api/qt/stock/trends2/get?{params}", timeout=18)

        payload, cached, age = self.cache.cache_or_fetch("minute_5m", f"eastmoney_trends2_{code}.json", 20, fetch)
        payload_data = payload.get("data") or {}
        security_name = str(payload_data.get("name") or "").strip()
        trends = payload_data.get("trends") or []
        minute_rows: list[dict[str, Any]] = []
        for line in trends:
            parts = str(line).split(",")
            if len(parts) < 7:
                continue
            minute_rows.append(
                {
                    "time": parts[0],
                    "name": security_name,
                    "open": safe_float(parts[1], 0) or 0,
                    "close": safe_float(parts[2], 0) or 0,
                    "high": safe_float(parts[3], 0) or 0,
                    "low": safe_float(parts[4], 0) or 0,
                    "volume": safe_float(parts[5], 0) or 0,
                    "amount": safe_float(parts[6], 0) or 0,
                }
            )
        buckets: dict[str, list[dict[str, Any]]] = {}
        for row in minute_rows:
            text = str(row["time"])
            try:
                hh = int(text[11:13])
                mm = int(text[14:16])
            except ValueError:
                continue
            key = f"{text[:10]} {hh:02d}:{(mm // 5) * 5:02d}:00"
            buckets.setdefault(key, []).append(row)
        bars: list[dict[str, Any]] = []
        for key in sorted(buckets):
            part = buckets[key]
            bars.append(
                {
                    "time": key,
                    "name": security_name,
                    "open": part[0]["open"],
                    "high": max(item["high"] for item in part),
                    "low": min(item["low"] for item in part),
                    "close": part[-1]["close"],
                    "volume": sum(item["volume"] for item in part),
                    "amount": sum(item["amount"] for item in part),
                }
            )
        return bars, cached, age, payload

    def capital_flow(self, limit: int = 50, ttl_seconds: int = 60) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        safe_limit = max(1, min(int(limit or 50), 6000))

        def fetch() -> Any:
            fields = "f12,f14,f2,f3,f6,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87,f124"
            rows: list[dict[str, Any]] = []
            total = 0
            page_size = min(100, safe_limit)
            max_pages = (safe_limit + page_size - 1) // page_size
            for page in range(1, max_pages + 1):
                params = urllib.parse.urlencode(
                    {
                        "pn": page,
                        "pz": min(page_size, safe_limit - len(rows)),
                        "po": "1",
                        "np": "1",
                        "ut": EASTMONEY_UT,
                        "fltt": "2",
                        "invt": "2",
                        "fid": "f62",
                        "fs": EASTMONEY_FS_ALL_A,
                        "fields": fields,
                    }
                )
                page_payload = None
                last_error: Exception | None = None
                for host in ("push2delay.eastmoney.com", "push2.eastmoney.com", "17.push2.eastmoney.com", "79.push2.eastmoney.com"):
                    try:
                        page_payload = _clist_json(f"https://{host}/api/qt/clist/get?{params}", timeout=18)
                        break
                    except Exception as exc:
                        last_error = exc
                if page_payload is None:
                    if last_error is not None:
                        raise last_error
                    break
                data = (page_payload or {}).get("data") or {}
                page_rows = [row for row in (data.get("diff") or []) if isinstance(row, dict)]
                total = int(data.get("total") or total or 0)
                rows.extend(page_rows)
                if not page_rows or len(rows) >= safe_limit or (total and len(rows) >= total):
                    break
                time.sleep(0.03)
            return {"updated_at": now().isoformat(), "data": {"total": total, "diff": rows}}

        all_rows = safe_limit > 50
        data_id = "capital_flow_all" if all_rows else "capital_flow"
        cache_name = "eastmoney_capital_flow_rank_all.json" if all_rows else "eastmoney_capital_flow_rank.json"
        payload, cached, age = self.cache.cache_or_fetch(data_id, cache_name, ttl_seconds, fetch)
        rows = (((payload or {}).get("data") or {}).get("diff") or [])
        normalized = []
        for rank, row in enumerate((row for row in rows if isinstance(row, dict) and row.get("f12")), start=1):
            source_timestamp = safe_float(row.get("f124"))
            source_updated_at = datetime.fromtimestamp(source_timestamp).isoformat() if source_timestamp else ""
            normalized.append(
                {
                    "rank": rank,
                    "code": str(row.get("f12") or ""),
                    "name": str(row.get("f14") or ""),
                    "target": str(row.get("f14") or row.get("f12") or ""),
                    "latest": safe_float(row.get("f2")),
                    "change_pct": safe_float(row.get("f3")),
                    "main_net_inflow": safe_float(row.get("f62")),
                    "main_net_inflow_pct": safe_float(row.get("f184")),
                    "super_large_net_inflow": safe_float(row.get("f66")),
                    "super_large_net_inflow_pct": safe_float(row.get("f69")),
                    "large_net_inflow": safe_float(row.get("f72")),
                    "large_net_inflow_pct": safe_float(row.get("f75")),
                    "medium_net_inflow": safe_float(row.get("f78")),
                    "medium_net_inflow_pct": safe_float(row.get("f81")),
                    "small_net_inflow": safe_float(row.get("f84")),
                    "small_net_inflow_pct": safe_float(row.get("f87")),
                    "amount": safe_float(row.get("f6")),
                    "source_updated_at": source_updated_at,
                    "updated_at": source_updated_at,
                }
            )
        return normalized, "东方财富资金流缓存" if cached else "东方财富资金流", cached, age, payload

    def sector_capital_flow(self, category: str, ttl_seconds: int = 30) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        if category not in {"industry", "concept"}:
            raise ValueError(f"不支持的板块资金类别：{category}")
        category_code = "2" if category == "industry" else "3"
        category_label = "行业" if category == "industry" else "概念"
        cache_name = f"eastmoney_sector_capital_flow_{category}.json"
        data_id = f"sector_capital_flow_{category}"

        def fetch() -> Any:
            rows: list[dict[str, Any]] = []
            total = 0
            for page in range(1, 21):
                params = urllib.parse.urlencode({
                    "pn": str(page),
                    "pz": "100",
                    "po": "1",
                    "np": "1",
                    "ut": "b2884a393a59ad64002292a3e90d46a5",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f62",
                    "fs": f"m:90 t:{category_code} f:!50",
                    "stat": "1",
                    "fields": "f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87,f204,f205,f124",
                    "_": int(time.time() * 1000),
                })
                hosts = ["push2.eastmoney.com", "push2delay.eastmoney.com", "17.push2.eastmoney.com" if category == "industry" else "79.push2.eastmoney.com"]
                last_error: Exception | None = None
                page_rows: list[dict[str, Any]] = []
                for host in hosts:
                    try:
                        payload = _clist_json(f"https://{host}/api/qt/clist/get?{params}", timeout=18)
                        data = (payload or {}).get("data") or {}
                        page_rows = [row for row in (data.get("diff") or []) if isinstance(row, dict)]
                        if page_rows:
                            total = int(data.get("total") or len(page_rows))
                            break
                    except Exception as exc:
                        last_error = exc
                if not page_rows:
                    raise last_error or RuntimeError(f"东方财富{category_label}板块资金流分页不完整")
                previous_count = len(rows)
                known = {str(row.get("f12")) for row in rows}
                rows.extend(row for row in page_rows if str(row.get("f12")) not in known)
                if len(rows) >= total:
                    return {"updated_at": now().isoformat(), "total": total, "rows": rows}
                if len(rows) == previous_count:
                    raise RuntimeError("东方财富板块资金流重复分页，未保存残缺结果")
                time.sleep(0.05)
            raise RuntimeError("东方财富板块资金流超过分页上限，未保存残缺结果")

        payload, cached, age = self.cache.cache_or_fetch(data_id, cache_name, ttl_seconds, fetch)
        refresh_error = self.cache.refresh_errors.get((data_id, cache_name))
        if refresh_error:
            payload = {**payload, "refresh_error": refresh_error}
        rows = payload.get("rows") or []
        normalized: list[dict[str, Any]] = []
        for row in rows:
            code = str(row.get("f12") or "").strip()
            name = str(row.get("f14") or "").strip()
            if not code or not name:
                continue
            source_timestamp = safe_float(row.get("f124"))
            source_updated_at = datetime.fromtimestamp(source_timestamp).isoformat() if source_timestamp else ""
            normalized.append(
                {
                    "category": category,
                    "code": code,
                    "name": name,
                    "change_pct": safe_float(row.get("f3")),
                    "main_net_inflow": safe_float(row.get("f62")),
                    "main_net_inflow_pct": safe_float(row.get("f184")),
                    "super_large_net_inflow": safe_float(row.get("f66")),
                    "super_large_net_inflow_pct": safe_float(row.get("f69")),
                    "large_net_inflow": safe_float(row.get("f72")),
                    "large_net_inflow_pct": safe_float(row.get("f75")),
                    "medium_net_inflow": safe_float(row.get("f78")),
                    "medium_net_inflow_pct": safe_float(row.get("f81")),
                    "small_net_inflow": safe_float(row.get("f84")),
                    "small_net_inflow_pct": safe_float(row.get("f87")),
                    "leading_stock": str(row.get("f204") or ""),
                    "leading_stock_code": str(row.get("f205") or ""),
                    "source_updated_at": source_updated_at,
                }
            )
        source = f"东方财富{category_label}板块资金流{'缓存' if cached else ''}"
        return normalized, source, cached, age, payload

    def sector_capital_flow_history(
        self,
        board_code: str,
        ttl_seconds: int = 86_400,
    ) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        clean_code = str(board_code or "").strip().upper()
        if not clean_code.startswith("BK"):
            raise ValueError(f"不支持的板块代码：{board_code}")
        cache_name = f"eastmoney_sector_capital_flow_history_{clean_code}.json"

        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "lmt": "0",
                    "klt": "101",
                    "fields1": "f1,f2,f3,f7",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
                    "secid": f"90.{clean_code}",
                }
            )
            request = urllib.request.Request(
                f"https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?{params}",
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                    "Referer": f"https://data.eastmoney.com/bkzj/{clean_code}.html",
                    "Accept": "application/json,text/plain,*/*",
                },
            )
            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    raw = urllib.request.urlopen(request, timeout=20).read().decode("utf-8", errors="ignore")
                    return json.loads(raw)
                except OSError as exc:
                    last_error = exc
                    if attempt + 1 < 3:
                        time.sleep(0.6 * (attempt + 1))
            if last_error:
                raise last_error
            raise RuntimeError("东方财富板块历史资金流未返回数据")

        payload, cached, age = self.cache.cache_or_fetch(
            "sector_capital_flow_history",
            cache_name,
            ttl_seconds,
            fetch,
        )
        data = (payload or {}).get("data") or {}
        rows: list[dict[str, Any]] = []
        for raw in data.get("klines") or []:
            parts = str(raw or "").split(",")
            if len(parts) < 11:
                continue
            rows.append(
                {
                    "code": clean_code,
                    "name": str(data.get("name") or clean_code),
                    "trade_date": parts[0],
                    "main_net_inflow": safe_float(parts[1]),
                    "small_net_inflow": safe_float(parts[2]),
                    "medium_net_inflow": safe_float(parts[3]),
                    "large_net_inflow": safe_float(parts[4]),
                    "super_large_net_inflow": safe_float(parts[5]),
                    "main_net_inflow_pct": safe_float(parts[6]),
                    "small_net_inflow_pct": safe_float(parts[7]),
                    "medium_net_inflow_pct": safe_float(parts[8]),
                    "large_net_inflow_pct": safe_float(parts[9]),
                    "super_large_net_inflow_pct": safe_float(parts[10]),
                }
            )
        source = "东方财富板块历史资金流缓存" if cached else "东方财富板块历史资金流"
        return rows, source, cached, age, payload

    def dragon_tiger(self) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "reportName": "RPT_DAILYBILLBOARD_DETAILS",
                    "columns": "ALL",
                    "pageNumber": "1",
                    "pageSize": "100",
                    "sortColumns": "TRADE_DATE,SECURITY_CODE",
                    "sortTypes": "-1,1",
                    "source": "WEB",
                    "client": "WEB",
                }
            )
            return http_json(f"https://datacenter-web.eastmoney.com/api/data/v1/get?{params}", timeout=18)

        payload, cached, age = self.cache.cache_or_fetch("dragon_tiger", "eastmoney_dragon_tiger_latest.json", 1800, fetch)
        rows = (((payload or {}).get("result") or {}).get("data") or [])
        normalized = []
        for row in rows[:100]:
            if not isinstance(row, dict):
                continue
            normalized.append(
                {
                    "trade_date": str(_pick(row, "TRADE_DATE", "trade_date", default="")),
                    "code": str(_pick(row, "SECURITY_CODE", "code", default="")),
                    "name": str(_pick(row, "SECURITY_NAME_ABBR", "SECURITY_NAME", "name", default="")),
                    "reason": str(_pick(row, "EXPLANATION", "EXPLAIN", "reason", default="")),
                    "buy_amount": safe_float(_pick(row, "BUY_AMT", "BILLBOARD_BUY_AMT", default=None)),
                    "sell_amount": safe_float(_pick(row, "SELL_AMT", "BILLBOARD_SELL_AMT", default=None)),
                    "net_amount": safe_float(_pick(row, "NET_BUY_AMT", "BILLBOARD_NET_AMT", "NET_AMT", default=None)),
                    "source": "东方财富龙虎榜",
                }
            )
        return normalized, "东方财富龙虎榜缓存" if cached else "东方财富龙虎榜", cached, age, payload

    def announcements(self) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        def fetch() -> Any:
            params = urllib.parse.urlencode(
                {
                    "page_size": 100,
                    "page_index": 1,
                    "ann_type": "SHA,CYB,SZA,BJA,INV",
                    "client_source": "web",
                    "f_node": 0,
                }
            )
            return http_json(f"https://np-anotice-stock.eastmoney.com/api/security/ann?{params}", timeout=18)

        payload, cached, age = self.cache.cache_or_fetch("announcements", "eastmoney_announcements_latest.json", 1800, fetch)
        rows = (((payload or {}).get("data") or {}).get("list") or [])
        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            codes = _related_codes(_pick(row, "codes", "security_codes", "SECURITY_CODE", "code", default=[]))
            if not codes:
                continue
            names = _related_codes(_pick(row, "names", "security_names", "SECURITY_NAME", "name", default=[]))
            art_code = str(_pick(row, "art_code", "notice_id", "id", default="")).strip()
            url = str(_pick(row, "url", "attach_url", "notice_url", default="")).strip()
            if art_code and codes:
                url = f"https://data.eastmoney.com/notices/detail/{codes[0]}/{art_code}.html"
            normalized.append(
                {
                    "publish_time": str(_pick(row, "display_time", "notice_date", "eiTime", "publish_time", default="")),
                    "code": codes[0] if codes else "",
                    "name": names[0] if names else "",
                    "title": str(_pick(row, "title", "notice_title", "ANN_TITLE", default="")),
                    "url": url,
                    "source": "东方财富公告",
                    "related_codes": codes,
                }
            )
        return normalized, "东方财富公告缓存" if cached else "东方财富公告", cached, age, payload

    def news(self) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        urls = [
            ("eastmoney_fast_news_pc.json", "https://eminfo.eastmoney.com/pc_news/FastNews/GetInfoList?code=100&pageNumber=1&pagesize=20"),
            ("eastmoney_fast_news_api.json", "https://newsapi.eastmoney.com/kuaixun/v2/api/yw?limit=20&page=1"),
            ("sina_zhibo_feed.json", "https://zhibo.sina.com.cn/api/zhibo/feed?callback=&page=1&page_size=20&zhibo_id=152"),
        ]
        last_payload: Any = None
        for cache_name, url in urls:
            try:
                payload, cached, age = self.cache.cache_or_fetch("news", cache_name, 300, lambda url=url: http_json(url, timeout=12))
                rows = extract_news_rows(payload)
                last_payload = payload
                if rows:
                    normalized = []
                    for row in rows:
                        title = str(_pick(row, "title", "Title", "content", "summary", default="")).strip()
                        url_value = str(_pick(row, "url", "Url", "link", "share_url", "newsUrl", default="")).strip()
                        normalized.append(
                            {
                                "publish_time": str(_pick(row, "showtime", "time", "date", "publish_time", "createTime", default="")),
                                "title": title,
                                "summary": str(_pick(row, "summary", "digest", "content", default=title)),
                                "url": url_value,
                                "source": str(_pick(row, "source", "media", "source_name", default=url.split("/")[2])),
                                "related_codes": _related_codes(_pick(row, "codes", "related_codes", "stock_list", default=[])),
                            }
                        )
                    source = ("新闻快讯缓存" if cached else "新闻快讯") + f"：{url.split('/')[2]}"
                    return normalized, source, cached, age, payload
            except Exception:
                continue
        return [], "东方财富快讯", False, None, last_payload
