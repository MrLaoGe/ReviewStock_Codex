from __future__ import annotations

from types import SimpleNamespace

from apps.backend.xiaoxie3 import data_audit
from apps.backend.xiaoxie3.contracts import DataAuditItem
from apps.backend.xiaoxie3.market_crowding import MarketCrowdingStore


def test_market_crowding_probe_uses_tushare_token_and_lightweight_probe(tmp_path, monkeypatch) -> None:
    store = MarketCrowdingStore(tmp_path / "crowding.duckdb")
    monkeypatch.setattr(
        data_audit,
        "get_data_source_router",
        lambda: SimpleNamespace(
            tushare=SimpleNamespace(
                read_token=lambda: "plain-token",
                trade_calendar=lambda start_date, end_date: ([{"trade_date": start_date, "is_open": True}], "tushare", "trade_cal", {}),
            )
        ),
    )
    monkeypatch.setattr("apps.backend.xiaoxie3.market_crowding.MarketCrowdingStore", lambda: store)

    item = next(item for item in data_audit.DATA_AUDIT_MATRIX if item.data_id == "market_crowding")
    result = data_audit._probe_item(item)

    assert result.data_id == "market_crowding"
    assert result.source == "tushare"
    assert result.status == "部分可用"
    assert "trade_cal" in result.evidence_summary


def test_tushare_market_data_probe_checks_plain_tushare_token(monkeypatch) -> None:
    monkeypatch.setattr(
        data_audit,
        "get_data_source_router",
        lambda: SimpleNamespace(
            tushare=SimpleNamespace(
                read_token=lambda: "plain-token",
                trade_calendar=lambda start_date, end_date: (
                    [{"trade_date": "2026-08-10", "is_open": True}],
                    "tushare",
                    "tushare:trade_cal",
                    {},
                ),
                stock_basic=lambda _list_status: ([{"code": "600000"}], "tushare", "tushare:stock_basic", {}),
                daily_basic=lambda _trade_date: ([{"code": "600000"}], "tushare", "tushare:daily_basic", {}),
            )
        ),
    )

    item = next(item for item in data_audit.DATA_AUDIT_MATRIX if item.data_id == "tushare_market_data")
    result = data_audit._probe_item(item)

    assert result.status == "可用"
    assert result.source == "tushare"
    assert result.field_status == ["trade_cal", "stock_basic", "daily_basic"]
    assert "plain-token" not in result.evidence_summary


def test_tushare_market_data_probe_reports_missing_plain_token(monkeypatch) -> None:
    monkeypatch.setattr(
        data_audit,
        "get_data_source_router",
        lambda: SimpleNamespace(tushare=SimpleNamespace(read_token=lambda: "")),
    )

    item = next(item for item in data_audit.DATA_AUDIT_MATRIX if item.data_id == "tushare_market_data")
    result = data_audit._probe_item(item)

    assert result.status == "缺凭证"
    assert result.source == "tushare"
