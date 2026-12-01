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

from xiaoxie3.homepage_cache import invalidate  # noqa: E402
from xiaoxie3.market_month_pass_line import (  # noqa: E402
    build_monthly_market_pass_line,
    get_monthly_market_pass_line,
)


class MarketMonthPassLineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.history_dir = Path(self.temp_dir.name)
        invalidate("market_month_pass_line:")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()
        invalidate("market_month_pass_line:")

    def write_snapshot(
        self,
        day: str,
        name: str,
        value: float | None,
        *,
        status: str = "有效",
        stale: bool = False,
        document_status: str = "有效",
    ) -> None:
        directory = self.history_dir / day
        directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "pass_return_pct": value,
            "pass_return_status": status,
            "pass_return_is_stale": stale,
            "pass_return_updated_at": day + "T" + name.replace(".json", "").replace("-", ":"),
        }
        (directory / name).write_text(
            json.dumps({"status": document_status, "data": payload}),
            encoding="utf-8",
        )

    @patch("xiaoxie3.market_month_pass_line._trading_days_in_month")
    def test_accumulates_latest_valid_snapshot_in_current_month(self, mock_days) -> None:
        mock_days.return_value = [
            datetime(2026, 9, 1).date(),
            datetime(2026, 9, 2).date(),
            datetime(2026, 9, 3).date(),
        ]
        self.write_snapshot("2026-09-01", "09-30-00.json", 0.11)
        self.write_snapshot("2026-09-01", "14-50-00.json", 0.27)
        self.write_snapshot("2026-09-02", "14-50-00.json", -0.08)
        self.write_snapshot("2026-08-31", "14-50-00.json", 9.99)
        self.write_snapshot("2026-09-04", "14-50-00.json", 9.99)

        result = build_monthly_market_pass_line(
            reference_at=datetime(2026, 9, 3, 15, 0),
            history_dir=self.history_dir,
        )

        self.assertEqual(result["pass_return_pct"], 0.19)
        self.assertEqual(result["sample_day_count"], 2)
        self.assertEqual(result["expected_trading_day_count"], 3)
        self.assertEqual(result["status"], "部分可用")

    @patch("xiaoxie3.market_month_pass_line._trading_days_in_month")
    def test_excludes_stale_and_insufficient_snapshots(self, mock_days) -> None:
        mock_days.return_value = [
            datetime(2026, 9, 1).date(),
            datetime(2026, 9, 2).date(),
        ]
        self.write_snapshot("2026-09-01", "14-50-00.json", 0.11, stale=True)
        self.write_snapshot("2026-09-02", "14-50-00.json", None, status="数据不足")

        result = build_monthly_market_pass_line(
            reference_at=datetime(2026, 9, 2, 15, 0),
            history_dir=self.history_dir,
        )

        self.assertIsNone(result["pass_return_pct"])
        self.assertEqual(result["status"], "数据不足")

    @patch("xiaoxie3.market_month_pass_line._trading_days_in_month")
    def test_current_live_value_is_added_without_double_counting_today(self, mock_days) -> None:
        mock_days.return_value = [
            datetime(2026, 9, 1).date(),
            datetime(2026, 9, 2).date(),
        ]
        self.write_snapshot("2026-09-01", "14-50-00.json", 0.20)
        self.write_snapshot("2026-09-02", "14-50-00.json", 0.90)

        result = get_monthly_market_pass_line(
            {
                "pass_return_pct": 0.35,
                "pass_return_status": "有效",
                "pass_return_is_stale": False,
                "pass_return_updated_at": "2026-09-02T14:55:00",
            },
            reference_at=datetime(2026, 9, 2, 15, 0),
            history_dir=self.history_dir,
        )

        self.assertEqual(result["pass_return_pct"], 0.55)
        self.assertEqual(result["sample_day_count"], 2)
        self.assertEqual(result["status"], "有效")


if __name__ == "__main__":
    unittest.main()
