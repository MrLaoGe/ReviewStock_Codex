from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate ReviewStock repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
SHARED_SCRIPTS = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts"
sys.path.insert(0, str(SHARED_SCRIPTS))

from api_client import ApiTokenPool  # noqa: E402


BASE_URL = "https://api.zhituapi.com"


@dataclass(frozen=True)
class Stock:
    code_with_exchange: str
    code: str
    name: str


class RateLimiter:
    def __init__(self, requests_per_minute: int) -> None:
        self.interval = 60.0 / requests_per_minute if requests_per_minute > 0 else 0.0
        self.lock = threading.Lock()
        self.next_time = time.monotonic()

    def wait(self) -> None:
        if self.interval <= 0:
            return
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next_time - now)
            self.next_time = max(now, self.next_time) + self.interval
        if delay > 0:
            time.sleep(delay)


class ZhituTokenScheduler:
    def __init__(
        self,
        plus_tokens: list[str],
        normal_tokens: list[str],
        plus_rate_limit: int,
        normal_rate_limit: int,
        plus_cooldown_seconds: float,
    ) -> None:
        if not plus_tokens and not normal_tokens:
            raise RuntimeError("No Zhitu tokens available")
        self.plus_tokens = plus_tokens
        self.normal_tokens = normal_tokens
        self.plus_limiter = RateLimiter(plus_rate_limit)
        self.normal_limiter = RateLimiter(normal_rate_limit)
        self.plus_cooldown_seconds = plus_cooldown_seconds
        self.lock = threading.Lock()
        self.plus_cooldown_until = 0.0
        self.plus_index = 0
        self.normal_index = 0

    def next_token(self) -> tuple[str, str]:
        with self.lock:
            now = time.monotonic()
            use_plus = bool(self.plus_tokens) and now >= self.plus_cooldown_until
            if use_plus:
                token = self.plus_tokens[self.plus_index % len(self.plus_tokens)]
                self.plus_index += 1
                limiter = self.plus_limiter
                source = "plus"
            elif self.normal_tokens:
                token = self.normal_tokens[self.normal_index % len(self.normal_tokens)]
                self.normal_index += 1
                limiter = self.normal_limiter
                source = "normal"
            else:
                token = self.plus_tokens[self.plus_index % len(self.plus_tokens)]
                self.plus_index += 1
                limiter = self.plus_limiter
                source = "plus"
        limiter.wait()
        return source, token

    def mark_429(self, source: str) -> None:
        if source != "plus":
            return
        with self.lock:
            self.plus_cooldown_until = max(self.plus_cooldown_until, time.monotonic() + self.plus_cooldown_seconds)


def normalize_date(value: str) -> str:
    value = value.strip()
    if len(value) == 10 and value[4] == "-" and value[7] == "-":
        return value
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    raise ValueError(f"Bad date: {value}")


def compact_date(value: str) -> str:
    return normalize_date(value).replace("-", "")


def price_suffix(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        cents = int((Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100).to_integral_value())
    except Exception:
        return None
    if cents <= 0:
        return None
    return f"{cents % 100:02d}"


def is_pair_price(value: Any) -> tuple[bool, str | None]:
    suffix = price_suffix(value)
    if suffix is None:
        return False, None
    return suffix[0] == suffix[1], suffix


def http_json_with_token(path: str, token: str, timeout: int) -> Any:
    sep = "&" if "?" in path else "?"
    url = f"{BASE_URL}/{path}{sep}token={urllib.parse.quote(token)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
    return json.loads(raw)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def get_stock_list(pool: ApiTokenPool, cache_path: Path, refresh: bool) -> list[Stock]:
    if cache_path.exists() and not refresh:
        payload = read_json(cache_path)
    else:
        payload, _meta = pool.request_zhitu("hs/list/all", timeout=30, pause=0.05)
        write_json(cache_path, payload or [])
    stocks: list[Stock] = []
    for row in payload or []:
        code_with_exchange = str(row.get("dm") or "").strip()
        if not code_with_exchange or "." not in code_with_exchange:
            continue
        code = code_with_exchange.split(".", 1)[0]
        stocks.append(Stock(code_with_exchange=code_with_exchange, code=code, name=str(row.get("mc") or "")))
    return stocks


def get_market_dates(pool: ApiTokenPool, start: str, end: str, cache_path: Path, refresh: bool) -> list[str]:
    if cache_path.exists() and not refresh:
        payload = read_json(cache_path)
    else:
        path = f"hz/history/fsjy/000001.SH/d?st={compact_date(start)}&et={compact_date(end)}"
        payload, _meta = pool.request_zhitu(path, timeout=30, pause=0.05)
        write_json(cache_path, payload or [])
    dates = []
    for row in payload or []:
        t = str(row.get("t") or "")[:10]
        if t:
            dates.append(t)
    return sorted(set(dates))


def token_entries(pool: ApiTokenPool) -> tuple[list[str], list[str]]:
    plus_tokens = [token for token in pool.tokens.get("zhituapi-plus", []) if token]
    normal_tokens = [token for token in pool.tokens.get("zhituapi", []) if token]
    if not plus_tokens and not normal_tokens:
        raise RuntimeError("No Zhitu tokens available")
    return plus_tokens, normal_tokens


def fetch_one_stock(
    stock: Stock,
    start: str,
    end: str,
    cache_dir: Path,
    timeout: int,
    refresh: bool,
    scheduler: ZhituTokenScheduler,
    retry_429: int,
) -> tuple[Stock, list[dict[str, Any]], str | None]:
    cache_path = cache_dir / f"kline_{stock.code_with_exchange.replace('.', '_')}_{compact_date(start)}_{compact_date(end)}.json"
    if cache_path.exists() and not refresh:
        try:
            return stock, read_json(cache_path), None
        except Exception:
            pass
    path = f"hs/history/{stock.code_with_exchange}/d/n?st={compact_date(start)}&et={compact_date(end)}"
    errors = []
    attempts = max(1, retry_429 + 1)
    for attempt in range(attempts):
        try:
            source, token = scheduler.next_token()
            payload = http_json_with_token(path, token, timeout=timeout)
            if payload is None:
                payload = []
            write_json(cache_path, payload)
            return stock, payload if isinstance(payload, list) else [], None
        except urllib.error.HTTPError as exc:
            errors.append(f"{source}:HTTP {exc.code}")
            if exc.code == 429:
                scheduler.mark_429(source)
            if exc.code in {429, 500, 502, 503, 504} and attempt < attempts - 1:
                continue
            if exc.code not in {401, 403, 429, 500, 502, 503, 504}:
                break
            time.sleep(0.2 + attempt * 0.2)
        except Exception as exc:
            errors.append(f"{source}:{type(exc).__name__}")
            time.sleep(0.2 + attempt * 0.2)
    return stock, [], ";".join(errors[-3:]) or "fetch_failed"


def number(value: Any) -> float | None:
    try:
        return float(value)
    except Exception:
        return None


def build_records(
    stock: Stock,
    rows: list[dict[str, Any]],
    next_market_date: dict[str, str],
    start: str,
    end: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    by_date: dict[str, dict[str, Any]] = {}
    for row in rows:
        date = str(row.get("t") or "")[:10]
        if date:
            by_date[date] = row
    records: list[dict[str, Any]] = []
    skipped = {"pattern_no_next_market": 0, "pattern_stock_suspended_next": 0}
    for date in sorted(by_date):
        if date < start or date > end:
            continue
        row = by_date[date]
        close = number(row.get("c"))
        high = number(row.get("h"))
        if not close or not high:
            continue
        close_pair, close_suffix = is_pair_price(close)
        high_pair, high_suffix = is_pair_price(high)
        if not close_pair and not high_pair:
            continue
        expected_next = next_market_date.get(date)
        if not expected_next:
            skipped["pattern_no_next_market"] += 1
            continue
        next_row = by_date.get(expected_next)
        if not next_row:
            skipped["pattern_stock_suspended_next"] += 1
            continue
        next_open = number(next_row.get("o"))
        next_close = number(next_row.get("c"))
        next_high = number(next_row.get("h"))
        next_low = number(next_row.get("l"))
        if not next_close or not next_open:
            continue
        next_close_return = (next_close / close - 1.0) * 100.0
        next_open_return = (next_open / close - 1.0) * 100.0
        rec = {
            "signal_date": date,
            "next_date": expected_next,
            "code": stock.code,
            "code_with_exchange": stock.code_with_exchange,
            "name": stock.name,
            "open": number(row.get("o")),
            "high": high,
            "low": number(row.get("l")),
            "close": close,
            "close_pair": close_pair,
            "close_pair_suffix": close_suffix if close_pair else "",
            "high_pair": high_pair,
            "high_pair_suffix": high_suffix if high_pair else "",
            "next_open": next_open,
            "next_high": next_high,
            "next_low": next_low,
            "next_close": next_close,
            "next_open_return_pct": next_open_return,
            "next_close_return_pct": next_close_return,
            "next_high_return_pct": (next_high / close - 1.0) * 100.0 if next_high else "",
            "next_low_return_pct": (next_low / close - 1.0) * 100.0 if next_low else "",
            "direction": "up" if next_close_return > 0 else ("down" if next_close_return < 0 else "flat"),
        }
        records.append(rec)
    return records, skipped


def pct(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}%"


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(row["next_close_return_pct"]) for row in rows]
    opens = [float(row["next_open_return_pct"]) for row in rows]
    ups = [value for value in values if value > 0]
    downs = [value for value in values if value < 0]
    flats = [value for value in values if value == 0]
    count = len(values)
    return {
        "count": count,
        "up": len(ups),
        "flat": len(flats),
        "down": len(downs),
        "up_probability_pct": len(ups) / count * 100 if count else None,
        "non_down_probability_pct": (len(ups) + len(flats)) / count * 100 if count else None,
        "avg_next_close_return_pct": mean(values),
        "median_next_close_return_pct": median(values),
        "avg_next_open_return_pct": mean(opens),
        "median_next_open_return_pct": median(opens),
        "avg_up_return_pct": mean(ups),
        "avg_down_return_pct": mean(downs),
        "best_return_pct": max(values) if values else None,
        "worst_return_pct": min(values) if values else None,
    }


def group_summary(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in records:
        if row["close_pair"]:
            groups.setdefault(("close_pair", row["close_pair_suffix"]), []).append(row)
        if row["high_pair"]:
            groups.setdefault(("high_pair", row["high_pair_suffix"]), []).append(row)
    output = []
    for (signal_group, suffix), rows in sorted(groups.items()):
        item = {"signal_group": signal_group, "suffix": suffix}
        item.update(summarize(rows))
        output.append(item)
    return output


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def summary_table_line(name: str, stats: dict[str, Any]) -> str:
    return (
        f"| {name} | {stats['count']} | {stats['up']} | {stats['flat']} | {stats['down']} | "
        f"{pct(stats['up_probability_pct'])} | {pct(stats['non_down_probability_pct'])} | "
        f"{pct(stats['avg_next_close_return_pct'])} | {pct(stats['median_next_close_return_pct'])} | "
        f"{pct(stats['avg_next_open_return_pct'])} | {pct(stats['worst_return_pct'])} | {pct(stats['best_return_pct'])} |"
    )


def render_markdown(
    start: str,
    end: str,
    market_dates: list[str],
    universe_count: int,
    fetched_count: int,
    error_count: int,
    skipped: dict[str, int],
    summaries: dict[str, dict[str, Any]],
    group_rows: list[dict[str, Any]],
    files: dict[str, Path],
) -> str:
    latest_market = market_dates[-1] if market_dates else ""
    latest_eval = market_dates[-2] if len(market_dates) >= 2 else ""
    lines = [
        f"# 对子价格隔日统计 {start} 至 {end}",
        "",
        "## 口径",
        "",
        "- 数据源：知兔 API，沪深 A 股 `hs/list/all` 与单股日线 `hs/history/{code}/d/n`。",
        "- 对子收盘：收盘价按两位小数计，末两位相同，例如 `7.77`、`6.66`、`10.00`、`3.44`。",
        "- 对子顶：当日最高价按两位小数计，末两位相同，例如 `.88`、`.66`、`.00`。",
        "- 隔日涨跌：下一沪深交易日收盘价相对信号日收盘价；停牌或无下一交易日样本剔除。",
        "- 本统计用于模型验证和纪律训练，不构成投资建议。",
        "",
        "## 数据覆盖",
        "",
        f"- 股票列表：{universe_count} 只；成功取得日线：{fetched_count} 只；请求失败：{error_count} 只。",
        f"- 指数交易日：{len(market_dates)} 个；最新交易日：{latest_market}；最新可评估信号日：{latest_eval}。",
        f"- 因无下一交易日剔除的形态：{skipped.get('pattern_no_next_market', 0)}；因个股下一交易日无成交剔除：{skipped.get('pattern_stock_suspended_next', 0)}。",
        "",
        "## 总览",
        "",
        "| 条件 | 样本数 | 次日上涨 | 平盘 | 次日下跌 | 上涨概率 | 不跌概率 | 次日平均涨跌幅 | 次日中位涨跌幅 | 次日开盘平均 | 最差 | 最好 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, label in (
        ("close_pair", "收盘对子"),
        ("high_pair", "最高对子顶"),
        ("both", "收盘对子且最高对子顶"),
        ("close_only", "仅收盘对子"),
        ("high_only", "仅最高对子顶"),
    ):
        lines.append(summary_table_line(label, summaries[key]))
    lines.extend(["", "## 尾数分组 Top/Bottom", ""])
    ranked = sorted(
        [row for row in group_rows if row["count"] >= 30],
        key=lambda row: (row["avg_next_close_return_pct"] if row["avg_next_close_return_pct"] is not None else -999),
        reverse=True,
    )
    lines.extend([
        "| 分组 | 尾数 | 样本数 | 上涨概率 | 平均涨跌幅 | 中位涨跌幅 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for row in ranked[:8] + ranked[-8:]:
        lines.append(
            f"| {row['signal_group']} | .{row['suffix']} | {row['count']} | "
            f"{pct(row['up_probability_pct'])} | {pct(row['avg_next_close_return_pct'])} | {pct(row['median_next_close_return_pct'])} |"
        )
    lines.extend([
        "",
        "## 输出文件",
        "",
        f"- 明细：`{files['records']}`",
        f"- 尾数分组：`{files['groups']}`",
        f"- 运行元数据：`{files['manifest']}`",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Query next-day performance for pair-price close/high patterns.")
    parser.add_argument("--start", default="2026-01-01")
    parser.add_argument("--end", required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--limit", type=int, default=0, help="Debug limit for stock count; 0 means all")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--plus-rate-limit-per-minute", type=int, default=970)
    parser.add_argument("--normal-rate-limit-per-minute", type=int, default=300)
    parser.add_argument("--retry-429", type=int, default=2)
    parser.add_argument("--plus-cooldown-seconds", type=float, default=60.0)
    args = parser.parse_args()

    start = normalize_date(args.start)
    end = normalize_date(args.end)
    cache_root = WORKSPACE / "data" / "pair_price_pattern_2026"
    output_root = WORKSPACE / "outputs" / "debug_outputs" / "pair_price_pattern"
    cache_root.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)

    pool = ApiTokenPool()
    stocks = get_stock_list(pool, cache_root / "stock_list_hs_all.json", refresh=args.refresh)
    if args.limit:
        stocks = stocks[: args.limit]
    market_dates = get_market_dates(
        pool,
        start,
        end,
        cache_root / f"market_dates_000001_SH_{compact_date(start)}_{compact_date(end)}.json",
        refresh=args.refresh,
    )
    next_market_date = {left: right for left, right in zip(market_dates, market_dates[1:])}
    plus_tokens, normal_tokens = token_entries(pool)
    scheduler = ZhituTokenScheduler(
        plus_tokens=plus_tokens,
        normal_tokens=normal_tokens,
        plus_rate_limit=args.plus_rate_limit_per_minute,
        normal_rate_limit=args.normal_rate_limit_per_minute,
        plus_cooldown_seconds=args.plus_cooldown_seconds,
    )

    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    skipped = {"pattern_no_next_market": 0, "pattern_stock_suspended_next": 0}
    fetched_count = 0
    started = time.time()
    print(f"Universe={len(stocks)} market_dates={len(market_dates)} workers={args.workers}")
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(
                fetch_one_stock,
                stock,
                start,
                end,
                cache_root / "klines",
                args.timeout,
                args.refresh,
                scheduler,
                args.retry_429,
            ): stock
            for index, stock in enumerate(stocks)
        }
        for done, future in enumerate(as_completed(futures), 1):
            stock, rows, error = future.result()
            if error:
                errors.append({"code": stock.code_with_exchange, "name": stock.name, "error": error})
            if rows:
                fetched_count += 1
                stock_records, stock_skipped = build_records(stock, rows, next_market_date, start, end)
                records.extend(stock_records)
                for key, value in stock_skipped.items():
                    skipped[key] = skipped.get(key, 0) + value
            if done % 200 == 0 or done == len(stocks):
                elapsed = time.time() - started
                print(f"Progress {done}/{len(stocks)} fetched={fetched_count} records={len(records)} errors={len(errors)} elapsed={elapsed:.1f}s")

    close_pair = [row for row in records if row["close_pair"]]
    high_pair = [row for row in records if row["high_pair"]]
    both = [row for row in records if row["close_pair"] and row["high_pair"]]
    close_only = [row for row in records if row["close_pair"] and not row["high_pair"]]
    high_only = [row for row in records if row["high_pair"] and not row["close_pair"]]
    summaries = {
        "close_pair": summarize(close_pair),
        "high_pair": summarize(high_pair),
        "both": summarize(both),
        "close_only": summarize(close_only),
        "high_only": summarize(high_only),
    }
    groups = group_summary(records)

    stem = f"pair_price_{compact_date(start)}_{compact_date(end)}"
    files = {
        "records": output_root / f"{stem}_records.csv",
        "groups": output_root / f"{stem}_by_suffix.csv",
        "manifest": output_root / f"{stem}_manifest.json",
        "summary": output_root / f"{stem}_summary.md",
    }
    record_fields = [
        "signal_date",
        "next_date",
        "code",
        "code_with_exchange",
        "name",
        "open",
        "high",
        "low",
        "close",
        "close_pair",
        "close_pair_suffix",
        "high_pair",
        "high_pair_suffix",
        "next_open",
        "next_high",
        "next_low",
        "next_close",
        "next_open_return_pct",
        "next_close_return_pct",
        "next_high_return_pct",
        "next_low_return_pct",
        "direction",
    ]
    write_csv(files["records"], records, record_fields)
    write_csv(files["groups"], groups)
    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "start": start,
        "end": end,
        "source": "zhituapi",
        "plus_token_count": len(plus_tokens),
        "normal_token_count": len(normal_tokens),
        "plus_rate_limit_per_minute": args.plus_rate_limit_per_minute,
        "normal_rate_limit_per_minute": args.normal_rate_limit_per_minute,
        "retry_429": args.retry_429,
        "plus_cooldown_seconds": args.plus_cooldown_seconds,
        "universe": "hs/list/all",
        "stock_count": len(stocks),
        "fetched_count": fetched_count,
        "error_count": len(errors),
        "errors_sample": errors[:50],
        "market_dates": {"count": len(market_dates), "first": market_dates[0] if market_dates else "", "last": market_dates[-1] if market_dates else ""},
        "skipped": skipped,
        "summaries": summaries,
        "files": {key: str(path) for key, path in files.items()},
    }
    write_json(files["manifest"], manifest)
    files["summary"].write_text(
        render_markdown(start, end, market_dates, len(stocks), fetched_count, len(errors), skipped, summaries, groups, files),
        encoding="utf-8",
    )
    print(json.dumps({"summary": str(files["summary"]), "records": str(files["records"]), "groups": str(files["groups"]), "manifest": str(files["manifest"]), "summaries": summaries}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
