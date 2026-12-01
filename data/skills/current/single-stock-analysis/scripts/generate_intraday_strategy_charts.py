from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "WORKSPACE.md").exists():
            return parent
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent / "data" / "workspace"
    raise RuntimeError("Cannot locate ReviewStock workspace root")


WORKSPACE = find_workspace()
OUT_DIR = WORKSPACE / "outputs" / "strategy_charts"
RAW_DIR = WORKSPACE / "data" / "daily_data"


@dataclass(frozen=True)
class StockConfig:
    name: str
    code: str
    market: str
    slug: str
    title_suffix: str
    model: str
    strong_action: str
    middle_action: str
    defense_action: str


STOCKS: dict[str, StockConfig] = {
    "002046": StockConfig(
        name="国机精工",
        code="002046",
        market="sz",
        slug="guojijinggong",
        title_suffix="机器人 + N字反包",
        model="强势修复 / N字第三笔验证",
        strong_action="放量站稳分时高点，偏持仓验证；不追直线，等回踩承接。",
        middle_action="守住均价与昨收，说明资金还在；跌回均价下方先降追涨冲动。",
        defense_action="跌破昨收且无法回收，视为强修复失败，等待下一次主动拉升。",
    ),
    "002471": StockConfig(
        name="中超控股",
        code="002471",
        market="sz",
        slug="zhongchao",
        title_suffix="电力设备 + 军工 + 商业航天",
        model="深蹲起跳 / 破箱修复验证",
        strong_action="先收复昨收，再看MA7；没有主动拉升，不做左侧加仓。",
        middle_action="围绕均价震荡只算修复观察，必须等主力分时拉升确认。",
        defense_action="跌破日内低点或前低无承接，优先控制回撤，不赌起跳。",
    ),
    "600580": StockConfig(
        name="卧龙电驱",
        code="600580",
        market="sh",
        slug="wolongdianqu",
        title_suffix="机器人 + 大市值低位建仓",
        model="低位建仓 / 坑洗验证",
        strong_action="放量突破分时高点，说明资金继续拿货；追高前等回踩确认。",
        middle_action="横盘守均价属于底仓承接，重点看尾盘是否被砸回。",
        defense_action="跌破昨收且放量走弱，先按低位试盘失败处理。",
    ),
}


def http_json(url: str, timeout: int = 15) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
    return json.loads(raw)


def market_prefix(config: StockConfig) -> str:
    return f"{config.market}{config.code}"


def secid(config: StockConfig) -> str:
    return ("1" if config.market == "sh" else "0") + "." + config.code


def fetch_tencent_minute(config: StockConfig) -> dict[str, Any]:
    code = market_prefix(config)
    url = "https://web.ifzq.gtimg.cn/appstock/app/minute/query?" + urllib.parse.urlencode({"code": code})
    data = http_json(url)
    payload = (((data.get("data") or {}).get(code) or {}).get("data") or {})
    rows = payload.get("data") or []
    if not rows:
        raise RuntimeError(f"No Tencent minute data for {code}")
    return {"url": url, "raw": data, "rows": rows, "date": payload.get("date")}


def fetch_quote(config: StockConfig) -> dict[str, Any]:
    fields = "f43,f44,f45,f46,f47,f48,f57,f58,f60,f168,f169,f170"
    url = f"https://push2.eastmoney.com/api/qt/stock/get?secid={secid(config)}&fields={fields}"
    data = http_json(url)
    quote = data.get("data") or {}

    def scaled(key: str) -> float | None:
        value = quote.get(key)
        if value in (None, "-", ""):
            return None
        return float(value) / 100

    return {
        "url": url,
        "current": scaled("f43"),
        "high": scaled("f44"),
        "low": scaled("f45"),
        "open": scaled("f46"),
        "prevClose": scaled("f60"),
        "pct": float(quote.get("f170") or 0) / 100,
        "amount": float(quote.get("f48") or 0),
        "name": quote.get("f58") or config.name,
    }


def fetch_daily(config: StockConfig) -> list[dict[str, Any]]:
    params = {
        "secid": secid(config),
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": "101",
        "fqt": "1",
        "beg": "20250101",
        "end": "20500101",
    }
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get?" + urllib.parse.urlencode(params)
    data = http_json(url)
    klines = ((data.get("data") or {}).get("klines") or [])
    rows: list[dict[str, Any]] = []
    for line in klines:
        parts = line.split(",")
        if len(parts) < 6:
            continue
        rows.append(
            {
                "date": parts[0],
                "open": float(parts[1]),
                "close": float(parts[2]),
                "high": float(parts[3]),
                "low": float(parts[4]),
                "amount": float(parts[6]) if len(parts) > 6 else None,
            }
        )
    if not rows:
        rows = load_cached_daily(config)
    return rows


def load_cached_daily(config: StockConfig) -> list[dict[str, Any]]:
    suffix = ".SH" if config.market == "sh" else ".SZ"
    candidates = sorted(RAW_DIR.glob(f"*/raw/stock_{config.code}{suffix}_history.json"), reverse=True)
    if not candidates:
        return []
    data = json.loads(candidates[0].read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for item in data:
        close = item.get("c") or item.get("close")
        if close is None:
            continue
        rows.append(
            {
                "date": str(item.get("d") or item.get("date") or ""),
                "open": float(item.get("o") or item.get("open") or close),
                "close": float(close),
                "high": float(item.get("h") or item.get("high") or close),
                "low": float(item.get("l") or item.get("low") or close),
                "amount": float(item.get("a") or item.get("amount") or 0),
            }
        )
    return rows


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def ma(rows: list[dict[str, Any]], n: int) -> float | None:
    closes = [float(row["close"]) for row in rows[-n:] if row.get("close") is not None]
    return mean(closes) if len(closes) >= min(n, len(rows)) else None


def parse_minute_rows(rows: list[str]) -> list[dict[str, Any]]:
    parsed: list[dict[str, Any]] = []
    for line in rows:
        parts = line.split()
        if len(parts) < 4:
            continue
        t = parts[0]
        parsed.append({"time": f"{t[:2]}:{t[2:]}", "price": float(parts[1]), "volume": float(parts[2]), "amount": float(parts[3])})
    return parsed


def fmt_price(value: float | None) -> str:
    return "--" if value is None else f"{value:.2f}"


def fmt_pct(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value:+.2f}%"


def escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def y_for(price: float, price_min: float, price_max: float, chart_y: float, chart_h: float) -> float:
    if math.isclose(price_max, price_min):
        return chart_y + chart_h / 2
    return chart_y + (price_max - price) / (price_max - price_min) * chart_h


def build_levels(config: StockConfig, quote: dict[str, Any], stats: dict[str, Any]) -> list[dict[str, Any]]:
    current = stats["current"]
    avg = stats["avg"]
    high = stats["high"]["price"]
    low = stats["low"]["price"]
    prev = quote.get("prevClose") or stats.get("prevClose")
    ma7 = stats.get("ma7")
    ma21 = stats.get("ma21")
    if config.code == "002471":
        return [
            {"label": f"{fmt_price(ma21)} MA21", "price": ma21, "color": "purple", "zone": "MA21中期压力区"},
            {"label": f"{fmt_price(ma7)} MA7", "price": ma7, "color": "red", "zone": "强修复压力区"},
            {"label": f"{fmt_price(prev)} 昨收", "price": prev, "color": "orange", "zone": "昨收修复线"},
            {"label": f"{fmt_price(avg)} 均价", "price": avg, "color": "blue", "zone": "均价修复区"},
            {"label": f"{fmt_price(low)} 日低", "price": low, "color": "green", "zone": "防守观察区"},
        ]
    if config.code == "600580":
        return [
            {"label": f"{fmt_price(high)} 高点", "price": high, "color": "red", "zone": "强势突破区"},
            {"label": f"{fmt_price(avg)} 均价", "price": avg, "color": "blue", "zone": "底仓承接区"},
            {"label": f"{fmt_price(prev)} 昨收", "price": prev, "color": "orange", "zone": "试盘成败线"},
            {"label": f"{fmt_price(ma21)} MA21", "price": ma21, "color": "purple", "zone": "趋势支撑区"},
            {"label": f"{fmt_price(low)} 日低", "price": low, "color": "green", "zone": "防守观察区"},
        ]
    return [
        {"label": f"{fmt_price(high)} 高点", "price": high, "color": "red", "zone": "强势确认区"},
        {"label": f"{fmt_price(avg)} 均价", "price": avg, "color": "blue", "zone": "分时承接区"},
        {"label": f"{fmt_price(ma21)} MA21", "price": ma21, "color": "purple", "zone": "趋势验证区"},
        {"label": f"{fmt_price(prev)} 昨收", "price": prev, "color": "orange", "zone": "强弱分界线"},
        {"label": f"{fmt_price(low)} 日低", "price": low, "color": "green", "zone": "防守观察区"},
    ]


def render_svg(config: StockConfig, date: str, points: list[dict[str, Any]], quote: dict[str, Any], stats: dict[str, Any]) -> str:
    width, height = 2048, 1152
    chart_x, chart_y, chart_w, chart_h = 256.0, 206.0, 1016.0, 698.0
    prices = [p["price"] for p in points]
    levels = [l for l in build_levels(config, quote, stats) if l.get("price") is not None]
    level_prices = [float(l["price"]) for l in levels]
    pad = max((max(prices + level_prices) - min(prices + level_prices)) * 0.12, 0.03)
    price_min = min(prices + level_prices) - pad
    price_max = max(prices + level_prices) + pad

    def x_for(i: int) -> float:
        return chart_x + (i / max(1, len(points) - 1)) * chart_w

    poly = " ".join(f"{x_for(i):.1f},{y_for(p['price'], price_min, price_max, chart_y, chart_h):.1f}" for i, p in enumerate(points))
    high_index = max(range(len(points)), key=lambda i: points[i]["price"])
    low_index = min(range(len(points)), key=lambda i: points[i]["price"])
    current = points[-1]

    color_map = {
        "red": "#e5252a",
        "blue": "#2d70ff",
        "green": "#16a34a",
        "orange": "#ff7a1a",
        "gray": "#66758a",
        "purple": "#8b45ff",
    }

    level_lines = []
    label_y_used: list[float] = []
    for level in sorted(levels, key=lambda item: float(item["price"]), reverse=True):
        y = y_for(float(level["price"]), price_min, price_max, chart_y, chart_h)
        label_y = max(chart_y + 8, min(chart_y + chart_h - 28, y - 14))
        for used in label_y_used:
            if abs(label_y - used) < 34:
                label_y += 34
        label_y_used.append(label_y)
        color = color_map[level["color"]]
        dash = ' stroke-dasharray="24 20"' if level["color"] in {"purple", "gray"} else ""
        level_lines.append(f'<line x1="{chart_x}" y1="{y:.1f}" x2="{chart_x + chart_w}" y2="{y:.1f}" stroke="{color}" stroke-width="2.2"{dash}/>')
        level_lines.append(f'<rect x="86" y="{label_y:.1f}" width="164" height="28" fill="#fff" stroke="{color}" stroke-width="2"/>')
        level_lines.append(f'<text x="96" y="{label_y + 22:.1f}" class="text {level["color"]} small" font-weight="800">{escape(level["label"])}</text>')
        level_lines.append(f'<line x1="250" y1="{y:.1f}" x2="{chart_x}" y2="{y:.1f}" stroke="{color}" stroke-width="2"/>')

    zone_text = []
    for i, level in enumerate(levels[:5]):
        y = y_for(float(level["price"]), price_min, price_max, chart_y, chart_h)
        zone_text.append(
            f'<text x="{580 + (i % 2) * 280}" y="{max(chart_y + 46, min(chart_y + chart_h - 30, y - 18)):.1f}" '
            f'class="text {level["color"]}" font-size="28" font-weight="800">{escape(level["zone"])}</text>'
        )

    branches = [
        ("强确认", config.strong_action, "#ffe1e1", "#f53036", "red"),
        ("中段验证", config.middle_action, "#e7f0ff", "#2d70ff", "blue"),
        ("防守纪律", config.defense_action, "#eefbf0", "#16a34a", "green"),
    ]
    branch_svg = []
    for i, (title, body, fill, stroke, cls) in enumerate(branches):
        y = 224 + i * 238
        branch_svg.append(f'<rect x="1406" y="{y}" width="550" height="210" rx="20" fill="{fill}" stroke="{stroke}" stroke-width="3"/>')
        branch_svg.append(f'<text x="1438" y="{y + 58}" class="text {cls} box-title">{escape(title)}</text>')
        chunks = split_text(body, 18)
        for j, chunk in enumerate(chunks[:3]):
            branch_svg.append(f'<text x="1438" y="{y + 108 + j * 42}" class="text muted mid">{escape(chunk)}</text>')

    high_point = points[high_index]
    low_point = points[low_index]
    high_x = x_for(high_index)
    low_x = x_for(low_index)
    cur_x = x_for(len(points) - 1)
    high_y = y_for(high_point["price"], price_min, price_max, chart_y, chart_h)
    low_y = y_for(low_point["price"], price_min, price_max, chart_y, chart_h)
    cur_y = y_for(current["price"], price_min, price_max, chart_y, chart_h)
    amount_yi = (current.get("amount") or quote.get("amount") or 0) / 100_000_000

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <style>
      .title{{font-family:"Microsoft YaHei","Noto Sans SC",Arial,sans-serif;font-weight:800;fill:#071426}}
      .text{{font-family:"Microsoft YaHei","Noto Sans SC",Arial,sans-serif;fill:#071426}}
      .muted{{fill:#56657a}}.red{{fill:#e5252a}}.blue{{fill:#2d70ff}}.green{{fill:#16a34a}}.orange{{fill:#ff7a1a}}.gray{{fill:#66758a}}.purple{{fill:#8b45ff}}
      .card{{fill:#fffdf8;stroke:#eadcc7;stroke-width:2.2}}.panel-title{{font-size:31px;font-weight:800}}.box-title{{font-size:34px;font-weight:800}}.small{{font-size:22px}}.mid{{font-size:26px}}.big{{font-size:40px;font-weight:800}}
    </style>
  </defs>
  <rect width="{width}" height="{height}" fill="#f7f2eb"/>
  <text x="78" y="74" class="title" font-size="44">{escape(config.name)} {config.code}：日内策略图</text>
  <text x="78" y="126" class="text muted" font-size="24">{date} 盘中 · 截至 {current["time"]} · 当前 {current["price"]:.2f} / {fmt_pct(quote.get("pct"))} · 成交额约 {amount_yi:.2f} 亿 · {escape(config.title_suffix)}</text>
  <rect x="56" y="140" width="1272" height="854" rx="26" class="card"/>
  <rect x="1368" y="140" width="624" height="854" rx="26" class="card"/>
  <text x="90" y="194" class="title panel-title">分时图：价格线、均价线与策略价位</text>
  <rect x="{chart_x}" y="{chart_y}" width="{chart_w}" height="{chart_h}" fill="#fbfdff" stroke="#d8dee8" stroke-width="2"/>
  {chr(10).join(level_lines)}
  <text x="228" y="952" class="text muted small">09:30</text>
  <text x="502" y="952" class="text muted small">10:30</text>
  <text x="777" y="952" class="text muted small">11:30</text>
  <text x="1010" y="952" class="text muted small">13:30</text>
  <text x="1244" y="952" class="text muted small">{current["time"]}</text>
  <polyline fill="none" stroke="#0c4064" stroke-width="8" stroke-linejoin="round" stroke-linecap="round" points="{poly}"/>
  <polyline fill="none" stroke="#24aee8" stroke-width="4" stroke-linejoin="round" stroke-linecap="round" points="{poly}"/>
  <circle cx="{high_x:.1f}" cy="{high_y:.1f}" r="8" fill="#e5252a"/>
  <text x="{max(chart_x, high_x - 70):.1f}" y="{max(chart_y + 24, high_y - 18):.1f}" class="text red small" font-weight="800">高点 {high_point["price"]:.2f}</text>
  <circle cx="{low_x:.1f}" cy="{low_y:.1f}" r="8" fill="#16a34a"/>
  <text x="{min(chart_x + chart_w - 150, low_x + 18):.1f}" y="{min(chart_y + chart_h - 8, low_y + 34):.1f}" class="text green small" font-weight="800">低点 {low_point["price"]:.2f}</text>
  <circle cx="{cur_x:.1f}" cy="{cur_y:.1f}" r="9" fill="#2d70ff"/>
  <text x="{cur_x - 110:.1f}" y="{max(chart_y + 24, cur_y - 22):.1f}" class="text blue small" font-weight="800">当前 {current["price"]:.2f}</text>
  {chr(10).join(zone_text)}
  <text x="1402" y="194" class="title panel-title">操作分支：只保留核心动作</text>
  {chr(10).join(branch_svg)}
  <rect x="1406" y="936" width="550" height="32" rx="16" fill="#071426" opacity="0.9"/>
  <text x="1430" y="959" class="text" font-size="20" fill="#fff">模型：{escape(config.model)} · 仅供复盘和纪律训练</text>
</svg>
'''


def split_text(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def generate(config: StockConfig, run_date: str) -> dict[str, Any]:
    minute = fetch_tencent_minute(config)
    quote = fetch_quote(config)
    daily = fetch_daily(config)
    points = parse_minute_rows(minute["rows"])
    if not points:
        raise RuntimeError(f"No parsed minute points for {config.code}")
    amount = points[-1]["amount"]
    avg = amount / (points[-1]["volume"] * 100) if points[-1]["volume"] else None
    high_point = max(points, key=lambda p: p["price"])
    low_point = min(points, key=lambda p: p["price"])
    if minute.get("date"):
        run_date = datetime.strptime(str(minute["date"]), "%Y%m%d").strftime("%Y-%m-%d")
    stats = {
        "stock": config.name,
        "code": config.code,
        "date": run_date,
        "time": points[-1]["time"],
        "current": points[-1]["price"],
        "pct": quote.get("pct"),
        "amountYi": amount / 100_000_000,
        "high": high_point,
        "low": low_point,
        "avg": avg,
        "prevClose": quote.get("prevClose"),
        "ma5": ma(daily, 5),
        "ma7": ma(daily, 7),
        "ma21": ma(daily, 21),
        "ma55": ma(daily, 55),
        "rows": len(points),
        "dataSource": "Tencent minute + Eastmoney quote/kline",
    }
    svg = render_svg(config, run_date, points, quote, stats)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    prefix = f"{run_date}_{config.slug}_{config.code}_intraday_strategy"
    svg_path = OUT_DIR / f"{prefix}.svg"
    json_path = OUT_DIR / f"{prefix}.json"
    stats["output"] = str(svg_path)
    stats["json"] = str(json_path)
    svg_path.write_text(svg, encoding="utf-8")
    json_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    parser.add_argument("codes", nargs="*", default=["002046", "002471", "600580"])
    args = parser.parse_args()
    results = []
    for code in args.codes:
        if code not in STOCKS:
            raise SystemExit(f"Unsupported code: {code}")
        results.append(generate(STOCKS[code], args.date))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
