import sys
import unittest
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.market_pass_line import calculate_market_pass_line  # noqa: E402


class MarketPassLineTests(unittest.TestCase):
    def test_uses_median_and_excludes_no_trade_and_ten_percent_tails(self) -> None:
        rows = [
            {"f3": -10, "f6": 100},
            {"f3": 10, "f6": 100},
            {"f3": 9.99, "f6": 100},
            {"f3": -3, "f6": 100},
            {"f3": 1, "f6": 100},
            {"f3": 3, "f6": 100},
            {"f3": 8, "f6": 0},
        ]

        result = calculate_market_pass_line(rows, total_stock_count=7, updated_at="2026-08-17T15:00:00")

        self.assertEqual(result["pass_return_pct"], 2.0)
        self.assertEqual(result["pass_return_sample_count"], 4)
        self.assertEqual(result["pass_return_extreme_excluded_count"], 2)
        self.assertEqual(result["pass_return_no_trade_excluded_count"], 1)
        self.assertEqual(result["pass_return_status"], "有效")

    def test_rounds_reference_to_two_decimals(self) -> None:
        rows = [
            {"change_pct": 1.321, "turnover_amount": 1},
            {"change_pct": 1.337, "turnover_amount": 1},
            {"change_pct": 4.5, "turnover_amount": 1},
        ]

        result = calculate_market_pass_line(rows)

        self.assertEqual(result["pass_return_pct"], 1.34)

    def test_does_not_publish_when_source_coverage_is_below_ninety_percent(self) -> None:
        rows = [
            {"f3": -1, "f6": 100},
            {"f3": 1, "f6": 100},
        ]

        result = calculate_market_pass_line(rows, total_stock_count=10)

        self.assertIsNone(result["pass_return_pct"])
        self.assertEqual(result["pass_return_coverage"], 0.2)
        self.assertEqual(result["pass_return_status"], "数据不足")


if __name__ == "__main__":
    unittest.main()
