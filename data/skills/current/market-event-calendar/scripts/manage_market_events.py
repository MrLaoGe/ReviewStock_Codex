from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any


VALID_PRECISIONS = {"exact", "window", "tbd"}
VALID_STATUSES = {"confirmed", "window", "date_pending", "pending", "completed", "cancelled", "postponed"}
VALID_VERIFICATION = {"confirmed", "rumor"}
VALID_CERTAINTIES = {"official", "high", "medium", "low"}
VALID_IMPORTANCE = {"high", "medium"}
VALID_CLAIM_TYPES = {"event", "schedule", "parameter", "participant", "outcome", "other"}
REQUIRED_TEXT_FIELDS = {
    "id", "title", "category", "event_type", "date_precision", "display_date",
    "status", "verification_status", "certainty", "importance", "expected_impact",
    "risk_note", "source_name", "source_url", "source_published_at", "verified_at",
}


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "README.md").is_file() and (parent / "data" / "skills" / "current").is_dir():
            return parent
    raise RuntimeError("无法定位仓库根目录")


def parse_date(value: Any, field: str, event_id: str, errors: list[str]) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{event_id}: {field} 不是 YYYY-MM-DD 日期")
        return None


def validate_event(event: dict[str, Any], index: int, seen_ids: set[str]) -> list[str]:
    errors: list[str] = []
    event_id = str(event.get("id") or f"events[{index}]")
    for field in sorted(REQUIRED_TEXT_FIELDS):
        if not str(event.get(field) or "").strip():
            errors.append(f"{event_id}: 缺少 {field}")
    if event_id in seen_ids:
        errors.append(f"{event_id}: id 重复")
    seen_ids.add(event_id)

    precision = str(event.get("date_precision") or "")
    status = str(event.get("status") or "")
    verification = str(event.get("verification_status") or "")
    certainty = str(event.get("certainty") or "")
    importance = str(event.get("importance") or "")
    if precision not in VALID_PRECISIONS:
        errors.append(f"{event_id}: date_precision 无效")
    if status not in VALID_STATUSES:
        errors.append(f"{event_id}: status 无效")
    if verification not in VALID_VERIFICATION:
        errors.append(f"{event_id}: verification_status 无效")
    if certainty not in VALID_CERTAINTIES:
        errors.append(f"{event_id}: certainty 无效")
    if importance not in VALID_IMPORTANCE:
        errors.append(f"{event_id}: importance 无效")
    claim_type = str(event.get("claim_type") or "event")
    if claim_type not in VALID_CLAIM_TYPES:
        errors.append(f"{event_id}: claim_type 无效")
    if verification == "confirmed" and certainty not in {"official", "high"}:
        errors.append(f"{event_id}: 已确认消息只能使用 official/high 置信度")
    if verification == "rumor" and certainty not in {"medium", "low"}:
        errors.append(f"{event_id}: 市场流言必须使用 medium/low 置信度")
    if verification == "rumor" and status != "pending":
        errors.append(f"{event_id}: 未确认市场流言的 status 必须为 pending")

    start = parse_date(event.get("date_start"), "date_start", event_id, errors)
    end = parse_date(event.get("date_end"), "date_end", event_id, errors)
    if precision in {"exact", "window"} and (start is None or end is None):
        errors.append(f"{event_id}: exact/window 事件必须同时提供 date_start 和 date_end")
    if precision == "tbd" and (start is not None or end is not None):
        errors.append(f"{event_id}: tbd 事件不得填写推测日期")
    if start and end and end < start:
        errors.append(f"{event_id}: date_end 早于 date_start")

    if not isinstance(event.get("affected_sectors"), list) or not event.get("affected_sectors"):
        errors.append(f"{event_id}: affected_sectors 必须是非空数组")
    if not isinstance(event.get("watch_points"), list) or not event.get("watch_points"):
        errors.append(f"{event_id}: watch_points 必须是非空数组")
    if not str(event.get("source_url") or "").startswith("https://"):
        errors.append(f"{event_id}: source_url 必须是 HTTPS 直达来源")
    parse_date(event.get("source_published_at"), "source_published_at", event_id, errors)
    parse_date(event.get("verified_at"), "verified_at", event_id, errors)
    return errors


def validate_file(path: Path) -> list[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"无法读取事件表: {type(exc).__name__}: {exc}"]
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        return ["事件表根节点必须是对象，events 必须是数组"]
    errors: list[str] = []
    seen_ids: set[str] = set()
    for index, event in enumerate(payload["events"]):
        if not isinstance(event, dict):
            errors.append(f"events[{index}] 必须是对象")
            continue
        errors.extend(validate_event(event, index, seen_ids))
    events_by_id = {
        str(event.get("id") or ""): event
        for event in payload["events"]
        if isinstance(event, dict)
    }
    for event_id, event in events_by_id.items():
        related_event_id = str(event.get("related_event_id") or "").strip()
        if not related_event_id:
            continue
        if related_event_id == event_id:
            errors.append(f"{event_id}: related_event_id 不能指向自身")
            continue
        related_event = events_by_id.get(related_event_id)
        if related_event is None:
            errors.append(f"{event_id}: related_event_id 未找到关联主体事件")
        elif str(related_event.get("verification_status") or "") != "confirmed":
            errors.append(f"{event_id}: related_event_id 必须关联已确认主体事件")
    return errors


def main() -> int:
    default_path = find_repo_root() / "data" / "market_events" / "major_events.json"
    parser = argparse.ArgumentParser(description="校验市场事件日历及消息核验分层。")
    parser.add_argument("path", nargs="?", type=Path, default=default_path)
    args = parser.parse_args()
    errors = validate_file(args.path.resolve())
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    payload = json.loads(args.path.read_text(encoding="utf-8-sig"))
    confirmed = sum(item.get("verification_status") == "confirmed" for item in payload["events"])
    rumors = sum(item.get("verification_status") == "rumor" for item in payload["events"])
    print(f"OK: {args.path}，已确认 {confirmed} 条，市场流言 {rumors} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
