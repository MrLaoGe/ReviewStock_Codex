from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import time
import unicodedata
import urllib.request
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "data" / "workspace" / "WORKSPACE.md").exists()
            and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists()
        ):
            return parent
    raise RuntimeError("Cannot locate ReviewStock repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
CACHE_DIR = WORKSPACE / "data" / "intraday_t_monitor"
OUTPUT_DIR = WORKSPACE / "outputs" / "debug_outputs" / "intraday_t_monitor"
DEFAULT_POSITION_FILE = REPO_ROOT / "data" / "tools" / "日内分时T监控.json"
KNOWN_CODE_MAP = {
    "中超控股": "002471",
    "国机精工": "002046",
    "卧龙电驱": "600580",
    "东方电气": "600875",
    "巨化股份": "600160",
    "航天电子": "600879",
    "太极实业": "600667",
    "中国稀土": "000831",
}

STRATEGY_TEXT = """# 日内分时T监控策略

用途：
只服务于已有持仓的日内成本管理，不负责新开仓选股，不自动下单。

指标范围：
只使用 VWAP、成交量、RSI、KDJ。均线和MACD不参与当前模型判断。

数据源：
实时行情通过 config/token.json 中的 zhituapi-plus token 获取；5分钟分时优先走知兔，知兔不可用时使用公开分时兜底计算指标。

启动流程：
打开BAT后读取 data/tools/日内分时T监控.json，先获取每只股票最近34个交易日价格趋势，判断右侧还是左侧，再获取今日当前数据并开始跟踪。

监听频率：
实时监控默认每秒1次，不设置监控轮数；关闭BAT或按Ctrl+C后停止。

允许做T的前提：
1. 个股仍在有效结构内，没有跌破日线风控线。
2. 所属主线和指数没有单边下跌。
3. 操作人能够连续盯盘，能够接受T仓失败后的止损。
4. 盘口流动性正常，买卖价差和成交量没有异常。

正T观察：
1. 价格低于VWAP约0.6%-1.5%，但没有形成单边下跌。
2. 接近计划支撑位、早盘低点、箱体下沿等关键位置。
3. 5分钟KDJ低位拐头，5分钟RSI从超跌区修复。
4. 成交量从恐慌放量转为缩量止跌，或修复时成交量放大。

反T观察：
1. 价格高于VWAP约1.2%-2.5%。
2. 接近计划压力位、早盘高点、箱体上沿。
3. 5分钟KDJ或RSI进入高位，并出现回落迹象。
4. 冲高量价不匹配，或成交量放大但价格不再抬高。

风控：
跌破人工风控线时直接输出风控信号，不再按日内T机会处理。
"""


@dataclass
class MonitorConfig:
    codes: list[str]
    pool: str | None
    interval: int
    watch: bool
    no_fetch: bool
    trend_days: int
    bars_interval: int
    support: dict[str, float]
    resistance: dict[str, float]
    risk_line: dict[str, float]
    cost_line: dict[str, float]
    holding_amount: dict[str, float]
    position_status: dict[str, str]
    action_price: dict[str, float]
    action_shares: dict[str, float]
    action_date: dict[str, str]
    profit_mode: dict[str, str]
    action_records: dict[str, list[dict[str, Any]]]
    benchmark_prev_close: dict[str, float]
    benchmark_date: dict[str, str]
    trend_models: dict[str, dict[str, Any]]


def load_api_pool() -> Any:
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTokenPool(REPO_ROOT)


def normalize_code(code: str) -> str:
    digits = re.sub(r"\D", "", str(code))
    if len(digits) < 6:
        raise ValueError(f"Invalid stock code: {code}")
    return digits[:6]


def code_with_exchange(code: str) -> str:
    code = normalize_code(code)
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def parse_level_items(values: list[str] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in values or []:
        if "=" not in item:
            raise ValueError(f"Level must be CODE=PRICE: {item}")
        code, price = item.split("=", 1)
        out[normalize_code(code)] = float(price)
    return out


def parse_amount_items(values: list[str] | None) -> dict[str, float]:
    return parse_level_items(values)


def parse_text_items(values: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in values or []:
        if "=" not in item:
            raise ValueError(f"Text item must be CODE=VALUE: {item}")
        code, value = item.split("=", 1)
        out[normalize_code(code)] = value
    return out


def first_value(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


def optional_float(value: Any, field_name: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} 必须是数字：{value}") from exc


def normalize_position_status(value: Any) -> str:
    text = str(value or "持有").strip().upper()
    mapping = {
        "B": "买入",
        "BUY": "买入",
        "买": "买入",
        "买入": "买入",
        "H": "持有",
        "HOLD": "持有",
        "持": "持有",
        "持有": "持有",
        "S": "卖出",
        "SELL": "卖出",
        "卖": "卖出",
        "卖出": "卖出",
    }
    if text not in mapping:
        raise ValueError(f"状态必须是 买入/持有/卖出：{value}")
    return mapping[text]


def normalize_profit_mode(value: Any) -> str:
    text = str(value or "自动").strip().upper()
    mapping = {
        "AUTO": "自动",
        "自动": "自动",
        "TODAY": "当日",
        "当日": "当日",
        "当日收益": "当日",
        "T": "做T",
        "T0": "做T",
        "做T": "做T",
        "做Ｔ": "做T",
        "日内T": "做T",
        "日内Ｔ": "做T",
        "T价差": "做T",
        "价差": "做T",
    }
    if text not in mapping:
        raise ValueError(f"收益口径必须是 自动/当日/做T：{value}")
    return mapping[text]


def normalize_action_dict(action: Any) -> dict[str, Any]:
    if action in (None, ""):
        return {}
    if isinstance(action, str):
        return {"状态": action}
    if not isinstance(action, dict):
        raise ValueError("今日操作必须是对象")
    return action


def select_today_action(item: dict[str, Any]) -> dict[str, Any]:
    records = first_value(item, "操作记录", "actions", "records")
    if isinstance(records, list):
        enabled_records = [
            record for record in records
            if isinstance(record, dict) and is_enabled(first_value(record, "启用", "enabled"))
        ]
        today = date.today().isoformat()
        today_records = [
            record for record in enabled_records
            if str(first_value(record, "日期", "操作日期", "date", "trade_date") or "").strip() == today
        ]
        return normalize_action_dict(today_records[-1]) if today_records else {}
    return normalize_action_dict(first_value(item, "今日操作", "操作", "status"))


def select_today_actions(item: dict[str, Any]) -> list[dict[str, Any]]:
    records = first_value(item, "操作记录", "actions", "records")
    today = date.today().isoformat()
    if isinstance(records, list):
        today_records = [
            normalize_action_dict(record) for record in records
            if isinstance(record, dict)
            and is_enabled(first_value(record, "启用", "enabled"))
            and str(first_value(record, "日期", "操作日期", "date", "trade_date") or "").strip() == today
        ]
        return today_records
    action = select_today_action(item)
    return [action] if action else []


def select_relevant_action(item: dict[str, Any]) -> dict[str, Any]:
    today_action = select_today_action(item)
    if today_action:
        return today_action
    records = first_value(item, "操作记录", "actions", "records")
    if not isinstance(records, list):
        return {}
    today = date.today().isoformat()
    past_records: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict) or not is_enabled(first_value(record, "启用", "enabled")):
            continue
        record_date = str(first_value(record, "日期", "操作日期", "date", "trade_date") or "").strip()
        status = str(first_value(record, "状态", "status", "方向", "direction") or "").strip()
        if record_date and record_date < today and status in {"卖出", "卖"}:
            past_records.append(record)
    return normalize_action_dict(past_records[-1]) if past_records else {}


def parse_position_line(line: str) -> dict[str, Any] | None:
    text = line.strip()
    if not text or not re.match(r"^\d{6}\b", text):
        return None
    match = re.match(
        r"^(?P<code>\d{6})\s+(?P<cost>[-+]?\d+(?:\.\d+)?)\s+(?P<holding>[-+]?\d+(?:\.\d+)?)\s+(?P<status>买入|持有|卖出)(?:[（(]\s*(?P<action_price>[-+]?\d+(?:\.\d+)?)\s+(?P<action_shares>[-+]?\d+(?:\.\d+)?)\s*[）)])?",
        text,
    )
    if not match:
        raise ValueError(f"无法解析日内分时T监控配置行：{line}")
    return {
        "code": normalize_code(match.group("code")),
        "cost_line": float(match.group("cost")),
        "holding_amount": float(match.group("holding")),
        "status": match.group("status"),
        "action_price": float(match.group("action_price")) if match.group("action_price") else None,
        "action_shares": float(match.group("action_shares")) if match.group("action_shares") else None,
        "raw": text,
    }


def is_enabled(value: Any) -> bool:
    if value in (None, ""):
        return True
    return str(value).strip().lower() not in {"0", "false", "no", "否", "停用", "关闭"}


def parse_position_json_item(item: dict[str, Any], index: int) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        raise ValueError(f"第 {index} 个持仓配置必须是对象")
    if not is_enabled(first_value(item, "启用", "enabled")):
        return None
    code = normalize_code(str(first_value(item, "代码", "code", "股票代码") or ""))
    cost_line = optional_float(first_value(item, "成本价", "成本线", "Bprice", "cost", "cost_line"), f"{code} 成本价")
    holding_amount = optional_float(first_value(item, "持有股数", "可用股数", "hold", "holding", "holding_amount"), f"{code} 持有股数")
    if cost_line is None:
        raise ValueError(f"{code} 缺少成本价")
    if holding_amount is None:
        raise ValueError(f"{code} 缺少持有股数")

    action = select_relevant_action(item)
    status = normalize_position_status(first_value(action, "状态", "status") or first_value(item, "今日状态", "状态") or "持有")
    action_price = optional_float(first_value(action, "价格", "price", "成交价"), f"{code} 今日操作价格")
    action_shares = optional_float(first_value(action, "股数", "hold", "shares", "成交股数"), f"{code} 今日操作股数")
    action_date = str(first_value(action, "日期", "操作日期", "date", "trade_date") or "")
    profit_mode = normalize_profit_mode(first_value(action, "收益口径", "profit_mode", "mode") or first_value(item, "收益口径", "profit_mode"))
    action_records = select_today_actions(item)

    benchmark = first_value(item, "收益基准", "profit_base", "benchmark") or {}
    if not isinstance(benchmark, dict):
        raise ValueError(f"{code} 收益基准必须是对象")
    benchmark_prev_close = optional_float(first_value(benchmark, "昨日收盘", "昨收", "prev_close"), f"{code} 昨日收盘")
    benchmark_date = str(first_value(benchmark, "基准日期", "日期", "date") or "")

    levels = first_value(item, "交易边界", "边界", "levels") or {}
    if not isinstance(levels, dict):
        raise ValueError(f"{code} 交易边界必须是对象")
    return {
        "code": code,
        "cost_line": cost_line,
        "holding_amount": holding_amount,
        "status": status,
        "action_price": action_price,
        "action_shares": action_shares,
        "action_date": action_date,
        "profit_mode": profit_mode,
        "action_records": action_records,
        "benchmark_prev_close": benchmark_prev_close,
        "benchmark_date": benchmark_date,
        "support": optional_float(first_value(levels, "支撑位", "support"), f"{code} 支撑位"),
        "resistance": optional_float(first_value(levels, "压力位", "resistance"), f"{code} 压力位"),
        "risk_line": optional_float(first_value(levels, "风控线", "risk_line", "risk"), f"{code} 风控线"),
        "name": first_value(item, "名称", "name"),
    }


def load_position_json(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = first_value(data, "监控列表", "list", "positions", "股票")
    if not isinstance(items, list):
        raise ValueError(f"日内分时T监控 JSON 缺少 监控列表：{path}")
    rows = [row for index, item in enumerate(items) if (row := parse_position_json_item(item, index + 1))]
    if not rows:
        raise ValueError(f"日内分时T监控 JSON 没有有效股票：{path}")
    return rows


def load_position_settings(path: Path) -> dict[str, Any]:
    if path.suffix.lower() != ".json" or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    settings = first_value(data, "设置", "settings") or {}
    return settings if isinstance(settings, dict) else {}


def load_position_file(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"未找到日内分时T监控配置文件：{path}")
    if path.suffix.lower() == ".json":
        return load_position_json(path)
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        item = parse_position_line(line)
        if item:
            rows.append(item)
    if not rows:
        raise ValueError(f"日内分时T监控配置文件没有有效股票行：{path}")
    return rows


def apply_position_rows(args: argparse.Namespace, rows: list[dict[str, Any]]) -> argparse.Namespace:
    args.codes = [row["code"] for row in rows]
    args.cost_line = [f"{row['code']}={row['cost_line']}" for row in rows]
    args.holding_amount = [f"{row['code']}={row['holding_amount']}" for row in rows]
    args.position_status = [f"{row['code']}={row['status']}" for row in rows]
    args.action_price = [f"{row['code']}={row['action_price']}" for row in rows if row.get("action_price") is not None]
    args.action_shares = [f"{row['code']}={row['action_shares']}" for row in rows if row.get("action_shares") is not None]
    args.action_date = [f"{row['code']}={row['action_date']}" for row in rows if row.get("action_date")]
    args.profit_mode = [f"{row['code']}={row['profit_mode']}" for row in rows if row.get("profit_mode")]
    args.action_records = {row["code"]: row.get("action_records", []) for row in rows}
    args.benchmark_prev_close = [
        f"{row['code']}={row['benchmark_prev_close']}" for row in rows
        if row.get("benchmark_prev_close") is not None
    ]
    args.benchmark_date = [f"{row['code']}={row['benchmark_date']}" for row in rows if row.get("benchmark_date")]
    args.support = [f"{row['code']}={row['support']}" for row in rows if row.get("support") is not None]
    args.resistance = [f"{row['code']}={row['resistance']}" for row in rows if row.get("resistance") is not None]
    args.risk_line = [f"{row['code']}={row['risk_line']}" for row in rows if row.get("risk_line") is not None]
    return args


def apply_position_settings(args: argparse.Namespace, settings: dict[str, Any]) -> argparse.Namespace:
    interval = optional_float(first_value(settings, "刷新秒数", "监听间隔秒", "interval"), "刷新秒数")
    if interval is not None:
        args.interval = max(1, int(interval))
    trend_days = optional_float(first_value(settings, "趋势交易日", "趋势天数", "trend_days"), "趋势交易日")
    if trend_days is not None:
        args.trend_days = max(3, int(trend_days))
    bars_interval = optional_float(first_value(settings, "分时刷新秒数", "指标刷新秒数", "bars_interval"), "分时刷新秒数")
    if bars_interval is not None:
        args.bars_interval = max(5, int(bars_interval))
    return args


def load_codes_from_pool(pool_name: str) -> list[str]:
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("openpyxl is required to read review_stock_pool.xlsx") from exc
    path = REPO_ROOT / "review_stock_pool.xlsx"
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    header = [str(cell.value or "").strip() for cell in ws[1]]
    if pool_name not in header:
        raise ValueError(f"Pool column not found: {pool_name}")
    col = header.index(pool_name) + 1
    names = [str(row[0] or "").strip() for row in ws.iter_rows(min_row=2, min_col=col, max_col=col, values_only=True) if row[0]]
    mapping = load_stock_list_mapping()
    codes = []
    for name in names:
        code = mapping.get(name) or KNOWN_CODE_MAP.get(name)
        if code:
            codes.append(code)
    return sorted(set(codes))


def load_stock_list_mapping() -> dict[str, str]:
    cache = CACHE_DIR / "stock_list_all.json"
    if cache.exists():
        rows = json.loads(cache.read_text(encoding="utf-8-sig"))
    else:
        pool = load_api_pool()
        if not hasattr(pool, "request_zhitu_plus"):
            raise RuntimeError("当前 api_client.py 缺少 request_zhitu_plus，无法限定使用 zhituapi-plus。")
        rows, _meta = pool.request_zhitu_plus("hs/list/all", timeout=20, pause=0.05)
        if not isinstance(rows, list):
            rows = []
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    mapping: dict[str, str] = {}
    for row in rows:
        code = normalize_code(str(row.get("dm") or row.get("code") or "")) if row.get("dm") or row.get("code") else ""
        name = str(row.get("mc") or row.get("name") or "").strip()
        if code and name:
            mapping[name] = code
    return mapping


def fetch_json(
    pool: Any,
    path: str,
    no_fetch: bool,
    cache_name: str,
    timeout: int = 8,
    pause: float = 0.03,
) -> tuple[Any, str]:
    cache = CACHE_DIR / cache_name
    if no_fetch and cache.exists():
        cached = json.loads(cache.read_text(encoding="utf-8-sig"))
        if isinstance(cached, dict) and "data" in cached:
            return cached.get("data"), f"cache:{cached.get('path', cache_name)}"
        return cached, "cache"
    if no_fetch:
        data = fetch_local_fallback(cache_name)
        return data, "local-fallback" if data else "missing-cache"
    if hasattr(pool, "request_zhitu"):
        data, meta = pool.request_zhitu(path, timeout=timeout, pause=pause)
    elif hasattr(pool, "request_zhitu_plus"):
        data, meta = pool.request_zhitu_plus(path, timeout=timeout, pause=pause)
    else:
        raise RuntimeError("当前 api_client.py 缺少知兔请求方法。")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if has_payload(data):
        cache.write_text(json.dumps({"data": data, "meta": meta, "path": path}, ensure_ascii=False), encoding="utf-8")
        return data, str(meta.get("source") or "zhituapi")
    fallback = fetch_local_fallback(cache_name)
    if has_payload(fallback):
        return fallback, f"{meta.get('source') or 'zhituapi'}:failed-cache"
    return data, str(meta.get("source") or "zhituapi")


def has_payload(data: Any) -> bool:
    if isinstance(data, list):
        return len(data) > 0
    if isinstance(data, dict):
        if "error" in data:
            return False
        inner = data.get("data")
        if isinstance(inner, list):
            return len(inner) > 0
        if isinstance(inner, dict) and "error" in inner:
            return False
        return bool(data)
    return data not in (None, "")


def read_cache_payload(path: Path) -> Any:
    cached = json.loads(path.read_text(encoding="utf-8-sig"))
    return cached.get("data") if isinstance(cached, dict) and "data" in cached else cached


def fetch_local_fallback(cache_name: str, same_kind_only: bool = False) -> Any:
    direct = CACHE_DIR / cache_name
    if direct.exists():
        data = read_cache_payload(direct)
        if has_payload(data):
            return data
    if same_kind_only:
        return None
    stem = Path(cache_name).stem
    code = stem.split("_", 1)[0]
    candidates = sorted(CACHE_DIR.glob(f"{code}_*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for candidate in candidates:
        if candidate == direct:
            continue
        try:
            cached = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        data = cached.get("data") if isinstance(cached, dict) and "data" in cached else cached
        if has_payload(data):
            return data
    return None


def fetch_realtime(pool: Any, code: str, no_fetch: bool) -> tuple[dict[str, Any], str]:
    eastmoney = fetch_eastmoney_realtime(code, no_fetch)
    if eastmoney:
        return eastmoney, "eastmoney:quote"
    data, source = fetch_json(pool, f"hs/real/ssjy/{code}", no_fetch, f"{code}_realtime.json", timeout=2, pause=0.0)
    if isinstance(data, dict):
        if realtime_price_from_row(data) is not None:
            return data, source
    if isinstance(data, list) and data and isinstance(data[0], dict):
        if realtime_price_from_row(data[0]) is not None:
            return data[0], source
    if isinstance(data, dict):
        return data, source
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0], source
    return {}, source


def fetch_bars(pool: Any, code: str, no_fetch: bool, limit: int = 80) -> tuple[list[dict[str, Any]], str]:
    bars = fetch_eastmoney_intraday_5m(code, no_fetch)
    if bars:
        return bars, "eastmoney:trends2"
    full_code = code_with_exchange(code)
    data, source = fetch_json(pool, f"hs/latest/{full_code}/5m/n?limit={limit}", no_fetch, f"{code}_5m.json", timeout=3, pause=0.0)
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        data = data["data"]
    if isinstance(data, list) and data:
        return data, source
    ticks, tick_source = fetch_json(pool, f"hs/real/zbjy/{code}", no_fetch, f"{code}_ticks.json", timeout=3, pause=0.0)
    return aggregate_ticks_to_bars(ticks, minutes=5), tick_source


def latest_cached_bar_date(rows: list[dict[str, Any]]) -> date | None:
    dates = [parsed for row in rows if (parsed := parse_date_text(first_value(row, "time", "datetime", "date", "rq", "t")))]
    return max(dates) if dates else None


def fetch_daily_bars(pool: Any, code: str, no_fetch: bool, limit: int = 34) -> tuple[list[dict[str, Any]], str]:
    fetch_limit = max(limit, 34)
    cache_name = f"{code}_d{fetch_limit}.json"
    data = fetch_local_fallback(cache_name, same_kind_only=True)
    rows = normalize_list_payload(data)
    latest_date = latest_cached_bar_date(rows)
    if rows and latest_date and latest_date >= previous_trade_date(date.today()):
        return rows[-limit:], f"local-cache:{latest_date.isoformat()}"
    if no_fetch:
        return rows[-limit:], "local-cache-stale" if rows else "missing-cache"
    eastmoney_rows = fetch_eastmoney_daily_bars(code, fetch_limit)
    eastmoney_latest = latest_cached_bar_date(eastmoney_rows)
    if eastmoney_rows and eastmoney_latest and eastmoney_latest >= previous_trade_date(date.today()):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / cache_name).write_text(
            json.dumps({"data": eastmoney_rows[-fetch_limit:], "meta": {"source": "eastmoney:kline"}, "path": "eastmoney_daily"}, ensure_ascii=False),
            encoding="utf-8",
        )
        return eastmoney_rows[-limit:], f"eastmoney:kline:{eastmoney_latest.isoformat()}"
    end = date.today()
    start = end - timedelta(days=max(fetch_limit * 3, 140))
    path = f"hs/history/{code}/d/n?st={start:%Y%m%d}&et={end:%Y%m%d}"
    data, source = fetch_json(pool, path, False, cache_name, timeout=3, pause=0.0)
    rows = normalize_list_payload(data)
    if rows:
        rows = rows[-fetch_limit:]
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / cache_name).write_text(
            json.dumps({"data": rows, "meta": {"source": source}, "path": path}, ensure_ascii=False),
            encoding="utf-8",
        )
    return rows[-limit:], source


def normalize_list_payload(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        data = data["data"]
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def previous_trade_date(today: date) -> date:
    current = today - timedelta(days=1)
    while current.weekday() >= 5:
        current -= timedelta(days=1)
    return current



def num(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    text = str(value).replace(",", "").replace("%", "")
    try:
        return float(text)
    except ValueError:
        return None


def first_num(row: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = num(row.get(key))
        if value is not None:
            return value
    return None


def realtime_price_from_row(row: dict[str, Any]) -> float | None:
    return first_num(row, ("price", "zxj", "xj", "最新价", "p"))


def http_json(url: str, timeout: float = 8) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def eastmoney_market(code: str) -> str:
    return "1" if code.startswith("6") else "0"


def fetch_eastmoney_realtime(code: str, no_fetch: bool) -> dict[str, Any]:
    cache = CACHE_DIR / f"{code}_eastmoney_realtime.json"
    if no_fetch and cache.exists():
        return json.loads(cache.read_text(encoding="utf-8-sig"))
    if no_fetch:
        return {}
    url = (
        "https://push2.eastmoney.com/api/qt/stock/get?"
        f"secid={eastmoney_market(code)}.{code}"
        "&fields=f43,f44,f45,f46,f47,f48,f49,f50,f57,f58,f60,f170,f169"
        "&ut=fa5fd1943c7b386f172d6893dbfba10b"
    )
    try:
        payload = http_json(url, timeout=1.0)
    except Exception:
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8-sig"))
        return {}
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return {}

    def scaled(key: str) -> float | None:
        value = first_num(data, (key,))
        if value is None or value == "-":
            return None
        return value / 100

    row = {
        "t": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "p": scaled("f43"),
        "h": scaled("f44"),
        "l": scaled("f45"),
        "o": scaled("f46"),
        "yc": scaled("f60"),
        "zf": scaled("f170"),
        "ud": scaled("f169"),
        "v": first_num(data, ("f47",)),
        "cje": first_num(data, ("f48",)),
        "lb": scaled("f50"),
        "dm": str(data.get("f57") or code),
        "mc": str(data.get("f58") or ""),
    }
    if realtime_price_from_row(row) is None:
        return {}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
    return row


def fetch_eastmoney_daily_bars(code: str, limit: int = 34) -> list[dict[str, Any]]:
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?"
        f"secid={eastmoney_market(code)}.{code}"
        "&fields1=f1,f2,f3,f4,f5,f6"
        "&fields2=f51,f52,f53,f54,f55,f56,f57"
        f"&klt=101&fqt=1&end=20500101&lmt={max(limit, 34)}"
        "&ut=fa5fd1943c7b386f172d6893dbfba10b"
    )
    try:
        payload = http_json(url, timeout=5)
    except Exception:
        return []
    klines = ((payload.get("data") or {}).get("klines")) if isinstance(payload, dict) else None
    if not isinstance(klines, list):
        return []
    rows: list[dict[str, Any]] = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 7:
            continue
        try:
            rows.append(
                {
                    "time": f"{parts[0]} 00:00:00",
                    "open": float(parts[1]),
                    "close": float(parts[2]),
                    "high": float(parts[3]),
                    "low": float(parts[4]),
                    "volume": float(parts[5]),
                    "amount": float(parts[6]),
                }
            )
        except ValueError:
            continue
    return rows


def fetch_eastmoney_intraday_5m(code: str, no_fetch: bool) -> list[dict[str, Any]]:
    cache = CACHE_DIR / f"{code}_eastmoney_5m.json"
    if no_fetch and cache.exists():
        return json.loads(cache.read_text(encoding="utf-8-sig"))
    if no_fetch:
        return []
    url = (
        "https://push2.eastmoney.com/api/qt/stock/trends2/get?"
        f"secid={eastmoney_market(code)}.{code}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&iscca=0&ndays=1"
        "&ut=fa5fd1943c7b386f172d6893dbfba10b"
    )
    try:
        payload = http_json(url, timeout=2.0)
    except Exception:
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8-sig"))
        return []
    trends = ((payload.get("data") or {}).get("trends")) or []
    rows: list[dict[str, Any]] = []
    for line in trends:
        parts = str(line).split(",")
        if len(parts) < 7:
            continue
        try:
            rows.append(
                {
                    "time": parts[0],
                    "open": float(parts[1]),
                    "close": float(parts[2]),
                    "high": float(parts[3]),
                    "low": float(parts[4]),
                    "volume": float(parts[5]),
                    "amount": float(parts[6]),
                }
            )
        except ValueError:
            continue
    if not rows:
        return []
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        text = str(row.get("time") or "")
        try:
            hour = int(text[11:13])
            minute = int(text[14:16])
        except ValueError:
            continue
        bucket_minute = minute - minute % 5
        bucket = f"{text[:10]} {hour:02d}:{bucket_minute:02d}:00"
        buckets.setdefault(bucket, []).append(row)
    bars: list[dict[str, Any]] = []
    for bucket, items in sorted(buckets.items()):
        bars.append(
            {
                "time": bucket,
                "open": items[0]["open"],
                "high": max(float(item["high"]) for item in items),
                "low": min(float(item["low"]) for item in items),
                "close": items[-1]["close"],
                "volume": sum(float(item["volume"]) for item in items),
                "amount": sum(float(item["amount"]) for item in items),
            }
        )
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(bars, ensure_ascii=False), encoding="utf-8")
    return bars[-80:]


def parse_bar(row: dict[str, Any]) -> dict[str, Any]:
    close = first_num(row, ("close", "c", "sp", "收盘", "price"))
    high = first_num(row, ("high", "h", "zg", "最高"))
    low = first_num(row, ("low", "l", "zd", "最低"))
    open_ = first_num(row, ("open", "o", "kp", "开盘"))
    volume = first_num(row, ("volume", "vol", "v", "cjl", "成交量")) or 0.0
    amount = first_num(row, ("amount", "amt", "cje", "成交额")) or 0.0
    return {
        "time": row.get("time") or row.get("datetime") or row.get("date") or row.get("rq") or "",
        "open": open_ if open_ is not None else close,
        "high": high if high is not None else close,
        "low": low if low is not None else close,
        "close": close,
        "volume": volume,
        "amount": amount,
    }


def parse_date_text(value: Any) -> date | None:
    text = str(value or "")
    match = re.search(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def parse_tick(row: dict[str, Any]) -> dict[str, Any] | None:
    price = first_num(row, ("price", "p", "current", "成交价", "价格"))
    volume = first_num(row, ("volume", "v", "vol", "成交量", "手数"))
    amount = first_num(row, ("amount", "a", "成交额"))
    if price is None:
        return None
    return {
        "date": str(row.get("date") or row.get("d") or ""),
        "time": str(row.get("time") or row.get("t") or row.get("datetime") or row.get("成交时间") or ""),
        "price": price,
        "volume": volume or 0.0,
        "amount": amount or 0.0,
    }


def aggregate_ticks_to_bars(data: Any, minutes: int = 5) -> list[dict[str, Any]]:
    rows = data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else None)
    if not isinstance(rows, list):
        return []
    ticks = [tick for row in rows if isinstance(row, dict) and (tick := parse_tick(row))]
    if not ticks:
        return []
    latest_date = max(str(tick.get("date") or "") for tick in ticks)
    if latest_date:
        ticks = [tick for tick in ticks if tick.get("date") == latest_date]
    ticks.sort(key=lambda item: str(item.get("time") or ""))
    buckets: dict[str, list[dict[str, Any]]] = {}
    for tick in ticks:
        parts = str(tick.get("time") or "").split(":")
        if len(parts) < 2:
            continue
        try:
            hour = int(parts[0])
            minute = int(parts[1])
        except ValueError:
            continue
        bucket_minute = minute - minute % minutes
        bucket = f"{hour:02d}:{bucket_minute:02d}"
        buckets.setdefault(bucket, []).append(tick)
    bars: list[dict[str, Any]] = []
    for bucket, items in sorted(buckets.items()):
        prices = [float(item["price"]) for item in items]
        volume = sum(float(item.get("volume") or 0.0) for item in items)
        amount = sum(float(item.get("amount") or 0.0) for item in items)
        if amount <= 0 and volume > 0:
            # zhitu hs/real/zbjy 的 v 字段按股数返回，不再按手数乘 100。
            amount = sum(float(item["price"]) * float(item.get("volume") or 0.0) for item in items)
        bars.append(
            {
                "time": f"{latest_date} {bucket}".strip(),
                "open": prices[0],
                "high": max(prices),
                "low": min(prices),
                "close": prices[-1],
                "volume": volume,
                "amount": amount,
            }
        )
    return bars


def sort_bars_by_time(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(bars, key=lambda item: str(item.get("time") or ""))


def kdj(bars: list[dict[str, Any]]) -> dict[str, float | None]:
    parsed = [bar for bar in bars if bar.get("close") is not None]
    if len(parsed) < 9:
        return {"k": None, "d": None, "j": None, "j_prev": None}
    k = 50.0
    d = 50.0
    js: list[float] = []
    for index in range(8, len(parsed)):
        window = parsed[index - 8 : index + 1]
        low = min(float(item["low"]) for item in window if item.get("low") is not None)
        high = max(float(item["high"]) for item in window if item.get("high") is not None)
        close = float(parsed[index]["close"])
        rsv = 50.0 if math.isclose(high, low) else (close - low) / (high - low) * 100
        k = (2 / 3) * k + (1 / 3) * rsv
        d = (2 / 3) * d + (1 / 3) * k
        js.append(3 * k - 2 * d)
    return {"k": k, "d": d, "j": js[-1], "j_prev": js[-2] if len(js) > 1 else None}


def rsi(values: list[float], period: int = 6) -> dict[str, float | None]:
    if len(values) <= period:
        return {"value": None, "prev": None}
    output: list[float] = []
    for end in range(period, len(values)):
        window = values[end - period : end + 1]
        gains = []
        losses = []
        for current, previous in zip(window[1:], window[:-1]):
            change = current - previous
            gains.append(max(change, 0.0))
            losses.append(abs(min(change, 0.0)))
        avg_gain = sum(gains) / period
        avg_loss = sum(losses) / period
        if avg_loss == 0:
            output.append(100.0)
        else:
            rs = avg_gain / avg_loss
            output.append(100 - 100 / (1 + rs))
    return {"value": output[-1], "prev": output[-2] if len(output) > 1 else None}


def vwap(bars: list[dict[str, Any]], reference_price: float | None = None) -> float | None:
    amount_sum = sum(float(bar.get("amount") or 0) for bar in bars)
    volume_sum = sum(float(bar.get("volume") or 0) for bar in bars)
    if amount_sum > 0 and volume_sum > 0:
        direct = amount_sum / volume_sum
        per_hand = amount_sum / (volume_sum * 100.0)
        if reference_price and reference_price > 0:
            return per_hand if abs(per_hand - reference_price) < abs(direct - reference_price) else direct
        return per_hand if direct > 1000 else direct
    weighted = [(float(bar["close"]), float(bar.get("volume") or 0)) for bar in bars if bar.get("close") is not None]
    total_volume = sum(volume for _price, volume in weighted)
    if total_volume <= 0:
        closes = [float(bar["close"]) for bar in bars if bar.get("close") is not None]
        return sum(closes) / len(closes) if closes else None
    return sum(price * volume for price, volume in weighted) / total_volume


def pct_diff(price: float | None, base: float | None) -> float | None:
    if price is None or base in (None, 0):
        return None
    return (price / float(base) - 1) * 100


def evaluate_trend_model(code: str, daily_bars: list[dict[str, Any]], source: str, trend_days: int = 34) -> dict[str, Any]:
    bars = sort_bars_by_time([bar for bar in daily_bars if bar.get("close") is not None])[-trend_days:]
    closes = [float(bar["close"]) for bar in bars]
    min_required = min(max(3, trend_days), 10)
    if len(closes) < min_required:
        return {
            "code": code,
            "model": "左侧",
            "score": 0,
            "reason": f"{trend_days}个交易日日线数据不足，未确认右侧，按左侧处理",
            "source": source,
            "bar_count": len(closes),
        }

    latest = closes[-1]
    latest_time = bars[-1].get("time") if bars else ""
    high_34 = max(closes)
    low_34 = min(closes)
    high_pos = closes.index(high_34)
    low_pos = closes.index(low_34)
    short_window = min(5, len(closes))
    long_window = min(10, len(closes))
    last_5 = closes[-short_window:]
    last_10 = closes[-long_window:]
    recent_high = max(last_10)
    recent_low = min(last_10)
    slope_5 = pct_diff(last_5[-1], last_5[0]) or 0.0
    slope_10 = pct_diff(last_10[-1], last_10[0]) or 0.0
    rebound_from_low = pct_diff(latest, low_34) or 0.0
    drawdown_from_high = pct_diff(latest, high_34) or 0.0
    range_pos = (latest - low_34) / (high_34 - low_34) if not math.isclose(high_34, low_34) else 0.5
    higher_recent_low = recent_low > low_34 * 1.02

    score = 0
    reasons: list[str] = []
    if low_pos <= max(len(closes) - 3, 0) and rebound_from_low >= 6:
        score += 30
        reasons.append(f"最近价格较{trend_days}日低点修复 {rebound_from_low:.2f}%")
    if slope_5 > 0:
        score += 20
        reasons.append(f"近{short_window}日价格斜率为正 {slope_5:.2f}%")
    if long_window >= 5 and slope_10 > 0:
        score += 20
        reasons.append(f"近{long_window}日价格斜率为正 {slope_10:.2f}%")
    if higher_recent_low:
        score += 15
        reasons.append(f"近{long_window}日低点高于{trend_days}日低点，低点开始抬高")
    if range_pos >= 0.55:
        score += 15
        reasons.append("当前价格位于34日区间中上部")
    if high_pos >= len(closes) - 4 and drawdown_from_high > -3:
        score += 10
        reasons.append(f"接近{trend_days}日阶段高位且回撤较小")

    if latest <= low_34 * 1.04:
        score -= 25
        reasons.append(f"仍贴近{trend_days}日低位，左侧风险较高")
    if slope_5 < -2 and slope_10 < 0:
        score -= 25
        reasons.append(f"近{short_window}日与近{long_window}日价格仍向下")
    if drawdown_from_high <= -12 and range_pos < 0.45:
        score -= 20
        reasons.append("距离34日高点回撤较大且位置偏低")

    model = "右侧" if score >= 55 else "左侧"

    return {
        "code": code,
        "model": model,
        "score": max(0, min(score, 100)),
        "reason": "；".join(reasons[:5]) if reasons else "价格结构没有明显方向",
        "source": source,
        "bar_count": len(closes),
        "latest_close": latest,
        "latest_time": latest_time,
        "high_34": high_34,
        "low_34": low_34,
        "slope_5_pct": slope_5,
        "slope_10_pct": slope_10,
        "range_position": range_pos,
        "rebound_from_low_pct": rebound_from_low,
        "drawdown_from_high_pct": drawdown_from_high,
    }


def build_trend_models(codes: list[str], pool: Any, no_fetch: bool, trend_days: int = 34) -> dict[str, dict[str, Any]]:
    models: dict[str, dict[str, Any]] = {}
    for code in codes:
        raw_bars, source = fetch_daily_bars(pool, code, no_fetch, limit=trend_days)
        daily_bars = [parse_bar(row) for row in raw_bars]
        models[code] = evaluate_trend_model(code, daily_bars, source, trend_days=trend_days)
    return models


def render_trend_models(models: dict[str, dict[str, Any]]) -> str:
    lines = [
        "# 34个交易日趋势判断",
        "",
        "| 股票代码 | 模型 | 分数 | 最新收盘 | 34日低点 | 34日高点 | 近5日斜率 | 近10日斜率 | 判断依据 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for code, item in models.items():
        lines.append(
            f"| {code} | {item.get('model', '-')} | {item.get('score', 0)} | "
            f"{format_value(item.get('latest_close'))} | {format_value(item.get('low_34'))} | "
            f"{format_value(item.get('high_34'))} | {format_value(item.get('slope_5_pct'), suffix='%')} | "
            f"{format_value(item.get('slope_10_pct'), suffix='%')} | {item.get('reason', '-')} |"
        )
    return "\n".join(lines)


def render_trend_compact(models: dict[str, dict[str, Any]]) -> str:
    lines = ["34日趋势判断"]
    for code, item in models.items():
        lines.append(
            f"{code} {item.get('model', '-')}  分:{item.get('score', 0)}  "
            f"收:{format_value(item.get('latest_close'))}  低:{format_value(item.get('low_34'))}  高:{format_value(item.get('high_34'))}"
        )
        lines.append(f"因:{item.get('reason', '-')}")
    return "\n".join(lines)


def realtime_price(row: dict[str, Any], bars: list[dict[str, Any]]) -> float | None:
    price = realtime_price_from_row(row)
    if price is not None:
        return price
    for bar in reversed(bars):
        if bar.get("close") is not None:
            return float(bar["close"])
    return None


def realtime_pct(row: dict[str, Any]) -> float | None:
    return first_num(row, ("zf", "zdf", "pct", "涨跌幅"))


def realtime_prev_close(row: dict[str, Any]) -> float | None:
    return first_num(row, ("yc", "prev_close", "昨收", "zrsp", "pre_close"))


def realtime_trade_date(row: dict[str, Any]) -> date | None:
    return parse_date_text(row.get("t") or row.get("time") or row.get("datetime") or row.get("date") or row.get("rq"))


def derive_prev_close(price: float | None, pct: float | None) -> float | None:
    if price in (None, 0) or pct is None or pct <= -100:
        return None
    return float(price) / (1 + float(pct) / 100)


def calc_today_profit(
    status: str | None,
    price: float | None,
    pct: float | None,
    prev_close: float | None,
    cost_line: float | None,
    holding_shares: float | None,
    action_price: float | None,
    action_shares: float | None,
    profit_mode: str = "自动",
    action_date: str | None = None,
) -> dict[str, float | None]:
    is_today_action = not action_date or str(action_date).strip() == date.today().isoformat()
    if status == "买入":
        if not is_today_action:
            return {"profit": None, "profit_pct": None, "profit_base": None}
        base_price = action_price or cost_line
        shares = action_shares or holding_shares
        if price is None or base_price in (None, 0) or shares in (None, 0):
            return {"profit": None, "profit_pct": None, "profit_base": None}
        profit = (price - float(base_price)) * float(shares)
        profit_pct = (price / float(base_price) - 1) * 100
        return {"profit": profit, "profit_pct": profit_pct, "profit_base": float(base_price)}
    if status == "卖出":
        if not is_today_action:
            return {"profit": None, "profit_pct": None, "profit_base": None}
        sell_price = action_price
        shares = action_shares or holding_shares
        if profit_mode == "做T":
            # 做T卖出后的当日收益必须锁定在成交时点，不能用当前价继续滚动。
            base_price = prev_close or derive_prev_close(price, pct)
        else:
            base_price = prev_close or derive_prev_close(price, pct) or price
        if sell_price in (None, 0) or base_price in (None, 0) or shares in (None, 0):
            return {"profit": None, "profit_pct": None, "profit_base": None}
        profit = (float(sell_price) - float(base_price)) * float(shares)
        profit_pct = (float(sell_price) / float(base_price) - 1) * 100
        return {"profit": profit, "profit_pct": profit_pct, "profit_base": float(base_price)}
    base_price = prev_close or derive_prev_close(price, pct)
    if holding_shares in (None, 0) or base_price in (None, 0):
        return {"profit": None, "profit_pct": None, "profit_base": None}
    if price is not None:
        profit = (float(price) - float(base_price)) * float(holding_shares)
        profit_pct = (float(price) / float(base_price) - 1) * 100
        return {"profit": profit, "profit_pct": profit_pct, "profit_base": float(base_price)}
    if pct is None:
        return {"profit": None, "profit_pct": None, "profit_base": None}
    profit_pct = float(pct)
    profit = float(holding_shares) * float(base_price) * profit_pct / 100
    return {"profit": profit, "profit_pct": profit_pct, "profit_base": float(base_price)}


def calc_t_spread(
    status: str | None,
    price: float | None,
    action_price: float | None,
    action_shares: float | None,
    holding_shares: float | None,
    profit_mode: str = "自动",
) -> dict[str, float | None]:
    if status != "卖出" or profit_mode != "做T":
        return {"spread_profit": None, "spread_pct": None}
    shares = action_shares or holding_shares
    if price in (None, 0) or action_price in (None, 0) or shares in (None, 0):
        return {"spread_profit": None, "spread_pct": None}
    spread_profit = (float(action_price) - float(price)) * float(shares)
    spread_pct = (float(action_price) / float(price) - 1) * 100
    return {"spread_profit": spread_profit, "spread_pct": spread_pct}


def calc_actions_profit(
    records: list[dict[str, Any]],
    price: float | None,
    pct: float | None,
    prev_close: float | None,
    cost_line: float | None,
    holding_shares: float | None,
) -> dict[str, Any]:
    if not records:
        return {"profit": None, "profit_pct": None, "profit_base": None, "spread_profit": None}
    total_profit = 0.0
    total_cost = 0.0
    total_spread = 0.0
    has_profit = False
    has_spread = False
    for record in records:
        status = normalize_position_status(first_value(record, "状态", "status", "方向", "direction") or "持有")
        action_price = optional_float(first_value(record, "价格", "price", "成交价"), "今日操作价格")
        action_shares = optional_float(first_value(record, "股数", "hold", "shares", "成交股数"), "今日操作股数")
        profit_mode = normalize_profit_mode(first_value(record, "收益口径", "profit_mode", "mode"))
        item_profit = calc_today_profit(
            status,
            price,
            pct,
            prev_close,
            cost_line,
            holding_shares,
            action_price,
            action_shares,
            profit_mode,
            date.today().isoformat(),
        )
        if isinstance(item_profit.get("profit"), (int, float)):
            total_profit += float(item_profit["profit"])
            if action_price not in (None, 0) and action_shares not in (None, 0):
                total_cost += float(action_price) * float(action_shares)
            has_profit = True
        item_spread = calc_t_spread(status, price, action_price, action_shares, holding_shares, profit_mode)
        if isinstance(item_spread.get("spread_profit"), (int, float)):
            total_spread += float(item_spread["spread_profit"])
            has_spread = True
    profit_pct = total_profit / total_cost * 100 if total_cost > 0 else None
    return {
        "profit": total_profit if has_profit else None,
        "profit_pct": profit_pct,
        "profit_base": None,
        "spread_profit": total_spread if has_spread else None,
    }


def trade_action_text(
    status: str | None,
    action_price: float | None,
    action_shares: float | None,
    action_date: str | None = None,
) -> str:
    if status not in {"买入", "卖出"} or action_price in (None, 0):
        return "-"
    shares = format_shares(action_shares)
    date_text = str(action_date or "").strip()
    if date_text and date_text != date.today().isoformat():
        return f"{date_text[-5:]}{status}{action_price:.2f}/{shares}"
    return f"{status}{action_price:.2f}/{shares}"


def trade_actions_text(records: list[dict[str, Any]]) -> str:
    if not records:
        return "-"
    parts: list[str] = []
    for record in records:
        status = normalize_position_status(first_value(record, "状态", "status", "方向", "direction") or "持有")
        action_price = optional_float(first_value(record, "价格", "price", "成交价"), "今日操作价格")
        action_shares = optional_float(first_value(record, "股数", "hold", "shares", "成交股数"), "今日操作股数")
        if status in {"买入", "卖出"} and action_price not in (None, 0):
            parts.append(f"{status}{action_price:.3f}/{format_shares(action_shares)}")
    return " + ".join(parts) if parts else "-"


def stale_bar_pack(code: str, cache: dict[str, dict[str, Any]], max_age_seconds: int) -> bool:
    item = cache.get(code)
    if not item:
        return True
    fetched_at = item.get("fetched_at")
    return not isinstance(fetched_at, float) or time.monotonic() - fetched_at >= max_age_seconds


def analyze_stock(
    code: str,
    cfg: MonitorConfig,
    pool: Any,
    bar_cache: dict[str, dict[str, Any]] | None = None,
    bar_cache_lock: threading.Lock | None = None,
) -> dict[str, Any]:
    trend_model = cfg.trend_models.get(code, {})
    realtime, realtime_source = fetch_realtime(pool, code, cfg.no_fetch)
    needs_bar_refresh = bar_cache is not None and stale_bar_pack(code, bar_cache, cfg.bars_interval)
    if bar_cache is not None and needs_bar_refresh:
        raw_bars, bars_source = fetch_bars(pool, code, cfg.no_fetch)
        if bar_cache_lock:
            with bar_cache_lock:
                bar_cache[code] = {"rows": raw_bars, "source": bars_source, "fetched_at": time.monotonic()}
        else:
            bar_cache[code] = {"rows": raw_bars, "source": bars_source, "fetched_at": time.monotonic()}
    elif bar_cache is not None and code in bar_cache:
        if bar_cache_lock:
            with bar_cache_lock:
                cached_bar_pack = dict(bar_cache[code])
        else:
            cached_bar_pack = bar_cache[code]
        raw_bars = cached_bar_pack.get("rows") or []
        bars_source = str(cached_bar_pack.get("source") or "memory-cache")
    else:
        raw_bars, bars_source = fetch_bars(pool, code, cfg.no_fetch)
    bars = [parse_bar(row) for row in raw_bars]
    bars = [bar for bar in bars if bar.get("close") is not None]
    closes = [float(bar["close"]) for bar in bars]
    price = realtime_price(realtime, bars)
    current_vwap = vwap(bars, price)
    vwap_gap = pct_diff(price, current_vwap)
    kdj_value = kdj(bars)
    rsi_value = rsi(closes, 6)
    latest_volume = float(bars[-1].get("volume") or 0) if bars else 0.0
    avg_volume5 = sum(float(bar.get("volume") or 0) for bar in bars[-6:-1]) / 5 if len(bars) >= 6 else 0.0
    volume_ratio = first_num(realtime, ("lb", "量比", "volume_ratio")) or (latest_volume / avg_volume5 if avg_volume5 > 0 else None)
    cost_line = cfg.cost_line.get(code)
    holding_shares = cfg.holding_amount.get(code)
    pct = realtime_pct(realtime)
    realtime_date = realtime_trade_date(realtime)
    configured_prev_close = cfg.benchmark_prev_close.get(code)
    prev_close = configured_prev_close or realtime_prev_close(realtime)
    if configured_prev_close is None and realtime_date and realtime_date != date.today():
        prev_close = None
        pct = None
    if prev_close is None and isinstance(trend_model.get("latest_close"), (int, float)):
        prev_close = float(trend_model["latest_close"])
    status = cfg.position_status.get(code, "持有")
    action_price = cfg.action_price.get(code)
    action_shares = cfg.action_shares.get(code)
    action_date = cfg.action_date.get(code)
    profit_mode = cfg.profit_mode.get(code, "自动")
    action_records = cfg.action_records.get(code, [])
    if action_records:
        today_profit = calc_actions_profit(action_records, price, pct, prev_close, cost_line, holding_shares)
        t_spread_profit = today_profit["spread_profit"]
    else:
        today_profit = calc_today_profit(
            status,
            price,
            pct,
            prev_close,
            cost_line,
            holding_shares,
            action_price,
            action_shares,
            profit_mode,
            action_date,
        )
        t_spread = calc_t_spread(status, price, action_price, action_shares, holding_shares, profit_mode)
        t_spread_profit = t_spread["spread_profit"]
    result = decide_signal(
        code=code,
        price=price,
        pct=pct,
        vwap_gap=vwap_gap,
        kdj_value=kdj_value,
        rsi_value=rsi_value,
        volume_ratio=volume_ratio,
        support=cfg.support.get(code),
        resistance=cfg.resistance.get(code),
        risk_line=cfg.risk_line.get(code),
    )
    result.update(
        {
            "code": code,
            "price": price,
            "pct": pct,
            "vwap": current_vwap,
            "vwap_gap_pct": vwap_gap,
            "kdj": kdj_value,
            "rsi6": rsi_value,
            "volume_ratio": volume_ratio,
            "cost_line": cost_line,
            "holding_amount": holding_shares,
            "position_status": status,
            "action_price": action_price,
            "action_shares": action_shares,
            "action_date": action_date,
            "action_records": action_records,
            "profit_mode": profit_mode,
            "prev_close": prev_close,
            "profit": today_profit["profit"],
            "profit_pct": today_profit["profit_pct"],
            "profit_base": today_profit["profit_base"],
            "t_spread_profit": t_spread_profit,
            "t_spread_pct": None,
            "trend_model": trend_model,
            "data_source": {"realtime": realtime_source, "bars": bars_source},
            "bar_count": len(bars),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
    )
    return result


def decide_signal(
    code: str,
    price: float | None,
    pct: float | None,
    vwap_gap: float | None,
    kdj_value: dict[str, float | None],
    rsi_value: dict[str, float | None],
    volume_ratio: float | None,
    support: float | None,
    resistance: float | None,
    risk_line: float | None,
) -> dict[str, Any]:
    reasons: list[str] = []
    cancel: list[str] = []
    action = "只观察"
    score = 0
    if price is None:
        return {"action": "数据不足", "score": 0, "reasons": ["缺少最新价格"], "cancel": ["等待实时行情"]}
    if risk_line and price < risk_line:
        return {
            "action": "风控信号",
            "score": 100,
            "reasons": [f"最新价 {price:.2f} 跌破风险线 {risk_line:.2f}"],
            "cancel": ["重新站回风险线并放量确认前，不按日内T处理"],
        }
    if pct is not None and pct <= -4:
        reasons.append("当日跌幅较大，低吸T风险上升")
        cancel.append("主线和指数不能同步修复时撤销T计划")
    if vwap_gap is not None:
        if -1.5 <= vwap_gap <= -0.6:
            action = "正T观察"
            score += 22
            reasons.append(f"价格低于VWAP {abs(vwap_gap):.2f}%，进入低吸观察区")
        elif vwap_gap > 0:
            score += 10
            reasons.append(f"价格在VWAP上方 {vwap_gap:.2f}%，承接较强")
        elif vwap_gap < -1.8:
            reasons.append(f"价格低于VWAP {abs(vwap_gap):.2f}%，先防单边走弱")
            cancel.append("不能重新站回VWAP时，不触发正T")
        if 1.2 <= vwap_gap <= 2.5:
            action = "反T观察"
            score += 18
            reasons.append(f"价格高于VWAP {vwap_gap:.2f}%，进入高抛观察区")
    if support and abs(price / support - 1) * 100 <= 1.0:
        score += 12
        reasons.append(f"接近支撑位 {support:.2f}")
    if resistance and abs(price / resistance - 1) * 100 <= 1.0:
        action = "反T观察"
        score += 12
        reasons.append(f"接近压力位 {resistance:.2f}")
    j = kdj_value.get("j")
    j_prev = kdj_value.get("j_prev")
    if j is not None:
        if j < 20:
            score += 8
            reasons.append("5分钟KDJ进入低位区")
        if j_prev is not None and j > j_prev and j < 35:
            score += 12
            reasons.append("5分钟KDJ低位拐头")
        if j > 85:
            action = "反T观察"
            score += 10
            reasons.append("5分钟KDJ进入高位区")
    rsi_now = rsi_value.get("value")
    rsi_prev = rsi_value.get("prev")
    if rsi_now is not None:
        if rsi_now < 30:
            score += 6
            reasons.append("5分钟RSI进入超跌区")
        if rsi_prev is not None and rsi_prev < 35 <= rsi_now:
            score += 10
            reasons.append("5分钟RSI从低位修复")
        if rsi_now > 70:
            action = "反T观察"
            score += 8
            reasons.append("5分钟RSI进入过热区")
        if rsi_prev is not None and rsi_prev > 65 and rsi_now < rsi_prev:
            if action == "反T观察":
                score += 8
            reasons.append("5分钟RSI高位回落")
    if volume_ratio is not None:
        if volume_ratio >= 1.2:
            score += 12
            reasons.append(f"最近5分钟量能为前5根均量 {volume_ratio:.2f} 倍")
        elif volume_ratio < 0.75:
            reasons.append("反弹量能不足")
    if action == "正T观察" and score >= 52 and vwap_gap is not None and vwap_gap >= -0.2:
        action = "正T触发"
    elif action == "反T观察" and score >= 50:
        action = "反T触发"
    if not reasons:
        reasons.append("未进入正T或反T的有效触发区")
    if not cancel:
        cancel.append("跌破VWAP且成交量放大，或所属主线同步走弱时撤销")
    return {"action": action, "score": min(score, 100), "reasons": reasons, "cancel": cancel}


def format_value(value: float | None, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "-"
    return f"{value:.{digits}f}{suffix}"


def format_shares(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{float(value):.0f}"


def nested_value(item: dict[str, Any], key: str, child: str) -> float | None:
    value = item.get(key)
    if isinstance(value, dict):
        child_value = value.get(child)
        return child_value if isinstance(child_value, (int, float)) else None
    return None


def total_profit(results: list[dict[str, Any]]) -> float | None:
    values = [item.get("profit") for item in results if isinstance(item.get("profit"), (int, float))]
    if not values:
        return None
    return float(sum(values))


def signal_label(action: str | None) -> str:
    if action == "正T触发":
        return "买入"
    if action in {"反T触发", "风控信号"}:
        return "卖出"
    return "观察"


def signal_summary(results: list[dict[str, Any]]) -> str:
    labels = {
        "买入": "买入",
        "卖出": "卖出",
    }
    items = [
        f"{item['code']} {labels[label]}"
        for item in results
        if (label := signal_label(item.get("action"))) in labels
    ]
    return "触发信号：" + ("；".join(items) if items else "暂无")


def display_width(text: Any) -> int:
    value = str(text)
    width = 0
    for char in value:
        width += 2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
    return width


def clip_display(text: Any, width: int) -> str:
    value = str(text)
    if display_width(value) <= width:
        return value
    output = ""
    used = 0
    for char in value:
        char_width = 2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
        if used + char_width > width - 2:
            break
        output += char
        used += char_width
    return output + ".."


def pad_display(text: Any, width: int, align: str = "left") -> str:
    value = clip_display(text, width)
    spaces = max(width - display_width(value), 0)
    if align == "right":
        return " " * spaces + value
    if align == "center":
        left = spaces // 2
        return " " * left + value + " " * (spaces - left)
    return value + " " * spaces


def render_fixed_table(headers: list[tuple[str, int, str]], rows: list[list[Any]]) -> list[str]:
    header_line = "  ".join(pad_display(name, width, "center") for name, width, _align in headers)
    separator = "  ".join("-" * width for _name, width, _align in headers)
    lines = [header_line, separator]
    for row in rows:
        cells = []
        for value, (_name, width, align) in zip(row, headers):
            cells.append(pad_display(value, width, align))
        lines.append("  ".join(cells))
    return lines


def render_console(results: list[dict[str, Any]]) -> str:
    lines = [
        "# 日内分时T监控",
        "",
        "| 股票代码 | 持仓状态 | 今日操作 | 趋势 | 最新价 | 成本线 | 股数 | 今日收益 | 做T价差 | 今日收益率 | VWAP | 量比 | RSI | KDJ-J | 信号 | 原因 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for item in results:
        trend = item.get("trend_model") if isinstance(item.get("trend_model"), dict) else {}
        lines.append(
            f"| {item['code']} | {item.get('position_status', '-')} | "
            f"{trade_actions_text(item.get('action_records', [])) if item.get('action_records') else trade_action_text(item.get('position_status'), item.get('action_price'), item.get('action_shares'), item.get('action_date'))} | {trend.get('model', '-')} | "
            f"{format_value(item.get('price'))} | {format_value(item.get('cost_line'))} | "
            f"{format_shares(item.get('holding_amount'))} | {format_value(item.get('profit'))} | "
            f"{format_value(item.get('t_spread_profit'))} | "
            f"{format_value(item.get('profit_pct'), suffix='%')} | {format_value(item.get('vwap'))} | "
            f"{format_value(item.get('volume_ratio'))} | "
            f"{format_value(nested_value(item, 'rsi6', 'value'))} | {format_value(nested_value(item, 'kdj', 'j'))} | "
            f"{signal_label(item.get('action'))} | {'；'.join(item.get('reasons', []))} |"
        )
    lines.extend(["", f"已接入账户9768，当日实时收益{format_value(total_profit(results))}"])
    return "\n".join(lines)


def render_compact(results: list[dict[str, Any]], interval: int) -> str:
    now_text = datetime.now().strftime("%H:%M:%S")
    lines = [
        f"日内T实时监控 {now_text}  间隔{interval}秒  按 Ctrl+C 停止",
        signal_summary(results),
    ]
    headers = [
        ("代码", 6, "left"),
        ("持仓", 4, "left"),
        ("操作价", 16, "left"),
        ("趋势", 4, "left"),
        ("最新", 7, "right"),
        ("成本", 7, "right"),
        ("股数", 10, "right"),
        ("今日收益", 11, "right"),
        ("做T价差", 11, "right"),
        ("信号", 4, "left"),
        ("原因", 96, "left"),
    ]
    rows: list[list[Any]] = []
    for item in results:
        trend = item.get("trend_model") if isinstance(item.get("trend_model"), dict) else {}
        reason = "；".join(item.get("reasons", [])) or "-"
        rows.append(
            [
                item["code"],
                item.get("position_status", "-"),
                trade_actions_text(item.get("action_records", [])) if item.get("action_records") else trade_action_text(item.get("position_status"), item.get("action_price"), item.get("action_shares"), item.get("action_date")),
                trend.get("model", "-"),
                format_value(item.get("price")),
                format_value(item.get("cost_line")),
                format_shares(item.get("holding_amount")),
                format_value(item.get("profit")),
                format_value(item.get("t_spread_profit")),
                signal_label(item.get("action")),
                reason,
            ]
        )
    lines.extend(render_fixed_table(headers, rows))
    lines.append(f"已接入账户9768，当日实时收益{format_value(total_profit(results))}")
    return "\n".join(lines)


def write_outputs(results: list[dict[str, Any]]) -> dict[str, str]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"{stamp}_intraday_t_monitor.json"
    md_path = OUTPUT_DIR / f"{stamp}_intraday_t_monitor.md"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_console(results), encoding="utf-8")
    latest_path = OUTPUT_DIR / "latest_intraday_t_monitor.md"
    latest_path.write_text(render_console(results), encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path), "latest": str(latest_path)}


def run_once(cfg: MonitorConfig, pool: Any, bar_cache: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    bar_cache_lock = threading.Lock()
    workers = min(max(len(cfg.codes), 1), 8)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(analyze_stock, code, cfg, pool, bar_cache, bar_cache_lock) for code in cfg.codes]
        return [future.result() for future in futures]


def print_strategy() -> None:
    print(STRATEGY_TEXT)


def build_config(args: argparse.Namespace) -> MonitorConfig:
    codes = [normalize_code(code) for code in args.codes]
    if args.pool:
        codes.extend(load_codes_from_pool(args.pool))
    codes = sorted(set(codes))
    if not codes:
        raise ValueError("No stock codes supplied. Use --codes or --pool 当前持有.")
    return MonitorConfig(
        codes=codes,
        pool=args.pool,
        interval=max(1, args.interval),
        watch=args.watch,
        no_fetch=args.no_fetch,
        trend_days=max(3, args.trend_days),
        bars_interval=max(5, args.bars_interval),
        support=parse_level_items(args.support),
        resistance=parse_level_items(args.resistance),
        risk_line=parse_level_items(args.risk_line),
        cost_line=parse_level_items(args.cost_line),
        holding_amount=parse_amount_items(args.holding_amount),
        position_status={normalize_code(item.split("=", 1)[0]): item.split("=", 1)[1] for item in args.position_status or [] if "=" in item},
        action_price=parse_level_items(args.action_price),
        action_shares=parse_amount_items(args.action_shares),
        action_date=parse_text_items(args.action_date),
        profit_mode={code: normalize_profit_mode(value) for code, value in parse_text_items(args.profit_mode).items()},
        action_records=getattr(args, "action_records", {}),
        benchmark_prev_close=parse_level_items(args.benchmark_prev_close),
        benchmark_date=parse_text_items(args.benchmark_date),
        trend_models={},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="日内分时T监控工具。")
    parser.add_argument("--strategy", action="store_true", help="只查看当前日内T策略，不运行监控。")
    parser.add_argument("--launcher", action="store_true", help="读取配置文件并进入实时监控。")
    parser.add_argument("--codes", nargs="*", default=[], help="股票代码，例如 002471 002046")
    parser.add_argument("--pool", default=None, help="从 review_stock_pool.xlsx 读取股票池，例如 当前持有")
    parser.add_argument("--support", nargs="*", help="支撑位，格式 CODE=PRICE")
    parser.add_argument("--resistance", nargs="*", help="压力位，格式 CODE=PRICE")
    parser.add_argument("--risk-line", nargs="*", help="风控线，格式 CODE=PRICE")
    parser.add_argument("--cost-line", nargs="*", help="成本线，格式 CODE=PRICE")
    parser.add_argument("--holding-amount", nargs="*", help="持有股数，格式 CODE=SHARES")
    parser.add_argument("--position-status", nargs="*", help="持仓状态，格式 CODE=买入/持有/卖出")
    parser.add_argument("--action-price", nargs="*", help="今日买入/卖出价格，格式 CODE=PRICE")
    parser.add_argument("--action-shares", nargs="*", help="今日买入/卖出股数，格式 CODE=SHARES")
    parser.add_argument("--action-date", nargs="*", help="今日买入/卖出日期，格式 CODE=YYYY-MM-DD")
    parser.add_argument("--profit-mode", nargs="*", help="收益口径，格式 CODE=自动/当日/做T")
    parser.add_argument("--benchmark-prev-close", nargs="*", help="收益基准昨收，格式 CODE=PRICE")
    parser.add_argument("--benchmark-date", nargs="*", help="收益基准日期，格式 CODE=YYYY-MM-DD")
    parser.add_argument("--position-file", type=Path, default=DEFAULT_POSITION_FILE, help="日内分时T监控配置文件")
    parser.add_argument("--watch", action="store_true", help="实时监控，直到关闭窗口或按 Ctrl+C")
    parser.add_argument("--interval", type=int, default=1, help="实时监控间隔秒数")
    parser.add_argument("--bars-interval", type=int, default=15, help="分时指标刷新间隔秒数，默认15")
    parser.add_argument("--trend-days", type=int, default=34, help="趋势判断交易日数量，默认34")
    parser.add_argument("--no-fetch", action="store_true", help="只使用本地缓存，不请求实时行情")
    args = parser.parse_args()

    if args.strategy:
        print_strategy()
        return
    if args.launcher:
        settings = load_position_settings(args.position_file)
        rows = load_position_file(args.position_file)
        args = apply_position_rows(args, rows)
        args = apply_position_settings(args, settings)
        args.watch = True
    elif not args.codes and args.position_file:
        settings = load_position_settings(args.position_file)
        rows = load_position_file(args.position_file)
        args = apply_position_rows(args, rows)
        args = apply_position_settings(args, settings)

    cfg = build_config(args)
    pool = load_api_pool()
    cfg.trend_models = build_trend_models(cfg.codes, pool, cfg.no_fetch, cfg.trend_days)
    print(render_trend_compact(cfg.trend_models))
    print()
    if args.launcher:
        print("开始获取今日当前数据并进行每秒跟踪。按 Ctrl+C 停止。")
        print()
    final_results: list[dict[str, Any]] = []
    bar_cache: dict[str, dict[str, Any]] = {}
    if cfg.watch:
        try:
            next_run = time.monotonic()
            while True:
                round_start = time.monotonic()
                final_results = run_once(cfg, pool, bar_cache)
                os.system("cls" if os.name == "nt" else "clear")
                print(render_compact(final_results, cfg.interval), flush=True)
                next_run = max(next_run + cfg.interval, round_start + cfg.interval)
                time.sleep(max(0.0, next_run - time.monotonic()))
        except KeyboardInterrupt:
            print("\n已停止实时监控。")
    else:
        final_results = run_once(cfg, pool, bar_cache)
        print(render_compact(final_results, cfg.interval))
    outputs = write_outputs(final_results)
    print(f"\n输出已写入：{outputs['latest']}")


if __name__ == "__main__":
    main()
