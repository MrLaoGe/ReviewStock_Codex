from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3 import market_monitor  # noqa: E402
from xiaoxie3.data_sources import DataResult  # noqa: E402


class MarketMonitorFastModeTests(unittest.TestCase):
    def test_full_refresh_replaces_old_heatmap_cache(self) -> None:
        old = DataResult(data_id="heatmap", status="可用", source="旧缓存", data={"stock_count": 5000})
        fresh = DataResult(data_id="heatmap", status="可用", source="当前行情", data={"stock_count": 5100})
        from unittest.mock import Mock
        router = SimpleNamespace(cache=SimpleNamespace(load_latest_result_payload=lambda _id: (old.model_dump(), 3600)),
                                 get=Mock(return_value=fresh))
        self.assertIs(market_monitor._homepage_heatmap_result(router), fresh)
        router.get.assert_called_once_with("heatmap")

    def test_recent_heatmap_cache_does_not_fetch_again(self) -> None:
        from unittest.mock import Mock
        old = DataResult(data_id="heatmap", status="可用", source="近期缓存", data={"stock_count": 5000})
        router = SimpleNamespace(cache=SimpleNamespace(load_latest_result_payload=lambda _id: (old.model_dump(), 20)),
                                 get=Mock())
        result = market_monitor._homepage_heatmap_result(router)
        self.assertEqual(result.data["stock_count"], 5000)
        router.get.assert_not_called()

    def test_live_index_refresh_feeds_fast_homepage_snapshot(self) -> None:
        class MemoryCache:
            def __init__(self) -> None:
                self.payloads = {}

            def load_stale_json(self, data_id: str, name: str):
                return self.payloads.get((data_id, name)), 0

            def save_json(self, data_id: str, name: str, payload):
                self.payloads[(data_id, name)] = payload

        cache = MemoryCache()
        router = SimpleNamespace(cache=cache)
        live_result = DataResult(
            data_id="index_quotes",
            status="可用",
            source="zhituapi",
            data={
                "code": "000001.SH",
                "name": "上证指数",
                "latest": 3856.73,
                "change_pct": 0.38,
                "updated_at": "2026-10-08 09:58:00",
            },
        )

        market_monitor._save_homepage_index_snapshot(router, live_result)
        snapshot = market_monitor._cached_index_result(router, "000001.SH", "上证指数")

        self.assertEqual(snapshot.data["latest"], 3856.73)
        self.assertEqual(snapshot.status, "回退")
        self.assertIn("首页快照", snapshot.source)

    def test_fast_overview_uses_local_snapshots_without_live_requests(self) -> None:
        def cached_result(_router, code: str, fallback_name: str) -> DataResult:
            return DataResult(
                data_id="index_quotes",
                status="过期",
                source="本地指数快照",
                data={"code": code, "name": fallback_name, "latest": 3900, "change_pct": -1.0},
            )

        router = SimpleNamespace(
            cache=SimpleNamespace(),
        )
        with patch.object(market_monitor, "get_data_source_router", return_value=router):
            with patch.object(market_monitor, "_cached_index_result", side_effect=cached_result):
                with patch.object(
                    market_monitor,
                    "_cached_data_result",
                    side_effect=lambda _router, data_id, _source_name, stale_after_seconds=300: DataResult(
                        data_id=data_id,
                        status="不可用",
                        source="快照",
                        data=(
                            {"advance_count": 3, "flat_count": 0, "decline_count": 2, "stock_count": 5}
                            if data_id == "market_breadth"
                            else [] if data_id == "capital_flow" else None
                        ),
                    ),
                ):
                    with patch.object(market_monitor, "_emotion_summary", return_value={}):
                        with patch.object(market_monitor, "load_latest_market_risk_opportunity", return_value=None):
                            with patch.object(market_monitor, "build_selected_board_index_quotes_snapshot", return_value=[]):
                                overview = market_monitor._build_market_monitor_overview_fast()

        self.assertEqual([item.latest for item in overview.indexes], [3900] * len(market_monitor.INDEX_CODES))
        self.assertTrue(all(item.source == "本地指数快照" for item in overview.indexes))
        self.assertEqual(overview.breadth["advance_count"], 3)
        self.assertEqual(overview.breadth["decline_count"], 2)

    def test_fast_overview_restores_selected_boards_without_live_source(self) -> None:
        index_result = DataResult(
            data_id="index_quotes",
            status="回退",
            source="指数本地快照",
            message="snapshot",
            data={"code": "000001.SH", "name": "上证指数", "latest": 3900, "change_pct": 1.2},
        )

        def cached_result(_router, data_id: str, _source_name: str, stale_after_seconds: int = 300) -> DataResult:
            if data_id == "market_breadth":
                return DataResult(
                    data_id=data_id,
                    status="回退",
                    source="宽度本地快照",
                    data={"advance_count": 2, "flat_count": 0, "decline_count": 1, "turnover_amount": 123.4},
                )
            if data_id == "capital_flow":
                return DataResult(data_id=data_id, status="回退", source="资金流本地快照", data=[])
            return DataResult(data_id=data_id, status="不可用", source="热力图本地快照", data=None)

        with patch.object(market_monitor, "get_data_source_router", return_value=SimpleNamespace(cache=SimpleNamespace())):
            with patch.object(market_monitor, "_cached_index_result", return_value=index_result):
                with patch.object(market_monitor, "_cached_data_result", side_effect=cached_result):
                    with patch.object(market_monitor, "_emotion_summary", return_value={}):
                        with patch.object(market_monitor, "load_latest_market_risk_opportunity", return_value=None):
                            selected_board = market_monitor.MarketMonitorIndexQuote(
                                code="BK1036",
                                name="半导体",
                                status="缓存",
                                source="本地快照",
                            )
                            with patch.object(market_monitor, "build_selected_board_index_quotes_snapshot", return_value=[selected_board]):
                                with patch.object(market_monitor, "build_selected_board_index_quotes", side_effect=AssertionError("slow source called")):
                                    overview = market_monitor._build_market_monitor_overview_fast()

        self.assertEqual(len(overview.indexes), len(market_monitor.INDEX_CODES))
        self.assertEqual([item.code for item in overview.custom_board_indexes], ["BK1036"])
        self.assertEqual(overview.breadth["advance_count"], 2)
        status_ids = {item.data_id for item in overview.data_status}
        self.assertIn("market_monitor_snapshot", status_ids)
        self.assertIn("board_indices", status_ids)


if __name__ == "__main__":
    unittest.main()
