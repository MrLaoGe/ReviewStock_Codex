from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
import duckdb
from unittest.mock import Mock, MagicMock

from apps.backend.xiaoxie3.market_crowding import (
    BOARD_WEIGHTS,
    MARKET_WEIGHTS,
    MarketCrowdingService,
    MarketCrowdingStore,
    aggregate_component_scores,
    crowding_level,
    crowding_trend,
    empirical_percentile,
    get_crowding_history,
    get_crowding_overview,
)


def test_completed_theme_repair_requires_daily_audit_and_preserves_existing():
    service = MarketCrowdingService.__new__(MarketCrowdingService)
    service.store = MagicMock()
    service.store.connect.return_value.__enter__.return_value.execute.return_value.fetchall.return_value = [("2026-10-08",)]
    service._audit_complete = Mock(side_effect=lambda day: day == "2026-10-09")
    service._load_daily_quote_rows = Mock(return_value=[{"code": "000001"}])
    service.theme_leadership = Mock()
    service.theme_leadership.calculate.return_value = [{"theme_name": "测试"}]
    result = service.repair_completed_theme_snapshots(["2026-10-08", "2026-10-09", "2026-10-12"])
    assert result == {"repaired_dates": ["2026-10-09"], "errors": []}
    service._load_daily_quote_rows.assert_called_once_with("2026-10-09")
    assert service.theme_leadership.calculate.call_args.args[:2] == ("2026-10-09", "正式日K")


def test_empirical_percentile_requires_120_completed_observations() -> None:
    assert empirical_percentile(10, range(119)) is None
    assert empirical_percentile(119, range(120)) == 100


def test_current_observation_is_not_implicitly_added_to_baseline() -> None:
    history = list(range(120))
    result = empirical_percentile(1_000, history)
    assert result == 100
    assert len(history) == 120


def test_stale_all_a_cache_is_overlaid_with_realtime_quotes(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    live_time = datetime.now(timezone(timedelta(hours=8))).replace(hour=11, minute=15, second=0, microsecond=0)
    stale_time = (live_time - timedelta(days=2)).timestamp()
    class EastmoneyStub:
        def all_a_quotes(self, **_kwargs):
            return (
                [{"f12": "600000", "f14": "浦发银行", "f2": 10.0, "f3": 0.0, "f124": stale_time},
                 {"f12": "600001", "f14": "旧样本", "f2": 10.0, "f3": 9.9, "f124": stale_time}],
                "东方财富全A缓存",
                True,
                172_800,
                {},
            )

    class SinaStub:
        def realtime_quotes(self, _codes):
            return (
                {"600000": {"f2": 10.8, "f3": 8.0, "sina_time": live_time.strftime("%Y-%m-%d %H:%M:%S")}},
                "新浪实时行情",
                False,
                None,
                {},
            )

    service.router = type("RouterStub", (), {"eastmoney": EastmoneyStub(), "sina": SinaStub()})()
    rows, status = service._quote_rows(ttl_seconds=900)

    assert rows[0]["close"] == 10.8
    assert status["data_date"] == live_time.date().isoformat()
    assert status["is_stale"] is False
    assert "新浪实时行情" in status["source"]
    assert len(rows) == 1
    assert status["excluded_stale_count"] == 1
    assert status["expected_quote_count"] == 2
    assert "排除" in status["fallback_errors"][0]


def test_missing_factors_are_reweighted_and_below_70_percent_returns_null() -> None:
    histories = {key: list(range(120)) for key in MARKET_WEIGHTS}
    raw = {key: 100.0 for key in MARKET_WEIGHTS}
    raw["top5_amount_concentration"] = None
    score, coverage, components = aggregate_component_scores(raw, histories, MARKET_WEIGHTS)
    assert score is not None
    assert coverage == pytest.approx(0.70)
    assert next(item for item in components if item["id"] == "top5_amount_concentration")["available"] is False

    raw["comovement"] = None
    score, coverage, _components = aggregate_component_scores(raw, histories, MARKET_WEIGHTS)
    assert score is None
    assert coverage == pytest.approx(0.60)


@pytest.mark.parametrize(
    ("score", "level"),
    [(None, "数据不足"), (0, "冷清"), (19.99, "冷清"), (20, "正常"), (50, "升温"), (70, "拥挤"), (85, "高度拥挤"), (95, "极端拥挤"), (100, "极端拥挤")],
)
def test_level_boundaries(score: float | None, level: str) -> None:
    assert crowding_level(score) == level


def test_five_day_trend_requires_more_than_five_points() -> None:
    assert crowding_trend(55, 50) == "持平"
    assert crowding_trend(55.01, 50) == "升温"
    assert crowding_trend(44.99, 50) == "降温"


def test_crowding_overview_degrades_when_duckdb_file_is_locked(monkeypatch) -> None:
    def locked_service():
        raise duckdb.IOException('IO Error: Cannot open file "market_crowding.duckdb": File is already open')

    monkeypatch.setattr("apps.backend.xiaoxie3.market_crowding.get_market_crowding_service", locked_service)

    overview = get_crowding_overview()

    assert overview["snapshot_type"] == "暂不可用"
    assert overview["market"]["source_status"] == "DuckDB文件占用"
    assert overview["warnings"]


def test_crowding_history_returns_empty_points_when_duckdb_file_is_locked(monkeypatch) -> None:
    class LockedStore:
        def history(self, *_args, **_kwargs):
            raise duckdb.IOException('IO Error: Cannot open file "market_crowding.duckdb": File is already open')

    class LockedService:
        store = LockedStore()

    monkeypatch.setattr("apps.backend.xiaoxie3.market_crowding.get_market_crowding_service", lambda: LockedService())

    history = get_crowding_history("market", "all-a", 60)

    assert history["points"] == []


def _seed_market(store: MarketCrowdingStore, days: int = 200, stocks: int = 20) -> tuple[str, list[dict]]:
    codes = [f"{600000 + index:06d}" for index in range(stocks)]
    store.upsert_master(
        [
            {
                "code": code,
                "name": f"样本{index}",
                "exchange": "SH",
                "sw1_code": "801080.SI",
                "sw1_name": "电子",
                "is_st": False,
                "is_active": True,
                "source": "test",
            }
            for index, code in enumerate(codes)
        ]
    )
    start = date(2025, 1, 1)
    bars: list[dict] = []
    for day_index in range(days):
        trading_date = (start + timedelta(days=day_index)).isoformat()
        for stock_index, code in enumerate(codes):
            change = ((day_index + stock_index) % 11 - 5) * 0.18
            close = 10 + stock_index * 0.2 + day_index * 0.015 + change * 0.03
            bars.append(
                {
                    "trade_date": trading_date,
                    "code": code,
                    "open": close - 0.05,
                    "high": close + 0.10,
                    "low": close - 0.10,
                    "close": close,
                    "volume": 1_000_000 + stock_index * 10_000,
                    "amount": (80_000_000 + day_index * 300_000) * (1 + stock_index / 40),
                    "turnover_rate": 1.0 + stock_index * 0.04 + (day_index % 7) * 0.03,
                    "change_pct": change,
                    "pe_ttm": 12 + stock_index,
                    "pb": 1.2 + stock_index * 0.03,
                    "float_market_cap": 10_000_000_000 + stock_index * 100_000_000,
                    "source": "test",
                    "source_status": "formal",
                }
            )
    store.upsert_daily_bars(bars)
    store.replace_membership_intervals(
        "industry",
        [
            {
                "board_code": "801080.SI",
                "board_name": "电子",
                "stock_code": code,
                "valid_from": start.isoformat(),
                "valid_to": None,
                "is_reconstructed": False,
                "source": "test",
            }
            for code in codes
        ],
    )
    target = (start + timedelta(days=days - 1)).isoformat()
    quotes = [
        {
            "code": code,
            "name": f"样本{index}",
            "close": 13 + index * 0.2,
            "open": 12.9 + index * 0.2,
            "high": 13.1 + index * 0.2,
            "low": 12.8 + index * 0.2,
            "volume": 1_000_000,
            "amount": 100_000_000 * (1 + index / 40),
            "turnover_rate": 1.5 + index * 0.05,
            "change_pct": ((index % 5) - 2) * 0.4,
            "pe_ttm": 12 + index,
            "pb": 1.2 + index * 0.03,
            "float_market_cap": 10_000_000_000,
            "sw1_code": "801080.SI",
            "sw1_name": "电子",
            "history_days": days,
            "source": "test",
        }
        for index, code in enumerate(codes)
    ]
    return target, quotes


def test_synthetic_market_board_and_stock_scores(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store)
    service = MarketCrowdingService(store)
    store.replace_watchlist(["600000"])

    market = service._market_item(target, "正式日K", f"{target}T15:20:00+08:00", None, "test", [])
    assert market["score"] is not None
    assert market["coverage"] == 1
    assert market["raw_concentration"] is not None

    industries = service._board_items(target, "正式日K", f"{target}T15:20:00+08:00", quotes, "industry")
    assert len(industries) == 1
    assert industries[0]["scope_type"] == "board_industry"
    assert industries[0]["member_count"] == 20
    assert industries[0]["score"] is not None
    assert set(item["id"] for item in industries[0]["components"]) == set(BOARD_WEIGHTS)

    stocks = service._stock_items(target, "正式日K", f"{target}T15:20:00+08:00", quotes)
    assert len(stocks) == 1
    assert stocks[0]["scope_id"] == "600000"
    assert stocks[0]["score"] is not None


def test_board_rankings_return_top_twelve(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store, stocks=120)
    board_rows = []
    for board_index in range(12):
        board_code = f"801{board_index:03d}.SI"
        board_name = f"行业{board_index:02d}"
        for stock_index in range(board_index * 10, board_index * 10 + 10):
            code = f"{600000 + stock_index:06d}"
            board_rows.append(
                {
                    "board_code": board_code,
                    "board_name": board_name,
                    "stock_code": code,
                    "valid_from": "2025-01-01",
                    "valid_to": None,
                    "is_reconstructed": False,
                    "source": "test",
                }
            )
            quotes[stock_index]["sw1_code"] = board_code
            quotes[stock_index]["sw1_name"] = board_name
    store.replace_membership_intervals("industry", board_rows)
    service = MarketCrowdingService(store)

    industries = service._board_items(target, "正式日K", f"{target}T15:20:00+08:00", quotes, "industry")

    assert len(industries) == 12


def test_intraday_estimate_keeps_watchlist_on_formal_daily_k(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store)
    service = MarketCrowdingService(store)
    store.replace_watchlist(["600000"])

    official = service.refresh("recalculate")
    assert official["watchlist"][0]["snapshot_type"] == "正式日K"
    assert official["watchlist"][0]["trade_date"] == target

    monkeypatch.setattr(
        service,
        "_quote_rows",
        lambda _ttl: (
            quotes,
            {
                "source": "test-realtime",
                "cache_hit": False,
                "count": len(quotes),
                "data_date": target,
                "captured_at": f"{target}T10:15:00+08:00",
                "is_stale": False,
            },
        ),
    )
    estimate = service.refresh("estimate")

    assert estimate["market"]["snapshot_type"] == "盘中估算"
    assert all(item["snapshot_type"] == "盘中估算" for item in estimate["industry_rankings"])
    assert estimate["watchlist"][0]["snapshot_type"] == "正式日K"
    assert estimate["watchlist"][0]["trade_date"] == target
    assert estimate["update_policy"]["market_board_interval_minutes"] == 15
    with store.connect() as conn:
        stock_estimates = conn.execute(
            "SELECT COUNT(*) FROM crowding_scores WHERE scope_type='stock' AND snapshot_type='盘中估算'"
        ).fetchone()[0]
    assert stock_estimates == 0


def test_stock_history_excludes_legacy_intraday_estimates(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store)
    service = MarketCrowdingService(store)
    store.replace_watchlist(["600000"])
    formal = service._stock_items(target, "正式日K", f"{target}T15:20:00+08:00", quotes)[0]
    store.save_score({**formal, "snapshot_type": "盘中估算", "as_of": f"{target}T10:15:00+08:00"})

    history = store.history("stock", "600000", 60)

    assert history
    assert all(item["snapshot_type"] == "正式日K" for item in history)


def test_watchlist_refresh_does_not_recompute_market_or_boards(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, _quotes = _seed_market(store)
    store.replace_watchlist(["600000"])
    service = MarketCrowdingService(store)
    monkeypatch.setattr(service, "_latest_completed_trade_date", lambda: target)
    monkeypatch.setattr(service, "_market_item", lambda *_args, **_kwargs: pytest.fail("market recomputed"))
    monkeypatch.setattr(service, "_board_items", lambda *_args, **_kwargs: pytest.fail("boards recomputed"))
    service.snapshot_dir.mkdir(parents=True, exist_ok=True)
    official = service._empty_overview()
    official.update({"trade_date": target, "snapshot_type": "正式日K", "watchlist": []})
    (service.snapshot_dir / "official-latest.json").write_text(
        json.dumps(official, ensure_ascii=False), encoding="utf-8"
    )

    result = service.refresh_watchlist()

    assert result["watchlist"][0]["scope_id"] == "600000"
    assert result["watchlist"][0]["snapshot_type"] == "正式日K"
    assert result["watchlist"][0]["trade_date"] == target


def test_overview_prefers_newer_official_snapshot_over_estimate(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    service.snapshot_dir.mkdir(parents=True, exist_ok=True)

    estimate = service._empty_overview()
    estimate.update({
        "trade_date": "2026-08-03",
        "as_of": "2026-08-03T15:05:00+08:00",
        "snapshot_type": "????",
        "watchlist": [],
    })
    official = service._empty_overview()
    official.update({
        "trade_date": "2026-08-04",
        "as_of": "2026-08-04T15:20:00+08:00",
        "snapshot_type": "???K",
        "watchlist": [],
    })
    (service.snapshot_dir / "estimate-latest.json").write_text(json.dumps(estimate, ensure_ascii=False), encoding="utf-8")
    (service.snapshot_dir / "official-latest.json").write_text(json.dumps(official, ensure_ascii=False), encoding="utf-8")

    overview = service.overview()

    assert overview["trade_date"] == "2026-08-04"
    assert overview["snapshot_type"] == "???K"


def test_overview_keeps_newer_stale_estimate_over_older_official(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    service.snapshot_dir.mkdir(parents=True, exist_ok=True)

    estimate = service._empty_overview()
    estimate.update({
        "trade_date": "2026-08-04",
        "as_of": "2026-08-04T14:47:00+08:00",
        "snapshot_type": "????",
        "watchlist": [],
    })
    official = service._empty_overview()
    official.update({
        "trade_date": "2026-08-03",
        "as_of": "2026-08-03T15:20:00+08:00",
        "snapshot_type": "???K",
        "watchlist": [],
    })
    (service.snapshot_dir / "estimate-latest.json").write_text(json.dumps(estimate, ensure_ascii=False), encoding="utf-8")
    (service.snapshot_dir / "official-latest.json").write_text(json.dumps(official, ensure_ascii=False), encoding="utf-8")

    overview = service.overview()

    assert overview["trade_date"] == "2026-08-04"
    assert overview["snapshot_type"] == "????"


def test_watchlist_add_returns_pending_and_preserves_history(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store)
    service = MarketCrowdingService(store)

    def fake_backfill(codes, days=120):
        assert codes == ["600000"]
        store.save_stock_backfill_status("600000", "pending", days, 0, days)
        return ["600000"]

    monkeypatch.setattr(service, "_enqueue_stock_backfills", fake_backfill)

    result = service.set_watchlist(["600000"])
    overview = service.overview()
    assert result["pending_backfills"] == ["600000"]
    assert overview["watchlist"][0]["backfill_status"] == "pending"
    assert overview["watchlist"][0]["history_points"] == 0

    formal = service._stock_items(target, "正式日K", f"{target}T15:20:00+08:00", quotes)[0]
    store.save_score(formal)
    count_before = store.stock_score_counts(["600000"], [target])["600000"]
    missing_before = store.missing_stock_score_dates("600000", [target])

    result_backfill = service.backfill_watchlist_stock_history("600000", days=1)
    count_after = store.stock_score_counts(["600000"], [target])["600000"]
    missing_after = store.missing_stock_score_dates("600000", [target])

    assert result_backfill["status"] in {"done", "partial"}
    assert count_before == 1
    assert count_after == 1
    assert missing_before == []
    assert missing_after == []
    assert store.history("stock", "600000", 1)


def test_intraday_quotes_do_not_overwrite_formal_daily_bars(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_market(store, days=2, stocks=1)
    with store.connect() as conn:
        formal_before = conn.execute("SELECT close FROM daily_bars WHERE trade_date=? AND code='600000'", [target]).fetchone()[0]
    captured_at = __import__("datetime").datetime.fromisoformat(f"{target}T10:05:00+08:00")
    store.save_intraday_quotes([{**quotes[0], "close": 99.0}], captured_at)
    with store.connect() as conn:
        formal_after = conn.execute("SELECT close FROM daily_bars WHERE trade_date=? AND code='600000'", [target]).fetchone()[0]
        estimate = conn.execute("SELECT close FROM intraday_quotes WHERE code='600000'").fetchone()[0]
    assert formal_after == formal_before
    assert estimate == 99.0


def test_tushare_date_batch_is_complete_without_lower_priority_calls(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    trade_date = "2026-07-29"
    daily = [
        {
            "code": code, "trade_date": trade_date, "open": 10, "high": 11, "low": 9,
            "close": 10.5, "pre_close": 10, "change_pct": 5, "volume": 1_000,
            "amount": 10_000, "source": "tushare",
        }
        for code in ("600000", "000001")
    ]
    basic = [
        {
            "code": code, "trade_date": trade_date, "turnover_rate": 1.2,
            "turnover_rate_f": 2.1, "pe_ttm": 12, "pb": 1.5,
            "float_market_cap": 10_000_000, "source": "tushare",
        }
        for code in ("600000", "000001")
    ]
    adj = [
        {"code": code, "trade_date": trade_date, "adj_factor": 1.1, "source": "tushare"}
        for code in ("600000", "000001")
    ]
    monkeypatch.setattr(service.router.tushare, "daily", lambda _date: (daily, "tushare", "daily", {}))
    monkeypatch.setattr(service.router.tushare, "daily_basic", lambda _date: (basic, "tushare", "daily_basic", {}))
    monkeypatch.setattr(service.router.tushare, "adj_factors", lambda _date: (adj, "tushare", "adj_factor", {}))
    monkeypatch.setattr(
        service.router.zhitu,
        "daily_history",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不应调用低优先级来源")),
    )

    result = service._backfill_trade_date(trade_date)

    assert result["status"] == "已完成"
    assert result["rows"] == 2
    with store.connect() as conn:
        row = conn.execute(
            "SELECT turnover_rate, adj_factor, ohlcv_source, basic_source, adj_source FROM daily_bars LIMIT 1"
        ).fetchone()
        route_audits = conn.execute(
            "SELECT COUNT(*) FROM data_source_audit WHERE source='market-data-router' AND status='完成'"
        ).fetchone()[0]
    assert row == (1.2, 1.1, "tushare:daily", "tushare:daily_basic", "tushare:adj_factor")
    assert route_audits == 3


def test_concept_membership_refresh_reuses_latest_valid_snapshot_when_source_returns_no_members(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    with store.connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO board_memberships VALUES (?, 'concept', ?, ?, ?, TRUE, ?)",
            [
                ("2026-07-30", "GN001", "旧概念A", f"600{index:03d}", "zhituapi")
                for index in range(10)
            ],
        )

    class TushareStub:
        def api(self, *_args, **_kwargs):
            raise RuntimeError("permission")

    class ZhituStub:
        def sector_list(self):
            return ([{"dm": "GN999", "mc": "GN新概念"}], "zhituapi", "sector_list", {})

        def sector_members(self, _name):
            return ([], "zhituapi", "sector_members", {})

    class EastmoneyStub:
        pass

    service.router = type("RouterStub", (), {"tushare": TushareStub(), "zhitu": ZhituStub(), "eastmoney": EastmoneyStub()})()

    result = service.refresh_concept_memberships()

    assert result["status"] == "缓存复用"
    assert result["trade_date"] == "2026-07-30"
    assert result["boards"] == 1
    assert result["members"] == 10
    assert any("复用最近一次有效概念成员快照" in item for item in result["warnings"])
    with store.connect() as conn:
        current_members = conn.execute("SELECT COUNT(*) FROM board_memberships WHERE board_type='concept'").fetchone()[0]
        audit = conn.execute(
            "SELECT status, row_count, expected_count, fallback_reason FROM data_source_audit WHERE api='concept_memberships'"
        ).fetchone()
    assert current_members == 10
    assert audit == ("缓存复用", 10, 10, "本轮概念成分刷新未取得有效成员，复用最近一次有效概念成员快照")


def test_history_progress_requires_120_bars_and_null_score_has_no_direction(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, _quotes = _seed_market(store, days=2, stocks=1)
    service = MarketCrowdingService(store)

    progress = service.bootstrap_status()
    assert progress["completed_stocks"] == 0
    assert progress["total_stocks"] == 1

    market = service._market_item(target, "正式日K", f"{target}T15:20:00+08:00", None, "test", [])
    assert market["score"] is None
    assert market["side"] == "中性"


def test_bootstrap_status_reconciles_stale_progress_with_warehouse(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    service = MarketCrowdingService(store)
    service.progress_path.write_text(
        json.dumps({"status": "已完成", "target_trade_date": "2026-08-07", "completed_sessions": 30, "errors": []}),
        encoding="utf-8",
    )
    trade_date = "2026-08-10"
    store.upsert_daily_bars(
        [
            {
                "trade_date": trade_date,
                "code": f"{600000 + index:06d}",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1_000,
                "amount": 10_000,
                "turnover_rate": 1.2,
                "adj_factor": 1.1,
                "float_market_cap": 10_000_000,
                "source": "market-data-router",
                "source_status": "正式回补",
            }
            for index in range(3)
        ]
    )
    for api in ("daily", "daily_basic", "adj_factor"):
        store.record_source_audit(trade_date, "market-data-router", api, 3, 3, "完成")
    service.snapshot_dir.mkdir(parents=True, exist_ok=True)
    (service.snapshot_dir / "official-latest.json").write_text(
        json.dumps({"trade_date": trade_date, "as_of": f"{trade_date}T15:20:00+08:00"}),
        encoding="utf-8",
    )

    progress = service.bootstrap_status()

    assert progress["target_trade_date"] == trade_date
    assert progress["warehouse_trade_date"] == trade_date
    assert progress["snapshot_trade_date"] == trade_date
    assert progress["latest_audit_complete"] is True
    assert progress["latest_coverage"] == 1


def test_bootstrap_status_counts_completed_stocks_with_active_universe(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    active_code = "600000"
    stale_code = "600001"
    store.upsert_master(
        [
            {"code": active_code, "name": "active", "exchange": "SH", "is_active": True, "is_st": False, "source": "test"},
            {"code": stale_code, "name": "stale", "exchange": "SH", "is_active": False, "is_st": False, "source": "test"},
        ]
    )
    start = date(2026, 1, 1)
    rows = []
    for offset in range(120):
        trade_date = (start + timedelta(days=offset)).isoformat()
        for code in (active_code, stale_code):
            rows.append(
                {
                    "trade_date": trade_date,
                    "code": code,
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10,
                    "volume": 1,
                    "amount": 1,
                    "source": "test",
                    "source_status": "formal",
                }
            )
    store.upsert_daily_bars(rows)

    progress = MarketCrowdingService(store).bootstrap_status()

    assert progress["completed_stocks"] == 1
    assert progress["total_stocks"] == 1


def test_watchlist_rejects_invalid_unknown_and_more_than_30(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    store.upsert_master([{"code": "600000", "name": "浦发银行", "exchange": "SH", "is_active": True, "source": "test"}])
    service = MarketCrowdingService(store)
    assert service.set_watchlist(["600000", "600000"])["codes"] == ["600000"]
    with pytest.raises(ValueError, match="无效A股代码"):
        service.set_watchlist(["123"])
    with pytest.raises(ValueError, match="不存在"):
        service.set_watchlist(["600001"])
    with pytest.raises(ValueError, match="最多30只"):
        service.set_watchlist([f"{600000 + index:06d}" for index in range(31)])
