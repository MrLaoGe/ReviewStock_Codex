from __future__ import annotations

import sys
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3 import capital_flow, capital_flow_history  # noqa: E402
from xiaoxie3.database import Base  # noqa: E402
from xiaoxie3.data_sources.cache import DataSourceCache  # noqa: E402
from xiaoxie3.data_sources.models import DataResult, DataSourceMetadata  # noqa: E402
from xiaoxie3.data_sources.providers.eastmoney import EastmoneyProvider  # noqa: E402
from xiaoxie3.contracts import CapitalFlowLatestResponse, CapitalFlowSettingsResponse, CapitalFlowStockResponse  # noqa: E402
from xiaoxie3.industry_classification import normalize_capital_flow_rows, normalize_industry_rows  # noqa: E402


def sample_rows(category: str, source_time: str, offset: float = 0.0) -> list[dict]:
    rows = []
    for index in range(24):
        rows.append(
            {
                "category": category,
                "code": f"BK{index:04d}",
                "name": f"{category}-{index}",
                "change_pct": float(index),
                "main_net_inflow": (12 - index) * 100000000.0 + offset,
                "main_net_inflow_pct": float(index) / 10,
                "super_large_net_inflow": 0.0,
                "super_large_net_inflow_pct": 0.0,
                "large_net_inflow": 0.0,
                "large_net_inflow_pct": 0.0,
                "medium_net_inflow": 0.0,
                "medium_net_inflow_pct": 0.0,
                "small_net_inflow": 0.0,
                "small_net_inflow_pct": 0.0,
                "leading_stock": "样例股",
                "leading_stock_code": "000001",
                "source_updated_at": source_time,
            }
        )
    return rows


class IndustryClassificationTests(unittest.TestCase):
    def test_source_parent_amount_is_authoritative_and_children_are_removed(self) -> None:
        rows = [
            {"category": "industry", "code": "BK1201", "name": "电子", "main_net_inflow": 100.0},
            {"category": "industry", "code": "BK1036", "name": "半导体", "main_net_inflow": 900.0},
            {"category": "industry", "code": "BK0459", "name": "元件", "main_net_inflow": 800.0},
            {"category": "industry", "code": "BK0437", "name": "煤炭", "main_net_inflow": -20.0},
        ]

        normalized = normalize_industry_rows(rows)
        by_name = {row["name"]: row for row in normalized}

        self.assertEqual(by_name["电子"]["main_net_inflow"], 100.0)
        self.assertEqual(by_name["电子"]["aggregation_method"], "source_parent")
        self.assertEqual(by_name["电子"]["component_names"], ["半导体", "元件"])
        self.assertNotIn("半导体", by_name)
        self.assertNotIn("元件", by_name)
        self.assertEqual(by_name["煤炭"]["aggregation_method"], "source_direct")

    def test_complete_children_are_summed_only_when_parent_is_missing(self) -> None:
        children = ("半导体", "元件", "光学光电子", "消费电子", "其他电子II", "电子化学品Ⅱ")
        rows = [
            {
                "category": "industry",
                "code": f"BK{index:04d}",
                "name": name,
                "change_pct": float(index),
                "main_net_inflow": float(index),
                "main_net_inflow_pct": float(index),
                "super_large_net_inflow": float(index * 2),
                "large_net_inflow": float(index * 3),
                "medium_net_inflow": float(index * 4),
                "small_net_inflow": float(index * 5),
                "source_updated_at": f"2026-07-27T10:00:0{index}",
            }
            for index, name in enumerate(children, start=1)
        ]

        normalized = normalize_industry_rows(rows)

        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]["name"], "电子")
        self.assertEqual(normalized[0]["aggregation_method"], "child_sum")
        self.assertEqual(normalized[0]["main_net_inflow"], 21.0)
        self.assertEqual(normalized[0]["super_large_net_inflow"], 42.0)
        self.assertIsNone(normalized[0]["change_pct"])
        self.assertIsNone(normalized[0]["main_net_inflow_pct"])

    def test_bank_alias_keeps_amount_and_concepts_are_not_grouped(self) -> None:
        industry = normalize_industry_rows(
            [{"category": "industry", "code": "BK0475", "name": "银行II", "main_net_inflow": -30.0}]
        )
        concepts = normalize_capital_flow_rows(
            "concept",
            [{"category": "concept", "code": "BK9999", "name": "半导体概念", "main_net_inflow": 50.0}],
        )

        self.assertEqual(industry[0]["name"], "银行")
        self.assertEqual(industry[0]["main_net_inflow"], -30.0)
        self.assertEqual(concepts[0]["name"], "半导体概念")
        self.assertEqual(concepts[0]["classification_level"], "concept")

    def test_industry_ignores_unclassified_eastmoney_child_boards(self) -> None:
        rows = [
            {"name": "印刷电路板", "main_net_inflow": 220.0},
            {"name": "传媒", "main_net_inflow": 130.0},
            {"name": "煤炭开采", "main_net_inflow": 90.0},
            {"name": "石油石化", "main_net_inflow": 80.0},
            {"name": "石油行业", "main_net_inflow": 80.0},
        ]

        normalized = normalize_capital_flow_rows("industry", rows)

        self.assertEqual([row["name"] for row in normalized], ["传媒", "石油石化"])
        self.assertTrue(all(row["classification_level"] == "level1" for row in normalized))

class CapitalFlowStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine, expire_on_commit=False, future=True)
        self.session_patch = patch.object(capital_flow, "get_session", self.Session)
        self.session_patch.start()
        self.history_session_patch = patch.object(capital_flow_history, "get_session", self.Session)
        self.history_session_patch.start()

    def tearDown(self) -> None:
        self.history_session_patch.stop()
        self.session_patch.stop()

    def test_flow_freshness_rejects_opening_cache_and_missing_time(self) -> None:
        rows = [
            {"source_updated_at": "2026-10-12T09:30:55"},
            {"source_updated_at": "2026-10-12T10:00:00"},
            {"source_updated_at": "2026-10-09T10:00:00"},
            {},
        ]
        self.assertEqual(capital_flow._fresh_flow_rows(rows, datetime(2026, 10, 12, 10, 1)), [rows[1]])

    def test_stale_stock_cache_does_not_override_fresh_board_flow(self) -> None:
        from unittest.mock import Mock

        now = datetime(2026, 7, 21, 10, 5)
        fresh = sample_rows("industry", now.isoformat())
        fresh[0]["name"] = "电子"
        result = DataResult(data_id="sector_capital_flow", status="可用", source="新鲜板块源",
                            data={"industry": fresh}, metadata=DataSourceMetadata())
        router = Mock()
        router.get.return_value = result
        router.eastmoney.capital_flow.return_value = (
            sample_rows("industry", "2026-07-21T09:30:00"), "旧全A缓存", True, 2100, {}
        )
        with patch.object(capital_flow, "get_data_source_router", return_value=router), \
             patch.object(capital_flow, "aggregate_realtime_stock_flows", return_value={"industry": [], "subindustry": []}) as aggregate:
            collected = capital_flow.collect_capital_flow(force=True, now=now)
        aggregate.assert_called_once_with([])
        self.assertTrue(collected["saved"])
        response = capital_flow.latest_capital_flow("industry", "2026-07-21")
        self.assertEqual(response.source, "新鲜板块源")
        self.assertEqual(response.source_updated_at, now)

    def test_mixed_age_boards_do_not_save_shrunken_snapshot_or_report_success(self) -> None:
        from unittest.mock import Mock

        moment = datetime(2026, 7, 21, 10, 5)
        rows = [
            {"code": "BK1201", "name": "电子", "main_net_inflow": 100.0, "source_updated_at": moment.isoformat()},
            {"code": "BK0437", "name": "煤炭", "main_net_inflow": 200.0, "source_updated_at": "2026-07-21T10:01:59"},
        ]
        capital_flow._save_category_snapshot("industry", [dict(row, source_updated_at="2026-07-21T10:01:59") for row in rows],
            captured_at=datetime(2026, 7, 21, 10, 2), source="完整旧快照", status="可用", is_fallback=True, warning="")
        router = Mock()
        router.get.return_value = DataResult(data_id="sector_capital_flow", status="部分可用", source="混合缓存", data={"industry": rows}, metadata=DataSourceMetadata())
        router.eastmoney.capital_flow.return_value = ([], "不可用", False, None, {})
        with patch.object(capital_flow, "get_data_source_router", return_value=router), \
             patch.object(capital_flow, "aggregate_realtime_stock_flows", return_value={"industry": [], "subindustry": []}), \
             patch.object(capital_flow, "board_definitions", return_value={}):
            collected = capital_flow.collect_capital_flow(force=True, now=moment)
        self.assertFalse(collected["ok"])
        self.assertEqual(collected["saved"], [])
        self.assertEqual(collected["status"], "过期")
        response = capital_flow.latest_capital_flow("industry", "2026-07-21")
        self.assertEqual(response.source, "完整旧快照")
        self.assertEqual(len(response.rows), 2)

    def test_same_day_old_snapshot_is_marked_expired_during_session(self) -> None:
        from unittest.mock import Mock

        old = datetime(2026, 7, 21, 9, 30)
        capital_flow._save_category_snapshot("industry", sample_rows("industry", old.isoformat()),
            captured_at=old, source="测试源", status="可用", is_fallback=False, warning="")
        with patch.object(capital_flow, "datetime", wraps=datetime) as clock, \
             patch.object(capital_flow, "is_trading_session", return_value=True):
            clock.now.return_value = datetime(2026, 7, 21, 10, 5)
            response = capital_flow.latest_capital_flow("industry", "2026-07-21")
        self.assertEqual(response.status, "过期")
        self.assertEqual(response.source_updated_at, old)

    def test_same_payload_is_saved_once_and_cross_day_payload_is_rejected(self) -> None:
        now = datetime(2026, 7, 21, 10, 0)
        rows = sample_rows("industry", "2026-07-21T09:59:50")
        first, _message = capital_flow._save_category_snapshot("industry", rows, captured_at=now, source="测试源", status="可用", is_fallback=True, warning="")
        duplicate, message = capital_flow._save_category_snapshot("industry", rows, captured_at=now, source="测试源", status="可用", is_fallback=True, warning="")
        cross_day, cross_day_message = capital_flow._save_category_snapshot("industry", sample_rows("industry", "2026-07-20T15:00:00", 1), captured_at=now, source="测试源", status="可用", is_fallback=True, warning="")

        self.assertTrue(first)
        self.assertFalse(duplicate)
        self.assertEqual(message, "数据未变化")
        self.assertFalse(cross_day)
        self.assertIn("未写入当日历史", cross_day_message)

    def test_same_amount_with_new_source_time_is_saved_as_heartbeat(self) -> None:
        first_rows = sample_rows("industry", "2026-07-21T10:00:00")
        second_rows = sample_rows("industry", "2026-07-21T10:00:30")

        first, _first_message = capital_flow._save_category_snapshot(
            "industry",
            first_rows,
            captured_at=datetime(2026, 7, 21, 10, 0),
            source="测试源",
            status="可用",
            is_fallback=False,
            warning="",
        )
        second, _second_message = capital_flow._save_category_snapshot(
            "industry",
            second_rows,
            captured_at=datetime(2026, 7, 21, 10, 0, 30),
            source="测试源",
            status="可用",
            is_fallback=False,
            warning="",
        )

        history = capital_flow.capital_flow_history("2026-07-21", "industry")

        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(len(history.snapshot_times), 2)

    def test_stale_cache_is_not_marked_as_successful_collection(self) -> None:
        result = DataResult(
            data_id="sector_capital_flow",
            status="过期",
            source="东方财富板块资金流缓存",
            message="实时源不可用，返回缓存。",
            data={"industry": sample_rows("industry", "2026-07-21T10:00:00"), "concept": sample_rows("concept", "2026-07-21T10:00:00")},
            metadata=DataSourceMetadata(cache_hit=True, cache_age_seconds=360, is_fallback=True),
        )

        with patch.object(capital_flow, "get_data_source_router") as router_factory:
            router_factory.return_value.get.return_value = result
            collected = capital_flow.collect_capital_flow(force=True, now=datetime(2026, 7, 21, 10, 5))

        self.assertFalse(collected["ok"])
        self.assertEqual(collected["status"], "过期")
        self.assertEqual(capital_flow.capital_flow_settings().collector_status, "警告")
        self.assertEqual(capital_flow.list_capital_flow_dates(), [])

    def test_history_defaults_to_twenty_board_lines_and_snapshot_lookup(self) -> None:
        first_rows = sample_rows("concept", "2026-07-21T10:00:00")
        second_rows = sample_rows("concept", "2026-07-21T10:00:30", 123.0)
        capital_flow._save_category_snapshot("concept", first_rows, captured_at=datetime(2026, 7, 21, 10, 0), source="测试源", status="可用", is_fallback=True, warning="")
        capital_flow._save_category_snapshot("concept", second_rows, captured_at=datetime(2026, 7, 21, 10, 0, 30), source="测试源", status="可用", is_fallback=True, warning="")

        history = capital_flow.capital_flow_history("2026-07-21", "concept")
        snapshot = capital_flow.capital_flow_snapshot("2026-07-21", "concept", "10:00:20")

        self.assertEqual(len(history.selected_codes), 20)
        self.assertEqual(len(history.series), 20)
        self.assertEqual(len(history.snapshot_times), 2)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.captured_at, datetime(2026, 7, 21, 10, 0))

    def test_dates_are_unique_and_descending_across_categories(self) -> None:
        for day, category in (
            ("2026-07-19", "industry"),
            ("2026-07-21", "industry"),
            ("2026-07-21", "subindustry"),
            ("2026-07-20", "industry"),
        ):
            moment = datetime.fromisoformat(f"{day}T10:00:00")
            capital_flow._save_category_snapshot(category, sample_rows(category, moment.isoformat(), float(moment.day)), captured_at=moment, source="测试源", status="可用", is_fallback=True, warning="")

        self.assertEqual(capital_flow.list_capital_flow_dates(), ["2026-07-21", "2026-07-20", "2026-07-19"])

    def test_lunch_snapshot_uses_latest_before_target_without_pulling_forward(self) -> None:
        morning = datetime(2026, 7, 21, 11, 30)
        afternoon = datetime(2026, 7, 21, 13, 0)
        capital_flow._save_category_snapshot("industry", sample_rows("industry", morning.isoformat(), 1.0), captured_at=morning, source="测试源", status="可用", is_fallback=True, warning="")
        capital_flow._save_category_snapshot("industry", sample_rows("industry", afternoon.isoformat(), 2.0), captured_at=afternoon, source="测试源", status="可用", is_fallback=True, warning="")

        lunch_snapshot = capital_flow.capital_flow_snapshot("2026-07-21", "industry", "12:30")
        afternoon_snapshot = capital_flow.capital_flow_snapshot("2026-07-21", "industry", "13:00")

        self.assertIsNotNone(lunch_snapshot)
        self.assertEqual(lunch_snapshot.captured_at, morning)
        self.assertIsNotNone(afternoon_snapshot)
        self.assertEqual(afternoon_snapshot.captured_at, afternoon)

    def test_industry_history_rejects_legacy_child_board_selection(self) -> None:
        source_time = "2026-07-21T10:00:00"
        rows = [
            {"category": "industry", "code": "BK1201", "name": "电子", "main_net_inflow": 100.0, "source_updated_at": source_time},
            {"category": "industry", "code": "BK1036", "name": "半导体", "main_net_inflow": 90.0, "source_updated_at": source_time},
            {"category": "industry", "code": "BK0437", "name": "煤炭", "main_net_inflow": -20.0, "source_updated_at": source_time},
        ]
        capital_flow._save_category_snapshot("industry", rows, captured_at=datetime(2026, 7, 21, 10, 0), source="测试源", status="可用", is_fallback=True, warning="")

        history = capital_flow.capital_flow_history("2026-07-21", "industry", ["BK1036", "BK1201"])

        self.assertEqual(history.selected_codes, ["BK1201"])
        self.assertEqual([series.code for series in history.series], ["BK1201"])

    def test_synthetic_level_one_history_sums_complete_children_per_snapshot(self) -> None:
        child_names = ("半导体", "元件", "光学光电子", "消费电子", "其他电子Ⅱ", "电子化学品Ⅱ")
        for second, offset in ((0, 0.0), (30, 10.0)):
            moment = datetime(2026, 7, 21, 10, 0, second)
            rows = [
                {
                    "category": "industry",
                    "code": f"BK{index:04d}",
                    "name": name,
                    "main_net_inflow": float(index) + offset,
                    "source_updated_at": moment.isoformat(),
                }
                for index, name in enumerate(child_names, start=1)
            ]
            capital_flow._save_category_snapshot("industry", rows, captured_at=moment, source="测试源", status="可用", is_fallback=True, warning="")

        history = capital_flow.capital_flow_history("2026-07-21", "industry", ["L1:电子"])

        self.assertEqual(history.selected_codes, ["L1:电子"])
        self.assertEqual([point.value for point in history.series[0].points], [21.0, 81.0])

    def test_subindustry_history_matches_normalized_codes_per_snapshot(self) -> None:
        moment = datetime(2026, 7, 21, 10, 0)
        rows = [
            {
                "category": "industry",
                "code": "BK1234",
                "name": "电子化学品",
                "main_net_inflow": 12.0,
                "source_updated_at": moment.isoformat(),
            },
            {
                "category": "industry",
                "code": "BK5678",
                "name": "光伏设备",
                "main_net_inflow": 8.0,
                "source_updated_at": moment.isoformat(),
            },
        ]
        capital_flow._save_category_snapshot(
            "industry",
            rows,
            captured_at=moment,
            source="测试源",
            status="可用",
            is_fallback=True,
            warning="",
        )

        history = capital_flow.capital_flow_history("2026-07-21", "subindustry")

        self.assertEqual(history.selected_codes[:2], ["BK1234", "BK5678"])
        self.assertEqual([point.value for point in history.series[0].points], [12.0])

    def test_subindustry_history_prefers_subindustry_snapshots(self) -> None:
        moment = datetime(2026, 7, 21, 10, 0)
        capital_flow._save_category_snapshot(
            "industry",
            [
                {
                    "category": "industry",
                    "code": "BK_PARENT",
                    "name": "电子化学品",
                    "main_net_inflow": 12.0,
                    "source_updated_at": moment.isoformat(),
                }
            ],
            captured_at=moment,
            source="测试源",
            status="可用",
            is_fallback=True,
            warning="",
        )
        capital_flow._save_category_snapshot(
            "subindustry",
            [
                {
                    "category": "subindustry",
                    "code": "801086.SI",
                    "name": "电子化学品Ⅱ",
                    "main_net_inflow": 34.0,
                    "source_updated_at": moment.isoformat(),
                }
            ],
            captured_at=moment,
            source="测试源",
            status="可用",
            is_fallback=True,
            warning="",
        )

        history = capital_flow.capital_flow_history("2026-07-21", "subindustry", ["801086.SI"])

        self.assertEqual(history.selected_codes, ["801086.SI"])
        self.assertEqual([point.value for point in history.series[0].points], [34.0])

    def test_retention_removes_old_trading_dates(self) -> None:
        for day in ("2026-07-18", "2026-07-19", "2026-07-20"):
            moment = datetime.fromisoformat(f"{day}T10:00:00")
            capital_flow._save_category_snapshot("industry", sample_rows("industry", moment.isoformat(), float(moment.day)), captured_at=moment, source="测试源", status="可用", is_fallback=True, warning="")

        removed = capital_flow.cleanup_old_snapshots(2)

        self.assertGreater(removed, 0)
        self.assertEqual(capital_flow.list_capital_flow_dates(), ["2026-07-20", "2026-07-19"])

    def test_collector_skips_outside_session_and_rejects_overlap(self) -> None:
        skipped = capital_flow.collect_capital_flow(now=datetime(2026, 7, 21, 12, 0))
        capital_flow._refresh_lock.acquire()
        try:
            busy = capital_flow.collect_capital_flow(force=True, now=datetime(2026, 7, 21, 10, 0))
        finally:
            capital_flow._refresh_lock.release()

        self.assertEqual(skipped["status"], "skipped")
        self.assertEqual(busy["status"], "busy")

    def test_formal_industry_source_uses_configured_refresh_interval(self) -> None:
        result = DataResult(
            data_id="sector_capital_flow",
            status="可用",
            source="测试板块资金流",
            message="ok",
            data={"industry": sample_rows("industry", "2026-07-21T10:00:00"), "concept": []},
            metadata=DataSourceMetadata(),
        )
        router = type("RouterStub", (), {})()
        router.get = lambda *_args, **_kwargs: result
        router.eastmoney = type("EastmoneyStub", (), {})()
        router.eastmoney.capital_flow = unittest.mock.Mock(
            return_value=(sample_rows("industry", "2026-07-21T10:00:00"), "测试个股资金流", False, 0, {})
        )

        with (
            patch.object(capital_flow, "get_data_source_router", return_value=router),
            patch.object(capital_flow, "get_settings") as settings_factory,
        ):
            settings_factory.return_value.capital_flow.refresh_interval_seconds = 10
            collected = capital_flow.collect_capital_flow(force=True, now=datetime(2026, 7, 21, 10, 0))

        self.assertTrue(collected["ok"])
        router.eastmoney.capital_flow.assert_called_once()
        self.assertEqual(router.eastmoney.capital_flow.call_args.kwargs["ttl_seconds"], 10)

    def test_0915_prepares_current_day_but_waits_until_open_to_collect(self) -> None:
        before_prepare = datetime(2026, 7, 21, 9, 14, 59)
        prepare_time = datetime(2026, 7, 21, 9, 15)

        self.assertFalse(capital_flow.should_prepare_current_day(before_prepare))
        self.assertTrue(capital_flow.should_prepare_current_day(prepare_time))
        self.assertEqual(capital_flow.collect_capital_flow(now=prepare_time)["status"], "skipped")

    def test_source_unavailable_is_warning_not_runtime_exception(self) -> None:
        result = DataResult(
            data_id="sector_capital_flow",
            status="不可用",
            source="东方财富板块资金流",
            message="行业和概念板块资金流均未返回有效数据。",
            data={"industry": [], "concept": []},
            metadata=DataSourceMetadata(warnings=["网络断连"]),
        )
        with patch.object(capital_flow, "get_data_source_router") as router_factory:
            router_factory.return_value.get.return_value = result
            collected = capital_flow.collect_capital_flow(force=True, now=datetime(2026, 7, 21, 10, 0))

        self.assertFalse(collected["ok"])
        self.assertEqual(capital_flow.capital_flow_settings().collector_status, "警告")

    def test_stock_uses_historical_daily_flow_plus_current_snapshot(self) -> None:
        now = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
        today = now.date().isoformat()
        rows = sample_rows("industry", now.isoformat())
        rows[0]["code"] = "BK1034"
        rows[0]["name"] = "电力设备"
        rows[0]["main_net_inflow"] = 300.0
        rows[0]["super_large_net_inflow"] = 30.0
        rows[0]["large_net_inflow"] = 20.0
        rows[0]["medium_net_inflow"] = -10.0
        rows[0]["small_net_inflow"] = -40.0
        capital_flow._save_category_snapshot("industry", rows, captured_at=now, source="测试源", status="可用", is_fallback=False, warning="")

        for offset in range(120):
            day = (now.date() - timedelta(days=119 - offset)).isoformat()
            capital_flow_history.upsert_daily_rows(
                "industry",
                day,
                [{
                    "code": "BK1034",
                    "name": "电力设备",
                    "main_net_inflow": 100.0,
                    "super_large_net_inflow": 10.0,
                    "large_net_inflow": 20.0,
                    "medium_net_inflow": 30.0,
                    "small_net_inflow": 40.0,
                }],
                source="测试历史",
                source_api="test",
            )

        response = capital_flow.capital_flow_stock("industry")

        target = next(item for item in response.rows if item.code == "BK1034")
        self.assertEqual(response.status, "可用")
        self.assertEqual(target.stock_20d, 2200.0)
        self.assertEqual(target.stock_120d, 12200.0)
        self.assertEqual(target.current_main_net_inflow, 300.0)
        self.assertEqual(target.super_large_stock_20d, 220.0)

    def test_stock_does_not_label_short_history_as_complete_window(self) -> None:
        now = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
        rows = sample_rows("industry", now.isoformat())
        rows[0]["name"] = "电力设备"
        capital_flow._save_category_snapshot("industry", rows, captured_at=now, source="测试源", status="可用", is_fallback=False, warning="")
        for offset in range(3):
            capital_flow_history.upsert_daily_rows(
                "industry",
                (now.date() - timedelta(days=offset + 1)).isoformat(),
                [{"code": "BK0000", "name": "电力设备", "main_net_inflow": 100.0}],
                source="测试历史",
                source_api="test",
            )

        target = next(item for item in capital_flow.capital_flow_stock("industry").rows if item.name == "电力设备")

        self.assertEqual(target.history_days, 4)
        self.assertIsNone(target.stock_5d)
        self.assertIsNone(target.stock_120d)

    def test_realtime_stock_flows_aggregate_to_local_sw_levels(self) -> None:
        capital_flow_history.upsert_board_definitions(
            "industry",
            [{"code": "801080.SI", "name": "电子"}],
            source="测试分类",
        )
        capital_flow_history.upsert_board_definitions(
            "subindustry",
            [{"code": "801081.SI", "name": "半导体", "parent_name": "电子"}],
            source="测试分类",
        )
        capital_flow_history.upsert_stock_industries(
            [
                {
                    "stock_code": "000001",
                    "l1_code": "801080.SI",
                    "l1_name": "电子",
                    "l2_code": "801081.SI",
                    "l2_name": "半导体",
                },
                {
                    "stock_code": "600000",
                    "l1_code": "801080.SI",
                    "l1_name": "电子",
                    "l2_code": "801081.SI",
                    "l2_name": "半导体",
                },
            ],
            source="测试成分",
        )

        aggregated = capital_flow_history.aggregate_realtime_stock_flows(
            [
                {
                    "code": "000001",
                    "main_net_inflow": 100.0,
                    "super_large_net_inflow": 25.0,
                    "source_updated_at": "2026-08-11T10:00:00",
                },
                {
                    "f12": "600000",
                    "f62": -40.0,
                    "super_large_net_inflow": 5.0,
                    "source_updated_at": "2026-08-11T10:01:00",
                },
            ]
        )

        self.assertEqual(len(aggregated["industry"]), 1)
        self.assertEqual(len(aggregated["subindustry"]), 1)
        for row in (aggregated["industry"][0], aggregated["subindustry"][0]):
            self.assertEqual(row["main_net_inflow"], 60.0)
            self.assertEqual(row["super_large_net_inflow"], 30.0)
            self.assertIsNone(row["large_net_inflow"])
            self.assertEqual(row["source_updated_at"], "2026-08-11T10:01:00")


class CapitalFlowProviderTests(unittest.TestCase):
    def test_failed_refresh_preserves_cache_and_reports_http_error(self) -> None:
        import os
        import time
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as temp_dir:
            cache = DataSourceCache(Path(temp_dir))
            path = cache.save_json("sector_capital_flow_industry", "eastmoney_sector_capital_flow_industry.json", {
                "updated_at": "2026-10-14T09:30:00", "rows": [{"f12": "BK0001", "f14": "电子", "f62": 10}],
            })
            os.utime(path, (time.time() - 4000, time.time() - 4000))
            provider = EastmoneyProvider(cache)
            with patch("xiaoxie3.data_sources.providers.eastmoney.http_json",
                       side_effect=HTTPError("https://push2.eastmoney.com", 403, "Forbidden", {}, None)):
                rows, _, cached, age, payload = provider.sector_capital_flow("industry")
            self.assertTrue(cached)
            self.assertGreaterEqual(age, 3999)
            self.assertEqual(rows[0]["main_net_inflow"], 10)
            self.assertIn("403", payload["refresh_error"])

    def test_eastmoney_all_stock_capital_flow_is_paginated(self) -> None:
        def payload(start: int, count: int) -> dict:
            return {
                "data": {
                    "total": 150,
                    "diff": [
                        {
                            "f12": f"{start + offset:06d}",
                            "f14": f"样例股-{start + offset}",
                            "f62": float(start + offset),
                            "f124": 1786413600,
                        }
                        for offset in range(count)
                    ],
                }
            }

        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            with patch(
                "xiaoxie3.data_sources.providers.eastmoney.http_json",
                side_effect=[payload(0, 100), payload(100, 50)],
            ) as request:
                rows, _source, cached, _age, _payload = provider.capital_flow(limit=150, ttl_seconds=30)

        self.assertFalse(cached)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(len(rows), 150)
        self.assertEqual(rows[-1]["code"], "000149")
        self.assertEqual(rows[-1]["main_net_inflow"], 149.0)

    def test_eastmoney_sector_flow_maps_all_money_fields(self) -> None:
        payload = {
            "data": {
                "total": 1,
                "diff": [{
                    "f12": "BK1036", "f14": "半导体", "f3": 2.1, "f62": 123000000,
                    "f184": 4.2, "f66": 50000000, "f69": 1.8, "f72": 20000000,
                    "f75": 0.7, "f78": -10000000, "f81": -0.4, "f84": -5000000,
                    "f87": -0.2, "f204": "样例股", "f205": "000001", "f124": 1784599200,
                }],
            }
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            with patch("xiaoxie3.data_sources.providers.eastmoney.http_json", return_value=payload):
                rows, _source, cached, _age, _payload = provider.sector_capital_flow("industry", ttl_seconds=30)

        self.assertFalse(cached)
        self.assertEqual(rows[0]["category"], "industry")
        self.assertEqual(rows[0]["main_net_inflow"], 123000000.0)
        self.assertEqual(rows[0]["small_net_inflow"], -5000000.0)
        self.assertEqual(rows[0]["leading_stock"], "样例股")

    def test_sector_flow_fetches_all_pages_and_does_not_cache_partial_success(self) -> None:
        def page(start, count):
            return {"data": {"total": 135, "diff": [
                {"f12": f"BK{index:04d}", "f14": f"行业{index}", "f62": index}
                for index in range(start, start + count)
            ]}}
        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            with patch("xiaoxie3.data_sources.providers.eastmoney.http_json",
                       side_effect=[page(0, 100), page(100, 35)]) as request:
                rows, _, cached, _, payload = provider.sector_capital_flow("industry")
            self.assertEqual(len(rows), 135)
            self.assertEqual(payload["total"], 135)
            self.assertFalse(cached)
            self.assertIn("pn=2", request.call_args.args[0])
        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            with patch("xiaoxie3.data_sources.providers.eastmoney.http_json",
                       side_effect=[page(0, 100), RuntimeError("断连"), RuntimeError("断连"), RuntimeError("断连")]):
                with self.assertRaises(RuntimeError):
                    provider.sector_capital_flow("industry")
            self.assertFalse(list(Path(temp_dir).rglob("*.json")))

    def test_eastmoney_sector_flow_history_maps_daily_fields(self) -> None:
        payload = {
            "data": {
                "name": "电力设备",
                "klines": [
                    "2026-07-21,100.0,-40.0,-10.0,20.0,30.0,1.0,-0.4,-0.1,0.2,0.3,0,0,0,0"
                ],
            }
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            response = type("Response", (), {"read": lambda _self: json.dumps(payload).encode("utf-8")})()
            with patch("xiaoxie3.data_sources.providers.eastmoney.urllib.request.urlopen", return_value=response):
                rows, _source, cached, _age, _payload = provider.sector_capital_flow_history("BK1034")

        self.assertFalse(cached)
        self.assertEqual(rows[0]["trade_date"], "2026-07-21")
        self.assertEqual(rows[0]["main_net_inflow"], 100.0)
        self.assertEqual(rows[0]["super_large_net_inflow"], 30.0)

class CapitalFlowApiTests(unittest.TestCase):
    def test_settings_latest_dates_and_history_contracts(self) -> None:
        from xiaoxie3 import app as app_module

        latest = CapitalFlowLatestResponse(category="industry", trading_date="2026-07-21", status="可用")
        settings = CapitalFlowSettingsResponse(refresh_interval_seconds=30, collector_status="运行中")
        with (
            patch.object(app_module, "start_capital_flow_collector"),
            patch.object(app_module, "stop_capital_flow_collector", new_callable=AsyncMock),
            patch.object(app_module, "capital_flow_settings", return_value=settings),
            patch.object(app_module, "latest_capital_flow", return_value=latest),
            patch.object(app_module, "list_capital_flow_dates", return_value=["2026-07-21"]),
            patch.object(app_module, "capital_flow_stock", return_value=CapitalFlowStockResponse(category="industry", status="可用")),
        ):
            with TestClient(app_module.app) as client:
                settings_response = client.get("/api/settings/capital-flow")
                latest_response = client.get("/api/capital-flow/latest?category=industry")
                dates_response = client.get("/api/capital-flow/dates")
                stock_response = client.get("/api/capital-flow/stock?category=industry")
                invalid_history = client.get("/api/capital-flow/history?date=20260721&category=industry")

        self.assertEqual(settings_response.status_code, 200)
        self.assertEqual(settings_response.json()["refresh_interval_seconds"], 30)
        self.assertEqual(latest_response.json()["status"], "可用")
        self.assertEqual(dates_response.json(), ["2026-07-21"])
        self.assertEqual(stock_response.status_code, 200)
        self.assertEqual(invalid_history.status_code, 400)


if __name__ == "__main__":
    unittest.main()
