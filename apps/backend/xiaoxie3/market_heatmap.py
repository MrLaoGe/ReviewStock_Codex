from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any

from .contracts import HeatmapIndustry, HeatmapNode, HeatmapSubIndustry, HeatmapSummary, MarketHeatmap
from .data_sources import DataResult, get_data_source_router
from .heatmap_market_cap import board_from_code
from .market_pass_line import calculate_market_pass_line
from .paths import RUNTIME_DIR, TOKEN_FILE


FALLBACK_NODES: list[dict[str, Any]] = [
    {"code": "300750", "name": "宁德时代", "industry": "新能源", "sub_industry": "动力电池", "price": 198.6, "change_pct": 2.8, "turnover_amount": 82.5, "weight": 92},
    {"code": "002594", "name": "比亚迪", "industry": "新能源", "sub_industry": "整车", "price": 245.3, "change_pct": 1.7, "turnover_amount": 76.2, "weight": 84},
    {"code": "601012", "name": "隆基绿能", "industry": "新能源", "sub_industry": "光伏", "price": 19.4, "change_pct": -1.2, "turnover_amount": 34.8, "weight": 52},
    {"code": "600519", "name": "贵州茅台", "industry": "消费", "sub_industry": "白酒", "price": 1518.0, "change_pct": 0.9, "turnover_amount": 41.6, "weight": 88},
    {"code": "000858", "name": "五粮液", "industry": "消费", "sub_industry": "白酒", "price": 132.4, "change_pct": -0.6, "turnover_amount": 27.9, "weight": 58},
    {"code": "600887", "name": "伊利股份", "industry": "消费", "sub_industry": "食品饮料", "price": 27.1, "change_pct": 0.1, "turnover_amount": 15.8, "weight": 36},
    {"code": "601318", "name": "中国平安", "industry": "金融", "sub_industry": "保险", "price": 43.7, "change_pct": -0.8, "turnover_amount": 35.4, "weight": 66},
    {"code": "600036", "name": "招商银行", "industry": "金融", "sub_industry": "银行", "price": 34.8, "change_pct": 1.2, "turnover_amount": 39.2, "weight": 70},
    {"code": "300059", "name": "东方财富", "industry": "金融", "sub_industry": "证券服务", "price": 15.9, "change_pct": 3.6, "turnover_amount": 58.1, "weight": 64},
    {"code": "688981", "name": "中芯国际", "industry": "半导体", "sub_industry": "晶圆制造", "price": 49.3, "change_pct": 4.8, "turnover_amount": 69.7, "weight": 78},
    {"code": "603501", "name": "韦尔股份", "industry": "半导体", "sub_industry": "芯片设计", "price": 98.5, "change_pct": 2.2, "turnover_amount": 33.5, "weight": 50},
    {"code": "002371", "name": "北方华创", "industry": "半导体", "sub_industry": "设备", "price": 326.4, "change_pct": -1.5, "turnover_amount": 44.3, "weight": 56},
    {"code": "600276", "name": "恒瑞医药", "industry": "医药", "sub_industry": "创新药", "price": 45.6, "change_pct": 1.4, "turnover_amount": 24.6, "weight": 46},
    {"code": "300760", "name": "迈瑞医疗", "industry": "医药", "sub_industry": "医疗器械", "price": 287.2, "change_pct": -0.4, "turnover_amount": 19.2, "weight": 42},
    {"code": "000661", "name": "长春高新", "industry": "医药", "sub_industry": "生物制品", "price": 103.8, "change_pct": -2.1, "turnover_amount": 18.4, "weight": 34},
    {"code": "000977", "name": "浪潮信息", "industry": "AI算力", "sub_industry": "服务器", "price": 42.8, "change_pct": 5.6, "turnover_amount": 74.2, "weight": 74},
    {"code": "002230", "name": "科大讯飞", "industry": "AI算力", "sub_industry": "应用软件", "price": 48.7, "change_pct": 2.9, "turnover_amount": 52.8, "weight": 62},
    {"code": "300308", "name": "中际旭创", "industry": "AI算力", "sub_industry": "光模块", "price": 161.5, "change_pct": -3.4, "turnover_amount": 88.9, "weight": 80},
]

SNAPSHOT_DIR = RUNTIME_DIR / "market_heatmap"
REPLAY_DIR = SNAPSHOT_DIR / "replay"
REPLAY_INTERVAL = timedelta(minutes=15)
HEATMAP_CACHE_TTL_SECONDS = 30
MAX_STOCKS_PER_INDUSTRY = 50
MAX_REPLAY_DAYS = 20
_HEATMAP_CACHE_LOCK = Lock()
_HEATMAP_CACHE: dict[tuple[str, str], tuple[float, MarketHeatmap]] = {}
INDUSTRY_GROUP_MAP: dict[str, str] = {
    "国有大型银行Ⅱ": "银行",
    "股份制银行Ⅱ": "银行",
    "城商行Ⅱ": "银行",
    "农商行Ⅱ": "银行",
    "其他银行Ⅱ": "银行",
    "银行Ⅱ": "银行",
    "证券Ⅱ": "非银金融",
    "保险Ⅱ": "非银金融",
    "多元金融": "非银金融",
    "半导体": "电子",
    "消费电子": "电子",
    "元件": "电子",
    "光学光电子": "电子",
    "其他电子Ⅱ": "电子",
    "电子化学品Ⅱ": "电子",
    "通信服务": "通信",
    "通信设备": "通信",
    "软件开发": "计算机",
    "IT服务Ⅱ": "计算机",
    "计算机设备": "计算机",
    "游戏Ⅱ": "传媒",
    "影视院线": "传媒",
    "出版": "传媒",
    "广告营销": "传媒",
    "数字媒体": "传媒",
    "电视广播Ⅱ": "传媒",
    "电池": "电力设备",
    "光伏设备": "电力设备",
    "风电设备": "电力设备",
    "电网设备": "电力设备",
    "电机Ⅱ": "电力设备",
    "其他电源设备Ⅱ": "电力设备",
    "汽车零部件": "汽车",
    "乘用车": "汽车",
    "商用车": "汽车",
    "汽车服务": "汽车",
    "摩托车及其他": "汽车",
    "通用设备": "机械设备",
    "专用设备": "机械设备",
    "自动化设备": "机械设备",
    "工程机械": "机械设备",
    "轨交设备Ⅱ": "机械设备",
    "白色家电": "家用电器",
    "黑色家电": "家用电器",
    "小家电": "家用电器",
    "厨卫电器": "家用电器",
    "照明设备Ⅱ": "家用电器",
    "家电零部件Ⅱ": "家用电器",
    "其他家电Ⅱ": "家用电器",
    "工业金属": "有色金属",
    "贵金属": "有色金属",
    "小金属": "有色金属",
    "能源金属": "有色金属",
    "金属新材料": "有色金属",
    "炼化及贸易": "石油石化",
    "油服工程": "石油石化",
    "油气开采Ⅱ": "石油石化",
    "化学原料": "基础化工",
    "化学制品": "基础化工",
    "化学纤维": "基础化工",
    "农化制品": "基础化工",
    "塑料": "基础化工",
    "橡胶": "基础化工",
    "非金属材料Ⅱ": "基础化工",
    "化学制药": "医药生物",
    "创新药": "医药生物",
    "中药Ⅱ": "医药生物",
    "生物制品": "医药生物",
    "医疗器械": "医药生物",
    "医疗服务": "医药生物",
    "医药商业": "医药生物",
    "白酒Ⅱ": "食品饮料",
    "非白酒": "食品饮料",
    "饮料乳品": "食品饮料",
    "食品加工": "食品饮料",
    "调味发酵品Ⅱ": "食品饮料",
    "休闲食品": "食品饮料",
    "养殖业": "农林牧渔",
    "种植业": "农林牧渔",
    "饲料": "农林牧渔",
    "农产品加工": "农林牧渔",
    "动物保健Ⅱ": "农林牧渔",
    "渔业": "农林牧渔",
    "林业Ⅱ": "农林牧渔",
    "农业综合Ⅱ": "农林牧渔",
    "航运港口": "交通运输",
    "铁路公路": "交通运输",
    "航空机场": "交通运输",
    "物流": "交通运输",
    "房屋建设Ⅱ": "建筑装饰",
    "基础建设": "建筑装饰",
    "专业工程": "建筑装饰",
    "装修装饰Ⅱ": "建筑装饰",
    "工程咨询服务Ⅱ": "建筑装饰",
    "水泥": "建筑材料",
    "玻璃玻纤": "建筑材料",
    "装修建材": "建筑材料",
    "房地产开发": "房地产",
    "房地产服务": "房地产",
    "电力": "公用事业",
    "燃气Ⅱ": "公用事业",
    "军工电子Ⅱ": "国防军工",
    "航空装备Ⅱ": "国防军工",
    "航天装备Ⅱ": "国防军工",
    "地面兵装Ⅱ": "国防军工",
    "航海装备Ⅱ": "国防军工",
    "煤炭开采": "煤炭",
    "焦炭Ⅱ": "煤炭",
    "普钢": "钢铁",
    "特钢Ⅱ": "钢铁",
    "冶钢原料": "钢铁",
    "造纸": "轻工制造",
    "包装印刷": "轻工制造",
    "家居用品": "轻工制造",
    "文娱用品": "轻工制造",
    "服装家纺": "纺织服饰",
    "纺织制造": "纺织服饰",
    "饰品": "纺织服饰",
    "化妆品": "美容护理",
    "医疗美容": "美容护理",
    "个护用品": "美容护理",
    "一般零售": "商贸零售",
    "专业连锁Ⅱ": "商贸零售",
    "互联网电商": "商贸零售",
    "贸易Ⅱ": "商贸零售",
    "旅游零售Ⅱ": "商贸零售",
    "酒店餐饮": "社会服务",
    "旅游及景区": "社会服务",
    "教育": "社会服务",
    "专业服务": "社会服务",
    "体育Ⅱ": "社会服务",
    "环境治理": "环保",
    "环保设备Ⅱ": "环保",
    "综合Ⅱ": "综合",
    "综合": "综合",
}


def _market_stage(now: datetime) -> str:
    if now.weekday() >= 5:
        return "非交易日兜底快照"
    current = now.strftime("%H:%M")
    if "09:30" <= current <= "11:30" or "13:00" <= current <= "15:00":
        return "盘中快照"
    return "非交易时段快照"


def _weighted_change(nodes: list[HeatmapNode]) -> float:
    total_weight = sum(max(node.weight, 0.1) for node in nodes)
    if total_weight <= 0:
        return 0
    return round(sum(node.change_pct * max(node.weight, 0.1) for node in nodes) / total_weight, 2)


def _normalize_industry_name(value: str) -> str:
    return str(value or "未分类").strip().replace(" ", "") or "未分类"


def _industry_group_name(sub_industry: str, industry: str = "") -> str:
    normalized_sub_industry = _normalize_industry_name(sub_industry)
    mapped = INDUSTRY_GROUP_MAP.get(normalized_sub_industry)
    if mapped:
        return mapped
    normalized_industry = _normalize_industry_name(industry)
    if normalized_industry not in {"", "未分类"} and normalized_industry != normalized_sub_industry:
        return normalized_industry
    if normalized_sub_industry not in {"", "未分类"}:
        return normalized_sub_industry
    return "其他"


def normalize_heatmap_node_industry(node: HeatmapNode) -> HeatmapNode:
    original_industry = _normalize_industry_name(node.industry)
    sub_industry = _normalize_industry_name(node.sub_industry or node.industry)
    node.sub_industry = sub_industry
    node.industry = _industry_group_name(sub_industry, original_industry)
    return node


def _build_sub_industries(nodes: list[HeatmapNode]) -> list[HeatmapSubIndustry]:
    grouped: dict[str, list[HeatmapNode]] = defaultdict(list)
    for node in nodes:
        grouped[_normalize_industry_name(node.sub_industry or node.industry)].append(node)

    sub_industries: list[HeatmapSubIndustry] = []
    for name, children in grouped.items():
        advance_count = len([item for item in children if item.change_pct > 0.05])
        decline_count = len([item for item in children if item.change_pct < -0.05])
        flat_count = len(children) - advance_count - decline_count
        sub_industries.append(
            HeatmapSubIndustry(
                name=name,
                stock_count=len(children),
                advance_count=advance_count,
                flat_count=flat_count,
                decline_count=decline_count,
                turnover_amount=round(sum(item.turnover_amount for item in children), 2),
                weight=round(sum(max(item.weight, 0.1) for item in children), 2),
                change_pct=_weighted_change(children),
                children=sorted(children, key=lambda item: item.weight, reverse=True),
            )
        )
    return sorted(sub_industries, key=lambda item: item.weight, reverse=True)


def _build_industries(nodes: list[HeatmapNode]) -> list[HeatmapIndustry]:
    grouped: dict[str, list[HeatmapNode]] = defaultdict(list)
    for node in nodes:
        grouped[node.industry].append(node)

    industries: list[HeatmapIndustry] = []
    for name, children in grouped.items():
        display_children = sorted(children, key=lambda item: item.weight, reverse=True)[:MAX_STOCKS_PER_INDUSTRY]
        advance_count = len([item for item in children if item.change_pct > 0.05])
        decline_count = len([item for item in children if item.change_pct < -0.05])
        flat_count = len(children) - advance_count - decline_count
        industries.append(
            HeatmapIndustry(
                name=name,
                stock_count=len(children),
                advance_count=advance_count,
                flat_count=flat_count,
                decline_count=decline_count,
                turnover_amount=round(sum(item.turnover_amount for item in children), 2),
                weight=round(sum(max(item.weight, 0.1) for item in children), 2),
                change_pct=_weighted_change(children),
                children=display_children,
                # The complete universe remains in the data-source layer. The API
                # only carries display nodes, avoiding a second duplicate copy.
                sub_industries=[],
            )
        )
    return sorted(industries, key=lambda item: item.weight, reverse=True)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    temp_path.replace(path)


def _write_snapshot(heatmap: MarketHeatmap) -> None:
    try:
        _write_json_atomic(SNAPSHOT_DIR / "latest.json", heatmap.model_dump(mode="json"))
    except OSError:
        return


def _parse_replay_time(date_text: str, time_text: str) -> datetime | None:
    try:
        return datetime.strptime(f"{date_text} {time_text}", "%Y-%m-%d %H-%M")
    except ValueError:
        return None


def _replay_file_time(path: Any, date_text: str) -> datetime | None:
    return _parse_replay_time(date_text, getattr(path, "stem", ""))


def _archive_replay_snapshot(heatmap: MarketHeatmap) -> None:
    snapshot_time = heatmap.updated_at
    current = snapshot_time.strftime("%H:%M")
    if snapshot_time.weekday() >= 5 or not ("09:30" <= current <= "11:30" or "13:00" <= current <= "15:00"):
        return
    date_text = snapshot_time.strftime("%Y-%m-%d")
    day_dir = REPLAY_DIR / date_text
    try:
        day_dir.mkdir(parents=True, exist_ok=True)
        existing = sorted(day_dir.glob("*.json"))
        last_time = None
        if existing:
            last_time = _replay_file_time(existing[-1], date_text)
        if last_time and snapshot_time - last_time < REPLAY_INTERVAL:
            return
        path = day_dir / f"{snapshot_time:%H-%M}.json"
        if path.exists():
            return
        _write_json_atomic(path, heatmap.model_dump(mode="json"))
        replay_days = sorted((item for item in REPLAY_DIR.iterdir() if item.is_dir()), key=lambda item: item.name, reverse=True)
        for expired_day in replay_days[MAX_REPLAY_DAYS:]:
            for expired_snapshot in expired_day.glob("*.json"):
                expired_snapshot.unlink(missing_ok=True)
            try:
                expired_day.rmdir()
            except OSError:
                pass
    except OSError:
        return


def list_heatmap_replay_dates() -> list[str]:
    if not REPLAY_DIR.exists():
        return []
    dates = [path.name for path in REPLAY_DIR.iterdir() if path.is_dir() and _parse_replay_time(path.name, "00-00")]
    return sorted(dates, reverse=True)


def list_heatmap_replay_timeline(date_text: str) -> list[dict[str, Any]]:
    day_dir = REPLAY_DIR / date_text
    if not _parse_replay_time(date_text, "00-00") or not day_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(day_dir.glob("*.json")):
        if not _replay_file_time(path, date_text):
            continue
        try:
            heatmap = MarketHeatmap.model_validate_json(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        items.append(
            {
                "date": date_text,
                "time": path.stem,
                "label": path.stem.replace("-", ":"),
                "source": heatmap.source,
                "snapshot_type": heatmap.summary.snapshot_type,
                "stock_count": heatmap.stock_count,
                "industry_count": heatmap.industry_count,
                "advance_count": heatmap.summary.advance_count,
                "flat_count": heatmap.summary.flat_count,
                "decline_count": heatmap.summary.decline_count,
                "updated_at": heatmap.updated_at.isoformat(),
            }
        )
    return items


def load_heatmap_replay_snapshot(date_text: str, time_text: str) -> MarketHeatmap | None:
    if not _parse_replay_time(date_text, time_text):
        return None
    path = REPLAY_DIR / date_text / f"{time_text}.json"
    if not path.exists():
        return None
    try:
        return MarketHeatmap.model_validate_json(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def load_latest_heatmap_replay_snapshot(date_text: str) -> MarketHeatmap | None:
    timeline = list_heatmap_replay_timeline(date_text)
    if not timeline:
        return None
    return load_heatmap_replay_snapshot(date_text, timeline[-1]["time"])


def _load_latest_non_fallback_replay_snapshot() -> MarketHeatmap | None:
    for date_text in list_heatmap_replay_dates():
        timeline = list_heatmap_replay_timeline(date_text)
        for item in reversed(timeline):
            snapshot = load_heatmap_replay_snapshot(date_text, item["time"])
            if not snapshot:
                continue
            if snapshot.summary.snapshot_type == "兜底":
                continue
            if "兜底" in snapshot.source:
                continue
            if snapshot.stock_count <= 0 or snapshot.industry_count <= 0:
                continue
            return snapshot
    return None


def _build_market_heatmap(market: str, period: str, data_result: DataResult | None) -> MarketHeatmap:
    now = datetime.now()
    data_result = data_result or get_data_source_router().get("heatmap")
    usable_statuses = {"可用", "部分可用", "回退", "过期"}
    if data_result.status in usable_statuses and isinstance(data_result.data, list) and data_result.data:
        nodes = [normalize_heatmap_node_industry(HeatmapNode(**item)) for item in data_result.data]
        source = data_result.source
        snapshot_type = "实时" if data_result.status != "过期" and ("实时行情" in source or "公开行情" in source) else "缓存"
        warnings = [
            "热力图已接入正式数据适配器；板块/行业口径按当前来源字段展示",
            f"页面数据按大行业保留市值权重前 {MAX_STOCKS_PER_INDUSTRY} 只；全市场统计仍基于完整样本。",
            source if "缓存" in source else "",
            data_result.evidence_summary or data_result.message,
        ]
        if data_result.status == "过期":
            warnings.append("当前热力图来自过期缓存或本地快照，不按实时行情解释。")
        warnings = [warning for warning in warnings if warning]
    else:
        replay_snapshot = _load_latest_non_fallback_replay_snapshot()
        if replay_snapshot:
            warnings = [warning for warning in replay_snapshot.summary.warnings if warning]
            warnings.append("实时热力图取数失败，已同步最近一份本地有效快照。")
            if data_result.message:
                warnings.append(data_result.message)
            synced_snapshot = replay_snapshot.model_copy(deep=True)
            synced_snapshot.market = market or synced_snapshot.market
            synced_snapshot.period = period or synced_snapshot.period
            synced_snapshot.summary.warnings = warnings
            _write_snapshot(synced_snapshot)
            return synced_snapshot
        nodes = [
            normalize_heatmap_node_industry(HeatmapNode(
                **{
                    "market_cap_yi": item.get("market_cap_yi") or item.get("weight") or 0,
                    "market_cap_source": item.get("market_cap_source") or "fallback",
                    "board": item.get("board") or "主板",
                    **item,
                }
            ))
            for item in FALLBACK_NODES
        ]
        source = "本地兜底快照"
        snapshot_type = "兜底"
        warnings = [
            "当前为第一阶段热力图结构快照，不写入正式业务结论",
            "实时行情和行业全量覆盖将在后续数据源适配分支接入",
            data_result.message,
        ]
    industries = _build_industries(nodes)
    pass_line = calculate_market_pass_line(
        [item.model_dump(mode="python") for item in nodes],
        total_stock_count=len(nodes),
        updated_at=now,
    )
    advance_count = len([item for item in nodes if item.change_pct > 0.05])
    decline_count = len([item for item in nodes if item.change_pct < -0.05])
    flat_count = len(nodes) - advance_count - decline_count
    if not TOKEN_FILE.exists():
        warnings.append("未找到 token.json，实时数据源探测不可用")

    heatmap = MarketHeatmap(
        market=market or "全市场",
        period=period or "日内",
        updated_at=now,
        source=source,
        stock_count=len(nodes),
        industry_count=len(industries),
        summary=HeatmapSummary(
            advance_count=advance_count,
            flat_count=flat_count,
            decline_count=decline_count,
            limit_up_count=len([item for item in nodes if item.change_pct >= 9.8]),
            limit_down_count=len([item for item in nodes if item.change_pct <= -9.8]),
            turnover_amount=round(sum(item.turnover_amount for item in nodes), 2),
            pass_return_pct=pass_line["pass_return_pct"],
            pass_return_sample_count=pass_line["pass_return_sample_count"],
            pass_return_coverage=pass_line["pass_return_coverage"],
            pass_return_status=pass_line["pass_return_status"],
            pass_return_is_stale=snapshot_type != "实时",
            pass_return_method_version=pass_line["pass_return_method_version"],
            pass_return_refresh_seconds=pass_line["pass_return_refresh_seconds"],
            pass_return_updated_at=now,
            market_stage=_market_stage(now),
            updated_at=now,
            source=source,
            snapshot_type=snapshot_type,
            warnings=warnings,
        ),
        industries=industries,
    )
    _write_snapshot(heatmap)
    _archive_replay_snapshot(heatmap)
    return heatmap


def get_market_heatmap(market: str = "全市场", period: str = "日内", data_result: DataResult | None = None) -> MarketHeatmap:
    cache_key = (market or "全市场", period or "日内")
    with _HEATMAP_CACHE_LOCK:
        cached = _HEATMAP_CACHE.get(cache_key)
        if cached and monotonic() - cached[0] < HEATMAP_CACHE_TTL_SECONDS:
            return cached[1].model_copy(deep=True)
        heatmap = _build_market_heatmap(cache_key[0], cache_key[1], data_result)
        _HEATMAP_CACHE[cache_key] = (monotonic(), heatmap)
        return heatmap.model_copy(deep=True)
