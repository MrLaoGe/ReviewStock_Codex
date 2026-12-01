from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

@dataclass(frozen=True)
class IndustryGroup:
    name: str
    children: tuple[str, ...]


INDUSTRY_GROUPS = (
    IndustryGroup("电子", ("半导体", "元件", "光学光电子", "消费电子", "其他电子Ⅱ", "电子化学品Ⅱ")),
    IndustryGroup("电力设备", ("电池", "光伏设备", "风电设备", "电网设备", "电机Ⅱ", "其他电源设备Ⅱ")),
    IndustryGroup("机械设备", ("通用设备", "专用设备", "自动化设备", "工程机械")),
    IndustryGroup("医药生物", ("化学制药", "中药Ⅱ", "生物制品", "医疗器械", "医疗服务", "医药商业")),
    IndustryGroup("基础化工", ("化学制品", "化学原料", "化学纤维", "塑料", "橡胶", "农化制品", "非金属材料Ⅱ")),
    IndustryGroup("有色金属", ("贵金属", "小金属", "能源金属")),
    IndustryGroup("建筑材料", ("水泥", "玻璃玻纤", "装修建材")),
    IndustryGroup("建筑装饰", ("工程咨询服务Ⅱ", "装修装饰Ⅱ")),
    IndustryGroup("传媒", ("广告营销", "游戏Ⅱ", "数字媒体", "出版", "影视院线", "电视广播Ⅱ")),
    IndustryGroup("汽车", ("汽车零部件", "汽车服务")),
    IndustryGroup("交通运输", ("铁路公路", "航空机场", "航运港口", "物流")),
    IndustryGroup("房地产", ("房地产开发", "房地产服务")),
    IndustryGroup("商贸零售", ("一般零售", "贸易Ⅱ")),
    IndustryGroup("社会服务", ("教育", "专业服务")),
    IndustryGroup("纺织服饰", ("纺织制造", "服装家纺")),
    IndustryGroup("轻工制造", ("家居用品", "饰品")),
    IndustryGroup("非银金融", ("证券Ⅱ", "保险Ⅱ", "多元金融")),
    IndustryGroup("通信", ("通信设备", "通信服务")),
    IndustryGroup("计算机", ("软件开发", "计算机设备")),
    IndustryGroup("公用事业", ("电力", "燃气Ⅱ")),
    IndustryGroup("综合", ("综合Ⅱ",)),
)

INDUSTRY_NAME_ALIASES = {
    "银行Ⅱ": "银行",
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

LEVEL_ONE_INDUSTRY_NAMES = {
    "农林牧渔",
    "基础化工",
    "钢铁",
    "有色金属",
    "电子",
    "家用电器",
    "食品饮料",
    "纺织服饰",
    "轻工制造",
    "医药生物",
    "公用事业",
    "交通运输",
    "房地产",
    "商贸零售",
    "社会服务",
    "综合",
    "建筑材料",
    "建筑装饰",
    "电力设备",
    "国防军工",
    "计算机",
    "传媒",
    "通信",
    "银行",
    "非银金融",
    "汽车",
    "机械设备",
    "煤炭",
    "石油石化",
    "环保",
    "美容护理",
}

ADDITIVE_MONEY_FIELDS = (
    "main_net_inflow",
    "super_large_net_inflow",
    "large_net_inflow",
    "medium_net_inflow",
    "small_net_inflow",
)
NON_ADDITIVE_FIELDS = (
    "change_pct",
    "main_net_inflow_pct",
    "super_large_net_inflow_pct",
    "large_net_inflow_pct",
    "medium_net_inflow_pct",
    "small_net_inflow_pct",
)


def normalize_industry_name(value: Any) -> str:
    name = str(value or "").strip()
    if name.endswith("II"):
        name = f"{name[:-2]}Ⅱ"
    return INDUSTRY_NAME_ALIASES.get(name, name)


def _sum_optional(rows: Iterable[dict[str, Any]], field: str) -> float | None:
    values = [row.get(field) for row in rows if row.get(field) is not None]
    return float(sum(values)) if values else None


def _latest_source_time(rows: Iterable[dict[str, Any]]) -> str:
    values = [str(row.get("source_updated_at") or "") for row in rows]
    return max((value for value in values if value), default="")


def _child_sum_row(group: IndustryGroup, rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "category": "industry",
        "code": f"L1:{group.name}",
        "name": group.name,
        "leading_stock": "",
        "leading_stock_code": "",
        "source_updated_at": _latest_source_time(rows),
        "classification_level": "level1",
        "aggregation_method": "child_sum",
        "component_names": [normalize_industry_name(row.get("name")) for row in rows],
    }
    for field in ADDITIVE_MONEY_FIELDS:
        result[field] = _sum_optional(rows, field)
    for field in NON_ADDITIVE_FIELDS:
        result[field] = None
    return result


def normalize_industry_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return non-overlapping level-one rows while preserving source amounts.

    A source parent is authoritative and is never added to its children. Child
    amounts are summed only when the parent is absent and every configured child
    is present. Ratios and price changes are never additive.
    """

    prepared: list[tuple[int, dict[str, Any]]] = []
    by_name: dict[str, tuple[int, dict[str, Any]]] = {}
    for index, original in enumerate(rows):
        row = dict(original)
        name = normalize_industry_name(row.get("name"))
        if not name:
            continue
        row["name"] = name
        prepared.append((index, row))
        by_name.setdefault(name, (index, row))

    grouped_names = {group.name for group in INDUSTRY_GROUPS}
    child_names = {child for group in INDUSTRY_GROUPS for child in group.children}
    output: list[tuple[int, dict[str, Any]]] = []

    for group in INDUSTRY_GROUPS:
        present_children = [by_name[child] for child in group.children if child in by_name]
        if group.name in by_name:
            index, parent = by_name[group.name]
            result = dict(parent)
            result.update(
                classification_level="level1",
                aggregation_method="source_parent",
                component_names=[item[1]["name"] for item in present_children],
            )
            output.append((index, result))
        elif len(present_children) == len(group.children):
            ordered_children = [by_name[child] for child in group.children]
            output.append(
                (
                    min(item[0] for item in ordered_children),
                    _child_sum_row(group, [item[1] for item in ordered_children]),
                )
            )

    for index, row in prepared:
        name = row["name"]
        if name in grouped_names or name in child_names or name not in LEVEL_ONE_INDUSTRY_NAMES:
            continue
        if by_name[name][0] != index:
            continue
        result = dict(row)
        result["name"] = name
        result.update(classification_level="level1", aggregation_method="source_direct", component_names=[])
        output.append((index, result))

    return [row for _index, row in sorted(output, key=lambda item: item[0])]


def normalize_capital_flow_rows(category: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if category == "industry":
        return normalize_industry_rows(rows)
    if category == "subindustry":
        level_one_names = {normalize_industry_name(name) for name in LEVEL_ONE_INDUSTRY_NAMES}
        output: list[dict[str, Any]] = []
        seen_names: set[str] = set()
        for row in rows:
            name = normalize_industry_name(row.get("name"))
            if not name or name in level_one_names or name in seen_names:
                continue
            seen_names.add(name)
            output.append(
                {
                    **row,
                    "name": name,
                    "category": "subindustry",
                    "classification_level": "level2",
                    "aggregation_method": "source_direct",
                    "component_names": [],
                }
            )
        return output
    return [
        {
            **row,
            "classification_level": "concept",
            "aggregation_method": "source_direct",
            "component_names": [],
        }
        for row in rows
    ]
