from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.data_sources.models import DataSourcePolicy  # noqa: E402
from xiaoxie3.data_sources.router import DataSourceRouter  # noqa: E402


class DataSourcePriorityTests(unittest.TestCase):
    def test_index_uses_zhitu_before_all_fallbacks(self) -> None:
        router = DataSourceRouter()
        router.zhitu.index_quote = Mock(return_value=(
            {"code": "000001.SH", "latest": 3864.37, "change_pct": 1.79},
            "zhituapi",
            "https://api.zhituapi.com/hz/real/ssjy/000001.SH",
            {"p": 3864.37},
        ))
        router.tonghuashun.index_quote = Mock()
        router.eastmoney.ulist = Mock()

        result = router._index_quote({"code": "000001.SH"}, DataSourcePolicy())

        self.assertEqual(result.source, "zhituapi")
        self.assertEqual(result.metadata.endpoint_family, "zhitu")
        router.tonghuashun.index_quote.assert_not_called()
        router.eastmoney.ulist.assert_not_called()

    def test_index_uses_tonghuashun_before_eastmoney(self) -> None:
        router = DataSourceRouter()
        router.zhitu.index_quote = Mock(side_effect=RuntimeError("zhitu unavailable"))
        router.tonghuashun.index_quote = Mock(return_value=(
            {"code": "000001.SH", "latest": 3864.37, "change_pct": 1.79, "trade_date": "2026-07-21"},
            "同花顺指数当日行情",
            False,
            None,
            {},
        ))
        router.eastmoney.ulist = Mock()

        result = router._index_quote({"code": "000001.SH"}, DataSourcePolicy())

        self.assertEqual(result.source, "同花顺指数当日行情")
        self.assertEqual(result.metadata.endpoint_family, "tonghuashun")
        router.eastmoney.ulist.assert_not_called()

    def test_realtime_uses_tonghuashun_before_eastmoney_when_zhitu_fails(self) -> None:
        router = DataSourceRouter()
        router.zhitu.realtime_quote = Mock(side_effect=RuntimeError("zhitu unavailable"))
        router.tonghuashun.stock_quote = Mock(return_value=(
            {"code": "600000", "name": "测试股票", "latest": 8.95, "change_pct": -2.08, "trade_date": "2026-07-21"},
            "同花顺个股当日行情",
            False,
            None,
            {},
        ))
        router.eastmoney.quote = Mock()

        result = router._realtime_quote({"code": "600000"}, DataSourcePolicy())

        self.assertEqual(result.source, "同花顺个股当日行情")
        router.eastmoney.quote.assert_not_called()

    def test_realtime_supplements_zhitu_missing_name(self) -> None:
        router = DataSourceRouter()
        router.zhitu.realtime_quote = Mock(return_value=(
            {"code": "600330", "name": "", "latest": 28.42, "change_pct": -1.8, "trade_date": "2026-08-31"},
            "知兔实时行情",
            "https://api.zhituapi.com/hs/real/ssjy/600330",
            {"p": 28.42},
        ))
        router.eastmoney.quote = Mock(return_value=(
            {"code": "600330", "name": "天通股份", "latest": 28.42, "change_pct": -1.8},
            "东方财富实时行情",
            False,
            None,
            {},
        ))

        result = router._realtime_quote({"code": "600330"}, DataSourcePolicy())

        self.assertEqual(result.data["name"], "天通股份")
        router.eastmoney.quote.assert_called_once()

    def test_market_breadth_uses_eastmoney_pools_and_preserves_missing_pool_state(self) -> None:
        router = DataSourceRouter()
        router._heatmap_quotes_with_realtime_fallback = Mock(return_value=(
            [
                {"f3": 2.4, "f6": 100000000},
                {"f3": -1.2, "f6": 100000000},
                {"f3": 0.0, "f6": 100000000},
            ],
            "东方财富全A行情",
            False,
            None,
        ))

        def market_pool(pool: str, date: str, ttl_seconds: int):
            if pool in {"qsgc", "zbgc"}:
                raise RuntimeError(f"{pool} unavailable")
            rows = [{"code": "000001", "qdate": "2026-09-04", "pool_type": pool}]
            return rows, "东方财富情绪池", False, None, {"data": {"qdate": "2026-09-04"}}

        router.eastmoney.market_pool = Mock(side_effect=market_pool)
        router.zhitu.market_pool = Mock(side_effect=AssertionError("market breadth must not query Zhitu pools"))

        result = router._market_breadth({"date": "2026-09-04"}, DataSourcePolicy())

        self.assertEqual(result.data["limit_up_count"], 1)
        self.assertEqual(result.data["limit_down_count"], 1)
        self.assertIsNone(result.data["strong_pool_count"])
        self.assertIsNone(result.data["broken_limit_count"])
        self.assertEqual(result.data["pool_status"]["qsgc"]["status"], "缺失")
        self.assertEqual(result.data["pool_status"]["zbgc"]["coverage"], 0.0)
        router.zhitu.market_pool.assert_not_called()

    def test_market_breadth_marks_wrong_returned_pool_date_as_estimate(self) -> None:
        router = DataSourceRouter()
        router._heatmap_quotes_with_realtime_fallback = Mock(return_value=(
            [{"f3": 10.0, "f6": 100000000}, {"f3": -10.0, "f6": 100000000}],
            "东方财富全A行情",
            False,
            None,
        ))
        router.eastmoney.market_pool = Mock(return_value=(
            [{"code": "000001", "qdate": "2026-09-03"}],
            "东方财富情绪池",
            False,
            None,
            {"data": {"qdate": "2026-09-03"}},
        ))

        result = router._market_breadth({"date": "2026-09-04"}, DataSourcePolicy())

        self.assertEqual(result.data["pool_status"]["ztgc"]["status"], "阈值估算")
        self.assertEqual(result.data["pool_status"]["dtgc"]["status"], "阈值估算")
        self.assertEqual(result.data["limit_up_count"], 1)
        self.assertEqual(result.data["limit_down_count"], 1)


if __name__ == "__main__":
    unittest.main()
