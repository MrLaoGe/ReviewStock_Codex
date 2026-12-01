from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
from typing import Any

from ...paths import TOKEN_FILE
from ..models import MissingCredentialError
from ..utils import code_only, code_with_exchange, http_json, normalize_rows, safe_error, safe_float, now


def _change_pct(payload: dict[str, Any]) -> float | None:
    direct = safe_float(payload.get("pc"))
    if direct is not None:
        return direct
    latest = safe_float(payload.get("p"))
    previous_close = safe_float(payload.get("yc"))
    if latest is None or previous_close is None or previous_close <= 0:
        return None
    return round((latest / previous_close - 1) * 100, 4)


class ZhituProvider:
    base_url = "https://api.zhituapi.com"

    def __init__(self) -> None:
        self.disabled_until: dict[str, float] = {}

    def read_tokens(self) -> list[tuple[str, str]]:
        if not TOKEN_FILE.exists():
            return []
        try:
            cfg = json.loads(TOKEN_FILE.read_text(encoding="utf-8-sig"))
        except Exception:
            return []
        tokens: list[tuple[str, str]] = []
        raw_value = cfg.get("zhituapi", [])
        values = [raw_value] if isinstance(raw_value, str) else raw_value
        for item in values or []:
            token = str(item).strip()
            if token:
                tokens.append(("zhituapi", token.split("=", 1)[1].strip() if "=" in token else token))
        return tokens

    def json(self, path: str, timeout: int = 8) -> tuple[Any, str, str]:
        errors: list[str] = []
        tokens = self.read_tokens()
        if not tokens:
            raise MissingCredentialError("缺少 zhituapi token")
        for source, token in tokens:
            disabled_key = f"{source}:{token[:8]}"
            if self.disabled_until.get(disabled_key, 0) > time.time():
                continue
            sep = "&" if "?" in path else "?"
            endpoint = f"{self.base_url}/{path}"
            url = f"{endpoint}{sep}token={urllib.parse.quote(token)}"
            try:
                return http_json(url, timeout=timeout), source, endpoint
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    self.disabled_until[disabled_key] = time.time() + 60
                elif exc.code in {401, 403}:
                    self.disabled_until[disabled_key] = time.time() + 3600
                errors.append(f"{source}: {safe_error(exc)}")
            except Exception as exc:
                errors.append(f"{source}: {safe_error(exc)}")
        raise RuntimeError("；".join(errors) if errors else "所有知兔 token 暂不可用")

    def realtime_quote(self, code: str) -> tuple[dict[str, Any] | None, str, str, Any]:
        clean = code_only(code) or "000001"
        payload, source, endpoint = self.json(f"hs/real/ssjy/{clean}")
        if not isinstance(payload, dict) or payload.get("p") in (None, "", 0):
            return None, source, endpoint, payload
        return {
            "code": clean,
            "name": str(payload.get("n") or payload.get("name") or ""),
            "latest": safe_float(payload.get("p")),
            "previous_close": safe_float(payload.get("yc")),
            "open": safe_float(payload.get("o")),
            "high": safe_float(payload.get("h")),
            "low": safe_float(payload.get("l")),
            "change_pct": _change_pct(payload),
            "volume": safe_float(payload.get("v")),
            "amount": safe_float(payload.get("cje")),
            "updated_at": str(payload.get("t") or now().isoformat()),
        }, source, endpoint, payload

    def index_quote(self, code: str) -> tuple[dict[str, Any] | None, str, str, Any]:
        clean = code_with_exchange(code)
        payload, source, endpoint = self.json(f"hz/real/ssjy/{clean}")
        if not isinstance(payload, dict) or payload.get("p") in (None, "", 0):
            return None, source, endpoint, payload
        return {
            "code": clean,
            "name": str(payload.get("n") or payload.get("name") or ""),
            "latest": safe_float(payload.get("p")),
            "change_pct": _change_pct(payload),
            "volume": safe_float(payload.get("v")),
            "amount": safe_float(payload.get("cje")),
            "updated_at": str(payload.get("t") or now().isoformat()),
        }, source, endpoint, payload

    def minute_5m(self, code: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        clean = code_only(code) or "000001"
        payload, source, endpoint = self.json(f"hs/real/five/{clean}")
        return normalize_rows(payload), source, endpoint, payload

    def market_pool(self, pool: str, date_text: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        payload, source, endpoint = self.json(f"hs/pool/{pool}/{date_text}")
        return normalize_rows(payload), source, endpoint, payload

    def stock_list(self, market: str = "hs") -> tuple[list[dict[str, Any]], str, str, Any]:
        path = "hs/list/all" if market == "hs" else "bj/list/all"
        payload, source, endpoint = self.json(path, timeout=20)
        return normalize_rows(payload), source, endpoint, payload

    def primary_classifications(self) -> tuple[list[dict[str, Any]], str, str, Any]:
        payload, source, endpoint = self.json("hs/list/primary", timeout=20)
        return normalize_rows(payload), source, endpoint, payload

    def sector_list(self) -> tuple[list[dict[str, Any]], str, str, Any]:
        payload, source, endpoint = self.json("hs/list/sectors", timeout=30)
        return normalize_rows(payload), source, endpoint, payload

    def sector_members(self, sector_name: str) -> tuple[list[dict[str, Any]], str, str, Any]:
        encoded = urllib.parse.quote(str(sector_name), safe="")
        payload, source, endpoint = self.json(f"hs/sectors/{encoded}", timeout=30)
        rows = payload.get("stocks") if isinstance(payload, dict) else []
        return [item for item in rows or [] if isinstance(item, dict)], source, endpoint, payload

    def daily_history(
        self,
        code: str,
        start_date: str,
        end_date: str,
    ) -> tuple[list[dict[str, Any]], str, str, Any]:
        clean = code_with_exchange(code)
        start = str(start_date).replace("-", "")
        end = str(end_date).replace("-", "")
        payload, source, endpoint = self.json(f"hs/history/{clean}/d/f?st={start}&et={end}", timeout=20)
        rows: list[dict[str, Any]] = []
        for item in normalize_rows(payload):
            rows.append(
                {
                    "code": clean,
                    "name": str(item.get("n") or item.get("name") or clean),
                    "trade_date": str(item.get("t") or item.get("date") or "")[:10],
                    "open": safe_float(item.get("o")),
                    "close": safe_float(item.get("c")),
                    "high": safe_float(item.get("h")),
                    "low": safe_float(item.get("l")),
                    "volume": safe_float(item.get("v")),
                    "amount": safe_float(item.get("a")),
                    "change_pct": safe_float(item.get("pc")),
                    "turnover_rate": None,
                }
            )
        return rows, source, endpoint, payload

