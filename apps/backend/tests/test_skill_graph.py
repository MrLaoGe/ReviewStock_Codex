from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.skill_graph import build_skill_graph  # noqa: E402


class StrategyReportSkillGraphTests(unittest.TestCase):
    def test_each_report_stage_is_connected_to_its_tasks_and_workflow(self) -> None:
        graph = build_skill_graph()
        edges = {(edge.source, edge.target) for edge in graph.edges}

        expected_edges = {
            ("skill:premarket-trading-plan", "skill:strategy-report-workflow"),
            ("skill:intraday-strategy-report", "skill:strategy-report-workflow"),
            ("skill:postmarket-strategy-report", "skill:strategy-report-workflow"),
            ("task:strategy-report-premarket", "skill:premarket-trading-plan"),
            ("task:strategy-report-intraday-1000", "skill:intraday-strategy-report"),
            ("task:strategy-report-intraday-1130", "skill:intraday-strategy-report"),
            ("task:strategy-report-intraday-1400", "skill:intraday-strategy-report"),
            ("task:strategy-report-postmarket-draft", "skill:postmarket-strategy-report"),
            ("task:strategy-report-postmarket-final", "skill:postmarket-strategy-report"),
        }

        self.assertTrue(expected_edges.issubset(edges))
        self.assertEqual(graph.warnings, [])
        self.assertEqual(graph.validation_issues, [])


if __name__ == "__main__":
    unittest.main()
