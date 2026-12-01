from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.market_events import _candidate_from_news, load_market_event_calendar  # noqa: E402


def event(
    event_id: str,
    *,
    title: str,
    verification_status: str,
    certainty: str,
    status: str = "confirmed",
    date_start: str | None = "2026-08-01",
    date_end: str | None = "2026-08-01",
    date_precision: str = "exact",
) -> dict:
    return {
        "id": event_id,
        "title": title,
        "category": "测试行业",
        "event_type": "测试事件",
        "date_start": date_start,
        "date_end": date_end,
        "date_precision": date_precision,
        "display_date": "08-01" if date_start else "日期待定",
        "status": status,
        "verification_status": verification_status,
        "certainty": certainty,
        "importance": "high",
        "affected_sectors": ["机器人"],
        "expected_impact": "测试潜在影响",
        "watch_points": ["等待后续核验"],
        "risk_note": "不得把未确认消息当作事实",
        "source_name": "测试来源",
        "source_url": "https://example.com/event",
        "source_published_at": "2026-07-24",
        "verified_at": "2026-07-24",
    }


class MarketEventCalendarTests(unittest.TestCase):
    def test_confirmed_rumor_and_completed_messages_are_strictly_separated(self) -> None:
        payload = {
            "updated_at": "2026-07-24T08:30:00+08:00",
            "maintenance": {"display_horizon_days": 180, "retain_completed_days": 30},
            "events": [
                event("confirmed", title="已确认事件", verification_status="confirmed", certainty="official"),
                event(
                    "rumor",
                    title="未确认流言",
                    verification_status="rumor",
                    certainty="medium",
                    status="pending",
                    date_start=None,
                    date_end=None,
                    date_precision="tbd",
                ),
                event(
                    "completed",
                    title="已结束事件",
                    verification_status="confirmed",
                    certainty="official",
                    status="completed",
                    date_start="2026-07-20",
                    date_end="2026-07-20",
                ),
                event("invalid", title="置信度冲突", verification_status="confirmed", certainty="medium"),
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "events.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = load_market_event_calendar(as_of="2026-07-24", path=path)

        self.assertEqual([item.title for item in result.confirmed], ["已确认事件"])
        self.assertEqual([item.title for item in result.rumors], ["未确认流言"])
        self.assertEqual([item.title for item in result.completed], ["已结束事件"])
        self.assertEqual((result.confirmed_count, result.rumor_count, result.completed_count), (1, 1, 1))
        self.assertEqual(result.confirmed[0].verification_label, "已确认消息")
        self.assertEqual(result.rumors[0].verification_label, "市场流言（未确认）")

    def test_confirmed_exact_dates_sort_before_open_windows(self) -> None:
        payload = {
            "updated_at": "2026-07-24T08:30:00+08:00",
            "events": [
                event(
                    "window",
                    title="年底窗口",
                    verification_status="confirmed",
                    certainty="official",
                    status="window",
                    date_start="2026-07-24",
                    date_end="2026-12-31",
                    date_precision="window",
                ),
                event("exact", title="近期事件", verification_status="confirmed", certainty="high"),
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "events.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = load_market_event_calendar(as_of="2026-07-24", path=path, horizon_days=365)

        self.assertEqual([item.title for item in result.confirmed], ["近期事件", "年底窗口"])

    def test_linked_low_confidence_rumor_is_retained(self) -> None:
        payload = {
            "updated_at": "2026-07-24T08:30:00+08:00",
            "events": [
                event("subject", title="已确认主体", verification_status="confirmed", certainty="official"),
                {
                    **event(
                        "window-rumor",
                        title="高关注时间窗口线索",
                        verification_status="rumor",
                        certainty="low",
                        status="pending",
                        date_start="2026-07-01",
                        date_end="2026-08-31",
                        date_precision="window",
                    ),
                    "claim_type": "schedule",
                    "related_event_id": "subject",
                    "importance": "high",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "events.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = load_market_event_calendar(as_of="2026-07-24", path=path)

        self.assertEqual([item.title for item in result.rumors], ["高关注时间窗口线索"])
        self.assertEqual(result.rumors[0].certainty, "low")
        self.assertEqual(result.rumors[0].related_event_id, "subject")

    def test_completed_events_are_sorted_newest_first(self) -> None:
        payload = {
            "updated_at": "2026-07-24T08:30:00+08:00",
            "events": [
                event(
                    "older-completed",
                    title="较早结束事件",
                    verification_status="confirmed",
                    certainty="official",
                    status="completed",
                    date_start="2026-07-10",
                    date_end="2026-07-10",
                ),
                event(
                    "newer-completed",
                    title="较新结束事件",
                    verification_status="confirmed",
                    certainty="official",
                    status="completed",
                    date_start="2026-07-20",
                    date_end="2026-07-20",
                ),
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "events.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = load_market_event_calendar(as_of="2026-07-24", path=path)

        self.assertEqual([item.id for item in result.completed], ["newer-completed", "older-completed"])

    def test_long_horizon_watchlist_requires_entity_match_before_creating_rumor(self) -> None:
        now = __import__("datetime").datetime(2026, 8, 3, 8, 35)
        entity = {
            "id": "unitree-capital-market",
            "name": "宇树科技资本市场进程",
            "category": "资本市场",
            "event_type": "IPO及融资进展",
            "importance": "high",
            "identity_keywords": ["宇树科技", "unitree", "宇树"],
            "affected_sectors": ["人形机器人"],
        }
        matched = SimpleNamespace(
            title="宇树科技披露 IPO 发行安排",
            summary="科创板发行流程进入初步询价阶段",
            url="https://example.com/unitree-ipo",
            publish_time="2026-08-03 08:30:00",
            source="可追溯媒体",
            source_tier="B",
        )
        unrelated = SimpleNamespace(
            title="某半导体公司披露 IPO 发行安排",
            summary="发行流程进入初步询价阶段",
            url="https://example.com/other-ipo",
            publish_time="2026-08-03 08:30:00",
            source="可追溯媒体",
            source_tier="B",
        )

        candidate = _candidate_from_news(matched, entity, now)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["verification_status"], "rumor")
        self.assertEqual(candidate["status"], "pending")
        self.assertEqual(candidate["certainty"], "medium")
        self.assertIsNone(_candidate_from_news(unrelated, entity, now))


if __name__ == "__main__":
    unittest.main()
