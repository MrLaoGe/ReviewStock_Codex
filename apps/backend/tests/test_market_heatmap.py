from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.contracts import HeatmapNode, HeatmapSummary, MarketHeatmap  # noqa: E402
from xiaoxie3.market_heatmap import (  # noqa: E402
    MAX_STOCKS_PER_INDUSTRY,
    _HEATMAP_CACHE,
    _build_industries,
    get_market_heatmap,
)


class MarketHeatmapStabilityTests(unittest.TestCase):
    def tearDown(self) -> None:
        _HEATMAP_CACHE.clear()

    def test_industry_payload_caps_children_but_preserves_full_counts(self) -> None:
        nodes = [
            HeatmapNode(
                code=f"60{index:04d}",
                name=f"样本{index}",
                industry="电子",
                sub_industry="半导体",
                change_pct=1 if index % 2 == 0 else -1,
                turnover_amount=float(index + 1),
                weight=float(index + 1),
            )
            for index in range(MAX_STOCKS_PER_INDUSTRY + 12)
        ]

        industry = _build_industries(nodes)[0]

        self.assertEqual(industry.stock_count, len(nodes))
        self.assertEqual(len(industry.children), MAX_STOCKS_PER_INDUSTRY)
        self.assertEqual(industry.children[0].weight, float(len(nodes)))
        self.assertEqual(industry.sub_industries, [])

    def test_repeated_requests_share_the_same_short_lived_build(self) -> None:
        heatmap = MarketHeatmap(summary=HeatmapSummary())
        with patch("xiaoxie3.market_heatmap._build_market_heatmap", return_value=heatmap) as build:
            first = get_market_heatmap()
            second = get_market_heatmap()

        self.assertEqual(build.call_count, 1)
        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()
