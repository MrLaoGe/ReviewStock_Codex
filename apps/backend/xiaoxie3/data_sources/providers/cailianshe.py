from __future__ import annotations

import hashlib
import re
import time
import urllib.parse
from datetime import datetime
from typing import Any

from ..cache import DataSourceCache
from ..utils import http_json


def _cls_sign(params: dict[str, str]) -> str:
    raw = "".join(f"{key}={params[key]}" for key in sorted(params))
    return hashlib.md5(hashlib.sha1(raw.encode("utf-8")).hexdigest().encode("utf-8")).hexdigest()


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _publish_time(value: Any) -> str:
    try:
        timestamp = int(value)
    except (TypeError, ValueError):
        return ""
    if timestamp <= 0:
        return ""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def _stock_codes(value: Any) -> list[str]:
    codes: list[str] = []
    if not isinstance(value, list):
        return codes
    for item in value:
        if not isinstance(item, dict):
            continue
        raw = _clean_text(item.get("stock_code") or item.get("code") or item.get("StockID") or item.get("symbol"))
        match = re.search(r"(\d{6})", raw)
        if match:
            codes.append(match.group(1))
    return list(dict.fromkeys(codes))


def _subjects(value: Any) -> list[str]:
    names: list[str] = []
    if not isinstance(value, list):
        return names
    for item in value:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("subject_name") or item.get("name"))
        if name:
            names.append(name)
    return list(dict.fromkeys(names))


class CailiansheProvider:
    def __init__(self, cache: DataSourceCache) -> None:
        self.cache = cache

    def telegraph(self, ttl_seconds: int = 60) -> tuple[list[dict[str, Any]], str, bool, int | None, Any]:
        params = {
            "app": "CailianpressWeb",
            "os": "web",
            "sv": "8.7.9",
            "name": "telegraph",
        }
        params["sign"] = _cls_sign(params)
        url = "https://www.cls.cn/api/cache?" + urllib.parse.urlencode(params)

        payload, cached, age = self.cache.cache_or_fetch(
            "news",
            "cls_telegraph_latest.json",
            ttl_seconds,
            lambda: http_json(url, timeout=15, referer="https://www.cls.cn/telegraph"),
        )
        rows = (((payload or {}).get("data") or {}).get("roll_data") or [])
        normalized: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            item_id = _clean_text(row.get("id"))
            content = _clean_text(row.get("brief") or row.get("content"))
            title = _clean_text(row.get("title"))
            if not title:
                title = content[:48] + ("..." if len(content) > 48 else "")
            if not content and not title:
                continue
            normalized.append(
                {
                    "publish_time": _publish_time(row.get("ctime") or row.get("time") or int(time.time())),
                    "title": title,
                    "summary": content or title,
                    "url": f"https://www.cls.cn/detail/{item_id}" if item_id else "https://www.cls.cn/telegraph",
                    "source": "财联社电报",
                    "related_codes": _stock_codes(row.get("stock_list")),
                    "related_sectors": _subjects(row.get("subjects")),
                }
            )
        return normalized, "财联社电报缓存" if cached else "财联社电报", cached, age, payload
