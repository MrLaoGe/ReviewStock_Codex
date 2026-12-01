from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from ...paths import TOKEN_FILE
from ..models import DataSourceError, MissingCredentialError
from ..utils import code_only, safe_float


class TushareApiError(DataSourceError):
    pass


class TusharePermissionError(TushareApiError):
    pass


class TushareRateLimitError(TushareApiError):
    pass


def _date_text(value: Any) -> str:
    text = str(value or "").strip().replace("-", "")
    if len(text) != 8 or not text.isdigit():
        return ""
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def _scaled(value: Any, multiplier: float) -> float | None:
    number = safe_float(value)
    return None if number is None else number * multiplier


class TushareProvider:
    base_url = "https://api.tushare.pro"
    source = "tushare"
    _rate_lock = threading.Lock()
    _last_request_at = 0.0

    def __init__(self, max_calls_per_minute: int = 150) -> None:
        self.max_calls_per_minute = max(1, min(int(max_calls_per_minute), 200))
        self.base_url = os.getenv("TUSHARE_HTTP_URL", self.base_url).strip() or self.base_url

    def read_token(self) -> str:
        environment_token = os.getenv("TUSHARE_TOKEN", "").strip()
        if environment_token:
            return environment_token
        if not TOKEN_FILE.exists():
            return ""
        try:
            config = json.loads(TOKEN_FILE.read_text(encoding="utf-8-sig"))
        except Exception:
            return ""
        configured = config.get("tushare")
        values = [configured] if isinstance(configured, str) else configured
        for item in values or []:
            token = str(item or "").strip()
            if token:
                return token.split("=", 1)[1].strip() if "=" in token else token
        return ""

    def _wait_for_slot(self) -> None:
        interval = 60.0 / self.max_calls_per_minute
        with self._rate_lock:
            delay = interval - (time.monotonic() - self._last_request_at)
            if delay > 0:
                time.sleep(delay)
            type(self)._last_request_at = time.monotonic()

    @staticmethod
    def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
        data = payload.get("data")
        if not isinstance(data, dict):
            return []
        fields = data.get("fields")
        items = data.get("items")
        if not isinstance(fields, list) or not isinstance(items, list):
            return []
        return [dict(zip(fields, item)) for item in items if isinstance(item, list)]

    def api(
        self,
        api_name: str,
        params: dict[str, Any] | None = None,
        fields: list[str] | tuple[str, ...] = (),
        *,
        timeout: int = 45,
        attempts: int = 4,
    ) -> tuple[list[dict[str, Any]], str, str, dict[str, Any]]:
        token = self.read_token()
        if not token:
            raise MissingCredentialError("缺少 Tushare token")
        request_body = json.dumps(
            {
                "api_name": str(api_name),
                "token": token,
                "params": params or {},
                "fields": ",".join(fields),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(max(1, attempts)):
            self._wait_for_slot()
            request = urllib.request.Request(
                self.base_url,
                data=request_body,
                headers={
                    "User-Agent": "XiaoXie3/1.0",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                method="POST",
            )
            try:
                raw = urllib.request.urlopen(request, timeout=timeout).read().decode("utf-8")
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise TushareApiError(f"Tushare {api_name} 返回结构异常")
                code = int(payload.get("code") or 0)
                message = str(payload.get("msg") or "").strip()
                if code == 0:
                    return self._rows(payload), self.source, f"tushare:{api_name}", payload
                if code in {40101, 40203} or "没有接口" in message or "权限" in message:
                    raise TusharePermissionError(f"Tushare {api_name} 权限不足：{message}")
                if code in {429, -2002} or "频率" in message or "每分钟" in message:
                    raise TushareRateLimitError(f"Tushare {api_name} 触发限流")
                raise TushareApiError(f"Tushare {api_name} 错误 {code}：{message}")
            except TusharePermissionError:
                raise
            except (TushareRateLimitError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt + 1 >= max(1, attempts):
                    break
                time.sleep(min(8.0, 0.75 * (2**attempt)))
        error_name = type(last_error).__name__ if last_error else "UnknownError"
        raise TushareApiError(f"Tushare {api_name} 请求失败：{error_name}")

    def trade_calendar(self, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        rows, source, endpoint, payload = self.api(
            "trade_cal",
            {"exchange": "SSE", "start_date": start_date.replace("-", ""), "end_date": end_date.replace("-", "")},
            ("exchange", "cal_date", "is_open", "pretrade_date"),
        )
        return [
            {
                "exchange": row.get("exchange"),
                "trade_date": _date_text(row.get("cal_date")),
                "is_open": int(row.get("is_open") or 0) == 1,
                "pretrade_date": _date_text(row.get("pretrade_date")),
            }
            for row in rows
        ], source, endpoint, payload

    def stock_basic(self, list_status: str = "L") -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = (
            "ts_code", "symbol", "name", "area", "industry", "market", "exchange",
            "list_status", "list_date", "delist_date", "is_hs", "act_name", "act_ent_type",
        )
        rows, source, endpoint, payload = self.api("stock_basic", {"list_status": list_status}, fields)
        normalized = []
        for row in rows:
            code = code_only(row.get("ts_code") or row.get("symbol"))
            name = str(row.get("name") or "").strip()
            if code:
                normalized.append(
                    {
                        "code": code,
                        "ts_code": str(row.get("ts_code") or ""),
                        "name": name,
                        "exchange": str(row.get("exchange") or ""),
                        "market": str(row.get("market") or ""),
                        "industry": str(row.get("industry") or ""),
                        "listing_date": _date_text(row.get("list_date")),
                        "delisting_date": _date_text(row.get("delist_date")),
                        "list_status": str(row.get("list_status") or list_status),
                        "is_active": str(row.get("list_status") or list_status) == "L",
                        "is_st": "ST" in name.upper(),
                        "source": source,
                    }
                )
        return normalized, source, endpoint, payload

    def daily(self, trade_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = ("ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "pct_chg", "vol", "amount")
        rows, source, endpoint, payload = self.api("daily", {"trade_date": trade_date.replace("-", "")}, fields)
        return self._normalize_daily_rows(rows, source), source, endpoint, payload

    def limit_list(self, trade_date: str, limit: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        """Return official daily limit-up/down members when the token has access."""
        rows, source, endpoint, payload = self.api(
            "limit_list_d",
            {"trade_date": trade_date.replace("-", ""), "limit_type": limit},
            ("ts_code", "trade_date", "name", "limit", "first_time", "last_time", "open_times", "up_stat", "limit_times"),
        )
        normalized = []
        for row in rows:
            code = code_only(row.get("ts_code"))
            if code:
                normalized.append({"code": code, "trade_date": _date_text(row.get("trade_date")), "name": str(row.get("name") or "")})
        return normalized, source, endpoint, payload

    def index_daily(self, ts_code: str, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        rows, source, endpoint, payload = self.api(
            "index_daily",
            {"ts_code": ts_code, "start_date": start_date.replace("-", ""), "end_date": end_date.replace("-", "")},
            ("ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "vol", "amount"),
        )
        normalized = []
        for row in rows:
            trade_date = _date_text(row.get("trade_date"))
            close = safe_float(row.get("close"))
            if trade_date and close is not None and close > 0:
                normalized.append({
                    "trade_date": trade_date,
                    "open": safe_float(row.get("open")),
                    "high": safe_float(row.get("high")),
                    "low": safe_float(row.get("low")),
                    "close": close,
                    "pre_close": safe_float(row.get("pre_close")),
                    "volume": _scaled(row.get("vol"), 100.0),
                    "amount": _scaled(row.get("amount"), 1_000.0),
                    "source": source,
                })
        return normalized, source, endpoint, payload

    def stock_daily(self, ts_code: str, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = ("ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "pct_chg", "vol", "amount")
        rows, source, endpoint, payload = self.api(
            "daily",
            {
                "ts_code": ts_code,
                "start_date": start_date.replace("-", ""),
                "end_date": end_date.replace("-", ""),
            },
            fields,
        )
        return self._normalize_daily_rows(rows, source), source, endpoint, payload

    def _normalize_daily_rows(self, rows: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
        normalized = []
        for row in rows:
            code = code_only(row.get("ts_code"))
            if code:
                normalized.append(
                    {
                        "code": code,
                        "trade_date": _date_text(row.get("trade_date")),
                        "open": safe_float(row.get("open")),
                        "high": safe_float(row.get("high")),
                        "low": safe_float(row.get("low")),
                        "close": safe_float(row.get("close")),
                        "pre_close": safe_float(row.get("pre_close")),
                        "change_pct": safe_float(row.get("pct_chg")),
                        "volume": _scaled(row.get("vol"), 100.0),
                        "amount": _scaled(row.get("amount"), 1_000.0),
                        "source": source,
                    }
                )
        return normalized

    def daily_basic(self, trade_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = (
            "ts_code", "trade_date", "turnover_rate", "turnover_rate_f", "volume_ratio",
            "pe", "pe_ttm", "pb", "total_share", "float_share", "free_share", "total_mv", "circ_mv",
        )
        rows, source, endpoint, payload = self.api("daily_basic", {"trade_date": trade_date.replace("-", "")}, fields)
        return self._normalize_daily_basic_rows(rows, source), source, endpoint, payload

    def stock_daily_basic(self, ts_code: str, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = (
            "ts_code", "trade_date", "turnover_rate", "turnover_rate_f", "volume_ratio",
            "pe", "pe_ttm", "pb", "total_share", "float_share", "free_share", "total_mv", "circ_mv",
        )
        rows, source, endpoint, payload = self.api(
            "daily_basic",
            {
                "ts_code": ts_code,
                "start_date": start_date.replace("-", ""),
                "end_date": end_date.replace("-", ""),
            },
            fields,
        )
        return self._normalize_daily_basic_rows(rows, source), source, endpoint, payload

    def _normalize_daily_basic_rows(self, rows: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
        normalized = []
        for row in rows:
            code = code_only(row.get("ts_code"))
            if code:
                normalized.append(
                    {
                        "code": code,
                        "trade_date": _date_text(row.get("trade_date")),
                        "turnover_rate": safe_float(row.get("turnover_rate")),
                        "turnover_rate_f": safe_float(row.get("turnover_rate_f")),
                        "volume_ratio": safe_float(row.get("volume_ratio")),
                        "pe": safe_float(row.get("pe")),
                        "pe_ttm": safe_float(row.get("pe_ttm")),
                        "pb": safe_float(row.get("pb")),
                        "total_share": _scaled(row.get("total_share"), 10_000.0),
                        "float_share": _scaled(row.get("float_share"), 10_000.0),
                        "free_share": _scaled(row.get("free_share"), 10_000.0),
                        "total_market_cap": _scaled(row.get("total_mv"), 10_000.0),
                        "float_market_cap": _scaled(row.get("circ_mv"), 10_000.0),
                        "source": source,
                    }
                )
        return normalized

    def adj_factors(self, trade_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        rows, source, endpoint, payload = self.api(
            "adj_factor", {"trade_date": trade_date.replace("-", "")}, ("ts_code", "trade_date", "adj_factor")
        )
        return self._normalize_adj_factor_rows(rows, source), source, endpoint, payload

    def stock_adj_factors(self, ts_code: str, start_date: str, end_date: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        rows, source, endpoint, payload = self.api(
            "adj_factor",
            {
                "ts_code": ts_code,
                "start_date": start_date.replace("-", ""),
                "end_date": end_date.replace("-", ""),
            },
            ("ts_code", "trade_date", "adj_factor"),
        )
        return self._normalize_adj_factor_rows(rows, source), source, endpoint, payload

    def _normalize_adj_factor_rows(self, rows: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
        return [
            {
                "code": code_only(row.get("ts_code")),
                "trade_date": _date_text(row.get("trade_date")),
                "adj_factor": safe_float(row.get("adj_factor")),
                "source": source,
            }
            for row in rows
            if code_only(row.get("ts_code"))
        ]

    def sw1_classifications(self) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = ("index_code", "industry_name", "level", "industry_code", "src")
        return self.api("index_classify", {"level": "L1", "src": "SW2021"}, fields)

    def sw1_members(self, l1_code: str, is_new: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        fields = ("l1_code", "l1_name", "ts_code", "name", "in_date", "out_date", "is_new")
        rows, source, endpoint, payload = self.api(
            "index_member_all", {"l1_code": l1_code, "is_new": is_new}, fields
        )
        normalized = []
        for row in rows:
            code = code_only(row.get("ts_code"))
            if code:
                normalized.append(
                    {
                        "l1_code": str(row.get("l1_code") or l1_code),
                        "l1_name": str(row.get("l1_name") or ""),
                        "code": code,
                        "name": str(row.get("name") or ""),
                        "in_date": _date_text(row.get("in_date")),
                        "out_date": _date_text(row.get("out_date")),
                        "is_new": str(row.get("is_new") or is_new),
                        "source": source,
                    }
                )
        return normalized, source, endpoint, payload

    @staticmethod
    def collected_at() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")
