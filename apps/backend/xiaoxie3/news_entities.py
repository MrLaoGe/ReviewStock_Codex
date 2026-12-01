from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .contracts import NewsEvent
from .data_sources.cache import DataSourceCache


STOCK_CODE_PATTERN = re.compile(r"(?<!\d)([036]\d{5})(?!\d)")

SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "AI": ("AI", "人工智能", "大模型", "智能体", "AIGC"),
    "算力": ("算力", "数据中心", "液冷", "服务器", "GPU"),
    "机器人": ("机器人", "人形机器人", "减速器", "伺服", "灵巧手"),
    "半导体": ("半导体", "芯片", "光刻", "晶圆", "存储", "封测"),
    "通信": ("通信", "光模块", "光通信", "CPO", "6G"),
    "新能源": ("新能源", "锂电", "储能", "光伏", "风电", "固态电池"),
    "低空经济": ("低空", "eVTOL", "无人机", "通航"),
    "军工": ("军工", "航天", "商业航天", "卫星", "导弹"),
    "医药": ("医药", "创新药", "医疗器械", "疫苗", "CXO"),
    "消费电子": ("消费电子", "MR", "AR", "VR", "手机"),
    "汽车": ("汽车", "智能驾驶", "无人驾驶", "特斯拉", "车路云"),
    "金融": ("券商", "银行", "保险", "金融", "互联互通"),
    "消费": ("消费", "零售", "白酒", "食品饮料", "家电"),
    "有色金属": ("有色", "黄金", "铜", "铝", "稀土", "小金属"),
}

BUSINESS_KEYWORDS = (
    "回购",
    "增持",
    "减持",
    "并购",
    "重组",
    "中标",
    "订单",
    "业绩预增",
    "业绩预减",
    "扭亏",
    "亏损",
    "立案",
    "问询",
    "处罚",
    "诉讼",
    "退市",
    "涨停",
    "跌停",
    "降准",
    "降息",
    "补贴",
    "规划",
    "突破",
    "发布会",
)

BASE_TAGS = {
    "宏观政策",
    "产业政策",
    "公司公告",
    "业绩财报",
    "市场异动",
    "题材催化",
    "海外映射",
    "风险事件",
    "资金机构",
    "交易日历",
    "利好",
    "利空",
    "中性",
    "分歧",
    "全市场",
    "指数",
    "行业",
    "个股",
    "海外",
    "未知",
}


@dataclass(frozen=True)
class StockEntity:
    code: str
    name: str
    industry: str


class StockEntityIndex:
    def __init__(self, entities: list[StockEntity]) -> None:
        self.by_code = {entity.code: entity for entity in entities if entity.code}
        self.by_name = {entity.name: entity for entity in entities if entity.name}
        self.long_names = sorted(
            (name for name in self.by_name if len(name) >= 4),
            key=len,
            reverse=True,
        )

    @classmethod
    def from_heatmap_cache(cls) -> "StockEntityIndex":
        payload, _age = DataSourceCache().load_latest_result_payload("heatmap")
        rows = payload.get("data", []) if isinstance(payload, dict) else []
        entities: list[StockEntity] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            code = _clean_code(row.get("code") or row.get("f12"))
            name = str(row.get("name") or row.get("f14") or "").strip()
            industry = str(row.get("sub_industry") or row.get("industry") or "").strip()
            if code and name:
                entities.append(StockEntity(code=code, name=name, industry=industry))
        return cls(entities)

    def resolve(self, text: str, explicit_codes: list[str]) -> list[StockEntity]:
        resolved: list[StockEntity] = []
        seen: set[str] = set()
        for code in explicit_codes:
            entity = self.by_code.get(_clean_code(code))
            if entity and entity.code not in seen:
                seen.add(entity.code)
                resolved.append(entity)

        normalized_text = str(text or "")
        for name in self.long_names:
            if name not in normalized_text:
                continue
            entity = self.by_name[name]
            if entity.code not in seen:
                seen.add(entity.code)
                resolved.append(entity)
            if len(resolved) >= 12:
                break
        return resolved


@lru_cache(maxsize=1)
def get_stock_entity_index() -> StockEntityIndex:
    return StockEntityIndex.from_heatmap_cache()


def extract_explicit_codes(row: dict[str, Any] | None, text: str) -> list[str]:
    values: list[str] = []
    source = row or {}
    raw_codes = source.get("related_codes")
    if isinstance(raw_codes, list):
        values.extend(str(value) for value in raw_codes)
    elif raw_codes:
        values.extend(re.split(r"[,，/、\s]+", str(raw_codes)))
    for key in ("code", "stock_code", "security_code"):
        if source.get(key):
            values.append(str(source[key]))
    values.extend(STOCK_CODE_PATTERN.findall(str(text or "")))
    return _unique([code for value in values for code in [_clean_code(value)] if code])


def extract_sector_keywords(text: str) -> list[str]:
    source = str(text or "")
    return [sector for sector, keywords in SECTOR_KEYWORDS.items() if any(keyword in source for keyword in keywords)]


def extract_business_keywords(text: str) -> list[str]:
    source = str(text or "")
    return [keyword for keyword in BUSINESS_KEYWORDS if keyword in source]


def enrich_event_entities(event: NewsEvent, index: StockEntityIndex | None = None) -> NewsEvent:
    entity_index = index or get_stock_entity_index()
    text = f"{event.title} {event.summary}"
    explicit_codes = _unique([*event.related_codes, *extract_explicit_codes(None, text)])
    entities = entity_index.resolve(text, explicit_codes)
    codes = _unique([*explicit_codes, *[entity.code for entity in entities]])
    sectors = _unique(
        [
            *event.related_sectors,
            *[entity.industry for entity in entities if entity.industry],
            *extract_sector_keywords(text),
        ]
    )
    business_keywords = extract_business_keywords(text)
    target_tags = [f"标的:{entity.name}({entity.code})" for entity in entities]
    keyword_tags = [f"关键词:{keyword}" for keyword in business_keywords]
    retained_tags = [
        tag
        for tag in event.tags
        if tag in BASE_TAGS or (tag not in event.related_sectors and not tag.startswith(("标的:", "关键词:")))
    ]
    tags = _unique([event.type, event.sentiment, event.scope, *sectors, *retained_tags, *target_tags, *keyword_tags])
    scope = "个股" if codes else "行业" if sectors else event.scope
    confidence = event.confidence
    if confidence == "低" and (codes or sectors):
        confidence = "中"
    return event.model_copy(
        update={
            "related_codes": codes,
            "related_sectors": sectors,
            "tags": tags,
            "scope": scope,
            "confidence": confidence,
        }
    )


def display_tags(tags: list[str]) -> list[str]:
    return [tag for tag in tags if tag.startswith(("标的:", "关键词:"))]


def _clean_code(value: Any) -> str:
    match = STOCK_CODE_PATTERN.search(str(value or ""))
    return match.group(1) if match else ""


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result
