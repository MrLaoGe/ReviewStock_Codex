from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import sys
import time as time_module
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")

CHINA_TZ = timezone(timedelta(hours=8))
PROMOTED_RULE = "typed_overlap_cap100_55_safe_v2_core__attack_v2_gap0_hold"

OPEN_AUCTION_START = time(9, 15)
OPEN_SELL_START = time(9, 30)
OPEN_SELL_END = time(9, 35)
BUY_PREP_START = time(14, 30)
TAIL_EXEC_START = time(14, 50)
TAIL_EXEC_END = time(14, 56, 30)
MARKET_CLOSE = time(15, 0)
DEFAULT_INTERVAL_SECONDS = 1.0
CRITICAL_INTERVAL_SECONDS = 0.5
MIN_INTERVAL_SECONDS = 0.5

A_SHARE_CLOSED_RANGES = (
    (date(2026, 1, 1), date(2026, 1, 3), "元旦休市"),
    (date(2026, 2, 15), date(2026, 2, 23), "春节休市"),
    (date(2026, 4, 4), date(2026, 4, 6), "清明节休市"),
    (date(2026, 5, 1), date(2026, 5, 5), "劳动节休市"),
    (date(2026, 6, 19), date(2026, 6, 21), "端午节休市"),
    (date(2026, 9, 25), date(2026, 9, 27), "中秋节休市"),
    (date(2026, 10, 1), date(2026, 10, 7), "国庆节休市"),
)

TRADING_WINDOWS = (
    (time(9, 15), time(11, 30), "上午交易时段"),
    (time(13, 0), time(15, 0), "下午交易时段"),
)

KEY_WATCH_LABELS = {"重点关注", "閲嶇偣鍏虫敞", "key watch"}

PHASE_ZH = {
    "closed": "休市",
    "pre_market": "盘前准备",
    "open_auction": "集合竞价观察",
    "open_sell": "开盘卖出窗口",
    "intraday_watch": "盘中观察",
    "buy_prepare": "尾盘候选准备",
    "tail_execute": "尾盘执行窗口",
    "close_auction": "收盘集合竞价",
    "post_close": "收盘后",
}

MODE_ZH = {
    "buy_monitor": "买入监控",
    "sell_monitor": "卖出监控",
}

SLEEVE_ZH = {
    "conservative": "保守单",
    "aggressive": "激进单",
    "both": "双单",
    "auto": "自动",
}

ACTION_ZH = {
    "WAIT_BUY_WINDOW": "等待买入窗口",
    "NO_BUY": "不买",
    "PREPARE_BUY": "准备买入",
    "BUY_TRIGGER": "买入提示触发",
    "CAUTION_CLOSE_AUCTION": "收盘集合竞价谨慎确认",
    "HOLD_LIMIT_UP": "涨停锁仓持有",
    "SELL_QUEUE_LIMIT_DOWN": "跌停挂卖排队",
    "SELL_CONSERVATIVE_OPEN": "保守单开盘卖出",
    "SELL_CONSERVATIVE_NOW": "保守单立即退出",
    "PREPARE_OPEN_SELL": "准备开盘卖出",
    "WAIT_OPEN_SELL": "等待开盘卖出窗口",
    "NEED_BUY_CLOSE": "需要买入参考价",
    "SELL_AGGRESSIVE_OPEN": "激进单开盘卖出",
    "SELL_AGGRESSIVE_NOW_LATE": "激进单迟到退出",
    "PREPARE_AGGRESSIVE_OPEN_SELL": "准备激进单开盘卖出",
    "SELL_AGGRESSIVE_TAIL": "激进单尾盘卖出",
    "HOLD_AGGRESSIVE_GAP_LE0": "激进单平低开持有观察",
    "SELL_AGGRESSIVE_RISK_STOP": "激进单风控止损",
    "HOLD_TO_TAIL_SELL": "持有到尾盘卖出",
    "WAIT_SELL_WINDOW": "等待卖出窗口",
}

SELL_RULE_ZH = {
    "T+1 open sell unless limit-up hold": "T+1 开盘卖出；若涨停锁仓则继续持有",
    "sell open if open > buy_close; otherwise tail sell unless risk guard": "若 T+1 高于买入参考价则开盘卖；否则尾盘卖，盘中触发风控则提前卖",
}


@dataclass
class Quote:
    code: str
    name: str
    current: float | None
    avg_price: float | None
    open: float | None
    high: float | None
    low: float | None
    prev_close: float | None
    pct: float | None
    turnover: float | None
    amount: float | None
    source: str
    raw_time: str | None = None


@dataclass
class MinuteStats:
    latest_time: str | None
    current: float | None
    vwap: float | None
    day_high: float | None
    day_low: float | None
    last_10m_change_pct: float | None
    above_vwap: bool | None
    below_open: bool | None
    source: str


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "data" / "workspace" / "WORKSPACE.md").exists()
            and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists()
        ):
            return parent
    raise RuntimeError("Cannot locate ReviewStock_Codex repo root")


ROOT = repo_root()
WORKSPACE = ROOT / "data" / "workspace"
OUT_DIR = WORKSPACE / "outputs" / "tools" / "tail_close_monitor"
SIM_CACHE_DIR = OUT_DIR / "sim_cache"
TOKEN_FILES = [ROOT / "config" / "token.json"]


def http_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
    return json.loads(raw)


_ZHITU_PLUS_TOKEN: str | None = None


def load_zhitu_plus_token() -> str:
    global _ZHITU_PLUS_TOKEN
    if _ZHITU_PLUS_TOKEN:
        return _ZHITU_PLUS_TOKEN
    token_file = next((path for path in TOKEN_FILES if path.exists()), None)
    if token_file is None:
        raise RuntimeError("未找到 config/token.json，请在该文件中配置 zhituapi-plus token。")
    cfg = json.loads(token_file.read_text(encoding="utf-8-sig"))
    values = cfg.get("zhituapi-plus") or []
    if isinstance(values, str):
        values = [values]
    for value in values:
        token = str(value or "").strip()
        if not token:
            continue
        _ZHITU_PLUS_TOKEN = token.split("=", 1)[1].strip() if "=" in token else token
        return _ZHITU_PLUS_TOKEN
    raise RuntimeError("config/token.json 中没有可用的 zhituapi-plus token。")


def zhitu_plus_get(path: str, timeout: int = 12) -> Any:
    token = load_zhitu_plus_token()
    sep = "&" if "?" in path else "?"
    url = f"https://api.zhituapi.com/{path}{sep}token={urllib.parse.quote(token)}"
    return http_json(url, timeout=timeout)


def normalize_code(value: str) -> str:
    text = "".join(ch for ch in str(value).strip().upper() if ch.isalnum() or ch == ".")
    if "." in text:
        parts = text.split(".")
        text = parts[0] if parts[0].isdigit() else parts[-1]
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) != 6:
        raise ValueError(f"股票代码必须是 6 位数字，当前输入：{value}")
    return digits


def market_prefix(code: str) -> str:
    return "sh" if code.startswith("6") else "sz"


def code_with_exchange(code: str) -> str:
    return f"{code}.SH" if code.startswith("6") else f"{code}.SZ"


def secid(code: str) -> str:
    return ("1" if code.startswith("6") else "0") + "." + code


def now_china(override: str | None = None) -> datetime:
    if not override:
        return datetime.now(CHINA_TZ)
    text = override.strip().replace("T", " ")
    if len(text) == 10:
        text += " 14:50:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=CHINA_TZ)
    return dt.astimezone(CHINA_TZ)


def trading_day_blocker(dt: datetime) -> str | None:
    current = dt.date()
    if dt.weekday() >= 5:
        return "今天是周末，不是 A 股交易日。"
    for start, end, reason in A_SHARE_CLOSED_RANGES:
        if start <= current <= end:
            return reason
    return None


def trading_session_status(dt: datetime) -> tuple[bool, str]:
    day_blocker = trading_day_blocker(dt)
    if day_blocker:
        return False, day_blocker
    current = dt.time()
    for start, end, label in TRADING_WINDOWS:
        if start <= current <= end:
            return True, label
    return False, "当前不在 A 股交易时段内（09:15-11:30、13:00-15:00）。"


def preflight_or_exit(now_override: str | None = None) -> None:
    dt = now_china(now_override)
    ok, reason = trading_session_status(dt)
    if ok:
        print(f"交易时间检查通过：{dt.strftime('%Y-%m-%d %H:%M:%S')}，{reason}。")
        return
    print(f"拒绝启动：{dt.strftime('%Y-%m-%d %H:%M:%S')}，{reason}")
    print("为避免浪费 zhituapi-plus 请求次数，工具只在 A 股交易时段内运行。")
    raise SystemExit(2)


def next_sleep_seconds(args: argparse.Namespace, dt: datetime) -> int:
    phase, _note = session_phase(dt)
    if phase in {"open_sell", "tail_execute", "close_auction"}:
        return min(args.interval, CRITICAL_INTERVAL_SECONDS)
    return args.interval


def session_phase(dt: datetime) -> tuple[str, str]:
    t = dt.time()
    if dt.weekday() >= 5:
        return "closed", "非交易日或周末：只做查看，不产生买入触发。"
    if t < OPEN_AUCTION_START:
        return "pre_market", "盘前：只准备，不做尾盘隔夜买入。"
    if t < OPEN_SELL_START:
        return "open_auction", "集合竞价：观察开盘强弱，暂不按尾盘策略买入。"
    if OPEN_SELL_START <= t <= OPEN_SELL_END:
        return "open_sell", "T+1 开盘卖出窗口：优先处理已有持仓。"
    if t < BUY_PREP_START:
        return "intraday_watch", "盘中观察：买入信号还没有进入尾盘窗口。"
    if t < TAIL_EXEC_START:
        return "buy_prepare", "尾盘候选生成窗口：可以准备，但先不急着打单。"
    if TAIL_EXEC_START <= t <= TAIL_EXEC_END:
        return "tail_execute", "尾盘执行窗口：满足条件才提示可买/可卖。"
    if t < MARKET_CLOSE:
        return "close_auction", "收盘集合竞价附近：只允许确认性动作，避免追进无流动性队列。"
    return "post_close", "收盘后：不能再执行当日尾盘买入。"


_POOL_CACHE: dict[tuple[str, str, str], dict[str, Any]] = {}


def parse_float(value: Any, scale: float = 1.0) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number / scale


def pick_number(row: dict[str, Any], keys: tuple[str, ...], scale: float = 1.0) -> float | None:
    for key in keys:
        value = parse_float(row.get(key), scale=scale)
        if value is not None:
            return value
    return None


def pick_text(row: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", "-"):
            return str(value)
    return None


def normalize_zhitu_quote(code: str, data: Any) -> Quote | None:
    if isinstance(data, list):
        selected = None
        for item in data:
            if not isinstance(item, dict):
                continue
            raw_code = pick_text(item, ("code", "dm", "symbol", "stock_code", "股票代码", "代码"))
            if raw_code and normalize_code(raw_code) == code:
                selected = item
                break
        if selected is None and data and isinstance(data[0], dict):
            selected = data[0]
        data = selected
    if not isinstance(data, dict):
        return None
    current = pick_number(data, ("current", "price", "last", "now", "p", "c", "close", "最新价", "现价"))
    prev_close = pick_number(data, ("prev_close", "pre_close", "prevClose", "yc", "pc", "昨收", "昨收价"))
    pct = pick_number(data, ("pct", "change_pct", "zdf", "pc", "涨跌幅"))
    if pct is None and current is not None and prev_close:
        pct = (current / prev_close - 1.0) * 100.0
    amount = pick_number(data, ("amount", "成交额", "a", "cje"))
    volume = pick_number(data, ("volume", "v", "vol", "成交量"))
    avg_price = pick_number(data, ("avg", "average", "vwap", "jj", "均价", "平均价"))
    if avg_price is not None and avg_price <= 0:
        avg_price = None
    if avg_price is None and amount and volume and current:
        calculated = amount / (volume * 10_000.0 * 100.0)
        if 0 < calculated < current * 1.25:
            avg_price = calculated
    return Quote(
        code=code,
        name=pick_text(data, ("name", "n", "stock_name", "股票名称", "名称")) or code,
        current=current,
        avg_price=avg_price,
        open=pick_number(data, ("open", "o", "开盘", "今开")),
        high=pick_number(data, ("high", "h", "最高")),
        low=pick_number(data, ("low", "l", "最低")),
        prev_close=prev_close,
        pct=pct,
        turnover=pick_number(data, ("turnover", "换手率", "hs")),
        amount=amount,
        source="zhituapi-plus",
        raw_time=pick_text(data, ("time", "t", "datetime", "更新时间")),
    )


def fetch_zhitu_quote(code: str, timeout: int) -> Quote | None:
    for path in (f"hs/real/ssjy/{code}", f"hs/public/ssjymore?stock_codes={code}"):
        try:
            data = zhitu_plus_get(path, timeout=timeout)
        except Exception:
            data = None
        quote = normalize_zhitu_quote(code, data)
        if quote and quote.current is not None:
            quote.source = f"zhituapi-plus:{path.split('?')[0]}"
            return quote
    return None


def fetch_eastmoney_quote(code: str, timeout: int) -> Quote:
    fields = "f43,f44,f45,f46,f48,f57,f58,f60,f116,f117,f168,f169,f170"
    url = f"https://push2.eastmoney.com/api/qt/stock/get?secid={secid(code)}&fields={fields}"
    data = http_json(url, timeout=timeout)
    row = data.get("data") or {}

    def scaled(key: str) -> float | None:
        return parse_float(row.get(key), scale=100.0)

    current = scaled("f43")
    prev_close = scaled("f60")
    pct = parse_float(row.get("f170"), scale=100.0)
    if pct is None and current is not None and prev_close:
        pct = (current / prev_close - 1.0) * 100.0
    return Quote(
        code=code,
        name=str(row.get("f58") or code),
        current=current,
        avg_price=None,
        open=scaled("f46"),
        high=scaled("f44"),
        low=scaled("f45"),
        prev_close=prev_close,
        pct=pct,
        turnover=parse_float(row.get("f168"), scale=100.0),
        amount=parse_float(row.get("f48")),
        source="eastmoney:stock/get",
    )


def fetch_quote(code: str, timeout: int, api: str, sample: bool) -> Quote:
    if sample:
        return Quote(
            code=code,
            name="SAMPLE",
            current=10.72,
            avg_price=10.45,
            open=10.18,
            high=10.86,
            low=10.08,
            prev_close=10.0,
            pct=7.2,
            turnover=8.8,
            amount=620_000_000,
            source="sample",
            raw_time="14:52",
        )
    if api == "zhitu-plus":
        quote = fetch_zhitu_quote(code, timeout)
        if quote:
            return quote
        raise RuntimeError("该股票暂时无法通过 zhituapi-plus 获取实时行情。")
    return fetch_eastmoney_quote(code, timeout)


def normalize_tick_time(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 14:
        return f"{digits[8:10]}:{digits[10:12]}"
    if len(digits) >= 6:
        return f"{digits[-6:-4]}:{digits[-4:-2]}"
    if len(digits) == 4:
        return f"{digits[:2]}:{digits[2:]}"
    return text[:5]


def minute_sort_key(point: dict[str, Any]) -> tuple[int, int]:
    text = str(point.get("time") or "")
    parts = text.split(":", 1)
    if len(parts) != 2:
        return 0, 0
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return 0, 0


def normalize_tick_rows(data: Any) -> list[dict[str, Any]]:
    rows = data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else None)
    if not isinstance(rows, list):
        return []
    points: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        price = pick_number(row, ("price", "p", "current", "成交价", "价格"))
        volume = pick_number(row, ("volume", "v", "vol", "成交量", "手数"))
        amount = pick_number(row, ("amount", "a", "成交额"))
        if price is None:
            continue
        points.append(
            {
                "time": normalize_tick_time(pick_text(row, ("time", "t", "datetime", "成交时间"))),
                "price": price,
                "volume": volume or 0.0,
                "amount": amount or 0.0,
                "raw": row,
            }
        )
    points.sort(key=minute_sort_key)
    return points


def minute_stats_from_points(points: list[dict[str, Any]], source: str, upto: str | None = None) -> MinuteStats | None:
    if upto:
        cutoff = normalize_tick_time(upto)
        if cutoff:
            points = [point for point in points if str(point.get("time") or "") <= cutoff]
    if not points:
        return None
    latest = points[-1]
    total_amount = sum(float(item.get("amount") or 0.0) for item in points)
    total_volume = sum(float(item.get("volume") or 0.0) for item in points)
    vwap = total_amount / (total_volume * 100.0) if total_amount and total_volume else None
    back = points[max(0, len(points) - 11)]
    back_price = float(back.get("price") or 0)
    current = float(latest.get("price") or 0)
    change_10m = (current / back_price - 1.0) * 100.0 if back_price else None
    return MinuteStats(
        latest_time=latest.get("time"),
        current=current,
        vwap=vwap,
        day_high=max(float(item.get("price") or 0) for item in points),
        day_low=min(float(item.get("price") or 0) for item in points),
        last_10m_change_pct=change_10m,
        above_vwap=(current >= vwap) if vwap else None,
        below_open=None,
        source=source,
    )


def fetch_zhitu_minute(code: str, timeout: int) -> MinuteStats | None:
    try:
        data = zhitu_plus_get(f"hs/real/zbjy/{code}", timeout=timeout)
    except Exception:
        return None
    return minute_stats_from_points(normalize_tick_rows(data), "zhituapi-plus:hs/real/zbjy")


def fetch_tencent_minute(code: str, timeout: int, sample: bool) -> MinuteStats:
    if sample:
        return MinuteStats(
            latest_time="14:52",
            current=10.72,
            vwap=10.45,
            day_high=10.86,
            day_low=10.08,
            last_10m_change_pct=0.85,
            above_vwap=True,
            below_open=False,
            source="sample",
        )
    prefix = market_prefix(code) + code
    url = "https://web.ifzq.gtimg.cn/appstock/app/minute/query?" + urllib.parse.urlencode({"code": prefix})
    data = http_json(url, timeout=timeout)
    payload = (((data.get("data") or {}).get(prefix) or {}).get("data") or {})
    rows = payload.get("data") or []
    points: list[dict[str, float | str]] = []
    for line in rows:
        parts = str(line).split()
        if len(parts) < 4:
            continue
        stamp = parts[0]
        price = parse_float(parts[1])
        volume = parse_float(parts[2])
        amount = parse_float(parts[3])
        if price is None:
            continue
        points.append(
            {
                "time": f"{stamp[:2]}:{stamp[2:]}",
                "price": price,
                "volume": volume or 0.0,
                "amount": amount or 0.0,
            }
        )
    if not points:
        return MinuteStats(None, None, None, None, None, None, None, None, "tencent:minute-empty")
    latest = points[-1]
    amount = float(latest["amount"])
    volume = float(latest["volume"])
    vwap = amount / (volume * 100.0) if volume else None
    high = max(float(item["price"]) for item in points)
    low = min(float(item["price"]) for item in points)
    back = points[max(0, len(points) - 11)]
    back_price = float(back["price"])
    change_10m = (float(latest["price"]) / back_price - 1.0) * 100.0 if back_price else None
    return MinuteStats(
        latest_time=str(latest["time"]),
        current=float(latest["price"]),
        vwap=vwap,
        day_high=high,
        day_low=low,
        last_10m_change_pct=change_10m,
        above_vwap=(float(latest["price"]) >= vwap) if vwap else None,
        below_open=None,
        source="tencent:minute",
    )


def empty_minute_stats(source: str, quote: Quote) -> MinuteStats:
    return MinuteStats(
        latest_time=quote.raw_time,
        current=quote.current,
        vwap=quote.avg_price,
        day_high=quote.high,
        day_low=quote.low,
        last_10m_change_pct=None,
        above_vwap=(quote.current >= quote.avg_price) if quote.current is not None and quote.avg_price else None,
        below_open=(quote.current < quote.open) if quote.current is not None and quote.open is not None else None,
        source=source,
    )


def fetch_pool_members(date: str, code: str, timeout: int, api: str, sample: bool) -> dict[str, Any]:
    cache_key = (date, code, api)
    if cache_key in _POOL_CACHE:
        return {**_POOL_CACHE[cache_key], "source": str(_POOL_CACHE[cache_key].get("source") or "") + ":cache"}
    if sample:
        return {"qsgc": True, "ztgc": False, "zbgc": False, "dtgc": False, "source": "sample"}
    if api == "public":
        return {"qsgc": None, "ztgc": None, "zbgc": None, "dtgc": None, "source": "not_checked"}
    status: dict[str, Any] = {"source": "zhituapi-plus:pools"}
    for name in ("qsgc", "ztgc", "zbgc", "dtgc"):
        try:
            data = zhitu_plus_get(f"hs/pool/{name}/{date}", timeout=timeout)
        except Exception:
            data = None
        found = False
        for item in data or []:
            if not isinstance(item, dict):
                continue
            raw_code = pick_text(item, ("code", "dm", "symbol", "stock_code", "股票代码", "代码"))
            if raw_code:
                try:
                    if normalize_code(raw_code) == code:
                        found = True
                        break
                except ValueError:
                    continue
        status[name] = found
    _POOL_CACHE[cache_key] = dict(status)
    return status


def sim_cache_path(date_text: str, code: str, sample: bool = False) -> Path:
    suffix = "_sample" if sample else ""
    return SIM_CACHE_DIR / f"{date_text}_{code}{suffix}_snapshot.json"


def fetch_pool_members_raw(date_text: str, code: str, timeout: int) -> dict[str, Any]:
    status: dict[str, Any] = {"source": "zhituapi-plus:pools:snapshot"}
    for name in ("qsgc", "ztgc", "zbgc", "dtgc"):
        try:
            data = zhitu_plus_get(f"hs/pool/{name}/{date_text}", timeout=timeout)
        except Exception:
            data = None
        found = False
        for item in data or []:
            if not isinstance(item, dict):
                continue
            raw_code = pick_text(item, ("code", "dm", "symbol", "stock_code", "股票代码", "代码"))
            if raw_code:
                try:
                    if normalize_code(raw_code) == code:
                        found = True
                        break
                except ValueError:
                    continue
        status[name] = found
    return status


def create_sim_snapshot(code: str, date_text: str, timeout: int, force: bool = False) -> Path:
    path = sim_cache_path(date_text, code)
    if path.exists() and not force:
        return path
    SIM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    quote_payload = None
    quote_path = None
    for endpoint in (f"hs/real/ssjy/{code}", f"hs/public/ssjymore?stock_codes={code}"):
        try:
            quote_payload = zhitu_plus_get(endpoint, timeout=timeout)
            quote_path = endpoint
            break
        except Exception:
            quote_payload = None
    if quote_payload is None:
        raise RuntimeError("模拟快照创建失败：无法获取实时行情。")
    try:
        ticks_payload = zhitu_plus_get(f"hs/real/zbjy/{code}", timeout=timeout)
    except Exception:
        ticks_payload = []
    payload = {
        "created_at": now_china().isoformat(timespec="seconds"),
        "date": date_text,
        "code": code,
        "source": "zhituapi-plus:snapshot",
        "quote_endpoint": quote_path,
        "quote_raw": quote_payload,
        "ticks_raw": ticks_payload,
        "pools": fetch_pool_members_raw(date_text, code, timeout),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def create_sample_sim_snapshot(code: str, date_text: str, force: bool = False) -> Path:
    path = sim_cache_path(date_text, code, sample=True)
    if path.exists() and not force:
        return path
    SIM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ticks = []
    base = 10.0
    for idx, hhmm in enumerate(("09:15", "09:30", "10:00", "10:30", "11:00", "13:00", "13:30", "14:00", "14:30", "14:52", "15:00")):
        price = round(base * (1.01 + idx * 0.006), 2)
        volume = 1000 + idx * 350
        ticks.append({"t": hhmm.replace(":", "") + "00", "p": price, "v": volume, "a": price * volume * 100})
    payload = {
        "created_at": now_china().isoformat(timespec="seconds"),
        "date": date_text,
        "code": code,
        "source": "sample:snapshot",
        "quote_endpoint": "sample",
        "quote_raw": {
            "t": f"{date_text} 15:00:00",
            "p": ticks[-1]["p"],
            "pc": (ticks[-1]["p"] / base - 1.0) * 100.0,
            "v": 9.2,
            "cje": 620_000_000,
            "hs": 8.8,
            "h": max(item["p"] for item in ticks),
            "l": min(item["p"] for item in ticks),
            "o": ticks[1]["p"],
            "yc": base,
        },
        "ticks_raw": ticks,
        "pools": {"qsgc": True, "ztgc": False, "zbgc": False, "dtgc": False, "source": "sample:snapshot"},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_sim_snapshot(args: argparse.Namespace, code: str, dt: datetime) -> dict[str, Any]:
    date_text = args.date or dt.strftime("%Y-%m-%d")
    path = sim_cache_path(date_text, code, sample=args.sample)
    if not path.exists() or args.sim_refresh:
        if args.sample:
            print(f"模拟环境：正在创建样例快照 {date_text} {code}，不会请求 API。")
            path = create_sample_sim_snapshot(code, date_text, force=args.sim_refresh)
        else:
            print(f"模拟环境：正在创建本地快照 {date_text} {code}，本次会请求一次 API。")
            path = create_sim_snapshot(code, date_text, args.timeout, force=args.sim_refresh)
    else:
        print(f"模拟环境：读取本地快照 {path}，不请求 API。")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["_path"] = str(path)
    return data


def snapshot_quote_at(snapshot: dict[str, Any], code: str, upto: str | None) -> Quote:
    quote = normalize_zhitu_quote(code, snapshot.get("quote_raw"))
    if quote is None:
        raise RuntimeError("模拟快照中没有可解析的行情数据。")
    points = normalize_tick_rows(snapshot.get("ticks_raw"))
    if points:
        stats = minute_stats_from_points(points, "sim-cache:ticks", upto=upto)
        if stats and stats.current:
            quote.current = stats.current
            quote.high = stats.day_high
            quote.low = stats.day_low
            quote.avg_price = stats.vwap or quote.avg_price
            if quote.prev_close:
                quote.pct = (quote.current / quote.prev_close - 1.0) * 100.0
    quote.source = "sim-cache:quote"
    return quote


def snapshot_minute_at(snapshot: dict[str, Any], code: str, quote: Quote, upto: str | None) -> MinuteStats:
    points = normalize_tick_rows(snapshot.get("ticks_raw"))
    minute = minute_stats_from_points(points, "sim-cache:ticks", upto=upto)
    if minute is None:
        minute = empty_minute_stats("sim-cache:minute-unavailable", quote)
    if minute.vwap is None and quote.avg_price is not None:
        minute.vwap = quote.avg_price
    if minute.below_open is None and quote.open is not None and minute.current is not None:
        minute.below_open = minute.current < quote.open
    return minute


def load_market_grade(date: str, code: str) -> dict[str, Any]:
    path = WORKSPACE / "outputs" / "debug_outputs" / f"{date}_tail_close_market_grade.json"
    if not path.exists():
        return {"path": str(path), "exists": False}
    payload = json.loads(path.read_text(encoding="utf-8"))
    candidates = payload.get("candidates") or []
    matched = None
    for item in candidates:
        if str(item.get("code") or "").zfill(6) == code:
            matched = item
            break
    return {
        "path": str(path),
        "exists": True,
        "market_gate": payload.get("market_gate") or {},
        "candidate": matched,
        "generated_at": payload.get("generated_at"),
    }


def update_market_grade(date: str) -> dict[str, Any]:
    script = ROOT / ".codex" / "skill" / "current" / "tail-close-overnight-strategy" / "scripts" / "update_tail_close_market.py"
    spec = importlib.util.spec_from_file_location("tail_close_update_market_for_monitor", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load update script: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.update_market(date)


def limit_rate(code: str, name: str) -> float:
    text = name.upper()
    if "ST" in text or "*ST" in text:
        return 0.05
    if code.startswith(("300", "301", "688")):
        return 0.20
    return 0.10


def round_price(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value + 1e-9, 2)


def limit_prices(code: str, name: str, prev_close: float | None) -> tuple[float | None, float | None]:
    if prev_close is None:
        return None, None
    rate = limit_rate(code, name)
    return round_price(prev_close * (1 + rate)), round_price(prev_close * (1 - rate))


def pct_fmt(value: float | None) -> str:
    return "--" if value is None else f"{value:+.2f}%"


def price_fmt(value: float | None) -> str:
    return "--" if value is None else f"{value:.2f}"


def amount_yi(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value / 100_000_000:.2f}亿"


def is_excluded_board(code: str) -> bool:
    return code.startswith(("300", "301", "688", "8", "4"))


def near_limit_up(quote: Quote, limit_up: float | None) -> bool:
    if quote.current is None:
        return False
    if limit_up is not None and quote.current >= limit_up * 0.995:
        return True
    return quote.pct is not None and quote.pct >= 9.7 and not quote.code.startswith(("300", "301", "688"))


def grade_candidate_pass(grade: dict[str, Any]) -> tuple[bool | None, list[str], bool]:
    if not grade.get("exists"):
        return None, ["未找到当天模型分级文件，仅按单票实时监控规则判断。"], False
    gate = grade.get("market_gate") or {}
    candidate = grade.get("candidate")
    warnings: list[str] = []
    if gate.get("state") == "avoid":
        return False, ["市场门控为 avoid，尾盘隔夜法不开新仓。"], True
    if gate.get("state") == "neutral":
        warnings.append("市场门控为 neutral，当前推广节点原则上谨慎或不开新仓。")
    if not candidate:
        return False, warnings + ["该股不在当天模型候选分级列表中。"], False
    if candidate.get("grade") not in KEY_WATCH_LABELS:
        return False, warnings + [f"模型等级不是重点关注：{candidate.get('grade')}。"], False
    if not bool(candidate.get("executable", True)):
        return False, warnings + ["模型标记不可执行，常见原因是涨停/无现实成交。"], False
    if not bool(candidate.get("final_setup", False)):
        return False, warnings + [f"模型 final_setup 未通过：{candidate.get('final_setup_reject_reason') or 'unknown'}。"], False
    if float(candidate.get("buy_factor") or 0) < 0.80:
        return False, warnings + [f"buy_factor 低于 0.80：{candidate.get('buy_factor')}。"], False
    return True, warnings, False


def buy_decision(
    dt: datetime,
    quote: Quote,
    minute: MinuteStats,
    pools: dict[str, Any],
    grade: dict[str, Any],
    strict_model: bool,
) -> dict[str, Any]:
    phase, phase_note = session_phase(dt)
    limit_up, limit_down = limit_prices(quote.code, quote.name, quote.prev_close)
    blockers: list[str] = []
    warnings: list[str] = []

    if is_excluded_board(quote.code):
        blockers.append("该代码属于当前策略排除板块（300/301/688/北交等），不做尾盘隔夜买入。")
    if "ST" in quote.name.upper():
        blockers.append("ST / *ST 名称风险，策略禁止买入。")
    if pools.get("qsgc") is False:
        blockers.append("未进入知兔强势股池 qsgc。")
    if pools.get("qsgc") is None:
        warnings.append("强势股池状态未确认，买入信号降级。")
    if pools.get("ztgc") is True or pools.get("zbgc") is True:
        blockers.append("属于涨停池/炸板池，尾盘隔夜买入不追无现实成交或炸板风险。")
    if pools.get("dtgc") is True:
        blockers.append("属于跌停池，禁止买入。")
    if quote.pct is None:
        blockers.append("缺少实时涨跌幅，不能确认尾盘买入条件。")
    elif not (5.2 <= quote.pct <= 9.35):
        blockers.append(f"实时涨幅 {quote.pct:.2f}% 不在当前核心买入区间 5.2%-9.35%。")
    if quote.turnover is not None and not (4.5 <= quote.turnover <= 16.5):
        blockers.append(f"换手率 {quote.turnover:.2f}% 不在当前核心区间 4.5%-16.5%。")
    elif quote.turnover is None:
        warnings.append("实时换手率缺失，无法完整验证量能条件。")
    if near_limit_up(quote, limit_up):
        blockers.append("价格接近/触及涨停，可能没有现实成交，不提示尾盘买入。")
    if minute.vwap is None or minute.current is None:
        warnings.append("分时均价/VWAP 缺失，无法确认尾盘承接。")
    elif minute.current < minute.vwap:
        blockers.append(f"当前价 {minute.current:.2f} 跌破 VWAP {minute.vwap:.2f}，尾盘承接不足。")
    if minute.last_10m_change_pct is not None and minute.last_10m_change_pct <= -1.2:
        blockers.append(f"近 10 分钟走弱 {minute.last_10m_change_pct:.2f}%，取消尾盘买入提示。")

    model_pass, model_notes, hard_model_block = grade_candidate_pass(grade)
    if hard_model_block:
        blockers.extend(model_notes)
    elif strict_model and model_pass is not True:
        blockers.extend(model_notes)
    else:
        warnings.extend(model_notes)

    if phase not in {"buy_prepare", "tail_execute", "close_auction"}:
        action = "WAIT_BUY_WINDOW"
        message = "未到 14:30 后的尾盘策略窗口，只监控不提示买入。"
    elif blockers:
        action = "NO_BUY"
        message = "存在阻断条件，不买。"
    elif phase == "buy_prepare":
        action = "PREPARE_BUY"
        message = "可列入尾盘观察，等 14:50 后再次确认。"
    elif phase == "tail_execute":
        action = "BUY_TRIGGER"
        message = "尾盘隔夜法买入提示触发：按计划仓位与限价纪律执行。"
    else:
        action = "CAUTION_CLOSE_AUCTION"
        message = "接近收盘集合竞价，仅在仍可成交且滑点可控时考虑。"

    return {
        "mode": "buy_monitor",
        "mode_zh": MODE_ZH["buy_monitor"],
        "phase": phase,
        "phase_zh": PHASE_ZH.get(phase, phase),
        "phase_note": phase_note,
        "action": action,
        "action_zh": ACTION_ZH.get(action, action),
        "message": message,
        "blockers": blockers,
        "warnings": warnings,
        "model_rule": PROMOTED_RULE,
        "model_candidate": grade.get("candidate"),
        "market_gate": grade.get("market_gate"),
        "limit_up": limit_up,
        "limit_down": limit_down,
        "sleeves": [
            {
                "sleeve": "conservative",
                "sleeve_zh": SLEEVE_ZH["conservative"],
                "target_equity_pct": 55,
                "sell_rule": "T+1 open sell unless limit-up hold",
                "sell_rule_zh": SELL_RULE_ZH["T+1 open sell unless limit-up hold"],
            },
            {
                "sleeve": "aggressive",
                "sleeve_zh": SLEEVE_ZH["aggressive"],
                "target_equity_pct": 45,
                "sell_rule": "sell open if open > buy_close; otherwise tail sell unless risk guard",
                "sell_rule_zh": SELL_RULE_ZH["sell open if open > buy_close; otherwise tail sell unless risk guard"],
            },
        ],
    }


def sell_decision(
    dt: datetime,
    quote: Quote,
    minute: MinuteStats,
    sleeve: str,
    buy_close: float | None,
) -> dict[str, Any]:
    phase, phase_note = session_phase(dt)
    limit_up, limit_down = limit_prices(quote.code, quote.name, quote.prev_close)
    limit_up_locked = near_limit_up(quote, limit_up)
    limit_down_locked = quote.current is not None and limit_down is not None and quote.current <= limit_down * 1.005
    loss_from_buy = (quote.current / buy_close - 1.0) * 100.0 if quote.current is not None and buy_close else None
    open_gap = (quote.open / buy_close - 1.0) * 100.0 if quote.open is not None and buy_close else None

    results: list[dict[str, Any]] = []
    target_sleeves = ["conservative", "aggressive"] if sleeve == "both" else [sleeve]

    for item in target_sleeves:
        blockers: list[str] = []
        warnings: list[str] = []
        if limit_up_locked:
            results.append(
                {
                    "sleeve": item,
                    "sleeve_zh": SLEEVE_ZH.get(item, item),
                    "action": "HOLD_LIMIT_UP",
                    "action_zh": ACTION_ZH["HOLD_LIMIT_UP"],
                    "message": "接近/触及涨停，按涨停锁仓例外处理，不在开盘机械卖出。",
                    "blockers": blockers,
                    "warnings": warnings,
                }
            )
            continue
        if limit_down_locked:
            results.append(
                {
                    "sleeve": item,
                    "sleeve_zh": SLEEVE_ZH.get(item, item),
                    "action": "SELL_QUEUE_LIMIT_DOWN",
                    "action_zh": ACTION_ZH["SELL_QUEUE_LIMIT_DOWN"],
                    "message": "接近/触及跌停，按券商可成交性挂卖，不加仓。",
                    "blockers": blockers,
                    "warnings": warnings,
                }
            )
            continue
        if item == "conservative":
            if phase in {"open_sell", "intraday_watch", "buy_prepare", "tail_execute", "close_auction"}:
                action = "SELL_CONSERVATIVE_NOW" if phase != "open_sell" else "SELL_CONSERVATIVE_OPEN"
                message = "保守单纪律：T+1 开盘卖出；若已错过 09:30-09:35，仍以退出为主。"
            elif phase == "open_auction":
                action = "PREPARE_OPEN_SELL"
                message = "保守单准备 09:30-09:35 卖出。"
            else:
                action = "WAIT_OPEN_SELL"
                message = "等待 T+1 开盘卖出窗口。"
            results.append(
                {
                    "sleeve": item,
                    "sleeve_zh": SLEEVE_ZH.get(item, item),
                    "action": action,
                    "action_zh": ACTION_ZH.get(action, action),
                    "message": message,
                    "blockers": blockers,
                    "warnings": warnings,
                }
            )
            continue

        if buy_close is None:
            results.append(
                {
                    "sleeve": item,
                    "sleeve_zh": SLEEVE_ZH.get(item, item),
                    "action": "NEED_BUY_CLOSE",
                    "action_zh": ACTION_ZH["NEED_BUY_CLOSE"],
                    "message": "激进单必须输入 T 日买入收盘参考价，才能判断开盘卖还是尾盘卖。",
                    "blockers": ["缺少 --buy-close"],
                    "warnings": warnings,
                }
            )
            continue

        if open_gap is None:
            warnings.append("缺少今日开盘价，暂按盘中风险监控，不做开盘规则判断。")
        if open_gap is not None and open_gap > 0:
            if phase == "open_sell":
                action = "SELL_AGGRESSIVE_OPEN"
                message = f"激进单高开 {open_gap:.2f}%，按规则 09:30-09:35 卖出。"
            elif phase in {"intraday_watch", "buy_prepare", "tail_execute", "close_auction"}:
                action = "SELL_AGGRESSIVE_NOW_LATE"
                message = f"激进单早盘高开 {open_gap:.2f}% 本应卖出，若仍持有，优先退出。"
            else:
                action = "PREPARE_AGGRESSIVE_OPEN_SELL"
                message = f"激进单预计高开 {open_gap:.2f}%，准备开盘卖。"
            results.append(
                {
                    "sleeve": item,
                    "sleeve_zh": SLEEVE_ZH.get(item, item),
                    "action": action,
                    "action_zh": ACTION_ZH.get(action, action),
                    "message": message,
                    "blockers": blockers,
                    "warnings": warnings,
                }
            )
            continue

        if phase in {"tail_execute", "close_auction"}:
            action = "SELL_AGGRESSIVE_TAIL"
            message = "激进单平开/低开后持有到尾盘，当前进入 14:50-14:56:30 卖出窗口。"
        elif phase in {"open_auction", "open_sell"}:
            action = "HOLD_AGGRESSIVE_GAP_LE0"
            message = "激进单平开/低开，暂不在开盘卖，进入盘中风控观察。"
        elif phase in {"intraday_watch", "buy_prepare"}:
            risk_hit = False
            if loss_from_buy is not None and loss_from_buy <= -5.0:
                risk_hit = True
                message = f"激进单亏损 {loss_from_buy:.2f}% 达到硬风控，立即卖出。"
            elif (
                loss_from_buy is not None
                and loss_from_buy <= -3.0
                and minute.vwap is not None
                and quote.current is not None
                and quote.open is not None
                and quote.current < minute.vwap
                and quote.current < quote.open
            ):
                risk_hit = True
                message = f"激进单亏损 {loss_from_buy:.2f}%，且低于开盘价/VWAP，触发盘中失败保护。"
            else:
                message = "激进单平开/低开后继续持有，等 14:50-14:56:30 尾盘卖出；若跌破风控再提前卖。"
            action = "SELL_AGGRESSIVE_RISK_STOP" if risk_hit else "HOLD_TO_TAIL_SELL"
        else:
            action = "WAIT_SELL_WINDOW"
            message = "当前不在有效卖出窗口，等待下一次检查。"
        results.append(
            {
                "sleeve": item,
                "sleeve_zh": SLEEVE_ZH.get(item, item),
                "action": action,
                "action_zh": ACTION_ZH.get(action, action),
                "message": message,
                "blockers": blockers,
                "warnings": warnings,
            }
        )

    return {
        "mode": "sell_monitor",
        "mode_zh": MODE_ZH["sell_monitor"],
        "phase": phase,
        "phase_zh": PHASE_ZH.get(phase, phase),
        "phase_note": phase_note,
        "buy_close": buy_close,
        "open_gap_pct": open_gap,
        "loss_from_buy_pct": loss_from_buy,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "signals": results,
    }


def build_snapshot(
    args: argparse.Namespace,
    code: str,
    dt: datetime,
) -> dict[str, Any]:
    date = args.date or dt.strftime("%Y-%m-%d")
    sim_snapshot = None
    if args.sim:
        sim_snapshot = load_sim_snapshot(args, code, dt)
        quote = snapshot_quote_at(sim_snapshot, code, dt.strftime("%H:%M"))
        minute = snapshot_minute_at(sim_snapshot, code, quote, dt.strftime("%H:%M"))
    else:
        quote = fetch_quote(code, args.timeout, args.api, args.sample)
        if args.api == "zhitu-plus" and not args.sample:
            minute = fetch_zhitu_minute(code, args.timeout) or empty_minute_stats("zhituapi-plus:minute-unavailable", quote)
        else:
            minute = fetch_tencent_minute(code, args.timeout, args.sample)
    if minute.vwap is None and quote.avg_price is not None:
        minute.vwap = quote.avg_price
    if minute.below_open is None and quote.open is not None and minute.current is not None:
        minute.below_open = minute.current < quote.open
    if args.sim and sim_snapshot is not None:
        grade = load_market_grade(date, code)
        pools = sim_snapshot.get("pools") or {"qsgc": None, "ztgc": None, "zbgc": None, "dtgc": None, "source": "sim-cache:missing"}
    else:
        if args.update_market_grade and not args.sample:
            try:
                update_market_grade(date)
            except Exception as exc:
                grade = {"exists": False, "update_error": repr(exc)}
            else:
                grade = load_market_grade(date, code)
        else:
            grade = load_market_grade(date, code)
        pools = fetch_pool_members(date, code, args.timeout, args.api, args.sample)
    holding = args.buy_close is not None or args.sleeve in {"conservative", "aggressive", "both"}
    if holding:
        decision = sell_decision(dt, quote, minute, args.sleeve if args.sleeve != "auto" else "both", args.buy_close)
    else:
        decision = buy_decision(dt, quote, minute, pools, grade, args.strict_model)
    result = {
        "generated_at": dt.isoformat(timespec="seconds"),
        "date": date,
        "code": code,
        "quote": asdict(quote),
        "minute": asdict(minute),
        "pools": pools,
        "market_grade": grade,
        "decision": decision,
        "data_note": "本工具只做买卖点提示和风控提醒，不会向券商下单。",
    }
    if sim_snapshot is not None:
        result["sim_snapshot"] = {
            "path": sim_snapshot.get("_path"),
            "created_at": sim_snapshot.get("created_at"),
            "source": sim_snapshot.get("source"),
        }
    return result


def buy_verdict(action: str) -> tuple[str, str]:
    if action == "BUY_TRIGGER":
        return "买", ">>> 买 <<<"
    if action == "PREPARE_BUY":
        return "不买", ">>> 不买：等待 14:50 后复核 <<<"
    if action == "CAUTION_CLOSE_AUCTION":
        return "不买", ">>> 不买：集合竞价只做谨慎确认 <<<"
    return "不买", ">>> 不买 <<<"


def sell_verdict(action: str) -> tuple[str, str]:
    sell_actions = {
        "SELL_QUEUE_LIMIT_DOWN",
        "SELL_CONSERVATIVE_OPEN",
        "SELL_CONSERVATIVE_NOW",
        "SELL_AGGRESSIVE_OPEN",
        "SELL_AGGRESSIVE_NOW_LATE",
        "SELL_AGGRESSIVE_TAIL",
        "SELL_AGGRESSIVE_RISK_STOP",
    }
    if action in sell_actions:
        return "卖", ">>> 卖 <<<"
    if action in {"PREPARE_OPEN_SELL", "PREPARE_AGGRESSIVE_OPEN_SELL"}:
        return "不卖", ">>> 不卖：准备卖出窗口 <<<"
    return "不卖", ">>> 不卖 <<<"


def compact_signature(snapshot: dict[str, Any]) -> dict[str, Any]:
    decision = snapshot["decision"]
    quote = snapshot["quote"]
    minute = snapshot["minute"]
    if decision["mode"] == "buy_monitor":
        return {
            "phase": decision.get("phase"),
            "action": decision.get("action"),
            "blockers": tuple(decision.get("blockers") or []),
            "warnings": tuple(decision.get("warnings") or []),
            "pct": quote.get("pct"),
            "current": quote.get("current"),
            "vwap": minute.get("vwap"),
            "last_10m": minute.get("last_10m_change_pct"),
        }
    return {
        "phase": decision.get("phase"),
        "signals": tuple(
            (
                signal.get("sleeve"),
                signal.get("action"),
                tuple(signal.get("blockers") or []),
                tuple(signal.get("warnings") or []),
            )
            for signal in decision.get("signals") or []
        ),
        "pct": quote.get("pct"),
        "current": quote.get("current"),
        "vwap": minute.get("vwap"),
        "last_10m": minute.get("last_10m_change_pct"),
    }


def render_change_note(snapshot: dict[str, Any], previous: dict[str, Any] | None) -> str:
    current = compact_signature(snapshot)
    if previous is None:
        return "变化：首次快照。"
    changes: list[str] = []
    for key, label in (("phase", "阶段"), ("action", "动作"), ("signals", "卖出信号")):
        if key in current and current.get(key) != previous.get(key):
            changes.append(f"{label}已变化")
    price = current.get("current")
    previous_price = previous.get("current")
    if price != previous_price:
        changes.append(f"现价 {price_fmt(previous_price)} -> {price_fmt(price)}")
    pct = current.get("pct")
    previous_pct = previous.get("pct")
    if pct != previous_pct:
        changes.append(f"涨跌幅 {pct_fmt(previous_pct)} -> {pct_fmt(pct)}")
    return "变化：" + ("；".join(changes) if changes else "状态未变，仅刷新行情。")


def short_items(items: list[str] | tuple[str, ...], limit: int = 3) -> list[str]:
    values = [str(item) for item in items if item]
    if len(values) <= limit:
        return values
    return values[:limit] + [f"其余 {len(values) - limit} 条见日志"]


def render_compact(snapshot: dict[str, Any], previous: dict[str, Any] | None = None) -> str:
    quote = snapshot["quote"]
    minute = snapshot["minute"]
    decision = snapshot["decision"]
    lines = [
        "=" * 64,
        f"{snapshot['generated_at']}  {quote['name']}({snapshot['code']})  {decision.get('mode_zh', decision['mode'])}",
    ]

    if decision["mode"] == "buy_monitor":
        verdict, banner = buy_verdict(decision.get("action", ""))
        lines.append(banner)
        lines.append(f"动作：{decision.get('action_zh', decision['action'])}。{decision['message']}")
        candidate = decision.get("model_candidate") or {}
        if candidate:
            lines.append(
                f"模型：因子 {candidate.get('buy_factor')}｜等级 {candidate.get('grade')}｜形态 {candidate.get('final_setup')}"
            )
        lines.append("仓位：保守单 55%｜激进单 45%｜同票分两笔记录。")
        blockers = decision.get("blockers") or []
        warnings = decision.get("warnings") or []
        if blockers:
            lines.append(f"核心阻断（{len(blockers)}）：")
            for item in short_items(blockers):
                lines.append(f"- {item}")
        elif verdict == "买":
            lines.append("核心阻断：无。")
        if warnings:
            lines.append(f"提示（{len(warnings)}）：")
            for item in short_items(warnings, limit=2):
                lines.append(f"- {item}")
    else:
        lines.append(
            f"买入参考价 {price_fmt(decision.get('buy_close'))}｜开盘偏离 {pct_fmt(decision.get('open_gap_pct'))}｜"
            f"当前相对买入 {pct_fmt(decision.get('loss_from_buy_pct'))}"
        )
        for signal in decision.get("signals") or []:
            _, banner = sell_verdict(signal.get("action", ""))
            lines.append(f"{banner}  {signal.get('sleeve_zh', signal['sleeve'])}")
            lines.append(f"动作：{signal.get('action_zh', signal['action'])}。{signal['message']}")
            blockers = signal.get("blockers") or []
            warnings = signal.get("warnings") or []
            if blockers:
                lines.append(f"核心阻断（{len(blockers)}）：")
                for item in short_items(blockers):
                    lines.append(f"- {item}")
            if warnings:
                lines.append(f"提示（{len(warnings)}）：")
                for item in short_items(warnings, limit=2):
                    lines.append(f"- {item}")

    lines.extend(
        [
            "-" * 64,
            f"现价 {price_fmt(quote['current'])}｜涨跌幅 {pct_fmt(quote['pct'])}｜今开 {price_fmt(quote['open'])}｜昨收 {price_fmt(quote['prev_close'])}｜成交额 {amount_yi(quote['amount'])}",
            f"VWAP {price_fmt(minute['vwap'])}｜分时 {minute['latest_time'] or '--'}｜近10分钟 {pct_fmt(minute['last_10m_change_pct'])}",
            f"阶段：{decision['phase_note']}",
            render_change_note(snapshot, previous),
            "完整明细已写入 workspace/outputs/tools/tail_close_monitor/*.jsonl",
        ]
    )
    sim_info = snapshot.get("sim_snapshot")
    if sim_info:
        lines.append(f"模拟快照：{sim_info.get('path')}")
    return "\n".join(lines)


def clear_console() -> None:
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def render(snapshot: dict[str, Any]) -> str:
    quote = snapshot["quote"]
    minute = snapshot["minute"]
    decision = snapshot["decision"]
    lines = [
        "=" * 72,
        f"{snapshot['generated_at']}  {quote['name']}({snapshot['code']})",
        f"现价 {price_fmt(quote['current'])}  涨跌幅 {pct_fmt(quote['pct'])}  今开 {price_fmt(quote['open'])}  昨收 {price_fmt(quote['prev_close'])}  成交额 {amount_yi(quote['amount'])}",
        f"VWAP {price_fmt(minute['vwap'])}  分时 {minute['latest_time'] or '--'}  近10分钟 {pct_fmt(minute['last_10m_change_pct'])}  数据源 {quote['source']} + {minute['source']}",
        f"阶段：{decision['phase_note']}",
    ]
    sim_info = snapshot.get("sim_snapshot")
    if sim_info:
        lines.append(f"模拟快照：{sim_info.get('path')}，创建时间 {sim_info.get('created_at')}")
    if decision["mode"] == "buy_monitor":
        lines.append(f"动作 {decision.get('action_zh', decision['action'])}：{decision['message']}")
        candidate = decision.get("model_candidate")
        if candidate:
            lines.append(
                f"模型候选 买入因子={candidate.get('buy_factor')} 等级={candidate.get('grade')} "
                f"最终形态通过={candidate.get('final_setup')}"
            )
        lines.append("策略仓位提示：保守单 55%，激进单 45%；同票可分两笔概念单记录。")
        for blocker in decision.get("blockers") or []:
            lines.append(f"[阻断] {blocker}")
        for warning in decision.get("warnings") or []:
            lines.append(f"[提示] {warning}")
    else:
        lines.append(
            f"买入参考价 {price_fmt(decision.get('buy_close'))}  开盘偏离 {pct_fmt(decision.get('open_gap_pct'))}  "
            f"当前相对买入 {pct_fmt(decision.get('loss_from_buy_pct'))}"
        )
        for signal in decision.get("signals") or []:
            lines.append(
                f"动作 {signal.get('sleeve_zh', signal['sleeve'])} / "
                f"{signal.get('action_zh', signal['action'])}：{signal['message']}"
            )
            for blocker in signal.get("blockers") or []:
                lines.append(f"[阻断] {blocker}")
            for warning in signal.get("warnings") or []:
                lines.append(f"[提示] {warning}")
    return "\n".join(lines)


def write_log(snapshot: dict[str, Any]) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{snapshot['date']}_{snapshot['code']}_tail_close_monitor.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="尾盘隔夜法实时买卖点监控工具。", add_help=False)
    parser.add_argument("-h", "--help", action="help", help="显示帮助并退出。")
    parser.add_argument("--wizard", action="store_true", help="启动中文交互向导。")
    parser.add_argument("--launcher", action="store_true", help="启动 bat 菜单入口。")
    parser.add_argument("--preflight", action="store_true", help="只检查当前是否允许运行，不请求行情 API。")
    parser.add_argument("--code", required=False, help="6 位 A 股股票代码，例如 002046")
    parser.add_argument("--date", default=None, help="用于强势股池和模型分级查询的交易日，格式 YYYY-MM-DD；默认当天。")
    parser.add_argument("--now", default=None, help="测试时覆盖当前北京时间，例如 2026-05-29T14:52:00")
    parser.add_argument("--api", choices=("zhitu-plus", "public"), default="zhitu-plus", help="实时行情数据源，默认 zhituapi-plus。")
    parser.add_argument("--timeout", type=int, default=12, help="接口超时时间，单位秒。")
    parser.add_argument("--loop", action="store_true", help="持续循环监控，按 Ctrl+C 停止。")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_SECONDS, help="循环监控间隔，单位秒；默认 1 秒，关键买卖窗口自动压到 0.5 秒。")
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于其他程序读取。")
    parser.add_argument("--verbose", action="store_true", help="输出完整逐条明细；默认使用实盘压缩看板。")
    parser.add_argument("--sample", action="store_true", help="使用离线样例数据做冒烟测试。")
    parser.add_argument("--sim", action="store_true", help="使用本地模拟快照回放，不连续请求实时 API。")
    parser.add_argument("--sim-refresh", action="store_true", help="强制重新创建模拟快照。")
    parser.add_argument("--strict-model", action="store_true", help="买入时强制要求已有模型分级文件确认。")
    parser.add_argument("--update-market-grade", action="store_true", help="检查前先运行全市场尾盘分级更新。")
    parser.add_argument("--sleeve", choices=("auto", "conservative", "aggressive", "both"), default="auto")
    parser.add_argument("--buy-close", type=float, default=None, help="T 日买入收盘参考价，用于 T+1 卖出判断。")
    parser.add_argument("--once", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.preflight:
        return args
    if not args.launcher and not args.wizard and not args.code:
        parser.error("必须提供 --code，或使用 --wizard/--launcher 启动交互向导。")
    return args


def wizard_args(defaults: argparse.Namespace) -> argparse.Namespace:
    print()
    print("尾盘隔夜法实时监控工具")
    print()
    code = input("请输入股票代码，例如 002046：").strip()
    if not code:
        raise SystemExit("必须输入股票代码。")
    print()
    print("模式：")
    print("  1. 买入监控")
    print("  2. 卖出监控 - 保守单")
    print("  3. 卖出监控 - 激进单")
    print("  4. 卖出监控 - 双单")
    mode = input("请选择 1/2/3/4 [默认 1]：").strip() or "1"
    sleeve = "auto"
    buy_close = None
    if mode == "2":
        sleeve = "conservative"
    elif mode == "3":
        sleeve = "aggressive"
    elif mode == "4":
        sleeve = "both"
    elif mode != "1":
        raise SystemExit("模式只能输入 1、2、3、4。")
    if sleeve != "auto":
        text = input("请输入 T 日买入收盘参考价：").strip()
        if not text:
            raise SystemExit("卖出监控必须输入买入参考价。")
        try:
            buy_close = float(text)
        except ValueError as exc:
            raise SystemExit(f"买入参考价必须是数字，当前输入：{text}") from exc
    print()
    print("开始监控。按 Ctrl+C 停止。")
    print()
    return argparse.Namespace(
        code=code,
        date=defaults.date,
        now=defaults.now,
        api=defaults.api,
        timeout=defaults.timeout,
        loop=not defaults.once,
        interval=defaults.interval,
        json=defaults.json,
        verbose=defaults.verbose,
        sample=defaults.sample,
        sim=defaults.sim,
        sim_refresh=defaults.sim_refresh,
        strict_model=defaults.strict_model,
        update_market_grade=defaults.update_market_grade,
        sleeve=sleeve,
        buy_close=buy_close,
        wizard=True,
        once=defaults.once,
    )


def launcher_args(defaults: argparse.Namespace) -> argparse.Namespace:
    print()
    print("尾盘隔夜法实时监控工具")
    print()
    print("运行环境：")
    print("  1. 实盘监控（交易时间内运行，会请求实时 API）")
    print("  2. 模拟回放（读取本地快照；没有快照时只抓取一次）")
    env_mode = input("请选择 1/2 [默认 1]：").strip() or "1"
    if env_mode not in {"1", "2"}:
        raise SystemExit("运行环境只能输入 1 或 2。")
    if env_mode == "1":
        preflight_or_exit(defaults.now)
        defaults.sim = False
        defaults.loop = True
    else:
        defaults.sim = True
        defaults.loop = False
        print()
        print("模拟回放不会做交易时间门禁。")
        print("首次运行会创建本地快照；后续重复测试默认只读本地快照，不请求 API。")
        refresh = input("是否重新抓取快照？输入 y 强制刷新 [默认 n]：").strip().lower()
        defaults.sim_refresh = refresh in {"y", "yes", "1"}
        date_text = input("请输入模拟日期 YYYY-MM-DD [默认今天]：").strip()
        if date_text:
            defaults.date = date_text
        time_text = input("请输入模拟时间 HH:MM [默认 14:52]：").strip() or "14:52"
        sim_date = defaults.date or now_china(defaults.now).strftime("%Y-%m-%d")
        defaults.now = f"{sim_date}T{time_text}:00" if len(time_text) == 5 else f"{sim_date}T{time_text}"
    args = wizard_args(defaults)
    if env_mode == "2":
        args.sim = True
        args.sim_refresh = defaults.sim_refresh
        args.loop = False
        print("模拟回放：本次单次运行结束后可重新双击或命令行指定不同时间反复测试。")
    return args


def main() -> None:
    parsed = parse_args()
    if parsed.preflight:
        preflight_or_exit(parsed.now)
        return
    if parsed.launcher:
        args = launcher_args(parsed)
    else:
        if not parsed.sim:
            preflight_or_exit(parsed.now)
        args = wizard_args(parsed) if parsed.wizard else parsed
    code = normalize_code(args.code)
    first = True
    previous_signature: dict[str, Any] | None = None
    while True:
        dt = now_china(args.now) if first or args.now else now_china()
        if not args.sim:
            ok, reason = trading_session_status(dt)
            if not ok:
                print(f"停止监控：{dt.strftime('%Y-%m-%d %H:%M:%S')}，{reason}")
                print("为避免浪费 API 请求，已自动退出。")
                return
        snapshot = build_snapshot(args, code, dt)
        write_log(snapshot)
        if args.json:
            print(json.dumps(snapshot, ensure_ascii=False, indent=2))
        elif args.verbose:
            print(render(snapshot), flush=True)
        else:
            if args.loop:
                clear_console()
            print(render_compact(snapshot, previous_signature), flush=True)
            previous_signature = compact_signature(snapshot)
        first = False
        if not args.loop:
            return
        sleep_seconds = max(MIN_INTERVAL_SECONDS, next_sleep_seconds(args, dt))
        time_module.sleep(sleep_seconds)


if __name__ == "__main__":
    main()
