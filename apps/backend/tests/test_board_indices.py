from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3 import board_indices  # noqa: E402
from xiaoxie3.board_indices import TONGHUASHUN_CONCEPT_INDEX_CODES, _quote_from_board_definition, _with_heat  # noqa: E402
from xiaoxie3.contracts import BoardIndexDefinition, MarketMonitorIndexQuote  # noqa: E402
from xiaoxie3.market_monitor import _board_index_status  # noqa: E402


class BoardIndexFreshnessTests(unittest.TestCase):
    def test_selected_snapshot_uses_local_cache_without_network(self) -> None:
        payload = {
            "updated_at": "2026-08-17T15:00:00",
            "rows": [{"f12": "BK1036", "f14": "半导体", "f2": 2060.48, "f3": 8.75, "f6": 520000000000}],
        }
        cache = SimpleNamespace(load_stale_json=lambda data_id, name: (payload, 60) if data_id == "board_list_industry" else (None, None))
        settings = SimpleNamespace(homepage_board_indices=SimpleNamespace(selected_codes=["BK1036"], heat_refresh_seconds=60))
        with patch.object(board_indices, "get_data_source_router", return_value=SimpleNamespace(cache=cache)):
            with patch.object(board_indices, "get_settings", return_value=settings):
                with patch.object(board_indices, "datetime", wraps=datetime) as mocked_datetime:
                    mocked_datetime.now.return_value = datetime(2026, 8, 17, 15, 1)
                    quotes = board_indices.build_selected_board_index_quotes_snapshot()

        self.assertEqual(len(quotes), 1)
        self.assertEqual(quotes[0].code, "BK1036")
        self.assertEqual(quotes[0].name, "半导体")
        self.assertEqual(quotes[0].latest, 2060.48)

    def test_stale_eastmoney_concepts_have_controlled_tonghuashun_fallbacks(self) -> None:
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK1036"], "881121")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0457"], "881278")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0475"], "881155")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0825"], "881158")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK1128"], "886033")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0877"], "885959")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0890"], "886112")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0896"], "885525")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0963"], "886078")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0922"], "885887")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK1137"], "886042")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK0577"], "885571")
        self.assertEqual(TONGHUASHUN_CONCEPT_INDEX_CODES["BK1408"], "885517")

    def test_previous_day_concept_cache_is_not_shown_as_current(self) -> None:
        items = [BoardIndexDefinition(code="BK1128", name="CPO概念", category="concept")]
        rows = {
            "BK1128": {
                "f12": "BK1128",
                "f14": "CPO概念",
                "f2": 7380.11,
                "f3": -6.02,
                "f6": 293229813917,
                "f104": 8,
                "f105": 193,
                "_xiaoxie_source": "东方财富板块列表缓存",
                "_xiaoxie_cached": True,
                "_xiaoxie_cache_age_seconds": 90000,
                "_xiaoxie_updated_at": "2026-07-20T15:28:59",
            }
        }

        result = _with_heat(items, rows, datetime(2026, 7, 21, 17, 0))[0]

        self.assertEqual(result.data_status, "过期")
        self.assertIsNone(result.latest)
        self.assertIsNone(result.change_pct)
        self.assertIsNone(result.advance_count)
        self.assertIsNone(result.decline_count)
        self.assertIsNone(result.breadth_ratio)
        self.assertEqual(result.data_updated_at.date().isoformat(), "2026-07-20")

    def test_same_day_close_cache_remains_visible_after_market(self) -> None:
        items = [BoardIndexDefinition(code="BK1036", name="半导体", category="industry")]
        rows = {
            "BK1036": {
                "f12": "BK1036",
                "f14": "半导体",
                "f2": 2730.6,
                "f3": 9.85,
                "f6": 520600196787,
                "f104": 153,
                "f105": 28,
                "_xiaoxie_source": "东方财富板块列表缓存",
                "_xiaoxie_cached": True,
                "_xiaoxie_cache_age_seconds": 3600,
                "_xiaoxie_updated_at": "2026-07-21T16:26:14",
            }
        }

        result = _with_heat(items, rows, datetime(2026, 7, 21, 17, 0))[0]

        self.assertEqual(result.data_status, "缓存")
        self.assertEqual(result.latest, 2730.6)
        self.assertEqual(result.change_pct, 9.85)
        self.assertEqual(result.advance_count, 153)
        self.assertEqual(result.decline_count, 28)
        self.assertEqual(result.breadth_ratio, 84.5)

        quote = _quote_from_board_definition(result, datetime(2026, 7, 21, 17, 0))
        self.assertEqual(quote.advance_count, 153)
        self.assertEqual(quote.decline_count, 28)
        self.assertEqual(quote.breadth_ratio, 84.5)

    def test_final_quote_rejects_cross_day_value_even_if_upstream_marks_normal(self) -> None:
        item = BoardIndexDefinition(
            code="BK1128",
            name="CPO概念",
            category="concept",
            latest=7380.11,
            change_pct=-6.02,
            data_status="正常",
            data_updated_at=datetime(2026, 7, 20, 15, 28),
        )

        quote = _quote_from_board_definition(item, datetime(2026, 7, 21, 17, 0))

        self.assertEqual(quote.status, "过期")
        self.assertIsNone(quote.latest)
        self.assertIsNone(quote.change_pct)

    def test_final_quote_rejects_numeric_value_without_source_timestamp(self) -> None:
        item = BoardIndexDefinition(
            code="BK1128",
            name="CPO概念",
            category="concept",
            latest=7380.11,
            change_pct=6.02,
            data_status="正常",
        )

        quote = _quote_from_board_definition(item, datetime(2026, 7, 21, 17, 0))

        self.assertEqual(quote.status, "不可用")
        self.assertIsNone(quote.latest)
        self.assertIn("缺少原始更新时间", quote.message)

    def test_provider_row_without_timestamp_cannot_fall_back_to_now(self) -> None:
        items = [BoardIndexDefinition(code="BK1128", name="CPO概念", category="concept")]
        rows = {
            "BK1128": {
                "f12": "BK1128",
                "f14": "CPO概念",
                "f2": 7380.11,
                "f3": 6.02,
                "_xiaoxie_source": "未知缓存",
                "_xiaoxie_cached": True,
            }
        }

        result = _with_heat(items, rows, datetime(2026, 7, 21, 17, 0))[0]

        self.assertEqual(result.data_status, "不可用")
        self.assertIsNone(result.data_updated_at)
        self.assertIsNone(result.latest)
        self.assertIn("缺少原始更新时间", result.data_message)

    def test_market_monitor_exposes_stale_board_audit(self) -> None:
        items = [
            MarketMonitorIndexQuote(code="BK1036", name="半导体", latest=2730.6, change_pct=9.85, status="缓存", updated_at="2026-07-21T16:26:14", source="东方财富板块列表缓存"),
            MarketMonitorIndexQuote(code="BK1128", name="CPO概念", status="过期", updated_at="2026-07-20T15:28:59", source="东方财富板块列表缓存"),
        ]

        result = _board_index_status(items)

        self.assertIsNotNone(result)
        self.assertEqual(result.status, "部分可用")
        self.assertIn("1 个板块因跨日缓存", result.message)
        self.assertIn("CPO概念", result.warnings[0])


if __name__ == "__main__":
    unittest.main()
