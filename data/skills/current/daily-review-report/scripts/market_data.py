from __future__ import annotations

import json
import hashlib
import re
import time
import urllib.parse
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import openpyxl

SHARED_SCRIPTS = Path(__file__).resolve().parents[2] / "_shared" / "scripts"
if str(SHARED_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SHARED_SCRIPTS))

import api_client


TZ = timezone(timedelta(hours=8))
START_COMPACT = "20250101"
def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent
    raise RuntimeError("ReviewStock repository root not found")


CANONICAL_REPO_ROOT = find_repo_root()
CANONICAL_WORKSPACE = CANONICAL_REPO_ROOT / "data" / "workspace"
CANONICAL_STOCK_POOL = CANONICAL_REPO_ROOT / "data" / "stock" / "review_stock_pool.xlsx"

INDEXES = {
    "000001.SH": "上证指数",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
    "000688.SH": "科创50",
}

KNOWN_CODES = {
    "中超控股": "002471",
    "大中矿业": "001203",
    "云赛智联": "600602",
    "盛新锂能": "002240",
    "超声电子": "000823",
    "航天动力": "600343",
    "美利云": "000815",
    "大为股份": "002213",
    "雅克科技": "002409",
    "国机精工": "002046",
    "科华数据": "002335",
    "中国卫星": "600118",
    "东方电气": "600875",
    "中国长城": "000066",
    "联德股份": "605060",
    "北方稀土": "600111",
    "中国稀土": "000831",
    "中天科技": "600522",
    "福田汽车": "600166",
    "永太科技": "002326",
    "拓维信息": "002261",
    "中材科技": "002080",
    "世运电路": "603920",
    "东材科技": "601208",
    "维科技术": "600152",
    "航天电子": "600879",
    "恒润股份": "603985",
    "大金重工": "002487",
    "神剑股份": "002361",
    "多伦科技": "603528",
    "迎丰股份": "605055",
    "巨轮智能": "002031",
    "润建股份": "002929",
    "卧龙电驱": "600580",
    "金发科技": "600143",
    "生益电子": "688183",
    "通光线缆": "300265",
    "斯达半导": "603290",
    "巨化股份": "600160",
    "太极实业": "600667",
}


def find_workspace() -> Path:
    if not (CANONICAL_WORKSPACE / "WORKSPACE.md").exists():
        raise RuntimeError(f"Canonical workspace not found: {CANONICAL_WORKSPACE}")
    return CANONICAL_WORKSPACE


def code_with_exchange(code: str) -> str:
    return f"{code}.SH" if code.startswith("6") else f"{code}.SZ"


class RequestStats:
    def __init__(self) -> None:
        self.total = 0
        self.success = 0
        self.failed = 0
        self.sources = Counter()
        self.errors: list[dict[str, Any]] = []
        self.started = datetime.now(TZ)

    def ok(self, source: str) -> None:
        self.total += 1
        self.success += 1
        self.sources[source] += 1

    def fail(self, source: str, url: str, error: object) -> None:
        self.total += 1
        self.failed += 1
        self.sources[source] += 1
        self.errors.append({"source": source, "url": api_client.safe_url(url), "error": repr(error)})

    def as_dict(self) -> dict[str, Any]:
        ended = datetime.now(TZ)
        duration = max((ended - self.started).total_seconds(), 0.001)
        return {
            "total_requests": self.total,
            "successful_requests": self.success,
            "failed_requests": self.failed,
            "sources": dict(self.sources),
            "errors": self.errors[:20],
            "started_at": self.started.isoformat(),
            "ended_at": ended.isoformat(),
            "duration_seconds": duration,
            "average_requests_per_minute": self.total / duration * 60,
        }


class MarketDataClient:
    def __init__(self, workspace: Path, date: str, prev_date: str, repo_root: Path | None = None) -> None:
        self.workspace = workspace
        self.repo_root = repo_root or workspace.parent
        self.date = date
        self.prev_date = prev_date
        self.next_compact = date.replace("-", "")
        self.data_dir = workspace / "data" / "daily_data" / date
        self.raw_dir = self.data_dir / "raw"
        self.derived_dir = self.data_dir / "derived"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.derived_dir.mkdir(parents=True, exist_ok=True)
        self.stats = RequestStats()
        self.token_pool = api_client.ApiTokenPool(self.repo_root)

    def save_json(self, path: Path, data: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def http_get_json(self, url: str, source: str, timeout: int = 20, retries: int = 1, retry_pause: float = 0.5) -> Any:
        last_exc = None
        for attempt in range(max(retries, 1)):
            try:
                data = api_client.http_json(url, timeout=timeout)
                self.stats.ok(source)
                return data
            except Exception as exc:
                last_exc = exc
                if attempt < retries - 1:
                    time.sleep(retry_pause)
                else:
                    self.stats.fail(source, url, last_exc)
        return None

    def zhitu_get(self, path: str) -> Any:
        data, meta = self.token_pool.request_zhitu(path)
        if data not in (None, [], {}):
            self.stats.ok("zhituapi")
            return data
        for error in meta.get("errors", []):
            self.stats.fail("zhituapi", "https://api.zhituapi.com/" + path, error.get("error"))
        return data

    def normalize_history(self, data: Any) -> list[dict[str, Any]]:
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

    def fetch_index(self, code: str) -> list[dict[str, Any]]:
        data = self.normalize_history(
            self.zhitu_get(f"hz/history/fsjy/{code}/d?st={START_COMPACT}&et={self.next_compact}") or []
        )
        if data and str(data[-1].get("t", ""))[:10] < self.date:
            realtime = self.zhitu_get(f"hz/real/ssjy/{code}") or {}
            if isinstance(realtime, dict) and str(realtime.get("t", ""))[:10] == self.date and realtime.get("p"):
                data.append(
                    {
                        "t": f"{self.date} 00:00:00",
                        "o": realtime.get("o"),
                        "h": realtime.get("h"),
                        "l": realtime.get("l"),
                        "c": realtime.get("p"),
                        "v": realtime.get("v"),
                        "a": realtime.get("cje"),
                        "pc": realtime.get("yc"),
                        "sf": 0.0,
                    }
                )
        self.save_json(self.raw_dir / f"index_{code}_history.json", data)
        return data

    def fetch_stock(self, code: str) -> list[dict[str, Any]]:
        data = self.normalize_history(
            self.zhitu_get(f"hs/history/{code}/d/n?st={START_COMPACT}&et={self.next_compact}") or []
        )
        self.save_json(self.raw_dir / f"stock_{code_with_exchange(code)}_history.json", data)
        return data

    def fetch_stock_intraday_5m(self, code: str) -> list[dict[str, Any]]:
        full_code = code_with_exchange(code)
        data = self.normalize_history(
            self.zhitu_get(f"hs/history/{code}/5m/n?st={self.next_compact}&et={self.next_compact}") or []
        )
        if not data:
            data = self.fallback_intraday_5m_from_eastmoney(code)
        if not data:
            data = self.fallback_intraday_5m_from_tencent(code)
        self.save_json(self.raw_dir / f"stock_{full_code}_intraday_5m.json", data)
        return data

    def fallback_intraday_5m_from_eastmoney(self, code: str) -> list[dict[str, Any]]:
        market = "1" if code.startswith("6") else "0"
        url = (
            "https://push2.eastmoney.com/api/qt/stock/trends2/get?"
            f"secid={market}.{code}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&iscca=0&ndays=1"
            "&ut=fa5fd1943c7b386f172d6893dbfba10b"
        )
        payload = self.http_get_json(url, "public", timeout=20, retries=2, retry_pause=0.8) or {}
        trends = ((payload.get("data") or {}).get("trends")) or []
        rows: list[dict[str, Any]] = []
        for line in trends:
            parts = str(line).split(",")
            if len(parts) < 7 or not parts[0].startswith(self.date):
                continue
            try:
                rows.append(
                    {
                        "t": parts[0],
                        "o": float(parts[1]),
                        "c": float(parts[2]),
                        "h": float(parts[3]),
                        "l": float(parts[4]),
                        "v": float(parts[5]),
                        "a": float(parts[6]),
                    }
                )
            except ValueError:
                continue
        if not rows:
            return []
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            t = str(row.get("t", ""))
            try:
                hh = int(t[11:13])
                mm = int(t[14:16])
            except ValueError:
                continue
            bucket_minute = (mm // 5) * 5
            bucket = f"{t[:10]} {hh:02d}:{bucket_minute:02d}:00"
            buckets[bucket].append(row)
        bars: list[dict[str, Any]] = []
        for key in sorted(buckets):
            part = buckets[key]
            bars.append(
                {
                    "t": key,
                    "o": part[0]["o"],
                    "h": max(float(item["h"]) for item in part),
                    "l": min(float(item["l"]) for item in part),
                    "c": part[-1]["c"],
                    "v": sum(float(item["v"]) for item in part),
                    "a": sum(float(item["a"]) for item in part),
                    "source": "eastmoney-trends2",
                }
            )
        return bars

    def fallback_intraday_5m_from_tencent(self, code: str) -> list[dict[str, Any]]:
        prefix = "sh" if code.startswith("6") else "sz"
        symbol = f"{prefix}{code}"
        url = f"http://web.ifzq.gtimg.cn/appstock/app/minute/query?code={symbol}"
        payload = self.http_get_json(url, "public", timeout=20, retries=2, retry_pause=0.8) or {}
        lines = (((payload.get("data") or {}).get(symbol) or {}).get("data") or {}).get("data") or []
        minute_rows: list[dict[str, Any]] = []
        prev_vol = 0.0
        prev_amount = 0.0
        prev_price: float | None = None
        for line in lines:
            parts = str(line).split()
            if len(parts) < 4:
                continue
            hhmm, price_text, cum_vol_text, cum_amount_text = parts[:4]
            try:
                price = float(price_text)
                cum_vol = float(cum_vol_text)
                cum_amount = float(cum_amount_text)
            except ValueError:
                continue
            volume = max(cum_vol - prev_vol, 0.0)
            amount = max(cum_amount - prev_amount, 0.0)
            prev_vol = cum_vol
            prev_amount = cum_amount
            open_price = prev_price if prev_price is not None else price
            prev_price = price
            minute_rows.append(
                {
                    "t": f"{self.date} {hhmm[:2]}:{hhmm[2:]}:00",
                    "o": open_price,
                    "h": max(open_price, price),
                    "l": min(open_price, price),
                    "c": price,
                    "v": volume,
                    "a": amount,
                    "source": "tencent-minute-diff",
                }
            )
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in minute_rows:
            try:
                hh = int(str(row["t"])[11:13])
                mm = int(str(row["t"])[14:16])
            except ValueError:
                continue
            bucket_minute = (mm // 5) * 5
            buckets[f"{self.date} {hh:02d}:{bucket_minute:02d}:00"].append(row)
        bars: list[dict[str, Any]] = []
        for key in sorted(buckets):
            part = buckets[key]
            bars.append(
                {
                    "t": key,
                    "o": part[0]["o"],
                    "h": max(float(item["h"]) for item in part),
                    "l": min(float(item["l"]) for item in part),
                    "c": part[-1]["c"],
                    "v": sum(float(item["v"]) for item in part),
                    "a": sum(float(item["a"]) for item in part),
                    "source": "tencent-minute-5m",
                }
            )
        return bars

    def fallback_stock_history_from_quote(self, code: str, quote_rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        quote = quote_rows.get(code) or {}
        close = quote.get("f2")
        if not isinstance(close, (int, float)) or close <= 0:
            return []
        prev_path = self.workspace / "data" / "daily_data" / self.prev_date / "raw" / f"stock_{code_with_exchange(code)}_history.json"
        rows: list[dict[str, Any]] = []
        if prev_path.exists():
            rows = self.normalize_history(json.loads(prev_path.read_text(encoding="utf-8-sig")))
        rows = [row for row in rows if str(row.get("t", ""))[:10] < self.date]
        prev_close = quote.get("f18") if isinstance(quote.get("f18"), (int, float)) else None
        if prev_close is None and rows:
            prev_close = rows[-1].get("c")
        open_price = quote.get("f17") if isinstance(quote.get("f17"), (int, float)) and quote.get("f17") > 0 else close
        high = quote.get("f15") if isinstance(quote.get("f15"), (int, float)) and quote.get("f15") > 0 else max(open_price, close)
        low = quote.get("f16") if isinstance(quote.get("f16"), (int, float)) and quote.get("f16") > 0 else min(open_price, close)
        rows.append(
            {
                "t": f"{self.date} 00:00:00",
                "o": open_price,
                "h": high,
                "l": low,
                "c": close,
                "v": quote.get("f5") if isinstance(quote.get("f5"), (int, float)) else 0,
                "a": quote.get("f6") if isinstance(quote.get("f6"), (int, float)) else 0,
                "pc": prev_close,
                "sf": quote.get("f3") if isinstance(quote.get("f3"), (int, float)) else 0,
            }
        )
        self.save_json(self.raw_dir / f"stock_{code_with_exchange(code)}_history.json", rows)
        return rows

    def fallback_stock_history_from_realtime(self, code: str) -> list[dict[str, Any]]:
        realtime = self.zhitu_get(f"hs/real/ssjy/{code}") or {}
        if not isinstance(realtime, dict):
            return []
        close = realtime.get("p")
        if not isinstance(close, (int, float)) or close <= 0:
            return []
        prev_path = self.workspace / "data" / "daily_data" / self.prev_date / "raw" / f"stock_{code_with_exchange(code)}_history.json"
        rows: list[dict[str, Any]] = []
        if prev_path.exists():
            rows = self.normalize_history(json.loads(prev_path.read_text(encoding="utf-8-sig")))
        rows = [row for row in rows if str(row.get("t", ""))[:10] < self.date]
        rows.append(
            {
                "t": f"{self.date} 00:00:00",
                "o": realtime.get("o") or close,
                "h": realtime.get("h") or close,
                "l": realtime.get("l") or close,
                "c": close,
                "v": realtime.get("v") or 0,
                "a": realtime.get("cje") or 0,
                "pc": realtime.get("yc") or (rows[-1].get("c") if rows else None),
                "sf": realtime.get("zf") or 0,
            }
        )
        self.save_json(self.raw_dir / f"stock_{code_with_exchange(code)}_history.json", rows)
        return rows

    def fetch_pool(self, name: str, date: str) -> list[dict[str, Any]]:
        data = self.zhitu_get(f"hs/pool/{name}/{date}") or []
        suffix = "_prev" if date == self.prev_date else ""
        self.save_json(self.raw_dir / f"pool_{name}{suffix}.json", data)
        return data

    def public_all_quotes(self) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        total = 0
        for page in range(1, 80):
            url = (
                "https://push2.eastmoney.com/api/qt/clist/get?"
                f"pn={page}&pz=100&po=1&np=1&ut=bd1d9ddb04089700cf9c27f6f7426281&fltt=2&invt=2&fid=f3"
                "&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
                "&fields=f12,f14,f2,f3,f4,f5,f6,f15,f16,f17,f18"
            )
            data = self.http_get_json(url, "public", timeout=25, retries=3, retry_pause=1.0) or {}
            page_data = data.get("data") or {}
            page_rows = page_data.get("diff") or []
            total = int(page_data.get("total") or total or 0)
            if not page_rows:
                break
            rows.extend(page_rows)
            if total and len(rows) >= total:
                break
            time.sleep(0.03)
        self.save_json(self.raw_dir / "public_all_a_quotes.json", {"data": {"total": total, "diff": rows}})
        pct_values = [_quote_number(item, "f3") for item in rows]
        limit_up_rows = [item for item, pct in zip(rows, pct_values) if pct >= 9.8]
        limit_down_rows = [item for item, pct in zip(rows, pct_values) if pct <= -9.8]
        return {
            "rise": sum(1 for pct in pct_values if pct > 0),
            "fall": sum(1 for pct in pct_values if pct < 0),
            "flat": sum(1 for pct in pct_values if pct == 0),
            "amount_yi": sum(float(item.get("f6") or 0) for item in rows) / 100000000,
            "count": len(rows),
            "reported_total": total,
            "limit_up_count": len(limit_up_rows),
            "limit_down_count": len(limit_down_rows),
            "available": bool(rows),
            "rows_by_code": {str(item.get("f12")): item for item in rows if item.get("f12")},
            "source": "东方财富公开行情列表",
        }

    def public_lhb_and_announcements(self, pool_codes: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        params = {
            "reportName": "RPT_DAILYBILLBOARD_DETAILS",
            "columns": "ALL",
            "filter": f"(TRADE_DATE>='{self.date}')(TRADE_DATE<='{self.date}')",
            "pageNumber": "1",
            "pageSize": "500",
            "sortColumns": "TRADE_DATE,SECURITY_CODE",
            "sortTypes": "-1,1",
            "source": "WEB",
            "client": "WEB",
        }
        lhb_url = "https://datacenter-web.eastmoney.com/api/data/v1/get?" + urllib.parse.urlencode(params)
        lhb = self.http_get_json(lhb_url, "public", timeout=20) or {}
        self.save_json(self.raw_dir / f"public_lhb_{self.date}.json", {"url": lhb_url, "data": lhb})
        rows = ((lhb.get("result") or {}).get("data") or [])
        related_lhb = [item for item in rows if str(item.get("SECURITY_CODE", "")).zfill(6) in pool_codes]

        related_ann = []
        pages = []
        for page in range(1, 31):
            ann_params = {
                "page_size": 100,
                "page_index": page,
                "ann_type": "SHA,CYB,SZA,BJA,INV",
                "client_source": "web",
                "f_node": 0,
            }
            url = "https://np-anotice-stock.eastmoney.com/api/security/ann?" + urllib.parse.urlencode(ann_params)
            data = self.http_get_json(url, "public", timeout=20)
            items = ((data or {}).get("data") or {}).get("list") or []
            pages.append({"url": url, "items": items})
            for item in items:
                if not str(item.get("display_time") or "").startswith(self.date):
                    continue
                for code_info in item.get("codes") or []:
                    if str(code_info.get("stock_code", "")).zfill(6) in pool_codes:
                        related_ann.append(item)
                        break
            if items and all(not str(item.get("display_time") or "").startswith(self.date) for item in items):
                break
            time.sleep(0.05)
        self.save_json(self.raw_dir / f"public_announcements_{self.date}_pages.json", {"pages": pages, "related": related_ann})
        return related_lhb, related_ann


def clean_stock(value: object) -> tuple[str, str | None]:
    text = str(value or "").strip()
    match = re.search(r"(\d{6})", text)
    code = match.group(1) if match else None
    name = re.sub(r"\d{6}", "", text).strip()
    return name, code


def stock_pool_path() -> Path:
    if not CANONICAL_STOCK_POOL.exists():
        raise FileNotFoundError(f"Canonical stock pool not found: {CANONICAL_STOCK_POOL}")
    return CANONICAL_STOCK_POOL


def stock_pool_meta() -> dict[str, Any]:
    path = stock_pool_path()
    stat = path.stat()
    return {
        "path": str(path),
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, TZ).isoformat(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def read_stock_pool(repo_root: Path) -> tuple[dict[str, list[dict[str, str]]], dict[str, float | None]]:
    wb = openpyxl.load_workbook(stock_pool_path(), data_only=True)
    ws = wb.active
    headers = [str(ws.cell(1, col).value or "").strip() for col in range(1, ws.max_column + 1)]
    pools: dict[str, list[dict[str, str]]] = defaultdict(list)
    positions: dict[str, float | None] = {}
    mapping = [
        ("当前持有", "hold"),
        ("重点关注", "focus"),
        ("持续关注", "watch"),
        ("主线板块", "main"),
        ("减仓个股", "reduce"),
        ("清仓个股", "clear"),
    ]
    for row in range(2, ws.max_row + 1):
        values = {headers[col - 1]: ws.cell(row, col).value for col in range(1, ws.max_column + 1)}
        for header, key in mapping:
            name, code = clean_stock(values.get(header))
            if name:
                pools[key].append({"name": name, "code": code or KNOWN_CODES.get(name) or ""})
        hold_name, _ = clean_stock(values.get("当前持有"))
        if hold_name:
            try:
                positions[hold_name] = float(values.get("当前仓位%") or 0)
            except (TypeError, ValueError):
                positions[hold_name] = None
    for key in ["hold", "focus", "watch", "main", "reduce", "clear"]:
        pools.setdefault(key, [])
    return dict(pools), positions


def ma(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def ema(values: list[float], span: int) -> float:
    smoothing = 2 / (span + 1)
    out = values[0]
    for value in values[1:]:
        out = smoothing * value + (1 - smoothing) * out
    return out


def macd(values: list[float]) -> tuple[float, float, float]:
    if len(values) < 35:
        return 0, 0, 0
    diffs = []
    for i in range(1, len(values) + 1):
        seq = values[:i]
        diffs.append(ema(seq, 12) - ema(seq, 26))
    dif = diffs[-1]
    dea = ema(diffs, 9)
    return dif, dea, (dif - dea) * 2


def enrich_daily(rows: list[dict[str, Any]], name: str | None = None) -> dict[str, Any] | None:
    if not rows:
        return None
    rows = sorted(rows, key=lambda item: str(item.get("t", "")))
    last = rows[-1]
    prev = rows[-2] if len(rows) >= 2 else None
    closes = [float(item["c"]) for item in rows]
    volumes = [float(item.get("v") or 0) for item in rows]
    dif, dea, hist = macd(closes)
    close = float(last["c"])
    prev_close = float(last.get("pc") or (prev["c"] if prev else close))
    v5 = sum(volumes[-6:-1]) / min(5, len(volumes) - 1) if len(volumes) > 1 else None
    v10 = sum(volumes[-11:-1]) / min(10, len(volumes) - 1) if len(volumes) > 1 else None
    return {
        "name": name,
        "date": last.get("t"),
        "o": float(last["o"]),
        "h": float(last["h"]),
        "l": float(last["l"]),
        "c": close,
        "v": float(last.get("v") or 0),
        "a": float(last.get("a") or 0),
        "pc": prev_close,
        "pct": (close / prev_close - 1) * 100 if prev_close else 0,
        "prev_c": float(prev["c"]) if prev else None,
        "prev_a": float(prev.get("a") or 0) if prev else None,
        "amount_diff_yi": (float(last.get("a") or 0) - float(prev.get("a") or 0)) / 100000000 if prev else 0,
        "ma5": ma(closes, 5),
        "ma7": ma(closes, 7),
        "ma21": ma(closes, 21),
        "ma55": ma(closes, 55),
        "ma89": ma(closes, 89),
        "vol_ratio5": float(last.get("v") or 0) / v5 if v5 else None,
        "vol_ratio10": float(last.get("v") or 0) / v10 if v10 else None,
        "ret3": (close / closes[-4] - 1) * 100 if len(closes) >= 4 else None,
        "ret5": (close / closes[-6] - 1) * 100 if len(closes) >= 6 else None,
        "ret10": (close / closes[-11] - 1) * 100 if len(closes) >= 11 else None,
        "ret20": (close / closes[-21] - 1) * 100 if len(closes) >= 21 else None,
        "high20": max(float(item["h"]) for item in rows[-20:]),
        "low20": min(float(item["l"]) for item in rows[-20:]),
        "high60": max(float(item["h"]) for item in rows[-60:]),
        "low60": min(float(item["l"]) for item in rows[-60:]),
        "macd_dif": dif,
        "macd_dea": dea,
        "macd_hist": hist,
    }


def _time_key(item: dict[str, Any]) -> str:
    raw = str(item.get("t") or item.get("time") or item.get("datetime") or "")
    if " " in raw:
        return raw.split(" ", 1)[1][:5]
    return raw[-8:][:5] if len(raw) >= 5 else ""


def _bar_volume(item: dict[str, Any]) -> float:
    for key in ("v", "volume", "vol"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return 0.0


def _bar_close(item: dict[str, Any]) -> float | None:
    for key in ("c", "close", "p"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def enrich_intraday(rows: list[dict[str, Any]], daily: dict[str, Any] | None = None) -> dict[str, Any]:
    rows = [row for row in rows if isinstance(row, dict)]
    if not rows:
        return {"available": False, "note": "5m分时数据缺失，需用盘中截图或手工记录兜底。"}
    total_vol = sum(_bar_volume(row) for row in rows)
    buckets = {
        "early": [row for row in rows if "09:30" <= _time_key(row) <= "10:00"],
        "midday": [row for row in rows if "10:01" <= _time_key(row) <= "14:30"],
        "tail": [row for row in rows if _time_key(row) >= "14:31"],
    }
    shares = {
        key: (sum(_bar_volume(row) for row in part) / total_vol * 100 if total_vol else 0.0)
        for key, part in buckets.items()
    }
    closes = [value for value in (_bar_close(row) for row in rows) if value is not None]
    first_close = closes[0] if closes else None
    last_close = closes[-1] if closes else None
    pct_from_first = (last_close / first_close - 1) * 100 if first_close and last_close else None
    profile = "均衡震荡"
    if shares["early"] >= 28 and shares["tail"] >= 18:
        profile = "早盘试盘+尾盘做价/抢筹"
    elif shares["early"] >= 30:
        profile = "早盘集中放量试盘"
    elif shares["tail"] >= 22:
        profile = "尾盘集中放量修复"
    elif shares["midday"] >= 78:
        profile = "盘中持续换手"
    return {
        "available": True,
        "bar_count": len(rows),
        "total_volume": total_vol,
        "early_volume_share": shares["early"],
        "midday_volume_share": shares["midday"],
        "tail_volume_share": shares["tail"],
        "first_close": first_close,
        "last_close": last_close,
        "pct_from_first": pct_from_first,
        "daily_pct": daily.get("pct") if daily else None,
        "profile": profile,
    }


def build_limit_up(pools_data: dict[str, list[dict[str, Any]]], breadth: dict[str, Any] | None = None) -> dict[str, Any]:
    today = pools_data.get("ztgc") or []
    prev = pools_data.get("ztgc_prev") or []
    down = pools_data.get("dtgc") or []
    strong = pools_data.get("qsgc") or []
    breadth = breadth or {}
    breadth_count = breadth.get("count") if isinstance(breadth.get("count"), int) else 0
    public_limit_up = breadth.get("limit_up_count") if breadth_count and breadth_count > 1000 else None
    public_limit_down = breadth.get("limit_down_count") if breadth_count and breadth_count > 1000 else None
    board_counts = Counter()
    prev_counts = Counter()
    amount = 0.0
    for item in today:
        board = str(item.get("hy") or item.get("hybk") or item.get("bk") or item.get("board") or item.get("industry") or "未知")
        board_counts[board[:8]] += 1
        amount += float(item.get("amount") or item.get("a") or item.get("cje") or 0)
    for item in prev:
        board = str(item.get("hy") or item.get("hybk") or item.get("bk") or item.get("board") or item.get("industry") or "未知")
        prev_counts[board[:8]] += 1
    return {
        "today_count": public_limit_up if isinstance(public_limit_up, int) else len(today),
        "prev_count": len(prev),
        "down_count": public_limit_down if isinstance(public_limit_down, int) else len(down),
        "today_count_zhitu_pool": len(today),
        "down_count_zhitu_pool": len(down),
        "count_source": "东方财富全A涨跌幅阈值" if isinstance(public_limit_up, int) else "知兔ztgc/dtgc封板池",
        "strong_count": len(strong),
        "amount_yi": amount / 100000000,
        "board_counts": dict(board_counts),
        "prev_board_counts": dict(prev_counts),
    }


def build_business_summary(workspace: Path, date: str, prev_date: str, force: bool = False) -> dict[str, Any]:
    repo_root = workspace.parent
    summary_path = workspace / "data" / "daily_data" / date / "derived" / "business_summary.json"
    current_stock_pool_meta = stock_pool_meta()
    if summary_path.exists() and not force:
        cached = json.loads(summary_path.read_text(encoding="utf-8-sig"))
        cached_pool_meta = cached.get("stock_pool_meta") or {}
        if (
            cached.get("pools", {}).get("hold") is not None
            and cached.get("intraday") is not None
            and cached_pool_meta.get("sha256") == current_stock_pool_meta["sha256"]
        ):
            return cached

    client = MarketDataClient(workspace, date, prev_date, repo_root)
    pools, positions = read_stock_pool(repo_root)
    stock_items = []
    for key in ["hold", "focus", "watch", "reduce", "clear"]:
        for item in pools.get(key, []):
            name = item["name"]
            code = item.get("code") or KNOWN_CODES.get(name)
            if code and all(existing["code"] != code for existing in stock_items):
                stock_items.append({"name": name, "code": code})

    name_to_code = {item["name"]: item["code"] for item in stock_items}

    indexes = {}
    for code, name in INDEXES.items():
        indexes[code] = enrich_daily(client.fetch_index(code), name)
        time.sleep(0.08)

    breadth = client.public_all_quotes()
    quote_rows = breadth.get("rows_by_code", {}) if isinstance(breadth.get("rows_by_code"), dict) else {}

    stocks = {}
    intraday = {}
    for item in stock_items:
        rows = client.fetch_stock(item["code"])
        if not rows:
            rows = client.fallback_stock_history_from_quote(item["code"], quote_rows)
        if not rows:
            rows = client.fallback_stock_history_from_realtime(item["code"])
        stocks[item["code"]] = enrich_daily(rows, item["name"])
        if item in (pools.get("hold", []) + pools.get("focus", [])):
            intraday_rows = client.fetch_stock_intraday_5m(item["code"])
            intraday[item["code"]] = enrich_intraday(intraday_rows, stocks[item["code"]])
        time.sleep(0.08)

    pools_data = {
        "ztgc": client.fetch_pool("ztgc", date),
        "dtgc": client.fetch_pool("dtgc", date),
        "qsgc": client.fetch_pool("qsgc", date),
        "ztgc_prev": client.fetch_pool("ztgc", prev_date),
    }
    related_lhb, related_ann = client.public_lhb_and_announcements({item["code"] for item in stock_items})

    summary = {
        "date": date,
        "pools": pools,
        "stock_pool_source": current_stock_pool_meta["path"],
        "stock_pool_meta": current_stock_pool_meta,
        "positions": positions,
        "name_to_code": name_to_code,
        "indexes": indexes,
        "stocks": stocks,
        "intraday": intraday,
        "breadth": breadth,
        "limit_up": build_limit_up(pools_data, breadth),
        "related_lhb": related_lhb,
        "related_announcements": related_ann,
        "request_stats": client.stats.as_dict(),
        "token_counts": client.token_pool.counts(),
    }
    client.save_json(summary_path, summary)
    client.save_json(
        client.data_dir / "manifest.json",
        {
            "date": date,
            "created_at": datetime.now(TZ).isoformat(),
            "token_used": (repo_root / "config" / "token.json").exists(),
            "token_counts": summary["token_counts"],
            "request_stats": summary["request_stats"],
            "stock_pool_source": summary["stock_pool_source"],
            "stock_pool_meta": summary["stock_pool_meta"],
            "files": {"summary": str(summary_path.relative_to(workspace))},
        },
    )
    return summary
