from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .contracts import NewsAiReading, NewsEvent
from .data_sources import DataResult, DataSourcePolicy, get_data_source_router
from .news_entities import enrich_event_entities, extract_explicit_codes, extract_sector_keywords
from .paths import RUNTIME_DIR


NEWS_RUNTIME_DIR = RUNTIME_DIR / "news"
LATEST_NEWS_PATH = NEWS_RUNTIME_DIR / "latest.json"
NEWS_TYPES = ["宏观政策", "产业政策", "公司公告", "业绩财报", "市场异动", "题材催化", "海外映射", "风险事件", "资金机构", "交易日历"]
CURRENT_NEWS_SOURCE_KEYWORDS = ("财联社电报", "东方财富公告")

EARNINGS_WORDS = ("业绩", "年报", "半年报", "季报", "净利", "净利润", "归母净利润", "扣非净利润", "营收", "营业收入", "毛利", "预告", "预报")
EARNINGS_EVENT_WORDS = (
    "业绩预告",
    "业绩预报",
    "业绩预增",
    "业绩预减",
    "业绩快报",
    "中报预告",
    "年报",
    "半年报",
    "中报",
    "季报",
    "财报",
    "净利",
    "净利润",
    "营业利润",
    "营收",
    "营业收入",
    "毛利",
)
EARNINGS_NEGATIVE_WORDS = (
    "净利润同比下降",
    "净利润同比减少",
    "净利润同比下滑",
    "净利润下降",
    "净利润减少",
    "净利润下滑",
    "归母净利润同比下降",
    "归母净利润同比减少",
    "扣非净利润同比下降",
    "营收同比下降",
    "营收同比减少",
    "营业收入同比下降",
    "业绩预减",
    "业绩亏损",
    "预亏",
    "预计亏损",
    "预计净亏损",
    "净亏损",
    "由盈转亏",
    "盈转亏",
    "续亏",
    "亏损扩大",
    "同比下降",
    "同比减少",
    "同比下滑",
    "大幅下降",
    "大幅减少",
    "毛利下降",
    "毛利下滑",
)
EARNINGS_POSITIVE_WORDS = (
    "业绩预增",
    "预增",
    "同比预增",
    "净利同比预增",
    "净利同比增长",
    "净利增长",
    "净利润同比增长",
    "净利润增长",
    "归母净利润同比增长",
    "扣非净利润同比增长",
    "营收同比增长",
    "营业收入同比增长",
    "同比增长",
    "同比增加",
    "扭亏",
    "扭亏为盈",
    "由亏转盈",
    "大幅增长",
    "利润增加",
)
EARNINGS_NEGATIVE_PATTERNS = (
    re.compile(r"(净利润|归母净利润|扣非净利润|营收|营业收入|毛利).{0,12}(下降|减少|下滑|降低)"),
    re.compile(r"(预计|预告|上半年|半年度|年度|季度).{0,12}(净亏损|亏损|预亏)"),
    re.compile(r"(由盈转亏|盈转亏|续亏|亏损扩大)"),
)
EARNINGS_HEADLINE_WINDOW = 96


def list_news_events(
    *,
    limit: int = 80,
    type_filter: str | None = None,
    sentiment: str | None = None,
    scope: str | None = None,
    confidence: str | None = None,
) -> list[NewsEvent]:
    events, result_status = build_news_events()
    if result_status == "fallback":
        events = [_downgrade_event_for_fallback(event) for event in events]
    filtered = []
    for event in events:
        if type_filter and event.type != type_filter:
            continue
        if sentiment and event.sentiment != sentiment:
            continue
        if scope and event.scope != scope:
            continue
        if confidence and event.confidence != confidence:
            continue
        filtered.append(event)
    safe_limit = max(1, min(limit, 300))
    return filtered[:safe_limit]


def build_news_events(*, force: bool = False) -> tuple[list[NewsEvent], str]:
    router = get_data_source_router()
    news_policy = DataSourcePolicy(ttl_seconds=0) if force else None
    raw_results = [
        ("新闻", router.get("news", policy=news_policy)),
        ("公告", router.get("announcements")),
    ]
    events = _events_from_results(raw_results)
    if events:
        return events, "live"
    cached = load_latest_news_events()
    if cached:
        return cached, "fallback"
    return [], "empty"


def sync_news_events(*, force: bool = False) -> dict[str, Any]:
    events, status = build_news_events(force=force)
    NEWS_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    payload = {
        "updated_at": now.isoformat(),
        "status": "过期" if status == "fallback" else "可用" if events else "不可用",
        "source": "财联社电报 + 东方财富个股公告",
        "event_count": len(events),
        "events": [event.model_dump(mode="json") for event in events],
    }
    LATEST_NEWS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_dir = NEWS_RUNTIME_DIR / "history" / now.strftime("%Y-%m-%d")
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"{now:%H-%M-%S}.json"
    archive_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    radar_status: dict[str, Any] = {}
    try:
        from .news_radar import sync_news_radar

        radar = sync_news_radar(events=events, status=status, force=force)
        radar_status = {
            "radar_events": radar.summary.total_events,
            "radar_topics": len(radar.topics),
            "llm_status": radar.llm_status,
        }
    except Exception as exc:
        radar_status = {"radar_error": repr(exc)[:300]}
    return {
        "ok": True,
        "path": str(LATEST_NEWS_PATH),
        "archive": str(archive_path),
        "event_count": len(events),
        "status": payload["status"],
        **radar_status,
    }


def load_latest_news_events() -> list[NewsEvent]:
    if not LATEST_NEWS_PATH.exists():
        return []
    try:
        payload = json.loads(LATEST_NEWS_PATH.read_text(encoding="utf-8-sig"))
        return [
            event
            for item in payload.get("events", [])
            if isinstance(item, dict)
            for event in [NewsEvent.model_validate(item)]
            if _is_current_news_event(event)
        ]
    except Exception:
        return []


def _is_current_news_event(event: NewsEvent) -> bool:
    source_text = f"{event.source} {event.raw_source}"
    return any(keyword in source_text for keyword in CURRENT_NEWS_SOURCE_KEYWORDS)


def _events_from_results(raw_results: list[tuple[str, DataResult]]) -> list[NewsEvent]:
    by_id: dict[str, NewsEvent] = {}
    by_fingerprint: dict[str, str] = {}
    for item_type, result in raw_results:
        rows = result.data if isinstance(result.data, list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            event = normalize_news_row(row, item_type=item_type, result=result)
            if not event:
                continue
            fingerprint = _event_fingerprint(event)
            existing_id = by_fingerprint.get(fingerprint) or _find_similar_event_id(event, by_id.values())
            if existing_id and existing_id in by_id:
                by_id[existing_id] = _merge_news_events(by_id[existing_id], event)
                by_fingerprint[fingerprint] = existing_id
                continue
            if event.id not in by_id:
                by_id[event.id] = event
                by_fingerprint[fingerprint] = event.id
    return sorted(by_id.values(), key=lambda item: item.publish_time or "", reverse=True)


def normalize_news_row(row: dict[str, Any], *, item_type: str, result: DataResult) -> NewsEvent | None:
    title = _pick_text(row, "title", "title_ch", "notice_title", "art_title")
    if not title:
        return None
    summary = _pick_text(row, "summary", "content", "digest", "description")
    url = _pick_text(row, "url", "Url", "link", "share_url", "newsUrl")
    publish_time = _pick_text(row, "publish_time", "time", "showTime", "date", "notice_date")
    source = _pick_text(row, "source", "media", "source_name") or result.source
    raw_source = result.source or source
    text = f"{title} {summary}"
    related_codes = _related_codes(row, text)
    related_sectors = _merge_unique(_related_sectors(text), _string_list(row.get("related_sectors")))
    news_type = _classify_type(text, item_type)
    sentiment = _classify_sentiment(text, news_type)
    scope = _classify_scope(news_type, text, related_codes, related_sectors)
    confidence = _classify_confidence(news_type, item_type, related_codes, related_sectors)
    if result.status in {"过期", "回退"}:
        confidence = "低"
    source_tier = "A" if item_type == "公告" or news_type == "公司公告" else "B" if any(name in source for name in ("东方财富", "财联社", "同花顺", "快讯", "电报")) else "C"
    horizon = _classify_horizon(news_type)
    market_state = "需验证" if confidence != "高" else "未反映"
    tags = _tags(news_type, sentiment, scope, related_sectors)
    event_id = _event_id(title, url, publish_time)
    event = NewsEvent(
        id=event_id,
        source=source,
        source_tier=source_tier,
        publish_time=publish_time,
        title=title,
        summary=summary or title,
        url=url,
        type=news_type,  # type: ignore[arg-type]
        scope=scope,  # type: ignore[arg-type]
        sentiment=sentiment,  # type: ignore[arg-type]
        horizon=horizon,  # type: ignore[arg-type]
        confidence=confidence,  # type: ignore[arg-type]
        market_state=market_state,  # type: ignore[arg-type]
        related_codes=related_codes,
        related_sectors=related_sectors,
        tags=tags,
        ai_reading=_ai_reading(news_type, sentiment, scope, related_sectors),
        raw_source=raw_source,
    )
    return enrich_event_entities(event)


def _pick_text(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return re.sub(r"\s+", " ", str(value)).strip()
    return ""


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,，/、]", value) if item.strip()]
    return []


def _merge_unique(*groups: list[str]) -> list[str]:
    result: list[str] = []
    for group in groups:
        for item in group:
            if item and item not in result:
                result.append(item)
    return result


def _related_codes(row: dict[str, Any], text: str) -> list[str]:
    return extract_explicit_codes(row, text)


def _related_sectors(text: str) -> list[str]:
    return extract_sector_keywords(text)


def _classify_type(text: str, item_type: str) -> str:
    if _is_earnings_event(text):
        return "业绩财报"
    if item_type == "公告":
        if any(word in text for word in ("减持", "处罚", "诉讼", "问询", "退市", "ST", "风险提示", "立案")):
            return "风险事件"
        return "公司公告"
    if any(word in text for word in ("国务院", "央行", "财政部", "发改委", "证监会", "降准", "降息", "PMI", "CPI", "PPI")):
        return "宏观政策"
    if any(word in text for word in ("政策", "规划", "补贴", "标准", "试点", "产业", "部委")):
        return "产业政策"
    if any(word in text for word in ("美股", "纳指", "英伟达", "特斯拉", "苹果", "美元", "美联储", "港股", "中概")):
        return "海外映射"
    if any(word in text for word in ("减持", "处罚", "诉讼", "调查", "事故", "违约", "暴雷", "风险")):
        return "风险事件"
    if any(word in text for word in ("龙虎榜", "主力", "资金", "机构", "券商", "基金", "ETF")):
        return "资金机构"
    if any(word in text for word in ("涨停", "跌停", "拉升", "跳水", "异动", "成交额", "爆发")):
        return "市场异动"
    if any(word in text for word in ("大会", "发布会", "新品", "突破", "订单", "中标", "催化")):
        return "题材催化"
    if any(word in text for word in ("解禁", "申购", "披露", "会议", "日程", "公布")):
        return "交易日历"
    return "题材催化"


def _classify_sentiment(text: str, news_type: str) -> str:
    if _is_negative_earnings(text):
        return "利空"
    if _is_positive_earnings(text):
        return "利好"
    if news_type == "风险事件" or any(word in text for word in ("利空", "下调", "亏损", "处罚", "减持", "调查", "跌停", "违约")):
        return "利空"
    if any(word in text for word in ("利好", "增长", "中标", "回购", "增持", "突破", "补贴", "上调", "涨停")):
        return "利好"
    if any(word in text for word in ("分歧", "震荡", "冲高回落", "高开低走")):
        return "分歧"
    return "中性"


def _is_earnings_text(text: str) -> bool:
    return any(word in text for word in EARNINGS_WORDS)


def _is_earnings_event(text: str) -> bool:
    headline = _earnings_headline_text(text)
    return _has_negative_earnings_core(text) or _has_positive_earnings_core(text) or any(
        word in headline for word in EARNINGS_EVENT_WORDS
    )


def _earnings_headline_text(text: str) -> str:
    summary_marker = text.find("【")
    if summary_marker > 0:
        return text[:summary_marker].strip()
    first_space = text.find(" ")
    if 0 < first_space <= EARNINGS_HEADLINE_WINDOW:
        return text[:first_space].strip()
    return text[:EARNINGS_HEADLINE_WINDOW]


def _has_negative_earnings_core(text: str) -> bool:
    window = _earnings_headline_text(text)
    if any(word in window for word in EARNINGS_NEGATIVE_WORDS):
        return True
    return any(pattern.search(window) for pattern in EARNINGS_NEGATIVE_PATTERNS)


def _has_positive_earnings_core(text: str) -> bool:
    return any(word in _earnings_headline_text(text) for word in EARNINGS_POSITIVE_WORDS)


def _is_negative_earnings(text: str) -> bool:
    if not _is_earnings_text(text):
        return False
    if _has_negative_earnings_core(text):
        return True
    if _has_positive_earnings_core(text):
        return False
    if any(word in text for word in EARNINGS_NEGATIVE_WORDS):
        return True
    return any(pattern.search(text) for pattern in EARNINGS_NEGATIVE_PATTERNS)


def _is_positive_earnings(text: str) -> bool:
    if not _is_earnings_text(text):
        return False
    if _has_positive_earnings_core(text):
        return not _has_negative_earnings_core(text)
    if _is_negative_earnings(text):
        return False
    return any(word in text for word in EARNINGS_POSITIVE_WORDS)


def _classify_scope(news_type: str, text: str, codes: list[str], sectors: list[str]) -> str:
    if codes or news_type in {"公司公告", "业绩财报"}:
        return "个股"
    if sectors or news_type == "产业政策":
        return "行业"
    if news_type == "海外映射":
        return "海外"
    if any(word in text for word in ("上证", "创业板", "沪深300", "指数")):
        return "指数"
    if news_type == "宏观政策":
        return "全市场"
    return "未知"


def _classify_confidence(news_type: str, item_type: str, codes: list[str], sectors: list[str]) -> str:
    if item_type == "公告" or news_type in {"公司公告", "业绩财报"}:
        return "高"
    if codes or sectors or news_type in {"宏观政策", "产业政策", "海外映射", "资金机构"}:
        return "中"
    return "低"


def _classify_horizon(news_type: str) -> str:
    if news_type in {"宏观政策", "产业政策"}:
        return "中线逻辑"
    if news_type == "海外映射":
        return "短线催化"
    if news_type in {"公司公告", "业绩财报"}:
        return "事件跟踪"
    if news_type == "风险事件":
        return "事件跟踪"
    return "短线催化"


def _tags(news_type: str, sentiment: str, scope: str, sectors: list[str]) -> list[str]:
    values = [news_type, sentiment, scope, *sectors]
    return list(dict.fromkeys([item for item in values if item and item != "未知"]))


def _ai_reading(news_type: str, sentiment: str, scope: str, sectors: list[str]) -> NewsAiReading:
    sector_text = "、".join(sectors) if sectors else scope
    if sentiment == "利空":
        why = f"{news_type}偏利空，优先用于风险排查和仓位纪律复核。"
        risk = "若价格已放量下跌或出现连续负反馈，不把反抽视为确定机会。"
    elif sentiment == "利好":
        why = f"{news_type}偏利好，可能强化{sector_text}的关注度。"
        risk = "若高开低走或前排封单不足，按利好兑现或分歧处理。"
    else:
        why = f"{news_type}需要结合市场反应验证，当前不直接升级为交易结论。"
        risk = "缺少量价确认前，只作为观察线索。"
    watch_points = ["相关板块成交额", "前排个股强度", "指数与市场宽度配合"]
    if scope == "个股":
        watch_points = ["公告原文", "个股成交额与换手", "关键价位承接"]
    elif news_type == "海外映射":
        watch_points = ["A 股映射板块开盘强度", "港美股对应标的延续性", "人民币与外围风险"]
    return NewsAiReading(why_matters=why, watch_points=watch_points, risk=risk)


def _event_id(title: str, url: str, publish_time: str) -> str:
    key = "|".join([title.strip(), url.strip(), publish_time.strip()])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _title_fingerprint(title: str) -> str:
    text = re.sub(r"\s+", "", str(title or "").lower())
    text = re.sub(r"[【】\[\]（）()《》“”\"'，,。.!！?？:：;；、]", "", text)
    text = re.sub(r"^(财联社|同花顺|东方财富|快讯|电报|公告)", "", text)
    return text[:80]


def _event_fingerprint(event: NewsEvent) -> str:
    codes = ",".join(sorted(event.related_codes))
    return "|".join([codes, _title_fingerprint(event.title)])


def _text_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_core = left.rstrip(".…")
    right_core = right.rstrip(".…")
    if len(left_core) >= 14 and right_core.startswith(left_core):
        return 0.97
    if len(right_core) >= 14 and left_core.startswith(right_core):
        return 0.97
    prefix = 0
    for left_char, right_char in zip(left_core, right_core):
        if left_char != right_char:
            break
        prefix += 1
    if prefix >= 18:
        return 0.94
    if left in right or right in left:
        return min(len(left), len(right)) / max(len(left), len(right))
    left_terms = {left[index : index + 2] for index in range(max(0, len(left) - 1))}
    right_terms = {right[index : index + 2] for index in range(max(0, len(right) - 1))}
    if not left_terms or not right_terms:
        return 0.0
    return len(left_terms & right_terms) / len(left_terms | right_terms)


def _find_similar_event_id(event: NewsEvent, existing_events: Any) -> str | None:
    fingerprint = _title_fingerprint(event.title)
    summary_fingerprint = _title_fingerprint(event.summary)
    for existing in existing_events:
        if not isinstance(existing, NewsEvent):
            continue
        code_overlap = bool(event.related_codes and existing.related_codes and set(event.related_codes) & set(existing.related_codes))
        both_uncoded = not event.related_codes and not existing.related_codes
        threshold = 0.82 if code_overlap else 0.92 if both_uncoded else 0.96
        if max(_text_similarity(fingerprint, _title_fingerprint(existing.title)), _text_similarity(summary_fingerprint, _title_fingerprint(existing.summary))) >= threshold:
            return existing.id
    return None


def _merge_source_values(left: str, right: str) -> str:
    values: list[str] = []
    for source in [left, right]:
        for item in str(source or "").split(" + "):
            item = item.strip()
            if item and item not in values:
                values.append(item)
    return " + ".join(values)


def _merge_news_events(left: NewsEvent, right: NewsEvent) -> NewsEvent:
    summary = right.summary if len(right.summary or "") > len(left.summary or "") else left.summary
    return left.model_copy(
        update={
            "source": _merge_source_values(left.source, right.source),
            "summary": summary,
            "url": left.url or right.url,
            "related_codes": _merge_unique(left.related_codes, right.related_codes),
            "related_sectors": _merge_unique(left.related_sectors, right.related_sectors),
            "tags": _merge_unique(left.tags, right.tags),
            "raw_source": _merge_source_values(left.raw_source, right.raw_source),
        }
    )


def _downgrade_event_for_fallback(event: NewsEvent) -> NewsEvent:
    return event.model_copy(update={"market_state": "需验证", "confidence": "低" if event.confidence != "高" else "中"})


def latest_news_age_seconds() -> int | None:
    if not LATEST_NEWS_PATH.exists():
        return None
    return max(0, int(time.time() - LATEST_NEWS_PATH.stat().st_mtime))
