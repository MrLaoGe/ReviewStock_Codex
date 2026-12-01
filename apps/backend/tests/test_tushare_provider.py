from __future__ import annotations

import json

import pytest

from apps.backend.xiaoxie3.data_sources.providers import tushare as tushare_module
from apps.backend.xiaoxie3.data_sources.providers.tushare import (
    TusharePermissionError,
    TushareProvider,
)


def test_token_precedence_environment_then_tushare_config(tmp_path, monkeypatch) -> None:
    token_file = tmp_path / "token.json"
    token_file.write_text(
        json.dumps({"tushare": ["token=config-token"]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(tushare_module, "TOKEN_FILE", token_file)
    provider = TushareProvider()

    monkeypatch.setenv("TUSHARE_TOKEN", "environment-token")
    assert provider.read_token() == "environment-token"
    monkeypatch.delenv("TUSHARE_TOKEN")
    assert provider.read_token() == "config-token"

    token_file.write_text(json.dumps({"tushare": "plain-config-token"}), encoding="utf-8")
    assert provider.read_token() == "plain-config-token"


def test_daily_and_daily_basic_convert_tushare_units(monkeypatch) -> None:
    provider = TushareProvider()

    def fake_api(api_name, _params, _fields, **_kwargs):
        if api_name == "daily":
            rows = [{
                "ts_code": "600000.SH", "trade_date": "20260729", "open": 10, "high": 11,
                "low": 9, "close": 10.5, "pre_close": 10, "pct_chg": 5,
                "vol": 123.5, "amount": 456.7,
            }]
        else:
            rows = [{
                "ts_code": "600000.SH", "trade_date": "20260729", "turnover_rate": 1.2,
                "turnover_rate_f": 2.3, "volume_ratio": 1.1, "pe": 12, "pe_ttm": 13,
                "pb": 1.5, "total_share": 100, "float_share": 80, "free_share": 60,
                "total_mv": 1_000, "circ_mv": 800,
            }]
        return rows, "tushare", f"tushare:{api_name}", {}

    monkeypatch.setattr(provider, "api", fake_api)
    daily, *_ = provider.daily("2026-07-29")
    basic, *_ = provider.daily_basic("2026-07-29")

    assert daily[0]["code"] == "600000"
    assert daily[0]["volume"] == 12_350
    assert daily[0]["amount"] == 456_700
    assert basic[0]["total_share"] == 1_000_000
    assert basic[0]["total_market_cap"] == 10_000_000
    assert basic[0]["float_market_cap"] == 8_000_000


def test_permission_error_is_not_retried(monkeypatch) -> None:
    provider = TushareProvider()
    monkeypatch.setattr(provider, "read_token", lambda: "test-token")
    monkeypatch.setattr(provider, "_wait_for_slot", lambda: None)
    calls = 0

    class Response:
        @staticmethod
        def read() -> bytes:
            return json.dumps({"code": 40203, "msg": "抱歉，您没有接口访问权限"}).encode("utf-8")

    def fake_urlopen(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return Response()

    monkeypatch.setattr(tushare_module.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(TusharePermissionError):
        provider.api("ths_index", attempts=4)
    assert calls == 1
