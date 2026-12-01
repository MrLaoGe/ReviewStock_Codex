from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3 import scheduler, vocechat_push  # noqa: E402
from xiaoxie3 import bot_digest  # noqa: E402
from xiaoxie3.config import SchedulerConfig, VoceChatConfig  # noqa: E402
from xiaoxie3.contracts import TaskDefinition  # noqa: E402
from xiaoxie3.vocechat_client import VoceChatClient, VoceChatConfigError  # noqa: E402


class _FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return b'{"ok":true}'


class VoceChatClientTests(unittest.TestCase):
    def test_missing_config_is_reported_without_network(self) -> None:
        client = VoceChatClient(VoceChatConfig(api_key="", group_id=""))
        with self.assertRaises(VoceChatConfigError):
            client.check_config()

    def test_send_markdown_uses_group_endpoint_and_api_key_header(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            captured["content_type"] = request.get_header("Content-type")
            captured["api_key"] = request.get_header("X-api-key")
            captured["body"] = request.data.decode("utf-8")
            return _FakeResponse()

        config = VoceChatConfig(
            base_url="https://qq.mctop1.com",
            api_key="test-key",
            group_id="42",
            timeout_seconds=3,
            retry_count=0,
        )
        with patch("xiaoxie3.vocechat_client.urllib.request.urlopen", side_effect=fake_urlopen):
            result = VoceChatClient(config).send_markdown("### 摘要\n\n- 指数情绪：正常")

        self.assertTrue(result.ok)
        self.assertEqual(captured["url"], "https://qq.mctop1.com/api/bot/send_to_group/42")
        self.assertEqual(captured["timeout"], 3)
        self.assertEqual(captured["content_type"], "text/markdown")
        self.assertEqual(captured["api_key"], "test-key")
        self.assertEqual(captured["body"], "### 摘要\n\n- 指数情绪：正常")


class VoceChatPushTests(unittest.TestCase):
    def test_market_fact_digest_avoids_strategy_language(self) -> None:
        digest = bot_digest.build_market_fact_digest(bot_digest.date(2026, 8, 6))
        self.assertIn("### 小蟹市场事实摘要 2026-08-06", digest.markdown)
        self.assertNotIn("策略", digest.markdown)
        self.assertNotIn("买入", digest.markdown)
        self.assertNotIn("卖出", digest.markdown)

    def test_dry_run_reads_existing_postmarket_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            report_dir = workspace / "outputs" / "strategy_reports" / "2026-08-06"
            report_dir.mkdir(parents=True)
            (report_dir / "postmarket-final.md").write_text("# 盘后复盘\n\n盘后结论：市场偏强。", encoding="utf-8")
            settings = SimpleNamespace(vocechat=VoceChatConfig(include_report_link=False, summary_source="postmarket-final"))
            with (
                patch.object(vocechat_push, "WORKSPACE", workspace),
                patch.object(vocechat_push, "get_settings", return_value=settings),
            ):
                payload = vocechat_push.push_daily_digest(
                    target_date=vocechat_push.date(2026, 8, 6),
                    dry_run=True,
                )
        self.assertTrue(payload["ok"])
        self.assertIn("盘后结论：市场偏强。", payload["markdown"])

    def test_scheduler_applies_vocechat_config_to_task(self) -> None:
        primary = TaskDefinition(
            id="vocechat-daily-push-1000",
            name="VoceChat",
            stage="test",
            schedule_time="19:40",
            description="",
        )
        second = primary.model_copy(update={"id": "vocechat-daily-push-1100", "schedule_time": "11:00"})
        third = primary.model_copy(update={"id": "vocechat-daily-push-1400", "schedule_time": "14:00"})
        fourth = primary.model_copy(update={"id": "vocechat-daily-push-1500", "schedule_time": "15:00"})
        settings = SimpleNamespace(
            scheduler=SchedulerConfig(),
            vocechat=VoceChatConfig(enabled=True, push_times=["10:00", "11:00", "14:00", "15:00"]),
        )
        with (
            patch.object(scheduler, "get_settings", return_value=settings),
            patch.object(scheduler, "list_tasks", return_value=[primary, second, third, fourth]),
        ):
            effective = scheduler.effective_tasks()
        self.assertEqual([item.schedule_time for item in effective], ["10:00", "11:00", "14:00", "15:00"])
        self.assertTrue(all(item.enabled for item in effective))

    def test_vocechat_push_uses_daily_market_source(self) -> None:
        settings = SimpleNamespace(vocechat=VoceChatConfig(summary_source="market-daily"))
        fake_digest = bot_digest.DailyMarkdownDigest(
            title="摘要 2026-08-07",
            markdown="### 摘要\n\n#### 大盘拥挤度",
            payload={},
        )
        with (
            patch.object(vocechat_push, "get_settings", return_value=settings),
            patch.object(vocechat_push, "build_daily_market_markdown", return_value=fake_digest),
        ):
            digest = vocechat_push.build_daily_digest(vocechat_push.date(2026, 8, 7))
        self.assertEqual(digest.title, "摘要 2026-08-07")
        self.assertIn("#### 大盘拥挤度", digest.markdown)
        self.assertEqual(digest.source_path, None)

    def test_vocechat_push_uses_market_facts_source(self) -> None:
        settings = SimpleNamespace(vocechat=VoceChatConfig(summary_source="market-facts"))
        with patch.object(vocechat_push, "get_settings", return_value=settings):
            digest = vocechat_push.build_daily_digest(vocechat_push.date(2026, 8, 6))
        self.assertTrue(digest.title.startswith("小蟹市场事实摘要"))
        self.assertEqual(digest.source_path, None)

    def test_daily_market_digest_uses_index_emotion_section(self) -> None:
        payload = {
            "date": "2026-08-11",
            "updated_at": "2026-08-11T15:00:00",
            "emotion": {"delta": 2},
            "index_emotions": [
                {"label": "综合", "emotion_score": 35, "emotion_judgment": "分歧·升温", "emotion_delta": 2, "opportunity_score": 20, "risk_score": 75},
                {"label": "上证", "emotion_score": 35, "emotion_judgment": "分歧·升温", "emotion_delta": 2, "opportunity_score": 20, "risk_score": 81},
                {"label": "创业", "emotion_score": 36, "emotion_judgment": "分歧·升温", "emotion_delta": 4, "opportunity_score": 20, "risk_score": 67},
                {"label": "科创", "emotion_score": 28, "emotion_judgment": "冰点·升温", "emotion_delta": 1, "opportunity_score": 20, "risk_score": 89},
            ],
            "risk": {},
            "crowding": {},
            "theme_calendar": {
                "latest": {
                    "leaders": [
                        {"rank": 1, "name": "传媒", "score": 0.92, "change_pct": 1.84},
                    ],
                    "laggards": [
                        {"rank": 1, "name": "电子元件", "score": 0.97, "change_pct": -0.03},
                    ],
                }
            },
        }
        markdown = bot_digest.render_daily_market_markdown(payload)
        self.assertIn("## 一、宏观数据", markdown)
        self.assertIn("## 二、指数情绪", markdown)
        self.assertIn("| 指标 | 情绪值 | 变化 | 机遇值 | 风险值 |", markdown)
        self.assertIn("| 综合 | 35 | +2 | 20 | 75 |", markdown)
        self.assertIn("| 上证 | 35 | +2 | 20 | 81 |", markdown)
        self.assertIn("| 创业 | 36 | +4 | 20 | 67 |", markdown)
        self.assertIn("| 科创 | 28 | +1 | 20 | 89 |", markdown)
        self.assertNotIn("判断", markdown)
        self.assertIn("| 领涨排名 | 领涨主题 | 领涨分数 | 领涨涨跌幅 | 领跌排名 | 领跌主题 | 领跌分数 | 领跌涨跌幅 |", markdown)
        self.assertIn("| 1 | 传媒 | 0.92 | 1.84% | 1 | 电子元件 | 0.97 | -0.03% |", markdown)
        self.assertIn("## 三、拥挤度前5", markdown)
        self.assertIn("## 四、领跌领涨", markdown)
        self.assertNotIn("当前持仓", markdown)
        self.assertNotIn("仓位偏差", markdown)

    def test_daily_market_digest_includes_market_pass_line(self) -> None:
        payload = {
            "date": "2026-08-18",
            "updated_at": "2026-08-18T11:30:00",
            "emotion": {},
            "index_emotions": [],
            "risk": {},
            "breadth": {
                "advance_count": 4067,
                "flat_count": 136,
                "decline_count": 1000,
                "pass_return_pct": 1.33,
                "pass_return_status": "有效",
                "pass_return_coverage": 0.96,
            },
            "crowding": {},
            "theme_calendar": {"latest": {"leaders": [], "laggards": []}},
        }

        markdown = bot_digest.render_daily_market_markdown(payload)

        self.assertIn("## 一、宏观数据", markdown)
        self.assertIn("- 及格收益率：+1.33%", markdown)
        self.assertIn("- 涨/平/跌：4067/136/1000", markdown)
        self.assertIn("### 风险机遇与仓位", markdown)

    def test_daily_market_digest_index_emotion_uses_page_thresholds(self) -> None:
        def points(values: list[int]) -> list[SimpleNamespace]:
            return [SimpleNamespace(score=value) for value in values]

        boards = [
            SimpleNamespace(index_id="shanghai", timeline=points([20, 30, 70, 80, 90, 100])),
            SimpleNamespace(index_id="chinext", timeline=points([5, 15, 40, 60, 80, 100])),
            SimpleNamespace(index_id="star50", timeline=points([10, 20, 30, 40, 50, 60])),
        ]
        raw = {
            "composite_latest": {
                "score": 66,
                "component_scores": {"shanghai": 44, "chinext": 55, "star50": 66},
            }
        }
        trend = SimpleNamespace(
            stage="升温",
            components=[
                SimpleNamespace(index_id="shanghai", direction="上涨"),
                SimpleNamespace(index_id="chinext", direction="上涨"),
                SimpleNamespace(index_id="star50", direction="上涨"),
            ],
        )
        with patch.object(bot_digest, "get_current_composite_emotion_timeline", return_value=points([10, 20, 40, 60, 80, 100])) as composite_loader, patch.object(
            bot_digest,
            "list_emotion_boards",
            return_value=boards,
        ):
            rows = bot_digest._index_emotion_payload(raw, emotion_trend=trend, end_date="2026-08-13")

        composite_loader.assert_called_once_with(end="2026-08-13")
        self.assertEqual(rows[0]["label"], "综合")
        self.assertEqual(rows[0]["emotion_score"], 100)
        self.assertEqual(rows[0]["emotion_judgment"], "过热·升温")
        self.assertEqual(rows[0]["opportunity_score"], 20)
        self.assertEqual(rows[0]["risk_score"], 52)
        self.assertEqual(rows[1]["label"], "上证")
        self.assertEqual(rows[1]["emotion_score"], 100)
        self.assertEqual(rows[1]["emotion_judgment"], "过热·升温")
        self.assertEqual(rows[1]["opportunity_score"], 20)
        self.assertEqual(rows[1]["risk_score"], 65)
        self.assertEqual(rows[2]["label"], "创业")
        self.assertEqual(rows[2]["opportunity_score"], 20)
        self.assertEqual(rows[3]["label"], "科创")
        self.assertEqual(rows[3]["emotion_judgment"], "强势·升温")
        self.assertEqual(rows[3]["risk_score"], 35)

    def test_theme_calendar_payload_does_not_fallback_to_previous_day(self) -> None:
        payload = bot_digest._theme_calendar_payload(
            {
                "days": [
                    {
                        "trade_date": "2026-08-11",
                        "leaders": [{"rank": 1, "theme_name": "昨日领涨"}],
                        "laggards": [{"rank": 1, "theme_name": "昨日领跌"}],
                    }
                ]
            },
            target_date="2026-08-12",
        )

        self.assertEqual(payload["latest"]["trade_date"], "-")
        self.assertEqual(payload["latest"]["leaders"], [])
        self.assertEqual(payload["latest"]["laggards"], [])


if __name__ == "__main__":
    unittest.main()
