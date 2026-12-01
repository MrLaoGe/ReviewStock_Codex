from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.market_crowding import MarketCrowdingStore  # noqa: E402
from xiaoxie3 import market_profit_loss  # noqa: E402
from xiaoxie3.market_profit_loss import MarketProfitLossService  # noqa: E402
from xiaoxie3.data_sources.router import DataSourceRouter  # noqa: E402


class MarketProfitLossTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = MarketCrowdingStore(Path(self.temp.name) / "crowding.duckdb")
        self.service = MarketProfitLossService(self.store)
        self.store.upsert_master([
            {"code": "000001", "name": "甲", "is_active": True, "source": "test"},
            {"code": "000002", "name": "乙", "is_active": True, "source": "test"},
        ])
        self.store.upsert_daily_bars([
            {"trade_date": "2026-07-01", "code": "000001", "open": 10, "close": 10, "change_pct": 2, "source": "test"},
            {"trade_date": "2026-07-01", "code": "000002", "open": 10, "close": 10, "change_pct": -6, "source": "test"},
            {"trade_date": "2026-07-02", "code": "000001", "open": 11, "close": 12, "change_pct": 20, "source": "test"},
            {"trade_date": "2026-07-02", "code": "000002", "open": 9, "close": 8, "change_pct": -20, "source": "test"},
        ])
        with self.store.connect() as conn:
            conn.execute(
                "INSERT INTO market_effect_bar_audit VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                ["2026-07-01", 2, 2, 1.0, "test", "完成", ""],
            )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _seed_pool(self, pool_type: str, codes: list[str]) -> None:
        self.service._store_pool(
            "2026-07-01",
            pool_type,
            {"rows": [{"code": code} for code in codes], "source": "test", "api": "test", "coverage": 1.0},
        )

    def test_calculates_unadjusted_next_day_returns_and_tail_metrics(self) -> None:
        self._seed_pool("ztgc", ["000001"])
        self._seed_pool("dtgc", ["000002"])
        self._seed_pool("qsgc", ["000001"])
        self._seed_pool("zbgc", ["000002"])
        result = self.service.calculate_day(
            "2026-07-01",
            {pool: {"coverage": 1.0, "rows": 1} for pool in ("ztgc", "dtgc", "qsgc", "zbgc")},
        )

        metrics = result["metrics"]
        self.assertEqual(result["status"], "正式冻结")
        self.assertEqual(metrics["limit_up_open_return"], 10.0)
        self.assertEqual(metrics["limit_up_close_return"], 20.0)
        self.assertEqual(metrics["limit_up_win_rate"], 1.0)
        self.assertEqual(metrics["limit_down_close_return"], -20.0)
        self.assertEqual(metrics["crash_breadth"], 0.5)
        self.assertEqual(metrics["broken_rate"], 0.5)

    def test_empty_pool_stays_missing_instead_of_reusing_a_prior_value(self) -> None:
        for pool in ("ztgc", "dtgc", "qsgc", "zbgc"):
            self._seed_pool(pool, [])
        result = self.service.calculate_day(
            "2026-07-01",
            {pool: {"coverage": 1.0, "rows": 0} for pool in ("ztgc", "dtgc", "qsgc", "zbgc")},
        )

        self.assertEqual(result["status"], "正式冻结")
        self.assertIsNone(result["metrics"]["limit_up_close_return"])
        self.assertIsNone(result["metrics"]["limit_down_close_return"])

    def test_failed_pool_retry_clears_stale_members_and_does_not_store_zero_coverage_rows(self) -> None:
        self._seed_pool("ztgc", ["000001"])
        self.service._store_pool(
            "2026-07-01",
            "ztgc",
            {
                "rows": [{"code": "000002"}],
                "source": "failed-provider",
                "api": "limit_list_d",
                "coverage": 0.0,
                "fallback_reason": "HTTP 429",
            },
        )

        self.assertEqual(self.service._pool_codes("2026-07-01")["ztgc"], set())

    def test_unvalidated_backtest_never_enables_the_model(self) -> None:
        with patch.object(market_profit_loss, "REPORT_DIR", Path(self.temp.name) / "reports"):
            result = self.service.run_backtest()

        self.assertFalse(result["model_enabled"])
        self.assertEqual(result["v8_comparison"]["reason"], "缺少可重放的历史v8原始因子快照")

    def test_historical_pool_never_queries_zhitu_after_tushare_permission_failure(self) -> None:
        router = DataSourceRouter()
        with (
            patch.object(router.tushare, "limit_list", side_effect=RuntimeError("permission")),
            patch.object(router.zhitu, "market_pool", side_effect=AssertionError("historical pool must not query Zhitu")) as zhitu,
        ):
            result = router.historical_market_pool("ztgc", "2026-07-01")

        self.assertEqual(result["rows"], [])
        self.assertEqual(result["coverage"], 0.0)
        self.assertIn("Tushare", result["fallback_reason"])
        self.assertIn("不用于历史回放", result["fallback_reason"])
        zhitu.assert_not_called()

    def test_historical_pool_accepts_eastmoney_only_for_matching_qdate(self) -> None:
        router = DataSourceRouter()
        today = datetime.now().strftime("%Y-%m-%d")
        compact_today = today.replace("-", "")
        payload = {"data": {"qdate": compact_today, "pool": [{"c": "000001", "n": "甲"}]}}
        with (
            patch.object(router.tushare, "limit_list", side_effect=RuntimeError("permission")),
            patch.object(router.zhitu, "market_pool", side_effect=AssertionError("historical pool must not query Zhitu")) as zhitu,
            patch.object(router.eastmoney, "market_pool", return_value=([{"code": "000001", "name": "甲"}], "东方财富", False, None, payload)),
        ):
            result = router.historical_market_pool("ztgc", today)

        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["rows"][0]["code"], "000001")
        self.assertEqual(result["source"], "东方财富")
        zhitu.assert_not_called()

    def test_historical_pool_rejects_eastmoney_mismatched_qdate(self) -> None:
        router = DataSourceRouter()
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        payload = {"data": {"qdate": datetime.now().strftime("%Y%m%d"), "pool": [{"c": "000001", "n": "甲"}]}}
        with (
            patch.object(router.tushare, "limit_list", side_effect=RuntimeError("permission")),
            patch.object(router.zhitu, "market_pool", side_effect=AssertionError("historical pool must not query Zhitu")) as zhitu,
            patch.object(router.eastmoney, "market_pool", return_value=([{"code": "000001", "name": "甲"}], "东方财富", False, None, payload)),
        ):
            result = router.historical_market_pool("ztgc", yesterday)

        self.assertEqual(result["coverage"], 0.0)
        self.assertEqual(result["rows"], [])
        self.assertIn("不用于历史回放", result["fallback_reason"])
        zhitu.assert_not_called()

    def test_historical_pool_uses_tushare_z_for_broken_pool(self) -> None:
        router = DataSourceRouter()
        with patch.object(router.tushare, "limit_list", return_value=([{"code": "000001"}], "tushare", "tushare:limit_list_d", {})) as mocked:
            result = router.historical_market_pool("zbgc", "2026-07-01")

        mocked.assert_called_once_with("2026-07-01", "Z")
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["rows"][0]["code"], "000001")

    def test_index_daily_keeps_each_index_for_the_same_trade_date(self) -> None:
        with self.store.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO market_effect_index_daily
                (trade_date, code, close, source, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                [
                    ["2026-07-01", "000001.SH", 3000.0, "test"],
                    ["2026-07-01", "399006.SZ", 2000.0, "test"],
                    ["2026-07-01", "000688.SH", 1000.0, "test"],
                    ["2026-07-01", "000985.CSI", 5000.0, "test"],
                ],
            )
            rows = conn.execute(
                "SELECT code, close FROM market_effect_index_daily WHERE trade_date=? ORDER BY code",
                ["2026-07-01"],
            ).fetchall()

        self.assertEqual(len(rows), 4)
        self.assertEqual({code for code, _close in rows}, {"000001.SH", "399006.SZ", "000688.SH", "000985.CSI"})

    def test_collect_pools_derives_strong_pool_without_zhitu_switch(self) -> None:
        store = MarketCrowdingStore(Path(self.temp.name) / "derived.duckdb")
        service = MarketProfitLossService(store)
        dates = [f"2026-04-{day:02d}" for day in range(1, 31)] + [f"2026-05-{day:02d}" for day in range(1, 32)]
        rows = []
        for index, trade_date in enumerate(dates, start=1):
            rows.extend([
                {"trade_date": trade_date, "code": "000001", "open": 10 + index, "high": 10 + index, "close": 10 + index, "change_pct": 1, "source": "test"},
                {"trade_date": trade_date, "code": "000002", "open": 20, "high": 20, "close": 20, "change_pct": 0, "source": "test"},
            ])
        store.upsert_daily_bars(rows)
        with store.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO market_effect_index_daily
                (trade_date, code, close, source, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                [(trade_date, "000985.CSI", 1000 + index, "test") for index, trade_date in enumerate(dates)],
            )

        service._store_pool(dates[-2], "ztgc", {"rows": [{"code": "000002"}], "source": "tushare", "api": "limit", "coverage": 1.0})
        service._store_pool(dates[-1], "ztgc", {"rows": [{"code": "000002"}], "source": "tushare", "api": "limit", "coverage": 1.0})
        snapshot = service._derive_tushare_strong_pool(dates[-1])

        codes = {row["code"] for row in snapshot["rows"]}
        self.assertEqual(snapshot["coverage"], 1.0)
        self.assertIn("000001", codes)
        self.assertIn("000002", codes)

    def test_collect_pools_uses_same_day_eastmoney_strong_pool_before_derivation(self) -> None:
        today = datetime.now().date().isoformat()
        router = DataSourceRouter()
        self.service.router = router

        def historical_pool(pool_type: str, trade_date: str) -> dict:
            if pool_type == "qsgc":
                return {"rows": [{"code": "000001"}], "source": "东方财富情绪池", "api": "eastmoney", "coverage": 1.0}
            return {"rows": [], "source": "Tushare", "api": "tushare", "coverage": 0.0}

        with (
            patch.object(router, "historical_market_pool", side_effect=historical_pool) as pool,
            patch.object(self.service, "_derive_tushare_strong_pool", side_effect=AssertionError("same-day qsgc should not derive")),
        ):
            snapshots = self.service.collect_pools(today)

        self.assertEqual(snapshots["qsgc"]["source"], "东方财富情绪池")
        self.assertEqual(snapshots["qsgc"]["rows"], 1)
        self.assertEqual(pool.call_count, 4)

    def test_latest_effects_uses_latest_scoreable_formal_day(self) -> None:
        weights = {"profit": {"打板胜率": 1.0}, "loss": {"炸板率": 1.0}}
        start = datetime(2026, 1, 1)
        with self.store.connect() as conn:
            conn.execute(
                "INSERT INTO market_effect_backtest_runs VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    "test-run", "market-profit-loss-v1", "2020-01-01", "2023-12-31", "2024-01-01", "2025-12-31",
                    "2026-01-01", "2026-12-31", 1.0, False, "通过", "{}",
                    market_profit_loss._json({"weights": weights, "model_enabled": False, "validation_status": "通过"}),
                ],
            )
            for index in range(122):
                trade_date = (start + timedelta(days=index)).strftime("%Y-%m-%d")
                metrics = {"limit_up_win_rate": index / 200, "broken_rate": index / 300}
                conn.execute(
                    "INSERT OR REPLACE INTO market_effect_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                    [trade_date, "正式冻结", 2, 1.0, 1.0, 1.0, "Tushare", market_profit_loss._json(metrics), "{}", "[]"],
                )
            partial_date = (start + timedelta(days=122)).strftime("%Y-%m-%d")
            conn.execute(
                "INSERT OR REPLACE INTO market_effect_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                [partial_date, "部分可用", 2, 1.0, 0.0, 0.0, "Tushare", market_profit_loss._json({}), "{}", "[]"],
            )

        effects = self.service.latest_effects()

        self.assertEqual(effects.as_of.date().isoformat(), (start + timedelta(days=121)).strftime("%Y-%m-%d"))
        self.assertEqual(effects.data_status, "研究观察")
        self.assertIsNotNone(effects.profit.score)
        self.assertIn("尚未形成可评分正式效应", "；".join(effects.warnings))


if __name__ == "__main__":
    unittest.main()
