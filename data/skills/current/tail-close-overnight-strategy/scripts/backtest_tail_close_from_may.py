from __future__ import annotations

import argparse
import importlib.util
import json
import re
import time
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


START_DATE = "2026-05-01"
END_DATE = "2026-05-29"
MIN_PICK = 0
MAX_PICK = 3

KNOWN_CODES = {
    "中超控股": "002471",
    "迎丰股份": "605055",
    "中国长城": "000066",
    "国机精工": "002046",
    "恒润股份": "603985",
    "联德股份": "605060",
    "卧龙电驱": "600580",
    "东方电气": "600875",
    "北方稀土": "600111",
    "拓维信息": "002261",
    "中国稀土": "000831",
    "中国卫星": "600118",
    "中天科技": "600522",
    "盛新锂能": "002240",
    "永太科技": "002326",
    "超声电子": "000823",
    "中材科技": "002080",
    "云赛智联": "600602",
    "世运电路": "603920",
    "科华数据": "002335",
    "东材科技": "601208",
    "维科技术": "600152",
    "航天电子": "600879",
    "大金重工": "002487",
    "神剑股份": "002361",
    "巨轮智能": "002031",
    "多伦科技": "603528",
    "大为股份": "002213",
}

THEME_MAP = {
    "中超控股": "电力设备 商业航天 军工 高温合金",
    "国机精工": "机器人 通用设备 精密制造 军工",
    "卧龙电驱": "机器人 电机电驱 电力设备",
    "迎丰股份": "机器人 纺织设备 通用设备",
    "恒润股份": "机器人 风电 高端装备",
    "联德股份": "机器人 汽车零部件 通用设备",
    "东方电气": "电力 电网设备 储能 央企",
    "北方稀土": "稀土 小金属 新材料",
    "中国稀土": "稀土 小金属 新材料",
    "拓维信息": "算力 AI 数据中心 华为",
    "中国长城": "算力 信创 数据中心",
    "中国卫星": "商业航天 军工 卫星",
    "中天科技": "CPO 光模块 通信 电力 海缆",
    "盛新锂能": "锂矿 新能源 金属",
    "永太科技": "锂电 化工 新材料",
    "超声电子": "PCB AI硬件 元件",
    "中材科技": "新材料 风电 储能",
    "云赛智联": "算力 数据中心 AI",
    "世运电路": "PCB AI硬件 元件",
    "科华数据": "数据中心 电源 储能",
    "东材科技": "新材料 AI硬件",
    "维科技术": "电池 消费电子",
    "航天电子": "商业航天 军工",
    "大金重工": "风电 电力设备",
    "神剑股份": "新材料 军工",
    "巨轮智能": "机器人 通用设备",
    "多伦科技": "无人驾驶 汽车",
    "大为股份": "半导体 锂电 PCB",
}


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "stock" / "review_stock_pool.xlsx").exists() and (parent / "data" / "workspace").exists():
            return parent
    raise RuntimeError("Cannot locate repo root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
CACHE_DIR = WORKSPACE / "data" / "tail_close_backtest_cache"
DATA_SOURCE_NOTE = "日线：知兔 API；市值：知兔 instrument 总股本 * 当日收盘价"
ZHITU_POOL: Any | None = None


def load_zhitu_pool() -> Any:
    global ZHITU_POOL
    if ZHITU_POOL is not None:
        return ZHITU_POOL
    api_path = REPO_ROOT / "data" / "skills" / "current" / "_shared" / "scripts" / "api_client.py"
    spec = importlib.util.spec_from_file_location("xiaoxie_api_client", api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load API client: {api_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ZHITU_POOL = module.ApiTokenPool(REPO_ROOT)
    return ZHITU_POOL


def code_with_exchange(code: str) -> str:
    return f"{code}.SH" if code.startswith("6") else f"{code}.SZ"


def normalize_date(value: Any) -> str:
    text = str(value or "")[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def display_date(value: str) -> str:
    return value[5:7] + value[8:10] if re.match(r"\d{4}-\d{2}-\d{2}", value) else value


def pct_change(row: dict[str, Any], previous_close: float | None) -> tuple[float, float]:
    close = float(row["c"])
    pc = row.get("pc")
    base = float(pc) if pc not in (None, "", 0) else previous_close
    if not base:
        return 0.0, 0.0
    pct = (close / base - 1) * 100
    return pct, close - base


def fetch_float_shares(code: str) -> float | None:
    data, _meta = load_zhitu_pool().request_zhitu(f"hs/instrument/{code_with_exchange(code)}", timeout=12, pause=0.04)
    if not isinstance(data, dict):
        return None
    value = data.get("tv") or data.get("fv")
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

def fetch_kline(code: str) -> list[dict[str, Any]]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"zhitu_kline_{code}_{START_DATE}_{END_DATE}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    path = (
        f"hs/history/{code_with_exchange(code)}/d/n"
        f"?st={START_DATE.replace('-', '')}&et={END_DATE.replace('-', '')}"
    )
    try:
        data, _meta = load_zhitu_pool().request_zhitu(path, timeout=15, pause=0.04)
    except Exception:
        return []
    rows = []
    previous_close: float | None = None
    for item in data or []:
        if not isinstance(item, dict):
            continue
        try:
            open_ = float(item["o"])
            close = float(item["c"])
            high = float(item["h"])
            low = float(item["l"])
        except (KeyError, TypeError, ValueError):
            continue
        pct, change = pct_change(item, previous_close)
        amp = (high - low) / previous_close * 100 if previous_close else 0.0
        rows.append(
            {
                "date": normalize_date(item.get("t")),
                "open": open_,
                "close": close,
                "high": high,
                "low": low,
                "volume": float(item.get("v") or 0),
                "amount": float(item.get("a") or 0),
                "amp": float(amp),
                "pct": float(pct),
                "change": float(change),
                "turnover": 0.0,
                "data_source": "zhituapi",
            }
        )
        previous_close = close
    cache_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def fetch_market_cap_yi_single(code: str) -> float | None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"zhitu_market_cap_{code}.json"
    if cache_path.exists():
        value = json.loads(cache_path.read_text(encoding="utf-8"))
        return value
    shares = fetch_float_shares(code)
    rows = fetch_kline(code)
    if shares is None or not rows:
        return None
    result = shares * rows[-1]["close"] / 100000000
    cache_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def read_stock_pool() -> list[dict[str, str]]:
    wb = openpyxl.load_workbook(REPO_ROOT / "data" / "stock" / "review_stock_pool.xlsx", data_only=True)
    ws = wb.active
    headers = [str(ws.cell(1, col).value or "").strip() for col in range(1, ws.max_column + 1)]
    fields = ["当前持有", "重点关注", "持续关注"]
    seen = set()
    rows = []
    for row_idx in range(2, ws.max_row + 1):
        values = {headers[col - 1]: ws.cell(row_idx, col).value for col in range(1, ws.max_column + 1)}
        for field in fields:
            name = str(values.get(field) or "").strip()
            if not name or name in seen:
                continue
            code = KNOWN_CODES.get(name)
            if not code:
                continue
            seen.add(name)
            rows.append({"name": name, "code": code, "pool": field, "theme": THEME_MAP.get(name, "")})
    return rows


def hard_filter(stock: dict[str, Any]) -> str | None:
    code = stock["code"]
    name = stock["name"].upper()
    if code.startswith("688"):
        return "科创板剔除"
    if code.startswith(("300", "301")):
        return "创业板剔除"
    if "ST" in name or "退" in name:
        return "ST/退市风险剔除"
    if stock.get("share_count") is None:
        return "缺少知兔总股本剔除"
    return None


def extract_mainlines(date: str) -> list[str]:
    path = WORKSPACE / "outputs" / "daily_reviews" / f"{date}_a_share_review.md"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    out = []
    for line in lines:
        if "主线" not in line:
            continue
        text = re.sub(r"^[\-\s]*主线\s*\d+[:：]\s*", "", line).strip()
        text = re.sub(r"[。；;].*$", "", text)
        out.append(text)
    return out[:3]


def token_set(text: str) -> set[str]:
    raw = re.findall(r"AI硬件|数据中心|商业航天|光通信|光模块|机器人|通用设备|电力设备|电网设备|储能|军工|PCB|CPO|算力|新材料|锂矿|稀土|半导体|元件|通信|电力", text)
    return set(raw)


def mainline_score(stock: dict[str, Any], mainlines: list[str]) -> tuple[int, str]:
    main_tokens = token_set(" ".join(mainlines))
    stock_tokens = token_set(stock.get("theme", ""))
    overlap = sorted(main_tokens & stock_tokens)
    if overlap:
        return 25 + min(len(overlap) * 5, 15), "、".join(overlap)
    return 0, "未匹配"


def has_mainline_match(stock: dict[str, Any], mainlines: list[str]) -> bool:
    return bool(token_set(" ".join(mainlines)) & token_set(stock.get("theme", "")))


def ma(values: list[float], idx: int, n: int) -> float | None:
    if idx + 1 < n:
        return None
    window = values[idx + 1 - n : idx + 1]
    return sum(window) / n


def close_position(row: dict[str, Any]) -> float:
    high, low, close = row["high"], row["low"], row["close"]
    if high <= low:
        return 0.5
    return (close - low) / (high - low)


def score_stock(stock: dict[str, Any], rows: list[dict[str, Any]], idx: int, mainlines: list[str]) -> tuple[int, str, str, str]:
    row = rows[idx]
    closes = [item["close"] for item in rows]
    score = 50
    main_score, matched = mainline_score(stock, mainlines)
    score += main_score
    pos = close_position(row)
    if pos >= 0.67:
        score += 10
    elif pos < 0.35:
        score -= 10
    ma5 = ma(closes, idx, 5)
    ma10 = ma(closes, idx, 10)
    if ma5 and row["close"] > ma5:
        score += 8
    if ma10 and row["close"] > ma10:
        score += 6
    if row["pct"] > 0:
        score += 5
    if row["pct"] > 7:
        score -= 8
    if idx >= 1 and row["amount"] > rows[idx - 1]["amount"] * 0.9:
        score += 5
    if stock["pool"] == "重点关注":
        score += 4
    if stock["pool"] == "当前持有":
        score += 2
    buy_reason = f"主线匹配：{matched}；收盘位置{pos:.0%}；日线近似尾盘买入"
    buy_trigger = "收盘站稳日内中高位，且主线匹配；实际盘中需14:30后不跌回分时均价线"
    sell_rule = "次日早盘按开盘价近似卖出；实盘若高开冲高无量/跌破开盘价/跌破分时均价线则卖出"
    return max(0, min(100, score)), buy_reason, buy_trigger, sell_rule


def trading_dates(history: dict[str, list[dict[str, Any]]]) -> list[str]:
    dates = sorted({row["date"] for rows in history.values() for row in rows})
    review_dates = {
        path.name[:10]
        for path in (WORKSPACE / "outputs" / "daily_reviews").glob("*_a_share_review.md")
        if path.name[:10] >= START_DATE and path.name[:10] <= END_DATE
    }
    return [date for date in dates if date in review_dates]


def build_backtest() -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    stocks = read_stock_pool()
    for stock in stocks:
        stock["share_count"] = fetch_float_shares(stock["code"])
        time.sleep(0.04)
    stocks = [stock for stock in stocks if hard_filter(stock) is None]
    history = {}
    for stock in stocks:
        history[stock["code"]] = fetch_kline(stock["code"])
        time.sleep(0.05)

    date_list = trading_dates(history)
    trades = []
    rejected_days = []
    for date in date_list:
        next_dates = [item for item in date_list if item > date]
        if not next_dates:
            continue
        next_date = next_dates[0]
        mainlines = extract_mainlines(date)
        ranked = []
        for stock in stocks:
            rows = history.get(stock["code"], [])
            idx_map = {row["date"]: i for i, row in enumerate(rows)}
            if date not in idx_map or next_date not in idx_map:
                continue
            idx = idx_map[date]
            market_cap_yi = stock["share_count"] * rows[idx]["close"] / 100000000
            if market_cap_yi < 100:
                continue
            if mainlines and not has_mainline_match(stock, mainlines):
                continue
            score, reason, trigger, sell_rule = score_stock(stock, rows, idx, mainlines)
            if score < 68:
                continue
            ranked.append((score, stock, rows[idx], rows[idx_map[next_date]], market_cap_yi, reason, trigger, sell_rule))
        ranked.sort(key=lambda item: item[0], reverse=True)
        picks = ranked[:MAX_PICK]
        if not picks:
            rejected_days.append({"date": date, "reason": "无候选达到尾盘隔夜买入阈值", "candidate_count": 0})
            continue
        weight = round(1 / len(picks), 4)
        for score, stock, buy_row, sell_row, market_cap_yi, reason, trigger, sell_rule in picks:
            buy_price = buy_row["close"]
            sell_price = sell_row["open"]
            ret = (sell_price / buy_price - 1) * 100
            trades.append(
                {
                    "buy_date": date,
                    "sell_date": next_date,
                    "stock": stock["name"],
                    "code": stock["code"],
                    "pool": stock["pool"],
                    "theme": stock["theme"],
                    "market_cap_yi": round(market_cap_yi, 2),
                    "score": score,
                    "weight": weight,
                    "buy_price": buy_price,
                    "sell_price": sell_price,
                    "return_pct": ret,
                    "weighted_return_pct": ret * weight,
                    "win": ret > 0,
                    "mainlines": "；".join(mainlines),
                    "buy_reason": reason,
                    "buy_trigger": trigger,
                    "sell_rule": sell_rule,
                    "risk_note": "日线近似回测：买入价=当日收盘价，卖出价=次日开盘价；非分钟级精确尾盘回测",
                }
            )
    summary = summarize(trades)
    return trades, summary, rejected_days


def summarize(trades: list[dict[str, Any]]) -> dict[str, Any]:
    days = sorted({trade["buy_date"] for trade in trades})
    day_returns = []
    for day in days:
        day_trades = [trade for trade in trades if trade["buy_date"] == day]
        day_returns.append(sum(trade["weighted_return_pct"] for trade in day_trades))
    wins = [trade for trade in trades if trade["win"]]
    return {
        "trade_count": len(trades),
        "day_count": len(days),
        "win_count": len(wins),
        "loss_count": len(trades) - len(wins),
        "win_rate": len(wins) / len(trades) * 100 if trades else 0,
        "avg_trade_return": sum(trade["return_pct"] for trade in trades) / len(trades) if trades else 0,
        "avg_day_return": sum(day_returns) / len(day_returns) if day_returns else 0,
        "total_compound_return": compound(day_returns),
        "best_trade": max((trade["return_pct"] for trade in trades), default=0),
        "worst_trade": min((trade["return_pct"] for trade in trades), default=0),
    }


def compound(day_returns: list[float]) -> float:
    value = 1.0
    for ret in day_returns:
        value *= 1 + ret / 100
    return (value - 1) * 100


def write_excel(path: Path, trades: list[dict[str, Any]], summary: dict[str, Any], rejected_days: list[dict[str, Any]]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "回测汇总"
    summary_rows = [
        ("回测名称", "尾盘隔夜超短 知兔数据优先诊断回测"),
        ("回测区间", f"{display_date(START_DATE)} 至 {display_date(END_DATE)}"),
        ("数据来源", DATA_SOURCE_NOTE),
        ("选股范围", "review_stock_pool.xlsx 当前持有/重点关注/持续关注"),
        ("硬过滤", "去除科创、创业、ST、总市值小于100亿"),
        ("主线条件", "只选择与当日复盘主线板块有标签交集的股票"),
        ("买入价格", "当日收盘价近似尾盘买入"),
        ("卖出价格", "次日开盘价近似早盘卖出"),
        ("每日选股数量", "0-3只，不强行交易"),
        ("每日分仓", "等权分仓"),
        ("交易笔数", summary["trade_count"]),
        ("交易日数", summary["day_count"]),
        ("胜率", f"{summary['win_rate']:.2f}%"),
        ("平均单笔收益", f"{summary['avg_trade_return']:.2f}%"),
        ("平均单日组合收益", f"{summary['avg_day_return']:.2f}%"),
        ("区间复利收益", f"{summary['total_compound_return']:.2f}%"),
        ("最好单笔", f"{summary['best_trade']:.2f}%"),
        ("最差单笔", f"{summary['worst_trade']:.2f}%"),
        ("风险说明", "该表用于模型回测与纪律训练，不构成投资建议；缺少14:30-15:00分钟数据，因此不是精确尾盘成交回测。"),
    ]
    for row in summary_rows:
        ws.append(row)
    style_sheet(ws)

    detail = wb.create_sheet("交易明细")
    headers = [
        "买入日",
        "卖出日",
        "股票",
        "代码",
        "股票池",
        "主题",
        "总市值亿",
        "评分",
        "分仓",
        "买入价",
        "卖出价",
        "收益率%",
        "加权收益%",
        "是否盈利",
        "当日主线",
        "选股理由",
        "买入触发",
        "卖出规则",
        "风险备注",
    ]
    detail.append(headers)
    for trade in trades:
        detail.append(
            [
                display_date(trade["buy_date"]),
                display_date(trade["sell_date"]),
                trade["stock"],
                trade["code"],
                trade["pool"],
                trade["theme"],
                trade["market_cap_yi"],
                trade["score"],
                trade["weight"],
                trade["buy_price"],
                trade["sell_price"],
                round(trade["return_pct"], 2),
                round(trade["weighted_return_pct"], 2),
                "是" if trade["win"] else "否",
                trade["mainlines"],
                trade["buy_reason"],
                trade["buy_trigger"],
                trade["sell_rule"],
                trade["risk_note"],
            ]
        )
    style_sheet(detail)

    rejects = wb.create_sheet("未交易日")
    rejects.append(["日期", "原因", "候选数量"])
    for item in rejected_days:
        rejects.append([display_date(item["date"]), item["reason"], item["candidate_count"]])
    style_sheet(rejects)
    wb.save(path)


def style_sheet(ws) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    if ws.max_row >= 1:
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for col in range(1, ws.max_column + 1):
        values = [str(ws.cell(row, col).value or "") for row in range(1, min(ws.max_row, 80) + 1)]
        width = min(max(max((len(value) for value in values), default=8) + 2, 10), 42)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest tail-close overnight scalp from May 2026.")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tail_close_overnight_backtest_0501_0529.xlsx")
    args = parser.parse_args()
    trades, summary, rejected_days = build_backtest()
    write_excel(args.output, trades, summary, rejected_days)
    print(json.dumps({"output": str(args.output), **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
