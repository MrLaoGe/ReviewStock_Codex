import json
import math
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "WORKSPACE.md").exists():
            return parent
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent / "data" / "workspace"
    raise RuntimeError("Cannot locate ReviewStock workspace root")


ROOT = find_workspace()
OUT = ROOT / "data" / "daily_data" / "2026-05-26" / "derived" / "tau_law_selection.json"

VOLUME_BASELINE_DAYS = 10
VOLUME_RECENT_DAYS = 3
VOLUME_DAILY_THRESHOLD = 1.35
VOLUME_AVG_THRESHOLD = 1.50

ACTIVE_REFINANCING_KEYWORDS = (
    "定增",
    "向特定对象发行",
    "非公开发行",
    "再融资",
    "募集说明书",
    "发行预案",
    "审核问询",
    "问询函回复",
    "同意注册",
    "注册批复",
    "发行期首日",
)

REFINANCING_DONE_KEYWORDS = (
    "发行结果",
    "新增股份上市",
    "发行完成",
    "募资完成",
    "终止",
    "撤回",
)


@dataclass
class Candidate:
    name: str
    code: str
    branch: str
    reason: str
    risk_note: str = "待核查"


CANDIDATES = [
    Candidate("沪电股份", "002463", "高速PCB/AI服务器PCB", "AI服务器高速PCB核心标的，直接对应系统级高速互连与信号传输效率。"),
    Candidate("深南电路", "002916", "PCB/IC载板/封装基板", "PCB、封装基板和电子装联能力兼具，贴近芯片到系统互连链条。"),
    Candidate("生益科技", "600183", "覆铜板/高速材料", "高速高频覆铜板材料是PCB信号完整性和高速传输的上游基础。"),
    Candidate("胜宏科技", "300476", "PCB", "创业板，概念相关但按规则硬过滤。"),
    Candidate("兴森科技", "002436", "IC载板/PCB", "IC载板与PCB方向，贴近先进封装和高速互连。"),
    Candidate("景旺电子", "603228", "PCB", "多层PCB与通信/服务器应用相关，属于高速互连基础环节。"),
    Candidate("鹏鼎控股", "002938", "PCB/高端电子电路", "高端PCB龙头之一，偏消费电子但具备高端电子电路产业基础。"),
    Candidate("方正科技", "600601", "PCB", "PCB制造，概念相关但需验证市值和趋势质量。"),
    Candidate("东山精密", "002384", "PCB/FPC/电子制造", "电子电路和精密制造能力，承接AI硬件链条外溢。"),
    Candidate("长电科技", "600584", "封测/先进封装", "封测龙头，先进封装对应逻辑折叠和系统集成效率提升。"),
    Candidate("通富微电", "002156", "封测/先进封装", "封测与Chiplet/高性能计算封装相关，属于后摩尔系统集成方向。"),
    Candidate("华天科技", "002185", "封测", "封测平台型标的，受益先进封装国产化。"),
    Candidate("士兰微", "600460", "IDM/功率半导体", "功率器件与系统能耗控制相关，但不如封装/互连直接。"),
    Candidate("兆易创新", "603986", "存储/MCU", "存储与芯片国产化相关，统一内存/系统效率方向有边际关联。"),
    Candidate("澜起科技", "688008", "内存接口芯片", "科创板，概念高度相关但按规则硬过滤。"),
    Candidate("寒武纪", "688256", "AI芯片", "科创板，概念相关但按规则硬过滤。"),
    Candidate("海光信息", "688041", "CPU/GPU", "科创板，概念相关但按规则硬过滤。"),
    Candidate("中科曙光", "603019", "算力服务器/HPC", "系统级算力平台，直接承接用系统协同提升有效算力的方向。"),
    Candidate("浪潮信息", "000977", "AI服务器", "AI服务器龙头之一，系统架构、内存、总线和散热电源均相关。"),
    Candidate("工业富联", "601138", "AI服务器/高速制造", "AI服务器制造平台，系统级协同与高速互连落地载体。"),
    Candidate("紫光股份", "000938", "ICT设备/服务器网络", "新华三服务器和网络设备，贴近系统架构和高速网络。"),
    Candidate("中国长城", "000066", "国产计算/服务器", "国产计算平台，系统级替代逻辑相关。"),
    Candidate("拓维信息", "002261", "华为昇腾/算力", "华为算力生态相关，偏应用与服务器生态。"),
    Candidate("科华数据", "002335", "数据中心电源", "高算力带来功耗提升，电源与数据中心基础设施受益。"),
    Candidate("英维克", "002837", "液冷/温控", "功耗提升后的液冷温控方向，韬定律外溢到散热。"),
    Candidate("高澜股份", "300499", "液冷", "创业板，概念相关但按规则硬过滤。"),
    Candidate("飞荣达", "300602", "散热/电磁屏蔽", "创业板，概念相关但按规则硬过滤。"),
    Candidate("沃尔核材", "002130", "高速铜缆/电子材料", "高速线缆和电子材料方向，受益铜互连和高速传输。"),
    Candidate("神宇股份", "300563", "高速线缆", "创业板，概念相关但按规则硬过滤。"),
    Candidate("博创科技", "300548", "光通信", "创业板，按规则默认排除，除非用户明确允许。"),
    Candidate("新易盛", "300502", "光模块/CPO", "创业板，按规则默认排除，除非用户明确允许。"),
    Candidate("中际旭创", "300308", "光模块/CPO", "创业板，按规则默认排除，除非用户明确允许。"),
    Candidate("天孚通信", "300394", "光通信", "创业板，按规则默认排除，除非用户明确允许。"),
    Candidate("瑞可达", "688800", "高速连接器", "科创板，概念相关但按规则硬过滤。"),
    Candidate("鼎通科技", "688668", "高速连接器", "科创板，概念相关但按规则硬过滤。"),
]


def http_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    last_error = None
    for _ in range(3):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            time.sleep(0.8)
    raise last_error


def market_prefix(code: str) -> str:
    return "1" if code.startswith("6") else "0"


def fetch_quotes():
    url = (
        "https://push2.eastmoney.com/api/qt/clist/get?"
        "pn=1&pz=6000&po=1&np=1&ut=bd1d9ddb04089700cf9c27f6f7426281"
        "&fltt=2&invt=2&fid=f3&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
        "&fields=f12,f14,f2,f3,f6,f20,f21"
    )
    data = http_json(url)
    return {row["f12"]: row for row in data["data"]["diff"]}


def fetch_klines(code: str):
    secid = f"{market_prefix(code)}.{code}"
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}"
        "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
        "&klt=101&fqt=1&beg=20250101&end=20260526"
    )
    last_error = None
    data = None
    for _ in range(5):
        try:
            data = http_json(url)
            break
        except Exception as exc:
            last_error = exc
            time.sleep(2)
    if data is None:
        raise last_error
    rows = []
    for line in (data.get("data") or {}).get("klines", []):
        p = line.split(",")
        rows.append(
            {
                "date": p[0],
                "open": float(p[1]),
                "close": float(p[2]),
                "high": float(p[3]),
                "low": float(p[4]),
                "volume": float(p[5]),
                "amount": float(p[6]),
                "pct": float(p[8]),
            }
        )
    return rows


def ma(values, n):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def has_active_refinancing_pressure(*texts: str) -> bool:
    text = " ".join(part for part in texts if part)
    if not text:
        return False
    has_active = any(keyword in text for keyword in ACTIVE_REFINANCING_KEYWORDS)
    has_done = any(keyword in text for keyword in REFINANCING_DONE_KEYWORDS)
    return has_active and not has_done


def volume_overheat(amounts: list[float]) -> tuple[bool, dict[str, float | None]]:
    need = VOLUME_BASELINE_DAYS + VOLUME_RECENT_DAYS
    if len(amounts) < need:
        return False, {
            "baseline_amount": None,
            "recent3_avg_amount": None,
            "recent3_avg_ratio": None,
            "recent3_min_ratio": None,
        }
    baseline_values = amounts[-need:-VOLUME_RECENT_DAYS]
    recent_values = amounts[-VOLUME_RECENT_DAYS:]
    baseline = sum(baseline_values) / len(baseline_values)
    recent_avg = sum(recent_values) / len(recent_values)
    if baseline <= 0:
        return False, {
            "baseline_amount": baseline,
            "recent3_avg_amount": recent_avg,
            "recent3_avg_ratio": None,
            "recent3_min_ratio": None,
        }
    recent_ratios = [value / baseline for value in recent_values]
    recent_avg_ratio = recent_avg / baseline
    recent_min_ratio = min(recent_ratios)
    is_overheat = (
        all(ratio >= VOLUME_DAILY_THRESHOLD for ratio in recent_ratios)
        and recent_avg_ratio >= VOLUME_AVG_THRESHOLD
    )
    return is_overheat, {
        "baseline_amount": baseline,
        "recent3_avg_amount": recent_avg,
        "recent3_avg_ratio": recent_avg_ratio,
        "recent3_min_ratio": recent_min_ratio,
    }


def analyze(c: Candidate, quote, rows):
    closes = [r["close"] for r in rows]
    amounts = [r["amount"] for r in rows]
    ma7 = ma(closes, 7)
    ma21 = ma(closes, 21)
    ma55 = ma(closes, 55)
    amount5 = ma(amounts, 5)
    amount10 = ma(amounts, 10)
    last = rows[-1] if rows else {}
    prev = rows[-2] if len(rows) > 1 else {}
    high20 = max(r["high"] for r in rows[-20:]) if len(rows) >= 20 else None
    low20 = min(r["low"] for r in rows[-20:]) if len(rows) >= 20 else None
    high60 = max(r["high"] for r in rows[-60:]) if len(rows) >= 60 else None
    low60 = min(r["low"] for r in rows[-60:]) if len(rows) >= 60 else None
    ret20 = (last["close"] / rows[-21]["close"] - 1) * 100 if len(rows) >= 21 else None
    ret60 = (last["close"] / rows[-61]["close"] - 1) * 100 if len(rows) >= 61 else None
    three_day_volume_overheat, volume_stats = volume_overheat(amounts)
    board = "科创板" if c.code.startswith(("688", "689")) else "创业板" if c.code.startswith(("300", "301", "302")) else "主板"
    mkt_cap_yi = quote.get("f20", 0) / 100000000 if quote else None
    float_cap_yi = quote.get("f21", 0) / 100000000 if quote else None
    close = quote.get("f2") if quote else last.get("close")
    pct = quote.get("f3") if quote else last.get("pct")
    if quote:
        amount_yi = quote.get("f6", 0) / 100000000
    elif last:
        amount_yi = last.get("amount", 0) / 100000000
    else:
        amount_yi = None
    hard_filter = []
    if board != "主板":
        hard_filter.append(board)
    if mkt_cap_yi is not None and mkt_cap_yi < 200:
        hard_filter.append("市值低于200亿")
    if has_active_refinancing_pressure(c.reason, c.risk_note):
        hard_filter.append("活跃定增/再融资压价风险")
    if three_day_volume_overheat:
        hard_filter.append(
            f"近3日放量过热: 日均>前{VOLUME_BASELINE_DAYS}日{VOLUME_DAILY_THRESHOLD:.0%}, "
            f"3日均量>前{VOLUME_BASELINE_DAYS}日{VOLUME_AVG_THRESHOLD:.0%}"
        )
    direct_score = {
        "高速PCB/AI服务器PCB": 95,
        "PCB/IC载板/封装基板": 92,
        "覆铜板/高速材料": 88,
        "IC载板/PCB": 86,
        "封测/先进封装": 86,
        "AI服务器": 84,
        "AI服务器/高速制造": 83,
        "高速铜缆/电子材料": 82,
        "算力服务器/HPC": 80,
        "数据中心电源": 76,
        "液冷/温控": 76,
    }.get(c.branch, 68)
    mode_score = 0
    signal = "等待形态确认"
    if ma21 and close:
        dist21 = (close / ma21 - 1) * 100
        if close > ma21 and abs(dist21) <= 8 and not three_day_volume_overheat:
            mode_score += 32
            signal = "站上MA21后未过度乖离"
        elif close < ma21 and abs(dist21) <= 6:
            mode_score += 28
            signal = "MA21附近等待收复"
        elif close > ma21 and dist21 > 12:
            mode_score += 8
            signal = "强趋势但偏高，等回踩"
        else:
            mode_score += 16
    if high20 and low20 and close:
        pos20 = (close - low20) / max(high20 - low20, 0.01)
        if 0.35 <= pos20 <= 0.8:
            mode_score += 18
        elif pos20 < 0.35:
            mode_score += 12
        else:
            mode_score += 6
    if amount5 and amount10 and amount5 <= amount10 * 1.15:
        mode_score += 10
    if ret20 is not None and ret20 > 35:
        mode_score -= 12
    if pct is not None and pct > 9:
        mode_score -= 8
    cap_score = 10 if (mkt_cap_yi or 0) >= 1000 else 8 if (mkt_cap_yi or 0) >= 300 else 5
    score = direct_score * 0.35 + mode_score * 0.4 + cap_score * 2 + 10
    return {
        "name": c.name,
        "code": c.code,
        "board": board,
        "branch": c.branch,
        "reason": c.reason,
        "risk_note": c.risk_note,
        "close": close,
        "pct": pct,
        "amount_yi": amount_yi,
        "mkt_cap_yi": mkt_cap_yi,
        "float_cap_yi": float_cap_yi,
        "ma7": ma7,
        "ma21": ma21,
        "ma55": ma55,
        "high20": high20,
        "low20": low20,
        "high60": high60,
        "low60": low60,
        "ret20": ret20,
        "ret60": ret60,
        "three_day_volume_overheat": three_day_volume_overheat,
        "volume_overheat_stats": volume_stats,
        "active_refinancing_pressure": has_active_refinancing_pressure(c.reason, c.risk_note),
        "hard_filter": hard_filter,
        "signal": signal,
        "score": round(score, 2),
    }


def main():
    quotes = fetch_quotes()
    selected = []
    excluded = []
    for c in CANDIDATES:
        quote = quotes.get(c.code)
        try:
            rows = fetch_klines(c.code)
            time.sleep(0.08)
            item = analyze(c, quote, rows)
        except Exception as exc:
            item = {
                "name": c.name,
                "code": c.code,
                "branch": c.branch,
                "reason": c.reason,
                "risk_note": "待核查",
                "hard_filter": [f"数据失败: {exc!r}"],
                "score": 0,
            }
        if item["hard_filter"]:
            excluded.append(item)
        else:
            selected.append(item)
    selected.sort(key=lambda x: x["score"], reverse=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "date": "2026-05-26",
                "theme": "华为韬定律/时间缩微",
                "selected": selected[:10],
                "excluded": excluded,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(str(OUT))
    for item in selected[:10]:
        print(item["name"], item["code"], item["score"], item["signal"])


if __name__ == "__main__":
    main()
