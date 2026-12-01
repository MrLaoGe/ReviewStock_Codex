from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.data_sources.cache import DataSourceCache  # noqa: E402
from xiaoxie3.data_sources.models import DataSourcePolicy  # noqa: E402
from xiaoxie3.data_sources.router import DataSourceRouter  # noqa: E402


class MarketBreadthReferenceTests(unittest.TestCase):
    def _router_with_snapshot(self, root: Path, reference_at: str, turnover_amount: float) -> DataSourceRouter:
        router = DataSourceRouter()
        router.cache = DataSourceCache(root)
        snapshot_dir = root / "market_breadth" / "history" / reference_at[:10]
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        (snapshot_dir / "snapshot.json").write_text(
            json.dumps({"data": {"turnover_amount": turnover_amount, "source_updated_at": reference_at}}),
            encoding="utf-8",
        )
        return router

    def test_rejects_old_snapshot_as_previous_trading_day(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            router = self._router_with_snapshot(Path(temp_dir), "2026-07-08T14:28:52", 22728.5)

            result = router._market_breadth_previous_turnover(
                current_reference_at=datetime(2026, 7, 21, 15, 0),
                current_turnover_amount=29426.1,
            )

            self.assertNotIn("previous_turnover_amount", result)
            self.assertEqual(result["previous_turnover_expected_date"], "2026-07-20")

    def test_uses_exact_previous_trading_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            router = self._router_with_snapshot(Path(temp_dir), "2026-07-20T15:00:00", 26865.1)

            result = router._market_breadth_previous_turnover(
                current_reference_at=datetime(2026, 7, 21, 15, 0),
                current_turnover_amount=29426.1,
            )

            self.assertEqual(result["previous_turnover_reference_date"], "2026-07-20")
            self.assertEqual(result["previous_turnover_delta"], 2561.0)

    def test_cached_realtime_overlay_keeps_partial_coverage(self) -> None:
        rows = [
            {"f3": 1.2, "f6": 100000000, "sina_time": "2026-07-21 15:00:00"},
            {"f3": -0.8, "f6": 200000000, "sina_time": "2026-07-21 15:00:00"},
            {"f3": 0, "f6": 300000000},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            router = DataSourceRouter()
            router.cache = DataSourceCache(Path(temp_dir))
            with (
                patch.object(
                    router,
                    "_heatmap_quotes_with_realtime_fallback",
                    return_value=(rows, "新浪实时行情缓存（覆盖 2 只；底座 东方财富全A缓存）", True, 10),
                ),
                patch.object(router.zhitu, "market_pool", return_value=([], "", "", {})),
            ):
                result = router._market_breadth({}, DataSourcePolicy(archive=False))

            self.assertEqual(result.status, "部分可用")
            self.assertEqual(result.data["advance_count"], 1)
            self.assertEqual(result.data["decline_count"], 1)
            self.assertEqual(result.data["flat_count"], 0)
            self.assertEqual(result.data["priced_stock_count"], 2)
            self.assertEqual(result.data["uncovered_stock_count"], 1)
            self.assertTrue(result.data["cache_hit"])
            self.assertFalse(result.data["is_stale"])

    def test_fresh_realtime_overlay_is_not_marked_stale_by_cached_roster(self) -> None:
        router = DataSourceRouter()
        rows = [
            {"f12": "000001", "f3": 1.2, "f6": 100000000},
            {"f12": "000002", "f3": -0.8, "f6": 200000000},
        ]
        with patch.object(router.eastmoney, "all_a_quotes", return_value=(
            rows,
            "东方财富全A缓存",
            True,
            86400,
            {},
        )), patch.object(router.sina, "realtime_quotes", return_value=(
            {
                "000001": {"f3": 1.2, "f6": 100000000, "sina_time": "2026-10-08 09:35:00"},
                "000002": {"f3": -0.8, "f6": 200000000, "sina_time": "2026-10-08 09:35:00"},
            },
            "新浪实时行情",
            False,
            None,
            {},
        )):
            _rows, _source, cached, age = router._heatmap_quotes_with_realtime_fallback()

        self.assertFalse(cached)
        self.assertIsNone(age)


if __name__ == "__main__":
    unittest.main()
