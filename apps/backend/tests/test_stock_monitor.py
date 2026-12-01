from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.backend.xiaoxie3 import stock_monitor
from apps.backend.xiaoxie3.contracts import StockMonitorCreate, StockMonitorUpdate
from apps.backend.xiaoxie3.data_sources import DataResult, DataSourceMetadata
from apps.backend.xiaoxie3.database import Base, StockMonitorAlertModel, StockMonitorModel


class FakeRouter:
    def __init__(self, quote: DataResult, minute: DataResult, eastmoney=None):
        self.quote = quote
        self.minute = minute
        self.eastmoney = eastmoney

    def get(self, data_id: str, _params: dict, _policy):
        return self.quote if data_id == "realtime_quotes" else self.minute


class FakeEastmoney:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def trends_5m(self, _code: str):
        return self.rows, False, None, {}


TEST_DATE = date.today().isoformat()


def usable_quote(latest: float, *, name: str = "测试股票", trade_date: str = TEST_DATE, status: str = "可用") -> DataResult:
    return DataResult(
        data_id="realtime_quotes",
        status=status,
        source="测试行情",
        data={"code": "600000", "name": name, "latest": latest, "change_pct": 1.2, "trade_date": trade_date},
        metadata=DataSourceMetadata(warnings=[]),
    )


def minute_data(*rows: dict) -> DataResult:
    return DataResult(
        data_id="minute_5m",
        status="可用",
        source="测试分钟线",
        data=list(rows),
        metadata=DataSourceMetadata(warnings=[]),
    )


def unavailable_minute() -> DataResult:
    return DataResult(
        data_id="minute_5m",
        status="不可用",
        source="知兔/同花顺/东方财富",
        data=[],
        message="5 分钟分时未获取到有效样本。",
        metadata=DataSourceMetadata(warnings=["知兔分钟线响应为空"]),
    )


@pytest.fixture
def isolated_monitor(monkeypatch):
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(stock_monitor, "get_session", session_factory)
    monkeypatch.setattr(stock_monitor, "create_notification", lambda *_args, **_kwargs: None)
    return session_factory


def seed_monitor(session_factory, **kwargs) -> int:
    values = {
        "owner_key": "local",
        "code": "600000",
        "pressure_price": 15.0,
        "stop_price": 13.0,
        "enabled": True,
        "updated_at": datetime.now(),
        **kwargs,
    }
    with session_factory() as session:
        row = StockMonitorModel(**values)
        session.add(row)
        session.commit()
        return row.id


def test_pair_number_rules() -> None:
    for value in (10.00, 10.11, 10.22, 10.99, 15.15, 124.24, 105.05):
        assert stock_monitor.is_pair_number(value) is True
    for value in (5.05, 12.34, 124.25):
        assert stock_monitor.is_pair_number(value) is False


def test_refresh_alerts_for_thresholds_extremes_and_pair_fields(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    quote = usable_quote(14.2)
    minute = minute_data(
        {"time": f"{TEST_DATE} 09:35:00", "open": 14.00, "high": 15.15, "low": 13.80},
        {"time": f"{TEST_DATE} 10:00:00", "open": 14.00, "high": 14.80, "low": 13.80},
    )
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    response = stock_monitor.refresh_stock_monitors()

    assert len(response.items) == 1
    assert response.items[0].latest == pytest.approx(14.2)
    assert response.items[0].high_price == pytest.approx(15.15)
    assert response.items[0].pressure_price == pytest.approx(15.0)
    assert response.items[0].stop_price == pytest.approx(13.0)
    assert response.items[0].pressure_status == "未突破"
    assert response.items[0].stop_status == "未跌破"
    assert response.items[0].pair_fields == ["open_price"]
    assert any(alert.trigger_basis == "日内最高价" for alert in response.alerts)
    assert any(alert.trigger_field == "open_price" and alert.alert_type == "对子数提醒" for alert in response.alerts)

    second = stock_monitor.refresh_stock_monitors()
    assert len(second.alerts) == len(response.alerts)


def test_threshold_role_switches_only_after_acknowledgement(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    quote = usable_quote(15.1)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 14.0, "high": 15.1, "low": 13.8})
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    response = stock_monitor.refresh_stock_monitors()
    alert = next(item for item in response.alerts if item.alert_type == "突破压力位")
    assert response.items[0].pressure_price == pytest.approx(15.0)
    assert response.items[0].stop_price == pytest.approx(13.0)

    assert stock_monitor.acknowledge_stock_monitor_alert(alert.id) is True
    persisted = stock_monitor.list_stock_monitors(refresh=False).items[0]
    assert persisted.pressure_price is None
    assert persisted.stop_price == pytest.approx(15.0)


def test_refresh_uses_high_resolution_intraday_extreme_and_name(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    quote = usable_quote(28.19, name="")
    minute = minute_data({"time": f"{date.today().isoformat()} 09:30:00", "open": 28.20, "high": 29.14, "low": 28.20, "close": 28.19})
    minute.source = "同花顺当日分时"
    eastmoney = FakeEastmoney([{"time": f"{date.today().isoformat()} 09:30:00", "name": "天通股份", "open": 28.20, "high": 29.22, "low": 28.20, "close": 28.19}])
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute, eastmoney))

    response = stock_monitor.refresh_stock_monitors()

    assert response.items[0].name == "天通股份"
    assert response.items[0].high_price == pytest.approx(29.22)
    assert any(alert.trigger_field == "high_price" and "29.22" in alert.message for alert in response.alerts)


def test_current_crossing_can_alert_again_after_returning_to_other_side(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 14.0, "high": 15.2, "low": 13.8})
    quote = usable_quote(15.1)
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))
    first = stock_monitor.refresh_stock_monitors()
    assert any(alert.alert_type == "突破压力位" and alert.trigger_field == "latest" for alert in first.alerts)
    first_alert = next(alert for alert in first.alerts if alert.alert_type == "突破压力位")
    stock_monitor.acknowledge_stock_monitor_alert(first_alert.id)

    quote.data["latest"] = 14.5
    second = stock_monitor.refresh_stock_monitors()
    stop_alert = next(alert for alert in second.alerts if alert.alert_type == "跌破支撑位")
    stock_monitor.acknowledge_stock_monitor_alert(stop_alert.id)
    quote.data["latest"] = 15.1
    third = stock_monitor.refresh_stock_monitors()
    assert sum(alert.alert_type == "突破压力位" for alert in third.alerts) == 1


def test_historical_extreme_does_not_repeat_after_threshold_role_switch(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 14.0, "high": 15.2, "low": 13.8})
    quote = usable_quote(15.1)
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    first = stock_monitor.refresh_stock_monitors()
    assert any(alert.alert_type == "突破压力位" for alert in first.alerts)
    threshold_alert = next(alert for alert in first.alerts if alert.alert_type == "突破压力位")
    stock_monitor.acknowledge_stock_monitor_alert(threshold_alert.id)
    second = stock_monitor.refresh_stock_monitors()

    assert not any(alert.alert_type == "跌破支撑位" for alert in second.alerts)
    assert len(second.alerts) == len(first.alerts) - 1


def test_pair_status_only_contains_current_pair_prices(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 14.01, "high": 14.8, "low": 13.8})
    quote = usable_quote(15.55)
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    first = stock_monitor.refresh_stock_monitors()
    assert first.items[0].pair_fields == ["latest"]

    quote.data["latest"] = 16.23
    second = stock_monitor.refresh_stock_monitors()
    assert second.items[0].pair_fields == []
    assert second.items[0].pair_status == ""


def test_pair_fields_prefer_open_when_extreme_matches_open(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 29.00, "high": 29.00, "low": 28.12})
    quote = usable_quote(28.42)
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    response = stock_monitor.refresh_stock_monitors()

    assert response.items[0].pair_fields == ["open_price"]


def test_daily_change_percent_falls_back_to_previous_close_and_keeps_zero(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 10.00, "high": 10.20, "low": 9.80})
    quote = usable_quote(10.0)
    quote.data = {
        "code": "600000",
        "name": "测试股票",
        "latest": 10.0,
        "previous_close": 10.0,
        "trade_date": TEST_DATE,
    }
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    response = stock_monitor.refresh_stock_monitors()

    assert response.items[0].change_pct == 0


def test_stale_quote_keeps_snapshot_and_does_not_trigger(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 14.0, "high": 14.8, "low": 13.8})
    live_quote = usable_quote(14.2)
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(live_quote, minute))
    first = stock_monitor.refresh_stock_monitors()
    assert first.items[0].latest == pytest.approx(14.2)

    stale_quote = usable_quote(20.0, status="过期")
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(stale_quote, minute))
    second = stock_monitor.refresh_stock_monitors()
    assert second.items[0].latest == pytest.approx(14.2)
    assert second.items[0].data_status == "过期"
    assert len(second.alerts) == len(first.alerts)


def test_live_quote_is_kept_when_minute_feed_is_empty(isolated_monitor, monkeypatch) -> None:
    seed_monitor(isolated_monitor)
    quote = usable_quote(18.26)
    quote.data.update({"open": 17.90, "high": 18.50, "low": 17.70, "previous_close": 17.00})
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, unavailable_minute()))

    response = stock_monitor.refresh_stock_monitors()

    item = response.items[0]
    assert item.latest == pytest.approx(18.26)
    assert item.open_price == pytest.approx(17.90)
    assert item.high_price == pytest.approx(18.50)
    assert item.low_price == pytest.approx(17.70)
    assert item.data_status == "部分可用"
    assert item.source == "测试行情"
    assert any("分钟" in warning for warning in item.warnings)


def test_validation_and_alert_retention(isolated_monitor) -> None:
    with pytest.raises(ValueError, match="至少填写"):
        stock_monitor.add_stock_monitor(StockMonitorCreate(code="600000"))
    with pytest.raises(ValueError, match="有效"):
        stock_monitor.add_stock_monitor(StockMonitorCreate(code="123456", pressure_price=10))
    with pytest.raises(ValueError, match="低于"):
        stock_monitor.add_stock_monitor(StockMonitorCreate(code="600000", pressure_price=10, stop_price=10))

    with isolated_monitor() as session:
        row = StockMonitorModel(code="600001", owner_key="local", enabled=False, updated_at=datetime.now())
        session.add(row)
        session.flush()
        session.add(StockMonitorAlertModel(monitor_id=row.id, owner_key="local", code="600001", alert_type="对子数提醒", title="old", message="old", created_at=datetime.now() - timedelta(days=31)))
        session.commit()
    stock_monitor.refresh_stock_monitors()
    with isolated_monitor() as session:
        assert session.query(StockMonitorAlertModel).count() == 0


def test_monitor_limit_is_thirty(isolated_monitor) -> None:
    with isolated_monitor() as session:
        for index in range(30):
            session.add(StockMonitorModel(code=f"600{index:03d}", owner_key="local", enabled=False, updated_at=datetime.now()))
        session.commit()
    with pytest.raises(ValueError, match="30"):
        stock_monitor.add_stock_monitor(StockMonitorCreate(code="600099", pressure_price=10, enabled=False))


def test_monitor_tag_round_trip(isolated_monitor, monkeypatch) -> None:
    quote = usable_quote(12.0, name="标签测试股")
    minute = minute_data({"time": f"{TEST_DATE} 09:35:00", "open": 12.0, "high": 12.2, "low": 11.8})
    monkeypatch.setattr(stock_monitor, "get_data_source_router", lambda: FakeRouter(quote, minute))

    created = stock_monitor.add_stock_monitor(StockMonitorCreate(code="600000", tag="突破观察", pressure_price=13))
    assert created.items[0].tag == "突破观察"
    monitor_id = created.items[0].id

    updated = stock_monitor.update_stock_monitor(monitor_id, StockMonitorUpdate(tag="低吸计划"))
    assert updated.items[0].tag == "低吸计划"
