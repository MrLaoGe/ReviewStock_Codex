from __future__ import annotations

import json
import hashlib
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .contracts import MarketEventCalendarResponse, MarketEventItem, MarketEventMaintenance
from .data_sources import DataSourcePolicy, get_data_source_router
from .paths import DATA_DIR, RUNTIME_DIR


MARKET_EVENTS_FILE = DATA_DIR / "market_events" / "major_events.json"
EVENT_WATCHLIST_FILE = DATA_DIR / "market_events" / "source_watchlist.json"
EVENT_RUNTIME_DIR = RUNTIME_DIR / "market_events"
EVENT_CANDIDATES_FILE = EVENT_RUNTIME_DIR / "latest_candidates.json"
STATUS_LABELS = {
    "confirmed": "日期确定",
    "window": "时间窗口",
    "date_pending": "日期待公布",
    "pending": "待核验",
    "postponed": "延期",
    "completed": "已完成",
}
EVENT_KEYWORDS = ("上市", "ipo", "辅导", "注册", "发射", "试验", "投产", "量产", "开工", "投运", "大会", "展会", "发布会", "订单")


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _display_date(event: dict[str, Any], start: date | None, end: date | None) -> str:
    configured = str(event.get("display_date") or "").strip()
    if configured:
        return configured
    if start and end and start != end:
        return f"{start:%m-%d} 至 {end:%m-%d}"
    if start:
        return f"{start:%m-%d}"
    return "日期待定"


def _sort_key(event: MarketEventItem) -> tuple[int, date, date, str]:
    start = _parse_date(event.date_start)
    end = _parse_date(event.date_end) or start
    primary = end if event.date_precision == "window" else start
    attention_order = 0 if event.importance == "high" else 1
    return attention_order, primary or date.max, end or date.max, event.id


def _completed_sort_key(event: MarketEventItem) -> tuple[date, str]:
    completed_on = _parse_date(event.date_end) or _parse_date(event.date_start) or date.min
    return completed_on, event.id


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _candidate_id(entity_id: str, title: str, source_url: str) -> str:
    digest = hashlib.sha1(f"{entity_id}|{title}|{source_url}".encode("utf-8")).hexdigest()[:12]
    return f"auto-{entity_id}-{digest}"


def _watchlist_entities() -> list[dict[str, Any]]:
    payload = _load_json(EVENT_WATCHLIST_FILE)
    entities = payload.get("entities")
    return [item for item in entities if isinstance(item, dict)] if isinstance(entities, list) else []


def _candidate_from_news(row: Any, entity: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    title = str(getattr(row, "title", "") or "").strip()
    summary = str(getattr(row, "summary", "") or "").strip()
    source_url = str(getattr(row, "url", "") or "").strip()
    if not title or not source_url.startswith(("https://", "http://")):
        return None
    keywords = [str(value).lower() for value in entity.get("identity_keywords") or entity.get("keywords") or [] if str(value).strip()]
    text = f"{title} {summary}".lower()
    if not any(keyword in text for keyword in keywords):
        return None
    if not any(keyword in text for keyword in EVENT_KEYWORDS):
        return None
    published = str(getattr(row, "publish_time", "") or "")[:10]
    if not _parse_date(published):
        published = now.date().isoformat()
    source = str(getattr(row, "source", "") or "市场快讯")
    return {
        "id": _candidate_id(str(entity.get("id") or "event"), title, source_url),
        "title": f"{title}（待核验）",
        "category": str(entity.get("category") or "产业事件"),
        "event_type": str(entity.get("event_type") or "市场线索"),
        "date_start": None,
        "date_end": None,
        "date_precision": "tbd",
        "display_date": "日期待公布（未确认）",
        "status": "pending",
        "verification_status": "rumor",
        "certainty": "medium" if str(getattr(row, "source_tier", "")) in {"A", "B"} else "low",
        "importance": str(entity.get("importance") or "medium"),
        "claim_type": "event",
        "affected_sectors": [str(value) for value in entity.get("affected_sectors") or []],
        "expected_impact": f"监控对象“{entity.get('name') or entity.get('id')}”出现可追溯市场线索；在官方或交易所披露前，仅用于跟踪相关产业预期变化。",
        "watch_points": [
            "公司、监管或交易所是否发布直接披露",
            "权威媒体是否出现独立交叉证据",
            "相关板块是否出现成交与强度共振",
        ],
        "risk_note": "该条由事件监控自动归集，尚未完成官方核验；不得据此认定上市、发射、量产或订单已落地。",
        "source_name": source,
        "source_url": source_url,
        "source_published_at": published,
        "verified_at": now.date().isoformat(),
        "monitor_entity_id": str(entity.get("id") or ""),
    }


def refresh_market_event_candidates(*, force_news_sync: bool = False) -> MarketEventMaintenance:
    """Collect long-horizon event leads without promoting any lead to confirmed facts."""
    now = datetime.now().astimezone()
    source_state = "empty"
    source_message = "未获取到可用于市场事件核验的新闻线索。"
    rows: list[Any] = []
    try:
        if force_news_sync:
            from .news_intelligence import sync_news_events

            sync_news_events(force=True)
        result = get_data_source_router().get("event_news", policy=DataSourcePolicy(ttl_seconds=0))
        raw_rows = result.data if isinstance(result.data, list) else []
        rows = [
            SimpleNamespace(
                title=str(row.get("title") or ""),
                summary=str(row.get("summary") or row.get("content") or ""),
                url=str(row.get("url") or ""),
                publish_time=str(row.get("publish_time") or ""),
                source=str(row.get("source") or result.source),
                source_tier="B",
            )
            for row in raw_rows
            if isinstance(row, dict)
        ]
        source_state = "fallback" if result.status in {"过期", "回退"} else "live" if rows else "empty"
        source_message = result.message or result.source
    except Exception as exc:
        source_state = "error"
        source_message = f"新闻线索刷新失败：{type(exc).__name__}"

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entity in _watchlist_entities():
        for row in rows:
            candidate = _candidate_from_news(row, entity, now)
            if candidate and candidate["id"] not in seen:
                candidates.append(candidate)
                seen.add(candidate["id"])
    payload = {
        "updated_at": now.isoformat(),
        "source_status": source_state,
        "source_message": source_message,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }
    EVENT_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    EVENT_CANDIDATES_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_dir = EVENT_RUNTIME_DIR / "history" / now.strftime("%Y-%m-%d")
    archive_dir.mkdir(parents=True, exist_ok=True)
    (archive_dir / f"{now:%H-%M-%S}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return MarketEventMaintenance(
        last_refresh_at=now,
        source_status=source_state if source_state in {"live", "fallback", "empty", "error"} else "error",
        source_message=source_message,
        candidate_count=len(candidates),
    )


def _maintenance_state(events: list[dict[str, Any]], report_date: date) -> MarketEventMaintenance:
    payload = _load_json(EVENT_CANDIDATES_FILE)
    refreshed_at = _parse_datetime(payload.get("updated_at"))
    stale_events = 0
    for event in events:
        if str(event.get("status") or "") in {"completed", "cancelled"}:
            continue
        verified = _parse_date(event.get("verified_at"))
        if verified is None or verified < report_date - timedelta(days=7):
            stale_events += 1
    return MarketEventMaintenance(
        last_refresh_at=refreshed_at,
        source_status=str(payload.get("source_status") or "empty") if str(payload.get("source_status") or "empty") in {"live", "fallback", "empty", "error"} else "error",
        source_message=str(payload.get("source_message") or "尚未运行事件线索刷新。"),
        candidate_count=len(payload.get("candidates") or []) if isinstance(payload.get("candidates"), list) else 0,
        stale_event_count=stale_events,
    )


def load_market_event_calendar(
    *,
    as_of: str | None = None,
    path: Path | None = None,
    horizon_days: int | None = None,
) -> MarketEventCalendarResponse:
    source_path = path or MARKET_EVENTS_FILE
    payload = json.loads(source_path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("市场事件表结构无效")
    report_date = date.fromisoformat(as_of) if as_of else date.today()
    maintenance = payload.get("maintenance") if isinstance(payload.get("maintenance"), dict) else {}
    horizon = report_date + timedelta(days=horizon_days or int(maintenance.get("display_horizon_days") or 180))
    retain_days = int(maintenance.get("retain_completed_days") or 30)
    confirmed: list[MarketEventItem] = []
    rumors: list[MarketEventItem] = []
    completed: list[MarketEventItem] = []

    candidate_payload = _load_json(EVENT_CANDIDATES_FILE) if path is None else {}
    runtime_candidates = candidate_payload.get("candidates") if isinstance(candidate_payload.get("candidates"), list) else []
    all_events = [*payload["events"], *runtime_candidates]
    for raw_event in all_events:
        if not isinstance(raw_event, dict):
            continue
        event = raw_event
        verification = str(event.get("verification_status") or "")
        certainty = str(event.get("certainty") or "")
        status = str(event.get("status") or "")
        if verification not in {"confirmed", "rumor"} or status in {"cancelled"}:
            continue
        if verification == "confirmed" and certainty not in {"official", "high"}:
            continue
        if verification == "rumor" and certainty not in {"medium", "low"}:
            continue
        start = _parse_date(event.get("date_start"))
        end = _parse_date(event.get("date_end")) or start
        if end and end < report_date - timedelta(days=retain_days):
            continue
        if start and start > horizon:
            continue
        if start is None:
            verified_at = _parse_date(event.get("verified_at"))
            if verified_at is None or verified_at < report_date - timedelta(days=30):
                continue
        source_url = str(event.get("source_url") or "").strip()
        if not source_url.startswith(("https://", "http://")):
            source_url = ""
        item = MarketEventItem(
            id=str(event.get("id") or ""),
            title=str(event.get("title") or ""),
            category=str(event.get("category") or ""),
            event_type=str(event.get("event_type") or ""),
            date_start=str(event.get("date_start") or "") or None,
            date_end=str(event.get("date_end") or "") or None,
            date_precision=str(event.get("date_precision") or "tbd"),
            display_date=_display_date(event, start, end),
            status=status,
            status_label=STATUS_LABELS.get(status, status or "待核验"),
            verification_status=verification,
            verification_label="已确认消息" if verification == "confirmed" else "市场流言（未确认）",
            certainty=certainty,
            importance=str(event.get("importance") or "medium"),
            claim_type=str(event.get("claim_type") or "event"),
            related_event_id=str(event.get("related_event_id") or "") or None,
            affected_sectors=[str(value) for value in event.get("affected_sectors") or []],
            expected_impact=str(event.get("expected_impact") or ""),
            watch_points=[str(value) for value in event.get("watch_points") or []],
            risk_note=str(event.get("risk_note") or ""),
            source_name=str(event.get("source_name") or ""),
            source_url=source_url,
            source_published_at=str(event.get("source_published_at") or ""),
            verified_at=str(event.get("verified_at") or ""),
        )
        if status == "completed":
            completed.append(item)
        elif verification == "confirmed":
            confirmed.append(item)
        else:
            rumors.append(item)

    confirmed.sort(key=_sort_key)
    rumors.sort(key=_sort_key)
    completed.sort(key=_completed_sort_key, reverse=True)
    updated_at = datetime.fromisoformat(str(payload.get("updated_at") or datetime.now().isoformat()))
    return MarketEventCalendarResponse(
        updated_at=updated_at,
        as_of=report_date.isoformat(),
        confirmed_count=len(confirmed),
        rumor_count=len(rumors),
        completed_count=len(completed),
        confirmed=confirmed,
        rumors=rumors,
        completed=completed,
        maintenance=_maintenance_state(payload["events"], report_date),
    )
