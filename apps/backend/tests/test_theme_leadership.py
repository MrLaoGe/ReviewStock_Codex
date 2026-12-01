from __future__ import annotations

from datetime import date, timedelta

import duckdb

from apps.backend.xiaoxie3.market_crowding import MarketCrowdingStore
from apps.backend.xiaoxie3.theme_leadership import (
    METHOD_VERSION,
    ThemeLeadershipService,
    aggregate_theme_signals,
    canonical_theme_name,
    cross_section_signal,
    get_theme_calendar,
    theme_is_eligible,
)


def test_theme_filter_removes_labels_and_keeps_industry_chain_themes() -> None:
    for name in ("半导体", "机器人", "商业航天", "AI应用", "存储芯片", "PCB"):
        assert theme_is_eligible(name)
    for name in (
        "甘肃国企改革", "国家大基金持股", "融资融券", "高价股", "宁夏板块", "ST板块",
        "春节", "业绩爆雷", "龙虎榜热门", "优先股", "中特估", "沪台通",
    ):
        assert not theme_is_eligible(name)
    assert canonical_theme_name("存储芯片") == "半导体"
    assert canonical_theme_name("Kimi") == "AI应用"
    assert canonical_theme_name("电子布") == "PCB"
    assert canonical_theme_name("节水灌溉") == "水利建设"


def test_cross_section_signal_and_missing_factor_coverage() -> None:
    peers = [1, 2, 3, 4, 5]
    assert cross_section_signal(1, peers) == -1
    assert cross_section_signal(5, peers) == 1
    score, coverage = aggregate_theme_signals(
        {
            "relative_return": 1,
            "breadth": 1,
            "turnover_attention": None,
            "leader_contribution": 1,
            "persistence": None,
        }
    )
    assert coverage == 0.70
    assert score == 1


def test_theme_calendar_degrades_when_duckdb_file_is_locked(monkeypatch) -> None:
    def locked_service():
        raise duckdb.IOException('IO Error: Cannot open file "market_crowding.duckdb": File is already open')

    monkeypatch.setattr("apps.backend.xiaoxie3.market_crowding.get_market_crowding_service", locked_service)

    calendar = get_theme_calendar(days=60)

    assert calendar["available_days"] == 0
    assert calendar["days"] == []
    assert calendar["warnings"]


def test_source_concepts_merge_and_deduplicate_into_canonical_theme(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    with store.connect() as conn:
        conn.executemany(
            "INSERT INTO board_memberships VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("2026-08-03", "concept", "BK001", "存储芯片", "600001", True, "test"),
                ("2026-08-03", "concept", "BK001", "存储芯片", "600002", True, "test"),
                ("2026-08-03", "concept", "BK002", "半导体设备", "600002", True, "test"),
                ("2026-08-03", "concept", "BK002", "半导体设备", "600003", True, "test"),
                ("2026-08-03", "concept", "BK003", "业绩爆雷", "600004", True, "test"),
            ],
        )
    service = ThemeLeadershipService(store)
    memberships, expected, _source = service._concept_memberships()

    semiconductor_codes = {
        stock_code
        for theme_id, theme_name, stock_code in memberships
        if theme_id == "theme:半导体" and theme_name == "半导体"
    }
    assert semiconductor_codes == {"600001", "600002", "600003"}
    assert expected["theme:半导体"] == 3
    assert all(theme_name != "业绩爆雷" for _theme_id, theme_name, _stock_code in memberships)


def _seed_theme_market(store: MarketCrowdingStore) -> tuple[str, list[dict]]:
    theme_names = ["半导体", "机器人", "商业航天", "AI应用", "白酒", "PCB"]
    theme_changes = [5.0, 3.5, 2.0, -1.0, -3.0, -5.0]
    codes = [f"{600000 + index:06d}" for index in range(len(theme_names) * 10)]
    store.upsert_master(
        [
            {
                "code": code,
                "name": f"样本{index}",
                "exchange": "SH",
                "is_st": False,
                "is_active": True,
                "source": "test",
            }
            for index, code in enumerate(codes)
        ]
    )
    start = date(2026, 7, 27)
    bars = []
    for day_index in range(3):
        trade_date = (start + timedelta(days=day_index)).isoformat()
        for theme_index, change in enumerate(theme_changes):
            for member_index in range(10):
                code = codes[theme_index * 10 + member_index]
                bars.append(
                    {
                        "trade_date": trade_date,
                        "code": code,
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10 + change / 10,
                        "volume": 1_000_000,
                        "amount": 80_000_000 + theme_index * 10_000_000 + member_index * 100_000,
                        "turnover_rate": 1.5 + theme_index * 0.1,
                        "change_pct": change,
                        "source": "test",
                        "source_status": "formal",
                    }
                )
    store.upsert_daily_bars(bars)
    target = (start + timedelta(days=3)).isoformat()
    membership_rows = []
    for theme_index, theme_name in enumerate(theme_names):
        for member_index in range(10):
            membership_rows.append(
                (
                    target,
                    "concept",
                    f"BK{theme_index:04d}",
                    theme_name,
                    codes[theme_index * 10 + member_index],
                    True,
                    "test",
                )
            )
    with store.connect() as conn:
        conn.executemany(
            "INSERT INTO board_memberships VALUES (?, ?, ?, ?, ?, ?, ?)",
            membership_rows,
        )
    quotes = []
    for theme_index, change in enumerate(theme_changes):
        for member_index in range(10):
            code = codes[theme_index * 10 + member_index]
            quotes.append(
                {
                    "code": code,
                    "name": f"样本{theme_index}-{member_index}",
                    "close": 10 + change / 10,
                    "amount": 100_000_000 + theme_index * 20_000_000 + member_index * 100_000,
                    "turnover_rate": 2 + theme_index * 0.1,
                    "change_pct": change,
                }
            )
    return target, quotes


def test_theme_calendar_ranks_both_sides_and_prefers_official(tmp_path) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    target, quotes = _seed_theme_market(store)
    service = ThemeLeadershipService(store)

    estimate = service.calculate(target, "盘中估算", f"{target}T10:15:00+08:00", quotes)
    assert len(estimate) == 6
    assert max(estimate, key=lambda item: item["attack_score"])["theme_name"] == "半导体"
    assert max(estimate, key=lambda item: item["decline_score"])["theme_name"] == "PCB"

    service.calculate(target, "正式日K", f"{target}T15:20:00+08:00", quotes)
    calendar = service.calendar(60)

    assert calendar["method_version"] == METHOD_VERSION
    assert calendar["available_days"] == 1
    assert calendar["days"][0]["snapshot_type"] == "official"
    assert calendar["days"][0]["leaders"][0]["theme_name"] == "半导体"
    assert calendar["days"][0]["laggards"][0]["theme_name"] == "PCB"
    assert len(calendar["days"][0]["leaders"]) == 5
    assert len(calendar["days"][0]["laggards"]) == 5
    assert calendar["days"][0]["leaders"][0]["data_quality"]["membership_mode"] == "current_reconstructed"
