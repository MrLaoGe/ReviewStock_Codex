from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.contracts import NewsEvent, NewsRadarEvent  # noqa: E402
from xiaoxie3.news_entities import StockEntity, StockEntityIndex, enrich_event_entities  # noqa: E402
from xiaoxie3 import news_radar  # noqa: E402
from xiaoxie3.news_radar import _actionability, _source_presentation, build_rule_insight  # noqa: E402


def event(**updates: object) -> NewsEvent:
    values: dict[str, object] = {
        "id": "test-event",
        "source": "财联社电报",
        "source_tier": "B",
        "publish_time": (datetime.now() - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
        "title": "普通行业新闻",
        "summary": "普通行业新闻",
        "url": "https://example.test/news/1",
        "type": "题材催化",
        "scope": "未知",
        "sentiment": "中性",
        "horizon": "短线催化",
        "confidence": "低",
        "market_state": "需验证",
    }
    values.update(updates)
    return NewsEvent.model_validate(values)


class NewsRankingTests(unittest.TestCase):
    def test_recent_official_risk_event_is_high_priority(self) -> None:
        insight = build_rule_insight(
            event(
                source="东方财富公告",
                source_tier="A",
                title="中际旭创：收到监管立案调查公告",
                summary="公司收到监管立案调查，存在风险。",
                type="风险事件",
                sentiment="利空",
                confidence="高",
                related_codes=["300308"],
                related_sectors=["通信设备"],
            )
        )
        self.assertGreaterEqual(insight.priority_score, 80)
        self.assertEqual(insight.actionability, "高优先级跟踪")

    def test_old_low_value_headline_stays_observe_only(self) -> None:
        insight = build_rule_insight(
            event(
                publish_time="2024-01-01 09:00:00",
                title="早报：市场小幅震荡",
                summary="截至收盘主要指数涨跌不一。",
            )
        )
        self.assertLess(insight.priority_score, 60)
        self.assertEqual(insight.actionability, "仅观察")

    def test_priority_threshold_boundaries(self) -> None:
        self.assertEqual(_actionability(80), "高优先级跟踪")
        self.assertEqual(_actionability(60), "需要确认")
        self.assertEqual(_actionability(59), "仅观察")

    def test_source_states_cover_live_fallback_empty_and_error(self) -> None:
        self.assertEqual(_source_presentation(source_status="live", source_state="", source_message="", total_events=3)[0], "live")
        self.assertEqual(_source_presentation(source_status="fallback", source_state="", source_message="", total_events=3)[0], "fallback")
        self.assertEqual(_source_presentation(source_status="empty", source_state="", source_message="", total_events=0)[0], "empty")
        self.assertEqual(_source_presentation(source_status="error", source_state="", source_message="", total_events=3)[0], "error")


class NewsEntityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.index = StockEntityIndex(
            [
                StockEntity(code="300308", name="中际旭创", industry="通信设备"),
                StockEntity(code="603986", name="兆易创新", industry="半导体"),
                StockEntity(code="000002", name="万科A", industry="房地产"),
            ]
        )

    def test_explicit_code_adds_name_and_industry_tags(self) -> None:
        enriched = enrich_event_entities(event(related_codes=["603986"]), self.index)
        self.assertIn("603986", enriched.related_codes)
        self.assertIn("半导体", enriched.related_sectors)
        self.assertIn("标的:兆易创新(603986)", enriched.tags)

    def test_exact_long_company_name_is_resolved(self) -> None:
        enriched = enrich_event_entities(
            event(title="中际旭创发布业绩预增公告", summary="中际旭创业绩预增"),
            self.index,
        )
        self.assertIn("300308", enriched.related_codes)
        self.assertIn("通信设备", enriched.related_sectors)
        self.assertIn("关键词:业绩预增", enriched.tags)

    def test_short_ambiguous_name_is_not_guessed(self) -> None:
        enriched = enrich_event_entities(event(title="万科A相关市场消息"), self.index)
        self.assertNotIn("000002", enriched.related_codes)

    def test_keywords_are_deduplicated(self) -> None:
        enriched = enrich_event_entities(
            event(title="公司回购公告", summary="回购计划披露，后续继续回购。"),
            self.index,
        )
        self.assertEqual(enriched.tags.count("关键词:回购"), 1)


class NewsLlmBudgetTests(unittest.TestCase):
    class FakeStore:
        def upsert_events(self, _events):
            return 0

        def list_events(self, **_kwargs):
            return []

        def upsert_insights(self, _insights, _payloads):
            return 0

        def upsert_topics(self, _topics):
            return 0

    class FakeSingleEventStore:
        def __init__(self, event: NewsEvent):
            self.event = NewsRadarEvent.model_validate(event.model_dump())
            self.saved_insights = []
            self.saved_payloads = {}

        def get_event(self, _event_id):
            return self.event

        def upsert_insights(self, insights, payloads=None):
            self.saved_insights.extend(insights)
            self.saved_payloads.update(payloads or {})
            self.event = self.event.model_copy(update={"insight": insights[-1]})
            return len(insights)

    def high_priority_event(self) -> NewsEvent:
        return event(
            source="东方财富公告",
            source_tier="A",
            title="公司收到监管立案调查公告",
            summary="公司收到监管立案调查，存在重大风险。",
            type="风险事件",
            sentiment="利空",
            confidence="高",
            related_codes=["300308"],
        )

    def test_automatic_sync_never_calls_llm(self) -> None:
        settings = SimpleNamespace(
            llm=SimpleNamespace(news_limit=8, news_concurrency=16, news_min_priority=55),
            news=SimpleNamespace(high_priority_threshold=80, confirm_priority_threshold=60),
        )
        with (
            patch.object(news_radar, "NewsStore", return_value=self.FakeStore()),
            patch.object(news_radar, "get_settings", return_value=settings),
            patch.object(news_radar, "llm_configured", return_value=True),
            patch.object(news_radar, "_generate_llm_insights_concurrently") as generate,
            patch.object(news_radar, "get_news_radar", return_value=SimpleNamespace()),
        ):
            news_radar._sync_news_radar(events=[self.high_priority_event()], status="live", use_llm=False)
        generate.assert_not_called()

    def test_explicit_enrichment_can_call_llm(self) -> None:
        settings = SimpleNamespace(
            llm=SimpleNamespace(news_limit=8, news_concurrency=16, news_min_priority=55),
            news=SimpleNamespace(high_priority_threshold=80, confirm_priority_threshold=60),
        )
        with (
            patch.object(news_radar, "NewsStore", return_value=self.FakeStore()),
            patch.object(news_radar, "get_settings", return_value=settings),
            patch.object(news_radar, "llm_configured", return_value=True),
            patch.object(news_radar, "_generate_llm_insights_concurrently", return_value={}) as generate,
            patch.object(news_radar, "get_news_radar", return_value=SimpleNamespace()),
        ):
            news_radar._sync_news_radar(events=[self.high_priority_event()], status="live", use_llm=True)
        generate.assert_called_once()

    def test_single_event_enrichment_only_calls_target_event(self) -> None:
        target = self.high_priority_event()
        store = self.FakeSingleEventStore(target)
        baseline = build_rule_insight(target)
        llm_insight = baseline.model_copy(update={"generated_by": "llm", "llm_status": "可用"})
        with (
            patch.object(news_radar, "NewsStore", return_value=store),
            patch.object(news_radar, "llm_configured", return_value=True),
            patch.object(news_radar, "generate_llm_insight", return_value=SimpleNamespace(insight=llm_insight, raw_payload={"ok": True}, status="可用")) as generate,
        ):
            updated = news_radar.enrich_news_event(target.id)
        generate.assert_called_once()
        self.assertIsNotNone(updated)
        self.assertEqual(updated.insight.generated_by, "llm")
        self.assertEqual(store.saved_payloads[target.id], {"ok": True})

    def test_single_event_enrichment_skips_existing_available_llm(self) -> None:
        target = self.high_priority_event()
        existing = build_rule_insight(target).model_copy(update={"generated_by": "llm", "llm_status": "可用"})
        store = self.FakeSingleEventStore(target)
        store.event = store.event.model_copy(update={"insight": existing})
        with (
            patch.object(news_radar, "NewsStore", return_value=store),
            patch.object(news_radar, "generate_llm_insight") as generate,
        ):
            updated = news_radar.enrich_news_event(target.id)
        generate.assert_not_called()
        self.assertIsNotNone(updated)
        self.assertEqual(updated.insight.generated_by, "llm")


if __name__ == "__main__":
    unittest.main()
