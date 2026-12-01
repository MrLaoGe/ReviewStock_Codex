import sys
import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.market_crowding import MarketCrowdingStore  # noqa: E402
from xiaoxie3.market_model_audit import (  # noqa: E402
    MarketModelAuditService,
    load_latest_market_model_audit_summary,
)


class MarketModelAuditTests(unittest.TestCase):
    def test_empty_history_is_non_actionable_and_writes_a_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = MarketCrowdingStore(root / "crowding.duckdb")
            service = MarketModelAuditService(store)
            with patch("xiaoxie3.market_model_audit.REPORT_DIR", root / "reports"):
                result = service.run()

            self.assertEqual(result["diagnostics"]["replayed_rows"], 0)
            self.assertFalse(result["conclusion"]["model_change_allowed"])
            self.assertFalse(result["conclusion"]["five_day_directional_ci_pass"])
            self.assertFalse(result["conclusion"]["fast_cycle_candidate_pass"])
            self.assertEqual(result["summary"]["status"], "数据不足")
            self.assertTrue((root / "reports" / "latest.json").exists())

    def test_latest_summary_loads_without_replaying_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report_dir = Path(temp_dir) / "reports"
            report_dir.mkdir()
            payload = {
                "method_version": "market-risk-opportunity-core-replay-v1",
                "generated_at": "2026-09-04T23:45:00+08:00",
                "summary": {
                    "status": "中期风险参考",
                    "replayed_rows": 1200,
                    "risk_conclusion": "风险结论",
                    "opportunity_conclusion": "机遇结论",
                    "position_conclusion": "仓位结论",
                },
            }
            (report_dir / "latest.json").write_text(json.dumps(payload), encoding="utf-8")
            with patch("xiaoxie3.market_model_audit.REPORT_DIR", report_dir):
                summary = load_latest_market_model_audit_summary()

        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["method_version"], "market-risk-opportunity-core-replay-v1")
        self.assertEqual(summary["generated_at"], "2026-09-04T23:45:00+08:00")
        self.assertEqual(summary["status"], "中期风险参考")


if __name__ == "__main__":
    unittest.main()
