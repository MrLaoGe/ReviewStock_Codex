from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import and_, case, func, or_

from .contracts import NewsAiReading, NewsEvent, NewsInsight, NewsRadarEvent, NewsTopicCluster
from .database import NewsIntelEventModel, NewsIntelEventTargetModel, NewsIntelInsightModel, NewsIntelTopicModel, get_session


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def dedupe_key_for_event(event: NewsEvent) -> str:
    parts = [event.url.strip(), event.title.strip(), event.publish_time.strip()]
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]


_TARGET_INDEX_META = ("__meta__", "event_targets_v1", "__all__")
CURRENT_NEWS_SOURCE_KEYWORDS = ("财联社电报", "东方财富公告")


def _current_news_source_clause():
    return or_(
        *[
            NewsIntelEventModel.source.like(f"%{keyword}%")
            for keyword in CURRENT_NEWS_SOURCE_KEYWORDS
        ],
        *[
            NewsIntelEventModel.raw_source.like(f"%{keyword}%")
            for keyword in CURRENT_NEWS_SOURCE_KEYWORDS
        ],
    )


def _company_name_from_title(title: str) -> str:
    text = str(title or "").strip()
    for separator in (":", "："):
        if separator in text:
            name = text.split(separator, 1)[0].strip()
            if 1 < len(name) <= 18:
                return name
    return ""


def _stock_code_keys(value: str) -> list[str]:
    raw = str(value or "").strip().upper()
    if not raw:
        return []
    keys = [raw]
    compact = raw.split(".", 1)[0].split("-", 1)[0].strip()
    if compact and compact != raw:
        keys.append(compact)
    return list(dict.fromkeys(keys))


def _event_targets(*, title: str, related_codes: list[str]) -> list[tuple[str, str]]:
    targets: list[tuple[str, str]] = []
    for code in related_codes:
        targets.extend(("stock_code", key) for key in _stock_code_keys(code))
    company_name = _company_name_from_title(title)
    if company_name:
        targets.append(("company_name", company_name))
    return list(dict.fromkeys(targets))


class NewsStore:
    def upsert_events(self, events: list[NewsEvent], *, touch_last_seen: bool = True) -> int:
        now = datetime.now()
        saved = 0
        with get_session() as session:
            for event in events:
                dedupe_key = dedupe_key_for_event(event)
                row = (
                    session.query(NewsIntelEventModel)
                    .filter(NewsIntelEventModel.event_id == event.id)
                    .one_or_none()
                )
                if row is None:
                    row = (
                        session.query(NewsIntelEventModel)
                        .filter(NewsIntelEventModel.dedupe_key == dedupe_key)
                        .one_or_none()
                    )
                if row is None:
                    row = NewsIntelEventModel(
                        event_id=event.id,
                        dedupe_key=dedupe_key,
                        title=event.title,
                        type=event.type,
                        created_at=now,
                        updated_at=now,
                        last_seen_at=now,
                    )
                    session.add(row)
                    saved += 1
                previous_event_id = row.event_id
                row.event_id = event.id
                row.dedupe_key = dedupe_key
                row.source = event.source
                row.source_tier = event.source_tier
                row.publish_time = event.publish_time
                row.title = event.title
                row.summary = event.summary
                row.url = event.url
                row.type = event.type
                row.scope = event.scope
                row.sentiment = event.sentiment
                row.horizon = event.horizon
                row.confidence = event.confidence
                row.market_state = event.market_state
                row.related_codes_json = _json_dumps(event.related_codes)
                row.related_sectors_json = _json_dumps(event.related_sectors)
                row.tags_json = _json_dumps(event.tags)
                row.ai_reading_json = _json_dumps(event.ai_reading.model_dump(mode="json"))
                row.raw_source = event.raw_source
                row.updated_at = now
                if touch_last_seen or row.last_seen_at is None:
                    row.last_seen_at = now
                self._replace_event_targets(session, event, previous_event_id, now)
            session.commit()
        return saved

    def upsert_insights(self, insights: list[NewsInsight], raw_payloads: dict[str, Any] | None = None) -> int:
        now = datetime.now()
        payloads = raw_payloads or {}
        saved = 0
        with get_session() as session:
            for insight in insights:
                row = (
                    session.query(NewsIntelInsightModel)
                    .filter(NewsIntelInsightModel.event_id == insight.event_id)
                    .one_or_none()
                )
                if row is None:
                    row = NewsIntelInsightModel(event_id=insight.event_id, created_at=now, updated_at=now)
                    session.add(row)
                    saved += 1
                row.generated_by = insight.generated_by
                row.llm_status = insight.llm_status
                row.llm_model = insight.llm_model
                row.impact_path = insight.impact_path
                row.affected_targets_json = _json_dumps(insight.affected_targets)
                row.evidence_json = _json_dumps(insight.evidence)
                row.watch_conditions_json = _json_dumps(insight.watch_conditions)
                row.invalid_conditions_json = _json_dumps(insight.invalid_conditions)
                row.actionability = insight.actionability
                row.investor_note = insight.investor_note
                row.risk_score = int(insight.risk_score)
                row.catalyst_score = int(insight.catalyst_score)
                row.priority_score = int(insight.priority_score)
                row.raw_payload_json = _json_dumps(payloads.get(insight.event_id, {}))
                row.updated_at = now
            session.commit()
        return saved

    def upsert_topics(self, topics: list[NewsTopicCluster]) -> int:
        now = datetime.now()
        saved = 0
        with get_session() as session:
            for topic in topics:
                row = (
                    session.query(NewsIntelTopicModel)
                    .filter(NewsIntelTopicModel.topic_id == topic.topic_id)
                    .one_or_none()
                )
                if row is None:
                    row = NewsIntelTopicModel(topic_id=topic.topic_id, title=topic.title, created_at=now, updated_at=now)
                    session.add(row)
                    saved += 1
                row.title = topic.title
                row.topic_type = topic.topic_type
                row.sentiment = topic.sentiment
                row.priority_score = int(topic.priority_score)
                row.actionability = topic.actionability
                row.event_ids_json = _json_dumps(topic.event_ids)
                row.related_codes_json = _json_dumps(topic.related_codes)
                row.related_sectors_json = _json_dumps(topic.related_sectors)
                row.investor_note = topic.investor_note
                row.watch_conditions_json = _json_dumps(topic.watch_conditions)
                row.evidence_json = _json_dumps(topic.evidence)
                row.updated_at = now
            session.commit()
        return saved

    def list_events(self, limit: int = 300, include_ignored: bool = False) -> list[NewsRadarEvent]:
        events, _count = self.query_events(limit=limit, include_ignored=include_ignored, sort="latest")
        return events

    def list_all_events(self, include_ignored: bool = True) -> list[NewsRadarEvent]:
        with get_session() as session:
            query = session.query(NewsIntelEventModel).filter(_current_news_source_clause())
            if not include_ignored:
                query = query.filter(NewsIntelEventModel.ignored.is_(False))
            rows = query.order_by(NewsIntelEventModel.publish_time.desc()).all()
            return self._events_with_insights(session, rows)

    def query_events(
        self,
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
        high_threshold: int = 80,
        confirm_threshold: int = 60,
    ) -> tuple[list[NewsRadarEvent], int]:
        with get_session() as session:
            query = self._filtered_query(
                session,
                type_filter=type_filter,
                sentiment=sentiment,
                scope=scope,
                confidence=confidence,
                priority=priority,
                include_ignored=include_ignored,
                query_text=query_text,
                high_threshold=high_threshold,
                confirm_threshold=confirm_threshold,
            )
            total = int(query.with_entities(func.count(NewsIntelEventModel.id)).scalar() or 0)
            priority_score = func.coalesce(NewsIntelInsightModel.priority_score, 0)
            if sort == "latest":
                ordering = (
                    NewsIntelEventModel.publish_time.desc(),
                    NewsIntelEventModel.last_seen_at.desc(),
                    NewsIntelEventModel.id.desc(),
                )
            else:
                priority_tier = case(
                    (priority_score >= high_threshold, 2),
                    (priority_score >= confirm_threshold, 1),
                    else_=0,
                )
                ordering = (
                    NewsIntelEventModel.starred.desc(),
                    priority_tier.desc(),
                    priority_score.desc(),
                    NewsIntelEventModel.publish_time.desc(),
                    NewsIntelEventModel.id.desc(),
                )
            rows = (
                query.order_by(*ordering)
                .offset(max(0, int(offset or 0)))
                .limit(max(1, min(int(limit or 120), 500)))
                .all()
            )
            return [self._to_radar_event(event_row, insight_row) for event_row, insight_row in rows], total

    def summary_counts(self, *, high_threshold: int = 80) -> dict[str, int]:
        with get_session() as session:
            base = (
                session.query(NewsIntelEventModel, NewsIntelInsightModel)
                .outerjoin(NewsIntelInsightModel, NewsIntelInsightModel.event_id == NewsIntelEventModel.event_id)
                .filter(_current_news_source_clause())
            )
            total = int(base.with_entities(func.count(NewsIntelEventModel.id)).scalar() or 0)
            visible = base.filter(NewsIntelEventModel.ignored.is_(False))
            return {
                "total_events": total,
                "high_priority_events": int(
                    visible.filter(NewsIntelInsightModel.priority_score >= high_threshold)
                    .with_entities(func.count(NewsIntelEventModel.id))
                    .scalar()
                    or 0
                ),
                "risk_events": int(
                    visible.filter(NewsIntelEventModel.type == "风险事件")
                    .with_entities(func.count(NewsIntelEventModel.id))
                    .scalar()
                    or 0
                ),
                "announcement_events": int(
                    visible.filter(NewsIntelEventModel.type.in_(["公司公告", "业绩财报"]))
                    .with_entities(func.count(NewsIntelEventModel.id))
                    .scalar()
                    or 0
                ),
                "starred_events": int(
                    base.filter(NewsIntelEventModel.starred.is_(True))
                    .with_entities(func.count(NewsIntelEventModel.id))
                    .scalar()
                    or 0
                ),
                "ignored_events": int(
                    base.filter(NewsIntelEventModel.ignored.is_(True))
                    .with_entities(func.count(NewsIntelEventModel.id))
                    .scalar()
                    or 0
                ),
            }

    def _filtered_query(
        self,
        session: Any,
        *,
        type_filter: str | None,
        sentiment: str | None,
        scope: str | None,
        confidence: str | None,
        priority: str | None,
        include_ignored: bool,
        query_text: str | None,
        high_threshold: int,
        confirm_threshold: int,
    ) -> Any:
        query = (
            session.query(NewsIntelEventModel, NewsIntelInsightModel)
            .outerjoin(NewsIntelInsightModel, NewsIntelInsightModel.event_id == NewsIntelEventModel.event_id)
            .filter(_current_news_source_clause())
        )
        if not include_ignored:
            query = query.filter(NewsIntelEventModel.ignored.is_(False))
        if type_filter:
            if type_filter == "公司公告":
                query = query.filter(NewsIntelEventModel.type.in_(["公司公告", "业绩财报"]))
            else:
                query = query.filter(NewsIntelEventModel.type == type_filter)
        if sentiment:
            query = query.filter(NewsIntelEventModel.sentiment == sentiment)
        if scope:
            query = query.filter(NewsIntelEventModel.scope == scope)
        if confidence:
            query = query.filter(NewsIntelEventModel.confidence == confidence)
        if priority == "高优先级":
            query = query.filter(NewsIntelInsightModel.priority_score >= high_threshold)
        elif priority == "需要确认":
            query = query.filter(
                NewsIntelInsightModel.priority_score >= confirm_threshold,
                NewsIntelInsightModel.priority_score < high_threshold,
            )
        elif priority == "仅观察":
            query = query.filter(
                or_(NewsIntelInsightModel.priority_score < confirm_threshold, NewsIntelInsightModel.priority_score.is_(None))
            )
        elif priority == "已标星":
            query = query.filter(NewsIntelEventModel.starred.is_(True))
        if query_text and query_text.strip():
            pattern = f"%{query_text.strip()}%"
            query = query.filter(
                or_(
                    NewsIntelEventModel.title.like(pattern),
                    NewsIntelEventModel.summary.like(pattern),
                    NewsIntelEventModel.source.like(pattern),
                    NewsIntelEventModel.related_codes_json.like(pattern),
                    NewsIntelEventModel.related_sectors_json.like(pattern),
                    NewsIntelEventModel.tags_json.like(pattern),
                )
            )
        return query

    def _events_with_insights(self, session: Any, rows: list[NewsIntelEventModel]) -> list[NewsRadarEvent]:
        event_ids = [row.event_id for row in rows]
        insights = {
            row.event_id: row
            for row in session.query(NewsIntelInsightModel)
            .filter(NewsIntelInsightModel.event_id.in_(event_ids))
            .all()
        } if event_ids else {}
        return [self._to_radar_event(row, insights.get(row.event_id)) for row in rows]

    def list_topics(self, limit: int = 20) -> list[NewsTopicCluster]:
        with get_session() as session:
            rows = (
                session.query(NewsIntelTopicModel)
                .order_by(NewsIntelTopicModel.priority_score.desc(), NewsIntelTopicModel.updated_at.desc())
                .limit(limit)
                .all()
            )
            return [self._to_topic(row) for row in rows]

    def mark_event(self, event_id: str, *, ignored: bool | None = None, starred: bool | None = None) -> NewsRadarEvent | None:
        with get_session() as session:
            row = (
                session.query(NewsIntelEventModel)
                .filter(_current_news_source_clause())
                .filter(NewsIntelEventModel.event_id == event_id)
                .one_or_none()
            )
            if row is None:
                return None
            if ignored is not None:
                row.ignored = ignored
            if starred is not None:
                row.starred = starred
            row.updated_at = datetime.now()
            session.commit()
            insight = (
                session.query(NewsIntelInsightModel)
                .filter(NewsIntelInsightModel.event_id == event_id)
                .one_or_none()
            )
            return self._to_radar_event(row, insight)

    def get_event(self, event_id: str) -> NewsRadarEvent | None:
        with get_session() as session:
            row = (
                session.query(NewsIntelEventModel)
                .filter(_current_news_source_clause())
                .filter(NewsIntelEventModel.event_id == event_id)
                .one_or_none()
            )
            if row is None:
                return None
            insight = (
                session.query(NewsIntelInsightModel)
                .filter(NewsIntelInsightModel.event_id == event_id)
                .one_or_none()
            )
            return self._to_radar_event(row, insight)

    def list_related_events(self, event: NewsRadarEvent, limit: int = 120, include_ignored: bool = True) -> list[NewsRadarEvent]:
        targets = _event_targets(title=event.title, related_codes=event.related_codes)
        if not targets:
            return [event]
        safe_limit = max(1, min(int(limit or 120), 300))
        with get_session() as session:
            self._ensure_event_target_index(session)
            filters = [
                and_(
                    NewsIntelEventTargetModel.target_type == target_type,
                    NewsIntelEventTargetModel.target_key == target_key,
                )
                for target_type, target_key in targets
            ]
            target_rows = (
                session.query(NewsIntelEventTargetModel.event_id)
                .filter(or_(*filters))
                .order_by(NewsIntelEventTargetModel.publish_time.desc(), NewsIntelEventTargetModel.id.desc())
                .limit(safe_limit * 4)
                .all()
            )
            event_ids = list(dict.fromkeys([row.event_id for row in target_rows] + [event.id]))[: safe_limit * 4]
            query = session.query(NewsIntelEventModel).filter(_current_news_source_clause()).filter(NewsIntelEventModel.event_id.in_(event_ids))
            if not include_ignored:
                query = query.filter(NewsIntelEventModel.ignored.is_(False))
            rows = (
                query.order_by(NewsIntelEventModel.publish_time.desc(), NewsIntelEventModel.last_seen_at.desc())
                .limit(safe_limit)
                .all()
            )
            row_ids = [row.event_id for row in rows]
            insights = {
                row.event_id: row
                for row in session.query(NewsIntelInsightModel)
                .filter(NewsIntelInsightModel.event_id.in_(row_ids))
                .all()
            } if row_ids else {}
            events = [self._to_radar_event(row, insights.get(row.event_id)) for row in rows]
            if not any(item.id == event.id for item in events):
                events.append(event)
            return sorted(events, key=lambda item: (item.publish_time or "", item.title))[-safe_limit:]

    def event_count(self) -> int:
        with get_session() as session:
            return int(session.query(NewsIntelEventModel).filter(_current_news_source_clause()).count())

    def latest_sync_time(self) -> str:
        with get_session() as session:
            row = (
                session.query(NewsIntelEventModel)
                .filter(_current_news_source_clause())
                .order_by(NewsIntelEventModel.last_seen_at.desc())
                .first()
            )
            return row.last_seen_at.isoformat(timespec="seconds") if row and row.last_seen_at else ""

    def _replace_event_targets(self, session: Any, event: NewsEvent, previous_event_id: str, now: datetime) -> None:
        event_ids = list(dict.fromkeys([previous_event_id, event.id]))
        session.query(NewsIntelEventTargetModel).filter(
            NewsIntelEventTargetModel.event_id.in_(event_ids)
        ).delete(synchronize_session=False)
        for target_type, target_key in _event_targets(title=event.title, related_codes=event.related_codes):
            session.add(
                NewsIntelEventTargetModel(
                    target_type=target_type,
                    target_key=target_key,
                    event_id=event.id,
                    publish_time=event.publish_time,
                    created_at=now,
                )
            )

    def _ensure_event_target_index(self, session: Any) -> None:
        meta_type, meta_key, meta_event_id = _TARGET_INDEX_META
        meta = (
            session.query(NewsIntelEventTargetModel)
            .filter(
                NewsIntelEventTargetModel.target_type == meta_type,
                NewsIntelEventTargetModel.target_key == meta_key,
                NewsIntelEventTargetModel.event_id == meta_event_id,
            )
            .one_or_none()
        )
        if meta is not None:
            return

        now = datetime.now()
        session.query(NewsIntelEventTargetModel).delete(synchronize_session=False)
        for row in session.query(NewsIntelEventModel).yield_per(500):
            related_codes = _json_loads(row.related_codes_json, [])
            for target_type, target_key in _event_targets(title=row.title, related_codes=related_codes):
                session.add(
                    NewsIntelEventTargetModel(
                        target_type=target_type,
                        target_key=target_key,
                        event_id=row.event_id,
                        publish_time=row.publish_time,
                        created_at=now,
                    )
                )
        session.add(
            NewsIntelEventTargetModel(
                target_type=meta_type,
                target_key=meta_key,
                event_id=meta_event_id,
                publish_time="",
                created_at=now,
            )
        )
        session.commit()

    def _to_radar_event(self, row: NewsIntelEventModel, insight_row: NewsIntelInsightModel | None) -> NewsRadarEvent:
        event = NewsEvent(
            id=row.event_id,
            source=row.source,
            source_tier=row.source_tier,  # type: ignore[arg-type]
            publish_time=row.publish_time,
            title=row.title,
            summary=row.summary,
            url=row.url,
            type=row.type,  # type: ignore[arg-type]
            scope=row.scope,  # type: ignore[arg-type]
            sentiment=row.sentiment,  # type: ignore[arg-type]
            horizon=row.horizon,  # type: ignore[arg-type]
            confidence=row.confidence,  # type: ignore[arg-type]
            market_state=row.market_state,  # type: ignore[arg-type]
            related_codes=_json_loads(row.related_codes_json, []),
            related_sectors=_json_loads(row.related_sectors_json, []),
            tags=_json_loads(row.tags_json, []),
            ai_reading=NewsAiReading.model_validate(_json_loads(row.ai_reading_json, {})),
            raw_source=row.raw_source,
        )
        return NewsRadarEvent(
            **event.model_dump(mode="json"),
            insight=self._to_insight(insight_row) if insight_row else None,
            ignored=bool(row.ignored),
            starred=bool(row.starred),
        )

    def _to_insight(self, row: NewsIntelInsightModel) -> NewsInsight:
        return NewsInsight(
            event_id=row.event_id,
            generated_by=row.generated_by,  # type: ignore[arg-type]
            llm_status=row.llm_status,  # type: ignore[arg-type]
            llm_model=row.llm_model,
            impact_path=row.impact_path,
            affected_targets=_json_loads(row.affected_targets_json, []),
            evidence=_json_loads(row.evidence_json, []),
            watch_conditions=_json_loads(row.watch_conditions_json, []),
            invalid_conditions=_json_loads(row.invalid_conditions_json, []),
            actionability=row.actionability,  # type: ignore[arg-type]
            investor_note=row.investor_note,
            risk_score=int(row.risk_score or 0),
            catalyst_score=int(row.catalyst_score or 0),
            priority_score=int(row.priority_score or 0),
            updated_at=row.updated_at,
        )

    def _to_topic(self, row: NewsIntelTopicModel) -> NewsTopicCluster:
        return NewsTopicCluster(
            topic_id=row.topic_id,
            title=row.title,
            topic_type=row.topic_type,
            sentiment=row.sentiment,  # type: ignore[arg-type]
            priority_score=int(row.priority_score or 0),
            actionability=row.actionability,  # type: ignore[arg-type]
            event_ids=_json_loads(row.event_ids_json, []),
            related_codes=_json_loads(row.related_codes_json, []),
            related_sectors=_json_loads(row.related_sectors_json, []),
            investor_note=row.investor_note,
            watch_conditions=_json_loads(row.watch_conditions_json, []),
            evidence=_json_loads(row.evidence_json, []),
            updated_at=row.updated_at,
        )
