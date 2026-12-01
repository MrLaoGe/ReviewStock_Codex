import csv
import json
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from statistics import median


OUT_DIR = Path("data/workspace/outputs/dividend_research")
CACHE_DIR = OUT_DIR / "kline_cache"
OUT_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TODAY = date(2026, 7, 7)
START = date(2026, 1, 1)
HEADERS = {"User-Agent": "Mozilla/5.0"}
DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"


def get_text(url, params, timeout=25, retries=3):
    qs = urllib.parse.urlencode(params, safe="(),'")
    full = url + "?" + qs
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(full, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:
            last = exc
            time.sleep(0.25 * (i + 1))
    raise last


def get_json(url, params, **kwargs):
    return json.loads(get_text(url, params, **kwargs))


def parse_date(value):
    if not value:
        return None
    return datetime.strptime(value[:10], "%Y-%m-%d").date()


def fmt_date(value):
    return value.isoformat() if value else ""


def secid(secucode):
    code, market = secucode.split(".")
    if market == "SH":
        return f"sh{code}"
    if market == "SZ":
        return f"sz{code}"
    return f"bj{code}"


def fetch_dividends():
    rows = []
    page_size = 500
    filter_text = (
        f"(EX_DIVIDEND_DATE>='{START.isoformat()}')"
        f"(EX_DIVIDEND_DATE<='{TODAY.isoformat()}')"
        "(PRETAX_BONUS_RMB>0)"
    )
    common = {
        "reportName": "RPT_SHAREBONUS_DET",
        "columns": "ALL",
        "pageSize": page_size,
        "sortColumns": "EX_DIVIDEND_DATE,SECURITY_CODE",
        "sortTypes": "-1,1",
        "filter": filter_text,
        "source": "WEB",
        "client": "WEB",
    }
    first = get_json(DC_URL, {**common, "pageNumber": 1})
    result = first.get("result") or {}
    rows.extend(result.get("data") or [])
    pages = int(result.get("pages") or 1)
    for page in range(2, pages + 1):
        payload = get_json(DC_URL, {**common, "pageNumber": page})
        rows.extend((payload.get("result") or {}).get("data") or [])
        time.sleep(0.03)
    return rows


def cache_key(secucode, begin, end):
    return CACHE_DIR / f"{secucode}_{begin:%Y%m%d}_{end:%Y%m%d}.json"


def fetch_kline(secucode, begin, end):
    path = cache_key(secucode, begin, end)
    if path.exists() and path.stat().st_size > 2:
        return json.loads(path.read_text(encoding="utf-8"))
    symbol = secid(secucode)
    url = (
        KLINE_URL
        + "?"
        + urllib.parse.urlencode(
            {
                "param": f"{symbol},day,{begin.isoformat()},{end.isoformat()},320,",
            },
            safe=",",
        )
    )
    text = subprocess.check_output(
        ["curl.exe", "-s", "-L", "-A", "Mozilla/5.0", url],
        timeout=20,
    ).decode("utf-8")
    payload = json.loads(text)
    klines = (((payload.get("data") or {}).get(symbol) or {}).get("day") or [])
    output = []
    for parts in klines:
        if len(parts) >= 3:
            output.append({"date": parts[0], "close": float(parts[2])})
    path.write_text(json.dumps(output, ensure_ascii=False), encoding="utf-8")
    return output


def first_on_or_after(klines, target):
    if not target:
        return None
    for item in klines:
        item_date = datetime.strptime(item["date"], "%Y-%m-%d").date()
        if item_date >= target:
            return item
    return None


def last_on_or_before(klines, target):
    last = None
    for item in klines:
        item_date = datetime.strptime(item["date"], "%Y-%m-%d").date()
        if item_date <= target:
            last = item
        else:
            break
    return last


def pct(start, end):
    if start is None or end is None or start == 0:
        return None
    return (end / start - 1) * 100


def calc_one(row):
    profile = row.get("IMPL_PLAN_PROFILE") or ""
    has_transfer = "转" in profile or "送" in profile
    plan = parse_date(row.get("PLAN_NOTICE_DATE") or row.get("PUBLISH_DATE"))
    notice = parse_date(row.get("NOTICE_DATE"))
    record = parse_date(row.get("EQUITY_RECORD_DATE"))
    ex_dividend = parse_date(row.get("EX_DIVIDEND_DATE"))
    if not ex_dividend:
        raise RuntimeError("missing ex dividend date")
    begin = min([d for d in [plan, notice, ex_dividend] if d])
    klines = fetch_kline(row["SECUCODE"], begin, ex_dividend)
    if not klines:
        raise RuntimeError("empty kline")
    plan_bar = first_on_or_after(klines, plan)
    notice_bar = first_on_or_after(klines, notice)
    record_bar = last_on_or_before(klines, record) if record else None
    ex_bar = last_on_or_before(klines, ex_dividend)
    if not ex_bar:
        raise RuntimeError("missing ex date bar")
    return {
        "代码": row.get("SECURITY_CODE"),
        "名称": row.get("SECURITY_NAME_ABBR"),
        "市场代码": row.get("SECUCODE"),
        "方案": profile,
        "是否含送转": "是" if has_transfer else "否",
        "每10股现金分红_税前元": row.get("PRETAX_BONUS_RMB"),
        "预案公告日": fmt_date(plan),
        "实施公告日": fmt_date(notice),
        "股权登记日": fmt_date(record),
        "除权除息日": fmt_date(ex_dividend),
        "预案公告交易日": plan_bar["date"] if plan_bar else "",
        "预案公告收盘价": plan_bar["close"] if plan_bar else None,
        "实施公告交易日": notice_bar["date"] if notice_bar else "",
        "实施公告收盘价": notice_bar["close"] if notice_bar else None,
        "股权登记交易日": record_bar["date"] if record_bar else "",
        "股权登记日收盘价": record_bar["close"] if record_bar else None,
        "除息日交易日": ex_bar["date"],
        "除息日收盘价": ex_bar["close"],
        "预案公告到股权登记日涨跌幅%": pct(plan_bar["close"] if plan_bar else None, record_bar["close"] if record_bar else None),
        "实施公告到股权登记日涨跌幅%": pct(notice_bar["close"] if notice_bar else None, record_bar["close"] if record_bar else None),
        "预案公告到除息日涨跌幅%": pct(plan_bar["close"] if plan_bar else None, ex_bar["close"]),
        "实施公告到除息日涨跌幅%": pct(notice_bar["close"] if notice_bar else None, ex_bar["close"]),
        "股权登记日到除息日涨跌幅%": pct(record_bar["close"] if record_bar else None, ex_bar["close"]),
        "股息率_东方财富": row.get("DIVIDENT_RATIO"),
        "报告期": fmt_date(parse_date(row.get("REPORT_DATE"))),
        "分配进度": row.get("ASSIGN_PROGRESS"),
    }


def stat(values):
    values = [v for v in values if v is not None]
    return {
        "样本数": len(values),
        "上涨占比%": sum(v > 0 for v in values) / len(values) * 100 if values else None,
        "下跌占比%": sum(v < 0 for v in values) / len(values) * 100 if values else None,
        "平均涨跌幅%": sum(values) / len(values) if values else None,
        "中位数涨跌幅%": median(values) if values else None,
        "涨幅>=3%占比%": sum(v >= 3 for v in values) / len(values) * 100 if values else None,
        "跌幅<=-3%占比%": sum(v <= -3 for v in values) / len(values) * 100 if values else None,
        "涨幅>=5%占比%": sum(v >= 5 for v in values) / len(values) * 100 if values else None,
        "跌幅<=-5%占比%": sum(v <= -5 for v in values) / len(values) * 100 if values else None,
    }


def md_num(value):
    return "" if value is None else f"{value:.2f}"


def build_metrics(records):
    return {
        "预案公告到股权登记日涨跌幅%": stat([row["预案公告到股权登记日涨跌幅%"] for row in records]),
        "实施公告到股权登记日涨跌幅%": stat([row["实施公告到股权登记日涨跌幅%"] for row in records]),
        "预案公告到除息日涨跌幅%": stat([row["预案公告到除息日涨跌幅%"] for row in records]),
        "实施公告到除息日涨跌幅%": stat([row["实施公告到除息日涨跌幅%"] for row in records]),
        "股权登记日到除息日涨跌幅%": stat([row["股权登记日到除息日涨跌幅%"] for row in records]),
    }


def write_metrics(handle, title, metrics):
    handle.write(f"## {title}\n\n")
    for name, metric in metrics.items():
        handle.write(f"### {name}\n\n")
        for key, value in metric.items():
            handle.write(f"- {key}：{md_num(value) if isinstance(value, float) else value}\n")
        handle.write("\n")


def write_rank(handle, title, items, field):
    handle.write(f"## {title}\n\n")
    handle.write("|代码|名称|方案|实施公告日|除权除息日|区间涨跌幅%|\n")
    handle.write("|---|---|---|---|---:|---:|\n")
    for row in items[:10]:
        handle.write(
            f"|{row['代码']}|{row['名称']}|{row['方案']}|{row['实施公告日']}|"
            f"{row['除权除息日']}|{md_num(row[field])}|\n"
        )
    handle.write("\n")


def main():
    raw = fetch_dividends()
    print(f"raw dividend records: {len(raw)}", flush=True)
    records = []
    errors = []
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = {pool.submit(calc_one, row): row for row in raw}
        done = 0
        for future in as_completed(futures):
            done += 1
            row = futures[future]
            try:
                records.append(future.result())
            except Exception as exc:
                errors.append({"市场代码": row.get("SECUCODE"), "名称": row.get("SECURITY_NAME_ABBR"), "错误": str(exc)})
            if done % 300 == 0:
                print(f"progress {done}/{len(raw)} records={len(records)} errors={len(errors)}", flush=True)

    seen = set()
    unique = []
    for record in records:
        key = (record["市场代码"], record["报告期"], record["除权除息日"], record["方案"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    records = sorted(unique, key=lambda item: (item["除权除息日"], item["代码"]))

    csv_path = OUT_DIR / "2026_ytd_dividend_price_reaction.csv"
    headers = list(records[0].keys()) if records else []
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(records)

    cash_only = [row for row in records if row["是否含送转"] == "否"]
    transfer = [row for row in records if row["是否含送转"] == "是"]
    metrics = build_metrics(records)
    cash_only_metrics = build_metrics(cash_only)
    transfer_metrics = build_metrics(transfer)
    summary_json = OUT_DIR / "2026_ytd_dividend_price_reaction_summary.json"
    summary_json.write_text(
        json.dumps(
            {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "raw_records": len(raw),
                "records": len(records),
                "cash_only_records": len(cash_only),
                "transfer_records": len(transfer),
                "errors": errors,
                "metrics": {
                    "全部现金分红样本": metrics,
                    "纯现金分红样本": cash_only_metrics,
                    "含送转样本": transfer_metrics,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    impl = sorted(
        [row for row in records if row["实施公告到除息日涨跌幅%"] is not None],
        key=lambda item: item["实施公告到除息日涨跌幅%"],
    )
    plan = sorted(
        [row for row in records if row["预案公告到除息日涨跌幅%"] is not None],
        key=lambda item: item["预案公告到除息日涨跌幅%"],
    )
    md_path = OUT_DIR / "2026_ytd_dividend_price_reaction_summary.md"
    with md_path.open("w", encoding="utf-8") as handle:
        handle.write("# 2026 年以来 A 股现金分红短期股价表现调查\n\n")
        handle.write(f"- 生成时间：{datetime.now().isoformat(timespec='seconds')}\n")
        handle.write("- 数据源：东方财富分红送配明细 `RPT_SHAREBONUS_DET` + 腾讯不复权日 K。\n")
        handle.write(f"- 样本：除权除息日在 {START.isoformat()} 至 {TODAY.isoformat()}，且每 10 股现金分红税前金额 > 0。\n")
        handle.write("- 价格口径：公告日若非交易日，取公告日后第一个交易日收盘价；终点取除权除息日收盘价。除息日收盘价包含除息下调影响。\n")
        handle.write("- 解读边界：这是历史统计，不构成投资建议；未做行业、市值、市场指数超额收益中性化。\n\n")
        handle.write(
            f"## 样本概况\n\n- 原始记录：{len(raw)}\n- 去重且 K 线可用记录：{len(records)}\n"
            f"- 纯现金分红记录：{len(cash_only)}\n- 含送转记录：{len(transfer)}\n- K 线失败：{len(errors)}\n\n"
        )
        write_metrics(handle, "总体统计：全部现金分红样本", metrics)
        write_metrics(handle, "总体统计：纯现金分红样本", cash_only_metrics)
        write_metrics(handle, "总体统计：含送转样本", transfer_metrics)
        write_rank(handle, "实施公告到除息日跌幅最大 Top10", impl, "实施公告到除息日涨跌幅%")
        write_rank(handle, "实施公告到除息日涨幅最大 Top10", list(reversed(impl)), "实施公告到除息日涨跌幅%")
        write_rank(handle, "预案公告到除息日跌幅最大 Top10", plan, "预案公告到除息日涨跌幅%")
        write_rank(handle, "预案公告到除息日涨幅最大 Top10", list(reversed(plan)), "预案公告到除息日涨跌幅%")

    print(
        json.dumps(
            {
                "raw": len(raw),
                "records": len(records),
                "cash_only_records": len(cash_only),
                "transfer_records": len(transfer),
                "errors": len(errors),
                "csv": str(csv_path),
                "summary_md": str(md_path),
                "summary_json": str(summary_json),
                "metrics": {
                    "全部现金分红样本": metrics,
                    "纯现金分红样本": cash_only_metrics,
                    "含送转样本": transfer_metrics,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log_path = OUT_DIR / "run_error.log"
        log_path.write_text(repr(exc), encoding="utf-8")
        raise
