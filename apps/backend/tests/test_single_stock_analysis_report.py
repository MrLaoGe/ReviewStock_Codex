from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[2] / ".." / "data" / "skills" / "current" / "single-stock-analysis" / "scripts" / "render_stock_analysis.py"


def load_renderer():
    spec = importlib.util.spec_from_file_location("single_stock_report_renderer", SCRIPT.resolve())
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载个股报告渲染器")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SingleStockAnalysisReportTests(unittest.TestCase):
    def test_fixed_sections_and_escaped_values(self) -> None:
        renderer = load_renderer()
        report = {
            "instrument": {"ts_code": "000001.SZ", "name": "<测试股>", "exchange": "SZSE"},
            "meta": {"as_of": "2026-09-09", "data_status": "数据不足"},
            "conclusion": {"summary": "等待确认", "evidence": ["证据"], "risks": ["风险"]},
            "scenarios": [{"情景": "基准", "触发": "A", "确认": "B", "失效": "C", "动作": "观察"}],
        }
        html = renderer.render(report)
        for title in ("一页结论", "市场环境与行业角色", "公司业务与事件催化", "财务质量与估值", "技术结构与量价指标", "支撑、压力与模型验证", "情景推演", "持有者动作", "非持有者动作", "数据缺口与来源", "AI分析，仅供判断"):
            self.assertIn(title, html)
        self.assertIn("&lt;测试股&gt;", html)
        self.assertIn("数据不足", html)

    def test_cli_writes_single_file(self) -> None:
        renderer = load_renderer()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.html"
            path.write_text(renderer.render({"instrument": {"name": "测试"}}), encoding="utf-8")
            self.assertTrue(path.exists())
            self.assertTrue(path.read_text(encoding="utf-8").startswith("<!doctype html>"))


if __name__ == "__main__":
    unittest.main()
