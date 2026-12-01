from __future__ import annotations

import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.config import MomIndexConfig
from xiaoxie3.mom_index.eastmoney import EastmoneyGubaAdapter, GubaError, VerificationRequired, canonical_post_url, parse_datetime
from xiaoxie3.mom_index.metrics import aggregate_sources, behavior_indices, blend_scores, comment_weight, merge_thread
from xiaoxie3.mom_index.rules import analyze_text, behavior_weight, content_hash, near_text_key, strip_html
from xiaoxie3.mom_index.service import MomIndexService, _quiet_hours, _source_gap_seconds, _source_next_recovery_at, _source_recovery_due, _topic_gap_seconds
from xiaoxie3.mom_index.store import MomIndexStore
from xiaoxie3.scheduler import _interval_slot, _weekday_allowed
from xiaoxie3.task_center import list_tasks


class _NoLlm:
    def configured(self) -> bool:
        return False


class _CommentAdapter(EastmoneyGubaAdapter):
    def __init__(self) -> None:
        super().__init__(min_interval_seconds=0)

    def _post_json(self, url, data, referer, scope="default"):  # type: ignore[override]
        rows = [
            {
                "reply_id": f"r{data['p']}-{index}",
                "reply_text": "第一次买，现在能买吗？",
                "reply_publish_time": "2026-08-18 10:00:00",
                "child_replys": [],
            }
            for index in range(50)
        ]
        return {"rc": 1, "re": rows, "reply_total_count": 1200}


class _BoardProvider:
    def board_list(self, category, ttl_seconds=900):  # type: ignore[no-untyped-def]
        if category != "concept":
            return ([], "东方财富板块列表", False, 0, {})
        return ([{"f12": "BK1036", "f14": "半导体", "f3": 1.2, "f6": 1000000}], "东方财富板块列表", False, 0, {})

    def board_constituents(self, board_code, ttl_seconds=900):  # type: ignore[no-untyped-def]
        rows = [
            {"f12": "600002", "f14": "样本二", "f3": 2.0, "f6": 2000000},
            {"f12": "600001", "f14": "样本一", "f3": 1.0, "f6": 1000000},
            {"f12": "000003", "f14": "异常成交额", "f3": "-", "f6": "-"},
        ]
        return (rows, "东方财富板块成分", False, 0, {})


class _CollectAdapter:
    def __init__(self) -> None:
        self.events = []
        self.post_requests = []
        self.detail_types = []
        self.comment_types = []

    def fetch_posts(self, source_code, pages=1, page_size=20):  # type: ignore[no-untyped-def]
        self.events.append(("posts", source_code))
        self.post_requests.append((source_code, pages, page_size))
        return [
            {
                "post_id": f"post-{source_code}",
                "post_title": "列表标题" if source_code != "600001" else "",
                "post_publish_time": "2026-08-18 10:00:00",
                "post_click_count": 10,
                "post_comment_count": 0,
                "user_nickname": "股友A1234",
                "post_type": 20,
            }
        ]

    def fetch_post_detail(self, post_id, post_type=0, source_code=""):  # type: ignore[no-untyped-def]
        self.events.append(("detail", source_code))
        self.detail_types.append(post_type)
        if post_id.endswith("600002"):
            raise GubaError("正文详情暂时不可用")
        return {
            "post_id": post_id,
            "post_title": "完整标题" if post_id.endswith("bk0910") else "",
            "content_text": "第一次买，现在能买吗？",
            "post_type": 20,
            "post_publish_time": "2026-08-18 10:00:00",
            "post_user": {"user_nickname": "股友A1234"},
        }

    def fetch_comments(self, post_id, post_type=0, limit=1000, source_code=""):  # type: ignore[no-untyped-def]
        self.events.append(("comments", source_code))
        self.comment_types.append(post_type)
        return {"comments": [], "expected": 0, "truncated": False}


class _MixedListAdapter(EastmoneyGubaAdapter):
    def __init__(self) -> None:
        super().__init__(min_interval_seconds=0)

    def _post_json(self, url, data, referer, scope="default"):  # type: ignore[override]
        return {
            "rc": 1,
            "re": [
                {"post_id": "wrong", "stockbar_code": "600519", "post_publish_time": "2026-08-18 10:00:00"},
                {"post_id": "right", "stockbar_code": "BK0910", "post_publish_time": "2026-08-18 10:00:00"},
                {"post_id": "legacy", "post_publish_time": "2026-08-18 10:00:00"},
            ],
        }


class _PageFallbackAdapter(EastmoneyGubaAdapter):
    def __init__(self) -> None:
        super().__init__(min_interval_seconds=0)

    def _post_json(self, url, data, referer, scope="default"):  # type: ignore[override]
        raise GubaError("旧详情端点 HTTPError")


class MomIndexRuleTests(unittest.TestCase):
    def test_fixed_html_title_content_and_rule_signals(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "mom_index" / "post_detail.html"
        text = strip_html(fixture.read_text(encoding="utf-8"))
        self.assertIn("现在能买吗", text)
        result = analyze_text("现在能买吗？", "第一次买股票，已经梭哈了，明天会不会涨停？", "股友A12b34")
        self.assertGreaterEqual(result.newbie_score, 20)
        self.assertTrue(result.generic_username)
        self.assertGreater(result.greed_score, 0)
        self.assertGreater(result.buy_intent, 0)

    def test_spam_and_long_article_rules(self) -> None:
        self.assertTrue(analyze_text("内部名额", "加群领取开户链接", "股友1234").is_spam)
        self.assertEqual(behavior_weight(500), 1)
        self.assertAlmostEqual(behavior_weight(750), 0.5)
        self.assertEqual(behavior_weight(1000), 0)

    def test_comment_and_llm_weight_limits(self) -> None:
        self.assertEqual(comment_weight(0), 0)
        self.assertLess(comment_weight(10), 0.3)
        self.assertAlmostEqual(comment_weight(100), 0.3)
        post = {"newbie_score": 20, "greed_score": 20, "fear_score": 0, "buy_intent": 20, "sell_intent": 0}
        comments = [{**post, "newbie_score": 100, "behavior_weight": 1, "is_spam": False} for _ in range(100)]
        merged = merge_thread(post, comments)
        self.assertAlmostEqual(merged["newbie_score"], 44, places=1)
        blended = blend_scores(post, {**post, "newbie_score": 100, "confidence": 0.8})
        self.assertEqual(blended["newbie_score"], 68)
        degraded = blend_scores(post, {**post, "newbie_score": 100, "confidence": 0.6})
        self.assertEqual(degraded["newbie_score"], 20)

    def test_comment_cap_and_canonical_url(self) -> None:
        result = _CommentAdapter().fetch_comments("1756549594", limit=50)
        self.assertEqual(len(result["comments"]), 50)
        self.assertTrue(result["truncated"])
        self.assertEqual(canonical_post_url("600519", "1756549594"), "https://guba.eastmoney.com/news,600519,1756549594.html")
        self.assertEqual(parse_datetime("2026-08-18 10:00:00").year, 2026)

    def test_eastmoney_adapter_uses_source_scope_cooldown_after_verification(self) -> None:
        adapter = EastmoneyGubaAdapter(min_interval_seconds=0.8)
        original_cooldowns = dict(EastmoneyGubaAdapter._scope_cooldowns)
        try:
            self.assertGreaterEqual(adapter.min_interval_seconds, 0.8)
            EastmoneyGubaAdapter._scope_cooldowns["bk0910"] = time.monotonic() + 5
            with self.assertRaises(VerificationRequired):
                adapter._wait("bk0910")
            adapter._wait("600001")
        finally:
            EastmoneyGubaAdapter._scope_cooldowns = original_cooldowns

    def test_search_candidate_uses_constituent_preview_field(self) -> None:
        with patch(
            "xiaoxie3.mom_index.eastmoney.get_data_source_router",
            return_value=SimpleNamespace(eastmoney=_BoardProvider()),
        ):
            candidates = EastmoneyGubaAdapter(min_interval_seconds=0).search_boards("半导体")

        self.assertEqual(len(candidates), 1)
        self.assertIn("constituent_preview", candidates[0])
        self.assertNotIn("constituents", candidates[0])
        self.assertEqual([item["name"] for item in candidates[0]["constituent_preview"]], ["样本二", "样本一", "异常成交额"])

    def test_fetch_posts_excludes_rows_from_other_guba_sources(self) -> None:
        rows = _MixedListAdapter().fetch_posts("bk0910", page_size=20)
        self.assertEqual([row["post_id"] for row in rows], ["right", "legacy"])

    def test_post_detail_falls_back_to_canonical_eastmoney_page(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "mom_index" / "eastmoney_post.html"

        class _Response:
            def read(self):  # type: ignore[no-untyped-def]
                return fixture.read_bytes()

        with patch("xiaoxie3.mom_index.eastmoney.urllib.request.urlopen", return_value=_Response()):
            result = _PageFallbackAdapter().fetch_post_detail("1760000000", 20, "688825")

        self.assertEqual(result["post_title"], "东方财富测试标题")
        self.assertIn("第一次买，现在能买吗", result["content_text"])
        self.assertEqual(result["post_type"], 20)


class MomIndexEmptyTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = MomIndexStore(Path(self.temp.name) / "empty.duckdb")
        self.service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_empty_observation_tasks_return_successful_no_target_message(self) -> None:
        for result in (
            self.service.refresh_memberships(),
            self.service.collect(),
            self.service.process_llm_queue(),
        ):
            self.assertEqual(result["run_status"], "success")
            self.assertIn("无观察目标", result["details"][0]["message"])

        weekly = self.service.rollup_weekly("2026-08-17")
        self.assertEqual(weekly["data_status"], "empty")
        self.assertIn("无观察目标", weekly["warnings"])

        overall = self.service.refresh("all")
        self.assertEqual(overall["data_status"], "empty")
        self.assertIn("无观察目标", overall["warnings"])


class MomIndexStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = MomIndexStore(Path(self.temp.name) / "mom.duckdb")
        self.topic = self.store.save_topic("半导体", "BK0910", "半导体", ["芯片"])
        self.topic_id = str(self.topic["id"])
        members = [
            {"source_type": "board", "source_code": "bk0910", "source_name": "半导体", "source_rank": 0, "hot_score": 100},
            {"source_type": "stock", "source_code": "600001", "source_name": "样本一", "source_rank": 1, "hot_score": 90},
            {"source_type": "stock", "source_code": "600002", "source_name": "样本二", "source_rank": 2, "hot_score": 80},
        ]
        self.store.save_membership(self.topic_id, datetime.now().date().isoformat(), members)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _save_post(self, index: int, source_type: str, source_code: str, *, source_state: str = "production", long: bool = False) -> None:
        post_id = str(900000 + index)
        content = "我第一次买，现在能梭哈吗，明天会涨停吗？" if not long else "长" * 1000
        rule = analyze_text("现在能买吗？", content, f"股友A{index:04d}")
        source_id = f"{self.topic_id}:{source_type}:{source_code.lower()}"
        full_text = f"现在能买吗？ {content}"
        self.store.save_post(
            {
                "topic_id": self.topic_id, "source_id": source_id, "source_type": source_type, "source_code": source_code,
                "post_id": post_id, "post_type": 0, "title": "现在能买吗？", "content": content, "full_text": full_text,
                "normalized_url": canonical_post_url(source_code, post_id), "original_url": canonical_post_url(source_code, post_id),
                "author_hash": content_hash(f"author-{index}"), "generic_username": True,
                "published_at": datetime.now() - timedelta(minutes=index), "collected_at": datetime.now(), "reads": 100 + index,
                "replies": 10, "content_hash": content_hash(full_text), "near_text_key": near_text_key(f"{full_text}-{index}"),
                "is_spam": rule.is_spam, "behavior_weight": rule.behavior_weight, "comments_collected": 0,
                "comments_expected": 0, "comments_truncated": False, "source_state": source_state,
            }
        )
        self.store.save_rule_analysis("post", post_id, self.topic_id, rule.model_dump())

    def test_temporary_seed_produces_formal_snapshot_without_simulation(self) -> None:
        for index in range(24):
            source_type, source_code = (("board", "bk0910") if index < 8 else ("stock", "600001") if index < 16 else ("stock", "600002"))
            self._save_post(index, source_type, source_code)
        self._save_post(40, "board", "bk0910", long=True)
        self._save_post(41, "board", "bk0910", source_state="simulation")
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        payload = service.refresh_snapshots([self.topic_id])
        snapshot = payload["snapshots"][0]
        self.assertEqual(snapshot["data_status"], "ready")
        self.assertEqual(snapshot["sample_count"], 24)
        self.assertEqual(snapshot["raw_posts"], 25)
        self.assertEqual(snapshot["valid_board_sources"], 1)
        self.assertEqual(snapshot["valid_stock_sources"], 2)
        self.assertIsNotNone(snapshot["mom_index"])

    def test_weekly_rollup_serializes_snapshot_datetimes(self) -> None:
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        service.refresh_snapshots([self.topic_id])
        payload = service.rollup_weekly("2026-08-17", finalized=True)

        self.assertEqual(payload["sample_count"], 1)
        stored = self.store.weekly_snapshot(self.topic_id, "2026-08-17")
        self.assertIsNotNone(stored)
        self.assertEqual(stored["week_start"], "2026-08-17")
        self.assertIsInstance(stored.get("snapshot_at"), str)

    def test_author_plaintext_is_not_a_schema_column_and_soft_disable_restores(self) -> None:
        with self.store.connection() as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info('posts')").fetchall()}
        self.assertNotIn("username", columns)
        self.assertNotIn("author", columns)
        self.store.update_topic(self.topic_id, enabled=False)
        restored = self.store.save_topic("半导体", "BK0910", "半导体")
        self.assertEqual(str(restored["id"]), self.topic_id)
        self.assertTrue(restored["enabled"])

    def test_overview_keeps_paused_topic_for_resume_control(self) -> None:
        self.store.update_topic(self.topic_id, enabled=False)
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        item = service.overview()["items"][0]
        self.assertEqual(str(item["topic_id"]), self.topic_id)
        self.assertFalse(item["enabled"])
        self.assertEqual(item["stage"], "已暂停")

    def test_current_week_overview_prefers_latest_snapshot_over_weekly_cache(self) -> None:
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        base_payload = {
            "topic_id": self.topic_id,
            "topic_name": "半导体",
            "board_code": "BK0910",
            "method_version": "mom-index-v1.0.0",
            "data_status": "ready",
            "source_status": "ok",
            "baseline_state": "cold_start",
            "coverage": 1.0,
            "sample_count": 25,
            "llm_coverage": 0.0,
            "mom_index": 10.0,
            "buy_index": 0.0,
            "sell_index": 0.0,
            "greed_index": 0.0,
            "fear_index": 0.0,
            "discussion_heat": 40.0,
            "propagation_breadth": 40.0,
            "comment_resonance": 40.0,
            "acceleration": 40.0,
            "comprehensive_heat": 42.0,
            "summary": "实时快照",
            "warnings": [],
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.store.save_hourly_snapshot(self.topic_id, datetime.now(), base_payload)
        self.store.save_weekly_snapshot(
            self.topic_id,
            (datetime.now() - timedelta(days=datetime.now().weekday())).date().isoformat(),
            {**base_payload, "comprehensive_heat": 88.0, "summary": "旧周表快照"},
            finalized=False,
        )

        item = service.overview()["items"][0]
        self.assertEqual(item["comprehensive_heat"], 42.0)
        self.assertEqual(item["summary"], "实时快照")

    def test_topic_detail_exposes_stock_hot_members_separately(self) -> None:
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        detail = service.topic_detail(self.topic_id)
        self.assertEqual([row["source_type"] for row in detail["hot_members"]], ["stock", "stock"])
        self.assertEqual(len(detail["hot_members"]), 2)

    def test_weekly_trend_keeps_only_last_snapshot_per_week(self) -> None:
        service = MomIndexService(store=self.store, adapter=None, llm=_NoLlm())  # type: ignore[arg-type]
        history = [
            {"week_start": "2026-08-03", "snapshot_at": "2026-08-03T09:00:00", "comprehensive_heat": 20},
            {"week_start": "2026-08-03", "snapshot_at": "2026-08-07T15:00:00", "comprehensive_heat": 35},
            {"week_start": "2026-08-10", "snapshot_at": "2026-08-10T09:00:00", "comprehensive_heat": 40},
        ]
        with patch.object(self.store, "snapshot_history", return_value=history):
            trend = service._weekly_trend(self.topic_id, 8)
        self.assertEqual([row["week_start"] for row in trend], ["2026-08-03", "2026-08-10"])
        self.assertEqual(trend[0]["comprehensive_heat"], 35)

    def test_source_formula_and_sample_threshold(self) -> None:
        strong = behavior_indices([{"newbie_score": 80, "sentiment_extreme": 70, "buy_intent": 80, "sell_intent": 0, "greed_score": 80, "fear_score": 0, "behavior_weight": 1} for _ in range(10)])
        weak = behavior_indices([{"newbie_score": 20, "sentiment_extreme": 10, "buy_intent": 0, "sell_intent": 20, "greed_score": 0, "fear_score": 20, "behavior_weight": 1} for _ in range(10)])
        result = aggregate_sources({"board": strong, "s1": weak, "s2": weak}, {"board": "board", "s1": "stock", "s2": "stock"})
        self.assertTrue(result["source_ready"])
        self.assertTrue(result["sample_ready"])
        self.assertAlmostEqual(result["mom_index"], strong["mom_index"] * 0.4 + weak["mom_index"] * 0.6, places=1)

    def test_incomplete_posts_are_migrated_out_of_production_evidence(self) -> None:
        self._save_post(99, "board", "bk0910")
        with self.store.connection() as connection:
            connection.execute(
                "UPDATE posts SET title='', content='只有正文' WHERE topic_id=? AND post_id=?",
                [self.topic_id, "900099"],
            )
        MomIndexStore(self.store.path)
        with self.store.connection() as connection:
            state = connection.execute(
                "SELECT source_state FROM posts WHERE topic_id=? AND post_id=?",
                [self.topic_id, "900099"],
            ).fetchone()[0]
        self.assertEqual(state, "incomplete")
        self.assertEqual(self.store.list_evidence(self.topic_id), [])
        self.assertEqual(self.store.load_threads(self.topic_id, datetime.now() - timedelta(days=1), datetime.now() + timedelta(seconds=1)), [])

    def test_store_serializes_multiple_instances_for_one_database(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        def start_run(index: int) -> str:
            return MomIndexStore(self.store.path).start_run(f"test-{index}")

        with ThreadPoolExecutor(max_workers=4) as executor:
            run_ids = list(executor.map(start_run, range(8)))
        self.assertEqual(len(run_ids), 8)

    def test_comment_analysis_and_llm_queue_batch_writes(self) -> None:
        analysis = analyze_text("", "第一次买，现在能买吗？", "股友A1234").model_dump()
        comments = []
        analyses = []
        jobs = []
        for index in range(100):
            comment_id = f"batch-{index}"
            comments.append(
                {
                    "topic_id": self.topic_id,
                    "post_id": "batch-post",
                    "comment_id": comment_id,
                    "parent_comment_id": None,
                    "content": "第一次买，现在能买吗？",
                    "author_hash": content_hash(f"batch-author-{index}"),
                    "generic_username": True,
                    "published_at": datetime.now(),
                    "collected_at": datetime.now(),
                    "likes": 0,
                    "content_hash": content_hash(f"batch-comment-{index}"),
                    "is_spam": False,
                    "behavior_weight": 1,
                    "source_state": "production",
                }
            )
            analyses.append(("comment", comment_id, self.topic_id, analysis))
            jobs.append(("comment", comment_id, self.topic_id))
        self.store.save_comments_batch(comments)
        self.store.save_rule_analysis_batch(analyses)
        self.store.queue_llm_batch(jobs)
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM comments WHERE post_id='batch-post'").fetchone()[0], 100)
            self.assertEqual(connection.execute("SELECT count(*) FROM llm_jobs WHERE entity_type='comment'").fetchone()[0], 100)

    def test_list_comments_paginates_all_production_comments(self) -> None:
        self._save_post(120, "stock", "600001")
        analysis = analyze_text("", "第一次买，现在能买吗？", "股友A1234").model_dump()
        comments = []
        analyses = []
        for index in range(35):
            comment_id = f"page-{index:02d}"
            comments.append({
                "topic_id": self.topic_id, "post_id": "900120", "comment_id": comment_id,
                "parent_comment_id": None, "content": f"评论 {index}",
                "author_hash": content_hash(f"page-author-{index}"), "generic_username": True,
                "published_at": datetime.now() - timedelta(minutes=index), "collected_at": datetime.now(),
                "likes": index, "content_hash": content_hash(f"page-comment-{index}"),
                "is_spam": False, "behavior_weight": 1, "source_state": "production",
            })
            analyses.append(("comment", comment_id, self.topic_id, analysis))
        self.store.save_comments_batch(comments)
        self.store.save_rule_analysis_batch(analyses)

        first = self.store.list_comments(self.topic_id, limit=30, offset=0)
        second = self.store.list_comments(self.topic_id, limit=30, offset=30)
        self.assertEqual(first["total"], 35)
        self.assertEqual(len(first["items"]), 30)
        self.assertEqual(len(second["items"]), 5)
        self.assertEqual(first["items"][0]["comment_id"], "page-00")
        self.assertEqual(second["items"][-1]["comment_id"], "page-34")

    def test_new_run_recovers_stale_running_record(self) -> None:
        stale_id = self.store.start_run("hourly_collect")
        with self.store.connection() as connection:
            connection.execute(
                "UPDATE collection_runs SET started_at=? WHERE id=?",
                [datetime.now() - timedelta(minutes=51), stale_id],
            )
        self.store.start_run("hourly_collect")
        runs = {row["id"]: row for row in self.store.list_runs()}
        self.assertEqual(runs[stale_id]["status"], "failed")
        self.assertIn("进程中断或超时", runs[stale_id]["error"])

    def test_manual_membership_refresh_resets_validation_block(self) -> None:
        source_id = f"{self.topic_id}:board:bk0910"
        self.store.update_source_state(
            self.topic_id,
            source_id,
            "bk0910",
            "board",
            ok=False,
            error="东方财富要求身份核实，已停止该来源采集",
            validation_blocked=True,
        )
        self.store.reset_validation_blocks(self.topic_id)
        state = self.store.source_states(self.topic_id)[0]
        self.assertEqual(state["status"], "failed")
        self.assertFalse(state["validation_blocked"])


class MomIndexCollectionQualityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = MomIndexStore(Path(self.temp.name) / "collect.duckdb")
        topic = self.store.save_topic("半导体", "BK0910", "半导体")
        self.topic_id = str(topic["id"])
        self.store.save_membership(
            self.topic_id,
            datetime.now().date().isoformat(),
            [
                {"source_type": "board", "source_code": "bk0910", "source_name": "半导体", "source_rank": 0, "hot_score": 100},
                {"source_type": "stock", "source_code": "600001", "source_name": "样本一", "source_rank": 1, "hot_score": 90},
                {"source_type": "stock", "source_code": "600002", "source_name": "样本二", "source_rank": 2, "hot_score": 80},
            ],
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_collection_rejects_titleless_evidence_and_reports_partial_sources(self) -> None:
        adapter = _CollectAdapter()
        service = MomIndexService(store=self.store, adapter=adapter, llm=_NoLlm())  # type: ignore[arg-type]
        result = service.collect([self.topic_id])

        self.assertEqual(result["run_status"], "partial")
        detail = result["details"][0]
        statuses = {item["source_code"]: item["status"] for item in detail["sources"]}
        self.assertEqual(statuses["bk0910"], "success")
        self.assertEqual(statuses["600001"], "partial")
        self.assertEqual(statuses["600002"], "partial")
        self.assertEqual(detail["sources"][1]["incomplete_posts"], 1)
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM posts").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM posts WHERE trim(title)='' OR trim(content)='' ").fetchone()[0], 0)
        evidence = self.store.list_evidence(self.topic_id)
        self.assertEqual(len(evidence), 1)
        self.assertTrue(evidence[0]["title"])
        self.assertTrue(evidence[0]["content"])
        source_states = {row["source_code"]: row["status"] for row in self.store.source_states(self.topic_id)}
        self.assertEqual(source_states["600001"], "partial")
        self.assertEqual(source_states["600002"], "partial")
        self.assertEqual(adapter.detail_types, [20, 20, 20])

    def test_validation_blocked_sources_are_not_requested_again(self) -> None:
        for source_type, source_code in (("board", "bk0910"), ("stock", "600001"), ("stock", "600002")):
            source_id = f"{self.topic_id}:{source_type}:{source_code.lower()}"
            self.store.update_source_state(
                self.topic_id,
                source_id,
                source_code,
                source_type,
                ok=False,
                error="东方财富要求身份核实，已停止该来源采集",
                validation_blocked=True,
            )
        adapter = _CollectAdapter()
        result = MomIndexService(store=self.store, adapter=adapter, llm=_NoLlm()).collect([self.topic_id])  # type: ignore[arg-type]
        self.assertEqual(result["run_status"], "failed")
        self.assertEqual(adapter.detail_types, [])
        self.assertTrue(all(item["status"] == "blocked" for item in result["details"][0]["sources"]))

    def test_due_blocked_source_uses_light_recovery_probe_only(self) -> None:
        source_id = f"{self.topic_id}:board:bk0910"
        self.store.update_source_state(
            self.topic_id,
            source_id,
            "bk0910",
            "board",
            ok=False,
            error="东方财富要求身份核实，已停止该来源采集",
            validation_blocked=True,
        )
        with self.store.connection() as connection:
            connection.execute(
                "UPDATE source_states SET last_attempt_at=?, consecutive_failures=1 WHERE topic_id=? AND source_id=?",
                [datetime.now() - timedelta(minutes=120), self.topic_id, source_id],
            )
        adapter = _CollectAdapter()
        config = MomIndexConfig(
            auto_recovery_cooldown_minutes=60,
            auto_recovery_max_sources_per_topic=1,
            recovery_probe_only=True,
            recovery_probe_page_size=3,
        )
        with patch("xiaoxie3.mom_index.service.get_settings", return_value=SimpleNamespace(mom_index=config)):
            result = MomIndexService(store=self.store, adapter=adapter, llm=_NoLlm()).collect([self.topic_id])  # type: ignore[arg-type]

        probe = result["details"][0]["sources"][0]
        self.assertEqual(probe["source_code"], "bk0910")
        self.assertEqual(probe["recovery"], "probe_ok")
        self.assertEqual(adapter.post_requests[0], ("bk0910", 1, 3))
        self.assertNotIn(("detail", "bk0910"), adapter.events)
        state = {row["source_code"]: row for row in self.store.source_states(self.topic_id)}["bk0910"]
        self.assertFalse(state["validation_blocked"])
        self.assertEqual(state["status"], "partial")

    def test_quiet_hours_collect_does_not_request_eastmoney(self) -> None:
        adapter = _CollectAdapter()
        with patch("xiaoxie3.mom_index.service._quiet_hours", return_value=True):
            result = MomIndexService(store=self.store, adapter=adapter, llm=_NoLlm()).collect([self.topic_id])  # type: ignore[arg-type]

        self.assertEqual(result["run_status"], "success")
        self.assertEqual(result["details"][0]["message"], "夜间静默期，未执行东方财富采集")
        self.assertEqual(adapter.events, [])

    def test_one_blocked_source_does_not_stop_other_sources(self) -> None:
        for source_type, source_code in (("board", "bk0910"), ("stock", "600001"), ("stock", "600002")):
            source_id = f"{self.topic_id}:{source_type}:{source_code.lower()}"
            self.store.update_source_state(
                self.topic_id,
                source_id,
                source_code,
                source_type,
                ok=False,
                error="东方财富要求身份核实，已停止该来源采集",
                validation_blocked=True if source_code == "bk0910" else False,
            )
        adapter = _CollectAdapter()
        result = MomIndexService(store=self.store, adapter=adapter, llm=_NoLlm()).collect([self.topic_id])  # type: ignore[arg-type]
        detail = result["details"][0]
        statuses = {item["source_code"]: item["status"] for item in detail["sources"]}
        self.assertEqual(statuses["bk0910"], "blocked")
        self.assertIn(statuses["600001"], {"success", "partial"})
        self.assertIn(statuses["600002"], {"success", "partial"})
        self.assertGreaterEqual(len(adapter.detail_types), 1)


class MomIndexScheduleTests(unittest.TestCase):
    def test_daily_slots_and_weekly_monday(self) -> None:
        tasks = {task.id: task for task in list_tasks() if task.id.startswith("mom-index")}
        membership = tasks["mom-index-membership-daily"]
        self.assertEqual(membership.schedule_time, "07:01")
        collect = tasks["mom-index-hourly-collect"]
        self.assertEqual(collect.schedule_time, "07:05")
        self.assertEqual(collect.active_window, "07:05-21:05")
        self.assertIsNone(_interval_slot(collect, datetime(2026, 8, 16, 6, 5)))
        self.assertIsNotNone(_interval_slot(collect, datetime(2026, 8, 16, 7, 5)))
        self.assertIsNotNone(_interval_slot(collect, datetime(2026, 8, 16, 21, 5)))
        self.assertIsNone(_interval_slot(collect, datetime(2026, 8, 16, 22, 5)))
        weekly = tasks["mom-index-weekly-rollup"]
        self.assertTrue(_weekday_allowed(weekly, datetime(2026, 8, 17, 0, 30)))
        self.assertFalse(_weekday_allowed(weekly, datetime(2026, 8, 18, 0, 30)))
        self.assertFalse(collect.trading_days_only)
        self.assertEqual(collect.timeout_minutes, 50)


class MomIndexPacingTests(unittest.TestCase):
    def test_quiet_hours_and_dynamic_chain_pacing(self) -> None:
        self.assertTrue(_quiet_hours(datetime(2026, 8, 18, 22, 0)))
        self.assertTrue(_quiet_hours(datetime(2026, 8, 18, 6, 59)))
        self.assertFalse(_quiet_hours(datetime(2026, 8, 18, 9, 0)))
        self.assertLess(_topic_gap_seconds(1), _topic_gap_seconds(8))
        self.assertLess(_source_gap_seconds(1, 3), _source_gap_seconds(8, 6))

    def test_pacing_can_be_configured(self) -> None:
        config = MomIndexConfig(
            quiet_hours_enabled=False,
            topic_gap_base_seconds=1.0,
            topic_gap_per_topic_seconds=0.5,
            topic_gap_max_seconds=10.0,
            source_gap_base_seconds=0.5,
            source_gap_per_topic_seconds=0.2,
            source_gap_per_source_seconds=0.1,
            source_gap_max_seconds=10.0,
        )
        self.assertFalse(_quiet_hours(datetime(2026, 8, 18, 23, 0), config))
        self.assertEqual(_topic_gap_seconds(4, config), 3.0)
        self.assertEqual(_source_gap_seconds(2, 5, config), 1.4)

    def test_blocked_source_auto_recovery_is_cooldown_limited(self) -> None:
        config = MomIndexConfig(
            auto_recovery_enabled=True,
            auto_recovery_cooldown_minutes=180,
            auto_recovery_max_sources_per_topic=1,
        )
        old_state = {"last_attempt_at": datetime(2026, 8, 18, 8, 0)}
        fresh_state = {"last_attempt_at": datetime(2026, 8, 18, 10, 30)}

        self.assertTrue(_source_recovery_due(old_state, 0, config, datetime(2026, 8, 18, 12, 0)))
        self.assertFalse(_source_recovery_due(fresh_state, 0, config, datetime(2026, 8, 18, 12, 0)))
        self.assertFalse(_source_recovery_due(old_state, 1, config, datetime(2026, 8, 18, 12, 0)))

    def test_recovery_cooldown_expands_after_repeated_validation_failures(self) -> None:
        config = MomIndexConfig(
            auto_recovery_enabled=True,
            auto_recovery_cooldown_minutes=60,
            auto_recovery_max_cooldown_minutes=360,
            auto_recovery_max_sources_per_topic=1,
        )
        state = {"last_attempt_at": datetime(2026, 8, 18, 8, 0), "consecutive_failures": 4}

        self.assertFalse(_source_recovery_due(state, 0, config, datetime(2026, 8, 18, 12, 0)))
        self.assertTrue(_source_recovery_due(state, 0, config, datetime(2026, 8, 18, 14, 0)))

    def test_next_recovery_at_reports_expanded_cooldown(self) -> None:
        config = MomIndexConfig(
            auto_recovery_enabled=True,
            auto_recovery_cooldown_minutes=60,
            auto_recovery_max_cooldown_minutes=360,
        )
        state = {"validation_blocked": True, "last_attempt_at": datetime(2026, 8, 18, 8, 0), "consecutive_failures": 4}

        self.assertEqual(_source_next_recovery_at(state, config), "2026-08-18T14:00:00")


if __name__ == "__main__":
    unittest.main()
