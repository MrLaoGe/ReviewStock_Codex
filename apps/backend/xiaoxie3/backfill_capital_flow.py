from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from .capital_flow_history import (
    board_definitions,
    canonical_board_key,
    record_history_batch,
    upsert_board_definitions,
    upsert_daily_rows,
    upsert_stock_industries,
)
from .data_sources.providers.tushare import MissingCredentialError, TushareProvider
from .database import CapitalFlowDailyModel, CapitalFlowStockIndustryModel, get_session
from .industry_classification import normalize_industry_name


TEMPORARY_ENDPOINT = "https://tuaremax.top"
DC_FIELDS = (
    "trade_date", "content_type", "ts_code", "name", "pct_change", "close",
    "net_amount", "net_amount_rate", "buy_elg_amount", "buy_elg_amount_rate",
    "buy_lg_amount", "buy_lg_amount_rate", "buy_md_amount", "buy_md_amount_rate",
    "buy_sm_amount", "buy_sm_amount_rate", "rank",
)
CLASSIFY_FIELDS = ("index_code", "industry_name", "industry_code", "level", "src")
MONEYFLOW_FIELDS = (
    "ts_code", "trade_date", "buy_sm_amount", "sell_sm_amount", "buy_md_amount",
    "sell_md_amount", "buy_lg_amount", "sell_lg_amount", "buy_elg_amount",
    "sell_elg_amount", "net_mf_amount",
)
DC_NAME_ALIASES = {
    "中药": "中药Ⅱ",
    "互联网服务": "IT服务Ⅱ",
    "交运设备": "轨交设备Ⅱ",
    "仪器仪表": "自动化设备",
    "保险": "保险Ⅱ",
    "农牧饲渔": "农林牧渔",
    "农药兽药": "农化制品",
    "包装材料": "包装印刷",
    "化纤行业": "化学纤维",
    "化肥行业": "农化制品",
    "商业百货": "一般零售",
    "塑料制品": "塑料",
    "家用轻工": "家居用品",
    "家电行业": "家用电器",
    "工程咨询服务": "工程咨询服务Ⅱ",
    "工程建设": "基础建设",
    "文化传媒": "传媒",
    "旅游酒店": "社会服务",
    "橡胶制品": "橡胶",
    "水泥建材": "水泥",
    "汽车整车": "汽车",
    "游戏": "游戏Ⅱ",
    "煤炭行业": "煤炭",
    "燃气": "燃气Ⅱ",
    "物流行业": "物流",
    "环保行业": "环保",
    "珠宝首饰": "饰品",
    "电力行业": "电力",
    "电子元件": "元件",
    "电子化学品": "电子化学品Ⅱ",
    "电机": "电机Ⅱ",
    "电源设备": "其他电源设备Ⅱ",
    "石油行业": "石油石化",
    "纺织服装": "纺织服饰",
    "综合行业": "综合",
    "航天航空": "国防军工",
    "船舶制造": "航海装备Ⅱ",
    "装修装饰": "装修装饰Ⅱ",
    "证券": "证券Ⅱ",
    "贸易行业": "贸易Ⅱ",
    "造纸印刷": "轻工制造",
    "酿酒行业": "食品饮料",
    "采掘行业": "煤炭",
    "钢铁行业": "钢铁",
    "非金属材料": "非金属材料Ⅱ",
}


class TemporaryTushareClient(TushareProvider):
    def __init__(self, token: str, endpoint: str = TEMPORARY_ENDPOINT) -> None:
        super().__init__(max_calls_per_minute=120)
        self._temporary_token = token.strip()
        self.base_url = endpoint.rstrip("/")

    def read_token(self) -> str:
        return self._temporary_token


def _trade_date(value: Any) -> str:
    text = str(value or "").replace("-", "").strip()
    if len(text) != 8 or not text.isdigit():
        return ""
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def _dc_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "category": "industry",
        "code": str(row.get("ts_code") or ""),
        "name": str(row.get("name") or "").strip(),
        "change_pct": row.get("pct_change"),
        "main_net_inflow": row.get("net_amount"),
        "main_net_inflow_pct": row.get("net_amount_rate"),
        "super_large_net_inflow": row.get("buy_elg_amount"),
        "super_large_net_inflow_pct": row.get("buy_elg_amount_rate"),
        "large_net_inflow": row.get("buy_lg_amount"),
        "large_net_inflow_pct": row.get("buy_lg_amount_rate"),
        "medium_net_inflow": row.get("buy_md_amount"),
        "medium_net_inflow_pct": row.get("buy_md_amount_rate"),
        "small_net_inflow": row.get("buy_sm_amount"),
        "small_net_inflow_pct": row.get("buy_sm_amount_rate"),
        "source_updated_at": _trade_date(row.get("trade_date")),
    }


def _classification(rows: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, str]]:
    level_one: dict[str, dict[str, Any]] = {}
    level_two: dict[str, dict[str, Any]] = {}
    l1_code_to_name: dict[str, str] = {}
    for row in rows:
        name = normalize_industry_name(row.get("industry_name"))
        industry_code = str(row.get("industry_code") or "")
        item = {"name": name, "code": str(row.get("index_code") or ""), "industry_code": industry_code}
        if row.get("level") == "L1":
            level_one[name] = item
            if industry_code:
                l1_code_to_name[industry_code] = name
        elif row.get("level") == "L2":
            level_two[name] = item
    level_two_parent = {
        name: l1_code_to_name.get(f"{item['industry_code'][:2]}0000", "")
        for name, item in level_two.items()
    }
    return level_one, level_two, level_two_parent


def _sum_field(rows: list[dict[str, Any]], field: str) -> float | None:
    values = []
    for row in rows:
        value = row.get(field)
        if value is None or value == "":
            continue
        try:
            values.append(float(value))
        except (TypeError, ValueError):
            continue
    return sum(values) if values else None


def _classified_day(
    rows: list[dict[str, Any]],
    level_one: dict[str, dict[str, Any]],
    level_two: dict[str, dict[str, Any]],
    level_two_parent: dict[str, str],
) -> dict[str, list[dict[str, Any]]]:
    direct_l1: dict[str, dict[str, Any]] = {}
    direct_l2: dict[str, dict[str, Any]] = {}
    for original in rows:
        item = _dc_row(original)
        source_name = normalize_industry_name(item["name"])
        name = DC_NAME_ALIASES.get(source_name, source_name)
        item["name"] = name
        if name in level_one:
            direct_l1[name] = item
        elif name in level_two:
            direct_l2[name] = item

    children: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for name, item in direct_l2.items():
        parent = level_two_parent.get(name)
        if parent:
            children[parent].append(item)
    industry = []
    for name, definition in level_one.items():
        if name in direct_l1:
            industry.append(direct_l1[name])
            continue
        child_rows = children.get(name, [])
        if not child_rows:
            continue
        aggregate = {
            "category": "industry",
            "code": definition["code"] or f"L1:{name}",
            "name": name,
            "change_pct": None,
            "main_net_inflow_pct": None,
            "source_updated_at": max(str(item.get("source_updated_at") or "") for item in child_rows),
        }
        for field in ("main_net_inflow", "super_large_net_inflow", "large_net_inflow", "medium_net_inflow", "small_net_inflow"):
            aggregate[field] = _sum_field(child_rows, field)
        industry.append(aggregate)
    return {"industry": industry, "subindustry": list(direct_l2.values())}


def prepare_dc_history(
    raw_rows: list[dict[str, Any]],
    classification_rows: list[dict[str, Any]],
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    level_one, level_two, level_two_parent = _classification(classification_rows)
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in raw_rows:
        if str(row.get("content_type") or "").strip() != "行业":
            continue
        day = _trade_date(row.get("trade_date"))
        if day and row.get("name"):
            by_date[day].append(row)
    return {day: _classified_day(rows, level_one, level_two, level_two_parent) for day, rows in by_date.items()}


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _stock_flow_values(row: dict[str, Any]) -> dict[str, float | None]:
    def net(buy_field: str, sell_field: str) -> float | None:
        buy = _float(row.get(buy_field))
        sell = _float(row.get(sell_field))
        return None if buy is None or sell is None else (buy - sell) * 10_000

    main = _float(row.get("net_mf_amount"))
    return {
        "main_net_inflow": None if main is None else main * 10_000,
        "super_large_net_inflow": net("buy_elg_amount", "sell_elg_amount"),
        "large_net_inflow": net("buy_lg_amount", "sell_lg_amount"),
        "medium_net_inflow": net("buy_md_amount", "sell_md_amount"),
        "small_net_inflow": net("buy_sm_amount", "sell_sm_amount"),
    }


def _aggregate_stock_flows(
    rows: list[dict[str, Any]],
    memberships: dict[str, tuple[str, str]],
    definitions: dict[str, dict[str, Any]],
    category: str,
) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    seen_fields: dict[str, set[str]] = defaultdict(set)
    name_index = 0 if category == "industry" else 1
    for row in rows:
        stock_code = str(row.get("ts_code") or "")
        membership = memberships.get(stock_code) or memberships.get(stock_code.split(".", 1)[0])
        if not membership:
            continue
        name = membership[name_index]
        if not name or name not in definitions:
            continue
        item = grouped.setdefault(
            name,
            {
                "category": category,
                "code": definitions[name]["code"],
                "name": name,
                "change_pct": None,
                "main_net_inflow_pct": None,
            },
        )
        for field, value in _stock_flow_values(row).items():
            if value is not None:
                item[field] = float(item.get(field) or 0.0) + value
                seen_fields[name].add(field)
    for name, item in grouped.items():
        for field in ("main_net_inflow", "super_large_net_inflow", "large_net_inflow", "medium_net_inflow", "small_net_inflow"):
            if field not in seen_fields[name]:
                item[field] = None
    return list(grouped.values())


def _local_gap_fill_context() -> tuple[
    dict[str, dict[str, dict[str, Any]]],
    dict[str, tuple[str, str]],
]:
    definitions: dict[str, dict[str, dict[str, Any]]] = {}
    for category in ("industry", "subindustry"):
        definitions[category] = {
            item["name"]: item
            for item in board_definitions(category).values()
        }
    with get_session() as session:
        memberships = {
            row.stock_code: (row.l1_name, row.l2_name)
            for row in session.query(CapitalFlowStockIndustryModel).all()
        }
    return definitions, memberships


def _existing_daily_keys(trade_date: str) -> dict[str, set[str]]:
    with get_session() as session:
        rows = session.query(CapitalFlowDailyModel.category, CapitalFlowDailyModel.board_key).filter(
            CapitalFlowDailyModel.trade_date == trade_date,
            CapitalFlowDailyModel.is_final.is_(True),
        ).all()
    result = {"industry": set(), "subindustry": set()}
    for category, board_key in rows:
        if category in result:
            result[category].add(board_key)
    return result


def supplement_missing_history(
    client: TemporaryTushareClient,
    start_date: date,
    end_date: date,
    *,
    dry_run: bool,
    report_progress: bool = False,
) -> dict[str, Any]:
    if start_date > end_date:
        return {"trade_days": 0, "requested_days": 0, "industry_rows": 0, "subindustry_rows": 0}
    definitions, memberships = _local_gap_fill_context()
    if not definitions["industry"] or not definitions["subindustry"] or not memberships:
        raise RuntimeError("本地SW分类或个股成分映射为空，不能执行缺口回补")

    attainable = {
        "industry": {
            canonical_board_key("industry", names[0])
            for names in memberships.values()
            if names[0] in definitions["industry"]
        },
        "subindustry": {
            canonical_board_key("subindustry", names[1])
            for names in memberships.values()
            if names[1] in definitions["subindustry"]
        },
    }
    calendar, _source, _api, _payload = client.api(
        "trade_cal",
        {"exchange": "SSE", "start_date": start_date.strftime("%Y%m%d"), "end_date": end_date.strftime("%Y%m%d")},
        ("cal_date", "is_open"),
        attempts=2,
    )
    open_dates = sorted(_trade_date(item.get("cal_date")) for item in calendar if int(item.get("is_open") or 0) == 1)
    source = "Tushare临时代理（个股资金流补板块缺口）"
    source_api = "temporary:moneyflow_gap_fill"
    requested_days = 0
    skipped_days = 0
    failed_days: list[str] = []
    industry_total = 0
    subindustry_total = 0
    for index, day in enumerate(open_dates, start=1):
        existing = _existing_daily_keys(day)
        if all(attainable[category].issubset(existing[category]) for category in ("industry", "subindustry")):
            skipped_days += 1
            continue
        requested_days += 1
        try:
            stock_rows, _source, _api, _payload = client.api(
                "moneyflow", {"trade_date": day.replace("-", "")}, MONEYFLOW_FIELDS, timeout=90, attempts=2,
            )
            aggregated = {
                "industry": _aggregate_stock_flows(stock_rows, memberships, definitions["industry"], "industry"),
                "subindustry": _aggregate_stock_flows(stock_rows, memberships, definitions["subindustry"], "subindustry"),
            }
            missing_rows = {
                category: [
                    row for row in aggregated[category]
                    if canonical_board_key(category, row["name"]) not in existing[category]
                ]
                for category in ("industry", "subindustry")
            }
            counts = {category: len(missing_rows[category]) for category in ("industry", "subindustry")}
            if not dry_run:
                for category in ("industry", "subindustry"):
                    counts[category] = upsert_daily_rows(
                        category,
                        day,
                        missing_rows[category],
                        source=source,
                        source_api=source_api,
                        is_final=True,
                    )
                record_history_batch(
                    day,
                    source=source,
                    source_api=source_api,
                    status="成功" if stock_rows else "部分成功",
                    raw_count=len(stock_rows),
                    industry_count=counts["industry"],
                    subindustry_count=counts["subindustry"],
                    message="仅填补既有板块历史缺口；按当前SW成分回溯，存在成分幸存者偏差",
                )
            industry_total += counts["industry"]
            subindustry_total += counts["subindustry"]
        except Exception as exc:
            failed_days.append(day)
            if not dry_run:
                record_history_batch(
                    day,
                    source=source,
                    source_api=source_api,
                    status="失败",
                    message=f"{type(exc).__name__}；可幂等重试",
                )
        if report_progress and (index % 20 == 0 or index == len(open_dates)):
            print(
                f"progress {index}/{len(open_dates)} requested={requested_days} "
                f"industry={industry_total} subindustry={subindustry_total} failed={len(failed_days)}",
                flush=True,
            )
    return {
        "trade_days": len(open_dates),
        "requested_days": requested_days,
        "skipped_days": skipped_days,
        "failed_days": failed_days,
        "industry_rows": industry_total,
        "subindustry_rows": subindustry_total,
        "attainable_boards": {category: len(values) for category, values in attainable.items()},
        "method": source_api,
    }


def supplement_three_year_gap(
    client: TemporaryTushareClient,
    classification_rows: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    if start_date > end_date:
        return {"trade_days": 0, "industry_rows": 0, "subindustry_rows": 0}
    level_one, level_two, _parents = _classification(classification_rows)
    memberships: dict[str, tuple[str, str]] = {}
    membership_rows: list[dict[str, Any]] = []
    for definition in level_one.values():
        member_rows, _source, _api, _payload = client.api(
            "index_member_all",
            {"l1_code": definition["code"], "is_new": "Y"},
            ("l1_code", "l1_name", "l2_code", "l2_name", "ts_code", "in_date", "out_date", "is_new"),
            attempts=2,
        )
        for item in member_rows:
            stock_code = str(item.get("ts_code") or "")
            l1_name = normalize_industry_name(item.get("l1_name"))
            l2_name = normalize_industry_name(item.get("l2_name"))
            if stock_code and l1_name:
                memberships[stock_code] = (l1_name, l2_name)
                membership_rows.append(
                    {
                        "stock_code": stock_code,
                        "l1_code": str(item.get("l1_code") or ""),
                        "l1_name": l1_name,
                        "l2_code": str(item.get("l2_code") or ""),
                        "l2_name": l2_name,
                    }
                )
    if not dry_run:
        upsert_stock_industries(membership_rows, source="Tushare临时代理 SW2021当前成分")

    calendar, _source, _api, _payload = client.api(
        "trade_cal",
        {"exchange": "SSE", "start_date": start_date.strftime("%Y%m%d"), "end_date": end_date.strftime("%Y%m%d")},
        ("cal_date", "is_open"),
        attempts=2,
    )
    open_dates = sorted(_trade_date(item.get("cal_date")) for item in calendar if int(item.get("is_open") or 0) == 1)
    source = "Tushare临时代理（个股资金流按当前SW成分回溯）"
    source_api = "temporary:moneyflow+index_member_all"
    industry_total = 0
    subindustry_total = 0
    for day in open_dates:
        stock_rows, _source, _api, _payload = client.api(
            "moneyflow", {"trade_date": day.replace("-", "")}, MONEYFLOW_FIELDS, timeout=90, attempts=2,
        )
        industry_rows = _aggregate_stock_flows(stock_rows, memberships, level_one, "industry")
        subindustry_rows = _aggregate_stock_flows(stock_rows, memberships, level_two, "subindustry")
        industry_count = len(industry_rows)
        subindustry_count = len(subindustry_rows)
        if not dry_run:
            industry_count = upsert_daily_rows(
                "industry", day, industry_rows, source=source, source_api=source_api, is_final=True,
            )
            subindustry_count = upsert_daily_rows(
                "subindustry", day, subindustry_rows, source=source, source_api=source_api, is_final=True,
            )
            record_history_batch(
                day,
                source=source,
                source_api=source_api,
                status="部分成功",
                raw_count=len(stock_rows),
                industry_count=industry_count,
                subindustry_count=subindustry_count,
                message="早期DC板块历史缺失，使用个股资金流和当前SW成分回溯；存在成分幸存者偏差",
            )
        industry_total += industry_count
        subindustry_total += subindustry_count
    return {
        "trade_days": len(open_dates),
        "industry_rows": industry_total,
        "subindustry_rows": subindustry_total,
        "method": source_api,
    }


def run_backfill(*, token: str, endpoint: str = TEMPORARY_ENDPOINT, dry_run: bool = False) -> dict[str, Any]:
    if not token.strip():
        raise MissingCredentialError("缺少 TUSHARE_BACKFILL_TOKEN")
    client = TemporaryTushareClient(token, endpoint)
    raw_rows, _source, _api, _payload = client.api(
        "moneyflow_ind_dc",
        {},
        DC_FIELDS,
        timeout=180,
        attempts=2,
    )
    classification_rows = []
    for level in ("L1", "L2"):
        rows, _source, _api, _payload = client.api(
            "index_classify", {"level": level, "src": "SW2021"}, CLASSIFY_FIELDS, attempts=2,
        )
        classification_rows.extend(rows)
    prepared = prepare_dc_history(raw_rows, classification_rows)
    dates = sorted(prepared)
    if not dates:
        raise RuntimeError("临时接口没有返回行业资金流历史")

    source = "Tushare临时代理（DC板块）"
    source_api = "temporary:moneyflow_ind_dc"
    level_one, level_two, level_two_parent = _classification(classification_rows)
    if not dry_run:
        upsert_board_definitions(
            "industry",
            ({"code": item["code"], "name": name} for name, item in level_one.items()),
            source="Tushare临时代理 SW2021分类",
        )
        upsert_board_definitions(
            "subindustry",
            (
                {
                    "code": item["code"],
                    "name": name,
                    "parent_name": level_two_parent.get(name, ""),
                    "parent_code": level_one.get(level_two_parent.get(name, ""), {}).get("code", ""),
                }
                for name, item in level_two.items()
            ),
            source="Tushare临时代理 SW2021分类",
        )
    industry_total = 0
    subindustry_total = 0
    if not dry_run:
        for day in dates:
            industry_rows = prepared[day]["industry"]
            subindustry_rows = prepared[day]["subindustry"]
            industry_count = upsert_daily_rows(
                "industry", day, industry_rows, source=source, source_api=source_api, is_final=True,
            )
            subindustry_count = upsert_daily_rows(
                "subindustry", day, subindustry_rows, source=source, source_api=source_api, is_final=True,
            )
            industry_total += industry_count
            subindustry_total += subindustry_count
            record_history_batch(
                day,
                source=source,
                source_api=source_api,
                status="成功" if industry_count and subindustry_count else "部分成功",
                raw_count=len(industry_rows) + len(subindustry_rows),
                industry_count=industry_count,
                subindustry_count=subindustry_count,
            )
    else:
        industry_total = sum(len(item["industry"]) for item in prepared.values())
        subindustry_total = sum(len(item["subindustry"]) for item in prepared.values())

    first = date.fromisoformat(dates[0])
    last = date.fromisoformat(dates[-1])
    target_first = _years_before(last, 3)
    supplement = supplement_three_year_gap(
        client,
        classification_rows,
        target_first,
        first - timedelta(days=1),
        dry_run=dry_run,
    )
    first_covered = target_first if supplement["trade_days"] else first
    return {
        "status": "dry-run" if dry_run else "完成",
        "source_api": source_api,
        "first_trade_date": dates[0],
        "last_trade_date": dates[-1],
        "trade_days": len(dates),
        "industry_rows": industry_total,
        "subindustry_rows": subindustry_total,
        "supplement": supplement,
        "three_year_target_start": target_first.isoformat(),
        "three_year_covered": first_covered <= target_first,
        "gap_calendar_days": max(0, (first_covered - target_first).days),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="一次性回填一级/二级板块日级资金流历史")
    parser.add_argument("--endpoint", default=TEMPORARY_ENDPOINT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--fill-missing", action="store_true")
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    args = parser.parse_args()
    token = os.getenv("TUSHARE_BACKFILL_TOKEN", "")
    if args.fill_missing:
        if not token.strip():
            raise MissingCredentialError("缺少 TUSHARE_BACKFILL_TOKEN")
        end_date = date.fromisoformat(args.end_date) if args.end_date else date.today()
        start_date = date.fromisoformat(args.start_date) if args.start_date else _years_before(end_date, 3)
        result = supplement_missing_history(
            TemporaryTushareClient(token, args.endpoint),
            start_date,
            end_date,
            dry_run=args.dry_run,
            report_progress=True,
        )
        result["status"] = "dry-run" if args.dry_run else "完成"
    else:
        result = run_backfill(token=token, endpoint=args.endpoint, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.fill_missing:
        return 0 if not result["failed_days"] else 2
    return 0 if result["three_year_covered"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
