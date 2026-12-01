from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from datetime import datetime
from threading import Lock
from typing import Any

from .config import get_settings
from .contracts import (
    NewsEvent,
    NewsEventDetail,
    NewsInsight,
    NewsRadarEvent,
    NewsRadarResponse,
    NewsRadarSummary,
    NewsTopicCluster,
)
from .news_llm import generate_llm_insight, llm_configured
from .news_store import NewsStore


RISK_WORDS = (
    "减持",
    "处罚",
    "诉讼",
    "调查",
    "亏损",
    "跌停",
    "违约",
    "退市",
    "风险",
    "问询",
    "立案",
    "业绩预减",
    "预减",
    "同比下降",
    "同比减少",
    "同比下滑",
    "净利润下降",
    "净利润减少",
    "净利润下滑",
    "毛利下降",
    "毛利下滑",
)
CATALYST_WORDS = ("政策", "补贴", "中标", "订单", "回购", "增持", "突破", "涨停", "发布", "规划", "业绩预增")
COMPANY_EVENT_WORDS = ("公告", "业绩", "财报", "回购", "增持", "减持", "中标", "订单", "并购", "重组")
HIGH_VALUE_TYPES = {"宏观政策", "产业政策", "公司公告", "业绩财报", "海外映射", "风险事件", "资金机构"}
LOW_VALUE_TITLE_WORDS = ("早报", "午评", "收评", "开盘", "收盘", "截至", "涨跌不一", "小幅", "震荡")
TYPE_PRIORITY_BASE = {
    "风险事件": 30,
    "宏观政策": 25,
    "产业政策": 22,
    "业绩财报": 22,
    "公司公告": 16,
    "资金机构": 16,
    "海外映射": 14,
    "市场异动": 12,
    "题材催化": 10,
    "交易日历": 6,
}
_LAST_SOURCE_STATUS = ""
_NEWS_SYNC_LOCK = Lock()


def sync_news_radar(
    events: list[NewsEvent] | None = None,
    status: str | None = None,
    *,
    force: bool = False,
    use_llm: bool = False,
) -> NewsRadarResponse:
    with _NEWS_SYNC_LOCK:
        return _sync_news_radar(events=events, status=status, force=force, use_llm=use_llm)


def _sync_news_radar(
    events: list[NewsEvent] | None = None,
    status: str | None = None,
    *,
    force: bool = False,
    use_llm: bool = False,
) -> NewsRadarResponse:
    global _LAST_SOURCE_STATUS
    from .news_intelligence import build_news_events

    if events is None:
        events, status = build_news_events(force=force)
    source_status = status or "live"
    _LAST_SOURCE_STATUS = source_status
    store = NewsStore()
    store.upsert_events(events)

    settings = get_settings()
    events_by_id = {event.id: event for event in events}
    existing = {event.id: event for event in store.list_events(limit=500, include_ignored=True)}
    base_insights = {event.id: build_rule_insight(event) for event in events}
    llm_raw_payloads: dict[str, Any] = {}
    llm_ready = use_llm and llm_configured()
    llm_limit = settings.llm.news_limit if llm_ready else 0
    final_insights: dict[str, NewsInsight] = {}
    llm_candidates: list[tuple[NewsEvent, NewsInsight]] = []

    for insight in sorted(base_insights.values(), key=lambda item: item.priority_score, reverse=True):
        event = events_by_id.get(insight.event_id)
        if not event:
            continue
        existing_insight = existing.get(event.id).insight if existing.get(event.id) else None
        if existing_insight and existing_insight.generated_by == "llm":
            final_insights[event.id] = _merge_deterministic_scores(existing_insight, insight)
            continue
        if llm_limit > 0 and _should_send_to_llm(event, insight) and len(llm_candidates) < llm_limit:
            llm_candidates.append((event, insight))
            continue
        if not use_llm:
            insight = insight.model_copy(update={"llm_status": "未请求"})
        elif not llm_ready:
            insight = insight.model_copy(update={"llm_status": "缺配置"})
        final_insights[event.id] = insight

    if llm_candidates:
        llm_results = _generate_llm_insights_concurrently(llm_candidates, settings.llm.news_concurrency)
        for event_id, llm_result in llm_results.items():
            llm_raw_payloads[event_id] = llm_result.raw_payload
            if llm_result.insight:
                final_insights[event_id] = llm_result.insight
                continue
            fallback = base_insights[event_id]
            final_insights[event_id] = fallback.model_copy(update={"llm_status": _fallback_status(llm_result.status)})

    store.upsert_insights(list(final_insights.values()), llm_raw_payloads)
    radar_events = store.list_events(limit=500, include_ignored=True)
    topics = build_topics([event for event in radar_events if not event.ignored])
    store.upsert_topics(topics)
    return get_news_radar(source_status=source_status, force_no_sync=True)


def get_news_radar(
    *,
    limit: int = 120,
    offset: int = 0,
    type_filter: str | None = None,
    sentiment: str | None = None,
    scope: str | None = None,
    confidence: str | None = None,
    priority: str | None = None,
    include_ignored: bool = False,
    query_text: str | None = None,
    sort: str = "smart",
    source_status: str = "",
    source_state: str = "",
    source_message: str = "",
    force_no_sync: bool = False,
) -> NewsRadarResponse:
    store = NewsStore()
    if not force_no_sync and store.event_count() == 0:
        sync_news_radar()
    safe_limit = max(1, min(limit, 300))
    safe_offset = max(0, int(offset or 0))
    settings = get_settings().news
    normalized_sort = sort if sort in {"smart", "latest"} else "smart"
    query_args = {
        "type_filter": type_filter,
        "sentiment": sentiment,
        "scope": scope,
        "confidence": confidence,
        "priority": priority,
        "include_ignored": include_ignored,
        "query_text": query_text,
        "sort": normalized_sort,
        "high_threshold": settings.high_priority_threshold,
        "confirm_threshold": settings.confirm_priority_threshold,
    }
    filtered, matched_count = store.query_events(limit=safe_limit, offset=safe_offset, **query_args)
    topic_events, _topic_count = store.query_events(limit=500, offset=0, **query_args)
    topics = _topics_for_events(
        build_topics([event for event in topic_events if not event.ignored]),
        {event.id for event in filtered},
    )
    counts = store.summary_counts(high_threshold=settings.high_priority_threshold)
    summary = _summary(
        filtered,
        topics,
        store.latest_sync_time(),
        counts=counts,
        filtered_events=matched_count,
        offset=safe_offset,
        page_size=safe_limit,
    )
    resolved_state, resolved_message, resolved_status = _source_presentation(
        source_status=source_status or _LAST_SOURCE_STATUS,
        source_state=source_state,
        source_message=source_message,
        total_events=counts["total_events"],
    )
    llm_events, _llm_count = store.query_events(limit=500, offset=0, include_ignored=True, sort="latest")
    return NewsRadarResponse(
        summary=summary,
        topics=topics,
        events=filtered,
        llm_status=_aggregate_llm_status(llm_events),
        source_status=resolved_status,
        source_state=resolved_state,  # type: ignore[arg-type]
        source_message=resolved_message,
        sync_interval_seconds=get_settings().news.sync_interval_seconds,
    )


def get_news_event_detail(event_id: str) -> NewsEventDetail | None:
    store = NewsStore()
    event = store.get_event(event_id)
    if not event:
        return None
    related_events = store.list_related_events(event, limit=120, include_ignored=True)
    topic = next((item for item in build_topics([item for item in related_events if not item.ignored]) if event_id in item.event_ids), None)
    return NewsEventDetail(event=event, topic=topic, related_events=related_events)


def mark_news_event(event_id: str, *, ignored: bool | None = None, starred: bool | None = None) -> NewsRadarEvent | None:
    return NewsStore().mark_event(event_id, ignored=ignored, starred=starred)


def enrich_news_event(event_id: str) -> NewsRadarEvent | None:
    store = NewsStore()
    event = store.get_event(event_id)
    if not event:
        return None
    existing = event.insight
    baseline = build_rule_insight(event)
    if existing and existing.generated_by == "llm" and existing.llm_status == "可用":
        return event
    if not llm_configured():
        store.upsert_insights([baseline.model_copy(update={"llm_status": "缺配置"})])
        return store.get_event(event_id)
    result = generate_llm_insight(event, baseline)
    if result.insight:
        store.upsert_insights([result.insight], {event_id: result.raw_payload})
    else:
        store.upsert_insights([baseline.model_copy(update={"llm_status": _fallback_status(result.status)})], {event_id: result.raw_payload})
    return store.get_event(event_id)


def build_rule_insight(event: NewsEvent) -> NewsInsight:
    text = f"{event.title} {event.summary}"
    risk_score = _risk_score(event, text)
    catalyst_score = _catalyst_score(event, text)
    priority_score = _priority_score(event, risk_score, catalyst_score)
    actionability = _actionability(priority_score)
    targets = _unique([*event.related_sectors, *event.related_codes, event.scope if event.scope != "未知" else ""])
    impact_path = _impact_path(event, text)
    investor_note = _investor_note(event, actionability)
    return NewsInsight(
        event_id=event.id,
        generated_by="rule",
        llm_status="规则兜底",
        impact_path=impact_path,
        affected_targets=targets,
        evidence=[*_evidence(event), *_priority_evidence(event, priority_score)],
        watch_conditions=_watch_conditions(event),
        invalid_conditions=_invalid_conditions(event),
        actionability=actionability,
        investor_note=investor_note,
        risk_score=risk_score,
        catalyst_score=catalyst_score,
        priority_score=priority_score,
    )


def build_topics(events: list[NewsRadarEvent]) -> list[NewsTopicCluster]:
    groups: dict[str, list[NewsRadarEvent]] = defaultdict(list)
    for event in events:
        groups[_topic_key(event)].append(event)

    topics: list[NewsTopicCluster] = []
    for key, group in groups.items():
        group = sorted(group, key=lambda item: (item.insight.priority_score if item.insight else 0), reverse=True)
        top = group[0]
        insight = top.insight or build_rule_insight(top)
        topic_id = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
        related_codes = _unique([code for item in group for code in item.related_codes])[:10]
        related_sectors = _unique([sector for item in group for sector in item.related_sectors])[:10]
        evidence = [f"{item.source}: {item.title[:60]}" for item in group[:4]]
        topics.append(
            NewsTopicCluster(
                topic_id=topic_id,
                title=_topic_title(key, top, len(group)),
                topic_type=_topic_type(top),
                sentiment=top.sentiment,
                priority_score=max(item.insight.priority_score if item.insight else 0 for item in group),
                actionability=insight.actionability,
                event_ids=[item.id for item in group[:12]],
                related_codes=related_codes,
                related_sectors=related_sectors,
                investor_note=_topic_note(top, group),
                watch_conditions=insight.watch_conditions[:4],
                evidence=evidence,
            )
        )
    return sorted(topics, key=lambda item: (item.priority_score, len(item.event_ids)), reverse=True)[:20]


def _generate_llm_insights_concurrently(
    candidates: list[tuple[NewsEvent, NewsInsight]],
    concurrency: int,
) -> dict[str, Any]:
    max_workers = max(1, min(int(concurrency or 1), len(candidates), 20))
    results: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="news-llm") as executor:
        future_map = {
            executor.submit(generate_llm_insight, event, insight): event.id
            for event, insight in candidates
        }
        for future in as_completed(future_map):
            event_id = future_map[future]
            try:
                results[event_id] = future.result()
            except Exception as exc:
                from .news_llm import LlmInsightResult

                results[event_id] = LlmInsightResult(None, "失败", {"reason": repr(exc)[:300]})
    return results


def _should_send_to_llm(event: NewsEvent, insight: NewsInsight) -> bool:
    settings = get_settings()
    if insight.priority_score < settings.llm.news_min_priority:
        return False
    days = _freshness_days(event.publish_time)
    if days is not None and days > 7 and insight.priority_score < 80:
        return False
    if event.type in HIGH_VALUE_TYPES:
        return True
    if event.related_codes or event.related_sectors:
        return True
    if event.confidence == "高":
        return True
    if event.confidence == "低" and event.scope == "未知":
        return False
    text = f"{event.title} {event.summary}"
    if any(word in text for word in (*RISK_WORDS, *CATALYST_WORDS, *COMPANY_EVENT_WORDS)):
        return True
    if any(word in event.title for word in LOW_VALUE_TITLE_WORDS):
        return False
    return insight.priority_score >= 75


def _risk_score(event: NewsEvent, text: str) -> int:
    score = 10
    if event.type == "风险事件" or event.sentiment == "利空":
        score += 42
    if any(word in text for word in RISK_WORDS):
        score += 25
    if event.confidence == "高":
        score += 10
    if event.source_tier == "A":
        score += 8
    if _freshness_points(event.publish_time) >= 16:
        score += 5
    return min(score, 100)


def _catalyst_score(event: NewsEvent, text: str) -> int:
    score = 8
    if event.sentiment == "利好":
        score += 28
    if event.type in {"宏观政策", "产业政策", "题材催化", "市场异动", "业绩财报"}:
        score += 20
    if any(word in text for word in CATALYST_WORDS):
        score += 22
    if event.related_codes or event.related_sectors:
        score += 10
    score += min(12, _freshness_points(event.publish_time))
    return min(score, 100)


def _priority_score(event: NewsEvent, risk_score: int, catalyst_score: int) -> int:
    text = f"{event.title} {event.summary}"
    score = TYPE_PRIORITY_BASE.get(event.type, 8)
    score += {"A": 14, "B": 8, "C": 0}.get(event.source_tier, 0)
    score += _freshness_points(event.publish_time)
    score += 10 if event.related_codes else 0
    score += 5 if event.related_sectors else 0
    score += 10 if any(word in text for word in (*RISK_WORDS, *CATALYST_WORDS)) else 0
    score += 4 if event.sentiment in {"利好", "利空", "分歧"} else 0
    score += 4 if event.url else 0
    score += 4 if " + " in event.source else 0
    score += {"高": 8, "中": 4, "低": 0}.get(event.confidence, 0)
    if any(word in event.title for word in LOW_VALUE_TITLE_WORDS):
        score -= 12
    if event.market_state == "需验证" and event.confidence == "低":
        score -= 6
    if any(word in f"{event.source} {event.raw_source}" for word in ("缓存", "回退", "过期")):
        score -= 10
    if not event.publish_time:
        score -= 8
    return max(0, min(score, 100))


def _actionability(priority_score: int) -> str:
    news = get_settings().news
    if priority_score >= news.high_priority_threshold:
        return "高优先级跟踪"
    if priority_score >= news.confirm_priority_threshold:
        return "需要确认"
    return "仅观察"


def _priority_evidence(event: NewsEvent, priority_score: int) -> list[str]:
    reasons = [f"规则优先级：{priority_score}"]
    if event.source_tier == "A":
        reasons.append("排序依据：A级来源")
    if event.related_codes:
        reasons.append("排序依据：已映射个股")
    if event.related_sectors:
        reasons.append("排序依据：已识别板块")
    freshness = _freshness_points(event.publish_time)
    if freshness >= 16:
        reasons.append("排序依据：近期事件")
    return reasons


def _impact_path(event: NewsEvent, text: str) -> str:
    if event.type == "风险事件":
        return "风险暴露路径：监管、经营或交易层面的负反馈可能压制风险偏好，先确认风险是否扩散。"
    if event.type == "业绩财报":
        return "业绩验证路径：关注收入、利润率和预期差是否支持估值修复，避免只看标题利好。"
    if event.type == "公司公告":
        return "公司事件路径：以公告事实为基础，判断对订单、资本运作、股东结构或经营预期的影响。"
    if event.type in {"宏观政策", "产业政策"}:
        return "政策传导路径：政策预期先影响板块情绪，再由资金和成交额验证主线强度。"
    if event.type == "海外映射":
        return "海外映射路径：外围资产变化可能影响A股对应板块开盘强度，但需要本土资金确认。"
    if any(word in text for word in COMPANY_EVENT_WORDS):
        return "事件催化路径：先看消息可信度，再看价格是否已经充分反映，以及前排强度能否延续。"
    return "情绪催化路径：当前更像市场线索，需要成交额、板块扩散和前排强度共同确认。"


def _investor_note(event: NewsEvent, actionability: str) -> str:
    target = "、".join(_unique([*event.related_sectors, *event.related_codes])[:4]) or event.scope
    if event.sentiment == "利空":
        return f"{target}出现偏负面事件，优先做风险排查；{actionability}，不把未澄清反抽当作反转。"
    if event.sentiment == "利好":
        return f"{target}出现正向催化，先看资金和板块扩散确认；{actionability}，避免利好兑现后的追高。"
    return f"{target}出现新线索，当前结论偏中性；{actionability}，重点看后续价格和成交额验证。"


def _evidence(event: NewsEvent) -> list[str]:
    values = [
        f"来源：{event.source or '未知'}（等级{event.source_tier}）",
        f"发布时间：{event.publish_time or '未知'}",
        f"分类：{event.type}/{event.sentiment}/{event.confidence}",
    ]
    if event.related_codes:
        values.append(f"关联股票：{'、'.join(event.related_codes[:6])}")
    if event.related_sectors:
        values.append(f"关联板块：{'、'.join(event.related_sectors[:6])}")
    return values


def _watch_conditions(event: NewsEvent) -> list[str]:
    if event.scope == "个股":
        return ["公告或原文细节是否支持标题", "个股成交额与换手是否放大", "关键支撑/压力位是否被确认"]
    if event.type in {"宏观政策", "产业政策"}:
        return ["相关板块成交额是否放大", "前排个股是否连续强化", "指数和市场宽度是否配合"]
    if event.type == "风险事件":
        return ["风险是否有进一步公告或媒体确认", "相关标的是否放量下跌", "同板块是否出现扩散反馈"]
    return ["主题热度是否持续", "前排标的是否有承接", "资金流与市场宽度是否配合"]


def _invalid_conditions(event: NewsEvent) -> list[str]:
    if event.sentiment == "利好":
        return ["高开低走且成交额异常放大", "前排标的不能维持强度", "后续公告或权威来源否认"]
    if event.sentiment == "利空":
        return ["权威公告澄清风险不成立", "价格快速修复且风险未扩散", "同类标的没有负反馈"]
    return ["缺少来源验证", "价格和成交额没有响应", "同主题新闻热度快速衰减"]


def _topic_key(event: NewsRadarEvent) -> str:
    if event.related_codes:
        return f"stock:{event.related_codes[0]}"
    if event.type == "风险事件":
        return f"risk:{event.sentiment}:{(event.related_sectors or [event.type])[0]}"
    if event.related_sectors:
        return f"sector:{event.related_sectors[0]}"
    return f"type:{event.type}:{event.sentiment}"


def _topic_title(key: str, top: NewsRadarEvent, count: int) -> str:
    _, value = key.split(":", 1)
    if key.startswith("stock:"):
        return f"{value} 事件追踪（{count}条）"
    if key.startswith("sector:"):
        return f"{value} 主题情报（{count}条）"
    if key.startswith("risk:"):
        return f"{value.split(':')[-1]} 风险事件（{count}条）"
    return f"{top.type} / {top.sentiment}（{count}条）"


def _topic_type(top: NewsRadarEvent) -> str:
    if top.related_codes:
        return "个股"
    if top.type == "风险事件":
        return "风险"
    if top.related_sectors:
        return "板块"
    return top.type


def _topic_note(top: NewsRadarEvent, group: list[NewsRadarEvent]) -> str:
    insight = top.insight or build_rule_insight(top)
    if len(group) > 1:
        return f"{insight.investor_note} 同主题已有 {len(group)} 条事件，需要看是否形成连续催化或连续风险。"
    return insight.investor_note


def _matches_filters(
    event: NewsRadarEvent,
    *,
    type_filter: str | None,
    sentiment: str | None,
    scope: str | None,
    confidence: str | None,
    priority: str | None,
) -> bool:
    if type_filter and not _matches_type_filter(event, type_filter):
        return False
    if sentiment and event.sentiment != sentiment:
        return False
    if scope and event.scope != scope:
        return False
    if confidence and event.confidence != confidence:
        return False
    if priority:
        actionability = event.insight.actionability if event.insight else "仅观察"
        if priority == "高优先级" and actionability != "高优先级跟踪":
            return False
        if priority == "需要确认" and actionability != "需要确认":
            return False
        if priority == "仅观察" and actionability != "仅观察":
            return False
        if priority == "已标星" and not event.starred:
            return False
    return True


_ANNOUNCEMENT_LIKE_WORDS = (
    "公告",
    "问询函",
    "监管函",
    "关注函",
    "提示性公告",
    "风险提示",
    "减持",
    "停牌",
    "退市",
    "回复",
    "说明",
)


def _matches_type_filter(event: NewsRadarEvent, type_filter: str) -> bool:
    if event.type == type_filter:
        return True
    if type_filter == "公司公告":
        return _is_announcement_like(event)
    return False


def _is_announcement_like(event: NewsRadarEvent) -> bool:
    if event.type in {"公司公告", "业绩财报"}:
        return True
    text = " ".join(
        str(part or "")
        for part in (
            event.source,
            event.raw_source,
            event.title,
            event.summary,
        )
    )
    text_lower = text.lower()
    if "notices" in text_lower or "announcement" in text_lower:
        return True
    if event.source_tier == "A" and any(word in text for word in _ANNOUNCEMENT_LIKE_WORDS):
        return True
    return False


def _topics_for_events(topics: list[NewsTopicCluster], event_ids: set[str]) -> list[NewsTopicCluster]:
    if not event_ids:
        return []
    return [topic for topic in topics if set(topic.event_ids) & event_ids][:12]


def _summary(
    visible_events: list[NewsRadarEvent],
    topics: list[NewsTopicCluster],
    latest_sync_time: str,
    counts: dict[str, int],
    filtered_events: int | None = None,
    offset: int = 0,
    page_size: int = 0,
) -> NewsRadarSummary:
    return NewsRadarSummary(
        total_events=counts.get("total_events", 0),
        visible_events=len(visible_events),
        filtered_events=filtered_events if filtered_events is not None else len(visible_events),
        offset=offset,
        page_size=page_size,
        high_priority_events=counts.get("high_priority_events", 0),
        risk_events=counts.get("risk_events", 0),
        announcement_events=counts.get("announcement_events", 0),
        starred_events=counts.get("starred_events", 0),
        ignored_events=counts.get("ignored_events", 0),
        topic_count=len(topics),
        latest_sync_time=latest_sync_time,
    )


def _merge_deterministic_scores(existing: NewsInsight, baseline: NewsInsight) -> NewsInsight:
    return existing.model_copy(
        update={
            "actionability": baseline.actionability,
            "risk_score": baseline.risk_score,
            "catalyst_score": baseline.catalyst_score,
            "priority_score": baseline.priority_score,
            "evidence": _unique([*existing.evidence, *baseline.evidence]),
        }
    )


def _source_presentation(
    *,
    source_status: str,
    source_state: str,
    source_message: str,
    total_events: int,
) -> tuple[str, str, str]:
    normalized = str(source_status or "").strip().lower()
    state = source_state if source_state in {"live", "fallback", "empty", "error"} else ""
    if not state:
        if normalized in {"fallback", "过期", "回退"}:
            state = "fallback"
        elif normalized in {"empty", "不可用", "error", "failed"}:
            state = "empty" if total_events == 0 else "error"
        else:
            state = "live" if total_events > 0 else "empty"
    default_messages = {
        "live": "财联社电报与东方财富公告数据可用。",
        "fallback": "实时来源暂不可用，当前展示本地缓存，内容需要复核时效。",
        "empty": "尚无可展示的新闻事件，系统会按配置继续自动同步。",
        "error": "新闻来源同步异常，已保留历史事件并等待下一次自动同步。",
    }
    status_labels = {
        "live": "财联社电报 + 东方财富公告",
        "fallback": "缓存回退",
        "empty": "等待首次同步",
        "error": "来源异常",
    }
    return state, source_message or default_messages[state], status_labels[state]


def _aggregate_llm_status(events: list[NewsRadarEvent]) -> str:
    statuses = [event.insight.llm_status for event in events if event.insight]
    if any(status == "可用" for status in statuses):
        return "LLM可用"
    if any(status == "失败" for status in statuses):
        return "LLM失败，规则兜底"
    if any(status == "超时" for status in statuses):
        return "LLM超时，规则兜底"
    if any(status == "缺配置" for status in statuses):
        return "LLM缺配置，规则兜底"
    return "AI解读未请求"


def _fallback_status(status: str) -> str:
    if status in {"失败", "超时", "缺配置"}:
        return status
    return "规则兜底"


def _freshness_days(value: str) -> int | None:
    if not value:
        return None
    cleaned = value.replace("T", " ").split("+", 1)[0].split("Z", 1)[0].strip()
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return max(0, (datetime.now() - datetime.strptime(cleaned[:19], fmt)).days)
        except ValueError:
            continue
    return None


def _freshness_points(value: str) -> int:
    parsed = _parse_publish_time(value)
    if parsed is None:
        return 0
    hours = max(0.0, (datetime.now() - parsed).total_seconds() / 3600)
    if hours <= 1:
        return 20
    if hours <= 6:
        return 16
    if hours <= 24:
        return 12
    if hours <= 72:
        return 6
    if hours <= 168:
        return 2
    return 0


def _parse_publish_time(value: str) -> datetime | None:
    if not value:
        return None
    cleaned = value.replace("T", " ").split("+", 1)[0].split("Z", 1)[0].strip()
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned[:19], fmt)
        except ValueError:
            continue
    return None


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result
