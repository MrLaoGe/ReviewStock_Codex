from __future__ import annotations

from typing import Any

from .config import get_settings
from .contracts import NewsEvent, NewsRadarEvent
from .news_entities import display_tags, enrich_event_entities, get_stock_entity_index
from .news_radar import _merge_deterministic_scores, build_rule_insight, build_topics
from .news_store import NewsStore


def reindex_news_events(*, dry_run: bool = False) -> dict[str, Any]:
    store = NewsStore()
    existing_events = store.list_all_events(include_ignored=True)
    entity_index = get_stock_entity_index()
    thresholds = get_settings().news

    enriched_events: list[NewsEvent] = []
    rebuilt_events: list[NewsRadarEvent] = []
    changed_entities = 0
    for existing in existing_events:
        base_event = NewsEvent.model_validate(existing.model_dump(mode="json"))
        enriched = enrich_event_entities(base_event, entity_index)
        if (
            enriched.related_codes != base_event.related_codes
            or enriched.related_sectors != base_event.related_sectors
            or enriched.tags != base_event.tags
        ):
            changed_entities += 1
        baseline = build_rule_insight(enriched)
        insight = (
            _merge_deterministic_scores(existing.insight, baseline)
            if existing.insight and existing.insight.generated_by == "llm"
            else baseline
        )
        enriched_events.append(enriched)
        rebuilt_events.append(
            NewsRadarEvent(
                **enriched.model_dump(mode="json"),
                insight=insight,
                ignored=existing.ignored,
                starred=existing.starred,
            )
        )

    scores = [event.insight.priority_score for event in rebuilt_events if event.insight]
    projected = {
        "high_priority": sum(score >= thresholds.high_priority_threshold for score in scores),
        "needs_confirmation": sum(
            thresholds.confirm_priority_threshold <= score < thresholds.high_priority_threshold for score in scores
        ),
        "observe_only": sum(score < thresholds.confirm_priority_threshold for score in scores),
        "with_codes": sum(bool(event.related_codes) for event in rebuilt_events),
        "with_sectors": sum(bool(event.related_sectors) for event in rebuilt_events),
        "with_business_tags": sum(bool(display_tags(event.tags)) for event in rebuilt_events),
    }
    result: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "event_count": len(existing_events),
        "entity_index_size": len(entity_index.by_code),
        "entity_changes": changed_entities,
        "projected": projected,
    }
    if dry_run:
        return result

    for start in range(0, len(enriched_events), 500):
        store.upsert_events(enriched_events[start:start + 500], touch_last_seen=False)
        store.upsert_insights(
            [event.insight for event in rebuilt_events[start:start + 500] if event.insight]
        )
    topics = build_topics([event for event in rebuilt_events if not event.ignored])
    store.upsert_topics(topics)
    result.update(
        {
            "stored_event_count": store.event_count(),
            "topic_count": len(topics),
            "ids_preserved": store.event_count() == len(existing_events),
            "starred_preserved": sum(event.starred for event in existing_events),
            "ignored_preserved": sum(event.ignored for event in existing_events),
        }
    )
    return result
