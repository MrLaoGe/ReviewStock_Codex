from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[2] / ".." / "data" / "skills" / "current" / "single-stock-analysis" / "scripts" / "analyze_stock.py"


def load_engine():
    spec = importlib.util.spec_from_file_location("single_stock_analysis_v2", SCRIPT.resolve())
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bars(count: int = 80) -> list[dict]:
    return [
        {"trade_date": f"2025-01-{(i % 28) + 1:02d}", "close": 10 + i * 0.1, "open": 10 + i * 0.1, "high": 10.2 + i * 0.1, "low": 9.8 + i * 0.1, "volume": 1000 + i}
        for i in range(1, count + 1)
    ]


def test_code_normalization_and_core_math() -> None:
    engine = load_engine()
    assert engine.normalize_ts_code("000852") == "000852.SZ"
    assert engine.normalize_ts_code("600000.SH") == "600000.SH"
    assert round(engine.return_pct([100, 110, 121], 2), 4) == 0.21
    assert engine.max_drawdown([100, 120, 90, 110], 4) == -0.25
    assert engine.relative_strength([100, 110, 121], [100, 105, 110], (2,))["2d"] > 0


def test_phase_does_not_require_macd() -> None:
    engine = load_engine()
    price = engine.price_behavior(bars())
    phase, reason = engine.classify_phase(price, {"market_excess": {"20d": 0.1, "60d": 0.2}}, {})
    assert phase in {"trend_up", "repair", "range", "weakening", "event_pending", "insufficient"}
    assert reason


def test_report_has_v2_contract_and_missing_data_is_explicit() -> None:
    engine = load_engine()
    report = engine.analyze_stock(
        "000852.SZ",
        bundle={"basic": {"name": "测试股", "exchange": "SZSE", "industry": "机械设备"}, "daily": bars(), "indexes": {}, "financial": {}, "daily_basic": [], "events": []},
    )
    for field in ("meta", "instrument", "market_context", "sector_context", "business", "financial", "valuation", "price_behavior", "capital_liquidity", "events", "risk", "decision", "scenarios", "holder_action", "non_holder_action", "data_quality", "data_gaps", "sources", "charts"):
        assert field in report
    assert report["data_quality"]["no_future_function"] is True
    assert report["decision"]["phase"] != "macd"
    assert report["sector_context"]["relative_strength"]["market_excess"]["20d"] is None
    assert report["data_gaps"]


def test_financial_metrics_are_recalculated_and_loss_valuation_is_nm() -> None:
    engine = load_engine()
    history = [
        {"period": "2025-06-30", "announcement_date": "2025-08-01", "revenue": 1000, "operating_cost": 700, "net_profit": 20, "operating_cash_flow": 50},
        {"period": "2026-06-30", "announcement_date": "2026-08-01", "revenue": 800, "operating_cost": 600, "net_profit": -8, "operating_cash_flow": -80},
    ]
    rows, calculated = engine.calculate_financial_metrics(history, {})
    assert round(calculated["revenue_growth"], 6) == -0.2
    assert round(calculated["gross_margin_calculated"], 6) == 0.25
    assert round(calculated["net_margin_calculated"], 6) == -0.01
    assert round(calculated["ocf_to_revenue_calculated"], 6) == -0.1
    assert round(rows[-1]["revenue_growth"], 6) == -0.2


def test_conflicting_reported_ratio_pauses_conclusion() -> None:
    engine = load_engine()
    validation = engine._validate_data(
        {"history": [{"period": "2026-06-30", "net_margin_calculated": -0.002, "reported_net_margin": 0.0329, "gross_margin_calculated": 0.13, "reported_gross_margin": 13.0, "roe_calculated": -0.002, "reported_roe": -0.2}]},
        {"latest_close": 1, "returns": {"5d": 0.1, "20d": 0.1, "60d": 0.1}},
        {"industry_excess": {"5d": None}},
        "2026-09-09",
    )
    assert validation["has_conflict"] is True
    assert validation["validation_status"] == "发现矛盾，结论暂停"
    net_check = next(item for item in validation["checks"] if item["指标"] == "净利率")
    assert net_check["供应商原始值"] == "0.0329"
    assert net_check["供应商可比值"] is None
    assert net_check["单位状态"] == "未知/不可用"


def test_report_explains_product_denominator_and_fixed_investment_rules() -> None:
    engine = load_engine()
    report = engine.analyze_stock(
        "000852.SZ",
        bundle={"basic": {"name": "石化机械", "exchange": "SZSE", "industry": "化工机械"}, "daily": bars(280), "indexes": {}, "financial": {}, "daily_basic": [], "events": []},
    )
    assert "主营业务分产品收入合计" in report["business"]["product_denominator"] if report["business"].get("products") else True
    assert "固定投资复核" in report["investment_policy"]["target_horizon"]
    assert report["investment_policy"]["max_drawdown_tolerance"]
    assert "计划总资金" in report["investment_policy"]["plan_amount_formula"]
    assert "精确行业相对强弱基准" in report["investment_policy"]["add_conditions"]
    assert "仓位=0%" in report["investment_policy"]["current_status"]
    assert "coverage_method" in report["data_quality"]


def test_report_has_auditable_chart_metadata_and_no_unresolved_pb_band() -> None:
    engine = load_engine()
    report = engine.analyze_stock(
        "000852.SZ",
        bundle={"basic": {"name": "石化机械", "exchange": "SZSE", "industry": "化工机械"}, "daily": bars(280), "indexes": {}, "financial": {}, "daily_basic": [], "events": []},
    )
    metadata = report["charts"]["metadata"]
    for key in ("price_volume", "relative_strength", "financial_trend"):
        assert metadata[key]["unit"]
        assert metadata[key]["series_mapping"]
        assert metadata[key]["sample_count"] >= 0
        assert metadata[key]["missing_count"] >= 0
        assert metadata[key]["as_of_filter_rule"]
        assert metadata[key]["source"]
        assert metadata[key]["adjustment"]
    assert "不设数值估值阈值" in report["investment_policy"]["valuation_range"]
