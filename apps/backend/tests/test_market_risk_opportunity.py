from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.contracts import (  # noqa: E402
    MarketEffectMetric,
    MarketModelAuditSummary,
    MarketMonitorIndexQuote,
    MarketProfitLossEffects,
    MarketRiskOpportunitySnapshot,
)
from xiaoxie3.market_crowding import MarketCrowdingStore  # noqa: E402
from xiaoxie3 import market_risk_opportunity as model  # noqa: E402


class MarketRiskOpportunityTests(unittest.TestCase):
    def _history_root(self, root: Path, daily_return: float = 0.001) -> Path:
        raw = root / "2026-07-27" / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        for code in model.CYCLE_INDEX_WEIGHTS:
            price = 1000.0
            rows = []
            for day in range(400):
                price *= 1 + daily_return
                rows.append({"t": f"day-{day + 1:03d}", "c": round(price, 4)})
            (raw / f"index_{code}_history.json").write_text(
                json.dumps(rows, ensure_ascii=False),
                encoding="utf-8",
            )
        return root

    def _quotes(self, history_root: Path) -> list[MarketMonitorIndexQuote]:
        quotes = []
        for code in model.CYCLE_INDEX_WEIGHTS:
            rows = json.loads(next(history_root.glob(f"*/raw/index_{code}_history.json")).read_text(encoding="utf-8"))
            quotes.append(MarketMonitorIndexQuote(code=code, name=code, latest=rows[-1]["c"], change_pct=1.0))
        return quotes

    @staticmethod
    def _bullish_breadth(priced_stock_count: int = 5300) -> dict:
        return {
            "advance_count": 4200,
            "flat_count": 100,
            "decline_count": 1000,
            "priced_stock_count": priced_stock_count,
            "stock_count": 5500,
            "limit_up_count": 80,
            "limit_down_count": 1,
            "broken_limit_count": 5,
            "strong_pool_count": 100,
            "turnover_amount": 15000,
            "previous_turnover_amount": 10000,
            "previous_turnover_reference_date": "2026-07-24",
        }

    @staticmethod
    def _emotion() -> dict:
        return {
            "composite_latest": {"score": 72},
            "composite_previous": {"score": 68},
        }

    @staticmethod
    def _structural_industries() -> list[dict]:
        leaders = {"电子", "通信", "计算机"}
        rows = []
        for index in range(30):
            name = ["电子", "通信", "计算机"][index] if index < 3 else f"行业{index + 1}"
            strong = name in leaders
            rows.append(
                {
                    "name": name,
                    "stock_count": 100,
                    "advance_count": 78 if strong else 38,
                    "flat_count": 2,
                    "decline_count": 20 if strong else 60,
                    "turnover_amount": 1000 if strong else 100,
                    "change_pct": 3.0 if strong else -0.3,
                }
            )
        return rows

    def _calculate(
        self,
        history_root: Path,
        *,
        breadth: dict | None = None,
        previous=None,
        minute: int = 30,
        day: int = 27,
        industries: list[dict] | None = None,
    ):
        return model.calculate_market_risk_opportunity(
            indexes=self._quotes(history_root),
            breadth=breadth or self._bullish_breadth(),
            emotion_summary=self._emotion(),
            industry_changes=[1.2] * 30,
            industries=industries,
            as_of=datetime(2026, 7, day, 9, minute),
            previous=previous,
            history_root=history_root,
        )

    def test_main_stage_requires_three_distinct_trading_day_confirmations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            with patch.object(model, "_classify_cycle_stage", return_value=("主升浪", {stage: 80 for stage in model.CYCLE_STAGES}, ["测试确认"])):
                first = self._calculate(history_root, day=27)
                same_day = self._calculate(history_root, previous=first, day=27, minute=35)
                second = self._calculate(history_root, previous=same_day, day=28)
                third = self._calculate(history_root, previous=second, day=29)

        self.assertEqual(first.market_stage, "复苏启动")
        self.assertEqual(first.stage_candidate, "主升浪")
        self.assertEqual(same_day.stage_confirmation_count, 1)
        self.assertEqual(second.market_stage, "复苏启动")
        self.assertEqual(third.market_stage, "主升浪")
        self.assertGreaterEqual(third.recommended_position, 70)
        self.assertLessEqual(third.recommended_position, 90)
        self.assertEqual(third.own_capital_position, third.recommended_position)
        self.assertEqual(third.financing_position, 0)

    def test_snapshot_syncs_current_portfolio_position_from_config(self) -> None:
        settings = SimpleNamespace(
            portfolio=SimpleNamespace(
                own_capital_position=100,
                financing_position=40,
                total_position=140,
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            with patch.object(model, "get_settings", return_value=settings):
                snapshot = self._calculate(history_root)

        self.assertEqual(snapshot.current_own_capital_position, 100)
        self.assertEqual(snapshot.current_financing_position, 40)
        self.assertEqual(snapshot.current_total_position, 140)
        self.assertEqual(snapshot.current_position_note, "100%本金+40%融资")
        self.assertEqual(snapshot.position_gap, 140 - snapshot.recommended_position)

    def test_v8_snapshot_is_migrated_to_current_method_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            snapshot = self._calculate(history_root)
            legacy = snapshot.model_copy(update={"method_version": "market-risk-opportunity-v8"})

            with patch.object(model, "LATEST_SNAPSHOT", Path(temp_dir) / "latest.json"):
                Path(temp_dir, "latest.json").write_text(
                    json.dumps(legacy.model_dump(mode="json"), ensure_ascii=False),
                    encoding="utf-8",
                )
                loaded = model.load_latest_market_risk_opportunity()

        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.method_version, model.METHOD_VERSION)

    def test_factor_weights_are_explicit_and_sum_to_one_hundred(self) -> None:
        self.assertEqual(
            model.RISK_FACTOR_WEIGHTS,
            {
                "cycle_position": 40,
                "breadth_tail": 30,
                "liquidity": 10,
                "emotion": 5,
                "industry_structure": 10,
                "growth_divergence": 5,
            },
        )
        self.assertEqual(
            model.OPPORTUNITY_FACTOR_WEIGHTS,
            {
                "cycle_position": 35,
                "breadth": 15,
                "industry_diffusion": 20,
                "profit_effect": 15,
                "liquidity": 10,
                "growth_confirmation": 5,
            },
        )
        self.assertEqual(sum(model.RISK_FACTOR_WEIGHTS.values()), 100)
        self.assertEqual(sum(model.OPPORTUNITY_FACTOR_WEIGHTS.values()), 100)

    def test_breadth_normalization_uses_causal_history_and_rates(self) -> None:
        history = [
            {
                "advance_ratio": 0.50,
                "decline_ratio": 0.45,
                "limit_up_rate": 0.012,
                "limit_down_rate": 0.002,
                "broken_rate": 0.25,
                "strong_rate": 0.08,
            }
            for _ in range(model.NORMALIZATION_HISTORY_DAYS)
        ]
        breadth = self._bullish_breadth(priced_stock_count=5450)
        result = model._breadth_inputs(breadth, [1.2] * 30, history)

        self.assertEqual(result["normalization_mode"], "rolling_percentile_120d")
        self.assertAlmostEqual(result["limit_down_rate"], 1 / 5300, places=8)
        self.assertGreaterEqual(result["breadth_risk"], 0)
        self.assertLessEqual(result["breadth_risk"], 100)

    def test_missing_strong_and_broken_pools_are_not_interpreted_as_zero(self) -> None:
        breadth = self._bullish_breadth(priced_stock_count=5500)
        breadth.update(
            strong_pool_count=None,
            broken_limit_count=None,
            pool_status={
                "ztgc": {"status": "正式池", "coverage": 1.0},
                "dtgc": {"status": "正式池", "coverage": 1.0},
                "qsgc": {"status": "缺失", "coverage": 0.0},
                "zbgc": {"status": "缺失", "coverage": 0.0},
            },
        )

        result = model._breadth_inputs(breadth, [1.2] * 30)

        self.assertIsNone(result["strong"])
        self.assertIsNone(result["broken"])
        self.assertAlmostEqual(result["tail_coverage"], 0.80)
        self.assertAlmostEqual(result["profit_coverage"], 0.50)
        self.assertIn("强势池缺失", result["evidence"])
        self.assertIn("炸板缺失", result["evidence"])

    def test_missing_pool_coverage_reduces_only_affected_model_factors(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            breadth = self._bullish_breadth(priced_stock_count=5500)
            breadth.update(
                strong_pool_count=None,
                broken_limit_count=None,
                pool_status={
                    "ztgc": {"status": "正式池", "coverage": 1.0},
                    "dtgc": {"status": "正式池", "coverage": 1.0},
                    "qsgc": {"status": "缺失", "coverage": 0.0},
                    "zbgc": {"status": "缺失", "coverage": 0.0},
                },
            )
            snapshot = self._calculate(history_root, breadth=breadth)

        risk_factor = next(item for item in snapshot.risk_factors if item.id == "breadth_tail")
        profit_factor = next(item for item in snapshot.opportunity_factors if item.id == "profit_effect")
        self.assertAlmostEqual(risk_factor.coverage, 0.80)
        self.assertAlmostEqual(profit_factor.coverage, 0.50)

    def test_liquidity_score_does_not_saturate_on_a_fifteen_percent_jump(self) -> None:
        result = model._liquidity_inputs(
            {
                "turnover_amount": 11500,
                "previous_turnover_amount": 10000,
                "previous_turnover_reference_date": "2026-07-03",
            }
        )

        self.assertGreater(result["opportunity_score"], 70)
        self.assertLess(result["opportunity_score"], 90)
        self.assertGreater(result["risk_score"], 10)
        self.assertLess(result["risk_score"], 30)

    def test_formal_close_does_not_blend_with_intraday_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            previous = self._calculate(history_root, day=27, minute=30)
            bearish = self._bullish_breadth()
            bearish.update(advance_count=900, decline_count=4200, limit_up_count=12, limit_down_count=48)
            with patch.object(model, "_classify_cycle_stage", return_value=("下跌回落", {stage: 50 for stage in model.CYCLE_STAGES}, ["收盘测试"])):
                formal = model.calculate_market_risk_opportunity(
                    indexes=self._quotes(history_root),
                    breadth=bearish,
                    emotion_summary=self._emotion(),
                    industry_changes=[-1.2] * 30,
                    as_of=datetime(2026, 7, 27, 15, 0),
                    previous=previous,
                    history_root=history_root,
                )
                raw = model.calculate_market_risk_opportunity(
                    indexes=self._quotes(history_root),
                    breadth=bearish,
                    emotion_summary=self._emotion(),
                    industry_changes=[-1.2] * 30,
                    as_of=datetime(2026, 7, 27, 15, 0),
                    history_root=history_root,
                )

        self.assertEqual(formal.risk_score, raw.risk_score)
        self.assertEqual(formal.opportunity_score, raw.opportunity_score)

    def test_official_close_archive_is_idempotent_and_excludes_low_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            history_root = self._history_root(root / "history")
            store = MarketCrowdingStore(root / "market.duckdb")
            snapshot = self._calculate(history_root, minute=0)
            snapshot = snapshot.model_copy(update={"as_of": datetime(2026, 7, 27, 15, 0)})

            first = model.archive_formal_market_risk_opportunity(snapshot, store=store)
            second = model.archive_formal_market_risk_opportunity(snapshot, store=store)
            rejected = model.archive_formal_market_risk_opportunity(
                snapshot.model_copy(update={"data_coverage": 0.79}),
                store=store,
            )
            validation = model.market_risk_opportunity_validation(snapshot.method_version, store=store)
            with store.connect() as conn:
                count = conn.execute("SELECT count(*) FROM market_risk_opportunity_daily").fetchone()[0]

        self.assertTrue(first["archived"])
        self.assertTrue(second["archived"])
        self.assertFalse(rejected["archived"])
        self.assertEqual(count, 1)
        self.assertEqual(validation["status"], "数据积累中")
        self.assertEqual(validation["formal_snapshots"], 1)
        self.assertEqual(validation["settled_samples"], 0)

    def test_validation_fields_are_explicit_and_do_not_change_scoring(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            baseline = self._calculate(history_root)
            validated = model.calculate_market_risk_opportunity(
                indexes=self._quotes(history_root),
                breadth=self._bullish_breadth(),
                emotion_summary=self._emotion(),
                industry_changes=[1.2] * 30,
                as_of=datetime(2026, 7, 27, 9, 30),
                history_root=history_root,
                model_validation={
                    "status": "数据积累中",
                    "formal_snapshots": 17,
                    "evidence": "17个正式收盘快照，未达到验证门槛。",
                },
            )

        self.assertEqual(validated.risk_score, baseline.risk_score)
        self.assertEqual(validated.opportunity_score, baseline.opportunity_score)
        self.assertEqual(validated.recommended_position, baseline.recommended_position)
        self.assertEqual(validated.validation_status, "数据积累中")
        self.assertEqual(validated.validation_samples, 17)
        self.assertIn("17个正式收盘快照", validated.validation_evidence)

    def test_historical_audit_is_explicit_and_does_not_change_scoring(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            baseline = self._calculate(history_root)
            audit = MarketModelAuditSummary(
                method_version="market-risk-opportunity-core-replay-v1",
                status="中期风险参考",
                replayed_rows=1200,
                risk_reference_horizon_days=20,
                risk_drawdown_ic=0.08,
                risk_drawdown_ci95=[0.01, 0.15],
                risk_conclusion="风险结论",
                opportunity_conclusion="机遇结论",
                position_conclusion="仓位仅作风险预算参考。",
            )
            audited = model.calculate_market_risk_opportunity(
                indexes=self._quotes(history_root),
                breadth=self._bullish_breadth(),
                emotion_summary=self._emotion(),
                industry_changes=[1.2] * 30,
                as_of=datetime(2026, 7, 27, 9, 30),
                history_root=history_root,
                historical_audit=audit,
            )

        self.assertEqual(audited.risk_score, baseline.risk_score)
        self.assertEqual(audited.opportunity_score, baseline.opportunity_score)
        self.assertEqual(audited.recommended_position, baseline.recommended_position)
        self.assertEqual(audited.historical_audit, audit)
        self.assertIn("仓位仅作风险预算参考。", audited.warnings)

    def test_validation_bootstrap_is_deterministic_for_overlapping_five_day_targets(self) -> None:
        factor = [float(index) for index in range(1, 41)]
        target = [value * 0.6 + (index % 5) * 0.2 for index, value in enumerate(factor)]

        first = model._bootstrap_spearman(factor, target, model.MODEL_VALIDATION_BOOTSTRAP_SEED)
        second = model._bootstrap_spearman(factor, target, model.MODEL_VALIDATION_BOOTSTRAP_SEED)

        self.assertEqual(first, second)
        self.assertGreater(float(first["ic"] or 0), 0)
        self.assertGreater(float(first["ci95"][0] or 0), 0)

    def test_refresh_archives_formal_snapshot_and_refreshes_validation_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            snapshot = self._calculate(history_root, minute=0)
            snapshot = snapshot.model_copy(update={"as_of": datetime(2026, 7, 27, 15, 0)})
            overview = SimpleNamespace(risk_opportunity=snapshot)
            with (
                patch("xiaoxie3.market_monitor.get_market_monitor_overview", return_value=overview),
                patch.object(model, "archive_formal_market_risk_opportunity", side_effect=[{"archived": True}, {"archived": True}]) as archive,
                patch.object(model, "market_risk_opportunity_validation", return_value={
                    "status": "数据积累中",
                    "formal_snapshots": 1,
                    "evidence": "正式收盘快照1/120。",
                }),
                patch.object(model, "save_market_risk_opportunity") as save,
            ):
                result = model.refresh_market_risk_opportunity()

        self.assertTrue(result["ok"])
        self.assertEqual(archive.call_count, 2)
        self.assertEqual(save.call_count, 1)
        self.assertEqual(result["snapshot"]["validation_samples"], 1)
        self.assertEqual(result["snapshot"]["validation_status"], "数据积累中")

    def test_falling_low_position_is_not_treated_as_low_risk_or_full_opportunity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir), daily_return=-0.0015)
            metrics = model._index_cycle_metrics(model.PRIMARY_INDEX_CODE, None, history_root)

        self.assertTrue(metrics["available"])
        self.assertLessEqual(metrics["composite_position"], 5)
        self.assertGreaterEqual(metrics["risk_score"], 40)
        self.assertLessEqual(metrics["right_side_confirmation"], 35)
        self.assertLessEqual(metrics["opportunity_score"], 30)

    def test_cycle_history_skips_newer_empty_provider_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            complete = self._history_root(root / "history")
            empty_raw = complete / "2026-07-28" / "raw"
            empty_raw.mkdir(parents=True)
            for code in model.CYCLE_INDEX_WEIGHTS:
                (empty_raw / f"index_{code}_history.json").write_text("[]", encoding="utf-8")
            metrics = model._index_cycle_metrics(model.PRIMARY_INDEX_CODE, None, complete)

        self.assertTrue(metrics["available"])
        self.assertGreaterEqual(metrics["history_days"], 400)

    def test_structural_theme_start_does_not_require_broad_market_advance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            breadth = self._bullish_breadth()
            breadth.update(advance_count=2100, flat_count=100, decline_count=3100)
            with patch.object(model, "_classify_cycle_stage", return_value=("底部筑底", {stage: 50 for stage in model.CYCLE_STAGES}, ["底部测试"])):
                snapshot = self._calculate(
                    history_root,
                    breadth=breadth,
                    industries=self._structural_industries(),
                )

        self.assertIsNotNone(snapshot.theme_state)
        assert snapshot.theme_state is not None
        self.assertEqual(snapshot.theme_state.state, "题材启动")
        self.assertEqual(snapshot.theme_state.market_context, "结构性行情")
        self.assertGreaterEqual(len(snapshot.theme_state.leaders), 2)
        self.assertEqual(snapshot.market_strategic_position, 30)
        self.assertEqual(snapshot.strategic_position, 35)
        self.assertEqual(snapshot.financing_position, 0)

    def test_structural_theme_main_requires_three_dates_and_never_opens_financing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            breadth = self._bullish_breadth()
            breadth.update(advance_count=2100, flat_count=100, decline_count=3100)
            industries = self._structural_industries()
            with patch.object(model, "_classify_cycle_stage", return_value=("底部筑底", {stage: 50 for stage in model.CYCLE_STAGES}, ["底部测试"])):
                first = self._calculate(history_root, breadth=breadth, industries=industries, day=27)
                same_day = self._calculate(history_root, breadth=breadth, industries=industries, previous=first, day=27, minute=35)
                second = self._calculate(history_root, breadth=breadth, industries=industries, previous=same_day, day=28)
                third = self._calculate(history_root, breadth=breadth, industries=industries, previous=second, day=29)

        assert first.theme_state is not None
        assert same_day.theme_state is not None
        assert second.theme_state is not None
        assert third.theme_state is not None
        self.assertEqual(first.theme_state.confirmation_days, 1)
        self.assertEqual(same_day.theme_state.confirmation_days, 1)
        self.assertEqual(second.theme_state.confirmation_days, 2)
        self.assertEqual(third.theme_state.state, "结构性主升")
        self.assertEqual(third.theme_state.confirmation_days, 3)
        self.assertEqual(third.strategic_position, 40)
        self.assertEqual(third.financing_position, 0)

    def test_recovery_stage_structural_theme_can_raise_position_to_forty_five(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            breadth = self._bullish_breadth()
            breadth.update(advance_count=2100, flat_count=100, decline_count=3100)
            industries = self._structural_industries()
            with patch.object(model, "_classify_cycle_stage", return_value=("复苏启动", {stage: 50 for stage in model.CYCLE_STAGES}, ["复苏测试"])):
                first = self._calculate(history_root, breadth=breadth, industries=industries, day=27)
                second = self._calculate(history_root, breadth=breadth, industries=industries, previous=first, day=28)
                third = self._calculate(history_root, breadth=breadth, industries=industries, previous=second, day=29)

        assert third.theme_state is not None
        self.assertEqual(third.market_stage, "复苏启动")
        self.assertEqual(third.theme_state.state, "结构性主升")
        self.assertEqual(third.strategic_position, 45)
        self.assertEqual(third.financing_position, 0)

    def test_partial_market_coverage_disables_financing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            snapshot = self._calculate(history_root, breadth=self._bullish_breadth(priced_stock_count=3000))

        self.assertLess(snapshot.data_coverage, 0.80)
        self.assertLessEqual(snapshot.recommended_position, 50)
        self.assertEqual(snapshot.financing_position, 0)
        self.assertTrue(any("禁止新增融资" in item for item in snapshot.warnings))

    def test_hard_risk_forces_panic_stage_and_low_position_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            breadth = self._bullish_breadth()
            breadth.update(
                advance_count=500,
                flat_count=100,
                decline_count=4700,
                limit_up_count=2,
                limit_down_count=60,
                broken_limit_count=80,
                strong_pool_count=3,
                turnover_amount=7000,
            )
            snapshot = self._calculate(history_root, breadth=breadth)

        self.assertTrue(snapshot.hard_risk)
        self.assertEqual(snapshot.market_stage, "恐慌杀跌")
        self.assertLessEqual(snapshot.recommended_position, 10)
        self.assertEqual(snapshot.financing_position, 0)

    def test_seven_cycle_stages_have_explicit_boundaries(self) -> None:
        base_primary = {
            "available": True,
            "latest": 105.0,
            "ma20": 100.0,
            "ma60": 95.0,
            "position_60": 50.0,
            "position_120": 50.0,
            "position_250": 60.0,
            "composite_position": 52.0,
            "return_5": 0.01,
            "return_20": 0.03,
            "return_60": 0.08,
            "short_score": 70.0,
            "medium_score": 65.0,
            "trend_score": 68.0,
            "ma20_slope_score": 60.0,
        }
        breadth = {
            "breadth_opportunity": 60.0,
            "breadth_risk": 30.0,
            "advance_ratio": 0.60,
            "profit_effect": 80.0,
            "limit_down": 2,
        }
        emotion = {"score": 60.0}

        def stage(**updates):
            primary = {**base_primary, **updates}
            if "composite_position" not in updates:
                primary["composite_position"] = (
                    0.50 * primary["position_60"]
                    + 0.30 * primary["position_120"]
                    + 0.20 * primary["position_250"]
                )
            cycle = {"primary": primary, "growth_confirmation": 65.0}
            return model._classify_cycle_stage(cycle, breadth, emotion, hard_risk=False)[0]

        self.assertEqual(stage(position_60=20.0, position_120=20.0, position_250=30.0, latest=92.0, ma20=100.0, return_20=-0.04), "底部筑底")
        self.assertEqual(stage(position_60=35.0, position_120=35.0, position_250=40.0, latest=102.0, ma20=100.0, return_20=0.02), "复苏启动")
        self.assertEqual(stage(), "主升浪")
        self.assertEqual(stage(position_60=90.0, position_120=90.0, position_250=90.0, return_20=0.10), "高位狂热")
        self.assertEqual(stage(position_60=80.0, position_120=80.0, position_250=80.0, return_20=0.10), "高位狂热")
        self.assertEqual(stage(position_60=80.0, position_120=80.0, position_250=80.0, latest=98.0, ma20=100.0), "见顶分歧")
        self.assertEqual(stage(position_60=50.0, position_120=50.0, position_250=50.0, latest=90.0, ma20=95.0, ma60=100.0, return_20=-0.05), "下跌回落")
        cycle = {"primary": base_primary, "growth_confirmation": 65.0}
        self.assertEqual(model._classify_cycle_stage(cycle, breadth, emotion, hard_risk=True)[0], "恐慌杀跌")

    def test_recovery_stage_does_not_flip_to_downtrend_on_minor_intraday_ma20_noise(self) -> None:
        primary = {
            "available": True,
            "latest": 99.8,
            "ma20": 100.0,
            "ma60": 101.0,
            "position_60": 32.0,
            "position_120": 26.0,
            "position_250": 39.0,
            "composite_position": 32.2,
            "return_5": 0.01,
            "return_20": 0.02,
            "return_60": -0.05,
            "short_score": 58.0,
            "medium_score": 55.0,
            "trend_score": 56.0,
            "ma20_slope_score": 51.0,
        }
        breadth = {
            "breadth_opportunity": 95.0,
            "breadth_risk": 22.0,
            "advance_ratio": 0.68,
            "profit_effect": 76.0,
            "limit_down": 10,
        }
        emotion = {"score": 50.0}

        stage, _, reasons = model._classify_cycle_stage(
            {"primary": primary, "growth_confirmation": 45.0},
            breadth,
            emotion,
            hard_risk=False,
        )

        self.assertEqual(stage, "复苏启动")
        self.assertTrue(any("20日均线下方" in reason for reason in reasons))

    def test_snapshot_exposes_60_120_and_250_day_anchor_positions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            history_root = self._history_root(Path(temp_dir))
            snapshot = self._calculate(history_root)

        self.assertIsNotNone(snapshot.cycle_position)
        assert snapshot.cycle_position is not None
        self.assertGreaterEqual(snapshot.cycle_position.history_days, 250)
        self.assertIsNotNone(snapshot.cycle_position.position_60)
        self.assertIsNotNone(snapshot.cycle_position.position_120)
        self.assertIsNotNone(snapshot.cycle_position.position_250)
        self.assertIsNotNone(snapshot.cycle_position.composite_position)
        self.assertEqual(snapshot.cycle_position.anchor_index, "000001.SH")

    def test_missing_250_day_anchor_does_not_fake_a_cycle_stage(self) -> None:
        stage, scores, reasons = model._classify_cycle_stage(
            {"primary": {"available": False, "history_days": 120}},
            {},
            {},
            hard_risk=False,
        )

        self.assertEqual(stage, "数据不足")
        self.assertEqual(set(scores), set(model.CYCLE_STAGES))
        self.assertTrue(any("禁止输出" in reason for reason in reasons))

    def test_same_five_minute_slot_reuses_saved_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            history_root = self._history_root(temp_root / "history")
            snapshot_root = temp_root / "snapshots"
            with (
                patch.object(model, "HISTORY_ROOT", history_root),
                patch.object(model, "SNAPSHOT_DIR", snapshot_root),
                patch.object(model, "LATEST_SNAPSHOT", snapshot_root / "latest.json"),
            ):
                first = model.get_or_calculate_market_risk_opportunity(
                    indexes=self._quotes(history_root),
                    breadth=self._bullish_breadth(),
                    emotion_summary=self._emotion(),
                    industry_changes=[1.2] * 30,
                    as_of=datetime(2026, 7, 27, 1, 31, tzinfo=timezone.utc),
                )
                second = model.get_or_calculate_market_risk_opportunity(
                    indexes=[],
                    breadth={},
                    emotion_summary={},
                    industry_changes=[],
                    as_of=datetime(2026, 7, 27, 9, 33),
                )
                slot_files = sorted((snapshot_root / "2026-07-27").glob("*.json"))

        self.assertEqual(first.slot, second.slot)
        self.assertEqual(first.model_dump(), second.model_dump())
        self.assertEqual([item.name for item in slot_files], ["09-30.json"])

    def test_after_hours_reuses_latest_without_creating_new_slot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            history_root = self._history_root(temp_root / "history")
            snapshot_root = temp_root / "snapshots"
            with (
                patch.object(model, "HISTORY_ROOT", history_root),
                patch.object(model, "SNAPSHOT_DIR", snapshot_root),
                patch.object(model, "LATEST_SNAPSHOT", snapshot_root / "latest.json"),
            ):
                trading_snapshot = model.get_or_calculate_market_risk_opportunity(
                    indexes=self._quotes(history_root),
                    breadth=self._bullish_breadth(),
                    emotion_summary=self._emotion(),
                    industry_changes=[1.2] * 30,
                    as_of=datetime(2026, 7, 27, 15, 0),
                )
                after_hours = model.get_or_calculate_market_risk_opportunity(
                    indexes=[],
                    breadth={},
                    emotion_summary={},
                    industry_changes=[],
                    as_of=datetime(2026, 7, 27, 20, 0),
                )

        self.assertEqual(after_hours.slot, trading_snapshot.slot)
        self.assertEqual(after_hours.main_confirmation_count, trading_snapshot.main_confirmation_count)

    def test_after_hours_refreshes_market_effects_without_recalculating_position(self) -> None:
        empty_effects = MarketProfitLossEffects(data_status="数据不足")
        latest_effects = MarketProfitLossEffects(
            data_status="研究观察",
            validation_status="通过",
            profit=MarketEffectMetric(score=8.23, previous_score=25.34, level="弱", status="研究观察", coverage=1.0, sample_size=5549),
            loss=MarketEffectMetric(score=62.56, previous_score=73.93, level="中", status="研究观察", coverage=1.0, sample_size=5549),
        )
        effect_service = SimpleNamespace(latest_effects=Mock(side_effect=[empty_effects, latest_effects]))
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            history_root = self._history_root(temp_root / "history")
            snapshot_root = temp_root / "snapshots"
            with (
                patch.object(model, "HISTORY_ROOT", history_root),
                patch.object(model, "SNAPSHOT_DIR", snapshot_root),
                patch.object(model, "LATEST_SNAPSHOT", snapshot_root / "latest.json"),
                patch("xiaoxie3.market_profit_loss.get_market_profit_loss_service", return_value=effect_service),
            ):
                trading_snapshot = model.get_or_calculate_market_risk_opportunity(
                    indexes=self._quotes(history_root),
                    breadth=self._bullish_breadth(),
                    emotion_summary=self._emotion(),
                    industry_changes=[1.2] * 30,
                    as_of=datetime(2026, 7, 27, 15, 0),
                )
                after_hours = model.get_or_calculate_market_risk_opportunity(
                    indexes=[],
                    breadth={},
                    emotion_summary={},
                    industry_changes=[],
                    as_of=datetime(2026, 7, 27, 20, 0),
                )

        self.assertEqual(after_hours.slot, trading_snapshot.slot)
        self.assertEqual(after_hours.recommended_position, trading_snapshot.recommended_position)
        self.assertIsNotNone(after_hours.market_effects)
        assert after_hours.market_effects is not None
        self.assertEqual(after_hours.market_effects.profit.score, 8.23)
        self.assertTrue(any("未纳入风险、机遇和仓位模型" in item for item in after_hours.warnings))

    def test_intraday_effects_compare_with_previous_trading_close(self) -> None:
        previous_effects = MarketProfitLossEffects(
            as_of=datetime(2026, 9, 16, 15, 4),
            data_status="盘中估算",
            profit=MarketEffectMetric(score=83.74),
            loss=MarketEffectMetric(score=3.07),
        )
        current = MarketProfitLossEffects(
            as_of=datetime(2026, 9, 17, 10, 45),
            data_status="盘中估算",
            profit=MarketEffectMetric(score=19.2, previous_score=8.23),
            loss=MarketEffectMetric(score=31.1, previous_score=62.56),
        )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            close_dir = root / "2026-09-16"
            close_dir.mkdir()
            close = MarketRiskOpportunitySnapshot(
                method_version=model.METHOD_VERSION,
                as_of=datetime(2026, 9, 16, 15),
                market_effects=previous_effects,
            )
            stale = close.model_copy(update={
                "market_effects": previous_effects.model_copy(update={
                    "as_of": datetime(2026, 9, 3, 15, 30),
                    "data_status": "研究观察",
                })
            })
            (close_dir / "15-00.json").write_text(close.model_dump_json(), encoding="utf-8")
            (close_dir / "15-05.json").write_text(stale.model_dump_json(), encoding="utf-8")
            with patch.object(model, "SNAPSHOT_DIR", root):
                corrected = model._with_previous_close_effects(current, stale)
        self.assertEqual(corrected.profit.previous_score, 83.74)
        self.assertEqual(corrected.loss.previous_score, 3.07)
        self.assertEqual(current.profit.previous_score, 8.23)

    def test_intraday_effects_do_not_use_stale_formal_score_without_previous_close(self) -> None:
        current = MarketProfitLossEffects(
            as_of=datetime(2026, 9, 17, 10, 45),
            data_status="盘中估算",
            profit=MarketEffectMetric(score=19.2, previous_score=8.23),
            loss=MarketEffectMetric(score=31.1, previous_score=62.56),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            close_dir = root / "2026-09-16"
            close_dir.mkdir()
            stale = MarketRiskOpportunitySnapshot(
                method_version=model.METHOD_VERSION,
                as_of=datetime(2026, 9, 16, 15),
                market_effects=MarketProfitLossEffects(
                    as_of=datetime(2026, 9, 3, 15, 30),
                    data_status="研究观察",
                    profit=MarketEffectMetric(score=8.23),
                    loss=MarketEffectMetric(score=62.56),
                ),
            )
            (close_dir / "15-05.json").write_text(stale.model_dump_json(), encoding="utf-8")
            with patch.object(model, "SNAPSHOT_DIR", root):
                for previous in (None, stale):
                    corrected = model._with_previous_close_effects(current, previous)
                    self.assertIsNone(corrected.profit.previous_score)
                    self.assertIsNone(corrected.loss.previous_score)

    def test_after_hours_keeps_frozen_snapshot_during_method_transition(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            history_root = self._history_root(temp_root / "history")
            snapshot_root = temp_root / "snapshots"
            with (
                patch.object(model, "HISTORY_ROOT", history_root),
                patch.object(model, "SNAPSHOT_DIR", snapshot_root),
                patch.object(model, "LATEST_SNAPSHOT", snapshot_root / "latest.json"),
            ):
                stale = self._calculate(history_root)
                stale.method_version = "market-risk-opportunity-v3"
                model.save_market_risk_opportunity(stale)

                result = model.get_or_calculate_market_risk_opportunity(
                    indexes=[],
                    breadth={},
                    emotion_summary={},
                    industry_changes=[],
                    as_of=datetime(2026, 7, 27, 20, 0),
                )

        self.assertEqual(result.method_version, "market-risk-opportunity-v3")
        self.assertTrue(any("将在下一交易日首个实时槽位生成" in item for item in result.warnings))

    def test_after_hours_migrates_v6_snapshot_for_portfolio_sync(self) -> None:
        settings = SimpleNamespace(
            portfolio=SimpleNamespace(
                own_capital_position=100,
                financing_position=40,
                total_position=140,
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            history_root = self._history_root(temp_root / "history")
            snapshot_root = temp_root / "snapshots"
            with (
                patch.object(model, "HISTORY_ROOT", history_root),
                patch.object(model, "SNAPSHOT_DIR", snapshot_root),
                patch.object(model, "LATEST_SNAPSHOT", snapshot_root / "latest.json"),
                patch.object(model, "get_settings", return_value=settings),
            ):
                stale = self._calculate(history_root)
                stale = stale.model_copy(
                    update={
                        "method_version": "market-risk-opportunity-v6",
                        "current_own_capital_position": 0,
                        "current_financing_position": 0,
                        "current_total_position": 0,
                        "current_position_note": "未配置",
                        "position_gap": 0,
                    }
                )
                model.save_market_risk_opportunity(stale)
                after_hours = model.get_or_calculate_market_risk_opportunity(
                    indexes=[],
                    breadth={},
                    emotion_summary={},
                    industry_changes=[],
                    as_of=datetime(2026, 7, 27, 20, 0),
                )

        self.assertEqual(after_hours.method_version, model.METHOD_VERSION)
        self.assertEqual(after_hours.current_own_capital_position, 100)
        self.assertEqual(after_hours.current_financing_position, 40)
        self.assertEqual(after_hours.current_total_position, 140)
        self.assertEqual(after_hours.position_gap, 140 - after_hours.recommended_position)


if __name__ == "__main__":
    unittest.main()
