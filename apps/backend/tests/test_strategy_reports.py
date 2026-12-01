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

from xiaoxie3.contracts import ForecastScenario, StrategyReportItem  # noqa: E402
from xiaoxie3 import reports  # noqa: E402
from xiaoxie3 import premarket_forecast  # noqa: E402
from xiaoxie3 import strategy_report_generator as generator  # noqa: E402
from xiaoxie3 import task_center  # noqa: E402


TEST_DATE = "2099-01-02"


def report_context(*, advance: int = 2800, decline: int = 1600, emotion: int = 62) -> dict:
    return {
        "monitor": {
            "indexes": [
                {"code": "000001.SH", "name": "上证指数", "latest": 3500, "change_pct": 0.8},
                {"code": "399006.SZ", "name": "创业板指", "latest": 2200, "change_pct": 1.2},
            ],
            "breadth": {
                "advance_count": advance,
                "decline_count": decline,
                "limit_up_count": 72,
                "limit_down_count": 4,
                "turnover_amount": 12800,
            },
            "emotion_summary": {"composite_latest": {"score": emotion}},
            "industry_rankings": {
                "strong": [
                    {"name": "通信设备", "change_pct": 3.2, "amount": 688, "extra": "120 只"},
                    {"name": "半导体", "change_pct": 2.1, "amount": 812, "extra": "180 只"},
                ],
                "weak": [{"name": "房地产", "change_pct": -1.8, "amount": 230, "extra": "90 只"}],
            },
            "data_status": [
                {"data_id": "index_quotes", "name": "指数行情", "status": "可用", "source": "测试快照", "cache_hit": False, "warnings": []},
                {"data_id": "heatmap", "name": "热力图", "status": "可用", "source": "测试热力图", "cache_hit": False, "warnings": []},
            ],
        },
        "news": {
            "source_state": "live",
            "source_message": "测试新闻可用",
            "summary": {"high_priority_events": 2},
            "events": [
                {
                    "id": "policy-1",
                    "title": "产业政策发布",
                    "source": "测试发布机构",
                    "source_tier": "A",
                    "publish_time": "2099-01-02 08:20:00",
                    "url": "https://example.com/policy-1",
                    "type": "产业政策",
                    "sentiment": "利好",
                    "related_sectors": ["通信设备"],
                    "related_codes": ["300308"],
                    "insight": {"priority_score": 88, "watch_conditions": ["板块成交确认"]},
                }
            ],
        },
        "overnight": {
            "us_market": [{"时间": "06:00", "标题": "纳指收涨", "影响方向": "偏多"}],
            "global_news": [{"时间": "07:00", "标题": "海外流动性稳定", "影响方向": "中性"}],
            "domestic_news": [{"时间": "08:20", "标题": "产业政策发布", "影响方向": "偏多"}],
        },
        "market_rotation": {
            "alert": {"title": "成长与价值分化", "evidence": ["旧主线宽度收缩"]},
            "strongest": [{"板块": "有色金属", "阶段": "启动"}],
            "weakest": [{"板块": "房地产", "阶段": "持续弱"}],
        },
        "forecast_factors": {
            "overseas": 0.4,
            "a_share_structure": 0.6,
            "funds": 0.2,
            "policy_events": 0.5,
            "industry_fundamentals": 0.3,
        },
        "sw_industries": [
            {"name": "电子", "standard": "SW1", "signal": 0.5, "reasons": ["景气改善"], "risks": ["拥挤度上升"]},
            {"name": "自定义科技", "standard": "custom", "signal": 0.8},
        ],
        "key_sectors": {
            "半导体": {"signal": 0.5, "reasons": ["海外映射偏强"], "risks": ["高位分歧"]},
            "金融": {"signal": -0.2, "reasons": ["相对动能偏弱"]},
        },
        "stock_pool": {
            "status": "可用",
            "source": "测试股票池",
            "data": [{"name": "中际旭创", "code": "300308", "pool": "重点关注"}],
        },
        "errors": [],
    }


class StrategyReportContractTests(unittest.TestCase):
    def test_premarket_contract_appends_today_forecast_after_rotation(self) -> None:
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        self.assertEqual(document.stage, "premarket")
        self.assertEqual(document.snapshot, "0850")
        self.assertLessEqual(len(document.summary), 100)
        self.assertEqual(document.hypotheses, [])
        self.assertEqual(
            [section.title for section in document.sections],
            ["隔夜美股情况", "隔夜全球重要资讯", "隔夜国内重要资讯", "板块轮动", "今日预测"],
        )
        self.assertIsNotNone(document.forecast)
        self.assertEqual([item.name for item in document.forecast.indexes], ["上证指数", "沪深300", "创业板指", "科创50", "中证1000"])
        self.assertNotIn("08:30", " ".join(section.summary for section in document.sections))

    def test_direction_and_confidence_thresholds(self) -> None:
        self.assertEqual(premarket_forecast.direction_from_score(35, 0.8), "强偏多")
        self.assertEqual(premarket_forecast.direction_from_score(15, 0.8), "偏多")
        self.assertEqual(premarket_forecast.direction_from_score(-14, 0.8), "中性")
        self.assertEqual(premarket_forecast.direction_from_score(-15, 0.8), "偏空")
        self.assertEqual(premarket_forecast.direction_from_score(-35, 0.8), "强偏空")
        self.assertEqual(premarket_forecast.direction_from_score(90, 0.49), "数据不足")
        self.assertEqual(premarket_forecast.confidence_from_coverage(0.8, 0.7), "高")
        self.assertEqual(premarket_forecast.confidence_from_coverage(0.65, 0.4), "中")
        self.assertEqual(premarket_forecast.confidence_from_coverage(0.5, 0.4), "低")

    def test_index_copy_is_specific_and_shared_gaps_are_not_repeated(self) -> None:
        context = report_context()
        context["forecast_factors"]["funds"] = None
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=context)
        indexes = document.forecast.indexes
        self.assertEqual(len({tuple(item.drivers) for item in indexes}), 5)
        self.assertTrue(all("资金状态数据缺失" not in item.risks for item in indexes))
        self.assertIn("沪市权重", "；".join(indexes[0].risks))
        self.assertIn("半导体设备", "；".join(indexes[3].risks))
        html = generator.render_strategy_report_html(document, debug_sample=True)
        self.assertEqual(html.count("共同约束"), 1)

    def test_future_news_is_excluded_from_evidence(self) -> None:
        context = report_context()
        context["news"]["events"].append({
            "id": "future-1",
            "title": "截止时间后的新闻",
            "source": "测试",
            "source_tier": "A",
            "publish_time": "2099-01-02 09:00:00",
            "url": "https://example.com/future",
            "sentiment": "利好",
        })
        evidence = premarket_forecast.build_evidence_snapshot(TEST_DATE, context)
        self.assertNotIn("future-1", [item["id"] for item in evidence["evidence_refs"]])
        self.assertTrue(any("截止时间后的新闻" in item for item in evidence["warnings"]))

    def test_probabilities_and_ranges_stay_empty_before_calibration(self) -> None:
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        forecast = document.forecast
        self.assertIsNotNone(forecast)
        self.assertTrue(all(item.up_probability is None and item.expected_range is None for item in forecast.indexes))
        self.assertTrue(all(item.up_probability is None for item in [*forecast.sw_industries, *forecast.key_sectors]))
        self.assertTrue(all(item.probability is None for item in forecast.scenarios))
        self.assertTrue(premarket_forecast.scenario_probabilities_valid(forecast.scenarios))
        calibrated = [
            ForecastScenario(name="基准情景", probability=0.5, probability_status="已校准", description="a"),
            ForecastScenario(name="乐观情景", probability=0.3, probability_status="已校准", description="b"),
            ForecastScenario(name="悲观情景", probability=0.2, probability_status="已校准", description="c"),
        ]
        self.assertTrue(premarket_forecast.scenario_probabilities_valid(calibrated))

    def test_only_verified_sw1_rows_are_exposed(self) -> None:
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        self.assertEqual([item.name for item in document.forecast.sw_industries], ["电子"])
        self.assertTrue(any("非申万一级" in warning for warning in document.forecast.warnings))

    def test_key_sector_can_degrade_to_low_confidence_news_mapping(self) -> None:
        context = report_context()
        context.pop("key_sectors")
        context["news"]["events"].append({
            "id": "cpo-news",
            "title": "光模块1.6T需求增加",
            "source": "测试媒体",
            "source_tier": "B",
            "publish_time": "2099-01-02 08:10:00",
            "url": "https://example.com/cpo",
            "sentiment": "利好",
            "related_sectors": ["CPO"],
        })
        evidence = premarket_forecast.build_evidence_snapshot(TEST_DATE, context)
        cpo = next(item for item in evidence["key_sectors"] if item["name"] == "CPO")
        self.assertGreater(cpo["signal"], 0)
        self.assertIn("必须由板块宽度", cpo["risks"][0])

    def test_key_sector_uses_previous_session_board_baskets_without_news(self) -> None:
        context = report_context()
        context.pop("key_sectors")
        context["key_sector_market"] = {
            "机器人": [
                {"code": "BK1408", "name": "机器人", "trading_date": "2099-01-01", "change_pct": 0.9}
            ],
            "消费": [
                {"code": "BK1239", "name": "白色家电", "trading_date": "2099-01-01", "change_pct": 0.5},
                {"code": "BK1213", "name": "商贸零售", "trading_date": "2099-01-01", "change_pct": 1.6},
            ],
            "金融": [
                {"code": "BK0475", "name": "银行", "trading_date": "2099-01-01", "change_pct": 0.6},
                {"code": "BK0473", "name": "证券", "trading_date": "2099-01-01", "change_pct": 1.2},
                {"code": "BK0474", "name": "保险", "trading_date": "2099-01-01", "change_pct": 0.8},
            ],
        }
        evidence = premarket_forecast.build_evidence_snapshot(TEST_DATE, context)
        sectors = {item["name"]: item for item in evidence["key_sectors"]}
        self.assertGreater(sectors["机器人"]["signal"], 0)
        self.assertGreater(sectors["消费"]["signal"], 0)
        self.assertGreater(sectors["金融"]["signal"], 0)
        self.assertIn("板块篮子平均涨跌幅", sectors["消费"]["reasons"][0])
        self.assertIn("board-daily-BK1408-20990101", {item["id"] for item in evidence["evidence_refs"]})

    def test_overnight_window_uses_previous_a_share_session(self) -> None:
        window = generator.overnight_window("2026-07-23")
        self.assertEqual(window["start"], "2026-07-22 15:00")
        self.assertEqual(window["end"], "2026-07-23 08:30")
        self.assertEqual(window["timezone"], "Asia/Shanghai")

    def test_rotation_score_lines_leave_a_neutral_zone(self) -> None:
        self.assertEqual(generator.classify_rotation_score(70), "强")
        self.assertEqual(generator.classify_rotation_score(69.9), "中性")
        self.assertEqual(generator.classify_rotation_score(30.1), "中性")
        self.assertEqual(generator.classify_rotation_score(30), "弱")
        self.assertEqual(generator.classify_rotation_score(None), "数据不足")
        self.assertEqual(generator.qualify_rotation_board(score=78, relative_return_pct=1.2, breadth_pct=66, confirmations=2), "强")
        self.assertEqual(generator.qualify_rotation_board(score=78, relative_return_pct=0.2, breadth_pct=66, confirmations=2), "中性")
        self.assertEqual(generator.qualify_rotation_board(score=24, relative_return_pct=-1.1, breadth_pct=34, confirmations=1), "弱")
        self.assertEqual(generator.qualify_rotation_board(score=24, relative_return_pct=-1.1, breadth_pct=34, confirmations=1, valid_factors=2), "数据不足")

    def test_rotation_stage_rules_allow_narrow_launches_and_early_weakness(self) -> None:
        self.assertEqual(
            generator.qualify_rotation_board(
                score=89,
                relative_return_pct=3.94,
                breadth_pct=47.1,
                confirmations=3,
                flow_confirmed=True,
                core_confirmed=True,
            ),
            "强",
        )
        self.assertEqual(
            generator.qualify_rotation_board(
                score=89,
                relative_return_pct=3.94,
                breadth_pct=47.1,
                confirmations=2,
                flow_confirmed=True,
            ),
            "中性",
        )
        self.assertEqual(
            generator.qualify_rotation_board(
                score=24,
                relative_return_pct=-1.2,
                breadth_pct=55,
                breadth_change_pct=-25,
                confirmations=2,
            ),
            "弱",
        )

    def test_rotation_lists_are_capped_at_five_without_padding(self) -> None:
        context = report_context()
        context["market_rotation"] = {
            "strongest": [{"板块": f"强{i}"} for i in range(6)],
            "weakest": [{"板块": f"弱{i}"} for i in range(3)],
        }
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=context)
        rotation = next(section for section in document.sections if section.id == "market-rotation")
        self.assertEqual(len([row for row in rotation.table if row["分组"] == "强"]), 5)
        self.assertEqual(len([row for row in rotation.table if row["分组"] == "弱"]), 3)

    def test_intraday_and_postmarket_contracts_are_blank_until_modules_are_defined(self) -> None:
        context = report_context()
        intraday = generator.build_strategy_report("intraday", trading_date=TEST_DATE, snapshot="1130", context=context)
        postmarket = generator.build_strategy_report("postmarket", trading_date=TEST_DATE, snapshot="final", context=context)
        for document in (intraday, postmarket):
            self.assertEqual(document.summary, "")
            self.assertEqual(document.hypotheses, [])
            self.assertEqual(document.sections, [])

    def test_invalid_snapshot_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            generator.build_strategy_report("intraday", trading_date=TEST_DATE, snapshot="1015", context=report_context())

    def test_data_failure_keeps_report_and_lowers_quality(self) -> None:
        document = generator.build_strategy_report(
            "premarket",
            trading_date=TEST_DATE,
            context={"monitor": {}, "news": {}, "stock_pool": {}, "errors": ["测试数据失败"]},
        )
        self.assertEqual(document.status, "数据不完整")
        self.assertEqual(document.data_quality.confidence, "低")
        self.assertIn("市场监控", document.data_quality.missing)

    def test_markdown_and_html_have_links_but_no_disclaimer(self) -> None:
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        markdown = generator.render_strategy_report_markdown(document)
        html = generator.render_strategy_report_html(document)
        for content in (markdown, html):
            self.assertIn("https://example.com/policy-1", content)
            self.assertNotIn("不构成投资建议", content)
        self.assertIn("今日预测", html)

    def test_forecast_reuses_premarket_template_and_follows_rotation(self) -> None:
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        html = generator.render_strategy_report_html(document, brand_src="brand.png", debug_sample=True)
        self.assertLess(html.index("板块轮动"), html.index("今日预测"))
        self.assertIn('class="forecast-shell"', html)
        self.assertIn('data-forecast-tab="indexes"', html)
        self.assertIn('data-forecast-tab="sectors"', html)
        self.assertIn('data-forecast-tab="scenarios"', html)
        self.assertIn('class="brand"', html)
        self.assertNotIn('class="brand-mark"', html)
        self.assertNotIn("11:30预期区间", html)
        self.assertIn("开盘前主要驱动", html)
        self.assertIn("开盘后失效条件", html)
        self.assertIn("证据覆盖", html)

    def test_missing_sw1_is_visible_without_custom_industry_substitution(self) -> None:
        context = report_context()
        context["sw_industries"] = [{"name": "自定义科技", "standard": "custom", "signal": 0.8}]
        document = generator.build_strategy_report("premarket", trading_date=TEST_DATE, context=context)
        html = generator.render_strategy_report_html(document)
        self.assertIn("申万一级行业数据缺失", html)
        self.assertNotIn("自定义科技", html)


class StrategyReportFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.report_root = Path(self.temp_dir.name) / "strategy_reports"
        self.root_patches = [
            patch.object(generator, "REPORT_ROOT", self.report_root),
            patch.object(reports, "REPORT_ROOT", self.report_root),
        ]
        for root_patch in self.root_patches:
            root_patch.start()

    def tearDown(self) -> None:
        for root_patch in reversed(self.root_patches):
            root_patch.stop()
        self.temp_dir.cleanup()

    def _generate_day(self) -> None:
        context = report_context()
        for stage, snapshot in (
            ("premarket", None),
            ("intraday", "1000"),
            ("intraday", "1130"),
            ("intraday", "1400"),
            ("postmarket", "draft"),
            ("postmarket", "final"),
        ):
            result = generator.generate_strategy_report(stage, trading_date=TEST_DATE, snapshot=snapshot, context=context)
            self.assertTrue(result["ok"])

    def test_hypothesis_ids_flow_through_intraday_and_postmarket(self) -> None:
        self._generate_day()
        premarket = generator._load_premarket_document(TEST_DATE)
        intraday = generator._load_document(TEST_DATE, "intraday-1400.json")
        postmarket = generator._load_document(TEST_DATE, "postmarket-final.json")
        self.assertIsNotNone(premarket)
        self.assertIsNotNone(intraday)
        self.assertIsNotNone(postmarket)
        self.assertEqual(premarket.hypotheses, [])
        self.assertEqual(intraday.hypotheses, [])
        self.assertEqual(postmarket.hypotheses, [])
        self.assertIsNone(generator.weighted_accuracy(postmarket.hypotheses))

    def test_same_snapshot_is_idempotently_overwritten(self) -> None:
        context = report_context()
        first = generator.generate_strategy_report("premarket", trading_date=TEST_DATE, context=context)
        second = generator.generate_strategy_report("premarket", trading_date=TEST_DATE, context=context)
        self.assertEqual(first["outputs"], second["outputs"])
        self.assertEqual(len(list((self.report_root / TEST_DATE).glob("*"))), 5)

    def test_evidence_snapshot_is_immutable_on_repeat(self) -> None:
        first_context = report_context()
        generator.generate_strategy_report("premarket", trading_date=TEST_DATE, context=first_context)
        evidence_path = self.report_root / TEST_DATE / "premarket-0850-evidence.json"
        original = evidence_path.read_text(encoding="utf-8")
        second_context = report_context()
        second_context["forecast_factors"]["overseas"] = -1
        generator.generate_strategy_report("premarket", trading_date=TEST_DATE, context=second_context)
        self.assertEqual(evidence_path.read_text(encoding="utf-8"), original)
        document = generator._load_premarket_document(TEST_DATE)
        self.assertGreater(document.forecast.indexes[0].rule_score, 0)

    def test_legacy_premarket_file_remains_a_fallback(self) -> None:
        target = self.report_root / TEST_DATE
        target.mkdir(parents=True)
        legacy = generator.build_strategy_report("premarket", trading_date=TEST_DATE, snapshot="premarket", context=report_context())
        (target / "premarket.json").write_text(legacy.model_dump_json(), encoding="utf-8")
        self.assertEqual(generator._load_premarket_document(TEST_DATE).snapshot, "premarket")

    def test_1130_settlement_records_direction_accuracy(self) -> None:
        generator.generate_strategy_report("premarket", trading_date=TEST_DATE, context=report_context())
        context = report_context()
        context["monitor"]["indexes"] = [
            {"code": code, "name": data["name"], "change_pct": 1.0}
            for code, data in premarket_forecast.INDEX_WEIGHTS.items()
        ]
        result = generator.settle_premarket_forecast(TEST_DATE, context=context)
        self.assertTrue(result["ok"])
        self.assertEqual(result["settlement"]["metrics"]["direction_accuracy"], 1.0)
        self.assertIsNone(result["settlement"]["metrics"]["brier_score"])

    def test_index_groups_three_stages_and_detail_reads_document(self) -> None:
        self._generate_day()
        index = reports.list_strategy_reports(limit=80, date_filter=TEST_DATE)
        self.assertEqual(len(index.days), 1)
        day = index.days[0]
        self.assertEqual(day.status, "完整")
        self.assertEqual(len(day.premarket), 1)
        self.assertEqual([item.snapshot for item in day.intraday], ["1000", "1130", "1400"])
        self.assertEqual([item.snapshot for item in day.postmarket], ["draft", "final"])
        detail = reports.get_strategy_report_detail(day.intraday[1].detail_id)
        self.assertIsNotNone(detail.document)
        self.assertEqual(detail.document.snapshot, "1130")
        self.assertIn("盘中验证报告 11:30", detail.content)

    def test_legacy_source_maps_to_requested_stage(self) -> None:
        legacy_root = Path(self.temp_dir.name) / "legacy"
        legacy_root.mkdir(parents=True)
        legacy_path = legacy_root / f"{TEST_DATE}_review.md"
        legacy_path.write_text(f"# {TEST_DATE} 旧复盘\n\n历史内容", encoding="utf-8")
        items = reports._scan_legacy_source("盘后复盘报告", "postmarket", "draft", legacy_root, (".md",))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].stage, "postmarket")
        self.assertTrue(items[0].legacy)

    def test_grouping_prefers_snapshot_order(self) -> None:
        now = datetime.now()
        items = [
            StrategyReportItem(id="b", detail_id="b", report_type="盘中验证报告", date=TEST_DATE, title="B", path="b", updated_at=now, stage="intraday", snapshot="1400"),
            StrategyReportItem(id="a", detail_id="a", report_type="盘中验证报告", date=TEST_DATE, title="A", path="a", updated_at=now, stage="intraday", snapshot="1000"),
        ]
        days = reports._group_days(items)
        self.assertEqual([item.snapshot for item in days[0].intraday], ["1000", "1400"])


class StrategyReportTaskTests(unittest.TestCase):
    @patch("xiaoxie3.task_center.subprocess.run")
    @patch("xiaoxie3.task_center.WorkbenchRepository.save_task_run", side_effect=lambda item: item)
    def test_report_task_uses_utf8_subprocess_output(self, _save, run) -> None:
        run.return_value.returncode = 0
        run.return_value.stdout = '{"message":"盘前报告已生成"}'
        run.return_value.stderr = ""
        result = task_center.run_task("premarket-plan")
        self.assertEqual(result.status, "成功")
        self.assertIn("盘前报告已生成", result.output)
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(run.call_args.kwargs["errors"], "replace")

    def test_premarket_task_runs_at_0850_and_settlement_at_1132(self) -> None:
        tasks = {item.id: item for item in task_center.list_tasks()}
        self.assertEqual(tasks["premarket-plan"].schedule_time, "08:50")
        self.assertEqual(tasks["premarket-plan"].catch_up_until, "09:15")
        self.assertEqual(tasks["premarket-forecast-settle-1130"].schedule_time, "11:32")


if __name__ == "__main__":
    unittest.main()
